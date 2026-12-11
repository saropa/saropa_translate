/*
 * Setup > Compare Models screen (dashboard/js/screens/tabs/benchmark.js) in the fake DOM, drawn from the
 * screenshot fixtures (test/fixtures/states/benchmark/<state>), so the fixtures stay valid too.
 *
 * Isolation (repo rule 2): only repository files are read; nothing is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { blueButtons, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, EXTENSION } from "./helpers";

const STATES = path.join(EXTENSION, "test", "fixtures", "states", "benchmark");

/** One fixture state's view model. */
const fixture = (name: string) => JSON.parse(fs.readFileSync(path.join(STATES, name, "tabs", "benchmark.json"), "utf8"));

/** The screen booted on the Setup section with the Compare Models tab active, then given one state. */
function show(state: Record<string, unknown>) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const screen = doc.createElement("div");
  screen.setAttribute("id", "screen");
  doc.body.appendChild(screen);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  const strings = Object.assign({}, ...["kit", "benchmark"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  win.advance(0);
  const send = (msg: unknown) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "setup", tabs: [{ id: "benchmark", label: "Compare Models", count: null }], active: "benchmark",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings });
  send({ type: "tab", tab: "benchmark", state, version: 1 });
  const buttons = (label: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === label);
  /** Primary buttons not hidden by themselves or a parent. */
  const primaries = () => blueButtons(screen);
  return { screen, posted, send, buttons, primaries };
}

describe("benchmark screen", () => {
  it("every fixture state draws, with at most one primary button and no missing string", () => {
    for (const name of fs.readdirSync(STATES)) {
      const s = show(fixture(name));
      assert.ok(s.primaries().length <= 1, name + ": " + s.primaries().length);
      assert.ok(!/benchmark\.[a-z_]+\.[A-Za-z]/.test(s.screen.textContent.replace(/\.jsonl/g, "")), name + " shows a string id");
    }
  });

  it("shows the request count beside the one primary button, which asks for a comparison", () => {
    const s = show(fixture("success"));
    assert.match(s.screen.textContent, /80 requests will be sent/);
    assert.equal(s.primaries()[0].textContent, "Run Comparison");
    s.primaries()[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "compare", args: null });
  });

  it("while the question is open its action is the only primary and the choices are locked", () => {
    const s = show({ ...fixture("success"), confirm: { id: "c1", text: "Send 80 requests?", action: "Send 80 Requests" } });
    assert.deepEqual(s.primaries().map((b) => b.textContent), ["Send 80 Requests"]);
    assert.ok(s.screen.findAll((e) => e.tagName === "input").every((e) => e.disabled));
  });

  it("with translation features off the button is off and says why", () => {
    const s = show({ ...fixture("success"), translation: false });
    assert.equal(s.buttons("Run Comparison")[0].disabled, true);
    assert.match(s.screen.textContent, /translation features turned off/);
  });

  it("gives each result a verdict word and says not tested instead of zero", () => {
    const s = show(fixture("attention"));
    const text = s.screen.textContent;
    assert.match(text, /Not passed/);
    assert.match(text, /Not complete/);
    assert.match(text, /not tested/);
    assert.match(text, /3\.7%/);
  });

  // Style guide 7.11: no warning without its fix in the same card.
  it("a ticked model that cannot run is named with why, Leave Out These Models and Open Engine, and Run waits", () => {
    const state = fixture("attention");
    // Tick the model that is not installed: only a chosen model blocks the run. The extension lists it in blocked.
    const missing = state.models.find((m: { installed: boolean | null }) => m.installed === false);
    missing.selected = true;
    state.blocked = [{ id: missing.id, name: missing.name, why: "missing", needGb: null, freeGb: null },
      { id: "Q", name: "Qwen 4", why: "memory", needGb: 18.3, freeGb: 6.1 }];
    const s = show(state);
    // Fix: the run used to start and skip the model silently; now each one is named with its reason.
    assert.match(s.screen.textContent, new RegExp(`${missing.name} is not on this PC`));
    assert.match(s.screen.textContent, /Qwen 4 needs about 18\.3 GB of free memory; 6\.1 GB is free now/);
    assert.equal(s.buttons("Run Comparison")[0].disabled, true);
    s.buttons("Leave Out These Models")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "dropBlocked", args: null });
    s.buttons("Open Engine")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "switchTab", tab: "engines" });
  });

  it("a model that is not installed and not ticked shows a neutral pill and no fix button", () => {
    const s = show(fixture("attention"));
    assert.equal(s.screen.findAll((e) => e.tagName === "button" && e.textContent.startsWith("Leave Out")).length, 0);
    const pills = s.screen.findAll((e) => e.classList.contains("kit-status") && e.textContent === "Not installed");
    assert.ok(pills.length > 0);
    assert.ok(pills.every((p) => p.classList.contains("level-neutral")));
  });

  it("an installed model short of free memory says so; ticked it is a warning, unticked it is neutral", () => {
    const state = fixture("attention");
    state.models.forEach((m: { installed: boolean | null; fitsNow?: boolean; selected: boolean }, i: number) => {
      m.installed = true; m.fitsNow = false; m.selected = i === 0; });
    const s = show(state);
    const pills = s.screen.findAll((e) => e.classList.contains("kit-status") && e.textContent === "Needs more free memory");
    assert.equal(pills.length, state.models.length);
    // Only the ticked one blocks the run, so only it is a warning (its fix is the blocked line).
    assert.equal(pills.filter((p) => p.classList.contains("level-attention")).length, 1);
  });

  it("not complete results come with their fix; unrated meaning with sheets says fill in, then offers Write Report", () => {
    const s = show(fixture("attention"));
    // The report's rating count cannot tell filled-in sheets from empty ones, so one sentence covers both.
    assert.match(s.screen.textContent, /Fill in the judging sheet, then write the report\./);
    const write = s.buttons("Write Report").filter((b) => b.dataset.key === "next-report");
    assert.equal(write.length, 1);
    write[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "report", args: null });
  });

  it("unrated meaning without judging sheets offers Make Judging Sheets", () => {
    const state = fixture("attention");
    state.result.sheets = false;
    state.result.judged = 0;
    const s = show(state);
    assert.equal(s.buttons("Make Judging Sheets").filter((b) => b.dataset.key === "next-sheets").length, 1);
  });

  it("a failed gate alone is neutral: no warning level, no fix line", () => {
    const state = fixture("attention");
    state.result.models = state.result.models.filter((m: { verdict: string }) => m.verdict === "fail");
    const s = show(state);
    assert.equal(s.screen.findAll((e) => e.classList.contains("bench-next")).length, 0);
    assert.equal(s.screen.findAll((e) => e.classList.contains("level-problem")).length, 0);
    assert.equal(s.screen.findAll((e) => e.classList.contains("level-attention") && e.classList.contains("bench-result")).length, 0);
  });

  it("translation features off is plain information, not an attention card", () => {
    const s = show({ ...fixture("success"), translation: false });
    const setup = s.screen.findAll((e) => e.classList.contains("bench-card"))[0];
    assert.ok(!setup.classList.contains("level-attention"));
    assert.match(s.screen.textContent, /translation features turned off/);
  });

  it("a neutral note draws no status mark", () => {
    const s = show({ ...fixture("success"), note: { level: "neutral", key: "benchmark.note.off" } });
    const note = s.screen.findAll((e) => e.classList.contains("bench-note"))[0];
    assert.equal(note.findAll((e) => e.classList.contains("kit-status")).length, 0);
    assert.ok(!note.classList.contains("level-attention"));
  });

  it("draws a click's line inside the card of its button", () => {
    const cardOf = (key: string) => {
      const s = show({ ...fixture("success"), note: { level: "problem", key, params: { reason: "x" } } });
      const cards = s.screen.findAll((e) => e.classList.contains("bench-card"));
      return cards.filter((c) => c.findAll((e) => e.classList.contains("bench-note")).length > 0).map((c) => c.classList.contains("bench-results"));
    };
    // The comparison's failure sits with Run Comparison; a result tool's failure with the results.
    assert.deepEqual(cardOf("benchmark.note.step_failed"), [false]);
    assert.deepEqual(cardOf("benchmark.note.tool_failed"), [true]);
  });

  it("without Python the one button opens Setup > Engine", () => {
    const s = show({ status: "unavailable", prereq: "no_python" });
    s.buttons("Open Engine")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "switchTab", tab: "engines" });
  });
});

describe("benchmark screen, Use {model} as Default (UI plan 4.8)", () => {
  it("draws one gray action under the results headline that sends the suggested tag; the tab keeps one blue button", () => {
    const state = fixture("success");
    state.result.useDefault = { tag: "index-translate:9b", name: "Index-Translate, 9B" };
    const s = show(state);
    const use = s.buttons("Use Index-Translate, 9B as Default");
    assert.equal(use.length, 1);
    // UX redesign 5.2: one blue button per tab (Run Comparison), so the card's forward step is gray.
    assert.ok(use[0].classList.contains("btn-secondary") && !use[0].classList.contains("btn-primary"));
    assert.ok(s.primaries().length <= 1);
    use[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "useDefault", args: { tag: "index-translate:9b" } });
  });

  it("says the best model is the default already instead of a button that would change nothing", () => {
    const state = fixture("success");
    state.result.isDefault = "Index-Translate, 9B";
    const s = show(state);
    assert.match(s.screen.textContent, /Index-Translate, 9B did best and is already the default model\./);
    assert.equal(s.screen.findAll((e) => e.dataset?.key === "use-default").length, 0);
  });
});

describe("benchmark screen, speed settings", () => {
  const row = (slots: number, batch: number, rate: number) => ({ setting: `slots${slots}-batch${batch}`, slots, batch, strings: 40,
    strings_per_min: rate, speedup: rate / 100, parked: 1, hard: 0, changed: 2, compared: 39, transient: 0, judged: 0, wrong: null });
  const speed = (over: object = {}) => ({
    lists: { slots: { values: ["1", "2", "4"], chosen: ["1", "2", "4"] }, batches: { values: ["1", "4"], chosen: ["1", "4"] } },
    languages: { values: ["de", "fr"], chosen: "fr" },
    picks: { size: { values: ["small", "full"], chosen: "small" }, repeats: { values: ["1", "3"], chosen: "1" } },
    ready: true, note: null, result: null, ...over,
  });
  const noIds = (text: string) => assert.ok(!/benchmark\.[a-z_]+\.[A-Za-z]/.test(text), "shows a string id");

  it("draws the choices, and the fix button of a refused slot count", () => {
    const s = show({ ...fixture("success"), speed: speed({ note: { level: "attention", key: "benchmark.speed.note.slots",
      params: { count: 270, slots: "4" }, fix: "speedOne" } }) });
    assert.match(s.screen.textContent, /OLLAMA_NUM_PARALLEL to 4/);
    assert.ok(s.primaries().length <= 1);
    s.buttons("Test One Request at a Time")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "speedOne", args: null });
    noIds(s.screen.textContent);
  });

  it("says which setting is fastest and what to do next", () => {
    const s = show({ ...fixture("success"), speed: speed({ result: { name: "n", error: null, errorLog: null, errorRef: null, sheets: false,
      sheetRef: null, reportRef: "r", locale: "fr", strings: 40, started: "2026-12-02T13:00:00", complete: true,
      best: "slots1-batch4", rows: [row(1, 1, 100), row(1, 4, 150)] } }) });
    assert.match(s.screen.textContent, /1 at once, 4 per request, 1\.5 times the speed/);
    assert.match(s.screen.textContent, /Rate the meaning/);
    assert.equal(s.buttons("Make Judging Sheets").length >= 1, true);
    noIds(s.screen.textContent);
  });
});

// UI plan 4.8 (work item 16): the "Try a Model" card (extension benchmarkTrial.ts trialView).
describe("benchmark screen: Try a Model", () => {
  /** A trial view with two models (the default first), the open project, and *over* on top. */
  const trial = (over: Record<string, unknown> = {}) => ({ translation: true,
    models: [{ tag: "qwen3:8b", version: "Qwen 3, 8B", isDefault: true }, { tag: "qwen3.5:9b", version: "Qwen 3.5, 9B", isDefault: false }],
    chosen: "qwen3.5:9b", chosenVersion: "Qwen 3.5, 9B", defaultVersion: "Qwen 3, 8B", canTry: true, result: null, useDefault: null,
    project: "my_app", sizes: [20, 10, 50], size: 20, preview: null, note: null, undo: null, ...over });
  const preview = (over: Record<string, unknown> = {}) => ({ id: "preview-1", version: "Qwen 3.5, 9B", ok: 1, held: 1, stopped: false,
    rows: [{ locale: "de", key: "save", english: "Save", value: "Speichern", held: false, reason: null },
      { locale: "de", key: "open", english: "Open {0}", value: null, held: true, reason: "findings" }],
    canAccept: true, approval: null, ...over });
  /** No string id may reach the screen. */
  const noIds = (text: string) => assert.ok(!/benchmark\.trial\.[a-z_.]+/.test(text), text);

  it("draws both trials of the chosen model; their buttons send the card's ops, and the tab keeps one primary", () => {
    const s = show({ ...fixture("success"), trial: trial() });
    assert.match(s.screen.textContent, /Try a model/);
    assert.match(s.screen.textContent, /Nothing is written to the project until you use the translations/);
    s.buttons("Try Qwen 3.5, 9B on 20 Texts")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "trialRun", args: null });
    s.buttons("Try on This Project's Texts")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "trialPreview", args: null });
    assert.equal(s.primaries().length, 1);
    noIds(s.screen.textContent);
  });

  it("shows the preview's texts and Use These Translations with the shown preview id", () => {
    const s = show({ ...fixture("success"), trial: trial({ preview: preview(), useDefault: { tag: "qwen3.5:9b", version: "Qwen 3.5, 9B" } }) });
    assert.match(s.screen.textContent, /1 ready to use, 1 held back\. Nothing has been written to the project/);
    assert.match(s.screen.textContent, /Speichern/);
    // The tool's check id never reaches the screen (style guide 3.3).
    assert.match(s.screen.textContent, /Held back: it did not pass the checks/);
    assert.ok(!/findings/.test(s.screen.textContent));
    s.buttons("Use 1 Translation")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "trialAccept", args: { preview: "preview-1" } });
    s.buttons("Use Qwen 3.5, 9B as Default")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "trialDefault", args: { tag: "qwen3.5:9b" } });
    noIds(s.screen.textContent);
  });

  it("without approval the warning line carries its fix (Open Languages) and no write button shows", () => {
    const s = show({ ...fixture("success"), trial: trial({ preview: preview({ canAccept: false,
      approval: { neutral: false, text: "Changes to this project are not approved yet. Allow them on Setup > Languages, then use these translations." } }) }) });
    assert.equal(s.buttons("Use 1 Translation").length, 0);
    s.buttons("Open Languages")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "trialLanguages", args: null });
  });

  it("the default chosen: the sample trial is off with a plain reason; no models: one line and Open Engine", () => {
    const s = show({ ...fixture("success"), trial: trial({ chosen: "qwen3:8b", chosenVersion: "Qwen 3, 8B", canTry: false }) });
    assert.ok(s.buttons("Try Qwen 3, 8B on 20 Texts")[0].disabled);
    assert.match(s.screen.textContent, /Choose another model to compare it with the default/);
    const none = show({ ...fixture("success"), trial: trial({ models: [], chosen: null, chosenVersion: null }) });
    none.buttons("Open Engine")[0].click();
    assert.deepEqual(none.posted[none.posted.length - 1], { type: "op", tab: "benchmark", op: "trialEngines", args: null });
  });

  it("draws the shared Undo line of an accepted preview in the card", () => {
    const s = show({ ...fixture("success"), trial: trial({ undo: { text: "1 translation written into the project. A backup is kept.",
      tone: "neutral", token: "tok-1" } }) });
    assert.match(s.screen.textContent, /A backup is kept/);
    assert.equal(s.buttons("Undo").length, 1);
  });
});
