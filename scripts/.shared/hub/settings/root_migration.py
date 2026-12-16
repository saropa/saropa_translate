"""One-time move of the old data root (``%LOCALAPPDATA%\\saropa-translate``) to the derived non-system-drive root.

Why: the tool must not write to the system drive (owner rule), but earlier versions kept every per-machine
file (logs, MT cache, settings, ``keys.dpapi``, ``tool.json``, health snapshots, backups) there. ``paths.default_root``
now picks another drive; this module brings the existing contents across.

Rules (each one is a test):

* Per file, one at a time, with at most two file handles open (source and destination): the folders hold about
  a thousand files and two gigabytes, so nothing is listed or loaded whole beyond the file names.
* Same drive: rename. Another drive: copy to ``<name>.moving`` beside the destination, check the size, rename it
  into place, then delete the source. A failed or half-done copy never deletes the source.
* A locked file (another program has it open) stays where it is and is reported; the next run retries it.
* Nothing is overwritten and nothing unmoved is deleted: a destination that already holds a different file keeps
  both, and the old one is reported as a conflict. A destination holding an identical file lets the old one go.
* Idempotent: a second run finds nothing left (or only what stayed behind) and changes nothing else.
* ``keys.dpapi`` is bound to the Windows user, not the drive, so moving it keeps it readable.

Standard library only, so it loads anywhere (same rule as ``paths.py``). Never run against the real folder by tests.
"""
from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from pathlib import Path

# Suffix of a file being copied across drives; a leftover one is an unfinished copy and is replaced next run.
PARTIAL_SUFFIX = ".moving"
# Copy block size: bounded memory for multi-gigabyte files.
BLOCK = 4 * 1024 * 1024
# Reasons a file stayed behind (the screen words each one).
LOCKED = "locked"
CONFLICT = "conflict"
FAILED = "failed"


def legacy_root(environ: dict | None = None) -> Path | None:
    """The old default root, or None where there never was one (no ``LOCALAPPDATA``)."""
    env = os.environ if environ is None else environ
    local = (env.get("LOCALAPPDATA") or "").strip()
    # Only Windows had a LOCALAPPDATA default; elsewhere the root never lived under it.
    return Path(local) / "saropa-translate" if local and os.name == "nt" else None


def _same_drive(a: Path, b: Path) -> bool:
    """True when both paths are on one drive (a rename works)."""
    return os.path.splitdrive(os.path.abspath(a))[0].lower() == os.path.splitdrive(os.path.abspath(b))[0].lower()


def scan(old: Path, new: Path) -> dict:
    """Read-only count of what is still under *old*: ``{"files": n, "bytes": n}``. Changes nothing."""
    files = size = 0
    # A missing folder, the same folder or a folder inside the target holds nothing to move.
    if not old.is_dir() or _same(old, new):
        return {"files": 0, "bytes": 0}
    for _folder, _dirs, names in os.walk(old):
        for name in names:
            try:
                size += os.stat(os.path.join(_folder, name)).st_size
            except OSError:
                # A file that vanished or cannot be read counts as a file with no known size.
                pass
            files += 1
    return {"files": files, "bytes": size}


def _same(a: Path, b: Path) -> bool:
    """True when *a* and *b* name one folder (case-insensitive on Windows)."""
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _identical(a: Path, b: Path) -> bool:
    """True when two files have the same size and modification time (a finished earlier copy)."""
    try:
        sa, sb = os.stat(a), os.stat(b)
    except OSError:
        return False
    # Copies keep the modification time (copystat), so equal size and time mean the same content.
    return sa.st_size == sb.st_size and int(sa.st_mtime) == int(sb.st_mtime)


def _move_file(src: Path, dst: Path, same_drive: bool) -> None:
    """Move one file; raises OSError when it cannot (the caller keeps the source)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    # Same drive: one rename, no data copied, never leaves a half file.
    if same_drive:
        os.replace(src, dst)
        return
    partial = dst.with_name(dst.name + PARTIAL_SUFFIX)
    try:
        with open(src, "rb") as read, open(partial, "wb") as write:
            shutil.copyfileobj(read, write, BLOCK)
        shutil.copystat(src, partial)
        # A short copy (disk full, drive removed) must never be taken for the file.
        if os.stat(partial).st_size != os.stat(src).st_size:
            raise OSError("copy is shorter than the original")
        os.replace(partial, dst)
    except OSError:
        # The unfinished copy goes; the source is untouched, so nothing is lost.
        try:
            os.unlink(partial)
        except OSError:
            pass
        raise
    # Only a verified copy lets the source go. If it cannot be deleted (locked), the copy stays and the
    # next run sees an identical destination and retries the delete.
    os.unlink(src)


def _prune(old: Path) -> None:
    """Remove folders under *old* that are now empty (deepest first); a folder with anything left stays."""
    for folder, _dirs, _names in os.walk(old, topdown=False):
        try:
            os.rmdir(folder)
        except OSError:
            # Not empty (a file stayed behind) or in use: leave it.
            pass


def migrate(old: Path, new: Path, progress: Callable[[int, int], None] | None = None) -> dict:
    """Move everything under *old* into *new*; returns ``{moved, bytes, left: [{path, reason}], old, new}``.

    *progress* is called after each file with (files done, files total) for a run bar.
    """
    result: dict = {"old": str(old), "new": str(new), "moved": 0, "bytes": 0, "left": []}
    if not old.is_dir() or _same(old, new):
        return result
    # A target inside the old folder would be walked into itself.
    if _inside(new, old):
        result["left"].append({"path": str(old), "reason": FAILED})
        return result
    same_drive = _same_drive(old, new)
    # The list of file paths only (not contents): about a thousand names.
    todo = [Path(f) / n for f, _d, names in os.walk(old) for n in names]
    for done, src in enumerate(todo, 1):
        dst = new / src.relative_to(old)
        try:
            size = os.stat(src).st_size
            if dst.exists():
                if _identical(src, dst):
                    # A copy from an earlier run: only the source delete is left.
                    os.unlink(src)
                else:
                    # Never overwrite: both stay, the old one is reported.
                    result["left"].append({"path": str(src), "reason": CONFLICT})
                    continue
            else:
                _move_file(src, dst, same_drive)
            result["moved"] += 1
            result["bytes"] += size
        except PermissionError:
            result["left"].append({"path": str(src), "reason": LOCKED})
        except OSError:
            # A file in use on Windows raises a sharing violation (an OSError, not always PermissionError).
            result["left"].append({"path": str(src), "reason": LOCKED if _busy(src) else FAILED})
        if progress:
            progress(done, len(todo))
    _prune(old)
    return result


def _busy(src: Path) -> bool:
    """True when *src* exists but cannot be opened for reading (another program holds it)."""
    try:
        with open(src, "rb"):
            return False
    except OSError:
        return src.exists()


def _inside(child: Path, parent: Path) -> bool:
    """True when *child* is *parent* or below it."""
    c, p = os.path.normcase(os.path.abspath(child)), os.path.normcase(os.path.abspath(parent))
    return c == p or c.startswith(p.rstrip("\\/") + os.sep)
