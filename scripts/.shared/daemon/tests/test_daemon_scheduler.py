"""Tests for the scheduler: window, stop-by, keep-awake, sleep and the morning summary (WS11 task 6).

Why: plan 9.4 says an overnight job runs only inside its window, never
continues past stop-by by more than 10 s plus the in-flight string, keeps
the PC awake only while a job runs (D25), resumes after a sleep only if
still inside the window, and writes a morning summary. Every test runs on a
fake clock; nothing sleeps and no Windows call is made.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import json  # noqa: E402
import unittest  # noqa: E402
from datetime import datetime, time, timedelta  # noqa: E402

from daemon import admission as adm  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import scheduler as sch  # noqa: E402
from daemon import schema, worker  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import status as st  # noqa: E402

# Monday 2026-11-30 and the days after it, local time (UTC+1).
MON = datetime(2026, 11, 30, tzinfo=env.TZ)


def at(day_offset: int, hh: int, mm: int, ss: int = 0) -> datetime:
    """Local time *day_offset* days after Monday."""
    return MON + timedelta(days=day_offset, hours=hh, minutes=mm, seconds=ss)


class WindowTests(unittest.TestCase):
    """Parsing and the window that crosses midnight."""

    def test_parse(self):
        win = sch.Window.parse("23:30-06:30")
        self.assertEqual((win.start, win.stop), (time(23, 30), time(6, 30)))
        for bad in ("23:30", "24:00-01:00", "10:00-10:00", "9:00-10:00"):
            with self.assertRaises(ValueError, msg=bad):
                sch.Window.parse(bad)
        with self.assertRaises(ValueError):
            sch.Window.parse("01:00-02:00", days=("someday",))

    def test_crossing_midnight(self):
        win = sch.Window.parse("23:30-06:30")
        self.assertIsNone(win.current(at(0, 23, 29, 59)))
        self.assertEqual(win.current(at(0, 23, 30)), (at(0, 23, 30), at(1, 6, 30)))
        self.assertEqual(win.current(at(1, 6, 29, 59)), (at(0, 23, 30), at(1, 6, 30)))
        self.assertIsNone(win.current(at(1, 6, 30)))

    def test_days_belong_to_the_start(self):
        win = sch.Window.parse("23:30-06:30", days=("mon",))
        self.assertIsNotNone(win.current(at(1, 2, 0)))    # Tuesday 02:00 is Monday's window
        self.assertIsNone(win.current(at(1, 23, 45)))     # Tuesday night is not a window day
        self.assertEqual(win.next_open(at(1, 12, 0))[0], at(7, 23, 30))

    def test_same_day_window(self):
        win = sch.Window.parse("01:00-05:00")
        self.assertEqual(win.current(at(0, 3, 0)), (at(0, 1, 0), at(0, 5, 0)))
        self.assertEqual(win.next_open(at(0, 6, 0))[0], at(1, 1, 0))

    def test_defaults(self):
        sched = sch.Schedule.default()
        self.assertEqual(sched.night_cap_hours, 6.0)
        self.assertEqual(sched.window, sch.Window.parse("23:30-06:30"))
        self.assertAlmostEqual(sched.seconds_to_stop(at(1, 6, 0)), 1800.0)
        self.assertIsNone(sched.seconds_to_stop(at(1, 12, 0)))


class NoNightLimitTests(unittest.TestCase):
    """A night cap of 0 is "No limit", not a cap of no hours."""

    def test_zero_never_uses_up_the_night(self):
        class FullNight:
            """A queue whose window was spent translating throughout."""

            def gpu_seconds_between(self, start, end):
                return (end - start).total_seconds()

        job = {"window": "overnight"}
        for hours, left in ((0.0, True), (6.0, False)):
            sched = sch.Schedule(sch.Window.parse("23:30-06:30"), night_cap_hours=hours)
            self.assertEqual(sched.job_window_open(job, at(1, 2, 0), FullNight()), (True, left))


class Rig:
    """A queue, fake signals and the should_yield the daemon would build for one overnight job."""

    def __init__(self, test, start: datetime, window: str = "overnight", **job_kw):
        """Queue one job at *start* on a quiet machine with a covered signal history."""
        self.clock = env.fake_clock(start)
        self.signals = sg.FakeSignals(self.clock)
        self.history = sg.SignalHistory()
        self.jump(start)
        self.queue = q.JobQueue.open(env.temp_dir(test) / "journal.jsonl", self.clock)
        self.schedule = sch.Schedule.default()
        self.job_id = self.queue.add(env.job(self.clock.now(), window=window, **job_kw)).job_id
        self.engine_calls: list[datetime] = []
        self.awake = sch.KeepAwakeGuard(sch.FakeKeepAwake())

    def jump(self, when: datetime) -> None:
        """Move the clock to *when* with six minutes of quiet readings before it.

        After a jump (a sleep, a wait) the timed rules need a covered history
        again, as on the real machine: the daemon polls for 2 to 5 minutes.
        """
        self.clock.set(when - timedelta(minutes=6))
        while self.clock.now() < when:
            self.history.add(self.signals.read())
            self.clock.advance(2)

    def decide(self, running: bool) -> adm.Decision:
        """Admission for the job now (what the daemon computes every poll)."""
        self.history.add(self.signals.read())
        entry = self.queue.get(self.job_id)
        open_, cap_left = self.schedule.job_window_open(entry.job, self.clock.now(), self.queue)
        ctx = adm.Context(owner_ok=not schema.check_owner(entry.job["owner"]), running=running,
                          run_now=entry.run_now, model_loaded=running, in_window=open_,
                          night_cap_left=cap_left, gpu_seconds_today=self.queue.gpu_seconds_on(self.clock.now()),
                          expired=schema.is_expired(entry.job, self.clock.now()))
        return adm.decide(self.history.last(), self.history, ctx)

    def engine(self, seconds: float):
        """A fake engine taking *seconds* per string."""
        def call(job, item):
            self.engine_calls.append(self.clock.now())
            self.clock.advance(seconds)
            return worker.Outcome(worker.OUT_OK, value="x")
        return call

    def run(self, n: int, seconds: float) -> worker.RunResult:
        """Start if admitted, then run with yield checks; keep-awake follows the run."""
        if not self.decide(running=False).admitted:
            return worker.RunResult(self.queue.get(self.job_id).state, self.decide(running=False).reason)
        self.awake.update(True)
        try:
            return worker.run_job(self.queue, self.job_id,
                                  [worker.Item("fr", f"k{i:03d}", "s", f"h{i}", "c") for i in range(n)],
                                  self.engine(seconds), lambda job, loc, vals: {},
                                  lambda: self.decide(running=True).reason)
        finally:
            self.awake.update(False)


class OvernightTests(unittest.TestCase):
    """Window, stop-by, night cap, keep-awake and sleep."""

    def test_overnight_job_waits_for_the_window(self):
        rig = Rig(self, at(0, 22, 0))
        self.assertEqual(rig.decide(running=False).reasons, ("window",))
        rig.jump(at(0, 23, 30))
        self.assertTrue(rig.decide(running=False).admitted)

    def test_idle_and_now_jobs_ignore_the_window(self):
        for window in (schema.WINDOW_IDLE, schema.WINDOW_NOW):
            rig = Rig(self, at(0, 12, 0), window=window)
            self.assertTrue(rig.decide(running=False).admitted, window)

    def test_stop_by_is_never_passed_by_more_than_the_in_flight_string(self):
        rig = Rig(self, at(1, 6, 25))
        result = rig.run(1000, seconds=7.0)
        self.assertEqual((result.state, result.reason), (st.QUEUED, "window"))
        stop = at(1, 6, 30)
        # The last string started before stop-by; it ends at most 7 s (one string) after it.
        self.assertLess(rig.engine_calls[-1], stop)
        self.assertLessEqual((rig.clock.now() - stop).total_seconds(), 10 + 7)
        self.assertEqual(len(rig.engine_calls), 43)   # 300 s / 7 s, rounded up

    def test_night_cap(self):
        rig = Rig(self, at(0, 23, 30), limits={"max_strings": None})
        rig.schedule = sch.Schedule(sch.Window.parse("23:30-06:30"), night_cap_hours=0.01)  # 36 s
        result = rig.run(100, seconds=10.0)
        self.assertEqual(result.reason, "night_cap")
        self.assertEqual(len(rig.engine_calls), 4)

    def test_keep_awake_only_while_running(self):
        rig = Rig(self, at(1, 6, 29))
        backend = rig.awake.backend
        self.assertEqual(backend.calls, [])
        rig.run(100, seconds=5.0)
        self.assertEqual(backend.calls, ["hold", "release"])
        self.assertFalse(backend.held)
        # Outside the window nothing runs, so nothing is held.
        rig.run(100, seconds=5.0)
        self.assertEqual(backend.calls, ["hold", "release"])

    def test_sleep_through_stop_by_does_not_resume(self):
        rig = Rig(self, at(1, 5, 0))
        decision_before = rig.decide(running=False)
        self.assertTrue(decision_before.admitted)
        # The PC sleeps at 05:00 and wakes at 07:15: the window is over.
        rig.jump(at(1, 7, 15))
        self.assertEqual(rig.decide(running=False).reasons, ("window",))
        # Waking at 06:00 instead (still inside) resumes.
        other = Rig(self, at(1, 5, 0))
        other.jump(at(1, 6, 0))
        self.assertTrue(other.decide(running=False).admitted)


class MorningSummaryTests(unittest.TestCase):
    """The summary counts what ran inside the window and renders from the catalog."""

    def test_summary_counts_and_files(self):
        rig = Rig(self, at(0, 23, 30), project="demo", locales=["fr"])
        calls = {"n": 0}

        def engine(job, item):
            calls["n"] += 1
            rig.clock.advance(60)
            # k001 always fails validation: parked after 3 attempts.
            if item.key == "k001":
                return worker.Outcome(worker.OUT_INVALID, finding="placeholder_parity")
            return worker.Outcome(worker.OUT_OK, value="v")

        items = [worker.Item("fr", f"k{i:03d}", "s", f"h{i}", "c") for i in range(5)]
        worker.run_job(rig.queue, rig.job_id, items, engine, lambda job, loc, vals: {k: "protected" for k in vals if k == "k004"},
                       lambda: rig.decide(running=True).reason)
        start, stop = rig.schedule.window.current(at(0, 23, 45))
        summary = sch.morning_summary(rig.queue, start, stop, "queue_empty", estimate_seconds=600)
        self.assertEqual(summary["rows"], [{"project": "demo", "locale": "fr", "done": 3, "parked": 1,
                                            "refused": 1, "findings": 3, "parked_keys": ["k001"]}])
        self.assertEqual(summary["gpu_seconds"], 7 * 60.0)
        folder = env.temp_dir(self) / "nightly"
        md, js = sch.write_summary(folder, summary)
        self.assertEqual(md.name, "2026-11-30.md")
        text = md.read_text(encoding="utf-8")
        self.assertIn("Overnight run 2026-11-30", text)
        self.assertIn("| demo | fr | 3 | 1 | 1 | 3 |", text)
        self.assertIn("`k001`", text)
        self.assertNotIn("daemon.", text)   # every key resolved from the catalog
        self.assertEqual(json.loads(js.read_text(encoding="utf-8")), summary)
        self.assertNotIn(b"\r\n", md.read_bytes())

    def test_empty_window(self):
        rig = Rig(self, at(0, 23, 30))
        start, stop = rig.schedule.window.current(at(0, 23, 45))
        text = sch.render_summary(sch.morning_summary(rig.queue, start, stop, None))
        self.assertIn("Nothing ran in this window.", text)
        self.assertIn("every queued string was finished", text)

    def test_every_stop_reason_renders(self):
        rig = Rig(self, at(0, 23, 30))
        start, stop = rig.schedule.window.current(at(0, 23, 45))
        for reason in st.REASONS + ("stop_by", "limit_strings", "limit_hours", "canceled", "error"):
            with self.subTest(reason=reason):
                text = sch.render_summary(sch.morning_summary(rig.queue, start, stop, reason))
                self.assertNotIn("daemon.stop", text)


if __name__ == "__main__":
    unittest.main()
