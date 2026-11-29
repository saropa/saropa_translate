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
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import json  # noqa: E402
import shutil  # noqa: E402
import unittest  # noqa: E402

from daemon import api, server  # noqa: E402
from daemon import hub_backend as hb  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import status as st  # noqa: E402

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
        self.assertEqual((done["affected"], done["refused"]), (preview["affected"], []))
        self.assertEqual(len(done["jobs"]), 1)
        job = self.queue.get(done["jobs"][0]).job
        self.assertEqual((job["scope"]["project"], job["scope"]["locales"], job["owner"]["surface"]),
                         ("seeded_app", ["fr"], "dashboard"))
        from hub.memory import LevelStore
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
        self.assertEqual(statuses["index-translate-9b"], "vendor-only")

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
        self.assertEqual(status, 200)
        self.assertEqual((res["removed"], res["refused"]), (1, []))
        self.assertEqual(res["source_edits"], ["lib/l10n/app_en.arb"])
        self.assertNotIn("unusedKey", json.loads((self.arb / "lib/l10n/app_de.arb").read_text(encoding="utf-8")))
        # Owner rule: the US English source catalog is never edited.
        self.assertEqual((self.arb / "lib/l10n/app_en.arb").read_text(encoding="utf-8"), english)
        # The write went through C6, so its backup is under the hub folder (not %LOCALAPPDATA% guessed).
        self.assertTrue((self.hub / "backups").is_dir())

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


class SetupTests(LiveActions):
    """Setup fixes (task 10) without a stored profile: a clear reason, never a blank failure."""

    def test_without_profile(self):
        status, body = self.act({"kind": "setup.apply", "item_id": "x", "confirmed_by": "click"})
        self.assertEqual((status, body["error"]["code"]), (503, api.ERR_UNAVAILABLE))
        self.assertIn("pc_profile", body["error"]["problems"][0])


if __name__ == "__main__":
    unittest.main()
