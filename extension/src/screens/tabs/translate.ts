/*
 * Translate > Translate (UI plan 4.4, 4.4b, 4.4c, 4.8; work items 8, 16 and 21): what is missing per
 * language, the one button that translates, the languages and the model as read-only lines (each with the
 * button that changes it on its Setup page), the last run, then regional English (spelling rules, no
 * model), the Flutter text list and the engine as folds.
 *
 * Moved away (UI plan 4.4, items 6a, 6b and 16): the language ticks (the languages are chosen on Setup >
 * Languages), the project choices (Setup > Languages), the background helper (Setup > Settings), and the
 * per-run model pick and "Try a small batch first" (one model setting on Setup > Engine; trials and the
 * preview-only batch on Setup > Compare Models).
 *
 * Rules:
 *   - the tab fills itself from read-only checks; there is no Check button and nothing to type;
 *   - a translation run starts only from the click on its confirm bar, which is the one place the
 *     owner go-ahead can be handed on, and only to that child (the run service enforces it);
 *   - the engine checklist, the languages, regional English and the text list are separate parts; one
 *     failing or finishing never hides another;
 *   - while the project's changes are not approved, the headline offers Allow Changes and no button
 *     that writes the project is shown (screens/approval.ts);
 *   - the screen gets data (numbers, codes, names); its sentences come from translate.en.json. Only
 *     confirm bars and refusal lines are written here.
 *
 * The run card narrows one run only by the texts ticked in the preview (run --key), and by the one language
 * another tab handed over (Problems > Translate These). Both live in tab memory, are checked again at the
 * click, and reach the command only through runArgs().
 *
 * No vscode import.
 */
import { CheckResult, EnginesStatus, ProjectCheck, ProjectConfig } from "../../checks/types";
import { GitData, classify } from "../../git/finishModel";
import { LanguagePlan, PlannedText, RegionalFacts, TranslateFacts } from "../../checks/kinds/flutter";
import { ApprovalState, ApprovalSwitch, approvalOpLine, approvalRefusal, approvalState, approvalStaleFor, approvalSwitch,
  changeApproval } from "../approval";
import { CauseCard, CauseText, ScreenFix, causeCard, outcomeCard, screenFix } from "../../causes";
import { Cause, Refusal, appsPart } from "../../progressLine";
import { START_OLLAMA_OP, ollamaUpSince } from "../ollamaStart";
import { TabContext, TabController } from "../tab";
import { UndoData, UndoLine, backupRunOf, clearUndo, isUndoData, offerUndo, runUndo, undoKey, undoLine } from "../undo";
import { projectEntry } from "./projectSettings";
import { runBeforeSteps } from "./afterRunSteps";
import { foundManifestPlace, manifestPlace, pickManifestPlace, resetManifestPlace } from "./manifestPlace";
import { StatusLevel } from "../status";
import { stepped } from "../steps";
import { VARIETY_ANCHOR, VARIETY_KEY_PREFIX, VarietiesView, VarietyRunData, askAdapt, handleVarietyFix, moreVarietyRows, offerRegionalUndo, pickVariety, startVarietyRun,
  varietiesView, varietyTags, varietyWrites } from "./translateVarieties";

/** Preview rows shown in all. */
const PREVIEW_SHOWN = 20;

/** The engine card's run slot (data-anchor): Start Ollama's progress and result show in that card. */
export const ENGINE_ANCHOR = "engine";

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
  /** The refusal's own line already says what to do, so the card adds no general retry sentence. */
  fixInLine?: true;
  /** Why models were not loaded; the card words each with its fix. Absent or empty for any other ending. */
  causes?: CauseView[];
  /** Why the run failed, stopped early or wrote nothing, with its fix; absent when `causes` says it. */
  cause?: CauseCard;
}

/** The tab's view model. */
export interface TranslateState {
  status: "not_checked" | "unavailable" | "failed" | "ready";
  unavailable: "no_folder" | "no_python" | "old_python" | "no_tool" | "no_files" | "only_english" | null;
  /** Set when the languages could not be counted. The command's own words stay in the log. */
  error: LogView | null;
  checkedAt: string | null;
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
  languages: LanguageRow[];
  /** Texts waiting in all languages, and in the ticked ones. */
  total: number;
  selected: { texts: number; languages: number };
  // `key` is the text's ID (sent back when its box is ticked); `picked` is whether its box is ticked.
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
  regional: (Omit<RegionalFacts, "varieties"> & { names: Record<string, string>; off: string[]; otherLanguages?: boolean }) | null;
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
  manifestError: LogView | null;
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
}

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
  | { kind: "translate"; locales: string[]; total: number; narrow: RunNarrow }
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
  | UndoData;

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
  return classify(git.entries, config.detected.resources).translation.length;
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
    const left = ended.kind === "translate" ? rows.filter((r) => inRun.has(r.locale)).reduce((n, r) => n + r.total, 0) : 0;
    const level: StatusLevel = phase === "failed" ? "problem" : phase === "stopped" || left > 0 ? "attention" : "ok";
    view = { ...base, phase, left, written: Math.max(0, ended.before - left), level };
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

/** The whole view model. */
export function translateState(ctx: TabContext): TranslateState {
  const check = ctx.check<TranslateFacts>("flutter");
  const facts = dataOf(check);
  const rows = languageRows(ctx);
  const picked = selection(rows);
  const unavailable = unavailableReason(ctx);
  // The languages could not be counted: the check failed, or the planning command did.
  const uncounted = !!check && (!check.ok || !!facts?.planError);
  const log = check && !check.ok ? check.error?.log : facts?.planLog;
  const status: TranslateState["status"] = unavailable ? "unavailable" : !check ? "not_checked" : uncounted ? "failed" : "ready";
  const names = languageNames(ctx);
  const sw = approvalSwitch(ctx, (allow, name): ConfirmData => ({ kind: "approve", name, allow }));
  dropOutdatedApprovalDone(ctx, sw);
  const result = currentResult(ctx, resultView(ctx, rows));
  return {
    status, unavailable,
    // Fix: the command's last line ("no model chosen for de") was drawn on the card; only the log is sent.
    error: uncounted ? logView(ctx, log, check && !check.ok ? check.error?.cause : facts?.planCause, "cause:count") : null,
    checkedAt: check ? (check.ok ? check.at : check.lastGood?.at || null) : null,
    translation: ctx.translation,
    approval: approvalState(ctx),
    // A click with an outdated token changed nothing: the line under the button says so (no dead click).
    approvalError: sw?.stale ? (sw.allowed ? "" : approvalStaleFor(ctx, false)) : (ctx.memory.approvalError as string | undefined) || "",
    // An outdated click on a project that is allowed: nothing to fix, so it is plain information, not an error.
    approvalNote: sw?.stale && sw.allowed ? approvalStaleFor(ctx, true) : "",
    approvalLogRef: sw?.stale ? null : (ctx.memory.approvalLogRef as string | undefined) ?? null,
    approvalDone: sw?.stale ? "" : (ctx.memory.approvalDone as string | undefined) || "",
    approvalSwitch: sw,
    engine: engineView(ctx, rows, result),
    languages: rows,
    focus: focusView(ctx, rows),
    total: rows.reduce((n, r) => n + r.total, 0),
    selected: { texts: picked.texts, languages: picked.locales.length },
    preview: previewRows(ctx, rows),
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
      ...(varietyTags(facts).region.length || varietyTags(facts).script.length ? { otherLanguages: true } : {}) } : null,
    varieties: varietiesView(ctx),
    varietyRefusal: varietyRefusal(ctx),
    regionalError: facts?.regionalError ? logView(ctx, facts.regionalLog, facts.regionalCause, "cause:regional") : null,
    manifest: facts?.manifest ? { stale: facts.manifest.stale, differences: differences(ctx, facts.manifest.differences) } : null,
    manifestError: facts?.manifestError ? logView(ctx, facts.manifestLog, facts.manifestCause, "cause:manifest") : null,
    manifestPlace: { folder: manifestPlace(ctx).folder, template: manifestPlace(ctx).template, canPick: !!ctx.pickFile,
      found: foundManifestPlace(dataOf(ctx.check<ProjectConfig>("projconf"))) },
    manifestUpdate: manifestUpdate(ctx),
    listUndo: undoLine(ctx, LIST_CARD),
    regionalWrite: regionalWrite(ctx),
    regionalUndo: undoLine(ctx, VARIETY_ANCHOR),
  };
}

/** A count with the language's thousands separators. */
function n(value: number): string {
  return value.toLocaleString("en-US");
}

/** Ask before translating: the click on this bar is the go-ahead for that one run. */
function askTranslate(ctx: TabContext): void {
  const rows = languageRows(ctx);
  const picked = selection(rows);
  const engine = engineReadiness(ctx, rows);
  // The screen disables or leaves out the button in these cases; a stale click still gets a visible redraw
  // (for the approval, the redraw is what shows the Allow Changes line).
  // A failed count is refused too: the rows then hold the last good check's old numbers.
  const flutter = ctx.check<TranslateFacts>("flutter");
  const uncounted = !!flutter && (!flutter.ok || !!flutter.data?.planError);
  if (!ctx.translation || !picked.texts || engine.items.length || uncounted || approvalState(ctx) !== "ok_or_unknown") {
    ctx.refresh();
    return;
  }
  // The model is named once, on the model line, so the question does not repeat it.
  const narrow = runNarrow(ctx);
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
  // Free graphics memory is read again as the question opens, so the warning above it is current.
  ctx.requestCheck("engines", "translate asked");
  const action = count === 1 ? ctx.t("Translate 1 Text") : ctx.t("Translate {count} Texts", args);
  const data: ConfirmData = { kind: "translate", locales: picked.locales, total: picked.texts, narrow };
  ctx.askConfirm({ text, action, data });
}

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
async function startRun(ctx: TabContext, data: Exclude<ConfirmData, { kind: "approve" } | VarietyRunData | UndoData>): Promise<void> {
  // The steps before translation, then the run: once Stop ended the steps, no translation starts (steps.ts).
  ctx = stepped(ctx);
  const facts = dataOf(ctx.check<TranslateFacts>("flutter"));
  if (!facts) {
    ctx.refresh();
    return;
  }
  let locales: string[] = [];
  let before = 0;
  let label: string;
  let args: string[];
  // The tool's progress names a language by its code; the run bar says the language's name.
  const names = languageNames(ctx);
  if (data.kind === "translate") {
    const rows = languageRows(ctx);
    const picked = selection(rows);
    // The ticks or counts moved while the bar was open: ask again about what would really run.
    // The ticked texts count too: the bar named what they were when it opened.
    if (picked.texts !== data.total || picked.locales.join() !== data.locales.join()
      || JSON.stringify(runNarrow(ctx)) !== JSON.stringify(data.narrow)) {
      askTranslate(ctx);
      return;
    }
    // The engine stopped while the bar was open: the checklist says what to do.
    if (engineReadiness(ctx, rows).items.length) {
      ctx.refresh();
      return;
    }
    locales = picked.locales;
    before = picked.texts;
    label = ctx.t("Translating {count} texts", { count: n(before) });
    // The narrowing is read again here: the bar may have been open while the engine or the list changed.
    args = runArgs(facts.project, locales, runNarrow(ctx));
  } else if (data.kind === "regional") {
    label = varietyTags(facts).region.length + varietyTags(facts).script.length ? ctx.t("Writing regional versions") : ctx.t("Writing regional English");
    before = regionalWrites(facts);
    // Fix: every regional language was always written. --locale limits the run to the ticked ones; it is
    // left out when all are ticked, so an untouched card runs the same command as before.
    const ticked = regionalTicked(ctx);
    // The click was for the languages ticked when its token was issued; a tick changed since writes nothing.
    if (!ticked.length || ticked.join() !== data.ticked.join()) {
      ctx.refresh();
      return;
    }
    // --json: the tool answers with the backup run that undoes this run (variants-run.v1 backup_run).
    args = ["variants", facts.project, ...(ticked.length < regionalLocales(facts).length ? ticked.flatMap((l) => ["--locale", l]) : []), "--json"];
    // A new run replaces the card's Undo: the newest write is the one to take back.
    clearUndo(ctx, VARIETY_ANCHOR);
  } else {
    label = ctx.t("Updating the Flutter text list");
    // A folder or file picked by hand goes to the tool as --arb-dir / --template (absolute, so it wins
    // over the project's own l10n.yaml); without a choice the tool finds both itself.
    const place = manifestPlace(ctx);
    // The click was for the folder and file the button showed; a choice changed since then writes nothing.
    if (place.folder !== data.folder || place.template !== data.template) {
      ctx.refresh();
      return;
    }
    // --json: the tool answers with the backup run that undoes this write (manifest-check.v1 backup_run).
    args = ["manifest", facts.project, ...(place.folder ? ["--arb-dir", place.folder] : []),
      ...(place.template ? ["--template", place.template] : []), "--json"];
    // A new update replaces the card's Undo: the newest write is the one to take back.
    clearUndo(ctx, LIST_CARD);
  }
  // Work item 18b: the project's steps set to run before a translation run go first. A failed one stops the run here,
  // shown as this card's failed result (with its log), so translating old text never happens silently. Regional
  // writes too (fix: they skipped the before steps, so regional files were made from texts the steps had not
  // fetched yet). The text list update is not a translation run, so no step runs before it.
  if (data.kind === "translate" || data.kind === "regional") {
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
  const outcome = await ctx.run({ label, script: "translate", args, ownerGo: data.kind === "translate", repeat: "confirm", writesProject: true, writesLocales,
    log: "always", resultInTab: true, ownFix: true, itemName: (item) => names.get(item) || item });
  if (data.kind === "translate") {
    // Fix: a refused start (another run is under way) left its languages marked "in this run";
    // the marks go back to what the run under way had.
    ctx.memory.running = outcome.reason === "busy" ? underWay : undefined;
    // Ticked texts that went are done: they would otherwise narrow the next run by surprise.
    // A refused start keeps them, since nothing ran.
    // A model that was not loaded keeps them too: the retry after the fix must run the same texts, not every text.
    // A run blocked by a stopped Ollama keeps them as well: Run Again must repeat that same run.
    if (outcome.reason !== "busy" && outcome.reason !== "no_tool" && outcome.reason !== "disabled" && !outcome.refusals
      && outcome.cause?.code !== "ollama_not_running") {
      pickedKeys(ctx).clear();
    }
  }
  // The update kept a backup: the list card offers Undo of exactly that run (plan 6b, screens/undo.ts).
  const backupRun = data.kind === "manifest" && outcome.ok ? backupRunOf(outcome.json) : null;
  if (backupRun) {
    offerUndo(ctx, LIST_CARD, { run: backupRun, project: facts.project,
      text: ctx.t("The old Flutter text list is kept as a backup."),
      done: ctx.t("Undone: the Flutter text list is back as it was before the update."), recheck: ["flutter"] });
  }
  // The rules run kept a backup (also of a run with a refused value: what it wrote can still be taken back), so
  // the regional card offers Undo of that run; the files it created go too (plan 9.8).
  const regionalRun = data.kind === "regional" ? backupRunOf(outcome.json) : null;
  if (regionalRun) {
    // The Undo writes back the regional files this run wrote; a run that kept a backup wrote something, so an
    // empty ticked list (unticked since) declares every language rather than none.
    offerRegionalUndo(ctx, facts.project, regionalRun, Array.isArray(writesLocales) && writesLocales.length ? writesLocales : "all");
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
  const ended: Ended = { kind: data.kind, previous: ctx.check("flutter")?.at ?? null, ok: outcome.ok, stopped: outcome.reason === "cancel",
    line: refused ? outcome.summary : "", log: outcome.log ?? null, refusals: outcome.refusals, enginesAt: ctx.check("engines")?.at ?? null, endedAt: outcome.endedAt,
    locales, before,
    // A refused load is worded from its numbers (causeViews); a stop the person asked for needs no cause.
    ...(outcome.cause && !outcome.refusals && outcome.reason !== "cancel" ? { cause: outcome.cause } : {}) };
  // Nothing ran at all: there is nothing to count, only the reason to show.
  if (refused) {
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
  checks: ["prereq", "project", "engines", "flutter", "review", "projconf", "settings", "pc", "git"],
  controls: [
    { fn: "run.dry_run", label: "Preview Texts", gate: "read" },
    { fn: "run.real", label: "Translate Texts", gate: "model" },
    { fn: "variants", label: "Create Regional Varieties", gate: "write" },
    // WS27 Design 8a: the Regional differences card fills itself from this read-only command.
    { fn: "variety_preview", label: "Regional differences", gate: "auto" },
    { fn: "manifest.check", label: "Flutter text list status", gate: "auto" },
    { fn: "manifest.dry_run", label: "Flutter text list differences", gate: "auto" },
    { fn: "manifest.write", label: "Update Flutter Text List", gate: "write" },
    { fn: "engines.status", label: "Engine checklist", gate: "auto" },
    { fn: "projects.approve", label: "Allow Changes", gate: "write" },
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
      case "oneClick":
        // `args` is the one-click key; the approval button's key starts with "approval". Update Flutter Text
        // List and the list's Undo report in the list card.
        if (typeof args !== "string") {
          return null;
        }
        if (args === MANIFEST_KEY || args === undoKey(LIST_CARD)) {
          return LIST_CARD;
        }
        // Create Regional, Remake and Replace With Rules, and their Undo, report in the regional card.
        if (args === REGIONAL_KEY || args === undoKey(VARIETY_ANCHOR) || args.startsWith(VARIETY_KEY_PREFIX)) {
          return VARIETY_ANCHOR;
        }
        return args.startsWith("approval") ? "approval" : null;
      default:
        return null;
    }
  },
  handle: async (op, args, ctx) => {
    if (op === "allLanguages") {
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
    } else if (op === "manifestFolder" || op === "manifestTemplate") {
      // The shared store (manifestPlace.ts): the same choice Setup > Languages shows and changes.
      await pickManifestPlace(ctx, op === "manifestFolder");
      ctx.refresh();
    } else if (op === "manifestReset") {
      // Back to letting the tool find the folder and the file (the store both tabs read).
      resetManifestPlace(ctx);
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
        || (data.card === VARIETY_ANCHOR && endedKind === "regional"))) {
        delete ctx.memory.ended;
        ctx.refresh();
      }
      return;
    }
    if (data.kind === "approve") {
      await approve(ctx, data.name, data.allow);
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
        view: { kind: data.kind, level: "attention", phase: "failed", written: 0, left: 0, line, log: null, logRef: null, fixInLine: true } } as Ended;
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
