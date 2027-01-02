/*
 * Run > Translate, the screen side, in the fake DOM: every state fixture draws with no missing
 * string, shows at most one primary button, and the buttons send what the extension expects.
 *
 * The fixtures (test/fixtures/screens/translate/<state>/) are also what the screenshot tool uses.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { blueButtons, FakeElement, FakeWindow, runScripts, openMore } from "./fakeDom";
import { DASHBOARD, FIXTURES } from "./helpers";

const STATES = path.join(FIXTURES, "screens", "translate");

/** One JSON file. */
const json = (file: string) => JSON.parse(fs.readFileSync(file, "utf8"));

/** Load the screens, open Run > Translate and give it one fixture state. */
function show(name: string, extra: Record<string, unknown> = {}) {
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
  const send = (m: unknown) => win.emit("message", JSON.parse(JSON.stringify(m)));
  // W9: the language table is drawn by Overview's builder, with its words (the host merges every catalog).
  const strings = { ...json(path.join(DASHBOARD, "strings", "kit.en.json")), ...json(path.join(DASHBOARD, "strings", "translate.en.json")),
    ...json(path.join(DASHBOARD, "strings", "overview.en.json")), ...json(path.join(DASHBOARD, "strings", "problems.en.json")),
    ...json(path.join(DASHBOARD, "strings", "status.en.json")) };
  const frame = { ...json(path.join(STATES, name, "frame.json")), tabs: [] };
  send({ type: "init", section: "run", active: "translate", frame, dev: false, features: {}, strings,
    tabs: [{ id: "translate", label: "Translate", count: null }, { id: "review", label: "Review", count: null }] });
  send({ type: "tab", tab: "translate", version: 1, state: { ...json(path.join(STATES, name, "tabs", "translate.json")), ...extra } });
  const panel = doc.getElementById("panel-translate")!;
  return { win, posted, panel, send };
}

/** True when nothing between the node and the panel is hidden. */
function visible(node: FakeElement, panel: FakeElement): boolean {
  for (let at: FakeElement | null = node; at && at !== panel; at = at.parentNode) {
    if (at.hidden) {
      return false;
    }
  }
  return true;
}

const primaries = (panel: FakeElement) => blueButtons(panel).filter((b) => visible(b, panel));
const button = (panel: FakeElement, label: string) => {
  const all = () => panel.querySelectorAll("button").filter((b) => b.textContent === label && visible(b, panel));
  // Not on the page: it can be in a part the screen's menu opens.
  if (!all().length) { openMore(panel); }
  const found = all();
  assert.ok(found.length > 0, `no button "${label}"`);
  return found[0];
};
/**
 * A visible button by its accessible name. The language table's row links have short labels ("View 2 Errors",
 * "Translate") that repeat from row to row; the accessible name names the language, so a row's own
 * button is found by it.
 */
const named = (panel: FakeElement, ariaLabel: string) => {
  const found = panel.querySelectorAll("button").filter((b) => b.getAttribute("aria-label") === ariaLabel && visible(b, panel));
  assert.ok(found.length > 0, `no button named "${ariaLabel}"`);
  return found[0];
};

/** The single primary's label in each state; null for none. */
const EXPECTED: Record<string, string | null> = {
  not_checked: null, rechecking: "Translate 114 Texts", ready: "Translate 114 Texts", preview: "Translate 114 Texts",
  better_model: "Translate 114 Texts", engine_missing: "Start Ollama", translation_off: "Create Regional English",
  running: null, finished_held: "Translate 114 Texts", stopped: "Translate 114 Texts", nothing_to_do: null,
  // Owner ruling (contacts report): a failed count leaves Translate on and blue, without a number.
  failed: "Translate Texts", not_available: "Choose Languages", confirm: "Translate 114 Texts",
  not_approved: "Allow Changes", read_only: null,
};

describe("translate screen states", () => {
  it("a failure names the log and the next step, never the command's own line", () => {
    const l = show("failed", { regional: null, regionalError: { log: "D:/r.log", logRef: "ref-r" } });
    assert.ok(l.panel.textContent.includes("The log says what went wrong."));
    // The fix is a button inside the failure card, not a sentence about the refresh icon.
    button(l.panel, "Count Again").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "refresh" });
    assert.ok(l.panel.textContent.includes("20261129_140311_saropa_translate.log"));
    assert.ok(l.panel.textContent.includes("D:/r.log"));
    assert.ok(!l.panel.textContent.includes("no model chosen"));
  });

  it("the headline carries no check time: the header already says it", () => {
    const l = show("ready");
    assert.equal(l.panel.querySelectorAll(".kit-headline").length, 1);
    assert.ok(!l.panel.querySelectorAll(".kit-headline")[0].textContent.includes("Checked"));
  });

  it("after a failed count the age of the older numbers is said; without older numbers nothing claims one", () => {
    assert.equal(show("failed").panel.querySelectorAll(".kit-last-good-label").length, 0);
    const l = show("failed", { lastGoodAt: "2026-11-29T12:00:00.000Z" });
    assert.ok(l.panel.querySelectorAll(".kit-last-good-label")[0].textContent.startsWith("Last good check"));
  });

  it("there is a fixture for every state the test knows, and the other way round", () => {
    assert.deepEqual(fs.readdirSync(STATES).sort(), Object.keys(EXPECTED).sort());
  });

  for (const [name, label] of Object.entries(EXPECTED)) {
    it(`${name}: draws with every string and one primary at most`, () => {
      const l = show(name);
      assert.deepEqual(l.win.warnings.filter((w) => w.startsWith("missing-string") || w.includes("failed")), []);
      // The confirm state draws the question's own button beside the Translate button, which no longer steps aside
      // (owner rule: a button never changes because another prompt is open).
      assert.deepEqual(primaries(l.panel).map((b) => b.textContent), label ? (name === "confirm" ? [label, label] : [label]) : []);
    });
  }

  it("translation off: the button is there but off, with the one line saying why", () => {
    const l = show("translation_off");
    assert.ok(button(l.panel, "Translate 114 Texts").disabled);
    assert.match(l.panel.textContent, /Translation runs are not part of this version\./);
  });

  // Changes not allowed: no button that writes the project; the preview stays.
  it("not approved offers Allow Changes only; read-only says so with no button", () => {
    for (const name of ["not_approved", "read_only"]) {
      const l = show(name);
      const labels = l.panel.querySelectorAll("button").filter((b) => visible(b, l.panel)).map((b) => b.textContent);
      for (const label of ["Translate 114 Texts", "Create Regional English", "Update Flutter Text List"]) {
        assert.ok(!labels.includes(label), `${name}: ${label}`);
      }
      assert.ok(labels.includes("Preview Texts"), name);
      assert.equal(labels.includes("Allow Changes"), name === "not_approved");
    }
    const l = show("not_approved");
    button(l.panel, "Allow Changes").click();
    assert.equal(l.posted[l.posted.length - 1].op, "approveProject");
    assert.match(show("read_only").panel.textContent, /Saropa Translate never changes this project\./);
  });

  it("a read-only project's cards carry the sentence with its reason, and no warning or failure mark", () => {
    const l = show("read_only", { approvalError: "Saropa Translate never changes this project.",
      readOnlyWhy: { why: "A reason." } });
    const marked = (root: FakeElement) => root.findAll((e) => e.classList.contains("level-attention") || e.classList.contains("level-problem"));
    for (const line of l.panel.querySelectorAll(".translate-approval-error")) {
      assert.equal(marked(line).length, 0);
    }
    const approval = l.panel.querySelectorAll(".kit-approval")[0];
    assert.equal(approval.findAll((e) => e.classList.contains("codicon-warning")).length, 0);
    assert.equal(approval.findAll((e) => e.getAttribute("title") === "A reason.").length, 1);
    assert.equal(marked(approval).length, 0);
  });

  // Fix (review): a frame update (run progress, a recheck) set the button's disabled from the run
  // bar alone, re-enabling Allow Changes while its own click was still being acted on.
  it("a frame update keeps Allow Changes waiting while its click is acted on", () => {
    const l = show("not_approved", { approvalSwitch: { allowed: false, token: "t1", busy: true } });
    // While busy the button says what is happening ("Allowing..."), not the act it was asked for.
    assert.ok(button(l.panel, "Allowing...").disabled, "waits from the first draw");
    l.send({ type: "frame", frame: { ...json(path.join(STATES, "not_approved", "frame.json")), tabs: [] } });
    assert.ok(button(l.panel, "Allowing...").disabled, "still waits after a frame update");
    // Not busy: the same frame update leaves it free.
    const free = show("not_approved", { approvalSwitch: { allowed: false, token: "t2" } });
    free.send({ type: "frame", frame: { ...json(path.join(STATES, "not_approved", "frame.json")), tabs: [] } });
    assert.ok(!button(free.panel, "Allow Changes").disabled);
  });

  it("states the model's tag and size, and what each language needs", () => {
    const l = show("ready");
    assert.match(l.panel.textContent, /Qwen 3 8B · qwen3:8b · 5\.2 GB/);
    // W9: each language row of the table says what the next run translates there.
    assert.match(l.panel.textContent, /51 left/);
  });

  it("Translate only asks; Preview and Fix Broken Texts are ops; rows have no ticks; held-back texts open Problems", () => {
    const l = show("ready");
    // The languages are chosen on Setup > Languages (UI plan 4.4b): no language row has a tick.
    assert.equal(l.panel.querySelectorAll("input.translate-tick").length, 0);
    button(l.panel, "Translate 114 Texts").click();
    button(l.panel, "Preview Texts").click();
    // W9 (UX redesign 7.2): a row with broken texts carries Finish, not the tab's primary.
    const fix = button(l.panel, "Finish Japanese");
    assert.ok(!fix.classList.contains("btn-primary"));
    fix.click();
    // The row's fix is Finish for that language: its click only opens Status.
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["status", { locale: "ja" }] });
    const ops = l.posted.filter((m) => m.type === "op").map((m) => m.op);
    assert.deepEqual(ops, ["translate", "preview"]);
    assert.equal(l.posted.filter((m) => m.type === "confirm").length, 0);
    const held = show("finished_held");
    button(held.panel, "Show 12 Held-Back Texts").click();
    assert.deepEqual(held.posted[held.posted.length - 1], { type: "switchTab", tab: "problems" });
  });

  // W3 (UX redesign 7.2): the steps stand where the Translate button is; only the first unmet step's fix is blue.
  it("the steps replace the button: numbered, the next step blue, a later one waits, a met one keeps its change", () => {
    const l = show("engine_missing");
    assert.ok(!l.panel.querySelectorAll("button").some((b) => b.textContent === "Translate 114 Texts" && visible(b, l.panel)));
    const rows = l.panel.querySelectorAll("li.translate-step");
    assert.deepEqual(rows.map((r) => r.dataset.step), ["ollama_installed", "ollama_running", "model_downloaded", "languages"]);
    assert.match(l.panel.textContent, /2 steps before the first run/);
    assert.match(rows[2].textContent, /Qwen 3 8B is not on this PC\.Waits for step 2/);
    // A step that waits has no button of its own: its fix needs the earlier one first.
    assert.equal(rows[2].querySelectorAll("button").length, 0);
    // The met languages step keeps Change Languages as text, never a boxed or blue button.
    const change = button(l.panel, "Change Languages");
    assert.ok(change.classList.contains("btn-link"));
    change.click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["languages", { section: "languages" }] });
    // No Open Engine: Start Ollama clears the step in place.
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Open Engine").length, 0);
  });

  // Owner bug report: a stopped engine is started where the run is blocked, not from Setup > Engine.
  it("a stopped engine is started from its step, which holds the start's run bar", () => {
    const l = show("engine_missing");
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Start Ollama").length, 1);
    button(l.panel, "Start Ollama").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "confirm", tab: "translate", confirmId: "start-engine" });
    const slots = l.panel.querySelectorAll(".run-slot").filter((s) => s.dataset.anchor === "engine");
    assert.equal(slots.length, 1);
    assert.ok(l.panel.querySelectorAll("li.translate-step")[1].contains(slots[0]), "under the step that offered it");
  });

  it("Download {model}, {size} as the next step sends its own token; a later independent fix is text", () => {
    const base = json(path.join(STATES, "engine_missing", "tabs", "translate.json"));
    const steps = [{ id: "ollama_installed", state: "done" }, { id: "ollama_running", state: "done" },
      { id: "model_downloaded", state: "blocked", model: "Qwen 3.5 9B", fix: { act: "download", token: "dl", model: "Qwen 3.5 9B", size: "6.6 GB" } },
      { id: "approval", state: "waiting", project: "contacts", fix: { act: "allow" } }];
    const l = show("engine_missing", { steps, engine: { ...base.engine, start: undefined } });
    assert.deepEqual(primaries(l.panel).map((b) => b.textContent), ["Download Qwen 3.5 9B, 6.6 GB"]);
    button(l.panel, "Download Qwen 3.5 9B, 6.6 GB").click();
    assert.deepEqual(l.posted.at(-1), { type: "confirm", tab: "translate", confirmId: "dl" });
    // Allow Changes is a later step here, so it is text, not a second blue button.
    const allow = button(l.panel, "Allow Changes");
    assert.ok(allow.classList.contains("btn-link") && !allow.classList.contains("btn-primary"));
    assert.match(l.panel.textContent, /Changes to contacts are not allowed\./);
  });
  // A failed start left Start Ollama on the card and again on the run bar under it.
  it("draws one Start Ollama when the run bar and its card hold the same button", () => {
    const l = show("engine_missing");
    const frame = { ...json(path.join(STATES, "engine_missing", "frame.json")), tabs: [] };
    const run = { id: "s1", tab: "translate", label: "Starting Ollama", phase: "failed", anchor: "engine", summary: "Ollama did not answer.",
      startedAt: "2026-12-03T10:00:00Z", endedAt: "2026-12-03T10:00:31Z", fix: { label: "Start Ollama", token: "start-engine" } };
    l.send({ type: "frame", frame: { ...frame, run } });
    const shown = () => l.win.document.body.querySelectorAll("button").filter((b: FakeElement) => b.textContent === "Start Ollama"
      && visible(b, l.win.document.body)).length;
    assert.equal(shown(), 1);
    // The card's copy folded away in a closed section is not on screen, so the bar keeps its button.
    const body = l.win.document.body;
    const barFix = () => body.querySelectorAll("span.run-fix")[0];
    const inBar = (b: FakeElement) => barFix().contains(b);
    const copy = body.querySelectorAll("button").filter((b: FakeElement) => b.dataset.token === "start-engine" && !inBar(b))[0];
    const section = l.win.document.createElement("details");
    copy.parentNode!.insertBefore(section, copy);
    section.appendChild(copy);
    section.fire("toggle");
    assert.equal(barFix().hidden, false);
    // Opened, the card's copy is the one button again.
    section.setAttribute("open", "");
    section.fire("toggle");
    assert.equal(barFix().hidden, true);
    // A different token is a different button: it stays.
    l.send({ type: "frame", frame: { ...frame, run: { ...run, id: "s2", fix: { label: "Start Ollama", token: "other" } } } });
    assert.equal(shown(), 2);
    // A card's copy on a tab that is not shown is off screen: the bar (with no card of its own) keeps its button.
    l.send({ type: "frame", frame: { ...frame, run: { ...run, id: "s3", tab: "translate", anchor: undefined } } });
    l.panel.hidden = true;
    l.send({ type: "frame", frame: { ...frame, run: { ...run, id: "s4", anchor: undefined } } });
    const bar = l.win.document.body.querySelectorAll("span.run-fix")[0];
    assert.equal(bar.hidden, false);
  });

  // Owner request: the paused bar of a translation run moved into the sidebar (its refused Resume's line and Show It go
  // with it: running.test.ts), so the page draws none, and the line under Translate says where Resume is.
  it("a paused translation run is one line on the page with no Resume; the line under Translate points to Activity", () => {
    const l = show("ready");
    const paused = { id: "p1", tab: "translate", label: "Translating", phase: "paused", startedAt: "2026-12-03T10:00:00Z",
      endedAt: "2026-12-03T10:00:00Z", done: 3, total: 10, pausable: true, notice: "A translation is running.", noticeSeq: 1,
      noticeFix: { label: "Show It", tab: "problems" } };
    l.send({ type: "frame", frame: { ...json(path.join(STATES, "ready", "frame.json")), tabs: [], paused } });
    const body = l.win.document.body;
    // Activity plan surface 6: one line with Show in Activity; Resume is on Activity only.
    const box = body.querySelectorAll(".run-paused")[0];
    assert.match(box.textContent, /Translating: paused\. Resume it on Activity\./);
    assert.ok(!body.querySelectorAll("button").some((b: FakeElement) => b.textContent === "Resume" && visible(b, body)));
    assert.match(l.panel.textContent, /A translation is paused\. Resume and Stop are on Activity\./);
  });

  // Review fix: the pointer replaced the line, so a Translate button disabled for another reason lost its reason.
  it("a paused run's pointer follows the reason a disabled Translate button gives; it does not replace it", () => {
    const l = show("ready", { selected: { texts: 0, languages: 0 } });
    const paused = { id: "p1", tab: "translate", label: "Translating", phase: "paused", startedAt: "2026-12-03T10:00:00Z",
      endedAt: "2026-12-03T10:00:00Z", done: 3, total: 10, pausable: true };
    l.send({ type: "frame", frame: { ...json(path.join(STATES, "ready", "frame.json")), tabs: [], paused } });
    assert.match(l.panel.textContent,
      /Nothing is left to translate in the chosen languages\. A translation is paused\. Resume and Stop are on Activity\./);
  });

  // Second review fix: a click that started nothing kept no outcome while a run was paused (the pointer replaced it).
  it("a click that started nothing keeps its note while a run is paused, with the pointer after it", () => {
    const l = show("ready", { translateStart: { note: "Nothing started: the texts changed. Press Translate again." } });
    const paused = { id: "p1", tab: "translate", label: "Translating", phase: "paused", startedAt: "2026-12-03T10:00:00Z",
      endedAt: "2026-12-03T10:00:00Z", done: 3, total: 10, pausable: true };
    l.send({ type: "frame", frame: { ...json(path.join(STATES, "ready", "frame.json")), tabs: [], paused } });
    assert.match(l.panel.textContent,
      /Nothing started: the texts changed\. Press Translate again\. A translation is paused\. Resume and Stop are on Activity\./);
  });

  // Second review fix: lastPhase stayed "<id>:running" through a pause, so a Resume (same id) was never announced.
  it("a pause and the Resume of the same run are each announced to a screen reader", () => {
    const l = show("running");
    const base = { ...json(path.join(STATES, "running", "frame.json")), tabs: [] };
    const live = () => l.win.document.body.querySelectorAll(".sr-only").filter((el: FakeElement) => el.getAttribute("aria-live") === "polite")
      .map((el: FakeElement) => el.textContent);
    l.send({ type: "frame", frame: { ...base, run: { ...base.run, phase: "paused" }, paused: { ...base.run, phase: "paused" } } });
    assert.ok(live().includes("Paused: Translating 114 texts"), live().join(" | "));
    l.send({ type: "frame", frame: { ...base } });
    assert.ok(live().includes("Started: Translating 114 texts"), live().join(" | "));
  });

  // A resumed run or a Review redo has no running languages on the tab; the frame's run is what points to Activity.
  it("a resumed translation run (no running languages on the tab) still points to Activity", () => {
    const l = show("running", { running: null });
    assert.match(l.panel.textContent, /Its progress, Pause and Stop are on Activity/);
    // Owner ruling: a run under way never holds the Translate button, the next one joins the Activity queue.
    assert.ok(!button(l.panel, "Translate 114 Texts").disabled);
  });

  // Review fix: the early return for a run drawn by the sidebar skipped the screen reader's "started" announcement.
  it("a translation run the sidebar shows is still announced to a screen reader once it starts", () => {
    const l = show("running");
    const live = l.win.document.body.querySelectorAll(".sr-only").filter((el: FakeElement) => el.getAttribute("role") === "status"
      && el.getAttribute("aria-live") === "polite");
    assert.ok(live.some((el: FakeElement) => el.textContent === "Started: Translating 114 texts"));
  });

  it("with no model chosen the step offers Use {model} in place, and Other Models opens Engine", () => {
    const steps = [{ id: "ollama_installed", state: "done" }, { id: "ollama_running", state: "done" },
      { id: "model_chosen", state: "blocked", model: "Qwen 3.5 9B", fix: { act: "use", token: "use", model: "Qwen 3.5 9B" }, more: { act: "others" } }];
    const l = show("engine_missing", { steps });
    assert.match(l.panel.textContent, /No model is chosen\. Qwen 3\.5 9B fits this graphics card\./);
    assert.deepEqual(primaries(l.panel).map((b) => b.textContent), ["Use Qwen 3.5 9B"]);
    button(l.panel, "Use Qwen 3.5 9B").click();
    assert.deepEqual(l.posted.at(-1), { type: "confirm", tab: "translate", confirmId: "use" });
    button(l.panel, "Other Models…").click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "benchmark" });
    // No model known to fit: Choose a Model opens Models.
    const none = show("engine_missing", { steps: [{ id: "model_chosen", state: "blocked", fix: { act: "choose" } }] });
    assert.match(none.panel.textContent, /No model is chosen\./);
    button(none.panel, "Choose a Model").click();
    assert.deepEqual(none.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "benchmark" });
    // Too big: Use {model} Instead.
    const big = show("engine_missing", { steps: [{ id: "model_fits", state: "blocked", model: "Big 14B",
      fix: { act: "smaller", token: "small", model: "Mid 9B" } }] });
    assert.match(big.panel.textContent, /Big 14B needs more graphics card memory than this PC has\./);
    button(big.panel, "Use Mid 9B Instead").click();
    assert.deepEqual(big.posted.at(-1), { type: "confirm", tab: "translate", confirmId: "small" });
  });

  it("no batch size or per-run model: each preview text sends its own op (UI plan 4.8)", () => {
    const l = show("preview", { run: { picked: 0 } });
    assert.equal(l.panel.querySelectorAll("input.translate-limit").length + l.panel.querySelectorAll("select.translate-model-select").length, 0);
    const pick = l.panel.querySelectorAll("input.translate-pick")[0];
    pick.checked = true;
    pick.dispatch("change");
    const sent = l.posted.filter((m) => m.type === "op");
    assert.deepEqual(sent.map((m) => m.op), ["pickText"]);
    assert.equal((sent[0].args as { on: boolean }).on, true);
    // Nothing starts from these fields: no confirmation was asked for.
    assert.equal(l.posted.filter((m) => m.type === "confirm").length, 0);
  });

  it("the languages, model and background lines are read-only, each with the button that changes it", () => {
    const l = show("ready", { modelLine: { main: "Qwen 3.5 9B", others: [{ language: "French", model: "Gemma 3 12B" }] }, background: false });
    // The table sits in the closed Languages section, so the languages line and its one Change Languages stay in
    // "This run"; the table's own head draws no second button.
    assert.match(l.panel.textContent, /Languages:French, German and 2 moreChange Languages/);
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Change Languages").length, 1);
    assert.match(l.panel.textContent, /This run/);
    assert.match(l.panel.textContent, /Languages:French, German and 2 moreChange LanguagesModel:/);
    assert.match(l.panel.textContent, /Model:Qwen 3\.5 9B \(French: Gemma 3 12B\)Change Model/);
    assert.match(l.panel.textContent, /Background:This project is not included\.Change Background/);
    button(l.panel, "Change Languages").click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["languages", { section: "languages" }] });
    button(l.panel, "Change Model").click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "benchmark" });
    button(l.panel, "Change Background").click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "projects" });
    // None of them is the tab's primary: Translate stays the one primary.
    assert.deepEqual(primaries(l.panel).map((b) => b.textContent), ["Translate 114 Texts"]);
  });

  // After the checking rules change: how many stored translations now fail, with the way to them in the same line.
  it("translations failing a newer check: a warning line with Show Failing Translations; none draws nothing", () => {
    const l = show("ready", { stricter: 1234 });
    assert.match(l.panel.textContent, /1,234 translations fail a check added after they were made\.Show Failing Translations/);
    const line = button(l.panel, "Show Failing Translations");
    // It only opens another tab: never the tab's blue button, which stays Translate.
    assert.ok(!line.classList.contains("btn-primary"));
    assert.deepEqual(primaries(l.panel).map((b) => b.textContent), ["Translate 114 Texts"]);
    line.click();
    assert.equal(l.posted.at(-1)!.op, "reviewStricter");
    // The warning carries its one icon on the line itself.
    assert.ok(line.parentNode!.querySelectorAll(".kit-status.level-attention").length === 1, "warning icon on the line");
    const one = show("ready", { stricter: 1 });
    assert.match(one.panel.textContent, /1 translation fails a check added after it was made\./);
    // Zero, or a host that sends no count: no line, no button and no green "0".
    for (const extra of [{ stricter: 0 }, {}]) {
      const none = show("ready", extra);
      assert.doesNotMatch(none.panel.textContent, /check added after/);
      assert.equal(none.panel.querySelectorAll("button").filter((b) => b.textContent === "Show Failing Translations" && visible(b, none.panel)).length, 0);
    }
  });

  it("a run that wrote texts offers Review Changes in {n} Files, which opens Finish", () => {
    const base = json(path.join(STATES, "finished_held", "tabs", "translate.json"));
    const l = show("finished_held", { changedFiles: 3 });
    assert.ok(base.result.written > 0);
    button(l.panel, "See Changes in 3 Files").click();
    assert.deepEqual(l.posted.at(-1), { type: "switchTab", tab: "finish" });
    // Without changed files there is nothing to review on Finish.
    const none = show("finished_held", { changedFiles: 0 });
    assert.equal(none.panel.querySelectorAll("button").filter((b) => /See Changes/.test(b.textContent)).length, 0);
  });

  it("with a confirm bar open the Translate button stays drawn, primary and enabled; the bar's click confirms by id", () => {
    const l = show("ready", { confirm: { id: "c1", text: "Translate 114 texts?", action: "Translate 114 Texts" } });
    const all = primaries(l.panel);
    // The button is neither hidden nor demoted nor disabled because a question is open: two buttons, both live.
    assert.equal(all.length, 2);
    assert.ok(all.every((b) => !b.disabled));
    // Either click works: the bar's confirms by id, the button's asks again (and so replaces the question).
    all.forEach((b) => b.click());
    assert.ok(l.posted.some((m) => m.type === "confirm" && m.confirmId === "c1"));
  });

  it("a switch or segment the tool refused is put back and enabled by the next state (no flip-and-disable)", () => {
    const settings = { about: "Choices for this project.", confirmId: null,
      nearby: { id: "nearby", label: "Show nearby texts as examples", about: "Why.", on: true, off: null, outcome: null },
      reuse: { id: "reuse", label: "Reuse", about: "Why.", value: "exact", off: null, outcome: null } };
    const l = show("ready");
    const win = l.win as unknown as { SaropaTranslateParts: { makeChoices(ctx: object, st: object): { content(s: object): unknown[] } };
      SaropaKit: { append(node: FakeElement, kids: unknown[]): void; settleOptimistic(scope: FakeElement): void }; document: FakeWindow["document"] };
    const ops: unknown[] = [];
    const ctx = { op: (name: string, args: unknown) => ops.push({ name, args }), confirm: () => undefined, openRef: () => undefined,
      command: () => undefined, confirmBar: () => null };
    const host = win.document.createElement("div");
    win.SaropaKit.append(host, win.SaropaTranslateParts.makeChoices(ctx, { settings, confirm: null }).content(settings));
    const sw = host.querySelectorAll("button").filter((b) => b.getAttribute("role") === "switch")[0];
    assert.ok(sw, "the switch is drawn");
    sw.click();
    assert.equal(sw.getAttribute("aria-checked"), "false", "flips at once");
    assert.ok(sw.disabled, "waits for the answer");
    const seg = host.querySelectorAll("button").filter((b) => b.classList.contains("translate-segment") && !b.classList.contains("is-on"))[0];
    assert.ok(seg, "the other reuse segment is drawn");
    seg.click();
    assert.ok(seg.disabled);
    assert.equal(ops.length, 2);
    // The tool refused: the tab's next state runs the revert. Both controls go back and can be clicked again.
    win.SaropaKit.settleOptimistic(host);
    assert.equal(sw.getAttribute("aria-checked"), "true", "the switch shows what the tool holds");
    assert.ok(!sw.disabled, "and can be clicked again");
    assert.ok(!seg.disabled, "the segment can be clicked again");
  });

  // UI guide 7.11: the not-allowed reason had no button. The row holds Allow Changes and it performs the act.
  it("a settings row held by changes not allowed carries its own Allow Changes, which sends approveProject", () => {
    const l = show("ready");
    const win = l.win as unknown as { SaropaTranslateParts: { makeChoices(ctx: object, st: object): { content(s: object): unknown[] } };
      SaropaKit: { append(node: FakeElement, kids: unknown[]): void }; document: FakeWindow["document"] };
    const ops: unknown[] = [];
    const ctx = { op: (name: string, args: unknown) => ops.push({ name, args }), confirm: () => undefined, openRef: () => undefined,
      command: () => undefined, confirmBar: () => null };
    const settings = { about: "Choices.", confirmId: null,
      nearby: { id: "nearby", label: "Show nearby texts as examples", about: "Why.", on: false, off: "not_allowed", outcome: null },
      reuse: { id: "reuse", label: "Reuse", about: "Why.", value: "exact", off: null, outcome: null } };
    const host = win.document.createElement("div");
    win.SaropaKit.append(host, win.SaropaTranslateParts.makeChoices(ctx, { settings, confirm: null, approval: "needed" }).content(settings));
    assert.doesNotMatch(host.textContent, /Use the switch/);
    const allow = host.querySelectorAll("button").filter((b) => b.textContent.trim() === "Allow Changes");
    assert.equal(allow.length, 1);
    allow[0].click();
    assert.deepEqual(ops, [{ name: "approveProject", args: undefined }]);
  });

  it("while a run goes the current language says so and the ticks are locked", () => {
    const l = show("running");
    // The run's progress is on Activity (Activity plan surface 7); the language row and the line say it here.
    assert.match(l.panel.textContent, /A run is working on this language\./);
    assert.match(l.panel.textContent, /Its progress, Pause and Stop are on Activity; Stop keeps everything already written\./);
    assert.ok(l.panel.querySelectorAll("input.translate-tick").every((b) => b.disabled));
  });
  // Owner UI rules: the log, the fix and the status live inside the card that owns them.
  it("the result card holds Open Log itself and never points at a bar above", () => {
    const base = json(path.join(STATES, "finished_held", "tabs", "translate.json"));
    const l = show("finished_held", { result: { ...base.result, log: "D:/run.log", logRef: "ref-run" } });
    assert.doesNotMatch(l.panel.textContent, /bar above/);
    button(l.panel, "Open Log").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "openRef", ref: "ref-run" });
  });

  // W9 (UX redesign 7.2): Translate Only {language} on a table row starts that language alone under the one-click rule.
  it("Translate Only sends the row's one-click token, or the op that asks first when the row has none", () => {
    const l = show("ready");
    // The label is "Translate" on every row; the accessible name says which language (owner report).
    assert.equal(named(l.panel, "Translate Only German").textContent, "Translate");
    named(l.panel, "Translate Only German").click();
    assert.deepEqual(l.posted.at(-1), { type: "confirm", tab: "translate", confirmId: "tok:only:de" });
    // A row with broken texts has Finish on the closed row, beside its Translate.
    assert.equal(button(l.panel, "Finish Japanese").textContent, "Finish Japanese");
    named(l.panel, "Translate Only Portuguese (Brazil)").click();
    assert.deepEqual(l.posted.at(-1), { type: "op", tab: "translate", op: "translateOnly", args: { locale: "pt-BR" } });
    // No row offers the repair or cleanup items: they moved to Problems.
    assert.ok(!/Write Safe Fixes|Retranslate Wrong|Remove Bad/.test(l.panel.textContent));
  });

  it("waiting language rows are plain: no Waiting badge, no frame; only the running one is badged", () => {
    const l = show("ready");
    assert.doesNotMatch(l.panel.textContent, /Waiting/);
    // W9: the rows are the home's language table (Overview's rows).
    const rows = l.panel.querySelectorAll("li.ov-row");
    assert.ok(rows.length > 0);
    assert.ok(rows.every((row) => !row.classList.contains("kit-framed")));
    const run = show("running");
    // The running language's row says so (the run's bar, with its "Translating" words, is in the sidebar now).
    assert.match(run.panel.textContent, /A run is working on this language\./);
  });

  it("names the model once: the engine card, not the line under the button", () => {
    const l = show("ready");
    assert.doesNotMatch(l.panel.textContent, /Model:/);
    assert.equal(l.panel.textContent.split("Qwen 3 8B").length - 1, 1);
  });

  it("with no regional language the fix is a button, not a sentence about another tab", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const l = show("ready", { regional: { ...base.regional, locales: [], create: [], writes: 0, changes: [], errors: 0 } });
    assert.doesNotMatch(l.panel.textContent, /Overview tab/);
    // UI plan 4.4c: the fix opens Setup > Languages, never a Check page.
    button(l.panel, "Add Regional English").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "command", command: "saropaTranslate.openScreen", args: ["languages", { section: "languages" }] });
  });

  it("regional files on disk that the settings lack read as found, not as Not set up, each with its fix", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const empty = { ...base.regional, locales: [], create: [], writes: 0, changes: [], errors: 0 };
    // A folder a settings resource reads: the button adds the languages.
    const covered = show("ready", { regional: { ...empty, found: [{ locale: "en-GB", folder: "one", covered: true }] } });
    assert.match(covered.panel.textContent, /Found on disk, not set up/);
    button(covered.panel, "Add Found Regional English").click();
    const sent = covered.posted[covered.posted.length - 1];
    assert.deepEqual([sent.type, sent.tab, sent.op], ["op", "translate", "regionalAddFound"]);
    // A folder no resource covers: its sentence, the folder, and Set Up This Folder (no Open Languages before a failure).
    const loose = show("ready", { regional: { ...empty, found: [{ locale: "en-AU", folder: "some/folder", covered: false }] } });
    assert.match(loose.panel.textContent, /no file set in this project's settings covers/);
    assert.match(loose.panel.textContent, /some\/folder/);
    assert.throws(() => button(loose.panel, "Add Found Regional English"));
    assert.throws(() => button(loose.panel, "Open Languages"));
    button(loose.panel, "Set Up This Folder").click();
    const sent2 = loose.posted[loose.posted.length - 1];
    assert.deepEqual([sent2.type, sent2.tab, sent2.op, sent2.args], ["op", "translate", "regionalSetUpFolder", { folder: "some/folder" }]);
    // After a failed set-up the card also offers Open Languages, where the file set is added by hand.
    const failed = show("ready", { regional: { ...empty, found: [{ locale: "en-AU", folder: "some/folder", covered: false }],
      foundNote: { level: "problem", line: "some/folder could not be set up." } } });
    button(failed.panel, "Open Languages").click();
    assert.deepEqual(failed.posted[failed.posted.length - 1], { type: "command", command: "saropaTranslate.openScreen", args: ["languages", { section: "languages" }] });
  });

  it("the same language in two uncovered folders gets a Set Up This Folder for each, also when it is already in the settings", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const found = [{ locale: "en-AU", folder: "one/msgs", covered: false }, { locale: "en-AU", folder: "two/msgs", covered: false }];
    // Nothing set up yet: the found card lists both folders, one button each, each naming its own folder.
    const empty = { ...base.regional, locales: [], create: [], writes: 0, changes: [], errors: 0 };
    const fresh = show("ready", { regional: { ...empty, found } });
    assert.equal(fresh.panel.querySelectorAll("button").filter((b) => b.textContent === "Set Up This Folder").length, 2);
    // The language is already in the settings (first folder set up): the normal card still offers the second folder.
    const later = show("ready", { regional: { ...base.regional, found: [found[1]] } });
    assert.match(later.panel.textContent, /two\/msgs/);
    button(later.panel, "Set Up This Folder").click();
    const sent = later.posted[later.posted.length - 1];
    assert.deepEqual([sent.op, sent.args], ["regionalSetUpFolder", { folder: "two/msgs" }]);
  });

  it("each uncovered folder has a closed Preview change section with the lines, or the reason there is none", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const empty = { ...base.regional, locales: [], create: [], writes: 0, changes: [], errors: 0 };
    const found = [{ locale: "en-AU", folder: "some/folder", covered: false }, { locale: "en-CA", folder: "other", covered: false }];
    const shown = show("ready", { regional: { ...empty, found, folderPreviews: {
      "some/folder": { lines: ["+ resources:", "+   {}", "~ resources[app].locales: [\"de\"]"], pinned: "These file sets keep the languages they have now: app (de)." },
      other: { lines: [], pinned: "", note: "No file set can be made from the files in this folder." } } } });
    const folds = shown.panel.findAll((n) => n.tagName === "details" && (n.getAttribute("data-fold") || "").startsWith("translate.regional.preview."));
    assert.equal(folds.length, 2);
    // Collapsed by default: the lines are inside a closed section, in the same card as the button.
    for (const f of folds) {
      assert.equal(f.hasAttribute("open"), false);
    }
    assert.match(folds[0].textContent, /\+ resources:/);
    assert.match(folds[0].textContent, /keep the languages they have now/);
    assert.match(folds[0].textContent, /Preview change3/);
    // The header says "No preview" once; the body is the sentence with the fix, not a repeat of it.
    assert.match(folds[1].textContent, /No file set can be made/);
    assert.equal((folds[1].textContent.match(/No preview/g) || []).length, 1);
    // The fix button is still there once per folder.
    assert.equal(shown.panel.querySelectorAll("button").filter((b) => b.textContent === "Set Up This Folder").length, 2);
    // An older host sends no previews: the card reads exactly as before, with no section.
    const older = show("ready", { regional: { ...empty, found } });
    assert.ok(!/Preview change/.test(older.panel.textContent));
  });

  it("after Add Found Regional English succeeds the normal card still says which languages were added", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    // The languages left the found list (no `found`), so the card is in its normal branch; the note must still draw.
    const done = show("ready", { regional: { ...base.regional, found: undefined,
      foundNote: { level: "ok", line: "Added English (Australia). Regional English now follows the spelling rules for them." } } });
    assert.match(done.panel.textContent, /Added English \(Australia\)\./);
    // A failure note keeps its Open Log in the normal branch too.
    const failed = show("ready", { regional: { ...base.regional, found: undefined,
      foundNote: { level: "problem", line: "The languages could not be added.", logRef: "ref-add" } } });
    assert.match(failed.panel.textContent, /could not be added/);
    button(failed.panel, "Open Log").click();
    assert.deepEqual(failed.posted[failed.posted.length - 1], { type: "openRef", ref: "ref-add" });
  });
});

describe("translate screen: regional ticks and the text list place", () => {

  it("two regional languages show a tick each; unticking sends regionalTick; none ticked turns the button off", () => {
    const two = { locales: ["en-GB", "en-AU"], writes: 2, create: [], changes: [], errors: 0, names: { "en-GB": "English (UK)", "en-AU": "English (Australia)" } };
    const l = show("ready", { regional: { ...two, off: [] } });
    const boxes = l.panel.querySelectorAll("input.translate-tick").filter((b) => /^Write /.test(b.getAttribute("aria-label") || ""));
    assert.equal(boxes.length, 2);
    assert.ok(boxes.every((b) => b.checked));
    boxes[1].checked = false;
    boxes[1].dispatch("change");
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "op", tab: "translate", op: "regionalTick", args: { locale: "en-AU", on: false } });
    const none = show("ready", { regional: { ...two, off: ["en-GB", "en-AU"] } });
    assert.match(none.panel.textContent, /Tick a language to write\./);
    assert.equal(button(none.panel, "Create Regional English").disabled, true);
    // One regional language has nothing to choose, so no ticks.
    const one = show("ready", { regional: { ...two, locales: ["en-GB"], off: [] } });
    assert.equal(one.panel.querySelectorAll("input.translate-tick").filter((b) => /^Write /.test(b.getAttribute("aria-label") || "")).length, 0);
  });

  it("the text list part shows the found paths with Change…, and a chosen place offers the update and Reset", () => {
    const place = (over: Record<string, unknown>) => ({ manifestPlace: { folder: null, template: null, canPick: true,
      found: { folder: "lib/l10n", template: "lib/l10n/app_en.arb" }, ...over } });
    const auto = show("ready", place({}));
    // UI plan 4.4c: the path, with "(found automatically)" as its note, never the note alone.
    assert.match(auto.panel.textContent, /Translation files folder:lib\/l10n\(found automatically\)Change Folder…/);
    assert.match(auto.panel.textContent, /English file:lib\/l10n\/app_en\.arb\(found automatically\)Change File…/);
    const changes = auto.panel.querySelectorAll("button").filter((b) => b.textContent === "Change Folder…" || b.textContent === "Change File…");
    changes[0].click();
    assert.deepEqual(auto.posted[auto.posted.length - 1], { type: "op", tab: "translate", op: "manifestFolder", args: null });
    changes[1].click();
    assert.deepEqual(auto.posted[auto.posted.length - 1], { type: "op", tab: "translate", op: "manifestTemplate", args: null });
    // UX redesign 5.2 (one blue button per tab): Update Flutter Text List is gray unless it is the primary.
    const update = button(auto.panel, "Update Flutter Text List");
    assert.equal(update.classList.contains("btn-secondary"), !update.classList.contains("btn-primary"));
    const chosen = show("ready", { manifest: { stale: false, differences: [] }, ...place({ folder: "D:/p/lib/l10n" }) });
    assert.match(chosen.panel.textContent, /D:\/p\/lib\/l10n/);
    assert.ok(button(chosen.panel, "Update Flutter Text List"));
    button(chosen.panel, "Find Files Automatically").click();
    assert.deepEqual(chosen.posted[chosen.posted.length - 1], { type: "op", tab: "translate", op: "manifestReset", args: null });
  });

  it("plan 6b: Update Flutter Text List sends its one-click token, and the card's Undo sends its own", () => {
    const l = show("ready", { manifestUpdate: { token: "m1" },
      listUndo: { text: "The old Flutter text list is kept as a backup.", tone: "neutral", token: "u1" } });
    button(l.panel, "Update Flutter Text List").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "confirm", tab: "translate", confirmId: "m1" });
    assert.match(l.panel.textContent, /kept as a backup/);
    button(l.panel, "Undo").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "confirm", tab: "translate", confirmId: "u1" });
    // While its click runs the button waits; after a refusal only the sentence and Open Log show.
    const busy = show("ready", { listUndo: { text: "x", tone: "neutral", token: "u1", busy: true } });
    assert.equal(button(busy.panel, "Undoing...").disabled, true);
    const done = show("ready", { listUndo: { text: "Not undone: run the action again or edit the file.", tone: "bad", token: null, logRef: "L" } });
    assert.ok(!done.panel.querySelectorAll("button").some((b) => (b.textContent || "").trim() === "Undo"));
    button(done.panel, "Open Log").click();
    assert.deepEqual(done.posted[done.posted.length - 1], { type: "openRef", ref: "L" });
  });
});

// UI style guide 7.11: no warning without its fix in the same card (button, one plain sentence, or neutral).
describe("translate screen: every warning has its fix", () => {

  it("a stopped run says to press the button again and keeps its sentence out of other states", () => {
    const l = show("stopped");
    assert.match(l.panel.textContent, /Start the run again to finish it\. Texts already written are kept\./);
    assert.doesNotMatch(show("ready").panel.textContent, /Start the run again to finish it/);
  });

  it("an uncounted result offers Count Again inside the result card", () => {
    const base = json(path.join(STATES, "stopped", "tabs", "translate.json"));
    const l = show("stopped", { result: { ...base.result, phase: "unknown", level: "attention", log: null, logRef: null } });
    button(l.panel, "Count Again").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "refresh" });
  });

  it("a failed run with no log reachable says what to do; with a log it offers Open Log instead", () => {
    const base = json(path.join(STATES, "stopped", "tabs", "translate.json"));
    const bare = show("stopped", { result: { ...base.result, phase: "failed", level: "problem", log: null, logRef: null } });
    assert.match(bare.panel.textContent, /Start the run again to finish it/);
    const logged = show("stopped", { result: { ...base.result, phase: "failed", level: "problem", log: "D:/x.log", logRef: "ref-x" } });
    assert.doesNotMatch(logged.panel.textContent, /Start the run again to finish it/);
    assert.match(logged.panel.textContent, /Read the log, then start the run again\./);
    assert.ok(button(logged.panel, "Open Log"));
  });

  it("a failed run says its cause and fix in the result card, with one button that clears it", () => {
    const base = json(path.join(STATES, "stopped", "tabs", "translate.json"));
    const cause = { line: "Ollama is not running.", fix: "Start it on This PC > Engine. Then try again.",
      action: { label: "Open Engine", tab: "engines" } };
    const l = show("ready", { result: { ...base.result, phase: "failed", level: "problem", log: "D:/x.log", logRef: "ref-x", cause } });
    assert.match(l.panel.textContent, /Ollama is not running\.Start it on This PC > Engine\. Then try again\./);
    assert.doesNotMatch(l.panel.textContent, /Read the log, then press the button again|Press the button again to finish/);
    button(l.panel, "Open Engine").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "command", command: "saropaTranslate.openScreen", args: "engines" });
    assert.ok(button(l.panel, "Open Log"));
  });

  it("a model short of graphics memory is named once, in GB, with the MB to free and the button to press", () => {
    const base = json(path.join(STATES, "stopped", "tabs", "translate.json"));
    const cause = { code: "vram", model: "qwen3.5:9b", need: "6.60", free: "6.55", short: 56, smaller: true };
    const l = show("ready", { result: { ...base.result, phase: "failed", level: "problem", log: "D:/x.log", logRef: "ref-x", causes: [cause] } });
    assert.match(l.panel.textContent, /qwen3\.5:9b was not loaded: it needs 6\.60 GB of free graphics memory, and 6\.55 GB is free\./);
    assert.match(l.panel.textContent, /Free 56 MB or more: close apps that use the graphics card, such as browsers\. Then press Translate 114 Texts\./);
    // Fix (owner bug): the smaller-model line links the Models tab where Use This Model chooses it; the model is named once, above.
    assert.match(l.panel.textContent, /Or choose a smaller model on This PC > Models/);
    assert.ok([...l.panel.querySelectorAll("a")].some((a: any) => /This PC > Models/.test(a.textContent)), "the Models tab is a link");
    assert.equal(l.panel.textContent.split("qwen3.5:9b").length - 1, 1);
    assert.doesNotMatch(l.panel.textContent, /Press the button again/);
    assert.ok(button(l.panel, "Open Log"));
    assert.deepEqual(l.win.warnings.filter((w) => w.startsWith("missing-string")), []);
  });

  it("every other refusal has words and a fix; a missing download offers Open Engine", () => {
    const base = json(path.join(STATES, "stopped", "tabs", "translate.json"));
    for (const code of ["vram_unknown", "not_pulled", "not_resident", "load_failed"]) {
      const cause = { code, model: "m:1b", need: null, free: null, short: null, smaller: false };
      const l = show("ready", { result: { ...base.result, phase: "failed", level: "problem", causes: [cause] } });
      assert.deepEqual(l.win.warnings.filter((w) => w.startsWith("missing-string")), [], code);
      assert.match(l.panel.textContent, /Then press Translate 114 Texts\./, code);
      assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Open Engine").length, code === "not_pulled" ? 1 : 0, code);
    }
  });

  it("low graphics memory warns once in the engine card, with the MB to free and Check Again", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const tag = base.engine.models[0].tag;
    const l = show("ready", { engine: { ...base.engine, level: "attention",
      memory: [{ code: "vram", model: tag, need: "6.60", free: "6.55", short: 56, smaller: false }] } });
    assert.match(l.panel.textContent, /Too little free graphics memory to load this model: 6\.60 GB needed, 6\.55 GB free\./);
    assert.match(l.panel.textContent, /Free 56 MB or more: close apps that use the graphics card, such as browsers\./);
    button(l.panel, "Check Again").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "refresh" });
    // The warning blocks nothing: Translate stays the primary and is on.
    assert.deepEqual(primaries(l.panel).map((b) => b.textContent), ["Translate 114 Texts"]);
    assert.equal(button(l.panel, "Translate 114 Texts").disabled, false);
    const unknown = show("ready", { engine: { ...base.engine, level: "attention",
      memory: [{ code: "vram_unknown", model: tag, need: null, free: null, short: null, smaller: false }] } });
    assert.match(unknown.panel.textContent, /Restart the PC, or reinstall the NVIDIA driver\./);
    assert.deepEqual([...l.win.warnings, ...unknown.win.warnings].filter((w) => w.startsWith("missing-string")), []);
    assert.doesNotMatch(show("ready").panel.textContent, /graphics memory/);
  });

  it("both graphics memory fixes name the apps to close, or say closing apps is not enough", () => {
    const ready = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const stopped = json(path.join(STATES, "stopped", "tabs", "translate.json"));
    const cause = { code: "vram", model: ready.engine.models[0].tag, need: "6.60", free: "6.46", short: 146, smaller: false,
      apps: [{ name: "Firefox", mb: 581 }, { name: "WhatsApp", mb: 174 }], appsEnough: true };
    const warn = (c: unknown) => show("ready", { engine: { ...ready.engine, level: "attention", memory: [c] } });
    const failed = (c: unknown) => show("ready", { result: { ...stopped.result, phase: "failed", level: "problem", causes: [c] } });
    assert.match(warn(cause).panel.textContent, /Free 146 MB or more: close Firefox \(581 MB\), WhatsApp \(174 MB\)\./);
    const card = failed(cause);
    assert.match(card.panel.textContent, /close Firefox \(581 MB\), WhatsApp \(174 MB\)\. Then press Translate 114 Texts\./);
    button(card.panel, "Check Again").click();
    assert.deepEqual(card.posted[card.posted.length - 1], { type: "refresh" });
    const none = { ...cause, apps: [], appsEnough: false };
    assert.match(warn(none).panel.textContent, /Closing apps cannot free 146 MB\. Restart the PC\./);
    assert.match(failed(none).panel.textContent, /Closing apps cannot free 146 MB\. Restart the PC, then press Translate 114 Texts\./);
    const fits = failed({ ...cause, fits: true });
    assert.match(fits.panel.textContent, /Enough graphics memory is free now\. Press Translate 114 Texts\./);
    assert.doesNotMatch(fits.panel.textContent, /close Firefox/);
    assert.deepEqual([...card.win.warnings, ...fits.win.warnings].filter((w) => w.startsWith("missing-string")), []);
  });

  it("a load that outgrew its measured size says once that the estimate is back", () => {
    const base = json(path.join(STATES, "stopped", "tabs", "translate.json"));
    const cause = { code: "not_resident", model: "m:1b", need: null, free: null, short: null, smaller: false, measuredDropped: true };
    const l = show("ready", { result: { ...base.result, phase: "failed", level: "problem", causes: [cause] } });
    assert.equal(l.panel.textContent.split("The measured memory size did not hold, so the memory check no longer uses it.").length, 2);
    assert.match(l.panel.textContent, /Then press Translate 114 Texts\./);
    assert.deepEqual(l.win.warnings.filter((w) => w.startsWith("missing-string")), []);
  });

  it("with translation off the headline is plain info, not a warning", () => {
    const l = show("translation_off");
    assert.equal(l.panel.querySelectorAll(".kit-headline.tone-warn").length, 0);
    assert.equal(l.panel.querySelectorAll(".kit-headline.tone-info").length, 1);
    assert.equal(show("ready").panel.querySelectorAll(".kit-headline.tone-warn").length, 1);
  });

  // Owner (2027-01-02): "Why are they separated? How does this help users?" A run writes regional English too.
  it("the headline and the button count regional English as Translate's own, in two parts", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const total = base.total as number;
    const l = show("ready", { focus: null, selected: { ...base.selected, texts: total },
      left: { left: total + 200 + 30, next: { translate: total, rules: 200, by_hand: 30 }, changed: 0 } });
    const both = (total + 200).toLocaleString("en-US");
    assert.ok(l.panel.textContent.includes(`${(total + 230).toLocaleString("en-US")} left: ${both} for Translate30 for the AI export`));
    // Each number opens exactly the texts it counts.
    for (const b of l.panel.querySelectorAll("button").filter((e) => / for (Translate|the AI export)/.test(e.textContent))) { b.click(); }
    assert.deepEqual(l.posted.filter((m) => m.type === "command").map((m) => m.args), [["problems", { next: "translate" }], ["problems", { next: "by_hand" }]]);
    assert.ok(l.panel.querySelectorAll("button").some((b) => b.textContent === `Translate ${both} Texts`));
  });

  // Owner (2027-01-02): one button does the whole job; Translate stays for one language.
  it("Finish is the one blue button for every language, Translate alone waits in the menu", () => {
    const l = show("ready", { focus: null, finishAll: { token: "fin-1", running: false }, translateStart: { token: "tr-1" } });
    const named = (label: RegExp) => l.panel.querySelectorAll("button").filter((b) => label.test(b.textContent))[0];
    const finish = named(/^Finish$/);
    const go = named(/^Translate [\d,]+ Texts$/);
    assert.ok(finish && !finish.hidden && finish.classList.contains("btn-primary"));
    assert.ok(go.classList.contains("kit-overflow") && !go.classList.contains("btn-primary"));
    assert.match(l.panel.textContent, /Nothing is uploaded/);
    finish.click();
    // Status's own token, so it is the same Finish, and the tab that shows its steps opens.
    assert.ok(l.posted.some((m) => m.type === "confirm" && m.tab === "status" && m.confirmId === "fin-1"));
    assert.ok(l.posted.some((m) => m.type === "command" && JSON.stringify(m.args) === JSON.stringify(["status", {}])));
    // The menu's click carries no one-click go-ahead, so Translate asks first.
    go.click();
    assert.ok(l.posted.some((m) => m.type === "op" && m.op === "translate"));
    assert.ok(!l.posted.some((m) => m.confirmId === "tr-1"));
  });

  it("one language in focus, or no Finish to offer, keeps Translate blue; a running Finish only shows its progress", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const blue = (extra: Record<string, unknown>) => show("ready", extra).panel.querySelectorAll("button").filter((b) => b.classList.contains("btn-primary") && !b.hidden).map((b) => b.textContent);
    const one = base.languages[0];
    assert.match(blue({ focus: { locale: one.locale, name: one.name, seq: 1 }, finishAll: { token: "f", running: false } }).join(), /^Translate/);
    assert.match(blue({ focus: null, finishAll: null }).join(), /^Translate/);
    const l = show("ready", { focus: null, finishAll: { token: null, running: true } });
    assert.match(l.panel.textContent, /Show Progress/);
    l.panel.querySelectorAll("button").filter((b) => b.textContent === "Show Progress")[0].click();
    assert.ok(!l.posted.some((m) => m.type === "confirm"));
  });

  it("with regional English alone left, Translate writes it and needs no engine", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const l = show("ready", { focus: null, total: 0, selected: { texts: 0, languages: 0 }, regional: { ...base.regional, writes: 2 }, regionalWrite: null,
      left: { left: 2, next: { translate: 0, rules: 2, by_hand: 0 }, changed: 0 }, engine: { ...base.engine, items: [{ id: "missing" }] } });
    const go = l.panel.querySelectorAll("button").filter((b) => b.textContent === "Translate 2 Texts")[0];
    assert.ok(go && !go.disabled && go.classList.contains("btn-primary"));
    go.click();
    assert.ok(l.posted.some((m) => m.type === "op" && m.op === "regional"));
    assert.doesNotMatch(l.panel.textContent, /Every language is translated|nothing left to do/);
  });

  it("texts the spelling rules cannot make never raise the regional card", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const l = show("ready", { regional: { ...base.regional, writes: 0, create: [], changes: [], errors: 3 } });
    assert.match(l.panel.textContent, /3 texts have no spelling rule and stay as they are\./);
    // The note says nothing is to be done; the card is green because nothing waits.
    assert.match(l.panel.textContent, /Regional English is up to date/);
  });

  // Plan 5.1 (item 4): Allow Changes inline where a write is blocked, not a sentence pointing elsewhere.
  it("while changes are not allowed, regional and list cards carry their own Allow Changes; read-only has no warning for them", () => {
    const needed = show("not_approved");
    const cardsOf = (panel: FakeElement) => panel.querySelectorAll(".kit-card").filter((c) => /Regional English|Flutter text list/.test(c.textContent));
    const allowIn = (c: FakeElement) => c.querySelectorAll("button").filter((b) => b.textContent === "Allow Changes");
    const neededCards = cardsOf(needed.panel);
    assert.ok(neededCards.length >= 2);
    for (const c of neededCards) {
      const buttons = allowIn(c);
      assert.equal(buttons.length, 1);
      // W3 owner brief: a setup act is never the prominent button of a work card, so it is the gray secondary.
      assert.ok(buttons[0].classList.contains("btn-secondary") && !buttons[0].classList.contains("btn-primary"));
    }
    assert.doesNotMatch(needed.panel.textContent, /Press Allow Changes first\./);
    const ro = show("read_only");
    assert.equal(cardsOf(ro.panel).reduce((n, c) => n + allowIn(c).length, 0), 0);
    // Read-only: nothing can clear Regional English or the list, so neither carries a warning level.
    const roCards = ro.panel.querySelectorAll(".kit-card").filter((c) => /Regional English|Flutter text list/.test(c.textContent));
    assert.ok(roCards.length >= 2);
    assert.ok(roCards.every((c) => c.querySelectorAll(".level-attention").length === 0));
  });

});

describe("translate screen: language handed over from Problems", () => {
  it("shows the one-line note and scrolls the table's row into view once; sends no op", () => {
    const scrolled: string[] = [];
    // The fake DOM has no scrollIntoView; record the calls to prove the row is brought into view.
    (FakeElement.prototype as unknown as { scrollIntoView: () => void }).scrollIntoView = function (this: FakeElement) {
      scrolled.push(String(this.dataset?.locale));
    };
    try {
      const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
      const lang = base.languages[0];
      const l = show("ready", { focus: { locale: lang.locale, name: lang.name, seq: 1 } });
      assert.ok(l.panel.textContent.includes("Only " + lang.name + " is in the next run."));
      // Its way back sits beside it: the note is never a state without its fix.
      button(l.panel, "Include All Languages").click();
      assert.deepEqual(l.posted.at(-1), { type: "op", tab: "translate", op: "allLanguages", args: null });
      assert.deepEqual(scrolled, [lang.locale]);
      const before = l.posted.length;
      // The same request again (a redraw) neither scrolls again nor sends anything.
      l.send({ type: "tab", tab: "translate", version: 2, state: { ...base, focus: { locale: lang.locale, name: lang.name, seq: 1 } } });
      assert.deepEqual(scrolled, [lang.locale]);
      assert.equal(l.posted.length, before);
      // A new request scrolls again.
      l.send({ type: "tab", tab: "translate", version: 3, state: { ...base, focus: { locale: lang.locale, name: lang.name, seq: 2 } } });
      assert.equal(scrolled.length, 2);
    } finally {
      delete (FakeElement.prototype as unknown as { scrollIntoView?: unknown }).scrollIntoView;
    }
  });

  it("shows no note without a focus", () => {
    const l = show("ready");
    assert.ok(!l.panel.textContent.includes("is in the next run"));
  });
});

describe("translate screen: regional varieties and Regional differences (WS27)", () => {
  const regional = { locales: ["en-GB", "pt-PT"], writes: 3, create: [], changes: [], errors: 0, off: [], otherLanguages: true,
    names: { "en-GB": "English (UK)", "pt-PT": "Portuguese (Portugal)" } };
  const note = (id: string, count: number, fixes: Record<string, unknown>[], over: Record<string, unknown> = {}) =>
    ({ id, level: "attention", count, fixes, allowFirst: false, ...over });
  const row = { key: "bus", english: "Bus", base: "ônibus", result: "autocarro", current: "ônibus", madeBy: "local_model", action: "write",
    refusal: null, diff: [{ text: "ônibus", change: "removed" }, { text: "autocarro", change: "added" }] };
  const varieties = (preview: Record<string, unknown> | null) => ({ adapt: null, languages: [{ locale: "pt", name: "Portuguese", base: "pt-BR",
    baseName: "Portuguese (Brazil)", adapt: false,
    notes: [note("written_in_unset", 4, [{ fix: "writtenIn", tag: "pt-BR", name: "Portuguese (Brazil)" }, { fix: "writtenIn", tag: "pt-PT", name: "Portuguese (Portugal)" }])],
    tags: [{ tag: "pt-PT", name: "Portuguese (Portugal)", kind: "region", writes: 3, copies: 0, removals: 0, postEdits: 0,
      notes: [note("outdated_adapted", 2, [], { allowFirst: true }), note("same_as_base", 9, [], { level: "neutral" })] }] }],
    preview });
  const ready = { status: "ready", picked: "pt-PT", log: null, logRef: null, loading: false,
    tags: [{ tag: "pt-PT", name: "Portuguese (Portugal)", baseName: "Portuguese (Brazil)", kind: "region", total: 30, adaptNotPreviewed: false,
      copies: 0, rows: [row], more: true }, { tag: "es-MX", name: "Spanish (Mexico)", baseName: "Spanish (Spain)", kind: "region", total: 0,
      adaptNotPreviewed: true, copies: 0, rows: [], more: false }] };

  it("the card is Create Regional Varieties; each warning shows its fix or where to allow changes", () => {
    const l = show("ready", { regional, varieties: varieties(ready) });
    assert.match(l.panel.textContent, /Regional Varieties/);
    assert.match(l.panel.textContent, /4 texts wait until you say what the existing Portuguese texts were written in\./);
    button(l.panel, "Mark Texts as Portuguese (Portugal)").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "op", tab: "translate", op: "varietyFix",
      args: { fix: "writtenIn", locale: "pt", tag: "pt-PT" } });
    // The fix needs Allow Changes: the note says where it is instead of a button.
    assert.match(l.panel.textContent, /2 adapted texts are outdated[^]*Press Allow Changes first\./);
    assert.match(l.panel.textContent, /9 texts are the same as the base\./);
    button(l.panel, "Create Regional Varieties");
  });

  it("Regional differences draws base against variety with struck and underlined words, Now and Show more", () => {
    const l = show("ready", { regional, varieties: varieties(ready) });
    assert.match(l.panel.textContent, /Regional differences/);
    assert.match(l.panel.textContent, /Portuguese \(Brazil\) \(base\)/);
    const del = l.panel.querySelectorAll("del")[0];
    const ins = l.panel.querySelectorAll("ins")[0];
    assert.equal(del.textContent, "ônibus");
    assert.equal(ins.textContent, "autocarro");
    assert.equal(ins.getAttribute("aria-label"), "Added: autocarro");
    assert.match(l.panel.textContent, /Now: ônibus \(translated by a model\)/);
    button(l.panel, "Show More Differences").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "op", tab: "translate", op: "varietyMore", args: { tag: "pt-PT" } });
    // One pick per version; a pick sends varietyPick.
    const pick = l.panel.querySelectorAll("button.kit-chip").filter((b) => (b.textContent || "").includes("es-MX"))[0];
    pick.click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "op", tab: "translate", op: "varietyPick", args: { tag: "es-MX" } });
  });

  it("no differences is a success line; a failed preview shows its log; the first check shows skeleton rows", () => {
    const none = show("ready", { regional, varieties: varieties({ ...ready, tags: [{ ...ready.tags[1] }], picked: "es-MX" }) });
    assert.match(none.panel.textContent, /No differences: every text matches the base/);
    const failed = show("ready", { regional, varieties: varieties({ status: "failed", tags: [], picked: null, log: "D:/logs/x.log", logRef: "ref:1", loading: false }) });
    assert.match(failed.panel.textContent, /The regional differences could not be read\./);
    button(failed.panel, "Open Log");
    const checking = show("ready", { regional, varieties: varieties({ status: "checking", tags: [], picked: null, log: null, logRef: null, loading: false }) });
    assert.ok(checking.panel.querySelectorAll(".kit-skeleton").length > 0);
  });
});

describe("translate screen: handover walk fixes", () => {
  const stateOf = (name: string) => json(path.join(STATES, name, "tabs", "translate.json"));
  const frameOf = (name: string, over: Record<string, unknown> = {}) => ({ ...json(path.join(STATES, name, "frame.json")), tabs: [], ...over });
  const labels = (panel: FakeElement) => primaries(panel).map((b) => b.textContent);

  // Owner ruling (contacts report): an engine check still under way is information; Translate stays on and blue.
  it("ticked preview texts name the button's count, and the engine check under way leaves Translate on", () => {
    assert.ok(button(show("preview", { run: { picked: 2 } }).panel, "Translate 2 Texts"));
    const base = stateOf("ready");
    const l = show("ready", { engine: { ...base.engine, level: "checking", items: [{ id: "checking", level: "checking" }] } });
    assert.equal(button(l.panel, "Translate 114 Texts").disabled, false);
    assert.doesNotMatch(l.panel.textContent, /Finish (the engine|this) checklist/);
    assert.deepEqual(primaries(l.panel).map((b) => b.textContent), ["Translate 114 Texts"]);
  });

  it("an engine that could not be checked offers Check Again in its step", () => {
    const base = stateOf("ready");
    const l = show("ready", { engine: { ...base.engine, level: "problem", items: [{ id: "unreadable", level: "problem" }] },
      steps: [{ id: "engine_checked", state: "blocked", fix: { act: "recheck" } }] });
    assert.match(l.panel.textContent, /The engine could not be checked\./);
    button(l.panel, "Check Again").click();
    assert.deepEqual(l.posted.at(-1), { type: "refresh" });
  });

  it("a paused run demotes Translate, and the question says the paused run is replaced", () => {
    const l = show("ready", { confirm: null });
    const paused = { id: "p1", tab: "translate", label: "Translating", phase: "paused", startedAt: "2026-12-03T10:00:00Z" };
    l.send({ type: "frame", frame: frameOf("ready", { paused }) });
    assert.ok(!labels(l.panel).includes("Translate 114 Texts"));
    l.send({ type: "tab", tab: "translate", version: 2, state: { ...stateOf("ready"), confirm: { id: "c1", text: "Translate 114 texts?", action: "Translate 114 Texts" } } });
    assert.match(l.panel.textContent, /Translate 114 texts\? The paused run is replaced and cannot be resumed\./);
  });

  it("a handed-over language with nothing left makes Include All Languages the primary", () => {
    const base = stateOf("ready");
    const l = show("ready", { focus: { locale: "de", name: "German", seq: 1 }, selected: { texts: 0, languages: 0 }, languages: base.languages });
    assert.deepEqual(labels(l.panel), ["Include All Languages"]);
    assert.match(l.panel.textContent, /Nothing is left to translate in the chosen languages\./);
  });

  it("a finished run with nothing left makes Finish the primary and drops Nothing to do here", () => {
    const result = { ...stateOf("finished_held").result, level: "ok", written: 1, left: 0 };
    const l = show("nothing_to_do", { result, changedFiles: 2, regional: null, manifest: null });
    assert.deepEqual(labels(l.panel), ["See Changes in 2 Files"]);
    assert.doesNotMatch(l.panel.textContent, /Nothing to do here\./);
    assert.match(l.panel.textContent, /1 text written\./);
  });

  it("a run whose texts could not be counted says so; a refusal with its own fix adds no retry sentence", () => {
    const base = stateOf("stopped");
    const lost = show("stopped", { result: { ...base.result, phase: "failed", level: "problem", written: 0, left: 0, uncounted: true, log: null, logRef: null } });
    assert.match(lost.panel.textContent, /The run did not finish\. The texts could not be counted\./);
    assert.doesNotMatch(lost.panel.textContent, /Nothing ran\./);
    button(lost.panel, "Count Again");
    const refused = show("stopped", { result: { ...base.result, phase: "failed", level: "attention", written: 0, left: 0, fixInLine: true,
      line: "Click the button again.", log: null, logRef: null } });
    assert.doesNotMatch(refused.panel.textContent, /Start the run again to finish it/);
  });

  // Owner ruling (contacts report): the count is information only. A failed count keeps its card (reason, Count Again,
  // Open Log) and Translate stays on and blue; without numbers it carries none.
  it("a failed count keeps the run slot, labels the old rows and leaves Translate on as the blue button", () => {
    const l = show("ready", { status: "failed", error: { log: "x.log", logRef: "ref:log" } });
    assert.equal(button(l.panel, "Translate 114 Texts").disabled, false);
    assert.ok(button(l.panel, "Translate 114 Texts").classList.contains("btn-primary"), "Translate is the blue button");
    assert.ok(!button(l.panel, "Open Log").classList.contains("btn-primary"), "Open Log is not");
    button(l.panel, "Count Again");
    const blind = show("ready", { status: "failed", counted: false, total: 0, languages: [], selected: { texts: 0, languages: 0 },
      error: { log: "x.log", logRef: "ref:log" } });
    const go = button(blind.panel, "Translate Texts");
    assert.equal(go.disabled, false, "no count, still on");
    assert.ok(go.classList.contains("btn-primary"));
    assert.match(blind.panel.textContent, /The texts are not counted yet, so the run finds them\./);
    const counting = show("ready", { status: "counting", counted: false, total: 0, languages: [], selected: { texts: 0, languages: 0 } });
    assert.equal(button(counting.panel, "Translate Texts").disabled, false, "a count still running does not hold it");
    assert.match(counting.panel.textContent, /Translate does not wait for the count\./);
    assert.match(l.panel.textContent, /These counts are from the last good check\./);
    const slot = l.panel.querySelectorAll(".run-slot").filter((x) => x.dataset.anchor === "translate")[0];
    const empty = show("failed", { total: 0, languages: [] });
    const kept = empty.panel.querySelectorAll(".run-slot").filter((x) => x.dataset.anchor === "translate")[0];
    assert.ok(slot && kept && visible(kept, empty.panel));
  });

  it("a read-only project has no yellow headline and no engine primary", () => {
    const missing = stateOf("engine_missing").engine;
    const l = show("read_only", { engine: missing });
    assert.equal(l.panel.querySelectorAll(".kit-headline.tone-warn").length, 0);
    assert.ok(!labels(l.panel).includes("Start Ollama"));
  });

  it("a frame update leaves Create Regional off with nothing ticked", () => {
    const regional = { locales: ["en-GB", "en-AU"], writes: 2, create: [], changes: [], errors: 0, names: {}, off: ["en-GB", "en-AU"] };
    const l = show("ready", { regional });
    l.send({ type: "frame", frame: frameOf("ready") });
    assert.equal(button(l.panel, "Create Regional English").disabled, true);
  });

  it("the first check's step text follows the frame", () => {
    const l = show("not_checked");
    l.send({ type: "frame", frame: frameOf("not_checked", { rechecking: { label: "Reading texts", done: 1, total: 3 } }) });
    assert.match(l.panel.textContent, /Reading texts/);
  });

  it("Create Regional Varieties' result is named for it, and a refused Translate shows the engine's fix there", () => {
    const base = stateOf("ready");
    const regional = { ...base.regional, otherLanguages: true };
    const result = { kind: "regional", level: "ok", phase: "finished", written: 2, left: 0, line: "", log: null, logRef: null };
    assert.match(show("ready", { regional, result }).panel.textContent, /Regional varieties written\./);
    const l = show("ready", { regional, varietyRefusal: { name: "Portuguese", item: { id: "model_missing", level: "problem", model: "Q" } } });
    assert.match(l.panel.textContent, /Portuguese cannot be translated yet\.The chosen model is not downloaded/);
    button(l.panel, "Open Engine").click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "engines" });
  });

  it("Adapt with the Model is drawn once when a note offers it", () => {
    const regional = { ...stateOf("ready").regional, otherLanguages: true };
    const varieties = { adapt: { locales: ["pt"], candidates: 1 }, preview: null, languages: [{ locale: "pt", name: "Portuguese", base: "pt-BR",
      baseName: "Portuguese (Brazil)", adapt: true, notes: [], tags: [{ tag: "pt-PT", name: "Portuguese (Portugal)", kind: "region", writes: 0,
        copies: 0, removals: 0, postEdits: 0, notes: [{ id: "outdated_adapted", level: "attention", count: 1, fixes: [{ fix: "adapt" }], allowFirst: false }] }] }] };
    const l = show("ready", { regional, varieties });
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Adapt with the Model").length, 1);
  });

  // W10 (UX redesign 7.2, blocked states): each prerequisite card carries the act that fixes it.
  it("the Python card links to Get Python with Check Again; the setting is still named", () => {
    const l = show("not_available", { unavailable: "no_python" });
    assert.match(l.panel.textContent, /Saropa Translate: Python Path/);
    const get = l.panel.querySelectorAll("a").filter((a) => a.textContent === "Get Python")[0];
    assert.equal(get.getAttribute("href"), "https://www.python.org/downloads/");
    assert.ok(get.classList.contains("btn-primary"));
    button(l.panel, "Check Again").click();
    assert.deepEqual(l.posted.at(-1), { type: "refresh" });
  });

  it("missing tool files offer Choose Tool Folder…, no files Choose English File…, only English Choose Languages", () => {
    const tool = show("not_available", { unavailable: "no_tool" });
    assert.deepEqual(primaries(tool.panel).map((b) => b.textContent), ["Choose Tool Folder…"]);
    primaries(tool.panel)[0].click();
    assert.deepEqual(tool.posted.at(-1), { type: "command", command: "saropaTranslate.chooseRepoFolder" });
    const files = show("not_available", { unavailable: "no_files" });
    primaries(files.panel)[0].click();
    assert.deepEqual(files.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["languages", { pick: "source" }] });
    const english = show("not_available", { unavailable: "only_english" });
    assert.deepEqual(primaries(english.panel).map((b) => b.textContent), ["Choose Languages"]);
  });

  // Owner request: a translation run's bar (progress, times, pace, Pause, Stop) moved from the home's run panel into the
  // sidebar, so the page does not shift as a run starts and ends; no tab draws it, and Review has no compact line. The
  // panel keeps the per-language list, the helper's other jobs and Open Last Log.
  // Activity plan surfaces 7 and 8: the run is one line in the panel's slot; its per-language progress, the helper's
  // other jobs and the run's controls are on Activity only.
  it("a translation run is one line in the panel with Show in Activity; no per-language bars, Also running or controls", () => {
    const l = show("running", { panel: { totals: { de: 4, ja: 2 }, names: { de: "German", ja: "Japanese" }, ended: null, undo: null } });
    const run = { id: "w7", tab: "review", label: "Redoing 6 texts", phase: "running", step: "Translating: German", item: "German", done: 2,
      total: 6, startedAt: "2026-11-29T14:03:11Z", pausable: true, languages: 2, text: "appTitle",
      perLocale: { de: { done: 1, at: "2026-11-29T14:04:00Z" }, ja: { done: 1, at: "2026-11-29T14:05:00Z" } }, locale: "ja" };
    const frame = { ...json(path.join(STATES, "running", "frame.json")), tabs: [], run };
    l.send({ type: "frame", frame });
    const panelSection = l.panel.querySelectorAll(".translate-panel")[0];
    const doc = l.win.document.body;
    const bar = panelSection.querySelectorAll(".run-bar")[0];
    assert.ok(visible(bar, doc));
    assert.match(bar.textContent, /Redoing 6 texts: running\./);
    assert.ok(!doc.querySelectorAll("button").some((b: FakeElement) => ["Pause", "Stop", "Pause After German", "Run Next"].includes(b.textContent)
      && visible(b, doc)), "the controls are on Activity");
    assert.equal(panelSection.querySelectorAll(".translate-panel-lang").length, 0);
    assert.doesNotMatch(l.panel.textContent, /Also running/);
    assert.match(l.panel.textContent, /Its progress, Pause and Stop are on Activity/);
    assert.ok(button(l.panel, "Open Last Run Log"));
    // Once the run ends its summary shows in the panel's slot: a result belongs beside its card.
    l.send({ type: "frame", frame: { ...frame, run: { ...run, phase: "done", summary: "Redo finished.", endedAt: "2026-11-29T14:10:00Z" } } });
    assert.match(panelSection.querySelectorAll(".run-bar")[0].textContent, /Redo finished\./);
  });
});


// UI style guide 7.11: the holding card's two warnings each carry their fix in the same card.
describe("translate screen: texts a stopped run left unsaved", () => {
  it("shows the warning with Save Them Now, and the button sends its one-click token", () => {
    const h = show("ready", { holding: { unsaved: 2, write: { token: "h1" }, damaged: null, line: null, undo: null }, holdingError: null });
    assert.match(h.panel.textContent, /2 translated texts were not saved before the last run stopped/);
    button(h.panel, "Save Them Now").click();
    assert.deepEqual(h.posted[h.posted.length - 1], { type: "confirm", tab: "translate", confirmId: "h1" });
    // The card adds no second blue button to the tab.
    assert.ok(primaries(h.panel).every((b) => b.textContent !== "Save Them Now"));
  });

  it("a file that cannot be read shows why, the file and Set Aside and Start Fresh", () => {
    const damaged = { file: "D:\\hub\\holding\\proj.sqlite3", reason: "The file cannot be read: disk I/O error", aside: { token: "h2" } };
    const h = show("ready", { holding: { unsaved: 0, write: null, damaged, line: null, undo: null }, holdingError: null });
    assert.match(h.panel.textContent, /cannot be read: disk I\/O error/);
    assert.match(h.panel.textContent, /proj\.sqlite3/);
    button(h.panel, "Set Aside and Start Fresh").click();
    assert.deepEqual(h.posted[h.posted.length - 1], { type: "confirm", tab: "translate", confirmId: "h2" });
  });

  it("the saved result and its Undo show in the same card", () => {
    const h = show("ready", { holding: { unsaved: 0, write: null, damaged: null, line: null,
      undo: { text: "2 texts saved.", tone: "neutral", token: "u9" } }, holdingError: null });
    assert.match(h.panel.textContent, /2 texts saved\./);
    button(h.panel, "Undo").click();
    assert.deepEqual(h.posted[h.posted.length - 1], { type: "confirm", tab: "translate", confirmId: "u9" });
  });
});

// Translation readiness: one status line above the Translate button; every link that is not green has its fix button in
// the same card, and a link that would make the click fail turns the Translate button off with the reason and the fix.
describe("translate screen: translation readiness", () => {
  const green = { level: "ok", summary: "ready", blocking: null, restartNote: "", items: [
    { id: "guard", level: "ok", state: "ok" }, { id: "helper", level: "ok", state: "ok" },
    { id: "project", level: "ok", state: "ok", params: { project: "contacts" } }, { id: "engine", level: "ok", state: "ok" },
    { id: "graphics", level: "ok", state: "ok" }, { id: "versions", level: "ok", state: "ok", params: { tool: "0.9.1" } }] };
  const item = (id: string, level: string, state: string, fix?: string, params?: Record<string, string>) =>
    ({ id, level, state, ...(fix ? { fix: { act: fix } } : {}), ...(params ? { params } : {}) });

  it("draws one line, ready when every link is proven, with no fix button", () => {
    const l = show("ready", { readiness: green });
    assert.match(l.panel.textContent, /Translation readiness/);
    assert.match(l.panel.textContent, /Ready to translate/);
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Restart Background Helper").length, 0);
  });

  it("a helper that refuses jobs as an agent session shows Restart Background Helper, which sends the op", () => {
    const readiness = { level: "problem", summary: "problem", blocking: null, restartNote: "", items: [
      item("guard", "ok", "ok"), item("helper", "problem", "agent_session", "restart_helper"), item("project", "ok", "ok", undefined, { project: "contacts" }) ] };
    const l = show("ready", { readiness });
    assert.match(l.panel.textContent, /refuses every job/);
    button(l.panel, "Restart Background Helper").click();
    assert.deepEqual(l.posted.at(-1), { type: "op", tab: "translate", op: "helperRestart", args: null });
  });

  it("a note after a restart that found a job running stands in the card", () => {
    const readiness = { level: "problem", summary: "problem", blocking: null, restartNote: "busy", items: [
      item("helper", "problem", "agent_session", "restart_helper")] };
    const l = show("ready", { readiness });
    assert.match(l.panel.textContent, /Press Restart Background Helper again to end it and restart/);
  });

  it("a link that would fail the click turns Translate off and says why, with the fix beside it", () => {
    const guard = item("guard", "problem", "refused", "reload", { count: "1" });
    const l = show("ready", { readiness: { level: "problem", summary: "problem", blocking: guard, restartNote: "", items: [guard] } });
    assert.match(l.panel.textContent, /A run cannot start: A translation run from this window would be refused, because VS Code was started from an AI coding tool/);
    const go = l.panel.querySelectorAll("button").find((b) => b.textContent === "Translate Texts" || /^Translate/.test(b.textContent));
    assert.ok(go?.disabled, "the Translate button is off while the click would fail");
    button(l.panel, "Reload Window").click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "workbench.action.reloadWindow" });
  });

  it("an unregistered project offers Check Again; a held graphics card is a sentence with no button", () => {
    const readiness = { level: "attention", summary: "attention", blocking: null, restartNote: "", items: [
      item("project", "attention", "not_registered", "recheck"), item("graphics", "attention", "held", undefined, { label: "Contacts" })] };
    const l = show("ready", { readiness });
    assert.match(l.panel.textContent, /not in the project list yet/);
    assert.match(l.panel.textContent, /Another program holds the graphics card \(Contacts\)/);
    button(l.panel, "Check Again").click();
    assert.deepEqual(l.posted.at(-1), { type: "refresh" });
  });

  it("shows nothing while the translation is off", () => {
    const l = show("translation_off", { readiness: green });
    assert.doesNotMatch(l.panel.textContent, /Ready to translate/);
  });
});

// Review fixes to the readiness line: live disabled state, Check Again outcome, reasons in the header, plain words.
describe("translate screen: readiness review fixes", () => {
  const item = (id: string, level: string, state: string, fix?: string, params?: Record<string, string>) =>
    ({ id, level, state, ...(fix ? { fix: { act: fix } } : {}), ...(params ? { params } : {}) });
  const runFrame = (phase: string) => {
    const base = { ...json(path.join(STATES, "running", "frame.json")), tabs: [] };
    return { ...base, run: { ...base.run, phase } };
  };
  const restarts = (panel: FakeElement) => panel.querySelectorAll("button").filter((b) => b.textContent === "Restart Background Helper");

  it("Restart Background Helper follows the run state: off when a run begins, on again when it ends", () => {
    const readiness = { level: "problem", summary: "problem", blocking: null, restartNote: "", items: [item("helper", "problem", "agent_session", "restart_helper")] };
    const l = show("ready", { readiness });
    assert.ok(restarts(l.panel).length > 0 && restarts(l.panel).every((b) => !b.disabled), "enabled while idle");
    l.send({ type: "frame", frame: runFrame("running") });
    assert.ok(restarts(l.panel).length > 0 && restarts(l.panel).every((b) => b.disabled), "a run began and the button stayed enabled");
    l.send({ type: "frame", frame: runFrame("done") });
    assert.ok(restarts(l.panel).every((b) => !b.disabled), "the run ended and the button stayed disabled");
  });

  it("Check Again shows the busy look at once", () => {
    const readiness = { level: "attention", summary: "attention", blocking: null, restartNote: "", items: [item("project", "attention", "not_registered", "recheck")] };
    const l = show("ready", { readiness });
    const again = button(l.panel, "Check Again");
    again.click();
    assert.equal(again.getAttribute("aria-busy"), "true");
    assert.deepEqual(l.posted.at(-1), { type: "refresh" });
  });

  it("a problem with no fix button still gives its reason in the closed header", () => {
    const readiness = { level: "problem", summary: "problem", blocking: null, restartNote: "", items: [item("project", "problem", "tool_wide")] };
    const l = show("ready", { readiness });
    const fixes = l.panel.querySelectorAll(".kit-fold-fixes").filter((n) => n.textContent.includes("queued for the whole tool"));
    assert.equal(fixes.length, 1, "the header has no reason for the problem");
  });

  it("a failed restart names Background Helper as a button, not only in a sentence", () => {
    const readiness = { level: "problem", summary: "problem", blocking: null, restartNote: "failed", items: [item("helper", "problem", "agent_session", "restart_helper")] };
    const l = show("ready", { readiness });
    assert.match(l.panel.textContent, /could not be restarted\. Open Background Helper to see why/);
    button(l.panel, "Open Background Helper").click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "helper" });
  });

  it("the readiness words use no agent-session or clean-environment jargon", () => {
    for (const file of ["translate.en.json", "settings.en.json"]) {
      const text = fs.readFileSync(path.join(DASHBOARD, "strings", file), "utf8");
      for (const line of text.split("\n").filter((l) => /ready\.(guard|restart|versions)|helper\.(agent_session|restart_auto)/.test(l))) {
        assert.doesNotMatch(line, /agent session|clean environment|marker/i, line);
        assert.doesNotMatch(line, /Setup >/, line);
      }
    }
  });
});
