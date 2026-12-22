/*
 * Check > Logs: every dated run log, newest first, read in place (owner: "when translations fail there's nothing for
 * me to inspect ... log everything to \reports\ dated folder and files. those logs should be surfaced in the web
 * views").
 *
 * The list comes from logFile.findLogs over ctx.logFolders() (the project's reports folder when writable, the tool's
 * data folder, the tool's old one) and logFile.describeLog for each file: what ran, for which project, when, its size
 * and how it ended. The screen sends a row's listed id, never a path: an id is resolved only against the listing this
 * controller just made, so a page script cannot name a file of its own. The chosen log's text is sent as plain text
 * (the screen sets textContent only), its newest part first; while it runs the screen asks for its new lines every
 * 2 seconds ("tail") and they are appended here, keeping at most KEEP_TEXT characters.
 *
 * No vscode import: the controller is tested without VS Code.
 */
import * as fs from "fs";
import * as path from "path";
import { LogInfo, LogKind, describeLog, describeOther, findLogs, readFrom } from "../../logFile";
import { TabContext, TabController } from "../tab";

/** How many logs the list shows: the newest; older ones stay on disk and in the folder Open Folder shows. */
export const MAX_LOGS = 50;
/** Most characters of one log kept for the screen; a long live log keeps its newest part. */
export const KEEP_TEXT = 512 * 1024;
/** A listing younger than this is reused by a redraw; a click (select, tail, refresh) always lists again. */
const LIST_FRESH_MS = 3000;
/** Longest row id accepted from the screen: a log file name plus a "~n" for a repeated name. */
const MAX_ID = 200;

/** One row of the list: its id (the screen's handle) and the file's description. */
interface Entry {
  id: string;
  info: LogInfo;
}

/** The listing as last made, with when, kept in ctx.memory. */
interface Listing {
  at: number;
  entries: Entry[];
}

/** The chosen log: which row, its file, the text read so far and where the next read starts. */
interface Shown {
  id: string;
  path: string;
  text: string;
  /** Byte offset of the next tail read. */
  next: number;
  /** True when the text starts after the file's start (a long log, or text dropped past KEEP_TEXT). */
  cut: boolean;
}

/**
 * Why the last click changed less than asked: "gone" (the chosen log is not in the list any more: removed or moved),
 * "folder_failed" (the system refused to show the folder), "copied" (Copy Path worked: the click's own visible outcome,
 * since the redraw replaces the button), "copy_failed" (the clipboard refused). Shown in the viewer's own card with what to do.
 */
interface Note {
  code: "gone" | "folder_failed" | "copied" | "copy_failed";
}

/** One row as the screen draws it. */
export interface LogRow {
  id: string;
  what: string;
  project: string | null;
  /** Start time (ISO), or the file's write time for an old log. */
  at: string;
  size: number;
  outcome: LogInfo["outcome"];
  /** The recorded cause of a failed or stopped run, or null. */
  cause: string | null;
  /** What kind of log it is (a run log, the helper's records, the error record, a model server log, a benchmark run); absent reads as a run log. */
  kind?: LogKind;
}

/** The chosen log as the screen draws it. */
export interface LogShown {
  id: string;
  name: string;
  what: string;
  /** The file's path, shown as text only; Open in Editor goes through `ref`. */
  path: string;
  outcome: LogInfo["outcome"];
  cause: string | null;
  text: string;
  cut: boolean;
  /** The open token for Open in Editor (ctx.ref). */
  ref: string;
  /** True when the host can show the log's folder in the system file manager (Open Folder). */
  canOpenFolder: boolean;
}

/** The tab's whole view model. */
export interface LogsView {
  /** The reports folders searched, as text: the empty list names them. */
  folders: string[];
  rows: LogRow[];
  selected: LogShown | null;
  note: Note | null;
}

/**
 * The newest logs with their ids. A name seen twice (the same run name in two folders) gets "~2", "~3" so every id
 * names one file. Reused from memory while young unless `fresh`, so a redraw on every check result stays cheap.
 */
function listing(ctx: TabContext, fresh: boolean): Entry[] {
  const kept = ctx.memory.listing as Listing | undefined;
  const now = Date.now();
  // A click lists again, so what it acts on is what is on disk now.
  if (kept && !fresh && now - kept.at < LIST_FRESH_MS) {
    return kept.entries;
  }
  const seen = new Map<string, number>();
  // The dated run logs, then the tool's other logs (the helper's .jsonl records, errors.log, model server logs and
  // benchmark runs): all newest first in one list, so a machine record is found from the same screen as a run.
  const files = [
    ...findLogs(ctx.logFolders?.() ?? [], MAX_LOGS).map((file) => ({ file, info: describeLog(file) })),
    ...(ctx.otherLogs?.() ?? []).map((file) => ({ file, info: wordedOther(ctx, describeOther(file)) })),
  ].sort((a, b) => writtenAt(b.file) - writtenAt(a.file)).slice(0, MAX_LOGS);
  const entries = files.map(({ info }) => {
    const n = (seen.get(info.name) ?? 0) + 1;
    seen.set(info.name, n);
    return { id: n > 1 ? `${info.name}~${n}` : info.name, info };
  });
  ctx.memory.listing = { at: now, entries } satisfies Listing;
  return entries;
}

/** When a file was last written (ms); 0 when it cannot be read, so it sorts last instead of failing the list. */
function writtenAt(file: string): number {
  try {
    return fs.statSync(file).mtimeMs;
  } catch {
    return 0;
  }
}

/** A machine log's row text: what it is, in words, with its file or run name. */
function wordedOther(ctx: TabContext, info: LogInfo): LogInfo {
  const name = info.what;
  switch (info.kind) {
    case "daemon":
      return { ...info, what: ctx.t("Background helper record ({name})", { name }) };
    case "setup":
      return { ...info, what: ctx.t("Setup changes ({name})", { name }) };
    case "errors":
      return { ...info, what: ctx.t("Errors the tool recorded ({name})", { name }) };
    case "engine":
      return { ...info, what: ctx.t("Model server log ({name})", { name }) };
    case "bench":
      return { ...info, what: ctx.t("Benchmark run {name}", { name }) };
    default:
      return info;
  }
}

/** Text of a log read from the middle: its first, partial line is dropped so the view starts on a whole line. */
function fromLineStart(text: string): string {
  const cut = text.indexOf("\n");
  // No line end at all: the partial line is all there is, so it stays.
  return cut >= 0 ? text.slice(cut + 1) : text;
}

/** Keep the newest KEEP_TEXT characters, from a line start; true in `cut` when anything was dropped. */
function capped(text: string): { text: string; cut: boolean } {
  if (text.length <= KEEP_TEXT) {
    return { text, cut: false };
  }
  return { text: fromLineStart(text.slice(text.length - KEEP_TEXT)), cut: true };
}

/** Read a log from its newest part (logFile.readFrom with offset 0) for a fresh selection. */
function firstRead(id: string, file: string): Shown {
  const read = readFrom(file, 0);
  // readFrom started inside the file when the text is shorter than the file: a long log shows its newest part.
  const cut = read.size > Buffer.byteLength(read.text, "utf8");
  return { id, path: file, text: cut ? fromLineStart(read.text) : read.text, next: read.next, cut };
}

/** The tab's view model: the list, the chosen log with its text, and the last click's note. */
export function logsView(ctx: TabContext): LogsView {
  const entries = listing(ctx, false);
  const shown = ctx.memory.shown as Shown | undefined;
  let selected: LogShown | null = null;
  if (shown) {
    // The row's description when it is still listed; else the file itself, so an older chosen log still reads.
    const info = entries.find((e) => e.id === shown.id && e.info.path === shown.path)?.info ?? describeLog(shown.path);
    selected = { id: shown.id, name: info.name, what: info.what, path: shown.path, outcome: info.outcome, cause: info.cause,
      text: shown.text, cut: shown.cut, ref: ctx.ref(shown.path), canOpenFolder: !!ctx.revealFolder };
  }
  return {
    folders: ctx.logFolders?.() ?? [],
    rows: entries.map(({ id, info }) => ({ id, what: info.what, project: info.project, at: info.at, size: info.size,
      outcome: info.outcome, cause: info.cause, kind: info.kind ?? "run" })),
    selected,
    note: (ctx.memory.note as Note | undefined) ?? null,
  };
}

/** The id a click sent, or null when it is not a short string (the screen is untrusted). */
function idOf(args: unknown): string | null {
  const id = (args as { id?: unknown } | null)?.id;
  return typeof id === "string" && id.length > 0 && id.length <= MAX_ID ? id : null;
}

/**
 * Select a row. Resolved only against a fresh listing: an id that is not there (the file was removed or moved since
 * the list was drawn, or a forged id) selects nothing and leaves the "gone" note with what to do. A click on the row
 * already shown closes it.
 */
function select(ctx: TabContext, args: unknown): void {
  const id = idOf(args);
  const shown = ctx.memory.shown as Shown | undefined;
  ctx.memory.note = undefined;
  // The open row clicked again: the reader closes, as a tree row folds.
  if (id && shown?.id === id) {
    ctx.memory.shown = undefined;
    return;
  }
  const entry = id ? listing(ctx, true).find((e) => e.id === id) : undefined;
  if (!entry) {
    // Logged with the id only: it names a file of the list, never a path the screen chose.
    ctx.log?.(`logs: select ${JSON.stringify(id)} found no listed log; the list is drawn again`);
    ctx.memory.shown = undefined;
    ctx.memory.note = { code: "gone" } satisfies Note;
    return;
  }
  ctx.memory.shown = firstRead(entry.id, entry.info.path);
}

/**
 * The chosen log's new lines since the last read (the screen asks every 2 seconds while it runs). A file that shrank
 * (rewritten) is read again from its newest part; a file that is gone closes the reader with the "gone" note.
 */
function tail(ctx: TabContext): void {
  const shown = ctx.memory.shown as Shown | undefined;
  // The list refreshes too, so a run that ended shows its outcome in its row.
  listing(ctx, true);
  if (!shown) {
    return;
  }
  if (!fs.existsSync(shown.path)) {
    ctx.log?.(`logs: the log being read is gone: ${shown.path}`);
    ctx.memory.shown = undefined;
    ctx.memory.note = { code: "gone" } satisfies Note;
    return;
  }
  const read = readFrom(shown.path, shown.next);
  // Smaller than what was read: the file was replaced, so the reader starts over on its newest part.
  if (read.size < shown.next) {
    ctx.memory.shown = firstRead(shown.id, shown.path);
    return;
  }
  // Nothing new: the text and offset stay as they are.
  if (!read.text) {
    return;
  }
  const kept = capped(shown.text + read.text);
  ctx.memory.shown = { ...shown, text: kept.text, next: read.next, cut: shown.cut || kept.cut } satisfies Shown;
}

/** Show the chosen log's folder in the system file manager; a refusal leaves the "folder_failed" note. */
async function openFolder(ctx: TabContext): Promise<void> {
  const shown = ctx.memory.shown as Shown | undefined;
  ctx.memory.note = undefined;
  // The button is drawn only with a chosen log and a host that can show folders; a stale click redraws.
  if (!shown || !ctx.revealFolder) {
    ctx.log?.("logs: Open Folder with no log chosen or no folder opener; the tab is drawn again");
    return;
  }
  const ok = await ctx.revealFolder(path.dirname(shown.path));
  if (!ok) {
    ctx.log?.(`logs: the system refused to show ${path.dirname(shown.path)}`);
    ctx.memory.note = { code: "folder_failed" } satisfies Note;
  }
}

/**
 * Copy Path beside Open Folder: the chosen log's folder path on the clipboard. A refused clipboard leaves the same
 * "folder_failed" note's kind of line (the tab says what failed) so the click is never silent.
 */
async function copyFolderPath(ctx: TabContext): Promise<void> {
  const shown = ctx.memory.shown as Shown | undefined;
  ctx.memory.note = undefined;
  if (!shown || !ctx.copyText) {
    ctx.log?.("logs: Copy Path with no log chosen or no clipboard; the tab is drawn again");
    // Fix: this branch left no note, so the click ended in a silent redraw. The card now says the copy failed
    // (same note the clipboard-refused case uses), keeping every tap visible.
    ctx.memory.note = { code: "copy_failed" } satisfies Note;
    return;
  }
  // The redraw that follows every op replaces the button, so the outcome is a line in the card either way.
  ctx.memory.note = { code: (await ctx.copyText(path.dirname(shown.path))) ? "copied" : "copy_failed" } satisfies Note;
}

/** The Logs tab controller. */
export const controller: TabController = {
  id: "logs",
  section: "audit",
  // The prerequisite check comes first on every tab (plan 4A.2); the list itself is read from disk, no check runs it.
  checks: ["prereq"],
  // No command-line function: the tab reads the logs the other tabs' runs write.
  controls: [],
  state: (ctx) => logsView(ctx),
  // Nothing here asks for attention by number; a failed run is already counted where it ran.
  count: () => null,
  // No anchor: the tab's refusals are its own note in the viewer card (state.note), never a run bar.
  handle: async (op, args, ctx) => {
    switch (op) {
      case "select":
        select(ctx, args);
        break;
      case "close":
        // The reader's close: no log is shown.
        ctx.memory.shown = undefined;
        ctx.memory.note = undefined;
        break;
      case "tail":
        tail(ctx);
        break;
      case "refresh":
        // A fresh list from disk; the chosen log stays, and its new lines are read too.
        ctx.memory.note = undefined;
        tail(ctx);
        break;
      case "copyFolder":
        await copyFolderPath(ctx);
        break;
      case "openFolder":
        await openFolder(ctx);
        break;
      default:
        // An op this tab does not have is a screen defect; the redraw below still answers the click.
        ctx.log?.(`logs: unknown op ${op}`);
    }
    // Every op ends in a redraw (contract C-C: a visible outcome for every click).
    ctx.refresh();
  },
};
