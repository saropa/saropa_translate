/*
 * What Is Running (reorganization plan item 13b, owner report 2026-12-04): one list of everything the
 * tool has under way right now, so "is something translating?" has one answer. It gathers:
 *   - this window's checks (scheduler), with their step, done of total and time spent;
 *   - this window's runs (the screens' run service), running or paused;
 *   - the background helper's own state, the model it holds and its queued, running and paused jobs;
 *   - the tool's and the model's processes on this PC (every window, every tool version), read from the
 *     operating system, so a check started by another window or an old helper still running shows too.
 * The top line says whether any model or translation is running: that is the question asked.
 *
 * Pure (state in, rows out), so the rules have unit tests; services/runningView.ts draws the rows in
 * a quick pick and reads the processes. Time is time already spent, never an estimate of what is left.
 */
import { CHECK_TAB, activityLine, checkActivity, since, spent } from "./activity";
import { CheckKind } from "./checks/types";
import { ProgressEvent } from "./progressLine";
import { RunState, SHOW_RUN_COMMAND, TabId, panelTab, sidebarRun } from "./screens/protocol";
import { JobRow, StatusDoc, Translate } from "./types";

/** One row of the list. */
export interface RunningRow {
  /** The group the row is listed under (a separator line in the quick pick). */
  group: "window" | "helper" | "processes";
  /**
   * What the row stands for, unchanged while that work lasts (check:<kind>, run:<id>, job:<id>, pid:<n>).
   * The list keeps the highlighted row by it: the label carries the time spent, which changes every second.
   */
  id: string;
  /** A codicon id. */
  icon: string;
  label: string;
  /** The project the work is for, when known. */
  description?: string;
  /** Second line: when it started and other facts. */
  detail?: string;
  /** True for a model or a translation at work: the top line counts these. */
  model?: boolean;
  /** What a pick does: open a tab, or run a command. Absent: the pick only refreshes the list. */
  open?: { tab: TabId } | { command: string; args?: string[] };
}

/** What the list needs from the check scheduler. */
export interface CheckSource {
  kinds: readonly CheckKind[];
  isRunning(kind: CheckKind): boolean;
  progress(kind: CheckKind): ProgressEvent | null;
  runningSince(kind: CheckKind): string | null;
}

/** Shared formatting: words, numbers and 12-hour clock times in the display language. */
export interface Format {
  t: Translate;
  number(value: number): string;
  /** An ISO time as the 12-hour clock (sidebarModel.clockTime). */
  time(iso: string): string;
  nowMs: number;
}

/** "Started 9:40 AM", or "" when the start is unknown. */
function started(iso: string | undefined | null, f: Format): string {
  return iso && !Number.isNaN(Date.parse(iso)) ? f.t("Started {time}", { time: f.time(iso) }) : "";
}

/** This window's running checks: what, for which project, done of total and time spent. */
export function checkRows(source: CheckSource, project: string, f: Format): RunningRow[] {
  return source.kinds.filter((k) => source.isRunning(k)).map((kind) => {
    const at = source.runningSince(kind);
    const activity = checkActivity(kind, source.progress(kind), at, f.t);
    // The same line the status bar and the screen header show (activity.ts), so the three never disagree.
    const label = activityLine(activity, since(activity.since, f.nowMs), true, f.t, f.number);
    return { group: "window", id: `check:${kind}`, icon: "sync~spin", label, description: project || undefined,
      // Not "changes nothing": some checks save results in the tool's data folder. None writes a translation file.
      detail: [started(at, f), f.t("A check writes no translation files.")].filter(Boolean).join(" · "),
      open: { tab: CHECK_TAB[kind] } };
  });
}

/**
 * Working time of a run in milliseconds, the same sum as the dashboard's kit.runWorkMs: the earlier parts of a resumed
 * run (priorMs) plus this part, up to its end (endedAt) or now while it runs. Paused time never counts. Null when the
 * run has no readable start.
 *
 * Fix (review): a paused run used priorMs alone, so a run paused in this session (whose priorMs holds only the parts
 * before its last Resume, and whose last part lies between startedAt and endedAt) lost that last part. A paused run
 * reloaded from its kept record (runService.pausedLive) has startedAt equal to endedAt and its whole working time in
 * priorMs, so the same sum adds nothing twice.
 */
export function runWorkMs(run: RunState, nowMs: number): number | null {
  const from = run.startedAt ? Date.parse(run.startedAt) : NaN;
  // No start known: no working time can be stated (never a 0:00 that reads as "just started").
  if (Number.isNaN(from)) {
    return null;
  }
  // A run under way counts up to now.
  if (run.phase === "running") {
    return (run.priorMs || 0) + Math.max(0, nowMs - from);
  }
  const ended = run.endedAt ? Date.parse(run.endedAt) : NaN;
  // A stopped run without a readable end keeps only its earlier parts: counting up to now would add paused time.
  if (Number.isNaN(ended)) {
    return run.priorMs ?? null;
  }
  return (run.priorMs || 0) + Math.max(0, ended - from);
}

/** This window's runs that are under way or paused; ended runs are history, not "running". */
export function runRows(runs: readonly (RunState | null | undefined)[], project: string, f: Format): RunningRow[] {
  return runs.filter((r): r is RunState => !!r && (r.phase === "running" || r.phase === "paused")).map((run) => {
    const counted = run.done !== undefined && run.total !== undefined;
    // A paused run spends no time; both count every earlier part, the last part before a pause included (runWorkMs).
    const ms = runWorkMs(run, f.nowMs);
    const what = { label: run.step || run.label, ...(counted ? { done: run.done, total: run.total } : {}) };
    const line = activityLine(what, ms, false, f.t, f.number);
    return { group: "window", id: `run:${run.tab}:${run.id}`, icon: run.phase === "paused" ? "debug-pause" : "loading~spin",
      label: run.phase === "paused" ? f.t("Paused: {activity}", { activity: line }) : line,
      description: project || undefined,
      detail: [started(run.startedAt, f), run.pausable ? f.t("A translation run: it writes translated texts.") : ""]
        .filter(Boolean).join(" · "),
      // Only a pausable run is a real translation that uses a model; previews and repairs do not.
      model: run.phase === "running" && !!run.pausable,
      // Fix (second review): a translation or redo is shown by the sidebar's run rows, not by any page, so its pick
      // selects that run's row (SHOW_RUN_COMMAND with its id); it opened the Translate page, which draws nothing of
      // the run. Any other run is shown on its own tab.
      open: sidebarRun(run) ? { command: SHOW_RUN_COMMAND, args: [run.id] } : { tab: panelTab(run) } };
  });
}

// ---- the sidebar's run rows (W4, UX redesign 7.1) ----------------------------------------

/**
 * One run row of the sidebar's Translate section: a translation running or paused in this window, or a job of the
 * background helper. The row answers "what is translating?" without opening anything (owner decision D8), and its
 * icons act on that one run.
 */
export interface SidebarRun {
  /** run:<run id> or job:<job id>; unchanged while the run lasts. */
  id: string;
  /** Where the run lives: this window's run service, or the background helper. */
  source: "window" | "helper";
  phase: "running" | "paused";
  label: string;
  /** The row's progress words: "German · 340 of 1,204", or "340 of 1,204 written" when paused. */
  description: string;
  /**
   * The pace child row: "212 words a minute · ends about 9:40 PM" once measured; "Measuring speed..." for a running
   * translation before that (the panel moved here from the Translate home, which said the same); "Pausing..." while
   * a pause was asked. Absent on a paused run and a helper job, which have no live speed.
   */
  pace?: string;
  /**
   * The progress child row: a text bar ("█████░░░░░") and the percent ("37%") beside it. A tree row cannot draw a
   * real progress bar, so block characters stand in; the percent is the exact figure. Absent while no total is known.
   */
  bar?: { cells: string; percent: string };
  /**
   * The time child row: "Started 9:18 AM · Elapsed 3:14" while a window run goes, "Elapsed 3:14" (working time) while
   * it is paused. Absent for a helper job, whose start is not known to this window.
   */
  times?: string;
  /**
   * The "Now:" child row of a running window run: the ID of the newest finished text, with its language when the step
   * names one ("Now: German, appTitle"), so the run shows it is alive as the page's run panel did. Absent before the
   * first text finishes and on a paused run.
   */
  now?: string;
  /**
   * The note child row of a paused window run: why the last Resume did not start, else that written texts are kept.
   * `noteFix` is the button of a refused Resume (Show It): a child row of its own right under the note, labeled with
   * the button's name, whose click runs it, so the refusal carries its fix in the same place (style guide 7.11).
   */
  note?: string;
  noteFix?: { label: string; tab?: TabId; command?: string };
  /** A pause was asked of the running window run (Pause): the Pause icons hide, the pace row says "Pausing...". */
  pausing?: boolean;
  /** The running window run waits to pause after its language: Keep Going shows in place of Pause After. */
  waiting?: boolean;
  tooltip: string;
  /**
   * A window run: its id, the tab whose screen shows it (the row's click opens it), and whether Pause applies. W7: a
   * helper job's row has a tab too (the home, whose run panel lists it under "Also running").
   */
  runId?: string;
  tab?: TabId;
  pausable?: boolean;
  /** Pause After This Language applies: the window run has more than one language left. */
  multiLanguage?: boolean;
  /** A helper job: the id its Pause, Resume and Stop act on. */
  jobId?: string;
  /**
   * The activity-bar badge of a window run (runBadge): the whole percent done and a tooltip naming the task, the
   * percent and the count. Absent below 1% (VS Code draws no badge for 0) and while no total is known.
   */
  badge?: { value: number; tooltip: string };
}

/**
 * The activity-bar badge of one window run: the whole percent done, so the Saropa Translate icon shows how far the run
 * is while the sidebar is closed (owner request). Plain information, not a warning: no fix is needed (style guide
 * 7.11). The tooltip says the task, the percent and the count, and says "Paused" for a paused run, since a badge alone
 * cannot tell a run that waits from one that goes. Undefined without a percent, or below 1%: VS Code draws no badge
 * for 0, and the value is rounded down so it never reads 100 while a text is left.
 */
export function runBadge(run: { label: string; phase: string; done?: number; total?: number }, f: Format):
  { value: number; tooltip: string } | undefined {
  const percent = percentOf(run.done, run.total);
  // No total yet (the model is loading): no badge rather than a guessed number.
  if (percent === null) {
    return undefined;
  }
  const value = Math.floor(percent);
  // 0 is not drawn by VS Code; leaving it unset keeps the badge state honest (nothing shown, nothing claimed).
  if (value < 1) {
    return undefined;
  }
  const words = { task: run.label || f.t("Translating"), percent: f.t("{percent}%", { percent: f.number(percent) }),
    counts: doneOf(run.done, run.total, f) };
  // One whole sentence per state, so each stays translatable.
  return { value, tooltip: run.phase === "paused" ? f.t("Paused: {task}, {percent} done ({counts})", words)
    : f.t("{task}: {percent} done ({counts})", words) };
}

/**
 * The one badge the Translate view shows: a running window run's, else a paused one's, else none. A helper job is left out: it may be
 * another project's, and its progress is on its own row. Undefined when no window run goes or waits paused, so the
 * badge clears as soon as the run ends.
 */
export function viewBadge(runs: readonly SidebarRun[]): { value: number; tooltip: string } | undefined {
  const own = runs.filter((r) => r.source === "window" && r.badge);
  // Fix (second review): a paused run listed first won over a running one, so the icon showed a waiting run's percent
  // while another moved. The run under way comes first; a paused run's badge shows only when none is running.
  return (own.find((r) => r.phase === "running") ?? own[0])?.badge;
}

/** "340 of 1,204", or "" when the run has not counted yet. */
function doneOf(done: number | undefined, total: number | undefined, f: Format): string {
  return done !== undefined && total !== undefined ? f.t("{done} of {total}", { done: f.number(done), total: f.number(total) }) : "";
}

/** Cells of the sidebar's text progress bar: narrow enough for a sidebar, fine enough to move every 10%. */
export const BAR_CELLS = 10;

/**
 * The percent of done over total by the style guide's rule (3.1): whole numbers, one decimal between 99 and 100, and
 * never "100%" while a text is left (rounding up would claim a finished run). Null without a total to measure against.
 */
export function percentOf(done: number | undefined, total: number | undefined): number | null {
  // No total (the model is still loading, or the tool did not count) is no percent, never 0%.
  if (done === undefined || total === undefined || total <= 0) {
    return null;
  }
  const exact = Math.min(100, Math.max(0, (done / total) * 100));
  // A finished run is 100%; anything short of it is rounded down so it never reads as finished.
  if (done >= total) {
    return 100;
  }
  return exact >= 99 ? Math.floor(exact * 10) / 10 : Math.floor(exact);
}

/**
 * The text progress bar of a sidebar run row: filled cells for the part done, light cells for the rest. Rounded down,
 * so the bar is full only when the run is. Null when there is no percent to draw.
 */
export function barCells(percent: number | null, cells = BAR_CELLS): string | null {
  // Without a percent an empty bar would read as "nothing done", which is not known.
  if (percent === null) {
    return null;
  }
  const filled = Math.min(cells, Math.floor((percent / 100) * cells));
  return "█".repeat(filled) + "░".repeat(cells - filled);
}

/** The bar child row's two parts, or undefined when the run has no total yet. */
function barRow(done: number | undefined, total: number | undefined, f: Format): SidebarRun["bar"] {
  const percent = percentOf(done, total);
  const cells = barCells(percent);
  // One decimal only between 99 and 100: percentOf already floored the value to it, so the display language's number
  // format shows exactly that figure. Fix (review): the decimal went through toFixed(1), which always wrote a period
  // ("99.5%"), so a German or French sidebar read the wrong decimal mark; f.number writes "99,5" there.
  return cells === null || percent === null ? undefined
    : { cells, percent: f.t("{percent}%", { percent: f.number(percent) }) };
}

/**
 * The time row of a window run. Running: when it started (12-hour clock) and its working time so far, the earlier
 * parts of a resumed run included. Paused: the working time alone, since the start of a part that ended means nothing.
 */
function timesLine(run: RunState, f: Format): string | undefined {
  // A paused run spends no time; both count every earlier part, the last part before a pause included (runWorkMs).
  const ms = runWorkMs(run, f.nowMs);
  const elapsed = ms === null ? "" : f.t("Elapsed {time}", { time: spent(ms) });
  const start = run.phase === "running" ? started(run.startedAt, f) : "";
  return [start, elapsed].filter(Boolean).join(" · ") || undefined;
}

/**
 * The pace row of a running translation: "Pausing..." once a pause was asked (no figure: the run is about to stop, as
 * the run bar did), else the measured pace, else "Measuring speed..." (style guide 6.2: never a guess before there is
 * data to measure).
 */
function paceRow(run: RunState, endMs: number | null, end: (ms: number) => string, f: Format): string {
  const { t } = f;
  if (run.pausing) {
    return t("Pausing...");
  }
  // Pause After This Language: the run finishes the language under way first, so its name is said when known.
  if (run.pauseAfterLanguage) {
    const language = stepItem(run.step);
    return language ? t("Pausing after {language}...", { language }) : t("Pausing after this language...");
  }
  return paceLine(run, endMs, end, f) || t("Measuring speed...");
}

/**
 * The language part of a run's step ("Translating: German" gives "German"): the run service writes the step as
 * "<label>: <item>". A step without an item gives "", so the row shows the counts alone.
 */
function stepItem(step: string | undefined): string {
  const at = step ? step.indexOf(": ") : -1;
  return at < 0 ? "" : step!.slice(at + 2);
}

/**
 * The pace of a running run from the run service's measured speed only (the run bar's sum): words a minute and the
 * expected end. Absent until measured, never a guess. `endMs` is statusBar.runEndMs's answer, `end` its clock.
 */
function paceLine(run: RunState, endMs: number | null, end: (ms: number) => string, f: Format): string | undefined {
  const speed = run.phase === "running" ? run.speed : undefined;
  // Without finished words over measured time there is no rate to state.
  const perMinute = speed && speed.ms > 0 && speed.words > 0 ? Math.round((speed.words / speed.ms) * 60_000) : null;
  if (perMinute !== null && endMs !== null) {
    return f.t("{words} words a minute · ends about {time}", { words: f.number(perMinute), time: end(endMs) });
  }
  if (perMinute !== null) {
    return f.t("{words} words a minute", { words: f.number(perMinute) });
  }
  // A run that writes texts without word counts still has an expected end once its speed is known.
  return endMs !== null ? f.t("Ends about {time}", { time: end(endMs) }) : undefined;
}

/**
 * The sidebar's run rows: this window's translation runs (running and pausable, or paused) and the helper's running
 * or paused jobs. A run that cannot pause (a preview, a repair) is short and spins its own tab's row instead, so the
 * section does not flicker with rows for two-second writes. `endMs` gives a run's expected end (statusBar.runEndMs).
 */
export function sidebarRuns(runs: readonly (RunState | null | undefined)[], doc: StatusDoc | null, f: Format,
  endMs: (run: RunState) => number | null, end: (ms: number) => string): SidebarRun[] {
  const { t } = f;
  const rows: SidebarRun[] = [];
  const seen = new Set<string>();
  for (const run of runs) {
    // One row per run: the same run can reach here as a screen's run and as its paused bar.
    if (!run || seen.has(run.id)) {
      continue;
    }
    const going = run.phase === "running" && !!run.pausable;
    if (!going && run.phase !== "paused") {
      continue;
    }
    seen.add(run.id);
    const counts = doneOf(run.done, run.total, f);
    const description = run.phase === "paused"
      ? (counts ? t("{counts} written", { counts }) : run.label)
      // No count yet (the model is loading): the step says what the run is doing.
      : [stepItem(run.step), counts].filter(Boolean).join(" · ") || run.step || run.label;
    const running = run.phase === "running";
    // The pace row only while the run goes: a paused run has no live speed (the run bar showed none either).
    const pace = running ? paceRow(run, endMs(run), end, f) : undefined;
    // A Pause or Pause After This Language under way: the icons that would ask again hide (one signal, "Pausing...").
    const pausing = running && !!run.pausing;
    const waiting = running && !pausing && !!run.pauseAfterLanguage;
    const bar = barRow(run.done, run.total, f);
    const times = timesLine(run, f);
    // Fix (review): the panel's "Now:" line moved nowhere with the panel. It shows only while the run goes and a text
    // has finished: a paused run is not working on any text.
    // Fix (review): the language is the one stored with the text from the same progress line (textLanguage), not the
    // step's, which every line rewrites and could name the next language before its first text finished.
    const language = run.textLanguage;
    const now = running && run.text
      ? (language ? t("Now: {language}, {text}", { language, text: run.text }) : t("Now: {text}", { text: run.text }))
      : undefined;
    // A paused run says why its last Resume did not start (with that refusal's button), else that nothing is lost.
    const note = run.phase === "paused" ? run.notice || t("Texts already written are kept. Resume goes on with the rest.") : undefined;
    const fix = run.phase === "paused" && run.notice && run.noticeFix ? run.noticeFix : null;
    // The activity-bar badge of this run (runBadge); the sidebar shows the first one on its Translate view.
    const badge = runBadge(run, f);
    rows.push({ id: `run:${run.id}`, source: "window", phase: run.phase as "running" | "paused",
      // The task's own name while it goes ("Translating Urdu", "Redoing 6 texts"); "Paused" names the state once stopped.
      label: running ? run.label || t("Translating") : t("Paused"), description,
      ...(pace ? { pace } : {}), ...(bar ? { bar } : {}), ...(times ? { times } : {}), ...(now ? { now } : {}), ...(note ? { note } : {}),
      // Only a tab or command fix can run from a tree row; a token fix acts on a screen card and has no place here.
      ...(fix && (fix.tab || fix.command) ? { noteFix: { label: fix.label, ...(fix.tab ? { tab: fix.tab } : {}),
        ...(fix.command ? { command: fix.command } : {}) } } : {}),
      ...(pausing ? { pausing } : {}), ...(waiting ? { waiting } : {}), ...(badge ? { badge } : {}),
      // The run's own name first, then what the row stands for and the way to it.
      tooltip: [run.label, run.step && run.step !== run.label ? run.step : "", counts ? t("{counts} texts", { counts }) : "",
        // Fix (second review): "Click to open the run." was untrue for a translation or redo, whose page draws no
        // run any more; the click opens the Translate page (its language table marks the language under way). Any
        // other paused run's own tab still draws it.
        pace || "", started(run.startedAt, f), sidebarRun(run) ? t("Click to open the Translate page.") : t("Click to open the run.")]
        .filter(Boolean).join("\n"),
      // The click opens the Translate page for a translation or redo, whichever tab started it (the run itself is this
      // row); any other run's own tab, which still draws it.
      runId: run.id, tab: panelTab(run), pausable: !!run.pausable,
      // Pause After This Language only while another language follows and no pause was asked yet.
      ...((run.languages ?? 0) > 1 && running && !pausing && !waiting ? { multiLanguage: true } : {}) });
  }
  for (const job of doc?.jobs || []) {
    // Only work under way or waiting for Resume: queued jobs wait in the status menu and on Setup > Projects.
    if (job.state !== "running" && job.state !== "paused") {
      continue;
    }
    const counts = doneOf(job.done, job.total, f);
    const locales = (job.locales || []).join(", ");
    const progress = job.state === "paused" ? t("{counts} written", { counts }) : counts;
    // A helper job has done and total too, so it gets the same progress row as a window run.
    const bar = barRow(job.done, job.total, f);
    rows.push({ id: `job:${job.job_id}`, source: "helper", phase: job.state === "paused" ? "paused" : "running",
      label: job.state === "paused" ? t("Paused") : t("Background"),
      description: [job.project, locales, progress].filter(Boolean).join(" · "), ...(bar ? { bar } : {}),
      tooltip: [t("The background helper's translation of {project}", { project: job.project }), locales,
        job.updated_at ? t("Last change {time}", { time: f.time(job.updated_at) }) : ""].filter(Boolean).join("\n"),
      // W7: the click opens the home, whose run panel lists the job with Pause, Resume, Stop and Run Next (it opened
      // the status menu, a passing list).
      jobId: job.job_id, tab: "translate" });
  }
  return rows;
}

/**
 * The background helper's job translating one of the named projects right now, or null (UX redesign W6). The helper
 * names a job's project by its name in the tool's project list, which is not always the folder's name, so the
 * caller passes every name the project goes by; case is ignored, as Windows folder names ignore it.
 */
export function helperJobOn(doc: StatusDoc | null, names: readonly (string | null | undefined)[]): JobRow | null {
  const wanted = new Set(names.filter((n): n is string => !!n && !!n.trim()).map((n) => n.trim().toLowerCase()));
  // No project named: no job can be on it.
  if (!wanted.size) {
    return null;
  }
  // Only a running job holds a model; a queued or paused one waits and is in nobody's way.
  return (doc?.jobs || []).find((j) => j.state === "running" && wanted.has(String(j.project || "").toLowerCase())) ?? null;
}

/** Job states that are over; such jobs are not listed. Same set as services/cancelStuck.ts. */
const OVER = new Set(["done", "failed", "stopped"]);

/** The background helper: its state, the model it holds, and its open jobs. */
export function helperRows(doc: StatusDoc | null, f: Format): RunningRow[] {
  const { t } = f;
  // No answer from the helper is neutral information: nothing runs in the background then.
  if (!doc) {
    return [{ group: "helper", id: "helper", icon: "circle-outline", label: t("Background helper: not running"),
      detail: t("Nothing is queued or translating in the background.") }];
  }
  const d = doc.daemon;
  const current = d.current;
  const state: Record<string, string> = {
    idle: t("Background helper: idle"), waiting: t("Background helper: waiting to start a job"),
    translating: t("Background helper: translating"), paused: t("Background helper: paused"),
    error: t("Background helper: stopped by an error"),
  };
  const rows: RunningRow[] = [{ group: "helper", id: "helper", icon: d.state === "translating" ? "loading~spin" : "server-process",
    label: state[d.state] || t("Background helper: {state}", { state: d.state }),
    description: current ? `${current.project} (${current.locale})` : undefined,
    // The model is named only while the helper holds one; idle helpers hold none.
    detail: d.model ? t("Model in use: {model}", { model: d.model }) : t("No model loaded by the helper."),
    model: d.state === "translating",
    open: { command: "saropaTranslate.statusMenu" } }];
  for (const job of (doc.jobs || []).filter((j) => !OVER.has(j.state))) {
    rows.push(jobRow(job, f));
  }
  return rows;
}

/** One open helper job: project, languages, state and done of total. */
function jobRow(job: JobRow, f: Format): RunningRow {
  const { t } = f;
  const words: Record<string, string> = { queued: t("Waiting in the queue"), running: t("Translating"), paused: t("Paused") };
  const what = words[job.state] || job.state;
  const locales = (job.locales || []).join(", ");
  return { group: "helper", id: `job:${job.job_id}`, icon: job.state === "running" ? "loading~spin" : job.state === "paused" ? "debug-pause" : "clock",
    label: t("{state}: {done} of {total} texts", { state: what, done: f.number(job.done), total: f.number(job.total) }),
    description: locales ? `${job.project} (${locales})` : job.project,
    detail: job.updated_at ? t("Last change {time}", { time: f.time(job.updated_at) }) : undefined,
    model: job.state === "running", open: { command: "saropaTranslate.statusMenu" } };
}

// ---- processes on this PC ---------------------------------------------------------------

/** One process as the operating system reports it. */
export interface ProcessInfo {
  pid: number;
  ppid: number;
  name: string;
  /** ISO start time. */
  start: string;
  cmd: string;
}

/** Split a Windows command line into its words; a quoted part is one word. */
export function words(cmd: string): string[] {
  const out: string[] = [];
  const re = /"([^"]*)"|(\S+)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(cmd)) !== null) {
    out.push(m[1] ?? m[2]);
  }
  return out;
}

/** The last part of a path, so a row names "contacts", not the whole folder path. */
function base(p: string): string {
  const parts = p.replace(/[\\/]+$/, "").split(/[\\/]/);
  return parts[parts.length - 1] || p;
}

/** The words after translate.py, or null when the process is not the tool. */
function toolArgs(cmd: string): string[] | null {
  const w = words(cmd);
  const at = w.findIndex((x) => /(^|[\\/])translate\.py$/i.test(x));
  return at < 0 ? null : w.slice(at + 1);
}

/** Second words that name an act, not a project ("daemon serve"). */
const VERBS = new Set(["serve", "list", "show", "status", "start", "stop"]);

/** The actions of `levels`, the word before its project; not in VERBS, so other commands keep such names. */
const LEVEL_ACTIONS = new Set(["list", "detect", "preview", "queue", "clear", "approve", "reject", "block", "unblock"]);

/**
 * True when a flag that makes a command write is given, whole or shortened: the tool accepts a shortened
 * flag ("--ap" for "--apply"), and a missed one would label a writing command as changing nothing.
 * `shortest` is the shortest spelling the tool cannot confuse with another flag. Flags that make a command
 * harmless (--dry-run, --preview) are matched whole only, so a doubt always falls on the writing label.
 */
function writeFlag(args: string[], full: string, shortest: number): boolean {
  return args.some((a) => a.length >= shortest && full.startsWith(a));
}

/**
 * `levels` reads, counts or writes depending on its action and --apply. The command's name is a word banned
 * on screens (style guide 3.3): say "review states".
 */
function reviewStatesPurpose(args: string[], t: Translate): string {
  const action = args.find((a) => LEVEL_ACTIONS.has(a));
  // Only --apply writes; without it every action is a dry run.
  if (writeFlag(args, "--apply", 4)) {
    // clear removes translated values from the project, more than a state change, so it is named.
    if (action === "clear") {
      return t("Removing translations");
    }
    return action === "detect" ? t("Marking translations whose English changed") : t("Changing review states");
  }
  return !action || action === "list" || action === "preview" ? t("Reading review states (changes nothing)")
    : t("Counting review state changes (changes nothing)");
}

/**
 * What one tool command is for, in plain words, and whether it translates with a model. "(changes nothing)"
 * is said only of a command line that cannot write anything.
 */
function toolPurpose(args: string[], t: Translate): { label: string; model: boolean } {
  const [sub = ""] = args;
  const flag = (f: string) => args.includes(f);
  switch (sub) {
    case "daemon": return { label: t("Background helper"), model: false };
    // No "changes nothing": the check saves its result in the tool's data folder.
    case "health": return { label: t("Checking project texts"), model: false };
    // A dry run counts what a run would do; only a real run sends texts to a model. "translate" is its other name.
    case "run":
    case "translate": return flag("--dry-run") ? { label: t("Counting texts to translate (changes nothing)"), model: false }
      : { label: t("Translating"), model: true };
    case "repair": return flag("--preview") ? { label: t("Looking for safe repairs (changes nothing)"), model: false }
      : { label: t("Repairing texts"), model: false };
    // --readme rewrites the project's README unless it is only previewed.
    case "coverage_report": return writeFlag(args, "--readme", 3) && !flag("--preview")
      ? { label: t("Writing the coverage table into the README"), model: false }
      : { label: t("Reading the coverage report (changes nothing)"), model: false };
    case "levels": return { label: reviewStatesPurpose(args, t), model: false };
    // No "changes nothing" here: one of its options rewrites the saved baseline.
    case "catalog_check": return { label: t("Checking the text list"), model: false };
    case "mcp": return { label: t("Assistant connection"), model: false };
    default: return { label: t("Tool command: {name}", { name: sub || "?" }), model: false };
  }
}

/** The project a tool command works on: the first word after it that is neither a flag, a flag's value nor an act. */
function toolProject(args: string[]): string {
  for (let i = 1; i < args.length; i++) {
    const a = args[i];
    // A flag is skipped; "--project <folder>" names the project itself.
    if (a.startsWith("-")) {
      if (a === "--project" && args[i + 1]) {
        return base(args[i + 1]);
      }
      continue;
    }
    // A value right after a flag that takes one ("--format json") is not a project.
    if (args[i - 1]?.startsWith("--") && args[i - 1] !== "--project" && !/[\\/]/.test(a)) {
      continue;
    }
    // "levels queue contacts": the action comes first and is not the project.
    if (!VERBS.has(a) && !(args[0] === "levels" && i === 1 && LEVEL_ACTIONS.has(a))) {
      return base(a);
    }
  }
  return "";
}

/** Which copy of the tool runs: an installed extension version, or a folder (a checkout). */
function toolCopy(cmd: string, t: Translate): string {
  const version = /saropa-translate-(\d+\.\d+\.\d+)/i.exec(cmd);
  if (version) {
    return t("Tool version {version}", { version: version[1] });
  }
  const w = words(cmd);
  const script = w.find((x) => /(^|[\\/])translate\.py$/i.test(x)) || "";
  // A checkout runs scripts/translate.py; its folder is the one above scripts.
  const folder = script.replace(/[\\/]scripts[\\/]translate\.py$/i, "");
  return folder && folder !== script ? t("Tool folder {folder}", { folder }) : "";
}

/**
 * The tool's and the models' processes as rows. A launcher (py.exe) whose child runs the same command is
 * dropped, so each command is listed once. Ollama's tray app is not work and is left out.
 */
export function processRows(list: readonly ProcessInfo[], f: Format): RunningRow[] {
  const { t } = f;
  const tail = (p: ProcessInfo) => (toolArgs(p.cmd) || []).join(" ");
  // The launcher's child carries the same words; keeping the child keeps the real worker's start time.
  const launcher = (p: ProcessInfo) => list.some((q) => q.ppid === p.pid && q.pid !== p.pid && tail(q) === tail(p) && tail(p) !== "");
  const rows: RunningRow[] = [];
  for (const p of list.filter((x) => !launcher(x))) {
    const ms = since(p.start, f.nowMs);
    const when = [started(p.start, f), ms === null ? "" : spent(ms)].filter(Boolean).join(" · ");
    const args = toolArgs(p.cmd);
    if (args) {
      const purpose = toolPurpose(args, t);
      rows.push({ group: "processes", id: `pid:${p.pid}`, icon: purpose.model ? "loading~spin" : "terminal", label: purpose.label,
        description: toolProject(args) || undefined,
        detail: [when, toolCopy(p.cmd, t), t("Process {pid}", { pid: p.pid })].filter(Boolean).join(" · "), model: purpose.model });
      continue;
    }
    const name = p.name.toLowerCase();
    // Ollama's tray app only starts the server; it is not work of its own.
    if (name.startsWith("ollama app")) {
      continue;
    }
    if (name.startsWith("ollama")) {
      const w = words(p.cmd).map((x) => x.toLowerCase());
      // "serve" waits for requests; a "runner" (or "run") process is a model loaded and at work.
      const runner = w.includes("runner") || w.includes("run");
      rows.push({ group: "processes", id: `pid:${p.pid}`, icon: runner ? "loading~spin" : "server-process",
        label: runner ? t("Ollama model loaded") : t("Ollama server (no model loaded by this process)"),
        detail: [when, t("Process {pid}", { pid: p.pid })].filter(Boolean).join(" · "), model: runner });
      continue;
    }
    // Any other Python process listed by the reader is an NLLB model at work (it matches only those).
    if (/nllb|ctranslate2/i.test(p.cmd)) {
      rows.push({ group: "processes", id: `pid:${p.pid}`, icon: "loading~spin", label: t("NLLB model at work"),
        detail: [when, t("Process {pid}", { pid: p.pid })].filter(Boolean).join(" · "), model: true });
    }
  }
  return rows;
}

/** Parse the JSON the process reader prints: one object or a list; anything else is no processes. */
export function parseProcesses(json: string): ProcessInfo[] {
  let raw: unknown;
  try {
    raw = JSON.parse(json);
  } catch {
    // An empty answer (no matching process) or a broken one lists nothing rather than failing the list.
    return [];
  }
  const list = Array.isArray(raw) ? raw : raw && typeof raw === "object" ? [raw] : [];
  return list.flatMap((x) => {
    const o = x as Record<string, unknown>;
    // Only well-formed rows are kept; the reader's output is outside this extension's control.
    return typeof o.pid === "number" && typeof o.cmd === "string"
      ? [{ pid: o.pid, ppid: typeof o.ppid === "number" ? o.ppid : 0, name: String(o.name || ""), start: String(o.start || ""), cmd: o.cmd }]
      : [];
  });
}

/**
 * The top line: does any model or translation run? That is the question the list answers first.
 *
 * Fix (review): it used to count the rows marked as model work, but one translation shows as several rows
 * (the helper's state and its running job; a window's run and its process under "on this PC"), so one run
 * read as "2" or "3". The line now answers yes or no; the rows below say what runs.
 */
export function summaryLine(rows: readonly RunningRow[], t: Translate): string {
  return rows.some((r) => r.model) ? t("A model or translation is running.") : t("No model or translation is running.");
}
