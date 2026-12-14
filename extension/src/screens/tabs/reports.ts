/*
 * Audit > Reports (plan 7.6): is the project ready to release, share the result, and keep the project
 * in step.
 *
 *   - Release readiness comes from the project check (project-check.v1 "release"), with a link to
 *     Problems when something blocks it.
 *   - Export Report (the tab's one primary action) writes into the project's reports folder (C7).
 *   - The past reports and logs, newest first.
 *   - Update README Progress Table (coverage-readme.v1): it changes the project's README, keeps a backup of
 *     the old one and offers Undo in its card (plan 6b and 9.8), so it writes on its click. Check Before Every Commit (guard.v1) moved to Translate > Finish
 *     (UI plan 9.1, work item 14: it is about committing; commitCheck.ts); the reports check still reads it.
 *   - "What goes in the report": ticks for the optional pages (review states, this PC, setup) and a page
 *     language, passed to `report` as --levels, --profile, --setup and --page-locale (reportsInclude.ts).
 *   - "What blocks a release": the rules of the release check (`catalog_check --fail-on any`,
 *     `--fail-on-missing`, `--fail-on-orphans`) as ticks, with what the check says under them.
 *   - Export All Projects Report, developer only; it goes to the tool's own reports folder, so one project's
 *     numbers are never written into another project.
 *
 * Nothing here runs a model, so no run asks for the owner go-ahead. Each part keeps its own result:
 * a failed export or README write never replaces another part's.
 *
 * No vscode import: the browser opener is injected, so the tests never start one.
 */
import { CauseCard, NOTHING_DONE_CODES, causeCard } from "../../causes";
import { t } from "../../errorReport";
import { safeSpawn } from "../../safeSpawn";
import * as path from "path";

import { LOG_FOLDER } from "../../logFile";
import { SettingsData } from "../../checks/kinds/settings";
import { CheckResult, CoverageReadme, GateOptions, GateResult, ProjectCheck, Refusal, ReportFile,
  ReportsData } from "../../checks/types";
import { DEFAULT_GATE, gateOptionsOf, setGateOptions } from "./gateOptions";
import { INCLUDE_FLAGS, INCLUDES, Include, IncludeFiles, includeArgs, includeDocument, includesOf, realFiles } from "./reportsInclude";
import { ControlSpec, TabContext, TabController } from "../tab";
import { stepped, stoppedIn } from "../steps";
import { ApprovalSwitch, approvalName, approvalOpLine, approvalSwitch, changeApproval } from "../approval";
import { UndoLine, backupRunOf, clearUndo, isUndoData, offerUndo, runUndo, undoKey, undoLine } from "../undo";
import { RunOutcome } from "../runService";
// W9: Check Every Project, moved here from Overview, is run by Overview's controller with a memory part of its own.
import { checkAllView, controller as overview, partCtx } from "./overview";

/** The formats `translate.py report --format` takes, in the order the pick list shows them. */
export const FORMATS = ["html", "csv", "md", "json"] as const;
export type Format = typeof FORMATS[number];

/** What a click on a confirm or one-click button carries back: a write, or the approval change. */
type ConfirmData = { kind: "approve"; name: string; allow: boolean } | { kind: string };

/** What happened to the last click of one part of the tab; the screen turns the code into words. */
export interface Note {
  code: "saved" | "failed" | "refused" | "opened" | "open_failed" | "installed" | "removed" | "written" | "gone" | "allowed" | "part_failed";
  /** The tool's or the run service's own sentence, when it gave one. */
  text?: string;
  /** A folder to name (where a report was saved). */
  folder?: string;
  /** For the all-projects report: it can be opened in the browser. */
  browse?: boolean;
  /** The token Open Log sends back, so a failed result carries its own log button inside its card. */
  logRef?: string;
  /** For "part_failed": which optional page could not be read, so the screen names it. */
  part?: Include;
  /**
   * For "saved": warning texts the Problems screen counts that the written report does not show (R-P12),
   * so the result line names the gap instead of the report silently having fewer warnings than the chip.
   */
  leftOut?: number;
}

/** Warning texts a report built from this check leaves out (0 for a tool version that does not say). */
export function leftOutTexts(data: ProjectCheck | null): number {
  // Older tool versions write no report_left_out; nothing can be named then, so nothing is claimed.
  return (data?.report_left_out || []).reduce((sum, item) => sum + (Number.isInteger(item?.texts) ? item.texts : 0), 0);
}

/** Release readiness as the screen draws it. */
export interface ReleaseView {
  state: "loading" | "failed" | "no_files" | "only_english" | "ready" | "blocked";
  checkedAt: string | null;
  languages: number;
  warnings: number;
  unusedPending: boolean;
  blockers: { kind: string; count: number }[];
  /** The failure line, its log's path and a token to open it. */
  error: string | null;
  log?: string | null;
  logRef: string | null;
  /** The failed run's named cause, worded for this card (causes.ts). */
  cause?: CauseCard;
  /** The last good readiness, shown below a failure. */
  lastGood: ReleaseView | null;
}

/** The tab's whole view model. */
export interface ReportsView {
  status: "ready" | "unavailable";
  /** The failed prerequisite ("no_folder", "no_python", ...) when unavailable. */
  prereq: string | null;
  release: ReleaseView;
  export: { format: Format; ready: boolean; canBrowse: boolean; dev: boolean; note: Note | null; allNote: Note | null;
    /** The optional pages ticked for this project. */
    include: Record<Include, boolean>;
    /** The chosen page language (a tag), or null for the tool's own language. */
    pageLanguage: string | null;
    /** The languages the pages can be written in; empty when the tool lists none. */
    pageLanguages: string[] };
  /** The release check and the rules it ran under. */
  gate: { state: "loading" | "unknown" | "ok" | "blocked"; options: GateOptions; result: GateResult | null };
  files: {
    state: "loading" | "failed" | "ready";
    rows: { id: string; name: string; type: ReportFile["type"]; at: string; outcome: ReportFile["outcome"];
      label: string | null; ref: string | null }[];
    total: number;
    folder: string | null;
    /** Whose reports folder it is, so the screen can name it without showing a path. */
    where: "project" | "tool";
    error: string | null;
    /** The failed listing's log path, shown on its card. */
    log?: string | null;
    /** The failed listing's named cause (causes.ts). */
    cause?: CauseCard;
    logRef: string | null;
  };
  readme: { state: "loading" | "unknown" | "current" | "outdated" | "refused"; file: string | null; before: string | null;
    after: string | null; refused: Refusal[]; note: Note | null;
    /** The shared Undo of the last README write (screens/undo.ts), or how its Undo ended; null when none. */
    undo: UndoLine | null };
  /** The one-click Allow Changes button the refusal cards show inline; null when it cannot be offered. */
  approvalSwitch: ApprovalSwitch | null;
  /** What the last Allow Changes click did, shown beside the button that was clicked. */
  approvalNote: Note | null;
  /** W9: the developer card's Check Every Project (moved from Overview): drawn only in a developer build, with its outcome line. */
  checkAll: ReturnType<typeof checkAllView>;
}

/** Everything a click can reach; the inventory test reads these ids. */
export const CONTROLS: ControlSpec[] = [
  { fn: "report", label: "Export Report", gate: "write" },
  { fn: "report.all", label: "Export All Projects Report", gate: "write" },
  // The optional pages and the page language of Export Report (flags --levels, --profile, --setup, --page-locale).
  { fn: "report.levels", label: "Include review states", gate: "read" },
  { fn: "report.profile", label: "Include this PC", gate: "read" },
  { fn: "report.setup", label: "Include setup", gate: "read" },
  { fn: "report.page_locale", label: "Report language", gate: "read" },
  // The release check's rules (flags --fail-on any, --fail-on-missing, --fail-on-orphans).
  { fn: "catalog_check.fail_on", label: "Count known problems too", gate: "read" },
  { fn: "catalog_check.fail_on_missing", label: "Missing texts block", gate: "read" },
  { fn: "catalog_check.fail_on_orphans", label: "Extra texts block", gate: "read" },
  { fn: "coverage_report.readme", label: "Update README Progress Table", gate: "write" },
  // Check Before Every Commit (catalog_check.staged, guard.*) is on Translate > Finish (finish.ts).
  { fn: "projects.approve", label: "Allow Changes", gate: "write" },
  // W9: moved from Overview. Check Every Project (developer builds) and the section menu's Open Report in Browser.
  { fn: "scan.all", label: "Check Every Project", gate: "read" },
  { fn: "daemon.open", label: "Open report in browser", gate: "read" },
];

/** What opens a file in the default browser, per system. No shell, so a path is never interpreted. */
export function browserCommand(file: string, platform: NodeJS.Platform = process.platform): [string, string[]] {
  if (platform === "win32") {
    return ["rundll32", ["url.dll,FileProtocolHandler", file]];
  }
  return [platform === "darwin" ? "open" : "xdg-open", [file]];
}

/**
 * Open a report in the browser; rejects when the system opener cannot be started or exits with an error. The child runs
 * through safeSpawn (a failure is logged with the command and its stderr, quiet because the report card shows the
 * rejection in its own card); a missing opener or a failing one used to be a bare reject with no log entry.
 */
export async function openInBrowser(file: string): Promise<void> {
  const [command, args] = browserCommand(file);
  const done = await safeSpawn({ context: "reports open report in browser", file: command, args, timeoutMs: 30_000, t, quiet: true,
    what: t("The report could not be opened in the browser."), paths: [file],
    todo: t("Open the report file from its link instead, or set a default browser and try again.") });
  if (!done.ok) {
    // The caller's card shows this sentence; the entry with the command and stderr is already in the log.
    throw new Error(done.error?.text || t("The report could not be opened in the browser."));
  }
}

/** The project check's data: this run's, else the last good one. */
function projectData(result: CheckResult<ProjectCheck> | null): ProjectCheck | null {
  return result?.data || result?.lastGood?.data || null;
}

/** Readiness from one project check document. */
function readiness(data: ProjectCheck, at: string): ReleaseView {
  const base: ReleaseView = { state: "ready", checkedAt: at, languages: data.totals.languages, warnings: data.totals.warnings,
    unusedPending: data.totals.unused_pending, blockers: [], error: null, logRef: null, lastGood: null };
  // A check that could not read the project has zero counts that must not read as clean (contract).
  if (data.state === "failed") {
    return { ...base, state: "failed", error: (data as { error?: { line?: string } | null }).error?.line || null };
  }
  if (data.state === "no_files" || data.state === "only_english") {
    return { ...base, state: data.state };
  }
  return { ...base, state: data.release.ready ? "ready" : "blocked", blockers: data.release.blockers.filter((b) => b.count > 0) };
}

/** Readiness from the check result, with the failure and the last good answer kept together. */
export function releaseView(ctx: TabContext): ReleaseView {
  const result = ctx.check<ProjectCheck>("project");
  const empty: ReleaseView = { state: "loading", checkedAt: null, languages: 0, warnings: 0, unusedPending: false,
    blockers: [], error: null, logRef: null, lastGood: null };
  if (!result) {
    return empty;
  }
  if (result.ok && result.data) {
    return readiness(result.data, result.at);
  }
  return { ...empty, state: "failed", error: result.error?.line || null,
    log: result.error?.log || null,
    logRef: result.error?.log ? ctx.ref(result.error.log) : null, cause: causeCard(ctx, result.error?.cause, "cause:release"),
    lastGood: result.lastGood ? readiness(result.lastGood.data, result.lastGood.at) : null };
}

/** The reports check's data: this run's, else the last good one, so a failed recheck hides nothing. */
function reportsData(ctx: TabContext): ReportsData | null {
  const result = ctx.check<ReportsData>("reports");
  return result?.data || result?.lastGood?.data || null;
}

/** The README progress table card. */
function readmeView(ctx: TabContext, data: ReportsData | null): Omit<ReportsView["readme"], "undo"> {
  const note = (ctx.memory.readmeNote as Note) || null;
  const empty = { file: null, before: null, after: null, refused: [] as Refusal[], note };
  if (!data) {
    return { ...empty, state: ctx.check("reports") ? "unknown" : "loading" };
  }
  const readme: CoverageReadme | null = data.readme;
  if (!readme) {
    return { ...empty, state: "unknown" };
  }
  const state = readme.refused.length ? "refused" : readme.changed ? "outdated" : "current";
  return { state, file: readme.file, before: readme.before, after: readme.after, refused: readme.refused, note };
}

/** The past reports and logs. */
function filesView(ctx: TabContext, data: ReportsData | null): ReportsView["files"] {
  const result = ctx.check<ReportsData>("reports");
  const failed = !!result && !result.ok;
  const rows = (data?.files || []).map((f) => ({ id: f.name, name: f.name, type: f.type, at: f.at, outcome: f.outcome,
    // A web report opens in the browser by its name; everything else opens in an editor tab.
    label: f.label, ref: f.type === "web" ? null : ctx.ref(f.path) }));
  // A protected project's reports live in the tool's own folder.
  const where = data?.toolReports && data.folder === data.toolReports ? "tool" : "project";
  return { state: failed ? "failed" : result ? "ready" : "loading", rows, total: data?.total || 0, folder: data?.folder || null, where,
    error: failed ? result!.error?.line || null : null,
    log: failed ? result!.error?.log || null : null,
    logRef: failed && result!.error?.log ? ctx.ref(result!.error.log) : null,
    cause: failed ? causeCard(ctx, result!.error?.cause, "cause:files") : undefined };
}

/** The chosen format, remembered for this project; the web page is the default. */
function formatOf(value: unknown): Format | null {
  return (FORMATS as readonly unknown[]).includes(value) ? value as Format : null;
}

/** The report languages the tool offers: the choices of its "language of messages" setting. */
function pageLanguages(ctx: TabContext): string[] {
  const rows = ctx.check<SettingsData>("settings")?.data?.view?.catalog?.rows || [];
  const choices = rows.find((r) => r.path === "ui_locale")?.choices || [];
  return choices.filter((c): c is string => typeof c === "string");
}

/** The release check's state for the screen. */
function gateView(ctx: TabContext, data: ReportsData | null): ReportsView["gate"] {
  // The ticks are what the user chose, not what the last check ran under.
  const options = ctx.project ? gateOptionsOf(ctx.project.folder) : DEFAULT_GATE;
  const check = ctx.check<ReportsData>("reports");
  if (!data) {
    return { state: check ? "unknown" : "loading", options, result: null };
  }
  // Fix: after a tick the old ticks and the old verdict stayed with no sign of checking. A result made under
  // other rules says nothing about these: wait for the new one, or say unknown (Check Again) if it failed.
  const ran = data.gateOptions;
  if (ran.everyProblem !== options.everyProblem || ran.missing !== options.missing || ran.orphans !== options.orphans) {
    return { state: check && !check.ok ? "unknown" : "loading", options, result: null };
  }
  // A check that could not be read is "unknown", never "nothing blocks".
  return { state: !data.gate ? "unknown" : data.gate.ok ? "ok" : "blocked", options, result: data.gate };
}

/** The whole view model. */
export function reportsView(ctx: TabContext): ReportsView {
  const pre = ctx.check<{ state: string }>("prereq");
  const prereq = pre?.ok && pre.data ? pre.data.state : null;
  const release = releaseView(ctx);
  const data = reportsData(ctx);
  const check = ctx.check<ProjectCheck>("project");
  const project = projectData(check);
  return {
    status: (prereq && prereq !== "ok") || !ctx.project ? "unavailable" : "ready",
    prereq: !ctx.project && (!prereq || prereq === "ok") ? "no_folder" : prereq,
    release,
    export: {
      format: formatOf(ctx.memory.format) || "html",
      // Without an audit file of this project there is nothing to write a report from.
      ready: !!project?.audit_file && project.state !== "failed" && project.state !== "no_files",
      canBrowse: !!data?.files.some((f) => f.type === "web"),
      // Drawn for everyone whenever the tool has a reports folder to write the all-projects report to (gap 18); it
      // was developer only. The field keeps its name so an older screen still reads it.
      dev: !!data?.toolReports,
      note: (ctx.memory.exportNote as Note) || null,
      allNote: (ctx.memory.allNote as Note) || null,
      include: includesOf(ctx.memory.include),
      pageLanguage: pageLanguages(ctx).includes(String(ctx.memory.pageLanguage)) ? String(ctx.memory.pageLanguage) : null,
      pageLanguages: pageLanguages(ctx),
    },
    gate: gateView(ctx, data),
    files: filesView(ctx, data),
    readme: { ...readmeView(ctx, data), undo: undoLine(ctx, README_CARD) },
    checkAll: checkAllView(partCtx(ctx, CHECK_ALL_PART)),
    approvalSwitch: approvalSwitch(ctx, (allow, name): ConfirmData => ({ kind: "approve", name, allow })),
    approvalNote: (ctx.memory.approvalNote as Note) || null,
  };
}

/**
 * The note of a run that did not succeed. A start the run service refused has no run bar, so its
 * sentence must be shown here, or the click would have no visible outcome.
 */
export function unsuccessful(out: RunOutcome, ctx: TabContext): Note | null {
  // Stopped: the run bar in the card says so; a "failed" note beside it repeated the fact and called the
  // owner's own Stop a failure.
  if (out.reason === "cancel") {
    return null;
  }
  const refused = (out.json as { refused?: Refusal[] } | null)?.refused;
  if (refused?.length) {
    return { code: "refused", text: refused.map((r) => r.reason).join(" ") };
  }
  return out.reason === "busy" || out.reason === "disabled" || out.reason === "no_tool"
    ? { code: "refused", text: out.summary }
    // A run that started and failed keeps its log reachable from the card that owns the click.
    : { code: "failed", ...(out.log ? { logRef: ctx.ref(out.log) } : {}) };
}

/** Export the open project's report into its reports folder. */
async function exportReport(ctx: TabContext, format: Format, files: IncludeFiles): Promise<void> {
  // The ticked pages, then the report: one action, so Stop on any page's run starts no later run (steps.ts).
  ctx = stepped(ctx);
  const data = projectData(ctx.check<ProjectCheck>("project"));
  if (!ctx.project || !data?.audit_file) {
    ctx.refresh();
    return;
  }
  ctx.memory.format = format;
  ctx.memory.exportNote = null;
  const folder = path.join(ctx.project.folder, LOG_FOLDER);
  // Each ticked page is made first, into a private temp file that is removed when the report is done.
  const extra: string[] = [];
  try {
    for (const kind of INCLUDES.filter((k) => includesOf(ctx.memory.include)[k])) {
      const made = await ctx.run({ label: partLabel(ctx, kind), script: "translate",
        args: includeArgs(kind, ctx.project.folder), log: "onFailure", auto: true });
      // Stop on a page's run ends the export quietly: the person stopped it, nothing failed. The later runs
      // could not start anyway (stepped); this return keeps the stop from reading as a page that failed.
      if (stoppedIn(ctx)) {
        ctx.refresh();
        return;
      }
      const doc = made.ok ? includeDocument(kind, made.json, data.project.name, new Date()) : null;
      if (doc === null) {
        // A page that cannot be read stops the export: a report without a page the user asked for would
        // look complete. The note names the page so it can be unticked.
        ctx.memory.exportNote = { code: "part_failed", part: kind };
        ctx.refresh();
        return;
      }
      extra.push(INCLUDE_FLAGS[kind], files.write(kind, doc));
    }
    // The page language, only when it is one the tool lists (a tag typed into a message is refused).
    const language = ctx.memory.pageLanguage;
    if (typeof language === "string" && pageLanguages(ctx).includes(language)) {
      extra.push("--page-locale", language);
    }
    await finishExport(ctx, data.audit_file, data.project.name, format, folder, extra, leftOutTexts(data));
  } finally {
    files.clean();
  }
}

/** The run bar's words for making one optional page (whole sentences, so each translates as one). */
function partLabel(ctx: TabContext, kind: Include): string {
  return kind === "levels" ? ctx.t("Reading the review states") : kind === "profile" ? ctx.t("Reading the PC details")
    : ctx.t("Reading the setup state");
}

/** The `report` run itself, after the optional pages are ready. */
async function finishExport(ctx: TabContext, auditFile: string, projectName: string, format: Format, folder: string,
  extra: string[], leftOut: number): Promise<void> {
  const out = await ctx.run({
    label: ctx.t("Writing the report"), script: "translate", log: "always",
    // --audit names this project's own check; the newest file could be another project's.
    args: ["report", "--audit", auditFile, "--projects", projectName, "--format", format, "--out", folder, ...extra],
  });
  // The list's folder is where the file went (the tool's own folder for a protected project).
  // leftOut only when above 0: a report that shows every warning needs no extra sentence.
  ctx.memory.exportNote = out.ok
    ? { code: "saved", folder: reportsData(ctx)?.folder || folder, ...(leftOut > 0 ? { leftOut } : {}) }
    : unsuccessful(out, ctx);
  if (out.ok) {
    ctx.requestCheck("reports", "report written");
  }
  ctx.refresh();
}

/** Check every project, then write one report about all of them into the tool's folder. */
async function exportAll(ctx: TabContext, format: Format): Promise<void> {
  // Check every project, then write the report: Stop on the check starts no report run (steps.ts).
  ctx = stepped(ctx);
  const folder = reportsData(ctx)?.toolReports;
  // The button exists only where the tool has a reports folder; a message sent without it does nothing.
  if (!folder) {
    ctx.refresh();
    return;
  }
  ctx.memory.allNote = null;
  const checked = await ctx.run({ label: ctx.t("Checking every project"), script: "translate", args: ["scan"], log: "onFailure" });
  if (!checked.ok) {
    ctx.memory.allNote = unsuccessful(checked, ctx);
    ctx.refresh();
    return;
  }
  // Fix: with every project excluded the check writes no file and still ends well, so the report was written
  // from an older check and said "saved". Stop here: the check's run bar, in this card, says that nothing was
  // checked and carries the button that clears it.
  if (checked.cause && NOTHING_DONE_CODES.has(checked.cause.code)) {
    ctx.refresh();
    return;
  }
  // Without --audit the report reads the newest check file, which is the one just written.
  const out = await ctx.run({ label: ctx.t("Writing the report for every project"), script: "translate", log: "always",
    args: ["report", "--projects", "all", "--format", format, "--out", folder] });
  ctx.memory.allNote = out.ok ? { code: "saved", folder, browse: format === "html" } : unsuccessful(out, ctx);
  if (out.ok) {
    ctx.requestCheck("reports", "report written");
  }
  ctx.refresh();
}

/** The README card (run slot anchor): its write, Undo and run bar show there. */
const README_CARD = "readme";

/**
 * Update README Progress Table on its click.
 *
 * Fix (plan 6b, owner ruling): the write first opened a confirm bar although it is reversible. The tool now
 * keeps a backup of the old README (coverage-readme.v1 backup_run), and the card offers Undo, so the click
 * writes at once. A table that is current, refused or not read yet writes nothing: the card is read again.
 */
async function askReadme(ctx: TabContext): Promise<void> {
  const readme = reportsData(ctx)?.readme;
  if (!readme?.file || !readme.changed || readme.refused.length) {
    ctx.requestCheck("reports", "README changed");
    ctx.refresh();
    return;
  }
  ctx.memory.readmeNote = null;
  await write(ctx, "readme");
}

/**
 * Allow or disallow changes behind the inline button's one click. The outcome is kept as a note
 * shown beside the button (with its own Open Log on a failure), then the cards are checked again so a
 * refusal that was only about the missing approval goes away.
 */
async function approve(ctx: TabContext, name: string, allow: boolean): Promise<void> {
  // An older answer must not read as the answer to this click.
  ctx.memory.approvalNote = null;
  ctx.refresh();
  const result = await changeApproval(ctx, name, allow);
  // Success adds no note (one fact, once): the approval row already shows the new state at once
  // (approvedNow). Only a refusal gets a note, because it carries the tool's reason and the log.
  ctx.memory.approvalNote = result.ok ? null
    : { code: "failed", text: result.line, ...(result.log ? { logRef: ctx.ref(result.log) } : {}) };
  ctx.requestCheck("reports", "changes allowed");
  ctx.refresh();
}

/**
 * The README write: one run that writes into the project (with a backup), then a fresh look. It is the only
 * write of this tab (the commit check moved to Finish), so any other kind is ignored with a redraw.
 */
async function write(ctx: TabContext, kind: string): Promise<void> {
  if (!ctx.project || kind !== "readme") {
    ctx.refresh();
    return;
  }
  const folder = ctx.project.folder;
  // A new write replaces the card's Undo: the newest write is the one to take back.
  clearUndo(ctx, README_CARD);
  const out = await ctx.run({
    label: ctx.t("Writing the README progress table"),
    // The README table touches no translation file.
    script: "translate", writesProject: true, writesLocales: [], log: "always",
    args: ["coverage_report", "--readme", "--project", folder, "--json"],
  });
  const refused = (out.json as { refused?: Refusal[] } | null)?.refused;
  // A refusal exits 1 with its reasons; only a clean exit with none counts as written.
  ctx.memory.readmeNote = out.ok && !refused?.length ? { code: "written" } : unsuccessful(out, ctx);
  // The write kept a backup: the card offers Undo of exactly that run. Undo names the project by its
  // registered name, since restore never writes a project named by its folder (D30); without one, no Undo.
  const run = out.ok && !refused?.length ? backupRunOf(out.json) : null;
  const name = approvalName(ctx);
  if (run && name) {
    offerUndo(ctx, README_CARD, { run, project: name, recheck: ["reports"],
      text: ctx.t("The old README is kept as a backup."),
      done: ctx.t("Undone: the README is back as it was before the table was written.") });
  }
  ctx.requestCheck("reports", "project file written");
  ctx.refresh();
}

/** The release check's rule ticks and the options they set. */
const GATE_OPTIONS: Readonly<Record<string, keyof GateOptions>> = { every: "everyProblem", missing: "missing", orphans: "orphans" };

/** A tick of one release-check rule: remember it for this project, then read the check again under it. */
function setGate(ctx: TabContext, option: unknown, on: boolean): void {
  const key = typeof option === "string" ? GATE_OPTIONS[option] : undefined;
  if (!ctx.project || !key) {
    ctx.refresh();
    return;
  }
  setGateOptions(ctx.project.folder, { ...gateOptionsOf(ctx.project.folder), [key]: on });
  // The check reads the rules when it runs; the old numbers belong to the old rules.
  ctx.requestCheck("reports", "release check rules changed");
  ctx.refresh();
}

/** Open an exported web report by its name in the list, or the all-projects one. */
async function browse(ctx: TabContext, id: unknown, open: (file: string) => Promise<void>): Promise<void> {
  const data = reportsData(ctx);
  const all = id === "all";
  // The screen sends a name from the list, never a path.
  const file = all
    ? (data?.toolReports ? path.join(data.toolReports, "report.html") : null)
    : data?.files.find((f) => f.type === "web" && (id === null || id === undefined || f.name === id))?.path || null;
  const key = all ? "allNote" : "exportNote";
  if (!file) {
    ctx.memory[key] = { code: "gone" };
    ctx.requestCheck("reports", "report not found");
    ctx.refresh();
    return;
  }
  try {
    await open(file);
    ctx.memory[key] = all ? { code: "opened", browse: true } : { code: "opened" };
  } catch {
    // The folder is named so the file can be opened by hand.
    ctx.memory[key] = { code: "open_failed", folder: path.dirname(file), browse: all };
  }
  ctx.refresh();
}

/** W9: the memory part Check Every Project keeps its run and result line in (Overview's fields, apart from this tab's). */
const CHECK_ALL_PART = "checkAll";

/** Blocker kinds that are work still to do, not damaged text. */
const SOFT_KINDS = ["missing", "unused"];

/**
 * Go where a blocked release is fixed: Problems (filtered to broken texts) while text is damaged,
 * Translate when texts are only missing, else Problems.
 */
function fix(ctx: TabContext): void {
  const { blockers } = releaseView(ctx);
  // A host without cross-tab opening still answers the click by sending the state again.
  if (!ctx.open || !blockers.length) {
    ctx.refresh();
  } else if (blockers.some((b) => !SOFT_KINDS.includes(b.kind))) {
    ctx.open("problems", { severity: "broken" });
  } else {
    ctx.open(blockers.some((b) => b.kind === "missing") ? "translate" : "problems");
  }
}

/** The controller; `open` is replaced by the tests so no browser starts. */
export function makeController(open: (file: string) => Promise<void> = openInBrowser,
  files: IncludeFiles = realFiles()): TabController {
  return {
    id: "reports",
    section: "audit",
    // The prerequisite check comes first on every tab: without Python nothing else can run (plan 4A.2).
    // "review" says whether changes are allowed (inline Allow Changes button); "settings" lists the report page languages.
    checks: ["prereq", "project", "reports", "review", "settings"],
    controls: CONTROLS,
    state: (ctx) => reportsView(ctx),
    // Nothing on this tab asks for attention by number; Problems already counts what blocks a release.
    count: () => null,
    /**
     * The card that owns each button, so its run bar, failure and question open beside the clicked
     * button instead of at the top of the screen. The export row holds Export Report, the developer
     * report and the next-step button; the README table is its own part. Allow Changes is drawn only in
     * the README part now (its refusal), so the approval's bar opens there.
     */
    anchor: (op, args) => {
      switch (op) {
        case "approveProject":
          return "readme";
        case "oneClick":
          // `args` is the one-click key; the approval button and the README's Undo both sit in the README card.
          return typeof args === "string" && (args.startsWith("approval") || args === undoKey(README_CARD)) ? "readme" : null;
        case "export":
        case "exportAll":
        case "recheck":
        case "include":
        case "pageLanguage":
          return "export";
        case "readme":
          return "readme";
        case "checkAll":
          // W9: the developer card holds the button, so its run bar and result open there.
          return "dev";
        default:
          return null;
      }
    },
    handle: async (op, args, ctx) => {
      const a = (args || {}) as { format?: unknown; id?: unknown; part?: unknown; on?: unknown; language?: unknown; option?: unknown };
      const format = formatOf(a.format) || formatOf(ctx.memory.format) || "html";
      if (op === "checkAll" || (op === "dismiss" && (args as { target?: unknown } | null)?.target === "dev")) {
        // W9: Check Every Project and the close icon of its line, run by Overview's controller in its own memory part.
        await overview.handle(op, args, partCtx(ctx, CHECK_ALL_PART));
      } else if (op === "fix") {
        fix(ctx);
      } else if (op === "recheck") {
        // Offered only after a failed check, whose last good answer is out of date.
        ctx.requestCheck("project", "check again");
        ctx.refresh();
      } else if (op === "recheckReports") {
        // The Check Again button of every part that could not read the reports check (files, README
        // table, release rules): asks for a new reports check.
        ctx.requestCheck("reports", "check again");
        ctx.refresh();
      } else if (op === "export") {
        await exportReport(ctx, format, files);
      } else if (op === "include") {
        // A tick of an optional page; only the known pages are kept (the screen is untrusted).
        const part = (INCLUDES as readonly unknown[]).includes(a.part) ? a.part as Include : null;
        if (part) {
          ctx.memory.include = { ...includesOf(ctx.memory.include), [part]: a.on === true };
          ctx.memory.exportNote = null;
        }
        ctx.refresh();
      } else if (op === "pageLanguage") {
        // "" means the tool's own language; anything the tool does not list is dropped.
        ctx.memory.pageLanguage = typeof a.language === "string" && pageLanguages(ctx).includes(a.language) ? a.language : null;
        ctx.refresh();
      } else if (op === "gate") {
        setGate(ctx, a.option, a.on === true);
      } else if (op === "exportAll") {
        await exportAll(ctx, format);
      } else if (op === "browse") {
        await browse(ctx, a.id, open);
      } else if (op === "readme") {
        await askReadme(ctx);
      } else if (op === "approveProject") {
        // An op is not a click, so it never changes the approval; the button had no token, so the
        // note says why instead of the button looking dead.
        ctx.memory.approvalNote = { code: "failed", text: approvalOpLine(ctx) };
        // Fix: nothing was read again, so the next click had no token either. The review check is what
        // says whether changes are allowed and brings the one-click button.
        ctx.requestCheck("review", "approval button without a token");
        ctx.refresh();
      } else {
        // "format" and anything unknown: remember a valid choice and send the state again.
        if (op === "format") {
          ctx.memory.format = format;
        }
        ctx.refresh();
      }
    },
    confirm: async (_id, ctx) => {
      const data = ctx.confirmData() as ConfirmData | null;
      // The README card's Undo (screens/undo.ts): restore of exactly the last write's run.
      if (isUndoData(data)) {
        await runUndo(ctx, data);
        // Undone: the "written" line no longer holds, so only the Undo line's result stays.
        if (undoLine(ctx, README_CARD)?.tone === "ok") {
          ctx.memory.readmeNote = null;
          ctx.refresh();
        }
        return;
      }
      // The approval change is a one-click act: only a redeemed click carries it.
      if (data && data.kind === "approve" && ctx.clicked) {
        const a = data as { name: string; allow: boolean };
        await approve(ctx, a.name, a.allow);
      } else if (data?.kind && data.kind !== "approve") {
        await write(ctx, data.kind);
      }
    },
  };
}

export const controller: TabController = makeController();
