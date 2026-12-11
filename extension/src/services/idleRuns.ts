/*
 * "Translate when the PC is idle" (UI reorganization plan 9.2, work item 17).
 *
 * When the owner turns the switch on (setting run.backgroundWhenIdle, off by default), this service:
 *   1. starts the background helper (`daemon serve`, services/helper.ts) when none answers, once per
 *      window start or switch-on, so idle runs work after VS Code starts;
 *   2. asks the running helper to queue one idle job per opted-in project (`jobs.queue_idle`,
 *      daemon/idle_jobs.py). The helper decides the projects and locales and keeps each job waiting
 *      until the PC has been idle long enough (daemon/admission.py);
 *   3. says, as codes the Settings screen turns into plain lines, what stops idle runs and its fix,
 *      including a helper that gives no answer within ANSWER_LIMIT_MS;
 *   4. while the switch is off, cancels the idle jobs still open in the helper's queue (waiting, paused or
 *      running), so turning it off leaves no job it queued. Only this switch queues jobs with the idle
 *      window, so an open idle job while it is off is a leftover: one queued just before the switch went
 *      off, or one kept in the helper's queue file while no helper ran. Finished texts stay finished.
 *
 * The switch is a user setting only (package.json scope "application"). The helper and its queue are one per
 * PC user, so a workspace value would make one window queue the jobs that another window, reading the switch
 * as off, cancels.
 *
 * The switch is the owner's go-ahead for those scheduled jobs (project CLAUDE.md: a job the owner
 * schedules). This service never sets the run go-ahead variable: the helper starter removes it, and
 * each job carries the helper's owner record instead (daemon/schema.py check_owner).
 *
 * No vscode import: the setting, the helper starter and the helper's API are injected, so the tests
 * drive fakes and never start a real helper or queue a real job.
 */
import { HelperControl, HelperOutcome } from "./helper";
import { TIMEOUT_PROBLEM } from "../daemonClient";
import { Action, HubError, JobRow, StatusDoc } from "../types";

/** How often a running helper is asked again for new idle jobs (new missing texts after edits). */
export const REQUEUE_MS = 30 * 60 * 1000;

/**
 * How long the helper may take to give its first answer (its status, then the queue request) before idle runs
 * read failed. Long enough for a cold Python start on a busy PC; without a limit a helper that is alive but
 * never answers read "starting" forever, with nothing to click.
 */
export const ANSWER_LIMIT_MS = 60 * 1000;

/** The helper's refusal while another ask's check runs, word for word (daemon/hub_backend.py IDLE_BUSY). */
export const IDLE_BUSY = "The background helper is already checking the projects for idle runs. "
  + "Nothing to do: that check queues the jobs.";

/**
 * How long "already checking" answers may stand in for a real one before the wait counts against the answer
 * limit again, so a check that hangs for good does not read "starting" forever with nothing to click.
 */
export const BUSY_LIMIT_MS = 5 * ANSWER_LIMIT_MS;

/** The action that asks the helper for idle jobs (daemon/api.py ACTIONS). */
export const QUEUE_IDLE: Action = { kind: "jobs.queue_idle" };

/** Job states that are still to run or running (daemon/status.py: everything but done, failed, stopped). */
const OPEN_STATES = new Set(["queued", "running", "paused"]);

/** The action that ends one job (daemon/api.py ACTIONS); finished texts stay finished. */
export function cancelJob(jobId: string): Action {
  return { kind: "jobs.cancel", job_id: jobId };
}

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
export type IdleBlock = "" | "no_tool" | "not_started" | "no_answer" | "helper_down" | "old_helper" | "refused" | "no_projects";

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
  /** Why "refused": the request that failed (method, address, action). */
  request?: string;
  /** Why "refused": true when this window started the helper, so Restart can stop it. */
  owned?: boolean;
  /** Why "refused": the log file of the helper this window started; null for one started elsewhere. */
  log?: string | null;
  /** Why "refused" with no log file: the folder the helper's logs are written to. */
  logFolder?: string;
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
  /** The folder the helper's logs are written to, named when this window has no log file of its own. */
  logFolder?(): string;
  /** Milliseconds now; injected so tests move time. */
  now(): number;
  /** Redraw what shows the state (the Settings screen). */
  changed?(): void;
  /** One line for the extension's own log. */
  log?(line: string): void;
  /**
   * False where leftover idle jobs must not be canceled (fixture mode serves recorded documents, and an
   * action there would act on nothing real). Absent: true.
   */
  mayCancel?(): boolean;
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
  return openIdleJobIds(jobs).length;
}

/**
 * The ids of the idle jobs still open (waiting, paused or running). A helper older than the window field
 * sends no window, so its jobs are never taken for idle ones and never canceled by the switch.
 */
export function openIdleJobIds(jobs: readonly JobRow[]): string[] {
  return jobs.filter((j) => j.window === "idle" && OPEN_STATES.has(j.state)).map((j) => j.job_id);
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
  /** The generation of the ask under way, or null. An ask left hanging from before a reset blocks no new one. */
  private asking: number | null = null;
  /** Since when (ms) idle runs have waited for the helper to answer; null while it has answered. */
  private waitingSince: number | null = null;
  /** Since when (ms) every ask has been answered "already checking"; null after any other outcome. */
  private busySince: number | null = null;
  /** The state last seen by a tick (phase and reason), so a change that only time or a poll made is redrawn. */
  private shown = "";
  private answer: QueueAnswer | null = null;
  /** A refusal of the last ask, kept until the next ask works. */
  private failure: { why: "old_helper" | "refused"; problems: string[]; request?: string } | null = null;
  /** The helper's last status, null while none answers. */
  private doc: StatusDoc | null = null;
  private busy = false;
  /** The switch's value at the last tick, to notice it being turned off or on. */
  private wasOn = false;
  /**
   * Bumped by every reset (switch on or off, Check Again). Fix (review): a helper start or an ask still
   * under way when the switch went off used to land afterwards, so a helper this service started kept
   * running and a stale answer showed. Each await now compares the generation it began in.
   */
  private generation = 0;
  /** True while leftover idle jobs are being canceled, so two polls never cancel the same jobs at once. */
  private sweeping = false;
  /**
   * Jobs whose cancel the helper refused, so the next polls do not ask again every few seconds; the job
   * stays in the helper's queue with its own Cancel in the job menu. Cleared when the switch goes on.
   */
  private readonly cancelRefused = new Set<string>();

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
      let stopHelper = false;
      if (this.wasOn) {
        // Flipped before any await, so a second poll arriving meanwhile does not handle the switch-off again.
        this.wasOn = false;
        this.reset();
        stopHelper = this.startedHere;
        this.startedHere = false;
        this.deps.changed?.();
      }
      // The jobs are canceled before the helper is stopped: a stopped helper keeps its queue file, and the
      // next helper would run them under the idle rules although the switch is off.
      await this.cancelLeftovers(doc);
      if (stopHelper && this.deps.helper.owned()) {
        await this.deps.helper.stop();
      }
      return;
    }
    if (!this.wasOn) {
      // Just turned on (or the window just started with it on): a fresh start try and a fresh ask.
      this.reset();
      this.cancelRefused.clear();
      this.wasOn = true;
    }
    // The wait for an answer starts when none is in hand and ends when the helper gives one.
    if (doc && (this.answer || this.failure)) {
      this.waitingSince = null;
    } else {
      this.waitingSince ??= this.deps.now();
    }
    // Time alone turns "starting" into failed, and a poll alone can clear it: neither has an event of its own.
    this.redrawIfChanged();
    if (!doc) {
      // Fix: a refusal outlived the helper that gave it, so the next helper was not asked for up to
      // REQUEUE_MS and the card kept the old error. No helper: the next one is asked at its first answer.
      // The helper that refused is gone (stopped elsewhere, as the card asks): this window may start one again.
      if (this.failure) {
        this.startTried = false;
      }
      this.failure = null;
      this.askedAt = null;
      await this.startOnce();
      return;
    }
    const due = this.askedAt === null || this.deps.now() - this.askedAt >= REQUEUE_MS;
    if (due && this.asking !== this.generation) {
      await this.ask();
    }
  }

  /** Redraw when the state differs from the one the last tick saw. */
  private redrawIfChanged(): void {
    const view = this.view();
    const now = `${view.phase}/${view.why}`;
    if (now !== this.shown) {
      this.shown = now;
      this.deps.changed?.();
    }
  }

  /** Still waiting for the first answer: "starting", or failed once the wait passed its limit. */
  private waitingPhase(): { phase: "starting" | "blocked"; why: IdleBlock } {
    const late = this.waitingSince !== null && this.deps.now() - this.waitingSince >= ANSWER_LIMIT_MS;
    return late ? { phase: "blocked", why: "no_answer" } : { phase: "starting", why: "" };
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
        return { ...base, ...this.waitingPhase() };
      }
      return { ...base, phase: "blocked", why: "helper_down" };
    }
    if (this.failure) {
      // A refusal carries what the card needs to name it: the request, the log, and whether Restart can work.
      const owned = this.deps.helper.owned();
      return { ...base, phase: "blocked", why: this.failure.why, request: this.failure.request ?? "", owned,
        log: owned ? this.deps.helper.logFile?.() ?? null : null, logFolder: this.deps.logFolder?.() ?? "" };
    }
    if (!this.answer) {
      return { ...base, ...this.waitingPhase() };
    }
    if (nothingCanRun(this.answer, base.waiting)) {
      return { ...base, phase: "blocked", why: "no_projects" };
    }
    return { ...base, phase: "ready", why: "" };
  }

  async retry(): Promise<void> {
    // A click that arrives after the switch was turned off (a screen drawn before) must not start a
    // helper for idle runs that are off; the redraw shows the switch off instead.
    if (!this.deps.enabled()) {
      this.deps.changed?.();
      return;
    }
    // The fix button of every blocked state: a fresh start try and a fresh ask at the next answer.
    this.busy = true;
    this.deps.changed?.();
    // An older helper, one that never answered, or one that refused the request, that this window started is
    // stopped first, so the new start runs a fresh one. One started elsewhere cannot be stopped from here;
    // the screen's sentence says so. Fix: a refusal only re-sent the same request to the same helper.
    const why = this.view().why;
    const restart = (why === "old_helper" || why === "no_answer" || why === "refused") && this.deps.helper.owned();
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

  /** Forget the last start try and answer; anything still under way from before is ignored when it lands. */
  private reset(): void {
    this.generation += 1;
    this.startTried = false;
    this.startWhy = "";
    this.askedAt = null;
    this.answer = null;
    this.failure = null;
    // A fresh try gets the full wait again.
    this.waitingSince = null;
    this.busySince = null;
  }

  /** Start the helper once per switch-on; a failure stays as the reason until Check Again. */
  private async startOnce(): Promise<void> {
    if (this.startTried) {
      return;
    }
    this.startTried = true;
    const generation = this.generation;
    const outcome = await this.deps.helper.start();
    const ours = outcome.ok && this.deps.helper.owned();
    this.deps.log?.(`idle runs: helper start ${outcome.ok ? "ok" : outcome.why}`);
    if (generation !== this.generation && !this.deps.enabled()) {
      // Fix (review): the switch went off while the helper was starting. The switch-off saw no helper of
      // its own yet, so the one that just came up for idle runs is stopped here instead of left running.
      if (ours) {
        await this.deps.helper.stop();
      }
      this.deps.changed?.();
      return;
    }
    // Only a helper this window started is ever stopped by the switch.
    this.startedHere = this.startedHere || ours;
    // A Check Again that began meanwhile made its own try (sharing this start); its answer is the one shown.
    if (generation === this.generation) {
      this.startWhy = outcome.ok ? "" : outcome.why;
    }
    this.deps.changed?.();
  }

  /**
   * Cancel the idle jobs still open while the switch is off (see the header, step 4). Runs only on a
   * helper's answer; with no helper the jobs wait in its queue file and are canceled when one answers.
   * A refused cancel is logged and not asked again: the job stays in the job menu with its own Cancel.
   */
  private async cancelLeftovers(doc: StatusDoc | null): Promise<void> {
    if (!doc || this.sweeping || this.deps.mayCancel?.() === false) {
      return;
    }
    const ids = openIdleJobIds(doc.jobs || []).filter((id) => !this.cancelRefused.has(id));
    if (!ids.length) {
      return;
    }
    this.sweeping = true;
    try {
      for (const id of ids) {
        // The switch went on again during the loop: the jobs are wanted again.
        if (this.deps.enabled()) {
          return;
        }
        try {
          await this.deps.act(cancelJob(id));
          this.deps.log?.(`idle runs: switch off, idle job ${id} canceled`);
        } catch (err) {
          const hub = err instanceof HubError ? err : null;
          // The helper went away: the next helper's answer lists the job again and it is canceled then.
          if (hub?.code === "offline") {
            return;
          }
          // Refused (the job ended meanwhile, or the helper says no): not asked again every poll.
          this.cancelRefused.add(id);
          this.deps.log?.(`idle runs: switch off, idle job ${id} not canceled: ${hub ? `${hub.code} ${hub.problems.join("; ")}` : String(err)}`);
        }
      }
    } finally {
      this.sweeping = false;
      // The poll brings the queue without the canceled jobs, so the screens stop listing them.
      this.deps.poll?.();
    }
  }

  /** Ask the running helper for idle jobs. */
  private async ask(): Promise<void> {
    const generation = this.generation;
    this.asking = generation;
    try {
      const answer = parseAnswer(await this.deps.act(QUEUE_IDLE));
      // Fix (review): an answer that lands after the switch went off (or after Check Again) belongs to
      // the earlier state. It is dropped; jobs it queued while the switch is off are canceled at the next
      // poll (cancelLeftovers), and after Check Again the next tick asks again.
      if (generation !== this.generation) {
        this.deps.log?.(`idle runs: answer dropped (switch changed while asking), ${answer.queued} job(s) queued`);
        return;
      }
      this.answer = answer;
      this.failure = null;
      this.waitingSince = null;
      this.busySince = null;
      this.askedAt = this.deps.now();
      this.deps.log?.(`idle runs: ${this.answer.queued} job(s) queued, ${this.answer.skipped.length} project(s) skipped`);
    } catch (err) {
      const hub = err instanceof HubError ? err : null;
      // A failure of an ask from before the last reset says nothing about the state now.
      if (generation !== this.generation) {
        return;
      }
      if (hub?.code === "refused" && hub.problems.includes(IDLE_BUSY)) {
        this.heardBusy();
        return;
      }
      this.busySince = null;
      if (hub?.code === "offline" && hub.problems.includes(TIMEOUT_PROBLEM)) {
        // Fix (memory leak): a timeout read as "helper gone" and left askedAt unset, so every poll asked again
        // while the helper was still working on the earlier asks. The helper is there but slow: wait the full
        // REQUEUE_MS. With no answer in hand the card turns to "no answer", with its fix, at ANSWER_LIMIT_MS.
        this.askedAt = this.deps.now();
      } else if (hub?.code === "offline") {
        // The helper went away between the status and the ask: the next poll sees it down.
        this.doc = null;
      } else if (hub?.code === "invalid" && hub.problems.some((p) => p.includes("unknown action"))) {
        // A helper older than this extension does not know the action: it has to be started again.
        this.failure = { why: "old_helper", problems: [] };
        this.askedAt = this.deps.now();
      } else {
        this.failure = { why: "refused", problems: hub ? hub.problems : [String((err as Error)?.message || err)],
          request: hub?.request ?? "" };
        this.askedAt = this.deps.now();
      }
      // The whole failure goes to the extension's log: the code alone ("invalid") could not be diagnosed.
      this.deps.log?.(`idle runs: ask failed: ${hub ? `${hub.code} ${hub.request} ${hub.problems.join("; ")}` : String(err)}`);
    } finally {
      // A newer ask (after a reset) owns the flag now; this one must not clear it.
      if (this.asking === generation) {
        this.asking = null;
      }
      this.deps.changed?.();
    }
  }

  /**
   * The helper is busy with another ask's check (another window's, or one this window gave up on). Not an
   * error and not offline. With an answer in hand, that check covers this round. With none, the next poll asks
   * again (the refusal costs the helper nothing) and the card keeps reading "starting".
   */
  private heardBusy(): void {
    const now = this.deps.now();
    this.busySince ??= now;
    if (this.answer) {
      this.askedAt = now;
    } else if (now - this.busySince < BUSY_LIMIT_MS) {
      // The helper did answer, so the wait for it starts over; past the limit it is allowed to run out.
      this.waitingSince = null;
    }
    this.deps.log?.("idle runs: the helper is already checking the projects");
  }
}
