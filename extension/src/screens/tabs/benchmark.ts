/*
 * Setup > Compare Models (plan 7.9; was Run > Benchmark): compare translation models on this PC. It sits in
 * Setup because it is an optional step after a model is installed and before the first translation (UI
 * reorganization plan 4.1); the tab id stays "benchmark" so links and saved state keep working.
 *
 * On opening it shows the last results by itself (check kind "bench"). One primary action, Run
 * Comparison, in two steps so the request count is always seen first:
 *
 *   1. the click runs a preview (`bench_run ... --dry-run`, contacts nothing) for exactly the chosen
 *      models and options, and reads its total;
 *   2. an inline bar says how many requests will be sent; only its click starts the real run, with
 *      --i-said-run-it and the owner go-ahead for that one process.
 *
 * When the total cannot be read, no bar appears and nothing can be started.
 *
 * The results offer one forward step, "Use {model} as Default" (plan 4.8): the best passing model that is on
 * this PC and not already the default. It runs the same `engines make-default` as the Engine tab, so no new
 * behavior exists here: no model is loaded, downloaded or run, and Engines keeps its Undo.
 *
 * Every trial of one model is here too (UI plan 4.8, work item 16; benchmarkTrial.ts): Engine's "Try {version} on
 * 20 Texts", moved here, and "Try on This Project's Texts", a preview that writes nothing to the project until the
 * person uses the translations (then with a backup and the shared Undo).
 *
 * Ordinary users choose size and models only; every other comparison option shows with the developer
 * functions. No vscode import.
 */
import { ollamaBlocked } from "../ollamaStart";
import { causeCard } from "../../causes";
import * as path from "path";

import { BenchData, BenchFiles, BenchPlan, BenchRun, BenchSize, CANDIDATE_IDS, DEFAULT_CANDIDATES, SIZES, modelName, parseTotal,
  realFiles, sheetsFolder } from "../../checks/kinds/bench";
import { CliLlama } from "../../checks/kinds/engines";
import { isLlamaTag, llamaUseArgs } from "./enginesLlamacpp";
import { CheckResult, PrereqData } from "../../checks/types";
import { stamp } from "../../logFile";
import { TabContext, TabController } from "../tab";
import { plan, stepped } from "../steps";
import { SpeedPending, speedConfirm, speedHandle, speedView, speedChanged } from "./benchmarkSpeed";
import { TRIAL_CARD, TrialPending, isTrialPending, trialConfirm, trialFocus, trialHandle, trialView } from "./benchmarkTrial";
import { isUndoData, runUndo, undoKey } from "../undo";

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
  size: BenchSize;
  /** null: the size's own default contestants. */
  models: string[] | null;
  /** Ticked developer values; an empty list means the standard. */
  lists: Record<ListKey, string[]>;
  languages: string[];
  picks: Partial<Record<PickKey, string>>;
  /** Test set file; "" is the standard set. */
  set: string;
  /** Contestant to "mode:output" for its full set; absent is the standard. */
  fullCombo: Record<string, string>;
}

/** What a confirm click carries back (kept in the extension, never sent to the screen). */
type Pending =
  | { kind: "compare"; args: string[]; models: number }
  | { kind: "sheets" | "report" | "rescore" | "send"; run: string };

/** The note under the actions: a catalog key of benchmark.en.json with its values. */
interface Note {
  // "neutral" is plain information nothing on screen can clear (style guide 7.11): no icon, no frame.
  level: "ok" | "neutral" | "attention" | "problem";
  key: string;
  params?: Record<string, string | number>;
}

interface Memory {
  selection?: Selection;
  /** The results folder shown, by name; absent is the newest. */
  run?: string;
  note?: Note | null;
  /** The last counted choices, so a developer choice shows its count after a preview. */
  counted?: { signature: string; total: number };
}

/** The starting choices: the small comparison of the size's own contestants. */
function blank(): Selection {
  return { size: "small", models: null, lists: { modes: [], outputs: [], phases: [] }, languages: [], picks: {}, set: "", fullCombo: {} };
}

const memoryOf = (ctx: TabContext): Memory => ctx.memory as Memory;

/** The current choices (made on first use). */
function selectionOf(ctx: TabContext): Selection {
  const memory = memoryOf(ctx);
  return (memory.selection = memory.selection || blank());
}

/** What this PC says about one contestant: on the PC or not, and whether it fits the free memory now (null: unknown). */
export interface Readiness {
  tag: string;
  installed: boolean | null;
  fitsNow: boolean | null;
}

/** True when nothing says the contestant cannot run now (unknown claims nothing, so it counts). */
function runnable(r: Readiness | undefined): boolean {
  return !r || (r.installed !== false && r.fitsNow !== false);
}

/**
 * The contestants a size compares when nothing is ticked. Fix (owner: "I cannot do a model compare"): the
 * default pair was A and B whatever this PC holds, and B (Index-Translate) was not installed, so the run skipped
 * it. Defaults that cannot run are left out and replaced by contestants that are on this PC and fit now: another
 * model first (a comparison of two models), then a second setting of the same model. Without readings (the engine
 * check not done yet) the size's own defaults stand.
 */
export function defaultCandidates(size: BenchSize, ready?: ReadonlyMap<string, Readiness>): string[] {
  const base = [...DEFAULT_CANDIDATES[size]];
  if (!ready || !ready.size) {
    return base;
  }
  const out = base.filter((id) => ready.has(id) && runnable(ready.get(id)));
  const sure = (id: string) => !out.includes(id) && ready.get(id)?.installed === true && runnable(ready.get(id));
  const tags = () => new Set(out.map((id) => ready.get(id)?.tag));
  // Another model first, then another setting of a model already chosen, until the size's count is reached.
  for (const pass of [true, false]) {
    for (const id of CANDIDATE_IDS) {
      if (out.length >= base.length) {
        break;
      }
      if (sure(id) && (!pass || !tags().has(ready.get(id)?.tag))) {
        out.push(id);
      }
    }
  }
  return out;
}

/** The contestants that will run: the ticked ones, else the size's defaults for this PC, in table order. */
export function chosenModels(sel: Selection, ready?: ReadonlyMap<string, Readiness>): string[] {
  const ids = sel.models ?? defaultCandidates(sel.size, ready);
  return CANDIDATE_IDS.filter((id) => ids.includes(id));
}

/**
 * The `bench_run` arguments of these choices, without --dry-run, --out or the run flag, so the preview
 * and the real run cannot differ. Developer choices count only while developer functions are shown.
 */
export function benchArgs(sel: Selection, dev: boolean, ready?: ReadonlyMap<string, Readiness>): string[] {
  const args = ["bench_run", "--size", sel.size, "--candidates", chosenModels(sel, ready).join(",")];
  if (!dev) {
    return args;
  }
  for (const key of Object.keys(DEV_LISTS) as ListKey[]) {
    if (sel.lists[key].length) {
      args.push(DEV_LISTS[key].flag, sel.lists[key].join(","));
    }
  }
  if (sel.languages.length) {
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
  const combos = chosenModels(sel, ready).filter((id) => sel.fullCombo[id]).map((id) => `${id}=${sel.fullCombo[id]}`);
  if (combos.length) {
    args.push("--full-combo", combos.join(","));
  }
  return args;
}

/**
 * The request count of these choices known without running anything: the sum of the preview counts
 * for standard choices, else the count of the last preview of exactly these choices, else null.
 */
export function knownRequests(sel: Selection, dev: boolean, data: BenchData, counted?: Memory["counted"],
                              ready?: ReadonlyMap<string, Readiness>): number | null {
  const args = benchArgs(sel, dev, ready);
  if (counted && counted.signature === JSON.stringify(args)) {
    return counted.total;
  }
  const ids = chosenModels(sel, ready);
  // Languages, ways of asking and the test set change the count; the stored counts are for the standard.
  const changed = dev && (sel.languages.length || sel.lists.modes.length || sel.lists.outputs.length || sel.lists.phases.length
    || sel.set || ids.some((id) => sel.fullCombo[id]) || (sel.picks.slots && sel.picks.slots !== "1"));
  const plan = data.plans[sel.size];
  if (changed || !plan || !ids.length || ids.some((id) => plan.counts[id] === undefined)) {
    return null;
  }
  return ids.reduce((sum, id) => sum + plan.counts[id], 0);
}

/** What the engine check knows about a model tag: on this PC, its size, and whether it fits the free memory now. */
interface Installed {
  installed: boolean | null;
  bytes: number | null;
  /** False only when the tool says it cannot load now (a llama.cpp size short of free memory); null otherwise. */
  fitsNow: boolean | null;
  /** The free memory it needs and the free memory now, GB, when it does not fit now. */
  needGb: number | null;
  freeGb: number | null;
}

/** What the installed-engine check knows about a model tag, or nulls. */
function installedOf(ctx: TabContext, tag: string): Installed {
  const engines = ctx.check<{ models?: { tag?: string; installed?: boolean | null; installed_size_bytes?: number | null;
    download_bytes?: number | null; size_gb?: number }[]; llamacpp?: CliLlama | null }>("engines");
  const llama = engines?.data?.llamacpp;
  // A model the hub runs through its own llama.cpp server: ready once llama.cpp and the chosen quant's files are there.
  if (llama && llama.model === tag) {
    const quant = llama.quants.find((q) => q.chosen);
    // The load's own memory check (fits_now): a size short of free memory is said before the run, not skipped in it.
    const fitsNow = quant?.fits_now === false ? false : quant?.fits_now === true ? true : null;
    return { installed: llama.next === "ready", bytes: quant ? quant.download_gb * 1e9 : null, fitsNow,
      needGb: fitsNow === false ? quant?.need_now_gb ?? null : null, freeGb: fitsNow === false ? llama.ram.free_gb : null };
  }
  const row = engines?.data?.models?.find((m) => m.tag === tag);
  const bytes = row ? row.installed_size_bytes ?? row.download_bytes ?? (row.size_gb ? row.size_gb * 1e9 : null) : null;
  // An Ollama model waits for free graphics memory during the run, so nothing is claimed about "now" here.
  return { installed: row?.installed ?? null, bytes: bytes ?? null, fitsNow: null, needGb: null, freeGb: null };
}

/** Each contestant's tag and readiness on this PC, for the default pair and the blocked line; empty before any check. */
function readyOf(ctx: TabContext, data: BenchData, size: BenchSize): Map<string, Readiness> {
  const plan: BenchPlan | null = data.plans[size] || data.plans.small || data.plans.full;
  const out = new Map<string, Readiness>();
  // Without the engine check nothing is known, and the size's own defaults stand.
  if (!plan || !ctx.check("engines")?.data) {
    return out;
  }
  for (const id of CANDIDATE_IDS) {
    const tag = plan.tags[id];
    if (tag && plan.counts[id] !== undefined) {
      const r = installedOf(ctx, tag);
      out.set(id, { tag, installed: r.installed, fitsNow: r.fitsNow });
    }
  }
  return out;
}

/** The readiness of the current size's contestants (data from the bench check). */
function readyNow(ctx: TabContext, data: BenchData): Map<string, Readiness> {
  return readyOf(ctx, data, selectionOf(ctx).size);
}

/** The contestant rows of the screen. */
function modelRows(ctx: TabContext, data: BenchData, sel: Selection): (object & { id: string; name: string; selected: boolean } & Installed)[] {
  const plan: BenchPlan | null = data.plans[sel.size] || data.plans.small || data.plans.full;
  const chosen = chosenModels(sel, readyNow(ctx, data));
  return CANDIDATE_IDS.filter((id) => !plan || plan.counts[id] !== undefined).map((id) => {
    const tag = plan?.tags[id] || "";
    return { id, name: tag ? modelName(tag) : id, tag, selected: chosen.includes(id), requests: plan?.counts[id] ?? null,
      ...installedOf(ctx, tag) };
  });
}

/**
 * The ticked contestants that cannot run now, each with why: not on this PC (fix: Download on Setup > Engine), or a
 * size that does not fit the free memory now (fix: a smaller size on Setup > Engine, or closing apps). Run Comparison
 * is held while any is ticked, and the line that names them carries both fixes (style guide 7.11).
 */
function blockedRows(ctx: TabContext, data: BenchData, sel: Selection): { id: string; name: string; why: "missing" | "memory";
  needGb: number | null; freeGb: number | null }[] {
  return modelRows(ctx, data, sel).filter((m) => m.selected && (m.installed === false || m.fitsNow === false))
    .map((m) => ({ id: m.id, name: m.name, why: m.installed === false ? "missing" as const : "memory" as const,
      needGb: m.needGb, freeGb: m.freeGb }));
}

/** The results folder shown: the chosen one, else the newest with numbers, else the newest. */
function shownRun(ctx: TabContext, data: BenchData): BenchRun | null {
  const name = memoryOf(ctx).run;
  return data.runs.find((r) => r.name === name) || data.runs.find((r) => r.report?.models.length) || data.runs[0] || null;
}

/** The best model of a results folder as the default to offer, and whether it is the default already. */
export interface DefaultPick {
  tag: string;
  name: string;
  /** True when the engine's default is this model already: then the screen says so instead of a button. */
  current: boolean;
}

/**
 * The model a results folder suggests as the default (plan 4.8), or null when it suggests none: the passing
 * model with the best meaning score, then the fewest broken texts. Null when no model passed (a failed gate
 * is no reason to switch), or when the best one is not on this PC: offering a lesser one would not be what
 * the comparison found, and Engines is where a model is downloaded.
 */
export function defaultPick(ctx: TabContext, run: BenchRun): DefaultPick | null {
  const passed = (run.report?.models || []).filter((m) => m.verdict === "pass" && m.tag);
  if (!passed.length) {
    return null;
  }
  // An unmeasured share sorts last: a model with no meaning score has not shown it is better.
  const best = [...passed].sort((a, b) => (b.good_rate ?? -1) - (a.good_rate ?? -1) || (a.broken_rate ?? 1) - (b.broken_rate ?? 1))[0];
  if (installedOf(ctx, best.tag).installed !== true) {
    return null;
  }
  // Tags are compared without case, as the Engine tab does (Ollama treats them so).
  const engines = ctx.check<{ default?: { model?: string }; llamacpp?: CliLlama | null }>("engines")?.data;
  // A llama.cpp model is the default when the engine's model setting names it (llamacpp status in_use).
  if (isLlamaTag(best.tag)) {
    return { tag: best.tag, name: modelName(best.tag), current: engines?.llamacpp?.in_use === true };
  }
  const engine = engines?.default?.model || "";
  return { tag: best.tag, name: modelName(best.tag), current: engine.toLowerCase() === best.tag.toLowerCase() };
}

/** The result of one folder as the chart draws it (no paths: file names only reach the screen as tokens). */
function resultView(ctx: TabContext, run: BenchRun): object {
  const report = run.report;
  const judgments = path.join(sheetsFolder(run.folder), "judgments.csv");
  const pick = defaultPick(ctx, run);
  return {
    name: run.name,
    started: run.started,
    size: run.size,
    rescored: run.rescored,
    error: run.error,
    errorLog: run.errorLog || null,
    errorRef: run.errorLog ? ctx.ref(run.errorLog) : null,
    date: report?.date ?? null,
    languages: report?.languages.length ?? null,
    models: (report?.models || []).map((m) => ({
      id: m.id, name: modelName(m.tag), tag: m.tag, mode: m.mode, broken: m.broken_rate, good: m.good_rate, wrong: m.wrong_rate,
      sample: m.sample, judged: m.judged, date: m.date, verdict: m.verdict, reasons: m.reasons,
    })),
    sheets: run.sheets,
    judged: (report?.models || []).reduce((sum, m) => sum + (m.judged || 0), 0),
    sheetRef: run.sheets ? ctx.ref(judgments) : null,
    reportRef: run.reportFile ? ctx.ref(run.reportFile) : null,
    // The forward step to the one model setting; the tag goes to the screen only to come back with the click.
    useDefault: pick && !pick.current ? { tag: pick.tag, name: pick.name } : null,
    // Already the default: a plain line instead of a button that would change nothing.
    isDefault: pick?.current ? pick.name : null,
  };
}

/**
 * "Use {model} as Default": the Engine tab's one-click make-default (owner ruling there: no confirmation),
 * for the model the shown results suggest. The screen's tag is untrusted, so only the current suggestion is
 * accepted; anything else (results changed, model removed) just redraws.
 */
async function useDefault(ctx: TabContext, data: BenchData, a: Record<string, unknown>): Promise<void> {
  const run = shownRun(ctx, data);
  const pick = run ? defaultPick(ctx, run) : null;
  if (!pick || pick.current || typeof a.tag !== "string" || a.tag.toLowerCase() !== pick.tag.toLowerCase()) {
    say(ctx, null);
    return;
  }
  // An earlier note must not stand while the default is saved.
  memoryOf(ctx).note = null;
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Making {version} the default", { version: pick.name }), script: "translate",
    // A llama.cpp model is chosen through the engine's model setting, as its Engine card does.
    args: isLlamaTag(pick.tag) ? llamaUseArgs(pick.tag) : ["engines", "make-default", pick.tag, "--format", "json"], log: "always" });
  // Engines reads the new default (and offers Undo there); this card's button goes once it has.
  ctx.requestCheck("engines", "makeDefault");
  // A failure is already on the run bar beside the button, so only success adds a line.
  say(ctx, outcome.ok ? { level: "ok", key: "benchmark.note.default", params: { model: pick.name } } : null);
}

/** The developer block, or null for ordinary users. */
function devView(ctx: TabContext, data: BenchData, sel: Selection): object | null {
  if (!ctx.dev) {
    return null;
  }
  return {
    lists: Object.fromEntries((Object.keys(DEV_LISTS) as ListKey[]).map((k) => [k, { values: DEV_LISTS[k].values, chosen: sel.lists[k] }])),
    languages: { values: data.plans.full?.languages || [], chosen: sel.languages },
    picks: Object.fromEntries((Object.keys(DEV_PICKS) as PickKey[]).map((k) =>
      [k, { values: DEV_PICKS[k].values, chosen: sel.picks[k] || DEV_PICKS[k].values[0] }])),
    // Sets go to the screen by file name; the path stays here.
    sets: { values: data.sets.map((f) => path.basename(f)), chosen: sel.set ? path.basename(sel.set) : "" },
    fullCombo: chosenModels(sel, readyNow(ctx, data)).map((id) => ({ id, chosen: sel.fullCombo[id] || "" })),
    combos: DEV_LISTS.modes.values.flatMap((m) => DEV_LISTS.outputs.values.map((o) => `${m}:${o}`)),
  };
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
  const ready = readyNow(ctx, data);
  return {
    status: "ready",
    // A failed recheck keeps the last good results on screen, marked with their own time.
    failure,
    checkedAt: result.ok ? result.at : result.lastGood?.at || null,
    translation: ctx.translation,
    size: sel.size,
    sizes: SIZES,
    models: modelRows(ctx, data, sel),
    modelsListed: !!(data.plans.small || data.plans.full),
    selected: chosenModels(sel, ready).length,
    // Ticked models that cannot run now: the setup card names them with their fixes and holds Run Comparison.
    blocked: blockedRows(ctx, data, sel),
    requests: knownRequests(sel, ctx.dev, data, memory.counted, ready),
    dev: devView(ctx, data, sel),
    speed: speedView(ctx, data),
    // The "Try a Model" card (benchmarkTrial.ts): the sample trial and the project preview of one model.
    trial: trialView(ctx),
    runs: data.runs.map((r) => ({ name: r.name, started: r.started, size: r.size, rescored: r.rescored })),
    result: run ? resultView(ctx, run) : null,
    note: memory.note || null,
  };
}

/** The check data a click works from; null before the first good check. */
function dataOf(ctx: TabContext): BenchData | null {
  const result = ctx.check<BenchData>("bench");
  return result ? (result.ok ? result.data : result.lastGood?.data || null) : null;
}

/** Show one line under the actions and redraw. */
function say(ctx: TabContext, note: Note | null): void {
  memoryOf(ctx).note = note;
  ctx.refresh();
}

/** Apply one choice from the screen; unknown values are ignored (the screen's messages are untrusted). */
function choose(ctx: TabContext, data: BenchData, op: string, a: Record<string, unknown>): void {
  const sel = selectionOf(ctx);
  const value = typeof a.value === "string" ? a.value : "";
  const key = typeof a.key === "string" ? a.key : "";
  const id = typeof a.id === "string" ? a.id : "";
  const on = a.on === true;
  const toggle = (list: readonly string[], item: string) => (on ? [...list.filter((x) => x !== item), item] : list.filter((x) => x !== item));
  if (op === "size" && (SIZES as readonly string[]).includes(value)) {
    sel.size = value as BenchSize;
  } else if (op === "model" && (CANDIDATE_IDS as readonly string[]).includes(id)) {
    sel.models = toggle(chosenModels(sel, readyNow(ctx, data)), id);
  } else if (op === "dropBlocked") {
    // "Leave Them Out": untick every model that cannot run now, so the rest can be compared at once.
    const blocked = new Set(blockedRows(ctx, data, sel).map((b) => b.id));
    sel.models = chosenModels(sel, readyNow(ctx, data)).filter((m) => !blocked.has(m));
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

/** The plain names of the chosen models, once each, for a sentence. */
function chosenNames(ctx: TabContext, data: BenchData, sel: Selection): string {
  const plan = data.plans[sel.size] || data.plans.small || data.plans.full;
  return [...new Set(chosenModels(sel, readyNow(ctx, data)).map((id) => (plan?.tags[id] ? modelName(plan.tags[id]) : id)))].join(", ");
}

/**
 * Run the preview of the current choices and return its total, or null (with the reason on screen).
 * Its full list goes to the log, which the run bar offers to open.
 */
async function preview(ctx: TabContext, files: BenchFiles, data: BenchData): Promise<number | null> {
  const sel = selectionOf(ctx);
  const ready = readyNow(ctx, data);
  const args = benchArgs(sel, ctx.dev, ready);
  if (!chosenModels(sel, ready).length) {
    say(ctx, { level: "attention", key: "benchmark.note.no_models" });
    return null;
  }
  const outcome = await ctx.run({ label: ctx.t("Counting the requests"), script: "translate", args: [...args, "--dry-run"], log: "always" });
  const total = outcome.ok && outcome.log ? parseTotal(files.read(outcome.log) || "") : null;
  if (total === null || total <= 0) {
    // A refused start (another run under way) has its own sentence; anything else means no count.
    say(ctx, outcome.ok ? { level: "problem", key: "benchmark.note.no_count" }
      : { level: "problem", key: "benchmark.note.not_counted", params: { reason: outcome.summary } });
    return null;
  }
  memoryOf(ctx).counted = { signature: JSON.stringify(args), total };
  return total;
}

/** Run one offline tool step on a results folder; true when it worked (else the reason is on screen). */
async function step(ctx: TabContext, label: string, args: string[]): Promise<boolean> {
  // The label names the step in the summary after Stop of a two-step tool (steps.ts).
  const outcome = await ctx.run({ label, script: "translate", args, log: "always", item: { id: label, name: label } });
  // Stopped: the run bar says so (with what was done and what not, for Send to Engine); a "step failed" note
  // beside it repeated the fact and called the owner's own Stop a failure.
  if (!outcome.ok && outcome.reason !== "cancel") {
    // Its own words, drawn in the results card where the tool's button is (not "the comparison did not finish").
    say(ctx, { level: "problem", key: "benchmark.note.tool_failed", params: { reason: outcome.summary } });
  }
  return outcome.ok;
}

/** The `bench_report` call of a folder, with the filled judging sheet when there is one. */
function reportArgs(files: BenchFiles, run: BenchRun): string[] {
  const judgments = path.join(sheetsFolder(run.folder), "judgments.csv");
  return ["bench_report", "--in", run.folder, "--out", path.join(run.folder, "report.md"),
    ...(files.exists(judgments) ? ["--judgments", judgments] : []), "--json"];
}

/** Run one of the four result tools, then read the results again. */
async function tool(ctx: TabContext, files: BenchFiles, kind: "sheets" | "report" | "rescore" | "send", run: BenchRun,
                    now: () => Date): Promise<void> {
  // "send" writes the report, then imports it: one action, so Stop on the first step ends it (steps.ts).
  ctx = stepped(ctx);
  const t = ctx.t;
  memoryOf(ctx).note = null;
  const set = run.set ? ["--set", run.set] : [];
  let done: Note | null = null;
  if (kind === "sheets") {
    const ok = await step(ctx, t("Making the judging sheets"), ["bench_blind_export", "--in", run.folder, "--out", sheetsFolder(run.folder), ...set]);
    done = ok ? { level: "ok", key: "benchmark.note.sheets" } : null;
  } else if (kind === "report") {
    done = (await step(ctx, t("Writing the report"), reportArgs(files, run))) ? { level: "ok", key: "benchmark.note.report" } : null;
  } else if (kind === "rescore") {
    const name = `${run.name}_rescored_${stamp(now())}`;
    const ok = await step(ctx, t("Scoring the results again"), ["bench_rescore", "--in", run.folder, "--out",
      path.join(path.dirname(run.folder), name), ...set]);
    if (ok) {
      // The new copy is what the user asked to see.
      memoryOf(ctx).run = name;
      done = { level: "ok", key: "benchmark.note.rescored" };
    }
  } else {
    // The scores are written fresh first, so judging filled in since the last report is included. Both steps
    // are named first, so a Stop on the report lists the sending as not done (steps.ts).
    plan(ctx, [t("Writing the report"), t("Sending the results to Engine")].map((label) => ({ id: label, name: label })));
    const ok = (await step(ctx, t("Writing the report"), reportArgs(files, run)))
      && (await step(ctx, t("Sending the results to Engine"), ["models", "quality-import", path.join(run.folder, "quality.v1.json")]));
    if (ok) {
      ctx.requestCheck("engines", "quality imported");
      done = { level: "ok", key: "benchmark.note.sent" };
    }
  }
  if (done) {
    memoryOf(ctx).note = done;
  }
  ctx.requestCheck("bench", kind);
  ctx.refresh();
}

/** Build the controller over a set of file reads and a clock (the real ones in the extension). */
export function benchmarkController(files: BenchFiles, now: () => Date): TabController {
  return {
    id: "benchmark",
    // Setup, not Translate: comparing models is an optional setup step before the first translation (plan 4.1).
    section: "setup",
    // The engine check says which models are installed; its result never replaces the benchmark's. The project
    // and review checks give the trial card the open project's registered name and its approval (benchmarkTrial.ts).
    checks: ["prereq", "bench", "engines", "project", "review"],
    controls: [
      { fn: "bench_run.dry_run", label: "Preview Requests", gate: "read" },
      { fn: "bench_run.real", label: "Run Comparison", gate: "model" },
      { fn: "bench_speed.dry_run", label: "Preview Speed Test", gate: "read" },
      { fn: "bench_speed.real", label: "Run Speed Test", gate: "model" },
      { fn: "bench_speed.report", label: "Write Speed Report", gate: "write" },
      { fn: "bench_blind_export", label: "Make Judging Sheets", gate: "write" },
      { fn: "bench_report", label: "Write Report", gate: "write" },
      { fn: "bench_rescore", label: "Score Results Again", gate: "write" },
      { fn: "models.quality_import", label: "Show Scores on Engine", gate: "write" },
      // The same make-default as the Engine tab, offered on the results (plan 4.8).
      { fn: "engines.make_default", label: "Use as Default", gate: "write" },
      // The trial card (plan 4.8, work item 16): Engine's trial, moved here, and the project preview with its accept.
      { fn: "engines.trial", label: "Try on 20 Texts", gate: "model" },
      { fn: "run.real", label: "Try on This Project's Texts", gate: "model" },
      // The shared Undo of the accepted preview (restore --run of its backup).
      { fn: "restore", label: "Undo", gate: "write" },
    ],
    state: view,
    count: () => null,

    /**
     * The card that owns each button, so its run bar, failure and question open beside the clicked
     * button instead of at the top of the screen: the setup card holds Compare and Preview, the results
     * card holds the tools that work on the shown results.
     */
    anchor(op, args) {
      // The speed settings card holds all of its own buttons.
      if (op.startsWith("speed")) {
        return "speed";
      }
      // The trial card holds its questions, run bars and the Undo of an accepted preview.
      if (op.startsWith("trial") || (op === "oneClick" && args === undoKey(TRIAL_CARD))) {
        return TRIAL_CARD;
      }
      switch (op) {
        case "compare":
        case "preview":
          return "setup";
        case "sheets":
        case "report":
        case "rescore":
        case "send":
        case "useDefault":
          return "results";
        default:
          return null;
      }
    },

    /** Engine's upgrade card hands over the model to try (`{ trial: tag }`); the trial card shows it chosen. */
    focus(args, ctx) {
      trialFocus(args, ctx);
    },

    async handle(op, args, ctx) {
      // The ops below hand ctx to helpers that run: one click is one action, so a Stop ends all of it (steps.ts).
      ctx = stepped(ctx);
      // The trial card works from the engine status alone, so a missing comparison result never blocks it.
      if (op.startsWith("trial")) {
        if (await trialHandle(op, args, ctx)) {
          return;
        }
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
      if (op.startsWith("speed")) {
        await speedHandle(op, args, ctx, data, files);
        return;
      }
      if (op === "useDefault") {
        await useDefault(ctx, data, a);
        return;
      }
      if (op === "show") {
        memory.run = data.runs.find((r) => r.name === a.value)?.name;
        say(ctx, null);
        return;
      }
      if (op === "size" || op === "model" || op === "dropBlocked" || op.startsWith("dev")) {
        choose(ctx, data, op, a);
        say(ctx, null);
        return;
      }
      if (op === "preview") {
        memory.note = null;
        const total = await preview(ctx, files, data);
        if (total !== null) {
          say(ctx, { level: "ok", key: "benchmark.note.previewed", params: { count: total } });
        }
        return;
      }
      if (op === "compare") {
        // The screen shows this button off; a message that arrives anyway starts nothing.
        if (!ctx.translation) {
          // Translation features are a build flag; no control here can turn them on, so this is info, not a warning.
          say(ctx, { level: "neutral", key: "benchmark.note.off" });
          return;
        }
        memory.note = null;
        const sel = selectionOf(ctx);
        // The screen holds the button while a ticked model cannot run; a click that arrives anyway starts nothing
        // and the setup card already names the models with their fixes.
        if (blockedRows(ctx, data, sel).length) {
          ctx.refresh();
          return;
        }
        const ready = readyNow(ctx, data);
        const exact = benchArgs(sel, ctx.dev, ready);
        const total = await preview(ctx, files, data);
        // No count, no question: nothing can be started without the number having been shown.
        if (total === null) {
          return;
        }
        ctx.askConfirm({
          text: ctx.t("Send {count} requests to models on this PC? Models: {models}. A failed answer is asked once more.",
            { count: total, models: chosenNames(ctx, data, sel) }),
          action: ctx.t("Send {count} Requests", { count: total }),
          data: { kind: "compare", args: exact, models: chosenModels(sel, ready).length } satisfies Pending,
        });
        return;
      }
      if (op !== "sheets" && op !== "report" && op !== "rescore" && op !== "send") {
        ctx.refresh();
        return;
      }
      const run = shownRun(ctx, data);
      if (!run) {
        say(ctx, { level: "attention", key: "benchmark.note.no_results" });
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
      const pending = request.data as Pending | SpeedPending | TrialPending;
      const known = dataOf(ctx);
      const args = benchArgs(selectionOf(ctx), ctx.dev, known ? readyNow(ctx, known) : undefined);
      if (pending.kind === "compare" && JSON.stringify(args) !== JSON.stringify(pending.args)) {
        say(ctx, { level: "attention", key: "benchmark.note.changed" });
        return;
      }
      if (pending.kind === "speed" && speedChanged(pending, ctx)) {
        return;
      }
      ctx.askConfirm(request);
    },

    async confirm(_confirmId, ctx) {
      const pending = ctx.confirmData() as Pending | SpeedPending | TrialPending | null;
      // The Undo of an accepted preview (one-click token, screens/undo.ts) and the trial card's two questions
      // work without the comparison's results, so they are answered before that data is asked for.
      if (isUndoData(pending)) {
        await runUndo(ctx, pending);
        return;
      }
      if (isTrialPending(pending)) {
        await trialConfirm(pending, ctx);
        return;
      }
      const data = dataOf(ctx);
      if (!pending || !data) {
        ctx.refresh();
        return;
      }
      if (pending.kind === "speed" || pending.kind === "speedSheets") {
        await speedConfirm(pending, ctx, data, files, now);
        return;
      }
      if (pending.kind !== "compare") {
        const run = data.runs.find((r) => r.name === pending.run);
        if (run) {
          await tool(ctx, files, pending.kind, run, now);
        } else {
          say(ctx, { level: "attention", key: "benchmark.note.no_results" });
        }
        return;
      }
      // The count shown was for these arguments; different choices need a new count.
      if (JSON.stringify(benchArgs(selectionOf(ctx), ctx.dev, readyNow(ctx, data))) !== JSON.stringify(pending.args)
        || !ctx.translation) {
        say(ctx, { level: "attention", key: "benchmark.note.changed" });
        return;
      }
      memoryOf(ctx).note = null;
      const out = path.join(data.root, stamp(now()));
      const outcome = await ctx.run({
        label: ctx.t("Comparing models"), script: "translate", args: [...pending.args, "--out", out, "--i-said-run-it"],
        // The click on this bar is the owner's go-ahead, for this one process.
        ownerGo: true, repeat: "confirm", log: "always",
      });
      // Show the newest folder again: the one this run wrote.
      memoryOf(ctx).run = undefined;
      ctx.requestCheck("bench", "comparison ended");
      // A stopped Ollama is said on the run bar alone (ollamaBlocked), and so is a start refused because another model
      // run goes (W6, model_busy): the bar carries its line and Show It, and a note here would say it twice.
      say(ctx, outcome.ok ? { level: "ok", key: "benchmark.note.compared" }
        : ollamaBlocked(outcome) || outcome.cause?.code === "model_busy" ? null
          : { level: "problem", key: "benchmark.note.step_failed", params: { reason: outcome.summary } });
    },
  };
}

export const controller: TabController = benchmarkController(realFiles, () => new Date());
