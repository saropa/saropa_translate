"""The fullwidth-punctuation rule repair (``normalize_fullwidth_punct``) and its ``script.fullwidth_punct`` check.

Why: the hub's own Hindi, Bengali, Bulgarian and Greek catalogs held CJK-width commas and brackets that the
garbage gate of the pre-commit hook refused. The values below are the real shapes of those findings. Every result
goes through ``engine.candidate``, so the re-validation and the span guard are exercised too. No file of a real
project is read or written and no model runs.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.repair import engine, fixes, fullwidth_fix, kinds  # noqa: E402
from hub.validate import ValidateContext, validate  # noqa: E402


def rows_for(english: str, value: str, locale: str) -> list[engine.Row]:
    """The rows the scan would build for one value: the findings grouped by kind, rule soft checks kept."""
    ctx = ValidateContext(locale=locale, profile="generic")
    grouped: dict[str, list] = {}
    for item in validate(english, value, ctx):
        grouped.setdefault(kinds.kind_of(item), []).append(item)
    entry = SimpleNamespace(english=english, value=value, key="k")
    return [engine.Row("p-0000000000000000", kind, frozenset(f.check_id for f in found), None, entry, None, ctx)
            for kind, found in grouped.items() if any(f.check_id in engine.RULE_SOFT_CHECKS for f in found)]


def repaired(english: str, value: str, locale: str) -> str:
    """The value after the repair of its fullwidth row (fails when no row or no repair)."""
    rows = [r for r in rows_for(english, value, locale) if "script.fullwidth_punct" in r.checks]
    assert len(rows) == 1, rows
    return engine.candidate(rows[0]).after


class CheckTests(unittest.TestCase):
    """The soft check names the mark and spares ja/zh and marks English holds."""

    def ids(self, english, value, locale):
        """The check ids reported for one value."""
        return [f.check_id for f in validate(english, value, ValidateContext(locale=locale, profile="generic"))]

    def test_flagged_outside_cjk(self):
        """A fullwidth comma in Bengali is reported."""
        self.assertIn("script.fullwidth_punct", self.ids("{total} GB, {free} GB free", "{total} GB，{free} GB বিনামূল্যে", "bn"))

    def test_japanese_and_chinese_exempt(self):
        """The fullwidth marks are ordinary punctuation in ja and zh."""
        self.assertNotIn("script.fullwidth_punct", self.ids("Total, free", "合計，空き", "ja"))
        self.assertNotIn("script.fullwidth_punct", self.ids("Total, free", "合计，空闲", "zh-CN"))

    def test_mark_in_english_is_not_flagged(self):
        """A mark the English carries is not the model's habit."""
        self.assertNotIn("script.fullwidth_punct", self.ids("Total，free", "Общо，свободно", "bg"))


class RepairTests(unittest.TestCase):
    """The repair writes the ordinary mark and the spacing, and nothing else."""

    def test_comma_between_words(self):
        """Hindi: the comma gets its space after, the words stay."""
        got = repaired("Settings root (default: SAROPA_TRANSLATE_SETTINGS_DIR, otherwise {fallback})",
                       "सेटिंग्स रूट (डिफ़ॉल्ट: SAROPA_TRANSLATE_SETTINGS_DIR，अन्यथा {fallback})", "hi")
        self.assertEqual(got, "सेटिंग्स रूट (डिफ़ॉल्ट: SAROPA_TRANSLATE_SETTINGS_DIR, अन्यथा {fallback})")

    def test_comma_before_space_gets_no_second_space(self):
        """Bengali: a comma already followed by a space stays single-spaced."""
        self.assertEqual(repaired("{total} GB, {free} GB free", "{total} GB，{free} GB বিনামূল্যে", "bn"),
                         "{total} GB, {free} GB বিনামূল্যে")
        self.assertEqual(repaired("Total, free", "মোট， বিনামূল্যে", "bn"), "মোট, বিনামূল্যে")

    def test_brackets_get_their_spaces(self):
        """Bengali: glued fullwidth brackets become ASCII with a space before the opener and between pairs."""
        got = repaired("Already registered as {name} (1 time) ({path}).", "ইতিমধ্যেই {name}（1বার）（{path}） হিসেবে নিবন্ধিত।", "bn")
        self.assertEqual(got, "ইতিমধ্যেই {name} (1বার) ({path}) হিসেবে নিবন্ধিত।")

    def test_closing_bracket_before_punctuation(self):
        """No space is added between a closing bracket and a following full stop or comma."""
        self.assertEqual(fullwidth_fix._normalize("Ναι（ok）. Όχι（no）, ναι"), "Ναι (ok). Όχι (no), ναι")

    def test_lopsided_bracket_and_ideographic_full_stop(self):
        """Bengali: a lone fullwidth closing bracket and the ideographic full stop become ``).`` (balance repaired)."""
        got = repaired("Choose a language file named like the translation files (app_de.arb).",
                       "ভাষা ফাইল বেছে নিন (app_de.arb）。", "bn")
        self.assertEqual(got, "ভাষা ফাইল বেছে নিন (app_de.arb).")

    def test_decimal_point_keeps_no_space(self):
        """A fullwidth full stop between digits is a decimal point and gets no space."""
        self.assertEqual(fullwidth_fix._normalize("v3．5 ও পরে．নতুন"), "v3.5 ও পরে. নতুন")

    def test_colon_between_digits_keeps_no_space(self):
        """A fullwidth colon between digits is a time and maps to ':' with no space; between words it still gets one."""
        self.assertEqual(fullwidth_fix._normalize("সময় 10：30 এ"), "সময় 10:30 এ")
        self.assertEqual(fullwidth_fix._normalize("নাম：মান"), "নাম: মান")
        self.assertEqual(repaired("Starts at 10:30", "শুরু 10：30 এ", "bn"), "শুরু 10:30 এ")

    def test_fullwidth_digits_and_letters_repaired(self):
        """The check flags fullwidth digits and letters, so the repair (and its span guard) must fix them."""
        got = repaired("Version 12 of ABC", "সংস্করণ １２ এর ＡＢＣ", "bn")
        self.assertEqual(got, "সংস্করণ 12 এর ABC")

    def test_fullwidth_digits_keep_placeholders(self):
        """A placeholder is never rewritten; the fullwidth digit outside it is repaired."""
        self.assertEqual(fullwidth_fix._normalize("{n1} এর ５ ফাইল"), "{n1} এর 5 ফাইল")
        self.assertEqual(fullwidth_fix._normalize("{n１}"), "{n１}")
        self.assertEqual(repaired("{n1} of 5 files", "{n1} এর ５ ফাইল", "bn"), "{n1} এর 5 ফাইল")

    def test_every_flagged_value_has_a_repair(self):
        """No finding without its fix: each flagged fullwidth class (punctuation, digit, letter) yields a repair."""
        for value in ("মোট，বাকি", "মোট ３ বাকি", "মোট Ｇ বাকি"):
            self.assertNotEqual(repaired("Total x free", value, "bn"), value)

    def test_placeholder_untouched(self):
        """A mark inside a brace placeholder is part of the token and is left alone."""
        self.assertEqual(fullwidth_fix._normalize("{a，b}，x"), "{a，b}, x")

    def test_nothing_to_change_raises(self):
        """A value with no fullwidth mark has no repair."""
        with self.assertRaises(fixes.NoFix):
            fullwidth_fix.fullwidth_fix("Hello", "Здравей", ValidateContext(locale="bg", profile="generic"))


if __name__ == "__main__":
    unittest.main()
