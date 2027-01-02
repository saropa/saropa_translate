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
import { StatusView, controller, finishOffer } from "../../src/screens/tabs/status";
import { parseAnswer } from "../../src/services/idleRuns";
import { FakeElement, FakeWindow, blueButtons, runScripts } from "./fakeDom";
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

/** True when neither a closed section nor a hidden box holds the node. */
function seen(node: FakeElement): boolean {
  for (let n = node, p = n.parentNode as FakeElement | null; p; n = p, p = p.parentNode as FakeElement | null) {
    if (n.hidden || (p.tagName === "details" && !p.hasAttribute("open") && n.tagName !== "summary")) { return false; }
  }
  return true;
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
  const buttons = (text: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === text && seen(e));
  return { win, screen, posted, buttons, send };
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
    for (const label of ["Finish", "Open Project"]) {
      // A closed section's header repeats the button that clears its warning; only one of the two is ever seen.
      assert.equal(l.buttons(label).length, 1, label);
    }
    // The two other tabs and the project's files are in the row's menu, only the ones that open something (screen density).
    const menuOf = (name: string) => l.screen.findAll((e) => e.getAttribute("aria-label") === "More for " + name)[0];
    const items = () => l.win.document.body.findAll((e) => e.classList.contains("kit-menu-item"));
    menuOf("b").click();
    assert.deepEqual(items().map((e) => e.textContent), ["Languages", "Setup", "Config", "Copy Path", "Last Log", "Copy Path"]);
    items()[3].click();
    assert.deepEqual(l.posted.at(-1), { type: "openRef", ref: "ref:c.yaml", copy: true });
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

  it("opens only this window's project; a click opens another and a redraw keeps it open", () => {
    const state = view([saved("a"), saved("b"), saved("c", { coverage: null })]);
    const l = show(state);
    const open = () => l.screen.findAll((e) => e.tagName === "details" && /^status\.(here|project):/.test(e.dataset.fold ?? ""))
      .map((e) => [e.dataset.fold, e.hasAttribute("open"), e.dataset.pill]);
    assert.deepEqual(open(), [["status.here:b", true, "shown"], ["status.project:a", false, "shown"], ["status.project:c", false, "shown"]]);
    l.screen.findAll((e) => e.tagName === "summary" && e.parentNode?.dataset.fold === "status.project:a")[0].click();
    assert.ok(l.posted.some((m) => m.type === "fold" && m.id === "status.project:a" && m.open === true));
    l.send({ type: "tab", tab: "status", state: { ...state, rows: state.rows.map((r) => ({ ...r, warnings: 1 })) }, version: 2 });
    assert.deepEqual(open().map((f) => f[1]), [true, true, false]);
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

  it("splits what is left into parts that add up to it, each opening exactly its texts", () => {
    const next = { translate: 9, rules: 2, by_hand: 4 };
    const state = view([saved("b", { coverage: { ...counted(15), next } }), saved("a")]);
    assert.deepEqual(state.rows[0].parts, { left: 15, next, locale: null });
    assert.equal(next.translate + next.rules + next.by_hand, state.rows[0].parts!.left);
    assert.equal(state.rows[1].parts, null, "another project's parts need its own window");
    const l = show(state);
    assert.match(l.screen.textContent, /15 texts are left:/);
    for (const label of ["11 for Translate", "4 for the AI export (Translate cannot do them)"]) {
      l.buttons(label)[0].click();
    }
    assert.deepEqual(l.posted.filter((m) => m.type === "command").map((m) => m.args), [
      ["problems", { next: "translate" }], ["problems", { next: "by_hand" }]]);
    // Translate writes regional English too, so the screen names two parts, not how the tool works inside.
    assert.match(l.screen.textContent, /11 for Translate/);
    assert.match(l.screen.textContent, /4 for the AI export/);
    // The file leaves the regional texts out, so the button shows no number that matches nothing beside it.
    l.buttons("Export for AI")[0].click();
    assert.ok(l.posted.some((m) => m.type === "op" && m.op === "openExport"));
  });

  it("with regional English alone left, its part opens the regional card and there is no export", () => {
    const l = show(view([saved("b", { coverage: { ...counted(2), next: { translate: 0, rules: 2, by_hand: 0 } } })]));
    assert.match(l.screen.textContent, /2 for Translate/);
    l.buttons("2 for Translate")[0].click();
    assert.deepEqual(l.posted.at(-1)!.args, ["translate", { section: "regional" }]);
    assert.equal(l.buttons("Export for AI").length, 0);
  });

  it("shows the time left in one line that changes alone, and which languages can ship", () => {
    const state = view([saved("b")]);
    state.timeLeft = "Translating French: 10 of 90 texts. About 2 hours left.";
    state.rows[0].ready = { ready: ["German"], summary: "1 of 2 languages are ready to ship",
      notReady: [{ locale: "fr", name: "French", reason: "3 not translated", left: 3, unreadable: false }] };
    const l = show(state);
    const line = l.screen.findAll((e) => e.tagName === "p" && /About 2 hours left/.test(e.textContent))[0];
    assert.ok(seen(line));
    l.send({ type: "tab", tab: "status", version: 2, state: { ...state, timeLeft: "Translating French: 20 of 90 texts. About 1 hour left." } });
    assert.match(line.textContent, /20 of 90/, "the same node, so the list is not redrawn for a number");
    assert.match(l.screen.textContent, /1 of 2 languages are ready to ship/);
    l.screen.findAll((e) => e.tagName === "button" && e.textContent === "Finish This Language")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1)!.args, { name: "b", locale: "fr" });
  });

  it("offers Finish to Translate under its own key, never for a project it may not write, and says when one runs", () => {
    const keys: string[] = [];
    const ctx = { t: (x: string) => x, memory: {} as Record<string, unknown>, project: { name: "b", folder: path.join("D:", "src", "b") },
      check: (kind: string) => kind === "settings" ? { ok: true, data: { projects: [{ name: "b", protected: locked }] } } : null,
      oneClick: (key: string) => { keys.push(key); return "token"; } } as unknown as TabContext;
    let locked = false;
    assert.deepEqual(finishOffer(ctx), { token: "token", running: false });
    assert.deepEqual(keys, ["finishAll:b"]);
    locked = true;
    assert.equal(finishOffer(ctx), null);
    ctx.memory.finishRun = { flow: {}, step: 1 };
    assert.deepEqual(finishOffer(ctx), { token: null, running: true });
  });

  it("offers no export and no parts with nothing left", () => {
    const row = view([saved("b", { coverage: { ...counted(0), next: { translate: 0, rules: 0, by_hand: 0 } } })]).rows[0];
    assert.deepEqual([row.parts, row.openTexts], [null, null]);
  });
});
