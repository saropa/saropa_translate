"""Whitespace and line-break repair of engine answers (``hub.validate.edge_repair``) and its hub call site.

The step restores the source's exact edge whitespace and, only where unambiguous, the source's line-break
form. These tests pin what is repaired, what is deliberately left alone, and that no character other than
whitespace and typed line breaks is ever changed.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
import engine_cases as ec  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.validate import ValidateContext, validate  # noqa: E402
from hub.validate import edge_repair as er  # noqa: E402


def only_content_kept(before: str, after: str) -> bool:
    """True when the two texts differ in whitespace and typed line breaks only (the repair's one promise)."""
    strip = lambda t: re.sub(r"\\n|\s", "", t)  # noqa: E731 - a one-line helper used twice
    return strip(before) == strip(after)


class EdgeTests(unittest.TestCase):
    """Leading and trailing whitespace is the source's, byte for byte."""

    def test_dropped_leading_space_is_restored(self):
        """The model dropped the source's leading space."""
        got = er.repair_output(" in {0}s", "in {0}s")
        self.assertEqual((got.text, got.kinds), (" in {0}s", (er.EDGE_WHITESPACE,)))

    def test_added_edges_are_removed(self):
        """Spaces the model added at both edges go."""
        got = er.repair_output("Found {0}.", "  Found {0}. ")
        self.assertEqual(got.text, "Found {0}.")

    def test_tab_and_no_break_space_are_edges(self):
        """A tab and a no-break space at an edge are restored exactly, not as plain spaces."""
        got = er.repair_output("\t\u00a0text\u00a0", "text")
        self.assertEqual(got.text, "\t\u00a0text\u00a0")

    def test_different_space_kind_is_replaced(self):
        """A plain space where the source has a no-break space becomes the source's."""
        self.assertEqual(er.repair_output("a\u00a0", "b ").text, "b\u00a0")

    def test_untouched_when_already_equal(self):
        """Nothing to repair: same text, no kinds, not flagged."""
        got = er.repair_output(" a ", " b ")
        self.assertEqual((got.text, got.kinds, got.repaired), (" b ", (), False))

    def test_empty_and_whitespace_only_are_left_for_the_empty_check(self):
        """An empty answer, or a source with nothing but whitespace, is returned as it came."""
        self.assertEqual(er.repair_output(" a", "").text, "")
        self.assertEqual(er.repair_output(" a", "  ").text, "  ")
        self.assertEqual(er.repair_output("  ", "x").text, "x")

    def test_interior_whitespace_is_never_touched(self):
        """Double spaces and tabs inside the answer stay."""
        self.assertEqual(er.repair_output("a b", "x  y\tz").text, "x  y\tz")

    def test_he_and_ja_text(self):
        """Right-to-left and CJK answers repair the same way and keep every letter."""
        he = "\u05e9\u05dc\u05d5\u05dd {0}"
        ja = "\u6b8b\u308a {0}s"
        self.assertEqual(er.repair_output(" in {0}s", he).text, " " + he)
        self.assertEqual(er.repair_output("in {0}s ", ja).text, ja + " ")

    def test_placeholders_tags_and_brands_are_untouched(self):
        """Spans keep their exact bytes; only the edges change."""
        source = " Open <b>{name}</b> in Saropa Drift "
        answer = "Offne <b>{name}</b> in Saropa Drift"
        got = er.repair_output(source, answer)
        self.assertEqual(got.text, " " + answer + " ")

    def test_icu_message_edges_only(self):
        """An ICU answer gets the source's outer edges; the branches are not edited."""
        source = "{n, plural, one{# file} other{# files}} "
        answer = "{n, plural, one{# Datei} other{# Dateien}}"
        got = er.repair_output(source, answer, "arb")
        self.assertEqual(got.text, answer + " ")


class NewlineTests(unittest.TestCase):
    """Line breaks: edge breaks and break form, only when unambiguous."""

    def test_dropped_trailing_newline_is_restored(self):
        """The source ends with a line break the model dropped: restored, total count matches."""
        got = er.repair_output("Line one\n", "Zeile eins")
        self.assertEqual((got.text, got.kinds), ("Zeile eins\n", (er.EDGE_NEWLINE,)))

    def test_added_trailing_newline_is_removed(self):
        """A line break the model added at the end goes."""
        self.assertEqual(er.repair_output("Line one", "Zeile eins\n").text, "Zeile eins")

    def test_leading_newline_dropped(self):
        """A dropped leading break is restored the same way."""
        self.assertEqual(er.repair_output("\nA", "B").text, "\nB")

    def test_trailing_blank_line_with_space(self):
        """Mixed edge run (space then break) is the source's, byte for byte."""
        self.assertEqual(er.repair_output("a \n", "b\n\n").text, "b \n")

    def test_edge_change_that_would_move_an_interior_break_is_refused(self):
        """A break moved from the middle to the edge: removing it would leave 1 break for 2, so it stays a failure."""
        got = er.repair_output("a\n\nb", "\na\nb")
        self.assertEqual(got.text, "\na\nb")
        self.assertFalse(got.repaired)

    def test_interior_break_count_mismatch_is_left(self):
        """A dropped interior break has no one-to-one mapping and is never guessed."""
        got = er.repair_output("a\n\nb", "x y")
        self.assertEqual((got.text, got.kinds), ("x y", ()))
        got = er.repair_output("a\n\nb", "x\ny")
        self.assertEqual(got.text, "x\ny")

    def test_typed_escape_for_real_break(self):
        """The model typed backslash-n where the source has real breaks: same count, rewritten to real breaks."""
        got = er.repair_output("a\n\nb", "x\\n\\ny")
        self.assertEqual((got.text, got.kinds), ("x\n\ny", (er.NEWLINE_FORM,)))

    def test_real_break_for_typed_escape(self):
        """The reverse: the source keeps breaks typed (an escaped catalog), the model wrote real ones."""
        self.assertEqual(er.repair_output("a\\nb", "x\ny").text, "x\\ny")

    def test_typed_escape_with_different_count_is_left(self):
        """Two typed breaks for one real break: not one-to-one, not touched."""
        self.assertEqual(er.repair_output("a\nb", "x\\ny\\nz").text, "x\\ny\\nz")

    def test_typed_escape_inside_a_url_is_not_a_break(self):
        """A backslash-n inside a URL is part of the span, so it is neither counted nor rewritten."""
        source = "see https://example.com/a\\nb\nend"
        answer = "siehe https://example.com/a\\nb \\nEnde"
        self.assertEqual(er.repair_output(source, answer).text, "siehe https://example.com/a\\nb \nEnde")

    def test_crlf_source_with_lf_answer(self):
        """CRLF in the source, LF in the answer, same count: the answer takes CRLF."""
        got = er.repair_output("a\r\nb", "x\ny")
        self.assertEqual((got.text, got.kinds), ("x\r\ny", (er.NEWLINE_FORM,)))

    def test_lf_source_with_crlf_answer(self):
        """And back: LF in the source, CRLF in the answer."""
        self.assertEqual(er.repair_output("a\nb", "x\r\ny").text, "x\ny")

    def test_mixed_forms_are_left(self):
        """An answer with both forms has no single mapping."""
        self.assertEqual(er.repair_output("a\nb\nc", "x\\ny\nz").text, "x\\ny\nz")

    def test_unparseable_answer_is_not_rewritten(self):
        """An ICU answer the parser rejects keeps its breaks (edges are still text-only safe)."""
        got = er.repair_output("{n, plural, one{a} other{b}}\nx", "{n, plural, one{a other{b}}\\nx", "arb")
        self.assertIn("\\n", got.text)


class InvariantTests(unittest.TestCase):
    """The repair changes whitespace and typed breaks, nothing else, over a spread of inputs."""

    CASES = [
        (" a ", "b"), ("a\n", "b"), ("a\r\nb", "x\ny"), ("a\\nb", "x\ny"), ("\ta", "b  "),
        ("{n, plural, one{# a} other{# b}} ", "{n, plural, one{# x} other{# y}}"),
        (" \u05e9 ", "\u05d0"), (" \u3042\u3000", "\u3044"), ("a\n\nb\n", "x\\n\\ny"),
    ]

    def test_only_whitespace_and_typed_breaks_change(self):
        """No letter, digit, brace or punctuation is added, dropped or changed."""
        for source, answer in self.CASES:
            with self.subTest(source=source, answer=answer):
                self.assertTrue(only_content_kept(answer, er.repair_output(source, answer, "arb").text))

    def test_repaired_text_is_validated_like_any_other(self):
        """After repair the edge finding is gone; a real defect (a dropped placeholder) still fails."""
        ctx = ValidateContext(locale="de", profile="vscode_l10n")
        bad = er.repair_output(" in {0}s", "in {0}s").text
        self.assertEqual([f.check_id for f in validate(" in {0}s", bad, ctx) if f.severity == "hard"], [])
        missing = er.repair_output(" in {0}s", "in s").text
        self.assertIn("parity.count", [f.check_id for f in validate(" in {0}s", missing, ctx)])


class LadderCallSiteTests(unittest.TestCase):
    """The hub path repairs before it judges, and says so in the result.

    The ladder's planner already takes a unit's edges off before the model sees it and puts them back after,
    so a whole-string request rarely needs the repair; ``_check`` is the one funnel every unit answer passes
    (single call, retry, batch and joined split), so it is tested directly with the answers a model can give.
    """

    CTX = ValidateContext(locale="de", profile="vscode_l10n")

    def check(self, unit_text: str, value: str):
        """The ladder's outcome for one unit answer."""
        return LadderEngine._check(unit_text, value, None, self.CTX, False, [])

    def test_check_restores_a_dropped_edge_and_reports_it(self):
        """A model that dropped the unit's leading space passes, with the repair named on the outcome."""
        outcome = self.check(" in {0}s", "in {0} Sek")
        self.assertTrue(outcome.passed)
        self.assertEqual((outcome.text, outcome.repairs), (" in {0} Sek", (er.EDGE_WHITESPACE,)))

    def test_check_removes_an_added_trailing_newline(self):
        """A trailing newline the model added never reaches the value."""
        outcome = self.check("Save {0} now", "Speichern {0} jetzt\n")
        self.assertEqual((outcome.passed, outcome.text), (True, "Speichern {0} jetzt"))

    def test_check_still_fails_a_real_defect(self):
        """A dropped placeholder fails exactly as before; the repair never hides it."""
        outcome = self.check(" in {0}s", "in Sek")
        self.assertFalse(outcome.passed)

    def test_clean_answer_has_no_repair_and_meta_has_no_note(self):
        """An answer that needed nothing leaves the result meta as before."""
        backend = FakeBackend(["Speichern {0} jetzt"])
        result = LadderEngine(backend).translate(ec.request("Save {0} now", "vscode_l10n", mode="raw"))
        self.assertEqual(result.status, eb.OK)
        self.assertNotIn("repairs", result.meta)

    def test_repairs_reach_the_result_meta(self):
        """Kinds collected on the tally are written once each into meta, so a report can show them apart."""
        from hub.translate.ladder import _Tally
        tally = _Tally(repairs=[er.EDGE_WHITESPACE, er.NEWLINE_FORM, er.EDGE_WHITESPACE])
        result = LadderEngine(FakeBackend(["x"]))._result("v", [], tally, eb.OK, None, 0.0, 1)
        self.assertEqual(result.meta["repairs"], f"{er.EDGE_WHITESPACE},{er.NEWLINE_FORM}")


if __name__ == "__main__":
    unittest.main()
