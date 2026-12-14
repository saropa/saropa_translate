/*
 * The header's freshness words (dashboard/js/screens/frame.js paintFreshness).
 *
 * Why: the "Checking again" header flickered because every progress tick rebuilt it, restarting the
 * spinner and replacing the time node. These tests pin the repair: an unchanged header shape keeps its
 * nodes, only changed words are rewritten, and a changed shape rebuilds. They also pin that a new init
 * (what a language or option change sends) builds a fresh frame, so no text outlives its language.
 *
 * Isolation (repo rule 2): only repository files are read; everything runs in the fake DOM.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

const NOW = new Date(2026, 11, 1, 14, 5, 0).getTime();
const MIN = 60 * 1000;
const CHECKED = new Date(NOW - 2 * MIN).toISOString();
const TABS = [{ id: "issues", label: "Issues", count: null }];

/** The kit's English catalog, as the extension sends it with init. */
const kitStrings = (): Record<string, string> => JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8"));

/** One loaded Audit screen with a controllable frame. */
function load(frame: object | null) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const holder = win.document.createElement("div");
  holder.setAttribute("id", "screen");
  win.document.body.appendChild(holder);
  win.acquireVsCodeApi = () => ({ postMessage: () => undefined, getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  (win.SaropaKit as { setNow(f: () => number): void }).setNow(() => NOW);
  win.advance(0);
  const send = (msg: object) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  const init = (strings: Record<string, string>, f: object | null) =>
    send({ type: "init", section: "audit", tabs: TABS, active: "issues", frame: f, dev: false, features: {}, strings });
  init(kitStrings(), frame);
  const fresh = () => holder.findAll((e) => e.classList.contains("screen-fresh"))[0];
  // Scoped to the freshness node: other parts of the screen may draw spinners of their own.
  const spinner = () => fresh().findAll((e) => e.classList.contains("kit-spinner"))[0];
  const time = () => holder.findAll((e) => e.classList.contains("rel-time"))[0];
  return { win, send, init, fresh, spinner, time };
}

/** A frame that is rechecking with the given step and counts. */
const busy = (done: number, checkedAt: string | null = CHECKED) => ({ project: null, checkedAt, run: null, tabs: [],
  rechecking: { label: "Reading German", done, total: 8 } });
const idle = (checkedAt: string | null = CHECKED) => ({ project: null, checkedAt, rechecking: null, run: null, tabs: [] });

describe("header freshness repaint (frame.js paintFreshness)", () => {
  it("the first busy paint creates the spinner and no stale check time", () => {
    const l = load(busy(1));
    assert.ok(l.spinner(), "spinner drawn");
    // Owner report: "Checked 1 hour ago" stood beside a running check.
    assert.ok(!l.time(), "no last check time while checking");
    // The header's Stop button sits after the words (its label is part of the node's text).
    assert.equal(l.fresh().textContent, "Reading German (1 of 8)Stop");
  });

  it("the same state again keeps the nodes (same identity, spinner not restarted)", () => {
    const l = load(busy(1));
    const spinner = l.spinner();
    const words = spinner.parentNode!;
    l.send({ type: "frame", frame: busy(1) });
    assert.equal(l.spinner(), spinner, "the spinner node is the same one");
    assert.equal(spinner.parentNode, words, "the wrapper is the same one");
  });

  it("changed words update the text only, the nodes stay", () => {
    const l = load(busy(1));
    const spinner = l.spinner();
    l.send({ type: "frame", frame: busy(5) });
    assert.equal(l.fresh().textContent, "Reading German (5 of 8)Stop");
    assert.equal(l.spinner(), spinner);
  });

  it("a failure of another check keeps the time; a failure of the headline's own check replaces it", () => {
    const failed = { name: "Git", at: CHECKED };
    const l = load({ ...idle(), failed });
    assert.ok(!l.fresh().textContent.includes("Checked "), l.fresh().textContent);
    l.send({ type: "frame", frame: { ...idle(), failed: { ...failed, keepTime: true } } });
    assert.ok(l.fresh().textContent.includes("Checked 2 min ago"), l.fresh().textContent);
    assert.ok(l.fresh().textContent.includes("Check failed: Git"));
  });

  it("busy to idle removes the spinner and keeps the checked time", () => {
    const l = load(busy(1));
    l.send({ type: "frame", frame: idle() });
    assert.ok(!l.spinner(), "no spinner once idle");
    assert.equal(l.fresh().textContent, "Checked 2 min ago");
  });

  it("a new check time rebuilds the time node (shape changed)", () => {
    const l = load(idle());
    const time = l.time();
    l.send({ type: "frame", frame: idle(new Date(NOW - MIN).toISOString()) });
    assert.notEqual(l.time(), time);
    assert.equal(l.fresh().textContent, "Checked 1 min ago");
  });

  it("idle then busy draws the spinner again", () => {
    const l = load(idle());
    l.send({ type: "frame", frame: busy(2) });
    assert.ok(l.spinner());
    assert.equal(l.fresh().textContent, "Reading German (2 of 8)Stop");
  });

  it("a missing frame or an empty one does not throw and says not checked", () => {
    const l = load(null);
    assert.equal(l.fresh().textContent, "Not checked yet");
    assert.doesNotThrow(() => l.send({ type: "frame", frame: null }));
    assert.doesNotThrow(() => l.send({ type: "frame", frame: {} }));
    assert.equal(l.fresh().textContent, "Not checked yet");
    assert.doesNotThrow(() => l.send({ type: "frame", frame: busy(1, null) }));
    assert.equal(l.fresh().textContent, "Reading German (1 of 8)Stop");
  });

  it("a new init (what a language or option change sends) rebuilds the frame, so idle text follows the new strings", () => {
    const l = load(idle(null));
    assert.equal(l.fresh().textContent, "Not checked yet");
    // The same shape arrives again after a re-init with other words: a stale closure would keep the old text.
    l.init({ ...kitStrings(), "kit.header.not_checked": "Noch nicht geprüft" }, idle(null));
    assert.equal(l.fresh().textContent, "Noch nicht geprüft");
  });
});

describe("out-of-date window line (frame.js paintOutdated)", () => {
  const old = { text: "This window runs Saropa Translate 0.4.2; 0.4.3 is installed.",
    fix: { label: "Reload Window", command: "workbench.action.reloadWindow" } };

  it("draws the sentence with its button only while the frame carries it", () => {
    const l = load(idle());
    const box = () => l.fresh().parentNode!.parentNode!.parentNode!.findAll((e) => e.classList.contains("screen-outdated"))[0];
    assert.equal(box().hidden, true);
    l.send({ type: "frame", frame: { ...idle(), outdated: old } });
    assert.equal(box().hidden, false);
    assert.equal(box().textContent, old.text + old.fix.label);
    l.send({ type: "frame", frame: idle() });
    assert.equal(box().hidden, true);
    assert.equal(box().textContent, "");
  });

  // Plan 4.7b, item 28: Problems says the sentence in its own critical block, so the header's line hides on that tab
  // (also when the sentence is unchanged) and comes back on the others.
  it("hides on the Problems tab, which shows the sentence itself, and comes back on other tabs", () => {
    const l = load(idle());
    l.send({ type: "init", section: "audit", tabs: [...TABS, { id: "problems", label: "Problems", count: null }], active: "issues",
      frame: { ...idle(), outdated: old }, dev: false, features: {}, strings: kitStrings() });
    const box = () => l.fresh().parentNode!.parentNode!.parentNode!.findAll((e) => e.classList.contains("screen-outdated"))[0];
    assert.equal(box().hidden, false);
    l.send({ type: "activate", tab: "problems" });
    assert.equal(box().hidden, true);
    // The same frame again (unchanged shape) keeps it hidden on Problems.
    l.send({ type: "frame", frame: { ...idle(), outdated: old } });
    assert.equal(box().hidden, true);
    l.send({ type: "activate", tab: "issues" });
    assert.equal(box().hidden, false);
  });
});
