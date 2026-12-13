"""``loop.echo`` and ``loop.run``: the two hard repeated-word checks (validator version 14).

Reproducers are the texts of the contacts and saropa_lints reports: a word said
twice in a row (echo) and the same words said three or more times (run). Real
doubles stay clean (English that repeats, reduplicating languages, acronyms,
comma lists), and numbers or CJK runs stay the soft ``loop.repeat``.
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

from hub.repair.fixes import collapse_repeat  # noqa: E402
from hub.validate import HARD_IDS, VALIDATOR_VERSION, ValidateContext, is_hard_clean, validate  # noqa: E402
from hub.validate import garble, loops  # noqa: E402


def ids(english, value, locale="de"):
    """The loop finding ids of one value, each with its severity."""
    found = validate(english, value, ValidateContext(locale, "generic"))
    return sorted((f.check_id, f.severity) for f in found if f.check_id.startswith("loop."))


class EchoTests(unittest.TestCase):
    """A word said twice in a row where the English says it once."""

    def test_registered_hard_at_version_14(self):
        """Both ids are hard checks and the validator version moved with them."""
        self.assertIn("loop.echo", HARD_IDS)
        self.assertIn("loop.run", HARD_IDS)
        self.assertGreaterEqual(int(VALIDATOR_VERSION), 14)

    def test_reported_echoes_are_hard(self):
        """Texts of the bug reports are refused."""
        cases = (("Random", "Zufällig zufällig", "de"), ("Start", "Comienza comienza", "es"),
                 ("URL", "ইউআরএল URL URL", "bn"), ("Funafuti", "Funafuti Funafuti", "vi"))
        for english, value, locale in cases:
            with self.subTest(value=value):
                self.assertIn(("loop.echo", "hard"), ids(english, value, locale))
                self.assertFalse(is_hard_clean(validate(english, value, ValidateContext(locale, "generic"))))

    def test_real_doubles_stay_clean(self):
        """English that repeats, reduplication in Indonesian and a repeated English acronym are no echo."""
        self.assertEqual(ids("Go go", "Los los"), [])
        self.assertEqual(ids("Kids", "anak-anak", "id"), [])
        self.assertEqual(ids("Win-win", "Gewinn-Gewinn"), [])

    def test_collapse_removes_the_echo(self):
        """The suggestion is the answer with one copy of the word removed."""
        self.assertEqual(collapse_repeat("Zufällig zufällig", "de", english="Random"), "Zufällig")
        self.assertEqual(collapse_repeat("ইউআরএল URL URL", "bn", english="URL"), "ইউআরএল URL")

    def test_echo_span_is_the_one_helper(self):
        """The check and the repair read the same span."""
        self.assertIsNotNone(garble.echo_span("Random", "Zufällig zufällig", "de"))
        self.assertIsNone(garble.echo_span("Random", "Zufällig", "de"))


class RunTests(unittest.TestCase):
    """The same words said three or more times."""

    def test_word_run_is_hard(self):
        """A looped word is refused as loop.run, once (no second echo finding for the same defect)."""
        found = ids("Yes", "Да, да, да", "ru")
        self.assertEqual(found, [("loop.run", "hard")])

    def test_digits_and_cjk_stay_soft(self):
        """A digit group or a CJK run is no word, so it stays the soft loop.repeat."""
        self.assertEqual(ids("Version", "版本版本版本", "zh"), [("loop.repeat", "soft")])
        self.assertNotIn(("loop.run", "hard"), ids("Code", "123 123 123", "de"))

    def test_english_that_repeats_may_be_sounded_out_one_copy_longer(self):
        """jupiter-tablet talkKnockKnock: "Toc, toc, toc !" for "Knock knock!" is correct; a longer loop is not."""
        # Only the soft note remains (it never blocks a write); nothing hard.
        self.assertFalse([i for i in ids("Knock knock!", "Toc, toc, toc !", "fr") if i[1] == "hard"])
        # Two echoed copies of the English's own repeat stay clean too.
        self.assertEqual(ids("Knock knock!", "Toc toc", "fr"), [])
        # Past one extra copy it is a loop again, and English that does not repeat gets no allowance.
        self.assertEqual(ids("Knock knock!", "Toc, toc, toc, toc, toc", "fr"), [("loop.run", "hard")])
        self.assertEqual(ids("Knock!", "Toc, toc, toc", "fr"), [("loop.run", "hard")])

    def test_run_span(self):
        """The span helper finds the whole stretch and none in a clean text."""
        self.assertIsNotNone(loops.run_span("Yes", "Да, да, да"))
        self.assertIsNone(loops.run_span("Yes", "Да"))

    def test_collapse_keeps_one_copy(self):
        """A run collapses to its first copy."""
        self.assertEqual(collapse_repeat("Да, да, да", "ru", english="Yes"), "Да")
        self.assertIsNone(collapse_repeat("Да", "ru", english="Yes"))


class NoSpaceLanguageTests(unittest.TestCase):
    """Languages written without spaces between words (Chinese, Japanese, Thai, Lao, Khmer, Burmese).

    Fake texts only. Neighbors mean nothing there, so loop.echo never reads them, and loop.run needs a
    separator between copies, so an ordinary unspaced sentence is neither held nor a reason to crash.
    """

    # (English, value, locale): ordinary sentences that must stay clean, including regional tags.
    CLEAN = (
        ("Settings and privacy", "设置和隐私选项", "zh"),
        ("Open the file", "ファイルを開く", "ja"),
        ("Save changes", "บันทึกการเปลี่ยนแปลง", "th"),
        ("Hello", "ສະບາຍດີ", "lo"),
        ("Hello", "ជំរាបសួរ", "km"),
        ("Hello", "မင်္ဂလာပါ", "my"),
        ("Hello world today", "こんにちは。世界。今日。", "ja-JP"),
        ("Back", "返回", "zh-Hant"),
        ("Back", "ย้อนกลับ", "th-TH"),
    )

    def test_ordinary_unspaced_text_is_not_held(self):
        """No hard loop finding and no exception for any of the clean texts."""
        for english, value, locale in self.CLEAN:
            with self.subTest(locale=locale, value=value):
                found = validate(english, value, ValidateContext(locale, "generic"))
                self.assertTrue(is_hard_clean(found))
                self.assertEqual([f.check_id for f in found if f.check_id in ("loop.echo", "loop.run")], [])

    def test_empty_value_does_not_crash_the_loop_checks(self):
        """An empty value is another check's finding (empty), never a loop finding or an exception."""
        self.assertEqual(ids("Back", "", "zh"), [])

    def test_echo_never_reads_unspaced_languages(self):
        """A doubled word with a space in Thai or Chinese is at most the soft loop.doubled, never loop.echo."""
        for locale in ("zh", "ja", "th", "lo", "km", "my"):
            with self.subTest(locale=locale):
                self.assertIsNone(garble.echo_span("Save", "保存 保存", locale))
                self.assertNotIn("loop.echo", [i[0] for i in ids("Save", "保存 保存", locale)])

    def test_unspaced_loop_stays_soft_and_collapse_does_not_crash(self):
        """A loop with no spaces is the soft note; the repair returns None rather than failing."""
        for value, locale in (("设置和隐私选项设置和隐私选项设置和隐私选项", "zh"), ("ファイルを開くファイルを開く", "ja")):
            with self.subTest(locale=locale):
                self.assertEqual(ids("Open the file", value, locale), [("loop.repeat", "soft")])
                self.assertIsNone(collapse_repeat(value, locale, english="Open the file"))

    def test_spaced_triple_is_still_a_loop(self):
        """Three copies split by spaces are a real loop even in Chinese: the word-run check is script-blind."""
        self.assertEqual(ids("Save", "保存 保存 保存", "zh"), [("loop.run", "hard")])
        self.assertEqual(collapse_repeat("保存 保存 保存", "zh", english="Save"), "保存")


if __name__ == "__main__":
    unittest.main()
