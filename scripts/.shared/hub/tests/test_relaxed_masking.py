"""Relaxed masking (saropa.com brand-only retry) in the attempt ladder.

Why: a unit with many stand-ins that the model keeps dropping failed twice and, when the alternate mode
did not help, parked. saropa.com then retried once with only product names masked. The hub's step 3
(raw <-> tag for the failing kinds) covers a few stand-ins; for a unit above ``RELAXED_SPAN_THRESHOLD`` the
ladder now adds one relaxed call. Fake backend only; no model runs.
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
from hub.engines.fake import FakeBackend, pseudo_translate  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402

# 10 pairs = 20 markup stand-ins plus a brand: more than the threshold.
MANY = " ".join(f"[[b{i}]]w{i}[[/b{i}]]" for i in range(10)) + " by Saropa"
FEW = "Click [[a]]here[[/a]] now"


def drops_tags(call: eb.ModelCall) -> str:
    """A model that drops every stand-in shown as a tag and keeps raw text: it only survives raw form."""
    return pseudo_translate(call.unit_text, call.forms) if "<g" not in call.unit_text else "Nur Text"


def run(english: str, script):
    """(result, backend) for one html_tm request in tag mode."""
    backend = FakeBackend(script)
    req = ec.request(english, "html_tm", kind_modes={})
    return LadderEngine(backend, split_chars=10_000).translate(req), backend


class ModeTests(unittest.TestCase):
    """ModeConfig.relaxed_for."""

    def test_relaxes_non_brand_kinds_only(self):
        """Tag kinds go raw; dnt keeps its configured form."""
        cfg = md.ModeConfig(md.TAG, {})
        relaxed = cfg.relaxed_for({"markup_open", "markup_close", "dnt"})
        self.assertEqual(relaxed.mode_for("markup_open"), md.RAW)
        self.assertEqual(relaxed.mode_for("dnt"), md.TAG)

    def test_nothing_to_relax_is_none(self):
        """Already raw (or fixed) kinds give no new prompt."""
        cfg = md.ModeConfig(md.RAW, {})
        self.assertIsNone(cfg.relaxed_for({"markup_open", "icu_pound", "newline"}))


class LadderTests(unittest.TestCase):
    """The relaxed step runs only for a unit with many stand-ins."""

    def test_many_stand_ins_get_a_relaxed_call(self):
        """Tags dropped in calls 1-3 (the third is the alternate): a relaxed fourth call passes at step 3."""
        # The alternate (markup to raw) is asked for the failing kinds, so make it fail too: only the
        # relaxed call (every non-brand kind raw) is answered cleanly.
        seen = []

        def script(call):
            seen.append(call.unit_text)
            return pseudo_translate(call.unit_text, call.forms) if len(seen) == 4 else "kein"

        result, backend = run(MANY, [script])
        self.assertEqual(len(backend.calls), 4)
        self.assertEqual((result.status, result.step), (eb.OK, 3))
        # The relaxed prompt shows the markup raw.
        self.assertIn("[[b0]]", backend.calls[3].unit_text)

    def test_few_stand_ins_do_not(self):
        """A short unit never gets the extra call: the ladder goes on to the split/park as before."""
        _result, backend = run(FEW, ["drop"])
        self.assertLessEqual(len(backend.calls), 4)
        # The relaxed prompt would equal the alternate here; the call list must not repeat the third prompt.
        texts = [c.unit_text for c in backend.calls]
        # No prompt text is sent twice after the retry (the relaxed prompt would only repeat the alternate).
        self.assertEqual(len(texts) - len(set(texts)), texts.count(texts[0]) - 1)


if __name__ == "__main__":
    unittest.main()
