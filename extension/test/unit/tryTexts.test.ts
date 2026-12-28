/*
 * "Try {count} Texts" on Translate and Models (src/screens/tabs/tryTexts.ts, dashboard/js/screens/tryTexts.js).
 *
 * What is pinned: one click runs `try` with the owner go-ahead and asks to write nothing; both tabs run the same
 * job and show the same result; a stopped run's partial document still shows; the next step of each row; the card
 * draws the verdicts, "No rating" and the texts behind a closed section.
 *
 * Isolation (repo rule 2): every run is a fake that records its arguments; only repository files are read.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { beforeEach, describe, it } from "node:test";

import { CheckResult } from "../../src/checks/types";
import { isModelRun, projectOfArgs, RunOutcome } from "../../src/screens/runService";
import { ConfirmRequest, TabContext, TabController } from "../../src/screens/tab";
import { controller as translate } from "../../src/screens/tabs/translate";
import { benchmarkController } from "../../src/screens/tabs/benchmark";
import { resetTry, tryView } from "../../src/screens/tabs/tryTexts";
import { blueButtons, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, EXTENSION, FIXTURES, t } from "./helpers";

const FOLDER = path.resolve(path.sep, "src", "my_app");

/** One language row of a try-texts.v1 document. */
const row = (locale: string, verdict: string, extra: Record<string, unknown> = {}) => ({
  locale, name: locale.toUpperCase(), verdict, reason: null, detail: null, passed: verdict === "works" ? 5 : 0,
  tried: verdict === "not_tested" ? 0 : 5, model: "m:9b", rating: null, items: [], ...extra
});

const doc = (languages: unknown[], extra: Record<string, unknown> = {}) =>
  ({ schema: "try-texts.v1", project: "my_app", at: "2026-12-22T14:03:00Z", languages, ...extra });

/** A context with an open registered project of three languages; runs answer with `outcomes` in turn. */
function harness(controller: TabController, outcomes: Partial<RunOutcome>[] = [], translation = true) {
  const runs: { args: string[]; ownerGo?: boolean; writesProject?: boolean }[] = [];
  const asked: ConfirmRequest[] = [];
  const opened: unknown[] = [];
  let pending: unknown = null;
  let clicked = false;
  const at = "2026-12-22T10:00:00Z";
  const results: Record<string, unknown> = {
    project: {
      project: { name: "my_app", folder: FOLDER, kind: "flutter", registered: true },
      languages: [{ locale: "de", name: "German" }, { locale: "el", name: "Greek" }, { locale: "fr", name: "French" }]
    },
    review: { approval: { approved: false, name: "my_app" }, exportFolder: path.join(FOLDER, "exports") },
  };
  const ctx: TabContext = {
    t, tab: "benchmark", project: { name: "my_app", folder: FOLDER }, dev: false, translation, option: () => false,
    check: <T>(kind: string) => (kind in results ? ({ kind, at, ok: true, data: results[kind], lastGood: null } as unknown as CheckResult<T>) : null),
    requestCheck: () => undefined,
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
  return {
    ctx, runs, asked, opened, controller,
    op: (name: string, args: unknown = null) => controller.handle(name, args, ctx),
    confirm: async () => { pending = asked[asked.length - 1].data; clicked = true; await controller.confirm!("c1", ctx); clicked = false; },
    view: () => tryView(ctx) as Record<string, any> | null, // eslint-disable-line @typescript-eslint/no-explicit-any
  };
}

const models = () => benchmarkController({ folders: () => [], files: () => [], read: () => null, exists: () => false }, () => new Date(2026, 11, 22));

beforeEach(() => resetTry());

describe("Try {count} Texts: the click", () => {
  for (const [name, controller] of [["Translate", translate], ["Models", models()]] as const) {
    it(`on ${name} runs one try with the go-ahead, writes nothing and needs no approval`, async () => {
      const h = harness(controller, [{ json: doc([row("de", "works")]) }]);
      assert.equal(h.view()!.count, 15, "5 texts in each of 3 languages");
      await h.op("tryRun");
      assert.equal(h.runs.length, 0, "the click is what runs");
      assert.equal(h.asked[0].direct, true);
      await h.confirm();
      assert.deepEqual(h.runs.map((r) => r.args), [["try", "my_app", "--per-language", "5", "--json", "--partial"]]);
      assert.equal(h.runs[0].ownerGo, true);
      assert.ok(!h.runs[0].writesProject);
      assert.equal(controller.anchor!("tryRun", null, h.ctx), "try");
      assert.equal(h.view()!.result.allWork, true);
    });
  }

  it("offers 20 texts, ignores any other size, and is absent with translation runs off", async () => {
    const h = harness(translate);
    await h.op("trySize", { size: 20 });
    await h.op("trySize", { size: 500 });
    assert.equal(h.view()!.count, 60);
    assert.equal(harness(translate, [], false).view(), null);
  });

  it("is a model run of the open project", () => {
    const args = ["try", "my_app", "--per-language", "5", "--json"];
    assert.ok(isModelRun({ script: "translate", args }));
    assert.equal(projectOfArgs("trial", args), "my_app");
  });
});

describe("Try {count} Texts: the result", () => {
  it("gives each row one next step and both tabs the same result", async () => {
    const rows = [row("de", "works"), row("el", "not_tested", { reason: "not_downloaded" }), row("fr", "does_not_work", { reason: "error" })];
    const h = harness(translate, [{ ok: false, json: doc(rows) }]);
    await h.op("tryRun");
    await h.confirm();
    assert.deepEqual(harness(models()).view()!.result.rows.map((r: { next: string }) => r.next), ["forward", "models", "again"]);
    // A missing model opens Models with that language; on Models it chooses the project's texts in it.
    await h.op("tryNext", { locale: "el", step: "models" });
    assert.deepEqual(h.opened, [["benchmark", { language: "el" }]]);
  });

  it("a stopped server or run leaves no per-row button, and a partial document still shows", async () => {
    const h = harness(translate, [{
      ok: false, reason: "cancel", json: doc([row("de", "works"),
      row("el", "not_tested", { reason: "stopped" }), row("fr", "not_tested", { reason: "server_down" })], { final: false })
    }]);
    await h.op("tryRun");
    await h.confirm();
    assert.deepEqual(h.view()!.result.rows.map((r: { next: string }) => r.next), ["forward", "none", "none"]);
  });

  it("a stopped run's partial document keeps the texts of the finished languages", async () => {
    const items = [{ key: "save", english: "Save", value: "Speichern", passed: true }];
    const h = harness(translate, [{
      ok: false, reason: "cancel", json: doc([row("de", "works", { items }),
      row("el", "not_tested", { reason: "stopped" })], { final: false })
    }]);
    await h.op("tryRun");
    await h.confirm();
    assert.deepEqual(h.view()!.result.rows[0].items, [{ english: "Save", value: "Speichern", passed: true }]);
    assert.equal(h.view()!.result.textsOmitted, false);
  });

  it("the result's meaning link opens Problems and runs nothing", async () => {
    const h = harness(translate);
    await h.op("tryMeaning");
    assert.deepEqual(h.opened, [["problems", undefined]]);
    assert.equal(h.runs.length, 0);
    assert.equal(h.controller.anchor!("tryMeaning", null, h.ctx), "try");
  });

  it("a refused start keeps the earlier result, and a retry replaces that language alone", async () => {
    const h = harness(translate, [{ json: doc([row("de", "works"), row("fr", "not_tested", { reason: "timed_out" })]) },
    { ok: false, reason: "busy" }, { json: doc([row("fr", "works")]) }]);
    await h.op("tryRun");
    await h.confirm();
    await h.op("tryRun");
    await h.confirm();
    assert.equal(h.view()!.result.total, 2);
    await h.op("tryAgain", { locale: "fr" });
    await h.confirm();
    assert.deepEqual(h.runs[2].args, ["try", "my_app", "--per-language", "5", "--locale", "fr", "--json", "--partial"]);
    assert.deepEqual(h.view()!.result.rows.map((r: { verdict: string }) => r.verdict), ["works", "works"]);
  });
});

/** One screen booted with one state. */
function show(tab: "benchmark" | "translate", state: Record<string, unknown>) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const d = win.document;
  d.documentElement.setAttribute("lang", "en");
  const screen = d.createElement("div");
  screen.setAttribute("id", "screen");
  d.body.appendChild(screen);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({
    postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => undefined, setState: () => undefined
  });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const strings = Object.assign({}, ...["kit", "benchmark", "translate", "overview", "problems", "engines", "try"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  const send = (msg: unknown) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({
    type: "init", section: tab === "benchmark" ? "setup" : "run", tabs: [{ id: tab, label: tab, count: null }], active: tab,
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings
  });
  send({ type: "tab", tab, state, version: 1 });
  return { screen, posted, send };
}

const VIEW = {
  size: 5, sizes: [5, 20], languages: 2, count: 10, result: {
    at: "2026-12-22T14:03:00Z", textsOmitted: false,
    allWork: false, works: 1, total: 2, rows: [
      { ...row("de", "works", { rating: 8, items: [{ english: "Save", value: "Speichern", passed: true }] }), next: "forward" },
      { ...row("el", "problems", { passed: 3 }), next: "models" }]
  }
};

describe("Try {count} Texts: the card", () => {
  const fixtures = {
    benchmark: path.join(EXTENSION, "test", "fixtures", "states", "benchmark", "success"),
    translate: path.join(FIXTURES, "screens", "translate", "ready"),
  };

  for (const tab of ["benchmark", "translate"] as const) {
    it(`draws on ${tab}: verdicts, ratings, closed texts, one click`, () => {
      const state = JSON.parse(fs.readFileSync(path.join(fixtures[tab], "tabs", `${tab}.json`), "utf8"));
      const s = show(tab, { ...state, tryTexts: VIEW });
      const text = s.screen.textContent;
      for (const words of ["Try 10 Texts", "Nothing is saved to the project.", "Meaning is not judged.",
        "Translation works for 1 of 2 languages.", "Works with problems", "Check Meaning in Problems", "3 of 5 passed the checks", "Rating 8 of 10", "No rating"]) {
        assert.ok(text.includes(words), words);
      }
      assert.ok(!/try\.[a-z_]+\.[a-z_]/.test(text), "no string id on screen");
      const folds = s.screen.findAll((e) => e.tagName === "details" && e.dataset.fold === "try.texts.de");
      assert.equal(folds.length, 1);
      assert.ok(!folds[0].hasAttribute("open"));
      assert.ok(blueButtons(s.screen).length <= 1);
      s.screen.findAll((e) => e.tagName === "button" && e.textContent === "Try 10 Texts")[0].click();
      assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab, op: "tryRun", args: null });
    });
  }

  it("a language cut off by a stop says what to do about it", () => {
    const state = JSON.parse(fs.readFileSync(path.join(fixtures.translate, "tabs", "translate.json"), "utf8"));
    const cut = { ...VIEW, result: { ...VIEW.result, rows: [{ ...row("de", "problems", { reason: "stopped" }), next: "none" }] } };
    const s = show("translate", { ...state, tryTexts: cut });
    assert.ok(s.screen.textContent.includes("Stopped before this language finished. Press the Try button above to run it again."));
  });

  it("stays on Models when the comparison data could not be read", () => {
    const s = show("benchmark", { status: "failed", failure: { line: "Broken.", log: null, logRef: null, cause: null }, tryTexts: VIEW });
    assert.ok(s.screen.textContent.includes("Try 10 Texts"));
    assert.ok(s.screen.textContent.includes("Broken."));
    const reading = show("benchmark", { status: "first", tryTexts: VIEW });
    assert.ok(reading.screen.textContent.includes("Try 10 Texts"));
  });

  it("a run holds the card's run controls on Translate without redrawing it, and frees them after", () => {
    const state = JSON.parse(fs.readFileSync(path.join(fixtures.translate, "tabs", "translate.json"), "utf8"));
    const frame = JSON.parse(fs.readFileSync(path.join(fixtures.translate, "frame.json"), "utf8"));
    const s = show("translate", { ...state, tryTexts: VIEW });
    const tryButton = () => s.screen.findAll((e) => e.tagName === "button" && e.textContent === "Try 10 Texts")[0];
    assert.ok(tryButton(), "try button rendered before run");
    const run = { id: "r1", tab: "translate", label: "Trying", phase: "running", startedAt: "2026-12-22T14:00:00Z" };
    s.send({ type: "frame", frame: { ...frame, tabs: [], run } });
    assert.equal(tryButton().disabled, true);
    s.send({ type: "frame", frame: { ...frame, tabs: [], run: null } });
    assert.equal(tryButton().disabled, false);
  });
});
