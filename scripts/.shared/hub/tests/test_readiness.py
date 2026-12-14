"""``readiness``: the read-only proof of each link of the Translate path, and the guard it proves.

Why these tests: the Translate path was dead for the owner because agent-session markers leaked into the
environment (CLAUDE_AGENT_SDK_VERSION from another extension, CLAUDECODE and CLAUDE_CODE_* from a terminal an
AI agent opened) and a project was queued under a name the helper's validator refuses. They pin that

* the guard still names and refuses every marker, and still ignores user configuration (CLAUDE_CODE_TMPDIR);
* a helper that carries a marker reports ``agent_session`` and its jobs' owner records are refused (the stale
  helper the extension must detect and restart);
* every project-name shape resolves to either a name the queue accepts or the tool-wide null scope, never to a
  job the validator refuses;
* the GPU lock and version blocks read without writing.

Nothing here translates, starts a model or a process: the hub test environment forbids sockets and processes, and
the helper is a fake (the backend with a canned status function), never a real one.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _hub_env  # noqa: E402,F401  (after _isolation)

from daemon import hub_backend, idle_jobs, schema  # noqa: E402
from hub.cli import readiness  # noqa: E402
from hub.settings import registry  # noqa: E402

# The three markers the owner's bad environment carried, plus the family prefix.
BAD_ENV = {"CLAUDE_AGENT_SDK_VERSION": "0.2.1", "CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "claude-vscode"}
# Every shape a project name can take on the owner's machines: registry names, a display name with a space, a
# folder path, case differences, a name too long for the queue, and shapes the validator never accepts.
NAME_SHAPES = ["contacts", "jupiter-tablet", "Jupiter-Tablet", "Jupiter Tablet", "My_App.v2", "saropa_lints", "a",
               "d:\\src\\contacts", "/home/me/contacts", "-leading-dash", "", "x" * 100, "x" * 101, "caf\u00e9"]


def _now() -> datetime:
    """A fixed-zone time for owner records."""
    return datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)


class GuardBlockTests(unittest.TestCase):
    """The ``guard`` block counts exactly what the gate refuses."""

    def test_the_owners_bad_environment_is_named_marker_by_marker(self):
        """CLAUDE_AGENT_SDK_VERSION, CLAUDECODE and CLAUDE_CODE_ENTRYPOINT each refuse."""
        block = readiness.guard_block(dict(BAD_ENV))
        self.assertFalse(block["ok"])
        self.assertEqual(block["markers"], sorted(BAD_ENV))

    def test_each_marker_refuses_alone(self):
        """No single marker slips through because another one is absent."""
        for name in BAD_ENV:
            with self.subTest(name=name):
                self.assertFalse(readiness.guard_block({name: "1"})["ok"])

    def test_user_configuration_and_empty_values_do_not_refuse(self):
        """CLAUDE_CODE_TMPDIR is the owner's own setting, and an empty variable is not a session."""
        self.assertTrue(readiness.guard_block({"CLAUDE_CODE_TMPDIR": "C:\\tmp", "CLAUDECODE": ""})["ok"])

    def test_a_clean_environment_passes(self):
        """The environment the extension spawns with (no markers) is accepted."""
        self.assertEqual(readiness.guard_block({"PATH": "x", "PYTHONIOENCODING": "utf-8"}), {"ok": True, "markers": []})

    def test_the_default_reads_the_live_process_environment(self):
        """With no environment given the block reads os.environ, which is what the extension's child carries."""
        with mock.patch.dict(os.environ, BAD_ENV):
            self.assertFalse(readiness.guard_block()["ok"])


class StaleHelperTests(unittest.TestCase):
    """A helper that carries a marker is reported and its jobs are refused (the extension then restarts it)."""

    def backend(self, found):
        """The real backend with a fake status source and the given environment reading; no queue, no clock."""
        return hub_backend.HubBackend(Path(tempfile.gettempdir()), None, lambda: {"schema": "jobs.v1"}, clock=None,
                                      agent_env=lambda: found)

    def test_status_says_agent_session_when_the_helper_carries_a_marker(self):
        """``idle_check.refused`` is the field the extension reads to find the stale helper."""
        refused = self.backend(["CLAUDECODE"]).status()["idle_check"]["refused"]
        self.assertEqual(refused, idle_jobs.REFUSED_AGENT_SESSION)

    def test_status_is_clean_for_a_helper_without_markers(self):
        """No marker, no refusal: a restarted helper reads clean."""
        self.assertIsNone(self.backend([]).status()["idle_check"]["refused"])

    def test_status_carries_the_hub_version_for_the_version_check(self):
        """The extension compares this with the tool files it would start now."""
        self.assertIn("hub_version", self.backend([]).status())

    def test_the_default_reader_sees_the_leaked_marker_of_the_real_environment(self):
        """The default agent_env is the gate's own reader of os.environ, not a copy that could drift."""
        # clear=True: this very test may run inside an AI agent's shell, whose own markers must not leak into the answer.
        with mock.patch.dict(os.environ, {"CLAUDE_AGENT_SDK_VERSION": "0.2.1"}, clear=True):
            self.assertEqual(hub_backend._agent_env(), ["CLAUDE_AGENT_SDK_VERSION"])  # noqa: SLF001

    def test_a_job_owned_by_a_marked_helper_is_refused(self):
        """The owner record built by a marked helper fails check_owner with the plain refusal sentence."""
        owner = schema.owner_record("dashboard", _now(), agent_env=["CLAUDECODE"], session_verified=True)
        problems = schema.check_owner(owner)
        self.assertEqual(problems, [schema.agent_refusal(["CLAUDECODE"], helper=True)])
        self.assertIn("Stop Background Helper", problems[0])

    def test_a_job_owned_by_a_clean_helper_is_accepted(self):
        """The same record without markers passes, so the restart clears the refusal."""
        owner = schema.owner_record("dashboard", _now(), agent_env=[], session_verified=True)
        self.assertEqual(schema.check_owner(owner), [])


class ScopeShapeTests(unittest.TestCase):
    """Every project-name shape ends as a name the queue accepts or as the tool-wide null scope."""

    def test_the_hub_and_the_helper_use_one_name_pattern(self):
        """The literal in readiness.py equals the validator's, so the check proves what the helper enforces."""
        self.assertEqual(readiness.QUEUE_NAME.pattern, schema._NAME.pattern)  # noqa: SLF001

    def test_every_shape_the_queue_accepts_builds_a_valid_job_and_every_other_is_refused(self):
        """The validator's verdict equals readiness' ``queue_name_ok`` for every shape."""
        owner = schema.owner_record("dashboard", _now(), agent_env=[], session_verified=True)
        command = {"script": "translate", "args": ["run", "x"]}
        for name in NAME_SHAPES:
            with self.subTest(name=name):
                expected = bool(readiness.QUEUE_NAME.match(name))
                try:
                    schema.new_child_job(owner, schema.KIND_TRANSLATE, command, _now(), project=name, locales=["de"])
                    built = True
                except schema.JobRefused:
                    built = False
                self.assertEqual(built, expected)

    def test_tool_wide_scope_is_always_accepted(self):
        """A shape the queue refuses is sent as null, which the helper takes for every kind."""
        owner = schema.owner_record("dashboard", _now(), agent_env=[], session_verified=True)
        job = schema.new_child_job(owner, schema.KIND_TRANSLATE, {"script": "translate", "args": ["run", "x"]}, _now(),
                                   project=None, locales=[])
        self.assertIsNone(job["scope"]["project"])


class ScopeBlockTests(unittest.TestCase):
    """The scope block against a real (temporary) registry."""

    def setUp(self):
        """A hub folder with two registered projects and one project folder on disk."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "hub"
        self.root.mkdir()
        self.folder = Path(self._tmp.name) / "Jupiter Tablet"
        (self.folder / ".saropa" / "translate").mkdir(parents=True)
        projects = {"contacts": {"path": str(Path(self._tmp.name) / "contacts"), "active": True,
                                 "migration_approved": True, "locales": []},
                    "jupiter-tablet": {"path": str(self.folder), "active": False, "migration_approved": False,
                                       "locales": []}}
        (self.root / "registry.json").write_text(json.dumps({"schema": registry.SCHEMA, "projects": projects,
                                                             "order": ["contacts", "jupiter-tablet"]}), encoding="utf-8")

    def test_a_registered_name_resolves_to_itself(self):
        """The name the screens pass is the registry name."""
        block = readiness.scope_block("contacts", self.root)
        self.assertEqual((block["state"], block["name"], block["registered"], block["queue_name_ok"], block["approved"]),
                         ("ok", "contacts", True, True, True))

    def test_a_folder_with_a_space_resolves_to_its_registry_name(self):
        """The open folder 'Jupiter Tablet' is the registered 'jupiter-tablet': the queue gets the registry name."""
        block = readiness.scope_block(str(self.folder), self.root)
        self.assertEqual((block["state"], block["name"], block["registered"], block["queue_name_ok"]),
                         ("ok", "jupiter-tablet", True, True))

    def test_a_case_difference_in_the_folder_path_still_resolves(self):
        """Windows paths differ in case between the editor and the registry; the lookup is case-insensitive."""
        block = readiness.scope_block(str(self.folder).upper(), self.root)
        self.assertEqual(block["name"], "jupiter-tablet")

    def test_an_unregistered_project_folder_is_named_not_registered(self):
        """A folder with its own settings but no registry entry: the project check registers it."""
        other = Path(self._tmp.name) / "new project"
        (other / ".saropa" / "translate").mkdir(parents=True)
        block = readiness.scope_block(str(other), self.root)
        self.assertEqual((block["state"], block["registered"], block["queue_name_ok"]), ("not_registered", False, False))

    def test_an_unknown_name_is_reported_with_the_tool_sentence(self):
        """Neither a registry name nor a folder: unknown_project, with the detail the tool words."""
        block = readiness.scope_block("nope", self.root)
        self.assertEqual(block["state"], "unknown_project")
        self.assertTrue(block["detail"])

    def test_a_damaged_registry_is_its_own_state(self):
        """A registry that cannot be read is never shown as 'no projects'."""
        (self.root / "registry.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(readiness.scope_block("contacts", self.root)["state"], "registry_damaged")


class LocksAndVersionsTests(unittest.TestCase):
    """The GPU lock and version blocks read only."""

    def test_no_record_is_free_and_nothing_is_written(self):
        """A free lock is reported free and creates no file."""
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"SAROPA_GPU_LOCK_DIR": folder}):
            self.assertEqual(readiness.locks_block()["gpu"]["state"], "free")
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_a_record_of_a_dead_process_is_stale_and_left_in_place(self):
        """A stale record is named, not removed: the next run replaces it."""
        import socket
        from hub.translate import gpu_lock
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"SAROPA_GPU_LOCK_DIR": folder}):
            path = gpu_lock.lock_path()
            path.write_text(json.dumps({"pid": 99999999, "host": socket.gethostname(), "label": "old"}), encoding="utf-8")
            with mock.patch.object(gpu_lock, "_process_stamp", return_value=None):
                self.assertEqual(readiness.locks_block()["gpu"]["state"], "stale")
            self.assertTrue(path.exists())

    def test_the_callers_own_lock_is_held_not_stale(self):
        """This process's own record (a nested use) reads held with its own pid, never stale pid 0."""
        import socket
        from hub.translate import gpu_lock
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"SAROPA_GPU_LOCK_DIR": folder}):
            gpu_lock.lock_path().write_text(
                json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "label": "mine"}), encoding="utf-8")
            block = readiness.locks_block()["gpu"]
        self.assertEqual((block["state"], block["label"], block["pid"]), ("held", "mine", os.getpid()))

    def test_a_live_foreign_holder_is_held(self):
        """A record of a running process of another job is held, with its label."""
        import socket
        from hub.translate import gpu_lock
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"SAROPA_GPU_LOCK_DIR": folder}):
            path = gpu_lock.lock_path()
            path.write_text(json.dumps({"pid": os.getpid() + 1, "host": socket.gethostname(), "label": "Contacts"}),
                            encoding="utf-8")
            with mock.patch.object(gpu_lock, "_process_stamp", return_value="alive"):
                block = readiness.locks_block()["gpu"]
        self.assertEqual((block["state"], block["label"]), ("held", "Contacts"))

    def test_versions_match_on_major_and_minor_only(self):
        """A patch difference is compatible; a minor difference is not; an unknown version says None."""
        with mock.patch("hub.tool_info.tool_version", return_value="0.9.1"):
            self.assertTrue(readiness.versions_block("0.9.7")["compatible"])
            self.assertFalse(readiness.versions_block("0.10.0")["compatible"])
            self.assertIsNone(readiness.versions_block(None)["compatible"])

    def test_the_document_has_every_block_and_the_schema(self):
        """The document the extension parses: schema, guard, scope, locks, versions."""
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"SAROPA_GPU_LOCK_DIR": folder}):
            doc = readiness.document("nope", Path(folder), "0.9.1", environ={})
        self.assertEqual(sorted(doc), ["guard", "locks", "schema", "scope", "versions"])
        self.assertEqual(doc["schema"], readiness.SCHEMA)


if __name__ == "__main__":
    unittest.main()
