"""Adapters, planning, dry run, gates, output paths, and a fake-engine run with blind export and report."""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402

import csv  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from contextlib import redirect_stderr, redirect_stdout  # noqa: E402
from unittest import mock  # noqa: E402

from bench import blind, gates, paths, report, runner, testset  # noqa: E402
from bench.adapters import CANDIDATES, INDEX_TAG, resolve  # noqa: E402

# The bench_run command lives in scripts/.shared/commands as cmd_bench_run.py
# (behind the entry point scripts/translate.py). The cmd_ prefix
# keeps that folder's modules from shadowing any library module by name.
sys.path.insert(0, str(_bench_env.SHARED / "commands"))
import cmd_bench_run as bench_run  # noqa: E402

ROWS = testset.load(_bench_env.SET_PATH)
BY_ID = {r["id"]: r for r in ROWS}


def user_prompt(cand_id, row_id, mode, output="plain", locale="de"):
    """Built user-message text for one row."""
    cand = CANDIDATES[cand_id]
    built = cand.adapter.build(cand.model, cand.options, BY_ID[row_id], locale, mode, output)
    return built, built.body["messages"][-1]["content"]


class AdapterTest(unittest.TestCase):
    """Prompts follow plan 3.6 and the Index-Translate card."""

    def test_qwen_lists_elements_with_counts(self):
        """Each element is named in the form sent, with its count; no T2 wording."""
        _b, text = user_prompt("A", "long.009", "raw")
        self.assertIn("{buddy} (4 times, a placeholder)", text)
        self.assertNotIn("placeholder tokens", text)
        self.assertNotIn("add none", text.lower())

    def test_qwen_omits_block_without_elements(self):
        """Plan 3.6: no element block at all when the string has none."""
        _b, text = user_prompt("A", "short_label.001", "raw")
        self.assertNotIn("fixed elements", text)

    def test_every_request_sends_num_ctx_and_think_false(self):
        """Plan 5.6: num_ctx on every request; thinking off for both families."""
        for cid in ("A", "A0", "B", "R"):
            for mode in CANDIDATES[cid].adapter.modes:
                built, _t = user_prompt(cid, "first_run.007", mode, "structured")
                self.assertEqual(built.body["options"]["num_ctx"], 2048)
                self.assertIs(built.body["think"], False)
                self.assertIn("format", built.body)

    def test_index_formats(self):
        """Raw is the card's plain prompt; native is the constrained template; one user message."""
        built, text = user_prompt("B", "first_run.007", "raw")
        self.assertEqual(built.body["model"], INDEX_TAG)
        self.assertTrue(text.startswith("请将以下英语文本翻译为德语，直接输出翻译结果，不要进行任何解释。\n\n"))
        self.assertEqual([m["role"] for m in built.body["messages"]], ["user"])
        self.assertEqual(built.body["options"]["temperature"], 0.0)
        _b, native = user_prompt("B", "first_run.007", "native")
        for marker in ("【源文】", "【约束要求】", "【硬性要求】", "只输出译文"):
            self.assertIn(marker, native)

    def test_presence_penalty_differs_between_a_and_a0(self):
        """A and A0 differ only by presence_penalty, so their hashes differ."""
        a, _ = user_prompt("A", "first_run.001", "raw")
        a0, _ = user_prompt("A0", "first_run.001", "raw")
        self.assertEqual(a.body["options"]["presence_penalty"], 1.5)
        self.assertEqual(a0.body["options"]["presence_penalty"], 0.0)
        self.assertNotEqual(a.hash, a0.hash)

    def test_unknown_candidates_refused(self):
        """An ID outside the table never runs with a guessed format."""
        with self.assertRaises(ValueError):
            resolve(["A", "Z"])


class PlanAndDryRunTest(unittest.TestCase):
    """The plan covers the protocol; the dry run prints it and opens no socket."""

    def test_plan_sizes(self):
        """Full locales run 167 rows, subset locales 60; timing is 30 x (3 + 1 + 1)."""
        plan = runner.plan_run(resolve(["B"]), ROWS, ["de", "es"], ["native"], ["plain"], [1, 2, 4],
                               phases=("full", "timing"))
        full = [p for p in plan.requests if p.phase == "full"]
        self.assertEqual(sum(p.locale == "de" for p in full), len(ROWS))
        self.assertEqual(sum(p.locale == "es" for p in full), 60)
        self.assertEqual(sum(p.phase == "timing" for p in plan.requests), 30 * 5)

    def test_matrix_skips_unsupported_modes_and_full_dedupes(self):
        """Qwen has no 'native'; full-phase pairs already in the matrix are not repeated."""
        plan = runner.plan_run(resolve(["A"]), ROWS, ["de"], ["raw", "native"], ["plain"], [1],
                               phases=("matrix", "full"))
        self.assertFalse(any(p.mode == "native" for p in plan.requests))
        keys = [(p.locale, p.row["id"], p.mode, p.output) for p in plan.requests]
        self.assertEqual(len(keys), len(set(keys)))

    def test_dry_run_prints_and_contacts_nothing(self):
        """bench_run --dry-run: every request line with hash and options; sockets are blocked here."""
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = bench_run.main(["--dry-run", "--candidates", "A,B", "--locales", "de",
                                   "--size", "full", "--phases", "full", "--show-prompts", "1"])
        out = buf.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("DRY RUN: nothing is contacted", out)
        self.assertEqual(out.count(" hash="), 2 * len(ROWS))
        self.assertIn('"num_ctx": 2048', out)


class QuantOptionTest(unittest.TestCase):
    """``bench_run --quant ID=SIZE``: validation, run_meta, dry run and report naming (W1)."""

    def plan(self, *extra):
        """Plan and args for a Q4 + A dry run with *extra* flags."""
        args = bench_run.build_parser().parse_args(["--candidates", "A,Q4", "--dry-run", *extra])
        plan, _rows, locale_list = bench_run.make_plan(args)
        return args, plan, locale_list

    def test_quant_is_recorded_in_meta_and_report(self):
        """The size and its download figure reach run_meta.json and the Markdown report."""
        args, plan, loc = self.plan("--quant", "Q4=UD-IQ1_S")
        self.assertEqual(args.quant_map["Q4"]["quant"], "UD-IQ1_S")
        meta = bench_run.run_meta(args, plan, loc, bench_run.server_settings.probe_num_parallel())
        self.assertEqual(meta["quant"]["Q4"]["quant"], "UD-IQ1_S")
        text = report.render({"meta": meta, "systems": {}, "loads": {}, "timing": [], "errors": {}, "models": {}})
        self.assertIn("UD-IQ1_S", text)
        self.assertIn("GB download", text)

    def test_no_quant_leaves_meta_unchanged(self):
        """A run without the flag has no quant key, so older runs still resume."""
        args, plan, loc = self.plan()
        meta = bench_run.run_meta(args, plan, loc, bench_run.server_settings.probe_num_parallel())
        self.assertNotIn("quant", meta)

    def test_bad_quant_exits(self):
        """Bad syntax, an Ollama candidate and an unknown size stop before anything runs."""
        for bad in ("Q4", "A=UD-IQ1_S", "Q4=NOPE", "Z=UD-IQ1_S"):
            with self.subTest(bad), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.plan("--quant", bad)


class QuantSeveralSplitTest(unittest.TestCase):
    """One client-wide size override must never be reported for a candidate that did not use it."""

    def test_several_llamacpp_candidates_with_a_quant_are_refused(self):
        """Two split candidates plus --quant: a plain error before anything runs (no size reported unused)."""
        from types import SimpleNamespace
        q4 = CANDIDATES["Q4"]
        twins = [SimpleNamespace(id="Q4", split=True, model=q4.model), SimpleNamespace(id="Q4b", split=True, model=q4.model)]
        with self.assertRaises(ValueError) as caught:
            bench_run.parse_quants(["Q4=UD-IQ1_S"], twins)
        self.assertIn("one size would apply to all", str(caught.exception))
        # Without --quant the same pair is fine, and one split candidate with --quant still works.
        self.assertEqual(bench_run.parse_quants([], twins), {})
        self.assertIn("Q4", bench_run.parse_quants(["Q4=UD-IQ1_S"], twins[:1]))


class ReportPortableSyntaxTest(unittest.TestCase):
    """report.py must load on interpreters older than 3.12, which reject an f-string nested in an f-string."""

    def test_no_nested_fstring(self):
        """On 3.12+ the tokenizer exposes f-string starts; none may begin inside another's replacement field."""
        import tokenize
        start = getattr(tokenize, "FSTRING_START", None)
        if start is None:
            self.skipTest("this interpreter already rejects nested f-strings at import")
        depth, nested = 0, []
        with open(report.__file__, "rb") as handle:
            for tok in tokenize.tokenize(handle.readline):
                if tok.type == start:
                    depth += 1
                    if depth > 1:
                        nested.append(tok.start[0])
                elif tok.type == tokenize.FSTRING_END:
                    depth -= 1
        self.assertEqual(nested, [], f"nested f-string at line(s) {nested}")

    def test_quant_section_renders_the_size(self):
        """The rewritten quant lines still show model, size and download figure."""
        meta = {"quant": {"Q4": {"model": "m", "quant": "UD-IQ1_S", "download_gb": 7.04}}}
        text = report.render({"meta": meta, "systems": {}, "loads": {}, "timing": [], "errors": {}, "models": {}})
        self.assertIn("UD-IQ1_S", text)
        self.assertIn("7.0 GB", text)


class GateTest(unittest.TestCase):
    """A real run needs no agent variables, --i-said-run-it and the owner variable."""

    def test_agent_variables_block_first(self):
        """Even with both other gates set, an agent variable refuses the run."""
        env = {"CLAUDECODE": "1", "SAROPA_TRANSLATE_OWNER_GO": "run-it"}
        with self.assertRaises(SystemExit):
            gates.require_real_run(True, "test", env)

    def test_flag_and_owner_variable_both_required(self):
        """Missing flag or missing variable refuses; both present passes."""
        with self.assertRaises(SystemExit):
            gates.require_real_run(False, "test", {"SAROPA_TRANSLATE_OWNER_GO": "run-it"})
        with self.assertRaises(SystemExit):
            gates.require_real_run(True, "test", {})
        gates.require_real_run(True, "test", {"SAROPA_TRANSLATE_OWNER_GO": "run-it"})

    def test_real_run_refused_in_this_process(self):
        """Without --dry-run, bench_run exits before any socket (isolation removed the owner variable)."""
        with self.assertRaises(SystemExit):
            bench_run.main(["--candidates", "A", "--locales", "de", "--phases", "full", gates.RUN_IT_FLAG,
                            "--out", tempfile.gettempdir()])

    def test_real_run_refused_for_the_missing_go_ahead_alone(self):
        """``bench_run`` with --i-said-run-it: exit 2 naming the go-ahead, before any client or server exists."""
        err = io.StringIO()
        contacted = AssertionError("model client contacted")
        with _bench_env.only_go_ahead_missing(), redirect_stderr(err), redirect_stdout(io.StringIO()), \
                mock.patch("bench.ollama_client.OllamaClient", side_effect=contacted) as client, \
                mock.patch.object(bench_run, "llamacpp_client", side_effect=contacted) as llamacpp, \
                mock.patch.object(bench_run, "execute", side_effect=contacted) as execute, \
                self.assertRaises(SystemExit) as refused:
            bench_run.main(["--candidates", "A", "--locales", "de", "--phases", "full", gates.RUN_IT_FLAG,
                            "--out", tempfile.gettempdir()])
        for watched in (client, llamacpp, execute):
            watched.assert_not_called()
        self.assertEqual(refused.exception.code, 2)
        self.assertIn("SAROPA_TRANSLATE_OWNER_GO", err.getvalue())
        self.assertIn("bench_run", err.getvalue())

    def test_output_paths(self):
        """Temp and reports\\ allowed; repo source, saropa_lints and .cache refused."""
        self.assertIsNone(paths.out_dir_problem(Path(tempfile.gettempdir()) / "bench_x"))
        self.assertIsNone(paths.out_dir_problem(paths.REPORTS_DIR / "bench_x"))
        self.assertIsNotNone(paths.out_dir_problem(_bench_env.REPO / "scripts" / "x"))
        self.assertIsNotNone(paths.out_dir_problem(Path(r"D:\src\saropa_lints\extension\x")))
        self.assertIsNotNone(paths.out_dir_problem(Path(tempfile.gettempdir()) / ".cache" / "x"))


def _drop_first_brace(body):
    """Responder that drops every brace token on the first try and copies correctly on retry."""
    text = _bench_env.source_text(body)
    if body["options"]["temperature"] == 0.3:
        return text
    import re
    return re.sub(r"\{[A-Za-z0-9_]+\}", "", text)


class ExecutorTest(unittest.TestCase):
    """A fake-engine run exercises load, fit check, retry, unload, export and report."""

    def _run(self, client, cands=("A", "B"), phases=("full", "timing")):
        """Plan two locales' worth of rows and execute against *client*; returns the run folder."""
        out = Path(tempfile.mkdtemp(prefix="bench_test_run_"))
        rows = [r for r in ROWS if r["category"] in ("placeholder_dense", "first_run")]
        plan = runner.plan_run(resolve(list(cands)), rows, ["de"], ["raw"], ["plain"], [1, 2],
                               phases=phases)
        meta = {"round": 1, "full_combo": {c: list((CANDIDATES[c].adapter.default_mode, "plain")) for c in cands},
                "locales": ["de"], "num_ctx": 2048}
        (out / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
        runner.Executor(plan, client, out, _bench_env.FakeSampler, log=lambda *_a: None).run()
        return out

    def test_retry_unload_and_records(self):
        """Dropped tokens trigger exactly one retry; the model is unloaded; loads.jsonl records the fit."""
        client = _bench_env.FakeClient(_drop_first_brace, pulled=["qwen3.5:9b", INDEX_TAG])
        out = self._run(client)
        results = [json.loads(x) for x in (out / "results.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(r["attempt"] == 2 and r["hard"] == 0 for r in results))
        self.assertFalse(any(r["attempt"] > 2 for r in results))
        loads = [json.loads(x) for x in (out / "loads.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertTrue(all(l["fits_gpu"] and l["unloaded"] for l in loads))
        self.assertIn(("unload", INDEX_TAG), client.calls)
        timing = (out / "timing.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(timing), 2 * (3 + 1))

    def test_spill_skips_and_unloads(self):
        """size_vram != size: the candidate is skipped and still unloaded."""
        client = _bench_env.FakeClient(pulled=["qwen3.5:9b"], fits=False)
        out = self._run(client, cands=("A",))
        load = json.loads((out / "loads.jsonl").read_text(encoding="utf-8"))
        self.assertFalse(load["fits_gpu"])
        self.assertIn(("unload", "qwen3.5:9b"), client.calls)
        self.assertFalse(any(c[0] == "chat" for c in client.calls))

    def test_other_client_aborts_and_unpulled_skips(self):
        """A model loaded by someone else stops the run; an unpulled candidate is skipped, never pulled."""
        busy = _bench_env.FakeClient(pulled=["qwen3.5:9b"], ps_entries=[{"name": "other:1b"}])
        with self.assertRaises(runner.RunAborted):
            self._run(busy, cands=("A",))
        missing = _bench_env.FakeClient(pulled=[])
        out = self._run(missing, cands=("A",))
        self.assertIn("not pulled", (out / "loads.jsonl").read_text(encoding="utf-8"))
        self.assertFalse(any(c[0] in ("load", "chat") for c in missing.calls))

    def test_blind_export_and_report(self):
        """Export hides systems behind labels; filled verdicts flow into the report and the decision rule."""
        client = _bench_env.FakeClient(pulled=["qwen3.5:9b", INDEX_TAG])
        run_dir = self._run(client)
        blind_dir = Path(tempfile.mkdtemp(prefix="bench_test_blind_"))
        counts = blind.export(run_dir, blind_dir, BY_ID, seed=7)
        self.assertEqual(counts["systems"], 2)
        with open(blind_dir / "judgments.csv", encoding="utf-8-sig", newline="") as fh:
            items = list(csv.DictReader(fh))
        self.assertNotIn("candidate", items[0])
        key = json.loads((blind_dir / "blind_key.json").read_text(encoding="utf-8"))
        # Judge: A gets 10 W rows, B none, everything else G.
        w_left = 10
        for item in items:
            cand = key["items"][item["item_id"]]["candidate"]
            item["verdict"] = "W" if cand == "A" and w_left > 0 else "G"
            w_left -= cand == "A"
        with open(blind_dir / "judgments.csv", "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=blind.JUDGE_COLUMNS)
            writer.writeheader()
            writer.writerows(items)
        verdicts = report.load_judgments(blind_dir / "judgments.csv")
        text = report.render(report.summarize(run_dir, verdicts))
        self.assertIn("## Pass or fail", text)
        self.assertIn("**B**", text)
        self.assertIn("Result: B replaces A", text)


if __name__ == "__main__":
    unittest.main()
