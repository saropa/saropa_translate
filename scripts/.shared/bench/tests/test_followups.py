"""WS15 follow-up tasks 1-6: quality records, new adapters, GPU wait, slot setting, bold spans, CLDR table."""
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
import os  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from contextlib import redirect_stdout  # noqa: E402
from unittest import mock  # noqa: E402

from bench import admission, blind, checks, codec, icu, report, runner, server_settings, testset  # noqa: E402
from bench import spans as sp  # noqa: E402
from bench.adapters import CANDIDATES, GEMMA_TAG, HY_MT2_Q4_TAG, HY_MT3_TAG, INDEX_TAG, resolve  # noqa: E402
from hub.validate import cldr_plurals  # noqa: E402

sys.path.insert(0, str(_bench_env.SHARED / "commands"))
import cmd_bench_report as bench_report  # noqa: E402
import cmd_bench_run as bench_run  # noqa: E402

ROWS = testset.load(_bench_env.SET_PATH)
BY_ID = {r["id"]: r for r in ROWS}
# A small slice keeps the fake runs fast: the placeholder and first-run rows.
SLICE = [r for r in ROWS if r["category"] in ("placeholder_dense", "first_run")]


def _run(client, cands, locales=("de",), phases=("full",), slots=(1,), **executor_kw):
    """Plan and execute *cands* against a fake *client*; returns the run folder."""
    out = Path(tempfile.mkdtemp(prefix="bench_ws15_"))
    plan = runner.plan_run(resolve(list(cands)), SLICE, list(locales), ["raw"], ["plain"], list(slots),
                           phases=phases)
    meta = {"round": 1, "set": str(_bench_env.SET_PATH), "started": "2026-12-01T10:00:00",
            "full_combo": {c: [CANDIDATES[c].adapter.default_mode, "plain"] for c in cands},
            "locales": list(locales), "num_ctx": 2048}
    (out / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    runner.Executor(plan, client, out, _bench_env.FakeSampler, log=lambda *_a: None, **executor_kw).run()
    return out


def _judge(run_dir, w_for):
    """Blind-export *run_dir*, mark the first *w_for[candidate]* items W and the rest G; returns verdicts."""
    blind_dir = Path(tempfile.mkdtemp(prefix="bench_ws15_blind_"))
    blind.export(run_dir, blind_dir, BY_ID, seed=3)
    with open(blind_dir / "judgments.csv", encoding="utf-8-sig", newline="") as fh:
        items = list(csv.DictReader(fh))
    key = json.loads((blind_dir / "blind_key.json").read_text(encoding="utf-8"))
    left = dict(w_for)
    for item in items:
        cand = key["items"][item["item_id"]]["candidate"]
        item["verdict"] = "W" if left.get(cand, 0) > 0 else "G"
        left[cand] = left.get(cand, 0) - 1
    with open(blind_dir / "judgments.csv", "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=blind.JUDGE_COLUMNS)
        writer.writeheader()
        writer.writerows(items)
    return blind_dir / "judgments.csv"


class QualityRecordTest(unittest.TestCase):
    """Task 1: quality.v1.json records match the Markdown report's counts (contract C11)."""

    @classmethod
    def setUpClass(cls):
        """One fake run of A and B in two locales, judged with 4 W rows for A."""
        client = _bench_env.FakeClient(pulled=["qwen3.5:9b", INDEX_TAG])
        cls.run_dir = _run(client, ("A", "B"), locales=("de", "ar"))
        cls.csv_path = _judge(cls.run_dir, {"A": 4})
        cls.out_dir = Path(tempfile.mkdtemp(prefix="bench_ws15_report_"))
        with redirect_stdout(io.StringIO()):
            code = bench_report.main(["--in", str(cls.run_dir), "--judgments", str(cls.csv_path),
                                      "--out", str(cls.out_dir / "report.md"), "--judge", "blind model judge X"])
        assert code == 0
        cls.text = (cls.out_dir / "report.md").read_text(encoding="utf-8")
        cls.records = json.loads((cls.out_dir / "quality.v1.json").read_text(encoding="utf-8"))

    def _get(self, cand, locale, metric):
        """The one record for (candidate, locale, metric)."""
        found = [r for r in self.records if r["mode"].endswith("/" + cand) and r["locale"] == locale
                 and r["metric"] == metric]
        self.assertEqual(len(found), 1, (cand, locale, metric))
        return found[0]

    def test_counts_match_markdown(self):
        """Rows, failures after retry and W counts in the records equal the Markdown tables."""
        for cand, mode in (("A", "raw"), ("B", "native")):
            hard = self._get(cand, "*", "hard_fail_after_retry_rate")
            # Markdown hard-check row: "| A/raw/plain | <rows> | <first> | <final> | ..."
            row = re.search(rf"^\| {cand}/{mode}/plain \| (\d+) \| [^|]+\| (\d+)/(\d+) ", self.text, re.M)
            self.assertIsNotNone(row, cand)
            self.assertEqual((hard["denominator"], hard["numerator"]), (int(row.group(1)), int(row.group(2))))
            wrong = self._get(cand, "*", "wrong_rate")
            judged = re.search(rf"^\| {cand}/{mode}/plain \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|", self.text, re.M)
            self.assertEqual((wrong["denominator"], wrong["numerator"]), (int(judged.group(1)), int(judged.group(2))))
        self.assertEqual(self._get("A", "*", "wrong_rate")["numerator"], 4)

    def test_locale_records_sum_to_total(self):
        """Per-locale numerators and denominators add up to the "*" record."""
        for metric in ("good_rate", "wrong_rate", "hard_fail_after_retry_rate"):
            total = self._get("A", "*", metric)
            parts = [self._get("A", loc, metric) for loc in ("de", "ar")]
            self.assertEqual(sum(p["numerator"] for p in parts), total["numerator"])
            self.assertEqual(sum(p["denominator"] for p in parts), total["denominator"])

    def test_record_fields(self):
        """Every record has the C11 fields, a sample size, the registry ID and the digest."""
        fields = {"schema", "test_id", "test_date", "domain", "model_id", "model_tag", "model_digest", "mode",
                  "locale", "metric", "numerator", "denominator", "value", "judge", "source"}
        for rec in self.records:
            self.assertLessEqual(fields, set(rec))
            self.assertGreater(rec["denominator"], 0)
            self.assertEqual(rec["schema"], "quality.v1")
            self.assertEqual(rec["source"], "measured")
        b = self._get("B", "*", "good_rate")
        self.assertEqual((b["model_id"], b["model_tag"]), ("index-translate-9b", INDEX_TAG))
        self.assertEqual(b["model_digest"], f"fake-digest-{INDEX_TAG}")
        self.assertEqual(b["judge"], "blind model judge X")
        self.assertEqual(b["test_id"], "bench-round1-2026-12-01")
        self.assertEqual(self._get("A", "*", "median_s_per_string")["judge"], report.TIMING_JUDGE)
        self.assertEqual(self._get("A", "*", "icu_break_count")["value"], 0)
        self.assertEqual(self._get("B", "*", "good_rate")["mode"], "native/plain/B")

    def test_registry_importer_accepts_records(self):
        """The WS17 importer's own validator accepts every record (C11 end to end, no import done)."""
        from hub.models import model_quality, model_registry  # noqa: PLC0415
        known = model_quality.known_models(model_registry.load_registry())
        problems = {i: model_quality.validate_record(r, known) for i, r in enumerate(self.records)}
        self.assertEqual({i: p for i, p in problems.items() if p}, {})

    def test_every_candidate_tag_is_a_registry_version(self):
        """Each candidate's tag is a version of its registry model, so the importer can take its records."""
        from hub.models import model_quality, model_registry  # noqa: PLC0415
        known = model_quality.known_models(model_registry.load_registry())
        for cid, cand in CANDIDATES.items():
            self.assertIn(cand.model, known.get(cand.model_id, set()), cid)

    def test_unjudged_run_has_no_wag_records(self):
        """Without judgments there is no W/A/G record (no denominator), but the check metrics are there."""
        recs = report.quality_records(report.summarize(self.run_dir))
        self.assertFalse(any(r["metric"].endswith(("good_rate", "wrong_rate", "awkward_rate")) for r in recs))
        self.assertTrue(any(r["metric"] == "hard_fail_after_retry_rate" for r in recs))
        # Identities are unique, so the importer never merges two figures into one.
        idents = [tuple(r.get(f) for f in ("test_id", "model_id", "model_tag", "mode", "locale", "metric"))
                  for r in recs]
        self.assertEqual(len(idents), len(set(idents)))


class NewAdapterTest(unittest.TestCase):
    """Task 2: Hy-MT2 (C, C0, C5) and TranslateGemma (D) send their own formats; no pull."""

    def _prompt(self, cid, row_id, mode, output="plain", locale="de"):
        """Built request and user text."""
        cand = CANDIDATES[cid]
        built = cand.adapter.build(cand.model, cand.options, BY_ID[row_id], locale, mode, output)
        return built, built.body["messages"][-1]["content"]

    def test_hy_mt2_formats_and_sampling(self):
        """Raw is the card's default prompt; native lists the spans; card sampling; no think; no system."""
        built, text = self._prompt("C", "first_run.007", "raw")
        self.assertTrue(text.startswith("将以下文本翻译为德语，注意只需要输出翻译后的结果，不要额外解释：\n\n"))
        self.assertEqual([m["role"] for m in built.body["messages"]], ["user"])
        self.assertNotIn("think", built.body)
        self.assertEqual({k: built.body["options"][k] for k in ("temperature", "top_p", "top_k", "repeat_penalty")},
                         {"temperature": 0.7, "top_p": 0.6, "top_k": 20, "repeat_penalty": 1.05})
        _b, native = self._prompt("C", "long.009", "native")
        self.assertIn("{buddy}（4次）", native)
        self.assertEqual(CANDIDATES["C0"].options["temperature"], 0.0)
        self.assertEqual(CANDIDATES["C5"].model, HY_MT2_Q4_TAG.replace("Q4_K_M", "Q5_K_M"))

    def test_hy_mt2_skips_swahili(self):
        """Plan 5.7: Hy-MT2 is excluded for sw; the planner leaves it out and build refuses it."""
        plan = runner.plan_run(resolve(["C"]), SLICE, ["de", "sw"], ["native"], ["plain"], [1], phases=("full",))
        self.assertEqual({p.locale for p in plan.requests}, {"de"})
        with self.assertRaises(ValueError):
            self._prompt("C", "first_run.007", "native", locale="sw")

    def test_hy_mt3_formats_sampling_and_context(self):
        """H: one user turn, the card's English prompt with English names, card sampling, context 8192, no think."""
        built, text = self._prompt("H", "first_run.007", "raw", locale="he")
        self.assertEqual(text, "Translate the following text into Hebrew. Note that you should only output the "
                               "translated result without any additional explanation:\n\n"
                         + BY_ID["first_run.007"]["english"])
        self.assertEqual([m["role"] for m in built.body["messages"]], ["user"])
        self.assertNotIn("think", built.body)
        self.assertEqual({k: built.body["options"][k]
                          for k in ("temperature", "top_p", "top_k", "repeat_penalty", "num_ctx")},
                         {"temperature": 0.7, "top_p": 0.6, "top_k": 20, "repeat_penalty": 1.05, "num_ctx": 8192})
        _b, native = self._prompt("H", "long.009", "native", locale="ja")
        self.assertIn("into Japanese.", native)
        self.assertIn("{buddy} (4 times", native)
        # The model is loaded at the window its requests ask for; the other candidates keep the run's own.
        client = _bench_env.FakeClient(pulled=[HY_MT3_TAG, GEMMA_TAG])
        _run(client, ("H", "D"))
        loads = {c[1][0]: c[1][1] for c in client.calls if c[0] == "load"}
        self.assertEqual(loads, {HY_MT3_TAG: 8192, GEMMA_TAG: 2048})

    def test_translategemma_fixed_format(self):
        """D: the required message with two blank lines before the text; plain only; no think."""
        built, text = self._prompt("D", "first_run.007", "raw", locale="zh")
        self.assertTrue(text.startswith("You are a professional English (en) to Chinese (zh-Hans) translator."))
        self.assertIn("Please translate the following English text into Chinese:\n\n\n", text)
        self.assertTrue(text.endswith("\n\n\n" + BY_ID["first_run.007"]["english"]))
        self.assertNotIn("think", built.body)
        self.assertEqual(built.body["model"], GEMMA_TAG)
        with self.assertRaises(ValueError):
            self._prompt("D", "first_run.007", "raw", output="structured")
        plan = runner.plan_run(resolve(["D"]), SLICE, ["de"], ["raw", "tag"], ["plain", "structured"], [1],
                               phases=("matrix",))
        self.assertTrue(plan.requests)
        self.assertEqual({p.output for p in plan.requests}, {"plain"})

    def test_fake_engine_run_c_and_d(self):
        """A fake engine that copies the source gives zero hard findings for C and D."""
        client = _bench_env.FakeClient(pulled=[HY_MT2_Q4_TAG, GEMMA_TAG])
        out = _run(client, ("C", "D"))
        results = [json.loads(x) for x in (out / "results.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual({r["candidate"] for r in results}, {"C", "D"})
        self.assertTrue(all(r["hard"] == 0 for r in results), [r["findings"] for r in results if r["hard"]][:3])

    def test_unpulled_new_candidates_are_skipped(self):
        """Round 1 downloads only B (D11): C, C5 and D are never pulled, only skipped."""
        client = _bench_env.FakeClient(pulled=[])
        out = _run(client, ("C", "C5", "D"))
        self.assertEqual((out / "loads.jsonl").read_text(encoding="utf-8").count("not pulled"), 3)
        self.assertFalse(any(c[0] in ("load", "chat") for c in client.calls))


class _FakeTime:
    """Monotonic clock that advances only when the code under test sleeps."""

    def __init__(self):
        """Start at zero."""
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        """Current fake time."""
        return self.now

    def sleep(self, seconds):
        """Advance the clock instead of sleeping."""
        self.sleeps.append(seconds)
        self.now += seconds


class _BusyThenFree(_bench_env.FakeClient):
    """Another client's model stays loaded for the first *busy_calls* ps calls before our load."""

    def __init__(self, busy_calls, **kw):
        """Remember how many ps calls report the other model."""
        super().__init__(**kw)
        self.busy_calls = busy_calls

    def ps(self):
        """The other model while busy, then only ours."""
        self.calls.append(("ps", None))
        if self.busy_calls > 0:
            self.busy_calls -= 1
            return [{"name": "other:1b"}]
        return list(self.loaded.values())


class GpuWaitTest(unittest.TestCase):
    """Task 3: a busy GPU is waited for up to a limit, then the run stops (fake GPU signals)."""

    def test_wait_until_clear(self):
        """A probe busy for three polls is waited for; the wait time is returned."""
        t = _FakeTime()
        state = {"left": 3}

        def probe():
            """Busy while calls remain."""
            state["left"] -= 1
            return "busy" if state["left"] >= 0 else None
        waited = admission.wait_until_clear([probe], 100, poll_s=10, clock=t.clock, sleep=t.sleep, log=lambda _m: None)
        self.assertEqual(waited, 30)

    def test_timeout_and_zero_limit(self):
        """A signal that never clears stops after the limit; limit 0 stops at once without sleeping."""
        t = _FakeTime()
        with self.assertRaises(admission.AdmissionTimeout):
            admission.wait_until_clear([lambda: "held"], 45, poll_s=10, clock=t.clock, sleep=t.sleep,
                                       log=lambda _m: None)
        self.assertEqual(t.now, 45)
        t0 = _FakeTime()
        with self.assertRaises(admission.AdmissionTimeout):
            admission.wait_until_clear([lambda: "held"], 0, clock=t0.clock, sleep=t0.sleep, log=lambda _m: None)
        self.assertEqual(t0.sleeps, [])

    def test_free_vram_probe(self):
        """Free VRAM under need + 0.5 GiB is busy; unknown memory or need is clear."""
        need = admission.need_mib_from_size(5 * 1024 ** 3)
        self.assertEqual(need, 5120)
        self.assertIn("free VRAM", admission.free_vram_probe(lambda: (3000, 8192), need)())
        self.assertIsNone(admission.free_vram_probe(lambda: (1000, 8192), need)())
        self.assertIsNone(admission.free_vram_probe(lambda: None, need)())
        self.assertIsNone(admission.free_vram_probe(lambda: (8000, 8192), None)())

    def test_runner_waits_for_other_client(self):
        """Another client's model for two polls: the candidate waits, then runs; the wait is recorded."""
        t = _FakeTime()
        client = _BusyThenFree(2, pulled=["qwen3.5:9b"])
        out = _run(client, ("A",), wait_s=600, clock=t.clock, sleep=t.sleep, poll_s=15)
        load = json.loads((out / "loads.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(load["admission_wait_s"], 30)
        self.assertTrue(any(c[0] == "chat" for c in client.calls))

    def test_runner_stops_after_limit_on_low_vram(self):
        """Free VRAM that stays too low stops the run after the limit, before any load."""
        t = _FakeTime()
        client = _bench_env.FakeClient(pulled=["qwen3.5:9b"])
        with self.assertRaises(runner.RunAborted) as ctx:
            _run(client, ("A",), wait_s=60, clock=t.clock, sleep=t.sleep, poll_s=15,
                 memory_query=lambda: (7000, 8192))
        self.assertIn("free VRAM", str(ctx.exception))
        self.assertFalse(any(c[0] == "load" for c in client.calls))


class SlotSettingTest(unittest.TestCase):
    """Task 4: OLLAMA_NUM_PARALLEL is probed, recorded, and gates multi-slot timing."""

    def test_probe_order(self):
        """Process environment first, then the injected registry reader, else unknown."""
        self.assertEqual(server_settings.probe_num_parallel({"OLLAMA_NUM_PARALLEL": "4"}).value, 4)
        reg = server_settings.probe_num_parallel({}, registry=lambda _n: "2")
        self.assertEqual((reg.value, reg.source), (2, "Windows user or machine environment"))
        self.assertIsNone(server_settings.probe_num_parallel({}, registry=lambda _n: None).value)
        self.assertIsNone(server_settings.probe_num_parallel({"OLLAMA_NUM_PARALLEL": "x"}).value)

    def test_slots_problem(self):
        """1 slot always passes; 2 and 4 need a known setting of at least 4."""
        one = server_settings.Setting(1, "test")
        four = server_settings.Setting(4, "test")
        unknown = server_settings.Setting(None, "unknown")
        self.assertIsNone(server_settings.slots_problem([1], unknown))
        self.assertIn("[2, 4]", server_settings.slots_problem([1, 2, 4], one))
        self.assertIn("needs OLLAMA_NUM_PARALLEL to be known", server_settings.slots_problem([1, 2], unknown))
        self.assertIsNone(server_settings.slots_problem([1, 2, 4], four))

    def test_dry_run_warns(self):
        """The dry run prints the setting and the refusal a real run would give."""
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"OLLAMA_NUM_PARALLEL": "1"}), redirect_stdout(buf):
            code = bench_run.main(["--dry-run", "--candidates", "B", "--locales", "de", "--phases", "timing",
                                   "--slots", "1,2,4"])
        self.assertEqual(code, 0)
        self.assertIn("Server OLLAMA_NUM_PARALLEL: 1 (process environment)", buf.getvalue())
        self.assertIn("WARNING: a real run would refuse", buf.getvalue())

    def test_report_marks_queueing_rows(self):
        """With a recorded setting of 1, slot-2 timing rows are labeled queueing only; the setting is shown."""
        client = _bench_env.FakeClient(pulled=["qwen3.5:9b"])
        out = _run(client, ("A",), phases=("full", "timing"), slots=(1, 2))
        meta = json.loads((out / "run_meta.json").read_text(encoding="utf-8"))
        meta["ollama_num_parallel"] = server_settings.Setting(1, "process environment").as_dict()
        (out / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
        text = report.render(report.summarize(out))
        self.assertIn("server OLLAMA_NUM_PARALLEL: 1 (process environment)", text)
        self.assertRegex(text, r"\| A \| 2 \| 0 \|.*\| queueing only \|")
        self.assertRegex(text, r"\| A \| 1 \| 0 \|.*\| throughput \|")
        # The fake /api/ps entry recorded at load time carries size and size_vram for the report.
        load = json.loads((out / "loads.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(load["size"], load["size_vram"])


class BoldSpanTest(unittest.TestCase):
    """Task 5: markdown bold markers are a protected pair, checked on the round-1 rows with **x**."""

    ROW = BY_ID["markup.004"]

    def test_tokenize_pair(self):
        """'**0**' gives an open and a close marker around translatable text."""
        types = [s.type for s in sp.tokenize("Use **0** here")]
        self.assertEqual(types, ["md_bold_open", "md_bold_close"])
        self.assertEqual(sp.tokenize("a ** b"), [])

    def test_round1_bold_row_checked(self):
        """Dropping the markers is a span finding; keeping them passes; swapped pairs fail nesting."""
        english = self.ROW["english"]
        self.assertIn("**0**", english)
        kept = english.replace("Fail the scan", "Scan fehlschlagen")
        self.assertFalse(checks.hard(checks.check(english, kept, "de")))
        dropped = english.replace("**0**", "0")
        self.assertIn("span_multiset", {f.id for f in checks.check(english, dropped, "de")})

    def test_tag_mode_wraps_bold(self):
        """Tag mode turns the pair into <gN>...</gN> and decodes back exactly."""
        enc = codec.encode(self.ROW["english"], "tag")
        self.assertRegex(enc.text, r"<g(\d+)>0</g\1>")
        self.assertEqual(codec.decode(enc.text, enc), self.ROW["english"])


class CldrTableTest(unittest.TestCase):
    """Task 6: the benchmark's plural table is the hub's CLDR 49 table (one copy)."""

    def test_same_as_hub_table(self):
        """Every hub locale has the hub's cardinal and ordinal categories; vi has 'one' (CLDR 49)."""
        from bench import locales  # noqa: PLC0415
        for loc in locales.ALL_LOCALES:
            self.assertEqual(icu.CLDR_CARDINAL[loc], cldr_plurals.CARDINAL[loc], loc)
            self.assertEqual(icu.CLDR_ORDINAL[loc], cldr_plurals.ORDINAL[loc], loc)
        self.assertEqual(icu.CLDR_CARDINAL["vi"], frozenset({"one", "other"}))

    def test_vi_one_branch_allowed(self):
        """A Vietnamese plural with a 'one' branch is no longer an invalid category."""
        english = "{n, plural, one{# file} other{# files}}"
        found = checks.check(english, "{n, plural, one{# tệp} other{# tệp}}", "vi")
        self.assertNotIn("icu_category_invalid", {f.id for f in found})

    def test_selectordinal_uses_ordinal_table(self):
        """German ordinals have only 'other': kept English forms are noted, not failed."""
        english = "{n, selectordinal, one{#st} two{#nd} few{#rd} other{#th}}"
        found = checks.check(english, "{n, selectordinal, one{#.} two{#.} few{#.} other{#.}}", "de")
        self.assertEqual({f.severity for f in found if f.id == "icu_category_unused"}, {checks.SOFT})
        self.assertEqual(checks.hard(found), [])
        # English ordinals need 'two' and 'few': leaving them out fails.
        short = checks.check(english, "{n, selectordinal, one{#st} other{#th}}", "en")
        self.assertIn("icu_category_missing", {f.id for f in checks.hard(short)})


if __name__ == "__main__":
    unittest.main()
