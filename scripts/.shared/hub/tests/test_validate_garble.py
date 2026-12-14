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
from hub.validate import HARD_CHECK_VERSIONS, VALIDATOR_VERSION, ValidateContext, is_hard_clean, validate  # noqa: E402

# The ids this module owns; other checks' findings are ignored by the helper below.
GARBLE = ("encoding.mojibake", "leak.commentary", "leak.code", "loop.doubled", "loop.echo", "loop.adjacent", "label.sentence",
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
        # A whole phrase said twice is a word echoed: hard since validator version 14 (loop.echo), not loop.doubled.
        self.assertEqual(found("Groups", "گروپس گروپس", "ur"), ["loop.echo"])
        # An equal neighbor under half the text is hard since validator version 18 (loop.adjacent), not loop.doubled.
        self.assertEqual(found("Add a new contact now", "Neuen Kontakt Kontakt jetzt hinzufügen"), ["loop.adjacent"])
        self.assertFalse(is_hard_clean(validate("Groups", "گروپس گروپس", ValidateContext("ur", "generic"))))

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


class FalsePositiveTests(unittest.TestCase):
    """Real text the checks once flagged on committed catalogs; each stays clean, its garbled twin does not."""

    def test_reduplication_and_idioms(self):
        """Correct doubled words per language; a title-case pair is still a doubled label."""
        self.assertEqual(found("Spare time leans toward music.", "Boş zamanlarda sık sık müzik dinler.", "tr"), [])
        self.assertEqual(found("Invite them to play tennis with you", "Laden Sie sie zum Tennis ein"), [])
        self.assertEqual(found("Open Walkthrough", "Apri la guida passo passo", "it"), [])
        self.assertEqual(found("Where will you be five years from now?", "Bạn sẽ ở đâu trong năm năm nữa?", "vi"), [])
        self.assertEqual(found("Holiday Notifications Time", "Bildirim Zaman Zaman", "tr"), ["loop.echo"])

    def test_neighbors_across_a_placeholder(self):
        """Words on two sides of a placeholder are not neighbors."""
        self.assertEqual(found("{name} was added to the list of {list} today",
                               "Wurde zur Liste {name} Liste {list} heute hinzugefügt"), [])

    def test_shared_article_and_grandparents(self):
        """Two Arabic words that only share "and the", and Urdu grandfather beside grandmother."""
        self.assertEqual(found("Local, national and international news", "الأخبار المحلية والوطنية والدولية", "ar"), [])
        self.assertEqual(found("What did your grandparents tell you?", "آپ کے دادا دادی نے کیا کہا؟", "ur"), [])

    def test_particles_and_english_lists(self):
        """A two-letter particle recurs by right, and an English list is translated as a list."""
        self.assertEqual(found("Google Privacy Policy", "Politique de confidentialité de Google", "fr",
                               dnt_terms=("Google",)), [])
        self.assertEqual(found("deals, open deals", "trattative, trattative aperte", "it"), [])
        self.assertEqual(found("{who} is part of {group}", "{who} है {group} का भाग है", "hi"), [])

    def test_commas_grammar_explains(self):
        """An English list, a decimal comma, a form of address, a clause comma and a politeness opener."""
        self.assertEqual(found("Degrees, radians", "角度、弧度", "zh"), [])
        self.assertEqual(found("Version 2.5", "Version 2,5"), [])
        self.assertEqual(found("Hi {name}", "Привет, {name}", "ru"), [])
        self.assertEqual(found("Click to copy", "Нажмите, чтобы скопировать", "ru"), [])
        self.assertEqual(found("Enter a name", "Por favor, introduzca un nombre", "es"), [])
        self.assertEqual(found("Report", "Звіт, доповідь", "uk"), ["label.alternatives"])

    def test_vowel_signs_and_sentence_ends(self):
        """A vowel sign is part of the word, and a word on each side of a full stop is not doubled."""
        self.assertEqual(found("No distance can change that for us", "कोई भी दूरी दूर नहीं कर सकती", "hi"), [])
        self.assertEqual(found("There is none here. Ignored ones remain.", "Burada yok. Yok sayılanlar kalır.", "tr"), [])

    def test_name_glossed_in_running_text(self):
        """A person's name given in brackets inside a translated description; a short label is still flagged."""
        english = "The day was created by Jeremy Burge, who founded the reference site."
        self.assertEqual(found(english, "День создал Джереми Бердж (Jeremy Burge), основатель сайта", "uk"), [])
        self.assertEqual(found("Package Dashboard", "Панель пакетов (Package Dashboard) сейчас", "uk"),
                         ["english.bracketed"])

    def test_abbreviations(self):
        """An abbreviation in brackets, and a lower-case acronym spelled in capitals."""
        self.assertEqual(found("Hong Kong Dollar", "ดอลลาร์ฮ่องกง (HKD)", "th"), [])
        self.assertEqual(found("gps", "GPS การติดตั้ง", "th"), [])


class StrayBoldTests(unittest.TestCase):
    """leak.commentary beside English bold, and joined names in loop.doubled (validator version 9)."""

    def test_stray_marker_beside_english_bold(self):
        """An unpaired "**" is refused although the English has a bold pair."""
        for value in ("**Fetter** Text **", "** **Fetter** Text", "**Fetter Text"):
            with self.subTest(value=value):
                self.assertIn("leak.commentary", found("**Bold** text", value))

    def test_bold_the_english_explains(self):
        """The same pair, a literal marker the English has, and a plural with bold in every form."""
        self.assertEqual(found("**Bold** text", "**Fetter** Text"), [])
        self.assertNotIn("leak.commentary", found("Use ** for bold", "** für Fettdruck verwenden"))
        icu = "{n, plural, one{2 ** {n} file} other{2 ** {n} files}}"
        forms = " ".join(f"{k}{{2 ** {{n}} ملف}}" for k in ("zero", "one", "two", "few", "many", "other"))
        self.assertNotIn("leak.commentary", found(icu, "{n, plural, " + forms + "}", "ar", "arb"))

    def test_joined_name_written_spaced(self):
        """A brand English writes joined is no doubled word when the value spells all of it."""
        self.assertEqual(found("Search with DuckDuckGo", "Duck Duck Go से खोजें", "hi"), [])
        self.assertEqual(found("DuckDuckGo", "Duck Duck Go"), [])
        self.assertNotIn("loop.doubled", found("Open DuckDuckGo now please", "Jetzt (Duck Duck Go) bitte öffnen"))

    def test_other_doubles_still_reported(self):
        """Half a name, a double beside the name and a double English does not join are still reported."""
        for english, value in (("Search with DuckDuckGo", "Duck Duck से खोजें"),
                               ("Search with DuckDuckGo", "Duck Duck Go से खोजें खोजें"),
                               ("Search the web", "वेब वेब खोजें")):
            with self.subTest(value=value):
                # Hard since validator version 14: the echo is the one finding of a doubled word.
                # A double the name's spelling excuses beside another stays the soft loop.doubled.
                # Validator version 18: a double under half the text is the hard loop.adjacent.
                self.assertTrue({"loop.echo", "loop.doubled", "loop.adjacent"} & set(found(english, value, "hi")))

    def test_version(self):
        """Stored values are rechecked for the tightened check."""
        self.assertEqual((VALIDATOR_VERSION, HARD_CHECK_VERSIONS["leak.commentary"]), ("18", "9"))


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
