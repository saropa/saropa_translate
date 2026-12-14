"""Whole-file Undo for a write that is not a catalog value (plan 6b and 9.8: backup plus Undo, no confirm).

Some writes replace a generated file as a whole (the Flutter text list,
``manifest.json``). They have no per-string provenance, so ``hub.write.restore``
(which puts single values back through ``commit_value``) cannot undo them.
This module gives such a write the same promise in file form:

* before the write, every file it may touch is copied into the run's backup
  folder (``RunBackup``: ``<backup root>/<project>/<run id>/``), and a file that
  did not exist is recorded as absent;
* after the write, the hash of each file as the run left it is recorded in
  ``written.json`` next to the copies;
* Undo puts the copies back (or removes a file the run created) only while
  every file still has the hash the run left. A file changed since then means
  a later change owns it, and Undo refuses rather than destroy that change
  ("until the next change to the same files", plan 9.8);
* a finished Undo is recorded in ``undone.json``, so a second Undo of the same
  run refuses instead of writing the old state again over a newer one.

``restore <project> --run ID --apply`` is the one command that undoes either
kind of run: it asks ``is_file_run`` first and comes here for a whole-file run.

A write may also change a file outside the project (Save to Project removes
the tool's own copy of the settings once the project holds them). Such a file
is named by a label and its absolute path (``outside``): its copy is kept in
the run folder under ``_outside/<label>``, and Undo checks and puts it back
the same way, so the project and the tool's data return together.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .atomic import atomic_write_bytes
from .backup import BackupError, RunBackup, _rel, safe_name
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# The record of what the run left, beside the backup copies; its presence marks a whole-file run.
WRITTEN = "written.json"
# The record of a finished Undo; its presence makes a second Undo refuse.
UNDONE = "undone.json"
# Bumped when the shape of WRITTEN changes, so an older build never misreads a newer record. Version 2 adds
# ``outside`` (files outside the project); a record without them is still written as version 1.
VERSION = 1
VERSION_OUTSIDE = 2
# The folder of the run backup that holds the copies of files outside the project, one per label.
OUTSIDE = "_outside"

# Why an Undo refused; the CLI words each one with what to do (write.undo.* strings).
CHANGED = "changed"            # a file differs from what the run left: a later change owns it
ALREADY = "already"            # this run was undone before
BAD_BACKUP = "bad_backup"      # the backup copy is missing or unreadable


@dataclass
class FileRun:
    """One whole-file write in progress: its backup, and the project folder it writes in."""

    backup: RunBackup
    project_root: Path
    paths: tuple[str, ...]
    # label -> {"path": absolute path, "present": whether the file existed before the write}.
    outside: dict[str, dict] = field(default_factory=dict)

    @property
    def run_id(self) -> str:
        """The run id the screen's Undo names (``restore --run``)."""
        return self.backup.run_id


@dataclass(frozen=True)
class UndoResult:
    """What an Undo did, or why it did nothing.

    Fields:
        files: the project-relative paths of the run.
        restored: files put back as they were before the run.
        removed: files the run created, removed again.
        refused: None when the Undo went ahead, else one of CHANGED, ALREADY, BAD_BACKUP.
        changed: the files that differ from what the run left (with CHANGED).
    """

    files: tuple[str, ...]
    restored: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    refused: str | None = None
    changed: tuple[str, ...] = ()


def _inside(project_root: Path, key: str) -> Path:
    """The file of project-relative *key* under *project_root*; BackupError when it would land outside.

    Fix: ``_rel`` refuses ``..`` and absolute POSIX paths, but on Windows a part such as ``C:`` (from a hand
    edited or damaged ``written.json``) makes ``joinpath`` jump to another drive, so Undo could read and then
    replace or delete a file outside the project. The resolved path must stay under the resolved root.
    """
    root = Path(project_root)
    target = root.joinpath(*_rel(key).parts)
    # resolve() also follows a link that points out of the project; strict=False: a created file may be gone.
    if not target.resolve().is_relative_to(root.resolve()):
        raise BackupError(f"path leaves the project folder: {key!r}")
    return target


def new_run_id(prefix: str) -> str:
    """A run id for one whole-file write: *prefix*, the UTC time and a short random part (a safe folder name)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    # The prefix names the kind of write in the backup list; it must itself be a safe folder name.
    return safe_name(f"{prefix}-{stamp}-{uuid.uuid4().hex[:8]}", "run id")


def _digest(path: Path) -> str | None:
    """The sha256 of a file, or None when there is no file (a removed or never created file)."""
    # A missing file is a state of its own: Undo of a created file must see that it is still there.
    if not path.is_file():
        return None
    return hashlib.sha256(safe_read.read_bytes(path, "file_undo._digest")).hexdigest()


def _write_json(path: Path, data: dict) -> None:
    """Write a small record through a temp file and a rename, so a crash never leaves half a record."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def start(backup_root: Path, project: str, project_root: Path, paths: list[str], prefix: str,
          outside: Mapping[str, Path] | None = None) -> FileRun:
    """Copy every file the write may touch before it writes; BackupError means the write must not happen.

    *paths* are project-relative. *outside* maps a label (a safe folder name) to an absolute path outside the
    project that the write also changes. Copied first, all of them, so the write never starts on a half-made
    backup (invariant 4: no backup, no write).
    """
    backup = RunBackup(Path(backup_root), project, new_run_id(prefix))
    # Checked before any copy: a path outside the project is never backed up, written or later undone.
    keys = tuple(_rel(p).as_posix() for p in paths)
    for key in keys:
        _inside(project_root, key)
    for key in keys:
        backup.ensure(Path(project_root), key)
    kept: dict[str, dict] = {}
    for label, path in (outside or {}).items():
        copy = backup.folder / OUTSIDE / safe_name(label, "outside label")
        source = Path(path)
        try:
            copy.parent.mkdir(parents=True, exist_ok=True)
            # A missing file is a valid state before the write: Undo then removes what the write made.
            present = source.is_file()
            if present:
                shutil.copy2(source, copy)
        except OSError as exc:
            raise BackupError(f"cannot back up {source} to {copy}: {exc}") from exc
        kept[label] = {"path": str(source.resolve()), "present": present}
    # A run of outside files only (a change to the tool's own settings copy) backs up no project file, so the
    # run folder's manifest, which restore reads first, is written here: the run is then found like any other.
    if not keys:
        try:
            backup.folder.mkdir(parents=True, exist_ok=True)
            backup._write_manifest()  # noqa: SLF001 - same package; the manifest format stays in one place
        except OSError as exc:
            raise BackupError(f"cannot start the backup of run {backup.run_id}: {exc}") from exc
    return FileRun(backup, Path(project_root), keys, kept)


def finish(run: FileRun) -> None:
    """Record the hash of each file as the run left it; Undo works only while every file still has it.

    Raises BackupError when the record cannot be written: the write itself is done, but without the record
    there is no safe Undo, and the caller must say so rather than offer one.
    """
    files = {key: _digest(run.project_root.joinpath(*_rel(key).parts)) for key in run.paths}
    record: dict = {"version": VERSION, "run_id": run.run_id, "files": files}
    # Files outside the project: each with the hash the write left (None: the write removed or never made it).
    if run.outside:
        record["version"] = VERSION_OUTSIDE
        record["outside"] = {label: {**info, "hash": _digest(Path(info["path"]))} for label, info in run.outside.items()}
    try:
        _write_json(run.backup.folder / WRITTEN, record)
    except OSError as exc:
        raise BackupError(f"cannot record the written files of run {run.run_id}: {exc}") from exc


def advance(folder: Path, updates: Mapping[str, str | None]) -> None:
    """Move the recorded hash of some files of an existing record to a newer state; BackupError when it cannot.

    Used by a follow-up brief chain (``hub.handover.check``): the chain keeps ONE Undo, the first run, and each
    later round's edit that the check can attribute to a brief of the chain becomes the state that Undo
    expects. Only files the record already names move; every other part of the record stays as written.
    """
    files, _outside = _written(folder)
    unknown = sorted(set(updates) - set(files))
    if unknown:
        raise BackupError(f"files not in the record of written files: {unknown}")
    path = folder / WRITTEN
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["files"] = {**files, **updates}
        _write_json(path, data)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupError(f"cannot advance the record of written files: {path}: {exc}") from exc


def is_file_run(backup_root: Path, project: str, run_id: str) -> bool:
    """True when *run_id* is a whole-file run (its folder holds ``written.json``)."""
    folder = Path(backup_root) / safe_name(project, "project name") / safe_name(run_id, "run id")
    return (folder / WRITTEN).is_file()


def touches_project(backup_root: Path, project: str, run_id: str) -> bool:
    """True when the whole-file run *run_id* changed a file of the project (not only the tool's own files).

    Undo of a run that wrote only the tool's settings copy changes nothing in the project, so it needs no
    approval to write there (the change itself did not either). A record that cannot be read counts as
    touching the project, so the write gate is never skipped by mistake.
    """
    folder = Path(backup_root) / safe_name(project, "project name") / safe_name(run_id, "run id")
    try:
        files, _outside = _written(folder)
    except BackupError:
        return True
    return bool(files)


def _written(folder: Path) -> tuple[dict[str, str | None], dict[str, dict]]:
    """``(project files and their hashes, outside files by label)``; BackupError for a damaged or newer record."""
    path = folder / WRITTEN
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupError(f"record of the written files unreadable: {path}: {exc}") from exc
    # A record of another shape (damaged, or written by a newer build) is never guessed at.
    if not (isinstance(data, dict) and data.get("version") in (VERSION, VERSION_OUTSIDE)
            and isinstance(data.get("files"), dict)):
        raise BackupError(f"not a record of written files this version can read: {path}")
    files = data["files"]
    # Every value is a hash or None; anything else would make the comparison below meaningless.
    if not all(isinstance(k, str) and (v is None or isinstance(v, str)) for k, v in files.items()):
        raise BackupError(f"damaged record of written files: {path}")
    outside = data.get("outside", {}) if data["version"] == VERSION_OUTSIDE else {}
    # Each outside file needs its path, whether it existed and its hash; a partial entry is never guessed at.
    if not isinstance(outside, dict) or not all(
            isinstance(info, dict) and isinstance(info.get("path"), str) and isinstance(info.get("present"), bool)
            and (info.get("hash") is None or isinstance(info.get("hash"), str)) for info in outside.values()):
        raise BackupError(f"damaged record of written files: {path}")
    return files, outside


def undo(backup_root: Path, project: str, project_root: Path, run_id: str, *, apply: bool) -> UndoResult:
    """Put the files of *run_id* back as they were before it, or say why not. Without *apply*, only checks.

    Order of the checks, each with its reason: an Undo already done (ALREADY), a file changed since the run
    (CHANGED, nothing is written then, not even the unchanged files, so the project is never left half
    undone), a backup that cannot be read (BAD_BACKUP). Only then are files written.

    A file that already holds its pre-run state counts as unchanged, so a retry after an Undo that failed
    part-way completes it. A path in the record that leaves the project folder raises BackupError.
    """
    from .restore import load_run  # noqa: PLC0415 - restore imports the catalog layer; loaded on use only

    backup = load_run(Path(backup_root), project, run_id)
    files, outside = _written(backup.folder)
    # Outside files are shown by their full path; the project's by their project-relative one.
    keys = tuple(sorted(files)) + tuple(info["path"] for _label, info in sorted(outside.items()))
    # A second Undo would write the old state over whatever came after the first one.
    if (backup.folder / UNDONE).is_file():
        return UndoResult(keys, refused=ALREADY)
    root = Path(project_root)
    # Every project path is checked before anything is read or written (a damaged record must not reach
    # outside the project). Outside files were named by the tool itself at backup time (absolute by design).
    targets = {k: _inside(root, k) for k in sorted(files)}
    # The hash each file held right after the run, by display key (project-relative or outside full path).
    recorded = dict(files)
    recorded.update({info["path"]: info["hash"] for info in outside.values()})
    # Read every copy before writing any file, so a missing copy refuses before the project is touched.
    try:
        before: dict[str, bytes | None] | None = {k: backup.original_bytes(k) for k in files}
        outside_before = {label: _outside_bytes(backup.folder, label, info) for label, info in outside.items()}
        before.update({outside[label]["path"]: data for label, data in outside_before.items()})
    except BackupError:
        before = None
    paths = dict(targets)
    paths.update({info["path"]: Path(info["path"]) for info in outside.values()})
    now = {k: _digest(paths[k]) for k in keys}

    def _back_already(key: str) -> bool:
        """True when *key* already holds its pre-run state (an earlier Undo got this far, then failed)."""
        # Unknown pre-run state (unreadable backup): never assumed to be back.
        if before is None:
            return False
        old = before[key]
        return now[key] is None if old is None else now[key] == hashlib.sha256(old).hexdigest()

    # Fix: an Undo that failed part-way (a locked file, a full disk) left the first files back as they were
    # before the run; every retry then saw them "changed since the run" and refused forever. A file already
    # holding its pre-run state is not a later change, so the retry finishes the job.
    changed = tuple(k for k in keys if now[k] != recorded[k] and not _back_already(k))
    if changed:
        return UndoResult(keys, refused=CHANGED, changed=changed)
    if before is None:
        return UndoResult(keys, refused=BAD_BACKUP)
    restored: list[str] = []
    removed: list[str] = []
    for key in sorted(files):
        target = targets[key]
        data = before[key]
        if data is None:
            # The run created this file: Undo removes it again (it still holds what the run wrote, checked above).
            removed.append(key)
            if apply:
                target.unlink(missing_ok=True)
        else:
            restored.append(key)
            if apply:
                atomic_write_bytes(target, data)
    for label, info in sorted(outside.items()):
        target, data = Path(info["path"]), outside_before[label]
        # The same two cases as a project file: the write made the file (remove it), or changed it (put it back).
        if data is None:
            removed.append(info["path"])
            if apply:
                target.unlink(missing_ok=True)
        else:
            restored.append(info["path"])
            if apply:
                target.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_bytes(target, data)
    if apply:
        _write_json(backup.folder / UNDONE, {"run_id": run_id,
                                             "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    return UndoResult(keys, tuple(restored), tuple(removed))


def _outside_bytes(folder: Path, label: str, info: dict) -> bytes | None:
    """The bytes of an outside file before the write, None when it had no file; BackupError when the copy is gone."""
    if not info["present"]:
        return None
    try:
        return (folder / OUTSIDE / safe_name(label, "outside label")).read_bytes()
    except OSError as exc:
        raise BackupError(f"backup of {info['path']} is unreadable: {exc}") from exc
