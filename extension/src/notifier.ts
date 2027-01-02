/*
 * Toasts and notifications (UX plan 4A.6 and choice C11; WS13 task 5, hub plan 6.9 alerts and 8.2
 * toast limits).
 *
 * Every notification goes through one NoticeGate: at most one is open at a time. Two exceptions are shown beside it:
 * the store rating request and a translation's finish notice (runFinishedNotice), so neither holds back or drops a
 * failure's notice. The extension's own
 * checks and runs give only two: new broken text found while no Saropa screen is visible, and a run
 * ending while its screen is hidden. Routine results never notify. The new-broken notice offers Show
 * These Texts only: a one-click "Do not show again" silenced every such alert in every project for good
 * (owner report 2026-12-04), so it was removed; closing the notice dismisses this one only. A run that
 * ended keeps "Do not show again" only when it succeeded: a failed run is always told.
 *
 * The daemon's job events keep the plan 8.2 limits, all VS Code settings (plan 8.3):
 *   - batched: at most one toast per saropaTranslate.toast.batchMinutes (default 10); the first
 *     event after a quiet window shows at once, later ones are folded into one summary at the end;
 *   - rate-limited: at most saropaTranslate.toast.maxPerHour (default 3) toasts in any rolling hour;
 *     events over the cap wait for the next allowed summary (nothing depends on a toast, plan 8.4:
 *     every alert stays on the live page in the browser and every finding on Audit > Problems);
 *   - severity filter: saropaTranslate.toast.minSeverity (default hard) for findings and daemon alerts;
 *   - buttons: Show findings, Snooze 24 h, Pause automatic actions.
 * Job events (started, finished, failed, progress every few percent) are WS13's routine call on the
 * open 6.9 detail "whether the toast limits apply to job alerts": they skip the severity filter and
 * share the batching and the hourly cap.
 *
 * A job that ends or stops while the window is closed is told when a window next reads the helper: the open jobs are
 * kept between sessions (KeptJobs, keptBefore), so it is told once.
 *
 * One set of values (settings UI plan 4.6 item 1, gap G3): a job event shows only when the VS Code
 * switch saropaTranslate.toast.jobs (A8, the master switch) AND the tool's own switch for its kind
 * (shared.daemon.alerts.start / finish / failure, B30-B32) are on; progress comes every
 * shared.daemon.alerts.progress_pct percent (B33; 0 is never). The daemon writes the same job
 * events as alerts (codes starting "job_"); those are not offered again, so one event never shows twice.
 *
 * Everything here is pure with an injected clock, so the limits have unit tests.
 */
import { thrownReason } from "./causes";
import { reportError } from "./errorReport";
import { ProjectCheck } from "./checks/types";
import { RunState, TabId, sidebarRun } from "./screens/protocol";
import { AlertRow, JobRow, StatusDoc, Translate } from "./types";

// ---- one notification at a time --------------------------------------------------

/** One notification: its text and the buttons it offers. */
export interface Notice {
  text: string;
  severity: Severity;
  actions: { label: string; run(): unknown }[];
  /** The exact log of the run or job the text is about: "[the log](log:last)" in the text opens this file instead of the newest log. */
  log?: string;
}

/** Shows a notification and resolves with the clicked label, or undefined when it was closed. *log* is the notice's own log, when it has one. */
export type ShowNotice = (severity: Severity, text: string, labels: string[], log?: string) => PromiseLike<string | undefined>;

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
    // Reported quietly (a notification that cannot show cannot be told by a notification) so the failure is in the log.
    void this.show(notice.severity, notice.text, notice.actions.map((a) => a.label), notice.log).then(closed, (err) => {
      reportError("notification", err, { quiet: true, severity: "warning" });
      closed();
    });
  }
}

// ---- Do not show again ---------------------------------------------------------------

/** What turning the run notices off needs from the window (no vscode import here, so it has unit tests). */
export interface RunNoticeOff {
  /** Save the run-end option as off. */
  save(): PromiseLike<unknown>;
  /** Show a warning with these buttons; resolves with the clicked label, or undefined when closed. */
  warn(text: string, labels: string[]): PromiseLike<string | undefined>;
  /** Open VS Code's Settings at the run-end option. */
  openSettings(): unknown;
  /** One line for the extension log. */
  log(line: string): void;
}

/**
 * "Do not show again" on a run notice. Fix: a save that failed (a settings file with a syntax error, or
 * read-only) was dropped silently, so the notices kept coming with nothing said. A failure now shows a
 * warning where the click was, with Try Again and Open Settings. A save that works says nothing.
 * The warning is not put through the NoticeGate, which may drop a waiting notice for a newer one.
 */
export async function turnOffRunNotice(t: Translate, host: RunNoticeOff): Promise<void> {
  try {
    await host.save();
  } catch (err) {
    // The log keeps the whole error; the notification gets its first line only.
    host.log(`turn off run notices: ${String((err as Error)?.message || err)}`);
    const retry = t("Try Again");
    const settings = t("Open Settings");
    const picked = await host.warn(t("Run notifications are still on. {reason} Try again, or turn them off in Settings.",
      { reason: thrownReason(t, err) }), [retry, settings]);
    // Try Again that fails shows this warning again; closing it leaves the notices on.
    if (picked === retry) {
      await turnOffRunNotice(t, host);
    } else if (picked === settings) {
      await host.openSettings();
    }
  }
}

// ---- new broken text ----------------------------------------------------------------

/** One language's broken count, with its count per reason when the tool sends reasons. */
export interface BrokenCount {
  name: string;
  broken: number;
  /** Broken texts per problem kind; absent from an older tool, and then no reasons are named. */
  reasons?: Record<string, number>;
}

/** Broken texts per language of one project check; null when the check read no translations. */
export function brokenByLanguage(check: ProjectCheck | null | undefined): Record<string, BrokenCount> | null {
  // A failed or empty check has no counts to compare, so the earlier ones are kept.
  if (!check || check.state !== "ok" || !Array.isArray(check.languages)) {
    return null;
  }
  return Object.fromEntries(check.languages.map((l) => {
    // Only the broken reasons: the notice speaks of texts translated wrongly, not of warnings.
    const reasons = Array.isArray(l.reasons)
      ? Object.fromEntries(l.reasons.filter((r) => r.severity === "broken").map((r) => [r.kind, r.count])) : undefined;
    return [l.locale, { name: l.name, broken: l.broken, ...(reasons ? { reasons } : {}) }];
  }));
}

/**
 * The text for broken texts that were not there before, or null. The first check of a project says
 * nothing: its results are on the screen the user just opened, and nothing is "new" yet.
 */
export function newBrokenText(before: Record<string, BrokenCount> | null,
                              after: Record<string, BrokenCount> | null, t: Translate): string | null {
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
    return t("{count} more texts translated wrongly in {languages} languages.", { count, languages: grown.length });
  }
  return count === 1 ? t("1 more text translated wrongly in {language}.", { language: grown[0].name })
    : t("{count} more texts translated wrongly in {language}.", { count, language: grown[0].name });
}

/** A run or helper job that ended, so a later notice can tell whether one ran between two checks. */
export interface EndedWork {
  label: string;
  /** ISO time it ended. */
  endedAt: string;
}

/** Everything the new-broken notice says, gathered by extension.ts. */
export interface NoticeInput {
  project: string;
  before: Record<string, BrokenCount> | null;
  after: Record<string, BrokenCount> | null;
  /** ISO times of the earlier check and of this one. */
  beforeAt: string | null;
  afterAt: string;
  /** Runs and helper jobs that ended in this window (newest last). */
  ended: readonly EndedWork[];
  /**
   * Files this check read again (`incremental.reread`) and reused unchanged (`incremental.reused`), compared
   * with the tool's last check of the project; null when unknown.
   */
  reread: number | null;
  reused: number | null;
}

/** The notice: its sentence and where Show These Texts lands on Problems. */
export interface BrokenNotice {
  text: string;
  focus: { severity: "broken"; locale?: string; kind?: string };
}

/** Milliseconds of an ISO time, or NaN. */
function ms(iso: string | null | undefined): number {
  return iso ? Date.parse(iso) : NaN;
}

/**
 * The new-broken notification in full (owner report 2026-12-04). The old sentence ("13 more texts translated
 * wrongly in 4 languages.") read like a translation at work while none ran. Now it says it was found by a
 * check, since which check, what ran in between (or that nothing did, and whether the files changed), and
 * the reasons with counts. Null when nothing grew.
 */
export function newBrokenNotice(input: NoticeInput, t: Translate, time: (iso: string) => string,
                                kindWords: (kind: string) => string): BrokenNotice | null {
  const what = newBrokenText(input.before, input.after, t);
  if (!what || !input.before || !input.after) {
    return null;
  }
  const before = input.before;
  const grown = Object.entries(input.after).filter(([locale, now]) => now.broken > (before[locale]?.broken ?? 0));
  // The reasons that grew, summed over the languages that grew, biggest first.
  const kinds: Record<string, number> = {};
  for (const [locale, now] of grown) {
    for (const [kind, count] of Object.entries(now.reasons || {})) {
      const more = count - (before[locale]?.reasons?.[kind] ?? 0);
      if (more > 0) {
        kinds[kind] = (kinds[kind] || 0) + more;
      }
    }
  }
  const top = Object.entries(kinds).sort((a, b) => b[1] - a[1]);
  // One time only: the notice appears right after the later check, so its own time says nothing new. The older
  // check's time is the one fact the person needs ("since when"); it used to be printed twice, e.g. "at 9:22 AM,
  // compared with the check at 9:22 AM".
  const head = input.beforeAt
    ? t("{project}, since the check at {before}: {what}", { project: input.project, before: time(input.beforeAt), what })
    : t("{project}: {what}", { project: input.project, what });
  const parts = [head, causeLine(input, t, time)];
  // At most three reasons, so the notification stays one short paragraph; Problems has them all.
  if (top.length) {
    parts.push(t("Reasons: {list}.", { list: top.slice(0, 3).map(([kind, n]) => `${kindWords(kind)} (${n})`).join(", ") }));
  }
  const focus: BrokenNotice["focus"] = { severity: "broken" };
  // One language or one reason narrows Problems to exactly those texts; several keep the wider list.
  if (grown.length === 1) {
    focus.locale = grown[0][0];
  }
  if (top.length === 1) {
    focus.kind = top[0][0];
  }
  return { text: parts.join(" "), focus };
}

/** What happened between the two checks, said as known facts only. */
function causeLine(input: NoticeInput, t: Translate, time: (iso: string) => string): string {
  const from = ms(input.beforeAt);
  const to = ms(input.afterAt);
  const between = input.ended.filter((w) => {
    const at = ms(w.endedAt);
    return !Number.isNaN(at) && (Number.isNaN(from) || at > from) && (Number.isNaN(to) || at <= to);
  });
  // A run of this tool that ended in between is the first thing to look at: it is named, with its time.
  if (between.length) {
    const last = between[between.length - 1];
    return t("In between, this ran in this window: {work}, ended {time}.", { work: last.label, time: time(last.endedAt) });
  }
  const { reread, reused } = input;
  // Some files read again and others reused: exactly those files changed since the tool's last check. Fix: the
  // count includes English source files, so it no longer says "language files"; and a changed English text is the
  // usual cause here (its old translation then fails the check, e.g. a placeholder removed from the English), so
  // the sentence says that instead of blaming "something else".
  if (reread !== null && reread > 0 && reused !== null && reused > 0) {
    return reread === 1
      ? t("1 file changed since then, by a commit, a merge or an edit. When the English text of a string changed, its old translation no longer fits.")
      : t("{count} files changed since then, by a commit, a merge or an edit. When the English text of a string changed, its old translation no longer fits.", { count: reread });
  }
  // Every file read again: the tool does that after its own update, a rule change or a cleared cache. Fix: this
  // is the checker-updated case (a new check or a changed rule re-judges old texts with no file change), so the
  // sentence names the checker as the cause and says what to do, instead of implying the files were edited.
  if (reread !== null && reread > 0 && reused === 0) {
    return t("The checker was updated, so it judged every text again; the files may be unchanged. Show These Texts lists what it now counts as wrong, to translate again if the new check is right.");
  }
  return t("No translation ran in between.");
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

/** Texts written to the translation files over every part of a run (RunState.tally); 0 when it reported none. */
export function writtenCount(run: Pick<RunState, "tally">): number {
  return Object.values(run.tally ?? {}).reduce((sum, t) => sum + t.written, 0);
}

/** The finish notification: its text, and the button of the run's own notice when one helps (RunState.fix). */
export interface FinishedNotice {
  text: string;
  /** The notice's button: a tab to open or a command to run. Absent when the notice's sentence is the whole fix. */
  fix?: { label: string; tab?: TabId; command?: string; copy?: string };
}

/**
 * The run-finished notification of a translation run or redo (owner request): the number of texts translated, then
 * the run's own notice and its fix when it ended with one, for a notice with Open Review, Show Details and Do not show
 * again; or null when none is due, and the caller then falls through to the older run-ended notice. Neutral
 * information, never a warning: texts held back or failed are listed under Show Details, each with its fix.
 *
 * Due only when all hold: the run ended just now (`ended`: RunEnds saw it running in this session, so a reload or a
 * redraw never repeats it); it is a translation run or redo of this window (finishedNoticeOwns: a pausable run of the
 * Translate screen; a helper job is no RunState at all); it finished well (phase "done": not paused, not stopped by
 * the user, not failed, whose own summary and notice already say it); it wrote at least one text over every part;
 * and the run-end notification option is on (run.notifyOnEnd, whose label says it covers this notice too).
 *
 * The count is the written count over every part of a resumed run (RunState.tally: each text's outcome as it
 * finishes, corrected by the tool's run_tally lines at the end of each part). Fix (hardening): it used to be `done`,
 * the processed count, which counts held, failed and unchanged texts too. Fix (review): the run's wroteNothing flag
 * says only that the LAST part wrote nothing, so a resumed run whose earlier parts wrote got no notice; the summed
 * written count alone decides now. Fix (review): a run that ended with a notice (languages skipped, plural texts held)
 * lost that notice and its fix here; they are added after the count (RunState.endNotice and fix).
 */
export function runFinishedNotice(run: RunState, ended: boolean, enabled: boolean, t: Translate,
  number: (value: number) => string): FinishedNotice | null {
  const written = writtenCount(run);
  // Every condition above; any one missing means no notice from here.
  if (!ended || !enabled || !finishedNoticeOwns(run) || written <= 0) {
    return null;
  }
  // "1 texts" would be wrong English, so one text has its own sentence.
  const count = written === 1 ? t("Translation finished: 1 text translated.")
    : t("Translation finished: {count} texts translated.", { count: number(written) });
  // Texts held back or refused at the write are still left: said with how many and where the fix is (Show Details).
  const missed = Object.values(run.tally ?? {}).reduce((sum, one) => sum + one.held + one.failed, 0);
  const rest = missed <= 0 ? "" : missed === 1 ? t("1 text was not written. Select Show Details for the reason and the fix.")
    : t("{count} texts were not written. Select Show Details for the reason and the fix.", { count: number(missed) });
  const text = [count, rest, run.endNotice].filter(Boolean).join(" ");
  const fix = run.endNotice ? noticeFix(run, t) : undefined;
  return fix ? { text, fix } : { text };
}

/** Which notification a run's end gets: the finish notice with its text, the older run-ended notice, or none. */
export type RunEndNotice = { kind: "finished"; notice: FinishedNotice } | { kind: "ended" } | null;

/**
 * The one decision for a run's end (extension.ts runChanged). A translation run or redo that finished and wrote gets
 * the finish notice; any other end, a finished translation that wrote nothing included (review fix: it used to get
 * none at all), gets the older run-ended notice under that notice's own rules: only once it ended just now, never for
 * a quiet run or while its screen is visible, and with the option off only when it failed (a failure nobody sees is
 * the dangerous case).
 */
export function runEndNotice(run: RunState, ended: boolean, enabled: boolean, screenVisible: boolean, t: Translate,
  number: (value: number) => string): RunEndNotice {
  const notice = runFinishedNotice(run, ended, enabled, t, number);
  if (notice) {
    return { kind: "finished", notice };
  }
  if (!ended || run.quiet || screenVisible || (!enabled && run.phase !== "failed")) {
    return null;
  }
  return { kind: "ended" };
}

/**
 * The button of a run's own notice in a notification: the fix itself when it opens a tab or runs a command. A fix the
 * notification cannot carry (a one-click repair with a token, a file to open) opens the Translate page instead, whose
 * card shows the same notice with that button. No button when the notice has none: its sentence is the fix.
 */
function noticeFix(run: RunState, t: Translate): FinishedNotice["fix"] {
  const fix = run.fix;
  if (!fix) {
    return undefined;
  }
  // Copy Path of the hand-over file (run_cleanup): the notification copies it itself.
  if (fix.copy) {
    return { label: fix.label, copy: fix.copy };
  }
  if (fix.tab || fix.command) {
    return { label: fix.label, ...(fix.tab ? { tab: fix.tab } : {}), ...(fix.command ? { command: fix.command } : {}) };
  }
  return { label: t("Open Translate"), tab: "translate" };
}

/** What choosing a Show Details row does: open Review or Problems (for one language), the run's log, or Translate. */
export type TallyAction = { kind: "review" } | { kind: "problems"; locale: string } | { kind: "log" } | { kind: "translate" };

/** One row of the finish notification's Show Details list (a native Quick Pick item). */
export interface TallyRow {
  locale: string;
  /** The language's name, with a warning icon when the row is about texts held back or failed. */
  label: string;
  /** Its counts. */
  description: string;
  /** The fix of a held or failed row, naming where those texts are and that choosing the row goes there. */
  detail?: string;
  /** True when the row is about held or failed texts: the one attention signal of the row (style guide 7.11). */
  attention: boolean;
  /** What choosing the row does; for an attention row this is its fix. */
  action: TallyAction;
}

/**
 * The Show Details list of a finished run, by language name. Every row's choice does something visible:
 *   - every text written: a neutral row with the counts; choosing it opens Review, where new texts are reviewed;
 *   - texts held back by a check: the row's fix opens the Problems page narrowed to that language, where the texts
 *     still missing or held are listed (review fix: they were said to wait on Review, which does not list them);
 *   - texts that failed at the write: the reason of each is written only in the run's log, so the fix opens the log
 *     (review fix: they were said to wait on Review, where nothing stores them). Without a log (it could not be
 *     written) the fix says to translate that language again on Translate, which shows the reason, and opens it.
 * A language with both gets two rows, one per fix, since one row can carry one action. Empty without counts.
 */
export function tallyRows(run: Pick<RunState, "tally" | "log">, t: Translate, number: (value: number) => string,
  name: (locale: string) => string): TallyRow[] {
  const rows: TallyRow[] = [];
  const languages = Object.entries(run.tally ?? {})
    .map(([locale, c]) => ({ locale, name: name(locale), c }))
    .sort((a, b) => a.name.localeCompare(b.name));
  for (const { locale, name: languageName, c } of languages) {
    const counts = t("{written} translated, {held} held back, {failed} failed",
      { written: number(c.written), held: number(c.held), failed: number(c.failed) });
    // One signal per status: the warning icon on the label of an attention row only, never a second marker.
    const warned = `$(warning) ${languageName}`;
    const failedRow = (description: string): TallyRow => ({ locale, label: warned, description, attention: true,
      ...(run.log
        ? { detail: t("The reason of each failed text is in the run's log. Press the link button on this row, or select the row, to open the log."), action: { kind: "log" as const } }
        : { detail: t("The run's log could not be written. Translate this language again to see the reason. Press the link button on this row, or select the row, to open the Translate page."),
          action: { kind: "translate" as const } }) });
    if (c.held > 0) {
      rows.push({ locale, label: warned, description: counts, attention: true, action: { kind: "problems", locale },
        detail: t("Texts held back by checks are listed for this language while still missing or held. Press the link button on this row, or select the row, to open the Problems page.") });
      // The failed texts of the same language need their own fix, so they get a row of their own.
      if (c.failed > 0) {
        rows.push(failedRow(t("{failed} failed at the write", { failed: number(c.failed) })));
      }
    } else if (c.failed > 0) {
      rows.push(failedRow(counts));
    } else {
      rows.push({ locale, label: languageName, description: counts, attention: false, action: { kind: "review" } });
    }
  }
  return rows;
}

/**
 * The tooltip of a Show Details row's link button: the place the row's fix opens, named for the act. Owner rule: a row
 * whose detail points elsewhere ("listed on the Problems page", "in the run's log") carries a real clickable link to
 * that place; a Quick Pick row's detail cannot hold markup, so the link is the row's own button (QuickPickItem.buttons).
 */
export function tallyButtonTooltip(action: TallyAction, t: Translate): string {
  switch (action.kind) {
    case "problems": return t("Open the Problems page for this language");
    case "log": return t("Open the run's log");
    case "translate": return t("Open the Translate page");
    default: return t("Open the Review page");
  }
}

/**
 * True for a run whose end the run-finished notice may tell: a translation run or redo that finished well. The caller
 * keeps the older run-ended notice silent only when the finish notice actually has text (review fix: a finished run
 * that wrote nothing used to get no notice at all; it now falls through to the older notice), so a run never gets two.
 */
export function finishedNoticeOwns(run: RunState): boolean {
  // sidebarRun: a translation run or redo of the Translate screen (pausable), the runs the sidebar shows.
  return run.phase === "done" && sidebarRun(run);
}

// ---- daemon toasts --------------------------------------------------------------------

export type Severity = "hard" | "soft" | "info";
const RANK: Record<Severity, number> = { hard: 2, soft: 1, info: 0 };

/** The kind of a job event, matched to its own on/off switch (B30-B32; progress has its step, B33). */
export type JobKind = "start" | "finish" | "failure" | "progress";

/** One thing worth telling the user. */
export interface ToastEvent {
  source: "job" | "alert";
  severity: Severity;
  text: string;
  /** A job event's kind, so the limiter can apply that kind's switch; absent on an alert. */
  job?: JobKind;
  /** The job's run log (a failed helper job), so its notice can offer Open Log; absent when the helper wrote none. */
  log?: string;
  /** The button that opens the place of the next step; absent when there is none. */
  fix?: { label: string; tab: TabId };
}

/** One toast to show (extension.ts maps severity to error, warning or information). */
export interface Toast {
  severity: Severity;
  text: string;
  count: number;
  /** The log of the event the toast names (its most severe one), for Open Log; absent when it has none. */
  log?: string;
  /** The next step's button of that same event. */
  fix?: { label: string; tab: TabId };
}

export interface LimitOptions {
  batchMinutes: number;
  maxPerHour: number;
  minSeverity: Severity;
  /** A8, the master switch for every job event. */
  jobs: boolean;
  /**
   * B30-B32, each kind's own switch under A8. Optional so a caller that predates the merge keeps every
   * kind on (the tool's defaults are all on).
   */
  start?: boolean;
  finish?: boolean;
  failure?: boolean;
}

/** The tool's default progress step in percent (B33; daemon/settings.py DEFAULTS). */
export const DEFAULT_PROGRESS_PCT = 25;

/** The tool's own job notification choices (B30-B33) as the notifications use them. */
export interface JobAlertChoices {
  start: boolean;
  finish: boolean;
  failure: boolean;
  /** Percent between progress notifications; null is never. */
  progressPct: number | null;
}

/**
 * B30-B33 from the latest settings check's `effective` values (settings.v1, keyed by catalog id). A
 * value that is missing, null or of the wrong kind falls back to the tool's default (all on, every 25
 * percent), so the notifications work the same before the first settings check. A progress step of 0
 * means never.
 * Fix: null used to mean never here while the tool reads a saved null as "use the default"; "Never" is
 * 0 in the catalog, the screen and the helper, so null now follows the tool.
 */
export function jobAlertChoices(effective: Record<string, { value: unknown } | undefined> | null | undefined): JobAlertChoices {
  const value = (id: string): unknown => effective?.[id]?.value;
  const flag = (id: string): boolean => {
    const v = value(id);
    return typeof v === "boolean" ? v : true;
  };
  const step = value("B33");
  // A number: that step, with 0 (or less) meaning never; null, absent or another kind (no check yet,
  // an older tool): the default step, as the tool itself applies it.
  const progressPct = typeof step === "number" ? (step > 0 ? step : null) : DEFAULT_PROGRESS_PCT;
  return { start: flag("B30"), finish: flag("B31"), failure: flag("B32"), progressPct };
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
/**
 * Progress milestones that give a job event (percent of total): every `step` percent below 100. 100 is
 * the job finishing, which has its own event. Null, 0 or anything that is not a positive number means
 * no progress events ("Never" on Settings).
 */
export function milestones(step: number | null | undefined): number[] {
  if (typeof step !== "number" || !Number.isFinite(step) || step <= 0) {
    return [];
  }
  const out: number[] = [];
  for (let m = step; m < 100; m += step) {
    out.push(m);
  }
  return out;
}

/** The milestones at the default step (25, 50, 75), kept for callers that name them. */
export const MILESTONES = milestones(DEFAULT_PROGRESS_PCT);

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

  /** The end of the snooze in milliseconds, or null when not snoozed: the status menu offers to end it. */
  get snoozedTill(): number | null {
    return this.now() < this.snoozedUntil ? this.snoozedUntil : null;
  }

  /** End a snooze now (Turn Alerts Back On); kept events may show at the next poll. */
  unsnooze(): void {
    this.snoozedUntil = -Infinity;
  }

  /** Events waiting for a summary (tests and the status menu read it). */
  get waiting(): number {
    return this.pending.length;
  }

  /**
   * The severity filter, with job events governed by their own switches: the master switch (A8) and,
   * under it, the switch of the event's kind (B30-B32). Progress has no switch of its own; its step
   * (B33) already decided whether the event was made.
   */
  private passes(event: ToastEvent): boolean {
    if (event.source === "job") {
      const o = this.options;
      // The master switch off silences every job event, whatever the kind switches say.
      if (!o.jobs) {
        return false;
      }
      // An unset kind switch counts as on, the tool's default.
      return event.job === "start" ? o.start !== false : event.job === "finish" ? o.finish !== false
        : event.job === "failure" ? o.failure !== false : true;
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
  // The log of the event the text names: Open Log opens what the toast is about.
  return { severity: top.severity, text, count: batch.length, ...(top.log ? { log: top.log } : {}), ...(top.fix ? { fix: top.fix } : {}) };
}

/** A sentence that ends with its stop, so a following sentence never runs into it. */
function ended(text: string): string {
  return /[.!?]$/.test(text) ? text : `${text}.`;
}

/** Daemon alerts about jobs (daemon/alerts.py job_started, job_finished...): the job events say the same. */
const JOB_ALERT_PREFIX = "job_";

/**
 * The helper job kinds that translate text (daemon/schema.py). Why the list: the queue also holds downloads, speed
 * tests, commits and other work, and every one of them used to be announced as "Translation finished".
 */
const TRANSLATION_KINDS: ReadonlySet<string> = new Set(["strings", "translate", "redo"]);

/** True for a job that translates text; a jobs.v1 row has no kind and is always a strings job. */
function isTranslationJob(job: JobRow): boolean {
  return TRANSLATION_KINDS.has(job.kind ?? "strings");
}

/**
 * The job's project with its languages, for a notice. Fix: a job for no single project has a null project, which
 * t() leaves as a raw "{project}", and no languages, which showed as "()". The job's own label stands in for a
 * missing project, and the parentheses appear only when there is a language to put in them.
 */
function jobWhere(job: JobRow, t: Translate): string {
  const name = job.project || job.label || t("unnamed job");
  const locales = (job.locales || []).join(", ");
  return locales ? `${name} (${locales})` : name;
}

/**
 * The counts of a finished translation job. Fix: only the helper's own strings worker fills the row's done and total;
 * a translate or redo job runs as a child process, so its row always read 0 and 0 and its real counts are in its
 * result (daemon/runner.py), which the notice never read.
 */
function jobCounts(job: JobRow): { done: number; total: number } {
  if ((job.kind ?? "strings") === "strings") {
    return { done: job.done, total: job.total };
  }
  // A missing or damaged count is 0, so a job without a result gives no notice rather than a made-up number.
  const count = (x: unknown) => (typeof x === "number" && x > 0 ? x : 0);
  const done = count(job.result?.written);
  return { done, total: done + count(job.result?.held) + count(job.result?.failed) };
}

/**
 * What an ended helper job was, for the new-broken notice's "this ran" sentence. Fix: every job was called a
 * translation of its project, so a job without one showed a raw "{project}".
 */
export function endedJobLabel(job: JobRow, t: Translate): string {
  if (isTranslationJob(job) && job.project) {
    return t("the background helper's translation of {project}", { project: job.project });
  }
  // Other work is named by its own label; an older helper sends none.
  return job.label || t("the background helper's job");
}

/**
 * The events between two status documents: job ends and failures, and new daemon alerts that are not job alerts.
 * Starts and progress steps are not told (style guide 7.16): the Activity view shows them in place.
 *
 * *reported* holds the ids of jobs a run in this window follows (the person clicked it): that run tells its own end,
 * so a finished or failed job in the set is not told here as well. Fix (owner: a failed queued job raised both the
 * run toast and this older "Translation failed" toast; a finished one did the same).
 */
export function statusEvents(before: StatusDoc | null, after: StatusDoc, t: Translate,
                             reported: ReadonlySet<string> = new Set()): ToastEvent[] {
  // The first document after start has no "before": nothing changed that the user has not seen.
  if (!before) {
    return [];
  }
  const out: ToastEvent[] = [];
  const old = new Map((before.jobs || []).map((j) => [j.job_id, j]));
  for (const job of after.jobs || []) {
    const prev = old.get(job.job_id);
    // Style guide 7.16 (Activity plan 4.6): a notice only for a job ending or failing. A start or a progress step is
    // on the Activity view, so it no longer interrupts; a job first seen in this document has nothing to tell yet.
    if (!prev) {
      continue;
    }
    if (prev.state !== job.state && job.state === "done" && !reported.has(job.job_id)) {
      const { done, total } = jobCounts(job);
      // Only a translation that had texts is told: other kinds of work are not translations, and a run with nothing
      // to translate has nothing new to say ("0 of 0"). Both stay visible on the Activity view.
      if (isTranslationJob(job) && total > 0) {
        const text = t("Translation finished: {project}, {done} of {total}.", { project: jobWhere(job, t), done, total });
        const left = total - done;
        // Texts still left are counted, with the place that says why.
        const rest = left <= 0 ? null : left === 1 ? t("1 text was not written. Open Activity to see why.")
          : t("{count} texts were not written. Open Activity to see why.", { count: left });
        out.push({ source: "job", job: "finish", severity: "info", text: rest ? `${text} ${rest}` : text,
          ...(rest ? { fix: activityFix(t) } : {}) });
      }
    } else if (prev.state !== job.state && job.state === "failed" && !reported.has(job.job_id)) {
      // Fix (owner: "not useful errors"): the notice said only that it failed and sent the person to a browser page. It
      // now names the helper's own cause and offers the job's log (daemon/queue.py job "cause" and "log").
      const cause = typeof job.cause === "string" && job.cause.trim() ? job.cause.trim().split("\n")[0] : "";
      out.push({ source: "job", job: "failure", severity: "hard", ...(job.log ? { log: job.log } : {}),
        text: failedText(job, cause, t) });
    } else if (isTranslationJob(job) && isHeld(job) && prev.state !== "paused") {
      // Nobody clicked this stop, and the job waits for a click to go on, so it is told even for a followed job.
      out.push(heldEvent(job, t));
    } else if (isTranslationJob(job) && prev.state !== job.state && job.state === "stopped" && !reported.has(job.job_id)
      && job.reason && job.reason !== "canceled" && job.reason !== "expired") {
      // "canceled" is a person's Stop and "expired" never ran; any other reason is a limit that ended the work early.
      out.push({ source: "job", job: "failure", severity: "soft", ...(job.log ? { log: job.log } : {}),
        fix: activityFix(t), text: t("Translation stopped at a limit: {project}. Everything written is kept. Translate again to do the rest.",
          { project: jobWhere(job, t) }) });
    }
  }
  const seen = new Set((before.alerts || []).map(alertId));
  for (const alert of after.alerts || []) {
    // A job alert repeats a job event above, which has its own switches; offering it too would notify twice.
    if (String(alert.code || "").startsWith(JOB_ALERT_PREFIX)) {
      continue;
    }
    if (!seen.has(alertId(alert))) {
      out.push({ source: "alert", severity: alertSeverity(alert.severity), text: alert.text });
    }
  }
  return out;
}

/** The button to the screen that lists the helper's jobs with their reasons and controls. */
function activityFix(t: Translate): NonNullable<ToastEvent["fix"]> {
  return { label: t("Open Activity"), tab: "activity" };
}

/** A job the helper paused because it stopped under it (daemon/queue.py HELPER_CLOSED). */
function isHeld(job: JobRow): boolean {
  return job.state === "paused" && job.reason === "helper_closed";
}

/** The notice of a translation cut off by a PC restart or a closed helper, with the next step. */
function heldEvent(job: JobRow, t: Translate): ToastEvent {
  return { source: "job", job: "failure", severity: "soft", fix: activityFix(t),
    text: t("Translation stopped: {project}. The PC restarted or the background helper closed. Everything written is kept. Open Activity to go on.",
      { project: jobWhere(job, t) }) };
}

/**
 * The notice of a translation that ran in this window, without the helper, and was cut off when the window closed. Fix:
 * it only came back as paused, and nothing told the person that it had stopped.
 */
export function cutOffEvent(run: { label: string; done: number; total: number }, t: Translate, number: (value: number) => string): ToastEvent {
  return { source: "job", job: "failure", severity: "soft", fix: activityFix(t),
    text: t("Translation stopped at {done} of {total} texts because VS Code closed. Everything written is kept. Open Activity and press Resume to go on.",
      { done: number(run.done), total: number(run.total) }) };
}

// ---- jobs that end while no window is open ---------------------------------------------

/** The translation jobs as a window last saw them, kept between sessions. */
export interface KeptJobs {
  /** Jobs not over yet, by id. */
  open: Record<string, { state: string; project: string; locales: string[] }>;
  /** Ids of the ended jobs the helper still listed, so none of them is told again. */
  ended: string[];
}

/** The states that end a job (runService QUEUE_FINAL). */
const OVER: ReadonlySet<string> = new Set(["done", "failed", "stopped"]);

/** What to keep from one status document. */
export function keptJobs(doc: StatusDoc): KeptJobs {
  const kept: KeptJobs = { open: {}, ended: [] };
  for (const job of (doc.jobs || []).filter(isTranslationJob)) {
    if (OVER.has(job.state)) {
      kept.ended.push(job.job_id);
    } else {
      kept.open[job.job_id] = { state: job.state, project: job.project, locales: job.locales || [] };
    }
  }
  return kept;
}

/**
 * The "before" document for a window's first read (or the first after the helper was away), so statusEvents tells what
 * happened in between: kept jobs as they were, and a job that both came and went unseen as queued. Null when nothing
 * was ever kept. Alerts are the current ones, so none is offered again.
 */
export function keptBefore(kept: KeptJobs | undefined, after: StatusDoc): StatusDoc | null {
  if (!kept?.open) {
    return null;
  }
  const known = new Set([...Object.keys(kept.open), ...kept.ended]);
  const unseen = (after.jobs || []).filter((j) => !known.has(j.job_id) && (OVER.has(j.state) || isHeld(j)))
    .map((j) => ({ ...j, state: "queued" }));
  const open = Object.entries(kept.open).map(([id, j]) => ({ job_id: id, done: 0, failed: 0, total: 0, ...j }));
  return { ...after, jobs: [...open, ...unseen] };
}

/** Polls with no helper, in a row, before a running job is called cut off (as services/orphanedJobs gives up). */
const GONE_POLLS = 4;

/**
 * A translation that was running when the PC restarted or the helper ended, while no helper is there to say so. One
 * notice: the job is then kept as paused, which is also what the next helper reports for it.
 */
export class GoneWatch {
  private polls = 0;

  /** One poll's answer. *followed* jobs are left to the run that follows them (it says so itself). */
  heard(gone: boolean, kept: KeptJobs | undefined, followed: number, t: Translate): { events: ToastEvent[]; kept?: KeptJobs } {
    this.polls = gone && !followed ? this.polls + 1 : 0;
    const cut = Object.entries(kept?.open ?? {}).filter(([, j]) => j.state === "running");
    // A helper being replaced is away for a poll or two; only a lasting absence is told.
    if (this.polls < GONE_POLLS || !cut.length) {
      return { events: [] };
    }
    const events = cut.map(([id, j]) => heldEvent({ job_id: id, done: 0, failed: 0, total: 0, ...j }, t));
    return { events, kept: holdJobs(kept!, cut.map(([id]) => id)) };
  }
}

/** *kept* with these jobs marked paused: their stop has been told. */
export function holdJobs(kept: KeptJobs, ids: readonly string[]): KeptJobs {
  const open = { ...kept.open };
  for (const id of ids) {
    if (open[id]) {
      open[id] = { ...open[id], state: "paused" };
    }
  }
  return { ...kept, open };
}

/**
 * The failure notice's sentence. A failed job is always told, whatever its kind, but only a translation is called
 * one: a failed download or commit is named by its own label (the same misnaming as the finish notice).
 */
function failedText(job: JobRow, cause: string, t: Translate): string {
  if (!isTranslationJob(job)) {
    const name = job.label || job.project || t("unnamed job");
    return cause
      ? t("The background helper could not finish {job}: {cause} The log has every step.", { job: name, cause: ended(cause) })
      : t("The background helper could not finish {job}. The log has every step.", { job: name });
  }
  const project = jobWhere(job, t);
  return cause
    ? t("Translation failed: {project}: {cause} The log has every step.", { project, cause: ended(cause) })
    : t("Translation failed: {project}. The log has every step.", { project });
}

/** An alert's identity across polls (the daemon keeps alerts in time order). */
function alertId(a: AlertRow): string {
  return `${a.time}|${a.code}|${a.text}`;
}

/** Daemon alert severities on the plan 8.2 scale. */
export function alertSeverity(severity: string): Severity {
  return severity === "error" ? "hard" : severity === "warning" ? "soft" : "info";
}
