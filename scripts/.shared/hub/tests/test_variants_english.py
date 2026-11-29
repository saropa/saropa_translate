"""Rule-made English respelling (WS24 task 1): parity with the contacts rules and kept placeholders.

Expected regional spellings live in ``fixtures/variants/cases.json``, not
in this file, because the repository's US spelling gate scans ``.py``
files. The plain cases were produced by the contacts project's own rules,
so passing them means the port gives the same output.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.variants import english  # noqa: E402

CASES = json.loads((_hub_env.fixture_dir("variants") / "cases.json").read_text(encoding="utf-8"))


class ParityTests(unittest.TestCase):
    """Same output as the contacts rules on every plain case and locale."""

    def test_plain_cases_match_contacts(self):
        """Each US sentence respells to the contacts output in all five locales."""
        for case in CASES["plain"]:
            for locale, want in case["expected"].items():
                with self.subTest(locale=locale, us=case["us"]):
                    self.assertEqual(english.respell(case["us"], locale), want)

    def test_message_cases(self):
        """Placeholders, ICU frames, URLs, e-mails, markup and protected phrases are kept."""
        for case in CASES["messages"]:
            with self.subTest(locale=case["locale"], us=case["us"]):
                got = english.respell(case["us"], case["locale"], profile=case["profile"])
                self.assertEqual(got, case["expected"])


class LocaleTests(unittest.TestCase):
    """Which tags are rule-made, in any casing."""

    def test_five_locales(self):
        """The rule file makes exactly en-GB, en-AU, en-NZ, en-IE and en-CA."""
        self.assertEqual(set(english.load_rules().locales), {"en-GB", "en-AU", "en-NZ", "en-IE", "en-CA"})

    def test_casing_and_underscore(self):
        """en_gb, EN-GB and en-GB are one locale; US English and other languages are not rule-made."""
        self.assertEqual(english.rule_locale("en_gb"), "en-GB")
        self.assertTrue(english.is_rule_locale("EN-NZ"))
        for tag in ("en", "en-US", "fr", "de-AT"):
            self.assertFalse(english.is_rule_locale(tag), tag)

    def test_unknown_locale_raises(self):
        """Asking for a locale the rules do not make is a programming error, not a silent copy."""
        with self.assertRaises(ValueError):
            english.respell_text("color", "en-US")


class ProtectionTests(unittest.TestCase):
    """Text that must keep US spelling."""

    def test_dnt_and_config_phrases(self):
        """dnt_terms and config protected phrases become spans, so their words stay."""
        text = "Color Lab and Harbor Freight sell color"
        got = english.respell(text, "en-GB", dnt_terms=["Color Lab"], protected_phrases=["Harbor Freight"])
        self.assertTrue(got.startswith("Color Lab and Harbor Freight sell "))
        self.assertNotEqual(got, text)

    def test_unparsable_icu_raises(self):
        """An ICU message with an unbalanced brace is never guessed at."""
        with self.assertRaises(english.VariantError):
            english.respell("Open {0", "en-GB", profile="arb")

    def test_identity_for_plain_us_words(self):
        """Ambiguous words (program, check, license, meter, tire) are left alone."""
        text = "Check the program license, meter and tire"
        for locale in english.load_rules().locales:
            self.assertEqual(english.respell(text, locale), text)


class RuleFileTests(unittest.TestCase):
    """The rule file fails loudly when malformed."""

    def test_bad_schema_and_missing_field(self):
        """A wrong schema or a missing table raises RulesError, never an empty rule set."""
        with self.assertRaises(english.RulesError):
            english.parse_rules({"schema": "other"})
        with self.assertRaises(english.RulesError):
            english.parse_rules({"schema": english.SCHEMA, "locales": {"en-GB": "uk"}})

    def test_unreadable_file(self):
        """A file that is not JSON raises RulesError."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(english.RulesError):
                english.load_rules(path)


if __name__ == "__main__":
    unittest.main()
