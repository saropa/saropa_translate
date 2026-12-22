"""The identical-answer gate: valid same-as-English answers are accepted, genuine failures still park.

Covers ``hub.translate.ladder`` (``_echo_exempt``, ``_echo_twice``), the park row's ``problems`` field and
``hub.memory.echoes``. Scripted fake backend only: no model, no translation run.
"""
from __future__ import annotations

import sys
import tempfile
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
from hub.memory._common import StringId  # noqa: E402
from hub.memory.echoes import EchoStore  # noqa: E402
from hub.prompts import builder  # noqa: E402
from hub.translate import ladder  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.translate.parking import ParkingLot  # noqa: E402
from hub.validate import ValidateContext  # noqa: E402
from hub.validate.format import has_words  # noqa: E402


def run(script, english, profile="generic", locale="de", echo_twice=True, **kw):
    """The result of one request through the ladder on a scripted fake (no translation on file yet by default)."""
    backend = FakeBackend(list(script))
    return LadderEngine(backend).translate(ec.request(english, profile, locale, echo_twice=echo_twice, **kw)), backend


class EchoAcceptedTests(unittest.TestCase):
    """An identical answer that is right for the language."""

    def test_german_word_returned_twice_is_accepted(self):
        """"Standard" came back identical from two separate asks: accepted and marked for remembering."""
        result, backend = run(["echo"], "Standard")
        self.assertEqual((result.status, result.value, result.attempts), (eb.OK, "Standard", 2))
        self.assertEqual(result.meta.get("echo_accepted"), "1")
        self.assertEqual(len(backend.calls), 2)

    def test_two_word_name_accepted(self):
        """A person's name of two words in a Latin-script language."""
        result, _ = run(["echo"], "Alex Morgan", locale="fil")
        self.assertEqual((result.status, result.value), (eb.OK, "Alex Morgan"))

    def test_second_ask_translating_is_not_an_echo(self):
        """When the retry gives a real translation, that is used and nothing is remembered."""
        result, _ = run(["echo", "ok"], "Standard")
        self.assertEqual(result.status, eb.OK)
        self.assertNotEqual(result.value, "Standard")
        self.assertNotIn("echo_accepted", result.meta)

    def test_invariant_placeholder_text_is_not_an_english_copy(self):
        """"x{multiplier}" has no word to translate: the unit check raises no problem for an identical answer."""
        ctx = ValidateContext(locale="bg", profile="generic")
        outcome = LadderEngine._check("x{multiplier}", "x{multiplier}", None, ctx, False, [])
        self.assertEqual(outcome.problems, [])
        self.assertTrue(ladder._echo_exempt("x{multiplier}", ctx))
        self.assertTrue(ladder._echo_exempt("UAE", ctx))

    def test_invariant_placeholder_text_end_to_end(self):
        """The whole request for the invariant text ends ok in a non-Latin language, never parked."""
        result, _ = run(["echo"], "x{multiplier}", locale="bg")
        self.assertEqual((result.status, result.value), (eb.OK, "x{multiplier}"))

    def test_listed_brand_is_exempt(self):
        """A do-not-translate term is the same in every language."""
        ctx = ValidateContext(locale="ru", profile="generic", dnt_terms=("Gemini",))
        self.assertTrue(ladder._echo_exempt("Gemini", ctx))
        self.assertFalse(ladder._echo_exempt("Standard", ctx))


class EchoStillParkedTests(unittest.TestCase):
    """The gates that must keep working."""

    def test_short_real_words_are_not_exempt(self):
        """"Add" and "Yes" are words, not invariant text: the exemption never covers them."""
        ctx = ValidateContext(locale="de", profile="generic")
        for word in ("Add", "Yes", "OK"):
            self.assertFalse(ladder._echo_exempt(word, ctx), word)
        self.assertTrue(ladder._echo_exempt("{0}%", ctx))

    def test_short_word_in_german_is_asked_twice(self):
        """"Add" returned identical twice in a Latin locale: two asks, then accepted."""
        for word in ("Add", "Yes"):
            result, backend = run(["echo"], word, locale="de")
            self.assertEqual((result.status, result.attempts, len(backend.calls)), (eb.OK, 2, 2), word)
            self.assertEqual(result.meta.get("echo_accepted"), "1")

    def test_short_word_in_a_non_latin_locale_parks(self):
        """"Add" and "Yes" must be written in Russian script: parked, not passed through."""
        for word in ("Add", "Yes"):
            result, _ = run(["echo"], word, locale="ru")
            self.assertEqual(result.status, eb.PARKED, word)

    def test_english_sentence_in_a_non_latin_language_parks(self):
        """A sentence kept in English for Russian is untranslated."""
        result, _ = run(["echo"], "Delete these files now", locale="ru")
        self.assertEqual((result.status, result.reason), (eb.PARKED, eb.REASON_FORMAT))
        self.assertIn(builder.ENGLISH_COPY, result.meta.get("problems", ""))

    def test_single_word_in_a_non_latin_language_parks(self):
        """Even one word must be written in the language's own script."""
        result, _ = run(["echo"], "Standard", locale="ru")
        self.assertEqual(result.status, eb.PARKED)

    def test_long_phrase_in_a_latin_language_parks(self):
        """Three words or more are a sentence: the two-ask rule does not apply."""
        result, _ = run(["echo"], "Delete these files", locale="de")
        self.assertEqual((result.status, result.reason), (eb.PARKED, eb.REASON_FORMAT))
        self.assertIn(builder.ENGLISH_COPY, result.meta.get("problems", ""))

    def test_existing_translation_is_never_replaced_by_an_echo(self):
        """Without echo_twice (the file holds a translation) the same two answers park."""
        result, _ = run(["echo"], "Standard", echo_twice=False)
        self.assertEqual(result.status, eb.PARKED)

    def test_parity_failure_still_parks(self):
        """A dropped placeholder is a genuine failure, not an echo."""
        result, _ = run(["drop"], "Delete {count} files from {folder}")
        self.assertEqual(result.status, eb.PARKED)
        self.assertIsNone(result.value)

    def test_format_park_names_its_problem(self):
        """An unreadable answer parks as 'format' and carries the problem codes."""
        result, _ = run(["empty"], "Standard")
        self.assertEqual((result.status, result.reason), (eb.PARKED, eb.REASON_FORMAT))
        self.assertTrue(result.meta.get("problems"))

    def test_park_row_keeps_the_problems(self):
        """The park record written for a format park holds the problem text."""
        with tempfile.TemporaryDirectory() as tmp:
            lot = ParkingLot.for_project(Path(tmp))
            record = lot.park(StringId("a.json", "k", "bg"), "x", eb.REASON_FORMAT, [], attempts=2, model="m:1",
                              prompt_version="1", run_id="r", problems="format_json,english_copy")
            self.assertEqual(record["problems"], "format_json,english_copy")
            plain = lot.park(StringId("a.json", "k2", "bg"), "x", eb.REASON_FORMAT, [], attempts=2, model="m:1",
                             prompt_version="1", run_id="r")
            self.assertNotIn("problems", plain)


class EchoUnitSymbolTests(unittest.TestCase):
    """Placeholders plus unit symbols: identical is right, and the ladder and the write gate agree."""

    TEXTS = ("{count} ms", "{used} GB / {total} GB", "{n} km", "{size} MB/s", "%d ms")

    def test_unit_texts_are_exempt_and_the_gate_agrees(self):
        """Why: a lone "ms" or two unit runs parked a correct answer, in non-Latin languages on every run."""
        ctx = ValidateContext(locale="ru", profile="generic")
        for text in self.TEXTS:
            self.assertTrue(ladder._echo_exempt(text, ctx), text)
            self.assertFalse(has_words(text, "generic"), text)

    def test_unit_text_end_to_end_in_a_non_latin_locale(self):
        """The whole request ends ok; the model was still free to write the unit in its own script."""
        for text in ("{count} ms", "{used} GB / {total} GB"):
            result, _ = run(["echo"], text, locale="ru")
            self.assertEqual((result.status, result.value), (eb.OK, text), text)

    def test_real_words_beside_units_stay_words(self):
        """A short real word is never swept in with the units."""
        ctx = ValidateContext(locale="ru", profile="generic")
        for text in ("Add", "Yes", "OK to go", "Add {n} GB", "{n} min"):
            self.assertFalse(ladder._echo_exempt(text, ctx), text)
            self.assertTrue(has_words(text, "generic"), text)


class EchoWholeStringTests(unittest.TestCase):
    """The under-three-words rule counts the whole string, not each sentence it is cut into."""

    def test_sentence_of_a_longer_string_is_not_kept_in_english(self):
        """"Try again." is two words, but it is part of a four-word string: its echo must not be accepted."""
        backend = FakeBackend(["echo", "echo", "echo", "echo", "ok"])
        result = LadderEngine(backend, split_chars=5).translate(
            ec.request("Try again. Go back.", "generic", "de", echo_twice=True))
        self.assertEqual(result.status, eb.PARKED)


class EchoStoreTests(unittest.TestCase):
    """The memory of an accepted identical answer."""

    def test_remember_once_and_match_exact_english(self):
        """Recorded once per string and English text; another English text is a new question."""
        with tempfile.TemporaryDirectory() as tmp:
            store = EchoStore.for_project(Path(tmp))
            sid = StringId("a.json", "k", "de")
            self.assertFalse(store.accepted(sid, "Standard"))
            self.assertTrue(store.remember(sid, "Standard"))
            self.assertFalse(store.remember(sid, "Standard"))
            self.assertTrue(store.accepted(sid, "Standard"))
            self.assertFalse(store.accepted(sid, "Standard Plus"))
            self.assertFalse(store.accepted(StringId("a.json", "other", "de"), "Standard"))

    def test_provisional_acceptance_is_not_saved_until_promoted(self):
        """A string the gate holds leaves no echo: discard drops it; promote (gate passed) saves it."""
        with tempfile.TemporaryDirectory() as tmp:
            store = EchoStore.for_project(Path(tmp))
            held, passed = StringId("a.json", "held", "de"), StringId("a.json", "ok", "de")
            store.provisional(held, "Add")
            store.provisional(passed, "Add")
            # The gate sees both while it judges them.
            self.assertTrue(store.accepted(held, "Add"))
            store.discard(held, "Add")
            self.assertTrue(store.promote(passed, "Add"))
            self.assertFalse(store.accepted(held, "Add"))
            self.assertFalse(store.path.exists() and "held" in store.path.read_text(encoding="utf-8"))
            self.assertTrue(store.accepted(passed, "Add"))

    def test_store_reads_the_file_once_for_many_lookups(self):
        """N lookups through for_project parse the file once, not once per string."""
        from unittest import mock
        from hub.memory import _jsonl
        with tempfile.TemporaryDirectory() as tmp:
            EchoStore.for_project(Path(tmp)).remember(StringId("a.json", "k", "de"), "Standard")
            with mock.patch.object(_jsonl, "_read_bytes", wraps=_jsonl._read_bytes) as read:
                for n in range(25):
                    EchoStore.for_project(Path(tmp)).accepted(StringId("a.json", f"k{n}", "de"), "Standard")
            self.assertEqual(read.call_count, 1)


if __name__ == "__main__":
    unittest.main()
