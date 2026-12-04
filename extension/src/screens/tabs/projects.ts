/*
 * Setup > Projects (UI plan 4.3b, owner ruling: one central page). The one tool-wide list of projects, in the
 * owner's priority order, with exactly two choices per project:
 *
 *   - "Background runs: On / Off": whether background and idle runs translate the project (registry `active`,
 *     row E1; `projects set-active NAME on|off`). Projects start off. This is the only place it is edited;
 *     project screens show it read-only with a link here.
 *   - Move Up / Move Down: the priority order (`projects move NAME up|down`). Idle jobs are queued in it.
 *
 * Plus Open, which opens the project's folder in a new VS Code window, because every granular setting of a
 * project is set inside that project (the ruling): a project screen never sets another project's options,
 * and this page sets nothing else.
 *
 * Warnings and their fixes (style guide 7.11):
 *   - the list could not be read: Try Again (a new settings check) and Open Log when one was written;
 *   - a save refused: the tool's reason in the row, with Try Again (the same click again);
 *   - a project whose idle job cannot be made (changes not allowed, unreadable): Open, where it is fixed.
 * Off, and idle runs being off, are neutral: nothing is wrong.
 *
 * No vscode import: the host hands in openProject (extension.ts) and the tests a fake.
 */
import { ListedProject, SettingsData } from "../../checks/kinds/settings";
import { projectKey } from "../runService";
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
  idle: "waiting" | "nothing" | "blocked_changes" | "blocked_unreadable" | null;
}

/** The result line of the last click on a row (codes the screen turns into words; `text` is the tool's reason). */
export interface ProjectsNote {
  name: string;
  code: "refused" | "open_failed" | "stale";
  text?: string;
  logRef?: string | null;
  /** The op to repeat on Try Again, so the fix is the same click. */
  retry?: { op: string; args: Record<string, unknown> } | null;
}

/** The view model of the tab. */
export interface ProjectsView {
  /** loading: the first read runs; failed: the list could not be read and no earlier one is kept; ok: the list. */
  status: "loading" | "failed" | "ok";
  checkedAt: string | null;
  error: { line: string; logRef: string | null } | null;
  /** True while an earlier list is shown because the newest read failed. */
  lastGood: boolean;
  rows: ProjectRow[];
  /** The row being saved and how: its switch or arrows wait, nothing else on it can start. */
  busy: { name: string; what: "include" | "move" | "open" } | null;
  note: ProjectsNote | null;
  /** "Translate when the PC is idle" (A20): true, false, or null when this host cannot say. */
  idleOn: boolean | null;
  /** False when this host cannot open a folder window: Open is then not drawn. */
  canOpen: boolean;
}

/** Memory keys of this tab. */
const BUSY = "projects.busy";
const NOTE = "projects.note";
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
  const error = result.ok ? null : { line: result.error?.line || ctx.t("The list of projects could not be read."),
    logRef: result.error?.log ? ctx.ref(result.error.log) : null };
  // The settings view can be read while the project list cannot (it is an extra of that check): a failure too.
  const listError = data && !data.projects ? { line: ctx.t("The list of projects could not be read."), logRef: null } : null;
  return { at: result.at, ok: result.ok && !listError, projects: data?.projects ?? null, error: error ?? listError };
}

/** The idle state of one project from the helper's last answer (services/idleRuns.ts), while idle runs are on. */
function idleOf(ctx: TabContext, name: string, on: boolean): ProjectRow["idle"] {
  const view = ctx.idleRuns?.view();
  // Off, or the helper has not answered (still starting, or past its limit): the row says nothing about idle runs.
  if (!view || !view.on || view.phase === "off" || view.phase === "starting" || view.why === "no_answer" || !on) {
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
    case "changes_not_allowed":
      return "blocked_changes";
    case "unreadable":
      return "blocked_unreadable";
    default:
      // "not_included" cannot apply to a project that is on (an older answer); a newer helper's code says nothing.
      return null;
  }
}

/** The view model. */
function state(ctx: TabContext): ProjectsView {
  const idleSetting = ctx.setting ? ctx.setting(IDLE_SETTING) : undefined;
  const base: ProjectsView = { status: "loading", checkedAt: null, error: null, lastGood: false, rows: [],
    busy: (ctx.memory[BUSY] as ProjectsView["busy"]) ?? null, note: (ctx.memory[NOTE] as ProjectsNote | undefined) ?? null,
    idleOn: typeof idleSetting === "boolean" ? idleSetting : null, canOpen: !!ctx.openProject };
  const list = listOf(ctx);
  if (!list.at) {
    return base;
  }
  if (!list.projects) {
    return { ...base, status: "failed", checkedAt: list.at, error: list.error };
  }
  const here = ctx.project ? projectKey(ctx.project.folder) : null;
  const n = list.projects.length;
  // The tool lists projects in priority order already; the rank it sends is kept, the position is the fallback.
  const rows = list.projects.map((p, i): ProjectRow => ({
    name: p.name, folder: p.path, rank: typeof p.rank === "number" ? p.rank : i + 1, on: p.active === true,
    here: here !== null && projectKey(p.path) === here, canUp: i > 0, canDown: i < n - 1,
    idle: idleOf(ctx, p.name, p.active === true),
  }));
  return { ...base, status: "ok", checkedAt: list.at, error: list.error, lastGood: !list.ok, rows };
}

/** The project the screen named, from the newest list only (the screen never sends a path). */
function projectNamed(ctx: TabContext, name: unknown): ListedProject | null {
  const projects = listOf(ctx).projects;
  return typeof name === "string" && projects ? projects.find((p) => p.name === name) ?? null : null;
}

/** Run one `projects` registry change with the row busy, then read the list again. */
async function save(ctx: TabContext, name: string, what: "include" | "move", args: string[],
  retry: ProjectsNote["retry"]): Promise<void> {
  // One change at a time: two saves of the registry could race on its file.
  if (ctx.memory[BUSY]) {
    return;
  }
  ctx.memory[BUSY] = { name, what };
  ctx.memory[NOTE] = null;
  ctx.refresh();
  try {
    const outcome = await ctx.run({ label: ctx.t("Saving the project list"), script: "translate", args: ["projects", ...args],
      log: "onFailure", resultInTab: true });
    // A saved change shows as the changed row (style guide 7.12): only a refusal gets a line.
    if (!outcome.ok) {
      ctx.memory[NOTE] = { name, code: "refused", text: outcome.message || outcome.summary,
        logRef: outcome.log ? ctx.ref(outcome.log) : null, retry } satisfies ProjectsNote;
    }
  } catch (err) {
    ctx.log?.(`projects ${args.join(" ")} threw: ${String((err as Error)?.message || err)}`);
    ctx.memory[NOTE] = { name, code: "refused", text: String((err as Error)?.message || err), logRef: null, retry } satisfies ProjectsNote;
  } finally {
    ctx.memory[BUSY] = null;
    // Translate (and Languages) show the same value read-only, from the same check.
    ctx.requestCheck("settings", `projects ${what}`);
    ctx.refresh();
  }
}

/** One click from the screen. Every op ends with a visible change (a waiting row, then the new list or a line). */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  if (op === "recheck") {
    ctx.memory[NOTE] = null;
    ctx.requestCheck("settings", "projects try again");
    ctx.refresh();
    return;
  }
  const project = projectNamed(ctx, a.name);
  // A name not in the newest list (removed, or an old screen): say nothing changed instead of guessing.
  if (!project) {
    ctx.memory[NOTE] = { name: typeof a.name === "string" ? a.name : "", code: "stale" } satisfies ProjectsNote;
    ctx.refresh();
    return;
  }
  switch (op) {
    case "include": {
      // Only a real boolean from the switch; the value already in use saves nothing.
      if (typeof a.on !== "boolean" || a.on === (project.active === true)) {
        ctx.refresh();
        return;
      }
      await save(ctx, project.name, "include", ["set-active", project.name, a.on ? "on" : "off"],
        { op: "include", args: { name: project.name, on: a.on } });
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
  { fn: "projects.set_active", label: "Background Runs", gate: "write" },
  { fn: "projects.move", label: "Move Up / Move Down", gate: "write" },
];

export const controller: TabController = {
  id: "projects",
  section: "setup",
  // The prerequisite first on every tab; the settings check reads the project list (`projects list --json`).
  checks: ["prereq", "settings"],
  controls,
  state,
  // No number in the sidebar or the tab strip (style guide 2.2 counts four tabs only).
  count: () => null,
  handle,
  /** Every click's result line is drawn in the row that owns it, so no anchor is needed for a run bar. */
  anchor: () => null,
};
