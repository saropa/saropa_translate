"""Tests for ``machine_load``: the "why this test run is slow" report.

The process list, command line lookup and wait are faked, so no result depends
on what else the PC is doing; one test reads the real list to check the Windows
calls. Nothing here starts, stops or closes a process.
"""
from __future__ import annotations

import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SHARED = Path(__file__).resolve().parents[1]
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

import machine_load  # noqa: E402 - needs the path entry above
import publish_console  # noqa: E402
import publish_log  # noqa: E402

GB = machine_load.GB
ME = os.getpid()


def proc(pid, name, memory=0.0, cpu=0.0, parent=0, started=100.0):
    """A fake process; *memory* is in GB."""
    return machine_load.Proc(pid, parent, name, int(memory * GB), cpu, started)


def sample(cpu_seconds: float):
    """This run (under Code.exe), Firefox, and a stray Python that has used *cpu_seconds*."""
    return [proc(10, "Code.exe", memory=30, started=1.0),
            proc(ME, "python.exe", memory=1, cpu=cpu_seconds, parent=10, started=2.0),
            proc(20, "firefox.exe", memory=10),
            proc(21, "firefox.exe", memory=9.7),
            proc(30, "python.exe", memory=0.1, cpu=cpu_seconds)]


def assess(units, workers, free, spent=0.0, probe=None):
    """``assess`` over the fake PC with 17 cores; the stray process burns *spent* CPU seconds."""
    samples = iter([sample(0.0), sample(spent)])
    with mock.patch.object(machine_load.os, "cpu_count", return_value=17):
        return machine_load.assess(units, workers, free, probe=probe or (lambda: next(samples)),
                                   commands=lambda pids: {30: "python.exe -"}, sleep=lambda _s: None)


def text(report) -> str:
    """The report's lines as one string."""
    return "\n".join(line for _color, line in report.lines)


class AssessTests(unittest.TestCase):
    """What is printed for each state of the PC."""

    def test_nothing_wrong_is_one_neutral_line(self):
        """Full workers and no busy process: one line, no color, nothing to repeat."""
        report = assess(100, 17, 32.0)
        self.assertEqual(report.lines, [("", "[test] speed: 17 of 17 workers; "
                                             "no other process is using a full CPU core")])
        self.assertEqual(report.summary, "")

    def test_low_memory_names_the_holder_and_the_fix(self):
        """The reason, the holders and the program to close; the editor running this is not suggested."""
        report = assess(100, 1, 0.4)
        shown = text(report)
        self.assertIn("1 of 17 workers: only 0.4 GB RAM free, 7.1 GB is needed for all 17", shown)
        self.assertIn("top memory: firefox.exe 19.7 GB", shown)
        self.assertIn("fix: Close firefox.exe to free about 19.7 GB", shown)
        self.assertNotIn("Close Code.exe", shown)
        self.assertIn("Close firefox.exe", report.summary)

    def test_busy_process_gets_the_stop_command(self):
        """A stray process on a full core is named with its command line; this run's own is not."""
        shown = text(assess(100, 17, 32.0, spent=1.0))
        self.assertIn("python.exe (PID 30, started ", shown)
        self.assertIn("is using a full CPU core: python.exe -", shown)
        self.assertIn("Stop-Process -Id 30", shown)
        self.assertNotIn(f"Stop-Process -Id {ME}", shown)

    def test_owner_cap_has_its_own_fix(self):
        """Enough memory but fewer workers: the environment cap is named with the command to remove it."""
        report = assess(100, 2, 32.0)
        self.assertIn("Remove-Item Env:SAROPA_TEST_WORKERS", text(report))
        self.assertIn("SAROPA_TEST_WORKERS", report.summary)

    def test_few_files_is_not_a_slow_run(self):
        """Three files on three workers is the maximum, whatever the cores."""
        self.assertEqual(assess(3, 3, 32.0).summary, "")

    def test_a_failing_probe_still_reports_the_workers_and_a_fix(self):
        """No process list: no crash, the reason stays and the fix is general."""
        def broken():
            raise OSError("no access")

        report = assess(100, 1, 0.4, probe=broken)
        self.assertIn("Close other programs to free 6.7 GB", text(report))

    @unittest.skipUnless(os.name == "nt", "Windows process calls")
    def test_the_real_process_list_includes_this_process(self):
        """The ctypes calls read this process's name, memory and start time."""
        mine = next(p for p in machine_load.processes() if p.pid == ME)
        self.assertIn("python", mine.name.lower())
        self.assertGreater(mine.memory, 0)
        self.assertGreater(mine.started, 0)


class RepeatedAfterTheRunTests(unittest.TestCase):
    """The reason reaches the publish's test result and its final summary."""

    def test_build_view_keeps_the_slow_reason(self):
        """A ``slow`` event is shown again under the test result."""
        log = mock.Mock(redact=lambda value: value)
        out = io.StringIO()
        view = publish_log.BuildView(log, console=out)
        sent = io.StringIO()
        publish_log.emit("plan", sent, total=1)
        publish_log.emit("slow", sent, reason="slow run, 1 of 17 workers")
        for line in sent.getvalue().splitlines():
            view.line(line)
        view.finish(True)
        self.assertIn("slow run, 1 of 17 workers", out.getvalue())

    def test_publish_summary_repeats_it(self):
        """The final summary lists the reason under the step's name."""
        run = publish_console.Run(("tests",))
        run.slow["tests"] = "slow run, 1 of 17 workers"
        out = io.StringIO()
        with redirect_stdout(out):
            run.summary("TESTS PASSED", True, dry_run=False)
        self.assertIn("tests: slow run, 1 of 17 workers", out.getvalue())


if __name__ == "__main__":
    unittest.main()
