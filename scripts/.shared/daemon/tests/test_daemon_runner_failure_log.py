"""What a failed helper child leaves in its job log: pid, cwd, exit code, duration, last step, last lines, throttled ticks.

Why: a failed download or trial left only the child's raw output (one 6.8 MB log of progress ticks) with no exit code,
child pid, duration or last step, so a failure could not be debugged from the log. A fake process stands in for the
child: no model, server, download or translation runs, and the owner go-ahead is never set here.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests"), str(Path(__file__).resolve().parent)]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402

from daemon import runner  # noqa: E402
from daemon import status as st  # noqa: E402
from test_daemon_runner import FakeProcess, Rig, progress  # noqa: E402


class FailureLogTests(unittest.TestCase):
    """The footer a failed child's log gets, and the quiet log of a good one."""

    def test_a_failed_child_closes_its_log_with_the_facts_needed_to_debug_it(self):
        """Exit code, command, cwd, child pid, last progress step and last output lines are in the log."""
        rig = Rig(self, code=2, lines=[progress(done=3, total=9, item="de"), "usage: x\n", "error: unrecognized arguments: --bad\n"])
        outcome = rig.run(rig.add())
        self.assertEqual(outcome.state, st.FAILED)
        text = "\n".join(rig.lines)
        self.assertIn("child started: pid 4242", text)
        self.assertIn("FAILED: exit code 2 after", text)
        self.assertIn("command: ", text)
        self.assertIn("cwd: ", text)
        self.assertIn("child pid: 4242", text)
        self.assertIn("last progress step: translate, 3 of 9, de", text)
        self.assertIn("error: unrecognized arguments: --bad", text.split("FAILED:")[1])

    def test_a_good_child_gets_no_failure_block(self):
        """Success writes the pid line only; the failure block is for failures."""
        rig = Rig(self, code=0, lines=["fine\n"])
        rig.run(rig.add())
        self.assertNotIn("FAILED:", "\n".join(rig.lines))

    def test_a_signal_death_is_named(self):
        """A negative code (killed by a signal) is written with the signal's name, not as a bare number."""
        reading = runner.Reading()
        lines = runner.failure_summary(["a.py"], Path("/x"), 7, -15, 1.5, reading, 0)
        self.assertIn("signal SIGTERM", lines[0])
        self.assertIn("the child printed no plain output", "\n".join(lines))

    def test_the_tail_keeps_twenty_lines(self):
        """The last ~20 plain lines are kept (it was 10)."""
        rig = Rig(self, code=1, lines=[f"line {n}\n" for n in range(40)])
        text = "\n".join(rig.lines) if rig.run(rig.add()) else ""
        self.assertIn("last 20 output lines", text)
        self.assertIn("line 39", text)
        self.assertNotIn("    line 19", text)


class ProgressThrottleTests(unittest.TestCase):
    """Progress ticks are kept at most every few seconds and counted, so a download log stays readable."""

    def test_ticks_inside_the_gap_are_dropped_and_counted(self):
        now = [0.0]
        throttle = runner.ProgressThrottle(seconds=2.0, clock=lambda: now[0])
        tick = runner.parse_line(progress(done=1, total=9))
        kept = []
        for _ in range(5):
            kept.append(throttle.keep("x", tick))
            now[0] += 0.5
        # t=0 kept, t=0.5..1.5 dropped, t=2.0 kept.
        self.assertEqual(kept, [True, False, False, False, True])
        self.assertEqual(throttle.skipped, 3)

    def test_plain_lines_and_event_records(self):
        """Plain lines always pass; the printed progress event record is throttled like the machine line."""
        throttle = runner.ProgressThrottle(seconds=60.0, clock=lambda: 1.0)
        self.assertTrue(throttle.keep("hello", None))
        self.assertTrue(throttle.keep('{"event": "progress", "done": 1}', None))
        self.assertFalse(throttle.keep('{"event": "progress", "done": 2}', None))
        self.assertTrue(throttle.keep("hello again", None))

    def test_a_download_log_is_short(self):
        """Thousands of ticks in one run write a handful of log lines, plus the count that was left out."""
        rig = Rig(self, code=0, lines=[progress(done=n, total=5000) for n in range(5000)])
        rig.run(rig.add())
        self.assertLess(len(rig.lines), 40)
        self.assertIn("progress lines left out of this log:", "\n".join(rig.lines))


if __name__ == "__main__":
    unittest.main()
