"""Written ordinal forms: the table, the hub branch hint and the benchmark instructions.

Only built prompt text is checked; no model is called.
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

from bench.adapters import base, hy_mt2, index_translate, qwen_chat  # noqa: E402
from hub.prompts import PROMPT_VERSION, builder, units  # noqa: E402
from hub.prompts import encode as en  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.validate import cldr_plurals, ordinal_forms  # noqa: E402

ENGLISH = "{n, selectordinal, one{#st place} two{#nd place} few{#rd place} other{#th place}}"


def hints(english: str, locale: str, language: str | None = None) -> dict[str, str]:
    """Selector -> branch hint of the first block."""
    level = units.plan(parse(english, "arb"), locale, language)
    return {u.path[-1].split(":", 1)[1]: u.hint for u in level.units() if u.path}


class TableTests(unittest.TestCase):
    """The table agrees with the category tables."""

    def test_entries_cover_exactly_the_cldr_categories(self):
        """A language with an entry has one for each of its ordinal categories and no other."""
        for locale, table in ordinal_forms.WRITTEN.items():
            with self.subTest(locale=locale):
                self.assertEqual(set(table), set(cldr_plurals.ORDINAL[locale]))

    def test_samples_belong_to_their_category(self):
        """Where CLDR integer samples are kept, the number shown is one of them."""
        for locale, table in ordinal_forms.WRITTEN.items():
            for category, entry in table.items():
                sample = cldr_plurals.examples(locale, category, ordinal=True)
                # No kept samples (single-category languages, Spanish): nothing to compare.
                if sample is None:
                    continue
                numbers: set[int] = set()
                for part in sample.split(","):
                    low, _, high = part.strip().partition("-")
                    numbers |= set(range(int(low), int(high or low) + 1))
                with self.subTest(locale=locale, category=category):
                    self.assertIn(entry.sample, numbers)

    def test_every_form_has_a_place_for_the_number_and_a_ruleset(self):
        """Each form names its source ruleset; only the first is the unlabeled usual one."""
        for locale, table in ordinal_forms.WRITTEN.items():
            for category, entry in table.items():
                with self.subTest(locale=locale, category=category):
                    self.assertEqual(entry.forms[0].variant, "")
                    for form in entry.forms:
                        self.assertEqual(form.pattern.count("{n}"), 1)
                        self.assertTrue(form.ruleset.startswith("%digits-ordinal"))
                    self.assertTrue(all(f.variant for f in entry.forms[1:]))

    def test_cldr49_entries(self):
        """The four languages read from CLDR 49 RBNF: usual form first, as the source's plain ruleset points."""
        shown = {(loc, cat): [ordinal_forms.shown(e, f) for f in e.forms]
                 for loc in ("bn", "ru", "uk", "ur") for cat, e in ordinal_forms.WRITTEN[loc].items()}
        self.assertEqual(shown["bn", "two"], ["2য়"])
        self.assertEqual(shown["ru", "other"], ["2-й", "2-е", "2-я"])
        self.assertEqual(shown["uk", "few"], ["3-ій", "3-є", "3-я"])
        self.assertEqual(shown["uk", "other"], ["2-ий", "2-е", "2-а"])
        self.assertEqual(shown["ur", "other"], ["2واں", "2ویں", "2ویں"])
        # The Russian endings are Cyrillic: CLDR 49's plural ruleset writes a Latin "e", which is left out.
        self.assertTrue(all("e" not in form for form in shown["ru", "other"]))

    def test_convention_entries(self):
        """The five languages with the spelling in common use (owner ruling 2026-12-13): marked, and as written."""
        self.assertEqual(ordinal_forms.CONVENTION, frozenset({"de", "fa", "fil", "pl", "tr"}))
        self.assertTrue(ordinal_forms.CONVENTION <= set(ordinal_forms.WRITTEN))
        got = {loc: ordinal_forms.shown(ordinal_forms.written(loc, "other"), ordinal_forms.written(loc, "other").forms[0])
               for loc in ordinal_forms.CONVENTION}
        self.assertEqual(got, {"de": "2.", "pl": "2.", "tr": "2.", "fa": "2م", "fil": "ika-2"})

    def test_lookup(self):
        """Regional tags read the language; unknown locales, categories and =N have nothing."""
        self.assertEqual(ordinal_forms.written("pt_BR", "other"), ordinal_forms.written("pt", "other"))
        self.assertIsNone(ordinal_forms.written("sw", "other"))
        self.assertIsNone(ordinal_forms.written("fr", "few"))
        self.assertIsNone(ordinal_forms.written("fr", "=1"))


class HubHintTests(unittest.TestCase):
    """The branch hint sent with each ordinal branch."""

    def test_french_forms_and_variants(self):
        """French names 1er and 2e, with the feminine and plural spellings."""
        got = hints(ENGLISH, "fr")
        self.assertIn("In French the ordinal number in this form is written like 1er "
                      "(feminine: 1re; plural: 1ers; feminine plural: 1res).", got["one"])
        self.assertIn("written like 2e (feminine: 2e; plural: 2es; feminine plural: 2es).", got["other"])
        self.assertIn("1 only stands for the number", got["one"])

    def test_added_branch_names_its_form_too(self):
        """A category English lacks gets the counts and the written form."""
        got = hints("{n, selectordinal, other{#th place}}", "en")
        self.assertIn("which the English lacks", got["two"])
        self.assertIn("written like 2nd.", got["two"])

    def test_project_language_name(self):
        """The project's own name for the language is used in the sentence."""
        got = hints(ENGLISH, "pt", "Brazilian Portuguese")
        self.assertIn("In Brazilian Portuguese the ordinal number", got["other"])

    def test_hint_reaches_the_prompt(self):
        """The built user message carries the written form."""
        level = units.plan(parse(ENGLISH, "arb"), "nl")
        unit = [u for u in level.units() if u.path][-1]
        prompt = builder.PromptInput(en.encode(unit.items, md.ModeConfig()), "nl", {}, unit.hint)
        self.assertIn("written like 2e.", builder.DefaultAdapter().messages(prompt)[-1]["content"])

    def test_locale_without_entry_keeps_the_wording(self):
        """Swahili has no entry (its ordinal word follows the noun class): the hint is what it was before the table."""
        self.assertEqual(hints(ENGLISH, "sw")["other"],
                         'This is the "other" ordinal form for n. The English forms are: one, two, few, other.')

    def test_plural_blocks_are_unchanged(self):
        """A cardinal plural never gets an ordinal spelling."""
        got = hints("{n, plural, one{# file} other{# files}}", "fr")
        self.assertNotIn("written like", " ".join(got.values()))

    def test_prompt_version_bumped(self):
        """New wording, so values made with it are told apart."""
        self.assertNotIn(PROMPT_VERSION, ("1", "2", "3"))


class BenchInstructionTests(unittest.TestCase):
    """The ICU instruction lines of the benchmark adapters."""

    def test_english_line_follows_the_forms_line(self):
        """The written forms of each listed category come right after the block's rule."""
        lines = base.icu_instructions(ENGLISH, "it")
        self.assertEqual(len(lines), 3)
        self.assertIn("write exactly these forms", lines[1])
        self.assertEqual(lines[2], "In the selectordinal block for n, write the ordinal numbers this way: "
                                   "many like 8º (feminine: 8ª); other like 2º (feminine: 2ª). The digits shown "
                                   "only stand for the number: keep what the English uses for it.")

    def test_chinese_prompt_translates_the_labels(self):
        """The Chinese-language line uses Chinese variant labels."""
        line = base.icu_instructions(ENGLISH, "fr", "zh")[-1]
        self.assertIn("序数的写法", line)
        self.assertIn("one 写作 1er（阴性：1re；复数：1ers；阴性复数：1res）", line)
        self.assertNotIn("feminine", line)

    def test_every_variant_label_has_a_chinese_name(self):
        """A new label without a translation would put English into the Chinese prompt."""
        labels = {f.variant for t in ordinal_forms.WRITTEN.values() for e in t.values() for f in e.forms}
        self.assertLessEqual(labels - {""}, set(base._ICU_TEXT["zh"]["labels"]))

    def test_every_adapter_carries_the_line(self):
        """All three prompt formats send the written form."""
        for adapter, phrase in ((qwen_chat.QwenChatAdapter(), "one like 1er"),
                                (index_translate.IndexTranslateAdapter(), "one 写作 1er"),
                                (hy_mt2.HyMt2Adapter(), "one 写作 1er")):
            body = adapter.build("m", {}, {"english": ENGLISH, "icu": True}, "fr", adapter.default_mode,
                                 "structured").body
            self.assertIn(phrase, body["messages"][-1]["content"], adapter.name)

    def test_no_entry_or_no_ordinal_adds_nothing(self):
        """Swahili ordinals and French plurals keep the older lines."""
        self.assertEqual(len(base.icu_instructions(ENGLISH, "sw")), 2)
        self.assertEqual(len(base.icu_instructions("{n, plural, one{a} other{b}}", "fr")), 2)


if __name__ == "__main__":
    unittest.main()
