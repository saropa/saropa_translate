"""Control tokens in model output and in stored values (changelog_missed_duties A21, C10).

Why (saropa.com 2026-11-27): Qwen echoes ``/no_think``, ``<|im_end|>`` and ``<|endoftext|>`` into its
answer. 84 and 5 leaked entries reached the translation memory before a check caught them. Three
layers, each pinned here: the validator flags a token in a value (hard), the engine path cuts the exact
tokens from the raw reply before the answer is judged, and a stored value that already holds one is
listed as failed and gets a repair that cuts it out (with the repair engine's backup and Undo).
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
import engine_cases as ec  # noqa: E402
from hub.adapters import base as adapter_base  # noqa: E402
from hub.audit import levels  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.project_config import schema as pc  # noqa: E402
from hub.repair import engine as repair_engine  # noqa: E402
from hub.repair import fixes, kinds  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.validate import HARD, ValidateContext, validate  # noqa: E402
from hub.validate.leaks import strip_control_tokens  # noqa: E402

TOKENS = ("/no_think", "<|im_end|>", "<|endoftext|>")


def config() -> pc.ProjectConfig:
    """A minimal parsed config."""
    return pc.parse({"schema": pc.SCHEMA, "locales": ["de"],
                     "resources": [{"name": "app", "adapter": "arb", "source": "en.arb",
                                    "pattern": "{file_tag}.arb"}]}, "x")


class ValidatorTests(unittest.TestCase):
    """leak.think_token is a hard check for each of the three tokens."""

    def test_each_token_is_hard(self):
        """The token at the end, the start and the middle of a model answer."""
        for token in TOKENS:
            for value in (f"Ja {token}", f"{token}Ja", f"Ja {token} nein"):
                with self.subTest(value=value):
                    found = validate("Yes", value, ValidateContext("de", "generic"))
                    hit = [f for f in found if f.check_id == "leak.think_token"]
                    self.assertEqual(len(hit), 1)
                    self.assertEqual(hit[0].severity, HARD)

    def test_english_showing_the_token_is_not_a_leak(self):
        """A UI string that really contains the token is not flagged."""
        found = validate("Type /no_think to stop", "Tippe /no_think zum Stoppen", ValidateContext("de", "generic"))
        self.assertNotIn("leak.think_token", [f.check_id for f in found])


class StripTests(unittest.TestCase):
    """strip_control_tokens cuts exact tokens only."""

    def test_cases(self):
        """Position, spacing, newlines, several tokens, English that shows one, and text with none."""
        for text, english, expected in (
            ("Ja /no_think", "Yes", "Ja"),
            ("Ja<|im_end|>", "Yes", "Ja"),
            ("<|endoftext|>Ja", "Yes", "Ja"),
            ("a /no_think b", "x", "a b"),
            ("a<|im_end|> b", "x", "a b"),
            ("Zeile eins\n/no_think\nZeile zwei", "x", "Zeile eins\n\nZeile zwei"),
            ("Ja <|im_end|> <|endoftext|>", "x", "Ja"),
            ("a /no_think <|im_end|> b", "x", "a b"),
            ("Tippe /no_think", "Type /no_think", "Tippe /no_think"),
            ("Ja {n} <b>x</b> [[a]]", "Yes", "Ja {n} <b>x</b> [[a]]"),
            ("Das <think> bleibt", "x", "Das <think> bleibt"),
            ("Ja", "Yes", "Ja"),
        ):
            with self.subTest(text=text):
                self.assertEqual(strip_control_tokens(text, english), expected)


class EnginePathTests(unittest.TestCase):
    """The ladder cuts the tokens from the raw reply before judging it."""

    def test_token_in_reply_still_gives_a_clean_translation(self):
        """A model that appends a token on the first call is ok at step 1, with the token gone."""
        for token in TOKENS:
            with self.subTest(token=token):
                backend = FakeBackend([lambda call, token=token: f"Ja {token}"])
                result = LadderEngine(backend).translate(ec.request("Yes", "generic", "de"))
                self.assertEqual((result.status, result.value, result.attempts, result.step), (eb.OK, "Ja", 1, 1))
                self.assertEqual(len(backend.calls), 1)


class StoredValueTests(unittest.TestCase):
    """A stored value holding a token is listed as failed and has a repair."""

    ENGLISH, VALUE = "Yes", "Ja /no_think"

    def test_audit_lists_it_as_failed(self):
        """The audit's level of the stored text is failed, with leak.think_token among its hard checks."""
        resource = SimpleNamespace(name="app", profile="generic")
        ref = SimpleNamespace(path="de.arb", locale="de")
        entry = adapter_base.Entry("answerYes", self.ENGLISH, self.VALUE, "generic", {})
        row = levels._row(config(), resource, ref, entry, {})
        self.assertEqual(row.level, "failed")
        self.assertIn("leak.think_token", row.findings)

    def _row(self, value: str, extra_checks=()) -> repair_engine.Row:
        """A repair row for a stored value under the one check."""
        ctx = ValidateContext("de", "generic")
        ref = adapter_base.ResourceRef("arb", "de.arb", "de", "de", False)
        entry = adapter_base.Entry("answerYes", self.ENGLISH, value, "generic", {})
        resource = SimpleNamespace(name="app")
        return repair_engine.Row("p-0", kinds.GARBAGE, frozenset({"leak.think_token", *extra_checks}), ref, entry,
                                 resource, ctx)

    def test_repair_cuts_the_token(self):
        """The candidate repair removes the token and nothing else; the result re-validates clean."""
        for token in TOKENS:
            with self.subTest(token=token):
                fix = repair_engine.candidate(self._row(f"Ja {token}"))
                self.assertEqual((fix.kind, fix.after, fix.needs_review), (fixes.CONTROL_TOKEN, "Ja", False))

    def test_soft_note_beside_does_not_block_the_repair(self):
        """A soft finding in the same group does not turn a mechanical cut into a manual job."""
        fix = repair_engine.candidate(self._row("Ja /no_think", ("length.ratio",)))
        self.assertEqual(fix.after, "Ja")

    def test_other_hard_check_keeps_it_manual(self):
        """Another hard check in the group means more is wrong: no mechanical repair."""
        with self.assertRaises(fixes.NoFix):
            repair_engine.candidate(self._row("Ja /no_think", ("leak.prompt",)))

    def test_think_block_has_no_safe_fix(self):
        """A think block is not a token: cutting the tags would keep the reasoning text, so the repair is refused."""
        with self.assertRaises(fixes.NoFix):
            repair_engine.candidate(self._row("<think>hmm</think>Ja"))


if __name__ == "__main__":
    unittest.main()
