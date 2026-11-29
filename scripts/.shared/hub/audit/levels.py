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
"""
from __future__ import annotations

import fnmatch
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.adapters import base
from hub.memory import levels as lv
from hub.memory._common import StringId, value_hash
from hub.project_config import ProjectConfig
from hub.validate import HARD, VALIDATOR_VERSION, ValidateContext, validate
from hub.validate.levels import LEVELS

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
OUTDATE_SOURCES = ("translated", "blind_approved", "native_approved")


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


def collect(root: Path, config: ProjectConfig, store: lv.LevelStore | None = None) -> list[Row]:
    """Every string of the project with its level, in config, file and locale order.

    A missing locale file yields ``missing`` rows (every key); an unreadable
    file raises AuditError, as in the audit.
    """
    store = store or lv.LevelStore.for_project(root)
    by_string: dict[StringId, list[dict]] = {}
    for rec in store.records():
        by_string.setdefault(StringId.of(rec), []).append(rec)
    rows: list[Row] = []
    for resource in config.resources:
        adapter = adapters.get(resource.adapter)
        try:
            refs = adapter.discover(root, resource.cfg)
        except base.AdapterError as exc:
            raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
        sources = [r for r in refs if r.is_source]
        for source in sources:
            try:
                english = adapter.read(root, source, source)
            except base.AdapterError as exc:
                raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
            for ref in (r for r in refs if not r.is_source):
                try:
                    entries = adapter.read(root, ref, source)
                except base.MissingResourceError:
                    # No locale file: every key is missing (the audit reports the file).
                    entries = [base.Entry(e.key, e.english, None, e.profile, e.meta) for e in english]
                except base.AdapterError as exc:
                    raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
                for entry in entries:
                    rows.append(_row(config, resource, ref, entry, by_string))
    return rows


def _row(config, resource, ref, entry, by_string) -> Row:
    """One Row: findings, recorded or derived level, source hashes."""
    sid = StringId(ref.path, entry.key, ref.locale)
    history = by_string.get(sid, [])
    hard: tuple[str, ...] = ()
    # Only present values that are not allowed copies of English are validated (audit rule).
    if entry.value is not None and not (entry.value == entry.english
                                        and config.identical_ok(resource.name, entry.key, ref.locale)):
        ctx = ValidateContext(locale=ref.locale, profile=resource.profile or entry.profile,
                              dnt_terms=config.dnt_terms,
                              parity_exception=config.parity_exception(resource.name, entry.key, ref.locale))
        hard = tuple(sorted({f.check_id for f in validate(entry.english, entry.value, ctx) if f.severity == HARD}))
    if history:
        level, recorded = history[-1]["level_to"], True
    elif entry.value is None:
        level, recorded = "missing", False
    else:
        level, recorded = ("failed" if hard else "translated"), False
    return Row(ref.path, entry.key, ref.locale, level, recorded, entry.english, entry.value, hard,
               value_hash(entry.english) or "", _known_source(history), resource.name)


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


def counts(rows: Iterable[Row]) -> dict[str, int]:
    """Strings per level, every C12 level listed (0 included) in C12 order."""
    out = dict.fromkeys(LEVELS, 0)
    for row in rows:
        out[row.level] += 1
    return out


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
    # Clearing a missing string changes nothing.
    if action == "clear" and row.value is None:
        return "no value to clear"
    if action == "approve" and row.findings:
        return f"the value has hard findings ({', '.join(row.findings)}); it cannot be approved"
    level, wanted = row.level, ACTION_MAP[action]
    if action == "clear" and row.level == "failed":
        # commit_value removes a recorded failed value with remove_failed;
        # a failed level only derived here is "translated" to the write path
        # (C12 open point 11), which clears it with the owner's clear row.
        level, wanted = ("failed", lv.REMOVE_FAILED) if row.recorded else ("translated", lv.CLEAR)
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


def apply(the_plan: Plan, project, *, reason: str | None, store: lv.LevelStore | None = None) -> Outcome:
    """Carry out a plan through WS09; every record of one call shares one ``action_id`` (C12 bulk row).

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
    )

    # Only a WS09 project reference carries the backup root the write path needs.
    if not isinstance(project, ProjectRef):
        raise TypeError("apply needs a hub.write.commit.ProjectRef")
    store = store or lv.LevelStore.for_project(project.root)
    out = Outcome(action_id=uuid.uuid4().hex)
    if the_plan.action == "clear":
        run_id = f"levels-clear-{out.action_id[:12]}"
        owner = Provenance(tier="manual", engine=None, model=None, model_digest=None, prompt_version=None,
                           validator_version=VALIDATOR_VERSION, actor="owner")
        ref_of = _refs(project)
        try:
            for row in the_plan.changes:
                try:
                    commit_value(project, ref_of[(row.resource, row.locale)], row.key, row.locale, None, owner,
                                 run_id=run_id, reason=reason, action_id=out.action_id)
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
    return out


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


def mark_outdated(rows: Iterable[Row], store: lv.LevelStore) -> Outcome:
    """Append one ``outdate`` record (actor ``scan``, old and new English hash) per row."""
    out = Outcome(action_id=uuid.uuid4().hex)
    for row in rows:
        try:
            store.transition(row.sid, lv.OUTDATE, SCAN_ACTOR, "levels detect", action_id=out.action_id,
                             source_hash_before=row.known_source_hash, source_hash_after=row.source_hash,
                             value_before=row.value, value_after=row.value)
            out.done.append(row)
        except lv.TransitionRefused as exc:
            out.refused.append((row, str(exc)))
    return out
