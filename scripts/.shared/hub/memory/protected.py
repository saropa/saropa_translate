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
    ``locks`` is true when this acceptance is what protected a value the
    machine had written. ``action_id`` is set when an owner action
    (``levels approve`` of a text a newer check fails) wrote it, so
    ``levels undo`` can take back exactly that action's acceptances.
``unaccept_finding``
    the undo of one ``accept_finding`` (``--unaccept-finding <id>``): the
    finding is flagged again for that value. With ``unprotect`` true, the
    protection the acceptance had added is lifted too.

The latest ``protect`` or ``release`` (by time, then file order) decides
whether a string is protected. An accepted finding holds only while the
value's hash matches: a changed value is checked again.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from hub.project_folder import project_folder
from . import _jsonl
from ._common import StringId, new_id, utc_now, value_hash

FILE_NAME = "protected.jsonl"
SCHEMA = "protected.v1"
PROTECT, RELEASE, ACCEPT = "protect", "release", "accept_finding"
UNACCEPT = "unaccept_finding"
ACTIONS = (PROTECT, RELEASE, ACCEPT, UNACCEPT)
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
        """The store at ``<project>/.saropa/translate/protected.jsonl``."""
        return cls(project_folder(project_root) / FILE_NAME)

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
            elif rec["action"] == RELEASE or (rec["action"] == UNACCEPT and rec.get("unprotect")):
                current = None
        return current

    def accepted_findings(self, sid: StringId, value: str | None) -> frozenset[str]:
        """Finding ids the owner accepted for exactly *value* of *sid*."""
        return self._accepted_by_hash(sid, value_hash(value))

    def _accepted_by_hash(self, sid: StringId, want: str | None) -> frozenset[str]:
        """Finding ids accepted for the value whose hash is *want* (an undo by action knows only the hash)."""
        ids: set[str] = set()
        for rec in self._for(sid):
            # A release drops every override given before it.
            if rec["action"] == RELEASE:
                ids.clear()
            elif rec["action"] == ACCEPT and rec.get("value_hash") == want:
                ids.add(str(rec.get("finding_id")))
            # An undo removes only its own finding; a later accept adds it again.
            elif rec["action"] == UNACCEPT and rec.get("value_hash") == want:
                ids.discard(str(rec.get("finding_id")))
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

    def accept_finding(self, sid: StringId, value: str, finding_id: str, reason: str, actor: str,
                       *, locks: bool = False) -> dict:
        """Record the owner override for *finding_id* on *value* (plan 3.11)."""
        # Plan 3.11: the override needs a reason, always.
        if not reason or not reason.strip():
            raise ValueError("--accept-finding needs --reason")
        return self._append(sid, ACCEPT, actor, finding_id=finding_id, reason=reason,
                            value_hash=value_hash(value), locks=locks)

    def unaccept_finding(self, sid: StringId, value: str, finding_id: str, actor: str, reason: str = "") -> dict:
        """Undo one accepted finding on *value*; the history keeps both records."""
        # Protection stays while another finding is still accepted for this value.
        left = self.accepted_findings(sid, value) - {finding_id}
        unprotect = not left and self._locked_by_acceptance(sid, value_hash(value))
        return self._append(sid, UNACCEPT, actor, finding_id=finding_id, reason=reason,
                            value_hash=value_hash(value), unprotect=unprotect)

    def accept_many(self, items: list[tuple[StringId, str]], finding_id: str, reason: str,
                    actor: str) -> list[tuple[StringId, str]]:
        """:meth:`accept_finding` plus :meth:`protect` for many (string, value) pairs, in one append.

        The same records ``commit_value`` writes for "It's fine" on an
        unchanged value. Thousands of single appends would reread the whole
        file for each; here every question is asked first. Returns the pairs
        that were not accepted already.
        """
        if not reason or not reason.strip():
            raise ValueError("--accept-finding needs --reason")
        done: list[tuple[StringId, str]] = []
        records: list[dict] = []
        for sid, value in items:
            if finding_id in self.accepted_findings(sid, value):
                continue
            want = value_hash(value)
            # locks: only an unprotected value becomes protected by this, so an undo may lift it.
            records.append(self._record(sid, ACCEPT, actor, finding_id=finding_id, reason=reason,
                                        value_hash=want, locks=self.protection(sid) is None))
            records.append(self._record(sid, PROTECT, actor, tier="manual", value=value, value_hash=want))
            done.append((sid, value))
        self._append_all(records)
        return done

    def unaccept_many(self, items: list[tuple[StringId, str]], finding_id: str,
                      actor: str) -> list[tuple[StringId, str]]:
        """:meth:`unaccept_finding` for many pairs, in one append; returns those that had it."""
        done: list[tuple[StringId, str]] = []
        records: list[dict] = []
        for sid, value in items:
            accepted = self.accepted_findings(sid, value)
            if finding_id not in accepted:
                continue
            unprotect = not (accepted - {finding_id}) and self._locked_by_acceptance(sid, value_hash(value))
            records.append(self._record(sid, UNACCEPT, actor, finding_id=finding_id, reason="",
                                        value_hash=value_hash(value), unprotect=unprotect))
            done.append((sid, value))
        self._append_all(records)
        return done

    def accept_for_action(self, items: list[tuple[StringId, str, str]], reason: str, actor: str,
                          action_id: str) -> int:
        """Accept findings ``(string, value, finding id)`` as part of one owner action, in one append.

        Used by ``levels approve`` for a text of Review's "Fails a newer check" group: approving it says the
        text is fine, so the findings the newer checks report on exactly this value are accepted too, and the
        text leaves that group. Unlike :meth:`accept_many` no ``protect`` record is written: an approval is a
        level, not a human value, and runs keep treating the text as the machine's. Each record carries
        *action_id*, so :meth:`unaccept_action` (``levels undo``) takes back exactly these. Returns how many
        were written (one already accepted is left alone).
        """
        # Plan 3.11: an override always has a reason.
        if not reason or not reason.strip():
            raise ValueError("--accept-finding needs --reason")
        records = [self._record(sid, ACCEPT, actor, finding_id=finding_id, reason=reason,
                                value_hash=value_hash(value), locks=False, action_id=action_id)
                   for sid, value, finding_id in items
                   # Already accepted for this value: a second record would only make the undo less exact.
                   if finding_id not in self.accepted_findings(sid, value)]
        self._append_all(records)
        return len(records)

    def action_acceptances(self, action_id: str) -> list[dict]:
        """The accept records one owner action wrote (:meth:`accept_for_action`), in file order."""
        return [rec for rec in self.records() if rec["action"] == ACCEPT and rec.get("action_id") == action_id]

    def unaccept_action(self, action_id: str, actor: str, reason: str) -> int:
        """Take back every finding one owner action accepted that is still accepted; returns how many.

        By the stored value hash, so a text changed since is still released correctly (its acceptance already
        no longer applies, and nothing is written for it). The action wrote no protection, so none is lifted.
        """
        records = [self._record(StringId.of(rec), UNACCEPT, actor, finding_id=rec.get("finding_id"), reason=reason,
                                value_hash=rec.get("value_hash"), unprotect=False, action_id=action_id)
                   for rec in self.action_acceptances(action_id)
                   # Taken back already (an earlier undo or "It's fine" undone by hand): nothing to write.
                   if str(rec.get("finding_id")) in self._accepted_by_hash(StringId.of(rec), rec.get("value_hash"))]
        self._append_all(records)
        return len(records)

    def _append_all(self, records: list[dict]) -> None:
        """Append many records with one write."""
        if not records:
            return
        _jsonl.append_records(self.path, records)
        self._cache.forget()

    def _locked_by_acceptance(self, sid: StringId, want: str | None) -> bool:
        """True when the value is protected only because a finding on it was accepted.

        ``commit_value`` writes the accept record and then its ``protect``
        record. Any other ``protect`` or a ``release`` after that means the
        protection has a reason of its own, which an undo must not remove.
        """
        locked, previous = False, None
        for rec in self._for(sid):
            same = rec.get("value_hash") == want
            if rec["action"] == ACCEPT and same and rec.get("locks"):
                locked = True
            # The protect that belongs to an accept directly follows it, for the same value.
            elif rec["action"] == PROTECT and not (previous is not None and previous["action"] == ACCEPT and same):
                locked = False
            elif rec["action"] == RELEASE or (rec["action"] == UNACCEPT and rec.get("unprotect")):
                locked = False
            previous = rec
        return locked

    @staticmethod
    def _record(sid: StringId, action: str, actor: str, **extra) -> dict:
        """One new record."""
        return {"schema": SCHEMA, "id": new_id(), "time": utc_now(), "action": action, "actor": actor,
                **sid.fields(), **extra}

    def _append(self, sid: StringId, action: str, actor: str, **extra) -> dict:
        """Append one record and return it."""
        rec = self._record(sid, action, actor, **extra)
        _jsonl.append_record(self.path, rec)
        # The next query must include this record.
        self._cache.forget()
        return rec
