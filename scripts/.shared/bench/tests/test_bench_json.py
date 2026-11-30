"""``bench_report --json`` and the benchmark progress lines (W2-15), on the stored fixture run.

Why: the Benchmark screen reads ``bench-report.v1`` and the progress lines.
Without --out the check must write nothing. No model runs: the report reads
stored answers, and the progress hook is driven with a stand-in executor.
"""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402

import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import types  # noqa: E402
import unittest  # noqa: E402
from contextlib import redirect_stderr, redirect_stdout  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(_bench_env.SHARED / "commands"))
import cmd_bench_report as bench_report  # noqa: E402
import cmd_bench_rescore as bench_rescore  # noqa: E402
import cmd_bench_run as bench_run  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "rescore_run"
SCREENS = _bench_env.REPO / "extension" / "test" / "fixtures" / "screens"
PREFIX = "saropa-progress: "


def call(main, argv):
    """Run a command main with output captured and progress lines on."""
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, {"SAROPA_PROGRESS": "json"}), redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


def steps(err: str) -> list:
    """The progress records of a captured stderr."""
    return [json.loads(x[len(PREFIX):]) for x in err.splitlines() if x.startswith(PREFIX)]


class BenchJsonTest(unittest.TestCase):
    """The offline report in JSON."""

    def setUp(self):
        """A copy of the stored run, with the full-set combination the report needs."""
        tmp = tempfile.TemporaryDirectory(prefix="bench_json_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.run_dir = self.tmp / "run"
        shutil.copytree(FIXTURE, self.run_dir)
        meta_path = self.run_dir / "run_meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["full_combo"] = {"A": ["raw", "plain"]}
        meta_path.write_text(json.dumps(meta), encoding="utf-8")

    def tree(self) -> dict:
        """Every file of the temp folder, to prove nothing was written."""
        return {str(p): p.read_bytes() for p in sorted(self.tmp.rglob("*")) if p.is_file()}

    def test_without_out_writes_nothing(self):
        """The document has the contract's fields and no file appears."""
        before = self.tree()
        code, out, err = call(bench_report.main, ["--in", str(self.run_dir), "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.tree(), before)
        doc = json.loads(out)
        want = json.loads((SCREENS / "bench-report.ok.json").read_text(encoding="utf-8"))
        self.assertEqual(set(doc), set(want))
        self.assertEqual(set(doc["models"][0]), set(want["models"][0]))
        self.assertEqual((doc["report"], doc["quality"]), (None, None))
        model = doc["models"][0]
        # Unjudged: the quality figures are unknown, never zero.
        self.assertEqual((model["judged"], model["good_rate"], model["wrong_rate"]), (0, None, None))
        self.assertEqual(model["sample"], 6)
        # The hand count of the fixture (test_rescore): 6 plain rows; the stored findings give the rate.
        self.assertTrue(0 <= model["broken_rate"] <= 1)
        self.assertIsNot(model["gate_pass"], True)
        self.assertEqual([r["step"] for r in steps(err)], ["read"])

    def test_with_out_writes_both_files(self):
        """--out writes the Markdown and the quality file and names them."""
        out_file = self.tmp / "out" / "report.md"
        code, out, err = call(bench_report.main, ["--in", str(self.run_dir), "--json", "--out", str(out_file)])
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(Path(doc["report"]), out_file.resolve())
        self.assertTrue(Path(doc["quality"]).is_file())
        self.assertEqual([r["step"] for r in steps(err)], ["read", "write"])

    def test_empty_and_missing_folder(self):
        """An empty run folder is an empty document; a missing one is exit 2 with no stdout."""
        empty = self.tmp / "empty"
        empty.mkdir()
        doc = json.loads(call(bench_report.main, ["--in", str(empty), "--json"])[1])
        want = json.loads((SCREENS / "bench-report.empty.json").read_text(encoding="utf-8"))
        self.assertEqual(doc, want)
        code, out, _ = call(bench_report.main, ["--in", str(self.tmp / "none"), "--json"])
        self.assertEqual((code, out), (2, ""))

    def test_rescore_progress(self):
        """Re-scoring reports read, then write."""
        code, _, err = call(bench_rescore.main, ["--in", str(self.run_dir), "--out", str(self.tmp / "again")])
        self.assertEqual(code, 0, err)
        self.assertEqual([r["step"] for r in steps(err)], ["read", "write"])

    def test_compare_progress_follows_the_executor(self):
        """Each executor log line carries the executor's own count; the line itself is still logged."""
        seen = []
        executor = types.SimpleNamespace(log=seen.append, done=3, total=80)
        bench_run.report_progress(executor)
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"SAROPA_PROGRESS": "json"}), redirect_stderr(err):
            executor.log("[bench] 3 of 80")
        self.assertEqual(seen, ["[bench] 3 of 80"])
        record = steps(err.getvalue())[0]
        self.assertEqual((record["step"], record["done"], record["total"]), ("compare", 3, 80))


if __name__ == "__main__":
    unittest.main()
