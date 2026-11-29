"""Tests for hub/spans/model.py: the frozen contract C1 data model (WS02 task 1).

Why these tests: every validator, prompt builder and encoder (WS03, WS05,
WS09, WS10, WS15) builds on these classes. A field that became mutable or a
kind that disappeared from the list would break them silently, so the
frozen property, the field names and the kind list are pinned here.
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

from hub.spans import model  # noqa: E402
from hub.spans.model import IcuBlock, IcuBranch, Parsed, Run, Span  # noqa: E402

# Kinds named in the WS02 plan's contract, plus the two ICU additions the
# plan's "Open items found" records.
CONTRACT_KINDS = {
    "icu", "brace", "dollar", "printf", "codicon", "markup_open", "markup_close",
    "html_open", "html_close", "html_self", "html_entity", "code", "md_link_target", "md_marker",
    "md_bold", "command_uri", "url", "email", "domain", "dnt", "newline", "lead_ws", "trail_ws",
}
ADDED_KINDS = {"icu_pound", "icu_quote"}


class KindListTests(unittest.TestCase):
    """The kind list is the contract other workstreams match on."""

    def test_kind_list_is_contract_plus_additions(self):
        """Exactly the contract kinds and the two recorded additions, no duplicates."""
        self.assertEqual(set(model.SPAN_KINDS), CONTRACT_KINDS | ADDED_KINDS)
        self.assertEqual(len(model.SPAN_KINDS), len(set(model.SPAN_KINDS)))

    def test_paired_kinds_are_kinds(self):
        """Every paired kind is a real kind."""
        self.assertLessEqual(model.PAIRED_KINDS, set(model.SPAN_KINDS))


class FrozenTests(unittest.TestCase):
    """Parse results are shared between callers, so nothing may change them."""

    def _all(self):
        """One instance of every model class."""
        body = Parsed("x", "arb", (Run("x", 10, 11),))
        branch = IcuBranch("other", body, 10, 11)
        block = IcuBlock(1, "icu", "{n, plural, other{x}}", 0, 21, None, "n", "plural", None, (branch,))
        span = Span(2, "brace", "{n}", 0, 3, None)
        return [body, branch, block, span, Run("a", 0, 1)]

    def test_every_class_is_frozen(self):
        """Assigning a field raises FrozenInstanceError on every class."""
        for obj in self._all():
            field = dataclasses.fields(obj)[0].name
            with self.subTest(cls=type(obj).__name__):
                with self.assertRaises(dataclasses.FrozenInstanceError):
                    setattr(obj, field, None)

    def test_field_names(self):
        """Field names and order match the contract (positional construction depends on them)."""
        names = lambda cls: [f.name for f in dataclasses.fields(cls)]  # noqa: E731
        self.assertEqual(names(Span), ["id", "kind", "text", "start", "end", "partner"])
        self.assertEqual(names(Run), ["text", "start", "end"])
        self.assertEqual(names(IcuBranch), ["selector", "body", "start", "end"])
        self.assertEqual(names(IcuBlock), names(Span) + ["argument", "icu_type", "offset", "branches"])
        self.assertEqual(names(Parsed), ["source", "profile", "items"])

    def test_icu_block_is_a_span(self):
        """Code that walks spans sees ICU blocks too."""
        self.assertTrue(issubclass(IcuBlock, Span))

    def test_hashable(self):
        """Frozen dataclasses hash, so spans can go into sets and Counters (plan 3.8)."""
        for obj in self._all():
            with self.subTest(cls=type(obj).__name__):
                hash(obj)


if __name__ == "__main__":
    unittest.main()
