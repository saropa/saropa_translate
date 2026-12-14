"""The folders the hub uses, read for Setup > Engine > Folders and disk: path, size and the free space of the drive.

Why: every folder row on that screen shows the full path, how much the folder holds and how much room its drive
has, so a person decides about a folder with the facts beside the buttons that change it. The reading is read
only: it walks nothing outside the listed folders and changes nothing.

``read`` takes ``(id, path)`` pairs and the live resources (``hub.pc_profile.live``) and returns one dict each:
``id``, ``path``, ``exists``, ``size_bytes`` / ``size_text`` (None when the folder is missing or the walk was
cut off), ``free_bytes`` / ``free_text`` (the drive; read at the nearest existing parent for a folder not
created yet) and ``drive``.
"""
from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

GB = 1_000_000_000
# A walk stops after this many entries: a folder with more is reported without a size rather than stalling the
# status check (the model folders hold hundreds of files, not millions).
MAX_ENTRIES = 50_000


def size_text(n: int | None) -> str | None:
    """``6.6 GB`` for a byte count (one decimal; MB below 1 GB), None when unknown."""
    if n is None:
        return None
    if n >= GB:
        return f"{n / GB:.1f} GB"
    return f"{n / 1_000_000:.1f} MB" if n >= 1_000_000 else f"{n / 1000:.0f} KB"


def folder_bytes(folder: Path) -> int | None:
    """Bytes of every file under *folder*; None when it is missing or holds more than ``MAX_ENTRIES`` entries.

    Links are not followed (a junction left by a data move would count the target twice and could loop).
    """
    if not folder.is_dir():
        return None
    total = 0
    seen = 0
    stack = [str(folder)]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    seen += 1
                    if seen > MAX_ENTRIES:
                        return None
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        # One unreadable entry must not hide the rest of the folder.
                        continue
        except OSError:
            continue
    return total


def _free(resources, folder: Path):
    """The free-space reading of the drive of *folder*, taken at its nearest existing parent."""
    probe = folder
    # A folder made by a later step does not exist yet, but its drive has room to report.
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    return resources.free_disk(probe)


def read(entries: Iterable[tuple[str, Path | str]], resources) -> list[dict]:
    """One dict per ``(id, path)`` entry; a path listed twice (same id) is read once."""
    out: list[dict] = []
    done: set[str] = set()
    for folder_id, raw in entries:
        if folder_id in done or not raw:
            continue
        done.add(folder_id)
        folder = Path(raw)
        size = folder_bytes(folder)
        reading = _free(resources, folder)
        free = reading.free if reading.ok else None
        out.append({"id": folder_id, "path": str(folder), "exists": folder.is_dir(),
                    "size_bytes": size, "size_text": size_text(size),
                    "free_bytes": free, "free_text": size_text(free),
                    "drive": folder.drive or folder.anchor or None})
    return out
