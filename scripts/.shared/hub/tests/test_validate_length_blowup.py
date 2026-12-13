"""``length.blowup`` (hard, validator version 15) and the html_tm stray-token parity case.

Reproducers come from the saropa.com TM report (an echoed rule list, a loop) and
from the coverage triage item 34 (a stray ``[[ b ]]`` after valid tokens).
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

from hub.health import kinds  # noqa: E402
from hub.validate import CHECKS, HARD_CHECK_VERSIONS, HARD_IDS, SOFT_IDS, ValidateContext, validate  # noqa: E402


def found(english, value, locale="de", profile="generic"):
    """(check id, severity) pairs of one value."""
    return [(f.check_id, f.severity) for f in validate(english, value, ValidateContext(locale, profile))]


class BlowupTests(unittest.TestCase):
    """An echo or loop far longer than the source is refused; ordinary growth is not."""

    def test_registered_hard_and_ratio_stays_soft(self):
        """The new id is hard, versioned, grouped; length.ratio keeps its severity."""
        self.assertIn("length.blowup", HARD_IDS)
        self.assertEqual(CHECKS["length.blowup"], "hard")
        self.assertIn("length.ratio", SOFT_IDS)
        self.assertEqual(HARD_CHECK_VERSIONS["length.blowup"], "15")
        self.assertEqual(kinds.kind_of("length.blowup", None), kinds.GARBAGE)

    def test_repeated_text_is_hard(self):
        """5936 characters for a 58-character source (the report's shape) is refused."""
        english = "x" * 58
        value = "Das ist ein Satz. " * 330
        self.assertIn(("length.blowup", "hard"), found(english, value))

    def test_limit_is_four_times_plus_ten(self):
        """Exactly 4 x English + 10 passes; one more character is refused."""
        english = "abcdefghij"
        limit = 4 * len(english) + 10
        self.assertNotIn(("length.blowup", "hard"), found(english, "x" * limit))
        self.assertIn(("length.blowup", "hard"), found(english, "x" * (limit + 1)))

    def test_modest_growth_stays_soft_only(self):
        """A value 3.5 times English trips no hard blowup (soft ratio may speak)."""
        english = "Save the file now"
        self.assertNotIn(("length.blowup", "hard"), found(english, "Speichern Sie die Datei jetzt sofort ab!"))


class HtmlTmStrayTokenTests(unittest.TestCase):
    """Triage item 34: a stray ``[[ b ]]`` left after valid tokens is flagged."""

    def test_stray_token_after_valid_pair_is_flagged(self):
        """The pair is intact, a lone spaced ``[[ b ]]`` follows: a parity check must fire."""
        english = "Click [[b]]here[[/b]] now"
        value = "Klicken Sie [[b]]hier[[/b]] jetzt [[ b ]]"
        got = found(english, value, profile="html_tm")
        self.assertTrue([c for c, sev in got if sev == "hard" and c.startswith("parity.")], got)

    def test_clean_value_is_not_flagged(self):
        """The same value without the stray token passes the parity checks."""
        got = found("Click [[b]]here[[/b]] now", "Klicken Sie [[b]]hier[[/b]] jetzt", profile="html_tm")
        self.assertEqual([c for c, _ in got if c.startswith("parity.")], [])


if __name__ == "__main__":
    unittest.main()
