"""JSON file helpers shared by the project config, settings, registry and audit code (WS07).

Lives in project_config because that package imports nothing else of WS07,
so settings and audit can import it without a circular import.

Why one helper: every hub file WS07 writes must be atomic (hub plan 11.1,
invariant 4) and every file it reads must fail loudly when damaged
(invariant 3: never start empty and save over unreadable state). Keeping
both rules in one place means no caller can skip one of them.

YAML note (WS07 task 1): PyYAML is a new dependency and needs the owner's
permission, so files named ``*.yaml`` are read as JSON for now. JSON is a
subset of YAML 1.2, so a file written today stays valid once a YAML reader
is approved.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose


class JsonFileError(ValueError):
    """A file exists but cannot be used: unreadable, not JSON, or not an object."""

    def __init__(self, message: str, *, detail: str = "", line: int | None = None, column: int | None = None) -> None:
        """*detail* is the problem without the file's label; *line* and *column* (from 1) only when the reader gave them.

        Why: a screen marks the failing line of a settings file, and reading the numbers back out of
        the message would tie that mark to the message's wording.
        """
        super().__init__(message)
        self.detail = detail
        self.line = line
        self.column = column


def read_object(path: Path, *, label: str) -> dict | None:
    """The JSON object in *path*, or None when the file does not exist.

    *label* names the file in error messages without its absolute path
    (contract C5: no absolute paths in anything that can reach a report).
    """
    # Absent is a normal first-run state; the caller decides the default.
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:  # locked, no permission, wrong encoding
        # The system's own words without its path (contract C5); a decoding error names no path at all.
        detail = f"cannot read: {getattr(exc, 'strerror', None) or getattr(exc, 'reason', None) or type(exc).__name__}"
        raise JsonFileError(f"{label}: cannot read: {exc}", detail=detail) from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        # YAML syntax lands here until the owner approves a YAML reader.
        hint = " (YAML syntax needs a YAML reader the owner has not approved yet; write JSON)" \
            if path.suffix in (".yaml", ".yml") else ""
        # Someone writing YAML in a .yaml file gets a bare parser message, so the format is named too.
        detail = f"{exc.msg} (the file is read as JSON)" if hint else exc.msg
        raise JsonFileError(f"{label}: not valid JSON at line {exc.lineno} column {exc.colno}{hint}",
                            detail=detail, line=exc.lineno, column=exc.colno) from exc
    # A list or scalar at the top is damage, not an empty file.
    if not isinstance(data, dict):
        # Valid JSON of the wrong shape is no one line's fault, so none is named.
        raise JsonFileError(f"{label}: expected a JSON object at the top level",
                            detail="expected a JSON object at the top level")
    return data


# Waits between replace attempts: the background helper reads settings every few seconds, and each read is brief.
_REPLACE_WAITS = (0.02, 0.05, 0.1, 0.2, 0.4)


def _replace(source: str, target: Path) -> None:
    """``os.replace``, tried again while a reader holds *target* open (Windows refuses meanwhile)."""
    for wait in _REPLACE_WAITS:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(wait)
    # The last try lets a lasting refusal (read-only file, no right) reach the caller.
    os.replace(source, target)


def write_json_atomic(path: Path, data: object) -> None:
    """Write *data* as JSON to *path* through a temp file and ``os.replace``.

    A crash leaves either the old file or the new one, never half of one.
    ``os.replace`` over a file another process is reading fails on Windows
    for as long as the read lasts, so it is tried a few times; a lasting
    refusal is raised to the caller, never swallowed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False, sort_keys=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        _replace(tmp, path)
    except BaseException:
        # Remove the temp file on any failure so no stray files accumulate.
        Path(tmp).unlink(missing_ok=True)
        raise
    # Fix: the brand list trusts a file stamp for a short window to avoid a stat storm. A write made by this very
    # process (settings store, brand editor, project override) must be seen by its next ask, not after the window.
    # Every hub file is written here, so clearing at this one point covers every writer of the brand files without
    # listing them. Looked up in sys.modules so a process that never loaded the brand list does not import it.
    brand_list = sys.modules.get("hub.spans.brand_list")
    if brand_list is not None:
        brand_list.forget_stamps()


def append_jsonl(path: Path, record: dict) -> None:
    """Append one JSON line to *path* and flush it to disk (history files)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, sort_keys=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_jsonl(path: Path, *, label: str) -> list[dict]:
    """Every record of a JSON-lines file (empty when absent); a damaged line raises."""
    # No history yet is the normal first-run state.
    if not path.is_file():
        return []
    out: list[dict] = []
    for number, line in enumerate(safe_read.read_text(path, "_io.read_jsonl", encoding="utf-8").splitlines(), start=1):
        # Blank lines carry nothing; skipping them keeps a hand-edited file usable.
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise JsonFileError(f"{label}: line {number} is not valid JSON") from exc
        # Every history record is an object; anything else is damage.
        if not isinstance(record, dict):
            raise JsonFileError(f"{label}: line {number} is not a JSON object")
        out.append(record)
    return out
