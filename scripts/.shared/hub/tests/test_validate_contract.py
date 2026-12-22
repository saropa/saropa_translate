"""Tests for hub/validate/findings.py: the frozen contract C2 types (WS03 task 1).

Why these tests: the write path (WS09), audit (WS07), the golden corpus
(WS04) and benchmark re-scoring (WS15) match on check ids and field names.
A renamed id, a severity that moved, or a field that became mutable would
change their verdicts silently, so the id lists, the severities and the
frozen property are pinned here.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import dataclasses  # noqa: E402
import unittest  # noqa: E402

from hub import validate  # noqa: E402
from hub.validate import Finding, ValidateContext, finding, is_hard_clean  # noqa: E402

# The ids exactly as plans/history/2026.12/2026.12.13/ws03_validate.md lists them.
PLAN_HARD = (
    "empty", "parity.count", "parity.pair_order", "parity.whitespace_edge",
    "parity.newline_count", "brace.imbalance", "icu.parse", "icu.skeleton",
    "icu.categories", "icu.hash_count", "icu.keyword_translated",
    "residue.mask", "residue.qmark", "leak.prompt", "leak.think_token",
    "dnt.count", "known_bad",
    # Added after the plan: locale-specific character and phrase checks.
    "script.variant", "script.foreign_letters", "invented.phrase",
    # Added after the plan: Flutter "=N" and keyword overlap in ARB.
    "icu.selector_overlap",
    # Added after the plan: an ARB "=N" text Flutter also shows for other counts of the language.
    "icu.exact_form_shared",
    # Added after the plan: garble checks ported from the contacts value gate (validate/garble.py).
    "encoding.mojibake", "leak.commentary", "leak.code",
    # Added after the plan: engine output a consumer's ARB checks refused (validator version 8).
    "newline.escaped", "tag.invented",
    # Added after the plan: a word said twice in a row and a repeated stretch (validator version 14).
    "loop.echo", "loop.run",
    # Added after the plan: an extreme blowup, 4 x English + 10 characters (validator version 15).
    "length.blowup",
    # Added after the plan: a space beside a [[x]] token dropped (validator version 16).
    "markup.spacing",
    # Added after the plan: a word said twice in a row at any weight (validator version 18).
    "loop.adjacent",
)
PLAN_SOFT = ("length.ratio", "script.wrong", "english.leftover", "loop.repeat", "label.infinitive",
             # Added after the plan: the owner's "extra form is noted" ruling.
             "icu.categories_extra",
             # Added after the plan: garble checks ported from the contacts value gate.
             "loop.doubled", "label.sentence", "label.alternatives", "english.bracketed", "english.word_kept",
             # Added after the plan: fullwidth punctuation outside Japanese and Chinese.
             "script.fullwidth_punct")


class CheckIdTests(unittest.TestCase):
    """The id lists are the contract every consumer filters on."""

    def test_ids_match_plan(self):
        """Hard and soft ids are the plan's lists, in the plan's order."""
        self.assertEqual(validate.HARD_IDS, PLAN_HARD)
        self.assertEqual(validate.SOFT_IDS, PLAN_SOFT)

    def test_registry_severity(self):
        """Every id has exactly one severity and no id is in both lists."""
        self.assertEqual(len(validate.CHECKS), len(PLAN_HARD) + len(PLAN_SOFT))
        for cid in PLAN_HARD:
            self.assertEqual(validate.CHECKS[cid], "hard")
        for cid in PLAN_SOFT:
            self.assertEqual(validate.CHECKS[cid], "soft")

    def test_version_is_string(self):
        """VALIDATOR_VERSION is a non-empty string (stored with every value)."""
        self.assertIsInstance(validate.VALIDATOR_VERSION, str)
        self.assertTrue(validate.VALIDATOR_VERSION)


class FindingTests(unittest.TestCase):
    """Finding fields, defaults and guards."""

    def test_fields_in_contract_order(self):
        """Field names and order as C2 states them."""
        names = [f.name for f in dataclasses.fields(Finding)]
        self.assertEqual(names, ["check_id", "severity", "detail", "span_kind", "expected", "actual", "branch"])

    def test_defaults(self):
        """Optional fields default to None and an empty branch path."""
        f = Finding("empty", "hard", "value is empty")
        self.assertEqual((f.span_kind, f.expected, f.actual, f.branch), (None, None, None, ()))

    def test_frozen(self):
        """A finding cannot be changed after it is made."""
        f = finding("empty", "value is empty")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            f.detail = "x"  # type: ignore[misc]

    def test_unknown_id_refused(self):
        """An id outside the registry is an error, not a silent new check."""
        with self.assertRaises(ValueError):
            Finding("parity.counts", "hard", "typo")

    def test_wrong_severity_refused(self):
        """A soft id cannot be raised as hard, nor the reverse."""
        with self.assertRaises(ValueError):
            Finding("length.ratio", "hard", "x")
        with self.assertRaises(ValueError):
            Finding("empty", "soft", "x")

    def test_helper_takes_severity_from_registry(self):
        """finding() sets the registered severity and freezes the branch path."""
        f = finding("icu.hash_count", "x", expected=1, actual=0, branch=["n:other"])
        self.assertEqual(f.severity, "hard")
        self.assertEqual(f.branch, ("n:other",))
        self.assertEqual(finding("loop.repeat", "x").severity, "soft")

    def test_as_dict(self):
        """JSON form carries every field, the branch as a list."""
        d = finding("parity.count", "{0} English 1, got 0", span_kind="brace", expected=1, actual=0).as_dict()
        self.assertEqual(d["check_id"], "parity.count")
        self.assertEqual((d["expected"], d["actual"], d["branch"]), (1, 0, []))


class ContextTests(unittest.TestCase):
    """ValidateContext defaults and list coercion."""

    def test_fields_and_defaults(self):
        """Field order and defaults as C2 states them."""
        names = [f.name for f in dataclasses.fields(ValidateContext)]
        self.assertEqual(names, ["locale", "profile", "dnt_terms", "parity_exception", "known_bad_values", "project"])
        ctx = ValidateContext("de", "generic")
        self.assertEqual((ctx.dnt_terms, ctx.parity_exception, ctx.known_bad_values), ((), False, frozenset()))

    def test_lists_are_frozen(self):
        """Lists from JSON become a tuple and a frozenset, so the context hashes."""
        ctx = ValidateContext("de", "generic", dnt_terms=["Saropa"], known_bad_values=["Tor vorbei"])
        self.assertEqual(ctx.dnt_terms, ("Saropa",))
        self.assertEqual(ctx.known_bad_values, frozenset({"Tor vorbei"}))
        hash(ctx)


class HardCleanTests(unittest.TestCase):
    """is_hard_clean decides whether a value may be written."""

    def test_empty_list_is_clean(self):
        """No findings: clean."""
        self.assertTrue(is_hard_clean([]))

    def test_soft_only_is_clean(self):
        """Soft findings never block."""
        self.assertTrue(is_hard_clean([finding("length.ratio", "4.00")]))

    def test_any_hard_blocks(self):
        """One hard finding among soft ones blocks."""
        self.assertFalse(is_hard_clean([finding("length.ratio", "4.00"), finding("empty", "empty")]))


if __name__ == "__main__":
    unittest.main()
