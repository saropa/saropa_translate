/*
 * The project's own steps after a translation run, started by themselves (UI plan 9.6, work item 18).
 *
 * When a translation run started from the extension (Translate, or a Review redo) ends well, the steps the owner
 * set to "Run automatically after a run" are run with `translate.py after_run <folder> run-auto --json`:
 *   - with the project's automatic commit after review Off, at once;
 *   - with it On, after the Git step (UI plan 9.6: "after the Git step, when one is on"): the automatic commit
 *     reports its end through gitStepEnded(). A commit (and push, when asked) that went through, or nothing to
 *     commit, lets the steps run; a refused commit or a failed push stops them, the way a failed step stops the
 *     steps after it, and the Languages page says so with the way to Finish.
 *
 * Nothing runs for a project whose steps are all Off: the after_run check's list is read first, and run-auto itself
 * runs only the steps the owner turned on (the opt-in is the consent; after-run.v1 "Consent"). The run is an
 * ordinary run of the Setup section (its bar shows in the Languages page's "After translation finishes" card and
 * in What Is Running); its outcome is kept per project for that card.
 *
 * No vscode import: tested with fakes, never with a real step.
 */
import { AfterRunResult, CheckKind, CheckResult } from "../checks/types";
import { AfterRunData } from "../checks/kinds/afterRun";
import { keptKey, readSettings } from "../git/finishModel";
import { RunState } from "../screens/protocol";
import { RunOutcome, RunRequest } from "../screens/runService";
import { KeptStore } from "../screens/tab";
import { Translate } from "../types";

/** The runs whose end may be followed by the project's steps: the same ones the automatic commit follows. */
const WRITING_TABS = new Set(["translate", "review"]);

/** The card on Setup > Languages that shows this run's bar. */
export const AFTER_RUN_ANCHOR = "afterRun";

/** The store key of one project's values (one key per folder, case-folded so Windows spellings agree). */
export function afterRunKey(what: "waiting" | "last", folder: string): string {
  return `afterRun.${what}:${folder.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase()}`;
}

/** A translation run whose steps wait for the Git step. */
export interface AfterRunWaiting {
  /** ISO time the translation run ended. */
  endedAt: string;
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
  log(line: string): void;
  /** The kept values changed: redraw Languages. */
  changed(): void;
}

/** Runs the project's automatic steps after a translation run, after the Git step when one is on. */
export class AfterRunAuto {
  /** Run ids already counted, so a finished run's repeated change events act once. */
  private readonly seen = new Set<string>();
  /** One automatic run at a time per window: a second end while one runs waits for the next run. */
  private busy = false;

  constructor(private readonly deps: AfterRunAutoDeps) {}

  /** True when the project has at least one step set to run automatically (by the newest list read). */
  private anyAuto(): boolean {
    const result = this.deps.check<AfterRunData>("after_run");
    const data = (result?.ok ? result.data : result?.lastGood?.data) ?? null;
    return !!data && data.list.steps.some((s) => s.auto);
  }

  /** A run changed: a translation run that ended well leads to the steps, now or after the Git step. */
  runChanged(run: RunState): void {
    const folder = this.deps.folder();
    // Only an ended, successful translation run of this window; anything else leaves nothing to follow up.
    if (!folder || run.phase !== "done" || !WRITING_TABS.has(run.tab) || this.seen.has(run.id)) {
      return;
    }
    this.seen.add(run.id);
    // No step is set to run by itself: nothing to start and nothing to show.
    if (!this.anyAuto()) {
      return;
    }
    if (readSettings(this.deps.kept.get(keptKey("settings", folder))).commitAfterReview) {
      // The Git step is on: the steps wait for its end (gitStepEnded), which may be after Review is done.
      this.deps.kept.set(afterRunKey("waiting", folder), { endedAt: run.endedAt || this.deps.now().toISOString() } satisfies AfterRunWaiting);
      this.deps.changed();
      return;
    }
    void this.runAuto(folder);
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
      void this.runAuto(folder);
    }
  }

  /** Run every automatic step once; the outcome is kept for the Languages card, never thrown. */
  async runAuto(folder: string): Promise<void> {
    if (this.busy) {
      return;
    }
    this.busy = true;
    const t = this.deps.t;
    try {
      const out = await this.deps.start({ tab: "languages", label: t("Running the steps after translation"), script: "translate",
        args: ["after_run", folder, "run-auto", "--json"], log: "always", anchor: AFTER_RUN_ANCHOR,
        // No click: the owner's opt-in per step is the consent, and run-auto asks for none.
        click: false, auto: true,
        // A step runs the project's own command in its folder (Contacts regenerates and commits its files).
        writesProject: true, writesLocales: "all" });
      this.deps.kept.set(afterRunKey("last", folder), lastOf(out, this.deps.now()));
      this.deps.log(`after_run: run-auto ended (${out.reason}, exit ${out.code})`);
    } finally {
      this.busy = false;
      this.deps.requestCheck("after_run", "steps after translation ran");
      this.deps.changed();
    }
  }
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
