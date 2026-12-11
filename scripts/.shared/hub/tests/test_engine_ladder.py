"""Fake engine (WS10 task 3) and the attempt ladder (task 4, hub plan 3.9, 6.7).

Every scenario runs on ``FakeBackend``: scripted answers (drop, duplicate,
residue, preamble, timeout and more) reach the expected ladder step and
status. Transient failures are not attempts; nothing is appended or
stripped; English is never returned as a translation.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
import engine_cases as ec  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines.fake import FAKE_SUFFIX, FakeBackend, pseudo_translate  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402

BRACES_URL = ec.CASES["braces_url"]


def run(script, english=BRACES_URL[0], profile=BRACES_URL[1], **kw):
    """(result, backend) of one request through the ladder on a scripted fake."""
    backend = FakeBackend(list(script))
    split = kw.pop("split_chars", 200)
    result = LadderEngine(backend, split_chars=split).translate(ec.request(english, profile, **kw))
    return result, backend


class FakeBackendTests(unittest.TestCase):
    """The scripted behaviors themselves."""

    def test_pseudo_translation_keeps_elements(self):
        """ok changes words and keeps every element byte for byte."""
        out = pseudo_translate("Open {name} at <x1/>", ("{name}", "<x1/>"))
        self.assertEqual(out, f"Open{FAKE_SUFFIX} {{name}} at{FAKE_SUFFIX} <x1/>")

    def test_script_repeats_last_and_records_calls(self):
        """The last entry repeats; every call is recorded."""
        result, backend = run(["drop"])
        self.assertEqual(len(backend.calls), result.attempts)
        self.assertGreaterEqual(len(backend.calls), 3)

    def test_timeout_raises_transient(self):
        """timeout and down raise Transient."""
        backend = FakeBackend(["timeout"])
        with self.assertRaises(eb.Transient):
            backend.complete(eb.ModelCall("m", (), {"num_ctx": 1}, False, "1m", "x"))


class LadderStepTests(unittest.TestCase):
    """Each scripted failure reaches the expected step and status."""

    def test_step1_ok(self):
        """A clean first answer: ok at step 1, one attempt, value decoded."""
        result, backend = run(["ok"])
        self.assertEqual((result.status, result.step, result.attempts), (eb.OK, 1, 1))
        self.assertIn("https://example.com/help", result.value)
        self.assertIn("{count}", result.value)
        self.assertIn("<x1/>", backend.calls[0].unit_text)

    def test_step2_retry_names_defect_and_raises_temperature(self):
        """A dropped element: the retry names it with both counts and runs hotter."""
        result, backend = run(["drop", "ok"])
        self.assertEqual((result.status, result.step, result.attempts), (eb.OK, 2, 2))
        retry = backend.calls[1]
        self.assertIn("the English has it 1 time", retry.messages[-1]["content"])
        self.assertGreater(retry.options["temperature"], backend.calls[0].options["temperature"])

    def test_duplicate_then_ok(self):
        """A doubled element is a defect like a dropped one."""
        result, _ = run(["duplicate", "ok"])
        self.assertEqual((result.status, result.step), (eb.OK, 2))

    def test_residue_then_ok(self):
        """A mangled sentinel is residue; the retry fixes it."""
        result, backend = run(["residue", "ok"])
        self.assertEqual((result.status, result.step), (eb.OK, 2))
        self.assertIn("broken or invented markers", backend.calls[1].messages[-1]["content"])

    def test_preamble_then_ok(self):
        """Prompt wording in the answer is a leak; the retry asks for the translation only."""
        result, backend = run(["preamble", "ok"])
        self.assertEqual((result.status, result.step), (eb.OK, 2))
        self.assertIn("Return only the translated text", backend.calls[1].messages[-1]["content"])

    def test_step3_alternate_mode(self):
        """The raw {count} dropped twice: step 3 shows the braces as tags (raw to tag), the URL stays tagged."""
        result, backend = run(["drop", "drop", "ok"])
        self.assertEqual((result.status, result.step, result.attempts), (eb.OK, 3, 3))
        self.assertEqual(backend.calls[0].unit_text, "Delete {count} files from {folder}? See <x1/>.")
        self.assertEqual(backend.calls[2].unit_text, "Delete <x1/> files from <x2/>? See <x3/>.")
        self.assertIn("{count}", result.value)

    def test_step3_tag_to_raw(self):
        """A dropped tagged URL (all spans tagged): step 3 shows it raw."""
        result, backend = run(["drop", "drop", "ok"], "See https://example.com/help now", "generic")
        self.assertEqual(result.step, 3)
        self.assertEqual(backend.calls[2].unit_text, "See https://example.com/help now")

    def test_step4_sentence_split(self):
        """A long unit that keeps failing is split into sentences, each translated and validated."""
        english = "First sentence with {a}. " + "Second sentence " * 12 + "ends here. Third one {b}."
        result, backend = run(["drop", "drop", "drop", "ok"], english, "vscode_l10n", split_chars=60)
        self.assertEqual((result.status, result.step), (eb.OK, 4))
        self.assertEqual(result.value.count("{a}"), 1)
        self.assertEqual(result.value.count("{b}"), 1)
        # The split parts were sent alone.
        self.assertTrue(any(c.unit_text.startswith("Third") for c in backend.calls))

    def test_step4_line_split_keeps_the_breaks(self):
        """A short text whose paragraphs the model folds into one is sent line by line and rejoined exactly."""
        def fold(call):
            """A translation with every line break turned into a space."""
            return pseudo_translate(" ".join(call.unit_text.split()), call.forms)

        english = "First part. \n\nSecond part.\nThird {a}."
        result, backend = run([fold], english, "vscode_l10n")
        self.assertEqual((result.status, result.step), (eb.OK, 4))
        self.assertEqual(result.value, pseudo_translate("First part.", ()) + " \n\n"
                         + pseudo_translate("Second part.", ()) + "\n" + pseudo_translate("Third {a}.", ("{a}",)))
        self.assertTrue(all("\n" not in c.unit_text for c in backend.calls[-3:]))

    def test_no_words_needs_no_model_and_is_not_an_english_copy(self):
        """Placeholders and punctuation only: the English is the value, with no model call."""
        result, backend = run(["ok"], "{symbol} - {code}", "vscode_l10n")
        self.assertEqual((result.status, result.value, backend.calls), (eb.OK, "{symbol} - {code}", []))

    def test_step5_park_keeps_findings_and_writes_nothing(self):
        """Nothing passes: parked with the findings, no value."""
        result, _ = run(["drop"])
        self.assertEqual((result.status, result.step, result.value), (eb.PARKED, 5, None))
        self.assertEqual(result.reason, eb.REASON_FINDINGS)
        self.assertTrue(any(f.check_id == "parity.count" for f in result.findings))

    def test_tagged_brace_steps_to_raw(self):
        """Base tag with no overrides: a dropped tagged {0} is shown raw at step 3."""
        result, backend = run(["drop"], "Save {0}", "vscode_l10n", kind_modes={})
        # tag base: {0} is tagged, its alternate is raw, so step 3 runs.
        self.assertEqual(result.attempts, 3)
        self.assertEqual(backend.calls[2].unit_text, "Save {0}")


class NeverTests(unittest.TestCase):
    """Plan 3.9 "never" list."""

    def test_transient_not_an_attempt(self):
        """A timeout ends the request as transient with zero attempts."""
        result, _ = run(["timeout"])
        self.assertEqual((result.status, result.attempts, result.reason), (eb.TRANSIENT, 0, "timeout"))

    def test_transient_after_a_failure_counts_only_real_answers(self):
        """One bad answer then server down: one attempt, transient."""
        result, _ = run(["drop", "down"])
        self.assertEqual((result.status, result.attempts), (eb.TRANSIENT, 1))

    def test_english_copy_never_returned(self):
        """An echo of the English is retried and, if it persists, parked."""
        result, backend = run(["echo"])
        self.assertEqual(result.status, eb.PARKED)
        self.assertEqual(result.value, None)
        self.assertIn("Your answer was the English text", backend.calls[1].messages[-1]["content"])

    def test_english_copy_allowed_when_configured(self):
        """identical_allowed (project config) lets an English value through."""
        result, _ = run(["echo"], "Saropa Lints", "generic", identical_ok=True)
        self.assertEqual(result.status, eb.OK)

    def test_runaway_parks_at_once(self):
        """Output over four times the source: parked as runaway after one attempt (plan 6.7)."""
        result, _ = run(["runaway"])
        self.assertEqual((result.status, result.reason, result.attempts), (eb.PARKED, eb.REASON_RUNAWAY, 1))

    def test_no_token_appended(self):
        """A dropped element is never put back by code: no ok value without it."""
        result, _ = run(["drop"])
        self.assertIsNone(result.value)


class FormatTests(unittest.TestCase):
    """Output forms, empty and truncated answers."""

    def test_structured_output(self):
        """Structured calls get JSON and the value is read from it."""
        result, backend = run(["ok"], structured=True)
        self.assertEqual(result.status, eb.OK)
        self.assertTrue(backend.calls[0].structured)
        self.assertIn('"translation"', backend.calls[0].messages[-1]["content"])

    def test_bad_json_then_ok(self):
        """Unreadable JSON is an attempt; the retry asks for JSON only."""
        result, backend = run(["bad_json", "ok"], structured=True)
        self.assertEqual((result.status, result.step), (eb.OK, 2))
        self.assertIn("JSON only", backend.calls[1].messages[-1]["content"])

    def test_empty_and_truncated_are_attempts(self):
        """Empty and cut-off answers are retried."""
        for script in (["empty", "ok"], ["truncated", "ok"]):
            with self.subTest(script=script):
                result, _ = run(script)
                self.assertEqual((result.status, result.attempts), (eb.OK, 2))

    def test_format_only_failure_parks_with_format_reason(self):
        """Always empty: parked with the format reason."""
        result, _ = run(["empty"])
        self.assertEqual((result.status, result.reason), (eb.PARKED, eb.REASON_FORMAT))


class IcuTests(unittest.TestCase):
    """ICU strings: only branch texts reach the model."""

    def test_branches_only_and_categories_added(self):
        """Russian: one call per branch (=0, one, few, many, other), frame kept, whole string valid."""
        english, profile = ec.CASES["icu_plural"]
        result, backend = run(["ok"], english, profile, locale="ru")
        self.assertEqual(result.status, eb.OK, result.findings)
        self.assertEqual(len(backend.calls), 5)
        for call in backend.calls:
            self.assertNotIn("plural", call.unit_text)
        self.assertTrue(result.value.startswith("{count, plural, =0{"))
        for sel in ("one{", "few{", "many{", "other{"):
            self.assertIn(sel, result.value)

    def test_text_around_a_block(self):
        """A block inside text: the top unit shows it as one stand-in and the block is rebuilt."""
        english = "Left: {n, plural, one{# item} other{# items}}"
        result, backend = run(["ok"], english, "arb")
        self.assertEqual(result.status, eb.OK, result.findings)
        self.assertEqual(backend.calls[0].unit_text, "Left: <x1/>")
        self.assertIn("{n, plural, one{", result.value)


class RequestTests(unittest.TestCase):
    """C7 request rules."""

    def test_num_ctx_required(self):
        """A request without num_ctx is refused (plan 5.6)."""
        good = ec.request("Save")
        with self.assertRaises(ValueError):
            eb.TranslateRequest(good.english, good.parsed, "de", {}, "tag", False, "m", {})

    def test_num_ctx_grows_for_long_prompts(self):
        """A prompt that would not fit gets a larger window, in 1024 steps."""
        english = "Word " * 1500
        backend = FakeBackend(["ok"])
        LadderEngine(backend, split_chars=100000).translate(ec.request(english.strip()))
        ctx = backend.calls[0].options["num_ctx"]
        self.assertGreater(ctx, 2048)
        self.assertEqual(ctx % 1024, 0)

    def test_result_meta_for_provenance(self):
        """The result carries the prompt version and the model digest."""
        result, _ = run(["ok"])
        self.assertEqual(result.meta["model_digest"], "sha256:fake")
        self.assertTrue(result.meta["prompt_version"])
        json.dumps(dict(result.timings))


if __name__ == "__main__":
    unittest.main()
