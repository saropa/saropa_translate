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
    // The model step states the size under the human name and does not repeat the raw tag; the source language is named, not coded.
    assert.ok(nodes[1].textContent.includes("6.6 GB"));
    assert.ok(!nodes[1].textContent.includes("qwen3.5:9b"));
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

describe("engines screen: per-step check time", () => {
  /** The current fixture with the Files step's own time set (undefined deletes it); returns that step's card. */
  function filesCard(own: string | null | undefined) {
    const state = stateOf("current") as { checkedAt: string; flow: Array<Record<string, unknown>> };
    const node = state.flow.find((n) => n.id === "files")!;
    if (own === undefined) { delete node.checkedAt; } else { node.checkedAt = own; }
    const l = load();
    l.send({ type: "tab", tab: "engines", state, version: 1 });
    return { card: l.screen.findAll((el) => el.tagName === "li" && el.dataset?.id === "files")[0], header: state.checkedAt };
  }

  it("a step older than the header shows its own relative time", () => {
    const { card } = filesCard(new Date(NOW - 2 * 60 * 1000).toISOString());
    assert.ok(card.textContent.includes("Checked 2 min ago"), card.textContent);
  });

  it("a step as fresh as the header shows no time (the header already says it)", () => {
    const { card, header } = filesCard(new Date(NOW).toISOString());
    assert.equal(header, new Date(NOW).toISOString());
    assert.ok(!card.textContent.includes("Checked"), card.textContent);
  });

  it("a step with no time of its own shows none", () => {
    const { card } = filesCard(undefined);
    assert.ok(!card.textContent.includes("Checked"), card.textContent);
  });
});

describe("engines screen: stale line and card Recheck", () => {
  /** Files card of the current fixture with its own fields patched (Recheck action included unless told otherwise). */
  function card(patch: Record<string, unknown>) {
    const state = stateOf("current") as { flow: Array<Record<string, unknown>> };
    const node = state.flow.find((n) => n.id === "files")!;
    Object.assign(node, { recheckCard: { op: "recheckCard", label: "engines.action.recheck_card", args: { kind: "project" } } }, patch);
    const l = load();
    l.send({ type: "tab", tab: "engines", state, version: 1 });
    return { l, card: l.screen.findAll((el) => el.tagName === "li" && el.dataset?.id === "files")[0] };
  }
  const minsAgo = (n: number) => new Date(NOW - n * 60 * 1000).toISOString();
  const recheckButtons = (c: FakeElement) => c.findAll((el) => el.tagName === "button" && el.textContent === "Recheck");

  it("a card under one minute behind the header (clock skew) shows no line and no button", () => {
    const { card: c } = card({ checkedAt: new Date(NOW - 30 * 1000).toISOString() });
    assert.ok(!c.textContent.includes("Checked"), c.textContent);
    assert.equal(recheckButtons(c).length, 0);
  });

  it("a card time in the future of the header shows nothing", () => {
    const { card: c } = card({ checkedAt: new Date(NOW + 5 * 60 * 1000).toISOString() });
    assert.ok(!c.textContent.includes("Checked"), c.textContent);
    assert.equal(recheckButtons(c).length, 0);
  });

  it("an unreadable time shows nothing", () => {
    const { card: c } = card({ checkedAt: "not a date" });
    assert.ok(!c.textContent.includes("Checked") && !c.textContent.includes("Last successful"), c.textContent);
    assert.equal(recheckButtons(c).length, 0);
  });

  it("a failed check's old time reads as the last successful check, never as a plain Checked", () => {
    const { card: c } = card({ checkedAt: minsAgo(5), checkFailed: true });
    assert.ok(c.textContent.includes("Last successful check 5 min ago"), c.textContent);
    assert.ok(!c.textContent.includes("Checked 5"), c.textContent);
  });

  it("the Recheck button is on a stale card only, and its click posts the card-scoped op", () => {
    const { l, card: c } = card({ checkedAt: minsAgo(3) });
    const buttons = recheckButtons(c);
    assert.equal(buttons.length, 1);
    buttons[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "recheckCard", args: { kind: "project" } });
  });

  it("a card as fresh as the header, or without a time, has no Recheck button", () => {
    assert.equal(recheckButtons(card({ checkedAt: new Date(NOW).toISOString() }).card).length, 0);
    assert.equal(recheckButtons(card({ checkedAt: null }).card).length, 0);
  });

  it("the Ready card (no check of its own) never shows a stale line", () => {
    const state = stateOf("current") as { flow: Array<Record<string, unknown>> };
    const node = state.flow.find((n) => n.id === "ready")!;
    node.checkedAt = null;
    node.recheckCard = null;
    const l = load();
    l.send({ type: "tab", tab: "engines", state, version: 1 });
    const ready = l.screen.findAll((el) => el.tagName === "li" && el.dataset?.id === "ready")[0];
    assert.equal(recheckButtons(ready).length, 0);
  });
});

describe("engines screen: node detail lines", () => {
  /** The current fixture with one flow node's detail key and params replaced. */
  function withNode(id: string, patch: Record<string, unknown>) {
    const state = stateOf("current") as { flow: Array<Record<string, unknown>> };
    const node = state.flow.find((n) => n.id === id)!;
    Object.assign(node, patch);
    const l = load();
    l.send({ type: "tab", tab: "engines", state, version: 1 });
    return l.screen.findAll((el) => el.tagName === "li" && el.dataset?.id === id)[0];
  }

  it("the Files sentence uses the singular for one language", () => {
    const node = withNode("files", { params: { kind: "engines.files.kind.flutter", source: "en", languages: 1 } });
    assert.ok(node.textContent.includes("Source language English; 1 language."), node.textContent);
    assert.ok(!node.textContent.includes("1 languages"));
  });

  it("the Files sentence uses the plural for several languages", () => {
    const node = withNode("files", { params: { kind: "engines.files.kind.flutter", source: "en", languages: 8 } });
    assert.ok(node.textContent.includes("Source language English; 8 languages."), node.textContent);
  });

  it("an empty detail string draws no detail line (the old-model sentence is empty)", () => {
    const node = withNode("models", { detail: "engines.node.models.old_detail", params: {} });
    assert.equal(byClass(node, "engines-node-detail").length, 0);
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

  it("after a one-click make default the notice says the new default and Undo posts one op", () => {
    const l = showing("trial", { defaultChange: { version: "Qwen 3.5, 9B",
      undo: { op: "undoDefault", args: { tag: "qwen3:8b" }, label: "engines.default_changed.undo", params: { version: "Qwen 3, 8B" }, gate: "write" },
      dismiss: { op: "dismissDefault", label: "engines.default_changed.dismiss" } } });
    const note = byClass(l.screen, "engines-default-changed")[0];
    assert.ok(note.textContent.includes("Default is now Qwen 3.5, 9B"));
    const undo = note.findAll((el) => el.tagName === "button" && el.textContent.includes("Switch back to Qwen 3, 8B"))[0];
    undo.click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "undoDefault", args: { tag: "qwen3:8b" } });
    // No confirm bar sits anywhere: the click is the whole action.
    assert.equal(byClass(l.screen, "kit-confirm").length, 0);
  });

  it("the upgrade card is neutral information: no yellow frame, no warning badge", () => {
    const card = byClass(showing("download").screen, "engines-upgrade")[0];
    const classes = String(card.className || card.getAttribute?.("class") || "");
    assert.ok(classes.includes("level-neutral"), classes);
    assert.ok(!classes.includes("level-attention"), classes);
    assert.equal(card.findAll((el) => String(el.className || "").includes("level-attention")).length, 0);
    assert.ok(!card.textContent.includes("Needs attention"));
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
    assert.ok(l.screen.textContent.includes("Licenses recorded for 3 models. 1 could not be matched to a known license automatically."));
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
    // Both lists are declared up front: the state is read and written through one type, so no second cast is needed.
    const state = stateOf("current") as { models: Record<string, unknown>[]; engines: Record<string, unknown>[] };
    const base = state.models[0];
    const model = (tag: string, extra: Record<string, unknown>) => ({ ...base, tag, level: null, word: null, role: "other", inUse: false,
      installed: false, fits: null, brokenPct: null, goodPct: null, actions: [], ...extra });
    state.models = [model("used:9b", { inUse: true, role: "current", installed: true, fits: true }),
      model("big:27b", { role: "too_big", fits: false }), model("unknown:7b", {})];
    // No service row is a warning here: a warning row opens the Engines group by itself (see the warnings test below).
    state.engines = state.engines.map((r) => ({ ...r, level: "ok" }));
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

describe("engines screen: every warning has its fix in the same card", () => {
  it("a low disk alone does not mark the setup chart: its fix lives under the Models header", () => {
    // Fix under test: the chart's border and badge followed the tab status, so a low disk made the chart
    // yellow although none of its cards had a control for it.
    const base = stateOf("current") as { machine: Record<string, unknown> };
    const l = showing("current", { status: "attention", machine: { ...base.machine, freeText: "7.4 GB", storePath: "F:\Ollama", storeSource: "server", lowDisk: true } });
    const flow = byClass(l.screen, "engines-part-flow")[0];
    assert.equal(flow.classList.contains("level-attention"), false, "the chart carries no warning frame");
    // The disk warning still shows, with its fix open beside it.
    assert.equal(byClass(l.screen, "engines-disk-folder-body").length, 1);
  });

  it("a model row with a warning badge has its button on the row", () => {
    const l = showing("not-installed");
    const rows = byClass(l.screen, "engines-model");
    const buttons = rows.flatMap((r) => r.findAll((el) => el.tagName === "button" && el.textContent.startsWith("Download")));
    assert.ok(buttons.length > 0, "the in-use model that is not on this PC offers Download on its own row");
    buttons[0].click();
    assert.equal(l.posted.filter((m) => m.type === "op").pop()?.op, "download");
  });

  it("a pinned-model banner without the tool's fix text says in one sentence what to do", () => {
    const pinned = { id: "pin", label: "Pinned model", about: "About it", name: "SAROPA_QWEN_MODEL", model: null, fix: null };
    const l = showing("current", { settings: { fixed: null, pinned, keysFromEnv: null, thinkOff: null, stepDown: null, offload: null, models: {} } });
    const banner = byClass(l.screen, "engines-setting-banner")[0];
    assert.ok(banner.textContent.includes("remove SAROPA_QWEN_MODEL from this PC's environment variables, then restart VS Code"), banner.textContent);
  });

  it("an online lookup that did not get through shows Look Online Now in the same section", () => {
    const l = showing("current", { online: { state: "failed", at: null, line: "x", lookNow: { op: "recheck", label: "engines.action.look_online", gate: "online" } } });
    const part = byClass(l.screen, "engines-part-online")[0];
    const buttons = part.findAll((el) => el.tagName === "button" && el.textContent === "Look Online Now");
    assert.equal(buttons.length, 1);
    buttons[0].click();
    assert.equal(l.posted.filter((m) => m.type === "op").pop()?.op, "recheck");
  });

  it("an old model list is plain information: no warning color class, header not marked", () => {
    const base = stateOf("current") as { machine: Record<string, unknown> };
    const l = showing("current", { machine: { ...base.machine, listDate: "2026-01-01", listStale: true, listAge: 300 } });
    assert.equal(byClass(l.screen, "engines-stale").length, 0);
    assert.ok(l.screen.textContent.includes("Model list is 300 days old"));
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
    // One marker only: the change-folder card carries the warning frame; the Models header does not repeat it.
    assert.ok(byClass(l.screen, "engines-disk-folder")[0].classList.contains("level-attention"));
    const modelsGroup = l.screen.findAll((el) => el.dataset && el.dataset.group === "models")[0];
    assert.ok(!modelsGroup || !modelsGroup.classList.contains("level-attention"), "the Models header is not a second marker");
    // The help is always open while low, so no toggle that does nothing is drawn.
    assert.equal(l.screen.findAll((el) => el.tagName === "button" && el.textContent === "Change folder").length, 0);
  });

  it("no low-disk fix is drawn when the disk is fine", () => {
    const l = withDisk(false);
    assert.ok(!l.screen.textContent.includes("Little space is left"));
  });
});

/** The view model of a fixture with some of its checks changed (the callback edits the parsed check data in place). */
function stateMutated(name: string, kind: CheckKind, mutate: (data: any) => void, dev = false, extra: Record<string, unknown> = {}): Record<string, unknown> {
  const dir = path.join(ENGINES, name, "checks");
  const checks = new Map<CheckKind, CheckResult>();
  for (const file of fs.readdirSync(dir)) {
    const k = file.replace(/\.json$/, "") as CheckKind;
    const doc = JSON.parse(fs.readFileSync(path.join(dir, file), "utf8"));
    if (k === kind) { mutate(doc && doc.kind ? doc.data : doc); }
    checks.set(k, doc && typeof doc.ok === "boolean" && doc.kind ? doc : { kind: k, at: new Date(NOW).toISOString(), ok: true, data: doc, lastGood: null });
  }
  const ctx = { t, dev, memory: {}, check: (k: CheckKind) => checks.get(k) || null, ref: (f: string) => `ref:${f}` } as unknown as TabContext;
  return { ...(controller.state(ctx) as Record<string, unknown>), confirm: null, ...extra };
}

describe("engines screen: warning audit (every warning has its fix in its own card)", () => {
  it("a widening switch's question opens in the settings card, never in a top banner", () => {
    const keysFromEnv = { id: "k", label: "Use keys from the environment", about: "About it", on: false, confirm: "Allow it?", outcome: null };
    const settings = { fixed: null, pinned: null, keysFromEnv, thinkOff: null, stepDown: null, offload: null, models: {} };
    const l = showing("current", { settings, confirm: { id: "c1", text: "Allow it?", action: "Turn On", anchor: "settings" } });
    const bar = byClass(l.screen, "kit-confirm")[0];
    let at = bar.parentNode;
    while (at && !at.classList.contains("engines-settings")) { at = at.parentNode; }
    assert.ok(at, "the bar sits inside the settings card");
    assert.ok(!byClass(l.screen, "engines-part-confirm").some((n) => !n.hidden && n.children.length > 0), "nothing at the top");
  });

  it("the controller anchors only a confirm-marked switch to the settings card", () => {
    // No settings check: a setting click names no card, so a plain save never opens a bar in the card.
    const ctx = { t, dev: false, memory: {}, check: () => null, ref: () => "" } as unknown as TabContext;
    assert.equal(controller.anchor!("setting", { id: "k", on: true }, ctx), null);
  });

  it("a service that needs no key is a neutral fact, not a green or yellow status", () => {
    const view = stateMutated("current", "keys", (d) => { d.keys = [{ engine: "libre", stored: false, needs_key: false }]; }) as { engines: { level: string }[] };
    assert.equal(view.engines[0].level, "neutral");
  });

  it("a service that needs a key and has none stays a warning, with Add or Replace Key on its row", () => {
    const l = showing("current");
    const row = l.screen.findAll((el) => el.dataset && el.dataset.row === "key:google")[0] || l.screen;
    assert.ok(row.findAll((el) => el.tagName === "button" && el.textContent === "Add or Replace Key").length >= 1);
  });

  it("a stopped Ollama with no start command says what to do and where, beside Re-check", () => {
    const view = stateMutated("stopped", "engines", (d) => { delete d.cli.ollama_commands.start; }) as { flow: { id: string; detail: string; clear?: { label: string } | null; next: unknown }[] };
    const node = view.flow[0];
    assert.equal(node.next, null);
    assert.equal(node.detail, "engines.node.ollama.stopped_manual_detail");
    assert.equal(node.clear && node.clear.label, "engines.action.recheck");
    const l = load();
    l.send({ type: "tab", tab: "engines", state: { ...view, confirm: null }, version: 1 });
    assert.ok(l.screen.textContent.includes("Start it from its app or with ollama serve, then use Re-check."));
    assert.equal(l.screen.findAll((el) => el.tagName === "button" && el.textContent === "Re-check").length >= 1, true);
  });

  it("the About section opens by itself while the online lookup has not got through, so its fix is visible", () => {
    const l = showing("current", { online: { state: "failed", at: null, line: "x", lookNow: { op: "recheck", label: "engines.action.look_online", gate: "online" } } });
    const about = l.screen.findAll((el) => el.dataset && el.dataset.fold === "engines.about")[0];
    assert.ok(about.hasAttribute("open"), "open while the warning stands");
  });

  it("the Free up disk space section says its title and intro once, not again inside its card", () => {
    const blobs = { scan: { op: "blobsScan", label: "engines.blobs.scan" }, busy: null, outcome: { text: "The scan did not finish.", ok: false, logRef: null },
      result: null, ask: null, use: null, level: "attention", summary: { state: "unscanned", size: null } };
    const l = showing("current", { blobs });
    const text = l.screen.textContent;
    assert.equal(text.split("Free up disk space").length - 1, 1);
    // The intro is read from the string file, so rewording it never breaks the test.
    assert.equal(text.split(strings()["engines.blobs.intro"]).length - 1, 1);
    // The failed scan is a warning: its fix (the scan button and a sentence) stands in the same card.
    const card = byClass(l.screen, "engines-blobs")[0];
    assert.ok(card.findAll((el) => el.tagName === "button" && el.textContent === "Find Unused Ollama Files").length === 1);
    assert.ok(card.textContent.includes("Run Find Unused Ollama Files again"), card.textContent);
  });

  it("the Free up disk space card is cleared when Python goes missing, so no live Delete stays on screen", () => {
    // Bug: the blocked (Python unavailable) branch cleared every part except the disk-space one, so a card
    // drawn earlier kept armed Delete/Move buttons whose scripts cannot run. Draw it, then block.
    const blobs = { scan: { op: "blobsScan", label: "engines.blobs.scan" }, busy: null, outcome: null, result: null, ask: null, use: null, level: "ok", summary: { state: "unscanned", size: null } };
    const l = showing("current", { blobs });
    assert.equal(byClass(l.screen, "engines-blobs").length, 1, "drawn before the block");
    const blocked = { ...(stateOf("current") as Record<string, unknown>), status: "unavailable", flow: [], blobs,
      unavailable: { reason: "no_python", minimum: "3.10", level: "problem" } };
    l.send({ type: "tab", tab: "engines", state: blocked, version: 3 });
    assert.equal(byClass(l.screen, "engines-blobs").length, 0, "the card is gone while blocked");
    // The Disk space row has nothing to run without Python either: it is cleared with the card.
    assert.equal(byClass(l.screen, "engines-disk-row").length, 0, "the row is gone while blocked");
  });

  it("the Set Model Folder result carries an icon, not only a colored edge", () => {
    const view = stateMutated("current", "engines", () => undefined, true) as { engines: { id: string; note: unknown }[] };
    const nllb = view.engines.find((r) => r.id === "nllb");
    // The fixture may carry no NLLB row; the note is then drawn from a row built here.
    const row = nllb || { id: "nllb", name: "NLLB", level: null, word: "engines.engine.not_in_use", detail: "engines.engine.nllb.missing", params: {}, key: null,
      devOnly: true, variant: null, revision: null, versionNote: null, folder: null, pickFolder: true, note: null };
    const engines = view.engines.filter((r) => r.id !== "nllb").concat([{ ...row, note: { level: "attention", line: "Pick a folder." } } as never]);
    const l = load();
    l.send({ type: "tab", tab: "engines", state: { ...view, dev: true, engines, confirm: null }, version: 1 });
    const note = byClass(l.screen, "engines-engine-note")[0];
    assert.ok(note, "the note is drawn");
    assert.ok(note.findAll((el) => el.classList.contains("codicon-warning")).length === 1, "an attention note has the warning icon");
    assert.ok(note.textContent.includes("Pick a folder."));
  });
});

describe("engines screen: warnings on the Engines tab keep their fix in view", () => {
  /** The Engines group node and whether it is open. */
  const enginesGroup = (l: ReturnType<typeof showing>) => {
    const node = byClass(l.screen, "kit-group").find((el) => el.getAttribute("data-id") === "engines")!;
    return { node, open: byClass(node, "kit-group-toggle")[0].getAttribute("aria-expanded") === "true" };
  };

  it("a service that needs a key opens the Engines group, so its Add or Replace Key button is visible", () => {
    // Fix under test: the group starts closed and its header turned yellow, hiding the row's own fix.
    const l = showing("current");
    const g = enginesGroup(l);
    assert.equal(g.open, true);
    assert.ok(g.node.findAll((el) => el.tagName === "button" && el.textContent === "Add or Replace Key" && shown(el)).length >= 1);
  });

  it("a group the person closes stays closed over a redraw with the same warning", () => {
    const l = showing("current");
    byClass(enginesGroup(l).node, "kit-group-toggle")[0].click();
    assert.equal(enginesGroup(l).open, false);
    l.send({ type: "tab", tab: "engines", state: stateOf("current"), version: 2 });
    assert.equal(enginesGroup(l).open, false, "the same warning does not reopen it");
  });

  it("the model folder help copies the variable name alone, not a placeholder to edit", () => {
    // Fix under test: Copy held "OLLAMA_MODELS=<new folder>", text that had to be edited before use.
    const base = stateOf("current") as { machine: Record<string, unknown> };
    const l = showing("current", { machine: { ...base.machine, freeText: "7.4 GB", storePath: "F:\Ollama", storeSource: "server", lowDisk: true } });
    const body = byClass(l.screen, "engines-disk-folder-body")[0];
    assert.equal(byClass(body, "engines-command-text")[0].textContent, "OLLAMA_MODELS");
  });

  it("a service row says its key state once: the badge names it, the sentence says what to do", () => {
    const l = showing("current");
    const text = enginesGroup(l).node.textContent;
    assert.ok(text.includes("Add a service key to use this service."));
    assert.equal(text.includes("No service key stored."), false);
  });
});

describe("engines screen: Disk space row at the top", () => {
  /** A blobs view model with the given summary and scan state (the fields the row reads, plus the card's). */
  const blobsWith = (summary: { state: string; size: string | null; age?: unknown; old?: boolean }, extra: Record<string, unknown> = {}) => ({
    scan: { op: "blobsScan", label: "engines.blobs.scan" }, busy: null, outcome: null, result: null, ask: null, use: null, level: "ok", summary, ...extra });
  /** The row's node, or undefined when none is drawn. */
  const row = (l: ReturnType<typeof load>) => byClass(l.screen, "engines-disk-row")[0];
  const buttons = (n: FakeElement) => n.findAll((el) => el.tagName === "button");
  /** Record scrollIntoView calls of parts, since the fake DOM has none. */
  const recordScroll = () => {
    const scrolled: string[] = [];
    (FakeElement.prototype as unknown as { scrollIntoView: () => void }).scrollIntoView = function (this: FakeElement) {
      scrolled.push(this.className);
    };
    return scrolled;
  };

  it("a scan restored from an earlier session says so once in the card, neutral; a scan of this session says nothing", () => {
    const result = { unused: null, blocked: null, partial: null, stores: [], models: [], cut: false, actions: [] };
    const note = strings()["engines.blobs.restored"];
    const count = (restored: boolean) => {
      const l = showing("current", { blobs: blobsWith({ state: "none", size: null, age: { unit: "day", count: 3 }, old: false }, { result, restored }) });
      return { n: byClass(l.screen, "engines-blobs")[0].findAll((el) => el.textContent === note).length,
        marked: byClass(l.screen, "engines-blobs")[0].findAll((el) => el.textContent === note && el.className.includes("warning")).length };
    };
    assert.deepEqual(count(true), { n: 1, marked: 0 });
    assert.deepEqual(count(false), { n: 0, marked: 0 });
  });

  it("sits at the top of the tab, above the setup chart, and the cleanup section stays last", () => {
    const l = showing("current", { blobs: blobsWith({ state: "unscanned", size: null }) });
    const tab = byClass(l.screen, "engines-tab")[0];
    const order = tab.children.map((c) => (c as FakeElement).className);
    const at = (name: string) => order.findIndex((c) => c.includes("engines-part-" + name));
    assert.ok(at("diskSummary") >= 0 && at("diskSummary") < at("flow"), order.join(" | "));
    assert.equal(at("blobs"), order.length - 1, "the cleanup section is still the last part");
  });

  it("before any scan: one neutral line and a Find Unused Ollama Files verb that runs the scan, scrolls and focuses the section", () => {
    const l = showing("current", { blobs: blobsWith({ state: "unscanned", size: null }) });
    const scrolled = recordScroll();
    const r = row(l);
    assert.equal(r.textContent.includes(strings()["engines.diskrow.unscanned"]), true);
    // Neutral: no status frame, badge or warning icon anywhere in the row.
    assert.equal(r.findAll((el) => el.classList.contains("codicon-warning") || el.className.includes("status")).length, 0);
    const [button] = buttons(r);
    assert.equal(buttons(r).length, 1);
    assert.equal(button.textContent, "Find Unused Ollama Files");
    button.click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "blobsScan", args: null });
    assert.deepEqual(scrolled.map((c) => c.includes("engines-part-blobs")), [true]);
    const heading = byClass(l.screen, "engines-section-title").find((h) => h.textContent === "Free up disk space")!;
    assert.equal(heading.getAttribute("tabindex"), "-1");
    assert.equal(l.win.document.activeElement, heading);
  });

  it("after a scan with unused files: the size once and a Show Unused Files link that only goes to the section", () => {
    const l = showing("current", { blobs: blobsWith({ state: "some", size: "9.3 GB" }) });
    const scrolled = recordScroll();
    const r = row(l);
    assert.equal(r.textContent.includes("9.3 GB of unused Ollama files can be freed."), true, r.textContent);
    const [link] = buttons(r);
    assert.equal(link.textContent, "Show Unused Files");
    const before = l.posted.filter((m) => m.type === "op").length;
    link.click();
    // The link runs nothing: no op is posted, and the section is scrolled to and focused.
    assert.equal(l.posted.filter((m) => m.type === "op").length, before);
    assert.equal(scrolled.length, 1);
    assert.equal(l.win.document.activeElement, byClass(l.screen, "engines-section-title").find((h) => h.textContent === "Free up disk space"));
  });

  it("a scan that found nothing says Nothing to free up with no button", () => {
    const l = showing("current", { blobs: blobsWith({ state: "none", size: null }) });
    const r = row(l);
    assert.equal(r.textContent, "Nothing to free up.");
    assert.equal(buttons(r).length, 0);
  });

  it("a fresh scan: the age once, no Scan Again, no warning marks", () => {
    const l = showing("current", { blobs: blobsWith({ state: "some", size: "9.3 GB", age: { unit: "day", count: 3 }, old: false }) });
    const r = row(l);
    assert.equal(r.textContent.includes("Scanned 3 days ago."), true, r.textContent);
    assert.deepEqual(buttons(r).map((b) => b.textContent), ["Show Unused Files"]);
    assert.equal(r.findAll((el) => el.classList.contains("codicon-warning") || el.className.includes("status")).length, 0);
    // The card below does not repeat the age.
    assert.equal(l.screen.textContent.split("Scanned 3 days ago.").length, 2);
  });

  it("plural forms: one unit and just now", () => {
    assert.equal(row(showing("current", { blobs: blobsWith({ state: "none", size: null, age: { unit: "day", count: 1 }, old: false }) })).textContent,
      "Nothing to free up.Scanned 1 day ago.");
    assert.equal(row(showing("current", { blobs: blobsWith({ state: "none", size: null, age: { unit: "now", count: 0 }, old: false }) })).textContent.includes("Scanned just now."), true);
    assert.equal(row(showing("current", { blobs: blobsWith({ state: "none", size: null, age: { unit: "hour", count: 5 }, old: false }) })).textContent.includes("Scanned 5 hours ago."), true);
  });

  it("an old scan: the age plus a neutral Scan Again verb that runs the read-only scan, scrolls and focuses the section", () => {
    const l = showing("current", { blobs: blobsWith({ state: "some", size: "9.3 GB", age: { unit: "day", count: 9 }, old: true }) });
    const scrolled = recordScroll();
    const r = row(l);
    assert.equal(r.textContent.includes("Scanned 9 days ago."), true, r.textContent);
    assert.deepEqual(buttons(r).map((b) => b.textContent), ["Show Unused Files", "Check Again"]);
    assert.equal(r.findAll((el) => el.classList.contains("codicon-warning") || el.className.includes("status")).length, 0);
    buttons(r)[1].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "blobsScan", args: null });
    assert.equal(scrolled.length, 1);
    assert.equal(l.win.document.activeElement, byClass(l.screen, "engines-section-title").find((h) => h.textContent === "Free up disk space"));
  });

  it("an old scan that found nothing still offers Scan Again", () => {
    const r = row(showing("current", { blobs: blobsWith({ state: "none", size: null, age: { unit: "day", count: 7 }, old: true }) }));
    assert.deepEqual(buttons(r).map((b) => b.textContent), ["Check Again"]);
  });

  it("while scanning: spinner and Scanning the drives, no age and no button even for an old scan", () => {
    const r = row(showing("current", { blobs: blobsWith({ state: "some", size: "9.3 GB", age: { unit: "day", count: 9 }, old: true }, { busy: "scanning" }) }));
    assert.equal(r.textContent.includes(strings()["engines.blobs.scanning"]), true);
    assert.equal(r.textContent.includes("Scanned"), false);
    assert.equal(buttons(r).length, 0);
  });

  it("no scan yet: unchanged (no age, only Find Unused Ollama Files)", () => {
    const r = row(showing("current", { blobs: blobsWith({ state: "unscanned", size: null, age: null, old: false }) }));
    assert.equal(r.textContent.includes("Scanned"), false);
    assert.deepEqual(buttons(r).map((b) => b.textContent), ["Find Unused Ollama Files"]);
  });

  it("a size the tool did not give is not invented", () => {
    const l = showing("current", { blobs: blobsWith({ state: "some", size: null }) });
    assert.equal(row(l).textContent.includes("0 MB"), false);
    assert.equal(row(l).textContent.includes("Unused Ollama files can be freed."), true);
  });

  it("while the scan runs the row shows progress and no button", () => {
    const l = showing("current", { blobs: blobsWith({ state: "unscanned", size: null }, { busy: "scanning" }) });
    const r = row(l);
    assert.equal(buttons(r).length, 0);
    assert.equal(r.textContent.includes("Scanning the drives"), true);
  });

  it("the row is never a warning: no attention markers and no repeat of the cleanup section's heading or intro", () => {
    const l = showing("current", { blobs: blobsWith({ state: "some", size: "9.3 GB" }) });
    const r = row(l);
    assert.equal(r.textContent.includes("Free up disk space"), false);
    assert.equal(r.textContent.includes(strings()["engines.blobs.intro"]), false);
    assert.equal(r.findAll((el) => el.classList.contains("codicon-warning")).length, 0);
  });
});

describe("engines screen: Ollama program folder", () => {
  /** A program view model (enginesProgram.ts) with the given overrides. */
  const programWith = (extra: Record<string, unknown> = {}) => ({ folder: "D:\\Ollama", busy: null,
    choose: { op: "programChoose", label: "engines.program.choose" }, unfinished: null, check: null, move: null, outcome: null,
    level: "ok", ...extra });
  /** The card's part. */
  const card = (l: ReturnType<typeof load>) => byClass(l.screen, "engines-part-program")[0];
  const labels = (n: FakeElement) => n.findAll((el) => el.tagName === "button").map((b) => b.textContent.trim());

  it("names the folder and offers Choose New Folder, as plain information", () => {
    const l = showing("current", { program: programWith() });
    const c = card(l);
    assert.ok(c.textContent.includes("D:\\Ollama"));
    assert.deepEqual(labels(c), [strings()["engines.program.choose"]]);
    assert.equal(c.findAll((el) => el.classList.contains("codicon-warning")).length, 0);
  });

  it("a refusal shows the tool's sentence with its fix button in the same card", () => {
    const l = showing("current", { program: programWith({ level: "attention",
      check: { target: "E:\\New", ok: false, text: "Model folders are inside.", fixes: [{ op: "programModels", label: "engines.program.show_models" }] } }) });
    const c = card(l);
    assert.ok(c.textContent.includes("Model folders are inside."));
    assert.ok(labels(c).includes(strings()["engines.program.show_models"]));
  });

  it("a ready check offers Move Ollama with the download size; an unfinished move offers Finish Recovery only", () => {
    let c = card(showing("current", { program: programWith({ check: { target: "E:\\New", ok: true, text: "Ready.", fixes: [] },
      move: { op: "programAsk", label: "engines.program.move", params: { size: "2.0 GB" } } }) }));
    assert.ok(labels(c).some((x) => x.includes("2.0 GB")));
    c = card(showing("current", { program: programWith({ level: "attention",
      unfinished: { old: "D:\\Ollama", target: "E:\\New", recover: { op: "programRecover", label: "engines.program.recover" } } }) }));
    assert.deepEqual(labels(c), [strings()["engines.program.recover"]]);
  });
});

describe("engines screen: the sign-in card", () => {
  it("shows the last sign-in start on a 12-hour clock, with Start Ollama as the kit's token button", () => {
    const signin = { level: "attention", line: "engines.signin.on", command: "pythonw", runs: "ollama serve", others: [], unread: [],
      last: { line: "engines.signin.last.no_answer", time: new Date(2026, 10, 30, 15, 5, 0).toISOString(), seconds: 120 },
      buttons: [{ op: "startOllama", args: null, label: "engines.signin.start", token: "tok-signin" }], note: null };
    const { screen } = showing("stopped", { signin });
    assert.ok(/Last sign-in start \(.*3:05.PM\): Ollama did not answer within 120 seconds\. Press Start Ollama\./.test(screen.textContent), screen.textContent);
    assert.equal(screen.findAll((el) => el.tagName === "button" && el.dataset.token === "tok-signin").length, 1);
  });
});
