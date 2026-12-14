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
import { CardNote, cardKey, cardNoteOf, cardOf, checkBrief, dismissBriefNote, makeBrief, undoBrief } from "./problemsHandover";
import { HELD, MAYBE_USED, NOT_IN_CATALOG, RowView, countTexts, splitFixes } from "./problemsModel";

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
  cancelled: boolean;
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
}

/** One language's flow, as the card remembers it. */
interface Flow {
  locale: string;
  language: string;
  /** Texts with a problem in this language when the flow started: the "of M" of the verdict. */
  total: number;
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
}

/** One flow as the card draws it. */
export interface GuidedFlowView {
  locale: string;
  language: string;
  /** "running" while an automatic step goes, "waiting" for the AI tool and Check Result, "done" at the end. */
  stage: "running" | "waiting" | "done";
  rules: StepState;
  briefs: StepState;
  check: StepState;
  total: number;
  /** The fixed, need-AI and translator counts of the verdict. */
  fixed: number;
  needAi: number;
  forTranslator: number;
  /** The plain verdict sentence, or null while the first steps still run. */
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
}

/** True for a row that is a problem of the text itself (not a missing, unused, held or catalog-only row). */
function isProblem(r: RowView): boolean {
  return !r.known && r.kind !== "missing" && r.kind !== "unused" && r.kind !== MAYBE_USED && r.kind !== NOT_IN_CATALOG && r.kind !== HELD;
}

/** The texts with a problem, per language. */
function problemRows(rows: readonly RowView[], locale: string): RowView[] {
  return rows.filter((r) => r.locale === locale && isProblem(r));
}

/** The counts of the verdict from the flow and the briefs as they stand now (checked briefs count what they fixed). */
function countsOf(ctx: TabContext, f: Flow): { fixed: number; needAi: number; forTranslator: number; checked: number; briefItems: number } {
  let aiFixed = 0;
  let briefItems = 0;
  let checked = 0;
  f.keys.forEach((k) => {
    const card = cardOf(ctx, k);
    if (!card) {
      return;
    }
    briefItems += card.items;
    if (card.result) {
      checked += 1;
      // An undone brief fixed nothing: the verdict counts what stands now.
      aiFixed += card.result.verdict === "undone" ? 0 : Math.min(card.result.counts.fixed, card.items);
    }
  });
  return { fixed: f.ruleFixed + aiFixed, needAi: briefItems - aiFixed, forTranslator: Math.max(0, f.total - f.ruleFixed - briefItems), checked, briefItems };
}

/** The card's view: a row per language with problems, and one block per flow started in this window. */
export function guidedView(ctx: TabContext, rows: readonly RowView[], languages: readonly { locale: string; name: string }[]): GuidedView {
  const names = new Map(languages.map((l) => [l.locale, l.name]));
  const byLocale = new Map<string, RowView[]>();
  rows.filter(isProblem).forEach((r) => byLocale.set(r.locale, [...(byLocale.get(r.locale) ?? []), r]));
  const offers: GuidedOffer[] = [...byLocale.entries()].map(([locale, list]) => ({ locale, language: names.get(locale) || locale,
    texts: countTexts(list), fixable: countTexts(splitFixes(list).byRule) }))
    .sort((a, b) => b.texts - a.texts || a.language.localeCompare(b.language));
  const views: GuidedFlowView[] = Object.values(flows(ctx)).map((f) => {
    const c = countsOf(ctx, f);
    const running = f.segmentSince !== null;
    // Waiting: briefs exist and at least one is not checked yet. Done: nothing is waiting on the AI tool.
    const waiting = !running && f.keys.length > 0 && c.checked < f.keys.length;
    const stage: GuidedFlowView["stage"] = running ? "running" : waiting ? "waiting" : "done";
    // The third step is the developer's Check Result: its state follows the briefs' checks.
    const check: StepState = f.keys.length === 0 ? (running ? "waiting" : "none")
      : c.checked >= f.keys.length ? "done" : f.check === "running" ? "running" : "waiting";
    const verdict = stage === "running" ? null : ctx.t("{fixed} of {total} problems fixed; {ai} need your AI tool; {translator} left for a translator.",
      { fixed: c.fixed, total: f.total, ai: c.needAi, translator: c.forTranslator });
    const next = stage === "running" ? ctx.t("Wait for the steps to finish.")
      : stage === "waiting" ? ctx.t("Paste into your AI coding tool, then press Check Result.")
        : c.needAi > 0 ? ctx.t("Some texts are still open after the AI edits. In each brief below, make a brief for the texts left, or press Queue for Next Run. Nothing is translated until a run is started on Translate.")
          : c.forTranslator > 0 ? ctx.t("The texts left need a person who reads {language}. Open For Translators.", { language: f.language })
            : ctx.t("Nothing is left to fix in {language}.", { language: f.language });
    const canUndoAi = f.keys.some((k) => !!cardOf(ctx, k)?.result?.undo.available);
    return { locale: f.locale, language: f.language, stage, rules: f.rules, briefs: f.briefs, check, total: f.total, fixed: c.fixed,
      needAi: c.needAi, forTranslator: c.forTranslator, verdict, next, startedAt: f.startedAt, runningSince: f.segmentSince, workMs: f.workMs,
      briefKeys: f.keys.slice(), canUndoAi, toTranslators: stage === "done" && c.forTranslator > 0, note: f.note };
  });
  return { offers, flows: views, claimed: Object.values(flows(ctx)).flatMap((f) => f.keys) };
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
  const known = flows(ctx)[locale];
  // A flow is running already: its button is drawn off, so only a stale click gets here.
  if (known?.segmentSince) {
    return;
  }
  const rows = problemRows(deps.rows(), locale);
  // The older flow's briefs go back to the Brief for AI Tool card: this flow owns only what it makes itself.
  const f: Flow = { locale, language: deps.name(locale), total: countTexts(rows), startedAt: new Date().toISOString(), segmentSince: null,
    workMs: 0, rules: "waiting", briefs: "waiting", check: "waiting", ruleFixed: 0, undoId: null, keys: [], note: null };
  flows(ctx)[locale] = f;
  begin(f);
  ctx.refresh();
  try {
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

/** Step 1: the language's rule repairs through the same write as Fix Texts by Rule (backup, Undo line in this card). */
async function stepRules(ctx: TabContext, f: Flow, rows: RowView[], deps: GuidedDeps): Promise<void> {
  const byRule = splitFixes(rows).byRule;
  if (!byRule.length) {
    f.rules = "none";
    ctx.refresh();
    return;
  }
  // The write gates: changes allowed, window up to date. The tab says why (with its button) in this card.
  if (deps.blocked()) {
    f.rules = "stopped";
    f.note = { tone: "neutral", text: ctx.t("Stopped before anything was changed. Allow changes to this project in the line above, then press Fix This Language again."),
      path: null, ref: null, logRef: null, fix: null };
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
    f.rules = done.cancelled ? "stopped" : "failed";
    f.note = done.cancelled
      ? { tone: "neutral", text: ctx.t("Stopped during step 1. Press Fix This Language to continue; texts already fixed stay fixed, and Undo is in the line above."),
        path: null, ref: null, logRef: null, fix: null }
      : { tone: "bad", text: ctx.t("Step 1 did not finish, so no brief was made. Nothing else was changed. The line above says why."),
        path: null, ref: null, logRef: null, fix: { label: ctx.t("Try Again"), op: "guidedStart" } };
    ctx.refresh();
    return;
  }
  f.rules = "done";
  ctx.refresh();
}

/** Step 2: read what is left, then make one brief per language and group (backup first) with the existing button's code. */
async function stepBriefs(ctx: TabContext, project: string, f: Flow): Promise<void> {
  f.briefs = "running";
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Reading what is left"), script: "translate", args: ["handover", project, "plan", "--json"],
    log: "onFailure", resultInTab: true });
  if (outcome.reason === "cancel") {
    f.briefs = "stopped";
    f.note = { tone: "neutral", text: ctx.t("Stopped before the briefs were made. Press Fix This Language to make them; nothing else was changed."),
      path: null, ref: null, logRef: null, fix: null };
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
    fix: { label: ctx.t("Try Again"), op: "guidedStart" } };
    return;
  }
  // Nothing left for an AI tool: the flow is finished (the rules fixed what a rule can, the rest is for a translator).
  if (!planned.length) {
    f.briefs = "none";
    return;
  }
  let failedNote: CardNote | null = null;
  for (const brief of planned) {
    const key = cardKey(brief.group, brief.locale, brief.part);
    await makeBrief(ctx, project, key, false, brief);
    if (cardOf(ctx, key)?.stage === "made") {
      f.keys.push(key);
      // The flow says once that the backup was made; the block's own line would repeat it for every brief.
      dismissBriefNote(ctx, key);
    } else if (!failedNote) {
      // The block's own line says what failed and why (with its log); the flow keeps it, since a brief that was not made
      // has no block to carry it.
      failedNote = cardNoteOf(ctx, key);
    }
  }
  if (failedNote || f.keys.length < planned.length) {
    f.briefs = "failed";
    f.note = { ...(failedNote ?? { tone: "bad" as const, text: ctx.t("A brief could not be made. Nothing was changed."), path: null, ref: null, logRef: null, fix: null }),
      fix: { label: ctx.t("Try Again"), op: "guidedStart" } };
    return;
  }
  f.briefs = "done";
}

/** Step 3, the developer's Check Result: every brief of the flow is checked, then the project is read again. */
export async function guidedCheck(ctx: TabContext, project: string, locale: string): Promise<void> {
  const f = flows(ctx)[locale];
  if (!f || !f.keys.length || f.segmentSince) {
    ctx.refresh();
    return;
  }
  f.check = "running";
  f.note = null;
  begin(f);
  ctx.refresh();
  try {
    for (const key of f.keys) {
      await checkBrief(ctx, project, key);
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
  const f = flows(ctx)[locale];
  if (!f) {
    return;
  }
  for (const key of f.keys) {
    if (cardOf(ctx, key)?.result?.undo.available) {
      await undoBrief(ctx, project, key);
    }
  }
}

/** Close a flow's block: its briefs go back to the Brief for AI Tool card (nothing is deleted). */
export function guidedDismiss(ctx: TabContext, locale: string): void {
  delete flows(ctx)[locale];
  ctx.refresh();
}
