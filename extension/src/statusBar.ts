/*
 * Status bar states (WS13 task 1, hub plan 6.8): idle, waiting with the blocking signal,
 * translating n of m, paused, error, plus "not running" when no daemon answers.
 *
 * statusModel is pure (status document in, text out) so each state has a unit test; the VS Code
 * item is updated by extension.ts. Every click on the item opens the status menu, which always
 * shows something (UI rule: every click gives a visible outcome).
 */
import { BarState, HubError, JobRow, StatusDoc, Translate } from "./types";

/** The text the status bar shows for one daemon reason code (from the hub catalog, WS11 REASONS). */
export type ReasonText = (code: string, params: Record<string, string | number>) => string;

/** What the status bar item shows. */
export interface BarModel {
  state: BarState;
  text: string;
  tooltip: string;
  /** True for states that need the owner's attention (the item gets the error or warning color). */
  alert: "error" | "warning" | null;
}

/** Codicons per state; the icon is decoration only, the words carry the meaning. */
const ICONS: Record<BarState, string> = {
  idle: "$(check)",
  waiting: "$(watch)",
  translating: "$(sync~spin)",
  paused: "$(debug-pause)",
  error: "$(error)",
  offline: "$(circle-slash)",
};

/** Done and total of the job the daemon is working on, or the sum of running jobs when none is named. */
export function progress(doc: StatusDoc): { done: number; total: number } {
  const jobs: JobRow[] = Array.isArray(doc.jobs) ? doc.jobs : [];
  const current = doc.daemon.current;
  const job = current ? jobs.find((j) => j.job_id === current.job_id) : undefined;
  // The named job is the one "translating n of m" is about.
  if (job) {
    return { done: job.done, total: job.total };
  }
  const running = jobs.filter((j) => j.state === "running");
  return running.reduce((acc, j) => ({ done: acc.done + j.done, total: acc.total + j.total }), { done: 0, total: 0 });
}

/** The status bar model for a status document, or for the error that stopped reading one. */
export function statusModel(doc: StatusDoc | null, failure: HubError | null, t: Translate, reason: ReasonText): BarModel {
  // No document: the daemon is not running, or it refused the token.
  if (!doc) {
    const tokenRefused = failure?.code === "token";
    return {
      state: "offline",
      text: `${ICONS.offline} ${t("Translate: not running")}`,
      tooltip: tokenRefused ? t("The daemon refused this session. Restart the daemon, then refresh.")
        : t("The translation daemon is not running. Reports show the latest audit, read only."),
      alert: tokenRefused ? "warning" : null,
    };
  }
  const daemon = doc.daemon;
  const updated = t("Updated {at}", { at: doc.generated_at });
  switch (daemon.state) {
    case "waiting": {
      // Plan 6.8: waiting always names the blocking signal; an unnamed one still says "waiting".
      const why = daemon.reason ? reason(daemon.reason, daemon.reason_params || {}) : t("unknown reason");
      return { state: "waiting", text: `${ICONS.waiting} ${t("Translate: waiting ({reason})", { reason: why })}`,
        tooltip: `${t("Waiting: {reason}", { reason: why })}\n${updated}`, alert: null };
    }
    case "translating": {
      const p = progress(doc);
      const where = daemon.current ? t("{project}, {locale}", { project: daemon.current.project, locale: daemon.current.locale }) : "";
      return { state: "translating",
        text: `${ICONS.translating} ${t("Translate: {done} of {total}", { done: p.done, total: p.total })}`,
        tooltip: [t("Translating {done} of {total}", { done: p.done, total: p.total }), where,
          daemon.model ? t("Model: {model}", { model: daemon.model }) : "", updated].filter(Boolean).join("\n"),
        alert: null };
    }
    case "paused":
      return { state: "paused", text: `${ICONS.paused} ${t("Translate: paused")}`,
        tooltip: `${t("Translation is paused. Resume it from the status menu.")}\n${updated}`, alert: null };
    case "error":
      return { state: "error", text: `${ICONS.error} ${t("Translate: error")}`,
        tooltip: `${t("Error: {code}", { code: daemon.last_error || t("unknown") })}\n${updated}`, alert: "error" };
    case "idle":
      return { state: "idle", text: `${ICONS.idle} ${t("Translate: idle")}`, tooltip: `${t("Nothing to translate right now.")}\n${updated}`,
        alert: null };
    default:
      // A state this build does not know is shown as an error, never as idle.
      return { state: "error", text: `${ICONS.error} ${t("Translate: error")}`,
        tooltip: t("Unknown daemon state: {state}", { state: String(daemon.state) }), alert: "error" };
  }
}

/** Fill {name} placeholders; unknown names stay visible (the same rule as dashboard/js/i18n.js). */
export function fill(template: string, params: Record<string, string | number>): string {
  return template.replace(/\{([a-z_][a-z0-9_]*)\}/g, (match, name: string) =>
    Object.prototype.hasOwnProperty.call(params, name) ? String(params[name]) : match);
}

/**
 * A ReasonText over the hub's daemon catalog (scripts/.shared/hub/l10n/locales/<tag>/daemon.json),
 * so the reason words are written once, in the hub, for the CLI, the pages and the status bar.
 */
export function catalogReasons(catalogs: Record<string, string>[]): ReasonText {
  return (code, params) => {
    const key = "daemon.reason." + code;
    // The first catalog that has the key wins (the UI locale first, English last).
    for (const catalog of catalogs) {
      if (typeof catalog[key] === "string") {
        return fill(catalog[key], params);
      }
    }
    return code;
  };
}
