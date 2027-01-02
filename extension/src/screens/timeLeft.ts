/*
 * The Status tab's one line with the time a translation has left (owner approved: a full translation takes days and
 * people could not see when it ends).
 *
 * The figure comes only from measured speed of the run under way: the run service's own speed for a run of this window
 * (statusBar.runEndMs, the same sum as the run bar), and for a background job the counts seen here over time or, until
 * then, the helper's own pace. With nothing measured the line says so; no number is ever guessed.
 *
 * Pure (no vscode import, the clock is a parameter), so the words and the rounding have unit tests.
 */
import { runEndMs } from "../statusBar";
import { JobRow, Translate } from "../types";
import { RunState } from "./protocol";

/** Job states and counts seen by earlier calls, by job id; the caller keeps one empty object for the window. */
export type TimeLeftSamples = Record<string, { done?: number; at?: number; stopped?: boolean }>;

/** Everything the line is made from. */
export interface TimeLeftInput {
  /** The open project's name as the helper lists it. */
  project: string;
  /** This window's runs on every screen (TabContext.allRuns). */
  runs: readonly RunState[];
  /** The background helper's open jobs (TabContext.jobs). */
  jobs: readonly JobRow[];
  /** A Finish under way: the run it started last and its own count over all its runs. Null or absent otherwise. */
  finish?: { runId: string | null; progress: { done: number; total: number } | null } | null;
  languageName(code: string): string;
  number(value: number): string;
  /** The language of the date words; absent uses the PC's own (as Activity's times). */
  lang?: string;
  now: number;
  /** Lets a background job be measured from what was seen here; without it only the helper's pace is used. */
  samples?: TimeLeftSamples;
}

/** One translation the line could be about. */
interface Candidate {
  phase: "running" | "waiting" | "paused";
  runId: string | null;
  done?: number;
  total?: number;
  /** Time left in milliseconds, or null while nothing is measured. */
  ms: number | null;
  language: string | null;
  /** True when the counts cover more than one language, so the name is only the one under way. */
  several: boolean;
}

/** The helper job kinds that translate text (notifier.ts has the same list). */
const KINDS: ReadonlySet<string> = new Set(["strings", "translate", "redo"]);
/** A job is measured from this window's own sights only after this many texts and this much time (as runService). */
const MIN_TEXTS = 3;
const MIN_MS = 10_000;
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;

/** A translation or redo run of this window, or null for any other run. */
function fromRun(run: RunState, input: TimeLeftInput): Candidate | null {
  // Only translations and redos are pausable; checks, previews and other runs have no texts to count down.
  if (!run.pausable || (run.phase !== "running" && run.phase !== "paused")) {
    return null;
  }
  const phase = run.phase === "paused" ? "paused" : run.waiting ? "waiting" : "running";
  const end = phase === "running" ? runEndMs(run, input.now) : null;
  const language = run.textLanguage || (run.locale ? input.languageName(run.locale) : null);
  return { phase, runId: run.id, done: run.done, total: run.total, ms: end === null ? null : Math.max(0, end - input.now),
    language, several: (run.languages ?? 0) > 1 || Object.keys(run.perLocale ?? {}).length > 1 };
}

/** Time left of a running job, from the counts seen here, else the helper's pace; null while nothing is measured. */
function jobMs(job: JobRow, done: number, total: number, input: TimeLeftInput): number | null {
  // No total or nothing finished: no rate and nothing to count down.
  if (total <= 0 || done <= 0) {
    return null;
  }
  const left = Math.max(0, total - done);
  const seen = input.samples?.[job.job_id];
  // The first sight with finished texts (or a count that went back, a new part) is where measuring starts.
  if (input.samples && (seen?.done === undefined || done < seen.done)) {
    input.samples[job.job_id] = { done, at: input.now, stopped: seen?.stopped };
  } else if (seen?.done !== undefined && done - seen.done >= MIN_TEXTS && input.now - seen.at! >= MIN_MS) {
    return left * (input.now - seen.at!) / (done - seen.done);
  }
  // The helper's pace is timed from the job's first start, so after a pause it counts the pause as work: not used then.
  const pace = job.progress?.pace?.per_minute;
  return !seen?.stopped && pace !== undefined && pace > 0 ? left / pace * MINUTE : null;
}

/** A translation job of this project, or null. */
function fromJob(job: JobRow, runId: string | null, input: TimeLeftInput): Candidate | null {
  // Other projects' jobs and downloads or commits are not this project's translation.
  if (job.project !== input.project || !KINDS.has(job.kind ?? "strings")) {
    return null;
  }
  const phase = job.state === "running" ? "running" : job.state === "paused" ? "paused"
    : job.state === "queued" || job.state === "waiting" ? "waiting" : null;
  if (!phase) {
    return null;
  }
  // A stop is remembered: what was seen before it must not be used to time what comes after it.
  if (phase !== "running" && input.samples) {
    input.samples[job.job_id] = { stopped: true };
  }
  const done = job.progress?.done ?? job.done;
  const total = job.progress?.total ?? job.total;
  const code = job.progress?.item?.locale ?? (job.locales?.length === 1 ? job.locales[0] : null);
  return { phase, runId, done, total, ms: phase === "running" ? jobMs(job, done, total, input) : null,
    language: code ? input.languageName(code) : null, several: job.locales?.length !== 1 };
}

/** The end as the locale writes it: the time today, the weekday within a week, else the date. */
function whenWords(end: number, input: TimeLeftInput, toHour: boolean): string {
  const at = new Date(end);
  // Hours and days are rough figures, so the end is rounded to the hour and shows no minutes.
  if (toHour) {
    at.setMinutes(at.getMinutes() + 30, 0, 0);
  }
  const time: Intl.DateTimeFormatOptions = toHour ? { hour: "numeric" } : { hour: "numeric", minute: "2-digit" };
  const today = new Date(input.now);
  today.setHours(0, 0, 0, 0);
  const day = new Date(at);
  day.setHours(0, 0, 0, 0);
  // Rounded, so a day with a clock change still counts as one.
  const days = Math.round((day.getTime() - today.getTime()) / (24 * HOUR));
  return at.toLocaleString(input.lang, days === 0 ? time : days < 7 ? { weekday: "long", ...time }
    : { month: "long", day: "numeric", ...time });
}

/** "About 2 days left, done around Monday 3 PM.": minutes under an hour, hours under two days, then days. */
function leftWords(t: Translate, ms: number, input: TimeLeftInput): string {
  const minutes = Math.max(1, Math.round(ms / MINUTE));
  const when = whenWords(input.now + ms, input, minutes >= 60);
  if (minutes < 60) {
    return minutes === 1 ? t("About 1 minute left, done around {when}.", { when })
      : t("About {count} minutes left, done around {when}.", { count: input.number(minutes), when });
  }
  const hours = Math.round(ms / HOUR);
  if (hours < 48) {
    return hours <= 1 ? t("About 1 hour left, done around {when}.", { when })
      : t("About {count} hours left, done around {when}.", { count: input.number(hours), when });
  }
  return t("About {count} days left, done around {when}.", { count: input.number(Math.round(ms / (24 * HOUR))), when });
}

/** The line for the Status tab, or null when no translation of this project runs, waits or is paused. */
export function timeLeftLine(t: Translate, input: TimeLeftInput): string | null {
  const jobs = new Map(input.jobs.map((j) => [j.job_id, j]));
  const listed = new Set<string>();
  const found: Candidate[] = [];
  for (const run of input.runs) {
    // A run in the helper's line is the job's twin: the job's row is the newer truth, and it is counted once.
    const job = run.jobId ? jobs.get(run.jobId) : undefined;
    const one = job ? fromJob(job, run.id, input) : fromRun(run, input);
    if (job) {
      listed.add(job.job_id);
    }
    if (one) {
      found.push(one);
    }
  }
  for (const job of input.jobs) {
    const one = listed.has(job.job_id) ? null : fromJob(job, null, input);
    if (one) {
      found.push(one);
    }
  }
  const finish = input.finish;
  // The run Finish started comes first, then anything that runs (a measured one before an unmeasured one).
  const rank = (c: Candidate): number => (finish?.runId && c.runId === finish.runId ? 0 : 10)
    + (c.phase === "running" ? (c.ms === null ? 1 : 0) : c.phase === "waiting" ? 2 : 3);
  const pick = found.sort((a, b) => rank(a) - rank(b))[0];
  // Finish's other steps translate nothing, and an old paused run says nothing about a Finish under way.
  if (!pick || (finish && pick.phase === "paused" && pick.runId !== finish.runId)) {
    return null;
  }
  // Finish counts over all its runs, so its count replaces the one run's; the speed stays the run's.
  let { done, total, ms } = pick;
  if (finish?.progress && finish.progress.total > 0) {
    if (ms !== null && done !== undefined && total !== undefined && total > done) {
      ms = ms / (total - done) * Math.max(0, finish.progress.total - finish.progress.done);
    }
    ({ done, total } = finish.progress);
  }
  const counted = done !== undefined && total !== undefined && total > 0;
  const counts = counted ? { done: input.number(done!), total: input.number(total!) } : { done: "", total: "" };
  if (pick.phase === "paused") {
    return counted ? t("Translation paused at {done} of {total} texts. The time left shows again after you resume.", counts)
      : t("Translation paused. The time left shows again after you resume.");
  }
  if (pick.phase === "waiting") {
    return t("Translation is waiting for its turn. The time left shows once it runs.");
  }
  const after = (): string => t("The time left shows after the first texts.");
  if (!counted) {
    return after();
  }
  const head = !pick.language ? t("Translating: {done} of {total} texts.", counts)
    : pick.several ? t("Translating, now {language}: {done} of {total} texts.", { ...counts, language: pick.language })
      : t("Translating {language}: {done} of {total} texts.", { ...counts, language: pick.language });
  return `${head} ${ms === null ? after() : leftWords(t, ms, input)}`;
}
