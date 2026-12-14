/*
 * The click-to-helper path end to end, with FAKES only: no model, no Ollama, no translation, no real process.
 *
 * A Translate click in a window whose environment carries agent-session markers (VS Code opened from an agent's
 * terminal) must (1) start the background helper with a clean environment, (2) put the job in the helper's line with a
 * registry-name scope, (3) be accepted by the helper (a fake that refuses a process carrying a marker, like the real
 * guard), and (4) show the helper's result in the run card. The spawn policy is checked on the way: the click and the
 * helper carry an owner signal and lose the markers, a read-only run with no signal keeps its environment.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { AGENT_REFUSAL_HELPER, OWNER_GO_ENV, OWNER_GO_VALUE, isAgentMarker } from "../../src/pageGate";
import { QueueSubmit, QueuedJob, RunQueue, RunRequest, RunService, ownerSignalOf } from "../../src/screens/runService";
import { HelperService } from "../../src/services/helper";
import { EXTENSION, t } from "./helpers";
import { FakeSpawn, flush } from "./fakeChild";

/** The owner's window: markers from an agent's terminal, the owner's own setting, and the go-ahead that must never pass. */
const PARENT: Record<string, string> = {
  CLAUDECODE: "1", CLAUDE_AGENT_SDK_VERSION: "0.2.1", CLAUDE_CODE_ENTRYPOINT: "claude-vscode", AI_AGENT: "claude-code",
  CLAUDE_CODE_TMPDIR: "D:\\t", PATH: "p", [OWNER_GO_ENV]: "leaked",
};
/** A project the registry knows by name, as the Translate tab's click names it. */
const PROJECT = "my_app";
const TRANSLATE: RunRequest = { tab: "translate", label: "Translating", script: "translate", args: ["run", PROJECT, "--locale", "de"],
  ownerGo: true, click: true, writesProject: true, writesLocales: "args", log: "always" };

/** The registry-name pattern, read from the helper's own validator so a change there fails this test. */
function registryName(): RegExp {
  const py = fs.readFileSync(path.join(EXTENSION, "..", "scripts", ".shared", "daemon", "schema.py"), "utf8");
  return new RegExp(/_NAME = re\.compile\(r"([^"]+)"\)/.exec(py)![1]);
}

/** Markers in a spawned environment, by the guard's own rule. */
const markersOf = (env: Record<string, string | undefined>): string[] => Object.keys(env).filter((k) => env[k] !== undefined && isAgentMarker(k));

/**
 * A fake helper that behaves like the real one where it matters here: it refuses every job when the process it was
 * started in carried a marker (the guard), validates the job's scope.project (registry name or null) and reports a result.
 */
class FakeHelper implements RunQueue {
  readonly accepted: QueueSubmit[] = [];
  readonly refusals: string[] = [];
  private readonly following = new Map<string, { each: (job: QueuedJob) => void; done: (job: QueuedJob) => void }>();

  constructor(private readonly helper: { start(): Promise<unknown> }, private readonly spawn: FakeSpawn, private readonly name: RegExp) {}

  async submit(job: QueueSubmit): Promise<{ jobId: string } | { problem: string; helperDown?: boolean }> {
    // The click starts the helper first when it is not running (extension.ts runQueue -> helperUp).
    const started = this.helper.start();
    this.spawn.last.child.emit("spawn");
    await started;
    // The helper's guard: a marker in ITS environment refuses the job.
    if (markersOf((this.spawn.last.options.env ?? {}) as Record<string, string>).length) {
      this.refusals.push(AGENT_REFUSAL_HELPER);
      return { problem: AGENT_REFUSAL_HELPER };
    }
    // The helper accepts only a registry name or null as the job's project scope.
    if (job.project !== null && !this.name.test(job.project)) {
      return { problem: "scope.project: must be null or a registry project name" };
    }
    this.accepted.push(job);
    return { jobId: `j${this.accepted.length}` };
  }

  follow(jobId: string, each: (job: QueuedJob) => void): Promise<QueuedJob> {
    return new Promise((done) => this.following.set(jobId, { each, done }));
  }

  stop(): void { /* not used here */ }

  /** The helper reports a row; a final state ends the wait. */
  report(jobId: string, job: QueuedJob): void {
    const f = this.following.get(jobId)!;
    f.each(job);
    if (["done", "failed", "stopped"].includes(job.state)) {
      this.following.delete(jobId);
      f.done(job);
    }
  }
}

/** A run service and a helper service over fakes, both in the marked window. */
function rig() {
  const runSpawn = new FakeSpawn();
  const helperSpawn = new FakeSpawn();
  const helper = new HelperService({ repo: () => path.resolve("T"), python: () => ["py", "-3"], spawn: helperSpawn.spawn, settleMs: 0, env: () => PARENT });
  const line = new FakeHelper(helper, helperSpawn, registryName());
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "st-click-e2e-"));
  let n = 0;
  const s = new RunService({ t, repo: () => "T", python: () => ["py"], logRoot: () => dir, env: () => PARENT, now: () => new Date(1_800_000_000_000),
    suspendWatch: () => ({ dispose: () => undefined }), requestCheck: () => undefined, onChange: () => undefined, spawn: runSpawn.spawn,
    newId: () => `r${++n}`, writeLog: () => "L", project: () => PROJECT, pauseDir: () => dir, queue: line });
  return { s, line, helper, runSpawn, helperSpawn };
}

describe("a Translate click with agent markers in the parent environment, end to end (fakes only)", () => {
  it("starts a clean helper, queues the job with a registry-name scope, and the card shows the helper's result", async () => {
    const { s, line, runSpawn, helperSpawn } = rig();
    const pending = s.start(TRANSLATE);
    await flush();
    // The helper was started by the click with every marker removed, and the owner's own setting kept.
    assert.equal(helperSpawn.calls.length, 1);
    const helperEnv = helperSpawn.last.options.env as Record<string, string>;
    assert.deepEqual(markersOf(helperEnv), []);
    assert.equal(helperEnv.CLAUDE_CODE_TMPDIR, "D:\\t");
    assert.equal(helperEnv[OWNER_GO_ENV], undefined, "the helper never gets the go-ahead");
    // The job went to the helper's line, not to a child of this window, scoped by the registry name.
    assert.equal(runSpawn.calls.length, 0);
    assert.equal(line.refusals.length, 0, "the fake helper's guard found no marker");
    assert.equal(line.accepted.length, 1);
    assert.equal(line.accepted[0].project, PROJECT);
    assert.ok(registryName().test(line.accepted[0].project!));
    assert.deepEqual([line.accepted[0].kind, line.accepted[0].locales], ["translate", ["de"]]);
    // The helper reports; the card ends with its tally.
    line.report("j1", { state: "running" });
    assert.equal(s.state("run")!.waiting, false);
    line.report("j1", { state: "done", log: "D:\\logs\\run.log", updated_at: "2027-01-15T08:00:00.000Z",
      result: { code: 0, parts: ["b1"], causes: [{ v: 1, code: "run_tally", locale: "de", written: 5, held: 0, failed: 0 }] } });
    const outcome = await pending;
    assert.equal(outcome.ok, true);
    assert.equal(outcome.log, "D:\\logs\\run.log");
    const card = s.state("run")!;
    assert.equal(card.phase, "done");
    assert.deepEqual(card.tally, { de: { written: 5, held: 0, failed: 0 } });
  });

  it("the same click is refused when the helper was started with the markers still in its environment (the proof the strip matters)", async () => {
    // A helper process that skipped the policy: the raw parent environment, markers and all.
    const raw = new FakeSpawn();
    raw.spawn("py", [], { env: PARENT });
    const line = new FakeHelper({ start: () => Promise.resolve({ ok: true, why: "" }) }, raw, registryName());
    const answer = await line.submit({ kind: "translate", script: "translate", args: ["run", PROJECT], label: "x", project: PROJECT, locales: ["de"] });
    assert.deepEqual(answer, { problem: AGENT_REFUSAL_HELPER });
    assert.equal(line.accepted.length, 0);
    // And a scope that is not a registry name is refused by the helper's validator, so the run service sends null instead.
    const clean = new FakeSpawn();
    clean.spawn("py", [], { env: { PATH: "p" } });
    const ok = new FakeHelper({ start: () => Promise.resolve({ ok: true, why: "" }) }, clean, registryName());
    assert.ok("problem" in await ok.submit({ kind: "translate", script: "translate", args: [], label: "x", project: "D:\\src\\my_app", locales: [] }));
    assert.ok("jobId" in await ok.submit({ kind: "translate", script: "translate", args: [], label: "x", project: null, locales: [] }));
  });

  it("a click's direct run (helper down) spawns clean with the go-ahead for that child only; a read-only run keeps its environment", async () => {
    const down: RunQueue = { submit: () => Promise.resolve({ problem: "down", helperDown: true }), follow: () => new Promise(() => undefined), stop: () => undefined };
    const spawn = new FakeSpawn();
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "st-click-e2e-"));
    let n = 0;
    const s = new RunService({ t, repo: () => "T", python: () => ["py"], logRoot: () => dir, env: () => PARENT, now: () => new Date(1_800_000_000_000),
      suspendWatch: () => ({ dispose: () => undefined }), requestCheck: () => undefined, onChange: () => undefined, spawn: spawn.spawn,
      newId: () => `r${++n}`, writeLog: () => "L", project: () => PROJECT, pauseDir: () => dir, queue: down });
    void s.start(TRANSLATE);
    await flush();
    const env = spawn.last.options.env as Record<string, string>;
    assert.deepEqual(markersOf(env), [], "the click's own child is clean");
    assert.equal(env[OWNER_GO_ENV], OWNER_GO_VALUE, "the go-ahead reaches this one child");
    spawn.last.child.close(0);
    await flush();
    // A screen's own read-only preview carries no owner signal: nothing to strip, nothing laundered.
    void s.start({ tab: "translate", label: "Preview", script: "translate", args: ["run", PROJECT, "--dry-run", "--json"], writesProject: false, auto: true } as never);
    await flush();
    const preview = spawn.last.options.env as Record<string, string>;
    assert.ok(markersOf(preview).length >= 4, "no owner signal: the markers are left as they were");
    assert.equal(preview[OWNER_GO_ENV], undefined);
  });

  it("the owner signal of a run: a person's start is a click, the saved opt-in steps are opt-in, a screen's own read-only run is none", () => {
    assert.equal(ownerSignalOf(TRANSLATE), "click");
    assert.equal(ownerSignalOf({ script: "translate", args: ["after_run", PROJECT, "run-auto", "--json"], auto: true }), "opt-in");
    assert.equal(ownerSignalOf({ script: "translate", args: ["run", PROJECT, "--dry-run"], auto: true }), "none");
    assert.equal(ownerSignalOf({ script: "translate", args: ["health", PROJECT, "--json"] }), "none");
  });
});
