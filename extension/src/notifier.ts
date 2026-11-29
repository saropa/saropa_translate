/*
 * Toasts and notifications (WS13 task 5, hub plan 6.9 alerts and 8.2 toast limits).
 *
 * Plan 8.2 limits, all VS Code settings (plan 8.3):
 *   - batched: at most one toast per saropaTranslate.toast.batchMinutes (default 10); the first
 *     event after a quiet window shows at once, later ones are folded into one summary at the end;
 *   - rate-limited: at most saropaTranslate.toast.maxPerHour (default 3) toasts in any rolling hour;
 *     events over the cap wait for the next allowed summary (nothing depends on a toast, plan 8.4:
 *     every alert stays on the Jobs page and every finding on the Findings page);
 *   - severity filter: saropaTranslate.toast.minSeverity (default hard) for findings and daemon alerts;
 *   - buttons: Show findings, Snooze 24 h, Pause automatic actions.
 * Job events (success, failure, progress at 25/50/75%) are WS13's routine call on the open 6.9 detail
 * "whether the toast limits apply to job alerts": they pass the severity filter when
 * saropaTranslate.toast.jobs is on, and they share the batching and the hourly cap.
 *
 * Everything here is pure with an injected clock, so the limits have unit tests.
 */
import { AlertRow, JobRow, StatusDoc, Translate } from "./types";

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
      out.push({ source: "job", severity: "hard", text: t("Translation failed: {project} ({locales}). See the Jobs page.", where) });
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
