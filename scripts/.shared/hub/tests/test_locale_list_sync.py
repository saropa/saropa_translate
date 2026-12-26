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
# Rows of the flag table that are not target locales: the source language and its regional variants,
# which have flags of their own.
_FLAG_EXTRA = {"en", "en-GB", "en-AU", "en-IE", "en-NZ"}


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
            name = languages.name(tag)
            # Review fix: "not the tag" alone passed an empty or unrelated name; a real word is required.
            self.assertTrue(name.strip(), tag)
            self.assertNotEqual(name.lower(), tag.lower(), tag)

    # Plain tags whose prompt name is another common English name of the same language, not a
    # longer form of the schema's name. Kept short on purpose: a new row here must be a true synonym.
    _NAME_SYNONYMS = {"bn": ("Bengali", "Bangla")}

    def test_prompt_names_agree_with_the_schema_names(self):
        """Review: the prompt table and schema.LANGUAGE_NAMES are hand-kept apart, so a plain tag
        could name a different language in each. For a plain tag (no region) the prompt name must be
        the schema's name, or contain it with the script or variety words the prompt adds
        ("Serbian (Cyrillic)", "Persian (Farsi)", "Simplified Chinese")."""
        from hub.prompts import languages  # noqa: PLC0415 - after isolation
        for tag in TARGET_LOCALES:
            # Region tags (pt-BR, es-419) are named differently on purpose: the prompt says
            # "Brazilian Portuguese", the schema "Portuguese (Brazil)"; only plain tags are compared.
            if "-" in tag or tag not in LANGUAGE_NAMES:
                continue
            prompt, schema = languages.name(tag), LANGUAGE_NAMES[tag]
            # A listed synonym pair is the one allowed difference in the base word.
            if self._NAME_SYNONYMS.get(tag) == (prompt, schema):
                continue
            # The schema's name must appear as whole words in the prompt's name.
            self.assertRegex(prompt, r"(^|\W)" + re.escape(schema) + r"($|\W)", tag)

    def test_serbian_names_the_script_the_validator_checks(self):
        """Review: a bare "Serbian" left the model free to write Latin, while hub.validate.script
        checks sr as Cyrillic; both prompt tables name the script."""
        from hub.prompts import languages  # noqa: PLC0415 - after isolation
        from hub.validate import script  # noqa: PLC0415 - after isolation
        self.assertEqual(languages.name("sr"), "Serbian (Cyrillic)")
        self.assertEqual(languages.name("sr", languages.CHINESE_NAMES), "塞尔维亚语（西里尔字母）")
        # A private helper on purpose: it is the one table the script checks read.
        self.assertEqual(script._allowed_scripts("sr"), ("CYRILLIC",))

    def test_every_target_language_has_a_chinese_name(self):
        """Owner report: translating to Finnish stopped with UnknownLanguage 'fi' because the
        Index-Translate prompt reads CHINESE_NAMES, which the English-name fix did not extend.
        Every offered tag must resolve in that table too, with no override to lean on."""
        from hub.prompts import languages  # noqa: PLC0415 - after isolation
        for tag in TARGET_LOCALES:
            # name() raises UnknownLanguage for a missing row, which fails the test with the tag.
            got = languages.name(tag, languages.CHINESE_NAMES)
            # Review fix: assertTrue passed any non-empty text, the bare tag or English included.
            # A Chinese name has CJK ideographs and is never the tag itself.
            self.assertRegex(got, r"[一-鿿]", tag)
            self.assertNotEqual(got.lower(), tag.lower(), tag)
        # Spot checks of the 19 new rows, sk and sl in particular (adjacent, easily swapped).
        for tag, expected in (("fi", "芬兰语"), ("sk", "斯洛伐克语"), ("sl", "斯洛文尼亚语"),
                              ("nb", "书面挪威语"), ("hu", "匈牙利语")):
            self.assertEqual(languages.name(tag, languages.CHINESE_NAMES), expected, tag)

    def test_english_overrides_reach_the_chinese_prompt_in_chinese(self):
        """Review: a project's language_name override was mapped to Chinese only when it matched an
        ENGLISH_NAMES value, so the picker's spelling ("Persian", "Filipino") or an accented one
        ("Norwegian Bokmål") put English into the Chinese prompt. Every English name either table
        gives a target tag must come back as that tag's Chinese name."""
        from hub.prompts import languages  # noqa: PLC0415 - after isolation
        chinese = languages.CHINESE_NAMES
        for tag in TARGET_LOCALES:
            # Region tags with no Chinese row of their own would resolve through _candidates, not
            # the override; only tags the Chinese table holds can be compared exactly.
            if tag not in chinese:
                continue
            for english in (LANGUAGE_NAMES.get(tag), languages.ENGLISH_NAMES.get(tag)):
                # A tag one English table lacks has nothing to test from that table.
                if not english:
                    continue
                with self.subTest(tag=tag, override=english):
                    self.assertEqual(languages.name(tag, chinese, override=english), chinese[tag])
        # Accents, case and a non-script qualifier no table spells are ignored.
        self.assertEqual(languages.name("nb", chinese, override="Norwegian Bokmål"), chinese["nb"])
        self.assertEqual(languages.name("fa", chinese, override="PERSIAN"), chinese["fa"])
        self.assertEqual(languages.name("fi", chinese, override="Finnish (Suomi)"), chinese["fi"])
        # A script qualifier is kept: "Serbian (Latin)" must not become the Cyrillic row.
        self.assertEqual(languages.name("sr", chinese, override="Serbian (Latin)"), "Serbian (Latin)")
        # A region name stays on its region row rather than falling to the plain language.
        self.assertEqual(languages.name("es-419", chinese, override="Spanish (Latin America)"),
                         chinese["es-419"])
        # The English table keeps the project's wording as written.
        self.assertEqual(languages.name("fa", override="Persian"), "Persian")

    def test_per_locale_validator_tables_never_raise(self):
        """Every lookup the validator, prompts and Flutter checks make answers for every offered tag,
        in any spelling, without raising, so no run is stopped by a table. Unknown tags still answer
        None (the check is skipped), never a guess. The script check is called too, so a later
        partial row there is held to the same rule."""
        from hub.validate import cldr_plurals, ordinal_forms, script  # noqa: PLC0415 - after isolation
        for tag in (*TARGET_LOCALES, *(t.replace("-", "_").upper() for t in TARGET_LOCALES)):
            with self.subTest(tag=tag):
                for ordinal in (False, True):
                    cldr_plurals.categories(tag, ordinal)
                    cldr_plurals.required(tag, frozenset({1}), ordinal, flutter=True)
                    cldr_plurals.listed_forms(tag, ["=1", "other"], ordinal)
                    cldr_plurals.examples(tag, "one", ordinal)
                cldr_plurals.flutter_shown(tag, ("=1", "one", "other"), 21)
                cldr_plurals.flutter_twin_is_exact(tag, "one", frozenset({1}))
                ordinal_forms.written(tag, "other")
                cldr_plurals.locale_checks(tag)
                # A private helper on purpose: it is the one table the script checks read.
                script._allowed_scripts(tag)
        # A tag outside the tables gets no check at all rather than another language's rules.
        self.assertIsNone(cldr_plurals.categories("xx"))
        self.assertIsNone(cldr_plurals.flutter_category("xx", 1))
        self.assertEqual(cldr_plurals.locale_checks("xx"), cldr_plurals.LocaleChecks(False, False, False, False))

    def test_every_offered_locale_has_plural_rows(self):
        """A language cannot be offered without plural data: before 2026-12-10, 19 targets (fi, cs,
        sl ...) had no rows and their plural and ordinal checks were silently skipped. Each offered
        tag needs a cardinal row, an ordinal row and a Flutter rule (cldr_plurals.locale_checks)."""
        from hub.validate import cldr_plurals  # noqa: PLC0415 - after isolation
        missing = {tag: checks for tag in TARGET_LOCALES
                   if not ((checks := cldr_plurals.locale_checks(tag)).plural and checks.ordinal and checks.flutter)}
        self.assertEqual(missing, {}, "add the language to cldr_plurals CARDINAL, ORDINAL and FLUTTER_RULE")

    def test_later_targets_get_their_own_rules(self):
        """Rows the 2026-12-10 data adds, pinned where a wrong row would pass a broken plural: Czech
        "few" is required and its fraction-only "many" is not; Latvian 10 and Croatian 25 use their
        own categories in Flutter; Slovenian 102 is "two"; Romanian 0 is "few"."""
        from hub.validate import cldr_plurals  # noqa: PLC0415 - after isolation
        self.assertEqual(cldr_plurals.required("cs", frozenset()), frozenset({"one", "few", "other"}))
        self.assertEqual(cldr_plurals.required("lt", frozenset()), frozenset({"one", "few", "other"}))
        self.assertEqual(cldr_plurals.flutter_category("lv", 10), "zero")
        self.assertEqual(cldr_plurals.flutter_category("hr", 25), "other")
        self.assertEqual(cldr_plurals.flutter_category("sl", 102), "two")
        self.assertEqual(cldr_plurals.flutter_category("ro", 0), "few")
        self.assertEqual(cldr_plurals.categories("sv", ordinal=True), frozenset({"one", "other"}))
        self.assertEqual(cldr_plurals.locale_checks("fi"), cldr_plurals.LocaleChecks(True, True, True, False))
        self.assertEqual(cldr_plurals.locale_checks("ca"), cldr_plurals.LocaleChecks(True, True, True, True))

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
