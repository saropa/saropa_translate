"""Tests for hub/l10n/resolve.py: which UI locale the hub uses (WS21 task 1).

Why: the language is a user choice (R29, C15), never fixed in code. These
tests pin the source order (explicit, setting, ``SAROPA_TRANSLATE_LOCALE``,
OS), the tag normalization, and catalog matching with English as the last
resort. No test reads the real environment or OS locale: both are injected.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402
from hub.l10n import resolve  # noqa: E402
from hub.l10n.resolve import ENV_VAR, match_catalog, normalize, requested_locale  # noqa: E402


class NormalizeTests(unittest.TestCase):
    """OS and user values to hub tags."""

    def test_posix_forms(self):
        """Codeset and modifier dropped, underscore to hyphen, region uppercase."""
        self.assertEqual(normalize("fr_FR.UTF-8"), "fr-FR")
        self.assertEqual(normalize("de_DE@euro"), "de-DE")
        self.assertEqual(normalize("PT-br"), "pt-BR")

    def test_script_title_case(self):
        """A 4-letter script subtag is title case, as in the catalog folder names."""
        self.assertEqual(normalize("zh_hant_tw"), "zh-Hant-TW")

    def test_no_language_values(self):
        """Empty, C and POSIX mean "not set"; Windows names are not tags."""
        for value in (None, "", "  ", "C", "POSIX", "C.UTF-8", "French_France"):
            self.assertIsNone(normalize(value), value)


class OrderTests(unittest.TestCase):
    """First non-empty source wins."""

    def test_explicit_beats_everything(self):
        """A flag or test argument overrides the setting, the variable and the OS."""
        self.assertEqual(requested_locale("de", "fr", {ENV_VAR: "es"}, "it"), "de")

    def test_setting_beats_env_and_os(self):
        """The user setting comes before the environment variable."""
        self.assertEqual(requested_locale(None, "fr", {ENV_VAR: "es"}, "it"), "fr")

    def test_env_beats_os(self):
        """The variable comes before the OS locale."""
        self.assertEqual(requested_locale(None, None, {ENV_VAR: "es_ES"}, "it"), "es-ES")

    def test_os_last(self):
        """With nothing else set, the OS locale is used."""
        self.assertEqual(requested_locale(None, None, {}, "it_IT.UTF-8"), "it-IT")

    def test_nothing_set(self):
        """No source and the OS not consulted: no request (English later)."""
        self.assertIsNone(requested_locale(None, None, {}, read_os=False))

    def test_os_lookup_posix_variables(self):
        """Off Windows, LC_ALL beats LC_MESSAGES beats LANG."""
        env = {"LC_ALL": "", "LC_MESSAGES": "fr_FR.UTF-8", "LANG": "en_US.UTF-8"}
        with mock.patch.object(resolve.sys, "platform", "linux"), mock.patch.dict(resolve.os.environ, env, clear=True):
            self.assertEqual(resolve.os_locale(), "fr-FR")

    def test_os_lookup_windows_ui_language(self):
        """On Windows the UI language id maps through locale.windows_locale (call mocked; LOCAL-VERIFY)."""
        with mock.patch.object(resolve.sys, "platform", "win32"), \
                mock.patch.object(resolve, "_windows_ui_locale", return_value="fr-FR"):
            self.assertEqual(resolve.os_locale(), "fr-FR")


class MatchTests(unittest.TestCase):
    """Matching a requested tag to the catalogs that exist."""

    def test_exact_then_base_then_english(self):
        """pt-BR exact, fr-CA to fr, de to English."""
        available = ["en", "fr", "pt-BR"]
        self.assertEqual(match_catalog("pt-br", available), "pt-BR")
        self.assertEqual(match_catalog("fr-CA", available), "fr")
        self.assertEqual(match_catalog("de", available), "en")
        self.assertEqual(match_catalog(None, available), "en")

    def test_no_simplified_for_traditional(self):
        """zh-TW never falls back to a bare zh (Simplified) catalog."""
        self.assertEqual(match_catalog("zh-TW", ["en", "zh"]), "en")
        self.assertEqual(match_catalog("zh-Hant", ["en", "zh", "zh-Hant"]), "zh-Hant")


if __name__ == "__main__":
    unittest.main()
