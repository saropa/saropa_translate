/*
 * Translate > Status (plans/overview_status_and_finish.md section 1): one row per project, the open one first,
 * with a status, one percent and links. No detail: the language table stays on Translate and the texts on
 * Problems. Every number is the tool's own saved count (checks/kinds/status.ts), so opening this screen
 * checks and translates nothing.
 *
 * The open project's row has Finish (statusFinish.ts), which shows its steps and any failure in that row.
 *
 * Warnings and their fixes (style guide 7.11):
 *   - texts left (open project): Finish, and Show Problems when some are broken;
 *   - changes not allowed: Allow Changes; Finish stopped or failed: why, the log, and Finish to continue;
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
import { NextStep } from "../coverage";
import { ReadyLanguages, readyLanguages } from "../readyLanguages";
import { approvalState } from "../approval";
import { projectKey } from "../runService";
import { stepped } from "../steps";
import { ControlSpec, FinishOffer, TabContext, TabController } from "../tab";
import { TimeLeftSamples, timeLeftLine } from "../timeLeft";
import { UndoLine, isUndoData, offerUndo, runUndo, undoLine } from "../undo";
import { languageName } from "./overview";
import { OpenTextsView, exportOpenTexts, importOpenTexts, openTextsView } from "./openTexts";
import { FinishView, allowFinish, copyFinish, finishView, finishing, importFinish, runFinish, stopFinish, undoRule } from "./statusFinish";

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
  /** Finish's button, progress and outcome; the open project's row only. */
  finish: FinishView | null;
  /**
   * What is left and its parts, which add up to it: the whole project, or the one language another screen asked for.
   * The open project's row only; null with nothing left or from a tool that gives no parts.
   */
  parts: { left: number; next: NextStep; locale: string | null } | null;
  /** The file of every open text for an AI (openTexts.ts); the open project's row only. */
  openTexts: OpenTextsView | null;
  /** Which languages can ship and why the others cannot; the open project's row only, null before its check. */
  ready: ReadyLanguages | null;
}

/** The view model of the tab. */
export interface StatusView {
  status: "loading" | "unavailable" | "failed" | "ok";
  prereq: string | null;
  error: { line: string; logRef: string | null } | null;
  rows: StatusRow[];
  canOpen: boolean;
  /** The open project's translation under way and its time left, as one sentence; null while none runs. Kept out of the row, so a new number never redraws the list. */
  timeLeft: string | null;
  /** Progress over time of the open project; null while there is none to draw. */
  progress: { name: string; history: { name: string; progress: unknown } | null;
    languages: { locale: string; name: string; cleanPct: number | null }[] } | null;
}

/** Memory keys: the row whose window is opening or did not open, and the rule runs already offered an Undo. */
const OPENING = "status.opening";
const FAILED = "status.openFailed";
const OFFERED = "status.offered";
const HERE = "status.here";
/** The language another screen's Finish link asked for; the open project's button then works on it alone. */
const ONLY = "status.finishLocale";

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

/** What is left of the project, or of the one language asked for, with the parts that add up to it. */
function partsOf(ctx: TabContext, count: ProjectStatus["coverage"], locale: string | null): StatusRow["parts"] {
  // One language's numbers are in the project check's row of it, from the same count as the whole.
  const row = locale ? ctx.check<ProjectCheck>("project")?.data?.languages?.find((l) => l.locale === locale) : null;
  const left = locale ? row?.left : count?.left;
  const next = locale ? row?.next : count?.next;
  return left && next ? { left, next, locale } : null;
}

/**
 * The number on Export for AI: the texts the file lists. With regional English left it lists fewer than are left, so
 * the button has no number then (null) rather than one that matches nothing beside it; 0 means there is no file to make.
 */
function exportCount(parts: StatusRow["parts"]): number | null {
  if (!parts) {
    return null;
  }
  const listed = parts.left - parts.next.rules;
  return listed && parts.next.rules ? null : listed;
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
  if (here) {
    // Finish's ops name the row, and the Undo lines of its model steps must find it (anchor below).
    ctx.memory[HERE] = project.name;
  }
  const links: StatusRow["links"] = {};
  for (const kind of ["config", "log", "report", "handover"] as const) {
    const file = project[kind];
    // The screen gets a token, never a path to run.
    if (file) {
      links[kind] = ctx.ref(file);
    }
  }
  const writable = here && !readOnly(ctx, project.name);
  const only = (ctx.memory[ONLY] as string | null | undefined) ?? null;
  const parts = here ? partsOf(ctx, count, only) : null;
  return { name: project.name, here, state, level, parts,
    openTexts: writable && (only ? parts : count?.left)
      ? openTextsView(ctx, project.name, only, exportCount(parts)) : null, pct: count?.pct ?? null, left: count?.left ?? 0, broken: count?.broken ?? 0,
    warnings: count?.warnings ?? 0, checkedAt: project.checked_at, setAside: setAsideOf(ctx, project.name), links,
    undo: undoLine(ctx, cardOf(project.name)), openFailed: ctx.memory[FAILED] === project.name,
    opening: ctx.memory[OPENING] === project.name,
    ready: here ? readyLanguages(ctx.t, (n) => n.toLocaleString("en-US"), ctx.check<ProjectCheck>("project")?.data) : null,
    // Finish writes only the open project, and never one the tool may not write.
    finish: writable
      ? finishView(ctx, project.name, state === "left" || state === "unreadable" || state === "unchecked",
        only) : null };
}

/**
 * The line with the time left, for a run of any tab, a background job or a Finish under way. Owner (2027-01-02): a full
 * translation takes days, and nothing on Status said when it ends.
 */
function timeLeftOf(ctx: TabContext, name: string): string | null {
  const flow = (ctx.memory as { finishRun?: { flow: { runId: string | null; progress: { done: number; total: number } | null } } | null }).finishRun?.flow;
  return timeLeftLine(ctx.t, {
    project: name, runs: ctx.allRuns?.() ?? [], jobs: ctx.jobs?.() ?? [], finish: flow ? { runId: flow.runId, progress: flow.progress } : null,
    languageName: (code) => languageName(ctx, code), number: (n) => n.toLocaleString("en-US"), now: Date.now(),
    samples: (ctx.memory.timeLeft ??= {}) as TimeLeftSamples });
}

/**
 * Finish as Translate offers it: one click for every language. Null where Finish may not write (a read-only project, or
 * Allow Changes still needed), so Translate never shows a button that would fail. Its own key: the row's button may be
 * for one language, and two meanings under one key would retire each other's token.
 */
export function finishOffer(ctx: TabContext): FinishOffer | null {
  if (!ctx.project) {
    return null;
  }
  const folder = projectKey(ctx.project.folder);
  const name = rowsOf(ctx)?.find((p) => projectKey(p.path) === folder)?.name ?? ctx.project.name;
  if (finishing(ctx)) {
    return { token: null, running: true };
  }
  if (readOnly(ctx, name) || approvalState(ctx) !== "ok_or_unknown" || !ctx.oneClick) {
    return null;
  }
  return { token: ctx.oneClick(`finishAll:${name}`, { kind: "finish", name }), running: false };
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
  const base: StatusView = { status: "loading", prereq: null, error: null, rows: [], canOpen: !!ctx.openProject, timeLeft: null, progress: null };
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
  const own = projects.find(here);
  return { ...base, status: "ok", error, timeLeft: own ? timeLeftOf(ctx, own.name) : null, rows: ordered.map((p) => rowOf(ctx, p, here(p))), progress: progressOf(ctx) };
}

/** One click from the screen; every op ends in a visible change. */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  // Finish and Import Answers start many runs: Stop holds across them (steps.ts).
  ctx = stepped(ctx);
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
  const name = String((args as { name?: unknown } | null)?.name ?? ctx.memory[HERE] ?? "");
  // The row's way back from one language to Finish for every language.
  if (op === "finishEvery") {
    ctx.memory[ONLY] = null;
    ctx.refresh();
    return;
  }
  // A language of the not-ready list: the row's blue button becomes Finish for it. Nothing starts here.
  if (op === "finishOnly") {
    const locale = (args as { locale?: unknown } | null)?.locale;
    ctx.memory[ONLY] = typeof locale === "string" && locale ? locale : null;
    ctx.refresh();
    return;
  }
  if (op === "finishStop") {
    stopFinish(ctx);
    return;
  }
  if (op === "finishCopy") {
    await copyFinish(ctx, name);
    return;
  }
  if (op === "finishImport") {
    await importFinish(ctx, name);
    return;
  }
  const only = (ctx.memory[ONLY] as string | null | undefined) ?? null;
  if (op === "openExport") {
    await exportOpenTexts(ctx, name, only);
    return;
  }
  // Finish writes the same files, so an import waits for it; the row says what runs.
  if ((op === "openImport" || op === "openPick") && !finishing(ctx)) {
    await importOpenTexts(ctx, name, only, op === "openPick");
    return;
  }
  const id = (args as { id?: unknown } | null)?.id;
  if (op === "finishUndo" && typeof id === "string" && !finishing(ctx)) {
    await undoRule(ctx, id);
  }
  // An unknown op still redraws, so the click is never without an outcome.
  ctx.refresh();
}

/** A one-click button's click: Finish, Allow Changes or an Undo. */
async function confirm(_id: string, ctx: TabContext): Promise<void> {
  // Finish and Import Answers start many runs: Stop holds across them (steps.ts).
  ctx = stepped(ctx);
  const data = ctx.confirmData();
  const click = data as { kind?: string; name?: string; locale?: string } | null;
  // Only a real click carries the go-ahead for Finish's model runs.
  if (ctx.clicked && click?.name && click.kind === "finish") {
    await runFinish(ctx, click.name, undefined, click.locale ?? null);
    return;
  }
  if (ctx.clicked && click?.name && click.kind === "finishAllow") {
    await allowFinish(ctx, click.name);
    return;
  }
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
  // Every open text in one file for an AI, and the filled file back in.
  { fn: "failed_report.export", label: "Export for AI", gate: "read" },
  { fn: "import_overrides", label: "Import Filled File", gate: "write" },
];

export const controller: TabController = {
  id: "status",
  section: "run",
  // The saved rows only: the project check and the history run by their own triggers, never because of this screen.
  checks: ["prereq", "status"],
  watches: ["project", "history", "settings", "review"],
  controls,
  state,
  /**
   * Opened by another screen's link: {locale} is one language, none is the whole project. {export: true} is that
   * screen's Export for AI: the file is written at once, and this row shows its path.
   */
  focus(focus, ctx) {
    const asked = focus as { locale?: unknown; export?: unknown } | null | undefined;
    const only = typeof asked?.locale === "string" && asked.locale ? asked.locale : null;
    ctx.memory[ONLY] = only;
    const name = ctx.project ? rowsOf(ctx)?.find((p) => projectKey(p.path) === projectKey(ctx.project!.folder))?.name ?? ctx.project.name : null;
    if (asked?.export === true && name) {
      void exportOpenTexts(ctx, name, only);
    }
  },
  // The sidebar shows the count on the Translate row and in this row's tooltip, so no number is repeated here.
  count: () => null,
  handle,
  confirm,
  /** A Finish or Allow Changes click that no longer acts: the row says so. */
  stale(key, ctx) {
    if (key.startsWith("finish")) {
      ctx.memory.finishNote = { tone: "neutral", text: ctx.t("Nothing was started: that button was out of date. Press it again.") };
      ctx.refresh();
    }
  },
  /** A row's buttons draw their run line in that row. */
  anchor(op, args, ctx) {
    const mine = typeof ctx?.memory[HERE] === "string" ? `rule:${ctx.memory[HERE]}` : null;
    if (op === "oneClick" && typeof args === "string") {
      const [kind, ...rest] = args.split(":");
      if (kind === "finish" || kind === "finishAll" || kind === "finishAllow") {
        return `rule:${rest.join(":")}`;
      }
      // Finish's own Undo cards name no project; the background job's card is the row itself.
      if (kind === "undo") {
        return rest[0] === "rule" ? rest.join(":") : mine;
      }
    }
    return op.startsWith("finish") || op.startsWith("open") && op !== "open" ? mine : null;
  },
};
