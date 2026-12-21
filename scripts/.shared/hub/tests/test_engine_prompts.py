"""Prompt contract (WS10 task 1, hub plan 3.6, 4.2): snapshots per mode, T11, retry defects, adapters.

Snapshots live in ``fixtures/engine/prompts/<case>.<mode>.txt``; each holds
every unit of the case (top level and ICU branches) rendered by the default
adapter. A wording change must update the snapshot and ``PROMPT_VERSION``.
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

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
import engine_cases as ec  # noqa: E402
from hub.prompts import PROMPT_VERSION, builder, units  # noqa: E402
from hub.prompts import encode as en  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.validate import finding  # noqa: E402

SNAPSHOTS = _hub_env.fixture_dir("engine") / "prompts"


def render_case(name: str, mode: str) -> str:
    """Every unit of one case under one mode, as the snapshot file holds it."""
    english, profile = ec.CASES[name]
    level = units.plan(parse(english, profile), "de")
    chunks = []
    for unit in level.units():
        # Units without words never reach a model, so they have no prompt.
        if not unit.needs_model:
            continue
        encoded = en.encode(unit.items, md.ModeConfig(mode, {}))
        msgs = builder.DefaultAdapter().messages(builder.PromptInput(encoded, "de", {}, unit.hint))
        chunks.append(f"### unit {'/'.join(unit.path) or 'top'}\n"
                      + "\n".join(f"[{m['role']}]\n{m['content']}" for m in msgs))
    return "\n\n".join(chunks) + "\n"


def user_text(english: str, profile: str = "generic", modes=None, context=None, defects=()) -> str:
    """The user message of the top unit."""
    unit = units.plan(parse(english, profile), "de").unit
    encoded = en.encode(unit.items, modes or md.ModeConfig())
    msgs = builder.DefaultAdapter().messages(builder.PromptInput(encoded, "de", context or {}, "", "plain",
                                                                 tuple(defects)))
    return msgs[-1]["content"]


class SnapshotTests(unittest.TestCase):
    """One snapshot per case and mode."""

    def test_snapshots(self):
        """Every case renders exactly as its snapshot in raw, tag and sentinel mode."""
        for name in ec.CASES:
            for mode in ec.MODES:
                with self.subTest(case=name, mode=mode):
                    want = (SNAPSHOTS / f"{name}.{mode}.txt").read_text(encoding="utf-8")
                    self.assertEqual(render_case(name, mode), want)

    def test_prompt_version_is_set(self):
        """Provenance needs a prompt version."""
        self.assertTrue(PROMPT_VERSION)


class ContractTests(unittest.TestCase):
    """The plan 3.6 contract points, one test each."""

    def test_t11_dollar_only_is_listed_never_add_none(self):
        """T11: a string whose only token is $_keyword lists it and never says "add none"."""
        text = user_text("Scan $_keyword now", "arb")
        self.assertIn("$_keyword (1 time, a placeholder)", text)
        self.assertNotIn("add none", text.lower())
        self.assertNotIn("no placeholder", text.lower())

    def test_no_element_block_without_spans(self):
        """No spans: the element block is left out entirely."""
        text = user_text("Save changes")
        self.assertNotIn("fixed elements", text)
        self.assertNotIn("none", text.lower())

    def test_elements_in_the_form_the_model_sees(self):
        """Tag mode names <x1/>, never the URL; raw braces are named as they are."""
        text = user_text("Open {name} at https://example.com/a", "vscode_l10n")
        self.assertIn("{name} (1 time, a placeholder)", text)
        self.assertIn("<x1/> (1 time, a web address)", text)
        self.assertNotIn("https://example.com/a", text)

    def test_counts_for_repeated_elements(self):
        """A span twice is listed once with "2 times"."""
        self.assertIn("{0} (2 times, a placeholder)", user_text("{0} and {0}", "vscode_l10n"))

    def test_no_example_names_and_no_bare_text_label(self):
        """No invented token names; the source label is "English source string"."""
        text = user_text("Open {name}", "vscode_l10n")
        for invented in ("{text}", "{count}", "{0}", "__PH"):
            self.assertNotIn(invented, text)
        self.assertIn("English source string:", text)
        self.assertNotIn("\nText:", text)

    def test_context_names_spans_as_the_model_sees_them(self):
        """Context mentioning a span uses its stand-in (sentinel mode here)."""
        text = user_text("Port {0}", "vscode_l10n", md.ModeConfig("sentinel", {}),
                         {"placeholders": "{0} is a port number", "where": "status bar", "register": "formal"})
        self.assertIn("What the elements hold: ZZ0ZZ is a port number", text)
        self.assertIn("Where it appears: status bar", text)
        self.assertIn("Register: formal.", text)

    def test_unknown_context_keys_are_not_sent(self):
        """Only CONTEXT_KEYS reach the prompt (no key names, plan 4.2)."""
        text = user_text("Save", context={"key": "app.saveButton", "where": "a button"})
        self.assertNotIn("app.saveButton", text)

    def test_glossary_only_terms_in_the_string(self):
        """Plan 4.2: glossary entries not in the string are left out."""
        line = builder.glossary_line("Run the audit", {"audit": "Prüfung", "backup": "Sicherung"})
        self.assertEqual(line, "audit = Prüfung")

    def test_unknown_locale_refused(self):
        """No language name: refuse instead of sending a bare tag."""
        unit = units.plan(parse("Save", "generic"), "xx").unit
        encoded = en.encode(unit.items, md.ModeConfig())
        with self.assertRaises(LookupError):
            builder.DefaultAdapter().messages(builder.PromptInput(encoded, "xx", {}))


class DefectTests(unittest.TestCase):
    """Retry prompts name the exact defect (plan 3.6)."""

    def setUp(self):
        """A tag-mode unit with a brace and a URL."""
        unit = units.plan(parse("Open {name} at https://example.com/a", "vscode_l10n"), "de").unit
        self.encoded = en.encode(unit.items, md.ModeConfig())

    def test_dropped_element_named_with_both_counts(self):
        """The dropped stand-in is named with 0 and 1."""
        lines = builder.defect_lines(self.encoded, "{name} öffnen", [])
        self.assertIn("Your answer had <x1/> 0 times; the English has it 1 time.", lines)

    def test_leak_and_residue_lines(self):
        """Leak and residue findings get their own lines."""
        lines = builder.defect_lines(self.encoded, "{name} <x1/>", [finding("leak.prompt", "x"),
                                                                     finding("residue.mask", "x")])
        self.assertTrue(any("Return only the translated text" in line for line in lines))
        self.assertTrue(any("broken or invented markers" in line for line in lines))

    def test_retry_prompt_carries_the_lines(self):
        """The defect lines appear in the retry prompt."""
        lines = builder.defect_lines(self.encoded, "{name}", [])
        msgs = builder.DefaultAdapter().messages(builder.PromptInput(self.encoded, "de", {}, "", "plain", lines))
        self.assertIn("Your answer had <x1/> 0 times", msgs[-1]["content"])

    def test_repeated_word_lines(self):
        """A looped answer (loop.echo, loop.run) is told to write each word once; a soft repeat adds no line."""
        for check_id in ("loop.echo", "loop.run"):
            with self.subTest(check_id=check_id):
                lines = builder.defect_lines(self.encoded, "{name} {name}", [finding(check_id, "x")])
                self.assertIn(builder.LOOP_LINE, lines)
        self.assertNotIn(builder.LOOP_LINE, builder.defect_lines(self.encoded, "{name}", [finding("loop.repeat", "x")]))

    def test_english_copy_and_format_lines(self):
        """Write-path and format problems get named lines too."""
        lines = builder.defect_lines(self.encoded, None, [], [builder.ENGLISH_COPY, builder.FORMAT_JSON], "German")
        self.assertIn("Your answer was the English text; translate it into German.", lines)
        self.assertTrue(any("JSON only" in line for line in lines))


class AnswerTests(unittest.TestCase):
    """Answer parsing strips wrappers, never spans."""

    def setUp(self):
        """A plain unit."""
        self.encoded = en.encode(units.plan(parse("Save {0}", "vscode_l10n"), "de").unit.items, md.ModeConfig())

    def test_preamble_and_quotes_removed(self):
        """A "Here is...:" line and wrapping quotes the English lacks are removed."""
        self.assertEqual(builder.parse_answer('Here is the translation:\n"{0} speichern"', "plain", self.encoded),
                         ("{0} speichern", None))

    def test_structured(self):
        """JSON answers: the field is read; a bad body is a format problem."""
        self.assertEqual(builder.parse_answer('{"translation": "{0} speichern"}', "structured", self.encoded),
                         ("{0} speichern", None))
        self.assertEqual(builder.parse_answer("{nope", "structured", self.encoded), (None, builder.FORMAT_JSON))

    def test_empty_is_a_problem(self):
        """An empty answer is not a translation."""
        self.assertEqual(builder.parse_answer("  ", "plain", self.encoded), (None, builder.FORMAT_EMPTY))


class ProductContextTests(unittest.TestCase):
    """The project's ``context`` (description and audience) replaces the generic "a software product" alone."""

    def test_unset_keeps_the_generic_wording_word_for_word(self):
        """Absent or empty description and audience add nothing: the prompt is the one every snapshot pins."""
        plain = user_text("Save changes")
        self.assertEqual(user_text("Save changes", context={"about": "", "audience": ""}), plain)
        self.assertIn("for a software product.", plain)
        self.assertNotIn("About the product", plain)

    def test_description_and_audience_follow_the_task_line(self):
        """Both lines come right after the first line, before the per-string context."""
        text = user_text("Save changes", context={"about": "A budgeting app for families", "audience": "Parents",
                                                  "where": "a button"})
        lines = text.split("\n")
        self.assertEqual(lines[1:4], ["About the product: A budgeting app for families", "Its users: Parents",
                                      "Where it appears: a button"])

    def test_description_names_spans_as_the_model_sees_them(self):
        """A description quoting the string's element uses its stand-in, like the other context lines."""
        text = user_text("Port {0}", "vscode_l10n", md.ModeConfig("sentinel", {}),
                         {"about": "Shows {0} in the status bar"})
        self.assertIn("About the product: Shows ZZ0ZZ in the status bar", text)

    def test_batch_says_the_product_once(self):
        """A batch states the description once at the top, not once per string."""
        inputs = []
        for english in ("Save", "Open"):
            encoded = en.encode(units.plan(parse(english, "generic"), "de").unit.items, md.ModeConfig())
            inputs.append(builder.PromptInput(encoded, "de", {"about": "A notes app", "audience": "Students"}))
        content = builder.batch_messages(inputs)[-1]["content"]
        self.assertEqual(content.count("About the product: A notes app"), 1)
        self.assertEqual(content.count("Its users: Students"), 1)

    def test_index_translate_gets_the_product_as_a_note(self):
        """The native adapter carries the lines as English notes; unset keeps its plain prompt."""
        encoded = en.encode(units.plan(parse("Save changes", "generic"), "de").unit.items, md.ModeConfig("native", {}))
        content = builder.IndexTranslateAdapter().messages(
            builder.PromptInput(encoded, "de", {"about": "A notes app"}))[0]["content"]
        self.assertIn("（英文说明）About the product: A notes app", content)


class IndexTranslateTests(unittest.TestCase):
    """The ported Index-Translate card formats."""

    def test_template_without_constraints(self):
        """Nothing to constrain: still the constrained template (native mode, as rated), one user message.

        Fix: this used to expect the card's plain line, a format the benchmark never rated the model in.
        """
        encoded = en.encode(units.plan(parse("Save changes", "generic"), "de").unit.items, md.ModeConfig("native", {}))
        msgs = builder.IndexTranslateAdapter().messages(builder.PromptInput(encoded, "de", {}))
        self.assertEqual(len(msgs), 1)
        self.assertTrue(msgs[0]["content"].startswith("请将以下英语软件界面文本翻译成德语"))
        # No constraints block when there is nothing to constrain.
        self.assertNotIn("【约束要求】", msgs[0]["content"])

    def test_constrained_prompt_lists_elements(self):
        """Spans become a hard constraint with counts."""
        encoded = en.encode(units.plan(parse("Open {0}", "vscode_l10n"), "de").unit.items,
                            md.ModeConfig("native", {}))
        content = builder.IndexTranslateAdapter().messages(builder.PromptInput(encoded, "de", {}))[0]["content"]
        self.assertIn("【硬性要求】", content)
        self.assertIn("{0}（1次）", content)


if __name__ == "__main__":
    unittest.main()
