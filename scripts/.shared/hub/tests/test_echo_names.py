"""Echoed capital-city and landmark names (changelog_missed_duties A1, C4).

Why: a landmark such as "Wat Arun" or "Anibare Bay" is the same name in French or Polish, so an engine
that returns it unchanged is right; without a rule every landmark parked as an English copy on every run.
The rule is per key class and per language script: country names, capital-city screen labels and
Title Case labels ("Save") are never accepted, non-Latin languages still reject an echo, and an upgrade
never replaces an existing translation with an echoed name (contacts 11-25, 11-27).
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
from hub.project_config import schema as pc  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.validate import passthrough as pt  # noqa: E402


def config(**extra) -> pc.ProjectConfig:
    """A minimal parsed config with *extra* top-level keys."""
    data = {"schema": pc.SCHEMA, "locales": ["fr", "ja"],
            "resources": [{"name": "app", "adapter": "arb", "source": "en.arb", "pattern": "{file_tag}.arb"}]}
    data.update(extra)
    return pc.parse(data, "x")


class KeyClassTableTests(unittest.TestCase):
    """echo_ok decides by key class and language script."""

    # (key, locale, expected): the class table the contacts tests (11-25, 11-27) describe.
    CASES = (
        ("capitalCityLandmarkFR3", "fr", True),        # a landmark of a capital, Latin language
        ("capitalCityLandmarkVU12", "pl", True),
        ("capitalCityLandmarkTH1", "pt-BR", True),     # a region variety of a Latin language
        ("capitalCityLandmarkTH1", "fil", True),
        ("capitalCityFR", "de", True),                 # the capital's own name
        ("capitalCityLandmarkFR3", "ja", False),       # non-Latin languages still reject an echo
        ("capitalCityLandmarkFR3", "he", False),
        ("capitalCityLandmarkFR3", "ru", False),
        ("capitalCityLandmarkFR3", "sr", False),       # Serbian is checked as Cyrillic
        ("capitalCityLandmarkFR3", "zh-TW", False),
        ("capitalCityLandmarkFR3", "xx", False),       # an unknown language is not judged Latin
        ("countryNameFR", "fr", False),                # country names are exonyms per language
        ("capitalCityLabelClimate", "fr", False),      # a capital-city screen label
        ("capitalCityLandmarkFR", "fr", False),        # no landmark number: not the class
        ("actionSave", "fr", False),                   # a Title Case label
        ("save", "fr", False),
    )

    def test_key_classes(self):
        """Every row of the table, by key and locale."""
        for key, locale, expected in self.CASES:
            with self.subTest(key=key, locale=locale):
                self.assertEqual(pt.echo_ok(key, locale), expected)

    def test_name_shape_is_required_when_english_is_given(self):
        """A key of the class still needs a name-shaped English: a sentence is not a name."""
        self.assertTrue(pt.echo_ok("capitalCityLandmarkFR3", "fr", "Port Vila Market"))
        self.assertTrue(pt.echo_ok("capitalCityLandmarkFR3", "fr", "Wat Arun"))
        self.assertTrue(pt.echo_ok("capitalCityLandmarkFR3", "fr", "Anibare Bay"))
        self.assertFalse(pt.echo_ok("capitalCityLandmarkFR3", "fr", "Visit the old town on a Sunday morning"))
        self.assertFalse(pt.echo_ok("capitalCityLandmarkFR3", "fr", "{city} Bay"))

    def test_name_shape_examples(self):
        """Title Case alone is shape evidence only; the key gate does the rest."""
        for name in ("Wat Arun", "Port-au-Prince", "Khan el-Khalili", "Terminal 3 Hall"):
            self.assertTrue(pt.is_name_shaped(name), name)
        for text in ("Save the file", "one two three four five six", "", "3D View"):
            self.assertFalse(pt.is_name_shaped(text), text)

    def test_own_pattern_list_replaces_the_default(self):
        """A project's own class list is honored (the documented default is only a default)."""
        self.assertTrue(pt.echo_ok("museumName1", "fr", patterns=(r"museumName\d+",)))
        self.assertFalse(pt.echo_ok("capitalCityFR", "fr", patterns=(r"museumName\d+",)))


class ConfigAndRunTests(unittest.TestCase):
    """The class rule reaches the config answer, the run request and the ladder."""

    def test_config_identical_ok_covers_the_class(self):
        """identical_ok is True for a landmark key in a Latin language, False in Japanese; listed keys keep working."""
        cfg = config(identical_allowed=[{"key": "brandName"}])
        self.assertTrue(cfg.identical_ok("app", "capitalCityLandmarkFR3", "fr"))
        self.assertFalse(cfg.identical_ok("app", "capitalCityLandmarkFR3", "ja"))
        self.assertTrue(cfg.identical_ok("app", "brandName", "ja"))
        self.assertFalse(cfg.identical_listed("app", "capitalCityLandmarkFR3", "fr"))
        self.assertTrue(cfg.identical_listed("app", "brandName", "ja"))

    def test_upgrade_never_overwrites_a_translation_with_an_echo(self):
        """An existing translation turns the class acceptance off for the request; a missing text keeps it."""
        cfg = config(identical_allowed=[{"key": "brandName"}])
        key = "capitalCityLandmarkFR3"
        # No value yet: the echo may be accepted.
        self.assertTrue(runner.echo_identical_ok(cfg, "app", key, "fr", "Wat Arun", None))
        # An existing translation: the echo is refused so the better text stays.
        self.assertFalse(runner.echo_identical_ok(cfg, "app", key, "fr", "Wat Arun", "Wat Arun (temple)"))
        # The text on disk is itself the English: nothing to protect.
        self.assertTrue(runner.echo_identical_ok(cfg, "app", key, "fr", "Wat Arun", "Wat Arun"))
        # A listed key is the owner's decision, whatever is on disk.
        self.assertTrue(runner.echo_identical_ok(cfg, "app", "brandName", "fr", "Saropa", "Saropa Pro"))
        # Never in a non-Latin language.
        self.assertFalse(runner.echo_identical_ok(cfg, "app", key, "ja", "Wat Arun", None))

    def test_ladder_accepts_the_echo_only_when_allowed(self):
        """The model returns the name unchanged: ok with identical_ok, an English-copy park without."""
        for allowed, status in ((True, eb.OK), (False, eb.PARKED)):
            with self.subTest(identical_ok=allowed):
                backend = FakeBackend(["echo"])
                req = ec.request("Wat Arun", "generic", "fr", identical_ok=allowed)
                result = LadderEngine(backend).translate(req)
                self.assertEqual(result.status, status)
                if allowed:
                    self.assertEqual(result.value, "Wat Arun")


if __name__ == "__main__":
    unittest.main()
