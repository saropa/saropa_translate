"""``commit_value``: the only function in the hub that writes a catalog value (contract C6, WS09 tasks 3, 4, 9).

Hub plan 3.9: every catalog write (engine runs, ``set``, review import,
repair tools) goes through here. It refuses before touching the file when:

* the project is read only (``target_paths.is_protected``: saropa_lints and
  any ``SAROPA_TRANSLATE_PROTECTED`` root), whatever command called it;
* the string is ``blocked`` (C12);
* a machine value would replace a protected (manual or reviewed) value or
  an approved level (plan 8.2, C12 invariants);
* the validators (C2) return a hard finding that the owner did not accept
  (plan 3.10, invariant 12);
* the value is the English text (invariant 1; plan 3.9 "never write English
  into a locale file as a translation");
* C12 has no transition for the change.

Then it renders the new file through the adapter (C4; keys not changed stay
byte-identical), backs the file up before its first write in the run, writes
atomically, and records provenance, protection and the level history.

``end_run`` (task 4) re-reads every value the run changed and restores the
pre-run value from the backup on a mismatch.

A locale file that does not exist is refused (``missing_file``), except for
a translation run that passes ``create_missing``: its first value that
passes every check above creates the file, holding that value.

The hub never commits to git (D6); it writes files only.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.project_config import ProjectConfig, Resource
from hub.project_config import load as load_config
from hub.memory import levels as lv
from hub.memory import provenance as prov
from hub.memory._common import StringId, value_hash
from hub.memory.known_bad import KnownBadStore
from hub.memory.protected import ProtectedStore
from hub.validate import HARD, Finding, ValidateContext, validate

from .atomic import atomic_write_bytes
from .backup import RunBackup, default_root, safe_name

# Write-path refusal reasons (not C2 check ids: they are about the string's
# state, not the value's text).
BLOCKED = "blocked"
PROTECTED = "protected"
APPROVED = "approved"
ENGLISH_COPY = "english_copy"
HARD_FINDING = "hard_finding"
MISSING_FILE = "missing_file"
UNKNOWN_KEY = "unknown_key"
SOURCE_LOCALE = "source_locale"
ACCEPT_REFUSED = "accept_refused"
LEVEL_REFUSED = "level_refused"
# The project itself is read only (target_paths.is_protected); nothing is written into it.
PROTECTED_FOLDER = "protected_folder"
# The one write-path reason the owner may override with --accept-finding,
# like a C2 id (an English value the owner wants, such as a brand name).
ACCEPTABLE_REASONS = (ENGLISH_COPY,)
# Reason recorded when the owner sets a value without giving one; C12 asks
# for a reason on owner writes over failed or outdated strings.
OWNER_SET_REASON = "value set by the owner"


@dataclass(frozen=True)
class ProjectRef:
    """One project as the write path needs it (C6).

    Fields:
        name: project name (a safe folder name; used for the backup folder).
        root: project root folder.
        config: the validated project config (WS07 ``hub.project_config``):
            resources, dnt terms, parity exceptions, identical-allowed keys.
        backup_root: backup root; None means ``%LOCALAPPDATA%`` (plan 6.6).
    """

    name: str
    root: Path
    config: ProjectConfig
    backup_root: Path | None = None

    @classmethod
    def load(cls, root: Path, name: str | None = None, backup_root: Path | None = None,
             fallback: Path | None = None) -> ProjectRef:
        """Read ``<root>/.saropa-translate/config`` through WS07's loader (ConfigError on any problem).

        *fallback* is the tool's own copy of the settings (``Target.hub_config``),
        read when the project has no file of its own. Integrator fix: without it,
        every command built on this refused a project that ``health`` had found
        and registered (its settings live only in the tool's data folder), so the
        Review tab failed on a new user's first project.
        """
        config = load_config(Path(root), name, fallback=fallback)
        return cls(config.name, Path(root), config, backup_root)


def validate_context(project: ProjectRef, resource: Resource, entry, locale: str, known_bad) -> ValidateContext:
    """The C2 context of one value, from the project config (same fields WS07's audit uses)."""
    return ValidateContext(
        locale=locale, profile=resource.profile or entry.profile, dnt_terms=project.config.dnt_terms,
        parity_exception=project.config.parity_exception(resource.name, entry.key, locale),
        known_bad_values=known_bad)


class RefusedWrite(Exception):
    """The value was not written (C6). ``findings`` are the C2 hard findings, if any.

    ``reasons`` adds the write-path causes (``blocked``, ``protected``, ...),
    so a refusal with no finding still says why.
    """

    def __init__(self, message: str, findings: Sequence[Finding] = (), reasons: Sequence[str] = ()) -> None:
        """Keep the findings and reasons; the message names both."""
        super().__init__(message)
        self.findings: list[Finding] = list(findings)
        self.reasons: list[str] = list(reasons) or ([HARD_FINDING] if findings else [])


@dataclass(frozen=True)
class CommitResult:
    """What ``commit_value`` did.

    Fields:
        changed: True when the file bytes changed.
        path: project-relative path of the catalog file.
        previous: the value before (None when the key was absent).
        value: the value now (None when removed).
        soft_findings: soft findings on the value (reported, not blocking).
        level_from, level_to: the C12 level before and after.
        backup: the run backup of the file, when one was made.
    """

    changed: bool
    path: str
    previous: str | None
    value: str | None
    soft_findings: tuple[Finding, ...] = ()
    level_from: str = "missing"
    level_to: str = "missing"
    backup: Path | None = None


@dataclass
class _Change:
    """One value a run changed, for the run-end re-verify."""

    project: ProjectRef
    resource: adapter_base.ResourceRef
    source: adapter_base.ResourceRef
    key: str
    file_key: str
    expected: str | None
    before_run: str | None


@dataclass
class _Run:
    """State of one run: backups and level stores per project and every change in order."""

    run_id: str
    backups: dict[str, RunBackup] = field(default_factory=dict)
    changes: list[_Change] = field(default_factory=list)
    # One level store per project root for the whole run (see _level_store).
    levels: dict[Path, lv.LevelStore] = field(default_factory=dict)
    # (project name, resource path, locale, key) -> the value before the run's first change of it.
    originals: dict[tuple[str, str, str, str], str | None] = field(default_factory=dict)


# Open runs by id. A run starts at its first commit_value and ends at end_run.
_RUNS: dict[str, _Run] = {}


def _resolve(project: ProjectRef, resource: adapter_base.ResourceRef):
    """The adapter module, the English refs and the config resource for *resource*.

    The ref must be one the adapter discovers from the config: a hand-built
    ref pointing elsewhere is refused (writes stay inside configured files).
    """
    adapter = get_adapter(resource.adapter)
    for res in project.config.resources:
        # Only resources of the same adapter can describe this file.
        if res.adapter != resource.adapter:
            continue
        refs = adapter.discover(project.root, res.cfg)
        if any(r.path == resource.path and r.locale == resource.locale for r in refs):
            return adapter, [r for r in refs if r.is_source], res
    raise RefusedWrite(f"{resource.path} [{resource.locale}] is not a configured resource of {project.name}",
                       reasons=[UNKNOWN_KEY])


def _absent(project: ProjectRef, resource, source) -> bool:
    """True when *resource*'s locale file does not exist but its English file does (a file a run may create)."""
    root = Path(project.root)
    return not (root / resource.path).exists() and (root / source.path).is_file()


def _entry(project: ProjectRef, adapter, resource, sources, key: str, create_missing: bool = False):
    """(entry, source ref) for *key*; RefusedWrite when the file or key is missing.

    With *create_missing*, a locale file that does not exist yet reads as one
    with no values (every key missing), so the first real translation can
    create it; the English file itself must still exist.
    """
    for source in sources:
        try:
            entries = adapter.read(project.root, resource, source)
        except adapter_base.MissingResourceError as exc:
            # Only a translation run asks for this; any other writer still refuses (a set or an
            # import into a file that is not there is a migration step, WS09 open item).
            if not (create_missing and _absent(project, resource, source)):
                raise RefusedWrite(f"{exc}; create the locale file first", reasons=[MISSING_FILE]) from exc
            entries = [adapter_base.Entry(e.key, e.english, None, e.profile, e.meta)
                       for e in adapter.read(project.root, source, source)]
        for entry in entries:
            if entry.key == key:
                return entry, source
    raise RefusedWrite(f"key {key!r} is not in the English source of {resource.path}", reasons=[UNKNOWN_KEY])


def _run(run_id: str) -> _Run:
    """The open run *run_id*, started on first use."""
    safe_name(run_id, "run id")
    return _RUNS.setdefault(run_id, _Run(run_id))


def _backup(run: _Run, project: ProjectRef) -> RunBackup:
    """The run's backup folder for *project*."""
    # One RunBackup per project and run; the root is fixed at first use.
    if project.name not in run.backups:
        root = project.backup_root if project.backup_root is not None else default_root()
        run.backups[project.name] = RunBackup(Path(root), project.name, run.run_id)
    return run.backups[project.name]


def _level_store(run: _Run, project: ProjectRef) -> lv.LevelStore:
    """The run's level history of *project*.

    Fix: a new store per value parsed the whole ``levels.jsonl`` every time, so the model waited
    longer with every string of a run. The kept store still checks the file on every question,
    so a change by another process is seen.
    """
    root = Path(project.root)
    # Made at the run's first value for this project, reused for the rest of the run.
    if root not in run.levels:
        run.levels[root] = lv.LevelStore.for_project(root)
    return run.levels[root]


def _actor_kind(provenance: prov.Provenance) -> str:
    """C12 actor kind of a write: owner, engine or import (the provenance actor)."""
    return provenance.actor


def commit_value(project: ProjectRef, resource: adapter_base.ResourceRef, key: str, locale: str,
                 value: str | None, provenance: prov.Provenance, *, run_id: str,
                 accept_finding: tuple[str, str] | None = None,
                 reason: str | None = None, action_id: str | None = None,
                 create_missing: bool = False) -> CommitResult:
    """Validate and write one catalog value, or raise RefusedWrite (C6).

    *create_missing* (translation runs only) lets the first value that passes
    every check create a locale file that does not exist yet: the file is
    born holding that real translation, never empty and never an English
    copy, and the run backup records it as absent so a run-end restore
    deletes it again.

    ``value=None`` removes the key, so the app shows English (D14).
    ``accept_finding=(finding_id, reason)`` is the owner override of plan
    3.11, stored in ``protected.jsonl``. *reason* (WS09 addition to C6) is
    the C12 history reason for owner actions that need one; *action_id*
    (also additive) ties the level record to a bulk ``actions`` row (plan
    8.5), for example a WS07 ``levels clear`` over many strings.

    Every write records the hash of the English it was checked against
    (``source_hash_after`` in the level record, ``source_hash`` in the
    provenance record), so source-change detection (C12 ``outdate``) can
    tell when the English moved on.
    """
    # Fix: a read-only project (saropa_lints) was written by any caller that skipped its own check
    # (``set`` wrote values and acceptance records into it). The one write path now refuses it first,
    # before any store under the project is opened, so no caller can forget.
    if is_read_only(project.root):
        raise RefusedWrite(f"{project.name} is read only (protected); nothing is written into it",
                           reasons=[PROTECTED_FOLDER])
    # The English file is the source of truth; translations never write it.
    if resource.is_source or locale != resource.locale:
        raise RefusedWrite(f"{resource.path} is not the {locale} file", reasons=[SOURCE_LOCALE])
    run = _run(run_id)
    adapter, sources, res = _resolve(project, resource)
    entry, source = _entry(project, adapter, resource, sources, key, create_missing)
    sid = StringId(resource.path, key, locale)
    protected = ProtectedStore.for_project(project.root)
    known_bad = KnownBadStore.for_project(project.root)
    levels = _level_store(run, project)
    previous = entry.value
    # C12 open point 11: a value the hub never recorded counts as translated.
    initial = "translated" if previous is not None else "missing"
    level = levels.level(sid, initial)
    is_owner = provenance.actor == "owner"
    # Blocked strings are never written or cleared until unblocked (C12).
    if level == "blocked":
        raise RefusedWrite(f"{key} [{locale}] is blocked", reasons=[BLOCKED])
    # Nothing to do; an override on the current value still gets recorded below.
    if value == previous and accept_finding is None:
        return CommitResult(False, resource.path, previous, value, (), level, level, None)
    if not is_owner:
        # Plan 8.2 and C12: the machine never overwrites approved levels.
        if lv.is_approved(level):
            raise RefusedWrite(f"{key} [{locale}] is {level}; the machine does not overwrite it",
                               reasons=[APPROVED])
        # Plan 3.11: manual and reviewed values are never overwritten by the machine.
        if protected.protection(sid) is not None:
            raise RefusedWrite(f"{key} [{locale}] holds a protected human value", reasons=[PROTECTED])
    if accept_finding is not None and not is_owner:
        raise RefusedWrite("only the owner can accept a finding", reasons=[ACCEPT_REFUSED])
    soft: tuple[Finding, ...] = ()
    accepted_now: str | None = None
    if value is not None:
        soft, accepted_now = _check_value(project, res, sid, entry, value, protected, known_bad, accept_finding)
    rec = _plan_level(levels, sid, level, value, previous, provenance, reason, accept_finding,
                      value_hash(entry.english), action_id)
    new_bytes = None
    changed = value != previous
    path = Path(project.root) / resource.path
    backup_path = None
    # Only reached with create_missing: _entry refuses a missing file otherwise.
    created = changed and not path.exists()
    if changed:
        # A new file is rendered from an empty catalog of the format, so the value lands as it
        # would in an existing file; nothing is on disk until the atomic write below.
        original = _empty_catalog(project, resource, source) if created else path.read_bytes()
        try:
            new_bytes = adapter.render(original, {adapter_base.file_key(entry): value})
        except adapter_base.AdapterError as exc:
            raise RefusedWrite(f"cannot render {resource.path}: {exc}", reasons=[MISSING_FILE]) from exc
        backup = _backup(run, project)
        # Invariant 4: the backup exists before the first write of the run (an absent file is
        # recorded as absent, so a restore removes the file the run created).
        backup_path = backup.ensure(project.root, resource.path)
        if created:
            path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(path, new_bytes)
    try:
        _record(project, sid, provenance, value, previous, run_id, protected, levels, rec,
                accept_finding, accepted_now, is_owner, value_hash(entry.english))
    except BaseException:
        # History could not be written: put the file back so disk and
        # history agree, then report the failure.
        if created:
            # The file did not exist before: "back" means gone.
            path.unlink(missing_ok=True)
        elif changed:
            atomic_write_bytes(path, original)
        raise
    if changed:
        run.changes.append(_Change(project, resource, source, key, adapter_base.file_key(entry), value,
                                   _before_run(run, project, resource, key, previous)))
    return CommitResult(changed, resource.path, previous, value, soft, rec["level_from"] if rec else level,
                        rec["level_to"] if rec else level, backup_path)


def _empty_catalog(project: ProjectRef, resource: adapter_base.ResourceRef, source: adapter_base.ResourceRef) -> bytes:
    """The bytes a new locale file starts from, with the English file's line endings (``create.empty_catalog``)."""
    # Imported late: create.py imports this module, so a top-level import would be circular.
    from .create import empty_catalog  # noqa: PLC0415

    newline = "\r\n" if b"\r\n" in adapter_base.read_bytes(project.root, source) else "\n"
    return empty_catalog(resource.adapter, resource, newline)


def is_read_only(root: Path) -> bool:
    """True when nothing may be written into the project at *root* (``target_paths.is_protected``)."""
    # One rule for every caller: the write gate's own check (hub.write.approval), so the two never drift.
    from .approval import is_read_only as _read_only  # noqa: PLC0415

    return _read_only(root)


def _judge(project, res, sid, entry, value, known_bad):
    """``(findings, hard findings, blocking ids)`` of *value*: C2 plus the English-copy rule.

    Shared by the write and by :func:`blocking_findings`, so an acceptance
    recorded without a write is checked exactly as a write would be.
    """
    ctx = validate_context(project, res, entry, sid.locale, known_bad.values_for(sid))
    findings = validate(entry.english, value, ctx)
    hard = [f for f in findings if f.severity == HARD]
    blocking_ids = [f.check_id for f in hard]
    # Invariant 1 / plan 3.9: English is not a translation, unless the
    # config's identical_allowed covers the key (brand names, codes).
    if (value.strip() and value.strip() == entry.english.strip()
            and not project.config.identical_ok(res.name, sid.key, sid.locale)):
        blocking_ids.append(ENGLISH_COPY)
    return findings, hard, blocking_ids


def blocking_findings(project: ProjectRef, resource: adapter_base.ResourceRef, key: str, locale: str,
                      value: str) -> tuple[list[str], list[Finding]]:
    """``(blocking ids, hard findings)`` of *value* for *key*, judged as ``commit_value`` would. Read only.

    For an "It's fine" on a read-only project: the acceptance is stored in
    the tool's data folder without a write, and must still name a finding
    the value really has (an id it lacks would silently accept a future defect).
    """
    adapter, sources, res = _resolve(project, resource)
    entry, _source = _entry(project, adapter, resource, sources, key)
    sid = StringId(resource.path, key, locale)
    _findings, hard, blocking_ids = _judge(project, res, sid, entry, value, KnownBadStore.for_project(project.root))
    return blocking_ids, hard


def _check_value(project, res, sid, entry, value, protected, known_bad, accept_finding):
    """Run C2 validation and the English-copy rule; return (soft findings, accepted id) or raise."""
    findings, hard, blocking_ids = _judge(project, res, sid, entry, value, known_bad)
    accepted = set(protected.accepted_findings(sid, value))
    accepted_now = None
    if accept_finding is not None:
        fid, why = accept_finding
        # Plan 3.11: the override needs a reason.
        if not why or not why.strip():
            raise RefusedWrite("--accept-finding needs --reason", reasons=[ACCEPT_REFUSED])
        # An id that is not among this value's findings would accept nothing
        # now and silently accept a future defect.
        if fid not in blocking_ids:
            raise RefusedWrite(f"{fid!r} is not a finding of this value (found: {blocking_ids or 'none'})",
                               findings=hard, reasons=[ACCEPT_REFUSED])
        accepted.add(fid)
        accepted_now = fid
    left = [i for i in blocking_ids if i not in accepted]
    if left:
        left_findings = [f for f in hard if f.check_id in left]
        reasons = ([HARD_FINDING] if left_findings else []) + ([ENGLISH_COPY] if ENGLISH_COPY in left else [])
        detail = "; ".join(f"{f.check_id}: {f.detail}" for f in left_findings)
        if ENGLISH_COPY in left:
            detail = "; ".join(x for x in (detail, f"{ENGLISH_COPY}: the value is the English text") if x)
        raise RefusedWrite(f"refused {sid.key} [{sid.locale}]: {detail}", findings=left_findings, reasons=reasons)
    soft = tuple(f for f in findings if f.severity != HARD)
    return soft, accepted_now


def _plan_level(levels, sid, level, value, previous, provenance, reason, accept_finding, source_hash, action_id):
    """The C12 history record this write will append (checked now, appended after the write).

    *source_hash* is the hash of the English the value was validated
    against; WS07's ``levels detect`` compares it with the current English
    (WS07 open item 13).
    """
    kind = _actor_kind(provenance)
    owner_reason = reason or (accept_finding[1] if accept_finding else None) or OWNER_SET_REASON
    try:
        if value is None:
            # No value and nothing on disk: nothing changes, nothing to record.
            if previous is None:
                return None
            if level == "failed":
                finding_id = _last_finding(levels, sid)
                actor = "owner" if kind == "owner" else "validator"
                return levels.transition(sid, lv.REMOVE_FAILED, actor, provenance.engine or provenance.actor,
                                         reason=reason or f"failed value removed ({finding_id})",
                                         finding_id=finding_id, value_before=previous, keep_text=True,
                                         level_from=level, action_id=action_id, dry_run=True)
            # Any other removal is the owner's clear (WS09 row).
            return levels.transition(sid, lv.CLEAR, kind, provenance.actor, reason=reason,
                                     value_before=previous, level_from=level, action_id=action_id,
                                     dry_run=True)
        # Same value (an override recorded on the current value): no level change.
        if value == previous:
            return None
        return levels.transition(sid, lv.WRITE, kind, provenance.engine or provenance.actor,
                                 reason=owner_reason if kind == "owner" else reason,
                                 value_before=previous, value_after=value, level_from=level,
                                 source_hash_before=_known_source(levels, sid), source_hash_after=source_hash,
                                 action_id=action_id, dry_run=True)
    except lv.TransitionRefused as exc:
        raise RefusedWrite(f"{sid.key} [{sid.locale}]: {exc}", reasons=[LEVEL_REFUSED]) from exc


def _known_source(levels, sid) -> str | None:
    """Newest English hash recorded for *sid* (the source the previous value was written against)."""
    for rec in reversed(levels.history(sid)):
        # Records without a source hash (block, queue, older writes) say nothing about the English.
        if rec.get("source_hash_after"):
            return rec["source_hash_after"]
    return None


def _last_finding(levels, sid) -> str | None:
    """Finding id of the latest ``fail`` record of *sid* (the cause of the removal)."""
    for rec in reversed(levels.history(sid)):
        # The fail record carries the finding id C12 requires for removal.
        if rec["action"] == lv.FAIL:
            return rec.get("finding_id")
    return None


def _record(project, sid, provenance, value, previous, run_id, protected, levels, rec,
            accept_finding, accepted_now, is_owner, source_hash):
    """Append provenance, protection and level history for a write that succeeded."""
    # A same-value override writes no bytes and so no provenance record.
    if value != previous:
        prov.record(project.root, sid, provenance, value, previous, run_id, source_hash=source_hash)
    if accepted_now is not None:
        # locks: accepting on an unchanged, unprotected value is what protects it, so
        # undoing the acceptance may lift that protection again.
        protected.accept_finding(sid, value, accepted_now, accept_finding[1], provenance.actor,
                                 locks=value == previous and protected.protection(sid) is None)
    # Plan 3.11: owner values are protected so the next run does not overwrite them.
    if is_owner and value is not None and (value != previous or accepted_now is not None):
        tier = provenance.tier if provenance.is_human else "manual"
        protected.protect(sid, value, tier, provenance.actor)
    if rec is not None:
        levels.append(rec)


def _before_run(run: _Run, project, resource, key, previous):
    """The value before the run: the first change of this key in the run, else *previous*."""
    # Looked up, not searched in run.changes: walking every change for every value grew with the run.
    # setdefault keeps the earliest value, which is the pre-run one.
    return run.originals.setdefault((project.name, resource.path, resource.locale, key), previous)


@dataclass(frozen=True)
class RunReport:
    """Result of the run-end re-verify (plan 3.10 "Run end")."""

    run_id: str
    verified: int
    restored: tuple[str, ...]   # one report line per restored value

    @property
    def ok(self) -> bool:
        """True when every changed value was found on disk as written."""
        return not self.restored


def end_run(run_id: str) -> RunReport:
    """Re-read every value the run changed; restore the pre-run value on a mismatch (task 4).

    A key whose file still parses is restored alone (other good changes in
    that file stay). A file that no longer parses is restored whole from
    the run backup. The run is closed either way.
    """
    run = _RUNS.pop(run_id, None)
    # A run that wrote nothing has nothing to verify.
    if run is None:
        return RunReport(run_id, 0, ())
    latest: dict[tuple, _Change] = {}
    for change in run.changes:
        # Only the last write of a key in the run is what must be on disk.
        latest[(change.project.name, change.resource.path, change.key)] = change
    lines: list[str] = []
    whole_restored: set[tuple[str, str]] = set()
    for change in latest.values():
        where = (change.project.name, change.resource.path)
        # The whole file already came back from the backup.
        if where in whole_restored:
            continue
        line = _verify_one(run, change, whole_restored)
        if line:
            lines.append(line)
    return RunReport(run_id, len(latest), tuple(lines))


def _verify_one(run: _Run, change: _Change, whole_restored: set) -> str | None:
    """Verify one changed value; restore and return a report line on mismatch."""
    adapter = get_adapter(change.resource.adapter)
    root = Path(change.project.root)
    label = f"{change.project.name}: {change.resource.path} {change.key} [{change.resource.locale}]"
    try:
        entries = adapter.read(root, change.resource, change.source)
        on_disk = next((e.value for e in entries if e.key == change.key), None)
    except adapter_base.AdapterError as exc:
        # The file no longer parses: only the backup can bring it back.
        _restore_file(run, change)
        whole_restored.add((change.project.name, change.resource.path))
        return f"restored {label} from the run backup: the file no longer reads ({exc})"
    if on_disk == change.expected:
        return None
    path = root / change.resource.path
    try:
        new_bytes = adapter.render(path.read_bytes(), {change.file_key: change.before_run})
        atomic_write_bytes(path, new_bytes)
    except (adapter_base.AdapterError, OSError):
        # Rendering over the tampered file failed: fall back to the whole file.
        _restore_file(run, change)
        whole_restored.add((change.project.name, change.resource.path))
        return f"restored {label} from the run backup: on disk {on_disk!r}, written {change.expected!r}"
    return f"restored {label} to its pre-run value: on disk {on_disk!r}, written {change.expected!r}"


def _restore_file(run: _Run, change: _Change) -> None:
    """Put the whole file back as it was before the run."""
    backup = run.backups[change.project.name]
    data = backup.original_bytes(change.resource.path)
    path = Path(change.project.root) / change.resource.path
    # The run created the file: removing it is the pre-run state.
    if data is None:
        path.unlink(missing_ok=True)
        return
    atomic_write_bytes(path, data)


def open_runs() -> tuple[str, ...]:
    """Ids of runs that wrote and have not ended (for the daemon's shutdown check)."""
    return tuple(_RUNS)
