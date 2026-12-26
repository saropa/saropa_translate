/*
 * Check > Problems, "Fix All": one click that works through every language (owner: "i want to fix EVERYTHING"). In order:
 *
 *   1. Fix and remove   the tab's Fix N Problems: rule repairs, unused texts removed and the rest of that button's steps,
 *                       with a backup and one Undo. First, so no unused text is translated.
 *   2. Translate again  the texts that still fail are sent to the local model (`redo run --select`): each old text stays
 *                       until its new one passes the checks.
 *   3. Translate        the Translate button's run over every language (`run`): missing, changed and failed texts.
 *   4. AI brief         `handover make --combined` for what is left: one file to paste into an AI coding tool.
 *   5. Check Result     pressed by the person after the AI tool edited the files: `handover check` per brief.
 *
 * The click is a one-click token, redeemed like the Translate button's: it is the owner's go-ahead for this flow's model
 * runs and no other. The steps run one after the other, so the flow never starts a second run beside itself; while it
 * runs, the tab's other run buttons are refused with a plain sentence. Each model step offers the run panel's Undo
 * (the shared undo.ts: every backup run of the step).
 *
 * No vscode import: tested without VS Code.
 */
import { RunState } from "../protocol";
import { UndoLine, applyStandingUndo, offerUndo, setAsideUndo, standingOffer, undoLine } from "../undo";
import { RunOutcome } from "../runService";
import { TabContext, TabRunRequest } from "../tab";
import { stepped, stopSteps } from "../steps";
import { runBeforeSteps } from "./afterRunSteps";
import { CardNote, cardOf, checkBrief, handoverHooks, makeAllBriefs } from "./problemsHandover";
import { HELD, MAYBE_USED, NOT_IN_CATALOG, RowView, canRetranslate, countTexts } from "./problemsModel";
import { redoRunArgs, selectionJson } from "./reviewModel";
import { runArgs } from "./translate";
import { reportError, t as plainT } from "../../errorReport";

/** The card's anchor: the run bar, notices and Undo lines of the flow open under its button (style guide 7.14). */
export const FIX_EVERYTHING_ANCHOR = "fixeverything";

/** The one-click key of the Fix All button: redeeming its token is the go-ahead for the flow's one model run. */
export const FIX_EVERYTHING_KEY = "everything";

/** The ops of the card's other buttons. */
export const FIX_EVERYTHING_OPS = ["fixEverythingStop", "fixEverythingCheck", "fixEverythingCopy", "fixEverythingClose"];

/** The start of both Undo card names, so the tab knows an Undo click is this flow's. */
export const FIX_EVERYTHING_UNDO = "fixAll";

/** The Undo cards of the two model steps (undo.ts): texts translated again, and texts translated. */
const UNDO_REDO = `${FIX_EVERYTHING_UNDO}Redo`;
const UNDO_RUN = `${FIX_EVERYTHING_UNDO}Translate`;

/** A step's state, as the card draws it. */
export type AllStep = "waiting" | "running" | "done" | "none" | "stopped" | "failed";

/** The flow as the tab remembers it. Status > Finish (statusFinish.ts) drives the same steps with one of its own. */
export interface Flow {
  rules: AllStep;
  model: AllStep;
  translate: AllStep;
  brief: AllStep;
  check: AllStep;
  startedAt: string;
  /** When the automatic steps ended, or "": a check newer than this judges what is still not translated. */
  endedAt: string;
  /** When the running segment started; null while the flow waits for the person or is over. */
  segmentSince: string | null;
  workMs: number;
  /** Texts sent to the model to be translated again. */
  sent: number;
  /** Texts the translate step is planned to translate (the tool's dry run), and how many it did. */
  planned: number;
  translated: number;
  /** True when the count after a translation run could not be read, so no count of translated texts is claimed. */
  uncounted: boolean;
  /** Every backup run of the model step under way, as its progress lines name them (for that step's Undo). */
  parts: string[];
  /** The counts of both model steps together while one runs, or null. */
  progress: { done: number; total: number } | null;
  /** Texts in the briefs, and after Check Result how many of them the AI tool fixed. */
  briefTexts: number;
  aiFixed: number | null;
  /** The model run that was paused, so its resumed part joins the step's Undo; null while none waits. */
  paused: { id: string; card: string; project: string; locales: string[] | "all"; putBack: (() => void) | null } | null;
  /** The run under way, for Stop; and whether Stop was pressed. */
  runId: string | null;
  stopAsked: boolean;
  keys: string[];
  combined: string;
  /** True when a step threw: the flow is over, not done. */
  broke: boolean;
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
  /** Read the uncut list when the check cut its list; false: the counts are floors. Run on the flow's context, so Stop reaches it. */
  loadEverything(ctx: TabContext): Promise<boolean>;
  /** True (the tab has said why, with its button) when a write would be refused. */
  blocked(ctx: TabContext): boolean;
  /**
   * Fix N Problems (backup, one Undo line): everything it fixed (0 when it has nothing to do) and the ids of the rows
   * it wrote or removed.
   */
  fixProblems(ctx: TabContext): Promise<{ changed: number; rows: ReadonlySet<string> }>;
  /** Texts the project check counts as not translated. */
  missing(): number;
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
  offer: { token: string; problems: number; missing: number; unused: number; model: boolean; atLeast: boolean } | null;
  /** The Undo lines of the model steps; they stay after the card's block is closed. */
  undos: UndoLine[];
  flow: {
    stage: "running" | "waiting" | "halted" | "done";
    rules: AllStep;
    model: AllStep;
    translate: AllStep;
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

/** What the project check says now: its texts not translated, and when it was made. */
export interface CheckNow {
  missing: number;
  checkedAt: string | null;
}

/** The card's view. `cut` says the listed rows are not all of the project's. */
export function fixEverythingView(ctx: TabContext, rows: readonly RowView[], cut: boolean, busy: boolean, now: CheckNow): FixEverythingView {
  const failed = rows.filter(isFailed);
  const unused = rows.filter((r) => r.actions.includes("removeUnused")).length;
  // Missing texts need the model: without it they are not part of what the button does.
  const missing = ctx.translation !== false ? now.missing : 0;
  const f = flowOf(ctx);
  const undos = [undoLine(ctx, UNDO_REDO), undoLine(ctx, UNDO_RUN)].filter((u): u is UndoLine => !!u);
  // No button while this flow (or a Fix This Language) runs: a second one would collide with it.
  const offer = !busy && (failed.length || unused || missing) && ctx.project
    ? { token: ctx.oneClick?.(FIX_EVERYTHING_KEY, { kind: "fixEverything" }) ?? "", problems: countTexts(failed), missing, unused,
      model: ctx.translation !== false, atLeast: cut }
    : null;
  if (!f) {
    return { offer, undos, flow: null };
  }
  const running = !!f.segmentSince;
  const halted = !running && [f.rules, f.model, f.translate, f.brief].includes("stopped");
  const stage = running ? "running" : halted || f.broke || f.brief === "failed" || f.rules === "failed" ? "halted"
    : f.check === "waiting" && f.keys.length ? "waiting" : "done";
  // Each result is one whole sentence, so none is built from fragments (style guide 3.4).
  const results: string[] = [];
  if (f.model === "done") {
    results.push(ctx.t("Translated again with the local model: {count} texts.", { count: f.sent }));
  }
  if (f.translate === "done") {
    // A failed count after the run would leave the number from before it: then no number is given.
    results.push(f.uncounted ? ctx.t("The local model ran. How many texts it translated could not be counted.")
      : ctx.t("Translated with the local model: {count} of {total} texts.", { count: f.translated, total: f.planned }));
  }
  // The tool's plan can leave out texts the check counts (regional versions, say): the newer check is said, never hidden.
  if (!running && f.translate !== "waiting" && f.endedAt && now.missing > 0 && now.checkedAt && now.checkedAt > f.endedAt) {
    results.push(ctx.t("The new check counts {count} texts as not translated. [Translate](tab:translate) shows them by language.", { count: now.missing }));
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
  return { offer, undos, flow: { stage, rules: f.rules, model: f.model, translate: f.translate, brief: f.brief, check: f.check, startedAt: f.startedAt,
    runningSince: f.segmentSince, workMs: f.workMs, progress: f.progress, stopping: running && f.stopAsked, results,
    combined: f.combined ? { path: f.combined, ref: ctx.ref(f.combined) } : null, canCheck: !running && f.keys.length > 0,
    notes: f.notes } };
}

// ---- the steps --------------------------------------------------------------------------------------

/**
 * The context the flow runs with: each run reports its id and counts to the flow (Stop and progress), and after Stop no
 * further run starts, also when Stop fell between two runs.
 */
export function watched(ctx: TabContext, f: Flow): TabContext {
  const base = stepped(ctx);
  const onState = (state: Readonly<RunState>): void => {
    // A paused model run that was resumed, after the flow ended: only its Undo is kept up to date.
    if (f.paused && f.paused.id === state.id) {
      resumed(base, f, state);
      return;
    }
    f.runId = state.id;
    // Counts belong to the two model steps only; they are one total over both (texts sent, then texts planned).
    const redoing = f.model === "running";
    if ((redoing || f.translate === "running") && state.total) {
      const before = redoing ? 0 : f.sent + f.translated;
      f.progress = { done: before + (state.done ?? 0), total: Math.max(f.sent + f.planned, before + state.total) };
    }
    // Every backup run of the step, for its Undo.
    for (const part of state.parts ?? []) {
      if ((redoing || f.translate === "running") && !f.parts.includes(part)) {
        f.parts.push(part);
      }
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
      // The card's Stop fell between two runs: the action ends too, so no later step is treated as still going on.
      stopSteps(base);
      return { ok: false, code: null, reason: "cancel", json: null, log: null, summary: "" };
    }
    try {
      const outcome = await base.run({ ...request, onState });
      // Stop on the run bar (or on Activity) ends Fix All as the card's own Stop does; only that one set the flag,
      // so later steps were skipped silently and marked failed or done.
      if (outcome.reason === "cancel") {
        f.stopAsked = true;
      }
      return outcome;
    } finally {
      f.runId = null;
    }
  } });
  return derived;
}

/**
 * The resumed part of a paused model run. While it writes, the step's Undo is taken off the card (restoring under a
 * running write would be undone by it); when it ends, or pauses again, the offer covers every backup run so far.
 */
function resumed(ctx: TabContext, f: Flow, state: Readonly<RunState>): void {
  const paused = f.paused!;
  if (state.phase === "running") {
    paused.putBack ??= setAsideUndo(ctx, paused.card);
  } else {
    paused.putBack?.();
    paused.putBack = null;
    f.parts = [...(state.parts ?? [])];
    keepUndo(ctx, f, paused.project, paused.card, paused.locales);
  }
  ctx.refresh();
}

/** A line of the flow, with no path or button unless given. */
function note(tone: CardNote["tone"], text: string, logRef: string | null = null): CardNote {
  return { tone, text, path: null, ref: null, logRef, fix: null };
}

/** The flow ends here by Stop: the step says so and later steps stay waiting. */
function stopHere(ctx: TabContext, f: Flow, step: "rules" | "model" | "translate" | "brief"): void {
  f[step] = "stopped";
  f.notes.push(note("neutral", ctx.t("Stopped. What was already written stays, and its Undo is in this card. Press Fix All to go on.")));
}

/**
 * Offer the Undo of a model step over every backup run it wrote, newest first; nothing written, nothing offered. An
 * earlier Fix All's Undo of the same step still standing is kept behind the new runs: after a Stop the card says to
 * press Fix All again, and that must not lose the way back from what the stopped run wrote.
 */
function keepUndo(ctx: TabContext, f: Flow, project: string, card: string, locales: string[] | "all"): void {
  const parts = [...f.parts].reverse();
  f.parts = [];
  if (!parts.length) {
    return;
  }
  const redo = card === UNDO_REDO;
  const earlier = standingOffer(ctx, card);
  if (earlier?.project === project) {
    parts.push(...(earlier.parts ?? [earlier.run]).filter((p) => !parts.includes(p)));
    // The earlier run's languages are written back too.
    if (locales !== "all") {
      locales = earlier.locales === "all" ? "all" : [...new Set([...locales, ...(earlier.locales ?? [])])];
    }
  }
  offerUndo(ctx, card, { run: parts[0], parts, ...(redo ? { redo: true as const } : {}), project, locales,
    text: redo ? ctx.t("The failed texts were translated again. A backup is kept.") : ctx.t("The missing texts were translated. A backup is kept."),
    done: redo ? ctx.t("Undone: the old texts are back.") : ctx.t("Undone: the translations of that run are taken out."),
    recheck: ["project", "review"] });
}

/** A flow about to start: every step waiting, nothing counted. */
export function newFlow(): Flow {
  return { rules: "waiting", model: "waiting", translate: "waiting", brief: "waiting", check: "waiting",
    startedAt: new Date().toISOString(), endedAt: "", segmentSince: new Date().toISOString(), workMs: 0, sent: 0, planned: 0, translated: 0,
    uncounted: false, paused: null, parts: [], progress: null, briefTexts: 0, aiFixed: null, runId: null, stopAsked: false, keys: [],
    combined: "", broke: false, notes: [] };
}

/** Fix All, after its click: steps 1 to 4; step 5 waits for the person's Check Result. */
export async function fixEverything(ctx: TabContext, project: string, deps: FixAllDeps): Promise<void> {
  // Already running: only a stale click gets here, and the card already shows the progress.
  const going = flowOf(ctx);
  if (going?.segmentSince) {
    // The click gets a sentence in the card, once however often it is pressed.
    const line = ctx.t("Fix All is already running. Its progress is in this card.");
    if (!going.notes.some((n) => n.text === line)) {
      going.notes.push(note("neutral", line));
    }
    ctx.refresh();
    return;
  }
  const f = newFlow();
  (ctx.memory as Memory).fixEverything = f;
  // The last flow's Undo lines stay: they are its only way back, and a new write joins them (keepUndo).
  ctx.refresh();
  // One action: after Stop, no later step starts a run (steps.ts).
  ctx = stepped(ctx);
  const run = watched(ctx, f);
  try {
    // The whole list first: the check cuts its list, and texts left out of it would be left unfixed.
    const complete = await deps.loadEverything(run);
    if (f.stopAsked) {
      stopHere(ctx, f, "rules");
      return;
    }
    // Taken before any write: the project is checked again after step 1, and the list is cut again until re-read.
    const before = deps.rows();
    const failed = before.filter(isFailed);
    if (!complete) {
      f.notes.push(note("neutral", ctx.t("The full list could not be read, so only the listed texts are sent to the model. The brief still holds all that is left.")));
    }
    if (deps.blocked(run)) {
      // The tab's own line above carries the button (Allow Changes or Reload Window).
      f.rules = "stopped";
      f.notes.push(note("neutral", ctx.t("Stopped before anything was changed. Use [the button in the line above](here:prev), then press Fix All.")));
      return;
    }
    const wrote = await fixStep(run, f, deps);
    if (!wrote) {
      return;
    }
    // Texts step 1 wrote or removed are dropped by id, not by what is listed now: a newer check cuts its list again,
    // and failed texts outside it were never sent to the model. A removed text's other problems go with it.
    const textOf = (r: RowView): string => `${r.resource}|${r.key}`;
    const removed = new Set(before.filter((r) => wrote.has(r.id) && r.actions.includes("removeUnused")).map(textOf));
    // Where the whole list can be read again, it also drops what step 1 fixed without naming a row.
    const reread = await deps.loadEverything(run);
    if (f.stopAsked) {
      stopHere(ctx, f, "model");
      return;
    }
    const still = reread ? new Set(deps.rows().map((r) => r.id)) : null;
    const again = failed.filter((r) => canRetranslate(r) && !wrote.has(r.id) && !removed.has(textOf(r)) && (!still || still.has(r.id)));
    if (!await modelSteps(run, f, project, again, deps)) {
      return;
    }
    await briefStep(run, f, project);
  } catch (err) {
    // Bug: a throw left its step "running" and the card read "done". The step is marked failed, with why and the log.
    stepThrew(ctx, f, err);
  } finally {
    // The flow must never stay "running" after it, however it ended.
    if (f.segmentSince) {
      f.workMs += Math.max(0, Date.now() - Date.parse(f.segmentSince));
    }
    f.segmentSince = null;
    f.endedAt = new Date().toISOString();
    f.progress = null;
    ctx.requestCheck("project", "fix all");
    ctx.requestCheck("review", "fix all");
    ctx.refresh();
  }
}

/**
 * A step threw. The running step (or, when the throw fell between steps, the next waiting one) is marked failed, and
 * the card says what failed, why, what to do and where the log is. The error report also raises the one notification.
 */
function stepThrew(ctx: TabContext, f: Flow, err: unknown): void {
  const steps = ["rules", "model", "translate", "brief", "check"] as const;
  const step = steps.find((s) => f[s] === "running") ?? steps.find((s) => f[s] === "waiting");
  if (step) {
    f[step] = "failed";
  }
  f.broke = true;
  const reported = reportError("problems fix all step", err, { what: plainT("A Fix All step did not finish.") });
  f.notes.push(note("bad", ctx.t("This step did not finish. {why} Clear the cause, then press Fix All.", { why: reported.why }),
    reported.logFile ? ctx.ref(reported.logFile) : null));
}

/** Step 1: the tab's Fix N Problems; the ids of the rows it wrote or removed. Null when Stop ended the flow here. */
async function fixStep(ctx: TabContext, f: Flow, deps: FixAllDeps): Promise<ReadonlySet<string> | null> {
  f.rules = "running";
  ctx.refresh();
  const { changed, rows } = await deps.fixProblems(ctx);
  if (f.stopAsked) {
    stopHere(ctx, f, "rules");
    return null;
  }
  // Its own result line, with its one Undo, says what was fixed and removed, and what was not.
  f.rules = changed ? "done" : "none";
  return rows;
}

/** The tool's plan for a translation run over every language (run-dry.v1, summary form). No model, nothing written. */
interface Plan {
  /** Texts a run would send now. */
  ready: number;
  /** Texts held after failed checks, texts of languages with no model, and languages whose file cannot be read. */
  held: number;
  noModel: number;
  unreadable: number;
  locales: string[];
}

/** Read the plan, or null with the flow's line saying why it could not be read. */
async function planRun(ctx: TabContext, f: Flow, project: string, only: string[] = []): Promise<Plan | null> {
  const outcome = await ctx.run({ label: ctx.t("Counting the texts to translate"), script: "translate",
    args: [...runArgs(project, only, { keys: [] }), "--dry-run", "--json", "--summary"], log: "onFailure", resultInTab: true });
  const doc = outcome.json as { schema?: unknown; by_locale?: Record<string, { missing?: number; changed?: number; broken?: number; model?: string | null }>;
    held_total?: unknown; unreadable?: unknown[] } | null;
  if (!outcome.ok || doc?.schema !== "run-dry.v1" || !doc.by_locale) {
    if (outcome.reason !== "cancel") {
      const failed = note("bad", ctx.t("The texts to translate could not be counted. {why} Clear the cause, then press Fix All.",
        { why: outcome.message || outcome.summary }), outcome.log ? ctx.ref(outcome.log) : null);
      // The count is read twice before the run; the same failure is said once.
      if (!f.notes.some((n) => n.text === failed.text)) {
        f.notes.push(failed);
      }
    }
    return null;
  }
  const plan: Plan = { ready: 0, held: Number(doc.held_total) || 0, noModel: 0, unreadable: doc.unreadable?.length ?? 0, locales: [] };
  for (const [locale, row] of Object.entries(doc.by_locale)) {
    const count = (row.missing || 0) + (row.changed || 0) + (row.broken || 0);
    // A language with no model chosen is left out of a run, so its texts are counted apart.
    if (!row.model) {
      plan.noModel += count;
    } else if (count) {
      plan.ready += count;
      plan.locales.push(locale);
    }
  }
  return plan;
}

/**
 * Steps 2 and 3, the model: the failed texts again, then everything not translated. False only when the person stopped
 * or paused; a failure is said, its step marked, and the brief is still made.
 */
async function modelSteps(ctx: TabContext, f: Flow, project: string, rows: RowView[], deps: FixAllDeps): Promise<boolean> {
  // The project's own steps and both model runs are one action: Stop between them holds (steps.ts).
  ctx = stepped(ctx);
  // One entry per text: two checks on one text are two rows but one translation.
  const texts = [...new Map(rows.map((r) => [`${r.resource}|${r.locale}|${r.key}`, r])).values()];
  if (ctx.translation === false || (!texts.length && !deps.missing())) {
    f.model = f.translate = "none";
    return true;
  }
  // The project's steps set to run before a translation run go first, once for both runs.
  const prior = ctx.modelBusy?.() ? { ok: true as const } : await runBeforeSteps(ctx);
  if (f.stopAsked || (!prior.ok && prior.stopped)) {
    stopHere(ctx, f, "model");
    return false;
  }
  if (!prior.ok) {
    f.model = f.translate = "failed";
    f.notes.push(note("bad", ctx.t("No model ran. {why} The brief below includes the failed texts.", { why: prior.line }),
      prior.log ? ctx.ref(prior.log) : null));
    return true;
  }
  // Counted first, so the progress total covers both runs from the start.
  f.planned = (await planRun(ctx, f, project))?.ready ?? 0;
  if (f.stopAsked) {
    stopHere(ctx, f, "model");
    return false;
  }
  if (!await redoStep(ctx, f, project, texts)) {
    return false;
  }
  if (f.model === "failed") {
    // With nothing missing there is nothing to say about missing texts.
    if (!deps.missing()) {
      f.translate = "none";
      return true;
    }
    // The same model would fail again; the missing texts are said to be waiting.
    f.translate = "failed";
    f.notes.push(note("bad", ctx.t("The missing texts were not translated. Clear the cause above, then press Fix All.")));
    return true;
  }
  return translateStep(ctx, f, project);
}

/** Step 2: the texts that still fail go to the local model, in one run. */
export async function redoStep(ctx: TabContext, f: Flow, project: string, texts: RowView[]): Promise<boolean> {
  if (!texts.length) {
    f.model = "none";
    return true;
  }
  f.model = "running";
  ctx.refresh();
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
  f.progress = { done: 0, total: f.sent + f.planned };
  const locales = [...new Set(texts.map((r) => r.locale))];
  let outcome: RunOutcome | null = null;
  try {
    outcome = await ctx.run({ label: ctx.t("Translating the failed texts again"), script: "translate",
      args: redoRunArgs(project, file, null, undefined, new Date().toISOString()), ownerGo: true, repeat: "never",
      writesProject: true, writesLocales: locales, log: "always", files: [file] });
  } finally {
    // A paused run keeps its selection for Resume; every other end removes it.
    if (outcome?.reason !== "paused") {
      fixAllFiles.removeTemp(file);
    }
    // Whatever was written can be taken back, however the run ended.
    keepUndo(ctx, f, project, UNDO_REDO, locales);
  }
  f.progress = null;
  pausedRun(f, outcome, UNDO_REDO, project, locales);
  return modelEnded(ctx, f, "model", outcome);
}

/** Remember a paused model run, so what its resumed part writes joins the step's Undo (resumed). */
function pausedRun(f: Flow, outcome: RunOutcome, card: string, project: string, locales: string[] | "all"): void {
  if (outcome.reason === "paused" && outcome.runId) {
    f.paused = { id: outcome.runId, card, project, locales, putBack: null };
  }
}

/** How a model run ended, on its step. False when the person stopped or paused it. */
function modelEnded(ctx: TabContext, f: Flow, step: "model" | "translate", outcome: RunOutcome): boolean {
  if (f.stopAsked || outcome.reason === "cancel") {
    stopHere(ctx, f, step);
    return false;
  }
  if (outcome.reason === "paused") {
    f[step] = "stopped";
    f.notes.push(note("neutral", ctx.t("The model run is paused. Resume it on [Activity](tab:activity), then press Fix All.")));
    return false;
  }
  if (!outcome.ok) {
    // The run bar under this card carries the cause's own fix button (Start Ollama and the like).
    f[step] = "failed";
    f.notes.push(note("bad", ctx.t("The model run failed. {why} Clear the cause, then press Fix All.",
      { why: outcome.message || outcome.summary }), outcome.log ? ctx.ref(outcome.log) : null));
    return true;
  }
  f[step] = "done";
  return true;
}

/**
 * Step 3: the Translate button's run over every language. It has no cap of its own, but a queued job or a run that ends
 * early can leave texts, so it runs again while each run lowers the count; what is left is then said with why.
 */
export async function translateStep(ctx: TabContext, f: Flow, project: string, only: string[] = []): Promise<boolean> {
  // Several runs in a row are one action: Stop between them holds (steps.ts).
  ctx = stepped(ctx);
  // Finish for one language narrows the count and every run to it; an empty list is every language.
  const scope = only.length ? only : "all" as const;
  let plan = await planRun(ctx, f, project, only);
  if (f.stopAsked) {
    stopHere(ctx, f, "translate");
    return false;
  }
  if (!plan) {
    f.translate = "failed";
    return true;
  }
  f.planned = plan.ready;
  if (!plan.ready) {
    f.translate = "none";
    leftOver(ctx, f, plan);
    return true;
  }
  f.translate = "running";
  ctx.refresh();
  try {
    while (plan.ready) {
      const before: number = plan.ready;
      const outcome: RunOutcome = await ctx.run({ label: ctx.t("Translating {count} texts", { count: before }), script: "translate",
        args: runArgs(project, only, { keys: [] }), ownerGo: true, repeat: "never", writesProject: true, writesLocales: scope, log: "always" });
      pausedRun(f, outcome, UNDO_RUN, project, scope);
    const ended = modelEnded(ctx, f, "translate", outcome);
      // What is left after this run, as the tool counts it; also after a stop or failure, so "translated" is true.
      const next = ended ? await planRun(ctx, f, project, only) : null;
      if (next) {
        f.translated = Math.max(0, f.planned - next.ready);
        plan = next;
      } else if (ended) {
        // The run ended but the count after it failed: the numbers in hand are from before the run.
        f.uncounted = true;
      }
      if (!ended || !outcome.ok || !next || next.ready >= before) {
        break;
      }
      // Still running while a further pass is due.
      if (next.ready) {
        f.translate = "running";
      }
    }
  } finally {
    // Whatever was written can be taken back, however the loop ended.
    keepUndo(ctx, f, project, UNDO_RUN, scope);
  }
  f.progress = null;
  if ((f.translate as AllStep) === "stopped") {
    return false;
  }
  if (f.stopAsked) {
    stopHere(ctx, f, "translate");
    return false;
  }
  // Without a count after the run, "not translated" would repeat the plan from before it.
  if (!f.uncounted) {
    leftOver(ctx, f, plan);
  }
  return true;
}

/** Say how many texts are not translated after the run, one line per reason, each with what to do. */
function leftOver(ctx: TabContext, f: Flow, plan: Plan): void {
  if (plan.held) {
    f.notes.push(note("neutral", ctx.t("Left, held after failing the checks: {count} texts. Each is listed below with its buttons.", { count: plan.held })));
  }
  if (plan.noModel) {
    f.notes.push(note("bad", ctx.t("Left, no model chosen for their language: {count} texts. Choose one on [Engines](tab:engines), then press Fix All.", { count: plan.noModel })));
  }
  if (plan.unreadable) {
    f.notes.push(note("bad", ctx.t("Language files that cannot be read: {count}. Each row on [Translate](tab:translate) says why and has its fix.", { count: plan.unreadable })));
  }
  // A failed step already has its own line; this one is for texts a finished run still left.
  if (plan.ready && f.translate !== "failed") {
    f.notes.push(note("bad", ctx.t("Left, not translated by the run: {count} texts. Press Fix All to send them again.", { count: plan.ready })));
  }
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
  } catch (err) {
    // The same bug as in the flow's own steps: a throw must not leave Check Result "running".
    stepThrew(ctx, f, err);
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

/**
 * Step 1's Undo also takes back what the model wrote after it, newest first. Without this the removal of unused texts
 * could not be undone at all: its Undo restores whole files, which the later translations had changed. False when a
 * part did not go back; its card line says why.
 */
export async function takeBackModelSteps(ctx: TabContext): Promise<boolean> {
  // The translation run wrote last, so it goes back first. One action: Stop on one starts no further one.
  ctx = stepped(ctx);
  return await applyStandingUndo(ctx, UNDO_RUN) && await applyStandingUndo(ctx, UNDO_REDO);
}

/** True while a model step's Undo still stands, so step 1's Undo line says what it takes back with it. */
export function modelUndoStands(ctx: TabContext): boolean {
  return !!(standingOffer(ctx, UNDO_RUN) || standingOffer(ctx, UNDO_REDO));
}
