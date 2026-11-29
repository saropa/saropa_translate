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

from . import _jsonl
from ._common import STATE_FOLDER, StringId, new_id, ordered, utc_now, value_hash

FILE_NAME = "known_bad.jsonl"
SCHEMA = "known_bad.v1"
REJECT, WITHDRAW = "reject", "withdraw"
ACTIONS = (REJECT, WITHDRAW)


class KnownBadStore:
    """The ``known_bad.jsonl`` file of one project."""

    def __init__(self, path: Path) -> None:
        """Bind to *path*; nothing is read until a query."""
        self.path = Path(path)

    @classmethod
    def for_project(cls, project_root: Path) -> KnownBadStore:
        """The store at ``<project>/.saropa-translate/known_bad.jsonl``."""
        return cls(Path(project_root) / STATE_FOLDER / FILE_NAME)

    def records(self) -> list[dict]:
        """Every record in history order; raises StoreReadError on a damaged file."""
        recs = _jsonl.read_records(self.path)
        for number, rec in enumerate(recs, start=1):
            # A record without its value cannot block anything; that is damage.
            if rec.get("action") not in ACTIONS or not isinstance(rec.get("value"), str):
                raise _jsonl.StoreReadError(f"{self.path}: record {number} is not a known-bad record")
        return ordered(recs)

    def values_for(self, sid: StringId) -> frozenset[str]:
        """Values currently known bad for *sid* (for ``ValidateContext.known_bad_values``)."""
        live: dict[str, str] = {}
        for rec in self.records():
            # Other strings' rejections do not apply here.
            if StringId.of(rec) != sid:
                continue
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
        return rec
