"""Tests for the job queue, the journal, the worker and resume (WS11 task 2).

Why: plan 6.6 says no batch lives only in memory and a crash resumes from
the journal; the task's acceptance is that a kill mid-batch loses at most
the in-flight string. These tests kill the worker at a chosen string (an
exception out of the engine, and a cut-off journal line), reopen the queue
from the journal, and count what is translated again. They also pin the
plan 6.9 controls (priority, reorder, run now, pause, resume, cancel) and
the limits (strings, GPU-hours, ``max_attempts``).
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import unittest  # noqa: E402

from daemon import journal as jn  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import schema, worker  # noqa: E402
from daemon import status as st  # noqa: E402


class Killed(BaseException):
    """Stands for the process dying: not an Exception, so nothing in the worker catches it."""


def items(n: int, locale: str = "fr") -> list[worker.Item]:
    """*n* strings ``k00``.. with distinct hashes."""
    return [worker.Item(locale, f"k{i:02d}", f"Source {i}", f"h{i}", "c") for i in range(n)]


class FakeEngine:
    """Translates by prefixing the locale; can fail, stall, go transient or kill on chosen keys."""

    def __init__(self, clock, seconds: float = 1.0):
        """Each call advances the fake clock by *seconds* (GPU time)."""
        self.clock = clock
        self.seconds = seconds
        self.calls: list[str] = []
        self.kill_at: str | None = None
        self.invalid: dict[str, int] = {}   # key -> how many calls fail before an ok
        self.transient_at: str | None = None
        self.stall: set[str] = set()

    def __call__(self, job, item):
        """One engine call."""
        self.calls.append(item.key)
        self.clock.advance(self.seconds)
        if item.key == self.kill_at:
            raise Killed()
        if item.key == self.transient_at:
            self.transient_at = None
            return worker.Outcome(worker.OUT_TRANSIENT, finding="timeout")
        if item.key in self.stall:
            return worker.Outcome(worker.OUT_STALLED, finding="stalled")
        if self.invalid.get(item.key, 0) > 0:
            self.invalid[item.key] -= 1
            return worker.Outcome(worker.OUT_INVALID, finding="placeholder_parity")
        return worker.Outcome(worker.OUT_OK, value=f"{item.locale}:{item.source}")


class FakeCatalog:
    """The catalog write (C6 stand-in): a dict per locale; refuses chosen keys."""

    def __init__(self):
        """Empty catalogs."""
        self.values: dict[tuple[str, str], str] = {}
        self.writes = 0
        self.refuse: dict[str, str] = {}

    def __call__(self, job, locale, values):
        """Write a batch; returns refusals."""
        refused = {}
        for key, value in values.items():
            if key in self.refuse:
                refused[key] = self.refuse[key]
                continue
            self.values[(locale, key)] = value
            self.writes += 1
        return refused


def never_yield():
    """A should_yield that never asks the worker to stop."""
    return None


class QueueOrderTests(unittest.TestCase):
    """Priority placement, reorder, run now and the state controls."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.path = env.temp_dir(self) / "journal.jsonl"
        self.queue = q.JobQueue.open(self.path, self.clock)

    def _add(self, priority=0, **kw):
        return self.queue.add(env.job(self.clock.now(), priority=priority, **kw)).job_id

    def test_priority_then_queue_order(self):
        a = self._add(1)
        b = self._add(0)
        c = self._add(1)
        d = self._add(0)
        self.assertEqual(self.queue.order, [b, d, a, c])
        self.assertEqual(self.queue.next_job().job_id, b)

    def test_reorder_and_priority_change(self):
        a, b, c = self._add(), self._add(), self._add()
        self.queue.reorder(c, 0)
        self.assertEqual(self.queue.order, [c, a, b])
        self.queue.reorder(a, 99)
        self.assertEqual(self.queue.order, [c, b, a])
        self.queue.set_priority(c, 5)
        self.assertEqual(self.queue.order, [b, a, c])
        with self.assertRaises(q.QueueError):
            self.queue.reorder(a, -1)
        with self.assertRaises(q.QueueError):
            self.queue.set_priority(a, True)

    def test_pause_resume_cancel_run_now(self):
        a, b = self._add(), self._add()
        self.queue.pause(a)
        self.assertEqual(self.queue.next_job().job_id, b)
        self.queue.run_now(a)
        entry = self.queue.get(a)
        self.assertEqual((entry.state, entry.run_now, self.queue.order[0]), (st.QUEUED, True, a))
        self.queue.cancel(b)
        self.assertNotIn(b, self.queue.order)
        with self.assertRaises(q.QueueError) as ctx:
            self.queue.resume(b)
        self.assertEqual(ctx.exception.code, "refused")
        with self.assertRaises(q.QueueError) as ctx:
            self.queue.get("j-missing")
        self.assertEqual(ctx.exception.code, "not_found")

    def test_add_refuses_invalid_expired_and_duplicate(self):
        job = env.job(self.clock.now())
        bad = dict(job, owner=dict(job["owner"], agent_env=["CLAUDECODE"]))
        with self.assertRaises(schema.JobRefused):
            self.queue.add(bad)
        expired = env.job(self.clock.now(), expires_at=self.clock.now())
        with self.assertRaises(schema.JobRefused):
            self.queue.add(expired)
        self.queue.add(job)
        with self.assertRaises(q.QueueError):
            self.queue.add(job)

    def test_reopen_rebuilds_the_same_state(self):
        a, b, c = self._add(), self._add(2), self._add(1)
        self.queue.reorder(b, 0)
        self.queue.pause(c)
        self.queue.cancel(a)
        again = q.JobQueue.open(self.path, self.clock)
        self.assertEqual(again.order, self.queue.order)
        self.assertEqual({k: v.state for k, v in again.entries.items()},
                         {k: v.state for k, v in self.queue.entries.items()})

    def test_status_rows_pass_the_status_check(self):
        a = self._add()
        self._add()
        worker.run_job(self.queue, a, items(3), FakeEngine(self.clock), FakeCatalog(), never_yield)
        doc = st.build(self.clock.now(), st.daemon_block(), self.queue.status_rows())
        self.assertEqual(st.check_status(doc), [])
        self.assertEqual([r["state"] for r in doc["jobs"]], [st.QUEUED, st.DONE])
        self.assertEqual(doc["jobs"][1]["done"], 3)


class WorkerTests(unittest.TestCase):
    """Batches, limits, attempts and yields."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.path = env.temp_dir(self) / "journal.jsonl"
        self.queue = q.JobQueue.open(self.path, self.clock)
        self.engine = FakeEngine(self.clock)
        self.catalog = FakeCatalog()

    def _run(self, job_items, **job_kw):
        job_id = self.queue.add(env.job(self.clock.now(), **job_kw)).job_id
        return job_id, worker.run_job(self.queue, job_id, job_items, self.engine, self.catalog, never_yield,
                                      batch_size=4)

    def test_all_strings_written_in_batches(self):
        _, result = self._run(items(10))
        self.assertEqual(result.state, st.DONE)
        self.assertEqual(len(self.catalog.values), 10)
        batches = [r for r in self.queue.history if r["event"] == jn.BATCH_COMMITTED]
        self.assertEqual([len(b["keys"]) for b in batches], [4, 4, 2])

    def test_batch_age_flushes(self):
        self.engine.seconds = 31.0
        job_id = self.queue.add(env.job(self.clock.now())).job_id
        worker.run_job(self.queue, job_id, items(5), self.engine, self.catalog, never_yield)
        batches = [r for r in self.queue.history if r["event"] == jn.BATCH_COMMITTED]
        self.assertEqual([len(b["keys"]) for b in batches], [2, 2, 1])

    def test_max_attempts_parks_and_continues(self):
        self.engine.invalid = {"k01": 99, "k02": 2}
        job_id, result = self._run(items(4))
        entry = self.queue.get(job_id)
        self.assertEqual(result.state, st.DONE)
        self.assertEqual(entry.finished[("fr", "k01")]["outcome"], q.PARKED)
        self.assertEqual(entry.finished[("fr", "k02")]["outcome"], q.OK)
        self.assertEqual(self.engine.calls.count("k01"), schema.DEFAULT_MAX_ATTEMPTS)
        self.assertEqual(self.engine.calls.count("k02"), 3)

    def test_stalled_is_parked(self):
        self.engine.stall = {"k00"}
        job_id, _ = self._run(items(2))
        self.assertEqual(self.queue.get(job_id).finished[("fr", "k00")]["outcome"], q.PARKED)

    def test_transient_is_not_an_attempt(self):
        self.engine.transient_at = "k01"
        job_id, result = self._run(items(3))
        self.assertEqual((result.state, result.reason), (st.QUEUED, "transient"))
        self.assertFalse([r for r in self.queue.history if r["event"] == jn.ATTEMPT_FAILED])
        result = worker.run_job(self.queue, job_id, items(3), self.engine, self.catalog, never_yield)
        self.assertEqual(result.state, st.DONE)
        self.assertEqual(self.engine.calls, ["k00", "k01", "k01", "k02"])

    def test_limit_strings(self):
        job_id, result = self._run(items(10), limits={"max_strings": 3})
        self.assertEqual((result.state, result.reason), (st.STOPPED, q.LIMIT_STRINGS))
        self.assertEqual(len(self.catalog.values), 3)

    def test_limit_gpu_hours(self):
        self.engine.seconds = 1800.0
        job_id, result = self._run(items(10), limits={"max_gpu_hours": 1.0})
        self.assertEqual((result.state, result.reason), (st.STOPPED, q.LIMIT_HOURS))
        self.assertEqual(len(self.engine.calls), 2)
        self.assertEqual(self.queue.gpu_seconds_on(self.clock.now()), 3600.0)

    def test_yield_stops_before_the_next_string(self):
        job_id = self.queue.add(env.job(self.clock.now())).job_id
        answers = iter([None, None, "user_input"])
        result = worker.run_job(self.queue, job_id, items(5), self.engine, self.catalog, lambda: next(answers))
        self.assertEqual((result.state, result.reason), (st.QUEUED, "user_input"))
        self.assertEqual(len(self.catalog.values), 2)

    def test_pause_from_the_api_stops_the_worker(self):
        job_id = self.queue.add(env.job(self.clock.now())).job_id

        def engine(job, item):
            # The owner presses pause while the second string is in flight.
            if item.key == "k01":
                self.queue.pause(job_id)
            return self.engine(job, item)

        result = worker.run_job(self.queue, job_id, items(5), engine, self.catalog, never_yield)
        self.assertEqual(result.state, st.JOB_PAUSED)
        self.assertEqual(len(self.catalog.values), 2)

    def test_refused_write_is_final(self):
        self.catalog.refuse = {"k01": "protected"}
        job_id, _ = self._run(items(3))
        rec = self.queue.get(job_id).finished[("fr", "k01")]
        self.assertEqual((rec["outcome"], rec["reason"]), (q.REFUSED, "protected"))
        again = q.JobQueue.open(self.path, self.clock)
        self.assertEqual(again.get(job_id).finished[("fr", "k01")]["outcome"], q.REFUSED)

    def test_changed_english_is_translated_again(self):
        job_id, _ = self._run(items(3))
        self.queue.get(job_id).state = st.QUEUED  # a new run of the same job (test shortcut)
        changed = items(3)
        changed[1] = worker.Item("fr", "k01", "New", "h-new", "c")
        worker.run_job(self.queue, job_id, changed, self.engine, self.catalog, never_yield)
        self.assertEqual(self.engine.calls[3:], ["k01"])


class KillAndResumeTests(unittest.TestCase):
    """Task 2 acceptance: a kill mid-batch loses at most the in-flight string."""

    N = 12

    def setUp(self):
        self.clock = env.fake_clock()
        self.path = env.temp_dir(self) / "journal.jsonl"
        queue = q.JobQueue.open(self.path, self.clock)
        self.job_id = queue.add(env.job(self.clock.now())).job_id
        self.catalog = FakeCatalog()

    def _kill_at(self, key: str) -> FakeEngine:
        """Run until the engine call for *key* kills the process; returns the engine."""
        queue = q.JobQueue.open(self.path, self.clock)
        engine = FakeEngine(self.clock)
        engine.kill_at = key
        with self.assertRaises(Killed):
            worker.run_job(queue, self.job_id, items(self.N), engine, self.catalog, never_yield, batch_size=5)
        return engine

    def _resume(self) -> tuple[FakeEngine, worker.RunResult]:
        """Reopen from the journal and run to the end."""
        queue = q.JobQueue.open(self.path, self.clock)
        self.assertEqual(queue.get(self.job_id).state, st.QUEUED)
        engine = FakeEngine(self.clock)
        result = worker.run_job(queue, self.job_id, items(self.N), engine, self.catalog, never_yield, batch_size=5)
        return engine, result

    def test_kill_mid_batch(self):
        # k07 is the third string of the second batch (k05-k09): k05 and k06
        # are validated but not yet written to the catalog when the kill hits.
        self._kill_at("k07")
        self.assertEqual(sorted(k for _, k in self.catalog.values), [f"k{i:02d}" for i in range(5)])
        engine, result = self._resume()
        self.assertEqual(result.state, st.DONE)
        # Only the in-flight string and the ones never started are translated again.
        self.assertEqual(engine.calls, [f"k{i:02d}" for i in range(7, self.N)])
        self.assertEqual(len(self.catalog.values), self.N)
        self.assertEqual(self.catalog.values[("fr", "k05")], "fr:Source 5")

    def test_kill_while_journal_line_is_written(self):
        self._kill_at("k08")
        # The k07 record was being written when the process died: cut it in half.
        data = self.path.read_bytes()
        lines = data.splitlines(keepends=True)
        last_done = max(i for i, line in enumerate(lines) if b'"string_done"' in line)
        torn = b"".join(lines[:last_done]) + lines[last_done][: len(lines[last_done]) // 2]
        self.path.write_bytes(torn)
        engine, result = self._resume()
        self.assertEqual(result.state, st.DONE)
        # k07 (the torn record) is the one string lost; k08 was in flight.
        self.assertEqual(engine.calls, [f"k{i:02d}" for i in range(7, self.N)])
        self.assertEqual(len(self.catalog.values), self.N)
        events = [r["event"] for r in q.JobQueue.open(self.path, self.clock).history]
        self.assertIn(jn.TORN_TAIL, events)

    def test_kill_after_write_before_journal_is_idempotent(self):
        # Kill on the string right after a batch boundary: the batch was written and journaled.
        self._kill_at("k05")
        writes = self.catalog.writes
        engine, _ = self._resume()
        self.assertEqual(engine.calls[0], "k05")
        self.assertEqual(self.catalog.writes - writes, self.N - 5)

    def test_damaged_middle_line_refuses_to_load(self):
        self._kill_at("k03")
        lines = self.path.read_bytes().splitlines(keepends=True)
        lines[1] = b"{not json\n"
        self.path.write_bytes(b"".join(lines))
        with self.assertRaises(jn.JournalError):
            q.JobQueue.open(self.path, self.clock)

    def test_append_before_load_is_refused(self):
        with self.assertRaises(jn.JournalError):
            jn.Journal(self.path, self.clock).append(jn.GPU_TIME, job_id=self.job_id, seconds=1)


if __name__ == "__main__":
    unittest.main()


class JobV2QueueTests(unittest.TestCase):
    """Activity plan 5.2: the queue holds v2 jobs beside v1 ones and reports kind, progress, pace and result.

    Why: every reader (extension, browser dashboard, CLI) takes progress and pace from the one status document, so
    they are worked out once here; progress is in memory only, never journaled per tick.
    """

    def setUp(self):
        self.clock = env.fake_clock()
        self.path = env.temp_dir(self) / "journal.jsonl"
        self.queue = q.JobQueue.open(self.path, self.clock)

    def _child(self):
        """A translate job queued by a click on the extension."""
        job = schema.new_child_job(env.owner(surface="extension"), schema.KIND_TRANSLATE,
                                   {"script": "translate", "args": ["run", "demo"]}, self.clock.now(), project="demo",
                                   locales=["fr"], consent=schema.consent_record("click", "extension", self.clock.now()))
        return self.queue.add(job).job_id

    def test_a_strings_row_reports_its_owner_record_as_the_go_ahead(self):
        """Fix: a strings row reported no go-ahead, so Activity said it waited for one the helper never asks for."""
        self.queue.add(env.job(self.clock.now()))
        row = self.queue.status_rows()[0]
        self.assertIsNotNone(row["consent"])
        self.assertIn(row["consent"]["by"], (schema.CONSENT_CLICK, schema.CONSENT_TERMINAL))
        idle = {"owner": env.owner(surface="extension"), "origin": schema.ORIGIN_IDLE_SWITCH}
        self.assertEqual(q.row_consent(idle)["by"], schema.CONSENT_SCHEDULE)
        # A child job with no go-ahead still reports none: the helper does hold that one.
        self.assertIsNone(q.row_consent({"schema": schema.SCHEMA_V2, "kind": schema.KIND_TRANSLATE,
                                         "owner": env.owner(surface="extension"), "consent": None}))

    def test_v1_and_v2_jobs_share_one_line_and_survive_a_reopen(self):
        a = self.queue.add(env.job(self.clock.now())).job_id
        b = self._child()
        self.assertEqual(self.queue.order, [a, b])
        again = q.JobQueue.open(self.path, self.clock)
        self.assertEqual([schema.job_kind(again.entries[j].job) for j in again.order], ["strings", "translate"])

    def test_child_progress_pace_and_result(self):
        b = self._child()
        self.queue.set_state(b, st.RUNNING)
        entry = self.queue.get(b)
        entry.progress = {"done": 2, "total": 10, "item": {"locale": "fr", "key": "title"}}
        row = self.queue.status_rows()[0]
        self.assertEqual((row["kind"], row["progress"]["done"], row["progress"]["total"]), ("translate", 2, 10))
        self.assertEqual(row["progress"]["item"], {"locale": "fr", "key": "title"})
        # Under 3 items: still measuring, so no pace (style guide 6.2).
        self.assertIsNone(row["progress"]["pace"])
        self.assertEqual(row["consent"]["by"], "click")
        self.clock.advance(60)
        entry.progress = dict(entry.progress, done=4)
        pace = self.queue.status_rows()[0]["progress"]["pace"]
        self.assertEqual(pace["per_minute"], 4.0)
        self.assertIsNotNone(pace["ends_at"])
        # Progress is never journaled; the result rides on the final state record and survives a reopen.
        self.queue.set_state(b, st.DONE, result={"verdict": "finished", "written": 10})
        again = q.JobQueue.open(self.path, self.clock)
        self.assertEqual(again.get(b).result, {"verdict": "finished", "written": 10})
        self.assertEqual(again.get(b).progress, {})
        self.assertNotIn("progress", self.path.read_text(encoding="utf-8"))

    def test_strings_job_takes_its_item_from_the_daemon_current_text(self):
        a = self.queue.add(env.job(self.clock.now())).job_id
        rows = self.queue.status_rows(current={"job_id": a, "project": "demo", "locale": "fr", "key": "k01"})
        self.assertEqual(rows[0]["progress"]["item"], {"locale": "fr", "key": "k01"})
        self.assertIsNone(self.queue.status_rows()[0]["progress"]["item"])

    def test_pace_needs_three_items_and_ten_seconds(self):
        start = self.clock.now()
        self.assertIsNone(q.pace(2, 10, env.clock.stamp(start), start + env.timedelta(minutes=5)))
        self.assertIsNone(q.pace(5, 10, env.clock.stamp(start), start + env.timedelta(seconds=9)))
        self.assertEqual(q.pace(5, 10, env.clock.stamp(start), start + env.timedelta(minutes=1))["per_minute"], 5.0)
