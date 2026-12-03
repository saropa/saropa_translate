"""ICU tests for hub/validate/icu.py and cldr_plurals.py (WS03 tasks 4-5, plan 3.7).

Why: ICU damage was the hardest class to see (contacts: 31 + 11 ICU values,
plan 3.1); the old checks skipped ICU branches entirely (plan 3.3 T4, T18).
These tests pin the frame rules, the CLDR category rules per locale, the
`#` count, translated keywords and the CLDR 49 table itself.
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
from hub.validate import cldr_plurals  # noqa: E402


def arb(english, value, locale="de"):
    """Check ids under the ARB profile (ICU on)."""
    return ids(english, value, locale=locale, profile="arb")


EN = "{count, plural, one{{count} file} other{{count} files}}"


class FrameTests(unittest.TestCase):
    """icu.skeleton and icu.parse."""

    def test_collapsed_block(self):
        """A plural that became plain text (plan 3.12 "ICU collapsed")."""
        self.assertIn("icu.skeleton", arb(EN, "{count} Dateien"))

    def test_offset_and_type(self):
        """offset:N and the block type are frame."""
        en = "{n, plural, offset:1 =0{none} other{# others}}"
        self.assertIn("icu.skeleton", arb(en, "{n, plural, =0{keine} other{# andere}}"))
        self.assertIn("icu.skeleton", arb(EN, "{count, selectordinal, one{{count} Datei} other{{count} Dateien}}"))

    def test_explicit_selector_dropped(self):
        """=N selectors are kept byte for byte."""
        en = "{n, plural, =0{No files} other{{n} files}}"
        self.assertIn("icu.skeleton", arb(en, "{n, plural, one{{n} Datei} other{{n} Dateien}}"))

    def test_select_key_dropped(self):
        """A select key English has is required."""
        en = "{g, select, male{He} female{She} other{They}}"
        self.assertIn("icu.skeleton", arb(en, "{g, select, male{Er} other{Sie}}"))

    def test_unparsable_value(self):
        """A broken value is icu.parse; a broken English source too."""
        self.assertIn("icu.parse", arb(EN, "{count, plural, one{1 Datei} other{{count} Dateien}"))
        self.assertIn("icu.parse", arb("{n, plural, one{x}}", "y"))


def hard(english, value):
    """Blocking findings only: the English-like test strings also draw soft ones."""
    found = validate(english, value, ValidateContext("de", "arb"))
    return [f.check_id for f in found if f.severity == "hard"]


class OrderTests(unittest.TestCase):
    """Blocks pair by argument name and type, not by position."""

    A = "{a, plural, one{# file} other{# files}}"
    G = "{g, select, male{his} other{their}}"
    EN = f"Share {A} from {G}"

    def test_reordered_blocks_pass(self):
        """Word order may move one block before another."""
        self.assertEqual(hard(self.EN, f"Von {self.G}: {self.A}"), [])

    def test_reordered_nested_blocks_pass(self):
        """The same rule holds inside a branch."""
        en = f"{{n, plural, one{{{self.A} {self.G}}} other{{{self.A} {self.G}}}}}"
        tr = f"{{n, plural, one{{{self.G} {self.A}}} other{{{self.G} {self.A}}}}}"
        self.assertEqual(hard(en, tr), [])

    def test_reordered_with_damage_rejected(self):
        """Reordering does not hide a missing, duplicated, renamed or retyped block."""
        cases = {
            "missing": self.A,
            "duplicated": f"{self.G} {self.A} {self.A}",
            "replaced by a copy": f"{self.A} {self.A}",
            "argument": f"{self.G} {self.A.replace('{a,', '{b,')}",
            "type": f"{self.G} {self.A.replace('plural', 'selectordinal')}",
        }
        for name, tr in cases.items():
            with self.subTest(name):
                self.assertIn("icu.skeleton", arb(self.EN, tr))

    def test_same_argument_blocks(self):
        """Two blocks sharing a name: both required, each keeping its own type."""
        select = "{a, select, x{y} other{z}}"
        en = f"{self.A} / {select}"
        self.assertEqual(hard(en, f"{select} / {self.A}"), [])
        self.assertIn("icu.skeleton", arb(en, f"{self.A} / {self.A}"))
        self.assertIn("icu.skeleton", arb(en, self.A))
        twice = f"{self.A} / {self.A}"
        self.assertEqual(hard(twice, twice), [])
        self.assertIn("icu.skeleton", arb(twice, self.A))
        # The second namesake is still compared: a "#" dropped there is reported.
        self.assertIn("icu.hash_count", arb(twice, f"{self.A} / {self.A.replace('# files', 'files')}"))


class KeywordTests(unittest.TestCase):
    """icu.keyword_translated (plan 3.7 item 6: a hard reject, never a repair)."""

    def test_translated_type_keywords(self):
        """The contacts typo list: plurale, jamak, seleccione."""
        for word in ("plurale", "jamak"):
            with self.subTest(word=word):
                self.assertEqual(arb(EN, EN.replace("plural", word, 1)), ["icu.keyword_translated"])

    def test_translated_select_key(self):
        """A select key English lacks."""
        en = "{g, select, male{He} other{They}}"
        self.assertIn("icu.keyword_translated", arb(en, "{g, select, masculino{Él} other{Ellos}}"))

    def test_translated_category(self):
        """A plural category that is not a CLDR name."""
        self.assertIn("icu.keyword_translated", arb(EN, "{count, plural, eins{{count} Datei} other{{count} Dateien}}"))


class CategoryTests(unittest.TestCase):
    """icu.categories against CLDR per locale (plan 3.7 item 3)."""

    def test_russian_needs_few_and_many(self):
        """Russian with only one and other is missing few and many."""
        found = validate(EN, "{count, plural, one{{count} файл} other{{count} файлов}}", ValidateContext("ru", "arb"))
        self.assertEqual([f.check_id for f in found], ["icu.categories"])
        self.assertIn("few", found[0].detail)

    def test_added_categories_compared_with_other(self):
        """Added few and many are held to English other's spans."""
        ok = "{count, plural, one{{count} файл} few{{count} файла} many{{count} файлов} other{{count} файла}}"
        self.assertEqual(arb(EN, ok, "ru"), [])
        bad = "{count, plural, one{{count} файл} few{файла} many{{count} файлов} other{{count} файла}}"
        self.assertEqual(arb(EN, bad, "ru"), ["parity.count"])

    def test_unused_category_is_noted_not_failed(self):
        """Japanese keeping English one is noted (soft), never failed (ICU never selects it)."""
        found = validate(EN, "{count, plural, one{{count} 件} other{{count} 件}}", ValidateContext("ja", "arb"))
        self.assertEqual([(f.check_id, f.severity) for f in found], [("icu.categories_extra", "soft")])
        self.assertIn("one", found[0].detail)
        # Only the needed form: nothing to note.
        self.assertEqual(arb(EN, "{count, plural, other{{count} 件}}", "ja"), [])

    def test_unused_ordinal_form_is_noted(self):
        """German ordinals use only other; a kept "one" is noted."""
        en = "{n, selectordinal, one{#st} other{#th}}"
        self.assertEqual(arb(en, "{n, selectordinal, one{#.} other{#.}}", "de"), ["icu.categories_extra"])

    def test_missing_and_extra_together(self):
        """A missing form still fails when an unused one is also present."""
        found = hard(EN, "{count, plural, two{{count} Dateien} other{{count} Dateien}}")
        self.assertEqual(found, ["icu.categories"])
        self.assertIn("icu.categories_extra", arb(EN, "{count, plural, two{{count} Dateien} other{{count} Dateien}}"))

    def test_optional_form_is_not_noted(self):
        """French "many" is optional but used, so having it is not a note."""
        value = "{count, plural, one{{count} fichier} many{{count} fichiers} other{{count} fichiers}}"
        self.assertNotIn("icu.categories_extra", arb(EN, value, "fr"))

    def test_explicit_selector_covers_category(self):
        """German =1 covers one (exactly 1); Russian =1 does not (one is 1, 21, 31 ...)."""
        en = "{n, plural, =1{One file} other{{n} files}}"
        self.assertEqual(arb(en, "{n, plural, =1{Eine Datei} other{{n} Dateien}}", "de"), [])
        self.assertIn("icu.categories", arb(en, "{n, plural, =1{Один файл} other{{n} файлов}}", "ru"))

    def test_many_optional_for_romance(self):
        """es, fr, it and pt many (millions only) is not required."""
        self.assertEqual(arb(EN, "{count, plural, one{{count} fichier} other{{count} fichiers}}", "fr"), [])

    def test_arabic_needs_six(self):
        """Arabic uses all six categories."""
        self.assertIn("icu.categories", arb(EN, "{count, plural, one{{count} ملف} other{{count} ملفات}}", "ar"))

    def test_selectordinal_uses_ordinal_table(self):
        """English ordinals need one, two, few, other; German only other."""
        en = "{n, selectordinal, one{#st} two{#nd} few{#rd} other{#th}}"
        self.assertEqual(arb(en, "{n, selectordinal, other{#.}}", "de"), [])
        self.assertIn("icu.categories", arb(en, "{n, selectordinal, one{#st} other{#th}}", "en"))

    def test_unknown_locale_skips(self):
        """A locale the table does not hold is not judged on categories."""
        self.assertEqual(arb(EN, "{count, plural, other{{count} x}}", "xx"), [])


class HashTests(unittest.TestCase):
    """icu.hash_count (plan 3.7 item 4)."""

    def test_dropped_hash(self):
        """# dropped in a category branch, with the branch path."""
        en = "{n, plural, one{# item} other{# items}}"
        found = validate(en, "{n, plural, one{Ein Element} other{# Elemente}}", ValidateContext("de", "arb"))
        self.assertEqual([(f.check_id, f.branch) for f in found], [("icu.hash_count", ("n:one",))])

    def test_explicit_branch_exempt(self):
        """=N branches may drop or add # (plan 3.7 item 5)."""
        en = "{n, plural, =1{# item} other{# items}}"
        self.assertEqual(arb(en, "{n, plural, =1{Ein Element} other{# Elemente}}"), [])

    def test_hash_in_select_nested_in_plural(self):
        """# inside a select nested in a plural still stands for the number."""
        en = "{n, plural, one{{g, select, male{He has # file} other{They have # file}}} other{{g, select, male{He has # files} other{They have # files}}}}"
        tr = "{n, plural, one{{g, select, male{Er hat eine Datei} other{Sie haben # Datei}}} other{{g, select, male{Er hat # Dateien} other{Sie haben # Dateien}}}}"
        self.assertEqual(arb(en, tr), ["icu.hash_count"])


class TableTests(unittest.TestCase):
    """The CLDR 49 table (WS03 task 5)."""

    TARGETS = ("ar", "bn", "de", "es", "fa", "fil", "fr", "he", "hi", "id", "it", "ja", "ko", "nl",
               "pl", "pt", "ru", "sw", "th", "tr", "uk", "ur", "vi", "zh")

    def test_every_target_has_both_tables(self):
        """All 24 target locales (he included) have cardinal and ordinal entries with other."""
        for loc in self.TARGETS:
            with self.subTest(locale=loc):
                self.assertIn("other", cldr_plurals.CARDINAL[loc])
                self.assertIn("other", cldr_plurals.ORDINAL[loc])
                self.assertLessEqual(cldr_plurals.CARDINAL[loc], cldr_plurals.ALL_CATEGORIES)

    def test_known_rows(self):
        """Rows the plan names: Russian four, Arabic six, Japanese one; CLDR 49 vi gained one."""
        self.assertEqual(cldr_plurals.CARDINAL["ru"], frozenset({"one", "few", "many", "other"}))
        self.assertEqual(len(cldr_plurals.CARDINAL["ar"]), 6)
        self.assertEqual(cldr_plurals.CARDINAL["ja"], frozenset({"other"}))
        self.assertEqual(cldr_plurals.CARDINAL["vi"], frozenset({"one", "other"}))

    def test_lookup_by_subtag(self):
        """pt-BR and zh-Hant fall back to their language; pt-PT has its own row; unknown is None."""
        self.assertEqual(cldr_plurals.categories("pt-BR"), cldr_plurals.CARDINAL["pt"])
        self.assertEqual(cldr_plurals.categories("zh_Hant"), frozenset({"other"}))
        self.assertEqual(cldr_plurals.categories("pt-PT", ordinal=True), cldr_plurals.ORDINAL["pt"])
        self.assertIsNone(cldr_plurals.categories("xx"))

    def test_lookup_folds_case_before_the_exact_row(self):
        """WS27: pt_PT and pt-pt find the pt-PT row (they used to miss it and get bare pt's rows)."""
        for tag in ("pt-PT", "pt_PT", "pt-pt", "PT_pt"):
            with self.subTest(tag=tag):
                self.assertEqual(cldr_plurals.examples(tag, "one"), "1")
        self.assertEqual(cldr_plurals.examples("pt", "one"), "0, 1")

    def test_cover_tables_are_subsets(self):
        """Every covered category is a category of its locale."""
        for table, cats in ((cldr_plurals.CARDINAL_COVER, cldr_plurals.CARDINAL),
                            (cldr_plurals.ORDINAL_COVER, cldr_plurals.ORDINAL)):
            for loc, cover in table.items():
                with self.subTest(locale=loc):
                    self.assertLessEqual(set(cover), cats[loc])


if __name__ == "__main__":
    unittest.main()
