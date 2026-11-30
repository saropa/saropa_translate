"""Tests for ICU parsing in hub/spans (icu.py and the parser's ICU path, WS02 task 3).

Why these tests: code keeps the ICU frame and only branch text goes to an
engine (plan 3.7), so the parser must read plural, select, selectordinal,
offsets, ``=N`` selectors, ``#``, nesting and apostrophe quoting exactly,
and must reject a malformed message instead of guessing.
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

from hub.spans import IcuBlock, Run, Span, SpanParseError, iter_spans, parse, render, render_icu  # noqa: E402

# Plan 3.12 ICU example shape (made-up English with the same plural frame).
BACKUP = "{days, plural, =1{This draft is 1 day old.} other{This draft is {days} days old.}}"


def block_of(text, profile="arb"):
    """The single top-level ICU block of *text*."""
    parsed = parse(text, profile)
    self_check = render(parsed)
    assert self_check == text, (text, self_check)
    blocks = [i for i in parsed.items if isinstance(i, IcuBlock)]
    assert len(blocks) == 1, blocks
    return blocks[0]


class StructureTests(unittest.TestCase):
    """The frame fields and branch bodies."""

    def test_plan_example(self):
        """The plan 3.12 plural: argument, type, selectors, branch spans."""
        block = block_of(BACKUP)
        self.assertEqual((block.argument, block.icu_type, block.offset), ("days", "plural", None))
        self.assertEqual([b.selector for b in block.branches], ["=1", "other"])
        self.assertEqual(block.branches[0].body.source, "This draft is 1 day old.")
        other = [(i.kind, i.text) for i in block.branches[1].body.items if isinstance(i, Span)]
        self.assertEqual(other, [("brace", "{days}")])

    def test_offsets_are_absolute(self):
        """Every item at every depth satisfies source[start:end] == text."""
        text = "Hi {n, plural, one{# {who}} other{# {who}s}}!"
        for path, span in iter_spans(parse(text, "arb")):
            with self.subTest(path=path, span=span.text):
                self.assertEqual(text[span.start:span.end], span.text)
        block = block_of(text)
        for branch in block.branches:
            self.assertEqual(text[branch.start:branch.end], branch.body.source)

    def test_select_and_selectordinal(self):
        """Select keeps word keys; selectordinal accepts ``#`` and categories."""
        sel = block_of("{gender, select, male{He} female{She} other{They}}")
        self.assertEqual((sel.icu_type, [b.selector for b in sel.branches]), ("select", ["male", "female", "other"]))
        ordn = block_of("{pos, selectordinal, one{#st} two{#nd} few{#rd} other{#th}}")
        self.assertEqual(ordn.icu_type, "selectordinal")
        pounds = [s for _, s in iter_spans(parse(ordn.text, "arb")) if s.kind == "icu_pound"]
        self.assertEqual(len(pounds), 4)

    def test_select_digit_key(self):
        """Select keys may start with a digit (contacts decan form)."""
        block = block_of("{decan, select, 1{first} 2{second} other{later}}")
        self.assertEqual([b.selector for b in block.branches], ["1", "2", "other"])

    def test_offset_and_explicit(self):
        """``offset:1`` and ``=0`` / ``=1`` selectors."""
        block = block_of("{n, plural, offset:1 =0{nobody} =1{{host}} one{{host} and # other} other{{host} and # others}}")
        self.assertEqual(block.offset, 1)
        self.assertEqual([b.selector for b in block.branches], ["=0", "=1", "one", "other"])

    def test_spacing_kept(self):
        """Irregular selector spacing round-trips byte for byte."""
        block_of("{ n ,plural,  =1 {one}\n other  {many} }")

    def test_text_around_block(self):
        """Text before and after a block stays runs."""
        parsed = parse("You have {n, plural, one{# item} other{# items}} left", "arb")
        self.assertIsInstance(parsed.items[0], Run)
        self.assertIsInstance(parsed.items[1], IcuBlock)
        self.assertIsInstance(parsed.items[2], Run)


class PoundTests(unittest.TestCase):
    """``#`` is a span only directly inside a plural or selectordinal branch."""

    def test_pound_in_plural(self):
        """Each ``#`` in a plural branch is an icu_pound span."""
        paths = [(p, s.kind) for p, s in iter_spans(parse("{n, plural, one{# day} other{# days}}", "arb"))]
        self.assertIn((("n:one",), "icu_pound"), paths)
        self.assertIn((("n:other",), "icu_pound"), paths)

    def test_pound_elsewhere_is_text(self):
        """``#`` at top level, in a select, and in a non-ICU profile is text."""
        self.assertEqual([i for i in parse("Issue #4", "arb").items if isinstance(i, Span)], [])
        sel = parse("{g, select, male{#1} other{#2}}", "arb")
        self.assertNotIn("icu_pound", [s.kind for _, s in iter_spans(sel)])
        self.assertEqual([i for i in parse("{n, plural, other{# x}}", "generic").items
                          if isinstance(i, Span) and i.kind == "icu_pound"], [])


class NestingTests(unittest.TestCase):
    """Nested select inside plural (synthetic, plan 3.12 last line)."""

    def test_nested_select(self):
        """The inner block is a span of the outer branch; paths name both levels."""
        text = "{count, plural, one{{gender, select, male{He has # file} other{They have # file}}} other{# files}}"
        parsed = parse(text, "arb")
        self.assertEqual(render(parsed), text)
        got = [(p, s.kind, s.text) for p, s in iter_spans(parsed)]
        self.assertIn((("count:one",), "icu", "{gender, select, male{He has # file} other{They have # file}}"), got)
        # "#" inside the nested select is not the plural number (ICU rule),
        # so the select branch has no icu_pound span.
        self.assertNotIn((("count:one", "gender:male"), "icu_pound", "#"), got)
        self.assertIn((("count:other",), "icu_pound", "#"), got)

    def test_ids_unique_across_depths(self):
        """Ids are unique over the whole tree and follow source order."""
        parsed = parse("{a} {n, plural, one{{b} #} other{{c} #}} {d}", "arb")
        ids = [s.id for _, s in iter_spans(parsed)]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(len(ids), len(set(ids)))


class QuotingTests(unittest.TestCase):
    """ICU apostrophe quoting, on in the arb_escaped profile only."""

    def test_quoted_literals(self):
        """``''`` and ``'{'`` are icu_quote spans; a plain apostrophe is text."""
        parsed = parse("it''s '{'literal'}' don't {n}", "arb_escaped")
        got = [(i.kind, i.text) for i in parsed.items if isinstance(i, Span)]
        self.assertEqual(got, [("icu_quote", "''"), ("icu_quote", "'{'"), ("icu_quote", "'}'"), ("brace", "{n}")])

    def test_quoted_brace_in_branch(self):
        """A quoted brace inside a branch does not end the branch."""
        block = block_of("{n, plural, other{a '}' b}}", "arb_escaped")
        self.assertEqual(block.branches[0].body.source, "a '}' b")

    def test_quoted_pound(self):
        """``'#'`` in a plural branch is a literal, not the number."""
        kinds = [s.kind for _, s in iter_spans(parse("{n, plural, other{'#' #}}", "arb_escaped"))]
        self.assertEqual(kinds.count("icu_quote"), 1)
        self.assertEqual(kinds.count("icu_pound"), 1)

    def test_quoting_off_in_arb(self):
        """With use-escaping off (plan 3.2), an apostrophe is plain text and ``'{'`` is an error."""
        self.assertEqual([i for i in parse("it''s", "arb").items if isinstance(i, Span)], [])
        with self.assertRaises(SpanParseError):
            parse("a '{' b", "arb")


class MalformedTests(unittest.TestCase):
    """Malformed messages raise SpanParseError; the parser never guesses."""

    CASES = {
        "unclosed block": "{n, plural, one{x} other{y}",
        "unclosed branch": "{n, plural, one{x other{y}}",
        "no branches": "{n, plural, }",
        "missing other": "{n, plural, one{x}}",
        "bad selector": "{n, plural, ={x} other{y}}",
        "selector without body": "{n, plural, one other{y}}",
        "duplicate selector": "{n, plural, one{a} one{b} other{c}}",
        "offset in select": "{g, select, offset:1 male{a} other{b}}",
        "explicit selector in select": "{g, select, =1{a} other{b}}",
        "stray open brace": "Hello { world",
        "stray close brace": "Hello } world",
        "malformed nested": "{n, plural, other{{g, select, male{a}}}}",
    }

    def test_cases(self):
        """Every case raises in the ICU profile."""
        for name, text in self.CASES.items():
            with self.subTest(case=name):
                with self.assertRaises(SpanParseError):
                    parse(text, "arb")

    def test_error_is_value_error(self):
        """Callers that catch ValueError catch it too (contract C1)."""
        self.assertTrue(issubclass(SpanParseError, ValueError))

    def test_icu_off_does_not_raise(self):
        """Outside ICU formats the same text is just text and braces."""
        parse("{n, plural, one{x}}", "generic")
        parse("Hello { world", "generic")


class RenderIcuTests(unittest.TestCase):
    """render_icu keeps the frame and swaps branch bodies (used by WS10)."""

    def test_swap_bodies(self):
        """New bodies land in the right branches; frame bytes unchanged."""
        block = block_of(BACKUP)
        out = render_icu(block, ["Diese Sicherung ist 1 Tag alt.", "Diese Sicherung ist {days} Tage alt."])
        self.assertEqual(out, "{days, plural, =1{Diese Sicherung ist 1 Tag alt.} "
                              "other{Diese Sicherung ist {days} Tage alt.}}")

    def test_wrong_body_count(self):
        """A body count that differs from the branch count is refused."""
        with self.assertRaises(ValueError):
            render_icu(block_of(BACKUP), ["only one"])


if __name__ == "__main__":
    unittest.main()
