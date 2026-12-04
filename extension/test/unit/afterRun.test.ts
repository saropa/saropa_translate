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
import { asksTypedYes } from "../../src/pageGate";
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
function rig(steps: AfterRunStep[], answer: Partial<RunOutcome> = {}) {
  const kept = store();
  const started: RunRequest[] = [];
  const data: AfterRunData = { list: { schema: "after-run-steps.v1", project: "my_app", error: null, approved: true, log_folder: "L",
    steps, applied: false, refused: [] }, presets: [] };
  const service = new AfterRunAuto({
    t, kept, folder: () => FOLDER,
    check: <T>(kind: CheckKind) => (kind === "after_run" ? { kind, at: "x", ok: true, data: data as T, lastGood: null } as CheckResult<T> : null),
    start: async (request) => {
      started.push(request);
      return { ok: true, code: 0, reason: "exit", log: "run.log", summary: "Finished.",
        json: { schema: "after-run-result.v1", project: "my_app", refused: [], skipped: [],
          runs: [{ name: "Upload", status: "done", exit_code: 0, result: "Done", started: "s", finished: "f", seconds: 1, log: "u.log" }] },
        ...answer } as RunOutcome;
    },
    requestCheck: () => undefined, now: () => new Date("2026-12-04T15:00:00Z"), log: () => undefined, changed: () => undefined,
  });
  return { kept, started, service };
}

/** A translation run that ended. */
function ended(id: string, over: Partial<RunState> = {}): RunState {
  return { id, tab: "translate", label: "Translating", phase: "done", startedAt: "s", endedAt: "2026-12-04T14:59:00Z", ...over } as RunState;
}

/** Let the fire-and-forget run settle. */
const settle = () => new Promise((r) => setImmediate(r));

describe("after-run steps: the automatic runner", () => {
  it("does nothing when no step is set to run by itself, or for a run that is not a finished translation", async () => {
    const off = rig([step({ auto: false })]);
    off.service.runChanged(ended("r1"));
    const on = rig([step()]);
    on.service.runChanged(ended("r2", { phase: "failed" }));
    on.service.runChanged(ended("r3", { tab: "overview" as never }));
    await settle();
    assert.equal(off.started.length + on.started.length, 0);
  });

  it("with the automatic commit off, runs run-auto at once without a click, once per run, and keeps the outcome", async () => {
    const r = rig([step()]);
    r.service.runChanged(ended("r1"));
    r.service.runChanged(ended("r1"));
    await settle();
    assert.equal(r.started.length, 1);
    assert.deepEqual(r.started[0].args, ["after_run", FOLDER, "run-auto", "--json"]);
    assert.equal(r.started[0].click, false);
    assert.ok(!r.started[0].ownerGo);
    assert.equal(r.started[0].tab, "languages");
    assert.equal(readLastRun(r.kept.get(afterRunKey("last", FOLDER)))?.outcome, "done");
  });

  it("with the automatic commit on, waits for the Git step; a failed Git step stops the steps", async () => {
    const r = rig([step()]);
    r.kept.set(keptKey("settings", FOLDER), { commitAfterReview: true, pushAfterCommit: false });
    r.service.runChanged(ended("r1"));
    await settle();
    assert.equal(r.started.length, 0);
    assert.ok(r.kept.get(afterRunKey("waiting", FOLDER)));
    r.service.gitStepEnded(FOLDER, "failed", "hook said no");
    await settle();
    assert.equal(r.started.length, 0);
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
    r.service.gitStepEnded(FOLDER, "nothing");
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
  });
});
