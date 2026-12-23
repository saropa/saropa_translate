/*
 * This PC > Models, the two comparisons beside the sample one (src/screens/tabs/benchmarkTrial.ts).
 *
 * What is pinned: Compare with "This project's texts" is a preview (run --preview), one per ticked model, that
 * writes nothing; only a result's "Use These {n} Translations" writes, with a backup whose run the shared Undo
 * restores; "Compare with" the model in use runs only from its question's click; Engine's upgrade card hands its model over.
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
/** The open project's folder, a full path on this OS: the approval line tells "inside the project" by OS path rules. */
const FOLDER = path.resolve(path.sep, "src", "my_app");

/** One model row of the engine status, as much as the screen reads. */
const row = (tag: string, version: string, extra: Record<string, unknown> = {}) =>
  ({ tag, version, installed: true, is_default: false, too_big: false, ...extra });

/** Engine status data: the one in use (OLD) and NEW installed, a too-big model, and the trials kept by the tool. */
function engines(trials: Record<string, unknown> = {}, defaultState = "current") {
  return { cli: { trial_locales: ["de", "ja"], models: [row(OLD, "Qwen 3, 8B", { is_default: true }), row(NEW, "Qwen 3.5, 9B"), row("big:70b", "Big, 70B", { too_big: true })],
    default: { tag: OLD, state: defaultState, row: { version: "Qwen 3, 8B" } }, trials } };
}

/** The preview document a run --preview --json prints (run-preview.v1). */
const previewDoc = (id: string) => ({ schema: "run-preview.v1", project: "my_app", preview: id, counts: { ok: 1, held: 1 }, stopped: null,
  items: [{ key: "save", locale: "de", english: "Save", value: "Speichern", status: "ok", reason: null },
    { key: "open", locale: "de", english: "Open {0}", value: null, status: "held", reason: "findings" }] });

/** A context with the engine status, an open registered project and its approval; runs answer with `outcomes` in turn. */
function harness(options: { engines?: unknown; approved?: boolean; project?: boolean; outcomes?: Partial<RunOutcome>[] } = {}) {
  const runs: { args: string[]; ownerGo?: boolean; writesProject?: boolean; writesLocales?: unknown }[] = [];
  const asked: ConfirmRequest[] = [];
  const checks: string[] = [];
  const outcomes = [...(options.outcomes || [])];
  let pending: unknown = null;
  let clicked = false;
  const at = "2026-12-04T10:00:00Z";
  const plan = { counts: { A: 40, R: 40 }, tags: { A: NEW, R: OLD }, languages: ["de"] };
  const bench: BenchData = { root: path.join(path.sep, "b"), plans: { small: plan, full: plan }, plansAt: 0, plansFor: "repo", sets: [], runs: [] };
  const results: Record<string, unknown> = {
    bench, engines: options.engines || engines(),
    project: { project: { name: "my_app", folder: FOLDER, kind: "flutter", registered: true },
      languages: [{ locale: "de", name: "German" }, { locale: "fr", name: "French" }] },
    review: { approval: { approved: options.approved !== false, name: "my_app" }, exportFolder: path.join(FOLDER, "exports") },
  };
  const ctx: TabContext = {
    t, tab: "benchmark", project: options.project === false ? null : { name: "my_app", folder: FOLDER }, dev: false,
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
    memory: {},
  };
  const files: BenchFiles = { folders: () => [], files: () => [], read: () => null, exists: () => false };
  const controller = benchmarkController(files, () => new Date(2026, 11, 4, 10, 0, 0));
  const state = () => controller.state(ctx) as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const op = (name: string, args: unknown = null) => controller.handle(name, args, ctx);
  /** The click on the newest question. */
  const confirm = async () => { pending = asked[asked.length - 1].data; clicked = true; await controller.confirm!("c1", ctx); clicked = false; };
  return {
    ctx, runs, asked, checks, controller, state, op, confirm,
    /** Pick the project's texts, press Compare and confirm. */
    compareProject: async () => { await op("textsFrom", { value: "project" }); await op("compare"); await confirm(); },
    /** A one-click token's click (the Undo button). */
    oneClick: async (data: unknown) => { pending = data; clicked = true; await controller.confirm!("t1", ctx); clicked = false; },
  };
}

/** The llama.cpp model's status: *next* "ready" once llama.cpp and its files are on this PC. */
const LLAMA = "qwen4-35b-a3b@llama.cpp";
const llama = (next: string, inUse = false) => ({ model: LLAMA, name: "Qwen4-35B-A3B", next, quants: [], in_use: inUse });

describe("Compare Models: this project's texts", () => {
  it("Compare asks first, then previews the first 20 texts with each ticked model and writes nothing", async () => {
    const h = harness({ outcomes: [{ json: previewDoc("preview-a") }, { json: previewDoc("preview-r") }] });
    await h.op("textsFrom", { value: "project" });
    await h.op("language", { value: "de" });
    await h.op("compare");
    assert.equal(h.runs.length, 0, "asking runs nothing");
    assert.match(h.asked[0].text, /first 20 German texts.*nothing is written to the project until you use the translations/);
    await h.confirm();
    assert.deepEqual(h.runs.map((r) => r.args), [
      ["run", "my_app", "--preview", "--limit", "20", "--model", NEW, "--locale", "de", "--json"],
      ["run", "my_app", "--preview", "--limit", "20", "--model", OLD, "--locale", "de", "--json"],
    ]);
    assert.ok(h.runs.every((r) => r.ownerGo && !r.writesProject), "a preview is not a project write");
    const previews = h.state().previews;
    assert.deepEqual(previews.map((p: Record<string, unknown>) => [p.card, p.id, p.ok, p.held, p.canAccept]),
      [["trial-A", "preview-a", 1, 1, true], ["trial-R", "preview-r", 1, 1, true]]);
    // The one in use says so; the other offers to be used.
    assert.deepEqual(previews.map((p: { use: string | null; inUse: boolean }) => [p.use, p.inUse]), [[NEW, false], [null, true]]);
  });

  it("with All languages previews a few texts of each language, with one run per ticked model", async () => {
    const h = harness({ outcomes: [{ json: previewDoc("preview-a") }, { json: previewDoc("preview-r") }] });
    await h.compareProject();
    assert.match(h.asked[0].text, /first 5 texts of each language/);
    assert.deepEqual(h.runs.map((r) => r.args), [
      ["run", "my_app", "--preview", "--per-language", "5", "--model", NEW, "--json"],
      ["run", "my_app", "--preview", "--per-language", "5", "--model", OLD, "--json"],
    ]);
  });

  it("offers the project's own languages and passes the chosen one", async () => {
    const h = harness();
    await h.op("textsFrom", { value: "project" });
    // All languages is first and is the default; the sample texts keep their own single language.
    assert.deepEqual(h.state().languages.values.map((l: { code: string }) => l.code), ["all", "de", "fr"]);
    assert.equal(h.state().languages.chosen, "all");
    await h.op("language", { value: "fr" });
    await h.op("compare");
    await h.confirm();
    assert.ok(h.runs[0].args.join(" ").includes("--locale fr"));
  });

  it("Use These Translations writes that model's preview on one click and offers the Undo of its run", async () => {
    const accepted = { schema: "run-accept.v1", counts: { written: 1, unchanged: 0, refused: 0, stale: 0 }, backup_run: "run-9" };
    const h = harness({ outcomes: [{ json: previewDoc("preview-a") }, { json: previewDoc("preview-r") }, { json: accepted },
      { json: { schema: "restore.v1" } }] });
    await h.compareProject();
    // The screen's id must be one that is shown.
    await h.op("trialAccept", { preview: "preview-other" });
    assert.equal(h.runs.length, 2);
    assert.equal(h.controller.anchor!("trialAccept", { preview: "preview-a" }, h.ctx), "trial-A");
    await h.op("trialAccept", { preview: "preview-a" });
    assert.deepEqual(h.runs[2].args, ["run", "my_app", "--accept-preview", "preview-a", "--json"]);
    assert.deepEqual([h.runs[2].writesProject, h.runs[2].writesLocales], [true, ["de"]]);
    const [used, other] = h.state().previews;
    assert.deepEqual([used.used, used.canAccept, used.rows.length], [true, false, 0], "accepted once");
    assert.deepEqual([other.canAccept, other.undoFirst], [false, used.name], "held until the written ones are undone");
    await h.op("trialAccept", { preview: "preview-r" });
    assert.equal(h.runs.length, 3, "a held result writes nothing");
    assert.equal(used.undo.token, `token:${undoKey("trial-A")}`);
    assert.equal(h.controller.anchor!("oneClick", undoKey("trial-A"), h.ctx), "trial-A");
    await h.oneClick({ kind: "undo", card: "trial-A", run: "run-9" });
    assert.deepEqual(h.runs[3].args, ["restore", "my_app", "--run", "run-9", "--apply", "--json"]);
    assert.deepEqual([h.state().previews[1].canAccept, h.state().previews[1].undoFirst], [true, null], "free again after Undo");
  });

  it("an accept that writes nothing keeps that result and its button", async () => {
    const nothing = { schema: "run-accept.v1", counts: { written: 0, unchanged: 0, refused: 0, stale: 1 }, backup_run: null };
    const h = harness({ outcomes: [{ json: previewDoc("preview-a") }, { json: previewDoc("preview-r") }, { json: nothing }] });
    await h.compareProject();
    await h.op("trialAccept", { preview: "preview-a" });
    const [p] = h.state().previews;
    assert.deepEqual([p.used, p.id, p.canAccept, p.rows.length], [false, "preview-a", true, 2]);
    assert.equal(h.state().note.key, "benchmark.trial.note.skipped");
  });

  /** What run --preview prints when it stopped before the first answer. */
  const empty = { ...previewDoc("x"), preview: null, counts: { ok: 0, held: 0 }, items: [], stopped: "stopped" };

  it("a model that fails before its first answer stays visible, and the next model still runs", async () => {
    const h = harness({ outcomes: [{ ok: false, code: 1, summary: "The model did not load.", json: empty },
      { json: previewDoc("preview-r") }] });
    await h.compareProject();
    assert.equal(h.runs.length, 2);
    const [first, second] = h.state().previews;
    assert.equal(first.failed.reason, "The model did not load.");
    assert.deepEqual([first.canAccept, first.use], [false, null]);
    assert.equal(second.id, "preview-r");
    assert.equal(h.state().note, null, "never reported as nothing left to translate");
  });

  it("a stop before the first answer ends the comparison without saying there is nothing to translate", async () => {
    const h = harness({ outcomes: [{ ok: false, code: 1, reason: "cancel", summary: "Stopped.", json: empty }] });
    await h.compareProject();
    assert.equal(h.runs.length, 1);
    assert.equal(h.state().note, null);
  });

  it("a finished run with no texts says there is nothing left to translate", async () => {
    const h = harness({ outcomes: [{ json: { ...empty, stopped: null } }] });
    await h.compareProject();
    assert.equal(h.runs.length, 1);
    assert.equal(h.state().note.key, "benchmark.trial.note.nothing_to_preview");
  });

  it("without the project's approval a result offers no write, only the line naming Setup > Languages", async () => {
    const h = harness({ approved: false, outcomes: [{ json: previewDoc("preview-a") }, { json: previewDoc("preview-r") }] });
    await h.compareProject();
    const [p] = h.state().previews;
    assert.equal(p.canAccept, false);
    assert.match(p.approval.text, /Setup > Languages/);
    await h.op("trialAccept", { preview: "preview-a" });
    assert.equal(h.runs.length, 2, "nothing is written");
  });

  it("with no project open the project's texts are not offered: the choice falls back to the sample texts", async () => {
    const h = harness({ project: false });
    await h.op("textsFrom", { value: "project" });
    // The screen's request is ignored: there is no project to name, so nothing is held and nothing asks about a project.
    assert.equal(h.state().textsFrom, "sample");
    assert.equal(h.state().project, null);
    assert.notEqual(h.state().why, "no_project");
    await h.op("compare");
    assert.ok(!h.asked.some((a) => /German texts/.test(a.text)), "no project question");
  });

  it("names the open project so the screen can label its texts", () => {
    assert.equal(harness().state().project, "my_app");
  });
});

describe("Compare Models: compare with the model in use", () => {
  it("offers the downloaded models that fit, except the one in use", () => {
    const v = harness().state().quick;
    assert.deepEqual(v.models.map((m: { tag: string }) => m.tag), [NEW]);
    assert.equal(v.chosen, NEW);
  });

  it("offers 20, 50 or 100 texts and the standard languages, and sends what was changed", async () => {
    const h = harness();
    assert.deepEqual([h.state().quick.sizes, h.state().quick.size, h.state().quick.languages.chosen], [[20, 50, 100], 20, ["de", "ja"]]);
    await h.op("trialSize", { value: "50" });
    await h.op("trialSize", { value: "7" });
    await h.op("trialLocale", { value: "ja", on: false });
    await h.op("trialLocale", { value: "fr", on: true });
    await h.op("trialRun");
    assert.match(h.asked[0].text, /with Qwen 3, 8B on 50 texts/);
    await h.confirm();
    assert.deepEqual(h.runs[0].args,
      ["engines", "trial", "--new", NEW, "--size", "50", "--locale", "de", "--locale", "fr", "--format", "json"]);
  });

  it("counts no more texts in one language than the sample set holds", async () => {
    const h = harness({ engines: { cli: { ...engines().cli, trial_rows: 60 } } });
    await h.op("trialSize", { value: "100" });
    await h.op("trialLocale", { value: "ja", on: false });
    await h.op("trialRun");
    assert.match(h.asked[0].text, /with Qwen 3, 8B on 60 texts/);
    await h.confirm();
    assert.match((h.runs[0] as unknown as { label: string }).label, /on 60 texts/);
  });

  it("with every language unticked it holds the button and asks nothing", async () => {
    const h = harness();
    await h.op("trialLocale", { value: "de", on: false });
    await h.op("trialLocale", { value: "ja", on: false });
    assert.equal(h.state().quick.noLanguage, true);
    await h.op("trialRun");
    assert.equal(h.asked.length, 0);
  });

  it("asks first; only its click runs engines trial with the owner go-ahead", async () => {
    const h = harness();
    await h.op("trialRun");
    assert.equal(h.runs.length, 0, "asking runs nothing");
    assert.match(h.asked[0].text, /nothing is saved to any project/);
    await h.confirm();
    assert.deepEqual(h.runs[0].args, ["engines", "trial", "--new", NEW, "--size", "20", "--format", "json"]);
    assert.equal(h.runs[0].ownerGo, true);
    assert.ok(h.checks.includes("engines"), "the kept result is read again");
    assert.equal(h.controller.anchor!("trialRun", null, h.ctx), "quick");
  });

  it("shows the kept result and offers Use This Model for the tried model", async () => {
    const h = harness({ engines: engines({ [NEW]: { new: { tag: NEW, passed: 19, total: 20 }, old: { tag: OLD, passed: 17, total: 20 } } }) });
    assert.deepEqual(h.state().quick.result, { newPassed: 19, oldPassed: 17, total: 20 });
    assert.equal(h.state().quick.use, NEW);
    await h.op("useDefault", { tag: NEW, at: "quick" });
    assert.deepEqual(h.runs[0].args, ["engines", "make-default", NEW, "--format", "json"]);
    assert.equal(h.state().note.card, "quick");
  });

  it("Use This Model works for a tried model the comparison does not list", async () => {
    const e = engines();
    e.cli.models.push(row("other:7b", "Other, 7B"));
    const h = harness({ engines: e });
    await h.op("useDefault", { tag: "other:7b", at: "quick" });
    assert.deepEqual(h.runs.map((r) => r.args), [["engines", "make-default", "other:7b", "--format", "json"]]);
    assert.deepEqual(h.state().note.params, { model: "Other, 7B" });
  });

  it("with a llama.cpp model in use, Use This Model also clears it so the new default counts", async () => {
    const h = harness({ engines: { ...engines(), llamacpp: llama("ready", true) } });
    await h.op("useDefault", { tag: NEW, at: "quick" });
    assert.deepEqual(h.runs.map((r) => r.args), [["engines", "make-default", NEW, "--format", "json"],
      ["settings", "set", "shared", "shared.engine.model", "null"]]);
    assert.equal(h.state().note.key, "benchmark.note.default");
  });

  it("a failed make-default leaves the llama.cpp model in use", async () => {
    const h = harness({ engines: { ...engines(), llamacpp: llama("ready", true) }, outcomes: [{ ok: false, code: 1 }] });
    await h.op("useDefault", { tag: NEW, at: "quick" });
    assert.equal(h.runs.length, 1);
    assert.equal(h.state().note, null);
  });

  it("a failed trial whose model in use is not on this PC says so, with the button that opens Engine", async () => {
    const h = harness({ engines: engines({}, "not_installed"), outcomes: [{ ok: false, code: 1, summary: "stopped" }] });
    await h.op("trialRun");
    await h.confirm();
    assert.deepEqual([h.state().note.key, h.state().note.fix, h.state().note.card],
      ["benchmark.trial.note.no_default", "engines", "quick"]);
  });

  it("a llama.cpp model in use is named as the old model", async () => {
    const h = harness({ engines: { ...engines(), llamacpp: llama("ready", true) } });
    await h.op("trialRun");
    await h.confirm();
    assert.deepEqual(h.runs[0].args.slice(0, 4), ["engines", "trial", "--old", LLAMA]);
  });

  it("tries the llama.cpp model while other apps hold memory: only a size too big for this PC stops it", async () => {
    const busy = { ...llama("ready"), ram: { free_gb: 6 }, quants: [{ chosen: true, fits: true, fits_now: false, need_now_gb: 18.3 }] };
    const h = harness({ engines: { ...engines(), llamacpp: busy } });
    h.controller.focus!({ trial: LLAMA }, h.ctx);
    assert.equal(h.state().quick.memory, null);
  });

  it("says before any click that the llama.cpp model is too big for this PC's memory, and asks nothing", async () => {
    const short = { ...llama("ready"), ram: { free_gb: 2.1 }, quants: [{ chosen: true, fits: false, fits_now: false, need_now_gb: 20.5 }] };
    const h = harness({ engines: { ...engines(), llamacpp: short } });
    h.controller.focus!({ trial: LLAMA }, h.ctx);
    const memory = h.state().quick.memory;
    assert.deepEqual([memory.needGb, memory.freeGb], [20.5, 2.1]);
    await h.op("trialRun");
    assert.equal(h.asked.length, 0);
  });

  it("Engine's upgrade card hands its model over (focus) and the screen is asked to show Compare with", () => {
    const h = harness();
    assert.equal(h.state().openQuick, 0);
    h.controller.focus!({ trial: NEW }, h.ctx);
    assert.equal(h.state().quick.chosen, NEW);
    assert.equal(h.state().openQuick, 1);
  });

  it("a question for a model that left this PC runs nothing", async () => {
    const h = harness();
    await h.op("trialRun");
    (h.ctx.check("engines")!.data as { cli: { models: { tag: string; installed: boolean }[] } }).cli.models
      .forEach((m) => { m.installed = m.tag !== NEW; });
    await h.confirm();
    assert.equal(h.runs.length, 0);
    assert.equal(h.state().note.key, "benchmark.trial.note.changed");
  });
});

describe("Translating with", () => {
  /** Engine status whose model table choice is NEW, while the automatic default (and the comparison reference) is OLD. */
  const chosen = (extra: Record<string, unknown> = {}, hub: Record<string, unknown> = {}) => {
    const base = engines();
    return { cli: { ...base.cli, hub_runner: { engine_setting: null, selection: NEW, model: NEW, ...hub }, ...extra } };
  };

  it("names the model a run takes, not the comparison reference or the automatic default", () => {
    const using = harness({ engines: chosen(), project: false }).state().using;
    assert.deepEqual([using.tag, using.name, using.project], [NEW, "Qwen 3.5, 9B", null]);
  });

  it("says nothing is chosen when a run would be refused", () => {
    const using = harness({ engines: chosen({}, { selection: null, model: null }) }).state().using;
    assert.deepEqual([using.tag, using.name], [null, null]);
  });

  it("names the model the open project really uses when its languages have their own", () => {
    const using = harness({ engines: chosen({ locale_models: { de: OLD, fr: OLD } }) }).state().using;
    assert.deepEqual([using.project.project, using.project.tag, using.project.model], ["my_app", OLD, "Qwen 3, 8B"]);
    const some = harness({ engines: chosen({ locale_models: { fr: OLD } }) }).state().using;
    assert.deepEqual([some.project.tag, some.project.languages], [null, "French (Qwen 3, 8B)"]);
  });

  it("says no other model is downloaded only when that is true", () => {
    const none = (models: unknown[]) => (harness({ engines: chosen({ models }) }).state().quick as { none: string | null }).none;
    const used = row(OLD, "Qwen 3, 8B", { is_default: true });
    assert.equal(none([used]), "none");
    assert.equal(none([used, row("big:70b", "Big", { too_big: true })]), "too_big");
    assert.equal(none([used, row(NEW, "Qwen 3.5, 9B", { installed: null })]), "unchecked");
  });
});
