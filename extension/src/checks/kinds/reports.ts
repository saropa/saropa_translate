/*
 * Check kind "reports" (Audit > Reports, plan 7.6): the past reports and logs in the project's
 * reports folder, the commit check (guard.v1) and the README progress table (coverage-readme.v1).
 * Release readiness is not here: it comes from the project check, which this kind follows.
 *
 * It also reads the release check (`catalog_check`) under the rules ticked on the screen (gateOptions.ts).
 *
 * Read only. The commit check and the README table are asked with previews, so the screen can say
 * what each button would change before it is clicked, and the click can ask for confirmation at once.
 * One unreadable part never hides the others: each is null on its own, the rest is still shown.
 *
 * No vscode import; the file access is injected so the tests use a memory folder.
 */
import * as fs from "fs";
import * as path from "path";

import { LOG_SUFFIX, LogInfo, describeLog, isProtectedFolder, LOG_FOLDER } from "../../logFile";
import { gateArgs, gateOptionsOf, parseGate } from "../../screens/tabs/gateOptions";
import { mergeArgs } from "../../screens/tabs/mergeCheck";
import { publishArgs } from "../../screens/tabs/publishCheck";
import { CheckContext, CheckDefinition, CliResult, CoverageReadme, GuardStatus, ReportFile, ReportsData } from "../types";

/** The most files the screen lists (one control each, at most seven in a card); older ones stay in the folder. */
export const MAX_FILES = 7;
/** How much of a log is read: its header lines (label, command, times) come first. */
export const HEAD_BYTES = 2048;

/** The files `translate.py report` writes (hub/report/render.py FILES). Other files are not ours to list. */
const REPORT_TYPES: Readonly<Record<string, ReportFile["type"]>> = {
  "report.html": "web", "report_locales.csv": "table", "report_findings.csv": "table", "report.md": "doc", "report.json": "data",
  // What the Problems screen counts beyond the findings (R-P12), written with the other two CSV files.
  "report_other_problems.csv": "table",
};
/** The log name of logFile.writeLog and of the Python tool. */
const LOG_NAME = /_saropa_translate\.log$/;

/** What the kind needs from the file system. */
export interface ReportsFs {
  /** The files of a folder with their write times; empty when the folder does not exist. */
  list(folder: string): { name: string; mtime: number }[];
  /** The first part of a file as text, or "" when it cannot be read. */
  head(file: string): string;
  isProtected(folder: string, tool: string | null, python: string[]): boolean;
  /**
   * The logs in the folder's dated day folders (reports/YYYYMMDD/*.log, the layout of log_layout.py), each with its
   * name relative to the folder ("20261210/..._translate_run.log"); absent in tests that list a flat folder only.
   */
  dated?(folder: string): { name: string; mtime: number }[];
  /** What a new-format log says about itself (logFile.describeLog); absent: the old head reading applies. */
  describe?(file: string): LogInfo;
}

/** The real file system. */
export const REAL_FS: ReportsFs = {
  list: (folder) => {
    try {
      return fs.readdirSync(folder, { withFileTypes: true }).filter((e) => e.isFile()).map((e) => {
        return { name: e.name, mtime: fs.statSync(path.join(folder, e.name)).mtimeMs };
      });
    } catch {
      // No reports folder yet is the normal state of a new project.
      return [];
    }
  },
  head: (file) => {
    try {
      const handle = fs.openSync(file, "r");
      try {
        const buffer = Buffer.alloc(HEAD_BYTES);
        return buffer.toString("utf8", 0, fs.readSync(handle, buffer, 0, HEAD_BYTES, 0));
      } finally {
        fs.closeSync(handle);
      }
    } catch {
      // A log held by another program is listed without its label.
      return "";
    }
  },
  isProtected: (folder, tool, python) => isProtectedFolder(folder, tool, python),
  dated: (folder) => {
    const out: { name: string; mtime: number }[] = [];
    let days: fs.Dirent[] = [];
    try {
      days = fs.readdirSync(folder, { withFileTypes: true }).filter((e) => e.isDirectory() && /^\d{8}$/.test(e.name));
    } catch {
      // No reports folder yet: no dated logs.
      return out;
    }
    for (const day of days) {
      try {
        for (const name of fs.readdirSync(path.join(folder, day.name))) {
          if (name.endsWith(LOG_SUFFIX)) {
            out.push({ name: `${day.name}/${name}`, mtime: fs.statSync(path.join(folder, day.name, name)).mtimeMs });
          }
        }
      } catch {
        // A day folder removed while listing gives nothing.
      }
    }
    return out;
  },
  describe: (file) => describeLog(file),
};

/**
 * The label and outcome of a log from its first lines. A run log is "label, command, started, ended
 * <reason> <code>"; a failed check's log starts "check <kind>". Anything else says neither, so an
 * unknown first line (which may hold command words) never reaches the screen.
 */
export function readLogHead(text: string): { label: string | null; outcome: ReportFile["outcome"] } {
  const lines = text.split(/\r?\n/);
  if (/^check [a-z]+$/.test(lines[0] || "")) {
    return { label: null, outcome: "check_failed" };
  }
  const ended = lines.slice(1, 6).map((l) => /^ended (\S+) ?(\S*)$/.exec(l)).find(Boolean);
  if (!ended) {
    return { label: null, outcome: null };
  }
  // Only a normal exit with code 0 succeeded; a cancel was the user's own stop.
  const outcome = ended[1] === "cancel" ? "stopped" : ended[1] === "exit" && ended[2] === "0" ? "done" : "failed";
  return { label: lines[0] || null, outcome };
}

/** The label and outcome of a dated log (its header and footer); a log still being written says neither yet. */
function datedHead(info: LogInfo): { label: string | null; outcome: ReportFile["outcome"] } {
  const outcome = info.outcome === "done" || info.outcome === "failed" || info.outcome === "stopped" ? info.outcome
    // A log whose process is gone without a footer ended without a result: a failure for this list.
    : info.outcome === "ended" ? "failed" : null;
  return { label: info.what || null, outcome };
}

/** The report and log files of a folder, newest first, and how many there are in all. */
export function listFiles(folder: string, fsx: ReportsFs): { files: ReportFile[]; total: number } {
  // Fix: logs moved into dated day folders (reports/YYYYMMDD/), which the flat listing never opened; both are listed.
  const ours = [...fsx.list(folder)
    .filter((f) => Object.prototype.hasOwnProperty.call(REPORT_TYPES, f.name) || LOG_NAME.test(f.name)), ...(fsx.dated?.(folder) || [])]
    .sort((a, b) => b.mtime - a.mtime || b.name.localeCompare(a.name));
  // Only the listed logs are opened, so a folder with thousands of old logs stays cheap.
  const files = ours.slice(0, MAX_FILES).map((f): ReportFile => {
    const full = path.join(folder, f.name);
    const type = REPORT_TYPES[f.name] || "log";
    const head = type !== "log" ? { label: null, outcome: null }
      : f.name.includes("/") && fsx.describe ? datedHead(fsx.describe(full)) : readLogHead(fsx.head(full));
    return { name: f.name, path: full, type, at: new Date(f.mtime).toISOString(), ...head };
  });
  return { files, total: ours.length };
}

/** A child's JSON when it is the asked schema (a refusal exits 1 but still prints the document). */
function doc<T extends { schema: string; refused: unknown[] }>(result: CliResult, schema: T["schema"]): T | null {
  const value = result.json as T | null;
  return value && value.schema === schema && Array.isArray(value.refused) ? value : null;
}

/** The check itself. */
export async function runReports(ctx: CheckContext, fsx: ReportsFs = REAL_FS): Promise<ReportsData> {
  // needsFolder keeps the scheduler from running this without a project.
  const project = ctx.project!.folder;
  const toolReports = ctx.repo ? path.join(ctx.repo, LOG_FOLDER) : null;
  // A protected project is read only: the tool writes its reports and logs into its own folder instead.
  const folder = toolReports && fsx.isProtected(project, ctx.repo, ctx.python) ? toolReports : path.join(project, LOG_FOLDER);
  const listed = listFiles(folder, fsx);
  // Five groups of commands one after the other; the header names the group that is slow (each group's status read and
  // its preview of the opposite change are one step, as the person sees them as one card).
  ctx.step?.({ id: "reports_guard", index: 1, total: 5 });
  const guard = doc<GuardStatus>(await ctx.cli(["guard", project, "status", "--json"]), "guard.v1");
  // The preview of the opposite of the current state: that is the only change the button offers.
  const guardChange = guard
    ? doc<GuardStatus>(await ctx.cli(["guard", project, guard.installed ? "remove" : "install", "--preview", "--json"]), "guard.v1")
    : null;
  // Check Before Every Publish (findings surfacing item 6): the chosen step's state and the opposite change's preview.
  ctx.step?.({ id: "reports_publish", index: 2, total: 5 });
  const publish = doc<GuardStatus>(await ctx.cli(publishArgs(project, "status")), "guard.v1");
  const publishChange = publish?.target === "publish" && publish.step
    ? doc<GuardStatus>(await ctx.cli(publishArgs(project, publish.installed ? "remove" : "install", true)), "guard.v1")
    : null;
  // Check Before Every Merge: the merge hook's state and the preview of the opposite change. An older tool has no
  // merge target and answers nothing the schema accepts (its target is not "merge"), so the card reads as unknown.
  ctx.step?.({ id: "reports_merge", index: 3, total: 5 });
  const merge = doc<GuardStatus>(await ctx.cli(mergeArgs(project, "status")), "guard.v1");
  const mergeChange = merge?.target === "merge"
    ? doc<GuardStatus>(await ctx.cli(mergeArgs(project, merge.installed ? "remove" : "install", true)), "guard.v1")
    : null;
  ctx.step?.({ id: "reports_readme", index: 4, total: 5 });
  const readme = doc<CoverageReadme>(await ctx.cli(["coverage_report", "--readme", "--project", project, "--preview", "--json"]),
    "coverage-readme.v1");
  // The release check under the rules the user ticked. Exit 1 (something would block) still prints the
  // document, so only a missing or malformed document leaves it null.
  ctx.step?.({ id: "reports_gate", index: 5, total: 5 });
  const gateOptions = gateOptionsOf(project);
  const gate = parseGate((await ctx.cli(gateArgs(project, gateOptions))).json);
  return { folder, toolReports, files: listed.files, total: listed.total, guard, guardChange, publish, publishChange, merge, mergeChange, readme, gate,
    gateOptions };
}

// Release readiness follows the project check; a minute-old list is refreshed when the tab opens.
export const kind: CheckDefinition<ReportsData> = {
  kind: "reports",
  run: (ctx) => runReports(ctx),
  triggers: { after: ["project"], maxAgeMs: 15_000 },
  needsFolder: true,
};
