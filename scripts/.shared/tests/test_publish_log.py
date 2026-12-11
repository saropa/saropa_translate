"""Tests for the publish log and the quiet test progress (``scripts/.shared/publish_log.py``).

Children are tiny temporary suites (one Python, one node when node is on PATH);
no build, npm, git or upload runs, and every log goes to a temporary folder.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), though nothing here touches a cache.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import contextlib  # noqa: E402
import importlib.util  # noqa: E402
import io  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from datetime import datetime  # noqa: E402
from unittest import mock  # noqa: E402

SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SHARED))
import publish_console as console  # noqa: E402
import publish_flow as flow  # noqa: E402
import publish_log  # noqa: E402

# Load the runner by path: commands/ is not an importable package.
_SPEC = importlib.util.spec_from_file_location("cmd_test_for_publish_log", SHARED / "commands" / "cmd_test.py")
RUNNER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(RUNNER)

# A fake token; not a real credential.
TOKEN = "tok-abcdefgh12345678"  # secret-guard: allow

# One of each outcome, plus output on stdout that must stay off the terminal.
SUITE = '''import unittest

class T(unittest.TestCase):
    def test_pass(self):
        print("NOISE-FROM-A-TEST", end="")

    def test_fail(self):
        self.fail("boom")

    @unittest.skip("not here")
    def test_skip(self):
        pass
'''


def _temp(case: unittest.TestCase) -> Path:
    """A temporary folder removed after the test."""
    folder = tempfile.TemporaryDirectory(prefix="publish_log_")
    case.addCleanup(folder.cleanup)
    return Path(folder.name)


class SessionTests(unittest.TestCase):
    """The log file: its name, its content and what is masked."""

    def test_name_is_dated_and_never_reused(self):
        """<root>/<date>/<date_time>_publish.log; a second run in the same second gets a number."""
        root = _temp(self)
        now = datetime(2026, 12, 1, 14, 5, 9)
        first = publish_log.new_log_path(root, now)
        self.assertEqual(first, root / "20261201" / "20261201_140509_publish.log")
        first.parent.mkdir()
        first.touch()
        self.assertEqual(publish_log.new_log_path(root, now).name, "20261201_140509_publish_2.log")

    def test_output_is_logged_masked_and_uncolored(self):
        """Prints and errors reach the file; token values and color codes do not; timer redraws are left out."""
        root, shown = _temp(self), io.StringIO()
        with mock.patch.object(publish_log, "logs_root", return_value=root), \
                mock.patch.dict(os.environ, {"VSCE_PAT": TOKEN, "SOME_SERVICE_API_KEY": "key-0987654321"}), \
                contextlib.redirect_stdout(shown), contextlib.redirect_stderr(io.StringIO()):
            with publish_log.session(flow.redact, "publish.py test") as log:
                print(f"\x1b[32mgreen\x1b[0m {TOKEN} key-0987654321 https://me:pw123456@example.com/x")
                print("an error line", file=sys.stderr)
                sys.stdout.write("\r  ... running 3s")
                self.assertIs(publish_log.active(), log)
        self.assertIsNone(publish_log.active())
        text = log.path.read_text(encoding="utf-8")
        self.assertIn("green *** *** https://***@example.com/x", text)
        self.assertIn("an error line", text)
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("running 3s", text)
        self.assertIn(str(log.path), shown.getvalue())

    def test_a_crash_is_recorded(self):
        """A traceback is printed after the streams are restored, so the session writes it itself."""
        root = _temp(self)
        with mock.patch.object(publish_log, "logs_root", return_value=root), _quiet():
            with self.assertRaises(RuntimeError):
                with publish_log.session(flow.redact, "t") as log:
                    raise RuntimeError("went wrong")
        self.assertIn("RuntimeError: went wrong", log.path.read_text(encoding="utf-8"))

    def test_no_log_folder_still_runs(self):
        """An unwritable reports folder warns and runs unlogged."""
        blocker = _temp(self) / "file"
        blocker.touch()
        out = io.StringIO()
        with mock.patch.object(publish_log, "logs_root", return_value=blocker), contextlib.redirect_stdout(out):
            with publish_log.session(flow.redact, "t") as log:
                self.assertIsNone(log)
        self.assertIn("no log file could be made", out.getvalue())

    def test_reports_folder_is_ignored_by_git(self):
        """The log must not trip the clean-tree check."""
        ignored = (flow.REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("reports/", ignored)


def _quiet():
    """Swallow printed output."""
    return contextlib.redirect_stdout(io.StringIO())


class QuietBuildTests(unittest.TestCase):
    """The child side (cmd_test with events) read by the publish side (BuildView)."""

    def run_view(self, suite: str, tty: bool = False):
        """Run *suite* through the quiet runner; returns (view, terminal text, log text, exit code)."""
        root = _temp(self)
        folder = root / "suite"
        folder.mkdir()
        (folder / "test_x.py").write_text(suite, encoding="utf-8")
        log = publish_log.PublishLog(root / "run.log", flow.redact)
        self.addCleanup(log.close)
        terminal = io.StringIO()
        terminal.isatty = lambda: tty  # type: ignore[method-assign]
        view = publish_log.BuildView(log, terminal)
        sent = io.StringIO()
        with mock.patch.dict(RUNNER.SUITES, {"tooling": folder}), \
                contextlib.redirect_stdout(publish_log.RawStream(sent)):
            code = RUNNER._run_suites(["tooling"], sent)
        for line in sent.getvalue().splitlines():
            view.line(line)
        view.finish(code == 0)
        log.close()
        return view, terminal.getvalue(), log.path.read_text(encoding="utf-8"), code

    def test_failure_names_the_test_and_the_log(self):
        """No report on the terminal; counts, the failed name and the log path; everything in the log."""
        view, terminal, logged, code = self.run_view(SUITE)
        self.assertEqual(code, 1)
        tally = view.tally
        self.assertEqual((tally.total, tally.done, tally.passed, tally.failed, tally.skipped), (3, 3, 1, 1, 1))
        self.assertIn("3 of 3 (100%)", terminal)
        self.assertIn("1 passed, 1 failed, 1 skipped", terminal)
        self.assertIn("failed: tooling: test_x.T.test_fail", terminal)
        self.assertIn(str(view.log.path), terminal)
        for report_only in ("NOISE-FROM-A-TEST", "Traceback", "[test] suite", "AssertionError"):
            self.assertNotIn(report_only, terminal)
            self.assertIn(report_only, logged)
        # No marker characters reach either place.
        self.assertNotIn("\x02", terminal + logged)
        # Without a terminal nothing is redrawn in place.
        self.assertNotIn("\r", terminal)

    def test_pass_with_a_skip_says_so(self):
        """A skipped test is never summarized as a plain pass."""
        suite = SUITE.replace('self.fail("boom")', "pass")
        view, terminal, _logged, code = self.run_view(suite, tty=True)
        self.assertEqual(code, 0)
        self.assertEqual(view.tally.skip_note(), "1 test(s) SKIPPED")
        self.assertIn("\r", terminal)
        self.assertNotIn("full log", terminal)

    def test_broken_suite_without_a_failed_test_shows_the_last_lines(self):
        """A process that dies names no test, so its last output is shown."""
        view, terminal, _logged, code = self.run_view("import os\nprint('LAST-WORDS', flush=True)\nos._exit(3)\n")
        self.assertNotEqual(code, 0)
        self.assertIn("without a failed test", terminal)
        self.assertIn("LAST-WORDS", terminal)

    def test_a_hung_test_is_stopped_and_named(self):
        """A test past the per-test limit ends its child; the run fails naming that test.

        Fix: a hub test waited on input() from the inherited console and a publish
        sat at the same count for twenty minutes.
        """
        hang = "import time, unittest\n\nclass T(unittest.TestCase):\n    def test_hang(self):\n        time.sleep(60)\n"
        with mock.patch.dict(os.environ, {"SAROPA_TEST_TIMEOUT": "2"}):
            view, terminal, logged, code = self.run_view(hang)
        self.assertNotEqual(code, 0)
        self.assertIn("test_x.T.test_hang: ran longer than 2s and was stopped (a hang)", terminal)
        self.assertIn("TIMEOUT: test_x.T.test_hang", logged)

    def test_estimated_total_stops_below_100_until_the_end(self):
        """An estimate that is too low never shows 100% early; the end shows the real count."""
        log = publish_log.PublishLog(_temp(self) / "run.log", flow.redact)
        self.addCleanup(log.close)
        terminal = io.StringIO()
        view = publish_log.BuildView(log, terminal)
        view.line(publish_log.EVENT + '{"kind": "plan", "total": 1, "estimate": true}')
        for _ in range(2):
            view.line(publish_log.EVENT + '{"kind": "test", "name": "a", "outcome": "pass"}')
        self.assertIn("1 of ~1 (99%)", terminal.getvalue())
        self.assertNotIn("100%", terminal.getvalue())
        view.finish(True)
        self.assertIn("2 of 2 (100%)", terminal.getvalue())

    def test_skipped_suite_is_an_event(self):
        """A suite that cannot run reaches the publish as SKIPPED with its reason."""
        sent = io.StringIO()
        with _quiet():
            self.assertIsNone(RUNNER._npm_unit("extension", _temp(self), {}, [], sent))
        log = publish_log.PublishLog(_temp(self) / "run.log", flow.redact)
        self.addCleanup(log.close)
        terminal = io.StringIO()
        view = publish_log.BuildView(log, terminal)
        for line in sent.getvalue().splitlines():
            view.line(line)
        view.finish(True)
        self.assertIn("SKIPPED suite extension: no node_modules", terminal.getvalue())
        self.assertEqual(view.tally.skip_note(), "SKIPPED suite(s): extension (no node_modules)")

    def test_direct_run_is_unchanged(self):
        """Without the publish switch the runner is plain unittest and emits no marker."""
        with mock.patch.dict(os.environ, {publish_log.QUIET_ENV: ""}), \
                mock.patch.object(RUNNER, "_run_suites", return_value=0) as run, \
                mock.patch.object(RUNNER.test_select, "for_repo", return_value="chosen"):
            RUNNER.main(["tooling"])
        # A real run reads the pass record and runs the selected files; nothing forces more unless asked.
        run.assert_called_once_with(["tooling"], None, remember=True, force=False, chosen="chosen")

    def test_step_status_carries_the_skip(self):
        """The step, the summary and the verdict all name what was skipped."""
        run = console.Run(flow.STEPS)
        run.notes["package"] = "SKIPPED suite(s): extension (no node_modules)"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            run.step("package", lambda: [])
            run.summary("PASSED", True, dry_run=True)
        self.assertEqual(run.status["package"], "PASS, SKIPPED suite(s): extension (no node_modules)")
        self.assertIn("PASSED at", out.getvalue())
        self.assertIn("with skips - package: SKIPPED suite(s): extension", out.getvalue())

    def test_build_gets_no_release_token(self):
        """The piped build runs quiet and without the release tokens."""
        log = mock.Mock(path=Path("x.log"))
        log.redact = str
        with mock.patch.object(publish_log, "active", return_value=log), \
                mock.patch.dict(os.environ, {"VSCE_PAT": TOKEN, "OVSX_PAT": TOKEN}), \
                mock.patch.object(publish_log, "pump", return_value=0) as pump, _quiet():
            self.assertTrue(flow.run_build("full"))
        env = pump.call_args.args[2]
        self.assertEqual(env[publish_log.QUIET_ENV], "1")
        self.assertNotIn("VSCE_PAT", env)
        self.assertNotIn("OVSX_PAT", env)


@unittest.skipUnless(shutil.which("node"), "node is not on PATH")
class NodeReporterTests(unittest.TestCase):
    """The node reporter against the installed node."""

    def test_events_match_the_run(self):
        """Tests are counted by outcome; a describe block is not a test."""
        folder = _temp(self)
        (folder / "a.test.js").write_text(
            "const { describe, it } = require('node:test');\n"
            "describe('group', () => {\n"
            "  it('good', () => {});\n"
            "  it('bad', () => { throw new Error('x'); });\n"
            "  it.skip('later', () => {});\n"
            "});\n", encoding="utf-8")
        shown = subprocess.run([shutil.which("node"), "--test", "a.test.js"], cwd=str(folder),
                               env=publish_log.node_env(dict(os.environ)), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", check=False)
        log = publish_log.PublishLog(folder / "run.log", flow.redact)
        self.addCleanup(log.close)
        view = publish_log.BuildView(log, io.StringIO())
        for line in shown.stdout.splitlines():
            view.line(line if line.startswith(publish_log.EVENT) else publish_log.RAW + line)
        tally = view.tally
        self.assertEqual((tally.passed, tally.failed, tally.skipped), (1, 1, 1), shown.stdout + shown.stderr)
        self.assertEqual(tally.failures, [": bad"])

    def test_marker_matches(self):
        """The reporter's copy of the marker equals publish_log's."""
        text = (SHARED / "node_progress_reporter.mjs").read_text(encoding="utf-8")
        self.assertIn(r'const EVENT = "\x02@event@";', text)
        self.assertEqual(publish_log.EVENT, "\x02@event@")


if __name__ == "__main__":
    unittest.main()
