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
from hub.validate import ValidateContext, validate  # noqa: E402
from hub.write import baseline  # noqa: E402

CHECK = "icu.selector_overlap"
# The shape of contacts actionConfirmDeleteContactAvatars (bn), with Latin stand-in words.
EN = "{count, plural, =1{Delete 1 avatar?} =2{Delete both 2 avatars?} other{Delete all {count} avatars?}}"
BAD = ("{count, plural, =1{মুছবেন কি?} =2{দুটি মুছবেন কি?} "
       "one{সব {count} মুছবেন কি?} other{সব {count} মুছবেন কি?}}")
GOOD = "{count, plural, =1{মুছবেন কি?} =2{দুটি মুছবেন কি?} other{সব {count} মুছবেন কি?}}"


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
        """Bengali with =1 and =2 and no one is clean: "=1" is Flutter's one."""
        self.assertEqual([i for i in ids(EN, GOOD) if i.startswith("icu.")], [])
        # Without any =N the category is still required.
        en = "{n, plural, one{a} other{b}}"
        self.assertIn("icu.categories", ids(en, "{n, plural, other{ব}}"))


class ToolOutputTests(unittest.TestCase):
    """The tool must not produce what the check rejects."""

    def selectors(self, english, locale):
        """Selectors the translation of *english* gets from the unit plan."""
        return [b.selector for b in units.plan(parse(english, "arb"), locale).blocks[0].branches]

    def test_plan_adds_no_twin(self):
        """No "one" is added beside "=1" for Bengali or Russian."""
        self.assertEqual(self.selectors(EN, "bn"), ["=1", "=2", "other"])
        self.assertEqual(self.selectors(EN, "ru"), ["=1", "=2", "few", "many", "other"])

    def test_plan_drops_a_colliding_english_keyword(self):
        """An English source holding both does not carry the overlap into the translation."""
        self.assertEqual(self.selectors("{n, plural, =1{a} one{b} other{c}}", "de"), ["=1", "other"])

    def test_repair_adds_no_twin(self):
        """The add-plural-form repair adds few and many only."""
        ctx = ValidateContext(locale="ru", profile="arb")
        value = "{n, plural, =1{a} other{b}}"
        after = fixes.plural_fix(value, value, ctx).after
        self.assertNotIn("one{", after)
        self.assertIn("few{", after)

    def test_preview_uses_exact_text_for_the_keyword(self):
        """Bengali 0 shows the "=1" text, as the Flutter app would."""
        reply = answer({"id": 1, "op": "forms", "locale": "bn", "english": EN, "value": GOOD, "profile": "arb"})
        one = next(f for f in reply["forms"] if f["category"] == "one")
        self.assertIn("মুছবেন কি?", one["text"])
        self.assertNotIn("সব", one["text"])
        self.assertEqual(one["status"], "ok")


class LocationTests(unittest.TestCase):
    """Each finding names file, key and line."""

    def test_gate_line_text(self):
        """The commit gate's text line is file:line, key, locale."""
        item = baseline.Item("lib/l10n/app_bn.arb", "k", "bn", BAD,
                             next(f for f in found(EN, BAD) if f.check_id == CHECK), at_line=7)
        self.assertTrue(item.line().startswith("lib/l10n/app_bn.arb:7 k [bn] icu.selector_overlap: "))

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
