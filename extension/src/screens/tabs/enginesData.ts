/*
 * Setup > Engine, "Ollama logs and downloads" (under Folders and disk): sizes, cleanup, and Move Ollama Logs and
 * Downloads.
 *
 *   - Sizes come with the engines status, which runs by itself; the card has no check button.
 *   - Move Ollama Logs and Downloads is one click (it can be undone): VS Code's folder picker, the read-only check
 *     (`engines ollama-data-move --to FOLDER --dry-run`), then the move. Undo Move moves the files back.
 *     With "Ask before every file change" on, the inline question comes first.
 *   - Clean Up, Clear Current Log and Delete Old Copy delete for good, so each asks inline in this card first.
 *   - Every refusal and failure shows the tool's sentence in this card with its fix button (style guide 7.11).
 *
 * The one-click buttons carry a token the host redeems only for a real click, which is what lets their runs carry the
 * owner go-ahead (they close and start Ollama). No vscode import: tested without VS Code.
 */
import { CliOllamaData, CliStatus } from "../../checks/kinds/engines";
import { StatusLevel } from "../status";
import { stepped } from "../steps";
import { TabContext } from "../tab";

/** The card's anchor: its run bar, confirmation and results render here. */
export const DATA_ANCHOR = "ollamaData";
/** The prefix of this card's one-click keys, so the controller anchors their run bars here. */
export const DATA_KEY_PREFIX = "ollamaData:";
/** The ops this part handles (each only asks a question; the answer arrives in confirm()). */
export const DATA_OPS = ["dataClean", "dataClearLog", "dataDeleteCopy"];
const KEY = "engines.ollamaData";

/** What a click does. "move" opens the picker; "retry" checks the same folder again; "moveNow" was confirmed. */
type Act = "move" | "retry" | "moveNow" | "undo" | "undoNow" | "recover" | "start" | "clean" | "clearLog" | "deleteCopy"
  | "moveLogs" | "throughSaropa";

/** What a confirmation or one-click token carries back (kept by the host, never sent to the screen). */
export interface DataPending { kind: "ollamaData"; act: Act; path?: string }

/** True for this part's pending data. */
export function isDataPending(p: unknown): p is DataPending {
  return !!p && typeof p === "object" && (p as { kind?: unknown }).kind === "ollamaData";
}

/** A button: a one-click `token`, or an `op` that asks first. */
export interface DataButton { label: string; params?: Record<string, string>; token?: string; op?: string; args?: Record<string, string> }

/** The card as the screen gets it. */
export interface DataView {
  folder: string;
  /** False before Ollama has ever run (no folder to measure or move). */
  exists: boolean;
  total: string;
  logs: string;
  downloads: string;
  files: { path: string; size: string; inUse: boolean }[];
  /** Where the folder was moved to, or null. */
  linkedTo: string | null;
  busy: "checking" | "moving" | "undoing" | "recovering" | "starting" | "deleting" | null;
  /** Clean Up with the size it frees; null when nothing can be deleted. */
  clean: DataButton | null;
  /** A large current log Ollama holds, with the way to clear it. */
  bigLog: null | { path: string; size: string; button: DataButton };
  /** Old copies a move or undo left, each with Delete Old Copy. */
  copies: { path: string; size: string; button: DataButton }[];
  /** Move Ollama Logs and Downloads (not moved yet), or null. */
  move: DataButton | null;
  /** Undo Move (moved), or null. */
  undo: DataButton | null;
  /** A move that stopped part way: Finish Recovery. */
  unfinished: null | { button: DataButton | null };
  /** The folder it was moved to cannot be found; `button` restores the backup when one is kept. */
  missing: null | { target: string; button: DataButton | null };
  /**
   * Ollama's server logs on the system drive, with the fix in the same card: `held` (Ollama was started by its tray app,
   * so its log is still written there) offers Start Ollama Through Saropa; `waiting` (old logs nobody holds) offers
   * Move Server Logs. Null when none are left on the system drive.
   */
  serverLogs: null | { kind: "held" | "waiting"; size: string; count: number; button: DataButton | null };
  /** The tool's logs folder holding Ollama's server logs now, or null when it holds none. */
  toolLogs: null | { folder: string; size: string };
  /** Why the folder could not be measured, or null. */
  readError: string | null;
  /** The last click's refusal, failure or result. */
  outcome: null | { text: string; ok: boolean; logRef: string | null; fixes: DataButton[] };
  level: StatusLevel;
}

/** What the tool printed, only the fields this part reads. */
interface Doc { state?: unknown; code?: unknown; summary?: unknown; recovered?: unknown }

/** What the part keeps between clicks. */
interface Memory {
  busy: DataView["busy"];
  /** The destination last picked, for Try Again. */
  target: string | null;
  /** The act of the last outcome, so its Try Again repeats that act. */
  last: { act: Act; path?: string } | null;
  outcome: { text: string; ok: boolean; logRef: string | null; code: string | null; recovered: boolean | null } | null;
}

/** An absolute Windows or POSIX path (a picker result is checked before it goes on a command line). */
const ABSOLUTE_PATH = /^(?:[a-zA-Z]:[\\/]|\/|\\\\)/;
/** A backup folder's name ends with this mark and a time (hub.engines.data_move). */
const BACKUP_MARK = ".before-move-";

/** The part's memory, made on first use. */
function mem(ctx: TabContext): Memory {
  const held = ctx.memory[KEY] as Memory | undefined;
  if (held) {
    return held;
  }
  const fresh: Memory = { busy: null, target: null, last: null, outcome: null };
  ctx.memory[KEY] = fresh;
  return fresh;
}

/** The Ollama data facts of the engines status, or null (not read yet, or an older tool). */
function facts(ctx: TabContext): CliOllamaData | null {
  const r = ctx.check<{ cli?: CliStatus }>("engines");
  return (r?.ok && r.data?.cli?.ollama_data) || null;
}

/** A one-click button; undefined when the host issues no tokens (a button that could not act is not drawn). */
function click(ctx: TabContext, act: Act, label: string): DataButton | null {
  if (!ctx.oneClick) {
    return null;
  }
  return { label, token: ctx.oneClick(DATA_KEY_PREFIX + act, { kind: "ollamaData", act } satisfies DataPending) };
}

/** The buttons that clear the last refusal or failure. */
function fixesFor(ctx: TabContext, m: Memory): DataButton[] {
  const code = m.outcome?.code;
  if (!m.outcome || m.outcome.ok || !code) {
    return [];
  }
  const one = (b: DataButton | null): DataButton[] => (b ? [b] : []);
  // The files are gone as asked, but Ollama is still closed.
  if (code === "not_started") {
    return one(click(ctx, "start", "engines.data.start"));
  }
  // Finish Recovery and Undo Move have their own buttons in the card when they apply.
  if (code === "unfinished" || code === "source_linked" || m.outcome.recovered === false) {
    return [];
  }
  // A destination that will not do: pick another one.
  if (code.startsWith("target_") && code !== "target_missing") {
    return one(click(ctx, "move", "engines.data.choose_other"));
  }
  const last = m.last;
  if (!last) {
    return [];
  }
  // A delete asks again before it runs; the others repeat on the click.
  if (last.act === "clean" || last.act === "clearLog") {
    return [{ label: "engines.data.try_again", op: last.act === "clean" ? "dataClean" : "dataClearLog" }];
  }
  if (last.act === "deleteCopy") {
    return last.path ? [{ label: "engines.data.try_again", op: "dataDeleteCopy", args: { path: last.path } }] : [];
  }
  const again: Act = last.act === "undo" || last.act === "undoNow" ? "undo" : last.act === "recover" ? "recover"
    : last.act === "start" || last.act === "moveLogs" || last.act === "throughSaropa" ? last.act : "retry";
  return one(click(ctx, again, "engines.data.try_again"));
}

/** The card, or null off Windows and before the status has been read. */
export function dataView(ctx: TabContext): DataView | null {
  const d = facts(ctx);
  if (!d || !d.windows || !d.folder) {
    return null;
  }
  const m = mem(ctx);
  const s = d.sizes;
  const exists = !!s?.exists;
  const unfinished = d.unfinished ? { button: click(ctx, "recover", "engines.data.recover") } : null;
  const hasBackup = d.copies.some((c) => c.path.includes(BACKUP_MARK));
  const missing = !unfinished && d.linked_to && d.target_missing
    ? { target: d.linked_to, button: hasBackup ? click(ctx, "undo", "engines.data.undo") : null } : null;
  const readError = !unfinished && !missing && s?.error ? s.error : null;
  const big = !unfinished ? s?.large_in_use?.[0] : undefined;
  // A move that stopped part way has the one fix, Finish Recovery, so the failure adds no second button.
  const outcome = m.outcome ? { text: m.outcome.text, ok: m.outcome.ok, logRef: m.outcome.logRef,
    fixes: unfinished ? [] : fixesFor(ctx, m) } : null;
  // The act a failure's fix button repeats: its usual button steps aside, so one act never has two buttons.
  const retried = outcome?.fixes.length ? m.last?.act : undefined;
  const movingRetried = retried === "move" || retried === "retry" || retried === "moveNow";
  // Server logs still on the system drive: a held one (tray-started Ollama) outranks old ones, and each carries its fix.
  const sl = d.server_logs;
  const serverLogs = !unfinished && !d.linked_to && sl && sl.held.length
    ? { kind: "held" as const, size: sl.held_size, count: sl.held.length,
        button: click(ctx, "throughSaropa", "engines.data.through_saropa") }
    : !unfinished && !d.linked_to && sl && sl.waiting_count > 0
      ? { kind: "waiting" as const, size: sl.waiting_size, count: sl.waiting_count,
          button: click(ctx, "moveLogs", "engines.data.move_logs") }
      : null;
  const toolLogs = sl && sl.tool_bytes > 0 ? { folder: sl.folder, size: sl.tool_size } : null;
  const attention = !!unfinished || !!missing || !!readError || (!!outcome && !outcome.ok) || !!serverLogs;
  return {
    folder: d.folder, exists,
    total: s?.total || "", logs: s?.logs || "", downloads: s?.downloads || "",
    files: (s?.files || []).map((f) => ({ path: f.path, size: f.size, inUse: f.in_use })),
    linkedTo: d.target_missing ? null : d.linked_to,
    busy: m.busy,
    clean: !unfinished && retried !== "clean" && exists && (s?.cleanable_bytes || 0) > 0
      ? { label: "engines.data.clean", params: { size: s!.cleanable }, op: "dataClean" } : null,
    bigLog: big && retried !== "clearLog" ? { path: big.path, size: big.size, button: { label: "engines.data.clear_log", op: "dataClearLog" } } : null,
    copies: unfinished ? [] : d.copies.map((c) => ({ path: c.path, size: c.size,
      button: { label: "engines.data.delete_copy", op: "dataDeleteCopy", args: { path: c.path } } })),
    move: !unfinished && !movingRetried && !d.linked_to && exists ? click(ctx, "move", "engines.data.move") : null,
    undo: !unfinished && retried !== "undo" && retried !== "undoNow" && d.linked_to && !d.target_missing
      ? click(ctx, "undo", "engines.data.undo") : null,
    unfinished, missing, readError, outcome, serverLogs, toolLogs,
    level: attention ? "attention" : "ok",
  };
}

/** Keep a line for the card: a refusal the extension itself makes, before any run. */
function say(ctx: TabContext, text: string, code: string, act: Act): void {
  const m = mem(ctx);
  m.last = { act };
  m.outcome = { text, ok: false, logRef: null, code, recovered: null };
  ctx.refresh();
}

/** Run one command of this card, keep its sentence and log, and read the status again. */
async function runTool(ctx: TabContext, act: Act, busy: DataView["busy"], label: string, args: string[], ownerGo: boolean): Promise<void> {
  const m = mem(ctx);
  m.busy = busy;
  m.outcome = null;
  ctx.refresh();
  const request = { label, script: "translate" as const, args, log: "always" as const, resultInTab: true };
  const result = await ctx.run(ownerGo ? { ...request, ownerGo: true, repeat: "never" } : request);
  m.busy = null;
  const doc = (result.json && typeof result.json === "object" ? result.json : {}) as Doc;
  const text = typeof doc.summary === "string" && doc.summary ? doc.summary : result.message || result.summary;
  m.outcome = { text, ok: result.ok, logRef: result.log ? ctx.ref(result.log) : null,
    code: result.ok ? null : typeof doc.code === "string" ? doc.code : "failed",
    recovered: typeof doc.recovered === "boolean" ? doc.recovered : null };
  // The sizes, the link and the old copies all changed (or may have, after a stopped run).
  ctx.requestCheck("engines", "Ollama logs and downloads");
  ctx.refresh();
}

/** Check the picked folder (read only), then move, or ask first when every file change asks. */
async function checkAndMove(ctx: TabContext, target: string): Promise<void> {
  // A check and then a move: a Stop on the check must start no move (steps.ts).
  ctx = stepped(ctx);
  const m = mem(ctx);
  m.target = target;
  m.last = { act: "retry" };
  m.busy = "checking";
  m.outcome = null;
  ctx.refresh();
  const check = await ctx.run({ label: ctx.t("Checking the new folder for Ollama's logs and downloads"), script: "translate", auto: true,
    args: ["engines", "ollama-data-move", "--to", target, "--dry-run", "--format", "json"], log: "onFailure", resultInTab: true });
  m.busy = null;
  const doc = (check.json && typeof check.json === "object" ? check.json : {}) as Doc;
  if (!check.ok || doc.state !== "ready") {
    const text = typeof doc.summary === "string" && doc.summary ? doc.summary : check.message || check.summary;
    m.outcome = { text, ok: false, logRef: check.log ? ctx.ref(check.log) : null,
      code: typeof doc.code === "string" ? doc.code : "failed", recovered: null };
    ctx.refresh();
    return;
  }
  if (ctx.option("run.confirmWrites")) {
    ctx.askConfirm({ anchor: DATA_ANCHOR, action: ctx.t("Move Ollama Logs and Downloads"),
      text: ctx.t("Close Ollama, move its logs and downloads to {folder}, then start it again?", { folder: target }),
      data: { kind: "ollamaData", act: "moveNow", path: target } satisfies DataPending });
    ctx.refresh();
    return;
  }
  await moveNow(ctx, target);
}

/** The move itself. */
async function moveNow(ctx: TabContext, target: string): Promise<void> {
  mem(ctx).last = { act: "retry" };
  await runTool(ctx, "moveNow", "moving", ctx.t("Moving Ollama's logs and downloads"),
    ["engines", "ollama-data-move", "--to", target, "--format", "json"], true);
}

/** Move the files back. */
async function undoNow(ctx: TabContext): Promise<void> {
  mem(ctx).last = { act: "undo" };
  await runTool(ctx, "undoNow", "undoing", ctx.t("Moving Ollama's files back"),
    ["engines", "ollama-data-move", "--undo", "--format", "json"], true);
}

/** A click on one of the ops that delete for good: ask inline, saying what goes and how much it frees. */
export function handleDataOp(op: string, args: unknown, ctx: TabContext): boolean {
  if (!DATA_OPS.includes(op)) {
    return false;
  }
  const d = facts(ctx);
  // One thing at a time in this card: a click while it works only redraws.
  if (!d || mem(ctx).busy) {
    ctx.refresh();
    return true;
  }
  if (op === "dataClean" && d.sizes && d.sizes.cleanable_bytes > 0) {
    ctx.askConfirm({ anchor: DATA_ANCHOR, action: ctx.t("Delete {size}", { size: d.sizes.cleanable }),
      text: ctx.t("Delete old Ollama logs and downloaded installers, freeing {size}? Deleted files cannot be restored.",
        { size: d.sizes.cleanable }),
      data: { kind: "ollamaData", act: "clean" } satisfies DataPending });
  } else if (op === "dataClearLog" && d.sizes?.large_in_use?.length) {
    const log = d.sizes.large_in_use[0];
    ctx.askConfirm({ anchor: DATA_ANCHOR, action: ctx.t("Clear Current Log"),
      text: ctx.t("Close Ollama, delete its current log ({size}) and other old files, then start it again? Deleted files cannot be restored.",
        { size: log.size }),
      data: { kind: "ollamaData", act: "clearLog" } satisfies DataPending });
  } else if (op === "dataDeleteCopy") {
    const path = (args as { path?: unknown } | null)?.path;
    // Only a copy the status lists; the screen's path is never trusted on its own.
    const copy = d.copies.find((c) => c.path === path);
    if (copy) {
      ctx.askConfirm({ anchor: DATA_ANCHOR, action: ctx.t("Delete Old Copy"),
        text: ctx.t("Delete {folder}, freeing {size}? It cannot be restored.", { folder: copy.path, size: copy.size }),
        data: { kind: "ollamaData", act: "deleteCopy", path: copy.path } satisfies DataPending });
    }
  }
  ctx.refresh();
  return true;
}

/** Run a clicked one-click button or a confirmed question (from the controller's confirm()). */
export async function runDataPending(p: DataPending, ctx: TabContext): Promise<void> {
  // A click may lead to more than one run (check, then move), so one Stop ends them all.
  ctx = stepped(ctx);
  const m = mem(ctx);
  if (m.busy) {
    ctx.refresh();
    return;
  }
  // Anything that closes Ollama waits for a translation of this window, which the tool cannot see before it loads.
  const closesOllama = p.act !== "clean" && p.act !== "deleteCopy" && p.act !== "start" && p.act !== "moveLogs";
  if (closesOllama && ctx.modelBusy?.()) {
    say(ctx, ctx.t("A translation is running. Wait for it to finish or stop it, then try again."), "job_running", p.act);
    return;
  }
  switch (p.act) {
    case "move": {
      if (!ctx.pickFile) {
        // The picker exists only inside VS Code; the sentence says where to go.
        say(ctx, ctx.t("The folder picker is not available here. Open Saropa Translate in VS Code to choose the folder."), "no_picker", p.act);
        return;
      }
      const chosen = await ctx.pickFile({ title: ctx.t("Choose an empty or new folder for Ollama's logs and downloads"),
        action: ctx.t("Move Here"), folders: true });
      if (!chosen) {
        // Cancelled: the click still ends in a visible line, and nothing changed.
        m.last = null;
        m.outcome = { text: ctx.t("No folder chosen. Nothing changed."), ok: true, logRef: null, code: null, recovered: null };
        ctx.refresh();
        return;
      }
      if (!ABSOLUTE_PATH.test(chosen)) {
        say(ctx, ctx.t("Choose a folder by its full path."), "target_not_absolute", p.act);
        return;
      }
      await checkAndMove(ctx, chosen);
      return;
    }
    case "retry":
      if (m.target) {
        await checkAndMove(ctx, m.target);
      } else {
        ctx.refresh();
      }
      return;
    case "moveNow":
      if (p.path) {
        await moveNow(ctx, p.path);
      }
      return;
    case "undo":
      if (ctx.option("run.confirmWrites")) {
        ctx.askConfirm({ anchor: DATA_ANCHOR, action: ctx.t("Undo Move"), text: ctx.t("Close Ollama, move its logs and downloads back, then start it again?"),
          data: { kind: "ollamaData", act: "undoNow" } satisfies DataPending });
        ctx.refresh();
        return;
      }
      await undoNow(ctx);
      return;
    case "undoNow":
      await undoNow(ctx);
      return;
    case "recover":
      m.last = { act: "recover" };
      await runTool(ctx, p.act, "recovering", ctx.t("Finishing the move of Ollama's files"),
        ["engines", "ollama-data-move", "--recover", "--format", "json"], true);
      return;
    case "start":
      m.last = { act: "start" };
      await runTool(ctx, p.act, "starting", ctx.t("Starting Ollama"), ["engines", "ollama", "start", "--format", "jsonl"], true);
      return;
    case "moveLogs":
      // Copies and deletes log files only: no Ollama close, so no owner go-ahead. A held log is skipped and named.
      m.last = { act: "moveLogs" };
      await runTool(ctx, p.act, "deleting", ctx.t("Moving Ollama's server logs to the tool's logs folder"),
        ["engines", "ollama-data", "--move-logs", "--format", "json"], false);
      return;
    case "throughSaropa":
      // Closes the tray-started Ollama, moves every server log, starts it again with its output in the tool's logs.
      m.last = { act: "throughSaropa" };
      await runTool(ctx, p.act, "starting", ctx.t("Restarting Ollama through Saropa Translate"),
        ["engines", "ollama-data", "--through-saropa", "--format", "json"], true);
      return;
    case "clean":
      m.last = { act: "clean" };
      await runTool(ctx, p.act, "deleting", ctx.t("Deleting old Ollama logs and downloads"),
        ["engines", "ollama-data", "--clean", "--format", "json"], false);
      return;
    case "clearLog":
      m.last = { act: "clearLog" };
      await runTool(ctx, p.act, "deleting", ctx.t("Clearing the current Ollama log"),
        ["engines", "ollama-data", "--clean", "--current-logs", "--format", "json"], true);
      return;
    case "deleteCopy":
      if (p.path) {
        m.last = { act: "deleteCopy", path: p.path };
        await runTool(ctx, p.act, "deleting", ctx.t("Deleting the old copy"),
          ["engines", "ollama-data-move", "--delete-copy", p.path, "--format", "json"], false);
      }
  }
}

/** Fix (audit G4): a failed click must not leave the data card busy; the failure hook of the tab calls this. */
export function releaseDataBusy(ctx: TabContext): void {
  mem(ctx).busy = null;
}
