"""Golden corpus verdicts for hub.validate (WS03 tasks 2-7 acceptance; corpus from WS04).

Why: plan 3.12 says every validator must reject every `reject` record with
the stated finding and accept every `accept` record. WS04 owns the runner
`test_golden_verdicts.py` (its task 3); this file is WS03's own proof that
the checks meet the corpus as merged, so a check change that breaks a
golden row fails in this workstream first.

A `reject` passes when one hard finding has the stated id, or starts with
the stated family prefix (`parity.`). An `accept` passes when no finding
is hard: soft findings route to review and never block (plan 4.1).
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402
from hub.validate import ValidateContext, is_hard_clean, validate  # noqa: E402


def ids(english, value, locale="de", profile="generic", **ctx):
    """Check ids of every finding for one value (helper shared by the tests below)."""
    return [f.check_id for f in validate(english, value, ValidateContext(locale, profile, **ctx))]

import json  # noqa: E402

from hub.validate import HARD_IDS  # noqa: E402

GOLDEN = _hub_env.REPO / "tests" / "golden" / "placeholders"


def _records():
    """Every golden record with its file name, in file and line order."""
    for path in sorted(GOLDEN.glob("*.jsonl")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            # Blank lines are not records (the schema test forbids them anyway).
            if line.strip():
                yield f"{path.name}:{n}", json.loads(line)


def _matches(stated: str, check_id: str) -> bool:
    """A stated finding matches an id exactly, or as a family prefix ending in '.'."""
    return check_id == stated or (stated.endswith(".") and check_id.startswith(stated))


class GoldenVerdictTests(unittest.TestCase):
    """Each record's verdict and finding."""

    def test_every_record(self):
        """Rejects carry the stated hard finding; accepts are hard-clean."""
        records = list(_records())
        self.assertGreater(len(records), 50)
        for where, r in records:
            with self.subTest(where=where, note=r["note"]):
                ctx = ValidateContext(r["locale"], r["profile"], **r.get("context", {}))
                found = validate(r["english"], r["value"], ctx)
                if r["expected"] == "accept":
                    self.assertTrue(is_hard_clean(found), [f.detail for f in found])
                else:
                    hard = [f.check_id for f in found if f.severity == "hard"]
                    self.assertTrue(any(_matches(r["finding"], h) for h in hard), (r["finding"], hard))

    def test_every_hard_id_is_exercised(self):
        """Each hard id is the stated finding of at least one reject row."""
        stated = {r["finding"] for _, r in _records() if r["expected"] == "reject"}
        for cid in HARD_IDS:
            with self.subTest(check_id=cid):
                self.assertIn(cid, stated)


if __name__ == "__main__":
    unittest.main()
