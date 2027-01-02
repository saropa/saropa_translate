"""Job rows and run logs say why with numbers; the held line names its job; parks name model and checks (audit item 4).

Why: a row showed ``ram`` and a log ``ended: queued (ram) {'free': 7986982912, 'need': 8000000000}``, so a job that
gave way 13 MB under its threshold read like one far short; ``line_held`` did not say that no job runs, which job
caused it or what Resume Line starts; and every ladder park was ``stalled: parked:findings``. Fake clock, fake
signals, fake mutex and fake run parts over a temp hub folder; no engine, no model, no real helper.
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
from unittest import mock  # noqa: E402
from datetime import timedelta  # noqa: E402

from daemon import hub_backend as hb  # noqa: E402
from daemon import locks, schema, service, worker  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import scheduler as sch  # noqa: E402
from daemon import settings as cfg  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import status as st  # noqa: E402
from test_daemon_gpu_holder import FakeMutex, items  # noqa: E402

GB = 1_000_000_000
SHORT = 7_986_982_912
BELOW_FLOOR = 4_000_000_000


class Rig(unittest.TestCase):
    """A helper over fake parts whose engine answer and readings each test sets."""

    def setUp(self):
        self.root = env.temp_dir(self)
        self.clock = env.fake_clock()
        self.signals = sg.FakeSignals(self.clock, free_ram_bytes=9 * GB)
        logging.getLogger("saropa").setLevel(logging.CRITICAL)
        self.addCleanup(logging.getLogger("saropa").setLevel, logging.NOTSET)
        self.on_translate = lambda item: worker.Outcome(worker.OUT_OK, value="v")
        self.svc = self.make(items(3))

    def make(self, texts) -> service.Service:
        def translate(job, item):
            self.clock.advance(1)
            return self.on_translate(item)

        parts = service.RunParts(translate, lambda job, loc, vals: {}, lambda job: texts)
        svc = service.Service(self.root, clock=self.clock, signals=self.signals, parts=parts,
                              settings_loader=lambda: cfg.resolve({}), keep_awake=sch.FakeKeepAwake(),
                              gpu_lock=locks.GpuLock(FakeMutex(), service.daemon_folder(self.root)),
                              nightly=env.temp_dir(self))
        end = self.clock.now() + timedelta(minutes=6)
        while self.clock.now() < end:
            svc.history.add(self.signals.read())
            self.clock.advance(2)
        return svc

    def add(self, svc=None) -> str:
        return (svc or self.svc).queue.add(env.job(self.clock.now(), window="now")).job_id

    def log_text(self, job_id: str) -> str:
        return Path(self.svc.queue.get(job_id).log).read_text(encoding="utf-8")


class RowTextTests(Rig):
    def test_a_job_short_of_memory_says_by_how_much(self):
        job_id = self.add()
        self.signals.set(free_ram_bytes=SHORT)
        self.svc.tick()
        row = self.svc.status()["jobs"][0]
        self.assertEqual(row["reason_text"], "Waiting for memory: 7.99 GB free, needs 8.0 GB. "
                                             "Close programs that use memory to continue.")
        self.assertEqual(row["state"], st.QUEUED)
        self.assertEqual(st.check_status(self.svc.status()), [])

    def test_a_running_or_done_job_has_no_waiting_text(self):
        self.add()
        self.svc.tick()
        self.assertIsNone(self.svc.status()["jobs"][0]["reason_text"])

    def test_the_run_log_starts_with_the_reading_and_ends_with_the_words(self):
        job_id = self.add()

        def drop(item):
            # Memory falls mid-run: the job gives way at the next check.
            # Below the running floor (5 GB); 7.99 GB no longer pauses a running job.
            self.signals.set(free_ram_bytes=BELOW_FLOOR)
            return worker.Outcome(worker.OUT_OK, value="v")

        self.on_translate = drop
        self.svc.tick()
        text = self.log_text(job_id)
        self.assertIn("Started because 9.0 GB are free (needs 8.0 GB); gives way below 5.0 GB.", text)
        self.assertIn("ended: queued. Waiting for memory: 4.0 GB free, needs 5.0 GB", text)
        self.assertNotIn("{'free'", text)
        # The daemon log keeps the raw numbers for machines.
        rows = [json.loads(line) for line in self.svc.log.path_for(self.clock.now()).read_text("utf-8").splitlines()]
        end = next(r for r in rows if r["event"] == "job_end")
        self.assertEqual(end["reason_params"]["free"], BELOW_FLOOR)


class ParkedLineTests(Rig):
    def test_a_ladder_park_names_checks_model_attempts_and_step(self):
        job_id = self.add()
        note = {"model": "qwen3.5:9b", "attempts": 3, "step": 4, "checks": ["length", "placeholder_parity"]}
        self.on_translate = lambda item: worker.Outcome(worker.OUT_STALLED, None, "parked:findings", note)
        self.svc.tick()
        line = next(l for l in self.log_text(job_id).splitlines() if "fr k00" in l)
        self.assertIn("fr k00: held back (checks failed: length, placeholder_parity); model qwen3.5:9b, "
                      "attempts 3, ladder step 4", line)
        self.assertNotIn("stalled", line)

    def test_other_parks_and_real_stalls(self):
        self.assertEqual(service.Service._outcome_text(worker.Outcome(worker.OUT_STALLED, None, "parked:not_planned")),
                         "held back (not_planned)")
        # A stall without the ladder's note (no tokens for 30 s) keeps its own word.
        self.assertEqual(service.Service._outcome_text(worker.Outcome(worker.OUT_STALLED, None, "no_tokens")),
                         "stalled: no_tokens")
        self.assertEqual(service.Service._outcome_text(worker.Outcome(worker.OUT_OK, "v")), "ok")
        self.assertEqual(service.Service._outcome_text(worker.Outcome(worker.OUT_INVALID, None, "length")),
                         "invalid: length")


class LineHeldTests(Rig):
    def test_the_held_line_names_the_job_and_what_resume_line_starts(self):
        first = self.add()
        second = self.add()
        third = self.add()
        self.svc.queue.set_state(first, st.RUNNING)
        again = self.make(items(1))
        self.assertEqual(again.queue.hold_after_close(), [first])
        block = again.tick()
        self.assertEqual((block["state"], block["reason"]), (st.WAITING, "line_held"))
        text = block["reason_text"]
        self.assertIn("The line is stopped: the helper restarted at", text)
        self.assertIn("Nothing else will start until Resume Line is pressed on Activity", text)
        self.assertIn("Resume Line continues demo first, then the other 2 waiting jobs: demo, demo.", text)
        row = next(r for r in again.status()["jobs"] if r["job_id"] == first)
        self.assertEqual(row["reason_text"], text)
        # The helper's log line for the wait says the same and that nothing times out.
        self.assertIn("ends when Resume Line is pressed on Activity", again.log.path_for(self.clock.now()).read_text("utf-8"))
        self.assertEqual(st.check_status(again.status()), [])

    def test_a_held_job_alone(self):
        first = self.add()
        self.svc.queue.set_state(first, st.RUNNING)
        again = self.make(items(1))
        again.queue.hold_after_close()
        self.assertIn("No other job is waiting.", again.tick()["reason_text"])


class ClickedBehindTests(Rig):
    """Review fix: a background job held for the PC no longer holds a click behind it."""

    def clicked(self, kind: str) -> str:
        """Queue a child job a person clicked, behind whatever is already in the line."""
        command = {"script": "translate", "args": ["levels", "approve", "app"]}
        owner = env.owner(surface="dashboard", session_verified=True)
        job = schema.new_child_job(owner, kind, command, self.clock.now(), project="app", label="Approve",
                                   consent=schema.consent_record(schema.CONSENT_CLICK, "dashboard", self.clock.now()))
        return self.svc.queue.add(job).job_id

    def ran_after_refusal(self) -> list:
        """One tick with the head refused for memory; the ids of the child jobs started."""
        self.signals.set(free_ram_bytes=SHORT)
        with mock.patch.object(self.svc, "_run_child", return_value={"state": st.RUNNING}) as run:
            self.svc.tick()
        return [c.args[0].job_id for c in run.call_args_list]

    def test_a_clicked_write_runs_past_a_refused_background_job(self):
        self.add()
        change = self.clicked(schema.KIND_CHANGE)
        self.assertEqual(self.ran_after_refusal(), [change])

    def rows(self) -> dict:
        return {r["job_id"]: r for r in self.svc.status()["jobs"]}

    def test_the_rows_say_the_order_they_will_run_in(self):
        head, later, change = self.add(), self.add(), self.clicked(schema.KIND_CHANGE)
        self.ran_after_refusal()
        rows = self.rows()
        self.assertEqual([rows[j]["run_order"] for j in (change, head, later)], [0, 1, 2])
        self.assertEqual([rows[j]["goes_ahead"] for j in (change, head, later)], [True, False, False])
        # Memory is not a rule Run Now lifts, so no background card offers it; a click needs no admission.
        self.assertEqual([rows[j]["run_now_helps"] for j in (change, head, later)], [None if change not in rows else rows[change]["run_now_helps"], False, False])
        self.assertEqual(st.check_status(self.svc.status()), [])

    def test_run_now_helps_only_where_it_would_start_the_job(self):
        head, later = self.add(), self.add()
        # A person at the PC is what Run Now lifts, where the settings wait for the keyboard and mouse.
        self.svc.load_settings = lambda: cfg.resolve({"daemon": {"auto_pause": {"idle_seconds": 300}}})
        self.signals.set(idle_seconds=0)
        self.svc.tick()
        self.assertEqual([self.rows()[j]["run_now_helps"] for j in (head, later)], [True, True])

    def test_clicks_pass_a_job_waiting_for_allow_this_run(self):
        command = {"script": "translate", "args": ["levels", "approve", "app"]}
        waiting = schema.new_child_job(env.owner(surface="dashboard", session_verified=True), schema.KIND_CHANGE,
                                       command, self.clock.now(), project="app", label="Waits",
                                       consent=schema.consent_record(schema.CONSENT_CLICK, "dashboard", self.clock.now()))
        waiting["consent"] = None
        entry = self.svc.queue.add(waiting)
        change = self.clicked(schema.KIND_CHANGE)
        with mock.patch.object(self.svc, "_run_child", return_value={"state": st.IDLE}) as run:
            self.svc.tick()
        self.assertEqual([c.args[0].job_id for c in run.call_args_list], [change])
        self.assertEqual(self.svc.queue.get(entry.job_id).state, st.QUEUED)

    def test_a_click_passes_a_job_waiting_for_an_engine_or_readings(self):
        for name in ("parts", "signals"):
            with self.subTest(name), mock.patch.object(self.svc, name, None), \
                    mock.patch.object(self.svc, "_run_child", return_value={"state": st.RUNNING}) as run:
                self.add()
                change = self.clicked(schema.KIND_CHANGE)
                self.svc.tick()
                self.assertEqual([c.args[0].job_id for c in run.call_args_list], [change])
                for job_id in list(self.svc.queue.order):
                    self.svc.queue.set_state(job_id, st.STOPPED)

    def steps_before(self) -> str:
        """Queue the ask a clicked Translate waits for: the project's steps before translation."""
        command = {"script": "translate", "args": ["after_run", "app", "run-auto", "--when", "before", "--json"]}
        job = schema.new_child_job(env.owner(surface="dashboard", session_verified=True), schema.KIND_AFTER_RUN, command,
                                   self.clock.now(), project="app", label="Before",
                                   consent=schema.consent_record(schema.CONSENT_CLICK, "dashboard", self.clock.now()))
        return self.svc.queue.add(job).job_id

    def test_the_steps_before_a_clicked_translation_pass(self):
        self.add()
        before = self.steps_before()
        self.assertEqual(self.ran_after_refusal(), [before])

    def test_a_click_needing_a_held_card_does_not_starve_the_next_one(self):
        self.add()
        self.clicked(schema.KIND_TRANSLATE)
        second = self.clicked(schema.KIND_CHANGE)
        with mock.patch.object(self.svc, "_take_gpu", return_value=False):
            self.assertEqual(self.ran_after_refusal(), [second])

    def test_a_clicked_head_waiting_for_the_card_lets_other_clicks_pass(self):
        self.clicked(schema.KIND_TRANSLATE)
        change = self.clicked(schema.KIND_CHANGE)
        answers = [{"state": st.WAITING, "reason": "gpu_lock"}, {"state": st.IDLE, "reason": None}]
        with mock.patch.object(self.svc, "_take_gpu", return_value=False), \
                mock.patch.object(self.svc, "_run_child", side_effect=answers) as run:
            self.svc.tick()
        self.assertEqual(run.call_args_list[-1].args[0].job_id, change)

    def test_a_click_passes_a_head_waiting_for_the_graphics_card(self):
        self.add()
        change = self.clicked(schema.KIND_CHANGE)
        with mock.patch.object(self.svc, "_run", return_value={"state": st.WAITING, "reason": "gpu_lock"}), \
                mock.patch.object(self.svc, "_run_child", return_value={"state": st.IDLE}) as run:
            self.svc.tick()
        self.assertEqual([c.args[0].job_id for c in run.call_args_list], [change])

    def test_a_step_after_translation_passes_once_its_translation_ran(self):
        self.add()
        after = self.clicked(schema.KIND_AFTER_RUN)
        self.assertEqual(self.ran_after_refusal(), [after])

    def test_a_step_after_translation_stays_behind_its_waiting_translation(self):
        self.add()
        self.clicked(schema.KIND_TRANSLATE)
        self.clicked(schema.KIND_AFTER_RUN)
        with mock.patch.object(self.svc, "_take_gpu", return_value=False):
            self.assertEqual(self.ran_after_refusal(), [])

if __name__ == "__main__":
    unittest.main()
