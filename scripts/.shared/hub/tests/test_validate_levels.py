"""Quality level outcomes for hub/validate/levels.py (WS03 task 9, contract C12).

Why: C12 names the validator as actor in three transition rows. The
outcome is data for the write path and translation memory to apply; these
tests pin one case per row, the levels the validator must not touch, and
that nothing here writes anything.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import dataclasses  # noqa: E402
import unittest  # noqa: E402

from hub.validate import finding, levels  # noqa: E402

HARD = [finding("parity.count", "{0}: English 1, value 0")]
SOFT = [finding("length.ratio", "4.00")]


class RowTests(unittest.TestCase):
    """Each C12 row that names the validator."""

    def test_translated_to_failed(self):
        """translated -> failed on a hard finding, reason is the finding id."""
        out = levels.outcome("translated", HARD + SOFT)
        self.assertEqual((out.level_to, out.finding_ids, out.changed), ("failed", ("parity.count",), True))

    def test_import_to_failed(self):
        """An imported value that fails checks starts as failed."""
        self.assertEqual(levels.outcome(levels.IMPORT, HARD).level_to, "failed")

    def test_approved_keeps_level_and_shows(self):
        """Approved levels keep their level; the finding is shown to the owner."""
        for level in ("blind_approved", "native_approved"):
            with self.subTest(level=level):
                out = levels.outcome(level, HARD)
                self.assertFalse(out.changed)
                self.assertTrue(out.show_finding)

    def test_table_matches_outcome(self):
        """Every VALIDATOR_TRANSITIONS row is what outcome() returns for a hard finding."""
        for level_from, level_to, _ in levels.VALIDATOR_TRANSITIONS:
            with self.subTest(level=level_from):
                self.assertEqual(levels.outcome(level_from, HARD).level_to, level_to)


class NoChangeTests(unittest.TestCase):
    """Cases where the level must stay."""

    def test_soft_and_clean_never_move(self):
        """No hard finding: every level stays."""
        for level in levels.LEVELS:
            with self.subTest(level=level):
                self.assertFalse(levels.outcome(level, SOFT).changed)

    def test_blocked_failed_missing_stay(self):
        """blocked, failed and missing are not moved by a hard finding."""
        for level in ("blocked", "failed", "missing"):
            with self.subTest(level=level):
                self.assertFalse(levels.outcome(level, HARD).changed)

    def test_open_cases_flagged(self):
        """C12 open cases keep the level and say so."""
        self.assertTrue(levels.outcome("outdated", HARD).open_rule)
        self.assertTrue(levels.outcome(levels.IMPORT, []).open_rule)

    def test_unknown_level_refused(self):
        """A level outside C12 is an error, not a silent no-op."""
        with self.assertRaises(ValueError):
            levels.outcome("approved", HARD)


class DataOnlyTests(unittest.TestCase):
    """The outcome is frozen data."""

    def test_frozen(self):
        """An outcome cannot be changed by its consumer."""
        out = levels.outcome("translated", HARD)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            out.level_to = "translated"  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
