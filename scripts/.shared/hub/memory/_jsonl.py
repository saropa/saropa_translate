"""Append-only JSON-lines files for the per-project stores (WS09 task 2, invariant 3).

Used by ``protected.jsonl``, ``known_bad.jsonl``, ``provenance/<locale>.jsonl``
and ``levels.jsonl`` under each project's ``.saropa/translate/`` folder.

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
* **Only new lines are parsed again.** A translation run appends after every
  string, so parsing the whole file after each append left the model waiting
  longer with every string. The file's bytes are still read and compared: when
  they start with exactly the bytes parsed before, only the rest is parsed;
  any other change parses the whole file.
"""
from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

from hub.project_folder import keep_committed_for

from ._common import StringId, ordered


class StoreReadError(RuntimeError):
    """A store file has a line that is not a JSON object; nothing may be written to it."""


# The bytes of each store that this process has already validated for an append. Only ever used
# after a byte-for-byte comparison with the file, so a stale entry costs a full check, never a skipped one.
_VALIDATED: dict[Path, bytes] = {}


def read_records(path: Path) -> list[dict]:
    """Every record of *path* in file order; [] only when the file does not exist."""
    return list(iter_records(path))


def iter_records(path: Path) -> Iterator[dict]:
    """Yield the records of *path*; raises StoreReadError on any bad line."""
    path = Path(path)
    yield from _parse(path, _read_bytes(path))


def _read_bytes(path: Path) -> bytes:
    """The bytes of *path*; empty when the file does not exist, StoreReadError when unreadable."""
    # Only a missing file reads as empty (a new project).
    if not path.exists():
        return b""
    try:
        return path.read_bytes()
    except OSError as exc:
        raise StoreReadError(f"{path}: unreadable: {exc}") from exc


def _parse(path: Path, data: bytes, start: int = 0) -> Iterator[dict]:
    """Yield the records of *data* from byte *start*, which is 0 or just past a newline already checked."""
    try:
        text = data[start:].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise StoreReadError(f"{path}: not UTF-8: {exc}") from exc
    # A file that does not end in a newline was cut off mid-append, or a
    # merge dropped the newline; the next append would join two records.
    if text and not text.endswith("\n"):
        raise StoreReadError(f"{path}: last line has no newline (cut off); fix the file by hand")
    # Messages name the line in the whole file, also when only its end is parsed.
    first = data.count(b"\n", 0, start) + 1
    for number, line in enumerate(text.split("\n")[:-1], start=first):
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
        # (signature, records, records by string, file bytes); None until the first load.
        self._loaded: tuple | None = None
        # Set by an own write: the next query reads the file whatever its times say.
        self._stale = False

    def _current(self) -> tuple:
        """The cache entry for the file as it is now, loading it when it changed."""
        # Taken before the read: a write that lands during the read leaves an
        # old signature behind, so the next query reads again.
        signature = _signature(self.path)
        if self._stale or self._loaded is None or self._loaded[0] != signature:
            # Dropped first: a failed load must fail again, not serve the old data.
            previous, self._loaded = self._loaded, None
            data = _read_bytes(self.path)
            # Only an unchanged start may be reused: an edit, merge or replace parses everything.
            if previous is None or not data.startswith(previous[3]):
                previous = (None, [], {}, b"")
            recs, by_string = self._extend(previous, data)
            self._loaded = (signature, recs, by_string, data)
            self._stale = False
        return self._loaded

    def _extend(self, previous: tuple, data: bytes) -> tuple[list[dict], dict]:
        """(records, records by string) of *data*, given the entry *previous* for its first bytes."""
        _old_signature, recs, by_string, seen = previous
        added = list(_parse(self.path, data, len(seen)))
        # Every new record is checked before any is added, so a refused one leaves nothing half done.
        for number, rec in enumerate(added, start=len(recs) + 1):
            self._check(self.path, number, rec)
        if not added:
            return recs, by_string
        new = ordered(added)
        # A record older than one already held (a union merge, a clock set back) needs a full re-sort.
        if recs and str(new[0].get("time", "")) < str(recs[-1].get("time", "")):
            # Stable sort over (old in order, new in file order): same result as ordering the whole file.
            new, recs, by_string = ordered(recs + added), [], {}
        recs.extend(new)
        # Indexed once so a query does not walk every record of the project.
        for rec in new:
            by_string.setdefault(StringId.of(rec), []).append(rec)
        return recs, by_string

    def all(self) -> list[dict]:
        """Every record, as copies so a caller cannot change later answers."""
        return [dict(r) for r in self._current()[1]]

    def of(self, sid: StringId) -> list[dict]:
        """History of one string, oldest first, as copies."""
        return [dict(r) for r in self._current()[2].get(sid, ())]

    def forget(self) -> None:
        """Read the file again after an own write, without relying on the file times."""
        self._stale = True


def encode(record: Mapping) -> str:
    """One record as its canonical line (sorted keys, UTF-8 text, no trailing newline)."""
    return json.dumps(dict(record), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def append_records(path: Path, records: list[Mapping]) -> None:
    """Append every record in one write; the file is read first so a damaged store is never extended."""
    path = Path(path)
    # Validates the whole file: appending to a damaged store would hide the damage.
    _validate(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Asked before the write: only a new file needs the ignore rules checked, not every string of a run.
    created = not path.exists()
    # Binary append keeps LF on Windows (text mode would write CRLF and make
    # the store differ by platform).
    with path.open("ab") as handle:
        handle.write("".join(encode(r) + "\n" for r in records).encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
    # Fix: history written into a project that ignores .saropa/ was silently left out of git, because only
    # saving the settings adjusted the ignore rule.
    if created:
        keep_committed_for(path)


def _validate(path: Path) -> None:
    """StoreReadError unless every line of *path* is a record; lines checked before are only compared."""
    data = _read_bytes(path)
    seen = _VALIDATED.get(path, b"")
    # The same bytes at the start as last time are still valid. Anything else is checked from the top.
    start = len(seen) if data.startswith(seen) else 0
    for _record in _parse(path, data, start):
        pass
    # Reached only when everything parsed, so a damaged file is checked again next time.
    _VALIDATED[path] = data


def append_record(path: Path, record: Mapping) -> None:
    """Append *record* as one line (see :func:`append_records`)."""
    append_records(path, [record])
