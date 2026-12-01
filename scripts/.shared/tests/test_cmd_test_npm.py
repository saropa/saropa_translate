"""Tests for the ``extension`` suite of ``build.py test`` (``npm test``, WS13 carried item).

Why: the runner must skip clearly without ``node_modules`` and never install
anything. npm is mocked; no Node process starts.
"""
from __future__ import annotations

import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

# Load the runner by path: commands/ is not an importable package.
_FILE = Path(__file__).resolve().parents[1] / "commands" / "cmd_test.py"
_SPEC = importlib.util.spec_from_file_location("cmd_test_under_test", _FILE)
RUNNER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(RUNNER)


class NpmSuiteTests(unittest.TestCase):
    """Skip lines, the npm call and the exit code."""

    def setUp(self):
        """A temp folder standing in for extension/."""
        tmp = tempfile.TemporaryDirectory(prefix="npm_suite_")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def run_suite(self, npm: str | None, code: int = 0):
        """Run the helper with npm mocked; returns (exit code, output, the run mock)."""
        out = io.StringIO()
        with mock.patch.object(RUNNER.shutil, "which", return_value=npm), \
                mock.patch.object(RUNNER.subprocess, "run", return_value=mock.Mock(returncode=code)) as run, \
                redirect_stdout(out):
            result = RUNNER._npm_test("extension", self.folder, {})
        return result, out.getvalue(), run

    def test_skips_without_node_modules(self):
        """Exit 0, a SKIPPED line naming node_modules, nothing started."""
        code, out, run = self.run_suite("npm")
        self.assertEqual(code, 0)
        self.assertIn("SKIPPED, no node_modules", out)
        run.assert_not_called()

    def test_skips_without_npm(self):
        """Installed packages but no npm on PATH is also a skip."""
        (self.folder / "node_modules").mkdir()
        code, out, run = self.run_suite(None)
        self.assertEqual(code, 0)
        self.assertIn("SKIPPED, npm was not found", out)
        run.assert_not_called()

    def test_runs_npm_test_and_returns_its_code(self):
        """``npm test`` runs in the folder; a failure is passed through."""
        (self.folder / "node_modules").mkdir()
        code, _out, run = self.run_suite("npm-path", code=1)
        self.assertEqual(code, 1)
        self.assertEqual(run.call_args.args[0], ["npm-path", "test"])
        self.assertEqual(run.call_args.kwargs["cwd"], str(self.folder))

    def test_skip_is_recorded_for_the_summaries(self):
        """A skip fills the caller's list and the build's notes file, so no summary says plain PASS."""
        notes = self.folder / "notes.txt"
        skipped: list[str] = []
        with mock.patch.dict(RUNNER.os.environ, {"SAROPA_BUILD_NOTES": str(notes)}), \
                mock.patch.object(RUNNER.subprocess, "run") as run, redirect_stdout(io.StringIO()):
            self.assertEqual(RUNNER._npm_test("extension", self.folder, {}, skipped), 0)
        run.assert_not_called()
        self.assertEqual(skipped, ["no node_modules"])
        self.assertEqual(notes.read_text(encoding="utf-8"), "skipped suite extension: no node_modules\n")

    def test_summary_names_failed_and_skipped_suites(self):
        """The closing summary lists every suite and names the failed ones; a skip is never PASS."""
        out = io.StringIO()
        with redirect_stdout(out):
            RUNNER._summary([("hub", "PASS", 1.0), ("i18n", "FAIL", 2.0),
                             ("extension", "SKIPPED (no node_modules)", 0.0)], 3.0)
        text = out.getvalue()
        self.assertIn("FAILED suite(s): i18n", text)
        self.assertIn("SKIPPED (no node_modules)", text)
        out = io.StringIO()
        with redirect_stdout(out):
            RUNNER._summary([("hub", "PASS", 1.0), ("extension", "SKIPPED (no node_modules)", 0.0)], 1.0)
        self.assertIn("passed with SKIPPED suite(s): extension", out.getvalue())
        self.assertNotIn("every suite passed", out.getvalue())

    def test_suite_points_at_the_extension_package(self):
        """The table's folder is the one holding package.json."""
        self.assertIn("extension", RUNNER.NPM)
        self.assertTrue((RUNNER.SUITES["extension"] / "package.json").is_file())


if __name__ == "__main__":
    unittest.main()
