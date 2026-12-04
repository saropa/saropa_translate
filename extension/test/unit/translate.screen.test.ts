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

import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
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
  const strings = { ...json(path.join(DASHBOARD, "strings", "kit.en.json")), ...json(path.join(DASHBOARD, "strings", "translate.en.json")) };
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

const primaries = (panel: FakeElement) => panel.querySelectorAll("button.btn-primary").filter((b) => visible(b, panel));
const button = (panel: FakeElement, label: string) => {
  const found = panel.querySelectorAll("button").filter((b) => b.textContent === label && visible(b, panel));
  assert.ok(found.length > 0, `no button "${label}"`);
  return found[0];
};

/** The single primary's label in each state; null for none. */
const EXPECTED: Record<string, string | null> = {
  not_checked: null, rechecking: "Translate 114 Texts", ready: "Translate 114 Texts", preview: "Translate 114 Texts",
  better_model: "Translate 114 Texts", engine_missing: "Start Ollama", translation_off: "Translate 114 Texts",
  running: null, finished_held: "Review 12 Held Back", stopped: "Translate 114 Texts", nothing_to_do: null,
  failed: "Open Log", not_available: "Open Overview", confirm: "Translate 114 Texts",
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

  it("there is a fixture for every state the test knows, and the other way round", () => {
    assert.deepEqual(fs.readdirSync(STATES).sort(), Object.keys(EXPECTED).sort());
  });

  for (const [name, label] of Object.entries(EXPECTED)) {
    it(`${name}: draws with every string and one primary at most`, () => {
      const l = show(name);
      assert.deepEqual(l.win.warnings.filter((w) => w.startsWith("missing-string") || w.includes("failed")), []);
      assert.deepEqual(primaries(l.panel).map((b) => b.textContent), label ? [label] : []);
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
    assert.match(l.panel.textContent, /51 not translated yet · 4 English changed/);
  });

  it("Translate only asks; ticks and Preview are ops; Review switches the tab", () => {
    const l = show("ready");
    button(l.panel, "Translate 114 Texts").click();
    button(l.panel, "Preview Texts").click();
    const box = l.panel.querySelectorAll("input.translate-tick")[0];
    box.checked = !box.checked;
    box.dispatch("change");
    const ops = l.posted.filter((m) => m.type === "op").map((m) => m.op);
    assert.deepEqual(ops, ["translate", "preview", "tick"]);
    assert.equal(l.posted.filter((m) => m.type === "confirm").length, 0);
    const held = show("finished_held");
    button(held.panel, "Review 12 Held Back").click();
    assert.deepEqual(held.posted[held.posted.length - 1], { type: "switchTab", tab: "review" });
  });

  it("the checklist has one button, which asks for the Engine tab", () => {
    const l = show("engine_missing");
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Open Engine").length, 1);
    assert.doesNotMatch(l.panel.textContent, /not reported/);
    button(l.panel, "Open Engine").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "command", command: "saropaTranslate.openScreen", args: "engines" });
  });

  // Owner bug report: a stopped engine is started from this card, not from Setup > Engine.
  it("a stopped engine is started in the engine card, which holds the start's run bar", () => {
    const l = show("engine_missing");
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Start Ollama").length, 1);
    button(l.panel, "Start Ollama").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "confirm", tab: "translate", confirmId: "start-engine" });
    assert.equal(l.panel.querySelectorAll(".run-slot").filter((s) => s.dataset.anchor === "engine").length, 1);
    // With only the stopped engine left, Start Ollama is the card's one button: no Open Engine beside it.
    const base = json(path.join(STATES, "engine_missing", "tabs", "translate.json"));
    const only = show("engine_missing", { engine: { ...base.engine, items: [{ id: "not_running", level: "problem" }] } });
    assert.equal(only.panel.querySelectorAll("button").filter((b) => b.textContent === "Open Engine").length, 0);
    button(only.panel, "Start Ollama");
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

  it("with no model chosen the button says Choose a Model and still opens Engines", () => {
    const base = json(path.join(STATES, "engine_missing", "tabs", "translate.json"));
    const l = show("engine_missing", { engine: { ...base.engine, level: "problem", items: [{ id: "no_model", level: "problem" }] } });
    assert.ok(l.panel.textContent.includes("No model is chosen"));
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Open Engine").length, 0);
    button(l.panel, "Choose a Model").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "command", command: "saropaTranslate.openScreen", args: "engines" });
  });

  it("the batch size, the run's model and each preview text send their own ops", () => {
    const l = show("preview", { run: { limit: null, model: "", picked: 0,
      models: [{ tag: "qwen3:8b", name: "Qwen 3 8B", size_gb: 5.2, installed: true, build: null, date: null }] } });
    const limit = l.panel.querySelectorAll("input.translate-limit")[0];
    limit.value = "5";
    limit.dispatch("change");
    const select = l.panel.querySelectorAll("select.translate-model-select")[0];
    // "Each language's chosen model" first, then the installed model.
    assert.equal(select.querySelectorAll("option").length, 2);
    select.value = "qwen3:8b";
    select.dispatch("change");
    const pick = l.panel.querySelectorAll("input.translate-pick")[0];
    pick.checked = true;
    pick.dispatch("change");
    const sent = l.posted.filter((m) => m.type === "op");
    assert.deepEqual(sent.map((m) => m.op), ["runLimit", "runModel", "pickText"]);
    assert.deepEqual(sent[0].args, { value: "5" });
    assert.deepEqual(sent[1].args, { tag: "qwen3:8b" });
    assert.equal((sent[2].args as { on: boolean }).on, true);
    // Nothing starts from these fields: no confirmation was asked for.
    assert.equal(l.posted.filter((m) => m.type === "confirm").length, 0);
  });

  it("with a confirm bar open its action is the only primary, and the click confirms by id", () => {
    const l = show("ready", { confirm: { id: "c1", text: "Translate 114 texts?", action: "Translate 114 Texts" } });
    const all = primaries(l.panel);
    assert.equal(all.length, 1);
    all[0].click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "confirm", tab: "translate", confirmId: "c1" });
  });

  it("while a run goes the current language says so and the ticks are locked", () => {
    const l = show("running");
    assert.match(l.panel.textContent, /Translating/);
    assert.match(l.panel.textContent, /Stop keeps everything already written\./);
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

  it("waiting language rows are plain: no Waiting badge, no frame; only the running one is badged", () => {
    const l = show("ready");
    assert.doesNotMatch(l.panel.textContent, /Waiting/);
    const rows = l.panel.querySelectorAll("li.translate-row");
    assert.ok(rows.length > 0);
    assert.ok(rows.every((row) => !row.classList.contains("kit-framed")));
    const run = show("running");
    assert.match(run.panel.textContent, /Translating/);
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
    button(l.panel, "Open Languages").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "command", command: "saropaTranslate.openScreen", args: "languages" });
  });
});

describe("translate screen: helper, regional ticks and the text list place", () => {
  const helper = (over: Record<string, unknown>) => ({ canStart: true, running: false, ownedHere: false, busy: false, notice: "", ...over });

  it("a stopped helper offers Start; the click sends helperStart; a state from an older extension draws no helper card", () => {
    const l = show("ready", { helper: helper({}) });
    assert.match(l.panel.textContent, /The helper is not running\./);
    button(l.panel, "Start Background Helper").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "op", tab: "translate", op: "helperStart", args: null });
    // The helper never becomes the tab's primary: Translate stays the one primary.
    assert.deepEqual(primaries(l.panel).map((b) => b.textContent), ["Translate 114 Texts"]);
    const old = show("ready");
    assert.ok(!old.panel.textContent.includes("Background helper"));
  });

  it("a helper this window started offers Stop; one started elsewhere says where to stop it and offers no button", () => {
    const mine = show("ready", { helper: helper({ running: true, ownedHere: true }) });
    button(mine.panel, "Stop Background Helper").click();
    assert.deepEqual(mine.posted[mine.posted.length - 1], { type: "op", tab: "translate", op: "helperStop", args: null });
    const other = show("ready", { helper: helper({ running: true }) });
    assert.match(other.panel.textContent, /Started outside this window\./);
    assert.equal(other.panel.querySelectorAll("button").filter((b) => /Background Helper/.test(b.textContent)).length, 0);
  });

  it("an unknown status says it is checking, with no Start; a failed start shows its line", () => {
    const l = show("ready", { helper: helper({ running: null }) });
    assert.match(l.panel.textContent, /Checking the helper/);
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Start Background Helper").length, 0);
    const failed = show("ready", { helper: helper({ notice: "The background helper could not be started. Check that Python is installed." }) });
    assert.match(failed.panel.textContent, /could not be started/);
  });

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

  it("the text list part shows the found state, picks send their ops, and a chosen place offers the update and Reset", () => {
    const place = (over: Record<string, unknown>) => ({ manifestPlace: { folder: null, template: null, canPick: true, ...over } });
    const auto = show("ready", place({}));
    assert.match(auto.panel.textContent, /Found automatically/);
    button(auto.panel, "Choose Folder…").click();
    assert.deepEqual(auto.posted[auto.posted.length - 1], { type: "op", tab: "translate", op: "manifestFolder", args: null });
    button(auto.panel, "Choose File…").click();
    assert.deepEqual(auto.posted[auto.posted.length - 1], { type: "op", tab: "translate", op: "manifestTemplate", args: null });
    const chosen = show("ready", { manifest: { stale: false, differences: [] }, ...place({ folder: "D:/p/lib/l10n" }) });
    assert.match(chosen.panel.textContent, /D:\/p\/lib\/l10n/);
    assert.ok(button(chosen.panel, "Update Flutter Text List"));
    button(chosen.panel, "Find Them Automatically").click();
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
  const helper = (over: Record<string, unknown>) => ({ canStart: true, running: false, ownedHere: false, busy: false, notice: "", ...over });

  it("a stopped run says to press the button again and keeps its sentence out of other states", () => {
    const l = show("stopped");
    assert.match(l.panel.textContent, /Press the button again to finish\. Texts already written are kept\./);
    assert.doesNotMatch(show("ready").panel.textContent, /Press the button again to finish/);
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
    assert.match(bare.panel.textContent, /Press the button again to finish/);
    const logged = show("stopped", { result: { ...base.result, phase: "failed", level: "problem", log: "D:/x.log", logRef: "ref-x" } });
    assert.doesNotMatch(logged.panel.textContent, /Press the button again to finish/);
    assert.match(logged.panel.textContent, /Read the log, then press the button again\./);
    assert.ok(button(logged.panel, "Open Log"));
  });

  it("a failed run says its cause and fix in the result card, with one button that clears it", () => {
    const base = json(path.join(STATES, "stopped", "tabs", "translate.json"));
    const cause = { line: "Ollama is not running.", fix: "Start it on Setup > Engine. Then try again.",
      action: { label: "Open Engine", tab: "engines" } };
    const l = show("ready", { result: { ...base.result, phase: "failed", level: "problem", log: "D:/x.log", logRef: "ref-x", cause } });
    assert.match(l.panel.textContent, /Ollama is not running\.Start it on Setup > Engine\. Then try again\./);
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
    assert.match(l.panel.textContent, /Or choose a smaller model under Model for this run\./);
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
      // Blue (the safe fix), without the tab's one primary marker.
      assert.ok(!buttons[0].classList.contains("btn-secondary") && !buttons[0].classList.contains("btn-primary"));
    }
    assert.doesNotMatch(needed.panel.textContent, /Press Allow Changes at the top of this tab first\./);
    const ro = show("read_only");
    assert.equal(cardsOf(ro.panel).reduce((n, c) => n + allowIn(c).length, 0), 0);
    // Read-only: nothing can clear Regional English or the list, so neither carries a warning level.
    const roCards = ro.panel.querySelectorAll(".kit-card").filter((c) => /Regional English|Flutter text list/.test(c.textContent));
    assert.ok(roCards.length >= 2);
    assert.ok(roCards.every((c) => c.querySelectorAll(".level-attention").length === 0));
  });

  it("a stopped helper is a warning only when Start is offered", () => {
    const can = show("ready", { helper: helper({}) });
    const cannot = show("ready", { helper: helper({ canStart: false }) });
    const countIn = (panel: FakeElement) => panel.querySelectorAll(".kit-card").filter((c) => /Background helper/.test(c.textContent))
      .reduce((n, c) => n + c.querySelectorAll(".level-attention").length, 0);
    assert.ok(countIn(can.panel) > 0);
    assert.equal(countIn(cannot.panel), 0);
    assert.equal(cannot.panel.querySelectorAll("button").filter((b) => b.textContent === "Start Background Helper").length, 0);
  });
});

describe("translate screen: language handed over from Problems", () => {
  it("shows the one-line note, opens the list and scrolls the row into view once; sends no op", () => {
    const scrolled: string[] = [];
    // The fake DOM has no scrollIntoView; record the calls to prove the row is brought into view.
    (FakeElement.prototype as unknown as { scrollIntoView: () => void }).scrollIntoView = function (this: FakeElement) {
      scrolled.push(String(this.dataset?.locale));
    };
    try {
      const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
      const lang = base.languages[0];
      const l = show("ready", { focus: { locale: lang.locale, name: lang.name, seq: 1 } });
      assert.ok(l.panel.textContent.includes("Language set from Problems: " + lang.name));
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
    assert.ok(!l.panel.textContent.includes("Language set from Problems"));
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
    button(l.panel, "Written in Portuguese (Portugal)").click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "op", tab: "translate", op: "varietyFix",
      args: { fix: "writtenIn", locale: "pt", tag: "pt-PT" } });
    // The fix needs Allow Changes: the note says where it is instead of a button.
    assert.match(l.panel.textContent, /2 adapted texts are outdated[^]*Press Allow Changes at the top of this tab first\./);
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
    assert.match(l.panel.textContent, /Now: ônibus \(made by the engines\)/);
    button(l.panel, "Show more").click();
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
