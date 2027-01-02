/*
 * This PC > Models screen (dashboard/js/screens/tabs/benchmark.js) in the fake DOM, drawn from the
 * screenshot fixtures (test/fixtures/states/benchmark/<state>), so the fixtures stay valid too; and the Speed
 * test section of Setup > Engine (js/screens/benchParts.js).
 *
 * Isolation (repo rule 2): only repository files are read; nothing is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { blueButtons, FakeWindow, runScripts, openMore } from "./fakeDom";
import { DASHBOARD, EXTENSION } from "./helpers";

const STATES = path.join(EXTENSION, "test", "fixtures", "states", "benchmark");

/** One fixture state's view model. */
const fixture = (name: string) => JSON.parse(fs.readFileSync(path.join(STATES, name, "tabs", "benchmark.json"), "utf8"));

const STRINGS = Object.assign({}, ...["kit", "benchmark", "try"].map((a) =>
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
  send({ type: "init", section: "setup", tabs: [{ id: "benchmark", label: "Models", count: null }], active: "benchmark",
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

  it("has no question heading and one blue button, Compare Models", () => {
    const s = show(fixture("success"));
    assert.doesNotMatch(s.screen.textContent, /Which model should translate/);
    assert.match(s.screen.textContent, /40 sample texts/);
    // The project's texts are named by the open project (no picker, no generic "this project").
    assert.match(s.screen.textContent, /Texts of my_app/);
    // Comparing is in the part the screen's menu opens.
    assert.deepEqual(s.primaries(), []);
    openMore(s.screen);
    assert.deepEqual(s.primaries().map((b) => b.textContent), ["Compare Models"]);
    s.primaries()[0].click();
    assert.deepEqual(s.last(), op("compare"));
  });

  it("offers the project's texts only while a project is open, and never a project picker", () => {
    const none = show({ ...fixture("success"), project: null });
    assert.doesNotMatch(none.screen.textContent, /Texts of/);
    assert.equal(none.screen.findAll((e) => e.tagName === "input" && e.getAttribute("name") === "bench-texts").length, 1, "only the sample texts");
    assert.equal(none.screen.findAll((e) => e.tagName === "select" && e.dataset.key === "project").length, 0);
    const open = show(fixture("success"));
    assert.equal(open.screen.findAll((e) => e.tagName === "input" && e.getAttribute("name") === "bench-texts").length, 2);
  });

  it("lists each model once with its size, grouped by downloaded or not; only a downloaded one has a checkbox", () => {
    const s = show(fixture("success"));
    // One closed section per model, the one in use first.
    const sections = s.all("bench-model-section");
    assert.equal(sections.length, 6);
    assert.ok(sections.every((e) => !e.hasAttribute("open")));
    assert.match(sections[0].textContent, /Qwen 3\.5.*In use/);
    for (const [name, size] of [["Qwen 3.5", "6.6 GB"], ["Qwen 4", "32.0 GB"], ["Index-Translate", "5.8 GB"], ["Hy-MT2", "4.6 GB"],
      ["TranslateGemma", "3.3 GB"], ["Qwen 3 (older)", "5.2 GB"]]) {
      const row = rowOf(s, name);
      assert.ok(row, name);
      assert.ok(row.textContent.includes(size), name + " " + size);
    }
    const boxes = (name: string) => rowOf(s, name).findAll((e) => e.tagName === "input").length;
    assert.deepEqual([boxes("Qwen 3.5"), boxes("Qwen 4"), boxes("Index-Translate")], [1, 1, 0]);
    assert.doesNotMatch(rowOf(s, "Qwen 3.5").textContent, /In use/);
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
    assert.equal(s.buttons("Compare Models")[0].disabled, true);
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
    assert.equal(s.buttons("Compare Models")[0].disabled, true);
    assert.match(s.screen.textContent, /translation features turned off/);
  });

  it("shows how often each model translated wrongly, and Use This Model on one that is not in use", () => {
    const state = fixture("success");
    state.result.models[1] = { ...state.result.models[1], use: "other:9b", inUse: false };
    const s = show(state);
    const results = s.screen;
    assert.match(results.textContent, /Translated wrongly/);
    results.findAll((e) => e.tagName === "button" && e.textContent === "Use This Model")[0].click();
    assert.deepEqual(s.last(), op("useDefault", { tag: "other:9b", at: "results" }));
  });

  // The button stays; the verdict, its reason and what to do are plain text beside it.
  it("says beside Use This Model that a model did not pass the quality checks, and why", () => {
    const state = fixture("success");
    state.result.models[1] = { ...state.result.models[1], use: "other:9b", inUse: false, verdict: "fail",
      reasons: ["hard failures after retry: FAIL (3.7%)"] };
    const results = show(state).screen;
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

  it("the testing section is closed by default and holds every test function", () => {
    const s = show(fixture("success"));
    // Only the compare cards' own holder: the model tools of Setup > Engine (W4) draw their sections around it.
    const tab = s.screen.findAll((e) => e.classList.contains("bench-tab"))[0];
    // The output test is in the one More section, after the models (screen density).
    const more = s.screen.findAll((e) => e.dataset.fold === "benchmark.more")[0];
    assert.ok(!more.hasAttribute("open"));
    const folds = tab.findAll((e) => e.tagName === "details").concat(more.findAll((e) => e.tagName === "details"));
    // Everything about testing is one closed section; only the languages of "Compare with" fold inside it.
    const advanced = folds.filter((f) => f.dataset.fold === "benchmark.testing")[0];
    assert.ok(!advanced.hasAttribute("open"));
    assert.deepEqual(folds.filter((f) => /^benchmark\.(sample|advanced)$/.test(f.dataset.fold)), []);
    assert.equal(advanced.findAll((e) => e.tagName === "button" && e.textContent === "Compare Models").length, 1);
    for (const label of ["Rate Models in Every Language", "Count Requests", "Make Judging Sheets", "Write Report", "Score Results Again"]) {
      assert.ok(advanced.findAll((e) => e.tagName === "button" && e.textContent === label).length, label);
    }
    // A setting variant sits in its model's section.
    assert.match(s.all("bench-model-section")[0].textContent, /Qwen 3\.5 without repeat penalty/);
    assert.match(advanced.textContent, /Translates every sample text in every language/);
    // The exact tag is a tooltip, never a list of its own.
    assert.ok(!/Exact model names|Model details/.test(s.screen.textContent));
  });

  it("a question asked inside the testing section opens it", () => {
    const s = show({ ...fixture("success"), confirm: { id: "c1", anchor: "count", text: "Send it?", action: "Send It" } });
    assert.ok(s.screen.findAll((e) => e.tagName === "details" && e.dataset.fold === "benchmark.testing")[0].hasAttribute("open"));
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

  it("without Python the one button opens This PC > Engine", () => {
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

  it("several languages read as Try does: a passed line per language, its texts closed, and one Add Results button", () => {
    const rows = [{ locale: "de", key: "save", english: "Save", value: "Speichern", held: false },
      { locale: "fr", key: "open", english: "Open {0}", value: null, held: true }];
    const s = show({ ...project({ rows }), languages: { values: [{ code: "all", name: null }, { code: "de", name: "German" }], chosen: "all" } });
    assert.match(s.screen.textContent, /All languages/);
    const lines = s.all("try-row");
    assert.equal(lines.length, 2);
    assert.match(lines[0].textContent, /1 of 1 passed the checks/);
    assert.match(lines[1].textContent, /0 of 1 passed the checks/);
    for (const line of lines) {
      assert.ok(!line.findAll((e) => e.tagName === "details")[0].hasAttribute("open"));
    }
    // The results card shows the project's texts, so the one button is with the judging tools in Advanced.
    assert.equal(s.buttons("Add Results to Models").length, 1);
    assert.equal(s.all("bench-results")[0].findAll((e) => e.classList.contains("bench-ratings-add")).length, 0);
  });

  it("without approval the warning line carries its fix (Open Languages) and no write button shows", () => {
    const s = show(project({ canAccept: false,
      approval: { neutral: false, text: "Changes to this project are not approved yet. Allow them on Setup > Languages." } }));
    assert.equal(s.buttons("Use 1 Translation").length, 0);
    s.buttons("Open Languages")[0].click();
    assert.deepEqual(s.last(), { type: "command", command: "saropaTranslate.openScreen", args: ["languages", { section: "files" }] });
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
    assert.match(s.screen.textContent, /Press Compare Models to try again/);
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
    s.click("Time One at a Time");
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

/*
 * The sizes of a llama.cpp model as sub-rows (Compare tick, Download, Use This Size) and the verdict on the sizes
 * compared. The state is built by hand from the shapes benchmarkModels.ts and benchmark.ts send.
 */
describe("benchmark screen: sizes and the verdict", () => {
  const size = (quant: string, quality: string, extra: Record<string, unknown> = {}) => ({
    id: "Q4@" + quant, modelId: "Q4", quant, quality, downloadGb: 23.4, needGb: 22.1, freeGb: 6, state: "downloaded", chosen: false, fits: true,
    slowNow: false, selected: false, canTick: true, canUse: true, get: null, usePc: null, ...extra });
  /** The success fixture with Qwen 4 carrying these sizes. */
  const withSizes = (sizes: unknown[], tooBig: unknown[] = [], over: Record<string, unknown> = {}) => {
    const state = fixture("success");
    state.models = state.models.map((m: { id: string }) => (m.id === "Q4" ? { ...m, blocked: null, sizes, tooBig } : m));
    return { ...state, ...over };
  };
  const rowText = (s: ReturnType<typeof show>, quant: string) => s.all("bench-size").find((r) => r.textContent.includes(quant) && r.tagName === "li")!;

  it("each size is a sub-row with its plain name, exact name, download size, memory as plain information and a Compare tick", () => {
    const s = show(withSizes([size("UD-IQ2_XXS", "low", { slowNow: true, canUse: true })]));
    const row = rowText(s, "UD-IQ2_XXS");
    // The quality is a suffix of the exact name; no separate label line and no "needs about" sentence.
    assert.match(row.textContent, /UD-IQ2_XXS \(Lower\)/);
    assert.doesNotMatch(row.textContent, /Lower quality/);
    assert.match(row.textContent, /23\.4 GB download/);
    assert.match(row.textContent, /22\.1 GB memory/);
    assert.doesNotMatch(row.textContent, /needs about/);
    // One inline warning marker whose tooltip holds the detail and the fix; no sentence in the row.
    const marker = row.findAll((e) => e.classList.contains("bench-size-warn"));
    assert.equal(marker.length, 1);
    // The tooltip holds the issue numbers only; the fix is never hidden in it.
    assert.match(String(marker[0].getAttribute("title")), /needs 22\.1 GB of free memory, 6\.0 GB is free/);
    assert.doesNotMatch(String(marker[0].getAttribute("title")), /smaller size|close other apps/i);
    assert.doesNotMatch(row.textContent, /slower while memory is short/);
    // The only size is also the smallest: no button, a visible sentence says what to do.
    assert.equal(row.findAll((e) => e.tagName === "button" && /smaller size/i.test(e.textContent)).length, 0);
    assert.match(row.textContent, /No smaller size on this PC fits the free memory/);
    // A size that is not the chosen one shows memory as plain information: no warning mark. Its sentence carries one
    // Check Again so the free-memory snapshot can be refreshed (7.11).
    assert.equal(row.findAll((e) => e.classList.contains("kit-status")).length, 0);
    assert.equal(row.findAll((e) => e.tagName === "button" && e.textContent === "Check Again").length, 1);
    const box = row.findAll((e) => e.tagName === "input")[0];
    box.checked = true;
    box.fire("change");
    assert.deepEqual(s.last(), op("size", { id: "Q4@UD-IQ2_XXS", on: true }));
    row.findAll((e) => e.tagName === "button" && e.textContent === "Use This Size")[0].click();
    assert.deepEqual(s.last(), op("useSize", { id: "Q4@UD-IQ2_XXS", at: "Q4@UD-IQ2_XXS" }));
  });

  it("a slow size offers a visible button for the largest smaller size that fits the free memory", () => {
    // Free 6 GB: UD-Q4_K (needs 7) does not fit; UD-Q3_K (needs 5) and UD-Q2_K (needs 3) fit; the largest that fits wins.
    const s = show(withSizes([size("UD-Q6_K", "best", { slowNow: true, needGb: 9 }),
      size("UD-Q4_K", "medium", { needGb: 7 }), size("UD-Q3_K", "low", { needGb: 5 }), size("UD-Q2_K", "lowest", { needGb: 3 })]));
    const row = rowText(s, "UD-Q6_K");
    const fix = row.findAll((e) => e.tagName === "button" && /Use a smaller size/.test(e.textContent));
    assert.equal(fix.length, 1);
    assert.match(fix[0].textContent, /UD-Q3_K/);
    fix[0].click();
    assert.deepEqual(s.last(), op("useSize", { id: "Q4@UD-Q3_K", at: "Q4@UD-Q6_K" }));
    // The smallest size never gets the button, and a size with no smaller fit shows the sentence.
    assert.equal(rowText(s, "UD-Q2_K").findAll((e) => e.tagName === "button" && /smaller size/i.test(e.textContent)).length, 0);
  });

  it("the smaller-size button never targets a size that is not on this PC", () => {
    // Free 6 GB: UD-Q3_K fits memory but is NOT on this PC (canUse false), so it must never be the button's target;
    // UD-Q2_K is on this PC and fits, so it is chosen even though it is further down.
    const s = show(withSizes([size("UD-Q6_K", "best", { slowNow: true, needGb: 9 }),
      size("UD-Q3_K", "low", { needGb: 5, state: "not_downloaded", canTick: false, canUse: false, get: "download" }),
      size("UD-Q2_K", "lowest", { needGb: 3 })]));
    const fix = rowText(s, "UD-Q6_K").findAll((e) => e.tagName === "button" && /Use a smaller size/.test(e.textContent));
    assert.equal(fix.length, 1);
    assert.match(fix[0].textContent, /UD-Q2_K/);
    assert.doesNotMatch(fix[0].textContent, /UD-Q3_K/);
    fix[0].click();
    assert.deepEqual(s.last(), op("useSize", { id: "Q4@UD-Q2_K", at: "Q4@UD-Q6_K" }));
  });

  it("with no smaller size on this PC that fits, a smaller one to download that fits gets a visible Download button that starts nothing by itself", () => {
    // Free 6 GB: UD-Q4_K (7) is too big for memory; UD-Q3_K (5) and UD-Q2_K (3) fit but are not downloaded; the largest wins.
    const s = show(withSizes([size("UD-Q6_K", "best", { slowNow: true, needGb: 9 }),
      size("UD-Q4_K", "medium", { needGb: 7 }),
      size("UD-Q3_K", "low", { needGb: 5, downloadGb: 15.2, state: "not_downloaded", canTick: false, canUse: false, get: "download" }),
      size("UD-Q2_K", "lowest", { needGb: 3, downloadGb: 11, state: "not_downloaded", canTick: false, canUse: false, get: "download" })]));
    const row = rowText(s, "UD-Q6_K");
    const get = row.findAll((e) => e.tagName === "button" && /Download a smaller size/.test(e.textContent));
    assert.equal(get.length, 1);
    // The label names the size, its download size and why (it fits the free memory).
    assert.match(get[0].textContent, /UD-Q3_K \(Lower\), 15\.2 GB\)/);
    assert.match(get[0].textContent, /fits the free memory/);
    // Wired only: drawing the screen sent nothing; the click sends the row's existing Download op for exactly that size.
    assert.equal(s.posted.filter((m) => m.type === "op").length, 0);
    get[0].click();
    assert.deepEqual(s.last(), op("download", { id: "Q4@UD-Q3_K" }));
    // No use button and no plain sentence beside it: one fix only.
    assert.equal(row.findAll((e) => e.tagName === "button" && /Use a smaller size/.test(e.textContent)).length, 0);
    assert.doesNotMatch(row.textContent, /No smaller size on this PC fits/);
  });

  it("with nothing smaller fitting at all, the plain sentence stays and there is no Download a smaller size button", () => {
    // The only smaller size needs 7 GB and 6 GB is free; a downloadable size that does not fit is no fix either.
    const s = show(withSizes([size("UD-Q6_K", "best", { slowNow: true, needGb: 9 }),
      size("UD-Q4_K", "medium", { needGb: 7, state: "not_downloaded", canTick: false, canUse: false, get: "download" })]));
    const row = rowText(s, "UD-Q6_K");
    assert.equal(row.findAll((e) => e.tagName === "button" && /smaller size/i.test(e.textContent)).length, 0);
    assert.match(row.textContent, /No smaller size on this PC fits the free memory/);
  });

  /** Buttons of a row whose label matches. */
  const buttons = (row: { findAll: (f: (e: any) => boolean) => any[] }, re: RegExp) => row.findAll((e) => e.tagName === "button" && re.test(e.textContent));

  it("a model with a single size: no smaller size exists, so no button, the sentence stays with Check Again, and nothing is sent", () => {
    const s = show(withSizes([size("UD-Q4_K", "best", { slowNow: true, needGb: 9 })]));
    const row = rowText(s, "UD-Q4_K");
    assert.equal(buttons(row, /smaller size/i).length, 0);
    assert.match(row.textContent, /No smaller size on this PC fits the free memory/);
    assert.equal(buttons(row, /^Check Again$/).length, 1);
    assert.equal(s.posted.filter((m) => m.type === "op").length, 0);
  });

  it("the smallest of several sizes never gets a smaller-size button, only the sentence and Check Again", () => {
    const s = show(withSizes([size("UD-Q6_K", "best", { needGb: 9 }), size("UD-Q2_K", "lowest", { slowNow: true, needGb: 9 })]));
    const row = rowText(s, "UD-Q2_K");
    assert.equal(buttons(row, /smaller size/i).length, 0);
    assert.match(row.textContent, /No smaller size on this PC fits/);
    assert.equal(buttons(row, /^Check Again$/).length, 1);
  });

  it("unknown free memory: no crash, no wrong button, a visible sentence with Check Again, and the marker tooltip is the plain one", () => {
    for (const free of [null, undefined]) {
      const s = show(withSizes([size("UD-Q6_K", "best", { slowNow: true, needGb: 9, freeGb: free }),
        size("UD-Q2_K", "lowest", { needGb: 3, freeGb: free })]));
      const row = rowText(s, "UD-Q6_K");
      assert.equal(buttons(row, /smaller size/i).length, 0);
      assert.match(row.textContent, /No smaller size on this PC fits/);
      assert.equal(buttons(row, /^Check Again$/).length, 1);
      assert.doesNotMatch(String(row.findAll((e) => e.classList.contains("bench-size-warn"))[0].getAttribute("title")), /undefined|null|NaN/);
    }
  });

  it("unknown memory need on the smaller sizes: they are never offered as the fix, with a sentence instead", () => {
    for (const need of [null, undefined]) {
      const s = show(withSizes([size("UD-Q6_K", "best", { slowNow: true, needGb: 9 }),
        size("UD-Q3_K", "low", { needGb: need }),
        size("UD-Q2_K", "lowest", { needGb: need, state: "not_downloaded", canTick: false, canUse: false, get: "download" })]));
      const row = rowText(s, "UD-Q6_K");
      assert.equal(buttons(row, /smaller size/i).length, 0);
      assert.match(row.textContent, /No smaller size on this PC fits/);
    }
    // The slow size itself with an unknown need still draws (no crash) and carries no number-less "NaN" text.
    const s = show(withSizes([size("UD-Q6_K", "best", { slowNow: true, needGb: null }), size("UD-Q2_K", "lowest", { needGb: 3 })]));
    assert.doesNotMatch(rowText(s, "UD-Q6_K").textContent, /NaN|undefined/);
  });

  it("drawing the screen never emits an op for the smaller-size fixes; only a click does", () => {
    const s = show(withSizes([size("UD-Q6_K", "best", { slowNow: true, needGb: 9 }),
      size("UD-Q3_K", "low", { needGb: 5, state: "not_downloaded", canTick: false, canUse: false, get: "download" })]));
    assert.equal(buttons(rowText(s, "UD-Q6_K"), /Download a smaller size/).length, 1);
    assert.equal(s.posted.filter((m) => m.type === "op").length, 0);
  });

  it("a worse-than-default verdict with no next action says what to do; with a next action or without the verdict line it does not", () => {
    const RATING = { value: 6, tested: 40, passed: 30, repaired: null, date: "2026-12-20", label: "Check rating", scope: "Scope.",
      notes: [], languages: [] };
    /** The success state carrying one rated candidate with these verdict fields. */
    const rated = (over: Record<string, unknown>) => {
      const state = fixture("success");
      state.result = { ...state.result, ratings: { sameRows: true, rows: 40, defaultName: "Qwen 3.5", plural: [] },
        models: [{ ...state.result.models[1], rating: RATING, paired: null, worseIn: null, numCtx: null, repaired: 0, ...over }] };
      return show(state).screen.textContent;
    };
    const SENTENCE = /Try another model, or open the details below to see what went wrong\./;
    // Attention (fail) + verdict line + no tool next action: the sentence is the fix and is shown.
    assert.match(rated({ ratingVerdict: "fail", verdictText: "Worse than Qwen 3.5.", nextAction: null }), SENTENCE);
    // The tool's own next action replaces it.
    const given = rated({ ratingVerdict: "fail", verdictText: "Worse than Qwen 3.5.", nextAction: "Compare a larger size." });
    assert.match(given, /Compare a larger size\./);
    assert.doesNotMatch(given, SENTENCE);
    // No verdict line means no warning is drawn, so no fix sentence either.
    assert.doesNotMatch(rated({ ratingVerdict: "fail", verdictText: null, nextAction: null }), SENTENCE);
    // A pass is not a warning.
    assert.doesNotMatch(rated({ ratingVerdict: "pass", verdictText: "No worse than Qwen 3.5.", nextAction: null }), SENTENCE);
  });

  it("the chosen size that is short of memory runs slower and offers Check Again", () => {
    const s = show(withSizes([size("UD-IQ4_XS", "best", { chosen: true, slowNow: true, canUse: false })]));
    const row = rowText(s, "UD-IQ4_XS");
    assert.match(row.textContent, /Chosen/);
    assert.match(row.textContent, /Runs slower now: needs 22\.1 GB of free memory, 6\.0 GB is free\./);
    row.findAll((e) => e.tagName === "button" && e.textContent === "Check Again")[0].click();
    assert.deepEqual(s.last(), op("checkAgain"));
  });

  it("a chosen size that is not on this PC says so, with Download and the size that is here", () => {
    const s = show(withSizes([size("UD-IQ4_XS", "best", { chosen: true, state: "not_downloaded", canTick: false, canUse: false, get: "download",
      downloadGb: 32, usePc: { quant: "UD-IQ2_XXS", quality: "low", downloadGb: 23.4 } }), size("UD-IQ2_XXS", "low")]));
    const row = rowText(s, "UD-IQ4_XS");
    assert.match(row.textContent, /Chosen, not on this PC/);
    assert.equal(row.findAll((e) => e.tagName === "input").length, 0, "a size that is not here has no tick");
    row.findAll((e) => e.tagName === "button" && e.textContent === "Download")[0].click();
    assert.deepEqual(s.last(), op("download", { id: "Q4@UD-IQ4_XS" }));
    row.findAll((e) => e.tagName === "button" && e.textContent === "Use the size on this PC (UD-IQ2_XXS (Lower), 23.4 GB)")[0].click();
    assert.deepEqual(s.last(), op("useSize", { id: "Q4@UD-IQ2_XXS", at: "Q4@UD-IQ4_XS" }));
    // The model's own row keeps no second Download for the same file.
    const model = rowOf(s, "Qwen 4");
    assert.equal(model.findAll((e) => e.tagName === "button" && e.textContent === "Download").length, 1);
  });

  it("a size not on this PC with a Download button has no redundant 'Not downloaded' text", () => {
    const s = show(withSizes([size("UD-IQ4_XS", "best", { state: "not_downloaded", canTick: false, canUse: false, get: "download" })]));
    const row = rowText(s, "UD-IQ4_XS");
    assert.match(row.textContent, /UD-IQ4_XS \(Best\)/);
    assert.doesNotMatch(row.textContent, /Not downloaded/);
    assert.equal(row.findAll((e) => e.tagName === "button" && e.textContent === "Download").length, 1);
  });

  it("sizes too big for this PC sit in one folded section with a count pill", () => {
    const s = show(withSizes([size("UD-IQ2_XXS", "low")], [size("UD-Q8_0", "best", { fits: false, canTick: false, canUse: false, get: "no_fit" })]));
    const fold = s.screen.findAll((e) => e.tagName === "details" && e.textContent.includes("Too big for this PC"))[0];
    assert.ok(!fold.hasAttribute("open"));
    assert.ok(fold.findAll((e) => e.classList.contains("kit-pill") && e.textContent === "1").length, "the count pill");
    assert.match(fold.textContent, /UD-Q8_0/);
  });

  it("with the project's texts the sizes say they are compared on the sample texts", () => {
    const s = show(withSizes([size("UD-IQ2_XXS", "low", { canTick: false })], [], { textsFrom: "project" }));
    assert.match(s.screen.textContent, /Sizes are compared on the sample texts/);
  });

  /** A verdict as benchmark.ts sends it. */
  const verdict = (over: Record<string, unknown> = {}) => ({ state: "ready", texts: 40,
    subject: { name: "Qwen 4", quality: "lowest", quant: "UD-IQ1_S" },
    comparisons: [{ other: { name: "Qwen 3.5", quality: null, quant: null }, relation: "worse" }],
    scores: [{ name: "Qwen 4", quality: "lowest", quant: "UD-IQ1_S", broken: 0.05, best: false },
      { name: "Qwen 3.5", quality: null, quant: null, broken: 0.02, best: true }],
    next: "keep_other", winner: { name: "Qwen 3.5", quality: null, quant: null, tag: "qwen3.5:9b", use: "qwen3.5:9b", inUse: false }, ...over });

  it("one plain verdict card names both, the texts, the scores, what to do and Use This Model", () => {
    const s = show({ ...fixture("success"), verdict: verdict() });
    const card = s.all("bench-verdict")[0];
    assert.ok(!card.hidden);
    assert.match(card.textContent, /Qwen 4 lowest size is worse than Qwen 3\.5 on 40 texts\./);
    assert.match(card.textContent, /5%/);
    assert.match(card.textContent, /Best score/);
    assert.match(card.textContent, /Qwen 3\.5 scored best/);
    card.findAll((e) => e.tagName === "button" && e.textContent === "Use This Model")[0].click();
    assert.deepEqual(s.last(), op("useDefault", { tag: "qwen3.5:9b", at: "verdict" }));
    assert.equal(card.findAll((e) => e.classList.contains("kit-status")).length, 0, "plain, no warning mark");
  });

  it("a winning size carries its size to Use This Model; better and about the same read plainly", () => {
    for (const [relation, word] of [["better", /is better than/], ["same", /is about the same as/]] as const) {
      const s = show({ ...fixture("success"), verdict: verdict({ comparisons: [{ other: { name: "Qwen 3.5", quality: null, quant: null }, relation }],
        next: "use_size", winner: { name: "Qwen 4", quality: "lowest", quant: "UD-IQ1_S", tag: "q4@llama.cpp", use: "q4@llama.cpp", inUse: false } }) });
      const card = s.all("bench-verdict")[0];
      assert.match(card.textContent, word);
      card.findAll((e) => e.tagName === "button" && e.textContent === "Use This Model")[0].click();
      assert.deepEqual(s.last(), op("useDefault", { tag: "q4@llama.cpp", at: "verdict", quant: "UD-IQ1_S" }));
    }
  });

  it("an incomplete compare says there is no verdict and to press Compare; with no verdict the card is hidden", () => {
    const s = show({ ...fixture("success"), verdict: { state: "incomplete", reason: "stopped" } });
    assert.match(s.all("bench-verdict")[0].textContent, /did not finish, so there is no verdict\. Press Compare Models to run it again\./);
    assert.ok(show(fixture("success")).all("bench-verdict")[0].hidden);
  });
});

describe("Translating with", () => {
  const using = { checking: false, tag: "hy-mt3:7b", name: "Hy-MT3-7B", state: "downloaded", options: [{ tag: "hy-mt3:7b", name: "Hy-MT3-7B" },
    { tag: "qwen3.5:9b", name: "Qwen 3.5, 9B" }], project: null };

  it("stands first, names the configured model rather than the comparison reference, and changes it through Make Default", () => {
    const s = show({ ...fixture("success"), using });
    const top = s.all("bench-using")[0];
    assert.match(top.textContent, /^Translating with: Hy-MT3-7B/);
    const select = top.findAll((e) => e.tagName === "select")[0];
    select.value = "qwen3.5:9b";
    select.dispatch("change");
    assert.deepEqual(s.last(), op("engine:makeDefault", { tag: "qwen3.5:9b", card: "top" }));
  });

  it("offers Download when the chosen model is not on this PC", () => {
    const s = show({ ...fixture("success"), using: { ...using, state: "not_downloaded", options: [] } });
    const top = s.all("bench-using")[0];
    assert.match(top.textContent, /Hy-MT3-7B is not downloaded/);
    assert.equal(top.findAll((e) => e.tagName === "button" && e.textContent === "Download Hy-MT3-7B").length, 1);
  });

  it("shows the model the open project really uses", () => {
    const project = { project: "my_app", tag: "qwen3.5:9b", model: "Qwen 3.5, 9B", languages: "German (Qwen 3.5, 9B)" };
    const top = show({ ...fixture("success"), using: { ...using, project } }).all("bench-using")[0];
    assert.match(top.textContent, /^Translating with: Qwen 3\.5, 9B.*my_app uses this model for its languages, not the default \(Hy-MT3-7B\)/);
  });
});
