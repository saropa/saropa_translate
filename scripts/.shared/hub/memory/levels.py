"""Quality levels per string: transitions, allowed actors and append-only history (contract C12, WS09 task 9).

The one module that decides whether a level change is allowed. Every other
part of the hub (``commit_value``, the CLI actions of WS07, the daemon of
WS11) asks ``LevelStore.transition`` and gets a history record or a
``TransitionRefused``.

History lives in ``<project>/.saropa/translate/levels.jsonl`` (the C12
proposal) until the translation memory's ``events`` table exists (WS12,
blocked on D19-D21). Append-only: undo writes a new record and never
deletes one.

Each rule below is one row of the C12 transitions table. Re-approving an
``outdated`` value is refused: the owner ruled on 2026-12-13 (C12 point 8)
that an outdated value is always translated again first.
Rows added here beyond the table are marked "WS09" and listed in the WS09
plan's "Open items found".
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from hub.project_folder import project_folder
from hub.validate.levels import APPROVED, IMPORT, LEVELS

from . import _jsonl
from ._common import StringId, new_id, utc_now, value_hash

FILE_NAME = "levels.jsonl"
SCHEMA = "levels.v1"

# Actor kinds (C12 "Actors", plus "scan" for source-change detection and
# "import" for an existing value brought in, both named in C12 rows; "agent"
# for a value an LLM agent wrote through the MCP server, WS25 ruling D36).
ACTOR_KINDS: tuple[str, ...] = ("validator", "engine", "judge", "native_reviewer", "owner", "scan", "import",
                                "agent")

# Actions.
WRITE = "write"                # a value passed every hard check and was written
FAIL = "fail"                  # a stored or imported value has a hard finding
REMOVE_FAILED = "remove_failed"  # a failed value removed from the project file (ships as English)
OUTDATE = "outdate"            # the English changed after translation or approval
APPROVE_BLIND = "approve_blind"
APPROVE_NATIVE = "approve_native"
BLOCK = "block"
UNBLOCK = "unblock"
QUEUE = "queue"                # job queued; the level does not change
CLEAR = "clear"                # owner removes a value that is not failed (WS09)
REJECT = "reject"              # a person rejects the meaning: cleared to missing, translated again (C12 point 3)
RESTORE_APPROVAL = "restore_approval"  # refused by the owner's ruling (C12 point 8)
UNDO = "undo"
# WS27 (Design 6c): regional varieties. Base hashes never go into the source_hash fields, which
# levels detect reads as the English hash; they have keys of their own.
OUTDATE_BASE = "outdate_base"        # the base text a variety value was made from changed
PRUNE = "variety_prune"              # a machine variety value no longer differs from its base
OUTDATE_VARIETY = "outdate_variety"  # the base variety of a bare catalog changed (or its written-in)
ACTIONS: tuple[str, ...] = (WRITE, FAIL, REMOVE_FAILED, OUTDATE, APPROVE_BLIND, APPROVE_NATIVE, BLOCK,
                            UNBLOCK, QUEUE, CLEAR, REJECT, RESTORE_APPROVAL, UNDO,
                            OUTDATE_BASE, PRUNE, OUTDATE_VARIETY)
# Actions after which a value is outdated: the newest of them tells whether it was approved before.
OUTDATE_ACTIONS: frozenset[str] = frozenset({OUTDATE, OUTDATE_BASE, OUTDATE_VARIETY})
# Actions that end a "formerly approved" state: a new text, an owner clear, a new approval or an undo.
_ENDS_FORMER_APPROVAL: frozenset[str] = frozenset({WRITE, CLEAR, APPROVE_BLIND, APPROVE_NATIVE, UNDO,
                                                   REMOVE_FAILED, PRUNE})
# The WS27 record keys a transition may carry (each written only when given).
EXTRA_KEYS: tuple[str, ...] = ("base_hash_before", "base_hash_after", "variety_before", "variety_after")
# Actions refused for every level and actor, with the ruling that refuses them.
OPEN_ACTIONS: dict[str, str] = {
    RESTORE_APPROVAL: ("an outdated value cannot be approved again; translate it again for the new English "
                       "(owner ruling, C12 point 8)"),
}
# Same-level target, for rules whose level does not move.
SAME = "same"
# Target computed from history (unblock returns to the level before the block).
BEFORE_BLOCK = "before_block"


class TransitionRefused(ValueError):
    """A level change C12 does not allow, or one missing its reason or finding id."""


@dataclass(frozen=True)
class Rule:
    """One C12 transitions row.

    Fields:
        action: what happens.
        sources: levels the string may be at.
        target: the level after, or SAME, or BEFORE_BLOCK.
        actors: actor kinds allowed.
        reason: True when a reason is required.
        finding: True when a finding id is required.
        source_hashes: True when the old and new English hashes are required.
        row: the C12 row in words (for messages and tests).
        needs: WS27 record keys the row requires (``base_hash_after`` ...,
            Design 6c); empty for every C12 row.
    """

    action: str
    sources: frozenset[str]
    target: str
    actors: frozenset[str]
    reason: bool
    finding: bool
    source_hashes: bool
    row: str
    needs: tuple[str, ...] = ()


def _rule(action, sources, target, actors, *, reason=False, finding=False, source_hashes=False, row="",
          needs=()):
    """Build a Rule from plain collections."""
    return Rule(action, frozenset(sources), target, frozenset(actors), reason, finding, source_hashes, row,
                tuple(needs))


NOT_BLOCKED = frozenset(LEVELS) - {"blocked"}

RULES: tuple[Rule, ...] = (
    # WS25 (D36): an agent the user directed writes like the engine (a machine
    # value), so it is listed beside the engine in every write row below and
    # never in a row that approves, blocks or overrides.
    _rule(WRITE, {"missing"}, "translated", {"engine", "owner", "import", "agent"},
          row="missing -> translated: value passes every hard check at write time"),
    # WS09: a new value over a machine value; C12 has no row, but plan 3.9
    # re-translation writes one. Approved levels are not in the sources, so
    # the machine never overwrites them.
    _rule(WRITE, {"translated"}, "translated", {"engine", "owner", "import", "agent"},
          row="translated -> translated: a new value replaces a machine value (WS09)"),
    _rule(FAIL, {"translated", IMPORT}, "failed", {"validator"}, reason=True, finding=True,
          row="translated or import -> failed: a hard finding in a stored or imported value"),
    _rule(REMOVE_FAILED, {"failed"}, "failed", {"owner", "validator"}, reason=True, finding=True,
          row="failed -> failed: value removed from the file, bad text kept in history"),
    _rule(OUTDATE, {"translated", "blind_approved", "native_approved"}, "outdated", {"scan"},
          source_hashes=True, row="translated or approved -> outdated: the English changed"),
    _rule(WRITE, {"outdated"}, "translated", {"engine", "agent"},
          row="outdated -> translated: a re-translation of the new English passes checks"),
    # WS09: the owner's own value for a changed English; C12 names only the engine.
    _rule(WRITE, {"outdated"}, "translated", {"owner"}, reason=True,
          row="outdated -> translated: the owner sets a value for the new English (WS09)"),
    _rule(WRITE, {"failed"}, "translated", {"engine", "agent"},
          row="failed -> translated: a re-translation passes checks"),
    _rule(WRITE, {"failed"}, "translated", {"owner"}, reason=True,
          row="failed -> translated: owner override (--accept-finding --reason) or owner value"),
    _rule(APPROVE_BLIND, {"translated"}, "blind_approved", {"judge"}, reason=True,
          row="translated -> blind_approved: judge verdict G"),
    _rule(APPROVE_NATIVE, {"translated", "blind_approved"}, "native_approved", {"native_reviewer", "owner"},
          row="translated or blind_approved -> native_approved: approve in review"),
    _rule(BLOCK, NOT_BLOCKED, "blocked", {"owner"}, reason=True, row="any -> blocked"),
    _rule(UNBLOCK, {"blocked"}, BEFORE_BLOCK, {"owner"}, reason=True,
          row="blocked -> the level held before the block"),
    _rule(QUEUE, {"missing", "failed", "outdated"}, SAME, {"owner"},
          row="missing, failed or outdated: queue a job (level unchanged)"),
    # WS09: the owner removes a value that is not failed; the app shows English.
    # WS25: an agent may clear a machine value at the user's direction (commit_value
    # refuses it approved levels and protected values before this row is reached).
    _rule(CLEAR, {"translated", "blind_approved", "native_approved", "outdated"}, "missing", {"owner", "agent"},
          reason=True, row="translated, approved or outdated -> missing: owner clears the value (WS09)"),
    # C12 point 3 (owner ruling 2026-12-13): a rejected meaning is cleared, so the app shows US English
    # and the next run translates it again; the reason is kept so a repeat rejection can be seen.
    # A failed value can be rejected too (its finding may not be what is wrong with it).
    _rule(REJECT, {"translated", "blind_approved", "native_approved", "outdated", "failed"}, "missing",
          {"owner", "native_reviewer"}, reason=True,
          row="translated, approved, outdated or failed -> missing: a person rejects the meaning (C12 point 3)"),
    # WS27 (Design 6c). A real variants run is the one writer of outdate_base, as a scan: the base
    # text changed under an adapted, human or approved variety value, which the run never rewrites.
    _rule(OUTDATE_BASE, {"translated", "blind_approved", "native_approved"}, "outdated", {"scan"},
          needs=("base_hash_before", "base_hash_after"),
          row="translated or approved -> outdated: the base text changed (WS27)"),
    # WS27: only the variety writers prune (commit_value checks the tier); never an approved level,
    # and failed is a source so a failed machine value in an "only differences" file can leave.
    _rule(PRUNE, {"translated", "outdated", "failed"}, "missing", {"engine"}, reason=True,
          needs=("base_hash_after",),
          row="translated, outdated or failed -> missing: the variety no longer differs from its base (WS27)"),
    # WS27: switching a language's base (or its written-in variety) outdates the bare values.
    _rule(OUTDATE_VARIETY, {"translated", "blind_approved", "native_approved"}, "outdated", {"owner"},
          reason=True, needs=("variety_before", "variety_after"),
          row="translated or approved -> outdated: the base variety changed (WS27)"),
)


def find_rule(level_from: str, action: str, actor_kind: str, *, allow_upgrade: bool = False) -> Rule:
    """The rule for *action* by *actor_kind* from *level_from*; TransitionRefused when none."""
    # Actions a ruling refuses outright are refused with that ruling, whatever the level or actor.
    if action in OPEN_ACTIONS:
        raise TransitionRefused(OPEN_ACTIONS[action])
    if action not in ACTIONS:
        raise TransitionRefused(f"unknown action {action!r}")
    if actor_kind not in ACTOR_KINDS:
        raise TransitionRefused(f"unknown actor kind {actor_kind!r}")
    # A blocked string is never queued, written or cleared until unblocked
    # (C12 invariant proposal); only unblock applies to it.
    if level_from == "blocked" and action != UNBLOCK:
        raise TransitionRefused("the string is blocked; unblock it first")
    for rule in RULES:
        sources = rule.sources
        # The upgrade queue option (R32, default off) adds `translated` to queue.
        if rule.action == QUEUE and allow_upgrade:
            sources = sources | {"translated"}
        if rule.action == action and level_from in sources and actor_kind in rule.actors:
            return rule
    raise TransitionRefused(f"C12 has no row for {action} by {actor_kind} from {level_from}")


class LevelStore:
    """The ``levels.jsonl`` history of one project."""

    def __init__(self, path: Path) -> None:
        """Bind to *path*; nothing is read until a query."""
        self.path = Path(path)
        # Read once, reread when the file changes (see _jsonl.CachedRecords).
        self._cache = _jsonl.CachedRecords(self.path, self._check)
        # Set by for_project; a store bound to a bare path sends nothing to the translation memory.
        self.project_root: Path | None = None

    @classmethod
    def for_project(cls, project_root: Path) -> LevelStore:
        """The store at ``<project>/.saropa/translate/levels.jsonl``."""
        store = cls(project_folder(project_root) / FILE_NAME)
        # Remembered so appends can name the project to the translation memory (tm_sync).
        store.project_root = Path(project_root)
        return store

    def records(self) -> list[dict]:
        """Every record in history order; StoreReadError on a damaged file or level."""
        return self._cache.all()

    @staticmethod
    def _check(path: Path, number: int, rec: dict) -> None:
        """Refuse a record no decision could be based on."""
        # A level outside C12 would make every later decision wrong.
        if rec.get("level_to") not in LEVELS or rec.get("action") not in ACTIONS:
            raise _jsonl.StoreReadError(f"{path}: record {number} has an unknown level or action")

    def history(self, sid: StringId) -> list[dict]:
        """History of one string, oldest first."""
        return self._cache.of(sid)

    def level(self, sid: StringId, initial: str = "missing") -> str:
        """Current level of *sid*; *initial* when the hub has recorded nothing yet, or every record was undone.

        Fix (code review): after Review's Approve and its Undo on a text that had no record before, the
        newest record (the undo) said ``translated``, the level the approval started from. That level was
        only lifted for the approval; the text still failed a check, so queueing it for a redo was refused
        and the MCP server and variety writers read ``translated``. A history whose every record is
        canceled by its undo (:func:`net_history`) now reads as unrecorded, the state before the first one.
        """
        hist = self.history(sid)
        return hist[-1]["level_to"] if net_history(hist) else initial

    def transition(self, sid: StringId, action: str, actor_kind: str, actor_name: str, *,
                   reason: str | None = None, finding_id: str | None = None, action_id: str | None = None,
                   value_before: str | None = None, value_after: str | None = None,
                   keep_text: bool = False, source_hash_before: str | None = None,
                   source_hash_after: str | None = None, allow_upgrade: bool = False,
                   initial: str = "missing", level_from: str | None = None,
                   dry_run: bool = False, base_hash_before: str | None = None,
                   base_hash_after: str | None = None, variety_before: str | None = None,
                   variety_after: str | None = None) -> dict:
        """Check one change against C12 and append its history record; TransitionRefused if not allowed.

        *level_from* overrides the stored level (``import`` for an imported
        value). *keep_text* stores the value text before the change (a
        removed failed value keeps its bad text in history, owner decision).
        The four WS27 keywords (Design 6c) are added to the record only when
        given, so every older record keeps its shape.
        """
        current = level_from if level_from is not None else self.level(sid, initial)
        rule = find_rule(current, action, actor_kind, allow_upgrade=allow_upgrade)
        # Required fields per row: a missing reason or finding id is refused.
        if rule.reason and not (reason and reason.strip()):
            raise TransitionRefused(f"{rule.row}: a reason is required")
        if rule.finding and not finding_id:
            raise TransitionRefused(f"{rule.row}: a finding id is required")
        if rule.source_hashes and not (source_hash_before and source_hash_after):
            raise TransitionRefused(f"{rule.row}: the old and new English hashes are required")
        extra = {"base_hash_before": base_hash_before, "base_hash_after": base_hash_after,
                 "variety_before": variety_before, "variety_after": variety_after}
        # WS27 rows name the keys their record must carry; a missing one is refused like a reason.
        missing = [k for k in rule.needs if not extra[k]]
        if missing:
            raise TransitionRefused(f"{rule.row}: {', '.join(missing)} required")
        if rule.target == SAME:
            target = current
        elif rule.target == BEFORE_BLOCK:
            target = self._before_block(sid)
        else:
            target = rule.target
        # An imported value that is not failed has no stored level yet; a
        # record's level_from must still be a C12 level or "import".
        rec = {"schema": SCHEMA, "id": new_id(), "time": utc_now(), **sid.fields(),
               "level_from": current, "level_to": target, "action": action,
               "actor_kind": actor_kind, "actor_name": actor_name, "reason": reason,
               "finding_id": finding_id, "action_id": action_id,
               "value_hash_before": value_hash(value_before), "value_hash_after": value_hash(value_after),
               "source_hash_before": source_hash_before, "source_hash_after": source_hash_after}
        # WS27 keys only when given (Design 6c), so old record shapes stay unchanged.
        rec.update({k: v for k, v in extra.items() if v is not None})
        # Bad text kept in history when a failed value leaves the file.
        if keep_text:
            rec["value_before"] = value_before
        # A dry run lets commit_value check the change before it writes the
        # file, and append the same record after the write succeeded.
        if not dry_run:
            self.append(rec)
        return rec

    def append(self, rec: dict) -> None:
        """Append a record built by ``transition(..., dry_run=True)``, then send it to the translation memory."""
        _jsonl.append_record(self.path, rec)
        # The next query must include this record.
        self._cache.forget()
        # WS12 wiring (tm_hub_wiring plan, step 3): the memory's events get the same record. Only a
        # store opened for a project knows which project; levels.jsonl stays the record the hub reads.
        if self.project_root is not None:
            from . import tm_sync  # noqa: PLC0415 - tm_sync reaches hub.settings, loaded on use
            tm_sync.record_level(self.project_root, rec)

    def undo(self, record_id: str, actor_name: str, reason: str) -> dict:
        """Reverse the latest record of a string by appending a new one (never deletes).

        Only the owner undoes (plan 8.5); only a string's latest record can
        be undone, so undo never skips over later history.
        """
        # Undo is logged like any action and needs its reason.
        if not reason or not reason.strip():
            raise TransitionRefused("undo needs a reason")
        recs = self.records()
        target = next((r for r in recs if r.get("id") == record_id), None)
        if target is None:
            raise TransitionRefused(f"no level record {record_id!r}")
        sid = StringId.of(target)
        latest = self.history(sid)[-1]
        # Undoing an older record would rewrite history out of order.
        if latest["id"] != record_id:
            raise TransitionRefused("only the latest record of a string can be undone")
        # Undo of an import has no C12 level to return to.
        back = target["level_from"] if target["level_from"] in LEVELS else "missing"
        rec = {"schema": SCHEMA, "id": new_id(), "time": utc_now(), **sid.fields(),
               "level_from": target["level_to"], "level_to": back, "action": UNDO,
               "actor_kind": "owner", "actor_name": actor_name, "reason": reason,
               "finding_id": None, "action_id": None, "undo_of": record_id,
               "value_hash_before": target.get("value_hash_after"),
               "value_hash_after": target.get("value_hash_before"),
               "source_hash_before": None, "source_hash_after": None}
        # Through append(), so the cache is dropped here too.
        self.append(rec)
        return rec

    def _before_block(self, sid: StringId) -> str:
        """The level held before the latest block of *sid*."""
        for rec in reversed(self.history(sid)):
            # The block record's level_from is the level to return to.
            if rec["action"] == BLOCK:
                return rec["level_from"]
        raise TransitionRefused("no block record to unblock")


def net_history(history: list[dict]) -> list[dict]:
    """The records of one string's history still in effect, oldest first: each undo cancels what it undid.

    ``LevelStore.undo`` only ever undoes a string's latest record, so the history is a stack: an undo pops
    the record it names, anything else is pushed. An empty result means every change was taken back (any
    number of approve and undo pairs, not only one), so the string is back where nothing was recorded.
    This is the one rule both ``LevelStore.level`` and the level list (``audit.levels``) read.
    """
    kept: list[dict] = []
    for rec in history:
        # An undo of the record on top cancels it; an undo naming anything else is kept as a record of its own,
        # so a damaged or hand-edited history still reads its newest level as before.
        if rec.get("action") == UNDO and kept and kept[-1].get("id") == rec.get("undo_of"):
            kept.pop()
        else:
            kept.append(rec)
    return kept


def is_approved(level: str) -> bool:
    """True for the approved levels the machine never overwrites."""
    return level in APPROVED


def was_approved(history: list[dict]) -> bool:
    """True when the string is outdated after having been approved, with no new text since (WS27 Design 6).

    ``outdate`` and ``outdate_base`` move an approved value to ``outdated``,
    after which the approved guard of ``commit_value`` no longer holds. Such
    a "formerly approved" value counts as approved for the variety writers:
    never rewritten, pruned, recopied, adapted or adopted. Only an owner act
    (a new text, a clear, a new approval, an undo) ends it.
    """
    for rec in reversed(history):
        action = rec.get("action")
        # A later write, clear, approval or undo: whatever was approved before no longer stands.
        if action in _ENDS_FORMER_APPROVAL:
            return False
        # The newest outdate decides: was the value approved when it went out of date?
        if action in OUTDATE_ACTIONS:
            return rec.get("level_from") in APPROVED
    return False
