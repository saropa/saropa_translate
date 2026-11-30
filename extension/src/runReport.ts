/*
 * What a page run's console output means (pure): progress while it runs and a plain summary after (the full output goes to a log file, logFile.ts).
 *
 * Owner rule: the raw log is never the result. The verdict comes from how the child ended and its
 * exit code, never from words in the output (a passing test run prints its fixtures' "FAIL" tables).
 * No time estimates anywhere (R35): only elapsed time.
 */
import { RunResult } from "./runner";
import { Translate } from "./types";

/** Where a run is now. total and percent are absent when the output does not say. */
export interface Progress {
  step: string;
  done?: number;
  total?: number;
  percent?: number;
  /** Tests finished so far. */
  tests: number;
}

export type Tone = "ok" | "warn" | "bad";

export interface StepLine {
  name: string;
  outcome: string;
  tone: Tone | "muted";
  elapsed: string;
}

export interface Summary {
  tone: Tone;
  headline: string;
  steps: StepLine[];
  /** What failed, in plain words. */
  failures: string[];
  /** The readable answer of a command that shows something. */
  lines: string[];
  note: string;
  /** A file named by a failure, to open; relative or absolute as printed. */
  file?: { path: string; line: number };
  /** Offer the Problems page. */
  problems: boolean;
}

/** Most failures and records listed in the summary; the rest stays in the log file. */
const MAX_LISTED = 20;
/** A plain-text answer up to this long is itself the summary; a longer one is only in the log file. */
const MAX_LINES = 8;

/** Console color and cursor codes. */
export function stripAnsi(text: string): string {
  // eslint-disable-next-line no-control-regex
  return text.replace(/\u001b\][^\u0007]*\u0007|\u001b\[[0-?]*[ -/]*[@-~]|\u001b./g, "");
}

/** Elapsed time in words. */
export function elapsedText(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}

/** Follows build.py's step lines and the test runner's suite and test lines as they stream. */
export class ProgressReader {
  private rest = "";
  private step = "";
  private stepAt = 0;
  private steps = 0;
  private suite = "";
  private suiteAt = 0;
  private suites = 0;
  private tests = 0;
  private last = "";

  constructor(private readonly t: Translate) {}

  /** Take one chunk; lines can be split across chunks. */
  push(chunk: string): Progress {
    const lines = (this.rest + chunk).split(/\r?\n/);
    this.rest = lines.pop() || "";
    for (const raw of lines) {
      this.line(stripAnsi(raw));
    }
    return this.now();
  }

  private line(line: string): void {
    let m = /^\[build\] step (\d+) of (\d+): (\w+)/.exec(line);
    if (m) {
      [this.stepAt, this.steps, this.step] = [Number(m[1]), Number(m[2]), m[3]];
      this.suites = this.suiteAt = 0;
      return;
    }
    m = /^\[test\] suite (\d+) of (\d+): (\w+)/.exec(line);
    if (m) {
      [this.suiteAt, this.suites, this.suite] = [Number(m[1]), Number(m[2]), m[3]];
      return;
    }
    // unittest -v ends each test line with its outcome.
    if (/ \.\.\. (ok|FAIL|ERROR|skipped\b.*|expected failure)\s*$/.test(line)) {
      this.tests += 1;
    }
    if (line.trim()) {
      this.last = line.trim().slice(0, 160);
    }
  }

  now(): Progress {
    const t = this.t;
    const parts: string[] = [];
    if (this.step) {
      parts.push(this.step);
    }
    if (this.suites) {
      parts.push(t("suite {suite}", { suite: this.suite }));
    }
    const out: Progress = { step: parts.join(", ") || this.last || t("Starting"), tests: this.tests };
    // Count suites when known, else build steps; the share covers only finished ones.
    const inStep = this.suites ? (this.suiteAt - 1) / this.suites : 0;
    if (this.suites) {
      [out.done, out.total] = [this.suiteAt - 1, this.suites];
    } else if (this.steps) {
      [out.done, out.total] = [this.stepAt - 1, this.steps];
    }
    if (this.steps) {
      out.percent = Math.floor(100 * (this.stepAt - 1 + inStep) / this.steps);
    } else if (this.suites) {
      out.percent = Math.floor(100 * inStep);
    }
    return out;
  }
}

/** What the summary needs to know about the run. */
export interface RunInfo {
  action: string;
  label: string;
  script: "build" | "translate";
  elapsedMs: number;
}

/** True when the action looks for problems, so exit 1 and the Problems page make sense. */
const FINDING_ACTIONS = /^(audit|findings|catalog|config\.check|doctor|scan|unused)/;

/** The build's own summary block: one line per step. */
function buildSteps(text: string, t: Translate): StepLine[] {
  const at = text.lastIndexOf("[build] summary");
  const block = at < 0 ? "" : text.slice(at);
  return [...block.matchAll(/^ {2}(\w+)\s+(PASS|FAIL|SKIPPED)(?:\s+([\d.]+) s)?/gm)].map((m) => ({
    name: m[1],
    outcome: m[2] === "PASS" ? t("Passed") : m[2] === "FAIL" ? t("Failed") : t("Not run"),
    tone: m[2] === "PASS" ? "ok" : m[2] === "FAIL" ? "bad" : "muted",
    elapsed: m[3] ? elapsedText(Number(m[3]) * 1000) : "",
  }));
}

/** Failures in plain words. Read only after a non-zero end. */
function failureLines(text: string, t: Translate): string[] {
  const found: string[] = [];
  // unittest's own report headers follow a line of "=", which fixture output does not.
  for (const m of text.matchAll(/^={20,}\r?\n(FAIL|ERROR): (\w+) \(([\w.]+)\)[\s\S]*?(?=\r?\n(?:={20,}|-{20,}\r?\nRan )|$(?![\s\S]))/gm)) {
    const reason = m[0].trim().split(/\r?\n/).reverse().find((l) => /^\w*(Error|Exception|Failure)\b/.test(l)) || "";
    found.push(t("Test {test} failed in {module}. {reason}", { test: m[2], module: m[3], reason }).trim());
  }
  for (const m of text.matchAll(/^SYNTAX (.+?): (.*)$/gm)) {
    found.push(t("{file} does not parse: {reason}", { file: m[1], reason: m[2] }));
  }
  for (const m of text.matchAll(/^changelog: (\d+) Unreleased/gm)) {
    if (Number(m[1]) > 1) {
      found.push(t("The change log has more than one Unreleased section."));
    }
  }
  for (const m of text.matchAll(/^package: (.+)$/gm)) {
    // The two success lines of the package step list its files.
    if (!/^(package: )?(\d+ files|[A-Za-z]:|\/)/.test(m[1])) {
      found.push(m[1]);
    }
  }
  return [...new Set(found)];
}

/** One value as words; nested data is only counted. */
function words(value: unknown): string {
  if (Array.isArray(value)) {
    return value.every((v) => typeof v !== "object") ? value.join(", ") : String(value.length);
  }
  return value && typeof value === "object" ? words(Object.keys(value)) : String(value ?? "");
}

/** One record as "name value" pairs. */
function record(value: unknown): string {
  if (!value || typeof value !== "object") {
    return String(value);
  }
  return Object.entries(value).filter(([, v]) => words(v) !== "").slice(0, 6)
    .map(([k, v]) => `${k.replace(/_/g, " ")}: ${words(v)}`).join("; ");
}

/** The readable answer of a command: JSON becomes records in words, text keeps its first lines. */
function answer(text: string, t: Translate): { lines: string[]; count: number | null } {
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    const all = text.split(/\r?\n/).filter((l) => l.trim());
    // Long raw text is never shown on the page (owner rule).
    const lines = all.length <= MAX_LINES ? all : [t("The full result ({count} lines) is in the log file.", { count: all.length })];
    return { lines, count: null };
  }
  const rows = Array.isArray(data) ? data : data && typeof data === "object"
    ? Object.entries(data).map(([k, v]) => ({ [k]: v })) : [data];
  const lines = rows.slice(0, MAX_LISTED).map(record);
  if (rows.length > lines.length) {
    lines.push(t("{count} more entries are in the log file.", { count: rows.length - lines.length }));
  }
  return { lines, count: Array.isArray(data) ? data.length : null };
}

/** The plain summary of one finished run. */
export function summarize(result: RunResult, info: RunInfo, t: Translate): Summary {
  const text = stripAnsi(result.output);
  const base: Summary = { tone: "bad", headline: "", steps: [], failures: [], lines: [], problems: false,
    note: result.truncated ? t("Earlier output was cut; the log file holds the newest part.") : "" };
  const looks = info.script === "translate" && FINDING_ACTIONS.test(info.action);
  const done = result.reason === "exit" && result.code === 0;
  // Exit 1 of a translate command means it ran and found problems; for the build it means failed.
  const found = result.reason === "exit" && result.code === 1 && info.script === "translate"
    && !/^Traceback /m.test(text);
  const steps = info.script === "build" ? buildSteps(text, t) : [];
  base.steps = steps.length ? steps : [{ name: info.label, outcome: done ? t("Passed") : found ? t("Problems found") : t("Failed"),
    tone: done ? "ok" : found ? "warn" : "bad", elapsed: elapsedText(info.elapsedMs) }];
  // A command that looks for problems reports counts, not its text.
  const reply = info.script === "translate" ? answer(text.trim(), t) : { lines: [], count: null };
  if (looks && reply.count === null) {
    reply.lines = [];
  }
  const count = reply.count ?? Number(/(\d+) (?:problem|finding)\(?s\)?/i.exec(text)?.[1] ?? NaN);
  if (done) {
    // A findings list that returns rows has found problems even though the command succeeded.
    const rows = looks && reply.count ? reply.count : 0;
    return { ...base, tone: rows ? "warn" : "ok", lines: reply.lines, problems: rows > 0,
      headline: rows ? t("Found {count} problems", { count: rows }) : t("Passed. No action needed.") };
  }
  if (found) {
    return { ...base, tone: "warn", lines: reply.lines, problems: looks,
      headline: Number.isFinite(count) ? t("Found {count} problems", { count }) : t("Problems found") };
  }
  const failures = failureLines(text, t);
  let headline: string;
  if (result.reason === "spawn") {
    headline = t("Failed: Python could not start. Check the Python command in the settings.");
    failures.push(result.error);
  } else if (result.reason === "timeout") {
    headline = t("Failed: stopped at the time limit.");
  } else if (result.reason === "cancel") {
    headline = t("Cancelled. The run was stopped.");
  } else if (result.code === null) {
    headline = t("Failed: the process was ended ({signal}).", { signal: result.signal || "?" });
  } else {
    headline = t("Failed (exit code {code}).", { code: result.code });
  }
  // With no recognized failure line, the reason stays in the log: raw lines are never shown.
  if (!failures.length && result.reason === "exit") {
    failures.push(t("The reason is in the log file."));
  }
  const at = /^SYNTAX (.+?): .*?line (\d+)/m.exec(text) || [...text.matchAll(/^ {2}File "(.+?)", line (\d+)/gm)].pop();
  return { ...base, headline, failures: failures.slice(0, MAX_LISTED),
    file: result.reason === "exit" && at ? { path: at[1], line: Number(at[2]) } : undefined };
}

/** "name count" pairs, most frequent first. */
function tally(rows: Record<string, unknown>[], field: string, limit: number): string {
  const counts = new Map<string, number>();
  for (const row of rows) {
    const name = String(row[field] ?? "?");
    counts.set(name, (counts.get(name) || 0) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1]).slice(0, limit).map(([name, n]) => `${name} ${n}`).join(", ");
}

/** The short summary of an audit from `findings list --format json`: counts and the next step. */
export function findingsSummary(json: string, t: Translate): Partial<Summary> {
  let rows: unknown;
  try {
    rows = JSON.parse(json);
  } catch {
    rows = null;
  }
  // Counting failed: say so and offer the Problems page, which lists them.
  if (!Array.isArray(rows)) {
    return { lines: [t("The problems could not be counted.")], problems: true };
  }
  if (!rows.length) {
    return { tone: "ok", headline: t("Passed. No action needed."), lines: [], problems: false };
  }
  const list = rows as Record<string, unknown>[];
  return { tone: "warn", headline: t("Found {count} problems", { count: list.length }), problems: true, lines: [
    t("By severity: {counts}", { counts: tally(list, "severity", 5) }),
    t("By language: {counts}", { counts: tally(list, "locale", 12) }),
    t("Most common: {counts}", { counts: tally(list, "check_id", 5) }),
  ] };
}
