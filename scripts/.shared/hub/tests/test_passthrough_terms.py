"""Texts the engine never sees and keeps as written (changelog_missed_duties A2, A3, C5, C6).

Why (contacts 11-23, 11-25): an acronym, code or measurement ("UAE", "HVAC", "A2", "111 m") reads the
same in every language, so sending it only gets an echo that parked as an English copy on every run. A
name initial ("A." in "A. E. Waite") must stay with the name, or the splitter sends "A." alone and the
model echoes or invents text. Bare grammar fragments (article keys "an"/"a ", the "at" joiner) are never
sent; an empty value is done in ja/zh/ko, and every other language writes them by hand.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
import engine_cases as ec  # noqa: E402
from hub.adapters import base as adapter_base  # noqa: E402
from hub.audit import levels  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.project_config import schema as pc  # noqa: E402
from hub.prompts import units  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.validate import ValidateContext, validate  # noqa: E402
from hub.validate import passthrough as pt  # noqa: E402
from hub.validate.format import has_words  # noqa: E402


def config() -> pc.ProjectConfig:
    """A minimal parsed config."""
    return pc.parse({"schema": pc.SCHEMA, "locales": ["fr", "ja"],
                     "resources": [{"name": "app", "adapter": "arb", "source": "en.arb",
                                    "pattern": "{file_tag}.arb"}]}, "x")


def ids(english: str, value: str, locale: str = "de") -> list[str]:
    """Check ids of every finding for one value."""
    return [f.check_id for f in validate(english, value, ValidateContext(locale, "generic"))]


class InvariantTermTests(unittest.TestCase):
    """C6: source-class table for acronyms, codes and measurements."""

    def test_invariant_terms(self):
        """The shapes contacts names, plus URLs, hashtags and numbers."""
        for text in ("UAE", "HVAC", "A2", "111 m", "5 km", "20%", "#saropaapp", "https://example.com/a", "2026", "H2O"):
            with self.subTest(text=text):
                self.assertTrue(pt.is_invariant_term(text))

    def test_words_are_not_invariant(self):
        """Ordinary words, UI words in capitals, sentences, placeholders and over-long capitals are translated."""
        for text in ("Save", "OK", "NEW", "AM", "Hello world", "{n} km", "A", "", "TOOLONGCAPS", "UAE visa"):
            with self.subTest(text=text):
                self.assertFalse(pt.is_invariant_term(text))


class SendDecisionTests(unittest.TestCase):
    """The run never sends an invariant term; the result is written by code with rule provenance."""

    def test_unit_needs_no_model(self):
        """needs_model is False for the invariant tokens, True for words and for two-word text."""
        for english, expected in (("UAE", False), ("111 m", False), ("A2 {n}", False), ("{n} - {m}", False),
                                  ("Save", True), ("UAE visa", True), ("OK", True)):
            with self.subTest(english=english):
                level = units.plan(parse(english, "generic"), "de")
                self.assertEqual(level.unit.needs_model, expected)

    def test_has_words_matches(self):
        """The English-copy rule agrees: nothing to translate means a copy is right."""
        self.assertFalse(has_words("HVAC", "generic"))
        self.assertTrue(has_words("Save", "generic"))

    def test_ladder_writes_it_without_calling_the_model(self):
        """No call, zero attempts, ok, the English as the value (UAE, HVAC, A2, 111 m)."""
        for english in ("UAE", "HVAC", "A2", "111 m", "A2 {n}"):
            with self.subTest(english=english):
                backend = FakeBackend(["echo"])
                result = LadderEngine(backend).translate(ec.request(english, "generic", "fr"))
                self.assertEqual((result.status, result.value, result.attempts), (eb.OK, english, 0))
                self.assertEqual(backend.calls, [])

    def test_validators_accept_the_identical_value(self):
        """No english.leftover (or any finding) for the identical value of an invariant term."""
        for english in ("UAE", "HVAC", "A2", "111 m"):
            with self.subTest(english=english):
                self.assertEqual(ids(english, english), [])

    def test_passthrough_provenance(self):
        """A zero-attempt ok result is a rule value; a model answer and a memory hit keep the model's."""
        ok0 = eb.TranslateResult("UAE", [], 0, eb.OK, None, {}, 1, {})
        self.assertEqual((runner.provenance_of(ok0, "m", None).tier, runner.provenance_of(ok0, "m", None).engine),
                         ("rule", runner.PASSTHROUGH_ENGINE))
        self.assertIsNone(runner.provenance_of(ok0, "m", None).model)
        asked = eb.TranslateResult("x", [], 1, eb.OK, None, {}, 1, {})
        self.assertEqual(runner.provenance_of(asked, "m", None).tier, "local_model")
        memory = eb.TranslateResult("x", [], 0, eb.OK, None, {}, 1, {"tm_model": "older"})
        self.assertEqual(runner.provenance_of(memory, "m", None).tier, "local_model")


class NameInitialTests(unittest.TestCase):
    """A3: a lone initial stays with its name."""

    @staticmethod
    def sentences(english: str) -> list[str] | None:
        """The text of each sentence the splitter makes, or None when it makes no split."""
        unit = units.plan(parse(english, "generic"), "de").unit
        split = units.split_sentences(unit)
        return None if split is None else ["".join(i.text for i in part) for part in split.parts]

    def test_initials_stay_attached(self):
        """"A. E. Waite" is one name in one sentence; the real sentence break still splits."""
        text = "Classic deck by A. E. Waite, illustrated by Pamela Colman Smith. A second sentence follows here."
        self.assertEqual(self.sentences(text), ["Classic deck by A. E. Waite, illustrated by Pamela Colman Smith.",
                                                "A second sentence follows here."])

    def test_trailing_initial_before_surname(self):
        """"Mary K. Greer" is not cut after "K."."""
        self.assertIsNone(self.sentences("Written by Mary K. Greer, a tarot author."))

    def test_initial_after_a_real_sentence(self):
        """An initial opening the second sentence stays with its surname."""
        self.assertEqual(self.sentences("It is old. A. E. Waite drew it."), ["It is old.", "A. E. Waite drew it."])

    def test_lone_initial_predicate(self):
        """The predicate sees a lone capital plus period, not U.S. or a word."""
        for text in ("A.", "Mary K.", "by (A."):
            self.assertTrue(pt.ends_with_initial(text), text)
        for text in ("the U.S.", "Mr.", "Done."):
            self.assertFalse(pt.ends_with_initial(text), text)


class GrammarFragmentTests(unittest.TestCase):
    """A2/C5: article and joiner keys."""

    def test_fragment_keys(self):
        """Article keys by name and value, joiner keys by name; real phrases are not fragments."""
        for key, english in (("coachLevelXArticle", "an"), ("aArticle", "a "), ("bArticle", ""),
                             ("narrativeJoiner", " at "), ("listJoinerPair", " and ")):
            with self.subTest(key=key):
                self.assertTrue(pt.is_grammar_fragment(key, english))
        for key, english in (("entityNewsArticle", "News Article"), ("phraseContactArticle", "a Contact"),
                             ("macMenuGo", "Go"), (None, "an")):
            with self.subTest(key=key):
                self.assertFalse(pt.is_grammar_fragment(key, english))

    def test_empty_value_is_done_in_cjk_only(self):
        """An empty article value is done in ja/zh/ko and still a gap in fr; a word joiner is a gap in CJK too."""
        for locale in ("ja", "zh", "zh-TW", "ko"):
            self.assertTrue(pt.fragment_done(locale, "coachLevelXArticle", "an", ""), locale)
        self.assertFalse(pt.fragment_done("fr", "coachLevelXArticle", "an", ""))
        self.assertFalse(pt.fragment_done("ja", "narrativeListJoiner", ", ", ""))
        self.assertTrue(pt.fragment_done("ja", "narrativeSentenceJoiner", " ", ""))
        self.assertTrue(pt.fragment_done("fr", "narrativeSentenceJoiner", " ", " "))
        self.assertTrue(pt.fragment_done("fr", "emptyArticle", "", ""))
        self.assertFalse(pt.fragment_done("ja", "coachLevelXArticle", "an", None))
        self.assertFalse(pt.fragment_done("ja", "macMenuGo", "Go", ""))

    def test_run_never_sends_a_fragment(self):
        """The run's skip reason names it; an ordinary key and a real phrase are still sent."""
        cfg = config()
        for key, english, expected in (("coachLevelXArticle", "an", "grammar_fragment"),
                                       ("narrativeJoiner", " at ", "grammar_fragment"),
                                       ("entityNewsArticle", "News Article", None), ("macMenuGo", "Go", None)):
            with self.subTest(key=key):
                row = SimpleNamespace(level="missing", locale="fr", resource_name="app", key=key, english=english)
                self.assertEqual(runner._skip_reason(row, {"missing"}, set(), cfg), expected)

    def test_audit_counts_empty_cjk_article_as_translated(self):
        """audit.levels: an empty article in ja is translated, in fr it is a failed (empty) value."""
        resource = SimpleNamespace(name="app", profile="generic")
        for locale, level in (("ja", "translated"), ("fr", "failed")):
            with self.subTest(locale=locale):
                ref = SimpleNamespace(path=f"{locale}.arb", locale=locale)
                entry = adapter_base.Entry("coachLevelXArticle", "an", "", "generic", {})
                row = levels._row(config(), resource, ref, entry, {})
                self.assertEqual(row.level, level)


if __name__ == "__main__":
    unittest.main()
