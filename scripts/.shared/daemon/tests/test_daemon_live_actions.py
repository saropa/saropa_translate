"""The live dashboard's actions end to end over a real hub (WS08 open items 5 and 6).

Why: ``test_daemon_server.py`` checks the dispatch of each action with
stand-ins for the hub. These tests send the exact request bodies
``dashboard/js/pages.js`` sends, through ``App.handle`` (no socket:
``_hub_env`` blocks them) to the real ``HubBackend``, over copies of two
fixture projects registered in a temp hub folder. So each answer is what the
real C12, C13, C15, C11 and WS23 calls return, in the shape the page reads,
and a refusal reaches the page as the error envelope with its reasons.

Not covered here (LOCAL, ``bugs/human/WS08_LIVE_DASHBOARD_PC_CHECKS.md``):
the setup fixes (they change Windows user settings), DPAPI behind the key
store, and the pages in a real browser on the owner's PC.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
# translate.py sits beside the shared folder; its hub_argv builds the command a job child runs.
sys.path.append(str(_SHARED.parent))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from daemon import api, server  # noqa: E402
from daemon import hub_backend as hb  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import runner  # noqa: E402
from daemon import status as st  # noqa: E402
# Imported before any test patches hub.keyscan: a first import under a patch would keep the fake writer for good.
from hub.cli import keyscan as _keyscan_cli  # noqa: E402,F401

PORT = 47124
HOST = f"127.0.0.1:{PORT}"
TOKEN = "live-actions-token"  # secret-guard: allow (fake test session token)
SEEDED = _hub_env.fixture_dir("audit") / "seeded"
ARB = _hub_env.fixture_dir("keyscan") / "arb"


class LiveActions(unittest.TestCase):
    """A temp hub with two registered, approved projects, served by the real backend."""

    def setUp(self):
        self.tmp = env.temp_dir(self)
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        self.seeded = self.tmp / "seeded"
        self.arb = self.tmp / "arb"
        shutil.copytree(SEEDED, self.seeded)
        shutil.copytree(ARB, self.arb)
        (self.hub / "registry.json").write_text(json.dumps({"schema": "registry.v1", "projects": {
            "seeded_app": {"path": str(self.seeded), "migration_approved": True},
            "demo_arb": {"path": str(self.arb), "migration_approved": True}}}), encoding="utf-8")
        self.clock = env.fake_clock()
        self.queue = q.JobQueue.open(self.hub / "journal.jsonl", self.clock)
        from hub.keystore.protector import FakeProtector
        from hub.keystore.store import KeyStore
        self.keys = KeyStore(self.hub / "keys.json", FakeProtector())
        self.backend = hb.HubBackend(self.hub, self.queue,
                                     lambda: st.build(self.clock.now(), st.daemon_block(), self.queue.status_rows()),
                                     clock=self.clock, key_store=self.keys, agent_env=lambda: [])
        # No stored PC profile on a test machine: the setup and PC pages show their empty state.
        self.backend._profile = lambda: None
        self.app = server.App(self.backend, server.Session(self.clock, token=TOKEN), PORT)

    def act(self, body: dict) -> tuple[int, dict]:
        """POST one action as data.js browserTransport does; the status and the parsed answer."""
        resp = self.app.handle(server.Request("POST", "/api/action", {
            "host": HOST, "x-saropa-session": TOKEN, "content-type": "application/json"},
            json.dumps(body).encode("utf-8")))
        return resp.status, json.loads(resp.body)

    def run_job(self, job_id: str) -> int:
        """Carry out a queued change job as the helper's child would: its command, with its click, in this process."""
        from hub import cli  # noqa: PLC0415
        import translate  # noqa: PLC0415
        job = self.queue.get(job_id).job
        self.assertEqual((job["kind"], job["consent"]["by"]), ("change", "click"))
        args = job["command"]["args"]
        # The click reaches the command as its typed "yes"; no model go-ahead is ever part of it.
        from hub.engines.gate import agent_variables  # noqa: PLC0415
        agent = {name.upper() for name in agent_variables(os.environ)}
        env_in = runner.job_env(job, {k: v for k, v in os.environ.items() if k.upper() not in agent}, job_id)
        self.assertNotIn("SAROPA_TRANSLATE_OWNER_GO", env_in)
        with mock.patch.dict(os.environ, env_in, clear=True), contextlib.redirect_stdout(out := io.StringIO()), \
                contextlib.redirect_stderr(err := io.StringIO()):
            code = cli.main(translate.hub_argv(args[0], args[1:]))
        if code:
            print(args, err.getvalue())
        return code

    def view(self, name: str) -> object:
        """GET one view as the pages do."""
        resp = self.app.handle(server.Request("GET", f"/api/view/{name}", {"host": HOST, "x-saropa-session": TOKEN}))
        self.assertEqual(resp.status, 200, name)
        return json.loads(resp.body)


class LevelTests(LiveActions):
    """Levels page (task 6): count first, then the WS09 write, then the daemon jobs."""

    def test_view_lists_every_registered_project(self):
        view = self.view("levels")
        self.assertEqual({r["project"] for r in view["counts"]}, {"seeded_app", "demo_arb"})
        self.assertIn("queue", view["actions"])

    def test_preview_then_queue_writes_history_and_makes_jobs(self):
        filters = {"project": "seeded_app", "locale": "fr"}
        status, preview = self.act({"kind": "levels.preview", "action": "queue", "filters": filters})
        self.assertEqual(status, 200)
        self.assertGreater(preview["affected"], 0)
        status, done = self.act({"kind": "levels.apply", "action": "queue", "filters": filters, "reason": ""})
        self.assertEqual(status, 200)
        # The page's count and the write agree: what the preview promised is what changed.
        self.assertEqual((done["affected"], done["refused"], done["queued"]), (preview["affected"], [], True))
        # The change and then its translation, both in the line; nothing is written before the change job runs.
        self.assertEqual(len(done["jobs"]), 2)
        from hub.memory import LevelStore
        self.assertEqual(len(LevelStore.for_project(self.seeded).records()), 0)
        self.assertEqual(self.run_job(done["jobs"][0]), 0)
        job = self.queue.get(done["jobs"][1]).job
        self.assertEqual((job["scope"]["project"], job["scope"]["locales"], job["owner"]["surface"]),
                         ("seeded_app", ["fr"], "dashboard"))
        self.assertEqual(len(LevelStore.for_project(self.seeded).records()), done["affected"])

    def test_selection_scope(self):
        string = next(s for s in self.view("levels")["strings"] if s["project"] == "demo_arb")
        selection = [{k: string[k] for k in ("project", "resource", "key", "locale")}]
        status, preview = self.act({"kind": "levels.preview", "action": "block", "filters": {"selection": selection}})
        # Exactly the ticked string is counted (the daemon applies exactly that one).
        self.assertEqual((status, preview["matched"]), (200, 1))
        status, done = self.act({"kind": "levels.apply", "action": "block", "filters": {"selection": selection},
                                 "reason": "test"})
        self.assertEqual((status, done["affected"]), (200, preview["affected"]))

    def test_unknown_level_action_is_an_error_envelope(self):
        status, body = self.act({"kind": "levels.preview", "action": "teleport", "filters": {}})
        self.assertEqual(status, 400)
        self.assertEqual((body["ok"], body["error"]["code"]), (False, api.ERR_INVALID))
        self.assertTrue(body["error"]["problems"])


class SettingsAndModelTests(LiveActions):
    """Configuration and model choice pages (tasks 4b, 7): C15 change requests and the C11 table."""

    def test_models_page_is_bound_to_quality_for(self):
        view = self.view("models")
        self.assertTrue(view["available"])
        statuses = {m["model_id"]: m["status"] for m in view["models"]}
        self.assertEqual(statuses["qwen3.5"], "measured")
        # Round 1 added a measured check rating for index-translate-9b; hy-mt2-7b still has vendor figures only.
        self.assertEqual(statuses["index-translate-9b"], "measured")
        self.assertEqual(statuses["hy-mt2-7b"], "vendor-only")

    def test_choose_a_model_version(self):
        model = next(m for m in self.view("models")["models"] if m["model_id"] == "qwen3.5")
        tag = model["versions"][0]["tag"]
        status, res = self.act({"kind": "settings.change", "request": {
            "scope": "shared", "path": "shared.model_selection", "value": {"model": "qwen3.5", "version": tag},
            "reason": ""}})
        self.assertEqual((status, res["status"], res["problems"]), (200, "applied", []))
        selection = self.view("models")["selection"]
        self.assertEqual((selection["model"], selection["version"]), ("qwen3.5", tag))

    def test_unknown_version_says_why(self):
        status, res = self.act({"kind": "settings.change", "request": {
            "scope": "shared", "path": "shared.model_selection", "value": {"model": "qwen3.5", "version": "nope"},
            "reason": ""}})
        self.assertEqual((status, res["status"]), (200, "invalid"))
        self.assertIn("no version", res["problems"][0])


class KeyTests(LiveActions):
    """API keys (task 9, C13): the answer carries the new status and never the value."""

    def test_set_and_delete(self):
        fake = "sk-" + "e" * 30
        status, res = self.act({"kind": "keys.set", "engine": "deepl", "value": fake})
        self.assertEqual((status, res), (200, {"engine": "deepl", "status": "present"}))
        self.assertEqual(self.keys.get("deepl"), fake)
        status, res = self.act({"kind": "keys.delete", "engine": "deepl"})
        self.assertEqual((status, res["status"]), (200, "absent"))
        self.assertEqual(self.keys.status("deepl"), "absent")

    def test_value_never_in_any_answer(self):
        fake = "sk-" + "d" * 30
        self.act({"kind": "keys.set", "engine": "deepl", "value": fake})
        for name in api.VIEWS:
            resp = self.app.handle(server.Request("GET", f"/api/view/{name}?name=seeded_app&locale=fr",
                                                  {"host": HOST, "x-saropa-session": TOKEN}))
            self.assertNotIn(fake, resp.body.decode("utf-8"), name)


class KeyScanTests(LiveActions):
    """Key scan removal (task 11, WS23 task 4): preview, then the C6 write; the source is never edited."""

    def test_preview_then_remove(self):
        english = (self.arb / "lib/l10n/app_en.arb").read_text(encoding="utf-8")
        status, preview = self.act({"kind": "keyscan.preview_remove", "project": "demo_arb", "keys": ["unusedKey"]})
        self.assertEqual(status, 200)
        self.assertTrue(any(line.startswith("-") and "unusedKey" in line for line in preview["lines"]))
        status, res = self.act({"kind": "keyscan.remove", "project": "demo_arb", "keys": ["unusedKey"]})
        self.assertEqual((status, res["queued"]), (200, True))
        self.assertEqual(res["source_edits"], ["lib/l10n/app_en.arb"])
        # Queued, not done: the language file still holds the key until the job runs.
        self.assertIn("unusedKey", json.loads((self.arb / "lib/l10n/app_de.arb").read_text(encoding="utf-8")))
        self.assertEqual(self.run_job(res["jobs"][0]), 0)
        self.assertNotIn("unusedKey", json.loads((self.arb / "lib/l10n/app_de.arb").read_text(encoding="utf-8")))
        # Owner rule: the US English source catalog is never edited.
        self.assertEqual((self.arb / "lib/l10n/app_en.arb").read_text(encoding="utf-8"), english)
        # The write went through C6, so its backup is under the hub folder (not %LOCALAPPDATA% guessed).
        self.assertTrue((self.hub / "backups").is_dir())

    def share_english(self, key_scan: dict) -> None:
        """Add a web resource on the same English file, with its own German file."""
        path = self.arb / ".saropa/translate" / "config.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["resources"].append({"name": "web", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                                    "pattern": "lib/l10n/web_{file_tag}.arb", "locales": ["de"],
                                    "key_scan": key_scan})
        path.write_text(json.dumps(config), encoding="utf-8")
        shutil.copyfile(self.arb / "lib/l10n/app_de.arb", self.arb / "lib/l10n/web_de.arb")

    def test_shared_english_file_is_one_removal(self):
        """Before: previewed and removed once per resource. After: one plan, the English file listed once."""
        self.share_english({"functions": ["lookup"]})
        status, preview = self.act({"kind": "keyscan.preview_remove", "project": "demo_arb", "keys": ["unusedKey"]})
        self.assertEqual(status, 200)
        self.assertEqual(sum(1 for line in preview["lines"] if line.startswith("+++ b/lib/l10n/app_en.arb")), 1)
        status, res = self.act({"kind": "keyscan.remove", "project": "demo_arb", "keys": ["unusedKey"]})
        self.assertEqual((status, res["source_edits"]), (200, ["lib/l10n/app_en.arb"]))
        self.assertEqual(self.run_job(res["jobs"][0]), 0)
        for name in ("app_de.arb", "web_de.arb"):
            self.assertNotIn("unusedKey", json.loads((self.arb / "lib/l10n" / name).read_text(encoding="utf-8")))

    def test_shared_text_another_resource_reads_is_refused(self):
        """The helper's removal follows the same shared-file rule as the command."""
        (self.arb / "web").mkdir()
        (self.arb / "web/page.dart").write_text("final a = lookup('unusedKey');\n", encoding="utf-8")
        self.share_english({"functions": ["lookup"], "sources": ["lib/**/*.dart", "web/**/*.dart"]})
        before = (self.arb / "lib/l10n/app_de.arb").read_bytes()
        status, body = self.act({"kind": "keyscan.remove", "project": "demo_arb", "keys": ["unusedKey"]})
        self.assertEqual((status, body["error"]["code"]), (409, api.ERR_REFUSED))
        self.assertEqual((self.arb / "lib/l10n/app_de.arb").read_bytes(), before)

    def test_clash_refusal_says_what_to_change(self):
        """A language file read in two formats is refused with the settings change that clears it."""
        path = self.arb / ".saropa/translate" / "config.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["resources"].append({"name": "flat", "adapter": "web_json", "source": "lib/l10n/app_en.arb",
                                    "pattern": "lib/l10n/app_{file_tag}.arb", "locales": ["de"],
                                    "key_scan": {"enabled": False}})
        path.write_text(json.dumps(config), encoding="utf-8")
        status, body = self.act({"kind": "keyscan.preview_remove", "project": "demo_arb", "keys": ["unusedKey"]})
        self.assertEqual((status, body["error"]["code"]), (409, api.ERR_REFUSED))
        self.assertIn("translation settings file", body["error"]["problems"][-1])

    def test_unscanned_resource_is_said_before_and_after(self):
        """The page shows which resource was not checked in the preview and in the result."""
        self.share_english({"enabled": False})
        _, preview = self.act({"kind": "keyscan.preview_remove", "project": "demo_arb", "keys": ["unusedKey"]})
        self.assertIn("No key scan runs for web", preview["lines"][-1])
        _, res = self.act({"kind": "keyscan.remove", "project": "demo_arb", "keys": ["unusedKey"]})
        self.assertIn("No key scan runs for web", res["text"])

    def test_used_key_is_refused_with_a_reason(self):
        status, body = self.act({"kind": "keyscan.remove", "project": "demo_arb", "keys": ["plainKey"]})
        self.assertEqual((status, body["error"]["code"]), (409, api.ERR_REFUSED))
        self.assertIn("unused", body["error"]["problems"][0])

    def test_unapproved_project_is_refused(self):
        (self.hub / "registry.json").write_text(json.dumps({"schema": "registry.v1", "projects": {
            "demo_arb": {"path": str(self.arb), "migration_approved": False}}}), encoding="utf-8")
        status, body = self.act({"kind": "keyscan.remove", "project": "demo_arb", "keys": ["unusedKey"]})
        self.assertEqual((status, body["error"]["code"]), (409, api.ERR_REFUSED))
        self.assertIn("not approved", body["error"]["problems"][0])

    def test_queued_removal_keeps_its_undo_run(self):
        """Gap d: the job's command records the backup run that Undo restores."""
        _, res = self.act({"kind": "keyscan.remove", "project": "demo_arb", "keys": ["unusedKey"]})
        self.assertEqual(self.run_job(res["jobs"][0]), 0)
        self.assertTrue(any((self.hub / "backups").rglob("*")))

    def direct_removal(self, keys: list) -> dict:
        """The removal as the agent (MCP) path runs it; the dashboard click queues a job instead."""
        return self.backend._keyscan({"project": "demo_arb", "keys": keys}, True)

    def test_dashboard_removal_without_undo_record_says_so(self):
        """Gap d (and b): values removed but Undo not recorded: the text says so and names the backup folder."""
        from hub.write.backup import BackupError
        with mock.patch("hub.cli.keyscan.file_undo.finish", side_effect=BackupError("record failed")):
            res = self.direct_removal(["unusedKey"])
        self.assertIsNone(res["backup_run"])
        self.assertIn("Undo could not be recorded", res["text"])
        self.assertIn("backups", res["text"])

    def test_dashboard_error_after_a_write_names_what_went(self):
        """Gap d (and a): an error after a value was written refuses with the count and the way back, not a bare crash."""
        from hub.keyscan import remove as remove_mod
        real = remove_mod.c6_writer

        def make(project, run_id, reason, provenance=None):
            inner = real(project, run_id, reason, provenance)

            class After:
                """Writes the first value, then fails like a disk error."""
                check = getattr(inner, "check", None)
                calls = 0

                def __call__(self, *a, **k):
                    After.calls += 1
                    if After.calls == 2:
                        raise RuntimeError("disk gone")
                    return inner(*a, **k)
            return After()
        path = self.arb / "lib/l10n"
        for tag in ("en", "de"):
            f = path / f"app_{tag}.arb"
            data = json.loads(f.read_text(encoding="utf-8"))
            data["spareKey"] = "x"
            f.write_text(json.dumps(data), encoding="utf-8")
        with mock.patch("hub.keyscan.c6_writer", make):
            with self.assertRaises(server.ActionError) as refused:
                self.direct_removal(["unusedKey", "spareKey"])
        self.assertEqual(refused.exception.code, api.ERR_REFUSED)
        self.assertIn("stopped after 1 values were removed", refused.exception.problems[0])
        self.assertIn("restore demo_arb --run", refused.exception.problems[0])

    def test_failing_run_close_keeps_the_original_error_and_undo(self):
        """Close failure on the error path: the original error and the partial-removal Undo answer still come back.

        Before the fix a raise from end_run inside the error path replaced the original error, so values had been
        removed while the page showed an unrelated close failure and no Undo hint.
        """
        from hub.keyscan import remove as remove_mod
        real = remove_mod.c6_writer

        def make(project, run_id, reason, provenance=None):
            inner = real(project, run_id, reason, provenance)

            class After:
                """Writes the first value, then fails like a disk error."""
                check = getattr(inner, "check", None)
                calls = 0

                def __call__(self, *a, **k):
                    After.calls += 1
                    if After.calls == 2:
                        raise RuntimeError("disk gone")
                    return inner(*a, **k)
            return After()
        path = self.arb / "lib/l10n"
        for tag in ("en", "de"):
            f = path / f"app_{tag}.arb"
            data = json.loads(f.read_text(encoding="utf-8"))
            data["spareKey"] = "x"
            f.write_text(json.dumps(data), encoding="utf-8")
        closes = []

        def failing_close(run_id):
            """Stands in for end_run: records the call, then fails like a re-verify that cannot read a file."""
            closes.append(run_id)
            raise OSError("close failed")
        with mock.patch("hub.keyscan.c6_writer", make), mock.patch("hub.write.end_run", failing_close):
            with self.assertRaises(server.ActionError) as refused:
                self.direct_removal(["unusedKey", "spareKey"])
        # The close was attempted exactly once and its failure did not leak into the answer.
        self.assertEqual(len(closes), 1)
        # The stand-in closed nothing: end the run for real, or a later test of this process trips over its
        # deleted temp files (test_variants_adapt failed that way in a batch).
        from hub.write import end_run  # noqa: PLC0415
        end_run(closes[0])
        self.assertEqual(refused.exception.code, api.ERR_REFUSED)
        problem = refused.exception.problems[0]
        self.assertIn("disk gone", problem)
        self.assertNotIn("close failed", problem)
        self.assertIn("stopped after 1 values were removed", problem)
        self.assertIn("restore demo_arb --run", problem)


class SetupTests(LiveActions):
    """Setup fixes (task 10) without a stored profile: a clear reason, never a blank failure."""

    def test_without_profile(self):
        status, body = self.act({"kind": "setup.apply", "item_id": "x", "confirmed_by": "click"})
        self.assertEqual((status, body["error"]["code"]), (503, api.ERR_UNAVAILABLE))
        self.assertIn("pc_profile", body["error"]["problems"][0])


if __name__ == "__main__":
    unittest.main()
