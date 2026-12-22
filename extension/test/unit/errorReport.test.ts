/*
 * errorReport.ts: the central error facility. Throttling of identical repeats, never throwing, never looping, the
 * structured result, the rotating file, the wrappers and the global safety net. No editor and no real process.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";

import {
  ProcessLike, ReportedError, appendRotating, clock12, configureErrorReporting, errorLogFile, installGlobalSafetyNet,
  reportError, resetErrorReporting, safe, safeCommand, safeHandler, zoneOffset,
} from "../../src/errorReport";

/** A recording set of sinks; `clock` is moved by the tests. */
function harness(over: Partial<Parameters<typeof configureErrorReporting>[0]> = {}) {
  const channel: string[] = [];
  const toasts: { severity: string; text: string; labels: string[]; click: (label?: string) => void }[] = [];
  const opened: string[] = [];
  let shownOutput = 0;
  const clock = { at: new Date(2026, 11, 14, 15, 7, 12).getTime() };
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "errreport-"));
  const logFile = errorLogFile(dir);
  configureErrorReporting({
    t: (m, a) => (a ? m.replace(/\{(\w+)\}/g, (_x, k: string) => String(a[k])) : m),
    now: () => new Date(clock.at), newId: () => "abc12345", channel: (e) => channel.push(e), logFile,
    toast: (severity, text, labels) => new Promise((resolve) => { toasts.push({ severity, text, labels, click: resolve }); }),
    showOutput: () => { shownOutput += 1; }, openLog: (f) => opened.push(f), ...over,
  });
  return { channel, toasts, opened, clock, logFile, dir, shown: () => shownOutput };
}

describe("errorReport", () => {
  beforeEach(() => resetErrorReporting());
  afterEach(() => resetErrorReporting());

  it("writes a structured entry to the channel and the file, and raises one notification", () => {
    const h = harness();
    const e = reportError("screen run op start", new Error("disk full\nsecond line"), { what: "The run did not start.", paths: ["C:\\p\\a.json"], command: "py x", exitCode: 2, stderrTail: "boom" });
    assert.equal(e.id, "abc12345");
    assert.equal(e.why, "disk full.");
    assert.match(e.text, /^The run did not start\. disk full\. Open \[the log\]\(log:last\)/);
    assert.deepEqual(e.paths, ["C:\\p\\a.json"]);
    assert.equal(e.logFile, h.logFile);
    const file = fs.readFileSync(h.logFile, "utf8");
    assert.match(file, /\[2026-12-14 03:07:12 PM [+-]\d{4}\] ERROR #abc12345 screen run op start/);
    assert.match(file, /exit code: 2/);
    assert.match(file, /stack:/);
    assert.equal(h.channel.length, 1);
    assert.equal(h.toasts.length, 1);
    assert.deepEqual(h.toasts[0].labels, ["Show Output", "Open Log"]);
  });

  it("throttles identical repeats: counted and logged in one line, notified once, again after the window", () => {
    const h = harness();
    for (let i = 0; i < 4; i += 1) {
      reportError("loop", new Error("same"));
    }
    assert.equal(h.toasts.length, 1);
    // Only the first occurrence is written; the three repeats are counted, not logged.
    assert.equal(h.channel.length, 1);
    h.clock.at += 6 * 60_000;
    const again = reportError("loop", new Error("same"));
    // The next window starts with one summary line carrying the count, then the full entry.
    assert.equal(h.channel.length, 2);
    assert.match(h.channel[1], /x 3 identical repeats since the last entry \(first .* [+-]\d{4}, last .* [+-]\d{4}\)/);
    assert.equal(h.toasts.length, 2);
    assert.match(h.toasts[1].text, /3 more times/);
    assert.equal(again.count, 5);
    // A different message is a different failure.
    reportError("loop", new Error("other"));
    assert.equal(h.toasts.length, 3);
  });

  it("throttleKey makes a message with a changing number one failure", () => {
    const h = harness();
    for (let i = 0; i < 5; i += 1) {
      reportError("screen script", new Error(`row ${i} is undefined (page.js:${100 + i})`), { throttleKey: "row # is undefined (page.js:#)" });
    }
    assert.equal(h.toasts.length, 1, "one toast for the five");
    assert.equal(h.channel.length, 1, "one logged entry for the five");
  });

  it("quiet skips the notification but still logs and returns the error", () => {
    const h = harness();
    const e = reportError("card", new Error("x"), { quiet: true });
    assert.equal(h.toasts.length, 0);
    assert.equal(h.channel.length, 1);
    assert.ok(e.text);
  });

  it("buttons: Show Output, Open Log and the fix run their action", async () => {
    const h = harness();
    let fixed = 0;
    reportError("a", new Error("one"), { fix: { label: "Start Helper", run: () => { fixed += 1; } } });
    assert.deepEqual(h.toasts[0].labels, ["Show Output", "Open Log", "Start Helper"]);
    h.toasts[0].click("Start Helper");
    h.toasts[0].click("Show Output");
    await new Promise((r) => setImmediate(r));
    assert.equal(fixed, 1);
    reportError("b", new Error("two"));
    h.toasts[1].click("Open Log");
    await new Promise((r) => setImmediate(r));
    assert.deepEqual(h.opened, [h.logFile]);
  });

  it("Copy Path sits after Open Log and copies the same file, only when the sink can copy", async () => {
    const copied: string[] = [];
    const h = harness({ copyPath: (f) => { copied.push(f); } });
    reportError("a", new Error("one"));
    assert.deepEqual(h.toasts[0].labels, ["Show Output", "Open Log", "Copy Path"]);
    h.toasts[0].click("Copy Path");
    await new Promise((r) => setImmediate(r));
    assert.deepEqual(copied, [h.logFile]);
    // Nothing opened: Copy Path is not Open Log.
    assert.deepEqual(h.opened, []);
  });

  it("never throws: failing sinks, hostile errors, unconfigured state", () => {
    harness({ channel: () => { throw new Error("channel down"); }, toast: () => { throw new Error("toast down"); },
      logFile: () => { throw new Error("no folder"); } });
    const hostile = { get message(): string { throw new Error("getter"); } };
    assert.doesNotThrow(() => reportError("x", hostile));
    assert.doesNotThrow(() => reportError("x", null));
    assert.doesNotThrow(() => reportError("x", undefined, { fix: { label: "f", run: () => { throw new Error("no"); } } }));
    resetErrorReporting();
    const e = reportError("early", new Error("before configure"));
    assert.equal(e.logFile, null);
    assert.match(e.why, /before configure/);
  });

  it("never loops: a sink that reports again is swallowed", () => {
    let depth = 0;
    const h = harness({ channel: () => { depth += 1; reportError("inner", new Error("from sink")); } });
    reportError("outer", new Error("first"));
    assert.equal(depth, 1);
    assert.equal(h.toasts.length, 1);
  });

  it("redacts keys in the log", () => {
    const h = harness();
    reportError("k", new Error("failed"), { stderrTail: "token=abcdefghijklmnop12345" });
    assert.doesNotMatch(fs.readFileSync(h.logFile, "utf8"), /abcdefghijklmnop12345/);
  });

  it("a child failure entry names cwd, exit code, signal, pid, duration, last step, child log and machine figures; the tail is capped at 20 lines", () => {
    const h = harness();
    const tail = Array.from({ length: 30 }, (_v, n) => `line ${n}`).join("\n");
    reportError("check child", new Error("check command timeout"), { quiet: true, severity: "warning", command: "py translate.py health C:\\p",
      cwd: os.tmpdir(), exitCode: null, signal: "SIGTERM", pid: 4321, durationMs: 600_000, lastStep: "Reading files, 3 of 9",
      childLog: "C:\\logs\\health.log", stderrTail: tail });
    const file = fs.readFileSync(h.logFile, "utf8");
    assert.match(file, /cwd: /);
    assert.match(file, /signal: SIGTERM/);
    assert.match(file, /child pid: 4321/);
    assert.match(file, /duration: 600\.0 s/);
    assert.match(file, /last step: Reading files, 3 of 9/);
    assert.match(file, /child log: C:\\logs\\health\.log/);
    assert.match(file, /machine: free memory [\d.]+ of [\d.]+ GB, extension heap \d+ MB/);
    // The last 20 of 30 lines: line 10 is the first kept, line 9 is gone.
    assert.match(file, /    line 10\n/);
    assert.doesNotMatch(file, /line 9\n/);
  });

  it("zoneOffset writes the UTC offset as +hhmm / -hhmm", () => {
    assert.match(zoneOffset(new Date(2026, 0, 2)), /^[+-]\d{4}$/);
  });

  it("clock12 uses the 12-hour clock", () => {
    assert.match(clock12(new Date(2026, 0, 2, 0, 5, 9)), /12:05:09 AM$/);
    assert.match(clock12(new Date(2026, 0, 2, 12, 0, 0)), /12:00:00 PM$/);
  });

  it("the file rotates by size and keeps a bounded number of old files", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "errrot-"));
    const file = path.join(dir, "errors.log");
    for (let i = 0; i < 12; i += 1) {
      assert.ok(appendRotating(file, "x".repeat(40), 100, 3));
    }
    const names = fs.readdirSync(dir).sort();
    assert.deepEqual(names, ["errors.1.log", "errors.2.log", "errors.3.log", "errors.log"]);
    assert.equal(appendRotating(path.join(dir, "errors.log", "nope", "a.log"), "x"), false);
  });

  it("safe: sync and async failures are reported, onError gets the structured error, results pass through", async () => {
    const h = harness();
    assert.equal(safe("s", () => 5), 5);
    assert.equal(await safe("s", async () => 6), 6);
    let got: ReportedError | null = null;
    assert.equal(safe("s", () => { throw new Error("sync"); }, { onError: (e) => { got = e; } }), undefined);
    assert.equal(await safe("s", async () => { throw new Error("async"); }), undefined);
    assert.equal((got as ReportedError | null)?.why, "sync.");
    assert.equal(h.toasts.length, 2);
    // A failing onError does not throw out of safe.
    assert.doesNotThrow(() => safe("s2", () => { throw new Error("y"); }, { onError: () => { throw new Error("z"); } }));
  });

  it("safeCommand and safeHandler keep arguments and name their context", async () => {
    const h = harness();
    const ok = safeCommand("saropaTranslate.x", (a: number, b: number) => a + b);
    assert.equal(ok(1, 2), 3);
    const bad = safeCommand("saropaTranslate.x", async () => { throw new Error("nope"); });
    assert.equal(await bad(), undefined);
    assert.match(h.channel[0], /command saropaTranslate\.x/);
    const handler = safeHandler("screen message", (m: string) => { throw new Error(m); });
    assert.equal(handler("bad"), undefined);
    assert.match(h.channel[1], /screen message/);
  });

  it("the global safety net reports only failures that belong to this extension, and can be removed", () => {
    const h = harness();
    const handlers: Record<string, (x: never) => void> = {};
    const proc: ProcessLike = {
      on: (event: string, fn: (x: never) => void) => { handlers[event] = fn; return proc; },
      off: (event: string) => { delete handlers[event]; return proc; },
    } as ProcessLike;
    const dispose = installGlobalSafetyNet(proc, (err) => /extension\\out\\a\.js/.test(String((err as Error)?.stack ?? "")));
    const ours = new Error("ours");
    ours.stack = "Error: ours\n at x (C:\\saropa_translate\\extension\\out\\a.js:1:1)";
    handlers.unhandledRejection(ours as never);
    handlers.uncaughtException(ours as never);
    handlers.unhandledRejection(new Error("someone else's") as never);
    assert.equal(h.channel.length, 2);
    assert.match(h.channel[0], /unhandled rejection/);
    assert.match(h.channel[1], /uncaught exception/);
    dispose();
    assert.deepEqual(Object.keys(handlers), []);
  });
});
