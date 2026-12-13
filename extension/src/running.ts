/*
 * What runs on this PC beside this window (Activity plan section 3, item 6, "Also on this PC"), and the helper job on a
 * project. It took over from the What Is Running list, which Activity replaced (Activity plan surface 3):
 *   - the tool's and the model's processes on this PC (every window, every tool version), read from the operating
 *     system by services/processes.ts, so a check started by another window or an old helper still running shows;
 *   - helperJobOn: the background helper's job translating a given project now (the one-model-run rule).
 *
 * Pure (state in, rows out), so the rules have unit tests. Time is time already spent, never an estimate.
 */
import { since, spent } from "./activity";
import { JobRow, StatusDoc, Translate } from "./types";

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

/** One process row of Activity's "Also on this PC" fold. */
export interface RunningRow {
  /** What the row stands for (pid:<n>). */
  id: string;
  /** A codicon id. */
  icon: string;
  label: string;
  /** The project the work is for, when known. */
  description?: string;
  /** Second line: when it started and other facts. */
  detail?: string;
  /** True for a model or a translation at work. */
  model?: boolean;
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
      rows.push({ id: `pid:${p.pid}`, icon: purpose.model ? "loading~spin" : "terminal", label: purpose.label,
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
      rows.push({ id: `pid:${p.pid}`, icon: runner ? "loading~spin" : "server-process",
        label: runner ? t("Ollama model loaded") : t("Ollama server (no model loaded by this process)"),
        detail: [when, t("Process {pid}", { pid: p.pid })].filter(Boolean).join(" · "), model: runner });
      continue;
    }
    // Any other Python process listed by the reader is an NLLB model at work (it matches only those).
    if (/nllb|ctranslate2/i.test(p.cmd)) {
      rows.push({ id: `pid:${p.pid}`, icon: "loading~spin", label: t("NLLB model at work"),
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
