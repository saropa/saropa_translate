"""The benchmark scoring path repairs edge whitespace before checking, and records it as a soft finding."""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from bench import checks, codec, report, rescore, runner  # noqa: E402
from bench.adapters import qwen_chat  # noqa: E402
from hub.validate.edge_repair import REPAIRED_FINDING, UNREPAIRED_HARD_FINDING  # noqa: E402


def score(english: str, answer: str, source: dict | None = None):
    """(restored text, findings) of the runner's own scoring of a plain answer."""
    row = {"english": english, "source": source or {"project": "synthetic"}, "id": "r1", "key": "k", "category": "c"}
    planned = SimpleNamespace(candidate=SimpleNamespace(adapter=qwen_chat.QwenChatAdapter()), row=row,
                              locale="de", output="plain")
    built = SimpleNamespace(encoded=codec.encode(english, "raw"))
    return runner.Executor._score(None, planned, built, {"message": {"content": answer}})


class BenchRepairTests(unittest.TestCase):
    """What the benchmark stores for a repaired answer."""

    def test_edge_whitespace_no_longer_fails_and_is_flagged_soft(self):
        """Dropped leading space: restored, no hard finding, one soft output_repaired finding."""
        restored, found = score(" in {0}s", "in {0}s")
        self.assertEqual(restored, " in {0}s")
        self.assertEqual([f.id for f in checks.hard(found)], [])
        repaired = [f for f in found if f.id == REPAIRED_FINDING]
        self.assertEqual((len(repaired), repaired[0].severity, repaired[0].detail), (1, checks.SOFT, "edge_whitespace"))

    def test_typed_newlines_for_real_ones_pass(self):
        """The round-1 de case: typed backslash-n where English has two real breaks."""
        restored, found = score("a\n\nb", "x\\n\\ny")
        self.assertEqual(restored, "x\n\ny")
        self.assertEqual([f.id for f in checks.hard(found)], [])

    def test_interior_newline_loss_still_fails(self):
        """Dropped interior breaks are not guessed: the hard finding stays and nothing is flagged repaired."""
        restored, found = score("a\n\nb", "x y")
        self.assertEqual(restored, "x y")
        self.assertIn("newline_count", {f.id for f in checks.hard(found)})
        self.assertNotIn(REPAIRED_FINDING, {f.id for f in found})

    def test_real_defect_beside_a_repair_still_fails(self):
        """A dropped placeholder is judged exactly as before even when the edge is repaired too."""
        _restored, found = score(" in {0}s", "in s")
        self.assertIn("span_multiset", {f.id for f in checks.hard(found)})

    def test_rescore_keeps_the_repair_flag(self):
        """A hub re-score of a stored record keeps output_repaired (the hub validators cannot see it)."""
        record = {"translation": " in {0}s", "locale": "de", "row_id": "r1", "attempt": 1,
                  "findings": [{"id": REPAIRED_FINDING, "severity": "soft", "detail": "edge_whitespace"}]}
        row = {"english": " in {0}s", "source": {"project": "synthetic"}}
        new = rescore.rescore_record(record, row)
        self.assertIn(REPAIRED_FINDING, [f["id"] for f in new["findings"]])
        self.assertEqual(new["hard"], 0)

    def test_live_score_keeps_the_hard_count_before_the_repair(self):
        """A repaired answer that failed before: the soft finding carries 1, so 'before' is not the repaired count."""
        _restored, found = score(" in {0}s", "in {0}s")
        before = [f for f in found if f.id == UNREPAIRED_HARD_FINDING]
        self.assertEqual((len(before), before[0].severity, before[0].detail), (1, checks.SOFT, "1"))
        # An answer the repair did not touch carries no such finding.
        _restored, found = score("hello", "hallo")
        self.assertNotIn(UNREPAIRED_HARD_FINDING, {f.id for f in found})

    def test_rescore_keeps_the_live_before_count_and_the_raw_answer(self):
        """Re-scoring a record twice must not turn 'before' into the repaired verdict."""
        row = {"id": "r1", "english": " in {0}s", "source": {"project": "synthetic"}}
        live = {"translation": " in {0}s", "locale": "de", "row_id": "r1", "attempt": 1, "hard_unrepaired": 1,
                "findings": [{"id": REPAIRED_FINDING, "severity": "soft", "detail": "edge_whitespace"}]}
        self.assertEqual(rescore.rescore_record(live, row)["hard_unrepaired"], 1)
        once = rescore.rescore_record({"translation": "in {0}s", "locale": "de", "row_id": "r1", "attempt": 1,
                                       "findings": []}, row)
        twice = rescore.rescore_record(once, row)
        self.assertEqual((once["hard_unrepaired"], twice["hard_unrepaired"], twice["hard"]), (1, 1, 0))
        self.assertEqual(twice["translation_unrepaired"], "in {0}s")

    def test_report_counts_repaired_rows_apart_from_failures(self):
        """The report's per-system counter sees the soft finding; the hard-fail count does not."""
        stats = report._new_stats()
        rec = {"findings": [{"id": REPAIRED_FINDING, "severity": "soft", "detail": "edge_whitespace"}],
               "wall_s": 1.0, "hard": 0}
        report._accumulate(stats, rec, rec, None, "de")
        self.assertEqual((stats["repaired"], stats["final_fail"]), (1, 0))


if __name__ == "__main__":
    unittest.main()
