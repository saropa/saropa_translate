"""Golden verdict runner: hub.validate against every golden record (WS04 task 3).

Why: plan 3.12 says every validator must reject every ``reject`` record
with the stated finding and accept every ``accept`` record. This runner is
the corpus owner's check of that rule; WS03 keeps its own copy
(``test_validate_golden.py``) so a validator change fails in its own
workstream first. Each record runs under its own subtest so one failure
names the file, line and the findings that were returned.

Rules, as stated in the C3 docstring of ``test_golden_schema.py``:

* a ``reject`` passes when one hard finding has the stated id, or starts
  with the stated family prefix (``parity.``), and the value is not
  hard-clean;
* an ``accept`` passes when no finding is hard (soft findings route to
  review and never block, plan 3.10);
* ``context`` fills the ValidateContext fields; absent fields take the C2
  defaults.

The incident fixtures that state a finding per candidate (invariant 12)
are checked the same way, so the write-path tests built on them (WS09)
start from verdicts the validators already give.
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

from hub.validate import ValidateContext, is_hard_clean, validate  # noqa: E402

GOLDEN = _hub_env.REPO / "tests" / "golden" / "placeholders"
INCIDENTS = _hub_env.REPO / "tests" / "incidents"


def _records() -> list[tuple[str, dict]]:
    """Every golden record as ("file:line", record), in file and line order."""
    out = []
    for path in sorted(GOLDEN.glob("*.jsonl")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            out.append((f"{path.name}:{number}", json.loads(line)))
    return out


def _context(locale: str, profile: str, extra: dict | None) -> ValidateContext:
    """ValidateContext for one record; missing context fields keep the C2 defaults."""
    extra = extra or {}
    return ValidateContext(
        locale=locale,
        profile=profile,
        dnt_terms=tuple(extra.get("dnt_terms", ())),
        parity_exception=bool(extra.get("parity_exception", False)),
        known_bad_values=frozenset(extra.get("known_bad_values", ())),
    )


def _matches(stated: str, check_id: str) -> bool:
    """A stated finding matches an id exactly, or as a family prefix ending in '.'."""
    return check_id == stated or (stated.endswith(".") and check_id.startswith(stated))


def _hard(findings) -> list[str]:
    """Ids of the hard findings, for assertions and failure messages."""
    return [f.check_id for f in findings if f.severity == "hard"]


class GoldenVerdictTests(unittest.TestCase):
    """Each golden record gets its stated verdict."""

    RECORDS = _records()

    def test_corpus_loaded(self):
        """The runner saw the corpus; an empty glob would pass every subtest vacuously."""
        self.assertGreaterEqual(len(self.RECORDS), 65)

    def test_every_record(self):
        """Rejects carry the stated hard finding; accepts are hard-clean."""
        for where, r in self.RECORDS:
            with self.subTest(record=where, note=r["note"]):
                findings = validate(r["english"], r["value"], _context(r["locale"], r["profile"], r.get("context")))
                hard = _hard(findings)
                # Accept: nothing may block the write.
                if r["expected"] == "accept":
                    self.assertTrue(is_hard_clean(findings), f"hard findings on an accept row: {hard}")
                else:
                    self.assertFalse(is_hard_clean(findings), "reject row is hard-clean")
                    self.assertTrue(any(_matches(r["finding"], h) for h in hard),
                                    f"stated {r['finding']!r}, got {hard}")


class IncidentVerdictTests(unittest.TestCase):
    """Incident candidates that state a finding get it from the validators."""

    def test_candidate_findings(self):
        """Every setup candidate with a "finding" is refused with that finding."""
        checked = 0
        for path in sorted(INCIDENTS.glob("*.json")):
            fixture = json.loads(path.read_text(encoding="utf-8"))
            setup = fixture["setup"]
            for candidate in setup.get("candidates", ()):
                # Plain-string candidates (invariant 1) are write-path checks, not validator ones.
                if not isinstance(candidate, dict) or "finding" not in candidate:
                    continue
                checked += 1
                with self.subTest(file=path.name, value=candidate["value"]):
                    ctx = _context(setup["locale"], setup["profile"], None)
                    findings = validate(setup["english"], candidate["value"], ctx)
                    self.assertIn(candidate["finding"], _hard(findings))
        # Invariant 12 (T5) states three candidates; fewer means the fixture changed shape.
        self.assertGreaterEqual(checked, 3)


if __name__ == "__main__":
    unittest.main()
