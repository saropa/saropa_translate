/*
 * Translate > Activity (plans/history/2026.12/2026.12.13/activity_page_and_queue.md section 3): the one place that says what the tool is doing,
 * will do and did today. Owner: "it is massively confusing to see what is running - screens jump around, so many
 * progress bars, no queueing".
 *
 * It reads two sources until every job kind has moved into the background helper's one queue (Steps 5 to 8):
 *   - this window's runs from the run service, every screen's (ctx.allRuns: running, paused and the newest ended one);
 *   - the background helper's jobs.v2 status (ctx.jobs and ctx.endedJobs: queued, running, paused, ended).
 * Both become one list of ActivityItem rows: Now (running), Waiting (in run order, with why), Finished today. A row's
 * log is read beside the list (the selected row, else the running one), its newest part first, with new lines asked
 * for every 2 seconds while it runs ("tail"), as Check > Logs does.
 *
 * Controls. A window run's Pause, Pause After {language}, Stop and Resume go straight from the screen to the run
 * service (the frame's stop, pause and resume messages carry the run id). A helper job's Run Now, Run Next, Move Up,
 * Move Down, Remove, Pause, Resume and Cancel, and Resume Line, go through ctx.jobAction to the helper (jobs.* actions). The screen
 * names a row by its id only; a log is opened through ctx.ref, never a path from the screen.
 *
 * No vscode import: the controller is tested without VS Code.
 */
import { behindOf, placeOf } from "../../jobBehind";
import * as fs from "fs";
import * as path from "path";
import { describeLog, findLogs, readFrom } from "../../logFile";
import { processRows } from "../../running";
import { JobRow } from "../../types";
import { nothingSet } from "../../services/afterRunAuto";
import { FIX_LISTS_KEY_PREFIX, FixListsData, isFixLists } from "../../causes";
import { settleLanguageLists } from "../languageLists";
import { RunState } from "../protocol";
import { JobFailure, TabContext, TabController } from "../tab";
import { FilesView, fileOp, filesView, processLogs } from "./activityFiles";
import { ProjectCheck } from "../../checks/types";
import { languageName, projectArg } from "./overview";
import { jobSkipped, runArgs } from "./translate";

/** Most characters of one log kept for the screen; a long log keeps its newest part (the same cap as Logs). */
export const KEEP_TEXT = 256 * 1024;
/** Finished rows shown before the fold (plan section 3: "folded after the first five"). */
export const FINISHED_SHOWN = 5;
/** Longest row id accepted from the screen ("run:" or "job:" and an id). */
const MAX_ID = 120;
/** Helper job states, as daemon/status.py names them. */
const ENDED = new Set(["done", "failed", "stopped"]);

/** Helper job kinds that offer no Pause while they run (Activity plan 5.4: no clean stop point). */
// A model download continues from its part file (Ollama pull and the llama.cpp download both do), so it keeps Pause;
// an install, a program move or a removal has no point to continue from.
const NO_PAUSE_KINDS = new Set(["compare", "speed_test", "trial", "meaning_check", "after_run", "install_engine", "remove_model",
  // A file change and a regional adapt have no point to continue from; while they wait they are moved or removed.
  "change", "adapt"]);

/**
 * Who started (or, for a job still waiting, added) a row (plan section 3: "who started it and how"). "background" is
 * a setting the person turned on; "unknown" is a row whose helper does not say, so the screen words nothing.
 */
export type StartedBy = "click" | "terminal" | "background" | "agent" | "unknown";

/** One job or run as the Activity list draws it. */
export interface ActivityItem {
  /** "run:<run id>" for a window run, "job:<job id>" for a helper job: the screen's handle for the row. */
  id: string;
  source: "window" | "helper";
  /** The run id (window) or job id (helper) the row's controls name. */
  ref: string;
  /** The job's name in plain words ("Translate 3 languages", "Compare Models"). */
  label: string;
  project: string | null;
  startedBy: StartedBy;
  state: "running" | "queued" | "paused" | "done" | "failed" | "stopped";
  /**
   * Why a waiting row waits, as a code the screen words ("next", "paused", "consent", "held", "line_held",
   * "background", "overnight", "ahead", or "reason" for the helper's own sentence in `reason`).
   */
  why: string | null;
  /** The helper's sentence for why the job at the head of the line has not started; null otherwise. */
  reason: string | null;
  done: number | null;
  total: number | null;
  /** The text under way: "German: appTitle", or the step's words. */
  item: string | null;
  startedAt: string | null;
  endedAt: string | null;
  /** The measured pace: per minute and the expected end (ISO); null while measuring (style guide 6.2). */
  pace: { perMinute: number; unit: "words" | "texts"; endsAt: string | null } | null;
  /** True for a translation (pace and "Measuring speed..." apply; Pause After {language} may apply). */
  translation: boolean;
  /** The controls the row offers, in order. */
  actions: string[];
  /** A finished row's one-line verdict or a failure's cause, as the run or job said it. */
  verdict: string | null;
  /** The token that opens the row's log (ctx.ref), or null when it has none. */
  logRef: string | null;
  /**
   * True when the row had a log file and it is no longer on disk (removed or moved). The row then has no Open Log and
   * says so in place; `logsLeft` lists the logs that remain.
   */
  logGone: boolean;
  /** The newest logs still on disk (only on a row whose own log is gone), each opened by its token. */
  logsLeft: LogLeft[];
  /** Place in the line (0 is next), for a waiting helper job. */
  position: number | null;
  /** Place in the order waiting jobs will really run; the list is sorted by it. */
  order: number | null;
  /** The line positions Move Up and Move Down send; absent where the row offers no such button. */
  moveTo?: { up?: number; down?: number; front?: number };
  /**
   * Who is ahead of a queued helper job: the project that runs now (null when unnamed) and how many jobs run first.
   * Null when nothing is ahead or the row does not queue. Same count as the run bar's "queued behind".
   */
  behind: { project: string | null; ahead: number } | null;
  /**
   * A helper job's own note, from the home's old "Also running" (Activity plan surface 8): languages it left out with
   * where their fix is, or the last attempt's cause and when it tries again by itself. Null when it has none.
   */
  note: string | null;
  /** The one-click token of Fix and Translate (languages left out over a language list), or null without that button. */
  fixToken: string | null;
  /** The note's level: attention while a language is left out, else neutral information. */
  noteLevel: "attention" | "neutral";
}

/** One log that remains on disk, listed under a row whose own log is gone. */
export interface LogLeft {
  /** What ran, as the log's header says it. */
  label: string;
  /** Start time (ISO) or the file's write time. */
  at: string;
  /** The open token (ctx.ref): the screen never names a path. */
  ref: string;
}

/** Most remaining logs listed under a row; the Logs tab holds the rest. */
export const MAX_LOGS_LEFT = 10;

/** The selected row's log beside the list. */
export interface ActivityLog {
  id: string;
  label: string;
  text: string;
  cut: boolean;
  /** True while the row runs: the screen asks for new lines and follows them while scrolled to the end. */
  live: boolean;
  ref: string;
}

/** The tab's whole view model. */
export interface ActivityView {
  now: ActivityItem[];
  waiting: ActivityItem[];
  finished: ActivityItem[];
  /** Finished rows beyond FINISHED_SHOWN today: they stay in the fold. */
  finishedMore: number;
  /** Those rows themselves, drawn in a fold under Finished so nothing sends the person to the Logs tab. */
  finishedRest: ActivityItem[];
  /** The background helper: whether it answers, and whether its line waits for Resume Line after it stopped. */
  helper: { known: boolean; held: boolean };
  /** The translation memory line: null while the helper reports none (not running, or older than the field). */
  memory: MemoryLine | null;
  log: ActivityLog | null;
  /**
   * "Also on this PC" (plan section 3, item 6): the Saropa processes the operating system lists (the tool, Ollama,
   * NLLB), as last read; null until the fold asks for a read. Neutral information, no controls.
   */
  others: { rows: OtherRow[]; reading: boolean } | null;
  /** The last click that changed less than asked: "gone" (the row ended or left), "no_log" (it wrote none). */
  note: "gone" | "no_log" | null;
  /** Where the logs and the all-projects settings files are; listed whether or not anything runs. */
  files: FilesView;
}

/** The translation memory as the screen words it. */
export interface MemoryLine {
  /** One of MEMORY_STATES; "unknown" for a word this window does not know (a newer helper). */
  state: string;
  /** The helper's technical reason, shown under the line; null when ready or when there is none. */
  reason: string | null;
  /** Saved translations waiting to be sent to the memory. */
  queued: number;
}

/** The memory states the screen has words for (hub.memory.tm_process.STATES). */
export const MEMORY_STATES = ["unavailable", "stopped", "starting", "ready", "refused", "writes_stopped", "failed"];

/** The longest reason shown; the helper's own messages are one line, so more is cut. */
const MAX_REASON = 300;

/** The memory line from the helper's status document, or null when the document has no usable memory block. */
export function memoryLine(block: unknown): MemoryLine | null {
  // The status file is written by another process: every field is checked before use.
  if (!block || typeof block !== "object") {
    return null;
  }
  const b = block as { state?: unknown; reason?: unknown; queued?: unknown };
  if (typeof b.state !== "string") {
    return null;
  }
  const state = MEMORY_STATES.includes(b.state) ? b.state : "unknown";
  // A ready memory needs no reason; elsewhere a reason string is kept, cut to one readable length.
  const reason = state !== "ready" && typeof b.reason === "string" && b.reason.trim() ? b.reason.trim().slice(0, MAX_REASON) : null;
  // Only a whole number of zero or more is a count.
  const queued = typeof b.queued === "number" && Number.isInteger(b.queued) && b.queued > 0 ? b.queued : 0;
  return { state, reason, queued };
}

/** One process on this PC in the "Also on this PC" fold. */
export interface OtherRow {
  id: string;
  label: string;
  project: string | null;
  detail: string | null;
  /** True for a model or translation at work (a spinner icon), false for a server or helper waiting. */
  model: boolean;
  /** The token that opens the log this process writes, or null when it writes none. */
  logRef: string | null;
}

/** The processes as last read, in ctx.memory: each with its log's path (the token is made per view). */
interface Others {
  rows: (Omit<OtherRow, "logRef"> & { log: string | null })[];
  reading: boolean;
}

/** The kept processes as the screen gets them: a log still on disk becomes an open token, a removed one none. */
function othersView(ctx: TabContext): ActivityView["others"] {
  const others = ctx.memory.others as Others | undefined;
  if (!others) {
    return null;
  }
  return { reading: others.reading,
    rows: others.rows.map(({ log, ...row }) => ({ ...row, logRef: log && fs.existsSync(log) ? ctx.ref(log) : null })) };
}

/** The chosen row's log as last read, in ctx.memory. */
interface Shown {
  id: string;
  path: string;
  text: string;
  next: number;
  cut: boolean;
}

/** The start of today in this PC's zone, as epoch ms: "Finished today" keeps rows that ended after it. */
function todayStart(nowMs: number): number {
  const d = new Date(nowMs);
  d.setHours(0, 0, 0, 0);
  return d.getTime();
}

/** A row of one window run (the run service's RunState). */
function fromRun(run: RunState, ctx: TabContext, logsOf: () => LogLeft[]): ActivityItem {
  const state = run.phase === "running" ? "running" : run.phase === "paused" ? "paused" : run.phase;
  // The run's log file, checked once per state build (a cheap stat): a file that is gone gets no Open Log link.
  const file = ctx.runLog?.(run.id) ?? null;
  const logGone = !!file && !fs.existsSync(file);
  const translation = !!run.pausable;
  const actions: string[] = [];
  if (state === "running") {
    // Pause only where the run stops cleanly (a translation or redo); Pause After {language} only with another to go.
    if (translation) {
      actions.push("pause");
      if ((run.languages ?? 0) > 1) {
        actions.push("pauseAfter");
      }
    }
    actions.push("stop");
  } else if (state === "paused") {
    actions.push("resume", "stop");
  }
  // Open Log only where it can open: never for a log that is gone, and never for an ended run that wrote none
  // (a click on it could only fail). A run still going may not have opened its log yet, so it keeps the button.
  if (!logGone && (file || state === "running" || state === "paused")) {
    actions.push("openLog");
  }
  // The speed the run service measured (texts and words over working time): no figure until it has one.
  const speed = state === "running" ? run.speed : undefined;
  const perMinute = speed && speed.ms > 0 ? (speed.words > 0 ? speed.words : speed.texts) * 60_000 / speed.ms : 0;
  const left = run.total !== undefined && run.done !== undefined ? Math.max(run.total - run.done, 0) : null;
  const textsPerMs = speed && speed.ms > 0 && speed.texts > 0 ? speed.texts / speed.ms : 0;
  const endsAt = left !== null && textsPerMs > 0 ? new Date(Date.now() + left / textsPerMs).toISOString() : null;
  return {
    id: `run:${run.id}`, source: "window", ref: run.id, label: run.label, project: null,
    startedBy: run.auto ? "background" : "click", state, why: state === "paused" ? "paused" : null, reason: null,
    done: run.done ?? null, total: run.total ?? null,
    item: run.text && run.textLanguage ? `${run.textLanguage}: ${run.text}` : run.step ?? null,
    startedAt: run.startedAt ?? null, endedAt: run.endedAt ?? null,
    pace: perMinute > 0 ? { perMinute: Math.round(perMinute), unit: speed!.words > 0 ? "words" : "texts", endsAt } : null,
    translation, actions, verdict: run.summary ?? null, logRef: null, logGone, logsLeft: logGone ? logsOf() : [],
    position: null, order: null, behind: null, note: null, fixToken: null, noteLevel: "neutral",
  };
}

/** Who queued a helper job, from its go-ahead (jobs.v2) or, for an older helper, its agent label. */
function startedByOf(job: JobRow): StartedBy {
  if (job.agent) {
    return "agent";
  }
  const by = job.consent?.by;
  if (by === "click" || by === "terminal" || by === "agent") {
    return by;
  }
  // A switch or schedule the person turned on. No record at all (an older helper) says nothing about who.
  return by === "schedule" ? "background" : "unknown";
}

/** The helper's reason as one sentence: capitalized and ended with a period (it sends fragments). */
function sentence(text: string | null | undefined): string | null {
  const plain = String(text ?? "").replace(/\s+/g, " ").trim();
  if (!plain) {
    return null;
  }
  const first = plain.charAt(0).toLocaleUpperCase() + plain.slice(1);
  return /[.!?]$/.test(first) ? first : `${first}.`;
}

/**
 * Why a queued job has not started. The order is what actually stops it: a child job with no go-ahead, then the
 * held line (nothing runs), then the helper's own reason, then the window it waits for, else its place in line.
 */
function queuedWhy(job: JobRow, first: boolean, open: readonly JobRow[]): string {
  // Fix: a strings job from an older helper also has a null consent, but the helper never holds it for a go-ahead
  // (daemon/service.py gates only child jobs), so it must not be told it waits for one.
  if (job.consent === null && (job.kind ?? "strings") !== "strings") {
    return "consent";
  }
  if (open.some((j) => j.state === "paused" && j.reason === "helper_closed")) {
    return "line_held";
  }
  if (sentence(job.reason_text)) {
    return "reason";
  }
  // It is listed above a job that was added before it, so the card says why.
  if (job.goes_ahead) {
    return "ahead";
  }
  if (!job.run_now && job.window === "idle") {
    return "background";
  }
  if (!job.run_now && job.window === "overnight") {
    return "overnight";
  }
  // An older helper's row with no window and no go-ahead record is an idle job.
  if (!job.window && job.consent === undefined && !job.agent) {
    return "background";
  }
  return first ? "next" : "later";
}

/** True while a job waits out an engine failure's back-off (it runs after the jobs that can start). */
function retrying(job: JobRow): boolean {
  return !job.run_now && !!job.retry_at && Date.parse(job.retry_at) > Date.now();
}

/**
 * The line positions Move Up and Move Down would send. A move is offered only where it changes the run order: the
 * neighbor in run order must be on that side in the line too, and of the same kind (a click passing a blocked job, a
 * job that can start in turn, a job waiting to try again). A paused row moves past any neighbor.
 */
function movesOf(job: JobRow, open: readonly JobRow[]): { up?: number; down?: number } {
  const listed = open.filter((j) => j.state === "queued" || j.state === "paused")
    .sort((a, b) => (placeOf(a) ?? 0) - (placeOf(b) ?? 0));
  const k = listed.findIndex((j) => j.job_id === job.job_id);
  const at = job.position ?? 0;
  const kind = (j: JobRow): number => j.goes_ahead ? 0 : retrying(j) ? 2 : 1;
  const swaps = (other: JobRow | undefined): other is JobRow => !!other
    && (job.state === "paused" || other.state === "paused" || kind(other) === kind(job));
  const before = listed[k - 1];
  const after = listed[k + 1];
  return {
    ...(swaps(before) && (before.position ?? 0) < at ? { up: before.position ?? 0 } : {}),
    ...(swaps(after) && (after.position ?? 0) > at ? { down: after.position ?? 0 } : {}),
  };
}

/**
 * A waiting job's buttons that change something: Run Now where it skips the wait (an idle PC, a window, a back-off or
 * the reason the helper gives on the card), else Run Next where it is not already next; Move Up and Move Down only
 * where they change the order.
 */
function waitingControls(job: JobRow, state: "queued" | "paused", why: string | null, first: boolean,
  moves: { up?: number; down?: number }): string[] {
  const actions: string[] = [];
  if (state === "paused") {
    actions.push("resume");
  } else if (why !== "consent" && why !== "line_held") {
    // Neither would start a job the helper holds for a go-ahead or behind a held line.
    // Run Now is not offered where the helper says it cannot clear the wait (memory, graphics card, engine...):
    // the click would change nothing. An older helper does not say (undefined), so the button stays.
    const stuck = job.run_now_helps === false;
    const waits = (!!job.window && job.window !== "now") || why === "reason" || retrying(job);
    if (!job.run_now && !stuck && waits) {
      actions.push("runNow");
    } else if (!first && !(stuck && why === "reason")) {
      // Run Next only reorders, so it stays on a later row that could not start yet; not on the card giving the wait.
      actions.push("runNext");
    }
  }
  if (moves.up !== undefined) {
    actions.push("up");
  }
  if (moves.down !== undefined) {
    actions.push("down");
  }
  actions.push("remove");
  return actions;
}

/** The languages a job left out because the tool could not add them to a language list, each once. */
function leftOverLists(job: JobRow): string[] {
  const rows = Array.isArray(job.skipped) ? job.skipped : [];
  return [...new Set(rows.filter((r) => r?.code === "locale_not_registered" && typeof r.locale === "string").map((r) => r.locale))];
}

/** True when the job belongs to the project open in this window, the only one whose settings a click here may change. */
function ofOpenProject(ctx: TabContext, job: JobRow): boolean {
  if (!ctx.project || !job.project) {
    return false;
  }
  const check = ctx.check<ProjectCheck>("project");
  const data = check ? (check.ok ? check.data : check.lastGood?.data ?? null) : null;
  // The registered name once the check has read it; the folder name before that.
  const name = data?.project?.registered && data.project.name ? data.project.name : ctx.project.name;
  return name.toLowerCase() === job.project.toLowerCase();
}

/** The jobs whose left-out languages were fixed in this window, so their rows say so instead of warning again. */
function fixedJobs(ctx: TabContext): Set<string> {
  const held = ctx.memory.listsFixed as Set<string> | undefined;
  const set = held ?? new Set<string>();
  ctx.memory.listsFixed = set;
  return set;
}

/** Fix and Translate on a job's row: settle the language lists, then queue the left-out languages as a new job. */
async function fixLists(ctx: TabContext, data: FixListsData): Promise<void> {
  const done = await settleLanguageLists(ctx);
  if (!done.ok) {
    if (!done.stopped) {
      ctx.notice?.(done.line || "");
    }
    ctx.refresh();
    return;
  }
  const fixed = fixedJobs(ctx);
  if (data.jobId) {
    fixed.add(data.jobId);
  }
  // Drawn before the run, whose promise ends only with the translation.
  ctx.refresh();
  const check = ctx.check<ProjectCheck>("project");
  const project = projectArg(check ? (check.ok ? check.data : check.lastGood?.data ?? null) : null, ctx);
  const outcome = await ctx.run({ label: ctx.t("Translating"), script: "translate", args: runArgs(project, data.locales, { keys: [] }),
    ownerGo: true, repeat: "confirm", writesProject: true, writesLocales: "args", log: "always", itemName: (item) => languageName(ctx, item) });
  // A start that never ran left the languages out still: the row offers the button again beside the run bar's reason.
  if (data.jobId && (outcome.reason === "busy" || outcome.reason === "no_tool" || outcome.reason === "disabled")) {
    fixed.delete(data.jobId);
  }
  ctx.refresh();
}

/** A row of one background helper job (jobs.v2, or an older helper's jobs.v1). */
function fromJob(job: JobRow, ctx: TabContext, first: boolean, logsOf: () => LogLeft[], open: readonly JobRow[]): ActivityItem {
  // A job's log that is no longer on disk: no Open Log link, the row says so in place (see fromRun).
  const logGone = !!job.log && !fs.existsSync(job.log);
  const state = (["running", "queued", "paused", "done", "failed", "stopped"].includes(job.state) ? job.state : "queued") as ActivityItem["state"];
  const kind = job.kind ?? "strings";
  const translation = kind === "strings" || kind === "translate" || kind === "redo";
  const progress = job.progress ?? null;
  const done = progress ? progress.done : job.done + job.failed;
  const total = progress ? progress.total : job.total;
  const actions: string[] = [];
  if (state === "running") {
    // The helper stops a translation cleanly at a pause; a download stops and starts its step again on resume. A
    // compare, speed test, trial or meaning check has no clean stop point: Stop only (plan 5.4).
    if (!NO_PAUSE_KINDS.has(kind)) {
      actions.push("pause");
    }
    if (kind === "translate" || kind === "redo") {
      actions.push("pauseAfter");
    }
    actions.push("cancel");
    // Force Stop: the abrupt, per-job end for a job that does not respond to Pause or Cancel in time.
    actions.push("forceStop");
  }
  // Why it waits: paused by the person or the helper's stop, else queuedWhy. A force-stopped job says what was ended
  // and what happens to the string in flight (why.forced), in the card.
  const why = state === "paused" ? (job.reason === "helper_closed" ? "held" : job.reason === "force_stopped" ? "forced" : "paused")
    : state === "queued" ? queuedWhy(job, first, open) : null;
  // A job not running offers no Pause and no Cancel: it is removed from the line.
  const waits = state === "queued" || state === "paused";
  const moves = waits ? movesOf(job, open) : {};
  if (waits) {
    actions.push(...waitingControls(job, state, why, first, moves));
  }
  if (job.log && !logGone) {
    actions.push("openLog");
  }
  const item = progress?.item ? [progress.item.text, progress.item.key].filter(Boolean).join(": ") || null : null;
  const pace = state === "running" && progress?.pace ? { perMinute: Math.round(progress.pace.per_minute), unit: "texts" as const,
    endsAt: progress.pace.ends_at } : null;
  const result = job.result as { verdict?: string } | null | undefined;
  // Languages left out or fixed, each named as the language table names it; else why a waiting job last stopped.
  const left = leftOverLists(job);
  const here = left.length > 0 && ofOpenProject(ctx, job);
  const skipped = fixedJobs(ctx).has(job.job_id)
    ? ctx.t("Fixed. {languages} will be translated in a new job.", { languages: left.map((l) => languageName(ctx, l)).join(", ") })
    : jobSkipped(ctx, job, (locale) => languageName(ctx, locale), here);
  const fixToken = here && !fixedJobs(ctx).has(job.job_id) && ctx.oneClick
    ? ctx.oneClick(FIX_LISTS_KEY_PREFIX + job.job_id, { kind: "fixLists", locales: left, jobId: job.job_id } satisfies FixListsData) : null;
  if (fixToken) {
    actions.unshift("fixLists");
  }
  const cause = state !== "failed" && typeof job.cause === "string" ? job.cause.replace(/\s+/g, " ").trim() : "";
  const retry = job.retry_at ? new Date(job.retry_at) : null;
  const tried = !cause ? null : retry && !Number.isNaN(retry.getTime())
    ? ctx.t("Tries again by itself at {time}. Last attempt: {cause}", { cause, time: retry.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) })
    : ctx.t("Last attempt: {cause}", { cause });
  return {
    id: `job:${job.job_id}`, source: "helper", ref: job.job_id,
    label: job.label || "", project: job.project || null, startedBy: startedByOf(job), state, why,
    reason: why === "reason" ? sentence(job.reason_text) : null,
    done, total, item, startedAt: job.started_at ?? null, endedAt: ENDED.has(state) ? job.updated_at ?? null : null,
    pace, translation, actions,
    verdict: state === "failed" ? job.cause ?? null : result?.verdict ?? null,
    logRef: job.log && !logGone ? ctx.ref(job.log) : null, logGone, logsLeft: logGone ? logsOf() : [], position: waits ? job.position ?? null : null,
    order: waits ? placeOf(job) ?? null : null,
    // A job Run Now cannot start is only moved first by Run Next: the run_now action would also drop its waits.
    moveTo: job.run_now_helps === false ? { ...moves, front: 0 } : moves,
    // Only a queued row says who is ahead; behindOf is the run bar's own count (jobBehind.ts), so both word it alike.
    behind: state === "queued" ? behindOf(job, open) : null,
    note: [skipped, tried].filter(Boolean).join(" ") || null, fixToken,
    noteLevel: job.skipped?.length && !fixedJobs(ctx).has(job.job_id) ? "attention" : "neutral",
  };
}

/**
 * The newest logs still on disk (the same folders the Logs tab reads), each with its open token. Listed under a row whose
 * own log is gone, so the person sees what remains without leaving the row. A read that fails lists none.
 */
function remainingLogs(ctx: TabContext): LogLeft[] {
  try {
    return findLogs(ctx.logFolders?.() ?? [], MAX_LOGS_LEFT).map((file) => {
      const info = describeLog(file);
      return { label: info.what, at: info.at, ref: ctx.ref(file) };
    });
  } catch (err) {
    ctx.log?.(`activity: listing the remaining logs failed: ${String((err as Error)?.message || err)}`);
    return [];
  }
}

/** Every row from both sources, before they are split into Now, Waiting and Finished. */
function allItems(ctx: TabContext): ActivityItem[] {
  // The logs that remain on disk, listed once per build and only when some row's own log is gone.
  let remaining: LogLeft[] | null = null;
  const left = (): LogLeft[] => {
    if (!remaining) {
      remaining = remainingLogs(ctx);
    }
    return remaining;
  };
  // A run that went into the helper's line (Activity plan Step 5) is listed once, as its helper job. A reported line (a line
  // about a click that did not finish, RunService.report) is not a job and is never listed.
  const runs = (ctx.allRuns?.() ?? []).filter((run) => !run.jobId && !run.reported).map((run) => fromRun(run, ctx, left));
  const open = ctx.jobs?.() ?? [];
  // The first queued job in run order is "Next"; the rest wait behind it.
  const firstQueued = [...open].filter((j) => j.state === "queued").sort((a, b) => (placeOf(a) ?? 0) - (placeOf(b) ?? 0))[0];
  // Step 8: the steps after translation are asked after every run that wrote; an ask that found no step on ran nothing
  // and leaves no row, as it left no bar when it ran in the window (afterRunAuto.nothingSet).
  const ended = (ctx.endedJobs?.() ?? []).filter((j) => !(j.kind === "after_run" && j.state === "done"
    && nothingSet((j.result as { json?: unknown } | null | undefined)?.json)));
  const jobs = [...open, ...ended].map((j) => fromJob(j, ctx, j === firstQueued, left, open));
  // A job listed twice (open, then ended between two reads) shows once, as its newest state.
  const seen = new Set<string>();
  return [...runs, ...jobs].filter((item) => !seen.has(item.id) && !!seen.add(item.id));
}

/** The log file of a row: a window run's from the run service, a helper job's from its status row. */
function logPathOf(ctx: TabContext, id: string): string | null {
  if (id.startsWith("run:")) {
    return ctx.runLog?.(id.slice(4)) ?? null;
  }
  const job = [...(ctx.jobs?.() ?? []), ...(ctx.endedJobs?.() ?? [])].find((j) => `job:${j.job_id}` === id);
  return job?.log ?? null;
}

/** Keep the newest KEEP_TEXT characters, from a line start. */
function capped(text: string): { text: string; cut: boolean } {
  if (text.length <= KEEP_TEXT) {
    return { text, cut: false };
  }
  const tail = text.slice(text.length - KEEP_TEXT);
  const at = tail.indexOf("\n");
  return { text: at >= 0 ? tail.slice(at + 1) : tail, cut: true };
}

/** Read a log from its newest part, for a row just chosen. */
function firstRead(id: string, file: string): Shown {
  const read = readFrom(file, 0);
  const cut = read.size > Buffer.byteLength(read.text, "utf8");
  const at = read.text.indexOf("\n");
  return { id, path: file, text: cut && at >= 0 ? read.text.slice(at + 1) : read.text, next: read.next, cut };
}

/** The row whose log shows: the chosen one, else the running one (plan section 3: "the running job by default"). */
function logRow(ctx: TabContext, items: ActivityItem[]): ActivityItem | null {
  const chosen = ctx.memory.chosen as string | undefined;
  return (chosen ? items.find((i) => i.id === chosen) : undefined) ?? items.find((i) => i.state === "running") ?? null;
}

/** The log beside the list: read on first show, then followed by "tail". */
function logView(ctx: TabContext, row: ActivityItem | null): ActivityLog | null {
  if (!row) {
    return null;
  }
  const file = logPathOf(ctx, row.id);
  if (!file || !fs.existsSync(file)) {
    return null;
  }
  let shown = ctx.memory.shown as Shown | undefined;
  // Another row, or the same row's next part writing a new log: read it from its newest part.
  if (!shown || shown.id !== row.id || shown.path !== file) {
    shown = firstRead(row.id, file);
    ctx.memory.shown = shown;
  }
  return { id: row.id, label: row.label || path.basename(file), text: shown.text, cut: shown.cut, live: row.state === "running",
    ref: ctx.ref(file) };
}

/** The tab's view model (exported for the tests). */
export function activityView(ctx: TabContext, nowMs: number = Date.now()): ActivityView {
  const items = allItems(ctx);
  const since = todayStart(nowMs);
  const now = items.filter((i) => i.state === "running");
  // Waiting in the order the jobs will run (a click may pass a blocked job), then this window's paused runs.
  const waiting = items.filter((i) => i.state === "queued" || i.state === "paused")
    .sort((a, b) => (a.source === b.source ? (a.order ?? 0) - (b.order ?? 0) : a.source === "helper" ? -1 : 1));
  const finished = items.filter((i) => ENDED.has(i.state) && i.endedAt && Date.parse(i.endedAt) >= since)
    .sort((a, b) => Date.parse(b.endedAt!) - Date.parse(a.endedAt!));
  // The helper is known while the status poll has a document (services/helperMonitor.ts).
  const doc = ctx.helperStatus?.doc();
  const known = !!doc;
  return {
    now, waiting, finished: finished.slice(0, FINISHED_SHOWN), finishedMore: Math.max(finished.length - FINISHED_SHOWN, 0),
    finishedRest: finished.slice(FINISHED_SHOWN),
    helper: { known, held: waiting.some((i) => i.why === "held") },
    memory: memoryLine(doc?.memory),
    log: logView(ctx, logRow(ctx, items)),
    note: (ctx.memory.note as ActivityView["note"] | undefined) ?? null,
    others: othersView(ctx),
    files: filesView(ctx),
  };
}

/** The row id a click sent, or null when it is not a short string of the expected shape (the screen is untrusted). */
function idOf(args: unknown): string | null {
  const id = (args as { id?: unknown } | null)?.id;
  return typeof id === "string" && id.length <= MAX_ID && /^(run|job):[A-Za-z0-9_.:-]+$/.test(id) ? id : null;
}

/** New lines of the shown log since the last read; a file that shrank is read again from its newest part. */
function tail(ctx: TabContext): void {
  const shown = ctx.memory.shown as Shown | undefined;
  if (!shown || !fs.existsSync(shown.path)) {
    return;
  }
  const read = readFrom(shown.path, shown.next);
  if (read.size < shown.next) {
    ctx.memory.shown = firstRead(shown.id, shown.path);
    return;
  }
  if (!read.text) {
    return;
  }
  const kept = capped(shown.text + read.text);
  ctx.memory.shown = { ...shown, text: kept.text, next: read.next, cut: shown.cut || kept.cut } satisfies Shown;
}

/** The helper action of a row's button, with its extra fields; null for a button that is not a helper control. */
function jobControl(op: string, item: ActivityItem): { kind: string; extra?: Record<string, unknown> } | null {
  switch (op) {
    // One helper action for both buttons: front of the line, without the idle and window waits (queue.run_now).
    case "runNow":
      return { kind: "jobs.run_now" };
    case "runNext":
      return item.moveTo?.front === undefined ? { kind: "jobs.run_now" }
        : { kind: "jobs.reorder", extra: { position: item.moveTo.front } };
    case "up":
      // The neighbor's place in the line; a button pressed after the row stopped offering it moves nothing.
      return item.moveTo?.up === undefined ? null : { kind: "jobs.reorder", extra: { position: item.moveTo.up } };
    case "down":
      return item.moveTo?.down === undefined ? null : { kind: "jobs.reorder", extra: { position: item.moveTo.down } };
    case "pause":
      return { kind: "jobs.pause" };
    case "pauseAfter":
      return { kind: "jobs.pause", extra: { after_language: true } };
    case "resume":
      return { kind: "jobs.resume" };
    // Remove is Cancel's name for a job that is not running.
    case "remove":
    case "cancel":
      return { kind: "jobs.cancel" };
    case "forceStop":
      // Abrupt and per job: only this job's processes end; it waits paused and Resume carries on.
      return { kind: "jobs.kill" };
    default:
      return null;
  }
}

/** Read the processes on this PC for the fold; a read under way is not started twice. */
async function readOthers(ctx: TabContext): Promise<void> {
  const before = ctx.memory.others as Others | undefined;
  if (before?.reading || !ctx.processes) {
    // No reader (tests, an older host): the fold says none were found.
    ctx.memory.others = before ?? { rows: [], reading: false };
    return;
  }
  ctx.memory.others = { rows: before?.rows ?? [], reading: true };
  ctx.refresh();
  let list: Awaited<ReturnType<NonNullable<TabContext["processes"]>>> = [];
  try {
    list = await ctx.processes();
  } catch (err) {
    // A failed read lists nothing; the rest of the page is unaffected.
    ctx.log?.(`activity: processes ${String((err as Error)?.message || err)}`);
  }
  const nowMs = Date.now();
  const rows = processRows(list, { t: ctx.t, number: (n) => n.toLocaleString(),
    time: (iso) => new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }), nowMs });
  // A process that writes a run log offers it, as a job row does; matched by process id.
  const logs = processLogs(ctx, list);
  ctx.memory.others = { rows: rows.map((r) => ({ id: r.id, label: r.label, project: r.description ?? null, detail: r.detail ?? null,
    model: !!r.model, log: logs.get(Number(r.id.slice(4))) ?? null })), reading: false } satisfies Others;
}

/**
 * Say a refused or failed job control in the card that was clicked (the "jobs" slot), with the button that performs
 * the step the words name. Nothing when the control worked. Fix: the failure was only a VS Code notification, so the
 * list the person clicked in showed nothing and the control looked dead.
 */
function showFailure(ctx: TabContext, failed: JobFailure | void): void {
  if (failed) {
    ctx.notice?.(failed.text, failed.fix);
  }
}

/** The Activity tab controller. */
export const controller: TabController = {
  id: "activity",
  section: "run",
  // The prerequisite check comes first on every tab (plan 4A.2); the list itself comes from the runs and the helper.
  checks: ["prereq"],
  // No command-line function of its own: the rows' controls are the helper's jobs.* actions and the run service's.
  // The one exception is Fix and Translate: it settles the project's language lists and translates what was left out.
  controls: [{ fn: "projconf.change", label: "Fix and Translate", gate: "write" }, { fn: "projconf.save", label: "Fix and Translate", gate: "write" },
    { fn: "run.real", label: "Fix and Translate", gate: "model" }],
  state: (ctx) => activityView(ctx),
  // The tab names what runs; it asks for nothing by number.
  count: () => null,
  // A refused job control reports in the list's own slot (activity.js "jobs"), not in the screen's header bar.
  // A row's own button reports in that row's slot (activity.js makeRow); a row that has left, and Resume Line, report
  // in the list's slot.
  anchor: (op, args, ctx) => {
    if (op === "job") {
      const id = idOf(args);
      return id && allItems(ctx).some((i) => i.id === id) ? `row:${id}` : "jobs";
    }
    // A row's one-click button reports in that row.
    if (op === "oneClick" && typeof args === "string" && args.startsWith(FIX_LISTS_KEY_PREFIX)) {
      return `row:job:${args.slice(FIX_LISTS_KEY_PREFIX.length)}`;
    }
    return op === "resumeLine" ? "jobs" : null;
  },
  confirm: async (_id, ctx) => {
    const data = ctx.confirmData();
    // Only a redeemed click carries data; anything else runs nothing.
    if (ctx.clicked && isFixLists(data)) {
      await fixLists(ctx, data);
    } else {
      ctx.refresh();
    }
  },
  handle: async (op, args, ctx) => {
    ctx.memory.note = undefined;
    // The file line answers the click that made it; the 2-second log read is not a click and leaves it.
    if (op !== "tail") {
      ctx.memory.fileNote = undefined;
    }
    if (op === "fileReveal" || op === "fileCopy") {
      await fileOp(ctx, op, args);
    } else if (op === "select") {
      const id = idOf(args);
      // The row shown already, clicked again: back to the running row's log.
      ctx.memory.chosen = id && ctx.memory.chosen !== id ? id : undefined;
      if (id && !allItems(ctx).some((i) => i.id === id)) {
        ctx.memory.note = "gone";
        ctx.memory.chosen = undefined;
      } else if (id && !logPathOf(ctx, id)) {
        ctx.memory.note = "no_log";
      }
    } else if (op === "tail") {
      tail(ctx);
    } else if (op === "processes") {
      await readOthers(ctx);
    } else if (op === "resumeLine") {
      showFailure(ctx, await ctx.jobAction?.("jobs.resume_line", ""));
    } else if (op === "job") {
      // A helper row's control: the row is looked up again, so a click on a row that ended or left changes nothing.
      const id = idOf(args);
      const control = (args as { control?: unknown } | null)?.control;
      const item = id ? allItems(ctx).find((i) => i.id === id && i.source === "helper") : undefined;
      const action = item && typeof control === "string" && item.actions.includes(control) ? jobControl(control, item) : null;
      if (!item || !action) {
        ctx.memory.note = "gone";
      } else {
        showFailure(ctx, await ctx.jobAction?.(action.kind, item.ref, action.extra));
      }
    } else {
      // An op this tab does not have is a screen defect; the redraw below still answers the click.
      ctx.log?.(`activity: unknown op ${op}`);
    }
    // Every op ends in a redraw (contract C-C: a visible outcome for every click).
    ctx.refresh();
  },
};
