/*
 * The background helper's starter (src/services/helper.ts) over a fake spawn: no process is started.
 *
 * Pinned: the one command it builds, that the owner go-ahead never reaches the helper, that a second
 * click starts no second copy, that Stop only ends what this window started, and the plain failure codes.
 */
import * as assert from "node:assert/strict";
import * as path from "node:path";
import { describe, it } from "node:test";

import { describeLog } from "../../src/logFile";
import { OWNER_GO_ENV } from "../../src/pageGate";
import { EXIT_ALREADY_RUNNING, HELPER_LOG_ENV, HelperService, HelperServiceDeps, agentMarkers } from "../../src/services/helper";
import { FakeChild, FakeSpawn, flush } from "./fakeChild";

/** A starter over a fake spawn, with the kill recorded instead of done. */
function rig(repo: string | null = path.resolve("T"), over: Partial<HelperServiceDeps> = {}) {
  const spawn = new FakeSpawn();
  const killed: unknown[] = [];
  const service = new HelperService({
    repo: () => repo, python: () => ["py", "-3"], spawn: spawn.spawn,
    // The go-ahead is set in the inherited environment on purpose: the starter has to remove it.
    env: () => ({ [OWNER_GO_ENV]: "leaked", PATH: "p" }), kill: (child) => { killed.push(child); },
    // No wait for an early exit: each test emits what it needs at once.
    settleMs: 0, ...over,
  });
  return { service, spawn, killed };
}

describe("HelperService", () => {
  it("starts daemon serve --no-browser once, with no owner go-ahead in its environment", async () => {
    const r = rig();
    const started = r.service.start();
    // "spawn" is what a real child emits once the process exists.
    r.spawn.last.child.emit("spawn");
    assert.deepEqual(await started, { ok: true, why: "" });
    assert.equal(r.spawn.last.file, "py");
    assert.deepEqual(r.spawn.last.args.slice(-3), ["daemon", "serve", "--no-browser"]);
    const env = r.spawn.last.options.env as Record<string, string>;
    assert.equal(env[OWNER_GO_ENV], undefined);
    assert.equal(env.PATH, "p");
    assert.equal(r.service.owned(), true);
  });

  it("a second Start while it is up starts nothing", async () => {
    const r = rig();
    const first = r.service.start();
    r.spawn.last.child.emit("spawn");
    await first;
    assert.deepEqual(await r.service.start(), { ok: true, why: "" });
    assert.equal(r.spawn.calls.length, 1);
  });

  it("a second Start before the first one's process exists shares it instead of starting another", async () => {
    const r = rig();
    const first = r.service.start();
    const second = r.service.start();
    r.spawn.last.child.emit("spawn");
    assert.deepEqual(await first, { ok: true, why: "" });
    assert.deepEqual(await second, { ok: true, why: "" });
    assert.equal(r.spawn.calls.length, 1);
  });

  it("Stop ends the child it started, and a second Stop says it has no helper of its own", async () => {
    const r = rig();
    const first = r.service.start();
    r.spawn.last.child.emit("spawn");
    await first;
    assert.deepEqual(await r.service.stop(), { ok: true, why: "" });
    assert.equal(r.killed.length, 1);
    assert.equal(r.service.owned(), false);
    assert.deepEqual(await r.service.stop(), { ok: false, why: "elsewhere" });
    assert.equal(r.killed.length, 1);
  });

  it("a start that ends because another helper holds the lock says so, until the next start", async () => {
    const r = rig();
    const first = r.service.start();
    r.spawn.last.child.emit("spawn");
    await first;
    assert.equal(r.service.lostLock(), false);
    r.spawn.last.child.emit("exit", EXIT_ALREADY_RUNNING);
    await flush(3);
    assert.deepEqual([r.service.owned(), r.service.lostLock()], [false, true]);
    const again = r.service.start();
    assert.equal(r.service.lostLock(), false);
    r.spawn.last.child.emit("spawn");
    await again;
  });

  it("stops a helper started elsewhere with daemon stop, and reports a stop that failed", async () => {
    const r = rig();
    const stopped = r.service.stopElsewhere();
    assert.deepEqual(r.spawn.last.args.slice(-2), ["daemon", "stop"]);
    r.spawn.last.child.emit("exit", 0);
    assert.deepEqual(await stopped, { ok: true, why: "" });
    const failed = r.service.stopElsewhere();
    r.spawn.last.child.emit("exit", 1);
    assert.equal((await failed).why, "not_stopped");
    // Nothing of this window's was killed: the command ends the process, after checking it is the helper.
    assert.equal(r.killed.length, 0);
  });

  it("a helper that ends by itself frees the slot, so the next Start launches it again", async () => {
    const r = rig();
    const first = r.service.start();
    r.spawn.last.child.emit("spawn");
    await first;
    r.spawn.last.child.emit("exit", 1);
    await flush(3);
    assert.equal(r.service.owned(), false);
    const again = r.service.start();
    r.spawn.last.child.emit("spawn");
    await again;
    assert.equal(r.spawn.calls.length, 2);
  });

  it("no tool folder and a missing Python answer with a code, and start nothing", async () => {
    const none = rig(null);
    assert.deepEqual(await none.service.start(), { ok: false, why: "no_tool" });
    assert.equal(none.spawn.calls.length, 0);
    const r = rig();
    const started = r.service.start();
    (r.spawn.last.child as FakeChild).emit("error", new Error("ENOENT"));
    assert.deepEqual(await started, { ok: false, why: "not_started", detail: "ENOENT" });
    assert.equal(r.service.owned(), false);
  });

  it("a helper that ends at once is a failed start with its last line and its log", async () => {
    const fs = await import("node:fs");
    const os = await import("node:os");
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "st-helper-"));
    const lines: string[] = [];
    const r = rig(path.resolve("T"), { settleMs: 1000, logRoot: () => dir, log: (l) => lines.push(l) });
    const started = r.service.start();
    const child = r.spawn.last.child;
    // The helper is told where its output is kept, so it writes no second log.
    const file = (r.spawn.last.options.env as Record<string, string>)[HELPER_LOG_ENV];
    assert.ok(file && fs.existsSync(file), file);
    child.emit("spawn");
    // Fix: the header had no process id, so the Logs view read the running helper's log as ended.
    assert.equal(describeLog(file).outcome, "running");
    child.err("Traceback (most recent call last):\nOSError: port 8765 is in use by another program\n");
    child.emit("exit", 1);
    const out = await started;
    assert.deepEqual([out.ok, out.why, out.log], [false, "exited", file]);
    // The helper's own words, and never the exit code (style guide 7.15); the log keeps the code.
    assert.ok(out.detail!.includes("port 8765 is in use") && !out.detail!.includes("exit code"), out.detail);
    const body = fs.readFileSync(file, "utf8");
    assert.ok(body.includes("OSError: port 8765") && body.includes("ended: exit 1"), body);
    assert.ok(lines.some((l) => l.includes("helper ended with code 1")));
    // The end line says how long it ran; the start line names the command, folder and both process ids; the helper's own
    // log carries the same pids so one start is found from either log.
    assert.ok(lines.some((l) => /helper ended with code 1 after \d+\.\d s/.test(l)), lines.join("\n"));
    assert.ok(lines.some((l) => /helper started \(process .*started by extension process \d+\), command: .*, cwd: /.test(l)), lines.join("\n"));
    assert.match(body, /# helper process .* started by extension process \d+ at \d{4}-/);
    fs.rmSync(dir, { recursive: true, force: true });
  });

  it("starts the helper without the agent markers VS Code inherited, and says so in the log", async () => {
    assert.deepEqual(agentMarkers({ CLAUDE_AGENT_SDK_VERSION: "1", PATH: "p", CLAUDE_CODE_TMPDIR: "x" }), ["CLAUDE_AGENT_SDK_VERSION"]);
    const lines: string[] = [];
    const r = rig(path.resolve("T"), { env: () => ({ CLAUDE_AGENT_SDK_VERSION: "1", ClaudeCode: "1", CLAUDE_CODE_TMPDIR: "x", PATH: "p" }),
      log: (l) => lines.push(l) });
    const started = r.service.start();
    r.spawn.last.child.emit("spawn");
    await started;
    // The start is the owner's own act: no marker reaches the helper (any case), the person's own settings stay.
    const env = r.spawn.last.options.env as Record<string, string>;
    assert.deepEqual(Object.keys(env).filter((k) => /^(claude_agent_sdk_version|claudecode)$/i.test(k)), []);
    assert.equal(env.CLAUDE_CODE_TMPDIR, "x");
    assert.equal(env.PATH, "p");
    assert.ok(lines.some((l) => l.includes("CLAUDE_AGENT_SDK_VERSION") && l.includes("without the agent marker")));
  });

  // Listener traps: a throwing output listener must neither crash the host nor stop the start from being answered.
  it("a helper output chunk that throws is reported, and the start still ends with its outcome", async () => {
    const r = rig();
    const started = r.service.start();
    r.spawn.last.child.stdout.emit("data", { toString: () => { throw new Error("hostile chunk"); } });
    r.spawn.last.child.emit("spawn");
    assert.deepEqual(await started, { ok: true, why: "" });
  });

  it("an exit event whose body throws still frees the slot and answers the start as exited", async () => {
    const r = rig(path.resolve("T"), { log: () => { throw new Error("log sink broke"); } });
    const started = r.service.start();
    r.spawn.last.child.emit("exit", 2);
    const outcome = await started;
    assert.equal(outcome.ok, false);
    assert.equal(outcome.why, "exited");
    assert.equal(r.service.owned(), false);
  });
});
