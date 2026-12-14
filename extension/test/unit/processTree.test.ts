/*
 * Ending a check child together with its descendants (processTree.ts), with fake spawn and fake process-table data.
 * Covers the reparent case taskkill /T misses, the bound on what may be named, the recycled-pid guards, the
 * fallbacks (table unreadable, table query hangs) and the POSIX group kill.
 */
import * as assert from "node:assert/strict";
import { ChildProcess } from "node:child_process";
import { describe, it } from "node:test";

import { ProcRow, SNAPSHOT_TIMEOUT_MS, descendantsOf, groupOptions, killScript, killTree, noteSpawned, parseProcessTable } from "../../src/processTree";
import { FakeChild, FakeTimers } from "./fakeChild";

const HOST = 100;
/** A row with the creation time in ms. */
const row = (pid: number, ppid: number, created: number): ProcRow => ({ pid, ppid, created });

/** A fake child with a pid (the shared FakeChild has none) and a kill that only records. */
function child(pid: number | undefined): FakeChild & { plainKills: number } {
  const c = new FakeChild() as unknown as { plainKills: number; pid: number | undefined; kill: () => boolean };
  c.pid = pid;
  c.plainKills = 0;
  c.kill = () => { c.plainKills += 1; return true; };
  return c as unknown as FakeChild & { plainKills: number };
}

/** A spawn double: records each program and its arguments; the table query answers with `table` (or never, when null). */
function rig(table: string | null, spawnFails = false) {
  const calls: Array<{ file: string; args: string[]; child: FakeChild }> = [];
  const spawn = ((file: string, args: string[]) => {
    if (spawnFails) {
      throw new Error("no such program");
    }
    const c = new FakeChild();
    calls.push({ file, args, child: c });
    const isTable = file === "powershell" && args[args.length - 1].startsWith("Get-CimInstance Win32_Process | Where-Object");
    if (isTable && table !== null) {
      setImmediate(() => { c.stdout.emit("data", table); c.emit("close", 0); });
    }
    return Object.assign(c, { unref: () => undefined }) as unknown as ChildProcess;
  });
  return { spawn, calls };
}

/** Let the table reader's immediate callbacks run. */
const later = () => new Promise((r) => setImmediate(r));

describe("parseProcessTable", () => {
  it("reads an array, a single object, and ignores junk rows", () => {
    assert.deepEqual(parseProcessTable('[{"p":4,"pp":1,"c":10},{"p":"x","pp":1,"c":2},null]'), [row(4, 1, 10)]);
    assert.deepEqual(parseProcessTable('{"p":4,"pp":1,"c":10}'), [row(4, 1, 10)]);
  });
  it("an unreadable table is empty", () => {
    assert.deepEqual(parseProcessTable("not json"), []);
    assert.deepEqual(parseProcessTable(""), []);
  });
});

describe("descendantsOf", () => {
  it("finds grandchildren whose parent already exited (the dead launcher's pid is still their parent)", () => {
    // 200 is the spawned launcher and is gone from the table; 300 was started by it, 400 by 300.
    const rows = [row(300, 200, 1000), row(400, 300, 1100), row(999, 1, 500)];
    assert.deepEqual(descendantsOf(200, rows, 900, HOST).map((r) => r.pid), [300, 400]);
  });
  it("never returns unrelated processes", () => {
    const rows = [row(200, 50, 800), row(300, 200, 1000), row(500, 1, 1000), row(600, 500, 1200)];
    const pids = descendantsOf(200, rows, 700, HOST).map((r) => r.pid);
    assert.deepEqual(pids, [300]);
  });
  it("skips a process created before its parent (a recycled pid under a stale parent link)", () => {
    // 300 claims parent 200 but was created before 200 ever existed.
    const rows = [row(200, 50, 800), row(300, 200, 700)];
    assert.deepEqual(descendantsOf(200, rows, 700, HOST), []);
  });
  it("with the root gone, skips rows created before this extension spawned it", () => {
    const rows = [row(300, 200, 500), row(301, 200, 950)];
    assert.deepEqual(descendantsOf(200, rows, 900, HOST).map((r) => r.pid), [301]);
  });
  it("with the root gone and no spawn time, names nothing", () => {
    assert.deepEqual(descendantsOf(200, [row(300, 200, 5000)], undefined, HOST), []);
  });
  it("never names this process, and survives a parent cycle", () => {
    const rows = [row(200, 50, 800), row(HOST, 200, 900), row(300, 400, 900), row(400, 300, 900)];
    assert.deepEqual(descendantsOf(200, rows, 700, HOST), []);
    assert.deepEqual(descendantsOf(300, rows, 700, HOST).map((r) => r.pid), [400]);
  });
});

describe("killScript", () => {
  it("names only valid numbers and checks the creation time before ending each", () => {
    const text = killScript([row(300, 200, 1000), row(-5, 1, 1), { pid: 7, ppid: 1, created: NaN }]);
    assert.match(text, /@\(300,1000\)/);
    assert.doesNotMatch(text, /-5|NaN/);
    assert.match(text, /ToUnixTimeMilliseconds\(\) -eq \$x\[1\]/);
  });
});

describe("killTree on Windows", () => {
  const TABLE = JSON.stringify([
    { p: 200, pp: 1, c: 1000 },
    { p: 300, pp: 200, c: 1100 },
    { p: 400, pp: 300, c: 1200 },
    { p: 777, pp: 1, c: 1050 },
  ]);

  it("reads the table, then ends the tree and exactly the descendants found, never the unrelated process", async () => {
    const r = rig(TABLE);
    const c = child(200);
    killTree(c as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST });
    await later();
    await later();
    const taskkill = r.calls.find((x) => x.file === "taskkill")!;
    assert.deepEqual(taskkill.args, ["/pid", "200", "/T", "/F"]);
    const ender = r.calls.filter((x) => x.file === "powershell").pop()!;
    assert.match(ender.args[ender.args.length - 1], /@\(300,1100\),@\(400,1200\)/);
    assert.doesNotMatch(ender.args[ender.args.length - 1], /777|200,1000/);
  });

  it("the orphans are still ended when the launcher is already gone from the table", async () => {
    const r = rig(JSON.stringify([{ p: 300, pp: 200, c: 1100 }]));
    const c = child(200);
    noteSpawned(c as unknown as ChildProcess, undefined, () => 1000);
    killTree(c as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST });
    await later();
    await later();
    const ender = r.calls.filter((x) => x.file === "powershell").pop()!;
    assert.match(ender.args[ender.args.length - 1], /@\(300,1100\)/);
  });

  it("an unreadable table still ends the live tree and starts no second script", async () => {
    const r = rig("garbage");
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST });
    await later();
    await later();
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 1);
    assert.equal(r.calls.filter((x) => x.file === "powershell").length, 1, "only the table query");
  });

  it("a table query that hangs is ended after the time limit and the live tree is still ended", () => {
    const r = rig(null);
    const timers = new FakeTimers();
    const c = child(200);
    killTree(c as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST,
      setTimeout: (fn, ms) => timers.setTimeout(fn, ms), clearTimeout: (h) => timers.clearTimeout(h) });
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 0);
    timers.advance(SNAPSHOT_TIMEOUT_MS);
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 1);
    assert.equal(r.calls[0].child.killed, true, "the hung table query itself was ended");
  });

  it("when nothing can be started the child gets the plain kill", () => {
    const r = rig(null, true);
    const c = child(200);
    killTree(c as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never });
    assert.equal(c.plainKills >= 1, true);
  });

  it("a child with no pid gets the plain kill and nothing is spawned", () => {
    const r = rig(TABLE);
    const c = child(undefined);
    killTree(c as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never });
    assert.equal(c.plainKills, 1);
    assert.equal(r.calls.length, 0);
  });
});

describe("killTree on POSIX", () => {
  it("signals the child's own group, and only that", () => {
    const sent: Array<[number, string]> = [];
    const c = child(4321);
    noteSpawned(c as unknown as ChildProcess, { detached: true });
    killTree(c as unknown as ChildProcess, { platform: "linux", signal: (p, s) => { sent.push([p, s]); } });
    assert.deepEqual(sent, [[-4321, "SIGKILL"]]);
    assert.equal(c.plainKills, 0);
  });
  it("a child that does not lead a group is never signalled by group", () => {
    const sent: number[] = [];
    const c = child(4321);
    noteSpawned(c as unknown as ChildProcess);
    killTree(c as unknown as ChildProcess, { platform: "linux", signal: (p) => { sent.push(p); } });
    assert.deepEqual(sent, []);
    assert.equal(c.plainKills, 1);
  });
  it("a refused group signal falls back to the plain kill", () => {
    const c = child(4321);
    noteSpawned(c as unknown as ChildProcess, { detached: true });
    killTree(c as unknown as ChildProcess, { platform: "linux", signal: () => { throw new Error("EPERM"); } });
    assert.equal(c.plainKills, 1);
  });
  it("groupOptions detaches on POSIX only", () => {
    assert.equal(groupOptions("linux").detached, true);
    assert.equal(groupOptions("win32").detached, false);
  });
});
