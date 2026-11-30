"""``protected.jsonl``: human values the machine never overwrites (WS09 task 2, hub plan 3.11 and 11).

A string is protected when its value was written by the owner (tier
``manual``) or came from a review (tier ``reviewed``). The store keeps the
value itself, not only a hash, because plan 11 says manual and reviewed
values must never live only in a git-ignored cache.

Record actions:

``protect``
    the value at ``value`` is a human value of ``tier``.
``release``
    protection lifted (the owner allows machine writes again).
``accept_finding``
    owner override (plan 3.11, ``--accept-finding <id> --reason``): the hard
    finding ``finding_id`` is accepted for exactly this value (by hash), so
    the next audit does not re-flag it and ``commit_value`` lets it through.

The latest ``protect`` or ``release`` (by time, then file order) decides
whether a string is protected. An accepted finding holds only while the
value's hash matches: a changed value is checked again.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import _jsonl
from ._common import STATE_FOLDER, StringId, new_id, utc_now, value_hash

FILE_NAME = "protected.jsonl"
SCHEMA = "protected.v1"
PROTECT, RELEASE, ACCEPT = "protect", "release", "accept_finding"
ACTIONS = (PROTECT, RELEASE, ACCEPT)
# Tiers that make a value human (plan 11 tier order: reviewed > manual > machine).
HUMAN_TIERS = ("reviewed", "manual")


@dataclass(frozen=True)
class Protection:
    """The current protection of one string."""

    tier: str            # "reviewed" or "manual"
    value: str | None    # the protected value as written
    actor: str
    time: str


class ProtectedStore:
    """The ``protected.jsonl`` file of one project."""

    def __init__(self, path: Path) -> None:
        """Bind to *path*; nothing is read until a query (so a bad file fails at use)."""
        self.path = Path(path)
        # Read once, reread when the file changes (see _jsonl.CachedRecords).
        self._cache = _jsonl.CachedRecords(self.path, self._check)

    @classmethod
    def for_project(cls, project_root: Path) -> ProtectedStore:
        """The store at ``<project>/.saropa-translate/protected.jsonl``."""
        return cls(Path(project_root) / STATE_FOLDER / FILE_NAME)

    def records(self) -> list[dict]:
        """Every record in history order; raises StoreReadError on a damaged file."""
        return self._cache.all()

    @staticmethod
    def _check(path: Path, number: int, rec: dict) -> None:
        """Refuse a record no query could interpret."""
        # An unknown action would be silently ignored by every query.
        if rec.get("action") not in ACTIONS:
            raise _jsonl.StoreReadError(f"{path}: record {number} has unknown action {rec.get('action')!r}")

    def _for(self, sid: StringId) -> list[dict]:
        """History of one string."""
        return self._cache.of(sid)

    def protection(self, sid: StringId) -> Protection | None:
        """The current protection of *sid*, or None when not protected."""
        current: Protection | None = None
        for rec in self._for(sid):
            # Accept records do not change whether the string is protected.
            if rec["action"] == PROTECT:
                current = Protection(rec.get("tier", "manual"), rec.get("value"), rec.get("actor", ""), rec.get("time", ""))
            elif rec["action"] == RELEASE:
                current = None
        return current

    def accepted_findings(self, sid: StringId, value: str | None) -> frozenset[str]:
        """Finding ids the owner accepted for exactly *value* of *sid*."""
        want = value_hash(value)
        ids: set[str] = set()
        for rec in self._for(sid):
            # A release drops every override given before it.
            if rec["action"] == RELEASE:
                ids.clear()
            elif rec["action"] == ACCEPT and rec.get("value_hash") == want:
                ids.add(str(rec.get("finding_id")))
        return frozenset(ids)

    def protect(self, sid: StringId, value: str | None, tier: str, actor: str) -> dict:
        """Record *value* as a human value of *tier*."""
        # A machine tier here would make the machine's own output untouchable.
        if tier not in HUMAN_TIERS:
            raise ValueError(f"only {HUMAN_TIERS} values are protected, not {tier!r}")
        return self._append(sid, PROTECT, actor, tier=tier, value=value, value_hash=value_hash(value))

    def release(self, sid: StringId, actor: str, reason: str) -> dict:
        """Lift protection of *sid* (reason required, so history says why)."""
        # An unexplained release would let the machine overwrite a human value.
        if not reason or not reason.strip():
            raise ValueError("a release needs a reason")
        return self._append(sid, RELEASE, actor, reason=reason)

    def accept_finding(self, sid: StringId, value: str, finding_id: str, reason: str, actor: str) -> dict:
        """Record the owner override for *finding_id* on *value* (plan 3.11)."""
        # Plan 3.11: the override needs a reason, always.
        if not reason or not reason.strip():
            raise ValueError("--accept-finding needs --reason")
        return self._append(sid, ACCEPT, actor, finding_id=finding_id, reason=reason,
                            value_hash=value_hash(value))

    def _append(self, sid: StringId, action: str, actor: str, **extra) -> dict:
        """Append one record and return it."""
        rec = {"schema": SCHEMA, "id": new_id(), "time": utc_now(), "action": action, "actor": actor,
               **sid.fields(), **extra}
        _jsonl.append_record(self.path, rec)
        # The next query must include this record.
        self._cache.forget()
        return rec
