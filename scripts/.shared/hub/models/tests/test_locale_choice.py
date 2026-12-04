"""Tests for the per-language model choice (WS17 task 7) and the suite's isolation (task 8).

The settings folder is a temporary one per test; no real selection is read.
"""
import _isolation  # noqa: F401  (must be first: temp settings, no network, hub env)

import contextlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import model_settings
import models_cli


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in-process and capture stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = models_cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class LocaleSettingTests(unittest.TestCase):
    """selection_for_locale: an unset language uses the global model."""

    def setUp(self):
        """A fresh settings folder per test."""
        self._tmp = tempfile.TemporaryDirectory(prefix="models_locale_test_")
        self.folder = Path(self._tmp.name) / "models"

    def tearDown(self):
        """Remove the folder."""
        self._tmp.cleanup()

    def _global(self):
        """Store a global choice of qwen3.5:9b."""
        model_settings.save_selection(self.folder, "qwen3.5", "qwen3.5:9b", "Q4_K_M", "2026-11-29",
                                      "permitted-unverified")

    def test_unset_language_uses_global_model(self):
        """Task 7 acceptance: no per-language choice means the global model applies."""
        self._global()
        chosen = model_settings.selection_for_locale(self.folder, "de")
        self.assertEqual((chosen["model"], chosen["version"], chosen["applies"]), ("qwen3.5", "qwen3.5:9b", "global"))

    def test_nothing_chosen_is_none(self):
        """No global and no language choice: None, not a default model."""
        self.assertIsNone(model_settings.selection_for_locale(self.folder, "de"))

    def test_language_choice_wins_and_others_follow_global(self):
        """A language routed to another model uses it; every other language keeps the global one."""
        self._global()
        model_settings.save_locale_selection(self.folder, "zh-TW", "qwen3", "qwen3:8b", "Q4_K_M", "2026-11-29",
                                             "permitted-unverified")
        own = model_settings.selection_for_locale(self.folder, "zh-tw")
        self.assertEqual((own["model"], own["applies"]), ("qwen3", "locale"))
        self.assertEqual(model_settings.selection_for_locale(self.folder, "ar")["applies"], "global")

    def test_global_change_keeps_language_choices(self):
        """Saving a new global model does not drop per-language routing."""
        model_settings.save_locale_selection(self.folder, "de", "qwen3", "qwen3:8b", None, "2026-11-29", "x")
        self._global()
        self.assertEqual(set(model_settings.load_locale_selections(self.folder)), {"de"})
        self.assertEqual(model_settings.load_selection(self.folder)["model"], "qwen3.5")

    def test_clear_returns_to_global(self):
        """Clearing a language sends it back to the global model; clearing twice reports nothing removed."""
        self._global()
        model_settings.save_locale_selection(self.folder, "de", "qwen3", "qwen3:8b", None, "2026-11-29", "x")
        self.assertTrue(model_settings.clear_locale_selection(self.folder, "DE"))
        self.assertFalse(model_settings.clear_locale_selection(self.folder, "de"))
        self.assertEqual(model_settings.selection_for_locale(self.folder, "de")["applies"], "global")

    def test_bad_locale_refused(self):
        """Path-like or empty codes never reach the settings file."""
        for bad in ("", "../de", "de_DE", "d"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                model_settings.selection_for_locale(self.folder, bad)


class LocaleCliTests(unittest.TestCase):
    """choose --locale, selection --locale and clear-locale end to end."""

    def setUp(self):
        """A fresh settings root per test."""
        self._tmp = tempfile.TemporaryDirectory(prefix="models_locale_cli_")
        self.settings = self._tmp.name

    def tearDown(self):
        """Remove the folder."""
        self._tmp.cleanup()

    def test_route_one_language(self):
        """Choose a global model, route ja to another, then clear it."""
        code, _, err = run_cli("choose", "qwen3.5", "--version", "qwen3.5:9b", "--settings-dir", self.settings)
        self.assertEqual(code, 0, err)
        code, out, err = run_cli("choose", "qwen3", "--version", "qwen3:8b", "--locale", "ja",
                                 "--settings-dir", self.settings)
        self.assertEqual(code, 0, err)
        self.assertIn("Language ja now uses qwen3 qwen3:8b", out)
        code, out, _ = run_cli("selection", "--locale", "ja", "--settings-dir", self.settings)
        self.assertEqual(json.loads(out)["applies"], "locale")
        code, out, _ = run_cli("selection", "--locale", "de", "--settings-dir", self.settings)
        self.assertEqual(json.loads(out)["model"], "qwen3.5")
        code, out, _ = run_cli("clear-locale", "ja", "--settings-dir", self.settings)
        self.assertIn("follows the global model", out)
        code, out, _ = run_cli("selection", "--locale", "ja", "--settings-dir", self.settings)
        self.assertEqual(json.loads(out)["applies"], "global")

    def test_locale_undo_puts_back_the_choice_it_replaced(self):
        """UI plan 9.8: choose --locale and clear-locale name an undo id; Undo restores the choice before them."""
        run_cli("choose", "qwen3.5", "--version", "qwen3.5:9b", "--settings-dir", self.settings)
        code, out, err = run_cli("choose", "qwen3", "--version", "qwen3:8b", "--locale", "ja", "--json",
                                 "--settings-dir", self.settings)
        self.assertEqual(code, 0, err)
        first = json.loads(out)
        self.assertEqual((first["ok"], first["locale"], first["model"]), (True, "ja", "qwen3"))
        code, out, _ = run_cli("clear-locale", "ja", "--json", "--settings-dir", self.settings)
        cleared = json.loads(out)
        self.assertTrue(cleared["removed"])
        # Undo of the clear: ja uses its own model again.
        code, out, _ = run_cli("locale-undo", cleared["undo_id"], "--json", "--settings-dir", self.settings)
        self.assertEqual((code, json.loads(out)["ok"]), (0, True))
        code, out, _ = run_cli("selection", "--locale", "ja", "--settings-dir", self.settings)
        self.assertEqual((json.loads(out)["applies"], json.loads(out)["model"]), ("locale", "qwen3"))
        # A second Undo of the same change refuses: it was done.
        code, out, _ = run_cli("locale-undo", cleared["undo_id"], "--json", "--settings-dir", self.settings)
        self.assertEqual((code, json.loads(out)["refused_reason"]), (1, "already"))
        # Undo of the first choice: ja had no model of its own before it, so it follows the global one again.
        code, out, _ = run_cli("locale-undo", first["undo_id"], "--json", "--settings-dir", self.settings)
        self.assertEqual(code, 0, out)
        code, out, _ = run_cli("selection", "--locale", "ja", "--settings-dir", self.settings)
        self.assertEqual(json.loads(out)["applies"], "global")

    def test_locale_undo_never_overwrites_a_newer_choice(self):
        """A change made after the one undone owns the language: Undo refuses and writes nothing."""
        code, out, _ = run_cli("choose", "qwen3", "--version", "qwen3:8b", "--locale", "ja", "--json",
                               "--settings-dir", self.settings)
        first = json.loads(out)
        run_cli("clear-locale", "ja", "--settings-dir", self.settings)
        code, out, _ = run_cli("locale-undo", first["undo_id"], "--json", "--settings-dir", self.settings)
        doc = json.loads(out)
        self.assertEqual((code, doc["ok"], doc["refused_reason"]), (1, False, "changed"))
        self.assertTrue(doc["reason"])
        code, out, _ = run_cli("locale-undo", "nope", "--json", "--settings-dir", self.settings)
        self.assertEqual(json.loads(out)["refused_reason"], "unknown")

    def test_damaged_journal_stops_the_change_and_the_undo(self):
        """A damaged undo journal: the change is not made (no change without its record), Undo says why.

        Why: the change used to be written first, then the journal failed; the screen read "invalid locale"
        although the language had changed, and Undo ended in a traceback.
        """
        folder = model_settings.settings_dir(self.settings)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / model_settings.UNDO_FILE).write_text('{"entries": "broken"}', encoding="utf-8")
        code, _, _ = run_cli("choose", "qwen3", "--version", "qwen3:8b", "--locale", "ja", "--json",
                             "--settings-dir", self.settings)
        self.assertEqual(code, 2)
        self.assertEqual(model_settings.load_locale_selections(folder), {})
        code, out, _ = run_cli("locale-undo", "abcdefabcdef", "--json", "--settings-dir", self.settings)
        doc = json.loads(out)
        self.assertEqual((code, doc["ok"], doc["refused_reason"]), (2, False, "damaged"))
        self.assertTrue(doc["reason"])

    def test_excluded_model_refused_per_language_too(self):
        """The license gate applies to a per-language choice as to the global one."""
        code, _, err = run_cli("choose", "nllb-200", "--locale", "de", "--settings-dir", self.settings)
        self.assertEqual(code, 2)
        self.assertIn("refused", err)

    def test_bad_locale_exit_code(self):
        """An invalid locale exits 2 with a message, writing nothing."""
        code, _, err = run_cli("choose", "qwen3", "--version", "qwen3:8b", "--locale", "../x",
                               "--settings-dir", self.settings)
        self.assertEqual(code, 2)
        self.assertIn("locale", err)


class IsolationTests(unittest.TestCase):
    """Task 8: the suite's _isolation runs the shared i18n helper and the hub env."""

    def test_shared_helper_and_hub_env_loaded(self):
        """Both helpers are loaded, so their guards are active for every model test."""
        self.assertIn("_hub_env", sys.modules)
        self.assertTrue(_isolation._I18N_ISOLATION.is_file())
        self.assertNotIn("SAROPA_TRANSLATE_OWNER_GO", os.environ)

    def test_sockets_and_processes_refused(self):
        """No socket and no subprocess can start from a model test."""
        with self.assertRaises(RuntimeError):
            socket.create_connection(("127.0.0.1", 11434))
        with self.assertRaises(RuntimeError):
            subprocess.run(["ollama", "list"], check=False)

    def test_settings_dir_is_temporary(self):
        """The settings variable points at the suite's temporary root."""
        self.assertTrue(os.environ["SAROPA_TRANSLATE_SETTINGS_DIR"].startswith(str(_isolation.TMP_ROOT)))


if __name__ == "__main__":
    unittest.main()
