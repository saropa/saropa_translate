"""The three mechanical repairs of ``hub/repair/fixes.py`` and the kind table (W2-12, WOW 2).

Why: a repair is only allowed when it is provable. These tests pin both
halves: each repair fires on the case it is built for, and every doubtful
case (two names swapped, a mark that repeats, a lost name at a word
boundary) is skipped with the right reason instead of guessed.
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

from hub.repair import fixes, kinds  # noqa: E402
from hub.repair.engine import utf16_range  # noqa: E402
from hub.validate import HARD, ValidateContext, finding, validate  # noqa: E402


def ctx(locale: str = "de", profile: str = "arb") -> ValidateContext:
    """A validator context for one language and span profile."""
    return ValidateContext(locale=locale, profile=profile)


def clean(english: str, value: str, context: ValidateContext) -> bool:
    """True when the value has no hard finding (what the engine re-validates)."""
    return not any(f.severity == HARD for f in validate(english, value, context))


class RenameTests(unittest.TestCase):
    """restore_placeholder_name: one name for one name."""

    def test_renamed_brace(self):
        """A translated name goes back to the English name; marks cover both names."""
        fix = fixes.placeholder_fix("{count} contacts", "{anzahl} Kontakte", ctx())
        self.assertEqual((fix.kind, fix.after), (fixes.RENAME, "{count} Kontakte"))
        self.assertEqual((fix.before_marks, fix.after_marks), (((0, 8),), ((0, 7),)))
        self.assertFalse(fix.needs_review)
        self.assertTrue(clean("{count} contacts", fix.after, ctx()))

    def test_every_use_renamed(self):
        """A name used twice and renamed twice is renamed in both places."""
        fix = fixes.placeholder_fix("{n} of {n}", "{x} von {x}", ctx())
        self.assertEqual(fix.after, "{n} von {n}")

    def test_positional_and_printf(self):
        """Positional braces in VS Code bundles and printf tokens rename the same way."""
        self.assertEqual(fixes.placeholder_fix("Open {0}", "Öffne {1}", ctx(profile="vscode_l10n")).after, "Öffne {0}")
        self.assertEqual(fixes.placeholder_fix("%s files", "%d Dateien", ctx(profile="generic")).after, "%s Dateien")

    def test_two_names_changed_is_ambiguous(self):
        """Two English names replaced by two new ones: which is which is not known."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.placeholder_fix("{a} and {b}", "{x} und {y}", ctx())
        self.assertEqual(cm.exception.reason_key, fixes.AMBIGUOUS_NAME)

    def test_new_name_that_is_also_english_is_ambiguous(self):
        """{a}{b} became {b}{b}: renaming one of the two {b} would be a guess."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.placeholder_fix("{a} and {b}", "{b} und {b}", ctx())
        self.assertEqual(cm.exception.reason_key, fixes.AMBIGUOUS_NAME)

    def test_inside_plural_branch(self):
        """A rename inside an ICU branch is fixed in that branch."""
        english = "{count, plural, one{{name} has # file} other{{name} has # files}}"
        value = "{count, plural, one{{name} hat # Datei} other{{nom} hat # Dateien}}"
        fix = fixes.placeholder_fix(english, value, ctx())
        self.assertEqual(fix.after, "{count, plural, one{{name} hat # Datei} other{{name} hat # Dateien}}")
        self.assertTrue(clean(english, fix.after, ctx()))


class LostTests(unittest.TestCase):
    """restore_lost_placeholder: only where a neighbor pins the place."""

    def test_before_a_unique_mark(self):
        """English "{name}," pins the name before the one comma; English spacing is kept."""
        english, value = "🎉 Hello {name}, welcome", "🎉 Hallo, willkommen"
        fix = fixes.placeholder_fix(english, value, ctx())
        self.assertEqual((fix.kind, fix.after), (fixes.LOST, "🎉 Hallo {name}, willkommen"))
        self.assertEqual(fix.before_marks, ())
        # The emoji is two UTF-16 units: the screen's offsets differ from Python's.
        self.assertEqual(utf16_range(fix.after, fix.after_marks[0]), [8, 15])
        self.assertTrue(clean(english, fix.after, ctx()))

    def test_after_a_unique_mark(self):
        """English ": {path}" at the end pins the path after the colon."""
        fix = fixes.placeholder_fix("Saved: {path}", "Gespeichert:", ctx())
        self.assertEqual(fix.after, "Gespeichert: {path}")

    def test_after_mark_with_space_already_there(self):
        """The value already has the space after the colon: the name goes after it."""
        fix = fixes.placeholder_fix("Path: {path} saved", "Pfad: gespeichert", ctx())
        self.assertEqual(fix.after, "Pfad: {path} gespeichert")

    def test_between_two_neighbors(self):
        """Neighbors on both sides that sit together in the value take English's text between them."""
        fix = fixes.placeholder_fix("Error: {msg}.", "Fehler: .", ctx())
        self.assertEqual(fix.after, "Fehler: {msg}.")

    def test_span_neighbor(self):
        """Another placeholder is a neighbor too."""
        fix = fixes.placeholder_fix("{file}{ext} opened", "{file} geöffnet", ctx())
        self.assertEqual(fix.after, "{file}{ext} geöffnet")

    def test_lost_neighbor_too_is_ambiguous(self):
        """"/" went with the name: the neighbor English has is gone, so the place is in doubt."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.placeholder_fix("{done}/{total} files", "{done} Dateien", ctx())
        self.assertEqual(cm.exception.reason_key, fixes.AMBIGUOUS_POSITION)

    def test_words_on_both_sides_is_ambiguous(self):
        """Word order differs between languages: a name between words has no certain place."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.placeholder_fix("Delete {name} now", "Jetzt löschen", ctx())
        self.assertEqual(cm.exception.reason_key, fixes.AMBIGUOUS_POSITION)

    def test_repeated_mark_is_ambiguous(self):
        """Two commas in the value: which one the name belongs to is not certain."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.placeholder_fix("Hello {name}, welcome", "Hallo, willkommen, Freund", ctx())
        self.assertEqual(cm.exception.reason_key, fixes.AMBIGUOUS_POSITION)

    def test_neighbors_apart_is_ambiguous(self):
        """Words between the two neighbors in the value: the place is in doubt."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.placeholder_fix("Error: {msg}.", "Fehler: unbekannt.", ctx())
        self.assertEqual(cm.exception.reason_key, fixes.AMBIGUOUS_POSITION)

    def test_two_lost_is_ambiguous(self):
        """Two names gone at one level need two places: skipped."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.placeholder_fix("{a}: {b}, done", "fertig", ctx())
        self.assertEqual(cm.exception.reason_key, fixes.AMBIGUOUS_POSITION)

    def test_invented_placeholder_has_no_fix(self):
        """A name only the value has is not restored by deleting it."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.placeholder_fix("Save", "Speichern {x}", ctx())
        self.assertEqual(cm.exception.reason_key, fixes.NO_SAFE_FIX)

    def test_exempt_argument_in_exact_branch(self):
        """English =1{One day} may leave out {days}; that is not a lost name."""
        english = "{days, plural, =1{One day} other{{days}: done}}"
        value = "{days, plural, =1{Ein Tag} other{: fertig}}"
        fix = fixes.placeholder_fix(english, value, ctx())
        self.assertEqual(fix.after, "{days, plural, =1{Ein Tag} other{{days}: fertig}}")


class ZeroAndEdgeTests(unittest.TestCase):
    """The "=0" repair of a "=1" text shown for 0, and restore_edge_space."""

    def test_one_with_no_digit_gets_an_explicit_zero(self):
        """French and Portuguese show "=1" for 0: naming 0 with the "other" text cures it, words untouched."""
        english = "{count, plural, =1{Unread message} other{Unread messages}}"
        value = "{count, plural, =1{Message non lu} other{Messages non lus}}"
        for locale in ("fr", "pt"):
            with self.subTest(locale=locale):
                fix = fixes.plural_fix(english, value, ctx(locale))
                self.assertEqual(fix.after, "{count, plural, =0{Messages non lus} =1{Message non lu} "
                                            "other{Messages non lus}}")
                self.assertTrue(clean(english, fix.after, ctx(locale)))

    def test_russian_one_still_needs_words(self):
        """Russian shows "=1" for 21: no "=0" helps, so the text is left for a translation."""
        with self.assertRaises(fixes.NoFix) as caught:
            fixes.plural_fix("{n, plural, =1{One file} other{{n} files}}",
                             "{n, plural, =1{Один файл} few{{n} файла} many{{n} файлов} other{{n} файла}}", ctx("ru"))
        self.assertEqual(caught.exception.reason_key, fixes.PLURAL_NEEDS_WORDS)

    def test_edge_space_copied_from_english(self):
        """A joiner that lost its spaces gets them back; the word is untouched."""
        fix = fixes.edge_space_fix(" and ", "e")
        self.assertEqual((fix.kind, fix.after, fix.needs_review), (fixes.EDGE_SPACE, " e ", False))
        self.assertEqual(fixes.edge_space_fix("; ", ";").after, "; ")
        self.assertEqual(fixes.edge_space_fix(" ", "").after, " ")

    def test_edge_space_keeps_an_end_an_unspaced_language_dropped(self):
        """Japanese drops the space beside its own script: only the wrong end is repaired."""
        fix = fixes.edge_space_fix(" and ", "そして  ", "ja")
        self.assertEqual(fix.after, "そして ")
        self.assertEqual(fixes.edge_space_fix(" and ", "  と", "zh-Hant").after, " と")
        # Beside an ASCII word the space is still owed, as the check says.
        self.assertEqual(fixes.edge_space_fix(" and ", "and", "ja").after, " and ")
        # Nothing to change when both ends were rightly dropped.
        with self.assertRaises(fixes.NoFix):
            fixes.edge_space_fix(" and ", "そして", "ja")
        # A spaced language gets both ends back.
        self.assertEqual(fixes.edge_space_fix(" and ", "и", "ru").after, " и ")

    def test_missing_words_are_not_spacing(self):
        """An empty value for English with words is a translation's job."""
        with self.assertRaises(fixes.NoFix):
            fixes.edge_space_fix(" and ", "")


class PluralTests(unittest.TestCase):
    """add_plural_form: only a text that is right by construction, always marked for review."""

    def test_missing_one_copied_from_a_wordless_other(self):
        """German needs "one": a wordless "other" ("#") is the same for every count, so it is copied."""
        english = "{count, plural, one{# item selected} other{# items selected}}"
        value = "{count, plural, other{#}}"
        fix = fixes.plural_fix(english, value, ctx())
        self.assertEqual(fix.after, "{count, plural, one{#} other{#}}")
        self.assertEqual((fix.kind, fix.needs_review), (fixes.PLURAL_FORM, True))
        self.assertEqual(utf16_range(fix.after, fix.after_marks[0]), [16, 23])
        self.assertTrue(clean(english, fix.after, ctx()))

    def test_a_worded_other_is_never_copied(self):
        """Owner-approved hardening: "1 Elemente ausgewählt" is wrong German; the text is left for a person."""
        english = "{count, plural, one{# item selected} other{# items selected}}"
        for value, locale in (("{count, plural, other{# Elemente ausgewählt}}", "de"),
                              ("{n, plural, other{# файлов}}", "ru"),
                              # Words in a nested block count too: they are shown for the same numbers.
                              ("{count, plural, other{{g, select, male{#} other{# Elemente}}}}", "de")):
            with self.subTest(locale=locale, value=value), self.assertRaises(fixes.NoFix) as caught:
                fixes.plural_fix(english, value, ctx(locale))
            self.assertEqual(caught.exception.reason_key, fixes.PLURAL_NEEDS_WORDS)

    def test_several_forms_in_cldr_order(self):
        """Russian needs one, few and many: added in that order, from a wordless "other"."""
        english = "{n, plural, one{# file} other{# files}}"
        value = "{n, plural, other{#}}"
        fix = fixes.plural_fix(english, value, ctx("ru"))
        self.assertEqual(fix.after, "{n, plural, one{#} few{#} many{#} other{#}}")
        self.assertTrue(clean(english, fix.after, ctx("ru")))

    def test_a_block_without_other_has_no_fix(self):
        """Nothing to copy: a plain no-safe-fix skip, not an error out of the repair."""
        with self.assertRaises(fixes.NoFix) as caught:
            fixes.plural_fix("{n, plural, one{# a} other{# b}}", "{n, plural, few{#}}", ctx("ru"))
        self.assertEqual(caught.exception.reason_key, fixes.NO_SAFE_FIX)

    def test_nothing_missing(self):
        """Every needed form present: no plural repair."""
        with self.assertRaises(fixes.NoFix):
            fixes.plural_fix("{n, plural, one{# a} other{# b}}", "{n, plural, one{# x} other{# y}}", ctx())

    def test_unknown_language(self):
        """A language the table does not know requires nothing, so nothing is added."""
        with self.assertRaises(fixes.NoFix):
            fixes.plural_fix("{n, plural, one{# a} other{# b}}", "{n, plural, other{# y}}", ctx("xx"))


class KindTests(unittest.TestCase):
    """The project-check kind of each finding, and the id recipes."""

    def test_parity_count_split_by_span(self):
        """parity.count is a placeholder, a brand or a markup problem by its span kind."""
        self.assertEqual(kinds.kind_of(finding("parity.count", "x", span_kind="brace")), kinds.PLACEHOLDER)
        self.assertEqual(kinds.kind_of(finding("parity.count", "x", span_kind="dnt")), kinds.BRAND)
        self.assertEqual(kinds.kind_of(finding("parity.count", "x", span_kind="html_open")), kinds.MARKUP)

    def test_other_checks(self):
        """One representative per row of the contract table."""
        table = {"brace.imbalance": kinds.PLACEHOLDER, "icu.categories": kinds.PLURAL,
                 "icu.categories_extra": kinds.PLURAL, "parity.pair_order": kinds.MARKUP,
                 "english.leftover": kinds.ENGLISH_LEFT, "residue.mask": kinds.GARBAGE,
                 "dnt.count": kinds.BRAND, "script.wrong": kinds.SCRIPT}
        for check, kind in table.items():
            self.assertEqual(kinds.kind_of(finding(check, "x")), kind, check)

    def test_ids_match_contract_fixture(self):
        """The fixture's first repair id comes from its problem id, kind and new text."""
        self.assertEqual(kinds.repair_id("p-d68b22b2b420118f", fixes.RENAME, "{count} Kontakte"),
                         "r-cf02e30e93e799a2")


if __name__ == "__main__":
    unittest.main()
