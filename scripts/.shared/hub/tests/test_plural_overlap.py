"""Flutter plural overlap: ``=0``/``zero``, ``=1``/``one``, ``=2``/``two`` in one block.

Why: ``flutter gen-l10n`` compiles each pair to one argument, so the later
text silently replaces the earlier ("The plural part specified below is
overridden by a later plural part", seen in contacts ``app_bn.arb``). The
hub itself asked for the twin ("Bengali needs one beside =1"), so both the
check and what the tool asks the model for are pinned here, with the line a
finding is reported at.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.configcheck import rules_catalogs  # noqa: E402
from hub.prompts import units  # noqa: E402
from hub.repair import fixes  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.ui_render import answer  # noqa: E402
from hub.validate import ValidateContext, cldr_plurals, validate  # noqa: E402
from hub.write import baseline  # noqa: E402

CHECK = "icu.selector_overlap"
# The shape of contacts actionConfirmDeleteContactAvatars (bn), with Latin stand-in words.
EN = "{count, plural, =1{Delete 1 avatar?} =2{Delete both 2 avatars?} other{Delete all {count} avatars?}}"
BAD = ("{count, plural, =1{মুছবেন কি?} =2{দুটি মুছবেন কি?} "
       "one{সব {count} মুছবেন কি?} other{সব {count} মুছবেন কি?}}")
# Bengali "one" is 0 and 1, so "=1" alone would also be shown for 0: the right shape is "one" with the number.
GOOD = "{count, plural, =2{দুটি মুছবেন কি?} one{{count}টি মুছবেন কি?} other{সব {count} মুছবেন কি?}}"
# The shape the tool used to ask for: "=1" without the number, which Flutter shows for 0 as well.
EXACT_ONLY = "{count, plural, =1{মুছবেন কি?} =2{দুটি মুছবেন কি?} other{সব {count} মুছবেন কি?}}"


def found(english, value, locale="bn", profile="arb"):
    """Every finding of one value."""
    return validate(english, value, ValidateContext(locale=locale, profile=profile))


def ids(english, value, **kw):
    """Check ids of one value."""
    return [f.check_id for f in found(english, value, **kw)]


class ValidatorTests(unittest.TestCase):
    """icu.selector_overlap and the ARB category rule."""

    def test_reported_case(self):
        """=1 beside one is hard, names the pair, and which half wins."""
        hit = [f for f in found(EN, BAD) if f.check_id == CHECK]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0].severity, "hard")
        self.assertIn("'=1' and 'one'", hit[0].detail)
        self.assertIn("later 'one' replaces '=1'", hit[0].detail)

    def test_every_pair_in_either_order(self):
        """All three pairs collide, and block order decides the winner."""
        value = "{n, plural, zero{a} =0{b} =1{c} one{d} =2{e} two{f} other{g}}"
        hits = [f.detail for f in found(value, value, locale="ar") if f.check_id == CHECK]
        self.assertEqual(len(hits), 3)
        self.assertIn("later '=0' replaces 'zero'", hits[0])

    def test_nested(self):
        """A plural inside a select and inside a plural branch is judged, with its path."""
        value = "{g, select, male{{n, plural, =1{a} one{b} other{{m, plural, =2{c} two{d} other{e}}}}} other{f}}"
        hits = [f for f in found(value, value, locale="en") if f.check_id == CHECK]
        self.assertEqual([f.branch for f in hits], [("g:male",), ("g:male", "n:other")])

    def test_only_flutter_profiles(self):
        """Other ICU-free formats and non-twin selectors are not judged."""
        self.assertNotIn(CHECK, ids(BAD, BAD, profile="web_json"))
        self.assertIn(CHECK, ids(BAD, BAD, profile="arb_escaped"))
        self.assertNotIn(CHECK, ids(EN, "{count, plural, =0{a} one{b} =2{c} other{d}}"))
        self.assertNotIn(CHECK, ids("{n, selectordinal, =1{a} other{b}}", "{n, selectordinal, =1{a} one{c} other{b}}"))

    def test_twin_is_not_required(self):
        """German with =1 and no one is clean: "=1" is Flutter's one, and German one is exactly 1."""
        self.assertEqual([i for i in ids(EN, EN, locale="de") if i.startswith("icu.")], [])
        # Bengali written as "one" with the number in place of English "=1" is clean too.
        self.assertEqual([i for i in ids(EN, GOOD) if i.startswith("icu.")], [])
        # Without any =N the category is still required.
        en = "{n, plural, one{a} other{b}}"
        self.assertIn("icu.categories", ids(en, "{n, plural, other{ব}}"))


SHARED = "icu.exact_form_shared"


class FlutterRuleTests(unittest.TestCase):
    """cldr_plurals' copy of what a Flutter app shows (gen-l10n and package:intl 0.20, read 2026-12-03)."""

    def test_intl_rules(self):
        """Whole-number categories as intl's plural_rules.dart gives them, Vietnamese included (no "one")."""
        cat = cldr_plurals.flutter_category
        self.assertEqual([cat("ru", n) for n in (1, 2, 5, 11, 21, 22, 25, 111)],
                         ["one", "few", "many", "many", "one", "few", "many", "many"])
        self.assertEqual([cat("fr", n) for n in (0, 1, 2, 1_000_000)], ["one", "one", "other", "many"])
        self.assertEqual([cat("bn", n) for n in (0, 1, 2)], ["one", "one", "other"])
        self.assertEqual([cat("de", n) for n in (0, 1, 2)], ["other", "one", "other"])
        self.assertEqual(cat("vi", 1), "other")
        self.assertEqual([cat("ar", n) for n in (0, 1, 2, 3, 11, 100)], ["zero", "one", "two", "few", "many", "other"])
        self.assertEqual([cat("fil", n) for n in (0, 4, 14)], ["one", "other", "other"])
        self.assertEqual(cat("pt-BR", 0), "one")
        self.assertEqual(cat("pt-PT", 0), "other")
        self.assertIsNone(cat("xx", 1))

    def test_later_part_wins_and_exact_counts_first(self):
        """gen-l10n keeps the later of "=1" and "one"; pluralLogic answers 0, 1, 2 from their own part first."""
        self.assertEqual(cldr_plurals.flutter_shown("bn", ["=1", "one", "other"], 1), "one")
        self.assertEqual(cldr_plurals.flutter_shown("bn", ["one", "=1", "other"], 0), "=1")
        self.assertEqual(cldr_plurals.flutter_shown("fr", ["=0", "=1", "other"], 0), "=0")
        # TWO falls back to few before other.
        self.assertEqual(cldr_plurals.flutter_shown("ar", ["few", "other"], 2), "few")

    def test_spread(self):
        """Which "=N" texts are also shown for other counts."""
        spread = cldr_plurals.flutter_exact_spread
        self.assertEqual(spread("ru", ("=1", "other"))["=1"][:3], (21, 31, 41))
        self.assertEqual(spread("fr", ("=1", "other")), {"=1": (0,)})
        self.assertEqual(spread("fr", ("=0", "=1", "other")), {})
        self.assertEqual(spread("de", ("=1", "other")), {})
        self.assertEqual(spread("vi", ("=1", "other")), {})
        self.assertEqual(spread("ar", ("=0", "=1", "=2", "other")), {})
        self.assertEqual(spread("xx", ("=1", "other")), {})


class ExactSharedTests(unittest.TestCase):
    """icu.exact_form_shared: an "=N" text Flutter shows for other counts, without the number in it."""

    def test_reported(self):
        """Russian "=1" naming one file is hard and names the counts and the fix; it has the line too."""
        en = "{n, plural, =1{One file} other{{n} files}}"
        value = "{n, plural, =1{Один файл} few{{n} файла} many{{n} файлов} other{{n} файла}}"
        hit = [f for f in found(en, value, locale="ru") if f.check_id == SHARED]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0].severity, "hard")
        self.assertIn("also shown for 21, 31", hit[0].detail)
        self.assertEqual(hit[0].branch, ("n:=1",))
        item = baseline.Item("lib/l10n/app_ru.arb", "k", "ru", value, hit[0], at_line=4)
        # Fix: the findings-surfacing change put the clickable "file:line: error: " prefix (gate_line) first.
        self.assertTrue(item.line().startswith("lib/l10n/app_ru.arb:4: error: lib/l10n/app_ru.arb:4 k [ru] "
                                               "icu.exact_form_shared: "))

    def test_french_and_bengali_zero(self):
        """French and Bengali "=1" is shown for 0 too; with "=0" there it is not."""
        self.assertIn(SHARED, ids(EN, EXACT_ONLY))
        en = "{n, plural, =1{1 contact} other{{n} contacts}}"
        self.assertIn(SHARED, ids(en, "{n, plural, =1{1 contact} other{{n} contacts}}", locale="fr"))
        en0 = "{n, plural, =0{none} =1{1 contact} other{{n} contacts}}"
        self.assertNotIn(SHARED, ids(en0, "{n, plural, =0{aucun} =1{1 contact} other{{n} contacts}}", locale="fr"))

    def test_correct_translations_are_never_flagged(self):
        """Number written in the text or outside the block, exact languages, the keyword shape, other formats."""
        en = "{n, plural, =1{1 file} other{{n} files}}"
        for value, locale in (("{n, plural, =1{{n} файл} few{{n} файла} many{{n} файлов} other{{n} файла}}", "ru"),
                              ("{n, plural, =1{# файл} few{# файла} many{# файлов} other{# файла}}", "ru"),
                              ("{n, plural, one{{n} файл} few{{n} файла} many{{n} файлов} other{{n} файла}}", "ru"),
                              ("{n, plural, =1{1 Datei} other{{n} Dateien}}", "de"),
                              ("{n, plural, =1{1 tệp} other{{n} tệp}}", "vi")):
            self.assertNotIn(SHARED, ids(en, value, locale=locale), (value, locale))
            self.assertNotIn("icu.skeleton", ids(en, value, locale=locale), (value, locale))
        outside = "{n} {n, plural, =1{file} other{files}}"
        self.assertNotIn(SHARED, ids(outside, "{n} {n, plural, =1{файл} few{файла} many{файлов} other{файла}}", locale="ru"))
        self.assertNotIn(SHARED, ids(en, "{n, plural, =1{Один файл} other{{n} файлов}}", locale="ru", profile="web_json"))

    def test_hash_belongs_to_the_nearest_plural(self):
        """A "#" in a nested plural is that plural's count; a "#" in a select branch is still the outer one's."""
        en = "{n, plural, =1{1 file} other{{n} files}}"
        nested = "{n, plural, =1{{m, plural, other{# раз}}} few{{n} файла} many{{n} файлов} other{{n} файла}}"
        self.assertIn(SHARED, ids(en, nested, locale="ru"))
        in_select = "{n, plural, =1{{g, select, other{# файл}}} few{{n} файла} many{{n} файлов} other{{n} файла}}"
        self.assertNotIn(SHARED, ids(en, in_select, locale="ru"))

    def test_english_with_both_forms_keeps_its_skeleton(self):
        """English "=1" beside "one": a Russian "one" in place of both is no skeleton change (the twin is not counted)."""
        en = "{n, plural, =1{a} one{b} other{c}}"
        value = "{n, plural, one{{n} б} few{{n} б} many{{n} б} other{{n} б}}"
        self.assertNotIn("icu.skeleton", ids(en, value, locale="ru"))

    def test_dropping_an_exact_selector_is_still_a_skeleton_change_where_it_is_exact(self):
        """German "=1" is shown for 1 alone, so writing "one" instead loses a frame selector."""
        en = "{n, plural, =1{1 file} other{{n} files}}"
        self.assertIn("icu.skeleton", ids(en, "{n, plural, one{{n} Datei} other{{n} Dateien}}", locale="de"))

    def test_hand_corrected_one_is_accepted_with_or_without_zero(self):
        """French and Portuguese "one{{n} singular}" in place of English "=1" passes, beside "=0" too.

        With "=0" the English "=1" no longer spreads inside that block, so the
        corrected text failed as a lost selector (icu.skeleton).
        """
        plain = "{n, plural, =1{1 thing} other{{n} things}}"
        zero = "{n, plural, =0{none} =1{1 thing} other{{n} things}}"
        for locale in ("fr", "pt"):
            for en, value in ((plain, "{n, plural, one{{n} chose} other{{n} choses}}"),
                              (zero, "{n, plural, =0{rien} one{{n} chose} other{{n} choses}}")):
                with self.subTest(locale=locale, value=value):
                    self.assertEqual([i for i in ids(en, value, locale=locale) if i.startswith("icu.")], [])
        # German "=1" never spreads: writing "one" there is still a lost selector, beside "=0" too.
        self.assertIn("icu.skeleton", ids(zero, "{n, plural, =0{keine} one{{n} Ding} other{{n} Dinge}}", locale="de"))
        # Dropping "=0" is still a lost selector: French "zero" is never reached by category, so nothing swaps it.
        self.assertIn("icu.skeleton", ids(zero, "{n, plural, one{{n} chose} other{{n} choses}}", locale="fr"))

    def test_literal_one_without_zero_is_flagged_where_one_holds_zero(self):
        """French and Portuguese "=1{1 ...}" with no "=0" reads "1 ..." for a count of 0."""
        en = "{n, plural, =1{1 thing} other{{n} things}}"
        for locale in ("fr", "pt"):
            hit = [f for f in found(en, "{n, plural, =1{1 chose} other{{n} choses}}", locale=locale)
                   if f.check_id == SHARED]
            self.assertEqual([f.branch for f in hit], [("n:=1",)], locale)
            self.assertIn("also shown for 0", hit[0].detail)

    def test_overlap_is_reported_once(self):
        """A block with "=1" and "one" is the overlap check's alone."""
        found_ids = ids(EN, BAD)
        self.assertIn(CHECK, found_ids)
        self.assertNotIn(SHARED, found_ids)

    def test_prompt_keeps_exact_when_number_is_outside(self):
        """"{n} {n, plural, =1{file} ...}": the "=1" word agrees with every count, so it stays as English has it."""
        plan = units.plan(parse("{n} {n, plural, =1{file} other{files}}", "arb"), "ru")
        self.assertEqual([b.selector for b in plan.blocks[0].branches], ["=1", "few", "many", "other"])

    def test_repair_swaps_and_revalidates_clean(self):
        """A spreading "=1" that writes "1" becomes "one" with its own words and the count; the result passes."""
        en = "{n, plural, =1{1 contact} other{{n} contacts}}"
        value = "{n, plural, =1{1 contact} other{{n} contacts}}"
        ctx = ValidateContext(locale="fr", profile="arb")
        fix = fixes.plural_fix(en, value, ctx)
        # French "one" is 0 and 1, which both take the singular: "0 contact", "1 contact".
        self.assertEqual(fix.after, "{n, plural, one{{n} contact} other{{n} contacts}}")
        self.assertTrue(fix.needs_review)
        self.assertNotIn(SHARED, ids(en, fix.after, locale="fr"))
        self.assertNotIn("icu.skeleton", ids(en, fix.after, locale="fr"))
        # Russian and Bengali the same way: "{n} файл" is right for 1, 21, 31; "{n}টি" for 0 and 1.
        ru = "{n, plural, =1{1 файл} few{{n} файла} many{{n} файлов} other{{n} файла}}"
        after = fixes.plural_fix(en, ru, ValidateContext(locale="ru", profile="arb")).after
        self.assertEqual(after, "{n, plural, one{{n} файл} few{{n} файла} many{{n} файлов} other{{n} файла}}")
        bn = "{n, plural, =1{১টি ফাইল} other{{n}টি ফাইল}}"
        after = fixes.plural_fix(en, bn, ValidateContext(locale="bn", profile="arb")).after
        self.assertEqual(after, "{n, plural, one{{n}টি ফাইল} other{{n}টি ফাইল}}")

    def test_repair_never_writes_other_text_in_place_of_exact(self):
        """Owner-approved hardening: no digit "N" once in the "=N" text, so no safe text; it is left unchanged."""
        en = "{n, plural, =1{1 file} other{{n} files}}"
        for value in ("{n, plural, =1{Один файл} few{{n} файла} many{{n} файлов} other{{n} файла}}",
                      # Two "1": which one is the count is not known.
                      "{n, plural, =1{1 файл из 1} few{{n} файла} many{{n} файлов} other{{n} файла}}",
                      # A decimal or a suffixed "1" is not the count: "{n}.5" or "{n}st" would read "21.5", "21st".
                      "{n, plural, =1{1.5 МБ} few{{n} файла} many{{n} файлов} other{{n} файла}}",
                      "{n, plural, =1{1st файл} few{{n} файла} many{{n} файлов} other{{n} файла}}"):
            with self.subTest(value=value), self.assertRaises(fixes.NoFix) as caught:
                fixes.plural_fix(en, value, ValidateContext(locale="ru", profile="arb"))
            self.assertEqual(caught.exception.reason_key, fixes.PLURAL_NEEDS_WORDS)

    def test_repair_leaves_an_ordinal_exact_alone(self):
        """A selectordinal "=1" is not a plural count form; the swap touches plural blocks only, by full path."""
        en = "{n, plural, =1{1 contact} other{{n} contacts}} {m, selectordinal, =1{1er} other{{m}e}}"
        ctx = ValidateContext(locale="fr", profile="arb")
        after = fixes.plural_fix(en, en, ctx).after
        # The plural "=1" (shown for 0 too in French) is swapped; the ordinal's "=1" stays as written.
        self.assertIn("{n, plural, one{{n} contact}", after)
        self.assertIn("{m, selectordinal, =1{1er}", after)

    def test_number_outside_guard(self):
        """Number written outside the block: exempt, unless the "=N" text also writes its own fixed digits."""
        outside = "{n} {n, plural, =1{file} other{files}}"
        self.assertNotIn(SHARED, ids(outside, "{n} {n, plural, =1{файл} few{файла} many{файлов} other{файла}}",
                                     locale="ru"))
        # "(1 файл)" beside "21" would read "21 (1 файл)": the guard flags it.
        hit = [f for f in found(outside, "{n} {n, plural, =1{(1 файл)} few{файла} many{файлов} other{файла}}",
                                locale="ru") if f.check_id == SHARED]
        self.assertEqual([f.branch for f in hit], [("n:=1",)])
        # Another number in the text ("21" is one number, not "1") is not its own fixed number.
        self.assertNotIn(SHARED, ids(outside, "{n} {n, plural, =1{файл (21)} few{файла} many{файлов} other{файла}}",
                                     locale="ru"))
        # The request plan agrees: an English "=1" with its own digit is asked for as "one" even here.
        plan = units.plan(parse("{n} {n, plural, =1{(1 file)} other{files}}", "arb"), "ru")
        self.assertEqual([b.selector for b in plan.blocks[0].branches], ["one", "few", "many", "other"])


class ToolOutputTests(unittest.TestCase):
    """The tool must not produce what the check rejects."""

    def selectors(self, english, locale):
        """Selectors the translation of *english* gets from the unit plan."""
        return [b.selector for b in units.plan(parse(english, "arb"), locale).blocks[0].branches]

    def test_plan_adds_no_twin(self):
        """No "one" is added beside "=1": German keeps "=1"; Bengali and Russian get "one" in its place."""
        self.assertEqual(self.selectors(EN, "de"), ["=1", "=2", "other"])
        # Flutter would show a Bengali "=1" for 0 and a Russian one for 21 and 31 (icu.exact_form_shared).
        self.assertEqual(self.selectors(EN, "bn"), ["one", "=2", "other"])
        self.assertEqual(self.selectors(EN, "ru"), ["one", "=2", "few", "many", "other"])

    def test_plan_drops_a_colliding_english_keyword(self):
        """An English source holding both does not carry the overlap into the translation."""
        self.assertEqual(self.selectors("{n, plural, =1{a} one{b} other{c}}", "de"), ["=1", "other"])

    def test_repair_adds_no_twin(self):
        """The repair never puts "one" beside "=1": German adds nothing, Russian swaps "=1" for "one" and adds few, many."""
        de = ValidateContext(locale="de", profile="arb")
        with self.assertRaises(fixes.NoFix):
            fixes.plural_fix("{n, plural, =1{a} other{b}}", "{n, plural, =1{a} other{b}}", de)
        ctx = ValidateContext(locale="ru", profile="arb")
        # "1 b" writes its number once; "#" has no words, so few and many may copy it.
        value = "{n, plural, =1{1 b} other{#}}"
        after = fixes.plural_fix(value, value, ctx).after
        self.assertEqual(after, "{n, plural, one{{n} b} few{#} many{#} other{#}}")
        self.assertNotIn("=1{", after)

    def test_preview_uses_exact_text_for_the_keyword(self):
        """Bengali 0 shows the "=1" text, as the Flutter app would, and the preview marks it wrong for that."""
        reply = answer({"id": 1, "op": "forms", "locale": "bn", "english": EN, "value": EXACT_ONLY, "profile": "arb"})
        one = next(f for f in reply["forms"] if f["category"] == "one")
        self.assertIn("মুছবেন কি?", one["text"])
        self.assertNotIn("সব", one["text"])
        self.assertEqual(one["status"], "wrong")
        self.assertIn("icu.exact_form_shared", [f["check_id"] for f in reply["findings"]])


class LocationTests(unittest.TestCase):
    """Each finding names file, key and line."""

    def test_gate_line_text(self):
        """The commit gate's text line is file:line, key, locale."""
        item = baseline.Item("lib/l10n/app_bn.arb", "k", "bn", BAD,
                             next(f for f in found(EN, BAD) if f.check_id == CHECK), at_line=7)
        # The clickable "file:line: error: " prefix (gate_line) comes first, then the line text.
        self.assertTrue(item.line().startswith("lib/l10n/app_bn.arb:7: error: lib/l10n/app_bn.arb:7 k [bn] "
                                               "icu.selector_overlap: "))

    def test_template_rule(self):
        """An English template with the overlap is a settings finding at its line."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lib" / "l10n").mkdir(parents=True)
            (root / "l10n.yaml").write_text("arb-dir: lib/l10n\n", encoding="utf-8")
            (root / "lib" / "l10n" / "app_en.arb").write_text(
                '{\n  "ok": "x",\n  "bad": "{n, plural, =1{a} one{b} other{c}}"\n}\n', encoding="utf-8")
            out = rules_catalogs.PLURAL_OVERLAP.check(root)
        self.assertEqual([f.evidence for f in out], ["lib/l10n/app_en.arb:3"])
        self.assertTrue(out[0].detail.startswith("bad: n: "))


if __name__ == "__main__":
    unittest.main()
