"""Import a file of manual overrides as ``manual`` provenance (hub plan 7.1 and 7.6).

File format (contacts ``manual_translation_overrides.json``)::

    {"version": 1, "overrides": [
        {"locale": "hi", "key": "k", "from_value": "...", "new_value": "...", "reason": "..."}]}

``from_value`` is null when the locale had no value for the key.

Per string and locale file:

* the file already holds ``new_value``: record it as manual and protect it;
* the file holds ``from_value``: write ``new_value`` through ``commit_value``;
* the file holds anything else: ``drift``, left alone (someone changed it);
* the string is protected with another value: ``conflict`` (plan 7.5);
* the file differs from a ``reviewed`` value: ``conflict`` (writing it would lower the tier);
* the value fails validation: ``refused`` (plan 7.6, never validated);
* no configured English file has the key: ``orphan``.

Several rows for one string are successive decisions: the last
``new_value`` wins, and any earlier value is an accepted starting point.
A row's locale matches a configured locale or file tag in any case and with
``-`` or ``_``. A locale file named by several English files is handled once.

``plan`` only reads. ``apply`` writes what ``plan`` marked ``apply`` or
``record`` and nothing else.
"""
from __future__ import annotations

import json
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
UNKNOWN_LOCALE, MISSING_FILE = "unknown_locale", "missing_file"
ATTENTION = (ORPHAN, DRIFT, CONFLICT, REFUSED, UNKNOWN_LOCALE, MISSING_FILE)
# Fields every row must have, all text.
FIELDS = ("locale", "key", "from_value", "new_value", "reason")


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


@dataclass(frozen=True)
class Item:
    """What happens to one decision in one locale file (``ref`` None: no file to speak of)."""

    decision: Decision
    status: str
    ref: adapter_base.ResourceRef | None = None
    detail: str = ""


def load(path: Path) -> list[Decision]:
    """Read and check the whole file; rows for one string are folded into one decision."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise OverrideFileError(f"cannot read {Path(path).name}: {exc}") from exc
    rows = data.get("overrides") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise OverrideFileError(f"{Path(path).name}: 'overrides' must be a list")
    folded: dict[tuple[str, str], Decision] = {}
    for number, row in enumerate(rows):
        # One bad row stops everything: a partial import would look complete.
        # from_value alone may be null (the locale lacked the key), but must still be present.
        if not isinstance(row, dict) or not all(
                f in row and (isinstance(row[f], str) or (f == "from_value" and row[f] is None))
                for f in FIELDS):
            raise OverrideFileError(f"overrides[{number}]: needs the text fields {', '.join(FIELDS)}")
        # "pt_BR" and "pt-br" are one string, not two competing decisions.
        slot = (fold(row["locale"]), row["key"])
        decision = Decision(row["locale"], row["key"], row["new_value"], frozenset({row["from_value"]}),
                            row["reason"], number)
        folded[slot] = _merge(folded[slot], decision) if slot in folded else decision
    return list(folded.values())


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


def plan(project: commit.ProjectRef, decisions: list[Decision]) -> list[Item]:
    """What an import would do; reads only."""
    found, english = _files(project)
    protected = ProtectedStore.for_project(project.root)
    known_bad = KnownBadStore.for_project(project.root)
    levels = lv.LevelStore.for_project(project.root)
    items: list[Item] = []
    names = _locale_names(found)
    # Rows naming one locale two ways ("he" and the file tag "iw") become one decision here.
    resolved: dict[tuple[str, str], Decision] = {}
    for decision in decisions:
        # An unknown tag is kept as written, to be reported as such.
        named = replace(decision, locale=names.get(fold(decision.locale), decision.locale))
        slot = (named.locale, named.key)
        resolved[slot] = _merge(resolved[slot], named) if slot in resolved else named
    for decision in resolved.values():
        # The key check comes first: an orphan is an orphan in any language.
        if decision.key not in english:
            items.append(Item(decision, ORPHAN))
            continue
        # A key may live in several files (a mirrored catalog); each one is handled.
        # One target per file path: two English files sharing a locale file would
        # otherwise plan, and write, the same override twice.
        by_path: dict[str, tuple] = {}
        for res, ref, keys, entries in found:
            if ref.locale == decision.locale and decision.key in keys:
                by_path.setdefault(ref.path, (res, ref, entries))
        targets = list(by_path.values())
        if not targets:
            items.append(Item(decision, UNKNOWN_LOCALE))
            continue
        for res, ref, entries in targets:
            if entries is None:
                items.append(Item(decision, MISSING_FILE, ref))
                continue
            items.append(_classify(project, res, ref, entries[decision.key], decision,
                                   protected, known_bad, levels))
    return items


def _classify(project, res, ref, entry, decision, protected, known_bad, levels) -> Item:
    """The status of one decision against one locale file."""
    sid = StringId(ref.path, decision.key, decision.locale)
    current = entry.value
    held = protected.protection(sid)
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
    level = levels.level(sid, "translated" if current is not None else "missing")
    if level == "blocked" or (current != decision.value and lv.is_approved(level)):
        return Item(decision, CONFLICT, ref, f"level: {level}")
    if current == decision.value and held is not None and held.value == current:
        return Item(decision, DONE, ref)
    try:
        # The same check commit_value runs, so a dry run and a real run agree
        # and an already-present damaged value is not blessed as manual.
        commit._check_value(project, res, sid, entry, decision.value, protected, known_bad, None)
    except commit.RefusedWrite as exc:
        return Item(decision, REFUSED, ref, str(exc))
    return Item(decision, RECORD if current == decision.value else APPLY, ref)


def manual_provenance() -> prov.Provenance:
    """Provenance of an imported owner decision: tier ``manual``, actor ``owner``."""
    return prov.Provenance("manual", None, None, None, None, VALIDATOR_VERSION, "owner")


def apply(project: commit.ProjectRef, items: list[Item], run_id: str) -> tuple[list[Item], list[str]]:
    """Carry out ``apply`` and ``record`` items; returns (final items, lines restored at run end).

    Raises ``ImportInterrupted`` when an item fails with an error, after the
    run was ended, so the caller can still report what was done.
    """
    english = _english_hashes(project, items)
    done: list[Item] = []
    failure: Exception | None = None
    try:
        for item in items:
            done.append(_apply_one(project, item, run_id, english))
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
               english: Mapping[tuple[str, str], str]) -> Item:
    """Carry out one item; other statuses pass through unchanged."""
    d = item.decision
    if item.status == APPLY:
        try:
            commit.commit_value(project, item.ref, d.key, d.locale, d.value, manual_provenance(),
                                run_id=run_id, reason=d.reason)
        except commit.RefusedWrite as exc:
            # The file changed between planning and writing, or cannot be rendered.
            return replace(item, status=REFUSED, detail=str(exc))
    elif item.status == RECORD:
        # Fix: this branch writes the project's provenance and protected.jsonl without commit_value,
        # so a read-only project (saropa_lints) was written; it is refused like an APPLY item is there.
        if commit.is_read_only(project.root):
            return replace(item, status=REFUSED,
                           detail=f"{project.name} is read only (protected); nothing is written into it")
        # No byte changes, so commit_value would record nothing: record the
        # provenance and the protection directly.
        sid = StringId(item.ref.path, d.key, d.locale)
        prov.record(project.root, sid, manual_provenance(), d.value, d.value, run_id,
                    source_hash=english[(item.ref.path, d.key)])
        ProtectedStore.for_project(project.root).protect(sid, d.value, "manual", "owner")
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
