/*
 * Setup > Projects controller (src/screens/tabs/projects.ts, UI plan 4.3b): the one central list of projects.
 *
 * Why these tests: the page may change only two things (background runs on/off and the priority order), each
 * through its `projects` command with the name from the tool's own list; Open hands the host only a folder the
 * tool listed; a refused save says why in its row with Try Again; and the idle state of each project follows
 * the helper's answer. No tool child, model or real project is used: runs and the idle view are fakes.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { ListedProject, SettingsData } from "../../src/checks/kinds/settings";
import { CheckKind, CheckResult } from "../../src/checks/types";
import { RunOutcome } from "../../src/screens/runService";
import { TabContext } from "../../src/screens/tab";
import { ProjectsView, controller } from "../../src/screens/tabs/projects";
import { IdleRunsView } from "../../src/services/idleRuns";
import { t } from "./helpers";

/** Three listed projects in the owner's order: b first, then the open project a, then c. */
const LIST: ListedProject[] = [
  { name: "b", path: "D:\\src\\b", active: true, migration_approved: true, rank: 1 },
  { name: "a", path: "D:\\src\\a", active: false, migration_approved: true, rank: 2 },
  { name: "c", path: "D:\\src\\c", active: true, migration_approved: false, rank: 3 },
];
/**
 * This window's folder: project "a" in another case and with forward slashes on Windows, where projectKey ignores
 * both. Off Windows those are other folders (projectKey follows the OS), so the listed spelling is used there.
 */
const HERE = process.platform === "win32" ? "d:/src/a/" : "D:\\src\\a";

/** A settings check answer holding *projects* (null: the list part could not be read). */
function settings(projects: ListedProject[] | null, ok = true): CheckResult<SettingsData> {
  const data = { view: {}, history: null, projects } as unknown as SettingsData;
  return { kind: "settings", at: "2026-12-04T10:00:00Z", ok, data: ok ? data : null, lastGood: ok ? null : { at: "2026-12-04T09:00:00Z", data } };
}

/** The controller's context with a fake run, a fake Open and an optional idle view. */
function harness(options: { list?: CheckResult<SettingsData> | null; outcome?: Partial<RunOutcome>; idle?: IdleRunsView;
  idleSetting?: boolean; open?: boolean; jobs?: unknown[] } = {}) {
  const runs: string[][] = [];
  const opened: string[] = [];
  const requested: string[] = [];
  const list = options.list === undefined ? settings(LIST) : options.list;
  const ctx: TabContext = {
    t, tab: "projects", project: { name: "a", folder: HERE }, dev: false, translation: true, option: () => false,
    check: <T>(kind: CheckKind) => (kind === "settings" ? list as CheckResult<T> | null : null),
    requestCheck: (kind) => { requested.push(kind); },
    run: async (request) => {
      runs.push(request.args);
      return { ok: true, code: 0, reason: "done", json: null, log: null, summary: "", ...options.outcome } as RunOutcome;
    },
    askConfirm: () => "c1", confirmData: () => null, clicked: false,
    ref: (file) => "ref:" + file, refresh: () => undefined, memory: {},
    ...(options.jobs ? { jobs: () => options.jobs as never[] } : {}),
    setting: (key) => (key === "run.backgroundWhenIdle" ? options.idleSetting ?? false : undefined),
    ...(options.idle ? { idleRuns: { view: () => options.idle as IdleRunsView, retry: async () => undefined } } : {}),
    ...(options.open === false ? {} : { openProject: async (p: string) => { opened.push(p); return true; } }),
  };
  const state = () => controller.state(ctx) as ProjectsView;
  const op = (name: string, args: unknown = null) => controller.handle(name, args, ctx);
  return { ctx, runs, opened, requested, state, op };
}

describe("projects tab", () => {
  it("lists the projects in the tool's order with their switch, arrows and this window's project marked", () => {
    const s = harness().state();
    assert.equal(s.status, "ok");
    assert.deepEqual(s.rows.map((r) => [r.rank, r.name, r.on, r.here, r.canUp, r.canDown]),
      [[1, "b", true, false, false, true], [2, "a", false, true, true, true], [3, "c", true, false, true, false]]);
    // Idle runs off (the setting) is said on the page, neutral; Open is offered because the host can open folders.
    assert.equal(s.idleOn, false);
    assert.equal(s.canOpen, true);
    assert.equal(s.rows[0].idle, null);
  });

  it("turns background runs on or off and moves a project through the projects command, then reads the list again", async () => {
    const h = harness();
    await h.op("include", { name: "a", on: true });
    await h.op("move", { name: "c", direction: "up" });
    assert.deepEqual(h.runs, [["projects", "set-active", "a", "on"], ["projects", "move", "c", "up"]]);
    assert.deepEqual(h.requested, ["settings", "settings"]);
    // A saved change has no result line: the changed row is the answer (style guide 7.12).
    assert.equal(h.state().note, null);
  });

  it("saves nothing for an unknown project, a value already in use or a bad direction", async () => {
    const h = harness();
    await h.op("include", { name: "b", on: true });
    await h.op("move", { name: "b", direction: "sideways" });
    await h.op("include", { name: "zzz", on: true });
    assert.deepEqual(h.runs, []);
    assert.equal(h.state().note?.code, "stale");
    // The line says the list was read again, so it is asked for.
    assert.deepEqual(h.requested, ["settings"]);
  });

  it("says why a save was refused in its row, with the same click as Try Again", async () => {
    const h = harness({ outcome: { ok: false, code: 1, reason: "exit", message: "The list file is damaged.", log: "x.log" } });
    await h.op("include", { name: "a", on: true });
    const note = h.state().note;
    assert.equal(note?.name, "a");
    assert.equal(note?.code, "refused");
    assert.equal(note?.text, "The list file is damaged.");
    assert.equal(note?.logRef, "ref:x.log");
    assert.deepEqual(note?.retry, { op: "include", args: { name: "a", on: true } });
  });

  it("opens only a folder the tool listed, and draws no Open without a host that can", async () => {
    const h = harness();
    await h.op("open", { name: "c" });
    assert.deepEqual(h.opened, ["D:\\src\\c"]);
    const none = harness({ open: false });
    assert.equal(none.state().canOpen, false);
    await none.op("open", { name: "c" });
    assert.deepEqual(none.opened, []);
  });

  it("shows each included project's idle state from the helper's last answer while idle runs are on", () => {
    const idle: IdleRunsView = { on: true, phase: "ready", why: "", waiting: 1, problems: [], busy: false,
      skipped: [{ project: "c", why: "changes_not_allowed" }, { project: "a", why: "not_included" }] };
    const s = harness({ idle, idleSetting: true }).state();
    // b got its job (no reason); c cannot (fix: Open); a is off, so the row says nothing about idle runs.
    assert.deepEqual(s.rows.map((r) => [r.name, r.idle]), [["b", "waiting"], ["a", null], ["c", "blocked_changes"]]);
    assert.equal(s.idleOn, true);
  });

  it("marks the project whose helper job is running, from the job's project name", () => {
    const jobs = [
      { job_id: "j1", project: "c", state: "running", progress: { item: { text: "Hallo", key: "greeting" } } },
      // Queued and finished jobs are not at work; another project's name matches nothing here.
      { job_id: "j2", project: "b", state: "queued" },
      { job_id: "j3", project: "a", state: "done" },
    ];
    const s = harness({ jobs }).state();
    assert.deepEqual(s.rows.map((r) => [r.name, r.running, r.runningItem]), [["b", false, null], ["a", false, null], ["c", true, "Hallo: greeting"]]);
    // Without a helper (no jobs source) nothing runs.
    assert.deepEqual(harness().state().rows.map((r) => r.running), [false, false, false]);
  });

  it("counts the registered projects for the sidebar pill, and none while the list is unread or failed", () => {
    assert.equal(controller.count(harness().ctx), 3);
    assert.equal(controller.count(harness({ list: null }).ctx), null);
    assert.equal(controller.count(harness({ list: settings(null, false) }).ctx), null);
  });

  it("claims no idle state while idle runs cannot start", () => {
    const idle: IdleRunsView = { on: true, phase: "blocked", why: "helper_down", waiting: 0, problems: [], busy: false, skipped: [] };
    const s = harness({ idle, idleSetting: true }).state();
    assert.equal(s.idleBlocked, true);
    assert.deepEqual(s.rows.map((r) => r.idle), [null, null, null]);
  });

  it("holds a saved switch until the list is read again, and asks the helper again after turning on", async () => {
    let retried = 0;
    const idle: IdleRunsView = { on: true, phase: "ready", why: "", waiting: 0, problems: [], busy: false, skipped: [] };
    const h = harness({ idle, idleSetting: true });
    (h.ctx as { idleRuns: unknown }).idleRuns = { view: () => idle, retry: async () => { retried++; } };
    await h.op("include", { name: "a", on: true });
    // The same settings result is still the newest: the saved value stands.
    assert.equal(h.state().rows[1].on, true);
    assert.equal(retried, 1);
    await h.op("include", { name: "b", on: false });
    assert.equal(retried, 1);
    // A newer read is the truth again.
    const newer = settings(LIST);
    (h.ctx as { check: unknown }).check = (kind: CheckKind) => (kind === "settings" ? newer : null);
    assert.deepEqual(h.state().rows.map((r) => r.on), [true, false, true]);
  });

  it("is unavailable without Python, shows Try Again as under way, and dates a kept list by its own read", async () => {
    const h = harness();
    const prereq = { kind: "prereq", at: "2026-12-04T10:00:00Z", ok: true, data: { state: "no_python" }, lastGood: null };
    (h.ctx as { check: unknown }).check = (kind: CheckKind) => (kind === "prereq" ? prereq : null);
    assert.equal(h.state().status, "unavailable");
    const failed = harness({ list: settings(LIST, false) });
    assert.equal(failed.state().checkedAt, "2026-12-04T09:00:00Z");
    await failed.op("recheck");
    assert.equal(failed.state().retrying, true);
  });

  it("fails with Try Again when the list cannot be read, and keeps the last good list on a failed recheck", async () => {
    const missing = harness({ list: settings(null) });
    assert.equal(missing.state().status, "failed");
    await missing.op("recheck");
    assert.deepEqual(missing.requested, ["settings"]);
    const stale = harness({ list: settings(LIST, false) }).state();
    assert.equal(stale.status, "ok");
    assert.equal(stale.lastGood, true);
    assert.equal(stale.rows.length, 3);
    assert.equal(harness({ list: null }).state().status, "loading");
  });
});

describe("projects tab: warnings and their fixes", () => {
  /** A helper answer with *skipped* as its reasons. */
  const answered = (skipped: Record<string, string>[]) => ({ on: true, phase: "ready", skipped }) as unknown as IdleRunsView;

  it("offers Allow Changes on a blocked row, allows with one click and undoes it", async () => {
    const h = harness({ idleSetting: true, idle: answered([{ project: "c", why: "changes_not_allowed" }]) });
    (h.ctx as { oneClick?: unknown }).oneClick = (key: string) => "t:" + key;
    assert.equal(h.state().rows[2].allow?.token, "t:approval:c");
    Object.assign(h.ctx, { clicked: true, confirmData: () => ({ name: "c" }) });
    await controller.confirm!("t:approval:c", h.ctx);
    assert.deepEqual(h.runs, [["projects", "approve", "c", "--yes"]]);
    // The helper's old answer no longer draws the warning; the row says it worked and offers Undo.
    assert.equal(h.state().rows[2].idle, null);
    assert.equal(h.state().note?.code, "allowed");
    await h.op("disallow", { name: "c" });
    assert.deepEqual(h.runs[1], ["projects", "revoke", "c"]);
    assert.equal(h.state().rows[2].idle, "blocked_changes");
  });

  it("says a protected project is read-only and offers no button, idle runs on or off", () => {
    const list = settings([{ name: "saropa_lints", path: "D:\\src\\saropa_lints", active: true, migration_approved: false,
      protected: true, rank: 1 }]);
    for (const idleSetting of [true, false]) {
      const row = harness({ list, idleSetting }).state().rows[0];
      assert.equal(row.idle, "read_only");
      assert.equal(row.allow, undefined);
    }
  });

  it("carries the reason and a file token of a failed read", () => {
    const h = harness({ idleSetting: true,
      idle: answered([{ project: "b", why: "unreadable", cause: "error", reason: "bad key", file: "D:\\src\\b\\x.json" }]) });
    const problem = h.state().rows[0].problem;
    assert.equal(problem?.reason, "bad key");
    assert.equal(problem?.noSettings, false);
    assert.equal(problem?.file?.ref, "ref:D:\\src\\b\\x.json");
  });
});

