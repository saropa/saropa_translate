"""A wait says who it waits for, with numbers, and says so again every minute (logging audit, first slice, item 2).

Why: a 16-minute wait for the graphics card showed only a status code and "another tool"; nothing named the
holder, said how long it had lasted or what would end it. These tests drive the helper's waits with a fake
mutex, a holder record, fake signals and a fake clock: the status text names the holder and carries the
numbers, and the daemon log gets one line when the wait starts and one more each minute, never one per poll.
No model, socket or real GPU lock is touched.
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
import logging  # noqa: E402
import unittest  # noqa: E402
from datetime import timedelta  # noqa: E402

from daemon import locks, service, wait_text, waits, worker  # noqa: E402
from daemon import scheduler as sch  # noqa: E402
from daemon import settings as cfg  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import status as st  # noqa: E402
from test_daemon_gpu_holder import FakeMutex, items  # noqa: E402

GB = 1_000_000_000


class Rig(unittest.TestCase):
    """A helper whose GPU lock is busy or whose memory is short, over fake signals and a fake clock."""

    def setUp(self):
        self.root = env.temp_dir(self)
        self.clock = env.fake_clock()
        self.signals = sg.FakeSignals(self.clock)
        self.mutex = FakeMutex()
        logging.getLogger("saropa").setLevel(logging.CRITICAL)
        self.addCleanup(logging.getLogger("saropa").setLevel, logging.NOTSET)
        parts = service.RunParts(lambda job, item: worker.Outcome(worker.OUT_OK, value="v"),
                                 lambda job, loc, vals: {}, lambda job: items(2))
        self.folder = service.daemon_folder(self.root)
        self.svc = service.Service(self.root, clock=self.clock, signals=self.signals, parts=parts,
                                   settings_loader=lambda: cfg.resolve({}), keep_awake=sch.FakeKeepAwake(),
                                   gpu_lock=locks.GpuLock(self.mutex, self.folder), nightly=env.temp_dir(self))
        self.job_id = self.svc.queue.add(env.job(self.clock.now(), window="now")).job_id
        end = self.clock.now() + timedelta(minutes=6)
        while self.clock.now() < end:
            self.svc.history.add(self.signals.read())
            self.clock.advance(2)

    def waits_logged(self) -> list[dict]:
        """The ``wait`` records of the daemon log."""
        path = self.svc.log.path_for(self.clock.now())
        if not path.is_file():
            return []
        rows = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
        return [r for r in rows if r["event"] == "wait"]


class GpuWaitTests(Rig):
    """A job that finds the card taken names who holds it."""

    def hold(self, **who):
        """Another process (this one, alive) holds the card and says so."""
        self.mutex.busy = True
        record = {"kind": "helper", "what": "translate", "job_id": "j-other", "project": "contacts", **who}
        locks.write_gpu_holder(record, self.folder)

    def test_the_status_names_the_holder_and_what_ends_the_wait(self):
        self.hold()
        block = self.svc.tick()
        self.assertEqual((block["state"], block["reason"]), (st.WAITING, "gpu_lock"))
        text = block["reason_text"]
        self.assertIn("held by helper job j-other (contacts, translating since", text)
        self.assertIn("finishes or yields", block["wait"]["text"])
        self.assertEqual(st.check_status(self.svc.status()), [])

    def test_no_record_says_so_and_what_to_do(self):
        self.mutex.busy = True
        block = self.svc.tick()
        self.assertIn("does not say who it is", block["reason_text"])
        self.assertIn("close any Saropa tool", block["wait"]["text"])

    def test_a_stale_record_is_not_named(self):
        self.mutex.busy = True
        (self.folder).mkdir(parents=True, exist_ok=True)
        # A holder that died without releasing: its pid has no process with that start time.
        (self.folder / locks.GPU_HOLDER_FILE).write_text(
            json.dumps({"pid": 2 ** 22 - 3, "start": "1", "kind": "bench", "what": "bench"}), encoding="utf-8")
        block = self.svc.tick()
        self.assertIn("does not say who it is", block["reason_text"])
        self.assertFalse((self.folder / locks.GPU_HOLDER_FILE).exists())

    def test_one_line_at_the_start_then_one_a_minute(self):
        self.hold()
        self.svc.tick()
        self.assertEqual(len(self.waits_logged()), 1)
        # Polls every 2 s for 58 s add nothing; the next minute adds one line with the time so far.
        for _ in range(29):
            self.clock.advance(2)
            self.svc.tick()
        self.assertEqual(len(self.waits_logged()), 1)
        self.clock.advance(2)
        self.svc.tick()
        rows = self.waits_logged()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["waited_s"], 60)
        self.assertIn("Waited 1 min 0 s; no time limit; ends when that job finishes or yields", rows[1]["text"])

    def test_the_wait_starts_again_after_it_ended(self):
        self.hold()
        self.svc.tick()
        # A second job, so something is still queued after the first one runs.
        self.svc.queue.add(env.job(self.clock.now(), window="now"))
        self.mutex.busy = False
        self.clock.advance(2)
        self.svc.tick()
        self.mutex.busy = True
        self.clock.advance(2)
        self.svc.tick()
        # The first job ran in between (it took the card), so the next wait counts from zero and logs at once.
        self.assertEqual(len(self.waits_logged()), 2)


class MemoryWaitTests(Rig):
    """A job short of memory says by how much, in the status and in the log."""

    def test_the_numbers_are_in_the_text(self):
        self.signals.set(free_ram_bytes=7_986_982_912)
        # The quiet history was recorded before; a fresh reading is what decides.
        block = self.svc.tick()
        self.assertEqual(block["reason"], "ram")
        self.assertEqual(block["reason_text"], "Waiting for memory: 7.99 GB free, needs 8.0 GB. "
                                               "Close programs that use memory to continue.")
        self.assertIn("7.99 GB free", self.waits_logged()[0]["text"])
        self.assertEqual(self.waits_logged()[0]["numbers"]["need"], 8 * GB)


class TextTests(unittest.TestCase):
    """The shared words: 12-hour times, durations with units, GB."""

    def test_durations_and_sizes(self):
        self.assertEqual(wait_text.duration_text(0), "0 s")
        self.assertEqual(wait_text.duration_text(45), "45 s")
        self.assertEqual(wait_text.duration_text(180), "3 min 0 s")
        self.assertEqual(wait_text.duration_text(4320), "1 h 12 min")
        self.assertEqual(wait_text.gb_text(8 * GB), "8.0")
        self.assertEqual(wait_text.gb_text(7_986_982_912), "7.99")
        self.assertEqual(wait_text.gb_text(None), "unknown")

    def test_clock_is_twelve_hour(self):
        from datetime import datetime
        text = wait_text.clock_text(datetime.fromisoformat("2026-12-20T14:06:51+00:00"))
        self.assertRegex(text, r"^\d{1,2}:\d{2} (AM|PM)$")

    def test_reason_detail_falls_back_to_none_for_plain_reasons(self):
        # The PC-in-use wait names its fix and its own end (Run Now, the cap) instead of the bare catalog text.
        text = waits.reason_detail("user_input", {})
        self.assertIn("Run Now", text)
        self.assertIn("5 minutes", text)
        self.assertIn("make", waits.reason_detail("busy_process", {"process": "make.exe"}))
        self.assertIn("a build, test or publish", waits.reason_detail("busy_process", {"process": None}))

    def test_heartbeat_gap_and_new_wait(self):
        beat = waits.Heartbeat(every=60)
        t0 = env.START
        key = ("j", "ram")
        self.assertEqual(beat.due(key, t0), 0)
        self.assertIsNone(beat.due(key, t0 + timedelta(seconds=59)))
        self.assertEqual(beat.due(key, t0 + timedelta(seconds=60)), 60)
        # Another reason is a new wait: due at once, counted from its own start.
        self.assertEqual(beat.due(("j", "vram"), t0 + timedelta(seconds=61)), 0)


if __name__ == "__main__":
    unittest.main()
