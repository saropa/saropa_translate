/*
 * Translate > Translate (UI plan 4.4, 4.4b, 4.4c, 4.8; work items 8, 16 and 21): what is missing per
 * language, the one button that translates, the languages and the model as read-only lines (each with the
 * button that changes it on its Setup page), the last run, then regional English (spelling rules, no
 * model), the Flutter text list and the engine as folds.
 *
 * Moved away (UI plan 4.4, items 6a, 6b and 16): the language ticks (the languages are chosen on Setup >
 * Languages), the project choices (Setup > Languages), the background helper (Setup > Settings), and the
 * per-run model pick and "Try a small batch first" (one model setting on Setup > Engine; trials and the
 * preview-only batch on This PC > Models).
 *
 * Rules:
 *   - the tab fills itself from read-only checks; there is no Check button and nothing to type;
 *   - a translation run starts only from a person's click, which is the one place the owner go-ahead can be
 *     handed on, and only to that child (the run service enforces it). W8 (UX redesign D1): that click is the
 *     Translate button's own one-click token (translateStart), with Undo This Run after; the inline question
 *     comes back with the gear option "Ask before every file change", while a paused run waits (a new run
 *     replaces it), and for an op that is not a click (the regional Translate {language}, a command, Run Again);
 *   - the engine checklist, the languages, regional English and the text list are separate parts; one
 *     failing or finishing never hides another;
 *   - W3 (UX redesign 7.2): while anything blocks a run, the numbered steps (blockSteps) stand where the
 *     Translate button is: the engine's lines, the languages and the approval, with only the first unmet
 *     step's fix blue. Start Ollama, Use {model}, Use {model} Instead and Download {model} run in place;
 *     Allow Changes is one of the steps, never the screen's prominent button otherwise;
 *   - while the project's changes are not approved, the headline offers Allow Changes and no button
 *     that writes the project is shown (screens/approval.ts);
 *   - the screen gets data (numbers, codes, names); its sentences come from translate.en.json. Only
 *     confirm bars and refusal lines are written here.
 *
 * After the checking rules change, the home says how many stored translations now fail a check added or tightened
 * since they were made (the review check's `levels preview` list, stricterCount) and opens Review on that group
 * ("Fails a newer check"). Nothing is said when none fail or the list could not be read.
 *
 * The run card narrows one run only by the texts ticked in the preview (run --key), and by the one language
 * another tab handed over (Problems > Translate These). Both live in tab memory, are checked again at the
 * click, and reach the command only through runArgs().
 *
 * No vscode import.
 */
import { CheckResult, EnginesStatus, ProjectCheck, ProjectConfig, ProjectConfigChange } from "../../checks/types";
import { FINAL_JOB_STATES as ENDED_JOB_STATES } from "../../services/cancelStuck";
import { JobRow } from "../../types";
import { GitData, classify, translationPatterns } from "../../git/finishModel";
import { FOLDER_PREVIEW_MAX, FolderPreviewFact, LanguagePlan, PlannedText, RegionalFacts, TranslateFacts } from "../../checks/kinds/flutter";
import { ApprovalState, ApprovalSwitch, approvalOpLine, approvalRefusal, approvalState, approvalStaleFor, approvalSwitch,
  changeApproval } from "../approval";
import { CauseCard, CauseText, REMOVE_DUPLICATES_KEY_PREFIX, RESOLVE_CONFLICT_KEY_PREFIX, RemoveDuplicatesData, ResolveConflictData, ScreenFix,
  FIX_LISTS_KEY_PREFIX, FixListsData, causeCard, causeText, fileToken, isFixLists, isRemoveDuplicates, isResolveConflict, outcomeCard, removeDuplicatesLocale, resolveConflictLocale,
  screenFix } from "../../causes";
import { resolveConflict, resolveUndoText } from "../conflicts";
import { settleLanguageLists } from "../languageLists";
import { CleanedPass, FixedFile, FormattedPass, RegisteredPass, cleanedFromCauses, cleanedLine, cleanedUndoText, duplicatesUndoText, fixedFromCauses, fixedFromRows, fixedLine, formattedFromCauses, formattedLine, formattedUndoText, registeredFromCauses, registeredFromRows, registeredLine, registeredUndoText, removeDuplicates } from "../duplicates";
import { Cause, Refusal, appsPart } from "../../progressLine";
import { START_OLLAMA_OP, ollamaUpSince } from "../ollamaStart";
import { NextStep, coverageOf } from "../coverage";
import { FinishOffer, TabContext, TabController, TabGate } from "../tab";
import { UndoData, UndoLine, backupRunOf, clearUndo, isUndoData, offerUndo, offeredRun, runUndo, setAsideUndo, undoKey, undoLine } from "../undo";
import { projectEntry } from "./projectSettings";
// The newer-check list the review check already reads (levels preview), counted as Review counts its group.
import { ReviewCheck, itemId } from "./reviewModel";
import { ReadyView, readinessFor } from "./translateReady";
import { helperRestart } from "./helperClick";
import { LanguageTableView, MOVED_TO_PROBLEMS, MenuItem, controller as overview, languageTableView, projectArg, setTargetLine, tableRowLine,
  tableRowRun, appendTargetLine } from "./overview";
import { runBeforeSteps } from "./afterRunSteps";
import { HOLDING_ANCHOR, HOLDING_ASIDE_KEY, HOLDING_WRITE_KEY, HoldingData, HoldingView, holdingView, isHoldingData,
  runHoldingFix } from "./translateHolding";
import { foundManifestPlace, manifestPlace, pickManifestPlace, resetManifestPlace } from "./manifestPlace";
import { StatusLevel } from "../status";
import { stepped } from "../steps";
import { VARIETY_ANCHOR, VARIETY_KEY_PREFIX, VarietiesView, VarietyRunData, askAdapt, handleVarietyFix, moreVarietyRows, offerRegionalUndo, pickVariety, startVarietyRun,
  varietiesView, varietyTags, varietyWrites } from "./translateVarieties";
import { atSection, pinLog } from "../../pathLinks";
import { readRulesAuto, rulesAutoKey } from "../../services/rulesAuto";
import { isTryOp, isTryPending, tryAnchor, tryConfirm, tryHandle, tryView } from "./tryTexts";

/** Preview rows shown in all. */
const PREVIEW_SHOWN = 20;

/**
 * The run slot (data-anchor) of the blocked steps (W3): Start Ollama, Use {model} and Download {model} show
 * their progress and result under the step that offered them. The name stays "engine" so a run started from an
 * older screen still finds its slot.
 */
export const ENGINE_ANCHOR = "engine";

/**
 * One-click keys of the in-place model fixes of the blocked steps (W3). One key per act and model, so two
 * buttons on one draw never replace each other's token; the prefix maps every one of them to ENGINE_ANCHOR.
 */
const MODEL_KEY_PREFIX = "model:";
const USE_MODEL_KEY = `${MODEL_KEY_PREFIX}use`;
const SMALLER_MODEL_KEY = `${MODEL_KEY_PREFIX}smaller:`;
const DOWNLOAD_MODEL_KEY = `${MODEL_KEY_PREFIX}download:`;

/**
 * A blocked step's fix as the screen draws it (W3, UX redesign 7.2). The screen words the label from `act`
 * (translate.en.json), so only names and sizes travel here.
 *   start     Start Ollama in place (one-click token, shared ollamaStart.ts handler)
 *   use       Use {model}: make the model that fits the default (one-click token, engines make-default)
 *   smaller   Use {model} Instead: the same act for a smaller model that fits this graphics card
 *   download  Download {model}, {size}: the click is the go-ahead for that download (owner decision D6)
 *   allow     Allow Changes (the approval switch's one-click token; no token: the op says why nothing changed)
 *   engine    Open Engine, for what only Setup > Engine can do (install Ollama, a start this PC cannot run)
 *   choose    Choose a Model: Setup > Engine, where every model is listed (no model is known to fit)
 *   others    Other Models…: the same place, as the text action beside Use {model}
 *   recheck   Check Again: the header's refresh, for an engine that could not be checked
 *   languages Change Languages: Setup > Languages
 */
export interface StepFix {
  act: "start" | "use" | "smaller" | "download" | "allow" | "engine" | "choose" | "others" | "recheck" | "languages";
  /** The one-click token the click sends back as a confirm; absent for a button that only opens a place. */
  token?: string;
  /** Present (true) while this button's click is being acted on: the screen shows it waiting. */
  busy?: true;
  /** Why the last click on this button started nothing (Start Ollama's refusal line); absent otherwise. */
  note?: string;
  /** The model the label names, and its download size ("6.6 GB") for Download. */
  model?: string;
  size?: string;
}

/**
 * One numbered step before the first run (W3, UX redesign 7.2 "First run: blocked steps"). The list stands
 * where the Translate button is while any step is unmet, and only the first unmet step's fix is blue.
 *   done     met: a check icon and the fact, with an optional text action (`fix`)
 *   blocked  the first unmet step: its fix is the one blue button and runs in place
 *   waiting  a later unmet step: `waitsFor` names the earlier step it needs, else its fix is a text action
 *   checking its check has not answered yet: no fix
 */
export interface BlockStep {
  id: "engine_checked" | "ollama_installed" | "ollama_running" | "model_chosen" | "model_downloaded" | "model_fits" | "languages" | "approval";
  state: "done" | "blocked" | "waiting" | "checking";
  /** The 1-based number of the unmet step this one needs first; the screen says "Waits for step {n}". */
  waitsFor?: number;
  /** The model the row names (downloaded, too big), or the model that fits for "No model is chosen". */
  model?: string;
  /** How many languages are chosen (the languages row). */
  count?: number;
  /** The project's name (the approval row). */
  project?: string;
  fix?: StepFix;
  /** A second, text-only action beside the fix (Other Models... beside Use {model}). */
  more?: StepFix;
  /** Why the last in-place fix of this step started nothing (another run was under way); absent otherwise. */
  error?: string;
}

/** What a one-click model fix carries back to confirm() (kept in the extension, never sent). */
// Two members, one literal kind each, so a check on `kind` narrows them out of ConfirmData in confirm().
type ModelFixData = { kind: "useModel"; tag: string; from: BlockStep["id"] } | { kind: "downloadModel"; tag: string; from: BlockStep["id"] };

/** A model as the screen states it (owner ruling: version, tag, size, installed build and date). */
export interface ModelView {
  tag: string;
  name: string;
  size_gb: number | null;
  installed: boolean;
  build: string | null;
  date: string | null;
}

/** One line of the engine checklist. */
export interface ChecklistItem {
  id: "checking" | "unreadable" | "not_installed" | "not_running" | "no_model" | "model_missing" | "model_too_big";
  level: StatusLevel;
  /** The model the line is about, when it is about one. */
  model?: string;
}

/** One language row. */
export interface LanguageRow {
  locale: string;
  name: string;
  missing: number;
  changed: number;
  broken: number;
  total: number;
  /**
   * In the next run. True for every language with texts to do, unless another tab handed one language over
   * (focus): the languages themselves are chosen on Setup > Languages, so this tab has no ticks (UI plan 4.4b).
   */
  ticked: boolean;
  model: string | null;
}

/**
 * The model line (UI plan 4.4 row 3 and 4.8): the one model setting of Setup > Engine as this tab reads it,
 * read-only. `main` is the default model's name; `others` the languages whose own model differs from it.
 */
export interface ModelLine {
  main: string | null;
  others: { language: string; model: string }[];
}

/** The log of a failed part: its path as text, and the token Open Log sends back. */
export interface LogView {
  log: string | null;
  logRef: string | null;
  /** Why it failed, with its fix; absent when the tool named nothing. */
  cause?: CauseCard;
}

/** Why one model was not loaded, with sizes already in the units the card shows. */
export interface CauseView {
  code: Refusal["code"];
  model: string;
  /** GB needed (model plus spare) and GB free, and the MB missing; null unless the code is "vram". */
  need: string | null;
  free: string | null;
  short: number | null;
  /** A smaller model is installed, so the card can point at the run's model picker. */
  smaller: boolean;
  /** Apps to close, largest first, with the MB each holds; absent when they could not be read. */
  apps?: { name: string; mb: number }[];
  /** False when closing apps cannot cover the shortfall. */
  appsEnough?: boolean;
  /** A newer reading than the refusal found room for the model. */
  fits?: boolean;
  /** The model's measured size did not hold for this load, so the check asks for the estimate again. */
  measuredDropped?: boolean;
}

/** How a run of this tab ended, as the result card shows it. */
export interface ResultView {
  kind: "translate" | "regional" | "manifest";
  level: StatusLevel;
  /** "counting" until the check after the run has read the project again. */
  phase: "counting" | "finished" | "stopped" | "failed" | "unknown";
  written: number;
  left: number;
  /** Why nothing ran (the tool's own plain sentence for a refused start); "" otherwise. */
  line: string;
  /** The run's log, shown on the card of a run that did not finish. */
  log: string | null;
  /** The token Open Log sends back, so the result card carries its own log button. */
  logRef: string | null;
  /** A stopped or failed run whose texts could not be counted again: written and left are then not known. */
  uncounted?: true;
  /**
   * A translation run started without a count (owner ruling, contacts report: the count never blocks): how many it
   * wrote is not known, so the card says only how many texts still wait after it (`left`, from the next count).
   */
  blind?: true;
  /** The refusal's own line already says what to do, so the card adds no general retry sentence. */
  fixInLine?: true;
  /** Why models were not loaded; the card words each with its fix. Absent or empty for any other ending. */
  causes?: CauseView[];
  /** Why the run failed, stopped early or wrote nothing, with its fix; absent when `causes` says it. */
  cause?: CauseCard;
}

/** The tab's view model. */
export interface TranslateState {
  /**
   * "counting": the first count of this project is still under way while its languages are known (project check), so
   * the home is drawn with Translate on rather than the first-check card (owner ruling: the count never blocks).
   */
  status: "not_checked" | "unavailable" | "failed" | "counting" | "ready";
  /**
   * True when the numbers come from a count that worked (W1). False while the count runs, failed or never ran: the
   * Translate button then has no number and the run works out its own texts (owner ruling: the count is information).
   */
  counted: boolean;
  unavailable: "no_folder" | "no_python" | "old_python" | "no_tool" | "no_files" | "only_english" | null;
  /** Set when the languages could not be counted. The command's own words stay in the log. */
  error: LogView | null;
  checkedAt: string | null;
  /** When the older counts still shown were taken, after a failed count; null otherwise. */
  lastGoodAt: string | null;
  /** False in a build without translation runs. */
  translation: boolean;
  /** Whether the tool may write this project; "needed" shows Allow Changes in the headline. */
  approval: ApprovalState;
  /** Why the last Allow Changes did not work (the tool's own sentence); "" otherwise. */
  approvalError: string;
  /** The log of that failure, for Open Log; null when there is none. */
  approvalLogRef: string | null;
  /** What the last approval click changed ("Changes to my_app are allowed."); "" otherwise. */
  approvalDone: string;
  /** A click that changed nothing on a project that already allows changes: shown as neutral information. */
  approvalNote: string;
  /** The one-click Allow Changes / Disallow Changes button, or null when there is none to show. */
  approvalSwitch: ApprovalSwitch | null;
  engine: { level: StatusLevel; models: ModelView[]; items: ChecklistItem[]; better: ModelView | null;
    /** Models of the next run that cannot load right now for lack of graphics memory; a warning, not a block. */
    memory?: CauseView[];
    /**
     * Start Ollama in this card (a one-click token) beside "The engine is not running", so that line has its
     * fix where it is shown (UI style guide 7.11). Absent when Ollama runs or this PC has no start command.
     */
    start?: ScreenFix };
  /**
   * W3: the numbered steps before the first run, drawn where the Translate button is. Empty when nothing blocks
   * the run (or nothing can run: translation off, a read-only project, nothing waiting).
   */
  steps: BlockStep[];
  /**
   * The one status line above the Translate button (translateReady.ts): the links a click meets, each green or with its
   * own fix, and the link that would make the click fail, if any, so the button says why in place.
   */
  readiness: ReadyView;
  languages: LanguageRow[];
  /** Texts waiting in all languages, and in the ticked ones. */
  total: number;
  selected: { texts: number; languages: number };
  /**
   * The project's texts left with the parts that add up to them (coverage.ts), and the texts with a translation whose
   * US English changed: a run does those again, so they are in `total` but not left. Null before a check counted.
   */
  left: { left: number; next: NextStep | null; changed: number } | null;
  // `key` is the text's ID (sent back when its box is ticked); `picked` is whether its box is ticked.
  /** The "Try {count} Texts" card (tryTexts.ts); null when it does not apply. */
  tryTexts: object | null;
  preview: { open: boolean; rows: { language: string; text: string; english: string; key: string; picked: boolean }[]; more: number };
  /**
   * What narrows the next run: how many texts are ticked in the preview. Fix (UI plan 4.8, item 16): the
   * per-run model pick and the small batch were a second and third place to choose a model and a sample;
   * the model is now the one setting of Setup > Engine (modelLine) and trials live on Compare Models.
   */
  run: { picked: number };
  /** The one model setting, read-only, with Change Model beside it; null until the engine check answered. */
  modelLine: ModelLine | null;
  /**
   * Translation files Git reports changed (work item 14): the last-run card offers "Review Changes in {n}
   * Files", which opens Translate > Finish. 0 without Git or with nothing changed.
   */
  changedFiles: number;
  /**
   * Whether this project is in background runs (registry E1), read-only (work item 35): the switch lives on
   * Setup > Projects, which the line's link opens. Null until the settings check named the project.
   */
  background: boolean | null;
  /** Languages of the run under way, so their rows can show it. */
  running: string[] | null;
  result: ResultView | null;
  /**
   * `off` are the regional languages the user unticked: only the ticked ones are written (variants --locale).
   * Shown as ticks only when there is more than one regional language to choose from.
   */
  regional: (Omit<RegionalFacts, "varieties" | "previews"> & { names: Record<string, string>; off: string[]; otherLanguages?: boolean;
    /** How the last Add Found Regional English ended, shown in the regional card; absent until one ran. */
    foundNote?: { level: "ok" | "problem"; line: string; logRef?: string | null };
    /** True while Add Found Regional English runs, so the button cannot be pressed twice. */
    foundBusy?: boolean;
    /** Opaque open tokens of the uncovered folders (key: project-relative folder), so the card can link them. */
    folderRefs?: Record<string, string>;
    /**
     * Read-only preview of Set Up This Folder per uncovered folder (key as folderRefs): the settings lines the change would
     * add, a sentence naming the sets it would pin to their current languages, or `note` saying in words why there is none.
     */
    folderPreviews?: Record<string, { lines: string[]; pinned: string; note?: string; logRef?: string }> }) | null;
  regionalError: LogView | null;
  /**
   * WS27: regional versions of other languages (translateVarieties.ts): per language and version the notes
   * with their fixes, Adapt with the Model, and the Regional differences card; null when the project has none.
   */
  varieties: VarietiesView | null;
  /**
   * Why a regional note's Translate {language} asked nothing: the engine checklist line in the way, with its
   * in-place fix when it has one; `item` null means nothing waits in that language. Null when it can ask.
   */
  varietyRefusal: { name: string; item: ChecklistItem | null; fix?: ScreenFix } | null;
  manifest: { stale: boolean; differences: { id: "list" | "texts" | "format" | "language"; name: string }[] } | null;
  /** `missing`: the English file the list needs and the project lacks, for the card's own words and button. */
  manifestError: (LogView & { missing?: string }) | null;
  /**
   * Where the text list is written when the user chose a folder or a file by hand (manifest --arb-dir and
   * --template). Null means the tool finds both itself; the picker buttons are offered only with a picker.
   * Fix (UI plan 4.4c, item 21): "Found automatically" stood where the path should be, so `found` carries the
   * folder and file the project's own settings name; the screen shows them with "(found automatically)".
   */
  manifestPlace: { folder: string | null; template: string | null; canPick: boolean;
    found: { folder: string | null; template: string | null } };
  /**
   * Update Flutter Text List as one click (plan 6b: reversible, so no confirm): the button's one-click token,
   * and busy while its click runs. Null when there is nothing to write or the project may not be written.
   */
  manifestUpdate: { token: string; busy?: true } | null;
  /** The shared Undo line of the list card (screens/undo.ts): Undo of the last update, or its result. */
  listUndo: UndoLine | null;
  /** Texts a stopped run left unsaved, or a holding file that cannot be read, each with its fix; null when neither. */
  holding: HoldingView | null;
  /** The holding check failed: its line, cause and log, for the card that offers to look again; null otherwise. */
  holdingError: LogView | null;
  /**
   * W8 (UX redesign D1): the Translate button as one click. Its one-click token starts the run (the click is the
   * go-ahead for that run, Undo This Run follows); `busy` while its click is acted on; `note` says why the last
   * click started nothing (an out-of-date button). Null when the button asks first instead (its op opens the
   * inline question): the gear option "Ask before every file change" is on, a paused run would be replaced, the
   * run cannot start now, or the host issues no tokens.
   */
  translateStart: { token: string; busy?: true; note?: string } | null;
  /**
   * Finish of the whole project, the blue button here while no language was handed over. Owner (2027-01-02): two main
   * buttons, Finish on Status and Translate here, left people guessing which to press. Null where it cannot run.
   */
  finishAll: FinishOffer | null;
  /**
   * Create Regional English / Varieties as one click (plan 6b and 9.8: rules only, a backup is kept and the run
   * is undone from the card, so no confirm). Null when nothing waits, none is ticked or the project may not be
   * written.
   */
  regionalWrite: { token: string; busy?: true } | null;
  /** The shared Undo line of the regional card: Undo of the last rules run (Create, Remake, Replace), or its result. */
  regionalUndo: UndoLine | null;
  /**
   * The language another tab (Problems > Translate These) asked for, or null. `seq` is new for every
   * request so the screen scrolls to the row once per request. Selection only: nothing is started.
   */
  focus: { locale: string; name: string; seq: number } | null;
  /** UX redesign W7: the home's run panel (its top section), beside the frame's run bar drawn in it. */
  panel: PanelView;
  /** W9: the language table under the Translate button (Overview's list, its sort, row actions and Progress over time). */
  table: HomeTable;
  /**
   * Stored translations that fail a check added or tightened since they were made (the review check's newer-check
   * list). 0 when none fail, the list could not be read or the review check has not answered yet: the screen then
   * shows nothing, since there is nothing to do (owner ruling: nothing shown when none newly fail).
   */
  stricter: number;
}

/**
 * The home's run panel (UX redesign W7, spec 6 and 7.2): what the frame's run bar does not say. The bar itself (X of N,
 * percent, words a minute, expected end, the current text, Pause, Pause After {language}, Stop) is placed in the
 * panel's slot by the frame.
 */
export interface PanelView {
  /**
   * The texts that waited per language code when this tab's translation run started, for the panel's "X of N" per
   * language; null when not known (a run started from another tab, a narrowed run, or after a project change). The
   * finished counts come from the run itself (RunState.perLocale), which the screen reads from each progress frame,
   * so the list moves with the run without a new state.
   */
  totals: Record<string, number> | null;
  /** The project's language names by code, so the panel names each language of the run. */
  names: Record<string, string>;
  /** When the newest ended translation run or redo ended and how long it worked (paused time not counted); else null. */
  ended: { at: string; ms: number | null } | null;
  /** Undo This Run of that ended run (every part of it), or the result of its Undo; null when there is none. */
  undo: UndoLine | null;
}

/** The card (data-anchor) of the run panel: Undo This Run reports there (W7). */
export const PANEL_CARD = "panel";

/** What a run of this tab leaves in memory until the check after it has been read. */
interface Ended {
  kind: ResultView["kind"];
  /** The time of this tab's check when the run ended: only a different (newer) one counts what was written. */
  previous: string | null;
  ok: boolean;
  stopped: boolean;
  line: string;
  log: string | null;
  /** The time of the engine check on hand when the run ended: only a newer one updates the causes. */
  enginesAt?: string | null;
  /** The tool's refused model loads; the result card words them. */
  refusals?: Refusal[];
  /** The run's worded cause (never set beside refusals, which the card words itself). */
  cause?: CauseText;
  /** The languages of the run and how many texts waited in them before it. */
  locales: string[];
  before: number;
  /** Set once, from the first check made after the run; the cause is added on each draw, not kept here. */
  view?: ResultView;
  /** When the run ended: only an engine check begun after this can say Ollama is back. */
  endedAt?: string;
}

/** What a confirm bar of this tab carries (kept in the extension, never sent). */
type ConfirmData =
  /** Save Them Now or Set Aside and Start Fresh on the holding card (translateHolding.ts). */
  | HoldingData
  /**
   * `only`: W9's Translate Only {language} of a table row, one language and no preview ticks (onlyQuestion).
   * `atClick`: the one-click Translate button's token (translateStart), which names no run: the languages, count and
   * ticked texts are read at the click. A question's data names the run the person read and answered, so it has none.
   */
  | { kind: "translate"; locales: string[]; total: number; narrow: RunNarrow; only?: true; atClick?: true }
  /** Create Regional English / Varieties' one click, with the languages ticked when its token was issued. */
  | { kind: "regional"; ticked: string[] }
  /**
   * Update Flutter Text List's one click, with the folder and file it writes with, so a token issued for
   * another choice of folder never writes with the new one.
   */
  | { kind: "manifest"; folder: string | null; template: string | null }
  /** WS27: a regional fix that writes texts (Remake with Rules, Replace With Rules, Adapt, Translate Again). */
  | VarietyRunData
  /** The approval button's one click: allow (true) or take back (false) changes to the named project. */
  | { kind: "approve"; name: string; allow: boolean }
  /** The list card's Undo button (screens/undo.ts). */
  | UndoData
  /** W3: Use {model}, Use {model} Instead and Download {model} of the blocked steps, each one click. */
  | ModelFixData;

/** The data of a check: this run's, else the last good one kept beside a failure. */
function dataOf<T>(result: CheckResult<T> | null): T | null {
  return result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null;
}

/** The unticked languages (everything is ticked until the user says otherwise). */
function unticked(ctx: TabContext): Set<string> {
  const held = ctx.memory.unticked as Set<string> | undefined;
  const set = held || new Set<string>();
  ctx.memory.unticked = set;
  return set;
}

/**
 * What narrows one translation run (run --key); empty means the whole plan. The batch size and the model for
 * one run left this tab (UI plan 4.8): a run always uses the one model setting of Setup > Engine.
 */
export interface RunNarrow {
  /** Text IDs ticked in the preview (matched in every language of the run). */
  keys: string[];
}

/** The ticked preview texts, kept by ID (a set, so one tick is one text). */
function pickedKeys(ctx: TabContext): Set<string> {
  const held = ctx.memory.pickedKeys as Set<string> | undefined;
  const set = held || new Set<string>();
  ctx.memory.pickedKeys = set;
  return set;
}

/** Installed models the run card may offer, from the engine status (a model not downloaded is offered on Engines). */
function installedModels(ctx: TabContext): ModelView[] {
  const engines = dataOf(ctx.check<EnginesStatus>("engines"));
  return (engines?.models || []).filter((m) => m.installed).map((m) => modelView(engines, m.tag));
}

/** The narrowing as it stands: the preview's ticked text IDs, sorted so two reads compare equal. */
export function runNarrow(ctx: TabContext): RunNarrow {
  return { keys: [...pickedKeys(ctx)].sort() };
}

/** The command line of one translation run, with the narrowing as its own flags. */
export function runArgs(project: string, locales: readonly string[], narrow: RunNarrow): string[] {
  return ["run", project, ...locales.flatMap((l) => ["--locale", l]),
    // "=" keeps a text ID that starts with "-" from reading as an option.
    ...narrow.keys.map((k) => `--key=${k}`)];
}

/**
 * Why Translate {language} of a regional note cannot ask now, or null when it can. Judged on that language
 * alone, as the narrowed run would be, without narrowing anything.
 */
function translateRefusal(ctx: TabContext, locale: string): { name: string; item: ChecklistItem | null } | null {
  const row = languageRows(ctx).find((r) => r.locale === locale);
  const name = row?.name || languageNames(ctx).get(locale) || locale;
  if (!row || !row.total) {
    return { name, item: null };
  }
  const items = engineReadiness(ctx, [{ ...row, ticked: true }]).items;
  return items.length ? { name, item: items[0] } : null;
}

/**
 * The refusal the regional card shows, worked out again on every draw so it goes once the engine is ready.
 * A stopped engine gets Start Ollama in this card; the screen draws the other lines' buttons.
 */
function varietyRefusal(ctx: TabContext): TranslateState["varietyRefusal"] {
  const locale = ctx.memory.varietyRefused;
  const refusal = typeof locale === "string" ? translateRefusal(ctx, locale) : null;
  if (!refusal) {
    delete ctx.memory.varietyRefused;
    return null;
  }
  const fix = refusal.item?.id === "not_running"
    ? screenFix({ label: ctx.t("Start Ollama"), op: START_OLLAMA_OP }, ctx, VARIETY_ANCHOR) : undefined;
  return { ...refusal, ...(fix ? { fix } : {}) };
}

/** Language names by tag, from the project check; a tag with no name shows as itself. */
function languageNames(ctx: TabContext): Map<string, string> {
  const project = dataOf(ctx.check<ProjectCheck>("project"));
  return new Map((project?.languages || []).map((l) => [l.locale, l.name]));
}

/** The language rows: every language of the project, with what a run would translate in it. */
export function languageRows(ctx: TabContext): LanguageRow[] {
  const facts = dataOf(ctx.check<TranslateFacts>("flutter"));
  // Without a plan there are no honest counts, so no rows (the failure card says why).
  if (!facts?.languages) {
    return [];
  }
  const names = languageNames(ctx);
  const plans = new Map(facts.languages.map((p) => [p.locale, p]));
  // Regional English is made by spelling rules, not by a model, so it has its own card. WS27: so are the
  // region versions of other languages made from their base (pt-PT from pt); script varieties (zh-TW) stay,
  // since the engines translate them.
  const rules = new Set([...(facts.regional?.locales || []), ...varietyTags(facts).region]);
  const locales = [...new Set([...names.keys(), ...plans.keys()])].filter((l) => !rules.has(l));
  const off = unticked(ctx);
  // A language handed over by another tab (focus below) was asked for before the rows existed or while
  // they were stale; now that the rows are known, tick only it. Cleared so a later manual tick is kept.
  const only = ctx.memory.focusOnly;
  if (typeof only === "string") {
    if (locales.includes(only)) {
      locales.forEach((l) => (l === only ? off.delete(l) : off.add(l)));
    }
    delete ctx.memory.focusOnly;
  }
  return locales.map((locale) => {
    const plan: LanguagePlan | undefined = plans.get(locale);
    const missing = plan?.missing || 0;
    const changed = plan?.changed || 0;
    const broken = plan?.broken || 0;
    const total = missing + changed + broken;
    return { locale, name: names.get(locale) || locale, missing, changed, broken, total,
      // A language with nothing to translate cannot be ticked.
      ticked: total > 0 && !off.has(locale), model: plan?.model || null };
  }).sort((a, b) => a.name.localeCompare(b.name));
}

/** One model of the engine status as the screen states it. */
function modelView(engines: EnginesStatus | null, tag: string): ModelView {
  const found = engines?.models.find((m) => m.tag.toLowerCase() === tag.toLowerCase()) as
    (EnginesStatus["models"][number] & { version?: string; installed_build?: string | null; installed_date?: string | null }) | undefined;
  return {
    tag, name: found?.version || found?.name || tag, size_gb: found?.size_gb ?? null, installed: !!found?.installed,
    // Build and date are shown when the engine status carries them.
    build: found?.installed_build || null, date: found?.installed_date || null,
  };
}

/** Whether the engine can run what is planned, as a checklist of what is missing. */
export function engineReadiness(ctx: TabContext, rows: LanguageRow[]): TranslateState["engine"] {
  const result = ctx.check<EnginesStatus>("engines");
  const engines = dataOf(result);
  const items: ChecklistItem[] = [];
  // The models a run of the ticked languages would use; with none ticked, those of every language.
  const wanted = rows.filter((r) => r.ticked).length ? rows.filter((r) => r.ticked) : rows.filter((r) => r.total > 0);
  const tags = [...new Set(wanted.map((r) => r.model).filter((m): m is string => !!m))];
  // With nothing planned the default model is still named, so the reader knows what would be used.
  if (!tags.length && engines?.default?.model) {
    tags.push(engines.default.model);
  }
  const models = tags.map((tag) => modelView(engines, tag));
  // A language with texts waiting but no model (run-dry.v1 no_model): the run would refuse it.
  const unchosen = wanted.some((r) => r.total > 0 && !r.model);
  if (!engines) {
    items.push(result && !result.ok ? { id: "unreadable", level: "problem" } : { id: "checking", level: "checking" });
  } else {
    if (!engines.ollama.installed) {
      items.push({ id: "not_installed", level: "problem" });
    } else if (!engines.ollama.running) {
      items.push({ id: "not_running", level: "problem" });
    }
    // Fix: a fresh setup has no model chosen; the tab now asks for one (with a button to Engines)
    // instead of saying the texts could not be counted. Choosing does not need the engine installed,
    // so the line shows whatever the engine's state is.
    if (!tags.length || unchosen) {
      items.push({ id: "no_model", level: "problem" });
    }
  }
  // Model lines are only meaningful once the engine is there to hold the models.
  if (engines?.ollama.installed) {
    for (const model of models) {
      const listed = engines.models.find((m) => m.tag.toLowerCase() === model.tag.toLowerCase());
      if (listed?.fits === false) {
        items.push({ id: "model_too_big", level: "problem", model: model.name });
      } else if (!model.installed) {
        items.push({ id: "model_missing", level: "problem", model: model.name });
      }
    }
  }
  const replaced = engines?.default.state === "old" ? engines.default.replaced_by : null;
  // Fix: a better model is an optional offer, yet it turned the ready engine's fold yellow; it stays neutral.
  const level: StatusLevel = !items.length ? "ok"
    : items.some((i) => i.level === "problem") ? "problem" : "checking";
  return { level, models, items, better: replaced ? modelView(engines, replaced) : null };
}

/**
 * The model line: the default model of the one setting, and each language of this project whose own model
 * differs from it (the per-language exceptions, B3 and B4). Null until the engine check has answered, so the
 * line never names a guess.
 */
function modelLineOf(ctx: TabContext, rows: LanguageRow[]): ModelLine | null {
  const engines = dataOf(ctx.check<EnginesStatus>("engines"));
  if (!engines) {
    return null;
  }
  const main = engines.default?.model || null;
  // Only languages with a model of their own that is not the default are named; the rest use the default.
  const others = rows.filter((r) => r.model && (!main || r.model.toLowerCase() !== main.toLowerCase()))
    .map((r) => ({ language: r.name, model: modelView(engines, r.model!).name }));
  return { main: main ? modelView(engines, main).name : null, others };
}

/**
 * Translation files Git reports changed, by the project's own file patterns (the same split Translate >
 * Finish lists). 0 when Git or the project settings are not read yet, or the folder is not a repository.
 */
function changedFiles(ctx: TabContext): number {
  const git = dataOf(ctx.check<GitData>("git"));
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  // Without a repository or the patterns no file can be called a translation file.
  if (!git || git.state !== "ok" || !config) {
    return 0;
  }
  return classify(git.entries, translationPatterns(config)).translation.length;
}

/**
 * Whether background runs include this project (registry E1), for the read-only line (item 35). Null until the
 * settings check answered, or for a project the registry does not list: nothing to say or change here then.
 */
function backgroundRuns(ctx: TabContext): boolean | null {
  // Asked only once the settings view is in: the registry name lookup reads the project check, which may lack
  // its project block before the first full check.
  if (!dataOf(ctx.check("settings"))) {
    return null;
  }
  const entry = projectEntry(ctx);
  return entry ? entry.active === true : null;
}

/** The ticked languages and how many texts they hold. */
function selection(rows: LanguageRow[]): { locales: string[]; texts: number } {
  const picked = rows.filter((r) => r.ticked);
  return { locales: picked.map((r) => r.locale).sort(), texts: picked.reduce((n, r) => n + r.total, 0) };
}

/** What is left of the project, as the Status screen says it, beside what the next run would do. */
function leftOf(ctx: TabContext, rows: LanguageRow[]): TranslateState["left"] {
  const count = coverageOf(dataOf(ctx.check<ProjectCheck>("project")));
  return count ? { left: count.left, next: count.next ?? null, changed: rows.reduce((n, r) => n + r.changed, 0) } : null;
}

/** The first texts a run would send, with their English where the project check has it. */
function previewRows(ctx: TabContext, rows: LanguageRow[]): TranslateState["preview"] {
  const open = !!ctx.memory.preview;
  const facts = dataOf(ctx.check<TranslateFacts>("flutter"));
  const picked = new Set(rows.filter((r) => r.ticked).map((r) => r.locale));
  const names = new Map(rows.map((r) => [r.locale, r.name]));
  const texts = rows.reduce((n, r) => n + (r.ticked ? r.total : 0), 0);
  // A closed preview sends no texts to the screen.
  if (!open || !facts?.languages) {
    return { open: false, rows: [], more: 0 };
  }
  const project = dataOf(ctx.check<ProjectCheck>("project"));
  const english = new Map((project?.problems || []).map((p) => [`${p.resource}\u001f${p.key}\u001f${p.locale}`, p.english]));
  const shown: PlannedText[] = facts.languages.filter((p) => picked.has(p.locale))
    .flatMap((p) => p.preview).slice(0, PREVIEW_SHOWN);
  return {
    open: true,
    rows: shown.map((s) => ({ language: names.get(s.locale) || s.locale, text: s.key, key: s.key,
      picked: pickedKeys(ctx).has(s.key),
      english: english.get(`${s.resource}\u001f${s.key}\u001f${s.locale}`) || "" })),
    more: Math.max(0, texts - shown.length),
  };
}

/**
 * The refused loads as the card shows them. Why: the card used to say only "The run did not
 * finish", and the tool's reason (raw byte counts) was left in the log.
 */
function causeViews(ctx: TabContext, refusals: readonly Refusal[]): CauseView[] {
  const installed = installedModels(ctx);
  return refusals.map((r) => {
    const own = installed.find((m) => m.tag === r.model)?.size_gb ?? null;
    const sized = r.code === "vram" && r.needBytes !== undefined && r.freeBytes !== undefined;
    return {
      code: r.code, model: r.model,
      need: sized ? (r.needBytes! / 1024 ** 3).toFixed(2) : null,
      free: sized ? (r.freeBytes! / 1024 ** 3).toFixed(2) : null,
      // Rounded up, so freeing the stated amount is always enough.
      short: sized ? Math.ceil((r.needBytes! - r.freeBytes!) / 1024 ** 2) : null,
      smaller: own !== null && installed.some((m) => m.size_gb !== null && m.size_gb < own),
      ...(r.apps ? { apps: r.apps.map((a) => ({ name: a.name, mb: Math.round(a.bytes / 1024 ** 2) })),
        appsEnough: r.appsEnough } : {}),
      ...(r.measuredDropped ? { measuredDropped: true } : {}),
    };
  });
}

/**
 * The graphics memory warning of the engine card: the models the next run would load that cannot load
 * right now. It never blocks the button (the check at model load is the gate). Only a current, successful
 * check speaks, since free memory changes by the minute.
 */
function memoryWarnings(ctx: TabContext, engine: TranslateState["engine"], waiting: number,
  result: ResultView | null): CauseView[] {
  const check = ctx.check<EnginesStatus>("engines");
  // A checklist problem comes first (one signal per status); during a run the model itself holds the memory.
  if (!check?.ok || !check.data || engine.items.length || ctx.memory.running || !waiting) {
    return [];
  }
  // The run uses the one model setting (UI plan 4.8), so the models of the engine card are the ones it loads.
  const tags = engine.models.map((m) => m.tag);
  // A result card that already names this cause says it with its fix: not twice on one screen.
  const said = new Set((result?.causes || []).filter((c) => c.code === "vram" || c.code === "vram_unknown").map((c) => c.model));
  const rows = (check.data.memory || []).filter((m) => tags.includes(m.tag) && !said.has(m.tag));
  return causeViews(ctx, rows.map(memoryRefusal));
}

/** A memory row of the engine check in the shape of a refusal, so both are worded by one function. */
function memoryRefusal(m: NonNullable<EnginesStatus["memory"]>[number]): Refusal {
  return { code: m.code, model: m.tag, needBytes: m.need_bytes, freeBytes: m.free_bytes, ...appsPart(m) };
}

/**
 * The result card's memory causes brought up to date by any engine check made after the run, so
 * Check Again re-reads the shortfall and the apps; a model that fits now says so.
 */
function currentResult(ctx: TabContext, result: ResultView | null): ResultView | null {
  const ended = ctx.memory.ended as Ended | undefined;
  const check = ctx.check<EnginesStatus>("engines");
  const memory = check?.ok ? check.data?.memory : undefined;
  if (!result?.causes?.length || !ended || !memory || check!.at === ended.enginesAt) {
    return result;
  }
  const causes = result.causes.map((c) => {
    if (c.code !== "vram") {
      return c;
    }
    const row = memory.find((m) => m.tag === c.model);
    // No row means a load would not be refused now.
    return row ? causeViews(ctx, [memoryRefusal(row)])[0] : { ...c, fits: true };
  });
  return { ...result, causes };
}

/** The engine card: the checklist, plus the memory warning when the checklist is clear. */
function engineView(ctx: TabContext, rows: LanguageRow[], result: ResultView | null): TranslateState["engine"] {
  const engine = engineReadiness(ctx, rows);
  const memory = memoryWarnings(ctx, engine, selection(rows).texts, result);
  // Fix (owner bug report): "The engine is not running" offered only Open Engine, so starting Ollama meant
  // leaving the tab. Its Start Ollama now acts in this card (anchor ENGINE_ANCHOR shows the start's progress).
  const start = engine.items.some((i) => i.id === "not_running")
    ? screenFix({ label: ctx.t("Start Ollama"), op: START_OLLAMA_OP }, ctx, ENGINE_ANCHOR) : undefined;
  const withStart = start ? { ...engine, start } : engine;
  return memory.length ? { ...withStart, level: "attention", memory } : withStart;
}

/** "6.6 GB" for a model's size in GB, or undefined when the engine check does not know it. */
function sizeText(gb: number | null | undefined): string | undefined {
  return gb ? `${gb.toFixed(1)} GB` : undefined;
}

/**
 * The model the "No model is chosen" step offers to use: the tool's own default when it fits this graphics
 * card, else the largest model that fits (the best quality this PC can run). Null when none is known to fit:
 * the step then opens Setup > Engine instead of guessing.
 */
function modelToUse(engines: EnginesStatus): EnginesStatus["models"][number] | null {
  const fitting = engines.models.filter((m) => m.fits);
  const own = engines.default?.model ? fitting.find((m) => m.tag.toLowerCase() === engines.default.model.toLowerCase()) : undefined;
  return own || [...fitting].sort((a, b) => (b.size_gb || 0) - (a.size_gb || 0))[0] || null;
}

/**
 * A smaller model that fits this graphics card, for "{model} needs more graphics card memory" (Use {model}
 * Instead). The largest one that fits, so the swap gives up as little quality as it can; null when none fits.
 */
function smallerModel(engines: EnginesStatus, tag: string): EnginesStatus["models"][number] | null {
  const big = engines.models.find((m) => m.tag.toLowerCase() === tag.toLowerCase());
  const fitting = engines.models.filter((m) => m.fits && m.tag.toLowerCase() !== tag.toLowerCase()
    // Without the big model's size any fitting model is smaller in the sense that matters: it loads.
    && (!big?.size_gb || !m.size_gb || m.size_gb < big.size_gb));
  return [...fitting].sort((a, b) => (b.size_gb || 0) - (a.size_gb || 0))[0] || null;
}

/** A one-click model fix's token and busy mark, or undefined when this host issues no tokens (tests, older hosts). */
function modelToken(ctx: TabContext, key: string, data: ModelFixData): Pick<StepFix, "token" | "busy"> | undefined {
  if (!ctx.oneClick) {
    return undefined;
  }
  const busy = ctx.oneClickStatus ? ctx.oneClickStatus(key).busy : false;
  return { token: ctx.oneClick(key, data), ...(busy ? { busy: true as const } : {}) };
}

/**
 * The numbered steps before the first run (W3, UX redesign 7.2). Fix (UX redesign B4): the engine checklist
 * was the last fold of the tab and the button at the top said only "Finish the engine checklist first.", so
 * the fix was out of view. The steps now stand where the button is, with the language and approval steps
 * beside the engine's, and the first unmet step carries the one blue fix, which runs in place.
 *
 * Empty when nothing blocks (the Translate button is shown), when nothing can run at all (translation off, a
 * read-only project: no warning without a fix), and when nothing waits to be translated.
 */
function blockSteps(ctx: TabContext, rows: LanguageRow[], engine: TranslateState["engine"], sw: ApprovalSwitch | null): BlockStep[] {
  const approval = approvalState(ctx);
  // Nothing can start a run here, so a step list would be warnings without a fix (UI style guide 7.11).
  if (!ctx.translation || approval === "read_only") {
    return [];
  }
  // Nothing waits: the "Nothing to translate" state has no steps. Only a count that worked can say so (the same test
  // translatePick uses). Fix (finish review): the test was "not failed", so while the first count still ran (no check
  // yet) a stopped Ollama turned Translate off with "Finish the engine checklist first." and no step or fix anywhere
  // (UI style guide 7.11). A count that runs, failed or never ran now lists the steps, as a failed one already did.
  if (countKnown(ctx) && !rows.some((r) => r.total > 0)) {
    return [];
  }
  const engines = dataOf(ctx.check<EnginesStatus>("engines"));
  // `met` false is unmet, null still being checked; `needs` names the step whose fix must come first.
  const drafts: { step: Omit<BlockStep, "state" | "waitsFor">; met: boolean | null; needs?: BlockStep["id"] }[] = [];
  const has = (id: ChecklistItem["id"]) => engine.items.find((i) => i.id === id);
  if (has("checking")) {
    drafts.push({ step: { id: "engine_checked" }, met: null });
  } else if (has("unreadable")) {
    drafts.push({ step: { id: "engine_checked", fix: { act: "recheck" } }, met: false });
  }
  if (engines) {
    // Installing Ollama downloads and installs a program: it stays on Setup > Engine, which asks first.
    drafts.push({ step: { id: "ollama_installed", ...(has("not_installed") ? { fix: { act: "engine" as const } } : {}) }, met: !has("not_installed") });
    // A start this PC cannot run (no start command) opens Setup > Engine, whose card says how to start it by hand.
    if (engines.ollama.installed) {
      const start = engine.start;
      drafts.push({ step: { id: "ollama_running", ...(has("not_running")
        ? { fix: start?.token ? { act: "start" as const, token: start.token, ...(start.note ? { note: start.note } : {}) } : { act: "engine" as const } }
        : {}) }, met: !has("not_running"), needs: "ollama_installed" });
    }
    if (has("no_model")) {
      // Use {model} acts in place; Other Models... opens the full list on Setup > Engine (UX redesign 7.2).
      const pick = modelToUse(engines);
      const token = pick ? modelToken(ctx, USE_MODEL_KEY, { kind: "useModel", tag: pick.tag, from: "model_chosen" }) : undefined;
      drafts.push({ step: pick && token
        ? { id: "model_chosen", model: pick.name, fix: { act: "use", model: pick.name, ...token }, more: { act: "others" } }
        : { id: "model_chosen", fix: { act: "choose" } }, met: false });
    }
    // Model lines only once Ollama is there to hold the models, as the checklist does.
    if (engines.ollama.installed) {
      for (const model of engine.models) {
        const tooBig = engine.items.some((i) => i.id === "model_too_big" && i.model === model.name);
        if (tooBig) {
          const smaller = smallerModel(engines, model.tag);
          const token = smaller ? modelToken(ctx, `${SMALLER_MODEL_KEY}${model.tag}`, { kind: "useModel", tag: smaller.tag, from: "model_fits" }) : undefined;
          drafts.push({ step: { id: "model_fits", model: model.name,
            fix: smaller && token ? { act: "smaller", model: smaller.name, ...token } : { act: "choose" } }, met: false });
          continue;
        }
        const missing = engine.items.some((i) => i.id === "model_missing" && i.model === model.name);
        const size = sizeText(model.size_gb);
        // A download needs the Ollama server, so it waits for the running step.
        const token = missing ? modelToken(ctx, `${DOWNLOAD_MODEL_KEY}${model.tag}`, { kind: "downloadModel", tag: model.tag, from: "model_downloaded" }) : undefined;
        drafts.push({ step: { id: "model_downloaded", model: model.name, ...(missing
          ? { fix: token ? { act: "download" as const, model: model.name, ...(size ? { size } : {}), ...token } : { act: "engine" as const } } : {}) },
          met: !missing, needs: "ollama_running" });
      }
    }
  }
  // The languages are chosen on Setup > Languages; a project with none to translate into is the whole-tab card.
  if (rows.length) {
    drafts.push({ step: { id: "languages", count: rows.length, fix: { act: "languages" } }, met: true });
  }
  // Allow Changes is a step like the others: blue only when it is the first unmet one (owner brief for W3).
  const project = ctx.project?.name || "";
  if (approval === "needed") {
    drafts.push({ step: { id: "approval", project, fix: { act: "allow", ...(sw && !sw.allowed ? { token: sw.token, ...(sw.busy ? { busy: true as const } : {}) } : {}) } },
      met: false });
  } else if (sw?.allowed) {
    drafts.push({ step: { id: "approval", project }, met: true });
  }
  // Nothing unmet (all met, or only a check still under way): the Translate button stands, no list.
  // Fix (finish review): an unreadable engine check is information, not a block (owner ruling; engineBlocks), yet as
  // the only unmet step it hid the Translate button while the sidebar's play icon still started a run. Alone it no
  // longer makes a list; beside a real block it stays in the list with its Check Again fix.
  if (!drafts.some((d) => d.met === false && d.step.id !== "engine_checked")) {
    return [];
  }
  const error = ctx.memory.stepError as { id: BlockStep["id"]; line: string } | undefined;
  let first = true;
  return drafts.map((d, i) => {
    let state: BlockStep["state"] = d.met === null ? "checking" : d.met ? "done" : "waiting";
    // Only the first unmet step carries the blue fix (UX redesign 5, style guide 7.11 amended).
    if (state === "waiting" && first) {
      state = "blocked";
      first = false;
    }
    const need = d.needs ? drafts.findIndex((x) => x.step.id === d.needs && x.met === false) : -1;
    const waits = state === "waiting" && need >= 0 && need < i ? { waitsFor: need + 1 } : {};
    return { ...d.step, state, ...waits, ...(error && error.id === d.step.id && state !== "done" ? { error: error.line } : {}) };
  });
}

/**
 * Use {model} or Download {model} of a blocked step, after its one click (W3). The same commands the Engine tab
 * runs (engines make-default, engines pull); the click is the go-ahead for the download (owner decision D6),
 * handed on only to that child by the run service. The tag is checked against the newest engine check, so a
 * token issued before the models changed does not act on a model the screen no longer offers.
 */
async function modelFix(ctx: TabContext, data: ModelFixData): Promise<void> {
  const engines = dataOf(ctx.check<EnginesStatus>("engines"));
  const model = engines?.models.find((m) => m.tag.toLowerCase() === data.tag.toLowerCase());
  // A model gone from the list, a use of one that no longer fits, or a download of one already here: the
  // redraw shows the steps as they are now, which is the click's visible outcome.
  if (!model || (data.kind === "useModel" && !model.fits) || (data.kind === "downloadModel" && model.installed)) {
    ctx.refresh();
    return;
  }
  // The step the click came from, so a refusal line stands under the button that was clicked.
  const id = data.from;
  // An old refusal line must not read as the answer to this click.
  delete ctx.memory.stepError;
  ctx.refresh();
  const outcome = data.kind === "downloadModel"
    ? await ctx.run({ label: ctx.t("Downloading {version}", { version: model.name }), script: "translate",
      // Activity plan Step 7: the model a waiting translation needs is downloaded first, ahead of it in the line.
      args: ["engines", "pull", model.tag, "--format", "jsonl"], ownerGo: true, repeat: "never", log: "always", queueFirst: true })
    // Only the default setting is written: no model is loaded or downloaded, so no go-ahead is handed on.
    : await ctx.run({ label: ctx.t("Making {version} the default", { version: model.name }), script: "translate",
      args: ["engines", "make-default", model.tag, "--format", "json"], log: "always" });
  // A start refused before it ran shows no run bar, so its sentence goes on the step that was clicked.
  if (outcome.reason === "busy" || outcome.reason === "no_tool" || outcome.reason === "disabled") {
    ctx.memory.stepError = { id, line: outcome.summary };
  }
  // The steps tick themselves off from the next engine check; a new default also changes the count's models.
  ctx.requestCheck("engines", `translate step ${data.kind}`);
  if (data.kind === "useModel") {
    ctx.requestCheck("flutter", "translate step useModel");
  }
  ctx.refresh();
}

/**
 * The result card's cause. Once Ollama answers after a run it blocked, the card says so and offers Run
 * Again in place of Start Ollama. Worded on every draw from the checks alone: nothing waits for the count
 * of what the run wrote, and if Ollama stops again the card offers Start Ollama again.
 */
function resultCause(ctx: TabContext, ended: Ended, cause: CauseText): CauseCard {
  if (cause.code === "ollama_not_running" && ollamaUpSince(ctx.check("engines"), ended.endedAt)) {
    const again = ctx.runAgain?.();
    return { line: ctx.t("Ollama is running now."), fix: ctx.t("Run it again."), ...(again ? { action: again } : {}) };
  }
  return outcomeCard(ctx, cause);
}

/** The result card of the last run of this tab; counted from the first check made after it. */
function resultView(ctx: TabContext, rows: LanguageRow[]): ResultView | null {
  const ended = ctx.memory.ended as Ended | undefined;
  if (!ended) {
    return null;
  }
  // Fix (review): the cached view held the cause's one-click token, which is used once, so after one click
  // the card's Start Ollama was dead. The cause is worded again on every draw; only the counts are cached.
  const withCause = (view: ResultView): ResultView => (ended.cause ? { ...view, cause: resultCause(ctx, ended, ended.cause) } : view);
  if (ended.view) {
    return withCause(ended.view);
  }
  const base = { kind: ended.kind, written: 0, left: 0, line: ended.line, log: ended.log, logRef: ended.log ? ctx.ref(ended.log) : null,
    causes: causeViews(ctx, ended.refusals || []) };
  const check = ctx.check<TranslateFacts>("flutter");
  // The check on hand when the run ended says nothing about what the run wrote.
  if (!check || check.at === ended.previous) {
    return withCause({ ...base, phase: "counting", level: "checking" });
  }
  const phase: ResultView["phase"] = ended.stopped ? "stopped" : ended.ok ? "finished" : "failed";
  let view: ResultView;
  if (!check.ok || !check.data?.languages) {
    // Fix: a stopped or failed run read "Nothing ran." or "0 texts written" here, and the view was frozen, so
    // Count Again could never replace it. It is marked uncounted and not kept: the next good check counts.
    return withCause({ ...base, phase: ended.ok ? "unknown" : phase, level: ended.ok ? "attention" : "problem",
      ...(ended.ok ? {} : { uncounted: true as const }) });
  } else {
    const inRun = new Set(ended.locales);
    // A run without --locale (started without a count) ran every language, so every row is in it.
    const every = ended.kind === "translate" && !ended.locales.length;
    const left = ended.kind === "translate" ? rows.filter((r) => every || inRun.has(r.locale)).reduce((n, r) => n + r.total, 0) : 0;
    const level: StatusLevel = phase === "failed" ? "problem" : phase === "stopped" || left > 0 ? "attention" : "ok";
    // Without a count before the run (before 0) nothing honest can be said about what it wrote: the card is "blind".
    const blind = ended.kind === "translate" && !ended.before;
    view = { ...base, phase, left, written: blind ? 0 : Math.max(0, ended.before - left), level, ...(blind ? { blind: true as const } : {}) };
  }
  // Frozen here: later edits to the project must not change what this run reports.
  ended.view = view;
  return withCause(view);
}

/** The text list differences as the screen names them. */
function differences(ctx: TabContext, raw: string[]): NonNullable<TranslateState["manifest"]>["differences"] {
  const names = languageNames(ctx);
  return raw.map((d) => {
    if (d === "manifest") {
      return { id: "list" as const, name: "" };
    }
    if (d === "templateKeys") {
      return { id: "texts" as const, name: "" };
    }
    if (d === "schemaVersion") {
      return { id: "format" as const, name: "" };
    }
    return { id: "language" as const, name: names.get(d) || d };
  });
}

/** Why the tab cannot work at all, or null. */
function unavailableReason(ctx: TabContext): TranslateState["unavailable"] {
  const prereq = dataOf(ctx.check<{ state: string }>("prereq"));
  if (prereq && prereq.state !== "ok") {
    return prereq.state as TranslateState["unavailable"];
  }
  if (!ctx.project) {
    return "no_folder";
  }
  const project = dataOf(ctx.check<ProjectCheck>("project"));
  return project && (project.state === "no_files" || project.state === "only_english") ? project.state : null;
}

/** A failed part's log and cause as the screen gets them. */
function logView(ctx: TabContext, log: string | undefined, why: Cause | undefined, anchor: string): LogView {
  // Each failed part has its own slot, so a Start Ollama in one part reports in that part.
  const cause = causeCard(ctx, why, anchor);
  return { log: log || null, logRef: log ? ctx.ref(log) : null, ...(cause ? { cause } : {}) };
}

/** The regional languages the user unticked, limited to the ones that still exist. */
function regionalOff(ctx: TabContext, locales: readonly string[]): string[] {
  const held = ctx.memory.regionalOff as Set<string> | undefined;
  return locales.filter((l) => held?.has(l));
}

/**
 * Every regional language the Create Regional card can write: regional English, then (WS27) the region
 * versions of other languages and the script varieties with post-edits waiting.
 */
function regionalLocales(facts: TranslateFacts | null): string[] {
  const tags = varietyTags(facts);
  return [...new Set([...(facts?.regional?.locales || []), ...tags.region, ...tags.script])];
}

/** Texts the Create Regional card would write: regional English and (WS27) the regional versions. */
function regionalWrites(facts: TranslateFacts | null): number {
  return (facts?.regional?.writes || 0) + varietyWrites(facts);
}

/** Files the Create Regional card would create: regional English and the regional versions. */
function regionalCreates(facts: TranslateFacts | null): string[] {
  return [...new Set([...(facts?.regional?.create || []), ...(facts?.regional?.varieties?.create || [])])];
}

/** The regional languages a click on Create Regional writes: every one that is still ticked. */
function regionalTicked(ctx: TabContext): string[] {
  const locales = regionalLocales(dataOf(ctx.check<TranslateFacts>("flutter")));
  const off = new Set(regionalOff(ctx, locales));
  return locales.filter((l) => !off.has(l));
}

/**
 * The handed-over language as the screen shows it. Dropped when the project no longer has that
 * language, so the note never names a row that is not there.
 */
function focusView(ctx: TabContext, rows: LanguageRow[]): TranslateState["focus"] {
  const held = ctx.memory.focus as { locale: string; seq: number } | undefined;
  const row = held ? rows.find((r) => r.locale === held.locale) : undefined;
  return held && row ? { locale: held.locale, name: row.name, seq: held.seq } : null;
}

/**
 * How many stored translations fail a check added or tightened since they were made: the texts of the review check's
 * newer-check list (`levels preview`), each counted once, as Review counts its "Fails a newer check" group, so the
 * number the home says is the number that group shows after the click.
 */
export function stricterCount(ctx: TabContext): number {
  const data = dataOf(ctx.check<ReviewCheck>("review"));
  // Fix (code review): `stricter` follows Review's Narrow the list (--since/--check), so the home's number changed
  // with a choice made on another tab. While one is on, the check also reads the whole list (stricterWhole).
  const list = data && data.stricterWhole !== undefined ? data.stricterWhole : data?.stricter;
  // Not read yet, or the newer-check list failed (null): nothing is claimed; Review says the list is unreadable.
  if (!Array.isArray(list)) {
    return 0;
  }
  // One text per string and language, whatever the list repeats (Review merges repeats into one row too).
  return new Set(list.map((p) => itemId(p))).size;
}

/** The whole view model. */
export function translateState(ctx: TabContext): TranslateState {
  // Before the state is built, so the regional card's Undo line is in this draw.
  offerRulesUndo(ctx);
  const check = ctx.check<TranslateFacts>("flutter");
  const facts = dataOf(check);
  const rows = languageRows(ctx);
  const picked = selection(rows);
  const unavailable = unavailableReason(ctx);
  // The languages could not be counted: the check failed, or the planning command did.
  const uncounted = !!check && (!check.ok || !!facts?.planError);
  const log = check && !check.ok ? check.error?.log : facts?.planLog;
  // Owner ruling (contacts report): before the first count ends, the home is drawn as soon as the project's languages
  // are known ("counting"), with Translate on, instead of the first-check card that hid every button for minutes.
  const counting = !check && languageTableView(ctx).languages.length > 0;
  const status: TranslateState["status"] = unavailable ? "unavailable" : !check ? (counting ? "counting" : "not_checked")
    : uncounted ? "failed" : "ready";
  const names = languageNames(ctx);
  const sw = approvalSwitch(ctx, (allow, name): ConfirmData => ({ kind: "approve", name, allow }));
  dropOutdatedApprovalDone(ctx, sw);
  const result = currentResult(ctx, resultView(ctx, rows));
  const engine = engineView(ctx, rows, result);
  return {
    status, unavailable, counted: countKnown(ctx),
    // Fix: the command's last line ("no model chosen for de") was drawn on the card; only the log is sent.
    error: uncounted ? logView(ctx, log, check && !check.ok ? check.error?.cause : facts?.planCause, "cause:count") : null,
    checkedAt: check ? (check.ok ? check.at : check.lastGood?.at || null) : null,
    // Set only while the counts shown are older than the failed run. A run that ended but could not plan the texts
    // has no older counts, so it must not claim a last good check.
    lastGoodAt: check && !check.ok ? check.lastGood?.at || null : null,
    translation: ctx.translation,
    approval: approvalState(ctx),
    // A click with an outdated token changed nothing: the line under the button says so (no dead click).
    approvalError: sw?.stale ? (sw.allowed ? "" : approvalStaleFor(ctx, false)) : (ctx.memory.approvalError as string | undefined) || "",
    // An outdated click on a project that is allowed: nothing to fix, so it is plain information, not an error.
    approvalNote: sw?.stale && sw.allowed ? approvalStaleFor(ctx, true) : "",
    approvalLogRef: sw?.stale ? null : (ctx.memory.approvalLogRef as string | undefined) ?? null,
    approvalDone: sw?.stale ? "" : (ctx.memory.approvalDone as string | undefined) || "",
    approvalSwitch: sw,
    engine,
    // W3: the blocked steps share the engine card's lines and the approval switch, so both say one thing.
    steps: blockSteps(ctx, rows, engine, sw),
    readiness: readinessFor(ctx, engine.items),
    languages: rows,
    focus: focusView(ctx, rows),
    total: rows.reduce((n, r) => n + r.total, 0),
    selected: { texts: picked.texts, languages: picked.locales.length },
    left: leftOf(ctx, rows),
    preview: previewRows(ctx, rows),
    tryTexts: tryView(ctx),
    run: { picked: pickedKeys(ctx).size },
    modelLine: modelLineOf(ctx, rows),
    changedFiles: changedFiles(ctx),
    background: backgroundRuns(ctx),
    running: (ctx.memory.running as string[] | undefined) || null,
    result,
    // WS27: the card's ticks, counts and new files include the regional versions of other languages, and it is
    // named Create Regional Varieties once there are any (`otherLanguages`).
    // The varieties block itself is not sent: `varieties` below carries what the screen draws of it.
    regional: facts?.regional ? { locales: regionalLocales(facts), writes: regionalWrites(facts), create: regionalCreates(facts),
      changes: facts.regional.changes, errors: facts.regional.errors + (facts.regional.varieties?.errors || 0),
      names: Object.fromEntries(names), off: regionalOff(ctx, regionalLocales(facts)),
      ...(facts.regional.found?.length ? { found: facts.regional.found } : {}),
      ...(ctx.memory.regionalFoundNote ? { foundNote: ctx.memory.regionalFoundNote as NonNullable<TranslateState["regional"]>["foundNote"] } : {}),
      ...(ctx.memory.regionalFoundBusy ? { foundBusy: true } : {}),
      ...folderRefsOf(ctx, facts.regional.found),
      ...folderPreviewsOf(ctx, facts.regional.previews),
      ...(varietyTags(facts).region.length || varietyTags(facts).script.length ? { otherLanguages: true } : {}) } : null,
    varieties: varietiesView(ctx),
    varietyRefusal: varietyRefusal(ctx),
    regionalError: facts?.regionalError ? logView(ctx, facts.regionalLog, facts.regionalCause, "cause:regional") : null,
    manifest: facts?.manifest ? { stale: facts.manifest.stale, differences: differences(ctx, facts.manifest.differences) } : null,
    manifestError: facts?.manifestError ? { ...logView(ctx, facts.manifestLog, facts.manifestCause, "cause:manifest"),
      ...(facts.manifestMissing ? { missing: facts.manifestMissing } : {}) } : null,
    manifestPlace: { folder: manifestPlace(ctx).folder, template: manifestPlace(ctx).template, canPick: !!ctx.pickFile,
      found: foundManifestPlace(dataOf(ctx.check<ProjectConfig>("projconf"))) },
    manifestUpdate: manifestUpdate(ctx),
    listUndo: undoLine(ctx, LIST_CARD),
    holding: holdingView(ctx),
    holdingError: holdingFailure(ctx),
    translateStart: translateStart(ctx),
    // Without model runs Finish would leave every text waiting here, so this version keeps its own sentence.
    finishAll: ctx.translation === false ? null : ctx.finishOffer?.() ?? null,
    regionalWrite: regionalWrite(ctx),
    regionalUndo: undoLine(ctx, VARIETY_ANCHOR),
    panel: panelView(ctx, names),
    table: homeTable(ctx, rows),
    stricter: stricterCount(ctx),
  };
}

/** The holding check's own failure, so its card says what failed beside its log; null while it passed or never ran. */
function holdingFailure(ctx: TabContext): LogView | null {
  const check = ctx.check("holding");
  return check && !check.ok ? logView(ctx, check.error?.log, check.error?.cause, "cause:holding") : null;
}

/**
 * W7: offer Undo This Run for the newest ended translation run or redo of the Translate screen (whichever tab started
 * it), once per run. The run service names its parts (every backup run of a paused and resumed run); a run that wrote
 * nothing names none and offers nothing. The offer stays until a newer run replaces it or its Undo is done.
 */
function offerRunUndo(ctx: TabContext): void {
  const run = ctx.runState?.();
  // Only an ended pausable run: a running or paused one may still write, and a read wrote nothing to undo.
  if (!run || !run.pausable || run.phase === "running" || run.phase === "paused" || ctx.memory.panelUndoFor === run.id) {
    return;
  }
  const plan = ctx.undoPlan?.(run.id);
  if (!plan) {
    return;
  }
  ctx.memory.panelUndoFor = run.id;
  offerUndo(ctx, PANEL_CARD, { run: run.id, project: plan.project, parts: plan.parts, locales: plan.locales,
    ...(plan.kind === "redo" ? { redo: true as const } : {}),
    text: plan.kind === "redo" ? ctx.t("The texts this redo replaced are kept, so it can be taken back.")
      : ctx.t("The files before this run are kept, so it can be taken back."),
    done: ctx.t("Undone: the translations are back as they were before this run."),
    // The counts and the Review list change with the restored texts.
    recheck: ["flutter", "review"] });
}

/** Offer Undo of the newest rules run the tool started by itself (services/rulesAuto.ts), once per run. */
function offerRulesUndo(ctx: TabContext): void {
  const undo = ctx.project ? readRulesAuto(ctx.kept?.get(rulesAutoKey(ctx.project.folder)))?.undo : undefined;
  if (undo && ctx.memory.rulesUndoFor !== undo.run) {
    ctx.memory.rulesUndoFor = undo.run;
    offerRegionalUndo(ctx, undo.project, undo.run, undo.locales, undo.parts);
  }
}

/** W7: the panel's per-language progress, ended line, Undo This Run and the helper's jobs. */
function panelView(ctx: TabContext, names: Map<string, string>): PanelView {
  offerRunUndo(ctx);
  const newest = ctx.runState?.() ?? null;
  const totals = (ctx.memory.panelTotals as Record<string, number> | null | undefined) ?? null;
  // The ended line is for an ended pausable run only; its working time counts every part and no paused time.
  const ended = newest && newest.pausable && newest.endedAt && newest.phase !== "running" && newest.phase !== "paused"
    ? { at: newest.endedAt, ms: workMs(newest.startedAt, newest.endedAt, newest.priorMs) } : null;
  return { totals, names: Object.fromEntries(names), ended, undo: undoLine(ctx, PANEL_CARD) };
}

/** Working time of an ended run in milliseconds (every part, no paused time), or null when a time cannot be read. */
function workMs(startedAt: string | undefined, endedAt: string, priorMs: number | undefined): number | null {
  const from = startedAt ? Date.parse(startedAt) : NaN;
  const to = Date.parse(endedAt);
  // A run without a readable start has no honest duration: the line then says only when it ended.
  if (Number.isNaN(from) || Number.isNaN(to)) {
    return null;
  }
  return (priorMs || 0) + Math.max(0, to - from);
}

/**
 * The sentence of a helper job that fixed or left out language files (owner rule: a language without issues is never
 * blocked, so the job runs the rest). One sentence per language and cause, each naming the language as the table does
 * (*name*: tag to name) and its fix. Fix (review): one sentence for every skipped language read "on the ar, de row" and
 * asked for Remove Duplicate Texts on languages that only had other read errors. Undefined when there is nothing to say.
 * *fixHere*: the row draws Fix and Translate (the job belongs to the open project); else the sentence says to open it.
 */
export function jobSkipped(ctx: Pick<TabContext, "t">, job: { skipped?: { locale: string; code: string; file?: string }[]; fixed?: unknown },
  name: (locale: string) => string = (locale) => locale, fixHere = true): string | undefined {
  const rows = Array.isArray(job.skipped) ? job.skipped.filter((r) => r && typeof r.locale === "string") : [];
  const parts: string[] = [];
  // Owner decision: duplicates are fixed, not skipped. The fix is said here and, once the job ends, on the row with Undo.
  for (const f of fixedFromRows(job.fixed)) {
    parts.push(fixedLine(ctx.t, f, "this"));
  }
  const seen = new Set<string>();
  const byCode = new Map<string, string[]>();
  for (const r of rows) {
    // A file read against two English sources is listed twice: one entry per language and cause.
    const id = `${r.locale}\u0000${r.code}`;
    if (seen.has(id)) {
      continue;
    }
    seen.add(id);
    const list = byCode.get(r.code) ?? [];
    list.push(name(r.locale));
    byCode.set(r.code, list);
  }
  const fileOf = (code: string): string => rows.find((r) => r.code === code && r.file)?.file || ctx.t("the project");
  const fixWords = fixHere ? ctx.t("Press Fix and Translate.") : ctx.t("Open that project in VS Code, then press Fix and Translate here.");
  for (const [code, languages] of byCode) {
    const language = languages.join(", ");
    if (languages.length === 1) {
      if (code === "duplicate_keys_not_allowed") {
        // A duplicate the helper may not fix: Allow Changes lets the next job fix and translate it.
        parts.push(ctx.t("Skipped {language}: its translation file lists a text more than once, and changes to this project are not allowed. Press Allow Changes on [Setup > Project Settings](tab:projectSettings).", { language }));
      } else if (code === "merge_conflict") {
        // Git conflict markers in the file: Resolve Conflict on the language's row fixes it in place.
        parts.push(ctx.t("Skipped {language}: its translation file still holds git merge-conflict markers. Press Resolve Conflict on the {language} row of the language table.", { language }));
      } else if (code === "locale_not_registered") {
        // A list the tool cannot change: the row's Fix and Translate button settles it (screens/languageLists.ts).
        parts.push(`${ctx.t("{language} is not translated yet, because the tool cannot add it to the language list in {file}.", { language, file: fileOf(code) })} ${fixWords}`);
      } else if (code === "duplicate_keys") {
        // A duplicate still skipped is one whose fix failed: Finish's third step tries it again.
        parts.push(ctx.t("Skipped {language}: its translation file cannot be read. Press Finish on [Status](tab:status).", { language }));
      } else {
        // Any other read error is corrected in the file the row opens.
        parts.push(ctx.t("Skipped {language}: its translation file cannot be read. Correct it from the {language} row of the language table.", { language }));
      }
    } else if (code === "duplicate_keys_not_allowed") {
      parts.push(ctx.t("Skipped {count} languages ({languages}): their translation files list a text more than once, and changes to this project are not allowed. Press Allow Changes on [Setup > Project Settings](tab:projectSettings).", { count: languages.length, languages: language }));
    } else if (code === "merge_conflict") {
      parts.push(ctx.t("Skipped {count} languages ({languages}): their translation files still hold git merge-conflict markers. Press Resolve Conflict on each row of the language table.", { count: languages.length, languages: language }));
    } else if (code === "locale_not_registered") {
      parts.push(`${ctx.t("{count} languages are not translated yet ({languages}), because the tool cannot add them to the language list in {file}.", { count: languages.length, languages: language, file: fileOf(code) })} ${fixWords}`);
    } else if (code === "duplicate_keys") {
      parts.push(ctx.t("Skipped {count} languages ({languages}): their translation files cannot be read. Press Finish on [Status](tab:status).", { count: languages.length, languages: language }));
    } else {
      parts.push(ctx.t("Skipped {count} languages ({languages}): their translation files cannot be read. Correct them from the language table.", { count: languages.length, languages: language }));
    }
  }
  return parts.length ? parts.join(" ") : undefined;
}

/** A count with the language's thousands separators. */
function n(value: number): string {
  return value.toLocaleString("en-US");
}

/**
 * W4 (UX redesign 7.1): the sidebar's view of the Translate button. Ready only when the button would start a run or
 * open its question (translatePick's tests), so the row's play icon never offers a start the tab refuses. W8: the play
 * icon then starts the run on its click (translateStart's token) or, where the button asks, opens the question. Otherwise the first
 * blocked step of blockSteps, which the row names in a few words and the home shows with its fix.
 *
 * Null when nothing can start a run here (translation off, a read-only project): the row then says nothing about
 * steps, since a warning nothing can clear is not shown (UI style guide 7.11).
 */
export function translateGate(ctx: TabContext): TabGate | null {
  const approval = approvalState(ctx);
  if (!ctx.translation || approval === "read_only") {
    return null;
  }
  // The same test as the button, so the play icon is offered exactly when the home's Translate is.
  if (translatePick(ctx)) {
    return { ready: true, step: null };
  }
  const rows = languageRows(ctx);
  // No approval switch is passed: the row needs the step's id only, never its one-click token.
  const first = blockSteps(ctx, rows, engineReadiness(ctx, rows), null).find((s) => s.state === "blocked");
  return { ready: false, step: first?.id ?? null };
}

/**
 * True when the counts come from a count that worked: the newest text count ran and planned every language (W1).
 * False while the first count runs, after a failed one (also when older numbers are kept beside the failure) and
 * before any count. Owner ruling (contacts report): the count is information only, so false never blocks a start; it
 * only means the run works out its own texts and the buttons carry no number.
 */
function countKnown(ctx: TabContext): boolean {
  const check = ctx.check<TranslateFacts>("flutter");
  return !!check?.ok && !check.data?.planError && !!check.data?.languages;
}

/**
 * The engine lines that stop a start: something missing that the run would refuse at once (Ollama not installed or
 * not running, no model chosen, a model not downloaded or too big). Owner ruling (contacts report): an engine check
 * still under way ("checking") or one that could not be read ("unreadable") is information, not a reason to wait; the
 * run checks the engine itself and shows its own refusal with the fix.
 */
function engineBlocks(engine: TranslateState["engine"]): ChecklistItem[] {
  return engine.items.filter((i) => i.id !== "checking" && i.id !== "unreadable");
}

/** The language handed over by another tab (focus), when it is still a language of this project; else null. */
function focusLocale(ctx: TabContext): string | null {
  const held = ctx.memory.focus as { locale?: unknown } | undefined;
  const locale = typeof held?.locale === "string" ? held.locale : null;
  return locale && languageNames(ctx).has(locale) ? locale : null;
}

/**
 * What the next translation run would be, or null when none can start now. One test for the question, the one-click
 * button, the sidebar's play icon and the run itself, so the button is never offered for a run the click would refuse.
 *
 * Owner ruling (contacts report: "it is stupid to instantly block translations"): the text count never blocks. With a
 * count the run takes the counted languages, as before; while the count runs, after it failed, or before it ever ran,
 * the run takes every language (or the handed-over one) and the tool works out its own texts, so `counted` is false and
 * `texts` 0. What still stops a start is listed in engineBlocks and below: translation runs off in this build, a project
 * that may not be written (the tool would refuse every write), and a count that worked and found nothing to translate.
 */
function translatePick(ctx: TabContext): { picked: { locales: string[]; texts: number }; narrow: RunNarrow; counted: boolean } | null {
  if (!ctx.translation || approvalState(ctx) !== "ok_or_unknown") {
    return null;
  }
  const rows = languageRows(ctx);
  // The engine is judged for the models the run would use; without a count, for the default model.
  if (engineBlocks(engineReadiness(ctx, rows)).length) {
    return null;
  }
  if (!countKnown(ctx)) {
    const focus = focusLocale(ctx);
    // No --locale means every language of the project, which is what the tool plans by itself.
    return { picked: { locales: focus ? [focus] : [], texts: 0 }, narrow: { keys: [] }, counted: false };
  }
  const picked = selection(rows);
  // A count that worked and found nothing: a run would plan nothing and write nothing.
  if (!picked.texts) {
    return null;
  }
  return { picked, narrow: runNarrow(ctx), counted: true };
}

/** The one-click key of the Translate button (W8); the sidebar's play icon redeems the same key. */
export const TRANSLATE_KEY = "translate";

/**
 * W8 (UX redesign D1 and D5): the Translate button's one-click token, or null when the button asks first.
 *
 * Why one click is safe here: a translation run keeps a backup of every value it writes (and records each language
 * file it creates), every part names its backup run on its progress lines, and the run panel offers Undo This Run
 * for all of them (W7). The click is still the person's own: the token is issued by the extension for this tab and
 * this run, and is used once (OneClickStore). The question stays where Undo would not cover what the click does:
 * the gear option "Ask before every file change" is on (the owner's way back to asking), or a paused run waits (a
 * new run replaces it, and it can no longer be resumed or undone from the panel).
 */
function translateStart(ctx: TabContext): TranslateState["translateStart"] {
  // A host without one-click tokens (tests, older hosts) keeps the question.
  if (!ctx.oneClick || ctx.option("run.confirmWrites") || ctx.pausedRun?.()) {
    return null;
  }
  const next = translatePick(ctx);
  if (!next) {
    return null;
  }
  // Fix (finish review): the token carried the languages and the count, so a count that finished or ran again between
  // the draw and the click retired it and the click started nothing ("out of date"), a block between the click and the
  // run against the owner ruling. Translate Only already named its language alone (a4844894). The token now names the
  // action only (atClick); startRun reads the languages, count and ticked texts as they are at the click (translatePick).
  const data: ConfirmData = { kind: "translate", locales: [], total: 0, narrow: { keys: [] }, atClick: true };
  const busy = ctx.oneClickStatus ? ctx.oneClickStatus(TRANSLATE_KEY).busy : false;
  // An out-of-date click gets a line under the button (the host's shared sentence), so it is never dead.
  const note = ctx.fixNote?.(TRANSLATE_KEY);
  return { token: ctx.oneClick(TRANSLATE_KEY, data), ...(busy ? { busy: true as const } : {}), ...(note ? { note } : {}) };
}

/** Ask before translating: the click on this bar is the go-ahead for that one run. */
function askTranslate(ctx: TabContext): void {
  const question = translateQuestion(ctx);
  // A stale click still gets a visible redraw (for the approval, the redraw is what shows the Allow Changes line).
  if (!question) {
    // The redraw shows the step that blocks the run with its fix; the log says the click was answered that way.
    ctx.log?.("translate: Translate clicked while no run can start; the blocking step is drawn again");
    ctx.refresh();
    return;
  }
  // Free graphics memory is read again as the question opens, so the warning above it is current.
  ctx.requestCheck("engines", "translate asked");
  ctx.askConfirm({ ...question, direct: directTranslate(ctx) });
}

/**
 * Owner ruling: the Translate click is the go-ahead (a run keeps a backup and offers Undo This Run), so the fallback
 * question, asked only when no one-click token is available, is redeemed at once. It stays a question when the user's
 * own "Ask before every file change" option is on, and when a paused run waits (a new run replaces it, and it can no
 * longer be resumed or undone from the panel).
 */
function directTranslate(ctx: TabContext): boolean {
  return !ctx.option("run.confirmWrites") && !ctx.pausedRun?.();
}

/**
 * The inline question of the next translation run, or null when none can start. W8: also the question a one-click
 * run that Ollama stopped offers again (Run Again asks; it never starts a run by itself).
 */
function translateQuestion(ctx: TabContext): { text: string; action: string; data: ConfirmData } | null {
  const next = translatePick(ctx);
  if (!next) {
    return null;
  }
  const { picked, narrow } = next;
  // Without a count (running, failed or never run) the question names the languages, not a number it does not have;
  // the run works out its own texts.
  if (!next.counted) {
    const focus = picked.locales[0];
    const name = focus ? languageNames(ctx).get(focus) || focus : "";
    const head = focus ? ctx.t("Translate the texts waiting in {language}?", { language: name })
      : ctx.t("Translate the texts waiting in every language?");
    const text = `${head} ${ctx.t("The run finds its own texts, since they are not counted yet.")} ${ctx.t("The files in this project are changed.")} ${ctx.t("A backup is kept.")}`;
    // The bar's button carries the home button's own words (translate.go.none), so the screen sees one action, not two.
    return { text, action: ctx.t("Translate Texts"), data: { kind: "translate", locales: picked.locales, total: 0, narrow } };
  }
  // The model is named once, on the model line, so the question does not repeat it.
  // The run also creates language files that do not exist yet (an extension with only package.nls.json);
  // the bar says so, so no file appears in the project unannounced.
  // Only the files of the ticked languages: an unticked language's file is not created by this run.
  const tickedLocales = new Set(picked.locales);
  const files = (dataOf(ctx.check<TranslateFacts>("flutter"))?.create || []).filter((c) => tickedLocales.has(c.locale)).length;
  // Ticked texts name what runs, counted in texts, not in languages.
  const count = narrow.keys.length ? narrow.keys.length : picked.texts;
  const args = { count: n(count), languages: n(picked.locales.length), files: n(files) };
  // Fix: the question read "1 chosen texts" and "1 languages". Each count has its own whole sentence.
  const oneText = count === 1;
  const oneLanguage = picked.locales.length === 1;
  const head = narrow.keys.length
    ? oneText
      ? oneLanguage ? ctx.t("Translate 1 chosen text in 1 language?") : ctx.t("Translate 1 chosen text in {languages} languages?", args)
      : oneLanguage ? ctx.t("Translate {count} chosen texts in 1 language?", args) : ctx.t("Translate {count} chosen texts in {languages} languages?", args)
    : oneText
      ? oneLanguage ? ctx.t("Translate 1 text in 1 language?") : ctx.t("Translate 1 text in {languages} languages?", args)
      : oneLanguage ? ctx.t("Translate {count} texts in 1 language?", args) : ctx.t("Translate {count} texts in {languages} languages?", args);
  // One file gets its own sentence, so the bar never reads "1 ... files".
  const changes = files === 1 ? ctx.t("1 missing language file is created and the files in this project are changed.")
    : files ? ctx.t("{files} missing language files are created and the files in this project are changed.", args)
    : ctx.t("The files in this project are changed.");
  const text = `${head} ${changes} ${ctx.t("A backup is kept.")}`;
  const action = count === 1 ? ctx.t("Translate 1 Text") : ctx.t("Translate {count} Texts", args);
  const data: ConfirmData = { kind: "translate", locales: picked.locales, total: picked.texts, narrow };
  return { text, action, data };
}

/** W9: the one-click key prefix of a table row's Translate Only {language}; the language code follows it. */
const ONLY_KEY_PREFIX = "only:";

/**
 * W9 (UX redesign 7.2): a run of one language alone, or null when it cannot start now. The same tests as translatePick
 * (translation runs on, a count that did not fail, changes allowed, an engine with nothing missing), judged on that
 * language alone, so the row's button is never offered for a run its click would refuse.
 */
function onlyPick(ctx: TabContext, locale: string): { locale: string; name: string; total: number; counted: boolean } | null {
  return onlyRefusal(ctx, locale) ? null : onlyOffer(ctx, locale);
}

/**
 * A language of the table that has texts to translate, with how many when a count knows. Owner ruling (contacts
 * report): the row's translate action stands whether the count worked, runs or failed. With a count the plan's number
 * decides; without one, the language table's own "not translated yet" count (the project check) does.
 */
function onlyOffer(ctx: TabContext, locale: string): { locale: string; name: string; total: number; counted: boolean } | null {
  if (countKnown(ctx)) {
    const row = languageRows(ctx).find((r) => r.locale === locale);
    return row && row.total ? { locale, name: row.name, total: row.total, counted: true } : null;
  }
  const row = languageTableView(ctx).languages.find((r) => r.locale === locale);
  return row && row.missing > 0 ? { locale, name: row.name, total: 0, counted: false } : null;
}

/**
 * Why Translate Only {language} cannot start now, in a sentence that says what to do, or null when it can. The same
 * limits as translatePick, judged on that language alone: translation runs off in this build, a project that may not
 * be written, an engine the run would refuse, or a language with nothing to translate (a stale row).
 */
function onlyRefusal(ctx: TabContext, locale: string): string | null {
  if (!ctx.translation) {
    return ctx.t("Translation runs are not part of this version.");
  }
  const approval = approvalState(ctx);
  if (approval === "read_only") {
    return ctx.t("This project is never changed, so nothing is translated here.");
  }
  if (approval !== "ok_or_unknown") {
    return ctx.t("Allow changes to this project first: use Allow Changes on this screen.");
  }
  const offer = onlyOffer(ctx, locale);
  if (!offer) {
    return ctx.t("Nothing is left to translate in this language.");
  }
  const row = offer.counted ? languageRows(ctx).find((r) => r.locale === locale) : undefined;
  // The engine judged for that language's own model when the count names it, else for the default model.
  if (engineBlocks(engineReadiness(ctx, row ? [{ ...row, ticked: true }] : [])).length) {
    return ctx.t("The engine is not ready: follow [the steps above](here:prev), then press this button again.");
  }
  return null;
}

/** W9: the inline question of Translate Only {language}, or null when that run cannot start now. */
function onlyQuestion(ctx: TabContext, locale: string): { text: string; action: string; data: ConfirmData } | null {
  const next = onlyPick(ctx, locale);
  if (!next) {
    return null;
  }
  // Without a count the question has no number to name; the run works out that language's texts.
  if (!next.counted) {
    const head = ctx.t("Translate the texts waiting in {language}?", { language: next.name });
    return { text: `${head} ${ctx.t("The run finds its own texts, since they are not counted yet.")} ${ctx.t("The files in this project are changed.")} ${ctx.t("A backup is kept.")}`,
      action: ctx.t("Translate Only {language}", { language: next.name }),
      data: { kind: "translate", locales: [locale], total: 0, narrow: { keys: [] }, only: true } };
  }
  const args = { count: n(next.total), language: next.name };
  // The run creates the language file when it does not exist yet, so the question says so.
  const creates = (dataOf(ctx.check<TranslateFacts>("flutter"))?.create || []).some((c) => c.locale === locale);
  const head = next.total === 1 ? ctx.t("Translate 1 text in {language}?", args) : ctx.t("Translate {count} texts in {language}?", args);
  const changes = creates ? ctx.t("Its missing language file is created and the files in this project are changed.")
    : ctx.t("The files in this project are changed.");
  return { text: `${head} ${changes} ${ctx.t("A backup is kept.")}`, action: ctx.t("Translate Only {language}", args),
    data: { kind: "translate", locales: [locale], total: next.total, narrow: { keys: [] }, only: true } };
}

/**
 * W9: ask Translate Only {language}. Fix (owner report, contacts: "i can't individually translate!"): a row that could
 * not start only redrew, so its Translate {n} Texts looked dead; the reason now shows on that row with what to do.
 */
function askOnly(ctx: TabContext, locale: unknown): void {
  const question = typeof locale === "string" ? onlyQuestion(ctx, locale) : null;
  if (!question) {
    rowRefused(ctx, locale);
    return;
  }
  // Free graphics memory is read again as the question opens, as for the Translate button.
  ctx.requestCheck("engines", "translate asked");
  // Same rule as the Translate button (directTranslate): the row's own click is the go-ahead unless the user's
  // option or a waiting paused run asks for the question.
  ctx.askConfirm({ ...question, direct: directTranslate(ctx) });
}

/**
 * Put why a row's translate click started nothing on that row (its result line), so the click always has a visible
 * outcome where it was made. A row with nothing left is a plain fact (neutral): nothing on the screen needs clearing.
 */
function rowRefused(ctx: TabContext, locale: unknown): void {
  const why = typeof locale === "string" ? onlyRefusal(ctx, locale) : null;
  if (typeof locale !== "string" || !why) {
    // No reason to show on the row: the redraw is the answer; the log keeps that the click started nothing.
    ctx.log?.(`translate: Translate Only clicked for ${typeof locale === "string" ? JSON.stringify(locale.slice(0, 40)) : "no language"}; nothing started`);
    ctx.refresh();
    return;
  }
  // Only the two refusals the screen can clear are warnings: Allow Changes and the engine steps sit above Translate.
  // Translation off, a project never changed and nothing left are plain facts (UI style guide 7.11: no warning
  // without its fix).
  const engine = ctx.translation && approvalState(ctx) === "ok_or_unknown" && !!onlyOffer(ctx, locale);
  const fixable = approvalState(ctx) === "needed" || engine;
  tableRowLine(ctx, locale, { level: fixable ? "attention" : "neutral", line: why });
}

/**
 * W9: a table row's Translate Only {language} as the screen draws it, or null when that language cannot start now.
 * One click starts it (the W8 rule, with Undo This Run after): the token carries the run it was issued for. Without a
 * token ("Ask before every file change", a paused run that a new run would replace, a host without tokens) the button
 * is drawn without one and its op opens the inline question.
 */
function onlyStart(ctx: TabContext, locale: string): { token?: string; busy?: true; note?: string } | null {
  const next = onlyPick(ctx, locale);
  if (!next) {
    return null;
  }
  if (!ctx.oneClick || ctx.option("run.confirmWrites") || ctx.pausedRun?.()) {
    return {};
  }
  const key = ONLY_KEY_PREFIX + locale;
  // The token names the language only (total 0): a count that finishes or changes between the draw and the click must
  // not make the issued token out of date (owner ruling, contacts report). The count is read again at the click.
  const data: ConfirmData = { kind: "translate", locales: [locale], total: 0, narrow: { keys: [] }, only: true };
  const busy = ctx.oneClickStatus ? ctx.oneClickStatus(key).busy : false;
  // An out-of-date click gets the host's shared line under the row, so it is never dead.
  const note = ctx.fixNote?.(key);
  return { token: ctx.oneClick(key, data), ...(busy ? { busy: true as const } : {}), ...(note ? { note } : {}) };
}

/**
 * W9 (UX redesign 7.2, owner decision D3): the home's language table, Overview's list moved under the Translate button,
 * with what the next run would translate in each language (the run plan) and Translate Only {language} where that
 * language alone can start now.
 */
export interface HomeTable extends LanguageTableView {
  /** Per language code: the texts the next run would translate there and their kinds, and its own model when known. */
  plan: Record<string, { texts: number; missing: number; changed: number; broken: number; model: string | null }>;
  /** Per language code: Translate Only {language}, present only while that language alone can start now. */
  only: Record<string, { token?: string; busy?: true; note?: string }>;
}

/**
 * The row line of a language the count left out because its file cannot be read (run-dry.v1 `unreadable`), or null.
 * Owner bug report (contacts): one damaged Arabic file stopped the count and the run of every language. Now only that
 * language is left out, and its row says so with the fix: Finish for a duplicate, else Open File. A newer line on the row (the fix's own result) wins, since it says more.
 */
function unreadableLine(ctx: TabContext, locale: string): HomeTable["languages"][number]["result"] {
  const bad = dataOf(ctx.check<TranslateFacts>("flutter"))?.unreadable?.find((u) => u.locale === locale);
  if (!bad) {
    return null;
  }
  const text = causeText(ctx.t, { code: bad.code, facts: { file: bad.file, detail: bad.detail, locale, ...(bad.key ? { key: bad.key } : {}) } }, "translate");
  const action = screenFix(text.action, ctx, "lang:" + locale);
  // Owner decision: a duplicate is not skipped. Translate fixes the file first and translates the language with the
  // rest, so the row says what will happen (attention, with Finish to do it now), never "not translated".
  if (bad.code === "duplicate_keys") {
    return { level: "attention", line: `${text.line} ${text.fix}`, ...(action ? { action } : {}) };
  }
  // Owner bug report (contacts, run/translate screen): a file left with git conflict markers read only "cannot be
  // read". The row now says why and offers Resolve Conflict (the action above); the file's path is its own link, so
  // the person can open it first (hide nothing, and the button's fallback is Open File only where no token exists).
  const fileRef = bad.code === "merge_conflict" ? fileToken(ctx, bad.file) : null;
  return { level: "problem", line: `${ctx.t("Not translated in this run.")} ${text.line} ${text.fix}`, ...(action ? { action } : {}),
    ...(fileRef ? { fileRef } : {}) };
}

/**
 * Put each file a run fixed before translating on its language's row: the result line and Undo (owner decision: a
 * duplicate is fixed, never skipped, and the fix is shown where the language is, with its backup). *when*: "this" when
 * the removed texts were translated in the same run. Exported for the helper's jobs and the tests.
 */
export function placeFixed(ctx: TabContext, files: FixedFile[], project: string, when: "this" | "next"): void {
  for (const f of files) {
    const target = "lang:" + f.locale;
    setTargetLine(ctx, target, { level: "ok", line: fixedLine(ctx.t, f, when) });
    // Offered after the line, since setting a line clears the target's older Undo; no record, no Undo.
    if (f.run) {
      offerUndo(ctx, target, { run: f.run, project, recheck: ["flutter", "project"], locales: [f.locale], ...duplicatesUndoText(ctx.t) });
    }
  }
}

/**
 * Put each cleanup pass of a run (owner ruling D5: placeholders the English text no longer uses, removed from the ARB
 * language files at the run's start and end) on the row of its first cleaned language: the result line and the pass's
 * one Undo. A pass with a later one on the same row keeps the newest, since an older pass's Undo would be refused once
 * the newer pass changed the same files. A pass with no Undo record shows the line only.
 */
export function placeCleaned(ctx: TabContext, passes: CleanedPass[], project: string): void {
  for (const pass of passes) {
    const target = "lang:" + pass.locale;
    setTargetLine(ctx, target, { level: "ok", line: cleanedLine(ctx.t, pass) });
    // Offered after the line, since setting a line clears the target's older Undo; no record, no Undo.
    if (pass.run) {
      offerUndo(ctx, target, { run: pass.run, project, recheck: ["flutter", "project"], locales: [pass.locale], ...cleanedUndoText(ctx.t) });
    }
  }
}

/**
 * Put each format pass of a run (language files rewritten in the tool's one JSON layout, hub.write.json_format) on the
 * row of its first formatted language: the result line and the pass's one Undo. Same placement as placeCleaned. A
 * pass with no Undo record shows the line only. Exported for the tests.
 */
export function placeFormatted(ctx: TabContext, passes: FormattedPass[], project: string): void {
  for (const pass of passes) {
    const target = "lang:" + pass.locale;
    setTargetLine(ctx, target, { level: "ok", line: formattedLine(ctx.t, pass) });
    // Offered after the line, since setting a line clears the target's older Undo; no record, no Undo.
    if (pass.run) {
      offerUndo(ctx, target, { run: pass.run, project, recheck: ["flutter", "project"], locales: [pass.locale], ...formattedUndoText(ctx.t) });
    }
  }
}

/**
 * Put each registration pass of a run (languages added to the project's own language lists before translating) on the
 * row of its first added language: the result line and the pass's one Undo, which restores every list file the pass
 * wrote (the same restore as the printed `restore --run` command). Same placement as placeCleaned. A pass with no Undo
 * record shows the line only. Exported for the tests.
 */
export function placeRegistered(ctx: TabContext, passes: RegisteredPass[], project: string): void {
  for (const pass of passes) {
    const target = "lang:" + pass.locale;
    setTargetLine(ctx, target, { level: "ok", line: registeredLine(ctx.t, pass) });
    // Offered after the line, since setting a line clears the target's older Undo; no record, no Undo.
    if (pass.run) {
      offerUndo(ctx, target, { run: pass.run, project, recheck: ["flutter", "project"], locales: [pass.locale], ...registeredUndoText(ctx.t) });
    }
  }
}

/** Every helper job whose fixes the rows may show: the open ones and the ended ones the helper still lists. */
export function jobsWithFixes(ctx: TabContext): JobRow[] {
  return [...(ctx.jobs?.() ?? []), ...(ctx.endedJobs?.() ?? [])];
}

/**
 * A one-language run failed after removing duplicate texts from its file: the row's failure line (already set) gets the
 * removal after it, and the removal keeps its Undo (setting the failure line had dropped it). The removed texts were
 * not translated, so the line says the next run translates them. Exported for the tests.
 */
export function keepFixesWithFailure(ctx: TabContext, files: FixedFile[], project: string): void {
  for (const f of files) {
    const target = "lang:" + f.locale;
    appendTargetLine(ctx, target, fixedLine(ctx.t, f, "next"), "ok");
    if (f.run) {
      offerUndo(ctx, target, { run: f.run, project, recheck: ["flutter", "project"], locales: [f.locale], ...duplicatesUndoText(ctx.t) });
    }
  }
}

/** When a run's removed duplicate texts are translated: in this run only when it ended well and was not stopped. */
export function fixWhen(outcome: { ok: boolean; reason?: string }): "this" | "next" {
  return outcome.ok && outcome.reason !== "cancel" ? "this" : "next";
}

/** The kept-store key of a project's helper fixes that are done with (undone, closed or replaced on their row). */
function jobFixesKey(project: string): string {
  return `translate.jobFixesDone:${project}`;
}

/**
 * Put the fixes of the helper's ended jobs on their rows with Undo, each once. Placed when the job has ended, so the
 * sentence can say truly when the removed texts are translated: "in this run" only for a job that finished well,
 * else "on the next run" (Fix, review: a failed or stopped job also said "in this run"). While a job runs, its "Also
 * running" line says the fix.
 *
 * A placed fix whose Undo is no longer offered on its row was undone, closed or replaced: it is recorded as done in
 * the kept store (VS Code's global state), so a restart does not bring it back with a live Undo (Fix, review: the
 * record lived only in memory). The record keeps only runs the helper still lists (Fix, review: it only grew).
 * Without a kept store (tests, older hosts) the record lives in memory. Called while the rows are read for the view.
 */
export function placeJobFixes(ctx: TabContext, jobs: { project: string; state?: string; fixed?: unknown; registered?: unknown }[]): void {
  const project = dataOf(ctx.check<TranslateFacts>("flutter"))?.project;
  if (!project) {
    return;
  }
  const key = jobFixesKey(project);
  const stored = (ctx.kept ? ctx.kept.get(key) : ctx.memory[key]) as unknown;
  const done = new Set<string>(Array.isArray(stored) ? stored.filter((r): r is string => typeof r === "string") : []);
  // This session's placed fixes: backup run (or file, for a fix with no Undo record) -> the row it is on.
  const placed = (ctx.memory.jobFixesPlaced as Record<string, string> | undefined) || {};
  for (const [id, target] of Object.entries(placed)) {
    // Its Undo is gone from the row (undone, closed, or a newer result): done for good.
    if (offeredRun(ctx, target) !== id) {
      done.add(id);
      delete placed[id];
    }
  }
  const listed = new Set<string>();
  for (const job of jobs) {
    // Only this screen's project, and only an ended job (an open one says its fix on its "Also running" line).
    if (job.project !== project || !job.state || !ENDED_JOB_STATES.has(job.state)) {
      continue;
    }
    for (const f of fixedFromRows(job.fixed)) {
      const id = f.run || `file:${f.file}`;
      listed.add(id);
      if (done.has(id) || placed[id]) {
        continue;
      }
      placeFixed(ctx, [f], project, job.state === "done" ? "this" : "next");
      // With no Undo record there is nothing to watch: shown once, then done.
      if (f.run) {
        placed[id] = "lang:" + f.locale;
      } else {
        done.add(id);
      }
    }
    // The languages the job added to the project's own language lists: same placement and Undo as a manual run's.
    for (const pass of registeredFromRows(job.registered)) {
      const id = pass.run || `registered:${pass.languages}`;
      listed.add(id);
      if (done.has(id) || placed[id]) {
        continue;
      }
      placeRegistered(ctx, [pass], project);
      // With no Undo record there is nothing to watch: shown once, then done.
      if (pass.run) {
        placed[id] = "lang:" + pass.locale;
      } else {
        done.add(id);
      }
    }
  }
  ctx.memory.jobFixesPlaced = placed;
  const keep = [...done].filter((id) => listed.has(id));
  if (ctx.kept) {
    ctx.kept.set(key, keep.length ? keep : undefined);
  } else {
    ctx.memory[key] = keep;
  }
}

/**
 * A Remove Duplicate Texts click on this tab (a row, the language table's failure card, or the run's result). The
 * result and its Undo go on the language's row, the place the problem was shown and where the language stays.
 */
async function removeDuplicatesHere(ctx: TabContext, data: RemoveDuplicatesData): Promise<void> {
  const facts = dataOf(ctx.check<TranslateFacts>("flutter"));
  const project = facts?.project || projectArg(dataOf(ctx.check<ProjectCheck>("project")), ctx);
  const result = await removeDuplicates(ctx, data, project);
  // Without a language (a failure card that named only the file), the run panel's card holds the line.
  const target = result.locale ? "lang:" + result.locale : PANEL_CARD;
  setTargetLine(ctx, target, { level: result.level, line: result.line, ...(result.log ? { ref: ctx.ref(result.log) } : {}) });
  // Offered after the line, since setting a line clears the target's older Undo.
  if (result.run) {
    offerUndo(ctx, target, { run: result.run, project, recheck: ["flutter", "project"],
      ...(result.locale ? { locales: [result.locale] } : {}), ...duplicatesUndoText(ctx.t) });
    ctx.refresh();
  }
}

/**
 * A Resolve Conflict click on this tab (the row of a skipped language or the run's skipped notice). The result and its
 * Undo go on the language's row, where the problem was shown, so the click ends in a visible outcome in the same card.
 * Changes not allowed: the line (with Allow Changes named in it) is the refusal, nothing runs.
 */
async function resolveConflictHere(ctx: TabContext, data: ResolveConflictData): Promise<void> {
  const facts = dataOf(ctx.check<TranslateFacts>("flutter"));
  const project = facts?.project || projectArg(dataOf(ctx.check<ProjectCheck>("project")), ctx);
  const result = await resolveConflict(ctx, data, project);
  // Without a language (a token that named only the file), the run panel's card holds the line.
  const target = data.locale ? "lang:" + data.locale : PANEL_CARD;
  setTargetLine(ctx, target, { level: result.level, line: result.line, ...(result.log ? { ref: ctx.ref(result.log) } : {}) });
  // Offered after the line, since setting a line clears the target's older Undo.
  if (result.run) {
    offerUndo(ctx, target, { run: result.run, project, recheck: ["flutter", "project"],
      ...(data.locale ? { locales: [data.locale] } : {}), ...resolveUndoText(ctx.t) });
  }
  ctx.refresh();
}

/**
 * A Fix and Translate click (the notice of languages a run left out): settle the language lists, then translate those
 * languages. A failure is said on the first language's row; the run reports in the run panel like any other.
 */
async function fixListsHere(ctx: TabContext, data: FixListsData): Promise<void> {
  // More than one run in this action: a Stop on one ends the rest (steps.ts).
  ctx = stepped(ctx);
  const done = await settleLanguageLists(ctx);
  if (!done.ok) {
    if (!done.stopped) {
      setTargetLine(ctx, "lang:" + data.locales[0], { level: "problem", line: done.line || "", ...(done.log ? { ref: ctx.ref(done.log) } : {}) });
    }
    ctx.refresh();
    return;
  }
  await startRun(ctx, { kind: "translate", locales: data.locales, total: 0, narrow: { keys: [] } });
}

/** The home's language table: Overview's rows (overview.languageTableView) and this tab's run plan per language. */
function homeTable(ctx: TabContext, rows: LanguageRow[]): HomeTable {
  // The helper's fixes of duplicate texts go on their rows (with Undo) before the rows are read below. Ended jobs too
  // (Fix, hardening: only open jobs were read, so a job that finished before the next draw never showed its fix or
  // Undo). The helper keeps ended jobs in its status, journal-backed, so the fix also outlives a helper restart; once
  // placed, the line and Undo stay on the row (tab memory) until undone, closed or replaced by a newer result.
  placeJobFixes(ctx, jobsWithFixes(ctx));
  const view = languageTableView(ctx);
  const plan: HomeTable["plan"] = Object.fromEntries(rows.map((r) => [r.locale,
    { texts: r.total, missing: r.missing, changed: r.changed, broken: r.broken, model: r.model }]));
  const only: HomeTable["only"] = {};
  for (const row of view.languages) {
    // Only a language with texts to translate gets the button: by the plan when the count worked, else by the table's
    // own "not translated yet" count, so a running or failed count never takes the row's button away (onlyOffer).
    const start = onlyStart(ctx, row.locale);
    if (start) {
      only[row.locale] = start;
    }
  }
  // The repair and cleanup items moved to Problems (UX redesign section 8): the home's rows lead there instead.
  // A language the count left out (its file cannot be read) says so on its own row, with its fix (unreadableLine).
  const languages = view.languages.map((r) => ({ ...r, menu: r.menu.filter((m) => !MOVED_TO_PROBLEMS.includes(m)),
    result: r.result ?? unreadableLine(ctx, r.locale) }));
  return { ...view, languages, plan, only };
}

/**
 * W9: the ops of the language table that the shared controller (overview.ts) runs with this tab's context: sort, the
 * status filter, a cause or count that opens Problems, Change Languages, closing a result line, and the row menu (Review Waiting Texts,
 * Show Problems, Export).
 */
const TABLE_OPS: readonly string[] = ["sort", "statusFilter", "showProblems", "openLanguages", "dismiss", "menu"];

/** The one-click key of Create Regional English / Varieties. */
const REGIONAL_KEY = "regional";

/** Whether Create Regional has something to write now, for ticked languages, in a project that may be written. */
function regionalWritable(ctx: TabContext): boolean {
  const facts = dataOf(ctx.check<TranslateFacts>("flutter"));
  return !!facts?.regional && (regionalWrites(facts) > 0 || regionalCreates(facts).length > 0)
    && regionalTicked(ctx).length > 0 && approvalState(ctx) === "ok_or_unknown";
}

/**
 * The one-click token of Create Regional English / Varieties, or null when there is nothing to write.
 *
 * Fix (plan 6b and 9.8): the click opened a confirm bar although the run is reversible. The run uses fixed rules
 * (no model), keeps a backup of every value under one run, and records each file it creates in that backup, so
 * `restore --run` takes the values back and removes the new files. It now runs on its click and the card offers
 * Undo. The token carries the ticked languages, so a token issued before a tick changed never writes others.
 */
function regionalWrite(ctx: TabContext): TranslateState["regionalWrite"] {
  // A host without one-click tokens (tests, older hosts) gets no token; its op only says to click again.
  if (!regionalWritable(ctx) || !ctx.oneClick) {
    return null;
  }
  const data: ConfirmData = { kind: "regional", ticked: regionalTicked(ctx) };
  const busy = ctx.oneClickStatus ? ctx.oneClickStatus(REGIONAL_KEY).busy : false;
  return { token: ctx.oneClick(REGIONAL_KEY, data), ...(busy ? { busy: true as const } : {}) };
}

/**
 * The visible outcome of a write op that came without its one-click token (Create Regional, Remake with Rules,
 * Replace With Rules): nothing written, and why. An op is not a click, so it never writes.
 */
function regionalOpLine(ctx: TabContext): void {
  // Nothing to write or a blocked project: the card already says which, so a redraw is the outcome.
  if (!regionalWritable(ctx) && approvalState(ctx) !== "ok_or_unknown") {
    ctx.refresh();
    return;
  }
  const line = ctx.t("The screen was out of date, so nothing changed. Click the button again.");
  ctx.memory.ended = { kind: "regional", previous: null, ok: false, stopped: false, line, log: null, locales: [], before: 0,
    view: { kind: "regional", level: "attention", phase: "failed", written: 0, left: 0, line, log: null, logRef: null, fixInLine: true } } as Ended;
  ctx.refresh();
}

/**
 * Add Found Regional English: the regional files the tool found on disk go into the project's languages through the
 * same change Setup > Languages makes (`projconf change --op add-locales`), then the settings are saved to the project
 * so the add takes effect at once (no second trip to Setup > Languages). Only locales of a folder a settings resource
 * already reads are added: a folder no resource covers needs a file set first, which the card says in words.
 * The list comes from the tool's own check at the click, never from the screen, so a stale button adds nothing the
 * tool did not report. Every ending sets a note in the card, so the click is never silent.
 */
async function addFoundRegional(ctx: TabContext): Promise<void> {
  // More than one run in this action (steps, loop): a Stop on one ends the rest, never starts the next (steps.ts).
  ctx = stepped(ctx);
  const folder = ctx.project?.folder;
  const found = dataOf(ctx.check<TranslateFacts>("flutter"))?.regional?.found || [];
  // One tag per language: the same language read through two folders is one entry in the settings, never two.
  const locales = [...new Set(found.filter((f) => f.covered).map((f) => f.locale))];
  const note = (level: "ok" | "problem", line: string, logRef?: string | null): void => {
    ctx.memory.regionalFoundNote = { level, line, ...(logRef ? { logRef } : {}) };
  };
  // A stale button: the files were added meanwhile, or the folder has no resource. The card says so; nothing runs.
  if (!folder || !locales.length) {
    note("problem", ctx.t("No regional English is waiting to be added. The screen is read again."));
    ctx.requestCheck("flutter", "regional English");
    ctx.refresh();
    return;
  }
  ctx.memory.regionalFoundBusy = true;
  delete ctx.memory.regionalFoundNote;
  ctx.refresh();
  // try/finally: a run that throws must not leave the busy flag set, which would keep the button disabled for good.
  try {
    const label = ctx.t("Adding {languages}", { languages: locales.join(", ") });
    const added = await ctx.run({ label, script: "translate",
      args: ["projconf", folder, "change", "--op", "add-locales", "--value", locales.join("\n"), "--json"], log: "onFailure", resultInTab: true });
    const change = added.json as ProjectConfigChange | null;
    let failure: { line: string; log?: string | null } | null = null;
    if (added.reason === "cancel") {
      // Stopped by the person: nothing changed and the card reads as before.
      return;
    }
    if (change?.refused?.length) {
      // The tool's own reason, in plain words (what failed and why).
      failure = { line: change.refused[0].reason };
    } else if (!added.ok) {
      failure = { line: added.summary || ctx.t("The languages could not be added. Open [the log](log:last), then try again."), log: added.log };
    }
    // The settings change lives in the tool's copy until saved; a project with its own settings file needs the save.
    if (!failure && change?.needs_save) {
      const saved = await ctx.run({ label: ctx.t("Saving the project's languages"), script: "translate",
        args: ["projconf", folder, "save", "--apply", "--json"], log: "onFailure", resultInTab: true });
      const doc = saved.json as { refused?: { reason: string }[] } | null;
      if (doc?.refused?.length) {
        failure = { line: doc.refused[0].reason };
      } else if (!saved.ok) {
        failure = { line: saved.summary || ctx.t("The languages were added but not saved to the project. Open [the log](log:last), then try again."), log: saved.log };
      }
    }
    if (failure) {
      note("problem", pinLog(failure.line, failure.log ? ctx.ref(failure.log) : null), failure.log ? ctx.ref(failure.log) : null);
    } else {
      // Plain names ("English (Australia)") instead of tags: the note is read by people. The project's own names win;
      // a tag it does not list yet (just added) falls back to the platform's name, then to the tag itself.
      const known = languageNames(ctx);
      const named = locales.map((l) => {
        try {
          return known.get(l) || new Intl.DisplayNames(["en"], { type: "language" }).of(l) || l;
        } catch {
          // A tag the platform cannot read shows as itself.
          return l;
        }
      });
      note("ok", ctx.t("Added {languages}. Regional English now follows the spelling rules for them.", { languages: named.join(", ") }));
    }
    // The languages and the regional preview both change with the settings.
    ctx.requestCheck("projconf", "regional English added");
    ctx.requestCheck("flutter", "regional English added");
  } finally {
    ctx.memory.regionalFoundBusy = false;
    ctx.refresh();
  }
}

/**
 * Open tokens for the folders no file set covers, so the card links each one (they open in the file manager). The
 * screen never sees a path: it only names a token this tab issued. Empty without a project folder or such folders.
 */
function folderRefsOf(ctx: TabContext, found: { folder: string; covered: boolean }[] | undefined): { folderRefs?: Record<string, string> } {
  const root = ctx.project?.folder;
  const loose = (found || []).filter((f) => !f.covered);
  if (!root || !loose.length) {
    return {};
  }
  const base = root.replace(/[\\/]+$/, "");
  const refs: Record<string, string> = {};
  for (const f of loose) {
    // "" is the project's top folder, keyed "." as the card draws it.
    refs[f.folder || "."] = ctx.ref(f.folder ? `${base}/${f.folder}` : base);
  }
  return { folderRefs: refs };
}

/**
 * The preview each uncovered folder's card shows before Set Up This Folder, worded for the screen. An ok preview carries
 * the tool's own settings lines and a sentence naming the sets that keep their current languages; a refused or failed
 * one carries `note`, which says in plain words why there is no preview and what to do (no raw command output as prose).
 */
function folderPreviewsOf(ctx: TabContext, previews: Record<string, FolderPreviewFact> | undefined): { folderPreviews?: NonNullable<NonNullable<TranslateState["regional"]>["folderPreviews"]> } {
  const entries = Object.entries(previews || {});
  if (!entries.length) {
    return {};
  }
  const out: NonNullable<NonNullable<TranslateState["regional"]>["folderPreviews"]> = {};
  for (const [folder, p] of entries) {
    if (p.state === "ok") {
      // Each pinned set with the languages it keeps, so the person sees exactly what stays where it is.
      const sets = p.pinned.map((r) => `${r.name} (${r.locales.join(", ")})`).join("; ");
      out[folder] = { lines: p.lines, pinned: sets
        ? ctx.t("These file sets keep the languages they have now, so the regional files are not also made in their folders: {sets}.", { sets }) : "" };
    } else if (p.state === "refused") {
      // Each cause gets its own sentence and its own fix: blaming the folder for an unreadable settings copy sent people
      // to the wrong screen.
      const note = p.reason === "projconf.refused.unreadable"
        ? ctx.t("The tool's copy of this project's settings cannot be read, so the change cannot be worked out. Open Setup, then Languages, to repair the settings, then use Refresh at the top of the screen.")
        : p.reason === "projconf.refused.not_approved"
          ? ctx.t("Changes to this project's settings are not allowed yet. Turn on Allow Changes in Setup, then Languages, then use Refresh at the top of the screen.")
          : ctx.t("No file set can be made from the files in this folder, or it was set up already. Use Refresh at the top of the screen, or open Languages and add the file set there.");
      out[folder] = { lines: [], pinned: "", note };
    } else if (p.state === "skipped") {
      // Past the per-check limit: say how to reach it (set up the ones above, then refresh).
      out[folder] = { lines: [], pinned: "", note: ctx.t("Only the first {count} folders are previewed, to keep the check quick. Set those up first, then use Refresh at the top of the screen to preview this one.", { count: String(FOLDER_PREVIEW_MAX) }) };
    } else {
      // Plain words; the command's own output is in the log the card links.
      out[folder] = { lines: [], pinned: "", note: ctx.t("The check that builds this preview did not finish. Open [the log](log:last) to see why, then use Refresh at the top of the screen to try again."),
        ...(p.log ? { logRef: ctx.ref(p.log) } : {}) };
    }
  }
  return { folderPreviews: out };
}

/**
 * Set Up This Folder: regional English files sit in a folder no file set reads. One `projconf change --op
 * add-folder-set` adds a file set for that folder (file-name shape from the folder's files or the project's own
 * sets) and the found languages, then the settings are saved to the project when it has its own settings file.
 * The change and the save each keep a backup run; the card offers one Undo that takes both back, newest first
 * (reversible actions run on the click, never behind a confirm: plan 6b and 9.8). The folder comes from the click
 * but is only accepted when the tool's own scan reports it found and uncovered, so a stale or forged value
 * changes nothing and the card says so. Every ending sets a note, so the click is never silent.
 */
async function setUpFoundFolder(args: unknown, ctx: TabContext): Promise<void> {
  // More than one run in this action (steps, loop): a Stop on one ends the rest, never starts the next (steps.ts).
  ctx = stepped(ctx);
  const root = ctx.project?.folder;
  const asked = (args as { folder?: unknown } | null)?.folder;
  const folder = typeof asked === "string" ? asked : "";
  const found = (dataOf(ctx.check<TranslateFacts>("flutter"))?.regional?.found || []).filter((f) => !f.covered && f.folder === folder);
  const locales = found.map((f) => f.locale);
  const where = folder ? ctx.t("the folder {folder}", { folder }) : ctx.t("the project's top folder");
  const note = (level: "ok" | "problem", line: string, logRef?: string | null): void => {
    ctx.memory.regionalFoundNote = { level, line, ...(logRef ? { logRef } : {}) };
  };
  // A stale button: the folder was set up meanwhile or its files are gone. The card says so; nothing runs.
  if (!root || !locales.length) {
    note("problem", ctx.t("This folder has no regional English waiting to be set up. The screen is read again."));
    ctx.requestCheck("flutter", "regional English folder");
    ctx.refresh();
    return;
  }
  ctx.memory.regionalFoundBusy = true;
  delete ctx.memory.regionalFoundNote;
  clearUndo(ctx, VARIETY_ANCHOR);
  ctx.refresh();
  // try/finally: a run that throws must not leave the busy flag set, which would keep the button disabled for good.
  try {
    const project = dataOf(ctx.check<TranslateFacts>("flutter"))?.project || projectArg(dataOf(ctx.check<ProjectCheck>("project")), ctx);
    const changed = await ctx.run({ label: ctx.t("Setting up {folder}", { folder: folder || "." }), script: "translate",
      args: ["projconf", root, "change", "--op", "add-folder-set", "--value", folder || ".", "--json"], log: "onFailure", resultInTab: true });
    // Stopped by the person: nothing changed and the card reads as before.
    if (changed.reason === "cancel") {
      return;
    }
    const change = changed.json as ProjectConfigChange | null;
    let failure: { line: string; log?: string | null } | null = null;
    const runs: string[] = [];
    if (change?.refused?.length) {
      // The generic "invalid value" says nothing here; the card gives what failed, why and what to do in its own words.
      const r = change.refused[0];
      failure = { line: r.reason_key === "projconf.refused.invalid_value"
        ? atSection(ctx.t("{where} could not be set up: no file set can be made from its files, or it was set up already. Open [Languages](tab:languages) and add the file set there.", { where }), "languages", "files")
        : r.reason };
    } else if (!changed.ok) {
      failure = { line: changed.summary || ctx.t("{where} could not be set up. Open [the log](log:last), then try again.", { where }), log: changed.log };
    } else if (change?.backup_run) {
      runs.push(change.backup_run);
    }
    // The change lives in the tool's copy until saved; a project with its own settings file needs the save.
    if (!failure && change?.needs_save) {
      const saved = await ctx.run({ label: ctx.t("Saving the project's languages"), script: "translate",
        args: ["projconf", root, "save", "--apply", "--json"], log: "onFailure", resultInTab: true });
      const doc = saved.json as { refused?: { reason: string }[]; backup_run?: string } | null;
      if (doc?.refused?.length) {
        failure = { line: doc.refused[0].reason };
      } else if (!saved.ok) {
        failure = { line: saved.summary || ctx.t("{where} was set up but not saved to the project. Open [the log](log:last), then try again.", { where }), log: saved.log };
      } else if (doc?.backup_run) {
        // Newest first: the save is taken back before the change it saved.
        runs.unshift(doc.backup_run);
      }
    }
    if (failure) {
      note("problem", pinLog(failure.line, failure.log ? ctx.ref(failure.log) : null), failure.log ? ctx.ref(failure.log) : null);
    } else {
      const known = languageNames(ctx);
      const named = locales.map((l) => {
        try {
          return known.get(l) || new Intl.DisplayNames(["en"], { type: "language" }).of(l) || l;
        } catch {
          // A tag the platform cannot read shows as itself.
          return l;
        }
      });
      note("ok", ctx.t("Set up {where} and added {languages}. Regional English now follows the spelling rules for them.", { where, languages: named.join(", ") }));
    }
    // Whatever was written can be taken back, also when a later step failed.
    if (runs.length) {
      offerUndo(ctx, VARIETY_ANCHOR, { run: runs[0], project, parts: runs, recheck: ["flutter", "projconf", "project"],
        // Only the tool's own copy changed when no save followed: Undo then needs no project approval.
        ...(change?.needs_save ? {} : { toolCopyOnly: true as const }),
        text: ctx.t("The project's settings before this change are kept as a backup."),
        done: ctx.t("Undone: the file set and the languages are removed again.") });
    }
    ctx.requestCheck("projconf", "regional English folder set up");
    ctx.requestCheck("flutter", "regional English folder set up");
  } finally {
    ctx.memory.regionalFoundBusy = false;
    ctx.refresh();
  }
}

/** The card (data-anchor) of the Flutter text list: its update, Undo and run bar show there. */
const LIST_CARD = "list";
/** The one-click key of Update Flutter Text List. */
const MANIFEST_KEY = "manifest";

/** Whether the Flutter text list has something to write now, in a project that may be written. */
function manifestWritable(ctx: TabContext): boolean {
  // An up to date list has nothing to write. A folder or file chosen by hand is not what the check read,
  // so it always counts as something to write.
  const place = manifestPlace(ctx);
  const chosen = !!(place.folder || place.template);
  return !!(dataOf(ctx.check<TranslateFacts>("flutter"))?.manifest?.stale || chosen) && approvalState(ctx) === "ok_or_unknown";
}

/**
 * The one-click token of Update Flutter Text List, or null when there is nothing to write.
 *
 * Fix (plan 6b, owner's named example): the update first opened a confirm bar, although the write is
 * reversible. It now runs on its click, keeps a backup of the old list (manifest --json names the backup
 * run), and the list card offers Undo (screens/undo.ts). The token carries the folder and file it writes with.
 */
function manifestUpdate(ctx: TabContext): TranslateState["manifestUpdate"] {
  // A host without one-click tokens (tests, older hosts) gets no button rather than one that cannot act.
  if (!manifestWritable(ctx) || !ctx.oneClick) {
    return null;
  }
  const place = manifestPlace(ctx);
  const data: ConfirmData = { kind: "manifest", folder: place.folder, template: place.template };
  const busy = ctx.oneClickStatus ? ctx.oneClickStatus(MANIFEST_KEY).busy : false;
  return { token: ctx.oneClick(MANIFEST_KEY, data), ...(busy ? { busy: true as const } : {}) };
}

/**
 * The visible outcome of an Update Flutter Text List op that came without its token: nothing written, and
 * why. Fix (review): an op that only redrew the tab left the click without any outcome.
 */
function manifestOpLine(ctx: TabContext): void {
  // Nothing to write, or a blocked project: the card already says which, so a redraw is the outcome.
  if (!manifestWritable(ctx)) {
    ctx.refresh();
    return;
  }
  const line = ctx.t("The screen was out of date, so nothing changed. Click Update Flutter Text List again.");
  ctx.memory.ended = { kind: "manifest", previous: null, ok: false, stopped: false, line, log: null, locales: [], before: 0,
    view: { kind: "manifest", level: "attention", phase: "failed", written: 0, left: 0, line, log: null, logRef: null, fixInLine: true } } as Ended;
  ctx.refresh();
}

/**
 * Forget "Changes are allowed" once it stops being true: another tab can take the approval back, and
 * the green line then contradicted the Allow Changes button beside it. The line is kept while the
 * Review result is still the one from before the change, so a recheck under way does not hide it.
 */
function dropOutdatedApprovalDone(ctx: TabContext, sw: ApprovalSwitch | null): void {
  if (!ctx.memory.approvalDone || !sw) {
    return;
  }
  if (sw.allowed === ctx.memory.approvalRecorded) {
    ctx.memory.approvalSeen = true;
    return;
  }
  // Fix (review): "newer" was learned only from a state this tab built itself, so a recheck and a
  // revoke that both landed while another tab was shown left the green line. A later successful
  // Review result counts too; a failed one says nothing about the approval.
  const review = ctx.check("review");
  if (ctx.memory.approvalSeen || (review?.ok && review.at !== ctx.memory.approvalCheckAt)) {
    delete ctx.memory.approvalDone;
  }
}

/**
 * Allow or disallow changes behind the approval button's one click; the line under it says what
 * changed, or the tool's reason when it refused.
 */
async function approve(ctx: TabContext, name: string, allow: boolean): Promise<void> {
  // An old line must not read as the answer to this click.
  delete ctx.memory.approvalError;
  delete ctx.memory.approvalDone;
  delete ctx.memory.approvalLogRef;
  delete ctx.memory.approvalRecorded;
  delete ctx.memory.approvalSeen;
  ctx.refresh();
  const result = await changeApproval(ctx, name, allow);
  if (result.ok) {
    // Success says nothing extra (one fact, once): the approval row already flips to the new state
    // (approvedNow), so a green "Changes to X are allowed" line beside it repeated it. Only a
    // refusal gets a line, because it names what to do. approvalDone stays unset, which also leaves
    // dropOutdatedApprovalDone with nothing to retire.
  } else {
    ctx.memory.approvalError = result.line;
    // The run bar steps aside for this run, so the line carries the failure's log.
    if (result.log) {
      ctx.memory.approvalLogRef = ctx.ref(result.log);
    }
  }
  ctx.refresh();
}

/** Start the run behind a clicked confirm bar and keep how it ended. */
async function startRun(ctx: TabContext, data: Exclude<ConfirmData, { kind: "approve" } | VarietyRunData | UndoData | ModelFixData | HoldingData>): Promise<void> {
  // The steps before translation, then the run: once Stop ended the steps, no translation starts (steps.ts).
  ctx = stepped(ctx);
  const facts = dataOf(ctx.check<TranslateFacts>("flutter"));
  // Regional writes and the text list come from the count's own facts, so they need a count. A translation run does
  // not (owner ruling, contacts report): without facts it names the project as the project check registered it.
  if (!facts && data.kind !== "translate") {
    // Fix (owner: silent failures): this click started nothing and the redraw said nothing. It now says why in the
    // clicked card, with what to do, and leaves a line in the extension log.
    ctx.log?.(`translate: ${data.kind} clicked before the text count was ready; nothing started`);
    ctx.notice?.(ctx.t("The text count is not ready yet, so nothing started. Wait for the check to finish, then press the button again."));
    ctx.refresh();
    return;
  }
  const project = facts?.project || projectArg(dataOf(ctx.check<ProjectCheck>("project")), ctx);
  let locales: string[] = [];
  let before = 0;
  // The ticked texts a translation run is narrowed to, read at the click (none for the other runs and Translate Only).
  let narrow: RunNarrow = { keys: [] };
  // Puts the run panel's earlier Undo back after a refused start; does nothing until a translation start sets it aside.
  let putBackPanelUndo: () => void = () => undefined;
  let label: string;
  let args: string[];
  // W8: the question Run Again asks for a translation run (set below); null for the other runs, which repeat their click.
  let again: { text: string; action: string; data: ConfirmData } | null = null;
  // The tool's progress names a language by its code; the run bar says the language's name.
  const names = languageNames(ctx);
  if (data.kind === "translate" && data.only) {
    // W9: Translate Only {language} from a row of the language table: that language alone, none of the preview's
    // ticked texts, whatever the Translate button's own scope is. Checked again at the click, as below.
    const locale = data.locales[0];
    // Fix (owner report, contacts): a count that moved since the button was drawn (it finished, or ran again) asked
    // the question again instead of starting, and a failed count refused outright. The click runs the language it was
    // made for; only a limit that would make the run refuse (onlyRefusal) stops it, and its reason shows on the row.
    if (onlyRefusal(ctx, locale)) {
      rowRefused(ctx, locale);
      return;
    }
    locales = [locale];
    // The count as it stands at the click (the token carries none); 0 when no count is known (the run finds its own texts).
    before = onlyOffer(ctx, locale)?.total ?? 0;
    // Run Again after a stopped Ollama asks this same one-language question.
    again = onlyQuestion(ctx, locale);
    label = before ? ctx.t("Translating {count} texts", { count: n(before) }) : ctx.t("Translating");
    args = runArgs(project, locales, { keys: [] });
  } else if (data.kind === "translate") {
    // Fix (owner report, contacts): a count or tick that moved since the button was drawn asked the question again
    // instead of starting, and the engine still being checked refused the click. The click runs what the button named
    // (its languages and ticked texts); only a limit that would make the run refuse (translatePick) stops it, and the
    // redraw then shows that limit's step with its fix.
    const now = translatePick(ctx);
    if (!now) {
      // The redraw shows the limit's step with its fix (see above); the log records that the click stopped there.
      ctx.log?.("translate: Translate clicked while a limit refuses the run; the blocking step is drawn again");
      ctx.refresh();
      return;
    }
    // The one-click button's token names no run (atClick, translateStart): the run is the one that stands at the click.
    // A question's data is the run the person read and answered, so the click runs what the bar named.
    locales = data.atClick ? now.picked.locales : data.locales;
    before = data.atClick ? now.picked.texts : data.total;
    narrow = data.atClick ? now.narrow : data.narrow;
    // W8: the question that would start this same run, read now (the steps before translation may change the
    // counts). A run stopped because Ollama was not running offers Run Again, which asks this question: a one-click
    // start has no redeemed question of its own, and Run Again never starts a run by itself.
    again = translateQuestion(ctx);
    label = before ? ctx.t("Translating {count} texts", { count: n(before) }) : ctx.t("Translating");
    // No --locale (an uncounted run of every language) lets the tool plan the whole project by itself.
    args = runArgs(project, locales, narrow);
  } else if (data.kind === "regional") {
    label = varietyTags(facts).region.length + varietyTags(facts).script.length ? ctx.t("Writing regional versions") : ctx.t("Writing regional English");
    before = regionalWrites(facts);
    // Fix: every regional language was always written. --locale limits the run to the ticked ones; it is
    // left out when all are ticked, so an untouched card runs the same command as before.
    const ticked = regionalTicked(ctx);
    // The click was for the languages ticked when its token was issued; a tick changed since writes nothing.
    if (!ticked.length || ticked.join() !== data.ticked.join()) {
      // Fix (owner: silent failures): the click wrote nothing and the redraw did not say why.
      ctx.log?.("translate: regional write clicked after the ticked languages changed; nothing written");
      // Nothing ticked and a changed tick have different fixes, so each says its own.
      ctx.notice?.(ticked.length
        ? ctx.t("The ticked languages changed since the button was drawn, so nothing was written. Press the button again to write the ones ticked now.")
        : ctx.t("No language is ticked, so nothing was written. Tick at least one language, then press the button again."));
      ctx.refresh();
      return;
    }
    // --json: the tool answers with the backup run that undoes this run (variants-run.v1 backup_run).
    args = ["variants", project, ...(ticked.length < regionalLocales(facts).length ? ticked.flatMap((l) => ["--locale", l]) : []), "--json"];
    // A new run replaces the card's Undo: the newest write is the one to take back.
    clearUndo(ctx, VARIETY_ANCHOR);
  } else {
    label = ctx.t("Updating the Flutter text list");
    // A folder or file picked by hand goes to the tool as --arb-dir / --template (absolute, so it wins
    // over the project's own l10n.yaml); without a choice the tool finds both itself.
    const place = manifestPlace(ctx);
    // The click was for the folder and file the button showed; a choice changed since then writes nothing.
    if (place.folder !== data.folder || place.template !== data.template) {
      // Fix (owner: silent failures): the click wrote nothing and the redraw did not say why.
      ctx.log?.("translate: text list update clicked after its folder or file changed; nothing written");
      ctx.notice?.(ctx.t("The folder or file changed since the button was drawn, so nothing was written. Press the button again."));
      ctx.refresh();
      return;
    }
    // --json: the tool answers with the backup run that undoes this write (manifest-check.v1 backup_run).
    args = ["manifest", project, ...(place.folder ? ["--arb-dir", place.folder] : []),
      ...(place.template ? ["--template", place.template] : []), "--json"];
    // A new update replaces the card's Undo: the newest write is the one to take back.
    clearUndo(ctx, LIST_CARD);
  }
  // Work item 18b: the project's steps set to run before a translation run go first. A failed one stops the run here,
  // shown as this card's failed result (with its log), so translating old text never happens silently. Regional
  // writes too (fix: they skipped the before steps, so regional files were made from texts the steps had not
  // fetched yet). The text list update is not a translation run, so no step runs before it.
  // W6: a translation that would be refused (another model run goes) skips the steps before it, which would only
  // fetch or prepare texts for a run that cannot start; the run below is still asked for, so its refusal and Show It
  // reach this card.
  const waits = data.kind === "translate" && !!ctx.modelBusy?.();
  if ((data.kind === "translate" || data.kind === "regional") && !waits) {
    const prior = await runBeforeSteps(ctx);
    // Stopped on the steps' run bar: that bar says so; a result card saying "did not finish" would repeat it as a problem.
    if (!prior.ok && prior.stopped) {
      ctx.refresh();
      return;
    }
    if (!prior.ok) {
      ctx.memory.ended = { kind: data.kind, previous: null, ok: false, stopped: false, line: prior.line, log: prior.log, locales: [], before: 0,
        view: { kind: data.kind, level: "problem", phase: "failed", written: 0, left: 0, line: prior.line, log: prior.log,
          logRef: prior.log ? ctx.ref(prior.log) : null, fixInLine: true } } as Ended;
      ctx.refresh();
      return;
    }
  }
  // A new run replaces the last result; its rows show it while it goes.
  delete ctx.memory.ended;
  if (data.kind === "translate") {
    // W7: the run panel's "X of N" per language. A run narrowed to ticked texts has no honest per-language total.
    const rows = languageRows(ctx);
    // W9: a one-language run from the table is never narrowed by the preview's ticks, so its total is honest.
    // A run started without a count (before 0) has no honest total either: the panel then shows its progress
    // without "of N" rather than "0 of 0" (owner ruling, contacts report: the count never blocks the start).
    ctx.memory.panelTotals = !before || (!data.only && narrow.keys.length) ? null
      : Object.fromEntries(locales.map((l) => [l, rows.find((r) => r.locale === l)?.total ?? 0]));
    // The newest run is the one Undo This Run takes back; the older run's offer goes with its result. It is only set
    // aside here: a start refused before it ran (another model run goes) puts it back below (setAsideUndo).
    putBackPanelUndo = setAsideUndo(ctx, PANEL_CARD);
  }
  const underWay = ctx.memory.running;
  if (data.kind === "translate") {
    ctx.memory.running = locales;
  }
  ctx.refresh();
  // The result card says how the run ended (resultInTab). Fix: the run bar said "The run did not
  // finish" a second time beside the card, so one failure showed two warnings.
  // Fix (review): regional English writes translation files too, but declared no languages, so its rows never
  // said a run was on them. It writes the ticked regional languages; a translation run names its own (--locale).
  const writesLocales = data.kind === "translate" ? "args" as const : data.kind === "regional" ? regionalTicked(ctx) : [];
  // W8: a translation run repeats through its own question whichever click started it (the one-click button, the
  // sidebar's play icon or the question itself); the other runs repeat the click that started them, as before.
  const outcome = await ctx.run({ label, script: "translate", args, ownerGo: data.kind === "translate", repeat: again ?? "confirm", writesProject: true, writesLocales,
    log: "always", resultInTab: true, ownFix: true, itemName: (item) => names.get(item) || item });
  // Owner decision: a language file with duplicate texts was fixed before translating; each fix is said on its
  // language's row with Undo. Placed first: the write happened whatever the rest of the run did.
  // Fix (review): a failed or stopped run had not translated the removed texts, yet the line said "in this run".
  placeFixed(ctx, fixedFromCauses(outcome.causes), dataOf(ctx.check<TranslateFacts>("flutter"))?.project
    || projectArg(dataOf(ctx.check<ProjectCheck>("project")), ctx), fixWhen(outcome));
  // Owner ruling D5: placeholders the English dropped were cleaned out of the language files at the start and the end of
  // the run, whatever way it ended; each pass says so on its language's row with its one Undo. Nothing cleaned, no line.
  placeCleaned(ctx, cleanedFromCauses(outcome.causes), dataOf(ctx.check<TranslateFacts>("flutter"))?.project
    || projectArg(dataOf(ctx.check<ProjectCheck>("project")), ctx));
  // Languages the run added to the project's own language lists: said on the first added language's row with Undo
  // (the button runs the same restore the printed command did). Nothing registered, no line.
  placeRegistered(ctx, registeredFromCauses(outcome.causes), dataOf(ctx.check<TranslateFacts>("flutter"))?.project
    || projectArg(dataOf(ctx.check<ProjectCheck>("project")), ctx));
  // Owner request: the language files were checked after the run and, with Format translation files on, rewritten in the
  // tool's one JSON layout; said on the first formatted language's row with the pass's one Undo. Nothing formatted, no line.
  placeFormatted(ctx, formattedFromCauses(outcome.causes), dataOf(ctx.check<TranslateFacts>("flutter"))?.project
    || projectArg(dataOf(ctx.check<ProjectCheck>("project")), ctx));
  // The tool wrote the rule-made variants after the run (cause rules_written): the regional card offers its Undo.
  const rules = (outcome.causes || []).find((c) => c.code === "rules_written");
  if (rules && typeof rules.facts.run === "string") {
    offerRegionalUndo(ctx, dataOf(ctx.check<TranslateFacts>("flutter"))?.project
      || projectArg(dataOf(ctx.check<ProjectCheck>("project")), ctx), rules.facts.run, "all");
  }
  if (data.kind === "translate") {
    // Fix: a refused start (another run is under way) left its languages marked "in this run";
    // the marks go back to what the run under way had.
    ctx.memory.running = outcome.reason === "busy" ? underWay : undefined;
    // A start refused before it ran wrote nothing, so the earlier run's Undo This Run is still the one to offer.
    if (outcome.reason === "busy" || outcome.reason === "no_tool" || outcome.reason === "disabled") {
      putBackPanelUndo();
    }
    // Ticked texts that went are done: they would otherwise narrow the next run by surprise.
    // A refused start keeps them, since nothing ran.
    // A model that was not loaded keeps them too: the retry after the fix must run the same texts, not every text.
    // A run blocked by a stopped Ollama keeps them as well: Run Again must repeat that same run.
    // W9: a one-language run from the table did not use the ticks, so they stay for the Translate button.
    if (!data.only && outcome.reason !== "busy" && outcome.reason !== "no_tool" && outcome.reason !== "disabled" && !outcome.refusals
      && outcome.cause?.code !== "ollama_not_running") {
      pickedKeys(ctx).clear();
    }
  }
  // The update kept a backup: the list card offers Undo of exactly that run (plan 6b, screens/undo.ts).
  const backupRun = data.kind === "manifest" && outcome.ok ? backupRunOf(outcome.json) : null;
  if (backupRun) {
    offerUndo(ctx, LIST_CARD, { run: backupRun, project,
      text: ctx.t("The old Flutter text list is kept as a backup."),
      done: ctx.t("Undone: the Flutter text list is back as it was before the update."), recheck: ["flutter"] });
  }
  // The rules run kept a backup (also of a run with a refused value: what it wrote can still be taken back), so
  // the regional card offers Undo of that run; the files it created go too (plan 9.8).
  const regionalRun = data.kind === "regional" ? backupRunOf(outcome.json) : null;
  if (regionalRun) {
    // The Undo writes back the regional files this run wrote; a run that kept a backup wrote something, so an
    // empty ticked list (unticked since) declares every language rather than none.
    offerRegionalUndo(ctx, project, regionalRun, Array.isArray(writesLocales) && writesLocales.length ? writesLocales : "all");
  }
  // A paused run is shown by the screen's paused bar (with Resume and Stop), so this tab adds no result
  // card of its own: the same fact twice would be repeated text. The counts are read again, since the
  // texts finished before the pause are written.
  if (outcome.reason === "paused") {
    ctx.requestCheck("flutter", "translate tab run paused");
    ctx.requestCheck("engines", "translate tab run paused");
    ctx.refresh();
    return;
  }
  // A refused start has the tool's own plain sentence; a run that failed says why only in its log
  // (its summary can quote the command's raw last line).
  const refused = outcome.reason === "busy" || outcome.reason === "no_tool" || outcome.reason === "disabled";
  // Owner report (contacts): a refusal of a row's one-language run belongs on that row, where the click was made. A
  // refused start, or a run the tool refused with a named cause (changes not allowed, Ollama not running), goes on the
  // row's result line with the cause's own fix; the run panel's card is kept for runs that ran.
  if (data.kind === "translate" && data.only && (refused || (!outcome.ok && outcome.cause && outcome.reason !== "cancel"))) {
    tableRowRun(ctx, locales[0], outcome);
    // Fix (hardening): the failure line replaced the row's line of duplicates removed before the run failed, and its
    // Undo with it. The row now says both, and the removal keeps its Undo.
    keepFixesWithFailure(ctx, fixedFromCauses(outcome.causes).filter((f) => f.locale === locales[0]), project);
    ctx.requestCheck("flutter", "translate tab run ended");
    ctx.requestCheck("engines", "translate tab run ended");
    ctx.refresh();
    return;
  }
  const ended: Ended = { kind: data.kind, previous: ctx.check("flutter")?.at ?? null, ok: outcome.ok, stopped: outcome.reason === "cancel",
    line: refused ? outcome.summary : "", log: outcome.log ?? null, refusals: outcome.refusals, enginesAt: ctx.check("engines")?.at ?? null, endedAt: outcome.endedAt,
    locales, before,
    // A refused load is worded from its numbers (causeViews); a stop the person asked for needs no cause.
    ...(outcome.cause && !outcome.refusals && outcome.reason !== "cancel" ? { cause: outcome.cause } : {}) };
  // Nothing ran at all: there is nothing to count, only the reason to show.
  // W6: a start refused because another model run goes carries its cause (what is running, what to do, Show It), so
  // the card says it through the cause alone: the summary is the same two sentences, and shown too it said them twice.
  // Attention, not a failure: nothing is wrong, the card waits for the other run.
  const modelBusy = refused && outcome.cause?.code === "model_busy";
  if (modelBusy) {
    ended.view = { kind: data.kind, level: "attention", phase: "failed", written: 0, left: 0, line: "", log: null, logRef: null, fixInLine: true };
  } else if (refused) {
    ended.view = { kind: data.kind, level: "problem", phase: "failed", written: 0, left: 0, line: outcome.summary, log: null, logRef: null };
  }
  ctx.memory.ended = ended;
  // The run service asks for the project check; this tab's own facts are asked for here.
  ctx.requestCheck("flutter", "translate tab run ended");
  // The run unloaded its model: the memory warning is measured again.
  ctx.requestCheck("engines", "translate tab run ended");
  ctx.refresh();
}

/**
 * Tick only one language and note it as handed over (Problems > Translate These, and the regional Translate
 * <language> fix). Selection only: nothing starts.
 */
function selectOnly(ctx: TabContext, locale: string): void {
  const seq = ((ctx.memory.focus as { seq: number } | undefined)?.seq || 0) + 1;
  ctx.memory.focus = { locale, seq };
  // Applied by languageRows, which knows the real locales (the rows may not exist yet).
  ctx.memory.focusOnly = locale;
  // A language chosen from outside is shown, not hidden in a collapsed list or a stale preview pick.
  pickedKeys(ctx).clear();
}

export const controller: TabController = {
  id: "translate",
  section: "run",
  // The prerequisite check comes first: without Python nothing else can run (plan 4A.2).
  // The review check says whether the project may be written at all. projconf names the found text list
  // place and the translation file patterns; settings carries the registry entry (background runs, read-only
  // here); git counts the changed translation files the last-run card offers to review on Finish (item 14).
  // holding: texts a stopped run left unsaved, with the card that saves them.
  checks: ["prereq", "project", "engines", "flutter", "review", "projconf", "settings", "pc", "git", "history", "holding", "readiness"],
  // The waiting-text count in the headline comes from the flutter check, and the header is the only place its
  // time shows, so the header must speak for that check and not for "project". A project with no translation
  // files, or English only, has no such count: its card says what the project check found. Before the first count
  // ends, the languages listed come from the project check too.
  // Fix: the header said "Not checked yet" until the count had run once, although the project had been checked.
  freshness: (ctx) => {
    const why = unavailableReason(ctx);
    const uncounted = !ctx.check("flutter") && !!ctx.check("project");
    return why === "no_files" || why === "only_english" || uncounted ? "project" : "flutter";
  },
  controls: [
    { fn: "run.dry_run", label: "Preview Texts", gate: "read" },
    { fn: "run.real", label: "Translate Texts", gate: "model" },
    // A few texts in every language, nothing saved (tryTexts.ts).
    { fn: "try", label: "Try Texts", gate: "model" },
    { fn: "variants", label: "Create Regional Varieties", gate: "write" },
    // WS27 Design 8a: the Regional differences card fills itself from this read-only command.
    { fn: "variety_preview", label: "Regional differences", gate: "auto" },
    { fn: "manifest.check", label: "Flutter text list status", gate: "auto" },
    { fn: "manifest.dry_run", label: "Flutter text list differences", gate: "auto" },
    { fn: "manifest.write", label: "Update Flutter Text List", gate: "write" },
    { fn: "engines.status", label: "Engine checklist", gate: "auto" },
    { fn: "projects.approve", label: "Allow Changes", gate: "write" },
    // Owner bug report (contacts): a skipped language's file that lists a text twice, fixed on its row.
    { fn: "duplicate_keys", label: "Remove Duplicate Texts", gate: "write" },
    // Owner bug report (contacts): a skipped language's file left with git conflict markers, fixed on its row.
    { fn: "resolve_conflict", label: "Resolve Conflict", gate: "write" },
    // The holding card: its status fills itself; each button is that card's fix.
    { fn: "holding", label: "Texts waiting to be saved", gate: "auto" },
    // The readiness line above the Translate button fills itself from this read-only command (no translation, no model).
    { fn: "readiness", label: "Translation readiness", gate: "auto" },
    { fn: "holding.write", label: "Save Them Now", gate: "write" },
    { fn: "holding.set_aside", label: "Set Aside and Start Fresh", gate: "write" },
    // W3: the blocked steps offer the Engine tab's own operations in place: Use {model} (and Use {model} Instead)
    // and Download {model}, {size}, whose click is the go-ahead for that download (owner decision D6).
    { fn: "engines.make_default", label: "Use This Model", gate: "write" },
    { fn: "engines.pull", label: "Download Model", gate: "download" },
    // W9: Overview's language table and Progress over time, and a row's Export of that one language's report.
    { fn: "health", label: "Language table", gate: "auto" },
    { fn: "report", label: "Export", gate: "write" },
    // Moved off this tab (UI plan 4.4, items 6a, 6b and 35): the background helper (daemon.serve) to Setup >
    // Settings, the project choices (projconf.change, settings.set) to Setup > Languages, and the background-run
    // switch (projects.set_active) to Setup > Projects; this tab shows that switch read-only with a link.
  ],
  state: (ctx) => translateState(ctx),
  // The number of texts waiting; none when everything is translated or not yet counted.
  count: (ctx) => languageRows(ctx).reduce((sum, r) => sum + r.total, 0) || null,
  // Fix: with translation runs off, or a project that is never written, the sidebar asked for attention that
  // nothing could clear. The count stays; the level is none.
  level: (ctx) => (ctx.translation && approvalState(ctx) !== "read_only" && languageRows(ctx).some((r) => r.total > 0)
    ? "attention" : null),
  // The languages that count covers (rows with texts to do), for the sidebar's "in {k} languages".
  countLanguages: (ctx) => languageRows(ctx).filter((r) => r.total > 0).length || null,
  // W4: the sidebar's play icon (nothing blocks) or the first blocked step's words on the Translate row.
  gate: (ctx) => translateGate(ctx),
  /**
   * The card that owns each control, so its run bar, failure and question open beside the clicked
   * button instead of at the top of the screen. The approval button's one-click key maps to the
   * approval line; the project choices share one card.
   */
  anchor: (op, args) => {
    switch (op) {
      case "translate":
      case "pickText":
      case "allLanguages":
        return "translate";
      case "regional":
      case "regionalAddFound":
      case "regionalSetUpFolder":
        return "regional";
      case "manifest":
      case "manifestFolder":
      case "manifestTemplate":
      case "manifestReset":
        return "list";
      case "regionalTick":
      case "varietyFix":
      case "adapt":
        return VARIETY_ANCHOR;
      case "varietyPick":
      case "varietyMore":
        return "differences";
      case "approveProject":
        return "approval";
      case "menu":
      case "translateOnly":
      case "translateLanguage": {
        // W9: a table row's question, run bar (Export) and result open under that row.
        const locale = (args as { locale?: unknown } | null)?.locale;
        return typeof locale === "string" ? "lang:" + locale : null;
      }
      case "oneClick":
        // `args` is the one-click key; the approval button's key starts with "approval". Update Flutter Text
        // List and the list's Undo report in the list card.
        if (typeof args !== "string") {
          return null;
        }
        // Save Them Now, Set Aside and Start Fresh and the saving's Undo report in the holding card.
        if (args === HOLDING_WRITE_KEY || args === HOLDING_ASIDE_KEY || args === undoKey(HOLDING_ANCHOR)) {
          return HOLDING_ANCHOR;
        }
        // W8: the Translate button's one click reports where its question did (its run bar and refusals). W9: so does a
        // row's Translate Only {language}: its run goes to the run panel, and a refusal is the same result card.
        if (args === TRANSLATE_KEY || args.startsWith(ONLY_KEY_PREFIX)) {
          return "translate";
        }
        if (args === MANIFEST_KEY || args === undoKey(LIST_CARD)) {
          return LIST_CARD;
        }
        // W7: Undo This Run reports in the run panel.
        if (args === undoKey(PANEL_CARD)) {
          return PANEL_CARD;
        }
        // Create Regional, Remake and Replace With Rules, and their Undo, report in the regional card.
        if (args === REGIONAL_KEY || args === undoKey(VARIETY_ANCHOR) || args.startsWith(VARIETY_KEY_PREFIX)) {
          return VARIETY_ANCHOR;
        }
        // W3: Use {model} and Download {model} report under the blocked step that offered them.
        if (args.startsWith(MODEL_KEY_PREFIX)) {
          return ENGINE_ANCHOR;
        }
        // Remove Duplicate Texts and its Undo report on the language's row; a key without a language on the run panel.
        if (args.startsWith(REMOVE_DUPLICATES_KEY_PREFIX)) {
          const locale = removeDuplicatesLocale(args);
          return locale ? "lang:" + locale : PANEL_CARD;
        }
        // Resolve Conflict reports on the language's row too, the same place its button was.
        if (args.startsWith(RESOLVE_CONFLICT_KEY_PREFIX)) {
          const locale = resolveConflictLocale(args);
          return locale ? "lang:" + locale : PANEL_CARD;
        }
        // Fix and Translate starts a translation, so it reports where the Translate button does.
        if (args.startsWith(FIX_LISTS_KEY_PREFIX)) {
          return "translate";
        }
        if (args.startsWith(undoKey("lang:"))) {
          return args.slice("undo:".length);
        }
        return args.startsWith("approval") ? "approval" : null;
      default:
        // "Try {count} Texts" (tryTexts.ts) has its own card.
        return tryAnchor(op);
    }
  },
  handle: async (op, args, ctx) => {
    if (isTryOp(op)) {
      tryHandle(op, args, ctx, "translate");
      return;
    }
    const item = (args as { item?: unknown } | null)?.item;
    if (op === "translateOnly" || op === "translateLanguage" || (op === "menu" && item === "translate_missing")) {
      // W9: Translate Only {language} of a table row, sent as an op only when the button had no one-click token (the
      // gear option "Ask before every file change", a paused run, an older host): the inline question asks first.
      // Overview's own handler would hand the language over to this tab, which is the tab itself now.
      askOnly(ctx, (args as { locale?: unknown } | null)?.locale);
    } else if (op === "menu" && MOVED_TO_PROBLEMS.includes(item as MenuItem)) {
      // W9: a stale screen's repair or cleanup item: those run on Problems now, so nothing runs here; the redraw ends
      // the click and the row's Fix {n} in Problems is the way there.
      ctx.refresh();
    } else if (TABLE_OPS.includes(op)) {
      // W9: the language table's other ops are Overview's actions, run with this tab's context (its memory keys do
      // not meet this tab's), so their result lines and run bars belong to the home.
      await overview.handle(op, args, ctx);
    } else if (op === "allLanguages") {
      // Translate All Languages beside the handed-over language's note: back to every language of the project.
      // The per-language ticks are gone (UI plan 4.4b), so this is the one way out of a one-language run.
      delete ctx.memory.focus;
      unticked(ctx).clear();
      ctx.refresh();
    } else if (op === "fixBroken") {
      // Fix {n} Broken Texts on a language row (UI plan 4.4b): Problems opens filtered to that language's
      // broken texts, through the shared focus hand-over. Nothing is written or started by this click.
      const locale = (args as { locale?: unknown } | null)?.locale;
      if (typeof locale === "string" && languageRows(ctx).some((r) => r.locale === locale && r.broken > 0) && ctx.open) {
        ctx.open("problems", { locale, severity: "broken" });
      } else {
        // A stale row (fixed meanwhile) or a host without hand-over: the redraw shows the current counts.
        ctx.refresh();
      }
    } else if (op === "reviewStricter") {
      // Review Them beside "{n} translations fail a newer check": Review opens on that group, where Redo, Approve and
      // Edit clear each one. Nothing is written or started by this click. Without hand-over the redraw ends it.
      // whole: Review drops an earlier language filter, every-project scope and narrowing for this hand-over, so the
      // group shows the same texts the home counted (code review fix: it could open empty or with another number).
      if (stricterCount(ctx) > 0 && ctx.open) {
        ctx.open("review", { chip: "stricter", whole: true });
      }
      ctx.refresh();
    } else if (op === "regionalTick") {
      // Ticked is the default, so only the unticked regional languages are remembered.
      const { locale, on } = (args || {}) as { locale?: unknown; on?: unknown };
      if (typeof locale === "string") {
        const off = (ctx.memory.regionalOff as Set<string> | undefined) || new Set<string>();
        ctx.memory.regionalOff = off;
        if (on) {
          off.delete(locale);
        } else {
          off.add(locale);
        }
      }
      ctx.refresh();
    } else if (op === "regionalAddFound") {
      await addFoundRegional(ctx);
    } else if (op === "regionalSetUpFolder") {
      await setUpFoundFolder(args, ctx);
    } else if (op === "manifestFolder" || op === "manifestTemplate") {
      // The shared store (manifestPlace.ts): the same choice Setup > Languages shows and changes.
      // A new choice is checked at once, so the card that asked for it clears without another click.
      if (await pickManifestPlace(ctx, op === "manifestFolder")) {
        ctx.requestCheck("flutter", "text list place chosen");
      }
      ctx.refresh();
    } else if (op === "manifestReset") {
      // Back to letting the tool find the folder and the file (the store both tabs read).
      resetManifestPlace(ctx);
      ctx.requestCheck("flutter", "text list place reset");
      ctx.refresh();
    } else if (op === "preview") {
      ctx.memory.preview = !ctx.memory.preview;
      ctx.refresh();
    } else if (op === "pickText") {
      // Tick or untick one text of the preview; only an ID the preview shows is kept.
      const { key, on } = (args || {}) as { key?: unknown; on?: unknown };
      if (typeof key === "string") {
        const shown = previewRows(ctx, languageRows(ctx)).rows.some((r) => r.key === key);
        if (on && shown) {
          pickedKeys(ctx).add(key);
        } else {
          pickedKeys(ctx).delete(key);
        }
      }
      ctx.refresh();
    } else if (op === "helperRestart") {
      // Restart Background Helper from the readiness line: a helper that refuses every job as an AI agent session, runs
      // older tool files or does not answer is replaced by one started from this window's clean environment. With a job
      // running the first press only says so (the line shows the note); the second press restarts anyway.
      const warned = ctx.memory.readyRestartWarned === true;
      const outcome = await helperRestart(ctx, warned);
      ctx.memory.readyRestartWarned = outcome === "busy";
      ctx.refresh();
    } else if (op === "translate") {
      askTranslate(ctx);
    } else if (op === "regional") {
      // Create Regional is a one-click token now (regionalWrite); a plain op is not a click and writes nothing.
      regionalOpLine(ctx);
    } else if (op === "varietyFix") {
      // A regional note's fix; Translate <language> hands the language to the Translate card's own question.
      // Remake and Replace With Rules write on their one-click token; their op only says to click again.
      await handleVarietyFix(args, ctx, { translateLanguage: (locale) => {
        // Fix: with the engine not ready this narrowed the next run and only redrew, so the button looked dead.
        // The regional card now says why, with the fix, and nothing is narrowed.
        if (translateRefusal(ctx, locale)) {
          ctx.memory.varietyRefused = locale;
          ctx.refresh();
          return;
        }
        delete ctx.memory.varietyRefused;
        selectOnly(ctx, locale);
        askTranslate(ctx);
      }, staleClick: () => regionalOpLine(ctx) });
    } else if (op === "adapt") {
      askAdapt(ctx);
    } else if (op === "varietyPick") {
      pickVariety(args, ctx);
    } else if (op === "varietyMore") {
      await moreVarietyRows(args, ctx);
    } else if (op === "manifest") {
      // The update is a one-click token now (manifestUpdate); a plain op is not a click and writes nothing.
      // It comes only from a screen that had no token, so the result line says to click again.
      manifestOpLine(ctx);
    } else if (op === "approveProject") {
      // An op is not a click (ctx.clicked is false), so it never changes the approval: only the
      // button's one-click token does. The screen sends the op only when it had no token (the folder
      // is not known yet), so the line under the button says why instead of the button looking dead.
      delete ctx.memory.approvalDone;
      // Fix (review): an earlier failed run's Open Log must not stand beside this unrelated line.
      delete ctx.memory.approvalLogRef;
      ctx.memory.approvalError = approvalOpLine(ctx);
      ctx.refresh();
    } else {
      ctx.refresh();
    }
  },
  confirm: async (_confirmId, ctx) => {
    // "Try {count} Texts" writes nothing, so no approval is asked; only its own click carries its data.
    const tried = ctx.confirmData();
    if (ctx.clicked && isTryPending(tried)) {
      await tryConfirm(tried, ctx);
      return;
    }
    const data = ctx.confirmData() as ConfirmData | null;
    // Only a redeemed click carries data; anything else runs nothing.
    if (!ctx.clicked || !data) {
      ctx.refresh();
      return;
    }
    // The list card's Undo (screens/undo.ts). Undo is a write too, so the approval is checked by the tool.
    if (isUndoData(data)) {
      await runUndo(ctx, data);
      // Undone: the list or the regional texts are back as before, so the result card's line no longer holds.
      const endedKind = (ctx.memory.ended as Ended | undefined)?.kind;
      if (undoLine(ctx, data.card)?.tone === "ok" && ((data.card === LIST_CARD && endedKind === "manifest")
        || (data.card === VARIETY_ANCHOR && endedKind === "regional") || (data.card === PANEL_CARD && endedKind === "translate"))) {
        delete ctx.memory.ended;
        ctx.refresh();
      }
      return;
    }
    // The holding card's fixes check the approval themselves and answer in that card.
    if (isHoldingData(data)) {
      await runHoldingFix(ctx, data);
      return;
    }
    // Remove Duplicate Texts (owner bug report, contacts): the file of a skipped language, fixed in place.
    if (isRemoveDuplicates(data)) {
      await removeDuplicatesHere(ctx, data);
      return;
    }
    // Resolve Conflict (owner bug report, contacts): the same fix for a language file with git conflict markers.
    if (isResolveConflict(data)) {
      await resolveConflictHere(ctx, data);
      return;
    }
    // Fix and Translate: the languages a run left out because of a language list the tool cannot change.
    if (isFixLists(data)) {
      await fixListsHere(ctx, data);
      return;
    }
    if (data.kind === "approve") {
      await approve(ctx, data.name, data.allow);
      return;
    }
    // W3: a blocked step's Use {model} or Download {model}. Neither writes the project, so no approval is asked.
    if (data.kind === "useModel" || data.kind === "downloadModel") {
      await modelFix(ctx, data);
      return;
    }
    // WS27: a regional fix's run; the approval is checked again at the click like every write.
    if (data.kind === "variety") {
      if (approvalState(ctx) !== "ok_or_unknown") {
        ctx.refresh();
        return;
      }
      await startVarietyRun(ctx, data);
      return;
    }
    // Checked again at the click: the confirm bar may have been open while the approval changed.
    const state = approvalState(ctx);
    if (state !== "ok_or_unknown") {
      const line = approvalRefusal(ctx, state);
      // Shown as a start that was refused, so the click ends in something visible.
      ctx.memory.ended = { kind: data.kind, previous: null, ok: false, stopped: false, line, log: null, locales: [], before: 0,
        // Read-only is a plain fact with nothing to clear, so the card is neutral, not a warning.
        view: { kind: data.kind, level: state === "read_only" ? "neutral" : "attention", phase: "failed", written: 0, left: 0, line, log: null, logRef: null,
          fixInLine: true } } as Ended;
      ctx.refresh();
      return;
    }
    await startRun(ctx, data);
  },
  /**
   * Land with one language chosen (Problems > Translate These hands over its locale). Selection only:
   * it ticks that language and unticks the rest, and never opens a confirm bar or starts a run, so the
   * go-ahead rule still decides every run. The value comes from another tab, so only a short plain
   * string is kept; a language the project does not have is dropped when the rows are built.
   */
  focus(args, ctx) {
    const locale = (args as { locale?: unknown } | null)?.locale;
    if (typeof locale === "string" && locale.length > 0 && locale.length <= 32) {
      selectOnly(ctx, locale);
    }
    ctx.refresh();
  },
};
