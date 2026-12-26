"""The Status screen's read (``projects status``) and the one count it shows.

Why: five screens counted five ways. These tests pin the definition (a warning
is done, rounded down, an unreadable file is never 100%) and that the status
read takes it from the saved check without checking anything, plus the newest
link files and the Undo of the helper's rule-made English. No model, no real
project, temp folders only.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
# Cache isolation first (repo rule), then the hub test environment.
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import tempfile  # noqa: E402
import unittest  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from unittest import mock  # noqa: E402

from daemon import rule_english  # noqa: E402
from hub.health import status, store  # noqa: E402
from hub.health.coverage import coverage  # noqa: E402
from hub.write.restore import BackupRun  # noqa: E402


def _lang(total: int, broken: int = 0, missing: int = 0, warnings: int = 0) -> dict:
    """One language row of the check with the fields the count reads."""
    return {"total": total, "broken": broken, "missing": missing, "warnings": warnings}


@dataclass(frozen=True)
class Entry:
    """Stand-in for registry.RegisteredProject."""

    name: str
    path: Path


class CoverageTests(unittest.TestCase):
    """The definition itself."""

    def test_warning_is_done_and_percent_rounds_down(self):
        got = coverage([_lang(1000, broken=1, warnings=5), _lang(1000, missing=2)])
        self.assertEqual((got["left"], got["done"], got["pct"], got["warnings"]), (3, 1997, 99, 5))

    def test_unreadable_file_is_never_finished_and_no_text_has_no_percent(self):
        self.assertEqual(coverage([_lang(10)], unreadable=1)["pct"], 99)
        self.assertIsNone(coverage([])["pct"])


class StatusTests(unittest.TestCase):
    """The read of saved results."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.hub, self.project = root / "hub", root / "app"
        self.project.mkdir()
        self.entry = Entry("app", self.project)

    def read(self) -> dict:
        """The row, with no backup runs unless a test says otherwise."""
        with mock.patch.object(rule_english, "undoable_run", return_value=None):
            return status.row(self.hub, self.entry)

    def test_never_checked_has_no_count(self):
        got = self.read()
        self.assertEqual((got["coverage"], got["checked_at"], got["log"], got["found"]), (None, None, None, True))

    def test_saved_count_and_newest_log(self):
        counted = coverage([_lang(4, missing=1)])
        store.save_last(self.hub, self.project, at="2026-12-26T14:03:00Z", counts={}, fingerprint="x",
                        audit_file=None, coverage=counted)
        for day, name in (("20261201", "a.log"), ("20261226", "20261226_090000_b.log")):
            (self.project / "reports" / day).mkdir(parents=True)
            (self.project / "reports" / day / name).write_text("x", encoding="utf-8")
        got = self.read()
        self.assertEqual((got["coverage"], got["checked_at"]), (counted, "2026-12-26T14:03:00Z"))
        self.assertTrue(got["log"].endswith("20261226_090000_b.log"))

    def test_only_the_newest_rule_run_is_offered_and_not_after_its_undo(self):
        runs = [BackupRun("j-2-v", 2.0, ()), BackupRun("j-1-v", 1.0, ())]
        with mock.patch("hub.write.restore.list_runs", return_value=runs):
            self.assertEqual(rule_english.undoable_run(self.hub, "app", self.hub), "j-2-v")
            file = rule_english._undone_file(self.hub, "app")
            file.parent.mkdir(parents=True)
            file.write_text('["j-2-v"]', encoding="utf-8")
            self.assertIsNone(rule_english.undoable_run(self.hub, "app", self.hub))


if __name__ == "__main__":
    unittest.main()
