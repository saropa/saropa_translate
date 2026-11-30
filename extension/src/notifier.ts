/*
 * Toasts and notifications (UX plan 4A.6 and choice C11; WS13 task 5, hub plan 6.9 alerts and 8.2
 * toast limits).
 *
 * Every notification goes through one NoticeGate: at most one is open at a time. The extension's own
 * checks and runs give only two: new broken text found while no Saropa screen is visible, and a run
 * ending while its screen is hidden. Routine results never notify. Both offer Open and "Do not show
 * again".
 *
 * The daemon's job events keep the plan 8.2 limits, all VS Code settings (plan 8.3):
 *   - batched: at most one toast per saropaTranslate.toast.batchMinutes (default 10); the first
 *     event after a quiet window shows at once, later ones are folded into one summary at the end;
 *   - rate-limited: at most saropaTranslate.toast.maxPerHour (default 3) toasts in any rolling hour;
 *     events over the cap wait for the next allowed summary (nothing depends on a toast, plan 8.4:
 *     every alert stays on the live page in the browser and every finding on Audit > Problems);
 *   - severity filter: saropaTranslate.toast.minSeverity (default hard) for findings and daemon alerts;
 *   - buttons: Show findings, Snooze 24 h, Pause automatic actions.
 * Job events (success, failure, progress at 25/50/75%) are WS13's routine call on the open 6.9 detail
 * "whether the toast limits apply to job alerts": they pass the severity filter when
 * saropaTranslate.toast.jobs is on, and they share the batching and the hourly cap.
 *
 * Everything here is pure with an injected clock, so the limits have unit tests.
 */
import { ProjectCheck } from "./checks/types";
import { RunState } from "./screens/protocol";
import { AlertRow, JobRow, StatusDoc, Translate } from "./types";

// ---- one notification at a time --------------------------------------------------

/** One notification: its text and the buttons it offers. */
export interface Notice {
  text: string;
  severity: Severity;
  actions: { label: string; run(): unknown }[];
}

/** Shows a notification and resolves with the clicked label, or undefined when it was closed. */
export type ShowNotice = (severity: Severity, text: string, labels: string[]) => PromiseLike<string | undefined>;

/**
 * At most one notification at a time (plan 4A.6, VS Code's notification guidelines). One that arrives
 * while another is open waits; only the newest waiting one is kept, so they never stack up.
 */
export class NoticeGate {
  private open = false;
  private waiting: Notice | null = null;

  constructor(private readonly show: ShowNotice) {}

  offer(notice: Notice): void {
    if (this.open) {
      this.waiting = notice;
      return;
    }
    this.open = true;
    const closed = (label?: string) => {
      this.open = false;
      // The clicked button runs before the waiting notice, so "Do not show again" applies to it.
      notice.actions.find((a) => a.label === label)?.run();
      const next = this.waiting;
      this.waiting = null;
      if (next) {
        this.offer(next);
      }
    };
    // A failed show must not block every later notification.
    void this.show(notice.severity, notice.text, notice.actions.map((a) => a.label)).then(closed, () => closed());
  }
}

// ---- new broken text ----------------------------------------------------------------

/** Broken texts per language of one project check; null when the check read no translations. */
export function brokenByLanguage(check: ProjectCheck | null | undefined): Record<string, { name: string; broken: number }> | null {
  // A failed or empty check has no counts to compare, so the earlier ones are kept.
  if (!check || check.state !== "ok" || !Array.isArray(check.languages)) {
    return null;
  }
  return Object.fromEntries(check.languages.map((l) => [l.locale, { name: l.name, broken: l.broken }]));
}

/**
 * The text for broken texts that were not there before, or null. The first check of a project says
 * nothing: its results are on the screen the user just opened, and nothing is "new" yet.
 */
export function newBrokenText(before: Record<string, { name: string; broken: number }> | null,
                              after: Record<string, { name: string; broken: number }> | null, t: Translate): string | null {
  if (!before || !after) {
    return null;
  }
  // Per language, so one language's fixes do not hide another's new damage.
  const grown = Object.entries(after).map(([locale, now]) => ({ name: now.name, more: now.broken - (before[locale]?.broken ?? 0) }))
    .filter((x) => x.more > 0);
  const count = grown.reduce((sum, x) => sum + x.more, 0);
  if (!count) {
    return null;
  }
  if (grown.length > 1) {
    return t("{count} new broken texts in {languages} languages.", { count, languages: grown.length });
  }
  return count === 1 ? t("1 new broken text in {language}.", { language: grown[0].name })
    : t("{count} new broken texts in {language}.", { count, language: grown[0].name });
}

// ---- a run ended ---------------------------------------------------------------------

/** Spots the moment a run ends: the same run seen running before and finished now. */
export class RunEnds {
  private readonly running = new Set<string>();

  /** True once per run, when it is done or failed. A stopped run was stopped by the user, who knows. */
  ended(run: RunState): boolean {
    if (run.phase === "running") {
      this.running.add(run.id);
      return false;
    }
    return this.running.delete(run.id) && run.phase !== "stopped";
  }
}

/** The run-ended notification: what ran, then how it ended. */
export function runEndedText(run: RunState, t: Translate): string {
  const summary = run.summary || (run.phase === "failed" ? t("The run did not finish.") : t("Finished."));
  return t("Saropa: {label}. {summary}", { label: run.label, summary });
}

// ---- daemon toasts --------------------------------------------------------------------

export type Severity = "hard" | "soft" | "info";
const RANK: Record<Severity, number> = { hard: 2, soft: 1, info: 0 };

/** One thing worth telling the user. */
export interface ToastEvent {
  source: "job" | "alert";
  severity: Severity;
  text: string;
}

/** One toast to show (extension.ts maps severity to error, warning or information). */
export interface Toast {
  severity: Severity;
  text: string;
  count: number;
}

export interface LimitOptions {
  batchMinutes: number;
  maxPerHour: number;
  minSeverity: Severity;
  jobs: boolean;
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
/** Progress milestones that give a job event (percent of total). */
export const MILESTONES = [25, 50, 75];

/** Applies the plan 8.2 limits to a stream of events. */
export class ToastLimiter {
  private pending: ToastEvent[] = [];
  private sent: number[] = [];
  private lastSent = -Infinity;
  private snoozedUntil = -Infinity;

  constructor(private options: LimitOptions, private readonly now: () => number, private readonly t: Translate) {}

  /** New settings take effect at once (the user changed them). */
  configure(options: LimitOptions): void {
    this.options = options;
  }

  /** Keep an event if it passes the filter; returns a toast when one may be shown now. */
  offer(event: ToastEvent): Toast | null {
    if (!this.passes(event)) {
      return null;
    }
    this.pending.push(event);
    return this.flush();
  }

  /** The summary toast when the batch window and the hourly cap allow one; otherwise null. */
  flush(): Toast | null {
    const now = this.now();
    // Nothing to say, or the user snoozed toasts.
    if (!this.pending.length || now < this.snoozedUntil) {
      return null;
    }
    this.sent = this.sent.filter((at) => now - at < HOUR);
    // Inside the batch window or over the hourly cap: keep the events for a later summary.
    if (now - this.lastSent < this.options.batchMinutes * MINUTE || this.sent.length >= this.options.maxPerHour) {
      return null;
    }
    const batch = this.pending;
    this.pending = [];
    this.sent.push(now);
    this.lastSent = now;
    return summarize(batch, this.t);
  }

  /** Show nothing until now + ms (the Snooze 24 h button); kept events wait for the end of the snooze. */
  snooze(ms: number): void {
    this.snoozedUntil = this.now() + ms;
  }

  /** Events waiting for a summary (tests and the status menu read it). */
  get waiting(): number {
    return this.pending.length;
  }

  /** The severity filter, with job events governed by their own switch. */
  private passes(event: ToastEvent): boolean {
    if (event.source === "job") {
      return this.options.jobs;
    }
    return RANK[event.severity] >= RANK[this.options.minSeverity];
  }
}

/** One toast for a batch: the most severe event's text, with a count when there are more. */
export function summarize(batch: readonly ToastEvent[], t: Translate): Toast {
  const sorted = batch.slice().sort((a, b) => RANK[b.severity] - RANK[a.severity]);
  const top = sorted[0];
  const text = batch.length === 1 ? top.text
    : t("{text} (and {count} more translation updates)", { text: top.text, count: batch.length - 1 });
  return { severity: top.severity, text, count: batch.length };
}

/** Percent of a job done, floored (never shows more than is done). */
function percent(job: JobRow): number {
  return job.total > 0 ? Math.floor((job.done * 100) / job.total) : 0;
}

/** The events between two status documents: job ends, progress milestones and new daemon alerts. */
export function statusEvents(before: StatusDoc | null, after: StatusDoc, t: Translate): ToastEvent[] {
  // The first document after start has no "before": nothing changed that the user has not seen.
  if (!before) {
    return [];
  }
  const out: ToastEvent[] = [];
  const old = new Map((before.jobs || []).map((j) => [j.job_id, j]));
  for (const job of after.jobs || []) {
    const prev = old.get(job.job_id);
    // A job first seen in this document has no transition yet.
    if (!prev) {
      continue;
    }
    const where = { project: job.project, locales: (job.locales || []).join(", ") };
    if (prev.state !== job.state && job.state === "done") {
      out.push({ source: "job", severity: "info", text: t("Translation finished: {project} ({locales}), {done} of {total}.",
        { ...where, done: job.done, total: job.total }) });
    } else if (prev.state !== job.state && job.state === "failed") {
      out.push({ source: "job", severity: "hard", text: t("Translation failed: {project} ({locales}). Open the report in the browser to see the job.", where) });
    } else if (job.state === "running") {
      const crossed = MILESTONES.filter((m) => percent(prev) < m && percent(job) >= m);
      // One event per poll at most, naming the highest milestone passed.
      if (crossed.length) {
        out.push({ source: "job", severity: "info", text: t("Translating {project} ({locales}): {pct}% done.",
          { ...where, pct: crossed[crossed.length - 1] }) });
      }
    }
  }
  const seen = new Set((before.alerts || []).map(alertId));
  for (const alert of after.alerts || []) {
    if (!seen.has(alertId(alert))) {
      out.push({ source: "alert", severity: alertSeverity(alert.severity), text: alert.text });
    }
  }
  return out;
}

/** An alert's identity across polls (the daemon keeps alerts in time order). */
function alertId(a: AlertRow): string {
  return `${a.time}|${a.code}|${a.text}`;
}

/** Daemon alert severities on the plan 8.2 scale. */
export function alertSeverity(severity: string): Severity {
  return severity === "error" ? "hard" : severity === "warning" ? "soft" : "info";
}
