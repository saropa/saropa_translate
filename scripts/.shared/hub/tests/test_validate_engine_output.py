"""Engine output a consumer's ARB checks refused: typed line breaks, wrong-script letters, loops.

Why: a translation run on a Flutter project wrote 583 faulty values into 15
ARB files (bug report engine_output_literal_backslash_n_wrong_script_and_word_loops):
372 line breaks typed as backslash and "n", about 211 values with letters of
another script plus one invented tag, and 25 doubled words with one value of
chat-style "**" commentary. The first classes passed the hub validators;
the last two are now the garble checks (leak.commentary, loop.doubled),
pinned here on the report's cases. These tests pin each new or tightened check, the answer parser's line-break swap,
the retry lines, the mechanical line-break repair and one ladder run on the
fake backend. The golden rows for the same classes are in
``tests/golden/placeholders/engine_output.jsonl``.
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

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
import engine_cases as ec  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.prompts import builder, units  # noqa: E402
from hub.prompts import encode as en  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.repair import fixes  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.validate import (  # noqa: E402
    HARD,
    HARD_CHECK_VERSIONS,
    SOFT,
    VALIDATOR_VERSION,
    ValidateContext,
    finding,
    validate,
)


def found(english: str, value: str, locale: str = "de", profile: str = "arb") -> dict[str, str]:
    """Check id -> severity of every finding for one value."""
    return {f.check_id: f.severity for f in validate(english, value, ValidateContext(locale, profile))}


def encoded_for(english: str, profile: str = "arb"):
    """The encoded unit of a one-unit English source, as the ladder sends it."""
    return en.encode(units.plan(parse(english, profile), "de").unit.items, md.ModeConfig())


class RegistryTests(unittest.TestCase):
    """The new ids are hard and dated, so stored values are rechecked."""

    def test_version_and_ids(self):
        """Version 8 added two hard ids and tightened script.foreign_letters."""
        # At least 8: later versions keep these entries.
        self.assertGreaterEqual(int(VALIDATOR_VERSION), 8)
        for check in ("newline.escaped", "tag.invented", "script.foreign_letters"):
            with self.subTest(check=check):
                self.assertEqual(HARD_CHECK_VERSIONS[check], "8")
                self.assertEqual(finding(check, "x").severity, HARD)


class TypedNewlineTests(unittest.TestCase):
    """newline.escaped."""

    def test_typed_break_for_real_one_is_hard(self):
        """parity.newline_count passes a typed break (the parser counts both forms); this check does not."""
        got = found("Line one\nLine two", "Zeile eins\\nZeile zwei")
        self.assertEqual(got.get("newline.escaped"), HARD)
        self.assertNotIn("parity.newline_count", got)

    def test_typed_break_with_no_english_break_is_hard(self):
        """A typed break where English has none is just as wrong."""
        self.assertIn("newline.escaped", found("Save", "Speichern\\n"))

    def test_real_break_and_english_escape_pass(self):
        """A real break passes; English that shows "\\n" itself sets the baseline."""
        self.assertNotIn("newline.escaped", found("Line one\nLine two", "Zeile eins\nZeile zwei"))
        self.assertNotIn("newline.escaped", found("Type \\n for a new line", "Gib \\n ein"))

    def test_escaped_backslash_is_not_a_break(self):
        """"\\\\n" is a backslash followed by the letter n, not a typed break."""
        self.assertNotIn("newline.escaped", found("Path", "C:\\\\new"))


class AnswerParserTests(unittest.TestCase):
    """builder.parse_answer turns typed breaks into real ones only one for one."""

    def test_swap_when_counts_match(self):
        """Two English breaks, two typed ones, no real one: each becomes a real break."""
        encoded = encoded_for("One\nTwo\nThree")
        text, problem = builder.parse_answer("Eins\\nZwei\\nDrei", builder.PLAIN, encoded)
        self.assertEqual((text, problem), ("Eins\nZwei\nDrei", None))

    def test_structured_answer_is_swapped_too(self):
        """A JSON answer whose string holds an escaped backslash-n is the same slip."""
        encoded = encoded_for("One\nTwo")
        text, _ = builder.parse_answer('{"translation": "Eins\\\\nZwei"}', builder.STRUCTURED, encoded)
        self.assertEqual(text, "Eins\nZwei")

    def test_no_swap_on_a_mismatch(self):
        """Counts that differ, a real break beside a typed one, or English with no break: left for the check."""
        for english, answer in (("One\nTwo", "Eins\\nZwei\\nDrei"), ("One\nTwo\nThree", "Eins\nZwei\\nDrei"),
                                ("One two", "Eins\\nzwei")):
            with self.subTest(english=english, answer=answer):
                text, _ = builder.parse_answer(answer, builder.PLAIN, encoded_for(english))
                self.assertEqual(text, answer)

    def test_ladder_writes_real_breaks(self):
        """End to end on the fake backend: a typed-break answer passes at step 1 with real breaks."""
        backend = FakeBackend(["Zeile eins\\nZeile zwei"])
        result = LadderEngine(backend).translate(ec.request("Line one\nLine two", "arb"))
        self.assertEqual((result.status, result.value, result.attempts), (eb.OK, "Zeile eins\nZeile zwei", 1))

    def test_ladder_retries_an_unswappable_typed_break(self):
        """A typed break that cannot be swapped is refused, and the retry names it."""
        backend = FakeBackend(["Zeile\\neins\\nZeile zwei", "Zeile eins\nZeile zwei"])
        result = LadderEngine(backend).translate(ec.request("Line one\nLine two", "arb"))
        self.assertEqual((result.status, result.value, result.attempts), (eb.OK, "Zeile eins\nZeile zwei", 2))
        self.assertIn("not as the characters \\n", backend.calls[1].messages[-1]["content"])


class RetryLineTests(unittest.TestCase):
    """builder.defect_lines names each new defect."""

    def test_lines(self):
        """Each new id has its own retry wording."""
        encoded = encoded_for("Save")
        cases = {
            "newline.escaped": "not as the characters \\n",
            "script.foreign_letters": "letters of another alphabet",
            "tag.invented": "broken or invented markers",
            "leak.commentary": "no notes and no instructions",
        }
        for check, words in cases.items():
            with self.subTest(check=check):
                lines = builder.defect_lines(encoded, None, [finding(check, "x")], lang="Hindi")
                self.assertTrue(any(words in line for line in lines), lines)


class ForeignScriptTests(unittest.TestCase):
    """script.foreign_letters beyond Urdu."""

    def test_neighbor_scripts_are_hard(self):
        """Bengali in Hindi, Devanagari in Urdu, Hangul in Japanese, Cyrillic in German."""
        for locale, value in (("hi", "सेटিংস"), ("ur", "ترتیبات सेटिंग"), ("ja", "設定 설정"),
                              ("de", "Einstеllungen Пароль")):
            with self.subTest(locale=locale):
                self.assertEqual(found("Settings", value, locale).get("script.foreign_letters"), HARD)

    def test_bengali_vowel_sign_alone_counts(self):
        """A stray vowel sign is a mark, not a letter, yet still another script."""
        self.assertIn("script.foreign_letters", found("Settings", "सेटिंग\u09be", "hi"))

    def test_allowed_letters_pass(self):
        """Own script, Latin brands, Japanese kana and kanji, and scripts English itself uses."""
        for english, value, locale in (("Google account", "Google खाता", "hi"),
                                       ("Settings", "設定とカタカナ", "ja"),
                                       ("हिन्दी (Hindi)", "हिन्दी (ہندی)", "ur"),
                                       ("Settings", "Настройки", "ru")):
            with self.subTest(locale=locale, value=value):
                self.assertNotIn("script.foreign_letters", found(english, value, locale))

    def test_unlisted_language_and_protected_spans_are_not_judged(self):
        """A language with no script entry is skipped; a placeholder's letters are not text."""
        self.assertNotIn("script.foreign_letters", found("Settings", "সেটিংস", "xx"))
        self.assertNotIn("script.foreign_letters", found("Open {name}", "खोलें {name}", "hi"))


    def test_written_script_subtag_and_region_decide(self):
        """A locale that names its script (or Pakistani Punjabi) is judged by that script, not the default."""
        for locale, value in (("pa-PK", "ترتیبات"), ("az-Arab", "ترتیبات"), ("sr_Latn", "Podešavanja"),
                              ("az-Cyrl", "Параметрләр")):
            with self.subTest(locale=locale):
                self.assertNotIn("script.foreign_letters", found("Settings", value, locale))
        self.assertIn("script.foreign_letters", found("Settings", "ترتیبات", "pa"))

    def test_lone_greek_symbol_passes(self):
        """A unit or math symbol is not a mixed-in script; a Greek word still is."""
        self.assertNotIn("script.foreign_letters", found("Time in microseconds", "Zeit in μs, Δ und π"))
        self.assertIn("script.foreign_letters", found("Settings", "Ρυθμίσεις"))


class TagAndChatTests(unittest.TestCase):
    """tag.invented, and the report's chat commentary under leak.commentary."""

    def test_non_ascii_tag_and_byte_token(self):
        """Tags the parser reads as text are hard; English's own copies are excused."""
        self.assertEqual(found("Save", "<ब>सहेजें</ब>", "hi").get("tag.invented"), HARD)
        self.assertIn("tag.invented", found("Done", "Fertig<0x0A>"))
        self.assertNotIn("tag.invented", found("Press <0x0A>", "Drücke <0x0A>"))

    def test_ascii_tag_is_left_to_parity(self):
        """An ASCII tag English lacks is parity.count's finding, not reported twice."""
        got = found("Save", "<b>Speichern</b>")
        self.assertIn("parity.count", got)
        self.assertNotIn("tag.invented", got)

    def test_report_chat_commentary(self):
        """The report's Hindi "**" commentary is refused (garble.commentary, leak.commentary)."""
        self.assertEqual(found("Brave", "साहसी **टिप्पणी: साहस **", "hi").get("leak.commentary"), HARD)


class DoubledWordTests(unittest.TestCase):
    """The report's doubled words reach review (garble.doubled, loop.doubled, soft)."""

    def test_hindi_double_inside_a_sentence_is_refused(self):
        """A Hindi word written twice in a row inside a longer sentence is the hard loop.adjacent (validator 18)."""
        # Below half the text, so loop.echo does not apply; the English has no repeat, so the repeat is a defect.
        got = found("Remove this contact from the list now please", "इस संपर्क को हटाएं हटाएं कृपया अभी सूची", "hi")
        self.assertEqual(got.get("loop.adjacent"), HARD)
        self.assertNotIn("loop.echo", got)
        self.assertNotIn("loop.doubled", got)

    def test_hindi_word_twice_as_the_whole_text_is_refused(self):
        """Fix: "नहीं नहीं" for "No" is now the hard loop.echo (validator 14), which replaces the soft note."""
        got = found("No", "नहीं नहीं", "hi")
        self.assertEqual(got.get("loop.echo"), HARD)
        self.assertNotIn("loop.doubled", got)

    def test_spans_are_not_words(self):
        """A repeated placeholder is parity's finding, not a doubled word."""
        self.assertNotIn("loop.doubled", found("Hi {name}", "Hallo {name} {name}", "de", "generic"))


class LineBreakRepairTests(unittest.TestCase):
    """fixes.line_break_fix (repair kind restore_line_break)."""

    def test_repair(self):
        """Each typed break becomes a real one; the result passes the checks; marks cover both sides."""
        fix = fixes.line_break_fix("One\nTwo\nThree", "Eins\\nZwei\\nDrei")
        self.assertEqual((fix.kind, fix.after, fix.needs_review), (fixes.LINE_BREAK, "Eins\nZwei\nDrei", False))
        self.assertEqual(fix.before_marks, ((4, 6), (10, 12)))
        self.assertEqual(fix.after_marks, ((4, 5), (9, 10)))
        self.assertFalse([f for f in validate("One\nTwo\nThree", fix.after, ValidateContext("de", "arb"))
                          if f.severity == HARD])

    def test_no_safe_fix(self):
        """Counts that differ, a real break already there, or English that types its own: no repair."""
        for english, value in (("One\nTwo", "Eins\\nZwei\\nDrei"), ("One\nTwo\nThree", "Eins\nZwei\\nDrei"),
                               ("Type \\n\nnow", "Gib \\n\\njetzt"), ("Save", "Speichern\\n")):
            with self.subTest(value=value):
                with self.assertRaises(fixes.NoFix) as caught:
                    fixes.line_break_fix(english, value)
                self.assertEqual(caught.exception.reason_key, fixes.NO_SAFE_FIX)


if __name__ == "__main__":
    unittest.main()
