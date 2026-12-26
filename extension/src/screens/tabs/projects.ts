/*
 * Setup > Projects (UI plan 4.3b, owner ruling: one central page). The one tool-wide list of projects, in the
 * owner's priority order, with exactly two choices per project:
 *
 *   - "Background" switch: whether background and idle runs translate the project (registry `active`,
 *     row E1; `projects set-active NAME on|off`). Projects start off. This is the only place it is edited;
 *     project screens show it read-only with a link here.
 *   - Move Up / Move Down: the priority order (`projects move NAME up|down`). Idle jobs are queued in it.
 *
 * Plus Open Project, which opens the project's folder in a new VS Code window, because every granular setting of a
 * project is set inside that project (the ruling): a project screen never sets another project's options,
 * and this page sets nothing else.
 *
 * Warnings and their fixes (style guide 7.11):
 *   - the list could not be read: Try Again (a new settings check) and Open Log when one was written;
 *   - Python or the tool files missing: Open Engine;
 *   - a save refused: the tool's reason in the row, with Try Again (the same click again);
 *   - a window that did not open: said in the row, with Try Again;
 *   - idle runs on but unable to start: one line with Open Background Helper, where the idle card names the cause;
 *   - changes not allowed: Allow Changes in the row (one click, with Undo on the line it leaves);
 *   - a project whose files cannot be read: the reason, Open File when one is at fault, Check Again, and Open
 *     (another project) or Open Languages (this window's).
 * A protected (read-only) project is neutral information: nothing can allow changes to it.
 * Off, idle runs being off, and a row's "Running" badge (a helper job of that project is at work) are neutral:
 * nothing is wrong, so none has a fix.
 *
 * No vscode import: the host hands in openProject (extension.ts) and the tests a fake.
 */
import * as path from "path";

import { reportError } from "../../errorReport";
import { CauseCard, causeCard, thrownReason } from "../../causes";
import { ListedProject, SettingsData } from "../../checks/kinds/settings";
import { projectKey } from "../runService";
import { ApprovalSwitch, approvalKey, changeApproval, oneClickExtras } from "../approval";
import { ControlSpec, TabContext, TabController } from "../tab";

/** One row of the list. */
export interface ProjectRow {
  name: string;
  /** The project's folder, shown small and gray (the screen never sends it back: ops name the project). */
  folder: string;
  /** 1 is the owner's first priority. */
  rank: number;
  /** In background and idle runs (registry `active`). */
  on: boolean;
  /** The project open in this window. */
  here: boolean;
  canUp: boolean;
  canDown: boolean;
  /**
   * The project's idle state from the helper's last answer, while idle runs are on; null otherwise.
   * waiting: an idle job waits; nothing: nothing to translate; blocked_*: no job could be made (fix: Open).
   */
  idle: "waiting" | "nothing" | "blocked_changes" | "blocked_unreadable" | "read_only" | null;
  /**
   * True while a helper job of this project is running (jobs.v2 `project` equals the registry name, the same
   * match Activity shows). Neutral info: nothing is wrong, so it carries no fix.
   */
  running: boolean;
  /** The running job's current item (the text Activity shows beside its row), or null when it has none. */
  runningItem: string | null;
  /** The one-click Allow Changes button, only while idle is "blocked_changes". */
  allow?: ApprovalSwitch;
  /** Why the read failed, only while idle is "blocked_unreadable" (the file is a token for Open File). */
  problem?: { noSettings: boolean; reason: string; file: { name: string; ref: string } | null };
}

/** What a row's one-click Allow Changes carries back. */
interface Pending {
  name: string;
}

/** The result line of the last click on a row (codes the screen turns into words; `text` is the tool's reason). */
export interface ProjectsNote {
  name: string;
  code: "refused" | "open_failed" | "stale" | "allowed" | "disallowed" | "allow_failed";
  text?: string;
  logRef?: string | null;
  /** The op to repeat on Try Again, so the fix is the same click. */
  retry?: { op: string; args: Record<string, unknown> } | null;
}

/** The view model of the tab. */
export interface ProjectsView {
  /**
   * loading: the first read runs; unavailable: Python or the tool files are missing, so nothing can be read;
   * failed: the list could not be read and no earlier one is kept; ok: the list.
   */
  status: "loading" | "unavailable" | "failed" | "ok";
  /** The failed prerequisite ("no_python", "old_python", "no_tool") when unavailable. */
  prereq: string | null;
  /** When the shown list was read: the last good read's time while the newest read failed. */
  checkedAt: string | null;
  error: { line: string; logRef: string | null; cause?: CauseCard } | null;
  /** True while an earlier list is shown because the newest read failed. */
  lastGood: boolean;
  /** True from a Try Again click until the new read answers, so the card shows it is trying. */
  retrying: boolean;
  rows: ProjectRow[];
  /** The row being saved and how: its switch or arrows wait, nothing else on it can start. */
  busy: { name: string; what: "include" | "move" | "open" | "allow" | "check" } | null;
  note: ProjectsNote | null;
  /** "Translate when the PC is idle" (A20): true, false, or null when this host cannot say. */
  idleOn: boolean | null;
  /** Idle runs are on but cannot start (helper down or not started, no tool, old helper, refused, no answer). */
  idleBlocked: boolean;
  /** False when this host cannot open a folder window: Open is then not drawn. */
  canOpen: boolean;
  /**
   * W11: the all-projects developer list (each project's name, folder and whether the tool may change it), moved here from
   * Settings: the list is about every project, so it belongs with the one central Projects page. Null unless developer
   * functions are on, and while the list is unread.
   */
  developerProjects: { name: string; path: string; approved: boolean; protected: boolean }[] | null;
}

/** Memory keys of this tab. */
const BUSY = "projects.busy";
const NOTE = "projects.note";
/** Saved "Background" values the settings check has not read back yet, by project name. */
const SAVED = "projects.saved";
/** The settings result in place at a Try Again click; while it is still the newest, the retry is under way. */
const RETRY = "projects.retry";
/** Allow Changes (and Undo) results the settings check has not read back yet, by project name. */
const ALLOWED = "projects.allowed";
/** The VS Code setting of idle runs (catalog row A20), without the "saropaTranslate." prefix. */
const IDLE_SETTING = "run.backgroundWhenIdle";

/** The newest project list, or the last good one while a recheck failed. */
function listOf(ctx: TabContext): { at: string | null; ok: boolean; projects: ListedProject[] | null; error: ProjectsView["error"] } {
  const result = ctx.check<SettingsData>("settings");
  if (!result) {
    return { at: null, ok: true, projects: null, error: null };
  }
  // A failed recheck keeps the last good list (style guide 4: "Last good check").
  const data = result.data ?? result.lastGood?.data ?? null;
  // Fix: the failed run's time was shown as when the list was checked; the list on screen is the older one.
  const at = !result.data && result.lastGood ? result.lastGood.at : result.at;
  const error = result.ok ? null : { line: result.error?.line || ctx.t("The list of projects could not be read."),
    logRef: result.error?.log ? ctx.ref(result.error.log) : null, cause: causeCard(ctx, result.error?.cause, "cause:projects") };
  // The settings view can be read while the project list cannot (it is an extra of that check): a failure too.
  const listError = data && !data.projects ? { line: ctx.t("The list of projects could not be read."), logRef: null } : null;
  return { at, ok: result.ok && !listError, projects: data?.projects ?? null, error: error ?? listError };
}

/** A saved "Background" value, and the settings result that was the newest when it was saved. */
interface SavedValue {
  on: boolean;
  basis: unknown;
}

/**
 * Whether a project is in background runs, as the screen should show it now.
 *
 * Fix: the row stopped waiting as soon as the save ended, before the list was read again, so the switch
 * flipped back and then forward. The saved value holds until a newer good settings result arrives (the same
 * rule as approval.ts approvedNow); a failed reread carries only the old list, so it does not retire it.
 */
function activeOf(ctx: TabContext, project: ListedProject): boolean {
  const saved = ctx.memory[SAVED] as Record<string, SavedValue> | undefined;
  const mine = saved?.[project.name];
  if (mine) {
    const now = ctx.check<SettingsData>("settings");
    if (now === mine.basis || !now?.ok) {
      return mine.on;
    }
    delete saved![project.name];
  }
  return project.active === true;
}

/** True when idle runs are on and something stops all of them that no single project's row can say. */
function idleBlockedNow(ctx: TabContext): boolean {
  const view = ctx.idleRuns?.view();
  // "no_projects" is the helper answering with a reason per project: the rows say it, each with its fix.
  return !!view && view.on && view.phase === "blocked" && view.why !== "no_projects";
}

/** A click's own approval result, until a newer settings check replaces the list it was made against. */
interface Allowed {
  allowed: boolean;
  basis: unknown;
}

/** Whether changes to the project are allowed, as the newest click or list says. */
function allowedOf(ctx: TabContext, project: ListedProject): boolean | undefined {
  const mine = (ctx.memory[ALLOWED] as Record<string, Allowed> | undefined)?.[project.name];
  // The list read before the click is stale; a newer one is the authority.
  return mine && mine.basis === ctx.check<SettingsData>("settings") ? mine.allowed : project.migration_approved;
}

/** The idle state of one project from the helper's last answer (services/idleRuns.ts), while idle runs are on. */
function idleOf(ctx: TabContext, project: ListedProject, on: boolean): ProjectRow["idle"] {
  const name = project.name;
  // A protected project is never written whatever the switches say, so its row always says why.
  if (project.protected === true) {
    return "read_only";
  }
  const view = ctx.idleRuns?.view();
  // Only a helper that answered says anything about a project. Fix: with the helper down, not started or
  // refusing, the skip list is empty, so every project read "Waiting for idle time." although nothing waited.
  const answered = view?.phase === "ready" || (view?.phase === "blocked" && view.why === "no_projects");
  if (!view || !view.on || !answered || !on) {
    return null;
  }
  const skip = view.skipped.find((s) => s.project === name);
  if (!skip) {
    // No reason given: the helper queued its job at the last ask.
    return "waiting";
  }
  switch (skip.why) {
    case "already_queued":
      return "waiting";
    case "nothing_missing":
      return "nothing";
    case "read_only":
      return "read_only";
    case "changes_not_allowed":
      // Fix: just after Allow Changes the helper's answer is still the old one; no warning, no button, until it asks again.
      return allowedOf(ctx, project) === true ? null : "blocked_changes";
    case "unreadable":
      return "blocked_unreadable";
    default:
      // "not_included" cannot apply to a project that is on (an older answer); a newer helper's code says nothing.
      return null;
  }
}

/**
 * The running helper job of one project, or null. The match is the job's `project` against the registry name,
 * as Activity labels its rows; only state "running" counts (queued and paused jobs are not at work).
 */
function runningJobOf(ctx: TabContext, name: string): { item: string | null } | null {
  const job = (ctx.jobs?.() ?? []).find((j) => j.state === "running" && j.project === name);
  if (!job) {
    return null;
  }
  // The same current-item text Activity builds from progress.item (text and key); no bar, pace or percent here
  // (style guide 2.6: progress lives on Activity only).
  const item = job.progress?.item ? [job.progress.item.text, job.progress.item.key].filter(Boolean).join(": ") || null : null;
  return { item };
}

/** The view model. */
function state(ctx: TabContext): ProjectsView {
  const idleSetting = ctx.setting ? ctx.setting(IDLE_SETTING) : undefined;
  const base: ProjectsView = { status: "loading", prereq: null, checkedAt: null, error: null, lastGood: false, retrying: false,
    rows: [], busy: (ctx.memory[BUSY] as ProjectsView["busy"]) ?? null, note: (ctx.memory[NOTE] as ProjectsNote | undefined) ?? null,
    idleOn: typeof idleSetting === "boolean" ? idleSetting : null, idleBlocked: idleBlockedNow(ctx), canOpen: !!ctx.openProject, developerProjects: null };
  // Fix: without Python or the tool files the settings check never runs, so the screen stayed a skeleton.
  // "no_folder" is not a reason here: this page is about every project, not the one open in the window.
  const pre = ctx.check<{ state: string }>("prereq");
  const prereq = pre?.ok && pre.data ? pre.data.state : null;
  if (prereq && prereq !== "ok" && prereq !== "no_folder") {
    return { ...base, status: "unavailable", prereq };
  }
  // A Try Again is under way while the result it was clicked on is still the newest.
  const retrying = !!ctx.memory[RETRY] && ctx.memory[RETRY] === ctx.check<SettingsData>("settings");
  const list = listOf(ctx);
  if (!list.at) {
    return base;
  }
  if (!list.projects) {
    return { ...base, status: "failed", checkedAt: list.at, error: list.error, retrying };
  }
  const here = ctx.project ? projectKey(ctx.project.folder) : null;
  const n = list.projects.length;
  // The tool lists projects in priority order already; the rank it sends is kept, the position is the fallback.
  const rows = list.projects.map((p, i): ProjectRow => {
    const on = activeOf(ctx, p);
    const job = runningJobOf(ctx, p.name);
    const idle = idleOf(ctx, p, on);
    const row: ProjectRow = { name: p.name, folder: p.path, rank: typeof p.rank === "number" ? p.rank : i + 1, on,
      here: here !== null && projectKey(p.path) === here, canUp: i > 0, canDown: i < n - 1, idle,
      running: !!job, runningItem: job?.item ?? null };
    // The one-click Allow Changes of a blocked row; a host without one-click tokens draws no button.
    if (idle === "blocked_changes" && ctx.oneClick) {
      const key = approvalKey(p.name);
      row.allow = { allowed: false, token: ctx.oneClick(key, { name: p.name } satisfies Pending), ...oneClickExtras(ctx, key) };
    }
    const skip = idle === "blocked_unreadable" ? ctx.idleRuns?.view().skipped.find((s) => s.project === p.name) : undefined;
    // The screen gets a token for the file, never its path as something to run.
    if (skip) {
      row.problem = { noSettings: skip.cause === "no_settings", reason: skip.reason ?? "",
        file: skip.file ? { name: path.basename(skip.file), ref: ctx.ref(skip.file) } : null };
    }
    return row;
  });
  // W11: developer functions only, and read only: approval here is the blocked row's own Allow Changes.
  const developerProjects = ctx.dev ? list.projects.map((p) => ({ name: p.name, path: p.path, approved: p.migration_approved === true,
    protected: p.protected === true })) : null;
  return { ...base, status: "ok", checkedAt: list.at, error: list.error, lastGood: !list.ok, retrying, rows, developerProjects };
}

/** The project the screen named, from the newest list only (the screen never sends a path). */
function projectNamed(ctx: TabContext, name: unknown): ListedProject | null {
  const projects = listOf(ctx).projects;
  return typeof name === "string" && projects ? projects.find((p) => p.name === name) ?? null : null;
}

/** Run one `projects` registry change with the row busy, then read the list again. */
async function save(ctx: TabContext, name: string, what: "include" | "move", args: string[],
  retry: ProjectsNote["retry"], on?: boolean): Promise<void> {
  // One change at a time: two saves of the registry could race on its file.
  if (ctx.memory[BUSY]) {
    return;
  }
  ctx.memory[BUSY] = { name, what };
  ctx.memory[NOTE] = null;
  ctx.refresh();
  let saved = false;
  try {
    const outcome = await ctx.run({ label: ctx.t("Saving the project list"), script: "translate", args: ["projects", ...args],
      log: "onFailure", resultInTab: true });
    // A saved change shows as the changed row (style guide 7.12): only a refusal gets a line.
    saved = outcome.ok;
    // The switch keeps the saved value until the list has been read again (activeOf).
    if (saved && on !== undefined) {
      ctx.memory[SAVED] = { ...(ctx.memory[SAVED] as Record<string, SavedValue> | undefined),
        [name]: { on, basis: ctx.check<SettingsData>("settings") } };
    }
    if (!outcome.ok) {
      ctx.memory[NOTE] = { name, code: "refused", text: outcome.message || outcome.summary,
        logRef: outcome.log ? ctx.ref(outcome.log) : null, retry } satisfies ProjectsNote;
    }
  } catch (err) {
    ctx.log?.(`projects ${args.join(" ")} threw: ${String((err as Error)?.message || err)}`);
    // Plain words around the error's first line (style guide 7.15); the raw error went to the log above.
    ctx.memory[NOTE] = { name, code: "refused", text: thrownReason(ctx.t, err), logRef: null, retry } satisfies ProjectsNote;
  } finally {
    ctx.memory[BUSY] = null;
    // Translate (and Languages) show the same value read-only, from the same check.
    ctx.requestCheck("settings", `projects ${what}`);
    ctx.refresh();
  }
  // Fix: a project just turned on got no idle job until the next regular ask, up to 30 minutes later.
  // retry() asks the helper again now; it does nothing while idle runs are off. Not awaited: the click is done.
  if (saved && on === true) {
    void ctx.idleRuns?.retry().catch((err) => {
      ctx.log?.(`idle runs retry threw: ${String((err as Error)?.message || err)}`);
      // Also in the error log: the click is already done, so this is the only place the failure can be seen.
      reportError("projects idle runs retry", err, { quiet: true, severity: "warning",
        what: ctx.t("The background helper could not be asked for new translation jobs right away.") });
    });
  }
}

/** Ask the helper to check every project again; a failure is logged, and the row keeps its warning. */
async function askAgain(ctx: TabContext): Promise<void> {
  try {
    await ctx.idleRuns?.retry();
  } catch (err) {
    ctx.log?.(`idle runs retry threw: ${String((err as Error)?.message || err)}`);
    // Also in the error log: the click is already done, so this is the only place the failure can be seen.
    reportError("projects idle runs retry", err, { quiet: true, severity: "warning",
      what: ctx.t("The background helper could not be asked for new translation jobs right away.") });
  }
}

/** Allow (or, as its Undo, disallow) changes to one listed project; the row says the outcome. */
async function setAllowed(ctx: TabContext, project: ListedProject, allow: boolean): Promise<void> {
  // One change at a time, as for the other registry changes; a protected project is never offered this.
  if (ctx.memory[BUSY] || project.protected === true) {
    ctx.refresh();
    return;
  }
  ctx.memory[BUSY] = { name: project.name, what: "allow" };
  ctx.memory[NOTE] = null;
  ctx.refresh();
  try {
    const result = await changeApproval(ctx, project.name, allow);
    if (result.ok) {
      ctx.memory[ALLOWED] = { ...(ctx.memory[ALLOWED] as Record<string, Allowed> | undefined),
        [project.name]: { allowed: allow, basis: ctx.check<SettingsData>("settings") } };
    }
    ctx.memory[NOTE] = result.ok
      // Undo is offered only on the line that allowed: taking the Undo leaves the warning and its button.
      ? { name: project.name, code: allow ? "allowed" : "disallowed" } satisfies ProjectsNote
      : { name: project.name, code: "allow_failed", text: result.line, logRef: result.log ? ctx.ref(result.log) : null } satisfies ProjectsNote;
  } catch (err) {
    ctx.log?.(`projects approval threw: ${String((err as Error)?.message || err)}`);
    ctx.memory[NOTE] = { name: project.name, code: "allow_failed", text: thrownReason(ctx.t, err), logRef: null } satisfies ProjectsNote;
  } finally {
    ctx.memory[BUSY] = null;
    ctx.requestCheck("settings", "approval changed");
    ctx.refresh();
  }
  // The row's idle line comes from the helper's answer, so it is asked again now, not in 30 minutes.
  void askAgain(ctx);
}

/** The click on a row's Allow Changes (a one-click token, so it counts as the owner's own yes). */
async function confirm(_id: string, ctx: TabContext): Promise<void> {
  const pending = ctx.confirmData() as Pending | null;
  const project = pending ? projectNamed(ctx, pending.name) : null;
  // The list changed since the button was drawn: nothing runs, and the list says so.
  if (!project) {
    ctx.memory[NOTE] = { name: pending?.name ?? "", code: "stale" } satisfies ProjectsNote;
    ctx.requestCheck("settings", "projects stale name");
    ctx.refresh();
    return;
  }
  await setAllowed(ctx, project, true);
}

/** One click from the screen. Every op ends with a visible change (a waiting row, then the new list or a line). */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  if (op === "recheck") {
    ctx.memory[NOTE] = null;
    ctx.memory[RETRY] = ctx.check<SettingsData>("settings");
    ctx.requestCheck("settings", "projects try again");
    ctx.refresh();
    return;
  }
  const project = projectNamed(ctx, a.name);
  // A name not in the newest list (removed, or an old screen): say nothing changed instead of guessing.
  if (!project) {
    ctx.memory[NOTE] = { name: typeof a.name === "string" ? a.name : "", code: "stale" } satisfies ProjectsNote;
    // Fix: the line said the list was read again, but no read was asked for.
    ctx.requestCheck("settings", "projects stale name");
    ctx.refresh();
    return;
  }
  switch (op) {
    case "disallow": {
      // Undo of Allow Changes: taking the permission back is the safe direction, so it needs no token.
      await setAllowed(ctx, project, false);
      return;
    }
    case "check_again": {
      if (ctx.memory[BUSY]) {
        ctx.refresh();
        return;
      }
      ctx.memory[BUSY] = { name: project.name, what: "check" };
      ctx.memory[NOTE] = null;
      ctx.refresh();
      await askAgain(ctx);
      ctx.memory[BUSY] = null;
      ctx.refresh();
      return;
    }
    case "include": {
      // Only a real boolean from the switch; the value already in use saves nothing.
      if (typeof a.on !== "boolean" || a.on === activeOf(ctx, project)) {
        ctx.refresh();
        return;
      }
      await save(ctx, project.name, "include", ["set-active", project.name, a.on ? "on" : "off"],
        { op: "include", args: { name: project.name, on: a.on } }, a.on);
      return;
    }
    case "move": {
      const direction = a.direction === "up" || a.direction === "down" ? a.direction : null;
      if (!direction) {
        ctx.refresh();
        return;
      }
      await save(ctx, project.name, "move", ["move", project.name, direction], { op: "move", args: { name: project.name, direction } });
      return;
    }
    case "open": {
      // The host opens the folder the tool listed, never a path from the screen.
      if (!ctx.openProject || ctx.memory[BUSY]) {
        ctx.refresh();
        return;
      }
      ctx.memory[BUSY] = { name: project.name, what: "open" };
      ctx.memory[NOTE] = null;
      ctx.refresh();
      let opened = false;
      try {
        opened = await ctx.openProject(project.path);
      } finally {
        ctx.memory[BUSY] = null;
        // A window that opened is its own outcome; only a failure needs a line.
        ctx.memory[NOTE] = opened ? null : { name: project.name, code: "open_failed", retry: { op: "open", args: { name: project.name } } } satisfies ProjectsNote;
        ctx.refresh();
      }
      return;
    }
    default:
      // An unknown op still redraws, so the click is never without an outcome.
      ctx.refresh();
  }
}

/** The CLI functions behind this tab (owner rule R34: every CLI function has a control). */
const controls: ControlSpec[] = [
  // The label is the switch's visible word.
  { fn: "projects.set_active", label: "Background", gate: "write" },
  { fn: "projects.move", label: "Move Up / Move Down", gate: "write" },
  // W11: the read-only list of every project and whether changes are allowed, developer functions only (moved from Settings).
  { fn: "projects.list", label: "Checked Projects", gate: "dev" },
];

export const controller: TabController = {
  id: "projects",
  // W11: the one central list is machine-wide, so it is on the "This PC" screen.
  section: "pc",
  // The prerequisite first on every tab; the settings check reads the project list (`projects list --json`).
  checks: ["prereq", "settings"],
  controls,
  state,
  // The number of registered projects: the sidebar's Projects entry shows it as a plain count pill (sidebarModel
  // COUNTED_TABS, unit in its tooltip). Null while the list is unread or failed, so a failed read shows no 0.
  count: (ctx) => listOf(ctx).projects?.length || null,
  handle,
  confirm,
  /** Every click's result line is drawn in the row that owns it, so no anchor is needed for a run bar. */
  anchor: () => null,
};
