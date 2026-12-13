"""Undo of a file change: put values back from a run backup through ``commit_value`` (WS09 item 13, plan 8.5).

A run leaves two things behind: the pre-run copy of every file it wrote
(``<backup root>/<project>/<run id>/``) and one provenance record per value
it wrote (``run_id``, the hash before and after). Restore uses both:

* only strings the run itself wrote are candidates, so a later edit of some
  other key in the same file is never rolled back with it;
* a string whose value is no longer the one the run left is skipped
  (someone changed it since; undo must not destroy that);
* the pre-run text comes from the backup copy and must match the recorded
  "before" hash, so a damaged or replaced backup is never written;
* a value that is protected now (a person wrote or accepted it) is only
  replaced when the caller says so (``include_protected``).

Every change goes through ``commit_value``: validation, a backup of the
restore run itself (so a restore can be undone), provenance and level
history. A file is never copied back over the project.

A file the run created (recorded as absent in its backup: a translation
run's first write, or ``create_locale_file`` with the run id) is removed
again once it holds no value (``remove_created``), so an Undo leaves no
empty file behind. A created file that holds values written since is kept.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from hub.project_folder import project_folder
from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.memory import _jsonl
from hub.memory import provenance as prov
from hub.memory._common import StringId, ordered, value_hash
from hub.memory.protected import PROTECT, ProtectedStore
from hub.validate import VALIDATOR_VERSION

from .backup import MANIFEST, BackupError, RunBackup, safe_name
from .commit import ProjectRef, RefusedWrite, commit_value, end_run

# What restore can do with one string of the run.
READY = "ready"              # the pre-run value can be put back
SAME = "same"                # the file already holds the pre-run value
CHANGED = "changed"          # changed since the run: left alone
PROTECTED = "protected"      # a person's value now: only with include_protected
GONE = "gone"                # the key, file or locale is no longer there
BAD_BACKUP = "bad_backup"    # the backup does not hold the recorded pre-run value
STATUSES = (READY, SAME, CHANGED, PROTECTED, GONE, BAD_BACKUP)


@dataclass(frozen=True)
class BackupRun:
    """One run that has a backup: its id, when it last saved and the files it holds."""

    run_id: str
    saved_at: float
    files: tuple[str, ...]


@dataclass(frozen=True)
class Item:
    """One string the run wrote, and what restore would do with it.

    Fields:
        resource, key, locale: the string.
        status: one of ``STATUSES``.
        current: the value in the file now (None: no value).
        before: the value before the run (None: the run added it).
        ref: the locale file's ref, or None when it is gone.
        english, profile: the English text and span profile of the string, for the singular recovery
            (``recover_singular``); None when the string is gone.
    """

    resource: str
    key: str
    locale: str
    status: str
    current: str | None = None
    before: str | None = None
    ref: adapter_base.ResourceRef | None = None
    english: str | None = None
    profile: str | None = None


@dataclass(frozen=True)
class Outcome:
    """What ``apply`` did.

    Fields:
        restored: items written back.
        refused: (item, why) for each item the write path refused.
        verify: run-end re-verify lines (non-empty means a value was rolled back).
    """

    restored: tuple[Item, ...]
    refused: tuple[tuple[Item, str], ...]
    verify: tuple[str, ...]


def _manifest(folder: Path) -> dict:
    """The run folder's manifest; BackupError when it is unreadable or not a manifest."""
    path = folder / MANIFEST
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupError(f"backup manifest unreadable: {path}: {exc}") from exc
    # Both lists are needed: without them "no file before the run" cannot be told from "not saved".
    if not (isinstance(data, dict) and isinstance(data.get("saved"), list) and isinstance(data.get("absent"), list)):
        raise BackupError(f"not a backup manifest: {path}")
    return data


def list_runs(backup_root: Path, project_name: str) -> list[BackupRun]:
    """Every run of *project_name* with a manifest, newest first."""
    folder = Path(backup_root) / safe_name(project_name, "project name")
    # No backups yet is an empty list, not an error.
    if not folder.is_dir():
        return []
    runs = []
    for child in folder.iterdir():
        # A folder without a manifest never finished its first backup: no write followed it.
        if not (child / MANIFEST).is_file():
            continue
        try:
            files = tuple(_manifest(child)["saved"])
        except BackupError:
            # One damaged run must not hide the others; asking for it by id reports it.
            continue
        runs.append(BackupRun(child.name, (child / MANIFEST).stat().st_mtime, files))
    return sorted(runs, key=lambda r: (r.saved_at, r.run_id), reverse=True)


def load_run(backup_root: Path, project_name: str, run_id: str) -> RunBackup:
    """The backup of *run_id*; BackupError when there is none."""
    backup = RunBackup(Path(backup_root), project_name, run_id)
    # A mistyped id must not read as "nothing to restore".
    if not backup.folder.is_dir():
        raise BackupError(f"no backup of run {run_id} for {project_name} under {backup_root}")
    data = _manifest(backup.folder)
    backup.saved.update(str(p) for p in data["saved"])
    backup.absent.update(str(p) for p in data["absent"])
    return backup


def _writes(project_root: Path, run_id: str) -> dict[StringId, tuple[str | None, str | None]]:
    """string -> (hash before the run, hash the run left), from the provenance records of *run_id*."""
    folder = project_folder(project_root) / prov.FOLDER
    found: dict[StringId, list[dict]] = {}
    for path in sorted(folder.glob("*.jsonl")) if folder.is_dir() else ():
        for rec in _jsonl.read_records(path):
            # Only this run's writes; other runs' records are not ours to undo.
            if rec.get("run_id") == run_id:
                found.setdefault(StringId.of(rec), []).append(rec)
    out = {}
    for sid, records in found.items():
        # A run may write a string twice: first "before" and last "after" bound the run.
        history = ordered(records)
        out[sid] = (history[0].get("previous_hash"), history[-1].get("value_hash"))
    return out


def _locate(project: ProjectRef, sid: StringId):
    """(adapter, ref, source, current value, entry, resource) of *sid* in the project now, or None when it is gone."""
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        for ref in refs:
            # Only the locale file the record names; English is never restored.
            if ref.is_source or ref.path != sid.resource or ref.locale != sid.locale:
                continue
            for source in (r for r in refs if r.is_source):
                try:
                    entries = adapter.read(project.root, ref, source)
                except adapter_base.MissingResourceError:
                    return None
                for entry in entries:
                    if entry.key == sid.key:
                        return adapter, ref, source, entry.value, entry, res
    return None


def _before_value(project: ProjectRef, backup: RunBackup, adapter, ref, source, key: str) -> str | None:
    """The value of *key* in the backup copy of *ref* (None: no file or no key before the run)."""
    # The run created the file, so no key had a value.
    if ref.path in backup.absent:
        return None
    # Adapters read by project-relative path, so the copy is laid out as a tiny project:
    # the current English beside the backed-up locale file. The project is not touched.
    with tempfile.TemporaryDirectory(prefix="saropa_restore_") as tmp:
        for origin, rel in ((Path(project.root) / source.path, source.path), (backup.path_for(ref.path), ref.path)):
            target = Path(tmp) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origin, target)
        entries = adapter.read(Path(tmp), ref, source)
        return next((e.value for e in entries if e.key == key), None)


def plan(project: ProjectRef, backup: RunBackup, *, keys: Collection[str] = (), locales: Collection[str] = (),
         resource: str | None = None) -> list[Item]:
    """What restoring *backup* would do, per string the run wrote (read only), after the filters."""
    protected = ProtectedStore.for_project(project.root)
    items = []
    for sid, (before_hash, after_hash) in sorted(_writes(project.root, backup.run_id).items(),
                                                 key=lambda p: (p[0].resource, p[0].locale, p[0].key)):
        # Empty filters select everything.
        if (keys and sid.key not in keys) or (locales and sid.locale not in locales):
            continue
        if resource and sid.resource != resource.replace("\\", "/"):
            continue
        base = {"resource": sid.resource, "key": sid.key, "locale": sid.locale}
        found = _locate(project, sid)
        if found is None:
            # The run created the file and it is gone again (an earlier Undo removed it): the pre-run state,
            # no file, is what the project has, so it reads as already restored rather than changed since.
            gone_again = sid.resource in backup.absent and not (Path(project.root) / sid.resource).exists()
            items.append(Item(status=SAME if gone_again else GONE, **base))
            continue
        adapter, ref, source, current, entry, res = found
        # The records name a file the backup never saved: nothing trustworthy to restore from.
        if ref.path not in backup.saved:
            items.append(Item(status=BAD_BACKUP, current=current, ref=ref, **base))
            continue
        try:
            before = _before_value(project, backup, adapter, ref, source, sid.key)
        except (OSError, adapter_base.AdapterError):
            items.append(Item(status=BAD_BACKUP, current=current, ref=ref, **base))
            continue
        if value_hash(before) != before_hash:
            status = BAD_BACKUP
        elif value_hash(current) == before_hash:
            status = SAME
        elif value_hash(current) != after_hash:
            status = CHANGED
        elif protected.protection(sid) is not None:
            status = PROTECTED
        else:
            status = READY
        items.append(Item(status=status, current=current, before=before, ref=ref, english=entry.english,
                          profile=res.profile or entry.profile, **base))
    return items


def _human_tier(protected: ProtectedStore, sid: StringId, value: str | None) -> str | None:
    """The tier *value* was once protected with (it was a person's value), or None."""
    tier = None
    want = value_hash(value)
    for rec in protected.records():
        # The latest protection of exactly this text wins.
        if StringId.of(rec) == sid and rec["action"] == PROTECT and rec.get("value_hash") == want:
            tier = rec.get("tier", "manual")
    return tier


def _provenance(tier: str | None, owner: bool) -> prov.Provenance:
    """Provenance of a restored value.

    A machine value goes back as an imported (``legacy``) value, so it is
    not protected by the undo. *owner* is set for a removal (only the owner
    may clear a value), for a value a person had written (its tier is kept)
    and for replacing a protected value.
    """
    return prov.Provenance(tier=(tier or "manual") if owner else "legacy", engine=None, model=None,
                           model_digest=None, prompt_version=None, validator_version=VALIDATOR_VERSION,
                           actor="owner" if owner else "import")


def apply(project: ProjectRef, items: list[Item], *, source_run: str, run_id: str, reason: str,
          include_protected: bool = False) -> Outcome:
    """Write the pre-run value of every ready item (and protected ones when asked) through ``commit_value``.

    *source_run* is the run being undone, *run_id* the restore's own run
    (its backup lets the restore be undone). BackupError stops at once:
    no backup, no write.
    """
    wanted = {READY, PROTECTED} if include_protected else {READY}
    protected = ProtectedStore.for_project(project.root)
    restored: list[Item] = []
    refused: list[tuple[Item, str]] = []
    verify: tuple[str, ...] = ()
    try:
        for item in items:
            # Everything else is reported by the preview and left as it is.
            if item.status not in wanted:
                continue
            sid = StringId(item.resource, item.key, item.locale)
            tier = _human_tier(protected, sid, item.before)
            owner = item.before is None or tier is not None or item.status == PROTECTED
            try:
                # WS27 carried stamps: the text put back keeps the variety and base it was judged
                # against, so an old text is never stamped as current (Design 5).
                commit_value(project, item.ref, item.key, item.locale, item.before, _provenance(tier, owner),
                             run_id=run_id, reason=reason, action_id=f"restore:{source_run}",
                             carry=prov.carry_of_text(project.root, sid, item.before))
            except RefusedWrite as exc:
                refused.append((item, ", ".join(exc.reasons) or str(exc)))
                continue
            # A removed value has nothing left to protect; without this the string
            # would stay closed to translation although it holds no value.
            if item.before is None and protected.protection(sid) is not None:
                protected.release(sid, "owner", reason)
            restored.append(item)
    finally:
        # The run is closed even when a write raised, so what was written is re-verified.
        verify = end_run(run_id).restored
    return Outcome(tuple(restored), tuple(refused), verify)


def _file_values(project: ProjectRef, path: str) -> bool | None:
    """True when the locale file *path* holds a value, False when it holds none, None when it cannot be read.

    The file is found the way ``commit_value`` finds it (the adapter's discovery from the config), so only a
    configured locale file is ever judged; a file the config no longer names cannot be read here (None).
    """
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        sources = [r for r in refs if r.is_source]
        for ref in refs:
            # English is never a created file; only the locale file the backup names.
            if ref.is_source or ref.path != path or not sources:
                continue
            try:
                return any(e.value is not None for e in adapter.read(project.root, ref, sources[0]))
            except adapter_base.AdapterError:
                return None
    return None


def created_files(project: ProjectRef, backup: RunBackup) -> list[str]:
    """The files *backup*'s run created (absent before it) that are in the project now."""
    return [key for key in sorted(backup.absent) if (Path(project.root) / key).is_file()]


def remove_created(project: ProjectRef, backup: RunBackup, *, apply: bool) -> tuple[list[str], list[str]]:
    """``(removed, kept)``: the run's created files that hold no value are removed (with *apply*), the rest kept.

    Called after the values are put back. Fix (plan 9.8): Undo of a run that created a locale file took its
    values out but left the empty file, so the project had a language file it did not have before. A file
    that holds a value now (written after the run) or cannot be read is kept: Undo never destroys later work.
    """
    removed: list[str] = []
    kept: list[str] = []
    for key in created_files(project, backup):
        if _file_values(project, key) is False:
            removed.append(key)
            if apply:
                (Path(project.root) / key).unlink(missing_ok=True)
        else:
            kept.append(key)
    return removed, kept


@dataclass(frozen=True)
class Recovery:
    """One text whose dropped singular wording can be put back: the item and the value to write."""

    item: Item
    value: str


def recover_singular(items: list[Item]) -> tuple[list[Recovery], list[tuple[Item, str]]]:
    """``(recoveries, skipped)``: per ready item, the value with the run's dropped singular wording put back.

    Fix (bug: contacts plural_singular_text_dropped_by_redo): a whole-run
    restore would also undo the run's good changes in the same file, so
    this puts back only the wording the run dropped
    (``fixes.restore_singular_fix``, which reads the run backup's value as
    the evidence). Only ready items qualify: a text changed since the run, or
    a person's, is left alone. *skipped* holds the items that lost wording
    but have no safe text (``(item, skip reason key)``); items that lost
    nothing are in neither list.
    """
    # Late import: the repair engine imports the whole write path, restore included.
    from hub.repair import fixes  # noqa: PLC0415

    found: list[Recovery] = []
    skipped: list[tuple[Item, str]] = []
    for item in items:
        # Only a text still holding exactly what the run left, with a before value to read the wording from.
        if item.status != READY or not item.before or not item.current or not item.profile:
            continue
        try:
            fix = fixes.restore_singular_fix(item.before, item.current, item.profile, item.locale, item.english)
        except fixes.NoFix as exc:
            # "Nothing was lost" is the common case and is not worth a line; a lost text with no safe fix is.
            if exc.reason_key != fixes.NO_SAFE_FIX:
                skipped.append((item, exc.reason_key))
            continue
        found.append(Recovery(item, fix.after))
    return found, skipped


def apply_recoveries(project: ProjectRef, recoveries: list[Recovery], *, source_run: str, run_id: str,
                     reason: str) -> Outcome:
    """Write each recovered value through ``commit_value`` under its own run id, so Undo restores that run.

    Same write path as ``apply`` (validation, backup before the first write, provenance, level history); the
    value is a rule edit (``legacy`` provenance, not a person's), so a reviewer may replace it. A value the
    write path refuses stays as it was and is listed.
    """
    restored: list[Item] = []
    refused: list[tuple[Item, str]] = []
    verify: tuple[str, ...] = ()
    try:
        for rec in recoveries:
            item = rec.item
            sid = StringId(item.resource, item.key, item.locale)
            try:
                commit_value(project, item.ref, item.key, item.locale, rec.value, _provenance(None, False),
                             run_id=run_id, reason=reason, action_id=f"restore_singular:{source_run}",
                             carry=prov.carry_of_text(project.root, sid, item.current))
            except RefusedWrite as exc:
                refused.append((item, ", ".join(exc.reasons) or str(exc)))
                continue
            restored.append(item)
    finally:
        # The run is closed even when a write raised, so what was written is re-verified.
        verify = end_run(run_id).restored
    return Outcome(tuple(restored), tuple(refused), verify)
