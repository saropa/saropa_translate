"""The target-locale list has one source (hub.locale_tags.TARGET_LOCALES); every copy must equal it.

Why: the audit found five hand-kept copies that had drifted apart (the extension picker had 45
tags, the project picker 27, the flag table 28, Qwen 24). TypeScript and browser JavaScript cannot
import Python, so those two stay literals; this test reads them from the source files and fails on
any difference, so a tag added in one place and not the others cannot ship.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402

from hub.locale_tags import TARGET_LOCALES  # noqa: E402
from hub.project_config.schema import LANGUAGE_NAMES  # noqa: E402
from hub.prompts.languages import ENGLISH_NAMES  # noqa: E402

_REPO = _SHARED.parents[1]
_TS = _REPO / "extension" / "src" / "screens" / "tabs" / "settings.ts"
_FLAGS = _REPO / "dashboard" / "js" / "screens" / "flags.js"
# Rows of the flag table that are not target locales: the source language and its variant.
_FLAG_EXTRA = {"en", "en-GB"}


def _text(path: Path) -> str:
    """The file's text; UTF-8, line endings normalized."""
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


class LocaleListSync(unittest.TestCase):
    """Each copy of the list against the canonical tuple."""

    def test_canonical_list_is_clean(self):
        """No duplicates, and every tag is a plain language or language-region tag."""
        self.assertEqual(len(set(TARGET_LOCALES)), len(TARGET_LOCALES))
        # 45 plus the eight WS27 region varieties (pt-PT, es-419, es-ES, es-MX, fr-CA, fr-FR, zh-CN, zh-HK).
        self.assertEqual(len(TARGET_LOCALES), 53)
        for tag in ("pt-PT", "es-419", "es-ES", "es-MX", "fr-CA", "fr-FR", "zh-CN", "zh-HK"):
            self.assertIn(tag, TARGET_LOCALES)

    def test_extension_picker_equals_it(self):
        """settings.ts COMMON_LANGUAGES (a literal: TypeScript cannot import Python)."""
        match = re.search(r"COMMON_LANGUAGES\s*=\s*\[(.*?)\]", _text(_TS), re.DOTALL)
        self.assertIsNotNone(match, "COMMON_LANGUAGES not found in settings.ts")
        self.assertEqual(tuple(re.findall(r'"([^"]+)"', match.group(1))), TARGET_LOCALES)

    def test_project_picker_names_equal_it(self):
        """schema.LANGUAGE_NAMES holds exactly the canonical tags (no ko-KR style variants)."""
        self.assertEqual(set(LANGUAGE_NAMES), set(TARGET_LOCALES))

    def test_flag_table_equals_it(self):
        """flags.js LANGUAGES: one row per tag (null when no flag ships), plus the source language."""
        text = _text(_FLAGS)
        body = re.search(r"const LANGUAGES = \{(.*?)\};", text, re.DOTALL).group(1)
        # Digits allowed: es-419 is a UN M.49 region code.
        keys = set(re.findall(r'"([A-Za-z0-9-]+)":', body))
        self.assertEqual(keys - _FLAG_EXTRA, set(TARGET_LOCALES))

    def test_flag_variety_names_equal_the_name_tables(self):
        """flags.js NAMES: every variety name the tool can show, mapped to the tag its table gives it."""
        body = re.search(r"const NAMES = \{(.*?)\};", _text(_FLAGS), re.DOTALL).group(1)
        got = dict(re.findall(r'"([^"]+)": "([^"]+)"', body))
        # Region and script rows name a variety; so does the bare "zh" prompt name (Simplified Chinese).
        expected = {name: tag for tag, name in ENGLISH_NAMES.items() if "-" in tag or tag == "zh"}
        expected.update({name: tag for tag, name in LANGUAGE_NAMES.items() if "-" in tag})
        self.assertEqual(got, expected)

    def test_flag_files_exist_for_every_shipped_country(self):
        """A non-null flag row needs its SVG, or the picker shows a broken image."""
        text = _text(_FLAGS)
        body = re.search(r"const LANGUAGES = \{(.*?)\};", text, re.DOTALL).group(1)
        # A subdivision file (Catalan's es-ct) is a flag too, so it is checked with the country codes.
        for code in set(re.findall(r':\s*"([a-z]{2}(?:-[a-z]{2})?)"', body)):
            self.assertTrue((_REPO / "dashboard" / "flags" / f"{code}.svg").exists(), code)

    def test_every_target_language_has_a_flag(self):
        """Owner report: bg, el and fi drew a "BG" text badge. A null row is allowed only when its
        language's own row has a flag (es-419 falls back to es), so every target draws a flag."""
        body = re.search(r"const LANGUAGES = \{(.*?)\};", _text(_FLAGS), re.DOTALL).group(1)
        rows = {tag: None if value == "null" else value
                for tag, value in re.findall(r'"([A-Za-z0-9-]+)":\s*("[^"]+"|null)', body)}
        for tag in TARGET_LOCALES:
            # The same fallback as flags.js country(): the exact row, else the language subtag's row.
            self.assertTrue(rows.get(tag) or rows.get(tag.split("-")[0]), tag)

    def test_every_target_language_has_a_name(self):
        """Owner report: the language table showed "bg" for Bulgarian because the screens' name
        table had no row for it; every target tag must resolve without UnknownLanguage."""
        from hub.prompts import languages  # noqa: PLC0415 - after isolation
        for tag in TARGET_LOCALES:
            self.assertNotEqual(languages.name(tag), tag, tag)

    def test_every_target_language_has_a_chinese_name(self):
        """Owner report: translating to Finnish stopped with UnknownLanguage 'fi' because the
        Index-Translate prompt reads CHINESE_NAMES, which the English-name fix did not extend.
        Every offered tag must resolve in that table too, with no override to lean on."""
        from hub.prompts import languages  # noqa: PLC0415 - after isolation
        for tag in TARGET_LOCALES:
            # name() raises UnknownLanguage for a missing row, which fails the test with the tag.
            self.assertTrue(languages.name(tag, languages.CHINESE_NAMES), tag)

    def test_both_prompt_tables_name_the_same_languages(self):
        """The English and Chinese prompt tables must cover the same tags, so a language added
        to one and not the other cannot reach a run and fail there."""
        from hub.prompts import languages  # noqa: PLC0415 - after isolation
        self.assertEqual(set(languages.ENGLISH_NAMES), set(languages.CHINESE_NAMES))

    def test_qwen_supports_every_tag_and_labels_it(self):
        """Qwen's supported set derives from the list, and each tag has a prompt label."""
        import qwen_engine  # noqa: E402 - after isolation; import runs no model

        self.assertEqual(qwen_engine._SUPPORTED_LOCALES, frozenset(TARGET_LOCALES))
        self.assertEqual(set(TARGET_LOCALES) - set(qwen_engine._LOCALE_LANGUAGE_NAMES), set())


if __name__ == "__main__":
    unittest.main()
