/*
 * Setup > Compare Models, the "Try a Model" card (UI plan 4.8, work item 16; src/screens/tabs/benchmarkTrial.ts).
 *
 * What is pinned: Engine's "Try {version} on 20 Texts" runs here only from its question's click, with the owner
 * go-ahead; "Try on This Project's Texts" is a preview (run --preview) that writes nothing, and only "Use These {n}
 * Translations" writes, with a backup whose run the shared Undo restores; Engine's upgrade card hands its model over.
 *
 * Isolation (repo rule 2): every run is a fake that records its arguments; nothing is started or read from disk.
 */
import * as assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import { BenchData, BenchFiles } from "../../src/checks/kinds/bench";
import { CheckResult } from "../../src/checks/types";
import { RunOutcome } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { benchmarkController } from "../../src/screens/tabs/benchmark";
import { undoKey } from "../../src/screens/undo";
import { t } from "./helpers";

const NEW = "qwen3.5:9b";
const OLD = "qwen3:8b";

/** One model row of the engine status, as much as the card reads. */
const row = (tag: string, version: string, extra: Record<string, unknown> = {}) =>
  ({ tag, version, installed: true, is_default: false, too_big: false, ...extra });

/** Engine status data: the default (OLD) and NEW installed, a too-big model, and the trials kept by the tool. */
function engines(trials: Record<string, unknown> = {}, defaultState = "current") {
  return { cli: { models: [row(OLD, "Qwen 3, 8B", { is_default: true }), row(NEW, "Qwen 3.5, 9B"), row("big:70b", "Big, 70B", { too_big: true })],
    default: { tag: OLD, state: defaultState, row: { version: "Qwen 3, 8B" } }, trials } };
}

/** The preview document a run --preview --json prints (run-preview.v1). */
const PREVIEW_DOC = { schema: "run-preview.v1", project: "my_app", preview: "preview-1", counts: { ok: 1, held: 1 }, stopped: null,
  items: [{ key: "save", locale: "de", english: "Save", value: "Speichern", status: "ok", reason: null },
    { key: "open", locale: "de", english: "Open {0}", value: null, status: "held", reason: "findings" }] };

/** A context with the engine status, an open registered project and its approval; runs answer with `outcomes` in turn. */
function harness(options: { engines?: unknown; approved?: boolean; project?: boolean; outcomes?: Partial<RunOutcome>[] } = {}) {
  const runs: { args: string[]; ownerGo?: boolean; writesProject?: boolean; writesLocales?: unknown }[] = [];
  const asked: ConfirmRequest[] = [];
  const checks: string[] = [];
  const opened: [string, unknown][] = [];
  const outcomes = [...(options.outcomes || [])];
  let pending: unknown = null;
  let clicked = false;
  const at = "2026-12-04T10:00:00Z";
  const bench: BenchData = { root: path.join(path.sep, "b"), plans: {}, plansAt: 0, plansFor: "repo", sets: [], runs: [] } as unknown as BenchData;
  const results: Record<string, unknown> = {
    bench, engines: options.engines || engines(),
    project: { project: { name: "my_app", folder: "D:\\src\\my_app", kind: "flutter", registered: true } },
    review: { approval: { approved: options.approved !== false, name: "my_app" }, exportFolder: "D:\\src\\my_app\\exports" },
  };
  const ctx: TabContext = {
    t, tab: "benchmark", project: options.project === false ? null : { name: "my_app", folder: "D:\\src\\my_app" }, dev: false,
    translation: true, option: () => false,
    check: <T>(kind: string) => (kind in results ? ({ kind, at, ok: true, data: results[kind], lastGood: null } as unknown as CheckResult<T>) : null),
    requestCheck: (kind) => { checks.push(kind); },
    run: (request) => {
      runs.push(request as typeof runs[number]);
      return Promise.resolve({ ok: true, code: 0, reason: "exit", json: null, log: null, summary: "Finished.", ...(outcomes.shift() || {}) } as RunOutcome);
    },
    askConfirm: (request) => { asked.push(request); return "c1"; },
    confirmData: () => pending,
    get clicked() { return clicked; },
    oneClick: (key) => `token:${key}`,
    ref: (file) => "ref:" + file,
    refresh: () => undefined,
    open: (tab, focus) => { opened.push([tab, focus]); },
    memory: {},
  };
  const files: BenchFiles = { folders: () => [], files: () => [], read: () => null, exists: () => false };
  const controller = benchmarkController(files, () => new Date(2026, 11, 4, 10, 0, 0));
  return {
    ctx, runs, asked, checks, opened, controller,
    trial: () => (controller.state(ctx) as { trial: Record<string, any> }).trial, // eslint-disable-line @typescript-eslint/no-explicit-any
    op: (op: string, args: unknown = null) => controller.handle(op, args, ctx),
    /** The click on the newest question. */
    confirm: async () => { pending = asked[asked.length - 1].data; clicked = true; await controller.confirm!("c1", ctx); clicked = false; },
    /** A one-click token's click (the Undo button). */
    oneClick: async (data: unknown) => { pending = data; clicked = true; await controller.confirm!("t1", ctx); clicked = false; },
  };
}

/** The llama.cpp model's status: *next* "ready" once llama.cpp and its files are on this PC. */
const LLAMA = "qwen4-35b-a3b@llama.cpp";
const llama = (next: string, inUse = false) => ({ model: LLAMA, name: "Qwen4-35B-A3B", next, quants: [], in_use: inUse });

describe("Compare Models: Try a Model with the llama.cpp model", () => {
  it("offers the llama.cpp model once it is ready, never before", () => {
    const ready = harness({ engines: { ...engines(), llamacpp: llama("ready") } }).trial();
    assert.deepEqual(ready.models.map((m: { tag: string }) => m.tag), [OLD, NEW, LLAMA]);
    const waiting = harness({ engines: { ...engines(), llamacpp: llama("download") } }).trial();
    assert.ok(!waiting.models.some((m: { tag: string }) => m.tag === LLAMA));
  });

  it("is the default when the engine's model setting names it; a trial then names it as the old model", async () => {
    const h = harness({ engines: { ...engines(), llamacpp: llama("ready", true) } });
    assert.deepEqual(h.trial().models.map((m: { tag: string; isDefault: boolean }) => [m.tag, m.isDefault]),
      [[LLAMA, true], [OLD, false], [NEW, false]]);
    await h.op("trialRun");
    await h.confirm();
    assert.deepEqual(h.runs[0].args.slice(0, 4), ["engines", "trial", "--old", LLAMA]);
  });

  it("says before any click that the model does not fit the free memory, and asks nothing", async () => {
    const short = { ...llama("ready"), ram: { free_gb: 2.1 }, quants: [{ chosen: true, fits_now: false, need_now_gb: 20.5 }] };
    const h = harness({ engines: { ...engines(), llamacpp: short } });
    h.controller.focus!({ trial: LLAMA }, h.ctx);
    const v = h.trial();
    assert.deepEqual([v.memory.needGb, v.memory.freeGb, v.memory.sample, v.memory.preview], [20.5, 2.1, true, true]);
    await h.op("trialRun");
    await h.op("trialPreview");
    assert.equal(h.asked.length, 0);
    // Another model, with an Ollama default, loads nothing from llama.cpp: nothing is held.
    h.controller.focus!({ trial: NEW }, h.ctx);
    assert.equal(h.trial().memory, null);
  });

  it("holds only the sample trial when the default is the model that does not fit", () => {
    const short = { ...llama("ready", true), ram: { free_gb: 2.1 }, quants: [{ chosen: true, fits_now: false, need_now_gb: 20.5 }] };
    const v = harness({ engines: { ...engines(), llamacpp: short } }).trial();
    assert.deepEqual([v.memory.sample, v.memory.preview], [true, false]);
  });

  it("Use as Default sets the engine's model setting, as the Engine card does", async () => {
    const h = harness({ engines: { ...engines({ [LLAMA]: { new: { tag: LLAMA, passed: 20, total: 20 }, old: { tag: OLD, passed: 17, total: 20 } } }),
      llamacpp: llama("ready") } });
    h.controller.focus!({ trial: LLAMA }, h.ctx);
    await h.op("trialDefault", { tag: LLAMA });
    assert.deepEqual(h.runs[0].args, ["settings", "set", "shared", "shared.engine.model", JSON.stringify(LLAMA)]);
  });
});

describe("Compare Models: Try a Model (UI plan 4.8)", () => {
  it("lists the installed models that fit, default first, and chooses the first other model", () => {
    const v = harness().trial();
    assert.deepEqual(v.models.map((m: { tag: string }) => m.tag), [OLD, NEW]);
    assert.equal(v.chosen, NEW);
    assert.equal(v.canTry, true);
    assert.equal(v.project, "my_app");
  });

  it("Engine's upgrade card hands its model over (focus), and a tag not on this PC is not chosen", () => {
    const h = harness();
    h.controller.focus!({ trial: OLD }, h.ctx);
    assert.equal(h.trial().chosen, OLD);
    // The default cannot be compared with itself: the sample trial is off with the reason, the preview still works.
    assert.equal(h.trial().canTry, false);
    h.controller.focus!({ trial: "gone:1b" }, h.ctx);
    assert.equal(h.trial().chosen, NEW);
  });

  it("the sample trial asks first; only its click runs engines trial with the owner go-ahead", async () => {
    const h = harness();
    await h.op("trialRun");
    assert.equal(h.runs.length, 0, "asking runs nothing");
    assert.match(h.asked[0].text, /nothing is saved to any project/);
    await h.confirm();
    assert.deepEqual(h.runs[0].args, ["engines", "trial", "--new", NEW, "--size", "20", "--format", "json"]);
    assert.equal(h.runs[0].ownerGo, true);
    assert.ok(h.checks.includes("engines"), "the kept result is read again");
    assert.equal(h.controller.anchor!("trialRun", null, h.ctx), "trial");
  });

  it("shows the kept trial result and offers Use as Default for the tried model", async () => {
    const h = harness({ engines: engines({ [NEW]: { new: { tag: NEW, passed: 19, total: 20 }, old: { tag: OLD, passed: 17, total: 20 } } }) });
    assert.deepEqual(h.trial().result, { newPassed: 19, oldPassed: 17, total: 20, at: null });
    assert.deepEqual(h.trial().useDefault, { tag: NEW, version: "Qwen 3.5, 9B" });
    await h.op("trialDefault", { tag: NEW });
    assert.deepEqual(h.runs[0].args, ["engines", "make-default", NEW, "--format", "json"]);
    assert.ok(!h.runs[0].ownerGo);
  });

  it("a failed trial whose default is not on this PC says so, with the button that opens Engine", async () => {
    const h = harness({ engines: engines({}, "not_installed"), outcomes: [{ ok: false, code: 1, summary: "stopped" }] });
    await h.op("trialRun");
    await h.confirm();
    assert.deepEqual([h.trial().note.key, h.trial().note.fix], ["benchmark.trial.note.no_default", "engines"]);
    await h.op("trialEngines");
    assert.deepEqual(h.opened, [["engines", undefined]]);
  });

  it("the project preview runs run --preview with the limit and model, writes nothing and keeps the rows", async () => {
    const h = harness({ outcomes: [{ json: PREVIEW_DOC }] });
    await h.op("trialSize", { value: 10 });
    await h.op("trialPreview");
    assert.match(h.asked[0].text, /nothing is written to the project until you use the translations/);
    await h.confirm();
    assert.deepEqual(h.runs[0].args, ["run", "my_app", "--preview", "--limit", "10", "--model", NEW, "--json"]);
    assert.equal(h.runs[0].ownerGo, true);
    assert.ok(!h.runs[0].writesProject, "a preview is not a project write");
    const p = h.trial().preview;
    assert.deepEqual([p.id, p.ok, p.held, p.canAccept], ["preview-1", 1, 1, true]);
    assert.deepEqual(p.rows.map((r: { key: string; held: boolean }) => [r.key, r.held]), [["save", false], ["open", true]]);
    // Tried on this project: the forward step to the one model setting is offered.
    assert.deepEqual(h.trial().useDefault, { tag: NEW, version: "Qwen 3.5, 9B" });
  });

  it("Use These Translations writes the kept preview on one click and offers the shared Undo of its run", async () => {
    const accepted = { schema: "run-accept.v1", counts: { written: 1, unchanged: 0, refused: 0, stale: 0 }, backup_run: "run-9" };
    const h = harness({ outcomes: [{ json: PREVIEW_DOC }, { json: accepted }, { json: { schema: "restore.v1" } }] });
    await h.op("trialPreview");
    await h.confirm();
    // The screen's id must be the one shown.
    await h.op("trialAccept", { preview: "preview-other" });
    assert.equal(h.runs.length, 1);
    await h.op("trialAccept", { preview: "preview-1" });
    assert.deepEqual(h.runs[1].args, ["run", "my_app", "--accept-preview", "preview-1", "--json"]);
    assert.deepEqual([h.runs[1].writesProject, h.runs[1].writesLocales], [true, ["de"]]);
    assert.equal(h.trial().preview, null, "accepted once: the preview is gone");
    const undo = h.trial().undo;
    assert.equal(undo.token, `token:${undoKey("trial")}`);
    assert.equal(h.controller.anchor!("oneClick", undoKey("trial"), h.ctx), "trial");
    await h.oneClick({ kind: "undo", card: "trial", run: "run-9" });
    assert.deepEqual(h.runs[2].args, ["restore", "my_app", "--run", "run-9", "--apply", "--json"]);
  });

  it("without the project's approval the preview offers no write, only the line naming Setup > Languages", async () => {
    const h = harness({ approved: false, outcomes: [{ json: PREVIEW_DOC }] });
    await h.op("trialPreview");
    await h.confirm();
    const p = h.trial().preview;
    assert.equal(p.canAccept, false);
    assert.match(p.approval.text, /Setup > Languages/);
    await h.op("trialAccept", { preview: "preview-1" });
    assert.equal(h.runs.length, 1, "nothing is written");
    await h.op("trialLanguages");
    assert.deepEqual(h.opened, [["languages", undefined]]);
  });

  it("with no project open the preview is not offered and says why", async () => {
    const h = harness({ project: false });
    assert.equal(h.trial().project, null);
    await h.op("trialPreview");
    assert.equal(h.asked.length, 0);
    assert.equal(h.trial().note.key, "benchmark.trial.note.no_project");
  });

  it("a question for a model that left this PC runs nothing", async () => {
    const h = harness();
    await h.op("trialRun");
    (h.ctx.check("engines")!.data as { cli: { models: { tag: string; installed: boolean }[] } }).cli.models
      .forEach((m) => { m.installed = m.tag !== NEW; });
    await h.confirm();
    assert.equal(h.runs.length, 0);
    assert.equal(h.trial().note.key, "benchmark.trial.note.changed");
  });
});
