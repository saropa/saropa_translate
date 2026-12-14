/*
 * Ending a check child together with its descendants (processTree.ts), with fake spawn and fake process-table data.
 * Covers the reparent case taskkill /T misses, the bound on what may be named, the recycled-pid guards, the
 * fallbacks (table unreadable, table query hangs) and the POSIX group kill.
 */
import * as assert from "node:assert/strict";
import { ChildProcess } from "node:child_process";
import * as fs from "node:fs";
import { describe, it } from "node:test";

import { ProcRow, SNAPSHOT_TIMEOUT_MS, WMIC_TIMEOUT_MS, WSH_TIMEOUT_MS, descendantsOf, groupOptions, killScript, killTree, noteSpawned, parseProcessTable, parseWmicTable } from "../../src/processTree";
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
function rig(table: string | null, spawnFails = false, wmic: string | null | "missing" | string[] = "missing", wsh: string | null | "missing" | string[] = "missing") {
  // wmic answers: a text, null (hangs), "missing" (cannot start), or a list answered one per call (read, then re-check).
  let wmicCall = 0;
  let wshCall = 0;
  const calls: Array<{ file: string; args: string[]; child: FakeChild }> = [];
  const spawn = ((file: string, args: string[]) => {
    if (file === "cscript" && wsh === "missing") {
      throw new Error("ENOENT");
    }
    if (file === "wmic" && wmic === "missing") {
      throw new Error("ENOENT");
    }
    if (spawnFails) {
      throw new Error("no such program");
    }
    const c = new FakeChild();
    calls.push({ file, args, child: c });
    const isTable = file === "powershell" && args[args.length - 1].startsWith("Get-CimInstance Win32_Process | Where-Object");
    if (isTable && table !== null) {
      setImmediate(() => { c.stdout.emit("data", table); c.emit("close", 0); });
    }
    if (file === "cscript") {
      const answer = Array.isArray(wsh) ? wsh[wshCall] : wsh;
      wshCall += 1;
      if (typeof answer === "string") {
        setImmediate(() => { c.stdout.emit("data", answer); c.emit("close", 0); });
      }
    }
    if (file === "wmic") {
      const answer = Array.isArray(wmic) ? wmic[wmicCall] : wmic;
      wmicCall += 1;
      if (typeof answer === "string") {
        setImmediate(() => { c.stdout.emit("data", answer); c.emit("close", 0); });
      }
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

/** A wmic csv line with the columns in wmic's own (alphabetical) order. */
const wmicLine = (created: string, ppid: number, pid: number) => `HOST,${created},${ppid},${pid}`;
const WMIC_HEAD = "Node,CreationDate,ParentProcessId,ProcessId";

describe("parseWmicTable", () => {
  it("reads rows by header, converts the CIM time with its offset, and tolerates CR/NUL noise", () => {
    // 2026-12-14 12:00:00.123456 at +060 minutes is 11:00:00.123 UTC.
    const text = `\r\r\n${WMIC_HEAD}\r\r\n${wmicLine("20261214120000.123456+060", 1, 4)}\r\r\n\u0000\r\r\n`;
    assert.deepEqual(parseWmicTable(text), [row(4, 1, Date.UTC(2026, 11, 14, 11, 0, 0) + 123)]);
    assert.deepEqual(parseWmicTable(`${WMIC_HEAD}\n${wmicLine("20261214120000.000000-300", 1, 4)}`), [row(4, 1, Date.UTC(2026, 11, 14, 17, 0, 0))]);
  });
  it("skips rows with no creation time or a non-numeric pid; a missing column or empty text is an empty table", () => {
    assert.deepEqual(parseWmicTable(`${WMIC_HEAD}\nH,,0,0\nH,20261214120000.000000+000,1,x`), []);
    assert.deepEqual(parseWmicTable("ProcessId,Name\n4,a"), []);
    assert.deepEqual(parseWmicTable(""), []);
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

/** wmic table text for the given rows (pid, ppid, created ms), created in UTC. */
function wmicTable(rows: ProcRow[]): string {
  const stamp = (ms: number) => {
    const d = new Date(ms);
    const p = (n: number, w = 2) => String(n).padStart(w, "0");
    return `${d.getUTCFullYear()}${p(d.getUTCMonth() + 1)}${p(d.getUTCDate())}${p(d.getUTCHours())}${p(d.getUTCMinutes())}${p(d.getUTCSeconds())}.${p(d.getUTCMilliseconds(), 3)}000+000`;
  };
  return [WMIC_HEAD, ...rows.map((r) => wmicLine(stamp(r.created), r.ppid, r.pid))].join("\r\r\n");
}

describe("killTree source chain on Windows", () => {
  // Creation times are real-looking ms so the wmic text round-trips exactly.
  const T = Date.UTC(2026, 11, 14, 10, 0, 0);
  const rows = [row(200, 1, T), row(300, 200, T + 100), row(400, 300, T + 200), row(777, 1, T + 50)];
  const noPs = (r: ReturnType<typeof rig>) => r.calls.filter((x) => x.file === "powershell").length;

  it("PowerShell missing: wmic supplies the table, the descendants are re-checked and ended with taskkill, never the unrelated pid", async () => {
    const text = wmicTable(rows);
    const r = rig("garbage", false, [text, text]);
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST });
    for (let i = 0; i < 5; i += 1) { await later(); }
    const kills = r.calls.filter((x) => x.file === "taskkill");
    assert.deepEqual(kills[0].args, ["/pid", "200", "/T", "/F"]);
    assert.deepEqual(kills[1].args, ["/pid", "300", "/pid", "400", "/F"]);
    assert.equal(noPs(r), 1, "PowerShell was tried once and not used to end anything");
  });

  it("wmic is used only after PowerShell answered nothing readable, and PowerShell wins when it answers", async () => {
    const ok = rig(JSON.stringify(rows.map((x) => ({ p: x.pid, pp: x.ppid, c: x.created }))), false, wmicTable(rows));
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: ok.spawn as never, hostPid: HOST });
    for (let i = 0; i < 4; i += 1) { await later(); }
    assert.equal(ok.calls.filter((x) => x.file === "wmic").length, 0);
  });

  it("a pid reused between the read and the re-check (new creation time) is not ended", async () => {
    const reused = rows.map((x) => (x.pid === 400 ? row(400, 300, T + 9000) : x));
    const r = rig("garbage", false, [wmicTable(rows), wmicTable(reused)]);
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST });
    for (let i = 0; i < 5; i += 1) { await later(); }
    assert.deepEqual(r.calls.filter((x) => x.file === "taskkill")[1].args, ["/pid", "300", "/F"]);
  });

  it("a failed re-check ends nothing beyond the live tree", async () => {
    const r = rig("garbage", false, [wmicTable(rows), "junk"]);
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST });
    for (let i = 0; i < 5; i += 1) { await later(); }
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 1);
  });

  it("the host pid and the spawned root are never named by the wmic path", async () => {
    const withHost = [...rows, row(HOST, 200, T + 300)];
    const text = wmicTable(withHost);
    const r = rig("garbage", false, [text, text]);
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST });
    for (let i = 0; i < 5; i += 1) { await later(); }
    assert.doesNotMatch(r.calls.filter((x) => x.file === "taskkill")[1].args.join(" "), /\b100\b|\b200\b/);
  });

  it("both sources failing ends the live tree, tells the caller once, and ends nothing else", async () => {
    const r = rig("garbage", false, "missing");
    let degraded = 0;
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST, onDegraded: () => { degraded += 1; } });
    for (let i = 0; i < 4; i += 1) { await later(); }
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 1);
    assert.equal(degraded, 1);
  });

  it("a hung PowerShell moves on to wmic after its own limit, and a hung wmic then falls back to the live tree", () => {
    const r = rig(null, false, null);
    const timers = new FakeTimers();
    let degraded = 0;
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST,
      setTimeout: (fn, ms) => timers.setTimeout(fn, ms), clearTimeout: (h) => timers.clearTimeout(h), onDegraded: () => { degraded += 1; } });
    assert.equal(r.calls.filter((x) => x.file === "wmic").length, 0);
    timers.advance(SNAPSHOT_TIMEOUT_MS);
    assert.equal(r.calls.filter((x) => x.file === "wmic").length, 1, "wmic tried after PowerShell timed out");
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 0);
    timers.advance(WMIC_TIMEOUT_MS);
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 1);
    assert.equal(degraded, 1);
  });

  it("a throwing onDegraded never stops the kill", async () => {
    const r = rig("garbage", false, "missing");
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST, onDegraded: () => { throw new Error("report failed"); } });
    for (let i = 0; i < 4; i += 1) { await later(); }
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 1);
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

/** Fake temp script handling: records writes and removals so tests can prove the file is always removed. */
function fakeTemp(failWrite = false) {
  const written: string[] = [];
  const removed: string[] = [];
  return {
    written, removed,
    write: (text: string) => { if (failWrite) { return null; } written.push(text); return `T:/fake/table${written.length}.js`; },
    remove: (f: string) => { removed.push(f); },
  };
}

describe("killTree script source (cscript) in the chain", () => {
  const T = Date.UTC(2026, 11, 14, 10, 0, 0);
  const rows = [row(200, 1, T), row(300, 200, T + 100), row(400, 300, T + 200), row(777, 1, T + 50)];
  const run = async (r: ReturnType<typeof rig>, extra: Record<string, unknown> = {}) => {
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST, ...extra });
    for (let i = 0; i < 6; i += 1) { await later(); }
  };

  it("PowerShell failing: cscript supplies the table, wmic is never tried, descendants are re-checked and ended, never the unrelated pid", async () => {
    const text = wmicTable(rows);
    const temp = fakeTemp();
    const r = rig("garbage", false, "missing", [text, text]);
    await run(r, { tempScript: temp });
    const kills = r.calls.filter((x) => x.file === "taskkill");
    assert.deepEqual(kills[0].args, ["/pid", "200", "/T", "/F"]);
    assert.deepEqual(kills[1].args, ["/pid", "300", "/pid", "400", "/F"]);
    assert.equal(r.calls.filter((x) => x.file === "wmic").length, 0);
    const cs = r.calls.filter((x) => x.file === "cscript");
    assert.equal(cs.length, 2, "read, then the re-check");
    assert.deepEqual(cs[0].args, ["//nologo", "//E:jscript", "T:/fake/table1.js"]);
    assert.match(temp.written[0], /Win32_Process/);
    assert.deepEqual(temp.removed, ["T:/fake/table1.js", "T:/fake/table2.js"], "every temp script removed");
  });

  it("PowerShell wins when it answers: cscript is never started", async () => {
    const r = rig(JSON.stringify(rows.map((x) => ({ p: x.pid, pp: x.ppid, c: x.created }))), false, wmicTable(rows), wmicTable(rows));
    await run(r, { tempScript: fakeTemp() });
    assert.equal(r.calls.filter((x) => x.file === "cscript").length, 0);
  });

  it("cscript failing (missing or unreadable output) falls through to wmic, and the temp script is still removed", async () => {
    const text = wmicTable(rows);
    const temp = fakeTemp();
    const r = rig("garbage", false, [text, text], "junk");
    await run(r, { tempScript: temp });
    assert.equal(r.calls.filter((x) => x.file === "wmic").length, 2);
    assert.deepEqual(r.calls.filter((x) => x.file === "taskkill")[1].args, ["/pid", "300", "/pid", "400", "/F"]);
    assert.equal(temp.removed.length, 1);
  });

  it("a temp script that cannot be written skips the source without starting cscript", async () => {
    const text = wmicTable(rows);
    const r = rig("garbage", false, [text, text], wmicTable(rows));
    await run(r, { tempScript: fakeTemp(true) });
    assert.equal(r.calls.filter((x) => x.file === "cscript").length, 0);
    assert.equal(r.calls.filter((x) => x.file === "wmic").length, 2);
  });

  it("a pid reused between the cscript read and its re-check, and the host and root pids, are never ended", async () => {
    const reused = rows.map((x) => (x.pid === 400 ? row(400, 300, T + 9000) : x));
    const r = rig("garbage", false, "missing", [wmicTable([...rows, row(HOST, 200, T + 300)]), wmicTable([...reused, row(HOST, 200, T + 300)])]);
    await run(r, { tempScript: fakeTemp() });
    assert.deepEqual(r.calls.filter((x) => x.file === "taskkill")[1].args, ["/pid", "300", "/F"]);
  });

  it("a failed cscript re-check ends nothing beyond the live tree", async () => {
    const r = rig("garbage", false, "missing", [wmicTable(rows), "junk"]);
    await run(r, { tempScript: fakeTemp() });
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 1);
  });

  it("every source failing tells the caller once and ends only the live tree", async () => {
    const r = rig("garbage", false, "missing", "missing");
    let degraded = 0;
    await run(r, { tempScript: fakeTemp(), onDegraded: () => { degraded += 1; } });
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 1);
    assert.equal(degraded, 1);
  });

  it("hung sources move on one by one by their own limits: PowerShell, then cscript, then wmic, then the live tree", () => {
    const r = rig(null, false, null, null);
    const timers = new FakeTimers();
    const temp = fakeTemp();
    let degraded = 0;
    killTree(child(200) as unknown as ChildProcess, { platform: "win32", spawn: r.spawn as never, hostPid: HOST, tempScript: temp,
      setTimeout: (fn, ms) => timers.setTimeout(fn, ms), clearTimeout: (h) => timers.clearTimeout(h), onDegraded: () => { degraded += 1; } });
    assert.equal(r.calls.filter((x) => x.file === "cscript").length, 0);
    timers.advance(SNAPSHOT_TIMEOUT_MS);
    assert.equal(r.calls.filter((x) => x.file === "cscript").length, 1, "cscript after PowerShell timed out");
    assert.equal(r.calls.filter((x) => x.file === "wmic").length, 0);
    timers.advance(WSH_TIMEOUT_MS);
    assert.equal(r.calls.filter((x) => x.file === "wmic").length, 1, "wmic after cscript timed out");
    assert.equal(temp.removed.length, 1, "the hung cscript's temp script is removed");
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 0);
    timers.advance(WMIC_TIMEOUT_MS);
    assert.equal(r.calls.filter((x) => x.file === "taskkill").length, 1);
    assert.equal(degraded, 1);
  });

  it("the real temp script is a private .js file that is gone after the read", async () => {
    const r = rig("garbage", false, "missing", [wmicTable(rows), wmicTable(rows)]);
    await run(r);
    const file = r.calls.filter((x) => x.file === "cscript")[0].args[2];
    assert.match(file, /table\.js$/);
    assert.equal(fs.existsSync(file), false, "temp script removed");
    assert.equal(fs.existsSync(file.replace(/table\.js$/, "")), false, "temp folder removed");
  });
});