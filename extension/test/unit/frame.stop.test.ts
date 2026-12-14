/*
 * The header's Stop and its stopped line (dashboard/js/screens/frame.js paintFreshness). A running check shows Stop
 * beside its activity words; a click sends stopCheck with no confirm. After a stop the header says in plain words
 * that the check was stopped, that nothing changed and that Check Again runs it, with no error icon and no failure
 * line. Isolation (repo rule 2): only repository files are read; everything runs in the fake DOM.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { parseFromScreen } from "../../src/screens/protocol";
import { FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

const NOW = new Date(2026, 11, 1, 14, 5, 0).getTime();
const CHECKED = new Date(NOW - 2 * 60_000).toISOString();
const STOPPED_AT = new Date(NOW - 5_000).toISOString();
const TABS = [{ id: "issues", label: "Issues", count: null }];

/** One loaded screen that records what the page posts to the extension. */
function load(frame: object) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const holder = win.document.createElement("div");
  holder.setAttribute("id", "screen");
  win.document.body.appendChild(holder);
  const posted: { type: string }[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: { type: string }) => { posted.push(m); }, getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  (win.SaropaKit as { setNow(f: () => number): void }).setNow(() => NOW);
  win.advance(0);
  const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8")) as Record<string, string>;
  win.emit("message", JSON.parse(JSON.stringify({ type: "init", section: "audit", tabs: TABS, active: "issues", frame, dev: false, features: {}, strings })));
  const fresh = () => holder.findAll((e) => e.classList.contains("screen-fresh"))[0];
  const button = (label: string) => fresh().findAll((e) => e.tagName === "button" && e.textContent.includes(label))[0];
  return { fresh, button, posted };
}

const base = { project: null, run: null, tabs: [] };
const busy = { ...base, checkedAt: CHECKED, rechecking: { label: "Checking: Progress over time", since: new Date(NOW - 3_754_000).toISOString() } };
const stopped = { ...base, checkedAt: CHECKED, rechecking: null, stopped: { name: "Progress over time", at: STOPPED_AT } };

describe("header Stop", () => {
  it("a running check shows Stop beside its words; one click sends stopCheck, with no confirm", () => {
    const l = load(busy);
    assert.ok(l.fresh().textContent.includes("Checking: Progress over time"));
    const stop = l.button("Stop");
    assert.ok(stop, "Stop control drawn");
    stop.click();
    // Compared as JSON: the page runs in another realm, so its objects are not reference-equal.
    assert.equal(JSON.stringify(l.posted.filter((m) => m.type === "stopCheck")), JSON.stringify([{ type: "stopCheck" }]));
  });

  it("no Stop while nothing runs", () => {
    const l = load({ ...base, checkedAt: CHECKED, rechecking: null });
    assert.equal(l.button("Stop"), undefined);
  });

  it("after a stop the header says what happened, that nothing changed, and offers Check Again that reruns it", () => {
    const l = load(stopped);
    const text = l.fresh().textContent;
    assert.ok(text.includes("Stopped: Progress over time"), text);
    assert.ok(text.includes("Nothing was changed"), "plain words: no damage, last result stays");
    // Not an error: no failure line, no alert role, no error icon.
    assert.ok(!text.includes("Check failed"));
    assert.equal(l.fresh().findAll((e) => e.classList.contains("screen-failed")).length, 0);
    assert.equal(l.fresh().findAll((e) => e.getAttribute("role") === "alert").length, 0);
    // The fix is in the same line.
    const again = l.button("Check Again");
    assert.ok(again, "fix button present");
    again.click();
    assert.ok(l.posted.some((m) => m.type === "refresh"));
    assert.equal(l.button("Stop"), undefined);
  });
});

describe("stopCheck message", () => {
  it("is accepted from the page and carries nothing else", () => {
    assert.deepEqual(parseFromScreen({ type: "stopCheck", junk: 1 }), { type: "stopCheck" });
  });
});
