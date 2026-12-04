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
import { RunState, TabId } from "./screens/protocol";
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
  open?: { tab: TabId } | { command: string };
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

/** This window's runs that are under way or paused; ended runs are history, not "running". */
export function runRows(runs: readonly (RunState | null | undefined)[], project: string, f: Format): RunningRow[] {
  return runs.filter((r): r is RunState => !!r && (r.phase === "running" || r.phase === "paused")).map((run) => {
    const counted = run.done !== undefined && run.total !== undefined;
    const part = since(run.startedAt, f.nowMs);
    // A paused run spends no time; a running one counts its earlier parts too, as the run bar does.
    const ms = run.phase === "paused" ? run.priorMs ?? null : part === null ? null : (run.priorMs || 0) + part;
    const what = { label: run.step || run.label, ...(counted ? { done: run.done, total: run.total } : {}) };
    const line = activityLine(what, ms, false, f.t, f.number);
    return { group: "window", id: `run:${run.tab}:${run.id}`, icon: run.phase === "paused" ? "debug-pause" : "loading~spin",
      label: run.phase === "paused" ? f.t("Paused: {activity}", { activity: line }) : line,
      description: project || undefined,
      detail: [started(run.startedAt, f), run.pausable ? f.t("A translation run: it writes translated texts.") : ""]
        .filter(Boolean).join(" · "),
      // Only a pausable run is a real translation that uses a model; previews and repairs do not.
      model: run.phase === "running" && !!run.pausable,
      open: { tab: run.tab } };
  });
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
