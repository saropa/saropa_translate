/*
 * Pause and resume of a translation run (owner bug "need pause+resume",
 * plans/history/2026.12/2026.12.03/need_pause_resume.md), and the speed the run bar shows.
 * Fake children only: nothing is spawned and no model runs. The pause files go in a temp folder.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { cutOffEvent } from "../../src/notifier";
import { describe, it } from "node:test";

import { describeLog } from "../../src/logFile";
import { OWNER_GO_ENV } from "../../src/pageGate";
import { RunState } from "../../src/screens/protocol";
import { MIN_SPEED_MS, addTally, PAUSED_KEY, PAUSE_AFTER_LANGUAGE, PausedRun, RunInput, RunRequest, RunService, RunServiceDeps, isPausable,
  migratePaused, pausedKey, projectKey, readPaused, resumeArgs, writtenLocales } from "../../src/screens/runService";
import { levelWrites } from "../../src/screens/tabs/review";
import { KeptStore } from "../../src/screens/tab";
import { FakeSpawn, flush } from "./fakeChild";
import { REPO, t } from "./helpers";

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

describe("a screen run's log", () => {
  // Fix: the header had no process id, so a run still going showed "Ended without a result ... run it again".
  it("reads as running while the run goes, through the real header writer", async () => {
    // No injected writeLog: the service opens its live log as it does in the extension.
    const { s, spawn } = service(new MemoryKept(), { writeLog: undefined });
    const outcome = s.start({ tab: "translate", label: "Translating Urdu", script: "translate", args: RUN_ARGS, log: "always" });
    const file = s.state("run")!.log!;
    assert.equal(describeLog(file).outcome, "running");
    spawn.last.child.close(0);
    await outcome;
    assert.equal(describeLog(file).outcome, "done");
  });
});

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
    void s.start({ tab: "problems", label: "Preview", script: "translate", args: [...RUN_ARGS, "--dry-run"], log: "always" });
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

  // Owner feature: Pause After This Language on a run over several languages. The same pause file carries the
  // word the tool reads; the end, the kept record and Resume are those of Pause, so it survives a restart.
  it("Pause After This Language: only with another language to go, the tool's word in the file, Pause still sooner", async () => {
    const { s, spawn, kept } = service();
    const args = ["run", PROJECT, "--locale", "ur", "--locale", "de"];
    const outcome = s.start({ tab: "translate", label: "Translating", script: "translate", args, log: "always", ownerGo: true, click: true });
    const file = pauseFileOf(spawn.last.args)!;
    const id = s.state("run")!.id;
    assert.ok(!s.pause(id, "language"), "no count from the tool yet: nothing is asked");
    // The tool says one language is left (the last one under way): nothing to pause before.
    spawn.last.child.err(progress(3, 10, 12).replace('"item":"ur"', '"item":"ur","languages":1'));
    assert.equal(s.state("run")?.languages, 1);
    assert.ok(!s.pause(id, "language"));
    assert.ok(!fs.existsSync(file));
    spawn.last.child.err(progress(4, 10, 15).replace('"item":"ur"', '"item":"ur","languages":2'));
    assert.ok(s.pause(id, "language"));
    assert.equal(fs.readFileSync(file, "utf8"), "after-language\n");
    assert.equal(s.state("run")?.pauseAfterLanguage, true);
    assert.equal(s.state("run")?.pausing, undefined, "still working on the language under way");
    assert.ok(!s.pause(id, "language"), "asked once");
    // Pause after it stops sooner: the file says so and the one signal is "pausing".
    assert.ok(s.pause(id));
    assert.equal(fs.readFileSync(file, "utf8"), "pause\n");
    assert.equal(s.state("run")?.pausing, true);
    assert.equal(s.state("run")?.pauseAfterLanguage, undefined);
    assert.ok(!s.pause(id, "language"), "already stopping sooner");
    spawn.last.child.err(PAUSED_CAUSE).close(1);
    const end = await outcome;
    assert.equal(end.reason, "paused");
    const paused = s.pausedState("run")!;
    assert.equal(paused.phase, "paused");
    assert.equal(paused.pauseAfterLanguage, undefined);
    assert.equal(paused.languages, undefined, "an ended run offers no Pause of either kind");
    // Kept for Resume after a restart, with the same args (Resume goes on with the languages left).
    // Kept under the screen and project key (pausedKey), as every paused run now is.
    assert.deepEqual(readPaused(keptRun(kept))!.args, args);
  });

  // Review fix: a refused or failed Pause sent nothing back, so the bar kept its click-time "Pausing...".
  it("a refused or failed Pause sends the state back with a higher refusal count", async () => {
    const { s, spawn, states } = service();
    const args = ["run", PROJECT, "--locale", "ur", "--locale", "de"];
    const outcome = s.start({ tab: "translate", label: "Translating", script: "translate", args, log: "always" });
    const file = pauseFileOf(spawn.last.args)!;
    const id = s.state("run")!.id;
    // Refused: no languages count from the tool yet.
    let sent = states.length;
    assert.ok(!s.pause(id, "language"));
    assert.equal(states.length, sent + 1, "the refusal is answered at once");
    assert.equal(states[states.length - 1].pauseRefused, 1);
    // Failed: the pause file cannot be made (a folder holds its name); the side file is not left behind.
    fs.mkdirSync(file);
    sent = states.length;
    assert.ok(!s.pause(id));
    assert.equal(states.length, sent + 1);
    assert.equal(states[states.length - 1].pauseRefused, 2);
    assert.equal(states[states.length - 1].pausing, undefined);
    assert.ok(!fs.existsSync(`${file}.tmp`), "the side file is removed after a failed rename");
    fs.rmdirSync(file);
    // Accepted: no refusal added. A second Pause is refused (already asked) and answered too.
    assert.ok(s.pause(id));
    assert.equal(s.state("run")?.pauseRefused, 2);
    assert.ok(!s.pause(id));
    assert.equal(s.state("run")?.pauseRefused, 3);
    // A stale click for a run that does not exist sends nothing.
    sent = states.length;
    assert.ok(!s.pause("gone"));
    assert.equal(states.length, sent);
    spawn.last.child.err(PAUSED_CAUSE).close(1);
    await outcome;
  });

  // Review fix: the file was written in place; the tool could read it empty (the plain pause) and stop at once.
  it("the pause word arrives whole through a side file renamed into place", async () => {
    const { s, spawn, dir } = service();
    const args = ["run", PROJECT, "--locale", "ur", "--locale", "de"];
    const outcome = s.start({ tab: "translate", label: "Translating", script: "translate", args, log: "always" });
    const file = pauseFileOf(spawn.last.args)!;
    spawn.last.child.err(progress(1, 10, 2).replace('"item":"ur"', '"item":"ur","languages":2'));
    const renames: Array<[string, string]> = [];
    // The node module object itself: the service reads renameSync from it on each call.
    const nodeFs = require("fs") as typeof fs;
    const realRename = nodeFs.renameSync;
    // Spy on the rename: the side file holds the whole word before it takes the pause file's name.
    nodeFs.renameSync = (from, to) => {
      renames.push([String(from), String(to)]);
      assert.equal(fs.readFileSync(from, "utf8"), "after-language\n");
      assert.ok(!fs.existsSync(to), "the pause file appears only by the rename");
      realRename(from, to);
    };
    try {
      assert.ok(s.pause(s.state("run")!.id, "language"));
    } finally {
      nodeFs.renameSync = realRename;
    }
    assert.deepEqual(renames, [[`${file}.tmp`, file]]);
    assert.equal(fs.readFileSync(file, "utf8"), "after-language\n");
    spawn.last.child.err(PAUSED_CAUSE).close(1);
    await outcome;
    assert.deepEqual(fs.readdirSync(dir).filter((f) => f.endsWith(".flag") || f.endsWith(".tmp")), [], "no pause file is left");
  });

  // Review fix: the progress throttle could drop the one line where the languages count changed.
  it("a changed languages count is sent at once, inside the throttle", () => {
    const { s, spawn, states } = service();
    void s.start({ tab: "translate", label: "Translating", script: "translate", args: ["run", PROJECT, "--locale", "ur", "--locale", "de"], log: "always" });
    const line = (done: number, languages: number) =>
      progress(done, 10, done).replace('"item":"ur"', `"item":"ur","languages":${languages}`);
    // The clock stands still, so every line after the first falls inside the throttle.
    spawn.last.child.err(line(1, 2));
    const sent = states.length;
    spawn.last.child.err(line(2, 2));
    assert.equal(states.length, sent, "an unchanged count is throttled as before");
    spawn.last.child.err(line(3, 1));
    assert.equal(states.length, sent + 1);
    assert.equal(states[states.length - 1].languages, 1);
    s.stop(s.state("run")!.id);
  });

  // Owner feature (Stop summary): a stopped translation says how far it got and what to do, and a stopped
  // multi-step action's summary (steps.ts) replaces the bar's words, shown even for an in-card result.
  it("a stopped translation names its counts; stopNote puts an action's summary on the stopped bar only", async () => {
    const { s, spawn } = service();
    const outcome = s.start({ tab: "translate", label: "Translating Urdu", script: "translate", args: RUN_ARGS, log: "always",
      resultInTab: true });
    spawn.last.child.err(progress(4, 10, 20));
    const id = s.state("run")!.id;
    assert.ok(s.stop(id));
    spawn.last.child.close(1);
    const end = await outcome;
    assert.equal(end.reason, "cancel");
    assert.equal(end.runId, id);
    assert.equal(end.summary, "Stopped after 4 of 10 texts. Press the same button again to translate the rest.");
    assert.equal(s.state("run")!.inTab, true);
    assert.ok(s.stopNote(id, "Stopped. Done: 1 of 2. Not done: b. Press the same button again to do the rest."));
    assert.equal(s.state("run")!.summary, "Stopped. Done: 1 of 2. Not done: b. Press the same button again to do the rest.");
    assert.equal(s.state("run")!.inTab, undefined, "the bar shows the summary in place of the card's own line");
    assert.ok(!s.stopNote("gone", "x"), "an unknown run is left alone");
    // A run that finished is not stopped: its words stay.
    const done = s.start({ tab: "translate", label: "Reading", script: "translate", args: ["health", PROJECT], log: "onFailure" });
    spawn.last.child.close(0);
    const ok = await done;
    assert.ok(!s.stopNote(ok.runId!, "x"));
    assert.notEqual(s.state("run")!.summary, "x");
  });

  // Review: a stopped redo got the translation run's "translate the rest", which is not true for a redo.
  // W7: the tool now journals a stopped redo's done part (the next redo command settles it), so the line says so.
  it("a stopped redo run says its done part is listed and can be undone, not to press again", async () => {
    const { s, spawn } = service();
    const outcome = s.start({ tab: "review", label: "Redoing 3 texts", script: "translate",
      args: ["redo", "run", "my_app", "--select", "sel.json"], log: "always" });
    spawn.last.child.err(progress(1, 3, 5));
    assert.ok(s.stop(s.state("run")!.id));
    spawn.last.child.close(1);
    const end = await outcome;
    assert.equal(end.summary, "Stopped after 1 of 3 texts. The redone texts are listed in the earlier redos; Undo This Run takes them back.");
  });

  // W5 (UX redesign, B6): a Review redo is a translation run on screen: Pause, the pace and Resume.
  it("a redo run is pausable; a redo preview is not", () => {
    assert.ok(isPausable({ script: "translate", args: ["redo", "run", "my_app", "--select", "sel.json"] }));
    assert.ok(!isPausable({ script: "translate", args: ["redo", "preview", "my_app", "--select", "sel.json"] }));
    assert.ok(!isPausable({ script: "translate", args: ["redo", "review", "my_app"] }));
  });

  it("a paused redo keeps its languages and selection file; Resume runs the same args and removes the file at the end", async () => {
    const first = service();
    const select = path.join(first.dir, "select.json");
    fs.writeFileSync(select, "[]");
    const args = ["redo", "run", "my_app", "--select", select, "--started-at=2026-12-04T17:45:02.000Z"];
    const outcome = first.s.start({ tab: "review", label: "Redoing 7 texts", script: "translate", args, log: "always",
      ownerGo: true, click: true, writesProject: true, writesLocales: ["de", "fr"], files: [select] });
    assert.ok(pauseFileOf(first.spawn.last.args), "the redo gets a pause file");
    assert.equal(first.s.state("run")?.pausable, true);
    first.spawn.last.child.err(progress(3, 7, 12));
    assert.deepEqual(first.s.writing(), { all: false, locales: ["de", "fr"] }, "the declared languages, not every language");
    assert.ok(first.s.pause(first.s.state("run")!.id));
    first.spawn.last.child.err(PAUSED_CAUSE).close(1);
    assert.equal((await outcome).reason, "paused");
    assert.ok(fs.existsSync(select), "a paused redo keeps the file its Resume reads");
    const rec = readPaused(keptRun(first.kept))!;
    assert.deepEqual([rec.locales, rec.files], [["de", "fr"], [select]]);
    // After a restart: Resume runs the same args (with the same start time) and counts on.
    const again = service(first.kept);
    const resumed = again.s.resume(again.s.pausedState("run")!.id);
    assert.deepEqual(again.spawn.last.args.slice(1, 1 + args.length), args);
    assert.deepEqual(again.s.writing(), { all: false, locales: ["de", "fr"] });
    again.spawn.last.child.err(progress(2, 4, 8));
    assert.deepEqual([again.s.state("run")!.done, again.s.state("run")!.total], [5, 7]);
    again.spawn.last.child.close(0);
    assert.equal((await resumed).ok, true);
    assert.ok(!fs.existsSync(select), "the run ended for good, so its file goes");
    assert.ok(again.checks.includes("review"), "the Review list is read again after a resumed redo");
  });

  it("Resume in the same window tells the card that follows the run (onState), with every part's backup run", async () => {
    const { s, spawn } = service();
    const heard: RunState[] = [];
    const outcome = s.start({ tab: "translate", label: "Translating Urdu", script: "translate", args: RUN_ARGS, log: "always",
      ownerGo: true, click: true, writesProject: true, writesLocales: "args", onState: (state) => heard.push({ ...state }) });
    assert.ok(s.pause(s.state("run")!.id));
    spawn.last.child.err(PAUSED_CAUSE).close(1);
    assert.equal((await outcome).reason, "paused");
    const before = heard.length;
    const resumed = s.resume(s.pausedState("run")!.id);
    spawn.last.child.close(0);
    await resumed;
    assert.deepEqual(heard.slice(before).map((x) => x.phase).filter((x, i, all) => all.indexOf(x) === i), ["running", "done"]);
  });

  it("a Resume that joins the helper's line still tells the card that follows the run", async () => {
    const { s, spawn } = service();
    const heard: RunState[] = [];
    const outcome = s.start({ tab: "translate", label: "Translating Urdu", script: "translate", args: RUN_ARGS, log: "always",
      ownerGo: true, click: true, writesProject: true, writesLocales: "args", onState: (state) => heard.push({ ...state }) });
    assert.ok(s.pause(s.state("run")!.id));
    spawn.last.child.err(PAUSED_CAUSE).close(1);
    await outcome;
    // The line appears only now, so the first part ran here and the Resume goes through the queue.
    (s as unknown as { deps: RunServiceDeps }).deps.queue = {
      submit: () => Promise.resolve({ jobId: "j1" }),
      follow: () => Promise.resolve({ state: "done", result: { code: 0, parts: ["backup-2"] } }),
      stop: () => undefined,
    };
    const before = heard.length, spawned = spawn.calls.length;
    await s.resume(s.pausedState("run")!.id);
    assert.equal(spawn.calls.length, spawned, "the helper runs the resumed part");
    const last = heard.slice(before).pop()!;
    assert.equal(last.phase, "done");
    assert.ok(last.parts!.includes("backup-2"), "the card gets the resumed part's backup run for Undo");
  });

  it("Stop on a paused redo removes the file it kept for Resume", async () => {
    const { s, spawn, dir } = service();
    const select = path.join(dir, "select.json");
    fs.writeFileSync(select, "[]");
    const outcome = s.start({ tab: "review", label: "Redoing", script: "translate", args: ["redo", "run", "my_app", "--select", select],
      log: "always", writesProject: true, writesLocales: ["de"], files: [select] });
    s.pause(s.state("run")!.id);
    spawn.last.child.err(PAUSED_CAUSE).close(1);
    await outcome;
    assert.ok(fs.existsSync(select));
    assert.ok(s.stop(s.pausedState("run")!.id));
    assert.ok(!fs.existsSync(select));
  });

  // Review: the extension writes the word and the tool reads it; a rename on one side alone would turn every
  // Pause After This Language into a plain pause, so both sides are read here.
  it("the extension and the tool agree on the after-language word", () => {
    const tool = fs.readFileSync(path.join(REPO, "scripts", ".shared", "hub", "cli", "run.py"), "utf8");
    const word = /^PAUSE_AFTER_LANGUAGE = "([^"]+)"$/m.exec(tool);
    assert.ok(word, "run.py names the word");
    assert.equal(PAUSE_AFTER_LANGUAGE, word![1]);
    assert.equal(PAUSE_AFTER_LANGUAGE, "after-language");
  });

  // Owner feature: Keep Going takes back Pause After This Language while the language is under way.
  it("Keep Going removes the pending request, so the run goes on, and Pause After This Language can be asked again", async () => {
    const { s, spawn, states } = service();
    const args = ["run", PROJECT, "--locale", "ur", "--locale", "de"];
    const outcome = s.start({ tab: "translate", label: "Translating", script: "translate", args, log: "always" });
    const file = pauseFileOf(spawn.last.args)!;
    const id = s.state("run")!.id;
    spawn.last.child.err(progress(1, 10, 2).replace('"item":"ur"', '"item":"ur","languages":2'));
    // Nothing to take back yet: refused, and answered so the bar redraws.
    let sent = states.length;
    assert.ok(!s.keepGoing(id));
    assert.equal(states.length, sent + 1);
    assert.ok(s.pause(id, "language"));
    assert.ok(fs.existsSync(file));
    sent = states.length;
    assert.ok(s.keepGoing(id));
    assert.ok(!fs.existsSync(file), "the tool finds no pause request");
    assert.ok(!fs.existsSync(`${file}.cancel`), "the renamed file is removed too");
    assert.equal(s.state("run")?.pauseAfterLanguage, undefined);
    assert.equal(states.length, sent + 1);
    assert.ok(!s.keepGoing(id), "nothing left to take back");
    // Asked again: allowed, and the word is back.
    assert.ok(s.pause(id, "language"));
    assert.equal(fs.readFileSync(file, "utf8"), "after-language\n");
    // A plain Pause cannot be taken back.
    assert.ok(s.pause(id));
    assert.ok(!s.keepGoing(id));
    assert.ok(fs.existsSync(file));
    spawn.last.child.close(0);
    await outcome;
  });

  // The race: the tool read the word at the language's end just before Keep Going removed it.
  it("Keep Going too late still ends as paused, with Resume on the paused bar", async () => {
    const { s, spawn } = service();
    const args = ["run", PROJECT, "--locale", "ur", "--locale", "de"];
    const outcome = s.start({ tab: "translate", label: "Translating", script: "translate", args, log: "always" });
    const id = s.state("run")!.id;
    spawn.last.child.err(progress(1, 10, 2).replace('"item":"ur"', '"item":"ur","languages":2'));
    assert.ok(s.pause(id, "language"));
    assert.ok(s.keepGoing(id));
    // The tool had already decided to pause: it says so and ends.
    spawn.last.child.err(PAUSED_CAUSE).close(1);
    assert.equal((await outcome).reason, "paused");
    assert.equal(s.pausedState("run")?.phase, "paused", "the paused bar with Resume shows");
    // Keep Going on the paused run: nothing to change, nothing sent.
    assert.ok(!s.keepGoing(id));
  });

  it("Pause After This Language alone ends in the same paused run, kept across a restart", async () => {
    const first = service();
    const args = ["run", PROJECT, "--locale", "ur", "--locale", "de"];
    const outcome = first.s.start({ tab: "translate", label: "Translating", script: "translate", args, log: "always", ownerGo: true, click: true });
    first.spawn.last.child.err(progress(4, 10, 15).replace('"item":"ur"', '"item":"ur","languages":2'));
    assert.ok(first.s.pause(first.s.state("run")!.id, "language"));
    first.spawn.last.child.err(PAUSED_CAUSE).close(1);
    assert.equal((await outcome).reason, "paused");
    const again = service(first.kept);
    assert.equal(again.s.pausedState("run")?.phase, "paused");
    void again.s.resume(again.s.pausedState("run")!.id);
    assert.deepEqual(again.spawn.last.args.slice(1, 1 + args.length), args);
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

  // Hardening: the finish notification says how many texts were written over every part, from the tool's run_tally.
  it("written, held and failed counts add up over a pause, a restart and the resumed part", async () => {
    const tallyLine = (locale: string, written: number, held: number, failed: number) =>
      `saropa-cause: {"v":1,"code":"run_tally","locale":"${locale}","written":${written},"held":${held},"failed":${failed}}\n`;
    const first = service();
    const outcome = first.s.start({ tab: "translate", label: "Translating", script: "translate", args: RUN_ARGS, log: "always", ownerGo: true, click: true });
    first.spawn.last.child.err(progress(3, 10, 12));
    first.s.pause(first.s.state("run")!.id);
    first.spawn.last.child.err(tallyLine("ur", 2, 1, 0) + PAUSED_CAUSE).close(1);
    await outcome;
    assert.deepEqual(first.s.pausedState("run")!.tally, { ur: { written: 2, held: 1, failed: 0 } });
    // Kept across a restart: a new service reads the counts back from the kept store.
    const again = service(first.kept);
    assert.deepEqual(again.s.pausedState("run")!.tally, { ur: { written: 2, held: 1, failed: 0 } });
    const resumed = again.s.resume(again.s.pausedState("run")!.id);
    // A run_tally line is data: it never becomes a notice or a failure cause of the finished run.
    again.spawn.last.child.err(tallyLine("ur", 5, 0, 1) + tallyLine("fr", 3, 0, 0)).close(0);
    const end = await resumed;
    assert.equal(end.ok, true);
    assert.equal(end.cause, undefined);
    assert.deepEqual(again.states[again.states.length - 1].tally, { ur: { written: 7, held: 1, failed: 1 }, fr: { written: 3, held: 0, failed: 0 } });
  });

  it("addTally adds a part's lines to the earlier parts without changing them, and skips what it cannot place", () => {
    const base = { de: { written: 1, held: 0, failed: 0 } };
    const line = (facts: Record<string, string | number>) => ({ code: "run_tally", facts });
    const out = addTally(base, [line({ locale: "de", written: 2, held: 1, failed: 0 }), line({ written: 9, held: 0, failed: 0 }),
      line({ locale: "fr", written: -1, held: 1.5, failed: "x" }), { code: "all_held", facts: { locale: "de", count: 4 } }]);
    assert.deepEqual(out, { de: { written: 3, held: 1, failed: 0 }, fr: { written: 0, held: 0, failed: 0 } });
    assert.deepEqual(base, { de: { written: 1, held: 0, failed: 0 } }, "the earlier parts' record is not changed");
    assert.equal(addTally(undefined, []), undefined, "a run that reported nothing keeps no empty record");
    // A damaged kept count is dropped alone; the paused run still resumes.
    const rec = readPaused({ v: 2, id: "x", tab: "translate", label: "L", args: RUN_ARGS, done: 1, total: 2, words: 3, activeMs: 4,
      pausedAt: "2026-12-10T00:00:00Z", tally: { de: { written: "2" } } })!;
    assert.ok(rec);
    assert.equal(rec.tally, undefined);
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
    // Another model run is under way in this window (no helper line here): two models never load at once.
    void s.start({ tab: "review", label: "B", script: "translate", args: ["try", "demo"], log: "always" });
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

  it("a translation cut off by closing the editor is told once, a paused one never", async () => {
    const first = service();
    void first.s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    first.spawn.last.child.err(progress(4, 10, 9));
    first.s.dispose();
    await flush();
    const next = service(first.kept);
    const told = next.s.takeCutOff();
    assert.deepEqual(told.map((r) => [r.done, r.total]), [[4, 10]]);
    assert.match(cutOffEvent(told[0], (s, v) => s.replace(/\{(\w+)\}/g, (_, k) => String(v![k])), String).text, /stopped at 4 of 10 texts because VS Code closed/);
    assert.deepEqual(next.s.takeCutOff(), []);
    assert.deepEqual(service(first.kept).s.takeCutOff(), [], "a second restart says nothing");
    // It still resumes, and the record a click on Pause leaves has no mark.
    assert.ok(next.s.pausedState("run"));
  });

  // Review fix: a part the editor cut off never sends run_tally, so its texts were missing from the finish count. Each
  // progress line's outcome is counted as it comes; the tool's end lines, when they arrive, replace those counts.
  it("each finished text's outcome counts at once, so a part cut off by closing the editor keeps its written count", async () => {
    const line = (done: number, outcome: string) =>
      `saropa-progress: {"v":1,"step":"translate","label":"Translating","done":${done},"total":10,"item":"ur","outcome":"${outcome}"}\n`;
    const first = service();
    void first.s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always", ownerGo: true, click: true });
    first.spawn.last.child.err(line(1, "written") + line(2, "held") + line(3, "written") + line(4, "failed"));
    assert.deepEqual(first.s.state("run")!.tally, { ur: { written: 2, held: 1, failed: 1 } });
    // A repeated line (same done) is not counted twice; an unknown outcome is no count.
    first.spawn.last.child.err(line(4, "written") + line(5, "unchanged"));
    assert.deepEqual(first.s.state("run")!.tally, { ur: { written: 2, held: 1, failed: 1 } });
    first.s.dispose();
    await flush();
    assert.deepEqual(readPaused(keptRun(first.kept))!.tally, { ur: { written: 2, held: 1, failed: 1 } });
    // Resumed: this part counts on top, and its run_tally end lines replace its live counts (never added twice).
    const again = service(first.kept);
    const resumed = again.s.resume(again.s.pausedState("run")!.id);
    again.spawn.last.child.err(line(1, "written") + line(2, "written"));
    assert.deepEqual(again.s.state("run")!.tally, { ur: { written: 4, held: 1, failed: 1 } });
    again.spawn.last.child.err('saropa-cause: {"v":1,"code":"run_tally","locale":"ur","written":3,"held":0,"failed":0}\n').close(0);
    await resumed;
    assert.deepEqual(again.states[again.states.length - 1].tally, { ur: { written: 5, held: 1, failed: 1 } });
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

// Review fix: a language row's "a run works on this language" comes from the live runs, and only from runs
// that write translation files, whichever screen started them (a resumed run too).
describe("the languages the live runs write", () => {
  it("a translation run writes the languages it names, or every language; previews and other commands none", () => {
    assert.deepEqual(writtenLocales({ script: "translate", args: RUN_ARGS }), ["ur"]);
    assert.equal(writtenLocales({ script: "translate", args: ["run", PROJECT] }), "all");
    assert.equal(writtenLocales({ script: "translate", args: [...RUN_ARGS, "--dry-run"] }), null, "a preview writes nothing");
    assert.equal(writtenLocales({ script: "translate", args: ["report", "--locales", "ur"] }), null, "Export");
    assert.equal(writtenLocales({ script: "translate", args: ["projconf", PROJECT, "change", "--op", "add-locale", "--value", "ur"] }), null, "Add");
    assert.equal(writtenLocales({ script: "translate", args: ["bad_translations", "--purge"] }), null, "Remove");
    assert.equal(writtenLocales({ script: "translate", args: ["repair", PROJECT, "--json"] }), null, "a safe-fix preview");
    assert.deepEqual(writtenLocales({ script: "translate", args: ["repair", PROJECT, "--apply"], writesProject: true,
      writesLocales: ["de", "fr"] }), ["de", "fr"]);
    // The other declarations: the command's own --locale ("args"), any language ("all"), or no translation file.
    assert.deepEqual(writtenLocales({ script: "translate", args: ["variants", PROJECT, "--locale", "en-GB"], writesProject: true,
      writesLocales: "args" }), ["en-GB"]);
    assert.equal(writtenLocales({ script: "translate", args: ["issues", "fix"], writesProject: true, writesLocales: "all" }), "all");
    assert.equal(writtenLocales({ script: "translate", args: ["projconf", PROJECT, "save"], writesProject: true, writesLocales: [] }), null);
    // W5: a redo is pausable but names its texts in a --select file, so its declared languages count.
    assert.deepEqual(writtenLocales({ script: "translate", args: ["redo", "run", "my_app", "--select", "s.json"], writesProject: true,
      writesLocales: ["de"] }), ["de"]);
  });

  // Hardening (review): the languages were an optional extra a writing run could leave out (regional English
  // did), so its rows never said a run was on them. Writing the project now requires the declaration: the
  // compiler refuses a write without it. If a change makes it optional again, the expect-error lines below
  // stop being errors and the build (tsc before every test run) fails.
  it("a run that writes the project cannot leave out which languages it writes", () => {
    const base = { tab: "translate" as const, label: "L", script: "translate" as const, args: ["variants", PROJECT], log: "always" as const };
    // @ts-expect-error -- a write without writesLocales is refused at compile time.
    const missing: RunRequest = { ...base, writesProject: true };
    // @ts-expect-error -- the same through the tab's own handle (TabContext.run takes RunInput).
    const viaTab: RunInput = { label: "L", script: "translate", args: ["variants", PROJECT], log: "always", writesProject: true };
    const declared: RunRequest = { ...base, writesProject: true, writesLocales: ["en-GB"] };
    const reading: RunRequest = { ...base };
    assert.ok(missing && viaTab && declared && reading);
  });

  it("counts only runs under way, and a resumed run again", async () => {
    const { s, spawn } = service();
    assert.deepEqual(s.writing(), { all: false, locales: [] });
    const outcome = s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    // Another screen's write that names its languages itself (safe fixes from Problems' repairs card).
    const fixes = s.start({ tab: "problems", label: "F", script: "translate", args: ["repair", PROJECT, "--apply"],
      writesProject: true, writesLocales: ["de"], log: "always" });
    const fixChild = spawn.last.child;
    assert.deepEqual(s.writing(), { all: false, locales: ["de", "ur"] });
    fixChild.close(0);
    await fixes;
    assert.deepEqual(s.writing(), { all: false, locales: ["ur"] });
    // Paused: nothing is written until Resume.
    s.pause(s.state("run")!.id);
    spawn.calls.find((c) => c.args.includes("ur"))!.child.err(PAUSED_CAUSE).close(1);
    await outcome;
    assert.deepEqual(s.writing(), { all: false, locales: [] });
    void s.resume(s.pausedState("run")!.id);
    assert.deepEqual(s.writing(), { all: false, locales: ["ur"] }, "the resumed run writes again");
  });

  // Review fix: level changes that only mark texts declared their rows' languages as being written.
  it("only Use English among the Review level changes writes translation files", () => {
    const rows = [{ locale: "de" }, { locale: "fr" }, { locale: "de" }];
    for (const what of ["approve", "block", "unblock", "queue"] as const) {
      assert.deepEqual(levelWrites(what, rows), [], what);
    }
    assert.deepEqual(levelWrites("clear", rows), ["de", "fr"]);
  });

  // Hardening: an every-project run marked rows by language code in whichever project was open.
  it("a run over several projects marks only the open project's languages, whichever was open at its start", () => {
    let open: string | null = PROJECT;
    const { s } = service(new MemoryKept(), { project: () => open });
    void s.start({ tab: "review", label: "L", script: "translate", args: ["levels", "clear", "--all-projects"], log: "always",
      writesProject: true, writesLocales: ["de", "fr"],
      writesIn: [{ folder: PROJECT, locales: ["de"] }, { folder: "D:\\src\\other", locales: ["fr"] }] });
    assert.deepEqual(s.writing(), { all: false, locales: ["de"] });
    // The folder changed during the run: the new project's own languages, not the start project's.
    // Another case and separator name the same folder on Windows only (projectKey follows the OS).
    open = process.platform === "win32" ? "d:/src/OTHER" : "D:\\src\\other";
    assert.deepEqual(s.writing(), { all: false, locales: ["fr"] });
    open = "D:\\src\\third";
    assert.deepEqual(s.writing(), { all: false, locales: [] });
    open = null;
    assert.deepEqual(s.writing(), { all: false, locales: ["de", "fr"] });
  });

  // Review fix: a run in another project (started before the folder changed) marked this project's rows.
  it("counts only runs that write the open project", () => {
    let open: string | null = PROJECT;
    const { s } = service(new MemoryKept(), { project: () => open });
    void s.start({ tab: "translate", label: "L", script: "translate", args: RUN_ARGS, log: "always" });
    assert.deepEqual(s.writing(), { all: false, locales: ["ur"] });
    open = "D:\\src\\other";
    assert.deepEqual(s.writing(), { all: false, locales: [] }, "another project is open: its rows are not this run's");
    // A host that cannot say which project is open counts the run, rather than hiding a real write.
    open = null;
    assert.deepEqual(s.writing(), { all: false, locales: ["ur"] });
    s.stop(s.state("run")!.id);
  });
});

describe("live output of a run (an after-translation step, UI plan 9.6)", () => {
  it("a live-output run carries its newest plain lines on the state while it runs; progress lines never show there", async () => {
    const { s, spawn, clock, states } = service();
    void s.start({ tab: "languages", label: "Running Upload", script: "translate", args: ["after_run", PROJECT, "run", "Upload", "--json"],
      log: "always", liveOutput: true });
    // Lines more than the throttle apart are each sent at once.
    for (let i = 1; i <= 14; i++) {
      clock.now += 1000;
      spawn.last.child.err(`line ${i}\n`);
    }
    spawn.last.child.err(progress(1, 2, 3));
    await flush(5);
    const shown = states.filter((x) => x.phase === "running" && x.output).map((x) => x.output!);
    assert.deepEqual(shown[0], ["line 1"]);
    // Only the newest lines are kept, the oldest first; the progress line is not output.
    assert.equal(shown[shown.length - 1].length, 12);
    assert.deepEqual([shown[shown.length - 1][0], shown[shown.length - 1][11]], ["line 3", "line 14"]);
    spawn.last.child.close(0);
    await flush(5);
  });

  it("a run without liveOutput never carries output lines", async () => {
    const { s, spawn, clock, states } = service();
    void s.start({ tab: "problems", label: "Preview", script: "translate", args: ["health", PROJECT], log: "always" });
    clock.now += 1000;
    spawn.last.child.err("a note\n");
    spawn.last.child.close(0);
    await flush(5);
    assert.ok(states.every((x) => x.output === undefined));
  });
});
