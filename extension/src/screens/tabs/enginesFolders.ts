/*
 * Setup > Engine, "Folders and disk" rows (engine/model screen split plan W5, rules R1 and D1).
 *
 * Every folder the hub uses is one row: its plain name, its FULL path (the host links a path that exists, so it opens in
 * File Explorer; a missing folder stays plain text with a sentence saying what to do), how much it holds, how much room
 * its drive has, and the buttons that change it beside that path. No Change button stands without the path it changes.
 *
 *   - Ollama model folder: Change Folder / Use Default Folder set or clear the user's OLLAMA_MODELS themselves
 *     (`engines model-folder`, owner ruling D1). Reversible, so the click acts at once and the row offers Undo.
 *     Ollama reads the variable at its next start; the row's outcome line says so.
 *   - llama.cpp program and model folders: the existing Choose Folder / Use Default Folder / Move llama.cpp ops, sent
 *     with this card's id so their result is said on the row and not in the larger-model card (enginesLlamacpp.ts).
 *   - Tool data folder: Change Folder / Use Default Folder set or clear the `dataPath` setting. The default is a folder
 *     inside the Ollama model folder (never the system drive). When the old per-user folder on the system drive still
 *     holds files, its own row says so with the one button that moves them (`engines data-root --migrate`).
 *   - Hub logs and cache folders: shown with size and free space (Open is the path link itself).
 *
 * A row's warning (low space on the model drive) carries its fix, Change Folder, in the same row. No vscode import:
 * tested without VS Code.
 */
import * as os from "os";
import * as path from "path";
import { CliDataRoot, CliFolder, EnginesData } from "../../checks/kinds/engines";
import { TabContext } from "../tab";
import { LLAMA_FOLDERS_CARD, LlamaButton, LlamaView, llamaBusy, llamaFolderOutcome, llamaStatus } from "./enginesLlamacpp";

/** The card these rows live in (its run results and confirmations render here). */
export const FOLDERS_ANCHOR = "folderRows";
/** The ops this part handles. */
export const FOLDER_OPS = ["folderChange", "folderDefault", "folderUndo", "dataFolderChange", "dataFolderDefault", "dataMove"];
const KEY = "engines.folderRows";

/** A button of a row: an op, the string key of its label, and the op's arguments. */
export interface FolderButton { op: string; label: string; args?: Record<string, unknown> }

/** What one finished step says: the sentence, whether it worked, and the log when one was written. */
export interface FolderOutcome { text: string; ok: boolean; logRef: string | null }

/** One folder row. Strings are keys of dashboard/strings/engines.en.json except `outcome` (already worded). */
export interface FolderRow {
  id: string;
  /** String key of the folder's plain name. */
  label: string;
  /** The full path; null when the tool could not name one. */
  path: string | null;
  exists: boolean;
  /** "12.0 GB" or null (missing, or too large to total quickly). */
  size: string | null;
  /** Free space of the folder's drive, e.g. "420.0 GB", and the drive's name. */
  free: string | null;
  drive: string | null;
  /** String key of the plain sentence a missing folder shows (what it is and what to do); null when it exists. */
  missing: string | null;
  /** The row's one warning (key) with its fix among `buttons`; null when there is none. */
  warning: string | null;
  /** A neutral sentence beside the buttons (key and params): where a move would put the program. */
  note: { key: string; params: Record<string, string> } | null;
  buttons: FolderButton[];
  /** The last step's result on this row. */
  outcome: FolderOutcome | null;
  /** Undo of the last Change or Use Default on this row. */
  undo: FolderButton | null;
  busy: boolean;
}

/** The part's view. */
export interface FoldersView {
  rows: FolderRow[];
  /** "attention" while any row warns, else "ok". */
  level: "ok" | "attention";
}

/** What a model-folder run printed (`engines-model-folder.v1`), only the fields read here. */
interface ModelFolderDoc { ok?: unknown; code?: unknown; folder?: unknown; previous?: unknown; changed?: unknown }

/** What the part keeps between clicks. */
interface Memory {
  busy: boolean;
  outcome: FolderOutcome | null;
  /** The value Undo takes back and the one it restores (null: unset). */
  undo: { current: string | null; previous: string | null } | null;
  /** The last result of a data-folder step (Change, Use Default, Move); shown on the data rows. */
  data: FolderOutcome | null;
}

function mem(ctx: TabContext): Memory {
  const held = ctx.memory[KEY] as Memory | undefined;
  if (held) {
    return held;
  }
  const fresh: Memory = { busy: false, outcome: null, undo: null, data: null };
  ctx.memory[KEY] = fresh;
  return fresh;
}

/** An absolute Windows or POSIX path (a picker result is checked before it goes on a command line). */
const ABSOLUTE_PATH = /^(?:[a-zA-Z]:[\\/]|\/|\\\\)/;

/** Equal folders ignoring case and a trailing separator (Windows paths). */
function sameFolder(a: string | null | undefined, b: string | null | undefined): boolean {
  const norm = (s: string | null | undefined): string => (s || "").replace(/[\\/]+$/, "").toLowerCase();
  return norm(a) !== "" && norm(a) === norm(b);
}

/** The folder Ollama uses when nothing is set (its per-user default), for the Use Default Folder test. */
function ollamaDefaultFolder(): string {
  return path.join(os.homedir(), ".ollama", "models");
}

/** A row from the tool's reading of a folder (or just its path when an older tool read none). */
function baseRow(id: string, label: string, missing: string, read: CliFolder | undefined, fallbackPath: string | null): FolderRow {
  const p = read?.path ?? fallbackPath;
  const exists = read ? read.exists : !!p;
  return { id, label, path: p, exists, size: read?.size_text ?? null, free: read?.free_text ?? null, drive: read?.drive ?? null,
    // A folder that is missing is plain information with what to do, never a warning (no button can create it).
    missing: p && read && !read.exists ? missing : null,
    warning: null, note: null, buttons: [], outcome: null, undo: null, busy: false };
}

/** The llama.cpp button as a row button that reports on its own row. */
function inRow(b: LlamaButton): FolderButton {
  return { op: b.op, label: b.label, args: { ...(b.args as Record<string, unknown> | undefined), card: LLAMA_FOLDERS_CARD } };
}

/**
 * The rows, or an empty list before the first status. The llama.cpp rows come from the larger-model view's buttons so
 * the same rules decide when Use Default Folder and Move llama.cpp are offered.
 */
export function foldersView(ctx: TabContext, llama: LlamaView | null): FoldersView {
  const cli = ctx.check<EnginesData>("engines")?.data?.cli;
  const rows: FolderRow[] = [];
  if (!cli) {
    return { rows, level: "ok" };
  }
  const m = mem(ctx);
  const read = (id: string): CliFolder | undefined => cli.folders?.find((f) => f.id === id);
  const windows = cli.program_move?.windows === true;

  // Ollama's model folder: Change and Use Default act on the user variable (Windows), reversible with Undo.
  const store = baseRow("ollama_models", "engines.folderrow.ollama_models", "engines.folderrow.missing_ollama_models",
    read("ollama_models"), cli.disk.store);
  if (store.path) {
    if (windows) {
      store.buttons.push({ op: "folderChange", label: "engines.folder.change", args: { id: "ollama_models" } });
      if (!sameFolder(store.path, ollamaDefaultFolder())) {
        store.buttons.push({ op: "folderDefault", label: "engines.folderrow.use_default", args: { id: "ollama_models" } });
      }
    }
    // Low space is the one warning of this row and its fix, Change Folder, is among the row's buttons.
    if (cli.disk.low === true && windows) {
      store.warning = "engines.folderrow.low";
    }
    store.outcome = m.outcome;
    store.undo = m.undo ? { op: "folderUndo", label: "engines.folderrow.undo" } : null;
    store.busy = m.busy;
    rows.push(store);
  }

  // llama.cpp: one row when the program and the model files share a folder, else one row each.
  const s = llamaStatus(ctx);
  if (s?.folder) {
    const models = baseRow("llamacpp_models", "engines.folderrow.llamacpp_models", "engines.folderrow.missing_llamacpp",
      s.folders?.find((f) => f.id === "llamacpp_models"), s.folder);
    const programPath = s.program?.folder || null;
    const shared = !programPath || sameFolder(programPath, s.folder);
    const buttons = (llama?.folderButtons || []).map(inRow);
    const move = llama?.move ? inRow(llama.move.button) : null;
    models.buttons.push(...buttons);
    models.outcome = llamaFolderOutcome(ctx);
    models.busy = llamaBusy(ctx);
    if (shared) {
      models.label = "engines.folderrow.llamacpp_both";
      if (move) {
        models.buttons.push(move);
      }
      models.note = llama?.move?.note || null;
      rows.push(models);
    } else {
      rows.push(models);
      const program = baseRow("llamacpp_program", "engines.folderrow.llamacpp_program", "engines.folderrow.missing_llamacpp",
        s.folders?.find((f) => f.id === "llamacpp_program"), programPath);
      if (move) {
        program.buttons.push(move);
      }
      program.note = llama?.move?.note || null;
      program.busy = models.busy;
      rows.push(program);
    }
  }

  // The tool's data folder: Change Folder, and Use Default Folder while it is not the default.
  const root = cli.data_root;
  const data = read("hub_data");
  if (data) {
    const row = baseRow("hub_data", "engines.folderrow.hub_data", "engines.folderrow.missing_hub_data", data, root?.new ?? null);
    row.buttons.push({ op: "dataFolderChange", label: "engines.folder.change" });
    if (root && !sameFolder(root.new, root.default)) {
      row.buttons.push({ op: "dataFolderDefault", label: "engines.folderrow.use_default" });
    }
    row.outcome = m.data;
    row.busy = m.busy;
    rows.push(row);
  }
  // Files still in the old per-user folder on the system drive: one plain sentence and the button that moves them.
  if (root?.old && root.files > 0) {
    const old = baseRow("hub_data_old", "engines.folderrow.hub_data_old", "engines.folderrow.missing_hub_data", undefined, root.old);
    old.size = root.bytes_text;
    old.note = { key: "engines.folderrow.hub_data_old_note", params: { count: String(root.files), folder: root.new } };
    old.buttons.push({ op: "dataMove", label: "engines.folderrow.hub_data_move" });
    old.outcome = m.data;
    old.busy = m.busy;
    rows.push(old);
  }
  // The hub's own folders: facts only (the path link opens them).
  const logs = read("hub_logs");
  if (logs) {
    rows.push(baseRow("hub_logs", "engines.folderrow.hub_logs", "engines.folderrow.missing_hub_logs", logs, null));
  }
  const cache = read("hub_cache");
  if (cache) {
    rows.push(baseRow("hub_cache", "engines.folderrow.hub_cache", "engines.folderrow.missing_hub_cache", cache, null));
  }
  return { rows, level: rows.some((r) => r.warning) ? "attention" : "ok" };
}

/** The sentence of a refused model-folder step: what failed, why, and what to do (style guide 7.11). */
function refusal(ctx: TabContext, code: unknown, folder: string): string {
  switch (code) {
    case "not_absolute":
      return ctx.t("The model folder was not changed: {folder} is not a full path. Press Change Folder and choose the folder again.", { folder });
    case "not_supported":
      return ctx.t("The model folder was not changed: this can be set from here on Windows only. Set OLLAMA_MODELS in this system's environment settings, then restart Ollama.");
    case "changed":
      return ctx.t("Undo was not done: the saved model folder was changed after this. The current folder stays; press Change Folder to choose another.");
    default:
      return ctx.t("The model folder was not changed: Windows refused to save the setting. Close programs that edit environment settings, then press Change Folder again.");
  }
}

/** Run one `engines model-folder` step and record its sentence and Undo; the status is read again after it. */
async function runModelFolder(ctx: TabContext, args: string[], label: string,
  done: (doc: ModelFolderDoc) => string): Promise<void> {
  const m = mem(ctx);
  m.busy = true;
  m.outcome = null;
  ctx.refresh();
  let outcome: Awaited<ReturnType<TabContext["run"]>>;
  try {
    outcome = await ctx.run({ label, script: "translate", args: ["engines", "model-folder", ...args, "--format", "json"],
      log: "onFailure", resultInTab: true });
  } catch (err) {
    // A rejected run used to leave busy true, so every later folder click was dropped silently (handleFolderOp). Busy is
    // always released here and the failure is said in this row, with what to do.
    m.busy = false;
    m.outcome = { text: ctx.t("The model folder was not changed: the step could not run ({reason}). Press the button again; if it keeps failing, restart the window.",
      { reason: err instanceof Error ? err.message : String(err) }), ok: false, logRef: null };
    ctx.refresh();
    return;
  }
  m.busy = false;
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as ModelFolderDoc;
  const folder = typeof doc.folder === "string" ? doc.folder : "";
  const ok = outcome.ok && doc.ok === true;
  m.outcome = { text: ok ? done(doc) : refusal(ctx, doc.code, folder), ok, logRef: !ok && outcome.log ? ctx.ref(outcome.log) : null };
  // Undo only when the value really changed; an unchanged value has nothing to take back. A later Undo or a
  // refusal ends the offer (the old value is gone or owned by a newer choice).
  // A failed Undo that Windows refused stays offered (another try can work); one refused because a newer value owns the
  // setting ends, since it could only refuse again.
  const wasUndo = args.includes("--undo");
  m.undo = ok && doc.changed === true && !wasUndo
    ? { current: typeof doc.folder === "string" && doc.folder ? doc.folder : null,
      previous: typeof doc.previous === "string" && doc.previous ? doc.previous : null }
    : wasUndo && !ok && doc.code !== "changed" ? m.undo : null;
  ctx.requestCheck("engines", "Ollama model folder");
  ctx.requestCheck("settings", "Ollama model folder");
  ctx.refresh();
}

/** Change Folder: VS Code's folder picker on this click only, then the variable is saved at once. */
async function change(ctx: TabContext, current: string | null): Promise<void> {
  const m = mem(ctx);
  if (!ctx.pickFile) {
    // The picker exists only inside VS Code; the sentence says where to go.
    m.outcome = { text: ctx.t("The folder picker is not available here. Open Saropa Translate in VS Code to choose the folder."), ok: false, logRef: null };
    ctx.refresh();
    return;
  }
  const chosen = await ctx.pickFile({ title: ctx.t("Choose the folder for Ollama's models"), action: ctx.t("Use This Folder"),
    folders: true, folder: current || undefined });
  if (!chosen) {
    // Cancelled: the click still ends in a visible line.
    m.outcome = { text: ctx.t("No folder chosen. Nothing changed."), ok: true, logRef: null };
    ctx.refresh();
    return;
  }
  if (!ABSOLUTE_PATH.test(chosen)) {
    m.outcome = { text: refusal(ctx, "not_absolute", chosen), ok: false, logRef: null };
    ctx.refresh();
    return;
  }
  await runModelFolder(ctx, ["--set", chosen], ctx.t("Setting the Ollama model folder"),
    (doc) => (doc.changed === true
      ? ctx.t("Ollama's model folder is now {folder}. Ollama uses it after it restarts; models already downloaded stay in the old folder.", { folder: chosen })
      : ctx.t("{folder} was already Ollama's model folder. Nothing changed.", { folder: chosen })));
}

/** What `engines data-root --migrate` printed (`engines-data-root.v1`), only the fields read here. */
interface DataRootDoc { moved?: unknown; files?: unknown; left?: unknown; old?: unknown; new?: unknown }

/** Move the old per-user folder's files to the data folder, and say the result on the data rows (paths clickable). */
async function moveOldData(ctx: TabContext, root: CliDataRoot): Promise<void> {
  const m = mem(ctx);
  m.busy = true;
  m.data = null;
  ctx.refresh();
  let outcome: Awaited<ReturnType<TabContext["run"]>>;
  try {
    outcome = await ctx.run({ label: ctx.t("Moving the tool's data folder"), script: "translate",
      args: ["engines", "data-root", "--migrate", "--format", "json"], log: "onFailure", resultInTab: true });
  } catch (err) {
    m.busy = false;
    m.data = { text: ctx.t("The files were not moved: the step could not run ({reason}). Press Move Files again; if it keeps failing, restart the window.",
      { reason: err instanceof Error ? err.message : String(err) }), ok: false, logRef: null };
    ctx.refresh();
    return;
  }
  m.busy = false;
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as DataRootDoc;
  const left = Array.isArray(doc.left) ? doc.left.length : 0;
  const moved = typeof doc.moved === "number" ? doc.moved : 0;
  let text: string;
  if (!outcome.ok) {
    text = ctx.t("The files were not moved: the step stopped before finishing. Nothing was deleted. Press Move Files again.");
  } else if (left > 0) {
    // Locked files stay in the old folder (another program has them open); the same button moves them next time.
    text = ctx.t("{moved} files moved to {folder}. {left} files are in use and stayed in {old}. Close the programs that use them, then press Move Files again.",
      { moved: String(moved), left: String(left), folder: root.new, old: root.old ?? "" });
  } else {
    text = ctx.t("{moved} files moved to {folder}. Nothing is left in {old}.", { moved: String(moved), folder: root.new, old: root.old ?? "" });
  }
  m.data = { text, ok: outcome.ok && left === 0, logRef: !outcome.ok && outcome.log ? ctx.ref(outcome.log) : null };
  ctx.requestCheck("engines", "Tool data folder");
  ctx.refresh();
}

/** Save the data folder setting (a folder, or null for the default) and say what changed. */
async function setData(ctx: TabContext, folder: string | null, done: string): Promise<void> {
  const m = mem(ctx);
  if (!ctx.setDataFolder) {
    m.data = { text: ctx.t("The data folder cannot be changed here. Open Saropa Translate in VS Code and use Change Folder."), ok: false, logRef: null };
    ctx.refresh();
    return;
  }
  m.busy = true;
  ctx.refresh();
  const ok = await ctx.setDataFolder(folder);
  m.busy = false;
  m.data = ok ? { text: done, ok: true, logRef: null }
    : { text: ctx.t("The data folder was not changed: VS Code could not save the setting. Fix the settings file rights, then press Change Folder again."), ok: false, logRef: null };
  // Everything that reads the data folder runs again once the setting is saved.
  ctx.requestCheck("engines", "Tool data folder");
  ctx.refresh();
}

/** The data-folder ops: Change Folder (picker on this click), Use Default Folder, Move Files. */
async function handleDataOp(op: string, ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  const root = ctx.check<EnginesData>("engines")?.data?.cli?.data_root;
  // One thing at a time, and nothing without the status that names the folders.
  if (m.busy || !root) {
    ctx.refresh();
    return;
  }
  if (op === "dataMove") {
    await moveOldData(ctx, root);
  } else if (op === "dataFolderDefault") {
    await setData(ctx, null, ctx.t("The data folder is back to its default, {folder}. Files already in the old folder stay there until moved.", { folder: root.default }));
  } else {
    const chosen = ctx.pickFile
      ? await ctx.pickFile({ title: ctx.t("Choose the folder for the tool's data"), action: ctx.t("Use This Folder"), folders: true, folder: root.new })
      : null;
    if (!chosen) {
      // Cancelled (or no picker here): the click still ends in a visible line.
      m.data = { text: ctx.t("No folder chosen. Nothing changed."), ok: true, logRef: null };
      ctx.refresh();
    } else if (!ABSOLUTE_PATH.test(chosen)) {
      m.data = { text: ctx.t("The data folder was not changed: {folder} is not a full path. Press Change Folder and choose the folder again.", { folder: chosen }), ok: false, logRef: null };
      ctx.refresh();
    } else {
      await setData(ctx, chosen, ctx.t("The data folder is now {folder}. Files already in the old folder stay there until moved.", { folder: chosen }));
    }
  }
}

/** Handle one of this part's ops; false when *op* is not one of them. */
export async function handleFolderOp(op: string, _args: unknown, ctx: TabContext): Promise<boolean> {
  if (!FOLDER_OPS.includes(op)) {
    return false;
  }
  // The data-folder ops work on every system (a setting, not the Windows variable), so they come before that gate.
  if (op === "dataFolderChange" || op === "dataFolderDefault" || op === "dataMove") {
    await handleDataOp(op, ctx);
    return true;
  }
  const m = mem(ctx);
  const cli = ctx.check<EnginesData>("engines")?.data?.cli;
  // One thing at a time, and only on Windows (the only place the variable can be saved): a stale click redraws.
  if (m.busy || !cli || cli.program_move?.windows !== true) {
    ctx.refresh();
    return true;
  }
  if (op === "folderChange") {
    await change(ctx, cli.disk.store);
  } else if (op === "folderDefault") {
    await runModelFolder(ctx, ["--default"], ctx.t("Using the default Ollama model folder"),
      (doc) => (doc.changed === true
        ? ctx.t("Ollama's model folder is back to its default. Ollama uses it after it restarts; models already downloaded stay in the old folder.")
        : ctx.t("Ollama's model folder was already the default. Nothing changed.")));
  } else if (m.undo) {
    const { current, previous } = m.undo;
    await runModelFolder(ctx, ["--undo", current ?? "", previous ?? ""], ctx.t("Undoing the model folder change"),
      () => (previous ? ctx.t("Undone. Ollama's model folder is {folder} again after Ollama restarts.", { folder: previous })
        : ctx.t("Undone. Ollama's model folder is back to its default after Ollama restarts.")));
  } else {
    ctx.refresh();
  }
  return true;
}

/** Fix (audit G4): a failed click must not leave the folders card busy; the failure hook of the tab calls this. */
export function releaseFoldersBusy(ctx: TabContext): void {
  mem(ctx).busy = false;
}
