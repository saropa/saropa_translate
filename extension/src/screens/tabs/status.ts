/*
 * Translate > Status (plans/overview_status_and_finish.md section 1): one row per project, the open one first,
 * with a status, one percent and links. No detail: the language table stays on Translate and the texts on
 * Problems. Every number is the tool's own saved count (checks/kinds/status.ts), so opening this screen
 * checks and translates nothing.
 *
 * Warnings and their fixes (style guide 7.11):
 *   - texts left (open project): Translate, and Show Problems when some are broken;
 *   - texts left or unreadable files (another project): Open Project;
 *   - an unreadable language file (open project): Open Translate, whose card names the file and its fix;
 *   - the list could not be read: Try Again, and Open Log when one was written;
 *   - Python or the tool files missing: Open Engine;
 *   - a window that did not open: said in the row, and Open Project is the same click again.
 * A read-only project, a project never checked, a missing folder, warnings and set-aside texts are neutral
 * information. Review is optional and never changes a status or a percent.
 *
 * No vscode import.
 */
import { OverviewHistory, ProjectCheck } from "../../checks/types";
import { ProjectStatus, StatusData } from "../../checks/kinds/status";
import { ListedProject, SettingsData } from "../../checks/kinds/settings";
import { projectKey } from "../runService";
import { ControlSpec, TabContext, TabController } from "../tab";
import { UndoLine, isUndoData, offerUndo, runUndo, undoLine } from "../undo";

/** What a row says in one icon and a few words; the screen words each code. */
export type RowState = "done" | "left" | "translating" | "unchecked" | "no_folder" | "unreadable" | "no_texts";

/** One project's row. */
export interface StatusRow {
  name: string;
  here: boolean;
  state: RowState;
  /** The icon's level; null is neutral (nothing to clear, or nothing that can). */
  level: "ok" | "attention" | "problem" | "checking" | null;
  pct: number | null;
  left: number;
  broken: number;
  warnings: number;
  checkedAt: string | null;
  /** Texts the background job set aside; 0 when none or unknown. */
  setAside: number;
  /** Tokens of the files to open; a link with nothing to open is absent. */
  links: { config?: string; log?: string; report?: string; handover?: string };
  /** The Undo of the background job's regional English, when there is one. */
  undo: UndoLine | null;
  /** True when a click on Open Project did not open a window. */
  openFailed: boolean;
  opening: boolean;
}

/** The view model of the tab. */
export interface StatusView {
  status: "loading" | "unavailable" | "failed" | "ok";
  prereq: string | null;
  error: { line: string; logRef: string | null } | null;
  rows: StatusRow[];
  canOpen: boolean;
  /** Progress over time of the open project; null while there is none to draw. */
  progress: { name: string; history: { name: string; progress: unknown } | null;
    languages: { locale: string; name: string; cleanPct: number | null }[] } | null;
}

/** Memory keys: the row whose window is opening or did not open, and the rule runs already offered an Undo. */
const OPENING = "status.opening";
const FAILED = "status.openFailed";
const OFFERED = "status.offered";

/** The newest rows, or the last good ones while a recheck failed. */
function rowsOf(ctx: TabContext): ProjectStatus[] | null {
  const result = ctx.check<StatusData>("status");
  return result?.data?.projects ?? result?.lastGood?.data.projects ?? null;
}

/** True when the tool never writes this project, so nothing on this screen may ask for it to be changed. */
function readOnly(ctx: TabContext, name: string): boolean {
  const list: ListedProject[] | null | undefined = ctx.check<SettingsData>("settings")?.data?.projects;
  return !!list?.find((p) => p.name === name)?.protected;
}

/** The card key of a row's Undo. */
function cardOf(name: string): string {
  return `rule:${name}`;
}

/** Offer the Undo of a new rule run once; a taken Undo's result line stays until a newer run appears. */
function offerRuleUndo(ctx: TabContext, project: ProjectStatus, here: boolean): void {
  if (!project.rule_run) {
    return;
  }
  const offered = (ctx.memory[OFFERED] as Record<string, string> | undefined) ?? {};
  if (offered[project.name] === project.rule_run) {
    return;
  }
  ctx.memory[OFFERED] = { ...offered, [project.name]: project.rule_run };
  offerUndo(ctx, cardOf(project.name), {
    run: project.rule_run, project: project.name,
    text: ctx.t("A background job wrote regional English. A backup is kept."),
    done: ctx.t("Undone. The background job leaves these texts alone."),
    recheck: here ? ["status", "project"] : ["status"],
    // Another project's write: the open project's approval says nothing about it; the tool checks its own.
    ...(here ? { locales: "all" as const } : { otherProject: true as const }),
  });
}

/** How many texts of *name* the background job set aside, from the helper's last answer. */
function setAsideOf(ctx: TabContext, name: string): number {
  const view = ctx.idleRuns?.view();
  return view?.on ? view.skipped.find((s) => s.project === name)?.set_aside ?? 0 : 0;
}

/** One row from the saved result. */
function rowOf(ctx: TabContext, project: ProjectStatus, here: boolean): StatusRow {
  const count = project.coverage;
  const running = (ctx.jobs?.() ?? []).some((j) => j.state === "running" && j.project === project.name);
  const state: RowState = !project.found ? "no_folder" : running ? "translating" : !count ? "unchecked"
    : count.unreadable ? "unreadable" : count.pct === null ? "no_texts" : count.left ? "left" : "done";
  // A warning color only where a button of this row can act: a read-only project's row is information.
  const fixable = !readOnly(ctx, project.name) && (here || !!ctx.openProject);
  const level: StatusRow["level"] = state === "done" ? "ok" : state === "translating" ? "checking"
    : state === "left" && fixable ? "attention" : state === "unreadable" && fixable ? "problem" : null;
  offerRuleUndo(ctx, project, here);
  const links: StatusRow["links"] = {};
  for (const kind of ["config", "log", "report", "handover"] as const) {
    const file = project[kind];
    // The screen gets a token, never a path to run.
    if (file) {
      links[kind] = ctx.ref(file);
    }
  }
  return { name: project.name, here, state, level, pct: count?.pct ?? null, left: count?.left ?? 0, broken: count?.broken ?? 0,
    warnings: count?.warnings ?? 0, checkedAt: project.checked_at, setAside: setAsideOf(ctx, project.name), links,
    undo: undoLine(ctx, cardOf(project.name)), openFailed: ctx.memory[FAILED] === project.name,
    opening: ctx.memory[OPENING] === project.name };
}

/** Progress over time of the open project: the history check's points and the languages' names. */
function progressOf(ctx: TabContext): StatusView["progress"] {
  if (!ctx.project) {
    return null;
  }
  const history = ctx.check<OverviewHistory>("history")?.data ?? null;
  const project = ctx.check<ProjectCheck>("project")?.data ?? null;
  return { name: ctx.project.name,
    history: history?.progress ? { name: history.name, progress: history.progress } : null,
    languages: (project?.languages ?? []).map((l) => ({ locale: l.locale, name: l.name, cleanPct: l.clean_pct === null ? null : Number(l.clean_pct) })) };
}

/** The view model. */
function state(ctx: TabContext): StatusView {
  const base: StatusView = { status: "loading", prereq: null, error: null, rows: [], canOpen: !!ctx.openProject, progress: null };
  // Without Python or the tool files the read never runs, so the screen would stay a skeleton.
  const pre = ctx.check<{ state: string }>("prereq");
  const prereq = pre?.ok && pre.data ? pre.data.state : null;
  if (prereq && prereq !== "ok" && prereq !== "no_folder") {
    return { ...base, status: "unavailable", prereq };
  }
  const result = ctx.check<StatusData>("status");
  if (!result) {
    return base;
  }
  const error = result.ok ? null : { line: result.error?.line || ctx.t("The status of the projects could not be read."),
    logRef: result.error?.log ? ctx.ref(result.error.log) : null };
  const projects = rowsOf(ctx);
  if (!projects) {
    return { ...base, status: "failed", error };
  }
  const mine = ctx.project ? projectKey(ctx.project.folder) : null;
  const here = (p: ProjectStatus): boolean => mine !== null && projectKey(p.path) === mine;
  // The open project first; the others keep the owner's priority order.
  const ordered = [...projects.filter(here), ...projects.filter((p) => !here(p))];
  return { ...base, status: "ok", error, rows: ordered.map((p) => rowOf(ctx, p, here(p))), progress: progressOf(ctx) };
}

/** One click from the screen; every op ends in a visible change. */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  if (op === "recheck") {
    ctx.requestCheck("status", "status try again");
    ctx.refresh();
    return;
  }
  if (op === "open") {
    const name = (args as { name?: unknown } | null)?.name;
    // The folder comes from the tool's list, never from the screen.
    const project = rowsOf(ctx)?.find((p) => p.name === name);
    if (!project || !ctx.openProject || ctx.memory[OPENING]) {
      ctx.requestCheck("status", "status stale name");
      ctx.refresh();
      return;
    }
    ctx.memory[OPENING] = project.name;
    ctx.memory[FAILED] = null;
    ctx.refresh();
    let opened = false;
    try {
      opened = await ctx.openProject(project.path);
    } finally {
      ctx.memory[OPENING] = null;
      ctx.memory[FAILED] = opened ? null : project.name;
      ctx.refresh();
    }
    return;
  }
  // An unknown op still redraws, so the click is never without an outcome.
  ctx.refresh();
}

/** The Undo button's click. */
async function confirm(_id: string, ctx: TabContext): Promise<void> {
  const data = ctx.confirmData();
  if (isUndoData(data)) {
    await runUndo(ctx, data);
    return;
  }
  ctx.refresh();
}

/** The CLI functions behind this tab. */
const controls: ControlSpec[] = [
  { fn: "projects.status", label: "Status", gate: "auto" },
  // Progress over time, moved here from the Translate home.
  { fn: "status.progress", label: "Progress over time", gate: "auto" },
];

export const controller: TabController = {
  id: "status",
  section: "run",
  // The saved rows only: the project check and the history run by their own triggers, never because of this screen.
  checks: ["prereq", "status"],
  watches: ["project", "history", "settings"],
  controls,
  state,
  // The sidebar shows the count on the Translate row and in this row's tooltip, so no number is repeated here.
  count: () => null,
  handle,
  confirm,
  /** A row's Undo draws its run line in that row. */
  anchor: (op, args) => (op === "oneClick" && typeof args === "string" && args.startsWith("undo:") ? args.slice(5) : null),
};
