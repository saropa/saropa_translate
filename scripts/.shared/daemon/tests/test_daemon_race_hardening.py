"""Two races in the helper: a reader deleting a NEW GPU holder's record, and the status beat reading the queue unlocked.

Why (hardening, version 0.13.0):

* ``locks.read_gpu_holder`` read a record, judged its holder dead, then ``unlink``ed the path. A new holder that
  took the GPU lock and replaced the file in between lost its record, so waiters stopped naming it. The removal
  now claims the file by an atomic rename and puts a record that is not the dead holder's back untouched.
* ``service._status_beat`` runs ``Service.status`` on its own thread while the tick thread edits the queue.
  ``status_rows`` takes the queue lock, but ``line_held`` and the held-line text walked ``entries`` and ``order``
  with none, which can raise "dictionary changed size during iteration". They now read under the same lock.

Fakes and temp folders only: no engine, no model, no real GPU lock, no contact with the owner's helper.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import json  # noqa: E402
import unittest  # noqa: E402

from daemon import locks  # noqa: E402
from daemon import status as st  # noqa: E402
from test_daemon_gpu_holder import ME, alive_as, items  # noqa: E402
from test_daemon_reason_text import Rig  # noqa: E402


class StaleHolderRaceTests(unittest.TestCase):
    """A reader removes only the record it judged dead, never one a live new holder wrote meanwhile."""

    def setUp(self):
        self.folder = env.temp_dir(self)
        self.path = locks.gpu_holder_path(self.folder)

    def _names(self) -> list[str]:
        """Every file left in the folder (a leftover claim file would show here)."""
        return sorted(p.name for p in self.folder.iterdir())

    def test_a_new_holder_written_during_the_liveness_check_survives(self):
        """The reader's own liveness callback is the moment a new holder arrives (read done, removal not yet)."""
        locks.write_gpu_holder({"kind": "bench"}, self.folder, pid=ME, start_of=alive_as("OLD"))

        def start_of(pid: int):
            # First call: the old holder is gone (a different start time). Then the new holder takes the lock.
            locks.write_gpu_holder({"kind": "helper", "job_id": "j-new"}, self.folder, pid=ME + 5,
                                   start_of=alive_as("NEW"))
            return "GONE"

        self.assertIsNone(locks.read_gpu_holder(self.folder, start_of=start_of))
        survivor = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual((survivor["pid"], survivor["start"], survivor["job_id"]), (ME + 5, "NEW", "j-new"))
        self.assertEqual(self._names(), [locks.GPU_HOLDER_FILE])

    def test_same_pid_new_start_time_is_a_new_holder_not_the_dead_one(self):
        """A reused pid with another start time is told apart by the start time."""
        locks.write_gpu_holder({"kind": "bench"}, self.folder, pid=ME, start_of=alive_as("OLD"))

        def start_of(pid: int):
            locks.write_gpu_holder({"kind": "helper"}, self.folder, pid=ME, start_of=alive_as("NEW"))
            return "GONE"

        locks.read_gpu_holder(self.folder, start_of=start_of)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["start"], "NEW")

    def test_the_dead_holders_record_is_still_removed_and_no_claim_file_is_left(self):
        locks.write_gpu_holder({"kind": "bench"}, self.folder, pid=ME, start_of=alive_as("OLD"))
        self.assertIsNone(locks.read_gpu_holder(self.folder, start_of=alive_as(None)))
        self.assertEqual(self._names(), [])

    def test_a_record_already_cleaned_by_another_reader_is_harmless(self):
        locks.write_gpu_holder({"kind": "bench"}, self.folder, pid=ME, start_of=alive_as("OLD"))

        def start_of(pid: int):
            # A second reader removed the file first.
            self.path.unlink()
            return None

        self.assertIsNone(locks.read_gpu_holder(self.folder, start_of=start_of))
        self.assertEqual(self._names(), [])

    def test_a_live_holder_is_left_alone(self):
        locks.write_gpu_holder({"kind": "bench"}, self.folder, pid=ME, start_of=alive_as("S1"))
        self.assertEqual(locks.read_gpu_holder(self.folder, start_of=alive_as("S1"))["pid"], ME)
        self.assertEqual(self._names(), [locks.GPU_HOLDER_FILE])


class QueueSharedAccessTests(Rig):
    """The status beat thread and the tick thread share the queue: reads take its lock."""

    def _blocked_while_locked(self, call) -> bool:
        """True when *call* (run on another thread) waits for the queue lock held here and ends once it is freed."""
        done = threading.Event()
        result: list = []

        def run() -> None:
            result.append(call())
            done.set()

        with self.svc.queue._lock:
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            # While this thread holds the lock, a locked reader cannot finish.
            blocked = not done.wait(0.3)
        thread.join(timeout=5)
        return blocked and done.is_set()

    def test_line_held_waits_for_the_queue_lock(self):
        self.add()
        self.assertTrue(self._blocked_while_locked(self.svc.queue.line_held))

    def test_line_snapshot_waits_for_the_queue_lock(self):
        self.add()
        self.assertTrue(self._blocked_while_locked(self.svc.queue.line_snapshot))

    def test_line_snapshot_lists_held_then_waiting_in_run_order(self):
        first = self.add()
        second = self.add()
        third = self.add()
        self.svc.queue.set_state(first, st.RUNNING)
        again = self.make(items(1))
        self.assertEqual(again.queue.hold_after_close(), [first])
        held, waiting = again.queue.line_snapshot()
        # The held job is the one the helper's stop paused; the other two wait behind it.
        self.assertEqual(len(held), 1)
        self.assertEqual(len(waiting), 2)
        self.assertTrue(again.queue.line_held())
        self.assertEqual({second, third}, {j for j in again.queue.order if j != first})

    def test_status_while_another_thread_adds_jobs_does_not_raise(self):
        """The beat's own call (``Service.status``) keeps working while the queue changes under it."""
        stop = threading.Event()
        errors: list[BaseException] = []

        def add_jobs() -> None:
            try:
                while not stop.is_set():
                    self.add()
            except BaseException as exc:  # noqa: BLE001 - the test reports any failure of the writer thread
                errors.append(exc)

        writer = threading.Thread(target=add_jobs, daemon=True)
        writer.start()
        try:
            for _ in range(200):
                self.svc.status()
        finally:
            stop.set()
            writer.join(timeout=5)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
