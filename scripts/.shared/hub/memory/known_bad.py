"""``known_bad.jsonl``: outputs a reviewer or the validators rejected (WS09 task 2, plan 4.3 step 4).

Each record says "this value is wrong for this string". ``commit_value``
passes the values for a string to the validators as
``ValidateContext.known_bad_values``, so the same bad output is refused as
the hard finding ``known_bad`` when an engine produces it again.

Append-only and union-merge friendly (see ``_jsonl``). A rejection is never
deleted; if the owner later decides a value is fine, a ``withdraw`` record
for the same value hash ends it.
"""
from __future__ import annotations

from pathlib import Path

from hub.project_folder import project_folder
from . import _jsonl
from ._common import StringId, new_id, utc_now, value_hash

FILE_NAME = "known_bad.jsonl"
SCHEMA = "known_bad.v1"
REJECT, WITHDRAW = "reject", "withdraw"
ACTIONS = (REJECT, WITHDRAW)


class KnownBadStore:
    """The ``known_bad.jsonl`` file of one project."""

    def __init__(self, path: Path) -> None:
        """Bind to *path*; nothing is read until a query."""
        self.path = Path(path)
        # Read once, reread when the file changes (see _jsonl.CachedRecords).
        self._cache = _jsonl.CachedRecords(self.path, self._check)

    @classmethod
    def for_project(cls, project_root: Path) -> KnownBadStore:
        """The store at ``<project>/.saropa/translate/known_bad.jsonl``."""
        return cls(project_folder(project_root) / FILE_NAME)

    def records(self) -> list[dict]:
        """Every record in history order; raises StoreReadError on a damaged file."""
        return self._cache.all()

    @staticmethod
    def _check(path: Path, number: int, rec: dict) -> None:
        """Refuse a record no query could interpret."""
        # A record without its value cannot block anything; that is damage.
        if rec.get("action") not in ACTIONS or not isinstance(rec.get("value"), str):
            raise _jsonl.StoreReadError(f"{path}: record {number} is not a known-bad record")

    def values_for(self, sid: StringId) -> frozenset[str]:
        """Values currently known bad for *sid* (for ``ValidateContext.known_bad_values``)."""
        live: dict[str, str] = {}
        # Only this string's records: other strings' rejections do not apply here.
        for rec in self._cache.of(sid):
            if rec["action"] == REJECT:
                live[rec["value"]] = rec["value"]
            else:
                live.pop(rec["value"], None)
        return frozenset(live)

    def reject(self, sid: StringId, value: str, reason: str, actor: str, finding_id: str | None = None) -> dict:
        """Record *value* as bad for *sid*; the text is kept so the validator can match it."""
        # A rejection without a reason cannot be reviewed or withdrawn sensibly.
        if not reason or not reason.strip():
            raise ValueError("a known-bad record needs a reason")
        return self._append(sid, REJECT, value, actor, reason=reason, finding_id=finding_id)

    def latest_actions(self) -> dict[tuple[StringId, str], str]:
        """``(string, value) -> reject or withdraw``: the newest action recorded for each value of each string.

        Lets an importer tell a value already rejected (nothing to add) from one the owner withdrew (not
        rejected again behind the owner's back) without asking per record.
        """
        latest: dict[tuple[StringId, str], str] = {}
        for rec in self._cache.all():
            latest[(StringId.of(rec), rec["value"])] = rec["action"]
        return latest

    def reject_many(self, entries: list[tuple[StringId, str, str, str, dict]]) -> int:
        """Record every ``(string, value, reason, actor, extra)`` of *entries* as bad in ONE append; returns how many.

        Why one append: a legacy import brings in tens of thousands of rejections, and ``reject`` appends (and
        syncs) per record. Every record still passes the same rule as ``reject`` (a reason is required); *extra*
        holds additional record fields (where the rejection came from) and may carry ``time`` to keep the
        original date. Nothing is written when *entries* is empty or when any reason is blank.
        """
        records = []
        for sid, value, reason, actor, extra in entries:
            if not reason or not reason.strip():
                raise ValueError("a known-bad record needs a reason")
            rec = {"schema": SCHEMA, "id": new_id(), "time": utc_now(), "action": REJECT, "actor": actor,
                   "value": value, "value_hash": value_hash(value), **sid.fields(), "reason": reason}
            # The caller's fields come last so a kept original time replaces the import time.
            rec.update(extra)
            records.append(rec)
        if records:
            _jsonl.append_records(self.path, records)
            # The next query must include these records.
            self._cache.forget()
        return len(records)

    def withdraw(self, sid: StringId, value: str, reason: str, actor: str) -> dict:
        """End a rejection of *value* for *sid*."""
        # Same rule as reject: history must say why.
        if not reason or not reason.strip():
            raise ValueError("a withdraw needs a reason")
        return self._append(sid, WITHDRAW, value, actor, reason=reason)

    def _append(self, sid: StringId, action: str, value: str, actor: str, **extra) -> dict:
        """Append one record and return it."""
        rec = {"schema": SCHEMA, "id": new_id(), "time": utc_now(), "action": action, "actor": actor,
               "value": value, "value_hash": value_hash(value), **sid.fields(), **extra}
        _jsonl.append_record(self.path, rec)
        # The next query must include this record.
        self._cache.forget()
        return rec
