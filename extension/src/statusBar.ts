/*
 * The one status bar item (UX plan 4A.7): shown only while something runs or needs attention, and
 * gone when all is well. barItem decides what it says from the checks, the runs and the daemon.
 *
 * statusModel is the daemon's part (WS13 task 1, hub plan 6.8): idle, waiting with the blocking
 * signal, translating n of m, paused, error, plus "not running" when no daemon answers.
 *
 * Both are pure (state in, text out) so each case has a unit test; the VS Code item is updated by
 * extension.ts.
 */
import { STATUS_ICONS, StatusLevel } from "./screens/status";
import { levelWord } from "./sidebarModel";
import { BarState, HubError, JobRow, StatusDoc, Translate } from "./types";

/** The text the status bar shows for one daemon reason code (from the hub catalog, WS11 REASONS). */
export type ReasonText = (code: string, params: Record<string, string | number>) => string;

/** What the daemon says, as a status bar line. */
export interface BarModel {
  state: BarState;
  text: string;
  tooltip: string;
  /** True for states that need the owner's attention. */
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
      text: `${ICONS.offline} ${t("Saropa: not running")}`,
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
      return { state: "waiting", text: `${ICONS.waiting} ${t("Saropa: waiting ({reason})", { reason: why })}`,
        tooltip: `${t("Waiting: {reason}", { reason: why })}\n${updated}`, alert: null };
    }
    case "translating": {
      const p = progress(doc);
      const where = daemon.current ? t("{project}, {locale}", { project: daemon.current.project, locale: daemon.current.locale }) : "";
      return { state: "translating",
        text: `${ICONS.translating} ${t("Saropa: translating {done} of {total}", { done: p.done, total: p.total })}`,
        tooltip: [t("Translating {done} of {total}", { done: p.done, total: p.total }), where,
          daemon.model ? t("Model: {model}", { model: daemon.model }) : "", updated].filter(Boolean).join("\n"),
        alert: null };
    }
    case "paused":
      return { state: "paused", text: `${ICONS.paused} ${t("Saropa: paused")}`,
        tooltip: `${t("Translation is paused. Resume it from the status menu.")}\n${updated}`, alert: null };
    case "error":
      return { state: "error", text: `${ICONS.error} ${t("Saropa: error")}`,
        tooltip: `${t("Error: {code}", { code: daemon.last_error || t("unknown") })}\n${updated}`, alert: "error" };
    case "idle":
      return { state: "idle", text: `${ICONS.idle} ${t("Saropa: idle")}`, tooltip: `${t("Nothing to translate right now.")}\n${updated}`,
        alert: null };
    default:
      // A state this build does not know is shown as an error, never as idle.
      return { state: "error", text: `${ICONS.error} ${t("Saropa: error")}`,
        tooltip: t("Unknown daemon state: {state}", { state: String(daemon.state) }), alert: "error" };
  }
}

/** What the status bar is worked out from. */
export interface BarInput {
  /** True when a folder is open. */
  folder: boolean;
  /** True when the tool's files are located. */
  toolFound: boolean;
  /** A screen's run under way, or null. */
  run: { label: string; done?: number; total?: number } | null;
  /** The daemon's model when a daemon answers, else null. */
  daemon: BarModel | null;
  /** True while any check runs. */
  checking: boolean;
  /** Why nothing can be checked (sidebarModel.prereqReason), or null. */
  blocked: string | null;
  /** True when the last project check failed. */
  failed: boolean;
  /** Broken texts of the project. */
  broken: number;
  /** Warnings, counted only when the option says they are problems (else 0). */
  warnings: number;
  /** When the project was last checked, already formatted, or "". */
  checked: string;
  number(value: number): string;
}

/** The item to show. */
export interface BarItem {
  text: string;
  tooltip: string;
  /** Theme color id of the status level. */
  color: string;
  level: StatusLevel;
  /** What a click does: open Overview, the daemon's job menu, or the tool folder picker. */
  click: "overview" | "statusMenu" | "locateTool";
}

/** The one status bar item, or null when there is nothing running and nothing to attend to. */
export function barItem(input: BarInput, t: Translate): BarItem | null {
  // The icon and color come from the shared status map; the tooltip says the word (style guide 5.4).
  const item = (level: StatusLevel, label: string, detail: string, click: BarItem["click"] = "overview"): BarItem => {
    return {
      level, click, color: STATUS_ICONS[level].color,
      text: `$(${STATUS_ICONS[level].icon}) ${label}`,
      tooltip: [levelWord(level, t), detail, input.checked ? t("Checked {time}", { time: input.checked }) : ""].filter(Boolean).join("\n"),
    };
  };
  // Something the user started comes first.
  if (input.run) {
    const { label, done, total } = input.run;
    const text = done !== undefined && total !== undefined
      ? t("Saropa: {label} {done} of {total}", { label, done: input.number(done), total: input.number(total) })
      : t("Saropa: {label}", { label });
    return item("checking", text, t("Click to open Overview."));
  }
  if (!input.toolFound) {
    return item("attention", t("Saropa: tool needed"),
      t("The Saropa Translate tool is not located yet. This is the tool's own folder, not your project."), "locateTool");
  }
  // A background helper at work or in trouble; idle and offline are not worth the space.
  const daemon = input.daemon;
  if (daemon && daemon.state !== "idle" && daemon.state !== "offline") {
    const level: StatusLevel = daemon.state === "error" ? "problem" : daemon.state === "translating" ? "checking" : "attention";
    return { level, click: "statusMenu", color: STATUS_ICONS[level].color, text: daemon.text, tooltip: daemon.tooltip };
  }
  if (input.checking) {
    return item("checking", t("Saropa: checking"), t("Click to open Overview."));
  }
  // Without a folder there is no project to report on.
  if (!input.folder) {
    return null;
  }
  if (input.blocked) {
    return item("attention", t("Saropa: setup needed"), input.blocked);
  }
  if (input.failed) {
    return item("problem", t("Saropa: check failed"), t("Click to open Overview."));
  }
  if (input.broken > 0 && input.warnings === 0) {
    return item("problem", t("Saropa: {count} broken", { count: input.number(input.broken) }), t("Click to open Overview."));
  }
  // With warnings counted, the number is "problems"; only broken text turns it red.
  if (input.broken + input.warnings > 0) {
    return item(input.broken > 0 ? "problem" : "attention",
      t("Saropa: {count} problems", { count: input.number(input.broken + input.warnings) }), t("Click to open Overview."));
  }
  // All clean: the item disappears (plan 4A.7).
  return null;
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
