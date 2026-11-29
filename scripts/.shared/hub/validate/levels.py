"""What a validator verdict does to a stored string's quality level (contract C12, WS03 task 9).

C12 names the validator as actor in three rows of its transitions table:

* ``translated`` -> ``failed`` when a scan or a newer validator version
  finds a hard finding in a stored value (reason: the finding ids);
* import -> ``failed`` when an imported value fails checks;
* an approved level (``blind_approved``, ``native_approved``) with a hard
  finding: no automatic change; the level stays and the finding is shown
  (plan 8.2: reviewed and manual values get a finding for the owner).

This module only computes the outcome as data. It never writes a level,
a value or a history record: the write path (WS09) and the translation
memory (WS12) own storage, and the C12 history record is theirs to write
from this outcome.

Levels C12 does not give the validator a row for keep their level; the
cases whose rule is open in C12 are listed in the WS03 plan's "Open items
found" and are marked ``open`` in the outcome so callers can surface them.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .findings import HARD, Finding

# The C12 levels (owner ruling R25 plus the `outdated` decision).
LEVELS: tuple[str, ...] = (
    "missing", "failed", "translated", "blind_approved", "native_approved", "blocked", "outdated",
)
# Stands for "no level yet": a value being imported (C12 row "import -> failed").
IMPORT = "import"
APPROVED = frozenset({"blind_approved", "native_approved"})


@dataclass(frozen=True)
class LevelOutcome:
    """The validator's effect on one string's level.

    Fields:
        level_from: the level before (``import`` for an imported value).
        level_to: the level after; equal to ``level_from`` when unchanged.
        finding_ids: the hard check ids that caused or would have caused a
            change (the C12 "reason required: finding id").
        show_finding: True when the level stays but the hard finding must
            be shown to the owner (approved levels).
        open_rule: True when C12 leaves this case undecided; the level is
            kept until the owner decides.
        note: one line saying which C12 row applied.
    """

    level_from: str
    level_to: str
    finding_ids: tuple[str, ...]
    show_finding: bool
    open_rule: bool
    note: str

    @property
    def changed(self) -> bool:
        """True when the level moves."""
        return self.level_from != self.level_to


def outcome(level: str, findings: Iterable[Finding]) -> LevelOutcome:
    """The C12 outcome of validating a stored (or imported) value currently at *level*.

    Raises ValueError for a level C12 does not define, so a typo in stored
    data cannot silently skip the rule.
    """
    # A level outside C12 (or a typo) must not pass as "no change".
    if level not in LEVELS and level != IMPORT:
        raise ValueError(f"unknown quality level {level!r}; C12 levels are {LEVELS}")
    hard_ids = tuple(dict.fromkeys(f.check_id for f in findings if f.severity == HARD))

    def same(note: str, show: bool = False, open_rule: bool = False) -> LevelOutcome:
        """An outcome that keeps the level."""
        return LevelOutcome(level, level, hard_ids, show, open_rule, note)

    # Soft findings never change a level (plan 4.1: soft routes to review).
    if not hard_ids:
        # C12 open point 11: whether a clean, unchecked import is `translated`.
        if level == IMPORT:
            return same("clean import: starting level is open (C12 open point 11)", open_rule=True)
        return same("no hard finding")
    if level in ("translated", IMPORT):
        return LevelOutcome(level, "failed", hard_ids, False, False,
                            f"C12: {level} -> failed on a hard finding (validator)")
    if level in APPROVED:
        return same("C12: approved level kept; finding shown to the owner", show=True)
    if level == "failed":
        return same("already failed")
    # A blocked string is never changed until unblocked (C12 invariant proposal).
    if level == "blocked":
        return same("blocked: never changed by a scan", show=True)
    if level == "outdated":
        # C12 decides what a source change does, not what a hard finding on
        # the old (still shipped) value does.
        return same("outdated with a hard finding: rule open in C12", show=True, open_rule=True)
    # "missing" has no value, so there is nothing a finding could be about.
    return same("missing: no value to judge")


# The C12 rows that name the validator as actor, as data for audit views
# and docs: (from, to, trigger). Tests check ``outcome`` against each row.
VALIDATOR_TRANSITIONS: tuple[tuple[str, str, str], ...] = (
    ("translated", "failed", "a scan or a newer validator version finds a hard finding in a stored value"),
    (IMPORT, "failed", "an imported value fails checks"),
    ("blind_approved", "blind_approved", "hard finding: level stays, finding shown"),
    ("native_approved", "native_approved", "hard finding: level stays, finding shown"),
)
