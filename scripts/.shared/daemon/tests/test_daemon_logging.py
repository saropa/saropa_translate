"""Logging and useful errors in the background helper (owner: "no logging exposed", "not useful errors").

Covers: the transient back-off with its cause and retry time on the job and
in the status, each job's run log (opened at start, path on the job, closed
with the outcome), a crashing poll that is logged and survived, a server
failure logged with a reference, the plain agent refusal, and the Logs views
answering only ids from the current listing.

Every folder is temporary (``_isolation`` points the log folder at one);
fake clock, fake signals and fake run parts, so no model, socket or engine.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests"), str(_SHARED / "commands")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import io  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import unittest  # noqa: E402
from datetime import timedelta  # noqa: E402
from unittest import mock  # noqa: E402

import log_layout  # noqa: E402
from daemon import api, logs_view, schema, server, service, worker  # noqa: E402
from daemon import clock as _clock  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import scheduler as sch  # noqa: E402
from daemon import settings as cfg  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import status as st  # noqa: E402

PORT = 8765
HOST = f"127.0.0.1:{PORT}"


def items(n: int) -> list[worker.Item]:
    """*n* strings with distinct hashes."""
    return [worker.Item("fr", f"k{i:02d}", "s", f"h{i}", "c") for i in range(n)]


class Gpu:
    """A GpuLock stand-in that is always free."""

    last = "acquired"

    def acquire(self, timeout_ms=0):
        """Always taken."""
        return True

    def release(self):
        """Nothing to free."""


class HelperRig(unittest.TestCase):
    """A service with fake parts; the engine's answer per call is set by each test."""

    def setUp(self):
        """Temporary hub folder, fake clock and signals, quiet Python logging."""
        self.root = env.temp_dir(self)
        self.clock = env.fake_clock()
        self.signals = sg.FakeSignals(self.clock)
        self.answers: list = []
        # Python logging goes to stderr in the helper; tests keep it off the console.
        logging.getLogger("saropa").setLevel(logging.CRITICAL)
        self.addCleanup(logging.getLogger("saropa").setLevel, logging.NOTSET)

        def translate(job, item):
            self.clock.advance(1)
            answer = self.answers.pop(0) if self.answers else worker.Outcome(worker.OUT_OK, value="v")
            if isinstance(answer, BaseException):
                raise answer
            return answer

        run = service.RunParts(translate, lambda job, loc, vals: {}, lambda job: items(3))
        self.svc = service.Service(self.root, clock=self.clock, signals=self.signals, parts=run,
                                   settings_loader=lambda: cfg.resolve({}), keep_awake=sch.FakeKeepAwake(),
                                   gpu_lock=Gpu(), nightly=env.temp_dir(self))

    def warm(self, minutes=6):
        """Quiet readings for the timed admission rules."""
        end = self.clock.now() + timedelta(minutes=minutes)
        while self.clock.now() < end:
            self.svc.history.add(self.signals.read())
            self.clock.advance(2)

    def add(self) -> str:
        """Queue one owner job that may run now."""
        return self.svc.queue.add(env.job(self.clock.now(), window="now")).job_id


class TransientBackoffTests(HelperRig):
    """An engine failure keeps its cause, waits a growing time, and the status says so."""

    def test_cause_retry_time_and_waiting_status(self):
        """Fix: the cause was dropped and the helper showed idle; now waiting with reason retry and the time."""
        job_id = self.add()
        self.warm()
        cause = "Ollama request failed: connection refused at 127.0.0.1:11434"
        self.answers = [worker.Outcome(worker.OUT_TRANSIENT, finding=cause)]
        block = self.svc.tick()
        entry = self.svc.queue.get(job_id)
        self.assertEqual((entry.state, entry.reason), (st.QUEUED, worker.TRANSIENT))
        self.assertEqual(entry.cause, cause)
        self.assertEqual(entry.retries, 1)
        waited = (_clock.parse(entry.retry_at) - self.clock.now()).total_seconds()
        self.assertAlmostEqual(waited, worker.RETRY_FIRST_SECONDS, delta=1)
        self.assertEqual((block["state"], block["reason"]), (st.WAITING, "retry"))
        self.assertEqual(block["reason_params"]["cause"], cause)
        self.assertIn(cause, block["reason_text"])
        self.assertEqual(st.check_status(self.svc.status()), [])
        row = self.svc.status()["jobs"][0]
        self.assertEqual((row["cause"], row["retry_at"], row["retries"]), (cause, entry.retry_at, 1))
        # Inside the back-off the next poll does not run it: still waiting, no engine call.
        self.answers = [AssertionError("must not run during the back-off")]
        self.assertEqual(self.svc.tick()["reason"], "retry")
        # After the wait it runs; a second failure doubles the wait.
        self.answers = [worker.Outcome(worker.OUT_TRANSIENT, finding=cause)]
        self.clock.advance(worker.RETRY_FIRST_SECONDS + 1)
        self.svc.tick()
        entry = self.svc.queue.get(job_id)
        self.assertEqual(entry.retries, 2)
        waited = (_clock.parse(entry.retry_at) - self.clock.now()).total_seconds()
        self.assertAlmostEqual(waited, 2 * worker.RETRY_FIRST_SECONDS, delta=1)

    def test_bounded_doubling(self):
        """15 s doubling, never above 5 minutes."""
        self.assertEqual(worker.retry_delay(0), 15)
        self.assertEqual(worker.retry_delay(1), 30)
        self.assertEqual(worker.retry_delay(50), worker.RETRY_MAX_SECONDS)

    def test_run_now_skips_the_backoff_and_survives_a_restart(self):
        """The back-off is journaled (a restart keeps it); Run now clears it."""
        job_id = self.add()
        self.warm()
        self.answers = [worker.Outcome(worker.OUT_TRANSIENT, finding="timeout")]
        self.svc.tick()
        again = q.JobQueue.open(self.svc.queue.journal.path, self.clock)
        self.assertTrue(again.get(job_id).retry_at)
        self.svc.queue.run_now(job_id)
        self.assertIsNone(self.svc.queue.get(job_id).retry_at)
        self.assertEqual(self.svc.queue.retry_waiting(self.clock.now()), [])


class JobRunLogTests(HelperRig):
    """Each run writes a dated log, live; its path is on the job; it closes with the outcome."""

    def test_done_run_log(self):
        """A finished job's log is listed as done and its path is in the status row."""
        job_id = self.add()
        self.warm()
        self.svc.tick()
        row = self.svc.status()["jobs"][0]
        path = Path(row["log"])
        self.assertTrue(path.is_file())
        self.assertRegex(path.name, r"^\d{8}_\d{6}_helper_translate(_\d+)?\.log$")
        text = path.read_text(encoding="utf-8")
        self.assertIn(job_id, text)
        self.assertIn("fr k00: ok", text)
        self.assertEqual(log_layout.describe(path)["outcome"], "done")

    def test_failed_run_has_traceback_cause_and_red_outcome(self):
        """An engine crash is in the log with its traceback; the job's cause names it."""
        job_id = self.add()
        self.warm()
        self.answers = [RuntimeError("engine fell over")]
        self.svc.tick()
        entry = self.svc.queue.get(job_id)
        self.assertEqual(entry.state, st.FAILED)
        self.assertEqual(entry.cause, "RuntimeError: engine fell over")
        text = Path(entry.log).read_text(encoding="utf-8")
        self.assertIn("Traceback", text)
        self.assertIn("engine fell over", text)
        self.assertEqual(log_layout.describe(Path(entry.log))["outcome"], "failed")
        # The daemon log has the message and the traceback, not only the type name.
        lines = [json.loads(line) for line in self.svc.log.path_for(self.clock.now()).read_text("utf-8").splitlines()]
        errors = [r for r in lines if r["event"] == "job_error"]
        self.assertEqual(errors[-1]["message"], "engine fell over")
        self.assertIn("Traceback", errors[-1]["traceback"])
        # An error with no known cause has no code: the dashboard shows the line as it is.
        self.assertIsNone(entry.cause_code)

    def test_known_cause_travels_as_a_code_to_the_dashboard_view(self):
        """A full disk fails the job with its stable code, which the jobs view passes on to be worded."""
        import errno
        from hub.report import ops_views
        job_id = self.add()
        self.warm()
        self.answers = [OSError(errno.ENOSPC, "No space left on device")]
        self.svc.tick()
        entry = self.svc.queue.get(job_id)
        self.assertEqual((entry.state, entry.cause_code), (st.FAILED, "disk_full"))
        # The view keeps the code beside the raw line (the line is the fallback for a code with no sentence).
        view = ops_views.jobs_view({"generated_at": "t", "alerts": [], "jobs": [
            {"job_id": job_id, "project": "p", "locales": ["fr"], "state": "failed", "done": 0, "failed": 0,
             "total": 1, "updated_at": "t", "cause": entry.cause, "cause_code": entry.cause_code}]})
        self.assertEqual(view["jobs"][0]["cause_code"], "disk_full")
        self.assertEqual(view["jobs"][0]["cause"], entry.cause)

    def test_agent_refusal_is_named_with_its_fix(self):
        """A helper started from an agent session: the job's cause names the variable and the fix."""
        from hub.engines.gate import NoGoAhead
        job_id = self.add()
        self.warm()
        self.answers = [NoGoAhead("agent environment variables are present")]
        # Exactly one agent variable (a test run inside an agent session has more); the rest of the environment,
        # the temporary log folder included, stays.
        import os
        from hub.engines.gate import agent_variables
        found = set(agent_variables(os.environ))
        kept = {k: v for k, v in os.environ.items() if k not in found}
        with mock.patch.dict("os.environ", {**kept, "CLAUDECODE": "1"}, clear=True):
            self.svc.tick()
        cause = self.svc.queue.get(job_id).cause
        # No variable name is shown; the step is a button on the screen, and the sentence names where it is.
        self.assertNotIn("CLAUDECODE", cause)
        self.assertIn("Stop Background Helper in This PC > Background Helper", cause)


# The two refusal sentences, word for word; extension/src/pageGate.ts agentRefusalText returns the same two.
HELPER_REFUSAL = ("The background helper cannot run this job: it was started from an AI agent session, which may not run "
                  "translation. Press Stop Background Helper in This PC > Background Helper, then start the job again.")
TERMINAL_REFUSAL = ("The job was not queued: it came from an AI agent session, which may not queue translation. "
                    "Queue it from VS Code or from your own terminal instead.")


class AgentRefusalTextTests(unittest.TestCase):
    """The owner-record refusal says which variable and what to do; the gate still refuses."""

    def test_record_made_in_an_agent_session(self):
        """A dashboard record with an agent variable is refused with the plain sentence."""
        rec = schema.owner_record("dashboard", env.START, agent_env=["CLAUDE_AGENT_SDK_VERSION"],
                                  session_verified=True)
        problems = schema.check_owner(rec)
        self.assertEqual(len(problems), 1)
        # The same sentence the extension twin (pageGate.ts agentRefusalText) pins; no variable name, one period.
        self.assertEqual(problems[0], HELPER_REFUSAL)
        self.assertNotIn("CLAUDE_AGENT_SDK_VERSION", problems[0])
        self.assertFalse(problems[0].endswith(".."))
        cli = schema.check_owner(schema.owner_record("cli", env.START, agent_env=["A", "B"]))
        self.assertEqual(cli[0], TERMINAL_REFUSAL)
        # Any number of variables gives the same sentence.
        self.assertEqual(schema.agent_refusal(["A", "B", "C", "D", "E"], helper=False), TERMINAL_REFUSAL)


class TickCrashTests(unittest.TestCase):
    """A poll that raises is logged with its traceback, the helper waits and goes on."""

    def test_crash_logged_backed_off_and_survived(self):
        """Two failing polls then a stop: both reported, pauses 5 s then 10 s."""
        import cmd_daemon

        class Svc:
            """A service whose poll fails twice, then the person presses Ctrl+C."""

            def __init__(self):
                self.calls, self.reports = 0, []

            def tick(self):
                self.calls += 1
                if self.calls <= 2:
                    raise ValueError("settings damaged")
                raise KeyboardInterrupt

            def report(self, level, event, exc, **fields):
                self.reports.append((level, event, str(exc), fields))

        svc, pauses = Svc(), []
        with self.assertRaises(KeyboardInterrupt):
            cmd_daemon._tick_forever(svc, sleep=pauses.append, poll=0)
        self.assertEqual(pauses, [5.0, 10.0])
        self.assertEqual([r[1] for r in svc.reports], ["tick_error", "tick_error"])
        self.assertEqual(svc.reports[0][2], "settings damaged")

    def test_report_writes_daemon_log_and_stderr(self):
        """Service.report: message and traceback in the daemon log, and one record on Python logging."""
        root = env.temp_dir(self)
        svc = service.Service(root, clock=env.fake_clock(), settings_loader=lambda: cfg.resolve({}),
                              nightly=env.temp_dir(self))
        try:
            raise OSError("disk full")
        except OSError as exc:
            with self.assertLogs("saropa.daemon", level="ERROR") as seen:
                svc.report("error", "tick_error", exc, retry_seconds=5)
        record = json.loads(svc.log.path_for(svc.clock.now()).read_text("utf-8").splitlines()[-1])
        self.assertEqual((record["event"], record["message"]), ("tick_error", "disk full"))
        self.assertIn("Traceback", record["traceback"])
        self.assertIn("disk full", seen.output[0])


class ServerErrorTests(unittest.TestCase):
    """An unexpected failure answering a request is logged with method, path and a reference."""

    def test_failure_logged_and_answer_names_the_reference(self):
        """The answer stays generic; the reference matches the log; the token never reaches it."""
        class Broken:
            def status(self):
                raise KeyError("status_missing")

        seen = []
        session = server.Session(env.fake_clock(), token="tok-123")
        app = server.App(Broken(), session, PORT, on_error=lambda *a: seen.append(a))
        resp = app.handle(server.Request("GET", "/api/status?x=1", {"host": HOST, api.TOKEN_HEADER.lower(): "tok-123"}))
        self.assertEqual(resp.status, 500)
        body = json.loads(resp.body)
        method, path, reference, exc = seen[0]
        self.assertEqual((method, path), ("GET", "/api/status"))
        self.assertIsInstance(exc, KeyError)
        self.assertIn(reference, body["error"]["problems"][0])
        self.assertNotIn("tok-123", json.dumps(seen, default=str))


class LogsViewTests(unittest.TestCase):
    """The Logs views list the logs and read one by its listing id only."""

    def setUp(self):
        """One done and one failed log in a temporary reports folder."""
        self.reports = env.temp_dir(self)
        with log_layout.open_log(self.reports, "helper_translate", project="demo") as log:
            log.line("hello")
        self.failed = log_layout.open_log(self.reports, "ollama_requests")
        self.failed.line("refused")
        self.failed.close(1, "connection refused")
        session = server.Session(env.fake_clock(), token="tok-123")
        reports = self.reports

        class Backend:
            """The two log methods of HubBackend over the temporary folder."""

            def logs(self):
                return {"folders": [str(reports)], "logs": logs_view.listing([reports])}

            def log(self, wanted, offset):
                return logs_view.read([reports], wanted, offset)

        self.app = server.App(Backend(), session, PORT)

    def get(self, target):
        """One GET with the token."""
        resp = self.app.handle(server.Request("GET", target, {"host": HOST, api.TOKEN_HEADER.lower(): "tok-123"}))
        return resp.status, json.loads(resp.body)

    def test_listing_and_read_by_id(self):
        """Newest first, with outcomes; a listed id reads its text and gives the next offset."""
        status, view = self.get("/api/view/logs")
        self.assertEqual(status, 200)
        outcomes = sorted(row["outcome"] for row in view["logs"])
        self.assertEqual(outcomes, ["done", "failed"])
        row = next(r for r in view["logs"] if r["outcome"] == "failed")
        status, one = self.get(f"/api/view/log?id={row['id']}&offset=0")
        self.assertEqual(status, 200)
        self.assertIn("refused", one["text"])
        self.assertGreater(one["offset"], 0)
        # A short log is read whole, so the page shows no "newest part only" note.
        self.assertFalse(one["cut"])
        # Asked again from that offset: nothing new.
        status, tail = self.get(f"/api/view/log?id={row['id']}&offset={one['offset']}")
        self.assertEqual(tail["text"], "")

    def test_long_log_first_read_is_cut(self):
        """A first read of a log longer than one read starts at its newest part and says so (cut)."""
        with log_layout.open_log(self.reports, "long_run") as log:
            # Lines past one read's size, so the top of the file cannot be in the first answer.
            for n in range(logs_view.READ_BYTES // 40 + 10):
                log.line(f"line {n:06d} " + "x" * 30)
        row = next(r for r in logs_view.listing([self.reports]) if r["what"] == "long_run")
        one = logs_view.read([self.reports], row["id"], 0)
        self.assertTrue(one["cut"])
        self.assertNotIn("line 000000 ", one["text"])
        # A later read from an offset is never a cut first read.
        self.assertFalse(logs_view.read([self.reports], row["id"], one["offset"])["cut"])

    def test_unknown_ids_and_paths_are_refused(self):
        """A path, a guess or a bad offset is never read."""
        outside = self.reports.parent / "secret.log"
        for wanted in (str(outside), "../../secret", logs_view.log_id(outside), "0" * 16, ""):
            status, body = self.get(f"/api/view/log?id={wanted}")
            self.assertEqual(status, 404, wanted)
            self.assertEqual(body["error"]["code"], api.ERR_NOT_FOUND)
        status, _ = self.get("/api/view/log?id=x&offset=minus")
        self.assertEqual(status, 400)


class ZonedFormatterTests(unittest.TestCase):
    """The helper's log lines carry the UTC offset so they order against the extension's log."""

    def test_the_time_ends_with_an_offset(self):
        import cmd_daemon
        record = logging.LogRecord("saropa.daemon", logging.INFO, __file__, 1, "hello", None, None)
        line = cmd_daemon._ZonedFormatter("%(asctime)s %(levelname)s %(message)s").format(record)
        self.assertRegex(line, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} [+-]\d{4} INFO hello$")


if __name__ == "__main__":
    unittest.main()
