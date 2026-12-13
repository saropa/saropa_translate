"""Locale-list rules (WS06 task 2): lists from disk, lists that disagree, bare pt, zh-tw to Simplified.

Why these tests: the audit found locale gates that list files on disk with
no expected list (a deleted locale passes), hand-copied lists, "pt" labeled
"Portuguese" while runtimes treat it as pt-BR, and Traditional Chinese
mapped to Simplified in three projects.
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

from hub.configcheck import rules_locales, run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("configcheck") / "locales"


def evidence(rule, case):
    """Evidence strings of *rule* on fixture *case* ("fail" or "pass")."""
    return [f.evidence for f in run(FIXTURES / case, "fixture", rules=[rule])]


class LocaleRuleTests(unittest.TestCase):
    """One triggering and one passing fixture per locale rule."""

    def test_discovered_from_disk(self):
        """A glob of bundle files with no expected list is reported; one with EXPECTED_LOCALES is not."""
        self.assertEqual(evidence(rules_locales.FROM_DISK, "fail"), ["scripts/verify_locales.py:8"])
        self.assertEqual(evidence(rules_locales.FROM_DISK, "pass"), [])

    def test_lists_disagree(self):
        """The TS list differs from the two lists that agree (Python and JSON, zh-TW normalized)."""
        findings = run(FIXTURES / "fail", "fixture", rules=[rules_locales.LISTS_DISAGREE])
        self.assertEqual([f.evidence for f in findings], ["src/runtime.ts:1"])
        self.assertIn("missing pt; extra ja, pt-br", findings[0].detail)
        # pt-BR vs pt_br, zh_TW vs zh-tw, and "auto"/"en" entries are not disagreements.
        self.assertEqual(evidence(rules_locales.LISTS_DISAGREE, "pass"), [])

    def test_locale_lists_normalized(self):
        """Tags are lowercased with '-' and English is dropped before comparing."""
        lists = {path: tags for path, _line, _name, tags in rules_locales.locale_lists(FIXTURES / "pass")}
        self.assertEqual(lists["src/runtime.ts"], frozenset({"de", "fr", "pt-br", "zh-tw"}))
        self.assertEqual(lists["scripts/config.py"], lists["src/runtime.ts"])

    def test_pt_without_variant(self):
        """"pt": "Portuguese" is reported; "pt-br": "Portuguese (Brazil)" is not."""
        self.assertEqual(evidence(rules_locales.PT_NO_VARIANT, "fail"), ["scripts/config.py:3"])
        self.assertEqual(evidence(rules_locales.PT_NO_VARIANT, "pass"), [])

    def test_traditional_to_simplified(self):
        """zh-tw mapped to "zh" and labeled Simplified are both reported; zh-hk to zh-tw is not."""
        self.assertEqual(evidence(rules_locales.ZH_TO_SIMPLIFIED, "fail"),
                         ["scripts/config.py:3", "scripts/config.py:4"])
        self.assertEqual(evidence(rules_locales.ZH_TO_SIMPLIFIED, "pass"), [])


def project(test, tree):
    """Temporary project holding *tree* ({relative path: text}); removed after the test."""
    tmp = tempfile.TemporaryDirectory(prefix="ws06_locales_")
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    for rel_path, text in tree.items():
        (root / rel_path).parent.mkdir(parents=True, exist_ok=True)
        (root / rel_path).write_text(text, encoding="utf-8")
    return root


def rule_evidence(rule, root):
    """Evidence strings of *rule* on the temporary project *root*."""
    return [f.evidence for f in run(root, "fixture", rules=[rule])]


# Two agreeing target lists, so any third list is compared with them.
_TARGETS = {"scripts/config.py": 'LOCALES = ["de", "fr", "ja"]\n',
            "src/runtime.ts": 'export const SUPPORTED_LANGUAGES = ["de", "fr", "ja"];\n'}

# A country data file: "languages" per record, as shares (contacts, saropa.com).
_COUNTRY_DATA = json.dumps({
    "AE": {"country": "AE", "languages": {"ara": 42, "eng": 40, "hin": 12}},
    "DE": {"country": "DE", "languages": ["de", "tr", "ku"]},
    "FR": {"country": "FR", "languages": ["fr", "br", "oc"]},
    "ES": {"country": "ES", "languages": ["es", "ca", "gl"]},
}, indent=2)


class ListsDisagreeMatcherTests(unittest.TestCase):
    """Matcher defects of locales.lists_disagree seen on real projects."""

    def test_country_data_not_reported(self):
        """Per-country "languages" records and share maps are data, not target lists."""
        root = project(self, {**_TARGETS, "assets/data/country_culture.json": _COUNTRY_DATA})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), [])

    def test_count_map_not_reported(self):
        """A report's per-locale counts (saropa-log-capture by_locale) are not a list."""
        root = project(self, {**_TARGETS, "reports/errors.json": '{"by_locale": {"de": 3, "ko": 1, "ru": 2}}\n'})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), [])

    def test_disagreeing_list_still_reported(self):
        """A single hand-copied list that drops a target still fires."""
        root = project(self, {**_TARGETS, "scripts/other.py": 'TARGET_LOCALES = ["de", "fr", "ko"]\n'})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), ["scripts/other.py:1"])

    def test_map_literal_read(self):
        """Dart `<String, Locale>{...}` and a dict of names contribute their keys (were missed)."""
        root = project(self, {**_TARGETS, "lib/locale_settings.dart":
                              "final languages = <String, Locale>{\n  'de': Locale('de'),\n"
                              "  'fr': Locale('fr'),\n  'ko': Locale('ko'),\n};\n"})
        found = run(root, "fixture", rules=[rules_locales.LISTS_DISAGREE])
        self.assertEqual([f.evidence for f in found], ["lib/locale_settings.dart:1"])
        self.assertIn("missing ja; extra ko", found[0].detail)

    def test_commented_list_not_read(self):
        """A list in a trailing comment or a docstring is not configuration."""
        root = project(self, {**_TARGETS, "scripts/doc.py": '"""Example:\nLOCALES = ["de", "ko", "ru"]\n"""\n'
                              'x = 1  # LOCALES = ["de", "ko", "ru"]\n'})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), [])


# Flutter catalogs for the targets of _TARGETS (de, fr, ja), so the project's shipped locales are known.
_CATALOGS = {f"lib/l10n/app_{tag}.arb": "{}\n" for tag in ("en", "de", "fr", "ja")}


class ListsDisagreeNoiseTests(unittest.TestCase):
    """Fixture files and data lists are not target lists (saropa_lints, contacts, jupiter, saropa.com)."""

    def test_fixture_file_not_read(self):
        """saropa_lints: a lint fixture under example/ is a test file, not a locale list."""
        root = project(self, {**_TARGETS, "example/lib/i18n/avoid_hardcoded_locale_fixture.dart":
                              "const _supportedLocales = ['de', 'fr', 'es'];\n"})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), [])

    def test_example_app_list_still_read(self):
        """A list in an ordinary example file (not a fixture) is still compared."""
        root = project(self, {**_TARGETS, "example/lib/main.dart": "const supportedLocales = ['de', 'fr', 'ko'];\n"})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), ["example/lib/main.dart:1"])

    def test_service_language_list_not_reported(self):
        """contacts: the languages a third-party service accepts, and a script group, are data, not targets."""
        root = project(self, {**_TARGETS, **_CATALOGS,
                              "lib/web/search.dart": "const _yandexLanguages = <String>{'ru', 'uk', 'be', 'de'};\n",
                              "scripts/gate.py": 'V12_EXEMPT_LANGS = {"ja", "zh", "th", "ko"}\n'})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), [])

    def test_group_list_without_catalogs_not_reported(self):
        """saropa.com (no detected catalogs): a 2-of-5 linguistic group is compared with the common list and dropped."""
        common = 'LOCALES = ["de", "es", "fr", "it", "pt"]\n'
        root = project(self, {"a.py": common, "b.py": common, "c.py": 'ROMANCE_LOCALES = ["es", "it", "ro"]\n'})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), [])

    def test_real_disagreement_with_catalogs_still_reported(self):
        """contacts _resolveLanguages: a copied list that drops a shipped locale still fires, against the catalogs."""
        catalogs = {f"lib/l10n/app_{tag}.arb": "{}\n" for tag in ("en", "de", "fr", "ja", "ko")}
        root = project(self, {**catalogs,
                              "lib/settings.dart": "const _languageNames = {'de': 'G', 'fr': 'F', 'ja': 'J', 'ko': 'K'};\n",
                              "lib/locale.dart": "const resolveLanguages = ['de', 'fr', 'ja'];\n",
                              "scripts/pack.py": 'LANGS = {"de": "German", "fr": "French", "ja": "Japanese", '
                                                 '"ko": "Korean", "nl": "Dutch"}\n'})
        found = run(root, "fixture", rules=[rules_locales.LISTS_DISAGREE])
        # The catalog-equal list is the reference; the short and the long copy are reported.
        self.assertEqual(sorted(f.evidence for f in found), ["lib/locale.dart:1", "scripts/pack.py:1"])
        self.assertIn("missing ko; extra none", [f.detail for f in found if f.evidence == "lib/locale.dart:1"][0])

    def test_bare_ts_keys_read(self):
        """drift LANGUAGE_NAMES: unquoted TS keys count, so a full map with some quoted keys agrees."""
        targets = '["de", "fr", "ja", "ko", "pt-br"]'
        root = project(self, {"scripts/config.py": f"LOCALES = {targets}\n",
                              "src/runtime.ts": f"export const SUPPORTED_LANGUAGES = {targets};\n",
                              "src/names.ts": "export const LANGUAGE_NAMES: Record<string, string> = {\n"
                                              "  'pt-br': 'Brazilian Portuguese',\n  'ja': 'Japanese',\n"
                                              "  'ko': 'Korean',\n  de: 'German',\n  fr: 'French',\n};\n"})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), [])
        # A bare-keyed map that drops a target still fires.
        (root / "src" / "names.ts").write_text("export const LANGUAGE_NAMES = {\n  'pt-br': 'B',\n  ja: 'J',\n"
                                               "  ko: 'K',\n  de: 'G',\n};\n", encoding="utf-8")
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), ["src/names.ts:1"])


class DeliberateSubsetTests(unittest.TestCase):
    """A list declared a deliberate subset stays silent; a list that lost a language still fires."""

    _CATALOGS5 = {f"lib/l10n/app_{tag}.arb": "{}\n" for tag in ("en", "de", "fr", "ja", "ko")}
    _TARGETS4 = {"a.py": 'LOCALES = ["de", "fr", "ja", "ko"]\n'}

    def test_marked_subset_silent(self):
        """The marker on the line above, or trailing, silences a subset of the targets."""
        for text in ('# l10n: subset\nREVIEWED_LOCALES = ["de", "fr", "ja"]\n',
                     'REVIEWED_LOCALES = ["de", "fr", "ja"]  # l10n: subset\n'):
            root = project(self, {**self._CATALOGS5, **self._TARGETS4, "b.py": text})
            self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), [], text)

    def test_unmarked_list_that_lost_a_language_fires(self):
        """The same list without the marker is a mistake and is reported."""
        root = project(self, {**self._CATALOGS5, **self._TARGETS4,
                              "b.py": 'REVIEWED_LOCALES = ["de", "fr", "ja"]\n'})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), ["b.py:1"])

    def test_marked_list_with_extra_tag_fires(self):
        """A marked list holding a tag the targets lack is not a subset, so it still fires."""
        root = project(self, {**self._CATALOGS5, **self._TARGETS4,
                              "b.py": '# l10n: subset\nREVIEWED_LOCALES = ["de", "fr", "ja", "nl"]\n'})
        self.assertEqual(rule_evidence(rules_locales.LISTS_DISAGREE, root), ["b.py:2"])


class FromDiskMatcherTests(unittest.TestCase):
    """Matcher defects of locales.discovered_from_disk seen on real projects."""

    def test_glob_prefix_words_not_reported(self):
        """saropa_workspace and web.app.dotnet: globPinned, globalState and global:: are not a listing."""
        root = project(self, {"src/board.ts": 'show(l10n("board.globPinned"), globalState.get("lang"));\n',
                              "Models/Db.cs": '[global::System.Data.Linq.Mapping.Function(Name="spLanguage_List")]\n'})
        self.assertEqual(rule_evidence(rules_locales.FROM_DISK, root), [])

    def test_generated_and_minified_not_reported(self):
        """A designer file and a minified library are tool output, even when they list locale files."""
        listing = 'var x = Directory.GetFiles("lang"); glob("l10n/*.json");\n'
        root = project(self, {"Res/Language.designer.cs": listing,
                              "Scripts/jquery-1.9.1.min.js": listing + "a" * 2000 + "\n"})
        self.assertEqual(rule_evidence(rules_locales.FROM_DISK, root), [])

    def test_real_listing_still_reported(self):
        """A hand-written glob of locale bundles with no expected list still fires."""
        root = project(self, {"scripts/sync.js": "const files = glob.sync('l10n/bundle.*.json');\n"})
        self.assertEqual(rule_evidence(rules_locales.FROM_DISK, root), ["scripts/sync.js:1"])


class ProbeAndVariantTests(unittest.TestCase):
    """Findings of the hub audited on itself: probes are not discovery, a variant table is not ambiguous."""

    def test_existence_and_count_probes_pass(self):
        """any(...glob) and len(list(...glob)) yield no locale names."""
        root = project(self, {"scripts/rules.py": 'def f(d):\n    if not any(d.glob("package.nls.*.json")):\n'
                              '        return len(list(d.glob("*.arb")))\n'})
        self.assertEqual(rule_evidence(rules_locales.FROM_DISK, root), [])

    def test_listing_after_a_probe_still_reported(self):
        """A probe on an earlier line does not excuse a later listing of locale names."""
        root = project(self, {"scripts/sync.py": 'ok = any(d.glob("l10n/*.arb"))\n'
                              'names = sorted(p.stem for p in d.glob("l10n/*.arb"))\n'})
        self.assertEqual(rule_evidence(rules_locales.FROM_DISK, root), ["scripts/sync.py:2"])

    def test_pt_beside_a_named_variant_passes(self):
        """A table naming pt-BR tells the variants apart; bare pt alone is still reported."""
        root = project(self, {"scripts/names.py": 'N = {"pt": "Portuguese", "pt-BR": "Portuguese (Brazil)"}\n',
                              "scripts/only.py": 'N = {"pt": "Portuguese", "de": "German"}\n'})
        self.assertEqual(rule_evidence(rules_locales.PT_NO_VARIANT, root), ["scripts/only.py:1"])


class BareZhMatcherTests(unittest.TestCase):
    """Bare zh mapped to Simplified with no Traditional mapping (contacts; missed before)."""

    def test_bare_zh_to_simplified_reported(self):
        """'zh': Locale('zh', 'CN') in a file with no Traditional tag is reported."""
        root = project(self, {"lib/prefs.dart": "const map = {\n  'de': Locale('de'),\n"
                              "  'zh': Locale('zh', 'CN'),\n};\n"})
        self.assertEqual(rule_evidence(rules_locales.ZH_TO_SIMPLIFIED, root), ["lib/prefs.dart:3"])

    def test_bare_zh_with_traditional_passes(self):
        """The same map with a zh-TW entry resolves Traditional itself and passes."""
        root = project(self, {"lib/prefs.dart": "const map = {\n  'zh': Locale('zh', 'CN'),\n"
                              "  'zh_TW': Locale('zh', 'TW'),\n};\n",
                              # An engine code map (zh shipped as Simplified) is not runtime resolution.
                              "scripts/mt.py": 'LANG_MAP = {"fil": "tl", "zh": "zh-CN"}\n'})
        self.assertEqual(rule_evidence(rules_locales.ZH_TO_SIMPLIFIED, root), [])


def normalizer(condition: str) -> str:
    """A drift-style TS normalizer: Traditional when *condition* holds, Simplified otherwise."""
    return ("export function normalizeLocale(raw: string): string {\n"
            "  const lower = raw.toLowerCase().replace(/_/g, '-');\n"
            "  if (lower.indexOf('zh') === 0) {\n"
            f"    if ({condition}) {{\n"
            "      return 'zh-tw';\n"
            "    }\n"
            "    return 'zh-cn';\n"
            "  }\n"
            "  return 'en';\n"
            "}\n")


# A Flutter resolver that matches the device locale by language code only (jupiter-tablet).
_LANGUAGE_ONLY = ("Locale? supportedFor(String code, List<Locale> supported) {\n"
                  "  for (final s in supported) {\n"
                  "    if (s.languageCode == code) return s;\n"
                  "  }\n"
                  "  return null;\n"
                  "}\n")


class ZhFunctionLogicTests(unittest.TestCase):
    """Chinese fallback decided by function logic (drift advisor #24, jupiter-tablet J12; missed before)."""

    def test_incomplete_detector_reported(self):
        """hant, -tw and -hk tested, else zh-cn: zh-MO falls back to Simplified."""
        root = project(self, {"assets/web/l10n.ts": normalizer(
            "lower.indexOf('hant') !== -1 || lower.indexOf('-tw') !== -1 ||\n"
            "        lower.indexOf('-hk') !== -1")})
        found = run(root, "fixture", rules=[rules_locales.ZH_TO_SIMPLIFIED])
        self.assertEqual([f.evidence for f in found], ["assets/web/l10n.ts:4"])
        self.assertIn("zh-MO falls back", found[0].detail)

    def test_complete_detector_passes(self):
        """The same normalizer testing tw, hk and mo passes; so does an engine map sending zh-tw to "zh"."""
        root = project(self, {"assets/web/l10n.ts": normalizer(
            "lower.indexOf('hant') !== -1 || lower.indexOf('-tw') !== -1 ||\n"
            "        lower.indexOf('-hk') !== -1 || lower.indexOf('-mo') !== -1"),
                              "scripts/libre.py": 'def code(tl):\n    if tl in {"zh-tw", "zh-hant"}:\n'
                                                  '        return "zh"\n    return tl\n'})
        self.assertEqual(rule_evidence(rules_locales.ZH_TO_SIMPLIFIED, root), [])

    def test_language_only_match_reported(self):
        """Matching by language code with only a Simplified Chinese catalog fires."""
        catalogs = {f"lib/l10n/app_{tag}.arb": "{}\n" for tag in ("en", "de", "zh")}
        root = project(self, {**catalogs, "lib/logic/app_language.dart": _LANGUAGE_ONLY})
        self.assertEqual(rule_evidence(rules_locales.ZH_TO_SIMPLIFIED, root), ["lib/logic/app_language.dart:3"])

    def test_language_only_match_with_traditional_catalog_passes(self):
        """With a zh_TW catalog (or no Chinese at all) the same resolver passes."""
        catalogs = {f"lib/l10n/app_{tag}.arb": "{}\n" for tag in ("en", "de", "zh", "zh_TW")}
        root = project(self, {**catalogs, "lib/logic/app_language.dart": _LANGUAGE_ONLY})
        self.assertEqual(rule_evidence(rules_locales.ZH_TO_SIMPLIFIED, root), [])
        no_chinese = {f"lib/l10n/app_{tag}.arb": "{}\n" for tag in ("en", "de", "fr")}
        root = project(self, {**no_chinese, "lib/logic/app_language.dart": _LANGUAGE_ONLY})
        self.assertEqual(rule_evidence(rules_locales.ZH_TO_SIMPLIFIED, root), [])


if __name__ == "__main__":
    unittest.main()
