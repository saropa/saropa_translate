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
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .atomic import atomic_write_bytes
from .backup import BackupError, RunBackup, _rel, safe_name

# The record of what the run left, beside the backup copies; its presence marks a whole-file run.
WRITTEN = "written.json"
# The record of a finished Undo; its presence makes a second Undo refuse.
UNDONE = "undone.json"
# Bumped when the shape of WRITTEN changes, so an older build never misreads a newer record.
VERSION = 1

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
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, data: dict) -> None:
    """Write a small record through a temp file and a rename, so a crash never leaves half a record."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def start(backup_root: Path, project: str, project_root: Path, paths: list[str], prefix: str) -> FileRun:
    """Copy every file the write may touch before it writes; BackupError means the write must not happen.

    *paths* are project-relative. Copied first, all of them, so the write never starts on a half-made backup
    (invariant 4: no backup, no write).
    """
    backup = RunBackup(Path(backup_root), project, new_run_id(prefix))
    keys = tuple(_rel(p).as_posix() for p in paths)
    for key in keys:
        backup.ensure(Path(project_root), key)
    return FileRun(backup, Path(project_root), keys)


def finish(run: FileRun) -> None:
    """Record the hash of each file as the run left it; Undo works only while every file still has it.

    Raises BackupError when the record cannot be written: the write itself is done, but without the record
    there is no safe Undo, and the caller must say so rather than offer one.
    """
    files = {key: _digest(run.project_root.joinpath(*_rel(key).parts)) for key in run.paths}
    try:
        _write_json(run.backup.folder / WRITTEN, {"version": VERSION, "run_id": run.run_id, "files": files})
    except OSError as exc:
        raise BackupError(f"cannot record the written files of run {run.run_id}: {exc}") from exc


def is_file_run(backup_root: Path, project: str, run_id: str) -> bool:
    """True when *run_id* is a whole-file run (its folder holds ``written.json``)."""
    folder = Path(backup_root) / safe_name(project, "project name") / safe_name(run_id, "run id")
    return (folder / WRITTEN).is_file()


def _written(folder: Path) -> dict[str, str | None]:
    """The files the run left and their hashes; BackupError for a damaged or newer record."""
    path = folder / WRITTEN
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupError(f"record of the written files unreadable: {path}: {exc}") from exc
    # A record of another shape (damaged, or written by a newer build) is never guessed at.
    if not (isinstance(data, dict) and data.get("version") == VERSION and isinstance(data.get("files"), dict)):
        raise BackupError(f"not a record of written files this version can read: {path}")
    files = data["files"]
    # Every value is a hash or None; anything else would make the comparison below meaningless.
    if not all(isinstance(k, str) and (v is None or isinstance(v, str)) for k, v in files.items()):
        raise BackupError(f"damaged record of written files: {path}")
    return files


def undo(backup_root: Path, project: str, project_root: Path, run_id: str, *, apply: bool) -> UndoResult:
    """Put the files of *run_id* back as they were before it, or say why not. Without *apply*, only checks.

    Order of the checks, each with its reason: an Undo already done (ALREADY), a file changed since the run
    (CHANGED, nothing is written then, not even the unchanged files, so the project is never left half
    undone), a backup that cannot be read (BAD_BACKUP). Only then are files written.
    """
    from .restore import load_run  # noqa: PLC0415 - restore imports the catalog layer; loaded on use only

    backup = load_run(Path(backup_root), project, run_id)
    files = _written(backup.folder)
    keys = tuple(sorted(files))
    # A second Undo would write the old state over whatever came after the first one.
    if (backup.folder / UNDONE).is_file():
        return UndoResult(keys, refused=ALREADY)
    root = Path(project_root)
    changed = tuple(k for k in keys if _digest(root.joinpath(*_rel(k).parts)) != files[k])
    if changed:
        return UndoResult(keys, refused=CHANGED, changed=changed)
    # Read every copy before writing any file, so a missing copy refuses before the project is touched.
    try:
        before = {k: backup.original_bytes(k) for k in keys}
    except BackupError:
        return UndoResult(keys, refused=BAD_BACKUP)
    restored: list[str] = []
    removed: list[str] = []
    for key in keys:
        target = root.joinpath(*_rel(key).parts)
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
    if apply:
        _write_json(backup.folder / UNDONE, {"run_id": run_id,
                                             "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    return UndoResult(keys, tuple(restored), tuple(removed))
