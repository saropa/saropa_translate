"""Journal rotation: ended jobs leave the journal after the log retention (WS11 item 8).

Fake clock and temp folders; the checks reopen the queue from the rewritten
file, because that is the state a restarted daemon would run with.
"""
from __future__ import annotations

import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub and daemon test environments.
_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

from daemon import journal as jn  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import service  # noqa: E402
from daemon import status as st  # noqa: E402

KEEP_DAYS = 30


class RotationTests(unittest.TestCase):
    """JobQueue.rotate."""

    def setUp(self):
        """An empty queue on a fake clock."""
        self.clock = env.fake_clock()
        self.path = env.temp_dir(self) / "journal.jsonl"
        self.queue = q.JobQueue.open(self.path, self.clock)

    def _add(self, priority=0):
        """Queue one job; returns its id."""
        return self.queue.add(env.job(self.clock.now(), priority=priority)).job_id

    def _later(self, days):
        """Move the fake clock on."""
        self.clock.advance(days=days)

    def _reopen(self):
        """The queue a restarted daemon would build."""
        return q.JobQueue.open(self.path, self.clock)

    def test_only_old_ended_jobs_leave(self):
        """Old ended job removed; a recently ended and an old queued job stay."""
        old, waiting = self._add(), self._add()
        self.queue.cancel(old)
        self._later(KEEP_DAYS)
        recent = self._add()
        self.queue.cancel(recent)
        self._later(1)
        self.assertEqual(self.queue.rotate(KEEP_DAYS), [old])
        self.assertNotIn(old.encode(), self.path.read_bytes())
        for queue in (self.queue, self._reopen()):
            self.assertEqual(sorted(queue.entries), sorted([waiting, recent]))
            self.assertEqual(queue.order, [waiting])
            self.assertEqual(queue.entries[recent].state, st.STOPPED)

    def test_order_survives_and_appends_continue(self):
        """A manual order that depended on a removed job is kept, and sequence numbers stay unique."""
        high, gone = self._add(5), self._add(0)
        self.queue.reorder(high, 0)
        new = self._add(1)
        self.queue.cancel(gone)
        order = list(self.queue.order)
        self._later(KEEP_DAYS + 1)
        self.queue.rotate(KEEP_DAYS)
        self.assertEqual(self._reopen().order, order)
        self.queue.pause(new)
        again = self._reopen()
        seqs = [r["seq"] for r in again.history]
        self.assertEqual(len(seqs), len(set(seqs)))
        self.assertEqual(again.entries[new].state, st.JOB_PAUSED)

    def test_nothing_expired_leaves_the_file_alone(self):
        """No rewrite without something to remove."""
        job = self._add()
        self.queue.cancel(job)
        before = self.path.read_bytes()
        self.assertEqual(self.queue.rotate(KEEP_DAYS), [])
        self.assertEqual(self.path.read_bytes(), before)

    def test_failed_replace_loses_nothing(self):
        """A write that fails leaves the old journal and the memory state."""
        job = self._add()
        self.queue.cancel(job)
        self._later(KEEP_DAYS + 1)
        before = self.path.read_bytes()
        with mock.patch.object(jn.os, "replace", side_effect=PermissionError("held")):
            with self.assertRaises(PermissionError):
                self.queue.rotate(KEEP_DAYS)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertIn(job, self.queue.entries)
        self.assertEqual(self.queue.rotate(KEEP_DAYS), [job])


class ServiceRotationTests(unittest.TestCase):
    """The daemon's daily housekeeping rotates the journal."""

    def test_tick_rotates_after_the_retention(self):
        """A poll after the retention removes the ended job."""
        clock = env.fake_clock()
        root = env.temp_dir(self)
        daemon = service.Service(root, clock=clock, nightly=root / "nightly")
        job = daemon.queue.add(env.job(clock.now())).job_id
        daemon.queue.cancel(job)
        daemon.tick()
        self.assertIn(job, daemon.queue.entries)
        clock.advance(days=KEEP_DAYS + 1)
        daemon.tick()
        self.assertNotIn(job, daemon.queue.entries)
        self.assertEqual(daemon.status()["jobs"], [])


if __name__ == "__main__":
    unittest.main()
