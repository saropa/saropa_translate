"""Spaces beside ``[[x]]`` tokens (check ``markup.spacing`` and ``markup_fix``).

Why: machine translation keeps the tokens but drops the space the English had beside them, gluing the words
either side of an inline element together (saropa.com ``_restore_ph_spacing``). The hub must detect it, repair
it with only the spaces the English had (never doubled, never invented), and judge right-to-left text by the
same string order. Fakes only; no model runs.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.repair import fixes  # noqa: E402
from hub.validate import HARD, ValidateContext, validate  # noqa: E402
from hub.validate import findings, parity  # noqa: E402

ENGLISH = "See the guide [[a]](linked below)[[/a]] for details"


def ctx(locale: str = "de") -> ValidateContext:
    """An html_tm context for *locale*."""
    return ValidateContext(locale=locale, profile="html_tm")


def checks(english: str, value: str, locale: str = "de") -> set[str]:
    """Hard check ids found for one value."""
    return {f.check_id for f in validate(english, value, ctx(locale)) if f.severity == HARD}


class DetectionTests(unittest.TestCase):
    """markup.spacing: only a dropped English space is flagged."""

    def test_id_is_hard_and_versioned(self):
        """The new id is hard, in HARD_IDS and listed with a validator version."""
        self.assertEqual(findings.CHECKS["markup.spacing"], findings.HARD)
        self.assertIn("markup.spacing", findings.HARD_CHECK_VERSIONS)

    def test_dropped_spaces_flagged(self):
        """The old MT output (spaces dropped both sides) is flagged."""
        self.assertIn("markup.spacing", checks(ENGLISH, "Siehe den Leitfaden[[a]](unten verlinkt)[[/a]]für Details"))

    def test_clean_value_passes(self):
        """Spacing kept as in the English: nothing found."""
        self.assertEqual(checks(ENGLISH, "Siehe den Leitfaden [[a]](unten verlinkt)[[/a]] für Details"), set())

    def test_space_the_english_lacked_is_not_owed(self):
        """English with no space beside the token never asks for one."""
        self.assertEqual(checks("Hit[[b]]me[[/b]]now", "Schlag[[b]]mich[[/b]]jetzt"), set())

    def test_added_space_is_not_flagged(self):
        """An extra space (word order, grammar) is not damage; only a dropped one is."""
        self.assertEqual(checks("Hit[[b]]me[[/b]]now", "Schlag [[b]]mich[[/b]] jetzt"), set())

    def test_unspaced_language_exempt(self):
        """Chinese and Japanese write no spaces between words, so none is owed."""
        self.assertEqual(checks(ENGLISH, "请参阅[[a]](下方链接)[[/a]]了解详情", "zh-Hans"), set())
        self.assertEqual(checks(ENGLISH, "詳細は[[a]](下記)[[/a]]を参照", "ja"), set())

    def test_exception_lifts_it(self):
        """A config parity exception allows it for the key."""
        self.assertEqual(parity.markup_spacing(ENGLISH, "a[[a]]b[[/a]]c", ValidateContext("de", "html_tm", parity_exception=True)), [])

    def test_other_profiles_untouched(self):
        """The check runs for html_tm only: no [[x]] tokens exist elsewhere."""
        ids = {f.check_id for f in validate("a [[b]] c", "a[[b]]c", ValidateContext("de", "generic"))}
        self.assertNotIn("markup.spacing", ids)

    def test_per_use_judging(self):
        """One token used twice with different English spacing is judged per use."""
        english = "A [[b]]x[[/b]] and[[b]]y[[/b]]"
        self.assertEqual(parity.dropped_flank_spaces(english, "A[[b]]x[[/b]]und[[b]]y[[/b]]", "de"), [1, 13])


class RtlTests(unittest.TestCase):
    """Right-to-left text is compared in string order, exactly like left-to-right."""

    def test_arabic_dropped_space_flagged_and_repaired(self):
        """Arabic with the spaces dropped is flagged; the repair adds them in string order."""
        value = "انظر الدليل[[a]](أدناه)[[/a]]للتفاصيل"
        self.assertIn("markup.spacing", checks(ENGLISH, value, "ar"))
        fix = fixes.markup_fix(ENGLISH, value, ctx("ar"))
        self.assertEqual(fix.after, "انظر الدليل [[a]](أدناه)[[/a]] للتفاصيل")
        self.assertEqual(checks(ENGLISH, fix.after, "ar"), set())

    def test_hebrew_clean_value_passes(self):
        """Hebrew that kept its spaces passes."""
        self.assertEqual(checks(ENGLISH, "ראה את המדריך [[a]](למטה)[[/a]] לפרטים", "he"), set())


class RepairTests(unittest.TestCase):
    """markup_fix restores only the English's spaces, once each."""

    def test_restores_both_sides(self):
        """The MT output of the old changelog entry is put back with single spaces."""
        fix = fixes.markup_fix(ENGLISH, "Siehe den Leitfaden[[a]](unten)[[/a]]für Details", ctx())
        self.assertEqual(fix.after, "Siehe den Leitfaden [[a]](unten)[[/a]] für Details")
        self.assertEqual(fix.kind, fixes.MARKUP_SPACING)
        self.assertFalse(fix.needs_review)

    def test_existing_space_never_doubled(self):
        """A side that kept its space gets no second one."""
        fix = fixes.markup_fix(ENGLISH, "Siehe den Leitfaden [[a]](unten)[[/a]]für Details", ctx())
        self.assertEqual(fix.after, "Siehe den Leitfaden [[a]](unten)[[/a]] für Details")

    def test_touching_tokens_get_one_space(self):
        """Two tokens that touch, with one English space between them, get one space, not two."""
        english = "[[/a]] [[b]]x[[/b]]"
        fix = fixes.markup_fix("go [[a]]x[[/a]] [[b]]y[[/b]]", "geh [[a]]x[[/a]][[b]]y[[/b]]", ctx())
        self.assertEqual(fix.after, "geh [[a]]x[[/a]] [[b]]y[[/b]]")
        self.assertTrue(english)  # keeps the documented shape of the case in view

    def test_no_space_invented(self):
        """A token the English glued to a word stays glued: nothing to repair."""
        with self.assertRaises(fixes.NoFix):
            fixes.markup_fix("Hit[[b]]me[[/b]]now", "Schlag[[b]]mich[[/b]]jetzt", ctx())

    def test_spaced_token_and_spacing_in_one_fix(self):
        """A spaced token form and a dropped space are both put right in one candidate."""
        fix = fixes.markup_fix("Click [[a]]here[[/a]] now", "Klick[[ a ]]hier[[/a]]jetzt", ctx())
        self.assertEqual(fix.after, "Klick [[a]]hier[[/a]] jetzt")


if __name__ == "__main__":
    unittest.main()
