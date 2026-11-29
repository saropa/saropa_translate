"""Parked strings: what the ladder could not translate safely (hub plan 3.9 step 5).

A parked string is not written. The app keeps showing its English fallback
through its normal runtime path, and the string waits in the review queue.
Each park appends one record to ``<project>/.saropa-translate/parked.jsonl``
through the stores' append-only JSON-lines helper (WS09 ``memory._jsonl``:
sorted keys, union-merge friendly, a bad line stops the read loudly).

A later run that translates the string appends nothing here; ``open_parks``
reports only the newest record per string whose English is unchanged, so a
changed source drops its old park from the queue without deleting history.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from hub.memory import _jsonl
from hub.memory._common import STATE_FOLDER, StringId, new_id, utc_now, value_hash
from hub.validate import Finding

FILE = "parked.jsonl"
SCHEMA = "parked.v1"


@dataclass(frozen=True)
class ParkingLot:
    """The parked-strings store of one project."""

    path: Path

    @classmethod
    def for_project(cls, project_root: Path) -> ParkingLot:
        """``<project>/.saropa-translate/parked.jsonl``."""
        return cls(Path(project_root) / STATE_FOLDER / FILE)

    def park(self, sid: StringId, english: str, reason: str, findings: Sequence[Finding], *, attempts: int,
             model: str | None, prompt_version: str, run_id: str) -> dict:
        """Append one park record and return it."""
        record = {
            "schema": SCHEMA, "id": new_id(), "time": utc_now(), **sid.fields(),
            "source_hash": value_hash(english), "reason": reason,
            "findings": [f.as_dict() for f in findings], "attempts": attempts,
            "model": model, "prompt_version": prompt_version, "run_id": run_id,
        }
        _jsonl.append_record(self.path, record)
        return record

    def records(self) -> list[dict]:
        """Every park record in file order (StoreReadError on a damaged line)."""
        return _jsonl.read_records(self.path)

    def open_parks(self, current_hashes: dict[tuple[str, str, str], str] | None = None) -> list[dict]:
        """Newest park per string; with *current_hashes*, only those whose English is unchanged."""
        newest: dict[tuple[str, str, str], dict] = {}
        for rec in self.records():
            newest[(rec["resource"], rec["key"], rec["locale"])] = rec
        out = []
        for ident, rec in sorted(newest.items()):
            # A changed English means the park is about an old source.
            if current_hashes is not None and current_hashes.get(ident) != rec.get("source_hash"):
                continue
            out.append(rec)
        return out
