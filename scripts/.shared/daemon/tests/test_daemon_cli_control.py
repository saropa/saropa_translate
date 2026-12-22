"""Tests for headless helper control (``daemon/cli_control.py``): ``daemon jobs``, ``daemon logs``, ``daemon proposals``.

Why: every job control and proposal decision the dashboard offers must be reachable from a terminal, with stable exit
codes and plain failures. The helper is an in-process fake with the same ``status`` / ``act`` methods as
``cli_queue.HelperClient`` (hub tests block sockets), so nothing here reaches a real helper or starts a model.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests"), str(_SHARED / "commands")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env  # noqa: E402,F401

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from daemon import api, cli_control as cc, cli_queue  # noqa: E402
import cmd_daemon  # noqa: E402


class FakeHelper:
    """Answers status and actions from scripts and records every action sent."""

    def __init__(self, jobs=None, up=True, failure=None, answer=None):
        self.jobs = jobs or []
        self.up = up
        self.failure = failure
        self.answer = answer
        self.actions: list[dict] = []

    def status(self):
        return {"jobs": self.jobs} if self.up else None

    def act(self, action):
        self.actions.append(dict(action))
        if not self.up:
            return None
        if self.answer is not None:
            return self.answer
        # The real helper answers a success with the bare result, a failure with the envelope (server._action).
        return {"job_id": action.get("job_id", "j1"), "state": "paused"}


GO = {"PATH": "x", cli_queue.OWNER_GO_ENV: cli_queue.OWNER_GO_VALUE}


def drive(argv, helper, root=None, polls=None, environ=GO):
    """Parse ``daemon <argv>`` with the real parser and run it; returns (code, stdout lines, stderr lines)."""
    args = cmd_daemon._parser().parse_args(argv)
    out: list[str] = []
    err: list[str] = []
    code = cc.run(args, Path(root or tempfile.mkdtemp()), client=helper, out=out.append, err=err.append,
                  sleep=lambda _s: None, polls=polls, environ=environ)
    return code, out, err


JOB = {"job_id": "j1", "state": "queued", "project": "demo", "locales": ["de"], "done": 1, "total": 5,
       "priority": 3}


class JobTests(unittest.TestCase):
    def test_list_and_filter_and_json(self):
        helper = FakeHelper(jobs=[JOB, {**JOB, "job_id": "j2", "state": "running"}])
        code, out, _ = drive(["jobs", "list", "--state", "running", "--json"], helper)
        self.assertEqual(code, cc.EXIT_OK)
        self.assertEqual([j["job_id"] for j in json.loads(out[0])["jobs"]], ["j2"])
        code, out, _ = drive(["jobs", "list"], helper)
        self.assertEqual(len(out[0].splitlines()), 2)

    def test_show_known_and_unknown(self):
        helper = FakeHelper(jobs=[JOB])
        self.assertEqual(drive(["jobs", "show", "j1", "--json"], helper)[0], cc.EXIT_OK)
        code, out, _ = drive(["jobs", "show", "zz", "--json"], helper)
        self.assertEqual(code, cc.EXIT_NOT_FOUND)
        self.assertFalse(json.loads(out[0])["ok"])

    def test_each_control_sends_its_action(self):
        wanted = {
            ("pause", "j1"): {"kind": "jobs.pause", "job_id": "j1"},
            ("pause", "j1", "--after-language"): {"kind": "jobs.pause", "job_id": "j1", "after_language": True},
            ("resume", "j1"): {"kind": "jobs.resume", "job_id": "j1"},
            ("kill", "j1"): {"kind": "jobs.kill", "job_id": "j1"},
            ("run-now", "j1"): {"kind": "jobs.run_now", "job_id": "j1"},
            ("set-priority", "j1", "7"): {"kind": "jobs.priority", "job_id": "j1", "priority": 7},
            ("reorder", "j1", "0"): {"kind": "jobs.reorder", "job_id": "j1", "position": 0},
            ("resume-line",): {"kind": "jobs.resume_line"},
            ("cancel", "j1", "--yes"): {"kind": "jobs.cancel", "job_id": "j1"},
            ("cancel-stuck", "j1", "--yes"): {"kind": "jobs.cancel_stuck", "job_id": "j1"},
            ("cancel-idle", "--yes"): {"kind": "jobs.cancel_idle"},
        }
        for argv, body in wanted.items():
            helper = FakeHelper()
            code = drive(["jobs", *argv], helper)[0]
            self.assertEqual(code, cc.EXIT_OK, argv)
            self.assertEqual(helper.actions, [body], argv)
            # Every kind sent is a real action of the helper's API, and its required fields are present.
            self.assertEqual(api.check_action(helper.actions[0]), [], argv)

    def test_irreversible_needs_yes_and_sends_nothing(self):
        for argv in (("cancel", "j1"), ("cancel-stuck", "j1"), ("cancel-idle",)):
            helper = FakeHelper()
            code, out, err = drive(["jobs", *argv, "--json"], helper)
            self.assertEqual(code, cc.EXIT_NEEDS_YES)
            self.assertEqual(helper.actions, [])
            self.assertEqual(json.loads(out[0])["exit_code"], cc.EXIT_NEEDS_YES)

    def test_no_helper_says_what_to_do_with_absolute_path(self):
        helper = FakeHelper(up=False, failure=cli_queue.FAIL_NOT_RUNNING)
        root = tempfile.mkdtemp()
        code, _, err = drive(["jobs", "pause", "j1"], helper, root)
        self.assertEqual(code, cc.EXIT_NOT_RUNNING)
        self.assertIn("daemon serve", " ".join(err))
        self.assertTrue(any(Path(line).is_absolute() for line in err))
        self.assertEqual(drive(["jobs", "list"], helper, root)[0], cc.EXIT_NOT_RUNNING)

    def test_slow_helper_is_not_called_not_running(self):
        helper = FakeHelper(up=False, failure=cli_queue.FAIL_NO_ANSWER)
        _, _, err = drive(["jobs", "resume", "j1"], helper)
        self.assertNotIn("daemon serve", " ".join(err))

    def test_helper_refusals_map_to_exit_codes(self):
        missing = {"ok": False, "error": {"code": api.ERR_NOT_FOUND, "problems": ["no job j9"]}}
        refused = {"ok": False, "error": {"code": api.ERR_REFUSED, "problems": ["job j1 is done"]}}
        self.assertEqual(drive(["jobs", "kill", "j9"], FakeHelper(answer=missing))[0], cc.EXIT_NOT_FOUND)
        code, _, err = drive(["jobs", "kill", "j1"], FakeHelper(answer=refused))
        self.assertEqual(code, cc.EXIT_FAILED)
        self.assertIn("job j1 is done", " ".join(err))


class LogTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.log = self.dir / "job.log"
        self.log.write_text("\n".join(f"line {i}" for i in range(10)) + "\n", encoding="utf-8")

    def test_show_tails_the_job_log(self):
        helper = FakeHelper(jobs=[{**JOB, "log": str(self.log)}])
        code, out, _ = drive(["logs", "show", "j1", "--lines", "3"], helper)
        self.assertEqual((code, out), (cc.EXIT_OK, ["line 7", "line 8", "line 9"]))
        code, out, _ = drive(["logs", "show", "j1", "--lines", "2", "--json"], helper)
        doc = json.loads(out[0])
        self.assertEqual(doc["lines"], ["line 8", "line 9"])
        self.assertTrue(doc["truncated"])
        self.assertTrue(Path(doc["path"]).is_absolute())

    def test_tail_keeps_a_line_that_straddles_a_chunk_boundary(self):
        # Lines of 1000 bytes with a 4-line tail over a small read limit: a chunk edge falls inside a line.
        big = self.dir / "big.log"
        # Bytes, so Windows does not turn each newline into two bytes and shift the 1000-byte line grid.
        big.write_bytes("".join(f"{i:04d}" + "x" * 995 + "\n" for i in range(300)).encode("utf-8"))
        lines, _cut = cc.tail_lines(big, 4)
        self.assertEqual([ln[:4] for ln in lines], ["0296", "0297", "0298", "0299"])
        self.assertTrue(all(len(ln) == 999 for ln in lines))
        # A whole file larger than the read limit: the first kept line must still be whole.
        old = cc.TAIL_BYTES
        cc.TAIL_BYTES = 10 * 1000 + 500
        try:
            lines, cut = cc.tail_lines(big, 100)
        finally:
            cc.TAIL_BYTES = old
        self.assertTrue(cut)
        self.assertTrue(all(len(ln) == 999 for ln in lines))
        self.assertEqual(lines[-1][:4], "0299")
        # Read starts exactly on a line start: that line is kept, not dropped as "partial".
        cc.TAIL_BYTES = 10 * 1000
        try:
            lines, _ = cc.tail_lines(big, 100)
        finally:
            cc.TAIL_BYTES = old
        self.assertEqual(len(lines), 10)

    def test_follow_prints_appended_lines_then_stops(self):
        helper = FakeHelper(jobs=[{**JOB, "log": str(self.log)}])
        args = cmd_daemon._parser().parse_args(["logs", "show", "j1", "--lines", "1", "--follow"])
        out: list[str] = []

        def append_once(_s):
            # The "child" writes one more line while the command waits.
            with self.log.open("a", encoding="utf-8") as handle:
                handle.write("late\n")

        cc.run(args, self.dir, client=helper, out=out.append, err=out.append, sleep=append_once, polls=1)
        self.assertEqual(out, ["line 9", "late"])

    def test_missing_job_log_and_unknown_job(self):
        self.assertEqual(drive(["logs", "show", "j1"], FakeHelper(jobs=[JOB]))[0], cc.EXIT_NOT_FOUND)
        self.assertEqual(drive(["logs", "show", "zz"], FakeHelper(jobs=[JOB]))[0], cc.EXIT_NOT_FOUND)
        gone = {**JOB, "log": str(self.dir / "nope.log")}
        self.assertEqual(drive(["logs", "show", "j1"], FakeHelper(jobs=[gone]))[0], cc.EXIT_NOT_FOUND)
        self.assertEqual(drive(["logs", "show", "j1"], FakeHelper(up=False))[0], cc.EXIT_NOT_RUNNING)

    def test_helper_record_needs_no_helper(self):
        logs = self.dir / "logs"
        logs.mkdir()
        (logs / "daemon-2026-12-21.jsonl").write_text('{"event":"old"}\n', encoding="utf-8")
        (logs / "daemon-2026-12-22.jsonl").write_text('{"event":"new"}\n', encoding="utf-8")
        code, out, _ = drive(["logs", "helper"], FakeHelper(up=False), self.dir)
        self.assertEqual((code, out), (cc.EXIT_OK, ['{"event":"new"}']))
        self.assertEqual(drive(["logs", "helper"], FakeHelper(up=False))[0], cc.EXIT_NOT_FOUND)


class ProposalTests(unittest.TestCase):
    def test_list_accept_reject(self):
        rows = [{"request_id": "a-1", "tool": "agent_request_job", "project": "demo", "client": "x"}]
        helper = FakeHelper(answer={"proposals": rows})
        code, out, _ = drive(["proposals", "list", "--json"], helper)
        self.assertEqual((code, json.loads(out[0])["proposals"]), (cc.EXIT_OK, rows))
        self.assertEqual(helper.actions, [{"kind": "proposals.list"}])
        helper = FakeHelper(answer={"ok": True, "kind": "x", "result": {"job_id": "j9"}})  # documented envelope form too
        self.assertEqual(drive(["proposals", "accept", "a-1"], helper)[0], cc.EXIT_OK)
        self.assertEqual(helper.actions, [{"kind": "proposals.approve", "request_id": "a-1"}])
        self.assertEqual(api.check_action(helper.actions[0]), [])
        helper = FakeHelper()
        self.assertEqual(drive(["proposals", "reject", "a-1"], helper)[0], cc.EXIT_NEEDS_YES)
        self.assertEqual(helper.actions, [])
        self.assertEqual(drive(["proposals", "reject", "a-1", "--yes"], helper)[0], cc.EXIT_OK)
        self.assertEqual(helper.actions[0]["kind"], "proposals.reject")

    def test_accept_needs_the_owner_go_ahead(self):
        helper = FakeHelper()
        # No go-ahead in the shell: nothing is sent. An agent variable also blocks, even with the go-ahead.
        self.assertEqual(drive(["proposals", "accept", "a-1"], helper, environ={"PATH": "x"})[0], cc.EXIT_NO_GO_AHEAD)
        agent = {**GO, "CLAUDECODE": "1"}
        self.assertEqual(drive(["proposals", "accept", "a-1"], helper, environ=agent)[0], cc.EXIT_NO_GO_AHEAD)
        self.assertEqual(helper.actions, [])

    def test_unknown_proposal_exits_not_found(self):
        gone = {"ok": False, "error": {"code": api.ERR_NOT_FOUND, "problems": ["no such request"]}}
        self.assertEqual(drive(["proposals", "accept", "a-9"], FakeHelper(answer=gone))[0], cc.EXIT_NOT_FOUND)


if __name__ == "__main__":
    unittest.main()
