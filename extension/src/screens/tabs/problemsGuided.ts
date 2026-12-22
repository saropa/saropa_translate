/*
 * Check > Problems, "Fix This Language": one guided flow per language for a developer who does not read it
 * (plans/non_native_fix_flow.md, owner request). One button runs, in order:
 *
 *   1. Fix by rule      the existing rule repairs of that language's texts (`repair --apply`, rule-only fixes: a backup and
 *                       an Undo line in this card, exactly the Fix Texts by Rule write).
 *   2. Brief for AI Tool for what is left, the existing `handover make` per group (the listed language files are copied
 *                       into the backup folder first). The card then shows each brief with Copy Brief and Open Brief File.
 *   3. Check Result     pressed by the developer after the AI tool edited the files: the existing `handover check` per brief,
 *                       then the project is read again and the card says the combined result.
 *
 * Nothing here is new logic: the flow composes problems.ts's doFix (passed in as `deps.fix`) and problemsHandover.ts's
 * makeBrief, checkBrief and undoBrief, so the gates, backups, Undo mechanisms and error lines are the ones those buttons
 * already have. No model runs and nothing is translated: no step calls retranslate or queues a text.
 *
 * The flow's own memory is small: the counts at the start, the step states, and the keys of the briefs it made. The brief
 * blocks themselves are the existing cards (their data comes from problemsHandover.ts), drawn inside the flow's card while
 * the flow owns them (`claimed`), so no brief is drawn twice.
 */
import { PlanBrief, parsePlan } from "../../checks/kinds/handover";
import { RunOutcome } from "../runService";
import { TabContext } from "../tab";
import { CardNote, StepEnd, cardKey, cardNoteOf, cardOf, checkBrief, dismissBriefNote, makeBrief, undoBrief } from "./problemsHandover";
import { HELD, MAYBE_USED, NOT_IN_CATALOG, RowView, countTexts, splitFixes } from "./problemsModel";
import { stepped } from "../steps";

/** The card's anchor prefix: the run bar, notice and Undo line of a flow open under its own buttons (style guide 7.14). */
export const GUIDED_ANCHOR = "guided:";

/** The ops of the flow's buttons; each carries its language (`locale`) so its lines stay in its card. */
export const GUIDED_OPS = ["guidedStart", "guidedCheck", "guidedUndoAi", "guidedDismiss"];

/** The anchor of one language's flow card. */
export function guidedAnchor(locale: string): string {
  return GUIDED_ANCHOR + locale;
}

/** A step's state: waiting its turn, running, done, nothing to do, stopped by the developer, or failed. */
export type StepState = "waiting" | "running" | "done" | "none" | "stopped" | "failed";

/** What a fix run did, as far as the flow reads it (problems.ts doFix answers this). */
export interface FixSummary {
  /** Row ids the run wrote. */
  written: string[];
  /** Rows the tool refused. */
  refused: number;
  /** True when the tool answered at all (false: it failed or was stopped before). */
  answered: boolean;
  /** True when the developer pressed Stop. */
  canceled: boolean;
}

/** What problems.ts hands to the flow: the write it already has, its gates and its lists. */
export interface GuidedDeps {
  /** The tab's rows now. */
  rows(): RowView[];
  /** The language's name as the tab shows it ("French"), or the tag itself when the name is not known. */
  name(locale: string): string;
  /** True (the tab has already said why, with its Allow Changes or Reload button) when a write would be refused. */
  blocked(): boolean;
  /** Fix by rule: the existing write with a backup and an Undo line. */
  fix(rows: RowView[]): Promise<FixSummary>;
  /** The ids of the Undo lines standing now, so the one the fix added can be told. */
  undoIds(): string[];
  /**
   * Reads the language's own full list when the project check cut its list short (the shared list holds at most 500 rows
   * per severity), then answers whether that language's rows are all here. False: the counts of this flow are "at least".
   */
  ensureRows(locale: string): Promise<boolean>;
}

/**
 * What the view needs to know about how much of the project's list is loaded. The check cuts its list at 500 rows per
 * severity (`problems_truncated`), so a count made from the rows alone can be too small, and a language whose rows were all
 * cut would get no offer. `counts` are the check's own exact per-language totals (broken plus warnings, never cut).
 */
export interface GuidedScope {
  /** True while the shared list is cut short and no uncut list is read (ProblemsState.truncated). */
  truncated: boolean;
  /** The language whose own full list is loaded ("" for none) and whether that list was cut too (ProblemsState.rowsLocale, rowsCut). */
  rowsLocale: string;
  rowsCut: boolean | null;
  counts: { locale: string; name: string; problems: number }[];
}

/** True when the rows of this language are all loaded: the list is not cut, or the language's own list was read whole. */
export function rowsComplete(scope: GuidedScope, locale: string): boolean {
  return !scope.truncated || (scope.rowsLocale === locale && scope.rowsCut === false);
}

/** One language's flow, as the card remembers it. */
interface Flow {
  locale: string;
  language: string;
  /** Texts with a problem in this language when the flow started: the "of M" of the verdict. */
  total: number;
  /** False when the language's rows were not all loaded at the start: `total` is then a floor ("at least"). */
  complete: boolean;
  startedAt: string;
  /** When the running segment started (null while the flow waits for the developer). */
  segmentSince: string | null;
  /** Milliseconds the automatic segments took, without the time spent waiting for the AI tool. */
  workMs: number;
  rules: StepState;
  briefs: StepState;
  check: StepState;
  /** Texts the rule step wrote (unique texts, not rows). */
  ruleFixed: number;
  /** The id of the Undo line the rule step added, or null. */
  undoId: string | null;
  /** The card keys of the briefs this flow made. */
  keys: string[];
  /** The texts each of those briefs held when the flow made it (the card's brief is replaced by a follow-up that holds fewer). */
  firstItems: Record<string, number>;
  /** How many briefs the plan asked this flow to make (0 until the plan is read): `keys.length < planned` means a part was never made. */
  planned: number;
  /** The flow's own line (an error or a stop, with its fix), or null. */
  note: CardNote | null;
}

/** The flow's memory part: by language. */
interface GuidedMemory {
  guidedFlows?: Record<string, Flow>;
}

function flows(ctx: TabContext): Record<string, Flow> {
  const m = ctx.memory as GuidedMemory;
  m.guidedFlows ??= {};
  return m.guidedFlows;
}

// ---- the view ---------------------------------------------------------------------------------------

/** One language that has problems: its row in the card's list. */
export interface GuidedOffer {
  locale: string;
  language: string;
  /** Texts with a problem here. */
  texts: number;
  /** Of them, texts a rule fixes now. */
  fixable: number;
  /** True when the language's rows are not all loaded: both counts are floors and the card says "at least". */
  atLeast: boolean;
}

/** One flow as the card draws it. */
export interface GuidedFlowView {
  locale: string;
  language: string;
  /**
   * "running" while an automatic step goes, "waiting" for the AI tool and Check Result, "halted" when a step failed, was
   * stopped or was blocked (its own note and Try Again are shown, no verdict), "done" after a completed flow.
   */
  stage: "running" | "waiting" | "halted" | "done";
  rules: StepState;
  briefs: StepState;
  check: StepState;
  total: number;
  /** True when `total` is a floor: the language's rows were not all loaded, or the briefs hold more texts than the rows did. */
  atLeast: boolean;
  /** The fixed, need-AI and translator counts of the verdict (the translator count is null while it cannot be counted). */
  fixed: number;
  needAi: number;
  forTranslator: number | null;
  /** The plain verdict sentence, or null while the first steps still run or after a halted step. */
  verdict: string | null;
  /** The next action, one sentence. */
  next: string;
  startedAt: string;
  /** When the running segment started (the card counts the elapsed time up from it), or null. */
  runningSince: string | null;
  workMs: number;
  /** The brief cards this flow owns, in the order they were made. */
  briefKeys: string[];
  /** True when at least one checked brief has an Undo that is still available: the one "Undo AI Edits" of the flow. */
  canUndoAi: boolean;
  /** True when texts are left that only a person who reads the language can fix: the card offers For Translators. */
  toTranslators: boolean;
  note: CardNote | null;
}

/** What the card shows. */
export interface GuidedView {
  offers: GuidedOffer[];
  flows: GuidedFlowView[];
  /** Brief card keys that live inside a flow's card now: the Brief for AI Tool card leaves them out. */
  claimed: string[];
  /** Languages whose flow is running now: their plan cards cannot be made by hand (the flow makes them). */
  busyLocales: string[];
}

/** True for a row that is a problem of the text itself (not a missing, unused, held or catalog-only row). */
function isProblem(r: RowView): boolean {
  return !r.known && r.kind !== "missing" && r.kind !== "unused" && r.kind !== MAYBE_USED && r.kind !== NOT_IN_CATALOG && r.kind !== HELD;
}

/** The texts with a problem, per language. */
function problemRows(rows: readonly RowView[], locale: string): RowView[] {
  return rows.filter((r) => r.locale === locale && isProblem(r));
}

/** True when a step of the flow failed, was stopped or was blocked: the flow did not run to its end. */
function endedEarly(f: Flow): boolean {
  return f.rules === "stopped" || f.rules === "failed" || f.briefs === "stopped" || f.briefs === "failed";
}

/**
 * The counts of the verdict from the flow and the briefs as they stand now (checked briefs count what they fixed).
 * `total` is never smaller than what the flow itself fixed or briefed: when the rows undercounted (a cut list), the total
 * is raised to that floor and `atLeast` says so, instead of clamping the translator count to zero and hiding the gap.
 */
function countsOf(ctx: TabContext, f: Flow): { fixed: number; needAi: number; forTranslator: number | null; checked: number; briefItems: number;
  total: number; atLeast: boolean } {
  let aiFixed = 0;
  let briefItems = 0;
  let checked = 0;
  f.keys.forEach((k) => {
    const card = cardOf(ctx, k);
    if (!card) {
      return;
    }
    // Fix: a follow-up replaces the card's brief with one that holds only the texts left, so counting the card's items
    // dropped the texts the first round fixed out of "handled", and they showed up as "left for a translator". The
    // flow counts against the size of the brief it made; what the latest brief still holds is what is open.
    const first = Math.max(f.firstItems[k] ?? card.items, card.items);
    let open = card.items;
    if (card.result) {
      checked += 1;
      // An undone brief fixed nothing: the chain's Undo put every text back as it was before the first brief.
      open = card.result.verdict === "undone" ? first : card.items - Math.min(card.result.counts.fixed, card.items);
    }
    briefItems += first;
    aiFixed += first - open;
  });
  const handled = f.ruleFixed + briefItems;
  const total = Math.max(f.total, handled);
  // Fix: `f.total` counts texts of rows that pass isProblem, while `handled` adds the plan's item counts, which also hold
  // texts no problem row lists (the plan reads the files, the rows come from the check). Comparing the two flagged a fully
  // loaded language as "at least" and blanked its translator count. The two numbers are not like for like, so a plan that
  // holds more than the rows only raises the floor of `total`; "at least" is true only when the rows were cut (`complete`).
  const atLeast = !f.complete;
  // A planned brief that was never made holds texts the flow has not handled: they are not "left for a translator", so the
  // translator count cannot be told either (null) until Try Again makes the missing part.
  const unmade = f.keys.length < f.planned;
  // The translator count is a real number only when the whole list was counted; else it cannot be told (null).
  return { fixed: f.ruleFixed + aiFixed, needAi: briefItems - aiFixed, forTranslator: atLeast || unmade ? null : total - handled, checked, briefItems, total, atLeast };
}

/** The card's view: a row per language with problems, and one block per flow started in this window. */
export function guidedView(ctx: TabContext, rows: readonly RowView[], languages: readonly { locale: string; name: string }[],
  scope: GuidedScope): GuidedView {
  const names = new Map(languages.map((l) => [l.locale, l.name]));
  const byLocale = new Map<string, RowView[]>();
  rows.filter(isProblem).forEach((r) => byLocale.set(r.locale, [...(byLocale.get(r.locale) ?? []), r]));
  const offers: GuidedOffer[] = [...byLocale.entries()].map(([locale, list]) => {
    const complete = rowsComplete(scope, locale);
    const exact = scope.counts.find((c) => c.locale === locale)?.problems ?? 0;
    // A cut list undercounts: the check's own exact total is the floor when it is larger than the rows listed.
    return { locale, language: names.get(locale) || locale, texts: complete ? countTexts(list) : Math.max(countTexts(list), exact),
      fixable: countTexts(splitFixes(list).byRule), atLeast: !complete };
  });
  // A language whose rows were all cut still gets its offer: the check counts its problems even when none is listed.
  scope.counts.forEach((c) => {
    if (c.problems > 0 && !byLocale.has(c.locale) && !rowsComplete(scope, c.locale)) {
      offers.push({ locale: c.locale, language: names.get(c.locale) || c.name || c.locale, texts: c.problems, fixable: 0, atLeast: true });
    }
  });
  offers.sort((a, b) => b.texts - a.texts || a.language.localeCompare(b.language));
  const views: GuidedFlowView[] = Object.values(flows(ctx)).map((f) => {
    const c = countsOf(ctx, f);
    const running = f.segmentSince !== null;
    // A step that failed, was stopped or was blocked ended the flow early: it has no verdict (nothing was finished).
    const halted = !running && endedEarly(f);
    // Waiting: briefs exist and at least one is not checked yet. Done: nothing is waiting on the AI tool.
    const waiting = !running && !halted && f.keys.length > 0 && c.checked < f.keys.length;
    const stage: GuidedFlowView["stage"] = running ? "running" : halted ? "halted" : waiting ? "waiting" : "done";
    // The third step is the developer's Check Result: its state follows the briefs' checks.
    const check: StepState = f.keys.length === 0 ? (running ? "waiting" : "none")
      : c.checked >= f.keys.length ? "done" : f.check === "running" ? "running" : "waiting";
    const verdict = stage === "running" || stage === "halted" ? null
      : c.forTranslator === null
        ? ctx.t("{fixed} of at least {total} problems fixed; {ai} need your AI tool. The check lists only part of this language, so the number left for a translator cannot be counted yet.",
          { fixed: c.fixed, total: c.total, ai: c.needAi })
        : ctx.t("{fixed} of {total} problems fixed; {ai} need your AI tool; {translator} left for a translator.",
          { fixed: c.fixed, total: c.total, ai: c.needAi, translator: c.forTranslator });
    // A halted flow says nothing here: its own note (with Try Again) is the step's word.
    const next = stage === "running" ? ctx.t("Wait for the steps to finish.")
      : stage === "halted" ? ""
        : stage === "waiting" ? ctx.t("Paste into your AI coding tool, then press Check Result.")
          : c.needAi > 0 ? ctx.t("Some texts are still open after the AI edits. In [each brief below](here:next), make a brief for the texts left, or press Queue for Next Run. Nothing is translated until a run is started on [Translate](tab:translate).")
            : c.forTranslator === null ? ctx.t("Open For Translators to see any texts left in {language}.", { language: f.language })
              : c.forTranslator > 0 ? ctx.t("The texts left need a person who reads {language}. Open For Translators.", { language: f.language })
                : ctx.t("Nothing is left to fix in {language}.", { language: f.language });
    const canUndoAi = f.keys.some((k) => !!cardOf(ctx, k)?.result?.undo.available);
    // The For Translators link only follows a completed flow (never a failed, stopped or blocked one).
    const toTranslators = stage === "done" && (c.forTranslator === null ? c.needAi === 0 : c.forTranslator > 0);
    return { locale: f.locale, language: f.language, stage, rules: f.rules, briefs: f.briefs, check, total: c.total, atLeast: c.atLeast, fixed: c.fixed,
      needAi: c.needAi, forTranslator: c.forTranslator, verdict, next, startedAt: f.startedAt, runningSince: f.segmentSince, workMs: f.workMs,
      briefKeys: f.keys.slice(), canUndoAi, toTranslators, note: f.note };
  });
  return { offers, flows: views, claimed: Object.values(flows(ctx)).flatMap((f) => f.keys),
    busyLocales: Object.values(flows(ctx)).filter((f) => f.segmentSince !== null).map((f) => f.locale) };
}

/** True while this language's flow is running: its briefs are made by the flow, so the Brief card must not make them too. */
export function guidedOwns(ctx: TabContext, locale: string): boolean {
  return flows(ctx)[locale]?.segmentSince != null;
}

// ---- the steps --------------------------------------------------------------------------------------

/** Open a running segment: the card counts its time up from now. */
function begin(f: Flow): void {
  f.segmentSince = new Date().toISOString();
}

/** Close the running segment: its time is added to the work time; time spent waiting for the AI tool is not. */
function end(f: Flow): void {
  if (f.segmentSince) {
    f.workMs += Math.max(0, Date.now() - Date.parse(f.segmentSince));
  }
  f.segmentSince = null;
}

/** A failed or refused run's cause: the tool's named cause, else its last message, else the fallback. */
function whyOf(outcome: RunOutcome, fallback: string): string {
  if (outcome.cause && outcome.cause.code !== "unknown" && outcome.summary) {
    return outcome.summary;
  }
  return outcome.message || outcome.summary || fallback;
}

/**
 * Fix This Language: step 1 (rule repairs), step 2 (briefs for what is left). The developer's Check Result is step 3
 * (guidedCheck). Safe to press again: a second press makes a new flow, and a rule that has nothing left to fix is skipped.
 */
export async function guidedStart(ctx: TabContext, project: string, locale: string, deps: GuidedDeps): Promise<void> {
  // More than one run in this action (steps, loop): a Stop on one ends the rest, never starts the next (steps.ts).
  ctx = stepped(ctx);
  const known = flows(ctx)[locale];
  // A flow is running already: its button is drawn off, so only a stale click gets here.
  if (known?.segmentSince) {
    return;
  }
  // The flow is its own marker while it reads the language's full list (that read can take a moment).
  const f: Flow = { locale, language: deps.name(locale), total: 0, complete: true, startedAt: new Date().toISOString(), segmentSince: null,
    workMs: 0, rules: "waiting", briefs: "waiting", check: "waiting", ruleFixed: 0, undoId: null, keys: [], firstItems: {}, planned: 0, note: null };
  // The older flow's briefs go back to the Brief for AI Tool card: this flow owns only what it makes itself.
  flows(ctx)[locale] = f;
  begin(f);
  ctx.refresh();
  try {
    // Fix: the rows came from the project check's list, which is cut at 500 per severity, so the counts and the rule fixes
    // of a big project missed texts and the verdict was false. The language's own full list is read first; when even that
    // is cut (or cannot be read) the counts are floors and the verdict says "at least".
    f.complete = await deps.ensureRows(locale);
    const rows = problemRows(deps.rows(), locale);
    f.total = countTexts(rows);
    await stepRules(ctx, f, rows, deps);
    // A stop, a refused write or a failed run ends the flow here: the briefs are made from what the files hold after step 1.
    if (f.rules === "stopped" || f.rules === "failed") {
      f.briefs = "waiting";
      return;
    }
    await stepBriefs(ctx, project, f);
  } finally {
    end(f);
    // The project is read again so the lists, counts and the plan follow what the steps changed.
    ctx.requestCheck("project", "fix this language");
    ctx.refresh();
  }
}

/** The fix every halted step carries: run the flow again (what was already fixed stays fixed; a brief made stays made). */
function tryAgain(ctx: TabContext): CardNote["fix"] {
  return { label: ctx.t("Try Again"), op: "guidedStart" };
}

/** Step 1: the language's rule repairs through the same write as Fix Texts by Rule (backup, Undo line in this card). */
async function stepRules(ctx: TabContext, f: Flow, rows: RowView[], deps: GuidedDeps): Promise<void> {
  const byRule = splitFixes(rows).byRule;
  if (!byRule.length) {
    f.rules = "none";
    ctx.refresh();
    return;
  }
  // The write gates: changes allowed, window up to date. The tab says why (with its button) in this card's own line,
  // which is drawn above the flow's block, so "the line above" is where the Allow Changes button is.
  if (deps.blocked()) {
    f.rules = "stopped";
    f.note = { tone: "neutral", text: ctx.t("Stopped before anything was changed. Use [the button in the line above](here:prev), then press Try Again."),
      path: null, ref: null, logRef: null, fix: tryAgain(ctx) };
    ctx.refresh();
    return;
  }
  f.rules = "running";
  ctx.refresh();
  const before = new Set(deps.undoIds());
  const done = await deps.fix(byRule);
  f.undoId = deps.undoIds().find((id) => !before.has(id)) ?? null;
  const written = new Set(done.written);
  f.ruleFixed = countTexts(byRule.filter((r) => written.has(r.id)));
  if (!done.answered) {
    // Stopped: what was written stays undoable in the line above; failed: that line says why, with the log.
    f.rules = done.canceled ? "stopped" : "failed";
    f.note = done.canceled
      ? { tone: "neutral", text: ctx.t("Stopped during step 1. Texts already fixed stay fixed, and Undo is in [the line above](here:prev). Press Try Again to continue."),
        path: null, ref: null, logRef: null, fix: tryAgain(ctx) }
      : { tone: "bad", text: ctx.t("Step 1 did not finish, so no brief was made. Nothing else was changed. [The line above](here:prev) says why."),
        path: null, ref: null, logRef: null, fix: tryAgain(ctx) };
    ctx.refresh();
    return;
  }
  f.rules = "done";
  ctx.refresh();
}

/** Step 2: read what is left, then make one brief per language and group (backup first) with the existing button's code. */
async function stepBriefs(ctx: TabContext, project: string, f: Flow): Promise<void> {
  // More than one run in this action (steps, loop): a Stop on one ends the rest, never starts the next (steps.ts).
  ctx = stepped(ctx);
  f.briefs = "running";
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Reading what is left"), script: "translate", args: ["handover", project, "plan", "--json"],
    log: "onFailure", resultInTab: true });
  if (outcome.reason === "cancel") {
    f.briefs = "stopped";
    f.note = { tone: "neutral", text: ctx.t("Stopped before the briefs were made. Press Try Again to make them; nothing else was changed."),
      path: null, ref: null, logRef: null, fix: tryAgain(ctx) };
    return;
  }
  let planned: PlanBrief[] | null = null;
  if (outcome.ok) {
    try {
      planned = parsePlan(outcome.json, "").briefs.filter((b) => b.locale === f.locale);
    } catch {
      // An answer that is not a plan is the failure below, with the run's own words.
      planned = null;
    }
  }
  if (!planned) {
    f.briefs = "failed";
    f.note = { tone: "bad", text: ctx.t("The texts for an AI tool could not be read. {why} Nothing was changed.",
      { why: whyOf(outcome, ctx.t("The tool gave no answer.")) }), path: null, ref: null, logRef: outcome.log ? ctx.ref(outcome.log) : null,
    fix: tryAgain(ctx) };
    return;
  }
  // The flow's own promise: every planned brief is made. A halt may only be cleared when all of them were (see guidedCheck).
  f.planned = planned.length;
  // Nothing left for an AI tool: the flow is finished (the rules fixed what a rule can, the rest is for a translator).
  if (!planned.length) {
    f.briefs = "none";
    return;
  }
  let failedNote: CardNote | null = null;
  for (const brief of planned) {
    const key = cardKey(brief.group, brief.locale, brief.part);
    // Fix: success was judged by the card's stage, which an older unchecked record already has, so a failed re-make was
    // counted as made and its failure line was erased. The outcome of this very make decides.
    const end: StepEnd = await makeBrief(ctx, project, key, false, brief);
    if (end === "canceled") {
      // Stop ends the loop: the next brief's run must not start. Briefs already made stay made and claimed.
      f.briefs = "stopped";
      f.note = { tone: "neutral", text: ctx.t("Stopped while the briefs were made. Briefs already made stay. Press Try Again to make the rest."),
        path: null, ref: null, logRef: null, fix: tryAgain(ctx) };
      return;
    }
    if (end === "ok") {
      f.keys.push(key);
      f.firstItems[key] = cardOf(ctx, key)?.items ?? brief.items;
      // The flow says once that the backup was made; the block's own line would repeat it for every brief. Only that plain
      // "ok" line goes: a neutral line (the first backup was gone, so Undo covers less) changes what Undo does and stays.
      if (cardNoteOf(ctx, key)?.tone !== "neutral") {
        dismissBriefNote(ctx, key);
      }
    } else if (!failedNote) {
      // The block's own line says what failed and why (with its log); the flow keeps it, since a brief that was not made
      // has no block to carry it.
      failedNote = cardNoteOf(ctx, key);
    }
  }
  if (failedNote || f.keys.length < planned.length) {
    f.briefs = "failed";
    f.note = { ...(failedNote ?? { tone: "bad" as const, text: ctx.t("A brief could not be made. Nothing was changed."), path: null, ref: null, logRef: null, fix: null }),
      fix: tryAgain(ctx) };
    return;
  }
  f.briefs = "done";
}

/** Step 3, the developer's Check Result: every brief of the flow is checked, then the project is read again. */
export async function guidedCheck(ctx: TabContext, project: string, locale: string): Promise<void> {
  // More than one run in this action (steps, loop): a Stop on one ends the rest, never starts the next (steps.ts).
  ctx = stepped(ctx);
  const f = flows(ctx)[locale];
  if (!f || !f.keys.length || f.segmentSince) {
    ctx.refresh();
    return;
  }
  f.check = "running";
  // A halted flow keeps the line of the step that ended it (it still carries Try Again); a finished one starts clean.
  if (!endedEarly(f)) {
    f.note = null;
  }
  begin(f);
  ctx.refresh();
  try {
    // Whether THIS run checked every brief successfully. Fix: the halt was cleared when every brief's card held a result, but
    // a card keeps an older result when a check is stopped or fails, so a stopped or failed Check Result cleared the halt on
    // a stale result. The outcome of each check of this run decides.
    let checkedAll = true;
    for (const key of f.keys) {
      const end = await checkBrief(ctx, project, key);
      if (end !== "ok") {
        checkedAll = false;
      }
      // Stop ends the loop: the next brief's check must not start (the card's own line says the check was stopped).
      if (end === "canceled") {
        if (!endedEarly(f)) {
          f.note = { tone: "neutral", text: ctx.t("Stopped while the briefs were checked. Press Check Result to check them again."),
            path: null, ref: null, logRef: null, fix: null };
        }
        break;
      }
    }
    // Fix: a halted flow (a stop or a failed brief) kept its halted stage for good, so it never showed a verdict even after
    // every brief it made was checked. A Check Result that checked every brief is the developer finishing the flow by hand,
    // so the halt and its Try Again note are cleared and the verdict shows. Fix: that holds only when the flow also MADE
    // every brief the plan asked for; a flow whose part 2 was never made is not finished by checking part 1, and clearing
    // the halt would count part 2's texts as "left for a translator". It keeps its Try Again note instead.
    if (checkedAll && f.keys.length > 0 && f.keys.length >= f.planned) {
      if (f.rules === "stopped" || f.rules === "failed") {
        f.rules = "done";
      }
      if (f.briefs === "stopped" || f.briefs === "failed") {
        f.briefs = "done";
      }
      f.note = null;
    }
  } finally {
    end(f);
    f.check = "waiting";
    // The project is read again, so the lists and counts show what the AI edits fixed.
    ctx.requestCheck("project", "fix this language checked");
    ctx.refresh();
  }
}

/** The one Undo AI Edits of the flow: every checked brief whose Undo is available is taken back, one after the other. */
export async function guidedUndoAi(ctx: TabContext, project: string, locale: string): Promise<void> {
  // More than one run in this action (steps, loop): a Stop on one ends the rest, never starts the next (steps.ts).
  ctx = stepped(ctx);
  const f = flows(ctx)[locale];
  if (!f) {
    return;
  }
  for (const key of f.keys) {
    if (cardOf(ctx, key)?.result?.undo.available) {
      // Stop ends the loop: the card's own line says the undo was stopped, and the next brief is left as it is.
      if (await undoBrief(ctx, project, key) === "canceled") {
        return;
      }
    }
  }
}

/** Close a flow's block: its briefs go back to the Brief for AI Tool card (nothing is deleted). */
export function guidedDismiss(ctx: TabContext, locale: string): void {
  delete flows(ctx)[locale];
  ctx.refresh();
}
