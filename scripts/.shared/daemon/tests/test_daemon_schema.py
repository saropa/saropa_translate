"""Tests for the job record, the status document and the API schema (WS11 task 1).

Why: D1 says only a job the owner queued or scheduled runs, so the record
must refuse anything without a valid owner record (agent session, unchecked
token, no record at all); C12 says blocked and approved strings never enter
a job. The status document must pass WS08's ``jobs.v1`` check so the Jobs
page reads it as is, and the API routes must match what ``data.js`` sends.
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
from datetime import timedelta  # noqa: E402
import unittest  # noqa: E402

from daemon import api, clock, schema, status  # noqa: E402
from hub.report import ops_views  # noqa: E402

REPO = _SHARED.parents[1]


class OwnerRecordTests(unittest.TestCase):
    """The D1 proposal: a job runs only with an interactive owner record."""

    def test_cli_record_is_valid(self):
        self.assertEqual(schema.check_owner(env.owner()), [])

    def test_token_surface_needs_checked_token(self):
        rec = schema.owner_record("dashboard", env.START)
        self.assertIn("session_verified", " ".join(schema.check_owner(rec)))
        self.assertEqual(schema.check_owner(env.owner(surface="extension")), [])

    def test_agent_session_is_refused(self):
        rec = schema.owner_record("cli", env.START, agent_env=["CLAUDECODE"])
        self.assertIn("agent", " ".join(schema.check_owner(rec)))

    def test_missing_or_foreign_actor_is_refused(self):
        self.assertTrue(schema.check_owner(None))
        for actor in ("hub", "agent", "schedule"):
            rec = dict(env.owner(), actor=actor)
            self.assertTrue(schema.check_owner(rec), actor)

    def test_confirmation_must_match_surface(self):
        rec = dict(env.owner(), confirmed_by="click")
        self.assertIn("confirmed_by", " ".join(schema.check_owner(rec)))

    def test_agent_env_list_is_required(self):
        rec = env.owner()
        del rec["agent_env"]
        self.assertIn("agent_env", " ".join(schema.check_owner(rec)))


class JobRecordTests(unittest.TestCase):
    """Scope, limits, priority and window rules of job.v1."""

    def test_new_job_defaults(self):
        job = env.job()
        self.assertEqual(schema.check_job(job), [])
        self.assertEqual(job["limits"]["max_attempts"], schema.DEFAULT_MAX_ATTEMPTS)
        self.assertEqual(job["window"], schema.WINDOW_IDLE)
        self.assertEqual(json.loads(json.dumps(job)), job)

    def test_blocked_and_approved_levels_are_not_queueable(self):
        for level in ("blocked", "translated", "blind_approved", "native_approved"):
            with self.assertRaises(schema.JobRefused, msg=level):
                env.job(levels=[level])
        for level in schema.QUEUEABLE_LEVELS:
            env.job(levels=[level])

    def test_bad_fields_are_all_reported(self):
        with self.assertRaises(schema.JobRefused) as ctx:
            schema.new_job({}, "../etc", [], env.START, priority=-1, window="always",
                           limits={"max_strings": 0, "max_gpu_hours": 0, "max_attempts": 0, "x": 1})
        text = " ".join(ctx.exception.problems)
        for part in ("owner", "scope.project", "scope.locales", "priority", "window", "max_strings",
                     "max_gpu_hours", "max_attempts", "unknown field"):
            self.assertIn(part, text)

    def test_locale_twice_and_bool_counts(self):
        with self.assertRaises(schema.JobRefused):
            env.job(locales=["fr", "fr"])
        with self.assertRaises(schema.JobRefused):
            env.job(limits={"max_strings": True})

    def test_expiry(self):
        job = env.job(expires_at=env.START + timedelta(hours=1))
        self.assertFalse(schema.is_expired(job, env.START))
        self.assertTrue(schema.is_expired(job, env.START + timedelta(hours=1)))
        self.assertFalse(schema.is_expired(env.job(), env.START + timedelta(days=999)))


class StatusDocumentTests(unittest.TestCase):
    """jobs.v1 as WS08 proposed it, plus the daemon block."""

    def _doc(self, **daemon):
        row = {"job_id": "j-" + "0" * 32, "project": "demo", "locales": ["fr"], "state": "running",
               "priority": 0, "window": "idle", "position": 0, "done": 3, "failed": 1, "parked": 1,
               "total": 10, "started_at": None, "updated_at": clock.stamp(env.START), "eta": None}
        alert = {"time": clock.stamp(env.START), "severity": "info", "code": "job_started", "params": {},
                 "text": "started"}
        return status.build(env.START, status.daemon_block(**daemon), [row], [alert])

    def test_valid_document_passes_both_checks(self):
        doc = self._doc(state=status.TRANSLATING, current={"job_id": "j", "project": "demo", "locale": "fr",
                                                           "key": "k"})
        self.assertEqual(status.check_status(doc), [])
        self.assertEqual(ops_views.check_jobs(doc), [])
        view = ops_views.jobs_view(doc)
        self.assertTrue(view["available"])
        self.assertEqual(view["jobs"][0]["progress_pct"], "30.0")

    def test_waiting_needs_a_reason(self):
        self.assertIn("required while waiting", " ".join(status.check_status(self._doc(state=status.WAITING))))
        self.assertEqual(status.check_status(self._doc(state=status.WAITING, reason="gpu_busy")), [])

    def test_unknown_state_and_reason(self):
        problems = " ".join(status.check_status(self._doc(state="busy", reason="moon")))
        self.assertIn("daemon.state", problems)
        self.assertIn("daemon.reason", problems)

    def test_missing_daemon_block(self):
        doc = self._doc()
        del doc["daemon"]
        self.assertIn("daemon: must be an object", status.check_status(doc))

    def test_job_states_are_ws08s(self):
        self.assertEqual((status.QUEUED, status.RUNNING, status.JOB_PAUSED, status.DONE, status.FAILED,
                          status.STOPPED), ops_views.JOB_STATES)

    def test_every_reason_has_catalog_text(self):
        catalog = json.loads((_SHARED / "hub" / "l10n" / "locales" / "en" / "daemon.json").read_text("utf-8"))
        for reason in status.REASONS:
            self.assertIn(f"daemon.reason.{reason}", catalog)
            self.assertIn(f"daemon.stop.{reason}", catalog)
        self.assertTrue(all(k.startswith("daemon.") for k in catalog))


class ApiSchemaTests(unittest.TestCase):
    """Routes and actions match the WS08 pages; job controls are well-formed."""

    def test_routes_match_data_js(self):
        data_js = (REPO / "dashboard" / "js" / "data.js").read_text("utf-8")
        for part in ("/api/view/", "/api/strings", "/api/action", api.TOKEN_HEADER):
            self.assertIn(part, data_js)
        readme = (REPO / "dashboard" / "README.md").read_text("utf-8")
        for kind in api.ACTIONS:
            # WS08's kinds are listed in its README; the job kinds are new here.
            if not kind.startswith("jobs."):
                self.assertIn(f"`{kind}`", readme)
        for view in api.VIEWS:
            self.assertIn(f"`{view}", readme)

    def test_check_action(self):
        self.assertEqual(api.check_action({"kind": "jobs.pause", "job_id": "j"}), [])
        self.assertTrue(api.check_action({"kind": "jobs.pause"}))
        self.assertTrue(api.check_action({"kind": "nope"}))
        self.assertTrue(api.check_action([]))
        self.assertTrue(api.check_action({"kind": "jobs.priority", "job_id": "j", "priority": -2}))
        self.assertTrue(api.check_action({"kind": "jobs.reorder", "job_id": "j", "position": True}))
        self.assertTrue(api.check_action({"kind": "setup.apply", "item_id": "x", "confirmed_by": "script"}))

    def test_owner_in_body_is_refused(self):
        action = {"kind": "jobs.queue", "project": "demo", "locales": ["fr"], "levels": ["missing"],
                  "window": "now", "owner": env.owner()}
        self.assertIn("owner is set by the daemon", " ".join(api.check_action(action)))

    def test_queue_action_builds_a_job(self):
        action = {"kind": "jobs.queue", "project": "demo", "locales": ["fr", "de"], "levels": ["missing"],
                  "window": "overnight", "priority": 2, "limits": {"max_strings": 50},
                  "expires_at": "2026-12-01T06:30:00+01:00"}
        self.assertEqual(api.check_action(action), [])
        job = api.job_from_queue_action(action, env.owner(surface="dashboard"), env.START)
        self.assertEqual(schema.check_job(job), [])
        self.assertEqual(job["priority"], 2)
        self.assertEqual(job["limits"]["max_strings"], 50)
        with self.assertRaises(schema.JobRefused):
            api.job_from_queue_action(action, schema.owner_record("dashboard", env.START), env.START)

    def test_envelopes_never_echo_a_key(self):
        self.assertNotIn("value", api.ok("keys.set", {"engine": "x", "value": "fake"})["result"])
        self.assertEqual(api.error("jobs.pause", api.ERR_NOT_FOUND)["error"]["code"], "not_found")
        with self.assertRaises(ValueError):
            api.error("jobs.pause", "boom")


if __name__ == "__main__":
    unittest.main()


class JobV2Tests(unittest.TestCase):
    """Activity plan 5.2: ``job.v2`` adds a kind, a command, a go-ahead, a log, a result and a chain.

    Why: one queue must hold every kind of work, while a ``job.v1`` journal line still reads as the strings
    worker's job and a command can only name the tool's own script with plain arguments.
    """

    def _child(self, **kw):
        """A translate job a click on the extension queued, with that click's go-ahead."""
        args = dict(project="demo", locales=["fr"], label="Translate French, demo",
                    consent=schema.consent_record("click", "extension", env.START))
        args.update(kw)
        return schema.new_child_job(env.owner(surface="extension"), kw.pop("kind", schema.KIND_TRANSLATE),
                                    {"script": "translate", "args": ["run", "demo", "--locales", "fr"]}, env.START,
                                    **{k: v for k, v in args.items() if k != "kind"})

    def test_v1_reads_as_strings_and_stays_valid(self):
        job = env.job()
        self.assertEqual(job["schema"], schema.SCHEMA)
        self.assertEqual(schema.job_kind(job), schema.KIND_STRINGS)
        self.assertEqual(schema.check_job(job), [])
        # A kind field on a v1 record is ignored: it would otherwise dodge the v2 command check.
        self.assertEqual(schema.job_kind(dict(job, kind="translate")), schema.KIND_STRINGS)

    def test_child_job_is_valid_and_tool_wide_work_has_no_project(self):
        job = self._child()
        self.assertEqual((job["schema"], job["kind"], job["window"]), (schema.SCHEMA_V2, "translate", "now"))
        self.assertEqual(schema.check_job(job), [])
        download = self._child(kind=schema.KIND_DOWNLOAD_MODEL, project=None, locales=[])
        self.assertEqual(schema.check_job(download), [])

    def test_command_is_the_tool_script_with_plain_arguments(self):
        job = self._child()
        for bad in ({"script": "build", "args": ["x"]}, {"script": "translate", "args": []},
                    {"script": "translate", "args": ["run\nrm"]}, {"script": "translate", "args": [3]}, None):
            self.assertIn("command", " ".join(schema.check_job(dict(job, command=bad))), bad)
        # The strings worker runs no command; one there is refused, not ignored.
        strings = dict(env.job(), schema=schema.SCHEMA_V2, kind="strings", command={"script": "translate", "args": ["x"]})
        self.assertIn("command", " ".join(schema.check_job(strings)))

    def test_unknown_kind_and_bad_chain_are_refused(self):
        job = self._child()
        self.assertIn("kind", " ".join(schema.check_job(dict(job, kind="shell"))))
        self.assertIn("chain", " ".join(schema.check_job(dict(job, chain="../x"))))
        self.assertEqual(schema.check_job(dict(job, chain=schema.new_job_id())), [])

    def test_consent_must_match_the_owner_record(self):
        job = self._child()
        # A terminal cannot claim a click, and a click cannot come from a surface it does not belong to.
        terminal = dict(job, owner=env.owner(surface="cli"))
        self.assertIn("consent.surface", " ".join(schema.check_job(terminal)))
        self.assertIn("consent.surface", " ".join(schema.check_job(
            dict(job, consent=schema.consent_record("click", "cli", env.START)))))
        self.assertIn("consent.by", " ".join(schema.check_job(dict(job, consent={"by": "hub", "surface": "x", "at": "x"}))))
        # No go-ahead yet is allowed: the job waits for the owner's click (Allow This Run).
        self.assertEqual(schema.check_job(dict(job, consent=None)), [])

    def test_status_with_v2_rows_passes_both_checks(self):
        doc = status.build(env.START, status.daemon_block(), [dict(
            job_id="j-" + "0" * 32, project="demo", locales=["fr"], state="running", done=1, failed=0, total=3,
            updated_at=clock.stamp(env.START), kind="translate", progress={"done": 1, "total": 3, "item": None, "pace": None})])
        self.assertEqual(doc["schema"], "jobs.v2")
        self.assertEqual(status.check_status(doc), [])
        # An older helper's jobs.v1 document still reads.
        self.assertEqual(ops_views.check_jobs(dict(doc, schema="jobs.v1")), [])
        bad = dict(doc, jobs=[dict(doc["jobs"][0], progress={"done": -1, "total": 3})])
        self.assertIn("progress", " ".join(status.check_status(bad)))
