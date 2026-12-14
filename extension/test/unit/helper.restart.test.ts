/*
 * Restarting a background helper that refuses jobs as an agent session (services/helperRestart.ts, helper.ts restart):
 * the decision, the once-per-window rule, the running-job guard, and the stop-then-start over a fake spawn.
 * No process is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { HelperService } from "../../src/services/helper";
import { HelperRestarter, REFUSED_AGENT_SESSION, claimRestartMarker, restartDecision } from "../../src/services/helperRestart";
import { StatusDoc } from "../../src/types";
import { FakeSpawn, flush } from "./fakeChild";

/** A status document whose helper refuses (or not) and runs the given job states. */
function doc(refused: string | null, ...states: string[]): StatusDoc {
  return { schema: "jobs.v2", generated_at: "t", daemon: {} as StatusDoc["daemon"], alerts: [],
    idle_check: { instance: "i", running: false, finished: 0, result: null, refused },
    jobs: states.map((state, n) => ({ job_id: `j${n}`, project: "p", locales: [], state, done: 0, failed: 0, total: 1 })) };
}

describe("restartDecision", () => {
  it("restarts only a helper that refuses as an agent session, and never over a running job unasked", () => {
    assert.equal(restartDecision(null, false).action, "none");
    assert.equal(restartDecision(doc(null), false).action, "none");
    assert.equal(restartDecision(doc(REFUSED_AGENT_SESSION), false).action, "restart");
    // Queued and paused jobs are not running; only "running" ends a job.
    assert.equal(restartDecision(doc(REFUSED_AGENT_SESSION, "queued", "paused"), false).action, "restart");
    assert.deepEqual(restartDecision(doc(REFUSED_AGENT_SESSION, "running"), false), { action: "busy", running: 1 });
    // The person pressed again after being told: go ahead.
    assert.equal(restartDecision(doc(REFUSED_AGENT_SESSION, "running"), true).action, "restart");
  });
});

describe("HelperRestarter", () => {
  it("restarts by itself once per window, then leaves the button to the person", async () => {
    let calls = 0;
    const r = new HelperRestarter({ doc: () => doc(REFUSED_AGENT_SESSION), restart: async () => { calls += 1; return { ok: true, why: "" }; } });
    assert.equal((await r.auto()).result, "restarted");
    assert.equal(r.note(), "auto");
    // The helper still reports the refusal (a stale poll): no second automatic restart.
    assert.equal((await r.auto()).result, "none");
    assert.equal(calls, 1);
  });

  it("does not stop a running job by itself, says so, and tries again once it ends", async () => {
    let status = doc(REFUSED_AGENT_SESSION, "running");
    let calls = 0;
    const r = new HelperRestarter({ doc: () => status, restart: async () => { calls += 1; return { ok: true, why: "" }; } });
    assert.deepEqual(await r.auto(), { result: "busy", running: 1 });
    assert.equal(r.note(), "busy");
    assert.equal(calls, 0);
    // The click names the job and waits for a second press; the second press restarts.
    assert.equal((await r.byClick(false)).result, "busy");
    assert.equal(calls, 0);
    assert.equal((await r.byClick(true)).result, "restarted");
    assert.equal(calls, 1);
    // A new status without the refusal clears the stale note.
    status = doc(null);
    r.seen(status);
    assert.equal(r.note(), "");
  });

  it("a failed restart is a failure note and is not repeated by itself", async () => {
    let calls = 0;
    const r = new HelperRestarter({ doc: () => doc(REFUSED_AGENT_SESSION), restart: async () => { calls += 1; return { ok: false, why: "not_stopped" }; } });
    assert.equal((await r.auto()).result, "failed");
    assert.equal(r.note(), "failed");
    assert.equal((await r.auto()).result, "none");
    assert.equal(calls, 1);
  });
});

describe("HelperService.restart", () => {
  it("stops this window's helper, waits for it to end, then starts one without the agent markers", async () => {
    const spawn = new FakeSpawn();
    const killed: unknown[] = [];
    const service = new HelperService({ repo: () => path.resolve("T"), python: () => ["py", "-3"], spawn: spawn.spawn, settleMs: 0,
      env: () => ({ CLAUDE_AGENT_SDK_VERSION: "1", CLAUDECODE: "1", PATH: "p" }),
      kill: (child) => { killed.push(child); setImmediate(() => child.emit("exit", 0)); } });
    const first = service.start();
    spawn.last.child.emit("spawn");
    await first;
    const restarted = service.restart();
    await flush();
    // The second helper starts only after the first has ended.
    assert.equal(killed.length, 1);
    assert.equal(spawn.calls.length, 2);
    spawn.last.child.emit("spawn");
    assert.deepEqual(await restarted, { ok: true, why: "" });
    const env = spawn.last.options.env as Record<string, string>;
    assert.equal(env.CLAUDE_AGENT_SDK_VERSION, undefined);
    assert.equal(env.CLAUDECODE, undefined);
    assert.equal(env.PATH, "p");
  });

  it("a helper another window started is stopped with `daemon stop` before the new one starts", async () => {
    const spawn = new FakeSpawn();
    const service = new HelperService({ repo: () => path.resolve("T"), python: () => ["py", "-3"], spawn: spawn.spawn, settleMs: 0,
      env: () => ({ CLAUDE_AGENT_SDK_VERSION: "1", PATH: "p" }) });
    const restarted = service.restart();
    await flush();
    assert.deepEqual(spawn.last.args.slice(-2), ["daemon", "stop"]);
    spawn.last.child.emit("exit", 0);
    await flush();
    assert.deepEqual(spawn.last.args.slice(-3), ["daemon", "serve", "--no-browser"]);
    spawn.last.child.emit("spawn");
    assert.deepEqual(await restarted, { ok: true, why: "" });
    assert.equal((spawn.last.options.env as Record<string, string>).CLAUDE_AGENT_SDK_VERSION, undefined);
  });
});

describe("HelperRestarter: several windows, one refusal", () => {
  it("aborts the kill when the live status no longer refuses (another window restarted it clean)", async () => {
    let calls = 0;
    const r = new HelperRestarter({ doc: () => doc(REFUSED_AGENT_SESSION), live: async () => doc(null),
      restart: async () => { calls += 1; return { ok: true, why: "" }; } });
    assert.equal((await r.auto()).result, "none");
    assert.equal((await r.byClick(false)).result, "none");
    assert.equal(calls, 0);
  });

  it("the automatic restart never acts on a status it could not confirm; the person's press may", async () => {
    let calls = 0;
    const r = new HelperRestarter({ doc: () => doc(REFUSED_AGENT_SESSION), live: async () => null,
      restart: async () => { calls += 1; return { ok: true, why: "" }; } });
    assert.equal((await r.auto()).result, "none");
    assert.equal(calls, 0);
    assert.equal((await r.byClick(false)).result, "restarted");
  });

  it("a job that started since the stale poll makes the automatic restart wait", async () => {
    let calls = 0;
    const r = new HelperRestarter({ doc: () => doc(REFUSED_AGENT_SESSION), live: async () => doc(REFUSED_AGENT_SESSION, "running"),
      restart: async () => { calls += 1; return { ok: true, why: "" }; } });
    assert.equal((await r.auto()).result, "none");
    assert.equal(r.note(), "busy");
    assert.equal(calls, 0);
  });

  it("only the window that takes the shared marker restarts", async () => {
    let calls = 0;
    const lost = new HelperRestarter({ doc: () => doc(REFUSED_AGENT_SESSION), live: async () => doc(REFUSED_AGENT_SESSION),
      claim: () => false, restart: async () => { calls += 1; return { ok: true, why: "" }; } });
    assert.equal((await lost.auto()).result, "none");
    assert.equal(calls, 0);
  });

  it("claimRestartMarker: exclusive create, a fresh marker blocks, a stale one is replaced once", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "marker-"));
    try {
      assert.equal(claimRestartMarker(dir), true);
      assert.equal(claimRestartMarker(dir), false, "second window loses");
      const later = () => Date.now() + 10 * 60 * 1000;
      assert.equal(claimRestartMarker(dir, later), true, "a stale marker is replaced");
      assert.equal(claimRestartMarker(dir, later), false, "and only once");
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

describe("HelperService.restart when no helper runs elsewhere", () => {
  it("`daemon stop` answers exit 0 (not running), then a helper is started", async () => {
    const spawn = new FakeSpawn();
    const service = new HelperService({ repo: () => path.resolve("T"), python: () => ["py", "-3"], spawn: spawn.spawn, settleMs: 0,
      env: () => ({ PATH: "p" }) });
    const restarted = service.restart();
    await flush();
    spawn.last.child.stdout?.emit("data", "No helper is running.");
    spawn.last.child.emit("exit", 0);
    await flush();
    assert.deepEqual(spawn.last.args.slice(-3), ["daemon", "serve", "--no-browser"]);
    spawn.last.child.emit("spawn");
    assert.deepEqual(await restarted, { ok: true, why: "" });
  });
});
