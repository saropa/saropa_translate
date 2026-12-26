/*
 * Check > Problems, "Fix All": one click that works through every language (owner: "i want to fix EVERYTHING"). In order:
 *
 *   1. Fix by rule      every rule repair of every language (`repair --apply`: a backup, and an Undo line in this card).
 *   2. Translate again  the texts that still fail are sent to the local model (`redo run --select`): each old text stays
 *                       until its new one passes the checks, and Review can put old texts back.
 *   3. AI brief         `handover make --combined` for what is left: one file to paste into an AI coding tool.
 *   4. Check Result     pressed by the person after the AI tool edited the files: `handover check` per brief.
 *
 * The click is a one-click token, redeemed like the Translate button's: it is the owner's go-ahead for this one model
 * run and no other. The steps run one after the other, so the flow never starts a second run beside itself; while it
 * runs, the tab's other run buttons are refused with a plain sentence (busyLine).
 *
 * No vscode import: tested without VS Code.
 */
import { RunState } from "../protocol";
import { RunOutcome } from "../runService";
import { TabContext, TabRunRequest } from "../tab";
import { stepped } from "../steps";
import { runBeforeSteps } from "./afterRunSteps";
import { CardNote, cardOf, checkBrief, handoverHooks, makeAllBriefs } from "./problemsHandover";
import { HELD, MAYBE_USED, NOT_IN_CATALOG, RowView, canRetranslate, countTexts, splitFixes } from "./problemsModel";
import { redoRunArgs, selectionJson } from "./reviewModel";
import { reportError, t as plainT } from "../../errorReport";

/** The card's anchor: the run bar, notices and Undo lines of the flow open under its button (style guide 7.14). */
export const FIX_EVERYTHING_ANCHOR = "fixeverything";

/** The one-click key of the Fix All button: redeeming its token is the go-ahead for the flow's one model run. */
export const FIX_EVERYTHING_KEY = "everything";

/** The ops of the card's other buttons. */
export const FIX_EVERYTHING_OPS = ["fixEverythingStop", "fixEverythingCheck", "fixEverythingCopy", "fixEverythingClose"];

/** A step's state, as the card draws it. */
export type AllStep = "waiting" | "running" | "done" | "none" | "stopped" | "failed";

/** The flow as the tab remembers it. */
interface Flow {
  rules: AllStep;
  model: AllStep;
  brief: AllStep;
  check: AllStep;
  startedAt: string;
  /** When the running segment started; null while the flow waits for the person or is over. */
  segmentSince: string | null;
  workMs: number;
  /** Texts with a problem when the flow started. */
  total: number;
  ruleFixed: number;
  /** Texts sent to the model. */
  sent: number;
  /** The model run's own counts while it runs, or null. */
  progress: { done: number; total: number } | null;
  /** Texts in the briefs, and after Check Result how many of them the AI tool fixed. */
  briefTexts: number;
  aiFixed: number | null;
  /** The run under way, for Stop; and whether Stop was pressed. */
  runId: string | null;
  stopAsked: boolean;
  keys: string[];
  combined: string;
  /** Lines of the flow's own (what failed, why, what to do), in step order. */
  notes: CardNote[];
}

/** The flow's memory part. */
interface Memory {
  fixEverything?: Flow | null;
}

function flowOf(ctx: TabContext): Flow | null {
  return (ctx.memory as Memory).fixEverything ?? null;
}

/** What problems.ts hands to the flow: its rows, gates and the writes it already has. */
export interface FixAllDeps {
  /** The tab's rows now. */
  rows(): RowView[];
  /** Read the uncut list when the check cut its list; false: the counts are floors. */
  loadEverything(): Promise<boolean>;
  /** True (the tab has said why, with its button) when a write would be refused. */
  blocked(ctx: TabContext): boolean;
  /** Fix by rule with a backup and an Undo line. */
  fix(ctx: TabContext, rows: RowView[]): Promise<{ written: string[]; answered: boolean; canceled: boolean }>;
}

/** A text with something wrong in its saved translation (not missing, unused, held or known). */
export function isFailed(r: RowView): boolean {
  return !r.known && r.kind !== "missing" && r.kind !== "unused" && r.kind !== MAYBE_USED && r.kind !== NOT_IN_CATALOG && r.kind !== HELD;
}

/** True while the flow's automatic steps run. */
export function fixingEverything(ctx: TabContext): boolean {
  return !!flowOf(ctx)?.segmentSince;
}

// ---- the view ---------------------------------------------------------------------------------------

/** What the Fix All card draws. */
export interface FixEverythingView {
  /** The button: null while a flow runs or when nothing is wrong. */
  offer: { token: string; texts: number; languages: number; model: boolean; atLeast: boolean } | null;
  flow: {
    stage: "running" | "waiting" | "halted" | "done";
    rules: AllStep;
    model: AllStep;
    brief: AllStep;
    check: AllStep;
    startedAt: string;
    runningSince: string | null;
    workMs: number;
    progress: { done: number; total: number } | null;
    stopping: boolean;
    results: string[];
    combined: { path: string; ref: string } | null;
    canCheck: boolean;
    notes: CardNote[];
  } | null;
}

/** The card's view. `cut` says the listed rows are not all of the project's. */
export function fixEverythingView(ctx: TabContext, rows: readonly RowView[], cut: boolean, busy: boolean): FixEverythingView {
  const failed = rows.filter(isFailed);
  const f = flowOf(ctx);
  // No button while this flow (or a Fix This Language) runs: a second one would collide with it.
  const offer = !busy && failed.length && ctx.project
    ? { token: ctx.oneClick?.(FIX_EVERYTHING_KEY, { kind: "fixEverything" }) ?? "", texts: countTexts(failed),
      languages: new Set(failed.map((r) => r.locale)).size, model: ctx.translation !== false, atLeast: cut }
    : null;
  if (!f) {
    return { offer, flow: null };
  }
  const running = !!f.segmentSince;
  const halted = !running && [f.rules, f.model, f.brief].includes("stopped");
  const stage = running ? "running" : halted || f.brief === "failed" || f.rules === "failed" ? "halted"
    : f.check === "waiting" && f.keys.length ? "waiting" : "done";
  // Each result is one whole sentence, so none is built from fragments (style guide 3.4).
  const results: string[] = [];
  if (f.rules === "done") {
    results.push(ctx.t("Fixed by rule: {count} of {total} texts.", { count: f.ruleFixed, total: f.total }));
  }
  if (f.model === "done") {
    results.push(ctx.t("Translated again with the local model: {count} texts. Old texts can be put back on [Review](tab:review).", { count: f.sent }));
  }
  if (f.brief === "done") {
    results.push(ctx.t("Left for your AI coding tool: {count} texts.", { count: f.briefTexts }));
  }
  if (f.brief === "none") {
    results.push(ctx.t("No text is left for an AI coding tool."));
  }
  if (f.aiFixed !== null) {
    results.push(ctx.t("Check Result: your AI tool fixed {count} of {total} texts.", { count: f.aiFixed, total: f.briefTexts }));
  }
  return { offer, flow: { stage, rules: f.rules, model: f.model, brief: f.brief, check: f.check, startedAt: f.startedAt,
    runningSince: f.segmentSince, workMs: f.workMs, progress: f.progress, stopping: running && f.stopAsked, results,
    combined: f.combined ? { path: f.combined, ref: ctx.ref(f.combined) } : null, canCheck: !running && f.keys.length > 0,
    notes: f.notes } };
}

// ---- the steps --------------------------------------------------------------------------------------

/**
 * The context the flow runs with: each run reports its id and counts to the flow (Stop and progress), and after Stop no
 * further run starts, also when Stop fell between two runs.
 */
function watched(ctx: TabContext, f: Flow): TabContext {
  const base = stepped(ctx);
  const onState = (state: Readonly<RunState>): void => {
    f.runId = state.id;
    // Counts belong to the model step only; a repair or a brief has none worth drawing.
    if (f.model === "running" && state.total) {
      f.progress = { done: state.done ?? 0, total: state.total };
    }
    // Stop was pressed before the run had an id to stop: it is stopped as soon as it has one.
    if (f.stopAsked) {
      base.stopRun?.(state.id);
    }
    base.refresh();
  };
  const derived = Object.create(base) as TabContext;
  Object.defineProperty(derived, "run", { enumerable: true, value: async (request: TabRunRequest): Promise<RunOutcome> => {
    if (f.stopAsked) {
      return { ok: false, code: null, reason: "cancel", json: null, log: null, summary: "" };
    }
    try {
      return await base.run({ ...request, onState });
    } finally {
      f.runId = null;
    }
  } });
  return derived;
}

/** A line of the flow, with no path or button unless given. */
function note(tone: CardNote["tone"], text: string, logRef: string | null = null): CardNote {
  return { tone, text, path: null, ref: null, logRef, fix: null };
}

/** The flow ends here by Stop: the step says so and later steps stay waiting. */
function stopHere(ctx: TabContext, f: Flow, step: "rules" | "model" | "brief"): void {
  f[step] = "stopped";
  f.notes.push(note("neutral", ctx.t("Stopped. What was already written stays, and its Undo is in this card. Press Fix All to go on.")));
}

/** Fix All, after its click: steps 1 to 3; step 4 waits for the person's Check Result. */
export async function fixEverything(ctx: TabContext, project: string, deps: FixAllDeps): Promise<void> {
  const before = flowOf(ctx);
  // Already running: only a stale click gets here, and the card already shows the progress.
  if (before?.segmentSince) {
    ctx.refresh();
    return;
  }
  const f: Flow = { rules: "waiting", model: "waiting", brief: "waiting", check: "waiting", startedAt: new Date().toISOString(),
    segmentSince: new Date().toISOString(), workMs: 0, total: 0, ruleFixed: 0, sent: 0, progress: null, briefTexts: 0, aiFixed: null,
    runId: null, stopAsked: false, keys: [], combined: "", notes: [] };
  (ctx.memory as Memory).fixEverything = f;
  ctx.refresh();
  // One action: after Stop, no later step starts a run (steps.ts).
  ctx = stepped(ctx);
  const run = watched(ctx, f);
  try {
    // The whole list first: the check cuts its list, and texts left out of it would be left unfixed.
    const complete = await deps.loadEverything();
    // Taken before any write: the project is checked again after step 1, and the list is cut again until re-read.
    const failed = deps.rows().filter(isFailed);
    f.total = countTexts(failed);
    if (!complete) {
      f.notes.push(note("neutral", ctx.t("The full list could not be read, so only the listed texts are sent to the model. The brief still holds all that is left.")));
    }
    if (deps.blocked(run)) {
      // The tab's own line above carries the button (Allow Changes or Reload Window).
      f.rules = "stopped";
      f.notes.push(note("neutral", ctx.t("Stopped before anything was changed. Use [the button in the line above](here:prev), then press Fix All.")));
      return;
    }
    const written = await rulesStep(run, f, failed, deps);
    if (written === null) {
      return;
    }
    if (!await modelStep(run, f, project, failed.filter((r) => !written.has(r.id) && canRetranslate(r)))) {
      return;
    }
    await briefStep(run, f, project);
  } finally {
    // A throw is logged and drawn by the host; the flow must never stay "running" after it.
    if (f.segmentSince) {
      f.workMs += Math.max(0, Date.now() - Date.parse(f.segmentSince));
    }
    f.segmentSince = null;
    f.progress = null;
    ctx.requestCheck("project", "fix all");
    ctx.requestCheck("review", "fix all");
    ctx.refresh();
  }
}

/** Step 1: every rule fix. The ids written, or null when the flow ends here. */
async function rulesStep(ctx: TabContext, f: Flow, rows: RowView[], deps: FixAllDeps): Promise<Set<string> | null> {
  const byRule = splitFixes(rows).byRule;
  if (!byRule.length) {
    f.rules = "none";
    return new Set();
  }
  f.rules = "running";
  ctx.refresh();
  const done = await deps.fix(ctx, byRule);
  const written = new Set(done.written);
  f.ruleFixed = countTexts(byRule.filter((r) => written.has(r.id)));
  if (f.stopAsked || done.canceled) {
    stopHere(ctx, f, "rules");
    return null;
  }
  if (!done.answered) {
    f.rules = "failed";
    f.notes.push(note("bad", ctx.t("The rule fixes did not finish, so no model ran and no brief was made. [The line above](here:prev) says why.")));
    return null;
  }
  f.rules = "done";
  return written;
}

/**
 * Step 2: the texts that still fail go to the local model, in one run. A failure is said and the brief is still made
 * (it holds these texts too); false only when the person stopped or paused the run.
 */
async function modelStep(ctx: TabContext, f: Flow, project: string, rows: RowView[]): Promise<boolean> {
  // The project's own steps and the model run are one action: Stop between them holds (steps.ts).
  ctx = stepped(ctx);
  // One entry per text: two checks on one text are two rows but one translation.
  const texts = [...new Map(rows.map((r) => [`${r.resource}|${r.locale}|${r.key}`, r])).values()];
  if (ctx.translation === false || !texts.length) {
    f.model = "none";
    return true;
  }
  f.model = "running";
  ctx.refresh();
  // The project's steps set to run before a translation run go first, as for a redo on Review.
  const prior = ctx.modelBusy?.() ? { ok: true as const } : await runBeforeSteps(ctx);
  if (f.stopAsked || (!prior.ok && prior.stopped)) {
    stopHere(ctx, f, "model");
    return false;
  }
  if (!prior.ok) {
    f.model = "failed";
    f.notes.push(note("bad", ctx.t("No model ran. {why} The brief below includes these texts.",
      { why: prior.line }), prior.log ? ctx.ref(prior.log) : null));
    return true;
  }
  let file: string;
  try {
    file = fixAllFiles.writeTemp(selectionJson(texts));
  } catch (err) {
    // The list of texts could not be saved: no run starts, and the brief still takes these texts.
    reportError("problems fix all selection", err, { what: plainT("The selection could not be saved."), quiet: true });
    f.model = "failed";
    f.notes.push(note("bad", ctx.t("No model ran: the list of texts could not be saved in this PC's temporary folder. Free some disk space, then press Fix All.")));
    return true;
  }
  f.sent = texts.length;
  f.progress = { done: 0, total: texts.length };
  let outcome: RunOutcome | null = null;
  try {
    outcome = await ctx.run({ label: ctx.t("Translating the failed texts again"), script: "translate",
      args: redoRunArgs(project, file, null, undefined, new Date().toISOString()), ownerGo: true, repeat: "never",
      writesProject: true, writesLocales: [...new Set(texts.map((r) => r.locale))], log: "always", files: [file] });
  } finally {
    // A paused run keeps its selection for Resume; every other end removes it.
    if (outcome?.reason !== "paused") {
      fixAllFiles.removeTemp(file);
    }
  }
  f.progress = null;
  if (f.stopAsked || outcome.reason === "cancel") {
    stopHere(ctx, f, "model");
    return false;
  }
  if (outcome.reason === "paused") {
    f.model = "stopped";
    f.notes.push(note("neutral", ctx.t("The model run is paused. Resume it on [Activity](tab:activity), then press Fix All.")));
    return false;
  }
  if (!outcome.ok) {
    // The run bar under this card carries the cause's own fix button (Start Ollama and the like).
    f.model = "failed";
    f.notes.push(note("bad", ctx.t("The model run failed. {why} The brief below includes these texts. Clear the cause, then press Fix All.",
      { why: outcome.message || outcome.summary }), outcome.log ? ctx.ref(outcome.log) : null));
    return true;
  }
  f.model = "done";
  return true;
}

/** Step 3: one brief file for everything left (its backup is made first by the tool). */
async function briefStep(ctx: TabContext, f: Flow, project: string): Promise<void> {
  f.brief = "running";
  ctx.refresh();
  const made = await makeAllBriefs(ctx, project);
  f.keys = made.keys;
  f.combined = made.combined;
  f.briefTexts = made.keys.reduce((sum, key) => sum + (cardOf(ctx, key)?.items ?? 0), 0);
  if (f.stopAsked || made.end === "canceled") {
    stopHere(ctx, f, "brief");
    return;
  }
  if (made.end === "failed") {
    f.brief = "failed";
    f.notes.push(note("bad", ctx.t("The brief for your AI tool could not be made. {why} Clear the cause, then press Fix All.", { why: made.why }), made.logRef));
    return;
  }
  f.brief = made.keys.length ? "done" : "none";
  f.check = made.keys.length ? "waiting" : "none";
}

/** Stop: the run under way is stopped and no later step starts. */
export function stopFixEverything(ctx: TabContext): void {
  const f = flowOf(ctx);
  if (f?.segmentSince) {
    f.stopAsked = true;
    if (f.runId) {
      ctx.stopRun?.(f.runId);
    }
  }
  ctx.refresh();
}

/** Step 4, Check Result: every brief of the flow is checked; the card says how many texts the AI tool fixed. */
export async function checkEverything(ctx: TabContext, project: string): Promise<void> {
  const f = flowOf(ctx);
  if (!f || !f.keys.length || f.segmentSince) {
    ctx.refresh();
    return;
  }
  f.segmentSince = new Date().toISOString();
  f.stopAsked = false;
  f.check = "running";
  f.notes = [];
  // One run per brief: Stop on one starts no further one (steps.ts).
  ctx = stepped(ctx);
  const run = watched(ctx, f);
  let fixed = 0;
  let unchecked = 0;
  try {
    for (const key of f.keys) {
      const end = await checkBrief(run, project, key);
      if (end === "canceled" || f.stopAsked) {
        f.check = "waiting";
        f.notes.push(note("neutral", ctx.t("Stopped while the briefs were checked. Press Check Result to check them again.")));
        return;
      }
      if (end === "ok") {
        fixed += cardOf(ctx, key)?.result?.counts.fixed ?? 0;
      } else {
        unchecked += 1;
      }
    }
    f.aiFixed = fixed;
    f.check = unchecked ? "failed" : "done";
    if (unchecked) {
      f.notes.push(note("bad", ctx.t("Briefs not checked: {count}. Each says why under Brief for AI Tool. Press Check Result again.", { count: unchecked })));
    }
  } finally {
    f.workMs += Math.max(0, Date.now() - Date.parse(f.segmentSince!));
    f.segmentSince = null;
    ctx.requestCheck("project", "fix all checked");
    ctx.refresh();
  }
}

/** Copy Brief: the combined file on the clipboard. */
export async function copyEverything(ctx: TabContext): Promise<void> {
  const f = flowOf(ctx);
  if (!f?.combined) {
    ctx.refresh();
    return;
  }
  try {
    await handoverHooks.copy(handoverHooks.readText(f.combined));
    f.notes = [...f.notes.filter((n) => n.tone !== "ok"),
      note("ok", ctx.t("Copied. Paste it into your AI coding tool, let it edit the files, then press Check Result."))];
  } catch (err) {
    reportError("problems fix all copy", err, { what: plainT("The brief could not be put on the clipboard."), paths: [f.combined], quiet: true });
    f.notes.push({ ...note("bad", ctx.t("The brief could not be copied. Press Open Brief File and copy it from there.")), path: f.combined, ref: ctx.ref(f.combined) });
  }
  ctx.refresh();
}

/** Close the flow's block (nothing is deleted: its briefs stay under Brief for AI Tool). */
export function closeEverything(ctx: TabContext): void {
  if (!fixingEverything(ctx)) {
    (ctx.memory as Memory).fixEverything = null;
  }
  ctx.refresh();
}

/** The selection file of the model run; tests replace these. */
export const fixAllFiles = {
  writeTemp: (body: string): string => handoverHooks.writeTemp(body),
  removeTemp: (file: string): void => handoverHooks.removeTemp(file),
};
