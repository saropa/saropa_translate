"""WS15 task 7: re-score stored outputs with the hub validators; the result equals a hand count."""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402

import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from contextlib import redirect_stdout  # noqa: E402

from bench import report, rescore, testset  # noqa: E402

sys.path.insert(0, str(_bench_env.SHARED / "commands"))
import cmd_bench_rescore as bench_rescore  # noqa: E402

# Synthetic stored run: seven German answers of candidate A plus one transient
# error. No model produced them; each was written to hit one known case.
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "rescore_run"
ROWS = {r["id"]: r for r in testset.load(_bench_env.SET_PATH)}

# Hand count of the fixture, answer by answer (attempt 1, in file order):
#   1 first_run.007, every placeholder kept            -> clean
#   2 placeholder_dense.002, {2} dropped             -> hard: parity.count
#   3 placeholder_dense.001, sentinel ZZ1ZZ left over  -> hard: residue.mask
#   4 icu.001, "plural" translated as "plurale"        -> hard: icu.keyword_translated
#   5 markup.004, bold markers dropped                 -> hard: parity.count
#     (stored clean: it was scored before the benchmark knew bold, task 5)
#   6 short_label.001, "Öffnen"                        -> clean
#   7 short_label.001, structured answer not JSON      -> hard: empty, structured_parse (kept)
#   8 attempt 0 transient error                        -> skipped, copied as is
HAND_HARD_IDS = [[], ["parity.count"], ["residue.mask"], ["icu.keyword_translated"], ["parity.count"], [],
                 ["empty", "structured_parse"]]


class RescoreTest(unittest.TestCase):
    """The stored answers are re-checked with hub.validate; nothing reruns."""

    @classmethod
    def setUpClass(cls):
        """Re-score the fixture once into a temp folder through the command."""
        cls.out = Path(tempfile.mkdtemp(prefix="bench_ws15_rescore_"))
        buf = io.StringIO()
        with redirect_stdout(buf):
            cls.code = bench_rescore.main(["--in", str(FIXTURE), "--out", str(cls.out)])
        cls.stdout = buf.getvalue()
        cls.records = [json.loads(x) for x in (cls.out / "results.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_equals_hand_count(self):
        """Hard finding IDs per answer equal the hand count; the totals line says so."""
        self.assertEqual(self.code, 0)
        answers = [r for r in self.records if r["attempt"] >= 1]
        got = [sorted(f["id"] for f in r["findings"] if f["severity"] == "hard") for r in answers]
        self.assertEqual(got, HAND_HARD_IDS)
        self.assertEqual([r["hard"] for r in answers], [len(ids) for ids in HAND_HARD_IDS])
        self.assertIn("re-scored 7 answers", self.stdout)
        self.assertIn("1 now hard, 0 now clean; skipped 1", self.stdout)

    def test_changes_and_originals_kept(self):
        """The flipped verdict is listed; old findings stay under bench_findings; the error line is copied."""
        changes = [json.loads(x) for x in (self.out / rescore.CHANGES_FILE).read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(c["row_id"], c["bench_hard_ids"], c["hub_hard_ids"]) for c in changes],
                         [("markup.004", [], ["parity.count"])])
        self.assertTrue(all("bench_findings" in r for r in self.records if r["attempt"] >= 1))
        self.assertEqual(self.records[-1]["error"], "OllamaError: fixture transient error")
        meta = json.loads((self.out / "run_meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["rescored"]["validator"], "hub.validate")
        self.assertTrue((self.out / "loads.jsonl").is_file())

    def test_report_reads_rescored_folder(self):
        """bench_report counts hub IDs: plain rows 6 with 4 failing and 1 ICU break; the structured row fails."""
        summary = report.summarize(self.out)
        stats = summary["systems"][("A", "raw", "plain")]
        self.assertEqual((stats["rows"], stats["final_fail"], stats["icu_breaks"]), (6, 4, 1))
        structured = summary["systems"][("A", "raw", "structured")]
        self.assertEqual((structured["rows"], structured["final_fail"]), (1, 1))

    def test_fixture_unchanged_and_in_place_refused(self):
        """The source folder is read only: writing into it is refused."""
        before = (FIXTURE / "results.jsonl").read_bytes()
        with self.assertRaises(ValueError):
            rescore.rescore(FIXTURE, FIXTURE, ROWS)
        self.assertEqual((FIXTURE / "results.jsonl").read_bytes(), before)

    def test_profile_mapping(self):
        """ARB rows get the ICU profile; synthetic and bundle rows get theirs."""
        self.assertEqual(rescore.profile_for({"file": "x/app_en.arb"}), "arb")
        self.assertEqual(rescore.profile_for({"project": "synthetic", "file": ""}), "generic")
        self.assertEqual(rescore.profile_for({"project": "saropa.com", "file": "x.json"}), "html_tm")
        self.assertEqual(rescore.profile_for({"project": "saropa_lints", "file": "en.json"}), "vscode_l10n")


if __name__ == "__main__":
    unittest.main()
