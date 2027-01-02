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

import { blueButtons, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

/** A view model with two projects: b first and on, then the open project a, off. */
function view(over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    status: "ok", prereq: null, checkedAt: "2026-12-04T10:00:00Z", error: null, lastGood: false, retrying: false, busy: null, note: null,
    idleOn: false, idleBlocked: false, canOpen: true,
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
  /** A later state for the same mounted tab, with its deferred work (focus restore) run. */
  const update = (next: Record<string, unknown>) => { send({ type: "tab", tab: "projects", state: next, version: 2 }); win.advance(1); };
  const byLabel = (label: string) => screen.findAll((e) => e.tagName === "button" && e.getAttribute("aria-label") === label);
  const buttons = (text: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === text);
  const last = () => posted[posted.length - 1];
  return { screen, posted, byLabel, buttons, last, update, doc };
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
      assert.ok(blueButtons(d.screen).length <= 1, JSON.stringify(s).slice(0, 80));
      assert.ok(!/projects\.[a-z_]+\.[a-z_]/.test(d.screen.textContent), "a string id shows: " + d.screen.textContent.slice(0, 200));
    }
  });

  it("the switch, the arrows and Open send their ops by project name; the open project has no Open", () => {
    const d = show(view());
    assert.match(d.screen.textContent, /2 projects · 1 with Background on/);
    d.byLabel("Background for a")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "projects", op: "include", args: { name: "a", on: true } });
    /** The row's "..." menu, where the order is changed: one of its entries. */
    const entry = (name: string, words: string) => {
      d.byLabel("Change the order of " + name)[0].click();
      const found = d.doc.body.findAll((e) => e.classList.contains("kit-menu-item") && e.textContent === words)[0];
      assert.ok(found, words);
      return found;
    };
    entry("a", "Move a up").click();
    assert.deepEqual(d.last(), { type: "op", tab: "projects", op: "move", args: { name: "a", direction: "up" } });
    // The first row cannot move up and the last cannot move down.
    assert.equal(entry("b", "Move b up").disabled, true);
    assert.equal(entry("a", "Move a down").disabled, true);
    assert.equal(d.byLabel("Open Project a in a new window").length, 0);
    d.byLabel("Open Project b in a new window")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "projects", op: "open", args: { name: "b" } });
  });

  it("says nothing per card while a job waits, shows no On/Off word, and names the switch for screen readers", () => {
    const d = show(view({ idleOn: true, rows: [
      { name: "b", folder: "D:\\src\\b", rank: 1, on: true, here: false, canUp: false, canDown: false, idle: "waiting" },
    ] }));
    // The intro sentence already says idle translation; the card does not repeat the waiting state.
    assert.doesNotMatch(d.screen.textContent, /Waiting for the PC/);
    assert.equal(d.screen.findAll((e) => e.tagName === "span" && (e.textContent === "On" || e.textContent === "Off")).length, 0);
    const sw = d.byLabel("Background for b")[0];
    assert.equal(sw.getAttribute("role"), "switch");
    assert.equal(sw.getAttribute("aria-checked"), "true");
    assert.match(sw.getAttribute("title") || "", /while the PC is idle/);
    assert.equal(d.buttons("Open Project").length, 1);
  });

  it("idle runs off are said neutrally with Open Background Helper; a blocked project offers Open beside its reason", () => {
    const off = show(view());
    off.buttons("Open Background Helper")[0].click();
    assert.deepEqual(off.last(), { type: "switchTab", tab: "helper" });
    const blocked = show(view({ idleOn: true,
      rows: [{ name: "c", folder: "D:\\c", rank: 1, on: true, here: false, canUp: false, canDown: false, idle: "blocked_changes" }] }));
    assert.match(blocked.screen.textContent, /Changes to this project are not allowed/);
    // One Open only: the one beside the warning.
    assert.equal(blocked.byLabel("Open Project c in a new window").length, 1);
    assert.equal(blocked.buttons("Open Background Helper").length, 0);
  });

  it("a refused save says why in its row with Try Again, which repeats the click", () => {
    const d = show(view({ note: { name: "a", code: "refused", text: "The list file is damaged.", logRef: null,
      retry: { op: "include", args: { name: "a", on: true } } } }));
    assert.match(d.screen.textContent, /Not saved\. The list file is damaged\./);
    d.buttons("Try Again")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "projects", op: "include", args: { name: "a", on: true } });
  });

  it("this window's unreadable project offers Open Languages, not a new window of the same folder", () => {
    const d = show(view({ idleOn: true,
      rows: [{ name: "a", folder: "D:\\a", rank: 1, on: true, here: true, canUp: false, canDown: false, idle: "blocked_unreadable" }] }));
    assert.equal(d.byLabel("Open Project a in a new window").length, 0);
    d.buttons("Open Languages")[0].click();
    assert.deepEqual(d.last(), { type: "command", command: "saropaTranslate.openScreen", args: ["languages", { section: "files" }] });
  });

  it("says once that idle runs cannot start, with Open Background Helper", () => {
    const d = show(view({ idleOn: true, idleBlocked: true }));
    assert.match(d.screen.textContent, /Projects with Background on cannot be translated while the PC is idle\./);
    d.buttons("Open Background Helper")[0].click();
    assert.deepEqual(d.last(), { type: "switchTab", tab: "helper" });
  });

  it("with Python or the tool files missing it offers Open Engine instead of a skeleton", () => {
    const d = show(view({ status: "unavailable", prereq: "no_python", rows: [] }));
    d.buttons("Open Engine")[0].click();
    assert.deepEqual(d.last(), { type: "switchTab", tab: "engines" });
  });

  it("a failed reread labels the last good check, names no missing log, and shows Trying", () => {
    const d = show(view({ lastGood: true, error: { line: "x", logRef: null } }));
    assert.match(d.screen.textContent, /Last good check/);
    assert.doesNotMatch(d.screen.textContent, /open the log/);
    d.update(view({ lastGood: true, retrying: true, error: { line: "x", logRef: null } }));
    assert.equal(d.buttons("Trying...")[0].disabled, true);
    assert.equal(d.buttons("Try Again").length, 0);
  });

  it("shows Saving on the moving row and gives the keyboard back to its row after the redraws", () => {
    const d = show(view());
    d.byLabel("Change the order of a")[0].focus();
    d.update(view({ busy: { name: "a", what: "move" } }));
    assert.match(d.screen.textContent, /Saving\.\.\./);
    // The keyboard stays in a's row, on the menu button it was on.
    d.update(view({ rows: [
      { name: "a", folder: "D:\\src\\a", rank: 1, on: false, here: true, canUp: false, canDown: true, idle: null },
      { name: "b", folder: "D:\\src\\b", rank: 2, on: true, here: false, canUp: true, canDown: false, idle: null },
    ] }));
    assert.equal(d.doc.activeElement?.getAttribute("aria-label"), "Change the order of a");
  });

  it("an empty list says how a project is added, with Open Folder", () => {
    const d = show(view({ rows: [] }));
    assert.match(d.screen.textContent, /No projects yet/);
    d.buttons("Open Folder")[0].click();
    assert.deepEqual(d.last(), { type: "command", command: "vscode.openFolder" });
  });

  // Fix: the switch flipped and disabled itself on click; a refusal (or an unchanged answer) sent a state that redrew
  // nothing, so it stayed flipped and disabled with "Saving" beside it.
  it("a switch the tool left unchanged flips back to its saved value, is enabled again and says nothing changed", () => {
    const d = show(view());
    const sw = d.byLabel("Background for a")[0];
    sw.click();
    assert.equal(sw.getAttribute("aria-checked"), "true");
    assert.equal(sw.disabled, true);
    d.update(view());
    assert.equal(sw.getAttribute("aria-checked"), "false", "back to the saved value");
    assert.equal(sw.disabled, false, "enabled for a retry");
    assert.match(d.screen.textContent, /Nothing was changed/);
    // The retry is one click away and sends the same op again.
    sw.click();
    assert.deepEqual(d.last(), { type: "op", tab: "projects", op: "include", args: { name: "a", on: true } });
  });

  it("draws a neutral Running badge only on the row whose job runs, with its current item", () => {
    const rows = [
      { name: "b", folder: "D:\\src\\b", rank: 1, on: true, here: false, canUp: false, canDown: true, idle: null, running: true, runningItem: "Hallo: greeting" },
      { name: "a", folder: "D:\\src\\a", rank: 2, on: false, here: true, canUp: true, canDown: false, idle: null, running: false, runningItem: null },
    ];
    const s = show(view({ rows }));
    const badges = s.screen.findAll((e) => e.getAttribute("class") === "projects-running");
    assert.deepEqual(badges.map((b) => b.textContent), ["Running"]);
    assert.ok(s.screen.textContent.includes("Hallo: greeting"));
    // Neutral info: no status icon or warning marker rides on the badge, so it needs no fix button.
    assert.equal(s.screen.findAll((e) => /attention|problem/.test(e.getAttribute("class") || "")).length, 0);
  });
});

describe("projects screen: warnings and their fixes", () => {
  /** One row in the given idle state. */
  const one = (over: Record<string, unknown>) => view({ idleOn: true,
    rows: [{ name: "b", folder: "D:\\src\\b", rank: 1, on: true, here: false, canUp: false, canDown: false, ...over }] });

  it("draws Allow Changes for a blocked row and no button for a read-only one", () => {
    const blocked = show(one({ idle: "blocked_changes", allow: { allowed: false, token: "t1" } }));
    assert.equal(blocked.buttons("Allow Changes").length, 1);
    const readOnly = show(one({ idle: "read_only" }));
    assert.equal(readOnly.buttons("Allow Changes").length, 0);
    assert.ok(readOnly.screen.textContent.includes("nothing needs doing"));
  });

  it("says why a read failed, with the file and Check Again", () => {
    const s = show(one({ idle: "blocked_unreadable", problem: { noSettings: false, reason: "bad key",
      file: { name: "x.json", ref: "r9" } } }));
    assert.ok(s.screen.textContent.includes("bad key"));
    assert.equal(s.buttons("Open x.json").length, 1);
    assert.equal(s.buttons("Check Again").length, 1);
  });
});

