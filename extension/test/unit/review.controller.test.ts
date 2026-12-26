/*
 * Run > Review, the extension side: the "review" check kind (checks/kinds/review.ts) and the tab
 * controller (screens/tabs/review.ts), against the contract fixtures.
 *
 * Isolation (repo rule 2): no process starts and no model runs. The CLI is a fake that answers from
 * the fixtures; the file picker, temp files and the export are replaced through reviewHooks. The owner
 * go-ahead is only ever a flag on a recorded request: a test checks it is set for the redo run after
 * a confirm click and for nothing else.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { afterEach, beforeEach, describe, it } from "node:test";

import { kind as reviewKind } from "../../src/checks/kinds/review";
import { CheckContext, CheckFailed, CheckKind, CheckResult, CliResult } from "../../src/checks/types";
import { ProgressEvent } from "../../src/progressLine";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { ReviewView, controller, reviewHooks } from "../../src/screens/tabs/review";
import { NO_FILTERS, filtersOf, knownChecks, setFilters } from "../../src/screens/tabs/reviewFilters";
import { inventoryEntry } from "../../src/inventory";
import * as m from "../../src/screens/tabs/reviewModel";
import { FIXTURES, t } from "./helpers";

const FOLDER = "D:\\src\\my_app";
const AT = "2026-11-30T14:05:00.000Z";
const fixture = (name: string): unknown => JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8"));

/** The check data of the fixtures. */
function reviewData(approved: boolean | null = true, attention = "redo-attention.ok.json"): m.ReviewCheck {
  return { attention: m.parseAttention(fixture(attention))!, levels: m.parseLevels(fixture("levels-list.ok.json")),
    approval: { approved, name: "my_app" }, exportFolder: FOLDER };
}

/** The same data for a project the tool says it never writes. */
function readOnlyData(approved: boolean): m.ReviewCheck {
  return { ...reviewData(approved), approval: { approved, name: "my_app", protected: true } };
}

const ok = <T>(kind: CheckKind, data: T): CheckResult<T> => ({ kind, at: AT, ok: true, data, lastGood: null });
const PREREQ = ok("prereq", { state: "ok" });
const ENGINES = ok("engines", { default: { tag: "qwen3.5:9b" }, models: [
  { tag: "qwen3.5:9b", installed: true, installed_size_bytes: 6.6e9 }, { tag: "qwen3:8b", installed: true, installed_size_bytes: 5.2e9 }] });
/** The project's step list with no step (work item 18b): read in this window, so a redo runs no step before it. */
const NO_STEPS = { list: { schema: "after-run-steps.v1", project: "my_app", error: null, approved: true, log_folder: "L", steps: [],
  applied: false, refused: [] }, presets: [] };

/**
 * The report `levels approve --json` prints: `written` texts changed, then the skipped and refused texts by code
 * (only the code matters to the screen; the identity fields are filled with one fixture text).
 */
function approveDoc(written: number, skipped: { code: string }[] = [], refused: { code: string }[] = [], problems: string[] = []) {
  const item = (s: { code: string }) => ({ project: "my_app", resource: "lib/l10n/app_es.arb", key: "labelOk", locale: "es",
    code: s.code, reason: "console sentence", checks: [] });
  return { ok: refused.length === 0, applied: true, action: "approve", action_id: "ab".repeat(16), written, levels: written, accepted: 0,
    skipped: skipped.map(item), refused: refused.map(item), problems };
}

/** A run the controller started, with the click flag the host would have filled in. */
type Started = Omit<RunRequest, "tab"> & { click: boolean };

/** A fake tab context: records runs, confirmations and check requests; answers runs from `answer`. */
function rig(opts: { checks?: Partial<Record<CheckKind, CheckResult>>; translation?: boolean; options?: Record<string, boolean>; dev?: boolean;
  answer?: (r: Started) => Partial<RunOutcome>; modelBusy?: boolean } = {}) {
  const runs: Started[] = [];
  const confirms: ConfirmRequest[] = [];
  const requested: CheckKind[] = [];
  const memory: Record<string, unknown> = {};
  // The summaries a stopped action put on its run bar (TabContext.stopNote, steps.ts).
  const notes: Array<[string, string]> = [];
  let refreshes = 0;
  // The tool is asked for the steps before every redo. Unless a test answers that run itself, it ran nothing (as
  // with no step on) and is kept apart, so `runs` holds the runs a test is about.
  const befores: Started[] = [];
  // The step list read in this window with no step on (a test that needs one sets its own after_run result).
  const checks: Partial<Record<CheckKind, CheckResult>> = { prereq: PREREQ, engines: ENGINES, review: ok("review", reviewData()),
    after_run: ok("after_run", NO_STEPS), ...(opts.checks || {}) };
  const make = (clicked: boolean, data: unknown): TabContext => ({
    t, tab: "review", project: { name: "my_app", folder: FOLDER }, dev: opts.dev ?? false, translation: opts.translation ?? true,
    option: (key) => !!opts.options?.[key],
    check: <T>(kind: CheckKind) => (checks[kind] as CheckResult<T> | undefined) || null,
    requestCheck: (kind) => { requested.push(kind); },
    run: async (request) => {
      const started = { ...request, click: clicked };
      const answer = opts.answer?.(started) || {};
      const done = { ok: true, code: 0, reason: "exit" as const, json: null, log: "D:\\logs\\run.log", summary: "Finished." };
      if (started.args[2] === "run-auto" && !Object.keys(answer).length) {
        befores.push(started);
        return { ...done, json: { schema: "after-run-result.v1", project: "my_app", runs: [], refused: [], skipped: [] } };
      }
      runs.push(started);
      return { ...done, ...answer };
    },
    askConfirm: (request) => { confirms.push(request); return `c${confirms.length}`; },
    confirmData: () => (clicked ? data : null),
    // One-click tokens: the newest data per key is kept, so clickOneClick can redeem it like the host.
    oneClick: (key, value) => { oneClicks[key] = value; return `tok:${key}`; },
    // Keys whose last click came with an outdated token, as the host's OneClickStore reports them.
    oneClickStatus: (key) => ({ busy: false, stale: staleKeys.has(key) }),
    clicked,
    ref: (file) => `ref:${file}`,
    refresh: () => { refreshes += 1; },
    stopNote: (id, note) => { notes.push([id, note]); },
    // W6: whether the host would refuse a model run now (another one goes).
    modelBusy: () => !!opts.modelBusy,
    memory,
  });
  const oneClicks: Record<string, unknown> = {};
  const staleKeys = new Set<string>();
  return {
    runs, befores, confirms, requested, checks, ctx: make(false, null), staleKeys, notes,
    refreshes: () => refreshes,
    view: () => controller.state(make(false, null)) as ReviewView,
    /** The click on the newest confirmation bar. */
    click: async () => controller.confirm!("c", make(true, confirms[confirms.length - 1].data)),
    /** The click on a one-click button: its token's data comes back as a clicked confirm. */
    clickOneClick: async (key: string) => controller.confirm!(`tok:${key}`, make(true, oneClicks[key])),
  };
}

/** Files the hooks wrote, read and removed, instead of the disk. */
const files = { temp: new Map<string, string>(), removed: [] as string[], texts: new Map<string, string>(),
  exports: [] as { folder: string; base: string; body: string }[], pick: null as string | null };
const saved = { ...reviewHooks };

beforeEach(() => {
  files.temp.clear();
  files.removed = [];
  files.texts.clear();
  files.exports = [];
  files.pick = null;
  reviewHooks.writeTemp = (name, body) => {
    const file = `T:\\tmp\\${files.temp.size}_${name}`;
    files.temp.set(file, body);
    return file;
  };
  reviewHooks.removeTemp = (file) => { files.removed.push(file); };
  reviewHooks.readText = (file) => {
    const text = files.texts.get(file);
    if (text === undefined) {
      throw new Error("no such file");
    }
    return text;
  };
  reviewHooks.pickFile = async () => files.pick;
  reviewHooks.writeExport = (folder, base, body) => {
    files.exports.push({ folder, base, body });
    return path.join(folder, "reports", `20261130_090500_${base}`);
  };
  reviewHooks.now = () => new Date(AT);
});

afterEach(() => {
  Object.assign(reviewHooks, saved);
});

/** The id of the row with this key and language. */
const idOf = (key: string, locale: string) => m.allRows(reviewData()).find((r) => r.key === key && r.locale === locale)!.id;

describe("review check kind", () => {
  /** A fake check context whose CLI answers per first two arguments. */
  function checkCtx(answers: Record<string, Partial<CliResult>>, repo: string | null = null): { ctx: CheckContext; calls: string[][] } {
    const calls: string[][] = [];
    const ctx: CheckContext = {
      project: { name: "my_app", folder: FOLDER }, repo, data: "D:\\data", python: ["py"], previous: null,
      exists: () => false, progress: () => undefined, exec: () => Promise.reject(new Error("unused")),
      cli: async (args) => {
        calls.push(args);
        const a = answers[`${args[0]} ${args[1]}`] || {};
        return { code: 0, stdout: "", stderr: "", json: null, reason: "exit", ...a };
      },
    };
    return { ctx, calls };
  }

  it("reads the three parts and works out the export folder", async () => {
    const { ctx, calls } = checkCtx({ "redo attention": { json: fixture("redo-attention.ok.json") },
      "levels list": { json: fixture("levels-list.ok.json") },
      "projects list": { json: { schema: "projects-list.v1", projects: [{ name: "my_app", path: FOLDER, migration_approved: false }] } } });
    const data = await reviewKind.run(ctx);
    assert.equal(data.attention.items.length, 5);
    assert.equal(data.levels!.strings.length, 6);
    assert.deepEqual(data.approval, { approved: false, name: "my_app", folders: { my_app: "D:\\src\\my_app" } });
    // No tool folder: the project cannot be shown to be safe to write, so exports go to the tool's data.
    assert.equal(data.exportFolder, "D:\\data");
    assert.deepEqual(calls.map((c) => c.slice(0, 2).join(" ")), ["redo attention", "levels list", "projects list", "levels preview", `restore ${FOLDER}`, "redo check"]);
    assert.equal(calls[0][2], FOLDER);
  });

  // Read-only is the tool's statement in the project list; where exports go says nothing about it.
  it("takes read-only from the project list, never from a failed protection check", async () => {
    const listed = (extra: Record<string, unknown>) => ({ "redo attention": { json: fixture("redo-attention.ok.json") },
      "projects list": { json: { schema: "projects-list.v1", projects: [{ name: "my_app", path: FOLDER, migration_approved: false, ...extra }] } } });
    // A tool folder is set and the Python named does not exist, so the protection rule cannot be asked for the export folder.
    const failed = checkCtx(listed({ protected: false }), "D:\\no_such_tool_folder");
    const data = await reviewKind.run({ ...failed.ctx, python: ["no-such-python-for-this-test"] });
    assert.equal(data.exportFolder, "D:\\data");
    assert.equal(data.approval.protected, undefined);
    assert.equal((await reviewKind.run(checkCtx(listed({ protected: true })).ctx)).approval.protected, true);
  });

  it("one failed part never hides another; the list itself failing fails the check", async () => {
    const partial = checkCtx({ "redo attention": { json: fixture("redo-attention.ok.json") }, "levels list": { code: 1 },
      "projects list": { code: 2 } });
    const data = await reviewKind.run(partial.ctx);
    assert.equal(data.levels, null);
    assert.deepEqual(data.approval, { approved: null, name: null });
    const broken = checkCtx({ "redo attention": { code: 1, stderr: "Traceback\nJournal damaged" } });
    // The line a screen draws is plain; the command's own words go to the failure log only.
    await assert.rejects(reviewKind.run(broken.ctx), (err: unknown) => err instanceof CheckFailed
      && err.message === "The Review list could not be read." && /Journal damaged/.test(err.output));
  });

  it("starts every command at once and merges their language counts into one line", async () => {
    // Each command answers only when the test says so, so the test can see all six started before any ended.
    const release: (() => void)[] = [];
    const sinks: ((e: ProgressEvent) => void)[] = [];
    const events: ProgressEvent[] = [];
    const ctx: CheckContext = {
      project: { name: "my_app", folder: FOLDER }, repo: null, data: "D:\\data", python: ["py"], previous: null,
      exists: () => false, progress: (e) => events.push(e), exec: () => Promise.reject(new Error("unused")),
      cli: (args, onProgress) => new Promise((resolve) => {
        sinks.push(onProgress!);
        const json = args[1] === "attention" ? fixture("redo-attention.ok.json") : null;
        release.push(() => resolve({ code: 0, stdout: "", stderr: "", json, reason: "exit" }));
      }),
    };
    const done = reviewKind.run(ctx);
    // A tick for the launches: none has been answered yet.
    await Promise.resolve();
    assert.equal(release.length, 6);
    // Two reads count their languages; a label-only line of a third adds nothing.
    sinks[0]({ step: "read_language", label: "Reading the stored de texts", done: 3, total: 10 });
    sinks[1]({ step: "read_language", label: "Reading the stored fr texts", done: 1, total: 10 });
    sinks[3]({ step: "x", label: "no count" });
    sinks[0]({ step: "read_language", label: "Reading the stored ja texts", done: 4, total: 10 });
    sinks[1]({ step: "read_language", label: "Reading the stored ko texts", done: 6, total: 10 });
    // The total stays the number of languages (never 20 for two reads of 10); the words are those of the slowest
    // read; the count never goes back when the second, slower read first reports.
    assert.deepEqual(events.map((e) => [e.label, e.done, e.total]), [["Reading the Review list", undefined, undefined],
      ["Reading the stored de texts", 3, 10], ["Reading the stored fr texts", 3, 10], ["Reading the stored fr texts", 3, 10],
      ["Reading the stored ja texts", 4, 10]]);
    // The slow read ends: it no longer holds the line back.
    release[1]();
    await new Promise((resolve) => setImmediate(resolve));
    sinks[0]({ step: "read_language", label: "Reading the stored zh texts", done: 9, total: 10 });
    assert.deepEqual([events.at(-1)!.label, events.at(-1)!.done], ["Reading the stored zh texts", 9]);
    release.forEach((r) => r());
    const data = await done;
    assert.equal(data.attention.items.length, 5);
  });

  it("runs after every project check, reads the project, and never runs by a button", () => {
    assert.deepEqual(reviewKind.triggers.after, ["project"]);
    assert.equal(reviewKind.needsFolder, true);
  });
});

describe("review tab: view model", () => {
  it("not checked yet, not available, and ready with chips and counts", () => {
    assert.equal(rig({ checks: { review: undefined } }).view().status, "not_checked");
    assert.equal(rig({ checks: { prereq: ok("prereq", { state: "no_python" }) } }).view().status, "unavailable");
    const v = rig().view();
    assert.equal(v.status, "ready");
    assert.equal(v.total, 4);
    assert.equal(v.defaultChip, "old_engine");
    assert.deepEqual(v.chips.map((c) => [c.id, c.count]), [["held_back", 1], ["english_changed", 1], ["old_engine", 2], ["redone", 1],
      ["stricter", 0], ["approved", 2], ["locked", 1]]);
    assert.equal(v.models.defaultTag, "qwen3.5:9b");
    assert.equal(v.models.choices[0].isDefault, true);
    assert.equal(v.rows.find((r) => r.key === "buttonSave")!.madeBy.kind, "qwen_unknown");
    assert.equal(v.rows.find((r) => r.key === "labelHome")!.redone, true);
  });

  it("a failed recheck keeps the last good list below its failure line", () => {
    const failed: CheckResult = { kind: "review", at: AT, ok: false, data: null, lastGood: { at: "2026-11-30T12:00:00Z", data: reviewData() },
      error: { line: "The list could not be read.", log: "D:\\src\\my_app\\reports\\x.log" } };
    const v = rig({ checks: { review: failed } }).view();
    assert.equal(v.status, "ready");
    assert.equal(v.lastGood, true);
    assert.deepEqual(v.failure, { line: "The list could not be read.", log: "D:\\src\\my_app\\reports\\x.log",
      logRef: "ref:D:\\src\\my_app\\reports\\x.log" });
    assert.equal(v.rows.length > 0, true);
    const none = rig({ checks: { review: { ...failed, lastGood: null } } }).view();
    assert.equal(none.status, "failed");
  });

  // Owner ruling: review is optional, so the tab asks for no attention.
  it("the tab has no count and no status, whatever Review lists", () => {
    const r = rig();
    assert.equal(controller.count!(r.ctx), null);
    assert.equal(controller.level!(r.ctx), null);
  });

  it("declares its checks, with engines for the model picker, and inventory controls", () => {
    assert.deepEqual(controller.checks, ["prereq", "review", "engines"]);
    assert.ok(controller.controls.some((c) => c.fn === "redo.run" && c.gate === "model"));
  });
});

describe("review tab: redo", () => {
  /** The facts line the preview's log ends with. */
  const facts = (o: Record<string, unknown> = {}) => "page-facts: " + JSON.stringify({ project: "my_app", count: 3, models: ["qwen3:8b"],
    approved: true, at_risk: 0, ...o });

  it("previews without the go-ahead, asks, and only the confirm click hands it to the redo run", async () => {
    const r = rig();
    files.texts.set("D:\\logs\\run.log", "Redo preview\n" + facts());
    await controller.handle("redo", { chip: "old_engine", ids: [], model: "qwen3:8b" }, r.ctx);
    assert.equal(r.runs.length, 1);
    const preview = r.runs[0];
    assert.equal(preview.args[1], "preview");
    assert.ok(!preview.ownerGo);
    // The redo uses the one model setting (UI plan 4.8): a model sent by the screen is not passed on.
    assert.ok(!preview.args.includes("--model"));
    // The selection file names the two old-engine texts and is removed after the preview.
    const selection = JSON.parse([...files.temp.values()][0]);
    assert.equal(selection.length, 2);
    assert.equal(files.removed.length, 1);
    assert.equal(r.confirms.length, 1);
    assert.match(r.confirms[0].text, /Redo 3 texts in .* with Qwen 3 8B\?/);
    assert.equal(r.confirms[0].action, "Redo 3 Texts");
    await r.click();
    const run = r.runs[1];
    // Fix: the list shows no step before a run, and the tool is still asked before the redo.
    assert.deepEqual(r.befores.map((x) => x.args), [["after_run", FOLDER, "run-auto", "--when", "before", "--json"]]);
    assert.equal(run.args[1], "run");
    assert.equal(run.ownerGo, true);
    assert.equal(run.click, true);
    assert.equal(run.writesProject, true);
    assert.ok(!run.args.includes("--model"));
    assert.ok(r.requested.includes("review"));
    // W5: the selection file goes to the run service (kept for a Resume), and the start time rides along so a
    // Resume of the same args skips the texts already redone. A run that ended for good leaves no file behind.
    const select = run.args[run.args.indexOf("--select") + 1];
    assert.deepEqual(run.files, [select]);
    assert.ok(run.args.some((a) => /^--started-at=\d{4}-\d\d-\d\dT/.test(a)));
    assert.ok(files.removed.includes(select));
  });

  it("a paused redo keeps its selection file for Resume and marks no row with an error", async () => {
    const r = rig({ answer: (req) => (req.args[1] === "run" ? { ok: false, code: 1, reason: "paused", summary: "Paused." } : {}) });
    files.texts.set("D:\\logs\\run.log", "Redo preview\n" + facts());
    await controller.handle("redo", { chip: "old_engine", ids: [], model: "qwen3:8b" }, r.ctx);
    await r.click();
    const run = r.runs[1];
    const select = run.args[run.args.indexOf("--select") + 1];
    assert.ok(!files.removed.includes(select), "Resume runs the same args, so the file must still be there");
    assert.deepEqual(r.view().errors, {}, "a pause is no failure");
  });

  it("a step set to run before a translation run goes first; when it fails, nothing is redone and the line says why", async () => {
    const before = { name: "Fetch", command: "python fetch.py", irreversible: false, note: null, exit_codes: {}, enabled: true,
      changed: false, auto: true, last: null, when: "before" };
    // The run-auto answer: the step failed. Every other run answers as usual.
    const r = rig({ checks: { after_run: ok("after_run", { ...NO_STEPS, list: { ...NO_STEPS.list, steps: [before] } }) },
      answer: (s) => (s.args[2] === "run-auto" ? { ok: false, code: 1, json: { schema: "after-run-result.v1", project: "my_app", refused: [],
        skipped: [], runs: [{ name: "Fetch", status: "failed", exit_code: 1, result: "Failed with exit code 1", started: "s", finished: "f",
          seconds: 1, log: "f.log" }] } } : {}) });
    files.texts.set("D:\\logs\\run.log", "Redo preview\n" + facts());
    await controller.handle("redo", { chip: "old_engine", ids: [], model: "qwen3:8b" }, r.ctx);
    await r.click();
    assert.deepEqual(r.runs[1].args, ["after_run", FOLDER, "run-auto", "--when", "before", "--json"]);
    assert.equal(r.runs.length, 2, "the redo itself never started");
    assert.match(r.view().notice!.text, /Not translated: a step before translation did not finish \(Fetch: Failed with exit code 1\)/);
  });

  it("no model from the screen is ever passed: the default, another installed one, or an invented one", async () => {
    const r = rig();
    files.texts.set("D:\\logs\\run.log", facts({ models: ["qwen3.5:9b"] }));
    await controller.handle("redo", { chip: "old_engine", ids: [], model: "qwen3.5:9b" }, r.ctx);
    assert.ok(!r.runs[0].args.includes("--model"));
    assert.match(r.confirms[0].text, /Qwen 3\.5 9B/);
    await controller.handle("redo", { chip: "old_engine", ids: [], model: "evil:1b" }, r.ctx);
    assert.ok(!r.runs[1].args.includes("--model"));
    await controller.handle("redo", { chip: "old_engine", ids: [], model: "qwen3:8b" }, r.ctx);
    assert.ok(!r.runs[2].args.includes("--model"));
  });

  it("Made by and Old text found in narrow the redo as --old-model and --source; anything unlisted is dropped", async () => {
    const r = rig();
    files.texts.set("D:\logs\run.log", facts());
    // The filters are on the view: the makers of the redoable texts, so the screen can list them.
    assert.ok(r.view().oldModels.some((x) => x.tag === "qwen3:8b"));
    await controller.handle("redo", { chip: "old_engine", ids: [], oldModel: "qwen3:8b", source: "old_cache" }, r.ctx);
    const preview = r.runs[0].args;
    assert.ok(preview.includes("--old-model=qwen3:8b"));
    assert.deepEqual(preview.slice(preview.indexOf("--source"), preview.indexOf("--source") + 2), ["--source", "old_cache"]);
    await r.click();
    // The run carries the same narrowing as its preview, so both plan the same texts.
    assert.ok(r.runs[1].args.includes("--old-model=qwen3:8b") && r.runs[1].args.includes("old_cache"));
    assert.equal(r.runs[1].ownerGo, true);
    // A maker no listed text has, or a place the tool does not know, is never passed on.
    await controller.handle("redo", { chip: "old_engine", ids: [], oldModel: "evil:1b", source: "elsewhere" }, r.ctx);
    assert.ok(!r.runs[2].args.some((x) => x.startsWith("--old-model")) && !r.runs[2].args.includes("--source"));
  });

  it("names what the project's own generator would put back, and refuses when writes are not approved", async () => {
    const r = rig();
    files.texts.set("D:\\logs\\run.log", facts({ at_risk: 2 }));
    await controller.handle("redo", { chip: "old_engine", ids: [] }, r.ctx);
    assert.match(r.confirms[0].text, /would put back 2 of them/);
    const refused = rig();
    files.texts.set("D:\\logs\\run.log", facts({ approved: false }));
    await controller.handle("redo", { chip: "old_engine", ids: [] }, refused.ctx);
    assert.equal(refused.confirms.length, 0);
    assert.match(refused.view().notice!.text, /Allow changes to this project first/);
  });

  it("approved and locked texts are never redone; a single row says 1 text", async () => {
    const r = rig();
    files.texts.set("D:\\logs\\run.log", facts({ count: 1 }));
    await controller.handle("redo", { chip: "old_engine", ids: [idOf("buttonSave", "de")] }, r.ctx);
    // buttonSave is approved as well, so nothing is left to redo.
    assert.equal(r.runs.length, 0);
    assert.match(r.view().notice!.text, /approved or locked/);
    await controller.handle("redo", { chip: "old_engine", ids: [idOf("labelOk", "es")] }, r.ctx);
    assert.equal(r.confirms[0].action, "Redo 1 Text");
  });

  it("with translation runs off, Redo marks the texts for the next run instead", async () => {
    const r = rig({ translation: false });
    await controller.handle("redo", { chip: "english_changed", ids: [] }, r.ctx);
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.runs[0].args.slice(0, 2), ["levels", "queue"]);
    assert.ok(!r.runs[0].ownerGo);
  });

  it("a refused start is said on the tab; a failed run marks its rows", async () => {
    const busy = rig({ answer: () => ({ ok: false, reason: "busy", summary: "Another run is under way on this screen." }) });
    await controller.handle("redo", { chip: "old_engine", ids: [] }, busy.ctx);
    assert.equal(busy.view().notice!.text, "Another run is under way on this screen.");
    assert.deepEqual(busy.view().busy, []);
    const failed = rig({ answer: () => ({ ok: false, reason: "exit", code: 2, summary: "The run did not finish." }) });
    await controller.handle("lock", { chip: "old_engine", ids: [idOf("labelOk", "es")] }, failed.ctx);
    assert.equal(failed.view().errors[idOf("labelOk", "es")], "The run did not finish.");
  });
});

describe("review tab: one model run at a time (W6)", () => {
  /** The facts line the preview's log ends with (as in the redo tests above). */
  const facts = () => "page-facts: " + JSON.stringify({ project: "my_app", count: 3, models: ["qwen3:8b"], approved: true, at_risk: 0 });

  it("a Redo refused because another model run goes skips the steps before it and says so with Show It", async () => {
    const line = "A translation is running. Pause or stop it, or wait for it to end. Then try again.";
    const r = rig({ modelBusy: true, answer: (x) => (x.args[1] === "run" ? { ok: false, code: null, reason: "busy", summary: line, message: line,
      cause: { code: "model_busy", line: "A translation is running.", fix: "Pause or stop it, or wait for it to end. Then try again.",
        action: { label: "Show It", tab: "translate" } } } : {}) });
    files.texts.set("D:\\logs\\run.log", "Redo preview\n" + facts());
    await controller.handle("redo", { chip: "old_engine", ids: [], model: "qwen3:8b" }, r.ctx);
    await r.click();
    // The steps before a translation only prepare texts for a run that cannot start: they are not asked for.
    assert.deepEqual(r.befores, []);
    const run = r.runs[1];
    assert.equal(run.args[1], "run");
    assert.equal(run.ownRefusal, true, "the tab says the refusal itself, not the run bar too");
    const notice = r.view().notice!;
    assert.equal(notice.tone, "attention");
    assert.equal(notice.text, line);
    assert.deepEqual(notice.fix, { label: "Show It", tab: "translate" });
    assert.deepEqual(r.view().busy, []);
  });
});

describe("review tab: other actions", () => {
  it("Keep: redone texts keep their new text, the others leave the list; journal only, no question", async () => {
    const r = rig();
    await controller.handle("keep", { chip: null, ids: [idOf("labelHome", "ja"), idOf("labelOk", "es")] }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.deepEqual(r.runs.map((x) => x.args.slice(0, 2)), [["redo", "keep"], ["redo", "dismiss"]]);
    assert.ok(r.runs[0].args.includes("4"));
    assert.ok(!r.runs.some((x) => x.writesProject));
  });

  // Review: Stop on Keep's first run must not start its second.
  it("Stop during Keep's first run ends Keep", async () => {
    const r = rig({ answer: () => ({ ok: false, reason: "cancel", summary: "Stopped." }) });
    await controller.handle("keep", { chip: null, ids: [idOf("labelHome", "ja"), idOf("labelOk", "es")] }, r.ctx);
    assert.deepEqual(r.runs.map((x) => x.args.slice(0, 2)), [["redo", "keep"]]);
  });

  it("Approve and Lock run at once, or ask first with the Run gear option on", async () => {
    const r = rig();
    await controller.handle("approve", { chip: "old_engine", ids: [idOf("labelOk", "es")] }, r.ctx);
    assert.deepEqual(r.runs[0].args.slice(0, 2), ["levels", "approve"]);
    assert.equal(r.runs[0].label, "Approving 1 text");
    const asking = rig({ options: { "run.confirmWrites": true } });
    await controller.handle("lock", { chip: "old_engine", ids: [] }, asking.ctx);
    assert.equal(asking.runs.length, 0);
    assert.equal(asking.confirms[0].action, "Lock 2 Texts");
    await asking.click();
    assert.deepEqual(asking.runs[0].args.slice(0, 2), ["levels", "block"]);
  });

  // Code review fix: Approve of a "Fails a newer check" text recorded no acceptance, so the text stayed listed.
  it("Approve accepts the newer-check findings of those texts only, and offers Undo of exactly that action", async () => {
    const row = m.allRows(reviewData()).find((x) => x.key === "labelOk" && x.locale === "es")!;
    const other = m.allRows(reviewData()).find((x) => x.id !== row.id && !x.chips.includes("locked"))!;
    const stricter = [{ project: "", resource: row.resource, key: row.key, locale: row.locale, level: "translated", checks: ["parity.count"] }];
    const r = rig({ checks: { review: ok("review", { ...reviewData(), stricter } as m.ReviewCheck) },
      answer: (s) => (s.args[1] === "approve" ? { json: approveDoc(2) } : { json: { ok: true, levels: 2, findings: 1 } }) });
    reviewHooks.newActionId = () => "ab".repeat(16);
    await controller.handle("approve", { chip: null, ids: [row.id, other.id] }, r.ctx);
    const args = r.runs[0].args;
    assert.deepEqual(args.slice(args.indexOf("--action-id"), args.indexOf("--action-id") + 3), ["--action-id", "ab".repeat(16), "--json"]);
    // Only the newer-check text names checks, and only the ones its row showed (fix: every problem was accepted).
    const sent = JSON.parse([...files.temp.values()][0]) as { key: string; accept_findings?: string[] }[];
    assert.deepEqual(sent.map((i) => [i.key, i.accept_findings ?? null]).sort(),
      [[row.key, ["parity.count"]], [other.key, null]].sort());
    const undo = r.view().undo!;
    assert.equal(undo.anchor, "actions");
    assert.equal(undo.line.text, "Approved 2 texts.");
    await r.clickOneClick("undo:actions");
    assert.deepEqual(r.runs[r.runs.length - 1].args,
      ["levels", "undo", "my_app", "--action-id", "ab".repeat(16), "--reason", "Review screen", "--json"]);
    assert.deepEqual(r.view().undo!.line,
      { text: "Undone: 2 texts are no longer approved. 1 accepted problem shows again.", tone: "ok", token: null });
  });

  // Code review fix 1: the line said "Approved N texts." from the count sent, though the tool skipped some.
  it("Approve says only what the tool wrote; with nothing written it says why and offers no Undo", async () => {
    const ids = [idOf("labelOk", "es")];
    const none = rig({ answer: () => ({ json: approveDoc(0, [{ code: "outdated" }]) }) });
    await controller.handle("approve", { chip: null, ids }, none.ctx);
    assert.equal(none.view().undo, null);
    assert.deepEqual([none.view().notice!.tone, none.view().notice!.text],
      ["attention", "Nothing was approved. 1 text has changed English. Redo or edit it first."]);
    const some = rig({ answer: () => ({ json: approveDoc(1, [{ code: "locked" }]) }) });
    await controller.handle("approve", { chip: "old_engine", ids: [] }, some.ctx);
    assert.equal(some.view().undo!.line.text, "Approved 1 text. 1 text is locked. Unlock it first.");
  });

  // Code review fix 5: a partly refused Approve exits failed, yet wrote other texts; their Undo was not offered.
  it("a partly refused Approve still offers Undo with the real count, and no row repeats a failure line", async () => {
    const r = rig({ answer: () => ({ ok: false, reason: "exit", code: 1, summary: "The run did not finish.",
      json: approveDoc(1, [], [{ code: "refused" }]) }) });
    await controller.handle("approve", { chip: "old_engine", ids: [] }, r.ctx);
    assert.equal(r.view().undo!.line.text, "Approved 1 text. 1 text changed while it was being approved. Approve it again.");
    assert.deepEqual(r.view().errors, {});
  });

  // Code review fix 7: the Undo said "N texts are no longer approved" for texts that were approved before.
  it("Undo words its line from what the tool took back", async () => {
    const r = rig({ answer: (s) => (s.args[1] === "approve" ? { json: approveDoc(2) } : { json: { ok: true, levels: 0, findings: 2 } }) });
    reviewHooks.newActionId = () => "cd".repeat(16);
    await controller.handle("approve", { chip: "old_engine", ids: [] }, r.ctx);
    // Drawing the line issues the Undo button's token, as the screen does before a click.
    assert.equal(r.view().undo!.line.text, "Approved 2 texts.");
    await r.clickOneClick("undo:actions");
    assert.equal(r.view().undo!.line.text, "Undone: 2 accepted problems show again.");
  });

  it("Unlock only touches locked texts; Use English always asks", async () => {
    const r = rig();
    await controller.handle("unlock", { chip: "locked", ids: [] }, r.ctx);
    assert.deepEqual(r.runs[0].args.slice(0, 2), ["levels", "unblock"]);
    assert.equal(JSON.parse([...files.temp.values()][0]).length, 1);
    await controller.handle("useEnglish", { chip: null, ids: [idOf("labelOk", "es")] }, r.ctx);
    assert.equal(r.runs.length, 1);
    assert.match(r.confirms[0].text, /so the app shows English/);
  });

  // C12 point 3 (owner ruling 2026-12-13): Reject Meaning removes the text, records why, and the next run translates it.
  it("Reject Meaning asks first, then runs levels reject with its reason and declares the language written", async () => {
    const r = rig();
    await controller.handle("rejectMeaning", { chip: null, ids: [idOf("labelOk", "es")] }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.match(r.confirms[0].text, /Reject the meaning of 1 text\? .*US English.*translates it again/);
    assert.equal(r.confirms[0].action, "Reject 1 Text");
    await r.click();
    const run = r.runs[0];
    assert.deepEqual(run.args.slice(0, 2), ["levels", "reject"]);
    assert.equal(run.args[run.args.indexOf("--reason") + 1], m.REJECT_REASON);
    assert.ok(run.args.includes("--apply"));
    assert.deepEqual(run.writesLocales, ["es"]);
    assert.equal(inventoryEntry("levels.reject")?.reach, "control");
  });

  it("Restore Old asks, then puts back the journal entries", async () => {
    const r = rig();
    await controller.handle("restore", { chip: "redone", ids: [] }, r.ctx);
    assert.equal(r.confirms[0].action, "Restore 1 Old Text");
    await r.click();
    assert.deepEqual(r.runs[0].args.slice(0, 5), ["redo", "restore", "my_app", "--number", "4"]);
  });

  it("Edit saves through the one write path, naming the registered project", async () => {
    const r = rig();
    await controller.handle("edit", { id: idOf("greetingName", "fr"), value: "Bon retour, {name}" }, r.ctx);
    assert.deepEqual(r.runs[0].args.slice(-5), ["--", "my_app", "greetingName", "fr", "Bon retour, {name}"]);
    assert.ok(r.runs[0].args.includes("--json"));
    assert.equal(r.runs[0].writesProject, true);
    // No backup run in the answer (nothing changed): nothing to take back, so no Undo.
    assert.equal(r.view().undo, null);
  });

  // Plan 6b and 9.8: Save Text keeps a backup, so the row offers Undo of exactly that run.
  it("Save Text offers Undo of its backup run; Undo restores that run and says so", async () => {
    const r = rig({ answer: (s) => (s.args[0] === "set" ? { json: { schema: "set.v1", backup_run: "set-r1", summary: "Wrote." } }
      : { json: { schema: "restore.v1", restored: 1, summary: "Restored 1 values." } }) });
    const id = idOf("greetingName", "fr");
    await controller.handle("edit", { id, value: "Bon retour, {name}" }, r.ctx);
    const undo = r.view().undo!;
    // The row is still listed in the fixture, so the line stays in its own card.
    assert.equal(undo.anchor, "row:" + id);
    assert.equal(undo.line.text, "Saved greetingName (French). The old text is kept as a backup.");
    assert.equal(undo.line.token, `tok:undo:row:${id}`);
    await r.clickOneClick(`undo:row:${id}`);
    assert.deepEqual(r.runs[1].args, ["restore", "my_app", "--run", "set-r1", "--apply", "--include-protected", "--json"]);
    assert.equal(r.runs[1].writesProject, true);
    assert.equal(r.view().undo!.line.text, "Undone: greetingName (French) is back as it was before the save.");
    assert.ok(r.requested.includes("review"));
  });

  it("a newer write's Undo replaces the older one; a refused Undo says why and withdraws the button", async () => {
    const r = rig({ answer: (s) => (s.args[0] === "set" ? { json: { schema: "set.v1", backup_run: `set-${s.args.at(-1)}`, summary: "Wrote." } }
      : { ok: false, code: 1, json: { schema: "restore.v1", restored: 0, refused_reason: "changed", summary: "Not undone: changed later." } }) });
    const first = idOf("greetingName", "fr");
    await controller.handle("edit", { id: first, value: "a" }, r.ctx);
    await controller.handle("edit", { id: first, value: "b" }, r.ctx);
    assert.equal(r.view().undo!.line.token, `tok:undo:row:${first}`);
    // A token of a run the card no longer offers changes nothing (the newest write is the one to take back).
    await r.clickOneClick(`undo:row:${first}`);
    assert.deepEqual(r.runs[2].args.slice(0, 4), ["restore", "my_app", "--run", "set-b"]);
    const line = r.view().undo!.line;
    assert.deepEqual([line.text, line.tone, line.token], ["Not undone: changed later.", "bad", null]);
  });

  // WS27 Design 5: an outdated text is kept as it is by the owner's set of the same text, revalidated.
  it("Keep As Is saves the row's own text with set --keep-as-is; a row without a text runs nothing", async () => {
    const r = rig();
    const row = r.view().rows.find((x) => x.chips.includes("english_changed") && x.value !== null)!;
    assert.ok(row, "the fixture has an English changed row with a text");
    await controller.handle("keepAsIs", { chip: "english_changed", ids: [row.id] }, r.ctx);
    const args = r.runs[0].args;
    assert.deepEqual(args.slice(0, 1), ["set"]);
    assert.ok(args.includes("--keep-as-is"));
    assert.deepEqual(args.slice(-4), ["my_app", row.key, row.locale, row.value]);
    assert.equal(r.runs[0].writesProject, true);
    await controller.handle("keepAsIs", { chip: "english_changed", ids: ["no-such-row"] }, r.ctx);
    assert.equal(r.runs.length, 1);
  });

  it("another tab can land on a group: a known chip is kept with a growing sequence, anything else is dropped", () => {
    const r = rig();
    controller.focus!({ chip: "english_changed" }, r.ctx);
    assert.deepEqual(r.view().focusChip, { chip: "english_changed", seq: 1 });
    controller.focus!({ chip: "nonsense" }, r.ctx);
    assert.deepEqual(r.view().focusChip, { chip: "english_changed", seq: 1 });
    controller.focus!({ chip: "english_changed" }, r.ctx);
    assert.equal(r.view().focusChip!.seq, 2);
  });

  it("another tab can land on a language: the chip that holds its texts is asked for once", () => {
    const r = rig();
    const row = r.view().rows.find((x) => x.chips.includes("english_changed"))!;
    controller.focus!({ locale: row.locale }, r.ctx);
    const first = r.view().focusChip!;
    assert.ok(r.view().rows.some((x) => x.locale === row.locale && x.chips.includes(first.chip)));
    assert.equal(r.view().focusChip!.seq, first.seq, "applied once");
    // A language with no listed text keeps the chip on screen.
    controller.focus!({ locale: "xx" }, r.ctx);
    assert.equal(r.view().focusChip!.seq, first.seq);
  });

  // Fix: Review had no language filter, so Overview's Review Waiting Texts on a language row opened a group that
  // listed every language. Now that language is chosen: the list, the counts and the headline cover it alone.
  it("a language handed over by another tab is chosen in the Language filter", () => {
    const r = rig();
    const before = r.view();
    assert.equal(before.language, "");
    assert.deepEqual(before.languages, ["de", "es", "fr", "ja"]);
    controller.focus!({ locale: "es" }, r.ctx);
    const v = r.view();
    assert.equal(v.language, "es");
    assert.ok(v.rows.length > 0 && v.rows.every((x) => x.locale === "es"));
    // The picker still offers every language, so the filter can be changed back.
    assert.deepEqual(v.languages, ["de", "es", "fr", "ja"]);
    assert.ok(v.total < before.total);
    assert.equal(v.chips.reduce((n, c) => n + c.count, 0), m.allRows(reviewData()).filter((x) => x.locale === "es")
      .reduce((n, x) => n + x.chips.length, 0));
    // A language with no listed text does not empty the list.
    controller.focus!({ locale: "xx" }, r.ctx);
    assert.equal(r.view().language, "es");
  });

  it("the Language picker takes only a listed language, and lands on that language's fullest group", async () => {
    const r = rig();
    await controller.handle("language", { language: "ja" }, r.ctx);
    assert.equal(r.view().language, "ja");
    const seq = r.view().focusChip!.seq;
    assert.ok(r.view().rows.some((x) => x.chips.includes(r.view().focusChip!.chip)));
    // The screen is untrusted: an unknown value means every language.
    await controller.handle("language", { language: "../x" }, r.ctx);
    assert.equal(r.view().language, "");
    assert.equal(r.view().focusChip!.seq, seq, "no group asked for every language");
    await controller.handle("language", { language: 7 }, r.ctx);
    assert.equal(r.view().language, "");
  });

  // An action with nothing ticked covers the whole group; with a language chosen that is the language's part only.
  it("with a language chosen, a whole-group action covers only that language's texts", async () => {
    const r = rig({ options: { "run.confirmWrites": true } });
    await controller.handle("lock", { chip: "old_engine", ids: [] }, r.ctx);
    assert.equal(r.confirms[0].action, "Lock 2 Texts");
    const one = rig({ options: { "run.confirmWrites": true } });
    const lang = one.view().rows.find((x) => x.chips.includes("old_engine"))!.locale;
    await controller.handle("language", { language: lang }, one.ctx);
    await controller.handle("lock", { chip: "old_engine", ids: [] }, one.ctx);
    assert.equal(one.confirms[0].action, "Lock 1 Text");
    await one.click();
    const chosen = JSON.parse([...files.temp.values()].pop()!) as { locale: string }[];
    assert.ok(chosen.length === 1 && chosen.every((x) => x.locale === lang), JSON.stringify(chosen));
  });

  // A group's button names its group, not ids: it must cover that group only, and never fall back to the whole chip.
  it("a group's action covers its language only; a group that is gone changes nothing", async () => {
    const r = rig({ options: { "run.confirmWrites": true } });
    const locale = r.view().rows.find((x) => x.chips.includes("old_engine"))!.locale;
    const group = { chip: "old_engine", ids: [], from: "group", locale, project: "", reason: "" };
    assert.equal(controller.anchor!("lock", group, r.ctx), "group:" + JSON.stringify([locale, "", ""]));
    await controller.handle("lock", group, r.ctx);
    assert.equal(r.confirms[0].action, "Lock 1 Text");
    const gone = rig({ options: { "run.confirmWrites": true } });
    await controller.handle("lock", { ...group, locale: "xx" }, gone.ctx);
    assert.equal(gone.confirms.length, 0);
    assert.match(gone.view().notice!.text, /no longer in the list/);
  });

  // Fix: Edit and Import Corrections sent the folder path, which the tool now refuses for any write, and
  // a project whose changes are not allowed yet was written anyway. Neither runs then; the tab says why.
  it("Edit and Import Corrections stop with the approval notice when changes are not allowed", async () => {
    const r = rig({ checks: { review: ok("review", reviewData(false)) }, options: { "run.confirmWrites": true } });
    files.pick = "C:\\Users\\me\\back.csv";
    await controller.handle("edit", { id: idOf("greetingName", "fr"), value: "Bon retour, {name}" }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.match(r.view().notice!.text, /Allow changes to this project first: use Allow Changes on this screen/);
    await controller.handle("import", null, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.match(r.view().notice!.text, /Allow changes to this project first/);
    // The approval line's one-click Allow Changes is what is offered instead; the op alone does nothing.
    assert.deepEqual(r.view().approvalSwitch, { allowed: false, token: "tok:approval" });
    await controller.handle("approveProject", null, r.ctx);
    assert.equal(r.confirms.length + r.runs.length, 0);
    // The op still has a visible outcome: the notice says nothing changed.
    assert.match(r.view().notice!.text, /out of date, so nothing changed/);
    // A folder the tool does not know has no name: the same "open Overview" notice as the other writes.
    const unknown = rig({ checks: { review: ok("review", { ...reviewData(null), approval: { approved: null, name: null } }) } });
    await controller.handle("edit", { id: idOf("greetingName", "fr"), value: "x" }, unknown.ctx);
    assert.equal(unknown.runs.length, 0);
    assert.match(unknown.view().notice!.text, /has not read this folder yet/);
  });

  // A click with an outdated token changed nothing; the notice says so and names what the button
  // says now, so the person knows what a new click does.
  // An allowed project draws no approval button, so its line names none and is neutral.
  it("a stale approval click names the button that is drawn, or states that changes are allowed", () => {
    for (const [approved, tone, rest] of [[false, "attention", "Click Allow Changes on this screen."],
      [true, "neutral", "Changes to this project are allowed."]] as const) {
      const r = rig({ checks: { review: ok("review", reviewData(approved)) } });
      r.staleKeys.add("approval");
      assert.equal(r.view().approvalSwitch!.stale, true);
      assert.deepEqual([r.view().notice!.tone, r.view().notice!.text], [tone, `The screen was out of date, so nothing changed. ${rest}`]);
    }
  });

  // Fix (owner report): a read-only project showed Allow Changes, and every click answered "the screen was out of
  // date". The tool states that it can never be written, and the screen reads that.
  it("a read-only project offers no approval and never calls the screen out of date", async () => {
    const r = rig({ checks: { review: ok("review", readOnlyData(false)) } });
    assert.equal(r.view().readOnly, true);
    assert.equal(r.view().approvalSwitch, null);
    for (const op of ["approveProject", "import"]) {
      await controller.handle(op, null, r.ctx);
      assert.deepEqual([r.view().notice!.tone, r.view().notice!.text], ["neutral", "Saropa Translate never changes this project."]);
    }
    assert.equal(r.runs.length, 0);
    // Nothing can clear the list, so it is no badge count and no warning color.
    assert.equal(controller.count!(r.ctx), null);
    assert.equal(controller.level!(r.ctx), null);
    // A project that is only not allowed yet keeps its count and its button.
    const needed = rig({ checks: { review: ok("review", reviewData(false)) } });
    assert.equal(needed.view().readOnly, false);
    assert.ok(needed.view().approvalSwitch);
    assert.equal(controller.count!(needed.ctx), null);
  });

  // Exports outside the project (a failed protection check sends them there) must not read as "never changed".
  it("exports in the tool's folder alone do not call the project read-only", () => {
    const r = rig({ checks: { review: ok("review", { ...reviewData(false), exportFolder: "D:\\tool_data" }) } });
    assert.equal(r.view().readOnly, false);
    assert.ok(r.view().approvalSwitch);
  });

  it("an approval on record does not make a read-only project writable", async () => {
    const r = rig({ checks: { review: ok("review", readOnlyData(true)) } });
    assert.deepEqual([r.view().readOnly, r.view().approved, r.view().approvalSwitch], [true, false, null]);
    await controller.handle("import", null, r.ctx);
    assert.equal(r.view().notice!.text, "Saropa Translate never changes this project.");
    assert.equal(r.runs.length, 0);
  });

  it("Keep and Keep New write only the tool's journal, so they still send the folder", async () => {
    const r = rig({ checks: { review: ok("review", reviewData(false)) } });
    await controller.handle("keepNew", { chip: "redone", ids: [] }, r.ctx);
    await controller.handle("keep", { chip: "old_engine", ids: [] }, r.ctx);
    assert.ok(r.runs.length >= 2);
    assert.ok(r.runs.every((x) => x.args[0] === "redo" && x.args[2] === FOLDER));
    assert.deepEqual([...new Set(r.runs.map((x) => x.args[1]))].sort(), ["dismiss", "keep"]);
  });

  it("Import Corrections: picker, preview, then the import with Undo (no question)", async () => {
    const r = rig({ answer: (s) => (s.args[0] === "restore" ? { json: { schema: "restore.v1", restored: 2, summary: "Restored 2 values." } }
      : s.args.includes("--dry-run")
        ? { json: { schema: "import.v1", project: "my_app", dry_run: true, counts: { apply: 2, drift: 1 }, problems: [{ status: "drift" }] } }
        : { code: 1, ok: false, json: { schema: "import.v1", counts: { done: 2 }, changes: [{}, {}], run_id: "import-r1" } }) });
    // A path in the host's own form, as the picker returns it: the name is cut at path.sep.
    files.pick = path.join(path.sep, "Users", "me", "back.csv");
    files.texts.set(files.pick, "a,b,c,d,e,f,g\nde,German,buttonSave,Save,Speichern,Sichern,x\nfr,French,labelNew,New,,Nouveau,y\n");
    await controller.handle("import", null, r.ctx);
    assert.deepEqual(r.runs[0].args.slice(0, 2), ["import_overrides", "my_app"]);
    assert.ok(r.runs[0].args.includes("--dry-run"));
    const sent = JSON.parse([...files.temp.values()][0]);
    assert.equal(sent.overrides.length, 2);
    // Plan 6b: the write keeps a backup and offers Undo, so it runs on the same click without a question.
    assert.equal(r.confirms.length, 0);
    assert.ok(!r.runs[1].args.includes("--dry-run"));
    assert.deepEqual(r.runs[1].args.slice(0, 2), ["import_overrides", "my_app"]);
    assert.equal(r.runs[1].writesProject, true);
    // Exit 1 (some rows need a person) still wrote the rest: Undo of that run is offered in the more-actions card.
    const undo = r.view().undo!;
    assert.equal(undo.anchor, "more");
    assert.equal(undo.line.text, "Wrote 2 corrected texts. The old texts are kept as a backup.");
    assert.equal(controller.anchor!("oneClick", "undo:more", r.ctx), "more");
    await r.clickOneClick("undo:more");
    assert.deepEqual(r.runs[2].args, ["restore", "my_app", "--run", "import-r1", "--apply", "--include-protected", "--json"]);
    assert.deepEqual(r.view().undo!.line, { text: "Undone: the corrected texts are back as they were before the import.", tone: "ok", token: null });
  });

  it("Import Corrections still asks first when the gear option asks before every file change", async () => {
    const r = rig({ options: { "run.confirmWrites": true }, answer: (s) => (s.args.includes("--dry-run")
      ? { json: { schema: "import.v1", project: "my_app", dry_run: true, counts: { apply: 2, drift: 1 }, problems: [{ status: "drift" }] } }
      : { json: { schema: "import.v1", counts: { done: 2 } } }) });
    files.pick = path.join(path.sep, "Users", "me", "back.csv");
    files.texts.set(files.pick, "a,b,c,d,e,f,g\nde,German,buttonSave,Save,Speichern,Sichern,x\nfr,French,labelNew,New,,Nouveau,y\n");
    await controller.handle("import", null, r.ctx);
    assert.match(r.confirms[0].text, /Write 2 corrected texts from back\.csv\? A backup is kept\. 1 row is left out/);
    await r.click();
    assert.ok(!r.runs[1].args.includes("--dry-run"));
    // A document without a run id names no backup, so no Undo is offered.
    assert.equal(r.view().undo, null);
  });

  it("Import Corrections: a closed picker changes nothing; a wrong file says how to make a right one", async () => {
    const r = rig();
    await controller.handle("import", null, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.ok(r.refreshes() > 0);
    files.pick = "C:\\x.json";
    files.texts.set(files.pick, "{}");
    await controller.handle("import", null, r.ctx);
    assert.match(r.view().notice!.text, /not a corrections file/);
  });

  it("Export for a Translator saves a spreadsheet in reports and offers to open it", async () => {
    const r = rig();
    await controller.handle("export", { chip: "old_engine", ids: [] }, r.ctx);
    assert.equal(files.exports.length, 1);
    assert.equal(files.exports[0].folder, FOLDER);
    assert.equal(m.parseCsv(files.exports[0].body).length, 3);
    const notice = r.view().notice!;
    assert.equal(notice.tone, "ok");
    assert.match(notice.text, /Saved 2 texts for a translator/);
    assert.ok(notice.ref!.startsWith("ref:"));
  });

  it("a line that nothing can clear is neutral info, not a warning (style guide 7.11)", async () => {
    const r = rig();
    // Nothing is chosen, so the export has nothing to save: a plain fact, no yellow marker without a fix.
    await controller.handle("export", { chip: "old_engine", ids: ["no-such-id"] }, r.ctx);
    const notice = r.view().notice!;
    assert.match(notice.text, /Nothing to export/);
    assert.equal(notice.tone, "neutral");
  });

  it("Mark English Changed and Allow Changes", async () => {
    const r = rig();
    await controller.handle("markChanged", null, r.ctx);
    assert.deepEqual(r.runs[0].args, ["levels", "detect", "my_app", "--apply"]);
    // Allowed (the default fixture): the line offers Disallow Changes, one click.
    assert.deepEqual(r.view().approvalSwitch, { allowed: true, token: "tok:approval" });
    await r.clickOneClick("approval");
    assert.deepEqual(r.runs[1].args, ["projects", "revoke", "my_app"]);
    assert.equal(r.runs[1].click, true);
    // Success adds no notice (one fact, once); the button already reads Allow Changes again.
    assert.equal(r.view().notice, null);
    assert.equal(r.view().approvalSwitch!.allowed, false);
    // Not allowed: one click allows, with no confirm bar first.
    const off = rig({ checks: { review: ok("review", reviewData(false)) } });
    off.view();
    await off.clickOneClick("approval");
    assert.equal(off.confirms.length, 0);
    assert.deepEqual(off.runs[0].args, ["projects", "approve", "my_app", "--yes"]);
    assert.equal(off.runs[0].click, true);
  });

  // Fix: these sent the open folder's path, and the tool never writes to a project named by path (D30),
  // so Approve, Lock, Unlock, Use English, Mark, Redo and Restore Old were all refused.
  it("level and redo writes name the registered project, never the folder", async () => {
    const named = (approval: m.ReviewCheck["approval"]) =>
      ({ review: ok("review", { ...reviewData(), approval }) } as Partial<Record<CheckKind, CheckResult>>);
    const r = rig({ checks: named({ approved: true, name: "registered_app" }) });
    files.texts.set("D:\\logs\\run.log", "page-facts: " + JSON.stringify({ project: "registered_app", count: 1,
      models: ["qwen3:8b"], approved: true, at_risk: 0 }));
    await controller.handle("approve", { chip: "old_engine", ids: [idOf("labelOk", "es")] }, r.ctx);
    await controller.handle("lock", { chip: "old_engine", ids: [idOf("labelOk", "es")] }, r.ctx);
    await controller.handle("unlock", { chip: "locked", ids: [] }, r.ctx);
    await controller.handle("markChanged", null, r.ctx);
    await controller.handle("useEnglish", { chip: null, ids: [idOf("labelOk", "es")] }, r.ctx);
    await r.click();
    await controller.handle("restore", { chip: "redone", ids: [] }, r.ctx);
    await r.click();
    await controller.handle("redo", { chip: "old_engine", ids: [idOf("labelOk", "es")] }, r.ctx);
    await r.click();
    assert.deepEqual(r.runs.map((x) => x.args.slice(0, 3)), [["levels", "approve", "registered_app"],
      ["levels", "block", "registered_app"], ["levels", "unblock", "registered_app"], ["levels", "detect", "registered_app"],
      ["levels", "clear", "registered_app"], ["redo", "restore", "registered_app"], ["redo", "preview", "registered_app"],
      ["redo", "run", "registered_app"]]);
    assert.ok(!r.runs.some((x) => x.args.includes(FOLDER)));
    // Translation runs off: Redo marks the texts for the next run, by name too.
    const off = rig({ translation: false, checks: named({ approved: true, name: "registered_app" }) });
    await controller.handle("redo", { chip: "english_changed", ids: [] }, off.ctx);
    assert.deepEqual(off.runs[0].args.slice(0, 3), ["levels", "queue", "registered_app"]);
    // A folder the tool does not know yet has no name: nothing runs, and the tab says what to do.
    const unknown = rig({ checks: named({ approved: null, name: null }) });
    await controller.handle("approve", { chip: "old_engine", ids: [idOf("labelOk", "es")] }, unknown.ctx);
    await controller.handle("redo", { chip: "old_engine", ids: [idOf("labelOk", "es")] }, unknown.ctx);
    assert.equal(unknown.runs.length, 0);
    assert.match(unknown.view().notice!.text, /has not read this folder yet/);
  });

  it("an unknown op still answers by sending the tab again", async () => {
    const r = rig();
    await controller.handle("nonsense", null, r.ctx);
    assert.equal(r.refreshes(), 1);
    assert.equal(r.runs.length, 0);
  });
});

describe("review tab: every project and restore", () => {
  const level = (project: string, lv: string, key: string) => ({ resource: "lib/l10n/app_de.arb", key, locale: "de", level: lv,
    english: "Save", value: "Sichern", sourceChanged: false, project });
  const EVERY = ok("review_all", { stricter: [], levels: { counts: {}, strings: [level("a", "blocked", "k"), level("b", "blocked", "j")] } });

  // UI plan 4.3b P7: one project's screen does not change others unless the developer option is on.
  it("the picker is offered to everyone, not only with the developer option (gap 18)", async () => {
    const r = rig({ checks: { review_all: EVERY } });
    assert.equal(r.view().scopePicker, true);
    await controller.handle("scope", { scope: "every" }, r.ctx);
    assert.equal(r.view().scope, "every");
    assert.ok(r.requested.includes("review_all"));
    // A scope the screen invents stays on this project.
    await controller.handle("scope", { scope: "nowhere" }, r.ctx);
    assert.equal(r.view().scope, "this");
    assert.equal(rig({ dev: true }).view().scopePicker, true);
  });

  it("choosing every project asks for its list and offers its own chips", async () => {
    const r = rig({ dev: true, checks: { review_all: EVERY } });
    assert.equal(r.view().scope, "this");
    await controller.handle("scope", { scope: "every" }, r.ctx);
    assert.ok(r.requested.includes("review_all"));
    const v = r.view();
    assert.equal(v.scope, "every");
    assert.deepEqual(v.chips.map((c) => c.id), ["held_back", "english_changed", "stricter", "approved", "locked"]);
    assert.equal(v.rows.length, 2);
  });

  it("unlocking a whole group asks, then runs once with --all-projects", async () => {
    const r = rig({ dev: true, checks: { review_all: EVERY } });
    await controller.handle("scope", { scope: "every" }, r.ctx);
    await controller.handle("unlock", { chip: "locked", ids: [] }, r.ctx);
    assert.equal(r.runs.length, 0);
    await r.click();
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.runs[0].args.slice(0, 5), ["levels", "unblock", "--all-projects", "--level", "blocked"]);
  });

  it("ticked texts go to their own project by name, never by folder", async () => {
    const r = rig({ dev: true, checks: { review_all: EVERY } });
    await controller.handle("scope", { scope: "every" }, r.ctx);
    await controller.handle("unlock", { chip: "locked", ids: [r.view().rows[1].id] }, r.ctx);
    await r.click();
    assert.deepEqual(r.runs[0].args.slice(0, 3), ["levels", "unblock", "b"]);
    assert.ok(!r.runs[0].args.includes("--all-projects"));
    // One-project actions do nothing in this view.
    await controller.handle("keep", { chip: "locked", ids: [] }, r.ctx);
    assert.equal(r.runs.length, 1);
  });

  // Hardening: every-project writes were declared by language code alone, so the open project's rows of the
  // same language were marked whichever project the run wrote. Each project's folder now carries its own.
  it("Use English over every project declares each project's languages by folder, and only marks do not write", async () => {
    const review = ok("review", { ...reviewData(), approval: { approved: true, name: "my_app", folders: { a: "D:\\src\\a" } } });
    const r = rig({ dev: true, checks: { review_all: EVERY, review } });
    await controller.handle("scope", { scope: "every" }, r.ctx);
    await controller.handle("useEnglish", { chip: "locked", ids: r.view().rows.map((x) => x.id) }, r.ctx);
    await r.click();
    const byProject = Object.fromEntries(r.runs.map((x) => [x.args[2], x]));
    // writesIn sits on the writing half of the request union, which Started's Omit flattens away.
    const writesIn = (x: Started) => (x as { writesIn?: unknown }).writesIn;
    assert.deepEqual(writesIn(byProject.a), [{ folder: "D:\\src\\a", locales: ["de"] }]);
    // Project b's folder is not in the tool's list: left out rather than guessed.
    assert.deepEqual(writesIn(byProject.b), []);
    // Unlock only marks: nothing is declared as written in any project.
    await controller.handle("unlock", { chip: "locked", ids: [] }, r.ctx);
    await r.click();
    assert.deepEqual([r.runs.at(-1)!.writesLocales, writesIn(r.runs.at(-1)!)], [[], []]);
  });

  // Code review fix 6: Approve here sent no accepted checks and no action id, so it did nothing and had no Undo.
  it("Approve of newer-check texts over every project accepts their shown checks and offers one Undo for all", async () => {
    const stricter = ["a", "b"].map((project) => ({ project, resource: "lib/l10n/app_de.arb", key: "s", locale: "de",
      level: "translated", english: "Save", value: "Sichern", checks: ["parity.count"] }));
    const every = ok("review_all", { stricter, levels: { counts: {}, strings: [] } });
    const r = rig({ dev: true, checks: { review_all: every },
      answer: (s) => (s.args[1] === "approve" ? { json: approveDoc(1) } : { json: { ok: true, levels: 1, findings: 1 } }) });
    reviewHooks.newActionId = () => "ef".repeat(16);
    await controller.handle("scope", { scope: "every" }, r.ctx);
    await controller.handle("approve", { chip: "stricter", ids: [] }, r.ctx);
    await r.click();
    assert.deepEqual(r.runs.map((x) => [x.args[2], x.args[x.args.indexOf("--action-id") + 1]]), [["a", "ef".repeat(16)], ["b", "ef".repeat(16)]]);
    const sent = [...files.temp.values()].map((body) => JSON.parse(body) as { accept_findings?: string[] }[]);
    assert.ok(sent.every((items) => items.every((i) => JSON.stringify(i.accept_findings) === '["parity.count"]')), JSON.stringify(sent));
    assert.equal(r.view().undo!.line.text, "Approved 2 texts.");
    await r.clickOneClick("undo:actions");
    assert.deepEqual(r.runs.slice(2).map((x) => x.args.slice(0, 3)), [["levels", "undo", "a"], ["levels", "undo", "b"]]);
    assert.equal(r.view().undo!.line.text, "Undone: 2 texts are no longer approved. 2 accepted problems show again.");
  });

  // Adversarial review: Stop on one project's run let the next project's start.
  it("Stop during a level change over several projects ends it there", async () => {
    const r = rig({ dev: true, checks: { review_all: EVERY }, answer: () => ({ ok: false, reason: "cancel", summary: "Stopped." }) });
    await controller.handle("scope", { scope: "every" }, r.ctx);
    await controller.handle("unlock", { chip: "locked", ids: r.view().rows.map((x) => x.id) }, r.ctx);
    await r.click();
    assert.equal(r.runs.length, 1, "project b is not started after Stop on project a");
    // steps.ts: the rows of the project never started end without an error; only the stopped run's rows say so.
    assert.ok(Object.values(r.view().errors).every((e) => e === "Stopped."), JSON.stringify(r.view().errors));
    assert.deepEqual(r.view().busy, []);
  });

  it("earlier redos are read by themselves with the run and decision filters, and write nothing", async () => {
    const entries = (run: string, decision: string) => ({ schema: "redo-review.v1", entries: [{ number: 1, decision, run_id: run,
      resource: "lib/l10n/app_de.arb", key: "a", locale: "de", english: "A", old_value: "x", new_value: "y" }] });
    const r = rig({ answer: (run) => ({ json: entries(run.args.includes("--run=run-20261130T140500Z-ab12") ? "run-20261130T140500Z-ab12" : "run-20261129T100000Z-cd34",
      run.args.includes("--decision") ? "kept" : "pending") }) });
    assert.equal(r.view().past!.entries, null);
    await controller.handle("pastOpen", {}, r.ctx);
    assert.deepEqual(r.runs[0].args, ["redo", "review", FOLDER, "--all", "--format", "json"]);
    assert.equal(r.runs[0].auto, true);
    // A failed read is said in the card with Try Again and Open Log, so the run bar steps aside after the read.
    assert.equal(r.runs[0].resultInTab, true);
    assert.equal(r.view().past!.entries!.length, 1);
    assert.equal(r.view().past!.runs[0].at, "2026-11-29T10:00:00Z");
    // A run the card has seen and a decision the tool knows are passed on; an invented run is not.
    await controller.handle("pastOpen", { run: "run-20261129T100000Z-cd34", decision: "kept" }, r.ctx);
    assert.deepEqual(r.runs[1].args, ["redo", "review", FOLDER, "--run=run-20261129T100000Z-cd34", "--decision", "kept", "--format", "json"]);
    await controller.handle("pastOpen", { run: "made-up", decision: "bogus" }, r.ctx);
    assert.deepEqual(r.runs[2].args, ["redo", "review", FOLDER, "--all", "--format", "json"]);
    assert.ok(r.runs.every((x) => !x.ownerGo && !x.writesProject), "reading changes nothing");
    assert.equal(r.confirms.length, 0);
  });

  it("restore: the preview loads, nothing is written before the click, the write names the project", async () => {
    const data = { ...reviewData(), backups: [{ run: "r1", savedAt: AT, files: ["lib/l10n/app_de.arb"] }] };
    const preview = { schema: "restore.v1", run: "r1", refused: null, items: [{ resource: "lib/l10n/app_de.arb", key: "a",
      locale: "de", status: "ready", current: "x", before: "y" }] };
    const r = rig({ checks: { review: ok("review", data) }, answer: (run) => (run.args.includes("--apply") ? {} : { json: preview }) });
    await controller.handle("restoreOpen", {}, r.ctx);
    assert.deepEqual(r.runs[0].args, ["restore", FOLDER, "--run=r1", "--json"]);
    assert.equal(r.runs[0].resultInTab, true, "the card says a failed read; the run bar does not repeat it");
    assert.equal(r.view().restore!.items!.length, 1);
    await controller.handle("restoreBackup", { ids: [], includeProtected: false }, r.ctx);
    // Opening reads the backup, then its dropped singular wording (two reads, nothing written).
    assert.equal(r.runs.length, 2);
    assert.equal(r.confirms[0].action, "Restore 1 Text");
    await r.click();
    assert.deepEqual(r.runs[2].args.slice(0, 4), ["restore", "my_app", "--run=r1", "--apply"]);
    assert.ok(!r.runs[2].args.includes("--include-protected"));
    // The previews, and their re-reads after the restore, are the screen's own runs; the write is the user's.
    assert.deepEqual(r.runs.map((x) => !!x.auto), [true, true, false, true, true]);
  });

  // Code review: a singular apply that the tool answers with zero restored texts must say so, not look like a dead click.
  it("Restore Dropped Singular Wording says when nothing was written", async () => {
    const data = { ...reviewData(), backups: [{ run: "r1", savedAt: AT, files: ["lib/l10n/app_de.arb"] }] };
    const restorePreview = { schema: "restore.v1", run: "r1", refused: null, items: [] };
    const singular = { schema: "restore.v1", kind: "singular", run: "r1", needs_words: [],
      items: [{ resource: "lib/l10n/app_de.arb", key: "a", locale: "de", current: "x", after: "y" }] };
    const applied = { schema: "restore.v1", kind: "singular", restore_run: "s1", restored: 0 };
    const r = rig({ checks: { review: ok("review", data) }, answer: (run) =>
      (run.args.includes("--apply") ? { ok: false, code: 1, json: applied } : { json: run.args.includes("--singular") ? singular : restorePreview }) });
    await controller.handle("restoreOpen", {}, r.ctx);
    await controller.handle("restoreSingular", {}, r.ctx);
    assert.match(r.view().notice!.text, /Nothing was put back/);
    // The line is a valid Notice tone with its fix named in the words (it was "warn", which the screen cannot draw).
    assert.equal(r.view().notice!.tone, "attention");
  });

  // Code review: reading the same backup again emptied the singular card first, so it flickered away and back.
  it("the singular card of the same backup stays while the backup is read again", async () => {
    const data = { ...reviewData(), backups: [{ run: "r1", savedAt: AT, files: ["lib/l10n/app_de.arb"] }] };
    const restorePreview = { schema: "restore.v1", run: "r1", refused: null, items: [] };
    const singular = { schema: "restore.v1", kind: "singular", run: "r1", needs_words: [],
      items: [{ resource: "lib/l10n/app_de.arb", key: "a", locale: "de", current: "x", after: "y" }] };
    const seen: (boolean | null)[] = [];
    let reads = 0;
    const r = rig({ checks: { review: ok("review", data) }, answer: (run) => {
      // The second read of the backup itself: the card of the first read must still be on screen.
      if (!run.args.includes("--singular")) {
        reads += 1;
        if (reads === 2) {
          seen.push(!!r.view().restore!.singular);
        }
      }
      return { json: run.args.includes("--singular") ? singular : restorePreview };
    } });
    await controller.handle("restoreOpen", {}, r.ctx);
    assert.ok(r.view().restore!.singular, "the first read shows the card");
    await controller.handle("restoreOpen", {}, r.ctx);
    assert.deepEqual(seen, [true]);
    assert.ok(r.view().restore!.singular);
  });

  // steps.ts: no run of the action starts after Stop, the backup's re-read included; the old preview goes and
  // the line says how to read it again (the section's Try Again).
  it("Stop during a restore starts no re-read and says the backup must be read again", async () => {
    const data = { ...reviewData(), backups: [{ run: "r1", savedAt: AT, files: ["lib/l10n/app_de.arb"] }] };
    const preview = { schema: "restore.v1", run: "r1", refused: null, items: [{ resource: "lib/l10n/app_de.arb", key: "a",
      locale: "de", status: "ready", current: "x", before: "y" }] };
    const r = rig({ checks: { review: ok("review", data) },
      answer: (run) => (run.args.includes("--apply") ? { ok: false, reason: "cancel", summary: "Stopped." } : { json: preview }) });
    await controller.handle("restoreOpen", {}, r.ctx);
    await controller.handle("restoreBackup", { ids: [], includeProtected: false }, r.ctx);
    await r.click();
    assert.equal(r.runs.length, 3, "the two previews and the stopped restore only");
    const restore = r.view().restore!;
    assert.equal(restore.loading, false);
    assert.equal(restore.items, null);
    assert.match(restore.error!, /This list is from before the restore\. Press Read Backup Again/);
  });

  // Review: a restore split into one call per file (and per part of a long file) counted calls of one file as one
  // item, and the bar's "press the same button again" contradicted the section's Read Backup Again.
  it("Stop between restore calls names each call; the bar gives counts only, the section says what to do", async () => {
    const item = (key: string, locale: string, resource: string) => ({ resource, key, locale, status: "ready", current: "x", before: "y" });
    const items = [item("a", "de", "lib/l10n/app_de.arb"), item("b", "de", "lib/l10n/app_de.arb"), item("c", "fr", "lib/l10n/app_fr.arb")];
    const data = { ...reviewData(), backups: [{ run: "r1", savedAt: AT, files: ["lib/l10n/app_de.arb", "lib/l10n/app_fr.arb"] }] };
    let applied = 0;
    const r = rig({ checks: { review: ok("review", data) }, answer: (run) => {
      if (!run.args.includes("--apply")) {
        return { json: { schema: "restore.v1", run: "r1", refused: null, items } };
      }
      applied += 1;
      return applied === 1 ? { runId: "run-1" } : { ok: false, reason: "cancel", summary: "Stopped.", runId: "run-2" };
    } });
    await controller.handle("restoreOpen", {}, r.ctx);
    // Two of three texts: one call per file (de, fr).
    await controller.handle("restoreBackup", { ids: [m.itemId(items[0]), m.itemId(items[2])], includeProtected: false }, r.ctx);
    await r.click();
    assert.equal(applied, 2);
    const [id, note] = r.notes.at(-1)!;
    assert.equal(id, "run-2");
    assert.match(note, /^Stopped\. Done: 1 of 2\. Not done: app_fr\.arb \(.+\)\.$/);
    assert.match(r.view().restore!.error!, /Press Read Backup Again/);
  });
});

describe("Add to Glossary on a reviewed text (settings UI plan 4.5)", () => {
  const ID = m.itemId({ resource: "lib/l10n/app_de.arb", key: "buttonSave", locale: "de" });

  it("runs projconf add-glossary with the typed term and the row language's translation, then says so in the row", async () => {
    const r = rig();
    await controller.handle("glossary", { id: ID, term: "Save \"all\"", translation: "Speichern" }, r.ctx);
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.runs[0].args, ["projconf", FOLDER, "change", "--op", "add-glossary",
      '--value={"term":"Save \\"all\\"","translations":{"de":"Speichern"}}', "--json"]);
    // The tool's copy only: no project write, so no approval or owner go-ahead is involved.
    assert.ok(!r.runs[0].writesProject && !r.runs[0].ownerGo && !r.runs[0].click);
    const v = r.view();
    assert.match(v.notes[ID], /Not saved to the project yet/);
    assert.ok(!v.busy.includes(ID) && !v.errors[ID]);
    assert.deepEqual(r.requested, ["projconf"]);
    assert.ok(controller.controls.some((c) => c.fn === "projconf.change" && c.label === "Add to Glossary"));
    assert.ok(controller.watches!.includes("settings") && !controller.checks.includes("settings"));
  });

  it("a refusal turns the row red with the tool's reason", async () => {
    const r = rig({ answer: () => ({ ok: false, code: 1, summary: "The value is not valid for this op." }) });
    await controller.handle("glossary", { id: ID, term: "Save", translation: "" }, r.ctx);
    assert.deepEqual(r.runs[0].args.slice(5), ['--value={"term":"Save"}', "--json"]);
    assert.equal(r.view().errors[ID], "The value is not valid for this op.");
    assert.equal(r.view().notes[ID], undefined);
  });

  it("an empty term, a two-line translation or a gone row runs nothing and says why", async () => {
    const r = rig();
    await controller.handle("glossary", { id: ID, term: " ", translation: "x" }, r.ctx);
    assert.match(r.view().errors[ID], /English term/);
    await controller.handle("glossary", { id: ID, term: "Save", translation: "a\nb" }, r.ctx);
    assert.match(r.view().errors[ID], /one short line/);
    await controller.handle("glossary", { id: "gone", term: "Save" }, r.ctx);
    assert.match(r.view().notice!.text, /no longer in the list/);
    assert.equal(r.runs.length, 0);
  });

  it("names the action from the catalog (C2) once the settings were read, plain words before", () => {
    const view = fixture("settings.ok.json");
    const r = rig({ checks: { settings: ok("settings", { view, history: null, projects: null }) } });
    assert.equal(r.view().glossary!.id, "C2");
    assert.equal(rig().view().glossary, null);
  });
});

describe("review tab: Narrow the list (levels --since, --check, --has-finding, --source-changed)", () => {
  /** A fake check context like the first describe's, answering every part with the fixtures. */
  function kindCtx(extra: Record<string, Partial<CliResult>> = {}): { ctx: CheckContext; calls: string[][] } {
    const calls: string[][] = [];
    const answers: Record<string, Partial<CliResult>> = { "redo attention": { json: fixture("redo-attention.ok.json") },
      "levels list": { json: fixture("levels-list.ok.json") },
      "levels preview": { code: 1, json: { checks: ["short_label", "garbage"], rows: [] } }, ...extra };
    const ctx: CheckContext = {
      project: { name: "my_app", folder: FOLDER }, repo: null, data: "D:\\data", python: ["py"], previous: null,
      exists: () => false, progress: () => undefined, exec: () => Promise.reject(new Error("unused")),
      cli: async (args) => {
        calls.push(args);
        return { code: 0, stdout: "", stderr: "", json: null, reason: "exit", ...(answers[`${args[0]} ${args[1]}`] || {}) };
      },
    };
    return { ctx, calls };
  }

  afterEach(() => { setFilters(FOLDER, NO_FILTERS); });

  it("builds the four flags and pins their controls", () => {
    assert.deepEqual(m.levelsListArgs("P", { ...NO_FILTERS, hasFinding: true, sourceChanged: true }),
      ["levels", "list", "P", "--format", "json", "--review-rows", "--made-by", "--has-finding", "--source-changed"]);
    assert.deepEqual(m.previewArgs("P", { ...NO_FILTERS, since: "3", check: "garbage" }),
      ["levels", "preview", "P", "--format", "json", "--since", "3", "--check", "garbage"]);
    // No choice, no flag: the lists the tab always read.
    assert.deepEqual(m.levelsListArgs("P", NO_FILTERS), m.levelsListArgs("P"));
    assert.deepEqual(m.previewArgs("P", NO_FILTERS), m.previewArgs("P"));
    for (const fn of ["levels.since", "levels.check", "levels.has_finding", "levels.source_changed"]) {
      assert.ok(controller.controls.some((c) => c.fn === fn), fn);
      assert.equal(inventoryEntry(fn)?.reach, "control", fn);
    }
  });

  it("reads the standard lists when nothing is narrowed", async () => {
    const { ctx, calls } = kindCtx();
    const data = await reviewKind.run(ctx);
    assert.equal(data.narrowed, undefined);
    assert.deepEqual(calls.filter((c) => c[0] === "levels").map((c) => c.join(" ")),
      [`levels list ${FOLDER} --format json --review-rows --made-by`, `levels preview ${FOLDER} --format json`]);
  });

  it("passes --since and --check to the preview, and reads a second list for the problem and English filters", async () => {
    setFilters(FOLDER, { since: "5", check: "garbage", hasFinding: true, sourceChanged: true });
    const { ctx, calls } = kindCtx();
    const data = await reviewKind.run(ctx);
    const levels = calls.filter((c) => c[0] === "levels").map((c) => c.join(" "));
    assert.deepEqual(levels, [`levels list ${FOLDER} --format json --review-rows --made-by`,
      `levels list ${FOLDER} --format json --review-rows --made-by --has-finding --source-changed`,
      `levels preview ${FOLDER} --format json --since 5 --check garbage`,
      // The whole list beside it, for the Translate home's count (code review fix).
      `levels preview ${FOLDER} --format json`]);
    // The whole list stays whole; the narrowed one is kept apart for the approved and locked groups.
    assert.ok(data.levels && data.narrowed);
    // The picker keeps offering the checks the preview named, plus the chosen one.
    assert.deepEqual(knownChecks(FOLDER), ["garbage", "short_label"]);
  });

  // Code review fix: the Translate home's count followed Review's --since/--check; it now has a whole list of its own.
  it("reads the newer-check list whole as well while --since or --check is on, and only then", async () => {
    setFilters(FOLDER, { ...NO_FILTERS, since: "5" });
    const whole = { checks: ["garbage"], rows: [{ project: "", resource: "l/app_de.arb", key: "a", locale: "de", level: "translated" }] };
    const narrowedRun = kindCtx({ "levels preview": { code: 1, json: whole } });
    const data = await reviewKind.run(narrowedRun.ctx);
    assert.deepEqual(narrowedRun.calls.filter((c) => c[1] === "preview").map((c) => c.join(" ")),
      [`levels preview ${FOLDER} --format json --since 5`, `levels preview ${FOLDER} --format json`]);
    assert.equal(data.stricterWhole?.length, 1);
    setFilters(FOLDER, { ...NO_FILTERS, hasFinding: true });
    const plain = kindCtx();
    const none = await reviewKind.run(plain.ctx);
    // The other filters never cut the preview, so it is read once and stricterWhole is left out.
    assert.equal(plain.calls.filter((c) => c[1] === "preview").length, 1);
    assert.equal(none.stricterWhole, undefined);
  });

  it("a hand-over with whole drops the language, every-project scope and narrowing chosen earlier", async () => {
    setFilters(FOLDER, { since: "5", check: null, hasFinding: true, sourceChanged: false });
    const r = rig({ dev: true });
    r.ctx.memory.language = "es";
    r.ctx.memory.scope = "every";
    controller.focus!({ chip: "stricter", whole: true }, r.ctx);
    assert.equal(r.ctx.memory.language, "");
    assert.equal(r.ctx.memory.scope, "this");
    assert.deepEqual(filtersOf(FOLDER), NO_FILTERS);
    assert.ok(r.requested.includes("review"));
    // Without whole (another tab's hand-over), the earlier choices stay.
    setFilters(FOLDER, { ...NO_FILTERS, since: "5" });
    controller.focus!({ chip: "stricter" }, r.ctx);
    assert.equal(filtersOf(FOLDER).since, "5");
  });

  it("lists approved and locked texts from the narrowed list only", () => {
    const whole = reviewData();
    const approved = (rows: m.ReviewCheck) => m.allRows(rows).filter((r) => r.chips.includes("approved") || r.chips.includes("locked")).length;
    const before = approved(whole);
    assert.ok(before > 0);
    // An empty narrowed list leaves no approved or locked text, and the English texts of the whole list stay.
    const none = { ...whole, narrowed: { ...whole.levels!, strings: [] } };
    assert.equal(approved(none), 0);
    assert.equal(m.unmarkedEnglishChanged(none.levels), m.unmarkedEnglishChanged(whole.levels));
  });

  it("remembers a cleaned choice, asks for the review check again, and shows it in the view", async () => {
    const r = rig();
    await controller.handle("narrow", { field: "since", value: " 7 " }, r.ctx);
    await controller.handle("narrow", { field: "check", value: "garbage" }, r.ctx);
    await controller.handle("narrow", { field: "hasFinding", value: true }, r.ctx);
    assert.deepEqual(filtersOf(FOLDER), { since: "7", check: "garbage", hasFinding: true, sourceChanged: false });
    assert.deepEqual(r.requested, ["review", "review", "review"]);
    const narrow = r.view().narrow;
    assert.equal(narrow.since, "7");
    assert.equal(narrow.on, true);
    assert.ok(narrow.checks.includes("garbage"));
    // Typed text that is not a version or a check id is dropped, never passed to the command.
    await controller.handle("narrow", { field: "since", value: "5; rm -rf" }, r.ctx);
    await controller.handle("narrow", { field: "check", value: "--apply" }, r.ctx);
    assert.deepEqual(filtersOf(FOLDER), { since: null, check: null, hasFinding: true, sourceChanged: false });
    await controller.handle("narrow", { field: "clear", value: true }, r.ctx);
    assert.deepEqual(filtersOf(FOLDER), NO_FILTERS);
    assert.equal(r.view().narrow.on, false);
  });
});

// Run Again of a redo blocked by a stopped Ollama: the same question, the same run, no stale "not running" text.
describe("review tab: Run Again of a blocked redo", () => {
  /** The facts line a redo preview's log ends with. */
  const facts = () => "page-facts: " + JSON.stringify({ project: "my_app", count: 3, models: ["qwen3:8b"], approved: true, at_risk: 0 });

  /** When the blocked run ended: before the fixtures' check, which therefore read the list after it. */
  const blockedAt = { failedAt: "2026-11-30T14:00:00.000Z" };
  /** A redo of the old-generator texts, confirmed and blocked by a stopped Ollama. */
  async function blockedRedo() {
    let down = true;
    const r = rig({ answer: (s) => (s.ownerGo && down
      ? { ok: false, code: 1, summary: "Ollama is not running.", cause: { code: "ollama_not_running" } as RunOutcome["cause"] } : {}) });
    files.texts.set("D:\\logs\\run.log", facts());
    await controller.handle("redo", { chip: "old_engine", ids: [], model: "qwen3:8b" }, r.ctx);
    await r.click();
    return { r, up: () => { down = false; } };
  }
  type Redo = { ids: string[]; before: Record<string, string> };

  it("declares the confirmation, marks no row, and asking again previews and asks; the run starts on its click", async () => {
    const { r, up } = await blockedRedo();
    const blocked = r.runs[1];
    assert.equal((blocked as { repeat?: unknown }).repeat, "confirm");
    assert.ok(!JSON.stringify(r.view()).includes("Ollama is not running"), "the run bar alone says it");
    const asked = r.confirms.length;
    const runs = r.runs.length;
    await controller.repeat!(r.confirms[0], r.ctx, blockedAt);
    // One read-only preview that keeps the offer; no model run.
    assert.equal(r.runs.length, runs + 1);
    assert.equal(r.runs[runs].ownerGo, undefined);
    assert.equal((r.runs[runs] as { keepOffer?: boolean }).keepOffer, true);
    assert.equal(r.confirms.length, asked + 1);
    assert.deepEqual(r.confirms[asked].data, r.confirms[0].data);
    up();
    await r.click();
    // The selection file has a new name each time; everything else is the same run.
    const same = (args: string[]) => args.filter((a) => !a.endsWith("select.json"));
    assert.deepEqual(same(r.runs[runs + 1].args), same(blocked.args));
    assert.equal(r.runs[runs + 1].ownerGo, true);
  });

  it("after a partial run asks only about the texts still left, with the preview's new count", async () => {
    const { r } = await blockedRedo();
    const first = r.confirms[0].data as Redo;
    assert.ok(first.ids.length > 1);
    // The blocked run redid the first text before Ollama stopped: it now has another value and a journal entry.
    const data = reviewData();
    const done = data.attention.items.find((i) => m.itemId(i) === first.ids[0])!;
    done.value = "new value";
    done.entry = 99;
    r.checks.review = ok("review", data);
    files.texts.set("D:\\logs\\run.log", "page-facts: " + JSON.stringify({ project: "my_app", count: first.ids.length - 1,
      models: ["qwen3:8b"], approved: true, at_risk: 0 }));
    await controller.repeat!(r.confirms[0], r.ctx, blockedAt);
    const again = r.confirms[r.confirms.length - 1];
    assert.deepEqual((again.data as Redo).ids, first.ids.slice(1));
    assert.ok(again.text.includes(String(first.ids.length - 1)), again.text);
    const select = [...files.temp.values()].pop()!;
    assert.equal((JSON.parse(select) as unknown[]).length, first.ids.length - 1);
  });

  it("waits for a list read after the run", async () => {
    const { r } = await blockedRedo();
    const asked = r.confirms.length;
    const answer = await controller.repeat!(r.confirms[0], r.ctx, { failedAt: "2026-11-30T15:00:00.000Z" });
    assert.equal(answer, undefined);
    assert.equal(r.confirms.length, asked);
    assert.ok(r.requested.includes("review"));
    assert.ok(JSON.stringify(r.view()).includes("Press Run Again"));
  });

  it("asks nothing, and ends the offer, once none of the chosen texts is left", async () => {
    const r = rig();
    const answer = await controller.repeat!({ text: "t", action: "a",
      data: { op: "redo", ids: ["gone"], model: "", narrow: {}, count: 1, before: {} } }, r.ctx, blockedAt);
    assert.equal(answer, "spent");
    assert.equal(r.confirms.length, 0);
    assert.ok(JSON.stringify(r.view()).includes("Nothing left to redo"));
  });
});

describe("Review: an out-of-date button", () => {
  it("a confirm with no question behind it says nothing changed", async () => {
    const r = rig();
    await controller.confirm!("gone", r.ctx);
    assert.match(r.view().notice!.text, /^Nothing was changed: that button was out of date/);
  });
});
