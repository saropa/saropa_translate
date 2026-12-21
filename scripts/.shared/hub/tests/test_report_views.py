"""Page view models: model quality, levels, configuration, jobs, PC profile, setup, key scan (WS08 tasks 4b, 6, 7, 9-11).

Why these tests: each page has rules the owner set (only measured numbers,
counts before actions, keys never shown, non-editable projects never
written), and those rules live in the Python view models the pages
render. The pages' JavaScript only lays the values out.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import secrets  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import keystore, l10n, report, settings  # noqa: E402
from hub.report import bundle, config_views, levels, ops_views, quality  # noqa: E402
from hub.settings import keys_bridge  # noqa: E402

FIX = _hub_env.fixture_dir("report")


def load(name: str):
    """One JSON fixture."""
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def fake_quality_for():
    """A C11 ``quality_for`` over the fixture records (the real one reads the tracked WS17 store)."""
    records = load("quality.json")["records"]
    return lambda model_id, locale=None: list(records.get(model_id, []))


class QualityTests(unittest.TestCase):
    """Task 4b: measured, vendor-only and untested models; records without sample size hidden."""

    def setUp(self):
        data = load("quality.json")
        self.view = quality.models_view(data["models"], fake_quality_for(), {"model": "model-measured"})
        self.by_id = {m["model_id"]: m for m in self.view["models"]}

    def test_three_cases(self):
        self.assertEqual(self.by_id["model-measured"]["status"], quality.MEASURED)
        self.assertEqual(self.by_id["model-vendor"]["status"], quality.VENDOR_ONLY)
        self.assertEqual(self.by_id["model-untested"]["status"], quality.NOT_TESTED)
        self.assertEqual(self.by_id["model-untested"]["records"], [])

    def test_record_without_sample_size_is_never_shown(self):
        measured = self.by_id["model-measured"]
        self.assertEqual(measured["hidden"], 1)
        self.assertNotIn("ja", measured["locales"])
        self.assertTrue(all(r["sample_size"] for m in self.view["models"] for r in m["records"] if not r["vendor"]))

    def test_every_record_carries_its_source(self):
        for model in self.view["models"]:
            for record in model["records"]:
                # Measured figures need their sample; vendor figures their published reference (C11).
                for key in ("test_id", "test_date", "domain", "source",
                            "source_ref" if record["vendor"] else "sample_size"):
                    self.assertTrue(record[key], key)
        vendor = self.by_id["model-vendor"]["records"]
        self.assertTrue(vendor and all(r["vendor"] for r in vendor))
        # A vendor score is shown as published: no sample, no share made up from counts.
        self.assertEqual([(r["value"], r["sample_size"], r["share"]) for r in vendor], [(0.873, None, None)])

    def test_shares_are_floored_from_counts(self):
        overall = self.by_id["model-measured"]["records"][0]
        self.assertEqual((overall["locale"], overall["share"]), (quality.ALL_LOCALES, "74.3"))

    def test_without_api_the_page_says_unavailable(self):
        view = quality.models_view(load("quality.json")["models"], None)
        self.assertFalse(view["available"])
        self.assertEqual(view["models"], [])

    def test_default_source_is_the_ws17_api(self):
        """Open item 5: the page binds ``hub.models.model_quality.quality_for`` (C11)."""
        from hub.models import model_quality
        self.assertIs(quality.default_source(), model_quality.quality_for)

    def test_real_store_through_the_page(self):
        """The tracked WS17 store: measured, vendor-only, approximate and untested models read as C11 says."""
        from hub.models import model_quality, model_registry
        view = quality.models_view(model_registry.load_registry(), quality.default_source())
        self.assertTrue(view["available"])
        by_id = {m["model_id"]: m for m in view["models"]}
        # The page's status agrees with WS17's own summary for every model in the table.
        for model_id, model in by_id.items():
            self.assertEqual(model["status"], model_quality.quality_summary(model_id)["status"], model_id)
            self.assertEqual(model["hidden"], 0, model_id)
        # Round 1 gave index-translate-9b a measured check rating beside its vendor figures; hy-mt2-7b is vendor-only.
        self.assertEqual(by_id["index-translate-9b"]["status"], quality.MEASURED)
        self.assertEqual(by_id["hy-mt2-7b"]["status"], quality.VENDOR_ONLY)
        self.assertTrue(any(r["approximate"] for r in by_id["nllb-200"]["records"]))

    def test_vendor_record_needs_value_and_reference(self):
        record = dict(load("quality.json")["records"]["model-vendor"][0])
        self.assertTrue(quality.usable(record))
        self.assertFalse(quality.usable(dict(record, source_ref="")))
        self.assertFalse(quality.usable(dict(record, value=True)))
        self.assertFalse(quality.usable(dict(record, source="guess")))

    def test_bool_counts_are_refused(self):
        record = dict(load("quality.json")["records"]["model-measured"][0], denominator=True)
        self.assertFalse(quality.usable(record))


class LevelsTests(unittest.TestCase):
    """Task 6: counts per project and locale, filters at every scope, counts before actions."""

    def setUp(self):
        self.doc = load("levels.json")

    def test_counts_hold_every_level(self):
        rows = levels.counts(self.doc)
        fr = next(r for r in rows if (r["project"], r["locale"]) == ("app_one", "fr"))
        self.assertEqual(fr["counts"], dict.fromkeys(levels.LEVELS, 1))

    def test_blocked_strings_are_skipped(self):
        preview = levels.preview(self.doc, "queue", {"project": "app_one", "locale": "fr"})
        self.assertEqual((preview["matched"], preview["affected"], preview["skipped_blocked"]), (7, 3, 1))
        unblock = levels.preview(self.doc, "unblock", {})
        self.assertEqual((unblock["affected"], unblock["skipped_blocked"]), (1, 0))

    def test_selection_counts_only_the_ticked_strings(self):
        """The page sends {"selection": [...]} for ticked strings; the count is exactly those."""
        picked = [{k: s[k] for k in ("project", "resource", "key", "locale")} for s in self.doc["strings"][:2]]
        preview = levels.preview(self.doc, "block", {"selection": picked, "locale": "ignored"})
        self.assertEqual(preview["matched"], 2)
        self.assertEqual(levels.preview(self.doc, "block", {"selection": []})["matched"], 0)

    def test_upgrade_option_adds_translated(self):
        base = levels.preview(self.doc, "queue", {"locale": "de"})
        more = levels.preview(self.doc, "queue", {"locale": "de"}, upgrade_translated=True)
        self.assertEqual(more["affected"] - base["affected"], 1)

    def test_scopes(self):
        self.assertEqual(levels.preview(self.doc, "block", {"key": "key_*", "locale": "fr"})["matched"], 7)
        self.assertEqual(levels.preview(self.doc, "approve", {"level": ["translated", "blind_approved"]})["affected"], 3)
        self.assertEqual(levels.preview(self.doc, "clear", {"project": "web_two"})["affected"], 1)
        self.assertTrue(levels.preview(self.doc, "reject", {})["needs_reason"])

    def test_unknown_action_and_bad_document(self):
        with self.assertRaises(ValueError):
            levels.preview(self.doc, "delete", {})
        broken = dict(self.doc, strings=[*self.doc["strings"], dict(self.doc["strings"][0])])
        self.assertTrue(levels.check(broken))

    def test_static_bundle_has_no_actions_or_strings(self):
        static = bundle.build(load("audit_populated.json"), extras=bundle.Extras(levels=self.doc))
        self.assertEqual(static["views"]["levels"]["actions"], [])
        self.assertEqual(static["views"]["levels"]["strings"], [])
        live = bundle.build(load("audit_populated.json"), mode=bundle.LIVE, extras=bundle.Extras(levels=self.doc))
        self.assertEqual(live["views"]["levels"]["actions"], list(levels.ACTIONS))


class ConfigTests(unittest.TestCase):
    """Tasks 7, 9 and 11: editable, non-editable and error views; requests match C15; keys never shown."""

    def setUp(self):
        l10n.configure(locale="en")
        self.tmp = Path(tempfile.mkdtemp(prefix="ws08-config-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_editable_and_non_editable_projects(self):
        view = config_views.config_view(load("settings_view.json"), ui_locales=["en"])
        by_name = {p["name"]: p for p in view["projects"]}
        self.assertTrue(by_name["app_one"]["editable"])
        self.assertFalse(by_name["web_two"]["editable"])
        self.assertEqual(by_name["web_two"]["editable_reason"], settings.NOT_APPROVED)
        self.assertEqual({s["scope"] for s in by_name["web_two"]["sections"]}, {"project:web_two"})

    def test_language_choices_come_from_data(self):
        view = config_views.config_view(load("settings_view.json"), ui_locales=["fr", "en"])
        self.assertEqual(view["languages"]["value"], ["fr", "de"])
        self.assertEqual(view["languages"]["choices"], ["de", "fr", "ja", "pt-BR"])
        self.assertEqual(view["ui_locale"]["choices"], ["en", "fr"])

    def test_error_state(self):
        view = config_views.config_error("damaged")
        self.assertEqual(view["error"], "damaged")
        self.assertEqual(view["projects"], [])

    def test_change_requests_are_accepted_by_c15(self):
        request = config_views.change_request("shared", "shared.languages", ["de", "fr"], "test")
        result = settings.apply_change(request, self.tmp, actor="dashboard")
        self.assertEqual(result.status, settings.APPLIED)
        self.assertEqual(settings.view(self.tmp)["shared"]["languages"], ["de", "fr"])

    def test_key_rows_never_carry_a_value(self):
        secret = "fake-" + secrets.token_hex(8)
        store = keystore.KeyStore(self.tmp / "keys.dpapi", protector=keystore.FakeProtector())
        store.set("cloud-a", secret)
        keys, source = keys_bridge.read(self.tmp, ["cloud-a", "cloud-b"], store)
        sv = dict(load("settings_view.json"), keys=keys, source={"keys": source})
        view = config_views.config_view(sv)
        self.assertEqual([(k["engine"], k["status"]) for k in view["keys"]],
                         [("cloud-a", "present"), ("cloud-b", "absent")])
        self.assertEqual(view["keys"][0]["actions"], ["replace", "delete"])
        page = report.html_out.page(bundle.build(load("audit_populated.json"), extras=bundle.Extras(config=view)))
        self.assertNotIn(secret, page)
        self.assertNotIn(secret, json.dumps(view))

    def test_unknown_fields_of_a_key_row_are_dropped(self):
        rows = config_views.key_rows([{"engine_id": "x", "status": "present", "value": "leak"}])
        self.assertEqual(rows, [{"engine": "x", "status": "present", "actions": ["replace", "delete"]}])

    def test_key_from_environment_only_offers_set(self):
        """A key present only through an environment variable cannot be replaced or deleted by the tool."""
        rows = config_views.key_rows([{"engine_id": "x", "status": "present", "stored": False}])
        self.assertEqual(rows, [{"engine": "x", "status": "present", "actions": ["set"]}])


class OpsTests(unittest.TestCase):
    """Tasks 10 and 11: jobs, PC profile, setup and key-scan states."""

    def setUp(self):
        l10n.configure(locale="en")

    def test_jobs_states_and_times(self):
        view = ops_views.jobs_view(load("jobs.json"))
        self.assertEqual({j["state"] for j in view["jobs"]}, {"running", "queued", "done", "failed", "paused"})
        self.assertTrue(all(j["updated_at"] for j in view["jobs"]))
        running = next(j for j in view["jobs"] if j["state"] == "running")
        self.assertEqual(running["progress_pct"], "49.9")
        self.assertEqual(view["alerts"][0]["severity"], "error")
        self.assertFalse(ops_views.jobs_view(None)["available"])

    def test_jobs_memory_line(self):
        """The memory block becomes a checked line; a missing or broken block is no line."""
        doc = load("jobs.json")
        self.assertIsNone(ops_views.jobs_view(doc)["memory"])
        self.assertIsNone(ops_views.jobs_view(None)["memory"])
        doc["memory"] = {"state": "failed", "reason": " the service ended ", "queued": 3, "replayed": None}
        self.assertEqual(ops_views.jobs_view(doc)["memory"], {"state": "failed", "reason": "the service ended", "queued": 3})
        doc["memory"] = {"state": "ready", "reason": "ignored", "queued": True}
        self.assertEqual(ops_views.jobs_view(doc)["memory"], {"state": "ready", "reason": None, "queued": 0})
        doc["memory"] = {"state": "sleeping", "reason": "x" * 400, "queued": -2}
        self.assertEqual(ops_views.jobs_view(doc)["memory"], {"state": "unknown", "reason": "x" * 300, "queued": 0})
        for broken in ("ready", {"state": 1}, []):
            doc["memory"] = broken
            self.assertIsNone(ops_views.jobs_view(doc)["memory"])

    def test_memory_states_match_the_service_launcher(self):
        """The page has a line for every state the hub reports."""
        from hub.memory import tm_process  # noqa: PLC0415
        self.assertEqual(set(ops_views.MEMORY_STATES), set(tm_process.STATES))

    def test_jobs_check(self):
        broken = load("jobs.json")
        broken["jobs"][0]["done"] = 5000
        self.assertTrue(ops_views.check_jobs(broken))

    def test_pc_states_and_point_in_time_labels(self):
        self.assertEqual(ops_views.pc_view(None)["state"], "empty")
        self.assertEqual(ops_views.pc_view(load("profile_invalid.json"))["state"], "error")
        view = ops_views.pc_view(load("profile.json"))
        self.assertEqual(view["state"], "ok")
        ram = next(s for s in view["sections"] if s["name"] == "ram")
        live = {r["field"]: r["point_in_time"] for r in ram["rows"]}
        self.assertTrue(live["available_bytes"])
        self.assertFalse(live["visible_total_bytes"])
        self.assertEqual(ram["measured"], "2026-12-01T09:00:00+00:00")

    def test_setup_items(self):
        view = ops_views.setup_view(load("setup_items.json"))
        by_id = {i["item_id"]: i for i in view["items"]}
        # An instructions-only item: no fix button, no preview, steps to follow.
        sysmem = by_id["gpu.sysmem_fallback"]
        self.assertFalse(sysmem["fixable"])
        self.assertEqual(sysmem["preview"], [])
        self.assertTrue(sysmem["instructions"])
        # The value read from the driver travels to the page.
        self.assertIn("Read from the driver", sysmem["facts"][0])
        self.assertFalse(sysmem["neutral"])
        note = ops_views.setup_view([{"item_id": "x", "state": "ok", "detail": "setup.gpu.sysmem_unread",
                                      "neutral": True}])["items"][0]
        self.assertEqual((note["state_label"], note["facts"]), ("Not checked", []))
        download = by_id["models.installed:fixture/measured:q4"]
        self.assertTrue(download["fixable"])
        self.assertEqual(download["download_bytes"], 6442450944)
        self.assertIn("fixture/measured:q4", download["text"])
        self.assertFalse(ops_views.setup_view(None)["available"])

    def test_keyscan(self):
        view = ops_views.keyscan_view(load("audit_populated.json"))
        self.assertEqual(view["unscanned"], ["app_one"])
        web = view["projects"][0]
        self.assertEqual(web["counts"], {"missing_from_catalog": 1, "unused_in_source": 2, "possibly_used": 1,
                                         "undetermined_calls": 1})
        self.assertEqual(view["removable_kind"], "unused_in_source")


if __name__ == "__main__":
    unittest.main()
