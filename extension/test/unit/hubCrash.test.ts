/*
 * The hub crash envelope (hub/crash.py exit code 70 and the daemon's HTTP 500 with error.cause): fixture envelopes are
 * read into plain what / why / todo, and every consumer shows those words instead of a traceback tail or "http-500".
 * Also covers the listener traps of the child-process code: a throwing listener body is reported and cannot hang a run.
 */
import * as assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import { runCheckChild } from "../../src/checks/scheduler";
import { DaemonClient, envelopeError } from "../../src/daemonClient";
import { configureErrorReporting, reportError, resetErrorReporting } from "../../src/errorReport";
import { HUB_CRASH_EXIT, crashFromText, crashFromValue, crashSentence, crashText } from "../../src/hubCrash";
import { RunService, RunServiceDeps } from "../../src/screens/runService";
import { safeSpawn } from "../../src/safeSpawn";
import { HubError, Session } from "../../src/types";
import { FakeSpawn, flush } from "./fakeChild";
import { t as plainT } from "./helpers";

const t = (m: string, a?: Record<string, string | number>) => (a ? m.replace(/\{(\w+)\}/g, (_x, k: string) => String(a[k])) : m);

/** The CLI envelope of hub/crash.py (a --json command that crashed). */
const CLI_CRASH = { ok: false, v: 1, cause: { code: "file_locked", what: "The language file could not be saved.",
  why: "A file could not be written, because another program holds it or the folder is protected.",
  todo: "Close the program that holds the file, then run it again." },
detail: "PermissionError: [WinError 32]", log: "C:\\hub\\reports\\errors.log", exit_code: 70 };

/** The daemon's HTTP 500 envelope (daemon/server.py handle, api.error with cause). */
const DAEMON_500 = { ok: false, kind: "", error: { code: "unavailable", problems: ["internal error (reference ab12cd34); the details are in the background helper's log"],
  cause: { code: "helper_request_failed", reference: "ab12cd34", log: "C:\\hub\\reports\\errors.log",
    what: "The background helper could not finish this request.", why: "It hit an unexpected error (KeyError).",
    todo: "Open the helper's log and look for the reference, then report it if it repeats." } } };

describe("hub crash envelope reader", () => {
  it("reads the CLI envelope: plain words, detail, log and exit code 70", () => {
    const crash = crashFromValue(CLI_CRASH);
    assert.ok(crash);
    assert.equal(crash.code, "file_locked");
    assert.equal(crash.what, "The language file could not be saved.");
    assert.equal(crash.todo, "Close the program that holds the file, then run it again.");
    assert.equal(crash.detail, "PermissionError: [WinError 32]");
    assert.equal(crash.log, "C:\\hub\\reports\\errors.log");
    assert.equal(crash.exitCode, HUB_CRASH_EXIT);
  });

  it("reads the daemon's error.cause with its reference and log", () => {
    const crash = crashFromValue(DAEMON_500);
    assert.ok(crash);
    assert.equal(crash.reference, "ab12cd34");
    assert.equal(crash.log, "C:\\hub\\reports\\errors.log");
    assert.match(crashText(crash), /could not finish this request\. It hit an unexpected error \(KeyError\)\. Open the helper's log/);
  });

  it("reads an envelope from stdout: the whole text, or its last line after progress lines", () => {
    assert.equal(crashFromText(JSON.stringify(CLI_CRASH))?.code, "file_locked");
    assert.equal(crashFromText(`working...\nstill working\n${JSON.stringify(CLI_CRASH)}\n`)?.code, "file_locked");
  });

  it("is null for a success, a refusal with no cause, a cause with no words, prose and broken JSON", () => {
    assert.equal(crashFromValue({ ok: true, cause: CLI_CRASH.cause }), null);
    assert.equal(crashFromValue({ ok: false, kind: "x", error: { code: "invalid", problems: ["bad"] } }), null);
    assert.equal(crashFromValue({ ok: false, cause: { code: "x" } }), null);
    assert.equal(crashFromText("Traceback (most recent call last):\n  boom"), null);
    assert.equal(crashFromText("{half"), null);
    assert.equal(crashFromText(""), null);
    assert.equal(crashFromValue(null), null);
  });

  it("keeps only strings, removes keys and color codes and cuts a long sentence", () => {
    const crash = crashFromValue({ ok: false, cause: { code: 5, what: "\u001b[31mFailed\u001b[0m", why: "x".repeat(2000), todo: { a: 1 } } });
    assert.ok(crash);
    assert.equal(crash.code, "unknown");
    assert.equal(crash.what, "Failed");
    assert.ok(crash.why.length <= 400);
    assert.equal(crash.todo, "");
    assert.equal(crashSentence(crash).startsWith("Failed. xxx"), true);
  });
});

describe("hub crash in the daemon client", () => {
  const SESSION: Session = { schema: "daemon-session.v1", url: "http://127.0.0.1:41234", port: 41234, token: "tok-fake" };
  const entries: string[] = [];
  beforeEach(() => {
    entries.length = 0;
    resetErrorReporting();
    configureErrorReporting({ t, channel: (e) => entries.push(e), toast: () => new Promise(() => undefined), showOutput: () => undefined, openLog: () => undefined });
  });
  afterEach(() => resetErrorReporting());

  it("a 500 with error.cause becomes a HubError with the plain words first in problems", () => {
    const err = envelopeError(500, DAEMON_500, "GET http://127.0.0.1:41234/api/status");
    assert.equal(err.code, "unavailable");
    assert.ok(err.crash);
    assert.match(err.problems[0], /^The background helper could not finish this request\. It hit an unexpected error/);
    // The helper's original problem line stays after the plain words.
    assert.match(err.problems[1], /reference ab12cd34/);
  });

  it("a refusal with no cause keeps its old shape (no crash, problems unchanged)", () => {
    const err = envelopeError(400, { ok: false, error: { code: "invalid", problems: ["bad"] } });
    assert.equal(err.crash, null);
    assert.deepEqual(err.problems, ["bad"]);
  });

  it("the client logs the crash with the helper's log path and reference, then throws it", async () => {
    const client = new DaemonClient(() => SESSION, async () => ({ status: 500, body: JSON.stringify(DAEMON_500) }));
    await assert.rejects(() => client.status(), (err: unknown) => err instanceof HubError && err.crash?.reference === "ab12cd34");
    assert.equal(entries.length, 1);
    assert.match(entries[0], /what: The background helper could not finish this request\./);
    assert.match(entries[0], /why: It hit an unexpected error \(KeyError\)\./);
    assert.match(entries[0], /errors\.log/);
    assert.match(entries[0], /reference ab12cd34/);
  });

  it("reportError words a HubError crash with the hub's what / why / todo and lists its log", () => {
    const toasts: string[] = [];
    resetErrorReporting();
    configureErrorReporting({ t, channel: () => undefined, toast: (_s, text) => { toasts.push(text); return new Promise(() => undefined); },
      showOutput: () => undefined, openLog: () => undefined });
    const shown = reportError("test hub crash", envelopeError(500, DAEMON_500));
    assert.equal(shown.what, "The background helper could not finish this request.");
    assert.equal(shown.why, "It hit an unexpected error (KeyError).");
    assert.match(shown.todo, /^Open the helper's log/);
    assert.deepEqual(shown.paths, ["C:\\hub\\reports\\errors.log"]);
    assert.match(toasts[0], /could not finish this request\. It hit an unexpected error \(KeyError\)\. Open the helper's log/);
    // The caller's own words still win over the hub's.
    resetErrorReporting();
    configureErrorReporting({ t, channel: () => undefined, toast: () => new Promise(() => undefined), showOutput: () => undefined, openLog: () => undefined });
    assert.equal(reportError("test own words", envelopeError(500, DAEMON_500), { what: "Own words." }).what, "Own words.");
  });
});

describe("hub crash in a check child", () => {
  const entries: string[] = [];
  beforeEach(() => {
    entries.length = 0;
    resetErrorReporting();
    configureErrorReporting({ t, channel: (e) => entries.push(e), toast: () => new Promise(() => undefined), showOutput: () => undefined, openLog: () => undefined });
  });
  afterEach(() => resetErrorReporting());

  it("a crash envelope on stdout becomes the cause detail, and the log entry carries the plain words and exit code 70", async () => {
    const fake = new FakeSpawn();
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: {}, timeoutMs: 60_000, progress: () => undefined });
    fake.last.child.out(JSON.stringify(CLI_CRASH)).close(70);
    const result = await done;
    assert.equal(result.code, 70);
    assert.equal(result.cause?.code, "unknown");
    assert.match(String(result.cause?.facts.detail), /The language file could not be saved\. A file could not be written/);
    const entry = entries.find((e) => e.includes("check child crash"));
    assert.ok(entry);
    assert.match(entry, /exit code: 70/);
    assert.match(entry, /what: The language file could not be saved\./);
    assert.match(entry, /errors\.log/);
  });
});

describe("listener traps", () => {
  const entries: string[] = [];
  beforeEach(() => {
    entries.length = 0;
    resetErrorReporting();
    configureErrorReporting({ t, channel: (e) => entries.push(e), toast: () => new Promise(() => undefined), showOutput: () => undefined, openLog: () => undefined });
  });
  afterEach(() => resetErrorReporting());

  /** A chunk whose text conversion throws: the body of a data listener fails on it. */
  const hostile = { toString: () => { throw new Error("hostile chunk"); } };

  it("safeSpawn: a throwing data listener is reported and the run still ends with its exit code", async () => {
    const fake = new FakeSpawn();
    const p = safeSpawn({ context: "test spawn", file: "tool", args: [], t, spawn: fake.spawn });
    fake.last.child.stdout.emit("data", hostile);
    fake.last.child.out("fine").close(0);
    const r = await p;
    assert.equal(r.ok, true);
    assert.equal(r.stdout, "fine");
    assert.match(entries[0], /test spawn stdout/);
    assert.match(entries[0], /hostile chunk/);
  });

  it("runCheckChild: a throwing progress listener is reported and the check still ends", async () => {
    const fake = new FakeSpawn();
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: {}, timeoutMs: 60_000, progress: () => undefined });
    fake.last.child.stderr.emit("data", hostile);
    fake.last.child.out("{}").close(0);
    const result = await done;
    assert.equal(result.code, 0);
    assert.ok(entries.some((e) => e.includes("check progress")));
  });

  it("runCheckChild: a throwing output listener ends the check with a failure instead of hanging", async () => {
    const fake = new FakeSpawn();
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: {}, timeoutMs: 60_000, progress: () => undefined });
    // A chunk whose length cannot be read: the output buffer throws on it.
    fake.last.child.stdout.emit("data", Object.defineProperty({}, "length", { get: () => { throw new Error("hostile length"); } }));
    const result = await Promise.race([done, flush(5).then(() => "hung" as const)]);
    assert.notEqual(result, "hung");
    assert.equal((result as { reason: string }).reason, "exit");
    assert.ok(entries.some((e) => e.includes("check stdout")));
  });
});

describe("hub crash in a run", () => {
  it("a run whose hub crashed ends with the hub's plain words as its summary, not a traceback tail", async () => {
    resetErrorReporting();
    const entries: string[] = [];
    configureErrorReporting({ t, channel: (e) => entries.push(e), toast: () => new Promise(() => undefined), showOutput: () => undefined, openLog: () => undefined });
    const spawn = new FakeSpawn();
    const states: Array<{ phase: string; summary?: string }> = [];
    let n = 0;
    const s = new RunService({
      t: plainT, repo: () => "T", python: () => ["py"], logRoot: () => require("node:os").tmpdir(), env: () => ({}), now: () => new Date(1_800_000_000_000),
      suspendWatch: () => ({ dispose: () => undefined }), requestCheck: () => undefined, onChange: (_s: unknown, run: { phase: string; summary?: string }) => states.push(run),
      spawn: spawn.spawn, newId: () => `r${++n}`, writeLog: () => "L", project: () => "D:\\src\\my_app",
    } as unknown as RunServiceDeps);
    const outcome = s.start({ tab: "translate", label: "Checking", script: "translate", args: ["check", "--json"], log: "onFailure" });
    // The traceback goes to stderr, the plain envelope to stdout, then the crash exit code.
    spawn.last.child.err("Traceback (most recent call last):\n  File x\nPermissionError: [WinError 32]\n");
    spawn.last.child.out(JSON.stringify(CLI_CRASH)).close(70);
    await outcome;
    await flush();
    const end = states[states.length - 1];
    assert.equal(end.phase, "failed");
    assert.match(end.summary ?? "", /The language file could not be saved\. A file could not be written/);
    assert.match(end.summary ?? "", /Close the program that holds the file, then run it again\./);
    assert.doesNotMatch(end.summary ?? "", /Traceback|WinError/);
    const entry = entries.find((e) => e.includes("run translate"));
    assert.ok(entry);
    assert.match(entry, /exit code: 70/);
    assert.match(entry, /what: The language file could not be saved\./);
    resetErrorReporting();
  });
});
