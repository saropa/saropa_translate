/*
 * Setup > Compare Models screen (dashboard/js/screens/tabs/benchmark.js) in the fake DOM, drawn from the
 * screenshot fixtures (test/fixtures/states/benchmark/<state>), so the fixtures stay valid too; and the Speed
 * test section of Setup > Engine (js/screens/benchParts.js).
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

const STRINGS = Object.assign({}, ...["kit", "benchmark"].map((a) =>
  JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));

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
  win.advance(0);
  const send = (msg: unknown) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "setup", tabs: [{ id: "benchmark", label: "Compare Models", count: null }], active: "benchmark",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings: STRINGS });
  send({ type: "tab", tab: "benchmark", state, version: 1 });
  const buttons = (label: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === label);
  /** Primary buttons not hidden by themselves or a parent. */
  const primaries = () => blueButtons(screen);
  /** The parts with a class. */
  const all = (name: string) => screen.findAll((e) => e.classList.contains(name));
  const last = () => posted[posted.length - 1];
  return { win, screen, posted, send, buttons, primaries, all, last };
}

/** The row of the model with this name. */
function rowOf(s: ReturnType<typeof show>, name: string) {
  return s.all("bench-model").find((r) => r.findAll((e) => e.classList.contains("bench-model-name") && e.textContent === name).length)!;
}

const op = (name: string, args: unknown = null) => ({ type: "op", tab: "benchmark", op: name, args });

describe("benchmark screen", () => {
  it("every fixture state draws, with at most one primary button and no missing string", () => {
    for (const name of fs.readdirSync(STATES)) {
      const s = show(fixture(name));
      assert.ok(s.primaries().length <= 1, name + ": " + s.primaries().length);
      assert.ok(!/benchmark\.[a-z_]+\.[A-Za-z]/.test(s.screen.textContent.replace(/\.jsonl/g, "")), name + " shows a string id");
    }
  });

  it("asks one question and has one Compare button", () => {
    const s = show(fixture("success"));
    assert.match(s.screen.textContent, /Which model should translate\?/);
    assert.match(s.screen.textContent, /40 sample texts/);
    assert.match(s.screen.textContent, /This project's texts/);
    assert.deepEqual(s.primaries().map((b) => b.textContent), ["Compare"]);
    s.primaries()[0].click();
    assert.deepEqual(s.last(), op("compare"));
  });

  it("lists each model once with its size, grouped by downloaded or not; only a downloaded one has a checkbox", () => {
    const s = show(fixture("success"));
    assert.deepEqual(s.all("bench-group-title").slice(0, 2).map((e) => e.textContent), ["Downloaded", "Not downloaded"]);
    for (const [name, size] of [["Qwen 3.5", "6.6 GB"], ["Qwen 4", "32.0 GB"], ["Index-Translate", "5.8 GB"], ["Hy-MT2", "4.6 GB"],
      ["TranslateGemma", "3.3 GB"], ["Qwen 3 (older)", "5.2 GB"]]) {
      const row = rowOf(s, name);
      assert.ok(row, name);
      assert.ok(row.textContent.includes(size), name + " " + size);
    }
    const boxes = (name: string) => rowOf(s, name).findAll((e) => e.tagName === "input").length;
    assert.deepEqual([boxes("Qwen 3.5"), boxes("Qwen 4"), boxes("Index-Translate")], [1, 1, 0]);
    assert.match(rowOf(s, "Qwen 3.5").textContent, /In use now/);
    assert.match(rowOf(s, "Index-Translate").textContent, /Translation only/);
    assert.match(rowOf(s, "Qwen 3 (older)").textContent, /General/);
  });

  it("a row's Download button names its model", () => {
    const s = show(fixture("success"));
    rowOf(s, "Index-Translate").findAll((e) => e.tagName === "button" && e.textContent === "Download")[0].click();
    assert.deepEqual(s.last(), op("download", { id: "B" }));
  });

  // Style guide 7.11: no warning without its fix in the same card.
  it("a model short of memory says it is temporary, gives both numbers and offers Check Again", () => {
    const s = show(fixture("success"));
    const row = rowOf(s, "Qwen 4");
    assert.match(row.textContent, /Close other apps first: needs 20\.5 GB of free memory, 4\.7 GB is free now\./);
    assert.ok(row.findAll((e) => e.tagName === "input")[0].disabled);
    row.findAll((e) => e.tagName === "button" && e.textContent === "Check Again")[0].click();
    assert.deepEqual(s.last(), op("checkAgain"));
  });

  it("a download state that could not be checked says so, with Check Again", () => {
    const s = show({ ...fixture("success"), engines: { state: "failed", line: "x", logRef: null }, why: "unchecked" });
    assert.match(s.screen.textContent, /Which models are downloaded could not be checked/);
    s.buttons("Check Again")[0].click();
    assert.deepEqual(s.last(), op("checkAgain"));
    assert.equal(s.buttons("Compare")[0].disabled, true);
  });

  it("while the question is open its action is the only primary and the choices are locked", () => {
    const s = show({ ...fixture("success"), confirm: { id: "c1", anchor: "setup", text: "Send 40 requests?", action: "Send 40 Requests" } });
    assert.deepEqual(s.primaries().map((b) => b.textContent), ["Send 40 Requests"]);
    assert.ok(s.screen.findAll((e) => e.tagName === "input").every((e) => e.disabled));
  });

  it("a download's question opens in its model's row", () => {
    const s = show({ ...fixture("success"), confirm: { id: "c1", anchor: "model-B", text: "Download it?", action: "Download It" } });
    assert.match(rowOf(s, "Index-Translate").textContent, /Download it\?/);
  });

  it("with translation features off the button is off and says why, as plain information", () => {
    const s = show({ ...fixture("success"), translation: false, why: "off" });
    assert.equal(s.buttons("Compare")[0].disabled, true);
    assert.match(s.screen.textContent, /translation features turned off/);
  });

  it("shows how often each model translated wrongly, and Use This Model on one that is not in use", () => {
    const state = fixture("success");
    state.result.models[1] = { ...state.result.models[1], use: "other:9b", inUse: false };
    const s = show(state);
    const results = s.all("bench-results")[0];
    assert.match(results.textContent, /Translated wrongly/);
    results.findAll((e) => e.tagName === "button" && e.textContent === "Use This Model")[0].click();
    assert.deepEqual(s.last(), op("useDefault", { tag: "other:9b", at: "results" }));
  });

  // The button stays; the verdict, its reason and what to do are plain text beside it.
  it("says beside Use This Model that a model did not pass the quality checks, and why", () => {
    const state = fixture("success");
    state.result.models[1] = { ...state.result.models[1], use: "other:9b", inUse: false, verdict: "fail",
      reasons: ["hard failures after retry: FAIL (3.7%)"] };
    const results = show(state).all("bench-results")[0];
    const cell = results.findAll((e) => e.classList.contains("bench-quality"))[0];
    assert.match(cell.textContent, /Not passed/);
    assert.match(cell.textContent, /Compare another model before using this one\./);
    assert.ok(cell.findAll((e) => e.classList.contains("kit-muted")).length >= 2, "the reason and the next step");
    assert.equal(cell.findAll((e) => e.classList.contains("kit-status")).length, 0, "no warning mark");
    assert.equal(results.findAll((e) => e.tagName === "button" && e.textContent === "Use This Model").length, 1);
  });

  it("a model too big for the graphics card says why and what to do, with no warning mark", () => {
    const state = fixture("success");
    state.models = state.models.map((m: { name: string }) => (m.name === "Qwen 4"
      ? { ...m, blocked: { why: "too_big", needGb: 22, cardGb: 8 } } : m));
    const row = rowOf(show(state), "Qwen 4");
    assert.match(row.textContent, /needs 22\.0 GB, the card has 8\.0 GB\. Pick another model\./);
    assert.equal(row.findAll((e) => e.classList.contains("kit-status")).length, 0);
  });

  it("gives each result a verdict word and says not tested instead of zero, under Advanced", () => {
    const text = show(fixture("attention")).screen.textContent;
    assert.match(text, /Not passed/);
    assert.match(text, /Not complete/);
    assert.match(text, /not tested/);
  });

  it("Advanced is one closed section that holds every other function", () => {
    const s = show(fixture("success"));
    const folds = s.screen.findAll((e) => e.tagName === "details");
    assert.equal(folds.length, 1, "no section inside a section");
    assert.ok(!folds[0].hasAttribute("open"));
    for (const label of ["Preview Requests", "Try on 20 Texts", "Make Judging Sheets", "Write Report", "Score Results Again",
      "Show Scores on Engine"]) {
      assert.ok(folds[0].findAll((e) => e.tagName === "button" && e.textContent === label).length, label);
    }
    assert.match(folds[0].textContent, /Qwen 3\.5 without repeat penalty/);
    assert.match(folds[0].textContent, /Test every sample text in every language/);
    // The exact tag is a tooltip, never a list of its own.
    assert.ok(!/Exact model names|Model details/.test(s.screen.textContent));
  });

  it("a question asked inside Advanced opens it", () => {
    const s = show({ ...fixture("success"), confirm: { id: "c1", anchor: "quick", text: "Try it?", action: "Try It" } });
    assert.ok(s.screen.findAll((e) => e.tagName === "details")[0].hasAttribute("open"));
  });

  it("a neutral note draws no status mark", () => {
    const s = show({ ...fixture("success"), note: { level: "neutral", key: "benchmark.note.off", card: "setup" } });
    const note = s.all("bench-note")[0];
    assert.equal(note.findAll((e) => e.classList.contains("kit-status")).length, 0);
  });

  it("draws a click's line inside the card of its button", () => {
    const inResults = (card: string) => {
      const s = show({ ...fixture("success"), note: { level: "ok", key: "benchmark.note.default", params: { model: "x" }, card } });
      assert.equal(s.all("bench-note").length, 1, card);
      return s.all("bench-results")[0].findAll((e) => e.classList.contains("bench-note")).length;
    };
    assert.equal(inResults("setup"), 0);
    assert.equal(inResults("results"), 1);
  });

  it("without Python the one button opens Setup > Engine", () => {
    const s = show({ status: "unavailable", prereq: "no_python" });
    s.buttons("Open Engine")[0].click();
    assert.deepEqual(s.last(), { type: "switchTab", tab: "engines" });
  });
});

describe("benchmark screen: this project's texts", () => {
  const preview = (over: Record<string, unknown> = {}) => ({ card: "trial-A", name: "Qwen 3.5", id: "preview-1", ok: 1, held: 1,
    stopped: false, used: false, rows: [{ locale: "de", key: "save", english: "Save", value: "Speichern", held: false },
      { locale: "de", key: "open", english: "Open {0}", value: null, held: true }],
    canAccept: true, approval: null, use: null, inUse: true, undo: null, ...over });
  const project = (over: Record<string, unknown> = {}) =>
    ({ ...fixture("success"), textsFrom: "project", requests: null, previews: [preview(over)] });

  it("shows each model's translations with Use These Translations and the shown preview id", () => {
    const s = show(project());
    assert.match(s.screen.textContent, /1 ready to use, 1 held back\. Nothing has been written to the project/);
    assert.match(s.screen.textContent, /Speichern/);
    assert.match(s.screen.textContent, /Held back: it did not pass the checks/);
    s.buttons("Use 1 Translation")[0].click();
    assert.deepEqual(s.last(), op("trialAccept", { preview: "preview-1" }));
  });

  it("without approval the warning line carries its fix (Open Languages) and no write button shows", () => {
    const s = show(project({ canAccept: false,
      approval: { neutral: false, text: "Changes to this project are not approved yet. Allow them on Setup > Languages." } }));
    assert.equal(s.buttons("Use 1 Translation").length, 0);
    s.buttons("Open Languages")[0].click();
    assert.deepEqual(s.last(), { type: "switchTab", tab: "languages" });
  });

  it("a result held by another model's written translations says to press Undo first", () => {
    const s = show(project({ canAccept: false, undoFirst: "Qwen 3.5" }));
    assert.equal(s.buttons("Use 1 Translation").length, 0);
    assert.match(s.screen.textContent, /press Undo under Qwen 3\.5 first/);
  });

  it("a model that answered nothing shows why, what to do and its log", () => {
    const s = show(project({ canAccept: false, ok: 0, held: 0, rows: [], inUse: false,
      failed: { reason: "The model did not load.", logRef: "ref:log" } }));
    assert.match(s.screen.textContent, /did not translate any text/);
    assert.match(s.screen.textContent, /The model did not load\./);
    assert.match(s.screen.textContent, /Press Compare to try again/);
    s.buttons("Open Log")[0].click();
  });

  it("keeps the Undo of used translations under that model", () => {
    const s = show(project({ used: true, canAccept: false, rows: [],
      undo: { text: "1 translation written into the project. A backup is kept.", tone: "neutral", token: "tok-1" } }));
    assert.match(s.screen.textContent, /A backup is kept/);
    assert.equal(s.buttons("Undo").length, 1);
  });
});

// The Speed test moved to Setup > Engine; its body is drawn by benchParts.js there.
describe("speed test section", () => {
  const row = (slots: number, batch: number, rate: number) => ({ setting: `slots${slots}-batch${batch}`, slots, batch, strings: 40,
    strings_per_min: rate, speedup: rate / 100, parked: 1, hard: 0, changed: 2, compared: 39, transient: 0, judged: 0, wrong: null });
  const view = (over: object = {}) => ({
    lists: { slots: { values: ["1", "2", "4"], chosen: ["1", "2", "4"] }, batches: { values: ["1", "4"], chosen: ["1", "4"] } },
    languages: { values: ["de", "fr"], chosen: "de" },
    picks: { size: { values: ["small", "full"], chosen: "small" }, repeats: { values: ["1", "3"], chosen: "1" } },
    ready: true, note: null, result: null, ...over,
  });

  /** The section's body in a fresh element, with the ops its buttons send. */
  function draw(section: object) {
    const s = show({ status: "first" });
    const sent: unknown[] = [];
    const win = s.win as unknown as { SaropaBench: { speed(v: object, ctx: object, locked: boolean): unknown[] };
      SaropaKit: { append(node: unknown, children: unknown): void } };
    const t = (key: string, params?: Record<string, unknown>) =>
      String(STRINGS[key] || key).replace(/\{(\w+)\}/g, (_m, name) => String(params?.[name] ?? ""));
    const box = s.win.document.createElement("div");
    win.SaropaKit.append(box, win.SaropaBench.speed(section, { t, op: (name: string) => sent.push(name), openRef: () => undefined }, false));
    const click = (label: string) => box.findAll((e) => e.tagName === "button" && e.textContent === label)[0].click();
    return { box, sent, click };
  }

  it("draws the choices, and the fix button of a refused slot count", () => {
    const s = draw({ state: "ready", translation: true, logRef: null,
      view: view({ note: { level: "attention", key: "benchmark.speed.note.slots", params: { count: 270, slots: "4" }, fix: "speedOne" } }) });
    assert.match(s.box.textContent, /OLLAMA_NUM_PARALLEL to 4/);
    s.click("Test One Request at a Time");
    assert.deepEqual(s.sent, ["speedOne"]);
  });

  it("says which setting is fastest and what to do next", () => {
    const s = draw({ state: "ready", translation: true, logRef: null, view: view({ result: { name: "n", error: null, errorLog: null,
      errorRef: null, sheets: false, sheetRef: null, reportRef: "r", locale: "de", strings: 40, started: "2026-12-02T13:00:00",
      complete: true, best: "slots1-batch4", rows: [row(1, 1, 100), row(1, 4, 150)] } }) });
    assert.match(s.box.textContent, /1 at once, 4 per request, 1\.5 times the speed/);
    assert.match(s.box.textContent, /Rate the meaning/);
  });

  it("says that a confirm ran nothing, also before the details are read", () => {
    const note = { level: "attention", key: "benchmark.speed.note.nothing_run" };
    for (const state of ["checking", "failed"]) {
      assert.match(draw({ state, translation: true, logRef: null, note, view: null }).box.textContent, /Nothing was run/, state);
    }
  });

  it("an unreadable result says so with Try Again", () => {
    const s = draw({ state: "failed", translation: true, logRef: null, view: null });
    s.click("Try Again");
    assert.deepEqual(s.sent, ["speedCheck"]);
  });
});
