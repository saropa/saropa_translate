/*
 * "Translate when the PC is idle" (UI reorganization plan 9.2, work item 17).
 *
 * When the owner turns the switch on (setting run.backgroundWhenIdle, off by default), this service:
 *   1. starts the background helper (`daemon serve`, services/helper.ts) when none answers, and starts it
 *      again when it dies, waiting longer after each start that did not last (RESTART_DELAYS_MS), so a helper
 *      that crashes is not respawned in a loop. The switch is the one place background work is turned on;
 *   2. asks the running helper to queue one idle job per opted-in project (`jobs.queue_idle`,
 *      daemon/idle_jobs.py). The helper decides the projects and locales and keeps each job waiting
 *      until the PC has been idle long enough (daemon/admission.py);
 *   3. says, as codes the Settings screen turns into plain lines, what stops idle runs,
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
 * A check of the projects can take longer than the request that asks for it. The helper's status says whether
 * one runs and how the last one ended (types.ts IdleCheck), so this service follows it there. Whether the helper
 * "does not answer" is decided by the status poll alone (helperMonitor.ts), never by a slow check.
 *
 * Assumed: every window runs the same extension build as the helper's tool. A helper without the `idle_check`
 * status still works, but a check that outlasts the request is only asked again after REQUEUE_MS.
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
 * How long a helper may take to give its first status before idle runs read failed. Long enough for a cold
 * Python start on a busy PC; without a limit a helper that is alive but never answers read "starting" forever,
 * with nothing to click. It does not limit the check of the projects, which may take any time.
 */
export const ANSWER_LIMIT_MS = 60 * 1000;

/**
 * The wait before the next automatic start, by how many starts in a row did not last: at once, then 30 seconds,
 * 2 minutes, and from then on every 10 minutes.
 */
export const RESTART_DELAYS_MS: readonly number[] = [0, 30 * 1000, 2 * 60 * 1000, 10 * 60 * 1000];

/** A helper that answered this long has lasted: the next death is restarted at once again. */
export const STABLE_MS = 5 * 60 * 1000;

/** The helper's refusal while another ask's check runs, word for word (daemon/hub_backend.py IDLE_BUSY). */
export const IDLE_BUSY = "The background helper is already checking the projects for idle runs. "
  + "Nothing to do: that check queues the jobs.";

/** The action that asks the helper for idle jobs (daemon/api.py ACTIONS). */
export const QUEUE_IDLE: Action = { kind: "jobs.queue_idle" };

/** Job states that are still to run or running (daemon/status.py: everything but done, failed, stopped). */
const OPEN_STATES = new Set(["queued", "running", "paused"]);

/** The action that ends one job (daemon/api.py ACTIONS); finished texts stay finished. */
export function cancelJob(jobId: string): Action {
  return { kind: "jobs.cancel", job_id: jobId };
}

/** Per-project reasons the helper gives (daemon/idle_jobs.py SKIP_REASONS). */
export type IdleSkipWhy = "not_included" | "changes_not_allowed" | "already_queued" | "unreadable" | "nothing_missing"
  | "read_only";

/** One project that got no new job, and why. */
export interface IdleSkip {
  project: string;
  why: string;
  /** For "unreadable": what stopped the read; "no_settings" has its own fix, "error" carries the reason. */
  cause?: string;
  /** For "unreadable": the first line of the helper's error. */
  reason?: string;
  /** For "unreadable": the file at fault, when the helper could name one. */
  file?: string;
  /** For "nothing_missing": texts a finished job set aside, so no new job was queued for them. */
  set_aside?: number;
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
  /** Why "refused": the helper's code for a standing reason ("agent_session"), or null. */
  refusal?: string | null;
  /** Why "refused": true when this window started the helper, so Restart can stop it. */
  owned?: boolean;
  /** Why "refused": the log file of the helper this window started; null for one started elsewhere. */
  log?: string | null;
  /** The folder the helper's logs are written to, offered when this window has no log file of its own. */
  logFolder?: string;
  /** True while a Try Again click is being acted on. */
  busy: boolean;
}

/** What the Settings tab may ask of idle runs (TabContext.idleRuns). */
export interface IdleRunsControl {
  view(): IdleRunsView;
  /** Try Again: start (or restart) the helper now, without waiting out the delay, and ask it for jobs again. */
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
  /** The folder the helper's logs are written to, offered when this window has no log file of its own. */
  logFolder?(): string;
  /** True when a helper is there but does not answer (helperMonitor.ts): starting a second one cannot help. */
  silent?(): boolean;
  /** True while polls go unanswered only because the helper is busy checking the projects (helperMonitor.ts). */
  busy?(): boolean;
  /** This service stopped the helper to start a fresh one. */
  stopped?(): void;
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
      const row: Record<string, unknown> = s && typeof s === "object" ? s as Record<string, unknown> : {};
      // A row without a name or a reason cannot be shown with a fix, so it is left out.
      if (typeof row.project !== "string" || typeof row.why !== "string") {
        return [];
      }
      const skip: IdleSkip = { project: row.project, why: row.why };
      // The details of a failed read, only as text: the card shows the reason and links the file.
      for (const key of ["cause", "reason", "file"] as const) {
        const value = row[key];
        if (typeof value === "string" && value) {
          skip[key] = value;
        }
      }
      // A count, unlike the details above; anything else is left out.
      if (typeof row.set_aside === "number" && row.set_aside > 0) {
        skip.set_aside = row.set_aside;
      }
      return [skip];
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
  /** Automatic starts since a helper last lasted STABLE_MS (or since the switch went on or Try Again). */
  private attempts = 0;
  /** When the last automatic start began (ms); null when none did, so the next one is due at once. */
  private lastStartAt: number | null = null;
  /** Since when (ms) a helper has been answering without a break; null while none answers. */
  private upSince: number | null = null;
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
  /**
   * A check whose answer is still to come (the request timed out, or another window's check was under way):
   * how many checks the helper had ended before it. Null when none is awaited.
   */
  private awaited: number | null = null;
  /** The helper process last heard (IdleCheck.instance); "" before one said. */
  private instance = "";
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
    // While the helper is busy checking and leaves a poll unanswered, its last status stands (helperMonitor.ts),
    // so Setup > Projects never warns about a helper the Settings card calls running.
    this.doc = doc ?? (this.deps.busy?.() ? this.doc : null);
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
    // The wait for a helper starts when none answers and ends when one does (heardUp).
    if (!this.doc) {
      this.waitingSince ??= this.deps.now();
    }
    // Time alone turns "starting" into failed, and a poll alone can clear it: neither has an event of its own.
    this.redrawIfChanged();
    // Only a helper this window started is stopped by the switch; one that lost the lock was never the helper.
    if (this.deps.helper.lostLock?.()) {
      this.startedHere = false;
    }
    if (!doc) {
      // Fix: one status poll that timed out (a busy helper) cleared askedAt, so the next poll asked again and
      // the 30-minute back-off was gone. A quiet helper is still there: everything known about it stays.
      if (this.deps.silent?.() === true) {
        return;
      }
      // Fix: a refusal outlived the helper that gave it, so the next helper was not asked for up to
      // REQUEUE_MS and the card kept the old error. No helper: the next one is asked at its first answer.
      // The helper that refused is gone (stopped elsewhere, as the card asks): a new one is due at once.
      if (this.failure) {
        this.attempts = 0;
        this.lastStartAt = null;
      }
      this.failure = null;
      this.askedAt = null;
      this.upSince = null;
      // The awaited check went with that helper.
      this.awaited = null;
      await this.startWhenDue();
      return;
    }
    this.heardUp();
    this.followCheck(doc);
    // While a check runs, its outcome is on the way: asking again would only be refused.
    if (doc.idle_check?.running) {
      return;
    }
    const due = this.askedAt === null || this.deps.now() - this.askedAt >= REQUEUE_MS;
    if (due && this.asking !== this.generation) {
      await this.ask();
    }
  }

  /** True while this window's own ask is on its way. */
  checkUnderWay(): boolean {
    return this.asking === this.generation;
  }

  /**
   * Follow the helper's account of its checks: notice a replacement helper, and take the outcome of a check
   * whose request this window gave up on, or that another window asked for.
   */
  private followCheck(doc: StatusDoc): void {
    const check = doc.idle_check;
    if (!check) {
      return;
    }
    // A helper replaced between two polls was never asked by this window.
    if (this.instance && check.instance !== this.instance) {
      this.askedAt = null;
      this.awaited = null;
      this.failure = null;
    }
    this.instance = check.instance;
    if (check.running) {
      // A check someone else asked for answers this window too, when it has no answer of its own.
      if (!this.answer) {
        this.awaited ??= check.finished;
      }
      return;
    }
    if (this.awaited === null || check.finished <= this.awaited) {
      return;
    }
    this.awaited = null;
    this.askedAt = this.deps.now();
    if (check.result) {
      this.answer = parseAnswer(check.result);
      this.failure = null;
      this.deps.log?.(`idle runs: check ended, ${this.answer.queued} job(s) queued, ${this.answer.skipped.length} project(s) skipped`);
    } else {
      this.failure = { why: "refused", problems: [] };
      this.deps.log?.("idle runs: the check ended without an answer; the helper log says why");
    }
    this.deps.changed?.();
  }

  /** A helper answers: an earlier failed start no longer matters, and one that lasts clears the delay. */
  private heardUp(): void {
    const now = this.deps.now();
    this.upSince ??= now;
    this.startWhy = "";
    // An answering helper also settles an earlier wait for one.
    this.waitingSince = null;
    if (now - this.upSince >= STABLE_MS) {
      this.attempts = 0;
      this.lastStartAt = null;
    }
  }

  /** True when the next automatic start may happen now. */
  private startDue(): boolean {
    if (this.lastStartAt === null) {
      return true;
    }
    // Past the end of the list the longest delay repeats.
    const delay = RESTART_DELAYS_MS[Math.min(this.attempts, RESTART_DELAYS_MS.length - 1)];
    return this.deps.now() - this.lastStartAt >= delay;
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

  /** Still waiting for a helper to answer: "starting", or failed once the wait passed its limit. */
  private waitingPhase(): { phase: "starting" | "blocked"; why: IdleBlock } {
    const late = this.waitingSince !== null && this.deps.now() - this.waitingSince >= ANSWER_LIMIT_MS;
    return late ? { phase: "blocked", why: "no_answer" } : { phase: "starting", why: "" };
  }

  view(): IdleRunsView {
    const on = this.deps.enabled();
    const base = { on, waiting: this.doc ? waitingIdleJobs(this.doc.jobs || []) : 0, skipped: this.answer?.skipped ?? [],
      problems: this.failure?.problems ?? [], busy: this.busy, logFolder: this.deps.logFolder?.() ?? "" };
    if (!on) {
      // Fix: a helper that refuses every job (started from an AI agent session) was invisible with the switch off,
      // so Settings said "running" and "Ready". The helper reports the standing refusal whatever the switch says;
      // pass it on so the helper card can show it with its fix.
      return { ...base, phase: "off", why: "", refusal: this.doc?.idle_check?.refused ?? null };
    }
    if (!this.doc) {
      // Another window's helper took the lock: it is on its way, so this one's exit is no failure.
      if (this.deps.helper.lostLock?.()) {
        return { ...base, ...this.waitingPhase() };
      }
      // The starter's own reason wins. A helper that ended right after it started did not start either.
      if (this.startWhy === "no_tool") {
        return { ...base, phase: "blocked", why: "no_tool" };
      }
      if (this.startWhy === "not_started" || this.startWhy === "exited") {
        return { ...base, phase: "blocked", why: "not_started" };
      }
      // A helper this window is bringing up, or is about to, is on its way.
      if (this.deps.helper.owned() || this.attempts === 0 || this.startDue()) {
        return { ...base, ...this.waitingPhase() };
      }
      // It died and the next automatic start waits out its delay.
      return { ...base, phase: "blocked", why: "helper_down" };
    }
    if (this.failure) {
      // A refusal carries what the card needs to name it: the request, the log, and whether Restart can work.
      const owned = this.deps.helper.owned();
      return { ...base, phase: "blocked", why: this.failure.why, request: this.failure.request ?? "", owned,
        refusal: this.doc.idle_check?.refused ?? null,
        log: owned ? this.deps.helper.logFile?.() ?? null : null };
    }
    if (!this.answer) {
      // Fix: a check slower than the request limit read "not answering", with a Try Again that killed the
      // healthy helper. The helper answers the status poll, so the check is simply still under way.
      return { ...base, phase: "starting", why: "" };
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
    // Try Again: a start now, whatever the delay, and a fresh ask at the next answer.
    this.busy = true;
    this.deps.changed?.();
    // An older helper, one that never answered, or one that refused the request, that this window started is
    // stopped first, so the new start runs a fresh one. One started elsewhere cannot be stopped from here;
    // the screen's sentence says so. Fix: a refusal only re-sent the same request to the same helper.
    const why = this.view().why;
    const stuck = why === "old_helper" || why === "no_answer" || why === "refused" || this.deps.silent?.() === true;
    // A helper that is checking the projects is healthy, whatever a late click says.
    const restart = stuck && this.deps.helper.owned() && !this.doc?.idle_check?.running;
    this.reset();
    try {
      if (restart) {
        await this.deps.helper.stop();
        this.doc = null;
        this.deps.stopped?.();
      }
      if (!this.doc) {
        await this.startWhenDue();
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
    this.attempts = 0;
    this.lastStartAt = null;
    this.upSince = null;
    this.startWhy = "";
    this.askedAt = null;
    this.answer = null;
    this.failure = null;
    // A fresh try gets the full wait again.
    this.waitingSince = null;
    this.awaited = null;
  }

  /**
   * Start the helper when none answers and the delay is over. Never a second one: not while this window's own
   * is alive, nor while another is there without answering. Two windows starting at once are settled by the
   * helper's own one-per-user lock: the loser ends at once and the next poll finds the winner.
   */
  private async startWhenDue(): Promise<void> {
    if (this.deps.helper.owned() || this.deps.silent?.() === true || !this.startDue()) {
      return;
    }
    this.attempts += 1;
    this.lastStartAt = this.deps.now();
    // This helper gets the full wait for its first answer.
    this.waitingSince = this.lastStartAt;
    const generation = this.generation;
    const pending = this.deps.helper.start();
    // Redrawn now, so the card says "starting" while the start is under way.
    this.deps.changed?.();
    const outcome = await pending;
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
    // A Try Again that began meanwhile made its own try (sharing this start); its answer is the one shown.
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
    // How many checks had ended before this one, to know its outcome if the request is given up.
    const before = this.doc?.idle_check?.finished ?? null;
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
      this.awaited = null;
      this.askedAt = this.deps.now();
      this.deps.log?.(`idle runs: ${this.answer.queued} job(s) queued, ${this.answer.skipped.length} project(s) skipped`);
    } catch (err) {
      const hub = err instanceof HubError ? err : null;
      // A failure of an ask from before the last reset says nothing about the state now.
      if (generation !== this.generation) {
        return;
      }
      if (hub?.code === "refused" && hub.problems.includes(IDLE_BUSY)) {
        this.heardBusy(before);
        return;
      }
      if (hub?.code === "offline" && hub.problems.includes(TIMEOUT_PROBLEM)) {
        // Fix (memory leak): a timeout read as "helper gone" and left askedAt unset, so every poll asked again
        // while the helper was still working on the earlier asks. The helper is there but slow: wait the full
        // REQUEUE_MS, and take the outcome from its status when the check ends (followCheck).
        this.askedAt = this.deps.now();
        this.awaited = before;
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
   * error and not offline. With an answer in hand, that check covers this round. With none, its outcome is
   * taken from the status (followCheck); a helper without that status is asked again at the next poll.
   */
  private heardBusy(before: number | null): void {
    if (this.answer) {
      this.askedAt = this.deps.now();
    } else {
      this.awaited = before;
    }
    this.deps.log?.("idle runs: the helper is already checking the projects");
  }
}
