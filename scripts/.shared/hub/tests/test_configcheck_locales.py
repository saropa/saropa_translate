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


if __name__ == "__main__":
    unittest.main()
