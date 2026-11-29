"""Leak and do-not-translate tests (WS03 task 6, plan 3.10 and 3.8).

Why: prompt wording and its back-translations shipped in committed values
(plan 3.12: 厳格なルール, 엄격한 규칙), think blocks leak from chat models,
and translated brand names are a count difference only a term count sees.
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


class PromptLeakTests(unittest.TestCase):
    """leak.prompt."""

    def test_back_translations(self):
        """The plan's phrases in Japanese, Korean and English, any case."""
        for value in ("厳格なルール：A", "엄격한 규칙: A", "STRICT RULES: A", "Return only the translation. A"):
            with self.subTest(value=value):
                self.assertIn("leak.prompt", ids("A", value))

    def test_phrase_in_english_passes(self):
        """A UI string that really says it is not a leak."""
        self.assertNotIn("leak.prompt", ids("Strict rules", "Strict rules"))


class ThinkTokenTests(unittest.TestCase):
    """leak.think_token."""

    def test_tokens(self):
        """Think blocks and chat-template tokens."""
        for value in ("<think>x</think>Ja", "Ja<|im_end|>", "<|endoftext|>Ja", "[INST] Ja", "Ja /no_think"):
            with self.subTest(value=value):
                self.assertIn("leak.think_token", ids("Yes", value))

    def test_clean(self):
        """No token: no finding."""
        self.assertEqual(ids("Yes", "Ja"), [])


class DntTests(unittest.TestCase):
    """dnt.count: shared list plus project terms, Latin script, exact count."""

    def test_shared_term_translated(self):
        """A shared-list brand transliterated is a count drop."""
        self.assertIn("dnt.count", ids("Open GitHub", "ギットハブを開く", locale="ja"))

    def test_shared_term_kept_with_particle(self):
        """A Japanese particle glued to the brand still counts (mark-aware boundary)."""
        self.assertEqual(ids("Open GitHub", "GitHubを開く", locale="ja"), [])

    def test_project_term(self):
        """Project dnt_terms count like shared ones."""
        self.assertIn("dnt.count", ids("Run Kykto now", "Jetzt ausführen", dnt_terms=("Kykto",)))
        self.assertEqual(ids("Run Kykto now", "Kykto jetzt ausführen", dnt_terms=("Kykto",)), [])

    def test_added_term(self):
        """A brand English lacks is a count difference too."""
        self.assertIn("dnt.count", ids("Open settings", "Google-Einstellungen öffnen"))


class KnownBadTests(unittest.TestCase):
    """known_bad: a rejected value seen again."""

    def test_known_bad(self):
        """Exact value on the list; any other value passes."""
        self.assertEqual(ids("Gate passing", "Tor vorbei", known_bad_values=["Tor vorbei"]), ["known_bad"])
        self.assertEqual(ids("Gate passing", "Tor vorbei!", known_bad_values=["Tor vorbei"]), [])


class EmptyAndBraceTests(unittest.TestCase):
    """empty and brace.imbalance."""

    def test_empty(self):
        """Empty or whitespace value: only the empty finding."""
        self.assertEqual(ids("Save {x}", "  "), ["empty"])
        self.assertEqual(ids("", ""), [])

    def test_braces(self):
        """A stray brace in a non-ICU format; English imbalance sets the baseline."""
        self.assertIn("brace.imbalance", ids("Open {file}", "{file} öffnen }"))
        self.assertNotIn("brace.imbalance", ids("Use { to start", "Mit { beginnen"))


if __name__ == "__main__":
    unittest.main()
