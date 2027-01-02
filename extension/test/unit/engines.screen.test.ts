/*
 * Setup > Engine, screen side (dashboard/js/screens/tabs/engines.js): the view model of each fixture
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
import { aboutTexts, blueButtons, FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";
import { llamaStatusCard, llamaView } from "../../src/screens/tabs/enginesLlamacpp";

const NOW = new Date(2026, 10, 30, 14, 20, 0).getTime();
const ENGINES = path.join(FIXTURES, "screens", "engines");

/** The merged screen strings: the kit's and this tab's. */
function strings(): Record<string, string> {
  const read = (name: string) => JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", name), "utf8"));
  // The Speed test section on this tab takes its words from the benchmark bundle.
  return { ...read("kit.en.json"), ...read("engines.en.json"), ...read("benchmark.en.json") };
}

/** The view model of a fixture state, as the extension sends it. */
function stateOf(name: string, extra: Record<string, unknown> = {},
  edit?: (checks: Map<CheckKind, CheckResult>) => void): Record<string, unknown> {
  const checks = new Map<CheckKind, CheckResult>();
  const dir = path.join(ENGINES, name, "checks");
  for (const file of fs.existsSync(dir) ? fs.readdirSync(dir) : []) {
    const kind = file.replace(/\.json$/, "") as CheckKind;
    const doc = JSON.parse(fs.readFileSync(path.join(dir, file), "utf8"));
    checks.set(kind, doc && typeof doc.ok === "boolean" && doc.kind ? doc : { kind, at: new Date(NOW).toISOString(), ok: true, data: doc, lastGood: null });
  }
  // A test may change the fixture's check data first (a model row the fixture lacks).
  edit?.(checks);
  // ref stands in for the extension's log token, so the failed state can draw Open Log.
  const ctx = { t, dev: false, memory: {}, check: (kind: CheckKind) => checks.get(kind) || null, ref: (file: string) => `ref:${file}` } as unknown as TabContext;
  return { ...(controller.state(ctx) as Record<string, unknown>), confirm: null, ...extra };
}

/**
 * screens.html's scripts in a fake window, initialized for the Setup screen on the Engine tab. W4: with `variant` "models" the
 * tab's registered screen is the model tools' drawing (engines.js create("models"), which Setup > Models mounts around its
 * compare cards), so the sections that moved there are tested with the same fixtures; ops still go out for this tab.
 */
function load(variant: "engine" | "models" = "engine") {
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
  if (variant === "models") {
    (win.SaropaScreen as { register(tab: string, impl: unknown): void }).register("engines", (win.SaropaEnginesTab as { create(v: string): unknown }).create("models"));
  }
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
const primaries = (root: FakeElement) => blueButtons(root);

/** One of the tab's closed sections, whether it is open, and the fix buttons shown under its closed header. */
const section = (l: { screen: FakeElement }, name: string) => byClass(l.screen, "engines-section-" + name)[0];
const isOpen = (l: { screen: FakeElement }, name: string) => byClass(section(l, name), "kit-fold")[0].hasAttribute("open");
const fixes = (l: { screen: FakeElement }, name: string) => byClass(section(l, name), "engines-closed-fix")
  .filter((el) => !el.hidden).flatMap((el) => el.findAll((b) => b.tagName === "button"));

/** A loaded screen showing one fixture state. */
/** The folder rows the extension sends (enginesFolders.ts): the model folder with its buttons beside the path. */
const folderRows = (over: Record<string, unknown> = {}, level = "ok") => ({ level, rows: [{ id: "ollama_models", label: "engines.folderrow.ollama_models",
  path: "F:\\Ollama", exists: true, size: "120.0 GB", free: "7.4 GB", drive: "F:", missing: null, warning: null, note: null,
  buttons: [{ op: "folderChange", label: "engines.folder.change", args: { id: "ollama_models" } },
    { op: "folderDefault", label: "engines.folderrow.use_default", args: { id: "ollama_models" } }],
  outcome: null, undo: null, busy: false, ...over }] });

function showing(name: string, extra: Record<string, unknown> = {}, edit?: (checks: Map<CheckKind, CheckResult>) => void, variant: "engine" | "models" = "engine") {
  const l = load(variant);
  l.send({ type: "tab", tab: "engines", state: stateOf(name, extra, edit), version: 1 });
  // The host swallows a tab's exception into a console warning; none may appear, nor a second primary.
  assert.deepEqual(l.win.warnings, []);
  return l;
}

/** The same, drawn as the model tools of Setup > Models (W4: model rows, upgrade, checks, licenses and the larger model moved there). */
const showingModels = (name: string, extra: Record<string, unknown> = {}, edit?: (checks: Map<CheckKind, CheckResult>) => void) =>
  showing(name, extra, edit, "models");

describe("engines screen: flowchart", () => {
  it("says setup is not finished in the headline, with no Ready step", () => {
    const nodes = byClass(showing("stopped").screen, "engines-node");
    assert.ok(nodes.length === 3, "Ready to translate is the headline, not a step");
    assert.ok(byClass(showing("stopped").screen, "engines-flow-head")[0].textContent.includes("Setup is not finished"));
  });

  it("draws the three steps with their status words and versions", () => {
    const l = showing("current");
    const nodes = byClass(l.screen, "engines-node");
    assert.equal(nodes.length, 3);
    assert.ok(nodes[0].textContent.includes("0.40.16"));
    assert.ok(nodes[1].textContent.includes("Qwen 3.5, 9B"));
    const head = byClass(l.screen, "engines-flow-head")[0].textContent;
    assert.ok(head.includes("Engine ready"), head);
    // Each fact once: the button says what is next, the header says when, and the badge is its icon alone.
    assert.ok(!head.includes("starts a translation") && !head.includes("Checked"), head);
    assert.equal(byClass(byClass(l.screen, "engines-flow-head")[0], "is-compact").length, 1);
    assert.ok(!l.screen.textContent.includes("newest model that fits"));
    // The model step states the size under the human name and does not repeat the raw tag; the source language is named, not coded.
    assert.ok(nodes[1].textContent.includes("6.6 GB"));
    assert.ok(!nodes[1].textContent.includes("qwen3.5:9b"));
    assert.ok(nodes[2].textContent.includes("English"));
    // W4: no step has anything to do, but the Model step always says where the model is chosen: one gray Open Models button
    // (the model tools moved to Setup > Models), never a blue one.
    const steps = byClass(l.screen, "has-step");
    assert.equal(steps.length, 1, "only the Model step carries a button");
    assert.equal(steps[0].dataset.id, "models");
    const openModels = steps[0].findAll((el) => el.tagName === "button");
    assert.deepEqual(openModels.map((b) => b.textContent), ["Open Models"]);
    openModels[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "switchTab").map((m) => m.tab), ["benchmark"], "Open Models switches to the Models tab");
    // Every step's status is the shared component, with its word.
    assert.equal(byClass(nodes[0], "kit-status").length, 1);
    // W10: with every step done the one primary leads on to translating: the Translate home (was Setup > Languages).
    const primary = primaries(l.screen);
    assert.deepEqual(primary.map((b) => b.textContent), ["Open Translate"]);
    primary[0].click();
    assert.deepEqual(l.posted.pop(), { type: "command", command: "saropaTranslate.openScreen", args: "translate" });
  });

  it("a broken step makes the later steps wait; Start Ollama is the one primary, with its command", () => {
    const l = showing("stopped");
    const nodes = byClass(l.screen, "engines-node");
    assert.deepEqual(nodes.slice(1).map((n) => n.classList.contains("is-waiting")), [true, true]);
    const primary = primaries(l.screen);
    assert.equal(primary.length, 1);
    assert.equal(primary[0].textContent, "Start Ollama");
    // The step's button is the headline's: it is drawn there and not repeated on the step.
    assert.equal(byClass(l.screen, "engines-flow-head")[0].findAll((el) => el === primary[0]).length, 1);
    assert.equal(nodes[0].findAll((el) => el.tagName === "button" && el.textContent === "Start Ollama").length, 0);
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
    assert.deepEqual(labels, ["Copy", "Check Again"]);
    assert.equal(primaries(l.screen)[0].textContent, "Update Ollama to 0.41.0", "the run button is the headline's");
    assert.equal(primaries(l.screen).length, 1, "exactly one primary button");
  });
});

describe("engines screen: each fact once", () => {
  it("the model in use leaves its size, build and date to the Model step; its row answers yes", () => {
    const l = showingModels("current");
    const row = byClass(l.screen, "engines-model").find((m) => m.textContent.includes("qwen3.5:9b"))!;
    assert.ok(!row.textContent.includes("6.6 GB ·") && !row.textContent.includes("build "), row.textContent);
    assert.ok(row.textContent.includes("On this PCyes"), row.textContent);
    // "Up to date" belongs to the steps: Ollama and Model say it once each, and the row does not repeat it.
    assert.ok(!row.textContent.toLowerCase().includes("up to date"), row.textContent);
    for (const step of byClass(l.screen, "engines-node").slice(0, 2)) {
      assert.equal(step.textContent.split("Up to date").length - 1, 1, step.textContent);
    }
  });
});

describe("engines screen: a model's \"...\" menu", () => {
  // Owner report: the menu said "Use for One Language" and "Copy Download Command" without saying of which model,
  // and its button floated apart from the model.
  it("sits on the model's title line, and every item names the model", () => {
    const l = showingModels("current");
    const row = byClass(l.screen, "engines-model").find((m) => m.textContent.includes("qwen3.5:9b"))!;
    const title = byClass(row, "engines-model-name")[0];
    const button = byClass(title, "kit-menu-button")[0];
    assert.ok(button, "the button is inside the title line");
    const name = title.findAll((el) => el.tagName === "strong")[0].textContent;
    assert.equal(button.getAttribute("aria-label"), "More actions for " + name);
    button.click();
    const items = l.win.document.body.findAll((el) => el.getAttribute("role") === "menuitem").map((el) => el.textContent);
    assert.ok(items.length > 0);
    for (const item of items) {
      assert.ok(item.includes(name), item);
    }
    assert.ok(items.includes("Use " + name + " for One Language…"), items.join(" | "));
    assert.ok(items.includes("Copy Download Command for " + name), items.join(" | "));
  });
});

describe("engines screen: per-step check time", () => {
  /** The current fixture with the Files step's own fields patched; returns that step's card. */
  function card(patch: Record<string, unknown>, extra: Record<string, unknown> = {}, id = "files") {
    const state = stateOf("current", extra) as { flow: Array<Record<string, unknown>> };
    const node = state.flow.find((n) => n.id === id)!;
    Object.assign(node, { recheckCard: { op: "recheckCard", label: "engines.action.recheck_card", args: { kind: id === "files" ? "project" : "engines" } } }, patch);
    const l = load();
    l.send({ type: "tab", tab: "engines", state, version: 1 });
    return { l, card: l.screen.findAll((el) => el.tagName === "li" && el.dataset?.id === id)[0] };
  }
  const minsAgo = (n: number) => new Date(NOW - n * 60 * 1000).toISOString();
  const recheckButtons = (c: FakeElement) => c.findAll((el) => el.tagName === "button" && el.textContent === "Check Again");

  it("a step that merely trails the header shows no time and no button: the header's time is the one", () => {
    const { card: c } = card({ checkedAt: minsAgo(9), checkFailed: false });
    assert.ok(!c.textContent.includes("Checked"), c.textContent);
    assert.equal(recheckButtons(c).length, 0);
  });

  it("a failed check with an unreadable or missing time claims nothing", () => {
    for (const checkedAt of ["not a date", null]) {
      const { card: c } = card({ checkedAt, checkFailed: true });
      assert.ok(!c.textContent.includes("Last successful"), c.textContent);
      assert.equal(recheckButtons(c).length, 0);
    }
  });

  it("a failed engine check is said once by the failure card, not again on its steps", () => {
    const error = { line: "x", log: null, logRef: null, lastGoodAt: minsAgo(5) };
    const { card: c } = card({ checkedAt: minsAgo(5), checkFailed: true }, { error }, "ollama");
    assert.ok(!c.textContent.includes("Last successful"), c.textContent);
  });

  it("a failed check's old time reads as the last successful check, never as a plain Checked", () => {
    const { card: c } = card({ checkedAt: minsAgo(5), checkFailed: true });
    assert.ok(c.textContent.includes("Last successful check 5 min ago"), c.textContent);
    assert.ok(!c.textContent.includes("Checked 5"), c.textContent);
  });

  it("the failed card's Check Again posts the card-scoped op", () => {
    const { l, card: c } = card({ checkedAt: minsAgo(3), checkFailed: true });
    const buttons = recheckButtons(c);
    assert.equal(buttons.length, 1);
    buttons[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "recheckCard", args: { kind: "project" } });
  });

  it("the Ready state is the headline: no Ready step is drawn, so no stale line or Recheck of its own", () => {
    const l = showing("current");
    assert.equal(l.screen.findAll((el) => el.tagName === "li" && el.dataset?.id === "ready").length, 0);
    assert.equal(recheckButtons(byClass(l.screen, "engines-flow-head")[0]).length, 0);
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

  // W11 leftover: scope label on the one step about the open project's text, and only there.
  it("the Files step says which project it is about when a project is open", () => {
    const node = withNode("files", { projectName: "My App" });
    assert.ok(node.textContent.includes("This project: My App"), node.textContent);
  });

  it("the Files step shows no project label when no project name is sent (no folder open)", () => {
    const node = withNode("files", { projectName: undefined });
    assert.ok(!node.textContent.includes("This project:"), node.textContent);
  });

  it("the Ollama and Model steps are PC-wide and never carry the project label", () => {
    const ollama = withNode("ollama", {});
    assert.ok(!ollama.textContent.includes("This project:"), ollama.textContent);
    const model = withNode("models", {});
    assert.ok(!model.textContent.includes("This project:"), model.textContent);
  });

  it("an empty detail string draws no detail line (the old-model sentence is empty)", () => {
    const node = withNode("models", { detail: "engines.node.models.old_detail", params: {} });
    assert.equal(byClass(node, "engines-node-detail").length, 0);
  });
});

describe("engines screen: models, upgrade and engines", () => {
  it("every model row states its version and tag; untested numbers say so in gray", () => {
    const l = showingModels("outdated");
    const rows = byClass(l.screen, "engines-model");
    assert.ok(rows.length >= 3);
    assert.ok(rows.every((r) => /Qwen \d/.test(r.textContent)));
    assert.ok(rows.some((r) => r.textContent.includes("qwen3:8b")));
    assert.ok(byClass(l.screen, "is-untested").some((n) => n.textContent.includes("not tested")));
  });

  it("the upgrade card shows the suggestion beside the model in use, with Not Now", () => {
    const l = showingModels("download");
    const card = byClass(l.screen, "engines-upgrade")[0];
    assert.ok(card.textContent.includes("Qwen 3, 8B"));
    assert.ok(card.textContent.includes("Qwen 3.5, 9B"));
    const notNow = card.findAll((el) => el.tagName === "button" && el.textContent === "Not Now")[0];
    notNow.click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "notNow", args: { tag: "qwen3.5:9b" } });
    // The offer is optional: its download is no primary. The model tools draw no blue button at all (W4): Setup > Models'
    // own Compare button is the screen's one, and Open Translate stays the Engine headline's.
    assert.equal(primaries(card).length, 0);
    assert.deepEqual(primaries(l.screen).map((b) => b.textContent), []);
    // Engine: the offer's download is not drawn there, so the headline leads on to Open Translate; the Model step's own
    // Open Models button is gray.
    assert.deepEqual(primaries(showing("download").screen).map((b) => b.textContent), ["Open Translate"]);
  });

  it("after a one-click make default the notice says the new default and Undo posts one op", () => {
    const l = showingModels("trial", { defaultChange: { version: "Qwen 3.5, 9B",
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

  // Regression: the notice of a Make Default clicked on a model-table row was drawn only at the top of the page.
  it("a make default notice of a table row's click is drawn in the table's card, not at the top", () => {
    const change = { version: "Qwen 3.5, 9B", anchor: "table",
      undo: { op: "undoDefault", args: { tag: "qwen3:8b" }, label: "engines.default_changed.undo", params: { version: "Qwen 3, 8B" }, gate: "write" },
      dismiss: { op: "dismissDefault", label: "engines.default_changed.dismiss" } };
    const l = showingModels("trial", { defaultChange: change });
    const notes = byClass(l.screen, "engines-default-changed");
    assert.equal(notes.length, 1, "said once");
    assert.ok(notes[0].textContent.includes("Default is now Qwen 3.5, 9B"));
    // Its parent chain holds the table part, not the top "changed" part.
    let inTop = false;
    for (let at: any = notes[0]; at; at = at.parentNode) {
      if (String(at.className || "").includes("engines-part-changed")) { inTop = true; }
    }
    assert.equal(inTop, false);
  });

  it("the upgrade card is neutral information: no yellow frame, no warning badge", () => {
    const card = byClass(showingModels("download").screen, "engines-upgrade")[0];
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
    assert.equal(byClass(first, "engines-node").length, 3);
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
    assert.equal(byClass(l.screen, "engines-node").length, 3);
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
    const l = showingModels("offline-off");
    const line = byClass(l.screen, "engines-online")[0];
    assert.ok(line.textContent.includes("Online lookup is off."));
    assert.ok(line.textContent.includes("Look Online Now"));
  });
});

describe("engines screen: model licenses", () => {
  it("offers Read Model Licenses and words the result with plural forms", () => {
    const l = showingModels("current", { licenses: { recorded: 3, needPerson: 1 } });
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

  it("lists usable models in the Models fold and folds a too-big model into the one closed \"More models\" group", () => {
    // Both lists are declared up front: the state is read and written through one type, so no second cast is needed.
    const state = stateOf("current") as { models: Record<string, unknown>[] };
    const base = state.models[0];
    const model = (tag: string, extra: Record<string, unknown>) => ({ ...base, tag, level: null, word: null, role: "other", inUse: false,
      installed: false, fits: null, brokenPct: null, goodPct: null, actions: [], ...extra });
    // Listed worst first, so the order on screen is the screen's own.
    state.models = [model("big:27b", { role: "too_big", fits: false }), model("unknown:7b", {}),
      model("used:9b", { inUse: true, role: "current", installed: true, fits: true })];
    const l = load("models");
    l.send({ type: "tab", tab: "engines", state, version: 1 });
    assert.deepEqual(l.win.warnings, []);
    assert.deepEqual(group(l, "models")!.rows, ["used:9b", "unknown:7b"]);
    assert.equal(group(l, "models")!.open, true);
    // Owner: "collapse/hide older models unless they are needed to fit the environment"; a model too big
    // for this PC is in the one closed "More models" group (density limit), still reachable, never mixed with the
    // first usable ones.
    assert.deepEqual(group(l, "more")!.rows, ["big:27b"]);
    assert.equal(group(l, "more")!.open, false);
    assert.equal(group(l, "too_big"), null);
    assert.equal(group(l, "other"), null);
    assert.ok(!/Other models/.test(l.screen.textContent));
    // W4: the model list is the point of Setup > Models, so its section starts open there.
    assert.equal(isOpen(l, "models"), true, "the Models section starts open on This PC > Models");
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

  it("the Qwen4 row on an 8 GB card is listed as too big, with its estimate, no Download and Get License Text", () => {
    // The row as the status builder makes it for qwen4:35b-a3b (registry entry of 2026-12-04) on the fixture's 8 GB card.
    const addQwen4 = (checks: Map<CheckKind, CheckResult>) => {
      const cli = (checks.get("engines")!.data as { cli: { models: Record<string, unknown>[] } }).cli;
      const base = cli.models.find((m) => m.tag === "qwen3.6:27b")!;
      cli.models.push({ ...base, tag: "qwen4:35b-a3b", model_id: "qwen4", name: "Qwen4", family: "qwen4", version: "Qwen 4-35B-A3B",
        download_bytes: 37000000000, download_text: "37.0 GB", vram_need_gb: 43.0, vram_source: "estimate",
        commands: { pull: { line: "ollama pull qwen4:35b-a3b", run: ["engines", "pull", "qwen4:35b-a3b", "--format", "jsonl"] },
          remove: { line: "ollama rm qwen4:35b-a3b", run: ["engines", "remove", "qwen4:35b-a3b", "--format", "json"] } },
        license: { name: "Apache-2.0", source_url: "https://huggingface.co/Qwen/Qwen4-35B-A3B/raw/main/LICENSE", verification: "verified" } });
    };
    const l = load("models");
    l.send({ type: "tab", tab: "engines", state: stateOf("download", {}, addQwen4), version: 1 });
    assert.deepEqual(l.win.warnings, []);
    const row = byClass(l.screen, "engines-model").find((r) => r.textContent.includes("Qwen 4-35B-A3B"))!;
    assert.ok(row, "the Qwen4 row is drawn");
    // Too big is said with the estimate; the row offers no download a card this size cannot use.
    assert.ok(row.textContent.includes("43"), row.textContent);
    assert.equal(row.findAll((el) => el.tagName === "button" && el.textContent.startsWith("Download")).length, 0);
    // It is in the closed "More models" group of the Models section, reachable by opening it.
    const group = byClass(l.screen, "kit-group").find((g) => g.getAttribute("data-id") === "more")!;
    assert.ok(group.textContent.includes("Qwen 4-35B-A3B"), "listed in the More models group");
    // Get License Text is in the row's menu, aimed at the plain license file.
    const view = stateOf("download", {}, addQwen4) as { models: { tag: string; role: string; actions: { op: string }[] }[] };
    const q = view.models.find((m) => m.tag === "qwen4:35b-a3b")!;
    assert.equal(q.role, "too_big");
    assert.deepEqual(q.actions.map((a) => a.op), ["license"]);
  });

  /** The larger model's view as the controller builds it from a `llamacpp status` and the model rows. */
  const llama = (extra: Record<string, unknown> = {}, rows: unknown[] = []) => {
    const status = {
      model: "qwen4-35b-a3b@llama.cpp", name: "Qwen4-35B-A3B (llama.cpp)", registry_id: "big", next: "download", fit_reason: null,
      quant: "UD-IQ4_XS", card: { name: "RTX 3070", total_gb: 8.6, free_gb: 7.9 }, ram: { total_gb: 29, free_gb: 20 },
      server: { found: true, build: 12980, min_build: 12973, new_enough: true },
      disk: { kind: "nvme", warning: null, free_gb: 400 }, folder: "F:\\models", folder_source: "ollama",
      quants: [{ quant: "UD-IQ4_XS", download_gb: 32.04, fits: true, n_cpu_moe: 33, ram_need_gb: 21.4, downloaded: false, chosen: true },
        { quant: "UD-IQ1_S", download_gb: 21.27, fits: true, n_cpu_moe: 20, ram_need_gb: 9.6, downloaded: false, chosen: false, small: true },
        { quant: "UD-Q8_K_XL", download_gb: 40, fits: false, n_cpu_moe: 40, ram_need_gb: 40, downloaded: false, chosen: false }],
      ...extra,
    };
    const ctx = { memory: {}, check: () => ({ ok: true, data: { llamacpp: status } }) } as unknown as Parameters<typeof llamaView>[0];
    return llamaView(ctx, rows as Parameters<typeof llamaView>[1])!;
  };
  /** A model row of the fixture, posing as the larger model's Ollama tag. */
  const ollamaRow = () => {
    const rows = (stateOf("download") as { models: { tag: string }[] }).models;
    return { ...rows.find((m) => m.tag === "qwen3.6:27b")!, modelId: "big", license: "Apache-2.0", fits: false, level: null, word: null };
  };
  /** The card's part above Advanced: what a person sees without opening anything. */
  const defaultView = (card: FakeElement) => {
    const advanced = byClass(card, "engines-llama-advanced")[0];
    return {
      text: card.textContent.replace(advanced.textContent, ""),
      buttons: card.findAll((e) => e.tagName === "button").filter((b) => !advanced.findAll((e) => e === b).length).map((b) => b.textContent),
      advanced,
    };
  };

  it("the larger model's card shows the rating of its Ollama row, or says where to get one (owner bug: no ratings on Models)", () => {
    // Bug: the card's way row skipped modelRating, so the main model never showed a rating or the way to get one.
    const rated = { ...ollamaRow(), rating: { value: 9.6, tested: 334, passed: 320, repaired: null, date: "2026-12-20", label: null, scope: "Scope.", notes: [], languages: [] } };
    const state = stateOf("download") as { models: unknown[] };
    // The card's way row is the models list's row of the merged tag, so the rating sits on that row.
    const rateRow = (r: unknown) => (state.models as { tag: string }[]).map((m) => (m.tag === "qwen3.6:27b" ? { ...m, rating: r } : m));
    const withRating = showingModels("download", { llamacpp: llama({}, [rated]), models: rateRow(rated.rating) });
    const way = byClass(byClass(withRating.screen, "engines-llama")[0], "engines-way")[0];
    assert.match(way.textContent, /9\.6\/10/);
    // No rating yet: gray "not tested" plus one plain sentence naming the fix (never a bare warning).
    const bare = showingModels("download", { llamacpp: llama({}, [{ ...ollamaRow(), rating: null }]), models: rateRow(null) });
    const bareWay = byClass(byClass(bare.screen, "engines-llama")[0], "engines-way")[0];
    assert.ok(byClass(bareWay, "bench-rating-head")[0].findAll((e) => e.classList.contains("is-untested")).length === 1);
    assert.match(bareWay.textContent, /Compare/);
  });

  // Owner: "one button plus Advanced".
  it("the larger model's card shows one button and no choices; the way and the size are under a closed Advanced", () => {
    const row = ollamaRow();
    const llamacpp = llama({}, [row]);
    const state = stateOf("download") as { models: unknown[] };
    const l = showingModels("download", { llamacpp, models: state.models });
    const card = byClass(l.screen, "engines-llama")[0];
    const seen = defaultView(card);
    assert.deepEqual(seen.buttons, ["Download Model, 32.0 GB"]);
    assert.ok(seen.text.includes("Not downloaded yet."), seen.text);
    // No jargon without opening Advanced: no program name, file code or way to choose.
    assert.ok(!/llama\.cpp|UD-|IQ\d|Ollama|Split|build \d/.test(seen.text), seen.text);
    assert.equal(seen.advanced.getAttribute("open"), null, "Advanced starts closed");
    // Advanced (W4): the Ollama row of the same model and the sizes in plain words. How the model runs (both ways, the
    // recommendation and the memory it needs) moved to Setup > Engine, "How models run", checked below.
    assert.deepEqual(byClass(seen.advanced, "engines-way").map((w) => w.dataset.way), ["ollama"]);
    assert.deepEqual(byClass(seen.advanced, "engines-size").map((r) => r.findAll((e) => e.tagName === "strong")[0].textContent),
      ["Best quality, 32.0 GB download", "Medium quality, 21.3 GB download", "Lowest quality, 40.0 GB download"]);
    assert.ok(!/UD-|IQ\d/.test(seen.advanced.textContent), "no file codes");
    // Rule R1: Choose Folder… is a button of the folder's row under Folders and disk, beside its path, not here.
    assert.equal(seen.advanced.findAll((e) => e.tagName === "button" && e.textContent === "Choose Folder…").length, 0);
    // The row left the model list: it is drawn only in the card.
    assert.equal(byClass(card, "engines-model").length, 1);
    // The one button sends the download.
    card.findAll((e) => e.tagName === "button" && e.textContent === "Download Model, 32.0 GB")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "llamaDownload", args: null });
    // W4: Setup > Engine's closed "How models run" section holds the two ways (the recommended one first), the memory
    // the split way needs and the PC's memory; the larger model's card and its sizes are not drawn there.
    const e = showing("download", { llamacpp, models: state.models });
    const how = section(e, "how");
    assert.equal(isOpen(e, "how"), false, "How models run starts closed");
    assert.deepEqual(byClass(how, "engines-way").map((w) => w.dataset.way), ["split", "ollama"]);
    assert.equal(how.textContent.split("Recommended for this PC").length - 1, 1);
    assert.ok(how.textContent.includes("This graphics card cannot hold the whole model."));
    assert.equal(byClass(e.screen, "engines-size").length, 0, "the size list is on This PC > Models");
    assert.equal(byClass(e.screen, "engines-model").length, 0, "no model row on This PC > Engine");
    // The pill names its unit: two ways.
    const pill = byClass(byClass(how, "kit-fold-head")[0], "kit-fold-count")[0];
    assert.equal(pill.getAttribute("aria-label"), "2 ways");
  });

  it("the memory warning stands in the default view with the smaller model as its fix", () => {
    const quants = [{ quant: "UD-IQ4_XS", download_gb: 32.04, fits: true, n_cpu_moe: 33, ram_need_gb: 21.4, downloaded: true, chosen: true,
      fits_now: false, need_now_gb: 18.3 },
    { quant: "UD-IQ1_S", download_gb: 21.27, fits: true, n_cpu_moe: 20, ram_need_gb: 9.6, downloaded: false, chosen: false,
      fits_now: true, need_now_gb: 6.2 }];
    const l = showingModels("download", { llamacpp: llama({ next: "ready", quants, ram: { total_gb: 27, free_gb: 6.1 } }) });
    const card = byClass(l.screen, "engines-llama")[0];
    const seen = defaultView(card);
    // It runs anyway (slower): the warning says so instead of reading as a refusal.
    assert.ok(seen.text.includes("full speed with about 18.3 GB of free memory; 6.1 GB is free now, so it runs slower"), seen.text);
    assert.deepEqual(seen.buttons, ["Use Smaller Model, 21.3 GB", "Use This Model"]);
    card.findAll((e) => e.tagName === "button" && e.textContent === "Use Smaller Model, 21.3 GB")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "llamaQuant", args: { quant: "UD-IQ1_S" } });
  });

  it("every warning of the larger model has its fix in the default view and under the closed Models header", () => {
    const fixLine = (l: ReturnType<typeof showing>, words: string) =>
      byClass(l.screen, "engines-closed-fix").find((f) => f.textContent.includes(words))
        || assert.fail(`no closed fix with "${words}": ${byClass(l.screen, "engines-closed-fix").map((f) => f.textContent).join(" | ")}`);
    // A slow drive: Choose Folder… beside it, and Download stays.
    const slow = showingModels("download", { llamacpp: llama({ disk: { kind: "ssd", warning: "not_nvme", free_gb: 400 } }) });
    assert.deepEqual(defaultView(byClass(slow.screen, "engines-llama")[0]).buttons, ["Choose Folder…", "Download Model, 32.0 GB"]);
    assert.ok(fixLine(slow, "not NVMe").textContent.includes("Choose Folder"));
    // No room: Download is left out; Choose Folder… is the way.
    const full = showingModels("download", { llamacpp: llama({ disk: { kind: "nvme", warning: null, free_gb: 1, need_gb: 34, enough: false } }) });
    assert.deepEqual(defaultView(byClass(full.screen, "engines-llama")[0]).buttons, ["Choose Folder…"]);
    // A left-over copy: Remove Old Copy.
    const program = { folder: "F:\\models", target: "F:\\models", found: true, elsewhere: false, error: null, leftover: "C:\\old" };
    const leftover = showingModels("download", { llamacpp: llama({ program }) });
    assert.ok(defaultView(byClass(leftover.screen, "engines-llama")[0]).buttons.includes("Remove Old Copy"));
    assert.ok(fixLine(leftover, "C:\\old").textContent.includes("Remove Old Copy"));
    // Chosen but its files are not found: Stop Using and Choose Folder…, with the download as the next step.
    const lost = showingModels("download", { llamacpp: llama({ in_use: true }) });
    assert.deepEqual(defaultView(byClass(lost.screen, "engines-llama")[0]).buttons,
      ["Stop Using", "Choose Folder…", "Download Model, 32.0 GB"]);
    assert.ok(fixLine(lost, "not found in F:\\models").textContent.includes("Stop Using"));
    // Files used from an older folder than the chosen one: the folder is named once, with both folder buttons.
    const old = "D:\\older";
    const elsewhere = showingModels("download", { llamacpp: llama({ folder: old, folder_source: "setting", files_elsewhere: true }) });
    const card = byClass(elsewhere.screen, "engines-llama")[0];
    assert.equal(card.textContent.split(old).length - 1, 1, "the folder is named once");
    assert.deepEqual(defaultView(card).buttons, ["Choose Folder…", "Use Default Folder", "Download Model, 32.0 GB"]);
    assert.ok(fixLine(elsewhere, "not in the chosen folder").textContent.includes("Choose Folder"));
  });

  it("an open Models header whose larger-model expander is closed keeps the warning's sentence and fix under the header", () => {
    const l = showingModels("download", { llamacpp: llama({ disk: { kind: "ssd", warning: "not_nvme", free_gb: 400 } }) });
    const models = section(l, "models");
    const line = () => byClass(models, "engines-closed-line").find((f) => f.textContent.includes("not NVMe"))!;
    assert.ok(line(), "the line exists");
    // Models starts open on Setup > Models (W4) with the larger model's card open (it opens by itself on a warning): the
    // card has the fix, so the line steps aside.
    assert.ok(isOpen(l, "models"));
    assert.ok(!shown(line()), "card on screen: no second copy under the header");
    // The person closes the larger model's expander: the header's mark must keep a reason and its button in view.
    byClass(byClass(models, "engines-more")[0], "kit-fold-head")[0].click();
    assert.ok(shown(line()), "card hidden: the sentence is under the header");
    assert.ok(line().textContent.includes("Choose Folder"), line().textContent);
    // The count beside the header is a pill named by its unit.
    const pill = byClass(byClass(models, "kit-fold-head")[0], "kit-fold-count")[0];
    assert.ok(pill.classList.contains("kit-pill") && /models?$/.test(pill.getAttribute("aria-label") || ""), pill.getAttribute("aria-label") || "");
  });

  it("a failed llama.cpp step never offers the Ollama way's download as its retry", () => {
    const row = { ...ollamaRow(), fits: true, installed: false, inUse: false };
    const base = llama({}, [row]);
    assert.equal(base.way, "ollama");
    assert.equal(base.main!.op, "download");
    const outcome = { text: "Moving failed.", ok: false, logRef: "ref:x.log", logPath: "x.log" };
    const state = stateOf("download") as { models: unknown[] };
    const l = showingModels("download", { llamacpp: { ...base, outcome, level: "attention" }, models: state.models });
    const line = byClass(l.screen, "engines-closed-fix").find((f) => f.textContent.includes("Moving failed."))!;
    assert.ok(line, "the failure shows under the closed header");
    assert.ok(line.textContent.includes("Open Log") && !line.textContent.includes("Download"), line.textContent);
  });

  it("a warning of the Ollama row stands in the default view on the split way, with its Download", () => {
    const row = { ...ollamaRow(), fits: false, installed: false, inUse: true, level: "attention",
      fix: { op: "download", label: "engines.action.download_row", args: { tag: "qwen3.6:27b" } } };
    const llamacpp = llama({}, [row]);
    assert.equal(llamacpp.way, "split");
    const state = stateOf("download") as { models: unknown[] };
    const l = showingModels("download", { llamacpp, models: state.models });
    const seen = defaultView(byClass(l.screen, "engines-llama")[0]);
    assert.ok(seen.text.includes("whole-model version is the default model, but it is not downloaded yet"), seen.text);
    assert.deepEqual(seen.buttons, ["Download", "Download Model, 32.0 GB"]);
    byClass(l.screen, "engines-llama")[0].findAll((e) => e.tagName === "button" && e.textContent === "Download")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(),
      { type: "op", tab: "engines", op: "download", args: { tag: "qwen3.6:27b", card: "llamacppOllama" } });
  });

  // Ollama refused a download as too old: the refused download's own card says so and holds the fix.
  const tooOld = (anchor: string, extra: Record<string, unknown>) => ({ anchor, tag: "qwen3.5:9b", version: "Qwen 3.5, 9B",
    line: "Ollama is too old for this model: model requires ollama version 0.40.21 or newer.", state: "update",
    help: null, params: { version: "Qwen 3.5, 9B" }, update: null, url: null, again: null, ...extra });

  it("a download refused as too old offers Update Ollama in the upgrade card it was clicked in", () => {
    const update = { op: "ollama", args: { step: "update", card: "upgrade" }, label: "engines.action.update_ollama", params: { latest: "0.40.21" }, gate: "download" };
    const l = showingModels("download", { tooOld: tooOld("upgrade", { help: "engines.too_old.update", params: { version: "Qwen 3.5, 9B", latest: "0.40.21" }, update }) });
    const card = byClass(l.screen, "engines-upgrade")[0];
    const block = byClass(card, "engines-too-old")[0];
    assert.ok(block.textContent.includes("Qwen 3.5, 9B was not downloaded"), block.textContent);
    // Ollama's own words once, then the lookup's result with its fix (style guide 7.11).
    assert.ok(block.textContent.includes("requires ollama version 0.40.21"));
    assert.ok(block.textContent.includes("Ollama 0.40.21 is out. Update it, then download Qwen 3.5, 9B again."));
    // The block sits above the card's run slot, so the Update question and its run bar open under it.
    assert.equal(byClass(card, "run-slot").length, 1);
    const button = block.findAll((el) => el.tagName === "button" && el.textContent.includes("Update Ollama to 0.40.21"))[0];
    button.click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "ollama", args: { step: "update", card: "upgrade" } });
    // No second primary button anywhere on the tab, and no box inside the card (one container, one signal).
    assert.ok(primaries(l.screen).length <= 1);
    assert.equal(byClass(block, "kit-card").length, 0);
  });

  it("with no button that can help, the card says what to do and where; no answer offers Look Again", () => {
    const manual = showingModels("not-installed", { tooOld: tooOld("table", { state: "manual", help: "engines.too_old.manual",
      params: { version: "Qwen 3.5, 9B", latest: "0.40.21" }, url: "https://ollama.com/download" }) });
    const block = byClass(manual.screen, "engines-too-old")[0];
    assert.ok(block.textContent.includes("this PC has no command that updates it"), block.textContent);
    assert.equal(block.findAll((el) => el.tagName === "a" && el.getAttribute("href") === "https://ollama.com/download").length, 1);
    // A table row's refusal opens the closed Models section, so its fix is in view.
    assert.ok(isOpen(manual, "models"));
    const failed = showingModels("not-installed", { tooOld: tooOld("table", { state: "failed", help: "engines.too_old.failed",
      again: { op: "tooOldLook", args: { card: "table" }, label: "engines.action.look_again", gate: "online" } }) });
    const again = byClass(failed.screen, "engines-too-old")[0].findAll((el) => el.tagName === "button" && el.textContent.includes("Look Again"))[0];
    again.click();
    assert.deepEqual(failed.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "tooOldLook", args: { card: "table" } });
  });

  it("inside a Model step already framed as a warning, the block adds no second marker", () => {
    // The Model step as it is when its model is missing: a framed problem.
    const flow = (stateOf("download").flow as { id: string }[]).map((n) => (n.id === "models" ? { ...n, level: "problem" } : n));
    const l = showing("download", { flow, tooOld: tooOld("models", { state: "current", help: "engines.too_old.current",
      url: "https://ollama.com/download" }) });
    const block = byClass(l.screen, "engines-too-old")[0];
    assert.equal(byClass(block, "codicon-warning").length, 0);
    // The upgrade card's frame is neutral, so there the block carries the one warning marker.
    const offer = showingModels("download", { tooOld: tooOld("upgrade", { state: "checking", help: "engines.too_old.checking" }) });
    assert.equal(byClass(byClass(offer.screen, "engines-too-old")[0], "codicon-warning").length, 1);
  });

  it("while the lookup runs the card says the fix in words; its progress is the run bar in the slot", () => {
    const l = showingModels("download", { tooOld: tooOld("upgrade", { state: "checking", help: "engines.too_old.checking" }) });
    const block = byClass(l.screen, "engines-too-old")[0];
    assert.equal(block.findAll((el) => el.tagName === "button").length, 0);
    assert.ok(block.textContent.includes("Update Ollama, then download Qwen 3.5, 9B again."), block.textContent);
  });
});

describe("engines screen: every warning has its fix in the same card", () => {
  it("a low disk alone does not mark the setup chart: its fix lives under Folders and disk", () => {
    // Fix under test: the chart's border and badge followed the tab status, so a low disk made the chart
    // yellow although none of its cards had a control for it.
    const base = stateOf("current") as { machine: Record<string, unknown> };
    const l = showing("current", { status: "attention", machine: { ...base.machine, freeText: "7.4 GB", storePath: "F:\Ollama", storeSource: "server", lowDisk: true },
      folderRows: folderRows({ warning: "engines.folderrow.low" }, "attention") });
    const flow = byClass(l.screen, "engines-part-flow")[0];
    assert.equal(flow.classList.contains("level-attention"), false, "the chart carries no warning frame");
    // The disk warning still shows, with its fix (Change Folder) in the same row.
    const row = byClass(l.screen, "engines-folder-row")[0];
    assert.ok(row.textContent.includes("Little space is left"));
    assert.equal(row.findAll((e) => e.tagName === "button" && e.textContent === "Change Folder").length, 1);
  });

  it("a model row with a warning badge has its button on the row", () => {
    const l = showingModels("not-installed");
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
    const l = showingModels("current", { online: { state: "failed", at: null, line: "x", lookNow: { op: "recheck", label: "engines.action.look_online", gate: "online" } } });
    // W4: About the model list moved to Setup > Models with its lookup; the section is closed and keeps the fix under its header.
    const part = section(l, "about");
    assert.equal(isOpen(l, "about"), false);
    assert.equal(fixes(l, "about")[0].textContent, "Look Online Now");
    const buttons = part.findAll((el) => el.tagName === "button" && el.textContent === "Look Online Now");
    assert.equal(buttons.length, 2, "one under the closed header, one inside");
    fixes(l, "about")[0].click();
    assert.equal(l.posted.filter((m) => m.type === "op").pop()?.op, "recheck");
    assert.equal(isOpen(l, "about"), true);
  });

  it("an old model list is plain information: no warning color class, header not marked", () => {
    const base = stateOf("current") as { machine: Record<string, unknown> };
    const l = showingModels("current", { machine: { ...base.machine, listDate: "2026-01-01", listStale: true, listAge: 300 } });
    assert.equal(byClass(l.screen, "engines-stale").length, 0);
    assert.ok(l.screen.textContent.includes("Model list is 300 days old"));
  });
});

describe("engines screen: model folder", () => {
  /** A fixture state with the model drive's folder and low flag set. */
  function withDisk(low: boolean) {
    const base = stateOf("current") as { machine: Record<string, unknown> };
    return showing("current", { machine: { ...base.machine, freeText: "7.4 GB", storePath: "F:\Ollama", storeSource: "server", lowDisk: low },
      folderRows: folderRows(low ? { warning: "engines.folderrow.low" } : {}, low ? "attention" : "ok") });
  }

  it("shows the full path once, with its size, the drive's free space and Change Folder on the same row", () => {
    const l = withDisk(false);
    const row = byClass(l.screen, "engines-folder-row")[0];
    assert.ok(row.textContent.includes("F:\\Ollama"));
    assert.ok(row.textContent.includes("120.0 GB used") && row.textContent.includes("7.4 GB free on F:"));
    // The path is not repeated by the machine line (it said "7.4 GB free in F:\Ollama" before the rows).
    assert.equal(l.screen.textContent.split("F:\\Ollama").length - 1, 1);
    const change = row.findAll((el) => el.tagName === "button" && el.textContent === "Change Folder");
    assert.equal(change.length, 1);
    // One click acts: the host gets the op for this folder, with no confirm step in between.
    change[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "folderChange", args: { id: "ollama_models" } });
    // Use Default Folder is on the same row.
    assert.equal(row.findAll((el) => el.tagName === "button" && el.textContent === "Use Default Folder").length, 1);
  });

  it("a low disk raises attention on the row and carries its fix, Change Folder, in that row", () => {
    const l = withDisk(true);
    const row = byClass(l.screen, "engines-folder-row")[0];
    assert.ok(row.textContent.includes("Little space is left"));
    assert.equal(row.findAll((el) => el.tagName === "button" && el.textContent === "Change Folder").length, 1);
    // The framed card carries the warning frame; the Models list does not repeat it.
    assert.ok(byClass(l.screen, "engines-disk-folder")[0].classList.contains("level-attention"));
    const modelsGroup = l.screen.findAll((el) => el.dataset && el.dataset.group === "models")[0];
    assert.ok(!modelsGroup || !modelsGroup.classList.contains("level-attention"), "the Models header is not a second marker");
    // Closed, the section keeps the fix under its header and its button brings the rows into view.
    assert.equal(fixes(l, "folders")[0].textContent, "Show Folders");
  });

  it("a finished change is said on the row with Undo beside it; a refusal says what to do", () => {
    const done = showing("current", { folderRows: folderRows({ outcome: { text: "Ollama's model folder is now G:\\Models.", ok: true, logRef: null },
      undo: { op: "folderUndo", label: "engines.folderrow.undo" } }) });
    const row = byClass(done.screen, "engines-folder-row")[0];
    assert.ok(row.textContent.includes("model folder is now G:"));
    const undo = row.findAll((el) => el.tagName === "button" && el.textContent === "Undo");
    assert.equal(undo.length, 1);
    undo[0].click();
    assert.deepEqual(done.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "folderUndo", args: null });
    const failed = showing("current", { folderRows: folderRows({ outcome: { text: "The model folder was not changed: press Change Folder again.", ok: false, logRef: null } }) });
    assert.equal(byClass(failed.screen, "engines-blobs-outcome")[0].getAttribute("role"), "alert");
  });

  it("a missing folder is plain text with what to do, and a folder's buttons give way to its status while a step runs", () => {
    const l = showing("current", { folderRows: folderRows({ exists: false, size: null, free: "7.4 GB", missing: "engines.folderrow.missing_ollama_models", busy: true }) });
    const row = byClass(l.screen, "engines-folder-row")[0];
    assert.ok(row.textContent.includes("This folder does not exist yet."));
    assert.ok(row.textContent.includes("Working..."));
    assert.equal(row.findAll((el) => el.tagName === "button").length, 0);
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
    assert.ok(l.screen.textContent.includes("Start it from its app or with ollama serve, then press Check Again."));
    assert.equal(l.screen.findAll((el) => el.tagName === "button" && el.textContent === "Check Again").length >= 1, true);
  });

  it("a failed project check is explained on the Files card itself, with Open Log and Check Again, and names no other tab", () => {
    const line = "Project texts took longer than 10 minutes and was stopped. It runs again by itself in 5 minutes.";
    const l = showing("current", {}, (checks) => {
      checks.set("project", { kind: "project", at: new Date(NOW).toISOString(), ok: false, data: null, lastGood: null,
        error: { line, log: "D:\\reports\\project.log" } } as CheckResult);
    });
    const card = l.screen.findAll((el) => el.dataset && el.dataset.id === "files")[0];
    assert.ok(card, "the Files card is drawn");
    assert.ok(card.textContent.includes(line), "the check's own sentence is on the card");
    assert.ok(card.findAll((el) => el.tagName === "button" && el.textContent === "Open Log").length >= 1, "Open Log is on the card");
    assert.ok(!/Translate tab/.test(l.screen.textContent), "no sentence points at another tab");
  });

  it("a failed online lookup keeps the section closed with Look Online Now under its header", () => {
    const l = showingModels("current", { online: { state: "failed", at: null, line: "x", lookNow: { op: "recheck", label: "engines.action.look_online", gate: "online" } } });
    assert.equal(isOpen(l, "about"), false);
    assert.equal(fixes(l, "about")[0].textContent, "Look Online Now");
    // The Engine screen no longer carries that warning: its Folders section has no such line (the lookup is Models').
    assert.equal(fixes(showing("current", { online: { state: "failed", at: null, line: "x", lookNow: { op: "recheck", label: "engines.action.look_online", gate: "online" } } }), "folders").length, 0);
  });

  it("the Free up disk space section says its title and intro once, not again inside its card", () => {
    const blobs = { scan: { op: "blobsScan", label: "engines.blobs.scan" }, busy: null, outcome: { text: "The scan did not finish.", ok: false, logRef: null },
      result: null, ask: null, use: null, level: "attention", summary: { state: "unscanned", size: null } };
    const l = showing("current", { blobs });
    const text = l.screen.textContent;
    assert.equal(text.split("Free up disk space").length - 1, 1);
    // The intro is read from the string file, so rewording it never breaks the test.
    assert.equal(aboutTexts(l.screen).split(strings()["engines.blobs.intro"]).length - 1, 1, "behind the heading's (i)");
    assert.ok(!text.includes(strings()["engines.blobs.intro"]));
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
    // Nothing in the closed sections can run without Python either: they are hidden.
    assert.equal(section(l, "folders").hidden, true);
  });

  // W10 (UX redesign 3.9): the tool-files card had no button; Python's card had Get Python only.
  it("the tool-files card offers Choose Tool Folder…; Python's card offers Get Python and Check Again", () => {
    const l = showing("current");
    const block = (reason: string, version: number) => l.send({ type: "tab", tab: "engines", version,
      state: { ...(stateOf("current") as Record<string, unknown>), status: "unavailable", flow: [], unavailable: { reason, minimum: "3.11", level: "problem" } } });
    block("no_tool", 3);
    const choose = l.screen.findAll((el) => el.tagName === "button" && el.textContent === "Choose Tool Folder…");
    assert.equal(choose.length, 1);
    choose[0].click();
    assert.deepEqual(l.posted.pop(), { type: "command", command: "saropaTranslate.chooseRepoFolder" });
    block("no_python", 4);
    assert.equal(l.screen.findAll((el) => el.tagName === "a" && el.textContent === "Get Python").length, 1);
    l.screen.findAll((el) => el.tagName === "button" && el.textContent === "Check Again")[0].click();
    assert.deepEqual(l.posted.pop(), { type: "refresh" });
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

describe("engines screen: warnings on the Engine tab keep their fix in view", () => {
  /** The engines list's one group. */
  const enginesGroup = (l: ReturnType<typeof showing>) => byClass(l.screen, "kit-group").find((el) => el.getAttribute("data-id") === "engines")!;

  it("a service that needs a key keeps Add or Replace Key under the closed section, and the click shows its field", () => {
    const l = showing("current");
    assert.equal(isOpen(l, "online"), false, "nothing opens by itself on a warning");
    const button = fixes(l, "online")[0];
    assert.equal(button.textContent, "Add or Replace Key");
    button.click();
    assert.equal(isOpen(l, "online"), true);
    // Exactly the row that needs the key has its field shown.
    assert.equal(byClass(enginesGroup(l), "engines-key-input").filter(shown).length, 1);
    assert.equal(fixes(l, "online").length, 0);
  });

  it("a section the person opens stays open over a redraw", () => {
    const l = showing("current");
    byClass(section(l, "online"), "kit-fold-head")[0].click();
    l.send({ type: "tab", tab: "engines", state: stateOf("current"), version: 2 });
    assert.equal(isOpen(l, "online"), true);
  });

  it("a service row says its key state once: the badge names it, the sentence says what to do", () => {
    const l = showing("current");
    const text = enginesGroup(l).textContent;
    assert.ok(text.includes("Add a service key to use this service."));
    assert.equal(text.includes("No service key stored."), false);
  });
});

describe("engines screen: Folders and disk", () => {
  /** A blobs view model with the given summary and scan state (the fields the section reads, plus the card's). */
  const blobsWith = (summary: { state: string; size: string | null; age?: unknown; old?: boolean }, extra: Record<string, unknown> = {}) => ({
    scan: { op: "blobsScan", label: "engines.blobs.scan" }, busy: null, outcome: null, result: null, ask: null, use: null, level: "ok", summary, ...extra });
  /** The closed header's note. */
  const note = (l: ReturnType<typeof load>) => byClass(section(l, "folders"), "kit-fold-note")[0].textContent;
  const card = (l: ReturnType<typeof load>) => byClass(l.screen, "engines-blobs")[0];

  it("is the last section of More, closed, and holds the model folder, program, cleanup and model list parts", () => {
    const l = showing("current", { blobs: blobsWith({ state: "unscanned", size: null }), folderRows: folderRows() });
    const tab = byClass(l.screen, "engines-tab")[0];
    const more = tab.children[tab.children.length - 1] as FakeElement;
    assert.ok(more.classList.contains("kit-more") && !more.hasAttribute("open"), "More is last and closed");
    const parts = (more.children[more.children.length - 1] as FakeElement).children;
    assert.ok((parts[parts.length - 1] as FakeElement).className.includes("engines-section-folders"));
    assert.equal(isOpen(l, "folders"), false);
    // W4: the model list's background (licenses, list date, online lookup) moved to Setup > Models, "About the model list".
    for (const name of ["folderRows", "program", "blobs"]) {
      assert.equal(byClass(section(l, "folders"), "engines-part-" + name).length, 1, name);
    }
    for (const name of ["licenses", "list", "online"]) {
      assert.equal(byClass(section(l, "folders"), "engines-part-" + name).length, 0, name + " is not on Engine");
      assert.equal(byClass(section(showingModels("current"), "about"), "engines-part-" + name).length, 1, name + " is on Models");
    }
    // The old row at the top is gone: the cleanup is said in one place.
    assert.equal(byClass(l.screen, "engines-disk-row").length, 0);
  });

  it("the closed header says the unused-files summary, never as a warning", () => {
    const l = showing("current", { blobs: blobsWith({ state: "some", size: "9.3 GB" }) });
    assert.equal(note(l), "9.3 GB of unused Ollama files can be freed.");
    assert.equal(fixes(l, "folders").length, 0);
    assert.equal(note(showing("current", { blobs: blobsWith({ state: "none", size: null }) })), "Nothing to free up.");
    assert.equal(note(showing("current", { blobs: blobsWith({ state: "some", size: null }) })), "Unused Ollama files can be freed.");
    assert.equal(note(showing("current", { blobs: blobsWith({ state: "unscanned", size: null }, { busy: "scanning" }) })), strings()["engines.blobs.scanning"]);
  });

  it("the card says the age of a held scan once, with its plural forms, and nothing while scanning", () => {
    const aged = (unit: string, count: number, extra: Record<string, unknown> = {}) =>
      card(showing("current", { blobs: blobsWith({ state: "none", size: null, age: { unit, count }, old: true }, extra) })).textContent;
    assert.equal(aged("day", 3).split("Checked 3 days ago.").length, 2);
    assert.ok(aged("day", 1).includes("Checked 1 day ago."));
    // Under a minute old is the header's own "just now": the card says no time.
    assert.ok(!aged("now", 0).includes("Checked"));
    assert.ok(aged("hour", 5).includes("Checked 5 hours ago."));
    assert.equal(aged("day", 9, { busy: "scanning" }).includes("Checked 9"), false);
  });

  it("a restored scan says once, neutral, what Delete or Move will do; a scan of this session says nothing", () => {
    // The note is about a change button, so the result needs one.
    const result = { unused: null, blocked: null, partial: null, stores: [], models: [], cut: false, actions: [{ op: "blobsKeep", label: "engines.blobs.keep" }] };
    const words = strings()["engines.blobs.restored"];
    const count = (restored: boolean) => {
      const l = showing("current", { blobs: blobsWith({ state: "none", size: null, age: { unit: "day", count: 3 }, old: false }, { result, restored }) });
      return { n: card(l).findAll((el) => el.textContent === words).length,
        marked: card(l).findAll((el) => el.textContent === words && el.className.includes("warning")).length };
    };
    assert.deepEqual(count(true), { n: 1, marked: 0 });
    assert.deepEqual(count(false), { n: 0, marked: 0 });
  });

  it("a failed scan keeps its fix under the closed header; the button opens the section and scans again", () => {
    const l = showing("current", { blobs: blobsWith({ state: "unscanned", size: null }, { level: "attention", outcome: { text: "The scan did not finish.", ok: false, logRef: null } }) });
    assert.equal(isOpen(l, "folders"), false, "nothing opens by itself on a warning");
    const [button] = fixes(l, "folders");
    assert.equal(button.textContent, "Find Unused Ollama Files");
    button.click();
    assert.equal(l.posted.filter((m) => m.type === "op").pop()?.op, "blobsScan");
    assert.equal(isOpen(l, "folders"), true);
    assert.equal(fixes(l, "folders").length, 0, "open: the card's own button is the one fix");
  });

  it("another screen's request to show the model folders opens the section at the cleanup list", () => {
    const l = showing("current", { blobs: blobsWith({ state: "unscanned", size: null }), showFolders: 1 });
    assert.equal(isOpen(l, "folders"), true);
    const heading = byClass(l.screen, "engines-section-title").find((h) => h.textContent === "Free up disk space")!;
    assert.equal(l.win.document.activeElement, heading);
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

describe("engines screen: Ollama logs and downloads", () => {
  /** A logs-and-downloads view model (enginesData.ts) with the given overrides. */
  const dataWith = (extra: Record<string, unknown> = {}) => ({ folder: "C:\\Local\\Ollama", exists: true, total: "505 MB", logs: "504 MB",
    downloads: "0 B", files: [{ path: "C:\\Local\\Ollama\\server-1.log", size: "249 MB", inUse: false }], linkedTo: null, busy: null,
    clean: { label: "engines.data.clean", params: { size: "504 MB" }, op: "dataClean" }, bigLog: null, copies: [],
    move: { label: "engines.data.move", token: "tok-move" }, undo: null, unfinished: null, missing: null, readError: null, outcome: null,
    level: "ok", ...extra });
  const card = (l: ReturnType<typeof load>) => byClass(l.screen, "engines-part-ollamaData")[0];
  const labels = (n: FakeElement) => n.findAll((el) => el.tagName === "button").map((b) => b.textContent.trim());

  it("sits under Folders and disk with the sizes, each file, Clean Up and the move, unmarked", () => {
    const l = showing("current", { ollamaData: dataWith() });
    assert.equal(byClass(section(l, "folders"), "engines-part-ollamaData").length, 1);
    const c = card(l);
    for (const text of ["505 MB", "504 MB", "server-1.log", "249 MB"]) {
      assert.ok(c.textContent.includes(text), text);
    }
    assert.deepEqual(labels(c), ["Clean Up 504 MB", "Move Ollama Logs and Downloads"]);
    assert.equal(c.findAll((el) => el.classList.contains("codicon-warning")).length, 0);
  });

  it("Clean Up asks through its op; a moved folder names where the files are", () => {
    const l = showing("current", { ollamaData: dataWith({ linkedTo: "D:\\OllamaData", move: null, undo: { label: "engines.data.undo", token: "tok-undo" } }) });
    const c = card(l);
    assert.ok(c.textContent.includes("D:\\OllamaData"));
    assert.ok(labels(c).includes("Undo Move"));
    c.findAll((el) => el.tagName === "button" && el.textContent === "Clean Up 504 MB")[0].click();
    assert.equal(l.posted.filter((m) => m.type === "op").pop()?.op, "dataClean");
  });

  it("an unfinished move shows its warning with Finish Recovery, also under the closed header", () => {
    const l = showing("current", { ollamaData: dataWith({ level: "attention", clean: null, move: null,
      unfinished: { button: { label: "engines.data.recover", token: "tok-recover" } } }) });
    assert.deepEqual(labels(card(l)), ["Finish Recovery"]);
    assert.deepEqual(fixes(l, "folders").map((b) => b.textContent), ["Finish Recovery"]);
  });

  it("a missing destination with no backup says what to do", () => {
    const l = showing("current", { ollamaData: dataWith({ level: "attention", move: null, missing: { target: "E:\\Gone", button: null } }) });
    assert.ok(card(l).textContent.includes("Reconnect that drive"));
  });
});

describe("engines screen: the sign-in card", () => {
  it("shows the last sign-in start on a 12-hour clock, with Start Ollama as the kit's token button", () => {
    const signin = { level: "attention", line: "engines.signin.on", command: "pythonw", runs: "ollama serve", others: [], unread: [],
      last: { line: "engines.signin.last.no_answer", time: new Date(2026, 10, 30, 15, 5, 0).toISOString(), seconds: 120 },
      buttons: [{ op: "startOllama", args: null, label: "engines.signin.start", token: "tok-signin" }], note: null };
    const { screen } = showing("stopped", { signin });
    assert.ok(/Last sign-in start \(.*3:05.PM\): Ollama did not answer within 120 seconds\. Press Start Ollama\./.test(screen.textContent), screen.textContent);
    // One in the card, one under the closed section's header (shown only while it is closed).
    const tokens = (root: FakeElement) => root.findAll((el) => el.tagName === "button" && el.dataset.token === "tok-signin").length;
    assert.equal(tokens(byClass(screen, "engines-part-signin")[0]), 1);
    assert.equal(tokens(byClass(screen, "engines-closed-fix").find((el) => el.textContent.includes("Ollama starts when you sign in"))!), 1);
  });
});

describe("engines screen: the Model checks section", () => {
  const card = (over: Record<string, unknown> = {}) => ({ tag: "qwen3.5:9b", version: "Qwen 3.5, 9B", level: "attention",
    headline: "Qwen 3.5, 9B is too slow partly on the CPU (3 tokens a second).", ran: { time: "2:03 PM", elapsed: "1 min 20 s" },
    lines: [{ level: "ok", label: "Memory fit", value: "Needs 6.1 GB; 7.0 GB can be used", detail: null, fix: null },
      { level: "attention", label: "Partly on the CPU", value: "Too slow: 3 tokens a second", detail: null, fix: "Pick a smaller model." }],
    next: "Pick a smaller model.", waiting: [], logRef: null, unchecked: false,
    button: { op: "checkModel", args: { tag: "qwen3.5:9b" }, label: "engines.checks.check_model" }, ...over });

  it("draws the verdict, each check, the time on a 12-hour clock and one Check This Model button", () => {
    const { screen } = showingModels("current", { checks: { level: "attention", cards: [card()] } });
    const part = byClass(screen, "engines-part-checks")[0];
    const text = part.textContent;
    assert.ok(text.includes("too slow partly on the CPU"), text);
    assert.ok(text.includes("2:03 PM") && text.includes("1 min 20 s"), text);
    assert.ok(text.includes("Memory fit") && text.includes("Needs 6.1 GB"), text);
    assert.equal(part.findAll((el) => el.tagName === "button" && el.textContent === "Check This Model").length, 1);
  });

  it("says the fix once: the closing sentence is not repeated under its line", () => {
    const { screen } = showingModels("current", { checks: { level: "attention", cards: [card()] } });
    const text = byClass(screen, "engines-part-checks")[0].textContent;
    assert.equal(text.split("Pick a smaller model.").length - 1, 1, text);
  });

  it("a model with no result yet says when checks run, in neutral words, with the button", () => {
    const { screen } = showingModels("current", { checks: { level: "neutral", cards: [card({ unchecked: true, level: "neutral", headline: null,
      ran: null, lines: [], next: null })] } });
    const part = byClass(screen, "engines-part-checks")[0];
    assert.ok(part.textContent.includes("Not checked yet"), part.textContent);
    assert.equal(part.findAll((el) => el.tagName === "button" && el.textContent === "Check This Model").length, 1);
  });
});

describe("engines screen: walk fixes", () => {
  const button = (root: FakeElement, label: string) => root.findAll((el) => el.tagName === "button" && el.textContent === label);

  it("Show in Review names the Review tab", () => {
    const l = showingModels("current", { followUps: { goBack: null, remove: [], oldTexts: 3 } });
    button(l.screen, "Show in Review")[0].click();
    assert.deepEqual(l.posted.pop(), { type: "command", command: "saropaTranslate.openScreen", args: "review" });
  });

  it("with no folder open the headline's one primary is Open Folder", () => {
    const l = showing("current", {}, (checks) => {
      const prereq = checks.get("prereq")!;
      checks.set("prereq", { ...prereq, data: { ...(prereq as { data: object }).data, state: "no_folder" } } as CheckResult);
    });
    assert.deepEqual(primaries(l.screen).map((b) => b.textContent), ["Open Folder"]);
    assert.equal(button(l.screen, "Open Folder").length, 1, "drawn in the headline only");
    primaries(l.screen)[0].click();
    assert.equal(l.posted.pop()?.command, "vscode.openFolder");
    assert.equal(primaries(l.screen)[0].getAttribute("aria-busy"), null);
  });

  it("a failed check with no earlier result claims none, and offers Try Again", () => {
    const l = showing("current", { status: "failed", flow: [], primary: null, error: { line: "x", log: null, lastGoodAt: null } });
    assert.equal(l.screen.textContent.includes("The last good result is below"), false);
    button(l.screen, "Try Again")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "engines", op: "recheckCard", args: { kind: "engines" } });
  });

  it("an empty service key says to paste it first and sends nothing", () => {
    const l = showing("current");
    const store = button(l.screen, "Store Service Key")[0];
    const before = l.posted.length;
    store.click();
    assert.equal(l.posted.length, before);
    assert.equal(store.getAttribute("aria-busy"), null);
    assert.ok(l.screen.findAll((el) => el.classList.contains("engines-key-empty") && !el.hidden).length === 1);
  });

  it("a pinned model's fix is plain text with the restart step and copies the variable name", () => {
    const pinned = { id: "pin", label: "Pinned model", about: "About it", name: "SAROPA_QWEN_MODEL", model: null, fix: "Remove SAROPA_QWEN_MODEL." };
    const l = showing("current", { settings: { fixed: null, pinned, keysFromEnv: null, thinkOff: null, stepDown: null, offload: null, models: {} } });
    const banner = byClass(l.screen, "engines-setting-banner")[0];
    assert.equal(byClass(banner, "engines-command-text").length, 0);
    assert.ok(banner.textContent.includes("Then restart VS Code."));
    // The fake window has no clipboard: the name is then shown as a selectable line.
    button(banner, "Copy Variable Name")[0].click();
    assert.equal(byClass(banner, "engines-command-text")[0].textContent, "SAROPA_QWEN_MODEL");
  });

  it("a refused program folder offers one button for choosing another", () => {
    const program = { folder: "C:/Ollama", busy: null, choose: { op: "programChoose", label: "engines.program.choose" }, unfinished: null,
      check: { target: "D:/x", ok: false, text: "No.", fixes: [{ op: "programChoose", label: "engines.program.choose_other" }] },
      move: null, outcome: null, level: "attention" };
    const l = showing("current", { program });
    assert.equal(button(l.screen, "Choose New Folder…").length, 0);
    assert.ok(button(l.screen, "Choose Another Folder…").length >= 1);
  });
});

describe("engines screen: llama.cpp status card", () => {
  /** The card as the controller builds it from a status. */
  const card = (extra: Record<string, unknown> = {}) => {
    const st = { model: "m@llama.cpp", name: "M (llama.cpp)", next: "ready", fit_reason: null, quant: "Q", in_use: true,
      card: { name: "RTX", total_gb: 8, free_gb: 7 }, ram: { total_gb: 29, free_gb: 20 },
      server: { found: true, build: 13023, min_build: 12973, new_enough: true },
      program: { folder: "C:\\tools\\llama", target: "C:\\tools\\llama", found: true, elsewhere: false, error: null, leftover: null },
      disk: { kind: "nvme", warning: null, free_gb: 400 }, quants: [], ...extra };
    return llamaStatusCard({ memory: {}, check: () => ({ ok: true, data: { llamacpp: st } }) } as unknown as Parameters<typeof llamaStatusCard>[0]);
  };
  const drawn = (l: ReturnType<typeof load>) => byClass(l.screen, "engines-llamastatus")[0];
  const buttons = (n: FakeElement) => n.findAll((e) => e.tagName === "button").map((b) => b.textContent);

  it("green: four plain facts with the build against the minimum, no button, green frame", () => {
    const l = showing("download", { llamaStatus: card() });
    const n = drawn(l);
    assert.ok(n.textContent.includes("Build 13023 (needs 12973 or newer)."), n.textContent);
    assert.ok(n.textContent.includes("Starts.") && n.textContent.includes("C:\\tools\\llama"));
    assert.deepEqual(buttons(n), []);
    assert.ok(n.classList.contains("level-ok"));
  });

  it("not installed (model in use): red, Set Up llama.cpp in the same card", () => {
    const l = showing("download", { llamaStatus: card({ program: { folder: "C:\\tools\\llama", target: "C:\\tools\\llama", found: false, elsewhere: false, error: null, leftover: null },
      server: { found: false, build: null, min_build: 12973, new_enough: false } }) });
    const n = drawn(l);
    assert.ok(n.classList.contains("level-problem"));
    assert.deepEqual(buttons(n), ["Set Up llama.cpp"]);
  });

  it("old build: yellow with both numbers and Update llama.cpp; the click posts the card's name", () => {
    const l = showing("download", { llamaStatus: card({ server: { found: true, build: 12969, min_build: 12973, new_enough: false } }) });
    const n = drawn(l);
    assert.ok(n.classList.contains("level-attention"));
    assert.ok(n.textContent.includes("Build 12969 is older than the 12973"));
    n.findAll((e) => e.tagName === "button" && e.textContent === "Update llama.cpp")[0].click();
    const op = l.posted.filter((m) => m.type === "op").pop() as { op?: string; args?: { card?: string } } | undefined;
    assert.equal(op?.op, "llamaInstall");
    assert.equal(op?.args?.card, "llamaStatus");
  });

  it("cannot start: red with Set Up Again", () => {
    const l = showing("download", { llamaStatus: card({ server: { found: true, build: null, min_build: 12973, new_enough: false } }) });
    assert.deepEqual(buttons(drawn(l)), ["Set Up Again"]);
    assert.ok(drawn(l).textContent.includes("Could not start"));
  });

  it("not needed: neutral (no frame, no badge) with Set Up offered", () => {
    const l = showing("download", { llamaStatus: card({ in_use: false, next: "no_fit", program: { folder: "C:\\tools\\llama", target: "C:\\tools\\llama", found: false, elsewhere: false, error: null, leftover: null } }) });
    const n = drawn(l);
    assert.ok(!n.classList.contains("kit-framed") || !/level-/.test(n.getAttribute("class") || ""));
    assert.ok(n.textContent.includes("Not needed"));
    assert.deepEqual(buttons(n), ["Set Up llama.cpp"]);
  });

  // Review fix: a locked card (a step running) dropped every fix button, so the warning stood with no fix (style guide 7.11).
  it("a card whose step is running keeps its fix button, disabled, with the reason beside it", () => {
    const busy = { ...card({ server: { found: true, build: 12969, min_build: 12973, new_enough: false } })!, busy: true };
    const l = showing("download", { llamaStatus: busy });
    const n = drawn(l);
    const fix = n.findAll((e) => e.tagName === "button" && e.textContent === "Update llama.cpp")[0];
    assert.ok(fix, "the warning lost its fix while locked");
    assert.equal(fix.disabled, true);
    assert.ok(n.textContent.includes("A step is running; this button works again when it ends."));
  });

  it("a second fact that shares the first fact's fix points at it instead of standing with none", () => {
    const st = card({ server: { found: true, build: null, min_build: 12973, new_enough: false },
      program: { folder: "C:\\tools\\llama", target: "C:\\tools\\llama", found: true, elsewhere: false, error: null, leftover: null } })!;
    const twin = { ...st, facts: st.facts.map((f) => ({ ...f, level: "problem", fixes: [{ op: "llamaInstall", label: "engines.llamastatus.setup_again" }] })) };
    const n = drawn(showing("download", { llamaStatus: twin }));
    assert.equal(n.findAll((e) => e.tagName === "button" && e.textContent === "Set Up Again").length, 1);
    if (twin.facts.length > 1) { assert.ok(n.textContent.includes("The fix is Set Up Again."), n.textContent); }
  });

  it("no gigabyte figure from the host is formatted with a bare toFixed (a missing one drew nothing and threw)", () => {
    for (const file of ["engines.js", "benchmark.js"]) {
      const text = fs.readFileSync(path.join(DASHBOARD, "js", "screens", "tabs", file), "utf8");
      const bare = text.split("\n").filter((line) => /[A-Za-z]Gb\.toFixed\(/.test(line));
      assert.deepEqual(bare, [], file);
      assert.match(text, /function gb\(value\)/);
    }
  });

  it("first read: a checking badge and one plain line, no buttons", () => {
    const none = { memory: {}, check: () => null } as unknown as Parameters<typeof llamaStatusCard>[0];
    const l = showing("download", { llamaStatus: llamaStatusCard(none) });
    assert.ok(drawn(l).textContent.includes("Checking"));
    assert.deepEqual(buttons(drawn(l)), []);
  });
});

describe("engines screen: the rating n/10 of a model row", () => {
  const SCOPE = "The score measures that placeholders, plural forms and structure survive, not how natural the wording is.";
  const RATING = { value: 9.6, tested: 334, passed: 320, repaired: null, date: "2026-12-20", label: "Check rating", scope: SCOPE,
    notes: [], languages: [
      { locale: "de", value: 9.8, tested: 167, passed: 164, repaired: null, notes: ["German: placeholders lost in 3 of 167 strings."] },
      { locale: "he", value: null, tested: 30, passed: 20, repaired: null, notes: ["Hebrew: not tested. At least 40 strings are needed and 30 were checked."] }] };

  /** The Models variant drawn with two models: one measured and one never rated. */
  function rows() {
    const state = stateOf("current") as { models: Record<string, unknown>[] };
    const base = state.models[0];
    const model = (tag: string, extra: Record<string, unknown>) => ({ ...base, tag, version: tag, level: null, word: null, role: "other", inUse: false,
      installed: true, fits: true, brokenPct: null, goodPct: null, actions: [], fix: null, fixText: null, ...extra });
    state.models = [model("rated:9b", { rating: RATING }), model("plain:9b", { rating: null })];
    const l = load("models");
    l.send({ type: "tab", tab: "engines", state, version: 1 });
    const row = (tag: string) => byClass(l.screen, "engines-model").find((r) => r.textContent.includes(tag))!;
    return { l, row };
  }

  it("shows n/10 with the (i) sentence, and per-language ratings and sentences in a fold of the same row", () => {
    const { row } = rows();
    const r = row("rated:9b");
    assert.match(r.textContent, /Broken output check/);
    // One line per language, each fact once; no overall figure beside them.
    assert.match(r.textContent, /German9\.8\/10 \(164 of 167 texts\)/);
    const info = byClass(r, "bench-info")[0];
    assert.equal(info.getAttribute("title"), SCOPE);
    const fold = byClass(r, "kit-fold").find((e) => e.dataset.fold === "engines.rating:rated:9b")!;
    assert.equal(byClass(fold, "kit-fold-count")[0].getAttribute("title"), "2 details");
    assert.match(fold.textContent, /German: placeholders lost in 3 of 167 strings\./);
    // A language under the minimum is gray "not tested", never 0.
    assert.ok(byClass(r, "is-untested").some((n) => n.textContent === "not tested"));
  });

  it("a model with no rating shows gray not tested, says how to get one, and has its button; no warning icon", () => {
    const { l, row } = rows();
    const r = row("plain:9b");
    assert.ok(byClass(r, "bench-rating-head")[0].findAll((e) => e.classList.contains("is-untested") && e.textContent === "not tested").length === 1);
    assert.match(r.textContent, /Compare models to get a rating\./);
    const open = r.findAll((e) => e.tagName === "button" && e.textContent === "Open Models");
    assert.equal(open.length, 1);
    open[0].click();
    assert.deepEqual(l.posted[l.posted.length - 1], { type: "switchTab", tab: "benchmark" });
    // Neutral information: nothing in the rating part is a warning.
    assert.equal(byClass(byClass(r, "bench-rating")[0], "level-attention").length, 0);
    // The (i) of a model with no rating still says one sentence.
    assert.match(String(byClass(r, "bench-info")[0].getAttribute("title")), /No rating yet/);
  });
});
