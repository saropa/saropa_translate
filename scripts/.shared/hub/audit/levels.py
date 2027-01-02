"""Quality levels per string (contract C12): list with filters, and owner actions (WS07 task 8).

``collect`` reads one project's catalogs (adapters, C4), validators (C2)
and level history (WS09 ``LevelStore``) and returns one :class:`Row` per
string: (resource, key, locale) with its current level. ``select`` applies
the C12 filters and scopes (string, selection, key, language, project,
level). ``plan`` builds the change list of one action without writing
anything, so the CLI can print the affected count first; ``apply`` carries
it out through WS09: level changes through ``LevelStore.transition`` (the
one place C12 rules live) and value removal (``clear``) through
``hub.write.commit_value`` (the one catalog writer, plan 3.9).

Level of a string the hub has never recorded (C12 open point 11; same rule
as ``commit_value``): no value is ``missing``; a value is ``translated``,
except that a value with a hard finding shows as ``failed`` here, so an
owner cannot approve a damaged value by accident. Such levels are marked
``recorded: false``.

Source-change detection (``outdated``): the English hash is compared with
the newest history record of the string that carries one
(``source_hash_after``). WS09's write records (since PR #22) and WS07's
approve and outdate records carry it; a string whose history has no
English hash (written before that, or never recorded) is counted as
"source not known", never guessed as changed or unchanged.

``preview`` (``levels preview``, plans/history/2026.12/2026.12.13/stricter_check_preview.md) lists the
stored values that the named hard checks fail and says what the stricter
rules would do to each. It only reads: its verdicts come from the same
validator context and owner-accepted exclusions as the catalog gate.
"""
from __future__ import annotations

import fnmatch
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from hub import adapters
from hub.adapters import base
from hub.l10n import t
from hub.memory import _jsonl
from hub.memory import levels as lv
from hub.memory import provenance as prov
from hub.memory._common import StringId, value_hash
from hub.memory._jsonl import StoreReadError
from hub.memory.known_bad import KnownBadStore
from hub.memory.protected import ProtectedStore
from hub.project_config import ProjectConfig
from hub.validate import (
    HARD_CHECK_VERSIONS,
    HARD_IDS,
    VALIDATOR_VERSION,
    ValidateContext,
)
from hub.validate import memo as validate_memo
from hub.validate.levels import LEVELS
from hub.validate.passthrough import fragment_done

from .run import AuditError

# Owner actions of C12 ("view, filter and act") and the WS09 action each uses.
ACTION_MAP: dict[str, str] = {
    "queue": lv.QUEUE, "clear": lv.CLEAR, "approve": lv.APPROVE_NATIVE, "reject": lv.REJECT,
    "block": lv.BLOCK, "unblock": lv.UNBLOCK,
}
# Actions that need a reason (C12 transitions table); checked before any write.
NEEDS_REASON = ("clear", "reject", "block", "unblock")
# The actor kind and name of every CLI action: the owner at a terminal
# (C12 actors). The name is a role, never a user name (contributor rule 3.4).
ACTOR_KIND = "owner"
ACTOR_NAME = "cli"
# Detection actor (C12 row "translated or approved -> outdated": audit or scan).
SCAN_ACTOR = "scan"
# What the stricter rules would do to a string (preview), in report order.
EFFECTS = ("gate", "baselined", "level", "kept", "protected")
OUTDATE_SOURCES = ("translated", "blind_approved", "native_approved")
# The levels the review screen lists or looks back at (``levels list --review-rows``): held back,
# English changed, approved and locked. ``missing`` and plain ``translated`` strings are not rows there,
# and in a large project they are nearly the whole list.
REVIEW_LEVELS = ("failed", "outdated", "blind_approved", "native_approved", "blocked")


@dataclass(frozen=True)
class Row:
    """One string of one project.

    Fields:
        resource: locale file path, project-relative (C5 rule: no absolute paths).
        key, locale: the string's identity with *resource*.
        level: current C12 level.
        recorded: True when the level comes from history, False when derived.
        english, value: the texts (value None when missing).
        findings: hard check ids on the value, sorted.
        source_hash: hash of the current English.
        known_source_hash: newest English hash in history, or None.
        resource_name: config resource name (for parity exceptions).
    """

    resource: str
    key: str
    locale: str
    level: str
    recorded: bool
    english: str
    value: str | None
    findings: tuple[str, ...]
    source_hash: str
    known_source_hash: str | None
    resource_name: str

    @property
    def sid(self) -> StringId:
        """The WS09 string identity."""
        return StringId(self.resource, self.key, self.locale)

    @property
    def source_changed(self) -> bool | None:
        """True or False when history knows the English it was based on; None when not known."""
        # No hash in history: unknown, never guessed.
        if self.known_source_hash is None:
            return None
        return self.known_source_hash != self.source_hash

    def as_dict(self) -> dict:
        """JSON-ready form for ``levels list --format json`` (no absolute paths, no keys)."""
        return {"resource": self.resource, "key": self.key, "locale": self.locale, "level": self.level,
                "recorded": self.recorded, "findings": list(self.findings), "english": self.english,
                "value": self.value, "source_changed": self.source_changed}


def _known_source(history: list[dict]) -> str | None:
    """Newest ``source_hash_after`` in a string's history, or None."""
    for rec in reversed(history):
        # Records without the field (WS09 writes) say nothing about the English.
        if rec.get("source_hash_after"):
            return rec["source_hash_after"]
    return None


# The skipped-file record lives with the adapters, so Repair and the run share it (one shape for every reader).
Unreadable = base.UnreadableFile

# Progress of a long read: ``(locale, done, total, english)``. *done* and *total* count languages, however many
# resources and English files a language is read against. Called before every read: *english* is the
# project-relative path of the English file about to be read, or "" when the language takes one read only.
# Fix (owner report 2026-12-10): Review sat on one step for minutes with no sign of life while these reads ran;
# a CLI caller turns the calls into progress lines (German, 5 of 36), so the screen shows how far it is.
OnFile = Callable[[str, int, int, str], None]


def _by_language(targets: list[list[base.ResourceRef]]) -> dict[str, list[tuple[int, int]]]:
    """``locale -> [(resource index, language file index), ...]`` over every resource's language files.

    Fix: progress counted language files, so a project with two resources showed "of 48" for 24 languages and
    named each language twice. Reading one language across all resources before the next makes one step one
    language. Languages come in the order the config first names them.
    """
    out: dict[str, list[tuple[int, int]]] = {}
    for ri, refs in enumerate(targets):
        for fi, ref in enumerate(refs):
            out.setdefault(ref.locale, []).append((ri, fi))
    return out


def collect(root: Path, config: ProjectConfig, store: lv.LevelStore | None = None, *,
            check: bool = True, hub: Path | None = None,
            unreadable: list[Unreadable] | None = None, on_file: OnFile | None = None) -> list[Row]:
    """Every string of the project with its level, in config, file and locale order.

    A missing locale file yields ``missing`` rows (every key); an unreadable
    file raises AuditError, as in the audit. ``check=False`` skips validating
    present values, for a caller that only needs the ``missing`` rows: an
    unrecorded value then reads ``translated`` and has no findings. *hub* is the
    hub data folder, where a read-only project's accepted findings are kept
    (None: the default one).

    *unreadable*: a list to collect unreadable language files in instead of
    raising. Fix (owner bug report, contacts): one Arabic file with a duplicate
    key stopped the run of every language. A caller that passes a list gets no
    rows for that file's language and an :class:`Unreadable` entry saying why;
    it must report each one (the run does), so the error is never hidden. The
    English file stays fatal either way: without it no language can be read.

    *on_file*: told ``(locale, done, total, english)`` before each read (see :data:`OnFile`).
    """
    store = store or lv.LevelStore.for_project(root)
    by_string: dict[StringId, list[dict]] = {}
    for rec in store.records():
        by_string.setdefault(StringId.of(rec), []).append(rec)
    # Lazy: hub.health reads the audit package, so a top-level import would be circular.
    from hub.health import labels  # noqa: PLC0415
    from hub.settings import paths  # noqa: PLC0415

    # Findings accepted with "It's Fine" do not make a text "failed" in the list either.
    # Fix: always the default hub folder was read, so a run on another one (--settings-dir, tests) missed its own.
    accepted = labels.dismissal_store(Path(root), paths.hub_root(hub))
    # Every resource is listed and its English read first: the progress total (languages) needs them all.
    listed: list[tuple] = []
    for resource in config.resources:
        adapter = adapters.get(resource.adapter)
        try:
            refs = adapter.discover(root, resource.cfg)
            sources = [r for r in refs if r.is_source]
            english_of = [adapter.read(root, source, source) for source in sources]
        except base.AdapterError as exc:
            raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
        listed.append((resource, adapter, sources, english_of, [r for r in refs if not r.is_source]))
    languages = _by_language([item[4] for item in listed])
    # Rows are gathered per (resource, English file, language file) and joined in that order afterwards, so
    # they keep the documented order although the languages are the outer loop.
    parts: dict[tuple[int, int, int], list[Row]] = {}
    skipped: dict[tuple[int, int], Unreadable] = {}
    for done, (locale, files) in enumerate(languages.items(), 1):
        reads = sum(len(listed[ri][2]) for ri, _ in files)
        for ri, fi in files:
            resource, adapter, sources, english_of, targets = listed[ri]
            ref = targets[fi]
            # Held back until every English file was read against this language file.
            mine: dict[tuple[int, int, int], list[Row]] = {}
            for si, (source, english) in enumerate(zip(sources, english_of)):
                # A caller showing progress learns which language is read now and how far the read is; the
                # English file name keeps the line changing while one language takes many reads.
                if on_file:
                    on_file(locale, done, len(languages), source.path if reads > 1 else "")
                try:
                    entries = adapter.read(root, ref, source)
                except base.MissingResourceError:
                    # Fix: an English file deleted mid-read raises the same error, and every one of its texts
                    # would have been listed as not translated.
                    _require_english(root, config, resource, adapter, source)
                    # No locale file: every key is missing (the audit reports the file).
                    entries = [base.Entry(e.key, e.english, None, e.profile, e.meta) for e in english]
                except base.AdapterError as exc:
                    # Raises when the English file is what broke (changed since it was read above): that is
                    # fatal, and must not be reported as a broken translation.
                    _require_english(root, config, resource, adapter, source)
                    if unreadable is None:
                        raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
                    # The caller asked to go on without this language: one entry with its error, and no rows
                    # from this file at all, not even from English files already read against it. Today every
                    # adapter fails a broken file against every English file; dropping the rows keeps the
                    # promise even for one that would not.
                    skipped[ri, fi] = Unreadable(resource.name, ref.path, ref.locale, exc)
                    mine.clear()
                    break
                mine[ri, si, fi] = [_row(config, resource, ref, entry, by_string, check, accepted)
                                    for entry in entries]
            parts.update(mine)
    # Config order, not the order the languages happened to be read in.
    if unreadable is not None:
        unreadable.extend(skipped[key] for key in sorted(skipped))
    return [row for key in sorted(parts) for row in parts[key]]


def _require_english(root: Path, config: ProjectConfig, resource, adapter, source: base.ResourceRef) -> None:
    """AuditError when *source*, the English file, can no longer be read (no language can be judged then)."""
    try:
        adapter.read(root, source, source)
    except base.AdapterError as exc:
        raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc


def _row(config, resource, ref, entry, by_string, check: bool = True, accepted=None) -> Row:
    """One Row: findings, recorded or derived level, source hashes."""
    sid = StringId(ref.path, entry.key, ref.locale)
    history = by_string.get(sid, [])
    hard: tuple[str, ...] = ()
    # Only present values that are not allowed copies of English are validated (audit rule).
    # A grammar fragment already written the way its language needs (an empty article in ja/zh/ko) is done.
    if check and entry.value is not None and not fragment_done(ref.locale, entry.key, entry.english, entry.value) \
            and not (entry.value == entry.english and config.identical_ok(resource.name, entry.key, ref.locale, entry.english)):
        ctx = ValidateContext(locale=ref.locale, profile=resource.profile or entry.profile,
                              dnt_terms=config.dnt_terms,
                              project=config.name,
                              parity_exception=config.parity_exception(resource.name, entry.key, ref.locale))
        # Fix (owner report 2026-12-08): every Review check ran every validator over every stored text again
        # (about 470,000 in contacts, minutes per command). The memo keeps hard findings keyed by every input of
        # validate and the validator code itself, so an unchanged text is judged once, not on every check.
        found = {f.check_id for f in validate_memo.shared().hard(entry.english, entry.value, ctx)}
        # Only a text with findings needs the acceptance lookup.
        if found and accepted is not None:
            try:
                found -= accepted.accepted_findings(sid, entry.value)
            except StoreReadError as exc:
                # A damaged acceptance file stops like any unreadable file: callers word AuditError, not this.
                raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
        hard = tuple(sorted(found))
    # The store's own rule (lv.net_history, also behind LevelStore.level): a history whose every record was
    # undone is back where no level was recorded (Review's Undo of Approve, once or many times, on a text with
    # no record before). Fix (code review): only one approve-and-undo pair was matched here and the store still
    # read "translated", so the list and the write path disagreed. The level is derived again, so a text with a
    # hard finding reads "failed" as before the approval, and no undone record says which English it was based on.
    effective = lv.net_history(history)
    # Fix (owner report, "the numbers never resolve"): a text whose file holds no value read the level recorded for its
    # old value ("translated"), so no run took it although every check counts it as missing. No value is missing,
    # whatever was recorded; only a blocked text stays blocked.
    if effective and (entry.value is not None or history[-1]["level_to"] == "blocked"):
        level, recorded = history[-1]["level_to"], True
    elif entry.value is None or entry.meta.get(base.ENGLISH_FALLBACK):
        # Owner ruling (saropa.com support, decision 2): a text the site's own tool kept in English (its made-by
        # label "english") is untranslated, so a run picks it up like a missing one; the check already counts it so.
        level, recorded = "missing", False
    else:
        level, recorded = ("failed" if hard else "translated"), False
    return Row(ref.path, entry.key, ref.locale, level, recorded, entry.english, entry.value, hard,
               value_hash(entry.english) or "", _known_source(effective), resource.name)


@dataclass(frozen=True)
class Filter:
    """C12 filters and scopes; an empty field passes everything.

    Scopes: string (``resource`` + exact ``keys`` + ``locales``),
    selection (``selection``: explicit identities), key (``keys``, globs
    allowed), language (``locales``), project (the project given), level
    (``levels``). Filters: ``checks`` (finding check ids), ``has_finding``,
    ``source_changed``.
    """

    resources: frozenset[str] = frozenset()
    keys: tuple[str, ...] = ()
    locales: frozenset[str] = frozenset()
    levels: frozenset[str] = frozenset()
    checks: frozenset[str] = frozenset()
    has_finding: bool = False
    source_changed: bool = False
    selection: frozenset[tuple[str, str, str]] | None = None

    def __post_init__(self) -> None:
        """Refuse a level name C12 does not define (a typo would match nothing silently)."""
        unknown = sorted(set(self.levels) - set(LEVELS))
        if unknown:
            raise ValueError(f"unknown level(s) {', '.join(unknown)}; C12 levels are {', '.join(LEVELS)}")

    def passes(self, row: Row) -> bool:
        """True when *row* passes every filter."""
        if self.selection is not None and (row.resource, row.key, row.locale) not in self.selection:
            return False
        if self.resources and row.resource not in self.resources and row.resource_name not in self.resources:
            return False
        if self.keys and not any(fnmatch.fnmatchcase(row.key, k) for k in self.keys):
            return False
        if self.locales and row.locale not in self.locales:
            return False
        if self.levels and row.level not in self.levels:
            return False
        if self.checks and not set(row.findings) & self.checks:
            return False
        if self.has_finding and not row.findings:
            return False
        return not (self.source_changed and row.source_changed is not True)


def select(rows: Iterable[Row], flt: Filter) -> list[Row]:
    """Rows passing *flt*, in a fixed order (resource, key, locale)."""
    return sorted((r for r in rows if flt.passes(r)), key=lambda r: (r.resource, r.key, r.locale))


def review_rows(rows: Iterable[Row]) -> list[Row]:
    """The rows a review screen needs: a level in ``REVIEW_LEVELS``, or English changed since it was recorded."""
    # A changed English counts whatever the level says: the screen offers to mark such texts.
    return [r for r in rows if r.level in REVIEW_LEVELS or r.source_changed is True]


def counts(rows: Iterable[Row]) -> dict[str, int]:
    """Strings per level, every C12 level listed (0 included) in C12 order."""
    out = dict.fromkeys(LEVELS, 0)
    for row in rows:
        out[row.level] += 1
    return out


def work_level(level: str, findings: Iterable[str]) -> str:
    """The level a translation run reads: a translated or outdated text that fails a must-pass check is ``failed``.

    Fix (owner report): a text recorded as translated kept that level when a check added later failed it, so the
    project check counted it as broken while no run ever took it again (1,193 of 1,195 in this repository). The
    recorded level itself stays as it is: Review's newer-check list and the approval rules read it.
    """
    return "failed" if level in ("translated", "outdated") and findings else level


@dataclass
class Plan:
    """What one action would do: the strings it changes and those it skips, with why."""

    action: str
    include_translated: bool = False
    changes: list[Row] = field(default_factory=list)
    skipped: list[tuple[Row, str]] = field(default_factory=list)


def plan(action: str, rows: Iterable[Row], *, reason: str | None = None, include_translated: bool = False) -> Plan:
    """The change list of *action* over *rows*, checked against C12 without writing.

    A string the rule does not allow is skipped with WS09's refusal text (a
    blocked string is skipped for every action but unblock, C12 invariant).
    ``include_translated`` is the R32 upgrade option for ``queue`` (default off).
    """
    if action not in ACTION_MAP:
        raise ValueError(f"unknown action {action!r}; one of {', '.join(ACTION_MAP)}")
    out = Plan(action, include_translated)
    for row in rows:
        problem = _check(action, row, reason, include_translated)
        if problem:
            out.skipped.append((row, problem))
        else:
            out.changes.append(row)
    return out


def _check(action: str, row: Row, reason: str | None, include_translated: bool) -> str | None:
    """Why *row* cannot take *action*, or None when it can."""
    # Clearing or rejecting a missing string changes nothing.
    if action in ("clear", "reject") and row.value is None:
        return f"no value to {action}"
    if action == "approve" and row.findings:
        return f"the value has hard findings ({', '.join(row.findings)}); it cannot be approved"
    level, wanted = row.level, ACTION_MAP[action]
    if action == "clear" and row.level == "failed":
        # commit_value removes a recorded failed value with remove_failed;
        # a failed level only derived here is "translated" to the write path
        # (C12 open point 11), which clears it with the owner's clear row.
        level, wanted = ("failed", lv.REMOVE_FAILED) if row.recorded else ("translated", lv.CLEAR)
    if action == "reject" and row.level == "failed" and not row.recorded:
        # The same derived level: the write path sees an unrecorded failed value as "translated".
        level = "translated"
    try:
        lv.find_rule(level, wanted, ACTOR_KIND, allow_upgrade=include_translated)
    except lv.TransitionRefused as exc:
        return str(exc)
    if action in NEEDS_REASON and not (reason and reason.strip()):
        return "a reason is required"
    return None


@dataclass
class Outcome:
    """Result of ``apply``: strings changed, strings refused at apply time with why, the bulk action id."""

    action_id: str
    done: list[Row] = field(default_factory=list)
    refused: list[tuple[Row, str]] = field(default_factory=list)


def apply(the_plan: Plan, project, *, reason: str | None, store: lv.LevelStore | None = None,
          action_id: str | None = None) -> Outcome:
    """Carry out a plan through WS09; every record of one call shares one ``action_id`` (C12 bulk row).

    *action_id* lets one action over several projects share one id.
    *project* is a WS09 ``ProjectRef`` (its ``backup_root`` is where
    ``clear`` backs files up before the first removal). ``clear`` removes each value
    through ``commit_value`` (backup, atomic write, history); the others
    append one ``LevelStore`` record per string. WS09 rechecks every change,
    so a refusal here (a concurrent change) is reported, never forced.
    """
    from hub.memory.provenance import (
        Provenance,  # noqa: PLC0415 - write path only for actions
    )
    from hub.write.commit import (  # noqa: PLC0415
        ProjectRef,
        RefusedWrite,
        commit_value,
        end_run,
        is_read_only,
    )

    # Only a WS09 project reference carries the backup root the write path needs.
    if not isinstance(project, ProjectRef):
        raise TypeError("apply needs a hub.write.commit.ProjectRef")
    out = Outcome(action_id=action_id or uuid.uuid4().hex)
    # Fix: approve, lock, unlock, queue and detect append to the project's own levels.jsonl without
    # commit_value, and only the migration approval stood in front of them; a read-only project
    # (saropa_lints) is now refused here for every caller (CLI and daemon), each row said as refused.
    if is_read_only(project.root):
        out.refused += [(row, f"{project.name} is read only (protected); nothing is written into it")
                        for row in the_plan.changes]
        return out
    store = store or lv.LevelStore.for_project(project.root)
    # Reject removes like clear (C12 point 3), through the write path with its own history row.
    if the_plan.action in ("clear", "reject"):
        from hub.write.commit import REMOVAL_CLEAR, REMOVAL_REJECT  # noqa: PLC0415
        removal = REMOVAL_REJECT if the_plan.action == "reject" else REMOVAL_CLEAR
        run_id = f"levels-{the_plan.action}-{out.action_id[:12]}"
        owner = Provenance(tier="manual", engine=None, model=None, model_digest=None, prompt_version=None,
                           validator_version=VALIDATOR_VERSION, actor="owner")
        ref_of = _refs(project)
        try:
            for row in the_plan.changes:
                try:
                    commit_value(project, ref_of[(row.resource, row.locale)], row.key, row.locale, None, owner,
                                 run_id=run_id, reason=reason, action_id=out.action_id, removal=removal)
                    out.done.append(row)
                except RefusedWrite as exc:
                    out.refused.append((row, str(exc)))
        finally:
            # Verify every removal and restore on a mismatch (WS09 task 4).
            end_run(run_id)
        return out
    for row in the_plan.changes:
        # Only an approval records the English it was based on; other actions
        # say nothing about the English, so a later change is still detected.
        hashes = ({"source_hash_before": row.known_source_hash, "source_hash_after": row.source_hash}
                  if the_plan.action == "approve" else {})
        try:
            store.transition(row.sid, ACTION_MAP[the_plan.action], ACTOR_KIND, ACTOR_NAME, reason=reason,
                             action_id=out.action_id, value_before=row.value, value_after=row.value,
                             initial=row.level, allow_upgrade=the_plan.include_translated, **hashes)
            out.done.append(row)
        except lv.TransitionRefused as exc:
            out.refused.append((row, str(exc)))
    # A person's approval also shows in saropa.com's made-by records ("reviewed"); other formats keep none.
    if the_plan.action == "approve":
        _mark_reviewed(project.root, project.config, [(r.resource, r.key, r.resource_name) for r in out.done], True)
    return out


def _mark_reviewed(root: Path, config, rows: Iterable[tuple[str, str, str | None]], reviewed: bool) -> None:
    """Set ``reviewed`` in the made-by records of *rows* ``(language file, key, resource name)``, per file.

    Approve and its Undo change only the level history; saropa.com's made-by
    file sits beside the value and must say the same thing (owner ruling,
    saropa.com support decision 6). Rows of formats without a made-by file
    change nothing (``commit.mark_reviewed``). A row without a resource name
    (an Undo reads only the history) takes the format of the first resource
    whose files include its language file.
    """
    from hub.write.commit import mark_reviewed  # noqa: PLC0415 - write path only for actions

    resources = list(config.resources) if config is not None else []
    by_name = {r.name: r.adapter for r in resources}
    by_file: dict[tuple[str, str], list[str]] = {}
    for path, key, name in rows:
        adapter = by_name.get(name or "") or _adapter_of_file(root, resources, path)
        # A file no configured resource writes has no format to ask.
        if adapter:
            by_file.setdefault((path, adapter), []).append(key)
    for (path, adapter), keys in by_file.items():
        mark_reviewed(root, path, adapter, keys, reviewed)


def _adapter_of_file(root: Path, resources, path: str) -> str | None:
    """The adapter of the first resource whose language files include *path*, else None."""
    for resource in resources:
        try:
            refs = adapters.get(resource.adapter).discover(root, resource.cfg)
        except base.AdapterError:
            # A resource that cannot list its files right now cannot claim this one.
            continue
        # Only a language file (never the English) holds a reviewed value.
        if any(not ref.is_source and ref.path == path for ref in refs):
            return resource.adapter
    return None


# Accepted check ids per string, as ``levels approve --select`` reads them: (resource, key, locale) -> ids.
Accepting = Mapping[tuple[str, str, str], frozenset[str]]

# Why approve skipped or refused a text, as a code the screen words with its next action (``skip_code``).
SKIP_CODES = ("findings", "outdated", "locked", "already", "missing", "failed", "refused")


def lift_accepted(rows: Iterable[Row], accept: Accepting) -> tuple[list[Row], list[Row]]:
    """``(rows to plan, rows that only need their findings accepted)`` for ``approve`` that accepts findings.

    Fix (code review): approving a text of Review's "Fails a newer check" group did nothing. Its hard finding
    made ``_check`` skip it ("cannot be approved"), an unrecorded one also reads ``failed``, and nothing
    recorded the finding as accepted, so ``levels preview`` kept listing it. For each row named in *accept*
    the check ids it names are taken as the owner's to accept: the row is planned without those findings.

    Fix (code review): every hard finding was lifted, so Approve also accepted older problems the row never
    showed (a missing placeholder). Only the named ids are lifted now; a text with any other hard finding keeps
    it, so ``plan`` still skips it ("cannot be approved") and nothing of it is written. An unrecorded ``failed``
    reads ``translated`` only when no finding is left, as ``_row`` derives it.
    A row already ``native_approved`` has no approve transition left (C12), so it only gets the acceptance.
    Rows not in *accept* pass through unchanged, so approve still refuses a damaged text by accident.
    """
    planned: list[Row] = []
    accept_only: list[Row] = []
    for row in rows:
        ids = accept.get((row.resource, row.key, row.locale))
        # Not named for acceptance: the usual approve rules apply, findings included.
        if not ids:
            planned.append(row)
            continue
        rest = tuple(f for f in row.findings if f not in ids)
        # Only a derived level came from the findings; a recorded one is history and stays. A finding left over
        # keeps the derived "failed", so the text is not approved past a problem it was never shown with.
        level = "translated" if not row.recorded and row.level == "failed" and not rest else row.level
        lifted = replace(row, findings=rest, level=level)
        # Already approved: the level stays, only the named findings are accepted.
        if lifted.level == "native_approved":
            accept_only.append(lifted)
        else:
            planned.append(lifted)
    return planned, accept_only


def skip_code(row: Row) -> str:
    """Why ``approve`` skips *row*, as one of ``SKIP_CODES`` (the screen says it with the next action to take).

    The plan's own sentence is for a console; Review needs a fixed code to word in the screen's language.
    A hard finding left on the text comes first: it is the reason even when the level would allow approval.
    """
    if row.findings:
        return "findings"
    # The level C12 refuses approve from; anything else (a refusal at write time) is "refused".
    return {"outdated": "outdated", "blocked": "locked", "native_approved": "already", "missing": "missing",
            "failed": "failed"}.get(row.level, "refused")


def accept_findings(root: Path, config: ProjectConfig, rows: Iterable[Row], accept: Accepting, *,
                    reason: str | None, action_id: str) -> set[tuple[str, str, str]]:
    """Accept the named hard findings ``levels preview`` reports on each row's current text.

    Returns the identities of the texts that got at least one new acceptance, so the caller counts only texts
    that really changed. The findings come from :func:`preview` itself, so what is accepted is exactly what
    the preview (and the gate) would report, known-bad included. Only the check ids *accept* names for that
    text are accepted (fix, code review: every hard check was, so problems the row never showed were accepted
    too). Recorded under *action_id* so ``levels undo`` takes them back with the level change.
    """
    rows = list(rows)
    # Nothing to accept: no file is read.
    if not rows:
        return set()
    wanted = {(r.resource, r.key, r.locale): accept.get((r.resource, r.key, r.locale), frozenset()) for r in rows}
    checks = frozenset().union(*wanted.values())
    # No check named for any of these texts: nothing to accept, and preview would read every file for nothing.
    if not checks:
        return set()
    found, _ = preview(root, config, checks, locales={r.locale for r in rows}, resources={r.resource for r in rows})
    protected = ProtectedStore.for_project(root)
    items = [(StringId(p.resource, p.key, p.locale), p.value, check) for p in found
             if (p.resource, p.key, p.locale) in wanted and p.value is not None for check in p.checks
             # Only what this text's row showed: another text's named check is not accepted here.
             if check in wanted[p.resource, p.key, p.locale]]
    # Already accepted for this value: left out, so the count says only what this approval changed.
    items = [i for i in items if i[2] not in protected.accepted_findings(i[0], i[1])]
    # The screen always sends a reason; a terminal approve without one still records why.
    why = reason if reason and reason.strip() else "approved"
    protected.accept_for_action(items, why, ACTOR_KIND, action_id)
    return {(sid.resource, sid.key, sid.locale) for sid, _, _ in items}


class UndoRefused(ValueError):
    """``undo_action`` refused for good: ``code`` is ``unknown``, ``already`` or ``changed`` (the screen's codes)."""

    def __init__(self, code: str, message: str) -> None:
        """Keep the refusal code beside the sentence."""
        super().__init__(message)
        self.code = code


def undo_action(root: Path, action_id: str, *, reason: str, config: ProjectConfig | None = None) -> tuple[int, int]:
    """Take back one owner action (``levels approve``): ``(level changes undone, accepted findings taken back)``.

    Review's Approve offers Undo (owner ruling: a reversible action runs on its click and offers Undo). Each
    level record of the action is reversed by ``LevelStore.undo`` and each finding it accepted is unaccepted.
    Every record is checked before anything is written: a text whose level changed again since is refused
    for the whole action (``changed``), so an undo never rewrites history out of order or half-way.
    """
    store = lv.LevelStore.for_project(root)
    protected = ProtectedStore.for_project(root)
    ours = [rec for rec in store.records() if rec.get("action_id") == action_id and rec.get("action") != lv.UNDO]
    accepts = protected.action_acceptances(action_id)
    # No record names this action in this project: nothing could be taken back.
    if not ours and not accepts:
        raise UndoRefused("unknown", t("cli.levels.undo.unknown", action_id=action_id))
    pending: list[dict] = []
    for rec in ours:
        # The records of this text still in effect (the store's one rule, lv.net_history).
        history = store.history(StringId.of(rec))
        live = lv.net_history(history)
        # Only the newest record can be undone (LevelStore.undo), so the record must be last in the file too.
        if history[-1]["id"] == rec["id"]:
            pending.append(rec)
        # Undone before (an earlier click, or an earlier approve-and-undo under the same id): skipped, not a
        # conflict. Fix (code review): only an undo directly after the record was seen, so a second approval
        # under the same id read as "changed again" and its Undo was refused.
        elif all(r["id"] != rec["id"] for r in live):
            continue
        else:
            # A later level change of the same text: undoing would skip over it.
            raise UndoRefused("changed", t("cli.levels.undo.changed", name=rec.get("key"), locale=rec.get("locale")))
    for rec in pending:
        store.undo(rec["id"], ACTOR_NAME, reason)
    # *config* (when given) names each file's format: an undone person's approval is no longer "reviewed" in
    # saropa.com's made-by records. Only approvals by a person set it, so only those are taken back.
    undone = [(rec["resource"], rec["key"], None) for rec in pending if rec.get("action") == lv.APPROVE_NATIVE]
    if config is not None and undone:
        _mark_reviewed(root, config, undone, False)
    findings = protected.unaccept_action(action_id, ACTOR_KIND, reason)
    # Nothing was left of the action: said as such, so the button is not offered again.
    if not pending and not findings:
        raise UndoRefused("already", t("cli.levels.undo.already"))
    return len(pending), findings


def _refs(project) -> dict[tuple[str, str], base.ResourceRef]:
    """Locale refs of the project by (path, locale), from config (never from disk)."""
    out = {}
    for resource in project.config.resources:
        for ref in adapters.get(resource.adapter).discover(project.root, resource.cfg):
            # Only locale files take a value change.
            if not ref.is_source:
                out[(ref.path, ref.locale)] = ref
    return out


def detect_outdated(rows: Iterable[Row]) -> tuple[list[Row], int]:
    """``(rows whose English changed, count whose English is not known)`` among translated and approved rows."""
    changed: list[Row] = []
    unknown = 0
    for row in rows:
        # Only these levels become outdated (C12 row); others are not about a source change.
        if row.level not in OUTDATE_SOURCES:
            continue
        state = row.source_changed
        # No English hash in history (always so for a level never recorded): unknown.
        if state is None:
            unknown += 1
        elif state:
            changed.append(row)
    return changed, unknown


def mark_outdated(rows: Iterable[Row], store: lv.LevelStore, *, action_id: str | None = None) -> Outcome:
    """Append one ``outdate`` record (actor ``scan``, old and new English hash) per row."""
    # A run over several projects passes one id so its records stay one action.
    out = Outcome(action_id=action_id or uuid.uuid4().hex)
    for row in rows:
        try:
            store.transition(row.sid, lv.OUTDATE, SCAN_ACTOR, "levels detect", action_id=out.action_id,
                             source_hash_before=row.known_source_hash, source_hash_after=row.source_hash,
                             value_before=row.value, value_after=row.value)
            out.done.append(row)
        except lv.TransitionRefused as exc:
            out.refused.append((row, str(exc)))
    return out


def preview_checks(since: str | None = None, checks: Iterable[str] = ()) -> tuple[str, ...]:
    """The hard check ids a preview reports, in registry order; ValueError for a bad id or version.

    Named checks and the checks newer than *since* are combined. With
    neither, *since* is one below the current validator version. The result
    may be empty: no hard check changed after that version.
    """
    named = set(checks)
    bad = sorted(named - set(HARD_IDS))
    # A soft check never fails the gate, so previewing it would mislead.
    if bad:
        raise ValueError(t("cli.levels.error.check", checks=", ".join(bad)))
    current = int(VALIDATOR_VERSION)
    if since is None and not named:
        since = str(current - 1)
    if since is not None:
        known = [str(v) for v in range(1, current + 1)]
        # A mistyped version would silently select the wrong set of checks.
        if since not in known:
            raise ValueError(t("cli.levels.error.since", version=since, known=", ".join(known)))
        named |= {cid for cid, added in HARD_CHECK_VERSIONS.items() if int(added) > int(since)}
    return tuple(cid for cid in HARD_IDS if cid in named)


@dataclass(frozen=True)
class PreviewRow:
    """One stored value a previewed check fails, and what the stricter rules would do to it.

    Fields:
        resource, key, locale: the string's identity.
        level, recorded: as ``levels list`` shows them.
        tier: provenance tier of the value, empty when none is recorded.
        checks: previewed hard check ids the value fails (owner-accepted ones left out).
        details: one validator line per finding.
        effects: members of ``EFFECTS``, in that order.
        english, value: the texts, so a reader can show the row without the whole level list.
    """

    resource: str
    key: str
    locale: str
    level: str
    recorded: bool
    tier: str
    checks: tuple[str, ...]
    details: tuple[str, ...]
    effects: tuple[str, ...]
    english: str = ""
    value: str | None = None


def preview(root: Path, config: ProjectConfig, checks: Iterable[str], *, locales: Iterable[str] = (),
            resources: Iterable[str] = (), on_file: OnFile | None = None) -> tuple[list[PreviewRow], int]:
    """``(rows, locale files read)`` for one project; writes nothing.

    The stores and the baseline are read first, so a damaged one stops the
    preview even when no string would have needed it. Raises AuditError for
    an unreadable catalog, StoreReadError or BaselineError for the rest.
    *locales* and *resources* (path or config name) narrow the files read.
    *on_file*: told ``(locale, done, total, english)`` before each read (see :data:`OnFile`); the total
    counts only the languages a narrowed preview opens.
    """
    # The gate's own context and baseline, loaded here so that importing
    # this module does not load the write path.
    from hub.write import baseline as bl  # noqa: PLC0415
    from hub.write.commit import ProjectRef, validate_context  # noqa: PLC0415

    root = Path(root)
    wanted, only_locales, only_resources = set(checks), set(locales), set(resources)
    project = ProjectRef(config.name, root, config)

    def asked(resource_name: str, ref: base.ResourceRef) -> bool:
        """True when --locale and --resource leave this language file in the preview."""
        if only_locales and ref.locale not in only_locales:
            return False
        return not only_resources or ref.path in only_resources or resource_name in only_resources

    levels = lv.LevelStore.for_project(root)
    protected = ProtectedStore.for_project(root)
    known_bad = KnownBadStore.for_project(root)
    # Damage must surface now: a store read only on demand could be skipped.
    by_string: dict[StringId, list[dict]] = {}
    for rec in levels.records():
        by_string.setdefault(StringId.of(rec), []).append(rec)
    protected.records()
    # Read whole once here anyway (damage check); kept as the set of strings that have any known-bad record.
    bad_sids = {StringId.of(rec) for rec in known_bad.records()}
    baseline = bl.load(bl.baseline_path(root))
    # Provenance is one file per locale: read each once, not once per string.
    tiers: dict[str, dict[tuple[StringId, str], str]] = {}
    # Each row with its sort key.
    found_rows: list[tuple[tuple, PreviewRow]] = []
    read = 0
    listed: list[tuple] = []
    for resource in config.resources:
        adapter = adapters.get(resource.adapter)
        try:
            refs = adapter.discover(root, resource.cfg)
        except base.AdapterError as exc:
            raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
        listed.append((resource, adapter, [r for r in refs if r.is_source],
                       [r for r in refs if not r.is_source and asked(resource.name, r)]))
    # As in collect: one progress step is one language, across every resource.
    languages = _by_language([item[3] for item in listed])
    for done, (locale, files) in enumerate(languages.items(), 1):
        reads = sum(len(listed[ri][2]) for ri, _ in files)
        for ri, fi in files:
            resource, adapter, sources, targets = listed[ri]
            ref = targets[fi]
            for si, source in enumerate(sources):
                # The caller's progress line names the language, and the English file when there are several.
                if on_file:
                    on_file(locale, done, len(languages), source.path if reads > 1 else "")
                try:
                    entries = adapter.read(root, ref, source)
                except base.MissingResourceError as exc:
                    # A locale file that does not exist stores no translation.
                    # A missing English file is different: nothing can be judged.
                    if not (root / source.path).is_file():
                        raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
                    continue
                except base.AdapterError as exc:
                    raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
                read += 1
                if ref.locale not in tiers:
                    tiers[ref.locale] = _tiers(root, ref.locale)
                for entry in entries:
                    # No stored value: nothing a check could fail.
                    if entry.value is None:
                        continue
                    sid = StringId(ref.path, entry.key, ref.locale)
                    # Fix (owner report 2026-12-10): each store lookup checks its file on disk (one stat), and
                    # two per text cost about 14 s of every preview of contacts (1 million stats). A string with
                    # no known-bad record has no known-bad value, so only those strings are looked up.
                    bad = known_bad.values_for(sid) if sid in bad_sids else frozenset()
                    ctx = validate_context(project, resource, entry, ref.locale, bad)
                    # The same kept hard findings as levels list (validate_memo): the preview is step 4 of the
                    # Review check and judged every stored text again on each run.
                    found = [f for f in validate_memo.shared().hard(entry.english, entry.value, ctx)
                             if f.check_id in wanted]
                    if not found:
                        continue
                    # Accepted findings are looked up only for a text that fails a previewed check (same as _row).
                    accepted = protected.accepted_findings(sid, entry.value)
                    found = [f for f in found if f.check_id not in accepted]
                    if not found:
                        continue
                    items = [bl.Item(ref.path, entry.key, ref.locale, entry.value, f) for f in found]
                    # Level and "recorded" come from the same function as `levels list`.
                    row = _row(config, resource, ref, entry, by_string)
                    protection = protected.protection(sid)
                    tier = (protection.tier if protection
                            else tiers[ref.locale].get((sid, value_hash(entry.value)), ""))
                    # The gate fails on any one finding the baseline does not hold.
                    effects = {"gate" if bl.new_items(items, baseline) else "baselined"}
                    if row.recorded:
                        effects.add("kept")
                    elif row.level == "failed":
                        effects.add("level")
                    # Human values are never invalidated automatically (plan 8.2).
                    if protection is not None or tier in prov.HUMAN_TIERS:
                        effects.add("protected")
                    # Two English files (or resources) can hold the same ID for one language file; the config
                    # position settles those ties, so the order never depends on how the files were looped.
                    found_rows.append(((ref.path, entry.key, ref.locale, ri, si), PreviewRow(
                        ref.path, entry.key, ref.locale, row.level, row.recorded, tier,
                        tuple(dict.fromkeys(f.check_id for f in found)),
                        tuple(f"{f.check_id}: {f.detail}" for f in found),
                        tuple(e for e in EFFECTS if e in effects), entry.english, entry.value)))
    return [row for _, row in sorted(found_rows, key=lambda pair: pair[0])], read


def _tiers(root: Path, locale: str) -> dict[tuple[StringId, str], str]:
    """Provenance tier of each (string, value hash) of one locale; the latest record wins."""
    records = _jsonl.read_records(prov.locale_file(root, locale))
    return {(StringId.of(r), r.get("value_hash")): r.get("tier", "") for r in _jsonl.ordered(records)}


def preview_totals(rows: Iterable[PreviewRow], checks: Iterable[str]) -> dict[str, dict[str, int]]:
    """Strings per check, per locale and per effect (every previewed check and effect listed, 0 included)."""
    by_check = dict.fromkeys(checks, 0)
    by_locale: dict[str, int] = {}
    by_effect = dict.fromkeys(EFFECTS, 0)
    for row in rows:
        for cid in row.checks:
            by_check[cid] += 1
        by_locale[row.locale] = by_locale.get(row.locale, 0) + 1
        for effect in row.effects:
            by_effect[effect] += 1
    return {"check": by_check, "locale": dict(sorted(by_locale.items())), "effect": by_effect}
