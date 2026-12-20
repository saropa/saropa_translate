"""The GPU lock names its holder, and the helper never leaks the lock (logging audit, first slice, item 1).

Why: the named mutex ``Local\\saropa-gpu-llm`` cannot report its owner, so a benchmark waited 16 minutes on
"another tool" with nobody named. The holder now writes ``gpu_holder.json`` (pid, start time, who, job) on
acquire and removes it on release; a record whose process is gone is stale and ignored. Separately, three
paths between ``acquire`` and the ``finally`` that released could raise and leave the mutex held with no job
running; each is covered here by a test that makes it raise and checks the lock was released.

Every folder is temporary (``_isolation`` points the hub folder at one), the mutex is a fake that counts holds,
and no model, socket, engine or real GPU lock is touched: the owner's running helper is never contacted.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests"), str(_SHARED / "commands")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import json  # noqa: E402
import logging  # noqa: E402
import unittest  # noqa: E402
from datetime import timedelta  # noqa: E402

from daemon import hub_backend as hb  # noqa: E402
from daemon import locks, runner, service, wait_text, worker  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import scheduler as sch  # noqa: E402
from daemon import settings as cfg  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import status as st  # noqa: E402
from test_daemon_runner import FakeProcess, progress  # noqa: E402


class FakeMutex:
    """A stand-in for the named mutex: counts how many holds are open, can be busy, can refuse a release."""

    def __init__(self, busy: bool = False, refuse_release: bool = False):
        self.busy = busy
        self.refuse_release = refuse_release
        self.held = 0

    def wait(self, timeout_ms: int) -> str:
        """``timeout`` while busy, else one more hold (a Windows mutex is recursive for its thread)."""
        if self.busy:
            return "timeout"
        self.held += 1
        return "acquired"

    def release(self) -> bool:
        """Drop one hold; False when told to refuse (Windows refuses a release from the wrong thread)."""
        if self.refuse_release:
            return False
        self.held = max(0, self.held - 1)
        return True


ME = 4242


def alive_as(start: str | None = "S1"):
    """A ``start_of`` that says every pid started at *start*, or is gone when *start* is None."""
    return lambda pid: start


class HolderRecordTests(unittest.TestCase):
    """``GpuLock`` writes the record on acquire, removes it on release and ignores a stale one."""

    def setUp(self):
        self.folder = env.temp_dir(self)

    def test_acquire_writes_who_and_release_removes_it(self):
        mutex = FakeMutex()
        gpu = locks.GpuLock(mutex, self.folder, {"kind": "helper", "what": "translate", "job_id": "j-1",
                                                 "project": "contacts"})
        self.assertTrue(gpu.acquire(0))
        record = json.loads((self.folder / locks.GPU_HOLDER_FILE).read_text(encoding="utf-8"))
        self.assertEqual((record["kind"], record["what"], record["job_id"], record["project"]),
                         ("helper", "translate", "j-1", "contacts"))
        # The pid and the process start time identify the holder even if the pid is reused later.
        self.assertIsInstance(record["pid"], int)
        self.assertIn("since", record)
        gpu.release()
        self.assertFalse((self.folder / locks.GPU_HOLDER_FILE).exists())
        self.assertEqual(mutex.held, 0)

    def test_a_busy_lock_writes_nothing(self):
        """A waiter that did not get the lock must not claim to hold it."""
        gpu = locks.GpuLock(FakeMutex(busy=True), self.folder, {"kind": "helper"})
        self.assertFalse(gpu.acquire(0))
        self.assertFalse((self.folder / locks.GPU_HOLDER_FILE).exists())

    def test_release_twice_is_harmless(self):
        gpu = locks.GpuLock(FakeMutex(), self.folder, {"kind": "helper"})
        gpu.acquire(0)
        gpu.release()
        gpu.release()
        self.assertFalse((self.folder / locks.GPU_HOLDER_FILE).exists())

    def test_a_refused_release_keeps_the_record_because_the_lock_is_still_held(self):
        mutex = FakeMutex(refuse_release=True)
        gpu = locks.GpuLock(mutex, self.folder, {"kind": "helper"})
        gpu.acquire(0)
        gpu.release()
        self.assertTrue((self.folder / locks.GPU_HOLDER_FILE).exists())

    def test_a_live_record_is_read_and_a_dead_one_is_ignored_and_cleaned(self):
        locks.write_gpu_holder({"kind": "bench", "what": "bench"}, self.folder, pid=ME, start_of=alive_as("S1"))
        # Same pid, same start time: the holder is alive.
        self.assertEqual(locks.read_gpu_holder(self.folder, start_of=alive_as("S1"))["pid"], ME)
        # Same pid, other start time (the pid was reused) or no such process: stale, so ignored and removed.
        self.assertIsNone(locks.read_gpu_holder(self.folder, start_of=alive_as("S2")))
        self.assertFalse((self.folder / locks.GPU_HOLDER_FILE).exists())
        locks.write_gpu_holder({"kind": "bench"}, self.folder, pid=ME, start_of=alive_as("S1"))
        self.assertIsNone(locks.read_gpu_holder(self.folder, start_of=alive_as(None)))
        self.assertFalse((self.folder / locks.GPU_HOLDER_FILE).exists())

    def test_a_damaged_record_counts_as_no_holder(self):
        (self.folder / locks.GPU_HOLDER_FILE).write_text("{not json", encoding="utf-8")
        self.assertIsNone(locks.read_gpu_holder(self.folder))

    def test_another_processs_record_is_not_removed(self):
        locks.write_gpu_holder({"kind": "bench"}, self.folder, pid=ME, start_of=alive_as("S1"))
        locks.clear_gpu_holder(self.folder, pid=ME + 1)
        self.assertTrue((self.folder / locks.GPU_HOLDER_FILE).exists())
        locks.clear_gpu_holder(self.folder, pid=ME)
        self.assertFalse((self.folder / locks.GPU_HOLDER_FILE).exists())

    def test_the_words_name_the_holder(self):
        record = {"pid": 7, "kind": "helper", "what": "translate", "job_id": "j-abc", "project": "contacts",
                  "since": "2026-12-20T14:06:51+00:00"}
        text = wait_text.holder_text(record)
        self.assertIn("helper job j-abc", text)
        self.assertIn("contacts, translating since", text)
        self.assertIn("finishes or yields", wait_text.holder_ends_text(record))
        self.assertIn("does not say who it is", wait_text.holder_text(None))
        self.assertIn("process 9", wait_text.holder_text({"pid": 9, "kind": "bench", "what": "bench"}))


def items(n: int) -> list[worker.Item]:
    """*n* strings with distinct hashes."""
    return [worker.Item("fr", f"k{i:02d}", "s", f"h{i}", "c") for i in range(n)]


class Rig(unittest.TestCase):
    """A helper over a temp hub folder with the fake mutex, fake clock, fake signals and fake parts."""

    def setUp(self):
        self.root = env.temp_dir(self)
        self.clock = env.fake_clock()
        self.signals = sg.FakeSignals(self.clock)
        self.mutex = FakeMutex()
        logging.getLogger("saropa").setLevel(logging.CRITICAL)
        self.addCleanup(logging.getLogger("saropa").setLevel, logging.NOTSET)
        self.seen_holder: list = []

    def make(self, parts=None) -> service.Service:
        """The helper; its GPU lock is the real class over the fake mutex, writing into the temp daemon folder."""
        folder = service.daemon_folder(self.root)
        gpu = locks.GpuLock(self.mutex, folder)
        svc = service.Service(self.root, clock=self.clock, signals=self.signals, parts=parts,
                              settings_loader=lambda: cfg.resolve({}), keep_awake=sch.FakeKeepAwake(),
                              gpu_lock=gpu, nightly=env.temp_dir(self))
        return svc

    def parts(self):
        """Run parts whose translate call records what the holder record said while the job ran."""
        def translate(job, item):
            self.clock.advance(1)
            self.seen_holder.append(locks.read_gpu_holder(service.daemon_folder(self.root)))
            return worker.Outcome(worker.OUT_OK, value="v")

        return service.RunParts(translate, lambda job, loc, vals: {}, lambda job: items(2))

    def warm(self, svc):
        """Quiet readings for the timed admission rules."""
        end = self.clock.now() + timedelta(minutes=6)
        while self.clock.now() < end:
            svc.history.add(self.signals.read())
            self.clock.advance(2)

    def add(self, svc) -> str:
        """Queue one owner job that may run now."""
        return svc.queue.add(env.job(self.clock.now(), window="now")).job_id


class StringsJobTests(Rig):
    """The in-process translation job (``_run``): the record exists while it runs; every path releases."""

    def test_the_record_names_the_job_while_it_runs_and_is_gone_after(self):
        svc = self.make(self.parts())
        job_id = self.add(svc)
        self.warm(svc)
        svc.tick()
        self.assertTrue(self.seen_holder)
        holder = self.seen_holder[0]
        self.assertEqual((holder["kind"], holder["what"], holder["job_id"], holder["project"]),
                         ("helper", "translate", job_id, "demo"))
        self.assertEqual(self.mutex.held, 0)
        self.assertFalse((service.daemon_folder(self.root) / locks.GPU_HOLDER_FILE).exists())

    def test_path_job_log_raises_after_acquire(self):
        """Path 1: opening the job log (right after acquire) fails; the exception reaches the poll loop, the lock is freed."""
        svc = self.make(self.parts())
        self.add(svc)
        self.warm(svc)

        def boom(entry):
            raise OSError("disk full")

        svc._job_log = boom
        with self.assertRaises(OSError):
            svc.tick()
        self.assertEqual(self.mutex.held, 0)
        self.assertFalse((service.daemon_folder(self.root) / locks.GPU_HOLDER_FILE).exists())

    def test_path_status_write_raises_before_the_run_starts(self):
        """Path 2: the status change between the log lines and the run fails; the lock is freed."""
        svc = self.make(self.parts())
        self.add(svc)
        self.warm(svc)
        real = svc._set

        def failing(state, *args, **kwargs):
            if state == st.TRANSLATING:
                raise RuntimeError("status write failed")
            return real(state, *args, **kwargs)

        svc._set = failing
        with self.assertRaises(RuntimeError):
            svc.tick()
        self.assertEqual(self.mutex.held, 0)

    def test_path_counting_the_texts_fails(self):
        """The count of texts raising (handled: the job fails) also leaves the lock free."""
        def bad_items(job):
            raise ValueError("unreadable project")

        parts = service.RunParts(lambda job, item: worker.Outcome(worker.OUT_OK, value="v"),
                                 lambda job, loc, vals: {}, bad_items)
        svc = self.make(parts)
        job_id = self.add(svc)
        self.warm(svc)
        svc.tick()
        self.assertEqual(svc.queue.get(job_id).state, st.FAILED)
        self.assertEqual(self.mutex.held, 0)


class ChildJobTests(Rig):
    """A translate child (``_run_child``): the same guarantees for the two unguarded paths before its ``try``."""

    def daemon(self):
        svc = self.make()
        self.process = FakeProcess(lines=[progress(done=2, total=2, outcome="written")])
        svc.children = runner.ChildRunner(svc.queue, python=["py"], spawn=lambda argv, e, cwd: self.process,
                                          kill=lambda p: None, sleep=lambda s: None,
                                          pause_folder=self.root / "pause")
        backend = hb.HubBackend(self.root, svc.queue, svc.status, clock=self.clock, agent_env=lambda: [])
        result = backend.act({"kind": "jobs.queue_job", "job_kind": "translate",
                              "command": {"script": "translate", "args": ["run", "demo"]},
                              "project": "demo", "locales": ["de"], "label": "Translate German, demo"})
        return svc, svc.queue.get(result["job_id"])

    def test_the_record_names_the_child_job_and_is_gone_after(self):
        svc, entry = self.daemon()
        original = svc.children.run

        def spying(e, log_line):
            self.seen_holder.append(locks.read_gpu_holder(service.daemon_folder(self.root)))
            return original(e, log_line)

        svc.children.run = spying
        svc.tick()
        self.assertEqual(entry.state, st.DONE)
        self.assertEqual((self.seen_holder[0]["job_id"], self.seen_holder[0]["what"]), (entry.job_id, "translate"))
        self.assertEqual(self.mutex.held, 0)
        self.assertFalse((service.daemon_folder(self.root) / locks.GPU_HOLDER_FILE).exists())

    def test_path_child_log_raises_after_acquire(self):
        """Path 3: opening the child's log (right after acquire) fails; the lock is freed."""
        svc, _entry = self.daemon()

        def boom(entry):
            raise OSError("disk full")

        svc._child_log = boom
        with self.assertRaises(OSError):
            svc.tick()
        self.assertEqual(self.mutex.held, 0)

    def test_path_job_removed_between_pick_and_start(self):
        """The queue refusing the start (paused or canceled meanwhile) leaves the lock free (was released by hand)."""
        svc, entry = self.daemon()
        svc.queue.set_state = lambda *a, **k: (_ for _ in ()).throw(q.QueueError("bad_state", "paused"))
        svc.tick()
        self.assertEqual(self.mutex.held, 0)

    def test_path_runner_raises(self):
        """The runner failing fails the job, not the helper, and frees the lock."""
        svc, entry = self.daemon()

        def boom(e, log_line):
            raise RuntimeError("runner fell over")

        svc.children.run = boom
        svc.tick()
        self.assertEqual(entry.state, st.FAILED)
        self.assertEqual(self.mutex.held, 0)

    def test_a_busy_lock_waits_without_touching_the_record(self):
        svc, entry = self.daemon()
        self.mutex.busy = True
        block = svc.tick()
        self.assertEqual((block["state"], block["reason"]), (st.WAITING, "gpu_lock"))
        self.assertEqual(entry.state, st.QUEUED)


if __name__ == "__main__":
    unittest.main()
