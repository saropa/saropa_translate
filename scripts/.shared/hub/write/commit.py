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
* an engine value would replace distinct singular plural wording with the
  ``other`` text (``singular_guard``);
* C12 has no transition for the change.

Then it renders the new file through the adapter (C4; keys not changed stay
byte-identical), backs the file up before its first write in the run, writes
atomically, and records provenance, protection and the level history.

A format that keeps a made-by file beside each language file (saropa.com's
``html_tm``: ``<tag>.prov.json``) gets that file's record for the same key
written in the same step, from the same ``Provenance`` (``_write_made_by``):
backed up in the same run, so Undo and the run-end restore take both back.

``end_run`` (task 4) re-reads every value the run changed and restores the
pre-run value from the backup on a mismatch.

A locale file that does not exist is refused (``missing_file``), except for
a translation run that passes ``create_missing``: its first value that
passes every check above creates the file, holding that value.

The hub never commits to git (D6); it writes files only.
"""
from __future__ import annotations

import contextlib
import functools

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.project_config import ProjectConfig, Resource
from hub.project_config import load as load_config
from hub.memory import levels as lv
from hub.memory import provenance as prov
from hub.memory import tm_sync
from hub.memory._common import StringId, utc_now, value_hash
from hub.memory.echoes import EchoStore
from hub.memory.known_bad import KnownBadStore
from hub.memory.protected import ProtectedStore
from hub.validate import HARD, Finding, ValidateContext, validate
from hub.validate.format import has_words
from hub.variants import varieties as _varieties
from hub.locale_tags import fold as _fold
from hub.locale_tags import language_of as _language_of

from . import singular_guard
from .atomic import atomic_write_bytes
from .backup import BackupError, RunBackup, default_root, safe_name
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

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
# WS27: a variety value was worked out from a base text that is no longer the base file's text.
BASE_CHANGED = "base_changed"
# WS27: the value on disk is no longer the one the caller planned against.
CHANGED_SINCE_PLAN = "changed_since_plan"
# An engine value would replace distinct singular plural wording with the "other" text (singular_guard).
SINGULAR_LOST = "singular_wording_lost"
# WS27 variety writers (Design 5): rule-made values and full-file base copies, plus the adapt tier.
ENGINE_VARIETY_RULES = "variety_rules"
ENGINE_BASE_COPY = "variety_base_copy"
VARIETY_ENGINES: tuple[str, ...] = (ENGINE_VARIETY_RULES, ENGINE_BASE_COPY)
TIER_ADAPTED = "adapted"
# Another writer held this project's write lock for the whole wait (one_writer); nothing was written.
WRITE_BUSY = "write_busy"
# How long a write waits for another process's write to the same project: one write takes well under a second, so
# this only runs out when that process hangs.
WRITE_WAIT = 60.0
# Removal kinds (Design 6c): the owner's or an agent's clear, or a variety writer's prune.
REMOVAL_CLEAR = "clear"
REMOVAL_PRUNE = "variety_prune"
# A person rejects the value's meaning (C12 point 3): removed like a clear, recorded as a rejection.
REMOVAL_REJECT = "reject"
REMOVALS: tuple[str, ...] = (REMOVAL_CLEAR, REMOVAL_PRUNE, REMOVAL_REJECT)
# Catalog-independent history reason of a prune (the screens word it from the action).
PRUNE_REASON = "the variety no longer differs from its base"
# Provenance keys compared to decide whether a revalidation has anything new to record.
_STAMP_KEYS: tuple[str, ...] = ("variety", "base_hash", "rule_rows", "rule_set_hash")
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
        """Read ``<root>/.saropa/translate/config`` through WS07's loader (ConfigError on any problem).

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
        project=project.config.name,
        parity_exception=project.config.parity_exception(resource.name, entry.key, locale),
        known_bad_values=known_bad)


class RefusedWrite(Exception):
    """The value was not written (C6). ``findings`` are the C2 hard findings, if any.

    ``reasons`` adds the write-path causes (``blocked``, ``protected``, ...),
    so a refusal with no finding still says why.
    """

    def __init__(self, message: str, findings: Sequence[Finding] = (), reasons: Sequence[str] = (), *,
                 previous: str | None = None) -> None:
        """Keep the findings and reasons; the message names both.

        *previous* is the text on disk the refusal kept, set only where a
        caller needs it after the refusal (``SINGULAR_LOST``: the park stores
        its hash, so Accept as Is can tell a text changed since the park).
        """
        super().__init__(message)
        self.findings: list[Finding] = list(findings)
        self.reasons: list[str] = list(reasons) or ([HARD_FINDING] if findings else [])
        self.previous: str | None = previous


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
    # The made-by record of the key before the run (html_tm), so a restored value gets its record back too;
    # None when the format keeps no made-by file.
    made_by_before: object = None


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
    # Same key -> the made-by record before the run's first change of it (formats with a made-by file only).
    made_by_originals: dict[tuple[str, str, str, str], object] = field(default_factory=dict)


# Open runs by id. A run starts at its first commit_value and ends at end_run.
_RUNS: dict[str, _Run] = {}


def _resolve(project: ProjectRef, resource: adapter_base.ResourceRef, name: str | None = None):
    """The adapter module, the English refs and the config resource for *resource*.

    The ref must be one the adapter discovers from the config: a hand-built
    ref pointing elsewhere is refused (writes stay inside configured files).
    *name* picks the config resource that owns the value when several list
    the same language file. Fix (review): the first resource listing the
    file always won, so a key of a second resource with its own English file
    was looked up in the wrong English file and refused as unknown.
    """
    adapter = get_adapter(resource.adapter)
    for res in project.config.resources:
        # Only resources of the same adapter can describe this file; a named owner narrows it to that one.
        if res.adapter != resource.adapter or (name is not None and res.name != name):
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


@contextlib.contextmanager
def one_writer(root) -> Iterator[None]:
    """Hold the write lock of the project at *root* for one read-change-write of its files.

    Why: a value is written by reading the whole language file, changing one entry and writing the file back. A
    translation run and an edit made on the Review tab are two processes: without the lock both read the same old
    file, and the second write silently dropped the first one's text.
    """
    # Imported here: hub.settings imports this module (its JSON formatting), so a top-level import is a cycle.
    from hub.settings import lock as hub_lock  # noqa: PLC0415

    held = hub_lock.writing(Path(root), timeout=WRITE_WAIT)
    try:
        held.__enter__()
    except hub_lock.HubBusy as exc:
        raise RefusedWrite("another change to this project's translation files is still being saved, so nothing "
                           "was written; try again when it ends", reasons=[WRITE_BUSY]) from exc
    try:
        yield
    finally:
        held.__exit__(None, None, None)


def _locked_write(function):
    """Run a writer whose first argument is the project under that project's write lock."""
    @functools.wraps(function)
    def run(project, *args, **kwargs):
        """The wrapped writer, one at a time."""
        with one_writer(project.root):
            return function(project, *args, **kwargs)

    return run


@_locked_write
def commit_value(project: ProjectRef, resource: adapter_base.ResourceRef, key: str, locale: str,
                 value: str | None, provenance: prov.Provenance, *, run_id: str,
                 accept_finding: tuple[str, str] | None = None,
                 reason: str | None = None, action_id: str | None = None,
                 create_missing: bool = False, removal: str = REMOVAL_CLEAR,
                 carry: Mapping | None = None, revalidate: bool = False,
                 base_text: str | None = None, rule_rows: Sequence[str] = (),
                 rule_set_hash: str | None = None, expect_previous: object = None,
                 check_previous: bool = False, resource_name: str | None = None,
                 source_path: str | None = None) -> CommitResult:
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

    WS27 (Design 5, 6, 6c), only for a language whose regional varieties are
    active (``hub.variants.varieties.active``):

    * a bare-tag write is stamped with the base ``variety`` and a variety
      write with the ``base_hash`` of the bare file's text for the key, read
      here so no caller can forget; *base_text* (the base a variety writer
      worked from) must equal that text, else ``base_changed``;
    * *carry* (restore, redo restore, repair) is the record of the text put
      back or repaired: its ``variety`` and ``base_hash`` are copied instead
      of computed, so old text is never called current;
    * *removal* ``variety_prune`` removes a machine variety value through
      the ``variety_prune`` level row (engine tier ``rule`` or ``adapted``);
    * *revalidate* with a value equal to the stored text re-judges it
      (guards and validation as for a write), writes no bytes, and records
      the new stamps, plus a ``write`` level record when the level was
      ``outdated`` or ``failed``; nothing is recorded when nothing changed;
    * a variety writer never touches a formerly approved value.

    *rule_rows* and *rule_set_hash* are the rule-layer stamps of the value.
    With *check_previous*, the value on disk must still be *expect_previous*
    (what the caller planned against), else ``changed_since_plan``: a text
    edited by hand between a plan and its write is never overwritten or
    pruned by a decision made about the old text.

    *resource_name* (additive) names the config resource that owns *key*
    when several resources list the same language file (``_resolve``).

    *source_path* (additive) names the English file whose entry for *key*
    is meant (``_only_source``): one ts_registry ID written in two English
    files with different English has one language entry per file.
    """
    # A removal kind the write path does not know would silently become a clear.
    if removal not in REMOVALS:
        raise ValueError(f"unknown removal {removal!r}; one of {REMOVALS}")
    # A prune removes; a prune with a value would be a write under the wrong level row.
    if removal == REMOVAL_PRUNE and value is not None:
        raise ValueError("a variety prune removes the value; pass value=None")
    # The same for a rejection: it removes the value, it never writes one.
    if removal == REMOVAL_REJECT and value is not None:
        raise ValueError("a rejection removes the value; pass value=None")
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
    adapter, sources, res = _resolve(project, resource, resource_name)
    entry, source = _entry(project, adapter, resource, _only_source(sources, source_path), key, create_missing)
    sid = StringId(resource.path, key, locale)
    protected = ProtectedStore.for_project(project.root)
    known_bad = KnownBadStore.for_project(project.root)
    levels = _level_store(run, project)
    previous = entry.value
    # A plan-then-write caller (WS27 variants) decided about the text it read; a different text now
    # means someone changed it meanwhile, and that text was never judged.
    if check_previous and previous != expect_previous:
        raise RefusedWrite(f"{key} [{locale}] changed since it was planned", reasons=[CHANGED_SINCE_PLAN])
    # C12 open point 11: a value the hub never recorded counts as translated.
    initial = "translated" if previous is not None else "missing"
    level = levels.level(sid, initial)
    is_owner = provenance.actor == "owner"
    # Blocked strings are never written or cleared until unblocked (C12).
    if level == "blocked":
        raise RefusedWrite(f"{key} [{locale}] is blocked", reasons=[BLOCKED])
    # WS27 stamps and the base text, before any early return: a revalidation records them too.
    stamps, base_value = _variety_stamps(project, res, resource, sources, key, locale, value, carry, base_text)
    stamps.update(prov.stamps_of(rule_rows=rule_rows, rule_set_hash=rule_set_hash))
    variety_writer = _is_variety_writer(provenance, removal)
    # Nothing to do; an override on the current value still gets recorded below.
    if value == previous and accept_finding is None:
        # WS27 same-value revalidation: an unchanged text can still need new stamps or a level.
        if revalidate and value is not None:
            return _revalidate(project, res, sid, entry, value, level, provenance, protected, known_bad, levels,
                               stamps, base_value, run_id, reason, action_id, is_owner, variety_writer)
        return CommitResult(False, resource.path, previous, value, (), level, level, None)
    if not is_owner:
        _machine_guards(sid, level, levels, protected, variety_writer,
                        bool(entry.meta.get(adapter_base.LEGACY_PROTECTED)))
    # Fix (bugs: infra_translate_one_form_written_from_english_other): a redo wrote French
    # "one{{count} autres dossiers}" (word for word the "other" text) over a value whose "=1" held the only
    # singular wording, and no validator can tell plural wording from singular. Engine writes only: the old
    # value is the evidence, and an owner edit or a restore is a person's or an undo's decision.
    if provenance.actor == "engine":
        lost = _singular_lost(Path(project.root), levels, sid, entry, res, previous, value)
        if lost:
            raise RefusedWrite(f"{key} [{locale}]: the new text says {', '.join(lost)} with the same words as "
                               f"'other', dropping the singular wording the old text had; the old text is kept",
                               # The kept text goes with the refusal: its park pins it, so Accept as Is
                               # (``set --accept-held``) never writes over a text changed since.
                               reasons=[SINGULAR_LOST], previous=previous)
    if accept_finding is not None and not is_owner:
        raise RefusedWrite("only the owner can accept a finding", reasons=[ACCEPT_REFUSED])
    soft: tuple[Finding, ...] = ()
    accepted_now: str | None = None
    if value is not None:
        soft, accepted_now = _check_value(project, res, sid, entry, value, protected, known_bad, accept_finding,
                                          _copy_base(provenance, base_value))
    rec = _plan_level(levels, sid, level, value, previous, provenance, reason, accept_finding,
                      value_hash(entry.english), action_id, removal, stamps.get("base_hash"))
    new_bytes = None
    changed = value != previous
    path = Path(project.root) / resource.path
    backup_path = None
    # Only reached with create_missing: _entry refuses a missing file otherwise.
    created = changed and not path.exists()
    if changed:
        # A new file is rendered from an empty catalog of the format, so the value lands as it
        # would in an existing file; nothing is on disk until the atomic write below.
        original = _empty_catalog(project, resource, source) if created else safe_read.read_bytes(path, "commit.commit_value")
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
    made_by = None
    try:
        # The made-by record goes with the value it describes, in the same run backup (html_tm only).
        if changed:
            made_by = _write_made_by(run, project, adapter, resource, adapter_base.file_key(entry), value,
                                     provenance)
        _record(project, sid, provenance, value, previous, run_id, protected, levels, rec,
                accept_finding, accepted_now, is_owner, value_hash(entry.english), stamps)
    except BaseException:
        # History (or the made-by record) could not be written: put the files back so disk and
        # history agree, then report the failure.
        if created:
            # The file did not exist before: "back" means gone.
            path.unlink(missing_ok=True)
        elif changed:
            atomic_write_bytes(path, original)
        _undo_made_by(project, made_by)
        raise
    if changed:
        run.changes.append(_Change(project, resource, source, key, adapter_base.file_key(entry), value,
                                   _before_run(run, project, resource, key, previous),
                                   made_by[2] if made_by else None))
    # WS12 wiring (tm_hub_wiring plan, step 1): a written value goes to the translation memory, after the
    # file and its history are saved, so the memory never holds a value the catalog does not. A removal sends
    # nothing here: its level record (remove_failed, clear) reaches the memory through LevelStore.append.
    if changed and value is not None:
        tm_sync.record_write(project.name, resource.path, key, locale, entry.english, value, provenance,
                             rec["level_to"] if rec else level)
    return CommitResult(changed, resource.path, previous, value, soft, rec["level_from"] if rec else level,
                        rec["level_to"] if rec else level, backup_path)


def _only_source(sources: list, source_path: str | None) -> list:
    """*sources* narrowed to the English file *source_path* names; all of them when it names none.

    Why: ``_entry`` takes the first English file that defines the key, so the
    language entry of a second English file with other English for the same
    ID (ts_registry) could never be reached. An unknown path leaves no file,
    so the write is refused as an unknown key rather than aimed elsewhere.
    """
    if not source_path:
        return sources
    wanted = source_path.replace("\\", "/")
    return [s for s in sources if s.path == wanted]


def check_clear(project: ProjectRef, resource: adapter_base.ResourceRef, key: str, locale: str,
                provenance: prov.Provenance, *, resource_name: str | None = None,
                source_path: str | None = None) -> None:
    """Raise the RefusedWrite ``commit_value`` would raise for removing *key* now; writes nothing.

    Why: several text IDs can read one language entry (ts_registry bundles are
    keyed by the English). Removing it through one ID deletes it for all, so a
    caller asks first whether any of them is refused (blocked, approved,
    protected). Fix (review): the second ID's refusal came after the first had
    already deleted the entry it protects. The guards are the ones
    ``commit_value`` applies before writing a removal (value None), in its order.
    """
    # Same order as commit_value: the project, the file, the key, then the value's level.
    if is_read_only(project.root):
        raise RefusedWrite(f"{project.name} is read only (protected); nothing is written into it",
                           reasons=[PROTECTED_FOLDER])
    if resource.is_source or locale != resource.locale:
        raise RefusedWrite(f"{resource.path} is not the {locale} file", reasons=[SOURCE_LOCALE])
    adapter, sources, _res = _resolve(project, resource, resource_name)
    # The same English file commit_value would be pointed at (*source_path*), so the check asks about that entry.
    entry, _source = _entry(project, adapter, resource, _only_source(sources, source_path), key)
    # Nothing on disk: removing it changes nothing, so commit_value returns before any value guard.
    if entry.value is None:
        return
    sid = StringId(resource.path, key, locale)
    levels = lv.LevelStore.for_project(Path(project.root))
    level = levels.level(sid, "translated")
    # Blocked strings are never cleared until unblocked (C12), whoever asks.
    if level == "blocked":
        raise RefusedWrite(f"{key} [{locale}] is blocked", reasons=[BLOCKED])
    # A machine (agent) removal also stops at approved and protected values, as in commit_value.
    if provenance.actor != "owner":
        _machine_guards(sid, level, levels, ProtectedStore.for_project(project.root), False,
                        bool(entry.meta.get(adapter_base.LEGACY_PROTECTED)))


def _machine_guards(sid: StringId, level: str, levels: lv.LevelStore, protected: ProtectedStore,
                    variety_writer: bool, legacy_protected: bool = False) -> None:
    """Refuse a machine write over an approved, protected or (for variety writers) formerly approved value."""
    # Plan 8.2 and C12: the machine never overwrites approved levels.
    if lv.is_approved(level):
        raise RefusedWrite(f"{sid.key} [{sid.locale}] is {level}; the machine does not overwrite it",
                           reasons=[APPROVED])
    # Plan 3.11: manual and reviewed values are never overwritten by the machine.
    if protected.protection(sid) is not None:
        raise RefusedWrite(f"{sid.key} [{sid.locale}] holds a protected human value", reasons=[PROTECTED])
    # An older made-by record (saropa.com manual, dictionary or cognate) marks the value as curated although
    # the hub never recorded a protection for it: it is held the same way, so a first run cannot overwrite it.
    if legacy_protected:
        raise RefusedWrite(f"{sid.key} [{sid.locale}] holds a value its own project marked as curated",
                           reasons=[PROTECTED])
    # WS27 Design 6: an approved value later outdated still counts as approved for the variety
    # writers, which would otherwise rewrite or prune it once the approved guard above lets go.
    if variety_writer and lv.was_approved(levels.history(sid)):
        raise RefusedWrite(f"{sid.key} [{sid.locale}] was approved before it went out of date; only the owner "
                           f"changes it", reasons=[APPROVED])


def machine_write_refusal(project: ProjectRef, resource_path: str, key: str, locale: str) -> str | None:
    """Why a machine may not rewrite the text of *key* in *resource_path*, or None when it may.

    The same guards ``commit_value`` applies to a machine write (blocked, approved, protected human value),
    asked without writing, for whole-file fixes that cannot go through ``commit_value`` (the placeholder
    cleanup also edits ``@key`` metadata). One source for the guard, so such a fix never writes a text
    ``commit_value`` would refuse. ARB files carry no legacy-curated marker (html_tm only), so none is passed.
    """
    sid = StringId(resource_path, key, locale)
    levels = lv.LevelStore.for_project(Path(project.root))
    level = levels.level(sid, "translated")
    if level == "blocked":
        return BLOCKED
    try:
        _machine_guards(sid, level, levels, ProtectedStore.for_project(project.root), False, False)
    except RefusedWrite as exc:
        return exc.reasons[0] if exc.reasons else PROTECTED
    return None


def _is_variety_writer(provenance: prov.Provenance, removal: str) -> bool:
    """True for the WS27 variety writers: rule-made values, base copies, the adapt tier and prunes."""
    return (provenance.engine in VARIETY_ENGINES or provenance.tier == TIER_ADAPTED
            or removal == REMOVAL_PRUNE)


def _copy_base(provenance: prov.Provenance, base_value: str | None) -> str | None:
    """The base text a full-file base copy may equal even when it equals the English, else None."""
    # Only a base copy is exempt from the English-copy rule (Design 6): it copies the base as it is.
    return base_value if provenance.engine == ENGINE_BASE_COPY else None


def _variety_stamps(project: ProjectRef, res: Resource, resource: adapter_base.ResourceRef, sources, key: str,
                    locale: str, value: str | None, carry: Mapping | None,
                    base_text: str | None) -> tuple[dict, str | None]:
    """``(WS27 stamps, base text)`` of one write; both empty unless the language's varieties are active.

    A bare tag's text is stamped with the base variety; a variety-made or
    same-as-base tag's write with the hash of the bare file's text for the
    key. *carry* replaces both with the stamps of the record it names.
    """
    code = _language_of(locale)
    # Inactive language (no explicit base yet, English, or no varieties): today's records, unchanged.
    if not _varieties.active(project.config, code):
        return {}, None
    is_bare = _fold(locale) == code
    kind = None if is_bare else _varieties.classify(project.config, res, locale)
    # Neither the bare catalog nor a base-covered region tag (a script variety, an unknown region).
    if not is_bare and kind not in (_varieties.VARIETY_MADE, _varieties.SAME_AS_BASE):
        return {}, None
    base_value = None if is_bare else _base_value(project, res, resource, sources, key, code)
    # A variety writer worked from this base text; a base that moved meanwhile would stamp a lie.
    if base_text is not None and base_text != base_value:
        raise RefusedWrite(f"{key} [{locale}]: the base text changed since the value was worked out",
                           reasons=[BASE_CHANGED])
    if carry is not None:
        # Carried stamps: a restored or repaired text keeps the variety and base it was judged against.
        return {k: carry[k] for k in prov.CARRIED_KEYS if carry.get(k) is not None}, base_value
    if is_bare:
        # A removal writes no text, so it has no variety to claim.
        return (prov.stamps_of(variety=_varieties.base_for(project.config, code)) if value is not None else {},
                None)
    return prov.stamps_of(base_hash=value_hash(base_value)), base_value


def _base_value(project: ProjectRef, res: Resource, resource: adapter_base.ResourceRef, sources, key: str,
                code: str) -> str | None:
    """The bare file's text for *key* in the same resource, or None when the bare file lacks it."""
    bare = _varieties.bare_tag(res, code)
    # classify() only names base-covered tags in a resource that lists the bare tag; a guard all the same.
    if bare is None:
        return None
    adapter = get_adapter(resource.adapter)
    for ref in adapter.discover(project.root, res.cfg):
        # Only the bare tag's own locale files hold base texts.
        if ref.is_source or ref.locale != bare:
            continue
        for source in sources:
            try:
                entries = adapter.read(project.root, ref, source)
            except adapter_base.AdapterError:
                # A missing or unreadable bare file has no base text for this key.
                continue
            for entry in entries:
                if entry.key == key:
                    return entry.value
    return None


def _revalidate(project, res, sid, entry, value, level, provenance, protected, known_bad, levels, stamps,
                base_value, run_id, reason, action_id, is_owner, variety_writer) -> CommitResult:
    """Re-judge an unchanged text (WS27 Design 5): new stamps and, from outdated or failed, a level record.

    Same guards and validation as a write; no bytes and no backup. Writes
    nothing at all when the newest record already has these stamps, tier
    and engine and the level needs no change.
    """
    if not is_owner:
        _machine_guards(sid, level, levels, protected, variety_writer,
                        bool(entry.meta.get(adapter_base.LEGACY_PROTECTED)))
    soft, _accepted = _check_value(project, res, sid, entry, value, protected, known_bad, None,
                                   _copy_base(provenance, base_value))
    newest = prov.latest(project.root, sid)
    same = (newest is not None and newest.get("tier") == provenance.tier
            and newest.get("engine") == provenance.engine
            and all(newest.get(k) == stamps.get(k) for k in _STAMP_KEYS))
    # The text now passes every check, so an outdated or failed level returns to translated.
    needs_level = level in ("outdated", "failed")
    if same and not needs_level:
        return CommitResult(False, sid.resource, value, value, soft, level, level, None)
    rec = None
    if needs_level:
        kind = _actor_kind(provenance)
        try:
            rec = levels.transition(sid, lv.WRITE, kind, provenance.engine or provenance.actor,
                                    reason=(reason or OWNER_SET_REASON) if kind == "owner" else reason,
                                    value_before=value, value_after=value, level_from=level,
                                    source_hash_before=_known_source(levels, sid),
                                    source_hash_after=value_hash(entry.english), action_id=action_id,
                                    dry_run=True)
        except lv.TransitionRefused as exc:
            raise RefusedWrite(f"{sid.key} [{sid.locale}]: {exc}", reasons=[LEVEL_REFUSED]) from exc
    prov.record(project.root, sid, provenance, value, value, run_id, source_hash=value_hash(entry.english),
                stamps=stamps, revalidated=True)
    # The owner keeping a text as is confirms it, which protects it like any owner value.
    if is_owner and protected.protection(sid) is None:
        protected.protect(sid, value, provenance.tier if provenance.is_human else "manual", provenance.actor)
    if rec is not None:
        levels.append(rec)
    return CommitResult(False, sid.resource, value, value, soft, level, rec["level_to"] if rec else level, None)


def _empty_catalog(project: ProjectRef, resource: adapter_base.ResourceRef, source: adapter_base.ResourceRef) -> bytes:
    """The bytes a new locale file starts from, with the English file's line endings (``create.empty_catalog``)."""
    # Imported late: create.py imports this module, so a top-level import would be circular.
    from .create import empty_catalog, shaped_body  # noqa: PLC0415

    source_bytes = adapter_base.read_bytes(project.root, source)
    newline = "\r\n" if b"\r\n" in source_bytes else "\n"
    # A static_json English file with lists starts its new file as the same-shaped skeleton (or is refused for a list
    # of plain texts) before any write.
    return empty_catalog(resource.adapter, resource, newline, shaped_body(resource.adapter, source_bytes, source.path))


def is_read_only(root: Path) -> bool:
    """True when nothing may be written into the project at *root* (``target_paths.is_protected``)."""
    # One rule for every caller: the write gate's own check (hub.write.approval), so the two never drift.
    from .approval import is_read_only as _read_only  # noqa: PLC0415

    return _read_only(root)


def _judge(project, res, sid, entry, value, known_bad, copy_of_base: str | None = None):
    """``(findings, hard findings, blocking ids)`` of *value*: C2 plus the English-copy rule.

    Shared by the write and by :func:`blocking_findings`, so an acceptance
    recorded without a write is checked exactly as a write would be.
    *copy_of_base* is the base text a WS27 full-file base copy writes: a
    base equal to the English (a brand name the bare tag allows) is copied
    as it is, or the key would stay missing in a full file forever.
    """
    ctx = validate_context(project, res, entry, sid.locale, known_bad.values_for(sid))
    findings = validate(entry.english, value, ctx)
    hard = [f for f in findings if f.severity == HARD]
    blocking_ids = [f.check_id for f in hard]
    # Invariant 1 / plan 3.9: English is not a translation, unless the
    # config's identical_allowed covers the key (brand names, codes).
    # A text with nothing to translate ("{symbol} {code}") is rightly the same in every language.
    if (value.strip() and value.strip() == entry.english.strip()
            and has_words(entry.english, ctx.profile)
            and not project.config.identical_ok(res.name, sid.key, sid.locale, entry.english)
            # The ladder accepted this identical answer after two separate asks (hub.memory.echoes): the write
            # gate agrees, or the accepted word would be refused here and asked again on every run.
            and not EchoStore.for_project(project.root).accepted(sid, entry.english)
            and not (copy_of_base is not None and value == copy_of_base)):
        blocking_ids.append(ENGLISH_COPY)
    return findings, hard, blocking_ids


def blocking_findings(project: ProjectRef, resource: adapter_base.ResourceRef, key: str, locale: str,
                      value: str, *, copy_of_base: str | None = None) -> tuple[list[str], list[Finding]]:
    """``(blocking ids, hard findings)`` of *value* for *key*, judged as ``commit_value`` would. Read only.

    For an "It's fine" on a read-only project: the acceptance is stored in
    the tool's data folder without a write, and must still name a finding
    the value really has (an id it lacks would silently accept a future defect).
    WS27 task 13: the variety preview asks it for each planned text, so a
    row says which check would refuse it; *copy_of_base* is the base text of
    a full-file base copy, judged with the same exemption the write gets.
    """
    adapter, sources, res = _resolve(project, resource)
    entry, _source = _entry(project, adapter, resource, sources, key)
    sid = StringId(resource.path, key, locale)
    _findings, hard, blocking_ids = _judge(project, res, sid, entry, value, KnownBadStore.for_project(project.root),
                                           copy_of_base)
    return blocking_ids, hard


@dataclass(frozen=True)
class Judgment:
    """What the write path thinks of an answer right now, without writing (``judge``).

    Fields:
        english_same: the English file still holds the text the answer was made for.
        current: the text the language file holds now (None when it holds none).
        findings: every finding of the value, soft ones included.
        blocking: ids that would refuse the write (hard checks and the English
            copy rule), without those the owner accepted for exactly this value.
        singular: plural forms whose own wording an engine write would drop.
    """

    english_same: bool
    current: str | None
    findings: tuple[Finding, ...]
    blocking: tuple[str, ...]
    singular: tuple[str, ...]


def judge(project: ProjectRef, resource: adapter_base.ResourceRef, key: str, locale: str, value: str,
          english_hash: str, *, create_missing: bool = False, resource_name: str | None = None,
          run_id: str | None = None) -> Judgment:
    """Judge *value* as ``commit_value`` would for an engine, reading the files once. Read only.

    *run_id* names the run whose level history is reused (the write that follows uses the same one), so
    judging every answer of a run does not parse the whole history again each time.

    The holding database's audit (``hub.translate.holding``) is this function,
    so an audit and the write can never disagree about what is damaged.
    RefusedWrite when the file or key cannot be read (as the write would say).
    """
    adapter, sources, res = _resolve(project, resource, resource_name)
    entry, _source = _entry(project, adapter, resource, sources, key, create_missing)
    sid = StringId(resource.path, key, locale)
    root = Path(project.root)
    findings, _hard, blocking = _judge(project, res, sid, entry, value, KnownBadStore.for_project(project.root))
    accepted = ProtectedStore.for_project(project.root).accepted_findings(sid, value)
    # One ID can be written in two English files (ts_registry): the answer is current if either still says so.
    english_same = value_hash(entry.english) == english_hash
    if not english_same:
        for other in sources:
            try:
                found, _ref = _entry(project, adapter, resource, [other], key, create_missing)
            except RefusedWrite:
                # This English file has no such ID; another may.
                continue
            if value_hash(found.english) == english_hash:
                english_same = True
                break
    levels = _level_store(_run(run_id), project) if run_id else lv.LevelStore.for_project(root)
    singular = _singular_lost(root, levels, sid, entry, res, entry.value, value)
    return Judgment(english_same, entry.value, tuple(findings),
                    tuple(i for i in blocking if i not in accepted), tuple(singular))


def _singular_lost(root: Path, levels: lv.LevelStore, sid: StringId, entry, res: Resource, previous: str | None,
                   value: str | None) -> list[str]:
    """The pairs whose own wording an engine *value* would drop over *previous* (``singular_guard``); [] if none.

    One decision for the write and the preview (``singular_refusal``), so
    a preview never shows as ready what the write then refuses.

    The English the old text answered is read from the level history, else
    from the provenance record that wrote exactly that text. When neither
    knows (a text written by hand or imported, never recorded), the English
    counts as unchanged and the guard applies: keeping a person's singular
    wording is the safe side, and a refused answer is held on Problems with
    the answer as the start of an edit (``parking.HOLD_SINGULAR_KEPT``), not
    lost. Pinned by ``test_singular_one_source``.
    """
    # A removal or a new key has nothing to compare.
    if value is None or previous is None:
        return []
    lost = singular_guard.lost_singular(previous, value, res.profile or entry.profile, sid.locale, entry.english)
    # Fix (review): the old text's English was looked up first, which reads the whole provenance file for every
    # string written. The strings alone decide that nothing is lost; the history is read only when something is.
    if not lost:
        return []
    # Fix (review): not when the English changed since the old value was written (its newest recorded source
    # differs): that old text answers another English, and keeping it would block the update for good.
    if _previous_source(root, levels, sid, previous) not in (None, value_hash(entry.english)):
        return []
    return lost


def singular_refusal(project: ProjectRef, resource: adapter_base.ResourceRef, key: str, locale: str,
                     value: str) -> list[str]:
    """Read only: the pairs an engine write of *value* would be refused for (``SINGULAR_LOST``), as commit_value judges.

    For a preview run (``runner._keep``), whose rows ``blocking_findings``
    judges by the value alone: this guard needs the text on disk and its history.
    """
    adapter, sources, res = _resolve(project, resource)
    entry, _source = _entry(project, adapter, resource, sources, key)
    sid = StringId(resource.path, key, locale)
    root = Path(project.root)
    return _singular_lost(root, lv.LevelStore.for_project(root), sid, entry, res, entry.value, value)


def _check_value(project, res, sid, entry, value, protected, known_bad, accept_finding, copy_of_base=None):
    """Run C2 validation and the English-copy rule; return (soft findings, accepted id) or raise."""
    findings, hard, blocking_ids = _judge(project, res, sid, entry, value, known_bad, copy_of_base)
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


def _plan_level(levels, sid, level, value, previous, provenance, reason, accept_finding, source_hash, action_id,
                removal=REMOVAL_CLEAR, base_hash=None):
    """The C12 history record this write will append (checked now, appended after the write).

    *source_hash* is the hash of the English the value was validated
    against; WS07's ``levels detect`` compares it with the current English
    (WS07 open item 13). *removal* ``variety_prune`` takes the WS27 prune
    row, with *base_hash* (the base the decision was made against).
    """
    kind = _actor_kind(provenance)
    owner_reason = reason or (accept_finding[1] if accept_finding else None) or OWNER_SET_REASON
    try:
        if value is None:
            # No value and nothing on disk: nothing changes, nothing to record.
            if previous is None:
                return None
            # WS27: before the failed branch, which would route a prune to remove_failed (owner and
            # validator only, finding id required) and so never let a failed machine value go.
            if removal == REMOVAL_PRUNE:
                # Only the variety writers prune; an engine translation run (or anyone else) never does.
                if kind != "engine" or provenance.tier not in ("rule", TIER_ADAPTED):
                    raise lv.TransitionRefused("only a variety writer (engine, tier rule or adapted) prunes")
                return levels.transition(sid, lv.PRUNE, kind, provenance.engine or provenance.actor,
                                         reason=reason or PRUNE_REASON, value_before=previous, level_from=level,
                                         action_id=action_id, base_hash_after=base_hash, dry_run=True)
            # C12 point 3: a rejection is its own row from every level it allows (failed included), so it
            # is checked before the failed branch, which would record it as a plain removal.
            if removal == REMOVAL_REJECT:
                return levels.transition(sid, lv.REJECT, kind, provenance.actor, reason=reason,
                                         value_before=previous, keep_text=True, level_from=level,
                                         action_id=action_id, dry_run=True)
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


def _previous_source(root: Path, levels, sid: StringId, previous: str) -> str | None:
    """English hash *previous* was written against: the level history's, else its provenance record's; None if unknown.

    Fix (review): a text with no source hash in its level history (records
    from before the field, or a store that lost them) counted as written for
    the current English, so the guard kept it even after the English had
    changed. The provenance record that wrote exactly this text knows its
    English too, so it decides when the level history cannot.
    """
    known = _known_source(levels, sid)
    # The level history knows: it is the newest word on the English, as before.
    if known is not None:
        return known
    rec = prov.record_of_text(root, sid, previous)
    return (rec or {}).get("source_hash") or None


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
            accept_finding, accepted_now, is_owner, source_hash, stamps=None):
    """Append provenance, protection and level history for a write that succeeded."""
    # A same-value override writes no bytes and so no provenance record.
    if value != previous:
        prov.record(project.root, sid, provenance, value, previous, run_id, source_hash=source_hash,
                    stamps=stamps)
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


def _write_made_by(run: _Run, project: ProjectRef, adapter, resource, file_key: str, value: str | None,
                   provenance: prov.Provenance) -> tuple[str, bytes | None, object] | None:
    """Write the made-by record of *file_key* beside *resource*; ``(path, bytes before, record before run)``.

    None for a format without a made-by file. Owner ruling (saropa.com
    support, decision 6): every value the tool writes into the site's TM
    carries a record naming the tool, its version, the engine and model, the
    time and whether a person stands behind it; the site's own upgrade step
    then leaves the value alone. A removal removes the record. The record is
    built from the same ``Provenance`` the tool's own history gets, so the
    two never disagree and no second store is kept.
    """
    # Only formats that declare a made-by file get one; every other format writes its language file alone.
    if not getattr(adapter, "MADE_BY", False):
        return None
    # Imported on use: the version is read from the extension manifest only when a record is written.
    from hub.tool_info import tool_version  # noqa: PLC0415

    # A removal takes the record away; a value gets the tool's record built from its provenance.
    record = adapter.ABSENT if value is None else adapter.made_by_record(
        engine=provenance.engine, model=provenance.model, reviewed=provenance.is_human,
        version=tool_version(), at=_utc_seconds(utc_now()))
    run_key = (project.name, resource.path, resource.locale, file_key)
    try:
        # The record before the run is read once, at the key's first change, so a run-end restore can put it back.
        if run_key not in run.made_by_originals:
            run.made_by_originals[run_key] = adapter.made_by_entry(project.root, resource.path, file_key)
        rel, before, after = adapter.made_by_edit(project.root, resource.path, {file_key: record})
    except (adapter_base.AdapterError, OSError, ValueError) as exc:
        # A damaged made-by file refuses the write like an unrenderable language file: the caller puts the
        # language file back, so no value is left without its record.
        raise RefusedWrite(f"cannot update the made-by file beside {resource.path}: {exc}",
                           reasons=[MISSING_FILE]) from exc
    # Same backup as the language file: Undo This Run restores both from it.
    _backup(run, project).ensure(project.root, rel)
    atomic_write_bytes(Path(project.root) / rel, after)
    return rel, before, run.made_by_originals[run_key]


def _utc_seconds(stamp: str) -> str:
    """``2026-12-10T09:15:02.123456Z`` -> ``2026-12-10T09:15:02Z``: a made-by record needs no microseconds."""
    head, dot, _rest = stamp.partition(".")
    # A stamp without a fraction is already in seconds.
    return head + "Z" if dot else stamp


def _undo_made_by(project: ProjectRef, made_by: tuple[str, bytes | None, object] | None) -> None:
    """Put a made-by file back as it was before this write (the write's history failed)."""
    # Nothing written for this format, or the failure came before the record.
    if made_by is None:
        return
    rel, before, _record_before = made_by
    path = Path(project.root) / rel
    # The file did not exist before this write: "back" means gone.
    if before is None:
        path.unlink(missing_ok=True)
    else:
        atomic_write_bytes(path, before)


def _restore_made_by(change: _Change) -> None:
    """Give a key restored at run end its made-by record from before the run (html_tm only)."""
    adapter = get_adapter(change.resource.adapter)
    # Formats without a made-by file have nothing beside the value to restore.
    if not getattr(adapter, "MADE_BY", False):
        return
    root = Path(change.project.root)
    rel, _before, after = adapter.made_by_edit(root, change.resource.path, {change.file_key: change.made_by_before})
    atomic_write_bytes(root / rel, after)


def mark_reviewed(root: Path, resource_path: str, adapter_name: str, keys, reviewed: bool) -> int:
    """Set ``reviewed`` on the tool's made-by records of *keys*; the number of records changed.

    Review's Approve (and its Undo) changes no value, so ``commit_value`` never
    runs for it; without this the site's records would keep saying no person
    checked a value the owner approved. Only records this tool wrote change:
    a label the site wrote is left as the site wrote it. A format without a
    made-by file changes nothing.
    """
    adapter = get_adapter(adapter_name)
    # Formats without a made-by file keep no record to update.
    if not getattr(adapter, "MADE_BY", False):
        return 0
    changes = {}
    for key in keys:
        record = adapter.made_by_entry(root, resource_path, key)
        # Only the tool's own records carry "reviewed"; one already right needs no write.
        if adapter.is_tool_record(record) and record.get("reviewed") is not reviewed:
            changes[key] = {**record, "reviewed": reviewed}
    # Nothing to change: the file is not rewritten.
    if changes:
        rel, _before, after = adapter.made_by_edit(root, resource_path, changes)
        atomic_write_bytes(Path(root) / rel, after)
    return len(changes)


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
        try:
            # The run-end check reads and may rewrite the file, so it takes its turn too.
            with one_writer(change.project.root):
                line = _verify_one(run, change, whole_restored)
        except RefusedWrite as exc:
            line = f"not checked {change.project.name}: {change.resource.path} {change.key}: {exc}"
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
        # The restored value's made-by record goes back with it, so the site does not see the tool's label
        # on a value the tool no longer stands behind.
        _restore_made_by(change)
    except (adapter_base.AdapterError, OSError, ValueError):
        # Rendering over the tampered file failed: fall back to the whole file.
        _restore_file(run, change)
        whole_restored.add((change.project.name, change.resource.path))
        return f"restored {label} from the run backup: on disk {on_disk!r}, written {change.expected!r}"
    return f"restored {label} to its pre-run value: on disk {on_disk!r}, written {change.expected!r}"


def _restore_file(run: _Run, change: _Change) -> None:
    """Put the whole file back as it was before the run (and its made-by file, when the format keeps one)."""
    backup = run.backups[change.project.name]
    paths = [change.resource.path]
    adapter = get_adapter(change.resource.adapter)
    # A whole language file restored from the backup takes its made-by file back too, so the two agree.
    if getattr(adapter, "MADE_BY", False):
        paths.append(adapter.provenance_path(change.resource.path))
    for rel in paths:
        try:
            data = backup.original_bytes(rel)
        except BackupError:
            # Only the made-by file can be unsaved (its write never started); the language file always is.
            if rel == change.resource.path:
                raise
            continue
        path = Path(change.project.root) / rel
        # The run created the file: removing it is the pre-run state.
        if data is None:
            path.unlink(missing_ok=True)
            continue
        atomic_write_bytes(path, data)


def open_runs() -> tuple[str, ...]:
    """Ids of runs that wrote and have not ended (for the daemon's shutdown check)."""
    return tuple(_RUNS)
