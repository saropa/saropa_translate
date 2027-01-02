"""Tests for the daemon settings, alerts, logs and the service loop (WS11 task 7, and tasks 4 to 6 wired).

Why: every daemon setting is a C15 user setting read again before each
batch, so a change must apply on the next batch without a restart; bad
values must be refused by the C15 validator and never stop the daemon;
progress toasts are limited to three per hour while finish and failure
always show; the log never holds a key and prunes only its own files; and
the poll loop must wait (never run) without an engine, signals or the GPU
lock, keep the PC awake only while running, and write the morning summary
when the overnight window closes.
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
from datetime import timedelta  # noqa: E402

from daemon import alerts as al  # noqa: E402
from daemon import locks, logs, service, worker  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import scheduler as sch  # noqa: E402
from daemon import settings as cfg  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import status as st  # noqa: E402


class SettingsTests(unittest.TestCase):
    """The C15 ``daemon`` section and the other shared values the daemon reads."""

    def test_defaults(self):
        s = cfg.resolve({})
        self.assertEqual(s.thresholds.daily_cap_hours, 4.0)
        self.assertEqual(s.keep_awake, "while_running")
        self.assertEqual(s.schedule, sch.Schedule.default())
        self.assertEqual(s.limits, {"max_strings": None, "max_gpu_hours": None, "max_attempts": 3})
        self.assertEqual((s.alerts.progress_pct, s.alerts.max_per_hour), (25, 3))
        self.assertEqual((s.logs.level, s.logs.keep_days), ("info", 30))

    def test_check_refuses_bad_values(self):
        self.assertEqual(cfg.check({}), [])
        self.assertEqual(cfg.check({"daily_cap_hours": 2, "keep_awake": "never",
                                    "auto_pause": {"require_ac": False, "cpu_pct": 50},
                                    "alerts": {"progress_pct": 0}, "logs": {"level": "debug", "keep_days": 7}}), [])
        bad = cfg.check({"nope": 1, "daily_cap_hours": -1, "keep_awake": "always", "auto_pause": {"x": 1, "cpu_pct": -1,
                         "require_ac": 1}, "alerts": {"start": "yes", "progress_pct": 101, "z": 1},
                         "logs": {"level": "loud", "keep_days": 0, "q": 1}})
        self.assertEqual(len(bad), 12, bad)
        self.assertTrue(cfg.check([]))
        self.assertTrue(cfg.check({"daily_cap_hours": True}))
        # 0 turns the daily and the nightly limit off.
        self.assertEqual(cfg.resolve({"schedule": {"max_gpu_hours_per_night": 0}}).schedule.night_cap_hours, 0.0)
        self.assertEqual(cfg.check({"daily_cap_hours": 0}), [])
        self.assertEqual(cfg.resolve({"daemon": {"daily_cap_hours": 0}}).thresholds.daily_cap_hours, 0.0)

    def test_resolve_reads_every_section(self):
        shared = {"daemon": {"daily_cap_hours": 2, "keep_awake": "never", "auto_pause": {"require_ac": False},
                             "alerts": {"start": False}, "logs": {"level": "warning", "keep_days": 5}},
                  "schedule": {"overnight": {"start": "22:00", "stop_by": "05:00", "days": ["sat"]},
                               "max_gpu_hours_per_night": 3},
                  "limits": {"max_strings": 50, "max_hours": 1.5, "max_validation_failures": 5}}
        s = cfg.resolve(shared)
        self.assertEqual(s.thresholds.daily_cap_hours, 2.0)
        self.assertFalse(s.thresholds.require_ac)
        self.assertEqual(s.keep_awake, "never")
        self.assertEqual(s.schedule.window, sch.Window.parse("22:00-05:00", ("sat",)))
        self.assertEqual(s.schedule.night_cap_hours, 3.0)
        self.assertEqual(s.limits, {"max_strings": 50, "max_gpu_hours": 1.5, "max_attempts": 5})
        self.assertFalse(s.alerts.start)
        self.assertEqual(s.logs, cfg.LogSettings("warning", 5))

    def test_invalid_hand_edit_falls_back(self):
        s = cfg.resolve({"daemon": {"keep_awake": "always"}, "schedule": {"overnight": {"start": "25:00",
                                                                                      "stop_by": "x"}}})
        self.assertEqual(s, cfg.DaemonSettings())

    def test_job_limits_win_over_settings(self):
        current = cfg.resolve({"limits": {"max_strings": 50, "max_validation_failures": 5}})
        job = {"limits": {"max_strings": 10, "max_gpu_hours": None, "max_attempts": 3}}
        self.assertEqual(cfg.effective_limits(job, current),
                         {"max_strings": 10, "max_gpu_hours": None, "max_attempts": 5})
        self.assertEqual(cfg.effective_limits({}, current)["max_strings"], 50)

    def test_c15_validates_the_daemon_section(self):
        from hub.settings import fields
        default, validate = fields.SHARED["daemon"]
        self.assertEqual(default, {})
        self.assertEqual(validate({"keep_awake": "never"}, "daemon") or [], [])
        self.assertTrue(validate({"keep_awake": "sometimes"}, "daemon"))


JOB = {"job_id": "j1", "scope": {"project": "demo", "locales": ["fr", "de"]}}


class AlertTests(unittest.TestCase):
    """Progress steps, the toast budget and the end alerts."""

    def test_progress_steps_and_hourly_limit(self):
        # Every 10 percent (not the default 25) so the hourly limit is reached within one job.
        a = al.Alerter(cfg.AlertSettings(progress_pct=10))
        now = env.START
        fired = []
        for done in range(1, 100):
            rec = a.progress(JOB, done, 100, now + timedelta(minutes=done))
            if rec:
                fired.append((rec["params"]["pct"], rec["toast"]))
        self.assertEqual([p for p, _ in fired], [10, 20, 30, 40, 50, 60, 70, 80, 90])
        # Minutes 10, 20, 30 toast; 40, 50, 60 are inside the hour; 70 is an hour after 10.
        self.assertEqual([t for _, t in fired], [True, True, True, False, False, False, True, True, True])
        self.assertIsNone(a.progress(JOB, 100, 100, now))

    def test_progress_off_and_zero_total(self):
        a = al.Alerter(cfg.AlertSettings(progress_pct=0))
        self.assertIsNone(a.progress(JOB, 50, 100, env.START))
        self.assertIsNone(al.Alerter().progress(JOB, 0, 0, env.START))

    def test_end_alerts_always_listed(self):
        a = al.Alerter(cfg.AlertSettings(finish=False))
        done = a.ended(JOB, "done", None, 9, 10, env.START)
        self.assertEqual((done["code"], done["toast"], done["severity"]), (al.FINISHED, False, "info"))
        failed = a.ended(JOB, "failed", "RuntimeError", 1, 10, env.START)
        self.assertEqual((failed["code"], failed["toast"], failed["severity"]), (al.FAILED, True, "error"))
        self.assertEqual(a.ended(JOB, "stopped", "max_strings", 5, 10, env.START)["code"], al.STOPPED)
        self.assertIsNone(a.ended(JOB, "queued", "user_input", 1, 10, env.START))
        start = a.started(JOB, env.START)
        self.assertIn("demo", start["text"])
        self.assertEqual(start["params"]["locales"], "fr, de")


class LogTests(unittest.TestCase):
    """Level filter, redaction and pruning."""

    def setUp(self):
        self.root = env.temp_dir(self)
        self.clock = env.fake_clock()
        self.log = logs.DaemonLog(self.root, self.clock)

    def lines(self):
        return [json.loads(x) for x in self.log.path_for(self.clock.now()).read_text(encoding="utf-8").splitlines()]

    def test_level_and_lines(self):
        self.assertIsNone(self.log.log("debug", "noise"))
        self.log.log("info", "job_start", job_id="j1")
        self.log.settings = cfg.LogSettings(level="error")
        self.log.log("warning", "dropped")
        self.log.log("error", "kept")
        self.assertEqual([r["event"] for r in self.lines()], ["job_start", "kept"])
        self.assertEqual(self.lines()[0]["job_id"], "j1")

    def test_keys_are_redacted(self):
        from hub.keystore import redaction
        secret = "test-key-value-" + "A" * 24   # a value the key store has handed out
        redaction.remember(secret)
        self.log.log("error", "job_error", error=f"bad key {secret}")
        text = self.log.path_for(self.clock.now()).read_text(encoding="utf-8")
        self.assertNotIn(secret, text)

    def test_prune_only_old_daemon_files(self):
        folder = self.root / logs.FOLDER
        folder.mkdir()
        old = folder / "daemon-2026-10-01.jsonl"
        recent = folder / f"daemon-{(env.START - timedelta(days=3)).date().isoformat()}.jsonl"
        other = folder / "hub-2020-01-01.jsonl"
        for p in (old, recent, other):
            p.write_text("{}\n", encoding="utf-8")
        self.assertEqual(self.log.prune(), [old])
        self.assertTrue(recent.exists() and other.exists())


def items(n, locale="fr"):
    return [worker.Item(locale, f"k{i:03d}", "s", f"h{i}", "c") for i in range(n)]


class Gpu:
    """A GpuLock stand-in."""

    def __init__(self, free=True, last="acquired"):
        self.free, self.calls, self.last_word = free, [], last
        self.last = None

    def acquire(self, timeout_ms=0):
        self.calls.append("acquire")
        self.last = self.last_word if self.free else "timeout"
        return self.free

    def release(self):
        self.calls.append("release")


class ServiceTests(unittest.TestCase):
    """The poll loop with fake signals and fake run parts (no model, no socket)."""

    def setUp(self):
        self.root = env.temp_dir(self)
        self.nightly = env.temp_dir(self)
        self.clock = env.fake_clock()
        self.signals = sg.FakeSignals(self.clock)
        self.shared = {}
        self.awake = sch.FakeKeepAwake()
        self.gpu = Gpu()
        self.engine_calls = []

    def make(self, parts=True, signals=True, n=5, seconds=10.0, outcome=None):
        def translate(job, item):
            self.engine_calls.append((item.key, self.svc.settings.limits.get("max_strings")))
            self.clock.advance(seconds)
            if outcome:
                return outcome(item)
            return worker.Outcome(worker.OUT_OK, value="v")

        run = service.RunParts(translate, lambda job, loc, vals: {}, lambda job: items(n)) if parts else None
        self.svc = service.Service(self.root, clock=self.clock, signals=self.signals if signals else None, parts=run,
                                   settings_loader=lambda: cfg.resolve(self.shared), keep_awake=self.awake,
                                   gpu_lock=self.gpu, nightly=self.nightly)
        return self.svc

    def warm(self, minutes=6):
        """Quiet readings for the timed rules, as the real daemon polls before admitting."""
        end = self.clock.now() + timedelta(minutes=minutes)
        while self.clock.now() < end:
            self.svc.history.add(self.signals.read())
            self.clock.advance(2)

    def add(self, **kw):
        kw.setdefault("window", "now")
        return self.svc.queue.add(env.job(self.clock.now(), **kw)).job_id

    def test_idle_without_jobs(self):
        self.make()
        self.assertEqual(self.svc.tick()["state"], st.IDLE)
        status = json.loads((self.root / "daemon" / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["daemon"]["state"], st.IDLE)

    def test_waits_without_engine_or_signals(self):
        self.make(parts=False)
        self.add()
        block = self.svc.tick()
        self.assertEqual((block["state"], block["reason"]), (st.WAITING, "engine"))
        self.assertTrue(block["reason_text"])
        self.make(signals=False)
        self.assertEqual(self.svc.tick()["reason"], "signals")
        self.assertEqual(self.engine_calls, [])

    def test_admitted_run_finishes_with_alerts_and_awake(self):
        self.make()
        job_id = self.add()
        self.warm()
        block = self.svc.tick()
        self.assertEqual(block["state"], st.IDLE)
        self.assertEqual(self.svc.queue.get(job_id).state, st.DONE)
        self.assertEqual(len(self.engine_calls), 5)
        self.assertEqual(self.gpu.calls, ["acquire", "release"])
        self.assertEqual(self.awake.calls, ["hold", "release"])
        codes = [a["code"] for a in self.svc.alerts]
        self.assertEqual(codes[0], al.STARTED)
        self.assertEqual(codes[-1], al.FINISHED)
        events = [json.loads(x)["event"] for x in
                  self.svc.log.path_for(self.clock.now()).read_text(encoding="utf-8").splitlines()]
        self.assertIn("job_start", events)
        self.assertIn("job_end", events)

    def test_keep_awake_never(self):
        self.shared = {"daemon": {"keep_awake": "never"}}
        self.make()
        self.add()
        self.warm()
        self.svc.tick()
        self.assertNotIn("hold", self.awake.calls)

    def test_gpu_lock_held_elsewhere_waits(self):
        self.gpu = Gpu(free=False)
        self.make()
        job_id = self.add()
        self.warm()
        self.assertEqual(self.svc.tick()["reason"], "gpu_lock")
        self.assertEqual(self.engine_calls, [])
        self.assertEqual(self.svc.queue.get(job_id).state, st.QUEUED)

    def test_cpu_pause_records_ollama_share(self):
        """A CPU block says Ollama's share in the status text and the log, and says unknown when it is."""
        self.make(n=50)
        job_id = self.add()
        self.warm()

        def translate(job, item):
            self.clock.advance(10)
            # Heavy load from here on, with Ollama's part unreadable.
            self.signals.set(other_cpu_pct=100.0, ollama_cpu_pct=None, idle_seconds=4000.0)
            self.svc.history.add(self.signals.read())
            self.clock.advance(400)
            return worker.Outcome(worker.OUT_OK, value="v")

        self.svc.parts = service.RunParts(translate, lambda job, loc, vals: {}, lambda job: items(50))
        block = self.svc.tick()
        self.assertEqual((block["state"], block["reason"]), (st.WAITING, "cpu"))
        self.assertEqual(block["reason_params"], {"pct": 100.0, "ollama_pct": None})
        self.assertIn("Ollama unknown", block["reason_text"])
        self.assertEqual(self.svc.queue.get(job_id).state, st.QUEUED)
        rows = [json.loads(x) for x in
                self.svc.log.path_for(self.clock.now()).read_text(encoding="utf-8").splitlines()]
        end = [r for r in rows if r["event"] == "job_end"][-1]
        self.assertIn("ollama_pct", json.dumps(end))
        # A known share is shown as a number on the next waiting poll.
        self.signals.set(ollama_cpu_pct=60.0)
        self.warm()
        self.assertIn("Ollama 60%", self.svc.tick()["reason_text"])

    def test_fullscreen_blocks_before_and_during_a_run(self):
        """The fullscreen reading is named ``state``; passing it on used to raise TypeError."""
        self.make(n=50)
        job_id = self.add()
        self.warm()

        def translate(job, item):
            # A game starts while the first string is translating.
            self.signals.set(notification_state=sg.NOTIFY_D3D_FULLSCREEN)
            self.clock.advance(10)
            return worker.Outcome(worker.OUT_OK, value="v")

        self.svc.parts = service.RunParts(translate, lambda job, loc, vals: {}, lambda job: items(50))
        # The first tick yields mid-run; the second refuses the start.
        for _ in range(2):
            block = self.svc.tick()
            self.assertEqual((block["state"], block["reason"]), (st.WAITING, "fullscreen"))
            self.assertEqual(block["reason_params"], {"state": sg.NOTIFY_D3D_FULLSCREEN})
        self.assertEqual(self.svc.queue.get(job_id).state, st.QUEUED)

    def test_cpu_wait_before_a_full_window_says_not_measured(self):
        """A daemon that just started has no average, so it must not say other programs are busy."""
        self.make()
        block = self.svc._set(st.WAITING, "cpu", {"pct": None, "ollama_pct": None})
        self.assertIn("not been measured", block["reason_text"])

    def test_user_input_yields_and_backs_off(self):
        self.make(n=50)
        self.shared["daemon"] = {"auto_pause": {"idle_seconds": 300}}
        job_id = self.add()
        self.warm()

        def translate(job, item):
            self.engine_calls.append(item.key)
            self.clock.advance(10)
            if len(self.engine_calls) == 3:
                self.signals.set(idle_seconds=0.0)
            return worker.Outcome(worker.OUT_OK, value="v")

        self.svc.parts = service.RunParts(translate, lambda job, loc, vals: {}, lambda job: items(50))
        block = self.svc.tick()
        self.assertEqual((block["state"], block["reason"]), (st.WAITING, "user_input"))
        self.assertEqual(self.svc.queue.get(job_id).state, st.QUEUED)
        self.assertEqual(self.awake.calls, ["hold", "release"])
        self.assertEqual(self.gpu.calls[-1], "release")
        self.assertNotIn(al.FINISHED, [a["code"] for a in self.svc.alerts])

    def test_setting_change_applies_on_next_batch(self):
        self.make(n=40, seconds=1.0)
        job_id = self.add()
        self.warm()

        def translate(job, item):
            self.engine_calls.append(item.key)
            self.clock.advance(1)
            if len(self.engine_calls) == 1:
                self.shared = {"limits": {"max_strings": worker.BATCH_SIZE + 2}}
            return worker.Outcome(worker.OUT_OK, value="v")

        self.svc.parts = service.RunParts(translate, lambda job, loc, vals: {}, lambda job: items(40))
        self.svc.tick()
        entry = self.svc.queue.get(job_id)
        self.assertEqual((entry.state, entry.reason), (st.STOPPED, q.LIMIT_STRINGS))
        # The first batch ran under the old (no) limit; the new one stopped it after the boundary.
        self.assertEqual(len(self.engine_calls), worker.BATCH_SIZE + 2)

    def test_engine_error_fails_the_job_not_the_daemon(self):
        self.make()
        job_id = self.add()
        self.warm()

        def boom(job, item):
            raise RuntimeError("engine fell over")

        self.svc.parts = service.RunParts(boom, lambda job, loc, vals: {}, lambda job: items(3))
        self.assertEqual(self.svc.tick()["state"], st.IDLE)
        self.assertEqual(self.svc.queue.get(job_id).state, st.FAILED)
        self.assertEqual(self.svc.alerts[-1]["code"], al.FAILED)
        self.assertEqual(self.gpu.calls, ["acquire", "release"])
        self.assertEqual(self.awake.calls, ["hold", "release"])

    def test_end_hook_after_every_run(self):
        """RunParts.end gets the job id when a job stops, done or failed (model unload, plan 5.6)."""
        self.make(n=2)
        ended = []
        self.svc.parts = service.RunParts(self.svc.parts.translate, lambda job, loc, vals: {},
                                          lambda job: items(2), end=ended.append)
        job_id = self.add()
        self.warm()
        self.svc.tick()
        self.assertEqual(ended, [job_id])

        def broken_end(_job_id):
            raise RuntimeError("unload failed")

        self.svc.parts = service.RunParts(self.svc.parts.translate, lambda job, loc, vals: {},
                                          lambda job: items(1), end=broken_end)
        second = self.add()
        self.assertEqual(self.svc.tick()["state"], st.IDLE)
        self.assertEqual(self.svc.queue.get(second).state, st.DONE)

    def test_unreadable_job_fails_and_frees_the_gpu(self):
        """items() raising (project gone) fails that job; the GPU lock is released, the daemon goes on."""
        self.make()
        job_id = self.add()
        self.warm()

        def gone(job):
            raise LookupError("project 'demo' is not registered")

        self.svc.parts = service.RunParts(self.svc.parts.translate, lambda job, loc, vals: {}, gone)
        self.assertEqual(self.svc.tick()["state"], st.IDLE)
        self.assertEqual(self.svc.queue.get(job_id).state, st.FAILED)
        self.assertEqual(self.gpu.calls, ["acquire", "release"])

    def test_morning_summary_when_window_closes(self):
        self.clock.set(env.START.replace(hour=23, minute=40))
        self.make(n=3)
        self.add(window="overnight")
        self.warm()
        self.svc.tick()
        self.assertEqual(list(self.nightly.iterdir()), [])
        self.clock.set(env.START.replace(hour=7, minute=0) + timedelta(days=1))
        self.svc.tick()
        self.assertEqual(sorted(p.suffix for p in self.nightly.iterdir()), [".json", ".md"])

    def test_second_service_refused(self):
        if sys.platform == "win32":
            self.skipTest("flock stand-in is the non-Windows path")
        first = locks.InstanceLock(service.daemon_folder(self.root))
        first.acquire()
        self.addCleanup(first.release)
        self.make()
        with self.assertRaises(locks.AlreadyRunning):
            self.svc.start()


if __name__ == "__main__":
    unittest.main()
