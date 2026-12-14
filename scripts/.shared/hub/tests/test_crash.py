"""The top-level crash handler (``hub.crash``): cause line, JSON envelope, exit code, error log, swallowed errors.

Every failure is a stand-in exception; no model, server, download or translation is touched, and the owner
go-ahead variable is never set. Logs go to the isolated temporary folder (``_isolation``).
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import log_layout  # noqa: E402
from hub import causes, crash  # noqa: E402


def _boom() -> int:
    """An action that crashes the way an unguarded command would."""
    raise TypeError("boom 'x'")


class RunGuardedTests(unittest.TestCase):
    """What a person, a screen and a --json caller each get from an uncaught exception."""

    def setUp(self):
        """Each test gets its own log folder so the error log holds only its own entries."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {log_layout.LOG_DIR_ENV: self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_crash(self, argv, progress=True):
        """Run the crashing action; return (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        env = {causes.PROGRESS_ENV: causes.PROGRESS_MODE} if progress else {}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            if not progress:
                os.environ.pop(causes.PROGRESS_ENV, None)
            code = crash.run_guarded(_boom, argv, command="demo")
        return code, out.getvalue(), err.getvalue()

    def test_exit_code_is_distinct(self):
        """A crash exits 70: not 0, not a command's own 1, not usage 2, not an interrupt 130."""
        code, _, _ = self.run_crash(["demo"])
        self.assertEqual(code, crash.EXIT_CRASH)
        self.assertNotIn(code, (0, 1, 2, 130))

    def test_cause_line_has_plain_words_and_no_traceback(self):
        """The saropa-cause line carries what/why/todo and the log path; no traceback text reaches it."""
        _, _, err = self.run_crash(["demo"])
        line = next(ln for ln in err.splitlines() if ln.startswith(causes.CAUSE_PREFIX))
        record = json.loads(line[len(causes.CAUSE_PREFIX):])
        self.assertEqual(record["code"], causes.UNKNOWN)
        for field in ("what", "why", "todo", "log", "detail"):
            self.assertTrue(record[field], field)
        self.assertIn("TypeError", record["detail"])
        self.assertNotIn("Traceback", line)
        self.assertNotIn("File \"", line)

    def test_console_gets_a_sentence_not_a_traceback(self):
        """Without SAROPA_PROGRESS=json there is no machine line, only the plain sentence and the log path."""
        _, _, err = self.run_crash(["demo"], progress=False)
        self.assertNotIn(causes.CAUSE_PREFIX, err)
        self.assertNotIn("Traceback", err)
        self.assertIn("stopped before it finished", err)

    def test_traceback_is_appended_to_the_error_log(self):
        """The full traceback goes to errors.log with the command named."""
        self.run_crash(["demo"])
        text = (Path(self.tmp.name) / crash.ERRORS_LOG).read_text("utf-8")
        self.assertIn("Traceback", text)
        self.assertIn("TypeError", text)
        self.assertIn("uncaught in command 'demo'", text)

    def test_json_command_gets_the_envelope_on_stdout(self):
        """--json: stdout is one JSON document with the stable shape."""
        code, out, _ = self.run_crash(["demo", "--json"])
        doc = json.loads(out)
        self.assertEqual(set(doc), {"ok", "v", "cause", "detail", "log", "exit_code"})
        self.assertIs(doc["ok"], False)
        self.assertEqual(doc["exit_code"], code)
        self.assertEqual(set(doc["cause"]), {"code", "what", "why", "todo"})
        self.assertTrue(Path(doc["log"]).is_file())
        self.assertNotIn("Traceback", json.dumps(doc))

    def test_format_json_also_counts(self):
        """--format json (two words) asks for the document too."""
        self.assertTrue(crash.wants_json(["levels", "--format", "json"]))
        self.assertTrue(crash.wants_json(["levels", "--format=json"]))
        self.assertFalse(crash.wants_json(["levels", "--format", "text"]))

    def test_plain_command_prints_nothing_on_stdout(self):
        """Without --json stdout stays empty, so a pipe never receives a half document."""
        _, out, _ = self.run_crash(["demo"])
        self.assertEqual(out, "")

    def test_known_cause_gets_its_own_words(self):
        """A classified error (a missing file) names its code and its plain reason."""
        def missing() -> int:
            raise FileNotFoundError(2, "No such file", "l10n/app_de.arb")

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            crash.run_guarded(missing, ["x", "--json"], command="x")
        doc = json.loads(out.getvalue())
        self.assertEqual(doc["cause"]["code"], "file_missing")
        self.assertIn("does not exist", doc["cause"]["why"])

    def test_unwritable_log_keeps_the_traceback_on_stderr(self):
        """When errors.log cannot be written the traceback is not lost and the envelope says log: null."""
        blocker = Path(self.tmp.name) / "blocker"
        blocker.write_text("a file where the reports folder should be")
        with mock.patch.dict(os.environ, {log_layout.LOG_DIR_ENV: str(blocker)}):
            code, out, err = self.run_crash(["demo", "--json"])
        self.assertEqual(code, crash.EXIT_CRASH)
        self.assertIsNone(json.loads(out)["log"])
        self.assertIn("Traceback", err)

    def test_system_exit_and_interrupt_are_not_crashes(self):
        """A command's own exit passes through; Ctrl+C is a stop (130), not a logged crash."""
        def leave() -> int:
            raise SystemExit(2)

        def stop() -> int:
            raise KeyboardInterrupt

        with self.assertRaises(SystemExit) as caught:
            crash.run_guarded(leave, [])
        self.assertEqual(caught.exception.code, 2)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(crash.run_guarded(stop, []), 130)
        self.assertFalse((Path(self.tmp.name) / crash.ERRORS_LOG).exists())

    def test_a_clean_command_returns_its_own_code(self):
        """No exception: the command's return value is the exit code, unchanged."""
        self.assertEqual(crash.run_guarded(lambda: 3, []), 3)


class SwallowedRegressionTests(unittest.TestCase):
    """A best-effort block that survives an error now leaves a record (it used to be a bare ``pass``)."""

    def setUp(self):
        """A private log folder per test."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {log_layout.LOG_DIR_ENV: self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_note_records_context_and_never_raises(self):
        """note() writes the where and the traceback, and returns normally."""
        try:
            raise OSError("registry unreadable")
        except OSError as exc:
            crash.note("unit test site", exc)
        text = (Path(self.tmp.name) / crash.ERRORS_LOG).read_text("utf-8")
        self.assertIn("swallowed in unit test site", text)
        self.assertIn("registry unreadable", text)

    def test_digest_failure_still_reads_unknown_but_is_recorded(self):
        """jobs._known_digest keeps returning None for a dead server, and the failure is now on record."""
        from hub.translate import jobs  # noqa: PLC0415

        with mock.patch.object(jobs, "_digest", side_effect=ConnectionError("server gone")):
            self.assertIsNone(jobs._known_digest(object(), "m1"))
        text = (Path(self.tmp.name) / crash.ERRORS_LOG).read_text("utf-8")
        self.assertIn("jobs._known_digest for model m1", text)
        self.assertIn("server gone", text)

    def test_hub_registry_failure_in_logs_view_is_recorded(self):
        """The log listing keeps the hub's own logs when the registry read fails, and records why."""
        from daemon import logs_view  # noqa: PLC0415

        with mock.patch("hub.settings.registry.load", side_effect=OSError("registry locked")):
            found = logs_view.folders(self.tmp.name)
        # The hub's own folders are still listed, and the registry failure is on record.
        self.assertIn(log_layout.hub_reports(), found)
        self.assertIn("registry locked", (Path(self.tmp.name) / crash.ERRORS_LOG).read_text("utf-8"))


class DaemonEnvelopeTests(unittest.TestCase):
    """The helper's HTTP error envelope carries a plain cause and logs the traceback."""

    def test_unexpected_failure_has_cause_reference_and_log(self):
        """A handler error answers 500 with error.cause (what/why/todo/reference/log) and writes errors.log."""
        from daemon import api, server  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {log_layout.LOG_DIR_ENV: tmp}):
            session = server.Session(mock.Mock(), token="tok-1")
            app = server.App(object(), session, 47123)
            host = "127.0.0.1:47123"
            with mock.patch.object(server.App, "_route", side_effect=KeyError("handler_bug")):
                resp = app.handle(server.Request("GET", "/api/status", {"host": host, api.TOKEN_HEADER.lower(): "tok-1"}))
            self.assertEqual(resp.status, 500)
            error = json.loads(resp.body)["error"]
            cause = error["cause"]
            for field in ("what", "why", "todo", "reference", "log"):
                self.assertTrue(cause[field], field)
            self.assertIn(cause["reference"], error["problems"][0])
            self.assertNotIn("Traceback", json.dumps(error))
            self.assertIn("handler_bug", (Path(tmp) / crash.ERRORS_LOG).read_text("utf-8"))

    def test_envelope_without_cause_keeps_its_old_shape(self):
        """A plain refusal still has exactly code and problems."""
        from daemon import api  # noqa: PLC0415

        self.assertEqual(api.error("k", api.ERR_INVALID, ["x"])["error"], {"code": "invalid", "problems": ["x"]})


if __name__ == "__main__":
    unittest.main()
