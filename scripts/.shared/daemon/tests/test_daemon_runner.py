"""Tests for the child runner: queued jobs of every kind run as a CLI child of the helper (Activity plan Step 3).

Why: the one queue takes over every run a screen used to start itself. The owner go-ahead must reach only the child
of a job a person clicked or queued from a terminal that had it (plan 5.7), never the helper and never a scheduled or
agent job; a pause must reach a translation through its pause file and end any other kind's process tree; the child's
progress lines must become the job's progress without being journaled; and a job that was running when the helper
stopped must wait, with the line, for Resume Line (plan 5.5). Hub tests block subprocesses, so a fake process stands
in for the child (no model, no real ``translate.py``); the real ``Popen`` and ``taskkill`` are LOCAL-VERIFY.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import unittest  # noqa: E402

from daemon import api, runner, schema, service  # noqa: E402
from daemon import hub_backend as hb  # noqa: E402
from daemon import journal as jn  # noqa: E402
from daemon import locks  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import status as st  # noqa: E402

GO = runner.OWNER_GO_ENV


def progress(**record) -> str:
    """One contract C-A progress line, as hub.cli._common.progress writes it."""
    return runner.PROGRESS_PREFIX + " " + json.dumps(dict(v=1, step="translate", label="German", **record)) + "\n"


class FakeProcess:
    """A child that prints *lines*, then exits with *code* after *polls* looks; or runs until killed."""

    def __init__(self, lines=(), code=0, polls=1, forever=False):
        self.stdout = io.StringIO("".join(lines))
        self.code = code
        self.polls = polls
        self.forever = forever
        self.pid = 4242
        self.returncode = None
        self.killed = False

    def poll(self):
        """None while running; the exit code after the chosen number of looks (or after a kill)."""
        if self.returncode is not None:
            return self.returncode
        if self.killed:
            self.returncode = -15
        elif not self.forever:
            self.polls -= 1
            if self.polls < 0:
                self.returncode = self.code
        return self.returncode


class FreeMutex:
    """A GPU mutex nobody else holds (test_daemon_gpu_holder's stand-in imports this file, so it cannot be used)."""

    def wait(self, _timeout_ms):
        """Always taken at once."""
        return "acquired"

    def release(self):
        """Released."""
        return True


class Rig:
    """A queue, a runner over a fake spawn, and the calls it made."""

    def __init__(self, test, **process):
        self.clock = env.fake_clock()
        self.folder = env.temp_dir(test)
        self.queue = q.JobQueue.open(self.folder / "journal.jsonl", self.clock)
        self.calls: list[tuple[list[str], dict]] = []
        self.process = FakeProcess(**process)
        self.on_poll = None
        self.lines: list[str] = []

        def spawn(argv, env_, cwd):
            self.calls.append((argv, dict(env_)))
            return self.process

        def sleep(_seconds):
            # Each look of the runner lets a test change the job meanwhile, as the server thread would.
            if self.on_poll:
                self.on_poll()

        def kill(proc):
            proc.killed = True

        self.runner = runner.ChildRunner(self.queue, python=["py"], scripts=Path("/tool/scripts"),
                                         env={"PATH": "x", GO: "run-it", "saropa_translate_click": "confirmed",
                                              runner.LEAKED_BY_ANOTHER_EXTENSION: "1"},
                                         spawn=spawn, kill=kill, sleep=sleep, pause_folder=self.folder / "pause")

    def add(self, kind=schema.KIND_TRANSLATE, by="click", args=("run", "demo", "--locales", "de")):
        """Queue a job of *kind* with a go-ahead *by* (None: none yet) and move it to running."""
        surface = {"click": "extension", "terminal": "cli", "schedule": "cli", None: "extension"}[by]
        consent = schema.consent_record(by, surface, self.clock.now()) if by else None
        job = schema.new_child_job(env.owner(surface=surface), kind, {"script": "translate", "args": list(args)},
                                   self.clock.now(), project="demo", locales=["de"], consent=consent)
        entry = self.queue.add(job)
        self.queue.set_state(entry.job_id, st.RUNNING)
        return entry

    def run(self, entry):
        """Run *entry*'s child; returns the outcome."""
        return self.runner.run(entry, self.lines.append)


class JobEnvTests(unittest.TestCase):
    """Plan 5.7: who gets the owner go-ahead, per job."""

    def env_for(self, by, kind=schema.KIND_TRANSLATE):
        surface = {"click": "extension", "terminal": "cli", "schedule": "cli", "agent": "mcp"}[by]
        job = {"schema": schema.SCHEMA_V2, "kind": kind, "consent": {"by": by, "surface": surface, "at": "x"}}
        base = {"PATH": "x", "Saropa_Translate_Owner_Go": "run-it", runner.LEAKED_BY_ANOTHER_EXTENSION: "1"}
        out = runner.job_env(job, base)
        # The helper's own environment is never changed.
        self.assertEqual(base["Saropa_Translate_Owner_Go"], "run-it")
        return out

    def test_click_and_terminal_get_the_go_ahead_for_their_child_only(self):
        for by in ("click", "terminal"):
            out = self.env_for(by)
            self.assertEqual(out[GO], runner.OWNER_GO_VALUE, by)
            self.assertEqual(out[runner.PROGRESS_ENV], runner.PROGRESS_MODE)
        # A click is also the typed yes, and the leaked marker of another extension is dropped for it.
        click = self.env_for("click")
        self.assertEqual(click[runner.CLICK_ENV], runner.CLICK_VALUE)
        self.assertNotIn(runner.LEAKED_BY_ANOTHER_EXTENSION, click)
        self.assertNotIn(runner.CLICK_ENV, self.env_for("terminal"))

    def test_schedule_agent_and_none_never_get_it_even_when_the_helper_had_it(self):
        for by in ("schedule", "agent"):
            out = self.env_for(by)
            self.assertNotIn(GO, out, by)
            self.assertNotIn("Saropa_Translate_Owner_Go", out, by)
        out = runner.job_env({"schema": schema.SCHEMA_V2, "kind": "translate", "consent": None}, {GO: "run-it"})
        self.assertNotIn(GO, out)

    def test_this_process_does_not_carry_the_go_ahead(self):
        # _isolation removes it; the runner must never set it on the helper itself.
        runner.job_env({"schema": schema.SCHEMA_V2, "kind": "translate",
                        "consent": {"by": "click", "surface": "extension", "at": "x"}}, dict(os.environ))
        self.assertNotIn(GO, os.environ)

    def test_bench_flag_only_with_a_go_ahead(self):
        job = {"schema": schema.SCHEMA_V2, "kind": schema.KIND_COMPARE,
               "command": {"script": "translate", "args": ["bench_run", runner.I_SAID_RUN_IT]},
               "consent": {"by": "click", "surface": "extension", "at": "x"}}
        self.assertEqual(runner.child_args(job, None), ["bench_run", runner.I_SAID_RUN_IT])
        # A record that carries the flag without a go-ahead loses it.
        self.assertEqual(runner.child_args(dict(job, consent=None), None), ["bench_run"])


class RunnerTests(unittest.TestCase):
    """The child's lines, end states and the pause and stop controls."""

    def test_progress_lines_update_the_job_and_the_result_counts_outcomes(self):
        rig = Rig(self, lines=[progress(done=1, total=3, item="de", key="title", outcome="written", run="r-1"),
                               "plain text line\n",
                               progress(done=3, total=3, item="de", key="body", outcome="held", words=5)])
        entry = rig.add()
        outcome = rig.run(entry)
        self.assertEqual(outcome.state, st.DONE)
        self.assertEqual(entry.progress["done"], 3)
        self.assertEqual(entry.progress["item"], {"text": "German", "locale": "de", "key": "body"})
        self.assertEqual((outcome.result["written"], outcome.result["held"], outcome.result["backup_run"]),
                         (1, 1, "r-1"))
        # Every line reaches the log, machine lines included.
        self.assertIn("plain text line", rig.lines)
        argv, child_env = rig.calls[0]
        self.assertEqual(argv[:2], ["py", str(Path("/tool/scripts/translate.py"))])
        self.assertIn("--pause-file", argv)
        self.assertEqual(child_env[GO], runner.OWNER_GO_VALUE)
        # The helper's stray click signal (any case) never reaches the child; the job's own click sets it.
        self.assertNotIn("saropa_translate_click", child_env)

    def test_a_resumed_job_counts_every_part_and_a_retried_text_once(self):
        def tally(written, held):
            return runner.CAUSE_PREFIX + (' {"v":1,"code":"run_tally","locale":"de","written":%d,"held":%d,"failed":0}\n'
                                          % (written, held))

        def part(entry, *lines):
            """One part of the job: its child's lines, and the result kept on the job as the service keeps it."""
            rig.process = FakeProcess(lines=lines)
            entry.result = rig.run(entry).result
            return entry.result

        rig = Rig(self)
        entry = rig.add()
        part(entry, progress(item="de", key="a", outcome="written"), progress(item="de", key="b", outcome="held"),
             tally(1, 1))
        # The held text is done again and written; one new text is written.
        second = part(entry, progress(item="de", key="b", outcome="written"),
                      progress(item="de", key="c", outcome="written"), tally(2, 0))
        self.assertEqual((second["written"], second["held"]), (3, 0))
        # A last part with nothing left still reports the totals, and not that nothing was written.
        nothing = runner.CAUSE_PREFIX + ' {"v":1,"code":"all_held","count":1}\n'
        last = part(entry, nothing)
        self.assertEqual((last["written"], last["held"], last["failed"]), (3, 0, 0))
        self.assertEqual(last["causes"], [{"v": 1, "code": "run_tally", "locale": "de", "written": 3, "held": 0,
                                           "failed": 0}])

    def test_a_part_ended_by_force_counts_from_its_progress_lines(self):
        rig = Rig(self, lines=[progress(item="fr", key="a", outcome="written")])
        entry = rig.add()
        # A job paused under an older helper has only the sums.
        entry.result = {"written": 4, "held": 1}
        result = rig.run(entry).result
        self.assertEqual((result["written"], result["held"]), (5, 1))
        self.assertEqual([c["locale"] for c in result["causes"]], ["fr"])

    def test_a_failed_child_says_its_cause(self):
        rig = Rig(self, lines=[runner.CAUSE_PREFIX + ' {"v":1,"code":"ollama_down","detail":"Ollama is not running"}\n'],
                  code=1)
        outcome = rig.run(rig.add())
        self.assertEqual((outcome.state, outcome.cause_code, outcome.cause),
                         (st.FAILED, "ollama_down", "Ollama is not running"))

    def test_the_result_keeps_what_the_screen_that_queued_it_reads(self):
        # Step 5: a screen's translation now runs in the line; its result card, finish notice and Undo This Run read
        # the child's cause and refusal lines, its last plain lines and every part's backup run from the result.
        tally = runner.CAUSE_PREFIX + ' {"v":1,"code":"run_tally","locale":"de","written":1,"held":0,"failed":0}\n'
        refusal = runner.REFUSAL_PREFIX + ' {"model":"qwen","reason":"too big"}\n'
        down = runner.CAUSE_PREFIX + ' {"v":1,"code":"ollama_down","detail":"Ollama is not running"}\n'
        rig = Rig(self, lines=[progress(done=1, total=2, item="de", key="a", outcome="written", run="r-2"), down, tally,
                               refusal, "Traceback line\n"], code=1)
        entry = rig.add()
        # The earlier part of a resumed job named its own backup run.
        entry.result = {"parts": ["r-1"]}
        outcome = rig.run(entry)
        self.assertEqual(outcome.result["parts"], ["r-1", "r-2"])
        self.assertEqual([c["code"] for c in outcome.result["causes"]], ["ollama_down", "run_tally"])
        # A count is never why the run ended: the cause stays the last real one.
        self.assertEqual(outcome.cause_code, "ollama_down")
        self.assertEqual(outcome.result["refusals"], [{"model": "qwen", "reason": "too big"}])
        self.assertEqual(outcome.result["tail"], ["Traceback line"])

    def test_stdout_apart_gives_the_json_document_and_stderr_the_machine_lines(self):
        # Step 6: a preview or a trial queued from a screen reads its rows from the child's --json document (stdout),
        # printed with an indent, while its progress and plain error lines come on stderr.
        rig = Rig(self, lines=['{\n', '  "schema": "run-preview.v1",\n', '  "rows": [1, 2]\n', '}\n'])
        rig.process.stderr = io.StringIO(progress(done=1, total=1, item="de", key="a", outcome="written")
                                         + "a plain note\n")
        outcome = rig.run(rig.add())
        self.assertEqual(outcome.result["json"], {"schema": "run-preview.v1", "rows": [1, 2]})
        self.assertEqual(outcome.result["written"], 1)
        self.assertEqual(outcome.result["tail"], ["a plain note"], "stdout lines are no reason line")
        # Every line of both streams reaches the log.
        self.assertIn('  "schema": "run-preview.v1",', rig.lines)
        self.assertIn("a plain note", rig.lines)

    def test_a_document_too_large_to_journal_is_left_out(self):
        rig = Rig(self, lines=['{"big": "' + "x" * (runner.MAX_JSON_CHARS + 10) + '"}\n'])
        rig.process.stderr = io.StringIO("")
        self.assertIsNone(rig.run(rig.add()).result["json"])

    def test_a_small_last_line_after_large_output_is_still_the_document(self):
        # ``try --partial`` prints its result so far per language: only the last line has to fit the limit.
        rig = Rig(self, lines=['{"big": "' + "x" * runner.MAX_JSON_CHARS + '"}\n', '{"final": true}\n'])
        rig.process.stderr = io.StringIO("")
        self.assertEqual(rig.run(rig.add()).result["json"], {"final": True})

    def test_pause_writes_the_pause_file_for_a_translation(self):
        rig = Rig(self, lines=[runner.CAUSE_PREFIX + ' {"v":1,"code":"run_paused"}\n'], code=1, polls=3)
        entry = rig.add()
        written = []

        def pause():
            if entry.state == st.RUNNING:
                rig.queue.pause(entry.job_id, after_language=True)
            pause_file = rig.folder / "pause" / f"pause_{entry.job_id}.txt"
            if pause_file.exists():
                written.append(pause_file.read_text(encoding="utf-8").strip())

        rig.on_poll = pause
        outcome = rig.run(entry)
        self.assertEqual(outcome.state, st.JOB_PAUSED)
        self.assertEqual(written[-1], runner.PAUSE_AFTER_LANGUAGE)
        self.assertFalse(rig.process.killed)
        # The file is removed once the child has stopped, so a later run never reads an old request.
        self.assertFalse((rig.folder / "pause" / f"pause_{entry.job_id}.txt").exists())

    def test_pause_of_a_kind_without_a_clean_stop_ends_its_tree(self):
        rig = Rig(self, forever=True)
        entry = rig.add(kind=schema.KIND_DOWNLOAD_MODEL, args=("engines", "pull", "qwen"))
        rig.on_poll = lambda: entry.state == st.RUNNING and rig.queue.pause(entry.job_id)
        outcome = rig.run(entry)
        self.assertTrue(rig.process.killed)
        self.assertEqual(outcome.state, st.JOB_PAUSED)
        self.assertNotIn("--pause-file", rig.calls[0][0])

    def test_cancel_ends_the_tree_and_stops_the_job(self):
        rig = Rig(self, forever=True)
        entry = rig.add()
        rig.on_poll = lambda: entry.state == st.RUNNING and rig.queue.cancel(entry.job_id)
        outcome = rig.run(entry)
        self.assertTrue(rig.process.killed)
        self.assertEqual((outcome.state, outcome.result["verdict"]), (st.STOPPED, "stopped"))

    def test_force_stop_ends_the_tree_at_once_and_leaves_the_job_paused(self):
        # A translation (it has a pause file) is still killed without waiting for a clean point, and the job ends
        # paused with reason force_stopped so Resume works; a plain pause would have waited for the child.
        rig = Rig(self, forever=True)
        entry = rig.add()
        rig.on_poll = lambda: entry.state == st.RUNNING and rig.queue.force_stop(entry.job_id)
        outcome = rig.run(entry)
        self.assertTrue(rig.process.killed)
        self.assertEqual((outcome.state, outcome.reason, outcome.result["verdict"]),
                         (st.JOB_PAUSED, q.FORCE_STOPPED, "force_stopped"))

    def test_force_stop_refuses_a_job_that_is_not_running(self):
        rig = Rig(self)
        entry = rig.add()
        rig.queue.pause(entry.job_id)
        with self.assertRaises(q.QueueError):
            rig.queue.force_stop(entry.job_id)

    def test_a_child_that_cannot_start_fails_its_job(self):
        rig = Rig(self)

        def broken(*_args):
            raise OSError("python not found")

        rig.runner.spawn = broken
        outcome = rig.run(rig.add())
        self.assertEqual(outcome.state, st.FAILED)
        self.assertIn("python not found", outcome.cause)


class ServiceTests(unittest.TestCase):
    """The helper runs child jobs one at a time across kinds and holds the line after a stop."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.root = env.temp_dir(self)
        self.process = FakeProcess(lines=[progress(done=2, total=2, outcome="written")])
        self.spawned: list[list[str]] = []

    def daemon(self):
        """A helper over the temp hub folder whose child runner spawns the fake process."""
        # Fix: without a stand-in the helper takes the real machine-wide GPU mutex, so a real model job running on
        # this PC left these tests' translate jobs "queued".
        svc = service.Service(self.root, clock=self.clock,
                              gpu_lock=locks.GpuLock(FreeMutex(), service.daemon_folder(self.root)))

        def spawn(argv, _env, _cwd):
            self.spawned.append(argv)
            return self.process

        svc.children = runner.ChildRunner(svc.queue, python=["py"], spawn=spawn, kill=lambda p: None,
                                          sleep=lambda s: None, pause_folder=self.root / "pause")
        return svc

    def queue_child(self, svc, by="click"):
        """Queue a translate job through the jobs.queue_job action, as the extension sends it."""
        backend = hb.HubBackend(self.root, svc.queue, svc.status, clock=self.clock, agent_env=lambda: [])
        result = backend.act({"kind": "jobs.queue_job", "job_kind": "translate",
                              "command": {"script": "translate", "args": ["run", "demo"]},
                              "project": "demo", "locales": ["de"], "label": "Translate German, demo"})
        return svc.queue.get(result["job_id"])

    def test_a_clicked_job_runs_ends_with_its_result_and_shows_in_the_status(self):
        svc = self.daemon()
        entry = self.queue_child(svc)
        self.assertEqual(entry.job["consent"]["by"], "click")
        svc.tick()
        self.assertEqual(entry.state, st.DONE)
        self.assertEqual(entry.result["written"], 1)
        row = svc.status()["jobs"][0]
        self.assertEqual((row["kind"], row["label"], row["result"]["verdict"]),
                         ("translate", "Translate German, demo", "finished"))
        self.assertTrue(entry.log)
        self.assertEqual(st.check_status(svc.status()), [])

    def test_a_job_without_a_go_ahead_waits_for_it(self):
        svc = self.daemon()
        job = schema.new_child_job(env.owner(surface="extension"), "translate",
                                   {"script": "translate", "args": ["run"]}, self.clock.now(), project="demo")
        entry = svc.queue.add(job)
        block = svc.tick()
        self.assertEqual((block["state"], block["reason"], entry.state), (st.WAITING, "consent", st.QUEUED))
        self.assertEqual(self.spawned, [])

    def test_a_job_running_when_the_helper_stopped_waits_with_the_line_for_resume_line(self):
        svc = self.daemon()
        first = self.queue_child(svc)
        second = self.queue_child(svc)
        svc.queue.set_state(first.job_id, st.RUNNING)
        # The helper dies here; a new one opens the same journal.
        again = self.daemon()
        self.assertEqual(again.queue.hold_after_close(), [first.job_id])
        self.assertEqual(again.queue.entries[first.job_id].reason, q.HELPER_CLOSED)
        block = again.tick()
        self.assertEqual((block["state"], block["reason"]), (st.WAITING, "line_held"))
        # Not even the job behind it starts.
        self.assertEqual((again.queue.entries[second.job_id].state, self.spawned), (st.QUEUED, []))
        # A third start still holds: the hold is journaled, not only in memory.
        third = self.daemon()
        self.assertTrue(third.queue.line_held())
        backend = hb.HubBackend(self.root, third.queue, third.status, clock=self.clock, agent_env=lambda: [])
        self.assertEqual(backend.act({"kind": "jobs.resume_line"}), {"resumed": [first.job_id]})
        self.assertFalse(third.queue.line_held())
        third.tick()
        self.assertEqual(third.queue.entries[first.job_id].state, st.DONE)

    def test_queue_job_action_is_checked(self):
        self.assertEqual(api.check_action({"kind": "jobs.queue_job", "job_kind": "translate",
                                           "command": {"script": "translate", "args": ["run"]}}), [])
        self.assertTrue(api.check_action({"kind": "jobs.queue_job", "job_kind": "strings", "command": {}}))
        self.assertTrue(api.check_action({"kind": "jobs.pause", "job_id": "j", "after_language": "yes"}))
        # A request cannot bring its own owner record or go-ahead.
        self.assertTrue(api.check_action({"kind": "jobs.queue_job", "job_kind": "translate", "command": {},
                                          "owner": {}}))

    def test_a_step_that_runs_by_itself_is_queued_with_the_schedules_go_ahead(self):
        # Step 8: the steps after translation run by the owner's own switch, so their child gets no owner go-ahead;
        # a client may ask for that, never for an agent's consent.
        action = {"kind": "jobs.queue_job", "job_kind": "after_run", "consent": "schedule",
                  "command": {"script": "translate", "args": ["after_run", "D:/p", "run-auto", "--json"]}}
        self.assertEqual(api.check_action(action), [])
        job = api.job_from_queue_job_action(action, env.owner(surface="extension"), env.fake_clock().now())
        self.assertEqual(job["consent"]["by"], "schedule")
        self.assertNotIn(GO, runner.job_env(job, {"PATH": "x", GO: "run-it"}))
        self.assertTrue(api.check_action({**action, "consent": "agent"}))
        clicked = api.job_from_queue_job_action({**action, "consent": "click"},
                                                env.owner(surface="extension"), env.fake_clock().now())
        self.assertEqual(clicked["consent"]["by"], "click")

    def test_the_journal_never_holds_progress_ticks(self):
        svc = self.daemon()
        self.queue_child(svc)
        svc.tick()
        events = [json.loads(line)["event"] for line in
                  (svc.folder / service.JOURNAL).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events, [jn.JOB_ADDED, jn.JOB_STATE, jn.JOB_STATE])


class KillTreeExitTests(unittest.TestCase):
    """taskkill's "no such process" (128) is not a failure worth an errors.log entry; a refusal still is."""

    def run_kill(self, code: int) -> bool:
        """Run kill_tree on a fake live child with taskkill answering *code*; True when errors.log got an entry."""
        import tempfile
        from types import SimpleNamespace
        from unittest import mock
        import log_layout
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {log_layout.LOG_DIR_ENV: tmp}):
            child = SimpleNamespace(pid=4242, poll=lambda: None)
            with mock.patch.object(runner.sys, "platform", "win32"), \
                    mock.patch.object(runner.subprocess, "run", return_value=SimpleNamespace(returncode=code, stderr=b"x")):
                runner.kill_tree(child)
            return (Path(tmp) / "errors.log").exists()

    def test_already_gone_is_not_recorded(self):
        """Exit 128 (no such process) and 0 leave no entry."""
        self.assertFalse(self.run_kill(128))
        self.assertFalse(self.run_kill(0))

    def test_a_refusal_is_recorded(self):
        """Exit 1 (access denied) is still evidence."""
        self.assertTrue(self.run_kill(1))


if __name__ == "__main__":
    unittest.main()
