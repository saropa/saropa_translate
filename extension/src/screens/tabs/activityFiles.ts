/*
 * Translate > Activity, "Logs and settings files": where the logs and the all-projects settings files are, listed
 * whether or not anything runs (owner: "can't find the log (folder?) or the all projects config file. all should be
 * listed even when not running"). Also finds the log a listed process writes, for its Open Log.
 *
 * Every path here is derived the same way the writers derive it: run logs from logFile.logFolders, the helper and model
 * server logs from the data folder (logFile.findOtherLogs' folders), errors.log from errorReport, the project list from
 * the hub's registry names (hub/settings/paths.py registry_file) and the shared settings from settings/shared.json.
 *
 * No vscode import: the controller is tested without VS Code.
 */
import * as fs from "fs";
import * as path from "path";
import { errorLogFile } from "../../errorReport";
import { LOG_FOLDER, describeLog, findLogs, logPid } from "../../logFile";
import { REGISTRY_FILES } from "../../project";
import { TabContext } from "../tab";

/** What a listed location is; the screen has one plain label per word (strings activity.tab.files.<what>). */
export type FileWhat = "newest_log" | "error_log" | "logs_project" | "logs_all" | "logs_old" | "helper_logs" | "server_logs"
  | "registry" | "shared_settings";

/** One listed file or folder. */
export interface FileRow {
  /** The screen's handle for the row's ops (never a path). */
  id: string;
  what: FileWhat;
  /** The full path, shown as the clickable text; null only for "newest_log" when no run has written one. */
  path: string | null;
  /** True for a folder (opening it shows it in the file manager). */
  folder: boolean;
  /** False when nothing is at the path yet: the row says so and opens the folder it will be in. */
  exists: boolean;
  /** The open token of an existing file (ctx.ref), else null. */
  ref: string | null;
}

/** The section's view model. */
export interface FilesView {
  rows: FileRow[];
  /** The last click's outcome, said in this section: path copied, or what failed. */
  note: FileNote | null;
}

/** The outcome codes of a click in this section. */
export type FileNote = "copied" | "copy_failed" | "folder_failed";

/** How long the newest run log's name is reused: finding it stats every log, and the tab redraws every 2 seconds. */
const NEWEST_FRESH_MS = 3000;
/** Newest logs searched for a process's own log: a process at work wrote its log recently. */
const PROCESS_LOGS = 50;
/** How much earlier than its process a log may say it started (two clocks' rounding), in ms. */
const START_SLACK_MS = 5000;

/** True when the path is there now; any read failure counts as not there. */
function exists(file: string): boolean {
  return fs.existsSync(file);
}

/** The newest run log, or null; reused for a few seconds (see NEWEST_FRESH_MS). */
function newestRunLog(ctx: TabContext, folders: string[]): string | null {
  const kept = ctx.memory.newestLog as { at: number; file: string | null; key: string } | undefined;
  const key = folders.join("|");
  const now = Date.now();
  // A kept answer is used only for the same folders and while the file is still there.
  if (kept && kept.key === key && now - kept.at < NEWEST_FRESH_MS && kept.file && exists(kept.file)) {
    return kept.file;
  }
  const file = findLogs(folders, 1)[0] ?? null;
  ctx.memory.newestLog = { at: now, file, key };
  return file;
}

/** Every location the section lists, or none when the host cannot say where the data folder is (tests, older hosts). */
function locations(ctx: TabContext): { id: string; what: FileWhat; path: string | null; folder: boolean }[] {
  const places = ctx.logPlaces?.();
  if (!places) {
    return [];
  }
  const folders = ctx.logFolders?.() ?? [];
  const out: { id: string; what: FileWhat; path: string | null; folder: boolean }[] = [];
  const add = (what: FileWhat, file: string | null, folder: boolean, id: string = what): void => {
    out.push({ id, what, path: file, folder });
  };
  add("newest_log", newestRunLog(ctx, folders), false);
  add("error_log", errorLogFile(places.data), false);
  // The run log folders: this project's, the one for all projects, then any older place that still exists.
  const all = path.join(places.data, LOG_FOLDER);
  const own = ctx.project ? path.join(ctx.project.folder, LOG_FOLDER) : null;
  let old = 0;
  for (const folder of new Set([...folders, all, ...places.legacy.map((root) => path.join(root, LOG_FOLDER))])) {
    if (folder === own) {
      add("logs_project", folder, true);
    } else if (folder === all) {
      add("logs_all", folder, true);
    } else if (exists(folder)) {
      // An older location with nothing in it was never used, so it is not listed.
      add("logs_old", folder, true, `logs_old_${old++}`);
    }
  }
  add("helper_logs", path.join(places.data, "logs"), true);
  const server = path.join(places.data, "llamacpp", "logs");
  // Only the llama.cpp engine writes here; a PC that never used it has no such folder to find.
  if (exists(server)) {
    add("server_logs", server, true);
  }
  // The project list: the first name that exists, else the one the tool creates (register.py).
  const registry = REGISTRY_FILES.map((name) => path.join(places.data, name)).find(exists)
    ?? path.join(places.data, REGISTRY_FILES[0]);
  add("registry", registry, false);
  add("shared_settings", path.join(places.data, "settings", "shared.json"), false);
  return out;
}

/** The section's view model. */
export function filesView(ctx: TabContext): FilesView {
  const rows = locations(ctx).map((l): FileRow => {
    const there = !!l.path && exists(l.path);
    // Only an existing file gets an open token; folders and missing files act through this tab's ops.
    return { ...l, exists: there, ref: there && !l.folder ? ctx.ref(l.path!) : null };
  });
  return { rows, note: (ctx.memory.fileNote as FileNote | undefined) ?? null };
}

/** The folder to show for a row: itself, else the nearest folder above it that exists (a file not made yet). */
function folderToShow(file: string, folder: boolean): string {
  let at = folder ? file : path.dirname(file);
  // Stops at the drive root, whose parent is itself.
  while (!exists(at) && path.dirname(at) !== at) {
    at = path.dirname(at);
  }
  return at;
}

/**
 * A click on a row's folder or missing file ("fileReveal") or on its Copy Path ("fileCopy"). The row is looked up in a
 * fresh list by id, so the screen never names a path; every outcome but a shown folder leaves a line in the section.
 */
export async function fileOp(ctx: TabContext, op: "fileReveal" | "fileCopy", args: unknown): Promise<void> {
  const id = (args as { id?: unknown } | null)?.id;
  const row = locations(ctx).find((l) => l.id === id && l.path);
  const failed: FileNote = op === "fileCopy" ? "copy_failed" : "folder_failed";
  if (!row) {
    ctx.log?.(`activity: ${op} found no listed location`);
    ctx.memory.fileNote = failed;
    return;
  }
  if (op === "fileCopy") {
    ctx.memory.fileNote = ctx.copyText && (await ctx.copyText(row.path!)) ? "copied" : failed;
    return;
  }
  // The file manager opening is the visible outcome; only a refusal needs words.
  if (!ctx.revealFolder || !(await ctx.revealFolder(folderToShow(row.path!, row.folder)))) {
    ctx.memory.fileNote = failed;
  }
}

/**
 * The run log each process writes, by process id: a log with no footer whose header names that pid. The start time
 * check keeps an old log of a reused process id from being offered as this process's.
 */
export function processLogs(ctx: TabContext, list: readonly { pid: number; start: string }[]): Map<number, string> {
  const found = new Map<number, string>();
  // Newest first, so the first match for a pid is its current log.
  for (const file of findLogs(ctx.logFolders?.() ?? [], PROCESS_LOGS)) {
    const info = describeLog(file);
    if (info.outcome !== "running") {
      continue;
    }
    const pid = logPid(file);
    const process = list.find((p) => p.pid === pid);
    if (process && !found.has(process.pid) && !(Date.parse(info.at) < Date.parse(process.start) - START_SLACK_MS)) {
      found.set(process.pid, file);
    }
  }
  return found;
}
