"""Rule-made variant files: what counts as their work, the automatic run, and the doubled-item fix."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

# The isolation module first: a temp cache and no owner go-ahead, before any hub import.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED))
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

from hub.cli import run, variants
from hub.project_config import EnglishVariants
from hub.variants import coverage, english


class _Entry:
    """One English text as an adapter gives it."""

    def __init__(self, key: str, text: str) -> None:
        self.key, self.english, self.profile = key, text, "generic"


class _Config:
    """The few settings the coverage rules read."""

    def __init__(self, enabled: bool = True) -> None:
        self.english_variants = EnglishVariants(enabled=enabled)
        self.dnt_terms: tuple = ()
        self.name = "app"
        self.varieties: dict = {}
        self.resources: tuple = ()


class _Resource:
    """A resource listing its languages."""

    name, profile = "app", None

    def __init__(self, *locales: str) -> None:
        self.locales = locales


class CoverageTests(unittest.TestCase):
    """What a rule-made file still owes."""

    def test_only_a_changed_spelling_is_pending(self):
        """A text the rules would not change needs no value, so it is not work of any kind."""
        config, res = _Config(), _Resource("en-GB")
        self.assertTrue(coverage.english_pending(config, res, "en-GB", _Entry("a", "Color"), {}))
        self.assertFalse(coverage.english_pending(config, res, "en-GB", _Entry("b", "Save"), {}))

    def test_variants_are_rules_or_model(self):
        """A rules tag is skipped by every model run; a variant with no rules in force says it is a model's."""
        config = _Config()
        config.resources = (_Resource("de", "de-CH", "en-GB"),)
        self.assertEqual(coverage.made_by(config, "en-GB"), coverage.BY_RULES)
        self.assertEqual(coverage.made_by(config, "de-CH"), coverage.BY_MODEL)
        self.assertIsNone(coverage.made_by(config, "de"))
        self.assertEqual(coverage.engine_skipped(config), frozenset({("app", "en-GB")}))
        off = _Config(enabled=False)
        off.resources = config.resources
        self.assertEqual(coverage.made_by(off, "en-GB"), coverage.BY_MODEL)

    def test_listed_spellings_are_not_doubled(self):
        """A search list naming both spellings stays as written."""
        # The regional spelling is taken from the rules, so this file holds US spelling only.
        other = english.respell("neighbor", "en-GB")
        self.assertNotEqual(other, "neighbor")
        both = f"neighbor, {other}"
        self.assertEqual(english.respell(both, "en-GB"), both)
        # A list of different words is still respelled.
        self.assertNotEqual(english.respell("color, size", "en-GB"), "color, size")


class RulesAfterTests(unittest.TestCase):
    """Review fix: the cause after a run names the languages the rules wrote, so the commit takes their files."""

    def test_the_cause_names_the_written_languages(self):
        done = {"written": 2, "backup_run": "r-1", "locales": ["en-AU", "en-GB"]}
        plan = SimpleNamespace(project=SimpleNamespace(name="demo"))
        with mock.patch.object(variants, "make_by_rules", return_value=done), \
                mock.patch.object(run.causes, "report") as report:
            run.rules_after(plan, Path("."))
        report.assert_called_once_with("rules_written", written=2, run="r-1", locales="en-AU,en-GB")


if __name__ == "__main__":
    unittest.main()
