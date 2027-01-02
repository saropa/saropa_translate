/*
 * Translate > Activity (plans/history/2026.12/2026.12.13/activity_page_and_queue.md section 3): the controller (one list from this window's runs
 * and the background helper's jobs, Now / Waiting / Finished today, the helper controls with their extra fields,
 * Resume Line, the log beside the list) and the screen script in the fake DOM (rows kept by id and changed in place,
 * controls by message, the tail timer).
 *
 * Isolation: logs are written under a fresh temporary folder; no process is started and no project is read.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { after, describe, it } from "node:test";

import { RunState } from "../../src/screens/protocol";
import { TabContext } from "../../src/screens/tab";
import { ActivityView, FINISHED_SHOWN, MEMORY_STATES, activityView, controller, memoryLine } from "../../src/screens/tabs/activity";
import { JobRow } from "../../src/types";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, t } from "./helpers";

/** Every temporary folder made here, removed after the tests. */
const made: string[] = [];
after(() => made.forEach((dir) => fs.rmSync(dir, { recursive: true, force: true })));

/** A log file with the given text in a fresh temporary folder. */
function logFile(text: string): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "saropa-activity-"));
  made.push(dir);
  const file = path.join(dir, "run.log");
  fs.writeFileSync(file, text, "utf8");
  return file;
}

/** A helper job row (jobs.v2) with the given fields. */
function job(over: Partial<JobRow>): JobRow {
  return {
    job_id: "j1", state: "queued", project: "my_app", locale: null, priority: 0, position: 0, done: 0, failed: 0, total: 0,
    cause: null, updated_at: "2026-12-13T10:00:00Z", kind: "translate", label: "Translate 3 languages",
    consent: { by: "click", at: "2026-12-13T09:00:00Z" }, ...over,
  } as JobRow;
}

/** A window run with the given fields. */
function run(over: Partial<RunState>): RunState {
  return { id: "r1", tab: "translate", label: "Translating German", phase: "running", ...over } as RunState;
}

/** A fake context over the given runs and jobs that records job actions and redraws. */
function rig(o: { runs?: RunState[]; jobs?: JobRow[]; ended?: JobRow[]; runLog?: string; helper?: boolean; memory?: unknown; logFolders?: string[] }) {
  const actions: [string, string, Record<string, unknown> | undefined][] = [];
  let redraws = 0;
  const ctx = {
    t, tab: "activity" as const, project: { name: "my_app", folder: path.resolve("my_app") }, dev: false, translation: true,
    option: () => false, check: () => null, requestCheck: () => undefined,
    run: () => Promise.reject(new Error("no runs on this tab")),
    askConfirm: () => "c1", confirmData: () => null, clicked: true,
    ref: (file: string) => `ref:${path.basename(file)}`,
    refresh: () => { redraws += 1; },
    memory: {} as Record<string, unknown>,
    log: () => undefined,
    allRuns: () => o.runs ?? [],
    runLog: () => o.runLog ?? null,
    logFolders: () => o.logFolders ?? [],
    jobs: () => o.jobs ?? [],
    endedJobs: () => o.ended ?? [],
    helperStatus: o.helper === false ? undefined : { doc: () => (o.memory === undefined ? {} : { memory: o.memory }) },
    jobAction: async (kind: string, id: string, extra?: Record<string, unknown>) => { actions.push([kind, id, extra]); },
  } as unknown as TabContext;
  return {
    ctx, actions, redraws: () => redraws,
    view: (now?: number) => activityView(ctx, now ?? Date.parse("2026-12-13T12:00:00Z")),
    op: (op: string, args: unknown = null) => controller.handle(op, args, ctx),
  };
}

describe("activity: the lists", () => {
  it("puts running work under Now, waiting work under Waiting in line order, and today's ended work under Finished", () => {
    const r = rig({
      runs: [run({ id: "r1", phase: "running", pausable: true, languages: 2, done: 4, total: 10 })],
      jobs: [job({ job_id: "b", position: 1 }), job({ job_id: "a", position: 0 }), job({ job_id: "c", state: "paused", position: 2 })],
      ended: [job({ job_id: "old", state: "done", updated_at: "2026-12-01T10:00:00Z" }),
      job({ job_id: "d", state: "failed", cause: "Ollama is not running", updated_at: "2026-12-13T11:00:00Z" })],
    });
    const v = r.view();
    assert.deepEqual(v.now.map((i) => i.id), ["run:r1"]);
    assert.deepEqual(v.waiting.map((i) => [i.id, i.why]), [["job:a", "next"], ["job:b", "later"], ["job:c", "paused"]]);
    assert.deepEqual(v.finished.map((i) => [i.id, i.verdict]), [["job:d", "Ollama is not running"]]);
    // A window translation offers Pause, Pause After This Language (two languages left), Stop and its log.
    assert.deepEqual(v.now[0].actions, ["pause", "pauseAfter", "stop", "openLog"]);
    // The first queued job is already next: no Run Next, no Move Up, and no Pause on a job that is not running.
    assert.deepEqual(v.waiting[0].actions, ["down", "remove"]);
    assert.deepEqual(v.waiting[1].actions, ["runNext", "up", "down", "remove"]);
    assert.deepEqual(v.waiting[2].actions, ["resume", "up", "remove"]);
  });

  // Owner report: a single idle job said "Waits for your go-ahead", offered Pause and had no go button.
  it("offers a waiting idle job Run Now with no move buttons, and words the helper's own reason", () => {
    const v = rig({ jobs: [job({ kind: "strings", window: "idle", consent: null, reason_text: "the PC is in use" })] }).view();
    assert.deepEqual(v.waiting[0].actions, ["runNow", "remove"]);
    assert.deepEqual([v.waiting[0].why, v.waiting[0].reason], ["reason", "The PC is in use."]);
    assert.equal(v.waiting[0].startedBy, "unknown");
    const ran = rig({ jobs: [job({ kind: "strings", window: "idle", run_now: true, consent: { by: "schedule", at: "x" } })] }).view();
    assert.deepEqual(ran.waiting[0].actions, ["remove"]);
    assert.equal(ran.waiting[0].startedBy, "background");
  });

  // Review fix: a "now" job first in line that waits for a free PC had no button to start it.
  it("offers Run Now on a waiting job that gives a reason, whatever its window", () => {
    const v = rig({ jobs: [job({ kind: "strings", window: "now", reason_text: "the PC is in use" })] }).view();
    assert.deepEqual(v.waiting[0].actions, ["runNow", "remove"]);
  });

  // The card must not offer a Run Now that changes nothing (memory, graphics card, engine).
  it("offers no Run Now where the helper says it cannot clear the wait, and offers it during a back-off", () => {
    const stuck = rig({ jobs: [job({ kind: "strings", window: "idle", reason_text: "not enough memory", run_now_helps: false })] }).view();
    assert.deepEqual(stuck.waiting[0].actions, ["remove"]);
    const retry = rig({ jobs: [job({ window: "now", retry_at: "2999-01-01T00:00:00Z" })] }).view();
    assert.deepEqual(retry.waiting[0].actions, ["runNow", "remove"]);
  });

  it("keeps Run Next, not Run Now, on a later row that could not start yet", () => {
    const v = rig({
      jobs: [job({ job_id: "a", position: 0 }), job({
        job_id: "b", kind: "strings", window: "idle", position: 1,
        run_now_helps: false
      })]
    }).view();
    assert.deepEqual(v.waiting[1].actions, ["runNext", "up", "remove"]);
    assert.equal(v.waiting[1].moveTo?.front, 0);
  });

  it("lists waiting jobs in run order: a click passing a blocked job stands above it, and no move pretends to swap them", async () => {
    const r = rig({
      jobs: [job({
        job_id: "bg", kind: "strings", window: "idle", position: 0, run_order: 1, reason_text: "the PC is in use",
        run_now_helps: true
      }), job({ job_id: "click", position: 1, run_order: 0, goes_ahead: true })]
    });
    const v = r.view();
    assert.deepEqual(v.waiting.map((i) => i.id), ["job:click", "job:bg"]);
    assert.deepEqual([v.waiting[0].why, v.waiting[0].behind], ["ahead", null]);
    assert.equal(v.waiting[1].behind?.ahead, 1);
    assert.deepEqual(v.waiting.map((i) => i.actions), [["remove"], ["runNow", "remove"]]);
  });

  it("moves past a neighbor to its place in the line, over a passing click in between", async () => {
    const r = rig({
      jobs: [job({ job_id: "a", position: 0, run_order: 1 }), job({ job_id: "c", position: 1, run_order: 0, goes_ahead: true }),
      job({ job_id: "b", position: 2, run_order: 2 })]
    });
    await r.op("job", { id: "job:a", control: "down" });
    await r.op("job", { id: "job:b", control: "up" });
    assert.deepEqual(r.actions, [["jobs.reorder", "a", { position: 2 }], ["jobs.reorder", "b", { position: 0 }]]);
  });

  it("offers no way to start a job behind a held line or without a go-ahead", () => {
    const v = rig({
      jobs: [job({ job_id: "h", state: "paused", reason: "helper_closed", position: 0 }),
      job({ job_id: "a", position: 1 }), job({ job_id: "n", position: 2, consent: null })]
    }).view();
    assert.deepEqual(v.waiting.map((i) => i.why), ["held", "line_held", "consent"]);
    for (const row of v.waiting.slice(1)) {
      assert.ok(!row.actions.includes("runNext") && !row.actions.includes("runNow"), row.id);
    }
  });

  // Owner report: a warning told the person to edit a settings file. The row now fixes it and translates on one click.
  it("fixes the language lists and translates the left-out languages on one click", async () => {
    const skipped = ["de", "pt-BR"].map((locale) => ({ locale, code: "locale_not_registered", file: "app/build.gradle" }));
    const r = rig({ ended: [job({ job_id: "d", state: "done", updated_at: "2026-12-13T11:00:00Z", skipped })] });
    let data: unknown = null;
    const ran: { args: string[]; ownerGo?: boolean }[] = [];
    Object.assign(r.ctx, {
      oneClick: (_key: string, given: unknown) => { data = given; return "tok"; }, confirmData: () => data,
      run: async (request: { args: string[]; ownerGo?: boolean }) => {
        ran.push(request);
        return { ok: true, code: 0, log: null, summary: "", json: request.args.includes("change") ? { applied: true, needs_save: true, refused: [] } : { refused: [] } };
      },
    });
    const row = r.view().finished[0];
    assert.deepEqual([row.actions[0], row.fixToken, row.noteLevel], ["fixLists", "tok", "attention"]);
    assert.equal(controller.anchor!("oneClick", "fixLists:d", r.ctx), "row:job:d");
    await controller.confirm!("tok", r.ctx);
    assert.deepEqual(ran.map((x) => x.args.slice(2)), [["change", "--op", "set-locale-lists", "--value", "auto", "--json"],
      ["save", "--apply", "--json"], ["--locale", "de", "--locale", "pt-BR"]]);
    assert.deepEqual(ran.map((x) => !!x.ownerGo), [false, false, true]);
    const after = r.view().finished[0];
    assert.equal(after.fixToken, null);
    assert.equal(after.noteLevel, "neutral");
    assert.match(after.note!, /^Fixed\./);
  });

  it("says why when the lists could not be fixed, and starts no translation", async () => {
    const skipped = [{ locale: "de", code: "locale_not_registered", file: "a.gradle" }];
    const r = rig({ ended: [job({ job_id: "d", state: "done", updated_at: "2026-12-13T11:00:00Z", skipped })] });
    const said: string[] = [];
    let runs = 0;
    Object.assign(r.ctx, { oneClick: () => "tok", confirmData: () => ({ kind: "fixLists", locales: ["de"], jobId: "d" }),
      notice: (line: string) => said.push(line),
      run: async () => { runs += 1; return { ok: false, code: 1, log: null, summary: "", json: { refused: [{ reason: "No backup could be made." }] } }; } });
    await controller.confirm!("tok", r.ctx);
    assert.deepEqual([runs, said], [1, ["No backup could be made."]]);
    assert.equal(r.view().finished[0].fixToken, "tok");
  });

  it("offers no fix for a job of another project, and says where to press it", () => {
    const skipped = [{ locale: "de", code: "locale_not_registered", file: "a.gradle" }];
    const r = rig({ jobs: [job({ project: "other", skipped })] });
    Object.assign(r.ctx, { oneClick: () => "tok" });
    const row = r.view().waiting[0];
    assert.equal(row.fixToken, null);
    assert.ok(!row.actions.includes("fixLists"));
    assert.match(row.note!, /Open that project in VS Code/);
  });

  it("answers a row's refused button in that row, and a row that left in the list", () => {
    const r = rig({ jobs: [job({ job_id: "a" })] });
    assert.equal(controller.anchor!("job", { id: "job:a", control: "remove" }, r.ctx), "row:job:a");
    assert.equal(controller.anchor!("job", { id: "job:zz" }, r.ctx), "jobs");
    assert.equal(controller.anchor!("resumeLine", null, r.ctx), "jobs");
  });

  // A queued row names the project that runs now and how many jobs are ahead (the run bar's count, jobBehind.ts).
  it("tells a queued row which project runs now and how many jobs are ahead", () => {
    const r = rig({
      jobs: [job({ job_id: "run", state: "running", project: "alpha", position: 0 }),
      job({ job_id: "a", position: 1 }), job({ job_id: "b", position: 2 })]
    });
    const v = r.view();
    assert.deepEqual(v.waiting.map((i) => [i.id, i.behind]), [["job:a", { project: "alpha", ahead: 1 }], ["job:b", { project: "alpha", ahead: 2 }]]);
    assert.equal(v.now[0].behind, null);
  });

  it("gives a queued row with nothing ahead no behind fact", () => {
    const v = rig({ jobs: [job({ job_id: "a", position: 0 })] }).view();
    assert.equal(v.waiting[0].behind, null);
  });

  // Activity plan Step 5: a translation clicked on a screen is a helper job; its window run is not listed a second time.
  it("lists a run that went into the helper's line once, as its helper job", () => {
    const r = rig({
      runs: [run({ id: "r1", phase: "running", pausable: true, jobId: "a", waiting: true })],
      jobs: [job({ job_id: "a", position: 0 })]
    });
    const v = r.view();
    assert.deepEqual([...v.now, ...v.waiting].map((i) => i.id), ["job:a"]);
  });

  // Step 8: an ask for the steps after translation that found none on ran nothing and leaves no row.
  it("leaves out a finished after-run ask that ran nothing, and keeps one that ran a step", () => {
    const none = { schema: "after-run-result.v1", runs: [], refused: [], skipped: [] };
    const ran = { ...none, runs: [{ name: "Publish", status: "done", result: "ok" }] };
    const v = rig({
      ended: [job({ job_id: "n", state: "done", kind: "after_run", result: { json: none }, updated_at: "2026-12-13T11:00:00Z" }),
      job({ job_id: "r", state: "done", kind: "after_run", result: { json: ran }, updated_at: "2026-12-13T11:00:00Z" })]
    }).view();
    assert.deepEqual(v.finished.map((i) => i.id), ["job:r"]);
  });

  // Plan 5.4: a running compare or meaning check has no clean stop point, so it offers Stop only.
  it("offers no Pause on a running compare, speed test, trial, meaning check, install or removal", () => {
    for (const kind of ["compare", "speed_test", "trial", "meaning_check", "install_engine", "remove_model"]) {
      const v = rig({ jobs: [job({ job_id: "a", state: "running", kind })] }).view();
      assert.deepEqual(v.now[0].actions.filter((a) => a.startsWith("pause")), [], kind);
      assert.ok(v.now[0].actions.includes("cancel"), kind);
    }
    // A model download continues from its part file, so it can be paused (Step 7).
    const download = rig({ jobs: [job({ job_id: "d", state: "running", kind: "download_model" })] }).view();
    assert.ok(download.now[0].actions.includes("pause"));
  });

  it("says why a job waits: no go-ahead, a background schedule, or the helper's line held after a stop", () => {
    const v = rig({ jobs: [job({ job_id: "a", consent: null }), job({ job_id: "b", kind: "strings", consent: undefined, position: 1 })] }).view();
    assert.deepEqual(v.waiting.map((i) => i.why), ["consent", "background"]);
    const held = rig({ jobs: [job({ job_id: "c", state: "paused", reason: "helper_closed" })] }).view();
    assert.equal(held.waiting[0].why, "held");
    assert.equal(held.helper.held, true);
  });

  it("folds finished rows after the first five and counts the rest", () => {
    // Fix: the times sit at 12:00 UTC (the rig's "now") plus minutes, so they fall on the same local day in every time zone;
    // hours 00-04 UTC fell on the previous local day west of UTC and the rows were dropped as "not today".
    const ended = Array.from({ length: FINISHED_SHOWN + 2 }, (_, i) =>
      job({ job_id: `e${i}`, state: "done", updated_at: `2026-12-13T12:0${i}:00Z` }));
    const v = rig({ ended }).view();
    assert.equal(v.finished.length, FINISHED_SHOWN);
    assert.equal(v.finishedMore, 2);
    // Newest first.
    assert.equal(v.finished[0].id, `job:e${FINISHED_SHOWN + 1}`);
  });

  it("has no pace while measuring, then words a minute and an expected end from the helper's pace", () => {
    const measuring = rig({ jobs: [job({ state: "running", progress: { done: 1, total: 9, item: null, pace: null } })] }).view();
    assert.equal(measuring.now[0].pace, null);
    const paced = rig({
      jobs: [job({
        state: "running",
        progress: { done: 5, total: 9, item: { key: "appTitle", text: "German" }, pace: { per_minute: 12.4, ends_at: "2026-12-13T12:30:00Z" } }
      })]
    }).view();
    assert.deepEqual(paced.now[0].pace, { perMinute: 12, unit: "texts", endsAt: "2026-12-13T12:30:00Z" });
    assert.equal(paced.now[0].item, "German: appTitle");
  });

  it("knows when the helper does not answer", () => {
    assert.equal(rig({ helper: false }).view().helper.known, false);
    assert.equal(rig({}).view().helper.known, true);
  });
});

describe("activity: force stop", () => {
  // Force Stop is offered on a running helper job only, sends jobs.kill for that job alone, and a force-stopped
  // job waits paused with its own explanation (why "forced") and Resume.
  it("offers Force Stop on a running job only and sends jobs.kill for that job", async () => {
    const r = rig({ jobs: [job({ job_id: "a", position: 0 }), job({ job_id: "c", state: "running", position: 0 })] });
    const v = r.view();
    assert.ok(v.now[0].actions.includes("forceStop"));
    assert.ok(!v.waiting[0].actions.includes("forceStop"));
    await r.op("job", { id: "job:c", control: "forceStop" });
    await r.op("job", { id: "job:a", control: "forceStop" });
    assert.deepEqual(r.actions, [["jobs.kill", "c", undefined]]);
    assert.equal(r.view().note, "gone");
  });

  it("words a force-stopped job as paused with its own reason and a Resume", () => {
    const v = rig({ jobs: [job({ job_id: "p", state: "paused", reason: "force_stopped", position: 0 })] }).view();
    assert.equal(v.waiting[0].why, "forced");
    assert.ok(v.waiting[0].actions.includes("resume"));
  });
});

describe("activity: controls", () => {
  it("sends a helper row's controls with their extra fields; a row that left changes nothing and says so", async () => {
    const r = rig({
      jobs: [job({ job_id: "a", position: 0 }), job({ job_id: "b", position: 1 }),
      job({ job_id: "c", state: "running", position: 0 })]
    });
    await r.op("job", { id: "job:b", control: "up" });
    await r.op("job", { id: "job:a", control: "down" });
    await r.op("job", { id: "job:b", control: "runNext" });
    await r.op("job", { id: "job:c", control: "pauseAfter" });
    await r.op("job", { id: "job:c", control: "cancel" });
    assert.deepEqual(r.actions, [["jobs.reorder", "b", { position: 0 }], ["jobs.reorder", "a", { position: 1 }], ["jobs.run_now", "b", undefined],
    ["jobs.pause", "c", { after_language: true }], ["jobs.cancel", "c", undefined]]);
    // A control the row does not offer, an unknown row and a path are refused.
    for (const args of [{ id: "job:a", control: "pauseAfter" }, { id: "job:zz", control: "cancel" }, { id: "../x", control: "cancel" }, null]) {
      await r.op("job", args);
      assert.equal(r.view().note, "gone");
    }
    assert.equal(r.actions.length, 5);
    assert.ok(r.redraws() >= 9, "every op redraws");
  });

  it("Resume Line asks the helper to run its held line", async () => {
    const r = rig({ jobs: [job({ state: "paused", reason: "helper_closed" })] });
    await r.op("resumeLine");
    assert.deepEqual(r.actions, [["jobs.resume_line", "", undefined]]);
  });
});

describe("activity: also on this PC", () => {
  it("reads the processes when asked and names each by purpose and project; no reader lists none", async () => {
    const r = rig({});
    assert.equal(r.view().others, null);
    (r.ctx as unknown as { processes: () => Promise<unknown[]> }).processes = async () => [
      { pid: 9, ppid: 0, name: "python.exe", start: "", cmd: "python.exe C:\\tool\\scripts\\translate.py run contacts --json" }];
    await r.op("processes");
    const others = r.view().others!;
    assert.equal(others.reading, false);
    assert.deepEqual(others.rows.map((o) => [o.label, o.project, o.model]), [["Translating", "contacts", true]]);
    const none = rig({});
    (none.ctx as unknown as { processes?: unknown }).processes = undefined;
    await none.op("processes");
    assert.deepEqual(none.view().others, { rows: [], reading: false });
  });
});

describe("activity: the log beside the list", () => {
  it("shows the running row's log by default, a chosen row's log on select, and follows new lines with tail", async () => {
    const runFile = logFile("run line\n");
    const jobFile = logFile("job line\n");
    const r = rig({
      runs: [run({ id: "r1" })], runLog: runFile, ended: [job({
        job_id: "d", state: "done", log: jobFile,
        updated_at: "2026-12-13T11:00:00Z"
      })]
    });
    let v = r.view();
    assert.equal(v.log!.id, "run:r1");
    assert.equal(v.log!.text, "run line\n");
    assert.equal(v.log!.live, true);
    fs.appendFileSync(runFile, "second\n");
    await r.op("tail");
    assert.equal(r.view().log!.text, "run line\nsecond\n");
    await r.op("select", { id: "job:d" });
    v = r.view();
    assert.equal(v.log!.id, "job:d");
    assert.equal(v.log!.ref, "ref:run.log");
    assert.equal(v.log!.live, false);
    // The same row again: back to the running row's log.
    await r.op("select", { id: "job:d" });
    assert.equal(r.view().log!.id, "run:r1");
  });

  it("says when a chosen row has no log, and when it is gone", async () => {
    const r = rig({ jobs: [job({ job_id: "a" })] });
    await r.op("select", { id: "job:a" });
    assert.equal(r.view().note, "no_log");
    await r.op("select", { id: "job:nope" });
    assert.equal(r.view().note, "gone");
  });
});

// ---- the screen script ---------------------------------------------------------------

/** Load screens.html's scripts, open Translate at Activity and send one view model. */
function screen(state: ActivityView) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({
    postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => undefined, setState: () => undefined
  });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const strings = Object.assign({}, ...["kit", "activity"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  const send = (m: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(m)));
  send({
    type: "init", section: "run", active: "activity", dev: false, features: {}, strings,
    tabs: [{ id: "translate", label: "Translate", count: null }, { id: "activity", label: "Activity", count: null }],
    frame: { project: { name: "my_app", folder: path.resolve("my_app") }, checkedAt: null, rechecking: null, run: null, tabs: [] }
  });
  let version = 1;
  const update = (s: ActivityView) => {
    send({ type: "tab", tab: "activity", state: s, version: version++ });
    win.advance(0);
  };
  update(state);
  const visible = (n: FakeElement) => {
    for (let at: FakeElement | null = n; at; at = at.parentNode) {
      if (at.hidden) { return false; }
    }
    return true;
  };
  return {
    win, root, posted, update,
    rows: () => root.findAll((n) => n.tagName === "li" && (n.getAttribute("class") || "").includes("activity-row")),
    button: (label: string) => root.findAll((n) => n.tagName === "button" && visible(n)).find((b) => b.textContent === label)
  };
}

/** A view model from the controller over the given runs and jobs. */
function viewOf(o: Parameters<typeof rig>[0]): ActivityView {
  return rig(o).view();
}

describe("activity: the daily graphics card limit", () => {
  it("the gear on a job held by the limit opens PC Settings at that setting", () => {
    const view = viewOf({ jobs: [job({ run_now_helps: false, reason_text: "Waiting for tomorrow: today's limit of 4 GPU hours is used up" } as Partial<JobRow>)] });
    const s = screen(view);
    const hint = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "activity.en.json"), "utf8"))["activity.tab.control.gpuLimitConfig.hint"];
    const gear = s.root.findAll((n) => n.tagName === "button" && n.getAttribute("title") === hint)[0];
    assert.ok(gear, "the held row has the gear");
    gear.click();
    assert.ok(!s.button("Run Now"), "no Run Now: the helper would keep waiting for the limit");
    assert.deepEqual(s.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["settings", { section: "row-B17" }] });
  });
});

describe("activity: a log that is gone", () => {
  /** A reports folder holding one dated log, so "the logs that remain" has something to list. */
  function reports(): string {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "saropa-activity-left-"));
    made.push(dir);
    fs.mkdirSync(path.join(dir, "20261213"));
    fs.writeFileSync(path.join(dir, "20261213", "20261213_090000_saropa_translate.log"), "x\n", "utf8");
    return dir;
  }
  const missing = path.join(os.tmpdir(), "saropa-activity-no-such-dir", "run.log");

  it("offers no Open Log on an ended run or job whose file is gone, and lists the logs that remain", () => {
    const folder = reports();
    const v = rig({
      runs: [run({ id: "r9", phase: "failed", endedAt: "2026-12-13T11:00:00Z" })], runLog: missing, logFolders: [folder],
      ended: [job({ job_id: "g", state: "done", log: missing, updated_at: "2026-12-13T11:00:00Z" })]
    }).view();
    for (const row of v.finished) {
      assert.equal(row.logGone, true, row.id);
      assert.ok(!row.actions.includes("openLog"), row.id);
      assert.equal(row.logRef, null, row.id);
      assert.equal(row.logsLeft.length, 1, row.id);
      assert.match(row.logsLeft[0].ref, /^ref:/);
    }
  });

  it("keeps Open Log where the file exists, and drops it for an ended run that wrote none", () => {
    const ok = rig({ runs: [run({ id: "r1", phase: "done", endedAt: "2026-12-13T11:00:00Z" })], runLog: logFile("x\n") }).view();
    assert.equal(ok.finished[0].logGone, false);
    assert.deepEqual(ok.finished[0].logsLeft, []);
    assert.ok(ok.finished[0].actions.includes("openLog"));
    const none = rig({ runs: [run({ id: "r2", phase: "done", endedAt: "2026-12-13T11:00:00Z" })] }).view();
    assert.equal(none.finished[0].logGone, false);
    assert.ok(!none.finished[0].actions.includes("openLog"));
  });

  // Owner: a failed Open was listed as a Failed job named "Open".
  it("never lists a reported line (a line about a click, RunService.report) as a job", () => {
    const v = rig({ runs: [run({ id: "n1", label: "Open", phase: "failed", reported: true, endedAt: "2026-12-13T11:00:00Z" })] }).view();
    assert.deepEqual([...v.now, ...v.waiting, ...v.finished], []);
  });

  it("draws 'Log removed or moved' as plain info with a count pill and the remaining logs, and no Open Log button", () => {
    const folder = reports();
    const s = screen(viewOf({ runs: [run({ id: "r9", phase: "failed", endedAt: "2026-12-13T11:00:00Z" })], runLog: missing, logFolders: [folder] }));
    assert.ok(s.root.textContent.includes("Log removed or moved"));
    assert.equal(s.button("Open Log"), undefined);
    // Fix (collapsible Waiting/Finished folds): Waiting and Finished headers now carry their own .kit-pill counts,
    // so read the remaining-logs count pill from logsFold rather than the first .kit-pill in s.root.
    const logsFold = s.root.findAll((n) => n.tagName === "details" && (n.getAttribute("data-fold") || "").startsWith("activity-logs-left"))[0];
    const pill = logsFold.findAll((n) => (n.getAttribute("class") || "").includes("kit-pill"))[0];
    assert.equal(pill.getAttribute("aria-label"), "1 log");
    // Opening a listed log goes by its token, never a path, with no switch of screen.
    const entry = logsFold.findAll((n) => n.tagName === "button")[0];
    entry.click();
    assert.match(String(s.posted.at(-1)!.ref), /^ref:/);
    assert.equal(s.posted.at(-1)!.type, "openRef");
    // The row has its own run slot, so a failed open is answered in this row.
    assert.ok(s.root.findAll((n) => (n.getAttribute("class") || "").includes("run-slot")).some((n) => (n as FakeElement).dataset?.anchor === "row:run:r9"));
  });

  it("says when no other log remains", () => {
    const s = screen(viewOf({ runs: [run({ id: "r9", phase: "failed", endedAt: "2026-12-13T11:00:00Z" })], runLog: missing }));
    assert.ok(s.root.textContent.includes("No other logs remain on this PC."));
  });

  it("keeps finished rows beyond the first five in place, in a fold, instead of pointing to the Logs tab", () => {
    const ended = Array.from({ length: FINISHED_SHOWN + 2 }, (_, i) => job({ job_id: `e${i}`, state: "done", updated_at: `2026-12-13T12:0${i}:00Z` }));
    const v = viewOf({ ended });
    assert.equal(v.finishedRest.length, 2);
    const s = screen(v);
    assert.ok(s.root.textContent.includes("More finished today"));
    assert.ok(!s.root.textContent.includes("Logs tab"));
    assert.equal(s.rows().length, FINISHED_SHOWN + 2);
  });
});

describe("activity: the screen", () => {
  it("lists the rows with who started them and why they wait, and sends a window run's Stop to the run service", () => {
    const s = screen(viewOf({ runs: [run({ id: "r1", pausable: true, done: 2, total: 8 })], jobs: [job({ job_id: "a", consent: null })] }));
    const text = s.root.textContent;
    assert.ok(text.includes("Translating German"));
    assert.ok(text.includes("Started by you"));
    assert.ok(text.includes("Not started: it has no go-ahead"));
    assert.ok(text.includes("Added by you") === false && text.includes("Started in the background") === false);
    assert.ok(text.includes("Measuring speed..."));
    assert.ok(text.includes("Nothing has finished today."));
    s.button("Stop")!.click();
    assert.deepEqual(s.posted.at(-1), { type: "stop", runId: "r1" });
    s.button("Pause")!.click();
    assert.deepEqual(s.posted.at(-1), { type: "pause", runId: "r1" });
  });

  it("sends a helper row's control by row id, never a job command", () => {
    const s = screen(viewOf({ jobs: [job({ job_id: "a", window: "idle" })] }));
    assert.ok(s.root.textContent.includes("Added by you"));
    assert.equal(s.button("Pause"), undefined);
    s.button("Run Now")!.click();
    assert.deepEqual(s.posted.at(-1), { type: "op", tab: "activity", op: "job", args: { id: "job:a", control: "runNow" } });
    s.button("Remove")!.click();
    assert.deepEqual(s.posted.at(-1), { type: "op", tab: "activity", op: "job", args: { id: "job:a", control: "remove" } });
  });

  it("draws Fix and Translate with its words and sends its one-click token", () => {
    const view = viewOf({ ended: [job({ job_id: "a", state: "done" })] });
    const row = { ...view.finished[0], note: "Press Fix and Translate.", noteLevel: "attention" as const, fixToken: "tok", actions: ["fixLists"] };
    const s = screen({ ...view, finished: [row] });
    const button = s.button("Fix and Translate")!;
    assert.ok(button.classList.contains("activity-worded"));
    button.click();
    assert.equal(s.posted.at(-1)!.confirmId, "tok");
  });

  it("changes a row's numbers in place: the same node and the same buttons stay", () => {
    const first = viewOf({ runs: [run({ id: "r1", pausable: true, done: 2, total: 8 })] });
    const s = screen(first);
    const row = s.rows()[0];
    const stop = s.button("Stop");
    s.update(viewOf({ runs: [run({ id: "r1", pausable: true, done: 5, total: 8 })] }));
    assert.equal(s.rows()[0], row, "the row node is kept");
    assert.equal(s.button("Stop"), stop, "the buttons are kept while the controls do not change");
    assert.ok(s.root.textContent.includes("5 of 8"));
  });

  it("opening Also on this PC reads the processes once and lists them", () => {
    const s = screen({ ...viewOf({}), others: null });
    // The Also on this PC fold, not the More finished fold that comes before it.
    const fold = s.root.findAll((n) => n.tagName === "details" && (n.getAttribute("class") || "").includes("activity-others"))[0];
    (fold as unknown as { open: boolean }).open = true;
    fold.dispatch("toggle");
    assert.deepEqual(s.posted.at(-1), { type: "op", tab: "activity", op: "processes", args: null });
    s.update({ ...viewOf({}), others: { rows: [{ id: "pid:9", label: "Translating", project: "contacts", detail: "Process 9", model: true, logRef: null }], reading: false } });
    assert.ok(s.root.textContent.includes("contacts"));
  });

  it("shows Resume Line when the helper's line is held, and sends it", () => {
    const s = screen(viewOf({ jobs: [job({ state: "paused", reason: "helper_closed" })] }));
    s.button("Resume Line")!.click();
    assert.deepEqual(s.posted.at(-1), { type: "op", tab: "activity", op: "resumeLine", args: null });
  });

  it("shows the log as plain text, opens it by token and reads a running log every 2 seconds", () => {
    const file = logFile("<b>not markup</b>\n");
    const s = screen(viewOf({ jobs: [job({ state: "running", log: file })] }));
    const pre = s.root.findAll((n) => n.tagName === "pre" && (n.getAttribute("class") || "").includes("activity-log-text"))[0];
    assert.equal(pre.textContent, "<b>not markup</b>\n");
    s.button("Open in Editor")!.click();
    assert.deepEqual(s.posted.at(-1), { type: "openRef", ref: "ref:run.log" });
    const before = s.posted.length;
    s.win.advance(2000);
    assert.deepEqual(s.posted.slice(before), [{ type: "op", tab: "activity", op: "tail", args: null }]);
  });
});

describe("activity: logs and settings files", () => {
  /** A context that knows where its data folder is, recording what was shown and copied. */
  function places() {
    const data = fs.mkdtempSync(path.join(os.tmpdir(), "saropa-activity-data-"));
    made.push(data);
    const r = rig({ logFolders: [path.join(data, "reports")] });
    const shown: string[] = [];
    const copied: string[] = [];
    Object.assign(r.ctx, {
      logPlaces: () => ({ data, legacy: [] }),
      revealFolder: async (folder: string) => { shown.push(folder); return true; },
      copyText: async (text: string) => { copied.push(text); return true; }
    });
    return { ...r, data, shown, copied };
  }

  it("lists every location with nothing running, and says which are not made yet", () => {
    const p = places();
    fs.writeFileSync(path.join(p.data, "registry.json"), "{}", "utf8");
    const rows = p.view().files.rows;
    assert.deepEqual(rows.map((r) => r.what), ["newest_log", "error_log", "logs_all", "helper_logs", "registry", "shared_settings"]);
    const registry = rows.find((r) => r.what === "registry")!;
    assert.equal(registry.path, path.join(p.data, "registry.json"));
    assert.equal(registry.ref, "ref:registry.json");
    assert.equal(rows.find((r) => r.what === "shared_settings")!.exists, false);
    assert.equal(rows.find((r) => r.what === "newest_log")!.path, null);
  });

  it("shows the nearest existing folder for a file not made yet, and copies the file's own path", async () => {
    const p = places();
    await p.op("fileReveal", { id: "shared_settings" });
    assert.deepEqual(p.shown, [p.data]);
    await p.op("fileCopy", { id: "shared_settings" });
    assert.deepEqual(p.copied, [path.join(p.data, "settings", "shared.json")]);
    assert.equal(p.view().files.note, "copied");
    await p.op("fileReveal", { id: "nope" });
    assert.equal(p.view().files.note, "folder_failed");
  });

  it("draws each path as a button under a plain label, and sends no path from the screen", () => {
    const p = places();
    const s = screen(p.view());
    assert.ok(s.root.textContent.includes("Project list (all projects)"));
    assert.ok(s.root.textContent.includes("Not made yet."));
    s.button(path.join(p.data, "registry.yaml"))!.click();
    assert.deepEqual(s.posted.at(-1), { type: "op", tab: "activity", op: "fileReveal", args: { id: "registry" } });
  });

  it("offers a listed process the log it is writing", async () => {
    const p = places();
    const day = path.join(p.data, "reports", "20261213");
    fs.mkdirSync(day, { recursive: true });
    // This test's own process id, so the log reads as still being written.
    fs.writeFileSync(path.join(day, "20261213_090000_helper.log"),
      `# saropa-translate log\nwhat: Background helper\npid: ${process.pid}\nstarted: 2026-12-13T09:00:00Z\n--- output ---\n`, "utf8");
    Object.assign(p.ctx, {
      processes: async () => [{
        pid: process.pid, ppid: 0, name: "python.exe", start: "2026-12-13T08:59:59Z",
        cmd: "python translate.py daemon serve"
      }]
    });
    await p.op("processes", null);
    assert.equal(p.view().others!.rows[0].logRef, "ref:20261213_090000_helper.log");
  });
});

describe("activity: the translation memory line", () => {
  it("reads the helper's memory block, and has no line without one", () => {
    assert.equal(viewOf({}).memory, null, "a helper older than the memory block");
    assert.equal(viewOf({ helper: false, memory: { state: "ready" } }).memory, null, "no helper answers");
    assert.deepEqual(viewOf({ memory: { state: "ready", reason: "ignored", queued: 0, replayed: 3 } }).memory,
      { state: "ready", reason: null, queued: 0 });
    assert.deepEqual(viewOf({ memory: { state: "failed", reason: " the service ended ", queued: 4 } }).memory,
      { state: "failed", reason: "the service ended", queued: 4 });
  });

  it("checks every field the helper wrote: a bad block is no line, a new state is unknown, a bad count is zero", () => {
    assert.equal(memoryLine(null), null);
    assert.equal(memoryLine("ready"), null);
    assert.equal(memoryLine({ state: 7 }), null);
    assert.deepEqual(memoryLine({ state: "sleeping", reason: 5, queued: -1 }), { state: "unknown", reason: null, queued: 0 });
    assert.deepEqual(memoryLine({ state: "refused", reason: "x".repeat(500), queued: 2.5 }),
      { state: "refused", reason: "x".repeat(300), queued: 0 });
  });

  it("has words for every state the hub reports (hub.memory.tm_process.STATES)", () => {
    const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "activity.en.json"), "utf8"));
    const hub = fs.readFileSync(path.join(DASHBOARD, "..", "scripts", ".shared", "hub", "memory", "tm_process.py"), "utf8");
    const states = Array.from(hub.matchAll(/^[A-Z_]+ = "([a-z_]+)"/gm)).map((m) => m[1]);
    assert.deepEqual([...states].sort(), [...MEMORY_STATES].sort());
    for (const state of [...MEMORY_STATES, "unknown"]) {
      assert.ok(strings[`activity.tab.memory.${state}`], state);
    }
  });

  it("shows the state with its status badge, the details and the waiting count, and hides the line when it goes", () => {
    const words = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "activity.en.json"), "utf8"));
    const s = screen(viewOf({ memory: { state: "refused", reason: "bad header", queued: 3 } }));
    const box = s.root.findAll((n) => (n.getAttribute("class") || "").split(" ").includes("activity-memory"))[0];
    assert.equal(box.hidden, false);
    const badge = () => box.findAll((n) => (n.getAttribute("class") || "").includes("kit-status"))[0];
    assert.ok(badge().classList.contains("level-problem"));
    assert.ok(box.textContent.includes(words["activity.tab.memory.refused"]));
    assert.ok(box.textContent.includes("Details: bad header"));
    assert.ok(box.textContent.includes("Translations waiting to be saved to the memory: 3."));
    s.update(viewOf({ memory: { state: "ready", queued: 0 } }));
    assert.equal(s.root.findAll((n) => (n.getAttribute("class") || "").split(" ").includes("activity-memory"))[0], box,
      "the same node is kept");
    assert.ok(badge().classList.contains("level-ok"));
    assert.ok(box.textContent.includes(words["activity.tab.memory.ready"]));
    s.update(viewOf({}));
    assert.equal(box.hidden, true);
  });
});
