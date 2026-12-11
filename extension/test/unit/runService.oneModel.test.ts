/*
 * One model run at a time (UX redesign W6, B7, owner decision D7): a second model run started from any screen, or one
 * started while the background helper translates the open project, is refused with "A translation is running." and
 * Show It, never queued. Fake children only: nothing is spawned and no model runs. The pause files go in a temp folder.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { causeText } from "../../src/causes";
import { helperJobOn } from "../../src/running";
import { SHOW_RUN_COMMAND, RunState, SCREEN_COMMANDS, SHOW_RUNNING_COMMAND } from "../../src/screens/protocol";
import { PAUSED_KEY, PausedRun, RunRequest, RunService, RunServiceDeps, isModelRun, pausedKey } from "../../src/screens/runService";
import { KeptStore } from "../../src/screens/tab";
import { StatusDoc } from "../../src/types";
import { FakeSpawn, flush } from "./fakeChild";
import { t } from "./helpers";

/** A kept store in memory, standing in for VS Code's global state. */
class MemoryKept implements KeptStore {
  readonly values = new Map<string, unknown>();
  get(key: string): unknown {
    return this.values.get(key);
  }
  set(key: string, value: unknown): void {
    // Undefined removes the key, as the host's store does.
    if (value === undefined) {
      this.values.delete(key);
    } else {
      this.values.set(key, JSON.parse(JSON.stringify(value)));
    }
  }
}

const PROJECT = "D:\\src\\my_app";
/** A real translation run of the Translate tab (a model run). */
const TRANSLATE: RunRequest = { tab: "translate", label: "Translating", script: "translate", args: ["run", PROJECT, "--locale", "de"],
  ownerGo: true, click: true, writesProject: true, writesLocales: "args", log: "always" };
/** Problems' Translate Again: a model run on another screen. */
const RETRY: RunRequest = { tab: "problems", label: "Translating again", script: "translate", args: ["run", PROJECT, "--locale", "fr"],
  ownerGo: true, click: true, writesProject: true, writesLocales: "args", log: "always", anchor: "row:1" };
/** Compare Models: a model run on the Setup screen, which draws no refusal line of its own. */
const BENCH: RunRequest = { tab: "benchmark", label: "Comparing models", script: "translate", args: ["bench_run", "--size", "s"],
  ownerGo: true, click: true, log: "always", anchor: "bench" };

/** A run service on fakes; `over` replaces any dependency. */
function service(over: Partial<RunServiceDeps> = {}, kept = new MemoryKept()) {
  const spawn = new FakeSpawn();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "st-one-model-test-"));
  const changes: { section: string; run: RunState }[] = [];
  let n = 0;
  const s = new RunService({
    t, repo: () => "T", python: () => ["py"], logRoot: () => dir, env: () => ({}), now: () => new Date(1_800_000_000_000),
    suspendWatch: () => ({ dispose: () => undefined }), requestCheck: () => undefined,
    onChange: (section, run) => changes.push({ section, run }), spawn: spawn.spawn, newId: () => `r${++n}`,
    writeLog: () => "L", kept, project: () => PROJECT, pauseDir: () => dir, ...over,
  });
  return { s, spawn, changes, kept };
}

describe("one model run at a time (W6)", () => {
  it("names the commands that load a model, and leaves previews, downloads and starts out", () => {
    const model = (args: string[]) => isModelRun({ script: "translate", args });
    assert.ok(model(["run", PROJECT]));
    assert.ok(model(["translate", PROJECT]));
    assert.ok(model(["run", PROJECT, "--preview", "--limit", "5"]), "a model preview runs the model");
    assert.ok(model(["redo", "run", PROJECT, "--select", "x.json"]));
    assert.ok(model(["variants", PROJECT, "--adapt", "--language", "en"]));
    assert.ok(model(["bench_run", "--size", "s"]));
    assert.ok(model(["bench_speed", "--locale", "de"]));
    assert.ok(model(["engines", "trial", "--new", "qwen"]));
    assert.ok(model(["semantic_check", "--project", PROJECT]));
    assert.ok(!model(["run", PROJECT, "--dry-run", "--json"]), "a count runs no model");
    assert.ok(!model(["redo", "list", PROJECT]));
    assert.ok(!model(["variants", PROJECT, "--locale", "en-GB", "--remake-adapted"]), "rules runs use no model");
    assert.ok(!model(["engines", "pull", "qwen"]), "a download is not a model run");
    assert.ok(!model(["engines", "ollama", "start"]));
    // A value after "--" that looks like --dry-run does not make a real run a count.
    assert.ok(model(["run", PROJECT, "--key", "--", "--dry-run"]));
    assert.ok(!isModelRun({ script: "build", args: ["run"] }));
  });

  it("refuses a second model run from another screen with Show It to the running one, and starts no child", async () => {
    const { s, spawn, changes } = service();
    void s.start(TRANSLATE);
    assert.equal(spawn.calls.length, 1);
    const outcome = await s.start(BENCH);
    assert.equal(spawn.calls.length, 1, "no second child");
    assert.equal(outcome.ok, false);
    assert.equal(outcome.reason, "busy");
    assert.equal(outcome.cause?.code, "model_busy");
    // Review fix: the running translation is shown by the sidebar's Translate section (not on the page), so Show It
    // focuses that view rather than opening the Translate page.
    assert.deepEqual(outcome.cause?.action, { label: "Show It", command: SHOW_RUN_COMMAND });
    assert.equal(outcome.summary, "A translation is running. Pause or stop it, or wait for it to end. Then try again.");
    // Compare Models draws no refusal of its own: the line and Show It are on its run bar, in the clicked card.
    const bar = s.state("setup")!;
    assert.equal(bar.phase, "failed");
    assert.equal(bar.summary, outcome.summary);
    assert.deepEqual(bar.fix, { label: "Show It", command: SHOW_RUN_COMMAND });
    assert.equal(bar.anchor, "bench");
    assert.ok(changes.some((c) => c.section === "setup" && c.run.fix?.command === SHOW_RUN_COMMAND));
    // The screens may run that command (the protocol's allowed list), or the button's click would be dropped as forged.
    assert.ok(SCREEN_COMMANDS.includes(SHOW_RUN_COMMAND));
  });

  it("a tab that draws its own refusal (ownRefusal, ownFix) gets the cause in the outcome and nothing on the run bar", async () => {
    const { s } = service();
    void s.start(TRANSLATE);
    const own = await s.start({ ...RETRY, ownRefusal: true });
    assert.equal(own.cause?.code, "model_busy");
    assert.equal(s.state("audit"), null, "the bar says nothing; the tab's line does");
    const fixOwn = await s.start({ ...BENCH, ownFix: true });
    assert.equal(fixOwn.cause?.code, "model_busy");
    assert.equal(s.state("setup"), null);
  });

  it("a run that loads no model still starts beside a model run, and a model run starts again once the first ends", async () => {
    const { s, spawn } = service();
    void s.start(TRANSLATE);
    const first = spawn.last.child;
    // A count on another screen loads no model: it runs.
    void s.start({ ...RETRY, args: ["run", PROJECT, "--dry-run", "--json"], ownerGo: false, writesProject: false, writesLocales: undefined });
    assert.equal(spawn.calls.length, 2);
    spawn.last.child.close(0);
    first.close(0);
    await flush();
    assert.equal(s.modelRunning(), null);
    void s.start(BENCH);
    assert.equal(spawn.calls.length, 3, "the one model run ended, so the next one starts");
  });

  it("says which model run goes: its id, tab and project", () => {
    const { s } = service();
    assert.equal(s.modelRunning(), null);
    assert.equal(s.modelWaits(), false);
    void s.start(RETRY);
    assert.deepEqual(s.modelRunning(), { id: "r1", tab: "problems", project: PROJECT, pausable: true });
    assert.equal(s.modelWaits(), true);
  });

  // W7: the home's run panel lists the helper's jobs (Also running), so Show It opens the home, not What Is Running.
  it("refuses a model run while the background helper translates the open project, with Show It to the home elsewhere", async () => {
    let helper = true;
    const { s, spawn } = service({ helperTranslating: () => helper });
    const outcome = await s.start(TRANSLATE);
    assert.equal(spawn.calls.length, 0);
    assert.equal(outcome.cause?.code, "model_busy");
    assert.equal(outcome.cause?.line, "The background helper is translating this project.");
    // W7: the helper's job is shown on the home (its run panel's Also running, with Pause and Stop), so on the home the
    // refusal carries no Show It: the run is already in view there, beside the card that was refused.
    assert.equal(outcome.cause?.action, undefined);
    assert.deepEqual(causeText(t, { code: "model_busy", facts: { by: "helper" } }, "review").action,
      { label: "Show It", tab: "translate" });
    // What Is Running stays a command the screen may run (the protocol's allowed list).
    assert.ok(SCREEN_COMMANDS.includes(SHOW_RUNNING_COMMAND));
    // A run that loads no model is not held back by the helper.
    void s.start({ ...TRANSLATE, args: ["run", PROJECT, "--dry-run"], ownerGo: false });
    assert.equal(spawn.calls.length, 1);
    spawn.last.child.close(0);
    await flush();
    helper = false;
    void s.start(TRANSLATE);
    assert.equal(spawn.calls.length, 2, "once the helper is done, the run starts");
  });

  it("refuses Resume of a paused run while another model run goes, with the line and Show It on the paused bar", async () => {
    const kept = new MemoryKept();
    const rec: PausedRun = { v: 2, id: "p1", tab: "translate", label: "Translating", args: ["run", PROJECT, "--locale", "de"],
      ownerGo: true, writesProject: true, log: "always", project: PROJECT, done: 3, total: 10, words: 30, activeMs: 60_000,
      pausedAt: "2026-12-04T20:00:00.000Z" };
    kept.set(PAUSED_KEY, { [pausedKey("run", PROJECT)]: rec });
    const { s, spawn } = service({}, kept);
    void s.start(RETRY);
    const outcome = await s.resume("p1");
    assert.equal(outcome.reason, "busy");
    assert.equal(spawn.calls.length, 1, "Resume started no child");
    const paused = s.pausedState("run")!;
    assert.equal(paused.phase, "paused", "the run still waits for Resume");
    assert.equal(paused.notice, "A translation is running. Pause or stop it, or wait for it to end. Then try again.");
    // The run in the way is Problems' Translate Again, which Problems shows (only the Translate screen's runs are in
    // the home's run panel), so Show It opens Problems.
    assert.deepEqual(paused.noticeFix, { label: "Show It", tab: "problems" });
    // Once the other run ends, Resume starts it and the refusal's button goes with its line.
    spawn.last.child.close(0);
    await flush();
    void s.resume("p1");
    assert.equal(spawn.calls.length, 2);
    assert.equal(s.state("run")!.noticeFix, undefined);
  });

  it("words the refusal once for every screen, and drops Show It on the running run's own tab", () => {
    const here = causeText(t, { code: "model_busy", facts: { tab: "translate" } }, "translate");
    assert.equal(here.line, "A translation is running.");
    assert.equal(here.action, undefined, "the run is in view on its own tab");
    const there = causeText(t, { code: "model_busy", facts: { tab: "translate" } }, "review");
    assert.deepEqual(there.action, { label: "Show It", tab: "translate" });
    assert.ok(there.fix.length > 0, "the fix sentence is never empty");
  });

  // Review fix: a run the sidebar shows (facts.sidebar) is drawn on no page, so Show It focuses the sidebar's run view,
  // and is kept even on the Translate tab, which no longer shows the run.
  it("Show It of a run the sidebar shows focuses the sidebar's run view, on every tab", () => {
    const here = causeText(t, { code: "model_busy", facts: { tab: "translate", sidebar: 1 } }, "translate");
    assert.deepEqual(here.action, { label: "Show It", command: SHOW_RUN_COMMAND });
    const there = causeText(t, { code: "model_busy", facts: { tab: "translate", sidebar: 1 } }, "review");
    assert.deepEqual(there.action, { label: "Show It", command: SHOW_RUN_COMMAND });
    assert.equal(SHOW_RUN_COMMAND, "saropaTranslate.showRun");
  });
});

describe("the background helper's job on a project (W6)", () => {
  /** A status document with one job of the given project and state. */
  const doc = (project: string, state: string): StatusDoc => ({ jobs: [{ job_id: "j1", project, locales: ["de"], state, done: 1, failed: 0,
    total: 9 }] } as unknown as StatusDoc);

  it("finds a running job by any of the project's names, case ignored", () => {
    assert.equal(helperJobOn(doc("My_App", "running"), ["my_app"])?.job_id, "j1");
    assert.equal(helperJobOn(doc("contacts_app", "running"), ["my_app", "Contacts_App"])?.job_id, "j1");
  });

  it("ignores waiting and paused jobs, other projects, and no names", () => {
    assert.equal(helperJobOn(doc("my_app", "queued"), ["my_app"]), null);
    assert.equal(helperJobOn(doc("my_app", "paused"), ["my_app"]), null);
    assert.equal(helperJobOn(doc("other", "running"), ["my_app"]), null);
    assert.equal(helperJobOn(doc("my_app", "running"), [null, "", "  "]), null);
    assert.equal(helperJobOn(null, ["my_app"]), null);
  });
});
