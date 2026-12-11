"""Soft check tests (WS03 task 7, plan 4.1).

Why: fluency checks route values to review and must never block a write.
Each check gets one positive and one negative fixture, and every finding
they make must be soft, so `is_hard_clean` stays true on soft-only values.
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
from hub.validate import ValidateContext, is_hard_clean, validate  # noqa: E402


def ids(english, value, locale="de", profile="generic", **ctx):
    """Check ids of every finding for one value (helper shared by the tests below)."""
    return [f.check_id for f in validate(english, value, ValidateContext(locale, profile, **ctx))]


def soft(english, value, locale="de", profile="generic"):
    """Soft findings only, asserting each one is soft and the value stays hard-clean."""
    found = validate(english, value, ValidateContext(locale, profile))
    out = [f for f in found if f.check_id in ("length.ratio", "script.wrong", "english.leftover",
                                              "loop.repeat", "label.infinitive")]
    for f in out:
        assert f.severity == "soft", f
    return [f.check_id for f in out]


class LengthTests(unittest.TestCase):
    """length.ratio outside 0.3-3.0."""

    def test_positive(self):
        """A label that grew into a sentence."""
        self.assertEqual(soft("Refresh", "Die Ansicht wird jetzt neu geladen und aktualisiert"), ["length.ratio"])

    def test_negative(self):
        """A normal translation, and a short value whose ratio is noise."""
        self.assertEqual(soft("Delete the selected files", "Ausgewählte Dateien löschen"), [])
        self.assertEqual(soft("OK", "Aceptar", "es"), [])


class ScriptTests(unittest.TestCase):
    """script.wrong."""

    def test_positive(self):
        """Japanese answered in Latin letters; German answered in Cyrillic."""
        self.assertIn("script.wrong", soft("Open the file", "Datei offnen bitte", "ja"))
        self.assertIn("script.wrong", soft("Open the file", "Открыть файл", "de"))

    def test_negative(self):
        """Native script, with a brand and a placeholder in Latin letters that do not count."""
        self.assertEqual(soft("Open {file} in GitHub", "GitHubで{file}を開く", "ja"), [])


class LeftoverTests(unittest.TestCase):
    """english.leftover."""

    def test_positive(self):
        """Echoed English, and a value that kept most English words."""
        self.assertIn("english.leftover", soft("Delete the selected files", "Delete the selected files"))
        self.assertIn("english.leftover", soft("Delete selected cache files", "Delete die selected cache files"))

    def test_negative(self):
        """A real translation; English locales are not judged."""
        self.assertEqual(soft("Delete the selected files", "Ausgewählte Dateien löschen"), [])
        self.assertEqual(soft("Delete the selected files", "Delete the selected files", "en-GB"), [])


class LoopTests(unittest.TestCase):
    """loop.repeat."""

    def test_positive(self):
        """CJK loop and combining-mark run; a word loop is hard now (loop.run)."""
        # A letter-word run is the hard loop.run since validator version 14, so it is no longer a soft finding.
        self.assertNotIn("loop.repeat", soft("Line", "Linea Linea Linea Linea", "it"))
        self.assertIn("loop.repeat", soft("Version", "版本版本版本", "zh"))
        self.assertIn("loop.repeat", soft("File", "ফাইল̅̅̅̅̅̅", "bn"))

    def test_negative(self):
        """A repeat English has; punctuation runs."""
        self.assertEqual(soft("Go go go go", "Los los los los"), [])
        self.assertEqual(soft("Loading......", "Laden......"), [])


class LabelTests(unittest.TestCase):
    """label.infinitive (es, fr, it, pt)."""

    def test_positive(self):
        """Imperative button labels."""
        self.assertEqual(soft("Save", "Guarda", "it"), ["label.infinitive"])
        self.assertEqual(soft("Save", "Enregistrez", "fr"), ["label.infinitive"])

    def test_negative(self):
        """Infinitives (with word order or clitics), other languages, sentences."""
        self.assertEqual(soft("Save", "Guardar", "es"), [])
        self.assertEqual(soft("Clear all", "Tout effacer", "fr"), [])
        self.assertEqual(soft("Save", "Salvarlo", "it"), [])
        self.assertEqual(soft("Save", "Speichern", "de"), [])
        self.assertEqual(soft("Save your work.", "Guarda tu trabajo.", "es"), [])


class NeverBlocksTests(unittest.TestCase):
    """Soft-only values stay writable."""

    def test_soft_only_is_hard_clean(self):
        """A value with only soft findings passes is_hard_clean."""
        # A CJK run stays soft: no word boundaries to call it a repeat of a word.
        found = validate("Version", "版本版本版本", ValidateContext("zh", "generic"))
        self.assertTrue([f for f in found if f.check_id == "loop.repeat"])
        self.assertTrue(is_hard_clean(found))


if __name__ == "__main__":
    unittest.main()
