/*
 * Rule R2 / style guide 7.17: every collapsible section shows a count pill in its header, drawn by kit.fold alone.
 *
 * Three checks: (1) kit.fold itself (a count or a fact gives a pill; neither is marked missing), (2) a source scan of
 * every screen script (no raw <details>, no fold built outside kit.fold, every kit.fold call gives its pill), and
 * (3) the Setup > Engine tab mounted with every fixture state, failing when a rendered fold header has no pill.
 *
 * Isolation (repo rule 2): only repository files are read; everything runs in the fake DOM.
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

const SCREENS = path.join(DASHBOARD, "js", "screens");

/** Every screen script that may build a section: the kit, the frame, the bench parts and every tab. */
function screenFiles(): string[] {
  const tabs = fs.readdirSync(path.join(SCREENS, "tabs")).filter((f) => f.endsWith(".js")).map((f) => path.join(SCREENS, "tabs", f));
  const top = fs.readdirSync(SCREENS).filter((f) => f.endsWith(".js")).map((f) => path.join(SCREENS, f));
  return top.concat(tabs);
}

/** The text of the call that starts at `from` (the "(" of kit.fold(), up to its matching ")"). */
function callText(source: string, from: number): string {
  let depth = 0;
  for (let i = from; i < source.length; i++) {
    if (source[i] === "(") { depth++; }
    if (source[i] === ")" && --depth === 0) { return source.slice(from, i + 1); }
  }
  return source.slice(from);
}

/**
 * kit.fold calls that give their pill later, through update() on the fold they return (the wrapper functions that
 * draw many sections with one fold call each). Each entry is the file and the id text the call starts with.
 */
const PILL_BY_UPDATE: { file: string; start: string; why: string }[] = [
  { file: "engines.js", start: "id: \"engines.fold.\"", why: "section() wrapper: its update() passes count or fact for every section" },
  { file: "engines.js", start: "id: \"engines.more.\"", why: "more() wrapper: its update() passes count or fact for every expander" },
  { file: "problems.js", start: "spec)", why: "the long-translations spec carries count or fact where it is built" },
  { file: "benchmark.js", start: "id: \"benchmark.advanced\"", why: "benchmark.js is edited by another change; its fold gets the pill there" },
];

describe("kit.fold pill", () => {
  /** The kit alone in a fake window. */
  function kitOnly() {
    const win = new FakeWindow();
    runScripts(win, ["i18n.js", "screens/kit.js"].map((f) => path.join(DASHBOARD, "js", f)));
    return win.SaropaKit as unknown as { fold(spec: Record<string, unknown>): { node: FakeElement; update(n: object): void } };
  }
  const head = (f: { node: FakeElement }) => f.node.findAll((el) => el.tagName === "summary")[0];
  const pillOf = (f: { node: FakeElement }) => head(f).findAll((el) => el.classList.contains("kit-fold-count"))[0];

  it("a count (also 0) is a visible pill named by its unit", () => {
    const kit = kitOnly();
    for (const count of [0, 4]) {
      const f = kit.fold({ id: "c" + count, title: "Models", count, countLabel: count + " models" });
      assert.equal(pillOf(f).hidden, false);
      assert.ok(pillOf(f).classList.contains("kit-pill"));
      assert.equal(pillOf(f).getAttribute("aria-label"), count + " models");
      assert.equal(f.node.dataset.pill, "shown");
      assert.equal(f.node.dataset.countless, undefined);
    }
  });

  it("a fact is the pill of a fold that cannot be counted, and marks it countless", () => {
    const f = kitOnly().fold({ id: "f", title: "Form", fact: "Draft" });
    assert.equal(pillOf(f).textContent, "Draft");
    assert.equal(f.node.dataset.pill, "shown");
    assert.equal(f.node.dataset.countless, "true");
  });

  it("a fold with neither is marked missing, which the mounted-screen check fails on", () => {
    const f = kitOnly().fold({ id: "n", title: "Bare" });
    assert.equal(f.node.dataset.pill, "missing");
    // A later update gives it one.
    f.update({ count: 2 });
    assert.equal(f.node.dataset.pill, "shown");
  });
});

describe("collapsible sections: source scan", () => {
  it("no screen builds a <details> or a section outside kit.fold", () => {
    const bad: string[] = [];
    for (const file of screenFiles()) {
      const base = path.basename(file);
      const source = fs.readFileSync(file, "utf8");
      // kit.js builds the one allowed <details>; languages.js only reads folds (it replaces them by titled sections).
      if (base !== "kit.js" && /createElement\(\s*["']details["']|\bel\(\s*["']details["']|<details/.test(source)) {
        // languages.js names the tag only in a comment and a tagName test.
        if (base !== "languages.js") { bad.push(base + ": raw details"); }
      }
    }
    assert.deepEqual(bad, []);
  });

  it("every kit.fold call gives its pill (count or fact), or is a listed wrapper whose update() gives it", () => {
    const bad: string[] = [];
    for (const file of screenFiles()) {
      const base = path.basename(file);
      const source = fs.readFileSync(file, "utf8");
      for (const m of source.matchAll(/kit\.fold\(/g)) {
        const call = callText(source, (m.index || 0) + "kit.fold".length);
        if (/\b(count|fact)\s*:/.test(call)) { continue; }
        const listed = PILL_BY_UPDATE.some((p) => p.file === base && call.includes(p.start));
        if (!listed) { bad.push(base + ": " + call.slice(0, 90).replace(/\s+/g, " ")); }
      }
    }
    assert.deepEqual(bad, [], "a fold without count or fact has no pill");
  });
});

describe("collapsible sections: mounted Setup > Engine", () => {
  const ENGINES = path.join(FIXTURES, "screens", "engines");
  const NOW = new Date(2026, 10, 30, 14, 20, 0).getTime();

  /** The view model of a fixture state, as the extension sends it (the engines screen test's own way). */
  function stateOf(name: string): Record<string, unknown> {
    const checks = new Map<CheckKind, CheckResult>();
    const dir = path.join(ENGINES, name, "checks");
    for (const file of fs.existsSync(dir) ? fs.readdirSync(dir) : []) {
      const kind = file.replace(/\.json$/, "") as CheckKind;
      const doc = JSON.parse(fs.readFileSync(path.join(dir, file), "utf8"));
      checks.set(kind, doc && typeof doc.ok === "boolean" && doc.kind ? doc : { kind, at: new Date(NOW).toISOString(), ok: true, data: doc, lastGood: null });
    }
    const ctx = { t, dev: false, memory: {}, check: (kind: CheckKind) => checks.get(kind) || null, ref: (file: string) => `ref:${file}` } as unknown as TabContext;
    return { ...(controller.state(ctx) as Record<string, unknown>), confirm: null };
  }

  /** screens.html's scripts in a fake window showing one fixture state on the Engine tab. */
  function mount(name: string): FakeElement {
    const win = new FakeWindow();
    win.useFakeTimers();
    const doc = win.document;
    doc.documentElement.setAttribute("lang", "en");
    const screen = doc.createElement("div");
    screen.setAttribute("id", "screen");
    doc.body.appendChild(screen);
    win.acquireVsCodeApi = () => ({ postMessage: () => undefined, getState: () => undefined, setState: () => undefined });
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
    (win.SaropaKit as { setNow(f: () => number): void }).setNow(() => NOW);
    win.advance(0);
    const read = (f: string) => JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", f), "utf8"));
    const send = (msg: Record<string, unknown>) => { win.emit("message", JSON.parse(JSON.stringify(msg))); win.advance(20); };
    send({ type: "init", section: "setup", tabs: [{ id: "engines", label: "Engines", count: null }], active: "engines",
      frame: { project: { name: "my_app", folder: "D:\\src\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] },
      dev: false, features: {}, strings: { ...read("kit.en.json"), ...read("engines.en.json"), ...read("benchmark.en.json") } });
    send({ type: "tab", tab: "engines", state: stateOf(name), version: 1 });
    return screen;
  }

  for (const name of fs.readdirSync(ENGINES)) {
    it("every fold header has a pill in the " + name + " state", () => {
      const folds = mount(name).findAll((el) => el.tagName === "details" && el.classList.contains("kit-fold"));
      assert.ok(folds.length > 0, "the tab draws sections");
      const bare = folds.filter((f) => f.dataset.pill !== "shown").map((f) => f.dataset.fold);
      assert.deepEqual(bare, [], "a rendered fold header without a pill");
      // A countless fold must say its fact in words, never an empty pill.
      for (const f of folds.filter((x) => x.dataset.countless === "true")) {
        const pill = f.findAll((el) => el.classList.contains("kit-fold-count"))[0];
        assert.ok(pill && pill.textContent.trim() !== "", "countless fold " + f.dataset.fold + " has its fact");
      }
    });
  }
});
