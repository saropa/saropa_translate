/*
 * Translate > Finish screen (dashboard/js/screens/tabs/finish.js) in the fake DOM: what each state draws, the
 * one primary button, and what each click sends.
 *
 * Isolation: only repository files are read; nothing is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

/** A view model with one French file changed, on branch main. */
function view(over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    status: "ok", checkedAt: "2026-12-04T10:00:00Z", error: null, lastGood: false, branch: "main",
    files: [{ path: "lib/l10n/app_fr.arb", change: "modified", language: "French", ticked: true }],
    history: [{ path: ".saropa-translate/levels.jsonl", change: "modified", language: null, ticked: false }],
    message: "Update translations: French", busy: null, note: null, last: null, push: null,
    settings: { commitAfterReview: false, pushAfterCommit: false, canSave: true }, auto: null, ...over,
  };
}

/** The screen booted on the Translate section with Finish active, then given one state. */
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
  const strings = Object.assign({}, ...["kit", "finish"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  win.advance(0);
  const send = (msg: unknown) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "run", tabs: [{ id: "finish", label: "Finish", count: null }], active: "finish",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings });
  send({ type: "tab", tab: "finish", state, version: 1 });
  const buttons = (label: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === label);
  /** Primary buttons not hidden by themselves or a parent. */
  const primaries = () => screen.findAll((e) => e.classList.contains("btn-primary")).filter((e) => {
    for (let at: FakeElement | null = e; at; at = at.parentNode) {
      if (at.hidden) { return false; }
    }
    return true;
  });
  const last = () => posted[posted.length - 1];
  return { screen, posted, buttons, primaries, last };
}

describe("finish screen", () => {
  it("every state draws with at most one primary and no raw string id", () => {
    const states = [view(), view({ files: [], history: [] }), view({ status: "no_folder" }), view({ status: "no_host" }),
      view({ status: "no_git" }), view({ status: "no_repo" }), view({ status: "failed", error: { line: "Git could not read this project.", logRef: null } }),
      view({ last: { sha: "abc1234", message: "m", files: 1, at: "2026-12-04T10:00:00Z", auto: true, pushed: false, pushError: "rejected", canUndo: true },
        push: { target: "origin/main", ahead: 1 } }),
      view({ auto: { waiting: { count: 3, languages: ["French"] }, failed: null } }), view({ auto: { waiting: null, failed: "hook said no" } })];
    for (const s of states) {
      const d = show(s);
      assert.ok(d.primaries().length <= 1, JSON.stringify(s).slice(0, 80));
      assert.ok(!/finish\.[a-z_]+\.[a-z_]/.test(d.screen.textContent), "a string id shows: " + d.screen.textContent.slice(0, 200));
    }
  });

  it("Commit is the primary, names the ticked count and sends the message with the ticked paths", () => {
    const d = show(view());
    assert.deepEqual(d.primaries().map((b) => b.textContent), ["Commit 1 Translation File"]);
    d.primaries()[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "commit",
      args: { message: "Update translations: French", paths: ["lib/l10n/app_fr.arb"] } });
  });

  it("Show Changes, a tick and Open Source Control send their own messages", () => {
    const d = show(view());
    d.buttons("Show Changes")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "diff", args: { path: "lib/l10n/app_fr.arb" } });
    d.buttons("Open Source Control")[0].click();
    assert.deepEqual(d.last(), { type: "command", command: "workbench.view.scm" });
    const box = d.screen.findAll((e) => e.tagName === "input" && e.getAttribute("aria-label") === "Include lib/l10n/app_fr.arb in the commit")[0];
    box.checked = false;
    box.fire("change");
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "tick", args: { path: "lib/l10n/app_fr.arb", on: false } });
  });

  it("with nothing left to commit, Push is the primary and Undo Commit is beside it", () => {
    const d = show(view({ files: [], history: [], push: { target: "origin/main", ahead: 1 },
      last: { sha: "abc1234", message: "m", files: 1, at: "2026-12-04T10:00:00Z", auto: false, pushed: false, pushError: null, canUndo: true } }));
    assert.deepEqual(d.primaries().map((b) => b.textContent), ["Push to origin/main"]);
    d.buttons("Undo Commit")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "undo", args: null });
  });

  it("a failed push shows git's words with Push Again; no remote names where to add one", () => {
    const failed = show(view({ push: { target: "origin/main", ahead: 1 }, note: { code: "push_failed", text: "rejected: fetch first" },
      last: { sha: "abc1234", message: "m", files: 1, at: "2026-12-04T10:00:00Z", auto: false, pushed: false, pushError: "rejected: fetch first", canUndo: true } }));
    assert.match(failed.screen.textContent, /The push failed: rejected: fetch first/);
    assert.equal(failed.buttons("Push Again").length, 1);
    const none = show(view({ push: { target: null, ahead: null } }));
    assert.match(none.screen.textContent, /no remote to push to/);
  });

  it("the switches save the project's choices; push says it needs the automatic commit", () => {
    const d = show(view());
    assert.match(d.screen.textContent, /Applies only when the automatic commit above is on/);
    const sw = d.screen.findAll((e) => e.getAttribute("role") === "switch");
    assert.equal(sw.length, 2);
    sw[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "setting", args: { key: "commitAfterReview", on: true } });
  });

  it("the automatic commit waiting for review offers Open Review", () => {
    const d = show(view({ settings: { commitAfterReview: true, pushAfterCommit: false, canSave: true },
      auto: { waiting: { count: 3, languages: ["French"] }, failed: null } }));
    assert.match(d.screen.textContent, /waits for review: 3 texts in French/);
    d.buttons("Open Review")[0].click();
    assert.deepEqual(d.last(), { type: "switchTab", tab: "review" });
  });
});
