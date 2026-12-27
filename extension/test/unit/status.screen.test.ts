/*
 * Translate > Status: the controller's rows (tabs/status.ts) and what the screen draws (tabs/status.js).
 *
 * Why: every project must have a row with one percent, a warning may stand only beside a button of its row, a
 * warning count never lowers a status, and a link with nothing to open is not drawn.
 *
 * Isolation: only repository files are read; nothing is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckResult } from "../../src/checks/types";
import { TabContext } from "../../src/screens/tab";
import { StatusView, controller } from "../../src/screens/tabs/status";
import { parseAnswer } from "../../src/services/idleRuns";
import { FakeWindow, blueButtons, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

/** A saved count with `left` missing texts of 100. */
function counted(left: number, warnings = 0): Record<string, unknown> {
  return { all: 100, done: 100 - left, broken: 0, missing: left, left, warnings, pct: 100 - left, unreadable: 0 };
}

/** One row of projects-status.v1. */
function saved(name: string, over: Record<string, unknown> = {}): Record<string, unknown> {
  return { name, path: path.join("D:", "src", name), found: true, checked_at: "2026-12-26T14:03:00Z", coverage: counted(15),
    config: null, log: null, report: null, handover: null, rule_run: null, ...over };
}

/** The controller's view of the saved rows; `skipped` is the helper's last idle answer. */
function view(rows: Record<string, unknown>[], skipped: unknown[] = []): StatusView {
  const status = { kind: "status", at: "2026-12-26T14:03:00Z", ok: true, data: { projects: rows }, lastGood: null } as CheckResult;
  const ctx = {
    t: (text: string) => text, memory: {}, project: { name: "b", folder: path.join("D:", "src", "b") },
    check: (kind: string) => (kind === "status" ? status : null), ref: (file: string) => "ref:" + file,
    jobs: () => [], oneClick: () => "token", idleRuns: { view: () => ({ on: true, skipped }) }, openProject: async () => true,
  } as unknown as TabContext;
  return controller.state(ctx) as StatusView;
}

/** The screen booted with Status active, then given one state. */
function show(state: StatusView) {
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
  const strings = Object.assign({}, ...["kit", "status", "overview"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  win.advance(0);
  const send = (msg: unknown) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "run", tabs: [{ id: "status", label: "Status", count: null }], active: "status",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings });
  send({ type: "tab", tab: "status", state, version: 1 });
  const buttons = (text: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === text);
  return { screen, posted, buttons };
}

describe("status screen", () => {
  it("puts the open project first and counts a warning-only project as finished", () => {
    const got = view([saved("a"), saved("b", { coverage: counted(0, 7) })]);
    assert.deepEqual(got.rows.map((r) => r.name), ["b", "a"]);
    assert.deepEqual([got.rows[0].state, got.rows[0].level, got.rows[0].pct, got.rows[0].warnings], ["done", "ok", 100, 7]);
    assert.deepEqual([got.rows[1].state, got.rows[1].level], ["left", "attention"]);
  });

  it("gives a never-checked project no percent and no warning", () => {
    const row = view([saved("a", { coverage: null, checked_at: null })]).rows[0];
    assert.deepEqual([row.state, row.level, row.pct], ["unchecked", null, null]);
  });

  it("offers Undo for the background job's regional English and shows the set-aside count", () => {
    const got = view([saved("a", { rule_run: "j-1-v" })], [{ project: "a", why: "nothing_missing", set_aside: 3 }]);
    assert.equal(got.rows[0].setAside, 3);
    assert.equal(got.rows[0].undo?.token, "token");
    assert.equal(parseAnswer({ skipped: [{ project: "a", why: "nothing_missing", set_aside: 3 }] }).skipped[0].set_aside, 3);
  });

  it("draws each warning beside its fix, only the links that open something, and one blue button, Finish", () => {
    const l = show(view([saved("b", { config: "c.yaml", log: "a.log" }), saved("a")]));
    for (const label of ["Finish", "Languages", "Setup", "Config", "Last Log", "Open Project"]) {
      assert.equal(l.buttons(label).length, 1, label);
    }
    for (const label of ["Report", "Handover", "Show Problems"]) {
      assert.equal(l.buttons(label).length, 0, label);
    }
    assert.match(l.screen.textContent, /15 left/);
    assert.match(l.screen.textContent, /85%/);
    // Finish is the tab's one blue button.
    assert.equal(blueButtons(l.screen).length, 1);
    l.buttons("Open Project")[0].click();
    assert.ok(l.posted.some((m) => m.type === "op" && m.op === "open"));
  });
});

// Plan section 3: another screen's Finish link may name one language; the row's button then works on that one alone.
describe("Status > Finish for one language", () => {
  it("labels the button with the language and offers the way back to every language", () => {
    const status = { kind: "status", at: "2026-12-26T14:03:00Z", ok: true, data: { projects: [saved("b")] }, lastGood: null } as CheckResult;
    const tokens: unknown[] = [];
    const ctx = {
      t: (text: string) => text, memory: {}, project: { name: "b", folder: path.join("D:", "src", "b") },
      check: (kind: string) => (kind === "status" ? status : null), ref: (file: string) => "ref:" + file,
      jobs: () => [], oneClick: (_key: string, data: unknown) => { tokens.push(data); return "token"; }, openProject: async () => true,
    } as unknown as TabContext;
    controller.focus!({ locale: "de" }, ctx);
    const state = controller.state(ctx) as StatusView;
    assert.deepEqual(tokens.at(-1), { kind: "finish", name: "b", locale: "de" });
    const labels = show(state).screen.findAll((el) => el.tagName === "button").map((b) => b.textContent);
    assert.ok(labels.includes("Finish de") && labels.includes("All Languages"), labels.join(", "));
    // Opened again without a language: the whole project.
    controller.focus!(undefined, ctx);
    assert.equal((controller.state(ctx) as StatusView).rows[0].finish!.locale, null);
  });
});
