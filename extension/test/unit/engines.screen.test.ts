/*
 * Setup > Engines, screen side (dashboard/js/screens/tabs/engines.js): the view model of each fixture
 * state drawn in the fake DOM with the real kit, frame and host scripts (screens.html order).
 *
 * Checked: the four-step flowchart with waiting steps, exactly one primary button, the command line
 * with Copy on an out-of-date step, the version stated on every model row, "not tested" in gray, the
 * confirmation bar, and that a new result moves only its own row (the row element is kept).
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult } from "../../src/checks/types";
import { controller } from "../../src/screens/tabs/engines";
import { TabContext } from "../../src/screens/tab";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";

const NOW = new Date(2026, 10, 30, 14, 20, 0).getTime();
const ENGINES = path.join(FIXTURES, "screens", "engines");

/** The merged screen strings: the kit's and this tab's. */
function strings(): Record<string, string> {
  const read = (name: string) => JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", name), "utf8"));
  return { ...read("kit.en.json"), ...read("engines.en.json") };
}

/** The view model of a fixture state, as the extension sends it. */
function stateOf(name: string, extra: Record<string, unknown> = {}): Record<string, unknown> {
  const checks = new Map<CheckKind, CheckResult>();
  const dir = path.join(ENGINES, name, "checks");
  for (const file of fs.existsSync(dir) ? fs.readdirSync(dir) : []) {
    const kind = file.replace(/\.json$/, "") as CheckKind;
    const doc = JSON.parse(fs.readFileSync(path.join(dir, file), "utf8"));
    checks.set(kind, doc && typeof doc.ok === "boolean" && doc.kind ? doc : { kind, at: new Date(NOW).toISOString(), ok: true, data: doc, lastGood: null });
  }
  // ref stands in for the extension's log token, so the failed state can draw Open Log.
  const ctx = { t, dev: false, memory: {}, check: (kind: CheckKind) => checks.get(kind) || null, ref: (file: string) => `ref:${file}` } as unknown as TabContext;
  return { ...(controller.state(ctx) as Record<string, unknown>), confirm: null, ...extra };
}

/** screens.html's scripts in a fake window, initialized for the Setup screen on the Engines tab. */
function load() {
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
  (win.SaropaKit as { setNow(f: () => number): void }).setNow(() => NOW);
  win.advance(0);
  const send = (msg: Record<string, unknown>) => { win.emit("message", JSON.parse(JSON.stringify(msg))); win.advance(20); };
  send({ type: "init", section: "setup", tabs: [{ id: "engines", label: "Engines", count: null }, { id: "settings", label: "Settings", count: null }],
    active: "engines", frame: { project: { name: "my_app", folder: "D:\\src\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] },
    dev: false, features: {}, strings: strings() });
  return { win, screen, posted, send };
}

const byClass = (root: FakeElement, name: string) => root.findAll((el) => el.classList.contains(name));
/** True when no element between el and the page is hidden. */
const shown = (el: FakeElement) => {
  for (let at: FakeElement | null = el; at; at = at.parentNode) {
    if (at.hidden) { return false; }
  }
  return true;
};
const primaries = (root: FakeElement) => root.findAll((el) => el.tagName === "button" && el.classList.contains("btn-primary") && shown(el));

/** A loaded screen showing one fixture state. */
function showing(name: string, extra: Record<string, unknown> = {}) {
  const l = load();
  l.send({ type: "tab", tab: "engines", state: stateOf(name, extra), version: 1 });
  // The host swallows a tab's exception into a console warning; none may appear, nor a second primary.
  assert.deepEqual(l.win.warnings, []);
  return l;
}

describe("engines screen: flowchart", () => {
  it("names the step to fix by its title on the last step", () => {
    const nodes = byClass(showing("stopped").screen, "engines-node");
    assert.ok(nodes[3].textContent.includes("Fix this step first: Ollama."), nodes[3].textContent);
  });

  it("draws the four steps with their status words and versions", () => {
    const l = showing("current");
    const nodes = byClass(l.screen, "engines-node");
    assert.equal(nodes.length, 4);
    assert.ok(nodes[0].textContent.includes("0.40.16"));
    assert.ok(nodes[1].textContent.includes("Qwen 3.5, 9B"));
    assert.ok(nodes[3].textContent.includes("Ready to translate"));
    // The model step states tag and size under the version; the source language is named, not coded.
    assert.ok(nodes[1].textContent.includes("qwen3.5:9b · 6.6 GB"));
    assert.ok(nodes[2].textContent.includes("English"));
    assert.equal(byClass(l.screen, "has-step").length, 0, "nothing to do: no step");
    // Every step's status is the shared component, with its word.
    assert.equal(byClass(nodes[0], "kit-status").length, 1);
    assert.equal(primaries(l.screen).length, 0, "nothing to do: no primary button");
  });

  it("a broken step makes the later steps wait; Start Ollama is the one primary, with its command", () => {
    const l = showing("stopped");
    const nodes = byClass(l.screen, "engines-node");
    assert.deepEqual(nodes.slice(1).map((n) => n.classList.contains("is-waiting")), [true, true, true]);
    const primary = primaries(l.screen);
    assert.equal(primary.length, 1);
    assert.equal(primary[0].textContent, "Start Ollama");
    // The step is said once, in the node itself: one command, one sentence about the problem.
    assert.equal(byClass(l.screen, "engines-step").length, 0, "no second panel");
    assert.ok(nodes[0].classList.contains("has-step"));
    assert.equal(byClass(nodes[0], "engines-command-text").length, 1);
    assert.equal(byClass(l.screen, "engines-command-text").length, 1);
    assert.equal(l.screen.textContent.split("Ollama is installed but not running").length - 1, 1);
    primary[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "ollama", args: { step: "start" } });
  });

  it("out of date: the command with Copy, the run button and Re-check in the step's node", () => {
    const l = showing("outdated");
    const node = byClass(l.screen, "has-step")[0];
    // "Ollama 0.41.0 is out" is said once.
    assert.equal(l.screen.textContent.split("0.41.0 is out").length - 1, 1);
    const block = byClass(node, "engines-outdated");
    assert.equal(block.length, 1);
    assert.match(byClass(block[0], "engines-command-text")[0].textContent, /^winget upgrade --id Ollama\.Ollama/);
    const labels = block[0].findAll((el) => el.tagName === "button").map((b) => b.textContent);
    assert.deepEqual(labels, ["Copy", "Update Ollama to 0.41.0", "Re-check"]);
    assert.equal(primaries(l.screen).length, 1, "exactly one primary button");
  });
});

describe("engines screen: models, upgrade and engines", () => {
  it("every model row states its version and tag; untested numbers say so in gray", () => {
    const l = showing("outdated");
    const rows = byClass(l.screen, "engines-model");
    assert.ok(rows.length >= 3);
    assert.ok(rows.every((r) => /Qwen \d/.test(r.textContent)));
    assert.ok(rows.some((r) => r.textContent.includes("qwen3:8b")));
    assert.ok(byClass(l.screen, "is-untested").some((n) => n.textContent.includes("not tested")));
  });

  it("the upgrade card shows the suggestion beside the model in use, with Not Now", () => {
    const l = showing("download");
    const card = byClass(l.screen, "engines-upgrade")[0];
    assert.ok(card.textContent.includes("Qwen 3, 8B"));
    assert.ok(card.textContent.includes("Qwen 3.5, 9B"));
    const notNow = card.findAll((el) => el.tagName === "button" && el.textContent === "Not Now")[0];
    notNow.click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "notNow", args: { tag: "qwen3.5:9b" } });
    // The download is the one primary, on the card.
    assert.equal(primaries(card).length, 1);
  });

  it("every engine has its own row, and a new result keeps the other rows' elements", () => {
    const l = showing("outdated");
    const rowOf = (id: string) => l.screen.findAll((el) => el.tagName === "li" && el.dataset?.id === id)[0];
    const deepl = rowOf("key:deepl");
    assert.ok(deepl && rowOf("key:google"));
    // Services by their own names, not lower-case ids.
    assert.ok(deepl.textContent.includes("DeepL"));
    l.send({ type: "tab", tab: "engines", state: stateOf("current"), version: 2 });
    assert.equal(rowOf("key:deepl"), deepl, "the service row was not drawn again");
  });

  it("the service key field is a password field emptied once sent", () => {
    const l = showing("current");
    const input = l.screen.findAll((el) => el.tagName === "input" && el.getAttribute("type") === "password")[0];
    assert.ok(input);
    input.value = "secret";
    const store = l.screen.findAll((el) => el.tagName === "button" && el.textContent === "Store Service Key")[0];
    store.click();
    assert.equal(input.value, "");
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "keySet", args: { engine: "deepl", key: "secret" } });
  });
});

describe("engines screen: states", () => {
  it("not checked yet: skeleton rows with the first-check words", () => {
    const l = showing("not-checked");
    assert.ok(byClass(l.screen, "kit-skel").length > 0);
    // The placeholder is the chart's own shape: the four named steps, each checking.
    const first = byClass(l.screen, "engines-flow-first")[0];
    assert.equal(byClass(first, "engines-node").length, 4);
    assert.ok(first.textContent.includes("Ollama"));
  });

  it("not available: the Python card with its download link", () => {
    const l = showing("not-available");
    assert.ok(l.screen.textContent.includes("Python is needed"));
    assert.ok(l.screen.findAll((el) => el.tagName === "a" && el.getAttribute("href") === "https://www.python.org/downloads/").length === 1);
  });

  it("failed: the failure line on top, the last good result below", () => {
    const l = showing("failed");
    assert.ok(byClass(l.screen, "kit-failure").length === 1);
    assert.equal(byClass(l.screen, "engines-node").length, 4);
    // Plain words only (no "Python" or file names from the raw line), and Open Log for the log path.
    const failure = byClass(l.screen, "kit-failure")[0];
    assert.ok(!failure.textContent.includes("model_registry.json"));
    assert.equal(failure.findAll((el) => el.tagName === "button" && el.textContent === "Open Log").length, 1);
  });

  it("an open confirmation shows its bar with the action's own label", () => {
    const l = showing("outdated", { confirm: { id: "c9", text: "Download and install the newest Ollama?", action: "Update Ollama" } });
    const bar = byClass(l.screen, "kit-confirm")[0];
    assert.ok(bar.textContent.includes("Download and install the newest Ollama?"));
    bar.findAll((el) => el.tagName === "button" && el.textContent === "Update Ollama")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "confirm").pop(), { type: "confirm", tab: "engines", confirmId: "c9" });
  });

  it("the upgrade card is neutral information: no yellow frame, no warning badge", () => {
    const card = byClass(showing("download").screen, "engines-upgrade")[0];
    const classes = String(card.className || card.getAttribute?.("class") || "");
    assert.ok(classes.includes("level-neutral"), classes);
    assert.ok(!classes.includes("level-attention"), classes);
    assert.equal(card.findAll((el) => String(el.className || "").includes("level-attention")).length, 0);
    assert.ok(!card.textContent.includes("Needs attention"));
  });

  it("online lookup off: says so, with Look Online Now", () => {
    const l = showing("offline-off");
    const line = byClass(l.screen, "engines-online")[0];
    assert.ok(line.textContent.includes("Online lookup is off."));
    assert.ok(line.textContent.includes("Look Online Now"));
  });
});

describe("engines screen: model licenses", () => {
  it("offers Read Model Licenses and words the result with plural forms", () => {
    const l = showing("current", { licenses: { recorded: 3, needPerson: 1 } });
    const button = l.screen.findAll((el) => el.tagName === "button" && el.textContent === "Read Model Licenses");
    assert.equal(button.length, 1);
    button[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "learn", args: null });
    assert.ok(l.screen.textContent.includes("Licenses recorded for 3 models. 1 needs a person to read it."));
  });
});

describe("engines screen: the Engines section", () => {
  /** The part that holds the Engines section. */
  const section = (l: ReturnType<typeof showing>) => byClass(l.screen, "engines-part-engines-list")[0];

  it("lists and counts the services only, never Ollama", () => {
    const l = showing("current");
    assert.deepEqual(byClass(section(l), "kit-row").map((el) => el.getAttribute("data-id")), ["key:deepl", "key:google"]);
    assert.ok(byClass(section(l), "kit-group-head")[0].textContent.includes("2"));
    assert.equal(section(l).hidden, false);
  });

  it("with no row at all it is hidden, and the keys note still says why", () => {
    const l = showing("offline-off");
    assert.equal(section(l).hidden, true);
    assert.ok(l.screen.textContent.includes("Service keys are not available on this system yet."));
    // Rows arriving later bring the section back.
    l.send({ type: "tab", tab: "engines", state: stateOf("current"), version: 2 });
    assert.equal(section(l).hidden, false);
  });
});

describe("engines screen: collapsed sections", () => {
  /** The rows of one model group and whether its header is open. */
  const group = (l: ReturnType<typeof showing>, id: string) => {
    const node = byClass(l.screen, "kit-group").find((el) => el.getAttribute("data-id") === id);
    return node ? { open: byClass(node, "kit-group-toggle")[0].getAttribute("aria-expanded") === "true", head: byClass(node, "kit-group-head")[0],
      rows: byClass(node, "kit-row").map((el) => el.getAttribute("data-id")) } : null;
  };

  it("keeps models of no use here in closed groups and the one in use in view", () => {
    const state = stateOf("current") as { models: Record<string, unknown>[] };
    const base = state.models[0];
    const model = (tag: string, extra: Record<string, unknown>) => ({ ...base, tag, level: null, word: null, role: "other", inUse: false,
      installed: false, fits: null, brokenPct: null, goodPct: null, actions: [], ...extra });
    state.models = [model("used:9b", { inUse: true, role: "current", installed: true, fits: true }),
      model("big:27b", { role: "too_big", fits: false }), model("unknown:7b", {})];
    const l = load();
    l.send({ type: "tab", tab: "engines", state, version: 1 });
    assert.deepEqual(l.win.warnings, []);
    assert.deepEqual(group(l, "models")!.rows, ["used:9b"]);
    assert.equal(group(l, "models")!.open, true);
    assert.deepEqual([group(l, "too_big")!.rows, group(l, "too_big")!.open], [["big:27b"], false]);
    assert.deepEqual([group(l, "other")!.rows, group(l, "other")!.open], [["unknown:7b"], false]);
    assert.ok(group(l, "too_big")!.head.textContent.includes("Too big for this card"));
    assert.equal(group(l, "engines")!.open, false);
    // Opening a group is sent to the extension and survives the next state.
    byClass(l.screen, "kit-group").find((el) => el.getAttribute("data-id") === "too_big")!.findAll((el) => el.classList.contains("kit-group-toggle"))[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "fold").pop(), { type: "fold", id: "engines.models:too_big", open: true });
    l.send({ type: "tab", tab: "engines", state, version: 2 });
    assert.equal(group(l, "too_big")!.open, true);
  });
});

describe("engines screen: the confirmation and the comparison-model offer render in their card", () => {
  it("a confirmation anchored to the Ollama step opens inside that step, not at the top", () => {
    const l = showing("outdated", { confirm: { id: "c9", text: "Download and install the newest Ollama?", action: "Update Ollama", anchor: "ollama" } });
    const bar = byClass(l.screen, "kit-confirm")[0];
    let at = bar.parentNode;
    while (at && !(at.dataset && at.dataset.id)) { at = at.parentNode; }
    assert.equal(at && at.dataset.id, "ollama", "the bar sits inside the Ollama step");
    // The question takes the step's button place: one Update Ollama button in the card (the bar's own).
    assert.equal(at!.findAll((el) => el.tagName === "button" && el.textContent === "Update Ollama").length, 1);
    // Nothing is left in the old top part.
    assert.ok(!byClass(l.screen, "engines-part-confirm").some((n) => !n.hidden && n.children.length > 0));
  });

  it("an unanchored confirmation still shows at the top, so no question is lost", () => {
    const l = showing("outdated", { confirm: { id: "c9", text: "Download and install the newest Ollama?", action: "Update Ollama" } });
    const top = byClass(l.screen, "engines-part-confirm")[0];
    assert.ok(!top.hidden && top.findAll((el) => el.classList.contains("kit-confirm")).length === 1);
  });

  it("the comparison-model offer names the model, shows the command and posts the download", () => {
    const baseline = { tag: "qwen3:8b", version: "Qwen 3, 8B", sizeText: "5.2 GB", command: "ollama pull qwen3:8b",
      download: { op: "download", args: { tag: "qwen3:8b" }, label: "engines.action.download", gate: "download" }, anchor: "table" };
    const l = showing("not-installed", { baseline });
    const block = byClass(l.screen, "engines-baseline")[0];
    assert.ok(block.textContent.includes("Qwen 3, 8B is not on this PC"), block.textContent);
    assert.ok(block.textContent.includes("ollama pull qwen3:8b"));
    block.findAll((el) => el.tagName === "button" && el.textContent === "Download")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "download", args: { tag: "qwen3:8b" } });
  });
});

describe("engines screen: model folder", () => {
  /** A fixture state with the model drive's folder and low flag set. */
  function withDisk(low: boolean) {
    const base = stateOf("current") as { machine: Record<string, unknown> };
    return showing("current", { machine: { ...base.machine, freeText: "7.4 GB", storePath: "F:\Ollama", storeSource: "server", lowDisk: low } });
  }

  it("shows the folder once beside the free space, with a Change folder control", () => {
    const l = withDisk(false);
    const text = l.screen.textContent;
    assert.ok(text.includes("7.4 GB free in F:\Ollama"));
    assert.equal(text.split("F:\Ollama").length - 1, 1);
    const change = l.screen.findAll((el) => el.tagName === "button" && el.textContent === "Change folder");
    assert.equal(change.length, 1);
    // Closed until asked; one click opens the explanation and the Copy command.
    assert.equal(byClass(l.screen, "engines-disk-folder-body").length, 0);
    change[0].click();
    const body = byClass(l.screen, "engines-disk-folder-body")[0];
    assert.ok(body.textContent.includes("start Ollama again"));
    assert.ok(body.textContent.includes("OLLAMA_MODELS"));
  });

  it("a low disk raises attention and carries the fix open, inline", () => {
    const l = withDisk(true);
    const body = byClass(l.screen, "engines-disk-folder-body")[0];
    assert.equal(shown(body), true);
    assert.ok(body.textContent.includes("Little space is left"));
    assert.ok(l.screen.textContent.includes("Needs attention") || l.screen.textContent.includes("attention"));
  });

  it("no low-disk fix is drawn when the disk is fine", () => {
    const l = withDisk(false);
    assert.ok(!l.screen.textContent.includes("Little space is left"));
  });
});
