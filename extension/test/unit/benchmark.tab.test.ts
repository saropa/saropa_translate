/*
 * This PC > Models (tab id benchmark): the "bench" check kind and the tab controller. The point of most tests is the safety
 * rule: the request count is always shown before a comparison can be confirmed, and only the confirm
 * click hands on the run flag and the owner go-ahead.
 *
 * Isolation (repo rule 2): every file read and every run is a fake; nothing is started and no real
 * results folder is read. The one real file read is the Python contestant table, to keep the copy honest.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { BenchData, BenchFiles, CANDIDATE_IDS, DEFAULT_LANGUAGE, MODELS, benchKind, listedModel, modelName, parsePlan,
  parseTotal } from "../../src/checks/kinds/bench";
import { CheckContext, CheckResult, CliResult } from "../../src/checks/types";
import { RunOutcome } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { benchArgs, benchmarkController, blank, knownRequests, languageOf } from "../../src/screens/tabs/benchmark";
import { speedChanged, speedConfirm, speedHandle, speedSection } from "../../src/screens/tabs/benchmarkSpeed";
import { controller as enginesController } from "../../src/screens/tabs/engines";
import { REPO, t } from "./helpers";

/** The text a preview prints, in the shape of runner.print_dry_run. */
const PREVIEW = [
  "DRY RUN: nothing is contacted (no Ollama, no GPU, no network).",
  "Requests (first attempts; a retry after a hard finding is extra):",
  "   A: 40 requests",
  "   B: 40 requests",
  "   total: 80 requests",
  "",
  "== candidate A: qwen3.5:9b (qwen_chat) -- qwen3.5:9b, presence_penalty 1.5",
  "   full   de  row_one                      raw      plain      slots=1 rep=0 hash=abc",
  "== candidate B: hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M (index_translate) -- card settings",
  "   full   ar  row_one                      raw      plain      slots=1 rep=0 hash=abc",
  "Requests (first attempts; a retry after a hard finding is extra):",
  "   total: 80 requests",
].join("\n");

const REPORT = JSON.parse(fs.readFileSync(path.join(REPO, "extension", "test", "fixtures", "screens", "bench-report.ok.json"), "utf8"));

const ROOT = path.join(path.sep, "data", "benchmarks");
const RUN = path.join(ROOT, "20261129_140000");

/** Fake files: a map of file to text; folders are the parents of its keys. */
function fakeFiles(map: Record<string, string>): BenchFiles {
  const names = (dir: string, folders: boolean) => [...new Set(Object.keys(map)
    .filter((f) => f.startsWith(dir + path.sep))
    .map((f) => f.slice(dir.length + 1).split(path.sep))
    .filter((parts) => (folders ? parts.length > 1 : parts.length === 1))
    .map((parts) => parts[0]))];
  return {
    folders: (dir) => names(dir, true),
    files: (dir) => names(dir, false),
    read: (file) => map[file] ?? null,
    exists: (file) => file in map,
  };
}

const exit = (stdout: string, json: unknown = null, code = 0): CliResult => ({ code, stdout, stderr: "", json, reason: "exit" });

/** Check data with one finished results folder. */
function data(over: Partial<BenchData> = {}): BenchData {
  const plan = { counts: { A: 40, A0: 40, B: 40 }, tags: { A: "qwen3.5:9b", A0: "qwen3.5:9b", B: "index-translate:9b" }, languages: ["ar", "de"] };
  return {
    root: ROOT, plans: { small: plan, full: plan }, plansAt: 0, plansFor: "repo", sets: [path.join("repo", "bench", "sets", "round1.jsonl")],
    runs: [{ folder: RUN, name: "20261129_140000", started: "2026-11-29T14:00:00", size: "small", rescored: false, set: null,
      sheets: false, reportFile: null, report: REPORT, error: null }],
    ...over,
  };
}

const INDEX = "index-translate:9b";

/** Engine check data: which of the plan's two models are on this PC, and the one in use. */
function status(installed: string[] = ["qwen3.5:9b", INDEX], def = "qwen3.5:9b") {
  return { cli: { default: { tag: def }, models: [],
    catalog: ["qwen3.5:9b", INDEX].map((tag) => ({ tag, installed: installed.includes(tag),
      installed_size_bytes: installed.includes(tag) ? 6.6e9 : null, download_bytes: 5.8e9 })) } };
}

/** A controller context that records runs, questions and checks; `outcome` answers each run. */
function harness(options: { total?: number | null; translation?: boolean; dev?: boolean; data?: BenchData; files?: Record<string, string>;
  outcome?: Partial<RunOutcome>; engines?: unknown; project?: boolean } = {}) {
  const log = path.join(path.sep, "logs", "preview.log");
  const total = options.total === undefined ? 80 : options.total;
  const files = fakeFiles({ ...(total === null ? {} : { [log]: `--- output ---\n   total: ${total} requests\n` }), ...(options.files || {}) });
  const runs: { args: string[]; ownerGo?: boolean; label: string }[] = [];
  const asked: ConfirmRequest[] = [];
  const checks: string[] = [];
  let pending: unknown = null;
  const result: CheckResult = { kind: "bench", at: "2026-11-30T10:00:00Z", ok: true, data: options.data || data(), lastGood: null };
  const ctx: TabContext = {
    t, tab: "benchmark", project: options.project ? { name: "my_app", folder: path.join(path.sep, "src", "my_app") } : null, dev: !!options.dev, translation: options.translation !== false,
    option: () => false,
    // The engine check says which models are downloaded; `engines: null` is "not answered yet".
    check: <T>(kind: string) => (kind === "bench" ? (result as CheckResult<T>)
      // An open project is a registered one: its name makes "Texts of my_app" available (benchmarkTrial projectName).
      : kind === "project" && options.project
        ? ({ kind, at: result.at, ok: true, data: { project: { name: "my_app", folder: "x", kind: "flutter", registered: true }, languages: [] }, lastGood: null } as CheckResult<T>)
      : kind === "engines" && options.engines !== null
        ? ({ kind, at: result.at, ok: true, data: options.engines || status(), lastGood: null } as CheckResult<T>) : null),
    requestCheck: (kind) => { checks.push(kind); },
    run: (request) => {
      runs.push(request);
      return Promise.resolve({ ok: true, code: 0, reason: "exit", json: null, log, summary: "Finished.", ...options.outcome } as RunOutcome);
    },
    askConfirm: (request) => { asked.push(request); return "c1"; },
    confirmData: () => pending,
    clicked: false,
    ref: (file) => "ref:" + path.basename(file),
    refresh: () => undefined,
    memory: {},
  };
  const controller = benchmarkController(files, () => new Date(2026, 10, 30, 14, 5, 9));
  return {
    ctx, runs, asked, checks, controller,
    state: () => controller.state(ctx) as Record<string, any>, // eslint-disable-line @typescript-eslint/no-explicit-any
    op: (op: string, args: unknown = null) => controller.handle(op, args, ctx),
    /** The click on the newest question. */
    confirm: async () => { pending = asked[asked.length - 1].data; await controller.confirm!("c1", ctx); },
  };
}

describe("bench preview text", () => {
  it("reads the counts, tags, languages and total", () => {
    const plan = parsePlan(PREVIEW)!;
    assert.deepEqual(plan.counts, { A: 40, B: 40 });
    assert.equal(plan.tags.A, "qwen3.5:9b");
    assert.deepEqual(plan.languages, ["ar", "de"]);
    assert.equal(parseTotal(PREVIEW), 80);
    assert.equal(parseTotal("REFUSED"), null);
    assert.equal(parsePlan("REFUSED"), null);
  });

  it("names each model with its version", () => {
    assert.equal(modelName("qwen3.5:9b"), "Qwen 3.5, 9B");
    assert.equal(modelName("qwen3:8b"), "Qwen 3, 8B");
    assert.equal(modelName("hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M"), "Index-Translate, 9B");
    assert.equal(modelName("hf.co/unsloth/Hy-MT2-7B-GGUF:Q5_K_M"), "Hy-MT2, 7B");
    assert.equal(modelName("translategemma:4b"), "TranslateGemma, 4B");
    // A model the tool runs through its own llama.cpp server: its active size stays with the total.
    assert.equal(modelName("qwen4-35b-a3b@llama.cpp"), "Qwen 4, 35B-A3B");
  });

  it("lists the same contestants as the Python table", () => {
    const python = fs.readFileSync(path.join(REPO, "scripts", ".shared", "bench", "adapters", "__init__.py"), "utf8");
    const ids = [...python.matchAll(/^\s+"([A-Z][0-9]?)": Candidate\(/gm)].map((m) => m[1]);
    assert.deepEqual(ids, [...CANDIDATE_IDS]);
  });
});

describe("bench check", () => {
  const files = fakeFiles({
    [path.join(RUN, "run_meta.json")]: JSON.stringify({ started: "2026-11-29T14:00:00", size: "small" }),
    [path.join(RUN, "results.jsonl")]: "",
    // No stored answers: not a result.
    [path.join(ROOT, "empty", "run_meta.json")]: "{}",
    [path.join(`${RUN}_blind`, "judgments.csv")]: "item_id,verdict\n",
  });

  /** A check context that records every command. */
  function context(previous: CheckResult | null = null) {
    const calls: string[][] = [];
    const ctx = {
      repo: "repo", data: path.join(path.sep, "data"), previous, progress: () => undefined,
      cli: (args: string[]) => {
        calls.push(args);
        return Promise.resolve(args[0] === "bench_run" ? exit(PREVIEW) : exit("", REPORT));
      },
    } as unknown as CheckContext;
    return { ctx, calls };
  }

  it("previews and reads results, and never starts a comparison", async () => {
    const { ctx, calls } = context();
    const result = await benchKind(files, () => 1000).run(ctx);
    assert.equal(result.runs.length, 1);
    assert.equal(result.runs[0].sheets, true);
    assert.equal(result.runs[0].report?.schema, "bench-report.v1");
    assert.equal(result.plans.small?.counts.A, 40);
    for (const args of calls) {
      assert.ok(!args.includes("--i-said-run-it"));
      // Every bench_run call is a preview; the report call writes nothing.
      assert.ok(args[0] === "bench_run" ? args.includes("--dry-run") : args[0] === "bench_report" && !args.includes("--out"), args.join(" "));
    }
    assert.ok(calls.some((a) => a.includes("--judgments")));
  });

  it("reuses recent counts", async () => {
    const previous: CheckResult = { kind: "bench", at: "x", ok: true, data: data({ plansAt: 1000 }), lastGood: null };
    const { ctx, calls } = context(previous);
    await benchKind(files, () => 2000).run(ctx);
    assert.ok(!calls.some((a) => a[0] === "bench_run"));
  });

  it("fails plainly when the tool answers nothing", async () => {
    const ctx = { repo: "repo", data: "d", previous: null, progress: () => undefined,
      cli: () => Promise.resolve(exit("", null, 2)) } as unknown as CheckContext;
    await assert.rejects(benchKind(fakeFiles({}), () => 0).run(ctx), /could not be read/);
  });
});

describe("benchmark tab: the count comes before any confirm", () => {
  it("shows the count of the standard choices without any run", () => {
    const h = harness();
    assert.equal(h.state().requests, 80);
    assert.equal(h.runs.length, 0);
  });

  it("counts again at the click and asks with that number; nothing real runs yet", async () => {
    const h = harness({ total: 120 });
    await h.op("compare");
    assert.equal(h.runs.length, 1);
    assert.ok(h.runs[0].args.includes("--dry-run"));
    assert.ok(!h.runs[0].args.includes("--i-said-run-it"));
    assert.ok(!h.runs[0].ownerGo);
    assert.match(h.asked[0].text, /Send 120 requests/);
    assert.equal(h.asked[0].action, "Send 120 Requests");
  });

  it("never asks when the count cannot be read, or the preview did not finish", async () => {
    for (const options of [{ total: null }, { total: 0 }, { outcome: { ok: false, summary: "Another run is under way." } }]) {
      const h = harness(options);
      await h.op("compare");
      assert.equal(h.asked.length, 0, JSON.stringify(options));
      assert.equal(h.state().note.level, "problem");
    }
  });

  it("starts nothing with translation features off or no model ticked", async () => {
    const off = harness({ translation: false });
    await off.op("compare");
    assert.equal(off.runs.length + off.asked.length, 0);
    // Nothing on screen can turn translation features on, so the note is neutral info (style guide 7.11).
    assert.equal(off.state().note.level, "neutral");
    const none = harness();
    await none.op("model", { id: "A", on: false });
    await none.op("model", { id: "B", on: false });
    await none.op("compare");
    assert.equal(none.runs.length + none.asked.length, 0);
  });

  it("only the confirm click sends the run flag and the owner go-ahead, with the counted choices", async () => {
    const h = harness();
    await h.op("compare");
    await h.confirm();
    const real = h.runs[1];
    assert.equal(real.ownerGo, true);
    assert.deepEqual(real.args, ["bench_run", "--size", "small", "--candidates", "A,B",
      "--out", path.join(ROOT, "20261130_140509"), "--i-said-run-it"]);
    assert.ok(h.checks.includes("bench"));
  });

  it("refuses a confirm after the choices changed", async () => {
    const h = harness();
    await h.op("compare");
    await h.op("model", { id: "B", on: false });
    await h.confirm();
    assert.equal(h.runs.length, 1);
    assert.equal(h.state().note.key, "benchmark.note.changed");
  });

  it("Rate Models in Every Language counts and runs the full size, and the next comparison is small again", async () => {
    const h = harness();
    await h.op("rate");
    assert.deepEqual(h.runs[0].args, ["bench_run", "--size", "full", "--candidates", "A,B", "--dry-run"]);
    assert.ok(!h.runs[0].ownerGo);
    assert.equal(h.controller.anchor!("rate", null, h.ctx), "count");
    await h.confirm();
    assert.ok(h.runs[1].args.includes("--i-said-run-it") && h.runs[1].args.includes("full"));
    await h.op("compare");
    assert.ok(h.runs[2].args.join(" ").includes("--size small"));
  });

  it("refuses a rating whose choices changed, naming its own button", async () => {
    const h = harness();
    await h.op("rate");
    await h.op("model", { id: "B", on: false });
    await h.confirm();
    assert.equal(h.runs.length, 1);
    assert.deepEqual([h.state().note.key, h.state().note.card], ["benchmark.note.rate_changed", "count"]);
  });

  it("previews on its own button without asking anything", async () => {
    const h = harness();
    await h.op("preview", { size: "small" });
    assert.equal(h.asked.length, 0);
    assert.deepEqual(h.state().note, { level: "ok", key: "benchmark.note.previewed", params: { count: 80 }, card: "setup" });
    // The full-size test's button counts the full size, in its own card.
    await h.op("preview", { size: "full" });
    assert.ok(h.runs[1].args.join(" ").includes("--size full"));
    assert.equal(h.state().note.card, "count");
  });
});

describe("benchmark tab: the model list", () => {
  it("lists every contestant once, as a model or as one of its settings", () => {
    const listed = MODELS.flatMap((m) => [m.id, ...m.variants]);
    assert.deepEqual([...listed].sort(), [...CANDIDATE_IDS].sort());
    assert.equal(new Set(MODELS.map((m) => m.name)).size, MODELS.length);
    assert.equal(listedModel("A0")?.name, "Qwen 3.5");
  });

  it("shows each model once with its size and whether it is downloaded; the setting variant is under Advanced", () => {
    const v = harness({ engines: status(["qwen3.5:9b"]) }).state();
    assert.deepEqual(v.models.map((m: Record<string, unknown>) => [m.name, m.state, m.bytes, m.inUse, m.get]),
      [["Qwen 3.5", "downloaded", 6.6e9, true, null], ["Index-Translate", "not_downloaded", 5.8e9, false, "download"]]);
    assert.deepEqual(v.variants.map((m: { id: string; name: string }) => [m.id, m.name]), [["A0", "Qwen 3.5 without repeat penalty"]]);
  });

  it("ticks only downloaded models: one that is not downloaded is never ticked, even when asked", async () => {
    // Fix (owner: the screen was unusable): a model without a status row counted as runnable and stayed ticked.
    const h = harness({ engines: status(["qwen3.5:9b"]) });
    assert.deepEqual(h.state().models.map((m: { selected: boolean }) => m.selected), [true, false]);
    await h.op("model", { id: "B", on: true });
    await h.op("compare");
    assert.deepEqual(h.runs[0].args, ["bench_run", "--size", "small", "--candidates", "A", "--dry-run"]);
  });

  it("claims nothing before the engine check answered, and Check Again reads it", async () => {
    const h = harness({ engines: null });
    const v = h.state();
    assert.equal(v.engines.state, "checking");
    assert.equal(v.selected, 0);
    assert.equal(v.why, "unchecked");
    await h.op("checkAgain");
    assert.ok(h.checks.includes("engines"));
  });

  it("says why Compare is held", () => {
    assert.equal(harness({ engines: status([]) }).state().why, "none_downloaded");
    assert.equal(harness({ translation: false }).state().why, "off");
    assert.equal(harness().state().why, null);
  });

  it("a row's Download is a direct request in that row (the host redeems the click; no second card)", async () => {
    const h = harness({ engines: status(["qwen3.5:9b"]) });
    await h.op("download", { id: "B" });
    assert.equal(h.runs.length, 0);
    assert.equal(h.asked[0].anchor, "model-B");
    // Owner ruling: the first click is the go-ahead, so the request is marked direct and the host redeems it at once.
    assert.equal(h.asked[0].direct, true);
    assert.match(h.asked[0].text, /Download Index-Translate, 5.8 GB/);
    await h.confirm();
    assert.deepEqual(h.runs[0].args, ["engines", "pull", INDEX, "--format", "jsonl"]);
    assert.equal(h.runs[0].ownerGo, true);
    assert.ok(h.checks.includes("engines"));
    // A model that is already here offers no download.
    await h.op("download", { id: "A" });
    assert.equal(h.asked.length, 1);
  });

  it("a model too big for this PC's memory has no tick and carries the two numbers", () => {
    const q4 = "qwen4-35b-a3b@llama.cpp";
    const plan = { counts: { A: 40, Q4: 40 }, tags: { A: "qwen3.5:9b", Q4: q4 }, languages: ["de"] };
    const llamacpp = { model: q4, next: "ready", in_use: false, ram: { free_gb: 4.7 },
      quants: [{ chosen: true, download_gb: 32, downloaded: true, fits: false, fits_now: false, need_now_gb: 20.5 }] };
    const v = harness({ data: data({ plans: { small: plan, full: plan } }), engines: { ...status(), llamacpp } }).state();
    const model = v.models.find((m: { id: string }) => m.id === "Q4");
    assert.deepEqual([model.state, model.selected, model.blocked], ["downloaded", false, { why: "memory", needGb: 20.5, freeGb: 4.7 }]);
  });

  it("a llama.cpp model with no size on this PC is not downloaded, even with the program ready (it stood under Downloaded)", () => {
    const q4 = "qwen4-35b-a3b@llama.cpp";
    const plan = { counts: { A: 40, Q4: 40 }, tags: { A: "qwen3.5:9b", Q4: q4 }, languages: ["de"] };
    const llamacpp = { model: q4, next: "ready", in_use: false, ram: { free_gb: 20 }, disk: { enough: true },
      quants: [{ quant: "UD-IQ4_XS", chosen: true, download_gb: 32, downloaded: false, fits: true }] };
    const model = harness({ data: data({ plans: { small: plan, full: plan } }), engines: { ...status(), llamacpp } }).state()
      .models.find((m: { id: string }) => m.id === "Q4");
    assert.deepEqual([model.state, model.get, model.selected], ["not_downloaded", "download", false]);
  });

  it("Qwen 4 on disk is ticked and compared while other apps hold memory (owner: Compare Models refused it)", async () => {
    const q4 = "qwen4-35b-a3b@llama.cpp";
    const plan = { counts: { A: 40, Q4: 40 }, tags: { A: "qwen3.5:9b", Q4: q4 }, languages: ["de"] };
    // The owner's PC: 27 GB visible, 6 GB free; the size on disk fits the PC, not the free memory of the moment.
    const llamacpp = { model: q4, next: "ready", in_use: false, ram: { free_gb: 6 },
      quants: [{ chosen: true, download_gb: 32, downloaded: true, fits: true, fits_now: false, need_now_gb: 18.3 }] };
    const h = harness({ data: data({ plans: { small: plan, full: plan } }), engines: { ...status(["qwen3.5:9b"]), llamacpp } });
    const model = h.state().models.find((m: { id: string }) => m.id === "Q4");
    assert.deepEqual([model.state, model.selected, model.blocked], ["downloaded", true, null]);
    await h.op("compare");
    assert.match(h.runs[0].args.join(" "), /--candidates \S*Q4/);
  });

  describe("other builds of Qwen 4", () => {
    const q4 = "qwen4-35b-a3b@llama.cpp";
    const plan = { counts: { A: 40, Q4: 40 }, tags: { A: "qwen3.5:9b", Q4: q4 }, languages: ["de"] };
    // The owner's PC: the 32 GB build is on disk and chosen; four smaller ones are listed, one too big for this PC.
    const quant = (name: string, gb: number, extra: Record<string, unknown> = {}) =>
      ({ quant: name, download_gb: gb, downloaded: false, chosen: false, fits: true, ...extra });
    const llamacpp = { model: q4, next: "ready", in_use: false, ram: { free_gb: 20 }, disk: { enough: true }, quants: [
      quant("UD-IQ4_XS", 32.04, { downloaded: true, chosen: true }), quant("UD-Q3_K_XL", 30.88), quant("UD-Q2_K_XL", 27.68),
      quant("UD-IQ2_XXS", 23.39), quant("UD-IQ1_S", 21.27), quant("UD-Q8_0", 60, { fits: false })] };
    const make = () => harness({ data: data({ plans: { small: plan, full: plan } }), engines: { ...status(["qwen3.5:9b"]), llamacpp } });

    it("lists every size under its model, best first, with the too-big ones folded apart", () => {
      const model = make().state().models.find((m: { id: string }) => m.id === "Q4");
      assert.deepEqual(model.sizes.map((x: { quant: string }) => x.quant),
        ["UD-IQ4_XS", "UD-Q3_K_XL", "UD-Q2_K_XL", "UD-IQ2_XXS", "UD-IQ1_S"]);
      assert.deepEqual(model.tooBig.map((x: { quant: string }) => x.quant), ["UD-Q8_0"]);
      const [first, second] = model.sizes;
      // The plain name follows the model list's order; the chosen size is on this PC here.
      assert.deepEqual([first.quality, first.chosen, first.state, first.canTick], ["best", true, "downloaded", true]);
      assert.equal((second.downloadGb).toFixed(1), "30.9");
      assert.deepEqual([second.state, second.get, second.selected, second.canTick, second.canUse], ["not_downloaded", "download", false, false, false]);
      // Named by place in the whole list (six sizes here, the one too big included), as Setup > Engine names them.
      assert.equal(model.sizes[4].quality, "low");
      // The models list holds models only: no size is a row of its own any more.
      assert.equal(make().state().models.filter((m: { quant?: string }) => m.quant).length, 0);
    });

    it("one Download click asks directly for exactly that build, and the run downloads it", async () => {
      const h = make();
      await h.op("download", { id: "Q4@UD-Q2_K_XL" });
      assert.equal(h.asked[0].direct, true);
      assert.equal(h.asked[0].anchor, "model-Q4@UD-Q2_K_XL");
      assert.match(h.asked[0].text, /27\.7 GB/);
      assert.deepEqual(h.asked[0].data, { kind: "llamacpp", act: "download", quant: "UD-Q2_K_XL" });
      await h.confirm();
      assert.deepEqual(h.runs[0].args, ["llamacpp", "download", "--quant", "UD-Q2_K_XL", "--format", "jsonl"]);
      assert.equal(h.runs[0].ownerGo, true);
      assert.ok(h.checks.includes("engines"));
    });

    it("offers nothing for a build that is on disk, too big, or not listed", async () => {
      const h = make();
      await h.op("download", { id: "Q4@UD-IQ4_XS" });
      await h.op("download", { id: "Q4@UD-Q8_0" });
      await h.op("download", { id: "Q4@invented" });
      assert.equal(h.asked.length, 0);
      assert.equal(h.runs.length, 0);
    });

    it("lists no sizes while the program is too big for this PC or the model is not the status's", () => {
      const none = harness({ data: data({ plans: { small: plan, full: plan } }),
        engines: { ...status(["qwen3.5:9b"]), llamacpp: { ...llamacpp, next: "no_fit" } } });
      assert.equal(none.state().models.find((m: { id: string }) => m.id === "Q4").sizes, undefined);
      const other = harness({ data: data({ plans: { small: plan, full: plan } }),
        engines: { ...status(["qwen3.5:9b"]), llamacpp: { ...llamacpp, model: "other@llama.cpp" } } });
      assert.equal(other.state().models.find((m: { id: string }) => m.id === "Q4").sizes, undefined);
    });
  });
});

/*
 * Sizes as contestants (W3, W7): a size on this PC is ticked, runs through `bench_run --quant` for that run only, and
 * its result is one plain verdict. Nothing here starts a model: every run is the harness's fake.
 */
describe("sizes of Qwen 4 as contestants", () => {
  const q4 = "qwen4-35b-a3b@llama.cpp";
  const plan = { counts: { A: 40, Q4: 40 }, tags: { A: "qwen3.5:9b", Q4: q4 }, languages: ["de"] };
  const quant = (name: string, gb: number, extra: Record<string, unknown> = {}) =>
    ({ quant: name, download_gb: gb, downloaded: false, chosen: false, fits: true, ...extra });
  /** The chosen 32 GB size is NOT on this PC; two smaller ones are. */
  const quants = [quant("UD-IQ4_XS", 32.04, { chosen: true }), quant("UD-Q3_K_XL", 30.88), quant("UD-IQ2_XXS", 23.39, { downloaded: true }),
    quant("UD-IQ1_S", 21.27, { downloaded: true, fits_now: false, need_now_gb: 22.1 })];
  const make = (over: Record<string, unknown> = {}, extra: Record<string, unknown> = {}) => harness({
    // A project is open, so the project's texts can be picked (the only way to test that sizes are for the sample texts).
    project: true,
    data: data({ plans: { small: plan, full: plan }, ...extra }),
    engines: { cli: { ...status(["qwen3.5:9b"]).cli, default: { tag: "zzz" } },
      llamacpp: { model: q4, next: "ready", in_use: false, ram: { free_gb: 6 }, disk: { enough: true }, quants, ...over } } });
  const sizeOf = (h: ReturnType<typeof make>, id: string) =>
    h.state().models.find((m: { id: string }) => m.id === "Q4").sizes.find((x: { id: string }) => x.id === id);

  it("a chosen size that is not on this PC says so and offers the size that is", () => {
    const chosen = sizeOf(make(), "Q4@UD-IQ4_XS");
    assert.deepEqual([chosen.chosen, chosen.state, chosen.get], [true, "not_downloaded", "download"]);
    // The best size that is here and fits, with the number the button acts on.
    assert.deepEqual(chosen.usePc, { quant: "UD-IQ2_XXS", quality: "low", downloadGb: 23.39 });
    assert.equal(sizeOf(make(), "Q4@UD-IQ2_XXS").usePc, null);
    assert.equal(sizeOf(make(), "Q4@UD-IQ2_XXS").canUse, true);
  });

  it("a size short of free memory now runs slower; the Qwen 4 row stays usable", () => {
    const short = sizeOf(make(), "Q4@UD-IQ1_S");
    assert.deepEqual([short.slowNow, short.needGb, short.freeGb, short.canTick], [true, 22.1, 6, true]);
  });

  it("ticking a size makes it a contestant: --quant for that run, never saved", async () => {
    const h = make();
    await h.op("model", { id: "Q4", on: false });
    await h.op("size", { id: "Q4@UD-IQ2_XXS", on: true });
    assert.deepEqual(h.state().models.find((m: { id: string }) => m.id === "Q4").sizes.map((x: { selected: boolean }) => x.selected), [false, false, true, false]);
    await h.op("compare");
    assert.deepEqual(h.runs[0].args, ["bench_run", "--size", "small", "--candidates", "A,Q4", "--quant", "Q4=UD-IQ2_XXS", "--dry-run"]);
    // The question names the size that is sent, and its click is the go-ahead.
    assert.match(h.asked[0].text, /Qwen 4 UD-IQ2_XXS/);
    assert.equal(h.asked[0].direct, true);
    await h.confirm();
    const real = h.runs[h.runs.length - 1];
    assert.deepEqual(real.args.slice(0, 7), ["bench_run", "--size", "small", "--candidates", "A,Q4", "--quant", "Q4=UD-IQ2_XXS"]);
    assert.equal(real.ownerGo, true);
    // No run of this click wrote a size setting.
    assert.ok(!h.runs.some((r) => r.args[0] === "llamacpp"));
  });

  it("a size that is not on this PC, or only for the project's texts, cannot be ticked", async () => {
    const h = make();
    await h.op("model", { id: "Q4", on: false });
    await h.op("size", { id: "Q4@UD-Q3_K_XL", on: true });
    await h.op("size", { id: "Q4@invented", on: true });
    await h.op("compare");
    // Nothing ticked is a contestant but the one model: the usual command, no --quant.
    assert.ok(!h.runs[0].args.includes("--quant"));
    await h.op("size", { id: "Q4@UD-IQ2_XXS", on: true });
    await h.op("textsFrom", { value: "project" });
    assert.equal(sizeOf(h, "Q4@UD-IQ2_XXS").canTick, false);
  });

  it("two sizes of one model are two runs, the second in a folder of its own", async () => {
    const h = make();
    await h.op("size", { id: "Q4@UD-IQ2_XXS", on: true });
    await h.op("size", { id: "Q4@UD-IQ1_S", on: true });
    await h.op("compare");
    const dry = h.runs.filter((r) => r.args.includes("--dry-run")).map((r) => r.args.filter((a) => a.startsWith("Q4=") || a === "A,Q4" || a === "Q4"));
    // Usual size first (with the other models), then each fixed size alone.
    assert.deepEqual(dry, [["A,Q4"], ["Q4", "Q4=UD-IQ2_XXS"], ["Q4", "Q4=UD-IQ1_S"]]);
    await h.confirm();
    const real = h.runs.filter((r) => r.args.includes("--i-said-run-it"));
    assert.equal(real.length, 3);
    const out = real.map((r) => path.basename(r.args[r.args.indexOf("--out") + 1]));
    assert.equal(new Set(out).size, 3);
    assert.ok(out[1].endsWith("_2") && out[2].endsWith("_3"));
  });

  it("Use This Size stores only a size on this PC that is not chosen yet", async () => {
    const h = make();
    await h.op("useSize", { id: "Q4@UD-Q3_K_XL", at: "Q4@UD-IQ4_XS" });
    await h.op("useSize", { id: "Q4@UD-IQ4_XS", at: "Q4@UD-IQ4_XS" });
    assert.equal(h.runs.length, 0);
    await h.op("useSize", { id: "Q4@UD-IQ2_XXS", at: "Q4@UD-IQ4_XS" });
    assert.deepEqual(h.runs[0].args, ["llamacpp", "quant", "--set", "UD-IQ2_XXS", "--format", "json"]);
    assert.ok(h.checks.includes("engines"));
    // The run bar of the row the click was in carries its progress and any failure.
    assert.equal(h.controller.anchor!("useSize", { id: "Q4@UD-IQ2_XXS", at: "Q4@UD-IQ4_XS" }, h.ctx), "model-Q4@UD-IQ4_XS");
    assert.equal(h.controller.anchor!("download", { id: "Q4@UD-Q3_K_XL" }, h.ctx), "model-Q4@UD-Q3_K_XL");
  });

  describe("verdict", () => {
    /** A report model of one contestant; broken is the share of texts it broke. */
    const entry = (id: string, tag: string, broken: number | null, extra: Record<string, unknown> = {}) =>
      ({ id, model_id: id, tag, mode: "raw", broken_rate: broken, good_rate: null, wrong_rate: null, sample: 40, judged: 0, date: null,
        gate_pass: null, verdict: "incomplete", reasons: [], quant: null, ...extra });

    /** Runs the compare of the size UD-IQ2_XXS against Qwen 3.5, then adds the results folder it wrote. */
    async function ran(a: number | null, size: number | null, failed = false) {
      const extra: { runs: unknown[] } = { runs: [] };
      const h = make({}, extra);
      await h.op("model", { id: "Q4", on: false });
      await h.op("size", { id: "Q4@UD-IQ2_XXS", on: true });
      await h.op("compare");
      await h.confirm();
      const folder = h.runs[h.runs.length - 1].args[h.runs[h.runs.length - 1].args.indexOf("--out") + 1];
      if (!failed) {
        extra.runs.push({ folder, name: path.basename(folder), started: null, size: "small", rescored: false, set: null, sheets: false,
          reportFile: null, error: null, report: { ...REPORT, models: [entry("A", "qwen3.5:9b", a),
            entry("Q4", q4, size, { quant: { quant: "UD-IQ2_XXS", download_gb: 23.39, model: "Qwen 4" } })] } });
      }
      return h;
    }

    it("says the size is better, worse or about the same, on how many texts, with the scores", async () => {
      // Lower broken share wins; one point apart is "about the same".
      for (const [a, size, relation] of [[0.05, 0.02, "better"], [0.02, 0.05, "worse"], [0.02, 0.025, "same"]] as const) {
        const v = (await ran(a, size)).state().verdict;
        assert.equal(v.state, "ready");
        assert.deepEqual([v.comparisons[0].relation, v.texts], [relation, 40]);
        assert.deepEqual([v.subject.name, v.subject.quality, v.subject.quant], ["Qwen 4", "low", "UD-IQ2_XXS"]);
        assert.equal(v.scores.length, 2);
      }
    });

    it("offers Use This Model for the winner: the size when it won, the other model when it did not", async () => {
      const better = (await ran(0.05, 0.02)).state().verdict;
      assert.deepEqual([better.next, better.winner.use, better.winner.quant], ["use_size", q4, "UD-IQ2_XXS"]);
      const worse = (await ran(0.02, 0.05)).state().verdict;
      assert.deepEqual([worse.next, worse.winner.use, worse.winner.quant], ["keep_other", "qwen3.5:9b", null]);
    });

    it("Use This Model for a winning size chooses that size first, then the model", async () => {
      const h = await ran(0.05, 0.02);
      const before = h.runs.length;
      await h.op("useDefault", { tag: q4, at: "verdict", quant: "UD-IQ2_XXS" });
      assert.deepEqual(h.runs[before].args, ["llamacpp", "quant", "--set", "UD-IQ2_XXS", "--format", "json"]);
      assert.ok(h.runs.length > before + 1);
      assert.equal(h.controller.anchor!("useDefault", { tag: q4, at: "verdict" }, h.ctx), "verdict");
    });

    it("scores that cannot be read say there is no verdict, and results not read yet show nothing", async () => {
      assert.equal((await ran(0.02, 0.05, true)).state().verdict, null);
      assert.deepEqual((await ran(null, 0.05)).state().verdict, { state: "incomplete", reason: "unscored" });
      assert.equal(make().state().verdict, null);
    });
  });
});

describe("benchmark tab: choices", () => {
  it("has one language, German unless changed, and passes another one to the comparison", async () => {
    const h = harness();
    assert.equal(h.state().languages.chosen, DEFAULT_LANGUAGE);
    await h.op("language", { value: "ar" });
    await h.op("compare");
    assert.deepEqual(h.runs[0].args, ["bench_run", "--size", "small", "--candidates", "A,B", "--locales", "ar", "--dry-run"]);
    // The small comparison has as many texts in any language, so the count stays known.
    assert.equal(h.state().requests, 80);
  });

  it("falls back to a language the list offers", () => {
    assert.equal(languageOf("sw", ["ar", "de"]), "de");
    assert.equal(languageOf("sw", ["ar", "fr"]), "ar");
    assert.equal(languageOf("fr", ["ar", "fr"]), "fr");
  });

  it("ignores developer choices for ordinary users and unknown values", async () => {
    const h = harness();
    await h.op("devPick", { key: "port", value: "11435" });
    await h.op("model", { id: "ZZ", on: true });
    await h.op("language", { value: "zz" });
    await h.op("compare");
    assert.deepEqual(h.runs[0].args, ["bench_run", "--size", "small", "--candidates", "A,B", "--dry-run"]);
    assert.equal(h.state().dev, null);
  });

  it("passes every developer choice, and does not guess a count for them", async () => {
    const h = harness({ dev: true });
    await h.op("devList", { key: "modes", value: "tag", on: true });
    await h.op("devLanguage", { value: "de", on: true });
    await h.op("devPick", { key: "waitGpu", value: "0" });
    await h.op("devSet", { value: "round1.jsonl" });
    await h.op("devCombo", { id: "B", value: "native:plain" });
    assert.equal(h.state().requests, null);
    const selection = (h.ctx.memory as { selection: ReturnType<typeof blank> }).selection;
    const args = benchArgs(selection, true, ["A", "B"]);
    for (const flag of ["--modes", "--locales", "--wait-gpu-minutes", "--set", "--full-combo"]) {
      assert.ok(args.includes(flag), flag);
    }
    // After a preview of exactly these choices, their count is known.
    assert.equal(knownRequests(selection, true, data(), ["A", "B"], "de", { signature: JSON.stringify(args), total: 7 }), 7);
  });
});

describe("benchmark tab: result tools", () => {
  it("writes the report, scores again and adds results to Models with offline commands only", async () => {
    const h = harness();
    await h.op("report");
    await h.op("rescore");
    await h.op("ratings");
    assert.deepEqual(h.runs.map((r) => r.args.slice(0, 2).join(" ")),
      ["bench_report --in", "bench_rescore --in", "bench_report --in", "models quality-import"]);
    assert.ok(h.runs.every((r) => !r.ownerGo));
    // The comparison results are read again (the Models rows are read once the results are stored).
    assert.ok(h.checks.includes("bench"));
  });

  it("asks before replacing judging sheets", async () => {
    const run = { ...data().runs[0], sheets: true };
    const h = harness({ data: data({ runs: [run] }) });
    await h.op("sheets");
    assert.equal(h.runs.length, 0);
    assert.match(h.asked[0].text, /Answers already filled in are lost/);
    await h.confirm();
    assert.equal(h.runs[0].args[0], "bench_blind_export");
  });

  it("stops adding results when the report fails", async () => {
    const h = harness({ outcome: { ok: false, summary: "no" } });
    await h.op("ratings");
    assert.equal(h.runs.length, 1);
    assert.equal(h.state().note.level, "problem");
  });
});

describe("speed test (This PC > Models since W4)", () => {
  /** The shared harness's context with the speed test's own functions, as the Engine controller calls them. */
  function speed(options: Parameters<typeof harness>[0] = {}) {
    const h = harness(options);
    const log = path.join(path.sep, "logs", "preview.log");
    const total = options.total === undefined ? 80 : options.total;
    const files = fakeFiles({ ...(total === null ? {} : { [log]: `   total: ${total} requests\n` }), ...(options.files || {}) });
    return { ...h,
      op: (op: string, args: unknown = null) => speedHandle(op, args, h.ctx, data(), files),
      confirm: () => speedConfirm(h.asked[h.asked.length - 1].data as never, h.ctx, data(), files, () => new Date(2026, 10, 30, 14, 5, 9)),
      view: () => speedSection(h.ctx).view as Record<string, any> }; // eslint-disable-line @typescript-eslint/no-explicit-any
  }

  it("a confirm with nothing read yet says in the section that nothing ran, and reads it again", async () => {
    const h = harness();
    const ctx: TabContext = { ...h.ctx, check: () => null, confirmData: () => ({ kind: "speed" }) };
    await enginesController.confirm!("c1", ctx);
    assert.equal(h.runs.length, 0);
    assert.equal(speedSection(ctx).note?.key, "benchmark.speed.note.nothing_run");
    assert.ok(h.checks.includes("bench"));
  });

  it("lives on the Models tab: the tab hosts the Engine controller's speed ops under the engine: prefix (W4)", async () => {
    const h = harness();
    const models = benchmarkController(fakeFiles({}), () => new Date(2026, 10, 30, 14, 5, 9));
    // The card of the click, found by the Engine controller and named by the Models controller.
    assert.equal(models.anchor!("engine:speedRun", null, h.ctx), "speed");
    assert.equal(enginesController.anchor!("speedRun", null, h.ctx), "speed");
    assert.ok(models.controls.some((c) => c.fn === "bench_speed.real"));
    assert.ok(!enginesController.controls.some((c) => c.fn === "bench_speed.real"), "This PC > Engine no longer declares it");
    assert.ok(models.checks.includes("bench"));
  });

  it("starts with the comparison's language; only the confirm click starts the real run", async () => {
    const h = speed();
    await h.op("speedRun");
    assert.deepEqual(h.runs[0].args, ["bench_speed", "--slots", "1,2,4", "--batch-sizes", "1,4", "--locale", DEFAULT_LANGUAGE,
      "--size", "small", "--repeats", "1", "--dry-run"]);
    assert.equal(h.runs.length, 1);
    assert.equal(h.runs[0].ownerGo, undefined);
    assert.equal(h.asked.length, 1);
    await h.confirm();
    assert.equal(h.runs[1].ownerGo, true);
    assert.ok(h.runs[1].args.includes("--i-said-run-it"));
    assert.ok(h.runs[1].args.includes("--out"));
  });

  it("does not ask when the tool would refuse the slot counts, and offers the fix", async () => {
    const log = path.join(path.sep, "logs", "preview.log");
    const h = speed({ files: { [log]: "   total: 80 requests\nWARNING: a real run would refuse: too few slots\n" }, total: null });
    await h.op("speedRun");
    assert.equal(h.asked.length, 0);
    assert.equal(h.view().note.fix, "speedOne");
    await h.op("speedOne");
    assert.deepEqual(h.view().lists.slots.chosen, ["1"]);
    assert.equal(h.view().note, null);
  });

  it("refuses a confirm after the choices changed, and says so for Run Again", async () => {
    const h = speed();
    await h.op("speedRun");
    await h.op("speedList", { key: "batches", value: "4", on: false });
    await h.confirm();
    assert.equal(h.runs.length, 1);
    assert.equal(h.view().note.key, "benchmark.speed.note.changed");
    assert.equal(speedChanged(h.asked[0].data as { args: string[] }, h.ctx), true);
  });

  it("ignores values it does not offer and needs a tick in each row", async () => {
    const h = speed();
    await h.op("speedList", { key: "slots", value: "9", on: true });
    await h.op("speedList", { key: "batches", value: "1", on: false });
    await h.op("speedList", { key: "batches", value: "4", on: false });
    await h.op("speedPreview");
    assert.deepEqual(h.view().lists.slots.chosen, ["1", "2", "4"]);
    assert.equal(h.runs.length, 0);
    assert.equal(h.view().note.key, "benchmark.speed.note.pick");
  });
});

// Run Again of a comparison blocked by a stopped Ollama.
describe("benchmark: Run Again of a blocked model run", () => {
  const blocked = { ok: false, code: 3, summary: "Ollama is not running.", cause: { code: "ollama_not_running" } as RunOutcome["cause"] };

  it("a blocked comparison declares its confirmation, keeps no text of its own, and runs again only on the new click", async () => {
    const options: { outcome?: Partial<RunOutcome> } = {};
    const h = harness(options);
    await h.op("compare");
    const question = h.asked[0];
    options.outcome = blocked;
    await h.confirm();
    const first = h.runs[h.runs.length - 1] as { args: string[]; ownerGo?: boolean; repeat?: unknown };
    assert.equal(first.ownerGo, true);
    assert.equal(first.repeat, "confirm");
    assert.ok(!JSON.stringify(h.state()).includes("Ollama is not running"));
    const runs = h.runs.length;
    h.controller.repeat!(question, h.ctx, { failedAt: "2026-11-30T14:00:00.000Z" });
    assert.equal(h.runs.length, runs, "asking runs nothing");
    assert.deepEqual(h.asked[h.asked.length - 1], question);
    await h.confirm();
    // The results folder is named by the clock, which this harness holds still.
    assert.deepEqual(h.runs[h.runs.length - 1].args, first.args);
  });

  it("changed choices are said at once instead of asking a question the click would refuse", async () => {
    const h = harness();
    await h.op("compare");
    const question = h.asked[0];
    await h.op("model", { id: "B", on: false });
    h.controller.repeat!(question, h.ctx, { failedAt: "2026-11-30T14:00:00.000Z" });
    assert.equal(h.asked.length, 1);
    assert.equal(h.state().note.key, "benchmark.note.changed");
  });
});

describe("Compare Models: Use This Model", () => {
  it("sits on This PC (W11: models are the same for every project)", () => {
    assert.equal(harness().controller.section, "pc");
  });

  it("offers it on each downloaded model of the results that is not in use", () => {
    const rows = (engines: unknown) => harness({ engines }).state().result.models
      .map((m: { tag: string; use: string | null; inUse: boolean }) => [m.use, m.inUse]);
    const both = rows(status());
    assert.ok(both.some(([use]: [string | null]) => use === INDEX));
    assert.ok(both.some(([, inUse]: [unknown, boolean]) => inUse));
    // A model that is not downloaded is never offered.
    assert.ok(!rows(status(["qwen3.5:9b"])).some(([use]: [string | null]) => use === INDEX));
  });

  it("the click runs make-default for that model only, with no go-ahead, then rechecks the engine", async () => {
    const h = harness();
    await h.op("useDefault", { tag: INDEX, at: "results" });
    assert.deepEqual(h.runs.map((r) => r.args), [["engines", "make-default", INDEX, "--format", "json"]]);
    assert.ok(!h.runs[0].ownerGo);
    assert.ok(h.checks.includes("engines"));
    assert.equal(h.state().note.key, "benchmark.note.default");
    assert.equal(h.controller.anchor!("useDefault", { at: "results" }, h.ctx), "results");
  });

  it("the model in use, or one that is not on this PC, starts nothing and says so", async () => {
    const h = harness();
    await h.op("useDefault", { tag: "qwen3.5:9b" });
    assert.equal(h.state().note.key, "benchmark.note.already_used");
    for (const tag of ["gone:1b", 3]) {
      await h.op("useDefault", { tag });
      assert.deepEqual([h.state().note.key, h.state().note.fix], ["benchmark.note.cannot_use", "engines"]);
    }
    assert.equal(h.runs.length, 0);
  });

  it("is not offered for llama.cpp files whose program is missing or too old", async () => {
    const q4 = "qwen4-35b-a3b@llama.cpp";
    const report = { ...REPORT, models: REPORT.models.map((m: object, i: number) => (i ? m : { ...m, tag: q4 })) };
    const base = data();
    const runs = [{ ...base.runs[0], report }];
    for (const next of ["install", "upgrade"]) {
      const llamacpp = { model: q4, next, in_use: false, quants: [{ chosen: true, download_gb: 32, downloaded: true }] };
      const h = harness({ data: data({ runs }), engines: { ...status(), llamacpp } });
      const shown = h.state().result.models.find((m: { tag: string }) => m.tag === q4);
      assert.ok(shown, "the result is shown");
      assert.equal(shown.use, null, next);
      await h.op("useDefault", { tag: q4 });
      assert.equal(h.runs.length, 0, next);
    }
  });

  it("a downloaded model too big for the graphics card is not ticked and not offered, unless the settings allow it", () => {
    const engines = status();
    const cli = engines.cli as Record<string, unknown>;
    cli.card = { total_gb: 8 };
    cli.models = [{ tag: INDEX, installed: true, fits: false, vram_need_gb: 12 }];
    const h = harness({ engines });
    const model = () => h.state().models.find((m: { id: string }) => m.id === "B");
    assert.deepEqual([model().selected, model().blocked], [false, { why: "too_big", needGb: 12, cardGb: 8 }]);
    assert.ok(!h.state().result.models.some((m: { use: string | null }) => m.use === INDEX));
    // The settings let this one use normal memory too, so it loads.
    const check = h.ctx.check;
    const settings = { view: { catalog: { rows: [{ id: "B51", default: [] }] }, effective: { B51: { value: [INDEX] } } } };
    h.ctx.check = <T>(kind: Parameters<TabContext["check"]>[0]) => (kind === "settings"
      ? ({ kind, at: "x", ok: true, data: settings, lastGood: null } as unknown as CheckResult<T>) : check<T>(kind));
    assert.equal(model().blocked, null);
  });

  it("opening from Engine before the engine status arrived keeps every model ticked", () => {
    const options: { engines: unknown } = { engines: null };
    const h = harness(options);
    h.controller.focus!({ trial: INDEX }, h.ctx);
    options.engines = status();
    assert.deepEqual(h.state().models.filter((m: { selected: boolean }) => m.selected).map((m: { id: string }) => m.id), ["A", "B"]);
  });
});

describe("modelIdOf: the model id inside a row id", () => {
  it("cuts only a trailing size code at the LAST separator and keeps ids that hold '@' whole", async () => {
    const { modelIdOf } = await import("../../src/screens/tabs/benchmarkModels");
    assert.equal(modelIdOf("qwen3:8b"), "qwen3:8b");
    assert.equal(modelIdOf("qwen3:8b@Q4_K_M"), "qwen3:8b");
    // An id with its own "@" (a digest pin) is not cut at the first one.
    assert.equal(modelIdOf("name@sha256:abc"), "name@sha256:abc");
    assert.equal(modelIdOf("name@sha256:abc@Q4_K_M"), "name@sha256:abc");
    assert.equal(modelIdOf("@x"), "@x");
  });
});
