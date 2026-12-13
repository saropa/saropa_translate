"""Empty ``[[x]][[/x]]`` pair at the edge of a unit (saropa.com ``_split_empty_edges``).

Why: masked, an empty pair at a segment edge became two adjacent stand-ins that the model dropped or merged,
so the whole string parked. Code now keeps the pair around the answer, like edge whitespace; the model never
sees it. Fake backend only; no model runs.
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
from hub.engines import base as eb  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.prompts import units  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402

LEAD = "[[a]][[/a]][[b]]Emergency [[c]]25[[/c]][[/b]]"
TRAIL = "Frequently asked question [[c]][[/c]]"


def level(english: str) -> units.Unit:
    """The top unit of *english* parsed as html_tm."""
    return units.plan(parse(english, "html_tm"), "de").unit


class PlanTests(unittest.TestCase):
    """The unit holds no empty edge pair; code keeps it."""

    def test_leading_pair_peeled(self):
        """The empty [[a]] pair leaves the unit and joins the code-kept lead."""
        unit = level(LEAD)
        self.assertEqual(unit.lead, "[[a]][[/a]]")
        self.assertEqual(unit.text, "[[b]]Emergency [[c]]25[[/c]][[/b]]")

    def test_trailing_pair_peeled_with_space(self):
        """A trailing pair and the space before it leave the unit."""
        unit = level(TRAIL)
        self.assertEqual((unit.text, unit.trail), ("Frequently asked question", " [[c]][[/c]]"))

    def test_both_edges_and_whitespace_between_pairs(self):
        """Pairs on both sides, blanks between pairs, and edge whitespace all stay byte for byte."""
        english = " [[a]][[/a]] [[b]][[/b]] Hello [[c]][[/c]] "
        unit = level(english)
        self.assertEqual(unit.text, "Hello")
        self.assertEqual(unit.lead + unit.text + unit.trail, english)

    def test_inner_empty_pair_stays(self):
        """An empty pair inside the text is not an edge; it stays."""
        unit = level("Hello [[a]][[/a]] world")
        self.assertEqual((unit.lead, unit.trail), ("", ""))
        self.assertEqual(unit.text, "Hello [[a]][[/a]] world")

    def test_only_empty_pairs_left_whole(self):
        """A string of nothing but empty pairs is left as it was (no word to translate)."""
        unit = level("[[a]][[/a]][[b]][[/b]]")
        self.assertEqual((unit.lead, unit.trail, unit.text), ("", "", "[[a]][[/a]][[b]][[/b]]"))
        self.assertFalse(unit.needs_model)

    def test_non_empty_pair_is_not_peeled(self):
        """A pair with words between its halves is real markup."""
        unit = level("[[a]]Go[[/a]] now")
        self.assertEqual((unit.lead, unit.text), ("", "[[a]]Go[[/a]] now"))


class LadderTests(unittest.TestCase):
    """End to end on the fake backend: the pair survives and the model never sees it."""

    def _run(self, english: str):
        backend = FakeBackend(["ok"])
        req = ec.request(english, "html_tm", kind_modes={})
        return LadderEngine(backend, split_chars=200).translate(req), backend

    def test_leading_empty_pair_survives(self):
        """The value keeps the pair, translation succeeds at step 1, and the model text lacks the pair."""
        result, backend = self._run(LEAD)
        self.assertEqual((result.status, result.step), (eb.OK, 1))
        self.assertTrue(result.value.startswith("[[a]][[/a]]"))
        self.assertNotIn("[[a]]", backend.calls[0].unit_text)

    def test_trailing_empty_pair_survives(self):
        """Same for a trailing pair, with the space before it."""
        result, backend = self._run(TRAIL)
        self.assertEqual(result.status, eb.OK)
        self.assertTrue(result.value.endswith(" [[c]][[/c]]"))
        self.assertNotIn("[[c]]", backend.calls[0].unit_text)


if __name__ == "__main__":
    unittest.main()
