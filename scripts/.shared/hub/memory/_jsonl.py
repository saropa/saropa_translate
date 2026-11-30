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
* **Loaded once per store object, checked on every query** (``CachedRecords``).
  The catalog gate asks about every string, so parsing the file per question
  was quadratic. Each question still stats the file, and any change of it
  (this process or another) makes the next question read it again.
"""
from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

from ._common import StringId, ordered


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


def _signature(path: Path) -> tuple | None:
    """What identifies the current content of *path* without reading it; None when it does not exist.

    Size catches appends; the file id catches an atomic replace (git, an
    editor) that keeps size and time; mtime catches an edit in place.
    """
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        # Unknown state must not fall back to the cached (possibly unprotected) answer.
        raise StoreReadError(f"{path}: unreadable: {exc}") from exc
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


class CachedRecords:
    """The validated, history-ordered records of one store file, indexed by string.

    One per store object, never shared by the process: a new store object (as
    ``commit_value`` makes for every write) always reads the disk.
    """

    def __init__(self, path: Path, check: Callable[[Path, int, dict], None]) -> None:
        """Bind to *path*; *check* raises StoreReadError for a record the store cannot use."""
        self.path = path
        self._check = check
        # (signature, records, records by string); None until the first load.
        self._loaded: tuple | None = None

    def _current(self) -> tuple:
        """The cache entry for the file as it is now, loading it when it changed."""
        # Taken before the read: a write that lands during the read leaves an
        # old signature behind, so the next query reads again.
        signature = _signature(self.path)
        if self._loaded is None or self._loaded[0] != signature:
            # Dropped first: a failed load must fail again, not serve the old data.
            self._loaded = None
            recs = read_records(self.path)
            for number, rec in enumerate(recs, start=1):
                self._check(self.path, number, rec)
            recs = ordered(recs)
            by_string: dict[StringId, list[dict]] = {}
            # Indexed once so a query does not walk every record of the project.
            for rec in recs:
                by_string.setdefault(StringId.of(rec), []).append(rec)
            self._loaded = (signature, recs, by_string)
        return self._loaded

    def all(self) -> list[dict]:
        """Every record, as copies so a caller cannot change later answers."""
        return [dict(r) for r in self._current()[1]]

    def of(self, sid: StringId) -> list[dict]:
        """History of one string, oldest first, as copies."""
        return [dict(r) for r in self._current()[2].get(sid, ())]

    def forget(self) -> None:
        """Drop the cache after an own write, without relying on the file times."""
        self._loaded = None


def encode(record: Mapping) -> str:
    """One record as its canonical line (sorted keys, UTF-8 text, no trailing newline)."""
    return json.dumps(dict(record), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def append_records(path: Path, records: list[Mapping]) -> None:
    """Append every record in one write; the file is read first so a damaged store is never extended."""
    path = Path(path)
    # Validates the whole file: appending to a damaged store would hide the damage.
    read_records(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Binary append keeps LF on Windows (text mode would write CRLF and make
    # the store differ by platform).
    with path.open("ab") as handle:
        handle.write("".join(encode(r) + "\n" for r in records).encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())


def append_record(path: Path, record: Mapping) -> None:
    """Append *record* as one line (see :func:`append_records`)."""
    append_records(path, [record])
