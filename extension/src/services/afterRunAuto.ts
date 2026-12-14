/*
 * The project's own steps after translations are written, started by themselves (UI plan 9.6, work item 18).
 *
 * When a run started from the extension writes translation files and ends well (Translate, Review, or a write from
 * the Problems or Overview screen: the same runs the automatic commit follows), the steps the owner set to "Run
 * automatically after a run" are run with `translate.py after_run <folder> run-auto --json`:
 *   - with the project's automatic commit after review Off, at once, the before-commit steps first
 *     (`--when written`), so the files are ready for a commit made by hand;
 *   - with it On, the before-commit steps at once (`--when before_commit`), and the automatic commit is held until
 *     they end (preparing()); a failed one stops the commit and the later steps. Fix: a project's cleanup that its
 *     commit check needs could only run after the Git step, so the check refused the commit and the cleanup, being
 *     behind a failed Git step, never ran;
 *   - with it On, the other steps after the Git step (UI plan 9.6: "after the Git step, when one is on"): the automatic commit
 *     reports its end through gitStepEnded(). A commit (and push, when asked) that went through, or nothing to
 *     commit, lets the steps run; a refused commit or a failed push stops them, the way a failed step stops the
 *     steps after it, and the Languages page says so with the way to Finish.
 * A run that only read, or that says it changed no translation file (RunState.wroteNothing), is not followed.
 *
 * run-auto itself runs only the steps the owner turned on (the opt-in is the consent; after-run.v1 "Consent"), and it
 * is asked every time. Fix: the screen skipped asking when the step list read in this window showed no step on, but
 * the switch is kept in the tool's own data, which no check watches, so a step turned on from a console or another
 * window was skipped. With no step on, the tool runs nothing and the run leaves no trace (RunRequest.quietWhen).
 * Otherwise it is an ordinary run of the Setup section (its bar, with the step's output while it runs, shows in the
 * Languages page's "After translation finishes" card and in What Is Running); its outcome is kept per project.
 *
 * The steps never start in the middle of the work: while a click that writes is still under way (one write per row,
 * fixes then retranslation), while earlier steps still run, or while another run holds Setup, they are kept as
 * waiting and started when that ends, once.
 *
 * Scope (said on the step cards too): only writes started in this window are followed. Idle runs of the background
 * helper run without VS Code, so no step follows them.
 *
 * No vscode import: tested with fakes, never with a real step.
 */
import { AfterRunResult, CheckKind, CheckResult } from "../checks/types";
import { WRITING_TABS, wroteIn } from "../git/autoCommit";
import { keptKey, readSettings } from "../git/finishModel";
import { RunState, sectionOf } from "../screens/protocol";
import { RunOutcome, RunRequest } from "../screens/runService";
import { KeptStore } from "../screens/tab";
import { safe, t } from "../errorReport";
import { Translate } from "../types";

/** The card on Setup > After Translating that shows this run's bar. */
export const AFTER_RUN_ANCHOR = "afterRun";

/** True for a run-auto answer that ran, refused and skipped nothing: no step was set to run at that moment. */
export function nothingSet(json: unknown): boolean {
  const doc = json as AfterRunResult | null;
  return doc?.schema === "after-run-result.v1" && !doc.runs.length && !doc.refused.length && !doc.skipped.length;
}

/** True when a run-auto run ended well with nothing set to run. */
export function ranNothing(out: RunOutcome): boolean {
  return out.ok && nothingSet(out.json);
}

/**
 * The store key of one project's values (one key per folder, case-folded so Windows spellings agree).
 * "prepare": before-commit steps still owed, which hold the automatic commit; kept, so a closed window keeps the hold.
 */
export function afterRunKey(what: "waiting" | "last" | "prepare", folder: string): string {
  return `afterRun.${what}:${folder.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase()}`;
}

/** A write whose steps wait: for the Git step, or (`on: "run"`) for the work under way to end. */
export interface AfterRunWaiting {
  /** ISO time the writing run ended, or the steps were put off. */
  endedAt: string;
  on?: "run";
  /** With `on: "run"`: "written" when the put-off steps include the before-commit ones (no automatic commit). */
  when?: "written";
}

/** The outcome of the last automatic run, for the Languages card. */
export interface AfterRunLast {
  at: string;
  /**
   * done: every step that ran finished well; failed: a step failed (the later ones were skipped); refused: the tool
   * refused to start (its reason says what to do); git_failed: the Git step failed, so nothing ran; not_started: the
   * run could not start (another run was under way on Setup, say).
   */
  outcome: "done" | "failed" | "refused" | "git_failed" | "not_started";
  /** The tool's or the run service's own sentences: refusals, skipped steps, the start refusal. */
  lines: string[];
  /** Per step that ran: its name, result in plain words and log. */
  runs: { name: string; status: string; result: string; log: string }[];
  /** The run's own log, when one was written. */
  log: string | null;
}

/** The saved waiting record, or null. */
export function readWaiting(value: unknown): AfterRunWaiting | null {
  const v = value as AfterRunWaiting | null;
  return v && typeof v === "object" && typeof v.endedAt === "string" ? v : null;
}

/** The saved last outcome, or null. */
export function readLastRun(value: unknown): AfterRunLast | null {
  const v = value as AfterRunLast | null;
  return v && typeof v === "object" && typeof v.at === "string" && typeof v.outcome === "string" && Array.isArray(v.lines) ? v : null;
}

/** What the service needs from the extension. */
export interface AfterRunAutoDeps {
  t: Translate;
  kept: KeptStore;
  folder(): string | null;
  check<T>(kind: CheckKind): CheckResult<T> | null;
  /** Start one run through the run service (never rejects). */
  start(request: RunRequest): Promise<RunOutcome>;
  requestCheck(kind: CheckKind, reason: string): void;
  now(): Date;
  /** True while a click that writes translation files is still under way. Absent: none is known (tests). */
  acting?(): boolean;
  log(line: string): void;
  /** The kept values changed: redraw Languages. */
  changed(): void;
  /**
   * The before-commit steps of a project ended: with no `failure` the automatic commit may go on; with one (the
   * failed step and its result, in the tool's words) it must not commit.
   */
  prepared?(folder: string, failure?: string): void;
}

/** Runs the project's automatic steps after a translation run, after the Git step when one is on. */
export class AfterRunAuto {
  /** Run ids already counted, so a finished run's repeated change events act once. */
  private readonly seen = new Set<string>();
  /** One automatic run at a time per window: a second end while one runs waits for the next run. */
  private busy = false;

  constructor(private readonly deps: AfterRunAutoDeps) {}

  /** A run changed: a write that ended well leads to the steps, now or after the Git step. */
  runChanged(run: RunState): void {
    // Another run's end may free Setup for steps that were put off.
    if (run.phase !== "running" && sectionOf(run.tab) === "setup") {
      this.startPutOff();
    }
    const folder = this.deps.folder();
    // Only an ended, successful run that wrote translation files; anything else leaves nothing to follow up.
    // Fix (finish review): a read-only run of Translate or Review (reading a backup, a glossary add) also ended
    // "done" and started the project's own steps.
    // Fix: the steps before a translation run also end "done" here, and started the steps after translation before
    // anything had been translated; their run is marked and passed over.
    // A project step run by a click (Problems' Run Update) is not a translation write either.
    // Fix: only Translate and Review were followed, so writes from Problems and Overview never reached the steps.
    if (!folder || run.phase !== "done" || !run.writesTranslations || run.beforeTranslation || run.projectStep || !WRITING_TABS.has(run.tab)
      || this.seen.has(run.id)) {
      return;
    }
    this.seen.add(run.id);
    // A write that changed nothing, or only other projects, is not followed (no upload after no change).
    if (run.wroteNothing || wroteIn(run, folder) === null) {
      return;
    }
    if (readSettings(this.deps.kept.get(keptKey("settings", folder))).commitAfterReview) {
      const endedAt = run.endedAt || this.deps.now().toISOString();
      // The Git step is on: the steps wait for its end (gitStepEnded), which may be after Review is done.
      this.deps.kept.set(afterRunKey("waiting", folder), { endedAt } satisfies AfterRunWaiting);
      // The before-commit steps do not wait for it: they are owed now, and hold the commit until they end. Set before
      // anything is awaited, so a Review check arriving at once already finds the hold.
      this.deps.kept.set(afterRunKey("prepare", folder), { endedAt } satisfies AfterRunWaiting);
      this.deps.changed();
      void safe("after-run prepare", () => this.prepare(folder), { quiet: true, severity: "warning", what: t("The steps after translation could not be started.") });
      return;
    }
    void safe("after-run steps (written)", () => this.runAuto(folder, "written"), { quiet: true, severity: "warning", what: t("The steps after translation could not be started.") });
  }

  /** True while before-commit steps are owed or running: the automatic commit waits for them. */
  preparing(folder: string): boolean {
    return !!readWaiting(this.deps.kept.get(afterRunKey("prepare", folder)));
  }

  /**
   * Run the owed before-commit steps. While other work is under way they stay owed (and the commit held) and start
   * when it ends. A failure stops the commit and the steps after it, as any failed step stops the later ones.
   */
  async prepare(folder: string): Promise<void> {
    const key = afterRunKey("prepare", folder);
    const owed = readWaiting(this.deps.kept.get(key));
    // Nothing owed, a run of these steps already going, or a click still writing the files they would clean.
    if (!owed || this.busy || this.deps.acting?.()) {
      return;
    }
    this.busy = true;
    let refused = false;
    try {
      const out = await this.deps.start(request(this.deps.t("Running the steps before the commit"), folder, "before_commit"));
      this.deps.log(`after_run: run-auto before commit ended (${out.reason}, exit ${out.code})`);
      // Another run holds Setup: still owed, started when it ends.
      if (out.reason === "busy") {
        refused = true;
        return;
      }
      const result = ranNothing(out) ? null : lastOf(out, this.deps.now());
      if (result) {
        this.deps.kept.set(afterRunKey("last", folder), result);
      }
      // A newer write ended while these ran: its files are not cleaned yet, so the steps stay owed for it.
      if (readWaiting(this.deps.kept.get(key))?.endedAt !== owed.endedAt) {
        return;
      }
      this.deps.kept.set(key, undefined);
      if (result && result.outcome !== "done") {
        // The later steps (an upload, say) must not run on files the failed cleanup left.
        this.deps.kept.set(afterRunKey("waiting", folder), undefined);
        this.deps.prepared?.(folder, failureOf(result));
      } else {
        this.deps.prepared?.(folder);
      }
    } finally {
      this.busy = false;
      if (!refused) {
        this.deps.requestCheck("after_run", "steps before the commit ran");
        // The cleanup changes files, so the list of what to commit is read again.
        this.deps.requestCheck("git", "steps before the commit ran");
        this.deps.changed();
        this.startPutOff();
      }
    }
  }

  /** Start the open project's steps that were put off until the work under way ended. */
  startPutOff(): void {
    const folder = this.deps.folder();
    if (!folder) {
      return;
    }
    // Owed before-commit steps go first: the commit, and the steps behind it, wait on them.
    if (this.preparing(folder)) {
      void safe("after-run prepare", () => this.prepare(folder), { quiet: true, severity: "warning", what: t("The steps after translation could not be started.") });
      return;
    }
    const wait = readWaiting(this.deps.kept.get(afterRunKey("waiting", folder)));
    if (wait?.on === "run") {
      this.deps.kept.set(afterRunKey("waiting", folder), undefined);
      void safe("after-run steps (wait ended)", () => this.runAuto(folder, wait.when ?? "after"), { quiet: true, severity: "warning", what: t("The steps after translation could not be started.") });
    }
  }

  /** Keep the steps as waiting for the work under way; kept, so a closed window does not lose them. */
  private putOff(folder: string, phase: "after" | "written"): void {
    this.deps.kept.set(afterRunKey("waiting", folder), { endedAt: this.deps.now().toISOString(), on: "run",
      // Remembered so the put-off pass still includes the before-commit steps.
      ...(phase === "written" ? { when: phase } : {}) } satisfies AfterRunWaiting);
    this.deps.changed();
  }

  /**
   * The automatic commit ended for a project: "ok" (committed, and pushed when asked), "nothing" (no file to
   * commit, or the choice was turned off) or "failed" (refused commit or failed push). Only a waiting project acts.
   */
  gitStepEnded(folder: string, outcome: "ok" | "nothing" | "failed", why?: string): void {
    const key = afterRunKey("waiting", folder);
    if (!readWaiting(this.deps.kept.get(key))) {
      return;
    }
    this.deps.kept.set(key, undefined);
    if (outcome === "failed") {
      // A failed step stops the steps after it (9.6); the Git step counts as one.
      this.deps.kept.set(afterRunKey("last", folder), { at: this.deps.now().toISOString(), outcome: "git_failed",
        lines: why ? [why] : [], runs: [], log: null } satisfies AfterRunLast);
      this.deps.log("after_run: not started, the automatic commit after review failed");
      this.deps.changed();
      return;
    }
    // Only the open project's steps run from this window; another project's wait is dropped with it.
    if (folder.toLowerCase() === (this.deps.folder() || "").toLowerCase()) {
      void safe("after-run steps (git settled)", () => this.runAuto(folder), { quiet: true, severity: "warning", what: t("The steps after translation could not be started.") });
    }
  }

  /**
   * A check finished. Fix (finish review): the Git step can also be settled outside the automatic commit — Finish's
   * Commit button, or turning the automatic commit off on Languages — and both cleared the commit's pending record
   * without telling this service, so the steps waited forever. A waiting project whose Git step no longer waits
   * (no pending record, or the choice is off) is released here as "ok". A refused automatic commit keeps its
   * pending record, so it never releases the steps.
   */
  checkDone(_result: CheckResult): void {
    const folder = this.deps.folder();
    // Before-commit steps still owed (put off, or the window was closed before they ran) are started here, and
    // nothing behind them is released until they have run.
    if (folder && this.preparing(folder)) {
      void safe("after-run prepare", () => this.prepare(folder), { quiet: true, severity: "warning", what: t("The steps after translation could not be started.") });
      return;
    }
    if (!folder || !readWaiting(this.deps.kept.get(afterRunKey("waiting", folder)))) {
      return;
    }
    const gitWaits = readSettings(this.deps.kept.get(keptKey("settings", folder))).commitAfterReview
      && !!this.deps.kept.get(keptKey("pending", folder));
    if (!gitWaits) {
      this.gitStepEnded(folder, "ok");
    }
  }

  /**
   * Run every automatic step once; the outcome is kept for the Languages card, never thrown. "written" runs the
   * before-commit steps first (no automatic commit ran them); "after" is what follows the Git step.
   */
  async runAuto(folder: string, phase: "after" | "written" = "after"): Promise<void> {
    // Fix: a write ending while earlier steps ran was dropped, and steps could start between two writes of one
    // click (a list of rows), before the click had written everything.
    if (this.busy || this.deps.acting?.()) {
      this.putOff(folder, phase);
      return;
    }
    // These steps cover anything put off earlier.
    const key = afterRunKey("waiting", folder);
    if (readWaiting(this.deps.kept.get(key))?.on === "run") {
      this.deps.kept.set(key, undefined);
    }
    this.busy = true;
    const t = this.deps.t;
    // Set when Setup was taken: nothing ran, so nothing is rechecked (a recheck would only ask again at once).
    let refused = false;
    try {
      const out = await this.deps.start(request(t("Running the steps after translation"), folder, phase));
      if (out.reason === "busy") {
        // Another run holds Setup: the steps start when it ends, rather than being reported as failed.
        refused = true;
        this.putOff(folder, phase);
      } else if (!ranNothing(out)) {
        // Nothing set to run leaves the last outcome as it was.
        this.deps.kept.set(afterRunKey("last", folder), lastOf(out, this.deps.now()));
      }
      this.deps.log(`after_run: run-auto ended (${out.reason}, exit ${out.code})`);
    } finally {
      this.busy = false;
      if (!refused) {
        this.deps.requestCheck("after_run", "steps after translation ran");
        this.deps.changed();
        // A write that ended while these steps ran gets its own pass.
        this.startPutOff();
      }
    }
  }
}

/** One automatic run of the project's steps for a moment, as the run service starts it. */
function request(label: string, folder: string, phase: "after" | "written" | "before_commit"): RunRequest {
  return { tab: "after", label, script: "translate",
    // "after" is the tool's default moment, so it is not named.
    args: ["after_run", folder, "run-auto", ...(phase === "after" ? [] : ["--when", phase]), "--json"],
    log: "always", anchor: AFTER_RUN_ANCHOR,
    // No click: the owner's opt-in per step is the consent, and run-auto asks for none.
    click: false, auto: true,
    // The steps' own output streams into the card's bar while they run (UI plan 9.6).
    liveOutput: true,
    // With no step on, the ask leaves no bar, log or notice behind.
    quietWhen: nothingSet,
    // A step runs the project's own command in its folder (Contacts regenerates and commits its files).
    writesProject: true, writesLocales: "all" };
}

/** What failed, in the tool's own words: the failed steps and their results, else its refusal or summary lines. */
function failureOf(result: AfterRunLast): string {
  const failed = result.runs.filter((r) => r.status !== "done").map((r) => `${r.name}: ${r.result}`);
  return (failed.length ? failed : result.lines).join(" ");
}

/** The kept outcome from the run's answer. */
export function lastOf(out: RunOutcome, now: Date): AfterRunLast {
  const doc = out.json as AfterRunResult | null;
  const at = now.toISOString();
  if (!doc || doc.schema !== "after-run-result.v1") {
    // No result document: the run did not start, or stopped before it could answer.
    return { at, outcome: "not_started", lines: out.summary ? [out.summary] : [], runs: [], log: out.log };
  }
  const runs = doc.runs.map((r) => ({ name: r.name, status: r.status, result: r.result, log: r.log }));
  const lines = [...doc.refused.map((r) => r.reason), ...doc.skipped.map((s) => `${s.name}: ${s.reason}`)];
  const outcome = doc.refused.length ? "refused" : out.ok && doc.runs.every((r) => r.status === "done") && !doc.skipped.length ? "done" : "failed";
  return { at, outcome, lines, runs, log: out.log };
}
