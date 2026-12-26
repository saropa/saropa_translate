/*
 * Multi-step actions: one click that starts more than one run (a preview then a write, one write per row, a write
 * then the known-problems tidy, one run per project). Stop on the run bar ends only the run it shows; before this
 * module each action checked for a stopped step itself, and every action that forgot (or a new step added later)
 * let the next run start after Stop. Here the check is part of the context the action runs with: once any step
 * of the action ends stopped, no further run of that action starts, cleanup runs included, so Stop between steps
 * is honored by construction instead of by each action remembering to look.
 *
 * Use: the first statement of an action that can start more than one run is `ctx = stepped(ctx);`. Every run
 * it starts, itself or through the helpers it hands ctx to, then goes through the guard. The guard test
 * (test/unit/steps.guard.test.ts) fails when a screen chains runs without it.
 *
 * After Stop, an action with two or more named items (RunRequest.item, plan()) gets a summary on the stopped
 * run's bar, in its own card, in place of the bar's "Stopped.": "Stopped. Done: 1 of 2. Not done: fr.arb. Press
 * the same button again to do the rest." The tabs drop their own stop lines, so the fact is said once.
 *
 * No vscode import: tested without VS Code.
 */
import { RunOutcome, StepItem } from "./runService";
import { TabContext, TabRunRequest } from "./tab";

/** A tab context whose runs belong to one multi-step action (see the file comment). */
export interface SteppedContext extends TabContext {
  /** True once a step of this action ended stopped (Stop on the run bar); later runs are not started. */
  readonly stopped: boolean;
}

/** Marks a context made by stepped(), so a helper handed one keeps the action's state instead of starting anew. */
const STEPPED = Symbol("stepped");

/**
 * The outcomes of steps that were not started because the action was stopped. A WeakSet, not a field on the
 * outcome: RunOutcome is the run service's contract, and a real stopped run must stay told apart from a
 * skipped step (a tab may still need the stopped run's own outcome: its log, its partial result).
 */
const SKIPPED = new WeakSet<RunOutcome>();

/** What one action knows of its items (the files, languages, projects or texts its steps handle). */
interface Record_ {
  /**
   * Items in order: the ones plan() declared, then any a step named that the plan did not. Keyed by id, not by
   * the name shown: two files or texts with the same name (app_en.arb in two folders) stay two items.
   */
  items: StepItem[];
  /** Each item's last step, by id: done (finished), failed (ran, did not finish), open (stopped or never started). */
  state: Map<string, "done" | "failed" | "open">;
  /**
   * What the person does next, said after the counts; set by the action (nextStep). Undefined: the same button
   * does the rest. Empty: the action's own card says it, beside the button that does it.
   */
  next?: string;
  /** The run id of the step that was stopped, whose run bar carries the summary. */
  stoppedRun: string | null;
  /** The summary last sent, so a long list of skipped rows sends it once, not once per row (each send redraws). */
  sent: string | null;
  /** Ends the action without a run of its own having been stopped (stopSteps). */
  halt: () => void;
}

/** The record of each stepped context, kept apart so the context itself stays a plain TabContext for callers. */
const RECORDS = new WeakMap<TabContext, Record_>();

/**
 * The record of a context's action. A context derived from a stepped one (Fix All's, which also watches its runs)
 * is not a key itself, so its prototypes are looked up: without this plan() and the stop summary did nothing there.
 */
function recordOf(ctx: TabContext): Record_ | undefined {
  for (let c: TabContext | null = ctx; c; c = Object.getPrototypeOf(c) as TabContext | null) {
    const record = RECORDS.get(c);
    if (record) {
      return record;
    }
  }
  return undefined;
}

/**
 * Ends a context's action when the person's Stop fell between two of its runs, so no step reads as still going on.
 * A plain context, outside any action, ignores it.
 */
export function stopSteps(ctx: TabContext): void {
  recordOf(ctx)?.halt();
}

/** Names shown in the summary before the rest are counted ("a, b, c and 4 more"). */
const NAMES_SHOWN = 3;

/**
 * The context of one multi-step action. Its run() starts runs as ctx.run() does until one ends with reason
 * "cancel"; from then on every run() resolves at once, without starting anything, with a stopped outcome
 * (skipped() is true for it). Everything else reads through to ctx, so memory, checks and the confirm click
 * are the action's own. Handed a context that is already stepped, it returns that same context: a helper that
 * guards itself (eachRow) then shares its caller's state, and a Stop in the helper also ends the caller's
 * later steps.
 *
 * Each run may name the item it handles (RunRequest.item). After Stop, when the action has two or more items,
 * the stopped run's bar (in the action's own card) says what was done and what was not, in place of its plain
 * "Stopped.", with the next step: see stopLine().
 */
export function stepped(ctx: TabContext): SteppedContext {
  // Already one action's context: the same one, never a fresh state that would forget an earlier Stop.
  if ((ctx as Partial<Record<typeof STEPPED, true>>)[STEPPED]) {
    return ctx as SteppedContext;
  }
  let stopped = false;
  const record: Record_ = { items: [], state: new Map(), stoppedRun: null, sent: null, halt: () => { stopped = true; } };
  // Object.create keeps every member of ctx (getters and later changes included) and overrides only these.
  const derived = Object.create(ctx) as SteppedContext & Record<typeof STEPPED, true>;
  RECORDS.set(derived, record);
  Object.defineProperty(derived, STEPPED, { value: true });
  Object.defineProperty(derived, "stopped", { get: () => stopped, enumerable: true });
  Object.defineProperty(derived, "run", {
    enumerable: true,
    value: async (request: TabRunRequest): Promise<RunOutcome> => {
      // A step after Stop: nothing starts. The outcome reads as stopped, so callers that already treat a
      // stopped run as "not done" do the same here, and nothing is written, refused or reported as failed.
      if (stopped) {
        const skip: RunOutcome = { ok: false, code: null, reason: "cancel", json: null, log: null, summary: "" };
        SKIPPED.add(skip);
        mark(record, request.item, "open");
        // A step the plan did not name adds a name: the summary on the bar grows with it.
        tellStop(derived, record);
        return skip;
      }
      const outcome = await ctx.run(request);
      // Only Stop ends the action. A refusal (busy, runs off) or a failure keeps today's per-action handling:
      // the rest of a row list carries on after one refused row (plan 7.5).
      if (outcome.reason === "cancel") {
        stopped = true;
        record.stoppedRun = outcome.runId ?? null;
      }
      mark(record, request.item, outcome.ok ? "done" : outcome.reason === "cancel" ? "open" : "failed");
      if (stopped) {
        tellStop(derived, record);
      }
      return outcome;
    },
  });
  return derived;
}

/**
 * Name the items an action will handle, before its first run, so items never reached after a Stop are still
 * listed as not done (an action that stops its loop early never names them in a run). A plain context, outside
 * any action, ignores it.
 */
export function plan(ctx: TabContext, items: readonly StepItem[]): void {
  const record = recordOf(ctx);
  // Outside a stepped action there is no summary to build.
  if (!record) {
    return;
  }
  for (const item of items) {
    // Named only: an item a step already handled keeps its state (a helper may plan rows its caller planned).
    if (!record.state.has(item.id)) {
      mark(record, item, "open");
    }
  }
  // Planned after the Stop (a helper entered once the action was stopped): the summary gains these names.
  if (stoppedIn(ctx)) {
    tellStop(ctx, record);
  }
}

/** Set an item's state from its newest step (a preview then a write: the write decides). Unnamed steps count for nothing. */
function mark(record: Record_, item: StepItem | undefined, state: "done" | "failed" | "open"): void {
  if (!item) {
    return;
  }
  if (!record.state.has(item.id)) {
    record.items.push(item);
  }
  record.state.set(item.id, state);
}

/**
 * Files as items of the summary, by full path: each shown by its file name, or by its path where two share a
 * name (lib/a/app_en.arb and lib/b/app_en.arb), so the names on the bar tell them apart too.
 */
export function fileItems(files: readonly string[]): Map<string, StepItem> {
  // Either separator: the tool gives project-relative paths with "/", a Windows path has "\".
  const base = (file: string) => file.split(/[\\/]/).pop() || file;
  const seen = new Map<string, number>();
  files.forEach((f) => seen.set(base(f), (seen.get(base(f)) || 0) + 1));
  return new Map(files.map((f) => [f, { id: f, name: (seen.get(base(f)) || 0) > 1 ? f : base(f) }]));
}

/**
 * The action's own next step after a Stop, said after the counts, when "Press the same button again to do the
 * rest." is not true for it (Undo forgets what it undid; a restore needs the backup read again). Empty: the
 * action's card already says it beside the button that does it, so the summary gives the counts only.
 */
export function nextStep(ctx: TabContext, sentence: string): void {
  const record = recordOf(ctx);
  // Outside a stepped action there is no summary.
  if (!record) {
    return;
  }
  record.next = sentence;
  // Set after the Stop: the summary on the bar changes with it.
  if (stoppedIn(ctx)) {
    tellStop(ctx, record);
  }
}

/**
 * The summary of a stopped action with two or more items, or null (one item or none: the run bar's plain
 * "Stopped." already says all there is). Counts and names, then what to do (nextStep; by default the same
 * button does the rest).
 */
export function stopLine(ctx: TabContext): string | null {
  const record = recordOf(ctx);
  if (!record || !stoppedIn(ctx) || record.items.length < 2) {
    return null;
  }
  const done = record.items.filter((i) => record.state.get(i.id) === "done");
  const open = record.items.filter((i) => record.state.get(i.id) !== "done");
  // Fix (review): Stop during an unnamed step after every item finished (the known-problems tidy, the backup
  // read after a restore) printed "Not done: ." and "press the same button again", which would redo finished
  // work. Every item is done: the counts alone, plus only a next step the action gave itself (an empty one
  // leaves it to the card, such as Read Backup Again); the default "do the rest" has no rest to do.
  if (!open.length) {
    const all = ctx.t("Stopped. Done: {done} of {total}.", { done: done.length, total: record.items.length });
    return record.next ? `${all} ${record.next}` : all;
  }
  const shown = open.slice(0, NAMES_SHOWN).map((i) => i.name).join(", ");
  // Past three names the rest are counted, so a long list of texts never fills the card.
  const names = open.length > NAMES_SHOWN ? ctx.t("{names} and {count} more", { names: shown, count: open.length - NAMES_SHOWN }) : shown;
  const counts = ctx.t("Stopped. Done: {done} of {total}. Not done: {names}.", { done: done.length, total: record.items.length, names });
  // The action's own next step, or the default; an empty one leaves it to the card (one instruction, once).
  const next = record.next ?? ctx.t("Press the same button again to do the rest.");
  return next ? `${counts} ${next}` : counts;
}

/** Put the summary on the stopped run's bar (the host replaces its "Stopped."); nothing when there is none to give. */
function tellStop(ctx: TabContext, record: Record_): void {
  const line = stopLine(ctx);
  // No run id (a test double, a refused start) or no summary: the bar keeps its own words.
  if (line && record.stoppedRun && line !== record.sent) {
    record.sent = line;
    ctx.stopNote?.(record.stoppedRun, line);
  }
}

/**
 * True once the action of this context was stopped (a plain context, outside any action, never is). For the
 * screen's words only: the run guard itself needs no check. An action uses it where a stopped earlier step must
 * also keep a later line from being drawn ("Stopped." stays the result, not a count from a run that did not
 * finish). A function, not ctx.stopped, because `ctx = stepped(ctx)` keeps the parameter's declared type.
 */
export function stoppedIn(ctx: TabContext): boolean {
  return !!(ctx as Partial<SteppedContext>).stopped;
}

/**
 * True for the outcome of a step that never started because its action was already stopped. Rows of such a
 * step leave the busy state without an error: they were not refused, the person stopped before them.
 */
export function skipped(outcome: RunOutcome): boolean {
  return SKIPPED.has(outcome);
}

/**
 * The plain context under a stepped one (the same context when it is not stepped). Only for a read-only look the
 * action needs because it was stopped: after Stop every run of the stepped context is skipped, yet a write that
 * was stopped part-way must still find out what it left on disk, so its line can say so and offer Undo. Never for
 * a write: that would carry an action on past the person's Stop.
 *
 * Every layer carrying the mark is passed, not only one: a context derived from a stepped one (Fix All's) inherits
 * the mark, so one step up was still the stopped context and the cut-off removal's Undo was never recorded.
 */
export function unstepped(ctx: TabContext): TabContext {
  let plain = ctx;
  while ((plain as Partial<Record<typeof STEPPED, true>>)[STEPPED]) {
    plain = Object.getPrototypeOf(plain) as TabContext;
  }
  return plain;
}
