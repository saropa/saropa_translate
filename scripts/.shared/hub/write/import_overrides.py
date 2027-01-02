"""Import a file of manual overrides as ``manual`` provenance (hub plan 7.1 and 7.6).

File format (contacts ``manual_translation_overrides.json``)::

    {"version": 1, "overrides": [
        {"locale": "hi", "key": "k", "from_value": "...", "new_value": "...", "reason": "..."}]}

``from_value`` is null when the locale had no value for the key. A row may
also carry ``resource`` (a project-relative locale file path, or the
configured resource name): the answer then applies to that file only;
without it, one answer applies to every file holding the key in that
language. Any other field, in a row or at the top level, is ignored, so the
Problems export (``problems_export``, UI plan 4.7a R-P5) imports as it is
once its ``overrides`` list is filled (R-P9).

Origin (R-P10): ``person`` answers are the owner's own decisions (tier
``manual``, actor ``owner``, protected). ``ai`` answers are machine values
(tier ``llm_api``, actor ``agent``, engine ``ai_answers``): never protected,
never written over a protected, approved or blocked string, and never
recorded over a text the file already holds.

Per string and locale file:

* the file already holds ``new_value``: record it as manual and protect it;
* the file holds ``from_value``: write ``new_value`` through ``commit_value``;
* the file holds anything else: ``drift``, left alone (someone changed it);
* the string is protected with another value: ``conflict`` (plan 7.5);
* the file differs from a ``reviewed`` value: ``conflict`` (writing it would lower the tier);
* the value fails validation: ``refused`` (plan 7.6, never validated);
* the value fails only for being the English text: ``refused`` too, unless
  the caller accepts that row as translated (``accept``): it is then
  written (or recorded) as the owner's decision with the English-copy
  finding accepted for exactly that value (``set --accept-finding
  english_copy``), so later checks do not flag it again;
* no configured English file has the key: ``orphan``;
* the row's ``resource`` names no locale file of that language holding the key: ``unknown_resource``.

Several rows for one string are successive decisions: the last
``new_value`` wins, and any earlier value is an accepted starting point.
A row's locale matches a configured locale or file tag in any case and with
``-`` or ``_``. A locale file named by several English files is handled once.

``plan`` only reads. ``apply`` writes what ``plan`` marked ``apply`` or
``record`` and nothing else.
"""
from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.locale_tags import fold
from hub.memory import levels as lv
from hub.memory import provenance as prov
from hub.memory._common import StringId, value_hash
from hub.memory.known_bad import KnownBadStore
from hub.memory.protected import ProtectedStore
from hub.validate import VALIDATOR_VERSION

from . import commit

# Statuses. APPLY and RECORD are the work; DONE needs none; the rest need the owner.
APPLY, RECORD, DONE = "apply", "record", "done"
ORPHAN, DRIFT, CONFLICT, REFUSED = "orphan", "drift", "conflict", "refused"
# Detail code of a DRIFT item whose US English changed (the CLI words it); any other drift is the translation's own.
ENGLISH_CHANGED = "english_changed"
UNKNOWN_LOCALE, MISSING_FILE = "unknown_locale", "missing_file"
UNKNOWN_RESOURCE = "unknown_resource"
ATTENTION = (ORPHAN, DRIFT, CONFLICT, REFUSED, UNKNOWN_LOCALE, MISSING_FILE, UNKNOWN_RESOURCE)
# Fields every row must have, all text.
FIELDS = ("locale", "key", "from_value", "new_value", "reason")
# Who wrote the answers (R-P10): the owner, or an AI whose answers must never pass as a person's.
ORIGIN_PERSON, ORIGIN_AI = "person", "ai"
ORIGINS = (ORIGIN_PERSON, ORIGIN_AI)
# Engine name on the provenance of AI answers, so their records are told apart from MCP agent writes.
AI_ENGINE = "ai_answers"
# Accept every row refused only for matching the English (the screen's Accept All as Translated).
ACCEPT_ALL = "all"
# The reason stored with an accepted English copy (protected.jsonl), the same record "It's Fine" writes.
ACCEPT_REASON = "accepted as translated: the answer is the same as the English"
# Largest override file read. The file comes from outside (an AI, a hand edit, a download): a file far larger
# than any real list of answers is refused before it is read into memory.
MAX_FILE_BYTES = 50 * 1024 * 1024


class OverrideFileError(ValueError):
    """The override file cannot be used; nothing is imported from part of it."""


class ImportInterrupted(RuntimeError):
    """``apply`` stopped part-way; carries what had already happened.

    Fields:
        done: the items carried through before the failure, with final statuses.
        restored: lines of the run-end re-verify.
        not_attempted: how many planned items were not completed.
    """

    def __init__(self, cause: BaseException, done: list, restored: list[str], not_attempted: int) -> None:
        """The message is the cause's, so the owner sees what actually failed."""
        super().__init__(str(cause))
        self.done = done
        self.restored = restored
        self.not_attempted = not_attempted


@dataclass(frozen=True)
class Decision:
    """The final decision for one string and locale."""

    locale: str
    key: str
    value: str
    # Values the catalog may currently hold for the write to be safe (None: no value).
    starting: frozenset[str | None]
    reason: str
    # Position of the newest row folded in, so "last wins" holds across locale spellings.
    row: int = 0
    # The one locale file the answer is for (normalized path or resource name); None: every file.
    resource: str | None = None
    # The US English the answer was written for, when its row names it (an export for an AI does).
    english: str | None = None


@dataclass(frozen=True)
class Item:
    """What happens to one decision in one locale file (``ref`` None: no file to speak of)."""

    decision: Decision
    status: str
    ref: adapter_base.ResourceRef | None = None
    detail: str = ""
    # The text the file held when planned (None: no value). An APPLY write goes ahead only while the file
    # still holds it, so a change made between the plan and the write is never overwritten.
    current: str | None = None
    # A REFUSED item's blocking checks as (check id, form) pairs: the form is the plural or select form the
    # check failed in ("one"), else "". Kept so the report can name the exact cause in plain words for each
    # left-out row, instead of the one generic "failed a check" sentence the screen used to show.
    checks: tuple[tuple[str, str], ...] = ()
    # Set when the owner accepted this answer as translated although it is the English text: the write accepts
    # the English-copy finding for exactly this value, so it is not refused again and later checks keep quiet.
    accepted: bool = False


def same_as_english(item: Item) -> bool:
    """True when a refused item failed only because the answer is the English text.

    Only these rows may be accepted as translated: any other failed check
    (a dropped placeholder, a broken plural) keeps the row refused, with or
    without the English copy.
    """
    return item.status == REFUSED and item.checks == ((commit.ENGLISH_COPY, ""),)


def _accepts(accept, decision: Decision) -> bool:
    """True when the caller's *accept* (None, ``ACCEPT_ALL`` or a set of row numbers) names this decision."""
    # No acceptance asked: the English-copy rule refuses as before.
    if accept is None:
        return False
    # The whole file's same-as-English rows, or only the rows named by their index in ``overrides``.
    return accept == ACCEPT_ALL or decision.row in accept


def refusal_checks(exc: commit.RefusedWrite) -> tuple[tuple[str, str], ...]:
    """The blocking checks of a refused write as (check id, form) pairs; empty when no check refused it.

    The English-copy rule is a write-path reason, not a C2 finding, so it is
    added from ``exc.reasons``. Other write-path reasons (protected, blocked,
    read only) are not checks of the value and stay in the item's detail.
    """
    out: list[tuple[str, str]] = []
    for finding in exc.findings:
        # A branch reads like ("count:one",): the last level's selector is the form the owner can find in the text.
        form = finding.branch[-1].rpartition(":")[2] if finding.branch else ""
        # The same check in the same form is one cause, however many spans it counted.
        if (finding.check_id, form) not in out:
            out.append((finding.check_id, form))
    # The English copy has no finding object; its reason name is its check id on screen.
    if commit.ENGLISH_COPY in exc.reasons:
        out.append((commit.ENGLISH_COPY, ""))
    return tuple(out)


def load(path: Path) -> list[Decision]:
    """Read and check the whole file; rows for one string are folded into one decision."""
    try:
        # Fix: the file was read whole whatever its size; an outside file far past any real answer list
        # is refused before it is loaded.
        size = Path(path).stat().st_size
        if size > MAX_FILE_BYTES:
            raise OverrideFileError(f"{Path(path).name} is {size} bytes; the limit is {MAX_FILE_BYTES}")
        # utf-8-sig: a file saved by Notepad or Excel starts with a BOM, which is not part of the JSON.
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError) as exc:
        # Fix: RecursionError (JSON nested thousands deep) escaped as a crash instead of a file error.
        # OverrideFileError is a ValueError, so the size refusal above passes through unchanged.
        if isinstance(exc, OverrideFileError):
            raise
        raise OverrideFileError(f"cannot read {Path(path).name}: {exc}") from exc
    return decisions_from_data(data, Path(path).name)


def decisions_from_data(data: object, name: str) -> list[Decision]:
    """Check an already-parsed answer document and fold its rows into decisions.

    Split out of ``load`` so a caller holding the rows in memory (the old-project import's dry run) can plan
    them without writing a temporary file: code outside ``hub/write`` must not write files while it knows the
    catalog formats (the write-source scan enforces this). *name* only labels errors.
    """
    rows = data.get("overrides") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise OverrideFileError(f"{name}: 'overrides' must be a list")
    folded: dict[tuple[str, str], Decision] = {}
    for number, row in enumerate(rows):
        # One bad row stops everything: a partial import would look complete.
        # from_value alone may be null (the locale lacked the key), but must still be present.
        if not isinstance(row, dict) or not all(
                f in row and (isinstance(row[f], str) or (f == "from_value" and row[f] is None))
                for f in FIELDS):
            raise OverrideFileError(f"overrides[{number}]: needs the text fields {', '.join(FIELDS)}")
        resource = row.get("resource")
        # resource is optional (R-P10); when given it must name a file, or the row's target is unclear.
        if resource is not None and (not isinstance(resource, str) or not _norm_path(resource)):
            raise OverrideFileError(f"overrides[{number}]: 'resource' must be a file path or left out")
        resource = _norm_path(resource) if resource is not None else None
        # "pt_BR" and "pt-br" are one string, not two competing decisions. Answers for two
        # different files of one string are two decisions, so the file is part of the slot.
        slot = (fold(row["locale"]), row["key"], resource)
        decision = Decision(row["locale"], row["key"], row["new_value"], frozenset({row["from_value"]}),
                            row["reason"], number, resource,
                            row["english"] if isinstance(row.get("english"), str) else None)
        folded[slot] = _merge(folded[slot], decision) if slot in folded else decision
    return list(folded.values())


def _norm_path(path: str | None) -> str:
    """A project-relative path as ``ResourceRef.path`` spells it: forward slashes, no leading ``./``."""
    # An AI or a Windows user may write backslashes; ResourceRef paths always use forward slashes.
    text = (path or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def _merge(one: Decision, other: Decision) -> Decision:
    """Two decisions for one string: the later row wins; both histories are accepted starting points."""
    earlier, later = sorted((one, other), key=lambda d: d.row)
    return replace(later, starting=earlier.starting | later.starting | {earlier.value})


def _locale_names(found: list[tuple]) -> dict[str, str]:
    """Folded tag -> configured locale, for every locale and file tag of the project."""
    names: dict[str, str] = {}
    for _res, ref, _keys, _entries in found:
        names[fold(ref.locale)] = ref.locale
    # File tags second, so a tag that is also another file's locale keeps meaning the locale.
    for _res, ref, _keys, _entries in found:
        names.setdefault(fold(ref.file_tag), ref.locale)
    return names


def _files(project: commit.ProjectRef):
    """Every configured locale file with its entries by key, and the set of all English keys.

    Each file is read once, because catalogs are large and the override file
    names many strings. A missing locale file is kept with ``None`` entries.
    """
    english: set[str] = set()
    found: list[tuple] = []
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        for source in (r for r in refs if r.is_source):
            keys = {e.key for e in adapter.read(project.root, source, source)}
            english |= keys
            for ref in (r for r in refs if not r.is_source):
                try:
                    entries = {e.key: e for e in adapter.read(project.root, ref, source)}
                except adapter_base.MissingResourceError:
                    entries = None
                found.append((res, ref, keys, entries))
    return found, english


def _check_origin(origin: str) -> None:
    """Refuse an origin the import does not know, so a typo never falls back to the owner's tier."""
    if origin not in ORIGINS:
        raise ValueError(f"unknown origin {origin!r}; one of {ORIGINS}")


def _names_file(decision: Decision, res, ref) -> bool:
    """True when the decision's ``resource`` names this locale file (by path or resource name)."""
    # No resource: the answer is for every file holding the key (R-P6 instructions say so).
    if decision.resource is None:
        return True
    # Fix: on Windows "Lib/L10n/app_de.arb" names the same file as "lib/l10n/app_de.arb", yet an answer that
    # spelled the path in another case was reported as naming no file. normcase folds case only on Windows,
    # where the file system does; elsewhere paths stay case-sensitive.
    return os.path.normcase(decision.resource) == os.path.normcase(ref.path) or decision.resource == res.name


def plan(project: commit.ProjectRef, decisions: list[Decision], origin: str = ORIGIN_PERSON,
         accept=None) -> list[Item]:
    """What an import would do; reads only. *origin* (``person`` or ``ai``) changes what is safe.

    *accept* is None, ``ACCEPT_ALL`` or a set of row numbers: those rows,
    when refused only for matching the English, are planned as accepted
    (every other gate still applies to them).
    """
    _check_origin(origin)
    found, english = _files(project)
    protected = ProtectedStore.for_project(project.root)
    known_bad = KnownBadStore.for_project(project.root)
    levels = lv.LevelStore.for_project(project.root)
    items: list[Item] = []
    names = _locale_names(found)
    # Rows naming one locale two ways ("he" and the file tag "iw") become one decision here.
    resolved: dict[tuple[str, str, str | None], Decision] = {}
    for decision in decisions:
        # An unknown tag is kept as written, to be reported as such.
        named = replace(decision, locale=names.get(fold(decision.locale), decision.locale))
        slot = (named.locale, named.key, named.resource)
        resolved[slot] = _merge(resolved[slot], named) if slot in resolved else named
    # Files a file-specific answer claims: a general answer for the same string leaves them to it,
    # or one file would get two writes from one import.
    claimed: set[tuple[str, str, str]] = set()
    for decision in resolved.values():
        # Only file-specific answers claim a file.
        if decision.resource is None:
            continue
        for res, ref, keys, _entries in found:
            if ref.locale == decision.locale and decision.key in keys and _names_file(decision, res, ref):
                claimed.add((decision.locale, decision.key, ref.path))
    for decision in resolved.values():
        # The key check comes first: an orphan is an orphan in any language.
        if decision.key not in english:
            items.append(Item(decision, ORPHAN))
            continue
        # A key may live in several files (a mirrored catalog); each one is handled.
        # One target per file path: two English files sharing a locale file would
        # otherwise plan, and write, the same override twice.
        by_path: dict[str, tuple] = {}
        in_locale = False
        for res, ref, keys, entries in found:
            # Not this string's language, or a file without the key: not a target.
            if ref.locale != decision.locale or decision.key not in keys:
                continue
            in_locale = True
            # A general answer skips files a file-specific answer took; a specific one keeps to its file.
            if decision.resource is None and (decision.locale, decision.key, ref.path) in claimed:
                continue
            if _names_file(decision, res, ref):
                by_path.setdefault(ref.path, (res, ref, entries))
        targets = list(by_path.values())
        if not targets:
            # The language exists but the named file does not hold the key: say which part is wrong.
            if in_locale and decision.resource is not None:
                items.append(Item(decision, UNKNOWN_RESOURCE, None, f"resource: {decision.resource!r}"))
            # Every file was claimed by file-specific answers: those items carry the work.
            elif in_locale:
                continue
            else:
                items.append(Item(decision, UNKNOWN_LOCALE))
            continue
        for res, ref, entries in targets:
            if entries is None:
                items.append(Item(decision, MISSING_FILE, ref))
                continue
            items.append(_classify(project, res, ref, entries[decision.key], decision,
                                   protected, known_bad, levels, origin, _accepts(accept, decision)))
    return items


def _classify(project, res, ref, entry, decision, protected, known_bad, levels,
              origin: str = ORIGIN_PERSON, accept: bool = False) -> Item:
    """The status of one decision against one locale file; *accept*: the owner accepts an English copy."""
    sid = StringId(ref.path, decision.key, decision.locale)
    current = entry.value
    held = protected.protection(sid)
    # AI answers are machine values: commit_value refuses a machine write over any protected
    # human value, so the plan says conflict now instead of a write that fails. The one quiet
    # case is a protected value the file and the answer already share: nothing to do.
    if origin == ORIGIN_AI and held is not None and not (current == decision.value == held.value):
        return Item(decision, CONFLICT, ref, f"protected value: {held.value!r}")
    # A human value that differs is for the owner to settle (plan 7.5). A manual value the
    # row names as its starting point is the one exception: it is the same decision, revised.
    # A reviewed value ranks above manual and is never replaced by an import.
    if held is not None and held.value != decision.value and (
            held.tier == "reviewed" or held.value not in decision.starting):
        return Item(decision, CONFLICT, ref, f"protected value: {held.value!r}")
    # Fix: when the file drifted from a reviewed value the row also names, writing it
    # as an import re-protected the string as "manual", silently lowering its tier.
    if held is not None and held.tier == "reviewed" and current != held.value:
        return Item(decision, CONFLICT, ref, f"reviewed value: {held.value!r}; file holds: {current!r}")
    if current != decision.value and current not in decision.starting:
        return Item(decision, DRIFT, ref, f"file holds: {current!r}")
    # A file for an AI can come back days later. A text with no translation then still has none, so only the English
    # shows that the answer is for an older wording. Spacing is ignored: an AI may reflow a line it copies.
    if (origin == ORIGIN_AI and decision.english is not None and current != decision.value
            and decision.english.split() != (entry.english or "").split()):
        return Item(decision, DRIFT, ref, ENGLISH_CHANGED)
    level = levels.level(sid, "translated" if current is not None else "missing")
    if level == "blocked" or (current != decision.value and lv.is_approved(level)):
        return Item(decision, CONFLICT, ref, f"level: {level}")
    if current == decision.value and held is not None and held.value == current:
        return Item(decision, DONE, ref)
    # An AI answer equal to the file's text changes nothing, and recording it would stamp an AI
    # origin onto a text someone else wrote; a person's equal answer is still recorded and protected.
    if origin == ORIGIN_AI and current == decision.value:
        return Item(decision, DONE, ref)
    try:
        # The same check commit_value runs, so a dry run and a real run agree
        # and an already-present damaged value is not blessed as manual.
        commit._check_value(project, res, sid, entry, decision.value, protected, known_bad, None)
    except commit.RefusedWrite as exc:
        # The checks go with the item so the report can say which check refused it, and in which form.
        # current goes too: a row refused only for matching the English is offered back to the owner to accept,
        # and that answer must start from the text the file holds now.
        refused = Item(decision, REFUSED, ref, str(exc), current=current, checks=refusal_checks(exc))
        # Not accepted, or refused for more than the English copy: it stays refused (owner ruling).
        if not (accept and same_as_english(refused)):
            return refused
        try:
            # The owner accepted the English copy: the same check runs again with only that finding accepted,
            # so every other gate (the C2 checks, a known-bad value) still refuses what it refused.
            commit._check_value(project, res, sid, entry, decision.value, protected, known_bad,
                                (commit.ENGLISH_COPY, ACCEPT_REASON))
        except commit.RefusedWrite as again:
            return Item(decision, REFUSED, ref, str(again), current=current, checks=refusal_checks(again))
        return Item(decision, RECORD if current == decision.value else APPLY, ref, current=current, accepted=True)
    # The text seen now goes with the item, so apply can refuse a write over a change made since this plan.
    return Item(decision, RECORD if current == decision.value else APPLY, ref, current=current)


def manual_provenance() -> prov.Provenance:
    """Provenance of an imported owner decision: tier ``manual``, actor ``owner``."""
    return prov.Provenance("manual", None, None, None, None, VALIDATOR_VERSION, "owner")


def ai_provenance() -> prov.Provenance:
    """Provenance of an imported AI answer: a machine value (tier ``llm_api``, actor ``agent``).

    R-P10: AI answers must not be recorded as the owner's own text. The
    actor ``agent`` is a machine actor, so commit_value applies its machine
    guards and never protects the value; the engine name tells these records
    apart from values an agent wrote through the MCP server.
    """
    return prov.Provenance("llm_api", AI_ENGINE, None, None, None, VALIDATOR_VERSION, "agent")


def provenance_for(origin: str) -> prov.Provenance:
    """The provenance an import with *origin* writes."""
    _check_origin(origin)
    return ai_provenance() if origin == ORIGIN_AI else manual_provenance()


def apply(project: commit.ProjectRef, items: list[Item], run_id: str,
          origin: str = ORIGIN_PERSON) -> tuple[list[Item], list[str]]:
    """Carry out ``apply`` and ``record`` items; returns (final items, lines restored at run end).

    *origin* must be the one the items were planned with. Raises
    ``ImportInterrupted`` when an item fails with an error, after the run
    was ended, so the caller can still report what was done.
    """
    who = provenance_for(origin)
    english = _english_hashes(project, items)
    done: list[Item] = []
    failure: Exception | None = None
    try:
        for item in items:
            done.append(_apply_one(project, item, run_id, english, who))
    except Exception as exc:  # noqa: BLE001 - re-raised below with the partial result
        # Fix: the error used to propagate bare, dropping the completed items and restore lines.
        failure = exc
    finally:
        # Fix: an I/O or backup error part-way left the run open, so the values already
        # written were never re-verified. The run is ended however the loop ends.
        report = commit.end_run(run_id)
    if failure is not None:
        raise ImportInterrupted(failure, done, list(report.restored), len(items) - len(done)) from failure
    return done, list(report.restored)


def _apply_one(project: commit.ProjectRef, item: Item, run_id: str,
               english: Mapping[tuple[str, str], str], who: prov.Provenance | None = None) -> Item:
    """Carry out one item with provenance *who* (default: the owner's); other statuses pass through."""
    d = item.decision
    who = who or manual_provenance()
    # An accepted English copy is the owner's own decision (only the owner may accept a finding, commit_value
    # refuses a machine actor), so it is written as the owner's, whoever wrote the answer: the text is the
    # English the owner chose to keep, not machine wording passed off as a person's.
    if item.accepted:
        who = manual_provenance()
    if item.status == APPLY:
        try:
            # Fix: the write did not pin the text the plan saw, so a text edited between the plan (or the
            # screen's dry-run preview) and the write was silently replaced. check_previous refuses it.
            # accept_finding: the English-copy finding of exactly this value, recorded so later checks keep quiet.
            commit.commit_value(project, item.ref, d.key, d.locale, d.value, who,
                                run_id=run_id, reason=d.reason,
                                accept_finding=(commit.ENGLISH_COPY, ACCEPT_REASON) if item.accepted else None,
                                expect_previous=item.current, check_previous=True)
        except commit.RefusedWrite as exc:
            # A text changed since the plan is drift (someone changed it), the same status the plan gives.
            if commit.CHANGED_SINCE_PLAN in exc.reasons:
                return replace(item, status=DRIFT, detail=str(exc))
            # Otherwise the value cannot be written or rendered; its checks name the plain cause in the report.
            return replace(item, status=REFUSED, detail=str(exc), checks=refusal_checks(exc))
    elif item.status == RECORD:
        # Fix: this branch writes the project's provenance and protected.jsonl without commit_value,
        # so a read-only project (saropa_lints) was written; it is refused like an APPLY item is there.
        if commit.is_read_only(project.root):
            return replace(item, status=REFUSED,
                           detail=f"{project.name} is read only (protected); nothing is written into it")
        # Only the owner's answers are recorded (the plan marks an AI answer equal to the file as done);
        # a machine record here would protect a machine value, so it is refused, never written.
        if who.actor != "owner":
            return replace(item, status=REFUSED, detail="only a person's answer is recorded on an unchanged text")
        # No byte changes, so commit_value would record nothing: record the
        # provenance and the protection directly.
        sid = StringId(item.ref.path, d.key, d.locale)
        prov.record(project.root, sid, who, d.value, d.value, run_id,
                    source_hash=english[(item.ref.path, d.key)])
        store = ProtectedStore.for_project(project.root)
        # An accepted English copy also records the accepted finding (with its protection), as "It's Fine" does.
        if item.accepted:
            store.accept_many([(sid, d.value)], commit.ENGLISH_COPY, ACCEPT_REASON, "owner")
        else:
            store.protect(sid, d.value, "manual", "owner")
    return item


def _english_hashes(project: commit.ProjectRef, items: list[Item]) -> Mapping[tuple[str, str], str]:
    """Hash of the English per (locale file, key), for the strings that are only recorded."""
    wanted = {(i.ref.path, i.decision.key) for i in items if i.status == RECORD}
    out: dict[tuple[str, str], str] = {}
    # Skip the second read of the catalogs when nothing is only recorded.
    if not wanted:
        return out
    for _res, ref, _keys, entries in _files(project)[0]:
        for key, entry in (entries or {}).items():
            if (ref.path, key) in wanted:
                out[(ref.path, key)] = value_hash(entry.english)
    return out
