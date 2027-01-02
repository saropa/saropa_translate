"""Tests for ``daemon.wait``: what ends a wait, judged by the daemon and read by the extension.

Why: a failed reading, a memory need the PC can never meet and a left-over git
lock must not look like a wait that ends by itself, and a reader of the status
file must be able to rely on the field's shape. Every test runs on fake
signals and a fake clock; no model, process or real job is touched.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import threading  # noqa: E402
import unittest  # noqa: E402

from daemon import admission as adm  # noqa: E402
from daemon import api, hub_backend as hb, service, waits, worker  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import schema  # noqa: E402
from daemon.server import ActionError  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import signals_windows as sw  # noqa: E402
from daemon import status as st  # noqa: E402

JOB = "j-" + "0" * 32
GB = adm.GB


class Judge(unittest.TestCase):
    """``WaitTracker.judge`` on real admission decisions."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.th = adm.Thresholds(idle_seconds=300.0)
        self.tracker = waits.WaitTracker()
        self.fake = sg.FakeSignals(self.clock)
        self.history = sg.SignalHistory()
        # A full CPU and GPU window of quiet readings, so only what a test breaks fails.
        for _ in range(31):
            self.history.add(self.fake.read())
            self.clock.advance(seconds=10)

    def poll(self, ctx=None, agent=False, job_id=JOB, **values):
        """One poll with the readings changed to *values*: (decision, wait)."""
        self.fake.set(**values)
        snap = self.fake.read()
        self.history.add(snap)
        ctx = ctx or adm.Context(owner_ok=True)
        decision = adm.decide(snap, self.history, ctx, self.th)
        return decision, self.tracker.judge(job_id, decision, snap, ctx, self.th, agent=agent)

    def after(self, seconds, ctx=None, agent=False, job_id=JOB, **values):
        """Poll every 10 s for *seconds* (a running daemon leaves no gap) and return the last answer."""
        while seconds > 10:
            self.clock.advance(seconds=10)
            seconds -= 10
            self.poll(ctx=ctx, agent=agent, job_id=job_id, **values)
        self.clock.advance(seconds=seconds)
        return self.poll(ctx=ctx, agent=agent, job_id=job_id, **values)

    def test_a_real_condition_ends_by_itself(self):
        _, found = self.poll(on_ac=False)
        self.assertEqual(found, {"ends": st.ENDS_SELF, "reason": "power", "job_id": JOB})

    def test_run_now_is_offered_only_when_it_skips_every_failing_rule(self):
        _, found = self.poll(idle_seconds=0.0)
        self.assertEqual(found["ends"], st.ENDS_RUN_NOW)
        _, found = self.poll(idle_seconds=0.0, on_ac=False)
        self.assertEqual((found["ends"], found["reason"]), (st.ENDS_SELF, "power"))

    def test_every_unreadable_reading_is_reported_once_it_lasts(self):
        rows = [("idle_seconds", "user_input"), ("on_ac", "power"), ("other_cpu_pct", "cpu"),
                ("other_gpu_process_bytes", "gpu_busy"), ("gpu_util_pct", "gpu_busy"), ("free_vram_bytes", "vram"),
                ("free_ram_bytes", "ram"), ("notification_state", "fullscreen"), ("busy_processes", "busy_process")]
        for field, reason in rows:
            with self.subTest(field=field):
                self.setUp()
                _, first = self.poll(**{field: None})
                self.assertIn(first["ends"], (st.ENDS_SELF, st.ENDS_RUN_NOW))
                _, later = self.after(waits.UNREADABLE_SECONDS)
                self.assertEqual((later["ends"], later["reason"]), (st.ENDS_READING, reason))

    def test_a_reading_that_returns_starts_the_timer_again(self):
        self.poll(on_ac=None)
        self.after(50, on_ac=False)
        _, found = self.after(50, on_ac=None)
        self.assertEqual(found["ends"], st.ENDS_SELF)

    def test_time_asleep_does_not_count(self):
        self.poll(free_ram_bytes=1 * GB)
        self.clock.advance(seconds=8 * 3600)
        _, found = self.poll(free_ram_bytes=1 * GB)
        self.assertEqual(found["ends"], st.ENDS_SELF)

    def test_another_job_keeps_the_pc_timers_but_not_the_lock_timer(self):
        other = "j-" + "1" * 32
        self.poll(free_ram_bytes=1 * GB)
        self.after(waits.MEMORY_SECONDS, free_ram_bytes=1 * GB)
        self.assertEqual(self.after(2, job_id=other, free_ram_bytes=1 * GB)[1]["ends"], st.ENDS_MEMORY_LONG)
        locked = adm.Context(owner_ok=True, repo_reason="index_lock")
        self.after(2, ctx=locked, free_ram_bytes=32 * GB)
        self.after(waits.LOCK_SECONDS, ctx=locked)
        self.assertEqual(self.after(2, ctx=locked, job_id=other)[1]["ends"], st.ENDS_SELF)

    def test_a_young_cpu_average_is_not_a_failed_reading(self):
        self.history = sg.SignalHistory()
        self.poll()
        _, found = self.after(waits.UNREADABLE_SECONDS)
        self.assertEqual(found["ends"], st.ENDS_SELF)

    def test_a_need_above_the_total_is_never_met(self):
        _, found = self.poll(free_ram_bytes=1 * GB, total_ram_bytes=6 * GB)
        self.assertEqual((found["ends"], found["reason"]), (st.ENDS_MEMORY_NEVER, "ram"))
        _, found = self.poll(free_ram_bytes=32 * GB, free_vram_bytes=0, total_vram_bytes=1000)
        self.assertEqual((found["ends"], found["reason"]), (st.ENDS_MEMORY_NEVER, "vram"))

    def test_memory_short_for_long_needs_the_user(self):
        _, first = self.poll(free_ram_bytes=1 * GB)
        self.assertEqual(first["ends"], st.ENDS_SELF)
        _, later = self.after(waits.MEMORY_SECONDS)
        self.assertEqual(later["ends"], st.ENDS_MEMORY_LONG)

    def test_only_a_git_lock_that_stays_is_stuck(self):
        locked = adm.Context(owner_ok=True, repo_reason="index_lock")
        merging = adm.Context(owner_ok=True, repo_reason="merge")
        self.assertEqual(self.poll(ctx=locked)[1]["ends"], st.ENDS_SELF)
        self.assertEqual(self.after(waits.LOCK_SECONDS, ctx=locked)[1]["ends"], st.ENDS_GIT_LOCK)
        self.assertEqual(self.after(waits.LOCK_SECONDS, ctx=merging)[1]["ends"], st.ENDS_SELF)

    def test_a_job_that_cannot_start(self):
        refused = adm.Context(owner_ok=False)
        self.assertEqual(self.poll(ctx=refused)[1]["ends"], st.ENDS_CANCEL)
        self.assertEqual(self.poll(ctx=refused, agent=True)[1]["ends"], st.ENDS_AGENT_ACCESS)
        expired = adm.Context(owner_ok=True, expired=True)
        # Expiry outranks a failed reading: repairing the reading would not start the job.
        self.poll(ctx=expired, on_ac=None)
        _, found = self.after(waits.UNREADABLE_SECONDS, ctx=expired)
        self.assertEqual((found["ends"], found["reason"]), (st.ENDS_CANCEL, "expired"))

    def test_every_reason_gets_a_known_end(self):
        snap = self.fake.read()
        for reason in st.REASONS:
            with self.subTest(reason=reason):
                found = self.tracker.judge(JOB, adm.Decision(False, (reason,)), snap, adm.Context(owner_ok=True),
                                           self.th)
                self.assertIn(found["ends"], st.WAIT_ENDS)

    def test_the_params_the_judge_reads_are_there(self):
        """``waits`` reads these details of a decision; a renamed one would silently end "never met"."""
        decision, _ = self.poll(free_ram_bytes=1, free_vram_bytes=0, ctx=adm.Context(owner_ok=True,
                                                                                      repo_reason="index_lock"))
        self.assertIsInstance(decision.params["ram"]["need"], int)
        self.assertIsInstance(decision.params["vram"]["need"], int)
        self.assertEqual(decision.params["repo_state"]["state"], "index_lock")


class StatusAndService(unittest.TestCase):
    """The field in the status document."""

    def service(self, **kwargs):
        """A service on a temp folder with fake signals; closed without ever serving."""
        clock = env.fake_clock()
        root = env.temp_dir(self)
        daemon = service.Service(root, clock=clock, nightly=root / "nightly",
                                 signals=kwargs.pop("signals", None), **kwargs)
        self.addCleanup(daemon.log.prune)
        return daemon, clock

    def test_a_waiting_helper_says_what_ends_the_wait(self):
        daemon, clock = self.service()
        job = env.job(clock.now())
        daemon.queue.add(job)
        block = daemon.tick()
        self.assertEqual(block["wait"], {"ends": st.ENDS_ENGINE, "reason": "engine", "job_id": job["job_id"]})
        self.assertEqual(st.check_status(daemon.status()), [])

    def test_a_refused_start_carries_the_judged_wait(self):
        parts = service.RunParts(translate=None, commit=None, items=lambda job: [])
        clock = env.fake_clock()
        root = env.temp_dir(self)
        daemon = service.Service(root, clock=clock, nightly=root / "nightly", parts=parts,
                                 signals=sg.FakeSignals(clock, on_ac=False))
        job = env.job(clock.now())
        daemon.queue.add(job)
        block = daemon.tick()
        self.assertEqual(block["wait"]["job_id"], job["job_id"])
        self.assertEqual(block["wait"]["ends"], st.ENDS_SELF)
        self.assertEqual(st.check_status(daemon.status()), [])

    def test_idle_has_no_wait(self):
        daemon, _ = self.service()
        self.assertIsNone(daemon.tick()["wait"])

    def test_an_older_block_without_the_field_still_passes(self):
        daemon, _ = self.service()
        doc = daemon.status()
        del doc["daemon"]["wait"]
        self.assertEqual(st.check_status(doc), [])

    def test_a_damaged_field_is_reported(self):
        daemon, _ = self.service()
        doc = daemon.status()
        doc["daemon"]["wait"] = {"ends": "someday", "reason": "power", "job_id": JOB}
        self.assertEqual(st.check_status(doc), ["daemon.wait: must be null or {ends, reason, job_id}"])


class ConditionalCancel(unittest.TestCase):
    """``jobs.cancel_stuck``: canceled only while the job still cannot start."""

    def daemon(self, **values):
        """A service on fake signals reading *values*, with one queued job and one poll done."""
        clock = env.fake_clock()
        root = env.temp_dir(self)
        proj_dir = root / "proj"
        proj_dir.mkdir(parents=True, exist_ok=True)
        parts = service.RunParts(translate=None, commit=None, items=lambda job: [], model_vram_bytes=20 * GB)
        fake = sg.FakeSignals(clock, **values)
        daemon = service.Service(root, clock=clock, nightly=root / "nightly", parts=parts, signals=fake)
        self.addCleanup(daemon.log.prune)
        job = env.job(clock.now(), project="proj")
        if hasattr(daemon, "projects") and hasattr(daemon.projects, "add"):
            daemon.projects.add("proj", proj_dir)
        elif hasattr(daemon, "registry") and hasattr(daemon.registry, "add"):
            daemon.registry.add("proj", proj_dir)
        daemon.queue.add(job)
        daemon.tick()
        return daemon, job["job_id"], clock, fake

    def test_a_job_the_pc_can_never_hold_is_canceled(self):
        daemon, job_id, _, _ = self.daemon(free_vram_bytes=GB, total_vram_bytes=8 * GB)
        out = daemon._backend().act({"kind": "jobs.cancel_stuck", "job_id": job_id})
        self.assertEqual(out["state"], st.STOPPED)

    def test_a_wait_that_can_end_keeps_the_job(self):
        daemon, job_id, _, _ = self.daemon(on_ac=False)
        with self.assertRaises(q.QueueError) as caught:
            daemon.cancel_stuck(job_id)
        self.assertIn("was not canceled", str(caught.exception))
        self.assertEqual(daemon.queue.get(job_id).state, st.QUEUED)

    def test_a_repair_made_after_the_last_poll_keeps_the_job(self):
        """The window this closes: the status still names the job stuck, the facts no longer do."""
        daemon, job_id, _, fake = self.daemon(free_vram_bytes=GB, total_vram_bytes=8 * GB)
        # A card large enough, read after the poll that judged the job stuck.
        fake.set(total_vram_bytes=64 * GB)
        daemon.history.add(fake.read())
        with self.assertRaises(q.QueueError):
            daemon.cancel_stuck(job_id)
        self.assertEqual(daemon.queue.get(job_id).state, st.QUEUED)

    def test_agent_access_restored_after_the_poll_keeps_the_job(self):
        daemon, _, clock, _ = self.daemon()
        record = schema.agent_record("client_prompt", "test client", "user_directed", clock.now())
        job = schema.new_job(record, "demo", ["de"], clock.now(), agent_level="user_directed")
        daemon.queue.add(job, agent_level="user_directed")
        # Access lowered: the job cannot start. The level is read anew at the moment of the cancel.
        daemon.agent_level = lambda job: "read"
        entry = daemon.queue.get(job["job_id"])
        self.assertEqual(waits.cannot_start(None, daemon._context(entry, False), adm.Thresholds(), True),
                         st.ENDS_AGENT_ACCESS)
        daemon.agent_level = lambda job: "user_directed"
        with self.assertRaises(q.QueueError):
            daemon.cancel_stuck(job["job_id"])
        self.assertEqual(daemon.queue.get(job["job_id"]).state, st.QUEUED)
        daemon.agent_level = lambda job: "read"
        self.assertEqual(daemon.cancel_stuck(job["job_id"]).job_id, job["job_id"])
        self.assertEqual(daemon.queue.get(job["job_id"]).state, st.STOPPED)

    def test_it_does_not_wait_for_a_run_in_progress(self):
        """The poll thread holds the service lock for a whole run; the action must not need it."""
        daemon, job_id, _, _ = self.daemon(free_vram_bytes=GB, total_vram_bytes=8 * GB)
        done = []
        with daemon._lock:
            thread = threading.Thread(target=lambda: done.append(daemon.cancel_stuck(job_id)), daemon=True)
            thread.start()
            thread.join(10)
        self.assertEqual(len(done), 1)

    def test_status_answers_during_a_run(self):
        """The poll holds the service lock for a whole run; a status request must not wait for it."""
        daemon, _, _, _ = self.daemon()
        done = []
        with daemon._lock:
            thread = threading.Thread(target=lambda: done.append(daemon.status()), daemon=True)
            thread.start()
            thread.join(10)
        self.assertEqual(len(done), 1)

    def test_a_run_names_its_job_in_the_status_block(self):
        # Set up service and queued job; items() runs before _set(..., current=...), so capture in end().
        daemon, job_id, _, _ = self.daemon(on_ac=False)
        entry = daemon.queue.get(job_id)
        seen = []

        def on_end(_finished_id):
            # Capture daemon status after `current` is set during the run so `current["job_id"]` is populated.
            seen.append(daemon.status())

        daemon.parts = service.RunParts(translate=None, commit=None, items=lambda _job: [], end=on_end)
        daemon._run(entry)
        self.assertTrue(seen, "expected at least one status block with current job")
        self.assertIsNotNone(seen[0]["daemon"]["current"])
        self.assertEqual(seen[0]["daemon"]["current"]["job_id"], job_id)
        self.assertEqual(st.check_status(seen[0]), [])

    def test_a_cancel_while_the_strings_fail_to_load_keeps_the_helper_alive(self):
        # Cancel the queued job inside items() and raise OSError to simulate a failed string load.
        daemon, job_id, _, _ = self.daemon(on_ac=False)
        entry = daemon.queue.get(job_id)

        def items(_job):
            # Cancel before raising so _run_held observes the canceled state while handling OSError.
            daemon.queue.cancel(job_id)
            raise OSError("unreadable")

        daemon.parts = service.RunParts(translate=None, commit=None, items=items)
        daemon._run(entry)
        self.assertEqual(daemon.queue.get(job_id).state, st.STOPPED)

    def test_a_finished_job_and_a_helper_without_the_condition_are_refused(self):
        daemon, job_id, clock, _ = self.daemon()
        daemon.queue.cancel(job_id)
        with self.assertRaises(q.QueueError):
            daemon.cancel_stuck(job_id)
        bare = hb.HubBackend(daemon.hub_root, daemon.queue, daemon.status, clock=clock)
        with self.assertRaises(ActionError) as caught:
            bare.act({"kind": "jobs.cancel_stuck", "job_id": job_id})
        self.assertEqual(caught.exception.code, api.ERR_UNAVAILABLE)


class Totals(unittest.TestCase):
    """The Windows layer supplies the totals the "never met" rule needs."""

    def test_totals_from_nvml_and_the_ram_reader(self):
        class Native:
            def __getattr__(self, name):
                values = {"nvml": (5, 1.0), "nvml_total": 8, "processes": [], "idle_ticks": (0, 0),
                          "gpu_process_memory": {}, "notification_state": 5, "on_ac": True, "prime": None,
                          "cpu_total_pct": 1.0}
                return lambda: values[name]

        class Reading:
            free, total = 3, 4

        class Resources:
            def free_ram(self):
                return Reading()

        snap = sw.WindowsSignals(env.fake_clock(), native=Native(), resources=Resources(), own_pid=1).read()
        self.assertEqual((snap.free_vram_bytes, snap.total_vram_bytes), (5, 8))
        self.assertEqual((snap.free_ram_bytes, snap.total_ram_bytes), (3, 4))


if __name__ == "__main__":
    unittest.main()
