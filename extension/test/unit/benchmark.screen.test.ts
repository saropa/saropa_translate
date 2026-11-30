/*
 * Run > Benchmark screen (dashboard/js/screens/tabs/benchmark.js) in the fake DOM, drawn from the
 * screenshot fixtures (test/fixtures/states/benchmark/<state>), so the fixtures stay valid too.
 *
 * Isolation (repo rule 2): only repository files are read; nothing is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, EXTENSION } from "./helpers";

const STATES = path.join(EXTENSION, "test", "fixtures", "states", "benchmark");

/** One fixture state's view model. */
const fixture = (name: string) => JSON.parse(fs.readFileSync(path.join(STATES, name, "tabs", "benchmark.json"), "utf8"));

/** The screen booted on the Run section with the Benchmark tab active, then given one state. */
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
  const strings = Object.assign({}, ...["kit", "benchmark"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  win.advance(0);
  const send = (msg: unknown) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "run", tabs: [{ id: "benchmark", label: "Benchmark", count: null }], active: "benchmark",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings });
  send({ type: "tab", tab: "benchmark", state, version: 1 });
  const buttons = (label: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === label);
  /** Primary buttons not hidden by themselves or a parent. */
  const primaries = () => screen.findAll((e) => e.classList.contains("btn-primary")).filter((e) => {
    for (let at: FakeElement | null = e; at; at = at.parentNode) {
      if (at.hidden) { return false; }
    }
    return true;
  });
  return { screen, posted, send, buttons, primaries };
}

describe("benchmark screen", () => {
  it("every fixture state draws, with at most one primary button and no missing string", () => {
    for (const name of fs.readdirSync(STATES)) {
      const s = show(fixture(name));
      assert.ok(s.primaries().length <= 1, name + ": " + s.primaries().length);
      assert.ok(!/benchmark\.[a-z_]+\.[A-Za-z]/.test(s.screen.textContent.replace(/\.jsonl/g, "")), name + " shows a string id");
    }
  });

  it("shows the request count beside the one primary button, which asks for a comparison", () => {
    const s = show(fixture("success"));
    assert.match(s.screen.textContent, /80 requests will be sent/);
    assert.equal(s.primaries()[0].textContent, "Run Comparison");
    s.primaries()[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "benchmark", op: "compare", args: null });
  });

  it("while the question is open its action is the only primary and the choices are locked", () => {
    const s = show({ ...fixture("success"), confirm: { id: "c1", text: "Send 80 requests?", action: "Send 80 Requests" } });
    assert.deepEqual(s.primaries().map((b) => b.textContent), ["Send 80 Requests"]);
    assert.ok(s.screen.findAll((e) => e.tagName === "input").every((e) => e.disabled));
  });

  it("with translation features off the button is off and says why", () => {
    const s = show({ ...fixture("success"), translation: false });
    assert.equal(s.buttons("Run Comparison")[0].disabled, true);
    assert.match(s.screen.textContent, /Translation features are off/);
  });

  it("gives each result a verdict word and says not tested instead of zero", () => {
    const s = show(fixture("attention"));
    const text = s.screen.textContent;
    assert.match(text, /Not passed/);
    assert.match(text, /Not complete/);
    assert.match(text, /not tested/);
    assert.match(text, /3\.7%/);
  });
});
