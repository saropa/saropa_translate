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
import { FINAL_JOB_STATES, jobName, stuckJob } from "./services/cancelStuck";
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
  /** True for a wait that ends by itself: plain information on the bar, never a warning (style guide 7.11). */
  quiet?: boolean;
  /** The one short line that heads the status menu, when the bar text alone would not say what to do. */
  heading?: string;
}

/** The promise made only for a wait that ends by itself. */
function startsLine(t: Translate): string {
  return t("The job starts by itself when this clears.");
}

/**
 * The line that restarts the helper. It holds for a helper started anywhere: with idle translation off, the
 * Background Helper card offers Stop Background Helper for it. Kept short: it can be the status menu's one-line heading.
 */
function restartLine(t: Translate): string {
  // No Start button exists: idle translation, or the next job action, starts a new one once this one is gone.
  // Fix: the line said "In Settings", but the idle switch and Stop Background Helper moved to This PC > Background Helper.
  return t("On Background Helper, turn off idle runs, then press Stop.");
}

/** A wait's next-step lines, the one line that heads the status menu, and whether it is only information. */
interface WaitAdvice {
  lines: string[];
  heading: string;
  quiet: boolean;
}

/**
 * Words what the helper says ends the wait (daemon.wait, judged in daemon/waits.py). Nothing is inferred
 * from the reason code or its parameters: only the helper holds the readings behind them. No line says
 * "click", and a heading stays short, since the status menu shows it on one line.
 */
function waitAdvice(doc: StatusDoc, t: Translate, reason: ReasonText): WaitAdvice {
  const wait = doc.daemon.wait;
  // A helper from before daemon.wait, still running: nothing is promised, and a restart loads the new one.
  if (!wait) {
    return { lines: [t("This helper is older and does not say what ends the wait."), restartLine(t)],
      heading: restartLine(t), quiet: false };
  }
  // The rule that needs someone can be a later one than the rule the wait is named after.
  const also = wait.reason && wait.reason !== doc.daemon.reason
    ? [t("Also blocking: {reason}", { reason: reason(wait.reason, {}) })] : [];
  // Named wherever the advice may be to cancel, so the wrong job is not canceled.
  const job = (Array.isArray(doc.jobs) ? doc.jobs : []).find((j) => j.job_id === wait.job_id);
  const named = job ? [t("Waiting job: {job}", { job: jobName(job) })] : [];
  /**
   * A job that cannot start: what is wrong (it heads the menu, so it does not repeat the entry under it),
   * then where to cancel it. The menu's first entry exists only when stuckJob finds the job; without it
   * the line points at Cancel a job.
   */
  const stuck = (problem: string, repairable = false): WaitAdvice => {
    // Where a repair exists, canceling is worded as the other way, not as the next step.
    const cancel = !stuckJob(doc) ? t("Use Cancel a job in the status menu.")
      : repairable ? t("Or use Cancel This Job in the status menu.") : t("Use Cancel This Job in the status menu.");
    return { heading: problem, quiet: false, lines: [...also, ...named, problem, cancel] };
  };
  /** A warning: what is wrong (context), then the one thing to do, which also heads the menu. */
  const act = (action: string, context: string[] = []): WaitAdvice =>
    ({ lines: [...also, ...context, action], heading: action, quiet: false });
  const starts = startsLine(t);
  const words = (code: string | null) => (code ? reason(code, doc.daemon.reason_params || {}) : t("unknown reason"));
  // The menu shows only its heading, so a quiet one says what is waited for; the promise comes first,
  // since a long reason is what may be cut off.
  const quietHeading = t("Starts by itself. Waiting: {reason}", { reason: words(doc.daemon.reason) });
  // For repairs that may not work: the way out that always does.
  const giveUp = t("If that does not help, use Cancel a job in the status menu.");
  switch (wait.ends) {
    case "self":
      return { lines: [...also, starts], heading: quietHeading, quiet: true };
    case "self_or_run_now":
      return { lines: [...also, starts, t("To skip this wait, use Run a job now in the status menu.")],
        heading: quietHeading, quiet: true };
    case "cancel_job":
      return stuck(t("This job cannot start."));
    case "agent_access":
      return stuck(t("This job needs agent access. Restore it on [This PC > PC Settings](tab:settings)."), true);
    case "set_up_engine": {
      const setUp = t("Set up an engine on [This PC > Engine](tab:engines), then restart the helper.");
      return { lines: [...also, setUp, restartLine(t)], heading: setUp, quiet: false };
    }
    case "fix_reading":
      // The failing check is named: a restart cannot help a reading the PC does not offer at all.
      return { lines: [t("A reading keeps failing for this check: {reason}", { reason: reason(wait.reason, {}) }),
        ...named, restartLine(t), giveUp], heading: restartLine(t), quiet: false };
    case "memory_never":
      return stuck(t("This PC lacks the memory this job needs."));
    case "memory_long": {
      const close = t("Memory short for over an hour. Close other apps.");
      return { lines: [...also, ...named, close, giveUp], heading: close, quiet: false };
    }
    case "git_lock":
      // The job is named: it says which project's lock file is meant.
      return act(t("Git lock left over. If git is not running, delete .git/index.lock."), named);
    default:
      // A newer helper than this extension.
      return act(t("Unknown wait. Update Saropa Translate, or use Cancel a job."), named);
  }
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
      tooltip: tokenRefused ? t("The background helper refused this window. Press Stop Background Helper in [This PC > Background Helper](tab:helper).")
        : t("The background helper is not running, so reports are read only. To start it, turn on Translate when the PC is idle in [This PC > Background Helper](tab:helper)."),
      alert: tokenRefused ? "warning" : null,
    };
  }
  const daemon = doc.daemon;
  const updated = t("Updated {at}", { at: doc.generated_at });
  // Job rows are live, the daemon block is from the helper's last poll: right after a cancel it can still
  // name the ended job. That wait is over, so nothing is warned about.
  const waited = daemon.state === "waiting" && daemon.wait
    ? (Array.isArray(doc.jobs) ? doc.jobs : []).find((j) => j.job_id === daemon.wait!.job_id) : undefined;
  const over = !!waited && FINAL_JOB_STATES.has(waited.state);
  // Fix: with other jobs still queued, "Nothing to translate" was false until the helper's next poll.
  if (over && (doc.jobs || []).some((j) => j.state === "queued")) {
    return { state: "waiting", text: `${ICONS.waiting} ${t("Saropa: waiting for the next check")}`,
      tooltip: `${t("The helper looks at the queue again at its next check.")}\n${updated}`, alert: null,
      quiet: true, heading: t("The helper looks at the queue again at its next check.") };
  }
  switch (over ? "idle" : daemon.state) {
    case "waiting": {
      // Plan 6.8: waiting always names the blocking signal; an unnamed one still says "waiting".
      const why = daemon.reason ? reason(daemon.reason, daemon.reason_params || {}) : t("unknown reason");
      const advice = waitAdvice(doc, t, reason);
      return { state: "waiting", text: `${ICONS.waiting} ${t("Saropa: waiting ({reason})", { reason: why })}`,
        tooltip: [t("Waiting: {reason}", { reason: why }), updated, ...advice.lines].join("\n"), alert: null,
        quiet: advice.quiet, heading: advice.heading };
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
        // Plain words, then the helper's own reason when it gave one, then the fix: a bare "Error: engine_down"
        // said neither what failed nor what to do (style guide 7.15).
        tooltip: [t("The background helper stopped on an error."),
          daemon.last_error ? t("Reason: {detail}", { detail: daemon.last_error.replace(/_/g, " ") }) : "",
          updated, restartLine(t)].filter(Boolean).join("\n"),
        alert: "error", heading: restartLine(t) };
    case "idle":
      return { state: "idle", text: `${ICONS.idle} ${t("Saropa: idle")}`, tooltip: `${t("Nothing to translate right now.")}\n${updated}`,
        alert: null };
    default:
      // A state this build does not know is shown as an error, never as idle.
      return { state: "error", text: `${ICONS.error} ${t("Saropa: error")}`,
        // The state's own name is the helper's code, not words for a person (style guide 7.15).
        tooltip: [t("The background helper reported a state this version does not know."), restartLine(t)].join("\n"),
        alert: "error", heading: restartLine(t) };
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
  /**
   * A translation run paused and waiting for Resume (a screen's paused bar, also after an editor restart),
   * or null. tab is the screen tab whose paused bar holds Resume. Fix: the bar showed nothing for a paused
   * run, so once its screen was closed a run waiting for Resume was invisible.
   */
  paused?: { tab: string; done: number; total: number } | null;
  /** The daemon's model when a daemon answers, else null. */
  daemon: BarModel | null;
  /** True while any check runs. */
  checking: boolean;
  /** The activity line of what runs now (activity.ts, the header's line too), or null. */
  activity?: string | null;
  /** True while a Saropa screen is on view: its header says the activity, so the bar stays an icon. */
  screenOpen?: boolean;
  /** What clears the failed project check, as one sentence, or "". */
  failedHelp?: string;
  /** A failed check other than the project check: its name, the tab that shows it and what clears it. */
  failure?: { name: string; tab: string; help: string } | null;
  /** Why nothing can be checked (sidebarModel.prereqReason), or null. */
  blocked: string | null;
  /** True when the last project check failed. */
  failed: boolean;
  /** Broken texts of the project. */
  broken: number;
  /** Warnings, counted only when the option says they are problems (else 0). */
  warnings: number;
  /** The one count ("85% done, 132,383 left"); absent when the last check gave none. */
  coverage?: string;
  /** When the project was last checked, already formatted, or "". */
  checked: string;
  /** Problems now minus problems at the check before, or null when there is nothing to compare. */
  change?: number | null;
  /** Problem counts of the recent checks, oldest first, for the tooltip's chart. */
  history?: number[];
  number(value: number): string;
}

/**
 * Foreground of the icon. Warning and error use the status bar's own paired foreground (set with the
 * background below) so contrast is guaranteed by the theme; the shared level colors (editorError etc.)
 * are tuned for editor backgrounds, not the status bar.
 */
function barColor(level: StatusLevel): string {
  return level === "problem" ? "statusBarItem.errorForeground" : level === "attention" ? "statusBarItem.warningForeground" : "statusBar.foreground";
}

/** Background that carries the color change; null leaves the bar's normal background. */
function barBackground(level: StatusLevel): string | null {
  return level === "problem" ? "statusBarItem.errorBackground" : level === "attention" ? "statusBarItem.warningBackground" : null;
}

/** The tooltip's trend line, or "" when there is no earlier check of this project. */
function trendLine(input: BarInput, t: Translate): string {
  const change = input.change;
  if (change === undefined || change === null) {
    return "";
  }
  if (change === 0) {
    return t("Same as at the check before");
  }
  return change > 0 ? t("{count} more than at the check before", { count: input.number(change) })
    : t("{count} fewer than at the check before", { count: input.number(-change) });
}

/** How many checks the chart covers; more would make the tooltip line wrap. */
const HISTORY = 8;
/**
 * Bar heights, lowest first. The full block is left out: side by side it fills the line as one solid box.
 * The half block is left out too: it comes from another fallback font, drawn narrower and lower.
 */
const BARS = "▁▂▃▅▆▇";
/** A thin space between bars, so neighbors of equal height are still seen as separate bars. */
const BAR_GAP = "\u2009";
/** The chart's height stands for at least this share of the highest count, so a tiny change stays a small step. */
const RANGE_FLOOR = 0.1;

/** A problem count: a whole number of 0 or more. NaN, Infinity, fractions, negatives and non-numbers are not. */
function isCount(value: unknown): value is number {
  return Number.isInteger(value) && (value as number) >= 0;
}

/**
 * One bar per count, or "" when there is no shape to show (fewer than two counts, or all equal) or when
 * any value is not a count: a chart of damaged data would state something false.
 *
 * Limits of the drawing: it is relative to the series' own highest and lowest count, so it shows shape,
 * not size ([100, 90] and [100, 0] look alike); with six heights, close lower counts share a bar. The
 * trend line above it gives the number. Display assumes the tooltip font (or its fallback) has the
 * block elements at one width; no test can see that.
 * Fix: scaling from zero drew equal counts, and counts within about 7% of the highest, as a row of full
 * blocks that read as a solid white rectangle. The highest count is now the tallest bar and the others
 * are drawn by their distance below it, measured against the series' own range (with the floor above).
 */
export function sparkline(counts: number[]): string {
  // Counts come back from workspace state, which an older or damaged entry can fill with anything.
  if (!counts.every(isCount)) {
    return "";
  }
  const top = Math.max(...counts);
  const low = Math.min(...counts);
  // Written as "not greater" so an empty list (top is -Infinity, low is Infinity) is caught too.
  if (!(top > low)) {
    return "";
  }
  // Unequal counts are never negative, so top is above zero and the range cannot be zero.
  const range = Math.max(top - low, top * RANGE_FLOOR);
  const tallest = BARS.length - 1;
  return counts.map((c) => {
    // Any count under the highest drops at least one step, so it is never drawn level with the highest.
    // Two lower counts close to each other can still share a bar; the trend line gives the number.
    const drop = c === top ? 0 : Math.max(1, Math.round(((top - c) / range) * tallest));
    return BARS[tallest - drop];
  }).join(BAR_GAP);
}

/** The tooltip's chart line, or "" when the recent counts have no shape (the trend line says "Same as"). */
function chartLine(input: BarInput, t: Translate): string {
  const chart = sparkline(input.history || []);
  // A label with no bars after it would say nothing, so the whole line is left out.
  return chart ? t("Recent checks: {chart}", { chart }) : "";
}

/** What is remembered of a project's latest check. */
interface TrendEntry {
  at: string;
  count: number;
  change: number | null;
  /** Whether warnings were counted; counts made under different rules are never compared. */
  warnings: boolean;
  /** Recent counts, oldest first, latest last. */
  history: number[];
}

/** Where the entries are kept: the shape of VS Code's Memento, without importing vscode. */
export interface TrendStore {
  get(key: string): unknown;
  update(key: string, value: unknown): unknown;
}

/**
 * Remembers the problem count of the check before, per project folder, for the trend line. The bar is
 * repainted many times per check, so the count only shifts when the check time or the counting rule
 * changes. Kept in the given store, so it survives a window reload.
 */
export class Trend {
  constructor(private readonly store: TrendStore) {}

  private static key(folder: string): string {
    return "trend:" + folder;
  }

  /** The recent counts of a project, oldest first; empty when none are stored. */
  history(folder: string | null): number[] {
    return folder ? Trend.kept(this.store.get(Trend.key(folder)) as TrendEntry | undefined) : [];
  }

  /** The usable counts of a stored entry. A damaged value is dropped, so it cannot spoil later charts. */
  private static kept(entry: TrendEntry | undefined): number[] {
    return Array.isArray(entry?.history) ? entry!.history.filter(isCount) : [];
  }

  /** The change for this project's latest check; null for its first one or when nothing was checked. */
  observe(folder: string | null, at: string | undefined, count: number | null, warnings: boolean): number | null {
    // A failed or empty check has no count; comparing with it would read as everything fixed.
    // A value that is not a count (NaN, negative) is treated the same: storing it would spoil the next change.
    if (!folder || !at || !isCount(count)) {
      return null;
    }
    const key = Trend.key(folder);
    const last = this.store.get(key) as TrendEntry | undefined;
    const sameRule = last?.warnings === warnings;
    if (last && sameRule && last.at === at) {
      // Checked like the counts: a damaged value would print as "NaN fewer".
      return Number.isInteger(last.change) ? last.change : null;
    }
    // Toggling the warnings option restarts the comparison: the jump would be the rule, not the work.
    const change = last && sameRule && isCount(last.count) ? count - last.count : null;
    // An entry saved before the chart existed has no history; a rule change starts a new one.
    const history = [...(sameRule ? Trend.kept(last) : []), count].slice(-HISTORY);
    this.store.update(key, { at, count, change, warnings, history } satisfies TrendEntry);
    return change;
  }
}

/**
 * When a running run is expected to end, in epoch milliseconds, from the run service's measured speed only (the
 * same sum as the run bar's runPace in dashboard/js/screens/kit.js), or null: not running, nothing measured yet,
 * or no total. Null is never replaced by a guess, so the bar shows no end until the run bar does.
 */
export function runEndMs(run: { phase: string; done?: number; total?: number;
  speed?: { texts: number; words: number; ms: number } } | null, nowMs: number): number | null {
  const speed = run && run.phase === "running" ? run.speed : null;
  // Without finished texts over measured time there is no rate to project from.
  if (!speed || !(speed.texts > 0) || !(speed.ms > 0)) {
    return null;
  }
  // An unknown total has no "left" to finish.
  if (!(typeof run!.total === "number" && run!.total > 0)) {
    return null;
  }
  const left = Math.max(0, run!.total - (run!.done || 0));
  return nowMs + left * (speed.ms / speed.texts);
}

/**
 * An expected end as the bar says it: the 12-hour clock ("9:40 PM"), with the short weekday in front when the end
 * is not today ("Fri 2:10 AM"). Why not the tooltips' clockTime: it turns another day into a date alone, and a
 * long run's end needs its hour.
 */
export function endTime(endMs: number, lang: string, nowMs: number = Date.now()): string {
  const at = new Date(endMs);
  const clock = at.toLocaleTimeString(lang, { hour: "numeric", minute: "2-digit", hour12: true });
  // Today needs no day; any other day names it so the hour is not read as today's.
  return at.toDateString() === new Date(nowMs).toDateString()
    ? clock : `${at.toLocaleDateString(lang, { weekday: "short" })} ${clock}`;
}

/** The item to show. */
export interface BarItem {
  text: string;
  tooltip: string;
  /** Theme color id of the status level. */
  color: string;
  /** Status bar background theme color id, or null for the default. Only the warning and error ids are allowed by VS Code. */
  background: string | null;
  level: StatusLevel;
  /** The status menu's heading when this item's first tooltip line would not do (helper items). */
  heading?: string;
  /**
   * What a click does: open the Translate home ("home"; W9: it holds Overview's language table, so it took over
   * Overview's clicks), the paused run's screen (Resume), the daemon's job menu, the tool folder picker, the failed
   * check, What Is Running (while a check is at work), or the tab of the run under way ("run").
   */
  click: "home" | "paused" | "statusMenu" | "locateTool" | "failure" | "running" | "run";
}

/** The one status bar item, or null when there is nothing running and nothing to attend to. */
export function barItem(input: BarInput, t: Translate): BarItem | null {
  // The icon and color come from the shared status map; the tooltip says the word (style guide 5.4).
  // The bar shows only the icon: words on a colored status bar had poor contrast. The label moves to
  // the tooltip's first line so no information is lost.
  const item = (level: StatusLevel, label: string, detail: string, click: BarItem["click"] = "home"): BarItem => {
    return {
      level, click, color: barColor(level), background: barBackground(level),
      text: `$(${STATUS_ICONS[level].icon})`,
      tooltip: [label, levelWord(level, t), detail, trendLine(input, t), chartLine(input, t),
        input.checked ? t("Checked {time}", { time: input.checked }) : ""].filter(Boolean).join("\n"),
    };
  };
  // Fix (review): the paused run used to return before the helper's error, a failed check, setup needed and
  // the problem counts, so a paused run hid a red state. Now every one of those wins the icon, color and
  // click, and the paused run rides along: its pause icon sits after the urgent item's own icon (visible
  // without hover) and its tooltip lines say how to resume it. Each status keeps exactly one signal: the
  // urgent state its colored icon, the paused run its plain pause icon. Without the tool Resume cannot run,
  // so "tool needed" below shows alone (its fix, Locate Tool, comes first).
  const pausedLine = input.toolFound ? pausedTooltip(input, t) : "";
  /** An item that outranks the paused run, with the paused run's icon and lines added. */
  const withPaused = (shown: BarItem): BarItem => (pausedLine
    ? { ...shown, text: `${shown.text} ${PAUSED_ICON}`, tooltip: `${shown.tooltip}\n${pausedLine}` } : shown);
  // A background helper at work or in trouble; idle and offline are not worth the space.
  const daemon = input.daemon && input.daemon.state !== "idle" && input.daemon.state !== "offline" ? input.daemon : null;
  /**
   * An item that outranks a quiet wait, with the wait named under it: a long run or long-lived problem
   * counts would otherwise hide a queued job completely. Its icon, colors and click stay its own.
   */
  const withWait = (shown: BarItem): BarItem => (daemon?.quiet
    ? { ...shown, tooltip: `${shown.tooltip}\n${helperWords(daemon)}\n${startsLine(t)}` } : shown);
  /**
   * A working item with the activity line: it heads the tooltip, and with no screen on view it stands on
   * the bar itself (plan 5.6). The bar keeps its normal colors while working, so the words stay readable.
   */
  const withActivity = (shown: BarItem): BarItem => (input.activity
    // Icon only: the activity words go to the tooltip's first line, never onto the bar.
    ? { ...shown, tooltip: `${input.activity}\n${shown.tooltip}` } : shown);
  // Something the user started comes first; a run on another screen does not hide a paused one either.
  if (input.run) {
    // Activity plan section 6, surface 1: the bar no longer repeats the run's counts, pace and end; it is one plain
    // link to Activity, where the run's progress and controls are. The spinner says that something runs.
    const shown = item("checking", t("Saropa: {label}", { label: input.run.label }), t("Click to open Activity."), "run");
    // Icon only: the word "Activity" no longer rides on the bar; the tooltip already says "Click to open Activity."
    return withWait(withPaused(shown));
  }
  if (!input.toolFound) {
    // Fix (style guide 7.11): the warning named no way out; the second line says what the click does.
    return item("attention", t("Saropa: tool needed"),
      [t("The Saropa Translate tool is not located yet. This is the tool's own folder, not your project."),
        t("Click to set the translation tool location.")].join("\n"), "locateTool");
  }
  if (daemon && !daemon.quiet) {
    return withPaused(helperItem(daemon, t));
  }
  // With nothing paused the order is as before: a running check shows over the last check's counts.
  if (input.checking && !input.paused) {
    // Fix (owner report 2026-12-04): a check at work gave no way to see what ran, for which project, or
    // whether a model was involved. The click opens What Is Running, which lists all of it.
    return withWait(withActivity(item("checking", t("Saropa: checking"), t("Click to see what is running."), "running")));
  }
  // Setup needed, a failed check and problem counts: worked out once, so the paused run can rank below them.
  const project = input.folder ? projectItem(input, t, item) : null;
  if (project) {
    return withWait(withPaused(project));
  }
  // A spinner ends in a result or a failure: a check other than the project's that failed says so here,
  // with what to do. Not while a check runs, so the line does not flip back and forth.
  if (input.folder && input.failure && !input.checking) {
    return withWait(withPaused(item("problem", t("Saropa: check failed: {name}", { name: input.failure.name }),
      [input.failure.help, t("Click to open the failed check.")].filter(Boolean).join("\n"), "failure")));
  }
  // Nothing more urgent: the paused run gets the item itself. It ranks above "checking" so the bar does not
  // flip between the two every time a check runs. Paused is the owner's own choice, not a fault, so the bar
  // keeps its normal colors (no warning without its fix); a click opens the screen that holds Resume.
  if (input.paused) {
    return withWait({ level: "ok", click: "paused", color: "statusBar.foreground", background: null, text: PAUSED_ICON,
      tooltip: [pausedHead(t), t("Click to open Activity, then press Resume.")].join("\n") });
  }
  // A wait that ends by itself is only information (7.11), so it ranks below every project warning and
  // the paused run, and keeps the bar's normal colors. A click still opens the job controls.
  if (daemon) {
    return helperItem(daemon, t);
  }
  // All clean, or no folder to report on: the item disappears (plan 4A.7).
  return null;
}

/**
 * The background helper's item. Icon only, like every other state; the helper's words and next step go
 * to the tooltip. The leading $(icon) is matched, not split on a space: a line without one would
 * otherwise put its first word on the bar.
 */
function helperItem(daemon: BarModel, t?: Translate): BarItem {
  // Activity plan surface 1: a helper translating is a plain link to Activity, which shows its progress; the bar
  // keeps no count of its own.
  if (daemon.state === "translating" && t) {
    return { level: "checking", click: "run", color: barColor("checking"), background: barBackground("checking"), heading: daemon.heading,
      // Icon only; the tooltip below names the activity and the click.
      text: leadIcon(daemon) || `$(${STATUS_ICONS.checking.icon})`,
      tooltip: [t("Saropa: translating in the background"), t("Click to open Activity.")].join("\n") };
  }
  // A quiet wait is "ok": no warning color or background, since nothing is asked of the user.
  const level: StatusLevel = daemon.state === "error" ? "problem" : daemon.state === "translating" ? "checking"
    : daemon.quiet ? "ok" : "attention";
  return { level, click: "statusMenu", color: barColor(level), background: barBackground(level),
    heading: daemon.heading, text: leadIcon(daemon) || `$(${STATUS_ICONS[level].icon})`, tooltip: `${helperWords(daemon)}\n${daemon.tooltip}` };
}

/**
 * The status menu's heading: VS Code draws a quick pick placeholder on one line and cuts the rest, so
 * the whole tooltip is never used. A helper item gives its next step; any other item its first line.
 */
export function menuHeading(item: BarItem | null): string {
  return item ? item.heading ?? item.tooltip.split("\n")[0] : "";
}

/** The $(icon) that starts the helper's bar text, if any. */
function leadIcon(daemon: BarModel): string {
  return /^\$\([^)]+\)/.exec(daemon.text)?.[0] || "";
}

/** The helper's bar text without its icon, for tooltips. */
function helperWords(daemon: BarModel): string {
  return daemon.text.slice(leadIcon(daemon).length).trim();
}

/** The paused run's icon: alone when nothing is more urgent, after the urgent item's icon otherwise. */
export const PAUSED_ICON = "$(debug-pause)";

/** The paused run's first line: no counts (Activity plan surface 1), Activity holds them with Resume. */
function pausedHead(t: Translate): string {
  return t("Saropa: a translation is paused");
}

/**
 * The paused run's tooltip line under a more urgent item, or "" when nothing is paused. The click of that
 * item opens something else, so the line names where Resume is (7.11: the fix is named).
 */
function pausedTooltip(input: BarInput, t: Translate): string {
  if (!input.paused) {
    return "";
  }
  return [pausedHead(t), t("Resume it on [Translate > Activity](tab:activity).")].join("\n");
}

/**
 * The project's own item: setup needed, a failed check, or problem counts; null when the project is clean.
 * Only called with a folder open: without one there is no project to report on.
 */
function projectItem(input: BarInput, t: Translate,
  item: (level: StatusLevel, label: string, detail: string) => BarItem): BarItem | null {
  if (input.blocked) {
    // Fix (style guide 7.11): the reason alone ("Python is needed.") did not say where to fix it.
    return item("attention", t("Saropa: setup needed"), `${input.blocked}\n${t("Click to open Translate.")}`);
  }
  if (input.failed) {
    // The fix is named when the tool named the cause (7.11); the click opens the failure card.
    return item("problem", t("Saropa: check failed"), [input.failedHelp, t("Click to open Translate.")].filter(Boolean).join("\n"));
  }
  // One count everywhere: with it, the item says the same percent and left as the Status screen. It still shows
  // only when something needs attention.
  if (input.coverage && input.broken + input.warnings > 0) {
    return item(input.broken > 0 ? "problem" : "attention", t("Saropa: {line}", { line: input.coverage }), t("Click to open Translate."));
  }
  if (input.broken > 0 && input.warnings === 0) {
    return item("problem", t("Saropa: {count} translated wrongly", { count: input.number(input.broken) }), t("Click to open Translate."));
  }
  // With warnings counted, the number is "problems"; only broken text turns it red.
  if (input.broken + input.warnings > 0) {
    return item(input.broken > 0 ? "problem" : "attention",
      t("Saropa: {count} problems", { count: input.number(input.broken + input.warnings) }), t("Click to open Translate."));
  }
  return null;
}

/**
 * Copy an item onto the VS Code status bar item. Every field is written on every update, so the
 * background is cleared after recovery instead of staying red or yellow. The theme color
 * constructor is passed in, which keeps this module free of vscode and testable.
 */
export function paintBar<C>(bar: { text: string; tooltip?: unknown; color?: unknown; backgroundColor?: C },
  item: BarItem, themeColor: (id: string) => C, tooltip: (text: string) => unknown = (text) => text): void {
  bar.text = item.text;
  // The caller may turn paths in the tooltip into links (it needs vscode, which this module does not import).
  bar.tooltip = tooltip(item.tooltip);
  bar.color = themeColor(item.color);
  bar.backgroundColor = item.background ? themeColor(item.background) : undefined;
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
