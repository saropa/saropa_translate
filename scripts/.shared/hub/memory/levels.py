"""Quality levels per string: transitions, allowed actors and append-only history (contract C12, WS09 task 9).

The one module that decides whether a level change is allowed. Every other
part of the hub (``commit_value``, the CLI actions of WS07, the daemon of
WS11) asks ``LevelStore.transition`` and gets a history record or a
``TransitionRefused``.

History lives in ``<project>/.saropa-translate/levels.jsonl`` (the C12
proposal) until the translation memory's ``events`` table exists (WS12,
blocked on D19-D21). Append-only: undo writes a new record and never
deletes one.

Each rule below is one row of the C12 transitions table. Rows whose target
C12 leaves open (``reject``, re-approving an ``outdated`` value) are
refused with the open point's number, so nothing guesses an owner decision.
Rows added here beyond the table are marked "WS09" and listed in the WS09
plan's "Open items found".
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from hub.validate.levels import APPROVED, IMPORT, LEVELS

from . import _jsonl
from ._common import STATE_FOLDER, StringId, new_id, utc_now, value_hash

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
REJECT = "reject"              # open in C12 (point 3)
RESTORE_APPROVAL = "restore_approval"  # open in C12 (point 8)
UNDO = "undo"
ACTIONS: tuple[str, ...] = (WRITE, FAIL, REMOVE_FAILED, OUTDATE, APPROVE_BLIND, APPROVE_NATIVE, BLOCK,
                            UNBLOCK, QUEUE, CLEAR, REJECT, RESTORE_APPROVAL, UNDO)
# Actions C12 leaves open: refused with the open point.
OPEN_ACTIONS: dict[str, str] = {
    REJECT: "C12 open point 3: the target level of a meaning rejection is not decided",
    RESTORE_APPROVAL: "C12 open point 8: re-approving an outdated value without retranslation is not decided",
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
    """

    action: str
    sources: frozenset[str]
    target: str
    actors: frozenset[str]
    reason: bool
    finding: bool
    source_hashes: bool
    row: str


def _rule(action, sources, target, actors, *, reason=False, finding=False, source_hashes=False, row=""):
    """Build a Rule from plain collections."""
    return Rule(action, frozenset(sources), target, frozenset(actors), reason, finding, source_hashes, row)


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
)


def find_rule(level_from: str, action: str, actor_kind: str, *, allow_upgrade: bool = False) -> Rule:
    """The rule for *action* by *actor_kind* from *level_from*; TransitionRefused when none."""
    # Undecided C12 rows are refused with the open point, never guessed.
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

    @classmethod
    def for_project(cls, project_root: Path) -> LevelStore:
        """The store at ``<project>/.saropa-translate/levels.jsonl``."""
        return cls(Path(project_root) / STATE_FOLDER / FILE_NAME)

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
        """Current level of *sid*; *initial* when the hub has recorded nothing yet."""
        hist = self.history(sid)
        return hist[-1]["level_to"] if hist else initial

    def transition(self, sid: StringId, action: str, actor_kind: str, actor_name: str, *,
                   reason: str | None = None, finding_id: str | None = None, action_id: str | None = None,
                   value_before: str | None = None, value_after: str | None = None,
                   keep_text: bool = False, source_hash_before: str | None = None,
                   source_hash_after: str | None = None, allow_upgrade: bool = False,
                   initial: str = "missing", level_from: str | None = None,
                   dry_run: bool = False) -> dict:
        """Check one change against C12 and append its history record; TransitionRefused if not allowed.

        *level_from* overrides the stored level (``import`` for an imported
        value). *keep_text* stores the value text before the change (a
        removed failed value keeps its bad text in history, owner decision).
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
        # Bad text kept in history when a failed value leaves the file.
        if keep_text:
            rec["value_before"] = value_before
        # A dry run lets commit_value check the change before it writes the
        # file, and append the same record after the write succeeded.
        if not dry_run:
            self.append(rec)
        return rec

    def append(self, rec: dict) -> None:
        """Append a record built by ``transition(..., dry_run=True)``."""
        _jsonl.append_record(self.path, rec)
        # The next query must include this record.
        self._cache.forget()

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


def is_approved(level: str) -> bool:
    """True for the approved levels the machine never overwrites."""
    return level in APPROVED
