/*
 * The check scheduler (contract C-C, plan 4A.2 to 4A.4) with fake timers and fake kinds: debounce,
 * ignored folders, coalescing, prerequisite gating, `after`, staleness, failure with the last good
 * result, project change, fixture freeze, and the cache. Plus the prerequisite kind and the check child.
 */
import * as assert from "node:assert/strict";
import * as path from "node:path";
import { describe, it } from "node:test";

import { CheckCache, LOCK_HEARTBEAT_MS, LOCK_MISSED_BEAT_MS, cacheFile, lockFile, projectHash, sharedFile } from "../../src/checks/cache";
import { KINDS } from "../../src/checks/kinds";
import { parseProbe, runPrereq, versionOk } from "../../src/checks/kinds/prereq";
import { kind as appFilesKind } from "../../src/checks/kinds/appFiles";
import { TRANSLATION_FILES } from "../../src/checks/kinds/project";
import { FAILED_RETRY_MS, Scheduler, SchedulerDeps, cliDiagLines, cliLogLine, cliTroubleLines, diagBlock, isSuiteFile, runCheckChild, stepText } from "../../src/checks/scheduler";
import { CHECK_KINDS, CheckContext, CheckDefinition, CheckFailed, CheckKind, CheckResult, CliResult, NotBuiltError, PrereqData } from "../../src/checks/types";
import { globToRegExp, isIgnored, matchesAny, relativeTo } from "../../src/checks/watch";
import { FakeSpawn, FakeTimers, flush } from "./fakeChild";

const FOLDER = path.resolve("proj");

/** A prerequisite result: Python and tool present, folder open unless said otherwise. */
function prereqData(over: Partial<PrereqData> = {}): PrereqData {
  return { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
    tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11", ...over };
}

/** A kind whose runs the test resolves by hand. */
class ManualKind {
  runs = 0;
  private resolvers: ((v: unknown) => void)[] = [];
  private rejecters: ((e: unknown) => void)[] = [];
  readonly def: CheckDefinition;

  constructor(kind: CheckKind, triggers: CheckDefinition["triggers"] = {}, needsFolder = true) {
    this.def = { kind, triggers, needsFolder, run: () => {
      this.runs += 1;
      return new Promise((resolve, reject) => { this.resolvers.push(resolve); this.rejecters.push(reject); });
    } };
  }

  /** End the oldest open run with data. */
  resolve(data: unknown = { n: this.runs }): void {
    this.rejecters.shift();
    this.resolvers.shift()?.(data);
  }

  reject(err: unknown): void {
    this.resolvers.shift();
    this.rejecters.shift()?.(err);
  }
}

/** A scheduler over fake kinds with a prerequisite that answers at once. */
function make(defs: CheckDefinition[], over: Partial<SchedulerDeps> = {}, pre: PrereqData | null = prereqData()) {
  const timers = new FakeTimers();
  const logs: string[] = [];
  const prereq: CheckDefinition = { kind: "prereq", triggers: { startup: true, focus: true }, needsFolder: false,
    run: () => (pre ? Promise.resolve(pre) : Promise.reject(new Error("no"))) };
  const s = new Scheduler({
    definitions: [prereq, ...defs],
    context: () => ({}) as CheckContext,
    cache: null, timers, now: () => new Date(timers.now), folder: () => FOLDER,
    failureLog: (kind, text) => { logs.push(text); return `reports/${kind}.log`; },
    debounceMs: 2000,
    ...over,
  });
  return { s, timers, logs, setPre: (p: PrereqData | null) => { pre = p; } };
}

describe("watch helpers (plan 4A.4)", () => {
  it("ignores .git, build, node_modules and reports at any depth", () => {
    for (const p of [".git/HEAD", "build/app.arb", "a/node_modules/x.json", "reports/x.log", "sub/BUILD/y.arb"]) {
      assert.ok(isIgnored(p), p);
    }
    assert.ok(!isIgnored("lib/l10n/app_de.arb"));
  });

  it("globs: ** spans folders, * stays in one name, case-insensitive", () => {
    assert.ok(globToRegExp("**/*.arb").test("lib/l10n/app_de.arb"));
    assert.ok(globToRegExp("**/*.arb").test("app.ARB"));
    assert.ok(!globToRegExp("*.arb").test("lib/app.arb"));
    assert.ok(globToRegExp(".saropa/translate/**").test(".saropa/translate/config.yaml"));
    assert.ok(globToRegExp("package.nls*.json").test("package.nls.de.json"));
  });

  it("relative paths only inside the project", () => {
    assert.equal(relativeTo(FOLDER, path.join(FOLDER, "lib", "a.arb")), "lib/a.arb");
    assert.equal(relativeTo(FOLDER, path.resolve("other", "a.arb")), null);
  });
});

describe("window focus and shared results", () => {
  const MIN = 60_000;

  it("focus runs a kind only once its result is older than maxAgeMs", async () => {
    const engines = new ManualKind("engines", { focus: true, maxAgeMs: 5 * MIN }, false);
    const { s, timers } = make([engines.def]);
    s.request("prereq", "test");
    await flush();
    s.focus();
    await flush();
    assert.equal(engines.runs, 1, "no result yet");
    engines.resolve();
    await flush();
    timers.advance(5 * MIN);
    s.focus();
    await flush();
    assert.equal(engines.runs, 1, "still fresh");
    timers.advance(1);
    s.focus();
    await flush();
    assert.equal(engines.runs, 2);
  });

  it("a focus during a run queues nothing, while a request still does", async () => {
    const engines = new ManualKind("engines", { focus: true, maxAgeMs: 5 * MIN }, false);
    const { s } = make([engines.def]);
    s.request("prereq", "test");
    await flush();
    s.request("engines", "test");
    await flush();
    s.focus();
    engines.resolve();
    await flush();
    assert.equal(engines.runs, 1);
    // Refresh and state changes run at once, fresh result or not, and queue behind a run.
    s.request("engines", "refresh");
    s.request("engines", "refresh");
    await flush();
    assert.equal(engines.runs, 2);
    engines.resolve();
    await flush();
    assert.equal(engines.runs, 3);
  });

  it("a kind without maxAgeMs runs on every focus", async () => {
    const git = new ManualKind("git", { focus: true });
    const { s } = make([git.def]);
    s.request("prereq", "test");
    await flush();
    for (const n of [1, 2]) {
      s.focus();
      await flush();
      assert.equal(git.runs, n);
      git.resolve();
      await flush();
    }
  });

  it("an unmet prerequisite is checked again on focus however fresh", async () => {
    let runs = 0;
    const missing = prereqData({ state: "no_python", python: { found: false, version: null, path: null, ok: false, command: ["py"] } });
    let data = missing;
    const prereq: CheckDefinition = { kind: "prereq", triggers: { focus: true, maxAgeMs: MIN }, needsFolder: false,
      run: () => { runs += 1; return Promise.resolve(data); } };
    const { s } = make([], { definitions: [prereq] });
    s.focus();
    await flush();
    data = prereqData();
    s.focus();
    await flush();
    assert.equal(runs, 2, "Python was installed in between");
    s.focus();
    await flush();
    assert.equal(runs, 2, "passed and fresh");
  });

  /** Two windows on different projects over one data folder. */
  function windows(shareable = true) {
    const store = new Map<string, string>();
    const fsx = { read: (f: string) => store.get(f) ?? null, write: (f: string, b: string) => { store.set(f, b); } };
    const timers = new FakeTimers();
    const open = (folder: string) => {
      const engines = new ManualKind("engines", { startup: true, focus: true, maxAgeMs: 5 * MIN }, false);
      engines.def.machineWide = () => shareable;
      const { s } = make([engines.def], { cache: new CheckCache(fsx, () => "D", () => folder), timers, now: () => new Date(timers.now) });
      return { s, engines };
    };
    return { store, timers, a: open("one"), b: open("two") };
  }

  it("another window takes a fresh shared result instead of running", async () => {
    const { store, timers, a, b } = windows();
    a.s.request("prereq", "test");
    b.s.request("prereq", "test");
    await flush();
    a.s.request("engines", "test");
    await flush();
    a.engines.resolve({ from: "a" });
    await flush();
    assert.ok(store.has(sharedFile("D", "engines")));
    const seen: CheckKind[] = [];
    b.s.onResult((r) => seen.push(r.kind));
    b.s.focus();
    b.s.focus();
    await flush();
    assert.equal(b.engines.runs, 0);
    assert.deepEqual(b.s.get("engines")?.data, { from: "a" });
    assert.equal(seen.filter((k) => k === "engines").length, 1, "screens are told once");
    // Once it is old, the next window to look runs the check itself.
    timers.advance(5 * MIN + 1);
    b.s.focus();
    await flush();
    assert.equal(b.engines.runs, 1);
  });

  it("a newer result that cannot be shared replaces the older shared one, so other windows check", async () => {
    const { a, b, timers } = windows();
    // Shareable only while the data says so, as engines is while Go back is not offered.
    a.engines.def.machineWide = (data) => !(data as { own?: boolean } | null)?.own;
    b.engines.def.machineWide = a.engines.def.machineWide;
    a.s.request("prereq", "test");
    b.s.request("prereq", "test");
    await flush();
    a.s.request("engines", "test");
    await flush();
    a.engines.resolve({ from: "old" });
    await flush();
    timers.advance(MIN);
    a.s.request("engines", "default model changed");
    await flush();
    a.engines.resolve({ own: true });
    await flush();
    b.s.focus();
    await flush();
    assert.equal(b.engines.runs, 1, "the outdated shared result is not taken");
  });

  it("start-up uses a shared result; one about its own project is not shared", async () => {
    const shared = windows();
    shared.a.s.request("prereq", "test");
    await flush();
    shared.a.s.request("engines", "test");
    await flush();
    shared.a.engines.resolve();
    await flush();
    shared.b.s.start();
    await flush();
    assert.equal(shared.b.engines.runs, 0);

    const own = windows(false);
    own.a.s.request("prereq", "test");
    own.b.s.request("prereq", "test");
    await flush();
    own.a.s.request("engines", "test");
    await flush();
    own.a.engines.resolve();
    await flush();
    assert.ok(!own.store.has(sharedFile("D", "engines")));
    own.b.s.focus();
    await flush();
    assert.equal(own.b.engines.runs, 1);
  });
});

describe("check scheduler (contract C-C)", () => {
  it("debounces: one run 2 seconds after the last change, not one per change", async () => {
    const project = new ManualKind("project", { files: ["**/*.arb"] });
    const { s, timers } = make([project.def]);
    s.request("prereq", "test");
    await flush();
    // Three saves at 0, 1000 and 1500 ms, as a formatter or a branch switch makes them.
    s.watch.changed(path.join(FOLDER, "lib", "app_de.arb"));
    timers.advance(1000);
    s.watch.changed(path.join(FOLDER, "lib", "app_fr.arb"));
    timers.advance(500);
    s.watch.changed(path.join(FOLDER, "lib", "app_it.arb"));
    timers.advance(1999);
    await flush();
    assert.equal(project.runs, 0, "still waiting 2 s after the last change");
    timers.advance(1);
    await flush();
    assert.equal(project.runs, 1);
  });

  it("changes in ignored folders, outside the project or not matching a pattern start nothing", async () => {
    const project = new ManualKind("project", { files: ["**/*.arb"] });
    const { s, timers } = make([project.def]);
    s.request("prereq", "test");
    await flush();
    s.watch.changed(path.join(FOLDER, "build", "app.arb"));
    s.watch.changed(path.join(FOLDER, ".git", "index"));
    s.watch.changed(path.resolve("elsewhere", "app.arb"));
    s.watch.changed(path.join(FOLDER, "lib", "main.dart"));
    timers.advance(5000);
    await flush();
    assert.equal(project.runs, 0);
  });

  it("a suspended watch drops changes until the run lets go", async () => {
    const project = new ManualKind("project", { files: ["**/*.arb"] });
    const { s, timers } = make([project.def]);
    s.request("prereq", "test");
    await flush();
    const hold = s.suspendWatch();
    s.watch.changed(path.join(FOLDER, "a.arb"));
    timers.advance(5000);
    await flush();
    assert.equal(project.runs, 0);
    hold.dispose();
    hold.dispose();
    s.watch.changed(path.join(FOLDER, "a.arb"));
    timers.advance(2000);
    await flush();
    assert.equal(project.runs, 1);
  });

  it("coalesces: triggers during a run give exactly one more run at its end", async () => {
    const project = new ManualKind("project");
    const { s } = make([project.def]);
    s.request("prereq", "test");
    await flush();
    s.request("project", "a");
    await flush();
    s.request("project", "b");
    s.request("project", "c");
    s.request("project", "d");
    assert.equal(project.runs, 1);
    assert.ok(s.isRunning("project"));
    project.resolve();
    await flush();
    assert.equal(project.runs, 2);
    project.resolve();
    await flush();
    assert.equal(project.runs, 2);
    assert.ok(!s.isRunning("project"));
  });

  // The activity line's start time exists only while the kind runs, and leaves with the run.
  it("runningSince gives the run's start while it runs and nothing after", async () => {
    const project = new ManualKind("project");
    const { s, timers } = make([project.def]);
    s.request("prereq", "test");
    await flush();
    s.request("project", "a");
    await flush();
    assert.equal(s.runningSince("project"), new Date(timers.now).toISOString());
    project.resolve();
    await flush();
    assert.equal(s.runningSince("project"), null);
  });

  // Regression: a sibling's envelope rewritten during every long check queued the next check, so the
  // sidebar spinners never stopped. Such a change now marks the result stale and runs nothing more.
  it("a .saropa/ change during a run marks the kind stale instead of queueing a rerun", async () => {
    const project = new ManualKind("project", { files: ["**/*.arb", ".saropa/diagnostics/*.json"] });
    const { s, timers } = make([project.def]);
    s.request("prereq", "test");
    await flush();
    s.request("project", "start");
    await flush();
    timers.advance(1000);
    s.watch.changed(path.join(FOLDER, ".saropa", "diagnostics", "lints.json"));
    timers.advance(2000);
    await flush();
    project.resolve();
    await flush();
    assert.equal(project.runs, 1, "no run queued by the suite file");
    assert.ok(!s.isRunning("project"));
    // The change came after the run started, so the result may not hold it: the next open reruns.
    assert.ok(s.isStale("project"));
  });

  it("a project file changed during a run still queues one more run", async () => {
    const project = new ManualKind("project", { files: ["**/*.arb", ".saropa/diagnostics/*.json"] });
    const { s, timers } = make([project.def]);
    s.request("prereq", "test");
    await flush();
    s.request("project", "start");
    await flush();
    // A suite file and a translation file in one batch: the translation file wins.
    s.watch.changed(path.join(FOLDER, ".saropa", "diagnostics", "lints.json"));
    s.watch.changed(path.join(FOLDER, "lib", "app_de.arb"));
    timers.advance(2000);
    await flush();
    project.resolve();
    await flush();
    assert.equal(project.runs, 2);
  });

  it("the project check does not watch Saropa Lints' envelope, nor this tool's own", () => {
    for (const file of [".saropa/diagnostics/lints.json", ".saropa/diagnostics/translate.json"]) {
      assert.ok(!matchesAny(file, TRANSLATION_FILES), file);
    }
    assert.ok(isSuiteFile(".SAROPA/diagnostics/lints.json"));
    assert.ok(!isSuiteFile(".saropa/translate/config.yaml"));
  });

  it("nothing runs before the prerequisite check passed; waiting kinds run when it does", async () => {
    const project = new ManualKind("project");
    const missing = prereqData({ state: "no_python", python: { found: false, version: null, path: null, ok: false, command: ["py"] } });
    const { s, setPre } = make([project.def], {}, missing);
    s.request("project", "open");
    await flush();
    assert.equal(project.runs, 0, "Python missing: the screen shows the card, no spinner");
    assert.equal((s.get("prereq")!.data as PrereqData).state, "no_python");
    setPre(prereqData());
    s.focus();
    await flush();
    assert.equal(project.runs, 1, "the window came back with Python installed");
  });

  it("kinds that read the project do not run with no folder open", async () => {
    const project = new ManualKind("project");
    const pc = new ManualKind("pc", {}, false);
    const { s } = make([project.def, pc.def], {}, prereqData({ state: "no_folder", folder: { open: false, path: null } }));
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    s.request("pc", "t");
    await flush();
    assert.equal(project.runs, 0);
    assert.equal(pc.runs, 1);
  });

  it("`after` reruns a kind when another one succeeds (history after project)", async () => {
    const project = new ManualKind("project");
    const history = new ManualKind("history", { after: ["project"] });
    const { s } = make([project.def, history.def]);
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    await flush();
    project.resolve();
    await flush();
    assert.equal(history.runs, 1);
    project.reject(new Error("unused"));
  });

  it("a failure keeps the last good data, says one line and writes the failure log (choice C6)", async () => {
    const project = new ManualKind("project");
    const history = new ManualKind("history", { after: ["project"] });
    const { s, logs } = make([project.def, history.def]);
    const results: CheckResult[] = [];
    s.onResult((r) => results.push(r));
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    await flush();
    project.resolve({ broken: 3 });
    await flush();
    history.resolve();
    s.request("project", "again");
    await flush();
    project.reject(new Error("KeyError: de\nmore detail"));
    await flush();
    const r = s.get("project")!;
    assert.equal(r.ok, false);
    assert.equal(r.data, null);
    assert.deepEqual(r.lastGood?.data, { broken: 3 });
    // The good run's start is kept with its data: a reader tells by it whether the run saw a later write.
    assert.ok(r.lastGood?.startedAt);
    // Not a CheckFailed: its words are code wording, so the screen gets the fixed line.
    // A failure with no named cause says what failed and what to do (it said only "The check did not finish." before).
    assert.deepEqual(r.error, { line: "Project texts did not finish because of an internal error. Open [the log](log:last) for the details, then press Refresh to run it again.", log: "reports/project.log" });
    assert.equal(logs.length, 1);
    assert.ok(logs[0].includes("KeyError: de"), "the raw error reaches the log");
    assert.equal(history.runs, 1, "a failed check does not start its followers");
    assert.ok(results.some((x) => x.kind === "project" && !x.ok));
  });

  it("a failure that still produced something keeps it as `partial` beside the error", async () => {
    const project = new ManualKind("project");
    const { s } = make([project.def]);
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    await flush();
    // The project check's failed document: settings notes made although a file did not load.
    project.reject(new CheckFailed("A translation file cannot be read.", "detail", { settings_notes: [{ rule_id: "x" }] }));
    await flush();
    const r = s.get("project")!;
    assert.equal(r.ok, false);
    assert.deepEqual(r.partial, { settings_notes: [{ rule_id: "x" }] });
    assert.equal(r.error?.line, "A translation file cannot be read.");
    // A plain failure has no partial result at all.
    s.request("project", "again");
    await flush();
    project.reject(new Error("boom"));
    await flush();
    assert.equal(s.get("project")!.partial, undefined);
  });

  it("a kind not built yet stores nothing and writes no log", async () => {
    const stub: CheckDefinition = { kind: "bench", triggers: {}, needsFolder: false, run: () => Promise.reject(new NotBuiltError("bench")) };
    const { s, logs } = make([stub]);
    s.request("prereq", "t");
    await flush();
    s.request("bench", "t");
    await flush();
    assert.equal(s.get("bench"), null);
    assert.equal(logs.length, 0);
  });

  it("stale rules: fresh results are kept on open; a file change or age makes them stale", async () => {
    const project = new ManualKind("project", { files: ["**/*.arb"] });
    const pc = new ManualKind("pc", { maxAgeMs: 1000 }, false);
    const { s, timers } = make([project.def, pc.def]);
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    s.request("pc", "t");
    await flush();
    project.resolve();
    pc.resolve();
    await flush();
    timers.advance(10);
    s.requestIfStale("project", "open");
    s.requestIfStale("pc", "open");
    await flush();
    assert.equal(project.runs, 1);
    assert.equal(pc.runs, 1);
    s.watch.changed(path.join(FOLDER, "x.arb"));
    timers.advance(2000);
    await flush();
    assert.equal(project.runs, 2, "the change itself reran it");
    project.resolve();
    timers.advance(1000);
    await flush();
    s.requestIfStale("pc", "open");
    await flush();
    assert.equal(pc.runs, 2, "older than its maxAgeMs");
  });

  it("a file only another kind watches leaves this kind fresh on open", async () => {
    // Fix: one change time for all kinds made a sibling's file rerun the project check on every tab switch.
    const project = new ManualKind("project", { files: ["**/*.arb"] });
    const conf = new ManualKind("projconf", { files: ["l10n.yaml"] });
    const { s, timers } = make([project.def, conf.def]);
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    s.request("projconf", "t");
    await flush();
    project.resolve();
    conf.resolve();
    await flush();
    timers.advance(10);
    s.watch.changed(path.join(FOLDER, "l10n.yaml"));
    timers.advance(2000);
    await flush();
    conf.resolve();
    await flush();
    s.requestIfStale("project", "open");
    await flush();
    assert.equal(project.runs, 1, "l10n.yaml is not one of the project check's files");
    assert.equal(conf.runs, 2);
  });

  it("a failed result is not rerun on every tab open, only after the retry wait", async () => {
    // Fix: each tab switch reran a failing check and wrote one more failure log.
    const project = new ManualKind("project");
    const { s, timers, logs } = make([project.def]);
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    await flush();
    project.reject(new Error("boom"));
    await flush();
    for (let i = 0; i < 5; i += 1) {
      timers.advance(1000);
      s.requestIfStale("project", "open");
      await flush();
    }
    assert.equal(project.runs, 1);
    assert.equal(logs.length, 1);
    timers.advance(FAILED_RETRY_MS);
    s.requestIfStale("project", "open");
    await flush();
    assert.equal(project.runs, 2, "tried again once the wait is over");
    // Refresh (request) never waits.
    project.reject(new Error("boom"));
    await flush();
    s.request("project", "refresh");
    await flush();
    assert.equal(project.runs, 3);
    project.resolve();
  });

  it("a result for a project that is no longer open is thrown away", async () => {
    const project = new ManualKind("project");
    const { s } = make([project.def]);
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    await flush();
    s.projectChanged();
    project.resolve({ old: true });
    await flush();
    assert.equal(s.get("project"), null);
  });

  it("progress reaches listeners and stops with null at the end", async () => {
    let report: ((e: { step: string; label: string }) => void) | null = null;
    const def: CheckDefinition = { kind: "project", triggers: {}, run: (ctx) => {
      report = ctx.progress;
      return new Promise((resolve) => setImmediate(() => resolve(1)));
    } };
    const seen: (string | null)[] = [];
    const { s } = make([def], { context: (_k, progress) => ({ progress }) as unknown as CheckContext });
    s.onProgress((kind, e) => { if (kind === "project") { seen.push(e ? e.label : null); } });
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    report!({ step: "", label: "Reading German" });
    assert.equal(s.progress("project")?.label, "Reading German");
    await flush();
    assert.deepEqual(seen, ["Reading German", null]);
  });

  it("a declared step is kept with its start time and leaves with the run", async () => {
    let declare: ((s: { id: string; index: number; total: number }) => void) | undefined;
    let finish: (() => void) | undefined;
    const def: CheckDefinition = { kind: "project", triggers: {}, run: (ctx) => {
      declare = ctx.step;
      return new Promise((resolve) => { finish = () => resolve(1); });
    } };
    const { s, timers } = make([def]);
    let redraws = 0;
    s.onProgress((kind) => { if (kind === "project") { redraws += 1; } });
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    await flush();
    assert.equal(s.step("project"), null);
    timers.now += 5000;
    declare!({ id: "bad_translations", index: 2, total: 2 });
    const step = s.step("project")!;
    assert.deepEqual({ id: step.id, index: step.index, total: step.total }, { id: "bad_translations", index: 2, total: 2 });
    // The step's clock is the scheduler's own, the one the run's start time came from.
    assert.equal(Date.parse(step.since) - Date.parse(s.runningSince("project")!), 5000);
    assert.ok(redraws >= 1);
    finish!();
    await flush();
    assert.equal(s.step("project"), null);
  });

  it("repeating kinds run only while visible", async () => {
    const engines = new ManualKind("engines", { everyMs: 600_000 }, false);
    const { s, timers } = make([engines.def]);
    s.request("prereq", "t");
    await flush();
    s.setVisible(["engines"]);
    timers.advance(600_000);
    await flush();
    assert.equal(engines.runs, 1);
    engines.resolve();
    await flush();
    s.setVisible([]);
    timers.advance(3_000_000);
    await flush();
    assert.equal(engines.runs, 1);
  });

  it("fixture mode: nothing runs, results come from the fixture", async () => {
    const project = new ManualKind("project");
    const frozen = new Map<CheckKind, CheckResult>([["project", { kind: "project", at: "2026-01-01T00:00:00Z", ok: true, data: 7, lastGood: null }]]);
    const { s } = make([project.def], { frozen });
    s.start();
    s.request("project", "t");
    await flush();
    assert.equal(project.runs, 0);
    assert.equal(s.get("project")?.data, 7);
  });

  it("results go to the cache and are read back from it", async () => {
    const store = new Map<string, string>();
    const cache = new CheckCache({ read: (f) => store.get(f) ?? null, write: (f, b) => { store.set(f, b); } }, () => "D", () => FOLDER);
    const project = new ManualKind("project");
    const { s } = make([project.def], { cache });
    s.request("prereq", "t");
    await flush();
    s.request("project", "t");
    await flush();
    project.resolve({ cached: true });
    await flush();
    const file = cacheFile("D", FOLDER, "project");
    assert.ok(file.includes(path.join("ui-cache", projectHash(FOLDER))));
    assert.ok(store.has(file));
    const again = make([new ManualKind("project").def], { cache }).s;
    assert.deepEqual(again.get("project")?.data, { cached: true });
    store.set(file, "{damaged");
    assert.equal(new CheckCache({ read: (f) => store.get(f) ?? null, write: () => undefined }, () => "D", () => FOLDER).read("project"), null);
  });

  // Owner report (contacts): the 0.6.0 build read back the 0.5.0 build's failed count and showed it as its own.
  it("a result of another build is not read back; the same build reads its own", () => {
    const store = new Map<string, string>();
    const fsx = { read: (f: string) => store.get(f) ?? null, write: (f: string, b: string) => { store.set(f, b); } };
    const result = { kind: "flutter" as const, at: "2026-12-05T18:14:08Z", ok: true, data: { planError: "cap" }, lastGood: null };
    assert.equal(new CheckCache(fsx, () => "D", () => FOLDER, "0.5.0:1").write(result), true);
    assert.equal(new CheckCache(fsx, () => "D", () => FOLDER, "0.6.0:2").read("flutter"), null, "a newer build counts afresh");
    assert.deepEqual(new CheckCache(fsx, () => "D", () => FOLDER, "0.5.0:1").read("flutter")?.data, { planError: "cap" });
    // A cache file from before builds were stamped is not read by a build that knows its stamp either.
    store.set(cacheFile("D", FOLDER, "flutter"), JSON.stringify(result));
    assert.equal(new CheckCache(fsx, () => "D", () => FOLDER, "0.6.0:2").read("flutter"), null);
  });

  it("the project hash ignores case and a trailing separator on Windows, and has a name for no project", () => {
    assert.equal(projectHash(null), "no-project");
    if (process.platform === "win32") {
      assert.equal(projectHash("C:\\Src\\App\\"), projectHash("c:\\src\\app"));
    }
    assert.match(projectHash(FOLDER), /^[0-9a-f]{16}$/);
  });

  it("every check kind has exactly one definition", () => {
    assert.deepEqual(KINDS.map((k) => k.kind), [...CHECK_KINDS]);
  });
});

describe("prerequisite kind (plan 4.2)", () => {
  const exec = (r: Partial<CliResult>) => () => Promise.resolve({ code: 0, stdout: "", stderr: "", json: null, reason: "exit", ...r } as CliResult);
  const ctx = (over: Partial<CheckContext>): CheckContext => ({
    project: { name: "app", folder: FOLDER }, repo: "T", data: "D", python: ["py", "-3"],
    cli: () => Promise.reject(new Error("not used")), exec: exec({ stdout: '{"v": [3, 12, 1], "exe": "C:\\\\py.exe"}\n' }),
    exists: () => true, progress: () => undefined, previous: null, ...over,
  });

  it("versions: 3.11 and newer pass", () => {
    assert.ok(versionOk([3, 11, 0]));
    assert.ok(versionOk([3, 14]));
    assert.ok(versionOk([4, 0]));
    assert.ok(!versionOk([3, 9, 18]));
    assert.ok(!versionOk([2, 7]));
    assert.equal(parseProbe("Python was not found"), null);
    assert.deepEqual(parseProbe('noise\n{"v": [3, 11, 2], "exe": "x"}'), { version: [3, 11, 2], exe: "x" });
  });

  it("all present is ok", async () => {
    const d = await runPrereq(ctx({}));
    assert.equal(d.state, "ok");
    assert.equal(d.python.version, "3.12.1");
    assert.equal(d.python.path, "C:\\py.exe");
  });

  it("card order: no Python, old Python, no tool files, no folder", async () => {
    assert.equal((await runPrereq(ctx({ exec: exec({ reason: "spawn", code: null }) }))).state, "no_python");
    assert.equal((await runPrereq(ctx({ exec: exec({ code: 9009 }) }))).state, "no_python");
    assert.equal((await runPrereq(ctx({ exec: exec({ stdout: '{"v":[3,9,1],"exe":"p"}' }) }))).state, "old_python");
    assert.equal((await runPrereq(ctx({ exists: () => false }))).state, "no_tool");
    assert.equal((await runPrereq(ctx({ repo: null }))).state, "no_tool");
    assert.equal((await runPrereq(ctx({ project: null }))).state, "no_folder");
  });
});

describe("check child", () => {
  it("parses stdout JSON, hands on progress and keeps other stderr lines", async () => {
    const fake = new FakeSpawn();
    const seen: string[] = [];
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: { A: "1" }, timeoutMs: 60_000, progress: (e) => seen.push(e.label) });
    fake.last.child.err('saropa-progress: {"v":1,"label":"Reading German","done":1,"total":2}\nwarn\n').out('{"schema":"x"}').close(0);
    const r = await done;
    assert.deepEqual(r.json, { schema: "x" });
    assert.equal(r.stderr, "warn");
    assert.equal(r.reason, "exit");
    assert.deepEqual(seen, ["Reading German"]);
    assert.deepEqual(fake.last.options.stdio, ["ignore", "pipe", "pipe"]);
  });

  it("joins an answer that arrives in many pieces", async () => {
    const fake = new FakeSpawn();
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: {}, timeoutMs: 60_000, progress: () => undefined });
    fake.last.child.out('{"rows":[');
    for (let i = 0; i < 5000; i += 1) {
      fake.last.child.out("1,");
    }
    fake.last.child.out("1]}").close(0);
    const r = await done;
    assert.equal((r.json as { rows: number[] }).rows.length, 5001);
  });

  it("stops a command that prints more than the cap and hands on none of its output", async () => {
    const fake = new FakeSpawn();
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: {}, timeoutMs: 60_000, progress: () => undefined, maxOutput: 10 });
    fake.last.child.out("123456").out("789012").out("more");
    const r = await done;
    assert.equal(fake.last.child.killed, true);
    assert.equal(r.reason, "exit");
    assert.equal(r.code, null);
    assert.equal(r.stdout, "");
    assert.equal(r.json, null);
    assert.match(r.stderr, /more than 10 characters/);
  });

  // Owner report 2026-12-08: Review spun on "Checking stored texts against newer checks" with no end. A command
  // that never answers must end as a timeout and be stopped, so the step fails visibly instead of hanging.
  it("a command that never answers ends as a timeout and is stopped", async () => {
    const fake = new FakeSpawn();
    const done = runCheckChild(fake.spawn, "py", ["x"], { cwd: "C", env: {}, timeoutMs: 20, progress: () => undefined });
    // Nothing is printed and the child never closes: only the time limit can end it.
    const r = await done;
    assert.equal(r.reason, "timeout");
    assert.equal(r.code, null);
    assert.equal(fake.last.child.killed, true);
  });

  it("every child result carries its command, folder, duration, last step and the last 20 stderr lines (secrets removed)", async () => {
    const fake = new FakeSpawn();
    const done = runCheckChild(fake.spawn, "py", ["translate.py", "health", "D:\\p"], { cwd: "D:\\tool", env: {}, timeoutMs: 60_000, progress: () => undefined });
    const noise = Array.from({ length: 30 }, (_v, i) => `step ${i}`).join("\n");
    fake.last.child.err(`${noise}\nsaropa-progress: {"v":1,"label":"Reading German","done":3,"total":9}\napi_key=abcdefgh12345678\n`).close(2);
    const r = await done;
    assert.equal(r.diag?.command, "py translate.py health D:\\p");
    assert.equal(r.diag?.cwd, "D:\\tool");
    assert.equal(r.diag?.lastStep, "Reading German (3 of 9)");
    assert.equal(r.diag?.stderrLines.length, 20);
    assert.equal(r.diag?.stderrLines[19], "api_key=[removed]");
    assert.ok((r.diag?.durationMs ?? -1) >= 0);
  });

  it("a timeout names the stop in diag and logs command, folder, pid, step and output", async () => {
    const fake = new FakeSpawn();
    const done = runCheckChild(fake.spawn, "py", ["D:\\tool\\translate.py", "health", "D:\\p"], { cwd: "D:\\tool", env: {}, timeoutMs: 20, progress: () => undefined });
    fake.last.child.err('saropa-progress: {"v":1,"label":"Reading German","done":1,"total":2}\n');
    const r = await done;
    assert.equal(r.reason, "timeout");
    assert.equal(r.diag?.signal, "ended by the extension at the time limit");
    const lines = cliDiagLines("project", ["D:\\tool\\translate.py", "health", "D:\\p"], r);
    assert.match(lines[0], /^check project: health command: py D:\\tool\\translate\.py health D:\\p$/);
    assert.equal(lines[1], "check project: health cwd: D:\\tool");
    assert.match(lines[2], /child pid .*exit none, signal ended by the extension at the time limit, ran \d+\.\d s/);
    assert.equal(lines[3], "check project: health last step: Reading German (1 of 2)");
    // A good exit or a normal "found texts" exit 1 adds nothing.
    assert.deepEqual(cliDiagLines("project", ["health"], { ...r, reason: "exit", code: 0 }), []);
    assert.deepEqual(cliDiagLines("project", ["health"], { ...r, reason: "exit", code: 1 }), []);
    assert.deepEqual(cliDiagLines("project", ["health"], { ...r, diag: undefined }), []);
    assert.equal(stepText(null), undefined);
  });

  it("the failure log block lists the command, folder, pid, exit, signal, duration, step and tail", () => {
    const text = diagBlock("project", { command: "py x", cwd: "D:\\t", pid: 7, durationMs: 1500, lastStep: "Reading", stderrLines: ["a", "b"], exitCode: 2 }, new Date(0));
    assert.match(text, /Command: py x\nWorking folder: D:\\t\nChild process id: 7\nExit code: 2\nSignal: none\nRan for: 1\.5 s\nLast step reported: Reading\nLast 2 stderr lines:\n  a\n  b\n/);
  });

  it("a kind whose command times out stops its spinner, logs the command and stores a failure", async () => {
    const logs: string[] = [];
    const marks: string[] = [];
    const timedOut: CliResult = { code: null, stdout: "", stderr: "", json: null, reason: "timeout" };
    // A Review-like kind: its one command hangs until the time limit, and the kind fails on that answer.
    const def: CheckDefinition = { kind: "review", needsFolder: true, triggers: {}, run: async (ctx) => {
      const r = await ctx.cli(["levels", "preview", "D:\\src\\proj"]);
      throw new CheckFailed(r.reason === "timeout" ? "The tool did not answer." : "other");
    } };
    const progress: (string | null)[] = [];
    const { s } = make([def], {
      context: () => ({ cli: async () => timedOut } as unknown as CheckContext),
      log: (line) => logs.push(line),
      mark: (text) => marks.push(text),
    });
    s.onProgress((kind, e) => { if (kind === "review") { progress.push(e ? e.label : null); } });
    s.request("prereq", "test");
    await flush();
    s.request("review", "test");
    await flush();
    assert.equal(s.isRunning("review"), false);
    // The spinner's last word is "stopped" (null), never a step left on screen.
    assert.equal(progress[progress.length - 1], null);
    const result = s.get("review")!;
    assert.equal(result.ok, false);
    // A check timeout carries its own what/why/what-to-do line instead of the run-style "timeout" cause card, which
    // says "the run" and "the button" and would repeat the line.
    assert.equal(result.error?.cause, undefined);
    assert.match(result.error?.line ?? "", /took longer than 10 minutes and was stopped/);
    // Start of the check and of the command, how it ended, why, and the check's failure; in that order.
    assert.deepEqual(logs.filter((l) => l.includes("check review")), [
      "check review: started (test)",
      "check review: levels preview started",
      "check review: levels preview timeout in 0.0 s",
      "Warning: check review: levels preview did not answer within the time limit and was stopped",
      "Error: check review failed: The tool did not answer.",
    ]);
    assert.deepEqual(marks.filter((m) => m.includes("review")), ["check review started", "check review failed"]);
  });

  it("the command log line names the subcommand and how it ended, never a path", () => {
    const r: CliResult = { code: 1, stdout: "", stderr: "", json: null, reason: "exit" };
    assert.equal(cliLogLine("review", ["T\\scripts\\translate.py", "levels", "preview", "D:/src/x", "--format", "json"], r, 2500),
      "check review: levels preview exit 1 in 2.5 s");
  });

  it("a failed command logs the end of its error output without secrets; exit 0 adds nothing", () => {
    const stderr = Array.from({ length: 12 }, (_v, i) => `line ${i}`).concat("api_key=abcdefgh12345678").join("\n");
    const failed: CliResult = { code: 2, stdout: "", stderr, json: null, reason: "exit" };
    const lines = cliTroubleLines("review", ["levels", "list"], failed);
    assert.equal(lines.length, 9);
    assert.equal(lines[0], "Warning: check review: levels list stopped with an error (code 2)");
    assert.equal(lines[1], "check review: levels list stderr: line 5");
    assert.equal(lines[8], "check review: levels list stderr: api_key=[removed]");
    // Exit 1 is a normal answer of several commands: no warning.
    assert.deepEqual(cliTroubleLines("review", ["levels", "list"], { ...failed, code: 1, stderr: "" }), []);
    assert.deepEqual(cliTroubleLines("review", ["levels", "list"], { ...failed, code: 0 }), []);
    assert.deepEqual(cliTroubleLines("review", ["levels", "list"], { ...failed, reason: "spawn", stderr: "" }),
      ["Error: check review: levels list could not start"]);
  });
});

describe("app files check follows the project check", () => {
  // Fix: a repair or translation run pauses the file watch and asks only for the project check at its end, so the
  // comparison with the app's files was never read again after the run that changed them.
  it("runs again after each project check, with no file change", async () => {
    const project = new ManualKind("project");
    const appFiles = new ManualKind("app_files", appFilesKind.triggers);
    const { s } = make([project.def, appFiles.def]);
    s.request("prereq", "test");
    await flush();
    const before = appFiles.runs;
    // What the run service asks for when a writing run ends.
    s.request("project", "run ended");
    await flush();
    project.resolve();
    await flush();
    assert.equal(appFiles.runs, before + 1);
  });
});

describe("focus gate and in-flight lock", () => {
  const MIN = 60_000;
  /** A file store with exclusive create, shared by the windows of one test. */
  function store() {
    const files = new Map<string, string>();
    return { files, fsx: {
      read: (f: string) => files.get(f) ?? null,
      write: (f: string, b: string) => { files.set(f, b); },
      create: (f: string, b: string) => { if (files.has(f)) { return false; } files.set(f, b); return true; },
      remove: (f: string) => { files.delete(f); },
      rename: (a: string, b: string) => { const v = files.get(a); if (v === undefined) { return false; } files.delete(a); files.set(b, v); return true; },
    } };
  }
  const env = (pid: number, alive: (p: number) => boolean = () => true, now = () => 0) => ({ pid, alive, now });

  it("a background window runs no start-up check until it is focused", async () => {
    const pc = new ManualKind("project", { startup: true, maxAgeMs: MIN }, false);
    let focused = false;
    const { s } = make([pc.def], { focused: () => focused });
    s.start();
    await flush();
    assert.equal(pc.runs, 0);
    assert.equal(s.deferred("project"), true, "neutral note shown only while no result exists");
    focused = true;
    s.focus();
    await flush();
    assert.equal(pc.runs, 1, "first focus runs it");
    assert.equal(s.deferred("project"), false);
  });

  it("a window in front still runs start-up checks", async () => {
    const k = new ManualKind("project", { startup: true }, false);
    const { s } = make([k.def], { focused: () => true });
    s.start();
    await flush();
    assert.equal(k.runs, 1);
  });

  it("a second window waits for the lock holder's result instead of running", async () => {
    const { fsx } = store();
    const open = (pid: number) => {
      const k = new ManualKind("engines", { startup: true, maxAgeMs: 5 * MIN }, false);
      k.def.machineWide = () => true;
      const timers = new FakeTimers();
      const { s } = make([k.def], { cache: new CheckCache(fsx, () => "D", () => "f", null, env(pid)), timers, now: () => new Date(timers.now) });
      return { s, k, timers };
    };
    const a = open(1);
    const b = open(2);
    a.s.request("prereq", "t");
    b.s.request("prereq", "t");
    await flush();
    a.s.request("engines", "t");
    b.s.request("engines", "t");
    await flush();
    assert.equal(a.k.runs, 1);
    assert.equal(b.k.runs, 0, "held by the first window");
    a.k.resolve({ from: "a" });
    await flush();
    b.timers.advance(3000);
    await flush();
    assert.equal(b.k.runs, 0, "took the shared result");
    assert.deepEqual(b.s.get("engines")?.data, { from: "a" });
  });

  it("a lock whose process is gone, or that is too old, is taken over", () => {
    const { files, fsx } = store();
    const dead = new CheckCache(fsx, () => "D", () => "f", null, env(1));
    assert.equal(dead.tryLock("pc"), "got");
    assert.ok(files.has(lockFile("D", "pc")));
    assert.equal(new CheckCache(fsx, () => "D", () => "f", null, env(2)).tryLock("pc"), "held");
    assert.equal(new CheckCache(fsx, () => "D", () => "f", null, env(2, (p) => p !== 1)).tryLock("pc"), "got", "dead pid");
    assert.equal(new CheckCache(fsx, () => "D", () => "f", null, env(3, () => true, () => LOCK_MISSED_BEAT_MS + 1)).tryLock("pc"), "got", "old lock");
    // Only the owner removes a lock.
    new CheckCache(fsx, () => "D", () => "f", null, env(9)).unlock("pc");
    assert.ok(files.has(lockFile("D", "pc")));
    new CheckCache(fsx, () => "D", () => "f", null, env(3)).unlock("pc");
    assert.equal(files.has(lockFile("D", "pc")), false);
  });

  it("two windows that see the same stale lock: exactly one takes it (atomic rename, no double removal)", () => {
    const { files, fsx } = store();
    new CheckCache(fsx, () => "D", () => "f", null, env(1)).tryLock("pc");
    // Both windows run later, when the first window's lock is past its missed heartbeats.
    const late = () => LOCK_MISSED_BEAT_MS + 1;
    const a = new CheckCache(fsx, () => "D", () => "f", null, env(2, () => true, late));
    const b = new CheckCache(fsx, () => "D", () => "f", null, env(3, () => true, late));
    assert.equal(a.tryLock("pc"), "got");
    // b read the lock as stale a moment ago, but a's fresh lock is now there: b must not remove it.
    assert.equal(b.tryLock("pc"), "held");
    assert.equal(JSON.parse(files.get(lockFile("D", "pc"))!).pid, 2);
    assert.equal([...files.keys()].filter((k) => k.endsWith(".stale")).length, 0, "no stale leftovers");
  });

  it("a heartbeat keeps a long check's lock alive; a lock whose heartbeat stopped is taken over", () => {
    const { fsx } = store();
    let now = 0;
    const owner = new CheckCache(fsx, () => "D", () => "f", null, { pid: 1, alive: () => true, now: () => now });
    owner.tryLock("pc");
    // 30 minutes of a healthy long check, beating every interval: never stale.
    for (let i = 0; i < 120; i += 1) {
      now += LOCK_HEARTBEAT_MS;
      owner.touch("pc");
    }
    assert.equal(new CheckCache(fsx, () => "D", () => "f", null, { pid: 2, alive: () => true, now: () => now }).tryLock("pc"), "held");
    // The owner stops beating (hung): another window takes over after the missed beats.
    now += LOCK_MISSED_BEAT_MS + 1;
    assert.equal(new CheckCache(fsx, () => "D", () => "f", null, { pid: 2, alive: () => true, now: () => now }).tryLock("pc"), "got");
    // A window never refreshes a lock that is not its own.
    owner.touch("pc");
    assert.equal(new CheckCache(fsx, () => "D", () => "f", null, { pid: 3, alive: () => true, now: () => now }).tryLock("pc"), "held");
  });

  it("an explicit Refresh that waited on another window's lock runs fresh instead of taking the shared result", async () => {
    const { fsx } = store();
    const open = (pid: number) => {
      const k = new ManualKind("engines", { startup: true, maxAgeMs: 5 * MIN }, false);
      k.def.machineWide = () => true;
      const timers = new FakeTimers();
      const { s } = make([k.def], { cache: new CheckCache(fsx, () => "D", () => "f", null, env(pid)), timers, now: () => new Date(timers.now) });
      return { s, k, timers };
    };
    const a = open(1);
    const b = open(2);
    a.s.request("prereq", "t");
    b.s.request("prereq", "t");
    await flush();
    a.s.request("engines", "t");
    b.s.request("engines", "refresh");
    await flush();
    assert.equal(b.k.runs, 0, "held by the first window");
    a.k.resolve({ from: "a" });
    await flush();
    b.timers.advance(3000);
    await flush();
    assert.equal(b.k.runs, 1, "the explicit refresh ran its own check");
  });

  it("the running owner's lock is refreshed on the heartbeat timer and the timer stops when the run ends", async () => {
    const { files, fsx } = store();
    const k = new ManualKind("engines", { startup: true, maxAgeMs: 5 * MIN }, false);
    k.def.machineWide = () => true;
    const timers = new FakeTimers();
    let now = 0;
    const cache = new CheckCache(fsx, () => "D", () => "f", null, { pid: 1, alive: () => true, now: () => now });
    const { s } = make([k.def], { cache, timers, now: () => new Date(timers.now) });
    s.request("prereq", "t");
    await flush();
    s.request("engines", "t");
    await flush();
    now = 5 * MIN;
    timers.advance(LOCK_HEARTBEAT_MS);
    assert.equal(JSON.parse(files.get(lockFile("D", "engines"))!).at, 5 * MIN);
    k.resolve({ x: 1 });
    await flush();
    assert.equal(files.has(lockFile("D", "engines")), false);
  });
});
