"""Every command typed in a terminal leaves a log and ends with its path (logging audit, item 6).

Why: a terminal run of ``bench_run`` or ``engines make-default`` left no log of its own. ``entry_log.run_logged``
copies what a command prints into a dated log, closes it with the exit code and prints ``Log: <path>`` last, on
stderr so stdout stays exactly what the command printed. Every folder is temporary; the commands are fakes that
print and return.
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401 - first: temp cache, settings and log folders
sys.path.insert(0, str(SHARED))
import entry_log  # noqa: E402
import log_layout  # noqa: E402


class RunLoggedTests(unittest.TestCase):
    """The log, its footer, the last line and the cases that get none."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.reports = Path(self._tmp.name)

    def run_cmd(self, run, name="bench_run", args=None, environ=None):
        """Run through ``run_logged``; returns (code or the SystemExit, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = entry_log.run_logged(name, args or [], run, reports=self.reports, environ=environ or {})
            except SystemExit as exc:
                code = exc
        return code, out.getvalue(), err.getvalue()

    def only_log(self) -> Path:
        found = log_layout.find_logs([self.reports])
        self.assertEqual(len(found), 1)
        return found[0]

    def test_output_is_copied_and_the_path_is_the_last_line_on_stderr(self):
        def run():
            print("[bench] 1 of 3")
            print("a warning", file=sys.stderr)
            return 0

        code, out, err = self.run_cmd(run)
        self.assertEqual((code, out), (0, "[bench] 1 of 3\n"))
        path = self.only_log()
        self.assertEqual(err.splitlines()[-1], f"Log: {path}")
        text = path.read_text(encoding="utf-8")
        self.assertIn("[bench] 1 of 3", text)
        self.assertIn("a warning", text)
        self.assertEqual(log_layout.describe(path)["outcome"], "done")

    def test_a_failing_exit_code_is_recorded(self):
        code, _out, err = self.run_cmd(lambda: 3)
        self.assertEqual(code, 3)
        self.assertEqual(log_layout.describe(self.only_log())["outcome"], "failed")
        self.assertTrue(err.splitlines()[-1].startswith("Log: "))

    def test_a_system_exit_is_raised_again_unchanged_and_still_logged(self):
        def run():
            raise SystemExit(2)

        code, _out, err = self.run_cmd(run)
        self.assertIsInstance(code, SystemExit)
        self.assertEqual(code.code, 2)
        self.assertEqual(log_layout.describe(self.only_log())["code"], 2)
        self.assertTrue(err.splitlines()[-1].startswith("Log: "))

    def test_streams_are_restored(self):
        before = (sys.stdout, sys.stderr)
        self.run_cmd(lambda: 0)
        self.assertEqual((sys.stdout, sys.stderr), before)

    def test_the_extension_and_the_helper_children_keep_their_own_logs(self):
        code, _out, err = self.run_cmd(lambda: 0, environ={"SAROPA_PROGRESS": "json"})
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(log_layout.find_logs([self.reports]), [])

    def test_the_helper_itself_opens_its_own_log(self):
        self.assertFalse(entry_log.wanted("daemon", ["serve"], {}))
        self.assertTrue(entry_log.wanted("daemon", ["status"], {}))

    def test_an_unwritable_folder_says_so_and_the_command_still_runs(self):
        blocker = self.reports / "file"
        blocker.write_text("x", encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = entry_log.run_logged("check", [], lambda: 0, reports=blocker / "reports", environ={})
        self.assertEqual(code, 0)
        self.assertIn("No log was written for this run", err.getvalue().splitlines()[-1])


class HumanTimeTests(unittest.TestCase):
    """Lines a person reads use the 12-hour clock; the header and footer stay ISO for machines."""

    def test_run_log_lines_are_twelve_hour_and_the_stamps_stay_iso(self):
        with tempfile.TemporaryDirectory() as folder:
            run_log = log_layout.open_log(Path(folder), "check")
            run_log.line("checking")
            run_log.close(0)
            text = run_log.path.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^\d{1,2}:\d{2}:\d{2} (AM|PM) checking$")
        self.assertRegex(text, r"(?m)^started: \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$")
        self.assertRegex(text, r"(?m)^finished: \d{4}-\d{2}-\d{2}T")

    def test_clock_text(self):
        from datetime import datetime
        self.assertEqual(log_layout.clock_text(datetime(2026, 12, 20, 14, 6, 51)), "2:06:51 PM")
        self.assertEqual(log_layout.clock_text(datetime(2026, 12, 20, 0, 5, 0)), "12:05:00 AM")


class OtherLogsTests(unittest.TestCase):
    """The tool's machine logs are found: records, setup changes, model server logs, errors.log and bench runs."""

    def test_find_other_logs_and_the_dashboard_listing(self):
        from daemon import logs_view
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data, old = root / "data", root / "old"
            reports = data / "reports"
            files = {data / "logs" / "daemon-2026-12-20.jsonl": "{}\n", data / "logs" / "setup_fixes.jsonl": "{}\n",
                     old / "logs" / "x_llama.cpp-llama-server.log": "up\n", reports / "errors.log": "boom\n",
                     reports / "round1" / "results.jsonl": "{}\n", reports / "20261220" / "20261220_090000_a.log": "run\n",
                     data / "notes.txt": "no"}
            for path, text in files.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(text.encode("utf-8"))
            found = log_layout.find_other_logs(data, [old], [reports])
            self.assertEqual(sorted(p.name for p in found), ["daemon-2026-12-20.jsonl", "errors.log", "results.jsonl",
                                                             "setup_fixes.jsonl", "x_llama.cpp-llama-server.log"])
            self.assertEqual(sorted(log_layout.kind_of(p) for p in found),
                             ["bench", "daemon", "engine", "errors", "setup"])
            rows = logs_view.listing([reports], others=found)
            self.assertEqual(len(rows), 6)
            bench = next(r for r in rows if r.get("kind") == "bench")
            self.assertEqual((bench["what"], bench["outcome"]), ("round1", "unknown"))
            # An id resolves only against the listing that was made: a made-up one answers nothing.
            wanted = next(r["id"] for r in rows if r.get("kind") == "errors")
            self.assertEqual(logs_view.read([reports], wanted, 0, found)["text"], "boom\n")
            self.assertIsNone(logs_view.read([reports], "0" * 16, 0, found))
            self.assertEqual(log_layout.find_other_logs(root / "nothing"), [])


if __name__ == "__main__":
    unittest.main()
