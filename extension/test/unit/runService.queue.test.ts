/*
 * Activity plan Step 5: a translation run or redo a person clicks joins the background helper's line instead of running
 * in this window. The card that started it gets the same outcome as before (cause words, tally, backup runs for Undo
 * This Run, the log), built from the job's end; Activity lists the job once, as the helper's. A fake line stands in for
 * the helper: nothing is spawned and no model runs.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { RunState } from "../../src/screens/protocol";
import { QueueSubmit, QueuedJob, RunQueue, RunRequest, RunService, RunServiceDeps, localesOfArgs, projectOfArgs, queueKind, startedByPerson } from "../../src/screens/runService";
import { FakeSpawn, flush } from "./fakeChild";
import { t } from "./helpers";

const PROJECT = "D:\\src\\my_app";
/** A real translation run of the Translate tab: a click, so it carries the go-ahead and joins the line. */
const TRANSLATE: RunRequest = { tab: "translate", label: "Translating", script: "translate", args: ["run", PROJECT, "--locale", "de"],
  ownerGo: true, click: true, writesProject: true, writesLocales: "args", log: "always" };
/** A Review redo. */
const REDO: RunRequest = { tab: "review", label: "Redoing", script: "translate", args: ["redo", "run", PROJECT, "--select", "x.json"],
  ownerGo: true, click: true, writesProject: true, writesLocales: "all", log: "always" };
/** Compare Models: queued as kind compare since Step 6. */
const BENCH: RunRequest = { tab: "benchmark", label: "Comparing models", script: "translate", args: ["bench_run", "--size", "s"],
  ownerGo: true, click: true, log: "always", anchor: "bench" };
/** Regional English adapted by the model: a model run, queued as kind adapt. */
const ADAPT: RunRequest = { tab: "translate", label: "Adapting", script: "translate", args: ["variants", PROJECT, "--adapt", "--language", "en"],
  ownerGo: true, click: true, writesProject: true, writesLocales: "all", log: "always" };

/** A fake helper line: records what was submitted and lets a test move each job along. */
class FakeLine implements RunQueue {
  readonly submitted: QueueSubmit[] = [];
  readonly stopped: string[] = [];
  refuse: string | null = null;
  /** Set with refuse: the helper could not be started or reached (the run falls back to this window). */
  down = false;
  private readonly followed = new Map<string, { each: (job: QueuedJob) => void; done: (job: QueuedJob) => void }>();

  submit(job: QueueSubmit): Promise<{ jobId: string } | { problem: string }> {
    this.submitted.push(job);
    return Promise.resolve(this.refuse ? { problem: this.refuse, ...(this.down ? { helperDown: true } : {}) }
      : { jobId: `j${this.submitted.length}` });
  }

  follow(jobId: string, each: (job: QueuedJob) => void): Promise<QueuedJob> {
    return new Promise((done) => this.followed.set(jobId, { each, done }));
  }

  stop(jobId: string): void {
    this.stopped.push(jobId);
  }

  /** Tell the follower of *jobId* its new row; a final state ends the wait. */
  move(jobId: string, job: QueuedJob): void {
    const f = this.followed.get(jobId)!;
    f.each(job);
    if (["done", "failed", "stopped"].includes(job.state)) {
      this.followed.delete(jobId);
      f.done(job);
    }
  }
}

/** A run service over the fake line; `over` replaces any dependency. */
function service(over: Partial<RunServiceDeps> = {}) {
  const spawn = new FakeSpawn();
  const line = new FakeLine();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "st-queue-test-"));
  const changes: { section: string; run: RunState }[] = [];
  const checks: string[] = [];
  let n = 0;
  const s = new RunService({
    t, repo: () => "T", python: () => ["py"], logRoot: () => dir, env: () => ({}), now: () => new Date(1_800_000_000_000),
    suspendWatch: () => ({ dispose: () => undefined }), requestCheck: (kind) => checks.push(kind),
    onChange: (section, run) => changes.push({ section, run }), spawn: spawn.spawn, newId: () => `r${++n}`,
    writeLog: () => "L", project: () => PROJECT, pauseDir: () => dir, queue: line, ...over,
  });
  return { s, spawn, line, changes, checks };
}

/** A cause record as the runner keeps it from the child's line. */
const cause = (code: string, facts: Record<string, string | number> = {}) => ({ v: 1, code, ...facts });

describe("translation runs join the helper's line (Activity plan Step 5)", () => {
  it("submits a clicked translation to the line and starts no child here", async () => {
    const { s, spawn, line, changes } = service();
    void s.start(TRANSLATE);
    await flush();
    assert.equal(spawn.calls.length, 0, "the helper runs it, not this window");
    assert.deepEqual(line.submitted, [{ kind: "translate", script: "translate", args: ["run", PROJECT, "--locale", "de"],
      // A folder path is no registry name, so the helper is sent no project (null) rather than a refused path.
      label: "Translating", project: null, locales: ["de"] }]);
    // The card says it waits in the line until the helper starts it; Activity lists the job itself (jobId).
    const first = changes[0].run;
    assert.equal(first.phase, "running");
    assert.equal(first.waiting, true);
    assert.equal(s.state("run")!.jobId, "j1");
    line.move("j1", { state: "running" });
    assert.equal(s.state("run")!.waiting, false, "running in the helper now");
  });

  it("accepts a second translation start while the first job is queued or running, and names who is ahead", async () => {
    const { s, line, changes } = service();
    void s.start(TRANSLATE);
    await flush();
    // The first job runs in the helper; a second click used to be refused as "another run is under way on this screen".
    line.move("j1", { state: "running" });
    const second = s.start({ ...TRANSLATE, args: ["run", PROJECT, "--locale", "fr"] });
    await flush();
    assert.equal(line.submitted.length, 2, "the second click joined the helper's line");
    line.move("j2", { state: "queued", behind: { project: "Alpha", ahead: 1 } });
    const waiting = changes[changes.length - 1].run;
    assert.equal(waiting.waiting, true);
    assert.deepEqual(waiting.behind, { project: "Alpha", ahead: 1 });
    assert.equal(waiting.fix?.tab, "activity", "the card offers Open Activity with the line");
    line.move("j2", { state: "running" });
    const running = changes[changes.length - 1].run;
    assert.ok(!running.behind && !running.fix, "no stale queued line once it runs");
    line.move("j2", { state: "done", result: { code: 0 } });
    assert.equal((await second).ok, true);
  });

  it("gives the card the same outcome as a run of its own when the job ends", async () => {
    const { s, line, checks } = service();
    const pending = s.start(TRANSLATE);
    await flush();
    line.move("j1", { state: "done", log: "D:\\logs\\run.log", updated_at: "2027-01-15T08:00:00.000Z",
      result: { code: 0, parts: ["b1", "b2"], causes: [cause("run_tally", { locale: "de", written: 4, held: 1, failed: 0 })] } });
    const outcome = await pending;
    assert.equal(outcome.ok, true);
    assert.equal(outcome.reason, "exit");
    assert.equal(outcome.log, "D:\\logs\\run.log");
    assert.equal(outcome.endedAt, "2027-01-15T08:00:00.000Z");
    const ended = s.state("run")!;
    assert.equal(ended.phase, "done");
    assert.deepEqual(ended.tally, { de: { written: 4, held: 1, failed: 0 } });
    assert.ok(!("waiting" in ended), "an ended run waits for nothing");
    // Undo This Run takes back every part's backup, newest first, as for a run of this window.
    assert.deepEqual(s.undoPlan(ended.id), { kind: "run", project: PROJECT, parts: ["b2", "b1"], locales: ["de"] });
    assert.ok(checks.includes("project"), "the project is checked again after the job wrote");
  });

  it("words a failed job's cause, and a stopped one as stopped", async () => {
    const { s, line } = service();
    const failing = s.start(TRANSLATE);
    await flush();
    line.move("j1", { state: "failed", cause: "Ollama is not running",
      result: { code: 1, causes: [cause("ollama_not_running")], tail: ["Error: Ollama is not running"] } });
    const failed = await failing;
    assert.equal(failed.ok, false);
    assert.equal(failed.cause?.code, "ollama_not_running");
    assert.equal(s.state("run")!.phase, "failed");
    const stopping = s.start(TRANSLATE);
    await flush();
    // Stop on the card goes to the helper, which ends the job; the outcome comes from its end.
    assert.equal(s.stop(s.state("run")!.id), true);
    assert.deepEqual(line.stopped, ["j2"]);
    line.move("j2", { state: "stopped", result: { code: null } });
    const stopped = await stopping;
    assert.equal(stopped.reason, "cancel");
    assert.equal(s.state("run")!.phase, "stopped");
  });

  it("does not call a job the helper ended at its limit stopped by the person", async () => {
    const { s, line } = service();
    const pending = s.start(TRANSLATE);
    await flush();
    line.move("j1", { state: "stopped", reason: "limit_strings", result: { code: null } });
    const outcome = await pending;
    assert.equal(outcome.reason, "exit");
    assert.equal(outcome.ok, false);
    assert.match(outcome.summary, /^The background helper stopped this run at its limit\./);
  });

  it("says the helper's refusal on the card, and runs nothing", async () => {
    const { s, line, spawn } = service();
    line.refuse = "The background helper did not start.";
    const outcome = await s.start(TRANSLATE);
    assert.equal(outcome.ok, false);
    assert.equal(outcome.reason, "no_tool", "a start that never reached the line, as a refused start");
    assert.equal(outcome.summary, "The background helper did not start.");
    assert.equal(s.state("run")!.phase, "failed");
    assert.equal(spawn.calls.length, 0);
  });

  it("runs a click in this window when the helper cannot start, with one notice per window (usability fix)", async () => {
    const notices: string[] = [];
    const { s, spawn, line } = service({ fallbackNotice: (text) => notices.push(text) });
    line.refuse = "The background helper did not start.";
    line.down = true;
    void s.start(TRANSLATE);
    await flush();
    assert.equal(line.submitted.length, 1, "the line was tried first");
    assert.equal(spawn.calls.length, 1, "then the run started here, as before Step 5");
    assert.equal(s.state("run")!.phase, "running");
    assert.ok(!s.state("run")!.jobId, "a run of this window, not a helper job");
    assert.equal(notices.length, 1);
    assert.match(notices[0], /running in this window/);
    spawn.last.child.close(0);
    await flush();
    void s.start(TRANSLATE);
    await flush();
    assert.equal(spawn.calls.length, 2);
    assert.equal(notices.length, 1, "said once per window, not at every click");
  });

  it("queues a redo as kind redo, and keeps its selection file until the job ends", async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "st-queue-redo-"));
    const select = path.join(dir, "x.json");
    fs.writeFileSync(select, "{}");
    const { s, line } = service();
    const pending = s.start({ ...REDO, files: [select] });
    await flush();
    assert.equal(line.submitted[0].kind, "redo");
    assert.equal(line.submitted[0].project, null, "a folder path is never sent as the project");
    // Paused on Activity: the job waits in the line and still needs the file.
    line.move("j1", { state: "paused" });
    assert.ok(fs.existsSync(select));
    assert.equal(s.state("run")!.waiting, true);
    line.move("j1", { state: "done", result: { code: 0 } });
    await pending;
    assert.ok(!fs.existsSync(select), "the selection goes once the redo ended for good");
  });

  it("does not hold a queued run back for the helper's own work, but does for a model run of this window", async () => {
    const helper = service({ helperTranslating: () => true });
    void helper.s.start(TRANSLATE);
    await flush();
    assert.equal(helper.line.submitted.length, 1, "the line runs one job at a time; the helper's job is not in the way");
    // Without the go-ahead the adapt cannot join the line as a model job, nor as a plain change (no writesProject).
    const { s, line, spawn } = service();
    void s.start({ ...ADAPT, ownerGo: false, writesProject: false, writesLocales: undefined });
    assert.equal(spawn.calls.length, 1, "a model run of this window");
    const outcome = await s.start(TRANSLATE);
    assert.equal(outcome.reason, "busy");
    assert.equal(outcome.cause?.code, "model_busy");
    assert.equal(line.submitted.length, 0);
    // A queued run is the helper's work, so it does not hold back this window's model runs as a local one would.
    const other = service({ helperTranslating: () => false });
    void other.s.start(TRANSLATE);
    await flush();
    assert.equal(other.s.modelRunning(), null);
  });

  it("runs here as before without the line, or for a run without the person's go-ahead", async () => {
    const without = service({ queue: undefined });
    void without.s.start(TRANSLATE);
    assert.equal(without.spawn.calls.length, 1);
    const { s, line, spawn } = service();
    void s.start({ ...TRANSLATE, ownerGo: false, writesProject: false, writesLocales: undefined });
    assert.equal(spawn.calls.length, 1);
    void s.start({ ...TRANSLATE, tab: "problems", args: ["run", PROJECT, "--dry-run", "--json"] });
    assert.equal(line.submitted.length, 0, "a count runs no model and stays a quick action");
  });

  // Step 8: the steps after translation run in the line too, with the owner's switch as their go-ahead (no click).
  it("queues the steps after translation without a go-ahead, and leaves no bar when no step was on", async () => {
    const { s, line, spawn } = service();
    const request: RunRequest = { tab: "after", label: "Running the steps after translation", script: "translate",
      args: ["after_run", PROJECT, "run-auto", "--json"], log: "always", click: false, auto: true, writesProject: true,
      writesLocales: "all", quietWhen: (json) => (json as { runs?: unknown[] } | null)?.runs?.length === 0 };
    const pending = s.start(request);
    await flush();
    assert.equal(spawn.calls.length, 0);
    assert.deepEqual(line.submitted[0], { kind: "after_run", script: "translate", args: ["after_run", PROJECT, "run-auto", "--json"],
      label: "Running the steps after translation", project: null, locales: [], byItself: true });
    line.move("j1", { state: "done", result: { code: 0, json: { runs: [] } } });
    const outcome = await pending;
    assert.deepEqual(outcome.json, { runs: [] });
    assert.equal(s.state("setup"), null, "nothing ran, so no bar is left behind");
    // Any other run without a click stays a quick action here.
    void s.start({ tab: "after", label: "List", script: "translate", args: ["after_run", PROJECT, "list", "--json"], log: "always" });
    assert.equal(line.submitted.length, 1);
  });

  it("reads the languages of a command line in every spelling", () => {
    assert.deepEqual(localesOfArgs(["run", "p", "--locale", "de", "--locale=fr", "--key=a"]), ["de", "fr"]);
    assert.deepEqual(localesOfArgs(["semantic_check", "--project", "p", "--locales", "de,fr", "--json"]), ["de", "fr"]);
    assert.deepEqual(localesOfArgs(["redo", "run", "p"]), []);
  });

  // Step 6: Compare Models, the speed test, a trial and the meaning check join the line too.
  it("names the job kind of every model run a click queues, and leaves the rest here", () => {
    const kind = (args: string[]) => queueKind({ script: "translate", args });
    assert.equal(kind(["run", PROJECT]), "translate");
    assert.equal(kind(["run", PROJECT, "--preview", "--limit", "5", "--model", "q", "--json"]), "translate");
    assert.equal(kind(["redo", "run", PROJECT, "--select", "x"]), "redo");
    assert.equal(kind(["bench_run", "--size", "s", "--i-said-run-it"]), "compare");
    assert.equal(kind(["bench_speed", "--slots", "1,2", "--i-said-run-it"]), "speed_test");
    assert.equal(kind(["engines", "trial", "--new", "q"]), "trial");
    assert.equal(kind(["semantic_check", "--project", PROJECT, "--locales", "de", "--json"]), "meaning_check");
    assert.equal(kind(["variants", PROJECT, "--adapt"]), "adapt");
    assert.equal(kind(["run", PROJECT, "--dry-run"]), null, "a count loads no model");
    assert.equal(kind(["engines", "ollama", "start"]), null, "starting Ollama is no job");
  });

  // Step 7: downloads, removals and installs join the line; the model a waiting translation needs goes first.
  it("names the job kind of downloads, removals and installs", () => {
    const kind = (args: string[]) => queueKind({ script: "translate", args });
    assert.equal(kind(["engines", "pull", "q", "--format", "jsonl"]), "download_model");
    assert.equal(kind(["llamacpp", "download", "--quant", "Q4", "--format", "jsonl"]), "download_model");
    assert.equal(kind(["engines", "remove", "q", "--format", "json"]), "remove_model");
    assert.equal(kind(["engines", "ollama", "install", "--format", "jsonl"]), "install_engine");
    assert.equal(kind(["engines", "ollama", "update", "--format", "jsonl"]), "install_engine");
    assert.equal(kind(["llamacpp", "install", "--format", "jsonl"]), "install_engine");
    assert.equal(kind(["engines", "ollama-move", "--to", "D:\\x", "--format", "json"]), "install_engine");
    assert.equal(kind(["engines", "ollama-move", "--to", "D:\\x", "--dry-run", "--format", "json"]), "install_engine",
      "the check before a move has no go-ahead, so it never reaches the line (ownerGo)");
    assert.equal(kind(["engines", "blobs", "--move", "D:\\x", "--format", "json"]), null, "moving model files is a quick action");
    assert.equal(kind(["engines", "make-default", "q"]), null);
    assert.equal(queueKind({ script: "build", args: ["engines", "pull", "q"] }), null);
  });

  it("puts a download a waiting translation needs at the front of the line, and keeps its JSON lines result", async () => {
    const { s, line } = service();
    const pending = s.start({ tab: "translate", label: "Downloading", script: "translate", ownerGo: true, click: true,
      log: "always", args: ["engines", "pull", "qwen", "--format", "jsonl"], queueFirst: true });
    await flush();
    assert.equal(line.submitted[0].kind, "download_model");
    assert.equal(line.submitted[0].first, true);
    assert.equal(line.submitted[0].project, null);
    line.move("j1", { state: "done", result: { code: 0, json: { status: "success" } } });
    assert.deepEqual((await pending).json, { status: "success" });
    // A plain download from Setup > Engine takes its place in the line.
    void s.start({ tab: "engines", label: "Downloading", script: "translate", ownerGo: true, click: true, log: "always",
      args: ["engines", "pull", "qwen", "--format", "jsonl"] });
    await flush();
    assert.equal(line.submitted[1].first, undefined);
  });

  it("queues Compare Models with no project, and gives its card the child's JSON document and summary", async () => {
    const { s, line, spawn } = service();
    const pending = s.start(BENCH);
    await flush();
    assert.equal(spawn.calls.length, 0);
    assert.deepEqual(line.submitted[0], { kind: "compare", script: "translate", args: ["bench_run", "--size", "s"],
      label: "Comparing models", project: null, locales: [] });
    assert.equal(s.state("pc")!.pausable, undefined, "only a translation stops cleanly at a pause");
    line.move("j1", { state: "failed", result: { code: 2, json: { summary: "No candidate model is installed." } } });
    const outcome = await pending;
    assert.deepEqual(outcome.json, { summary: "No candidate model is installed." });
    assert.equal(outcome.summary, "No candidate model is installed.", "the command's own summary, as for a run here");
  });

  it("queues the meaning check under its --project", async () => {
    const { s, line } = service();
    void s.start({ tab: "problems", label: "Checking meaning", script: "translate", ownerGo: true, click: true, log: "always",
      args: ["semantic_check", "--project", PROJECT, "--locales", "de,fr", "--json"] });
    await flush();
    assert.equal(line.submitted[0].kind, "meaning_check");
    assert.equal(line.submitted[0].project, null, "a folder path is never sent as the project");
    assert.deepEqual(line.submitted[0].locales, ["de", "fr"]);
  });
});

/*
 * Fix: the steps before and after translation name the project by its folder (`after_run <folder> run-auto`), and the
 * folder went to the helper as scope.project, which accepts only a registry name or null. The helper refused the job
 * with "scope.project: must be null or a registry project name". Only a registry-shaped name is sent now.
 */
describe("the project a queued run names", () => {
  it("sends a registry name as is and a folder path as null, for every kind", () => {
    assert.equal(projectOfArgs("translate", ["run", "my_app", "--locale", "de"]), "my_app");
    assert.equal(projectOfArgs("after_run", ["after_run", "my_app", "run-auto"]), "my_app");
    assert.equal(projectOfArgs("after_run", ["after_run", PROJECT, "run-auto", "--when", "before", "--json"]), null);
    assert.equal(projectOfArgs("after_run", ["after_run", "/home/me/my_app", "run-auto"]), null);
    assert.equal(projectOfArgs("redo", ["redo", "run", PROJECT]), null);
    assert.equal(projectOfArgs("meaning_check", ["semantic_check", "--project", PROJECT]), null);
    assert.equal(projectOfArgs("meaning_check", ["semantic_check", "--project", "my_app"]), "my_app");
  });

  it("counts a click, a go-ahead and the steps before translation as a person's run, never a screen's own check", () => {
    assert.equal(startedByPerson({ click: true }), true);
    assert.equal(startedByPerson({ ownerGo: true }), true);
    assert.equal(startedByPerson({ beforeTranslation: true, auto: true }), true);
    assert.equal(startedByPerson({ auto: true, click: true }), false);
    assert.equal(startedByPerson({}), false);
  });
});

describe("a helper job that ends failed", () => {
  it("reaches the clicked card: anchor and person-started mark are on the run, and the cause is its summary", async () => {
    const { s, line, changes } = service();
    const pending = s.start({ ...TRANSLATE, anchor: "run" });
    await flush();
    line.move("j1", { state: "failed", cause: "The model did not answer." });
    const outcome = await pending;
    assert.equal(outcome.ok, false);
    const last = changes[changes.length - 1].run;
    assert.equal(last.phase, "failed");
    assert.equal(last.anchor, "run", "drawn in the card that was clicked, not the screen header");
    assert.equal(last.userStarted, true, "so the failure toast is raised");
    assert.ok(last.summary, "the card shows the cause");
  });
});

// Owner ruling: no screen has a run lane of its own. A click that writes joins the Activity queue; a read never waits.
describe("every write goes through the queue, and nothing is refused for a busy screen", () => {
  /** A Review level change: a write with no model and no go-ahead. */
  const APPROVE: RunRequest = { tab: "review", label: "Approving", script: "translate", args: ["levels", "approve", "demo"],
    writesProject: true, writesLocales: [], log: "always" };
  /** A quick read the Review tab asks for by itself. */
  const READ: RunRequest = { tab: "review", label: "Reading the backup", script: "translate", args: ["restore", "x", "--dry-run"],
    log: "onFailure", auto: true, resultInTab: true };

  it("queues a write behind a redo as a change job, and keeps its card until it ends", async () => {
    const { s, line, spawn } = service();
    void s.start(REDO);
    const pending = s.start(APPROVE);
    await flush();
    assert.equal(spawn.calls.length, 0);
    assert.deepEqual(line.submitted.map((j) => j.kind), ["redo", "change"]);
    assert.equal(line.submitted[1].byItself, undefined, "a person's click, not the tool by itself");
    assert.equal(s.state("run")!.waiting, true);
    line.move("j2", { state: "done", result: { code: 0, json: { ok: true } } });
    assert.deepEqual((await pending).json, { ok: true });
  });

  it("starts two reads at once beside a queued write, and the write keeps the run bar", async () => {
    const { s, spawn } = service();
    void s.start(APPROVE);
    void s.start(READ);
    void s.start(READ);
    await flush();
    assert.equal(spawn.calls.length, 2, "neither read is refused or waits");
    assert.equal(s.state("run")!.label, "Approving");
  });

  it("sends a picked list that would go on stdin as a file of the job, removed when it ends", async () => {
    const { s, line } = service();
    const pending = s.start({ ...APPROVE, args: ["keyscan", "remove", "--items", "-", "--json"], stdin: "[]" });
    await flush();
    const file = line.submitted[0].args[3];
    assert.equal(fs.readFileSync(file, "utf8"), "[]");
    line.move("j1", { state: "done", result: { code: 0 } });
    await pending;
    assert.ok(!fs.existsSync(file));
  });

  it("without the helper's line, a second write waits its turn instead of being refused", async () => {
    const { s, spawn } = service({ queue: undefined });
    void s.start(APPROVE);
    void s.start({ ...APPROVE, label: "Locking" });
    await flush();
    assert.equal(spawn.calls.length, 1);
    assert.equal(s.state("run")!.waiting, true);
    spawn.last.child.close(0);
    await flush();
    assert.equal(spawn.calls.length, 2);
  });

  it("queues the regional rules runs as change jobs: the automatic one by itself, a clicked one as a click", async () => {
    const { s, line, spawn } = service();
    /** The request of services/rulesAuto.ts: no click and no go-ahead. */
    const auto = s.start({ tab: "translate", label: "Writing regional versions", script: "translate",
      args: ["variants", "demo", "--auto", "--json"], log: "always", anchor: "regional", click: false, auto: true,
      quietWhen: () => true, writesProject: true, writesLocales: ["en_GB"] });
    /** Create Regional Varieties, as the Translate tab asks for it. */
    void s.start({ tab: "translate", label: "Creating regional varieties", script: "translate", args: ["variants", "demo", "--json"],
      click: true, writesProject: true, writesLocales: ["en_GB"], log: "always" });
    await flush();
    assert.equal(spawn.calls.length, 0);
    assert.deepEqual(line.submitted.map((j) => [j.kind, j.byItself]), [["change", true], ["change", undefined]]);
    line.move("j1", { state: "done", result: { code: 0, json: { schema: "variants-run.v1", written: 0 } } });
    assert.equal((await auto).ok, true);
  });
});

describe("review fixes for queued runs", () => {
  const AUTO: RunRequest = { tab: "translate", label: "Writing regional versions", script: "translate",
    args: ["variants", "my_app", "--auto", "--json"], click: false, auto: true, writesProject: true, writesLocales: ["en-GB"],
    quietWhen: () => true, log: "always" };

  it("an automatic queued run leaves a running translation's bar alone", async () => {
    const { s, line } = service();
    void s.start(TRANSLATE);
    await flush();
    void s.start(AUTO);
    await flush();
    assert.equal(s.state("run")?.id, "r1");
    // Its quiet end does not take the translation's bar away either.
    line.move("j2", { state: "done", result: { code: 0 } } as unknown as QueuedJob);
    await flush();
    assert.equal(s.state("run")?.id, "r1");
  });

  it("a run with nothing to do puts back the ended bar it replaced", async () => {
    const { s, line } = service();
    void s.start(TRANSLATE);
    await flush();
    line.move("j1", { state: "done", result: { code: 0 } } as unknown as QueuedJob);
    await flush();
    void s.start(AUTO);
    await flush();
    assert.equal(s.state("run")?.id, "r2");
    line.move("j2", { state: "done", result: { code: 0 } } as unknown as QueuedJob);
    await flush();
    assert.equal(s.state("run")?.id, "r1");
  });

  it("adds the region files' languages a translation run wrote, so the commit takes them", async () => {
    const { s, line } = service();
    const done = s.start(TRANSLATE);
    await flush();
    line.move("j1", { state: "done", result: { code: 0, causes: [cause("rules_written", { written: 2, run: "b", locales: "en-GB" })] } } as unknown as QueuedJob);
    await done;
    assert.deepEqual(s.state("run")?.wrote, ["de", "en-GB"]);
  });

  it("an automatic queued run leaves an ended translation's Undo on the bar", async () => {
    const { s, line } = service();
    void s.start(TRANSLATE);
    await flush();
    line.move("j1", { state: "done", result: { code: 0, parts: ["b1"] } } as unknown as QueuedJob);
    await flush();
    void s.start({ ...AUTO, quietWhen: undefined });
    await flush();
    line.move("j2", { state: "done", result: { code: 0 } } as unknown as QueuedJob);
    await flush();
    assert.equal(s.state("run")?.id, "r1");
    assert.ok(s.undoPlan("r1"));
  });

  it("an automatic run that fails under a running translation says so in its own card", async () => {
    const { s, line } = service();
    void s.start(TRANSLATE);
    await flush();
    void s.start({ ...AUTO, quietWhen: undefined, anchor: "regional" });
    await flush();
    line.move("j2", { state: "failed", result: { code: 1 } } as unknown as QueuedJob);
    await flush();
    assert.equal(s.state("run")?.id, "r1");
    assert.deepEqual([s.clickLine("run")?.id, s.clickLine("run")?.anchor], ["r2", "regional"]);
  });

  it("a later good automatic run takes the old failure line away", async () => {
    const { s, line } = service();
    void s.start(TRANSLATE);
    await flush();
    void s.start({ ...AUTO, quietWhen: undefined });
    await flush();
    line.move("j2", { state: "failed", result: { code: 1 } } as unknown as QueuedJob);
    await flush();
    assert.ok(s.clickLine("run"));
    void s.start(AUTO);
    await flush();
    line.move("j3", { state: "done", result: { code: 0 } } as unknown as QueuedJob);
    await flush();
    assert.equal(s.clickLine("run"), null);
  });

  it("a queued run that takes the bar leaves the earlier one listed, and its Undo returns after a quiet run", async () => {
    const { s, line } = service();
    void s.start(TRANSLATE);
    await flush();
    void s.start({ ...TRANSLATE, args: ["run", PROJECT, "--locale", "fr"], quietWhen: () => true });
    await flush();
    assert.deepEqual(s.activeRuns().map((r) => r.id).sort(), ["r1", "r2"]);
    line.move("j1", { state: "done", result: { code: 0, parts: ["b1"] } } as unknown as QueuedJob);
    await flush();
    line.move("j2", { state: "done", result: { code: 0 } } as unknown as QueuedJob);
    await flush();
    assert.equal(s.state("run")?.id, "r1");
    assert.ok(s.undoPlan("r1"));
  });

  it("an automatic run in this window, with no helper line, leaves the running run's Stop", async () => {
    const { s } = service({ queue: undefined });
    void s.start({ ...TRANSLATE });
    await flush();
    void s.start(AUTO);
    await flush();
    assert.equal(s.state("run")?.id, "r1");
    assert.ok(s.stop("r1"));
  });

  it("a refused Resume beside a running queued run keeps that run's bar, its own Resume, and says why", async () => {
    const values = new Map<string, unknown>();
    const kept = { get: (k: string) => values.get(k), set: (k: string, v: unknown) => void values.set(k, v) };
    // A run paused earlier in a window with no helper line.
    const first = service({ kept, queue: undefined });
    const paused = first.s.start(TRANSLATE);
    await flush();
    assert.ok(first.s.pause(first.s.state("run")!.id));
    first.spawn.last.child.err('saropa-cause: {"v":1,"code":"run_paused","written":3,"left":7}\n').close(1);
    await paused;
    const id = first.s.pausedState("run")!.id;
    const { s, line } = service({ kept, newId: (() => { let n = 10; return () => `r${++n}`; })() });
    void s.start({ ...TRANSLATE, args: ["run", PROJECT, "--locale", "fr"] });
    await flush();
    line.refuse = "The background helper did not take the job.";
    await s.resume(id);
    assert.equal(s.state("run")?.id, "r11", "the running run keeps its bar");
    assert.equal(s.pausedState("run")?.id, id, "the paused run keeps its Resume");
    assert.equal(s.clickLine("run")?.id, id);
  });

  it("an ended run's Undo comes back when the clicks that took its bar are removed from the line", async () => {
    const { s, line } = service();
    void s.start(TRANSLATE);
    await flush();
    void s.start({ ...TRANSLATE, args: ["run", PROJECT, "--locale", "fr"] });
    await flush();
    void s.start({ ...TRANSLATE, args: ["run", PROJECT, "--locale", "it"] });
    await flush();
    line.move("j1", { state: "done", result: { code: 0, parts: ["b1"] } } as unknown as QueuedJob);
    await flush();
    line.move("j2", { state: "stopped", reason: "canceled" } as unknown as QueuedJob);
    await flush();
    line.move("j3", { state: "stopped", reason: "canceled" } as unknown as QueuedJob);
    await flush();
    assert.equal(s.state("run")?.id, "r1");
    assert.ok(s.undoPlan("r1"));
  });

  it("names the project of queued file changes", () => {
    assert.equal(projectOfArgs("change", ["variants", "my_app", "--auto"]), "my_app");
    assert.equal(projectOfArgs("change", ["levels", "approve", "my_app"]), "my_app");
    assert.equal(projectOfArgs("change", ["keyscan", "remove", "my_app"]), "my_app");
  });
});
