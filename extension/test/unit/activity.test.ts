/*
 * The one activity line (reorganization plan 5.6): which check it speaks for, its words, the status
 * bar that carries it when no screen is on view, and the header's failed end with its fix.
 *
 * Isolation (repo rule 2): only repository files are read; everything runs in the fake DOM.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { activityLine, checkActivity, checkName, leadingCheck, spent, stepName } from "../../src/activity";
import { CHECK_KINDS, CheckKind } from "../../src/checks/types";
import { BarInput, barItem } from "../../src/statusBar";
import { FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, t } from "./helpers";

const NOW = new Date(2026, 11, 4, 14, 5, 0).getTime();
const AGO = (ms: number) => new Date(NOW - ms).toISOString();

/** Running checks with their start times. */
const running = (starts: Partial<Record<CheckKind, string>>) => ({
  isRunning: (k: CheckKind) => k in starts, runningSince: (k: CheckKind) => starts[k] || null,
});

/** A quiet window: a folder, the tool, nothing running and nothing wrong. */
const quiet = (over: Partial<BarInput> = {}): BarInput => ({ folder: true, toolFound: true, run: null, daemon: null, checking: false,
  blocked: null, failed: false, broken: 0, warnings: 0, checked: "", number: String, ...over });

/** One loaded screen; `sent` collects what the screen posts to the extension. */
function load(frame: object) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const holder = win.document.createElement("div");
  holder.setAttribute("id", "screen");
  win.document.body.appendChild(holder);
  const sent: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: Record<string, unknown>) => sent.push(m), getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  let now = NOW;
  (win.SaropaKit as { setNow(f: () => number): void }).setNow(() => now);
  win.advance(0);
  const send = (msg: object) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8"));
  send({ type: "init", section: "audit", tabs: [{ id: "issues", label: "Issues", count: null }], active: "issues", frame,
    dev: false, features: {}, strings });
  const fresh = () => holder.findAll((e) => e.classList.contains("screen-fresh"))[0];
  /** Move the clock and run the timers. */
  const pass = (ms: number) => { now += ms; win.advance(ms); };
  return { send, fresh, pass, sent };
}

describe("the activity line", () => {
  it("speaks for the check running longest, and for the prerequisite check only when alone", () => {
    const both = running({ prereq: AGO(9000), project: AGO(1000), flutter: AGO(5000) });
    assert.equal(leadingCheck(["prereq", "project", "flutter"], both), "flutter");
    assert.equal(leadingCheck(["prereq", "project"], running({ prereq: AGO(1) })), "prereq");
    assert.equal(leadingCheck(["project"], running({})), undefined);
  });

  it("names the step or the check, counts only with a total, and shows time spent", () => {
    const counted = checkActivity("project", { step: "unused", label: "Looking for unused text", done: 3, total: 7 }, AGO(134000), t);
    assert.equal(activityLine(counted, 134000, t, String), "Looking for unused text (3 of 7) · 2:14");
    const bare = checkActivity("flutter", null, null, t);
    assert.equal(activityLine(bare, null, t, String), "Checking: Flutter text list");
    // The bare name travels with it, for a screen that writes its own "Checking ..." lead-in; a reported
    // step needs none.
    assert.equal(bare.name, "Flutter text list");
    assert.equal(counted.name, undefined);
    assert.equal(spent(3723000), "1:02:03");
    // Every kind has a name of its own.
    assert.equal(new Set(CHECK_KINDS.map((k) => checkName(k, t))).size, CHECK_KINDS.length);
  });

  it("adds the current step in plain words with its own time after the total", () => {
    const declared = { id: "bad_translations", index: 2, total: 2, since: AGO(45000) };
    const activity = checkActivity("history", null, AGO(3754000), t, declared);
    assert.equal(activityLine(activity, 3754000, t, String, 45000),
      "Checking: Progress over time · 1:02:34 · step 2 of 2: Looking for wrong translations · 0:45");
    // A check that declared no step, an unknown ID and a one-step check show no step part.
    assert.equal(checkActivity("history", null, null, t, null).step, undefined);
    assert.equal(checkActivity("history", null, null, t, { ...declared, id: "nope" }).step, undefined);
    assert.equal(checkActivity("history", null, null, t, { ...declared, total: 1 }).step, undefined);
    assert.equal(stepName("nope", t), undefined);
  });

  it("heads the status bar tooltip with the activity line; the bar shows only its icon, screen open or not", () => {
    // Since 43c103db the bar item is icon-only in every state, so the activity words live in the tooltip's first
    // line; the old expectation (words beside the icon while no screen is on view) tested the removed behavior.
    const line = "Looking for unused text (3 of 7) · 2:14";
    const closed = barItem(quiet({ checking: true, activity: line }), t)!;
    assert.equal(closed.text, "$(loading~spin)");
    assert.ok(closed.tooltip.startsWith(`${line}\n`));
    assert.equal(closed.background, null);
    assert.equal(barItem(quiet({ checking: true, activity: line, screenOpen: true }), t)!.text, "$(loading~spin)");
  });

  it("a failed check other than the project's ends on the bar with its fix and its tab", () => {
    const item = barItem(quiet({ failure: { name: "Flutter text list", tab: "translate", help: "Close the other program." } }), t)!;
    assert.equal(item.click, "failure");
    assert.equal(item.level, "problem");
    assert.ok(item.tooltip.startsWith("Saropa: check failed: Flutter text list\n"));
    assert.ok(item.tooltip.includes("Close the other program.\nClick to open the failed check."));
    const project = barItem(quiet({ failed: true, failedHelp: "Install Python." }), t)!;
    assert.ok(project.tooltip.includes("Install Python.\nClick to open Translate."));
  });
});

describe("the header's activity line (frame.js)", () => {
  const frame = (over: object) => ({ project: null, checkedAt: AGO(120000), run: null, tabs: [], rechecking: null, ...over });

  it("says the same words as the status bar and moves its time each second", () => {
    const l = load(frame({ rechecking: { label: "Looking for unused text", done: 3, total: 7, since: AGO(134000) } }));
    const line = activityLine({ label: "Looking for unused text", done: 3, total: 7 }, 134000, t, String);
    // Only the activity: the last check's time is not shown beside a running check.
    // Plus the header's Stop button after the words.
    assert.equal(l.fresh().textContent, line + "Stop");
    l.pass(1000);
    assert.ok(l.fresh().textContent.includes("· 2:15"));
  });

  it("shows the step and its own time in the header, moving each second", () => {
    const rechecking = { label: "Checking: Progress over time", name: "Progress over time", since: AGO(3754000),
      step: { label: "Looking for wrong translations", index: 2, total: 2, since: AGO(45000) } };
    const l = load(frame({ rechecking }));
    assert.equal(l.fresh().textContent,
      "Checking: Progress over time · 1:02:34 · step 2 of 2: Looking for wrong translations · 0:45Stop");
    l.pass(1000);
    assert.ok(l.fresh().textContent.includes("· 1:02:35 · step 2 of 2: Looking for wrong translations · 0:46"));
  });

  it("ends a failed check with its name, the time, Try Again and Open Log", () => {
    const l = load(frame({ failed: { name: "Project texts", at: AGO(60000), help: "Close the other program.",
      log: { label: "Open Log", ref: "r1" } } }));
    const words = l.fresh().textContent;
    assert.ok(words.startsWith("Check failed: Project textsFailed 1 min agoClose the other program."), words);
    const buttons = l.fresh().findAll((e) => e.tagName.toLowerCase() === "button");
    assert.deepEqual(buttons.map((b) => b.textContent), ["Try Again", "Open Log"]);
    buttons[0].click();
    assert.ok(l.sent.some((m) => m.type === "refresh"));
  });

  it("shows the cause's own button instead of Try Again", () => {
    const l = load(frame({ failed: { name: "Engines", at: AGO(60000), fix: { label: "Open Engine", tab: "engines" } } }));
    const buttons = l.fresh().findAll((e) => e.tagName.toLowerCase() === "button");
    assert.deepEqual(buttons.map((b) => b.textContent), ["Open Engine"]);
  });
});
