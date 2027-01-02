"""What the project check keeps between runs, in the tool's data folder only.

Three files per project folder, under ``<hub root>/health/<folder id>/``:

``files.json``
    The per-file results of the last check (counts and findings of each
    English and language file), with the size and change time each file had.
    ``--incremental`` reuses a result whose files are unchanged (choice C13).
``last.json``
    The counts of the last good check (with its ``coverage``, read by the Status
    screen), its fingerprint and its audit file,
    for the change note (``since_last``) and to skip writing a repeat audit.
``saved.json``
    The count of the old tool's bad saved translations (``saved``).

The folder id is a hash of the folder path, so a project is found again
whether or not it is registered, and its name never becomes a path. Nothing
here ever writes into the project.

All of them are a cache: a damaged or foreign file is ignored (the check then
rereads everything), never an error, because the project files are the truth.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from hub.project_config._io import JsonFileError, read_object, write_json_atomic

FOLDER = "health"
FILES = "files.json"
LAST = "last.json"
SAVED = "saved.json"
# Bumped when the stored shape changes, so an older cache is dropped, not misread.
# 3: pair results carry the key lines (``lines``, ``extra_lines``); a version 2 result would
# reuse verdicts with no lines until its files changed.
# 4: pair results carry ``hist`` (the outdated record, error type A10); a version 3 result would
# drop every reused file's texts from that record.
# 5: a held text with a second try left counts for the next run; a version 4 check would still call it by hand.
CACHE_VERSION = 5
ID_HEX = 16


def folder_id(project: Path) -> str:
    """16 hex of SHA-256 over the case-folded absolute folder path (Windows paths ignore case)."""
    text = str(Path(project).resolve()).casefold()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:ID_HEX]


def project_folder(hub: Path, project: Path) -> Path:
    """``<hub root>/health/<folder id>``."""
    return Path(hub) / FOLDER / folder_id(project)


def file_signature(path: Path) -> list[int] | None:
    """``[size, change time in ns]`` of *path*, or None when it does not exist.

    Size and time together: an editor that keeps the time still changes the
    size on most edits, and a same-size edit still moves the time.
    """
    try:
        stat = Path(path).stat()
    except OSError:
        # Absent (or unreachable) is a state of its own: a later file there is a change.
        return None
    return [stat.st_size, stat.st_mtime_ns]


def _read(path: Path) -> dict | None:
    """The stored object, or None when absent, damaged or from another cache version."""
    try:
        data = read_object(path, label=path.name)
    except (JsonFileError, OSError):
        # A damaged cache only costs a full reread.
        return None
    # Another version may hold fields with another meaning; start over.
    if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
        return None
    return data


def load_files(hub: Path, project: Path, stamp: str) -> dict:
    """Stored per-file results whose *stamp* (validator, config) still matches; else empty."""
    data = _read(project_folder(hub, project) / FILES)
    # A new validator or changed settings can change every verdict: reuse nothing.
    if data is None or data.get("stamp") != stamp or not isinstance(data.get("entries"), dict):
        return {}
    return data["entries"]


def save_files(hub: Path, project: Path, stamp: str, entries: dict) -> None:
    """Replace the stored per-file results (atomic; OSError goes to the caller)."""
    write_json_atomic(project_folder(hub, project) / FILES,
                      {"version": CACHE_VERSION, "stamp": stamp, "entries": entries})


def load_saved(hub: Path, project: Path, stamp: list) -> dict | None:
    """The stored saved-translations count when everything it depends on (*stamp*) is unchanged."""
    data = _read(project_folder(hub, project) / SAVED)
    # Another stamp means the answer may differ: work it out again.
    return data.get("result") if data is not None and data.get("stamp") == stamp else None


def save_saved(hub: Path, project: Path, stamp: list, result: dict) -> None:
    """Keep the saved-translations count (atomic; OSError goes to the caller)."""
    write_json_atomic(project_folder(hub, project) / SAVED,
                      {"version": CACHE_VERSION, "stamp": stamp, "result": result})


def load_last(hub: Path, project: Path) -> dict | None:
    """The last good check's record, or None when there is none to compare with."""
    data = _read(project_folder(hub, project) / LAST)
    # A record without counts cannot give a change note.
    if data is None or not isinstance(data.get("counts"), dict) or not isinstance(data.get("at"), str):
        return None
    return data


def save_last(hub: Path, project: Path, *, at: str, counts: dict[str, int], fingerprint: str,
              audit_file: str | None, validator_version: str = "", coverage: dict | None = None) -> None:
    """Remember this check for the next change note (atomic; OSError goes to the caller).

    ``validator_version`` is the checker version that judged this check; the next check compares it with its own
    to tell "the checker was updated" (document.checker_block). The caller passes hub.validate.VALIDATOR_VERSION,
    so the constant lives in one place.
    """
    write_json_atomic(project_folder(hub, project) / LAST,
                      {"version": CACHE_VERSION, "at": at, "counts": counts, "fingerprint": fingerprint,
                       "audit_file": audit_file, "validator_version": validator_version,
                       # The one count (coverage.py), so the Status screen reads it without checking anything.
                       "coverage": coverage})
