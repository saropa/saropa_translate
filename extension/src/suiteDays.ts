/*
 * The day journal behind the Saropa Suite daily summary (WS26 task 1).
 *
 * Saropa Workspace's daily report asks every Suite tool for one day's rollup
 * (`getDailySummary('YYYY-MM-DD')`), today and yesterday. The hub keeps no per-day record of what the
 * extension saw, so the extension keeps a small one: for each local calendar day, the last project
 * check of each project, the review counts, and the runs and daemon jobs that ended. The file lives
 * in the extension's global storage (never in a project) and keeps KEEP_DAYS days.
 *
 * The summary itself is built on call from the journal, as the Suite convention asks: nothing runs
 * at activation and nothing is sent anywhere.
 *
 * No vscode import: file access is injected, so the tests use a memory store.
 */
import { ProjectCheck } from "./checks/types";
import { ReviewCheck } from "./screens/tabs/reviewModel";
import { RunState } from "./screens/protocol";
import { JobRow, Translate } from "./types";

/** Days kept in the journal; Workspace asks for today and yesterday, and a month covers a long weekend's catch-up. */
export const KEEP_DAYS = 62;
/** Most failed runs or jobs kept per day (a broken setup can fail every few minutes). */
const MAX_FAILURES = 20;
/** Most trouble items one summary hands over; the report is a digest, not a list of every text. */
export const MAX_TROUBLE = 10;
/** The journal's own schema tag, so a future shape is read as empty instead of misread. */
export const JOURNAL_SCHEMA = "saropa-translate-days.v1";

/** The Suite tool discriminator, fixed by the shared convention. */
export const SUITE_TOOL = "saropa-translate";
/** The no-argument command that opens Saropa Translate ("Open in Saropa Translate"). */
export const OPEN_COMMAND = "saropaTranslate.openDashboard";
/** The deep link a trouble item uses to open one page of the extension. */
export const PAGE_COMMAND = "saropaTranslate.openPage";

/** One failure-only item for the caller's Trouble section (Capture's SaropaDailyTroubleItem shape). */
export interface SuiteTroubleItem {
  readonly label: string;
  readonly detail?: string;
  readonly command?: string;
  readonly args?: unknown;
}

/** One day's rollup, the shape every Suite sibling returns. */
export interface SaropaDailySummary {
  readonly tool: "saropa-translate";
  readonly date: string;
  readonly headline: string;
  readonly counts: Record<string, number>;
  readonly trouble: readonly SuiteTroubleItem[];
  readonly openCommand?: string;
}

/** The last project check of one project on one day, reduced to what the summary needs. */
export interface DayProject {
  name: string;
  /** ISO time of the check. */
  at: string;
  texts: number;
  missing: number;
  broken: number;
  warnings: number;
  /** Language texts that have a translation (each language's total less its missing ones). */
  translated: number;
  languages: number;
  /** Per language with broken or missing texts, for the trouble list. */
  locales: { locale: string; name: string; broken: number; missing: number }[];
  /** From the review check of the same day; null before one ran. */
  approved: number | null;
  outdated: number | null;
}

/** One run or job that failed. */
export interface DayFailure {
  kind: "run" | "job";
  label: string;
  detail?: string;
  /** The page that shows it (a tab id). */
  page: string;
  at: string;
}

/** Everything the journal holds for one local day. */
export interface DayRecord {
  projects: Record<string, DayProject>;
  runsDone: number;
  runsFailed: number;
  jobsDone: number;
  jobsFailed: number;
  /** Minutes of model work: user-started translate and comparison runs, plus daemon jobs. */
  modelMinutes: number;
  failures: DayFailure[];
  /** Run and job ids already counted, so a repeated event never counts twice. */
  seen: string[];
}

/** The journal file as stored. */
interface JournalFile {
  schema: typeof JOURNAL_SCHEMA;
  days: Record<string, DayRecord>;
}

/** Reads and writes the journal file; both may fail, and a failure never reaches the caller. */
export interface JournalIo {
  read(): string | null;
  write(body: string): void;
}

/** Tabs whose runs use a model (their minutes count as model time). */
const MODEL_TABS = new Set(["translate", "benchmark", "review"]);

/** The local calendar day of a time, as YYYY-MM-DD (Workspace asks by its own local day). */
export function dayKey(time: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${time.getFullYear()}-${pad(time.getMonth() + 1)}-${pad(time.getDate())}`;
}

/** True for a well-formed YYYY-MM-DD string (callers cross an extension boundary, so it is checked). */
export function isDay(value: unknown): value is string {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(value + "T00:00:00"));
}

/** An empty day. */
function emptyDay(): DayRecord {
  return { projects: {}, runsDone: 0, runsFailed: 0, jobsDone: 0, jobsFailed: 0, modelMinutes: 0, failures: [], seen: [] };
}

/** A whole, non-negative number from anything (hub numbers are untrusted once they are on disk). */
function count(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? Math.floor(value) : 0;
}

/** Minutes between two ISO times, 0 when either is missing or they are out of order. */
export function minutesBetween(start?: string, end?: string): number {
  const a = start ? Date.parse(start) : NaN;
  const b = end ? Date.parse(end) : NaN;
  return Number.isFinite(a) && Number.isFinite(b) && b > a ? (b - a) / 60000 : 0;
}

/** Reduce a project check to the journal's numbers. */
export function dayProject(check: ProjectCheck, previous?: DayProject): DayProject {
  const languages = Array.isArray(check.languages) ? check.languages : [];
  return {
    name: check.project?.name || "",
    at: check.generated_at,
    texts: count(check.totals?.texts),
    missing: count(check.totals?.missing),
    broken: count(check.totals?.broken),
    warnings: count(check.totals?.warnings),
    translated: languages.reduce((sum, l) => sum + Math.max(0, count(l.total) - count(l.missing)), 0),
    languages: count(check.totals?.languages),
    locales: languages.filter((l) => count(l.broken) > 0 || count(l.missing) > 0)
      .map((l) => ({ locale: l.locale, name: l.name || l.locale, broken: count(l.broken), missing: count(l.missing) })),
    // A project check says nothing about approvals; the review check of the same day stays.
    approved: previous?.approved ?? null,
    outdated: previous?.outdated ?? null,
  };
}

/**
 * Approved and outdated texts from a levels list. The levels-list contract counts each approval level
 * on its own (blind_approved, native_approved), so every count named "...approved" adds up; outdated is
 * its own count, else the rows whose English changed.
 */
export function levelCounts(levels: { counts?: Record<string, number>; strings?: { sourceChanged: boolean | null }[] })
  : { approved: number; outdated: number } {
  const counts = levels.counts || {};
  const approved = Object.entries(counts).filter(([k]) => k === "approved" || k.endsWith("_approved")).reduce((s, [, v]) => s + count(v), 0);
  const outdated = typeof counts.outdated === "number" ? count(counts.outdated)
    : (levels.strings || []).filter((r) => r.sourceChanged === true).length;
  return { approved, outdated };
}

/** The journal: one record per local day, written after every change. */
export class DayJournal {
  private file: JournalFile | null = null;

  constructor(private readonly io: JournalIo, private readonly now: () => Date = () => new Date()) {}

  /** A project check finished (only a check with usable totals counts). */
  recordCheck(folder: string, check: ProjectCheck, at = this.now()): void {
    // A failed or file-less check carries no numbers worth a day's line.
    if (!check || check.state === "failed" || check.state === "no_files" || !check.totals) {
      return;
    }
    const day = this.day(dayKey(at), true)!;
    day.projects[folder] = dayProject(check, day.projects[folder]);
    this.save();
  }

  /** A review check finished: approved texts and texts whose English changed since translation. */
  recordReview(folder: string, review: ReviewCheck, at = this.now()): void {
    const levels = review?.levels;
    // Without the levels list there is nothing to count; the attention list alone is not a count of either.
    if (!levels) {
      return;
    }
    const day = this.day(dayKey(at), true)!;
    const project = day.projects[folder];
    // Only joined to a project already checked that day: a review alone has no totals to show.
    if (!project) {
      return;
    }
    Object.assign(project, levelCounts(levels));
    this.save();
  }

  /** A user-started run changed; only its end counts, once. */
  recordRun(run: RunState, at = this.now()): void {
    if (!run || run.phase === "running") {
      return;
    }
    const day = this.day(dayKey(run.endedAt ? new Date(run.endedAt) : at), true)!;
    const id = "run:" + run.id;
    if (day.seen.includes(id)) {
      return;
    }
    day.seen.push(id);
    if (MODEL_TABS.has(run.tab)) {
      day.modelMinutes += minutesBetween(run.startedAt, run.endedAt);
    }
    if (run.phase === "done") {
      day.runsDone += 1;
    } else if (run.phase === "failed") {
      day.runsFailed += 1;
      this.fail(day, { kind: "run", label: run.label, detail: run.summary, page: run.tab, at: run.endedAt || at.toISOString() });
    }
    // A stopped run was stopped by the person; it is neither done nor trouble.
    this.save();
  }

  /** A daemon job reached a final state; counted once. `startedAt` is when the poll first saw it run. */
  recordJob(job: JobRow, t: Translate, startedAt?: string, at = this.now()): void {
    if (!job || (job.state !== "done" && job.state !== "failed")) {
      return;
    }
    const day = this.day(dayKey(at), true)!;
    const id = "job:" + job.job_id;
    if (day.seen.includes(id)) {
      return;
    }
    day.seen.push(id);
    day.modelMinutes += minutesBetween(startedAt, job.updated_at || at.toISOString());
    if (job.state === "done") {
      day.jobsDone += 1;
    } else {
      day.jobsFailed += 1;
      this.fail(day, { kind: "job", label: t("Job failed: {project} ({locales})", { project: job.project, locales: (job.locales || []).join(", ") }),
        detail: t("{failed} of {total} texts failed.", { failed: count(job.failed), total: count(job.total) }), page: "translate",
        at: at.toISOString() });
    }
    this.save();
  }

  /** One day's record, or undefined when the journal has nothing for it. */
  get(date: string): DayRecord | undefined {
    return this.day(date, false);
  }

  /** Keep a failure, newest last, at most MAX_FAILURES a day. */
  private fail(day: DayRecord, failure: DayFailure): void {
    day.failures.push(failure);
    if (day.failures.length > MAX_FAILURES) {
      day.failures.splice(0, day.failures.length - MAX_FAILURES);
    }
  }

  /** The record of a day, created when asked to. */
  private day(date: string, create: boolean): DayRecord | undefined {
    const file = this.load();
    let day = file.days[date];
    if (!day && create) {
      day = emptyDay();
      file.days[date] = day;
    }
    return day;
  }

  /** The journal from disk once; anything unreadable or of another schema starts empty. */
  private load(): JournalFile {
    if (this.file) {
      return this.file;
    }
    let body: string | null = null;
    try {
      body = this.io.read();
    } catch {
      // An unreadable file is the same as none: the summary then has no past days.
      body = null;
    }
    let parsed: JournalFile | null = null;
    try {
      const doc = body ? JSON.parse(body) : null;
      parsed = doc && doc.schema === JOURNAL_SCHEMA && doc.days && typeof doc.days === "object" ? doc as JournalFile : null;
    } catch {
      // A damaged file starts over; the next save replaces it.
      parsed = null;
    }
    this.file = parsed || { schema: JOURNAL_SCHEMA, days: {} };
    return this.file;
  }

  /** Drop days older than KEEP_DAYS and write the file; a failed write is not fatal. */
  private save(): void {
    const file = this.load();
    const days = Object.keys(file.days).sort();
    for (const old of days.slice(0, Math.max(0, days.length - KEEP_DAYS))) {
      delete file.days[old];
    }
    try {
      this.io.write(JSON.stringify(file));
    } catch {
      // The journal stays in memory for this session; only past days after a restart are lost.
    }
  }
}

/** The page a trouble item opens: a tab, optionally for one project and language. */
function pageLink(page: string, project?: string, locale?: string): { command: string; args: Record<string, string> } {
  const args: Record<string, string> = { page };
  if (project) {
    args.project = project;
  }
  if (locale) {
    args.locale = locale;
  }
  return { command: PAGE_COMMAND, args };
}

/** What only today knows: a setup gap that blocks every run (from the prerequisite check). */
export interface TodayExtras {
  setupGap: string | null;
}

/**
 * The Suite daily summary of one day, or undefined on a day with no data (the convention: the caller
 * then leaves Saropa Translate out of that day). `today` adds what is true now, only for today.
 */
export function dailySummary(date: string, day: DayRecord | undefined, t: Translate, today?: TodayExtras): SaropaDailySummary | undefined {
  const projects = Object.entries(day?.projects || {});
  const runs = (day?.runsDone || 0) + (day?.runsFailed || 0) + (day?.jobsDone || 0) + (day?.jobsFailed || 0);
  const gap = today?.setupGap || null;
  // Nothing checked, nothing run, nothing blocking: no section for this day.
  if (!projects.length && !runs && !gap) {
    return undefined;
  }
  const sum = (pick: (p: DayProject) => number | null) => projects.reduce((s, [, p]) => s + (pick(p) || 0), 0);
  const counts: Record<string, number> = {
    strings: sum((p) => p.texts),
    missing: sum((p) => p.missing),
    failed: sum((p) => p.broken),
    outdated: sum((p) => p.outdated),
    translated: sum((p) => p.translated),
    approved: sum((p) => p.approved),
    jobsDone: (day?.runsDone || 0) + (day?.jobsDone || 0),
    gpuMinutes: Math.round(day?.modelMinutes || 0),
  };
  const trouble: SuiteTroubleItem[] = [];
  if (gap) {
    // W9: setup gaps are shown with their fix on the Translate home (Overview's place before).
    trouble.push({ label: t("Setup needs attention: {reason}", { reason: gap }), ...pageLink("translate") });
  }
  for (const f of day?.failures || []) {
    trouble.push({ label: f.kind === "run" ? t("Run failed: {label}", { label: f.label }) : f.label, detail: f.detail, ...pageLink(f.page) });
  }
  // Broken texts per project and language, worst first: each opens Problems filtered to that language.
  const broken = projects.flatMap(([folder, p]) => p.locales.filter((l) => l.broken > 0).map((l) => ({ folder, p, l })))
    .sort((a, b) => b.l.broken - a.l.broken);
  for (const { folder, p, l } of broken) {
    trouble.push({ label: t("{project}: {count} texts translated wrongly in {language}", { project: p.name, count: l.broken, language: l.name }),
      ...pageLink("problems", folder, l.locale) });
  }
  return {
    tool: SUITE_TOOL, date, headline: headline(projects.map(([, p]) => p), counts, day, gap, t),
    counts, trouble: trouble.slice(0, MAX_TROUBLE), openCommand: OPEN_COMMAND,
  };
}

/** One plain sentence for the caller's executive summary. */
function headline(projects: DayProject[], counts: Record<string, number>, day: DayRecord | undefined, gap: string | null,
                  t: Translate): string {
  const runsFailed = (day?.runsFailed || 0) + (day?.jobsFailed || 0);
  const runsDone = counts.jobsDone;
  let text: string;
  if (projects.length === 1) {
    const p = projects[0];
    text = p.broken || p.missing
      ? t("{project}: {broken} texts translated wrongly and {missing} not translated yet in {languages} languages.",
        { project: p.name, broken: p.broken, missing: p.missing, languages: p.languages })
      : t("{project}: every text is translated and clean in {languages} languages.", { project: p.name, languages: p.languages });
  } else if (projects.length > 1) {
    text = counts.failed || counts.missing
      ? t("{projects} projects checked: {broken} texts translated wrongly and {missing} not translated yet.",
        { projects: projects.length, broken: counts.failed, missing: counts.missing })
      : t("{projects} projects checked: every text is translated and clean.", { projects: projects.length });
  } else if (runsDone || runsFailed) {
    text = t("{done} translation runs finished, {failed} failed.", { done: runsDone, failed: runsFailed });
  } else {
    text = t("Setup needs attention: {reason}", { reason: gap || "" });
  }
  // Failed runs are worth the headline even on a day with checks.
  if (projects.length && runsFailed) {
    text += " " + t("{failed} runs failed.", { failed: runsFailed });
  }
  return text;
}
