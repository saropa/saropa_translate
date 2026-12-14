"""The job journal: an append-only JSON-lines file that the queue is rebuilt from (WS11 task 2, plan 6.6).

Every change to a job (added, state, priority, order) and every finished
string is one line, written and flushed to disk (``fsync``) before the
daemon moves on. After a crash the daemon reads the journal and resumes:
finished strings are skipped, validated values that were not yet written to
the catalog are written without being translated again, so a kill loses at
most the string that was in flight.

Damage rules (invariant 3: never start empty and save over state):

* A missing file is an empty journal (first start).
* A last line without its newline is the record that was being written when
  the process died. It is dropped (that is the in-flight string), the file
  is cut back to the last whole line before the next append, and the drop
  is recorded as a ``torn_tail`` event so it is visible in the log.
* Any other bad line stops the load with ``JournalError``; the daemon then
  stops the jobs and reports (plan 6.7), and nothing is appended.

Rotation (WS11 item 8): ``rewrite`` replaces the whole file with the records
the queue keeps (``JobQueue.rotate`` drops jobs that ended longer ago than
the log retention). The new file is written beside the old one, flushed, and
moved over it in one step, so a crash leaves either the old or the new
journal, never a part of one.

Record shape: ``{"seq": n, "time": "<stamp>", "event": "<name>", ...fields}``,
keys sorted, UTF-8, LF line ends on every platform.
"""
from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

from . import clock as _clock

# Events, one place for the writer (queue.py, worker.py) and the reader.
JOB_ADDED = "job_added"          # {job}
JOB_STATE = "job_state"          # {job_id, state, reason, cause?, retry_at?, retries?, log?}
JOB_PRIORITY = "job_priority"    # {job_id, priority}
JOB_ORDER = "job_order"          # {order: [job_id, ...]}
JOB_TOTAL = "job_total"          # {job_id, total}
# Languages a job left out because their file cannot be read (owner rule: a language without issues is never blocked).
# Also the files the count fixed first (duplicate texts; owner decision: fixed, not skipped), for the row's Undo.
# And the registration passes the count made in the project's own language lists (registered?, for the row's Undo).
JOB_SKIPPED = "job_skipped"      # {job_id, skipped: [{locale, resource, file, code, detail, key?}], fixed?: [...], registered?: [...]}
STRING_DONE = "string_done"      # {job_id, locale, key, source_hash, context_hash, outcome, value?, reason?}
ATTEMPT_FAILED = "attempt_failed"  # {job_id, locale, key, source_hash, finding}
BATCH_COMMITTED = "batch_committed"  # {job_id, locale, keys, refused}
GPU_TIME = "gpu_time"            # {job_id, seconds}
TORN_TAIL = "torn_tail"          # {bytes}: a cut-off last line was dropped on load
EVENTS = (JOB_ADDED, JOB_STATE, JOB_PRIORITY, JOB_ORDER, JOB_TOTAL, JOB_SKIPPED, STRING_DONE, ATTEMPT_FAILED,
          BATCH_COMMITTED, GPU_TIME, TORN_TAIL)


class JournalError(RuntimeError):
    """The journal has a damaged line that is not a cut-off tail; nothing may be appended."""


class Journal:
    """One journal file. ``load`` once, then ``append`` each event."""

    def __init__(self, path: Path, clock: _clock.Clock):
        """Bind to *path* (created on the first append) and the clock that stamps records."""
        self.path = Path(path)
        self.clock = clock
        self._seq = 0
        self._loaded = False
        # Byte length of the whole lines; a torn tail beyond it is cut before appending.
        self._good_bytes = 0
        self._torn = 0

    def load(self) -> list[dict]:
        """Every whole record in file order; a cut-off last line is dropped (see module doc)."""
        records: list[dict] = []
        self._loaded = True
        # First start: nothing to resume.
        if not self.path.exists():
            return records
        try:
            data = self.path.read_bytes()
        except OSError as exc:
            raise JournalError(f"journal unreadable: {exc}") from exc
        end = data.rfind(b"\n") + 1
        # Bytes after the last newline were being written when the process died.
        self._torn = len(data) - end
        self._good_bytes = end
        for number, raw in enumerate(data[:end].split(b"\n")[:-1], start=1):
            # A blank line carries no event (an editor may add one); skip it.
            if not raw.strip():
                continue
            try:
                obj = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise JournalError(f"journal line {number}: not a JSON record: {exc}") from exc
            # A record must be an object with a known event, or the replay would guess.
            if not isinstance(obj, dict) or obj.get("event") not in EVENTS:
                raise JournalError(f"journal line {number}: not a journal record")
            records.append(obj)
            self._seq = max(self._seq, int(obj.get("seq") or 0))
        return records

    @property
    def torn_bytes(self) -> int:
        """Length of the cut-off tail found by ``load`` (0 when the file ended cleanly)."""
        return self._torn

    def append(self, event: str, **fields: object) -> dict:
        """Write one event and flush it to disk; returns the record."""
        # Appending before load would skip the damage check and reuse sequence numbers.
        if not self._loaded:
            raise JournalError("load the journal before appending")
        if event not in EVENTS:
            raise ValueError(f"unknown journal event {event!r}")
        if self._torn:
            self._cut_tail()
        self._seq += 1
        record = {"seq": self._seq, "time": _clock.stamp(self.clock.now()), "event": event}
        record.update(fields)
        line = _line(record)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Binary append keeps LF on Windows; fsync so a crash right after
        # this call still finds the record (plan 6.6: nothing lives only in memory).
        with self.path.open("ab") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
        self._good_bytes += len(line)
        return record

    def rewrite(self, records: list[dict]) -> None:
        """Replace the file with *records* (rotation), atomically."""
        # Without a load the damage check never ran: a damaged journal must not be saved over.
        if not self._loaded:
            raise JournalError("load the journal before rewriting")
        data = b"".join(_line(record) for record in records)
        # A leftover temp file of a crashed rotation is simply overwritten.
        tmp = self.path.with_name(self.path.name + ".tmp")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tmp.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self.path)
        self._good_bytes = len(data)
        # A cut-off tail is not among the records, so the new file has none.
        self._torn = 0
        # Never below a number already handed out; the records may add a higher one.
        self._seq = max([self._seq, *(int(r.get("seq") or 0) for r in records)])

    def _cut_tail(self) -> None:
        """Remove the cut-off last line, then record that it was dropped."""
        dropped = self._torn
        with self.path.open("r+b") as handle:
            handle.truncate(self._good_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        self._torn = 0
        # Recorded so the log shows that one in-flight record was lost.
        self.append(TORN_TAIL, bytes=dropped)


def _line(record: Mapping) -> bytes:
    """One record as its journal line (one encoding for append and rewrite)."""
    return (json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def string_id(record: Mapping) -> tuple[str, str]:
    """The (locale, key) pair a string event is about."""
    return (record["locale"], record["key"])
