"""Native language names in the cross-script checks (changelog_missed_duties A26, C11).

Why: a language list inside a translated string shows each language in its own script
(Hindi in Devanagari inside a Hebrew value). ``script.foreign_letters`` and ``script.wrong``
flagged those letters as a mixed-in script, a false hard failure on every such list
(saropa.com ``strip_endonyms``). ``saropa_*`` package names and ``#saropaapp`` are ASCII
and must stay clean in any language.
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

from hub.validate import ValidateContext, validate  # noqa: E402
from hub.validate import endonyms  # noqa: E402

HINDI = "हिन्दी"  # the Hindi endonym in Devanagari
HEBREW = "עברית"  # the Hebrew endonym in Hebrew letters


def ids(english: str, value: str, locale: str) -> list[str]:
    """Check ids of every finding for one value."""
    return [f.check_id for f in validate(english, value, ValidateContext(locale, "generic"))]


class StripEndonymTests(unittest.TestCase):
    """strip_endonyms removes whole names only."""

    def test_whole_name_becomes_a_space(self):
        """A standalone name is replaced by one space so neighbors do not fuse."""
        self.assertEqual(endonyms.strip_endonyms(f"a, {HINDI}, b"), "a,  , b")

    def test_glued_name_is_kept(self):
        """A name touching a word character is not a standalone name."""
        glued = f"{HINDI}भाषा"
        self.assertEqual(endonyms.strip_endonyms(glued), glued)

    def test_longest_name_first(self):
        """"English (UK)" and "Portugues (Brasil)" are matched whole, not as their short head."""
        self.assertEqual(endonyms.strip_endonyms("ไท English (UK) ไท").count("("), 0)

    def test_every_target_language_has_a_name(self):
        """The table covers the hub's target languages by base tag."""
        from hub.locale_tags import TARGET_LOCALES, language_of
        missing = sorted({language_of(t) for t in TARGET_LOCALES} - {language_of(k) for k in endonyms.ENDONYMS})
        self.assertEqual(missing, [])


class CrossScriptCheckTests(unittest.TestCase):
    """The script checks leave language lists and saropa names alone."""

    ENGLISH = "Languages: Hindi, Hebrew"

    def test_hebrew_string_with_hindi_endonym_is_clean(self):
        """C11: a Hebrew value holding the Devanagari name for Hindi raises no script finding."""
        value = f"שפות: {HINDI}, {HEBREW}"
        found = ids(self.ENGLISH, value, "he")
        self.assertNotIn("script.foreign_letters", found)
        self.assertNotIn("script.wrong", found)

    def test_devanagari_word_in_hebrew_is_still_flagged(self):
        """A Devanagari word that is not a language name stays a hard failure."""
        value = "שפות: नमस्ते"
        self.assertIn("script.foreign_letters", ids(self.ENGLISH, value, "he"))

    def test_glued_endonym_is_still_flagged(self):
        """The name inside a longer Devanagari word is not a standalone name."""
        value = f"שפות: {HINDI}भाषा"
        self.assertIn("script.foreign_letters", ids(self.ENGLISH, value, "he"))

    def test_endonym_does_not_hide_a_wrong_script_value(self):
        """script.wrong judges what is left once names are removed: a value of names only has no letters to judge."""
        self.assertNotIn("script.wrong", ids("Hindi", HINDI, "he"))

    def test_traditional_chinese_picker_lists_both_writings(self):
        """The Simplified Chinese name in a Traditional Chinese language list is not script.variant."""
        value = "語言: 简体中文, 繁體中文"
        self.assertNotIn("script.variant", ids("Languages: Simplified Chinese, Traditional Chinese", value, "zh-TW"))

    def test_saropa_names_and_hashtag_are_clean(self):
        """saropa_lints and #saropaapp in a Hebrew value are ASCII brand text: no finding at all from the script checks."""
        english = "Try saropa_lints and share #saropaapp"
        value = "נסו saropa_lints ושתפו #saropaapp"
        found = ids(english, value, "he")
        self.assertNotIn("script.foreign_letters", found)
        self.assertNotIn("script.wrong", found)
        self.assertNotIn("english.leftover", found)

    def test_is_saropa_name(self):
        """The two shapes named in the survey."""
        for token in ("saropa_lints", "saropa_drift_advisor", "#saropaapp"):
            self.assertTrue(endonyms.is_saropa_name(token), token)
        for token in ("saropa", "lints", "#other"):
            self.assertFalse(endonyms.is_saropa_name(token), token)


if __name__ == "__main__":
    unittest.main()
