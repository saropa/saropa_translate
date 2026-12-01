/*
 * Setup > Engines, unused Ollama files (owner request): one card part under the models list.
 *
 *   - One click scans (read only): `engines blobs --scan` lists every Ollama store on the fixed drives, the
 *     unused blobs of the store Ollama uses, and the installed models that nothing uses.
 *   - Per store: the folder size and its actions. The store in use offers Delete, Move and Keep for its unused
 *     blobs only; any other store offers Move, Delete, Ignore and "Use this folder for Ollama" for its model
 *     folders. Installed models nothing uses go through the existing remove command, never by file.
 *   - Delete and Move ask inline, in this part, with the size said once. The confirming button carries a
 *     one-click token (the same mechanism as the approval buttons), so only a real click runs the change and the
 *     command receives what was shown. Nothing here starts or restarts Ollama or runs a model.
 *   - Results and failures stay in this part (never a top banner); the run bar shows progress while it runs.
 *
 * Every word the screen shows is a key of dashboard/strings/engines.en.json; run labels go through ctx.t.
 * No vscode import: tested without VS Code.
 */
import { StatusLevel } from "../status";
import { TabContext } from "../tab";

// ---- what the tool sends ---------------------------------------------------------------------------------------------

/**
 * What Delete would do for a target, from the tool: `trash` (the Recycle Bin has room) or `permanent` with the
 * reason (platform, not_fixed, disabled, too_big, unknown). Missing means unknown, which is treated as permanent.
 */
export interface TrashPlan { mode: "trash" | "permanent"; reason: string; free_bytes: number | null }

/** One store from `engines blobs --scan --format json`. */
interface ScanStore { path: string; drive: string; bytes: number; blob_count: number; active: boolean; holds_program: boolean; in_project: boolean; trash?: TrashPlan }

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
  drive: string;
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
  /** The last action's result or failure, with its log token; null before any. */
  outcome: { text: string; ok: boolean; logRef: string | null } | null;
  result: null | {
    /** Unused blobs of the store in use: the count and size are said once, here. */
    unused: null | { say: Say; items: BlobsFile[]; more: number };
    /** Why Delete and Move are off for the unused blobs (a download may be running), or null. */
    blocked: Say | null;
    partial: Say | null;
    stores: BlobsStoreRow[];
    models: { tag: string; sizeText: string; remove: BlobsButton }[];
    cut: boolean;
    /** The unused-blobs actions (for the store in use). */
    actions: BlobsButton[];
  };
  /** The open two-step question, with its confirming button and Cancel. */
  ask: null | { say: Say; confirm: BlobsButton; cancel: BlobsButton; alt: BlobsButton | null };
  /** After "Use this folder": the steps and the command to copy. */
  use: null | { folder: string; steps: string[]; command: string };
  level: StatusLevel;
}

// ---- kept between clicks ---------------------------------------------------------------------------------------------

/** `permanent` and `reason` are fixed when a Delete is asked: the Recycle Bin could not take it, and why. */
type Ask = { what: "delete" | "move"; path: string | null; dest: string | null; permanent?: boolean; reason?: string } | { what: "model"; tag: string };
/** The reasons the page has a sentence for (strings: engines.blobs.ask_delete_permanent.<reason>). */
const PERMANENT_REASONS = ["platform", "not_fixed", "disabled", "too_big", "unknown"];
interface Memory {
  phase: "idle" | "scanning" | "working";
  scan: BlobsScan | null;
  ask: Ask | null;
  outcome: { text: string; ok: boolean; logRef: string | null } | null;
  use: { folder: string; steps: string[]; command: string } | null;
}

const KEY = "engines.blobs";
/** The one-click key of the confirming button. */
const DO_KEY = "engines.blobs.do";
/** Most unused blobs listed; the rest are counted. */
const LIST_MAX = 8;

/** What a confirming click carries back (kept by the host, never typed by the screen). */
export interface BlobsPending { kind: "blobs"; ask: Ask }

function mem(ctx: TabContext): Memory {
  const held = ctx.memory[KEY] as Memory | undefined;
  if (held) {
    return held;
  }
  const fresh: Memory = { phase: "idle", scan: null, ask: null, outcome: null, use: null };
  ctx.memory[KEY] = fresh;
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
  const base = { scan: scanBtn, busy: m.phase === "idle" ? null : m.phase, outcome: m.outcome, use: m.use };
  if (!m.scan) {
    return { ...base, result: null, ask: null, level: m.outcome && !m.outcome.ok ? "attention" : "ok" };
  }
  const scan = m.scan;
  const usable = !scan.blocked && scan.orphan_count > 0;
  const actions: BlobsButton[] = usable ? [
    { op: "blobsAsk", args: { kind: "delete" }, label: "engines.blobs.delete" },
    { op: "blobsAsk", args: { kind: "move" }, label: "engines.blobs.move" },
    { op: "blobsKeep", label: "engines.blobs.keep" },
  ] : scan.orphan_count > 0 ? [{ op: "blobsKeep", label: "engines.blobs.keep" }] : [];
  const stores = scan.stores.map((s): BlobsStoreRow => ({
    path: s.path, drive: s.drive, sizeText: sizeText(s.bytes), count: s.blob_count, active: s.active, program: s.holds_program,
    chosen: !!scan.configured_folder && scan.configured_folder.toLowerCase() === s.path.toLowerCase(),
    // The store in use has no whole-folder actions (its unused blobs have their own, above); a project folder has none.
    actions: s.active || s.in_project ? [] : [
      { op: "blobsAsk", args: { kind: "move", path: s.path }, label: "engines.blobs.store_move" },
      { op: "blobsAsk", args: { kind: "delete", path: s.path }, label: "engines.blobs.store_delete" },
      { op: "blobsIgnore", args: { path: s.path }, label: "engines.blobs.ignore" },
      { op: "blobsUse", args: { path: s.path }, label: "engines.blobs.use" },
    ],
  }));
  const ask = askView(ctx, m, scan);
  // One warning marker for the whole part: an unfinished download or an unreadable manifest, or a failed action.
  const level: StatusLevel = scan.blocked || (m.outcome && !m.outcome.ok) ? "attention" : "ok";
  return {
    ...base, ask, level,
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
      stores, actions,
      models: scan.unused_models.map((u) => ({ tag: u.tag, sizeText: sizeText(u.bytes),
        remove: { op: "blobsAsk", args: { kind: "model", tag: u.tag }, label: "engines.blobs.remove_model", params: { tag: u.tag } } })),
      cut: scan.search_cut,
    },
  };
}

/** The open question for the remembered ask, with the size said once; null when none or when it no longer applies. */
function askView(ctx: TabContext, m: Memory, scan: BlobsScan): BlobsView["ask"] {
  const ask = m.ask;
  if (!ask) {
    return null;
  }
  const cancel: BlobsButton = { op: "blobsCancel", label: "engines.blobs.cancel" };
  const token = (data: BlobsPending): string | null => (ctx.oneClick ? ctx.oneClick(DO_KEY, data) : null);
  if (ask.what === "model") {
    const model = scan.unused_models.find((u) => u.tag === ask.tag);
    return model ? { say: { key: "engines.blobs.ask_model", params: { tag: model.tag, size: sizeText(model.bytes) } },
      confirm: { op: "blobsDo", label: "engines.blobs.remove_confirm", token: token({ kind: "blobs", ask }) }, cancel, alt: null } : null;
  }
  const store = ask.path ? storeOf(scan, ask.path) : null;
  // The size of what changes: the store's model folders, or the unused blobs of the store in use.
  const size = sizeText(ask.path ? store?.bytes : scan.orphan_bytes);
  if (ask.path && !store) {
    return null;
  }
  const confirmButton = (label: string): BlobsButton => ({ op: "blobsDo", label, token: token({ kind: "blobs", ask }) });
  if (ask.what === "delete" && ask.permanent) {
    // The Recycle Bin cannot take this: say plainly that Delete would be permanent and why, and offer Move to Folder.
    const reason = PERMANENT_REASONS.includes(ask.reason || "") ? ask.reason : "unknown";
    return { say: { key: `engines.blobs.ask_delete_permanent.${reason}`, params: { size } },
      confirm: confirmButton("engines.blobs.delete_confirm"), cancel,
      alt: { op: "blobsAsk", args: ask.path ? { kind: "move", path: ask.path } : { kind: "move" }, label: "engines.blobs.move" } };
  }
  return ask.what === "delete"
    ? { say: { key: "engines.blobs.ask_delete", params: { size } }, confirm: confirmButton("engines.blobs.trash_confirm"), cancel, alt: null }
    : { say: { key: "engines.blobs.ask_move", params: { size, folder: ask.dest || "" } }, confirm: confirmButton("engines.blobs.move_confirm"), cancel, alt: null };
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

/** Run the change the confirming click named. Called from the controller's confirm() with ctx.clicked true. */
export async function runBlobsPending(p: BlobsPending, ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  const ask = p.ask;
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
  if (outcome.ok) {
    // What was listed is out of date after a change: the list goes, the verdict stays, and a scan shows what is left.
    if (ask.what === "model" && m.scan) {
      m.scan = { ...m.scan, unused_models: m.scan.unused_models.filter((u) => u.tag !== ask.tag) };
    } else {
      m.scan = null;
    }
    ctx.requestCheck("engines", "unused files");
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
    // Keep: nothing changes; the list goes and the part says so.
    m.scan = null;
    m.ask = null;
    m.outcome = { text: t("Nothing was changed."), ok: true, logRef: null };
    ctx.refresh();
    return true;
  }
  if (op === "blobsAsk") {
    const kind = text(args, "kind");
    const path = text(args, "path");
    // A new click replaces any open question, so a refused one never leaves an older question standing.
    m.ask = null;
    if (kind === "model") {
      const tag = text(args, "tag");
      m.ask = tag && m.scan?.unused_models.some((u) => u.tag === tag) ? { what: "model", tag } : null;
    } else if ((kind === "delete" || kind === "move") && m.scan && (!path || storeOf(m.scan, path))) {
      if (kind === "move") {
        // The folder is chosen in VS Code's own picker, opened by this click; cancelling asks nothing.
        const dest = ctx.pickFile ? await ctx.pickFile({ title: t("Choose the folder to move the files to"), action: t("Move Here"), folders: true }) : null;
        m.ask = dest ? { what: "move", path, dest } : null;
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
    if (storeOf(m.scan, path) && path) {
      const outcome = await ctx.run({ label: t("Hiding a folder from the list"), script: "translate",
        args: ["engines", "blobs", "--ignore", path, "--format", "json"], log: "onFailure", resultInTab: true });
      if (outcome.ok && m.scan) {
        m.scan = { ...m.scan, stores: m.scan.stores.filter((s) => s.path.toLowerCase() !== path.toLowerCase()) };
      } else {
        settle(ctx, m, outcome);
      }
    }
    ctx.refresh();
    return true;
  }
  if (op === "blobsUse") {
    const path = text(args, "path");
    if (storeOf(m.scan, path) && path) {
      const outcome = await ctx.run({ label: t("Recording the Ollama model folder"), script: "translate",
        args: ["engines", "blobs", "--use", path, "--format", "json"], log: "onFailure", resultInTab: true });
      const doc = outcome.json as { folder?: string; steps?: string[]; command?: string } | null;
      if (outcome.ok && doc?.folder && Array.isArray(doc.steps) && doc.command && m.scan) {
        m.use = { folder: doc.folder, steps: doc.steps, command: doc.command };
        m.scan = { ...m.scan, configured_folder: doc.folder };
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
