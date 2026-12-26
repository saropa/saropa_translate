"""The read, preview and act tools over a real temp hub (WS25 tasks 2 and 3, ruling D36).

Why: an agent must see what a person sees, check a change without making it,
and change things only as far as the user's ``agents.access`` setting allows,
always through the write path (C6). These tests run each tool on a synthetic
project, prove previews leave every byte alone, prove act tools follow the
level (refuse, propose or act), and prove an agent value is a machine value
that cannot overwrite a person's value. The model gate still refuses with
agent variables set: the MCP server never runs a model.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("ws25")))
import ws25_hub as wh  # noqa: E402

sys.path.insert(0, str(_SHARED / "daemon" / "tests"))
from _run_change import child_env, run_change  # noqa: E402

import datetime as dt  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.engines.gate import GoAhead, NoGoAhead  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.mcp import requests, tools  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402

DE = "l10n/bundle.l10n.de.json"


class _Hub(unittest.TestCase):
    """A temp hub with the synthetic project ``app``."""

    approved = True

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The temp hub and a call context as an agent client."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_ws25_tools_")
        self.tmp = Path(self._tmp.name)
        self.root, self.project = wh.make_hub(self.tmp, approved=self.approved)
        self.ctx = tools.Context(self.root, client="Test Agent", agent_env=["CLAUDECODE"])

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def call(self, name: str, **args) -> dict:
        """Call one tool through the same entry the server uses."""
        return tools.call(self.ctx, name, args)

    def de(self) -> dict:
        """The German file's values."""
        return json.loads((self.project.root / DE).read_text(encoding="utf-8"))


class ReadTests(_Hub):
    """Read tools return the documented shapes."""

    def test_hub_status(self):
        """Projects with their level, no paths, the default access level, no daemon."""
        got = self.call("hub_status")
        # "active" false: the test hub never includes the project in background runs, the default.
        self.assertEqual(got["projects"], [{"name": "app", "active": False, "editable": True,
                                            "agents_access": "user_directed"}])
        self.assertEqual(got["agents"]["access"], "user_directed")
        self.assertFalse(got["daemon"]["running"])
        self.assertNotIn(str(self.project.root), json.dumps(got))

    def test_read_catalog_entry(self):
        """One key in US English and every language."""
        got = self.call("read_catalog_entry", project="app", key="b")
        self.assertEqual(got["english"], "Save")
        self.assertIn("Speichern", json.dumps(got["values"]))
        with self.assertRaises(tools.ToolError):
            self.call("read_catalog_entry", project="app", key="nope")

    def test_list_levels_through_the_cli(self):
        """The CLI's own JSON comes back as data, exit code 0."""
        got = self.call("list_levels", project="app")
        self.assertEqual(got["exit_code"], 0, got)
        self.assertIsNotNone(got["data"])

    def test_unknown_project_and_option_injection(self):
        """Only registered names; a value that looks like an option is refused before any command runs."""
        with self.assertRaises(tools.ToolError):
            self.call("doctor", project="other")
        with self.assertRaises(tools.ToolError):
            self.call("list_levels", project="app", key="--apply")

    def test_explain_check(self):
        """Every check id has text; an unknown one is refused."""
        from hub.validate.findings import CHECKS  # noqa: PLC0415
        for check in CHECKS:
            got = self.call("explain_check", check_id=check)
            self.assertTrue(got["what"] and got["fix"], check)
            self.assertNotIn("mcp.check", got["what"])
        with self.assertRaises(tools.ToolError):
            self.call("explain_check", check_id="made.up")


class PreviewTests(_Hub):
    """Preview tools write nothing."""

    def test_preview_set_value_writes_nothing(self):
        """A damaged value is reported with its finding; every project and hub file is byte-identical."""
        before = wh.files(self.tmp)
        bad = self.call("preview_set_value", project="app", key="a", locale="de", value="Öffnen")
        self.assertFalse(bad["would_write"])
        self.assertIn("parity.count", bad["refusals"])
        good = self.call("preview_set_value", project="app", key="a", locale="de", value="{0} öffnen")
        self.assertTrue(good["would_write"], good)
        self.assertEqual(wh.files(self.tmp), before)

    def test_estimate_and_variants_write_nothing(self):
        """The run estimate and the variant dry run leave every file alone."""
        before = wh.files(self.tmp)
        estimate = self.call("estimate_run", project="app", locales=["de"])
        # No model chosen in a temp hub: the estimate still counts the strings (model null) and names
        # the language in no_model (run-dry.v1), instead of the refusal it gave before.
        self.assertEqual(estimate["exit_code"], 0, estimate)
        self.assertEqual(estimate["data"]["no_model"], ["de"])
        self.assertTrue(all(r["model"] is None for r in estimate["data"]["requests"]))
        self.call("preview_variants", project="app")
        self.assertEqual(wh.files(self.tmp), before)

    def test_model_gate_still_refuses(self):
        """With agent variables set, a terminal run is refused: the server cannot start a model."""
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_run({"CLAUDECODE": "1", "SAROPA_TRANSLATE_OWNER_GO": "run-it"})


class ActTests(_Hub):
    """Act tools by level (D36)."""

    def queued(self) -> dict:
        """The one job the daemon makes of the request waiting in the inbox."""
        jobs: list = []
        requests.ingest(self.root, lambda job, level: jobs.append(job) or job["job_id"],
                        dt.datetime.now(dt.timezone.utc))
        self.assertEqual(len(jobs), 1)
        return jobs[0]

    def carried(self, got: dict) -> tuple[int, dict]:
        """Queue and run an acting request; the exit code and the status the agent then reads."""
        self.assertEqual(got["status"], "waiting", got)
        job = self.queued()
        env = child_env(job)
        # An agent's consent gives the child neither the owner's click nor the model go-ahead.
        self.assertEqual((job["kind"], job["consent"]["by"]), ("change", "agent"))
        self.assertNotIn("SAROPA_TRANSLATE_CLICK", env)
        self.assertNotIn("SAROPA_TRANSLATE_OWNER_GO", env)
        return run_change(job), requests.status(self.root, got["request_id"])

    def test_set_value_user_directed(self):
        """Default level: the value is written through C6 as an agent (machine) value, not protected."""
        got = self.call("set_value", project="app", key="a", locale="de", value="{0} öffnen")
        # Nothing is written until the queued job runs.
        self.assertNotEqual(self.de().get("a"), "{0} öffnen")
        code, done = self.carried(got)
        self.assertEqual((code, done["state"]), (0, "done"), done)
        self.assertTrue(done["result"]["changed"])
        self.assertEqual(self.de()["a"], "{0} öffnen")
        sid = StringId(DE, "a", "de")
        self.assertIsNone(ProtectedStore.for_project(self.project.root).protection(sid))
        record = json.loads((self.project.root / ".saropa/translate" / "provenance" / "de.jsonl")
                            .read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((record["actor"], record["tier"]), ("agent", "llm_api"))
        log = (self.root / "agents" / "log.jsonl").read_text(encoding="utf-8")
        self.assertIn("set_value", log)

    def test_set_value_refuses_damage(self):
        """A damaged value is refused with its finding; the file is unchanged."""
        before = self.de()
        code, done = self.carried(self.call("set_value", project="app", key="a", locale="de", value="Öffnen"))
        self.assertEqual((code, done["state"]), (1, "refused"), done)
        self.assertIn("parity.count", " ".join(done["problems"]))
        self.assertEqual(self.de(), before)

    def test_agent_cannot_overwrite_a_person(self):
        """A value the owner typed is protected: the agent's write is refused."""
        from hub.write import commit_value, end_run  # noqa: PLC0415
        sys.path.insert(0, str(_hub_env.fixture_dir("write")))
        import write_project as wp  # noqa: PLC0415
        commit_value(self.project, wp.ref("de"), "b", "de", "Sichern", wp.owner(), run_id="owner-run")
        end_run("owner-run")
        code, done = self.carried(self.call("set_value", project="app", key="b", locale="de", value="Speichern"))
        self.assertEqual((code, done["state"]), (1, "refused"), done)
        self.assertIn("protected", " ".join(done["problems"]))
        self.assertEqual(self.de()["b"], "Sichern")

    def test_queued_change_checks_the_access_level_again(self):
        """Lowered to ask after queuing (or a hand-made file): without a click the command writes nothing."""
        before = self.de()
        got = self.call("set_value", project="app", key="a", locale="de", value="{0} öffnen")
        job = self.queued()
        wh.set_access(self.root, "ask")
        self.assertEqual(run_change(job), 1)
        self.assertEqual(self.de(), before)
        self.assertEqual(requests.status(self.root, got["request_id"])["state"], "refused")

    def test_input_file_is_removed_once_its_job_ends(self):
        """The helper keeps a queued job's file while the job is open and removes it when it has ended."""
        from daemon import job_inputs, status as st  # noqa: PLC0415
        self.call("set_value", project="app", key="a", locale="de", value="{0} öffnen")
        job = self.queued()
        entry = type("Entry", (), {"job": job, "state": st.TRANSLATING})()
        self.assertEqual(job_inputs.sweep(self.root, [entry]), [])
        entry.state = st.DONE
        self.assertEqual(len(job_inputs.sweep(self.root, [entry])), 1)
        self.assertFalse(list((self.root / job_inputs.FOLDER).glob("*.json")))

    def test_variants_and_key_removal_run_as_queued_changes(self):
        """The other two writing requests reach their own command through the job, and the agent reads the outcome."""
        for name, args in (("make_variants", {}), ("remove_keys", {"keys": ["nope"]})):
            code, done = self.carried(self.call(name, project="app", **args))
            # A key that is not unused is refused by the removal itself; the variants run reports its exit code.
            self.assertIn(done["state"], ("done", "refused"), done)
            self.assertEqual(code, 0 if done["state"] == "done" else 1, done)
            if name == "remove_keys":
                self.assertEqual(done["state"], "refused", done)
            else:
                self.assertIn("exit_code", done["result"], done)

    def test_ask_makes_a_proposal(self):
        """ask: nothing is written; a pending proposal holds the value for the user to review."""
        wh.set_access(self.root, "ask")
        before = self.de()
        got = self.call("set_value", project="app", key="a", locale="de", value="{0} öffnen")
        self.assertEqual(got["status"], "pending")
        self.assertEqual(self.de(), before)
        pending = requests.pending(self.root)
        self.assertEqual([p["request_id"] for p in pending], [got["request_id"]])
        self.assertEqual(pending[0]["arguments"]["value"], "{0} öffnen")
        self.assertEqual(pending[0]["client"], "Test Agent")

    def test_read_refuses_acts(self):
        """read: act tools are refused, nothing is stored."""
        wh.set_access(self.root, "read")
        with self.assertRaises(tools.ToolError):
            self.call("set_value", project="app", key="a", locale="de", value="{0} öffnen")
        self.assertFalse((self.root / "agents").exists())

    def test_start_job_goes_to_the_inbox(self):
        """A job request is a file for the daemon, never a model run here; its status is readable."""
        got = self.call("start_translation_job", project="app", locales=["de"])
        self.assertEqual(got["status"], "waiting")
        self.assertFalse(got["daemon_running"])
        inbox = list((self.root / "agents" / "inbox").glob("a-*.json"))
        self.assertEqual(len(inbox), 1)
        record = json.loads(inbox[0].read_text(encoding="utf-8"))
        self.assertEqual((record["tool"], record["project"], record["arguments"]["locales"]),
                         ("start_translation_job", "app", ["de"]))
        self.assertEqual(record["agent_env"], ["CLAUDECODE"])
        self.assertEqual(self.call("agent_request_status", request_id=got["request_id"])["state"], "waiting")

    def test_bad_locale_refused_before_anything_is_stored(self):
        """A locale that looks like an option is refused; no request file."""
        with self.assertRaises(tools.ToolError):
            self.call("start_translation_job", project="app", locales=["-x"])
        self.assertFalse((self.root / "agents").exists())


class UnapprovedTests(_Hub):
    """D30: no agent write into a project whose migration the owner has not approved."""

    approved = False

    def test_write_refused(self):
        """set_value refuses; reads still work."""
        with self.assertRaises(tools.ToolError) as caught:
            self.call("set_value", project="app", key="a", locale="de", value="{0} öffnen")
        self.assertIn("not approved", str(caught.exception))
        self.assertEqual(self.call("read_catalog_entry", project="app", key="b")["english"], "Save")


if __name__ == "__main__":
    unittest.main()
