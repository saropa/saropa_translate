/*
 * Check kind "engines": the engine and model status, `translate.py engines status --format json`
 * (docs/CLI_REFERENCE.md, which wins over the guessed contract shape), plus the online version lookup.
 *
 * Owner rulings this kind follows:
 *   - Checks run by themselves in the background: `engines status` only reads a running Ollama on this
 *     PC (version and installed models) and needs no go-ahead.
 *   - O7: the online lookup of the newest versions runs by itself at most once a day (version numbers
 *     only; never a download). `engines online` keeps its own one-day cache, so calling it on every
 *     check asks the internet at most once a day. The gear option setup.onlineModelCheck (default on)
 *     turns it off.
 *   - One check's result never hides another's: the online lookup and the old-text count are parts of
 *     this result with their own error, so a failed lookup leaves the local status standing.
 *
 * The result keeps the fields of EnginesStatus (checks/types.ts) that other readers (the sidebar, Run >
 * Translate) were written against, adapted here only (contract C-D note), and adds the full CLI
 * documents for the Engine tab.
 *
 * No vscode import.
 */
import { CheckContext, CheckDefinition, CheckFailed, EnginesStatus } from "../types";

// ---- the CLI documents (docs/CLI_REFERENCE.md), only the fields the screens read ----------------

/** One step of the Ollama commands: the line shown (with Copy) and what the button runs. */
export interface CliCommand {
  line: string | null;
  argv: string[] | null;
}

/** One model row of `engines status`. */
export interface CliModelRow {
  tag: string;
  model_id: string;
  name: string | null;
  family: string | null;
  relation: "default" | "newer" | "older" | "other";
  /** The version as a person says it ("Qwen 3, 8B"); shown wherever the model is (owner ruling). */
  version: string;
  installed_build: string | null;
  installed_date: string | null;
  is_default: boolean;
  installed: boolean | null;
  installed_size_bytes: number | null;
  digest: string | null;
  download_bytes: number | null;
  download_text: string | null;
  vram_need_gb: number | null;
  vram_source: "measured" | "estimate" | "unknown";
  fits: boolean | null;
  spare_mb: number | null;
  disk_ok: boolean | null;
  too_big: boolean;
  offer: "try" | "download" | "none";
  status: string | null;
  /** Added by hub/engines/commands.py: what a person types, and the action the button runs. */
  commands?: { pull: { line: string; run: string[] }; remove: { line: string; run: string[] } };
  license?: { name: string | null; source_url: string | null; verification: string | null } | null;
  /** The newest measured test, or null: "not tested" (gray, never 0). */
  measured?: { good_rate: number | null; wrong_rate: number | null; broken_rate: number | null; sample: number | null;
    date: string | null; label: string | null; judge: string | null; tests: number;
    /** The check rating (n/10) of the newest rated test, or null/absent: not tested (gray, never 0). */
    rating?: CliRating | null } | null;
}

/**
 * The check rating of one model as the measured store holds it (hub/engines/commands.py rating_view): n/10 from the
 * strings that pass every check after the automatic fixes, overall and per language. Never a vendor figure.
 */
export interface CliRating {
  /** The overall rating, or null: not tested (fewer strings than the minimum, or no overall record). */
  value: number | null;
  tested: number | null;
  passed: number | null;
  date: string | null;
  label: string | null;
  /** Each language's own rating and its note sentences (finding lines, the Hebrew plural form on its own line). */
  languages: { locale: string; value: number | null; tested: number | null; passed: number | null; notes: string[] }[];
  /** The overall note sentences, without the fixed sentence. */
  notes: string[];
  /** The fixed sentence: the score measures that placeholders, plural forms and structure survive, not how natural the wording is. */
  scope: string;
}

/** One engine row of `engines status` (Ollama, and NLLB for developers). */
export interface CliEngineRow {
  id: string;
  name: string;
  where: "local" | "cloud";
  dev_only: boolean;
  /** "found": the files are on this PC but nothing has run them here (old NLLB), so it is never "ready". */
  state: "ready" | "attention" | "found" | "missing" | "unknown";
  detail: string | null;
  /** The version or variant in plain words ("0.40.16", "NLLB-200 3.3B, CTranslate2 float16"). */
  version: string | null;
  /** NLLB only: the short revision of the model folder, the folder in use and where it came from. */
  revision?: string | null;
  folder?: string | null;
  folder_source?: "env" | "saved" | "default" | null;
}

/** An installed model a load would be refused for right now (`engines status` "memory"). */
export interface CliMemoryRow {
  tag: string;
  code: "vram" | "vram_unknown";
  need_bytes?: number;
  free_bytes?: number;
  /** Apps to close, and whether that is enough; absent when the per-app reading is unavailable. */
  apps?: { name: string; bytes: number }[];
  apps_enough?: boolean;
}

/** `engines status --format json` (engines-status.v1 as built). */
export interface CliStatus {
  schema: "engines-status.v1";
  checked_at: string;
  checked_at_text: string;
  ollama: { state: "running" | "not_running" | "not_installed" | "unchecked"; version: string | null; reason: string | null };
  card: { total_gb: number | null; name: string | null; detail: string | null };
  disk: {
    store: string | null; free_bytes: number | null; free_text: string | null;
    /** Where the folder came from: server log, app setting, variable or default (absent in older checks). */
    store_source?: "server" | "app" | "env" | "default" | null;
    /** The model drive is short on space (absent in older checks). */
    low?: boolean;
  };
  /** Every hub folder with its size and its drive's free space (Folders and disk rows); absent from an older tool. */
  folders?: CliFolder[];
  /** The tool's data folder and what the old per-user folder (system drive) still holds; absent from an older tool. */
  data_root?: CliDataRoot;
  /** The log folders (the tool's and Ollama's) with the size of their log files only; absent from an older tool. */
  log_folders?: CliFolder[];
  model_list: { date: string | null; age_days: number | null; warn_after_days: number; stale: boolean };
  default: {
    tag: string; source: string; note: string | null;
    state: "current" | "old" | "not_installed" | "too_big" | "unknown";
    family: string | null; row: CliModelRow; replacement: CliModelRow | null;
    quality: unknown; replacement_quality: unknown;
  };
  hub_runner: { engine_setting: string | null; selection: string | null; model: string | null };
  models: CliModelRow[];
  /** Language code to the tag of the model that language uses; a language not listed uses the default. Absent from an older tool. */
  locale_models?: Record<string, string>;
  /**
   * Every Ollama version of the model list with its download state and size, listed in `models` or not (Setup >
   * Compare Models reads it). `installed` is null when it could not be read. Absent from an older tool.
   */
  catalog?: { tag: string; installed: boolean | null; installed_size_bytes: number | null; download_bytes: number | null }[];
  rollback: { available: boolean; previous: { version?: string; auto?: boolean } | null; previous_installed: boolean | null };
  removable: { tag: string; frees_bytes: number | null; frees_text: string | null; ends_rollback: boolean }[];
  trials: Record<string, { old?: { tag: string; passed: number; total: number }; new?: { tag: string; passed: number; total: number };
    strings?: number; ran_at?: string }>;
  /** The languages a model comparison translates when none are picked (absent from an older tool). */
  trial_locales?: string[];
  /** How many sample texts a comparison picks from; 0 or absent when unknown. */
  trial_rows?: number;
  digest_check: { proven?: boolean; note?: string };
  ollama_commands?: { platform: string; download_url: string; install: CliCommand; update: CliCommand; start: CliCommand };
  ollama_install?: { executable: string | null; install_dir: string | null };
  /** The Ollama program folder card: Windows or not, and a move that stopped part way (absent from an older tool). */
  program_move?: { windows: boolean; unfinished: { old_dir: string; target: string; state: string } | null };
  /** The Ollama logs and downloads card: sizes, a moved folder and old copies (absent from an older tool). */
  ollama_data?: CliOllamaData;
  /** What starts Ollama when this user signs in (absent from an older tool). */
  signin?: CliSignin;
  /** The install checks of downloaded models, by lower-case tag (absent from an older tool). */
  install_checks?: Record<string, CliInstallCheck>;
  engines?: CliEngineRow[];
  lines: string[];
  /** Models short of graphics memory now; absent from an older tool. */
  memory?: CliMemoryRow[];
}

/** One result line of a model's install checks; every text is worded by the tool. */
export interface CliInstallCheckLine {
  id: string;
  state: "ok" | "attention" | "problem" | "neutral";
  label: string;
  value: string;
  detail: string | null;
  /** What to do about it; an attention or problem line without it is drawn neutral. */
  fix: string | null;
}

/** The result of the checks run after a model download (hub install checks). */
export interface CliInstallCheck {
  tag: string;
  engine: "ollama" | "llamacpp";
  state: "ok" | "attention" | "problem" | "neutral";
  /** The verdict as one plain sentence. */
  headline: string;
  /** What to do next, or "No action needed."; the fix of an attention or problem record. */
  next: string;
  ran_at: string;
  /** The time of day on a 12-hour clock, and how long the run took, both worded by the tool. */
  ran_text: string;
  elapsed_text: string;
  /** Absolute path of the run's log file, or null when none was written. */
  log: string | null;
  checks: CliInstallCheckLine[];
  /** Results that only a real run can produce, as worded lines. */
  waiting: string[];
}

/** One log or downloaded file of Ollama's data folder. */
export interface CliOllamaFile {
  path: string; bytes: number; size: string; in_use: boolean;
}

/** Ollama's data folder as `engines status` measured it (hub.cli._engines_data.overview). */
export interface CliOllamaData {
  windows: boolean;
  /** %LOCALAPPDATA%\Ollama, or null off Windows. */
  folder: string | null;
  /** Where the folder points after a move, or null. */
  linked_to: string | null;
  target_missing: boolean;
  /** The record of a move or undo that stopped part way. */
  unfinished: { op: "move" | "undo"; source: string; target: string } | null;
  /** Old copies a move or undo left behind. */
  copies: { path: string; bytes: number; size: string }[];
  /**
   * Where Ollama's server logs are: `waiting_*` still in Ollama's own folder (on the system drive), `held` the ones a
   * running Ollama has open (it was started by its tray app, not the tool), `tool_*` already in the tool's logs folder.
   */
  server_logs?: {
    folder: string; tool_bytes: number; tool_size: string;
    waiting_bytes: number; waiting_size: string; waiting_count: number;
    held: string[]; held_size: string;
  } | null;
  sizes: {
    exists: boolean; error: string | null;
    total: string; logs: string; downloads: string; cleanable: string; cleanable_bytes: number;
    files: CliOllamaFile[];
    /** Large current logs a program holds. */
    large_in_use: CliOllamaFile[];
  } | null;
}

/** The sign-in facts of `engines status` (hub.engines.signin). */
export interface CliSignin {
  state: "unsupported" | "unreadable" | "no_program" | "no_launcher" | "too_long" | "off" | "on" | "on_stale" | "on_disabled"
    | "other" | "other_disabled" | "on_and_other";
  /** The sign-in entry's own command line (registered, or the one Turn On would write). */
  command: string | null;
  /** The command that entry starts without a window. */
  runs?: string | null;
  others: { name: string; scope: string; kind?: "run" | "folder" | "task" | "service"; enabled: boolean }[];
  /** Sources of other entries that could not be read. */
  unreadable?: ("tasks" | "services")[];
  /** The changes this state allows. */
  actions: ("on" | "off")[];
  /** How the newest start by this tool's entry went; null while it has not run. */
  last?: CliSigninLast | null;
}

/** The sign-in launcher's record (hub.engines.signin.last_start). */
export interface CliSigninLast {
  /** ISO time the start began; empty for a damaged record. */
  time: string;
  result: "checking" | "answered" | "no_answer" | "start_failed" | "unfinished" | "damaged";
  already: boolean;
  wait_s: number;
  detail: string;
}

/** `engines online --format json` (engines-online.v1). */
export interface CliOnline {
  schema: "engines-online.v1";
  checked_at: string;
  from_cache: boolean;
  offline: boolean;
  builds: { tag: string; same: boolean | null; newer_build: boolean | null; skipped: string | null; error: string | null }[];
  ollama_release?: { latest: string | null; installed: string | null; update_available: boolean | null; error: string | null } | null;
  watch: { tag: string; released: boolean | null }[];
}

/** `engines old-strings --format json` (engines-old-strings.v1), only what the page shows. */
export interface CliOldStrings {
  schema: "engines-old-strings.v1";
  default: string;
  total: number;
}

/** What the engines kind stores: the legacy shape plus the documents the Engine tab draws from. */
export interface EnginesData extends EnginesStatus {
  cli: CliStatus;
  /** The newest online lookup (from Python's one-day cache), or null when it is off or never ran. */
  onlineResult: CliOnline | null;
  /** The fixed line saying the online lookup gave nothing this time, or null. Never fails the whole check. */
  onlineError: string | null;
  /** The lookup's own error output, never shown; kept so an unchanged failure writes no second log. */
  onlineDetail?: string;
  /** The failure log of the lookup; absent when none was written. */
  onlineLog?: string;
  /** False when the gear option turned the online lookup off. */
  onlineOn: boolean;
  /** Texts made by an older model, after a default change; null when not counted. */
  oldStrings: CliOldStrings | null;
  /**
   * The hub's own llama.cpp runner (`llamacpp status`, docs/CLI_REFERENCE.md): a model larger than the card that
   * runs split across card, memory and disk. Null when the status gave nothing (an older tool); never fails the check.
   */
  llamacpp?: CliLlama | null;
}

/** One quant row of `llamacpp status` (only the fields the Engine tab reads). */
export interface CliLlamaQuant {
  quant: string;
  download_gb: number;
  fits: boolean;
  n_cpu_moe: number;
  ram_need_gb: number;
  downloaded: boolean;
  chosen: boolean;
  /** Fits the free system memory now (the load's own check); null when free memory was not read. Absent from an older tool. */
  fits_now?: boolean | null;
  /** Free system memory a load needs now, GB (an estimate). Absent from an older tool. */
  need_now_gb?: number;
  /** A 1-2 bit size: smaller and faster, with lower quality. */
  small?: boolean;
  /** The model list's quality note, as written ("unverified" or a guide's figure). */
  quality?: string;
  /** True when the download size was checked against the repository's file list. */
  download_verified?: boolean;
}

/** `translate.py llamacpp status --format json` (docs/CLI_REFERENCE.md), only the fields the Engine tab reads. */
export interface CliLlama {
  model: string;
  name: string;
  /** The model's id in the model list, which its Ollama rows carry too; absent from an older tool. */
  registry_id?: string;
  next: "no_fit" | "install" | "upgrade" | "download" | "ready";
  fit_reason: string | null;
  quant: string | null;
  card: { name: string | null; total_gb: number | null; free_gb: number | null };
  ram: { total_gb: number | null; free_gb: number | null };
  /** `found`: the program is on disk, whether or not its build could be read. */
  server: { found?: boolean; build: number | null; min_build: number; new_enough: boolean };
  /** Where the chosen quant is, or would be downloaded; absent from an older tool. */
  folder?: string;
  /** "setting": a folder the person chose; "ollama": inside Ollama's model folder; "tool": the tool's folder. */
  folder_source?: "setting" | "ollama" | "tool";
  /** Where new model files go; absent from an older tool. */
  target?: string;
  /** True when the chosen quant's files are used from another folder than `target`; absent from an older tool. */
  files_elsewhere?: boolean;
  /** `need_gb`: what the download still needs there; `enough`: false when it is not free or cannot be read. */
  disk: { kind: "nvme" | "ssd" | "hdd" | "unknown"; warning: "not_nvme" | "hdd" | null; free_gb: number | null;
    need_gb?: number; enough?: boolean };
  quants: CliLlamaQuant[];
  /** "setting": the person chose the size; "memory": chosen automatically (fits free memory now, on disk first). */
  quant_source?: "setting" | "memory";
  in_use?: boolean;
  /** Where llama.cpp is and belongs; absent from an older tool. */
  program?: CliLlamaProgram;
  /** The program and model folders with size and free space (`llamacpp_program`, `llamacpp_models`); absent from an older tool. */
  folders?: CliFolder[];
}

/** `engines status` data_root: where the tool's data is, its default, and what the old per-user folder still holds. */
export interface CliDataRoot {
  /** The folder in use now. */
  new: string;
  /** The folder used when nobody chose one. */
  default: string;
  /** The old per-user folder that still holds files, or null when there is none to move. */
  old: string | null;
  files: number;
  bytes: number;
  bytes_text: string | null;
}

/** One folder the hub uses, read by `hub.engines.folders`: a null size means missing or too large to total quickly. */
export interface CliFolder {
  id: string; path: string; exists: boolean;
  size_bytes: number | null; size_text: string | null;
  free_bytes: number | null; free_text: string | null;
  drive: string | null;
  /** Log folders only: how many `*.log` files it holds (null when too many to count). */
  files?: number | null;
}

/** The `program` object of `llamacpp status` (docs/CLI_REFERENCE.md). */
export interface CliLlamaProgram {
  /** The folder llama-server is in; the target when it is not installed. */
  folder: string;
  /** The folder it belongs in. */
  target: string;
  found: boolean;
  /** Installed outside the folder it belongs in. */
  elsewhere: boolean;
  /** The last failed move to the target, or null. */
  error: { code: string; detail?: string; need_gb?: number; free_gb?: number } | null;
  /** The first folder still holding old program files a move could not remove, or null. */
  leftover: string | null;
  /** Every such folder (absent from an older tool, which noted only one). */
  leftovers?: string[];
}

/** The read of the llama.cpp runner, after the engine status (one place, for the check and its tests). */
export const LLAMA_ARGS = ["llamacpp", "status", "--format", "json"];

/** True for a `llamacpp status` document with the fields the tab reads. */
function isLlama(doc: unknown): doc is CliLlama {
  const d = doc as Partial<CliLlama> | null;
  return !!d && typeof d === "object" && typeof d.model === "string" && typeof d.next === "string" && Array.isArray(d.quants);
}

/** The gear option that turns the automatic online lookup on or off (C-F; owner ruling O7: on by default). */
export const ONLINE_OPTION = "setup.onlineModelCheck";

/** The arguments of each call, one place each (the tests and the controller use them too). */
export const STATUS_ARGS = ["engines", "status", "--format", "json"];
export const ONLINE_ARGS = ["engines", "online", "--format", "json"];
export const REFRESH_ARGS = ["engines", "online", "--format", "json", "--refresh"];

/**
 * The gear option as the check context offers it. CheckContext (checks/types.ts) does not carry the
 * options yet; until the host adds `option`, the owner's default (on) applies.
 */
export function onlineWanted(ctx: CheckContext): boolean {
  const option = (ctx as CheckContext & { option?: (key: string) => boolean }).option;
  // No option reader: the ruled default, on.
  return typeof option === "function" ? option(ONLINE_OPTION) !== false : true;
}

/** True when a parsed document has the schema it should. */
function hasSchema(doc: unknown, schema: string): boolean {
  return !!doc && typeof doc === "object" && (doc as { schema?: unknown }).schema === schema;
}

/** The legacy EnginesStatus fields, from the built CLI document (contract C-D: adapted here only). */
export function legacyView(cli: CliStatus, online: CliOnline | null, oldStrings: CliOldStrings | null): EnginesStatus {
  const state = cli.default.state === "unknown" ? "current" : cli.default.state;
  return {
    schema: "engines-status.v1",
    ollama: {
      installed: cli.ollama.state !== "not_installed",
      running: cli.ollama.state === "running",
      version: cli.ollama.version,
    },
    gpu: { vram_gb: cli.card.total_gb },
    default: { model: cli.default.tag, state, replaced_by: cli.default.replacement?.tag || null, evidence: [] },
    models: cli.models.map((r) => ({
      tag: r.tag,
      name: r.version || r.name || r.tag,
      size_gb: (r.installed_size_bytes ?? r.download_bytes ?? null) === null ? 0 : Number(r.installed_size_bytes ?? r.download_bytes) / 1e9,
      installed: r.installed === true,
      // Fix: `r.fits === true` turned an unknown fit (null: the list has no memory need for this model, e.g. Hy-MT3-7B)
      // into false, and every screen then said the model needs more graphics card memory than this PC has.
      fits: r.fits,
      vram_need_gb: r.vram_need_gb,
      need_source: r.vram_source,
      license: r.license?.name || "",
      quality: r.measured ?? null,
      in_use: r.is_default,
      state: r.is_default ? state : r.too_big ? "too_big" : r.installed === false ? "not_installed" : "current",
    })),
    list_date: cli.model_list.date || "",
    list_age_days: cli.model_list.age_days ?? 0,
    online: online as unknown as Record<string, unknown> | null,
    redo_count: oldStrings ? oldStrings.total : 0,
    memory: cli.memory || [],
  };
}

/** The check: the status (required), then the online lookup and the old-text count (each on its own). */
export async function runEngines(ctx: CheckContext): Promise<EnginesData> {
  // Up to four commands one after the other. The total stays 4 when the online lookup or the old-text count is not
  // asked, so a skipped step only leaves a gap in the numbering and the total never changes during a run.
  ctx.step?.({ id: "engines_status", index: 1, total: 4 });
  const status = await ctx.cli(STATUS_ARGS);
  // The status is the check: without it there is nothing to show, so it fails the check.
  if (status.reason !== "exit" || status.code !== 0 || !hasSchema(status.json, "engines-status.v1")) {
    // A fixed line for the screen; both streams go to the failure log.
    throw new CheckFailed("The engine check gave no result.", status.stdout + status.stderr);
  }
  const cli = status.json as CliStatus;
  const onlineOn = onlineWanted(ctx);
  let onlineResult: CliOnline | null = null;
  let onlineError: string | null = null;
  let onlineDetail: string | undefined;
  let onlineLog: string | undefined;
  if (onlineOn) {
    ctx.step?.({ id: "engines_online", index: 2, total: 4 });
    const online = await ctx.cli(ONLINE_ARGS);
    // A failed lookup is kept apart: the local status above stays current (CLI_REFERENCE.md "offline").
    if (online.reason === "exit" && online.code === 0 && hasSchema(online.json, "engines-online.v1")) {
      onlineResult = online.json as CliOnline;
    } else {
      onlineError = "The online lookup gave no result.";
      onlineDetail = `exit ${online.code ?? online.reason}\n--- stdout ---\n${online.stdout}\n--- stderr ---\n${online.stderr}`;
      // This check repeats every few minutes: the same failure keeps the log already written.
      const before = ctx.previous?.ok ? (ctx.previous.data as EnginesData | null) : null;
      onlineLog = before?.onlineDetail === onlineDetail && before.onlineLog ? before.onlineLog
        : ctx.failureLog?.(`online lookup: ${onlineError}\n${onlineDetail}`);
    }
  }
  let oldStrings: CliOldStrings | null = null;
  // Counted only after a default change (Go back is offered then), for the open project only (B9).
  if (cli.rollback?.available && ctx.project) {
    ctx.step?.({ id: "engines_old", index: 3, total: 4 });
    const old = await ctx.cli(["engines", "old-strings", "--project", ctx.project.name, "--format", "json"]);
    // A count that fails is simply not shown; it never hides the status.
    if (old.reason === "exit" && old.code === 0 && hasSchema(old.json, "engines-old-strings.v1")) {
      oldStrings = old.json as CliOldStrings;
    }
  }
  // The llama.cpp runner's status: read only and offline (it reads memory, files and `llama-server --version`). A
  // failure or an older tool without the command leaves it out; the Engine tab then shows no llama.cpp card.
  ctx.step?.({ id: "engines_llama", index: 4, total: 4 });
  const llama = await ctx.cli(LLAMA_ARGS);
  const llamacpp = llama.reason === "exit" && llama.code === 0 && isLlama(llama.json) ? llama.json : null;
  return { ...legacyView(cli, onlineResult, oldStrings), cli, onlineResult, onlineError, onlineDetail, onlineLog, onlineOn, oldStrings,
    llamacpp };
}

export const kind: CheckDefinition<EnginesData> = {
  kind: "engines",
  run: runEngines,
  // Start-up, window focus once the result is 5 minutes old (an Ollama installed or started outside the
  // tool is noticed without a button) and every 10 minutes while a screen shows it (plan 4A.1). The engine
  // check reads no project file.
  triggers: { startup: true, focus: true, everyMs: 10 * 60 * 1000, maxAgeMs: 5 * 60 * 1000 },
  needsFolder: false,
  // One result serves every window, except while Go back is offered: the old-text count made then is of the
  // open project only, and another project's window must not show it.
  machineWide: (data) => !!data?.cli && !data.cli.rollback?.available,
};
