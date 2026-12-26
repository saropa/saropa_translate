"""Parity tests for hub/validate/parity.py (WS03 task 2, plan 3.8).

Why: the multiset rule replaces the set comparisons that let duplicated and
dropped tokens through (plan 3.3 T4). These tests pin counts by kind and
exact bytes, paired-span order and nesting, edge whitespace, newline count,
the config exception, and that the same rules hold inside ICU branches.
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


class FalsePositiveTests(unittest.TestCase):
    """Two correct texts the commit check used to stop."""

    def test_scheme_joined_to_a_word_is_not_a_url(self):
        """German "https://-Link" is the bare scheme in a compound, like English "https:// link"."""
        self.assertNotIn("parity.count", ids("Use an https:// link", "Nutze einen https://-Link"))

    def test_unspaced_language_drops_the_joiner_space(self):
        """Japanese and Chinese write no space beside their own words and punctuation."""
        for english, value, locale in ((", ", "、", "ja"), (" and ", "和", "zh"), (" ", "", "ja")):
            with self.subTest(value=value, locale=locale):
                self.assertNotIn("parity.whitespace_edge", ids(english, value, locale))

    def test_space_is_still_owed_elsewhere(self):
        """A spaced language, or an ASCII mark in an unspaced one, still needs it."""
        self.assertIn("parity.whitespace_edge", ids(", ", ",", "pt"))
        self.assertIn("parity.whitespace_edge", ids(", ", ",", "ja"))


class CountTests(unittest.TestCase):
    """parity.count: kind and exact bytes, with counts."""

    def test_reordered_tokens_pass(self):
        """Order may change for grammar."""
        self.assertEqual(ids("{a} of {b}", "{b} von {a}"), [])

    def test_duplicate_and_drop(self):
        """A duplicated or dropped token is a count finding with the numbers."""
        found = validate("Hi {name}", "Hallo {name} {name}", ValidateContext("de", "generic"))
        self.assertEqual([(f.check_id, f.expected, f.actual, f.span_kind) for f in found],
                         [("parity.count", 1, 2, "brace")])
        self.assertIn("parity.count", ids("Hi {name}", "Hallo"))

    def test_invented_token(self):
        """A token English lacks is a finding (log-capture invented {count})."""
        self.assertIn("parity.count", ids("{0} rows", "{count} Zeilen", profile="vscode_l10n"))

    def test_other_kinds(self):
        """Codicons, code spans, URLs and HTML tags are counted too."""
        self.assertIn("parity.count", ids("$(warning) Fix", "Beheben"))
        self.assertIn("parity.count", ids("Run `dart fix`", "`dart` fix ausführen"))
        self.assertIn("parity.count", ids("See https://saropa.com/docs", "Siehe die Dokumentation"))
        self.assertEqual(ids("<b>Save</b> now", "Jetzt <b>speichern</b>"), [])

    def test_exception_allows_counts_only(self):
        """parity_exception lifts the count rule and nothing else."""
        self.assertEqual(ids("a {x}, b {x}", "a {x}", parity_exception=True), [])
        self.assertIn("parity.whitespace_edge", ids("{x}: ", "{x}:", parity_exception=True))


class EdgeAndNewlineTests(unittest.TestCase):
    """Edge whitespace byte for byte; newline count in any form."""

    def test_edges(self):
        """Lost, added or changed edge whitespace is a finding."""
        self.assertIn("parity.whitespace_edge", ids(" in {0}s", "in {0}s"))
        self.assertIn("parity.whitespace_edge", ids("Name", "Name "))
        self.assertIn("parity.whitespace_edge", ids("{label}: ", "{label}: "))

    def test_escaped_newline_counts(self):
        """An escaped newline counts like a real one."""
        self.assertEqual(ids("a\\nb", "x\\ny"), [])
        self.assertIn("parity.newline_count", ids("a\\nb", "x y"))


class PairTests(unittest.TestCase):
    """parity.pair_order: close after open, nesting as in English."""

    def test_moved_pair_passes(self):
        """A whole pair may move."""
        self.assertEqual(ids("[[a]]Read[[/a]] more", "Mehr [[a]]lesen[[/a]]", profile="html_tm"), [])

    def test_close_before_open(self):
        """Same counts, close first: pair order."""
        self.assertEqual(ids("<b>x</b>", "</b>x<b>"), ["parity.pair_order"])

    def test_nesting_changed(self):
        """A pair moved out of the pair that held it."""
        self.assertEqual(ids("[[a]][[b]]x[[/b]][[/a]]", "[[a]][[/a]][[b]]x[[/b]]", profile="html_tm"),
                         ["parity.pair_order"])

    def test_crossed_pairs(self):
        """Pairs that cross each other."""
        self.assertIn("parity.pair_order", ids("<b><i>x</i></b>", "<b><i>x</b></i>"))

    def test_badly_nested_english_sets_no_rule(self):
        """English that is itself unpaired cannot be held to the order rule."""
        self.assertNotIn("parity.pair_order", ids("</b>x<b>", "<b>x</b>"))


class BranchTests(unittest.TestCase):
    """The same rules per ICU branch (plan 3.8, 3.7 item 4)."""

    EN = "{n, plural, one{{n} file in {dir}} other{{n} files in {dir}}}"

    def test_branch_drop_has_path(self):
        """A token dropped in one branch is reported with that branch's path."""
        found = validate(self.EN, "{n, plural, one{{n} Datei in {dir}} other{{n} Dateien}}",
                         ValidateContext("de", "arb"))
        self.assertEqual([(f.check_id, f.branch) for f in found], [("parity.count", ("n:other",))])

    def test_explicit_branch_may_omit_argument(self):
        """English =1{1 day} may omit {days}; the value may too (plan 3.7 item 5)."""
        en = "{days, plural, =1{1 day} other{{days} days}}"
        self.assertEqual(ids(en, "{days, plural, =1{{days} Tag} other{{days} Tage}}", profile="arb"), [])
        self.assertEqual(ids(en, "{days, plural, =1{ein Tag} other{{days} Tage}}", profile="arb"), [])

    def test_category_branch_keeps_argument(self):
        """Outside =N branches the argument count is held like any token."""
        en = "{n, plural, one{{n} day} other{{n} days}}"
        self.assertIn("parity.count", ids(en, "{n, plural, one{Tag} other{{n} Tage}}", profile="arb"))


if __name__ == "__main__":
    unittest.main()
