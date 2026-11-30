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


if __name__ == "__main__":
    unittest.main()
