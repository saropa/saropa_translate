/*
 * Heavy check kinds run one at a time, and a check that timed out is not started again by every focus (health timeouts:
 * nine children read the same large history files together and all hit the ten-minute limit, then were queued again at
 * each window focus). Fake timers and fake kinds only: no process, no file.
 */
import * as assert from "node:assert/strict";
import * as path from "node:path";
import { describe, it } from "node:test";

import { BACKOFF_BASE_MS, BACKOFF_MAX_MS, Scheduler, backoffMs, timeoutLine } from "../../src/checks/scheduler";
import { CheckContext, CheckDefinition, CheckFailed, CheckKind, CliResult, PrereqData } from "../../src/checks/types";
import { FakeTimers, flush } from "./fakeChild";

const FOLDER = path.resolve("proj");

/** A prerequisite result that lets every kind run. */
const PREREQ: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** A command result that ended in the time limit. */
const TIMEOUT: CliResult = { code: null, stdout: "", stderr: "", json: null, reason: "timeout" };

/** A heavy kind whose runs the test ends by hand, as data or as a command that timed out. */
class HeavyKind {
  runs = 0;
  private open: { end(timedOut: boolean): void }[] = [];
  readonly def: CheckDefinition;

  constructor(kind: CheckKind) {
    this.def = { kind, triggers: { focus: true }, needsFolder: true, heavy: true, run: (ctx) => {
      this.runs += 1;
      return new Promise((resolve, reject) => {
        this.open.push({ end: (timedOut) => {
          if (!timedOut) {
            resolve({ ok: true });
            return;
          }
          // The command timed out: the kind fails the way parseHealth does for a timeout.
          void ctx.cli(["health"]).then(() => reject(new CheckFailed("The project check took too long and was stopped.", "")));
        } });
      });
    } };
  }

  /** End the oldest open run with data, or with a timed-out command. */
  end(timedOut = false): void {
    this.open.shift()?.end(timedOut);
  }
}

/** A scheduler over heavy kinds; every command answers as a timeout. */
function make(kinds: HeavyKind[]) {
  const timers = new FakeTimers();
  const logs: string[] = [];
  const prereq: CheckDefinition = { kind: "prereq", triggers: {}, needsFolder: false, run: () => Promise.resolve(PREREQ) };
  const s = new Scheduler({
    definitions: [prereq, ...kinds.map((k) => k.def)],
    context: () => ({ cli: () => Promise.resolve(TIMEOUT) }) as unknown as CheckContext,
    cache: null, timers, now: () => new Date(timers.now), folder: () => FOLDER,
    failureLog: (kind, text) => { logs.push(text); return `reports/${kind}.log`; },
    log: (line) => logs.push(line),
    debounceMs: 2000,
  });
  return { s, timers, logs };
}

describe("heavy checks run one at a time", () => {
  it("a second heavy kind waits for the first and starts when it ends", async () => {
    const a = new HeavyKind("project");
    const b = new HeavyKind("failed");
    const { s } = make([a, b]);
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    s.request("failed", "t");
    await flush();
    assert.equal(a.runs, 1);
    assert.equal(b.runs, 0, "held back while the project check runs");
    a.end();
    await flush();
    assert.equal(b.runs, 1, "started by the end of the first");
  });

  it("three waiting kinds start one after another, never together", async () => {
    const kinds = [new HeavyKind("project"), new HeavyKind("failed"), new HeavyKind("handover")];
    const { s } = make(kinds);
    s.request("prereq", "t");
    await flush();
    kinds.forEach((k) => s.request(k.def.kind, "t"));
    await flush();
    assert.deepEqual(kinds.map((k) => k.runs), [1, 0, 0]);
    kinds[0].end();
    await flush();
    assert.deepEqual(kinds.map((k) => k.runs), [1, 1, 0]);
    kinds[1].end();
    await flush();
    assert.deepEqual(kinds.map((k) => k.runs), [1, 1, 1]);
  });

  it("a kind that is not heavy is never held back", async () => {
    const a = new HeavyKind("project");
    const light = new HeavyKind("git");
    light.def.heavy = false;
    const { s } = make([a, light]);
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    s.request("git", "t");
    await flush();
    assert.equal(light.runs, 1);
  });
});

describe("back-off after a timeout", () => {
  it("doubles from five minutes and stops at an hour", () => {
    assert.equal(backoffMs(1), BACKOFF_BASE_MS);
    assert.equal(backoffMs(2), 2 * BACKOFF_BASE_MS);
    assert.equal(backoffMs(3), 4 * BACKOFF_BASE_MS);
    assert.equal(backoffMs(20), BACKOFF_MAX_MS);
  });

  it("a focus does not rerun a timed-out kind until the wait is over; Refresh does", async () => {
    const k = new HeavyKind("project");
    const { s, timers } = make([k]);
    s.request("prereq", "t");
    await flush();
    s.request("project", "startup");
    await flush();
    k.end(true);
    await flush();
    assert.equal(k.runs, 1);
    s.focus();
    await flush();
    assert.equal(k.runs, 1, "focus is ignored during the back-off");
    assert.equal(s.isStale("project"), false, "a tab opening does not rerun it either");
    timers.advance(BACKOFF_BASE_MS - 1);
    s.focus();
    await flush();
    assert.equal(k.runs, 1, "still waiting one millisecond before the end");
    s.request("project", "refresh");
    await flush();
    assert.equal(k.runs, 2, "Refresh runs it at once");
    k.end();
    await flush();
    timers.advance(1);
    s.request("project", "focus");
    await flush();
    assert.equal(k.runs, 3, "a good run cleared the back-off");
  });

  it("each timeout in a row doubles the wait and the failure line names it", async () => {
    const k = new HeavyKind("project");
    const { s, timers } = make([k]);
    s.request("prereq", "t");
    await flush();
    s.request("project", "startup");
    await flush();
    k.end(true);
    await flush();
    timers.advance(BACKOFF_BASE_MS);
    s.request("project", "focus");
    await flush();
    assert.equal(k.runs, 2);
    k.end(true);
    await flush();
    const failed = s.get("project");
    assert.equal(failed?.ok, false);
    assert.ok(failed?.error?.line.includes("10 minutes and was stopped"), failed?.error?.line);
    assert.ok(failed?.error?.line.includes("again by itself in 10 minutes"), failed?.error?.line);
    assert.equal(failed?.error?.log, "reports/project.log", "the card gets a log to open");
    assert.equal(failed?.error?.cause, undefined, "no run-style cause card for a check timeout");
    timers.advance(2 * BACKOFF_BASE_MS - 1);
    s.focus();
    await flush();
    assert.equal(k.runs, 2);
  });

  it("the timeout line says what failed, why and what to do, without first person", () => {
    const line = timeoutLine("project", 5);
    assert.ok(/took longer than 10 minutes/.test(line));
    assert.ok(/Refresh/.test(line) && /log/.test(line));
    assert.ok(!/\b(I|we|my|our)\b/i.test(line));
  });
});
