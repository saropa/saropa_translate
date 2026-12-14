"""The suite-count child of ``build.py test`` (``cmd_test._count``): a failed child is recorded, not just ignored.

Why: ``_count`` used to drop the exit code of the discovery child, so "could not be counted" had no reason. It now
passes the result to ``crash.note_exit``, which writes the exit code and stderr tail to the error log. Pinned here with
a fake child (``subprocess.run`` replaced): a good count event gives the number and logs nothing; a failing child gives
None and one log entry with its code and stderr; a child that exits 0 but prints no count gives None and no entry (no
exit code to report). No test run, model, download or translation is started and the owner go-ahead variable is never set.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

# Cache isolation first (repo rule).
_SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

sys.path.insert(0, str(_SHARED))
import log_layout  # noqa: E402
import publish_log  # noqa: E402
from hub import crash  # noqa: E402

# Load the runner by path: commands/ is not an importable package.
_SPEC = importlib.util.spec_from_file_location("cmd_test_count_under_test", _SHARED / "commands" / "cmd_test.py")
RUNNER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(RUNNER)

SUITE = next(iter(RUNNER.SUITES))


class CountChildTests(unittest.TestCase):
    """What ``_count`` returns and logs for each kind of child answer."""

    def setUp(self):
        """Each test gets its own error-log folder."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {log_layout.LOG_DIR_ENV: tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _log(self) -> str:
        """The error log's text, or empty when nothing was written."""
        path = crash.errors_log_path()
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def _count(self, child) -> int | None:
        """The count of SUITE with ``subprocess.run`` answering *child*; the real child is never started."""
        with mock.patch.object(RUNNER.subprocess, "run", return_value=child):
            return RUNNER._count([SUITE], {})[SUITE]

    def test_good_count_event_gives_the_number_and_logs_nothing(self):
        """Pins the normal path: the count comes from the event line and the log stays empty."""
        line = "noise " + publish_log.EVENT + json.dumps({"total": 7})
        self.assertEqual(self._count(SimpleNamespace(stdout=line + "\n", stderr="", returncode=0)), 7)
        self.assertEqual(self._log(), "")

    def test_failed_child_is_none_and_recorded_with_code_and_stderr(self):
        """Pins the fix: a child that failed without a count leaves its exit code and stderr tail in the log."""
        self.assertIsNone(self._count(SimpleNamespace(stdout="", stderr="ImportError: boom", returncode=3)))
        text = self._log()
        self.assertIn("program exit code 3 in cmd_test count of suite " + SUITE, text)
        self.assertIn("ImportError: boom", text)

    def test_silent_success_without_event_is_none_and_not_recorded(self):
        """A child that exits 0 and prints no count is still 'could not be counted', but has no failure to record."""
        self.assertIsNone(self._count(SimpleNamespace(stdout="nothing useful\n", stderr="", returncode=0)))
        self.assertEqual(self._log(), "")


if __name__ == "__main__":
    unittest.main()
