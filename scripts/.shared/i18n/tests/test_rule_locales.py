"""Translation runs skip rule-made English locales (WS24): a model never translates en-GB and the rest."""
from __future__ import annotations

import inspect
import os
import sys
import unittest

# Process-wide cache isolation; must precede every pipeline import (see _isolation.py).
import _isolation  # noqa: E402,F401
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import generate_locales as g  # noqa: E402
import rule_locales  # noqa: E402


class DropRuleLocalesTests(unittest.TestCase):
    """drop_rule_locales splits a locale list."""

    def test_split_keeps_order(self) -> None:
        """Rule-made tags in any casing are skipped; the rest keep their order."""
        keep, skipped = rule_locales.drop_rule_locales(["de", "en-GB", "fr", "en_au", "EN-NZ", "en-ie", "en-CA"])
        self.assertEqual(keep, ["de", "fr"])
        self.assertEqual(skipped, ["en-GB", "en_au", "EN-NZ", "en-ie", "en-CA"])

    def test_us_english_and_others_kept(self) -> None:
        """US English and non-English tags are not rule-made, so they are left in the list."""
        keep, skipped = rule_locales.drop_rule_locales(["en", "en-US", "pt-BR"])
        self.assertEqual((keep, skipped), (["en", "en-US", "pt-BR"], []))

    def test_generate_locales_uses_it(self) -> None:
        """The translation entry point filters its locale list before any engine runs."""
        # Fix: main() became a thin wrapper that releases the project brand layers; the locale filter lives in
        # _main(), so the check reads that body.
        self.assertIn("drop_rule_locales(split_locales(", inspect.getsource(g._main))


if __name__ == "__main__":
    unittest.main()
