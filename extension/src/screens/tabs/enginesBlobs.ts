/*
 * Setup > Engine, unused Ollama files (owner request): one card part under the models list.
 *
 *   - One click scans (read only): `engines blobs --scan` lists every Ollama store on the fixed drives, the
 *     unused blobs of the store Ollama uses, and the installed models that nothing uses.
 *   - Per store: the folder size and its actions. The store in use offers Delete, Move and Keep for its unused
 *     blobs only; any other store offers Move, Delete, Ignore and "Use this folder for Ollama" for its model
 *     folders. Installed models nothing uses go through the existing remove command, never by file.
 *   - Ignore and Use run on their first click (plan 9.8, undo not confirm): they change only the tool's own record,
 *     and the card offers Undo (show the folder again; put back the folder chosen before).
 *   - Every other change button confirms IN PLACE: the first click turns that same button into the confirm label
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

import { ollamaBlocked, ollamaUpSince } from "../ollamaStart";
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

/**
 * One model inside a store, from its own manifests (hf.co models included). `only_here` is true for a model in use that
 * no other listed folder holds: the one case the row warns about. An older tool sends no models; the row then offers
 * the whole-folder actions only.
 */
interface ScanModel { tag: string; bytes: number | null; error?: boolean; only_here?: boolean }

/** One store from `engines blobs --scan --format json`. */
interface ScanStore { leftovers?: { count: number; bytes: number };
  /** Listed only because a failed run's recorded files are still there (no store left); an older tool sends none. */
  leftovers_only?: boolean; path: string; drive: string; where?: Where; created?: string | null; updated?: string | null; bytes: number; blob_count: number; active: boolean; holds_program: boolean; in_project: boolean; trash?: TrashPlan; models?: ScanModel[] }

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
  /** Half-written copies of a canceled move (an older tool sends none). */
  unfinished?: { count: number; bytes: number };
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

/** One model of a store row: a native checkbox (`toggle` is its op), its name and size, and whether it is in use only here. */
export interface BlobsModelRow {
  tag: string;
  /** Null when the tool reported no size (never "0 MB"). */
  sizeText: string | null;
  checked: boolean;
  onlyHere: boolean;
  toggle: BlobsButton;
}

/**
 * The verdict of the last model delete or move on this row, drawn in the row itself (never a top banner). A failure
 * carries its own buttons (Try Again, Close <program> and Try Again, Replace and Move) or, when no button can clear
 * it, `say`: one sentence that says what to do.
 */
export interface BlobsRowOutcome { text: string; ok: boolean; logRef: string | null; actions: BlobsButton[]; say: Say | null;
  /** What an action costs (a forced close loses unsaved work; deleting for good cannot be undone), or null. */
  caution: Say | null }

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
  /** The models it holds, each with its checkbox (the store in use lists them without checkboxes). */
  models: BlobsModelRow[];
  /** A model list of this folder cannot be read: no picking, Move and Delete act on the whole folder. */
  unreadable: boolean;
  /** What a failed run left in this folder (while the row shows no verdict of its own), with the button for it. */
  leftover: null | { say: Say; remove: BlobsButton };
  /** The "All models" checkbox (null for the store in use or a folder with no models). */
  pickAll: BlobsButton | null;
  allChecked: boolean;
  /** Where Move sends the checked models: the listed folders (the one Ollama uses first and chosen by default). */
  dests: { path: string; selected: boolean }[];
  /** Attention only when a checked model is in use and found in no other folder; its fix is in the sentence. */
  warn: Say | null;
  outcome: BlobsRowOutcome | null;
  /**
   * Open Folder: shows this folder in the system file manager (File Explorer). Every row has it, the store in use
   * included, because finding a folder never changes it. Null when the host cannot open folders (tests, older hosts).
   */
  open: BlobsButton | null;
}

/** The part's view model. */
export interface BlobsView {
  scan: BlobsButton;
  busy: "scanning" | "working" | null;
  /**
   * The last action's result or failure, with its log token; null before any. `fixed` is true for a refusal whose own
   * sentence already says what to do and where (Undo Move), so the screen adds no generic "run it again" line.
   */
  outcome: { text: string; ok: boolean; logRef: string | null; fixed?: boolean; blockedAt?: string } | null;
  /** Undo Move for the last move: its button (armed after the first click), or null when no move is remembered. */
  undo: BlobsButton | null;
  /** Undo of the last Ignore or Use (one click), or null when neither is remembered. */
  undoSetting: BlobsButton | null;
  result: null | {
    /** Unused blobs of the store in use: the count and size are said once, here. */
    unused: null | { say: Say; items: BlobsFile[]; more: number };
    /** Why Delete and Move are off for the unused blobs (a download may be running), or null. */
    blocked: Say | null;
    partial: Say | null;
    /** Half copies of a canceled move: what they are and the button that removes them; null when there are none. */
    unfinished: null | { say: Say; remove: BlobsButton };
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

/**
 * Delete or move the checked models of one folder. `leftovers` removes only files no model there names (the retry of
 * a partly failed run, when the models are already gone); `replace` overwrites a different manifest at the
 * destination; `closePids` closes the programs the last failure named before running again.
 */
type ModelsAsk = { what: "models"; act: "delete" | "move"; path: string; tags: string[]; dest: string | null;
  permanent?: boolean; reason?: string; replace?: boolean; closePids?: number[]; forcePids?: number[]; leftovers?: boolean };
/** `permanent` and `reason` are fixed when a Delete is asked: the Recycle Bin could not take it, and why. */
type Ask = { what: "delete" | "move" | "ignore" | "use" | "undo" | "copies"; path: string | null; dest: string | null; permanent?: boolean; reason?: string } | { what: "model"; tag: string } | ModelsAsk;

/** A row's failure as held between clicks: the sentence, and the exact runs its buttons may start (`offers`). */
interface RowOutcome { text: string; ok: boolean; logRef: string | null; offers: Offer[]; say: Say | null; caution: Say | null;
  /** The failed run left recorded files: the row's next Delete or Move removes them too. */
  recorded?: boolean;
  /** The offer waiting for its second click (only offers that need one), or null. */
  armed?: number | null }
/** One button of a row's failure. `confirm`: a change not confirmed before (force close, delete for good) arms first. */
interface Offer { ask: ModelsAsk; label: string; params?: Record<string, string | number>; confirm?: boolean }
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
  outcome: { text: string; ok: boolean; logRef: string | null; fixed?: boolean; blockedAt?: string } | null;
  use: { folder: string; steps: string[]; command: string } | null;
  /**
   * The last Move that can be sent back (the two folders the tool reported), or null. Held only here and replaced by
   * the next successful Move; the tool keeps the file list and checks that these two folders match its record.
   */
  undo: { source: string; dest: string } | null;
  /**
   * The last Ignore (the row as it was listed, put back by Undo) or Use (the folder it recorded and the one recorded
   * before, null for none), or null. Both run on one click (plan 9.8), so the card offers their Undo until it is used
   * or replaced by the next Ignore or Use.
   */
  undoSetting: { what: "ignore"; store: ScanStore } | { what: "use"; folder: string; previous: string | null } | null;
  /** Checked model names per folder (folderKey). Nothing is checked until the person checks it. */
  picked: Record<string, string[]>;
  /** The Move destination chosen per folder (folderKey); absent means the folder Ollama uses. */
  dests: Record<string, string>;
  /** The last model delete or move failure per folder (folderKey), shown in that folder's row. */
  rows: Record<string, RowOutcome>;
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

/**
 * What a confirming click carries back (kept by the host, never typed by the screen). `offer` marks a button of a
 * row's failure (Try Again and its kin): it runs only while that very offer is still held for the row.
 */
export interface BlobsPending { kind: "blobs"; ask: Ask; offer?: boolean }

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
    // Memory made before the model checkboxes existed (tests build it by hand) gets the empty maps it needs.
    held.picked = held.picked || {};
    held.dests = held.dests || {};
    held.rows = held.rows || {};
    held.undoSetting = held.undoSetting ?? null;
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
  const fresh: Memory = { phase: "idle", scan: null, scannedAt: null, restored: false, savedFolder: null, ask: null, outcome: null, use: null, undo: null,
    undoSetting: null, picked: {}, dests: {}, rows: {} };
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
  // Undo of the last Ignore or Use: one plain click (it changes only the tool's own record, nothing on disk).
  const undoSetting: BlobsButton | null = m.undoSetting ? { op: "blobsUndoSetting", label: "engines.blobs.undo_setting" } : null;
  const base = { scan: scanBtn, busy: m.phase === "idle" ? null : m.phase, outcome: shownOutcome(ctx, m.outcome), use: m.use, undo, undoSetting,
    restored: m.restored };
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
  const armedToken = ask && (ask.what === "delete" || ask.what === "move" || ask.what === "model" || ask.what === "models" || ask.what === "copies") && ctx.oneClick
    ? ctx.oneClick(DO_KEY, { kind: "blobs", ask } as BlobsPending) : null;
  /** The button as shown: the clicked one becomes the in-place confirmation, every other stays as it was. */
  const arm = (b: BlobsButton): BlobsButton => {
    if (!ask || !isTarget(b, ask)) {
      return b;
    }
    // Ignore and Use never arm (they run on their first click, with Undo); the rest go through the token.
    // A host that issues no one-click token cannot run the confirmed click (blobsDo without a token only refreshes,
    // silently), so the button is not armed: it keeps its own label rather than promising an action that never runs.
    return armedToken ? { op: "blobsDo", label: SURE_KEY, token: armedToken, armed: true } : b;
  };
  const stores = scan.stores.map((s): BlobsStoreRow => storeRow(ctx, m, scan, s, ask, arm));
  // One warning marker for the whole part: an unfinished download or an unreadable manifest, a failed action, or a
  // row that needs attention (a failed model change, or a checked model in use that is only in that folder). Each of
  // those carries its fix in its own row; the part shows the one marker.
  const rowAttention = stores.some((r) => !!r.warn || (!!r.outcome && !r.outcome.ok));
  const level: StatusLevel = scan.blocked || (m.outcome && !m.outcome.ok) || rowAttention ? "attention" : "ok";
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
    // An armed row offer is an open question too, so Escape or a click elsewhere puts its label back.
    ask: ask ? { say: askNote(ask, scan), path: ask.what === "model" ? null : ask.path }
      : Object.values(m.rows).some((r) => typeof r.armed === "number") ? { say: null, path: null } : null,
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
      unfinished: scan.unfinished && scan.unfinished.count > 0 ? {
        say: { key: "engines.blobs.unfinished", params: { count: scan.unfinished.count, size: sizeText(scan.unfinished.bytes) } },
        remove: arm({ op: "blobsAsk", args: { kind: "copies" }, label: "engines.blobs.remove_copies" }) } : null,
      stores, actions: actions.map(arm),
      // An unknown size is carried as null: sizeText(null) would print "0 MB", which reads as a real, empty model.
      models: scan.unused_models.map((u) => ({ tag: u.tag, sizeText: typeof u.bytes === "number" ? sizeText(u.bytes) : null,
        remove: arm({ op: "blobsAsk", args: { kind: "model", tag: u.tag }, label: "engines.blobs.remove_model", params: { tag: u.tag } }) })),
      cut: scan.search_cut,
    },
  };
}

/** The models of a listed store, as the scan sent them (an older tool sends none). */
function modelsOf(s: ScanStore | null): ScanModel[] {
  return s && Array.isArray(s.models) ? s.models : [];
}

/** The checked model names of folder *path* that the scan still lists (a stale name is dropped, never sent). */
function pickedOf(m: Memory, s: ScanStore): string[] {
  const listed = new Set(modelsOf(s).map((x) => x.tag));
  return (m.picked[folderKey(s.path)] || []).filter((tag) => listed.has(tag));
}

/** Where Move sends a folder's checked models: the remembered choice while still listed, else the folder Ollama uses. */
function destOf(m: Memory, scan: BlobsScan, s: ScanStore): string | null {
  const chosen = m.dests[folderKey(s.path)];
  const active = scan.stores.find((x) => x.active)?.path || null;
  // A folder picked with "Other folder…" is kept as chosen; a listed one must still be listed and not this folder.
  if (chosen && folderKey(chosen) !== folderKey(s.path)) {
    return chosen;
  }
  return active && folderKey(active) !== folderKey(s.path) ? active : null;
}

/** The view of one store row: facts, its models with checkboxes, its buttons, and its own warning or verdict. */
function storeRow(ctx: TabContext, m: Memory, scan: BlobsScan, s: ScanStore, ask: Ask | null,
  arm: (b: BlobsButton) => BlobsButton): BlobsStoreRow {
  const models = modelsOf(s);
  const picked = new Set(pickedOf(m, s));
  // The store in use and a project folder take no model changes: their models are listed as plain information.
  const changeable = !s.active && !s.in_project;
  // One unreadable manifest makes the tool refuse every per-model change (shared files cannot be told apart).
  const unreadable = changeable && models.some((x) => x.error);
  const count = picked.size;
  const dest = destOf(m, scan, s);
  const whole = [
    { op: "blobsAsk", args: { kind: "move", path: s.path }, label: "engines.blobs.store_move" },
    { op: "blobsAsk", args: { kind: "delete", path: s.path }, label: "engines.blobs.store_delete" },
  ];
  // With models listed, Delete and Move act on the checked ones (All models is the whole-folder case) and appear only
  // once something is checked; a folder whose models are not known keeps the whole-folder Move and Delete.
  // Fix: a folder with one damaged manifest offered only per-model buttons, which the tool always refuses, so it could
  // no longer be deleted or moved at all. It gets the whole-folder Move and Delete.
  // A folder listed only for a failed run's files holds no store: whole-folder Move and Delete would be refused, so
  // its one change is Remove Leftover Files (drawn below with its sentence).
  const modelActions: BlobsButton[] = s.leftovers_only ? [] : models.length === 0 || unreadable ? whole : count === 0 ? [] : [
    { op: "blobsAsk", args: { kind: "models", act: "delete", path: s.path },
      label: count === 1 ? "engines.blobs.delete_model" : "engines.blobs.delete_models", params: { count } },
    ...(dest ? [{ op: "blobsAsk", args: { kind: "models", act: "move", path: s.path },
      label: count === 1 ? "engines.blobs.move_model" : "engines.blobs.move_models", params: { count } }] : []),
  ];
  const actions = changeable ? [...modelActions,
    { op: "blobsAsk", args: { kind: "ignore", path: s.path }, label: "engines.blobs.ignore" },
    // A folder with no store in it cannot be the one Ollama uses, so Use is not offered for it.
    ...(s.leftovers_only ? [] : [{ op: "blobsAsk", args: { kind: "use", path: s.path }, label: "engines.blobs.use" }])].map(arm) : [];
  // Attention only for a checked model that is in use and is in no other folder: deleting it loses the model in use.
  // Fix: an unreadable folder has no checkboxes, yet its whole-folder Delete takes every model, so all of them count.
  const lost = models.filter((x) => changeable && (unreadable || picked.has(x.tag)) && x.only_here).map((x) => x.tag);
  const held = m.rows[folderKey(s.path)];
  return {
    path: s.path, where: s.where || { kind: "none", name: "" }, created: s.created || null, updated: s.updated || null,
    sizeText: sizeText(s.bytes), count: s.blob_count, active: s.active, program: s.holds_program,
    chosen: !!scan.configured_folder && scan.configured_folder.toLowerCase() === s.path.toLowerCase(),
    note: ask && ask.what !== "model" && ask.path && ask.path.toLowerCase() === s.path.toLowerCase() ? askNote(ask, scan) : null,
    actions,
    models: models.map((x) => ({ tag: x.tag, sizeText: typeof x.bytes === "number" ? sizeText(x.bytes) : null,
      checked: picked.has(x.tag), onlyHere: changeable && !!x.only_here,
      toggle: { op: "blobsPick", args: { path: s.path, tag: x.tag }, label: "engines.blobs.pick_model", params: { tag: x.tag } } })),
    unreadable,
    pickAll: changeable && !unreadable && models.length > 1 ? { op: "blobsPickAll", args: { path: s.path }, label: "engines.blobs.pick_all" } : null,
    allChecked: models.length > 0 && count === models.length,
    dests: changeable && !unreadable && models.length ? destChoices(scan, s, dest) : [],
    leftover: changeable && !held && s.leftovers && s.leftovers.count > 0 ? {
      say: { key: "engines.blobs.leftover_info", params: { count: s.leftovers.count, size: sizeText(s.leftovers.bytes) } },
      remove: arm({ op: "blobsAsk", args: { kind: "leftovers", path: s.path }, label: "engines.blobs.remove_leftovers" }) } : null,
    warn: lost.length ? { key: unreadable ? "engines.blobs.only_here_whole" : lost.length > 1 ? "engines.blobs.only_here_many" : "engines.blobs.only_here", params: { tags: lost.join(", ") } } : null,
    outcome: held ? rowOutcomeView(ctx, s.path, held) : null,
    // Fix: the owner asked where a listed folder was so it could be moved or deleted by hand; the row named the path
    // but nothing opened it. A host without the capability gets no button, so the click can never do nothing.
    open: ctx.revealFolder ? { op: "blobsOpen", args: { path: s.path }, label: "engines.blobs.open_folder" } : null,
  };
}

/** The Move destinations offered for a folder: every other listed folder (the one Ollama uses first), plus a picked one. */
function destChoices(scan: BlobsScan, s: ScanStore, dest: string | null): { path: string; selected: boolean }[] {
  const listed = scan.stores.filter((x) => folderKey(x.path) !== folderKey(s.path)).map((x) => x.path);
  // A folder picked through "Other folder…" is shown as a choice too, so the select says where Move goes.
  const all = dest && !listed.some((p) => folderKey(p) === folderKey(dest)) ? [...listed, dest] : listed;
  return all.map((p) => ({ path: p, selected: !!dest && folderKey(p) === folderKey(dest) }));
}

/** A row's held failure as buttons: each offer gets its own one-click token, so only a real click runs it. */
function rowOutcomeView(ctx: TabContext, path: string, held: RowOutcome): BlobsRowOutcome {
  const actions: BlobsButton[] = [];
  held.offers.forEach((o, i) => {
    // One key per row and offer, so the tokens of two buttons never replace each other.
    const token = ctx.oneClick ? ctx.oneClick(`${DO_KEY}:${folderKey(path)}:${i}`, { kind: "blobs", ask: o.ask, offer: true } as BlobsPending) : null;
    // A host without tokens cannot run the click, so no button is drawn that would promise a run.
    if (token) {
      actions.push(held.armed === i ? { op: "blobsDo", label: SURE_KEY, token, armed: true }
        : { op: "blobsDo", label: o.label, params: o.params, token });
    }
  });
  return { text: held.text, ok: held.ok, logRef: held.logRef, actions, say: held.say, caution: held.caution };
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
  if (ask.what === "copies") {
    return a.kind === "copies";
  }
  if (ask.what === "models" && ask.leftovers && !ask.tags.length) {
    return a.kind === "leftovers" && String(a.path || "").toLowerCase() === ask.path.toLowerCase();
  }
  if (ask.what === "models") {
    return a.kind === "models" && a.act === ask.act && String(a.path || "").toLowerCase() === ask.path.toLowerCase();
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
  if (ask.what === "copies") {
    return scan.unfinished && scan.unfinished.count > 0 ? ask : null;
  }
  if (ask.what === "models") {
    // The folder must still be listed and every asked model still in it.
    const s = storeOf(scan, ask.path);
    const listed = new Set(modelsOf(s).map((x) => x.tag));
    return s && ask.tags.every((t) => listed.has(t)) ? ask : null;
  }
  return ask.path && !storeOf(scan, ask.path) ? null : ask;
}

/**
 * The one sentence that goes with an armed button, or null when the button says it all. Only what the button
 * cannot say: that Delete would be permanent and why, and where Move sends the files.
 */
function askNote(ask: Ask, scan: BlobsScan): Say | null {
  if (ask.what === "model" || ask.what === "ignore" || ask.what === "use" || ask.what === "undo" || ask.what === "copies") {
    return null;
  }
  if (ask.what === "models") {
    // The size of the checked models (as their manifests state it); the whole folder when every model is checked.
    const s = storeOf(scan, ask.path);
    const all = modelsOf(s);
    // A leftovers-only delete names no model: its size is the recorded files', never "0 MB".
    const bytes = ask.leftovers && !ask.tags.length ? s?.leftovers?.bytes
      : ask.tags.length === all.length ? s?.bytes
      : all.filter((x) => ask.tags.includes(x.tag)).reduce((n, x) => n + (x.bytes || 0), 0);
    if (ask.act === "delete") {
      const reason = PERMANENT_REASONS.includes(ask.reason || "") ? ask.reason : "unknown";
      return ask.permanent ? { key: `engines.blobs.ask_delete_permanent.${reason}`, params: { size: sizeText(bytes) } } : null;
    }
    return { key: "engines.blobs.ask_move", params: { size: sizeText(bytes), folder: ask.dest || "" } };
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
  if (ask.what === "copies") {
    return ["engines", "blobs", "--clean-copies", "--format", "json"];
  }
  if (ask.what === "models") {
    // The checked models of one listed folder; the flags are only those the question on screen named.
    const mode = ask.act === "delete" ? ["--delete", ...(ask.permanent ? ["--permanent"] : [])] : ["--move", ask.dest || ""];
    return ["engines", "blobs", ...mode, "--store", ask.path,
      ...ask.tags.flatMap((tag) => ["--model", tag]), ...(ask.leftovers ? ["--leftovers"] : []),
      ...(ask.replace ? ["--replace"] : []), ...(ask.closePids || []).flatMap((pid) => ["--close-pid", String(pid)]),
      ...(ask.forcePids || []).flatMap((pid) => ["--force-close-pid", String(pid)]),
      "--format", "json"];
  }
  const tail = ask.path ? ["--store", ask.path] : [];
  // Without --permanent the tool sends the files to the Recycle Bin or refuses; the flag is added only when the
  // question said Delete would be permanent and the person confirmed that.
  return ask.what === "delete" ? ["engines", "blobs", "--delete", ...(ask.permanent ? ["--permanent"] : []), ...tail, "--format", "json"]
    : ["engines", "blobs", "--move", ask.dest || "", ...tail, "--format", "json"];
}

/**
 * The part's result line as the screen gets it. A removal blocked by a stopped Ollama is worded on every
 * draw: once Ollama answers, "not running" would be untrue beside Run Again.
 */
function shownOutcome(ctx: TabContext, stored: Memory["outcome"]): Memory["outcome"] {
  if (!stored?.blockedAt) {
    return stored;
  }
  const { blockedAt, ...line } = stored;
  // Both sentences say what to do, so the screen adds no second "run it again" line under them (fixed).
  return { ...line, fixed: true, text: ollamaUpSince(ctx.check("engines"), blockedAt)
    ? ctx.t("Ollama is running now. This run did not finish. Run it again.")
    // The sentence says where the fix is by itself: another run can take the run bar and its button.
    : ctx.t("Ollama is not running. Start Ollama in [the Ollama step](here:step-ollama).") };
}

/** Record a finished run's result in the part: its own sentence, or the failure with its log. */
function settle(ctx: TabContext, m: Memory, outcome: Awaited<ReturnType<TabContext["run"]>>): void {
  const doc = outcome.json as { summary?: unknown } | null;
  const said = typeof doc?.summary === "string" && doc.summary ? doc.summary : outcome.summary;
  m.outcome = { text: said, ok: outcome.ok, logRef: outcome.log ? ctx.ref(outcome.log) : null,
    ...(ollamaBlocked(outcome) ? { blockedAt: outcome.endedAt ?? new Date().toISOString() } : {}) };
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
  if (a.what === "models" || b.what === "models") {
    // Every field counts here (models, flags, programs to close): a token can run only the exact run it was made for.
    return JSON.stringify(a) === JSON.stringify(b);
  }
  return a.what === b.what && (a.path || null) === (b.path || null) && !!a.permanent === !!b.permanent;
}

/** Run Again of a blocked model removal: show its question again. Only the armed button's click runs it. */
export function repeatBlobs(p: BlobsPending, ctx: TabContext): void {
  const m = mem(ctx);
  // Never over a run under way; a model the list no longer names is refused at the click, as always.
  if (m.phase === "idle") {
    m.ask = p.ask;
  }
  ctx.refresh();
}

/** Run the change the confirming click named. Called from the controller's confirm() with ctx.clicked true. */
export async function runBlobsPending(p: BlobsPending, ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  // A button of a row's failure (Try Again, Close <program> and Try Again, Replace and Move): one click runs it, since
  // the change itself was confirmed before it failed. It runs only while the row still holds that very offer.
  if (p.offer) {
    const ask = p.ask;
    const held = ask.what === "models" ? m.rows[folderKey(ask.path)] : undefined;
    const index = held && ask.what === "models" ? held.offers.findIndex((o) => sameAsk(o.ask, ask)) : -1;
    if (m.phase !== "idle" || ask.what !== "models" || !held || index < 0 || m.restored) {
      ctx.refresh();
      return;
    }
    // A force close or a delete for good was never confirmed: the first click only arms that button.
    if (held.offers[index].confirm && held.armed !== index) {
      held.armed = index;
      m.ask = null;
      ctx.refresh();
      return;
    }
    await runModels(m, ctx, ask);
    return;
  }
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
  if (ask.what === "models") {
    // The folder and its models must still be what this scan lists.
    if (!m.scan || !validAsk(m, m.scan)) {
      ctx.refresh();
      return;
    }
    await runModels(m, ctx, ask);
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
  const label = ask.what === "copies" ? t("Removing unfinished copies")
    : ask.what === "model" ? t("Removing {version} from this PC", { version: ask.tag })
    : ask.what === "delete" ? t("Deleting unused Ollama files") : t("Moving unused Ollama files");
  // A model removal needs Ollama, and its question is this card's armed button, not a confirm bar: Run Again
  // arms it again (repeatBlobs).
  const outcome = await ctx.run({ label, script: "translate", args: argsFor(ask), ownerGo: ask.what === "model", log: "always", resultInTab: true,
    repeat: ask.what === "model" ? { text: "", action: "", data: p } : "never" });
  m.phase = "idle";
  settle(ctx, m, outcome);
  const refused = outcome.json as { code?: unknown; trash_reason?: unknown } | null;
  if (!outcome.ok && ask.what === "delete" && refused?.code === "trash_unavailable" && m.scan) {
    // The same Delete could only be refused again: the target is marked, so the next click asks about deleting for good.
    const plan = binRefused(refused.trash_reason);
    m.scan = ask.path ? { ...m.scan, stores: m.scan.stores.map((s) => folderKey(s.path) === folderKey(ask.path) ? { ...s, trash: plan } : s) }
      : { ...m.scan, trash: plan };
    persist(ctx, m);
  }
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
 * Refusals a retry cannot clear: the tool's sentence names the problem, and the row adds the line that says to check
 * the folders again (the scan button is in the same card), so the refusal never stands without its fix.
 */
const TERMINAL_CODES = ["leftovers_unknown", "model_not_listed", "active_store", "program_inside", "link_inside", "in_project", "not_listed",
  "not_a_store", "model_needs_store", "unreadable", "source_blob_missing", "overlaps_active"];
/** Destination refusals: the fix is another folder under Move to. */
const DEST_CODES = ["dest_inside_store", "dest_relative", "dest_link", "dest_in_project", "dest_not_writable", "dest_low_space", "dest_missing"];
/** The destination refusals the person can also clear in place (free space, reconnect, allow writing), then retry. */
const DEST_RETRY = ["dest_not_writable", "dest_low_space", "dest_missing"];
/** The trash plan of a folder the Recycle Bin just refused, with the tool's reason when it is one the page words. */
function binRefused(reason: unknown): TrashPlan {
  return { mode: "permanent", reason: typeof reason === "string" && PERMANENT_REASONS.includes(reason) ? reason : "unknown", free_bytes: null };
}
/** Most "Close <program> and Try Again" buttons on one row (the rest are named in the sentence). */
const CLOSE_MAX = 2;

/** What a model delete or move reports, only the fields the row reads. */
interface ModelsDoc { summary?: unknown; code?: unknown; models?: unknown; remaining_models?: unknown; failed?: unknown;
  left_in_source?: unknown; holders?: unknown; leftover_files?: unknown; not_closed?: unknown; trash_reason?: unknown }

/** One program the tool named as holding files. */
interface Holder { pid?: unknown; name?: unknown; closable?: unknown }

/** The strings of *v* when it is an array (JSON round trips can hand back anything). */
const strings = (v: unknown): string[] => Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];

/**
 * Delete or move the checked models of one folder (the confirmed click, or a row's Try Again). Success: the verdict
 * goes to the part and the held scan is spent (its list is out of date). Failure: the row keeps the tool's own
 * sentence (what went, what remains and why) and the buttons that can clear it; the models that did go leave the row.
 */
async function runModels(m: Memory, ctx: TabContext, ask: ModelsAsk): Promise<void> {
  const key = folderKey(ask.path);
  const t = ctx.t;
  m.ask = null;
  m.phase = "working";
  m.outcome = null;
  delete m.rows[key];
  ctx.refresh();
  const label = ask.leftovers ? t("Removing leftover Ollama files") : ask.act === "delete" ? t("Deleting Ollama models") : t("Moving Ollama models");
  const outcome = await ctx.run({ label, script: "translate", args: argsFor(ask), log: "always", resultInTab: true });
  m.phase = "idle";
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as ModelsDoc;
  const said = typeof doc.summary === "string" && doc.summary ? doc.summary : outcome.summary;
  const logRef = outcome.log ? ctx.ref(outcome.log) : null;
  if (outcome.ok) {
    // Done: the verdict sits under the scan button; the list (and the checks) went with the change.
    m.outcome = { text: said, ok: true, logRef };
    delete m.picked[key];
    spend(ctx, m);
    ctx.requestCheck("engines", "Ollama models changed");
    ctx.refresh();
    return;
  }
  const gone = strings(doc.models);
  // Models that did go leave the row (and their checkboxes); what remains stays listed and checked for the retry.
  if (gone.length && m.scan) {
    m.scan = { ...m.scan, stores: m.scan.stores.map((s) => folderKey(s.path) === key
      ? { ...s, models: modelsOf(s).filter((x) => !gone.includes(x.tag)) } : s) };
    persist(ctx, m);
  }
  m.picked[key] = (m.picked[key] || []).filter((tag) => !gone.includes(tag));
  const code = typeof doc.code === "string" ? doc.code : null;
  const base: ModelsAsk = { what: "models", act: ask.act, path: ask.path, tags: ask.tags, dest: ask.dest,
    // ``replace`` stays: a retry after Replace and Move that dropped it was refused for the same conflict again.
    permanent: ask.permanent, reason: ask.reason, leftovers: ask.leftovers, replace: ask.replace };
  const offers: Offer[] = [];
  let say: Say | null = null;
  let caution: Say | null = null;
  // The Recycle Bin refused (before the run, or part-way): an identical run would be refused again.
  const binned = code === "trash_unavailable" || typeof doc.trash_reason === "string";
  if (binned && m.scan) {
    const plan = binRefused(doc.trash_reason);
    m.scan = { ...m.scan, stores: m.scan.stores.map((s) => folderKey(s.path) === key ? { ...s, trash: plan } : s) };
    persist(ctx, m);
  }
  const remaining = strings(doc.remaining_models);
  const recorded = !!doc.leftover_files && typeof doc.leftover_files === "object" && Object.keys(doc.leftover_files as object).length > 0;
  const leftFiles = (Array.isArray(doc.failed) ? doc.failed.length : 0) + (Array.isArray(doc.left_in_source) ? doc.left_in_source.length : 0);
  // Only files of the failed run remain (their models are gone): the retry removes the recorded ones, nothing else.
  const onlyFiles = !remaining.length && (leftFiles > 0 || (!!ask.leftovers && !ask.tags.length));
  if (code === "manifest_conflict") {
    // Another copy of the model is at the destination: replacing it is the person's call, made with this button.
    offers.push({ ask: { ...base, replace: true }, label: "engines.blobs.replace_move" });
  } else if (code && DEST_CODES.includes(code)) {
    say = { key: "engines.blobs.pick_dest" };
    if (DEST_RETRY.includes(code)) { offers.push({ ask: base, label: "engines.blobs.try_again" }); }
  } else if (code === "busy_copies") {
    // A stopped move's half copies are in the folder: the tool's sentence names the fix (scan, then Remove Unfinished
    // Copies, both in this card). A Try Again here could only be refused the same way.
  } else if (code && TERMINAL_CODES.includes(code)) {
    say = { key: "engines.blobs.retry" };
  } else if (onlyFiles && !recorded && !ask.leftovers) {
    // Fix: a failure on a file that is no model file is not recorded, so a retry could only be refused.
    const first = (Array.isArray(doc.failed) ? doc.failed[0] : Array.isArray(doc.left_in_source) ? doc.left_in_source[0] : null) as { path?: unknown; name?: unknown } | null;
    say = { key: "engines.blobs.file_by_hand", params: { file: String(first?.path || first?.name || ask.path) } };
  } else if (binned && !onlyFiles) {
    // The row's own Delete button now asks about deleting for good (a permanent delete is never run without that).
    say = { key: "engines.blobs.delete_again" };
  } else if (binned) {
    // Leftover files have no row button of their own, so this one confirms in place before deleting for good.
    const plan = binRefused(doc.trash_reason);
    offers.push({ ask: { what: "models", act: "delete", path: ask.path, tags: [], dest: null, leftovers: true, permanent: true, reason: plan.reason },
      label: "engines.blobs.leftovers_for_good", confirm: true });
    caution = { key: "engines.blobs.for_good_cost" };
  } else {
    // Retry exactly what is left: the models still there (plus the failed run's recorded files), or only those files.
    const plan = storeOf(m.scan, ask.path)?.trash;
    const permanent = plan?.mode !== "trash";
    const retry: ModelsAsk = remaining.length ? { ...base, tags: remaining, leftovers: recorded || undefined }
      : onlyFiles ? { what: "models", act: "delete", path: ask.path, tags: [], dest: null, leftovers: true,
        permanent: ask.act === "delete" ? ask.permanent : permanent, reason: ask.act === "delete" ? ask.reason : plan?.reason || "unknown" }
      : base;
    const word = onlyFiles && ask.act === "move" ? "engines.blobs.remove_leftovers" : "engines.blobs.try_again";
    offers.push({ ask: retry, label: word });
    const holders = Array.isArray(doc.holders) ? doc.holders as Holder[] : [];
    // Programs that ignored the normal close: only they get Force Close, behind its own confirming click.
    const stayed = new Set((Array.isArray(doc.not_closed) ? doc.not_closed as Holder[] : []).map((h) => h.pid));
    const closable = holders.filter((h) => typeof h.pid === "number" && h.closable === true).slice(0, CLOSE_MAX);
    for (const h of closable) {
      const params = { name: String(h.name || h.pid) };
      if (stayed.has(h.pid)) {
        offers.push({ ask: { ...retry, forcePids: [h.pid as number] }, label: "engines.blobs.force_close_retry", params, confirm: true });
        caution = { key: "engines.blobs.force_cost" };
      } else {
        offers.push({ ask: { ...retry, closePids: [h.pid as number] }, label: "engines.blobs.close_retry", params });
      }
    }
    // A program that cannot be closed from here (the editor, Windows itself) is named in a sentence with what to do.
    const others = holders.filter((h) => !closable.includes(h)).map((h) => String(h.name || h.pid));
    if (others.length) {
      say = { key: "engines.blobs.close_self", params: { names: others.join(", ") } };
    }
  }
  // A refusal after a program ignored the close request: Force Close is still offered, behind its own confirming click.
  if (code) {
    const stayed = (Array.isArray(doc.not_closed) ? doc.not_closed as Holder[] : []).filter((h) => typeof h.pid === "number" && h.closable === true);
    for (const h of stayed.slice(0, CLOSE_MAX)) {
      offers.push({ ask: { ...base, forcePids: [h.pid as number] }, label: "engines.blobs.force_close_retry", params: { name: String(h.name || h.pid) }, confirm: true });
      caution = { key: "engines.blobs.force_cost" };
    }
  }
  // A refusal says nothing about files, so what an earlier failure recorded is still to be removed.
  m.rows[key] = { text: said, ok: false, logRef, offers, say, caution, recorded: recorded || (!!code && !!ask.leftovers) };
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

/**
 * Ignore on its one click: the tool remembers the folder as hidden, the row leaves the list, and the card offers Undo
 * (`--unignore`), which puts the same row back. No silent action: success says the tool's sentence, failure its error.
 */
async function runIgnore(ctx: TabContext, m: Memory, path: string): Promise<void> {
  const store = storeOf(m.scan, path);
  const outcome = await ctx.run({ label: ctx.t("Hiding a folder from the list"), script: "translate",
    args: ["engines", "blobs", "--ignore", path, "--format", "json"], log: "onFailure", resultInTab: true });
  if (outcome.ok && m.scan) {
    m.scan = { ...m.scan, stores: m.scan.stores.filter((s) => s.path.toLowerCase() !== path.toLowerCase()) };
    persist(ctx, m);
    // The row as it was listed, so Undo can show it again without a new scan.
    m.undoSetting = store ? { what: "ignore", store } : null;
  }
  settle(ctx, m, outcome);
}

/**
 * Use on its one click: the tool records the folder as the hub's Ollama model folder (Ollama itself is not touched),
 * the card shows the steps, and offers Undo (`--undo-use`), which puts back the folder recorded before.
 */
async function runUse(ctx: TabContext, m: Memory, path: string): Promise<void> {
  const outcome = await ctx.run({ label: ctx.t("Recording the Ollama model folder"), script: "translate",
    args: ["engines", "blobs", "--use", path, "--format", "json"], log: "onFailure", resultInTab: true });
  const doc = outcome.json as { folder?: string; steps?: string[]; command?: string; previous?: unknown; changed?: unknown } | null;
  if (outcome.ok && doc?.folder && Array.isArray(doc.steps) && doc.command && m.scan) {
    m.use = { folder: doc.folder, steps: doc.steps, command: doc.command };
    m.scan = { ...m.scan, configured_folder: doc.folder };
    // The saved copy records the folder the scan now belongs to, so it is not dropped as "folder changed".
    persist(ctx, m);
    // Setup > Settings "Ollama model folder" (B61) reads the same saved value, so it is re-read now and
    // both places show the one folder instead of a stale copy.
    ctx.requestCheck("settings", "Ollama model folder recorded");
    // Undo only when the tool changed the setting (the same folder again has nothing to take back). An older tool that
    // does not say `changed` or `previous` offers none, rather than an Undo that could clear a real choice.
    m.undoSetting = doc.changed === true && "previous" in doc
      ? { what: "use", folder: doc.folder, previous: typeof doc.previous === "string" && doc.previous ? doc.previous : null } : null;
    m.outcome = null;
  } else {
    settle(ctx, m, outcome);
  }
}

/**
 * Undo the last Ignore (show the folder again) or Use (put back the folder chosen before, or none). Done: the Undo goes.
 * Refused because a later choice replaced the folder (code `changed`): that newer choice stays and the Undo goes, since
 * it could only refuse again; the tool's sentence says what to do. Any other failure keeps the Undo for another try.
 */
async function runUndoSetting(ctx: TabContext, m: Memory, undo: NonNullable<Memory["undoSetting"]>): Promise<void> {
  const args = undo.what === "ignore"
    ? ["engines", "blobs", "--unignore", undo.store.path, "--format", "json"]
    : ["engines", "blobs", "--undo-use", undo.folder, undo.previous ?? "", "--format", "json"];
  const outcome = await ctx.run({ label: ctx.t("Undoing"), script: "translate", args, log: "onFailure", resultInTab: true });
  settle(ctx, m, outcome);
  if (outcome.ok) {
    m.undoSetting = null;
    if (undo.what === "ignore") {
      // The row comes back as it was listed (unless a newer scan already lists it again).
      if (m.scan && !storeOf(m.scan, undo.store.path)) {
        m.scan = { ...m.scan, stores: [...m.scan.stores, undo.store] };
        persist(ctx, m);
      }
    } else {
      // The steps were for the folder Use chose; they no longer apply.
      m.use = null;
      if (m.scan) {
        m.scan = { ...m.scan, configured_folder: undo.previous };
        persist(ctx, m);
      }
      ctx.requestCheck("settings", "Ollama model folder undone");
    }
    return;
  }
  // A later choice owns the setting: final, and its sentence already says what to do and where.
  if ((outcome.json as { code?: unknown } | null)?.code === "changed") {
    m.undoSetting = null;
    (m.outcome as Memory["outcome"])!.fixed = true;
  }
}

/** Handle one op of this part; true when the op was this part's (the caller returns). */
export async function handleBlobsOp(op: string, args: unknown, ctx: TabContext): Promise<boolean> {
  if (!["blobsScan", "blobsAsk", "blobsCancel", "blobsKeep", "blobsIgnore", "blobsUse", "blobsUndoSetting", "blobsDo", "blobsPick",
    "blobsPickAll", "blobsDest", "blobsOpen"].includes(op)) {
    return false;
  }
  const m = mem(ctx);
  const t = ctx.t;
  if (op === "blobsOpen") {
    // Only a folder the scan listed is opened: the screen sends a path, and a path not in the list is never acted on.
    const s = storeOf(m.scan, text(args, "path"));
    const opened = s && ctx.revealFolder ? await ctx.revealFolder(s.path) : false;
    // A successful open shows the folder in File Explorer (the visible outcome). A failure says so in the row, with
    // what to do instead, so the click is never silent.
    if (s && !opened) {
      m.rows[folderKey(s.path)] = { text: t("The folder could not be opened. Open it in File Explorer: {path}", { path: s.path }),
        ok: false, logRef: null, offers: [], armed: null, say: null, caution: null };
    }
    ctx.refresh();
    return true;
  }
  // Any other click (or Escape) puts an armed row offer back to its own label.
  if (op !== "blobsDo") {
    for (const row of Object.values(m.rows)) { row.armed = null; }
  }
  if (op === "blobsPick" || op === "blobsPickAll") {
    // A checkbox changes only what is checked (nothing runs). Any armed question is dropped: it named other models.
    const s = storeOf(m.scan, text(args, "path"));
    if (s && !s.active && !s.in_project && m.phase === "idle") {
      const key = folderKey(s.path);
      const all = modelsOf(s).map((x) => x.tag);
      const now = new Set(pickedOf(m, s));
      if (op === "blobsPickAll") {
        // All models: on when not everything is checked yet, else off (the native select-all behavior).
        m.picked[key] = now.size === all.length ? [] : all;
      } else {
        const tag = text(args, "tag");
        if (tag && all.includes(tag)) {
          if (now.has(tag)) { now.delete(tag); } else { now.add(tag); }
          // Kept in the folder's own order, so the run names the models as the row lists them.
          m.picked[key] = all.filter((x) => now.has(x));
        }
      }
      if (m.ask && m.ask.what === "models" && folderKey(m.ask.path) === key) {
        m.ask = null;
      }
    }
    ctx.refresh();
    return true;
  }
  if (op === "blobsDest") {
    // Where Move sends this folder's models: a listed folder, or "Other folder…" (an empty value) through VS Code's picker.
    const s = storeOf(m.scan, text(args, "path"));
    if (s && m.phase === "idle") {
      const listed = text(args, "dest");
      const dest = listed ? (storeOf(m.scan, listed)?.path || null)
        : ctx.pickFile ? await ctx.pickFile({ title: t("Choose the folder to move the models to"), action: t("Move Here"), folders: true }) : null;
      if (dest && nodePath.isAbsolute(dest)) {
        m.dests[folderKey(s.path)] = dest;
      } else if (dest) {
        // Same rule as the folder Move: a relative name would land wherever the tool runs.
        // The sentence names its own fix, so no generic retry line follows it.
        m.outcome = { text: t("The folder to move to must be a full path. Choose the folder again."), ok: false, logRef: null, fixed: true };
      }
      m.ask = null;
    }
    ctx.refresh();
    return true;
  }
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
    // A row's failure described the folders as they were; the new scan shows them as they are now.
    m.rows = {};
    ctx.refresh();
    const outcome = await ctx.run({ label: t("Looking for unused Ollama files"), script: "translate",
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
    if (kind === "leftovers") {
      // Arms Remove Leftover Files on a row: only the files the failed run recorded.
      const s = storeOf(m.scan, path);
      if (s && s.leftovers && !s.active && !s.in_project) {
        const permanent = s.trash?.mode !== "trash";
        m.ask = { what: "models", act: "delete", path: s.path, tags: [], dest: null, leftovers: true, permanent,
          reason: permanent ? s.trash?.reason || "unknown" : "" };
      }
    } else if (kind === "copies") {
      // Arms Remove Unfinished Copies; its second click runs it.
      m.ask = m.scan?.unfinished && m.scan.unfinished.count > 0 ? { what: "copies", path: null, dest: null } : null;
    } else if (kind === "undo") {
      // Arms Undo Move (its second click redeems the token); only while a move is remembered.
      m.ask = m.undo ? { what: "undo", path: null, dest: null } : null;
    } else if (kind === "models") {
      // Arms Delete N Models or Move N Models on the row; the second click (its token) runs it.
      const s = storeOf(m.scan, path);
      const act = text(args, "act");
      const tags = s ? pickedOf(m, s) : [];
      if (s && m.scan && tags.length && (act === "delete" || act === "move") && !s.active && !s.in_project) {
        const plan = s.trash;
        const permanent = plan?.mode !== "trash";
        const dest = act === "move" ? destOf(m, m.scan, s) : null;
        // A move needs a destination (the folder Ollama uses by default); without one nothing is armed.
        m.ask = act === "move" && !dest ? null : { what: "models", act, path: s.path, tags, dest,
          // "Click Delete again" and "click Move again" keep removing what the failed run left.
          leftovers: m.rows[folderKey(s.path)]?.recorded || undefined,
          ...(act === "delete" ? { permanent, reason: permanent ? plan?.reason || "unknown" : "" } : {}) };
      }
    } else if (kind === "model") {
      const tag = text(args, "tag");
      m.ask = tag && m.scan?.unused_models.some((u) => u.tag === tag) ? { what: "model", tag } : null;
    } else if ((kind === "ignore" || kind === "use") && path && storeOf(m.scan, path)) {
      // Fix (plan 9.8, undo not confirm): Ignore and Use asked for a second click, although each only changes a
      // record in the tool's own settings and the card now offers Undo (show the folder again, or put back the
      // folder chosen before). They run on this click.
      await (kind === "ignore" ? runIgnore(ctx, m, path) : runUse(ctx, m, path));
      ctx.refresh();
      return true;
    } else if ((kind === "delete" || kind === "move") && m.scan && (!path || storeOf(m.scan, path))) {
      if (kind === "move") {
        // The folder is chosen in VS Code's own picker, opened by this click; cancelling asks nothing.
        const dest = ctx.pickFile ? await ctx.pickFile({ title: t("Choose the folder to move the files to"), action: t("Move Here"), folders: true }) : null;
        if (dest && !nodePath.isAbsolute(dest)) {
          // Fix: a destination that is not a full path (a relative name) would be resolved against whatever folder the
          // tool runs in and move the files somewhere unseen. It is refused here with a sentence that names the fix.
          m.outcome = { text: t("The folder to move to must be a full path. Choose the folder again."), ok: false, logRef: null, fixed: true };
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
  if (op === "blobsIgnore" || op === "blobsUse") {
    // The second click of the old two-click Ignore and Use (a page drawn by an older build). Both run on their first
    // click now (blobsAsk); a stray op of this kind only redraws, so nothing runs without a click on the row's button.
    m.ask = null;
    ctx.refresh();
    return true;
  }
  if (op === "blobsUndoSetting") {
    // Undo of the last Ignore or Use (plan 9.8): only while one is remembered and nothing else runs.
    if (m.undoSetting && m.phase === "idle") {
      await runUndoSetting(ctx, m, m.undoSetting);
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

/**
 * Fix (audit G4): a click that threw between "scanning"/"working" and the line that sets "idle" left the card frozen with no
 * button that could start again. The registry's failure hook calls this so the next click runs.
 */
export function releaseBlobsBusy(ctx: TabContext): void {
  mem(ctx).phase = "idle";
}
