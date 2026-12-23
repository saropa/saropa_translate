/*
 * Setup > Engine, UI density limit (docs/analysis/ui_density_audit.md, budget): one main button, about six visible
 * controls in the default state and about six more when one section is opened to its first level. The owner's rule is
 * that nothing is removed: every item that left the first level must still sit inside a labelled expander. This file
 * counts the visible controls, and finds each moved item inside the expander that is named for it.
 *
 * A control counts when it is a button, link, input, select, text area or section header (summary) that no hidden
 * element and no closed section hides. The two list headers the stylesheet hides (the engines list and the main
 * models group repeat their section's title) are left out the way the stylesheet leaves them out.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult } from "../../src/checks/types";
import { controller } from "../../src/screens/tabs/engines";
import { TabContext } from "../../src/screens/tab";
import { blueButtons, FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";
import { llamaView } from "../../src/screens/tabs/enginesLlamacpp";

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
 * screens.html's scripts in a fake window, initialized for the Setup screen on the Engine tab. W4: "models" registers the
 * model tools' drawing (engines.js create("models"), mounted by Setup > Models) for the tab instead, to test what moved there.
 */
function load(variant: "engine" | "models" = "engine", hooks: Record<string, PropertyDescriptor> = {}) {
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
    type Impl = Record<string, (...args: unknown[]) => unknown>;
    const impl = (win.SaropaEnginesTab as { create(v: string): Impl }).create("models");
    // The Models screen hosts this view and hands it the row's Compare tick; without one the view takes itself
    // to be on another page and adds an "Open Compare Models" button per unrated model, which Models never shows.
    // The ticks themselves are the Models screen's controls, so none is drawn here.
    const host = (ctx: unknown) => Object.create(ctx as object, { compareTick: { value: () => null }, ...hooks });
    (win.SaropaScreen as { register(tab: string, impl: unknown): void }).register("engines", Object.assign({}, impl, {
      mount: (node: unknown, ctx: unknown) => impl.mount(node, host(ctx)),
      update: (state: unknown, ctx: unknown) => impl.update(state, host(ctx)),
      frame: (frame: unknown, ctx: unknown) => impl.frame?.(frame, host(ctx)),
    }));
  }
  const send = (msg: Record<string, unknown>) => { win.emit("message", JSON.parse(JSON.stringify(msg))); win.advance(20); };
  send({ type: "init", section: "setup", tabs: [{ id: "engines", label: "Engines", count: null }, { id: "settings", label: "Settings", count: null }],
    active: "engines", frame: { project: { name: "my_app", folder: "D:\\src\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] },
    dev: false, features: {}, strings: strings() });
  return { win, screen, posted, send };
}


const byClass = (root: FakeElement, name: string) => root.findAll((el) => el.classList.contains(name));
const TAGS = new Set(["button", "a", "input", "select", "textarea", "summary"]);

/** True for the list headers engines.css hides because the section's own header says the same title. */
function cssHidden(el: FakeElement): boolean {
  for (let at: FakeElement | null = el; at; at = at.parentNode as FakeElement | null) {
    if (!at.classList.contains("kit-group-head")) { continue; }
    // The engines list's one group, and the models list's main group, repeat their section's title.
    const group = at.parentNode as FakeElement | null;
    for (let up: FakeElement | null = group; up; up = up.parentNode as FakeElement | null) {
      if (up.classList.contains("engines-part-engines-list")) { return true; }
      if (up.classList.contains("engines-part-models-list") && group && group.getAttribute("data-id") === "models") { return true; }
    }
  }
  return false;
}

/** The controls a person sees under root: not inside a hidden element, nor in the body of a closed section. */
function visibleControls(root: FakeElement): FakeElement[] {
  return root.findAll((el) => {
    if (!TAGS.has(el.tagName) || el.hidden || cssHidden(el)) { return false; }
    let child: FakeElement = el;
    for (let at: FakeElement | null = el.parentNode as FakeElement | null; at; child = at, at = at.parentNode as FakeElement | null) {
      if (at.hidden) { return false; }
      // A closed section shows its header only; a collapsed list group keeps its rows out of the page.
      if (at.tagName === "details" && !at.hasAttribute("open") && child.tagName !== "summary") { return false; }
    }
    return true;
  });
}

/** A screen showing a state, with the tab's own element to count in (the frame's header buttons are not the tab's). */
/** The folder rows the extension sends (enginesFolders.ts): the model folder with its buttons beside the path. */
const folderRows = (over: Record<string, unknown> = {}, level = "ok") => ({ level, rows: [{ id: "ollama_models", label: "engines.folderrow.ollama_models",
  path: "F:\\Ollama", exists: true, size: "120.0 GB", free: "7.4 GB", drive: "F:", missing: null, warning: null, note: null,
  buttons: [{ op: "folderChange", label: "engines.folder.change", args: { id: "ollama_models" } },
    { op: "folderDefault", label: "engines.folderrow.use_default", args: { id: "ollama_models" } }],
  outcome: null, undo: null, busy: false, ...over }] });

function draw(state: Record<string, unknown>, variant: "engine" | "models" = "engine") {
  const l = load(variant);
  l.send({ type: "tab", tab: "engines", state, version: 1 });
  assert.deepEqual(l.win.warnings, []);
  return { ...l, tab: byClass(l.screen, "engines-tab")[0] };
}

/** The speed test's view as the extension sends it (the shape benchmark.screen.test.ts uses). */
const speedSection = (over: Record<string, unknown> = {}) => ({ state: "ready", translation: true, logRef: null, view: {
  lists: { slots: { values: ["1", "2", "4"], chosen: ["1", "2", "4"] }, batches: { values: ["1", "4"], chosen: ["1", "4"] } },
  languages: { values: ["de", "fr"], chosen: "de" },
  picks: { size: { values: ["small", "full"], chosen: "small" }, repeats: { values: ["1", "3"], chosen: "1" } },
  ready: true, note: null, result: { name: "n", error: null, errorLog: null, errorRef: null, sheets: false, sheetRef: null, reportRef: "r",
    locale: "de", strings: 40, started: "2026-12-02T13:00:00", complete: true, best: "slots1-batch4",
    rows: [1, 4].map((b) => ({ setting: `slots1-batch${b}`, slots: 1, batch: b, strings: 40, strings_per_min: 100 * b, speedup: b, parked: 0, hard: 0,
      changed: 2, compared: 39, transient: 0, judged: 0, wrong: null })) }, ...over } });

/** A busy PC: ten models (installed, some older), six online services, the larger model, per-model settings, a speed result. */
function rich() {
  const state = stateOf("current") as Record<string, any>;
  const base = state.models[0];
  const more = ["a:1b", "b:2b", "c:3b", "d:4b", "e:5b", "f:6b"].map((tag, i) => ({ ...base, tag, version: "Model " + tag, level: null, word: null,
    role: i % 2 ? "older" : "other", inUse: false, installed: true, fits: true, actions: [], license: null }));
  state.models = state.models.concat(more);
  const e0 = state.engines[0];
  state.engines = state.engines.concat(["x", "y", "z", "w"].map((n) => ({ ...e0, id: "key:" + n, name: "Service " + n })));
  // No row warns and no follow-up is pending: the healthy default state.
  state.engines.forEach((e: Record<string, unknown>) => { e.level = "ok"; });
  state.followUps = null;
  state.models.forEach((m: Record<string, unknown>) => { m.level = null; m.word = null; });
  state.settings = { fixed: null, pinned: null, keysFromEnv: null, thinkOff: null, stepDown: null,
    offload: { id: "offload", label: "Use main memory", about: "Lets a model use main memory." },
    models: Object.fromEntries(state.models.map((m: { tag: string }) => [m.tag, { offload: false, outcome: null }])) };
  state.speed = speedSection();
  return state;
}

/** Open every closed section and list group until none is left (the moved items must be reachable by clicks alone). */
function openAll(screen: FakeElement) {
  for (let round = 0; round < 6; round++) {
    const closed = screen.findAll((e) => e.tagName === "details" && !e.hasAttribute("open"));
    const groups = byClass(screen, "kit-group-toggle").filter((e) => e.getAttribute("aria-expanded") === "false");
    if (!closed.length && !groups.length) { return; }
    closed.forEach((d) => { d.findAll((e) => e.tagName === "summary")[0].click(); });
    groups.forEach((g) => g.click());
  }
}

/** The labels of the expanders around a node, innermost first: section headers and list group headers. */
function expanders(node: FakeElement): string[] {
  const out: string[] = [];
  for (let at = node.parentNode as FakeElement | null; at; at = at.parentNode as FakeElement | null) {
    if (at.tagName === "details") { out.push(at.findAll((e) => e.tagName === "summary")[0].textContent); }
    if (at.classList.contains("kit-group")) { out.push(byClass(at, "kit-group-head")[0].textContent); }
  }
  return out;
}

describe("engines density: the default state", () => {
  it("a healthy engine shows the main button and the section headers, six controls at most", () => {
    const d = draw(rich());
    const controls = visibleControls(d.tab);
    assert.ok(controls.length <= 6, controls.map((c) => c.tagName + ":" + c.textContent).join(" | "));
    // One main button, and nothing else in the default state is a button but the section headers.
    assert.equal(blueButtons(d.tab).length, 1);
    // W4: the Model step always offers Open Models (the model tools moved to Setup > Models), a gray button beside the one blue one.
    assert.deepEqual(controls.filter((c) => c.tagName !== "summary").map((c) => c.textContent).sort(), ["Open Models", "Open Translate"]);
  });

  it("each section stays closed by default, also while setup is unfinished (steps carry their own fixes)", () => {
    for (const name of ["stopped", "outdated", "download"]) {
      const d = draw(stateOf(name));
      for (const section of ["how", "backup", "online", "folders"]) {
        const sec = byClass(d.screen, "engines-section-" + section)[0];
        assert.ok(!sec || !sec.findAll((e) => e.tagName === "details")[0].hasAttribute("open"), name + " " + section);
      }
      // Headline button plus its step's own fix buttons, then the section headers and the closed warning fixes.
      // The warning fixes shown under a closed header are the card's required fix (style guide 7.11), not density.
      const inClosedFix = (c: FakeElement) => { for (let at: FakeElement | null = c; at; at = at.parentNode as FakeElement | null) { if (at.classList.contains("engines-closed-fix")) { return true; } } return false; };
      assert.ok(visibleControls(d.tab).filter((c) => c.tagName !== "summary" && !inClosedFix(c)).length <= 6, name);
    }
  });
});

describe("engines density: each section opened to its first level", () => {
  // Setup > Engine's sections, and (W4) the model tools' sections on Setup > Models, where the model list starts open.
  const SECTIONS: [string, "engine" | "models"][] = [["online", "engine"], ["folders", "engine"], ["models", "models"], ["speed", "models"]];
  for (const [name, variant] of SECTIONS) {
    it(name + " shows six controls at most, header included", () => {
      const d = draw(rich(), variant);
      const sec = byClass(d.screen, "engines-section-" + name)[0];
      assert.ok(sec && !sec.hidden, name + " is drawn");
      // A section that starts open stays as it is; the others are opened by their header.
      if (!sec.findAll((e) => e.tagName === "details")[0].hasAttribute("open")) { sec.findAll((e) => e.tagName === "summary")[0].click(); }
      const controls = visibleControls(sec);
      assert.ok(controls.length <= 6, name + ": " + controls.map((c) => c.tagName + ":" + c.textContent).join(" | "));
    });
  }

  it("the speed test body shows the two buttons and the two expanders, not its five choices or its table", () => {
    const d = draw(rich(), "models");
    const sec = byClass(d.screen, "engines-section-speed")[0];
    sec.findAll((e) => e.tagName === "summary")[0].click();
    const labels = visibleControls(sec).map((c) => c.textContent);
    assert.ok(labels.some((x) => x.startsWith("Timing choices")), labels.join(" | "));
    assert.ok(labels.some((x) => x.startsWith("Result details and rating sheets")), labels.join(" | "));
    assert.equal(visibleControls(sec).filter((c) => c.tagName === "select" || c.tagName === "input").length, 0);
  });
});

describe("engines density: every moved item is still in an expander named for it", () => {
  /** The screen of the busy PC with every section and expander open, so the moved items are in the page. */
  function opened(variant: "engine" | "models" = "engine") {
    const state = rich();
    state.llamacpp = llamaView({ memory: {}, check: () => ({ ok: true, data: { llamacpp: {
      model: "qwen4-35b-a3b@llama.cpp", name: "Qwen4-35B-A3B (llama.cpp)", registry_id: "big", next: "download", fit_reason: null,
      quant: "UD-IQ4_XS", card: { name: "RTX 3070", total_gb: 8.6, free_gb: 7.9 }, ram: { total_gb: 29, free_gb: 20 },
      server: { found: true, build: 12980, min_build: 12973, new_enough: true },
      disk: { kind: "nvme", warning: null, free_gb: 400 }, folder: "F:\\models", folder_source: "ollama",
      quants: [{ quant: "UD-IQ4_XS", download_gb: 32.04, fits: true, n_cpu_moe: 33, ram_need_gb: 21.4, downloaded: false, chosen: true }] } } }) } as unknown as Parameters<typeof llamaView>[0], []);
    const d = draw(state, variant);
    openAll(d.screen);
    return d;
  }

  it("models past the first two are in More models, with the older and too-big ones", () => {
    const d = opened("models");
    const row = (tag: string) => byClass(d.screen, "engines-model").find((r) => r.textContent.includes("Model " + tag));
    for (const tag of ["a:1b", "b:2b", "c:3b", "d:4b", "e:5b", "f:6b"]) {
      assert.ok(row(tag), tag + " is still drawn");
    }
    // Two rows stay in the first level; the rest are in the closed group.
    const inGroup = byClass(d.screen, "engines-model").filter((r) => expanders(r).includes("More models" + " " + "") || expanders(r).some((x) => x.startsWith("More models")));
    assert.ok(inGroup.length >= 6, String(inGroup.length));
    // An older model names itself now that the "Older models" group title is gone.
    assert.ok(row("b:2b")!.textContent.includes("older model"));
  });

  it("each model's backup models and memory are in the Backup models and memory expander", () => {
    const d = opened();
    const blocks = byClass(d.screen, "engines-model-settings-block");
    assert.ok(blocks.length >= 6, String(blocks.length));
    for (const b of blocks) { assert.ok(expanders(b).some((x) => x.startsWith("Backup models and memory")), expanders(b).join(" | ")); }
    // The switch is no longer inside a model row.
    for (const r of byClass(d.screen, "engines-model")) { assert.equal(byClass(r, "set-switch").length, 0); }
  });

  it("the larger model's card is in its own expander named for the model", () => {
    const d = opened("models");
    const card = byClass(d.screen, "engines-llama")[0];
    assert.ok(card, "the larger model's card is drawn");
    assert.ok(expanders(card).some((x) => x.startsWith("Larger model: Qwen4-35B-A3B")), expanders(card).join(" | "));
  });

  it("services past the first two are in the More online services and choices expander", () => {
    const d = opened();
    for (const n of ["x", "y", "z", "w"]) {
      const r = byClass(d.screen, "engines-engine").find((e) => e.textContent.includes("Service " + n));
      assert.ok(r, "Service " + n);
      assert.ok(expanders(r!).some((x) => x.startsWith("More online services")), expanders(r!).join(" | "));
    }
  });

  it("the speed test's choices and result details are in their own expanders", () => {
    const d = opened("models");
    const choices = byClass(d.screen, "bench-set")[0];
    assert.ok(expanders(choices).some((x) => x.startsWith("Timing choices")), expanders(choices).join(" | "));
    assert.equal(byClass(d.screen, "bench-select").length, 3);
    const table = byClass(d.screen, "bench-table-box")[0];
    assert.ok(expanders(table).some((x) => x.startsWith("Result details and rating sheets")));
    const tools = byClass(d.screen, "bench-tools")[0];
    assert.ok(expanders(tools).some((x) => x.startsWith("Result details and rating sheets")));
    assert.ok(tools.findAll((e) => e.tagName === "button").length >= 2);
  });

  it("folders and disk keeps each folder's row with its buttons beside the path, with the rest in labelled expanders", () => {
    const state = rich();
    state.folderRows = folderRows();
    const d = draw(state);
    openAll(d.screen);
    const folders = byClass(d.screen, "engines-section-folders")[0];
    const change = folders.findAll((e) => e.tagName === "button" && e.textContent === "Change Folder");
    assert.equal(change.length, 1);
    // Rule R1: the button stands in the same row as the full path it changes.
    const row = byClass(folders, "engines-folder-row")[0];
    assert.ok(row.textContent.includes("F:\\Ollama") && row.findAll((e) => e === change[0]).length === 1);
    const labels = byClass(folders, "engines-more").map((m) => m.findAll((e) => e.tagName === "summary")[0].textContent);
    // W4: About the model list moved to Setup > Models; the Ollama program and the cleanup stay here.
    for (const want of ["Unused model files", "Ollama program and its logs"]) {
      assert.ok(labels.some((x) => x.startsWith(want)), want + " in " + labels.join(" | "));
    }
    assert.ok(!labels.some((x) => x.startsWith("About the model list")), "About the model list is not on Engine");
  });
});

describe("engines density: a warning inside an expander opens it, so its fix is in view", () => {
  it("a model row with a warning stays in the first list, never behind More models", () => {
    const state = rich();
    // The last row warns with a Download fix: it must not be pushed behind More models.
    const last = state.models[state.models.length - 1] as Record<string, unknown>;
    last.level = "attention"; last.word = "engines.action.download_row"; last.fix = { op: "pull", label: "engines.action.download_row", args: { tag: last.tag } };
    const d = draw(state, "models");
    const first = byClass(d.screen, "kit-group").find((g) => g.getAttribute("data-id") === "models")!;
    assert.ok(byClass(first, "engines-model").some((r) => r.textContent.includes("Model f:6b")));
  });

  it("the larger model's expander starts open while its card holds a warning, and closed when it does not", () => {
    const status = (server: Record<string, unknown>, next = "download") => {
      const view = llamaView({ memory: {}, check: () => ({ ok: true, data: { llamacpp: {
      model: "qwen4-35b-a3b@llama.cpp", name: "Qwen4-35B-A3B (llama.cpp)", registry_id: "big", next, fit_reason: null,
      quant: "UD-IQ4_XS", card: { name: "RTX 3070", total_gb: 8.6, free_gb: 7.9 }, ram: { total_gb: 29, free_gb: 20 }, server,
      disk: { kind: "nvme", warning: null, free_gb: 400 }, folder: "F:\\models", folder_source: "ollama",
      quants: [{ quant: "UD-IQ4_XS", download_gb: 32.04, fits: true, n_cpu_moe: 33, ram_need_gb: 21.4, downloaded: false, chosen: true }] } } }) } as unknown as Parameters<typeof llamaView>[0], []);
      // A fitting quant always gives a card; a null here is the failure under test, not a value to judge.
      assert.ok(view, "the llama.cpp card is drawn");
      return view;
    };
    const expander = (state: Record<string, unknown>) => {
      // The Models section starts open on Setup > Models (W4); only the expander inside it is judged.
      const d = draw(state, "models");
      return byClass(d.screen, "engines-more").find((m) => m.findAll((e) => e.tagName === "summary")[0].textContent.startsWith("Larger model"))!;
    };
    // status() returns null when it has no card to draw; both states below always draw one, so the
    // non-null assertions only tell the compiler what the next asserts already prove.
    const fine = status({ found: true, build: 12980, min_build: 12973, new_enough: true })!;
    assert.equal(fine.warnings.length, 0);
    const calm = rich(); calm.llamacpp = fine;
    assert.equal(expander(calm).hasAttribute("open"), false);
    const broken = status({ found: true, build: null, min_build: 12973, new_enough: false }, "install")!;
    // A too-old program is a warning of the card; its fix button must be on screen without a click.
    const warn = rich(); warn.llamacpp = broken;
    assert.ok(broken.warnings.length > 0, "the too-old program is a warning");
    {
      assert.equal(expander(warn).hasAttribute("open"), true);
      assert.ok(visibleControls(expander(warn)).some((c) => c.tagName === "button"), "the fix is visible");
    }
  });
});

describe("an unrated model on Setup > Models", () => {
  it("that is not downloaded says to download it first, with Download, never to tick Compare", () => {
    const state = stateOf("download") as { models: Record<string, unknown>[] };
    state.models = [{ ...state.models[0], installed: false, rating: null, fix: null, level: null, inUse: true,
      actions: [{ op: "download", args: { tag: state.models[0].tag }, label: "engines.action.download_row" }] }];
    // compareKey answers null: the row has no Compare tick.
    const s = load("models", { compareKey: { value: () => null } });
    s.send({ type: "tab", tab: "engines", state, version: 1 });
    assert.doesNotMatch(s.screen.textContent, /Tick Compare on this row/);
    assert.match(s.screen.textContent, /Download this model first, then compare it\./);
    assert.ok(s.screen.findAll((e) => e.tagName === "button" && e.textContent === "Download").length >= 1);
  });
});
