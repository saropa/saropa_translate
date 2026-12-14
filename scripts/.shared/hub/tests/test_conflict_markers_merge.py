"""Resolve Conflict: plural branches are merged and joiner whitespace follows English (contacts' app_bn.arb).

Why: with "ours" kept for a plural/ICU key, the other side's "=1" (singular) branch was dropped (12 keys of
app_bn.arb), and the joiners ``narrativeListJoiner`` (English ", ") and ``narrativeClauseJoiner`` (English "; ")
kept ours "," / ";" without the trailing space. These tests pin that each plural branch survives from the side
that has it and that the side whose edge whitespace matches English wins. Synthetic ARB in a temp folder; no model.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.write import conflict_markers as engine  # noqa: E402

PLURAL_EN = "{count, plural, =1{1 family member} other{{count} family members}}"
ENGLISH = {
    "familyCount": PLURAL_EN,
    "dayLabel": "{count, plural, =1{tomorrow} other{in {count} days}}",
    "narrativeListJoiner": ", ",
    "narrativeClauseJoiner": "; ",
    "close": "Close",
}
DE = "l10n/bundle.l10n.de.json"


def _arb(body: str) -> str:
    """A German file whose middle is a conflict *body* (stash-pop labels, as in contacts)."""
    return '{\n  "close": "Schließen",\n' + body + '  "tail": "Ende"\n}\n'


def _conflict(ours: str, theirs: str) -> str:
    """One conflict block with the ours side and the theirs side as member lines."""
    return f"<<<<<<< Updated upstream\n{ours}=======\n{theirs}>>>>>>> Stashed changes\n"


class MergeTests(unittest.TestCase):
    """Plan of a synthetic contacts-style German file."""

    def plan(self, text: str, locale: str = "de"):
        """The plan the engine makes for *locale* (German by default) written as *text* (profile arb: ICU parsed)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = wp.make_project(Path(tmp.name), ENGLISH, {locale: {}}, profile="arb")
        path = DE.replace(".de.", f".{locale}.")
        (Path(project.root) / path).write_bytes(text.encode("utf-8"))
        return engine.preview(project, path).plan

    def test_split_plural_reads_branches_in_order(self):
        """The helper keeps prefix, head, branch order (nested braces intact) and suffix."""
        split = engine._split_plural("Vor {n, plural, =1{ein {x}} other{# viele}} Ende")
        self.assertEqual(split[0], "Vor ")
        self.assertEqual(split[2], [("=1", "ein {x}"), ("other", "# viele")])
        self.assertEqual(split[3], " Ende")
        self.assertIsNone(engine._split_plural("kein Plural {name}"))

    def test_other_sides_singular_branch_is_kept_when_ours_wins(self):
        """Ours has only "other"; theirs adds "=1". Whichever side wins, the merged text has both branches."""
        ours = '  "dayLabel": "{count, plural, other{in {count} Tagen}}",\n'
        theirs = '  "dayLabel": "{count, plural, =1{morgen} other{in {count} Tage}}",\n'
        merged = json.loads(self.plan(_arb(_conflict(ours, theirs))).updated)["dayLabel"]
        self.assertIn("=1{morgen}", merged)
        self.assertIn("other{", merged)
        # The singular stays first, as on the side that wrote it.
        self.assertLess(merged.index("=1{"), merged.index("other{"))

    def test_both_orientations_keep_every_branch(self):
        """Swapping the sides (theirs kept) still keeps the branch only ours has."""
        a = '  "familyCount": "{count, plural, =1{1 Familienmitglied} other{{count} Familienmitglieder}}",\n'
        b = '  "familyCount": "{count, plural, other{{count} Mitglieder}}",\n'
        for ours, theirs in ((a, b), (b, a)):
            merged = json.loads(self.plan(_arb(_conflict(ours, theirs))).updated)["familyCount"]
            self.assertIn("=1{1 Familienmitglied}", merged)
            self.assertIn("other{", merged)

    def test_chosen_branch_wins_when_both_have_it(self):
        """A selector both sides have is not duplicated: the kept side's text stands."""
        ours = '  "dayLabel": "{count, plural, =1{morgen} other{in {count} Tagen}}",\n'
        theirs = '  "dayLabel": "{count, plural, =1{demain} other{in {count} Jours}}",\n'
        merged = json.loads(self.plan(_arb(_conflict(ours, theirs))).updated)["dayLabel"]
        self.assertEqual(merged.count("=1{"), 1)
        self.assertEqual(merged.count("other{"), 1)
        self.assertIn("morgen", merged)

    def test_exact_singular_replaces_keyword_twin_of_the_kept_side(self):
        """Real shape (contacts app_bn.arb, 13 keys): ours has one/other, theirs =1/one/other; "=1" must survive.

        Flutter reads "=1" and "one" as one form, so the merged block may hold only one of them: the explicit "=1"
        replaces the kept side's "one" (the validator fails a block with both). Pins both orientations and a second
        key whose kept side has the "=1" already (its "one" twin from the other side is not added back).
        """
        ours = ('  "familyCount": "{count, plural, one{{count} সদস্য} other{{count} সদস্যরা}}",\n'
                '  "dayLabel": "{count, plural, =1{{count} দিন} other{{count} দিনে}}",\n')
        theirs = ('  "familyCount": "{count, plural, =1{{count} সদস্য} one{{count} সদস্য} other{{count} সদস্যরা}}",\n'
                  '  "dayLabel": "{count, plural, =1{{count} দিন} one{{count} দিন} other{{count} দিনে}}",\n')
        for a, b in ((ours, theirs), (theirs, ours)):
            plan = self.plan(_arb(_conflict(a, b)), "bn")
            data = json.loads(plan.updated)
            for key in ("familyCount", "dayLabel"):
                value = data[key]
                self.assertEqual(value.count("=1{"), 1, value)
                # No "one" beside "=1": that pair is one form in Flutter and fails the validator.
                self.assertNotIn(" one{", value, value)
                self.assertIn("other{", value, value)
            # familyCount: the kept "one" moved to "=0" (Bengali "one" also covers 0), "=1" follows it.
            self.assertTrue(data["familyCount"].startswith("{count, plural, =0{"), data["familyCount"])
            self.assertIn("} =1{", data["familyCount"])
            # dayLabel: the kept side wrote no "one" at all, so there is nothing to move: "=1" stays first.
            self.assertTrue(data["dayLabel"].startswith("{count, plural, =1{"), data["dayLabel"])

    def _hard(self, key: str, value: str, locale: str = "bn") -> list[str]:
        """Check ids of the HARD validator findings of *value* against the English text of *key*."""
        from hub.validate import HARD, ValidateContext, validate
        return [f.check_id for f in validate(ENGLISH[key], value, ValidateContext(locale=locale, profile="arb"))
                if f.severity == HARD]

    def test_fixed_number_singular_gets_zero_from_replaced_one_and_passes_validator(self):
        """Real shape (13 contacts keys): the "=1" text names a fixed number ("one day"), Bengali "one" also covers 0.

        Without the rule the merged "=1{one day} other{...}" is shown for 0 and the validator hard-fails it
        (icu.exact_form_shared). The kept "one" text must become "=0" so 0 reads as before, "=1" is the other side's
        singular, and no "one" stays beside "=1" (selector_overlap). Both orientations.
        """
        kept = '  "dayLabel": "{count, plural, one{{count} দিন} other{{count} দিনে}}",\n'
        other = '  "dayLabel": "{count, plural, =1{এক দিন} one{{count} দিন} other{{count} দিনে}}",\n'
        for a, b in ((kept, other), (other, kept)):
            plan = self.plan(_arb(_conflict(a, b)), "bn")
            value = json.loads(plan.updated)["dayLabel"]
            self.assertEqual(value, "{count, plural, =0{{count} দিন} =1{এক দিন} other{{count} দিনে}}")
            self.assertEqual(self._hard("dayLabel", value), [])
            self.assertEqual(plan.needs_person, ())

    def test_no_zero_added_where_one_is_not_shown_for_zero(self):
        """German "one" is 1 only: the "=1" replaces "one" and no "=0" is invented (the rule needs a real spread)."""
        ours = '  "dayLabel": "{count, plural, one{{count} Tag} other{{count} Tage}}",\n'
        theirs = '  "dayLabel": "{count, plural, =1{ein Tag} one{{count} Tag} other{{count} Tage}}",\n'
        merged = json.loads(self.plan(_arb(_conflict(ours, theirs)), "de").updated)["dayLabel"]
        self.assertNotIn("=0{", merged)
        self.assertIn("=1{ein Tag}", merged)

    def test_joiners_prefer_the_side_matching_english_whitespace(self):
        """Ours "," / ";" lose to theirs ", " / "; " (English has the trailing space); no person needed."""
        ours = '  "narrativeListJoiner": ",",\n  "narrativeClauseJoiner": ";",\n'
        theirs = '  "narrativeListJoiner": ", ",\n  "narrativeClauseJoiner": "; ",\n'
        plan = self.plan(_arb(_conflict(ours, theirs)))
        merged = json.loads(plan.updated)
        self.assertEqual((merged["narrativeListJoiner"], merged["narrativeClauseJoiner"]), (", ", "; "))
        self.assertEqual(plan.needs_person, ())

    def test_joiner_ours_kept_when_ours_matches_english(self):
        """The rule is English whitespace, not "theirs": ours ", " beats theirs ","."""
        ours = '  "narrativeListJoiner": ", ",\n'
        theirs = '  "narrativeListJoiner": ",",\n'
        plan = self.plan(_arb(_conflict(ours, theirs)))
        self.assertEqual(json.loads(plan.updated)["narrativeListJoiner"], ", ")


if __name__ == "__main__":
    unittest.main()
