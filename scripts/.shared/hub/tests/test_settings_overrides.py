"""Environment scan of ``settings show`` (plan ``settings_ui.md`` step 2).

Why these tests: a PC variable can silently replace a choice made on a
screen (plan gap G5: ``SAROPA_QWEN_MODEL`` beats the model chosen on
Engines). ``settings show`` must list each set variable with what it
concerns and a status, report the replaced value as coming from the
environment, and never let a secret out: key values, secret-like names and
addresses with a password are listed by name only, and the owner go-ahead is
never listed at all. Every test passes its own environment, so the real PC
environment is never read into an assertion.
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
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import settings  # noqa: E402
from hub.keystore import store as keystore  # noqa: E402
from hub.l10n import load_locale  # noqa: E402
from hub.settings import catalog, overrides  # noqa: E402

# Built at run time so no key-shaped literal sits in this file.
SECRET = "fake" + "-secret-" + "Qx7" * 4


def _text(key: str, **params) -> str:
    """English lookup without choosing a process language (the strings are checked, not the locale)."""
    strings, _problems = load_locale("en")
    return strings[key].format(**params)


class ScanTests(unittest.TestCase):
    """overrides.scan on a given environment."""

    def scan(self, env: dict) -> dict:
        """Scan *env* and index the rows by variable name."""
        return {o["name"]: o for o in overrides.scan(env, _text)}

    def test_only_set_variables_in_catalog_order(self):
        """Unset, empty and blank variables and unrelated names are left out; order follows plan 2.7."""
        found = overrides.scan({"OLLAMA_HOST": "127.0.0.1:11434", "SAROPA_QWEN_MODEL": "qwen3:4b",
                                "SAROPA_TRANSLATE_LOCALE": " ", "PATH": "C:\\Windows", "OLLAMA_MODELS": ""},
                               _text)
        self.assertEqual([o["id"] for o in found], ["G6", "G21"])

    def test_model_pin_beats_engines_choice_and_is_yellow(self):
        """G6 replaces B3 and B4 (model_pick order 1): yellow, with the fix to copy."""
        row = self.scan({"SAROPA_QWEN_MODEL": "qwen3:4b"})["SAROPA_QWEN_MODEL"]
        self.assertEqual(row["settings"], ["B3", "B4"])
        self.assertTrue(row["beats"])
        self.assertEqual(row["level"], catalog.LEVEL_ATTENTION)
        self.assertEqual(row["value"], "qwen3:4b")
        self.assertIn("SAROPA_QWEN_MODEL", row["fix"])

    def test_plan_yellow_list(self):
        """Plan 4.2 group 10: G6, G18, G19 and G21 are yellow; the rest are plain facts without a fix."""
        yellow = {v.id for v in catalog.ENVIRONMENT if v.level == catalog.LEVEL_ATTENTION}
        self.assertEqual(yellow, {"G6", "G18", "G19", "G21"})
        row = self.scan({"OLLAMA_KEEP_ALIVE": "5m"})["OLLAMA_KEEP_ALIVE"]
        self.assertEqual((row["level"], row["fix"], row["beats"]), (catalog.LEVEL_OK, None, False))

    def test_key_values_never_leave_the_scan(self):
        """Per-service key variables are listed by name only, whatever the service is called."""
        env = {keystore.ENV_PREFIX + "DEEP_L_V2": SECRET, keystore.ENV_PREFIX.lower() + "other": SECRET}
        found = overrides.scan(env, _text)
        self.assertEqual(len(found), 2)
        self.assertTrue(all(o["hidden"] and o["value"] is None and o["id"] == "G5" for o in found))
        self.assertNotIn(SECRET, json.dumps(found))

    def test_secret_names_and_addresses_with_passwords_are_hidden(self):
        """A password in an address hides the value; KEEP is not mistaken for KEY."""
        found = self.scan({"OLLAMA_HOST": f"http://user:{SECRET}@127.0.0.1:11434", "OLLAMA_KEEP_ALIVE": "5m"})
        self.assertTrue(found["OLLAMA_HOST"]["hidden"])
        self.assertIsNone(found["OLLAMA_HOST"]["value"])
        self.assertFalse(found["OLLAMA_KEEP_ALIVE"]["hidden"])
        self.assertNotIn(SECRET, json.dumps(list(found.values())))

    def test_owner_go_ahead_is_never_listed(self):
        """The go-ahead is not a setting (plan 2.9): not listed, not printed, in any case spelling."""
        go = "SAROPA_TRANSLATE_OWNER_GO"
        found = overrides.scan({go: "run-it", go.lower(): "run-it", "SAROPA_QWEN_MODEL": "x"}, _text)
        self.assertEqual([o["id"] for o in found], ["G6"])
        self.assertNotIn("run-it", json.dumps(found))

    def test_prefix_matches_the_key_store(self):
        """The catalog's per-service name is the key store's own prefix (one spelling in two places)."""
        g5 = next(v for v in catalog.ENVIRONMENT if v.id == "G5")
        self.assertEqual(g5.prefix, keystore.ENV_PREFIX)

    def test_every_environment_row_is_scanned(self):
        """Each G row of the catalog has an EnvVar with the same name (the table is the catalog's)."""
        rows = {r.id: r.path for r in catalog.rows() if r.store == catalog.STORE_ENVIRONMENT}
        self.assertEqual(rows, {v.id: v.name for v in catalog.ENVIRONMENT})
        ids = {r.id for r in catalog.rows()}
        for var in catalog.ENVIRONMENT:
            with self.subTest(var=var.id):
                self.assertTrue(set(var.settings) <= ids, var.settings)
                # Only a variable that concerns a setting can be said to beat one.
                self.assertTrue(var.settings or not var.beats)


class ViewTests(unittest.TestCase):
    """``settings show`` carries the scan and marks replaced values."""

    def setUp(self):
        """A temp tool data folder with an empty project list."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_overrides_test_")
        self.root = Path(self._tmp.name)
        (self.root / "registry.json").write_text(json.dumps({"schema": "registry.v1", "projects": {}}),
                                                 encoding="utf-8")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_pin_replaces_the_value_in_use(self):
        """B3 and B4 report the pinned model from the environment, with the screen's choice kept beside it."""
        data = settings.view(self.root, environ={"SAROPA_QWEN_MODEL": "qwen3:4b"})
        self.assertEqual([o["name"] for o in data["overrides"]], ["SAROPA_QWEN_MODEL"])
        b3 = data["effective"]["B3"]
        self.assertEqual((b3["value"], b3["source"], b3["variable"]),
                         ("qwen3:4b", catalog.SOURCE_ENVIRONMENT, "SAROPA_QWEN_MODEL"))
        self.assertEqual(b3["screen"], {"value": None, "source": catalog.SOURCE_DEFAULT})
        self.assertEqual(data["effective"]["B4"]["source"], catalog.SOURCE_ENVIRONMENT)

    def test_nothing_set_changes_nothing(self):
        """An empty environment gives no overrides and the step 1 values."""
        data = settings.view(self.root, environ={})
        self.assertEqual(data["overrides"], [])
        self.assertEqual(data["effective"]["B3"], {"value": None, "source": catalog.SOURCE_DEFAULT})

    def test_view_never_holds_a_key_value(self):
        """A key variable shows in overrides by name; its value is nowhere in the printed view."""
        data = settings.view(self.root, environ={keystore.ENV_PREFIX + "DEEPL": SECRET})
        self.assertEqual([o["id"] for o in data["overrides"]], ["G5"])
        self.assertNotIn(SECRET, json.dumps(data))


if __name__ == "__main__":
    unittest.main()
