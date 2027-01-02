"""A ``one`` form asked for in place of an ARB ``=1`` keeps the singular wording.

Why (bugs: infra_translate_one_form_written_from_english_other): French
``=1{1 other record}`` was swapped for ``one`` and that form was asked from
English ``other`` ("{count} other records"), so a redo wrote plural wording
under ``one`` over the old singular ``=1``. Pinned here: what the request
sends for that form (fake engine, no model), and the write-time guard that
keeps an old singular wording against an engine value whose ``one`` is the
``other`` text. Temp folders only; no model runs.
"""
from __future__ import annotations

import contextlib
import dataclasses
import io
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import engine_cases as ec  # noqa: E402
import write_project as wp  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.prompts import units  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.write import singular_guard  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.cli import restore as restore_cli  # noqa: E402
from hub.cli import set as set_cli  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.l10n import configure, t  # noqa: E402
from hub.memory._common import value_hash  # noqa: E402
from hub.prompts import PROMPT_VERSION  # noqa: E402
from hub.spans.profiles import PROFILES, Profile  # noqa: E402
from hub.translate import runner, second_tries  # noqa: E402
from hub.translate.parking import HOLD_SINGULAR_KEPT, ParkingLot  # noqa: E402
from hub.write.commit import SINGULAR_LOST, RefusedWrite, commit_value, end_run, singular_refusal  # noqa: E402

# The contacts string of the report (statusLinkedWithCount).
EN = "Linked with {count, plural, =1{1 other record} other{{count} other records}}"


def branch_sources(english: str, locale: str) -> dict[str, tuple[str, str]]:
    """``{selector: (unit text, hint)}`` of the first block the request plan sends for *locale*."""
    block = units.plan(parse(english, "arb"), locale).blocks[0]
    return {b.selector: (b.level.unit.text, b.level.unit.hint) for b in block.branches}


class RequestTests(unittest.TestCase):
    """What goes to the model for a keyword asked for in place of "=1"."""

    def test_swapped_one_is_sent_singular_words_with_the_count(self):
        """French "one" (also shown for 0) is sent "{count} other record", never the plural "other" text."""
        sent = branch_sources(EN, "fr")
        self.assertNotIn("=1", sent)
        self.assertEqual(sent["one"][0], "{count} other record")
        self.assertEqual(sent["other"][0], "{count} other records")
        self.assertIn(units.SINGULAR_WITH_COUNT_HINT, sent["one"][1])
        # The hint names the English form it stands for and no longer says it comes from "other".
        self.assertIn('"=1"', sent["one"][1])
        self.assertNotIn("written from the English \"other\"", sent["one"][1])

    def test_same_for_the_other_reported_languages(self):
        """bn, fa, fil and hi were in the report: wherever "=1" is swapped, "one" is the singular source."""
        for locale in ("bn", "fa", "fil", "hi"):
            with self.subTest(locale=locale):
                sent = branch_sources(EN, locale)
                # Only where the plan swaps "=1" for "one"; a language keeping "=1" sends it as it is.
                if "one" in sent:
                    self.assertEqual(sent["one"][0], "{count} other record")
                else:
                    self.assertEqual(sent["=1"][0], "1 other record")

    def test_exact_one_language_keeps_the_english_form(self):
        """German "=1" is shown for 1 alone: it is asked for as it is, digit included."""
        self.assertEqual(branch_sources(EN, "de")["=1"][0], "1 other record")

    def test_fallback_to_other_without_a_single_digit(self):
        """No standalone digit to replace ("one record", "1 of 1"): the older "other" source stays."""
        for body in ("one other record", "1 of 1 records"):
            with self.subTest(body=body):
                english = "{count, plural, =1{" + body + "} other{{count} other records}}"
                sent = branch_sources(english, "fr")
                self.assertEqual(sent["one"][0], "{count} other records")
                self.assertNotIn(units.SINGULAR_WITH_COUNT_HINT, sent["one"][1])

    def test_count_already_in_the_exact_text(self):
        """An English "=1{{count} record}" is sent as it is: its words are singular and it writes the count."""
        sent = branch_sources("{count, plural, =1{{count} record} other{{count} records}}", "fr")
        self.assertEqual(sent["one"][0], "{count} record")

    def test_number_written_outside_keeps_the_older_source(self):
        """Count outside the block: no second count is put in; the plan is unchanged there."""
        sent = branch_sources("{n} {n, plural, =1{(1 file)} other{files}}", "ru")
        self.assertEqual(sent["one"][0], "files")

    def test_english_literal_one_is_sent_singular(self):
        """English "one{1 file}" in French: "{n} file", not the plural "{n} files"."""
        sent = branch_sources("{n, plural, one{1 file} other{{n} files}}", "fr")
        self.assertEqual(sent["one"][0], "{n} file")
        self.assertIn(units.SINGULAR_WITH_COUNT_HINT, sent["one"][1])

    def test_fake_engine_receives_the_singular_unit_and_value_assembles(self):
        """Ladder on a fake: the "one" call carries the singular words; the answer lands under "one"."""
        seen: list[str] = []

        def answer(call):
            # The unit text arrives encoded (placeholders as stand-ins); scripted French word for word.
            seen.append(call.unit_text)
            text = call.unit_text.replace("Linked with", "Lié avec")
            text = text.replace("other records", "autres dossiers").replace("other record", "autre dossier")
            return text
        result = LadderEngine(FakeBackend([answer] * 10)).translate(ec.request(EN, "arb", locale="fr"))
        # The singular unit went out, the plural one too, and no unit carried the English digit.
        self.assertTrue(any(s.endswith(" other record") for s in seen), seen)
        self.assertTrue(any(s.endswith(" other records") for s in seen), seen)
        self.assertFalse(any("1 other" in s for s in seen), seen)
        self.assertEqual(result.status, eb.OK, result.findings)
        self.assertEqual(result.value,
                         "Lié avec {count, plural, one{{count} autre dossier} other{{count} autres dossiers}}")


    def test_frame_unlike_other_keeps_the_older_source(self):
        """Review finding 1: the answer is checked against English "other"; a "=1" with another placeholder, tag
        or edge space than "other" would fail that check on every run, so "other" stays the source."""
        for exact in ("1 record from {source}", " 1 record", "1 record\nmore"):
            with self.subTest(exact=exact):
                english = "{count, plural, =1{" + exact + "} other{{count} records}}"
                self.assertEqual(branch_sources(english, "fr")["one"][0], "{count} records")

    def test_frame_is_judged_by_the_validators_parity(self):
        """Review: the old multiset frame passed tags that nest otherwise than in "other"; the answer then failed
        parity.pair_order on every run. The request now runs the validator's own comparison and keeps "other"."""
        english = "{count, plural, =1{<b><i>new</i> 1 record</b>} other{<i><b>new</b> {count} records</i>}}"
        block = parse(english, "arb").items[0]
        exact, other = block.branches[0].body, block.branches[1].body
        # The old check's view: the same tags, once each, so it let the singular source through.
        spans = lambda body: sorted((s.kind, s.text) for s in body.items if hasattr(s, "kind") and s.kind != "brace")
        self.assertEqual(spans(exact), spans(other))
        # The validator's view: the pairs nest otherwise, which it refuses.
        from hub.validate import ValidateContext, parity  # noqa: PLC0415
        found = parity.compare_level(other.items, exact.items, ValidateContext("fr", "arb"), (), None)
        self.assertIn("parity.pair_order", [f.check_id for f in found])
        self.assertFalse(units._same_frame(exact.items, other.items))
        self.assertEqual(branch_sources(english, "fr")["one"][0], "<i><b>new</b> {count} records</i>")
        # Control: the same tags nested as in "other" keep the singular source.
        same = "{count, plural, =1{<b>new</b> 1 record} other{<b>new</b> {count} records}}"
        self.assertEqual(branch_sources(same, "fr")["one"][0], "<b>new</b> {count} record")

    def test_nested_block_frame_counts_its_offset(self):
        """A nested block whose offset differs from "other"'s is a different frame (icu.skeleton), as the
        validator pairs blocks; the old check compared argument and type only."""
        inner_a = "{g, plural, offset:1 other{x}}"
        inner_b = "{g, plural, other{x}}"
        a = parse("{n, plural, =1{{n} record " + inner_a + "} other{{n} records " + inner_b + "}}", "arb").items[0]
        self.assertFalse(units._same_frame(a.branches[0].body.items, a.branches[1].body.items))
        b = parse("{n, plural, =1{{n} record " + inner_b + "} other{{n} records " + inner_b + "}}", "arb").items[0]
        self.assertTrue(units._same_frame(b.branches[0].body.items, b.branches[1].body.items))

    def test_swap_source_only_for_arb_cardinal(self):
        """Review finding 3: outside ARB "=1" stays beside an added "one", which is a plain added category."""
        english = "{count, plural, =1{1 record} other{{count} records}}"
        PROFILES["icu_review_test"] = Profile("icu_review_test", PROFILES["arb"].kinds)
        try:
            block = units.plan(parse(english, "icu_review_test"), "fr").blocks[0]
        finally:
            PROFILES.pop("icu_review_test", None)
        sent = {b.selector: b.level.unit.text for b in block.branches}
        self.assertEqual(sent.get("=1"), "1 record")
        self.assertEqual(sent.get("one"), "{count} records")

    def test_zero_and_two_hints_do_not_say_singular(self):
        """Review finding 3: a "zero" or "two" form keeps the words of 0 or 2, not "singular" ones."""
        self.assertEqual(units._with_count_hint("one"), units.SINGULAR_WITH_COUNT_HINT)
        self.assertIn("wording for 2", units._with_count_hint("two"))
        self.assertNotIn("singular", units._with_count_hint("zero"))

    def test_one_rule_for_keyword_and_exact_forms(self):
        """Review: the singular-or-own-number rule and the form's number come from one place (units.form_number),
        so a keyword and its "=N" twin get the same hint and the same digit is replaced."""
        from hub.validate import cldr_plurals  # noqa: PLC0415
        for exact, keyword in cldr_plurals.FLUTTER_TWINS.items():
            with self.subTest(exact=exact):
                self.assertEqual(units.form_number(exact), units.form_number(keyword))
                self.assertEqual(units._with_count_hint(exact), units._with_count_hint(keyword))
        self.assertEqual(units._with_count_hint("=1"), units.SINGULAR_WITH_COUNT_HINT)
        self.assertIn("wording for 0", units._with_count_hint("=0"))
        self.assertIsNone(units.form_number("few"))
        self.assertIsNone(units.form_number("other"))
        # Every hint path reads the same rule: the swapped form's hint ends with it, as the literal form's does.
        swapped = branch_sources(EN, "fr")["one"][1]
        literal = branch_sources("{n, plural, one{1 file} other{{n} files}}", "fr")["one"][1]
        self.assertTrue(swapped.endswith(units._with_count_hint("one")))
        self.assertTrue(literal.endswith(units._with_count_hint("one")))

    def test_keyword_with_own_digit_beside_outside_count_gets_the_rule(self):
        """Review finding 8: "one{(1 file)}" beside "{n}" in French is asked with the number-outside rule at once."""
        sent = branch_sources("{n} {n, plural, one{(1 file)} other{files}}", "fr")
        self.assertIn(units.NUMBER_OUTSIDE_HINT, sent["one"][1])
        # German "one" is 1 alone (not flagged), and a keyword without a digit is not flagged either.
        self.assertNotIn(units.NUMBER_OUTSIDE_HINT, branch_sources("{n} {n, plural, one{(1 file)} other{files}}",
                                                                   "de")["one"][1])
        self.assertNotIn(units.NUMBER_OUTSIDE_HINT, branch_sources("{n} {n, plural, one{file} other{files}}",
                                                                   "fr")["one"][1])

    def test_pound_count_unlike_other_keeps_the_older_source(self):
        """Review: "=1{1 record}" beside "other{# of # records}" gave "# record", refused by icu.hash_count on every
        run; a "#" count unlike "other" now asks from "other"."""
        sent = branch_sources("{n, plural, =1{1 record} other{# of # records}}", "fr")
        self.assertEqual(sent["one"][0], "# of # records")
        # The count already written ("#") but only once, beside two in "other": the same rule.
        sent = branch_sources("{n, plural, =1{# record} other{# of # records}}", "fr")
        self.assertEqual(sent["one"][0], "# of # records")
        # Equal counts keep the singular words.
        sent = branch_sources("{n, plural, =1{1 record} other{# records}}", "fr")
        self.assertEqual(sent["one"][0], "# record")

    def test_pound_count_inside_a_nested_select_counts(self):
        """A select inside the form still shows the plural's number for "#", so its counts must match per key."""
        english = "{n, plural, =1{1 {g, select, f{her} other{its}}} other{# {g, select, f{# hers} other{its}}}}"
        block = parse(english, "arb").items[0]
        bodies = {b.selector: b.body for b in block.branches}
        self.assertIsNone(units._singular_with_count(bodies["=1"], "=1", bodies["other"], "n"))
        same = parse(english.replace("f{# hers}", "f{hers}"), "arb").items[0]
        bodies = {b.selector: b.body for b in same.branches}
        self.assertIsNotNone(units._singular_with_count(bodies["=1"], "=1", bodies["other"], "n"))


# The report's before and after values (fr, statusLinkedWithCount).
BEFORE = ("Lié avec {count, plural, =1{1 autre enregistrement} one{{count} autres dossiers} "
          "other{{count} autres dossiers}}")
COLLAPSED = "Lié avec {count, plural, one{{count} autres dossiers} other{{count} autres dossiers}}"
SINGULAR = "Lié avec {count, plural, one{{count} autre dossier} other{{count} autres dossiers}}"


class GuardTests(unittest.TestCase):
    """``singular_guard.lost_singular`` on cached values from the report."""

    def test_report_value_is_caught(self):
        """The redo's value drops the only singular wording: flagged at count:one."""
        self.assertEqual(singular_guard.lost_singular(BEFORE, COLLAPSED, "arb", "fr"), ["count:one"])

    def test_singular_replacement_passes(self):
        """A "one" with words of its own replaces the old pair freely."""
        self.assertEqual(singular_guard.lost_singular(BEFORE, SINGULAR, "arb", "fr"), [])

    def test_nothing_to_lose(self):
        """Old "=1" already worded like "other" (digit read as the count), new key, removal, broken text."""
        same_words = "{n, plural, =1{1 dosya} other{{n} dosya}}"
        self.assertEqual(singular_guard.lost_singular(same_words, "{n, plural, one{{n} dosya} other{{n} dosya}}",
                                                      "arb", "fr"), [])
        self.assertEqual(singular_guard.lost_singular(None, COLLAPSED, "arb", "fr"), [])
        self.assertEqual(singular_guard.lost_singular(BEFORE, None, "arb", "fr"), [])
        self.assertEqual(singular_guard.lost_singular(BEFORE, "{count, plural, one{", "arb", "fr"), [])

    def test_new_value_without_the_pair_is_not_judged(self):
        """A value with no "=1" or "one" at all (Japanese) is not "worded like other"."""
        self.assertEqual(singular_guard.lost_singular("{n, plural, =1{1 file} other{{n} files}}",
                                                      "{n, plural, other{{n}件}}", "arb", "fr"), [])

    def test_nested_and_side_by_side_blocks(self):
        """Each block is judged at its own path and argument."""
        old = "{a, plural, =1{1 fichier} other{{a} fichiers}} {b, plural, =1{1 dossier} other{{b} dossiers}}"
        new = "{a, plural, one{{a} fichier} other{{a} fichiers}} {b, plural, one{{b} dossiers} other{{b} dossiers}}"
        self.assertEqual(singular_guard.lost_singular(old, new, "arb", "fr"), ["b:one"])
        nested_old = "{g, select, f{{n, plural, =1{1 amie} other{{n} amies}}} other{x}}"
        nested_new = "{g, select, f{{n, plural, one{{n} amies} other{{n} amies}}} other{x}}"
        self.assertEqual(singular_guard.lost_singular(nested_old, nested_new, "arb", "fr"), ["g:f/n:one"])


    def test_not_judged_where_one_is_one_alone_or_outside_arb(self):
        """Review finding 2: Turkish "one" is 1 alone, so "Bir dosya" becoming "{n} dosya" reads right; non-ARB and
        an unknown language are not judged either."""
        old = "{n, plural, =1{Bir dosya} other{{n} dosya}}"
        new = "{n, plural, one{{n} dosya} other{{n} dosya}}"
        self.assertEqual(singular_guard.lost_singular(old, new, "arb", "tr"), [])
        self.assertEqual(singular_guard.lost_singular(BEFORE, COLLAPSED, "generic", "fr"), [])
        self.assertEqual(singular_guard.lost_singular(BEFORE, COLLAPSED, "arb", ""), [])

    def test_not_judged_when_the_english_words_one_like_other(self):
        """Review finding 2: an English whose "=1" says only the count gives the translation no own words to keep."""
        plain = "Linked with {count, plural, =1{{count} other records} other{{count} other records}}"
        self.assertEqual(singular_guard.lost_singular(BEFORE, COLLAPSED, "arb", "fr", plain), [])
        self.assertEqual(singular_guard.lost_singular(BEFORE, COLLAPSED, "arb", "fr", EN), ["count:one"])

    def test_number_word_singular_is_still_guarded(self):
        """Pinned limit: Bengali "=1{একটি ফাইল}" writes 1 as a number word, and the right new "one" matches "other"
        ("{n}টি ফাইল"). No rule over the strings can tell that from a lost singular, so the guard refuses it and the
        runner holds the answer on Problems, where a person saves it with Edit."""
        old = "{n, plural, =1{একটি ফাইল} other{{n}টি ফাইল}}"
        new = "{n, plural, one{{n}টি ফাইল} other{{n}টি ফাইল}}"
        self.assertEqual(singular_guard.lost_singular(old, new, "arb", "bn", "{n, plural, =1{1 file} other{{n} files}}"),
                         ["n:one"])

    def test_same_argument_blocks_pair_by_order(self):
        """Review finding 4: two blocks on one argument at one level were one key, so the second was judged alone."""
        old = "{n, plural, =1{1 fichier} other{{n} fichiers}} / {n, plural, =1{1 dossier} other{{n} dossiers}}"
        new = "{n, plural, one{{n} fichiers} other{{n} fichiers}} / {n, plural, one{{n} dossier} other{{n} dossiers}}"
        self.assertEqual(singular_guard.lost_singular(old, new, "arb", "fr"), ["n:one"])
        fixed = "{n, plural, one{{n} fichier} other{{n} fichiers}} / {n, plural, one{{n} dossier} other{{n} dossiers}}"
        self.assertEqual(singular_guard.lost_singular(old, fixed, "arb", "fr"), [])


class WriteTests(unittest.TestCase):
    """``commit_value`` refuses an engine value that loses the singular wording; the old text stays."""

    def setUp(self):
        """A temp ARB-profile project whose French value is the report's "before"."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, {"k": EN}, {"fr": {"k": BEFORE}}, profile="arb")

    def tearDown(self):
        """Close the runs and remove the temp folder."""
        self._tmp.cleanup()

    def stored(self) -> str:
        """The French value on disk."""
        return wp.locale_values(self.project, "fr")["k"]

    def test_engine_write_refused_and_old_text_kept(self):
        """The redo's value is refused with singular_wording_lost; the file is unchanged."""
        with self.assertRaises(RefusedWrite) as ctx:
            commit_value(self.project, wp.ref("fr"), "k", "fr", COLLAPSED, wp.engine(), run_id="r-engine")
        end_run("r-engine")
        self.assertEqual(ctx.exception.reasons, [SINGULAR_LOST])
        self.assertEqual(self.stored(), BEFORE)

    def test_engine_singular_value_written(self):
        """A "one" with singular words passes the guard (and the checks) and is written."""
        done = commit_value(self.project, wp.ref("fr"), "k", "fr", SINGULAR, wp.engine(), run_id="r-ok")
        end_run("r-ok")
        self.assertTrue(done.changed)
        self.assertEqual(self.stored(), SINGULAR)

    def test_owner_is_not_guarded(self):
        """The owner's own edit is a person's call: written as typed."""
        commit_value(self.project, wp.ref("fr"), "k", "fr", COLLAPSED, wp.owner(), run_id="r-owner")
        end_run("r-owner")
        self.assertEqual(self.stored(), COLLAPSED)


    def test_english_changed_since_the_old_text_is_not_guarded(self):
        """Review finding 2: the old text answered another English; keeping it would block the update for good."""
        commit_value(self.project, wp.ref("fr"), "k", "fr", SINGULAR, wp.engine(), run_id="r-seed")
        end_run("r-seed")
        # The newest record now holds the English it was written for; then the English moves on, and the file
        # holds the old singular text again (as after a hand restore).
        (Path(self.project.root) / wp.SOURCE).write_bytes(wp.dump({"k": EN.replace("Linked", "Joined")}))
        (Path(self.project.root) / wp.PATTERN.replace("{file_tag}", "fr")).write_bytes(wp.dump({"k": BEFORE}))
        done = commit_value(self.project, wp.ref("fr"), "k", "fr", COLLAPSED, wp.engine(), run_id="r-new")
        end_run("r-new")
        self.assertTrue(done.changed)

    def test_no_recorded_history_counts_as_unchanged_english(self):
        """Pinned limit: an old text the tool never recorded (typed by hand, imported) has no known English, so it
        counts as written for the current English and stays guarded; the answer is held for a person instead."""
        from hub.memory import levels as lv, provenance as prov  # noqa: PLC0415
        from hub.memory._common import StringId  # noqa: PLC0415
        sid = StringId(wp.ref("fr").path, "k", "fr")
        self.assertEqual(lv.LevelStore.for_project(Path(self.project.root)).history(sid), [])
        self.assertIsNone(prov.latest(Path(self.project.root), sid))
        self.assertEqual(singular_refusal(self.project, wp.ref("fr"), "k", "fr", COLLAPSED), ["count:one"])

    def test_provenance_tells_the_old_english_when_levels_cannot(self):
        """Review: with no source hash in the level history, the provenance record that wrote the old text names
        the English it answered; a changed English then lets the update through, as the level history would."""
        from hub.memory import provenance as prov  # noqa: PLC0415
        from hub.memory._common import StringId, value_hash  # noqa: PLC0415
        sid = StringId(wp.ref("fr").path, "k", "fr")
        root = Path(self.project.root)
        # The old text was written for another English (provenance only; no level record carries a source hash).
        prov.record(root, sid, wp.engine(), BEFORE, None, "r-old", source_hash=value_hash(EN.replace("Linked", "Joined")))
        self.assertEqual(singular_refusal(self.project, wp.ref("fr"), "k", "fr", COLLAPSED), [])
        # Written for this very English: still guarded.
        prov.record(root, sid, wp.engine(), BEFORE, None, "r-same", source_hash=value_hash(EN))
        self.assertEqual(singular_refusal(self.project, wp.ref("fr"), "k", "fr", COLLAPSED), ["count:one"])

    def test_preview_decision_matches_the_write(self):
        """commit.singular_refusal (preview) says what commit_value would refuse, without writing."""
        self.assertEqual(singular_refusal(self.project, wp.ref("fr"), "k", "fr", COLLAPSED), ["count:one"])
        self.assertEqual(singular_refusal(self.project, wp.ref("fr"), "k", "fr", SINGULAR), [])
        self.assertEqual(self.stored(), BEFORE)


    def test_history_is_read_only_when_wording_is_lost(self):
        """Review: the old text's English was looked up for every string, reading the whole provenance file."""
        from hub.write import commit  # noqa: PLC0415
        looked: list = []
        original = commit._previous_source

        def counting(*args):
            looked.append(args)
            return original(*args)
        commit._previous_source = counting
        try:
            self.assertEqual(singular_refusal(self.project, wp.ref("fr"), "k", "fr", SINGULAR), [])
            self.assertEqual(looked, [])
            self.assertEqual(singular_refusal(self.project, wp.ref("fr"), "k", "fr", COLLAPSED), ["count:one"])
            self.assertEqual(len(looked), 1)
        finally:
            commit._previous_source = original


class HoldTests(unittest.TestCase):
    """Review findings 2 and 9: a refused answer is held, not sent again, and said in plain words with its fix."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A temp ARB-profile project with the report's French value, and its one work item (named key)."""
        # These tests are about a text no run sends again, so its first second try counts as made (hub.translate.
        # second_tries; test_second_tries covers the tries themselves).
        used = mock.patch.object(second_tries, "context_used", return_value=True)
        used.start()
        self.addCleanup(used.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, {"k": EN}, {"fr": {"k": BEFORE}}, profile="arb")
        self.item = self.plan(keys=["k"]).items[0]

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def plan(self, **kw):
        """A run plan for French texts, translated ones included (a redo)."""
        return runner.plan_run(self.project, locales=["fr"], settings=es.resolve({}), model_for=lambda _l: "m:1",
                               levels=("missing", "failed", "outdated", "translated"), **kw)

    def result(self, value):
        """An ok ladder result carrying *value*."""
        return eb.TranslateResult(value, [], 1, eb.OK, None, {}, 1, {"prompt_version": PROMPT_VERSION})

    def test_refused_answer_is_parked_held_and_listed(self):
        """Parked with HOLD_SINGULAR_KEPT and a plain sentence; the next run holds it with the answer as draft."""
        lot = ParkingLot.for_project(self.project.root)
        outcome, detail = runner._settle(self.project, self.item, self.result(COLLAPSED), lot, "r-1")
        end_run("r-1")
        self.assertEqual(outcome, runner.PARKED)
        self.assertNotIn("singular_wording_lost", detail)
        self.assertIn("Problems", detail)
        self.assertEqual(wp.locale_values(self.project, "fr")["k"], BEFORE)
        park = lot.records()[-1]
        self.assertEqual(park["hold"], HOLD_SINGULAR_KEPT)
        self.assertTrue(runner.held_reason(park, EN, "m:1"))
        plan = self.plan()
        self.assertEqual([i.key for i in plan.items], [])
        self.assertEqual([(h["key"], h["why"], h["draft"]) for h in plan.held], [("k", HOLD_SINGULAR_KEPT, COLLAPSED)])

    def test_preview_holds_the_row_in_plain_words(self):
        """A preview row is held with the sentence, never the raw code, so Accept is never offered for it."""
        kept: list = []
        outcome, detail = runner._keep(self.project, self.item, self.result(COLLAPSED), kept)
        self.assertEqual(outcome, runner.REFUSED)
        self.assertEqual(kept[0]["status"], runner.PREVIEW_HELD)
        self.assertEqual(kept[0]["reason"], detail)
        self.assertNotIn("singular_wording_lost", detail)
        # Review: a preview parks nothing, so its sentence is its own and names a fix that exists: translating the
        # text, which is what lists it on Problems.
        self.assertEqual(detail, t("engine.run.preview.singular_kept"))
        self.assertNotEqual(detail, t("engine.run.singular_kept"))
        self.assertIn("Translate tab", detail)
        self.assertEqual(ParkingLot.for_project(self.project.root).records(), [])

    def test_notice_per_hold_code(self):
        """The end-of-run notice names each hold with its own code (each worded with its fix on screen)."""
        plan = self.plan()
        plan.held = [{"why": HOLD_SINGULAR_KEPT}, {"why": "plural_number_outside"}, {"why": HOLD_SINGULAR_KEPT}]
        said = []
        original = run_cli.causes.report
        run_cli.causes.report = lambda code, **kw: said.append((code, kw.get("count")))
        try:
            run_cli._report_held(plan)
        finally:
            run_cli.causes.report = original
        self.assertEqual(said, [(runner.HELD_SHARED, 1), (runner.HELD_SINGULAR, 2)])

    def test_park_pins_the_kept_text(self):
        """The park stores the hash of the text the refusal kept, so Accept as Is can tell a later change."""
        from hub.memory._common import value_hash  # noqa: PLC0415
        lot = ParkingLot.for_project(self.project.root)
        runner._settle(self.project, self.item, self.result(COLLAPSED), lot, "r-pin")
        end_run("r-pin")
        self.assertEqual(lot.records()[-1]["previous_hash"], value_hash(BEFORE))


# Accept as Is: the old text with its own singular words (it passes every check, so Undo can put it back), and a
# text someone saved after the park.
OLD = SINGULAR
EDITED = "Lié avec {count, plural, one{{count} autre fiche} other{{count} autres fiches}}"


class AcceptHeldTests(unittest.TestCase):
    """``set --accept-held`` (Problems' Accept as Is): the held answer written by the owner's one click.

    For a language whose words for 1 rightly match "other" (Bengali "{n}টি ফাইল") the refused answer is right,
    and a person keeps it with one click. The write is the owner's (no singular guard, every validator still runs),
    keeps a backup with Undo, and is refused when there is no such held answer or the English or the text on disk
    changed since the park.
    """

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A registered, approved ARB-profile project with the report's French text and its answer held."""
        # These tests are about a text no run sends again, so its first second try counts as made (hub.translate.
        # second_tries; test_second_tries covers the tries themselves).
        used = mock.patch.object(second_tries, "context_used", return_value=True)
        used.start()
        self.addCleanup(used.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, {"k": EN}, {"fr": {"k": OLD}}, profile="arb")
        self.hub = self.tmp / "hub"
        self.backups = self.tmp / "backups"
        self.name = wp.approve(self.hub, self.project)
        self.lot = ParkingLot.for_project(self.project.root)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def hold(self, english: str = EN, previous: str | None = OLD, answer: str = COLLAPSED) -> None:
        """Park *answer* as the run does after the singular refusal (runner.park_singular_kept)."""
        from hub.memory._common import StringId  # noqa: PLC0415
        runner.park_singular_kept(self.lot, StringId(wp.ref("fr").path, "k", "fr"), english, answer, attempts=1,
                                  model="m:1", prompt_version=PROMPT_VERSION, run_id="r-park", model_digest=None,
                                  previous=previous)

    def accept(self, *extra: str) -> tuple[int, str, str]:
        """Run ``set --accept-held --json`` for the French text; returns (exit code, stdout, stderr)."""
        return wp.run_cli(set_cli, ["--settings-dir", str(self.hub), self.name, "k", "fr", "--accept-held",
                                    "--backup-root", str(self.backups), "--json", *extra])

    def stored(self) -> str:
        """The French text on disk."""
        return wp.locale_values(self.project, "fr")["k"]

    def test_writes_the_held_answer_as_the_owner_and_undo_puts_the_old_text_back(self):
        """The answer is written (owner provenance, protected); set.v1 names the run restore undoes."""
        import json  # noqa: PLC0415
        from hub.memory._common import StringId  # noqa: PLC0415
        from hub.memory.protected import ProtectedStore  # noqa: PLC0415
        self.hold()
        code, out, err = self.accept()
        self.assertEqual(code, set_cli.EXIT_OK, out + err)
        doc = json.loads(out)
        self.assertEqual((doc["schema"], doc["changed"], doc["removed"]), ("set.v1", True, False))
        self.assertTrue(doc["backup_run"].startswith("set-"))
        self.assertIn("Saved the held answer for k [fr]", doc["summary"])
        self.assertEqual(self.stored(), COLLAPSED)
        # An owner value: protected from the next machine run, like any text a person saved.
        sid = StringId(wp.ref("fr").path, "k", "fr")
        self.assertEqual(ProtectedStore.for_project(self.project.root).protection(sid).tier, "manual")
        # The screen's Undo: restore of exactly that run, protected texts included (the person's own write).
        code, out, err = wp.run_cli(restore_cli, ["--settings-dir", str(self.hub), self.name, "--run", doc["backup_run"],
                                                  "--apply", "--include-protected", "--json",
                                                  "--backup-root", str(self.backups)])
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.stored(), OLD)

    def test_no_held_answer_is_refused(self):
        """No park, or a park of another hold: nothing to accept, nothing written, and the line names Edit."""
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("has no held answer", out)
        self.assertIn("Edit", out)
        from hub.memory._common import StringId  # noqa: PLC0415
        # A number-outside park keeps an answer known to be wrong: it is never accepted as is.
        self.lot.park(StringId(wp.ref("fr").path, "k", "fr"), EN, "findings", (), attempts=2, model="m:1",
                      prompt_version=PROMPT_VERSION, run_id="r-x", answer=COLLAPSED, hold="plural_number_outside")
        self.assertEqual(self.accept()[0], set_cli.EXIT_REFUSED)
        self.assertEqual(self.stored(), OLD)

    def test_newest_park_decides(self):
        """A later park of the same text without a hold replaces the held one: nothing to accept."""
        from hub.memory._common import StringId  # noqa: PLC0415
        self.hold()
        self.lot.park(StringId(wp.ref("fr").path, "k", "fr"), EN, "findings", (), attempts=2, model="m:1",
                      prompt_version=PROMPT_VERSION, run_id="r-later")
        self.assertEqual(self.accept()[0], set_cli.EXIT_REFUSED)
        self.assertEqual(self.stored(), OLD)

    def test_english_changed_since_the_park_is_refused(self):
        """The answer was made for another English: it is not written."""
        self.hold(english=EN.replace("Linked", "Joined"))
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("English of k changed", out)
        self.assertEqual(self.stored(), OLD)

    def test_text_changed_since_the_park_is_refused(self):
        """Someone saved the text after the park: the answer is not written over it."""
        self.hold()
        (Path(self.project.root) / wp.PATTERN.replace("{file_tag}", "fr")).write_bytes(wp.dump({"k": EDITED}))
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("changed since the answer was held", out)
        self.assertEqual(self.stored(), EDITED)

    def test_park_without_a_pin_and_no_history_is_refused(self):
        """Review: a park from before previous_hash was judged by the English alone, so a later hand edit was
        overwritten. With no provenance record from before the park nothing is written, and Write by Hand is named.
        The other stand-in cases (a record before the park, a later save or write) are in test_accept_held_pins."""
        self.hold(previous=None)
        self.assertIsNone(self.lot.records()[-1]["previous_hash"])
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("Write by Hand", out)
        self.assertEqual(self.stored(), OLD)

    def test_validators_still_run(self):
        """An owner write is not guarded for singular words, but a damaged answer is still refused."""
        self.hold(answer="Lié avec {count, plural, one{autres dossiers} other{{count} autres dossiers")
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED, out)
        self.assertIn("Refused", out)
        self.assertEqual(self.stored(), OLD)

    def test_unapproved_project_is_refused(self):
        """Write approval applies as for every set: nothing is written into a project not approved."""
        from hub.settings import register  # noqa: PLC0415
        self.hold()
        register.set_approval(self.hub, self.name, False)
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("not approved yet", out)
        self.assertEqual(self.stored(), OLD)

    def test_held_line_prints_a_command_that_runs(self):
        """Review: the held line printed "set <project> ...", which could not be run. Its command names this Python,
        the entry script, the settings folder, the project and the file, and set accepts it as printed. It names the
        held answer by --answer-hash and the line shows that answer; another hash is refused."""
        self.hold()
        plan = runner.plan_run(self.project, locales=["fr"], settings=es.resolve({}), model_for=lambda _l: "m:1",
                               levels=("missing", "failed", "outdated", "translated"))
        self.assertEqual([h["why"] for h in plan.held], [HOLD_SINGULAR_KEPT])
        # The printed line is built from the rows with the text on disk and its hash (held_with_current).
        row = run_cli.held_with_current(plan)[0]
        command = run_cli.accept_held_command(self.name, row, str(self.hub))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            run_cli._print_estimate(dataclasses.replace(plan, project=dataclasses.replace(plan.project,
                                                                                          name=self.name)),
                                    str(self.hub))
        self.assertIn("keep it with this command: " + command, out.getvalue())
        self.assertNotIn("<project>", out.getvalue())
        self.assertTrue(run_cli.ENTRY_SCRIPT.is_file(), run_cli.ENTRY_SCRIPT)
        self.assertIn(sys.executable, command)
        self.assertIn(str(run_cli.ENTRY_SCRIPT), command)
        # The answer the command writes is on the line, and its hash travels with the command.
        self.assertIn('The new text is "' + COLLAPSED + '"', out.getvalue())
        self.assertIn("--answer-hash " + value_hash(COLLAPSED), command)
        # The words after the entry script, unquoted, as the shell hands them over; --settings-dir comes first.
        argv = [str(self.hub.resolve()), "set", self.name, "k", "fr", "--accept-held",
                "--answer-hash", value_hash(COLLAPSED), "--current-hash", value_hash(OLD), "--resource", row["resource"]]
        self.assertEqual(command, run_cli._command_line(
            [sys.executable, str(run_cli.ENTRY_SCRIPT), "--settings-dir", *argv]))
        words = ["--settings-dir", argv[0], *argv[2:], "--backup-root", str(self.backups)]
        # The same command with the hash of an answer the line did not show writes nothing.
        wrong = [value_hash("another answer") if w == value_hash(COLLAPSED) else w for w in words]
        code, said, err = wp.run_cli(set_cli, wrong)
        self.assertEqual(code, set_cli.EXIT_REFUSED, said + err)
        self.assertEqual(self.stored(), OLD)
        code, said, err = wp.run_cli(set_cli, words)
        self.assertEqual(code, 0, said + err)
        self.assertEqual(self.stored(), COLLAPSED)

    def test_command_line_quoting(self):
        """PowerShell: a space, "$" or quote stays literal, and a quoted program is started with "&"."""
        self.assertEqual(run_cli._command_line(["C:\\py\\python.exe", "set", "a.b", "fr"], windows=True),
                         "C:\\py\\python.exe set a.b fr")
        self.assertEqual(run_cli._command_line(["C:\\My Py\\python.exe", "it's $x"], windows=True),
                         "& 'C:\\My Py\\python.exe' 'it''s $x'")
        self.assertEqual(run_cli._command_line(["/usr/bin/python3", "a b"], windows=False), "/usr/bin/python3 'a b'")

    def test_other_write_options_are_usage_errors(self):
        """The value comes from the park: a typed value or another write option is a usage error."""
        self.hold()
        for extra in (["--remove"], ["--keep-as-is"], ["--accept-finding", "x", "--reason", "y"]):
            with self.subTest(extra=extra):
                self.assertEqual(self.accept(*extra)[0], set_cli.EXIT_USAGE)
        code, _out, _err = wp.run_cli(set_cli, ["--settings-dir", str(self.hub), self.name, "k", "fr", "typed",
                                                "--accept-held", "--backup-root", str(self.backups)])
        self.assertEqual(code, set_cli.EXIT_USAGE)
        self.assertEqual(self.stored(), OLD)


if __name__ == "__main__":
    unittest.main()
