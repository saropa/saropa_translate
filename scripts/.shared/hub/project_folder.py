"""Where the hub keeps its folder inside a project: ``<project>/.saropa/translate/``.

The one Python definition of that path. ``.saropa/`` is shared by every Saropa
tool, so only the ``translate/`` folder inside it is the hub's: nothing here
reads, moves, ignores or un-ignores anything else in it.

Projects set up earlier have ``<project>/.saropa-translate/``. The first use of
:func:`project_folder` moves it, with these rules: an existing file in the new
folder is never overwritten, nothing is deleted except folders left empty by the
move, a read-only (protected) project is not touched, and when the move cannot
happen the old folder keeps being used.

The folder is committed with the project, but many projects ignore all of
``.saropa/``. :func:`keep_committed` and the move adjust the root ``.gitignore``
so the move does not change what git keeps.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

# The shared Saropa folder of a project, and the hub's own folder inside it.
SHARED_FOLDER = ".saropa"
PROJECT_FOLDER = f"{SHARED_FOLDER}/translate"
# The folder used before; read only to move it.
OLD_PROJECT_FOLDER = ".saropa-translate"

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
        # Committed old folder: it stays the project's folder, even if a new one also exists.
        if _tracked(root):
            return old
        migrate(root)
        # Read-only project, or the move failed: the data is still in the old folder.
        if old.is_dir() and not new.is_dir():
            return old
    return new


def migrate(project_root: Path) -> list[str]:
    """Move ``.saropa-translate/`` to ``.saropa/translate/``; returns the files left behind.

    A file stays behind when the new folder already has one of that name, or when
    it cannot be moved (in use). An empty list means nothing is left to move.
    """
    root = Path(project_root)
    old = root / OLD_PROJECT_FOLDER
    new = root / PROJECT_FOLDER
    # Nothing to move. A linked folder points somewhere this tool did not create, so it is left as it is.
    if not old.is_dir() or old.is_symlink() or os.path.isjunction(old):
        return []
    # A read-only project is never changed, not even to tidy the hub's own folder.
    if _protected(root):
        return _files(old)
    # Fix: a health check moved Contacts' 18 committed files into a folder its .gitignore ignores,
    # so git showed them all as deleted. Committed files are never moved by the tool.
    if _tracked(root):
        return _files(old)
    # Asked before the move, while git still knows the old paths.
    ignored = _was_ignored(root)
    moved = False
    # No new folder yet: one rename moves everything or nothing.
    if not os.path.lexists(new):
        try:
            new.parent.mkdir(exist_ok=True)
            os.rename(old, new)
            moved = True
        except OSError:
            # In use, or ``.saropa`` is a file: nothing moved, the old folder stays in use.
            return _files(old)
    else:
        moved = _merge(old, new)
    # The ignore rules follow the files only when some actually moved.
    if moved and ignored is not None:
        _set_ignored(root, ignored)
    return _files(old)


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


def _merge(old: Path, new: Path) -> bool:
    """Move each file of *old* that *new* does not have; True when at least one moved."""
    moved = False
    for relative in _files(old):
        source = old / relative
        target = new / relative
        # The new folder's file wins; the old one stays where it is for the person to compare.
        if os.path.lexists(target):
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            os.rename(source, target)
            moved = True
        except OSError:
            # In use or blocked: it stays in the old folder and is tried again next time.
            continue
    # Deepest first; rmdir refuses a folder that still holds anything, so no data can be removed.
    for folder, _, _ in sorted(os.walk(old), key=lambda item: len(item[0]), reverse=True):
        try:
            os.rmdir(folder)
        except OSError:
            continue
    return moved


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


def _tracked(root: Path) -> bool:
    """True when git tracks any file in the old folder; False outside git or when git cannot say."""
    done = _git(root, "ls-files", "--", OLD_PROJECT_FOLDER)
    return done is not None and done.returncode == 0 and bool(done.stdout.strip())


def _was_ignored(root: Path) -> bool | None:
    """Whether the old folder was kept out of git; None when that cannot be known.

    Only asked for an old folder with no committed files (those are never moved).
    """
    return _is_ignored(root, OLD_PROJECT_FOLDER)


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
