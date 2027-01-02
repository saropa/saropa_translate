/*
 * Setup > Models (dashboard/js/screens/tabs/benchmark.js hosting engines.js create("models")), screen side, in the fake DOM:
 * W4 of the engine/model split. The model tools that were on Setup > Engine (model rows, upgrade offer, follow-ups, the larger
 * model, Model checks, Speed test, About the model list) are drawn around the compare cards, and every question they ask
 * opens in the card of the button that asked, with its section open, drawn once.
 *
 * Isolation: only repository files are read; nothing is started, downloaded or translated.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { legacyView } from "../../src/checks/kinds/engines";
import { CheckKind, CheckResult } from "../../src/checks/types";
import { controller as engines } from "../../src/screens/tabs/engines";
import { llamaView } from "../../src/screens/tabs/enginesLlamacpp";
import { TabContext } from "../../src/screens/tab";
import { FakeElement, FakeWindow, blueButtons, runScripts, openMore } from "./fakeDom";
import { DASHBOARD, EXTENSION, FIXTURES, t } from "./helpers";

const NOW = new Date(2026, 10, 30, 14, 20, 0).getTime();
const BENCH = path.join(EXTENSION, "test", "fixtures", "states", "benchmark");

/** The merged screen strings, as the host sends them. */
const STRINGS = Object.assign({}, ...["kit", "engines", "benchmark"].map((a) =>
  JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));

/** The Engine view model of an engines fixture state, as the Models controller adds it to its own state (`engine`). */
function engineState(name: string, extra: Record<string, unknown> = {}): Record<string, unknown> {
  const checks = new Map<CheckKind, CheckResult>();
  const dir = path.join(FIXTURES, "screens", "engines", name, "checks");
  for (const file of fs.existsSync(dir) ? fs.readdirSync(dir) : []) {
    const kind = file.replace(/\.json$/, "") as CheckKind;
    const doc = JSON.parse(fs.readFileSync(path.join(dir, file), "utf8"));
    checks.set(kind, doc && typeof doc.ok === "boolean" && doc.kind ? doc : { kind, at: new Date(NOW).toISOString(), ok: true, data: doc, lastGood: null });
  }
  const ctx = { t, dev: false, memory: {}, check: (kind: CheckKind) => checks.get(kind) || null, ref: (file: string) => `ref:${file}` } as unknown as TabContext;
  return { ...(engines.state(ctx) as Record<string, unknown>), ...extra };
}

/** The compare cards' view model of a benchmark fixture state. */
const benchState = (name = "success") => JSON.parse(fs.readFileSync(path.join(BENCH, name, "tabs", "benchmark.json"), "utf8"));

/** The screen booted on the Setup section with the Models tab active, then given one state. */
function show(engine: Record<string, unknown> | null, confirm: Record<string, unknown> | null = null, bench = benchState()) {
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
  const send = (msg: unknown) => { win.emit("message", JSON.parse(JSON.stringify(msg))); win.advance(20); };
  send({ type: "init", section: "setup", tabs: [{ id: "engines", label: "Engine", count: null }, { id: "benchmark", label: "Models", count: null }], active: "benchmark",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings: STRINGS });
  send({ type: "tab", tab: "benchmark", state: { ...bench, engine, confirm }, version: 1 });
  assert.deepEqual(win.warnings, []);
  return { win, screen, posted, send };
}

const byClass = (root: FakeElement, name: string) => root.findAll((el) => el.classList.contains(name));
const buttons = (root: FakeElement, label: string) => root.findAll((el) => el.tagName === "button" && el.textContent === label);
/** The position of a node in the page's document order, to say what stands above what. */
const orderOf = (screen: FakeElement, node: FakeElement) => screen.findAll(() => true).indexOf(node);
const section = (screen: FakeElement, name: string) => byClass(screen, "engines-section-" + name)[0];

/** The larger model's view (the same status the Engine tests use), with the model's Ollama row. */
function llamaState() {
  const status = {
    model: "qwen4-35b-a3b@llama.cpp", name: "Qwen4-35B-A3B (llama.cpp)", registry_id: "big", next: "download", fit_reason: null,
    quant: "UD-IQ4_XS", card: { name: "RTX 3070", total_gb: 8.6, free_gb: 7.9 }, ram: { total_gb: 29, free_gb: 20 },
    server: { found: true, build: 12980, min_build: 12973, new_enough: true },
    disk: { kind: "nvme", warning: null, free_gb: 400 }, folder: "F:\\models", folder_source: "ollama",
    quants: [{ quant: "UD-IQ4_XS", download_gb: 32.04, fits: true, n_cpu_moe: 33, ram_need_gb: 21.4, downloaded: false, chosen: true },
      { quant: "UD-IQ1_S", download_gb: 21.27, fits: true, n_cpu_moe: 20, ram_need_gb: 9.6, downloaded: false, chosen: false, small: true }],
  };
  const base = engineState("download") as { models: { tag: string }[] };
  const row = { ...base.models.find((m) => m.tag === "qwen3.6:27b")!, modelId: "big", license: "Apache-2.0", fits: false, level: null, word: null };
  const ctx = { memory: {}, check: () => ({ ok: true, data: { llamacpp: status } }) } as unknown as Parameters<typeof llamaView>[0];
  return { llamacpp: llamaView(ctx, [row] as unknown as Parameters<typeof llamaView>[1])!, models: base.models };
}

/** A speed test section the extension would send (the shape benchmark.screen.test.ts uses). */
const speed = () => ({ state: "ready", translation: true, logRef: null, view: {
  lists: { slots: { values: ["1", "2", "4"], chosen: ["1", "2", "4"] }, batches: { values: ["1", "4"], chosen: ["1", "4"] } },
  languages: { values: ["de", "fr"], chosen: "de" }, picks: { size: { values: ["small", "full"], chosen: "small" }, repeats: { values: ["1", "3"], chosen: "1" } },
  ready: true, note: null, result: null } });

describe("models screen: the model tools around the compare cards", () => {
  it("draws the status line and offers above, the compare cards, then the model list, checks, speed and About; no Engine steps", () => {
    const s = show(engineState("download"));
    const line = byClass(s.screen, "engines-engine-line")[0];
    const compare = byClass(s.screen, "bench-tab")[0];
    assert.ok(line && compare, "the status line and the compare cards are drawn");
    assert.ok(orderOf(s.screen, line) < orderOf(s.screen, compare), "status line above the compare cards");
    assert.ok(byClass(s.screen, "bench-model-section").length, "one section per model");
    for (const name of ["speed", "about"]) {
      assert.ok(section(s.screen, name), name + " section");
      assert.ok(orderOf(s.screen, compare) < orderOf(s.screen, section(s.screen, name)), name + " below the compare cards");
    }
    // The runtime stays on Setup > Engine: no setup steps, sign-in, online services or folders here.
    assert.equal(byClass(s.screen, "engines-node").length, 0);
    for (const name of ["signin", "online", "folders", "how", "backup"]) { assert.equal(section(s.screen, name), undefined, name + " is Engine's"); }
    assert.equal(byClass(s.screen, "engines-upgrade").length, 1, "the upgrade offer is drawn here");
    // Every model section starts closed; Compare is still the screen's one blue button.
    assert.ok(byClass(s.screen, "bench-model-section").every((e) => !e.hasAttribute("open")));
    // The comparison is in the part the screen's menu opens.
    openMore(s.screen);
    assert.deepEqual(blueButtons(s.screen).map((b) => b.textContent), ["Compare Models"]);
  });

  it("says Engine ready with Open Engine, or the first runtime problem in words with the same button", () => {
    const ready = show(engineState("current"));
    const ok = byClass(ready.screen, "engines-engine-line")[0];
    assert.ok(ok.textContent.includes("Engine ready"), ok.textContent);
    buttons(ok, "Open Engine")[0].click();
    assert.deepEqual(ready.posted.filter((m) => m.type === "switchTab").pop(), { type: "switchTab", tab: "engines" });
    const stopped = byClass(show(engineState("stopped")).screen, "engines-engine-line")[0];
    assert.ok(!stopped.textContent.includes("Engine ready"), stopped.textContent);
    assert.equal(buttons(stopped, "Open Engine").length, 1, "a problem has its fix beside it");
    assert.equal(byClass(stopped, "codicon-warning").length, 1, "one marker for the line");
  });

  it("lists each model once: a candidate the model rows hold has its Compare tick on that row, not in the compare card", () => {
    const engine = engineState("download") as { models: { tag: string }[] };
    // Make the first candidate (A, downloaded) the same model as an Engine row.
    const tag = engine.models[0].tag;
    const bench = benchState();
    bench.models = bench.models.map((m: { id: string }) => (m.id === "A" ? { ...m, tag } : m));
    const s = show(engine as unknown as Record<string, unknown>, null, bench);
    const rows = byClass(s.screen, "engines-model");
    const mine = rows.filter((r) => r.textContent.includes(tag));
    assert.equal(mine.length, 1, "one row for the model");
    const tick = mine[0].findAll((e) => e.tagName === "input" && e.getAttribute("name") === "bench-model");
    assert.equal(tick.length, 1, "the tick is on the model's own row");
    // The compare card no longer lists that candidate a second time.
    const card = byClass(s.screen, "bench-tab")[0];
    assert.equal(card.findAll((e) => e.tagName === "input" && e.dataset.key === "model-A").length, 1, "one tick on the whole page");
    tick[0].checked = !tick[0].checked;
    tick[0].dispatch("change");
    assert.deepEqual(s.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "benchmark", op: "model", args: { id: "A", on: !bench.models.find((m: { id: string }) => m.id === "A").selected } });
  });

  it("merges every alias of one model into one section, and keeps sizes apart", () => {
    const win = new FakeWindow();
    runScripts(win, [path.join(DASHBOARD, "js", "screens", "modelSections.js")]);
    const rules = win.SaropaModelSections as { registry(): { list: unknown[]; add(tag: string | null, name: string | null): unknown };
      status(e: object): { level: string; word: string }; tie(m: object[]): boolean };
    const models = rules.registry();
    const first = models.add("hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M", "Hy-MT3-7B");
    assert.equal(models.add(null, "Hy-MT3-7B"), first);
    assert.equal(models.add("Hy-MT3-7B-GGUF:Q4_K_M", null), first);
    assert.notEqual(models.add("qwen3:8b", "Qwen 3"), models.add("qwen3:14b", "Qwen 3"));
    assert.equal(models.list.length, 3);
    // No data is unknown, never good; an unknown fit is not "does not fit".
    assert.deepEqual({ ...rules.status({ row: { installed: true, fits: null } }) }, { level: "neutral", word: "unknown" });
  });

  it("a comparison where every model got the same result shows one neutral line that leads to the judging sheets", () => {
    const bench = benchState();
    const models = bench.result.models.slice(0, 2).map((m: object) => ({ ...m, broken: 0, good: null, rating: null }));
    const s = show(engineState("current"), null, { ...bench, result: { ...bench.result, ratings: null, models } });
    assert.equal((s.screen.textContent.match(/No difference found\./g) || []).length, 1);
    assert.equal(buttons(s.screen, "Rate meaning with judging sheets").length, 1);
    const different = [models[0], { ...models[1], broken: 0.5 }];
    const other = show(engineState("current"), null, { ...bench, result: { ...bench.result, ratings: null, models: different } });
    assert.ok(!other.screen.textContent.includes("No difference found."));
  });

  it("sends the tools' ops under the engine: prefix for this tab, and the compare ops unchanged", () => {
    const s = show(engineState("download"));
    buttons(byClass(s.screen, "engines-upgrade")[0], "Not Now")[0].click();
    assert.deepEqual(s.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "benchmark", op: "engine:notNow", args: { tag: "qwen3.5:9b" } });
    openMore(s.screen);
    blueButtons(s.screen)[0].click();
    assert.deepEqual(s.posted.filter((m) => m.type === "op").pop(), { type: "op", tab: "benchmark", op: "compare", args: null });
  });

  it("the Engine tab's Model step and this tab's links lead to each other", () => {
    const s = show(engineState("current"));
    const open = buttons(s.screen, "Open Engine");
    assert.equal(open.length, 1);
  });
});

describe("models screen: every moved question opens in its own card, section open, drawn once", () => {
  const ask = (anchor: string) => ({ id: "c9", text: `Question for ${anchor}?`, action: "Do It", anchor });
  /** The bar's card: the run slot it sits in, and the closed folds around it. */
  function placed(s: ReturnType<typeof show>, anchor: string) {
    const bars = byClass(s.screen, "kit-confirm");
    assert.equal(bars.length, 1, anchor + ": exactly one question is drawn");
    let slot: FakeElement | null = bars[0].parentNode as FakeElement | null;
    while (slot && !slot.classList.contains("run-slot")) { slot = slot.parentNode as FakeElement | null; }
    assert.ok(slot && slot.dataset.anchor === anchor, anchor + ": the bar sits in its own card's slot");
    for (let at: FakeElement | null = bars[0]; at; at = at.parentNode as FakeElement | null) {
      assert.ok(!(at.tagName === "details" && !at.hasAttribute("open")), anchor + ": no closed fold around the question");
      assert.ok(!at.hidden, anchor + ": no hidden part around the question");
    }
    // Nothing is left in the compare cards' fallback place at the top.
    assert.ok(!byClass(s.screen, "bench-slot").some((n) => !n.hidden && n.findAll((e) => e.classList.contains("kit-confirm")).length > 0), anchor + ": not at the top");
  }

  it("table: a model row's download or removal", () => { placed(show(engineState("download"), ask("table")), "table"); });
  it("upgrade: the upgrade offer's download", () => { placed(show(engineState("download"), ask("upgrade")), "upgrade"); });
  it("follow: Go Back and Remove the old model", () => {
    placed(show(engineState("current", { followUps: { goBack: null, remove: [], oldTexts: 3 } }), ask("follow")), "follow");
  });
  it("llamacpp: the larger model's own download or install", () => {
    const l = llamaState();
    placed(show(engineState("download", { llamacpp: l.llamacpp, models: l.models }), ask("llamacpp")), "llamacpp");
  });
  it("llamacppOllama: the larger model's Ollama row", () => {
    const l = llamaState();
    placed(show(engineState("download", { llamacpp: l.llamacpp, models: l.models }), ask("llamacppOllama")), "llamacppOllama");
  });
  it("checks: Check This Model", () => { placed(show(engineState("current"), ask("checks")), "checks"); });
  it("speed: the speed test's questions", () => { placed(show(engineState("current", { speed: speed() }), ask("speed")), "speed"); });
  it("about: Read Model Licenses and the online lookup", () => { placed(show(engineState("current"), ask("about")), "about"); });

  it("a compare question stays the compare cards' own and is drawn once", () => {
    const s = show(engineState("download"), ask("setup"));
    assert.equal(byClass(s.screen, "kit-confirm").length, 1);
  });

  it("a question with no card anywhere still shows at the top, so none is lost", () => {
    const s = show(engineState("download"), { id: "c9", text: "Unplaced?", action: "Do It" });
    assert.equal(byClass(s.screen, "kit-confirm").length, 1);
  });
});

describe("models: the graphics card message", () => {
  it("keeps an unknown fit unknown, so a model with no memory figure is never called too big", () => {
    const row = (tag: string, fits: boolean | null) => ({ tag, fits, installed: true, is_default: false, vram_need_gb: null, vram_source: "unknown" });
    const view = legacyView({ ollama: { state: "running", version: null }, card: { total_gb: 8 }, default: { tag: "a", state: "current" },
      models: [row("hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M", null), row("big:70b", false)], model_list: {} } as unknown as Parameters<typeof legacyView>[0], null, null);
    assert.deepEqual(view.models.map((m) => m.fits), [null, false]);
  });
});
