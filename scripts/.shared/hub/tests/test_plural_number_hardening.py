"""Plural forms with a fixed number: request, check and retry agree; the repair builds ``one`` only when safe.

Why (owner-approved hardening and feature, plans/history/2026.12/2026.12.03):

* A model that wrote "(1 файл)" into an ARB ``=1`` form beside a count written
  outside the block failed ``icu.exact_form_shared`` on every run, because the
  request never said what the check wants and nothing bounded the resends.
  These tests pin the request hint, the one retry naming the defect, the
  matching retry line, and the run plan that holds a text whose same request
  already parked for that reason alone (listed with what to do).
* ``own_number_at(standalone=True)`` decides where the repair may put the count
  in place of a digit. Digits of every script are read; anything that could
  make "21" read wrong (decimals, grouping, ordinal and inflecting suffixes,
  signs, units, neighbors that are not plain text) is refused.
* Outside ARB, a missing ``one`` is built from the ``=1`` text only where the
  language's ``one`` holds 1 and the text writes 1 once on its own; otherwise
  the value is left as it is (``repair.skip.plural_needs_words``).

No model runs: the ladder uses the scripted fake backend.
"""
from __future__ import annotations

import contextlib
import io
import json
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
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory import _jsonl  # noqa: E402
from hub.memory._common import StringId, value_hash  # noqa: E402
from hub.prompts import PROMPT_VERSION, builder, units  # noqa: E402
from hub.repair import fixes  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.spans.profiles import PROFILES, Profile  # noqa: E402
from hub.translate import jobs as jobs_mod  # noqa: E402
from hub.translate import runner, second_tries  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.translate.parking import HOLD_NUMBER_OUTSIDE, LEGACY_OUTSIDE_FIX, ParkingLot  # noqa: E402
from hub.validate import HARD, ValidateContext, finding, validate  # noqa: E402
from hub.validate.icu import OUTSIDE_FIX, own_number_at, without_fixed_number  # noqa: E402

# A non-ARB ICU profile for the tests only: the hub ships none yet, and the repair must already treat one
# by ICU's rule ("=1" and "one" are separate forms). Registered and removed around this module.
ICU_TEST = "icu_test_non_arb"
SHARED = "icu.exact_form_shared"


def setUpModule():
    """Register the test-only non-ARB ICU profile (same span kinds as ARB, not a Flutter profile)."""
    PROFILES[ICU_TEST] = Profile(ICU_TEST, PROFILES["arb"].kinds)


def tearDownModule():
    """Remove the test-only profile so no other module sees it."""
    PROFILES.pop(ICU_TEST, None)


def spans_in(text: str, n: int = 1, standalone: bool = True) -> list[str]:
    """The digit runs ``own_number_at`` finds in *text* as an ICU ``=1`` body (ARB profile)."""
    block = parse("{n, plural, =1{" + text + "} other{x}}", "arb").items[0]
    body = block.branches[0].body
    source = "{n, plural, =1{" + text + "} other{x}}"
    return [source[s:e] for s, e in own_number_at(body, n, standalone=standalone)]


class StandaloneDigitTests(unittest.TestCase):
    """Where the repair may put the count in place of the digit, across writing systems."""

    def test_whole_numbers_in_every_script(self):
        """Latin, Arabic-Indic, Persian, Bengali, full-width and Devanagari digits are each one count."""
        for text in ("1 file", "(1 file)", "«1»", "١ ملف", "۱ فایل", "১টি ফাইল", "１件", "१ फ़ाइल", "Only 1.", "1, 2"):
            with self.subTest(text=text):
                self.assertEqual(len(spans_in(text)), 1)

    def test_counters_that_agree_with_every_count(self):
        """Bengali and CJK counters written onto the number are kept: "{n}টি" and "{n}个" read right."""
        for text in ("২জন", "1个文件", "1개", "1件"):
            with self.subTest(text=text):
                n = 2 if text.startswith("২") else 1
                self.assertEqual(len(spans_in(text, n)), 1)

    def test_refused_shapes(self):
        """Any doubt refuses the whole text: suffixes, ordinals, decimals, grouping, signs, units, mixed digits."""
        refused = ("1st file", "1er fichier", "1ʳᵉ fois", "1º", "1-й файл", "১ম ফাইল", "1番目", "第1个", "1번째",
                   "1.5 MB", "1,5 Mo", "١٫٥", "1 000", "01 file", "1%", "$1", "#1", "№1", "x1", "1/2", "1:30",
                   "1. Datei", "1١", "1st of 1")
        for text in refused:
            with self.subTest(text=text):
                self.assertEqual(spans_in(text), [])

    def test_check_still_counts_every_digit(self):
        """Without *standalone* (the check), a suffixed or decimal "1" is still a fixed number there."""
        for text in ("1st file", "1.5 MB", "১ম ফাইল", "١ ملف"):
            with self.subTest(text=text):
                self.assertTrue(spans_in(text, standalone=False))

    def test_neighbor_placeholder_refused(self):
        """A digit touching a placeholder is refused: what the placeholder holds is unknown."""
        source = "{n, plural, =1{{unit}1 file} other{x}}"
        body = parse(source, "arb").items[0].branches[0].body
        self.assertEqual(own_number_at(body, 1, standalone=True), [])


class OneFromExactTests(unittest.TestCase):
    """Outside ARB: a missing "one" built from the "=1" text, only where that is right."""

    def ctx(self, locale: str) -> ValidateContext:
        """A context in the test-only non-ARB ICU profile."""
        return ValidateContext(locale=locale, profile=ICU_TEST)

    def test_russian_one_from_exact(self):
        """Russian "one" (1, 21, 31) gets the "=1" words with the count in the value's own syntax ("#")."""
        english = "{n, plural, =1{1 file} other{# files}}"
        value = "{n, plural, =1{1 файл} few{# файла} many{# файлов} other{# файла}}"
        fix = fixes.plural_fix(english, value, self.ctx("ru"))
        self.assertEqual(fix.after, "{n, plural, =1{1 файл} few{# файла} many{# файлов} one{# файл} other{# файла}}")
        self.assertTrue(fix.needs_review)
        self.assertFalse([f for f in validate(english, fix.after, self.ctx("ru")) if f.severity == HARD])

    def test_french_one_follows_the_braced_count(self):
        """French "one" (0 and 1) writes the count as the value's "other" does ("{n}")."""
        english = "{n, plural, =1{1 file} other{{n} files}}"
        value = "{n, plural, =1{1 fichier} other{{n} fichiers}}"
        fix = fixes.plural_fix(english, value, self.ctx("fr"))
        self.assertEqual(fix.after, "{n, plural, =1{1 fichier} one{{n} fichier} other{{n} fichiers}}")

    def test_left_unchanged_when_not_safe(self):
        """No digit, an ordinal or decimal digit, a language whose "one" the tables doubt: nothing is written."""
        cases = [
            ("ru", "{n, plural, =1{один файл} few{# файла} many{# файлов} other{# файла}}"),
            ("ru", "{n, plural, =1{1-й файл} few{# файла} many{# файлов} other{# файла}}"),
            ("fr", "{n, plural, =1{1,5 fichier} other{# fichiers}}"),
            ("fr", "{n, plural, =1{1 sur 1} other{# fichiers}}"),
        ]
        for locale, value in cases:
            with self.subTest(value=value):
                with self.assertRaises(fixes.NoFix) as caught:
                    fixes.plural_fix("{n, plural, =1{1 file} other{# files}}", value, self.ctx(locale))
                self.assertEqual(caught.exception.reason_key, fixes.PLURAL_NEEDS_WORDS)

    def test_vietnamese_one_is_refused(self):
        """Vietnamese "one": CLDR lists it, intl does not; unsure, so no "one" is built."""
        self.assertFalse(fixes._one_is_one("vi"))
        self.assertTrue(fixes._one_is_one("ru"))
        self.assertFalse(fixes._one_is_one("ja"))

    def test_arb_is_not_changed_by_the_new_rule(self):
        """ARB keeps its own rule: "=1" already is the "one" argument there, so it is swapped, not added beside."""
        english = "{n, plural, =1{1 file} other{{n} files}}"
        value = "{n, plural, =1{1 fichier} other{{n} fichiers}}"
        fix = fixes.plural_fix(english, value, ValidateContext(locale="fr", profile="arb"))
        self.assertEqual(fix.after, "{n, plural, one{{n} fichier} other{{n} fichiers}}")


class RequestCheckRetryTests(unittest.TestCase):
    """The request, the check and the retry say the same thing about a number written outside."""

    ENGLISH = "{n} {n, plural, =1{file} other{files}}"

    def test_hint_names_the_rule(self):
        """The kept "=1" of a block whose count is written outside is asked for with no number in it."""
        level = units.plan(parse(self.ENGLISH, "arb"), "ru")
        hints = {u.path: u.hint for u in level.units()}
        self.assertIn(units.NUMBER_OUTSIDE_HINT, hints[("n:=1",)])
        self.assertNotIn(units.NUMBER_OUTSIDE_HINT, hints[("n:other",)])
        # German "=1" is exact in Flutter: nothing to say there.
        de = {u.path: u.hint for u in units.plan(parse(self.ENGLISH, "arb"), "de").units()}
        self.assertNotIn(units.NUMBER_OUTSIDE_HINT, de[("n:=1",)])

    def test_retry_line(self):
        """The retry names the defect the check found, only in the number-outside case it can fix."""
        lines = builder.defect_lines(None, None, [finding(SHARED, "n: x; " + OUTSIDE_FIX, span_kind="icu")])
        self.assertIn(builder.EXACT_SHARED_LINE, lines)
        other = builder.defect_lines(None, None, [finding(SHARED, "n: x; write it as 'one'", span_kind="icu")])
        self.assertNotIn(builder.EXACT_SHARED_LINE, other)

    def test_hint_with_keyword_twin_in_english(self):
        """English with "=1" and "one": the twin goes, "=1" is kept and still gets the hint (review fix)."""
        english = "{n} {n, plural, =1{file} one{file} other{files}}"
        hints = {u.path: u.hint for u in units.plan(parse(english, "arb"), "ru").units()}
        self.assertIn(units.NUMBER_OUTSIDE_HINT, hints[("n:=1",)])

    def test_check_detail_matches_the_request(self):
        """The finding says to drop the number, as the request asks, not to write the keyword with it."""
        value = "{n} {n, plural, =1{(1 файл)} few{файла} many{файлов} other{файла}}"
        found = [f for f in validate(self.ENGLISH, value, ValidateContext(locale="ru", profile="arb"))
                 if f.check_id == SHARED]
        self.assertEqual(len(found), 1)
        self.assertIn("write only the words", found[0].detail)

    def _run(self, answers: list[str]):
        """The ladder on a fake that answers the "=1" unit from *answers* in turn and the rest plainly."""
        asked: list[str] = []

        def answer(call):
            # The "=1" unit is the English "file"; each ask takes the next scripted answer.
            if call.unit_text == "file":
                asked.append(call.messages[-1]["content"])
                return answers[min(len(asked), len(answers)) - 1]
            return call.unit_text + " ru"
        result = LadderEngine(FakeBackend([answer])).translate(ec.request(self.ENGLISH, "arb", locale="ru"))
        return result, asked

    def test_one_retry_fixes_it(self):
        """A digit in the "=1" form: one retry with the defect line, then ok."""
        result, asked = self._run(["(1 файл)", "файл"])
        self.assertEqual(result.status, eb.OK)
        self.assertIn("=1{файл}", result.value)
        self.assertEqual(len(asked), 2)
        self.assertIn(builder.EXACT_SHARED_LINE, asked[1])

    def test_bounded_when_the_model_repeats_it(self):
        """The model writes the digit again: parked after exactly one retry, with the finding kept."""
        result, asked = self._run(["(1 файл)"])
        self.assertEqual(result.status, eb.PARKED)
        self.assertEqual(len(asked), 2)
        self.assertEqual({f.check_id for f in result.findings if f.severity == HARD}, {SHARED})
        # Feature: the rejected whole answer goes with the park, for Write by Hand on Problems.
        self.assertIn("(1 файл)", result.meta.get("answer", ""))

    def test_ok_result_carries_no_answer(self):
        """Only a park on findings carries the answer; an ok result's meta is as before."""
        result, _asked = self._run(["(1 файл)", "файл"])
        self.assertNotIn("answer", result.meta)


class DraftTests(unittest.TestCase):
    """``icu.without_fixed_number``: the start of Write by Hand, only where the check flags the number-outside case."""

    def test_number_removed_with_one_space(self):
        """The flagged "=1" loses its digit and the space beside it; every other text is unchanged."""
        self.assertEqual(without_fixed_number("{n} {n, plural, =1{(1 файл)} few{файла} other{файлов}}", "ru", "arb"),
                         "{n} {n, plural, =1{(файл)} few{файла} other{файлов}}")
        self.assertEqual(without_fixed_number("{n} {n, plural, =1{файл 1} other{файлов}}", "ru", "arb"),
                         "{n} {n, plural, =1{файл} other{файлов}}")

    def test_no_draft_outside_the_case(self):
        """No answer, no parse, no flag, the keyword case or a format without the check: None (plain Edit)."""
        for value, locale, profile in ((None, "ru", "arb"), ("", "ru", "arb"), ("{n, plural, =1{", "ru", "arb"),
                                       ("{n} {n, plural, =1{файл} other{файлов}}", "ru", "arb"),
                                       ("{n, plural, =1{1 файл} other{{n} файлов}}", "ru", "arb"),
                                       ("{n} {n, plural, =1{(1 Datei)} other{Dateien}}", "de", "arb")):
            with self.subTest(value=value, locale=locale):
                self.assertIsNone(without_fixed_number(value, locale, profile))


class HeldTextTests(unittest.TestCase):
    """A text whose same request already parked on a fixed number is held, listed and not sent again."""

    ENGLISH = {"a": "Open {0}", "b": "Save"}

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A temp project with de missing both texts."""
        # These tests are about a text no run sends again, so its first second try counts as made (hub.translate.
        # second_tries; test_second_tries covers the tries themselves).
        used = mock.patch.object(second_tries, "context_used", return_value=True)
        used.start()
        self.addCleanup(used.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, self.ENGLISH, {"de": None})
        self.hub = self.tmp / "hub"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def park(self, *, check: str = SHARED, english: str | None = None, model: str = "m:1",
             prompt: str = PROMPT_VERSION, reason: str = eb.REASON_FINDINGS, detail: str = "n: x; " + OUTSIDE_FIX):
        """Append one park record for "a" in de (by default the number-outside case of the check)."""
        ParkingLot.for_project(self.project.root).park(
            StringId(wp.ref("de").path, "a", "de"), english or self.ENGLISH["a"], reason,
            [finding(check, detail, span_kind="icu")], attempts=2, model=model, prompt_version=prompt, run_id="r")

    def plan(self, model: str = "m:1", **kw):
        """A run plan for de with a fixed model."""
        return runner.plan_run(self.project, locales=["de"], settings=es.resolve({}), model_for=lambda _l: model, **kw)

    def test_held_and_listed(self):
        """The same English, model and prompt version: held, not counted against the limit."""
        self.park()
        plan = self.plan(limit=1)
        self.assertEqual([i.key for i in plan.items], ["b"])
        self.assertEqual(plan.skipped.get(runner.HELD_SHARED), 1)
        self.assertEqual([(h["key"], h["locale"], h["model"]) for h in plan.held], [("a", "de", "m:1")])

    def test_asked_again_when_anything_changed(self):
        """A new model, prompt version or English, another reason or another check: sent as before."""
        for kw in ({"model": "other:2"}, {"prompt": "0"}, {"english": "Old {0}"},
                   {"check": "parity.count", "detail": "x"}, {"reason": eb.REASON_RUNAWAY},
                   {"detail": "n: x; write it as 'one' with the number instead"}):
            with self.subTest(kw=kw):
                self.park(**kw)
                self.assertEqual(sorted(i.key for i in self.plan().items), ["a", "b"])

    def test_named_keys_ask_again(self):
        """A run for named keys is the owner asking for that text again: the hold does not apply."""
        self.park()
        self.assertEqual([i.key for i in self.plan(keys=["a"]).items], ["a"])

    def test_translate_count_leaves_held_texts_out(self):
        """The Translate buttons' count follows the run: a held text is not counted (review fix)."""
        self.park()
        self.assertEqual(runner.count_missing(self.project, locales=["de"], model_for=lambda _l: "m:1"), {"de": 1})
        self.assertEqual(runner.count_missing(self.project, locales=["de"]), {"de": 2})

    def test_cli_lists_the_text_with_what_to_do(self):
        """The dry run names each held text with the sentence, and the JSON lists it."""
        self.park()
        code, out, err = wp.run_cli(run_cli, ["--settings-dir", str(self.hub), str(self.project.root),
                                              "--locale", "de", "--model", "m:1", "--dry-run"])
        self.assertEqual(code, run_cli.EXIT_OK, err)
        self.assertIn("held: ", out)
        self.assertIn("Write this text in the file by hand", out)
        code, out, _ = wp.run_cli(run_cli, ["--settings-dir", str(self.hub), str(self.project.root),
                                            "--locale", "de", "--model", "m:1", "--dry-run", "--json"])
        data = json.loads(out)
        self.assertEqual([h["key"] for h in data["held"]], ["a"])
        self.assertEqual([r["key"] for r in data["requests"]], ["b"])

    def test_damaged_store_does_not_stop_the_plan(self):
        """A damaged park file reads as no parks: the text is asked again, the run still plans."""
        path = ParkingLot.for_project(self.project.root).path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json\n", encoding="utf-8")
        self.assertEqual(sorted(i.key for i in self.plan().items), ["a", "b"])

    # ---- owner-approved hardening: stable hold code, model digest, file and line of each held text

    def raw_park(self, **fields):
        """Append one park record for "a" in de as written by hand (an older tool, or a reworded check)."""
        record = {"schema": "parked.v1", "id": "p1", "time": "2026-12-01T00:00:00Z", "resource": wp.ref("de").path,
                  "key": "a", "locale": "de", "source_hash": value_hash(self.ENGLISH["a"]),
                  "reason": eb.REASON_FINDINGS, "attempts": 2, "model": "m:1", "prompt_version": PROMPT_VERSION,
                  "run_id": "r", "findings": [{"check_id": SHARED, "severity": HARD, "detail": "n: x; " + OUTSIDE_FIX,
                                               "span_kind": "icu", "expected": None, "actual": None, "branch": []}]}
        record.update(fields)
        _jsonl.append_record(ParkingLot.for_project(self.project.root).path, record)

    def test_new_park_records_the_stable_code(self):
        """A park made now names the hold by code, and a non-hold park records null (never the sentence)."""
        lot = ParkingLot.for_project(self.project.root)
        self.park()
        self.assertEqual(lot.records()[-1]["hold"], HOLD_NUMBER_OUTSIDE)
        self.park(check="parity.count", detail="x")
        self.assertIsNone(lot.records()[-1]["hold"])

    def test_reworded_detail_still_held_by_code(self):
        """The finding's sentence reworded after the park: the code still holds the text (no resend)."""
        self.raw_park(hold=HOLD_NUMBER_OUTSIDE,
                      findings=[{"check_id": SHARED, "severity": HARD, "detail": "n: some new wording"}])
        self.assertEqual([i.key for i in self.plan().items], ["b"])

    def test_code_decides_over_the_sentence(self):
        """A record with hold null is not held, even with the old sentence in its finding."""
        self.raw_park(hold=None)
        self.assertEqual(sorted(i.key for i in self.plan().items), ["a", "b"])

    def test_record_from_before_the_code_is_still_read(self):
        """A record with no hold field is read by its findings and the frozen legacy sentence."""
        self.raw_park()
        self.assertEqual([i.key for i in self.plan().items], ["b"])
        self.assertEqual(LEGACY_OUTSIDE_FIX, "the number is written outside it, so write only the words, with no number")

    def test_digest_compared_only_when_both_known(self):
        """Same tag, other digest: asked again. Unknown digest on either side: held by tag, as before."""
        rec = {"source_hash": value_hash("x"), "model": "m:1", "prompt_version": PROMPT_VERSION,
               "reason": eb.REASON_FINDINGS, "hold": HOLD_NUMBER_OUTSIDE, "model_digest": "sha256:old"}
        self.assertFalse(runner.held_reason(rec, "x", "m:1", "sha256:new"))
        self.assertTrue(runner.held_reason(rec, "x", "m:1", "sha256:old"))
        self.assertTrue(runner.held_reason(rec, "x", "m:1", None))
        self.assertTrue(runner.held_reason({**rec, "model_digest": None}, "x", "m:1", "sha256:new"))

    def test_park_records_the_digest(self):
        """The digest the ladder reported is stored with the park."""
        ParkingLot.for_project(self.project.root).park(
            StringId(wp.ref("de").path, "a", "de"), self.ENGLISH["a"], eb.REASON_FINDINGS,
            [finding(SHARED, "n: x; " + OUTSIDE_FIX, span_kind="icu")], attempts=2, model="m:1",
            prompt_version=PROMPT_VERSION, run_id="r", model_digest="sha256:abc")
        self.assertEqual(ParkingLot.for_project(self.project.root).records()[-1]["model_digest"], "sha256:abc")

    def test_held_row_names_file_line_and_why(self):
        """Each held row carries the language file, the key's line there (null when absent) and the code."""
        self.park()
        row = self.plan().held[0]
        self.assertEqual(row["file"], wp.ref("de").path)
        self.assertIsNone(row["line"])
        self.assertEqual(row["why"], HOLD_NUMBER_OUTSIDE)
        self.assertEqual(row["english"], self.ENGLISH["a"])

    def test_held_row_line_when_the_file_holds_the_key(self):
        """A held text whose language file has a value (outdated) gets that key's line."""
        project = wp.make_project(self.tmp / "with", self.ENGLISH, {"de": {"a": "Alt {0}", "b": "Speichern"}})
        # The park's English is the current one; the stored value is about older English, so the row is outdated.
        ParkingLot.for_project(project.root).park(
            StringId(wp.ref("de").path, "a", "de"), self.ENGLISH["a"], eb.REASON_FINDINGS,
            [finding(SHARED, "n: x; " + OUTSIDE_FIX, span_kind="icu")], attempts=2, model="m:1",
            prompt_version=PROMPT_VERSION, run_id="r")
        rows = runner.plan_run(project, locales=["de"], settings=es.resolve({}), model_for=lambda _l: "m:1",
                               levels=("missing", "failed", "outdated", "translated")).held
        # The fixture's "a" has a stored value (level translated, asked for above), so the file holds the key.
        self.assertEqual(len(rows), 1)
        self.assertIsInstance(rows[0]["line"], int)
        self.assertGreater(rows[0]["line"], 0)

    def _run_released(self, digest: str | None, park_digest: str | None = "sha256:old"):
        """A real run (fake backend with a load step) over a plan holding "a"; returns (code, out, plan)."""
        self.raw_park(hold=HOLD_NUMBER_OUTSIDE, model_digest=park_digest)
        plan = self.plan()
        backend = _Loading(["ok"])
        backend.digest = digest
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = run_cli.run_models(plan, es.resolve({}), backend, "run-held-1")
        return code, out.getvalue(), plan

    def test_updated_model_sends_the_held_text(self):
        """The loaded model's digest differs from the park's: the held text is sent in this run and written."""
        code, out, plan = self._run_released("sha256:new")
        self.assertEqual(code, run_cli.EXIT_OK)
        self.assertIn("sent again:", out)
        self.assertEqual(plan.held, [])
        self.assertNotIn(runner.HELD_SHARED, plan.skipped)
        self.assertIn("a", wp.locale_values(self.project, "de"))

    def test_same_or_unknown_digest_keeps_the_hold(self):
        """Same digest, or none reported: the text stays held and is not sent."""
        for digest, park_digest in (("sha256:old", "sha256:old"), (None, "sha256:old"), ("sha256:new", None)):
            with self.subTest(digest=digest, park_digest=park_digest):
                # A fresh project per case, so one case's park never decides another's.
                self._tmp.cleanup()
                self.setUp()
                code, out, plan = self._run_released(digest, park_digest)
                self.assertEqual(code, run_cli.EXIT_OK)
                self.assertNotIn("sent again:", out)
                self.assertEqual([h["key"] for h in plan.held], ["a"])
                self.assertNotIn("a", wp.locale_values(self.project, "de") or {})

    def test_model_with_only_held_texts_is_checked_without_loading(self):
        """Review fix: a model whose every text is held is visited; loaded only when its digest changed."""
        for digest, sent in (("sha256:new", True), ("sha256:old", False)):
            with self.subTest(digest=digest):
                # A fresh project per case: "b" already translated, so "a" (held) is the only text of the model.
                self._tmp.cleanup()
                self.setUp()
                self.project = wp.make_project(self.tmp / "one", self.ENGLISH, {"de": {"b": "Speichern"}})
                self.raw_park(hold=HOLD_NUMBER_OUTSIDE, model_digest="sha256:old")
                plan = self.plan()
                self.assertEqual((plan.items, [h["key"] for h in plan.held]), ([], ["a"]))
                backend = _Loading(["ok"])
                backend.digest = digest
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    code = run_cli.run_models(plan, es.resolve({}), backend, "run-held-only")
                self.assertEqual(code, run_cli.EXIT_OK)
                self.assertEqual(backend.prepared, ["m:1"] if sent else [])
                self.assertEqual("a" in (wp.locale_values(self.project, "de") or {}), sent)

    def test_released_texts_respect_the_limit(self):
        """Review fix: a run asked for --limit 1 that already plans one text releases none on top of it."""
        self.raw_park(hold=HOLD_NUMBER_OUTSIDE, model_digest="sha256:old")
        plan = self.plan(limit=1)
        self.assertEqual([i.key for i in plan.items], ["b"])
        backend = _Loading(["ok"])
        backend.digest = "sha256:new"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            run_cli.run_models(plan, es.resolve({}), backend, "run-held-limit")
        self.assertEqual([h["key"] for h in plan.held], ["a"])
        self.assertNotIn("a", wp.locale_values(self.project, "de") or {})

    def test_resource_narrows_the_run_to_one_file(self):
        """--resource with --key names exactly one text: another file's text with the same ID is not planned."""
        self.park()
        here = self.plan(keys=["a"], resources=[wp.ref("de").path])
        self.assertEqual([i.key for i in here.items], ["a"])
        self.assertEqual(self.plan(keys=["a"], resources=["lib/l10n/other.arb"]).items, [])
        code, out, err = wp.run_cli(run_cli, ["--settings-dir", str(self.hub), str(self.project.root), "--locale", "de",
                                              "--model", "m:1", "--key=a", f"--resource={wp.ref('de').path}",
                                              "--dry-run", "--json"])
        self.assertEqual(code, run_cli.EXIT_OK, err)
        self.assertEqual([r["key"] for r in json.loads(out)["requests"]], ["a"])

    def test_park_keeps_the_answer_only_when_held(self):
        """The rejected answer is stored on a held park only; another park stores null."""
        lot = ParkingLot.for_project(self.project.root)
        sid = StringId(wp.ref("de").path, "a", "de")
        lot.park(sid, self.ENGLISH["a"], eb.REASON_FINDINGS, [finding(SHARED, "n: x; " + OUTSIDE_FIX, span_kind="icu")],
                 attempts=2, model="m:1", prompt_version=PROMPT_VERSION, run_id="r", answer="(1 Datei)")
        self.assertEqual(lot.records()[-1]["answer"], "(1 Datei)")
        lot.park(sid, self.ENGLISH["a"], eb.REASON_FINDINGS, [finding("parity.count", "x")], attempts=2, model="m:1",
                 prompt_version=PROMPT_VERSION, run_id="r", answer="whatever")
        self.assertIsNone(lot.records()[-1]["answer"])

    def test_held_row_draft(self):
        """A held row carries the draft (answer without the fixed number), null without a stored answer."""
        self.raw_park(hold=HOLD_NUMBER_OUTSIDE, answer="{n} {n, plural, =1{(1 файл)} other{файлов}}")
        row = runner.plan_run(self.project, locales=["de"], settings=es.resolve({}), model_for=lambda _l: "m:1").held[0]
        # German "=1" is exact in Flutter, so nothing is flagged there and no draft is made.
        self.assertIsNone(row["draft"])
        self._tmp.cleanup()
        self.setUp()
        # The ARB span profile, where the check (and so the draft) applies.
        self.project = wp.make_project(self.tmp / "ru", self.ENGLISH, {"ru": None}, profile="arb")
        ParkingLot.for_project(self.project.root).park(
            StringId(wp.ref("ru").path, "a", "ru"), self.ENGLISH["a"], eb.REASON_FINDINGS,
            [finding(SHARED, "n: x; " + OUTSIDE_FIX, span_kind="icu")], attempts=2, model="m:1",
            prompt_version=PROMPT_VERSION, run_id="r", answer="{n} {n, plural, =1{(1 файл)} other{файлов}}")
        row = runner.plan_run(self.project, locales=["ru"], settings=es.resolve({}), model_for=lambda _l: "m:1").held[0]
        self.assertEqual(row["draft"], "{n} {n, plural, =1{(файл)} other{файлов}}")
        # A newer park with no stored answer (an older tool): no draft, the screen offers the plain Edit.
        ParkingLot.for_project(self.project.root).park(
            StringId(wp.ref("ru").path, "a", "ru"), self.ENGLISH["a"], eb.REASON_FINDINGS,
            [finding(SHARED, "n: x; " + OUTSIDE_FIX, span_kind="icu")], attempts=2, model="m:1",
            prompt_version=PROMPT_VERSION, run_id="r")
        row = runner.plan_run(self.project, locales=["ru"], settings=es.resolve({}), model_for=lambda _l: "m:1").held[0]
        self.assertIsNone(row["draft"])

    def _only_held(self):
        """A project whose one remaining text "a" is held (parked by digest sha256:old); returns its name.

        The project is registered and approved: a real run of any other is refused before it plans.
        """
        self.project = wp.make_project(self.tmp / "one", self.ENGLISH, {"de": {"b": "Speichern"}})
        self.raw_park(hold=HOLD_NUMBER_OUTSIDE, model_digest="sha256:old")
        return wp.approve(self.hub, self.project)

    def test_held_only_run_without_a_gate_contacts_nothing(self):
        """Hardening: every text held and no owner go-ahead: "Nothing to translate", no model step at all."""
        name = self._only_held()
        calls = []
        real = run_cli._dispatch
        run_cli._dispatch = lambda *a, **k: calls.append(a) or run_cli.EXIT_OK
        try:
            code, out, err = wp.run_cli(run_cli, ["--settings-dir", str(self.hub), name,
                                                  "--locale", "de", "--model", "m:1"])
        finally:
            run_cli._dispatch = real
        self.assertEqual(code, run_cli.EXIT_OK, err)
        self.assertIn("Nothing to translate", out)
        self.assertEqual(calls, [])

    def test_held_only_run_checks_the_digest_with_the_gates(self):
        """Hardening: every text held, both gates passed: the model step runs and an updated model gets the text."""
        for digest, sent in (("sha256:new", True), ("sha256:old", False)):
            with self.subTest(digest=digest):
                self._tmp.cleanup()
                self.setUp()
                name = self._only_held()
                backend = _Loading(["ok"])
                backend.digest = digest
                real_go, real_dispatch, real_record = run_cli._held_go, run_cli._dispatch, run_cli.record_run
                recorded = []
                # The gates are stood in for (the real go-ahead is the owner's alone); the fake backend runs the step.
                run_cli._held_go = lambda _args, _root: object()
                run_cli._dispatch = lambda plan, settings, _go, *_a: run_cli.run_models(plan, settings, backend, "r-h")
                run_cli.record_run = lambda _root, project: recorded.append(project)
                try:
                    # The write is backed up first: into the temp folder, never the real LOCALAPPDATA.
                    code, out, err = wp.run_cli(run_cli, ["--settings-dir", str(self.hub), name,
                                                          "--locale", "de", "--model", "m:1",
                                                          "--backup-root", str(self.tmp / "backups")])
                finally:
                    run_cli._held_go, run_cli._dispatch, run_cli.record_run = real_go, real_dispatch, real_record
                self.assertEqual(code, run_cli.EXIT_OK, err)
                self.assertEqual(backend.prepared, ["m:1"] if sent else [])
                self.assertEqual("a" in (wp.locale_values(self.project, "de") or {}), sent)
                # Nothing released: the run says so and leaves no progress point.
                self.assertEqual("Nothing to translate" in out, not sent)
                self.assertEqual(len(recorded), 1 if sent else 0)

    def test_held_only_run_respects_the_limit_room(self):
        """Hardening: with no planned text, --limit 1 lets one held text go and no more."""
        project = wp.make_project(self.tmp / "two", {"a": "Open {0}", "c": "Close {0}"}, {"de": None})
        for key in ("a", "c"):
            _jsonl.append_record(ParkingLot.for_project(project.root).path, {
                "schema": "parked.v1", "id": key, "time": "2026-12-01T00:00:00Z", "resource": wp.ref("de").path,
                "key": key, "locale": "de", "source_hash": value_hash({"a": "Open {0}", "c": "Close {0}"}[key]),
                "reason": eb.REASON_FINDINGS, "attempts": 2, "model": "m:1", "prompt_version": PROMPT_VERSION,
                "run_id": "r", "findings": [], "hold": HOLD_NUMBER_OUTSIDE, "model_digest": "sha256:old"})
        plan = runner.plan_run(project, locales=["de"], settings=es.resolve({}), model_for=lambda _l: "m:1", limit=1)
        self.assertEqual((plan.items, len(plan.held)), ([], 2))
        backend = _Loading(["ok"])
        backend.digest = "sha256:new"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            run_cli.run_models(plan, es.resolve({}), backend, "r-lim")
        self.assertEqual(len(plan.held), 1)
        self.assertEqual(len(wp.locale_values(project, "de") or {}), 1)

    def test_daemon_job_releases_an_updated_model(self):
        """Hardening: the daemon path releases a held text whose model digest changed; same or unknown keeps it."""
        for digest, released in (("sha256:new", True), ("sha256:old", False), (None, False)):
            with self.subTest(digest=digest):
                self._tmp.cleanup()
                self.setUp()
                self.raw_park(hold=HOLD_NUMBER_OUTSIDE, model_digest="sha256:old")
                plan = self.plan()
                backend = _Loading(["ok"])
                backend.digest = digest
                out = jobs_mod._released(plan, backend)
                self.assertEqual([w.key for w in out], ["a"] if released else [])
                self.assertEqual([h["key"] for h in plan.held], [] if released else ["a"])

    def test_daemon_digest_failure_keeps_the_hold(self):
        """A backend whose digest read fails (server gone) reads as unknown: nothing is released."""
        self.raw_park(hold=HOLD_NUMBER_OUTSIDE, model_digest="sha256:old")
        plan = self.plan()

        class _Broken:
            """A backend whose model list cannot be read."""

            def model_digest(self, _model):
                """Fail the way a stopped server does."""
                raise OSError("server gone")
        self.assertEqual(jobs_mod._released(plan, _Broken()), [])
        self.assertEqual([h["key"] for h in plan.held], ["a"])

    def test_held_notice_only_on_a_run_that_finished(self):
        """The held notice comes at the end of a finished run, never on a failed one (no cause of its own)."""
        self.park()
        plan = self.plan()
        # Planned now: the first run writes "b", and a plan made after it would have nothing to send.
        second = self.plan()
        err = io.StringIO()
        with _progress_env(), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            run_cli.run_models(plan, es.resolve({}), _Loading(["ok"]), "run-held-2")
        self.assertIn('"code":"plural_number_held"', err.getvalue().replace(" ", ""))
        failed = io.StringIO()
        with _progress_env(), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(failed):
            code = run_cli.run_models(second, es.resolve({}), _Loading(["ok"], refuse=["m:1"]), "run-held-3")
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertNotIn("plural_number_held", failed.getvalue())


class _Loading(FakeBackend):
    """The fake backend with the load step a real run needs; *refuse* lists models whose load is refused."""

    def __init__(self, script=("ok",), refuse=()):
        """Scripted answers plus load behavior."""
        super().__init__(list(script))
        self.refuse = set(refuse)
        # Every model a load was asked for, so a test can tell "checked without loading" from "loaded".
        self.prepared: list[str] = []

    def prepare(self, model, num_ctx, keep_alive):
        """Refuse a listed model the way the Ollama backend does; else load at the asked size."""
        from hub.engines import ollama  # noqa: PLC0415 - only the refusal type is needed
        self.prepared.append(model)
        if model in self.refuse:
            raise ollama.LoadRefused(f"{model} is not fully on the GPU")
        return num_ctx

    def finish(self):
        """Nothing to unload."""


@contextlib.contextmanager
def _progress_env():
    """Cause lines are written only for a screen (the progress variable): set it for the block."""
    import os  # noqa: PLC0415 - only this helper needs it
    before = os.environ.get(run_cli._common.PROGRESS_ENV)
    os.environ[run_cli._common.PROGRESS_ENV] = run_cli._common.PROGRESS_MODE
    try:
        yield
    finally:
        # Put back exactly what was there, so no other test sees the change.
        if before is None:
            os.environ.pop(run_cli._common.PROGRESS_ENV, None)
        else:
            os.environ[run_cli._common.PROGRESS_ENV] = before


if __name__ == "__main__":
    unittest.main()
