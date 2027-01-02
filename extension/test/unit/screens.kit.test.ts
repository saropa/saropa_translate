/*
 * The editor screens' frame and UI kit (dashboard/screens.html, js/screens/{kit,frame,host}.js): the
 * header, tabs, run bar, the seven states, the kit components, contract C-B on the screen side, and
 * file guards (no raw colors, no inline styles or markup injection, every string in the catalog).
 *
 * The scripts run in the fake DOM in screens.html order, with fake timers and a fixed clock, so no
 * test waits on real time and no timer outlives its test.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

// The fixed "now" every test reads: Dec 1 2026, 2:05 PM in the test machine's zone.
const NOW = new Date(2026, 11, 1, 14, 5, 0).getTime();
const MIN = 60 * 1000;

/** The kit's English catalog. */
function kitStrings(): Record<string, string> {
  return JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8"));
}

/** The script files screens.html loads, in its order (so the template itself is what is tested). */
function screenScripts(): string[] {
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  return Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1]));
}

/** Everything a test needs from one loaded screen. */
interface Loaded {
  win: FakeWindow;
  posted: Record<string, unknown>[];
  screen: FakeElement;
  kit: Kit;
  /** Deliver one message from the extension. */
  send(msg: Record<string, unknown>): void;
}

/** The kit's API, loosely typed: the tests call into plain JavaScript. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Kit = Record<string, any>;

/** Load screens.html's scripts into a fake window; boot runs on the first advance. */
function load(options: { reduceMotion?: boolean; frames?: boolean; noChannel?: boolean } = {}): Loaded {
  const win = new FakeWindow();
  win.reduceMotion = Boolean(options.reduceMotion);
  win.useFakeTimers();
  // With frames, animation steps run on fake 16 ms timers; without, the kit applies values at once.
  if (options.frames) {
    win.requestAnimationFrame = (fn: () => void) => (win.setTimeout as (f: () => void, ms: number) => number)(fn, 16);
  }
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const screen = doc.createElement("div");
  screen.setAttribute("id", "screen");
  doc.body.appendChild(screen);
  const posted: Record<string, unknown>[] = [];
  let state: unknown = undefined;
  win.acquireVsCodeApi = () => ({
    postMessage: (msg: unknown) => { posted.push(JSON.parse(JSON.stringify(msg))); },
    getState: () => state,
    setState: (s: unknown) => { state = s; },
  });
  // noChannel: the page has no VS Code channel at all (host.js api() finds nothing to post to).
  if (options.noChannel) { win.acquireVsCodeApi = undefined; }
  runScripts(win, screenScripts());
  const kit = win.SaropaKit as Kit;
  kit.setNow(() => NOW);
  (win.SaropaI18n as { setStrings(s: Record<string, string>): void }).setStrings(kitStrings());
  win.advance(0);
  return { win, posted, screen, kit, send: (msg) => win.emit("message", JSON.parse(JSON.stringify(msg))) };
}

const TABS = [{ id: "issues", label: "Issues", count: null }, { id: "problems", label: "Problems", count: 162 },
  { id: "reports", label: "Reports", count: 0 }];
const FRAME = { project: { name: "my_app", folder: "D:\\src\\my_app" }, checkedAt: new Date(NOW - 2 * MIN).toISOString(),
  rechecking: null, run: null, tabs: [{ id: "problems", count: 162 }] };

/** A loaded screen after init for the Check section (id "audit"). */
function audit(options: { reduceMotion?: boolean; frames?: boolean; frame?: object; stub?: boolean } = {}): Loaded {
  const l = load(options);
  // The stub-state tests need a stub tab; Issues (a real tab) is replaced by a stub (W9: Overview is no tab any more).
  if (options.stub) {
    (l.win.SaropaScreen as { register(id: string, impl: object): void }).register("issues", l.kit.stubTab("rings"));
  }
  l.send({ type: "init", section: "audit", tabs: TABS, active: "issues", frame: options.frame || FRAME,
    dev: false, features: {}, strings: kitStrings() });
  return l;
}

const byClass = (root: FakeElement, name: string) => root.findAll((el) => el.classList.contains(name));
const one = (root: FakeElement, name: string) => {
  const found = byClass(root, name);
  assert.ok(found.length > 0, "no element with class " + name);
  return found[0];
};
const buttonsNamed = (root: FakeElement, label: string) =>
  root.findAll((el) => el.tagName === "button" && el.textContent === label);
const visible = (el: FakeElement) => {
  let at: FakeElement | null = el;
  while (at) {
    if (at.hidden) { return false; }
    at = at.parentNode;
  }
  return true;
};
const types = (l: Loaded) => l.posted.map((m) => m.type);

describe("screen boot and contract C-B", () => {
  it("shows skeleton rows before init, then says ready once", () => {
    const l = load();
    assert.deepEqual(types(l), ["ready"]);
    assert.ok(byClass(l.screen, "kit-skel").length > 0, "a blank page before init");
  });

  it("refuses messages outside the contract", () => {
    const l = audit();
    const screen = l.win.SaropaScreen as { send(m: object): boolean };
    assert.equal(screen.send({ type: "op", tab: "nowhere", op: "x", args: null }), false);
    assert.equal(screen.send({ type: "deleteEverything" }), false);
    assert.equal(screen.send({ type: "refresh" }), true);
    assert.ok(l.win.warnings.some((w) => w.includes("refused message")));
  });

  it("ignores init for an unknown section", () => {
    const l = load();
    l.send({ type: "init", section: "elsewhere", tabs: TABS, active: "issues", frame: FRAME });
    assert.ok(l.win.warnings.some((w) => w.includes("unknown section")));
  });
});

describe("Copy Path beside an opener", () => {
  it("a button marked copyPath comes with a Copy Path twin whose click sends the opener's own message with copy: true", () => {
    const l = audit();
    l.posted.length = 0;
    const pair = l.kit.button({ label: "Open Log", copyPath: true, onClick: () => (l.win.SaropaScreen as { send(m: object): void }).send({ type: "openRef", ref: "tok1" }) });
    l.screen.appendChild(pair);
    assert.equal(buttonsNamed(pair, "Open Log").length, 1);
    const twin = buttonsNamed(pair, "Copy Path")[0];
    assert.ok(twin, "no Copy Path button next to Open Log");
    twin.click();
    const sent = l.posted.filter((m) => m.type === "openRef");
    assert.equal(sent.length, 1);
    assert.equal(sent[0].ref, "tok1");
    assert.equal(sent[0].copy, true);
    // Icon-only twin: title and aria-label are "Copy Path"; the click swaps the icon to a check and a live status says
    // "Copied", then both go back (the sighted cue and the spoken one).
    assert.equal(twin.getAttribute("aria-label"), "Copy Path");
    assert.equal(twin.getAttribute("title"), "Copy Path");
    const glyph = () => twin.querySelectorAll(".codicon")[0];
    const status = () => pair.querySelectorAll(".kit-copy-status")[0];
    assert.ok(/codicon-check/.test(String(glyph().className)), "icon did not swap to check");
    assert.equal(status().textContent, "Copied");
    l.win.advance(2000);
    assert.ok(/codicon-copy/.test(String(glyph().className)), "icon did not swap back to copy");
    assert.equal(status().textContent, "");
    // The opener still opens: no copy flag.
    buttonsNamed(pair, "Open Log")[0].click();
    const opens = l.posted.filter((m) => m.type === "openRef");
    assert.equal(opens[1].copy, undefined);
  });

  it("the twin's accessible name carries the opener's own name, and a second click keeps its check for a full window", () => {
    const l = audit();
    l.posted.length = 0;
    const send = (m: object) => (l.win.SaropaScreen as { send(m: object): void }).send(m);
    const pair = l.kit.button({ label: "Open", ariaLabel: "Open report.md", copyPath: true, onClick: () => send({ type: "openRef", ref: "tok2" }) });
    l.screen.appendChild(pair);
    const twin = pair.querySelectorAll("button").filter((b: FakeElement) => b.getAttribute("title") === "Copy Path")[0];
    // Many rows on one screen: the name says which file's path the twin copies (the title stays short).
    assert.equal(twin.getAttribute("aria-label"), "Copy Path: Open report.md");
    const glyph = () => twin.querySelectorAll(".codicon")[0];
    twin.click();
    l.win.advance(1000);
    twin.click();
    // The first click's timer (due at 1.5 s) must not reset the icon 0.5 s after the second click.
    l.win.advance(1000);
    assert.ok(/codicon-check/.test(String(glyph().className)), "the first click's timer reset the second click's check");
    l.win.advance(1000);
    assert.ok(/codicon-copy/.test(String(glyph().className)), "icon did not swap back after the second window");
  });

  it("the twin drops any message but the opener's open, so it can never do the opener's other work", () => {
    const l = audit();
    l.posted.length = 0;
    const pair = l.kit.button({ label: "Open Log", copyPath: true, onClick: () => (l.win.SaropaScreen as { send(m: object): void }).send({ type: "op", tab: "issues", op: "write", args: null }) });
    l.screen.appendChild(pair);
    const twin = buttonsNamed(pair, "Copy Path")[0];
    twin.click();
    assert.equal(l.posted.filter((m) => m.type === "op").length, 0);
    // Nothing was sent to copy: the live status says so (the icon shows a cross), never silence.
    assert.equal(pair.querySelectorAll(".kit-copy-status")[0].textContent, "Not copied");
  });
});

describe("Copy Path is icon-only everywhere", () => {
  /** The label of a Copy Path button must be the visually hidden one: a visible text label fails here. */
  const assertIconOnly = (twin: FakeElement) => {
    assert.equal(twin.getAttribute("title"), "Copy Path");
    assert.ok(/^Copy Path/.test(String(twin.getAttribute("aria-label"))), "no Copy Path aria-label");
    // Hide nothing: the label stays in the DOM, but only as the visually hidden .kit-copy-label (css/screens.css).
    const label = twin.querySelectorAll(".btn-label")[0];
    assert.ok(label.classList.contains("kit-copy-label"), "the Copy Path text label is visible");
    assert.ok(/codicon-copy/.test(String(twin.querySelectorAll(".codicon")[0].className)), "no copy icon");
  };

  it("the opener's twin is icon-only", () => {
    const l = audit();
    const pair = l.kit.button({ label: "Open Log", copyPath: true, onClick: () => undefined });
    assertIconOnly(buttonsNamed(pair, "Copy Path")[0]);
  });

  it("a copy fix that copies a path (isPath) is the icon-only Copy Path: check on success, cross and the path line on refusal", async () => {
    // Regression: Problems cards drew a text "Copy Path" button through fixButton, so only the opener twin was quiet.
    const l = audit();
    const fix = l.kit.fixButton({ label: "Copy Path", isPath: true, copy: "D:/data/failed.md" }, {});
    l.screen.appendChild(fix);
    const twin = fix.querySelectorAll("button")[0];
    assertIconOnly(twin);
    // No clipboard: the cross, "Not copied", and the path on its own line to select.
    twin.click();
    assert.ok(/codicon-close/.test(String(twin.querySelectorAll(".codicon")[0].className)), "refusal did not show the cross");
    assert.equal(fix.querySelectorAll(".kit-copy-status")[0].textContent, "Not copied");
    assert.equal(fix.querySelectorAll(".kit-path")[0].textContent, "D:/data/failed.md");
    // A working clipboard: the check and "Copied".
    const written: string[] = [];
    (l.win as unknown as { navigator: unknown }).navigator = { clipboard: { writeText: (s: string) => { written.push(s); return Promise.resolve(); } } };
    twin.click();
    await Promise.resolve();
    assert.deepEqual(written, ["D:/data/failed.md"]);
    assert.ok(/codicon-check/.test(String(twin.querySelectorAll(".codicon")[0].className)), "success did not show the check");
    assert.equal(fix.querySelectorAll(".kit-copy-status")[0].textContent, "Copied");
  });

  it("a copy fix that copies a command (not a path) keeps its text label", () => {
    const l = audit();
    const fix = l.kit.fixButton({ label: "Copy Command", copy: "pip install x" }, {});
    assert.equal(buttonsNamed(fix, "Copy Command").length, 1);
  });
});

describe("the last-log Copy Path of Overview and Problems", () => {
  // Item 7 of the closing fixes: the "newest repair log" button is an opener that sends a hub COMMAND (not an openRef), so
  // its twin must still swap the icon to a check when the command message was posted with copy:true, and to a cross when
  // nothing was sent. The extension maps the command to its copy twin (protocol.ts COPY_TWIN_COMMANDS).
  const COMMAND = "saropaTranslate.openLastRepairLog";

  it("sends the same command with copy: true, shows the check, then the cross when nothing is sent", () => {
    const l = audit();
    l.posted.length = 0;
    const send = (m: object) => (l.win.SaropaScreen as { send(m: object): boolean }).send(m);
    // Built exactly as overview.js and problems.js build it (copyPath: true, onClick sends the command).
    const pair = l.kit.button({ copyPath: true, label: "Last Repair Log", icon: "output", busyOnClick: false,
      onClick: () => send({ type: "command", command: COMMAND }) });
    l.screen.appendChild(pair);
    const twin = buttonsNamed(pair, "Copy Path")[0];
    twin.click();
    const sent = l.posted.filter((m) => m.type === "command");
    assert.equal(sent.length, 1);
    assert.equal(sent[0].command, COMMAND);
    assert.equal(sent[0].copy, true);
    assert.ok(/codicon-check/.test(String(twin.querySelectorAll(".codicon")[0].className)), "icon did not swap to the check");
    assert.equal(pair.querySelectorAll(".kit-copy-status")[0].textContent, "Copied");
    // A handler that sends nothing (a refused message) shows the cross, never a silent click.
    const none = l.kit.button({ copyPath: true, label: "Last Repair Log", busyOnClick: false, onClick: () => undefined });
    l.screen.appendChild(none);
    const noneTwin = buttonsNamed(none, "Copy Path")[0];
    noneTwin.click();
    assert.ok(/codicon-close/.test(String(noneTwin.querySelectorAll(".codicon")[0].className)), "icon did not swap to the cross");
  });

  it("overview.js and problems.js build every last-log button through copyPath: true, and the command has a copy twin", async () => {
    for (const file of ["overview.js", "problems.js"]) {
      const source = fs.readFileSync(path.join(DASHBOARD, "js", "screens", "tabs", file), "utf8");
      const calls = source.split("\n").filter((line) => line.includes("overview.card.repairs.last_log"));
      assert.ok(calls.length > 0, file + " has no last-log button");
      // The label line opens a kit.button with copyPath: true; a hand-built button would not carry it.
      calls.forEach((line) => assert.match(line, /kit\.button\(\{ copyPath: true,/, file + ": " + line.trim()));
      assert.match(source, /ctx\.command\("saropaTranslate\.openLastRepairLog"\)/, file);
    }
    const { COPY_TWIN_COMMANDS } = await import("../../src/screens/protocol");
    assert.equal(COPY_TWIN_COMMANDS[COMMAND], "saropaTranslate.copyLastRepairLogPath");
  });
});

describe("Copy Path without a channel", () => {
  it("with no VS Code channel the twin shows Not copied, never Copied", () => {
    // Regression: host.js marked the copy as sent before the channel check, so a page with no channel still read
    // "Copied". The mark is now set only after the message was posted.
    const l = load({ noChannel: true });
    const send = (m: object) => (l.win.SaropaScreen as { send(m: object): boolean }).send(m);
    const pair = l.kit.button({ label: "Open Log", copyPath: true, onClick: () => send({ type: "openRef", ref: "tok1" }) });
    l.screen.appendChild(pair);
    buttonsNamed(pair, "Copy Path")[0].click();
    assert.equal(pair.querySelectorAll(".kit-copy-status")[0].textContent, "Not copied");
    assert.ok(/codicon-close/.test(String(buttonsNamed(pair, "Copy Path")[0].querySelectorAll(".codicon")[0].className)), "icon is not the cross");
    assert.ok(l.win.warnings.some((w) => w.includes("no VS Code channel")), "the missing channel was not warned about");
  });
});

describe("header", () => {
  it("says Saropa Translate, the section, the project and how fresh the data is", () => {
    const l = audit();
    const head = one(l.screen, "screen-head");
    assert.ok(head.textContent.startsWith("Saropa Translate·Check"), head.textContent);
    assert.equal(one(head, "screen-project").textContent, "my_app");
    assert.equal(one(head, "screen-project").getAttribute("title"), "D:\\src\\my_app");
    assert.equal(one(head, "screen-fresh").textContent, "Checked 2 min ago");
  });

  it("shows only the step and counts while rechecking, without the last check time", () => {
    const l = audit();
    l.send({ type: "frame", frame: { ...FRAME, rechecking: { label: "Reading German", done: 3, total: 8 } } });
    const fresh = one(l.screen, "screen-fresh").textContent;
    assert.equal(fresh, "Reading German (3 of 8)Stop");
  });

  it("shows the step on a first check, and says when nothing was checked yet", () => {
    const l = audit({ frame: { ...FRAME, checkedAt: null, rechecking: { label: "Reading files" } } });
    assert.equal(one(l.screen, "screen-fresh").textContent, "Reading filesStop");
    l.send({ type: "frame", frame: { ...FRAME, checkedAt: null } });
    assert.equal(one(l.screen, "screen-fresh").textContent, "Not checked yet");
  });

  it("first-check cards say Will check when this window is in front as neutral info, from the frame alone", () => {
    const l = audit({ frame: { ...FRAME, checkedAt: null } });
    const card = l.kit.firstCheck("list", null);
    l.screen.appendChild(card.node);
    const line = () => one(card.node, "kit-first-line");
    assert.equal(one(card.node, "kit-first-text").textContent, "Checking for the first time...");
    assert.equal(byClass(line(), "kit-status").length, 1);
    // The frame says the check is held: neutral words, no status icon, no pulsing rows.
    l.send({ type: "frame", frame: { ...FRAME, checkedAt: null, waitingForFocus: true } });
    assert.equal(one(card.node, "kit-first-text").textContent, "Will check when this window is in front");
    assert.equal(byClass(line(), "kit-status").length, 0);
    assert.equal(line().classList.contains("kit-framed"), false);
    assert.ok(one(card.node, "kit-skeleton").hidden);
    // The project check's card names the project instead, once nothing is held.
    l.send({ type: "frame", frame: { ...FRAME, checkedAt: null, checkingProject: true } });
    assert.equal(one(card.node, "kit-first-text").textContent, "Checking this project for the first time.");
    assert.equal(byClass(line(), "kit-status").length, 1);
    l.send({ type: "frame", frame: { ...FRAME, checkedAt: null } });
    assert.equal(one(card.node, "kit-first-text").textContent, "Checking for the first time...");
  });

  it("says No folder open without a project, and never offers to choose one", () => {
    const l = audit({ frame: { ...FRAME, project: null } });
    assert.equal(one(l.screen, "screen-project").textContent, "No folder open");
    assert.equal(l.screen.findAll((el) => el.tagName === "select" || el.tagName === "input").length, 0);
  });

  it("moves relative times on by itself", () => {
    const l = audit();
    l.kit.setNow(() => NOW + 60 * MIN);
    l.win.advance(30 * 1000);
    assert.equal(one(l.screen, "screen-fresh").textContent, "Checked 1 hour ago");
  });

  it("Refresh shows its word beside the icon, and the word is its accessible name", () => {
    const l = audit();
    const refresh = one(l.screen, "screen-refresh");
    assert.equal(refresh.textContent, "Refresh");
    assert.equal(refresh.getAttribute("aria-label"), "Refresh");
    assert.equal(refresh.getAttribute("title"), "Check again now");
  });

  it("Refresh asks for a check and turns at once until the check starts", () => {
    const l = audit();
    const refresh = one(l.screen, "screen-refresh");
    refresh.click();
    assert.equal(l.posted.at(-1)?.type, "refresh");
    assert.ok(refresh.classList.contains("is-busy"));
    l.send({ type: "frame", frame: { ...FRAME, rechecking: { label: "Reading" } } });
    assert.ok(!refresh.classList.contains("is-busy"));
  });
});

describe("tabs", () => {
  it("draws VS Code tabs with a badge only for counts above zero", () => {
    const l = audit();
    const tabs = l.screen.findAll((el) => el.getAttribute("role") === "tab");
    assert.deepEqual(tabs.map((t) => t.getAttribute("data-tab")), ["issues", "problems", "reports"]);
    const badge = (i: number) => one(tabs[i], "screen-tab-badge");
    assert.equal(badge(1).textContent, "162");
    assert.ok(visible(badge(1)));
    assert.ok(!visible(badge(0)) && !visible(badge(2)), "no badge for none or zero");
    assert.equal(tabs[1].getAttribute("aria-label"), "Problems, 162 need attention");
    assert.equal(tabs[0].getAttribute("aria-selected"), "true");
    assert.equal(tabs[0].getAttribute("tabindex"), "0");
    assert.equal(tabs[1].getAttribute("tabindex"), "-1");
  });

  it("a click switches the panel at once and tells the extension", () => {
    const l = audit();
    const tab = l.screen.findAll((el) => el.getAttribute("data-tab") === "problems" && el.tagName === "button")[0];
    tab.click();
    assert.deepEqual(l.posted.at(-1), { type: "switchTab", tab: "problems" });
    const panels = l.screen.findAll((el) => el.getAttribute("role") === "tabpanel");
    assert.deepEqual(panels.map((p) => p.hidden), [true, false, true]);
  });

  it("arrow keys move between tabs; activate from the extension does not echo back", () => {
    const l = audit();
    const tabs = l.screen.findAll((el) => el.getAttribute("role") === "tab");
    const event = tabs[0].fire("keydown", { key: "ArrowRight" });
    assert.ok(event.defaultPrevented);
    assert.equal(l.win.document.activeElement, tabs[1]);
    assert.deepEqual(l.posted.at(-1), { type: "switchTab", tab: "problems" });
    const before = l.posted.length;
    l.send({ type: "activate", tab: "reports" });
    assert.equal(tabs[2].getAttribute("aria-selected"), "true");
    assert.equal(l.posted.length, before);
  });

  it("counts follow frame messages", () => {
    const l = audit();
    l.send({ type: "frame", frame: { ...FRAME, tabs: [{ id: "problems", count: 0 }, { id: "reports", count: 3 }] } });
    const tabs = l.screen.findAll((el) => el.getAttribute("role") === "tab");
    assert.ok(!visible(one(tabs[1], "screen-tab-badge")));
    assert.equal(one(tabs[2], "screen-tab-badge").textContent, "3");
  });
});

describe("run bar", () => {
  const RUN = { id: "r1", tab: "issues", label: "Checking the project", phase: "running", step: "Checking German",
    item: "German: appTitleCount", done: 3, total: 8, percent: 38, startedAt: new Date(NOW - 41 * 1000).toISOString() };

  it("is hidden without a run", () => {
    const l = audit();
    assert.ok(one(l.screen, "run-bar").hidden);
  });

  // Activity plan surfaces 5 and 6: the run bar is one line; progress, pace and controls are on Activity only.
  it("a running run is one line with Show in Activity: no bar, count, elapsed, pace or control", () => {
    const l = audit();
    l.send({ type: "frame", frame: { ...FRAME, run: { ...RUN, pausable: true, languages: 3, speed: { texts: 9, words: 90, ms: 60000 } } } });
    const bar = one(l.screen, "run-bar");
    assert.ok(!bar.hidden);
    assert.equal(one(bar, "run-label").textContent, "Checking the project: running.");
    assert.equal(bar.findAll((n) => (n.getAttribute("class") || "").includes("kit-bar")).length, 0);
    for (const word of ["Stop", "Pause", "Pause After This Language", "Keep Going", "Resume"]) {
      assert.equal(buttonsNamed(l.screen, word).filter(visible).length, 0, word);
    }
    assert.ok(!/3 of 8|38%|Elapsed|words a minute|Measuring/.test(bar.textContent), bar.textContent);
    assert.ok(one(bar, "kit-spinner"));
    buttonsNamed(bar, "Show in Activity")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "activity" });
    assert.equal(one(l.screen, "sr-only").textContent, "Started: Checking the project");
  });

  // Activity plan Step 5: a translation in the helper's line says so until the helper starts it.
  it("a run waiting in the helper's line says it was added to the line", () => {
    const l = audit();
    l.send({ type: "frame", frame: { ...FRAME, run: { ...RUN, waiting: true, jobId: "j1" } } });
    assert.equal(one(one(l.screen, "run-bar"), "run-label").textContent, "Checking the project: added to the Activity queue.");
    l.send({ type: "frame", frame: { ...FRAME, run: { ...RUN, waiting: false, jobId: "j1" } } });
    assert.equal(one(one(l.screen, "run-bar"), "run-label").textContent, "Checking the project: running.");
  });

  it("a finished run turns into its summary with Open Log, and no Show in Activity", () => {
    const l = audit();
    l.send({ type: "frame", frame: { ...FRAME, run: RUN } });
    l.send({ type: "frame", frame: { ...FRAME, run: { ...RUN, phase: "done", summary: "Check finished: 162 broken, 51 missing",
      log: "reports\\20261201_140500_saropa_translate.log", endedAt: new Date(NOW).toISOString() } } });
    const bar = one(l.screen, "run-bar");
    assert.ok(bar.classList.contains("phase-done"));
    assert.equal(one(bar, "run-label").textContent, "Check finished: 162 broken, 51 missing");
    buttonsNamed(bar, "Open Log")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "openLog", runId: "r1" });
    assert.ok(!l.posted.some((m) => JSON.stringify(m).includes("saropa_translate.log")), "the screen never sends a path");
    assert.equal(one(l.screen, "sr-only").textContent, "Check finished: 162 broken, 51 missing");
  });

  // Why: a clean finish with no summary once left a blank result, so the click showed no confirmation.
  it("a clean finish without a summary says Done, never blank", () => {
    const l = audit();
    l.send({ type: "frame", frame: { ...FRAME, run: { ...RUN, phase: "done", endedAt: new Date(NOW).toISOString() } } });
    assert.equal(one(one(l.screen, "run-bar"), "run-label").textContent, "Done");
  });

  it("a paused run is one line pointing to Activity, where Resume is; the run line does not repeat it", () => {
    const l = audit();
    const paused = { ...RUN, phase: "paused", label: "Translating Urdu", pausable: true };
    l.send({ type: "frame", frame: { ...FRAME, run: paused, paused } });
    assert.ok(one(l.screen, "run-bar").hidden);
    const box = one(l.screen, "run-paused");
    assert.ok(!box.hidden);
    assert.equal(one(box, "run-label").textContent, "Translating Urdu: paused. Resume it on Activity.");
    assert.equal(buttonsNamed(l.screen, "Resume").filter(visible).length, 0);
    buttonsNamed(box, "Show in Activity")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "activity" });
  });

  it("a failed run is marked; Close hides its summary until the next run", () => {
    const l = audit();
    l.send({ type: "frame", frame: { ...FRAME, run: { ...RUN, phase: "failed", log: "reports\\x.log" } } });
    const bar = one(l.screen, "run-bar");
    assert.ok(bar.classList.contains("phase-failed"));
    assert.equal(one(bar, "run-label").textContent, "Failed: Checking the project");
    one(bar, "run-dismiss").click();
    assert.ok(bar.hidden);
    l.send({ type: "frame", frame: { ...FRAME, run: { ...RUN, phase: "failed", log: "reports\\x.log" } } });
    assert.ok(bar.hidden, "the same run stays dismissed");
    l.send({ type: "frame", frame: { ...FRAME, run: { ...RUN, id: "r2" } } });
    assert.ok(!bar.hidden, "a new run shows again");
  });
});

describe("run bar inside the owning card", () => {
  const RUN = { id: "r9", tab: "issues", label: "Trying a model", phase: "failed", summary: "Trial stopped", log: "reports/run.log",
    anchor: "card", startedAt: new Date(NOW - 41 * 1000).toISOString(), endedAt: new Date(NOW).toISOString() };

  /** A tab whose update replaces its card (and so its slot), as a redraw does. */
  function slotTab(l: Loaded): void {
    let panelNode: FakeElement | null = null;
    (l.win.SaropaScreen as { register(id: string, impl: object): void }).register("issues", {
      mount(node: FakeElement) { panelNode = node; },
      update() {
        const kit = l.kit as unknown as { el(tag: string, attrs?: object, kids?: unknown): FakeElement };
        panelNode!.replaceChildren(kit.el("div", { class: "card" }, [kit.el("div", { class: "run-slot", dataset: { anchor: "card" } })]));
      },
      destroy() { /* nothing to release */ },
    });
  }

  it("a failure renders in the card's slot, not at the top, and follows a redraw of the card", () => {
    const l = load();
    slotTab(l);
    l.send({ type: "init", section: "audit", tabs: TABS, active: "issues", frame: { ...FRAME, run: RUN },
      dev: false, features: {}, strings: kitStrings() });
    l.send({ type: "tab", tab: "issues", state: { n: 1 }, version: 1 });
    const bar = one(l.screen, "run-bar");
    const slot = one(l.screen, "run-slot");
    assert.equal(bar.parentNode, slot, "the bar is inside the card's slot");
    assert.ok(!bar.hidden);
    assert.ok(buttonsNamed(bar, "Open Log").length > 0, "Open Log stays with the failure");
    // The card is drawn again: the slot is a new node, and the bar moves into it.
    l.send({ type: "tab", tab: "issues", state: { n: 2 }, version: 2 });
    assert.equal(bar.parentNode, one(l.screen, "run-slot"));
  });

  it("a run whose card is not drawn keeps the header position", () => {
    const l = audit({ frame: { ...FRAME, run: { ...RUN, anchor: "missing" } } });
    const bar = one(l.screen, "run-bar");
    assert.equal(bar.parentNode, one(l.screen, "screen"));
  });
});

describe("tab states (stub tabs)", () => {
  const panel = (l: Loaded, tab: string) => l.screen.findAll((el) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === tab)[0];

  it("not checked yet: skeleton rows in the tab's shape and what is being read", () => {
    const l = audit({ stub: true, frame: { ...FRAME, checkedAt: null, rechecking: { label: "Reading German", done: 1, total: 8 } } });
    const p = panel(l, "issues");
    assert.ok(one(p, "kit-skeleton").classList.contains("kit-skeleton-rings"));
    assert.equal(one(p, "kit-first-text").textContent, "Checking for the first time: Reading German (1 of 8)");
    l.send({ type: "frame", frame: { ...FRAME, checkedAt: null, rechecking: { label: "Reading French", done: 2, total: 8 } } });
    assert.equal(one(p, "kit-first-text").textContent, "Checking for the first time: Reading French (2 of 8)");
  });

  it("not checked yet with no reported step: the check is named without a second \"Checking\"", () => {
    const l = audit({ stub: true, frame: { ...FRAME, checkedAt: null, rechecking: { label: "Checking: Project texts", name: "Project texts" } } });
    assert.equal(one(panel(l, "issues"), "kit-first-text").textContent, "Checking for the first time: Project texts");
  });

  it("no headline shows a check time, whatever a tab passes: the header says it once", () => {
    const l = audit({ stub: true });
    l.send({ type: "tab", tab: "issues", version: 1, state: { status: "success", headline: "All clean",
      checkedAt: "2026-12-01T10:00:00.000Z" } });
    assert.ok(!one(panel(l, "issues"), "kit-headline").textContent.includes("Checked"));
  });

  it("success and attention: headline with icon, one primary button, op sent with the tab", () => {
    const l = audit({ stub: true });
    l.send({ type: "tab", tab: "issues", version: 1, state: { status: "attention", headline: "162 broken texts",
      detail: "In 8 languages", checkedAt: new Date(NOW - 2 * MIN).toISOString(), primary: { label: "Fix 162 Broken Texts", op: "fixBroken", args: { all: true } } } });
    const p = panel(l, "issues");
    assert.ok(one(p, "kit-headline").classList.contains("tone-warn"));
    assert.ok(one(p, "codicon-warning"));
    const primaries = p.findAll((el) => el.classList.contains("btn-primary"));
    assert.equal(primaries.length, 1);
    primaries[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "op", tab: "issues", op: "fixBroken", args: { all: true } });
    assert.equal(primaries[0].getAttribute("aria-busy"), "true", "the click shows at once");
    primaries[0].click();
    assert.equal(l.posted.filter((m) => m.type === "op").length, 1, "a busy button does not send twice");
  });

  it("success with nothing to do says so; an older version is ignored", () => {
    const l = audit({ stub: true });
    l.send({ type: "tab", tab: "issues", version: 5, state: { status: "success", headline: "All 8 languages are complete and clean" } });
    const p = panel(l, "issues");
    assert.ok(p.textContent.includes("Nothing to do."));
    l.send({ type: "tab", tab: "issues", version: 4, state: { status: "attention", headline: "old" } });
    assert.ok(p.textContent.includes("All 8 languages are complete and clean"));
  });

  it("failed: one plain line, the log path, Open Log by token, and the last good check below", () => {
    const l = audit({ stub: true });
    l.send({ type: "tab", tab: "issues", version: 1, state: { status: "failed",
      error: { line: "The check could not read app_de.arb.", fix: "Save the file as UTF-8, then check again.", log: "reports\\x.log", logRef: "ref-7" },
      lastGood: { at: new Date(NOW - 120 * MIN).toISOString(), headline: "162 broken texts" } } });
    const p = panel(l, "issues");
    assert.equal(one(p, "kit-failure").getAttribute("role"), "alert");
    assert.ok(p.textContent.includes("Save the file as UTF-8"));
    assert.equal(one(p, "kit-last-good-label").textContent, "Last good check: 2 hours ago");
    buttonsNamed(p, "Open Log")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "openRef", ref: "ref-7" });
  });

  it("not available: a card with why and one button to fix it", () => {
    const l = audit({ stub: true });
    l.send({ type: "tab", tab: "issues", version: 1, state: { status: "unavailable", unavailable: {
      title: "Python is not installed", why: "The checks need Python 3.11 or newer.", action: { label: "Get Python", op: "getPython" } } } });
    const p = panel(l, "issues");
    assert.ok(one(p, "kit-unavailable"));
    buttonsNamed(p, "Get Python")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "op", tab: "issues", op: "getPython", args: null });
  });

  it("a hidden tab gets its state when it is first shown", () => {
    const l = audit({ stub: true });
    // A stub stands in for the real Problems tab (W2-3), so this test is about the host alone.
    (l.win.SaropaScreen as { register(id: string, impl: object): void }).register("problems", l.kit.stubTab("list"));
    l.send({ type: "tab", tab: "problems", version: 1, state: { status: "success", headline: "No problems found" } });
    assert.equal(panel(l, "problems").children.length, 0, "not mounted while hidden");
    l.send({ type: "activate", tab: "problems" });
    assert.ok(panel(l, "problems").textContent.includes("No problems found"));
  });
});

describe("tab API: register, ctx, services, confirmations", () => {
  /** Register a tab that keeps its ctx and draws what the test asks for. */
  function custom(l: Loaded, draw?: (node: FakeElement, state: unknown, ctx: Kit) => void) {
    const seen: { ctx: Kit | null; states: unknown[]; frames: unknown[] } = { ctx: null, states: [], frames: [] };
    let host: FakeElement | null = null;
    (l.win.SaropaScreen as { register(id: string, impl: object): void }).register("issues", {
      mount: (node: FakeElement, ctx: Kit) => { host = node; seen.ctx = ctx; },
      update: (state: unknown, ctx: Kit) => { seen.states.push(state); if (draw && host) { draw(host, state, ctx); } },
      frame: (f: unknown) => { seen.frames.push(f); },
      destroy: () => undefined,
    });
    return seen;
  }

  it("mounts a registered tab once and gives it the frame and its run", () => {
    const l = load();
    const seen = custom(l);
    l.send({ type: "init", section: "audit", tabs: TABS, active: "issues", frame: FRAME, dev: true, features: { translation: false } });
    assert.ok(seen.ctx);
    assert.equal(seen.ctx?.dev, true);
    assert.deepEqual(seen.ctx?.features, { translation: false });
    l.send({ type: "frame", frame: { ...FRAME, run: { id: "r1", tab: "issues", label: "x", phase: "running", startedAt: new Date(NOW).toISOString() } } });
    assert.equal(seen.frames.length, 1);
    assert.equal(seen.ctx?.run().id, "r1");
  });

  it("service() settles on serviceReply, both ways", async () => {
    const l = load();
    const seen = custom(l);
    l.send({ type: "init", section: "audit", tabs: TABS, active: "issues", frame: FRAME });
    const asked = seen.ctx?.service("render", { op: "forms", locale: "de" }) as Promise<unknown>;
    const msg = l.posted.at(-1) as { type: string; id: string; name: string };
    assert.equal(msg.type, "service");
    assert.equal(msg.name, "render");
    l.send({ type: "serviceReply", id: msg.id, ok: true, result: { forms: [] } });
    assert.deepEqual(await asked, { forms: [] });
    const failing = seen.ctx?.service("lookup", { op: "key", key: "a" }) as Promise<unknown>;
    l.send({ type: "serviceReply", id: (l.posted.at(-1) as { id: string }).id, ok: false, error: { message: "no project" } });
    await assert.rejects(failing, /no project/);
  });

  it("the inline confirmation sends confirm or cancelConfirm with its id, and locks after one choice", () => {
    const l = load();
    custom(l, (node, _state, ctx) => {
      node.replaceChildren(ctx.confirmBar({ id: "c1", text: "Write 12 fixes to 3 files", label: "Write 12 Fixes", backup: "reports\\backup_20261201" }));
    });
    l.send({ type: "init", section: "audit", tabs: TABS, active: "issues", frame: FRAME });
    l.send({ type: "tab", tab: "issues", version: 1, state: {} });
    const bar = one(l.screen, "kit-confirm");
    assert.ok(bar.textContent.includes("A backup is kept: reports\\backup_20261201"));
    const write = buttonsNamed(bar, "Write 12 Fixes")[0];
    assert.equal(l.win.document.activeElement, write, "focus lands on the choice");
    write.click();
    assert.deepEqual(l.posted.at(-1), { type: "confirm", tab: "issues", confirmId: "c1" });
    assert.ok(buttonsNamed(bar, "Cancel")[0].disabled);
    l.send({ type: "tab", tab: "issues", version: 2, state: {} });
    one(l.screen, "kit-confirm").fire("keydown", { key: "Escape" });
    assert.deepEqual(l.posted.at(-1), { type: "cancelConfirm", tab: "issues", confirmId: "c1" });
  });

  it("warns when a tab shows two primary buttons", () => {
    const l = load();
    custom(l, (node, _state, ctx) => {
      node.replaceChildren(ctx.kit.primary("Fix All", () => undefined), ctx.kit.primary("Translate 12 Texts", () => undefined));
    });
    l.send({ type: "init", section: "audit", tabs: TABS, active: "issues", frame: FRAME });
    l.send({ type: "tab", tab: "issues", version: 1, state: {} });
    assert.ok(l.win.warnings.some((w) => w.includes("2 blue buttons")));
  });

  // UX redesign 5.2: one blue button per tab. The blue "action" kind beside the marked primary is a second blue button;
  // gray, text and a non-primary button inside a list row (drawn as text) are not counted.
  it("warns when a blue action button stands beside the tab's primary, and not for gray, link or row buttons", () => {
    const l = load();
    custom(l, (node, _state, ctx) => {
      node.replaceChildren(ctx.kit.primary("Translate 12 Texts", () => undefined),
        ctx.kit.button({ label: "Start Ollama", kind: "action", onClick: () => undefined }));
    });
    l.send({ type: "init", section: "audit", tabs: TABS, active: "issues", frame: FRAME });
    l.send({ type: "tab", tab: "issues", version: 1, state: {} });
    assert.ok(l.win.warnings.some((w) => w.includes("2 blue buttons") && w.includes("Start Ollama")));
    const quiet = load();
    custom(quiet, (node, _state, ctx) => {
      const row = ctx.kit.el("div", { class: "kit-row" }, ctx.kit.button({ label: "Open", kind: "action", onClick: () => undefined }));
      node.replaceChildren(ctx.kit.primary("Translate 12 Texts", () => undefined),
        ctx.kit.button({ label: "Check Again", kind: "secondary", onClick: () => undefined }),
        ctx.kit.button({ label: "Show", kind: "link", onClick: () => undefined }), row);
    });
    quiet.send({ type: "init", section: "audit", tabs: TABS, active: "issues", frame: FRAME });
    quiet.send({ type: "tab", tab: "issues", version: 1, state: {} });
    assert.ok(!quiet.win.warnings.some((w) => w.includes("blue buttons")), quiet.win.warnings.join("\n"));
  });

  it("a new init tears down the old frame and its timers", () => {
    const l = audit();
    const before = l.win.pendingTimers();
    l.send({ type: "init", section: "run", tabs: [{ id: "translate", label: "Translate", count: 408 }], active: "translate", frame: FRAME });
    assert.equal(l.win.pendingTimers(), before);
    // The "run" screen is titled Translate now; the section name follows the product name.
    assert.ok(one(l.screen, "screen-head").textContent.startsWith("Saropa Translate·Translate"));
    assert.equal(l.screen.findAll((el) => el.getAttribute("role") === "tab").length, 1);
  });
});

describe("kit: words, numbers and times", () => {
  it("relative times and the 12-hour clock", () => {
    const { kit } = load();
    const ago = (ms: number) => kit.relativeTime(new Date(NOW - ms).toISOString(), NOW);
    assert.equal(ago(10 * 1000), "just now");
    assert.equal(ago(-60 * 1000), "just now", "a time ahead of the clock is not negative");
    assert.equal(ago(MIN), "1 min ago");
    assert.equal(ago(2 * MIN), "2 min ago");
    assert.equal(ago(60 * MIN), "1 hour ago");
    assert.equal(ago(5 * 60 * MIN), "5 hours ago");
    assert.equal(kit.relativeTime(new Date(2026, 10, 30, 9, 0).toISOString(), NOW), "yesterday");
    assert.equal(kit.relativeTime(new Date(2026, 10, 20, 9, 0).toISOString(), NOW), "Nov 20");
    assert.equal(kit.relativeTime(new Date(2025, 10, 20, 9, 0).toISOString(), NOW), "Nov 20, 2025");
    assert.equal(kit.relativeTime(null, NOW), "unknown");
    assert.match(kit.clock(new Date(2026, 11, 1, 14, 3).toISOString()), /^2:03\sPM$/);
  });

  it("percents follow the style guide and never claim 100% while something is missing", () => {
    const { kit } = load();
    assert.equal(kit.pct("95.6"), "95%");
    assert.equal(kit.pct(99.64), "99.6%");
    assert.equal(kit.pct(100, false), "99.9%");
    assert.equal(kit.pct(100, true), "100%");
    assert.equal(kit.pct(null), "not tested");
  });

  it("numbers have separators; unknown is a word, never 0; plurals use the language's rules", () => {
    const { kit } = load();
    assert.equal(kit.number(1380), "1,380");
    assert.equal(kit.number(null), "unknown");
    assert.equal(kit.tp("kit.time.hour", 1), "1 hour ago");
    assert.equal(kit.tp("kit.time.hour", 3), "3 hours ago");
    assert.equal(kit.elapsed(new Date(NOW - 3725 * 1000).toISOString()), "1:02:05");
  });
});

describe("kit: components", () => {
  it("a count rolls to its new value, and jumps under reduce motion", () => {
    const l = load({ frames: true });
    const c = l.kit.count(10);
    assert.equal(c.node.textContent, "10");
    let t = NOW;
    l.kit.setNow(() => t);
    c.set(110);
    t += 130;
    l.win.advance(16);
    const middle = Number(c.node.textContent);
    assert.ok(middle > 10 && middle < 110, "rolling: " + middle);
    t += 400;
    l.win.advance(64);
    assert.equal(c.node.textContent, "110");
    const still = load({ frames: true, reduceMotion: true }).kit.count(10);
    still.set(110);
    assert.equal(still.node.textContent, "110");
  });

  it("a fold header's count is a pill named by its unit, with a generic name when no unit is given", () => {
    const { kit } = load();
    const named = kit.fold({ id: "f1", title: "Models", count: 4, countLabel: "4 models" });
    const pill = (named.node as FakeElement).findAll((el) => el.classList.contains("kit-fold-count"))[0];
    assert.ok(pill.classList.contains("kit-pill"), "drawn as a pill");
    assert.equal(pill.textContent, "4");
    assert.equal(pill.getAttribute("aria-label"), "4 models");
    assert.equal(pill.getAttribute("title"), "4 models");
    // No unit given: still never a bare number for a screen reader.
    const plain = kit.fold({ id: "f2", title: "Things", count: 1 });
    const p2 = (plain.node as FakeElement).findAll((el) => el.classList.contains("kit-fold-count"))[0];
    assert.equal(p2.getAttribute("aria-label"), "1 item");
    plain.update({ count: 3 });
    assert.equal(p2.getAttribute("aria-label"), "3 items");
    // No count: the pill stays hidden.
    const none = kit.fold({ id: "f3", title: "None" });
    assert.ok((none.node as FakeElement).findAll((el) => el.classList.contains("kit-fold-count"))[0].hidden);
  });

  it("the ring has four segments in fixed order, a clean percent and a spoken summary", () => {
    const { kit } = load();
    const r = kit.ring({ label: "German", clean: 90, warnings: 5, broken: 3, missing: 2, cleanPct: "90.0" });
    const arcs = (r.node as FakeElement).findAll((el) => el.classList.contains("kit-ring-arc"));
    assert.deepEqual(arcs.map((a) => a.getAttribute("class")), ["kit-ring-arc tone-ok", "kit-ring-arc tone-warn", "kit-ring-arc tone-bad", "kit-ring-arc tone-missing"]);
    assert.equal(arcs[0].styles.get("stroke-dasharray"), "89 11");
    assert.equal(arcs[1].styles.get("stroke-dashoffset"), "-90");
    assert.equal(one(r.node, "kit-ring-pct").textContent, "90%");
    assert.equal(r.node.getAttribute("aria-label"), "German: 90% clean, 3 translated wrongly, 5 may be wrong, 2 not translated yet");
    r.update({ clean: 100, warnings: 0, broken: 0, missing: 0, cleanPct: "100" });
    assert.equal(one(r.node, "kit-ring-pct").textContent, "100%");
    assert.equal(arcs[0].styles.get("stroke-dasharray"), "100 0");
    assert.equal(arcs[2].styles.get("stroke-dasharray"), "0 100");
  });

  it("chips toggle with aria-pressed and move with the arrow keys", () => {
    const { kit, win } = load();
    const picked: string[] = [];
    const bar = kit.chips({ label: "Show", items: [{ id: "broken", label: "Broken", count: 162, tone: "bad" }, { id: "missing", label: "Missing", count: 408 }],
      selected: "broken", onSelect: (id: string) => picked.push(id) });
    win.document.body.appendChild(bar.node);
    const chips = (bar.node as FakeElement).findAll((el) => el.tagName === "button");
    assert.equal(chips[0].getAttribute("aria-pressed"), "true");
    assert.equal(chips[0].textContent, "Broken162");
    chips[1].click();
    assert.deepEqual(picked, ["missing"]);
    chips[0].fire("keydown", { key: "ArrowRight" });
    assert.equal(win.document.activeElement, chips[1]);
    bar.update([{ id: "broken", label: "Broken", count: 150, tone: "bad" }, { id: "missing", label: "Missing", count: 408 }], "missing");
    assert.equal(chips[1].getAttribute("aria-pressed"), "true");
    assert.equal(chips[0].textContent, "Broken150");
  });

  it("filter chips remove themselves with one click", () => {
    const { kit } = load();
    const removed: string[] = [];
    const f = kit.filterChips({ items: [{ id: "de", label: "German" }], onRemove: (id: string) => removed.push(id) });
    one(f.node, "kit-filter-remove").click();
    assert.deepEqual(removed, ["de"]);
    assert.equal(one(f.node, "kit-filter-remove").getAttribute("aria-label"), "Remove the filter German");
    f.update([]);
    assert.ok(f.node.hidden);
  });
});

describe("kit: grouped list", () => {
  const groups = () => [
    { id: "placeholder", title: "Placeholder changed", detail: "The translation lost or renamed a {name}.", tone: "bad",
      rows: [{ id: "p1", label: "appTitleCount" }, { id: "p2", label: "itemsLeft" }] },
    { id: "english", title: "English left untranslated", rows: [{ id: "e1", label: "weatherFahrenheit" }] },
  ];

  /** A selectable list attached to the page, with the selections it reported. */
  function list(options: { reduceMotion?: boolean } = {}) {
    const l = load(options);
    const reports: string[][] = [];
    const g = l.kit.groupedList({ label: "Problems", selectable: true, groups: groups(), onSelect: (ids: string[]) => reports.push(ids) });
    l.win.document.body.appendChild(g.node);
    return { l, g, reports, node: g.node as FakeElement };
  }

  it("draws groups with counts, meaning and rows; a group box selects only its rows", () => {
    const { g, reports, node } = list();
    const heads = byClass(node, "kit-group-head");
    assert.equal(heads.length, 2);
    assert.ok(heads[0].textContent.includes("Placeholder changed2The translation lost"));
    const groupBox = one(node, "kit-group-box");
    groupBox.checked = true;
    groupBox.dispatch("change");
    assert.deepEqual(Array.from(g.selected()), ["p1", "p2"]);
    assert.deepEqual(Array.from(reports.at(-1) || []), ["p1", "p2"]);
    const rowBoxes = byClass(node, "kit-row-box");
    rowBoxes[1].checked = false;
    rowBoxes[1].dispatch("change");
    assert.equal(groupBox.indeterminate, true, "a group with some rows picked is mixed");
  });

  it("an update keeps a row that stays, slides out one that left and drops it from the selection", () => {
    const { l, g, node } = list();
    g.select(["p1", "e1"]);
    const keep = node.findAll((el) => el.getAttribute("data-id") === "e1" && el.tagName === "li")[0];
    const next = groups();
    next[0].rows = [{ id: "p2", label: "itemsLeft" }];
    g.update(next);
    const leaving = node.findAll((el) => el.getAttribute("data-id") === "p1" && el.tagName === "li")[0];
    assert.ok(leaving.classList.contains("is-leaving"));
    assert.deepEqual(Array.from(g.selected()), ["e1"]);
    assert.equal(node.findAll((el) => el.getAttribute("data-id") === "e1" && el.tagName === "li")[0], keep, "same node, not redrawn");
    l.win.advance(240);
    assert.equal(node.findAll((el) => el.getAttribute("data-id") === "p1" && el.tagName === "li").length, 0);
  });

  it("under reduce motion a row leaves at once", () => {
    const { g, node } = list({ reduceMotion: true });
    g.update([groups()[1]]);
    assert.equal(byClass(node, "kit-group").length, 1);
  });

  it("collapses a group, shows a refused write in red, moves with the arrow keys and says why it is empty", () => {
    const { l, g, node } = list();
    const toggle = one(node, "kit-group-toggle");
    toggle.click();
    assert.equal(toggle.getAttribute("aria-expanded"), "false");
    assert.ok(one(node, "kit-rows").hidden);
    toggle.click();
    g.setRowError("p2", "The file is read-only.");
    const row = node.findAll((el) => el.getAttribute("data-id") === "p2" && el.tagName === "li")[0];
    assert.ok(row.classList.contains("is-error"));
    assert.ok(row.textContent.includes("The file is read-only."));
    const boxes = byClass(node, "kit-row-box");
    boxes[0].fire("keydown", { key: "ArrowDown" });
    assert.equal(l.win.document.activeElement, boxes[1]);
    const empty = l.kit.empty("No problems match.", { label: "Clear Filters", onClick: () => undefined });
    const g2 = l.kit.groupedList({ groups: [], empty });
    assert.ok((g2.node as FakeElement).textContent.includes("No problems match.Clear Filters"));
  });
});

describe("kit: grouped list summary rows, paging and compact rows (plan 5.3, 4.7b)", () => {
  /** n rows named r0..r(n-1). */
  const many = (n: number, extra: Record<string, unknown> = {}) =>
    Array.from({ length: n }, (_v, i) => ({ id: "r" + i, label: "row" + i, ...extra }));
  /** The ids of the rows on screen in a list, in order. */
  const shown = (node: FakeElement) => byClass(node, "kit-row").map((r) => r.getAttribute("data-id"));
  /** The pager's buttons by their label. */
  const pagerButton = (node: FakeElement, label: string) =>
    node.findAll((el) => el.tagName === "button" && el.textContent === label)[0];

  it("a closed list starts every group closed; the summary row keeps its count unit, status and one fix", () => {
    const { kit } = load();
    const fixes: string[] = [];
    const g = kit.groupedList({ closed: true, groups: [{ id: "g", title: "German", tone: "warn", count: 120,
      countLabel: "120 texts", fix: { label: "Fix 120 Texts", onClick: () => fixes.push("fix") }, rows: many(3) }] });
    const node = g.node as FakeElement;
    assert.equal(one(node, "kit-group-toggle").getAttribute("aria-expanded"), "false");
    assert.equal(one(node, "kit-group-head").findAll((el) => el.classList.contains("kit-count"))[0].getAttribute("title"), "120 texts");
    const fix = one(node, "kit-group-action").children[0] as FakeElement;
    assert.ok(fix.classList.contains("btn") && !fix.classList.contains("btn-secondary"), "the fix is the blue action kind");
    fix.click();
    assert.deepEqual(fixes, ["fix"]);
    // A redraw with the same label keeps the same button, so its busy look and focus survive.
    g.update([{ id: "g", title: "German", tone: "warn", count: 120, fix: { label: "Fix 120 Texts", onClick: () => fixes.push("again") }, rows: many(3) }]);
    assert.equal(one(node, "kit-group-action").children[0], fix);
  });

  it("pages a group of 120 by 50: Showing, Show 50 More, Next, Previous, and steps back when rows leave", () => {
    const { kit } = load();
    const g = kit.groupedList({ paged: true, selectable: true, groups: [{ id: "g", title: "German", rows: many(120) }] });
    const node = g.node as FakeElement;
    assert.equal(byClass(node, "kit-row").length, 50, "only one page of rows is built");
    assert.ok(one(node, "kit-pager-range").textContent.includes("Showing 1–50 of 120"));
    assert.equal(one(node, "kit-pager-page").textContent, "Page 1 of 3");
    assert.ok(pagerButton(node, "Previous").disabled);
    pagerButton(node, "Show 50 More").click();
    assert.equal(byClass(node, "kit-row").length, 100);
    assert.ok(one(node, "kit-pager-range").textContent.includes("Showing 1–100 of 120"));
    // The last step names only the rows it adds.
    assert.ok(pagerButton(node, "Show 20 More"));
    pagerButton(node, "Next").click();
    assert.deepEqual(shown(node), many(20).map((_r, i) => "r" + (100 + i)));
    assert.equal(one(node, "kit-pager-page").textContent, "Page 3 of 3");
    assert.ok(pagerButton(node, "Next").disabled);
    pagerButton(node, "Previous").click();
    assert.equal(shown(node)[0], "r50");
    // The group shrinks below the page shown: it steps back to its last page.
    g.update([{ id: "g", title: "German", rows: many(30) }]);
    assert.ok(one(node, "kit-pager").hidden, "one page needs no pager");
    assert.deepEqual(shown(node).filter((id) => !node.findAll((el) => el.getAttribute("data-id") === id)[0].classList.contains("is-leaving")).length, 30);
  });

  it("Select All {n} in This Group reaches rows on every page; a refusal on another page moves the page to it", () => {
    const { kit } = load();
    const reports: string[][] = [];
    const g = kit.groupedList({ paged: true, selectable: true, onSelect: (ids: string[]) => reports.push(ids),
      groups: [{ id: "g", title: "German", rows: many(120) }] });
    const node = g.node as FakeElement;
    assert.ok(one(node, "kit-group-box").hidden, "a paged group names its reach on the line instead");
    const line = one(node, "kit-group-all");
    assert.equal(line.hidden, false);
    assert.ok(line.textContent.includes("Select All 120 in This Group"));
    const all = one(node, "kit-group-all-box");
    all.checked = true;
    all.dispatch("change");
    assert.equal(g.selected().length, 120);
    assert.equal(reports.at(-1)?.length, 120);
    // A row first drawn on a later page takes its ticked state from the selection.
    pagerButton(node, "Next").click();
    assert.ok(byClass(node, "kit-row-box").every((b) => b.checked));
    g.selectAll(false);
    assert.equal(g.selected().length, 0);
    g.selectAll();
    assert.equal(g.selected().length, g.total());
    // A refused write on page 3 while page 2 is shown.
    g.setRowError("r110", "The file is read-only.");
    assert.ok(shown(node).includes("r110"));
    assert.ok(node.textContent.includes("The file is read-only."));
  });

  it("a compact row is one line with its first action; a click opens its full card, built only then", () => {
    const { kit } = load();
    let built = 0;
    const toggled: Array<[string, boolean]> = [];
    const act = kit.button({ label: "It's Fine" });
    const g = kit.groupedList({ onRowToggle: (id: string, open: boolean) => toggled.push([id, open]), groups: [{ id: "g", title: "German",
      rows: [{ id: "a", label: "avatarArtAstronaut", compact: "DE German avatarArtAstronaut", action: act,
        content: () => { built += 1; return kit.el("p", { text: "Full card" }); } }] }] });
    const node = g.node as FakeElement;
    const toggle = one(node, "kit-row-open");
    assert.equal(toggle.getAttribute("aria-expanded"), "false");
    assert.equal(built, 0, "a closed card is not built");
    assert.ok(one(node, "kit-row-action").children.includes(act));
    toggle.click();
    assert.equal(toggle.getAttribute("aria-expanded"), "true");
    assert.equal(built, 1);
    assert.ok(node.textContent.includes("Full card"));
    assert.deepEqual(toggled, [["a", true]]);
    toggle.click();
    assert.ok(one(node, "kit-row-card").hidden);
  });
});

describe("files: strings and guards", () => {
  const read = (rel: string) => fs.readFileSync(path.join(DASHBOARD, rel), "utf8");
  const screenJs = () => {
    const dir = path.join(DASHBOARD, "js", "screens");
    const files = ["kit.js", "frame.js", "host.js", "pluralPreview.js"].map((f) => path.join(dir, f))
      .concat(fs.readdirSync(path.join(dir, "tabs")).map((f) => path.join(dir, "tabs", f)));
    return files.map((f) => ({ file: path.basename(f), text: fs.readFileSync(f, "utf8") }));
  };
  const screenCss = () => ["css/screens.css", "css/pluralPreview.css"].concat(
    fs.readdirSync(path.join(DASHBOARD, "css", "tabs")).map((f) => "css/tabs/" + f)).map((rel) => ({ file: rel, text: read(rel) }));

  it("every kit string the scripts use is in the catalog", () => {
    const keys = Object.keys(kitStrings());
    for (const { file, text } of screenJs()) {
      for (const m of text.matchAll(/"(kit\.[A-Za-z0-9_.]+)"/g)) {
        const key = m[1];
        // A key ending in a dot is a prefix completed at run time (a section or a run phase).
        const ok = key.endsWith(".") ? keys.some((k) => k.startsWith(key)) : keys.includes(key) || keys.includes(key + ".other");
        assert.ok(ok, file + " uses " + key + ", which is not in strings/kit.en.json");
      }
    }
    for (const id of ["setup", "audit", "run"]) { assert.ok(keys.includes("kit.section." + id)); }
    for (const phase of ["done", "failed", "stopped"]) { assert.ok(keys.includes("kit.run.phase." + phase)); }
  });

  it("the catalog has no vague time estimates, no first person and no banned words", () => {
    // No exception: the section once named "Audit" is now "Check" (UI plan 4.1), so every entry is checked.
    const words = Object.values(kitStrings()).join("\n");
    assert.ok(!/\b(remaining|eta|estimate[sd]?|about \d|left to go)\b/i.test(words));
    assert.ok(!/\b(I|we|our|my)\b/.test(words));
    assert.ok(!/\b(audit|scan|doctor|hub|registry|register(ed)?|locale|catalog|resource|finding|severity|baseline|provenance|endpoint|daemon|dry run|purge)\b/i.test(words),
      "banned word in kit strings");
  });

  it("no color value and no --vscode-* color outside tokens.css", () => {
    for (const { file, text } of screenCss()) {
      const code = text.replace(/\/\*[\s\S]*?\*\//g, "");
      assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(code), file + " has a hex color");
      assert.ok(!/\b(rgb|rgba|hsl|hsla|hwb|lab|lch|oklch|color-mix)\(/.test(code), file + " has a color function");
      for (const m of code.matchAll(/--vscode-([A-Za-z0-9-]+)/g)) {
        assert.ok(/^(font-family|font-size|editor-font-family|editor-font-size)$/.test(m[1]), file + " uses --vscode-" + m[1] + " directly; use a token");
      }
      assert.ok(!/:\s*(white|black|red|green|blue|gray|grey|yellow|orange)\b/i.test(code), file + " has a named color");
    }
  });

  it("the state tokens of style guide 5.1 are in tokens.css", () => {
    const tokens = read("css/tokens.css");
    const map: Record<string, string> = { "--state-ok": "testing-iconPassed", "--state-warn": "editorWarning-foreground",
      "--state-bad": "editorError-foreground", "--state-missing": "disabledForeground", "--state-info": "progressBar-background",
      "--accent": "button-background" };
    for (const [token, variable] of Object.entries(map)) {
      assert.ok(new RegExp(token + ":\\s*var\\(--vscode-" + variable + "\\b").test(tokens), token);
    }
  });

  it("no inline style, no markup injection, no eval in the screen scripts", () => {
    for (const { file, text } of screenJs()) {
      assert.ok(!/\.(innerHTML|outerHTML)\s*=|insertAdjacentHTML|document\.write/.test(text), file + " injects markup");
      assert.ok(!/setAttribute\(\s*["']style["']|\.style\s*=|cssText/.test(text), file + " sets a style attribute");
      assert.ok(!/\beval\(|new Function\(/.test(text), file + " evaluates code");
    }
  });

  it("screens.html has no inline script, style or handler, and loads every screen file that exists", () => {
    const html = read("screens.html");
    assert.ok(!/<script(?![^>]*\bsrc=)[^>]*>/i.test(html), "inline script");
    assert.ok(!/<style\b|\sstyle=|\son[a-z]+=/i.test(html), "inline style or handler");
    const refs = Array.from(html.matchAll(/(?:href|src)="([^"]+)"/g)).map((m) => m[1]);
    for (const ref of refs) { assert.ok(fs.existsSync(path.join(DASHBOARD, ref)), ref + " does not exist"); }
    for (const tab of ["engines", "settings", "overview", "problems", "issues", "reports", "translate", "review", "benchmark"]) {
      assert.ok(refs.includes("js/screens/tabs/" + tab + ".js") && refs.includes("css/tabs/" + tab + ".css"), tab);
    }
    assert.equal(refs[refs.indexOf("css/tokens.css")], "css/tokens.css");
    assert.ok(refs.indexOf("css/tokens.css") < refs.indexOf("css/screens.css"), "tokens first");
    assert.ok(!refs.some((r) => /webviewTransport/.test(r)), "host.js is the only VS Code API holder");
  });
});

describe("approval line (one click each way)", () => {
  /** The first button under a node of the fake DOM. */
  function buttonOf(node: FakeElement): FakeElement {
    return node.querySelectorAll("button")[0] as FakeElement;
  }

  // Owner bug report: Start Ollama acts in the card that shows the cause; like Allow Changes, only a person's click sends it.
  it("a cause's in-place fix (Start Ollama) sends its token as a confirm on a real click only", () => {
    const { kit } = load();
    const sent: string[] = [];
    const button = kit.fixButton({ label: "Start Ollama", token: "s1" }, { confirm: (tk: string) => sent.push(tk) }) as FakeElement;
    assert.equal(button.textContent, "Start Ollama");
    button.fire("click", { isTrusted: false } as never);
    assert.deepEqual(sent, []);
    button.fire("click");
    assert.deepEqual(sent, ["s1"]);
  });

  // Review fix: a cause card's start reports under its own button, and a refused click says why there.
  it("an in-place fix draws its note and its run slot under the button", () => {
    const { kit } = load();
    // The token is named on the button, so the frame can drop its own copy of it (one button per card).
    const plain = kit.fixButton({ label: "Start Ollama", token: "s1" }, { confirm: () => undefined }) as FakeElement;
    assert.equal(plain.dataset.token, "s1");
    const node = kit.fixButton({ label: "Start Ollama", token: "s1", note: "Nothing started.", slot: "cause" },
      { confirm: () => undefined }) as FakeElement;
    assert.equal(node.querySelectorAll("button").length, 1);
    assert.match(node.textContent, /Nothing started\./);
    assert.equal(node.querySelectorAll(".run-slot")[0].dataset.anchor, "cause");
  });

  it("Allow Changes sends its token on a real click; a scripted click (isTrusted false) sends nothing", () => {
    const { kit } = load();
    const sent: string[] = [];
    const line = kit.approvalLine({ state: "needed", switch: { allowed: false, token: "t1" }, onSwitch: (tk: string) => sent.push(tk) });
    buttonOf(line).fire("click", { isTrusted: false } as never);
    assert.deepEqual(sent, []);
    buttonOf(line).fire("click");
    assert.deepEqual(sent, ["t1"]);
  });

  // Plan 5.1 (item 4): no screen header shows the allow/disallow line; Disallow lives on Settings only.
  it("allowed draws no line and no Disallow Changes button", () => {
    const { kit } = load();
    // Even with the state still saying "needed" (a redraw racing the click), an allowed switch hides it.
    for (const state of ["ok_or_unknown", "needed"]) {
      assert.equal(kit.approvalLine({ state, switch: { allowed: true, token: "t2" }, onSwitch: () => undefined }), null, state);
      assert.equal(kit.allowButton({ state, switch: { allowed: true, token: "t2" } }), null, state);
    }
    // Allowed without a switch (not known, or no token) shows nothing, as before.
    assert.equal(kit.approvalLine({ state: "ok_or_unknown" }), null);
  });

  it("allowButton is the gray Allow Changes alone, for a card whose write is blocked", () => {
    const { kit } = load();
    const sent: string[] = [];
    const button = kit.allowButton({ state: "needed", primary: false, switch: { allowed: false, token: "c1" }, onSwitch: (tk: string) => sent.push(tk) });
    assert.equal(button.textContent, "Allow Changes");
    // UX redesign 5.2: beside the tab's own primary (primary: false) the fix is gray, one blue button per tab.
    assert.ok(button.classList.contains("btn-secondary") && !button.classList.contains("btn-primary"));
    button.fire("click");
    assert.deepEqual(sent, ["c1"]);
    // Read-only or unknown: nothing can be allowed, so no button.
    assert.equal(kit.allowButton({ state: "read_only" }), null);
    assert.equal(kit.allowButton({ state: "ok_or_unknown" }), null);
  });

  it("while the extension acts on the click (switch.busy) the button waits, so a second click sends nothing", () => {
    const { kit } = load();
    const line = kit.approvalLine({ state: "needed", switch: { allowed: false, token: "t3", busy: true }, onSwitch: () => undefined });
    assert.equal(buttonOf(line).disabled, true);
    // Not busy: the button is free.
    assert.equal(buttonOf(kit.approvalLine({ state: "needed", switch: { allowed: false, token: "t4" } })).disabled, false);
  });

  it("the click shows Allowing... at once, and a busy redraw keeps it", () => {
    const { kit } = load();
    const line = kit.approvalLine({ state: "needed", switch: { allowed: false, token: "t5" }, onSwitch: () => undefined });
    buttonOf(line).fire("click");
    assert.match(buttonOf(line).textContent, /Allowing\.\.\./);
    const redrawn = kit.approvalLine({ state: "needed", switch: { allowed: false, token: "t5", busy: true }, onSwitch: () => undefined });
    assert.match(buttonOf(redrawn).textContent, /Allowing\.\.\./);
  });

  it("the approval rows draw a plain icon, never a bordered status pill", () => {
    const { kit } = load();
    const line = kit.approvalLine({ state: "needed", switch: { allowed: false, token: "b" }, onSwitch: () => undefined });
    assert.equal(line.querySelectorAll(".kit-status").length, 0);
  });

  it("without a token Allow Changes still answers: its op asks the extension to say why", () => {
    const { kit } = load();
    let asked = 0;
    const line = kit.approvalLine({ state: "needed", switch: null, onAllow: () => { asked += 1; } });
    buttonOf(line).fire("click");
    assert.equal(asked, 1);
  });

  // UI_STYLE_GUIDE 7.11: a read-only project has nothing to allow, so its line is a plain fact.
  it("7.11: the read-only line has no button and no warning icon, only the neutral info icon", () => {
    const { kit } = load();
    const line = kit.approvalLine({ state: "read_only" });
    assert.equal(line.querySelectorAll("button").length, 0);
    assert.equal(line.querySelectorAll(".codicon-warning").length, 0);
    assert.equal(line.querySelectorAll(".codicon-info").length, 1);
    // The "needed" line keeps its warning icon, because Allow Changes sits beside it.
    assert.equal(kit.approvalLine({ state: "needed", onAllow: () => undefined }).querySelectorAll(".codicon-warning").length, 1);
  });
});

// UI_STYLE_GUIDE 7.11: a save note with nothing to fix must not look like a warning.
describe("save note levels (kit.saveNote)", () => {
  it("7.11: a neutral note draws the info icon, never the warning icon; attention keeps the warning", () => {
    const { kit } = load();
    const neutral = kit.saveNote({ phase: "refused", level: "neutral", line: "This setting is read only.", logRef: null }, {});
    assert.equal(neutral.querySelectorAll(".codicon-warning").length, 0);
    assert.equal(neutral.querySelectorAll(".codicon-info").length, 1);
    assert.ok(neutral.classList.contains("kit-note-neutral"));
    const warn = kit.saveNote({ phase: "refused", level: "attention", line: "Use the button again.", logRef: null }, {});
    assert.equal(warn.querySelectorAll(".codicon-warning").length, 1);
  });
});

describe("kit.withWhy and kit.settleWhy: one reason line per card", () => {
  it("withWhy adds nothing when idle and a line the button points at while busy", () => {
    const { kit } = load();
    const b = kit.button({ label: "Go", disabled: true }) as FakeElement;
    assert.equal(kit.withWhy(b, false), b);
    const wrap = kit.withWhy(b, true) as FakeElement;
    const line = wrap.findAll((e) => e.classList.contains("kit-why"))[0];
    assert.equal(b.getAttribute("aria-describedby"), line.getAttribute("id"));
  });

  it("settleWhy keeps one line per card for four waiting buttons and points the rest at it", () => {
    const { kit } = load();
    const mk = (label: string) => kit.withWhy(kit.button({ label, disabled: true }), true) as FakeElement;
    const cardA = kit.el("div", { class: "kit-card" }, [mk("A1"), mk("A2"), mk("A3"), mk("A4")]) as FakeElement;
    const cardB = kit.el("div", { class: "kit-card" }, [mk("B1"), mk("B2")]) as FakeElement;
    const page = kit.el("div", {}, [cardA, cardB]) as FakeElement;
    kit.settleWhy(page);
    for (const card of [cardA, cardB]) {
      const lines = card.findAll((e) => e.classList.contains("kit-why"));
      assert.equal(lines.length, 1);
      card.findAll((e) => e.tagName === "button").forEach((b) => assert.equal(b.getAttribute("aria-describedby"), lines[0].getAttribute("id")));
    }
    // A second pass changes nothing.
    kit.settleWhy(page);
    assert.equal(cardA.findAll((e) => e.classList.contains("kit-why")).length, 1);
    // The lines of the two cards are distinct (each card has its own visible reason).
    assert.notEqual(cardA.findAll((e) => e.classList.contains("kit-why"))[0].getAttribute("id"), cardB.findAll((e) => e.classList.contains("kit-why"))[0].getAttribute("id"));
  });
});

describe("card slots shared by every tab (kit.runSlot, kit.confirmPlacer)", () => {
  /** A fake window and a context whose confirmBar is the kit's own. */
  function placerRig() {
    const l = load();
    const kit = l.kit as Kit;
    const holder = kit.el("div", {}, []) as FakeElement;
    const top = kit.el("div", { hidden: true }, []) as FakeElement;
    const card = kit.el("div", { class: "card" }, [kit.runSlot("row:a")]) as FakeElement;
    holder.appendChild(top);
    holder.appendChild(card);
    const ctx = { confirmBar: (spec: { id: string; text: string; label: string }) => kit.confirmBar(spec, { onConfirm: () => undefined, onCancel: () => undefined }) };
    const place = kit.confirmPlacer(() => holder, () => top, null) as (c: unknown, q: unknown) => void;
    return { l, kit, holder, top, card, ctx, place };
  }

  it("runSlot makes an empty box named by its anchor", () => {
    const { kit } = placerRig();
    const slot = kit.runSlot("card") as FakeElement;
    assert.ok(slot.classList.contains("run-slot"));
    assert.equal(slot.getAttribute("data-anchor"), "card");
    assert.equal(slot.children.length, 0);
  });

  it("a question opens in the slot of the card named by its anchor, not in the top box", () => {
    const { holder, top, ctx, place } = placerRig();
    place(ctx, { id: "q1", text: "Fix this text?", action: "Fix", anchor: "row:a" });
    const slot = byClass(holder, "run-slot")[0];
    assert.equal(byClass(slot, "kit-confirm").length, 1);
    assert.equal(byClass(top, "kit-confirm").length, 0);
    assert.ok(top.hidden);
  });

  it("a question with no card, or whose card is not drawn, falls back to the top box", () => {
    const { holder, top, ctx, place } = placerRig();
    place(ctx, { id: "q1", text: "Fix?", action: "Fix", anchor: "row:gone" });
    assert.equal(byClass(top, "kit-confirm").length, 1);
    assert.ok(!top.hidden);
    place(ctx, null);
    assert.equal(byClass(holder, "kit-confirm").length, 0);
    assert.ok(top.hidden);
  });

  it("the same question is not rebuilt, but a redrawn slot gets the bar again", () => {
    const { holder, card, kit, ctx, place } = placerRig();
    const q = { id: "q1", text: "Fix?", action: "Fix", anchor: "row:a" };
    place(ctx, q);
    const first = byClass(holder, "kit-confirm")[0];
    place(ctx, q);
    assert.equal(byClass(holder, "kit-confirm")[0], first, "keyboard focus stays on the same bar");
    // The card is drawn again: its slot is a new node.
    card.replaceChildren(kit.runSlot("row:a"));
    place(ctx, q);
    assert.equal(byClass(byClass(holder, "run-slot")[0], "kit-confirm").length, 1);
  });
});

describe("kit fold: header fixes", () => {
  it("shows them only while closed, on every open and close, and a press opens the section first", () => {
    const { kit } = load();
    const seen: boolean[] = [];
    const fold = kit.fold({ id: "fx.one", title: "One", count: 1, level: "attention",
      fixes: [{ text: "Broken.", label: "Fix It", onClick: () => { seen.push(fold.isOpen()); } }] });
    const node = fold.node as FakeElement;
    const fixes = () => node.findAll((el) => el.classList.contains("kit-fold-fixes"))[0];
    assert.ok(!fixes().hidden);
    fold.reveal();
    assert.ok(fixes().hidden);
    fold.setOpen(false);
    assert.ok(!fixes().hidden);
    fold.update({ fixes: [{ text: "Still broken.", label: "Fix It", onClick: () => { seen.push(fold.isOpen()); } }] });
    buttonsNamed(node, "Fix It")[0].click();
    assert.deepEqual(seen, [true]);
    assert.ok(fold.isOpen() && fixes().hidden);
  });
});
