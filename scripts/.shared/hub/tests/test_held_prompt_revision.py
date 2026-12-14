"""Parked texts stay held across a prompt bump that changed only brand-term prompts (fake data, no model).

Bug: the bump to prompt version 13 changed only the prompt of a text holding a masked brand term, but
``held_reason`` compared the park's version for equality, so every held text of every language was sent again
(model calls for nothing). A park of a ``PLAIN_TEXT_SAME_AS`` version now stays held for a brand-free English and
is released when the English holds a brand term.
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

from hub.engines import base as eb  # noqa: E402
from hub.memory._common import value_hash  # noqa: E402
from hub.prompts import PLAIN_TEXT_SAME_AS, PLAIN_TEXT_SAME_AS_REVIEWED_AT, PROMPT_VERSION  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.translate.parking import HOLD_REPEAT  # noqa: E402

PLAIN = "Keep {count} files"
BRANDED = "Saropa keeps {count} files"


def _park(english: str, version: str, hold: str | None = HOLD_REPEAT) -> dict:
    """A fake park record of *english* made under prompt *version*, held for *hold*."""
    return {"source_hash": value_hash(english), "model": "m:1", "prompt_version": version,
            "reason": eb.REASON_FINDINGS, "hold": hold}


class HeldAcrossPromptBumpTests(unittest.TestCase):
    def test_plain_text_of_the_previous_version_stays_held(self):
        """A park of version 12 stays held for an English with no brand term."""
        self.assertIn("12", PLAIN_TEXT_SAME_AS)
        self.assertTrue(runner.held_reason(_park(PLAIN, "12"), PLAIN, "m:1", has_brand=lambda: False))

    def test_branded_text_of_the_previous_version_is_released(self):
        """The prompt of a text with a brand term differs from version 12, so it is sent again once."""
        self.assertFalse(runner.held_reason(_park(BRANDED, "12"), BRANDED, "m:1", has_brand=lambda: True))

    def test_unknown_brand_answer_keeps_the_old_equality(self):
        """A caller that cannot say asks again (the safe side), as before the fix."""
        self.assertFalse(runner.held_reason(_park(PLAIN, "12"), PLAIN, "m:1"))

    def test_current_version_stays_held_without_asking(self):
        """A park of the current version is held and never evaluates the brand probe."""
        def boom() -> bool:
            raise AssertionError("the brand probe must not run for a current park")
        self.assertTrue(runner.held_reason(_park(PLAIN, PROMPT_VERSION), PLAIN, "m:1", has_brand=boom))

    def test_older_version_than_the_listed_ones_is_released(self):
        """A version before 12 had another prompt for every text: released whether or not a brand is present."""
        self.assertFalse(runner.held_reason(_park(PLAIN, "11"), PLAIN, "m:1", has_brand=lambda: False))

    def test_other_holds_rules_unchanged(self):
        """A park with no hold code, another model or another English is still asked again."""
        self.assertFalse(runner.held_reason(_park(PLAIN, "12", hold=None), PLAIN, "m:1", has_brand=lambda: False))
        self.assertFalse(runner.held_reason(_park(PLAIN, "12"), PLAIN, "other:2", has_brand=lambda: False))
        self.assertFalse(runner.held_reason(_park(PLAIN, "12"), PLAIN + "!", "m:1", has_brand=lambda: False))

    def test_probe_matches_the_effective_list_and_the_project_terms(self):
        """The runner's probe finds a shipped brand and a project term, and nothing in plain text."""
        class Config:
            name = "fake"
            dnt_terms = ("Zorblax",)
        self.assertTrue(runner._brand_probe(Config, BRANDED)())  # noqa: SLF001
        self.assertTrue(runner._brand_probe(Config, "Open Zorblax now")())  # noqa: SLF001
        self.assertFalse(runner._brand_probe(Config, PLAIN)())  # noqa: SLF001



class PlainTextSetMaintainedTests(unittest.TestCase):
    """A PROMPT_VERSION bump must come with a review of PLAIN_TEXT_SAME_AS (fails until the reviewer says so)."""

    def test_set_was_reviewed_for_this_prompt_version(self):
        # The recorded review version trails PROMPT_VERSION only when someone bumped the prompt and skipped the step.
        self.assertEqual(
            PLAIN_TEXT_SAME_AS_REVIEWED_AT, PROMPT_VERSION,
            "PROMPT_VERSION changed without reviewing PLAIN_TEXT_SAME_AS: in hub/prompts/__init__.py add the previous "
            "version to PLAIN_TEXT_SAME_AS if the new prompt is unchanged for brand-free text, then set "
            "PLAIN_TEXT_SAME_AS_REVIEWED_AT to the new PROMPT_VERSION.")

    def test_current_version_is_never_listed_as_older(self):
        # The current version listed as "older" would release nothing and hide a wrong edit of the set.
        self.assertNotIn(PROMPT_VERSION, PLAIN_TEXT_SAME_AS)


if __name__ == "__main__":
    unittest.main()
