"""Residue tests for hub/validate/residue.py (WS03 task 3, plan 3.2 and 3.10).

Why: 1,247 committed values carry mask residue or `⁇` (plan 3.1). Every
internal mask form of plan 3.2, fragments included, must be caught, and a
form English itself contains must not be.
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
from hub.validate import ValidateContext, validate  # noqa: E402


def ids(english, value, locale="de", profile="generic", **ctx):
    """Check ids of every finding for one value (helper shared by the tests below)."""
    return [f.check_id for f in validate(english, value, ValidateContext(locale, profile, **ctx))]

# One leaked example per plan 3.2 form (and the hub's own tag stand-ins).
LEAKS = (
    "ZZ0ZZ", "ZZ", "q0q", "﷐", "﷑", "XBQAAVKZ", "XBQ", "VKZ", "Bqavkz", "__PH0__", "_PH1_",
    "PH0__", "__ PH1__", "__ph 0__", "ПХ0", "ПХО", "⟦PH0⟧", "__SRPH0__", "__SROPH1__", "<B0>",
    "<x1/>", "<g2>",
)


# Forms matched only as separate words: glued to letters they are too
# often parts of real words or names ("Pizza" has no ZZ match, "PH0__w"
# after a space does).
WORD_BOUND = {"ZZ", "q0q", "PH0__"}


class MaskTests(unittest.TestCase):
    """residue.mask for every form."""

    def test_every_form_rejects(self):
        """Each form after a space is residue; distinctive forms also when glued to text."""
        for form in LEAKS:
            with self.subTest(form=form):
                self.assertIn("residue.mask", ids("Saved", f"Gespeichert {form}"))
                # Word-bound forms are only residue as separate words.
                if form not in WORD_BOUND:
                    self.assertIn("residue.mask", ids("Saved", f"Gespeichert{form}s"))

    def test_form_in_english_passes(self):
        """A form English contains as often is not residue."""
        self.assertNotIn("residue.mask", ids("Sentinel ZZ0ZZ marks a token", "Sentinel ZZ0ZZ markiert ein Token"))

    def test_extra_copy_rejects(self):
        """One more copy than English is residue."""
        self.assertIn("residue.mask", ids("Code __PH0__", "Code __PH0__ __PH0__"))

    def test_words_are_not_residue(self):
        """Ordinary words with the same letters are not flagged."""
        for text in ("Graphen", "PHP 8", "Puzzle", "ZZZ", "Philosophie", "пхнуть"):
            with self.subTest(text=text):
                self.assertNotIn("residue.mask", ids("Text", text))

    def test_detail_names_family(self):
        """The finding names the mask family and the leaked text."""
        found = validate("Saved {0} items", "{0} gespeichert __PH1__", ValidateContext("de", "vscode_l10n"))
        self.assertIn("__PH<n>__", next(f.detail for f in found if f.check_id == "residue.mask"))


class QmarkTests(unittest.TestCase):
    """residue.qmark: '⁇' only where English lacks it."""

    def test_added(self):
        """A '⁇' English lacks."""
        self.assertEqual(ids("A — B", "A ⁇ B"), ["residue.qmark"])

    def test_in_english(self):
        """English with '⁇' allows the same count, not more."""
        self.assertEqual(ids("Glyph ⁇", "Zeichen ⁇"), [])
        self.assertEqual(ids("Glyph ⁇", "Zeichen ⁇ ⁇"), ["residue.qmark"])


if __name__ == "__main__":
    unittest.main()
