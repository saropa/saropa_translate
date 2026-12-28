/*
 * Translation readiness and the bad environment that killed the Translate path (owner: "without translation there
 * is literally no point to this extension").
 *
 * Why: CLAUDE_AGENT_SDK_VERSION leaks from the Claude Code extension into the extension host every extension shares, and
 * VS Code may also be opened from an AI agent's terminal (CLAUDECODE, CLAUDE_CODE_ENTRYPOINT ...). Every run was refused
 * as an agent session, and the helper queue refused a project named by its folder. These tests pin that
 *
 *   - every process this window starts (direct run, download, compare, helper start/stop/restart, check) gets a child
 *     environment with no marker, user configuration kept, and the owner go-ahead only for a clicked model run;
 *   - a stale helper that carries a marker is detected from its status and replaced, once, without ending a job;
 *   - every project-name shape reaches the helper as a name its validator accepts, or as the tool-wide null scope;
 *   - the readiness line gives every link that is not green its fix button (or is plain information), and names the
 *     link that would make a click fail, so the button never fails silently.
 *
 * Fake children only: nothing is spawned, no model runs, nothing translates.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { kind as readinessKind, parseReadiness, runReadiness, withSpawnEnvProof, withSpawnPolicyProof } from "../../src/checks/kinds/readiness";
import { CheckContext, CheckFailed, CliResult } from "../../src/checks/types";
import { AGENT_MARKER_NAMES, CLICK_ENV, OWNER_GO_ENV, OWNER_GO_VALUE, OWNER_SIGNALS, SPAWN_PATHS, childEnvFor, isAgentMarker, ownerSpawnLeaks } from "../../src/pageGate";
import { RunInput, RunService, RunServiceDeps, projectOfArgs, queueKind } from "../../src/screens/runService";
import { ReadinessDoc, ReadyInputs, ReadyItem, readinessView } from "../../src/screens/tabs/translateReady";
import { HelperService, helperCommand } from "../../src/services/helper";
import { HelperRestarter, REFUSED_AGENT_SESSION } from "../../src/services/helperRestart";
import { OrphanWatch } from "../../src/services/orphanedJobs";
import { StatusDoc } from "../../src/types";
import { FakeSpawn, flush } from "./fakeChild";
import { EXTENSION, t } from "./helpers";

/** The three markers of the owner's bad environment, with the family prefix and the user's own setting beside them. */
const BAD_ENV: Record<string, string> = {
  CLAUDE_AGENT_SDK_VERSION: "0.2.1", CLAUDECODE: "1", CLAUDE_CODE_ENTRYPOINT: "claude-vscode", AI_AGENT: "claude-code",
  CLAUDE_PID: "123", CLAUDE_EFFORT: "high", CLAUDE_CODE_SESSION_ID: "s", CLAUDE_CODE_TMPDIR: "D:\\t", PATH: "p",
  // Never passed on: the go-ahead, the click and test isolation variables.
  [OWNER_GO_ENV]: "leaked", [CLICK_ENV]: "leaked",
};
/** True when no marker survives in *env* (names compared the way Windows and Python compare them). */
function markerFree(env: Record<string, string | undefined>): boolean {
  return !Object.keys(env).some((k) => env[k] !== undefined && isAgentMarker(k));
}

describe("the child environment of every process this window starts", () => {
  // One row per command shape the Translate path starts: the click's direct run, a download, Compare Models, the speed
  // test, a check, the steps after translation, the helper's own commands and an approval change.
  const COMMANDS: Record<string, string[]> = {
    translate: ["run", "contacts", "--locale", "de"], preview: ["run", "contacts", "--dry-run", "--json"],
    download: ["engines", "pull", "qwen3:8b", "--format", "jsonl"], compare: ["bench_run", "--models", "a,b"],
    speed: ["bench_speed"], check: ["health", "D:\\src\\contacts", "--json"], readiness: ["readiness", "D:\\src\\contacts", "--json"],
    afterAuto: ["after_run", "D:\\src\\contacts", "run-auto"], approve: ["projects", "approve", "contacts"],
    helperServe: ["daemon", "serve", "--no-browser"], helperStop: ["daemon", "stop"],
  };

  it("an owner-signaled spawn (click, opt-in, helper) drops every marker from every command and keeps the user's own configuration", () => {
    for (const [name, args] of Object.entries(COMMANDS)) {
      for (const signal of OWNER_SIGNALS) {
        for (const [ownerGo, clicked] of [[false, false], [true, true], [true, false]] as const) {
          const env = childEnvFor(BAD_ENV, ownerGo, clicked, args, signal);
          assert.ok(markerFree(env), `${name} (${signal}, ownerGo ${ownerGo}, clicked ${clicked}) still carries a marker`);
          assert.equal(env.CLAUDE_CODE_TMPDIR, "D:\\t", `${name}: the user's own setting stays`);
          assert.equal(env.PATH, "p");
          // The go-ahead only with both conditions, and only for that one child.
          assert.equal(env[OWNER_GO_ENV], ownerGo && clicked ? OWNER_GO_VALUE : undefined, name);
        }
      }
    }
  });

  it("a spawn with no owner signal keeps every inherited marker (it never needs the guard), still without the go-ahead", () => {
    for (const [name, args] of Object.entries(COMMANDS)) {
      const env = childEnvFor(BAD_ENV, false, false, args);
      // Untouched: every marker of the parent is still there, byte for byte; only the tool's own variables differ.
      for (const k of Object.keys(BAD_ENV).filter(isAgentMarker)) {
        assert.equal(env[k], BAD_ENV[k], `${name}: ${k} must stay`);
      }
      assert.equal(env[OWNER_GO_ENV], undefined, name);
      assert.equal(env[CLICK_ENV], undefined, name);
    }
    // The owner go-ahead is also withheld without a click even when asked for.
    assert.equal(childEnvFor(BAD_ENV, true, false, [])[OWNER_GO_ENV], undefined);
  });

  it("drops markers whatever their letter case, as Windows and Python read them", () => {
    const env = childEnvFor({ ClaudeCode: "1", claude_agent_sdk_version: "1", Claude_Code_Entrypoint: "x", PATH: "p" }, false, false, [], "click");
    assert.deepEqual(Object.keys(env).sort(), ["PATH", "PYTHONIOENCODING"]);
  });

  it("every name the Python guard reads is dropped (the list in pageGate is the gate's list)", () => {
    const all = Object.fromEntries([...AGENT_MARKER_NAMES, "CLAUDE_CODE_SOMETHING_NEW"].map((n) => [n, "1"]));
    assert.ok(markerFree(childEnvFor(all, false, false, [], "opt-in")));
    assert.ok(!markerFree(childEnvFor(all, false, false)), "and the same environment, unsignaled, is left alone");
  });

  it("the policy table names every owner signal and the one without", () => {
    const used = new Set(Object.values(SPAWN_PATHS));
    for (const signal of [...OWNER_SIGNALS, "none" as const]) {
      assert.ok(used.has(signal), `${signal} is used by no spawn path`);
    }
  });

  /** A run service on fakes whose host environment is the bad one. */
  function service(over: Partial<RunServiceDeps> = {}) {
    const spawn = new FakeSpawn();
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "st-ready-test-"));
    let n = 0;
    const s = new RunService({
      t, repo: () => "T", python: () => ["py"], logRoot: () => dir, env: () => BAD_ENV, now: () => new Date(),
      suspendWatch: () => ({ dispose: () => undefined }), requestCheck: () => undefined, onChange: () => undefined, spawn: spawn.spawn,
      newId: () => `r${++n}`, writeLog: () => "L", pauseDir: () => dir, ...over
    });
    return { s, spawn };
  }

  it("a clicked Translate, download and Compare Models run in this window spawn marker-free with the go-ahead for that child only", async () => {
    for (const name of ["translate", "download", "compare", "speed"]) {
      const { s, spawn } = service();
      const request = {
        tab: "translate", label: name, script: "translate", args: COMMANDS[name], ownerGo: true, click: true,
        writesProject: false
      } as unknown as RunInput & { tab: "translate"; click: boolean };
      void s.start(request as never);
      await flush();
      const env = spawn.last.options.env as Record<string, string>;
      assert.ok(markerFree(env), `${name}: a marker reached the child`);
      assert.equal(env[OWNER_GO_ENV], OWNER_GO_VALUE, name);
      spawn.last.child.close(0);
      await flush();
    }
  });

  it("an unclicked read-only run (a preview, a check) gets no go-ahead and keeps its inherited markers (no owner signal)", async () => {
    const { s, spawn } = service();
    void s.start({ tab: "translate", label: "preview", script: "translate", args: COMMANDS.preview, writesProject: false } as never);
    await flush();
    const env = spawn.last.options.env as Record<string, string>;
    assert.ok(!markerFree(env), "no owner signal: the markers are not touched");
    assert.equal(env[OWNER_GO_ENV], undefined);
    spawn.last.child.close(0);
    await flush();
  });

  it("the background helper starts, stops and restarts without any marker", async () => {
    const spawn = new FakeSpawn();
    const killed: unknown[] = [];
    const helper = new HelperService({
      repo: () => path.resolve("T"), python: () => ["py", "-3"], spawn: spawn.spawn, settleMs: 0, env: () => BAD_ENV,
      kill: (child) => { killed.push(child); setImmediate(() => child.emit("exit", 0)); }
    });
    const first = helper.start();
    spawn.last.child.emit("spawn");
    await first;
    assert.ok(markerFree(spawn.last.options.env as Record<string, string>), "start");
    assert.deepEqual(spawn.last.args, helperCommand(path.resolve("T"), ["py", "-3"]).args);
    const restarted = helper.restart();
    await flush();
    spawn.last.child.emit("spawn");
    await restarted;
    assert.ok(markerFree(spawn.last.options.env as Record<string, string>), "restart");
    // A helper another window started is stopped by `daemon stop`, which also runs marker-free.
    const other = new HelperService({ repo: () => path.resolve("T"), python: () => ["py"], spawn: spawn.spawn, settleMs: 0, env: () => BAD_ENV });
    const stopped = other.stopElsewhere();
    await flush();
    assert.deepEqual(spawn.last.args.slice(-2), ["daemon", "stop"]);
    assert.ok(markerFree(spawn.last.options.env as Record<string, string>), "stop");
    spawn.last.child.emit("exit", 0);
    await stopped;
  });

  it("every file that spawns a process with an environment builds it with the marker-free builders", () => {
    // New spawn paths cannot forget the strip: a source that starts a child with env must name one of the builders.
    const SRC = path.join(EXTENSION, "src");
    const builders = /childEnvFor|childEnv\(|withoutAgentMarkers/;
    // Files that start no Python/hub child: git, the log-file rule script, the PowerShell process list and the "open"
    // helper of the Reports screen (an OS program, not the tool). checks/scheduler.ts runs a check child with the env
    // its caller gives it: extension.ts checkContext builds that env with childEnvFor (the marker-free matrix above).
    const allowed = new Set(["git/gitCli.ts", "git/gitProcesses.ts", "logFile.ts", "services/processes.ts", "screens/tabs/reports.ts", "checks/scheduler.ts",
      // safeSpawn runs the env its caller gives it; its only own spawn is taskkill /pid <number> /T /F, which reads no environment.
      "safeSpawn.ts",
      // processTree starts only fixed OS programs (taskkill, powershell) with numeric arguments to end a child's tree; no tool env involved.
      "processTree.ts"]);
    const walk = (dir: string): string[] => fs.readdirSync(dir, { withFileTypes: true })
      .flatMap((e) => (e.isDirectory() ? walk(path.join(dir, e.name)) : e.name.endsWith(".ts") ? [path.join(dir, e.name)] : []));
    const offenders = walk(SRC).filter((f) => {
      const text = fs.readFileSync(f, "utf8");
      const spawns = /\b(nodeSpawn|spawn|execFile)\(/.test(text) && /child_process/.test(text);
      return spawns && !builders.test(text) && !allowed.has(path.relative(SRC, f).split(path.sep).join("/"));
    }).map((f) => path.relative(SRC, f));
    assert.deepEqual(offenders, []);
  });
});

describe("a stale helper that carries a marker", () => {
  /** A status whose helper refuses as an agent session, with the given job states. */
  function stale(...states: string[]): StatusDoc {
    return {
      schema: "jobs.v2", generated_at: "t", daemon: {} as StatusDoc["daemon"], alerts: [],
      idle_check: { instance: "i", running: false, finished: 0, result: null, refused: REFUSED_AGENT_SESSION },
      jobs: states.map((state, k) => ({ job_id: `j${k}`, project: "p", locales: [], state, done: 0, failed: 0, total: 1 }))
    };
  }

  it("is replaced once by itself when no job runs, and never again in the window", async () => {
    let restarts = 0;
    const r = new HelperRestarter({ doc: () => stale(), restart: async () => { restarts += 1; return { ok: true, why: "" }; } });
    assert.equal((await r.auto()).result, "restarted");
    assert.equal((await r.auto()).result, "none");
    assert.equal(restarts, 1);
  });

  it("is not restarted over a running job; the click names the job and the second press goes ahead", async () => {
    let restarts = 0;
    const r = new HelperRestarter({ doc: () => stale("running"), restart: async () => { restarts += 1; return { ok: true, why: "" }; } });
    assert.equal((await r.auto()).result, "busy");
    assert.equal((await r.byClick(false)).result, "busy");
    assert.equal(restarts, 0);
    assert.equal((await r.byClick(true)).result, "restarted");
    assert.equal(restarts, 1);
  });

  it("shows on the readiness line as a red helper row with Restart Background Helper", () => {
    const view = readinessView({ ...inputs(), helper: "running", helperDoc: stale() });
    const helper = view.items.find((i) => i.id === "helper")!;
    assert.deepEqual([helper.level, helper.state, helper.fix?.act], ["problem", "agent_session", "restart_helper"]);
    // The click replaces such a helper itself (extension.ts runQueue), so the button is not held back by it.
    assert.equal(view.blocking, null);
    assert.equal(view.level, "problem");
  });

  it("a helper running older tool files shows the versions and the same fix", () => {
    const doc = { ...stale(), hub_version: "0.8.0", idle_check: { ...stale().idle_check!, refused: null } } as StatusDoc;
    const view = readinessView({ ...inputs(), helper: "running", helperDoc: doc });
    const helper = view.items.find((i) => i.id === "helper")!;
    assert.deepEqual([helper.level, helper.state, helper.params, helper.fix?.act], ["attention", "old_files", { running: "0.8.0", current: "0.9.1" }, "restart_helper"]);
  });
});

describe("project names reach the helper as a name its validator accepts, or as the tool-wide null scope", () => {
  // The helper's validator (daemon/schema.py _NAME), read from its source so the two cannot drift.
  const python = fs.readFileSync(path.join(EXTENSION, "..", "scripts", ".shared", "daemon", "schema.py"), "utf8");
  const pattern = /_NAME = re\.compile\(r"([^"]+)"\)/.exec(python)![1];
  const NAME = new RegExp(pattern);
  const SHAPES = ["contacts", "jupiter-tablet", "Jupiter-Tablet", "Jupiter Tablet", "My_App.v2", "saropa_lints", "a",
    "D:\\src\\contacts", "d:/src/contacts", "/home/me/contacts", "-leading", "--locale", "", "x".repeat(100), "x".repeat(101), "caf\u00e9"];

  it("the validator pattern was found in the Python source", () => {
    assert.ok(pattern.startsWith("^"), pattern);
  });

  it("a translation, a redo and the steps after translation name the project in the shape the helper accepts or null", () => {
    for (const shape of SHAPES) {
      const cases: [string, string[]][] = [["translate", ["run", shape, "--locale", "de"]], ["redo", ["redo", "run", shape]],
      ["after_run", ["after_run", shape, "run-auto"]]];
      for (const [kind, args] of cases) {
        const got = projectOfArgs(kind as never, args);
        // Either null (tool-wide, which the helper takes for every kind) or exactly the shape, and then a valid name.
        assert.ok(got === null || (got === shape && NAME.test(got)), `${kind} ${JSON.stringify(shape)} -> ${JSON.stringify(got)}`);
        // A shape the validator accepts is never dropped: the job keeps its project.
        if (NAME.test(shape) && !shape.startsWith("-")) {
          assert.equal(got, shape, `${kind} ${shape}`);
        }
      }
    }
  });

  it("a translation run with a folder path or a display name is still a queued translation (never refused for its name)", () => {
    for (const shape of ["D:\\src\\contacts", "Jupiter Tablet", "contacts"]) {
      assert.equal(queueKind({ script: "translate", args: ["run", shape, "--locale", "de"] }), "translate");
    }
  });
});

/** Inputs for the model: everything green, tool 0.9.1 and extension 0.9.1. */
function inputs(over: Partial<ReadyInputs> = {}): ReadyInputs {
  const doc: ReadinessDoc = {
    schema: "readiness.v1", guard: { ok: true, markers: [] },
    scope: { arg: "D:\\src\\contacts", state: "ok", name: "contacts", registered: true, queue_name_ok: true, approved: true, detail: null },
    locks: { gpu: { state: "free", label: "", pid: 0 } }, versions: { tool: "0.9.1", extension: "0.9.1", compatible: true }
  };
  return { doc, failed: false, helper: "running", helperDoc: null, engineBlock: null, engineChecking: false, restartNote: "", ...over };
}

describe("the readiness line", () => {
  /** The item of *id*. */
  const item = (view: ReturnType<typeof readinessView>, id: string): ReadyItem => view.items.find((i) => i.id === id)!;

  it("is green when every link is proven", () => {
    const view = readinessView(inputs());
    assert.deepEqual([view.level, view.summary, view.blocking], ["ok", "ready", null]);
    assert.deepEqual(view.items.map((i) => i.id), ["guard", "helper", "project", "engine", "graphics", "versions"]);
    assert.ok(view.items.every((i) => i.level === "ok"));
  });

  it("checking while the first answers have not arrived (a spinner, no fix, no block)", () => {
    const view = readinessView(inputs({ doc: null, helper: "checking", engineChecking: true }));
    assert.equal(view.level, "checking");
    assert.equal(view.blocking, null);
    assert.ok(view.items.every((i) => !i.fix));
  });

  it("markers that survive the strip block the click, with Reload Window", () => {
    const base = inputs();
    const view = readinessView({ ...base, doc: { ...base.doc!, guard: { ok: false, markers: ["CLAUDECODE"] } } });
    assert.deepEqual([view.level, view.blocking?.id, view.blocking?.fix?.act], ["problem", "guard", "reload"]);
  });

  it("an unregistered project asks for Check Again; a damaged project list blocks and opens This PC > Projects", () => {
    const base = inputs();
    const scope = (state: ReadinessDoc["scope"]["state"]) => ({ ...base, doc: { ...base.doc!, scope: { ...base.doc!.scope, state, registered: false, name: null } } });
    assert.deepEqual([item(readinessView(scope("not_registered")), "project").fix?.act, readinessView(scope("not_registered")).blocking], ["recheck", null]);
    assert.equal(readinessView(scope("unknown_project")).items.find((i) => i.id === "project")!.fix?.act, "recheck");
    const damaged = readinessView(scope("registry_damaged"));
    assert.deepEqual([damaged.blocking?.id, damaged.blocking?.fix?.act], ["project", "projects"]);
  });

  it("a name the queue does not take is information, not a warning (the job is queued tool-wide)", () => {
    const base = inputs();
    const view = readinessView({ ...base, doc: { ...base.doc!, scope: { ...base.doc!.scope, name: "Jupiter Tablet", queue_name_ok: false } } });
    assert.deepEqual([item(view, "project").level, item(view, "project").state, view.level], ["neutral", "tool_wide", "ok"]);
  });

  it("an engine that is not ready names the line and opens This PC > Engine", () => {
    const view = readinessView(inputs({ engineBlock: { id: "model_missing", model: "Qwen3 8B" } }));
    const engine = item(view, "engine");
    assert.deepEqual([engine.level, engine.state, engine.params, engine.fix?.act], ["attention", "model_missing", { model: "Qwen3 8B" }, "engine"]);
  });

  it("a held graphics card says what to do in a sentence; a stale lock is information", () => {
    const base = inputs();
    const held = readinessView({ ...base, doc: { ...base.doc!, locks: { gpu: { state: "held", label: "Contacts", pid: 7 } } } });
    assert.deepEqual([item(held, "graphics").level, item(held, "graphics").params], ["attention", { label: "Contacts" }]);
    const old = readinessView({ ...base, doc: { ...base.doc!, locks: { gpu: { state: "stale", label: "x", pid: 0 } } } });
    assert.deepEqual([item(old, "graphics").level, old.level], ["neutral", "ok"]);
  });

  it("different tool and extension versions offer Reload Window; tool files that cannot report offer Open Settings", () => {
    const base = inputs();
    const apart = readinessView({ ...base, doc: { ...base.doc!, versions: { tool: "0.9.1", extension: "0.10.0", compatible: false } } });
    assert.deepEqual([item(apart, "versions").state, item(apart, "versions").fix?.act], ["mismatch", "reload"]);
    const unreadable = readinessView({ ...base, doc: null, failed: true });
    assert.deepEqual([item(unreadable, "versions").state, item(unreadable, "versions").fix?.act], ["unreadable", "settings"]);
  });

  it("a stopped helper is information (it starts when a job is queued), never a warning", () => {
    const view = readinessView(inputs({ helper: "stopped" }));
    assert.deepEqual([item(view, "helper").level, view.level], ["neutral", "ok"]);
  });

  it("a helper that does not answer offers the restart", () => {
    assert.equal(item(readinessView(inputs({ helper: "no_answer" })), "helper").fix?.act, "restart_helper");
  });

  it("every warning or problem has its fix button or says what to do (no warning without its fix)", () => {
    const base = inputs();
    const worst = readinessView({
      doc: {
        ...base.doc!, guard: { ok: false, markers: ["CLAUDECODE"] }, locks: { gpu: { state: "held", label: "x", pid: 1 } },
        scope: { ...base.doc!.scope, state: "not_registered" }, versions: { tool: "0.9.1", extension: "0.10.0", compatible: false }
      },
      failed: false, helper: "no_answer", helperDoc: null, engineBlock: { id: "not_running" }, engineChecking: false, restartNote: "busy"
    });
    for (const i of worst.items) {
      if (i.level === "attention" || i.level === "problem") {
        // The held graphics card is the one sentence-only item: nothing here can end another program's run.
        assert.ok(i.fix || i.id === "graphics", `${i.id} is ${i.level} without a fix`);
      }
    }
    assert.equal(worst.restartNote, "busy");
  });
});

describe("the readiness check", () => {
  /** A context whose cli answers with *json*. */
  function context(json: unknown, extra: Partial<CheckContext> = {}): { ctx: CheckContext; calls: string[][] } {
    const calls: string[][] = [];
    const ctx = {
      project: { name: "contacts", folder: "D:\\src\\contacts" }, cli: (args: string[]): Promise<CliResult> => {
        calls.push(args);
        return Promise.resolve({ code: 0, stdout: "", stderr: "", json, reason: "exit" });
      }, ...extra
    } as unknown as CheckContext;
    return { ctx, calls };
  }
  const doc = inputs().doc!;

  it("runs the read-only readiness command with the folder and the extension's version", async () => {
    const { ctx, calls } = context(doc, { extensionVersion: "0.9.1" });
    assert.deepEqual(await runReadiness(ctx), doc);
    assert.deepEqual(calls, [["readiness", "D:\\src\\contacts", "--extension-version", "0.9.1", "--json"]]);
  });

  it("skips the version flag when the extension's version is unknown", async () => {
    const { ctx, calls } = context(doc);
    await runReadiness(ctx);
    assert.deepEqual(calls[0], ["readiness", "D:\\src\\contacts", "--json"]);
  });

  it("fails with one plain line when the tool files do not know the command (older than the extension)", () => {
    assert.throws(() => parseReadiness({ schema: "other" }, "usage: invalid choice"), CheckFailed);
    assert.throws(() => parseReadiness(null, ""), (err: Error) => /older than this extension/.test(err.message));
  });

  it("runs at start-up, after the project check and when the window regains focus, and needs a folder", () => {
    assert.equal(readinessKind.needsFolder, true);
    assert.deepEqual([readinessKind.triggers.startup, readinessKind.triggers.focus, readinessKind.triggers.after], [true, true, ["project"]]);
  });

  it("is never a model run, a write or a queued kind (read only, no go-ahead)", () => {
    assert.equal(queueKind({ script: "translate", args: ["readiness", "D:\\src\\contacts", "--json"] }), null);
    assert.equal(asksNothing(["readiness", "D:\\src\\contacts", "--json"]), true);
  });
});

/** True when the command asks for no go-ahead and no click (the env a check gets has neither). */
function asksNothing(args: string[]): boolean {
  const env = childEnvFor({}, false, false, args);
  return env[OWNER_GO_ENV] === undefined && env[CLICK_ENV] === undefined;
}

describe("a helper that crashes mid-run", () => {
  it("is started again after two polls with no helper, once, and the job is given up on after four", () => {
    const w = new OrphanWatch();
    assert.deepEqual([w.heard("stopped", 1), w.heard("stopped", 1), w.heard("stopped", 1), w.heard("stopped", 1)],
      ["none", "restart", "none", "give_up"]);
  });

  it("a helper that comes back (or answers slowly) ends the episode and the counts start again", () => {
    const w = new OrphanWatch();
    assert.equal(w.heard("stopped", 1), "none");
    // A poll that timed out reads as "no_answer", not "stopped": a busy helper is never restarted.
    assert.equal(w.heard("no_answer", 1), "none");
    assert.equal(w.heard("stopped", 1), "none");
    assert.equal(w.heard("running", 1), "none");
    assert.deepEqual([w.heard("stopped", 1), w.heard("stopped", 1)], ["none", "restart"]);
  });

  it("does nothing when no job is followed (a stopped helper is the normal idle state)", () => {
    const w = new OrphanWatch();
    for (let i = 0; i < 10; i += 1) {
      assert.equal(w.heard("stopped", 0), "none");
    }
  });
});

describe("readiness guard proof reads the spawn environment too", () => {
  const clean = (): ReadinessDoc => inputs().doc!;

  it("a marker left in the environment the check was spawned with fails the guard (Reload Window), whatever the child said", () => {
    const doc = withSpawnEnvProof(clean(), { CLAUDECODE: "1", PATH: "p" });
    assert.deepEqual(doc.guard, { ok: false, markers: ["CLAUDECODE"] });
    const view = readinessView({ ...inputs(), doc });
    assert.deepEqual([view.blocking?.id, view.blocking?.fix?.act], ["guard", "reload"]);
  });

  it("the real click environment is clean, so the proof stays green and the policy is untouched", () => {
    const env = childEnvFor({ CLAUDECODE: "1", CLAUDE_AGENT_SDK_VERSION: "1", PATH: "p" }, false, false, [], "click");
    assert.equal(withSpawnEnvProof(clean(), env).guard.ok, true);
  });

  it("policy proof: markers in the parent are fine while every owner-signaled spawn is clean and a non-signaled one is untouched", () => {
    const parent = { CLAUDECODE: "1", CLAUDE_AGENT_SDK_VERSION: "1", CLAUDE_CODE_TMPDIR: "D:\\t", PATH: "p" };
    assert.deepEqual(ownerSpawnLeaks(parent), []);
    assert.equal(withSpawnPolicyProof(clean(), parent).guard.ok, true);
    for (const signal of OWNER_SIGNALS) {
      assert.ok(markerFree(childEnvFor(parent, false, false, [], signal)), signal);
    }
    assert.equal(childEnvFor(parent, false, false).CLAUDECODE, "1");
  });

  it("policy proof: guard.ok is false only when an owner-signaled path would leak a marker", () => {
    // A path that skips the strip is simulated by the proof's own builder being asked about a leaking environment:
    // withSpawnEnvProof is the check on the environment a signaled spawn was really built with.
    const leaked = withSpawnEnvProof(clean(), { CLAUDECODE: "1", PATH: "p" });
    assert.deepEqual(leaked.guard, { ok: false, markers: ["CLAUDECODE"] });
    // No parent environment known: nothing to fail on.
    assert.equal(withSpawnPolicyProof(clean(), undefined).guard.ok, true);
    // An empty parent has no markers to leak.
    assert.equal(withSpawnPolicyProof(clean(), { PATH: "p" }).guard.ok, true);
  });

  it("markers from the child's reading and from the environment are merged without repeats", () => {
    const doc = withSpawnEnvProof({ ...clean(), guard: { ok: false, markers: ["CLAUDECODE"] } }, { CLAUDECODE: "1", CURSOR_AGENT: "1" });
    assert.equal(doc.guard.markers.filter((m) => m === "CLAUDECODE").length, 1);
  });

  it("the held graphics card line says what to do (wait or close the other program)", () => {
    const strings = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "..", "..", "dashboard", "strings", "translate.en.json"), "utf8")) as Record<string, string>;
    assert.match(strings["translate.ready.graphics.held"], /close that program or wait/);
  });
});
