"""Where the hub keeps its folder inside a project: ``<project>/.saropa/translate/``.

The one Python definition of that path. ``.saropa/`` is shared by every Saropa
tool, so only the ``translate/`` folder inside it is the hub's: nothing here
reads, moves, ignores or un-ignores anything else in it.

Projects set up earlier have ``<project>/.saropa-translate/``. The first use of
:func:`project_folder` moves it, with these rules: when both folders hold a file of
one name the newer one is kept and the other is saved under ``MERGE_BACKUP`` inside
the new folder, nothing is deleted except folders left empty by the move, a
read-only (protected) project is not touched, a file in use stays where it is and
is moved by a later call, and when the move cannot happen the old folder keeps
being used. Files git tracks are moved with ``git mv`` so git shows a rename, not a
deletion; :func:`last_report` says in plain data what the latest move did, for the
Problems screen.

The folder is committed with the project, but many projects ignore all of
``.saropa/``. :func:`keep_committed` and the move adjust the root ``.gitignore``
so the move does not change what git keeps.
"""
from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

# The shared Saropa folder of a project, and the hub's own folder inside it.
SHARED_FOLDER = ".saropa"
PROJECT_FOLDER = f"{SHARED_FOLDER}/translate"
# The folder used before; read only to move it.
OLD_PROJECT_FOLDER = ".saropa-translate"
# Inside the new folder: the loser of a same-name conflict is kept here, so a merge deletes nothing.
MERGE_BACKUP = "merged-from-old-folder"
# Seconds before a move that left files behind (in use) is tried again; keeps the many callers of
# project_folder from running git and renames on every call while a file stays locked.
_RETRY_SECONDS = 30.0

# Ignore lines that exclude the whole shared folder. Git cannot re-include anything below an excluded
# folder, so each is rewritten to exclude the folder's contents instead. Anchored stays anchored.
_WHOLE_FOLDER = {f"{lead}{SHARED_FOLDER}{tail}": f"{lead or '**/'}{SHARED_FOLDER}/*"
                 for lead in ("", "/", "**/") for tail in ("", "/")}
# "Everything inside it" spellings need the keep line too (and "/**" must narrow to "/*", or the files stay
# ignored). Fix: they were not recognized, so moved history files became ignored. Their anchoring is kept.
_WHOLE_FOLDER.update({f"{lead}{SHARED_FOLDER}{tail}": f"{lead}{SHARED_FOLDER}/*"
                      for lead in ("", "/", "**/") for tail in ("/*", "/**")})
_KEEP_LINE = f"!/{PROJECT_FOLDER}/"
_IGNORE_LINE = f"/{PROJECT_FOLDER}/"
# A file name to ask git about: ignore rules are answered for paths, whether or not they exist.
_PROBE = "config.yaml"


@dataclass
class MoveReport:
    """What one move of the old folder did; the Problems screen words it (see ``setupchecks``)."""

    # Files that arrived in the new folder, relative with forward slashes.
    moved: list[str] = field(default_factory=list)
    # Same-name files saved under MERGE_BACKUP (relative to the new folder) instead of being overwritten.
    backed_up: list[str] = field(default_factory=list)
    # Files still in the old folder after the attempt.
    left_behind: list[str] = field(default_factory=list)
    # Why files were left: "" (none), "protected" (read-only project) or "in_use" (locked or blocked).
    reason: str = ""
    # True when git tracks moved files, so the person commits the rename.
    tracked: bool = False
    # When the attempt ended (monotonic), for the retry throttle.
    at: float = 0.0


# The latest move per project, so the health check can say what happened without moving anything again.
_REPORTS: dict[str, MoveReport] = {}


def last_report(project_root: Path) -> MoveReport | None:
    """The latest move of this project made in this process; None when nothing was moved or left behind."""
    return _REPORTS.get(str(Path(project_root)))


def project_folder(project_root: Path) -> Path:
    """The hub's folder of the project at *project_root*, moving an old one there first.

    Returns the old folder only when it could not be moved and there is no new
    one, so the project's settings and history never seem to vanish.
    """
    root = Path(project_root)
    new = root / PROJECT_FOLDER
    old = root / OLD_PROJECT_FOLDER
    # One stat for every project that has nothing to move.
    if old.is_dir():
        previous = _REPORTS.get(str(root))
        # A move that left files (in use) is retried, but not on every call.
        if previous is None or not previous.left_behind or time.monotonic() - previous.at >= _RETRY_SECONDS:
            migrate_report(root)
        # Read-only project, or the move failed: the data is still in the old folder.
        if old.is_dir() and not new.is_dir():
            return old
    return new


def migrate(project_root: Path) -> list[str]:
    """Move ``.saropa-translate/`` to ``.saropa/translate/``; returns the files left behind.

    An empty list means nothing is left to move. See :func:`migrate_report` for the full outcome.
    """
    return migrate_report(project_root).left_behind


def migrate_report(project_root: Path) -> MoveReport:
    """Move the old folder into the new one and say what happened.

    Safe to repeat: with no old folder nothing happens. Never deletes data: a same-name conflict keeps the
    newer file and saves the other under ``MERGE_BACKUP``; a file that cannot be moved (in use) stays and is
    tried again by the next call; a protected project and a linked folder are not touched.
    """
    root = Path(project_root)
    old = root / OLD_PROJECT_FOLDER
    new = root / PROJECT_FOLDER
    report = MoveReport(at=time.monotonic())
    # Nothing to move. A linked folder points somewhere this tool did not create, so it is left as it is.
    if not old.is_dir() or old.is_symlink() or os.path.isjunction(old):
        return report
    _REPORTS[str(root)] = report
    # A read-only project is never changed, not even to tidy the hub's own folder.
    if _protected(root):
        report.left_behind, report.reason = _files(old), "protected"
        return report
    # Asked before the move, while git still knows the old paths.
    tracked = _tracked_files(root)
    ignored = _was_ignored(root)
    # No new folder yet: one rename moves everything or nothing.
    if not os.path.lexists(new):
        before = _files(old)
        try:
            new.parent.mkdir(exist_ok=True)
            _rename(root, old, new, bool(tracked))
            report.moved = before
        except OSError:
            # In use, or ``.saropa`` is a file: nothing moved, the old folder stays in use.
            report.left_behind, report.reason = _files(old), "in_use"
            return report
    else:
        _merge(root, old, new, tracked, report)
    report.tracked = bool(tracked) and bool(report.moved)
    # Fix: committed files used to be left in the old folder because the move showed them as deleted in git.
    # Now ``git mv`` moves them (git shows a rename); the new folder must not stay ignored or the moved files
    # could never be committed again, so a rule that ignores it is removed first.
    if report.tracked:
        _drop_narrow_ignore(root)
    # The ignore rules follow the files only when some actually moved. Committed files are the exception: they
    # stay committed, so the old folder's ignore rule must not be copied onto the new folder.
    if report.moved and ignored is not None and not report.tracked:
        _set_ignored(root, ignored)
    report.left_behind = _files(old)
    if report.left_behind and not report.reason:
        report.reason = "in_use"
    return report


def keep_committed(project_root: Path) -> None:
    """After writing into the hub's folder: make sure an ignored ``.saropa/`` does not hide it from git."""
    root = Path(project_root)
    # Only the new folder has rules to adjust; a protected project is never changed.
    if (root / PROJECT_FOLDER).is_dir() and not _protected(root):
        _set_ignored(root, False)


def keep_committed_for(file: Path) -> None:
    """:func:`keep_committed` for the project that holds *file*; nothing when it is not in a project's hub folder.

    For writers that only know the file they made (the history stores).
    """
    for folder in Path(file).parents:
        # The hub's folder is recognized by both its names, so a store in the tool's data folder never matches.
        if folder.name == "translate" and folder.parent.name == SHARED_FOLDER:
            keep_committed(folder.parent.parent)
            return


def _merge(root: Path, old: Path, new: Path, tracked: set[str], report: MoveReport) -> None:
    """Move each file of *old* into *new*; a same-name file keeps the newer copy and backs up the other."""
    for relative in _files(old):
        source = old / relative
        target = new / relative
        is_tracked = f"{OLD_PROJECT_FOLDER}/{relative}" in tracked
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not os.path.lexists(target):
                _rename(root, source, target, is_tracked)
                report.moved.append(relative)
                continue
            # A name in both folders: the newer copy stays in place, the other goes to the backup folder.
            backup = _backup_path(new, relative)
            backup.parent.mkdir(parents=True, exist_ok=True)
            if source.stat().st_mtime > target.stat().st_mtime:
                # Old copy is newer: park the new folder's copy first, then put the old one in its place.
                os.rename(target, backup)
                try:
                    _rename(root, source, target, is_tracked)
                except OSError:
                    # The old file is locked: put the new folder's copy back so nothing changed.
                    os.rename(backup, target)
                    raise
                report.moved.append(relative)
            else:
                # New copy is newer (or equal): the old file is the one kept aside, nothing is overwritten.
                _rename(root, source, backup, is_tracked)
            report.backed_up.append(backup.relative_to(new).as_posix())
        except OSError:
            # In use or blocked: it stays in the old folder and is tried again next time.
            report.reason = "in_use"
            continue
    # Deepest first; rmdir refuses a folder that still holds anything, so no data can be removed.
    for folder, _, _ in sorted(os.walk(old), key=lambda item: len(item[0]), reverse=True):
        try:
            os.rmdir(folder)
        except OSError:
            continue


def _backup_path(new: Path, relative: str) -> Path:
    """A free path under the new folder's backup folder for the file *relative*; never an existing file."""
    base = new / MERGE_BACKUP / relative
    candidate, number = base, 1
    # A second conflict on the same name (a repeated merge) must not overwrite the first backup.
    while os.path.lexists(candidate):
        number += 1
        candidate = base.with_name(f"{base.name}.{number}")
    return candidate


def _rename(root: Path, source: Path, target: Path, tracked: bool) -> None:
    """Rename *source* to *target*; tracked files go through ``git mv`` so git records a rename.

    Falls back to a plain rename when git cannot do it (no repository, index locked): the data still moves.
    Raises OSError when the plain rename fails too (file in use).
    """
    if tracked:
        done = _git(root, "mv", "-f", "--", str(source), str(target))
        if done is not None and done.returncode == 0:
            return
    os.rename(source, target)


def _files(folder: Path) -> list[str]:
    """Every file below *folder*, relative with forward slashes."""
    return sorted((Path(base) / name).relative_to(folder).as_posix()
                  for base, _, names in os.walk(folder) for name in names)


def _protected(root: Path) -> bool:
    """True when nothing may be written into the project (saropa_lints and the owner's protected folders)."""
    # Imported on use: the gate module loads the translation package's path rules.
    from hub.engines.gate import _target_paths  # noqa: PLC0415

    return _target_paths().is_protected(root)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess | None:
    """Run a read-only git command in *root*; None when git is not available or does not answer."""
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=30, check=False,
                              # No console window flashing up from the background helper on Windows.
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None


def _is_ignored(root: Path, folder: str) -> bool | None:
    """Whether git's ignore rules cover a file in *folder*; None outside a git repository."""
    done = _git(root, "check-ignore", "--quiet", "--no-index", f"{folder}/{_PROBE}")
    # 0 ignored, 1 not ignored; anything else means git cannot say.
    if done is None or done.returncode not in (0, 1):
        return None
    return done.returncode == 0


def _tracked_files(root: Path) -> set[str]:
    """Paths (relative to the project, forward slashes) git tracks in the old folder; empty outside git."""
    done = _git(root, "ls-files", "-z", "--", OLD_PROJECT_FOLDER)
    if done is None or done.returncode != 0:
        return set()
    return {p.decode("utf-8", "replace") for p in done.stdout.split(b"\0") if p}


def _was_ignored(root: Path) -> bool | None:
    """Whether the old folder was kept out of git; None when that cannot be known.

    Only asked for an old folder with no committed files (those are never moved).
    """
    return _is_ignored(root, OLD_PROJECT_FOLDER)


# Lines that ignore only the new folder: the shape this tool writes, and the spellings people use.
_NARROW_LINES = {f"{lead}{PROJECT_FOLDER}{tail}" for lead in ("", "/", "**/") for tail in ("", "/")}


def _drop_narrow_ignore(root: Path) -> None:
    """Remove the root ``.gitignore`` lines that ignore ``.saropa/translate`` itself, then keep it visible.

    Only run after committed files moved there: a project that ignored the new folder while committing the
    old one would otherwise lose its history files to the ignore rule on the next new file.
    """
    path = root / ".gitignore"
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError):
        return
    lines = text.splitlines()
    kept = [line for line in lines if line.strip() not in _NARROW_LINES]
    if len(kept) != len(lines):
        end = "\r\n" if "\r\n" in text else "\n"
        try:
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(end.join(kept) + end)
        except OSError:
            return
    # A whole-folder rule above may still hide it: the usual keep line handles that.
    _set_ignored(root, False)


def _set_ignored(root: Path, wanted: bool) -> None:
    """Change the root ``.gitignore`` so the hub's folder, and only it, is ignored or kept as *wanted*."""
    path = root / ".gitignore"
    try:
        # newline="" keeps the file's own line endings.
        with open(path, encoding="utf-8", newline="") as handle:
            text = handle.read()
    except FileNotFoundError:
        text = ""
    except (OSError, UnicodeDecodeError):
        # An unreadable ignore file is not rewritten.
        return
    end = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    whole = [i for i, line in enumerate(lines) if line.strip() in _WHOLE_FOLDER]
    # Un-ignoring only ever rewrites a whole-folder line; without one there is nothing to ask git about.
    if not wanted and not whole:
        return
    # Either line already there means this was decided before: the project keeps the folder out of git on
    # purpose, or another rule still hides it. Without this each new store file added one more keep line.
    if not wanted and any(line.strip() in (_IGNORE_LINE, _KEEP_LINE) for line in lines):
        return
    now = _is_ignored(root, PROJECT_FOLDER)
    # Already right, or not a git repository: the file is not touched.
    if now is None or now == wanted:
        return
    if wanted:
        lines.append(_IGNORE_LINE)
    else:
        for i in whole:
            lines[i] = _WHOLE_FOLDER[lines[i].strip()]
        # After the last rewritten line, because the later rule wins.
        lines.insert(whole[-1] + 1, _KEEP_LINE)
    try:
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(end.join(lines) + end)
    except OSError:
        # A read-only ignore file: the files are moved and readable either way.
        return
