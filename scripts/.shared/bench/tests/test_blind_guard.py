"""Blind export refuses runs with nothing to judge instead of writing a useless sheet."""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402,F401

import csv  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from bench import blind  # noqa: E402


def _rec(row_id, translation, attempt=1, phase="full"):
    """One results.jsonl record shaped like the runner's."""
    return {"candidate": "A", "mode": "raw", "output": "plain", "locale": "de", "row_id": row_id,
            "phase": phase, "attempt": attempt, "translation": translation, "hard": 0}


def _run_dir(records):
    """A temp run folder holding *records* as results.jsonl."""
    d = Path(tempfile.mkdtemp(prefix="blind_guard_"))
    (d / "results.jsonl").write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    return d


class BlindGuardTest(unittest.TestCase):
    """Each useless-sheet case raises NothingToJudge with its own message id; good runs still export."""

    ROWS = {"r1": {"english": "Hello", "context": "greeting"}}

    def test_no_final_answers(self):
        # Only a transient error (attempt 0): nothing a judge can rate.
        with self.assertRaises(blind.NothingToJudge) as cm:
            blind.export(_run_dir([_rec("r1", "x", attempt=0)]), Path(tempfile.mkdtemp()), self.ROWS)
        self.assertEqual(cm.exception.key, "bench.blind.none")

    def test_only_blank_answers(self):
        with self.assertRaises(blind.NothingToJudge) as cm:
            blind.export(_run_dir([_rec("r1", "  ")]), Path(tempfile.mkdtemp()), self.ROWS)
        self.assertEqual(cm.exception.key, "bench.blind.blank")
        self.assertEqual(cm.exception.params["blank"], 1)

    def test_wrong_set(self):
        # The set has no row r1: the English column would be blank.
        with self.assertRaises(blind.NothingToJudge) as cm:
            blind.export(_run_dir([_rec("r1", "Hallo")]), Path(tempfile.mkdtemp()), {"other": {}})
        self.assertEqual(cm.exception.key, "bench.blind.set_mismatch")

    def test_good_run_skips_blank_rows_only(self):
        out = Path(tempfile.mkdtemp())
        run = _run_dir([_rec("r1", "Hallo"), _rec("r2", "")])
        counts = blind.export(run, out, self.ROWS)
        self.assertEqual(counts["items"], 1)
        rows = list(csv.DictReader(open(out / "judgments.csv", encoding="utf-8-sig")))
        self.assertEqual((rows[0]["english"], rows[0]["translation"]), ("Hello", "Hallo"))

    def test_messages_exist_with_fix(self):
        # Every refusal has a plain message that links to the tab where the fix is.
        from hub.l10n import t
        for key in ("bench.blind.none", "bench.blind.blank", "bench.blind.set_mismatch"):
            self.assertIn("(tab:benchmark)", t(key, blank=1))


if __name__ == "__main__":
    unittest.main()
