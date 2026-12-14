/*
 * safeSpawn.ts: every failure mode of a child process is reported with its stderr tail and returned to the caller; the
 * promise never rejects. Uses the FakeSpawn double: no real process.
 */
import * as assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import { configureErrorReporting, resetErrorReporting } from "../../src/errorReport";
import { safeSpawn } from "../../src/safeSpawn";
import { FakeSpawn, flush } from "./fakeChild";

const t = (m: string, a?: Record<string, string | number>) => (a ? m.replace(/\{(\w+)\}/g, (_x, k: string) => String(a[k])) : m);

describe("safeSpawn", () => {
  const entries: string[] = [];
  beforeEach(() => {
    entries.length = 0;
    resetErrorReporting();
    configureErrorReporting({ t, channel: (e) => entries.push(e), toast: () => new Promise(() => undefined), showOutput: () => undefined,
      openLog: () => undefined });
  });
  afterEach(() => resetErrorReporting());

  const base = (fake: FakeSpawn) => ({ context: "test spawn", file: "tool", args: ["a b", "c"], t, spawn: fake.spawn });

  it("success: ok with output and no report", async () => {
    const fake = new FakeSpawn();
    const p = safeSpawn(base(fake));
    fake.last.child.out("hello").close(0);
    const r = await p;
    assert.equal(r.ok, true);
    assert.equal(r.stdout, "hello");
    assert.equal(entries.length, 0);
  });

  it("non-zero exit: reported with the stderr tail, the command and the exit code", async () => {
    const fake = new FakeSpawn();
    const p = safeSpawn(base(fake));
    fake.last.child.err("line1\nTraceback\nValueError: bad input\n").close(3);
    const r = await p;
    assert.equal(r.ok, false);
    assert.equal(r.failure, "exit");
    assert.equal(r.code, 3);
    assert.match(r.error?.why ?? "", /stopped with an error: bad input/);
    assert.match(entries[0], /exit code: 3/);
    assert.match(entries[0], /command: tool "a b" c/);
    assert.match(entries[0], /ValueError: bad input/);
  });

  it("okCodes accepts a code that is an answer, not a failure", async () => {
    const fake = new FakeSpawn();
    const p = safeSpawn({ ...base(fake), okCodes: [3] });
    fake.last.child.close(3);
    assert.equal((await p).ok, true);
  });

  it("spawn failure: the error event and a synchronous throw", async () => {
    const fake = new FakeSpawn();
    const p = safeSpawn(base(fake));
    fake.last.child.emit("error", Object.assign(new Error("spawn tool ENOENT"), { code: "ENOENT" }));
    const r = await p;
    assert.equal(r.failure, "spawn");
    assert.match(r.error?.text ?? "", /could not be started/);
    const thrown = await safeSpawn({ ...base(fake), spawn: () => { throw new Error("name too long"); } });
    assert.equal(thrown.failure, "spawn");
  });

  it("timeout: the child is stopped and the report says so", async () => {
    const fake = new FakeSpawn();
    const p = safeSpawn({ ...base(fake), timeoutMs: 5 });
    const r = await p;
    assert.equal(fake.last.child.killed, true);
    assert.equal(r.failure, "timeout");
    assert.match(r.error?.text ?? "", /did not finish within/);
  });

  it("timeout settles even when the child never closes (a grandchild holds the pipes), after the tree kill", async () => {
    const fake = new FakeSpawn();
    const killed: unknown[] = [];
    // The kill double ends nothing: no close event ever follows, as with a grandchild that keeps the pipes open.
    const r = await safeSpawn({ ...base(fake), timeoutMs: 5, kill: (c) => { killed.push(c); } });
    assert.equal(killed.length, 1);
    assert.equal(r.failure, "timeout");
    assert.equal(r.code, null);
    assert.match(r.error?.text ?? "", /did not finish within/);
  });

  it("a stdin write error (EPIPE) is reported and does not throw", async () => {
    const fake = new FakeSpawn();
    const p = safeSpawn({ ...base(fake), input: "text" });
    fake.last.child.stdin.emit("error", Object.assign(new Error("write EPIPE"), { code: "EPIPE" }));
    fake.last.child.close(0);
    const r = await p;
    assert.equal(r.ok, true);
    assert.ok(entries.some((e) => /EPIPE/.test(e)), "the write error is in the channel");
  });

  it("malformed JSON output: reported with the head of the output", async () => {
    const fake = new FakeSpawn();
    const p = safeSpawn({ ...base(fake), expectJson: true });
    fake.last.child.out("{not json").close(0);
    const r = await p;
    assert.equal(r.failure, "json");
    assert.match(entries[0], /not json/);
    const good = new FakeSpawn();
    const q = safeSpawn<{ a: number }>({ ...base(good), expectJson: true });
    good.last.child.out('{"a":1}').close(0);
    assert.equal((await q).json?.a, 1);
  });

  it("report:false returns the failure without reporting it", async () => {
    const fake = new FakeSpawn();
    const p = safeSpawn({ ...base(fake), report: false });
    fake.last.child.close(1);
    await flush(2);
    const r = await p;
    assert.equal(r.failure, "exit");
    assert.ok(r.error);
  });
});
