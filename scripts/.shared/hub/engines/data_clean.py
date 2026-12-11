"""Sizes of Ollama's logs and update downloads, and the cleanup that deletes the old ones.

``scan`` reads ``%LOCALAPPDATA%\\Ollama`` (through the junction after a move) and changes nothing. ``clean`` deletes,
for good, only files it recognizes by name:

* rotated logs: ``server-N.log``, ``app-N.log``, ``upgrade-N.log``;
* the current logs ``server.log``, ``app.log``, ``upgrade.log``, only when no program holds them;
* downloaded installers: ``OllamaSetup*.exe`` under ``updates_v2``.

The database, settings, models and every file with any other name are never touched. A file another program holds is
skipped and reported with its size; ``clean_with_restart`` quits Ollama first so the current log can go too.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path

from hub.engines import data_move

SCHEMA = "engines-ollama-data.v1"
# The folder Ollama's updater downloads installers into.
DOWNLOADS = "updates_v2"
# Names are matched whole, so nothing like "server-notes.log" is ever taken for a log of Ollama's.
_OLD_LOG = re.compile(r"(?:server|app|upgrade)-\d+\.log", re.IGNORECASE)
_CURRENT_LOG = re.compile(r"(?:server|app|upgrade)\.log", re.IGNORECASE)
_INSTALLER = re.compile(r"OllamaSetup[\w.-]*\.exe", re.IGNORECASE)
KIND_OLD_LOG, KIND_LOG, KIND_DOWNLOAD, KIND_OTHER = "old_log", "log", "download", "other"
# A current log this large is worth offering to clear, which needs Ollama closed for a moment.
LARGE_LOG_BYTES = 100_000_000


def classify(rel: str) -> str:
    """What a file is, from its path inside the Ollama folder (``/`` separators)."""
    parts = rel.split("/")
    # Logs live at the top of the folder only.
    if len(parts) == 1:
        if _OLD_LOG.fullmatch(parts[0]):
            return KIND_OLD_LOG
        if _CURRENT_LOG.fullmatch(parts[0]):
            return KIND_LOG
        return KIND_OTHER
    if parts[0].lower() == DOWNLOADS and _INSTALLER.fullmatch(parts[-1]):
        return KIND_DOWNLOAD
    return KIND_OTHER


def scan(folder: Path | None, locked: Callable[[Path], bool]) -> dict:
    """Total size, the logs' size, the downloads' size and every log and download with its size. Read only.

    ``files`` paths are spelled under *folder* (they open through the junction after a move). ``error`` is set when the
    folder is there but cannot be read, for instance when the drive it was moved to is not connected.
    """
    out = {"exists": False, "total_bytes": 0, "logs_bytes": 0, "downloads_bytes": 0, "cleanable_bytes": 0,
           "cleanable_count": 0, "files": [], "large_in_use": [], "error": None}
    if folder is None or not os.path.lexists(folder):
        return out
    try:
        # manifest lists through *folder* when it is a junction and never follows a link inside it.
        found, _links = data_move.manifest(Path(folder))
    except OSError as exc:
        return {**out, "error": str(exc)}
    out["exists"] = True
    for rel, size in found.items():
        out["total_bytes"] += size
        kind = classify(rel)
        in_downloads = rel.split("/")[0].lower() == DOWNLOADS and "/" in rel
        if kind in (KIND_LOG, KIND_OLD_LOG):
            out["logs_bytes"] += size
        elif in_downloads:
            out["downloads_bytes"] += size
        else:
            # The database, settings and anything unknown count in the total only.
            continue
        path = Path(folder) / rel
        held = kind != KIND_OTHER and locked(path)
        cleanable = kind != KIND_OTHER and not held
        if cleanable and size:
            out["cleanable_bytes"] += size
            out["cleanable_count"] += 1
        row = {"path": str(path), "rel": rel, "bytes": size, "kind": kind, "in_use": held, "cleanable": cleanable}
        out["files"].append(row)
        if held and kind == KIND_LOG and size >= LARGE_LOG_BYTES:
            out["large_in_use"].append(row)
    # Largest first: what takes the room is what the person looks for.
    out["files"].sort(key=lambda r: (-r["bytes"], r["rel"]))
    return out


def clean(folder: Path, locked: Callable[[Path], bool]) -> dict:
    """Delete every recognized log and installer no program holds; what was freed, and what was kept and why."""
    before = scan(folder, locked)
    if before["error"]:
        raise data_move.Failed("unreadable", before["error"])
    deleted: list[str] = []
    in_use: list[dict] = []
    failed: list[dict] = []
    freed = 0
    for row in before["files"]:
        if row["kind"] == KIND_OTHER:
            continue
        if row["in_use"]:
            in_use.append(row)
            continue
        path = Path(row["path"])
        # A file link is left alone: deleting it would not free the room it claims.
        if data_move.is_link(path):
            continue
        try:
            path.unlink()
        except FileNotFoundError:
            continue
        except PermissionError:
            # Taken by a program between the look and the delete.
            in_use.append(row)
            continue
        except OSError as exc:
            failed.append({**row, "error": str(exc)})
            continue
        deleted.append(row["path"])
        freed += row["bytes"]
        # An installer's own folder goes once it is empty; updates_v2 itself stays.
        parent = path.parent
        if row["kind"] == KIND_DOWNLOAD and parent.name.lower() != DOWNLOADS:
            try:
                parent.rmdir()
            except OSError:
                pass
    return {"freed_bytes": freed, "deleted": deleted, "in_use": in_use, "failed": failed}


def clean_with_restart(machine: data_move.Machine, folder: Path) -> dict:
    """Quit Ollama, clean (the current logs are free then), start it again.

    Refused while a translation runs or a model is loaded. ``restarted`` False: the files are gone but Ollama did not
    answer, and the caller offers Start Ollama.
    """
    data_move.busy_refusal(machine)
    try:
        data_move.quit_ollama(machine)
        result = clean(folder, machine.locked)
    except data_move.Failed as exc:
        # Ollama may be half closed: bring it back before reporting.
        raise data_move.Failed(exc.code, exc.detail, recovered=data_move.start_ollama(machine)) from exc
    return {**result, "restarted": data_move.start_ollama(machine)}
