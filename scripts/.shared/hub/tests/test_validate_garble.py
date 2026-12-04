"""Tests for hub/validate/garble.py: the checks ported from the contacts value gate.

Why: each check came from a real garble pattern in the contacts catalogs, and
each has a near miss that is real text (a list "A, A", an en-GB sentence that
opens like a chat reply, a name glossed in brackets). One positive and the
near misses per check keep both sides pinned, and the severities are pinned so
a soft check can never start blocking writes.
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

from hub.health import kinds  # noqa: E402
from hub.validate import ValidateContext, is_hard_clean, validate  # noqa: E402

# The ids this module owns; other checks' findings are ignored by the helper below.
GARBLE = ("encoding.mojibake", "leak.commentary", "leak.code", "loop.doubled", "label.sentence",
          "label.alternatives", "english.bracketed", "english.word_kept")


def found(english, value, locale="de", profile="generic", **ctx):
    """The garble check ids validate() reports for one value."""
    return [f.check_id for f in validate(english, value, ValidateContext(locale, profile, **ctx))
            if f.check_id in GARBLE]


class MojibakeTests(unittest.TestCase):
    """encoding.mojibake (hard)."""

    def test_positive(self):
        """UTF-8 read as Latin-1: "é" became "Ã©"; the value may not be written."""
        self.assertEqual(found("Coffee", "CafÃ©", "fr"), ["encoding.mojibake"])
        self.assertFalse(is_hard_clean(validate("Coffee", "CafÃ©", ValidateContext("fr", "generic"))))

    def test_negative(self):
        """Real accented text, and English that carries the same pair as a sample."""
        self.assertEqual(found("Coffee", "Café", "fr"), [])
        self.assertEqual(found("Shows as Ã© when broken", "Affiché Ã© si cassé", "fr"), [])


class CommentaryTests(unittest.TestCase):
    """leak.commentary (hard)."""

    def test_positive(self):
        """Markdown bold and a chat opening the English lacks."""
        self.assertEqual(found("Save", "**Traduction :** Enregistrer", "fr"), ["leak.commentary"])
        self.assertEqual(found("Save", "Here is the translation: Speichern"), ["leak.commentary"])

    def test_negative(self):
        """An en-GB value that opens like the English does is the text itself."""
        self.assertEqual(found("The correct password is needed", "The correct password is needed", "en-GB"), [])


class CodeTests(unittest.TestCase):
    """leak.code (hard)."""

    def test_positive(self):
        """Invented C++ and a merged code fragment."""
        self.assertEqual(found("Contacts", "std::Kontakte"), ["leak.code"])
        self.assertEqual(found("Open", "Öffnen}/>"), ["leak.code"])

    def test_negative(self):
        """English about code keeps its code word."""
        self.assertEqual(found("Returns nullptr", "Gibt nullptr zurück"), [])


class DoubledTests(unittest.TestCase):
    """loop.doubled (soft)."""

    def test_positive(self):
        """One phrase said twice, and a doubled neighbor word; soft, so the value may be written."""
        self.assertEqual(found("Groups", "گروپس گروپس", "ur"), ["loop.doubled"])
        self.assertEqual(found("Add a new contact now", "Neuen Kontakt Kontakt jetzt hinzufügen"), ["loop.doubled"])
        self.assertTrue(is_hard_clean(validate("Groups", "گروپس گروپس", ValidateContext("ur", "generic"))))

    def test_negative(self):
        """Equal neighbors split by a comma, English that repeats itself, and a three-times loop (loop.repeat's)."""
        self.assertEqual(found("Copy the text, then paste the text there", "Text kopieren, kopieren und dann einfügen"), [])
        self.assertEqual(found("Go go", "Los los"), [])
        self.assertEqual(found("Line", "Linea Linea Linea Linea", "it"), [])


class LabelSentenceTests(unittest.TestCase):
    """label.sentence (soft)."""

    def test_positive(self):
        """A two-word name answered with a sentence ending in a period."""
        self.assertEqual(found("Contact list", "Dies ist die Liste aller Kontakte."), ["label.sentence"])

    def test_negative(self):
        """A short value with a period, English that is a sentence, and Urdu, where the period is not evidence."""
        self.assertEqual(found("Contact list", "Kontaktliste."), [])
        self.assertEqual(found("Pick one.", "Wählen Sie bitte einen Kontakt aus."), [])
        self.assertEqual(found("Contact list", "یہ تمام رابطوں کی فہرست ہے۔", "ur"), [])


class LabelAlternativesTests(unittest.TestCase):
    """label.alternatives (soft)."""

    def test_positive(self):
        """Two answers joined by a comma for a one-word label."""
        self.assertEqual(found("Save", "Speichern, Sichern"), ["label.alternatives"])

    def test_negative(self):
        """A sentence's comma is grammar; an English comma is kept."""
        self.assertEqual(found("If saved, it stays.", "Wenn gespeichert, bleibt es."), [])
        self.assertEqual(found("Name, email", "Name, E-Mail"), [])


class BracketedTests(unittest.TestCase):
    """english.bracketed (soft)."""

    def test_positive(self):
        """English kept in brackets inside an Arabic value."""
        self.assertEqual(found("Activity", "نشاط (Activity)", "ar"), ["english.bracketed"])

    def test_negative(self):
        """A proper name glossed in brackets, a Latin value, and Japanese with a Latin gloss."""
        self.assertEqual(found("Charles Bridge", "جسر تشارلز (Charles Bridge)", "ar"), [])
        self.assertEqual(found("Activity", "Aktivität (Activity)"), [])
        self.assertEqual(found("Activity", "アクティビティ (Activity)", "ja"), [])


class WordKeptTests(unittest.TestCase):
    """english.word_kept (soft)."""

    def test_positive(self):
        """A one-word English label left beside the Arabic translation."""
        self.assertEqual(found("Activity", "نشاط Activity", "ar"), ["english.word_kept"])

    def test_negative(self):
        """An acronym, a project term, a Latin-script language, and English only in brackets."""
        self.assertEqual(found("SIM", "بطاقة SIM", "ar"), [])
        self.assertEqual(found("Saropa", "تطبيق Saropa", "ar", dnt_terms=("Saropa",)), [])
        self.assertEqual(found("Activity", "Activity Aktivität"), [])
        self.assertEqual(found("Activity", "نشاط (Activity)", "ar"), ["english.bracketed"])


class KindTests(unittest.TestCase):
    """Each new check lands in the Problems kind of its kin."""

    def test_kinds(self):
        """Damage is garbage; English kept in the value is english_left."""
        for cid in ("encoding.mojibake", "leak.commentary", "leak.code", "loop.doubled", "label.sentence",
                    "label.alternatives"):
            self.assertEqual(kinds.kind_of(cid, None), kinds.GARBAGE, cid)
        for cid in ("english.bracketed", "english.word_kept"):
            self.assertEqual(kinds.kind_of(cid, None), kinds.ENGLISH, cid)


if __name__ == "__main__":
    unittest.main()
