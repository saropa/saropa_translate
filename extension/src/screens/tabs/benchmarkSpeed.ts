/*
 * Setup > Engine, the closed "Speed test" section: requests at once (Ollama's parallel slots) against texts per
 * request (setting batch_size) on one model, through `translate.py bench_speed`.
 *
 * Same safety rule as the model comparison: a preview (`--dry-run`, contacts nothing) counts the
 * requests, an inline question says how many, and only its click starts the real run with
 * --i-said-run-it and the owner go-ahead for that one process.
 *
 * No vscode import.
 */
import * as path from "path";

import { ollamaBlocked } from "../ollamaStart";
import { BenchData, BenchFiles, DEFAULT_LANGUAGE, SpeedRun, parseSpeedRefusal, parseTotal, sheetsFolder } from "../../checks/kinds/bench";
import { stamp } from "../../logFile";
import { TabContext } from "../tab";

/** The choices of the card; the first value of each pick list is its default. */
export const SPEED_LISTS = { slots: ["1", "2", "4"], batches: ["1", "4"] } as const;
export const SPEED_PICKS = { size: ["small", "full"], repeats: ["1", "3"] } as const;
const LIST_FLAGS = { slots: "--slots", batches: "--batch-sizes" } as const;

type ListKey = keyof typeof SPEED_LISTS;
type PickKey = keyof typeof SPEED_PICKS;

export interface SpeedSelection {
  slots: string[];
  batches: string[];
  locale: string;
  size: string;
  repeats: string;
}

/** The line inside the card: a catalog key of benchmark.en.json; `fix` names the button that clears it. */
export interface SpeedNote {
  level: "ok" | "neutral" | "attention" | "problem";
  key: string;
  params?: Record<string, string | number>;
  fix?: "speedOne";
}

/** What a confirm click carries back. */
export type SpeedPending = { kind: "speed"; args: string[] } | { kind: "speedSheets"; run: string };

interface SpeedMemory {
  speed?: SpeedSelection;
  speedNote?: SpeedNote | null;
}

const memoryOf = (ctx: TabContext): SpeedMemory => ctx.memory as SpeedMemory;

/** The current choices (the whole comparison, small sample, on first use). */
export function speedSelection(ctx: TabContext): SpeedSelection {
  const memory = memoryOf(ctx);
  return (memory.speed = memory.speed || { slots: [...SPEED_LISTS.slots], batches: [...SPEED_LISTS.batches],
    locale: DEFAULT_LANGUAGE, size: SPEED_PICKS.size[0], repeats: SPEED_PICKS.repeats[0] });
}

/** The `bench_speed` arguments of these choices, so the preview and the run cannot differ. */
export function speedArgs(sel: SpeedSelection): string[] {
  return ["bench_speed", LIST_FLAGS.slots, sel.slots.join(","), LIST_FLAGS.batches, sel.batches.join(","),
    "--locale", sel.locale, "--size", sel.size, "--repeats", sel.repeats];
}

/** The languages offered: those of the test set, always with the default one. */
function languages(data: BenchData): string[] {
  return [...new Set([DEFAULT_LANGUAGE, ...(data.plans.full?.languages || [])])].sort();
}

/** The speed test's numbers and test languages from the "bench" check (this one's, or the last good beside a failure). */
export function speedData(ctx: TabContext): BenchData | null {
  const result = ctx.check<BenchData>("bench");
  return result ? (result.ok ? result.data : result.lastGood?.data || null) : null;
}

/**
 * The closed "Speed test" section of Setup > Engine: still being read, unreadable (with its line and log, and Try
 * Again as the fix), or the choices and last result.
 */
export function speedSection(ctx: TabContext): { state: "ready" | "checking" | "failed"; translation: boolean; logRef: string | null;
  note: SpeedNote | null; view: object | null } {
  const translation = ctx.translation;
  const data = speedData(ctx);
  // With data the note is part of the view; without it the section still has to say what the last click did.
  if (data) {
    return { state: "ready", translation, logRef: null, note: null, view: speedView(ctx, data) };
  }
  const note = memoryOf(ctx).speedNote || null;
  const result = ctx.check<BenchData>("bench");
  if (!result) {
    return { state: "checking", translation, logRef: null, note, view: null };
  }
  const error = result.ok ? null : result.error;
  return { state: "failed", translation, logRef: error?.log ? ctx.ref(error.log) : null, note, view: null };
}

/**
 * A confirm click that arrived with no data to work from: say in the section that nothing ran, and read it again.
 * Fix: such a click did nothing visible.
 */
export function speedNothingRun(ctx: TabContext): void {
  ctx.requestCheck("bench", "speed confirm");
  say(ctx, { level: "attention", key: "benchmark.speed.note.nothing_run" });
}

/** The part of that section drawn from good data. */
export function speedView(ctx: TabContext, data: BenchData): object {
  const sel = speedSelection(ctx);
  const run = data.speed || null;
  const judgments = run ? path.join(sheetsFolder(run.folder), "judgments.csv") : "";
  const doc = run?.doc || null;
  return {
    lists: { slots: { values: SPEED_LISTS.slots, chosen: sel.slots }, batches: { values: SPEED_LISTS.batches, chosen: sel.batches } },
    languages: { values: languages(data), chosen: sel.locale },
    picks: { size: { values: SPEED_PICKS.size, chosen: sel.size }, repeats: { values: SPEED_PICKS.repeats, chosen: sel.repeats } },
    ready: sel.slots.length > 0 && sel.batches.length > 0,
    note: memoryOf(ctx).speedNote || null,
    result: run ? {
      name: run.name, error: run.error, errorLog: run.errorLog || null, errorRef: run.errorLog ? ctx.ref(run.errorLog) : null,
      sheets: run.sheets, sheetRef: run.sheets ? ctx.ref(judgments) : null,
      reportRef: doc?.report ? ctx.ref(doc.report) : null,
      locale: doc?.locale ?? null, strings: doc?.strings ?? null, started: doc?.started ?? null, complete: doc?.complete ?? false,
      best: doc?.best ?? null, rows: doc?.rows || [],
    } : null,
  };
}

/** Show one line inside the card and redraw. */
function say(ctx: TabContext, note: SpeedNote | null): void {
  memoryOf(ctx).speedNote = note;
  ctx.refresh();
}

/** Apply one choice; unknown values are ignored (the screen's messages are untrusted). */
function choose(ctx: TabContext, data: BenchData, op: string, a: Record<string, unknown>): void {
  const sel = speedSelection(ctx);
  const key = typeof a.key === "string" ? a.key : "";
  const value = typeof a.value === "string" ? a.value : "";
  if (op === "speedList" && Object.prototype.hasOwnProperty.call(SPEED_LISTS, key)
    && (SPEED_LISTS[key as ListKey] as readonly string[]).includes(value)) {
    const rest = sel[key as ListKey].filter((x) => x !== value);
    // Kept in the offered order, so the same ticks always give the same arguments.
    sel[key as ListKey] = (SPEED_LISTS[key as ListKey] as readonly string[]).filter((x) => rest.includes(x) || (a.on === true && x === value));
  } else if (op === "speedPick" && key === "locale" && languages(data).includes(value)) {
    sel.locale = value;
  } else if (op === "speedPick" && Object.prototype.hasOwnProperty.call(SPEED_PICKS, key)
    && (SPEED_PICKS[key as PickKey] as readonly string[]).includes(value)) {
    sel[key as PickKey] = value;
  } else if (op === "speedOne") {
    // The fix for a refused slot count: one request at a time needs no server setting.
    sel.slots = ["1"];
  }
}

/** Preview the choices: their request count, or null with the reason and its fix in the card. */
async function preview(ctx: TabContext, files: BenchFiles, forRun: boolean): Promise<number | null> {
  const sel = speedSelection(ctx);
  if (!sel.slots.length || !sel.batches.length) {
    say(ctx, { level: "attention", key: "benchmark.speed.note.pick" });
    return null;
  }
  const outcome = await ctx.run({ label: ctx.t("Counting the requests"), script: "translate", args: [...speedArgs(sel), "--dry-run"], log: "always" });
  const output = outcome.ok && outcome.log ? files.read(outcome.log) || "" : "";
  const total = outcome.ok ? parseTotal(output) : null;
  if (total === null || total <= 0) {
    say(ctx, outcome.ok ? { level: "problem", key: "benchmark.speed.note.no_count" }
      : { level: "problem", key: "benchmark.note.not_counted", params: { reason: outcome.summary } });
    return null;
  }
  // The tool would refuse these slot counts: say the fix now instead of asking to run.
  if (parseSpeedRefusal(output)) {
    say(ctx, { level: "attention", key: "benchmark.speed.note.slots", params: { count: total, slots: sel.slots[sel.slots.length - 1] }, fix: "speedOne" });
    return null;
  }
  if (!forRun) {
    say(ctx, { level: "ok", key: "benchmark.note.previewed", params: { count: total } });
  }
  return total;
}

/** Make the judging sheets of a test, or write its report with the ratings filled in. */
async function tool(ctx: TabContext, files: BenchFiles, kind: "speedSheets" | "speedReport", run: SpeedRun): Promise<void> {
  const sheets = sheetsFolder(run.folder);
  const judgments = path.join(sheets, "judgments.csv");
  const args = kind === "speedSheets" ? ["bench_blind_export", "--in", run.folder, "--out", sheets]
    : ["bench_speed", "--report", run.folder, ...(files.exists(judgments) ? ["--judgments", judgments] : [])];
  const outcome = await ctx.run({ label: kind === "speedSheets" ? ctx.t("Making the judging sheets") : ctx.t("Writing the report"),
    script: "translate", args, log: "always" });
  ctx.requestCheck("bench", kind);
  say(ctx, outcome.ok ? { level: "ok", key: kind === "speedSheets" ? "benchmark.note.sheets" : "benchmark.note.report" }
    : { level: "problem", key: "benchmark.note.tool_failed", params: { reason: outcome.summary } });
}

/** One click of the card (every op starts with "speed"). */
export async function speedHandle(op: string, args: unknown, ctx: TabContext, data: BenchData, files: BenchFiles): Promise<void> {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  if (op === "speedList" || op === "speedPick" || op === "speedOne") {
    choose(ctx, data, op, a);
    say(ctx, null);
    return;
  }
  memoryOf(ctx).speedNote = null;
  if (op === "speedPreview") {
    await preview(ctx, files, false);
    return;
  }
  if (op === "speedRun") {
    if (!ctx.translation) {
      // A build flag no control here can change, so this is info, not a warning.
      say(ctx, { level: "neutral", key: "benchmark.note.off" });
      return;
    }
    const exact = speedArgs(speedSelection(ctx));
    const total = await preview(ctx, files, true);
    // No count, no question.
    if (total === null) {
      return;
    }
    ctx.askConfirm({
      text: ctx.t("Send {count} requests to the model on this PC and time each setting? A failed answer is asked again.", { count: total }),
      action: ctx.t("Send {count} Requests", { count: total }),
      data: { kind: "speed", args: exact } satisfies SpeedPending,
      // Owner ruling: the button's click is the go-ahead for a reversible timing run (progress and Stop in the card).
      direct: true,
    });
    return;
  }
  const run = data.speed;
  if ((op !== "speedSheets" && op !== "speedReport") || !run) {
    say(ctx, { level: "attention", key: "benchmark.speed.note.no_results" });
    return;
  }
  // Replacing a judging sheet loses filled-in answers.
  if (op === "speedSheets" && run.sheets) {
    ctx.askConfirm({ text: ctx.t("Replace the judging sheets? Answers already filled in are lost."),
      action: ctx.t("Replace Judging Sheets"), data: { kind: "speedSheets", run: run.name } satisfies SpeedPending });
    return;
  }
  await tool(ctx, files, op, run);
}

/** True, and said in the card, when the choices no longer match the ones a question was asked for. */
export function speedChanged(pending: { args: string[] }, ctx: TabContext): boolean {
  if (JSON.stringify(speedArgs(speedSelection(ctx))) === JSON.stringify(pending.args)) {
    return false;
  }
  say(ctx, { level: "attention", key: "benchmark.speed.note.changed" });
  return true;
}

/** The confirm click of this card. */
export async function speedConfirm(pending: SpeedPending, ctx: TabContext, data: BenchData, files: BenchFiles, now: () => Date): Promise<void> {
  if (pending.kind === "speedSheets") {
    if (data.speed?.name === pending.run) {
      await tool(ctx, files, "speedSheets", data.speed);
    } else {
      say(ctx, { level: "attention", key: "benchmark.speed.note.no_results" });
    }
    return;
  }
  // The count shown was for these arguments; different choices need a new count.
  if (JSON.stringify(speedArgs(speedSelection(ctx))) !== JSON.stringify(pending.args) || !ctx.translation) {
    say(ctx, { level: "attention", key: "benchmark.speed.note.changed" });
    return;
  }
  memoryOf(ctx).speedNote = null;
  const out = path.join(path.dirname(data.root), "speed_tests", stamp(now()));
  const outcome = await ctx.run({ label: ctx.t("Timing the settings"), script: "translate",
    args: [...pending.args, "--out", out, "--i-said-run-it"],
    // The click on this bar is the owner's go-ahead, for this one process.
    ownerGo: true, repeat: "confirm", log: "always" });
  ctx.requestCheck("bench", "speed test ended");
  // A stopped Ollama is said on the run bar alone (ollamaBlocked), and so is a start refused because another model
  // run goes (W6, model_busy): the bar carries its line and Show It, and a note here would say it twice.
  say(ctx, outcome.ok ? { level: "ok", key: "benchmark.speed.note.done" }
    : ollamaBlocked(outcome) || outcome.cause?.code === "model_busy" ? null
      : { level: "problem", key: "benchmark.speed.note.failed", params: { reason: outcome.summary } });
}
