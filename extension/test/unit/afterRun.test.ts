/*
 * The project's own steps after a translation run (UI plan 9.6, work item 18): the automatic runner
 * (src/services/afterRunAuto.ts), the check kind's parse (src/checks/kinds/afterRun.ts) and which after_run
 * commands carry the click signal (src/pageGate.ts asksTypedYes).
 *
 * Isolation: every run goes to a fake start; no process starts, no step runs, nothing is written.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { AfterRunData, parseSteps } from "../../src/checks/kinds/afterRun";
import { AfterRunStep, CheckKind, CheckResult } from "../../src/checks/types";
import { keptKey } from "../../src/git/finishModel";
import { afterRunClickAct, asksTypedYes, childEnvFor } from "../../src/pageGate";
import { RunState } from "../../src/screens/protocol";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { KeptStore } from "../../src/screens/tab";
import { AfterRunAuto, afterRunKey, lastOf, readLastRun } from "../../src/services/afterRunAuto";
import { t } from "./helpers";

const FOLDER = "D:\\src\\my_app";

/** One listed step. */
function step(over: Partial<AfterRunStep> = {}): AfterRunStep {
  return { name: "Upload", command: "python up.py", irreversible: false, note: null, exit_codes: {}, enabled: true, changed: false,
    auto: true, last: null, ...over };
}

/** A kept store over a map. */
function store(): KeptStore & { map: Map<string, unknown> } {
  const map = new Map<string, unknown>();
  return { map, get: (k) => map.get(k), set: (k, v) => { if (v === undefined) { map.delete(k); } else { map.set(k, v); } } };
}

/** The service over fakes; `answer` is what run-auto would print. */
function rig(steps: AfterRunStep[], answer: Partial<RunOutcome> = {}, list: "here" | "none" = "here") {
  const kept = store();
  const started: RunRequest[] = [];
  // What the host says of the clicks under way, and what the next starts answer instead of `answer`.
  const host = { acting: false, next: [] as Partial<RunOutcome>[] };
  const data: AfterRunData = { list: { schema: "after-run-steps.v1", project: "my_app", error: null, approved: true, log_folder: "L",
    steps, applied: false, refused: [] }, presets: [] };
  // "here": the step list was read; "none": never read.
  const result = list === "none" ? null : { kind: "after_run", at: "x", ok: true, data, lastGood: null };
  // What the before-commit steps reported: null for "went well", else the failure's words.
  const prepared: (string | null)[] = [];
  const service = new AfterRunAuto({
    prepared: (_folder, failure) => { prepared.push(failure ?? null); },
    t, kept, folder: () => FOLDER,
    check: <T>(kind: CheckKind) => (kind === "after_run" ? result as CheckResult<T> | null : null),
    start: async (request) => {
      started.push(request);
      return { ok: true, code: 0, reason: "exit", log: "run.log", summary: "Finished.",
        json: { schema: "after-run-result.v1", project: "my_app", refused: [], skipped: [],
          runs: [{ name: "Upload", status: "done", exit_code: 0, result: "Done", started: "s", finished: "f", seconds: 1, log: "u.log" }] },
        ...answer, ...host.next.shift() } as RunOutcome;
    },
    acting: () => host.acting, requestCheck: () => undefined, now: () => new Date("2026-12-04T15:00:00Z"), log: () => undefined, changed: () => undefined,
  });
  return { kept, started, service, host, prepared };
}

/** The args of the run before a commit, and of the run after a write with no automatic commit. */
const BEFORE_COMMIT = ["after_run", FOLDER, "run-auto", "--when", "before_commit", "--json"];
const WRITTEN = ["after_run", FOLDER, "run-auto", "--when", "written", "--json"];
const AFTER = ["after_run", FOLDER, "run-auto", "--json"];

/** A translation run that ended. */
function ended(id: string, over: Partial<RunState> = {}): RunState {
  return { id, tab: "translate", label: "Translating", phase: "done", startedAt: "s", endedAt: "2026-12-04T14:59:00Z",
    writesTranslations: true, ...over } as RunState;
}

/** Let the fire-and-forget run settle. */
const settle = () => new Promise((r) => setImmediate(r));

describe("after-run steps: the automatic runner", () => {
  it("does nothing for a run that is not a finished write of translations", async () => {
    const r = rig([step()]);
    r.service.runChanged(ended("r1", { phase: "failed" }));
    r.service.runChanged(ended("r2", { tab: "issues" as never }));
    r.service.runChanged(ended("r3", { tab: "problems" as never, writesTranslations: undefined }));
    // Fix: a write that changed nothing, or wrote only other projects, must not start an upload.
    r.service.runChanged(ended("r4", { wroteNothing: true }));
    r.service.runChanged(ended("r5", { wrote: ["de"], wroteIn: [{ folder: "D:\\src\\other", locales: ["de"] }] }));
    await settle();
    assert.equal(r.started.length, 0);
  });

  // W9: Overview is no tab any more; its writes (repairs, cleanup) are made from Problems and the Translate home.
  it("follows writes from Problems as well as Translate and Review", async () => {
    for (const tab of ["translate", "review", "problems"]) {
      const r = rig([step()]);
      r.service.runChanged(ended(tab, { tab: tab as never }));
      await settle();
      assert.equal(r.started.length, 1, tab);
    }
  });

  it("with the automatic commit off, runs run-auto at once without a click, once per run, and keeps the outcome", async () => {
    const r = rig([step()]);
    r.service.runChanged(ended("r1"));
    r.service.runChanged(ended("r1"));
    await settle();
    assert.equal(r.started.length, 1);
    assert.deepEqual(r.started[0].args, WRITTEN, "the cleanup a commit needs runs too, ahead of a commit by hand");
    assert.equal(r.started[0].click, false);
    assert.ok(!r.started[0].ownerGo);
    assert.equal(r.started[0].tab, "after");
    assert.equal(readLastRun(r.kept.get(afterRunKey("last", FOLDER)))?.outcome, "done");
  });

  it("asks the tool whatever the list says: a step can be turned on from a console or another window", async () => {
    for (const list of ["here", "none"] as const) {
      const r = rig([step({ auto: false })], {}, list);
      r.service.runChanged(ended("r1"));
      await settle();
      assert.equal(r.started.length, 1, list);
      assert.equal(r.started[0].liveOutput, true, "the steps' output shows in the bar while they run");
      // An empty answer is marked as nothing to show; one that ran steps is not.
      assert.equal(r.started[0].quietWhen!({ schema: "after-run-result.v1", runs: [], refused: [], skipped: [] }), true);
      assert.equal(r.started[0].quietWhen!({ schema: "after-run-result.v1", runs: [{}], refused: [], skipped: [] }), false);
    }
  });

  it("waits while a click is still writing, then starts once", async () => {
    const r = rig([step()]);
    r.host.acting = true;
    r.service.runChanged(ended("r1", { tab: "problems" as never }));
    r.service.runChanged(ended("r2", { tab: "problems" as never }));
    await settle();
    assert.equal(r.started.length, 0, "no step between two writes of one click");
    r.host.acting = false;
    r.service.startPutOff();
    r.service.startPutOff();
    await settle();
    assert.equal(r.started.length, 1);
    assert.equal(r.kept.get(afterRunKey("waiting", FOLDER)), undefined);
  });

  it("a write that ends while the steps run gets its own pass afterwards", async () => {
    const r = rig([step()]);
    r.service.runChanged(ended("r1"));
    r.service.runChanged(ended("r2", { tab: "problems" }));
    await settle();
    await settle();
    assert.equal(r.started.length, 2);
  });

  it("with Setup taken by another run, keeps the steps waiting without a failure and starts them when it ends", async () => {
    const r = rig([step()]);
    r.host.next.push({ ok: false, code: null, reason: "busy", json: null });
    r.service.runChanged(ended("r1"));
    await settle();
    assert.equal(r.kept.get(afterRunKey("last", FOLDER)), undefined, "not reported as steps that could not start");
    assert.equal((r.kept.get(afterRunKey("waiting", FOLDER)) as { on?: string }).on, "run");
    // W11: Setup holds only the open project's tabs (Engine moved to "This PC"), so the run that ends is one of Setup's own.
    r.service.runChanged(ended("s1", { tab: "languages" as never, writesTranslations: undefined }));
    await settle();
    assert.equal(r.started.length, 2);
    assert.equal(readLastRun(r.kept.get(afterRunKey("last", FOLDER)))?.outcome, "done");
  });

  it("a run-auto that had nothing to run leaves the last outcome as it was", async () => {
    const r = rig([step()], { json: { schema: "after-run-result.v1", project: "my_app", refused: [], skipped: [], runs: [] } }, "none");
    r.service.runChanged(ended("r1"));
    await settle();
    assert.equal(r.started.length, 1);
    assert.equal(r.kept.get(afterRunKey("last", FOLDER)), undefined);
  });

  // Fix: the steps before a translation run end "done" on the Translate screen and started the steps after it.
  it("the end of the steps before a translation run does not start the run after one", async () => {
    const r = rig([step()]);
    r.service.runChanged(ended("r1", { beforeTranslation: true }));
    await settle();
    assert.equal(r.started.length, 0);
    r.service.runChanged(ended("r2"));
    await settle();
    assert.equal(r.started.length, 1, "the translation run itself is still followed");
  });

  it("with the automatic commit on, waits for the Git step; a failed Git step stops the steps", async () => {
    const r = rig([step()]);
    r.kept.set(keptKey("settings", FOLDER), { commitAfterReview: true, pushAfterCommit: false });
    r.service.runChanged(ended("r1"));
    await settle();
    assert.deepEqual(r.started.map((x) => x.args), [BEFORE_COMMIT], "only the steps before the commit run now");
    assert.ok(r.kept.get(afterRunKey("waiting", FOLDER)));
    r.service.gitStepEnded(FOLDER, "failed", "hook said no");
    await settle();
    assert.equal(r.started.length, 1);
    assert.deepEqual(readLastRun(r.kept.get(afterRunKey("last", FOLDER)))?.lines, ["hook said no"]);
    assert.equal(readLastRun(r.kept.get(afterRunKey("last", FOLDER)))?.outcome, "git_failed");
  });

  it("runs after a Git step that committed or had nothing to commit, and never for a project that was not waiting", async () => {
    const r = rig([step()]);
    r.service.gitStepEnded(FOLDER, "ok");
    await settle();
    assert.equal(r.started.length, 0, "no translation run was waiting");
    r.kept.set(keptKey("settings", FOLDER), { commitAfterReview: true, pushAfterCommit: false });
    r.service.runChanged(ended("r1"));
    await settle();
    r.service.gitStepEnded(FOLDER, "nothing");
    await settle();
    assert.deepEqual(r.started.map((x) => x.args), [BEFORE_COMMIT, AFTER]);
    assert.equal(r.kept.get(afterRunKey("waiting", FOLDER)), undefined);
  });

  // Fix: the project's cleanup could only run after the Git step, so its commit check refused the commit first.
  it("holds the commit until the steps before it have run, also when other work puts them off", async () => {
    const r = rig([step()]);
    r.kept.set(keptKey("settings", FOLDER), { commitAfterReview: true, pushAfterCommit: false });
    r.host.next.push({ ok: false, code: null, reason: "busy", json: null });
    r.service.runChanged(ended("r1"));
    assert.equal(r.service.preparing(FOLDER), true, "held at once, before anything is awaited");
    await settle();
    assert.equal(r.service.preparing(FOLDER), true, "Setup was taken: still owed");
    assert.deepEqual(r.prepared, []);
    r.service.startPutOff();
    await settle();
    assert.equal(r.service.preparing(FOLDER), false);
    assert.deepEqual(r.prepared, [null]);
    assert.deepEqual(r.started.map((x) => x.args), [BEFORE_COMMIT, BEFORE_COMMIT]);
  });

  it("a failed step before the commit reports its words and stops the steps after it", async () => {
    const r = rig([step()], { ok: false, code: 1, json: { schema: "after-run-result.v1", project: "my_app", refused: [], skipped: [],
      runs: [{ name: "Clean", status: "failed", exit_code: 1, result: "Failed", started: "s", finished: "f", seconds: 1, log: "c.log" }] } });
    r.kept.set(keptKey("settings", FOLDER), { commitAfterReview: true, pushAfterCommit: false });
    r.service.runChanged(ended("r1"));
    await settle();
    assert.deepEqual(r.prepared, ["Clean: Failed"]);
    assert.equal(r.service.preparing(FOLDER), false);
    assert.equal(r.kept.get(afterRunKey("waiting", FOLDER)), undefined, "nothing waits to run after a commit");
    assert.equal(readLastRun(r.kept.get(afterRunKey("last", FOLDER)))?.outcome, "failed");
  });

  // Finish review: a read-only run of Translate or Review (reading a backup) must not start the project's steps.
  it("ignores a run that wrote no translation file", async () => {
    const r = rig([step()]);
    r.service.runChanged(ended("r1", { tab: "review" as never, writesTranslations: undefined }));
    await settle();
    assert.equal(r.started.length, 0);
  });

  // Finish review: Finish's Commit or turning the automatic commit off settles the Git step without the
  // automatic commit; the waiting steps were never released before.
  it("a check after the Git step was settled by hand releases the waiting steps; a waiting or refused commit does not", async () => {
    const r = rig([step()]);
    r.kept.set(keptKey("settings", FOLDER), { commitAfterReview: true, pushAfterCommit: false });
    r.kept.set(keptKey("pending", FOLDER), { endedAt: "2026-12-04T14:59:00Z" });
    r.service.runChanged(ended("r1"));
    await settle();
    // The run before the commit is not what is counted here.
    r.started.length = 0;
    const check = { kind: "git", at: "x", ok: true, data: null, lastGood: null } as unknown as CheckResult;
    r.service.checkDone(check);
    await settle();
    assert.equal(r.started.length, 0, "the automatic commit still waits");
    r.kept.set(keptKey("pending", FOLDER), { endedAt: "2026-12-04T14:59:00Z", failed: { message: "no", at: "x" } });
    r.service.checkDone(check);
    await settle();
    assert.equal(r.started.length, 0, "a refused commit holds the steps");
    r.kept.set(keptKey("pending", FOLDER), undefined);
    r.service.checkDone(check);
    await settle();
    assert.equal(r.started.length, 1);
    assert.equal(r.kept.get(afterRunKey("waiting", FOLDER)), undefined);
  });

  it("reads a failed step, a refusal and a start refused by the run service", () => {
    const now = new Date("2026-12-04T15:00:00Z");
    const failed = lastOf({ ok: false, code: 1, reason: "exit", log: "l", summary: "x", json: { schema: "after-run-result.v1", project: "p",
      refused: [], skipped: [{ name: "B", reason_key: "after_run.skipped.after_failure", reason: "An earlier step failed." }],
      runs: [{ name: "A", status: "failed", exit_code: 2, result: "lock held", started: "s", finished: "f", seconds: 1, log: "a.log" }] } }, now);
    assert.equal(failed.outcome, "failed");
    assert.deepEqual(failed.lines, ["B: An earlier step failed."]);
    const refused = lastOf({ ok: false, code: 1, reason: "exit", log: null, summary: "", json: { schema: "after-run-result.v1", project: "p",
      refused: [{ reason_key: "after_run.refused.agent", reason: "An assistant session cannot run steps." }], skipped: [], runs: [] } }, now);
    assert.equal(refused.outcome, "refused");
    const busy = lastOf({ ok: false, code: null, reason: "busy", log: null, summary: "Another run is under way.", json: null }, now);
    assert.deepEqual([busy.outcome, busy.lines], ["not_started", ["Another run is under way."]]);
  });
});

describe("after-run steps: the check and the click signal", () => {
  it("accepts only after-run-steps.v1 as the list", () => {
    assert.equal(parseSteps({ schema: "after-run-steps.v1", steps: [] }, "").schema, "after-run-steps.v1");
    assert.throws(() => parseSteps({ schema: "other" }, ""));
    assert.throws(() => parseSteps(null, ""));
  });

  it("gives the click signal to allow, Run Now and turning the automatic run on; never to run-auto or turning it off", () => {
    assert.equal(asksTypedYes(["after_run", FOLDER, "enable", "Upload", "--json"]), true);
    assert.equal(asksTypedYes(["after_run", FOLDER, "run", "Upload", "--confirm-irreversible", "--json"]), true);
    assert.equal(asksTypedYes(["after_run", FOLDER, "auto", "Upload", "on", "--json"]), true);
    assert.equal(asksTypedYes(["after_run", FOLDER, "auto", "Upload", "off", "--json"]), false);
    assert.equal(asksTypedYes(["after_run", FOLDER, "run-auto", "--json"]), false);
    assert.equal(asksTypedYes(["after_run", FOLDER, "list", "--json"]), false);
    // Fix: Use This Python is the owner's act too; without the signal the tool refused it as not confirmed.
    assert.equal(asksTypedYes(["after_run", FOLDER, "python", "Check", "C:\\Python312\\python.exe", "--json"]), true);
  });

  it("a clicked Allow Step or Run Now drops the agent markers VS Code inherited, as Allow Changes does; nothing else", () => {
    const base = { CLAUDECODE: "1", CLAUDE_CODE_ENTRYPOINT: "cli", CLAUDE_CODE_TMPDIR: "D:\\t", PATH: "p" };
    for (const args of [["after_run", FOLDER, "enable", "Upload", "--json"], ["after_run", FOLDER, "run", "Upload", "--json"],
      ["after_run", FOLDER, "auto", "Upload", "on", "--json"], ["after_run", FOLDER, "python", "Upload", "C:\\py.exe", "--json"]]) {
      assert.equal(afterRunClickAct(args), true, args[2]);
      const env = childEnvFor(base, false, true, args);
      assert.deepEqual([env.CLAUDECODE, env.CLAUDE_CODE_ENTRYPOINT, env.CLAUDE_CODE_TMPDIR], [undefined, undefined, "D:\\t"], args[2]);
      assert.equal(env.SAROPA_TRANSLATE_CLICK, "confirmed", args[2]);
    }
    // Policy (pageGate OwnerSignal): a clicked act or the opt-in run-auto carries an owner signal and drops every marker;
    // an unclicked Run Now with no signal keeps them. Each case passes its own explicit `base` (never process.env, so an
    // ambient agent session cannot change the result); the user-config name stays either way.
    const cases: [boolean, string[], "none" | "opt-in" | "click", boolean][] = [
      [false, ["after_run", FOLDER, "run", "Upload", "--json"], "none", false],
      [false, ["after_run", FOLDER, "run-auto", "--json"], "opt-in", true],
      [true, ["after_run", FOLDER, "auto", "Upload", "off", "--json"], "none", true],
    ];
    for (const [clicked, args, signal, dropped] of cases) {
      const env = childEnvFor({ ...base, CLAUDE_AGENT_SDK_VERSION: "9" }, false, clicked, args, signal);
      assert.deepEqual([env.CLAUDECODE, env.CLAUDE_AGENT_SDK_VERSION, env.CLAUDE_CODE_TMPDIR],
        dropped ? [undefined, undefined, "D:\\t"] : ["1", "9", "D:\\t"], args[2]);
    }
    // The click signal is still withheld where it is not a click act.
    assert.equal(afterRunClickAct(["after_run", FOLDER, "run-auto", "--when", "before", "--json"]), false);
    assert.equal(childEnvFor(base, false, true, ["after_run", FOLDER, "run-auto", "--json"]).SAROPA_TRANSLATE_CLICK, undefined);
  });
});
