"""Per-run backup of catalog files before their first write (WS09 task 1, hub plan 6.6, invariant 4).

Before a run writes a catalog file for the first time, the file's bytes are
copied to ``<backup root>/<project>/<run id>/<resource path>``. Later writes
in the same run do not copy again, so the backup always holds the state
before the run. Run-end re-verify (task 4) and ``actions undo`` (plan 8.5)
restore from it.

Default root: ``%LOCALAPPDATA%\\saropa-translate\\backups`` (plan 6.6). It
does not exist in the cloud or in tests, so the default refuses to guess a
folder when the variable is missing; tests and the storage profile (C14)
always pass an explicit root. LOCAL-VERIFY: the real default on Windows.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath

import data_paths  # noqa: E402 - scripts/.shared: the single data-root definition

# Folder names under the data root (plan 11: per-machine state).
APP_FOLDER = "saropa-translate"
BACKUP_FOLDER = "backups"
# Records which files did not exist before the run, so restore removes them
# instead of leaving a file the run created.
MANIFEST = "manifest.json"
# Project names and run ids become folder names: letters, digits, dot,
# dash and underscore only, so neither can climb out of the backup root.
_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class BackupError(OSError):
    """A backup could not be made or restored; the caller must not write."""


def default_root() -> Path:
    """``<data root>\\backups``: under the one data root (a non-system drive when one exists)."""
    # The root is derived in one place; backups never get a folder of their own on the system drive.
    return data_paths.hub_root() / BACKUP_FOLDER


def case_collision(parent: Path, name: str) -> bool:
    """True when *name* is not a folder of *parent* by its exact spelling, yet *parent* opens it (another spelling owns it).

    Why: ``safe_name`` accepts "Foo" and "foo" as two projects, but on a case-insensitive disk (Windows, macOS) both
    open one folder, so the second project would read (and write into) the first one's backups or briefs. The
    folder's own name list is compared with the exact name and ``exists`` decides, so on a case-sensitive disk,
    where the two folders really are apart, there is no collision.
    """
    try:
        return name not in os.listdir(parent) and (Path(parent) / name).exists()
    except OSError:
        # A missing or unreadable parent holds no other project's folder.
        return False


def safe_name(value: str, what: str) -> str:
    """*value* when it is a safe single folder name, else BackupError."""
    # A separator or ".." in a project name or run id would write outside the root.
    # Fix: _SAFE.match let "run\n" through, because "$" also matches before a final line break, so a
    # name with a trailing newline became a folder name. fullmatch takes the whole text or nothing.
    if not isinstance(value, str) or not _SAFE.fullmatch(value) or value in (".", ".."):
        raise BackupError(f"{what} must be letters, digits, '.', '-' or '_': {value!r}")
    return value


def _rel(resource_path: str) -> PurePosixPath:
    """A resource path as a relative path that stays inside the run folder."""
    rel = PurePosixPath(resource_path.replace("\\", "/"))
    # Adapter refs are already root-relative; this guards a hand-built ref.
    # Fix: "C:/x" or "C:x" is not absolute to PurePosixPath, but joining its "C:" part on Windows replaces the
    # whole base path, so a copy or restore would leave the run folder and the project. Every part is checked
    # with the Windows rules (on any OS), because "a/C:x" replaces the drive just the same.
    drive = any(PureWindowsPath(part).drive for part in rel.parts)
    if rel.is_absolute() or drive or ".." in rel.parts or not rel.parts:
        raise BackupError(f"resource path must be project-relative: {resource_path!r}")
    return rel


@dataclass
class RunBackup:
    """The backup folder of one run of one project.

    Fields:
        root: backup root (default ``default_root()``).
        project: project name (a safe folder name).
        run_id: the run id passed to ``commit_value`` (a safe folder name).
        saved: resource paths already copied in this run.
        absent: resource paths that had no file before the run.
    """

    root: Path
    project: str
    run_id: str
    saved: set[str] = field(default_factory=set)
    absent: set[str] = field(default_factory=set)
    # True once the retention pass for this run's backup has been triggered (it runs once per run, not per file).
    _announced: bool = field(default=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Validate names up front, so a bad id fails before any file is touched."""
        safe_name(self.project, "project name")
        safe_name(self.run_id, "run id")
        self.root = Path(self.root)
        # Fix: "Foo" and "foo" opened one backup folder on a case-insensitive disk, so a run of one project wrote
        # into (and an Undo read from) the other's. The folder belongs to the spelling that made it.
        if case_collision(self.root, self.project):
            raise BackupError(f"the backup folder for {self.project!r} belongs to a project spelled differently")

    @property
    def folder(self) -> Path:
        """``<root>/<project>/<run id>``."""
        return self.root / self.project / self.run_id

    def path_for(self, resource_path: str) -> Path:
        """Where the backup copy of *resource_path* lives."""
        return self.folder.joinpath(*_rel(resource_path).parts)

    def ensure(self, project_root: Path, resource_path: str) -> Path | None:
        """Copy the file before its first write in this run; return the backup path.

        Returns None when the file did not exist (recorded as absent). A
        failed copy raises BackupError: the write must not go ahead without
        its backup (invariant 4).
        """
        key = _rel(resource_path).as_posix()
        target = self.path_for(key)
        # Already saved in this run: the first copy is the pre-run state.
        if key in self.saved:
            return None if key in self.absent else target
        source = Path(project_root).joinpath(*_rel(key).parts)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            # A missing file is a valid pre-run state; restore will delete it.
            if not source.exists():
                self.absent.add(key)
                copied = None
            else:
                shutil.copy2(source, target)
                copied = target
            self.saved.add(key)
            self._write_manifest()
        except OSError as exc:
            raise BackupError(f"cannot back up {key} to {target}: {exc}") from exc
        return copied

    def original_bytes(self, resource_path: str) -> bytes | None:
        """Pre-run bytes of *resource_path*, or None when it had no file; BackupError if never saved."""
        key = _rel(resource_path).as_posix()
        # Restoring something this run never backed up would invent state.
        if key not in self.saved:
            raise BackupError(f"{key} was not backed up in run {self.run_id}")
        if key in self.absent:
            return None
        try:
            return self.path_for(key).read_bytes()
        except OSError as exc:
            raise BackupError(f"backup of {key} is unreadable: {exc}") from exc

    def _write_manifest(self) -> None:
        """Record saved and absent paths next to the copies (for undo after a restart)."""
        data = {"project": self.project, "run_id": self.run_id,
                "saved": sorted(self.saved), "absent": sorted(self.absent)}
        tmp = self.folder / (MANIFEST + ".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.folder / MANIFEST)
        # Retention (owner ruling: keep the newest backups per project): the first manifest means the backup
        # folder now exists and is a real backup, so older ones are cleared once per run, never mid-copy.
        if not self._announced:
            self._announced = True
            # Imported here: backup_retention imports this module (default_root, MANIFEST).
            from . import backup_retention  # noqa: PLC0415
            backup_retention.after_backup(self.root, self.project, self.run_id)
