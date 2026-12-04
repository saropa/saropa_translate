/*
 * Setup > Projects screen (dashboard/js/screens/tabs/projects.js, UI plan 4.3b) in the fake DOM: what each state
 * draws, that it has no primary button (nothing here is a step of the job), and what each click sends.
 *
 * Isolation: only repository files are read; nothing is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

/** A view model with two projects: b first and on, then the open project a, off. */
function view(over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    status: "ok", checkedAt: "2026-12-04T10:00:00Z", error: null, lastGood: false, busy: null, note: null, idleOn: false, canOpen: true,
    rows: [
      { name: "b", folder: "D:\\src\\b", rank: 1, on: true, here: false, canUp: false, canDown: true, idle: null },
      { name: "a", folder: "D:\\src\\a", rank: 2, on: false, here: true, canUp: true, canDown: false, idle: null },
    ], ...over,
  };
}

/** The screen booted on the Setup section with Projects active, then given one state. */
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
  const strings = Object.assign({}, ...["kit", "projects"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  win.advance(0);
  const send = (msg: unknown) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "setup", tabs: [{ id: "projects", label: "Projects", count: null }], active: "projects",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings });
  send({ type: "tab", tab: "projects", state, version: 1 });
  const byLabel = (label: string) => screen.findAll((e) => e.tagName === "button" && e.getAttribute("aria-label") === label);
  const buttons = (text: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === text);
  const last = () => posted[posted.length - 1];
  return { screen, posted, byLabel, buttons, last };
}

describe("projects screen", () => {
  it("every state draws with no primary and no raw string id", () => {
    const states = [view(), view({ rows: [] }), view({ status: "failed", rows: [], error: { line: "The list of projects could not be read.", logRef: "r1" } }),
      view({ lastGood: true, error: { line: "x", logRef: null } }), view({ idleOn: true }),
      view({ note: { name: "a", code: "refused", text: "damaged", logRef: "r2", retry: { op: "include", args: { name: "a", on: true } } } }),
      view({ busy: { name: "a", what: "include" } }), view({ note: { name: "gone", code: "stale" } }),
      view({ rows: [{ name: "c", folder: "D:\\c", rank: 1, on: true, here: false, canUp: false, canDown: false, idle: "blocked_changes" }] })];
    for (const s of states) {
      const d = show(s);
      assert.equal(d.screen.findAll((e) => e.classList.contains("btn-primary")).length, 0, JSON.stringify(s).slice(0, 80));
      assert.ok(!/projects\.[a-z_]+\.[a-z_]/.test(d.screen.textContent), "a string id shows: " + d.screen.textContent.slice(0, 200));
    }
  });

  it("the switch, the arrows and Open send their ops by project name; the open project has no Open", () => {
    const d = show(view());
    assert.match(d.screen.textContent, /2 projects · 1 in background runs/);
    d.byLabel("Background runs for a")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "projects", op: "include", args: { name: "a", on: true } });
    d.byLabel("Move a up")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "projects", op: "move", args: { name: "a", direction: "up" } });
    // The first row cannot move up and the last cannot move down.
    assert.equal(d.byLabel("Move b up")[0].disabled, true);
    assert.equal(d.byLabel("Move a down")[0].disabled, true);
    assert.equal(d.byLabel("Open a in a new window").length, 0);
    d.byLabel("Open b in a new window")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "projects", op: "open", args: { name: "b" } });
  });

  it("idle runs off are said neutrally with Open Settings; a blocked project offers Open beside its reason", () => {
    const off = show(view());
    off.buttons("Open Settings")[0].click();
    assert.deepEqual(off.last(), { type: "switchTab", tab: "settings" });
    const blocked = show(view({ idleOn: true,
      rows: [{ name: "c", folder: "D:\\c", rank: 1, on: true, here: false, canUp: false, canDown: false, idle: "blocked_changes" }] }));
    assert.match(blocked.screen.textContent, /Changes to this project are not allowed/);
    assert.equal(blocked.byLabel("Open c in a new window").length, 2);
    assert.equal(blocked.buttons("Open Settings").length, 0);
  });

  it("a refused save says why in its row with Try Again, which repeats the click", () => {
    const d = show(view({ note: { name: "a", code: "refused", text: "The list file is damaged.", logRef: null,
      retry: { op: "include", args: { name: "a", on: true } } } }));
    assert.match(d.screen.textContent, /Not saved\. The list file is damaged\./);
    d.buttons("Try Again")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "projects", op: "include", args: { name: "a", on: true } });
  });

  it("an empty list says how a project is added, with Open Folder", () => {
    const d = show(view({ rows: [] }));
    assert.match(d.screen.textContent, /No projects yet/);
    d.buttons("Open Folder")[0].click();
    assert.deepEqual(d.last(), { type: "command", command: "vscode.openFolder" });
  });
});
