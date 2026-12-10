/*
 * Setup > Engine, "Larger model on this card" (PLAN_qwen4_llamacpp_8gb.md task 3): one card under the model table.
 *
 * It is the model's only card: when the model list also holds the same model as an Ollama tag (same registry id), that
 * row leaves the list and is drawn in this card as the second way to run it, under one name. The way recommended for
 * this PC comes first: the whole model in Ollama when the card holds it, else split through llama.cpp.
 *
 * Qwen4-35B-A3B does not fit an 8 GB card as one Ollama model, but runs split across card, system memory and disk
 * through the hub's own llama.cpp server. The card shows what this PC can run (`llamacpp status`, read by the engines
 * check), and the one next step as its button, in order:
 *   - Install llama.cpp / Update llama.cpp (download from the llama.cpp release; inline confirmation, owner go-ahead);
 *   - Download Model, {size} (the model files from Hugging Face; inline confirmation, owner go-ahead);
 *   - Use This Model (the engine model setting, for every language; applies on the click, with Stop Using beside it).
 * Stop Using stays offered whenever the setting names the model; chosen but not ready (files not found after a folder
 * change, llama.cpp missing) is a warning that says so, with the install step or Stop Using as its fix.
 * The card says which folder llama.cpp and the model files are in (once when they share it). Choose Folder… (VS
 * Code's folder picker) changes it and Use Default Folder undoes a choice; both apply on the click, take the installed
 * llama.cpp along (`llamacpp folder`), move no model files and download nothing; a program that could not follow is
 * said in the card (or, when the tool recorded it, by the status with its fix).
 * llama.cpp installed elsewhere gets Move llama.cpp (`llamacpp move`), neutral until a move has failed; a failed move
 * is a warning with that button as its fix. Old files a move could not remove are a warning with Remove Old Copy,
 * offered only once llama.cpp is in its folder (before that, the click would run a move, not a removal).
 * A drive that is not NVMe, or without room for the download, is a warning in the same card with Choose Folder… as
 * its fix (style guide 7.11); without room the Download button is left out, since it could only be refused.
 * With a chosen folder, model files (or a started download) used from another folder are a warning that names that
 * folder once, with Choose Folder… / Use Default Folder as its fix.
 * A PC with no card the model can use shows no card at all.
 *
 * Every word the screen shows is a key of dashboard/strings/engines.en.json; run labels and confirmations go
 * through ctx.t. No vscode import: tested without VS Code.
 */
import { CliLlama, EnginesData } from "../../checks/kinds/engines";
import { StatusLevel } from "../status";
import { ConfirmRequest, TabContext } from "../tab";

/** The card's anchor: its run bar, confirmation and results render here. */
export const LLAMA_ANCHOR = "llamacpp";
/** The slot of the card's Ollama way: its downloads, removals and license report under their own buttons. */
export const LLAMA_OLLAMA_ANCHOR = "llamacppOllama";
/** The ops this part handles. */
export const LLAMA_OPS = ["llamaInstall", "llamaDownload", "llamaUse", "llamaStop", "llamaFolder", "llamaDefaultFolder", "llamaMove",
  "llamaQuant", "llamaQuantAuto"];
const KEY = "engines.llamacpp";
/** The engine setting that names the model for every language (C15, catalog row B37). */
const MODEL_PATH = "shared.engine.model";

/** True for a model id the hub runs through its own llama.cpp server (hub.engines.llamacpp.catalog SUFFIX). */
export function isLlamaTag(tag: string): boolean {
  return /@llama\.cpp$/i.test(tag);
}

/** The command that makes *model* the engine's model, or goes back to the model table's choice for null. */
export function llamaUseArgs(model: string | null): string[] {
  return ["settings", "set", "shared", MODEL_PATH, JSON.stringify(model)];
}

/** A button: its op, its string key and its words. */
export interface LlamaButton { op: string; label: string; params?: Record<string, string | number> }

/** What the card needs of a row of the model table (engines.ts ModelRow). */
export interface OllamaRow { tag: string; modelId: string; version: string; fits: boolean | null; license: string | null }

/** The same model as an Ollama tag, drawn in this card instead of in the model list. */
export interface LlamaOllamaWay { tag: string; license: string | null }

/** The view of the card. */
export interface LlamaView {
  /** The model's one name: the model list's version when the list has the model, else the runner's own name. */
  name: string;
  /** The Ollama way of the same model, or null when the model list has none. */
  ollama: LlamaOllamaWay | null;
  /** The way to run it on this PC. */
  recommended: "split" | "ollama";
  /** The PC line: card name and size, system memory. */
  pc: { card: string; cardGb: number | null; ramGb: number | null };
  /** The quant this PC runs: its download size, memory need and expert layers kept in memory. */
  quant: { name: string; downloadGb: number; ramGb: number; layers: number; downloaded: boolean };
  /** llama-server build read (null: none), the minimum, and whether the program is on disk at all. */
  server: { build: number | null; min: number; found: boolean };
  /** Where llama.cpp and the model files are or go, one line per folder; empty from a tool that names none. */
  places: LlamaPlace[];
  /** What a move still needs; null when llama.cpp is where it belongs. */
  move: LlamaMove | null;
  /** String key of the drive speed warning, or null for NVMe or an unknown drive. */
  diskWarning: string | null;
  /** The warning that the folder's drive cannot take the download, or null. */
  room: { key: string; params: { need: string; free: string } } | null;
  /**
   * The warning that the model files (or a started download) are used from another folder than the chosen one, naming
   * that folder once; its fix is Choose Folder… / Use Default Folder in `folderButtons`. Null otherwise.
   */
  elsewhere: { key: string; params: { folder: string } } | null;
  /** Choose Folder… (the fix of both drive warnings), then Use Default Folder while a folder is chosen. */
  folderButtons: LlamaButton[];
  inUse: boolean;
  /**
   * The model is chosen for translating but not ready here (files not found, llama.cpp missing or old): the warning
   * and its fix button (the install step, or Stop Using); null otherwise.
   */
  notReady: { key: string; params: Record<string, string>; button: LlamaButton } | null;
  /** The next step's button, or null when the model is in use. */
  step: LlamaButton | null;
  /** Stop Using, whenever the engine setting names this model (ready or not). */
  stop: LlamaButton | null;
  busy: boolean;
  /** The last install, download or setting change. */
  outcome: LlamaOutcome | null;
  level: StatusLevel | "neutral";
  /**
   * The model sizes to pick from (owner: "show many options that suit the environment"): `fit` lists every size this
   * PC can hold, best first; `tooBig` the sizes it cannot, drawn folded. `auto` is true while the size is chosen
   * automatically, else the row offers Choose Automatically.
   */
  sizes: { fit: LlamaSize[]; tooBig: LlamaSize[]; auto: boolean };
  /**
   * The chosen size does not fit the free memory now: needed vs free (GB) and its fix in the same card, the best
   * smaller size that fits now (button) or, when none does, the sentence to close apps. Null otherwise.
   */
  memory: { need: string; free: string; smaller: LlamaButton | null } | null;
}

/** One model size as the picker shows it; every memory figure is an estimate (the tool's fit rule). */
export interface LlamaSize {
  quant: string;
  downloadGb: number;
  /** The download size was checked against the repository's file list; otherwise it is the list's figure. */
  downloadVerified: boolean;
  /** Free memory a load needs now, GB (estimate); null from an older tool. */
  needGb: number | null;
  /** True / false against the free memory now; null when free memory was not read. */
  fitsNow: boolean | null;
  downloaded: boolean;
  chosen: boolean;
  /** A 1-2 bit size: lower quality, said in words (the list's own quality notes are unchecked, so never shown). */
  small: boolean;
  /** Use This Size (sets the size); null for the chosen one. */
  pick: LlamaButton | null;
}

/** One folder line: its sentence's string key and the path shown after it. */
export interface LlamaPlace { key: string; path: string }

/**
 * llama.cpp outside its folder, or old files left behind: the sentences (an optional warning, an optional note naming
 * a destination no folder line shows) and the button that clears it.
 */
export interface LlamaMove {
  warning: { key: string; params: Record<string, string> } | null;
  note: { key: string; params: Record<string, string> } | null;
  button: LlamaButton;
}

/** The tool's sentence, whether the step worked, and its log: the token behind Open Log and the full path shown. */
export interface LlamaOutcome { text: string; ok: boolean; logRef: string | null; logPath: string | null }

/** What the part keeps between clicks. */
interface Memory {
  busy: boolean;
  outcome: LlamaOutcome | null;
}

/** What a confirmation click carries back (kept by the host, never sent to the screen). */
export interface LlamaPending { kind: "llamacpp"; act: "install" | "download"; quant: string | null }

/** True for this part's pending data. */
export function isLlamaPending(p: unknown): p is LlamaPending {
  return !!p && typeof p === "object" && (p as { kind?: unknown }).kind === "llamacpp";
}

function mem(ctx: TabContext): Memory {
  const held = ctx.memory[KEY] as Memory | undefined;
  if (held) {
    return held;
  }
  const fresh: Memory = { busy: false, outcome: null };
  ctx.memory[KEY] = fresh;
  return fresh;
}

/** The runner's status from the engines check, or null. */
export function llamaStatus(ctx: TabContext): CliLlama | null {
  const r = ctx.check<EnginesData>("engines");
  return r?.data?.llamacpp || null;
}

/** "32.0 GB" style size for a label. */
function gb(n: number): string {
  return `${n.toFixed(1)} GB`;
}

/** The card's next step for a status (null when the model is ready and in use). */
function stepFor(s: CliLlama, quant: string, size: number): LlamaButton | null {
  switch (s.next) {
    case "install":
      return { op: "llamaInstall", label: "engines.llamacpp.install" };
    case "upgrade":
      return { op: "llamaInstall", label: "engines.llamacpp.upgrade", params: { min: s.server.min_build } };
    case "download":
      return { op: "llamaDownload", label: "engines.llamacpp.download", params: { quant, size: gb(size) } };
    default:
      return s.in_use ? null : { op: "llamaUse", label: "engines.llamacpp.use" };
  }
}

/** The warning that the download does not fit where it would go; null once downloaded or when it fits. */
function roomFor(s: CliLlama, downloaded: boolean): LlamaView["room"] {
  // An older tool reports no `enough`: nothing is claimed then.
  if (downloaded || s.disk.enough !== false) {
    return null;
  }
  const free = s.disk.free_gb;
  return { key: free === null ? "engines.llamacpp.room_unknown" : "engines.llamacpp.room_short",
    params: { need: gb(s.disk.need_gb ?? 0), free: free === null ? "" : gb(free) } };
}

/** The folder buttons: Choose Folder… always, Use Default Folder only while a folder is chosen. */
function folderButtons(s: CliLlama): LlamaButton[] {
  // A tool that names no folder has no `llamacpp folder` command either.
  if (!s.folder) {
    return [];
  }
  const choose: LlamaButton = { op: "llamaFolder", label: "engines.llamacpp.choose_folder" };
  return s.folder_source === "setting" ? [choose, { op: "llamaDefaultFolder", label: "engines.llamacpp.default_folder" }] : [choose];
}

/**
 * The warning that the files are used from another folder than the chosen one, or null.
 *
 * Fix: after Choose Folder… a copy found in an older noted folder was loaded with no word, so the person believed the
 * chosen folder was in use. Only for a chosen folder: without one, files are used where they are by design and the
 * folder line says where.
 */
function elsewhereFor(s: CliLlama, downloaded: boolean): LlamaView["elsewhere"] {
  // An older tool sends no `files_elsewhere`: nothing is claimed then.
  if (!s.folder || s.folder_source !== "setting" || s.files_elsewhere !== true) {
    return null;
  }
  return { key: downloaded ? "engines.llamacpp.files_elsewhere" : "engines.llamacpp.download_elsewhere",
    params: { folder: s.folder } };
}

/**
 * The folder lines: one when llama.cpp and the model files share a folder, so no path is said twice. While the
 * files are used from another folder than the chosen one, the warning names that folder and only llama.cpp's
 * line stays.
 */
function placesFor(s: CliLlama, downloaded: boolean, elsewhere: boolean): LlamaPlace[] {
  if (!s.folder) {
    return [];
  }
  const p = s.program;
  // The model files' folder is said once, in the warning; llama.cpp keeps its own line.
  if (elsewhere) {
    return p ? [{ key: p.found ? "engines.llamacpp.program_here" : "engines.llamacpp.program_next", path: p.folder }] : [];
  }
  const model: LlamaPlace = { key: downloaded ? "engines.llamacpp.folder_here" : "engines.llamacpp.folder_next", path: s.folder };
  // An older tool says nothing about the program's folder.
  if (!p) {
    return [model];
  }
  if (p.folder === s.folder) {
    const key = p.found ? (downloaded ? "engines.llamacpp.both_here" : "engines.llamacpp.both_next")
      : (downloaded ? "engines.llamacpp.both_program_next" : "engines.llamacpp.both_planned");
    return [{ key, path: s.folder }];
  }
  return [{ key: p.found ? "engines.llamacpp.program_here" : "engines.llamacpp.program_next", path: p.folder }, model];
}

/** The sentence of each failed move the tool records; anything else reads as the general failure. */
const MOVE_FAILED: Record<string, string> = {
  running: "engines.llamacpp.move_failed.running",
  processes_unknown: "engines.llamacpp.move_failed.processes_unknown",
  room: "engines.llamacpp.move_failed.room",
  occupied: "engines.llamacpp.move_failed.occupied",
  failed: "engines.llamacpp.move_failed.failed",
};

/** What a move still needs, or null when llama.cpp is where it belongs and nothing old is left. */
function moveFor(s: CliLlama): LlamaMove | null {
  const p = s.program;
  if (!p) {
    return null;
  }
  const button: LlamaButton = { op: "llamaMove", label: "engines.llamacpp.move" };
  // The destination is named only when no folder line shows it.
  const where = p.target === s.folder ? null : { key: "engines.llamacpp.move_target", params: { target: p.target } };
  if (p.elsewhere && p.error) {
    const e = p.error;
    return { button, note: where, warning: { key: MOVE_FAILED[e.code] || MOVE_FAILED.failed,
      params: { detail: e.detail || e.code, need: gb(e.need_gb ?? 0), free: gb(e.free_gb ?? 0) } } };
  }
  // Fix (review): Remove Old Copy showed while llama.cpp itself was still outside its folder, and its click ran
  // `llamacpp move`, which then copied the whole program instead of removing anything. Old files are offered for
  // removal only once the program is where it belongs (the move's own cleanup, `move` with nothing to move); until
  // then the card offers Move llama.cpp below, and after the move the old copies are offered here.
  if (p.leftover && !p.elsewhere) {
    // Every folder still holding old files is named (fix: only the last move's folder was kept and shown).
    const olds = p.leftovers && p.leftovers.length ? p.leftovers : [p.leftover];
    return { button: { op: "llamaMove", label: "engines.llamacpp.remove_old" }, note: null,
      warning: { key: "engines.llamacpp.leftover", params: { old: olds.join("; ") } } };
  }
  // Not tried yet: an offer, not a warning.
  return p.elsewhere ? { button, warning: null, note: where || { key: "engines.llamacpp.move_offer", params: {} } } : null;
}

/**
 * The warning for a model the engine setting names that is not ready here, with its fix: the install step when
 * llama.cpp is missing or old, else Stop Using (model files not found: the sentence says they stay where they were
 * downloaded and that Choose Folder… can point at them again).
 */
function notReadyFor(s: CliLlama, step: LlamaButton | null, stop: LlamaButton): LlamaView["notReady"] {
  if (s.next === "install" || s.next === "upgrade") {
    return { key: "engines.llamacpp.in_use_no_program", params: {}, button: step || stop };
  }
  return { key: "engines.llamacpp.in_use_no_files", params: { folder: s.folder || "" }, button: stop };
}

/** The picker rows: every size this PC holds, then the ones too big for it (folded on the screen). */
function sizesFor(s: CliLlama): LlamaView["sizes"] {
  const rows = s.quants.map((q): LlamaSize & { fits: boolean } => ({
    quant: q.quant, downloadGb: q.download_gb, downloadVerified: q.download_verified === true,
    needGb: typeof q.need_now_gb === "number" ? q.need_now_gb : null,
    fitsNow: q.fits_now === true ? true : q.fits_now === false ? false : null,
    downloaded: q.downloaded, chosen: q.chosen, small: q.small === true, fits: q.fits,
    // The chosen size needs no button; any other is one click away (download is offered once it is chosen).
    pick: q.chosen ? null : { op: "llamaQuant", label: "engines.llamacpp.size.use", params: { quant: q.quant } },
  }));
  const strip = ({ fits: _fits, ...row }: LlamaSize & { fits: boolean }): LlamaSize => row;
  // A size the PC cannot hold stays reachable (folded), and the chosen one is never folded away.
  return { fit: rows.filter((r) => r.fits || r.chosen).map(strip), tooBig: rows.filter((r) => !r.fits && !r.chosen).map(strip),
    auto: s.quant_source !== "setting" };
}

/**
 * The warning that the chosen size does not fit the free memory now, with its fix (null when it fits or is unknown).
 * Fix (owner: "again not useful errors"): the load refused with two numbers and nothing to do; the card now says it
 * before any run, and offers the best smaller size that fits now (on this PC first) as one click.
 */
function memoryFor(s: CliLlama): LlamaView["memory"] {
  const index = s.quants.findIndex((q) => q.chosen);
  const q = index >= 0 ? s.quants[index] : null;
  if (!q || q.fits_now !== false) {
    return null;
  }
  const rest = s.quants.slice(index + 1).filter((r) => r.fits_now === true);
  const smaller = rest.find((r) => r.downloaded) || rest[0] || null;
  return { need: gb(q.need_now_gb ?? 0), free: gb(s.ram.free_gb ?? 0),
    // Named by its download size (style guide 3.3: never the file code); the quant rides along for the op only.
    smaller: smaller ? { op: "llamaQuant", label: "engines.llamacpp.size.use_smaller",
      params: { quant: smaller.quant, size: smaller.download_gb.toFixed(1) } } : null };
}

/** The card's view, or null when this PC cannot run any quant (no card, too little memory) or the tool has no status. */
export function llamaView(ctx: TabContext, rows: readonly OllamaRow[] = []): LlamaView | null {
  const s = llamaStatus(ctx);
  const q = s?.quants.find((r) => r.chosen) || null;
  // Nothing to offer: no quant fits this PC, so the card would only say "no"; the model table already lists Qwen4 as too big.
  if (!s || s.next === "no_fit" || !q) {
    return null;
  }
  const m = mem(ctx);
  // Matched by registry id, never by name. A tool that sends no id merges nothing, so no row can go missing.
  const row = (s.registry_id && rows.find((r) => r.modelId === s.registry_id)) || null;
  const diskWarning = s.disk.warning === "hdd" ? "engines.llamacpp.slow_hdd" : s.disk.warning === "not_nvme" ? "engines.llamacpp.slow_ssd" : null;
  const room = roomFor(s, q.downloaded);
  const step = stepFor(s, q.quant, q.download_gb);
  const chosen = !!s.in_use;
  const inUse = chosen && s.next === "ready";
  const failed = !!m.outcome && !m.outcome.ok;
  const move = moveFor(s);
  const elsewhere = elsewhereFor(s, q.downloaded);
  // Fix: after Choose Folder… or Use Default Folder a chosen model whose files were not found read as merely not
  // downloaded, with no word and no Stop Using, while every translation with it would fail.
  const stop: LlamaButton | null = chosen ? { op: "llamaStop", label: "engines.llamacpp.stop" } : null;
  const notReady = stop && !inUse ? notReadyFor(s, step, stop) : null;
  const memory = memoryFor(s);
  return {
    name: row ? row.version : s.name,
    ollama: row ? { tag: row.tag, license: row.license } : null,
    // A card that holds the whole model runs it faster than a split; unknown fit claims nothing for Ollama.
    recommended: row?.fits === true ? "ollama" : "split",
    pc: { card: s.card.name || "", cardGb: s.card.total_gb, ramGb: s.ram.total_gb },
    quant: { name: q.quant, downloadGb: q.download_gb, ramGb: q.ram_need_gb, layers: q.n_cpu_moe, downloaded: q.downloaded },
    server: { build: s.server.build, min: s.server.min_build, found: !!s.server.found },
    places: placesFor(s, q.downloaded, elsewhere !== null),
    move,
    diskWarning,
    room,
    elsewhere,
    folderButtons: folderButtons(s),
    inUse,
    notReady,
    // A download that could only be refused is not offered: Choose Folder… is the step then.
    step: room && step?.op === "llamaDownload" ? null : step,
    stop,
    busy: m.busy,
    outcome: m.outcome,
    // An optional offer is neutral (never counted); a slow drive, a failed step, a chosen model that is not ready or
    // files used from another folder than the chosen one is a warning with its fix here.
    level: diskWarning || room || failed || move?.warning || notReady || elsewhere || memory ? "attention" : inUse ? "ok" : "neutral",
    sizes: sizesFor(s),
    memory,
  };
}

/** The confirmation of Install or Download, naming what will be downloaded and where (style guide 7.3 and 7.4). */
function confirmRequest(ctx: TabContext, act: "install" | "download"): ConfirmRequest | null {
  const s = llamaStatus(ctx);
  const q = s?.quants.find((r) => r.chosen);
  if (!s || !q) {
    return null;
  }
  if (act === "install") {
    return { anchor: LLAMA_ANCHOR, action: ctx.t("Install llama.cpp"),
      text: ctx.t("Download the latest llama.cpp release for this graphics card from GitHub and install it for this tool. Nothing else on this PC changes."),
      data: { kind: "llamacpp", act, quant: null } satisfies LlamaPending };
  }
  return { anchor: LLAMA_ANCHOR, action: ctx.t("Download {quant}", { quant: q.quant }),
    // The folder is named once, in the card above the question.
    text: ctx.t("Download {size} of model files ({quant}) from Hugging Face. A stopped download continues where it stopped.",
      { size: gb(q.download_gb), quant: q.quant }),
    data: { kind: "llamacpp", act, quant: q.quant } satisfies LlamaPending };
}

/** An outcome with its log, when one was written, both as the Open Log token and as the path in words. */
function logged(ctx: TabContext, text: string, ok: boolean, log: string | null): LlamaOutcome {
  return { text, ok, logRef: log ? ctx.ref(log) : null, logPath: log };
}

/** Save the engine model setting (Use This Model, Stop Using) and read the status again. */
async function setModel(ctx: TabContext, model: string | null): Promise<void> {
  const m = mem(ctx);
  m.busy = true;
  m.outcome = null;
  ctx.refresh();
  const outcome = await ctx.run({ label: model ? ctx.t("Choosing the larger model") : ctx.t("Going back to the model table's choice"),
    script: "translate", args: llamaUseArgs(model), log: "onFailure", resultInTab: true });
  m.busy = false;
  // A saved setting needs no line; a refused one says why and where its log is.
  m.outcome = outcome.ok ? null : logged(ctx, outcome.message || outcome.summary, false, outcome.log);
  ctx.requestCheck("engines", "llama.cpp model choice");
  ctx.refresh();
}

/** The command that stores the chosen model size (null: back to the automatic choice). */
export function llamaQuantArgs(quant: string | null): string[] {
  return ["llamacpp", "quant", ...(quant === null ? ["--default"] : ["--set", quant]), "--format", "json"];
}

/**
 * Use This Size / Choose Automatically: store the size (a setting: no download, no model run, applies on the click),
 * then read the status again, which offers Download when the size is not on this PC.
 */
async function saveQuant(ctx: TabContext, quant: string | null): Promise<void> {
  const m = mem(ctx);
  m.busy = true;
  m.outcome = null;
  ctx.refresh();
  const outcome = await ctx.run({ label: quant ? ctx.t("Choosing the size {quant}", { quant }) : ctx.t("Choosing the size automatically"),
    script: "translate", args: llamaQuantArgs(quant), log: "onFailure", resultInTab: true });
  m.busy = false;
  // The list shows the new choice, so only a refusal gets a line.
  m.outcome = outcome.ok ? null : logged(ctx, outcome.message || outcome.summary, false, outcome.log);
  ctx.requestCheck("engines", "llama.cpp size");
  ctx.refresh();
}

/** The command that brings llama.cpp into its folder, or removes the old copy a move left. */
export const LLAMA_MOVE_ARGS = ["llamacpp", "move", "--format", "json"];

/** Move llama.cpp (a local copy: no download, no go-ahead) and read the status again. */
async function moveProgram(ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  m.busy = true;
  m.outcome = null;
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Moving llama.cpp"), script: "translate", args: LLAMA_MOVE_ARGS,
    log: "onFailure", resultInTab: true });
  m.busy = false;
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as { recorded?: unknown; summary?: unknown };
  // A failure the tool noted comes back with the status, with its fix: saying it here too would say it twice.
  const text = typeof doc.summary === "string" && doc.summary ? doc.summary : outcome.message || outcome.summary;
  m.outcome = outcome.ok || doc.recorded === true ? null : logged(ctx, text, false, outcome.log);
  ctx.requestCheck("engines", "llama.cpp move");
  ctx.refresh();
}

/** The arguments that store the llama.cpp folder (null: back to the default). */
export function llamaFolderArgs(folder: string | null): string[] {
  return ["llamacpp", "folder", ...(folder === null ? ["--default"] : ["--set", folder]), "--format", "json"];
}

/** Save the model files' folder and read the status again; a refusal is said in the card. */
async function saveFolder(ctx: TabContext, folder: string | null): Promise<void> {
  const m = mem(ctx);
  m.busy = true;
  // An earlier line (a download refused for room) is about the old folder.
  m.outcome = null;
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Saving the llama.cpp folder"), script: "translate",
    args: llamaFolderArgs(folder), log: "onFailure", resultInTab: true });
  m.busy = false;
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as
    { move?: unknown; recorded?: unknown; summary?: unknown };
  // Fix (review): a folder change whose program move failed exited 0 and the card said nothing. The tool now exits
  // non-zero then. A failed move the tool recorded comes back with the status, as a warning with Move llama.cpp (or
  // Remove Old Copy) as its fix, so it is not said twice; an unrecorded one is said here, in the card, with its
  // sentence (folder saved, program not moved), and the status then offers Move llama.cpp beside it.
  const recordedMove = typeof doc.move === "string" && doc.recorded === true;
  const text = typeof doc.summary === "string" && doc.summary ? doc.summary : outcome.message || outcome.summary;
  // The card shows the new folder, so only a refusal gets a line.
  m.outcome = outcome.ok || recordedMove ? null : logged(ctx, text, false, outcome.log);
  ctx.requestCheck("engines", "llama.cpp folder");
  ctx.refresh();
}

/** Choose Folder…: VS Code's folder picker, then the folder is saved. Every way out leaves a line or a new status. */
async function chooseFolder(ctx: TabContext, current: string | undefined): Promise<void> {
  const m = mem(ctx);
  if (!ctx.pickFile) {
    // The browser dashboard has no picker: the sentence says where it is.
    m.outcome = logged(ctx, ctx.t("The folder picker is not available here. Open Saropa Translate in VS Code to choose the folder."), false, null);
    ctx.refresh();
    return;
  }
  const chosen = await ctx.pickFile({ title: ctx.t("Choose the folder for llama.cpp and the model files"),
    action: ctx.t("Use This Folder"), folders: true, folder: current });
  if (!chosen) {
    // Cancelled: the click still ends in a visible line.
    m.outcome = logged(ctx, ctx.t("No folder chosen. Nothing changed."), true, null);
    ctx.refresh();
    return;
  }
  await saveFolder(ctx, chosen);
}

/** Handle one of this part's ops; false when *op* is not one of them. */
export async function handleLlamaOp(op: string, args: unknown, ctx: TabContext): Promise<boolean> {
  if (!LLAMA_OPS.includes(op)) {
    return false;
  }
  const m = mem(ctx);
  const s = llamaStatus(ctx);
  // One thing at a time in this card, and only the step the status offers now: a stale click only redraws.
  if (m.busy || !s) {
    ctx.refresh();
    return true;
  }
  if (op === "llamaFolder") {
    await chooseFolder(ctx, s.folder);
    return true;
  }
  // Only while a folder is chosen: there is nothing to undo otherwise.
  if (op === "llamaDefaultFolder" && s.folder_source === "setting") {
    await saveFolder(ctx, null);
    return true;
  }
  // Only while the status says there is something to move or remove.
  if (op === "llamaMove" && moveFor(s)) {
    await moveProgram(ctx);
    return true;
  }
  // The screen's size name is untrusted: only a size the status lists, and not the one already chosen, is stored.
  const wantedQuant = args && typeof args === "object" ? (args as { quant?: unknown }).quant : undefined;
  if (op === "llamaQuant" && typeof wantedQuant === "string" && s.quants.some((q) => q.quant === wantedQuant && !q.chosen)) {
    await saveQuant(ctx, wantedQuant);
    return true;
  }
  // Only while a size is fixed by the person: otherwise it is automatic already.
  if (op === "llamaQuantAuto" && s.quant_source === "setting") {
    await saveQuant(ctx, null);
    return true;
  }
  if (op === "llamaUse" && s.next === "ready") {
    await setModel(ctx, s.model);
    return true;
  }
  if (op === "llamaStop" && s.in_use) {
    await setModel(ctx, null);
    return true;
  }
  const wanted = op === "llamaInstall" && (s.next === "install" || s.next === "upgrade") ? "install"
    : op === "llamaDownload" && s.next === "download" && s.disk.enough !== false ? "download" : null;
  const request = wanted ? confirmRequest(ctx, wanted) : null;
  if (request) {
    ctx.askConfirm(request);
  }
  ctx.refresh();
  return true;
}

/** Run a confirmed install or download (called from the controller's confirm(), so the owner go-ahead applies). */
export async function runLlamaPending(p: LlamaPending, ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  const s = llamaStatus(ctx);
  const chosen = s?.quants.find((r) => r.chosen)?.quant || null;
  // The confirmed quant must still be the one the status offers: a token can never fetch another download.
  if (m.busy || !s || (p.act === "download" && (!p.quant || p.quant !== chosen))) {
    ctx.refresh();
    return;
  }
  m.busy = true;
  m.outcome = null;
  ctx.refresh();
  const args = p.act === "install" ? ["llamacpp", "install", "--format", "jsonl"]
    : ["llamacpp", "download", "--quant", p.quant!, "--format", "jsonl"];
  const outcome = await ctx.run({ label: p.act === "install" ? ctx.t("Installing llama.cpp") : ctx.t("Downloading {quant}", { quant: p.quant || "" }),
    script: "translate", args, ownerGo: true, repeat: "never", log: "always", resultInTab: true });
  m.busy = false;
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as { detail?: unknown; log?: unknown };
  // The tool's own sentence says what happened, on success too (the run's summary was a bare "Finished.").
  const detail = typeof doc.detail === "string" && doc.detail ? doc.detail
    : (!outcome.ok && outcome.message) || outcome.summary;
  // An install keeps its own short log; anything else, or a run that died early, has the run's log.
  const log = typeof doc.log === "string" && doc.log ? doc.log : outcome.log;
  m.outcome = logged(ctx, detail, outcome.ok, log);
  ctx.requestCheck("engines", p.act === "install" ? "llama.cpp install" : "llama.cpp download");
  ctx.refresh();
}
