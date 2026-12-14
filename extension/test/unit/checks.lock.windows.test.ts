/*
 * Several editor windows on one PC share one data folder, so a machine-wide check kind (the engine check, say) must run
 * in exactly one of them and the others must reuse its result (cache.ts tryLock, scheduler.ts waitForLock/useShared).
 * These tests race four scheduler instances over ONE real temporary folder (exclusive file create and atomic rename,
 * the very file calls extension.ts hands to CheckCache), with a shared virtual clock and no real timers or processes:
 *   - one window runs, three reuse its result;
 *   - a crashed owner (no heartbeat) is taken over after the missed-beat limit by exactly one window;
 *   - an explicit Refresh runs a fresh check even when a fresh shared result exists or another window holds the lock.
 * No translation, no model: the kind is a fake that the test resolves by hand.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { after, describe, it } from "node:test";

import { CacheFs, CheckCache, LOCK_MISSED_BEAT_MS, lockFile } from "../../src/checks/cache";
import { Scheduler } from "../../src/checks/scheduler";
import { CheckContext, CheckDefinition, CheckKind, PrereqData } from "../../src/checks/types";
import { FakeTimers, flush } from "./fakeChild";

const MIN = 60_000;
const FOLDER = path.resolve("proj");
const KIND: CheckKind = "engines";

/** A prerequisite result that lets every kind run. */
const PREREQ: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** The temporary data folders of this file, removed at the end. */
const made: string[] = [];
after(() => { for (const d of made) { fs.rmSync(d, { recursive: true, force: true }); } });

/** The real file operations extension.ts gives the cache: exclusive create (the lock) and atomic rename (the takeover). */
function realFs(): CacheFs {
  return {
    read: (f) => { try { return fs.readFileSync(f, "utf8"); } catch { return null; } },
    write: (f, b) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, b, "utf8"); },
    // "wx" fails with EEXIST when another window holds the lock: that is the single-winner guarantee under test.
    create: (f, b) => {
      fs.mkdirSync(path.dirname(f), { recursive: true });
      try { fs.writeFileSync(f, b, { encoding: "utf8", flag: "wx" }); return true; } catch (e) {
        if ((e as NodeJS.ErrnoException).code === "EEXIST") { return false; }
        throw e;
      }
    },
    remove: (f) => { fs.rmSync(f, { force: true }); },
    rename: (a, b) => { try { fs.renameSync(a, b); return true; } catch { return false; } },
  };
}

/** One window: its own scheduler, timers and fake kind, over the shared folder and the shared clock. */
function openWindows(count: number) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "st-windows-"));
  made.push(dir);
  const clock = { now: 0 };
  const fsx = realFs();
  const windows = Array.from({ length: count }, (_, i) => {
    const pid = i + 1;
    const runs = { n: 0 };
    const open: ((v: unknown) => void)[] = [];
    const def: CheckDefinition = { kind: KIND, needsFolder: false, triggers: { startup: true, maxAgeMs: 5 * MIN },
      machineWide: () => true, run: () => { runs.n += 1; return new Promise((resolve) => { open.push(resolve); }); } };
    const prereq: CheckDefinition = { kind: "prereq", triggers: {}, needsFolder: false, run: () => Promise.resolve(PREREQ) };
    const timers = new FakeTimers();
    const cache = new CheckCache(fsx, () => dir, () => FOLDER, null, { pid, alive: () => true, now: () => clock.now });
    const s = new Scheduler({ definitions: [prereq, def], context: () => ({}) as CheckContext, cache, timers,
      now: () => new Date(clock.now), folder: () => FOLDER, failureLog: () => undefined, debounceMs: 2000 });
    return { pid, s, runs, timers, finish: (data: unknown) => open.shift()?.(data) };
  });
  type Win = (typeof windows)[number];
  /** Move the shared clock and every window's own timers (a hung window passes `skip`). */
  const tick = (ms: number, skip: Win[] = []) => {
    clock.now += ms;
    for (const w of windows) { if (!skip.includes(w)) { w.timers.advance(ms); } }
  };
  const totalRuns = () => windows.reduce((n, w) => n + w.runs.n, 0);
  return { dir, windows, tick, totalRuns, clock };
}

/** Let every window pass its prerequisite check, so the kind may run. */
async function ready(windows: ReturnType<typeof openWindows>["windows"]): Promise<void> {
  for (const w of windows) { w.s.request("prereq", "t"); }
  await flush();
}

describe("four windows racing on one machine-wide check", () => {
  it("exactly one window runs it and the other three reuse its result", async () => {
    const { windows, tick, totalRuns } = openWindows(4);
    await ready(windows);
    for (const w of windows) { w.s.request(KIND, "startup"); }
    await flush();
    assert.equal(totalRuns(), 1, "one run for the whole PC");
    assert.equal(windows[0].runs.n, 1, "the first window took the lock");
    windows[0].finish({ from: 1 });
    await flush();
    // The waiting windows look again after the poll interval and take the shared result instead of running.
    tick(3000);
    await flush();
    assert.equal(totalRuns(), 1, "nobody ran a second copy");
    for (const w of windows) {
      assert.deepEqual(w.s.get(KIND)?.data, { from: 1 }, `window ${w.pid} shows the shared result`);
    }
  });

  it("the lock is gone after the run, so the next owner is free to take it", async () => {
    const { dir, windows } = openWindows(2);
    await ready(windows);
    windows[0].s.request(KIND, "startup");
    await flush();
    assert.ok(fs.existsSync(lockFile(dir, KIND)), "held while it runs");
    windows[0].finish({ ok: 1 });
    await flush();
    assert.equal(fs.existsSync(lockFile(dir, KIND)), false, "released when the run ends");
  });

  it("a crashed owner (no heartbeat) is taken over after the missed-beat limit by exactly one window", async () => {
    const { windows, tick, totalRuns, clock } = openWindows(4);
    const [owner, ...others] = windows;
    await ready(windows);
    owner.s.request(KIND, "startup");
    await flush();
    for (const w of others) { w.s.request(KIND, "startup"); }
    await flush();
    assert.equal(totalRuns(), 1, "only the owner runs while its lock is fresh");
    // The owner hangs: its process stays "alive" (a reused pid looks the same) but it never beats again, so only the
    // other three windows' clocks move.
    tick(LOCK_MISSED_BEAT_MS - 1000, [owner]);
    await flush();
    assert.equal(totalRuns(), 1, "just before the limit the lock is still respected");
    tick(2000, [owner]);
    await flush();
    tick(3000, [owner]);
    await flush();
    assert.equal(totalRuns(), 2, "exactly one window took the stale lock over");
    assert.equal(others.filter((w) => w.runs.n === 1).length, 1);
    assert.ok(clock.now > LOCK_MISSED_BEAT_MS);
  });

  it("an explicit Refresh runs a fresh check even when a fresh shared result exists", async () => {
    const { windows, tick, totalRuns } = openWindows(4);
    await ready(windows);
    for (const w of windows) { w.s.request(KIND, "startup"); }
    await flush();
    windows[0].finish({ n: 1 });
    await flush();
    tick(3000);
    await flush();
    assert.equal(totalRuns(), 1);
    // The press means "check again now": it must not be answered from the shared result.
    windows[3].s.request(KIND, "refresh");
    await flush();
    assert.equal(windows[3].runs.n, 1, "the refreshing window ran its own check");
    assert.equal(totalRuns(), 2);
  });

  it("an explicit Refresh that finds the lock held waits for the owner, then runs fresh instead of taking its result", async () => {
    const { windows, tick, totalRuns } = openWindows(3);
    await ready(windows);
    windows[0].s.request(KIND, "startup");
    await flush();
    windows[1].s.request(KIND, "refresh");
    await flush();
    assert.equal(windows[1].runs.n, 0, "held by the first window");
    windows[0].finish({ n: 1 });
    await flush();
    tick(3000);
    await flush();
    assert.equal(windows[1].runs.n, 1, "the refresh ran its own check after the wait");
    assert.equal(totalRuns(), 2);
  });
});
