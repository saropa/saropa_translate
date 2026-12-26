/*
 * The log files (no vscode import). Owner rule: a screen never shows the raw output; it goes to
 * reports/YYYYMMDD/YYYYMMDD_HHMMSS_<what>.log in the open project, opened when the work starts and
 * written live. Checks of engines and of this PC, and everything for a protected (read-only) project, go
 * to the hub data folder's reports (logRoot). Color codes are removed and anything that looks like a key
 * or secret is replaced before a byte is written. The project's .gitignore is never edited.
 */
import { execFileSync } from "child_process";
import * as fs from "fs";
import * as path from "path";

// Cyclic with errorReport (it uses redact/stripAnsi from here): both sides use the other only inside functions, so the
// cycle is safe at load time.
import { reportError, t } from "./errorReport";

export const LOG_FOLDER = "reports";

/** Remove console color and cursor codes, so a log reads as plain text. */
export function stripAnsi(text: string): string {
  // eslint-disable-next-line no-control-regex
  return text.replace(/\u001b\][^\u0007]*\u0007|\u001b\[[0-?]*[ -/]*[@-~]|\u001b./g, "");
}

/**
 * Where modules without the extension object (hover, lookup client) send their diagnostic lines. The extension points
 * it at its Output panel channel when it starts; before that (and in tests) lines go to the console as before.
 */
let diagnosticSink: (line: string) => void = (line) => console.log(`[saropa-translate] ${line}`);

/** Point diagnostic lines at the extension's log channel. */
export function setDiagnosticSink(sink: (line: string) => void): void {
  diagnosticSink = sink;
}

/** One diagnostic line from a module that has no log of its own. */
export function diagnostic(line: string): void {
  diagnosticSink(line);
}

/** Tabs and check kinds that are about the tool or this PC, never about the open project. */
export const TOOL_LOGS: ReadonlySet<string> = new Set(["projects", "tool", "engines", "settings", "benchmark",
  "prereq", "keys", "pc", "bench"]);

/** Where a log goes. */
export interface LogPlace {
  /** The open project folder, or null. */
  project: string | null;
  /** The tool's own folder, or null when it is not located. */
  tool: string | null;
  /** The tool's data folder: the fallback without a tool folder. */
  data: string;
  isProtected(folder: string): boolean;
}

/**
 * The folder whose reports/ takes the log of `about` (a page, tab or check kind).
 *
 * Owner ruling: hub-level work logs into the hub data folder (%LOCALAPPDATA%\saropa-translate\reports), never the
 * tool's checkout or install folder; a protected project's logs go there too. The tool folder's old reports/ is still
 * listed by the Logs view (legacyLogFolders), so older logs stay findable.
 */
export function logRoot(about: string, o: LogPlace): string {
  return !o.project || TOOL_LOGS.has(about) || o.isProtected(o.project) ? o.data : o.project;
}

/** Every reports folder that may hold logs, newest layout first: the project's (when writable), the hub's, the tool's old one. */
export function logFolders(o: LogPlace): string[] {
  const folders: string[] = [];
  // A protected project is never read for logs it cannot hold (nothing is written there).
  if (o.project && !o.isProtected(o.project)) {
    folders.push(path.join(o.project, LOG_FOLDER));
  }
  folders.push(path.join(o.data, LOG_FOLDER));
  // Logs written before the hub folder took them: the tool's own reports/ (checkout or install).
  if (o.tool) {
    folders.push(path.join(o.tool, LOG_FOLDER));
  }
  return [...new Set(folders)];
}

/** Runs the rule's script; throws on any exit code but 0, as execFileSync does. */
export type RuleRunner = (file: string, args: string[]) => void;
const runRule: RuleRunner = (file, args) =>
  // stderr is piped (not ignored) so a failure other than the rule's own "protected" exit can be reported with its text.
  void execFileSync(file, args, { windowsHide: true, timeout: 10_000, stdio: ["ignore", "ignore", "pipe"] });

/** Answers already given, so a project is asked about once. */
const answers = new Map<string, boolean>();

/**
 * True when the rule itself answered for this folder. isProtectedFolder also answers true when it could not ask
 * (safe for writing), which is no ground for telling the person the project is never changed.
 */
export function isProtectionKnown(folder: string, tool: string | null): boolean {
  // Only definite answers are remembered, so a remembered one is exactly a known one.
  return answers.has(`${tool}\n${folder}`);
}

/**
 * Whether a folder is a protected project, as Python's target_paths.is_protected decides it (the one
 * copy of the rule). No tool folder, no Python or any other failure answers true: when unsure,
 * nothing is written into the project.
 */
export function isProtectedFolder(folder: string, tool: string | null, python: string[], run: RuleRunner = runRule): boolean {
  if (!tool) {
    return true;
  }
  const key = `${tool}\n${folder}`;
  const known = answers.get(key);
  if (known !== undefined) {
    return known;
  }
  try {
    run(python[0], [...python.slice(1), "-B", path.join(tool, "scripts", ".shared", "i18n", "target_paths.py"), folder]);
    answers.set(key, false);
    return false;
  } catch (err) {
    // Exit 3 is the rule's own "protected"; other failures are not remembered, so they are retried.
    if ((err as { status?: number }).status === 3) {
      answers.set(key, true);
    } else {
      // Not the rule's answer: Python missing, a crash or a timeout. Writing into the project is refused (safe side), but
      // the person was told nothing, so the failure is reported (identical repeats are throttled by the facility).
      const stderr = (err as { stderr?: Buffer | string }).stderr;
      reportError("protected-folder check", err, {
        what: t("Saropa Translate could not tell whether this folder is protected, so it writes no logs there."),
        todo: t("Check that Python is installed and the tool folder is set; [the log](log:last) has what it printed."),
        command: [python[0], ...python.slice(1)].join(" "), paths: [folder], severity: "warning",
        stderrTail: stderr ? String(stderr).split(/\r?\n/).filter((l) => l.trim()).slice(-20).join("\n") : undefined });
    }
    return true;
  }
}
const REPLACED = "[removed]";

/** Shapes of keys and tokens, wherever they appear. */
const SHAPES = [
  /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|$)/g,
  /\b(sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}|hf_[A-Za-z0-9]{20,})/g,
  // DeepL keys: a UUID, with ":fx" for the free plan.
  /\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:fx\b/gi,
  /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/g,
];
/** "api_key=...", "Authorization: Bearer ...", "password": "...": the name stays, the value goes. */
const NAMED = /((?:api[_-]?key|auth[_-]?key|access[_-]?token|token|secret|password|authorization)["']?\s*[:=]\s*(?:(?:Bearer|Basic|DeepL-Auth-Key)\s+)?["']?)([^\s"',;&]{8,})/gi;
/** Environment variables whose values are secrets whatever their shape. */
const SECRET_NAME = /KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL/i;

/** Replace keys and secrets in a text; *env* adds the values of secret-named variables. */
export function redact(text: string, env: Record<string, string | undefined> = {}): string {
  let out = text;
  for (const [name, value] of Object.entries(env)) {
    // Short values would match ordinary words.
    if (value && value.length >= 8 && SECRET_NAME.test(name)) {
      out = out.split(value).join(REPLACED);
    }
  }
  for (const shape of SHAPES) {
    out = out.replace(shape, REPLACED);
  }
  return out.replace(NAMED, (_m, name: string) => name + REPLACED);
}

/** The date and time part of a log file name: YYYYMMDD_HHMMSS, local time. */
export function stamp(now: Date): string {
  const two = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}${two(now.getMonth() + 1)}${two(now.getDate())}_${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}`;
}

/*
 * The dated layout (owner ruling: "log everything to reports\ dated folder and files"):
 *   <root>/reports/YYYYMMDD/YYYYMMDD_HHMMSS_<what>.log
 * The one definition is scripts/.shared/log_layout.py; these are its twins, and logLayout.test.ts reads that file and
 * holds the values below equal to it. A log is opened when the work starts and appended live (LiveLog), so a run that
 * hangs or crashes still leaves everything it printed.
 */
/** First line of every new-format log. */
export const HEADER_MARK = "# saropa-translate log";
/** The line before the footer, written when the work ends. */
export const END_MARK = "--- end ---";
/** The old flat name (<stamp>_saropa_translate.log, <day>_saropa_translate.log), still listed. */
export const LEGACY_SUFFIX = "_saropa_translate.log";
/** Every log's extension. */
export const LOG_SUFFIX = ".log";
/** How much of a log's head and tail a list reads, so a folder of large logs stays cheap. */
export const HEAD_BYTES = 4096;
export const TAIL_BYTES = 4096;

/** The day folder name: YYYYMMDD, local time. */
export function dayOf(now: Date): string {
  return stamp(now).slice(0, 8);
}

/** A "what" as a file-name part: "translate run" -> "translate_run"; never empty (log_layout.slug). */
export function slug(what: string): string {
  const cleaned = String(what).toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "");
  // A name made only of unsafe characters still gets a readable file name.
  return cleaned.slice(0, 60) || "work";
}

/**
 * A new, unused log file <reportsFolder>/<day>/<stamp>_<what>.log, created empty (folder made). A second log in the
 * same second gets _2, _3...: "wx" never overwrites an earlier log.
 */
export function logPath(reportsFolder: string, what: string, now: Date): string {
  const folder = path.join(reportsFolder, dayOf(now));
  // A folder that cannot be made throws on purpose: every caller (run start, check log, export) reports it in the card
  // of the action that needed the log, so a report here would show the same failure twice.
  fs.mkdirSync(folder, { recursive: true });
  const base = `${stamp(now)}_${slug(what)}`;
  for (let n = 1; ; n += 1) {
    const file = path.join(folder, `${base}${n > 1 ? `_${n}` : ""}${LOG_SUFFIX}`);
    try {
      fs.writeFileSync(file, "", { encoding: "utf8", flag: "wx" });
      return file;
    } catch (err) {
      // Only "already there" moves on to the next number; a full disk or missing right is the caller's to report.
      if ((err as NodeJS.ErrnoException).code !== "EEXIST") {
        throw err;
      }
    }
  }
}

/** The header of a live log: what ran, for which project, the command line (never the environment). */
export interface LogHeader {
  what: string;
  /** The file-name part, when it differs from `what` (a label in words names the file badly). */
  file?: string;
  project?: string | null;
  command?: string;
  cwd?: string;
  /** The process that writes this log and its footer; this one when not given. */
  pid?: number;
}

/** The footer: how the work ended. */
export interface LogFooter {
  /** exit, cancel, timeout, spawn, paused. */
  reason: string;
  code: number | null;
  cause?: string;
}

/**
 * One live log: the header is written when the work starts, every chunk is appended as it arrives, the footer when it
 * ends. Text is cleaned line by line (color codes, key shapes, secret-named environment values), so a key split across
 * two chunks is still caught. A write that fails never stops the work: the log goes quiet and `broken` says why.
 */
export class LiveLog {
  /** Why the log stopped being written, or null while it is fine. */
  broken: string | null = null;
  private partial = "";
  private closed = false;
  private readonly started = Date.now();

  constructor(readonly path: string, header: LogHeader, private readonly env: Record<string, string | undefined> = {},
              now: Date = new Date(), private readonly extra: (text: string) => string = (x) => x) {
    // Fix: screen runs, the helper log and the update log gave no process id, so the header said "pid: -" and a run
    // still going read as "Ended without a result". The id is the writer's own (this process writes the footer), as
    // Python's RunLog writes os.getpid(): when the writer is gone, no footer can ever follow.
    const head = [HEADER_MARK, `what: ${header.what}`, `project: ${header.project || "-"}`, `command: ${header.command || "-"}`,
      `cwd: ${header.cwd || "-"}`, `pid: ${header.pid ?? process.pid}`, `started: ${localIso(now)}`, "--- output ---"];
    this.append(head.join("\n") + "\n");
  }

  /** Append a chunk; whole lines are written at once, a partial line waits for its end (or close). */
  write(chunk: string): void {
    if (this.closed || !chunk) {
      return;
    }
    const text = this.partial + chunk;
    const cut = text.lastIndexOf("\n");
    // No line end yet: keep it, so a key split across chunks is redacted whole.
    if (cut < 0) {
      this.partial = text;
      // A runaway line without an end is still written in pieces, never held without bound.
      if (this.partial.length > 64 * 1024) {
        this.append(this.partial);
        this.partial = "";
      }
      return;
    }
    this.partial = text.slice(cut + 1);
    this.append(text.slice(0, cut + 1));
  }

  /** Append one line with the local time in front (events of the extension itself, not the child's output). */
  line(text: string): void {
    this.write(`${stamp(new Date()).slice(9)} ${text.replace(/\s+$/, "")}\n`);
  }

  /** Write the footer and stop; a second close does nothing. */
  close(foot: LogFooter): void {
    if (this.closed) {
      return;
    }
    const rest = this.partial;
    this.partial = "";
    const seconds = ((Date.now() - this.started) / 1000).toFixed(1);
    this.append(`${rest}${rest && !rest.endsWith("\n") ? "\n" : ""}\n${END_MARK}\nended: ${`${foot.reason} ${foot.code ?? ""}`.trim()}\n`
      + `cause: ${(foot.cause || "").replace(/\s+/g, " ").trim() || "-"}\nduration: ${seconds} s\nfinished: ${localIso(new Date())}\n`);
    this.closed = true;
  }

  /** Remove the file (a quiet run: nothing of it is kept). */
  discard(): void {
    this.closed = true;
    try {
      fs.rmSync(this.path, { force: true });
    } catch {
      // A file that cannot be removed now is only an extra log.
    }
  }

  private append(text: string): void {
    // A broken log takes nothing more; the work it records goes on.
    if (this.broken) {
      return;
    }
    try {
      fs.appendFileSync(this.path, redact(stripAnsi(this.extra(text)), this.env), "utf8");
    } catch (err) {
      this.broken = String((err as Error)?.message || err);
    }
  }
}

/** Local time with its offset, as Python's isoformat(timespec="seconds") writes it. */
function localIso(now: Date): string {
  const two = (n: number) => String(Math.abs(n)).padStart(2, "0");
  const off = -now.getTimezoneOffset();
  const date = `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
  return `${date}T${two(now.getHours())}:${two(now.getMinutes())}:${two(now.getSeconds())}${off >= 0 ? "+" : "-"}${two(Math.trunc(off / 60))}:${two(off % 60)}`;
}

/** Open a live log under root/reports for `what`; throws only when the file cannot be made at all. */
export function openLiveLog(root: string, header: LogHeader, now: Date, env: Record<string, string | undefined> = {},
  extra?: (text: string) => string): LiveLog {
  return new LiveLog(logPath(path.join(root, LOG_FOLDER), header.file || header.what, now), header, env, now, extra);
}

/**
 * Write one whole log (a failed check, an export) under root/reports/<day>/ and return the file. The first line of
 * `output` is taken as what it is about; `what` names the file.
 */
export function writeLog(root: string, output: string, now: Date, env: Record<string, string | undefined> = {},
  what = "saropa_translate", ended: LogFooter = { reason: "exit", code: 1 }): string {
  const first = output.split(/\r?\n/, 1)[0] || what;
  const log = openLiveLog(root, { what: first, file: what }, now, env);
  log.write(output.endsWith("\n") ? output : `${output}\n`);
  log.close(ended);
  // A failed append is an error for the caller, which says on screen that the log could not be written.
  if (log.broken) {
    throw new Error(log.broken);
  }
  return log.path;
}

/**
 * The last line of an output that says something (a notice names it as the reason): blank lines, separators and the
 * traceback's own frame lines are skipped; keys are removed; at most 300 characters. "" when there is none.
 */
export function lastLine(output: string): string {
  const lines = stripAnsi(output).split(/\r?\n/).map((l) => l.trim())
    .filter((l) => l && !/^-{3}/.test(l) && !/^Traceback \(most recent call last\)/.test(l) && !/^File "/.test(l) && !/^\^+$/.test(l));
  const last = lines[lines.length - 1] || "";
  return redact(last.length > 300 ? `${last.slice(0, 297)}...` : last);
}

/**
 * What a listed log is. `run` is a dated `.log` of one piece of work (describeLog reads its header); the others are
 * the machine records the tool also writes: the helper's JSON lines, the setup changes, the error record, a model
 * server's own log, and a benchmark run's results.
 */
export type LogKind = "run" | "daemon" | "setup" | "errors" | "engine" | "bench" | "other";

/** One log as a list shows it. */
export interface LogInfo {
  path: string;
  name: string;
  /** What ran (the header's what, an old log's first line, else the file name). */
  what: string;
  project: string | null;
  /** Start time (ISO) or the file's write time. */
  at: string;
  size: number;
  /** done, failed, stopped, running (process alive, no footer), ended (process gone, no footer), unknown. */
  outcome: "done" | "failed" | "stopped" | "running" | "ended" | "unknown";
  code: number | null;
  cause: string | null;
  /** Additive: what kind of log this is (absent reads as `run`, as before). */
  kind?: LogKind;
}

/** The value of a "key: value" line, or null. */
function field(text: string, key: string): string | null {
  const m = new RegExp(`^${key}: ?(.*)$`, "m").exec(text);
  return m ? m[1].trim() : null;
}

/** True when a process with this id runs (signal 0 only asks; it never stops anything). */
export function pidAlive(pid: number): boolean {
  if (!(pid > 0)) {
    return false;
  }
  try {
    process.kill(pid, 0);
    return true;
  } catch (err) {
    // EPERM: it exists but belongs to someone else; still alive.
    return (err as NodeJS.ErrnoException).code === "EPERM";
  }
}

/** Read `bytes` bytes of a file from `start`; "" when it cannot be read. */
function readPart(file: string, start: number, bytes: number): string {
  try {
    const handle = fs.openSync(file, "r");
    try {
      const buffer = Buffer.alloc(bytes);
      return buffer.toString("utf8", 0, fs.readSync(handle, buffer, 0, bytes, start));
    } finally {
      fs.closeSync(handle);
    }
  } catch {
    // A log held by another program is listed without its details.
    return "";
  }
}

/** The process id in a log's header, or 0: Activity matches it to a listed process to offer that process's log. */
export function logPid(file: string): number {
  return Number(field(readPart(file, 0, HEAD_BYTES), "pid")) || 0;
}

/** Describe one log for a list (log_layout.describe's twin). */
export function describeLog(file: string, alive: (pid: number) => boolean = pidAlive): LogInfo {
  const base: LogInfo = { path: file, name: path.basename(file), what: path.basename(file, LOG_SUFFIX), project: null,
    at: "", size: 0, outcome: "unknown", code: null, cause: null };
  let size = 0;
  try {
    const stat = fs.statSync(file);
    size = stat.size;
    base.at = stat.mtime.toISOString();
    base.size = size;
  } catch {
    return base;
  }
  const head = readPart(file, 0, HEAD_BYTES);
  if (head.startsWith(HEADER_MARK)) {
    base.what = field(head, "what") || base.what;
    const project = field(head, "project");
    base.project = project && project !== "-" ? project : null;
    base.at = field(head, "started") || base.at;
    const tail = readPart(file, Math.max(0, size - TAIL_BYTES), TAIL_BYTES);
    const ended = tail.includes(END_MARK) ? field(tail.slice(tail.lastIndexOf(END_MARK)), "ended") : null;
    if (ended !== null) {
      const [reason, code = ""] = ended.split(" ");
      base.code = /^-?\d+$/.test(code) ? Number(code) : null;
      const cause = field(tail.slice(tail.lastIndexOf(END_MARK)), "cause");
      base.cause = cause && cause !== "-" ? cause : null;
      // Only a normal exit with code 0 succeeded; a cancel or pause was the person's own act.
      base.outcome = reason === "cancel" || reason === "paused" ? "stopped" : reason === "exit" && base.code === 0 ? "done" : "failed";
    } else {
      const pid = Number(field(head, "pid"));
      // No footer: running while its process lives, else it ended without a result (a crash or a kill).
      base.outcome = alive(pid) ? "running" : "ended";
    }
    return base;
  }
  // An old flat log: "label, command, started, ended <reason> <code>", or "check <kind>".
  const lines = head.split(/\r?\n/);
  if (/^check [a-z]+$/.test(lines[0] || "")) {
    return { ...base, what: lines[0], outcome: "failed" };
  }
  const ended = lines.slice(1, 6).map((l) => /^ended (\S+) ?(\S*)$/.exec(l)).find(Boolean);
  if (ended) {
    base.what = lines[0] || base.what;
    base.outcome = ended[1] === "cancel" ? "stopped" : ended[1] === "exit" && ended[2] === "0" ? "done" : "failed";
  }
  return base;
}

/** The newest `limit` logs in the given reports folders: dated day folders and the old flat files, newest first. */
export function findLogs(folders: readonly string[], limit = 50): string[] {
  const found = new Map<string, number>();
  for (const folder of new Set(folders)) {
    let entries: fs.Dirent[];
    try {
      entries = fs.readdirSync(folder, { withFileTypes: true });
    } catch {
      // No reports folder yet: nothing from there.
      continue;
    }
    for (const entry of entries) {
      const full = path.join(folder, entry.name);
      try {
        if (entry.isDirectory() && /^\d{8}$/.test(entry.name)) {
          // A day folder: every .log in it is ours.
          for (const name of fs.readdirSync(full)) {
            if (name.endsWith(LOG_SUFFIX)) {
              found.set(path.join(full, name), fs.statSync(path.join(full, name)).mtimeMs);
            }
          }
        } else if (entry.isFile() && entry.name.endsWith(LEGACY_SUFFIX)) {
          // An old flat log from before the dated layout stays findable.
          found.set(full, fs.statSync(full).mtimeMs);
        }
      } catch {
        // A file removed while listing is simply not listed.
      }
    }
  }
  return [...found.entries()].sort((a, b) => b[1] - a[1] || b[0].localeCompare(a[0])).slice(0, limit).map(([file]) => file);
}

/** Where the tool's other logs live: the hub data folder, older data folders, and every reports folder searched. */
export interface OtherLogPlaces {
  /** The hub data folder (its `logs`, `llamacpp\logs` and `reports\errors.log` hold machine logs). */
  data: string;
  /** Older data folders that may still hold logs (the %LOCALAPPDATA% one), listed when they exist. */
  legacy: readonly string[];
  /** The reports folders (logFolders): a benchmark run folder under one of them is listed. */
  reports: readonly string[];
}

/** The kind of a machine log from its file name (the folder it sits in decides `bench`). */
export function kindOf(file: string): LogKind {
  const name = path.basename(file).toLowerCase();
  if (name.startsWith("daemon-") && name.endsWith(".jsonl")) {
    return "daemon";
  }
  if (name === "setup_fixes.jsonl") {
    return "setup";
  }
  if (name === "errors.log") {
    return "errors";
  }
  // llama-server's own log and the llama.cpp install attempts.
  if (name.includes("llama-server") || name.startsWith("llamacpp-install-")) {
    return "engine";
  }
  return "other";
}

/**
 * The tool's other logs, as files: the helper's `.jsonl` records and the setup changes in `<data>\logs`, the model
 * server logs there and in `<data>\llamacpp\logs`, `errors.log` in a reports folder, and one `results.jsonl` per
 * benchmark run folder under a reports folder. Why: the Logs tab listed only dated `.log` files, so these were
 * written but could not be found from the screen. Each file is listed once; a missing folder lists nothing.
 */
export function findOtherLogs(places: OtherLogPlaces): string[] {
  const files = new Set<string>();
  /** Add the files of `folder` whose names pass `keep`; a folder that cannot be read adds nothing. */
  const addFolder = (folder: string, keep: (name: string) => boolean): void => {
    let names: string[];
    try {
      names = fs.readdirSync(folder);
    } catch {
      return;
    }
    for (const name of names) {
      const full = path.join(folder, name);
      try {
        if (keep(name) && fs.statSync(full).isFile()) {
          files.add(full);
        }
      } catch {
        // Removed while listing: not listed.
      }
    }
  };
  for (const root of [places.data, ...places.legacy]) {
    addFolder(path.join(root, "logs"), (n) => n.endsWith(".jsonl") || n.endsWith(LOG_SUFFIX));
    addFolder(path.join(root, "llamacpp", "logs"), (n) => n.endsWith(LOG_SUFFIX));
  }
  for (const reports of places.reports) {
    addFolder(reports, (n) => n === "errors.log");
    let entries: fs.Dirent[];
    try {
      entries = fs.readdirSync(reports, { withFileTypes: true });
    } catch {
      continue;
    }
    for (const entry of entries) {
      // A day folder holds run logs (findLogs); any other folder with a results file is a benchmark run.
      if (entry.isDirectory() && !/^\d{8}$/.test(entry.name)) {
        addFolder(path.join(reports, entry.name), (n) => n === "results.jsonl");
      }
    }
  }
  return [...files];
}

/** Describe a machine log (kind, size, write time); its `what` is worded by the caller, which has the strings. */
export function describeOther(file: string): LogInfo {
  const bench = path.basename(file) === "results.jsonl";
  const info = describeLog(file);
  const kind: LogKind = bench ? "bench" : kindOf(file);
  // A bench row is named for its run folder: every run's file is called results.jsonl.
  return { ...info, kind, name: bench ? `${path.basename(path.dirname(file))}/results.jsonl` : info.name,
    what: bench ? path.basename(path.dirname(file)) : info.name, outcome: "unknown" };
}

/** Text of a log from byte `offset` (at most `most` bytes) and the next offset: a live tail. A first read shows the end. */
export function readFrom(file: string, offset: number, most = 256 * 1024): { text: string; next: number; size: number } {
  try {
    const size = fs.statSync(file).size;
    // A first read (offset 0) of a big log shows its newest part, not a megabyte from the top.
    const start = offset <= 0 ? Math.max(0, size - most) : Math.min(offset, size);
    const text = readPart(file, start, Math.min(most, size - start));
    return { text, next: start + Buffer.byteLength(text, "utf8"), size };
  } catch {
    return { text: "", next: offset, size: 0 };
  }
}
