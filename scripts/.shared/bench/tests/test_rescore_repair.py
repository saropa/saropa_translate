"""Re-scoring applies the whitespace and line-break repair and keeps both verdicts."""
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

from bench import rescore  # noqa: E402
from hub.validate.edge_repair import REPAIRED_FINDING  # noqa: E402

ROW = {"id": "r1", "english": " in {0}s", "source": {"project": "synthetic"}}


def stored(translation, findings=None) -> dict:
    """A results.jsonl answer as a run made before the repair step would have stored it."""
    return {"candidate": "A", "mode": "raw", "output": "plain", "phase": "full", "locale": "de", "row_id": "r1",
            "attempt": 1, "translation": translation, "findings": findings or [], "hard": 1}


class RescoreRepairTests(unittest.TestCase):
    """rescore_record on single answers."""

    def test_edge_whitespace_is_repaired_and_both_verdicts_kept(self):
        """The dropped leading space is restored: clean after repair, failing before, the original text kept."""
        new = rescore.rescore_record(stored("in {0}s"), ROW)
        self.assertEqual(new["translation"], " in {0}s")
        self.assertEqual(new["translation_unrepaired"], "in {0}s")
        self.assertEqual((new["hard"], new["hard_unrepaired"]), (0, 1))
        self.assertEqual(new["hard_ids_unrepaired"], ["parity.whitespace_edge"])
        self.assertEqual(new["repairs"], ["edge_whitespace"])
        note = [f for f in new["findings"] if f["id"] == REPAIRED_FINDING]
        self.assertEqual((len(note), note[0]["severity"]), (1, "soft"))

    def test_unrepairable_answer_keeps_its_failure(self):
        """A lost placeholder is not repaired: hard both before and after, no repair kinds."""
        new = rescore.rescore_record(stored(" in s"), ROW)
        self.assertEqual((new["hard"], new["hard_unrepaired"], new["repairs"]), (1, 1, []))
        self.assertEqual(new["translation"], " in s")

    def test_stored_repair_note_is_not_lost_or_doubled(self):
        """A run made after the repair step already stored the kinds; they stay, once."""
        done = stored(" in {0}s", [{"id": REPAIRED_FINDING, "severity": "soft", "detail": "edge_whitespace"}])
        new = rescore.rescore_record(done, ROW)
        self.assertEqual(new["repairs"], ["edge_whitespace"])
        self.assertEqual(sum(f["id"] == REPAIRED_FINDING for f in new["findings"]), 1)

    def test_missing_translation_is_untouched(self):
        """An unparseable structured answer has no text: nothing to repair, still reported as empty."""
        new = rescore.rescore_record(stored(None, [{"id": "structured_parse", "severity": "hard", "detail": "x"}]), ROW)
        self.assertEqual((new["translation"], new["repairs"]), (None, []))
        self.assertGreaterEqual(new["hard"], 1)


class RescoreRunTests(unittest.TestCase):
    """The folder-level pass counts what the repair did."""

    def test_counts_and_original_folder_untouched(self):
        """One repaired-clean answer is counted as repaired and fixed; the source results file is unchanged."""
        with tempfile.TemporaryDirectory(prefix="bench_rescore_repair_") as tmp:
            src, out = Path(tmp) / "run", Path(tmp) / "out"
            src.mkdir()
            out.mkdir()
            line = json.dumps(stored("in {0}s"))
            (src / "results.jsonl").write_text(line + "\n", encoding="utf-8")
            counts = rescore.rescore(src, out, {"r1": ROW})
            self.assertEqual((counts["answers"], counts["repaired"], counts["fixed_by_repair"]), (1, 1, 1))
            self.assertEqual((src / "results.jsonl").read_text(encoding="utf-8"), line + "\n")
            change = json.loads((out / rescore.CHANGES_FILE).read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(change["repairs"], ["edge_whitespace"])


if __name__ == "__main__":
    unittest.main()
