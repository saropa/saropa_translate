/*
 * "Translate when the PC is idle" (src/services/idleRuns.ts) over a fake helper and a fake API: no helper
 * is started and no job is queued.
 *
 * Pinned: off does nothing and reads neutral; on starts the helper once when none answers; a running helper
 * is asked for idle jobs once, then again only after REQUEUE_MS; every reason that stops idle runs reads
 * "blocked" (never "ready"); Check Again starts again and asks again; turning off stops only a helper this
 * service started; while off, open idle jobs are canceled (before the helper is stopped) and a refused cancel
 * is not asked again; a start or an answer that lands after the switch went off is undone or dropped.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { HelperControl, HelperOutcome } from "../../src/services/helper";
import { TIMEOUT_PROBLEM } from "../../src/daemonClient";
import { ANSWER_LIMIT_MS, IDLE_BUSY, IdleRuns, QUEUE_IDLE, REQUEUE_MS, cancelJob, openIdleJobIds, parseAnswer, waitingIdleJobs } from "../../src/services/idleRuns";
import { Action, HubError, IdleCheck, JobRow, StatusDoc } from "../../src/types";
import { FIXTURES } from "./helpers";

/** A fake helper starter that records its calls. */
class FakeHelper implements HelperControl {
  starts = 0;
  stops = 0;
  running = false;
  constructor(private readonly outcome: HelperOutcome = { ok: true, why: "" }) {}
  async start(): Promise<HelperOutcome> {
    this.starts += 1;
    this.running = this.outcome.ok;
    return this.outcome;
  }
  async stop(): Promise<HelperOutcome> {
    this.stops += 1;
    this.running = false;
    return { ok: true, why: "" };
  }
  owned(): boolean {
    return this.running;
  }
}

/** A jobs.v1 document with the given rows. */
function doc(jobs: Partial<JobRow>[] = []): StatusDoc {
  return { schema: "jobs.v1", generated_at: "", alerts: [],
    daemon: { state: "idle", reason: null, reason_params: {}, current: null, model: null, vram_bytes: null, last_error: null },
    jobs: jobs.map((j) => ({ job_id: "j", project: "p", locales: ["fr"], state: "queued", done: 0, failed: 0, total: 0, ...j })) };
}

/**
 * A service with a switch, a fake helper, a fake clock and a scripted API answer. `cancel` answers
 * jobs.cancel (default: accepted); every other action gets `answer`. `events` records the order of
 * cancels and helper stops.
 */
function rig(opts: { on?: boolean; helper?: FakeHelper; answer?: () => unknown; cancel?: (id: string) => unknown;
                     mayCancel?: boolean } = {}) {
  const state = { on: opts.on ?? true, now: 0, sent: [] as Action[], polls: 0, events: [] as string[] };
  const helper = opts.helper ?? new FakeHelper();
  const stop = helper.stop.bind(helper);
  helper.stop = async () => { state.events.push("stop"); return stop(); };
  const service = new IdleRuns({
    enabled: () => state.on, helper, now: () => state.now, poll: () => { state.polls += 1; },
    mayCancel: () => opts.mayCancel ?? true,
    act: async (action) => {
      state.sent.push(action);
      if (action.kind === "jobs.cancel") {
        state.events.push(`cancel ${String(action.job_id)}`);
        return (opts.cancel ?? (() => ({})))(String(action.job_id));
      }
      return (opts.answer ?? (() => ({ queued: [{ project: "p" }], skipped: [] })))();
    },
  });
  return { state, helper, service };
}

/** Cancels sent so far, by job id. */
const cancels = (sent: Action[]) => sent.filter((a) => a.kind === "jobs.cancel").map((a) => a.job_id);

describe("IdleRuns", () => {
  it("off: starts nothing, asks nothing and reads neutral", async () => {
    const r = rig({ on: false });
    await r.service.tick(null);
    assert.equal(r.helper.starts, 0);
    assert.deepEqual(r.state.sent, []);
    assert.equal(r.service.view().phase, "off");
  });

  it("on with no helper: starts it once, and reads starting while this window's helper comes up", async () => {
    const r = rig();
    await r.service.tick(null);
    await r.service.tick(null);
    assert.equal(r.helper.starts, 1);
    assert.equal(r.service.view().phase, "starting");
  });

  it("a helper that does not start is blocked with the starter's reason, never ready", async () => {
    const r = rig({ helper: new FakeHelper({ ok: false, why: "not_started" }) });
    await r.service.tick(null);
    assert.deepEqual([r.service.view().phase, r.service.view().why], ["blocked", "not_started"]);
  });

  it("a helper that went away after starting is blocked as down", async () => {
    const r = rig();
    await r.service.tick(null);
    r.helper.running = false;
    await r.service.tick(null);
    assert.deepEqual([r.service.view().phase, r.service.view().why], ["blocked", "helper_down"]);
  });

  it("a helper that never answers reads failed after the limit, and the fix restarts it", async () => {
    const r = rig();
    await r.service.tick(null);
    r.state.now = ANSWER_LIMIT_MS - 1;
    await r.service.tick(null);
    assert.equal(r.service.view().phase, "starting");
    r.state.now = ANSWER_LIMIT_MS;
    await r.service.tick(null);
    assert.deepEqual([r.service.view().phase, r.service.view().why], ["blocked", "no_answer"]);
    await r.service.retry();
    assert.deepEqual([r.helper.stops, r.helper.starts], [1, 2], "the silent helper is stopped and a fresh one started");
    assert.equal(r.service.view().phase, "starting", "the fresh try gets the full wait");
    await r.service.tick(doc());
    assert.equal(r.service.view().phase, "ready");
  });

  it("a request still unanswered keeps reading starting while the helper answers polls, and Check Again asks anew", async () => {
    let calls = 0;
    // The first ask hangs for good; later ones answer.
    const r = rig({ answer: () => (calls++ === 0 ? new Promise(() => undefined) : { queued: [{ project: "p" }], skipped: [] }) });
    void r.service.tick(doc());
    r.state.now = 10 * ANSWER_LIMIT_MS;
    await r.service.tick(doc());
    assert.deepEqual([r.service.view().phase, r.service.view().why], ["starting", ""]);
    await r.service.retry();
    await r.service.tick(doc());
    assert.equal(r.service.view().phase, "ready");
  });

  it("a request that times out waits REQUEUE_MS before asking again, and the helper does not read as gone", async () => {
    const r = rig({ answer: () => { throw new HubError("offline", "offline", [TIMEOUT_PROBLEM]); } });
    await r.service.tick(doc());
    assert.equal(r.service.view().phase, "starting");
    r.state.now = REQUEUE_MS - 1;
    await r.service.tick(doc());
    assert.equal(r.state.sent.length, 1);
    assert.deepEqual([r.service.view().phase, r.service.view().why], ["starting", ""]);
    r.state.now = REQUEUE_MS;
    await r.service.tick(doc());
    assert.equal(r.state.sent.length, 2);
  });

  /** A status with the helper's account of its checks. */
  const checking = (over: Partial<IdleCheck> = {}): StatusDoc =>
    ({ ...doc(), idle_check: { instance: "h1", running: false, finished: 0, result: null, refused: null, ...over } });
  const timesOut = () => { throw new HubError("offline", "offline", [TIMEOUT_PROBLEM]); };

  it("a check slower than the request ends in its answer from the status, even when it queued nothing", async () => {
    const r = rig({ answer: timesOut });
    await r.service.tick(checking());
    // Far past every limit, the check still runs: starting, never failed, and not asked again.
    for (const now of [ANSWER_LIMIT_MS, 20 * ANSWER_LIMIT_MS, 2 * REQUEUE_MS]) {
      r.state.now = now;
      await r.service.tick(checking({ running: true }));
      assert.deepEqual([r.service.view().phase, r.service.view().why], ["starting", ""]);
    }
    await r.service.tick(checking({ finished: 1, result: { queued: [], skipped: [{ project: "p", why: "nothing_missing" }] } }));
    assert.deepEqual([r.service.view().phase, r.service.view().skipped.length], ["ready", 1]);
    assert.equal(r.state.sent.length, 1);
  });

  it("an awaited check that ends with no result reads refused", async () => {
    const r = rig({ answer: timesOut });
    await r.service.tick(checking());
    await r.service.tick(checking({ finished: 1 }));
    assert.deepEqual([r.service.view().phase, r.service.view().why], ["blocked", "refused"]);
  });

  it("another window's check answers this window too, without asking", async () => {
    const r = rig();
    await r.service.tick(checking({ running: true }));
    await r.service.tick(checking({ finished: 1, result: { queued: [{ project: "p" }], skipped: [] } }));
    assert.equal(r.service.view().phase, "ready");
    assert.deepEqual(r.state.sent, []);
  });

  it("a replacement helper is asked at once, whatever the back-off", async () => {
    const r = rig();
    await r.service.tick(checking());
    await r.service.tick(checking({ instance: "h2" }));
    assert.equal(r.state.sent.length, 2);
  });

  it("one status poll that times out does not cancel the back-off", async () => {
    let quiet = false;
    const sent: Action[] = [];
    const service = new IdleRuns({ enabled: () => true, helper: new FakeHelper(), now: () => 0, silent: () => quiet,
      act: async (a) => { sent.push(a); return { queued: [], skipped: [] }; } });
    await service.tick(doc());
    quiet = true;
    await service.tick(null);
    quiet = false;
    await service.tick(doc());
    assert.equal(sent.length, 1);
    // A helper that is really gone is asked again when one answers.
    await service.tick(null);
    await service.tick(doc());
    assert.equal(sent.length, 2);
  });

  it("polls unanswered during a check leave the last status standing, however long", async () => {
    let now = 0;
    let busy = false;
    const service = new IdleRuns({ enabled: () => true, helper: new FakeHelper(), now: () => now, silent: () => busy,
      busy: () => busy, act: async () => ({ queued: [{ project: "p" }], skipped: [] }) });
    await service.tick(doc());
    busy = true;
    for (now of [0, 5 * ANSWER_LIMIT_MS]) {
      await service.tick(null);
      assert.equal(service.view().phase, "ready");
    }
  });

  it("a start that lost the lock to another helper reads starting, not stopped", async () => {
    const helper = new FakeHelper();
    const lost: HelperControl = Object.assign(helper, { lostLock: () => !helper.running && helper.starts > 0 });
    const service = new IdleRuns({ enabled: () => true, helper: lost, now: () => 0, act: async () => ({}) });
    await service.tick(null);
    // The process ends after the settle time because the winner holds the lock; the winner is still coming up.
    helper.running = false;
    await service.tick(null);
    assert.deepEqual([service.view().phase, service.view().why], ["starting", ""]);
  });

  it("'already checking' is no error: starting until an answer comes, asked again at the next poll", async () => {
    let busy = true;
    const r = rig({ answer: () => {
      if (busy) { throw new HubError("http-409", "refused", [IDLE_BUSY]); }
      return { queued: [{ project: "p" }], skipped: [] };
    } });
    // Longer than the answer limit: a helper that says it is busy has answered.
    for (const now of [0, ANSWER_LIMIT_MS, 2 * ANSWER_LIMIT_MS]) {
      r.state.now = now;
      await r.service.tick(doc());
      assert.deepEqual([r.service.view().phase, r.service.view().why, r.service.view().problems], ["starting", "", []]);
    }
    assert.equal(r.state.sent.length, 3);
    busy = false;
    await r.service.tick(doc());
    assert.equal(r.service.view().phase, "ready");
  });

  it("'already checking' keeps a ready state ready and waits REQUEUE_MS", async () => {
    let busy = false;
    const r = rig({ answer: () => {
      if (busy) { throw new HubError("http-409", "refused", [IDLE_BUSY]); }
      return { queued: [{ project: "p" }], skipped: [] };
    } });
    await r.service.tick(doc());
    busy = true;
    r.state.now = REQUEUE_MS;
    await r.service.tick(doc());
    await r.service.tick(doc());
    assert.equal(r.service.view().phase, "ready");
    assert.equal(r.state.sent.length, 2);
  });

  it("the busy words match the helper's", () => {
    const python = fs.readFileSync(path.join(FIXTURES, "..", "..", "..", "scripts", ".shared", "daemon", "hub_backend.py"), "utf8");
    const parts = /^IDLE_BUSY = \(([\s\S]*?)\)$/m.exec(python);
    assert.ok(parts, "IDLE_BUSY not found in hub_backend.py");
    assert.equal([...parts[1].matchAll(/"([^"]*)"/g)].map((m) => m[1]).join(""), IDLE_BUSY);
  });

  it("the idle switch is a user setting, so no workspace can make windows disagree", () => {
    const manifest = JSON.parse(fs.readFileSync(path.join(FIXTURES, "..", "..", "package.json"), "utf8"));
    assert.equal(manifest.contributes.configuration.properties["saropaTranslate.run.backgroundWhenIdle"].scope, "application");
  });

  it("a running helper is asked once, then again only after REQUEUE_MS", async () => {
    const r = rig();
    await r.service.tick(doc());
    await r.service.tick(doc());
    assert.deepEqual(r.state.sent, [QUEUE_IDLE]);
    r.state.now = REQUEUE_MS;
    await r.service.tick(doc());
    assert.equal(r.state.sent.length, 2);
    assert.equal(r.helper.starts, 0, "a helper that already answers is not started again");
  });

  it("ready counts the idle jobs still to run", async () => {
    const r = rig();
    await r.service.tick(doc([{ window: "idle" }, { window: "idle", state: "done" }, { window: "now" }]));
    assert.deepEqual([r.service.view().phase, r.service.view().waiting], ["ready", 1]);
  });

  it("no project can take a job: blocked with each project's reason", async () => {
    const r = rig({ answer: () => ({ queued: [], skipped: [{ project: "a", why: "not_included" }, { project: "b", why: "changes_not_allowed" }] }) });
    await r.service.tick(doc());
    const view = r.service.view();
    assert.deepEqual([view.phase, view.why], ["blocked", "no_projects"]);
    assert.deepEqual(view.skipped.map((s) => s.why), ["not_included", "changes_not_allowed"]);
  });

  it("nothing missing anywhere is ready, not blocked", async () => {
    const r = rig({ answer: () => ({ queued: [], skipped: [{ project: "a", why: "nothing_missing" }] }) });
    await r.service.tick(doc());
    assert.equal(r.service.view().phase, "ready");
  });

  it("an older helper that does not know the action is blocked as old; a refusal keeps the helper's words", async () => {
    const old = rig({ answer: () => { throw new HubError("http-400", "invalid", ["kind: unknown action 'jobs.queue_idle'"]); } });
    await old.service.tick(doc());
    assert.equal(old.service.view().why, "old_helper");
    const refused = rig({ answer: () => { throw new HubError("http-409", "refused", ["owner: agent variables"]); } });
    await refused.service.tick(doc());
    assert.deepEqual([refused.service.view().why, refused.service.view().problems], ["refused", ["owner: agent variables"]]);
  });

  it("a refusal names the request, and its fix restarts a helper this window started", async () => {
    let refuse = true;
    const r = rig({ answer: () => {
      if (refuse) { throw new HubError("http-400", "invalid", ["bad"], 400, "POST x (jobs.queue_idle)"); }
      return { queued: [{ project: "p" }], skipped: [] };
    } });
    await r.service.tick(null);
    await r.service.tick(doc());
    const view = r.service.view();
    assert.deepEqual([view.why, view.request, view.owned], ["refused", "POST x (jobs.queue_idle)", true]);
    refuse = false;
    await r.service.retry();
    assert.deepEqual([r.helper.stops, r.helper.starts], [1, 2]);
    await r.service.tick(doc());
    assert.equal(r.service.view().phase, "ready");
  });

  it("a refusal goes away with the helper that gave it, so the next helper is asked at once", async () => {
    let refuse = true;
    const r = rig({ answer: () => {
      if (refuse) { throw new HubError("http-409", "refused", ["no"]); }
      return { queued: [{ project: "p" }], skipped: [] };
    } });
    await r.service.tick(doc());
    refuse = false;
    // The helper started elsewhere is stopped there; this window starts one, which answers.
    await r.service.tick(null);
    await r.service.tick(doc());
    assert.equal(r.service.view().phase, "ready");
  });

  it("Check Again starts a down helper again and polls so the helper is asked again", async () => {
    const r = rig();
    await r.service.tick(null);
    r.helper.running = false;
    await r.service.tick(null);
    await r.service.retry();
    assert.equal(r.helper.starts, 2);
    assert.equal(r.state.polls, 1);
    assert.equal(r.service.view().busy, false);
  });

  it("turning off stops only the helper this service started", async () => {
    const r = rig();
    await r.service.tick(null);
    r.state.on = false;
    await r.service.tick(null);
    assert.equal(r.helper.stops, 1);
    // A helper started elsewhere answers from the start: nothing to stop when turned off.
    const other = rig();
    await other.service.tick(doc());
    other.state.on = false;
    await other.service.tick(doc());
    assert.equal(other.helper.stops, 0);
  });

  it("turning off cancels every open idle job before stopping its helper; other jobs are left alone", async () => {
    const r = rig();
    await r.service.tick(null);
    r.state.on = false;
    await r.service.tick(doc([{ job_id: "a", window: "idle" }, { job_id: "b", window: "idle", state: "paused" },
      { job_id: "c", window: "idle", state: "running" }, { job_id: "d", window: "idle", state: "done" }, { job_id: "e", window: "now" }]));
    assert.deepEqual(r.state.events, ["cancel a", "cancel b", "cancel c", "stop"]);
    assert.ok(r.state.polls >= 1, "the queue is read again so the canceled jobs leave the screens");
  });

  it("while off, idle jobs left in a helper's queue are canceled when a helper answers", async () => {
    // Never on in this window: a helper started by hand still holds an idle job from an earlier session.
    const r = rig({ on: false });
    await r.service.tick(null);
    assert.deepEqual(cancels(r.state.sent), [], "no helper answers: nothing to cancel yet");
    await r.service.tick(doc([{ job_id: "old", window: "idle" }]));
    assert.deepEqual(cancels(r.state.sent), ["old"]);
    assert.equal(r.helper.starts, 0);
    assert.equal(r.service.view().phase, "off");
  });

  it("a refused cancel is not asked again at every poll; an offline helper is asked again later", async () => {
    const refused = rig({ on: false, cancel: () => { throw new HubError("http-409", "refused", ["job a is done"]); } });
    await refused.service.tick(doc([{ job_id: "a", window: "idle" }]));
    await refused.service.tick(doc([{ job_id: "a", window: "idle" }]));
    assert.deepEqual(cancels(refused.state.sent), ["a"]);
    const offline = rig({ on: false, cancel: () => { throw new HubError("down", "offline"); } });
    await offline.service.tick(doc([{ job_id: "a", window: "idle" }]));
    await offline.service.tick(doc([{ job_id: "a", window: "idle" }]));
    assert.deepEqual(cancels(offline.state.sent), ["a", "a"]);
  });

  it("fixture mode cancels nothing", async () => {
    const r = rig({ on: false, mayCancel: false });
    await r.service.tick(doc([{ job_id: "a", window: "idle" }]));
    assert.deepEqual(r.state.sent, []);
  });

  it("a helper that comes up after the switch went off is stopped, not left running", async () => {
    let release: (o: HelperOutcome) => void = () => undefined;
    const helper = new FakeHelper();
    helper.start = () => { helper.starts += 1; return new Promise((resolve) => { release = (o) => { helper.running = o.ok; resolve(o); }; }); };
    const r = rig({ helper });
    const starting = r.service.tick(null);
    r.state.on = false;
    await r.service.tick(null);
    release({ ok: true, why: "" });
    await starting;
    assert.equal(helper.running, false);
    assert.deepEqual(r.state.events, ["stop"]);
  });

  it("an answer that lands after the switch went off is dropped", async () => {
    let release: (v: unknown) => void = () => undefined;
    const r = rig({ answer: () => new Promise((resolve) => { release = resolve; }) });
    const asking = r.service.tick(doc());
    r.state.on = false;
    await r.service.tick(doc());
    r.state.on = true;
    release({ queued: [], skipped: [{ project: "a", why: "not_included" }] });
    await asking;
    // The switch is on again: the stale answer does not decide the state; the next tick asks afresh.
    assert.equal(r.service.view().phase, "starting");
    // Not awaited: the scripted answer of this second ask never comes; only that it was sent matters.
    void r.service.tick(doc());
    assert.equal(r.state.sent.filter((a) => a.kind === QUEUE_IDLE.kind).length, 2);
    release({ queued: [], skipped: [] });
  });

  it("Check Again while the switch is off starts nothing", async () => {
    const r = rig({ on: false });
    await r.service.retry();
    assert.equal(r.helper.starts, 0);
  });

  it("parses only well-formed answer rows; counts only open idle jobs", () => {
    assert.deepEqual(parseAnswer({ queued: [{}, {}], skipped: [{ project: "a", why: "x" }, { project: 1 }, null] }),
      { queued: 2, skipped: [{ project: "a", why: "x" }] });
    assert.deepEqual(parseAnswer(null), { queued: 0, skipped: [] });
    assert.equal(waitingIdleJobs(doc([{ window: "idle", state: "paused" }, { window: "idle", state: "failed" }]).jobs), 1);
    // A helper too old to send the window: its jobs are never taken for idle ones.
    assert.deepEqual(openIdleJobIds(doc([{ job_id: "x" }, { job_id: "y", window: "idle" }]).jobs), ["y"]);
    assert.deepEqual(cancelJob("y"), { kind: "jobs.cancel", job_id: "y" });
  });
});
