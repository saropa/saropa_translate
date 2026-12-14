/*
 * Setup > Engine, "Larger model on this card" (PLAN_qwen4_llamacpp_8gb.md task 3): one card under the model table.
 *
 * Owner ruling "one button plus Advanced": the card shows one model, one line saying where it stands and one button
 * for the next step. The tool picks the way to run it (whole in Ollama when the card holds it, else split across card,
 * memory and disk through the hub's own llama.cpp server) and the size (`llamacpp status`, fit.default) by itself.
 * No choice, quant code or split number shows by default.
 *
 * The one button, in order: Install llama.cpp / Update llama.cpp (inline confirmation, owner go-ahead); Download
 * Model, {size} (inline confirmation naming the folder, owner go-ahead); Use This Model; Stop Using once in use.
 * For the Ollama way: Download Model, {size}; Use This Model.
 *
 * Warnings stand in the default view, each with its fix under it (style guide 7.11): no room or a slow drive
 * (Choose Folder…), files used from another folder (Choose Folder… / Use Default Folder), a failed move or old copy
 * (Move llama.cpp / Remove Old Copy), a chosen model that is not ready (Install / Stop Using / Choose Folder…), the
 * size not fitting the free memory (Use Smaller Model, else the sentence to close apps), a llama.cpp whose build
 * cannot be read (Install llama.cpp) and a warning on the model's Ollama row, on either way (its Download or Check
 * Again; a default too big for the card: the sentence to pick a smaller model). Without room the Download button is
 * left out, since it could only be refused. Drive, folder, program and memory warnings belong to the split way, so
 * the Ollama way does not raise them.
 *
 * A closed "Advanced" section holds the rest: the way to run it (the Ollama row with its facts and menu), the sizes
 * (named by quality and download size) with Choose Automatically, this PC's memory, the folder with Choose Folder… /
 * Use Default Folder (both apply on the click, take the installed llama.cpp along, move no model files and download
 * nothing) and Move llama.cpp when it is installed elsewhere (neutral until a move has failed).
 *
 * The card is the model's only one: the same model listed as an Ollama tag (same registry id) leaves the model list.
 * A PC with no card the model can use shows no card at all.
 *
 * Every word the screen shows is a key of dashboard/strings/engines.en.json; run labels and confirmations go
 * through ctx.t. No vscode import: tested without VS Code.
 */
import { CliLlama, EnginesData } from "../../checks/kinds/engines";
import { StatusLevel } from "../status";
import { ConfirmRequest, TabContext } from "../tab";
import { RunOutcome } from "../runService";

/** The card's anchor: its run bar, confirmation and results render here. */
export const LLAMA_ANCHOR = "llamacpp";
/** The status card's anchor: its Set Up / Update run bar renders in this card, not in the larger-model card. */
export const LLAMA_STATUS_ANCHOR = "llamaStatus";
/** The slot of the card's Ollama way: its downloads, removals and license report under their own buttons. */
export const LLAMA_OLLAMA_ANCHOR = "llamacppOllama";
/** The ops this part handles. */
export const LLAMA_OPS = ["llamaInstall", "llamaDownload", "llamaUse", "llamaStop", "llamaFolder", "llamaDefaultFolder", "llamaMove",
  "llamaQuant", "llamaQuantAuto", "llamaWay"];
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

/**
 * The second half of making an Ollama model the default, shared by Setup > Engine and Compare Models. The engine's
 * model setting wins over the default (model_for), so with a llama.cpp model in use a saved default changed nothing
 * while the screen said it had: the setting is cleared too.
 *
 * *saved* is how the default's own run ended; *wasInUse* is read before that run, since the status may be read again
 * meanwhile. Returns *saved* when there is nothing to clear (no llama.cpp model in use, or nothing was saved), else
 * how clearing ended. *resultInTab* is for a caller that words a failure in its own card.
 */
export async function releaseLlamaModel(ctx: TabContext, saved: RunOutcome, wasInUse: boolean,
  resultInTab = false): Promise<RunOutcome> {
  // A refused save changed nothing, so the llama.cpp model stays; without one in use there is nothing in the way.
  if (!saved.ok || !wasInUse) {
    return saved;
  }
  return ctx.run({ label: ctx.t("Going back to the model table's choice"), script: "translate", args: llamaUseArgs(null),
    log: "always", resultInTab });
}

/** A button: its op, its string key and its words; `args` when the op takes some, `gate` for what the click does. */
export interface LlamaButton {
  op: string;
  label: string;
  params?: Record<string, string | number>;
  args?: Record<string, unknown>;
  gate?: string;
}

/** What the card needs of a row of the model table (engines.ts ModelRow). */
export interface OllamaRow {
  tag: string;
  modelId: string;
  version: string;
  fits: boolean | null;
  license: string | null;
  installed?: boolean | null;
  sizeText?: string | null;
  level?: string | null;
  word?: string | null;
  inUse?: boolean;
  /** The row's own fix button when its level is a warning. */
  fix?: LlamaButton | null;
  /** The row's own sentence when no button on it can help (the default model is too big for the card). */
  fixText?: string | null;
}

/**
 * A button of the Ollama row as this card sends it. Download and Use This Model name the card, so their question and
 * run bar open here: without it anchor() sends a default or suggested model's click to another card.
 */
export function inLlamaCard<T extends { op: string; args?: unknown }>(b: T): T {
  // Only these two ops are shared with other cards; the rest already find this card by the row's tag.
  if (b.op !== "download" && b.op !== "makeDefault") {
    return b;
  }
  return { ...b, args: { ...(b.args as Record<string, unknown> | undefined), card: LLAMA_OLLAMA_ANCHOR } };
}

/** The two ways to run the model: split through llama.cpp, or whole in Ollama. */
export type LlamaWayId = "split" | "ollama";

/** One way as Advanced lists it. */
export interface LlamaWayChoice {
  id: LlamaWayId;
  recommended: boolean;
  chosen: boolean;
  /** Use This Way; null for the chosen one, one that cannot run here, and while the split model is in use. */
  pick: LlamaButton | null;
  /** String key of why this way cannot be picked, or null. */
  why: string | null;
}

/** A warning of the card: its sentence and the buttons that clear it (none: the sentence says what to do). */
export interface LlamaWarning {
  key: string;
  params: Record<string, string>;
  buttons: LlamaButton[];
  /** The warning is the Ollama row's own, which the model list's closed header already reports. */
  row?: boolean;
}

/** The same model as an Ollama tag, drawn in this card instead of in the model list. */
export interface LlamaOllamaWay { tag: string; license: string | null }

/** The view of the card. */
export interface LlamaView {
  /** The model's one name: the model list's version when the list has the model, else the runner's own name. */
  name: string;
  /** The Ollama way of the same model, or null when the model list has none. */
  ollama: LlamaOllamaWay | null;
  /** The way recommended for this PC. */
  recommended: LlamaWayId;
  /** The way the card's button acts on: in use, else picked under Advanced, else the recommended one. */
  way: LlamaWayId;
  /** Both ways for Advanced; empty when the model list has no Ollama tag, so there is nothing to choose. */
  ways: LlamaWayChoice[];
  /** The default view's one line on where the model stands; null when a warning says it. */
  status: { key: string } | null;
  /** The default view's one button, the next step; null when there is none or a warning already holds it. */
  main: LlamaButton | null;
  /** Every warning of the card, each with its fix. */
  warnings: LlamaWarning[];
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
  /** A 1-2 bit size (from the tool's list). */
  small: boolean;
  /** The size's place from best to smallest, which names it on screen instead of its file code. */
  quality: LlamaQuality;
  /** Use This Size (sets the size); null for the chosen one. */
  pick: LlamaButton | null;
}

/** The plain names of the sizes, best first (each has a string engines.llamacpp.size.level.<name>). */
const QUALITIES = ["best", "high", "medium", "low", "lowest"] as const;
export type LlamaQuality = typeof QUALITIES[number];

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
export interface LlamaOutcome {
  text: string; ok: boolean; logRef: string | null; logPath: string | null;
  /** The card that asked (a folder row on Folders and disk); absent: the larger-model card. The outcome is drawn only there. */
  at?: string;
}

/** The card id a folder row sends with its buttons so their result is said on that row, not in the larger-model card. */
export const LLAMA_FOLDERS_CARD = "folders";

/** The outcome the larger-model card and Compare Models draw: one that a folder row asked for is that row's own. */
function elsewhereOutcome(o: LlamaOutcome | null): LlamaOutcome | null {
  return o && o.at !== LLAMA_FOLDERS_CARD ? o : null;
}

/** The outcome of a button on a Folders and disk row (null when the last step came from another card). */
export function llamaFolderOutcome(ctx: TabContext): LlamaOutcome | null {
  const o = mem(ctx).outcome;
  return o && o.at === LLAMA_FOLDERS_CARD ? o : null;
}

/** True while a llama.cpp step runs (a folder row disables its buttons then). */
export function llamaBusy(ctx: TabContext): boolean {
  return mem(ctx).busy;
}

/** What the part keeps between clicks. */
interface Memory {
  busy: boolean;
  /** The way picked under Advanced; null (or absent) follows the recommendation. */
  way?: LlamaWayId | null;
  /** The default model when the way was picked: the pick ends once the default changes. */
  wayDefault?: string | null;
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

/** The Ollama default model's tag in the engines check (lower case), or null when it names none. */
function defaultTag(ctx: TabContext): string | null {
  return ctx.check<EnginesData>("engines")?.data?.cli?.default?.tag?.toLowerCase() || null;
}

/** Keep the way picked under Advanced, with the default model it was picked against. */
function pickWay(ctx: TabContext, way: LlamaWayId): void {
  const m = mem(ctx);
  m.way = way;
  m.wayDefault = defaultTag(ctx);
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

/**
 * The plain name of the size at *index* of *count* sizes listed best first. One place for the rule, so Compare Models
 * names a size exactly as the Engine picker does.
 */
export function sizeQuality(index: number, count: number): LlamaQuality {
  return QUALITIES[count < 2 ? 0 : Math.round(index * (QUALITIES.length - 1) / (count - 1))];
}

/** The picker rows: every size this PC holds, then the ones too big for it (folded on the screen). */
function sizesFor(s: CliLlama): LlamaView["sizes"] {
  // The tool lists sizes best first, so a size's place in the list names its quality. Fewer or more than five
  // sizes spread over the same names, the first always "best" and the last "lowest".
  const named = (i: number): LlamaQuality => sizeQuality(i, s.quants.length);
  const rows = s.quants.map((q, i): LlamaSize & { fits: boolean } => ({
    quality: named(i),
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
 * The note that the chosen size does not fit the free memory now, so it runs slower, with the smaller size as the fix
 * (null when it fits or is unknown). It no longer refuses to start then: the model file is memory-mapped.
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

/**
 * The way the card acts on. A split model in use stays split (an Ollama choice would be ignored by every translation
 * while the setting names the split model); then the pick under Advanced; then an Ollama model already in use; then
 * the recommendation. An Ollama way the graphics card cannot hold is never taken.
 */
function wayFor(s: CliLlama, row: OllamaRow | null, picked: LlamaWayId | null | undefined, recommended: LlamaWayId): LlamaWayId {
  // No Ollama tag in the list: there is only one way.
  if (!row || s.in_use) {
    return "split";
  }
  // Unknown fit stays pickable: the row itself warns and offers to check again.
  const holds = row.fits !== false;
  if (picked && (picked === "split" || holds)) {
    return picked;
  }
  return row.inUse && holds ? "ollama" : recommended;
}

/** Both ways as Advanced lists them, the recommended one first; empty with only one way. */
function wayChoices(s: CliLlama, row: OllamaRow | null, way: LlamaWayId, recommended: LlamaWayId): LlamaWayChoice[] {
  if (!row) {
    return [];
  }
  const order: LlamaWayId[] = recommended === "ollama" ? ["ollama", "split"] : ["split", "ollama"];
  return order.map((id): LlamaWayChoice => {
    const tooBig = id === "ollama" && row.fits === false;
    // While the split model is in use the other way cannot take over, so the sentence says what to do first.
    const locked = !!s.in_use && id !== way;
    return {
      id, recommended: id === recommended, chosen: id === way,
      pick: id === way || tooBig || locked ? null : { op: "llamaWay", label: "engines.llamacpp.way_use", args: { way: id } },
      why: tooBig ? "engines.llamacpp.whole_too_big" : locked ? "engines.llamacpp.way_locked" : null,
    };
  });
}

/** True when the Ollama row carries a warning badge. */
function rowWarns(row: OllamaRow): boolean {
  return row.level === "attention" || row.level === "problem";
}

/**
 * The Ollama row's warning with its fix, whichever way the card is on.
 *
 * Fix: it was added only on the Ollama way, and Advanced draws the row without its fix, so on the split way a default
 * model that was missing, unreadable or too big showed no warning and no fix in the card. On the split way the
 * sentence says it is about the whole-model version, so it does not read as the split download.
 */
function rowWarnings(row: OllamaRow, split: boolean, splitInUse: boolean): LlamaWarning[] {
  // The row's one-word badge ("In use", "Not installed") says too little on its own, so the card gives a sentence.
  if (rowWarns(row)) {
    const missing = row.installed === false;
    const key = split ? (missing ? "engines.llamacpp.row_missing_split" : "engines.llamacpp.row_unknown_split")
      : (missing ? "engines.llamacpp.row_missing" : "engines.llamacpp.row_unknown");
    return [{ key, params: {}, buttons: row.fix ? [inLlamaCard(row.fix)] : [], row: true }];
  }
  // The default is too big for the card: no button can clear it, so the sentence says what to do. While the split
  // model translates, the default is not used and nothing is wrong. Not marked `row`: the model list's header does
  // not report this one (the row is neutral there), so the card's closed-header line does.
  if (row.fixText === "engines.model.fix.too_big" && !splitInUse) {
    return [{ key: "engines.llamacpp.row_too_big", params: {}, buttons: [] }];
  }
  return [];
}

/** The default view of the Ollama way: where the model stands and its one button. */
function ollamaWayView(row: OllamaRow): { status: LlamaView["status"]; main: LlamaButton | null } {
  // A warning on the row takes the status line's and button's place with its own fix (rowWarnings).
  if (rowWarns(row)) {
    return { status: null, main: null };
  }
  // In use: nothing to press (another model is chosen from the list above).
  if (row.inUse) {
    return { status: { key: "engines.llamacpp.in_use_ollama" }, main: null };
  }
  const tag = row.tag;
  if (row.installed === false) {
    const size = row.sizeText;
    return { status: { key: "engines.llamacpp.state.download" },
      main: inLlamaCard({ op: "download", args: { tag }, gate: "download",
        label: size ? "engines.llamacpp.download" : "engines.action.download", params: { size: size || "", version: row.version } }) };
  }
  if (row.installed) {
    return { status: { key: "engines.llamacpp.state.ready" },
      main: inLlamaCard({ op: "makeDefault", args: { tag }, gate: "write", label: "engines.llamacpp.use" }) };
  }
  // Whether it is on this PC could not be read: reading again is the next step.
  return { status: { key: "engines.llamacpp.state.unread" },
    main: { op: "recheckCard", args: { kind: "engines" }, label: "engines.action.recheck" } };
}

/** The split way's state line; null when a warning already says it. */
function splitStatus(s: CliLlama, inUse: boolean, chosen: boolean): LlamaView["status"] {
  // Chosen but not ready: the warning is the state.
  if (chosen) {
    return inUse ? { key: "engines.llamacpp.in_use" } : null;
  }
  const state = s.next === "install" || s.next === "upgrade" || s.next === "download" ? s.next : "ready";
  return { key: `engines.llamacpp.state.${state}` };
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
  // A card that holds the whole model runs it faster than a split; unknown fit claims nothing for Ollama.
  const recommended: LlamaWayId = row?.fits === true ? "ollama" : "split";
  // Fix: a way picked under Advanced outranked the model in use for good, so the card stayed on the split way after
  // the Ollama model was made the default. A changed default (from any screen or the command line) ends the pick.
  if (m.way && (m.wayDefault ?? null) !== defaultTag(ctx)) {
    m.way = null;
  }
  const way = wayFor(s, row, m.way, recommended);
  const split = way === "split";
  // Drive, room, folder and memory only matter when the split way runs, so the Ollama way never warns about them.
  const diskWarning = !split ? null : s.disk.warning === "hdd" ? "engines.llamacpp.slow_hdd"
    : s.disk.warning === "not_nvme" ? "engines.llamacpp.slow_ssd" : null;
  const room = split ? roomFor(s, q.downloaded) : null;
  const step = stepFor(s, q.quant, q.download_gb);
  const chosen = !!s.in_use;
  const inUse = chosen && s.next === "ready";
  const failed = !!elsewhereOutcome(m.outcome) && !m.outcome!.ok;
  const move = moveFor(s);
  const elsewhere = split ? elsewhereFor(s, q.downloaded) : null;
  // Fix: after Choose Folder… or Use Default Folder a chosen model whose files were not found read as merely not
  // downloaded, with no word and no Stop Using, while every translation with it would fail.
  const stop: LlamaButton | null = chosen ? { op: "llamaStop", label: "engines.llamacpp.stop" } : null;
  const notReady = stop && !inUse ? notReadyFor(s, step, stop) : null;
  const memory = split ? memoryFor(s) : null;
  const folders = folderButtons(s);
  // A download that could only be refused is not offered: Choose Folder… is the step then.
  const offered = room && step?.op === "llamaDownload" ? null : step;

  // A program on disk that gives no build: the status asks for an install, so that button is the fix. A chosen model
  // already warns with the same button (notReady).
  const unread = split && !notReady && !!s.server.found && s.server.build === null && step?.op === "llamaInstall" ? step : null;

  // The warnings in the order they are drawn, each with the buttons that clear it.
  const warnings: LlamaWarning[] = [];
  if (unread) {
    warnings.push({ key: "engines.llamacpp.server_broken", params: {}, buttons: [unread] });
  }
  if (room) {
    warnings.push({ key: room.key, params: room.params, buttons: folders });
  }
  if (diskWarning) {
    warnings.push({ key: diskWarning, params: {}, buttons: folders });
  }
  if (elsewhere) {
    warnings.push({ key: elsewhere.key, params: elsewhere.params, buttons: folders });
  }
  if (move?.warning) {
    warnings.push({ ...move.warning, buttons: [move.button] });
  }
  if (notReady && stop) {
    // Missing program: install it or stop using. Missing files: stop using, or point at the folder that has them.
    const noProgram = notReady.button.op === "llamaInstall";
    warnings.push({ key: notReady.key, params: notReady.params,
      buttons: noProgram ? [notReady.button, stop] : [stop, ...folders.slice(0, 1)] });
  }
  if (memory) {
    warnings.push({ key: memory.smaller ? "engines.llamacpp.memory_short" : "engines.llamacpp.memory_short_close",
      params: { need: memory.need, free: memory.free }, buttons: memory.smaller ? [memory.smaller] : [] });
  }

  const ollama = !split && row ? ollamaWayView(row) : null;
  warnings.push(...(row ? rowWarnings(row, split, chosen) : []));
  // The split way's one button: the next step, or Stop Using once in use. A button a warning already holds is
  // not offered twice.
  const next = offered || (inUse ? stop : null);
  const main = ollama ? ollama.main : next && !warnings.some((w) => w.buttons.some((b) => b.op === next.op)) ? next : null;
  return {
    // The runner's own name ends in the program's name, which the default view does not say.
    name: row ? row.version : s.name.replace(/\s*\(llama\.cpp\)$/i, ""),
    ollama: row ? { tag: row.tag, license: row.license } : null,
    recommended,
    way,
    ways: wayChoices(s, row, way, recommended),
    // The unread-build warning replaces "needs llama.cpp first", which would contradict it.
    status: ollama ? ollama.status : unread ? null : splitStatus(s, inUse, chosen),
    main,
    warnings,
    pc: { card: s.card.name || "", cardGb: s.card.total_gb, ramGb: s.ram.total_gb },
    quant: { name: q.quant, downloadGb: q.download_gb, ramGb: q.ram_need_gb, layers: q.n_cpu_moe, downloaded: q.downloaded },
    server: { build: s.server.build, min: s.server.min_build, found: !!s.server.found },
    places: placesFor(s, q.downloaded, elsewhere !== null),
    move,
    diskWarning,
    room,
    elsewhere,
    folderButtons: folders,
    inUse,
    notReady,
    step: offered,
    stop,
    busy: m.busy,
    outcome: elsewhereOutcome(m.outcome),
    // An optional offer is neutral (never counted); any warning, or a failed step, is attention with its fix here.
    level: warnings.length || failed ? "attention" : inUse || (!split && row?.inUse) ? "ok" : "neutral",
    sizes: sizesFor(s),
    memory,
  };
}

/**
 * True when llama-server is on disk. An older tool reports no `found`: a readable build then proves it is there, so a
 * status without the field is never read as "missing" (which would offer Set Up on a working install).
 */
function programFound(s: CliLlama): boolean {
  return s.program ? s.program.found : s.server.found ?? s.server.build !== null;
}

/** True when the program is missing, gives no build, or is older than the minimum: Set Up or Update applies. */
function setupNeeded(s: CliLlama): boolean {
  return !programFound(s) || s.server.build === null || !s.server.new_enough;
}

/** One fact of the status card; its own fix buttons stand under it, so no warning is drawn without its fix. */
export interface LlamaStatusFact {
  /** String key of the plain sentence. */
  key: string;
  params: Record<string, string | number>;
  /** The fact's own tone: only a fact that is not green carries fixes. */
  level: "ok" | "attention" | "problem" | "neutral";
  fixes: LlamaButton[];
}

/** The llama.cpp status card (plans/engine_model_screen_split.md section 3): is llama.cpp set up on this PC. */
export interface LlamaStatusCard {
  /** The card's one signal: green, yellow or red once read; neutral when nothing uses llama.cpp; checking before the first read. */
  level: StatusLevel | "neutral";
  /** String key of the badge word. */
  word: string;
  facts: LlamaStatusFact[];
  /** True while a llama.cpp step runs: the fix buttons step aside. */
  busy: boolean;
  /** The last Set Up that failed, worded by the tool, shown in this card with its log; null otherwise. */
  failure: LlamaOutcome | null;
}

/**
 * The status card's view. Read-only: it reads the engines check that runs by itself, so there is no check button.
 * Null when the check is done but the tool reports no llama.cpp status (an older tool): nothing is claimed then.
 */
export function llamaStatusCard(ctx: TabContext): LlamaStatusCard | null {
  const m = mem(ctx);
  const s = llamaStatus(ctx);
  if (!s) {
    // No engines result yet: the first read is under way, so the card shows its spinner badge.
    return ctx.check<EnginesData>("engines") ? null : { level: "checking", word: "engines.llamastatus.word.checking",
      facts: [], busy: false, failure: null };
  }
  // A status without its server facts (a partial or older document) is not read: nothing is claimed from it.
  if (!(s as Partial<CliLlama>).server) {
    return null;
  }
  const found = programFound(s);
  const folder = s.program?.folder || s.folder || null;
  const build = s.server.build;
  const min = s.server.min_build;
  // Only a model that uses llama.cpp makes a missing program a fault; otherwise it is an optional offer (neutral).
  const needed = !!s.in_use;
  const facts: LlamaStatusFact[] = [];
  // Every fix names this card, so its run bar opens here and not in the larger-model card.
  const fix = (op: string, label: string, params?: Record<string, string | number>): LlamaButton =>
    ({ op, label, ...(params ? { params } : {}), args: { card: LLAMA_STATUS_ANCHOR }, ...(op === "llamaInstall" ? { gate: "download" } : {}) });
  const setUp = fix("llamaInstall", "engines.llamastatus.setup");
  const choose = fix("llamaFolder", "engines.llamacpp.choose_folder");
  let level: LlamaStatusCard["level"];
  let word: string;
  if (!found) {
    level = needed ? "problem" : "neutral";
    word = needed ? "engines.llamastatus.word.problem" : "engines.llamastatus.word.not_needed";
    // Said once: a model in use names the missing program; otherwise the plain "not needed" line. Set Up stays offered.
    facts.push({ key: needed ? "engines.llamastatus.not_installed" : "engines.llamastatus.not_needed", params: {},
      level: needed ? "problem" : "neutral", fixes: [setUp] });
    if (folder) {
      // A folder the person chose that holds no program is missing; the default one is simply where it installs.
      const missing = needed && s.folder_source === "setting";
      facts.push({ key: missing ? "engines.llamastatus.folder_missing" : "engines.llamastatus.folder_target",
        params: { path: folder }, level: missing ? "problem" : "neutral", fixes: missing && s.folder ? [choose] : [] });
    }
  } else {
    facts.push({ key: "engines.llamastatus.installed", params: {}, level: "ok", fixes: [] });
    if (build !== null) {
      // A readable build is green when new enough, yellow with Update when older (the tool refuses an older build).
      facts.push(s.server.new_enough
        ? { key: "engines.llamastatus.build_ok", params: { build, min }, level: "ok", fixes: [] }
        : { key: "engines.llamastatus.build_old", params: { build, min }, level: "attention",
          fixes: [fix("llamaInstall", "engines.llamastatus.update", { min })] });
    }
    if (folder) {
      facts.push({ key: "engines.llamastatus.folder_ok", params: { path: folder }, level: "ok", fixes: [] });
    }
    if (build === null) {
      // On disk but no build could be read: it cannot start, and a fresh install replaces the files.
      facts.push({ key: "engines.llamastatus.start_fail", params: {}, level: "problem",
        fixes: [fix("llamaInstall", "engines.llamastatus.setup_again")] });
    } else if (s.server.new_enough) {
      facts.push({ key: "engines.llamastatus.start_ok", params: {}, level: "ok", fixes: [] });
    }
    // The worst fact is the card's one signal.
    level = facts.some((f) => f.level === "problem") ? "problem" : facts.some((f) => f.level === "attention") ? "attention" : "ok";
    word = `engines.llamastatus.word.${level}`;
  }
  return { level, word, facts, busy: m.busy, failure: elsewhereOutcome(m.outcome) && !m.outcome!.ok ? m.outcome : null };
}

/** How the last llama.cpp step of this tab ended, or null; Compare Models draws a failure in the model's row. */
export function llamaOutcome(ctx: TabContext): LlamaOutcome | null {
  return elsewhereOutcome(mem(ctx).outcome);
}

/**
 * The confirmation of Install or Download, naming what will be downloaded and where (style guide 7.3 and 7.4).
 * *anchor* is the card it is asked in (Compare Models asks in the model's row).
 */
export function llamaConfirm(ctx: TabContext, act: "install" | "download", anchor: string = LLAMA_ANCHOR,
  quant?: string): ConfirmRequest | null {
  const s = llamaStatus(ctx);
  // The install request names no model size, so it is made even when no size fits this PC (the status card offers
  // Set Up llama.cpp on every PC, whether or not a model uses it yet).
  if (act === "install") {
    return s ? { anchor, action: ctx.t("Install llama.cpp"),
      text: ctx.t("Download the latest llama.cpp release for this graphics card from GitHub and install it for this tool. Nothing else on this PC changes."),
      // Owner ruling: install is cancelable (Stop in the card) and changes nothing else, so the click acts at once.
      data: { kind: "llamacpp", act, quant: null } satisfies LlamaPending, direct: true } : null;
  }
  // *quant* names another build a Compare Models row offers; it must be one the status lists, else the chosen one is
  // asked for. A name the status no longer lists asks nothing (null), never a different download.
  const q = quant ? s?.quants.find((r) => r.quant === quant) : s?.quants.find((r) => r.chosen);
  if (!s || !q) {
    return null;
  }
  // The folder is under the closed Advanced section, so the question names it before anything is downloaded.
  const size = gb(q.download_gb);
  return { anchor, action: ctx.t("Download Model"),
    text: s.folder
      ? ctx.t("Download {size} of model files from Hugging Face to {folder}. A stopped download continues where it stopped.",
        { size, folder: s.folder })
      : ctx.t("Download {size} of model files from Hugging Face. A stopped download continues where it stopped.", { size }),
    // Owner ruling: a download continues where it stopped and can be stopped, so the click starts it at once.
    data: { kind: "llamacpp", act, quant: q.quant } satisfies LlamaPending, direct: true };
}

/** An outcome with its log, when one was written, both as the Open Log token and as the path in words. */
function logged(ctx: TabContext, text: string, ok: boolean, log: string | null): LlamaOutcome {
  return { text, ok, logRef: log ? ctx.ref(log) : null, logPath: log };
}

/** Mark an outcome as belonging to the folder row that asked (so only that row draws it). */
function placed(o: LlamaOutcome, at: string | undefined): LlamaOutcome {
  return at === LLAMA_FOLDERS_CARD ? { ...o, at } : o;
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
  // A size is part of the split way, so choosing one under Advanced makes the card act on that way.
  pickWay(ctx, "split");
  ctx.refresh();
  const outcome = await ctx.run({ label: quant ? ctx.t("Choosing the size") : ctx.t("Choosing the size automatically"),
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
async function moveProgram(ctx: TabContext, at?: string): Promise<void> {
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
  m.outcome = outcome.ok || doc.recorded === true ? null : placed(logged(ctx, text, false, outcome.log), at);
  ctx.requestCheck("engines", "llama.cpp move");
  ctx.refresh();
}

/** The arguments that store the llama.cpp folder (null: back to the default). */
export function llamaFolderArgs(folder: string | null): string[] {
  return ["llamacpp", "folder", ...(folder === null ? ["--default"] : ["--set", folder]), "--format", "json"];
}

/** Save the model files' folder and read the status again; a refusal is said in the card. */
async function saveFolder(ctx: TabContext, folder: string | null, at?: string): Promise<void> {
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
  m.outcome = outcome.ok || recordedMove ? null : placed(logged(ctx, text, false, outcome.log), at);
  ctx.requestCheck("engines", "llama.cpp folder");
  ctx.refresh();
}

/** Choose Folder…: VS Code's folder picker, then the folder is saved. Every way out leaves a line or a new status. */
async function chooseFolder(ctx: TabContext, current: string | undefined, at?: string): Promise<void> {
  const m = mem(ctx);
  if (!ctx.pickFile) {
    // The browser dashboard has no picker: the sentence says where it is.
    m.outcome = placed(logged(ctx, ctx.t("The folder picker is not available here. Open Saropa Translate in VS Code to choose the folder."), false, null), at);
    ctx.refresh();
    return;
  }
  const chosen = await ctx.pickFile({ title: ctx.t("Choose the folder for llama.cpp and the model files"),
    action: ctx.t("Use This Folder"), folders: true, folder: current });
  if (!chosen) {
    // Cancelled: the click still ends in a visible line.
    m.outcome = placed(logged(ctx, ctx.t("No folder chosen. Nothing changed."), true, null), at);
    ctx.refresh();
    return;
  }
  await saveFolder(ctx, chosen, at);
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
  // Use This Way: kept for this session only; it changes which next step the card offers, nothing on disk.
  if (op === "llamaWay") {
    const way = args && typeof args === "object" ? (args as { way?: unknown }).way : undefined;
    // The screen's value is untrusted: only the two known ways are taken.
    if (way === "split" || way === "ollama") {
      pickWay(ctx, way);
      // Fix: a failed step's line stayed after the switch, and its "try again" button became the other way's step
      // (a multi-GB Ollama download offered as the retry of a llama.cpp failure).
      m.outcome = null;
    }
    ctx.refresh();
    return true;
  }
  // A folder row sends its own card id, so a refusal is said on that row and not in the larger-model card.
  const at = args && typeof args === "object" && (args as { card?: unknown }).card === LLAMA_FOLDERS_CARD ? LLAMA_FOLDERS_CARD : undefined;
  if (op === "llamaFolder") {
    await chooseFolder(ctx, s.folder, at);
    return true;
  }
  // Only while a folder is chosen: there is nothing to undo otherwise.
  if (op === "llamaDefaultFolder" && s.folder_source === "setting") {
    await saveFolder(ctx, null, at);
    return true;
  }
  // Only while the status says there is something to move or remove.
  if (op === "llamaMove" && moveFor(s)) {
    await moveProgram(ctx, at);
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
  // Fix: the status card offers Set Up / Update / Set Up Again on a PC where `next` is "no_fit" (no model size fits, so
  // nothing asks for llama.cpp) or where a program on disk gives no build; the click was swallowed. The program's own
  // state now allows it too, and the run bar opens in the card that asked (the status card names itself).
  const wantsSetup = s.next === "install" || s.next === "upgrade" || setupNeeded(s);
  const card = args && typeof args === "object" ? (args as { card?: unknown }).card : undefined;
  const wanted = op === "llamaInstall" && wantsSetup ? "install"
    : op === "llamaDownload" && s.next === "download" && s.disk.enough !== false ? "download" : null;
  const request = wanted ? llamaConfirm(ctx, wanted, card === LLAMA_STATUS_ANCHOR ? LLAMA_STATUS_ANCHOR : LLAMA_ANCHOR) : null;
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
  // The confirmed quant must still be one the status offers now: the chosen one, or another build that is listed as
  // not downloaded and fitting this PC (a Compare Models row). A token never fetches a name the status does not list.
  const offered = !!p.quant && (p.quant === chosen
    || !!s?.quants.some((r) => r.quant === p.quant && !r.downloaded && r.fits !== false));
  if (m.busy || !s || (p.act === "download" && !offered)) {
    ctx.refresh();
    return;
  }
  m.busy = true;
  m.outcome = null;
  ctx.refresh();
  const args = p.act === "install" ? ["llamacpp", "install", "--format", "jsonl"]
    : ["llamacpp", "download", "--quant", p.quant!, "--format", "jsonl"];
  const outcome = await ctx.run({ label: p.act === "install" ? ctx.t("Installing llama.cpp") : ctx.t("Downloading the model"),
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

/** Fix (audit G4): a failed click must not leave the llama.cpp card busy; the failure hook of the tab calls this. */
export function releaseLlamaBusy(ctx: TabContext): void {
  mem(ctx).busy = false;
}
