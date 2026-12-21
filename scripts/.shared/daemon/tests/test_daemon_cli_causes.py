"""A terminal command that could not put its job in the line says which of four things happened (audit item 5).

Why: ``cli_queue`` printed "The daemon is not running" for every missing answer, so a helper that was running and
had accepted the job (it was replaced seconds later) read as not running. The four causes are: not running; running
but did not answer in time (the job may be added anyway); answered but refused, with its reason; replaced during the
request. Each has its own sentence and what to do. ``urlopen`` is replaced and the session file is a temp one: no
socket is opened and the owner's real helper is never contacted.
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
import unittest  # noqa: E402
import urllib.error  # noqa: E402
from unittest import mock  # noqa: E402

from daemon import cli_queue, service  # noqa: E402
from daemon import hub_backend as hb  # noqa: E402
from test_daemon_cli_submit import GO, FakeHelper, route  # noqa: E402


def session(token: str = "t1", port: int = 5001) -> dict:
    """A session file's content."""
    return {"schema": "daemon-session.v1", "url": f"http://127.0.0.1:{port}", "token": token, "port": port}


class ClientCauseTests(unittest.TestCase):
    """``HelperClient.failure`` after each kind of failed request."""

    def setUp(self):
        self.root = env.temp_dir(self)
        self.folder = service.daemon_folder(self.root)
        self.folder.mkdir(parents=True)
        self.client = cli_queue.HelperClient(self.root)

    def write_session(self, **kw):
        (self.folder / service.SESSION).write_text(json.dumps(session(**kw)), encoding="utf-8")

    def call(self, effect):
        with mock.patch("urllib.request.urlopen", side_effect=effect):
            return self.client.act({"kind": "jobs.queue_job"})

    def test_no_session_file_is_not_running(self):
        self.assertIsNone(self.client.act({"kind": "x"}))
        self.assertEqual(self.client.failure, cli_queue.FAIL_NOT_RUNNING)

    def test_a_refused_connection_is_not_running(self):
        self.write_session()
        self.assertIsNone(self.call(urllib.error.URLError(ConnectionRefusedError())))
        self.assertEqual(self.client.failure, cli_queue.FAIL_NOT_RUNNING)

    def test_a_timeout_is_no_answer(self):
        self.write_session()
        self.assertIsNone(self.call(TimeoutError("timed out")))
        self.assertEqual(self.client.failure, cli_queue.FAIL_NO_ANSWER)
        self.assertIsNone(self.call(urllib.error.URLError(TimeoutError("timed out"))))
        self.assertEqual(self.client.failure, cli_queue.FAIL_NO_ANSWER)

    def test_a_new_session_during_the_request_is_a_replacement(self):
        self.write_session()

        def replaced(*_a, **_k):
            # The new helper wrote its own session file while this request was in flight.
            self.write_session(token="t2", port=5002)
            raise urllib.error.URLError(ConnectionResetError())

        self.assertIsNone(self.call(replaced))
        self.assertEqual(self.client.failure, cli_queue.FAIL_REPLACED)

    def test_a_refused_connection_stays_not_running_even_if_the_session_changed(self):
        # The request never reached any helper, so the job cannot be in the line.
        self.write_session()

        def refused(*_a, **_k):
            self.write_session(token="t2", port=5002)
            raise urllib.error.URLError(ConnectionRefusedError())

        self.assertIsNone(self.call(refused))
        self.assertEqual(self.client.failure, cli_queue.FAIL_NOT_RUNNING)

    def test_a_garbled_reply_is_unreadable(self):
        self.write_session()
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = b"not json"
        self.assertIsNone(self.call(lambda *a, **k: reply))
        self.assertEqual(self.client.failure, cli_queue.FAIL_UNREADABLE)

    def test_an_answer_clears_the_failure(self):
        self.write_session()
        self.call(TimeoutError())
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = b'{"ok": true}'
        self.assertEqual(self.call(lambda *a, **k: reply), {"ok": True})
        self.assertIsNone(self.client.failure)


class SentenceTests(unittest.TestCase):
    """What the terminal prints for each cause, and that only one may say "not running"."""

    def printed(self, answer, failure):
        helper = FakeHelper(answer=answer)
        helper.act = lambda action: answer
        helper.failure = failure
        code, _rest, lines = route(["run", "demo", "--locale", "de"], helper)
        self.assertEqual(code, cli_queue.EXIT_REFUSED)
        return "\n".join(lines)

    def test_each_cause_has_its_own_words_and_fix(self):
        down = self.printed(None, cli_queue.FAIL_NOT_RUNNING)
        self.assertIn("no background helper is running", down)
        self.assertIn("Run the command again", down)
        slow = self.printed(None, cli_queue.FAIL_NO_ANSWER)
        self.assertIn("did not answer within 10 s", slow)
        self.assertIn("may still have added the job", slow)
        self.assertIn("Check Activity", slow)
        self.assertNotIn("not running", slow)
        replaced = self.printed(None, cli_queue.FAIL_REPLACED)
        self.assertIn("replaced by a new one", replaced)
        self.assertNotIn("not running", replaced)
        unreadable = self.printed(None, cli_queue.FAIL_UNREADABLE)
        self.assertIn("could not be read", unreadable)

    def test_a_refusal_gives_the_helpers_reason(self):
        text = self.printed({"ok": False, "error": {"code": "refused", "problems": ["job_kind: bad", "locales: none"]}},
                            None)
        self.assertIn("the background helper refused the job. job_kind: bad; locales: none", text)
        self.assertNotIn("not running", text)

    def test_a_refusal_without_a_reason_and_an_answer_without_a_job(self):
        self.assertIn("it gave no reason", self.printed({"ok": False, "error": {"code": "refused"}}, None))
        self.assertIn("returned no job number", self.printed({"ok": True, "result": {}}, None))

    def test_the_journal_path_is_named_so_it_can_be_opened(self):
        text = self.printed(None, cli_queue.FAIL_NO_ANSWER)
        self.assertIn("journal.jsonl", text)


class HelperLogTests(unittest.TestCase):
    """The helper writes down every job a client queued, so a lost answer can be checked against its log."""

    def test_an_accepted_job_is_in_the_daemon_log(self):
        root = env.temp_dir(self)
        clock = env.fake_clock()
        svc = service.Service(root, clock=clock)
        # No agent variable is passed: the tests themselves may run inside an agent's shell.
        backend = hb.HubBackend(root, svc.queue, svc.status, clock=clock, agent_env=lambda: [],
                                on_accepted=svc._accepted)
        result = backend.act({"kind": "jobs.queue_job", "job_kind": "translate", "consent": "terminal",
                                     "command": {"script": "translate", "args": ["run", "demo"]},
                                     "project": "demo", "locales": ["de"], "label": "run demo"})
        rows = [json.loads(line) for line in svc.log.path_for(clock.now()).read_text("utf-8").splitlines()]
        queued = next(r for r in rows if r["event"] == "job_queued")
        self.assertEqual((queued["job_id"], queued["consent"], queued["position"]),
                         (result["job_id"], "terminal", 1))


if __name__ == "__main__":
    unittest.main()
