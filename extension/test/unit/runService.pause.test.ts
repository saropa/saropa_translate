/*
 * Pause and resume of a translation run (owner bug "need pause+resume",
 * plans/history/2026.12/2026.12.03/need_pause_resume.md), and the speed the run bar shows.
 * Fake children only: nothing is spawned and no model runs. The pause files go in a temp folder.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { OWNER_GO_ENV } from "../../src/pageGate";
import { RunState } from "../../src/screens/protocol";
import { MIN_SPEED_MS, PAUSED_KEY, PausedRun, RunService, RunServiceDeps, isPausable, migratePaused, pausedKey, projectKey, readPaused, resumeArgs } from "../../src/screens/runService";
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

/** The kept paused record of the run screen in *project* (PROJECT by default), or undefined. */
function keptRun(kept: MemoryKept, project: string | null = PROJECT): unknown {
  return (kept.get(PAUSED_KEY) as Record<string, unknown> | undefined)?.[pausedKey("run", project)];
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
    const rec = readPaused(keptRun(kept))!;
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
    const rec = readPaused(keptRun(kept))!;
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
    // Fix (hardening): the floor was 1, so a used-up limit still sent one more text; 0 now means none left.
    assert.deepEqual(resumeArgs(["run", "p", "--limit", "5"], 9), ["run", "p", "--limit", "0"]);
  });

  /** A kept record as an earlier version (v 1) saved it, with the given args and counts. */
  function oldRecord(args: string[], done: number, total: number): PausedRun {
    return { v: 1, id: "old", tab: "translate", label: "L", args, ownerGo: true, writesProject: true, log: "always",
      project: PROJECT, done, total, words: done, activeMs: 1000, pausedAt: "2026-12-01T00:00:00Z" };
  }

  // Owner-approved hardening: an earlier version kept a resumed run's args with --limit already cut.
  it("an old record's limit is corrected from its total, so Resume never asks for more than first asked", () => {
    const limited = (n: number) => [...RUN_ARGS, "--limit", String(n)];
    // Never resumed: --limit 50, 20 done of 50. Left 30 (unchanged result).
    assert.deepEqual(resumeArgs(migratePaused(oldRecord(limited(50), 20, 50)).args, 20), limited(30));
    // Resumed once by the old version: args cut to 30, 30 done in all (20 + 10), total 50. Left 20, not 0.
    assert.deepEqual(resumeArgs(migratePaused(oldRecord(limited(30), 30, 50)).args, 30), limited(20));
    // No total counted: args limit - done, which is never more than the texts first asked for.
    assert.deepEqual(resumeArgs(migratePaused(oldRecord(limited(30), 25, 0)).args, 25), limited(5));
    // Every text done: nothing left.
    assert.deepEqual(resumeArgs(migratePaused(oldRecord(limited(30), 50, 50)).args, 50), limited(0));
    // No limit: nothing to correct; a current record is returned as it is.
    assert.deepEqual(migratePaused(oldRecord(RUN_ARGS, 3, 10)).args, RUN_ARGS);
    const current = { ...oldRecord(limited(50), 20, 50), v: 2 as const };
    assert.equal(migratePaused(current), current);
  });

  it("an old kept record loads as v 2 and is written back with its corrected limit", () => {
    const kept = new MemoryKept();
    kept.set(PAUSED_KEY, { [pausedKey("run", PROJECT)]: oldRecord([...RUN_ARGS, "--limit", "30"], 30, 50) });
    const svc = service(kept);
    const rec = readPaused(keptRun(kept))!;
    assert.equal(rec.v, 2);
    assert.deepEqual(rec.args, [...RUN_ARGS, "--limit", "50"]);
    void svc.s.resume("old");
    assert.deepEqual(svc.spawn.last.args.slice(1, 1 + RUN_ARGS.length + 2), [...RUN_ARGS, "--limit", "20"]);
  });

  it("Resume of a record whose limit is used up ends the run as done, with no child", async () => {
    const kept = new MemoryKept();
    kept.set(PAUSED_KEY, { [pausedKey("run", PROJECT)]: oldRecord([...RUN_ARGS, "--limit", "30"], 50, 50) });
    const svc = service(kept);
    const before = svc.spawn.calls.length;
    const outcome = await svc.s.resume("old");
    assert.equal(outcome.ok, true);
    assert.equal(svc.spawn.calls.length, before, "nothing was started");
    assert.equal(svc.s.state("run")!.phase, "done");
    assert.ok(svc.s.state("run")!.summary);
    assert.equal(svc.s.pausedState("run"), null);
    assert.equal(keptRun(kept), undefined);
  });

  /** A run started, paused after `done` of `total` texts, and its paused id. */
  async function pausedAfter(svc: ReturnType<typeof service>, args: string[], done: number, total: number): Promise<string> {
    const outcome = svc.s.start({ tab: "translate", label: "L", script: "translate", args, log: "always" });
    svc.spawn.last.child.err(progress(done, total, done));
    svc.s.pause(svc.s.state("run")!.id);
    svc.spawn.last.child.err(PAUSED_CAUSE).close(1);
    await outcome;
    return svc.s.pausedState("run")!.id;
  }

  it("a second Resume subtracts the texts done from the limit first asked for, not twice", async () => {
    // Fix (review): the second pause kept the already cut --limit 30, and the second Resume got --limit 1.
    const svc = service();
    const limited = [...RUN_ARGS, "--limit", "50"];
    const id = await pausedAfter(svc, limited, 20, 50);
    const second = svc.s.resume(id);
    assert.deepEqual(svc.spawn.last.args.slice(1, 1 + limited.length), [...RUN_ARGS, "--limit", "30"]);
    svc.spawn.last.child.err(progress(10, 30, 10));
    svc.s.pause(id);
    svc.spawn.last.child.err(PAUSED_CAUSE).close(1);
    await second;
    assert.equal(svc.s.pausedState("run")!.done, 30);
    void svc.s.resume(id);
    assert.deepEqual(svc.spawn.last.args.slice(1, 1 + limited.length), [...RUN_ARGS, "--limit", "20"]);
  });

  it("Stop on a paused run leaves a preview running on the same screen in place", async () => {
    // Fix (review): the stopped paused run took over the run bar, hid the preview and freed the screen.
    const svc = service();
    const id = await pausedAfter(svc, RUN_ARGS, 3, 10);
    void svc.s.start({ tab: "translate", label: "Preview", script: "translate", args: [...RUN_ARGS, "--dry-run"], log: "always" });
    const preview = svc.s.state("run")!.id;
    assert.ok(svc.s.stop(id));
    assert.equal(svc.s.pausedState("run"), null);
    assert.equal(svc.s.state("run")?.id, preview);
    assert.ok(svc.s.busy("run"), "the screen still has its preview under way");
  });

  it("a run started in another project leaves this project's paused run waiting", async () => {
    // Fix (review): any new translation run on the screen dropped the paused run, whatever its project.
    const first = service();
    await pausedAfter(first, RUN_ARGS, 3, 10);
    const other = service(first.kept, { project: () => "D:\\src\\other" });
    void other.s.start({ tab: "translate", label: "B", script: "translate", args: ["run", "D:\\src\\other"], log: "always" });
    assert.ok(keptRun(other.kept), "project A's run is still kept");
  });

  it("a Resume whose child cannot start leaves the run paused, with the reason said once", async () => {
    // Fix (review): the paused record was dropped before the start, so a missing Python lost Resume for good.
    // Fix (review): the reason then showed twice, on the run bar and again on the paused bar.
    const svc = service();
    const id = await pausedAfter(svc, RUN_ARGS, 3, 10);
    const resumed = svc.s.resume(id);
    svc.spawn.last.child.emit("error", new Error("spawn py ENOENT"));
    const end = await resumed;
    assert.equal(end.reason, "spawn");
    const paused = svc.s.pausedState("run")!;
    assert.equal(paused.id, id);
    assert.equal(paused.done, 3);
    assert.equal(svc.s.state("run")?.phase, "failed", "the run bar says why, with its fix");
    assert.equal(svc.s.state("run")?.summary, end.summary);
    assert.equal(paused.notice, undefined, "the paused bar does not repeat it");
    assert.equal(paused.noticeSeq, 1, "a higher count ends the screen's Resuming wait");
    assert.ok(keptRun(svc.kept), "kept for the next session too");
  });

  it("each project keeps its own paused run", async () => {
    // Fix (review): one paused record per screen, so a pause in project B replaced project A's for good.
    const first = service();
    await pausedAfter(first, RUN_ARGS, 3, 10);
    const other = service(first.kept, { project: () => "D:\\src\\other" });
    assert.equal(other.s.pausedState("run"), null, "A's run is not offered in B");
    await pausedAfter(other, ["run", "D:\\src\\other"], 5, 9);
    assert.ok(keptRun(other.kept), "A's run is still kept");
    assert.ok(keptRun(other.kept, "D:\\src\\other"), "B's run is kept beside it");
    // Back in A (a new session reading the same store): A's own run, with its own counts.
    const back = service(other.kept);
    assert.equal(back.s.pausedState("run")?.done, 3);
  });

  it("a run that started in one project and paused after a project switch is kept under the first", async () => {
    let open = PROJECT;
    const svc = service(new MemoryKept(), { project: () => open });
    const outcome = svc.s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    svc.spawn.last.child.err(progress(2, 10, 2));
    open = "D:\\src\\other";
    svc.s.pause(svc.s.state("run")!.id);
    svc.spawn.last.child.err(PAUSED_CAUSE).close(1);
    await outcome;
    assert.ok(keptRun(svc.kept), "filed under the project it ran in");
    assert.equal(keptRun(svc.kept, open), undefined);
  });

  it("Stop on a paused run while another run is going sends no end of the paused run", async () => {
    // Fix (review): the redraw sent the paused run's own state as "stopped", which listeners read as its end.
    const svc = service();
    const id = await pausedAfter(svc, RUN_ARGS, 3, 10);
    void svc.s.start({ tab: "translate", label: "Preview", script: "translate", args: [...RUN_ARGS, "--dry-run"], log: "always" });
    const before = svc.states.length;
    assert.ok(svc.s.stop(id));
    const sent = svc.states.slice(before);
    assert.ok(sent.length > 0, "the screen is told to redraw");
    assert.ok(sent.every((st) => st.id !== id), "nothing about the stopped paused run is sent as a change");
  });

  it("Resume of the open project's run leaves another paused run in place", async () => {
    // Fix (review): the resumed start looked up the screen's paused run again after resume() had dropped its own,
    // found the one kept with no known project, and deleted it.
    const first = service();
    await pausedAfter(first, RUN_ARGS, 3, 10);
    const own = keptRun(first.kept) as Record<string, unknown>;
    // A second record kept with no known project (an older build, or a host without a project).
    const store = first.kept.get(PAUSED_KEY) as Record<string, unknown>;
    first.kept.set(PAUSED_KEY, { ...store, [pausedKey("run", null)]: { ...own, id: "loose", project: null } });
    const again = service(first.kept);
    const id = again.s.pausedState("run")!.id;
    assert.notEqual(id, "loose", "the open project's own run is shown first");
    void again.s.resume(id);
    assert.ok(keptRun(again.kept, null), "the run kept with no project is still there");
  });

  it("a damaged kept entry is dropped, never resumed", () => {
    assert.equal(readPaused({ v: 1, id: "x" }), null);
    assert.equal(readPaused(null), null);
    const good = { v: 1, id: "x", tab: "translate", label: "L", args: ["health", "p"], ownerGo: true, writesProject: true,
      log: "always", project: null, done: 1, total: 2, words: 3, activeMs: 4, pausedAt: "2026-12-01T00:00:00Z" };
    assert.equal(readPaused(good), null, "only a translation run is ever resumed");
    assert.ok(readPaused({ ...good, args: RUN_ARGS }));
  });

  // Owner-approved hardening: one folder written two ways must never hide its paused run.
  it("one folder spelled any way gives one key: separators, trailing slash, case, dot segments, long-path prefix", () => {
    const want = projectKey("D:\\src\\my_app", "win32");
    for (const spelled of ["d:/src/my_app", "D:\\SRC\\My_App\\", "D:\\src\\x\\..\\my_app", "D:\\src\\.\\my_app", "\\\\?\\D:\\src\\my_app",
      " D:\\src\\my_app "]) {
      assert.equal(projectKey(spelled, "win32"), want, spelled);
    }
    assert.equal(projectKey("\\\\?\\UNC\\server\\share\\app", "win32"), projectKey("\\\\server\\share\\app\\", "win32"));
    // The root keeps its own separator; another folder stays another key.
    assert.equal(projectKey("D:\\", "win32"), "d:\\");
    assert.notEqual(projectKey("D:\\src\\my_app2", "win32"), want);
    // Elsewhere case is part of the name, so two cases are two folders; the rest is still normalized.
    assert.equal(projectKey("/home/a/app/", "linux"), "/home/a/app");
    assert.equal(projectKey("/home/a/x/../app", "linux"), "/home/a/app");
    assert.notEqual(projectKey("/home/a/App", "linux"), projectKey("/home/a/app", "linux"));
    assert.equal(projectKey(null), "");
    assert.equal(pausedKey("run", "d:/src/my_app/", "win32"), pausedKey("run", "D:\\src\\my_app", "win32"));
  });

  it("a new run drops only the open project's own paused run, never one it merely shows", async () => {
    // Fix (review): with no open project the screen shows its only paused run (project A's), and with a project
    // it also shows one kept with no project; a new run here used to delete either, losing that Resume.
    const first = service();
    await pausedAfter(first, RUN_ARGS, 3, 10);
    const blind = service(first.kept, { project: () => null });
    assert.ok(blind.s.pausedState("run"), "shown when it is the screen's only one");
    void blind.s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    assert.ok(keptRun(blind.kept), "A's paused run is still kept");
    const loose = new MemoryKept();
    loose.set(PAUSED_KEY, { x: { ...(keptRun(first.kept) as object), project: null } });
    const other = service(loose, { project: () => "D:\\src\\other" });
    void other.s.start({ tab: "translate", label: "L", script: "translate", args: ["run", "D:\\src\\other"], log: "always" });
    assert.ok(keptRun(loose, null), "the run kept with no project waits for Resume or Stop");
  });

  // The two cases below spell the folder the Windows way ("d:/SRC/..."), which is one folder only on Windows.
  const WINDOWS_ONLY = { skip: process.platform !== "win32" && "Windows folder spellings" };

  it("a paused run kept under an old key or another spelling is found, and the store is written back once", WINDOWS_ONLY, async () => {
    const first = service();
    await pausedAfter(first, RUN_ARGS, 3, 10);
    const rec = keptRun(first.kept) as Record<string, unknown>;
    // An older build: one entry per screen, its project written with forward slashes and a trailing slash.
    const older = new MemoryKept();
    older.set(PAUSED_KEY, { run: { ...rec, project: "d:/SRC/my_app/" } });
    const again = service(older);
    assert.equal(again.s.pausedState("run")?.done, 3, "the open project finds it");
    assert.deepEqual(Object.keys(older.get(PAUSED_KEY) as object), [pausedKey("run", PROJECT)], "kept again under the current key");
  });

  it("two old records of one folder keep the later pause, whatever order the store lists them in", WINDOWS_ONLY, () => {
    const base = { v: 1, tab: "translate", label: "L", args: RUN_ARGS, ownerGo: true, writesProject: true, log: "always",
      done: 1, total: 9, words: 1, activeMs: 1 };
    const later = { ...base, id: "later", project: "d:/src/my_app", done: 5, pausedAt: "2026-12-03T10:00:00Z" };
    const earlier = { ...base, id: "earlier", project: PROJECT, pausedAt: "2026-12-02T10:00:00Z" };
    for (const order of [[later, earlier], [earlier, later]]) {
      const kept = new MemoryKept();
      kept.set(PAUSED_KEY, { a: order[0], b: order[1] });
      assert.equal(service(kept).s.pausedState("run")?.id, "later");
    }
  });
});
