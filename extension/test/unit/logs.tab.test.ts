/*
 * Check > Logs: the controller (the list of dated logs, select by listed id, refusal of an unknown id, the live tail
 * of a running log) over logs in a temporary folder, the clientError message of contract C-B, and the screen script
 * in the fake DOM.
 *
 * Isolation: every log is written under a fresh temporary folder; no process is started and no project is read.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { after, describe, it } from "node:test";

import { END_MARK, HEADER_MARK } from "../../src/logFile";
import { MAX_CLIENT_ERROR, parseFromScreen } from "../../src/screens/protocol";
import { TabContext } from "../../src/screens/tab";
import { KEEP_TEXT, LogsView, controller } from "../../src/screens/tabs/logs";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, t } from "./helpers";

/** Every temporary folder made here, removed after the tests. */
const made: string[] = [];
after(() => made.forEach((dir) => fs.rmSync(dir, { recursive: true, force: true })));

/** A fresh reports folder under the system temp folder. */
function reports(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "saropa-logs-tab-"));
  made.push(dir);
  return path.join(dir, "reports");
}

/**
 * Write one new-format log under <reports>/<day>/<name>.log. `ended` adds the footer ("exit 0", "exit 1 ..."); without
 * it the log names this test's own process id, which is alive, so it reads as running. `mtime` orders the list.
 */
function writeLog(folder: string, name: string, o: { what: string; ended?: string; cause?: string; body?: string; mtime: number }): string {
  const day = path.join(folder, name.slice(0, 8));
  fs.mkdirSync(day, { recursive: true });
  const file = path.join(day, `${name}.log`);
  const head = [HEADER_MARK, `what: ${o.what}`, "project: my_app", "command: -", "cwd: -", `pid: ${process.pid}`,
    "started: 2026-12-10T09:01:02-05:00", "--- output ---"].join("\n") + "\n";
  const foot = o.ended ? `\n${END_MARK}\nended: ${o.ended}\ncause: ${o.cause || "-"}\nduration: 1.0 s\nfinished: -\n` : "";
  fs.writeFileSync(file, head + (o.body ?? "line one\n") + foot, "utf8");
  fs.utimesSync(file, o.mtime, o.mtime);
  return file;
}

/** A fake context over the given reports folders that records log lines, redraws and opened folders. */
function rig(folders: string[], reveal?: (folder: string) => Promise<boolean>) {
  const lines: string[] = [];
  const revealed: string[] = [];
  let redraws = 0;
  const ctx = {
    t, tab: "logs" as const, project: { name: "my_app", folder: path.resolve("my_app") }, dev: false, translation: true,
    option: () => false, check: () => null, requestCheck: () => undefined,
    run: () => Promise.reject(new Error("no runs on this tab")),
    askConfirm: () => "c1", confirmData: () => null, clicked: false,
    ref: (file: string) => `ref:${path.basename(file)}`,
    refresh: () => { redraws += 1; },
    memory: {} as Record<string, unknown>,
    log: (line: string) => { lines.push(line); },
    logFolders: () => folders,
    revealFolder: reveal ? async (folder: string) => { revealed.push(folder); return reveal(folder); } : undefined,
  } as unknown as TabContext;
  return {
    ctx, lines, revealed, redraws: () => redraws,
    view: () => controller.state(ctx) as LogsView,
    op: (op: string, args: unknown = null) => controller.handle(op, args, ctx),
  };
}

describe("logs: the list", () => {
  it("lists the dated logs of every folder newest first, with what ran, outcome and cause", () => {
    const a = reports();
    const b = reports();
    writeLog(a, "20261210_090102_translate_run", { what: "Translating 12 texts", ended: "exit 1", cause: "Ollama is not running", mtime: 2000 });
    writeLog(b, "20261210_100000_check_project", { what: "Checking the project", ended: "exit 0", mtime: 3000 });
    writeLog(a, "20261209_080000_redo", { what: "Redo German", ended: "cancel", mtime: 1000 });
    const v = rig([a, b]).view();
    assert.deepEqual(v.rows.map((r) => [r.what, r.outcome]), [["Checking the project", "done"], ["Translating 12 texts", "failed"],
      ["Redo German", "stopped"]]);
    assert.equal(v.rows[1].cause, "Ollama is not running");
    assert.equal(v.rows[0].project, "my_app");
    assert.deepEqual(v.folders, [a, b]);
    assert.equal(v.selected, null);
  });

  it("gives a name seen in two folders its own id, so every id names one file", () => {
    const a = reports();
    const b = reports();
    writeLog(a, "20261210_090102_translate_run", { what: "A", ended: "exit 0", mtime: 2000 });
    writeLog(b, "20261210_090102_translate_run", { what: "B", ended: "exit 0", mtime: 1000 });
    const ids = rig([a, b]).view().rows.map((r) => r.id);
    assert.deepEqual(ids, ["20261210_090102_translate_run.log", "20261210_090102_translate_run.log~2"]);
  });

  it("with no logs, names the folders searched and lists nothing", () => {
    const a = reports();
    const v = rig([a]).view();
    assert.deepEqual(v.rows, []);
    assert.deepEqual(v.folders, [a]);
  });
});

describe("logs: select", () => {
  it("shows the chosen log's text by its listed id; a second click on it closes it", async () => {
    const a = reports();
    writeLog(a, "20261210_090102_translate_run", { what: "Translating", ended: "exit 1", body: "the cause is here\n", mtime: 1000 });
    const r = rig([a]);
    await r.op("select", { id: "20261210_090102_translate_run.log" });
    const s = r.view().selected!;
    assert.ok(s.text.includes("the cause is here"));
    assert.equal(s.outcome, "failed");
    assert.equal(s.ref, "ref:20261210_090102_translate_run.log");
    assert.equal(s.cut, false);
    assert.ok(r.redraws() >= 1, "every op redraws");
    await r.op("select", { id: "20261210_090102_translate_run.log" });
    assert.equal(r.view().selected, null);
  });

  it("refuses an id that is not listed (a path, a removed log): nothing is read, the note says so and the log records it", async () => {
    const a = reports();
    const file = writeLog(a, "20261210_090102_translate_run", { what: "Translating", ended: "exit 0", mtime: 1000 });
    const r = rig([a]);
    for (const id of [file, "../secret.log", "nope.log", 7, null]) {
      await r.op("select", { id });
      assert.equal(r.view().selected, null, String(id));
      assert.deepEqual(r.view().note, { code: "gone" });
    }
    assert.ok(r.lines.some((l) => l.startsWith("logs: select")));
    // A log removed after the list was drawn is refused the same way.
    r.view();
    fs.rmSync(file);
    await r.op("select", { id: "20261210_090102_translate_run.log" });
    assert.equal(r.view().selected, null);
  });

  it("Open Folder shows the chosen log's folder; a refusal leaves its note", async () => {
    const a = reports();
    const file = writeLog(a, "20261210_090102_translate_run", { what: "Translating", ended: "exit 0", mtime: 1000 });
    let answer = true;
    const r = rig([a], async () => answer);
    await r.op("select", { id: "20261210_090102_translate_run.log" });
    assert.equal(r.view().selected!.canOpenFolder, true);
    await r.op("openFolder");
    assert.deepEqual(r.revealed, [path.dirname(file)]);
    assert.equal(r.view().note, null);
    answer = false;
    await r.op("openFolder");
    assert.deepEqual(r.view().note, { code: "folder_failed" });
    // Without a folder opener the button is not offered.
    const plain = rig([a]);
    await plain.op("select", { id: "20261210_090102_translate_run.log" });
    assert.equal(plain.view().selected!.canOpenFolder, false);
  });
});

describe("logs: Copy Path beside Open Folder", () => {
  it("with no log chosen it sets the copy_failed note instead of redrawing silently", async () => {
    const a = reports();
    writeLog(a, "20261210_090102_translate_run", { what: "Translating", ended: "exit 0", mtime: 1000 });
    const copied: string[] = [];
    const r = rig([a]);
    (r.ctx as unknown as { copyText: (t: string) => Promise<boolean> }).copyText = async (text) => { copied.push(text); return true; };
    // No select first: nothing is chosen, so there is no folder to copy.
    await r.op("copyFolder");
    assert.deepEqual(r.view().note, { code: "copy_failed" });
    assert.deepEqual(copied, []);
    // With a log chosen the same op copies its folder and says "copied".
    await r.op("select", { id: "20261210_090102_translate_run.log" });
    await r.op("copyFolder");
    assert.deepEqual(r.view().note, { code: "copied" });
    assert.equal(copied.length, 1);
  });
});

describe("logs: live tail", () => {
  it("appends a running log's new lines, and shows its outcome once its footer is written", async () => {
    const a = reports();
    const file = writeLog(a, "20261210_090102_translate_run", { what: "Translating", body: "first\n", mtime: 1000 });
    const r = rig([a]);
    await r.op("select", { id: "20261210_090102_translate_run.log" });
    assert.equal(r.view().selected!.outcome, "running");
    fs.appendFileSync(file, "second\n");
    await r.op("tail");
    assert.match(r.view().selected!.text, /first\nsecond\n$/);
    // Nothing new: the text stays as it was.
    await r.op("tail");
    assert.match(r.view().selected!.text, /first\nsecond\n$/);
    fs.appendFileSync(file, `\n${END_MARK}\nended: exit 0\ncause: -\n`);
    await r.op("tail");
    const s = r.view().selected!;
    assert.equal(s.outcome, "done");
    assert.equal(r.view().rows[0].outcome, "done");
    assert.ok(s.text.includes("ended: exit 0"));
  });

  it("keeps at most KEEP_TEXT characters of a long live log, from a line start, and says it is cut", async () => {
    const a = reports();
    const file = writeLog(a, "20261210_090102_translate_run", { what: "Translating", body: "start\n", mtime: 1000 });
    const r = rig([a]);
    await r.op("select", { id: "20261210_090102_translate_run.log" });
    const line = "x".repeat(99) + "\n";
    // Two reads of 256 KB each and a little more: past the cap.
    fs.appendFileSync(file, line.repeat(Math.ceil((KEEP_TEXT * 1.2) / line.length)));
    for (let i = 0; i < 4; i += 1) {
      await r.op("tail");
    }
    const s = r.view().selected!;
    assert.ok(s.text.length <= KEEP_TEXT, String(s.text.length));
    assert.equal(s.cut, true);
    assert.ok(s.text.startsWith("x"), "starts on a whole line");
    assert.ok(!s.text.includes("start\n"), "the oldest part was dropped");
  });

  it("a log removed while read closes the reader with the note", async () => {
    const a = reports();
    const file = writeLog(a, "20261210_090102_translate_run", { what: "Translating", body: "first\n", mtime: 1000 });
    const r = rig([a]);
    await r.op("select", { id: "20261210_090102_translate_run.log" });
    fs.rmSync(file);
    await r.op("tail");
    assert.equal(r.view().selected, null);
    assert.deepEqual(r.view().note, { code: "gone" });
  });
});

describe("clientError (contract C-B)", () => {
  it("keeps a script error's message, source and line, cut to one short line", () => {
    assert.deepEqual(parseFromScreen({ type: "clientError", message: "x is not defined", source: "logs.js", line: 12 }),
      // The report also carries the page's context and stack; a report that sends neither gets empty strings.
      { type: "clientError", message: "x is not defined", source: "logs.js", line: 12, context: "", stack: "" });
    const long = parseFromScreen({ type: "clientError", message: "a\nb ".repeat(1000), source: 5, line: -1 });
    assert.ok(long && long.type === "clientError");
    if (long && long.type === "clientError") {
      assert.ok(long.message.length <= MAX_CLIENT_ERROR);
      assert.ok(!long.message.includes("\n"));
      assert.equal(long.source, "");
      assert.equal(long.line, null);
    }
    // A report with no message is refused.
    assert.equal(parseFromScreen({ type: "clientError", message: "  " }), null);
    assert.equal(parseFromScreen({ type: "clientError" }), null);
  });
});

// ---- the screen script ---------------------------------------------------------------

/** Load screens.html's scripts, open Check at Logs and send one view model. */
function screen(state: unknown) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const strings = Object.assign({}, ...["kit", "logs"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  const send = (m: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(m)));
  send({ type: "init", section: "audit", active: "logs", dev: false, features: {}, strings,
    tabs: [{ id: "reports", label: "Reports", count: null }, { id: "logs", label: "Logs", count: null }],
    frame: { project: { name: "my_app", folder: path.resolve("my_app") }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  send({ type: "tab", tab: "logs", state, version: 1 });
  win.advance(0);
  const visible = (n: FakeElement) => {
    for (let at: FakeElement | null = n; at; at = at.parentNode) {
      if (at.hidden) { return false; }
    }
    return true;
  };
  return { win, root, posted, send,
    button: (label: string) => root.findAll((n) => n.tagName === "button" && visible(n)).find((b) => b.textContent === label) };
}

/** A view model with one failed and one running log; `selected` picks the running one. */
function state(selected: boolean): LogsView {
  const at = "2026-12-10T14:01:02.000Z";
  return {
    folders: [path.resolve("my_app", "reports")],
    rows: [
      { id: "a.log", what: "Translating 12 texts", project: "my_app", at, size: 2048, outcome: "failed", cause: "Ollama is not running" },
      { id: "b.log", what: "Checking the project", project: null, at, size: 10, outcome: "running", cause: null },
    ],
    selected: selected ? { id: "b.log", name: "b.log", what: "Checking the project", path: "C:/r/b.log", outcome: "running",
      cause: null, text: "<b>not markup</b>\n", cut: false, ref: "tok1", canOpenFolder: true } : null,
    note: null,
  };
}

describe("logs: the screen", () => {
  it("lists rows with their cause and fix sentence; a row click sends its id, never a path", () => {
    const s = screen(state(false));
    assert.ok(s.root.textContent.includes("Cause: Ollama is not running"));
    // The outcome is said in words on the row, not only by its icon.
    assert.ok(s.root.textContent.includes("Failed"));
    const row = s.root.findAll((n) => n.tagName === "button" && n.textContent.includes("Translating 12 texts"))[0];
    row.click();
    assert.deepEqual(s.posted.at(-1), { type: "op", tab: "logs", op: "select", args: { id: "a.log" } });
  });

  it("shows the chosen log as plain text with Open in Editor by token; a running log points to Activity, not followed here", () => {
    const s = screen(state(true));
    // The tab's own <pre> (the frame's run bar has one of its own for live output).
    const pre = s.root.findAll((n) => n.tagName === "pre" && (n.getAttribute("class") || "").includes("logs-text"))[0];
    assert.equal(pre.textContent, "<b>not markup</b>\n");
    assert.equal(pre.findAll((n) => n.tagName === "b").length, 0, "text, never markup");
    s.button("Open in Editor")!.click();
    assert.deepEqual(s.posted.at(-1), { type: "openRef", ref: "tok1" });
    // Activity plan surface 13: no tail every 2 seconds; the list is read again every 5 seconds only.
    const before = s.posted.length;
    s.win.advance(2000);
    assert.deepEqual(s.posted.slice(before), []);
    s.win.advance(3000);
    assert.deepEqual(s.posted.slice(before), [{ type: "op", tab: "logs", op: "tail", args: null }]);
    s.button("Follow It on Activity")!.click();
    assert.deepEqual(s.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "activity" });
  });

  // Style guide 7.11: the server and engine event logs never get an end line, so "ended" is information, not a warning.
  it("an ended log is neutral, with no warning and no advice to run it again", () => {
    const base = state(false);
    const s = screen({ ...base, rows: [{ ...base.rows[0], what: "Ollama server", outcome: "ended", cause: null }],
      selected: { ...state(true).selected!, what: "Ollama server", outcome: "ended" } });
    assert.ok(s.root.textContent.includes("No result was recorded."));
    assert.ok(!s.root.textContent.includes("run it again"));
    assert.equal(s.root.findAll((n) => /attention|problem/.test(n.getAttribute("class") || "")).length, 0);
  });

  it("says when a log will appear when there are none", () => {
    const s = screen({ folders: [path.resolve("my_app", "reports")], rows: [], selected: null, note: null });
    assert.ok(s.root.textContent.includes("No logs yet. One appears here when"));
  });

  it("opens the chosen log from its path too", () => {
    const s = screen(state(true));
    s.root.findAll((n) => n.tagName === "a" && n.textContent === "C:/r/b.log")[0].click();
    assert.deepEqual(s.posted.at(-1), { type: "openRef", ref: "tok1" });
  });

  it("reports a script error of the page to the extension, at most 20 per page load", () => {
    const s = screen(state(false));
    const listeners = (s.win as unknown as { listeners: Map<string, ((e: unknown) => void)[]> }).listeners.get("error")!;
    for (let i = 0; i < 30; i += 1) {
      listeners.forEach((fn) => fn({ message: "boom", filename: "logs.js", lineno: 3 }));
    }
    const errors = s.posted.filter((m) => m.type === "clientError");
    assert.equal(errors.length, 20);
    assert.deepEqual(errors[0], { type: "clientError", message: "boom", source: "logs.js", line: 3, context: "window error", stack: "" });
  });
});
