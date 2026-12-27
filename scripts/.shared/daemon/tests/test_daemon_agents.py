"""Agent jobs and proposals in the daemon (WS25 task 3, owner ruling D36).

Why: an agent the user directs may queue a translation, but only as far as
the user's ``agents.access`` setting allows, and the setting in force *now*
decides (lowering it stops queued agent jobs). These tests cover the agent
record in ``schema.check_owner`` per level, the engine gate, the inbox the
daemon reads each poll (level checked again, unattended caps applied,
records never carrying a path), and proposals under ``ask``: a proposal is
never a job until the Approve click, which makes an owner job.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

sys.path.insert(0, str(_hub_env.fixture_dir("ws25")))
import ws25_hub as wh  # noqa: E402

from _run_change import run_change  # noqa: E402
import json
import os  # noqa: E402
import unittest  # noqa: E402

from daemon import job_inputs  # noqa: E402
from daemon import hub_backend as hb  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import schema  # noqa: E402
from daemon import status as st  # noqa: E402
from daemon.alerts import Alerter  # noqa: E402
from hub.engines.gate import GoAhead, NoGoAhead  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.mcp import requests, tools  # noqa: E402
from daemon import service  # noqa: E402

CAPS = {"max_strings": 50, "max_gpu_hours": 0.5, "window": "overnight"}


def agent(confirmed: str = "client_prompt", level: str = "user_directed") -> dict:
    """An agent record as the daemon makes one."""
    return schema.agent_record(confirmed, "Claude Code", level, env.START, agent_env=["CLAUDECODE"])


class RecordTests(unittest.TestCase):
    """schema.check_owner for agent records."""

    def test_accepted_only_at_an_allowing_level(self):
        """client_prompt: user_directed or unattended; setting: unattended only; never without a level."""
        prompt, setting = agent(), agent("setting", "unattended")
        self.assertEqual(schema.check_owner(prompt, agent_level="user_directed"), [])
        self.assertEqual(schema.check_owner(prompt, agent_level="unattended"), [])
        self.assertEqual(schema.check_owner(setting, agent_level="unattended"), [])
        for level in ("off", "read", "ask"):
            self.assertTrue(schema.check_owner(prompt, agent_level=level), level)
        self.assertTrue(schema.check_owner(setting, agent_level="user_directed"))
        self.assertTrue(any("not known" in p for p in schema.check_owner(prompt)))

    def test_agent_env_does_not_make_an_owner(self):
        """An owner record made in an agent session is still refused (D1 unchanged)."""
        owner = schema.owner_record("cli", env.START, agent_env=["CLAUDECODE"])
        self.assertTrue(schema.check_owner(owner, agent_level="unattended"))

    def test_record_shape_problems(self):
        """Wrong surface, unknown confirmation, a client name with control characters: refused."""
        bad = {**agent(), "surface": "dashboard", "confirmed_by": "click", "client": "x\n" * 3}
        problems = schema.check_owner(bad, agent_level="user_directed")
        for field in ("surface", "confirmed_by", "client"):
            self.assertTrue(any(f"owner.{field}" in p for p in problems), field)

    def test_engine_gate(self):
        """The model gate takes the level too: refused without it or at read."""
        job = {"owner": agent()}
        GoAhead.owner_job(job, {}, agent_level="user_directed")
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_job(job, {})
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_job(job, {}, agent_level="read")
        # The daemon itself in an agent session still never runs a model.
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_job(job, {"CLAUDECODE": "1"}, agent_level="user_directed")

    def test_toasts_name_the_agent(self):
        """Every alert of an agent job names the client; the status row carries it too."""
        configure(locale="en")
        job = schema.new_job(agent(), "app", ["de"], env.START, agent_level="user_directed")
        alert = Alerter().started(job, env.START)
        self.assertIn("Claude Code", alert["text"])
        self.assertEqual(q.agent_label(job), "Claude Code")
        self.assertIsNone(q.agent_label(env.job()))


class _Hub(unittest.TestCase):
    """A temp hub with the synthetic project, a queue and the real backend."""

    def setUp(self):
        configure(locale="en")
        self.tmp = env.temp_dir(self)
        self.root, self.project = wh.make_hub(self.tmp)
        self.clock = env.fake_clock()
        self.queue = q.JobQueue.open(self.root / "daemon" / "journal.jsonl", self.clock)
        self.backend = hb.HubBackend(self.root, self.queue,
                                     lambda: st.build(self.clock.now(), st.daemon_block(), self.queue.status_rows()),
                                     clock=self.clock, agent_env=lambda: [])
        self.ctx = tools.Context(self.root, client="Claude Code", agent_env=["CLAUDECODE"])

    def request(self, **args) -> str:
        """An agent asks for a job through the MCP tool; returns the request id."""
        got = tools.call(self.ctx, "start_translation_job", {"project": "app", "locales": ["de"], **args})
        return got["request_id"]

    def ingest(self) -> list[dict]:
        """One daemon poll of the inbox."""
        return requests.ingest(self.root, lambda job, lvl: self.queue.add(job, agent_level=lvl).job_id,
                               self.clock.now())


class InboxTests(_Hub):
    """The daemon queues agent requests under the level in force."""

    def test_user_directed_request_is_queued(self):
        """Queued with an agent record (client_prompt); the inbox is empty; the result names the job."""
        rid = self.request()
        [result] = self.ingest()
        self.assertEqual(result["state"], "queued")
        entry = self.queue.get(result["job_id"])
        owner = entry.job["owner"]
        self.assertEqual((owner["actor"], owner["confirmed_by"], owner["client"]), ("agent", "client_prompt",
                                                                                   "Claude Code"))
        self.assertEqual(list((self.root / "agents" / "inbox").glob("*.json")), [])
        self.assertEqual(requests.status(self.root, rid)["job_id"], result["job_id"])
        self.assertNotIn(str(self.project.root), json.dumps(entry.job))

    def test_level_lowered_before_the_poll(self):
        """The user switched to read after the request: refused, nothing queued."""
        self.request()
        wh.set_access(self.root, "read")
        [result] = self.ingest()
        self.assertEqual(result["state"], "refused")
        self.assertEqual(self.queue.status_rows(), [])

    def test_level_lowered_after_queueing_stops_admission(self):
        """A queued agent job fails the owner check once the level drops (the daemon's admission input)."""
        [result] = (self.request(), self.ingest())[1]
        job = self.queue.get(result["job_id"]).job
        self.assertEqual(schema.check_owner(job["owner"], agent_level="user_directed"), [])
        wh.set_access(self.root, "ask")
        from hub.mcp import access  # noqa: PLC0415
        level = access.for_project(self.root, "app").effective
        self.assertTrue(schema.check_owner(job["owner"], agent_level=level))

    def test_unattended_needs_caps_and_applies_them(self):
        """No caps: refused. With caps: confirmed by setting, limits and window from the caps."""
        wh.set_access(self.root, "unattended")
        with self.assertRaises(tools.ToolError):
            self.request()
        wh.set_access(self.root, "unattended", project="app", caps=CAPS)
        self.request(max_strings=500, window="now")
        [result] = self.ingest()
        job = self.queue.get(result["job_id"]).job
        self.assertEqual(job["owner"]["confirmed_by"], "setting")
        self.assertEqual(job["limits"]["max_strings"], 50)
        self.assertEqual(job["limits"]["max_gpu_hours"], 0.5)
        self.assertEqual(job["window"], "overnight")

    def test_damaged_inbox_file(self):
        """A damaged file is set aside with a reason, not guessed at."""
        inbox = self.root / "agents" / "inbox"
        inbox.mkdir(parents=True)
        (inbox / ("a-" + "0" * 32 + ".json")).write_text("{oops", encoding="utf-8")
        [result] = self.ingest()
        self.assertEqual(result["state"], "refused")

    def test_path_cannot_enter_a_record(self):
        """A project given as a path never becomes a job: the registry name check refuses it."""
        with self.assertRaises(tools.ToolError):
            tools.call(self.ctx, "start_translation_job", {"project": str(self.project.root), "locales": ["de"]})


    def test_a_removed_change_job_ends_the_request(self):
        """Review fix: only the job's command recorded an end, so a removed job left the status "queued" for good."""
        rid = self.request()
        [result] = self.ingest()
        path = job_inputs.write(self.root, {"request_id": rid, "project": "app"})
        entry = q.JobEntry(job={"command": {"args": ["mcp", "--carry-out", path]}})
        entry.state = st.STOPPED
        self.assertEqual(result["state"], "queued")
        job_inputs.sweep(self.root, [entry])
        self.assertEqual(requests.status(self.root, rid)["state"], "refused")

    def test_a_job_that_left_history_does_not_stay_queued(self):
        """A translation job records no end of its own: its final state is written when history drops it."""
        for final, expected in (("done", "done"), ("stopped", "refused")):
            with self.subTest(final):
                rid = self.request()
                [result] = self.ingest()
                requests.settle_gone(self.root, {result["job_id"]: final})
                self.assertEqual(requests.status(self.root, rid)["state"], expected)

    def test_the_helper_settles_an_ended_job_at_its_next_poll(self):
        rid = self.request()
        [result] = self.ingest()
        self.queue.cancel(result["job_id"])
        helper = service.Service(self.root, clock=self.clock, nightly=self.tmp / "nightly")
        self.addCleanup(helper.log.prune)
        helper.tick()
        self.assertEqual(requests.status(self.root, rid)["state"], "refused")

    def test_an_old_input_file_no_job_names_settles_its_request(self):
        """The job left history before the sweep: removing the file must not leave the status "queued"."""
        rid = self.request()
        self.ingest()
        path = Path(job_inputs.write(self.root, {"request_id": rid, "project": "app"}))
        old = path.stat().st_mtime - job_inputs.ORPHAN_SECONDS - 1
        os.utime(path, (old, old))
        job_inputs.sweep(self.root, [])
        self.assertFalse(path.exists())
        self.assertEqual(requests.status(self.root, rid)["state"], "refused")


class ProposalTests(_Hub):
    """Level ask: a proposal waits for the click."""

    def setUp(self):
        super().setUp()
        wh.set_access(self.root, "ask")

    def test_job_proposal_is_never_a_job_until_approved(self):
        """Pending until the click; the daemon's inbox poll ignores it; Approve queues an owner job."""
        rid = self.request()
        self.assertEqual(self.ingest(), [])
        self.assertEqual(self.queue.status_rows(), [])
        listed = self.backend.act({"kind": "proposals.list"})["proposals"]
        self.assertEqual([p["request_id"] for p in listed], [rid])
        done = self.backend.act({"kind": "proposals.approve", "request_id": rid})
        self.assertEqual(done["state"], "queued")
        owner = self.queue.get(done["job_id"]).job["owner"]
        self.assertEqual((owner["actor"], owner["confirmed_by"]), ("owner", "click"))
        self.assertEqual(self.backend.act({"kind": "proposals.list"})["proposals"], [])

    def test_value_proposal_approved_and_rejected(self):
        """Approve writes the value through C6; Reject writes nothing."""
        de = self.project.root / "l10n" / "bundle.l10n.de.json"
        first = tools.call(self.ctx, "set_value", {"project": "app", "key": "a", "locale": "de",
                                                   "value": "{0} öffnen"})["request_id"]
        second = tools.call(self.ctx, "set_value", {"project": "app", "key": "b", "locale": "de",
                                                    "value": "Sichern"})["request_id"]
        rejected = self.backend.act({"kind": "proposals.reject", "request_id": second})
        self.assertEqual(rejected["state"], "rejected")
        self.assertEqual(json.loads(de.read_text(encoding="utf-8"))["b"], "Speichern")
        approved = self.backend.act({"kind": "proposals.approve", "request_id": first})
        # Approve only queues: the write is a job in the line, carrying the click as its confirmation.
        self.assertEqual(approved["state"], "queued", approved)
        self.assertNotEqual(json.loads(de.read_text(encoding="utf-8")).get("a"), "{0} öffnen")
        job = self.queue.get(approved["job_id"]).job
        self.assertEqual((job["kind"], job["consent"]["by"]), ("change", "click"))
        self.assertEqual(run_change(job), 0)
        self.assertEqual(json.loads(de.read_text(encoding="utf-8"))["a"], "{0} öffnen")

    def test_unknown_proposal(self):
        """A decided or made-up id is not found."""
        from daemon.server import ActionError  # noqa: PLC0415
        with self.assertRaises(ActionError):
            self.backend.act({"kind": "proposals.approve", "request_id": "a-" + "1" * 32})


if __name__ == "__main__":
    unittest.main()
