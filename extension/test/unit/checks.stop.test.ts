/*
 * Check hang and Stop (owner report: "Progress over time" ran 1:02:34 with no way out). Covers: a child whose end
 * handling throws still settles; the wall-clock watchdog ends a run that never answers; Stop ends only the children
 * the host spawned for that kind, leaves no result and no error, and clears the run's state.
 */
import * as assert from "node:assert/strict";
import { ChildProcess } from "node:child_process";
import * as path from "node:path";
import { afterEach, describe, it } from "node:test";

import { ChildRegistry, Scheduler, WATCHDOG_MS, runCheckChild } from "../../src/checks/scheduler";
import { CheckContext, CheckDefinition, CheckKind, CliResult, PrereqData } from "../../src/checks/types";
import { FakeChild, FakeSpawn, FakeTimers, flush } from "./fakeChild";

const FOLDER = path.resolve("proj");
const PRE: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** Every rig's fake spawn, so a test that leaves a child open does not keep the process alive on its 1-hour real timer. */
const spawns: FakeSpawn[] = [];
afterEach(() => {
  spawns.splice(0).forEach((sp) => sp.calls.forEach((c) => c.child.close(0)));
});

/**
 * A scheduler whose kinds run one command each through the real runCheckChild over a fake spawn, registered in a
 * ChildRegistry whose kill is recorded, so a test can see exactly which children Stop ended.
 */
function rig(kinds: CheckKind[], watchdogMs?: number) {
  const timers = new FakeTimers();
  const spawn = new FakeSpawn();
  spawns.push(spawn);
  const killed: FakeChild[] = [];
  const children = new ChildRegistry((c) => { const f = c as unknown as FakeChild; killed.push(f); f.kill(); });
  const progress: Record<string, (e: { label: string }) => void> = {};
  const defs: CheckDefinition[] = [
    { kind: "prereq", triggers: {}, needsFolder: false, run: () => Promise.resolve(PRE) },
    ...kinds.map((kind): CheckDefinition => ({ kind, triggers: {}, run: async (ctx) => (await ctx.cli(["x", kind])).json })),
  ];
  const events: string[] = [];
  const s = new Scheduler({
    definitions: defs, cache: null, timers, now: () => new Date(1_800_000_000_000 + timers.now), folder: () => FOLDER,
    children, ...(watchdogMs !== undefined ? { watchdogMs } : {}), failureLog: (k) => `reports/${k}.log`,
    context: (kind, prog) => {
      progress[kind] = prog as (e: { label: string }) => void;
      return { cli: (args: string[]) => runCheckChild(spawn.spawn, "py", args, { cwd: "C", env: {}, timeoutMs: 60 * 60_000,
        progress: () => undefined, track: (c: ChildProcess) => children.track(kind, c) }) } as unknown as CheckContext;
    },
  });
  s.onProgress((kind, e) => events.push(`${kind}:${e ? "step" : "null"}`));
  return { s, timers, spawn, killed, events, progress, children };
}

describe("a check child whose end handling throws (finish)", () => {
  it("still settles with the exit code, empty output and the error as stderr", async () => {
    const fake = new FakeSpawn();
    // The handle's done() runs inside finish; a throw there used to leave the promise pending for ever.
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: {}, timeoutMs: 60_000, progress: () => undefined,
      track: () => ({ done: () => { throw new Error("boom in finish"); }, cancelled: () => false }) });
    fake.last.child.out("{}");
    fake.last.child.close(0);
    const r: CliResult = await done;
    assert.equal(r.reason, "exit");
    assert.equal(r.code, 0);
    assert.equal(r.stdout, "");
    assert.equal(r.json, null);
    assert.match(r.stderr, /boom in finish/);
  });

  it("the timer path settles too, even when the kill throws", async () => {
    const fake = new FakeSpawn();
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: {}, timeoutMs: 10, progress: () => undefined,
      track: () => ({ done: () => { throw new Error("late"); }, cancelled: () => false }) });
    fake.last.child.kill = () => { throw new Error("cannot kill"); };
    const r = await done;
    assert.equal(r.reason, "timeout");
  });
});

describe("the wall-clock watchdog", () => {
  it("ends a run that never answers: state cleared, progress null, a failure card in plain words", async () => {
    const r = rig(["history"], 20_000);
    r.s.request("prereq", "t");
    await flush();
    r.s.request("history", "t");
    await flush();
    assert.ok(r.s.isRunning("history"));
    r.timers.advance(15_000);
    await flush();
    assert.ok(r.s.isRunning("history"), "inside the limit");
    r.timers.advance(15_000);
    await flush();
    assert.equal(r.s.isRunning("history"), false);
    assert.equal(r.s.runningSince("history"), null);
    assert.equal(r.s.progress("history"), null);
    assert.ok(r.events.includes("history:null"), "screens are told the run ended");
    const res = r.s.get("history")!;
    assert.equal(res.ok, false);
    // The check's own timeout wording (what, why, when it reruns, what to do), not a translation-run cause card.
    assert.match(res.error!.line, /Progress over time took longer than/);
    assert.match(res.error!.line, /press Refresh/);
    assert.equal(res.error!.cause, undefined, "no run-style timeout cause on a stopped check");
    assert.equal(r.killed.length, 1, "the hung child was ended");
  });

  it("notices a wake from sleep at the next progress line, before any timer fires", async () => {
    const r = rig(["history"]);
    r.s.request("prereq", "t");
    await flush();
    r.s.request("history", "t");
    await flush();
    // The PC slept: the wall clock moved, no timer ran.
    r.timers.now += WATCHDOG_MS + 1000;
    r.progress.history({ label: "Reading" });
    await flush();
    assert.equal(r.s.isRunning("history"), false);
    assert.equal(r.s.get("history")!.ok, false);
  });

  it("a run that ends in time is not touched and leaves no timer behind", async () => {
    const r = rig(["history"], 20_000);
    r.s.request("prereq", "t");
    await flush();
    r.s.request("history", "t");
    await flush();
    r.spawn.last.child.out("{\"a\":1}");
    r.spawn.last.child.close(0);
    await flush();
    assert.equal(r.s.get("history")!.ok, true);
    assert.equal(r.timers.pending, 0);
  });
});

describe("Stop (Scheduler.cancel)", () => {
  it("ends only the child spawned for that kind, leaves no result or error, clears the run and says it was stopped", async () => {
    const r = rig(["history", "repairs"]);
    r.s.request("prereq", "t");
    await flush();
    r.s.request("history", "t");
    r.s.request("repairs", "t");
    await flush();
    const [first, second] = r.spawn.calls.map((c) => c.child);
    assert.equal(r.s.cancel("history"), true);
    await flush();
    assert.deepEqual(r.killed, [first], "only history's child");
    assert.equal(second.killed, false, "the other check's child keeps running");
    assert.equal(r.s.isRunning("history"), false);
    assert.equal(r.s.runningSince("history"), null);
    assert.equal(r.s.progress("history"), null);
    assert.equal(r.s.get("history"), null, "no result, so no failure");
    assert.ok(r.s.stopped("history"), "the header can say it was stopped");
    assert.ok(r.events.includes("history:null"));
    assert.ok(r.s.isRunning("repairs"));
    assert.equal(r.s.stopped("repairs"), null);
  });

  it("a stopped check starts no further step, and its next run is allowed again", async () => {
    const r = rig(["history"]);
    r.s.request("prereq", "t");
    await flush();
    r.s.request("history", "t");
    await flush();
    r.s.cancel("history");
    await flush();
    // A late step of the stopped run is ended on arrival.
    const late = r.children.track("history", r.spawn.spawn("py", [], {}));
    assert.equal(late.cancelled(), true);
    r.s.request("history", "again");
    await flush();
    assert.equal(r.s.isRunning("history"), true);
    assert.equal(r.s.stopped("history"), null, "running again clears the stopped note");
    assert.equal(r.spawn.last.child.killed, false, "the new run's child is not ended");
  });

  it("returns false and does nothing for a kind that is not running", () => {
    const r = rig(["history"]);
    assert.equal(r.s.cancel("history"), false);
    assert.equal(r.killed.length, 0);
  });

  it("a child ended by Stop reports reason cancel, not a crash", async () => {
    const fake = new FakeSpawn();
    const reg = new ChildRegistry((c) => (c as unknown as FakeChild).kill());
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: {}, timeoutMs: 60_000, progress: () => undefined,
      track: (c) => reg.track("history", c) });
    reg.killKind("history");
    assert.equal((await done).reason, "cancel");
  });
});

describe("a run ended by a project switch", () => {
  it("does not take Stop away from the next run of the same kind, nor mark it stopped", async () => {
    const r = rig(["history"]);
    r.s.request("prereq", "t");
    await flush();
    r.s.request("history", "t");
    await flush();
    r.s.projectChanged();
    await flush();
    // The new folder's run of the kind starts; the old run resumed meanwhile and must have left the new aborter alone.
    r.s.request("prereq", "t");
    await flush();
    r.s.request("history", "t");
    await flush();
    assert.ok(r.s.isRunning("history"));
    assert.equal(r.s.stopped("history"), null, "nobody stopped the new folder's check");
    assert.equal(r.s.cancel("history"), true, "Stop still reaches the new run");
  });
});
