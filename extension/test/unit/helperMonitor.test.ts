/*
 * The one source of truth about the background helper (services/helperMonitor.ts), the automatic restarts of
 * "Translate when the PC is idle" (services/idleRuns.ts) and the start an action does for itself
 * (services/helperEnsure.ts). All with fakes: no process is started or stopped.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { TIMEOUT_PROBLEM } from "../../src/daemonClient";
import { HelperControl, HelperOutcome } from "../../src/services/helper";
import { ensureHelper, startForQueuedJobs } from "../../src/services/helperEnsure";
import { CHECK_SILENCE_LIMIT_MS, HelperMonitor } from "../../src/services/helperMonitor";
import { ANSWER_LIMIT_MS, IdleRuns, RESTART_DELAYS_MS, STABLE_MS } from "../../src/services/idleRuns";
import { HubError, StatusDoc } from "../../src/types";

const DOC: StatusDoc = { schema: "jobs.v1", generated_at: "", alerts: [], jobs: [],
  daemon: { state: "idle", reason: null, reason_params: {}, current: null, model: null, vram_bytes: null, last_error: null } };
const GONE = new HubError("offline", "offline", ["connect ECONNREFUSED"]);

/** A monitor with settable facts; `changes` counts redraws. */
function monitor() {
  const facts = { owned: false, starting: false, now: 0, changes: 0 };
  const m = new HelperMonitor({ owned: () => facts.owned, starting: () => facts.starting, now: () => facts.now,
    changed: () => { facts.changes += 1; } });
  return { m, facts };
}

describe("HelperMonitor", () => {
  it("a killed helper reads stopped at the next poll, with one redraw", () => {
    const { m, facts } = monitor();
    assert.equal(m.state(), "checking");
    m.heard(DOC, null);
    m.heard(DOC, null);
    assert.equal(m.state(), "running");
    m.heard(null, GONE);
    assert.equal(m.state(), "stopped");
    assert.equal(m.doc(), null);
    assert.equal(facts.changes, 2);
  });

  it("a helper that is there but silent is not called stopped", () => {
    const { m } = monitor();
    m.heard(null, new HubError("offline", "offline", [TIMEOUT_PROBLEM]));
    assert.equal(m.state(), "no_answer");
    m.heard(null, new HubError("http-401", "token"));
    assert.equal(m.state(), "no_answer");
  });

  it("this window's helper reads starting until the answer limit, then no answer", () => {
    const { m, facts } = monitor();
    facts.owned = true;
    m.heard(null, GONE);
    assert.equal(m.state(), "starting");
    facts.now = ANSWER_LIMIT_MS;
    m.heard(null, GONE);
    assert.equal(m.state(), "no_answer");
  });

  it("polls that time out while the helper checks the projects do not read as not answering", () => {
    const { m, facts } = monitor();
    const busy: StatusDoc = { ...DOC, idle_check: { instance: "h", running: true, finished: 0, result: null, refused: null } };
    const timeout = new HubError("offline", "offline", [TIMEOUT_PROBLEM]);
    m.heard(busy, null);
    m.heard(null, timeout);
    assert.deepEqual([m.state(), m.silent(), m.busy()], ["running", true, true]);
    // Silence far past any check is a hung helper after all.
    facts.now = CHECK_SILENCE_LIMIT_MS;
    m.heard(null, timeout);
    assert.equal(m.state(), "no_answer");
  });

  it("Stop shows at once, without waiting for the next poll", () => {
    const { m } = monitor();
    m.heard(DOC, null);
    m.stopped();
    assert.equal(m.state(), "stopped");
  });
});

/** Idle runs over a helper whose process a test can end, on a settable clock. */
function idle(outcome: HelperOutcome = { ok: true, why: "" }, silent = false) {
  const state = { now: 0, starts: 0, alive: false };
  const helper: HelperControl = {
    start: () => { state.starts += 1; state.alive = outcome.ok; return Promise.resolve(outcome); },
    stop: () => { state.alive = false; return Promise.resolve({ ok: true, why: "" }); },
    owned: () => state.alive,
  };
  const service = new IdleRuns({ enabled: () => true, helper, now: () => state.now, silent: () => silent,
    act: () => Promise.resolve({ queued: [], skipped: [{ project: "p", why: "nothing_missing" }] }) });
  /** The process dies, and the poll finds nothing. */
  const die = async () => { state.alive = false; await service.tick(null); };
  const after = async (ms: number) => { state.now += ms; await service.tick(null); };
  return { state, service, die, after };
}

describe("idle runs restart a helper that dies, with growing waits", () => {
  it("restarts after each wait and never in a loop", async () => {
    const r = idle();
    await r.service.tick(null);
    await r.die();
    assert.equal(r.state.starts, 1, "not respawned at once");
    assert.equal(r.service.view().why, "helper_down");
    await r.after(RESTART_DELAYS_MS[1]);
    assert.equal(r.state.starts, 2);
    await r.die();
    await r.after(RESTART_DELAYS_MS[1]);
    assert.equal(r.state.starts, 2, "the second wait is longer");
    await r.after(RESTART_DELAYS_MS[2]);
    assert.equal(r.state.starts, 3);
  });

  it("a helper that lasted is restarted at once again", async () => {
    const r = idle();
    await r.service.tick(null);
    await r.service.tick(DOC);
    r.state.now += STABLE_MS;
    await r.service.tick(DOC);
    await r.die();
    assert.equal(r.state.starts, 2);
  });

  it("a failed start is tried again later, and Try Again starts now", async () => {
    const r = idle({ ok: false, why: "exited" });
    await r.service.tick(null);
    await r.service.tick(null);
    assert.deepEqual([r.state.starts, r.service.view().why], [1, "not_started"]);
    await r.service.retry();
    assert.equal(r.state.starts, 2);
    await r.after(RESTART_DELAYS_MS[1]);
    assert.equal(r.state.starts, 3);
  });

  it("starts no second helper beside one that is there but silent", async () => {
    const r = idle({ ok: true, why: "" }, true);
    await r.service.tick(null);
    assert.equal(r.state.starts, 0);
  });
});

describe("a window that just started and finds queued jobs", () => {
  it("starts the helper only when the switch is off, none runs and jobs wait", () => {
    assert.equal(startForQueuedJobs({ running: false, waiting_jobs: 2 }, false), true);
    assert.equal(startForQueuedJobs({ running: false, waiting_jobs: 0 }, false), false);
    assert.equal(startForQueuedJobs({ running: true, waiting_jobs: 2 }, false), false);
    // With the switch on, idle runs start it.
    assert.equal(startForQueuedJobs({ running: false, waiting_jobs: 2 }, true), false);
    // A tool older than the count says nothing, so nothing is started.
    assert.equal(startForQueuedJobs({ running: false }, false), false);
    assert.equal(startForQueuedJobs(null, false), false);
  });
});

describe("ensureHelper", () => {
  /** A helper that answers from the given check on. */
  const run = async (answersFrom: number, outcome: HelperOutcome = { ok: true, why: "" }) => {
    let checks = 0;
    let starts = 0;
    const result = await ensureHelper({ answers: () => { checks += 1; return Promise.resolve(checks >= answersFrom); },
      start: () => { starts += 1; return Promise.resolve(outcome); }, pause: () => Promise.resolve(), now: () => 0 });
    return { result, starts };
  };

  it("a hung helper's slow checks end the wait by the clock, not after every try", async () => {
    let clock = 0;
    let checks = 0;
    // Each check waits out the 5 second request limit without an answer.
    const result = await ensureHelper({ answers: () => { checks += 1; clock += 5000; return Promise.resolve(false); },
      start: () => Promise.resolve({ ok: true, why: "" }), pause: () => Promise.resolve(), now: () => clock });
    assert.equal(result.ok, false);
    assert.ok(checks <= 6, `${checks} checks`);
  });

  it("starts nothing when a helper answers", async () => {
    assert.deepEqual(await run(1), { result: { ok: true }, starts: 0 });
  });

  it("starts one and waits for its answer", async () => {
    assert.deepEqual(await run(4), { result: { ok: true }, starts: 1 });
  });

  it("another window's helper still counts when this start failed; none answering gives the log", async () => {
    assert.equal((await run(3, { ok: false, why: "exited" })).result.ok, true);
    assert.deepEqual((await run(999, { ok: false, why: "exited", log: "L" })).result, { ok: false, log: "L" });
  });
});
