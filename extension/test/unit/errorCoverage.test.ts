/*
 * Error coverage of the G3/G5/G6 sites: failures that used to be swallowed (non-JSON check output, an unreadable
 * Python probe, a bad lookup reply line, a throwing timer or batch handler, a missing git program, a failing chats
 * lookup) now reach reportError with a distinct context. The sinks record the Output entries; no editor, no real tool.
 */
import * as assert from "node:assert/strict";
import * as os from "node:os";
import { afterEach, beforeEach, describe, it } from "node:test";
import { ChildProcess } from "node:child_process";
import { EventEmitter } from "node:events";

import { Debouncer } from "../../src/checks/watch";
import { parseProbe } from "../../src/checks/kinds/prereq";
import { runCheckChild } from "../../src/checks/scheduler";
import { configureErrorReporting, resetErrorReporting } from "../../src/errorReport";
import { gitRunner, setGitPath } from "../../src/git/gitCli";
import { LookupClient } from "../../src/services/lookup";
import { withTimeout } from "../../src/siblings/chats";
import { FakeSpawn, FakeTimers } from "./fakeChild";

/** Route the facility to an array of entries (the Output channel text), with no file and no notification. */
function record(): string[] {
  const entries: string[] = [];
  configureErrorReporting({
    t: (m, a) => (a ? m.replace(/\{(\w+)\}/g, (_x, k: string) => String(a[k])) : m),
    channel: (e) => entries.push(e), logFile: null,
    toast: () => new Promise(() => undefined), showOutput: () => undefined, openLog: () => undefined,
  });
  return entries;
}

describe("error coverage (G3, G5, G6)", () => {
  let entries: string[];
  beforeEach(() => { resetErrorReporting(); entries = record(); });
  afterEach(() => { resetErrorReporting(); setGitPath(null); });

  it("a check that prints non-JSON is reported with the head of its output", async () => {
    const fake = new FakeSpawn();
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: {}, timeoutMs: 60_000, progress: () => undefined });
    fake.last.child.out("Traceback (most recent call last): boom").close(0);
    const r = await done;
    assert.equal(r.json, null);
    assert.ok(entries.some((e) => e.includes("check output not json") && e.includes("Traceback")), entries.join("\n"));
  });

  it("an unreadable Python probe line is reported, and still parses as null", () => {
    assert.equal(parseProbe("Python was not found; run without arguments to install"), null);
    assert.ok(entries.some((e) => e.includes("prereq probe parse")));
  });

  it("a throwing batch handler is reported and does not escape the debouncer", () => {
    const timers = new FakeTimers();
    const d = new Debouncer(timers, () => { throw new Error("handler broke"); }, 10);
    d.add("a.json");
    timers.advance(20);
    assert.ok(entries.some((e) => e.includes("check watch batch") && e.includes("handler broke")));
  });

  it("a missing git program is reported with the command and the folder", async () => {
    setGitPath("definitely-not-a-git-program-xyz");
    const r = await gitRunner()(["status"], os.tmpdir());
    assert.equal(r.reason, "missing");
    assert.ok(entries.some((e) => e.includes("git run missing") && e.includes("status")), entries.join("\n"));
  });

  it("a lookup reply line that is not JSON is reported with its head", () => {
    class Child extends EventEmitter {
      stdout = Object.assign(new EventEmitter(), { setEncoding: () => undefined });
      stderr = Object.assign(new EventEmitter(), { setEncoding: () => undefined });
      stdin = Object.assign(new EventEmitter(), { write: () => true });
      kill(): boolean { return true; }
    }
    const child = new Child();
    const client = new LookupClient({ spawn: () => child as unknown as ChildProcess, env: () => ({}), timers: new FakeTimers(),
      timeoutMs: 1000, log: () => undefined });
    void client.lookup({ folder: "C:\\app", repo: "C:\\tool", python: ["python"], dataOverride: "" }, "k").catch(() => undefined);
    child.stdout.emit("data", "not json at all\n");
    assert.ok(entries.some((e) => e.includes("lookup reply parse") && e.includes("not json at all")));
    client.dispose();
  });

  it("a failing chats lookup is reported and still resolves the fallback", async () => {
    const value = await withTimeout(Promise.reject(new Error("chats down")), 1000, "fallback");
    assert.equal(value, "fallback");
    assert.ok(entries.some((e) => e.includes("chats lookup") && e.includes("chats down")));
  });
});
