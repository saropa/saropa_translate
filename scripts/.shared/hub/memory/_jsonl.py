"""Append-only JSON-lines files for the per-project stores (WS09 task 2, invariant 3).

Used by ``protected.jsonl``, ``known_bad.jsonl``, ``provenance/<locale>.jsonl``
and ``levels.jsonl`` under each project's ``.saropa-translate/`` folder.

Why this shape:

* **Append-only, one object per line, keys sorted.** Two branches that each
  add records merge with git's ``union`` driver line by line; no header,
  counter or trailing bracket can conflict. Readers never depend on line
  order across branches: records carry a time and a record id.
* **Loud failure.** A line that is not a JSON object stops the read with
  the file name and line number. A store that cannot be read is never
  treated as empty, because an empty store saved back over the real one
  is how protected values were lost (incident C10,
  ``plans/history/2026.11/2026.11.29/infra_cache_load_error_returns_empty_then_overwrites.md``).
* **A missing file is empty.** A new project has no stores yet; that is
  the only case that reads as empty.
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator, Mapping
from pathlib import Path


class StoreReadError(RuntimeError):
    """A store file has a line that is not a JSON object; nothing may be written to it."""


def read_records(path: Path) -> list[dict]:
    """Every record of *path* in file order; [] only when the file does not exist."""
    return list(iter_records(path))


def iter_records(path: Path) -> Iterator[dict]:
    """Yield the records of *path*; raises StoreReadError on any bad line."""
    path = Path(path)
    # Only a missing file reads as empty (a new project).
    if not path.exists():
        return
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise StoreReadError(f"{path}: unreadable: {exc}") from exc
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise StoreReadError(f"{path}: not UTF-8: {exc}") from exc
    # A file that does not end in a newline was cut off mid-append, or a
    # merge dropped the newline; the next append would join two records.
    if text and not text.endswith("\n"):
        raise StoreReadError(f"{path}: last line has no newline (cut off); fix the file by hand")
    for number, line in enumerate(text.split("\n")[:-1], start=1):
        # Blank lines are tolerated: a union merge can leave one.
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise StoreReadError(f"{path}:{number}: not JSON: {exc}") from exc
        # A bare string or list would pass json.loads but is not a record.
        if not isinstance(obj, dict):
            raise StoreReadError(f"{path}:{number}: not a JSON object")
        yield obj


def encode(record: Mapping) -> str:
    """One record as its canonical line (sorted keys, UTF-8 text, no trailing newline)."""
    return json.dumps(dict(record), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def append_record(path: Path, record: Mapping) -> None:
    """Append *record* as one line; the file is read first so a damaged store is never extended."""
    path = Path(path)
    # Validates the whole file: appending to a damaged store would hide the damage.
    read_records(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = encode(record) + "\n"
    # Binary append keeps LF on Windows (text mode would write CRLF and make
    # the store differ by platform).
    with path.open("ab") as handle:
        handle.write(line.encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
