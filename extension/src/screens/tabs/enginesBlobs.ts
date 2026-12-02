/*
 * Setup > Engines, unused Ollama files (owner request): one card part under the models list.
 *
 *   - One click scans (read only): `engines blobs --scan` lists every Ollama store on the fixed drives, the
 *     unused blobs of the store Ollama uses, and the installed models that nothing uses.
 *   - Per store: the folder size and its actions. The store in use offers Delete, Move and Keep for its unused
 *     blobs only; any other store offers Move, Delete, Ignore and "Use this folder for Ollama" for its model
 *     folders. Installed models nothing uses go through the existing remove command, never by file.
 *   - Every change button confirms IN PLACE: the first click turns that same button into the confirm label
 *     (one string key, SURE_KEY); the second click runs it; Escape or a click elsewhere puts the label back. There
 *     is no separate confirm block and no Cancel link. Delete, Move and Remove carry a one-click token (the same
 *     mechanism as the approval buttons), so only a real click runs the change and the command receives what was
 *     asked. Nothing here starts or restarts Ollama or runs a model.
 *   - Results and failures stay in this part (never a top banner); the run bar shows progress while it runs.
 *
 * Every word the screen shows is a key of dashboard/strings/engines.en.json; run labels go through ctx.t.
 * No vscode import: tested without VS Code.
 */
import * as nodePath from "path";

import { StatusLevel } from "../status";
import { TabContext } from "../tab";
import { currentOllamaFolder } from "./settings";

// ---- what the tool sends ---------------------------------------------------------------------------------------------

/**
 * What Delete would do for a target, from the tool: `trash` (the Recycle Bin has room) or `permanent` with the
 * reason (platform, not_fixed, disabled, too_big, unknown). Missing means unknown, which is treated as permanent.
 */
export interface TrashPlan { mode: "trash" | "permanent"; reason: string; free_bytes: number | null }

/**
 * Which disk holds a store, as data the page words: a Windows drive letter, a mounted macOS volume name, the macOS
 * startup disk, or nothing (other platforms). The words come from strings, never from the tool.
 */
export interface Where { kind: "drive" | "volume" | "boot" | "none"; name: string }

/** One store from `engines blobs --scan --format json`. */
interface ScanStore { path: string; drive: string; where?: Where; created?: string | null; updated?: string | null; bytes: number; blob_count: number; active: boolean; holds_program: boolean; in_project: boolean; trash?: TrashPlan }

/** The scan document, only the fields this part reads. */
export interface BlobsScan {
  store: string;
  /** The preview fields are optional: an older tool sends only name, size and age, and the part still renders. */
  orphans: { name: string; bytes: number; age_days: number; modified?: string | null; model?: string | null;
    model_date?: string | null; last_used?: string | null }[];
  orphan_count: number;
  orphan_bytes: number;
  partial_count: number;
  unreadable: string[];
  blocked: string;
  stores: ScanStore[];
  search_cut: boolean;
  configured_folder: string | null;
  unused_models: { tag: string; bytes: number | null }[];
  /** What Delete does for the unused blobs of the store in use. */
  trash?: TrashPlan;
}

// ---- what the screen gets --------------------------------------------------------------------------------------------

/** A button: the op it sends, its string key, and a one-click token when a real click must run it. */
export interface BlobsButton {
  op: string;
  args?: Record<string, unknown>;
  label: string;
  params?: Record<string, string | number>;
  /** Present on a confirming button: the screen sends it back as a confirm from a real click. */
  token?: string | null;
  /** True when this button is waiting for its second click (its label is SURE_KEY). */
  armed?: boolean;
}

/** A sentence: a string key with its words. */
export interface Say { key: string; params?: Record<string, string | number> }

/**
 * One unused file in "Why these files are unused": size, change day and age, and what is known of its origin.
 * Each fact is carried once; the screen words them.
 */
export interface BlobsFile {
  name: string;
  sizeText: string;
  days: number;
  /** Day the file was last written (YYYY-MM-DD), or null when unknown. */
  modified: string | null;
  /** The model it belonged to ("qwen3:8b") and the day of the manifest that names it; null when no source says. */
  model: string | null;
  modelDate: string | null;
  /** Last day the server log shows the file in use; null when the log does not mention it. */
  lastUsed: string | null;
}

/** One store row. */
export interface BlobsStoreRow {
  path: string;
  /** Disk label data (drive letter, volume name or startup disk). */
  where: Where;
  /** Local ISO days (YYYY-MM-DD) the folder was created and last changed; null when the disk would not say. */
  created: string | null;
  updated: string | null;
  /** The sentence of an armed action of this row (permanent delete, move destination), or null. */
  note: Say | null;
  sizeText: string;
  count: number;
  active: boolean;
  /** An install folder: only its model folders are touched. */
  program: boolean;
  /** This is the folder the hub recorded for Ollama. */
  chosen: boolean;
  actions: BlobsButton[];
}

/** The part's view model. */
export interface BlobsView {
  scan: BlobsButton;
  busy: "scanning" | "working" | null;
  /**
   * The last action's result or failure, with its log token; null before any. `fixed` is true for a refusal whose own
   * sentence already says what to do and where (Undo Move), so the screen adds no generic "run it again" line.
   */
  outcome: { text: string; ok: boolean; logRef: string | null; fixed?: boolean } | null;
  /** Undo Move for the last move: its button (armed after the first click), or null when no move is remembered. */
  undo: BlobsButton | null;
  result: null | {
    /** Unused blobs of the store in use: the count and size are said once, here. */
    unused: null | { say: Say; items: BlobsFile[]; more: number };
    /** Why Delete and Move are off for the unused blobs (a download may be running), or null. */
    blocked: Say | null;
    partial: Say | null;
    stores: BlobsStoreRow[];
    /** `sizeText` is null when the tool did not report a size: the row then names the model only (never "0 MB"). */
    models: { tag: string; sizeText: string | null; remove: BlobsButton }[];
    cut: boolean;
    /** The unused-blobs actions (for the store in use). */
    actions: BlobsButton[];
  };
  /**
   * The armed action, if any. The armed button itself sits in `actions`, a store row or a model row (its label is
   * SURE_KEY); `say` is the one sentence that goes with it (null when the button says it all) and `path` names the
   * store row that carries it (null: the sentence belongs under the part's own actions).
   */
  ask: null | { say: Say | null; path: string | null };
  /** After "Use this folder": the steps and the command to copy. */
  use: null | { folder: string; steps: string[]; command: string };
  level: StatusLevel;
  /**
   * True while the held scan was restored from an earlier session instead of made in this one. The card then says so
   * once (neutral), and Delete, Move, Remove, Ignore and Use look at the drives again before they ask anything.
   */
  restored: boolean;
  /**
   * What the "Disk space" row at the top of the tab says, taken only from the last scan held here (no run):
   * `unscanned` (no result yet or it was spent by a change), `some` (with the size said once; null when the tool
   * gave no sizes) or `none` (the scan found nothing unused). Never a warning: it carries no level.
   */
  summary: {
    state: "unscanned" | "some" | "none"; size: string | null;
    /**
     * How long ago the held scan ran (unit and count, so the page words it with its own plural strings), or null when
     * no scan is held. Computed here from the scan's recorded time and the injectable clock, never in the page.
     */
    age: { unit: "now" | "min" | "hour" | "day"; count: number } | null;
    /** True once the held scan is at least SCAN_OLD_DAYS old: the row then offers Scan Again. Neutral info, never a warning. */
    old: boolean;
  };
}

// ---- kept between clicks ---------------------------------------------------------------------------------------------

/** `permanent` and `reason` are fixed when a Delete is asked: the Recycle Bin could not take it, and why. */
type Ask = { what: "delete" | "move" | "ignore" | "use" | "undo"; path: string | null; dest: string | null; permanent?: boolean; reason?: string } | { what: "model"; tag: string };
/** The reasons the page has a sentence for (strings: engines.blobs.ask_delete_permanent.<reason>). */
const PERMANENT_REASONS = ["platform", "not_fixed", "disabled", "too_big", "unknown"];
interface Memory {
  phase: "idle" | "scanning" | "working";
  scan: BlobsScan | null;
  /** When the held scan arrived (ms since the epoch from the blobs clock); null whenever `scan` is null. */
  scannedAt: number | null;
  /** True while `scan` came from the saved copy of an earlier session and no scan of this session has replaced it. */
  restored: boolean;
  /** The Ollama model folder setting when the saved scan was made (null: not known then); only set when restored. */
  savedFolder: string | null;
  ask: Ask | null;
  outcome: { text: string; ok: boolean; logRef: string | null; fixed?: boolean } | null;
  use: { folder: string; steps: string[]; command: string } | null;
  /**
   * The last Move that can be sent back (the two folders the tool reported), or null. Held only here and replaced by
   * the next successful Move; the tool keeps the file list and checks that these two folders match its record.
   */
  undo: { source: string; dest: string } | null;
}

const KEY = "engines.blobs";
/**
 * A scan this many days old (or older) is "old": the Disk space row then offers Scan Again. The one place this
 * number lives; the row, the tests and the docs all read it from here.
 */
export const SCAN_OLD_DAYS = 7;
const MINUTE_MS = 60_000;
const HOUR_MS = 60 * MINUTE_MS;
const DAY_MS = 24 * HOUR_MS;

/**
 * The time source for scan ages. A holder (not a bare Date.now() call) so tests can set a fixed clock and cross the
 * threshold exactly; production keeps the real clock.
 */
const blobsClock = { now: (): number => Date.now() };
/** Replace the clock (tests only); call with no argument to restore the real one. */
export function setBlobsClock(now?: () => number): void {
  blobsClock.now = now || ((): number => Date.now());
}

/** Unit and count for an age in ms: under a minute is "now", then minutes, hours, days (rounded down, at least 1). */
function ageOf(ms: number): NonNullable<BlobsView["summary"]["age"]> {
  // A time in the future (a clock moved back) reads "now" instead of a negative age.
  if (ms < MINUTE_MS) { return { unit: "now", count: 0 }; }
  if (ms < HOUR_MS) { return { unit: "min", count: Math.floor(ms / MINUTE_MS) }; }
  if (ms < DAY_MS) { return { unit: "hour", count: Math.floor(ms / HOUR_MS) }; }
  return { unit: "day", count: Math.floor(ms / DAY_MS) };
}
/** The one label an armed button shows (wording lives in this one string key, never copied per button). */
export const SURE_KEY = "engines.blobs.sure";
/** The one-click key of the confirming button. */
const DO_KEY = "engines.blobs.do";
/** Most unused blobs listed; the rest are counted. */
const LIST_MAX = 8;

/** What a confirming click carries back (kept by the host, never typed by the screen). */
export interface BlobsPending { kind: "blobs"; ask: Ask }

/** The key under which the last scan is kept (TabContext.kept). */
const SAVED_KEY = "engines.blobs.lastScan";
/**
 * The layout of the saved record. Raise it whenever BlobsScan or the record changes shape: an older record is then
 * discarded instead of read with fields it does not have.
 */
export const SAVED_VERSION = 1;

/** True for a finite number (JSON round trips can hand back anything). */
const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/**
 * The saved scan, or null when nothing usable is saved. Anything unreadable (not an object, another version, a scan
 * missing the lists the card reads, a time that is not a number) is discarded silently: the card then shows the
 * ordinary "no scan yet" state, which is always correct, where a half-read result could show wrong sizes.
 */
function readSaved(ctx: TabContext): { scan: BlobsScan; scannedAt: number; folder: string | null } | null {
  let raw: unknown;
  try {
    raw = ctx.kept?.get(SAVED_KEY);
  } catch {
    // A store that throws is the same as an empty one.
    return null;
  }
  const r = raw && typeof raw === "object" ? raw as Record<string, unknown> : null;
  const scan = r?.scan && typeof r.scan === "object" ? r.scan as Partial<BlobsScan> : null;
  if (!r || r.version !== SAVED_VERSION || !scan || !isNum(r.scannedAt)
    || !Array.isArray(scan.orphans) || !Array.isArray(scan.stores) || !Array.isArray(scan.unused_models)
    || !isNum(scan.orphan_count) || !isNum(scan.orphan_bytes) || typeof scan.blocked !== "string") {
    return null;
  }
  return { scan: scan as BlobsScan, scannedAt: r.scannedAt, folder: typeof r.folder === "string" ? r.folder : null };
}

/**
 * Keep the held scan (or forget it when none is held). Called wherever the held scan changes, so the saved copy never
 * outlives a Delete, Move, Undo or Keep, and a new scan replaces it. A store that is missing or fails changes nothing:
 * the scan still works in memory.
 */
function persist(ctx: TabContext, m: Memory): void {
  try {
    ctx.kept?.set(SAVED_KEY, m.scan && m.scannedAt !== null
      ? { version: SAVED_VERSION, scan: m.scan, scannedAt: m.scannedAt, folder: currentOllamaFolder(ctx) } : undefined);
  } catch {
    // Saving is a convenience; a failure must never block a scan or a change.
  }
}

/** Drop the held scan and its saved copy (a change made it out of date, or it can no longer be trusted). */
function spend(ctx: TabContext, m: Memory): void {
  m.scan = null;
  m.scannedAt = null;
  m.restored = false;
  m.savedFolder = null;
  persist(ctx, m);
}

/** Folder paths compare without case or edge spaces (Windows paths), and "no folder" is the empty string. */
const folderKey = (f: string | null): string => (f || "").trim().toLowerCase();

function mem(ctx: TabContext): Memory {
  const held = ctx.memory[KEY] as Memory | undefined;
  if (held) {
    // A restored scan was made under one Ollama model folder setting. When the setting now says another folder, the
    // listed files belong to a folder Ollama no longer uses, so the result is dropped. The setting is read when its
    // check has loaded; until then (null) nothing is compared, and the re-scan before any change covers the gap.
    if (held.restored && held.scan) {
      const now = currentOllamaFolder(ctx);
      if (now !== null && held.savedFolder !== null && folderKey(now) !== folderKey(held.savedFolder)) {
        spend(ctx, held);
      }
    }
    return held;
  }
  const fresh: Memory = { phase: "idle", scan: null, scannedAt: null, restored: false, savedFolder: null, ask: null, outcome: null, use: null, undo: null };
  ctx.memory[KEY] = fresh;
  // First use in this session (a reloaded panel or a restart): take the saved scan back so the row and the card show
  // it with its real age instead of asking for a scan. Bad data was already discarded by readSaved.
  const saved = readSaved(ctx);
  if (saved) {
    fresh.scan = saved.scan;
    fresh.scannedAt = saved.scannedAt;
    fresh.restored = true;
    fresh.savedFolder = saved.folder;
    // Same folder rule as above, applied at once.
    return mem(ctx);
  }
  return fresh;
}

/** "9.2 GB" (MB under a gigabyte), the same wording the tool prints. */
export function sizeText(bytes: number | null | undefined): string {
  const n = Number(bytes || 0);
  return n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.round(n / 1e6)} MB`;
}

/** A string argument of a click, or null. */
function text(args: unknown, name: string): string | null {
  const v = args && typeof args === "object" ? (args as Record<string, unknown>)[name] : undefined;
  return typeof v === "string" && v.length > 0 && v.length <= 1024 ? v : null;
}

/** The scan's store row for a path (case-insensitive: Windows paths), or null: only listed stores can be acted on. */
function storeOf(scan: BlobsScan | null, path: string | null): ScanStore | null {
  return scan && path ? scan.stores.find((s) => s.path.toLowerCase() === path.toLowerCase()) || null : null;
}

// ---- the view --------------------------------------------------------------------------------------------------------

/** The part's view model from what the controller remembers (pure: no run, no file). */
export function blobsView(ctx: TabContext): BlobsView {
  const m = mem(ctx);
  const scanBtn: BlobsButton = { op: "blobsScan", label: "engines.blobs.scan" };
  // Undo Move is part of the card whether or not a scan is held: a Move drops the scan (its list is out of date), but
  // the move can still be sent back, so the button and its confirming state cannot depend on the scan.
  const undo = undoButton(ctx, m);
  const base = { scan: scanBtn, busy: m.phase === "idle" ? null : m.phase, outcome: m.outcome, use: m.use, undo, restored: m.restored };
  if (!m.scan) {
    return { ...base, summary: { state: "unscanned" as const, size: null, age: null, old: false }, result: null,
      ask: m.ask?.what === "undo" && m.undo ? { say: null, path: null } : null, level: m.outcome && !m.outcome.ok ? "attention" : "ok" };
  }
  const scan = m.scan;
  const usable = !scan.blocked && scan.orphan_count > 0;
  const actions: BlobsButton[] = usable ? [
    { op: "blobsAsk", args: { kind: "delete" }, label: "engines.blobs.delete" },
    { op: "blobsAsk", args: { kind: "move" }, label: "engines.blobs.move" },
    { op: "blobsKeep", label: "engines.blobs.keep" },
  ] : scan.orphan_count > 0 ? [{ op: "blobsKeep", label: "engines.blobs.keep" }] : [];
  const ask = validAsk(m, scan);
  // The token is made only for an ask that changes files (Delete, Move, Remove), once per view.
  const armedToken = ask && (ask.what === "delete" || ask.what === "move" || ask.what === "model") && ctx.oneClick
    ? ctx.oneClick(DO_KEY, { kind: "blobs", ask } as BlobsPending) : null;
  /** The button as shown: the clicked one becomes the in-place confirmation, every other stays as it was. */
  const arm = (b: BlobsButton): BlobsButton => {
    if (!ask || !isTarget(b, ask)) {
      return b;
    }
    // Ignore and Use run through their own ops (nothing is deleted); the rest go through the token.
    if (ask.what === "ignore" || ask.what === "use") {
      return { op: ask.what === "ignore" ? "blobsIgnore" : "blobsUse", args: { path: ask.path }, label: SURE_KEY, armed: true };
    }
    // A host that issues no one-click token cannot run the confirmed click (blobsDo without a token only refreshes,
    // silently), so the button is not armed: it keeps its own label rather than promising an action that never runs.
    return armedToken ? { op: "blobsDo", label: SURE_KEY, token: armedToken, armed: true } : b;
  };
  const stores = scan.stores.map((s): BlobsStoreRow => ({
    path: s.path, where: s.where || { kind: "none", name: "" }, created: s.created || null, updated: s.updated || null,
    sizeText: sizeText(s.bytes), count: s.blob_count, active: s.active, program: s.holds_program,
    chosen: !!scan.configured_folder && scan.configured_folder.toLowerCase() === s.path.toLowerCase(),
    note: ask && ask.what !== "model" && ask.path && ask.path.toLowerCase() === s.path.toLowerCase() ? askNote(ask, scan) : null,
    // The store in use has no whole-folder actions (its unused blobs have their own, above); a project folder has none.
    actions: (s.active || s.in_project ? [] : [
      { op: "blobsAsk", args: { kind: "move", path: s.path }, label: "engines.blobs.store_move" },
      { op: "blobsAsk", args: { kind: "delete", path: s.path }, label: "engines.blobs.store_delete" },
      { op: "blobsAsk", args: { kind: "ignore", path: s.path }, label: "engines.blobs.ignore" },
      { op: "blobsAsk", args: { kind: "use", path: s.path }, label: "engines.blobs.use" },
    ]).map(arm),
  }));
  // One warning marker for the whole part: an unfinished download or an unreadable manifest, or a failed action.
  const level: StatusLevel = scan.blocked || (m.outcome && !m.outcome.ok) ? "attention" : "ok";
  // The row's size is the unused blobs plus the unused models whose size the tool reported; a model with no size adds
  // nothing (it is never counted as 0). When nothing is unused at all the row says so instead of printing a size.
  const modelBytes = scan.unused_models.reduce((sum, u) => sum + (typeof u.bytes === "number" ? u.bytes : 0), 0);
  const reclaim = scan.orphan_bytes + modelBytes;
  // The age comes from the time recorded when this scan arrived; "old" is the age reaching the one threshold constant.
  const scanAge = m.scannedAt === null ? 0 : Math.max(0, blobsClock.now() - m.scannedAt);
  const age = m.scannedAt === null ? null : ageOf(scanAge);
  const old = m.scannedAt !== null && scanAge >= SCAN_OLD_DAYS * DAY_MS;
  const summary: BlobsView["summary"] = scan.orphan_count === 0 && scan.unused_models.length === 0 ? { state: "none", size: null, age, old }
    : { state: "some", size: reclaim > 0 ? sizeText(reclaim) : null, age, old };
  return {
    ...base, level, summary,
    ask: ask ? { say: askNote(ask, scan), path: ask.what === "model" ? null : ask.path } : null,
    result: {
      unused: scan.orphan_count > 0 ? {
        say: { key: "engines.blobs.unused", params: { count: scan.orphan_count, size: sizeText(scan.orphan_bytes) } },
        // Largest first (the tool sorts too; sorting again keeps the preview right for any source of the scan).
        items: [...scan.orphans].sort((a, b) => b.bytes - a.bytes).slice(0, LIST_MAX).map((o): BlobsFile => ({
          name: o.name.replace(/^sha256-/, "").slice(0, 12), sizeText: sizeText(o.bytes), days: o.age_days,
          modified: o.modified || null, model: o.model || null, modelDate: o.model_date || null, lastUsed: o.last_used || null })),
        more: Math.max(0, scan.orphans.length - LIST_MAX),
      } : null,
      blocked: scan.blocked ? { key: `engines.blobs.blocked.${scan.blocked}` } : null,
      partial: scan.partial_count ? { key: "engines.blobs.partial", params: { count: scan.partial_count } } : null,
      stores, actions: actions.map(arm),
      // An unknown size is carried as null: sizeText(null) would print "0 MB", which reads as a real, empty model.
      models: scan.unused_models.map((u) => ({ tag: u.tag, sizeText: typeof u.bytes === "number" ? sizeText(u.bytes) : null,
        remove: arm({ op: "blobsAsk", args: { kind: "model", tag: u.tag }, label: "engines.blobs.remove_model", params: { tag: u.tag } }) })),
      cut: scan.search_cut,
    },
  };
}

/** True when button *b* is the one that armed *ask* (same action on the same target). */
function isTarget(b: BlobsButton, ask: Ask): boolean {
  if (b.op !== "blobsAsk") {
    return false;
  }
  const a = (b.args || {}) as Record<string, unknown>;
  if (ask.what === "model") {
    return a.kind === "model" && a.tag === ask.tag;
  }
  // A missing path is the part's own (unused blobs) action; paths compare case-insensitively like storeOf.
  const same = (a.path ? String(a.path).toLowerCase() : null) === (ask.path ? ask.path.toLowerCase() : null);
  return a.kind === ask.what && same;
}

/**
 * The Undo Move button: its own label while idle, the confirm label (with the one-click token) once clicked, and null
 * when no move is remembered. The token is made here, once per view, only for an armed Undo.
 */
function undoButton(ctx: TabContext, m: Memory): BlobsButton | null {
  if (!m.undo) {
    return null;
  }
  const armed = m.ask?.what === "undo";
  const token = armed && ctx.oneClick ? ctx.oneClick(DO_KEY, { kind: "blobs", ask: m.ask } as BlobsPending) : null;
  // A host that issues no token cannot run the second click, so the button stays unarmed rather than promise it.
  return token ? { op: "blobsDo", label: SURE_KEY, token, armed: true }
    : { op: "blobsAsk", args: { kind: "undo" }, label: "engines.blobs.undo" };
}

/** The remembered ask when it still applies to this scan (the store or model is still listed), else null. */
function validAsk(m: Memory, scan: BlobsScan): Ask | null {
  const ask = m.ask;
  if (!ask) {
    return null;
  }
  // Undo applies only while a move is remembered; it names no store, so the scan does not matter.
  if (ask.what === "undo") {
    return m.undo ? ask : null;
  }
  if (ask.what === "model") {
    return scan.unused_models.some((u) => u.tag === ask.tag) ? ask : null;
  }
  return ask.path && !storeOf(scan, ask.path) ? null : ask;
}

/**
 * The one sentence that goes with an armed button, or null when the button says it all. Only what the button
 * cannot say: that Delete would be permanent and why, and where Move sends the files.
 */
function askNote(ask: Ask, scan: BlobsScan): Say | null {
  if (ask.what === "model" || ask.what === "ignore" || ask.what === "use" || ask.what === "undo") {
    return null;
  }
  const size = sizeText(ask.path ? storeOf(scan, ask.path)?.bytes : scan.orphan_bytes);
  if (ask.what === "delete") {
    const reason = PERMANENT_REASONS.includes(ask.reason || "") ? ask.reason : "unknown";
    return ask.permanent ? { key: `engines.blobs.ask_delete_permanent.${reason}`, params: { size } } : null;
  }
  return { key: "engines.blobs.ask_move", params: { size, folder: ask.dest || "" } };
}

// ---- the clicks ------------------------------------------------------------------------------------------------------

/** The command line of a confirmed ask. */
function argsFor(ask: Ask): string[] {
  if (ask.what === "model") {
    return ["engines", "remove", ask.tag, "--format", "json"];
  }
  const tail = ask.path ? ["--store", ask.path] : [];
  // Without --permanent the tool sends the files to the Recycle Bin or refuses; the flag is added only when the
  // question said Delete would be permanent and the person confirmed that.
  return ask.what === "delete" ? ["engines", "blobs", "--delete", ...(ask.permanent ? ["--permanent"] : []), ...tail, "--format", "json"]
    : ["engines", "blobs", "--move", ask.dest || "", ...tail, "--format", "json"];
}

/** Record a finished run's result in the part: its own sentence, or the failure with its log. */
function settle(ctx: TabContext, m: Memory, outcome: Awaited<ReturnType<TabContext["run"]>>): void {
  const doc = outcome.json as { summary?: unknown } | null;
  const said = typeof doc?.summary === "string" && doc.summary ? doc.summary : outcome.summary;
  m.outcome = { text: said, ok: outcome.ok, logRef: outcome.log ? ctx.ref(outcome.log) : null };
}

/**
 * True when two asks name the same action on the same target (what, store, model tag, permanence). The move folder is
 * not compared: the run always uses the folder held with the open question (the one the person was shown), never the
 * one a token carries, so a token cannot redirect a move.
 */
function sameAsk(a: Ask, b: Ask): boolean {
  if (a.what === "model" || b.what === "model") {
    return a.what === "model" && b.what === "model" && a.tag === b.tag;
  }
  return a.what === b.what && (a.path || null) === (b.path || null) && !!a.permanent === !!b.permanent;
}

/** Run the change the confirming click named. Called from the controller's confirm() with ctx.clicked true. */
export async function runBlobsPending(p: BlobsPending, ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  // Fix: the token of an earlier view stayed redeemable after the question moved on (another button clicked, Cancel,
  // Escape) and ran the old action. It now runs only while the ask on screen is the very one the token carries, and
  // never while another run is working, so a stale token only redraws.
  if (m.phase !== "idle" || !m.ask || !sameAsk(m.ask, p.ask)) {
    ctx.refresh();
    return;
  }
  const ask = m.ask;
  // A restored scan never changes files: its list may be out of date. No question is armed on it (blobsAsk scans
  // again first), so this only stops a token that somehow survived; it redraws and runs nothing.
  if (m.restored && ask.what !== "undo") {
    ctx.refresh();
    return;
  }
  // Ignore and Use never travel through a token (they delete nothing); only Delete, Move, Remove and Undo do.
  if (ask.what === "ignore" || ask.what === "use") {
    ctx.refresh();
    return;
  }
  if (ask.what === "undo") {
    await runUndo(m, ctx);
    return;
  }
  // Only something this scan listed can run: a model the scan named, or a store it found.
  if (ask.what === "model" ? !m.scan?.unused_models.some((u) => u.tag === ask.tag) : !!ask.path && !storeOf(m.scan, ask.path)) {
    ctx.refresh();
    return;
  }
  const t = ctx.t;
  m.ask = null;
  m.phase = "working";
  m.outcome = null;
  ctx.refresh();
  const label = ask.what === "model" ? t("Removing {version} from this PC", { version: ask.tag })
    : ask.what === "delete" ? t("Deleting unused Ollama files") : t("Moving unused Ollama files");
  const outcome = await ctx.run({ label, script: "translate", args: argsFor(ask), ownerGo: ask.what === "model", log: "always", resultInTab: true });
  m.phase = "idle";
  settle(ctx, m, outcome);
  if (outcome.ok && ask.what === "move") {
    // A finished Move replaces the remembered one: only the last move can be sent back. A Move that moved nothing
    // reports no folders, and the older record then stays.
    const moved = (outcome.json as { undo?: { source?: unknown; dest?: unknown } } | null)?.undo;
    if (moved && typeof moved.source === "string" && typeof moved.dest === "string") {
      m.undo = { source: moved.source, dest: moved.dest };
    }
  }
  if (outcome.ok) {
    // What was listed is out of date after a change: the list goes, the verdict stays, and a scan shows what is left.
    if (ask.what === "model" && m.scan) {
      m.scan = { ...m.scan, unused_models: m.scan.unused_models.filter((u) => u.tag !== ask.tag) };
      // The saved copy follows, so a reload does not list the model that was just removed.
      persist(ctx, m);
    } else {
      // Delete or Move finished: the saved copy goes with the held one (it lists files that no longer exist).
      spend(ctx, m);
    }
    ctx.requestCheck("engines", "unused files");
  }
  ctx.refresh();
}

/**
 * Send the remembered move back (the confirmed second click of Undo Move). The tool refuses with a sentence that names
 * its fix when the original place is taken, the files are gone from the destination, or Ollama is running and uses a
 * folder; a refusal leaves the button in place so it can be clicked again once that is done.
 */
async function runUndo(m: Memory, ctx: TabContext): Promise<void> {
  const undo = m.undo;
  // Runs only while Undo Move is the question on screen and nothing else is working, so a token from an earlier view
  // (after Escape, another button or a finished run) only redraws.
  if (!undo || m.ask?.what !== "undo" || m.phase !== "idle") {
    ctx.refresh();
    return;
  }
  m.ask = null;
  m.phase = "working";
  m.outcome = null;
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Undoing the move of Ollama files"), script: "translate",
    args: ["engines", "blobs", "--undo-move", undo.source, undo.dest, "--format", "json"], log: "always", resultInTab: true });
  m.phase = "idle";
  settle(ctx, m, outcome);
  if (outcome.ok) {
    // The files are back: nothing is left to undo, and the list is out of date (a scan shows what is where now).
    m.undo = null;
    spend(ctx, m);
    ctx.requestCheck("engines", "unused files");
  } else {
    // The refusal's own sentence says what to do and where; the generic "run it again" line would only repeat it.
    // (settle() just replaced the outcome, so it is re-read through the type rather than the earlier null.)
    (m.outcome as Memory["outcome"])!.fixed = true;
    // No record of this move exists any more (a newer move replaced it, or the file is gone): the button could only
    // answer the same sentence again, so it goes. Other refusals stay retryable after the fix they name.
    // A record of an unknown version or with nesting folders is removed by the tool too (it can never apply).
    const refusal = (outcome.json as { code?: unknown } | null)?.code;
    if (refusal === "undo_none" || refusal === "undo_record_stale") {
      m.undo = null;
    }
  }
  ctx.refresh();
}

/** Handle one op of this part; true when the op was this part's (the caller returns). */
export async function handleBlobsOp(op: string, args: unknown, ctx: TabContext): Promise<boolean> {
  if (!["blobsScan", "blobsAsk", "blobsCancel", "blobsKeep", "blobsIgnore", "blobsUse", "blobsDo"].includes(op)) {
    return false;
  }
  const m = mem(ctx);
  const t = ctx.t;
  if (op === "blobsScan") {
    // Fix: a scan started while a Delete or Move was running reset the ask, wiped the outcome and then replaced the
    // list the change was working on. A scan (or a second scan) while any run is in progress only redraws.
    if (m.phase !== "idle") {
      ctx.refresh();
      return true;
    }
    m.phase = "scanning";
    m.outcome = null;
    m.use = null;
    m.ask = null;
    ctx.refresh();
    const outcome = await ctx.run({ label: t("Scanning for unused Ollama files"), script: "translate",
      args: ["engines", "blobs", "--scan", "--format", "json"], log: "onFailure", resultInTab: true });
    m.phase = "idle";
    const doc = outcome.json as BlobsScan | null;
    if (outcome.ok && doc && Array.isArray(doc.orphans) && Array.isArray(doc.stores)) {
      m.scan = doc;
      // Recorded when the result arrives so the Disk space row can say how old it is.
      m.scannedAt = blobsClock.now();
      // A scan of this session is trusted again, and it replaces the saved copy of the earlier one.
      m.restored = false;
      m.savedFolder = null;
      persist(ctx, m);
      m.outcome = null;
    } else {
      m.outcome = { text: outcome.summary, ok: false, logRef: outcome.log ? ctx.ref(outcome.log) : null };
    }
    ctx.refresh();
    return true;
  }
  if (op === "blobsCancel") {
    m.ask = null;
    ctx.refresh();
    return true;
  }
  if (op === "blobsKeep") {
    // Keep: nothing changes; the list goes (and its saved copy) and the part says so.
    spend(ctx, m);
    m.ask = null;
    m.outcome = { text: t("Nothing was changed."), ok: true, logRef: null };
    ctx.refresh();
    return true;
  }
  if (op === "blobsAsk") {
    const kind = text(args, "kind");
    const path = text(args, "path");
    // Fix: a question opened while a scan or change was running was kept, then ran against the list the change had
    // just replaced. While a run is in progress the click only redraws (the buttons show the busy state).
    if (m.phase !== "idle") {
      ctx.refresh();
      return true;
    }
    // A new click replaces any open question, so a refused one never leaves an older question standing.
    m.ask = null;
    // Safety re-validation: a scan restored from an earlier session may list files or folders that are gone or
    // changed. The tool cannot be asked "do these still exist" without a scan (no such command), so the first
    // Delete, Move, Remove, Ignore or Use click runs the ordinary read-only scan instead of arming anything. The
    // fresh result replaces the restored one, and the next click asks as usual. Undo names no scanned path.
    if (m.restored && kind !== "undo") {
      return handleBlobsOp("blobsScan", null, ctx);
    }
    if (kind === "undo") {
      // Arms Undo Move (its second click redeems the token); only while a move is remembered.
      m.ask = m.undo ? { what: "undo", path: null, dest: null } : null;
    } else if (kind === "model") {
      const tag = text(args, "tag");
      m.ask = tag && m.scan?.unused_models.some((u) => u.tag === tag) ? { what: "model", tag } : null;
    } else if ((kind === "ignore" || kind === "use") && path && storeOf(m.scan, path)) {
      // Arms the row's own button; the second click (blobsIgnore / blobsUse) does the work.
      m.ask = { what: kind, path, dest: null };
    } else if ((kind === "delete" || kind === "move") && m.scan && (!path || storeOf(m.scan, path))) {
      if (kind === "move") {
        // The folder is chosen in VS Code's own picker, opened by this click; cancelling asks nothing.
        const dest = ctx.pickFile ? await ctx.pickFile({ title: t("Choose the folder to move the files to"), action: t("Move Here"), folders: true }) : null;
        if (dest && !nodePath.isAbsolute(dest)) {
          // Fix: a destination that is not a full path (a relative name) would be resolved against whatever folder the
          // tool runs in and move the files somewhere unseen. It is refused here with a sentence that names the fix.
          m.outcome = { text: t("The folder to move to must be a full path. Choose the folder again."), ok: false, logRef: null };
          m.ask = null;
        } else {
          m.ask = dest ? { what: "move", path, dest } : null;
        }
      } else {
        // Decided now from the scan: the Recycle Bin when the tool said it has room, else permanent with the reason.
        const plan = path ? storeOf(m.scan, path)?.trash : m.scan.trash;
        const permanent = plan?.mode !== "trash";
        m.ask = { what: "delete", path, dest: null, permanent, reason: permanent ? plan?.reason || "unknown" : "" };
      }
    }
    ctx.refresh();
    return true;
  }
  if (op === "blobsIgnore") {
    const path = text(args, "path");
    // Runs only as the second click of an armed Ignore on this very folder; a stray op does nothing.
    const armed = m.ask?.what === "ignore" && m.ask.path === path;
    m.ask = null;
    if (armed && storeOf(m.scan, path) && path) {
      const outcome = await ctx.run({ label: t("Hiding a folder from the list"), script: "translate",
        args: ["engines", "blobs", "--ignore", path, "--format", "json"], log: "onFailure", resultInTab: true });
      if (outcome.ok && m.scan) {
        m.scan = { ...m.scan, stores: m.scan.stores.filter((s) => s.path.toLowerCase() !== path.toLowerCase()) };
        persist(ctx, m);
      }
      // No silent action: on success the row vanishes and on failure the part shows the error, so both say the result.
      settle(ctx, m, outcome);
    }
    ctx.refresh();
    return true;
  }
  if (op === "blobsUse") {
    const path = text(args, "path");
    // Same rule as Ignore: only the second click of an armed Use on this folder runs.
    const armed = m.ask?.what === "use" && m.ask.path === path;
    m.ask = null;
    if (armed && storeOf(m.scan, path) && path) {
      const outcome = await ctx.run({ label: t("Recording the Ollama model folder"), script: "translate",
        args: ["engines", "blobs", "--use", path, "--format", "json"], log: "onFailure", resultInTab: true });
      const doc = outcome.json as { folder?: string; steps?: string[]; command?: string } | null;
      if (outcome.ok && doc?.folder && Array.isArray(doc.steps) && doc.command && m.scan) {
        m.use = { folder: doc.folder, steps: doc.steps, command: doc.command };
        m.scan = { ...m.scan, configured_folder: doc.folder };
        // The saved copy records the folder the scan now belongs to, so it is not dropped as "folder changed".
        persist(ctx, m);
        // Setup > Settings "Ollama model folder" (B61) reads the same saved value, so it is re-read now and
        // both places show the one folder instead of a stale copy.
        ctx.requestCheck("settings", "Ollama model folder recorded");
      } else {
        settle(ctx, m, outcome);
      }
    }
    ctx.refresh();
    return true;
  }
  // blobsDo without a click token: nothing runs. A change that deletes or moves files is redeemed only from the
  // confirming button's one-click token (a real click, handled by confirm()); a host that issues no token gets
  // a refresh and the question stays open, so a stray op message can never change files.
  ctx.refresh();
  return true;
}

/** True when pending data from a confirm click is this part's. */
export function isBlobsPending(p: unknown): p is BlobsPending {
  return !!p && typeof p === "object" && (p as { kind?: unknown }).kind === "blobs" && typeof (p as BlobsPending).ask === "object";
}
