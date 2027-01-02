"""Settings library, contract C15 (WS07 task 9, owner ruling R28), and ``settings`` CLI.

Why these tests: every configuration screen (WS08 dashboard, WS13
extension) goes through this library, so its rules are pinned here on
temp hub folders: the view has the C15 shape with defaults (WS21 language
list ``["fr"]``); a valid change is written atomically with one history
record; an invalid value is refused with nothing written; a project whose
migration is not approved never gets a write, only a change set for a D35
bug; the model choice goes through ``hub.models``; keys appear only as
present or absent (C13, ruling R26) and can never be set here.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import datetime  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli, keystore, settings  # noqa: E402
from hub.settings import keys_bridge, models_bridge, paths  # noqa: E402

SEEDED = _hub_env.fixture_dir("audit") / "seeded"
NOW = datetime.datetime(2026, 12, 1, 10, 0, 0, tzinfo=datetime.timezone.utc)
FAKE_KEY = "fake-test-key-0123456789"


class _Hub(unittest.TestCase):
    """A temp hub root with a registry of one approved and one unapproved project."""

    def setUp(self):
        """Registry: seeded_app (approved), locked_app (not approved), both the seeded fixture."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_settings_test_")
        self.root = Path(self._tmp.name)
        registry = {"schema": "registry.v1", "projects": {
            "seeded_app": {"path": str(SEEDED), "migration_approved": True},
            "locked_app": {"path": str(SEEDED)}}}
        (self.root / "registry.json").write_text(json.dumps(registry), encoding="utf-8")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def change(self, scope: str, path: str, value, reason: str = "test") -> settings.ChangeResult:
        """Apply one change request at the fixed test time."""
        return settings.apply_change({"scope": scope, "path": path, "value": value, "reason": reason},
                                     self.root, actor="test", now=NOW)

    def files(self) -> list[str]:
        """Every file under the hub root, relative (to prove what was written)."""
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())


class ViewTests(_Hub):
    """The settings.v1 read view."""

    def test_shape_and_defaults(self):
        """C15 fields with defaults; nothing is written by reading."""
        before = self.files()
        view = settings.view(self.root)
        self.assertEqual(view["schema"], "settings.v1")
        self.assertIsNone(view["ui_locale"])
        self.assertEqual(set(view["shared"]), {"languages", "model_selection", "glossary", "do_not_translate",
                                               "schedule", "limits", "storage", "daemon", "engine", "tm", "keys_from_env",
                                               "agents", "protected_folders", "always_remove_broken", "backups"})
        self.assertEqual(view["shared"]["languages"], ["fr"])
        # WS25 (D36): an agent may act when the user directs it, by default.
        self.assertEqual(view["shared"]["agents"], {"access": "user_directed"})
        # WS20 open item 2: reading keys from the environment is off until the user turns it on.
        self.assertIs(view["shared"]["keys_from_env"], False)
        self.assertEqual(view["keys"], [])
        self.assertEqual(set(view["source"]), {"shared", "projects", "keys"})
        self.assertEqual(self.files(), before)

    def test_projects_from_config_and_editability(self):
        """Project settings come from its config; editable follows the migration approval."""
        projects = {p["name"]: p for p in settings.view(self.root)["projects"]}
        seeded, locked = projects["seeded_app"], projects["locked_app"]
        self.assertTrue(seeded["editable"])
        self.assertIsNone(seeded["editable_reason"])
        self.assertFalse(locked["editable"])
        self.assertEqual(locked["editable_reason"], settings.NOT_APPROVED)
        self.assertEqual(seeded["settings"]["locales"], ["de", "fr", "ja"])
        self.assertEqual(seeded["settings"]["do_not_translate"], ["Saropa"])
        self.assertEqual(seeded["settings"]["parity_exceptions"],
                         [{"key": "legal_*", "approved_on": "2026-11-01",
                           "reason": "German legal text names no product"}])
        self.assertIs(seeded["settings"]["allow_cloud_engines"], False)
        self.assertEqual(seeded["config_findings"], [])

    def test_project_problems_are_config_findings(self):
        """A missing folder and a broken config show up per project, not as a crash."""
        broken = self.root / "broken"
        (broken / ".saropa/translate").mkdir(parents=True)
        (broken / ".saropa/translate" / "config.json").write_text("{}", encoding="utf-8")
        registry = {"schema": "registry.v1", "projects": {
            "gone": {"path": str(self.root / "nope")}, "broken": {"path": str(broken)}}}
        (self.root / "registry.json").write_text(json.dumps(registry), encoding="utf-8")
        projects = {p["name"]: p for p in settings.view(self.root)["projects"]}
        self.assertEqual(projects["gone"]["config_findings"][0]["rule_id"], "project.root_missing")
        self.assertEqual(projects["broken"]["config_findings"][0]["rule_id"], "config.invalid")
        self.assertNotIn(str(self.root), json.dumps(projects))

    def test_damaged_shared_file_raises(self):
        """A damaged shared.json is never shown as defaults (invariant 3)."""
        paths.shared_file(self.root).parent.mkdir(parents=True)
        paths.shared_file(self.root).write_text("{", encoding="utf-8")
        with self.assertRaises(settings.SettingsError):
            settings.view(self.root)
        with self.assertRaises(settings.SettingsError):
            self.change("shared", "shared.languages", ["de"])

    def test_keys_show_status_only(self):
        """A stored key reads as "present"; its value appears nowhere in the view."""
        store = keystore.KeyStore(keys_bridge.key_file(self.root), protector=keystore.FakeProtector())
        store.set("deepl", FAKE_KEY)
        with mock.patch.object(models_bridge, "keyed_engines", return_value=["deepl", "openai"]):
            view = settings.view(self.root, key_store=store)
        # "stored" tells a key in the file from one supplied by an environment variable.
        self.assertEqual(view["keys"], [{"engine_id": "deepl", "status": "present", "stored": True},
                                        {"engine_id": "openai", "status": "absent", "stored": False}])
        self.assertEqual(view["source"]["keys"], "key store")
        self.assertNotIn(FAKE_KEY, json.dumps(view))

    def test_no_protector_reads_as_unavailable(self):
        """Off Windows the default store has no protector; the view says so instead of failing."""
        keys_bridge.key_file(self.root).write_text(json.dumps({"protector": "dpapi", "keys": {}}),
                                                   encoding="utf-8")
        with mock.patch.object(models_bridge, "keyed_engines", return_value=["deepl"]), \
                mock.patch.object(keystore.KeyStore, "status", side_effect=keystore.KeyStoreError("none")):
            view = settings.view(self.root)
        self.assertEqual((view["keys"], view["source"]["keys"]), ([], keys_bridge.UNAVAILABLE))


class PathTests(unittest.TestCase):
    """The hub root agrees with hub.models, so the model choice lands under the same root."""

    def test_same_environment_variable_as_model_settings(self):
        """paths.SETTINGS_ENV equals model_settings.SETTINGS_ENV, and both resolve the same root."""
        model_settings = models_bridge._modules()[0]
        self.assertEqual(paths.SETTINGS_ENV, model_settings.SETTINGS_ENV)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {paths.SETTINGS_ENV: tmp}):
            self.assertEqual(model_settings.settings_dir(), paths.hub_root() / "models")


class SharedChangeTests(_Hub):
    """Changes to shared settings and ui_locale."""

    def test_valid_change_writes_and_records_history(self):
        """Applied: the view shows it and one history record holds who, when, old, new, reason."""
        result = self.change("shared", "shared.languages", ["fr", "de"], "add German")
        self.assertEqual(result.status, settings.APPLIED)
        self.assertEqual((result.old, result.new), (["fr"], ["fr", "de"]))
        self.assertEqual(settings.view(self.root)["shared"]["languages"], ["fr", "de"])
        self.assertEqual(settings.history(self.root), [
            {"when": "2026-12-01T10:00:00Z", "who": "test", "scope": "shared", "path": "shared.languages",
             "old": ["fr"], "new": ["fr", "de"], "reason": "add German"}])
        # Atomic write leaves no temp file behind.
        self.assertEqual(self.files(), ["registry.json", "settings/history.jsonl", "settings/shared.json"])

    def test_nested_path_and_reset(self):
        """A nested field is set in context; null resets the section to its default."""
        self.assertEqual(self.change("shared", "shared.schedule.overnight.start", "23:30").status, settings.APPLIED)
        self.assertEqual(self.change("shared", "shared.schedule.overnight.days", ["mon", "tue"]).status,
                         settings.APPLIED)
        self.assertEqual(settings.view(self.root)["shared"]["schedule"],
                         {"overnight": {"start": "23:30", "days": ["mon", "tue"]}})
        self.assertEqual(self.change("shared", "shared.schedule", None).status, settings.APPLIED)
        self.assertEqual(settings.view(self.root)["shared"]["schedule"], {})
        self.assertEqual(len(settings.history(self.root)), 3)

    def test_unchanged_writes_nothing(self):
        """Setting the current value is reported and not recorded."""
        result = self.change("shared", "shared.languages", ["fr"])
        self.assertEqual(result.status, settings.UNCHANGED)
        self.assertEqual(self.files(), ["registry.json"])

    def test_invalid_values_are_refused_and_nothing_written(self):
        """Each section's validator refuses its bad values; no file changes."""
        cases = [("shared.languages", ["en"], "source language"),
                 ("shared.languages", "fr", "must be a list"),
                 ("shared.schedule.overnight.start", "25:00", "HH:MM"),
                 ("shared.schedule.max_gpu_hours_per_night", 30, "at most 24"),
                 ("shared.limits.max_strings", -1, "positive whole number"),
                 ("shared.limits.max_minutes", 5, "unknown limit"),
                 ("shared.glossary", [{"term": ""}], "term"),
                 ("shared.do_not_translate", ["A", "A"], "listed twice"),
                 ("shared.storage.gpu", "x", "unknown storage role"),
                 ("shared.languages.0", "de", "set the whole list"),
                 ("shared.nothing", 1, "unknown setting"),
                 ("ui_locale", "not a tag", "locale tag")]
        for path, value, text in cases:
            with self.subTest(path=path):
                result = self.change("shared", path, value)
                self.assertEqual(result.status, settings.INVALID)
                self.assertTrue(any(text in p for p in result.problems), result.problems)
        self.assertEqual(self.files(), ["registry.json"])

    def test_bad_requests(self):
        """Missing value, unknown field, bad scope and bad path are refused."""
        for request in ({"scope": "shared", "path": "shared.languages"},
                        {"scope": "shared", "path": "shared.languages", "value": [], "extra": 1},
                        {"scope": "everyone", "path": "shared.languages", "value": []},
                        {"scope": "shared", "path": "shared..languages", "value": []}):
            with self.subTest(request=request):
                self.assertEqual(settings.apply_change(request, self.root).status, settings.INVALID)

    def test_ui_locale(self):
        """WS21 settings.ui_locale: stored top-level, null means follow the OS."""
        self.assertEqual(self.change("shared", "ui_locale", "fr").status, settings.APPLIED)
        self.assertEqual(settings.view(self.root)["ui_locale"], "fr")
        self.assertEqual(self.change("shared", "ui_locale", None).status, settings.APPLIED)
        self.assertIsNone(settings.view(self.root)["ui_locale"])

    def test_keys_are_refused(self):
        """Keys change only through the key store (C13); nothing is written."""
        for scope, path in (("shared", "keys.deepl"), ("shared", "shared.keys"), ("project:seeded_app", "settings.keys")):
            with self.subTest(path=path):
                result = self.change(scope, path, FAKE_KEY)
                self.assertEqual(result.status, settings.REFUSED)
                self.assertNotIn(FAKE_KEY, json.dumps(result.as_dict()["problems"]))
        self.assertEqual(self.files(), ["registry.json"])


class ModelSelectionTests(_Hub):
    """shared.model_selection goes through hub.models (WS17)."""

    def test_valid_selection_is_stored_by_model_settings(self):
        """A known model and tag is saved in <root>/models/selection.json, not in shared.json."""
        result = self.change("shared", "shared.model_selection", {"model": "qwen3", "version": "qwen3:8b"})
        self.assertEqual(result.status, settings.APPLIED, result.problems)
        self.assertEqual(result.new["model"], "qwen3")
        self.assertIn("models/selection.json", self.files())
        self.assertNotIn("settings/shared.json", self.files())
        self.assertEqual(settings.view(self.root)["shared"]["model_selection"]["version"], "qwen3:8b")
        self.assertEqual(len(settings.history(self.root)), 1)

    def test_refused_selections(self):
        """Unknown model, unknown version and an excluded model are invalid; nothing stored."""
        for value, text in (({"model": "nope", "version": "x"}, "unknown model"),
                            ({"model": "qwen3", "version": "qwen3:99b"}, "no version"),
                            ({"model": "nllb-200", "version": "JustFrederik/nllb-200-3.3B-ct2-float16"},
                             "excluded"),
                            ({"model": "qwen3"}, "version: required")):
            with self.subTest(value=value):
                result = self.change("shared", "shared.model_selection", value)
                self.assertEqual(result.status, settings.INVALID)
                self.assertTrue(any(text in p for p in result.problems), result.problems)
        self.assertEqual(self.files(), ["registry.json"])


class ProjectChangeTests(_Hub):
    """Per-project changes: editable only after migration approval."""

    def test_editable_project_writes_hub_file(self):
        """Applied to settings/projects/<name>.json; the project folder is never written."""
        before = sorted(p.as_posix() for p in SEEDED.rglob("*"))
        result = self.change("project:seeded_app", "settings.tm.share", "off")
        self.assertEqual(result.status, settings.APPLIED)
        self.assertIn("settings/projects/seeded_app.json", self.files())
        seeded = next(p for p in settings.view(self.root)["projects"] if p["name"] == "seeded_app")
        self.assertEqual(seeded["settings"]["tm"]["share"], "off")
        self.assertEqual(settings.history(self.root)[0]["scope"], "project:seeded_app")
        self.assertEqual(sorted(p.as_posix() for p in SEEDED.rglob("*")), before)

    def test_not_editable_returns_change_set_and_writes_nothing(self):
        """locked_app: status change_set with the D35 payload; no file, no history."""
        result = self.change("project:locked_app", "settings.tm.share", "off", "brand")
        self.assertEqual(result.status, settings.CHANGE_SET)
        self.assertEqual(result.change_set, {
            "kind": settings.CHANGE_SET_KIND, "project": "locked_app", "path": "settings.tm.share",
            "old": "exact", "new": "off", "reason": "brand",
            "requested_at": "2026-12-01T10:00:00Z", "requested_by": "test", "why": settings.NOT_APPROVED})
        self.assertEqual(self.files(), ["registry.json"])

    def test_copies_are_kept_only_while_changes_are_not_allowed(self):
        """Ruling O-S2 (plan step 8): an unapproved project's copy is kept in the tool's folder.

        An approved project refuses it, because its own settings file is then the home. The project folder
        is never written either way.
        """
        before = sorted(p.as_posix() for p in SEEDED.rglob("*"))
        kept = self.change("project:locked_app", "settings.do_not_translate", ["Saropa", "Kykto"], "brand")
        self.assertEqual(kept.status, settings.APPLIED, kept.problems)
        self.assertIn("settings/projects/locked_app.json", self.files())
        locked = next(p for p in settings.view(self.root)["projects"] if p["name"] == "locked_app")
        self.assertEqual(locked["settings"]["do_not_translate"], ["Saropa", "Kykto"])
        self.assertTrue(locked["copy_editable"])
        home = self.change("project:seeded_app", "settings.locales", ["de", "fr"])
        self.assertEqual(home.status, settings.INVALID)
        self.assertIn("project's own settings file", home.problems[0])
        self.assertNotIn("settings/projects/seeded_app.json", self.files())
        self.assertEqual(sorted(p.as_posix() for p in SEEDED.rglob("*")), before)

    def test_invalid_project_values(self):
        """Parity exceptions need a date and a real resource; cloud opt-in needs a real boolean."""
        # The copies are checked on the project that keeps them in the tool's folder (not approved, O-S2).
        cases = [("locked_app", "settings.parity_exceptions", [{"key": "x"}], "approved_on: required"),
                 ("locked_app", "settings.parity_exceptions",
                  [{"key": "x", "approved_on": "2026-11-01", "resource": "web"}], "not a resource name"),
                 ("seeded_app", "settings.allow_cloud_engines", "true", "true or false"),
                 ("locked_app", "settings.locales", ["xx yy"], "locale tag"),
                 ("seeded_app", "settings.engine", "x", "unknown project setting")]
        for name, path, value, text in cases:
            with self.subTest(path=path):
                result = self.change(f"project:{name}", path, value)
                self.assertEqual(result.status, settings.INVALID)
                self.assertTrue(any(text in p for p in result.problems), result.problems)
        self.assertEqual(self.change("project:nope", "settings.locales", []).status, settings.INVALID)
        self.assertEqual(self.files(), ["registry.json"])

    def test_cloud_opt_in_reaches_the_ws20_gate(self):
        """allow_cloud_engines true in the view satisfies hub.keystore.cloud_allowed (WS20 task 7)."""
        def project():
            return next(p for p in settings.view(self.root)["projects"] if p["name"] == "seeded_app")
        self.assertFalse(keystore.cloud_allowed(project()["settings"]))
        self.assertEqual(self.change("project:seeded_app", "settings.allow_cloud_engines", True).status,
                         settings.APPLIED)
        self.assertTrue(keystore.cloud_allowed(project()["settings"]))


class CliTests(_Hub):
    """``settings show|set|history`` on the command line."""

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """Run the CLI in English against this hub root."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.root), *argv])
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def test_set_show_history(self):
        """JSON and bare-text values; show prints the view; history prints the record."""
        self.assertEqual(self.cli("settings", "set", "shared", "shared.languages", '["fr","de"]'),
                         (0, "Saved shared.languages.\n", ""))
        self.assertEqual(self.cli("settings", "set", "shared", "ui_locale", "fr")[0], 0)
        code, out, _ = self.cli("settings", "show")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["shared"]["languages"], ["fr", "de"])
        code, out, _ = self.cli("settings", "history")
        self.assertEqual([r["path"] for r in json.loads(out)], ["shared.languages", "ui_locale"])

    def test_invalid_and_change_set_exit_1(self):
        """Problems go to stderr; a change set is printed as JSON."""
        code, _, err = self.cli("settings", "set", "shared", "shared.languages", '["en"]')
        self.assertEqual(code, 1)
        self.assertIn("source language", err)
        # A per-project row the catalog allows (the project-file copies such as locales are read only since
        # plan step 3), so the request reaches the not-approved project and comes back as a change set.
        code, out, _ = self.cli("settings", "set", "project:locked_app", "settings.tm.share", '"off"')
        self.assertEqual(code, 1)
        self.assertIn(settings.CHANGE_SET_KIND, out)

    def test_pause_preset(self):
        """UI plan 9.7: one word writes the nine busy thresholds; the daemon reads them; other keys are kept.

        Why: the screen's Sooner / Recommended / Later list used to have no word-to-number match, so the
        nine rows said "Not changed on this screen yet". The words must reach the helper's admission rules.
        """
        from daemon import admission  # noqa: PLC0415
        from daemon import settings as daemon_settings  # noqa: PLC0415

        # Nothing saved: the defaults are the recommended preset.
        self.assertEqual(settings.view(self.root)["pause_preset"], "recommended")
        # The battery rule saved beside the nine must survive a preset write (a parent write replaces).
        self.assertEqual(self.change("shared", "shared.daemon.auto_pause.require_ac", False).status, settings.APPLIED)
        self.assertEqual(self.cli("settings", "pause-preset", "sooner")[0], 0)
        view = settings.view(self.root)
        self.assertEqual(view["pause_preset"], "sooner")
        saved = view["shared"]["daemon"]["auto_pause"]
        self.assertIs(saved["require_ac"], False)
        # The helper applies exactly the preset's numbers.
        applied = daemon_settings.resolve(view["shared"]).thresholds
        for key, value in admission.preset("sooner").items():
            self.assertEqual(getattr(applied, key), value, key)
        # One threshold changed by hand is no preset any more.
        self.change("shared", "shared.daemon.auto_pause.cpu_pct", 33)
        self.assertIsNone(settings.view(self.root)["pause_preset"])
        # Back to recommended, and a word that is not a preset is refused by the command line.
        self.assertEqual(self.cli("settings", "pause-preset", "recommended")[0], 0)
        self.assertEqual(settings.view(self.root)["pause_preset"], "recommended")
        self.assertNotEqual(self.cli("settings", "pause-preset", "fastest")[0], 0)

    def test_presets_are_ordered(self):
        """Sooner is stricter than recommended on every threshold, and later is looser."""
        from daemon import admission  # noqa: PLC0415

        # Larger means stricter for these: memory kept free and quiet time.
        stricter_when_larger = {"vram_margin_bytes", "gpu_quiet_seconds", "free_ram_bytes",
                                "offload_ram_extra_bytes"}
        sooner, mid, later = (admission.preset(n) for n in admission.PRESETS)
        # Only sooner waits for the keyboard and mouse; the other two go by load alone.
        self.assertEqual([p["idle_seconds"] for p in (sooner, mid, later)], [600.0, 0.0, 0.0])
        for key in admission.PRESET_FIELDS:
            if key == "idle_seconds":
                continue
            with self.subTest(key=key):
                # A shorter averaging window notices load sooner, so it counts with the "smaller is stricter" rules.
                if key in stricter_when_larger:
                    self.assertGreater(sooner[key], mid[key])
                    self.assertLess(later[key], mid[key])
                else:
                    self.assertLess(sooner[key], mid[key])
                    self.assertGreater(later[key], mid[key])


if __name__ == "__main__":
    unittest.main()
