"""Tests for the command line joining the one line (Activity plan Step 9, ``daemon/cli_queue.py``).

Why: a translation typed in a terminal must wait its turn in the background helper's line like a click, never load a
second model beside a running job, and carry the owner's go-ahead only when that shell had it at submission (plan
5.7). The helper, its start and the clock are fakes: hub tests block sockets and subprocesses, and no test may reach a
real helper (``_isolation`` sets ``SAROPA_TRANSLATE_NO_QUEUE``; these tests pass their own environment).
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import os  # noqa: E402
import unittest  # noqa: E402

from daemon import api, cli_queue, runner, schema, service  # noqa: E402
from daemon import hub_backend as hb  # noqa: E402

GO = {"PATH": "x", cli_queue.OWNER_GO_ENV: cli_queue.OWNER_GO_VALUE}


class FakeHelper:
    """A helper that answers from a script of status documents and records the actions sent."""

    def __init__(self, up=True, statuses=None, answer=None):
        self.up = up
        self.statuses = list(statuses or [])
        self.actions: list[dict] = []
        self.answer = answer or {"ok": True, "result": {"job_id": "j1", "state": "queued", "position": 1}}

    def status(self):
        if not self.up:
            return None
        return self.statuses.pop(0) if len(self.statuses) > 1 else (self.statuses[0] if self.statuses else {"jobs": []})

    def act(self, action):
        self.actions.append(dict(action))
        return self.answer


def route(args, helper, environ=GO, **kw):
    """Run ``route`` for ``translate.py <args>`` with fakes; returns (code, args, printed lines)."""
    lines: list[str] = []
    code, rest = cli_queue.route(args[0], list(args[1:]), hub_root=Path("/hub"), scripts=Path("/tool/scripts"),
                                 environ=environ, client=helper, out=lines.append, err=lines.append,
                                 sleep=lambda _s: None, **kw)
    return code, rest, lines


class KindTests(unittest.TestCase):
    """Which commands join the line: the same ones the screens queue."""

    def test_job_kind_commands_and_the_rest(self):
        kind = cli_queue.queue_kind
        self.assertEqual(kind("run", ["demo", "--locale", "de"]), "translate")
        self.assertEqual(kind("redo", ["run", "demo", "--select", "x"]), "redo")
        self.assertEqual(kind("bench_run", ["--size", "s"]), "compare")
        self.assertEqual(kind("bench_speed", ["--slots", "1"]), "speed_test")
        self.assertEqual(kind("engines", ["pull", "qwen"]), "download_model")
        self.assertEqual(kind("engines", ["ollama", "update"]), "install_engine")
        self.assertEqual(kind("llamacpp", ["download", "--quant", "Q4"]), "download_model")
        self.assertEqual(kind("semantic_check", ["--project", "demo"]), "meaning_check")
        for name, args in (("run", ["demo", "--dry-run"]), ("run", ["--help"]), ("bench_speed", ["--report", "x"]),
                           ("engines", ["ollama", "start"]), ("after_run", ["demo", "run-auto"]), ("status", [])):
            self.assertIsNone(kind(name, args), (name, args))
        # A value after "--" that looks like a flag is a value.
        self.assertEqual(kind("run", ["demo", "--key", "--", "--dry-run"]), "translate")

    def test_project_and_languages(self):
        self.assertEqual(cli_queue.project_of("translate", ["demo", "--locale", "de"]), "demo")
        self.assertEqual(cli_queue.project_of("redo", ["run", "demo"]), "demo")
        self.assertEqual(cli_queue.project_of("meaning_check", ["--project", "demo"]), "demo")
        self.assertIsNone(cli_queue.project_of("compare", ["--size", "s"]))
        self.assertEqual(cli_queue.locales_of(["x", "--locale", "de", "--locale=fr", "--locales", "it,es"]), ["de", "fr", "it", "es"])


class RouteTests(unittest.TestCase):
    """Submission, following, and what stays in the terminal's own process."""

    def test_a_translation_with_the_go_ahead_is_queued_with_terminal_consent_and_followed(self):
        folder = env.temp_dir(self)
        log = folder / "run.log"
        log.write_text("line one\nline two\n", encoding="utf-8")
        done = {"jobs": [{"job_id": "j1", "state": "done", "log": str(log), "result": {"code": 0}}]}
        helper = FakeHelper(statuses=[{"jobs": []}, done])
        code, rest, lines = route(["run", "demo", "--locale", "de"], helper)
        self.assertEqual(code, cli_queue.EXIT_OK)
        sent = helper.actions[0]
        self.assertEqual((sent["kind"], sent["job_kind"], sent["consent"]), ("jobs.queue_job", "translate", "terminal"))
        self.assertEqual(sent["command"], {"script": "translate", "args": ["run", "demo", "--locale", "de"]})
        self.assertEqual((sent["project"], sent["locales"]), ("demo", ["de"]))
        # The child's own output reaches the terminal, from the job's log.
        self.assertIn("line one", lines)
        self.assertIn("line two", lines)

    def test_detach_returns_once_queued(self):
        helper = FakeHelper()
        code, rest, _ = route(["engines", "pull", "qwen", "--detach"], helper)
        self.assertEqual(code, cli_queue.EXIT_OK)
        self.assertEqual(helper.actions[0]["command"]["args"], ["engines", "pull", "qwen"], "--detach never reaches the command")

    def test_a_failed_job_returns_the_childs_exit_code(self):
        failed = {"jobs": [{"job_id": "j1", "state": "failed", "cause": "Ollama is not running.", "result": {"code": 3}}]}
        code, _, lines = route(["run", "demo"], FakeHelper(statuses=[{"jobs": []}, failed]))
        self.assertEqual(code, 3)
        self.assertTrue(any("Ollama is not running." in line for line in lines))

    def test_ctrl_c_stops_that_job(self):
        class Interrupting(FakeHelper):
            def status(self):
                raise KeyboardInterrupt

        helper = Interrupting()
        # The first status (is the helper up?) must answer; the follow loop is interrupted.
        calls = {"n": 0}
        real = helper.status

        def status():
            calls["n"] += 1
            return {"jobs": []} if calls["n"] == 1 else real()

        helper.status = status
        code, _, _ = route(["run", "demo"], helper)
        self.assertEqual(code, cli_queue.EXIT_STOPPED)
        self.assertEqual(helper.actions[-1], {"kind": "jobs.cancel", "job_id": "j1"})

    def test_without_the_go_ahead_or_from_an_agent_the_command_runs_here_and_refuses_by_itself(self):
        helper = FakeHelper()
        code, rest, _ = route(["run", "demo"], helper, environ={"PATH": "x"})
        self.assertIsNone(code)
        code, rest, _ = route(["run", "demo"], helper, environ={**GO, "CLAUDECODE": "1"})
        self.assertIsNone(code)
        self.assertEqual(helper.actions, [], "nothing reached the line")

    def test_the_helpers_child_the_editor_and_tests_run_here(self):
        helper = FakeHelper()
        code, rest, _ = route(["run", "demo", "--no-queue"], helper, environ={**GO, cli_queue.NO_QUEUE_ENV: "1"})
        self.assertIsNone(code)
        self.assertEqual(rest, ["demo"])
        self.assertEqual(helper.actions, [])
        # The runner sets it for every child it starts.
        self.assertEqual(runner.job_env({"consent": {"by": "click"}}, {"PATH": "x"})[cli_queue.NO_QUEUE_ENV], "1")
        self.assertEqual(os.environ.get(cli_queue.NO_QUEUE_ENV), "1", "_isolation keeps every test off the helper")

    def test_no_queue_runs_here_unless_a_job_runs_in_the_line(self):
        idle = FakeHelper(statuses=[{"jobs": [{"job_id": "q", "state": "queued"}]}])
        code, rest, _ = route(["run", "demo", "--no-queue"], idle)
        self.assertIsNone(code)
        self.assertEqual(rest, ["demo"])
        busy = FakeHelper(statuses=[{"jobs": [{"job_id": "r", "state": "running", "label": "Translating demo"}]}])
        code, _, lines = route(["run", "demo", "--no-queue"], busy)
        self.assertEqual(code, cli_queue.EXIT_REFUSED)
        self.assertTrue(any("run without --no-queue" in line for line in lines))
        # With no helper at all there is no line to wait for.
        code, _, _ = route(["run", "demo", "--no-queue"], FakeHelper(up=False))
        self.assertIsNone(code)

    def test_a_helper_that_is_not_running_is_started_then_used(self):
        started: list[bool] = []
        helper = FakeHelper(up=False)

        def start():
            started.append(True)
            helper.up = True

        code, _, _ = route(["engines", "pull", "qwen", "--detach"], helper, start=start)
        self.assertEqual((code, started), (cli_queue.EXIT_OK, [True]))

    def test_a_helper_that_never_answers_fails_with_the_way_out(self):
        ticks = iter(range(0, 1000, 10))
        code, _, lines = route(["run", "demo"], FakeHelper(up=False), start=lambda: None, clock=lambda: float(next(ticks)))
        self.assertEqual(code, cli_queue.EXIT_FAILED)
        self.assertTrue(any("--no-queue" in line for line in lines))

    def test_a_refusal_says_why(self):
        helper = FakeHelper(answer={"ok": False, "error": {"code": "refused", "problems": ["job_kind: bad"]}})
        code, _, lines = route(["run", "demo"], helper)
        self.assertEqual(code, cli_queue.EXIT_REFUSED)
        self.assertTrue(any("job_kind: bad" in line for line in lines))


class ConsentTests(unittest.TestCase):
    """Plan 5.7: a terminal's job is recorded as the owner's at the terminal, and its child alone gets the go-ahead."""

    def test_terminal_consent_needs_the_cli_owner_record(self):
        action = {"kind": "jobs.queue_job", "job_kind": "translate", "consent": "terminal",
                  "command": {"script": "translate", "args": ["run", "demo"]}}
        self.assertEqual(api.check_action(action), [])
        job = api.job_from_queue_job_action(action, schema.owner_record("cli", env.fake_clock().now()), env.fake_clock().now())
        self.assertEqual((job["consent"]["by"], job["consent"]["surface"]), ("terminal", "cli"))
        self.assertEqual(runner.job_env(job, {"PATH": "x"})[runner.OWNER_GO_ENV], runner.OWNER_GO_VALUE)
        # An agent's consent is never something a client asks for.
        self.assertTrue(api.check_action({**action, "consent": "agent"}))

    def test_the_helper_records_a_terminal_job_as_the_owners_at_the_terminal(self):
        root = env.temp_dir(self)
        svc = service.Service(root, clock=env.fake_clock())
        backend = hb.HubBackend(root, svc.queue, svc.status, clock=env.fake_clock(), agent_env=lambda: [])
        result = backend.act({"kind": "jobs.queue_job", "job_kind": "translate", "consent": "terminal",
                              "command": {"script": "translate", "args": ["run", "demo"]}})
        job = svc.queue.get(result["job_id"]).job
        self.assertEqual((job["owner"]["surface"], job["consent"]["by"]), ("cli", "terminal"))
        clicked = backend.act({"kind": "jobs.queue_job", "job_kind": "translate",
                               "command": {"script": "translate", "args": ["run", "demo"]}})
        self.assertEqual(svc.queue.get(clicked["job_id"]).job["owner"]["surface"], "dashboard")

    def test_a_failing_acceptance_record_does_not_fail_an_accepted_job(self):
        """The job is already in the line; a log write that raises must not turn the answer into an error."""
        root = env.temp_dir(self)
        svc = service.Service(root, clock=env.fake_clock())

        def broken(_action, _entry, _position):
            raise OSError("log not writable")

        backend = hb.HubBackend(root, svc.queue, svc.status, clock=env.fake_clock(), agent_env=lambda: [],
                                on_accepted=broken)
        with self.assertLogs(level="ERROR"):
            result = backend.act({"kind": "jobs.queue_job", "job_kind": "translate", "consent": "terminal",
                                  "command": {"script": "translate", "args": ["run", "demo"]}})
        self.assertIsNotNone(svc.queue.get(result["job_id"]))


if __name__ == "__main__":
    unittest.main()
