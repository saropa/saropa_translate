/*
 * Setup > Engine (plan 7.2 and 8; plans/history/2026.12/2026.12.13/engine_upgrade.md 4, 6, 7 and B8 to B10; WOW 3).
 *
 * Owner rulings this tab follows (BUILD_PLAN.md, end):
 *   - Setup opens with a flowchart of the setup chain: Ollama -> Models -> Project translation files ->
 *     Ready to translate. Each node has a status (color, border, icon, word), its current version and a
 *     tappable next step. A broken node marks the nodes after it as waiting.
 *   - Every model is shown with its version stated plainly ("Qwen 3, 8B"), plus tag, size, installed
 *     build and date. A newer model is a suggested upgrade beside the current one, never replacing it.
 *   - Anything out of date shows the exact command line (selectable, Copy), a button that runs that
 *     same command (inline confirm, progress, log, result) and Re-check, which also runs by itself
 *     after an update. The command shown and the command run come from one source: the engines JSON.
 *   - Ollama's status is shown on its step card only. The other engines (online services, and NLLB for
 *     developers) stay on screen together, one row each with its own status; a result updates only its
 *     own row. NLLB: status only, developer only.
 *   - Checks run by themselves (no "Check" or "Show" buttons; Re-check on out-of-date items is the one
 *     exception). The online version lookup runs by itself at most once a day (checks/kinds/engines.ts).
 *
 * The controller only shapes check results into a view model and starts runs through the run service;
 * every word the screen shows is a key of dashboard/strings/engines.en.json. Confirmation texts and run
 * labels are extension strings (vscode.l10n through ctx.t).
 *
 * No vscode import: tested without VS Code.
 */
import { safe } from "../../errorReport";
import { CauseCard, causeCard } from "../../causes";
import type { Cause } from "../../progressLine";
import { fromStore as ratingFromStore, RatingView } from "../ratingView";
import { EnginesData, CliModelRow, CliCommand, CliOnline, REFRESH_ARGS } from "../../checks/kinds/engines";
import { KeysData } from "../../checks/kinds/keys";
import { SettingsData } from "../../checks/kinds/settings";
import { CheckResult, PrereqData, ProjectCheck } from "../../checks/types";
import { CHECKS_ANCHOR, CHECKS_OP, ChecksView, checksView, runCheckModel } from "./enginesChecks";
import { SIGNIN_ANCHOR, SigninPending, SigninView, runSignin, signinConfirm, signinView } from "./enginesSignin";
import { StartOllamaData, canStartOllama, startOllama, startOllamaKey } from "../ollamaStart";
import { setupLevel, StatusLevel } from "../status";
import { ConfirmRequest, ControlSpec, TabContext, TabController } from "../tab";
import { stepped } from "../steps";
import { RunOutcome } from "../runService";
import { UndoLine, clearUndo, isUndoData, offerUndo, runUndo, undoKey, undoLine } from "../undo";
import { onFailureRelease } from "./tabTrap";
import { BlobsView, blobsView, handleBlobsOp, releaseBlobsBusy, isBlobsPending, repeatBlobs, runBlobsPending } from "./enginesBlobs";
import { releaseDataBusy, DATA_ANCHOR, DATA_KEY_PREFIX, DATA_OPS, DataView, dataView, handleDataOp, isDataPending, runDataPending } from "./enginesData";
import { EXPORT_ANCHOR, EXPORT_OPS, ExportView, exportView, handleExportOp, releaseExportBusy } from "./enginesExport";
import { releaseFoldersBusy, FOLDERS_ANCHOR, FOLDER_OPS, FoldersView, foldersView, handleFolderOp, isFolderPending, runFolderPending } from "./enginesFolders";
import { releaseProgramBusy, PROGRAM_ANCHOR, PROGRAM_OPS, ProgramView, handleProgramOp, isProgramPending, programView, runProgramPending } from "./enginesProgram";
import { confirmSetting, EnginesSettingsView, handleSettingOp, SettingPending, settingsView } from "./enginesSettings";
import { realFiles } from "../../checks/kinds/bench";
import { SpeedPending, speedChanged, speedConfirm, speedData, speedHandle, speedNothingRun, speedSection } from "./benchmarkSpeed";
import { releaseLlamaBusy, LLAMA_ANCHOR, LLAMA_FOLDERS_CARD, LLAMA_STATUS_ANCHOR, LLAMA_OLLAMA_ANCHOR, LLAMA_OPS, LlamaStatusCard, LlamaView, handleLlamaOp, inLlamaCard, isLlamaPending, isLlamaTag, llamaStatus, llamaStatusCard, llamaUseArgs, llamaView, releaseLlamaModel, runLlamaPending } from "./enginesLlamacpp";
import { modelName } from "../../checks/kinds/bench";

// ---- the view model sent to the screen -----------------------------------------------------------

/** A button or link on the screen: the op it sends and the string key of its label. */
export interface ViewAction {
  op: string;
  args?: Record<string, unknown>;
  /** Key in dashboard/strings/engines.en.json. */
  label: string;
  params?: Record<string, string | number>;
  /** What the click does, so the label can say it (style guide 7.4 and 7.5): download, model run, online. */
  gate?: "download" | "model" | "online" | "write" | "delete";
  /** A VS Code command the click runs on the screen's side, with no op (Open Folder, open another tab). */
  command?: string;
  /**
   * The argument handed to `command`: the tab to open, or the tab and its focus (W10: `["languages", { pick: "source" }]`
   * opens Setup > Languages with VS Code's file picker for the English file).
   */
  commandArg?: string | [string, Record<string, string>];
  /** The click scrolls to this part of the tab (a warning whose fix is the list further down). */
  scrollTo?: string;
  /** A page the action opens in the browser; drawn as a link (the only way a webview opens one). */
  url?: string;
}

/** The out-of-date block of a node or row (owner ruling): command with Copy, run button, Re-check. */
export interface OutOfDate {
  /** String key of the sentence ("Ollama {latest} is out; this PC has {current}."). */
  text: string;
  params: Record<string, string | number>;
  /** The exact command line; null when this PC has no command for it (then the download page). */
  command: string | null;
  run: ViewAction | null;
  /** The download page when no command can run here. */
  url: string | null;
  recheck: ViewAction;
}

/** The Ollama step's id, which is also the card of its confirmation and refused-start line. */
const ENGINES_OLLAMA_ANCHOR = "ollama";

/** One node of the setup flowchart. */
export interface FlowNode {
  id: "ollama" | "models" | "files" | "ready";
  /**
   * "waiting": a node before it is broken, so this one cannot be judged yet. "neutral": a plain fact or
   * an optional offer (a suggested upgrade); nothing is wrong and nothing blocks, so it is never yellow.
   */
  level: StatusLevel | "waiting" | "neutral";
  /** The step is unfinished, so the steps after it cannot be judged. Separate from the color. */
  blocks?: boolean;
  /** String key of the status word, and of the one-line detail with its params. */
  word: string;
  detail: string;
  params: Record<string, string | number>;
  /** The current version ("Ollama 0.40.16", "Qwen 3, 8B"), or null when none is known. */
  version: string | null;
  /** The node's next step; the first one in the chain is the tab's one primary button. */
  next: ViewAction | null;
  /** The next step is a page to open (download page) rather than an op. */
  link: { label: string; url: string } | null;
  /** The command line behind `next`, selectable with Copy (null when the step runs no command). */
  command: string | null;
  outdated: OutOfDate | null;
  /** Why the last confirmed Start Ollama of this step started nothing; absent otherwise. */
  note?: string;
  /**
   * The open project's name, set only on the Translation files step (the one step about a project's own text) and only
   * while a project is open. The card then says "This project: {name}" so the scope is clear on a This PC screen.
   */
  projectName?: string;
  /**
   * The inline action that clears a warning which has no step of its own (Re-check, open the folder, go to
   * the list that holds the fix). Owner rule: a warning without a control in the same card is not a
   * warning. Never the tab's primary step.
   */
  clear?: ViewAction | null;
  /**
   * The model in use, for the Model step only (owner ruling: the version is critical, so the step shows
   * the plain version plus tag, size, installed date and build). Null on the other steps.
   */
  model: { tag: string; size: string | null; installedDate: string | null; build: string | null } | null;
  /**
   * When the check behind this step last ran (ISO), or null/absent when unknown. The screen draws it only
   * for a failed check (the last good time); otherwise the header's "Checked" is the only check time.
   */
  checkedAt?: string | null;
  /**
   * True when the check behind this step failed, so `checkedAt` is the last GOOD time, not a fresh one. The
   * screen words the line as "Last successful check" then, so an old time never reads as a passed check.
   */
  checkFailed?: boolean;
  /**
   * The card-scoped Recheck: reads only this step's own check again (op `recheckCard`). Null for a step with
   * no check of its own (Ready). Shown only beside a failed check's last-good-time line.
   */
  recheckCard?: ViewAction | null;
  /**
   * Why this step's own check failed, in the check's own plain words, so the card itself says what failed, why and
   * what to do instead of pointing at another tab. `log` is the failure log path (the view builder turns it into
   * `logRef`, the token behind Open Log); `why` is the raw named cause (worded into `cause` by the view builder).
   */
  failure?: { line: string; log: string | null; logRef?: string | null; why?: Cause; cause?: CauseCard } | null;
}

/**
 * Online service names as the services write them. The key list only has lower-case ids ("deepl"),
 * which read as a typo on screen (visual pass 1); an id not listed gets its first letter capitalized.
 */
const SERVICE_NAMES: Record<string, string> = {
  deepl: "DeepL", google: "Google Translate", azure: "Microsoft Translator", microsoft: "Microsoft Translator",
  openai: "OpenAI", anthropic: "Anthropic", libre: "LibreTranslate", libretranslate: "LibreTranslate",
};

/** The display name of an online service id ("deepl" -> "DeepL"). */
export function serviceName(id: string): string {
  return SERVICE_NAMES[id.toLowerCase()] || (id ? id.charAt(0).toUpperCase() + id.slice(1) : id);
}

/** One engine row (each online service, NLLB for developers). Ollama has no row: its step card says it. */
export interface EngineRow {
  id: string;
  name: string;
  /**
   * "checking" until this row's own check has a result. "neutral" is a plain fact that is neither good
   * nor a warning (old NLLB: files found, never run here). Null is the neutral "not in use": no badge, no
   * border. Neither neutral form ever counts toward the tab's badge or "Needs attention".
   */
  level: StatusLevel | "neutral" | null;
  word: string;
  detail: string;
  params: Record<string, string | number>;
  /** Online service rows: whether a key is stored, and the key actions. */
  key: null | { stored: boolean; canSet: boolean; canDelete: boolean };
  devOnly: boolean;
  /** Inline actions of the row besides the folder picker (a legacy engine: hide it). Absent when there are none. */
  actions?: ViewAction[];
  /**
   * The model or variant in use, shown as the row's title in place of the name (like a Qwen row shows
   * its version): "NLLB-200 3.3B, CTranslate2 float16". Null when none is known.
   */
  variant: string | null;
  /** The short revision beside the variant (the Hugging Face hash), null when none. */
  revision: string | null;
  /** String key of the version line for a row with no model version of its own (an online service). */
  versionNote: string | null;
  /** The model folder in use (NLLB), shown once on the row; null for rows with no folder. */
  folder: string | null;
  /** The row offers Set Model Folder (NLLB, developer view). It stores a path; it runs nothing. */
  pickFolder: boolean;
  /** The result of the last Set Model Folder click, shown on the row; null when none. */
  note: { level: StatusLevel; line: string } | null;
}

/** An engine the owner hid, kept in a short list so it can be shown again. */
export interface HiddenEngine {
  id: string;
  name: string;
  show: ViewAction;
}

/** One model row of the table. Measured numbers are null when not tested (shown gray, never 0). */
export interface ModelRow {
  tag: string;
  modelId: string;
  version: string;
  // "neutral" is an optional offer (the suggested row): informational, never a warning.
  level: StatusLevel | "neutral" | null;
  word: string | null;
  /** "current", "suggested" (a newer model that fits), "too_big", "older" or "other". */
  role: "current" | "suggested" | "too_big" | "older" | "other";
  installed: boolean | null;
  sizeText: string | null;
  build: string | null;
  installedDate: string | null;
  fits: boolean | null;
  needGb: number | null;
  needSource: string;
  brokenPct: number | null;
  goodPct: number | null;
  wrongPct: number | null;
  sample: number | null;
  testDate: string | null;
  /**
   * The check rating n/10 from the measured store (overall, with per-language ratings and notes), or null: not tested
   * (gray, never 0). Measured only; a vendor figure never reaches it (screens/ratingView.ts).
   */
  rating: RatingView | null;
  license: string | null;
  inUse: boolean;
  /** The download command a person can type, for Copy. */
  command: string | null;
  /** The row menu: only what applies (kit menu). */
  actions: ViewAction[];
  /**
   * The inline control that clears this row's yellow or red badge (a button on the row itself, not only
   * the "..." menu). Null for a row without a warning. A row with a warning has this or `fixText`.
   */
  fix: ViewAction | null;
  /** String key of the plain sentence that says what to do when no button can do it (a model too big for the card). */
  fixText: string | null;
  /**
   * The visible "Use This Model" act of a model on this PC that fits the card and is not in use. Root cause of the
   * owner bug "clicking a model on the Models tab does not choose it": the only control that made a model the one
   * translations use sat inside the hidden "..." menu, so a row offered no visible choice. Null when the model
   * cannot be chosen (in use, not on this PC, too big, a local file).
   */
  use: ViewAction | null;
}

/** The upgrade card (plan 8): a better measured model fits this PC. */
export interface UpgradeCard {
  current: { tag: string; version: string };
  suggested: { tag: string; version: string; sizeText: string | null; installed: boolean | null; spareMb: number | null };
  /** Measured numbers of both, or null (not tested). */
  numbers: { current: ModelRow["goodPct"]; suggested: ModelRow["goodPct"]; currentWrong: number | null; suggestedWrong: number | null; sample: number | null } | null;
  /** The trial result when one ran (on This PC > Models): passed of total for both. */
  trial: { newPassed: number; oldPassed: number; total: number } | null;
  /** The card's main step: download, try (opens This PC > Models), or make default. */
  step: ViewAction;
  /** The download command behind a Download step, for Copy. */
  command: string | null;
}

/** The cards a download can be clicked in, so the only ones a "too old" block or its Update click may name. */
// "top" is the "Translating with" line of Setup > Models: its download, model change and Undo report right there.
export const DOWNLOAD_CARDS = ["upgrade", "models", "table", LLAMA_OLLAMA_ANCHOR, "top"] as const;
export type DownloadCard = typeof DOWNLOAD_CARDS[number];

/**
 * Ollama refused a download because it is too old for the model (cause ollama_too_old). The card the download
 * was clicked in says so, and the newest-Ollama lookup that ran by itself afterwards ends in exactly one of:
 * Update Ollama (with its inline confirmation in this same card), a sentence with the download page (no
 * command updates Ollama on this PC, or no newer release is out), or a sentence with Look Again (the lookup
 * got no answer). Style guide 7.11: the warning never stands without its fix.
 */
export interface OllamaTooOld {
  anchor: DownloadCard;
  tag: string;
  version: string;
  /** The refusal as the cause words it ("Ollama is too old for this model: <Ollama's own words>."). */
  line: string;
  /** checking: the lookup runs (its progress is the run bar in this card's slot). */
  state: "checking" | "update" | "manual" | "current" | "failed";
  /** String key of the sentence after the lookup, or null while it runs. */
  help: string | null;
  params: Record<string, string | number>;
  /** Update Ollama, only when a newer release is out and this PC has the update command. */
  update: ViewAction | null;
  /** Ollama's download page, when no button can update it here. */
  url: string | null;
  /** Look Again, when the lookup got no answer. */
  again: ViewAction | null;
}

/** After a default change: go back, remove the old model, find texts made by the old one. */
export interface FollowUps {
  /**
   * Plain sentence facts for the Go Back button: the model that is the default now, the one Go Back returns to and
   * whether that one was the automatic pick. Null when no Go Back is offered. Fix: the button read "Go Back to X"
   * with no word on what it went back from or why.
   */
  goBackWhy: { current: string; previous: string; auto: boolean } | null;
  goBack: ViewAction | null;
  remove: { action: ViewAction; endsGoBack: boolean }[];
  oldTexts: number | null;
}

/**
 * What a one-click Make Default left behind: the new default's version and, when a previous default is
 * known, an inline Undo that switches back. Kept in memory until dismissed, undone or the next change.
 */
export interface DefaultChange {
  /** Plain version of the model that is now the default ("Qwen 3.5, 9B"). */
  version: string;
  /** Switch back to the previous default; null when none was known. */
  undo: ViewAction | null;
  /** Dismiss the notice (clears the Undo too). */
  dismiss: ViewAction;
  /** The card the click was made in, so the screen draws the notice there; null: the top part of the page. */
  anchor?: DefaultCard | null;
}

/** The cards a default change can be clicked in: every download card, and the follow-up section (Go Back). */
const DEFAULT_CARDS = [...DOWNLOAD_CARDS, "follow"] as const;
export type DefaultCard = typeof DEFAULT_CARDS[number];

/**
 * A default that was saved while the llama.cpp model could not be turned off, so translations still use that model.
 * Drawn in the card the click was made in: what failed, why, Try Again and the log.
 */
export interface LlamaKept {
  anchor: DefaultCard;
  /** Plain version of the model that was saved as the default. */
  version: string;
  /** Why turning the larger model off failed, in the tool's words. */
  reason: string;
  /** Token behind Open Log, or null when no log was written. */
  logRef: string | null;
  retry: ViewAction;
}

/** What the controller remembers of that failure; `change` becomes the Make Default notice once Try Again works. */
interface LlamaKeptMemory {
  anchor: DefaultCard;
  reason: string;
  log: string | null;
  change: DefaultChangeMemory;
}

/** What the controller remembers of a Make Default click (tags and versions; only text reaches the screen). */
interface DefaultChangeMemory {
  version: string;
  previousTag: string | null;
  previousVersion: string | null;
  /**
   * The tag this change made the default. Undo is offered only while the status still names it as the default, so
   * an Undo never writes over a newer change made elsewhere (the command line, another window). Absent in memory
   * saved by an older build: then the Undo is offered as before.
   */
  tag?: string;
  /**
   * The card the click was made in. Fix: the success notice was always drawn in the top part of the page, so a click
   * on a row of the model table, far below, showed nothing next to the button and read as "does nothing". The notice
   * now opens in the card of the click. Absent in memory saved by an older build: then the top part is used.
   */
  anchor?: DefaultCard;
}

/** The result line under Read Model Licenses: the two counts, or the words of a refused start. */
export type LicenseResult = { recorded: number; needPerson: number } | { note: string };

export interface EnginesView {
  /**
   * The larger model that runs split across card, memory and disk through the hub's llama.cpp server
   * (enginesLlamacpp.ts); absent or null when this PC cannot run it.
   */
  llamacpp?: LlamaView | null;
  /** The llama.cpp status card (enginesLlamacpp.ts llamaStatusCard); null with a tool that reports no llama.cpp status. */
  llamaStatus?: LlamaStatusCard | null;
  /** The headline state. */
  status: "not_checked" | "ok" | "attention" | "problem" | "failed" | "unavailable";
  checkedAt: string | null;
  /** Prerequisite card (plan 4.2) when Python or the tool files are missing. */
  unavailable: null | { reason: PrereqData["state"]; minimum: string; level: StatusLevel };
  /** A step of the chain is unfinished, so the headline says setup is not finished. */
  blocked: boolean;
  /**
   * The failure of the engine check, with the last good result still drawn below. `line` is Python's
   * own words, kept for tests and logs only: the screen shows its plain sentence instead, since the raw
   * line named "Python" and file names (visual pass 1). `logRef` is the token behind Open Log.
   */
  error: null | { line: string; log: string | null; logRef?: string | null; lastGoodAt: string | null;
    /** The failed check's named cause: raw from the view builder (why), worded for the card (cause). */
    why?: Cause; cause?: CauseCard };
  flow: FlowNode[];
  /** The tab's one primary action (also drawn on its node), or null when all is well. */
  primary: ViewAction | null;
  upgrade: UpgradeCard | null;
  followUps: FollowUps | null;
  engines: EngineRow[];
  /** Engines the owner hid; each has a Show action, so hiding is always reversible. */
  hiddenEngines: HiddenEngine[];
  models: ModelRow[];
  /** Read Model Licenses on the models card; null until a model is downloaded. */
  readLicenses: ViewAction | null;
  /** What the last Read Model Licenses click recorded, or why it never started; null before a click. */
  licenses: LicenseResult | null;
  /** The graphics card and free disk, for the table's caption. */
  machine: { cardGb: number | null; freeText: string | null; storePath: string | null; storeSource: string | null; lowDisk: boolean; listDate: string | null; listStale: boolean; listAge: number | null };
  online: { state: "off" | "never" | "checked" | "offline" | "failed"; at: string | null; line: string | null; lookNow: ViewAction | null };
  /** The project's languages for "Use for One Language" (picker, never a typed field). */
  languages: { locale: string; name: string }[];
  keysNote: string | null;
  dev: boolean;
  /**
   * The settings that belong beside the models (settings UI plan 4.4): the fixed model, the pinned
   * model, the key source switch and the per-model fallbacks. Null until the tool sent its settings.
   */
  settings: EnginesSettingsView | null;
  /** Unused Ollama files, stores and models (enginesBlobs.ts); filled by the controller from what it remembers. */
  blobs: BlobsView | null;
  /** Ollama's logs and downloads: sizes, cleanup and their move (enginesData.ts); null off Windows. */
  ollamaData: DataView | null;
  /** The Ollama program folder and its move (enginesProgram.ts); null when there is nothing to move here. */
  program: ProgramView | null;
  /** The folder rows of Folders and disk: path, size, free space and the buttons that change each (enginesFolders.ts). */
  folderRows: FoldersView | null;
  /** The Start Ollama at sign-in card (enginesSignin.ts); null with a tool that reports no sign-in facts. */
  signin: SigninView | null;
  /** The Export Settings card (enginesExport.ts); set by the controller, absent in a view built without one. */
  exportSettings?: ExportView | null;
  /** The closed Model checks section (enginesChecks.ts); set by the controller, null when there is no installed model. */
  checks?: ChecksView | null;
  /** The closed Speed test section; set by the controller (benchmarkSpeed.ts speedSection). */
  speed?: ReturnType<typeof speedSection>;
  /** The notice after a one-click Make Default ("Default is now X" + Undo), or null. */
  defaultChange: DefaultChange | null;
  /**
   * The Undo line of the newest per-language model change (Use for One Language, Use the Default), drawn under the
   * model table's run slot (plan 6b and 9.8); null when there is none.
   */
  localeUndo: UndoLine | null;
  /** Counts the requests to show the model folders (another screen's link); the page opens that section once per count. */
  showFolders: number;
  /** A download Ollama refused as too old, with the newer-Ollama lookup's result, or null (filled by the controller). */
  tooOld: OllamaTooOld | null;
  /** A saved default that translations do not use yet (the llama.cpp model could not be turned off), else null. */
  llamaKept?: LlamaKept | null;
}

// ---- reading the checks --------------------------------------------------------------------------

/** The newest data of a check: this run's, else the last good one kept beside a failure. */
function dataOf<T>(result: CheckResult<T> | null): T | null {
  if (!result) {
    return null;
  }
  return result.ok ? result.data : result.lastGood?.data ?? null;
}

/** A share 0..1 as a whole percent with one decimal kept for small numbers (the screen formats it). */
function pctOf(rate: number | null | undefined): number | null {
  return rate === null || rate === undefined ? null : Math.round(rate * 1000) / 10;
}

/** "6.6 GB" for bytes, or null. */
export function gbText(bytes: number | null | undefined): string | null {
  return bytes === null || bytes === undefined ? null : `${(bytes / 1e9).toFixed(1)} GB`;
}

/** An Ollama command step usable by the button: a line and an argv. */
function usable(step: CliCommand | undefined): step is { line: string; argv: string[] } {
  return !!step && !!step.line && Array.isArray(step.argv) && step.argv.length > 0;
}

const RECHECK: ViewAction = { op: "recheck", label: "engines.action.recheck", gate: "online" };

/** Writes only the tool's own data and uses no network, so the click needs no confirmation. */
const READ_LICENSES: ViewAction = { op: "learn", label: "engines.action.read_licenses", gate: "write" };

/** What a suggested model's action is, by kind; null from the decider means no action. */
export type SuggestedActionKind = "showUpgrade" | "download" | "trial" | "makeDefault";

/** The facts that decide a suggested model's action. */
export interface SuggestedActionInput {
  /** On this PC: true yes, false no, null/undefined not known. */
  installed: boolean | null | undefined;
  /** The offer was set aside with Not Now. */
  dismissed: boolean;
  /** The upgrade card above the table is drawn (it carries the act). */
  cardDrawn: boolean;
  /** A trial of the model against the default has been done. */
  trialDone: boolean;
  /** The row may become the default (it fits and is not a local file); the card needs no such check. */
  canMakeDefault: boolean;
  /** The model has a download size to name in the label. */
  hasSize: boolean;
}

/**
 * The one decision for a suggested model's action. Both the upgrade card and the suggested row ask here, so
 * the two can never disagree. Card drawn: Download when missing, else Try in Models until a trial exists,
 * else Make Default. Card not drawn: the row carries the act itself: Show Suggestion Again (set aside),
 * Download (not on this PC) or Make Default (on this PC and allowed); a trial is never offered on the row.
 * Labels differ by surface (the row's name the model already shown on the row).
 */
export function suggestedAction(i: SuggestedActionInput): { kind: SuggestedActionKind; label: string } | null {
  if (i.cardDrawn) {
    // The card is the action: the plan's order is download, then try, then make default.
    if (i.installed === false) {
      return { kind: "download", label: i.hasSize ? "engines.action.download_size" : "engines.action.download" };
    }
    return i.trialDone ? { kind: "makeDefault", label: "engines.action.make_default" }
      : { kind: "trial", label: "engines.action.trial" };
  }
  // No card: the set-aside offer comes back first (a download would hide that it was set aside).
  if (i.dismissed) {
    return { kind: "showUpgrade", label: "engines.action.show_upgrade_model" };
  }
  if (i.installed === false) {
    return { kind: "download", label: i.hasSize ? "engines.action.download_row_size" : "engines.action.download_row" };
  }
  // Already on this PC: no download is offered, only the switch, and only when the row may offer it.
  if (i.installed && i.canMakeDefault) {
    return { kind: "makeDefault", label: "engines.action.make_default" };
  }
  return null;
}

/** The model row the table shows for one CLI row. */
function modelRow(r: CliModelRow, cli: EnginesData["cli"], dismissed: string | null): ModelRow {
  // Only the tool's chosen replacement is the suggestion. Fix: every newer model that fits was marked
  // "suggested", so two rows were flagged although the upgrade card offers one.
  const isSuggested = !r.is_default && cli.default.replacement?.tag === r.tag;
  const role: ModelRow["role"] = r.is_default ? "current" : r.too_big ? "too_big" : isSuggested ? "suggested"
    : r.relation === "older" ? "older" : "other";
  let level: StatusLevel | "neutral" | null = null;
  let word: string | null = null;
  // The default model's row carries the default's state; a suggested upgrade is only an offer.
  if (r.is_default) {
    const s = cli.default.state;
    // "old" gets no status here: the upgrade is flagged once, on the suggested row; this row just says in use.
    if (s !== "old") {
      // Too big is neutral on the row (UI plan section 6): nothing on this PC can make the card larger. The
      // setup step above carries the one warning and says to pick a smaller model.
      // The current state's words are "In use" only: "up to date" is the Model step's own status.
      level = s === "current" ? "ok" : s === "unknown" ? "attention" : s === "too_big" ? "neutral" : setupLevel(`models.${s}`);
      // "unknown" is the plain "In use": the current model's row uses it too.
      word = `engines.model.state.${s === "current" ? "unknown" : s}`;
    }
  } else if (role === "suggested") {
    // Fix: this was "attention" (yellow warning), but nothing is wrong with the model in use; the upgrade
    // is optional, so the row is neutral information.
    level = "neutral";
    word = "engines.model.state.suggested";
  }
  const actions: ViewAction[] = [];
  const params = { version: r.version, size: r.download_text || "" };
  // Not on this PC: Download (a download; the click is the go-ahead). The row already names the model, so its
  // label carries only the size.
  if (r.installed === false && !r.too_big) {
    actions.push({ op: "download", args: { tag: r.tag }, label: r.download_text ? "engines.action.download_row_size" : "engines.action.download_row",
      params, gate: "download" });
  }
  // On this PC and not the default: it can become the default or be removed. These are menu items, so each label
  // names the model ("Use This Model" did not say which).
  if (r.installed && !r.is_default && r.fits !== false && !r.model_id.startsWith("local:")) {
    actions.push({ op: "makeDefault", args: { tag: r.tag }, label: "engines.action.make_default", params, gate: "write" });
  }
  if (r.installed && !r.model_id.startsWith("local:")) {
    actions.push({ op: "useForLanguage", args: { tag: r.tag }, label: "engines.action.use_language", params, gate: "write" });
  }
  if (r.installed && !r.is_default) {
    actions.push({ op: "remove", args: { tag: r.tag }, label: "engines.action.remove", params, gate: "delete" });
  }
  // A license text the model list points to: downloaded only on this click.
  if (r.license?.source_url) {
    actions.push({ op: "license", args: { tag: r.tag }, label: "engines.action.license", params, gate: "online" });
  }
  // A suggested upgrade that was set aside with Not Now can be brought back from its row.
  if (role === "suggested" && dismissed && dismissed === r.tag) {
    // Its own string: the setup step's button of the same act has no model name to fill in.
    actions.push({ op: "showUpgrade", label: "engines.action.show_upgrade_model", params });
  }
  // A badge on the row must come with its fix on the row (owner rule: no warning without its control). The
  // "..." menu alone does not count: it hides the act. Rows without a warning get none.
  let fix: ViewAction | null = null;
  let fixText: string | null = null;
  // The neutral suggested row is not a warning. It draws no fix while the upgrade card above it is drawn (the
  // card is the action); when the card is absent the suggested branch below gives the row its own button.
  if (r.is_default && cli.default.state === "too_big") {
    // Neutral, but the model in use still cannot run: the row keeps the plain sentence saying where to look.
    // No button on the row can pick another model.
    fixText = "engines.model.fix.too_big";
  } else if (level === "attention" || level === "problem") {
    // Not on this PC: its Download. Fit not known: read the PC again.
    fix = actions.find((a) => a.op === "download") || RECHECK_LOCAL;
  } else if (role === "suggested" && !(cli.default.state === "old" && dismissed !== r.tag)) {
    // Fix: the suggested row was left with no visible button on the assumption that the upgrade card above it
    // is the action. That card is drawn only while the default is "old" and the offer is not set aside, so
    // otherwise the offered model had no Download or Use button anywhere but the hidden "..." menu. The row
    // now carries the act itself: bring the offer back (set aside), Download (not on this PC), or Make Default
    // (already on this PC, so no download is offered).
    // The shared decider picks the act; the row's own action of that kind (same op, label and gate) is the fix.
    const pick = suggestedAction({ installed: r.installed, dismissed: !!dismissed && dismissed === r.tag, cardDrawn: false,
      trialDone: false, canMakeDefault: r.fits !== false && !r.model_id.startsWith("local:"), hasSize: !!r.download_text });
    // Invariant: a suggested row is never default or too big, so each kind the decider returns here has its
    // action built above under the same conditions (showUpgrade: set aside; download: installed false; makeDefault:
    // installed and canMakeDefault); the find cannot miss.
    fix = (pick && actions.find((a) => a.op === pick.kind)) || null;
  }
  return {
    tag: r.tag, modelId: r.model_id, version: r.version, level, word, role, fix, fixText,
    // The row's own make-default action, drawn as a visible button (see ModelRow.use).
    use: actions.find((a) => a.op === "makeDefault") || null,
    installed: r.installed, sizeText: gbText(r.installed_size_bytes) || r.download_text, build: r.installed_build,
    installedDate: r.installed_date, fits: r.fits, needGb: r.vram_need_gb, needSource: r.vram_source,
    brokenPct: pctOf(r.measured?.broken_rate), goodPct: pctOf(r.measured?.good_rate), wrongPct: pctOf(r.measured?.wrong_rate),
    sample: r.measured?.sample ?? null, testDate: r.measured?.date ?? null,
    rating: ratingFromStore(r.measured?.rating),
    license: r.license?.name ?? null, inUse: r.is_default,
    command: r.commands?.pull.line ?? `ollama pull ${r.tag}`, actions,
  };
}

/** The Ollama node: installed, running, version, up to date. */
function ollamaNode(data: EnginesData): FlowNode {
  const cli = data.cli;
  const cmds = cli.ollama_commands;
  const url = cmds?.download_url || "https://ollama.com/download";
  const version = cli.ollama.version;
  // The heading already says Ollama, so the version line is the number alone (each fact once per card).
  const base = { id: "ollama" as const, version: version || null, outdated: null, link: null, command: null, model: null };
  if (cli.ollama.state === "not_installed") {
    // Installed by the command shown when this PC has one (winget, Homebrew, the Linux script); else the page.
    const install = cmds?.install;
    return { ...base, level: setupLevel("ollama.missing"), blocks: true, word: "engines.node.ollama.missing", detail: "engines.node.ollama.missing_detail", params: {},
      next: usable(install) ? { op: "ollama", args: { step: "install" }, label: "engines.action.install", gate: "download" } : null,
      link: usable(install) ? null : { label: "engines.action.get_ollama", url },
      command: usable(install) ? install.line : null };
  }
  if (cli.ollama.state === "not_running") {
    const start = cmds?.start;
    // Installed but stopped is one click from working: a warning, though the later steps still wait.
    // Fix: without a start command this PC has no Start button, and the card showed "Not running" with only
    // Re-check, which cannot start anything. The sentence now says what to do and where, then Re-check.
    return { ...base, level: setupLevel("ollama.stopped"), blocks: true, word: "engines.node.ollama.stopped",
      detail: usable(start) ? "engines.node.ollama.stopped_detail" : "engines.node.ollama.stopped_manual_detail", params: {},
      next: usable(start) ? { op: "ollama", args: { step: "start" }, label: "engines.action.start" } : null,
      command: usable(start) ? start.line : "ollama serve" };
  }
  if (cli.ollama.state === "unchecked") {
    return { ...base, level: "attention", word: "engines.node.ollama.unchecked", detail: "engines.node.ollama.unchecked_detail",
      params: {}, next: null };
  }
  const release = data.onlineResult?.ollama_release || null;
  // Out of date (online lookup): the command, the run button and Re-check (owner ruling).
  if (release && release.update_available && release.latest) {
    const update = cmds?.update;
    const outdated: OutOfDate = {
      text: "engines.outdated.ollama", params: { current: version || "", latest: release.latest },
      command: usable(update) ? update.line : null,
      run: usable(update) ? { op: "ollama", args: { step: "update" }, label: "engines.action.update_ollama", params: { latest: release.latest }, gate: "download" } : null,
      url: usable(update) ? null : url, recheck: RECHECK,
    };
    return { ...base, level: "attention", word: "engines.node.ollama.outdated", detail: "engines.node.ollama.outdated_detail",
      params: { latest: release.latest }, next: outdated.run, outdated, command: outdated.command };
  }
  // Up to date when the lookup said so; otherwise running, with the lookup state said beside it.
  const known = release && release.update_available === false;
  return { ...base, level: "ok", word: "engines.node.ollama.running",
    detail: known ? "engines.node.ollama.current_detail" : "engines.node.ollama.running_detail", params: {}, next: null };
}

/**
 * Re-check without the online lookup: reads the local state again.
 * Fix: this was op "recheck", which runs the online version lookup (REFRESH_ARGS) although the button carried no
 * online marker, so a "local" re-check went online unannounced. It is now the card-scoped read-only check
 * (`recheckCard`, whitelisted kinds only), which never leaves the PC.
 */
const RECHECK_LOCAL: ViewAction = { op: "recheckCard", label: "engines.action.recheck", args: { kind: "engines" } };
/** The same local re-check for the project's files step (its own check kind, not the engines one). */
const RECHECK_FILES: ViewAction = { op: "recheckCard", label: "engines.action.recheck", args: { kind: "project" } };
/**
 * Reads the stored service keys again. Fix: the failed keys row used RECHECK_LOCAL (the engines check), so
 * the check that had failed was never run again and the row stayed red whatever the user clicked.
 */
const RECHECK_KEYS: ViewAction = { op: "recheckCard", label: "engines.action.recheck", args: { kind: "keys" } };
/** The check kinds a card's re-check may ask for: local, read-only ones only. */
const CARD_CHECKS = ["engines", "project", "keys"] as const;

/**
 * A step's own copy of a re-check. The step name makes it differ from the same re-check drawn elsewhere (a model
 * row, the too-old card): without it, promoting it to the headline would draw each of those as primary too.
 */
const stepCheck = (action: ViewAction, step: FlowNode["id"]): ViewAction => ({ ...action, args: { ...action.args, step } });

/**
 * Give a warning card the control that clears it. A node that is yellow or red but has no step of its own
 * (no button, link or out-of-date block) would show a state the owner cannot act on; this adds the one
 * inline action that moves it toward green. Cards that already have a step, and green or waiting cards,
 * are left as they are.
 */
function withClearAction(n: FlowNode, upgradeDismissed: boolean): FlowNode {
  // The neutral "upgrade suggested" step keeps its link to the offer (or to bring a dismissed offer back),
  // even though it is not a warning.
  const offer = n.level === "neutral" && n.word === "engines.node.models.old";
  if ((n.level !== "attention" && n.level !== "problem" && !offer) || n.next || n.link || n.outdated) {
    return n;
  }
  let clear: ViewAction | null = null;
  if (n.id === "ollama") {
    // Not read yet: reading again is the way out.
    clear = stepCheck(RECHECK_LOCAL, n.id);
  } else if (n.id === "models") {
    if (n.word === "engines.node.models.too_big") {
      // The fix is another model; the table of models below has the choice.
      clear = { op: "scroll", label: "engines.action.choose_model", scrollTo: "models-list" };
    } else if (n.word === "engines.node.models.old") {
      // A better model is suggested: bring its card back when Not Now put it away, else go to it.
      clear = upgradeDismissed ? { op: "showUpgrade", label: "engines.action.show_upgrade" }
        : { op: "scroll", label: "engines.action.go_to_suggestion", scrollTo: "upgrade" };
    } else {
      clear = stepCheck(RECHECK_LOCAL, n.id);
    }
  } else if (n.id === "files") {
    if (n.word === "engines.node.files.no_folder") {
      clear = { op: "command", label: "engines.action.open_folder", command: "vscode.openFolder" };
    } else if (n.word === "engines.node.files.failed") {
      // The files step reads the project, so its re-check is the project check.
      clear = stepCheck(RECHECK_FILES, n.id);
    } else if (n.word === "engines.node.files.no_files") {
      // W10 (UX redesign 7.6): no translation files is cleared by naming the English file, so the button says that
      // act and opens VS Code's picker on Setup > Languages, where the choice and Save to Project live. W9 had it
      // open that page with no picker ("Open Languages"), and before that Overview.
      clear = { op: "command", label: "engines.action.choose_english_file", command: "saropaTranslate.openScreen",
        commandArg: ["languages", { pick: "source" }] };
    } else {
      // Only the source language: Setup > Languages adds languages (the one language page, owner ruling).
      clear = { op: "command", label: "engines.action.open_languages", command: "saropaTranslate.openScreen", commandArg: ["languages", { section: "languages" }] };
    }
  }
  return clear ? { ...n, clear } : n;
}

/** The models node: the default model, its state, a suggested upgrade, a newer build of the same tag. */
function modelsNode(data: EnginesData, waiting: boolean): FlowNode {
  const cli = data.cli;
  const d = cli.default;
  const row = d.row;
  // The model in use with its tag, size, installed date and build, so the version is never in doubt.
  const model = { tag: d.tag, size: gbText(row.installed_size_bytes) || row.download_text || null,
    installedDate: row.installed ? row.installed_date || null : null, build: row.installed ? row.installed_build || null : null };
  const base = { id: "models" as const, version: row.version || d.tag, link: null, outdated: null, command: null, model };
  // Ollama is not usable: the models cannot be judged yet.
  if (waiting) {
    return { ...base, level: "waiting", word: "engines.node.waiting", detail: "engines.node.models.waiting_detail", params: {}, next: null };
  }
  const params = { version: row.version || d.tag, size: row.download_text || "" };
  if (d.state === "not_installed") {
    return { ...base, level: setupLevel("models.not_installed"), blocks: true, word: "engines.node.models.missing", detail: "engines.node.models.missing_detail", params,
      next: { op: "download", args: { tag: d.tag }, label: row.download_text ? "engines.action.download_size" : "engines.action.download", params, gate: "download" },
      command: row.commands?.pull.line ?? `ollama pull ${d.tag}` };
  }
  if (d.state === "too_big") {
    return { ...base, level: setupLevel("models.too_big"), blocks: true, word: "engines.node.models.too_big", detail: "engines.node.models.too_big_detail",
      params: { ...params, need: row.vram_need_gb ?? "", card: cli.card.total_gb ?? "" }, next: null };
  }
  // A newer build of the same tag (only once the digest check is proven; Python leaves it null until then).
  const newer = (data.onlineResult?.builds || []).find((b) => b.tag.toLowerCase() === d.tag.toLowerCase() && b.newer_build === true);
  if (newer) {
    const outdated: OutOfDate = {
      text: "engines.outdated.model", params: { version: params.version }, command: row.commands?.pull.line ?? `ollama pull ${d.tag}`,
      run: { op: "download", args: { tag: d.tag, update: true }, label: "engines.action.update_model", params, gate: "download" },
      url: null, recheck: RECHECK,
    };
    return { ...base, level: "attention", word: "engines.node.models.outdated", detail: "engines.node.models.outdated_detail", params,
      next: outdated.run, outdated, command: outdated.command };
  }
  if (d.state === "old" && d.replacement) {
    // Fix: an old default still works, and the upgrade is optional (Not Now sets it aside), so this step
    // is neutral information, not a yellow warning that would also raise the tab's "Needs attention".
    return { ...base, level: "neutral", word: "engines.node.models.old", detail: "engines.node.models.old_detail",
      params: { ...params, suggested: d.replacement.version || d.replacement.tag }, next: null };
  }
  if (d.state === "unknown") {
    return { ...base, level: "attention", word: "engines.node.models.unknown", detail: "engines.node.models.unknown_detail", params, next: null };
  }
  // No sentence: "the newest model that fits" only restated the "Up to date" status.
  return { ...base, level: "ok", word: "engines.node.models.current", detail: "", params, next: null };
}

/** A failed check's line, log path and named cause, for the card of the step that reads it; null when it carried none. */
function failureOf(result: CheckResult<unknown>): NonNullable<FlowNode["failure"]> | null {
  if (result.ok) {
    return null;
  }
  return { line: result.error?.line || "", log: result.error?.log || null, why: result.error?.cause };
}

/** The project's translation files node, from the project check (Audit > Overview's data). */
function filesNode(project: CheckResult<ProjectCheck> | null, prereq: PrereqData | null): FlowNode {
  const base: Pick<FlowNode, "id" | "version" | "next" | "link" | "command" | "outdated" | "model" | "failure"> = { id: "files" as const, version: null, next: null, link: null, command: null, outdated: null, model: null };
  // No folder open: the project is the open folder, so the step is to open one (no chooser).
  if (prereq && prereq.state === "no_folder") {
    return { ...base, level: "attention", word: "engines.node.files.no_folder", detail: "engines.node.files.no_folder_detail", params: {} };
  }
  const data = dataOf(project);
  if (!data) {
    const failedCheck = !!project && !project.ok;
    // The failure's own words travel with the node (fix for "The Translate tab shows why": no other tab ever did).
    const failure = project && !project.ok ? failureOf(project) : null;
    return { ...base, ...(failure ? { failure } : {}), level: failedCheck ? setupLevel("check.failed") : "checking", blocks: failedCheck, word: project && !project.ok ? "engines.node.files.failed" : "engines.node.checking",
      detail: project && !project.ok ? "engines.node.files.failed_detail" : "engines.node.files.checking_detail", params: {} };
  }
  const kindKey = `engines.files.kind.${data.project?.kind || "unknown"}`;
  // A failed check that still has an older good result: that result is drawn, and the failure is told beside it.
  const keptFailure = project && !project.ok ? failureOf(project) : null;
  if (keptFailure) {
    base.failure = keptFailure;
  }
  // Scope label: only with a project open (the no_folder case returned above) and a name to show.
  const projectName = data.project?.name ? { projectName: data.project.name } : {};
  const params = { kind: kindKey, source: data.source?.locale || "", languages: data.totals?.languages ?? 0 };
  if (data.state === "no_files" || data.state === "failed") {
    // No files yet is a warning; files that could not be read are a failure. Both stop the chain.
    return { ...base, level: setupLevel(`files.${data.state}`), blocks: true, word: `engines.node.files.${data.state}`, detail: `engines.node.files.${data.state}_detail`, params, ...projectName };
  }
  if (data.state === "only_english") {
    return { ...base, level: "attention", word: "engines.node.files.only_english", detail: "engines.node.files.only_english_detail", params, ...projectName };
  }
  return { ...base, level: "ok", word: "engines.node.files.found", detail: "engines.node.files.found_detail", params, ...projectName };
}

/**
 * The headline's button when no step has a next step to run: the clearing control of the first step that stops the
 * chain, or of the "No folder open" step. Fix: a model too big, missing or unreadable files, a stopped or missing
 * Ollama with no command, and a closed folder left the headline with no button (or offered "Choose Languages").
 */
function blockerAction(flow: FlowNode[]): ViewAction | null {
  const stop = flow.find((n) => n.level !== "waiting" && (n.blocks || n.word === "engines.node.files.no_folder"));
  if (!stop) {
    return null;
  }
  // Ollama missing with no install command has only its download page, so the page is the step's action.
  return stop.clear || (stop.link ? { op: "link", label: stop.link.label, url: stop.link.url } : null);
}

/** Mark nodes after a broken one as waiting (owner ruling); the last node says whether all is ready. */
function chain(nodes: FlowNode[]): FlowNode[] {
  let broken = false;
  // The first step that stops the chain: the last node names it.
  let blocker: FlowNode["id"] | null = null;
  const out = nodes.map((n) => {
    // A node after a broken one cannot be judged: it waits, keeping its version for reference.
    if (broken && n.level !== "waiting") {
      const kept = { ...n, level: "waiting" as const, word: "engines.node.waiting", detail: `engines.node.${n.id}.waiting_detail`, params: {},
        next: null, outdated: null, command: null, link: null };
      return kept;
    }
    // Blocking, not color, stops the chain: a stopped engine is only a warning.
    if (n.blocks || n.level === "waiting") {
      broken = true;
      if (n.blocks) {
        blocker = blocker || n.id;
      }
    }
    return n;
  });
  const checking = out.some((n) => n.level === "checking");
  // Fix: the sentence pointed at "the step marked Problem", but the chart carries the one warning
  // marker and no step is marked that way; it now names the step by its title (translated by the page).
  const ready: FlowNode = broken
    ? { id: "ready", level: "waiting", word: "engines.node.waiting", detail: "engines.node.ready.waiting_detail",
      params: { step: `engines.node.${blocker}.title` }, version: null,
      next: null, link: null, command: null, outdated: null, model: null }
    : checking
      ? { id: "ready", level: "checking", word: "engines.node.checking", detail: "engines.node.ready.checking_detail", params: {}, version: null,
        next: null, link: null, command: null, outdated: null, model: null }
      // No sentence when ready: the headline's Open Translate button already says what to do next.
      : { id: "ready", level: "ok", word: "engines.node.ready.ok", detail: "", params: {}, version: null,
        next: null, link: null, command: null, outdated: null, model: null };
  return [...out, ready];
}

/** The upgrade card, when the default is old and a better model fits (plan 8), unless set aside. */
function upgradeCard(data: EnginesData, rows: ModelRow[], dismissed: string | null): UpgradeCard | null {
  const d = data.cli.default;
  const rep = d.replacement;
  // Not Now hides the card for this suggestion only; a different suggestion shows again.
  if (d.state !== "old" || !rep || (dismissed && dismissed === rep.tag)) {
    return null;
  }
  const cur = rows.find((r) => r.tag === d.tag);
  const sug = rows.find((r) => r.tag === rep.tag);
  const trial = data.cli.trials?.[rep.tag];
  // "current" names the model in use: the trial step reads "Compare with {current}".
  const params = { version: rep.version || rep.tag, size: rep.download_text || "", current: d.row.version || d.tag };
  // The shared decider (also used by the suggested row) picks the act: download when missing, then try on
  // 20 texts, then make it the default. The card is drawn here, so it always returns an action.
  const pick = suggestedAction({ installed: rep.installed, dismissed: false, cardDrawn: true, trialDone: !!trial,
    canMakeDefault: true, hasSize: !!rep.download_text })!;
  const args = { tag: rep.tag };
  // UI plan 4.8 (work item 16): the trial step opens This PC > Models with the model chosen; the comparison
  // runs there, and its result comes back here through the engine status (trials). It has no gate.
  const step: ViewAction = pick.kind === "trial" ? { op: "trial", args, label: pick.label, params }
    : { op: pick.kind, args, label: pick.label, params, gate: pick.kind === "download" ? "download" : "write" };
  return {
    current: { tag: d.tag, version: d.row.version || d.tag },
    suggested: { tag: rep.tag, version: rep.version || rep.tag, sizeText: rep.download_text, installed: rep.installed, spareMb: rep.spare_mb },
    numbers: cur && sug && (cur.goodPct !== null || sug.goodPct !== null)
      ? { current: cur.goodPct, suggested: sug.goodPct, currentWrong: cur.wrongPct, suggestedWrong: sug.wrongPct, sample: sug.sample ?? cur.sample }
      : null,
    trial: trial && trial.new && trial.old ? { newPassed: trial.new.passed, oldPassed: trial.old.passed, total: trial.new.total } : null,
    step,
    command: rep.installed === false ? rep.commands?.pull.line ?? `ollama pull ${rep.tag}` : null,
  };
}

/** Go back, remove the old model and the count of texts the old model made (plan 6 and 7). */
function followUps(data: EnginesData): FollowUps | null {
  const cli = data.cli;
  const prev = cli.rollback?.previous?.version || null;
  const goBack = cli.rollback?.available && prev
    ? { op: "goBack", label: "engines.action.go_back", params: { version: versionOf(cli, prev) }, gate: "write" as const } : null;
  // The explanation names both models; auto is true when the remembered default was the tool's own automatic pick.
  const goBackWhy = goBack && prev
    ? { current: versionOf(cli, cli.default.tag), previous: versionOf(cli, prev), auto: cli.rollback?.previous?.auto === true } : null;
  const remove = (cli.removable || []).map((r) => ({
    // "from" tells the anchor this click came from the follow-up section; a model row's menu sends none.
    action: { op: "remove", args: { tag: r.tag, from: "follow" }, label: r.frees_text ? "engines.action.remove_frees" : "engines.action.remove",
      params: { version: versionOf(cli, r.tag), size: r.frees_text || "" }, gate: "delete" as const },
    endsGoBack: r.ends_rollback,
  }));
  const oldTexts = data.oldStrings ? data.oldStrings.total : null;
  // Nothing to follow up: no card part at all.
  if (!goBack && !remove.length && !oldTexts) {
    return null;
  }
  return { goBackWhy, goBack, remove, oldTexts };
}

/** The model fields of a row with no model of its own. */
const NO_MODEL = { variant: null, revision: null, versionNote: null, folder: null, pickFolder: false, note: null } as const;

/** The plain version of a tag from the model rows ("Qwen 3, 8B"), else the tag itself. */
function versionOf(cli: EnginesData["cli"], tag: string): string {
  return cli.models.find((m) => m.tag.toLowerCase() === tag.toLowerCase())?.version || tag;
}

/**
 * The engine rows: each online service from the key list, NLLB for developers. Ollama gets no row
 * (owner ruling): the same status stood twice on the tab, here and on its step card.
 */
function engineRows(engines: CheckResult<EnginesData> | null, keys: CheckResult<KeysData> | null, dev: boolean,
  nllbHidden = false,
  nllbNote: EngineRow["note"] = null): { rows: EngineRow[]; hidden: HiddenEngine[]; note: string | null } {
  const data = dataOf(engines);
  const rows: EngineRow[] = [];
  const hidden: HiddenEngine[] = [];
  const cliRows = data?.cli.engines || [];
  const keyData = dataOf(keys);
  let note: string | null = null;
  if (!keyData) {
    rows.push({ id: "services", name: "", level: keys && !keys.ok ? "problem" : "checking",
      word: keys && !keys.ok ? "engines.engine.failed" : "engines.engine.checking",
      // Fix: a failed read kept the "Checking which service keys are stored." sentence, as if still running.
      detail: keys && !keys.ok ? "engines.engine.services.failed" : "engines.engine.services.checking", params: {}, key: null, devOnly: false,
      // A failed key check is red: the row carries the control that reads the keys again (a checking row needs none).
      ...(keys && !keys.ok ? { actions: [RECHECK_KEYS] } : {}),
      ...NO_MODEL });
  } else if (!keyData.available) {
    note = "engines.keys.unavailable";
  } else {
    for (const k of keyData.keys) {
      // The row id keeps the raw engine id (it goes back on the key command); the name is for people.
      rows.push({ id: `key:${k.engine}`, name: serviceName(k.engine), // Fix: a service that needs no key showed a green "No service key"; green says all is well, so it is a neutral fact.
        level: k.stored ? "ok" : k.needs_key ? "attention" : "neutral",
        word: k.stored ? "engines.engine.key_stored" : "engines.engine.key_missing", detail: k.stored ? "engines.engine.service.stored" : "engines.engine.service.missing",
        params: { engine: k.engine }, key: { stored: k.stored, canSet: true, canDelete: k.stored }, devOnly: false,
        // An online service publishes no model version to this tool; the row says so instead of leaving the fact out.
        ...NO_MODEL, versionNote: "engines.engine.service.version" });
    }
  }
  // NLLB: legacy, status only, developer only (owner rule: no new NLLB runs). Files found are a neutral fact
  // ("Found, not tested"): nothing has run the model here, so green would overstate it. Any other state is
  // the neutral "Not in use". Neither is ever a warning (an unset folder once showed a permanent yellow the
  // owner could not clear), so the row is outside every count. Its own controls: Set Model Folder (always
  // offered, a wrong default folder is fixed from the same row) and Hide This Engine (reversible below).
  const nllb = cliRows.find((r) => r.id === "nllb");
  if (dev && nllb) {
    if (nllbHidden) {
      hidden.push({ id: "nllb", name: "NLLB", show: { op: "nllbShow", label: "engines.action.show_engine" } });
    } else {
      const found = nllb.state === "found";
      rows.push({ id: "nllb", name: "NLLB", level: found ? "neutral" : null, word: found ? "engines.engine.found" : "engines.engine.not_in_use",
        detail: `engines.engine.nllb.${nllb.state}`, params: {}, key: null, devOnly: true,
        variant: nllb.version || null, revision: nllb.revision || null, versionNote: null, folder: nllb.folder || null,
        pickFolder: true, note: nllbNote,
        actions: [{ op: "nllbHide", label: "engines.action.hide_engine" }] });
    }
  }
  return { rows, hidden, note };
}

/** What the controller needs from the context, so the builder is a pure function of its inputs. */
export interface ViewInput {
  prereq: CheckResult<PrereqData> | null;
  engines: CheckResult<EnginesData> | null;
  keys: CheckResult<KeysData> | null;
  project: CheckResult<ProjectCheck> | null;
  dev: boolean;
  /** The suggestion set aside with Not Now, or null. */
  dismissed: string | null;
  /** The last license reading, kept by the controller. */
  licenses?: LicenseResult | null;
  /** True when the owner hid the legacy NLLB row (a saved setting, so it survives restarts). */
  nllbHidden?: boolean;
  /** The result line of the last Set Model Folder click, kept by the controller. */
  nllbNote?: EngineRow["note"];
  /** The last one-click Make Default, kept by the controller; null when none or cleared. */
  defaultChange?: DefaultChange | null;
}

/** The whole view model of the tab. */
export function buildView(input: ViewInput): EnginesView {
  const pre = input.prereq?.ok ? input.prereq.data : null;
  const empty: EnginesView = {
    status: "not_checked", blocked: false, checkedAt: null, unavailable: null, error: null, flow: [], primary: null, upgrade: null, followUps: null,
    engines: engineRows(input.engines, input.keys, input.dev, input.nllbHidden, input.nllbNote).rows, hiddenEngines: [], models: [],
    machine: { cardGb: null, freeText: null, storePath: null, storeSource: null, lowDisk: false, listDate: null, listStale: false, listAge: null },
    online: { state: "never", at: null, line: null, lookNow: null }, languages: [], keysNote: null, dev: input.dev,
    readLicenses: null, licenses: null, settings: null, blobs: null, program: null, folderRows: null, ollamaData: null, signin: null, defaultChange: null, localeUndo: null, showFolders: 0, tooOld: null,
  };
  // Python or the tool files missing: nothing else can run (plan 4.2); an unopened folder is not a stop here.
  if (pre && pre.state !== "ok" && pre.state !== "no_folder") {
    return { ...empty, status: "unavailable", unavailable: { reason: pre.state, minimum: pre.minimum, level: setupLevel(`unavailable.${pre.state}`) } };
  }
  const data = dataOf(input.engines);
  const failed = input.engines && !input.engines.ok
    ? { line: input.engines.error?.line || "", log: input.engines.error?.log || null, lastGoodAt: input.engines.lastGood?.at || null,
      why: input.engines.error?.cause } : null;
  if (!data) {
    return { ...empty, status: failed ? "failed" : "not_checked", error: failed };
  }
  const cli = data.cli;
  const models = cli.models.map((r) => modelRow(r, cli, input.dismissed));
  const oNode = ollamaNode(data);
  const ollamaUsable = cli.ollama.state === "running";
  const mNode = modelsNode(data, !ollamaUsable && !!oNode.blocks);
  // Each step carries the time of the check it was read from (read-only; no new check is started). Ollama and
  // Model come from the engine check, Files from the project check, which can be older than the header.
  // A failed check keeps its last-good data, so its stamp is the last-good time, never a fresh one.
  const stampOf = (r: CheckResult<unknown> | null): string | null => (r ? (r.ok ? r.at : r.lastGood?.at ?? null) : null);
  // Which check each step reads, so its Recheck re-runs exactly that one (read-only; never a download or a run).
  const sources: Record<FlowNode["id"], { kind: "engines" | "project"; result: CheckResult<unknown> | null } | null> = {
    ollama: { kind: "engines", result: input.engines }, models: { kind: "engines", result: input.engines },
    files: { kind: "project", result: input.project }, ready: null,
  };
  const flow = chain([oNode, mNode, filesNode(input.project, pre)]).map((n) => {
    const src = sources[n.id];
    return {
      ...withClearAction(n, input.dismissed !== null),
      checkedAt: stampOf(src?.result ?? null),
      // A failed check: the time is the last good one; flagged so the card never implies the check passed.
      checkFailed: Boolean(src?.result && !src.result.ok),
      recheckCard: src ? { op: "recheckCard", label: "engines.action.recheck_card", args: { kind: src.kind } } : null,
    };
  });
  const upgrade = upgradeCard(data, models, input.dismissed);
  // One primary: the first step with something to run in chain order. Fix: the upgrade card's step used to be the
  // fallback, so an optional offer replaced "Choose Languages" (UI plan 4.2) once setup was done.
  const firstStep = flow.find((n) => n.next && n.level !== "waiting")?.next || null;
  const primary = firstStep || blockerAction(flow);
  const { rows: engines, hidden: hiddenEngines, note } = engineRows(input.engines, input.keys, input.dev, input.nllbHidden, input.nllbNote);
  // Low disk space is an attention state of its own (diskfolder). An upgrade offer is not: it is optional
  // and blocks nothing, so it no longer raises the screen to attention.
  const worst = flow.some((n) => n.level === "problem") ? "problem" : flow.some((n) => n.level === "attention") || cli.disk.low === true ? "attention" : "ok";
  const online = onlineState(data);
  const project = dataOf(input.project);
  return {
    // The ready node waits exactly when a step before it is unfinished.
    status: failed ? "failed" : worst, blocked: flow.some((n) => n.id === "ready" && n.level === "waiting"), checkedAt: input.engines?.at || null, unavailable: null, error: failed,
    flow, primary, upgrade, followUps: followUps(data), engines, hiddenEngines, models,
    machine: { cardGb: cli.card.total_gb, freeText: cli.disk.free_text, storePath: cli.disk.store ?? null, storeSource: cli.disk.store_source ?? null,
      // Older checks (and saved fixtures) carry no flag: no warning then, never a guess.
      lowDisk: cli.disk.low === true, listDate: cli.model_list.date, listStale: cli.model_list.stale,
      listAge: cli.model_list.age_days },
    online, languages: (project?.languages || []).map((l) => ({ locale: l.locale, name: l.name })),
    keysNote: note, dev: input.dev,
    // Licenses are read from downloaded model files, so with none there is nothing to read.
    readLicenses: cli.models.some((m) => m.installed === true) ? READ_LICENSES : null,
    licenses: input.licenses || null,
    // Filled by the controller from the settings check (enginesSettings.ts); the builder stays pure.
    settings: null,
    blobs: null,
    program: null,
    folderRows: null,
    ollamaData: null,
    signin: null,
    defaultChange: input.defaultChange || null,
    // Filled by the controller from the shared Undo (screens/undo.ts); the builder stays pure.
    localeUndo: null,
    // Filled by the controller from what it remembers; the builder stays pure.
    showFolders: 0,
    tooOld: null,
  };
}

/** The online lookup's line: off (with a link to look now), never, checked, offline or failed. */
function onlineState(data: EnginesData): EnginesView["online"] {
  if (!data.onlineOn && !data.onlineResult) {
    return { state: "off", at: null, line: null, lookNow: { op: "recheck", label: "engines.action.look_online", gate: "online" } };
  }
  // A lookup that did not get through is a warning on the About header, so its fix (try again) sits in the same
  // section; before, the failed and offline states showed the warning with no control.
  const again = { op: "recheck", label: "engines.action.look_online", gate: "online" as const };
  if (data.onlineError) {
    return { state: "failed", at: null, line: data.onlineError, lookNow: again };
  }
  if (!data.onlineResult) {
    return { state: "never", at: null, line: null, lookNow: null };
  }
  return { state: data.onlineResult.offline ? "offline" : "checked", at: data.onlineResult.checked_at, line: null,
    lookNow: data.onlineResult.offline ? again : null };
}

// ---- the controller --------------------------------------------------------------------------------

/** What a confirmation remembers until its click (kept in the extension; only text reaches the screen). */
type Pending =
  | { kind: "ollama"; step: "install" | "update" | "start" }
  | { kind: "download"; tag: string; update: boolean }
  | { kind: "remove"; tag: string }
  | { kind: "keySet"; engine: string; key: string }
  | { kind: "keyDelete"; engine: string }
  // The sign-in switch (enginesSignin.ts).
  | SigninPending
  // The speed test's two questions (benchmarkSpeed.ts).
  | SpeedPending
  // A widening switch of the settings part (enginesSettings.ts), saved from its confirm click.
  | SettingPending;

/** The newest engine data from a context. */
function engineData(ctx: TabContext): EnginesData | null {
  return dataOf(ctx.check<EnginesData>("engines"));
}

/**
 * The sign-in card. A last sign-in start that failed offers Start Ollama in this card (a one-click token the
 * host redeems), and a click the host refused says why under it.
 */
function signinCard(ctx: TabContext): SigninView | null {
  const data = engineData(ctx);
  const signin = data?.cli.signin;
  const running = data?.cli.ollama?.state === "running";
  const failed = !!signin?.last && ["no_answer", "start_failed", "unfinished"].includes(signin.last.result);
  // A token only where its button is drawn, so no unused go-ahead waits in the host.
  const offer = failed && !running && canStartOllama(ctx.check("engines"));
  const start: StartOllamaData = { kind: "startOllama", anchor: SIGNIN_ANCHOR };
  const refused = offer ? ctx.fixNote?.(startOllamaKey(SIGNIN_ANCHOR)) : undefined;
  return signinView(signin, (ctx.memory.signinNote as string | undefined) || null,
    { running, ...(offer && ctx.oneClick ? { startToken: ctx.oneClick(startOllamaKey(SIGNIN_ANCHOR), start) } : {}),
      ...(refused ? { startNote: refused } : {}) });
}

/** A model row of the status by tag (case-insensitive, as Ollama treats tags). */
function rowOf(ctx: TabContext, tag: unknown): CliModelRow | null {
  const data = engineData(ctx);
  return typeof tag === "string" ? data?.cli.models.find((m) => m.tag.toLowerCase() === tag.toLowerCase()) || null : null;
}

/** A string argument, or null. */
function str(args: unknown, name: string): string | null {
  const v = args && typeof args === "object" ? (args as Record<string, unknown>)[name] : undefined;
  return typeof v === "string" && v.length > 0 && v.length <= 200 ? v : null;
}

/** The engine id of a key row: letters, digits, dash and underscore only (it goes on a command line). */
function engineId(args: unknown): string | null {
  const v = str(args, "engine");
  return v && /^[a-z0-9_-]{1,40}$/i.test(v) ? v : null;
}

/** Look up the newest versions online again, then check the status: Re-check (owner ruling). */
async function recheck(ctx: TabContext): Promise<void> {
  await ctx.run({ label: ctx.t("Looking up the newest versions online"), script: "translate", args: REFRESH_ARGS, log: "onFailure" });
  ctx.requestCheck("engines", "re-check");
}

/** What the tab remembers of a download Ollama refused as too old (TOO_OLD), until a new download or an update. */
interface TooOldMemory {
  tag: string;
  anchor: DownloadCard;
  line: string;
  state: OllamaTooOld["state"];
  latest?: string | null;
  /** The Ollama version at the refusal; a different one means Ollama was changed since, so the refusal is history. */
  had: string | null;
}

/** A card name from the page or a confirmation, kept only when a download can be clicked there (else the table). */
function downloadCard(value: unknown): DownloadCard {
  return (DOWNLOAD_CARDS as readonly unknown[]).includes(value) ? value as DownloadCard : "table";
}

/**
 * After Ollama refused a download as too old: run the online lookup by itself (version numbers only; nothing
 * is installed or downloaded), with its progress as the run bar in the refused download's own card. What it
 * found is remembered for that card: a newer release with an update command here (Update Ollama), a newer
 * release with no command (the download page), no newer release, or no answer (Look Again).
 */
async function lookForNewerOllama(ctx: TabContext, refused: Pick<TooOldMemory, "tag" | "anchor" | "line">): Promise<void> {
  // The card says "checking" at once, so the click that led here never looks idle.
  const had = engineData(ctx)?.cli.ollama.version ?? null;
  const checking: TooOldMemory = { ...refused, had, state: "checking" };
  ctx.memory[TOO_OLD] = checking;
  ctx.refresh();
  // resultInTab and ownFix: the bar steps aside when the lookup ends, and the card's own sentence and button
  // say the result once.
  const outcome = await ctx.run({ label: ctx.t("Looking for a newer Ollama"), script: "translate", args: REFRESH_ARGS,
    log: "onFailure", resultInTab: true, ownFix: true });
  // Replaced or cleared while the lookup ran (a new download, an Ollama update): a late answer must not
  // bring the old refusal back.
  if (ctx.memory[TOO_OLD] !== checking) {
    ctx.refresh();
    return;
  }
  const doc = outcome.json as CliOnline | null;
  // Only a real answer counts: a failed run, another document, or an offline lookup is "no answer".
  const release = outcome.ok && doc?.schema === "engines-online.v1" && !doc.offline ? doc.ollama_release ?? null : null;
  let state: TooOldMemory["state"] = "failed";
  if (release?.update_available === true && release.latest) {
    // The button runs the same command the Ollama step shows; without one here, the download page is the way.
    state = usable(engineData(ctx)?.cli.ollama_commands?.update) ? "update" : "manual";
  } else if (release?.update_available === false) {
    state = "current";
  }
  ctx.memory[TOO_OLD] = { ...refused, had, state, latest: release?.latest ?? null } satisfies TooOldMemory;
  // The status reads the fresh lookup too, so the Ollama step shows "out of date" with the same update.
  ctx.requestCheck("engines", "ollama too old");
  ctx.refresh();
}

/**
 * The "too old" block of the card the refused download was clicked in, or null when there is none to show.
 * *hasUpgrade*: whether the upgrade card is drawn now; *hasOllamaWay*: whether the larger model's card holds its
 * Ollama way now.
 */
function tooOldView(ctx: TabContext, hasUpgrade: boolean, hasOllamaWay: boolean): OllamaTooOld | null {
  const m = ctx.memory[TOO_OLD] as TooOldMemory | undefined;
  if (!m) {
    return null;
  }
  const row = rowOf(ctx, m.tag);
  // Downloaded meanwhile (by hand, or from another card): the refusal is history, so nothing is shown.
  if (row?.installed === true) {
    return null;
  }
  // Ollama was updated outside this tab (the download page, a console): the refusal was about the old version.
  const now = engineData(ctx)?.cli.ollama.version;
  if (m.had && now && now !== m.had) {
    return null;
  }
  // Fix: an upgrade card that went away (Not Now, a new suggestion state) took the warning and its fix with
  // it; the block then moves to the model table, which is always there.
  // The same holds for the larger model's card, which goes away with the llama.cpp status.
  const gone = (m.anchor === "upgrade" && !hasUpgrade) || (m.anchor === LLAMA_OLLAMA_ANCHOR && !hasOllamaWay);
  const anchor: DownloadCard = gone ? "table" : m.anchor;
  const version = row?.version || m.tag;
  const url = engineData(ctx)?.cli.ollama_commands?.download_url || "https://ollama.com/download";
  const base = { anchor, tag: m.tag, version, line: m.line, state: m.state, help: null, params: { version },
    update: null, url: null, again: null };
  const latest = m.latest || "";
  switch (m.state) {
    case "update":
      // The card names itself on the Update click, so its question and its run bar open here, not on the Ollama step.
      return { ...base, help: "engines.too_old.update", params: { version, latest },
        update: { op: "ollama", args: { step: "update", card: anchor }, label: "engines.action.update_ollama", params: { latest }, gate: "download" } };
    case "manual":
      return { ...base, help: "engines.too_old.manual", params: { version, latest, url }, url };
    case "current":
      return { ...base, help: "engines.too_old.current", params: { version, url }, url };
    case "failed":
      return { ...base, help: "engines.too_old.failed",
        again: { op: "tooOldLook", args: { card: anchor }, label: "engines.action.look_again", gate: "online" } };
    default:
      // checking: the run bar in this card's slot shows the lookup's progress; the sentence already names the fix,
      // so the warning never stands without one while the button is being looked for (style guide 7.11).
      return { ...base, help: "engines.too_old.checking" };
  }
}

/** Run the clicked action; afterwards the engine check runs again so every row shows the new state. */
async function runPending(p: Pending, ctx: TabContext): Promise<void> {
  // An install, update or download is followed by the online re-check: one action, so Stop on the first run
  // also keeps the re-check from starting (steps.ts).
  ctx = stepped(ctx);
  const t = ctx.t;
  // The next change retires the Make Default notice: its Undo would switch back over newer work.
  delete ctx.memory[DEFAULT_CHANGE];
  switch (p.kind) {
    case "ollama": {
      // The start is the one shared handler every screen's Start Ollama button runs (ollamaStart.ts), so the
      // command, its label and the check after it cannot drift apart between here and the in-place buttons.
      if (p.step === "start") {
        const started = await startOllama(ctx);
        // Fix: confirmed while another Setup run was under way, the start was refused with no line at all.
        if (started.reason === "busy") {
          ctx.refuseFix?.(startOllamaKey(ENGINES_OLLAMA_ANCHOR));
          ctx.refresh();
        }
        return;
      }
      const labels = { install: t("Installing Ollama"), update: t("Updating Ollama") };
      // Install and update do not wait for a running server, so there is nothing to offer again.
      const outcome = await ctx.run({ label: labels[p.step], script: "translate", args: ["engines", "ollama", p.step, "--format", "jsonl"],
        ownerGo: true, repeat: "never", log: "always" });
      // Re-check runs by itself after an update finishes (owner ruling); an install is seen by the status.
      if (outcome.ok) {
        // A refused download's "Ollama is too old" no longer holds once Ollama is updated: its card clears.
        delete ctx.memory[TOO_OLD];
        await recheck(ctx);
      } else {
        ctx.requestCheck("engines", `ollama ${p.step}`);
      }
      return;
    }
    case "download": {
      // A new download replaces what an earlier refused one said.
      const earlier = ctx.memory[TOO_OLD];
      delete ctx.memory[TOO_OLD];
      const outcome = await ctx.run({ label: t("Downloading {version}", { version: versionLabel(ctx, p.tag) }), script: "translate",
        args: ["engines", "pull", p.tag, "--format", "jsonl"], ownerGo: true, repeat: "confirm", log: "always" });
      // Fix: a download refused because another run was under way started nothing, yet had already cleared
      // the earlier refusal and its fix; it is put back.
      if (outcome.reason === "busy" && earlier) {
        ctx.memory[TOO_OLD] = earlier;
      }
      // Ollama refused the model as too old for it: look up the newest Ollama at once (read-only), so the
      // card that showed the refusal also offers Update Ollama, or says what to do instead (owner-approved).
      if (!outcome.ok && outcome.cause?.code === "ollama_too_old") {
        await lookForNewerOllama(ctx, { tag: p.tag, anchor: downloadCard(ctx.anchor), line: `${outcome.cause.line}` });
        return;
      }
      // An update of a newer build is checked online again at once; a first download needs only the status.
      if (outcome.ok && p.update) {
        await recheck(ctx);
      } else {
        ctx.requestCheck("engines", "download");
      }
      return;
    }
    case "remove":
      await ctx.run({ label: t("Removing {version} from this PC", { version: versionLabel(ctx, p.tag) }), script: "translate",
        args: ["engines", "remove", p.tag, "--format", "json"], ownerGo: true, repeat: "confirm", log: "always" });
      break;
    case "keySet":
      // The key travels on stdin only (never on a command line, never logged); W3-1 builds --stdin.
      await ctx.run({ label: t("Storing the service key"), script: "translate", args: ["keys", "set", p.engine, "--stdin"],
        stdin: p.key, log: "onFailure" });
      ctx.requestCheck("keys", "key stored");
      return;
    case "signin":
      await runSignin(p, ctx);
      return;
    case "keyDelete":
      await ctx.run({ label: t("Deleting the service key"), script: "translate", args: ["keys", "delete", p.engine], log: "onFailure" });
      ctx.requestCheck("keys", "key deleted");
      return;
    case "setting":
      // The settings part saves and reports in its own row; the engine check is not affected.
      await confirmSetting(p, ctx);
      return;
  }
  ctx.requestCheck("engines", p.kind);
}

/**
 * Make a model the default on one click (owner ruling: no confirmation). Safety is visible feedback
 * instead: the run bar spins while it saves, then the card says "Default is now X" with an inline Undo
 * back to the previous default. Only the default setting is written: no model is loaded, downloaded
 * or run, so no owner go-ahead applies.
 */
async function applyDefault(ctx: TabContext, tag: string): Promise<void> {
  // Fix: this action starts two runs (the save, then turning a llama.cpp model off), so it must hold its own
  // stepped context: a Stop on the first run then starts nothing after it, whoever calls this function.
  ctx = stepped(ctx);
  const row = rowOf(ctx, tag);
  // The llama.cpp model is chosen through the engine's model setting and has no row in the Ollama model list.
  const llama = isLlamaTag(tag);
  // A tag the status does not list is not a model on screen; the click still ends in a redraw.
  if (!row && !llama) {
    ctx.refresh();
    return;
  }
  // Captured before the run: afterwards the status names the new default, so Undo needs the old one now.
  const prev = engineData(ctx)?.cli.default;
  // Read before the run: the status may be read again while the default saves.
  const llamaInUse = !!llamaStatus(ctx)?.in_use;
  const chosen = row ? row.tag : tag;
  // Fix: with the llama.cpp model in use, Undo returned to the outranked Ollama default, not the model that translated.
  const before = (llamaInUse ? llamaStatus(ctx)?.model : null) || prev?.tag || null;
  const previousTag = before && before.toLowerCase() !== chosen.toLowerCase() ? before : null;
  const previousVersion = previousTag ? versionLabel(ctx, previousTag) : null;
  const version = row ? row.version : versionLabel(ctx, tag);
  // A notice or failure from an earlier change must not stand while this one saves.
  delete ctx.memory[DEFAULT_CHANGE];
  delete ctx.memory[LLAMA_KEPT];
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Making {version} the default", { version }), script: "translate",
    args: llama ? llamaUseArgs(chosen) : ["engines", "make-default", chosen, "--format", "json"], log: "always" });
  // Fix: with the llama.cpp model in use the saved default was ignored by every translation. Choosing the llama.cpp
  // model has just written that setting itself, so it is not cleared again.
  await finishDefaultChange(ctx, outcome, llamaInUse && !llama, { version, previousTag, previousVersion, tag: chosen });
  ctx.requestCheck("engines", "makeDefault");
  ctx.refresh();
}

/**
 * The end of every default change on this tab (Make Default, its Undo, Go Back): turn off a llama.cpp model that
 * would outrank the new default, then say what the default is now, or why translations still use the larger model.
 * A failed save is already on the run bar and leaves neither.
 */
async function finishDefaultChange(ctx: TabContext, saved: RunOutcome, llamaInUse: boolean,
  change: DefaultChangeMemory): Promise<void> {
  // The card is read before the second run, from the click that started this change.
  const anchor = defaultCard(ctx.anchor);
  const released = await releaseLlamaModel(ctx, saved, llamaInUse, true);
  // Nothing was saved: no success line, no Undo.
  if (!saved.ok) {
    return;
  }
  // Saved but still outranked: "Default is now X" would be untrue, so the card says what happened instead.
  if (!released.ok) {
    ctx.memory[LLAMA_KEPT] = { anchor, reason: released.message || released.summary, log: released.log, change } satisfies LlamaKeptMemory;
    return;
  }
  // The notice remembers the card of the click (read above, before the second run) so it opens beside the button.
  ctx.memory[DEFAULT_CHANGE] = { ...change, anchor };
}

/** Try Again of that failure: only the second half runs again, since the default is already saved. */
async function retryLlamaRelease(ctx: TabContext): Promise<void> {
  const m = ctx.memory[LLAMA_KEPT] as LlamaKeptMemory | undefined;
  // Nothing remembered (a stale click): the redraw is the click's visible outcome.
  if (!m) {
    ctx.refresh();
    return;
  }
  delete ctx.memory[LLAMA_KEPT];
  ctx.refresh();
  // The remembered default counts as saved, so the shared step goes straight to turning the larger model off.
  const saved: RunOutcome = { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "" };
  const released = await releaseLlamaModel(ctx, saved, true, true);
  // A second failure brings the same block back with the new reason and log, in the same card.
  if (released.ok) {
    ctx.memory[DEFAULT_CHANGE] = m.change;
  } else {
    ctx.memory[LLAMA_KEPT] = { ...m, reason: released.message || released.summary, log: released.log } satisfies LlamaKeptMemory;
  }
  ctx.requestCheck("engines", "makeDefault");
  ctx.refresh();
}

/** A card name from the click as one that can hold the failure; anything else is the model table, always there. */
function defaultCard(value: unknown): DefaultCard {
  return (DEFAULT_CARDS as readonly unknown[]).includes(value) ? value as DefaultCard : "table";
}

/** The view of the remembered failure, or null; it ends once the status says no llama.cpp model is in use. */
function llamaKeptView(ctx: TabContext, view: EnginesView): LlamaKept | null {
  const m = ctx.memory[LLAMA_KEPT] as LlamaKeptMemory | undefined;
  if (!m) {
    return null;
  }
  const status = llamaStatus(ctx);
  // Turned off since (Stop Using, another screen, the command line): nothing is wrong any more.
  if (status && !status.in_use) {
    delete ctx.memory[LLAMA_KEPT];
    return null;
  }
  // A card that left the screen (the upgrade offer once taken) must not take the warning and its fix with it.
  const gone = (m.anchor === "upgrade" && !view.upgrade) || (m.anchor === LLAMA_OLLAMA_ANCHOR && !view.llamacpp?.ollama)
    || (m.anchor === "follow" && !view.followUps);
  const anchor: DefaultCard = gone ? "table" : m.anchor;
  return { anchor, version: m.change.version, reason: m.reason, logRef: m.log ? ctx.ref(m.log) : null,
    retry: { op: "retryLlamaRelease", args: { card: anchor }, label: "engines.action.try_again", gate: "write" } };
}

/**
 * Go Back on one click (plan 6b and 9.8, owner ruling: reversible actions run with Undo, no question).
 *
 * Fix: Go Back asked first in an inline bar, although it only switches the default setting back (no model is
 * loaded, downloaded or removed) and the switch can be undone the same way Make Default is. It now runs on its
 * click, and the same notice as Make Default offers Undo back to the default it replaced.
 */
async function applyGoBack(ctx: TabContext): Promise<void> {
  // Fix: same two-run chain as applyDefault (save, then release the llama.cpp model); the multi-step guard
  // requires the stepped context here so a Stop between the runs is honored by construction.
  ctx = stepped(ctx);
  const cli = engineData(ctx)?.cli;
  // The tag Go Back returns to, from the status the button was drawn from; without one there is nothing to do.
  const target = cli?.rollback?.available ? cli.rollback.previous?.version || null : null;
  if (!target) {
    ctx.refresh();
    return;
  }
  // Captured before the run: afterwards the status names the restored default, so Undo needs this one now.
  const prev = cli?.default;
  const previousTag = prev && prev.tag && prev.tag.toLowerCase() !== target.toLowerCase() ? prev.tag : null;
  const previousVersion = previousTag ? versionLabel(ctx, previousTag) : null;
  // Read before the run: the status may be read again while the default saves.
  const llamaInUse = !!llamaStatus(ctx)?.in_use;
  // Fix: the swap used whatever default was stored when it ran, so a default changed elsewhere after this screen
  // was drawn was overwritten. With a stored default on screen the tool refuses unless it is still that one.
  const expectStored = cli?.default?.source === "selection" && cli.default.tag ? ["--expect", cli.default.tag] : [];
  const version = versionLabel(ctx, target);
  // A notice or failure from an earlier change must not stand while this one saves.
  delete ctx.memory[DEFAULT_CHANGE];
  delete ctx.memory[LLAMA_KEPT];
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Going back to the previous model"), script: "translate",
    args: ["engines", "go-back", ...expectStored, "--format", "json"], log: "always" });
  // Go Back changes the default too, so a llama.cpp model in use would outrank it the same way.
  await finishDefaultChange(ctx, outcome, llamaInUse, { version, previousTag, previousVersion, tag: target });
  ctx.requestCheck("engines", "goBack");
  ctx.refresh();
}

/** The shared Undo card of the per-language model changes (screens/undo.ts keys its line and button by it). */
const LOCALE_UNDO_CARD = "table";

/**
 * Use for One Language and Use the Default, on one click (plan 6b and 9.8, owner ruling).
 *
 * Fix: both asked first in an inline bar, although they only change which model one language uses (no model is
 * loaded or downloaded). The tool now journals the choice each change replaces (`--json` names its undo_id), so
 * the model table offers Undo through `models locale-undo`, which refuses when the language changed since.
 */
export async function applyLocaleChoice(ctx: TabContext, op: "useForLanguage" | "defaultForLanguage", args: unknown): Promise<void> {
  const locale = str(args, "locale");
  const lang = locale ? dataOf(ctx.check<ProjectCheck>("project"))?.languages.find((l) => l.locale === locale) : null;
  const row = op === "useForLanguage" ? rowOf(ctx, str(args, "tag")) : null;
  // Only a language of this project, and (for a model) one the model list knows; anything else only redraws.
  if (!lang || (op === "useForLanguage" && (!row || row.model_id.startsWith("local:")))) {
    ctx.refresh();
    return;
  }
  // A newer change: the older Undo no longer speaks of it, and the Make Default notice retires as for any change.
  clearUndo(ctx, LOCALE_UNDO_CARD);
  delete ctx.memory[DEFAULT_CHANGE];
  const outcome = row
    ? await ctx.run({ label: ctx.t("Choosing {version} for one language", { version: row.version }), script: "translate",
      args: ["models", "choose", row.model_id, "--version", row.tag, "--locale", lang.locale, "--json"], log: "always" })
    : await ctx.run({ label: ctx.t("Sending one language back to the default model"), script: "translate",
      args: ["models", "clear-locale", lang.locale, "--json"], log: "always" });
  const doc = outcome.json as { ok?: unknown; undo_id?: unknown } | null;
  const id = outcome.ok && doc?.ok === true && typeof doc.undo_id === "string" ? doc.undo_id : null;
  // No id: nothing changed (the language already followed the default) or the run failed; no Undo then.
  if (id) {
    offerUndo(ctx, LOCALE_UNDO_CARD, { run: `locale-${id}`, project: ctx.project?.folder || "", recheck: ["engines"],
      command: ["models", "locale-undo", id, "--json"],
      text: row ? ctx.t("{language} now uses {version}.", { language: lang.name, version: row.version })
        : ctx.t("{language} now uses the default model.", { language: lang.name }),
      done: ctx.t("Undone: {language} uses the model it had before.", { language: lang.name }) });
  }
  ctx.requestCheck("engines", op);
  ctx.refresh();
}

/**
 * W11: what Setup > Languages needs to choose a model for one language: the downloaded models a language can use
 * (a larger-model "local:" entry is not a per-language choice) and the Undo line of the newest per-language change.
 * Null until the engine check has been read, so the page says the list is not read yet rather than "no model".
 */
export interface LocaleModelsView {
  models: { tag: string; version: string; isDefault: boolean }[];
  /** Language code (lowercase) to the model that language uses now; a language not listed follows the default. */
  current: Record<string, string>;
  /** Language code (lowercase) to the tag of that language's own model, so its pick can be shown as selected. */
  currentTags: Record<string, string>;
  /** The version name of the default model, so the "Default (...)" choice says what the default is; null when none is known. */
  defaultName: string | null;
  undo: UndoLine | null;
}

export function localeModelsView(ctx: TabContext): LocaleModelsView | null {
  const data = engineData(ctx);
  if (!data) {
    return null;
  }
  return {
    models: data.cli.models.filter((m) => m.installed && !m.model_id.startsWith("local:"))
      .map((m) => ({ tag: m.tag, version: m.version, isDefault: m.is_default === true })),
    // The version name of each language's own model. A tag the model list no longer knows keeps the tag as its name,
    // so a language never shows "Default" while it really has its own choice.
    current: Object.fromEntries(Object.entries(data.cli.locale_models || {})
      .map(([locale, tag]) => [locale.toLowerCase(), data.cli.models.find((m) => m.tag === tag)?.version || tag])),
    currentTags: Object.fromEntries(Object.entries(data.cli.locale_models || {}).map(([locale, tag]) => [locale.toLowerCase(), tag])),
    // The default is the model flagged is_default; when the list does not flag one, the status's own default tag names it.
    defaultName: data.cli.models.find((m) => m.is_default === true)?.version
      || data.cli.models.find((m) => m.tag === data.cli.default?.tag)?.version || data.cli.default?.tag || null,
    undo: undoLine(ctx, LOCALE_UNDO_CARD),
  };
}

/** The notice view of the remembered Make Default or Go Back, or null. */
function defaultChangeView(ctx: TabContext): DefaultChange | null {
  const m = ctx.memory[DEFAULT_CHANGE] as DefaultChangeMemory | undefined;
  if (!m) {
    return null;
  }
  // The default changed since to a third model (another window, the command line): Undo would overwrite that newer
  // change, so it is not offered. The previous tag still counts: the status read before the change may not have
  // been refreshed yet.
  // The model that translates: the llama.cpp one while the engine setting names it, else the default.
  const llama = llamaStatus(ctx);
  const now = (llama?.in_use ? llama.model : engineData(ctx)?.cli.default?.tag)?.toLowerCase();
  const current = !m.tag || !now || now === m.tag.toLowerCase() || now === m.previousTag?.toLowerCase();
  return {
    version: m.version,
    // Undo is the same one-click make-default, aimed at the previous default.
    undo: current && m.previousTag && m.previousVersion
      ? { op: "undoDefault", args: { tag: m.previousTag }, label: "engines.default_changed.undo", params: { version: m.previousVersion }, gate: "write" } : null,
    dismiss: { op: "dismissDefault", label: "engines.default_changed.dismiss" },
    anchor: m.anchor ?? null,
  };
}

/** "Qwen 3.5, 9B" for a tag, from the newest status (the version is always said, owner ruling). */
function versionLabel(ctx: TabContext, tag: string): string {
  // The llama.cpp model has no Ollama row; its name comes from its id.
  return rowOf(ctx, tag)?.version || (isLlamaTag(tag) ? modelName(tag) : tag);
}

/**
 * Read the licenses of the downloaded models (models learn): local files only. The result stays on the
 * models card, and the engine check runs again so each row shows what was recorded.
 */
async function readLicenses(ctx: TabContext): Promise<void> {
  // The line of an earlier reading must not stand while a new one runs.
  delete ctx.memory[LICENSES];
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Reading model licenses"), script: "translate",
    args: ["models", "learn", "--json"], log: "onFailure" });
  const doc = outcome.json as { recorded?: unknown; needs_person?: unknown } | null;
  // A start that was refused shows no run bar of its own, so its words go on the card.
  if (outcome.reason === "busy" || outcome.reason === "disabled" || outcome.reason === "no_tool") {
    ctx.memory[LICENSES] = { note: outcome.summary } satisfies LicenseResult;
    ctx.refresh();
    return;
  }
  // Counts are shown only when the tool sent them; a failure is already on the run bar.
  if (outcome.ok && typeof doc?.recorded === "number" && typeof doc.needs_person === "number") {
    ctx.memory[LICENSES] = { recorded: doc.recorded, needPerson: doc.needs_person } satisfies LicenseResult;
  }
  ctx.requestCheck("engines", "licenses");
  ctx.refresh();
}

/** The inline confirmation for an op, or null when the op's arguments do not name something on screen. */
export function confirmFor(op: string, args: unknown, ctx: TabContext): ConfirmRequest | null {
  const t = ctx.t;
  const data = engineData(ctx);
  const tag = str(args, "tag");
  const row = rowOf(ctx, tag);
  switch (op) {
    case "signin":
      return signinConfirm(args, data?.cli.signin, t);
    case "ollama": {
      const step = str(args, "step");
      const cmds = data?.cli.ollama_commands;
      // Only a step the status offers, with the command it shows: what is confirmed is what runs.
      if ((step !== "install" && step !== "update" && step !== "start") || !cmds || !usable(cmds[step])) {
        return null;
      }
      const line = cmds[step].line!;
      const text = step === "start" ? t("Start Ollama on this PC with {command}? No model is loaded.", { command: line })
        : step === "install" ? t("Download and install Ollama with {command}?", { command: line })
          : t("Download and install the newest Ollama with {command}?", { command: line });
      const action = step === "start" ? t("Start Ollama") : step === "install" ? t("Install Ollama") : t("Update Ollama");
      // Owner ruling: Start/Install/Update is cancelable and reversible, so the button's click is the go-ahead
      // (the command it runs is shown on the row; progress and Stop show in the card).
      return { text, action, data: { kind: "ollama", step } satisfies Pending, direct: true };
    }
    case "download": {
      if (!row) {
        return null;
      }
      const size = row.download_text || gbText(row.installed_size_bytes) || "";
      // The card holding the button names the model; the in-place question gives the size once.
      return { text: size ? t("Download {size} to this PC?", { size }) : t("Download to this PC?"),
        // Owner ruling: a download is cancelable (Stop) and the row shows its size, so the click starts it at once.
        action: t("Download"), data: { kind: "download", tag: row.tag, update: !!(args as { update?: unknown })?.update } satisfies Pending, direct: true };
    }
    // makeDefault has no confirmation: it applies on one click (applyDefault) and offers Undo instead.
    // goBack has no confirmation either: it applies on one click (applyGoBack) and offers Undo.
    case "remove": {
      // Never the default (the tool refuses it too).
      if (!row || row.is_default || !row.installed) {
        return null;
      }
      const ends = (data?.cli.removable || []).some((r) => r.tag === row.tag && r.ends_rollback);
      const size = gbText(row.installed_size_bytes);
      const text = ends ? t("Remove {version} from this PC? Go Back will no longer be offered.", { version: row.version })
        : size ? t("Remove {version} from this PC? This frees {size}.", { version: row.version, size }) : t("Remove {version} from this PC?", { version: row.version });
      return { text, action: t("Remove Model"), data: { kind: "remove", tag: row.tag } satisfies Pending };
    }
    // useForLanguage and defaultForLanguage have no confirmation: they apply on one click (applyLocaleChoice) and offer
    // Undo of exactly that change (plan 6b and 9.8).
    case "keySet": {
      const engine = engineId(args);
      const key = args && typeof args === "object" ? (args as { key?: unknown }).key : null;
      // An empty or oversized value is not a key; nothing is asked.
      if (!engine || typeof key !== "string" || !key.trim() || key.length > 4096) {
        return null;
      }
      return { text: t("Store the service key for {service} on this PC? It is never shown again.", { service: serviceName(engine) }), action: t("Store Service Key"),
        // Owner ruling: storing a key is reversible (Replace or Delete Key), so the click on Store is the go-ahead.
        data: { kind: "keySet", engine, key: key.trim() } satisfies Pending, direct: true };
    }
    case "keyDelete": {
      const engine = engineId(args);
      return engine ? { text: t("Delete the stored service key for {service}?", { service: serviceName(engine) }), action: t("Delete Key"),
        data: { kind: "keyDelete", engine } satisfies Pending } : null;
    }
  }
  return null;
}

/** Every control of the tab, by inventory id (owner first principle R34). */
/**
 * The controls that moved to Setup > Models (W4): the model rows' Download, Use This Model, Remove and per-language
 * choices, the size picker, the larger model's download, Go Back, the license buttons, Model checks and the Speed
 * test. They are still handled by this controller (the Models tab hosts it), so the code lives once; the Models tab
 * declares them as its own controls (benchmark.ts) and the inventory names that tab as their home.
 */
export const MODEL_CONTROLS: ControlSpec[] = [
  // The closed Model checks section (enginesChecks.ts): runs the install checks on one downloaded model.
  { fn: "engines.check_model", label: "Check This Model", gate: "model" },
  { fn: "engines.pull", label: "Download Model", gate: "download" },
  // The closed Speed test section (benchmarkSpeed.ts).
  { fn: "bench_speed.dry_run", label: "Count Requests", gate: "read" },
  { fn: "bench_speed.real", label: "Time Settings", gate: "model" },
  { fn: "bench_speed.report", label: "Write Speed Report", gate: "write" },
  { fn: "engines.make_default", label: "Use This Model", gate: "write" },
  { fn: "engines.go_back", label: "Go Back", gate: "write" },
  { fn: "engines.remove", label: "Remove From This PC", gate: "delete" },
  // The larger model's download and size picker (enginesLlamacpp.ts): both fetch from the network or store a size,
  // each behind its own confirmation or Undo. The size picker stores the size (or the automatic choice); no model run.
  { fn: "llamacpp.download", label: "Download Larger Model Files", gate: "download" },
  { fn: "llamacpp.quant", label: "Use This Size", gate: "write" },
  // W11: models.choose, models.clear_locale and models.locale_undo (the per-language choice and its Undo) are Setup >
  // Languages' controls now (tabs/languages.ts); the row menu's "Use for One Language" opens that page.
  { fn: "models.learn", label: "Read Model Licenses", gate: "write" },
  { fn: "models.fetch_license", label: "Get License Text", gate: "download" },
];

/** What stays on Setup > Engine: the runtime (Ollama steps, llama.cpp status and folders, sign-in start, keys, settings). */
export const CONTROLS: ControlSpec[] = [
  { fn: "engines.ollama", label: "Install, Update or Start Ollama", gate: "download" },
  { fn: "engines.ollama_signin", label: "Start Ollama at Sign-In", gate: "write" },
  { fn: "engines.nllb_folder", label: "Set Model Folder", gate: "write" },
  { fn: "engines.online", label: "Check Again", gate: "read" },
  { fn: "engines.blobs", label: "Find Unused Ollama Files", gate: "delete" },
  // Moves the Ollama program by reinstalling it in another folder: a download, confirmed in its own card.
  { fn: "engines.ollama_move", label: "Move Ollama", gate: "download" },
  // Ollama's logs and downloads (enginesData.ts): sizes and Clean Up, and the move behind a junction with Undo Move.
  { fn: "engines.ollama_data", label: "Clean Up", gate: "delete" },
  { fn: "engines.ollama_data_move", label: "Move Ollama Logs and Downloads", gate: "write" },
  // Folders and disk row (enginesFolders.ts): Change, Use Default and Undo set or clear the OLLAMA_MODELS variable.
  { fn: "engines.model_folder", label: "Change Model Folder", gate: "write" },
  // Tool data folder row (enginesFolders.ts): Move Data runs `engines data-root --migrate`; Clean Logs runs
  // `engines clean-logs` after a dry run. Declared here so each CLI function has a control (owner rule R34).
  { fn: "engines.data_root", label: "Move Tool Data", gate: "write" },
  { fn: "engines.clean_logs", label: "Clean Logs", gate: "delete" },
  // Export Settings (enginesExport.ts): runs `engines export-settings`, which writes the engine settings file (no secrets).
  { fn: "engines.export_settings", label: "Export Settings", gate: "write" },
  // The llama.cpp status card (enginesLlamacpp.ts): install or update fetches from the network behind a confirmation.
  { fn: "llamacpp.install", label: "Install or Update llama.cpp", gate: "download" },
  { fn: "llamacpp.folder", label: "Choose llama.cpp and Model Folder", gate: "write" },
  // Copies the installed program into that folder and removes the old copy.
  { fn: "llamacpp.move", label: "Move llama.cpp", gate: "write" },
  { fn: "keys.set", label: "Add or Replace Key", gate: "write" },
  { fn: "keys.delete", label: "Delete Key", gate: "delete" },
  // The settings beside the models (settings UI plan 4.4): fixed model, key source, fallbacks, main memory.
  { fn: "settings.set", label: "Engine Settings", gate: "write" },
];

/** The memory key of the suggestion set aside with Not Now. */
const DISMISSED = "engines.dismissed";
/**
 * Saved VS Code setting (key without "saropaTranslate."): whether the NLLB row is hidden. A saved
 * setting, not tab memory, so it survives restarts. The NLLB folder is stored by the tool itself
 * (`engines nllb-folder`), not as a VS Code setting.
 */
export const NLLB_HIDDEN_SETTING = "nllbHidden";
/** The memory key of the last license reading. */
const LICENSES = "engines.licenses";
/** The memory key of a download Ollama refused as too old, and what the newer-Ollama lookup found. */
const TOO_OLD = "engines.ollamaTooOld";
/** The memory key of the last one-click Make Default (its notice and Undo). */
const DEFAULT_CHANGE = "engines.defaultChange";
/** The memory key of a saved default the llama.cpp model still outranks (its error and Try Again). */
const LLAMA_KEPT = "engines.llamaKept";

/** The memory key of the last Set Model Folder result line (shown on the NLLB row). */
const NLLB_NOTE = "engines.nllbNote";

/** An absolute folder path (drive letter, root slash or UNC): a picker result is checked before it goes on a command line. */
const ABSOLUTE_PATH = /^(?:[a-zA-Z]:[\\/]|\/|\\\\)/;

/**
 * Set Model Folder (old NLLB, developer view): VS Code's folder picker on this click only, then the tool
 * stores the path. Nothing is loaded or downloaded and no model runs, so no go-ahead applies. Every
 * outcome (no picker, cancelled, refused, stored) leaves one visible line on the row.
 */
async function pickNllbFolder(ctx: TabContext): Promise<void> {
  const say = (level: StatusLevel, line: string) => {
    ctx.memory[NLLB_NOTE] = { level, line };
    ctx.refresh();
  };
  // The row is only drawn in the developer view; a click from anywhere else changes nothing.
  if (!ctx.dev) {
    ctx.refresh();
    return;
  }
  if (!ctx.pickFile) {
    // The note is a warning, so it names what to do and where (the picker only exists in the VS Code window).
    say("attention", ctx.t("The folder picker is not available here. Open Saropa Translate in VS Code to choose the folder."));
    return;
  }
  const current = engineData(ctx)?.cli.engines?.find((e) => e.id === "nllb")?.folder || undefined;
  const chosen = await ctx.pickFile({ title: ctx.t("Choose the folder that holds the NLLB model"), action: ctx.t("Use This Folder"),
    folders: true, folder: current });
  if (!chosen) {
    // Cancelled: the click still ends in a visible line.
    say("checking", ctx.t("No folder chosen. Nothing changed."));
    return;
  }
  if (!ABSOLUTE_PATH.test(chosen)) {
    say("problem", ctx.t("Choose a folder by its full path."));
    return;
  }
  delete ctx.memory[NLLB_NOTE];
  const outcome = await ctx.run({ label: ctx.t("Storing the NLLB model folder"), script: "translate",
    args: ["engines", "nllb-folder", chosen, "--format", "json"], log: "onFailure", resultInTab: true });
  if (outcome.ok) {
    // The status check reads the folder again and the row shows what is in it.
    ctx.requestCheck("engines", "nllb folder");
    ctx.refresh();
  } else {
    say("problem", ctx.t("Not stored. {reason}", { reason: outcome.message || outcome.summary }));
  }
}

/** Memory key: how many times another screen asked to see the model folders. */
const SHOW_FOLDERS = "engines.showFolders";

// A click that throws leaves no card stuck busy: every part's busy flag is cleared (audit G4), so the control can be pressed again.
onFailureRelease("engines", (ctx) => {
  releaseBlobsBusy(ctx);
  releaseDataBusy(ctx);
  releaseFoldersBusy(ctx);
  releaseExportBusy(ctx);
  releaseProgramBusy(ctx);
  releaseLlamaBusy(ctx);
});

export const controller: TabController = {
  id: "engines",
  section: "pc",
  // The prerequisite first (plan 4A.2); the project check feeds the flowchart's translation-files node;
  // the settings check feeds the settings beside the models (settings UI plan 4.4), and the bench check the
  // closed Speed test section.
  checks: ["prereq", "engines", "keys", "project", "settings", "bench"],
  controls: CONTROLS,

  state(ctx) {
    const view = buildView({
      prereq: ctx.check<PrereqData>("prereq"), engines: ctx.check<EnginesData>("engines"), keys: ctx.check<KeysData>("keys"),
      project: ctx.check<ProjectCheck>("project"), dev: ctx.dev,
      dismissed: typeof ctx.memory[DISMISSED] === "string" ? ctx.memory[DISMISSED] as string : null,
      licenses: (ctx.memory[LICENSES] as LicenseResult | undefined) || null,
      nllbHidden: ctx.setting?.(NLLB_HIDDEN_SETTING) === true,
      nllbNote: (ctx.memory[NLLB_NOTE] as EngineRow["note"] | undefined) || null,
      defaultChange: defaultChangeView(ctx),
    });
    // The per-language change's Undo, kept by the shared module under the model table's card.
    view.localeUndo = undoLine(ctx, LOCALE_UNDO_CARD);
    // The settings beside the models, from the tool's settings catalog (settings UI plan step 7).
    view.settings = settingsView(ctx, ctx.check<SettingsData>("settings"), ctx.check<EnginesData>("engines"),
      ctx.check<PrereqData>("prereq"));
    // Unused Ollama files: remembered scan, open question and last result (enginesBlobs.ts).
    // The refused-start line sits in the Ollama step, where the button was confirmed.
    const refusedStart = ctx.fixNote?.(startOllamaKey(ENGINES_OLLAMA_ANCHOR));
    if (refusedStart) {
      view.flow = view.flow.map((node) => (node.id === "ollama" ? { ...node, note: refusedStart } : node));
    }
    view.blobs = blobsView(ctx);
    // The Ollama program folder: where it is, the check of a new folder, the move and its recovery (enginesProgram.ts).
    view.program = programView(ctx);
    // Ollama's logs and downloads: sizes from the status, cleanup and the move (enginesData.ts).
    view.ollamaData = dataView(ctx);
    // Given the model rows, so the same model listed as an Ollama tag moves into this card.
    view.llamacpp = llamaView(ctx, view.models);
    // The status card is independent of the larger-model card: it reads the same status but shows even when no size fits.
    view.llamaStatus = llamaStatusCard(ctx);
    // The folder rows read the larger-model view's folder buttons, so they follow the same rules for when each is offered.
    view.folderRows = foldersView(ctx, view.llamacpp);
    // Export Settings: its busy flag and the last result (enginesExport.ts).
    view.exportSettings = exportView(ctx);
    // That row's buttons (its menu and the closed header's fix) are the card's: they name it, so their question and
    // run bar open there even when the model is also the default or the suggested upgrade.
    const merged = view.llamacpp?.ollama?.tag;
    if (merged) {
      view.models = view.models.map((row) => (row.tag === merged
        ? { ...row, fix: row.fix ? inLlamaCard(row.fix) : row.fix, actions: row.actions.map(inLlamaCard) } : row));
    }
    view.signin = signinCard(ctx);
    // The closed Model checks section: one card per installed model, from the stored install checks.
    view.checks = checksView(engineData(ctx)?.cli.models || [], engineData(ctx)?.cli.install_checks, (file) => ctx.ref(file));
    // The closed Speed test section (benchmarkSpeed.ts).
    view.speed = speedSection(ctx);
    // "Folders and disk" starts closed, so a link to the model folders has to ask the page to open it.
    view.showFolders = typeof ctx.memory[SHOW_FOLDERS] === "number" ? ctx.memory[SHOW_FOLDERS] as number : 0;
    // A download Ollama refused as too old: its card says so with the lookup's result and its fix.
    view.tooOld = tooOldView(ctx, !!view.upgrade, !!view.llamacpp?.ollama);
    // A saved default the llama.cpp model still outranks: the clicked card says so, with Try Again.
    view.llamaKept = llamaKeptView(ctx, view);
    // A failed check with a log gets Open Log (style guide 4): the screen only ever sees a token.
    if (view.error?.log) {
      view.error = { ...view.error, logRef: ctx.ref(view.error.log) };
    }
    // Each step's own failure gets its log token and worded cause the same way, so its card is self-explaining.
    view.flow = view.flow.map((n) => {
      if (!n.failure) {
        return n;
      }
      const { why, ...rest } = n.failure;
      return { ...n, failure: { ...rest, ...(rest.log ? { logRef: ctx.ref(rest.log) } : {}), cause: causeCard(ctx, why) } };
    });
    // The raw cause is worded here, where the file tokens and this tab are known.
    if (view.error) {
      const { why, ...error } = view.error;
      view.error = { ...error, cause: causeCard(ctx, why) };
    }
    return view;
  },

  // The number beside the tab: how many setup steps need something (null when none).
  count(ctx) {
    const view = controller.state(ctx) as EnginesView;
    // Only steps that need the user count; an optional upgrade offer is not counted.
    const open = view.flow.filter((n) => n.level === "problem" || n.level === "attention").length;
    // A failed check counts as one item even when the last good steps are all fine, so the tab's red
    // count says something failed (visual pass 1: the failed state had no tab count).
    return view.status === "failed" ? Math.max(open, 1) : open || null;
  },

  level(ctx) {
    const view = controller.state(ctx) as EnginesView;
    return view.status === "problem" || view.status === "failed" ? "problem" : view.status === "attention" ? "attention" : null;
  },

  /**
   * The card that owns each control, so its run bar, failure, result and confirmation render beside
   * the button the person clicked (never in a banner at the top of the screen).
   */
  anchor(op, args, ctx) {
    // The Speed test section holds all of its own buttons, questions and run bars.
    if (op.startsWith("speed")) {
      return "speed";
    }
    // The llama.cpp card owns its confirmation, run bar and result.
    if (LLAMA_OPS.includes(op)) {
      // A click in the llama.cpp status card (its fixes carry the card's name) shows its run bar and result there.
      // A click on a folder row (Choose Folder, Use Default Folder, Move llama.cpp) reports on that row.
      return str(args, "card") === LLAMA_STATUS_ANCHOR ? LLAMA_STATUS_ANCHOR : str(args, "card") === LLAMA_FOLDERS_CARD ? FOLDERS_ANCHOR : LLAMA_ANCHOR;
    }
    // The model folder's own buttons (Change Folder, Use Default Folder, Undo) report on their row too.
    if (FOLDER_OPS.includes(op)) {
      return FOLDERS_ANCHOR;
    }
    // Export Settings reports in its own card, never in a banner.
    if (EXPORT_OPS.includes(op)) {
      return EXPORT_ANCHOR;
    }
    const view = controller.state(ctx) as EnginesView;
    const tag = str(args, "tag")?.toLowerCase() || null;
    const current = view.models.find((m) => m.role === "current")?.tag.toLowerCase() || null;
    // Where a model's row is drawn: the larger model's card for its Ollama way, else the model table.
    const rowCard = tag && tag === view.llamacpp?.ollama?.tag.toLowerCase() ? LLAMA_OLLAMA_ANCHOR : "table";
    switch (op) {
      case "ollama":
        // Update Ollama drawn in a refused download's card names that card, so its question and run bar open
        // there; any other Ollama step (and any card name a download cannot have) belongs to the Ollama step.
        return (DOWNLOAD_CARDS as readonly unknown[]).includes(str(args, "card")) ? downloadCard(str(args, "card")) : "ollama";
      case "retryLlamaRelease":
        // Try Again sits in the card that shows the failure, so its run bar opens there.
        return defaultCard(str(args, "card"));
      case "tooOldLook":
        // Look Again sits in the refused download's card; its lookup reports there.
        return downloadCard(str(args, "card"));
      case "dataClean":
      case "dataClearLog":
      case "dataDeleteCopy":
        // The logs-and-downloads card owns its questions and run bars.
        return DATA_ANCHOR;
      case "programAsk":
      case "programRecover":
      case "programChoose":
      case "programRecheck":
        // The program-folder card owns its check, its confirmation and its move's run bar.
        return PROGRAM_ANCHOR;
      case "recheck":
        return "flow";
      case "signin":
      case "signinCheck":
        return SIGNIN_ANCHOR;
      case CHECKS_OP:
        // Check This Model sits in the Model checks section; its run line and result open there.
        return CHECKS_ANCHOR;
      case "download":
      case "makeDefault":
      case "undoDefault":
        // A control of the "Translating with" line names its own card, so the run bar and notice open beside it.
        if (str(args, "card") === "top") {
          return "top";
        }
        // A button of the larger model's card names its card, as Update Ollama does. Fix: the default or suggested
        // model's click was sent to the Models step or upgrade card, so the question opened away from the button.
        if (str(args, "card") === LLAMA_OLLAMA_ANCHOR) {
          return LLAMA_OLLAMA_ANCHOR;
        }
        // The upgrade card owns its suggested model.
        if (view.upgrade && tag && tag === view.upgrade.suggested.tag.toLowerCase()) {
          return "upgrade";
        }
        return tag && tag === current ? "models" : rowCard;
      case "goBack":
        return view.followUps ? "follow" : "table";
      case "remove":
        // Fix: a model row's menu anchored its question to the follow-up section, a closed fold, so the question
        // was hidden. Only a click made in that section asks there; a row's click asks in the Models section.
        return view.followUps && str(args, "from") === "follow" ? "follow" : rowCard;
      case "useForLanguage":
      case "defaultForLanguage":
        // Their Undo line sits above the model table.
        return "table";
      case "license":
        return rowCard;
      case "oneClick":
        // The one-click buttons of the logs-and-downloads card (Move, Undo Move, Finish Recovery) report there.
        if (typeof args === "string" && args.startsWith(DATA_KEY_PREFIX)) {
          return DATA_ANCHOR;
        }
        // The Undo of a per-language change sits under the model table, where the change ran.
        return args === undoKey(LOCALE_UNDO_CARD) ? "table" : null;
      case "learn":
        // Read Model Licenses sits under "About the model list" in "Folders and disk", not in the model table.
        return "about";
      case "keySet":
      case "keyDelete":
        return "engines";
      case "setting":
        // Fix: the question of a widening switch ("Use keys from the environment") had no card, so it
        // opened in the top part, a banner away from the switch that asked it. It now opens in the
        // settings card's own slot, under the switches.
        // Only the switch that asks first has a question to place; the others save in their own row.
        return view.settings?.keysFromEnv?.confirm && str(args, "id") === view.settings.keysFromEnv.id ? "settings" : null;
      default:
        // Settings rows draw their own outcome line in place.
        return null;
    }
  },

  /**
   * Opened from another tab's link. `{ blobs: "scan" }` (Setup's model-folder card, "Show Model Folders") reads the
   * Ollama folders at once, so the folder list with its Open Folder, Move and Delete buttons is there without a second
   * click. The scan only reads (no file changes), so it runs by itself like every read-only check. Untrusted shape:
   * anything else is ignored and the tab just opens.
   */
  focus(args, ctx) {
    if (args && typeof args === "object" && (args as { blobs?: unknown }).blobs === "scan") {
      // The list sits in a closed section: count the request so the page opens it.
      ctx.memory[SHOW_FOLDERS] = ((ctx.memory[SHOW_FOLDERS] as number | undefined) || 0) + 1;
      // Not awaited: the tab opens now and shows the scan's own progress line while it reads.
      // A throw here has no click to carry it to the card: it is logged, the busy state is released and the card is redrawn,
      // so the Scan button is usable again (audit G4).
      void safe("engines open scan", () => handleBlobsOp("blobsScan", null, ctx), {
        what: ctx.t("The search for unused files could not run."), todo: ctx.t("Press Find Unused Ollama Files to try again."),
        onError: () => { releaseBlobsBusy(ctx); ctx.refresh(); } });
    }
  },

  async handle(op, args, ctx) {
    // The part handlers below (unused files, program folder, settings) are tried in turn, and a part that did
    // not take the op cannot be told from one that ran, so one stepped context covers the whole click: a Stop
    // in one part's run starts nothing in a later part (steps.ts). No handler keeps ctx past the click.
    ctx = stepped(ctx);
    if (op.startsWith("speed")) {
      const data = speedData(ctx);
      // "speedCheck" is Try Again of an unreadable section; any other click without data reads it too.
      if (!data || op === "speedCheck") {
        ctx.requestCheck("bench", op);
        ctx.refresh();
        return;
      }
      await speedHandle(op, args, ctx, data, realFiles);
      return;
    }
    // Not Now: the card goes away for this suggestion; its row offers it again (plan 8).
    if (op === "notNow") {
      const tag = str(args, "tag");
      ctx.memory[DISMISSED] = tag;
      ctx.refresh();
      return;
    }
    if (op === "showUpgrade") {
      delete ctx.memory[DISMISSED];
      ctx.refresh();
      return;
    }
    // UI plan 4.8 (work item 16): comparing with the model in use happens on This PC > Models. The upgrade card's
    // step opens that tab with the model chosen (its focus); nothing runs from this click.
    if (op === "trial") {
      const row = rowOf(ctx, str(args, "tag"));
      // Only a model the status lists; without a host that opens tabs, the redraw is the click's outcome.
      if (row) {
        ctx.open?.("benchmark", { trial: row.tag });
      }
      ctx.refresh();
      return;
    }
    // W11: the per-language model choice lives on Setup > Languages (language first, one row per language), so the
    // row menu's item opens that page; the choice itself is applied there (applyLocaleChoice).
    if (op === "useForLanguage" || op === "defaultForLanguage") {
      ctx.open?.("languages", { section: "model" });
      ctx.refresh();
      return;
    }
    // Go Back applies on this click too, with the same Undo (plan 6b and 9.8).
    if (op === "goBack") {
      await applyGoBack(ctx);
      return;
    }
    // Make Default and its Undo apply on this click, with no confirmation (owner ruling).
    if (op === "makeDefault" || op === "undoDefault") {
      const tag = str(args, "tag");
      if (tag) {
        await applyDefault(ctx, tag);
      } else {
        ctx.refresh();
      }
      return;
    }
    // Try Again after the llama.cpp model could not be turned off.
    if (op === "retryLlamaRelease") {
      await retryLlamaRelease(ctx);
      return;
    }
    // Dismiss clears the notice and its Undo; nothing else changes.
    if (op === "dismissDefault") {
      delete ctx.memory[DEFAULT_CHANGE];
      ctx.refresh();
      return;
    }
    // The legacy NLLB row: hide it or show it again. Saves a VS Code flag only (no model, download or run)
    // and ends with a visible redraw. Its model folder goes through pickNllbFolder below.
    if (op === "nllbHide" || op === "nllbShow") {
      await ctx.updateSetting?.(NLLB_HIDDEN_SETTING, op === "nllbHide" ? true : undefined);
      ctx.refresh();
      return;
    }
    // Look Again in a refused download's card: the same read-only lookup, for the remembered refusal only.
    if (op === "tooOldLook") {
      const m = ctx.memory[TOO_OLD] as TooOldMemory | undefined;
      // A second click while the first lookup still runs would be refused as busy and read as "no answer".
      if (m && m.state !== "checking") {
        await lookForNewerOllama(ctx, { tag: m.tag, anchor: m.anchor, line: m.line });
      } else {
        // Already looking, or nothing remembered (a reload cleared it): the redraw is the click's visible outcome.
        ctx.refresh();
      }
      return;
    }
    // Re-check and Look Online Now: a click that goes online for version numbers only.
    if (op === "recheck") {
      await recheck(ctx);
      return;
    }
    // Card Recheck: one step's own read-only check, nothing else. The kind is whitelisted because it comes from
    // the page; no online lookup, download, Ollama start or translation is reachable from here.
    if (op === "recheckCard") {
      const kind = CARD_CHECKS.find((k) => k === str(args, "kind"));
      if (kind) {
        ctx.requestCheck(kind, "card re-check");
      }
      // Always send the tab's state again: the scheduler answers with a result only when the check runs to an
      // end, so a refused kind, a check that cannot start (no folder, prerequisite missing, frozen) or one
      // that stored nothing would leave the Recheck button's busy spinner on for good. The redraw ends it.
      ctx.refresh();
      return;
    }
    // Read Model Licenses: only with a downloaded model, the same rule that shows the button.
    if (op === "learn" && engineData(ctx)?.cli.models.some((m) => m.installed === true)) {
      await readLicenses(ctx);
      return;
    }
    // Get License Text: one https download of that text, on this click only.
    if (op === "license") {
      const row = rowOf(ctx, str(args, "tag"));
      const url = row?.license?.source_url;
      if (row && url && url.startsWith("https://")) {
        await ctx.run({ label: ctx.t("Getting the license text of {version}", { version: row.version }), script: "translate",
          args: ["models", "fetch-license", "--model", row.model_id, "--url", url], log: "always" });
        ctx.requestCheck("engines", "license");
        return;
      }
      ctx.refresh();
      return;
    }
    // Check This Model: the click is the go-ahead, so it runs at once (enginesChecks.ts).
    if (op === CHECKS_OP) {
      await runCheckModel(args, ctx, engineData(ctx)?.cli.models || [], engineData(ctx)?.cli.install_checks);
      return;
    }
    // The sign-in card's Check Again, for entries that could not be read.
    if (op === "signinCheck") {
      ctx.requestCheck("engines", "sign-in entry");
      ctx.refresh();
      return;
    }
    // Set Model Folder on the old NLLB row: the picker, then the path is stored (no model run).
    if (op === "nllbFolder") {
      await pickNllbFolder(ctx);
      return;
    }
    // Unused Ollama files: scan, ask, delete, move, ignore, use this folder (enginesBlobs.ts).
    if (await handleBlobsOp(op, args, ctx)) {
      return;
    }
    // Export Settings: writes the engine settings file and offers Copy Path and Copy JSON (enginesExport.ts).
    if (EXPORT_OPS.includes(op) && await handleExportOp(op, args, ctx)) {
      return;
    }
    // The folder rows: Change Folder, Use Default Folder and Undo of the Ollama model folder (enginesFolders.ts).
    if (FOLDER_OPS.includes(op) && await handleFolderOp(op, args, ctx)) {
      return;
    }
    // The Ollama program folder: choose, check, move, recover (enginesProgram.ts).
    if (PROGRAM_OPS.includes(op) && await handleProgramOp(op, args, ctx)) {
      return;
    }
    // Ollama's logs and downloads: Clean Up, Clear Current Log and Delete Old Copy each ask first (enginesData.ts).
    if (DATA_OPS.includes(op) && handleDataOp(op, args, ctx)) {
      return;
    }
    // The larger model through llama.cpp: install, download, use (enginesLlamacpp.ts).
    if (await handleLlamaOp(op, args, ctx)) {
      return;
    }
    // The settings beside the models (enginesSettings.ts) save from their own clicks.
    if (await handleSettingOp(op, args, ctx)) {
      return;
    }
    const request = confirmFor(op, args, ctx);
    // Every click ends visibly: a confirmation bar, or the state sent again when nothing applies.
    if (request) {
      ctx.askConfirm(request);
    }
    ctx.refresh();
  },

  // The unused-files card asks with its own armed button; every other question is a confirm bar.
  repeat(request, ctx) {
    const pending = request.data as Pending;
    if (isBlobsPending(pending)) {
      repeatBlobs(pending, ctx);
      return;
    }
    // A speed test whose choices changed since the blocked run is said in its section instead of asked again.
    if (pending.kind === "speed" && speedChanged(pending, ctx)) {
      return;
    }
    ctx.askConfirm(request);
  },
  async confirm(_confirmId, ctx) {
    const pending = ctx.confirmData() as Pending | null;
    // Only data this controller put there (the host already checked the id).
    if (!pending || typeof pending !== "object" || typeof (pending as { kind?: unknown }).kind !== "string") {
      ctx.refresh();
      return;
    }
    // The Undo button of a per-language model change (screens/undo.ts): models locale-undo of exactly that change.
    if (isUndoData(pending)) {
      await runUndo(ctx, pending);
      return;
    }
    ctx.refresh();
    // The confirming button of the unused-files part carries its own data (enginesBlobs.ts).
    if (isBlobsPending(pending)) {
      await runBlobsPending(pending, ctx);
      return;
    }
    // The logs-and-downloads card's one-click buttons and confirmations (enginesData.ts).
    if (isDataPending(pending)) {
      await runDataPending(pending, ctx);
      return;
    }
    // The folder rows' Clean Logs confirmation (enginesFolders.ts).
    if (isFolderPending(pending)) {
      await runFolderPending(pending, ctx);
      return;
    }
    // The program-folder card's Move Ollama and Finish Recovery confirmations (enginesProgram.ts).
    if (isProgramPending(pending)) {
      await runProgramPending(pending, ctx);
      return;
    }
    // The speed test's run and its judging-sheet replacement (benchmarkSpeed.ts).
    if (pending.kind === "speed" || pending.kind === "speedSheets") {
      const data = speedData(ctx);
      if (data) {
        await speedConfirm(pending, ctx, data, realFiles, () => new Date());
      } else {
        speedNothingRun(ctx);
      }
      return;
    }
    // The llama.cpp card's Install and Download confirmations (enginesLlamacpp.ts).
    if (isLlamaPending(pending)) {
      await runLlamaPending(pending, ctx);
      return;
    }
    await runPending(pending, ctx);
  },
};
