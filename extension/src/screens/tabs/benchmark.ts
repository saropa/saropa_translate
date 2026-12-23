/*
 * Setup > Models (formerly Compare Models): "Which model should translate?". It sits in Setup right after Engine: the
 * Engine tab is the runtime, this tab is the model choice. The tab id stays "benchmark" so links and saved state keep
 * working.
 *
 * W4 (engine/model split): the model rows and their "..." menu, Use for One Language, sizes, the larger model's main
 * button, the upgrade card, the default-changed Undo and follow-ups, the Speed test, Model checks and About the model
 * list moved here from Setup > Engine. Their code stays in engines.ts and its helpers (one source of truth); this
 * controller hosts it: state() adds the Engine view as `engine`, and an op sent as "engine:<op>" (the prefix keeps
 * names such as "download" apart from this tab's own) is handled, anchored and confirmed by the Engine controller
 * with this tab's context, so its questions, run bars and Undo lines open in the cards drawn on this screen.
 *
 * The screen asks three things and has one blue button, Compare Models:
 *
 *   - Texts: the tool's 40 sample texts, or this project's texts.
 *   - Language: one picker. Sample texts: German unless changed (checks/kinds/bench.ts DEFAULT_LANGUAGE). This
 *     project's texts: all its languages unless one is picked.
 *   - Models: each once, grouped by whether it is really on this PC, with its size (benchmarkModels.ts). Only a
 *     downloaded model that can run now has a checkbox; the others have their download or the reason.
 *
 * Compare asks inline first and only that click starts a model:
 *   - sample texts: a preview (`bench_run ... --dry-run`, contacts nothing) counts the requests, the question names
 *     the number, and the click runs it with --i-said-run-it and the owner go-ahead. When the count cannot be read,
 *     no question appears and nothing can be started.
 *   - this project's texts: `run <project> --preview` once per ticked model (benchmarkTrial.ts), 20 texts of the
 *     picked language or a few of every language; each result has its own "Use These Translations" with a backup
 *     and Undo.
 *
 * Under Compare Models: "Compare with {model in use}", one other model against it on sample texts. Everything else
 * is under one closed "Advanced": setting variants, Rate Models in Every Language (the full-size test), earlier
 * results, rating meaning yourself, and the developer choices. Timing settings is the Speed section below
 * (benchmarkSpeed.ts). No vscode import.
 */
import * as path from "path";

import { causeCard } from "../../causes";
import { ADDED_FILE, BenchData, BenchFiles, BenchRun, BenchSize, CANDIDATE_IDS, DEFAULT_LANGUAGE, QUALITY_FILE, RATING_FILE,
  listedModel, modelName, parseTotal, realFiles, sheetsFolder } from "../../checks/kinds/bench";
import { EnginesData } from "../../checks/kinds/engines";
import { CheckResult, PrereqData } from "../../checks/types";
import { stamp } from "../../logFile";
import { ollamaBlocked } from "../ollamaStart";
import { RunOutcome } from "../runService";
import { plan, skipped, stepped } from "../steps";
import { TabContext, TabController } from "../tab";
import { fromReport, infoOf, pairedView } from "../ratingView";
import { UndoLine, clearUndo, isUndoData, offeredRun, offerUndo, runUndo, undoLine } from "../undo";
import { DownloadPending, Facts, ModelView, Note, SizeView, chosenModels, downloadRequest, enginesData, factsNow, inUseTag, modelCard,
  modelIdOf, modelViews, readyOf, runDownload, say, tagsOf, usable } from "./benchmarkModels";
import { ALL_LANGUAGES, ComparedModel, PREVIEW_SIZE, QUICK_CARD, TrialPending, askProjectCompare, isTrialPending, previewViews, projectLanguages,
  projectName, quickView, resultCard, trialAnchor, trialChoose, trialConfirm, trialHandle } from "./benchmarkTrial";
import { isTryOp, isTryPending, tryAnchor, tryConfirm, tryHandle, tryView } from "./tryTexts";
import { controller as enginesController, MODEL_CONTROLS } from "./engines";
import { handleLlamaOp, isLlamaPending, isLlamaTag, llamaOutcome, llamaStatus, llamaUseArgs, releaseLlamaModel, runLlamaPending,
  sizeQuality } from "./enginesLlamacpp";

/** The developer choices, each with the flag it becomes and the values offered (the first is the standard). */
export const DEV_LISTS = {
  modes: { flag: "--modes", values: ["raw", "tag", "sentinel", "native"] },
  outputs: { flag: "--outputs", values: ["plain", "structured"] },
  phases: { flag: "--phases", values: ["matrix", "full", "timing"] },
} as const;

export const DEV_PICKS = {
  slots: { flag: "--slots", values: ["1", "2", "4"] },
  numCtx: { flag: "--num-ctx", values: ["2048", "4096", "8192"] },
  port: { flag: "--port", values: ["11434", "11435", "11436"] },
  waitGpu: { flag: "--wait-gpu-minutes", values: ["30", "0", "10", "60"] },
  round: { flag: "--round", values: ["1", "2", "3", "4", "5"] },
  showPrompts: { flag: "--show-prompts", values: ["0", "1", "5"] },
} as const;

type ListKey = keyof typeof DEV_LISTS;
type PickKey = keyof typeof DEV_PICKS;

/** What the user chose; kept in the controller's memory. */
export interface Selection {
  textsFrom: "sample" | "project";
  /** The language picked for the sample texts; one a list does not offer falls back (languageOf). */
  language: string;
  /** The language picked for this project's texts; all of them unless one is picked. */
  projectLanguage: string;
  /** Small, except while a click that rates every language is counted or run (sized). */
  size: BenchSize;
  /** null: every listed model that can run, with its usual settings. */
  models: string[] | null;
  /**
   * Size rows ticked for Compare (`<model id>@<size code>`). Per compare only: a size here is passed to `bench_run
   * --quant` and never saved to any setting.
   */
  sizes: string[];
  /** Ticked developer values; an empty list means the standard. */
  lists: Record<ListKey, string[]>;
  languages: string[];
  picks: Partial<Record<PickKey, string>>;
  /** Test set file; "" is the standard set. */
  set: string;
  /** Contestant to "mode:output" for its full set; absent is the standard. */
  fullCombo: Record<string, string>;
}

/** What a confirm click of this file carries back (kept in the extension, never sent to the screen). */
type Pending =
  | { kind: "compare"; passes: string[][]; size: BenchSize }
  // "ratings" writes the report and previews the results import; "ratingsApply" is the click that stores them.
  | { kind: "sheets" | "report" | "rescore" | "ratings" | "ratingsApply"; run: string };

type Tool = "sheets" | "report" | "rescore" | "ratings";

/** The card of "Add Results to Models": its question, run bar, note and Undo open here, beside the button. */
const RATINGS_CARD = "ratings";

interface Memory {
  selection?: Selection;
  /** The results folder shown, by name; absent is the newest. */
  run?: string;
  note?: Note | null;
  /** The last counted choices, so a developer choice shows its count after a preview. */
  counted?: { signature: string; total: number };
  /** Raised each time another screen asks for "Compare with the model in use" to be shown. */
  openQuick?: number;
  /** The last compare that fixed a size: its results folders and what each pass ran, for the verdict card. */
  compared?: Compared;
}

/** One `bench_run` of a compare: the contestants and the size fixed for any of them (never saved to a setting). */
export interface Pass {
  ids: string[];
  quants: Record<string, string>;
}

/** A compare that ran sizes: the results folder of each pass, in order, and whether every pass ended well. */
export interface Compared {
  runs: string[];
  passes: Pass[];
  failed: boolean;
}

/** The starting choices: the 40 sample texts, in German, with every model that can run. */
export function blank(): Selection {
  return { textsFrom: "sample", language: DEFAULT_LANGUAGE, projectLanguage: ALL_LANGUAGES, size: "small", models: null, sizes: [],
    lists: { modes: [], outputs: [], phases: [] }, languages: [], picks: {}, set: "", fullCombo: {} };
}

const memoryOf = (ctx: TabContext): Memory => ctx.memory as Memory;

/** The current choices (made on first use). */
function selectionOf(ctx: TabContext): Selection {
  const memory = memoryOf(ctx);
  const sel = (memory.selection = memory.selection || blank());
  // "This project's texts" exists only while a project is open. Fall back to the sample texts the moment the project
  // closes, so Compare is never held for a choice the screen no longer offers (and no "pick the sample" line is needed).
  if (sel.textsFrom === "project" && !projectName(ctx)) {
    sel.textsFrom = "sample";
  }
  return sel;
}

/** The languages offered: the project's own for its texts, else those of the test set (German always). */
function languagesFor(ctx: TabContext, data: BenchData, sel: Selection): { code: string; name: string | null }[] {
  if (sel.textsFrom === "project") {
    const own = projectLanguages(ctx).map((l) => ({ code: l.locale, name: l.name }));
    // With one language, "All languages" would be the same choice twice.
    return own.length > 1 ? [{ code: ALL_LANGUAGES, name: null }, ...own] : own;
  }
  // A null name is spelled by the screen in the reader's own language.
  return [...new Set([DEFAULT_LANGUAGE, ...(data.plans.full?.languages || [])])].sort().map((code) => ({ code, name: null }));
}

/** The language in effect: the picked one when offered, else German, else the first offered. */
export function languageOf(picked: string, offered: readonly string[]): string {
  if (!offered.length || offered.includes(picked)) {
    return picked;
  }
  return offered.includes(DEFAULT_LANGUAGE) ? DEFAULT_LANGUAGE : offered[0];
}

/** The language of the current choices. */
function language(ctx: TabContext, data: BenchData, sel: Selection): string {
  return languageOf(sel.textsFrom === "project" ? sel.projectLanguage : sel.language, languagesFor(ctx, data, sel).map((l) => l.code));
}

/** Choose this project's texts in one language, the choices Compare then runs with. */
function compareLanguage(ctx: TabContext, locale: string): void {
  const selection = selectionOf(ctx);
  selection.textsFrom = "project";
  selection.projectLanguage = locale;
  say(ctx, null);
}

/**
 * Run `work` with the comparison of `size`. The size is not a standing choice: Compare Models sends the small set and
 * Rate Models in Every Language the full one, so it is set for one piece of work and put back.
 */
function sized<T>(sel: Selection, size: BenchSize, work: () => T): T {
  const standing = sel.size;
  sel.size = size;
  try {
    return work();
  } finally {
    sel.size = standing;
  }
}

/** `sized` for work that runs something: the size is put back once the run has ended. */
async function sizedRun(sel: Selection, size: BenchSize, work: () => Promise<void>): Promise<void> {
  sel.size = size;
  try {
    await work();
  } finally {
    sel.size = "small";
  }
}

/** The contestants that will run with the current choices. */
function chosenNow(ctx: TabContext, data: BenchData): string[] {
  const sel = selectionOf(ctx);
  return chosenModels(sel.models, readyOf(ctx, data, sel.size));
}

/**
 * The `bench_run` arguments of these choices, without --dry-run, --out or the run flag, so the preview
 * and the real run cannot differ. Developer choices count only while developer functions are shown.
 */
export function benchArgs(sel: Selection, dev: boolean, chosen: readonly string[], lang: string = sel.language,
  quants: Readonly<Record<string, string>> = {}): string[] {
  const args = ["bench_run", "--size", sel.size, "--candidates", chosen.join(",")];
  // A size fixed for one contestant for this run only (`bench_run --quant ID=SIZE`); the tool never writes it to the
  // engine settings. Only contestants of this run can carry one, so a stale entry never reaches the command.
  for (const id of chosen) {
    if (quants[id]) {
      args.push("--quant", `${id}=${quants[id]}`);
    }
  }
  const devLanguages = dev && sel.languages.length > 0;
  // The small comparison is German by itself; the full one tests every language, and developer ticks win.
  if (sel.size === "small" && lang !== DEFAULT_LANGUAGE && !devLanguages) {
    args.push("--locales", lang);
  }
  if (!dev) {
    return args;
  }
  for (const key of Object.keys(DEV_LISTS) as ListKey[]) {
    if (sel.lists[key].length) {
      args.push(DEV_LISTS[key].flag, sel.lists[key].join(","));
    }
  }
  if (devLanguages) {
    args.push("--locales", sel.languages.join(","));
  }
  for (const key of Object.keys(DEV_PICKS) as PickKey[]) {
    const value = sel.picks[key];
    // The sample-request count only changes what the preview prints; the command accepts it either way.
    if (value && value !== DEV_PICKS[key].values[0]) {
      args.push(DEV_PICKS[key].flag, value);
    }
  }
  if (sel.set) {
    args.push("--set", sel.set);
  }
  const combos = chosen.filter((id) => sel.fullCombo[id]).map((id) => `${id}=${sel.fullCombo[id]}`);
  if (combos.length) {
    args.push("--full-combo", combos.join(","));
  }
  return args;
}

/**
 * The request count of these choices known without running anything: the sum of the preview counts
 * for standard choices, else the count of the last preview of exactly these choices, else null.
 */
export function knownRequests(sel: Selection, dev: boolean, data: BenchData, chosen: readonly string[], lang: string = sel.language,
                              counted?: Memory["counted"]): number | null {
  if (counted && counted.signature === JSON.stringify(benchArgs(sel, dev, chosen, lang))) {
    return counted.total;
  }
  // Languages, ways of asking and the test set change the count; the stored counts are for the standard. One other
  // language in the small comparison does not: it has the same number of texts.
  const changed = dev && (sel.languages.length || sel.lists.modes.length || sel.lists.outputs.length || sel.lists.phases.length
    || sel.set || chosen.some((id) => sel.fullCombo[id]) || (sel.picks.slots && sel.picks.slots !== "1"));
  const counts = data.plans[sel.size]?.counts;
  if (changed || !counts || !chosen.length || chosen.some((id) => counts[id] === undefined)) {
    return null;
  }
  return chosen.reduce((sum, id) => sum + counts[id], 0);
}

/** The size rows ticked for Compare that can run now (the sample texts only; a size has no meaning for a project's texts). */
function tickedSizes(views: readonly ModelView[]): SizeView[] {
  return views.flatMap((m) => m.sizes || []).filter((s) => s.selected && s.canTick);
}

/** The model views with the current choices applied, sizes included. */
function viewsNow(ctx: TabContext, data: BenchData): ModelView[] {
  const sel = selectionOf(ctx);
  return modelViews(ctx, data, sel.size, chosenNow(ctx, data), sel.sizes, sel.textsFrom === "sample");
}

/**
 * The `bench_run` runs one compare needs. A listed model runs once at its usual size; a ticked size of a llama.cpp
 * model is its own contestant, and one run holds one size per model, so a second size of the same model is a later
 * run of its own. The first run has every other contestant. Sizes only apply to the sample texts.
 */
export function passesOf(ctx: TabContext, data: BenchData): Pass[] {
  const sel = selectionOf(ctx);
  const models = chosenNow(ctx, data);
  const sizes = sel.textsFrom === "sample" ? tickedSizes(viewsNow(ctx, data)) : [];
  const chosenSize = new Map(viewsNow(ctx, data).map((m) => [m.id, (m.sizes || []).find((s) => s.chosen)?.quant]));
  // Per model: null is its usual size, a string is a fixed size. A size equal to the usual one is the same contestant.
  const variants = new Map<string, (string | null)[]>();
  for (const id of CANDIDATE_IDS) {
    const own = sizes.filter((s) => s.modelId === id && !(models.includes(id) && s.quant === chosenSize.get(id)));
    const list: (string | null)[] = [...(models.includes(id) ? [null] : []), ...own.map((s) => s.quant)];
    if (list.length) {
      variants.set(id, list);
    }
  }
  const total = Math.max(0, ...[...variants.values()].map((v) => v.length));
  const passes: Pass[] = [];
  for (let at = 0; at < total; at += 1) {
    const pass: Pass = { ids: [], quants: {} };
    for (const [id, list] of variants) {
      if (at < list.length) {
        pass.ids.push(id);
        const quant = list[at];
        if (quant) {
          pass.quants[id] = quant;
        }
      }
    }
    passes.push(pass);
  }
  return passes;
}

/** The exact `bench_run` arguments of every pass, without --dry-run, --out or the run flag. */
function passArgs(ctx: TabContext, data: BenchData, passes: readonly Pass[]): string[][] {
  const sel = selectionOf(ctx);
  return passes.map((p) => benchArgs(sel, ctx.dev, p.ids, language(ctx, data, sel), p.quants));
}

/** The text a counted preview is remembered by: the one arguments list as before, else the list of them. */
const signatureOf = (args: readonly string[][]): string => JSON.stringify(args.length === 1 ? args[0] : args);

/** The request count of these passes known without running anything, or null (see knownRequests). */
function requestsNow(ctx: TabContext, data: BenchData, passes: readonly Pass[], counted?: Memory["counted"]): number | null {
  const sel = selectionOf(ctx);
  if (!passes.length) {
    return null;
  }
  if (counted && counted.signature === signatureOf(passArgs(ctx, data, passes))) {
    return counted.total;
  }
  const lang = language(ctx, data, sel);
  let sum = 0;
  for (const p of passes) {
    const n = knownRequests(sel, ctx.dev, data, p.ids, lang);
    if (n === null) {
      return null;
    }
    sum += n;
  }
  return sum;
}

/** A contestant's name on this screen: the model's plain name, and what differs for a variant. */
function nameOf(ctx: TabContext, id: string, tag: string): string {
  if (id === "A0") {
    return ctx.t("Qwen 3.5 without repeat penalty");
  }
  if (id === "C0") {
    return ctx.t("Hy-MT2, same answer each time");
  }
  if (id === "C5") {
    return ctx.t("Hy-MT2, larger build");
  }
  // A result of a contestant the list no longer has is named from its tag.
  return listedModel(id)?.name || modelName(tag);
}

/** The results folder shown: the chosen one, else the newest with numbers, else the newest. */
function shownRun(ctx: TabContext, data: BenchData): BenchRun | null {
  const name = memoryOf(ctx).run;
  return data.runs.find((r) => r.name === name) || data.runs.find((r) => r.report?.models.length) || data.runs[0] || null;
}

/** The result of one folder as the screen draws it (no paths: file names only reach the screen as tokens). */
function resultView(ctx: TabContext, run: BenchRun): object {
  const report = run.report;
  const judgments = path.join(sheetsFolder(run.folder), "judgments.csv");
  const engines = enginesData(ctx);
  const offered = new Set<string>();
  // The rating n/10 and the paired comparison with the default of each model, by candidate id (null: an older tool or a
  // run with no full-set system, so the screen keeps the earlier table alone).
  const rated = new Map((report?.ratings?.models || []).map((r) => [r.id, r]));
  return {
    name: run.name,
    started: run.started,
    size: run.size,
    rescored: run.rescored,
    error: run.error,
    errorLog: run.errorLog || null,
    errorRef: run.errorLog ? ctx.ref(run.errorLog) : null,
    date: report?.date ?? null,
    languages: report?.languages || [],
    models: (report?.models || []).map((m) => {
      const facts: Facts | null = engines && m.tag ? factsNow(ctx, m.tag) : null;
      // "Use This Model" and "In use now" are said once per model, on its first row.
      const first = !!m.tag && !offered.has(m.tag.toLowerCase());
      offered.add(String(m.tag).toLowerCase());
      return {
        id: m.id, name: nameOf(ctx, m.id, m.tag), tag: m.tag, mode: m.mode, broken: m.broken_rate, good: m.good_rate,
        wrong: m.wrong_rate, sample: m.sample, judged: m.judged, date: m.date, verdict: m.verdict, reasons: m.reasons,
        // Offered only for a model that can translate: not one whose program is missing or that cannot load.
        use: first && facts && usable(facts) && !facts.inUse ? m.tag : null,
        inUse: first && !!facts?.inUse,
        // Rating n/10 (overall and per language, with its note sentences), the paired comparison with the default, the
        // verdict in words and the next action: the report's `ratings.models[]`, never the earlier fixed limits.
        rating: rated.has(m.id) ? fromReport(rated.get(m.id)!, m.date) : null,
        paired: rated.has(m.id) ? pairedView(rated.get(m.id)!) : null,
        ratingVerdict: rated.get(m.id)?.verdict ?? null,
        isDefault: rated.get(m.id)?.is_default ?? false,
        verdictText: rated.get(m.id)?.verdict_text?.text ?? null,
        nextAction: rated.get(m.id)?.next_action?.text ?? null,
        worseIn: rated.get(m.id)?.worse_in?.text ?? null,
        // The window this candidate ran at (null: the run did not record it, so the screen says unknown) and the
        // answers whose spaces or line breaks were fixed automatically before checking.
        numCtx: m.num_ctx ?? null,
        repaired: m.repaired ?? rated.get(m.id)?.overall.repaired ?? null,
      };
    }),
    // The report-level facts of the ratings and the window the run asked every model for; null without ratings.
    ratings: infoOf(report?.ratings),
    runNumCtx: report?.num_ctx ?? null,
    // Whether there is anything to add to the Models page (ratings, or measured scores of a run without them).
    canAddResults: !!report?.models.length,
    sheets: run.sheets,
    judged: (report?.models || []).reduce((sum, m) => sum + (m.judged || 0), 0),
    sheetRef: run.sheets ? ctx.ref(judgments) : null,
    reportRef: run.reportFile ? ctx.ref(run.reportFile) : null,
  };
}

/** The developer block, or null for ordinary users. */
function devView(ctx: TabContext, data: BenchData, sel: Selection): object | null {
  if (!ctx.dev) {
    return null;
  }
  const tags = tagsOf(data, sel.size);
  return {
    lists: Object.fromEntries((Object.keys(DEV_LISTS) as ListKey[]).map((k) => [k, { values: DEV_LISTS[k].values, chosen: sel.lists[k] }])),
    languages: { values: data.plans.full?.languages || [], chosen: sel.languages },
    picks: Object.fromEntries((Object.keys(DEV_PICKS) as PickKey[]).map((k) =>
      [k, { values: DEV_PICKS[k].values, chosen: sel.picks[k] || DEV_PICKS[k].values[0] }])),
    // Sets go to the screen by file name; the path stays here.
    sets: { values: data.sets.map((f) => path.basename(f)), chosen: sel.set ? path.basename(sel.set) : "" },
    fullCombo: chosenNow(ctx, data).map((id) => ({ id, name: nameOf(ctx, id, tags[id] || ""), chosen: sel.fullCombo[id] || "" })),
    combos: DEV_LISTS.modes.values.flatMap((m) => DEV_LISTS.outputs.values.map((o) => `${m}:${o}`)),
  };
}

/** Whether the download state is known yet: ready, still being read, or the check failed (with its line and log). */
function enginesState(ctx: TabContext): { state: "ready" | "checking" | "failed"; line: string; logRef: string | null } {
  const result = ctx.check<EnginesData>("engines");
  if (enginesData(ctx)) {
    return { state: "ready", line: "", logRef: null };
  }
  if (!result) {
    return { state: "checking", line: "", logRef: null };
  }
  const error = result.ok ? null : result.error;
  return { state: "failed", line: error?.line || "", logRef: error?.log ? ctx.ref(error.log) : null };
}

/** The whole view model of the tab. */
function view(ctx: TabContext): object {
  const memory = memoryOf(ctx);
  const sel = selectionOf(ctx);
  const pre = ctx.check<PrereqData>("prereq");
  const missing = pre?.ok && pre.data ? pre.data.state : null;
  // A comparison needs Python and the tool; it does not need an open folder.
  if (missing === "no_python" || missing === "old_python" || missing === "no_tool") {
    return { status: "unavailable", prereq: missing };
  }
  const result = ctx.check<BenchData>("bench") as CheckResult<BenchData> | null;
  if (!result) {
    return { status: "first" };
  }
  const data = result.ok ? result.data : result.lastGood?.data || null;
  const failure = result.ok ? null
    : { line: result.error?.line || "", log: result.error?.log || null, logRef: result.error?.log ? ctx.ref(result.error.log) : null,
      cause: causeCard(ctx, result.error?.cause) };
  if (!data) {
    return { status: "failed", failure };
  }
  const run = shownRun(ctx, data);
  const chosen = chosenNow(ctx, data);
  const engines = enginesState(ctx);
  const models = modelViews(ctx, data, sel.size, chosen, sel.sizes, sel.textsFrom === "sample").map((m) => ({ ...m, name: nameOf(ctx, m.id, m.tag) }));
  // Every contestant of the compare: the ticked models plus the ticked sizes (a size is a contestant of its own).
  const passes = passesOf(ctx, data);
  const contestants = passes.reduce((sum, p) => sum + p.ids.length, 0);
  const sizesOnPc = models.some((m) => (m.sizes || []).some((s) => s.canTick));
  const offered = languagesFor(ctx, data, sel);
  const lang = language(ctx, data, sel);
  // The open project's name, or null: the screen offers "This project's texts" (named) only when there is one.
  const project = projectName(ctx);
  // Why Compare is held, so the line beside it says what to do; null when it can be pressed.
  const why = !ctx.translation ? "off"
    : engines.state !== "ready" ? "unchecked"
        // Nothing known to be downloaded but some not checked: the list says so with Check Again, and "download one"
        // would be a guess.
        // A size on this PC counts as downloaded: its model may sit under "Not downloaded" while another size is here.
        : !models.some((m) => m.state === "downloaded") && !sizesOnPc ? (models.some((m) => m.state === "unknown") ? "unchecked" : "none_downloaded")
          : !contestants ? "tick" : null;
  return {
    status: "ready",
    // A failed recheck keeps the last good results on screen, marked with their own time.
    failure,
    checkedAt: result.ok ? result.at : result.lastGood?.at || null,
    translation: ctx.translation,
    textsFrom: sel.textsFrom,
    project,
    languages: { values: offered, chosen: lang },
    engines,
    listed: !!(data.plans.small || data.plans.full),
    models: models.filter((m) => !m.variant),
    variants: models.filter((m) => m.variant),
    selected: contestants,
    why,
    // What Compare Models would send, and what Rate Models in Every Language would (the full-size test).
    requests: sel.textsFrom === "sample" ? requestsNow(ctx, data, passes, memory.counted) : null,
    fullRequests: sel.textsFrom === "sample" ? sized(sel, "full", () => requestsNow(ctx, data, passesOf(ctx, data), memory.counted)) : null,
    previewSize: PREVIEW_SIZE,
    using: usingView(ctx),
    previews: previewViews(ctx, inUseTag(enginesData(ctx))),
    quick: quickView(ctx, data.plans.full?.languages || []),
    runs: data.runs.map((r) => ({ name: r.name, started: r.started, size: r.size, rescored: r.rescored })),
    result: run ? resultView(ctx, run) : null,
    verdict: verdictView(ctx, data),
    // The Undo line of the ratings import (the ratings card draws it under the button).
    ratingsUndo: undoLine(ctx, RATINGS_CARD) as UndoLine | null,
    dev: devView(ctx, data, sel),
    openQuick: memory.openQuick || 0,
    note: memory.note || null,
  };
}

/**
 * The "Translating with" line: the model a translation run really takes, and the models it can be changed to.
 * The name is the tool's `hub_runner.model` (the engine's model setting, else the model table's choice, as
 * hub.engines.settings.model_for reads them), never a benchmark result, the comparison reference or the automatic
 * pick the model list calls the default: a run with nothing chosen is refused, so that is said instead.
 */
function usingView(ctx: TabContext): object {
  const data = enginesData(ctx);
  const cli = data?.cli;
  if (!cli?.hub_runner) {
    return { checking: true };
  }
  const llama = data?.llamacpp;
  const nameOfTag = (tag: string) => cli.models.find((m) => m.tag.toLowerCase() === tag.toLowerCase())?.version
    || (isLlamaTag(tag) ? modelName(tag) : tag);
  const tag = llama?.in_use ? llama.model : cli.hub_runner.model;
  // Downloaded models that can translate: the Ollama ones, then the llama.cpp one.
  const tags = cli.models.filter((m) => m.installed === true).map((m) => m.tag)
    .concat(llama ? [llama.model] : []);
  const options = [...new Set(tags)].filter((t) => usable(factsNow(ctx, t))).map((t) => ({ tag: t, name: nameOfTag(t) }));
  return {
    checking: false,
    tag: tag || null,
    name: tag ? nameOfTag(tag) : null,
    state: tag ? factsNow(ctx, tag).state : null,
    options,
    project: projectModels(ctx, cli, tag, nameOfTag),
  };
}

/**
 * What the open project translates with when its languages have a model of their own (Setup > Languages); null when
 * it follows the default. The engine's model setting beats every language's choice, so none applies then.
 */
function projectModels(ctx: TabContext, cli: NonNullable<ReturnType<typeof enginesData>>["cli"], tag: string | null | undefined,
  nameOfTag: (tag: string) => string): { project: string; languages: string; tag: string | null; model: string | null } | null {
  const name = projectName(ctx);
  if (!name || !cli || cli.hub_runner.engine_setting) {
    return null;
  }
  const own = cli.locale_models || {};
  // The settings file stores language codes lower case with a hyphen.
  const all = projectLanguages(ctx).map((l) => ({ name: l.name || l.locale, tag: own[l.locale.toLowerCase().replace(/_/g, "-")] }));
  const other = all.filter((l) => l.tag && l.tag.toLowerCase() !== String(tag || "").toLowerCase());
  if (!other.length) {
    return null;
  }
  // One other model for every language: that is the model the project uses, so the line names it.
  const single = other.length === all.length && other.every((l) => l.tag === other[0].tag) ? other[0].tag! : null;
  return { project: name, tag: single, model: nameOfTag(single || other[0].tag!),
    languages: other.map((l) => `${l.name} (${nameOfTag(l.tag!)})`).join(", ") };
}

/** The check data a click works from; null before the first good check. */
function dataOf(ctx: TabContext): BenchData | null {
  const result = ctx.check<BenchData>("bench");
  return result ? (result.ok ? result.data : result.lastGood?.data || null) : null;
}

/** Apply one choice from the screen; unknown values are ignored (the screen's messages are untrusted). */
function choose(ctx: TabContext, data: BenchData, op: string, a: Record<string, unknown>): void {
  const sel = selectionOf(ctx);
  const value = typeof a.value === "string" ? a.value : "";
  const key = typeof a.key === "string" ? a.key : "";
  const id = typeof a.id === "string" ? a.id : "";
  const on = a.on === true;
  const toggle = (list: readonly string[], item: string) => (on ? [...list.filter((x) => x !== item), item] : list.filter((x) => x !== item));
  // The screen is untrusted: "project" is accepted only while a project is open (the option is not drawn otherwise).
  if (op === "textsFrom" && (value === "sample" || (value === "project" && !!projectName(ctx)))) {
    sel.textsFrom = value;
  } else if (op === "language" && languagesFor(ctx, data, sel).some((l) => l.code === value)) {
    // Each set of texts keeps its own language: the project's "all" means nothing for the sample texts.
    if (sel.textsFrom === "project") {
      sel.projectLanguage = value;
    } else {
      sel.language = value;
    }
  } else if (op === "model" && (CANDIDATE_IDS as readonly string[]).includes(id)) {
    sel.models = toggle(chosenNow(ctx, data), id);
  } else if (op === "size" && viewsNow(ctx, data).some((m) => (m.sizes || []).some((s) => s.id === id && s.canTick))) {
    // Only a size row that can run now is ticked; the screen's id is untrusted.
    sel.sizes = toggle(sel.sizes, id);
  } else if (op === "devList" && Object.prototype.hasOwnProperty.call(DEV_LISTS, key)
    && (DEV_LISTS[key as ListKey].values as readonly string[]).includes(value)) {
    sel.lists[key as ListKey] = toggle(sel.lists[key as ListKey], value);
  } else if (op === "devLanguage" && data.plans.full?.languages.includes(value)) {
    sel.languages = toggle(sel.languages, value);
  } else if (op === "devPick" && Object.prototype.hasOwnProperty.call(DEV_PICKS, key)
    && (DEV_PICKS[key as PickKey].values as readonly string[]).includes(value)) {
    sel.picks[key as PickKey] = value;
  } else if (op === "devSet") {
    // The screen names a set by file name; only a listed one is accepted. "" is the standard set.
    sel.set = data.sets.find((f) => path.basename(f) === value) || "";
  } else if (op === "devCombo" && (CANDIDATE_IDS as readonly string[]).includes(id)) {
    if (/^(raw|tag|sentinel|native):(plain|structured)$/.test(value)) {
      sel.fullCombo[id] = value;
    } else {
      delete sel.fullCombo[id];
    }
  }
}

const CHOICE_OPS = ["textsFrom", "language", "model", "size", "devList", "devLanguage", "devPick", "devSet", "devCombo"];

/**
 * Run the preview of the current choices and return its total, or null (with the reason in `card`).
 * Its full list goes to the log, which the run bar offers to open.
 */
async function count(ctx: TabContext, files: BenchFiles, data: BenchData, card: string): Promise<number | null> {
  // One preview per model pass is one action: a Stop on one ends the rest (steps.ts).
  ctx = stepped(ctx);
  const passes = passesOf(ctx, data);
  if (!passes.length) {
    say(ctx, { level: "attention", key: "benchmark.note.no_models", card });
    return null;
  }
  const all = passArgs(ctx, data, passes);
  let total = 0;
  // One preview per run (a second size of one model is a run of its own); the sum is what the question names.
  for (const args of all) {
    const outcome = await ctx.run({ label: ctx.t("Counting the requests"), script: "translate", args: [...args, "--dry-run"], log: "always" });
    // Stopped: the run bar says so; a "could not count" note here would blame the count for the user's own Stop.
    if (skipped(outcome) || outcome.reason === "cancel") {
      return null;
    }
    const one = outcome.ok && outcome.log ? parseTotal(files.read(outcome.log) || "") : null;
    if (one === null || one <= 0) {
      // A refused start (another run under way) has its own sentence; anything else means no count.
      say(ctx, outcome.ok ? { level: "problem", key: "benchmark.note.no_count", card }
        : { level: "problem", key: "benchmark.note.not_counted", params: { reason: outcome.summary }, card });
      return null;
    }
    total += one;
  }
  memoryOf(ctx).counted = { signature: signatureOf(all), total };
  return total;
}

/** The ticked models of a project comparison, one per model file: a setting variant sends the same request here. */
function comparedModels(ctx: TabContext, data: BenchData): ComparedModel[] {
  const tags = tagsOf(data, selectionOf(ctx).size);
  const seen = new Set<string>();
  const out: ComparedModel[] = [];
  for (const id of chosenNow(ctx, data)) {
    const tag = tags[id];
    if (tag && !seen.has(tag.toLowerCase())) {
      seen.add(tag.toLowerCase());
      out.push({ id, name: nameOf(ctx, id, tag), tag });
    }
  }
  return out;
}

/** Compare: the one button. Both kinds ask inline first; nothing runs a model without that click. */
async function compare(ctx: TabContext, files: BenchFiles, data: BenchData): Promise<void> {
  // The card of the clicked button: Rate Models in Every Language sits with the full-size test under Advanced.
  const card = selectionOf(ctx).size === "full" ? "count" : "setup";
  // Translation features are a build flag; no control here can turn them on, so this is info, not a warning.
  if (!ctx.translation) {
    say(ctx, { level: "neutral", key: "benchmark.note.off", card });
    return;
  }
  say(ctx, null);
  const sel = selectionOf(ctx);
  if (!passesOf(ctx, data).length) {
    say(ctx, { level: "attention", key: "benchmark.note.no_models", card });
    return;
  }
  if (sel.textsFrom === "project") {
    const project = projectName(ctx);
    if (!project) {
      // Neutral info: nothing here can be fixed by a button, and the sentence says what to do (open a folder).
      say(ctx, { level: "neutral", key: "benchmark.trial.note.no_project", card: "setup" });
      return;
    }
    const lang = language(ctx, data, sel);
    const listed = projectLanguages(ctx).find((l) => l.locale === lang);
    askProjectCompare(ctx, comparedModels(ctx, data), project, listed ? lang : null, listed ? listed.name : null);
    return;
  }
  const passes = passesOf(ctx, data);
  const exact = passArgs(ctx, data, passes);
  const total = await count(ctx, files, data, card);
  // No count, no question: nothing can be started without the number having been shown.
  if (total === null) {
    return;
  }
  const tags = tagsOf(data, sel.size);
  // A fixed size is named beside its model, so the question says which size is sent.
  const names = passes.flatMap((p) => p.ids.map((id) => p.quants[id] ? `${nameOf(ctx, id, tags[id] || "")} ${p.quants[id]}` : nameOf(ctx, id, tags[id] || ""))).join(", ");
  ctx.askConfirm({
    text: ctx.t("Send {count} requests to models on this PC? Models: {models}. A failed answer is asked once more.",
      { count: total, models: names }),
    action: ctx.t("Send {count} Requests", { count: total }),
    data: { kind: "compare", passes: exact, size: sel.size } satisfies Pending,
    // Owner ruling: Compare's own click is the go-ahead; progress and Stop show in its card (nothing is written).
    direct: true,
  });
}

/** The card of the verdict on sizes: its Use This Model, run bar and note open there. */
export const VERDICT_CARD = "verdict";

/**
 * Two scores closer than this (a share of texts, 0 to 1) read as "about the same": one percentage point is inside the
 * noise of a few dozen texts, so calling it better or worse would claim more than the numbers show.
 */
export const SAME_MARGIN = 0.01;

/** The card a "Use This Model" button says it is in: the results table, one model's project result, or the trial. */
function useCard(at: unknown): string {
  if (at === QUICK_CARD) {
    return QUICK_CARD;
  }
  // The verdict card of a compare that ran sizes has its own Use This Model.
  if (at === VERDICT_CARD) {
    return VERDICT_CARD;
  }
  return typeof at === "string" && at.startsWith(resultCard("")) && listedModel(at.slice(resultCard("").length)) ? at : "results";
}

/** The name of a model any "Use This Model" button can offer: a listed one, else the engine status's own words. */
function usedName(ctx: TabContext, data: BenchData, tag: string): string {
  const tags = tagsOf(data, selectionOf(ctx).size);
  const id = Object.keys(tags).find((k) => tags[k].toLowerCase() === tag.toLowerCase());
  const row = enginesData(ctx)?.cli?.models?.find((m) => m.tag.toLowerCase() === tag.toLowerCase());
  return id ? nameOf(ctx, listedModel(id)?.id || id, tag) : row?.version || modelName(tag);
}

/**
 * "Use This Model": the Engine tab's one-click make-default (owner ruling there: no confirmation). Offered for
 * listed models, the trial's model and the models of earlier results, so any tag the engine status says can
 * translate is accepted. The screen's tag is untrusted: one that cannot translate starts nothing, and says so.
 */
async function useModel(ctx: TabContext, data: BenchData, a: Record<string, unknown>): Promise<void> {
  // Up to two runs for one click (see below): a Stop on the first ends it (steps.ts).
  ctx = stepped(ctx);
  const card = useCard(a.at);
  const tag = typeof a.tag === "string" ? a.tag : "";
  const facts = tag ? factsNow(ctx, tag) : null;
  // Fix: a model outside the comparison's own list was dropped without a word.
  if (!facts || !usable(facts)) {
    ctx.requestCheck("engines", "makeDefault");
    say(ctx, { level: "attention", key: "benchmark.note.cannot_use", fix: "engines", card });
    return;
  }
  const name = usedName(ctx, data, tag);
  // A size that won a comparison: the model is used at that size, so the size is chosen first (the same setting as Use
  // This Size). Only a size the status lists as on this PC and not chosen yet is switched to.
  const wanted = typeof a.quant === "string" ? a.quant : "";
  const status = wanted && isLlamaTag(tag) ? llamaStatus(ctx) : null;
  const switchSize = !!status && status.model === tag && status.quants.some((q) => q.quant === wanted && q.downloaded && !q.chosen);
  // A model in use at the size asked for has nothing to change; in use at another size it still has the size to switch.
  if (facts.inUse && !switchSize) {
    say(ctx, { level: "neutral", key: "benchmark.note.already_used", params: { model: name }, card });
    return;
  }
  const llamaInUse = enginesData(ctx)?.llamacpp?.in_use === true;
  // An earlier note must not stand while the choice is saved.
  say(ctx, null);
  if (switchSize) {
    await handleLlamaOp("llamaQuant", { quant: wanted }, ctx);
    // A refused size is on the run bar of this card and in the llama.cpp outcome: the model is then not switched.
    const refused = llamaOutcome(ctx);
    if (refused && !refused.ok) {
      return;
    }
  }
  let outcome = await ctx.run({ label: ctx.t("Making {version} the default", { version: name }), script: "translate",
    // A llama.cpp model is chosen through the engine's model setting, as its Engine card does.
    args: isLlamaTag(tag) ? llamaUseArgs(tag) : ["engines", "make-default", tag, "--format", "json"], log: "always" });
  // An Ollama model also has to take over from a llama.cpp one (releaseLlamaModel); choosing a llama.cpp model has
  // just written that setting itself, so it is not cleared.
  if (!isLlamaTag(tag)) {
    outcome = await releaseLlamaModel(ctx, outcome, llamaInUse);
  }
  // Engines reads the new choice (and offers Undo there); this button goes once it has.
  ctx.requestCheck("engines", "makeDefault");
  // A failure is already on the run bar beside the button, so only success adds a line.
  say(ctx, outcome.ok ? { level: "ok", key: "benchmark.note.default", params: { model: name }, card } : null);
}

/**
 * Use This Size: make a size on this PC the one translations run (the engine's size setting, as Setup > Engine does).
 * The screen's ids are untrusted: only a size the engine status lists as on this PC, fitting and not chosen is stored.
 * Its run bar and any refusal open in the row the click was in (`at`).
 */
async function useSize(ctx: TabContext, data: BenchData, a: Record<string, unknown>): Promise<void> {
  const id = typeof a.id === "string" ? a.id : "";
  const size = viewsNow(ctx, data).flatMap((m) => m.sizes || []).find((s) => s.id === id && s.canUse);
  if (!size) {
    // The status changed since the screen was drawn (the size became the chosen one, or left this PC): redraw only.
    ctx.refresh();
    return;
  }
  say(ctx, null);
  await handleLlamaOp("llamaQuant", { quant: size.quant }, ctx);
}

/** The plain size name of a size code of the llama.cpp model with this tag, from the model list's order; null when unknown. */
function qualityOfQuant(ctx: TabContext, tag: string, quant: string | null): ReturnType<typeof sizeQuality> | null {
  const status = llamaStatus(ctx);
  const at = quant && status && status.model === tag ? status.quants.findIndex((q) => q.quant === quant) : -1;
  return at >= 0 && status ? sizeQuality(at, status.quants.length) : null;
}

/** One contestant of a size comparison as the verdict names it. */
interface Entered {
  id: string;
  tag: string;
  name: string;
  quant: string | null;
  broken: number | null;
  sample: number;
}

/**
 * The one verdict of a compare that fixed a size: the first fixed size against every other contestant, the scores,
 * what to do next and the Use This Model of the best. Null while the results are not read yet or when no size was
 * compared. An ended, failed or stopped compare says it is not complete (no guessed verdict).
 */
function verdictView(ctx: TabContext, data: BenchData): object | null {
  const done = memoryOf(ctx).compared;
  if (!done) {
    return null;
  }
  if (done.failed) {
    return { state: "incomplete", reason: "stopped" };
  }
  const runs = done.runs.map((name) => data.runs.find((r) => r.name === name));
  // The results are not read yet (the check runs right after the compare ends): nothing to say.
  if (runs.length < done.passes.length || runs.some((r) => !r?.report)) {
    return null;
  }
  const entered: Entered[] = [];
  runs.forEach((run, at) => {
    for (const m of run?.report?.models || []) {
      if (!done.passes[at]?.ids.includes(m.id)) {
        continue;
      }
      // The size the run fixed: the report's own record first, else what this click asked for.
      const quant = m.quant?.quant || done.passes[at].quants[m.id] || null;
      entered.push({ id: m.id, tag: m.tag, name: nameOf(ctx, m.id, m.tag), quant, broken: m.broken_rate, sample: m.sample });
    }
  });
  const subject = entered.find((e) => e.quant);
  const others = entered.filter((e) => e !== subject);
  if (!subject || !others.length || entered.some((e) => e.broken === null)) {
    return { state: "incomplete", reason: "unscored" };
  }
  const label = (e: Entered) => ({ name: e.name, quality: qualityOfQuant(ctx, e.tag, e.quant), quant: e.quant });
  const compared = others.map((o) => {
    // Fewer broken texts is better; closer than SAME_MARGIN is about the same.
    const gap = (o.broken as number) - (subject.broken as number);
    return { other: label(o), relation: gap > SAME_MARGIN ? "better" : gap < -SAME_MARGIN ? "worse" : "same" };
  });
  const lowest = [...others].sort((a, b) => (a.broken as number) - (b.broken as number))[0];
  // The size wins unless another contestant beat it; then the best other one is what to use.
  const winner = compared.some((c) => c.relation === "worse") ? lowest : subject;
  const facts = factsNow(ctx, winner.tag);
  const chosenQuant = llamaStatus(ctx)?.quants.find((q) => q.chosen)?.quant || null;
  const inUse = facts.inUse && (!winner.quant || winner.quant === chosenQuant);
  return {
    state: "ready",
    texts: Math.min(...entered.map((e) => e.sample)),
    subject: label(subject),
    comparisons: compared,
    scores: entered.map((e) => ({ ...label(e), broken: e.broken as number, best: e === winner })),
    next: winner === subject ? "use_size" : "keep_other",
    winner: { ...label(winner), tag: winner.tag, use: usable(facts) && !inUse ? winner.tag : null, inUse },
  };
}

/** Run one offline tool step on a results folder; true when it worked (else the reason is on screen). */
async function step(ctx: TabContext, label: string, args: string[], card = "tools"): Promise<boolean> {
  return (await stepOutcome(ctx, label, args, card)).ok;
}

/** `step`, keeping the run's outcome (the ratings preview reads the counts the tool printed). */
async function stepOutcome(ctx: TabContext, label: string, args: string[], card = "tools"): Promise<RunOutcome> {
  // The label names the step in the summary after Stop of a two-step tool (steps.ts).
  const outcome = await ctx.run({ label, script: "translate", args, log: "always", item: { id: label, name: label } });
  // Stopped: the run bar says so (with what was done and what not); a "step failed" note beside it would repeat
  // the fact and call the owner's own Stop a failure.
  if (!outcome.ok && outcome.reason !== "cancel") {
    say(ctx, { level: "problem", key: "benchmark.note.tool_failed", params: { reason: outcome.summary }, card });
  }
  return outcome;
}

/** The `bench_report` call of a folder, with the filled judging sheet when there is one. */
function reportArgs(files: BenchFiles, run: BenchRun): string[] {
  const judgments = path.join(sheetsFolder(run.folder), "judgments.csv");
  return ["bench_report", "--in", run.folder, "--out", path.join(run.folder, "report.md"),
    ...(files.exists(judgments) ? ["--judgments", judgments] : []), "--json"];
}

/** Run one of the four result tools, then read the results again. */
async function tool(ctx: TabContext, files: BenchFiles, kind: Tool, run: BenchRun, now: () => Date): Promise<void> {
  // Adding results writes the report, then imports it: one action, so Stop on the first step ends it (steps.ts).
  ctx = stepped(ctx);
  const t = ctx.t;
  memoryOf(ctx).note = null;
  const set = run.set ? ["--set", run.set] : [];
  let done: string | null = null;
  if (kind === "sheets") {
    const ok = await step(ctx, t("Making the judging sheets"), ["bench_blind_export", "--in", run.folder, "--out", sheetsFolder(run.folder), ...set]);
    done = ok ? "benchmark.note.sheets" : null;
  } else if (kind === "report") {
    done = (await step(ctx, t("Writing the report"), reportArgs(files, run))) ? "benchmark.note.report" : null;
  } else if (kind === "rescore") {
    const name = `${run.name}_rescored_${stamp(now())}`;
    const ok = await step(ctx, t("Scoring the results again"), ["bench_rescore", "--in", run.folder, "--out",
      path.join(path.dirname(run.folder), name), ...set]);
    if (ok) {
      // The new copy is what the user asked to see.
      memoryOf(ctx).run = name;
      done = "benchmark.note.rescored";
    }
  } else {
    await previewRatings(ctx, files, run);
    return;
  }
  if (done) {
    memoryOf(ctx).note = { level: "ok", key: done, card: "tools" };
  }
  ctx.requestCheck("bench", kind);
  ctx.refresh();
}

/** The two result files a report writes: measured scores, then check ratings. One import takes both. */
function resultFiles(run: BenchRun): string[] {
  return [path.join(run.folder, QUALITY_FILE), path.join(run.folder, RATING_FILE)];
}

/**
 * Add Results to Models, step one: write the report (it writes both result files beside itself), then preview the
 * import of both (`models quality-import --dry-run`, which writes nothing) and ask inline with the count. The click
 * that answers the question stores them (applyRatings) and offers Undo. The tool takes both files as one import, so a
 * refusal of either stores neither. Every failure shows in this card, in plain words with the log one click away (the
 * run bar's Open Log), never at the top of the screen.
 */
async function previewRatings(ctx: TabContext, files: BenchFiles, run: BenchRun): Promise<void> {
  // This helper chains two runs (report, then dry-run import). stepped() is a no-op on a context the caller already
  // stepped, so it shares that action's Stop; the guard test requires it here because it starts more than one run.
  ctx = stepped(ctx);
  const t = ctx.t;
  // The earlier import's Undo stays: this click may store nothing (nothing new, a failed preview, a declined
  // question). Fix: it was cleared here, so those cases lost it. Only a stored import replaces it (applyRatings).
  // A finished line with no offer left ("Undone: these results are no longer...") is cleared, since it would sit
  // beside a new note or question about the same results.
  if (offeredRun(ctx, RATINGS_CARD) === null) {
    clearUndo(ctx, RATINGS_CARD);
  }
  plan(ctx, [t("Writing the report"), t("Checking the results")].map((label) => ({ id: label, name: label })));
  const written = await step(ctx, t("Writing the report"), reportArgs(files, run), RATINGS_CARD);
  const checked = written
    ? await stepOutcome(ctx, t("Checking the results"), ["models", "quality-import", ...resultFiles(run), "--dry-run", "--json"], RATINGS_CARD)
    : null;
  const doc = (checked?.json || null) as { ok?: unknown; added?: unknown; unchanged?: unknown } | null;
  if (checked?.ok && doc?.ok === true) {
    const added = typeof doc.added === "number" ? doc.added : 0;
    const unchanged = typeof doc.unchanged === "number" ? doc.unchanged : 0;
    if (added > 0) {
      // Preview first, then the click that stores them (owner ruling); the question names what will be added and the Undo.
      ctx.askConfirm({
        text: t("Add {added} results to the [Models page](tab:benchmark)? {unchanged} are already there. Undo takes them back.", { added, unchanged }),
        action: t("Add {added} Results", { added }), anchor: RATINGS_CARD,
        data: { kind: "ratingsApply", run: run.name } satisfies Pending,
      });
    } else {
      // Nothing new: plain information (the Models page already shows them), no question and no warning.
      memoryOf(ctx).note = { level: "neutral", key: "benchmark.note.ratings_present", params: { count: unchanged }, card: RATINGS_CARD };
    }
  }
  ctx.requestCheck("bench", "ratings");
  ctx.refresh();
}

/**
 * Add Results to Models, step two (the click on the question): store both files' results and offer Undo. The import
 * writes the records it added to a file of the run, and Undo (`models quality-undo`) removes exactly those, so
 * figures that were stored before this click stay. Each import has its own file of added records: the earlier
 * import's Undo stays until this one has stored something, so its file must not be overwritten. The result stays in this card: the Undo line says what was added;
 * a failure says why and keeps the log link.
 */
async function applyRatings(ctx: TabContext, files: BenchFiles, run: BenchRun): Promise<void> {
  const t = ctx.t;
  // The first unused name. Fix: a second import of one run reused the file, and the tool writes it before the
  // store, so a store that then failed left the standing Undo naming records that were never stored.
  let addedFile = path.join(run.folder, ADDED_FILE);
  for (let n = 2; files.exists(addedFile); n++) {
    addedFile = path.join(run.folder, ADDED_FILE.replace(/^([^.]+)/, `$1_${n}`));
  }
  memoryOf(ctx).note = null;
  const outcome = await stepOutcome(ctx, t("Adding the results to Models"),
    ["models", "quality-import", ...resultFiles(run), "--added", addedFile, "--json"], RATINGS_CARD);
  const doc = (outcome.json || null) as { ok?: unknown; added?: unknown } | null;
  const added = outcome.ok && doc?.ok === true && typeof doc.added === "number" ? doc.added : 0;
  if (added > 0) {
    offerUndo(ctx, RATINGS_CARD, {
      run: `ratings-${run.name}`, project: ctx.project?.folder || "", recheck: ["engines"],
      command: ["models", "quality-undo", addedFile, "--json"],
      text: t("{added} results were added to the [Models page](tab:benchmark). Undo takes them back.", { added }),
      done: t("Undone: these results are no longer on the [Models page](tab:benchmark)."),
    });
  }
  // The Engine and Models rows read the measured store again, so they show the new results.
  ctx.requestCheck("engines", "ratings imported");
  ctx.refresh();
}

/** True when the ticked models still are the ones a project question was asked about. */
function sameModels(ctx: TabContext, data: BenchData, asked: readonly ComparedModel[]): boolean {
  return JSON.stringify(comparedModels(ctx, data).map((m) => m.tag)) === JSON.stringify(asked.map((m) => m.tag));
}

/** True when the sample comparison would still send what the question counted. */
function sameArgs(ctx: TabContext, data: BenchData, asked: readonly (readonly string[])[]): boolean {
  return JSON.stringify(passArgs(ctx, data, passesOf(ctx, data))) === JSON.stringify(asked);
}

/** The name of one run of a compare that needs several (a second size of one model is a run of its own). */
function stepName(ctx: TabContext, index: number, total: number): string {
  return ctx.t("Comparing models, run {step} of {total}", { step: index + 1, total });
}

/**
 * The runs of one confirmed compare, one per pass, in order; a failed or stopped run ends them. A function of its
 * own because it can start more than one run, so it begins with stepped() like every such action (steps.ts); the
 * caller's context is already stepped, so it is the same context and a Stop ends the whole click.
 */
async function runPasses(ctx: TabContext, passes: readonly string[][], base: string, current: Pass[]): Promise<{ ran: Compared; outcome: RunOutcome | null }> {
  ctx = stepped(ctx);
  const ran: Compared = { runs: [], passes: current, failed: false };
  // Named first, so a Stop on one run lists the runs not yet done (steps.ts).
  if (passes.length > 1) {
    plan(ctx, passes.map((_p, i) => ({ id: `pass-${i}`, name: stepName(ctx, i, passes.length) })));
  }
  let outcome: RunOutcome | null = null;
  for (const [index, args] of passes.entries()) {
    // The first run keeps the usual folder name; a later run of the same click (another size of one model) adds a number.
    const out = index === 0 ? base : `${base}_${index + 1}`;
    outcome = await ctx.run({
      label: ctx.t("Comparing models"), script: "translate", args: [...args, "--out", out, "--i-said-run-it"],
      // The click on this bar is the owner's go-ahead, for this one process.
      ownerGo: true, repeat: "confirm", log: "always",
      ...(passes.length > 1 ? { item: { id: `pass-${index}`, name: stepName(ctx, index, passes.length) } } : {}),
    });
    ran.runs.push(path.basename(out));
    // A failed or stopped run ends the click: the later runs would be compared with nothing.
    if (!outcome.ok) {
      ran.failed = true;
      break;
    }
  }
  return { ran, outcome };
}

/**
 * The Engine view for the model tools on this screen, or null when it cannot be built. A failure is logged and the compare
 * cards stay usable: one broken part must not take the whole tab's state down (the screen then draws no model tools, and
 * the log names why).
 */
function engineView(ctx: TabContext): unknown {
  try {
    return enginesController.state(ctx);
  } catch (err) {
    ctx.log?.(`models tab: the model tools' view could not be built: ${err instanceof Error ? err.message : String(err)}`);
    return null;
  }
}

/** Prefix of an op the Models screen sends for a section that lives in the Engine controller (W4). */
export const ENGINE_PREFIX = "engine:";

/** Controls this tab already declares by id, so the moved Engine controls are not listed twice. */
const OWN_FNS = ["engines.pull", "llamacpp.download", "engines.make_default", "llamacpp.quant", "llamacpp.install"];

/**
 * True for the data of a question this tab asks itself: a compare or tool (Pending), a trial, a llama.cpp step, a
 * model download of its own rows, or an Undo. Anything else is a question of a moved Engine section. Null (no data)
 * stays here, where it ends in a plain redraw.
 */
function ownsPending(data: unknown): boolean {
  if (!data || typeof data !== "object") {
    return true;
  }
  const kind = (data as { kind?: unknown }).kind;
  return isUndoData(data) || isTrialPending(data) || isLlamaPending(data) || kind === "modelDownload"
    || kind === "compare" || kind === "sheets" || kind === "report" || kind === "rescore"
    || kind === "ratings" || kind === "ratingsApply";
}

/** Build the controller over a set of file reads and a clock (the real ones in the extension). */
export function benchmarkController(files: BenchFiles, now: () => Date): TabController {
  return {
    id: "benchmark",
    // Setup, not Translate: comparing models is an optional setup step before the first translation.
    section: "pc",
    // The engine check says which models are downloaded; its result never replaces the benchmark's. The project
    // and review checks give a project comparison the project's name, languages and approval; the settings check
    // says which too-big models may still load.
    checks: ["prereq", "bench", "engines", "project", "review", "settings"],
    controls: [
      { fn: "bench_run.real", label: "Compare Models", gate: "model" },
      // The same command at full size.
      { fn: "bench_run.real", label: "Rate Models in Every Language", gate: "model" },
      { fn: "run.real", label: "Compare Models", gate: "model" },
      { fn: "engines.pull", label: "Download", gate: "download" },
      { fn: "llamacpp.install", label: "Install llama.cpp", gate: "download" },
      { fn: "llamacpp.download", label: "Download", gate: "download" },
      // The same make-default as the Engine tab, offered on the results.
      { fn: "engines.make_default", label: "Use This Model", gate: "write" },
      // Use This Size stores the llama.cpp model's size setting (no download, no model run), as Setup > Engine does.
      { fn: "llamacpp.quant", label: "Use This Size", gate: "write" },
      // The shared Undo of used translations (restore --run of their backup).
      { fn: "restore", label: "Undo", gate: "write" },
      { fn: "bench_run.dry_run", label: "Count Requests", gate: "read" },
      { fn: "engines.trial", label: "Compare with the Model in Use", gate: "model" },
      // A few texts in every language, nothing saved (tryTexts.ts).
      { fn: "try", label: "Try Texts", gate: "model" },
      { fn: "bench_blind_export", label: "Make Judging Sheets", gate: "write" },
      { fn: "bench_report", label: "Write Report", gate: "write" },
      { fn: "bench_rescore", label: "Score Results Again", gate: "write" },
      // A run's scores and ratings into the measured store: a preview of both, then the store, with Undo (R34: every
      // CLI function has its button; `models quality-import` and `models quality-undo` are these two clicks).
      { fn: "models.quality_import", label: "Add Results to Models", gate: "write" },
      // Its Undo (the shared Undo line of the ratings card): `models quality-undo` removes exactly the records it added.
      { fn: "models.quality_undo", label: "Undo", gate: "write" },
      // The controls that moved here from Setup > Engine (W4), each once: the ones above (Download, Use This Model,
      // Download of the larger model, Use This Size) are already declared with this tab's own wording.
      ...MODEL_CONTROLS.filter((c) => !OWN_FNS.includes(c.fn)),
    ],
    // The Engine view rides along as `engine` (W4): the screen draws the moved sections from it. It is built with this
    // tab's context, so the memory the moved ops write (a dismissed upgrade, the default-changed Undo, a refused
    // download's lookup) is the memory this state reads back.
    state: (ctx) => ({ ...(view(ctx) as Record<string, unknown>), engine: engineView(ctx), tryTexts: tryView(ctx) }),
    count: () => null,

    /** The card that owns each button, so its run bar, failure and question open beside the clicked button. */
    anchor(op, args, ctx) {
      // An Engine op the Models screen draws: the Engine controller names the card (its slots are drawn here).
      if (op.startsWith(ENGINE_PREFIX)) {
        return enginesController.anchor?.(op.slice(ENGINE_PREFIX.length), args, ctx) ?? null;
      }
      const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
      switch (op) {
        case "compare":
        case "checkAgain":
          return "setup";
        case "rate":
          return "count";
        case "download":
          // A size's row id is `<model id>@<size code>`: its card is its own row.
          return typeof a.id === "string" && listedModel(modelIdOf(a.id)) ? modelCard(a.id) : null;
        case "useSize": {
          // The click may sit in another row of the same model (the chosen size that is not on this PC).
          const at = typeof a.at === "string" && listedModel(modelIdOf(a.at)) ? a.at : a.id;
          return typeof at === "string" && listedModel(modelIdOf(at)) ? modelCard(at) : null;
        }
        case "preview":
          // Two Count Requests buttons: the one beside Compare Models, and the full-size test's under Advanced.
          return a.size === "small" ? "setup" : "count";
        case "sheets":
        case "report":
        case "rescore":
          return "tools";
        case "ratings":
          return RATINGS_CARD;
        case "useDefault":
          return useCard(a.at);
        default:
          // "Try {count} Texts" (tryTexts.ts) has its own card.
          return tryAnchor(op) ?? trialAnchor(op, args, ctx);
      }
    },

    /** Engine's upgrade card hands over the model (`{ trial: tag }`): it is chosen beside "Compare with", and ticked. */
    focus(args, ctx) {
      const tag = (args as { trial?: unknown } | null)?.trial;
      // A row of "Try {count} Texts" on Translate hands over its language: this project's texts in that language.
      const tried = (args as { language?: unknown } | null)?.language;
      if (typeof tried === "string" && projectName(ctx)) {
        compareLanguage(ctx, tried);
        return;
      }
      if (typeof tag !== "string") {
        return;
      }
      const data = dataOf(ctx);
      const id = trialChoose(tag, ctx, data ? tagsOf(data, selectionOf(ctx).size) : {});
      // A listed model is ticked too, so Compare includes it.
      // Fix: before the engine status arrived nothing counted as ticked, so this stored a choice of this one model
      // and unticked all the others. With no status nothing is stored; the usual ticks include it.
      if (id && data && enginesData(ctx)) {
        selectionOf(ctx).models = [...new Set([...chosenNow(ctx, data), id])];
      }
      memoryOf(ctx).openQuick = (memoryOf(ctx).openQuick || 0) + 1;
      ctx.refresh();
    },

    async handle(op, args, ctx) {
      // An op of a section that moved here from Setup > Engine: that controller does the work, with this tab's context
      // (its own click handling steps the context itself).
      if (op.startsWith(ENGINE_PREFIX)) {
        await enginesController.handle(op.slice(ENGINE_PREFIX.length), args, ctx);
        return;
      }
      // The ops below hand ctx to helpers that run: one click is one action, so a Stop ends all of it (steps.ts).
      ctx = stepped(ctx);
      // "Try {count} Texts" works without the comparison's results too. A row's "Compare Models" is this tab's own:
      // it chooses the project's texts in that language, so the Compare button above is one click from the answer.
      if (op === "tryNext" && (args as { step?: unknown } | null)?.step === "models") {
        const locale = (args as { locale?: unknown }).locale;
        if (typeof locale === "string" && projectLanguages(ctx).some((l) => l.locale === locale)) {
          compareLanguage(ctx, locale);
          return;
        }
      }
      if (isTryOp(op)) {
        tryHandle(op, args, ctx, "benchmark");
        return;
      }
      // The trial and the use of project translations work without the comparison's results.
      if (op.startsWith("trial") && (await trialHandle(op, args, ctx))) {
        return;
      }
      // "Check Again" reads the engine status: what is downloaded and how much memory is free.
      if (op === "checkAgain") {
        ctx.requestCheck("engines", "checkAgain");
        say(ctx, null);
        return;
      }
      const data = dataOf(ctx);
      // Before the first good check there is nothing to act on; the redraw ends the button's busy look.
      if (!data) {
        ctx.requestCheck("bench", op);
        ctx.refresh();
        return;
      }
      const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
      const memory = memoryOf(ctx);
      if (CHOICE_OPS.includes(op)) {
        choose(ctx, data, op, a);
        say(ctx, null);
        return;
      }
      if (op === "download") {
        const request = downloadRequest(ctx, data, selectionOf(ctx).size, a.id);
        // A row that offers no download now (it arrived meanwhile) only redraws.
        if (request) {
          ctx.askConfirm(request);
        } else {
          ctx.refresh();
        }
        return;
      }
      if (op === "useDefault") {
        await useModel(ctx, data, a);
        return;
      }
      if (op === "useSize") {
        await useSize(ctx, data, a);
        return;
      }
      if (op === "show") {
        memory.run = data.runs.find((r) => r.name === a.value)?.name;
        say(ctx, null);
        return;
      }
      if (op === "preview") {
        memory.note = null;
        const small = a.size === "small";
        const card = small ? "setup" : "count";
        await sizedRun(selectionOf(ctx), small ? "small" : "full", async () => {
          const total = await count(ctx, files, data, card);
          if (total !== null) {
            say(ctx, { level: "ok", key: "benchmark.note.previewed", params: { count: total }, card });
          }
        });
        return;
      }
      if (op === "compare") {
        await compare(ctx, files, data);
        return;
      }
      if (op === "rate") {
        // The rating is of the sample texts; with the project's texts chosen no button is drawn, so only redraw.
        if (selectionOf(ctx).textsFrom !== "sample") {
          ctx.refresh();
          return;
        }
        await sizedRun(selectionOf(ctx), "full", () => compare(ctx, files, data));
        return;
      }
      if (op !== "sheets" && op !== "report" && op !== "rescore" && op !== "ratings") {
        ctx.refresh();
        return;
      }
      const run = shownRun(ctx, data);
      if (!run) {
        say(ctx, { level: "attention", key: "benchmark.note.no_results", card: op === "ratings" ? RATINGS_CARD : "tools" });
        return;
      }
      // Replacing a judging sheet loses filled-in answers; the gear option asks before every file change.
      const replaces = op === "sheets" && run.sheets;
      if (replaces || ctx.option("run.confirmWrites")) {
        ctx.askConfirm({
          text: replaces ? ctx.t("Replace the judging sheets? Answers already filled in are lost.")
            : ctx.t("Write new files for the results of {name}?", { name: run.name }),
          action: replaces ? ctx.t("Replace Judging Sheets") : ctx.t("Write Files"),
          data: { kind: op, run: run.name } satisfies Pending,
        });
        return;
      }
      await tool(ctx, files, op, run, now);
    },

    // Run Again: a question for choices that changed since the blocked run would only be refused at its
    // click, so the card says that now.
    repeat(request, ctx) {
      // A blocked run of a moved Engine section asks its question again through the Engine controller.
      // The try asks nothing and writes nothing: its blocked run is asked again as it was.
      if (isTryPending(request.data)) {
        ctx.askConfirm(request);
        return;
      }
      if (!ownsPending(request.data)) {
        enginesController.repeat?.(request, ctx, { failedAt: "" });
        return;
      }
      const pending = request.data as Pending | TrialPending;
      const data = dataOf(ctx);
      const changed = !!data && ((pending.kind === "compare"
          && !sized(selectionOf(ctx), pending.size, () => sameArgs(ctx, data, pending.passes)))
        || (pending.kind === "trialPreview" && !sameModels(ctx, data, pending.models)));
      if (changed) {
        const rating = pending.kind === "compare" && pending.size === "full";
        say(ctx, { level: "attention", key: rating ? "benchmark.note.rate_changed" : "benchmark.note.changed", card: rating ? "count" : "setup" });
        return;
      }
      ctx.askConfirm(request);
    },

    async confirm(_confirmId, ctx) {
      // A confirmed click can start several runs (one per compared model), so a Stop ends all of it (steps.ts).
      // A question of a moved Engine section (a download of a listed model, Remove, Check This Model, the speed test)
      // is answered by the Engine controller; only this tab's own kinds are handled below.
      if (!ownsPending(ctx.confirmData()) && !isTryPending(ctx.confirmData())) {
        await enginesController.confirm?.(_confirmId, ctx);
        return;
      }
      ctx = stepped(ctx);
      const tried = ctx.confirmData();
      if (isTryPending(tried)) {
        await tryConfirm(tried, ctx);
        return;
      }
      const pending = ctx.confirmData() as Pending | TrialPending | DownloadPending | null;
      // The Undo of used translations, the two model runs of benchmarkTrial.ts and a llama.cpp step work without
      // the comparison's results, so they are answered before that data is asked for.
      if (isUndoData(pending)) {
        // A note about the import ("These results are already on the Models page") can now stand beside its
        // Undo, and would be false once the results are taken back, so it goes with the click.
        const memory = memoryOf(ctx);
        if ((ctx.confirmData() as { card?: string }).card === RATINGS_CARD && memory.note?.card === RATINGS_CARD) {
          memory.note = null;
        }
        await runUndo(ctx, pending);
        return;
      }
      if (isTrialPending(pending)) {
        await trialConfirm(pending, ctx);
        return;
      }
      if (isLlamaPending(pending)) {
        await runLlamaPending(pending, ctx);
        return;
      }
      if (pending?.kind === "modelDownload") {
        await runDownload(pending, ctx);
        return;
      }
      const data = dataOf(ctx);
      if (!pending || !data) {
        ctx.refresh();
        return;
      }
      if (pending.kind !== "compare") {
        const run = data.runs.find((r) => r.name === pending.run);
        const card = pending.kind === "ratings" || pending.kind === "ratingsApply" ? RATINGS_CARD : "tools";
        if (!run) {
          say(ctx, { level: "attention", key: "benchmark.note.no_results", card });
        } else if (pending.kind === "ratingsApply") {
          // The click that answers the preview's question: store the ratings.
          await applyRatings(ctx, files, run);
        } else {
          await tool(ctx, files, pending.kind, run, now);
        }
        return;
      }
      const rating = pending.size === "full";
      const card = rating ? "count" : "setup";
      // The run is at the size the click asked for; the size is put back when it ends.
      await sizedRun(selectionOf(ctx), pending.size, async () => {
        // The count shown was for these arguments; different choices need a new count.
        if (!sameArgs(ctx, data, pending.passes) || !ctx.translation) {
          say(ctx, { level: "attention", key: rating ? "benchmark.note.rate_changed" : "benchmark.note.changed", card });
          return;
        }
        memoryOf(ctx).note = null;
        const base = path.join(data.root, stamp(now()));
        const passes = pending.passes;
        // The contestants and sizes of each run, so the verdict card can name them once the results are read.
        const current = passesOf(ctx, data);
        const { ran, outcome } = await runPasses(ctx, passes, base, current);
        // Only a compare that fixed a size gets a verdict card; any other keeps the results table alone.
        memoryOf(ctx).compared = passes.some((_p, i) => Object.keys(ran.passes[i]?.quants || {}).length) ? ran : undefined;
        // Show the newest folder again: the one this run wrote.
        memoryOf(ctx).run = undefined;
        ctx.requestCheck("bench", "comparison ended");
        // A stopped Ollama is said on the run bar alone (ollamaBlocked), and so is a start refused because another model
        // run goes (model_busy): the bar carries its line and Show It, and a note here would say it twice.
        const last = outcome as RunOutcome;
        say(ctx, last.ok ? { level: "ok", key: "benchmark.note.compared", card }
          : ollamaBlocked(last) || last.cause?.code === "model_busy" ? null
            : { level: "problem", key: rating ? "benchmark.note.rate_failed" : "benchmark.note.step_failed", params: { reason: last.summary }, card });
      });
    },
  };
}

export const controller: TabController = benchmarkController(realFiles, () => new Date());
