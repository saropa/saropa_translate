/*
 * Pause and resume of a translation run (owner bug "need pause+resume"), and the speed the run bar shows.
 * Fake children only: nothing is spawned and no model runs. The pause files go in a temp folder.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { OWNER_GO_ENV } from "../../src/pageGate";
import { RunState } from "../../src/screens/protocol";
import { MIN_SPEED_MS, PAUSED_KEY, RunService, RunServiceDeps, isPausable, readPaused, resumeArgs } from "../../src/screens/runService";
import { KeptStore } from "../../src/screens/tab";
import { FakeSpawn, flush } from "./fakeChild";
import { t } from "./helpers";

/** A kept store in memory, standing in for VS Code's global state. */
class MemoryKept implements KeptStore {
  readonly values = new Map<string, unknown>();
  get(key: string): unknown {
    return this.values.get(key);
  }
  set(key: string, value: unknown): void {
    // Undefined removes the key, as the host's store does.
    if (value === undefined) {
      this.values.delete(key);
    } else {
      this.values.set(key, JSON.parse(JSON.stringify(value)));
    }
  }
}

const PROJECT = "D:\\src\\my_app";
const RUN_ARGS = ["run", PROJECT, "--locale", "ur"];

/** A run service on fakes; `clock` moves the service's time by hand. */
function service(kept = new MemoryKept(), over: Partial<RunServiceDeps> = {}) {
  const spawn = new FakeSpawn();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "st-pause-test-"));
  const clock = { now: 1_800_000_000_000 };
  const states: RunState[] = [];
  const checks: string[] = [];
  let n = 0;
  const s = new RunService({
    t, repo: () => "T", python: () => ["py"], logRoot: () => dir, env: () => ({}), now: () => new Date(clock.now),
    suspendWatch: () => ({ dispose: () => undefined }), requestCheck: (k) => checks.push(k),
    onChange: (_s, run) => states.push(run), spawn: spawn.spawn, newId: () => `r${++n}`,
    writeLog: () => "L", kept, project: () => PROJECT, pauseDir: () => dir, ...over,
  });
  return { s, spawn, dir, clock, states, checks, kept };
}

/** The pause file a spawned child was given, or undefined. */
function pauseFileOf(args: string[]): string | undefined {
  const at = args.indexOf("--pause-file");
  return at >= 0 ? args[at + 1] : undefined;
}

/** One progress line as the tool writes it. */
function progress(done: number, total: number, words: number): string {
  return `saropa-progress: {"v":1,"step":"translate","label":"Translating","done":${done},"total":${total},"words":${words},"item":"ur"}\n`;
}

const PAUSED_CAUSE = 'saropa-cause: {"v":1,"code":"run_paused","written":3,"left":7}\n';

describe("translation run pause and resume", () => {
  it("only a real translation run is pausable and gets a pause file", () => {
    assert.ok(isPausable({ script: "translate", args: RUN_ARGS }));
    assert.ok(isPausable({ script: "translate", args: ["translate", PROJECT] }));
    assert.ok(!isPausable({ script: "translate", args: [...RUN_ARGS, "--dry-run"] }));
    assert.ok(!isPausable({ script: "translate", args: ["health", PROJECT] }));
    assert.ok(!isPausable({ script: "build", args: ["run"] }));
    const { s, spawn } = service();
    void s.start({ tab: "translate", label: "Translating Urdu", script: "translate", args: RUN_ARGS, log: "always" });
    assert.ok(pauseFileOf(spawn.last.args));
    assert.equal(s.state("run")?.pausable, true);
    void s.start({ tab: "overview", label: "Preview", script: "translate", args: [...RUN_ARGS, "--dry-run"], log: "always" });
    assert.equal(pauseFileOf(spawn.last.args), undefined);
  });

  it("Pause creates the file; the tool's paused end keeps the run for Resume, also in the kept store", async () => {
    const { s, spawn, kept, clock } = service();
    const outcome = s.start({ tab: "translate", label: "Translating Urdu", script: "translate", args: RUN_ARGS, log: "always", ownerGo: true, click: true });
    const file = pauseFileOf(spawn.last.args)!;
    spawn.last.child.err(progress(3, 10, 12));
    const id = s.state("run")!.id;
    assert.ok(s.pause(id));
    assert.ok(fs.existsSync(file), "the tool is asked through the file");
    assert.equal(s.state("run")?.pausing, true);
    assert.ok(!s.pause(id), "a second click asks nothing more");
    clock.now += 60_000;
    spawn.last.child.err(PAUSED_CAUSE).close(1);
    const end = await outcome;
    assert.equal(end.reason, "paused");
    assert.equal(end.summary, "Paused.");
    assert.ok(!fs.existsSync(file), "the pause file is removed");
    const paused = s.pausedState("run")!;
    assert.equal(paused.phase, "paused");
    assert.deepEqual([paused.done, paused.total, paused.words], [3, 10, 12]);
    assert.equal(paused.fix, undefined, "a pause is not a failure with a fix");
    const rec = readPaused((kept.get(PAUSED_KEY) as Record<string, unknown>).run)!;
    assert.deepEqual(rec.args, RUN_ARGS, "the kept args never carry the old pause file");
    assert.equal(rec.activeMs, 60_000);
    assert.equal(rec.ownerGo, true);
  });

  it("a pause asked too late reports the run as what it was (finished)", async () => {
    const { s, spawn } = service();
    const outcome = s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    s.pause(s.state("run")!.id);
    spawn.last.child.close(0);
    const end = await outcome;
    assert.equal(end.reason, "exit");
    assert.equal(end.ok, true);
    assert.equal(s.pausedState("run"), null);
  });

  it("after a restart, Resume runs the same command with the go-ahead and counts on from the pause", async () => {
    const first = service();
    const outcome = first.s.start({ tab: "translate", label: "Translating Urdu", script: "translate", args: RUN_ARGS, log: "always", ownerGo: true, click: true });
    first.spawn.last.child.err(progress(3, 10, 12));
    first.s.pause(first.s.state("run")!.id);
    first.clock.now += 30_000;
    first.spawn.last.child.err(PAUSED_CAUSE).close(1);
    await outcome;
    // A new session: a new service reading the same kept store.
    const again = service(first.kept);
    const paused = again.s.pausedState("run")!;
    assert.equal(paused.phase, "paused");
    assert.equal(paused.priorMs, 30_000);
    const resumed = again.s.resume(paused.id);
    const call = again.spawn.last;
    assert.deepEqual(call.args.slice(1, 1 + RUN_ARGS.length), RUN_ARGS);
    assert.ok(pauseFileOf(call.args), "the resumed part can be paused too");
    assert.equal((call.options.env as Record<string, string>)[OWNER_GO_ENV] !== undefined, true, "Resume hands on the go-ahead");
    assert.equal(again.s.pausedState("run"), null);
    assert.equal(again.kept.get(PAUSED_KEY), undefined, "nothing is left in the kept store");
    const running = again.s.state("run")!;
    assert.equal(running.id, paused.id, "one run going on, not a new one");
    assert.equal(running.priorMs, 30_000);
    // The resumed command plans only the 7 left; the bar keeps counting 3 + n of 10.
    call.child.err(progress(2, 7, 8));
    assert.deepEqual([again.s.state("run")!.done, again.s.state("run")!.total, again.s.state("run")!.words], [5, 10, 20]);
    call.child.close(0);
    const end = await resumed;
    assert.equal(end.ok, true);
    // No tab waits on a resumed run, so the counts it changed are asked for here.
    assert.ok(again.checks.includes("flutter"));
  });

  it("a paused run of another project is not offered", async () => {
    const first = service();
    const outcome = first.s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    first.s.pause(first.s.state("run")!.id);
    first.spawn.last.child.err(PAUSED_CAUSE).close(1);
    await outcome;
    const other = service(first.kept, { project: () => "D:\\src\\other" });
    assert.equal(other.s.pausedState("run"), null);
  });

  it("Stop on a paused run ends it for good", async () => {
    const { s, spawn, kept } = service();
    const outcome = s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    s.pause(s.state("run")!.id);
    spawn.last.child.err(PAUSED_CAUSE).close(1);
    await outcome;
    const id = s.pausedState("run")!.id;
    assert.ok(s.stop(id));
    assert.equal(s.pausedState("run"), null);
    assert.equal(kept.get(PAUSED_KEY), undefined);
    assert.equal(s.state("run")?.phase, "stopped");
  });

  it("a refused Resume keeps the run paused and says why on its bar", async () => {
    const { s, spawn } = service();
    const outcome = s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    s.pause(s.state("run")!.id);
    spawn.last.child.err(PAUSED_CAUSE).close(1);
    await outcome;
    const id = s.pausedState("run")!.id;
    // Another run on the same screen is under way.
    void s.start({ tab: "benchmark", label: "B", script: "translate", args: ["bench_run"], log: "always" });
    const refused = await s.resume(id);
    assert.equal(refused.reason, "busy");
    const paused = s.pausedState("run")!;
    assert.ok(paused.notice);
    assert.equal(paused.noticeSeq, 1);
  });

  it("a translation run under way when the editor closes is kept as paused", async () => {
    const { s, spawn, kept } = service();
    void s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    spawn.last.child.err(progress(4, 10, 9));
    s.dispose();
    await flush();
    const rec = readPaused((kept.get(PAUSED_KEY) as Record<string, unknown>).run)!;
    assert.equal(rec.done, 4);
  });

  it("the speed appears only after enough texts and time, measured from the first finished text", () => {
    const { s, spawn, clock } = service();
    void s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    const child = spawn.last.child;
    // The model loads for a minute before the first text: that wait does not count as slow work.
    clock.now += 60_000;
    child.err(progress(1, 100, 5));
    clock.now += 2_000;
    child.err(progress(4, 100, 20));
    assert.equal(s.state("run")!.speed, undefined, "too little time measured: no figure");
    clock.now += MIN_SPEED_MS;
    child.err(progress(7, 100, 35));
    assert.deepEqual(s.state("run")!.speed, { texts: 6, words: 30, ms: 2_000 + MIN_SPEED_MS });
  });

  it("Resume of a first-N-texts run asks only for the texts still left of N", () => {
    assert.deepEqual(resumeArgs(["run", "p", "--limit", "50"], 20), ["run", "p", "--limit", "30"]);
    assert.deepEqual(resumeArgs(["run", "p"], 20), ["run", "p"]);
    assert.deepEqual(resumeArgs(["run", "p", "--limit", "5"], 9), ["run", "p", "--limit", "1"]);
  });

  it("a damaged kept entry is dropped, never resumed", () => {
    assert.equal(readPaused({ v: 1, id: "x" }), null);
    assert.equal(readPaused(null), null);
    const good = { v: 1, id: "x", tab: "translate", label: "L", args: ["health", "p"], ownerGo: true, writesProject: true,
      log: "always", project: null, done: 1, total: 2, words: 3, activeMs: 4, pausedAt: "2026-12-01T00:00:00Z" };
    assert.equal(readPaused(good), null, "only a translation run is ever resumed");
    assert.ok(readPaused({ ...good, args: RUN_ARGS }));
  });
});
