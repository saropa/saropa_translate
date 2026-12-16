"""The tool's log folders: their sizes, and ``engines clean-logs`` (delete old ``*.log`` files, keep the newest).

Why: logs grew to several gigabytes. Setup > Engine > Folders shows each log folder's size, and Clean Logs removes the
old files. Two folders hold logs: the tool's own ``logs`` folder and the Ollama server logs folder. ``log_folders`` is the
ONE place that names them, so moving Ollama's logs into the tool's folder (or anywhere else) changes one function.

Rules of the cleanup:

* only files named ``*.log`` (rotated ``server-N.log`` included) are ever deleted; other files and the folders themselves stay;
* the newest ``*.log`` of each folder is kept so the running session still has a log;
* a file another program holds open is skipped and reported (it is never forced);
* a link (junction or symbolic link) is never followed or deleted.

Reading uses ``os.scandir`` inside ``with`` (each directory handle closes before the next opens) and a walk cap, so the
status check never runs out of file handles (EMFILE) however many logs there are.
"""
from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from pathlib import Path

from hub.engines import data_move

SCHEMA = "engines-clean-logs.v1"
# Folder ids the Folders rows use (strings in dashboard/strings/engines.en.json: engines.folderrow.<id>).
HUB_LOGS, OLLAMA_LOGS = "hub_logs", "ollama_logs"
# Same cap as hub.engines.folders: a folder with more entries is reported without a total instead of stalling the check.
MAX_ENTRIES = 50_000


def log_folders(root: Path, ollama_folder: Path | None) -> list[dict]:
    """The log folders: ``{"id", "path", "recursive"}`` each, tool logs first.

    The Ollama server logs live in *ollama_folder* (``%LOCALAPPDATA%\\Ollama``) until they are redirected into the tool's
    ``logs`` folder; from then on the folder is the same one (or inside it) and is not listed twice. Ollama's folder also
    holds its database and models, so only its top level is searched (``recursive`` False); the tool's own folder holds
    nothing but logs and per-project subfolders of them.
    """
    hub = Path(root) / "logs"
    found = [{"id": HUB_LOGS, "path": hub, "recursive": True}]
    if ollama_folder is not None and not _inside(Path(ollama_folder), hub):
        found.append({"id": OLLAMA_LOGS, "path": Path(ollama_folder), "recursive": False})
    return found


def _inside(folder: Path, parent: Path) -> bool:
    """True when *folder* is *parent* or below it (case-insensitive, as Windows paths are)."""
    f = os.path.normcase(os.path.abspath(folder))
    p = os.path.normcase(os.path.abspath(parent))
    return f == p or f.startswith(p.rstrip("\\/") + os.sep)


def _is_log(name: str) -> bool:
    """A log by name only: ``server.log``, ``server-3.log``, ``app.log``; ``server.log.bak`` is not one."""
    return name.lower().endswith(".log")


def list_logs(folder: Path, recursive: bool) -> list[tuple[Path, int, float]] | None:
    """``(path, bytes, mtime)`` of every ``*.log`` file; None when the walk passed ``MAX_ENTRIES`` (too many to total)."""
    out: list[tuple[Path, int, float]] = []
    if not folder.is_dir():
        return out
    seen = 0
    stack = [str(folder)]
    while stack:
        current = stack.pop()
        try:
            # The with-block closes this directory's handle before the next one opens: at most one is open at a time.
            with os.scandir(current) as it:
                for entry in it:
                    seen += 1
                    if seen > MAX_ENTRIES:
                        return None
                    try:
                        if entry.is_symlink() or data_move.is_link(entry.path):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if recursive:
                                stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False) and _is_log(entry.name):
                            st = entry.stat(follow_symlinks=False)
                            out.append((Path(entry.path), st.st_size, st.st_mtime))
                    except OSError:
                        # One unreadable entry must not hide the rest of the folder.
                        continue
        except OSError:
            continue
    return out


def read(folders: Iterable[dict], resources) -> list[dict]:
    """The Folders rows' facts per log folder: log bytes (not the whole folder), file count, free space of the drive.

    Read only. ``size_bytes`` is None when the folder is missing or too large to total.
    """
    from hub.engines import folders as _folders  # noqa: PLC0415 - shares the size words and the free-space probe

    rows: list[dict] = []
    for spec in folders:
        folder = Path(spec["path"])
        logs = list_logs(folder, spec["recursive"])
        total = None if logs is None else sum(size for _p, size, _m in logs)
        reading = _folders._free(resources, folder)  # noqa: SLF001 - the one nearest-existing-parent rule
        free = reading.free if reading.ok else None
        rows.append({"id": spec["id"], "path": str(folder), "exists": folder.is_dir(),
                     "size_bytes": total, "size_text": _folders.size_text(total),
                     "files": None if logs is None else len(logs),
                     "free_bytes": free, "free_text": _folders.size_text(free),
                     "drive": folder.drive or folder.anchor or None})
    return rows


def plan(spec: dict, locked: Callable[[Path], bool]) -> dict:
    """What cleaning one folder would do: ``remove`` (deletable), ``in_use`` (held by a program), ``keep`` (newest)."""
    logs = list_logs(Path(spec["path"]), spec["recursive"])
    if logs is None:
        # Too many entries to judge which is newest: delete nothing rather than guess.
        return {"id": spec["id"], "path": str(spec["path"]), "keep": None, "remove": [], "in_use": [], "too_many": True,
                "total_bytes": None}
    # Newest by modification time stays so the current session still has a log to write to and read.
    logs.sort(key=lambda row: (row[2], str(row[0])), reverse=True)
    keep = logs[0] if logs else None
    remove, in_use = [], []
    for path, size, _mtime in logs[1:]:
        (in_use if locked(path) else remove).append({"path": str(path), "bytes": size})
    return {"id": spec["id"], "path": str(spec["path"]), "keep": str(keep[0]) if keep else None, "remove": remove,
            "in_use": in_use, "too_many": False, "total_bytes": sum(size for _p, size, _m in logs)}


def clean(folders: Iterable[dict], locked: Callable[[Path], bool], *, dry_run: bool) -> dict:
    """Plan (and unless *dry_run* carry out) the cleanup of every folder; one entry per folder plus the totals."""
    entries: list[dict] = []
    freed = 0
    for spec in folders:
        entry = plan(spec, locked)
        entry["deleted"], entry["failed"] = [], []
        if not dry_run:
            for row in list(entry["remove"]):
                try:
                    Path(row["path"]).unlink()
                except FileNotFoundError:
                    # Gone between the look and the delete: nothing to free, nothing to report.
                    entry["remove"].remove(row)
                    continue
                except PermissionError:
                    # A program took the file after the look: the same "in use" answer as a held file.
                    entry["remove"].remove(row)
                    entry["in_use"].append(row)
                    continue
                except OSError as exc:
                    entry["remove"].remove(row)
                    entry["failed"].append({**row, "error": str(exc)})
                    continue
                entry["deleted"].append(row["path"])
                freed += row["bytes"]
        entry["remove_bytes"] = sum(r["bytes"] for r in entry["remove"])
        entry["in_use_bytes"] = sum(r["bytes"] for r in entry["in_use"])
        # What the folder holds of logs after the run (a dry run: unchanged).
        if entry["total_bytes"] is not None and not dry_run:
            entry["size_after_bytes"] = entry["total_bytes"] - sum(r["bytes"] for r in entry["remove"] if r["path"] in entry["deleted"])
        else:
            entry["size_after_bytes"] = entry["total_bytes"]
        entries.append(entry)
    removable = sum(e["remove_bytes"] for e in entries) if dry_run else 0
    return {"folders": entries, "freed_bytes": freed, "removable_bytes": removable,
            "removable_count": sum(len(e["remove"]) for e in entries) if dry_run else 0}
