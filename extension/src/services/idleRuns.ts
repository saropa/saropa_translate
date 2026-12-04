/*
 * "Translate when the PC is idle" (UI reorganization plan 9.2, work item 17).
 *
 * When the owner turns the switch on (setting run.backgroundWhenIdle, off by default), this service:
 *   1. starts the background helper (`daemon serve`, services/helper.ts) when none answers, once per
 *      window start or switch-on, so idle runs work after VS Code starts;
 *   2. asks the running helper to queue one idle job per opted-in project (`jobs.queue_idle`,
 *      daemon/idle_jobs.py). The helper decides the projects and locales and keeps each job waiting
 *      until the PC has been idle long enough (daemon/admission.py);
 *   3. says, as codes the Settings screen turns into plain lines, what stops idle runs and its fix.
 *
 * The switch is the owner's go-ahead for those scheduled jobs (project CLAUDE.md: a job the owner
 * schedules). This service never sets the run go-ahead variable: the helper starter removes it, and
 * each job carries the helper's owner record instead (daemon/schema.py check_owner).
 *
 * No vscode import: the setting, the helper starter and the helper's API are injected, so the tests
 * drive fakes and never start a real helper or queue a real job.
 */
import { HelperControl, HelperOutcome } from "./helper";
import { Action, HubError, JobRow, StatusDoc } from "../types";

/** How often a running helper is asked again for new idle jobs (new missing texts after edits). */
export const REQUEUE_MS = 30 * 60 * 1000;

/** The action that asks the helper for idle jobs (daemon/api.py ACTIONS). */
export const QUEUE_IDLE: Action = { kind: "jobs.queue_idle" };

/** Job states that are still to run or running (daemon/status.py: everything but done, failed, stopped). */
const OPEN_STATES = new Set(["queued", "running", "paused"]);

/** Per-project reasons the helper gives (daemon/idle_jobs.py SKIP_REASONS). */
export type IdleSkipWhy = "not_included" | "changes_not_allowed" | "already_queued" | "unreadable" | "nothing_missing";

/** One project that got no new job, and why. */
export interface IdleSkip {
  project: string;
  why: string;
}

/**
 * What stops idle runs, as a code; "" when nothing does. The screen turns each into a plain line with
 * its fix (UI style guide 7.11): a button where one can clear it, else a sentence saying where.
 */
export type IdleBlock = "" | "no_tool" | "not_started" | "helper_down" | "old_helper" | "refused" | "no_projects";

/** The state the Settings screen draws. */
export interface IdleRunsView {
  /** The switch's value. */
  on: boolean;
  /**
   * off: neutral, nothing runs. starting: the helper or the first answer is on its way. ready: the
   * helper runs and every included project has its job or has nothing missing. blocked: see `why`.
   * Never "ready" while something stops the runs, so the screen never shows green then.
   */
  phase: "off" | "starting" | "ready" | "blocked";
  why: IdleBlock;
  /** Idle jobs in the helper's queue that are still to run (or running). */
  waiting: number;
  /** Projects that got no new job at the last ask, with the reason code. */
  skipped: IdleSkip[];
  /** The helper's own words for a refusal (why "refused"); shown as untrusted text. */
  problems: string[];
  /** True while a Check Again click is being acted on. */
  busy: boolean;
}

/** What the Settings tab may ask of idle runs (TabContext.idleRuns). */
export interface IdleRunsControl {
  view(): IdleRunsView;
  /** The fix button: start the helper again when it is down, then ask it for jobs again now. */
  retry(): Promise<void>;
}

/** What the service needs from the extension; every member is replaceable in tests. */
export interface IdleRunsDeps {
  /** The switch (setting run.backgroundWhenIdle). */
  enabled(): boolean;
  /** The background helper starter (services/helper.ts). */
  helper: HelperControl;
  /** POST one action to the running helper (DaemonClient.act); rejects with HubError. */
  act(action: Action): Promise<unknown>;
  /** Ask for a fresh helper status now (the extension's poll); the answer comes back through tick(). */
  poll?(): void;
  /** Milliseconds now; injected so tests move time. */
  now(): number;
  /** Redraw what shows the state (the Settings screen). */
  changed?(): void;
  /** One line for the extension's own log. */
  log?(line: string): void;
}

/** The parsed answer of jobs.queue_idle (daemon/hub_backend.py _queue_idle). */
interface QueueAnswer {
  queued: number;
  skipped: IdleSkip[];
}

/** Read the helper's answer defensively: it comes over the wire, so only well-formed parts are kept. */
export function parseAnswer(raw: unknown): QueueAnswer {
  const obj = raw && typeof raw === "object" ? raw as { queued?: unknown; skipped?: unknown } : {};
  const queued = Array.isArray(obj.queued) ? obj.queued.length : 0;
  const skipped = Array.isArray(obj.skipped)
    ? (obj.skipped as unknown[]).flatMap((s) => {
      const row = s && typeof s === "object" ? s as { project?: unknown; why?: unknown } : {};
      // A row without a name or a reason cannot be shown with a fix, so it is left out.
      return typeof row.project === "string" && typeof row.why === "string" ? [{ project: row.project, why: row.why }] : [];
    })
    : [];
  return { queued, skipped };
}

/** Idle jobs still to run, from the helper's status (jobs.v1 rows carry the job's window). */
export function waitingIdleJobs(jobs: readonly JobRow[]): number {
  return jobs.filter((j) => j.window === "idle" && OPEN_STATES.has(j.state)).length;
}

/**
 * True when no included project can get an idle job: every project was skipped for a reason the owner
 * has to clear (not included, changes not allowed, unreadable), and none is waiting or merely done.
 */
function nothingCanRun(answer: QueueAnswer, waiting: number): boolean {
  if (waiting > 0 || answer.queued > 0) {
    return false;
  }
  // "already_queued" and "nothing_missing" are fine states: a job waits, or there is nothing to do.
  return !answer.skipped.some((s) => s.why === "already_queued" || s.why === "nothing_missing");
}

/** The idle-runs service: one per window. */
export class IdleRuns implements IdleRunsControl {
  /** Whether this switch-on (or window start) already tried to start the helper. */
  private startTried = false;
  /** The starter's answer to that try; "" when it worked or nothing was tried. */
  private startWhy: HelperOutcome["why"] = "";
  /** True when this service started the helper, so turning the switch off stops only that one. */
  private startedHere = false;
  /** When the helper was last asked for jobs (ms), or null to ask at the next answer from it. */
  private askedAt: number | null = null;
  private asking = false;
  private answer: QueueAnswer | null = null;
  /** A refusal of the last ask, kept until the next ask works. */
  private failure: { why: "old_helper" | "refused"; problems: string[] } | null = null;
  /** The helper's last status, null while none answers. */
  private doc: StatusDoc | null = null;
  private busy = false;
  /** The switch's value at the last tick, to notice it being turned off or on. */
  private wasOn = false;

  constructor(private readonly deps: IdleRunsDeps) {}

  /**
   * One step, after each helper status poll (null when no helper answers). Starts the helper once when
   * it is needed and asks it for jobs when due. Never throws: a failure becomes the view's reason.
   */
  async tick(doc: StatusDoc | null): Promise<void> {
    this.doc = doc;
    const on = this.deps.enabled();
    if (!on) {
      // Turned off: forget everything, so turning it on again starts afresh. Only a helper this
      // service started is stopped; one the owner started by hand keeps running.
      if (this.wasOn) {
        this.reset();
        if (this.startedHere && this.deps.helper.owned()) {
          await this.deps.helper.stop();
        }
        this.startedHere = false;
        this.deps.changed?.();
      }
      this.wasOn = false;
      return;
    }
    if (!this.wasOn) {
      // Just turned on (or the window just started with it on): a fresh start try and a fresh ask.
      this.reset();
      this.wasOn = true;
    }
    if (!doc) {
      await this.startOnce();
      return;
    }
    const due = this.askedAt === null || this.deps.now() - this.askedAt >= REQUEUE_MS;
    if (due && !this.asking) {
      await this.ask();
    }
  }

  view(): IdleRunsView {
    const on = this.deps.enabled();
    const base = { on, waiting: this.doc ? waitingIdleJobs(this.doc.jobs || []) : 0, skipped: this.answer?.skipped ?? [],
      problems: this.failure?.problems ?? [], busy: this.busy };
    if (!on) {
      return { ...base, phase: "off", why: "" };
    }
    if (!this.doc) {
      // The starter's own reason wins; a helper this window is starting is on its way; else it is down.
      if (this.startWhy === "no_tool" || this.startWhy === "not_started") {
        return { ...base, phase: "blocked", why: this.startWhy };
      }
      if (this.deps.helper.owned() || !this.startTried) {
        return { ...base, phase: "starting", why: "" };
      }
      return { ...base, phase: "blocked", why: "helper_down" };
    }
    if (this.failure) {
      return { ...base, phase: "blocked", why: this.failure.why };
    }
    if (!this.answer) {
      return { ...base, phase: "starting", why: "" };
    }
    if (nothingCanRun(this.answer, base.waiting)) {
      return { ...base, phase: "blocked", why: "no_projects" };
    }
    return { ...base, phase: "ready", why: "" };
  }

  async retry(): Promise<void> {
    // The fix button of every blocked state: a fresh start try and a fresh ask at the next answer.
    this.busy = true;
    this.deps.changed?.();
    // An older helper this window started is stopped first, so the new start runs the current code.
    // One started elsewhere cannot be stopped from here; the screen's sentence says so.
    const restart = this.failure?.why === "old_helper" && this.deps.helper.owned();
    this.reset();
    try {
      if (restart) {
        await this.deps.helper.stop();
        this.doc = null;
      }
      if (!this.doc) {
        await this.startOnce();
      }
    } finally {
      this.busy = false;
      // The poll brings the helper's status, and its tick asks for jobs.
      this.deps.poll?.();
      this.deps.changed?.();
    }
  }

  /** Forget the last start try and answer. */
  private reset(): void {
    this.startTried = false;
    this.startWhy = "";
    this.askedAt = null;
    this.answer = null;
    this.failure = null;
  }

  /** Start the helper once per switch-on; a failure stays as the reason until Check Again. */
  private async startOnce(): Promise<void> {
    if (this.startTried) {
      return;
    }
    this.startTried = true;
    const outcome = await this.deps.helper.start();
    this.startWhy = outcome.ok ? "" : outcome.why;
    // Only a helper this window started is ever stopped by the switch.
    this.startedHere = this.startedHere || (outcome.ok && this.deps.helper.owned());
    this.deps.log?.(`idle runs: helper start ${outcome.ok ? "ok" : outcome.why}`);
    this.deps.changed?.();
  }

  /** Ask the running helper for idle jobs. */
  private async ask(): Promise<void> {
    this.asking = true;
    try {
      this.answer = parseAnswer(await this.deps.act(QUEUE_IDLE));
      this.failure = null;
      this.askedAt = this.deps.now();
      this.deps.log?.(`idle runs: ${this.answer.queued} job(s) queued, ${this.answer.skipped.length} project(s) skipped`);
    } catch (err) {
      const hub = err instanceof HubError ? err : null;
      if (hub?.code === "offline") {
        // The helper went away between the status and the ask: the next poll sees it down.
        this.doc = null;
      } else if (hub?.code === "invalid" && hub.problems.some((p) => p.includes("unknown action"))) {
        // A helper older than this extension does not know the action: it has to be started again.
        this.failure = { why: "old_helper", problems: [] };
        this.askedAt = this.deps.now();
      } else {
        this.failure = { why: "refused", problems: hub ? hub.problems : [String((err as Error)?.message || err)] };
        this.askedAt = this.deps.now();
      }
      this.deps.log?.(`idle runs: ask failed: ${hub ? hub.code : String(err)}`);
    } finally {
      this.asking = false;
      this.deps.changed?.();
    }
  }
}
