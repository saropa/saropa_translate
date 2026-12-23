/*
 * Setup > Models and Compare Models: the check rating n/10, the paired comparison with the default, the window each
 * candidate ran at, and the Add Results to Models button (preview, store, Undo).
 *
 * Isolation (repo rule 2): every file read and every run is a fake; the report is a fixture file, nothing is started,
 * and nothing is imported (no store is touched: the runs the tab asks for are recorded, never executed).
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { BenchData, BenchFiles } from "../../src/checks/kinds/bench";
import { CheckResult } from "../../src/checks/types";
import { RunOutcome } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { benchmarkController } from "../../src/screens/tabs/benchmark";
import { FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, EXTENSION, REPO, t } from "./helpers";

const FIXTURES = path.join(REPO, "extension", "test", "fixtures", "screens");
const RATED = JSON.parse(fs.readFileSync(path.join(FIXTURES, "bench-report.rated.json"), "utf8"));
const OLD = JSON.parse(fs.readFileSync(path.join(FIXTURES, "bench-report.ok.json"), "utf8"));
const ROOT = path.join(path.sep, "data", "benchmarks");
const RUN = path.join(ROOT, "20261220_140000");
const RATING_FILE = path.join(RUN, "rating.v1.json");
const SCORES_FILE = path.join(RUN, "quality.v1.json");
const ADDED = path.join(RUN, "added_to_models.v1.json");

/** Check data with one finished results folder holding `report`. */
function data(report: unknown): BenchData {
  const plan = { counts: { A: 40 }, tags: { A: "qwen3.5:9b" }, languages: ["de"] };
  return { root: ROOT, plans: { small: plan, full: plan }, plansAt: 0, plansFor: "repo", sets: [],
    runs: [{ folder: RUN, name: "20261220_140000", started: "2026-12-20T14:00:00", size: "full", rescored: false, set: null,
      sheets: false, reportFile: null, report: report as never, error: null }] };
}

const files: BenchFiles = { folders: () => [], files: () => [], read: () => null, exists: () => false };

/** A controller context that records the runs and questions; `answer` gives each run's outcome from its arguments. */
function harness(report: unknown, answer: (args: string[]) => Partial<RunOutcome> = () => ({}), enginesData?: unknown,
  disk: BenchFiles = files) {
  const runs: { args: string[]; label: string; ownerGo?: boolean }[] = [];
  const asked: ConfirmRequest[] = [];
  const checks: string[] = [];
  let pending: unknown = null;
  const result: CheckResult = { kind: "bench", at: "2026-12-20T15:00:00Z", ok: true, data: data(report), lastGood: null };
  const engines = { cli: { default: { tag: "qwen3.5:9b" }, models: [],
    catalog: ["qwen3.5:9b", "hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M"].map((tag) => ({ tag, installed: true, installed_size_bytes: 6.6e9, download_bytes: 5.8e9 })) } };
  const ctx = {
    t, tab: "benchmark", project: { name: "my_app", folder: path.join(path.sep, "src", "my_app") }, dev: false, translation: true,
    option: () => false,
    check: <T>(kind: string) => (kind === "bench" ? (result as CheckResult<T>)
      : kind === "engines" ? ({ kind, at: result.at, ok: true, data: enginesData || engines, lastGood: null } as CheckResult<T>) : null),
    requestCheck: (kind: string) => { checks.push(kind); },
    run: (request: { args: string[]; label: string; ownerGo?: boolean }) => {
      runs.push(request);
      return Promise.resolve({ ok: true, code: 0, reason: "exit", json: null, log: path.join(path.sep, "logs", "x.log"), summary: "Finished.", ...answer(request.args) } as RunOutcome);
    },
    askConfirm: (request: ConfirmRequest) => { asked.push(request); return "c1"; },
    confirmData: () => pending,
    // A real click on the Undo button: the host issues a token and marks the click.
    clicked: true, oneClick: () => "token",
    ref: (file: string) => "ref:" + path.basename(file),
    refresh: () => undefined, memory: {},
  } as unknown as TabContext;
  const controller = benchmarkController(disk, () => new Date(2026, 11, 20, 15, 0, 0));
  return { ctx, runs, asked, checks, controller,
    state: () => controller.state(ctx) as Record<string, any>, // eslint-disable-line @typescript-eslint/no-explicit-any
    op: (op: string, args: unknown = null) => controller.handle(op, args, ctx),
    confirm: async (data?: unknown) => { pending = data ?? asked[asked.length - 1].data; await controller.confirm!("c1", ctx); } };
}

describe("compare models: what the screen is given", () => {
  it("each candidate carries its rating, paired counts, verdict in words, next action, window and fixes", () => {
    const result = harness(RATED).state().result;
    const [a, b, h] = result.models;
    // Rating n/10 overall and per language, from the report's own cells; the fixed sentence travels with it.
    assert.equal(a.rating.value, 9.6);
    assert.deepEqual(a.rating.languages.map((l: { locale: string; value: number }) => [l.locale, l.value]), [["de", 9.8], ["he", 9.3]]);
    assert.match(a.rating.scope, /not how natural the wording is/);
    // The Hebrew plural form is a sentence of its own; the fixed sentence is not repeated among the notes.
    assert.ok(a.rating.languages[1].notes.some((n: string) => /"two" plural form/.test(n)));
    assert.ok(a.rating.languages.every((l: { notes: string[] }) => l.notes.every((n) => !/not how natural/.test(n))));
    // Under the minimum a language has no number: null, never 0.
    assert.equal(b.rating.languages[1].value, null);
    // Paired counts against the default, and the default has none.
    assert.equal(a.paired, null);
    assert.deepEqual([h.paired.wins, h.paired.losses, h.paired.ties], [6, 12, 316]);
    assert.equal(h.ratingVerdict, "fail");
    assert.match(h.verdictText, /worse than qwen3.5:9b/);
    assert.match(h.nextAction, /Keep qwen3.5:9b as the default/);
    assert.match(h.worseIn, /Hebrew/);
    // The window each ran at: Hy-MT3 at 8,192 while the run asked for 2,048.
    assert.deepEqual([a.numCtx, h.numCtx, result.runNumCtx], [2048, 8192, 2048]);
    assert.deepEqual([a.repaired, b.repaired, h.repaired], [2, 0, 5]);
    assert.equal(result.ratings.defaultName, "qwen3.5:9b");
    assert.equal(result.canAddResults, true);
    // Hebrew's plural rule is reported with the local CLDR check.
    assert.deepEqual(result.ratings.plural.find((p: { locale: string }) => p.locale === "he"), { locale: "he", forms: ["one", "two", "other"], checked: "47.0" });
  });

  it("an older report has no rating: the earlier table stands and the window is unknown, never invented", () => {
    const old = JSON.parse(JSON.stringify(OLD));
    old.models.forEach((m: Record<string, unknown>) => { delete m.num_ctx; delete m.context_length; delete m.repaired; });
    delete old.num_ctx;
    delete old.ratings;
    const result = harness(old).state().result;
    assert.equal(result.ratings, null);
    // The measured scores can still be added.
    assert.equal(result.canAddResults, true);
    assert.ok(result.models.every((m: Record<string, unknown>) => m.rating === null && m.numCtx === null && m.repaired === null));
  });
});

describe("compare models: Add Results to Models", () => {
  const preview = (added: number, unchanged = 1) => (args: string[]) => args.includes("--dry-run") ? { json: { ok: true, dry_run: true, added, unchanged, total: added + unchanged } } : {};

  it("writes the report, previews the import with nothing stored, and asks with the counts", async () => {
    const h = harness(RATED, preview(3));
    await h.op("ratings");
    assert.deepEqual(h.runs.map((r) => r.args.slice(0, 2).join(" ")), ["bench_report --in", "models quality-import"]);
    // Only the preview ran: it is a dry run of this run's own two result files, and no run starts a model.
    assert.deepEqual(h.runs[1].args, ["models", "quality-import", SCORES_FILE, RATING_FILE, "--dry-run", "--json"]);
    assert.ok(h.runs.every((r) => !r.ownerGo));
    assert.equal(h.asked.length, 1);
    assert.match(h.asked[0].text, /Add 3 results to the \[Models page\]\(tab:benchmark\)\? 1 are already there\. Undo takes them back\./);
    assert.equal(h.asked[0].action, "Add 3 Results");
    // The question opens in the card of the button (never at the top).
    assert.equal(h.asked[0].anchor, "ratings");
    assert.equal(h.controller.anchor!("ratings", null, h.ctx), "ratings");
  });

  it("the click on the question stores the ratings and offers Undo; Undo takes back what was added", async () => {
    const h = harness(RATED, (args) => args.includes("--dry-run") ? { json: { ok: true, added: 3, unchanged: 0 } } : args.includes("quality-import") ? { json: { ok: true, added: 3, unchanged: 0 } } : {});
    await h.op("ratings");
    await h.confirm();
    const store = h.runs[h.runs.length - 1];
    // Both files in one call, so the tool stores both or neither.
    assert.deepEqual(store.args, ["models", "quality-import", SCORES_FILE, RATING_FILE, "--added", ADDED, "--json"]);
    assert.ok(h.checks.includes("engines"), "the model rows read the store again");
    const undo = h.state().ratingsUndo;
    assert.match(undo.text, /3 results were added to the \[Models page\]\(tab:benchmark\)\. Undo takes them back\./);
    assert.equal(undo.token, "token");
    // Undo is the tool's own command for the added records: it removes only the records this import added.
    await h.confirm({ kind: "undo", card: "ratings", run: `ratings-20261220_140000` });
    assert.deepEqual(h.runs[h.runs.length - 1].args, ["models", "quality-undo", ADDED, "--json"]);
    assert.match(h.state().ratingsUndo.text, /Undone: these results are no longer on the \[Models page\]\(tab:benchmark\)\./);
  });

  it("nothing new is plain information in the card: no question, no warning", async () => {
    const h = harness(RATED, preview(0, 4));
    await h.op("ratings");
    assert.equal(h.asked.length, 0);
    assert.deepEqual([h.state().note.level, h.state().note.card, h.state().note.key], ["neutral", "ratings", "benchmark.note.ratings_present"]);
  });

  it("a refused file says why in the card, and stores nothing", async () => {
    const h = harness(RATED, (args) => args.includes("--dry-run")
      ? { ok: false, code: 1, summary: "Import refused, nothing stored (2 problem(s))", json: { ok: false, summary: "Import refused, nothing stored (2 problem(s))" } } : {});
    await h.op("ratings");
    assert.equal(h.asked.length, 0);
    const note = h.state().note;
    assert.deepEqual([note.level, note.card, note.key], ["problem", "ratings", "benchmark.note.tool_failed"]);
    assert.match(note.params.reason, /Import refused/);
    assert.ok(h.runs.every((r) => !(r.args.includes("quality-import") && !r.args.includes("--dry-run"))));
  });

  /**
   * A card holding the Undo of a first stored import; `next` then decides what the tool answers. The fake disk
   * remembers each file of added records an import wrote (the tool writes one only when it adds something).
   */
  async function imported() {
    const next = { preview: { json: { ok: true, added: 3, unchanged: 0 } } as Partial<RunOutcome>, added: 3 };
    const written = new Set<string>();
    const h = harness(RATED, (args) => {
      if (args.includes("--dry-run")) { return next.preview; }
      if (!args.includes("quality-import")) { return {}; }
      if (next.added > 0) { written.add(args[args.indexOf("--added") + 1]); }
      return { json: { ok: true, added: next.added, unchanged: 0 } };
    }, undefined, { ...files, exists: (file: string) => written.has(file) });
    await h.op("ratings");
    await h.confirm();
    const offered = h.state().ratingsUndo;
    assert.equal(offered.token, "token");
    return { h, next, offered };
  }

  /** Press the card's Undo and give back the arguments of the command it ran. */
  async function pressUndo(h: ReturnType<typeof harness>) {
    await h.confirm({ kind: "undo", card: "ratings", run: "ratings-20261220_140000" });
    return h.runs[h.runs.length - 1].args;
  }

  it("nothing new keeps the earlier Undo, and Undo takes back that import and drops the note", async () => {
    const { h, next, offered } = await imported();
    next.preview = { json: { ok: true, added: 0, unchanged: 3 } };
    await h.op("ratings");
    assert.equal(h.state().note.key, "benchmark.note.ratings_present");
    assert.deepEqual(h.state().ratingsUndo, offered);
    assert.deepEqual(await pressUndo(h), ["models", "quality-undo", ADDED, "--json"]);
    // "These results are already on the Models page" would be false beside "Undone".
    assert.equal(h.state().note, null);
    assert.match(h.state().ratingsUndo.text, /^Undone:/);
  });

  it("a failed preview keeps the earlier Undo", async () => {
    const { h, next, offered } = await imported();
    next.preview = { ok: false, code: 1, summary: "Import refused", json: { ok: false } };
    await h.op("ratings");
    assert.equal(h.state().note.key, "benchmark.note.tool_failed");
    assert.deepEqual(h.state().ratingsUndo, offered);
    assert.deepEqual(await pressUndo(h), ["models", "quality-undo", ADDED, "--json"]);
  });

  it("a declined question keeps the earlier Undo", async () => {
    const { h, next, offered } = await imported();
    next.preview = { json: { ok: true, added: 2, unchanged: 3 } };
    await h.op("ratings");
    // Cancel reaches no controller: the question is simply never answered.
    assert.equal(h.asked.length, 2);
    assert.deepEqual(h.state().ratingsUndo, offered);
    assert.deepEqual(await pressUndo(h), ["models", "quality-undo", ADDED, "--json"]);
  });

  it("a second import that stores nothing keeps the earlier Undo and its file", async () => {
    const { h, next, offered } = await imported();
    next.preview = { json: { ok: true, added: 2, unchanged: 3 } };
    next.added = 0;
    await h.op("ratings");
    await h.confirm();
    // The import had its own file, so the earlier Undo's records were not written over.
    const tried = h.runs.filter((r) => r.args.includes("--added")).pop()!.args;
    assert.equal(tried[tried.indexOf("--added") + 1], path.join(RUN, "added_to_models_2.v1.json"));
    assert.deepEqual(h.state().ratingsUndo, offered);
    assert.deepEqual(await pressUndo(h), ["models", "quality-undo", ADDED, "--json"]);
  });

  it("a new stored import replaces the earlier Undo with its own", async () => {
    const { h, next } = await imported();
    next.preview = { json: { ok: true, added: 2, unchanged: 3 } };
    next.added = 2;
    await h.op("ratings");
    await h.confirm();
    assert.match(h.state().ratingsUndo.text, /^2 results were added/);
    assert.deepEqual(await pressUndo(h), ["models", "quality-undo", path.join(RUN, "added_to_models_2.v1.json"), "--json"]);
  });

  it("a finished Undone line is cleared by the next press, so it never sits beside a new question", async () => {
    const { h } = await imported();
    await pressUndo(h);
    await h.op("ratings");
    assert.equal(h.state().ratingsUndo, null);
  });

  it("is one declared control, so the button has its function (R34)", () => {
    const controls = harness(RATED).controller.controls;
    assert.ok(controls.some((c) => c.fn === "models.quality_import" && c.label === "Add Results to Models"));
    assert.ok(controls.some((c) => c.fn === "models.quality_undo" && c.label === "Undo"));
  });
});

// ---------------------------------------------------------------- the screen

const STRINGS = Object.assign({}, ...["kit", "benchmark", "engines"].map((a) =>
  JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));

/** The Models screen booted and given one state. */
function show(state: Record<string, unknown>) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const screen = doc.createElement("div");
  screen.setAttribute("id", "screen");
  doc.body.appendChild(screen);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); }, getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const send = (msg: unknown) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "setup", tabs: [{ id: "benchmark", label: "Models", count: null }], active: "benchmark",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings: STRINGS });
  send({ type: "tab", tab: "benchmark", state, version: 1 });
  const all = (name: string) => screen.findAll((e) => e.classList.contains(name));
  return { win, screen, posted, all, buttons: (label: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === label) };
}

/** The Models state of the rated fixture, built by the real controller. */
const rated = (): Record<string, any> => ({ ...harness(RATED).state(), confirm: null }); // eslint-disable-line @typescript-eslint/no-explicit-any

describe("compare models screen: ratings", () => {
  it("shows each candidate's rating n/10 with the (i) sentence, and the details in a fold of the same card", () => {
    const s = show(rated());
    const results = s.screen;
    const candidates = results.findAll((e) => e.classList.contains("bench-cand"));
    assert.equal(candidates.length, 3);
    assert.match(candidates[0].textContent, /German9\.8\/10 \(164 of 167 texts\)/);
    // The (i) holds the one fixed sentence and opens nothing.
    const info = candidates[0].findAll((e) => e.classList.contains("bench-info"))[0];
    assert.match(String(info.getAttribute("title")), /^The score measures that placeholders, plural forms and structure survive, not how natural the wording is\.$/);
    assert.equal(info.getAttribute("aria-label"), info.getAttribute("title"));
    // Per-language ratings and the Hebrew plural-form line are in the fold, whose pill counts the languages.
    const fold = candidates[0].findAll((e) => e.classList.contains("kit-fold") && e.dataset.fold.startsWith("benchmark.rating:"))[0];
    // The pill is named by its unit; its number is the count of languages inside.
    const pill = fold.findAll((e) => e.classList.contains("kit-fold-count"))[0];
    assert.match(String(pill.getAttribute("title")), /details?$/);
    assert.match(fold.textContent, /Hebrew/);
    assert.match(fold.textContent, /the "two" plural form the language needs is missing in 4 of 167 strings/);
    // Index-Translate's Hebrew has too few strings: gray "not tested", never 0.
    const lang = candidates[1].findAll((e) => e.classList.contains("bench-rating-lang"))[1];
    assert.ok(lang.findAll((e) => e.classList.contains("is-untested") && e.textContent === "not tested").length === 1);
    assert.ok(!/0\/10/.test(results.textContent.replace(/10\/10/g, "")));
  });

  it("shows the paired table, the verdict in words, the next action, the window and the repaired counts", () => {
    const s = show(rated());
    const results = s.screen;
    const text = results.textContent;
    assert.match(text, /Compared with qwen3\.5:9b/);
    assert.match(text, /Passed where qwen3\.5:9b failed/);
    assert.match(text, /Hy-MT3-7B-GGUF:Q4_K_M is worse than qwen3\.5:9b/);
    assert.match(text, /Keep qwen3\.5:9b as the default\./);
    assert.match(text, /Memory window: 8,192 tokens, not the 2,048 the run asked for\./);
    assert.match(text, /spaces or line breaks fixed automatically before checking in 2 of 167 strings/);
    assert.match(text, /No answers needed spaces or line breaks fixed\./);
    // A worse verdict carries its next action in the same block; no warning without its fix.
    const worse = results.findAll((e) => e.classList.contains("bench-cand"))[2];
    assert.equal(worse.findAll((e) => e.classList.contains("level-attention")).length, 1);
    assert.match(worse.textContent, /Keep qwen3\.5:9b as the default/);
  });

  it("when the model in use failed the earlier limits too, no next action says to compare another model", () => {
    const s = show(rated());
    const text = s.all("bench-results")[0].textContent;
    assert.doesNotMatch(text, /Compare another model/);
    // The earlier limits are kept as a closed reference section with their table; nothing is removed.
    const ref = s.all("bench-results")[0].findAll((e) => e.classList.contains("kit-fold") && e.dataset.fold === "benchmark.reference")[0];
    assert.ok(ref, "the reference section exists");
    assert.equal(ref.hasAttribute("open"), false);
    assert.match(ref.textContent, /The model in use did not pass these limits either/);
    assert.match(ref.textContent, /This is the model in use\. Keep using it/);
  });

  it("Add Results to Models is one secondary button in the results card, and sends the ratings op", () => {
    const s = show(rated());
    const button = s.buttons("Add Results to Models");
    assert.equal(button.length, 1);
    button[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "ratings", args: null });
    assert.ok(s.all("bench-results")[0].findAll((e) => e.classList.contains("bench-ratings-add")).length === 1);
  });

  it("the Undo of the import shows under the button in the same card", () => {
    const state = { ...rated(), ratingsUndo: { text: "3 ratings were added to the Models page. Undo takes them back.", tone: "neutral", token: "tok" } };
    const s = show(state);
    const card = s.all("bench-ratings-add")[0];
    assert.match(card.textContent, /3 ratings were added to the Models page/);
    assert.equal(card.findAll((e) => e.tagName === "button" && e.textContent === "Undo").length, 1);
  });

  it("a run with no ratings keeps the earlier table and says where ratings come from, with no number invented", () => {
    const base = rated();
    const s = show({ ...base, result: { ...base.result, ratings: null, models: base.result.models.map((m: object) => ({ ...m, rating: null })) } });
    const text = s.all("bench-results")[0].textContent;
    assert.match(text, /This run has no ratings\. To get them, press Rate Models in Every Language under Advanced\./);
    // The measured scores are still there to add.
    assert.equal(s.buttons("Add Results to Models").length, 1);
    assert.doesNotMatch(text, /\/10/);
  });

  it("an unknown window is said, in gray, when the run did not record it", () => {
    const state = rated();
    state.result.models[0].numCtx = null;
    const s = show(state);
    assert.match(s.screen.textContent, /Memory window: unknown\. This run did not record it\./);
  });
});

describe("models page: a model row without a rating", () => {
  it("says what gets one right on the row (its own Compare tick) and draws no button that leaves the page", () => {
    // The Engine check's own fixture gives the page real model rows (none of them has a rating).
    const engines = JSON.parse(fs.readFileSync(path.join(FIXTURES, "engines", "current", "checks", "engines.json"), "utf8"));
    const state: Record<string, any> = { ...harness(RATED, () => ({}), engines).state(), confirm: null }; // eslint-disable-line @typescript-eslint/no-explicit-any
    assert.ok(state.engine.models.length > 0, "the Engine view has model rows");
    const s = show(state);
    const text = s.screen.textContent;
    // The rows with a result show its rating; the ones left are not downloaded, so they are told to download first.
    assert.doesNotMatch(text, /Tick Compare on this row/);
    assert.match(text, /Download this model first, then compare it\./);
    // Without results, a downloaded model that has a tick says to use it.
    assert.match(show({ ...state, result: null }).screen.textContent, /Tick Compare on this row, then press Compare Models\./);
    assert.equal(s.buttons("Open Models").length, 0);
    assert.doesNotMatch(text, /Run Compare Models to get a rating/);
  });

  it("its menu goes to the Compare button, so the row still has a click to it", () => {
    const engines = JSON.parse(fs.readFileSync(path.join(FIXTURES, "engines", "current", "checks", "engines.json"), "utf8"));
    const s = show({ ...harness(RATED, () => ({}), engines).state(), confirm: null });
    s.screen.findAll((e) => e.classList.contains("kit-menu-button"))[0].click();
    const go = s.win.document.body.findAll((e) => e.getAttribute("role") === "menuitem" && e.textContent === "Go to Compare Models");
    assert.equal(go.length, 1);
    const ops = () => s.posted.filter((m) => m.type === "op");
    const before = ops();
    go[0].click();
    // It moves the view only: no op is sent to the extension, so nothing can run.
    assert.deepEqual(ops(), before);
  });
});

describe("compare models screen: the keys the rating needs exist", () => {
  it("every benchmark and engines string the rating draws has an English entry", () => {
    for (const key of ["benchmark.rating.value", "benchmark.rating.details", "benchmark.rating.line", "benchmark.tie.line", "benchmark.action.ratings",
      "benchmark.cand.window_unknown", "benchmark.reference.title", "engines.rating.fix_open", "engines.rating.open", "engines.rating.fix_here"]) {
      assert.ok(typeof STRINGS[key] === "string" && STRINGS[key].length > 0, key);
    }
    assert.ok(EXTENSION.length > 0);
  });
});
