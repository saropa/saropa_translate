/* "Cancel This Job" (status menu): which job is offered, and what a late click does. Fakes only. */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { describe, it } from "node:test";

import { BridgeAnswer } from "../../src/bridge";
import { cancelStuckJob, CANNOT_START, failureOutcome, FINAL_JOB_STATES, stuckJob } from "../../src/services/cancelStuck";
import { AGENT_REFUSAL_HELPER, AGENT_REFUSAL_TERMINAL, isAgentRefusal } from "../../src/pageGate";
import { catalogReasons, statusModel } from "../../src/statusBar";
import { Action, HubError, JobRow, StatusDoc } from "../../src/types";
import { REPO, t } from "./helpers";

/** One job row. */
function job(job_id: string, state = "queued"): JobRow {
  return { job_id, project: "app_" + job_id, locales: ["de", "fr"], state, done: 0, failed: 0, total: 4 };
}

/** A status whose helper waits on job *waited*, ending the way *ends* says. */
function doc(ends: string | null, waited = "a", jobs: JobRow[] = [job("a"), job("b")]): StatusDoc {
  return { schema: "jobs.v1", generated_at: "2026-12-03T12:00:00Z", jobs, alerts: [],
    daemon: { state: "waiting", reason: "expired", reason_params: {}, current: null, model: null, vram_bytes: null,
      last_error: null, wait: ends === null ? null : { ends, reason: "expired", job_id: waited } } };
}

/** Click on the entry offered for *jobId* when the status then reads *now*; records what was sent. */
async function click(jobId: string, now: StatusDoc | Error, answer: BridgeAnswer | null = { type: "answer", id: 0, ok: true },
  picked = true) {
  const sent: Action[] = [];
  const outcome = await cancelStuckJob(job(jobId), { t, choose: async () => picked,
    status: async () => { if (now instanceof Error) { throw now; } return now; },
    act: async (action) => { sent.push(action); return answer; } });
  return { outcome, sent };
}

describe("which job the status menu offers to cancel", () => {
  it("offers the waited job only when it cannot start", () => {
    for (const ends of CANNOT_START) {
      assert.equal(stuckJob(doc(ends, "b"))?.job_id, "b", ends);
    }
    for (const ends of ["self", "self_or_run_now", "set_up_engine", "fix_reading", "memory_long", "git_lock", "later", null]) {
      assert.equal(stuckJob(doc(ends)), null, String(ends));
    }
    assert.equal(stuckJob(null), null);
    // An older helper writes no wait at all.
    const old = doc("cancel_job");
    delete old.daemon.wait;
    assert.equal(stuckJob(old), null);
  });

  it("offers nothing for a job that is gone or ended, or while the helper is not waiting", () => {
    assert.equal(stuckJob(doc("cancel_job", "zz")), null);
    for (const state of FINAL_JOB_STATES) {
      assert.equal(stuckJob(doc("cancel_job", "a", [job("a", state)])), null, state);
    }
    const idle = doc("cancel_job");
    idle.daemon.state = "idle";
    assert.equal(stuckJob(idle), null);
  });

  // The helper's own codes, so a renamed one cannot silently remove the entry.
  it("names only ways of ending that the helper can send", () => {
    const status = fs.readFileSync(path.join(REPO, "scripts", ".shared", "daemon", "status.py"), "utf8");
    const sent = [...status.matchAll(/^ENDS_[A-Z_]+ = "([a-z_]+)"/gm)].map((m) => m[1]);
    for (const ends of CANNOT_START) {
      assert.ok(sent.includes(ends), ends);
    }
  });
});

describe("a click on Cancel This Job", () => {
  it("cancels exactly the offered job and says so", async () => {
    const { outcome, sent } = await click("b", doc("cancel_job", "b"));
    assert.deepEqual(sent, [{ kind: "jobs.cancel_stuck", job_id: "b" }]);
    assert.deepEqual(outcome, { severity: "info", text: "Canceled the job app_b (de, fr)." });
  });

  it("cancels nothing when the pick is left", async () => {
    const { outcome, sent } = await click("b", doc("cancel_job", "b"), null, false);
    assert.deepEqual(sent, []);
    assert.equal(outcome.text, "Cancelled; nothing changed.");
  });

  it("cancels nothing when the job ended or left the list", async () => {
    for (const now of [doc("cancel_job", "b", [job("b")]), doc("cancel_job", "a", [job("a", "stopped")])]) {
      const { outcome, sent } = await click("a", now);
      assert.deepEqual(sent, []);
      assert.equal(outcome.text, "That job has already ended. Nothing changed.");
    }
  });

  it("cancels nothing when the helper now waits on another job, or that job can start again", async () => {
    for (const now of [doc("cancel_job", "b"), doc("self", "a"), doc(null)]) {
      const { outcome, sent } = await click("a", now);
      assert.deepEqual(sent, []);
      assert.equal(outcome.text, "The helper no longer says that job cannot start. Nothing changed.");
    }
  });

  // An unanswered read is also what a busy helper's timeout looks like, so it is not called stopped.
  it("says when no helper answers the read, and when there is none to send to", async () => {
    const before = await click("a", new HubError("no answer", "offline"));
    assert.deepEqual(before.sent, []);
    assert.deepEqual(before.outcome, { severity: "warning", text: "The background helper did not answer. Nothing changed." });
    assert.equal((await click("a", doc("cancel_job"), null)).outcome.text,
      "The background helper is not running. Nothing changed.");
  });

  it("does not call a helper that answered badly stopped", async () => {
    const { outcome, sent } = await click("a", new HubError("403", "token"));
    assert.deepEqual(sent, []);
    assert.equal(outcome.text, "The background helper's status could not be read. Nothing changed.");
  });

  it("does not claim a result when the send got no answer, and never shows an empty refusal", async () => {
    const failed = (code: string): BridgeAnswer => ({ type: "answer", id: 0, ok: false,
      error: { message: "m", code, problems: [], status: 0 } });
    const lost = (await click("a", doc("cancel_job"), failed("offline"))).outcome;
    assert.equal(lost.text, "The background helper did not answer, so it is not known whether the job changed.");
    // The step is a button, not an instruction in the words.
    assert.deepEqual(lost.fix, { label: "Check Again", command: "saropaTranslate.refreshScreen" });
    assert.equal((await click("a", doc("cancel_job"), failed("refused"))).outcome.text, "The background helper refused this: refused.");
  });

  // Right after a cancel the helper's last poll can still name the ended job.
  it("shows no warning for a wait on a job that has ended", () => {
    const model = statusModel(doc("cancel_job", "a", [job("a", "stopped")]), null, t, catalogReasons([{}]));
    assert.equal(model.state, "idle");
  });

  // The helper's last poll names the canceled job while another waits its turn.
  it("does not say there is nothing to translate while another job is still queued", () => {
    const model = statusModel(doc("cancel_job", "a", [job("a", "stopped"), job("b", "queued")]), null, t, catalogReasons([{}]));
    assert.deepEqual([model.state, model.quiet, model.alert], ["waiting", true, null]);
    assert.doesNotMatch(model.tooltip, /Nothing to translate/);
  });

  // A helper from before the conditional cancel: nothing is canceled, and no plain cancel is sent instead.
  it("cancels nothing on a helper that does not know the conditional cancel", async () => {
    const old: BridgeAnswer = { type: "answer", id: 0, ok: false,
      error: { message: "http-400", code: "invalid", problems: ["kind: unknown action 'jobs.cancel_stuck'"], status: 400 } };
    const { outcome, sent } = await click("a", doc("cancel_job"), old);
    assert.deepEqual(sent.map((a) => a.kind), ["jobs.cancel_stuck"]);
    assert.equal(outcome.text, "This helper is older and cannot cancel safely. Nothing changed. Use Cancel a job.");
  });

  // Every job control words a failure through this, so none prints an empty "Refused:".
  it("never words a refusal without a reason", () => {
    const empty = (code: string, message: string): BridgeAnswer => ({ type: "answer", id: 0, ok: false,
      error: { message, code, problems: [], status: 0 } });
    assert.equal(failureOutcome(empty("", "boom"), t).text, "The background helper refused this: boom.");
    assert.equal(failureOutcome(empty("", ""), t).text, "The background helper refused this and gave no reason.");
    assert.equal(failureOutcome(null, t).text, "The background helper refused this and gave no reason.");
    assert.equal(failureOutcome(null, t).fix?.label, "Check Again");
  });

  // Owner bug: the agent-session refusal was wrapped as "refused this: <sentence>." (two periods), named an
  // environment variable and told the person to refresh status with no button.
  it("shows the agent-session refusal as its own sentence, once-ended, with Restart Background Helper", () => {
    const agent: BridgeAnswer = { type: "answer", id: 0, ok: false,
      error: { message: "x", code: "refused", problems: [AGENT_REFUSAL_HELPER], status: 409 } };
    const out = failureOutcome(agent, t);
    assert.equal(out.text, AGENT_REFUSAL_HELPER);
    assert.ok(!out.text.endsWith(".."));
    assert.doesNotMatch(out.text, /CLAUDE|Refresh status|try again/i);
    assert.deepEqual(out.fix, { label: "Restart Background Helper", command: "saropaTranslate.restartHelper" });
    // The terminal wording is recognized the same way.
    assert.equal(isAgentRefusal(AGENT_REFUSAL_TERMINAL), true);
    // The twin of schema.agent_refusal: the exact sentences the Python test pins.
    assert.equal(AGENT_REFUSAL_HELPER, "The background helper cannot run this job: it was started from an AI agent session, which may not run translation. Press Stop Background Helper in This PC > Background Helper, then start the job again.");
    assert.equal(AGENT_REFUSAL_TERMINAL, "The job was not queued: it came from an AI agent session, which may not queue translation. Queue it from VS Code or from your own terminal instead.");
  });

  // A helper sentence that already ends in a period never gets a second one from the wrapper.
  it("drops the helper's own closing period before the wrapper adds its own", () => {
    const refused: BridgeAnswer = { type: "answer", id: 0, ok: false,
      error: { message: "x", code: "refused", problems: ["job a is not paused."], status: 409 } };
    assert.equal(failureOutcome(refused, t).text, "The background helper refused this: job a is not paused.");
  });

  it("shows the helper's refusal", async () => {
    const refused: BridgeAnswer = { type: "answer", id: 0, ok: false,
      error: { message: "x", code: "refused", problems: ["job a has ended"], status: 409 } };
    assert.deepEqual((await click("a", doc("cancel_job"), refused)).outcome,
      { severity: "error", text: "The background helper refused this: job a has ended.", fix: { label: "Check Again", command: "saropaTranslate.refreshScreen" } });
  });
});
