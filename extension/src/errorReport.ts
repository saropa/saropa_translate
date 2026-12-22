/*
 * The one error-reporting facility of the extension (owner demand: errors are trapped and reported everywhere
 * non-trivial; failures used to be invisible: no log, no toast, no Output entry, no issue on screen).
 *
 * Every failure that is caught anywhere goes through reportError(context, err, options). It:
 *   a) writes one structured entry (time on the 12-hour clock, context, plain message, stack, paths, command, exit
 *      code, correlation id) to the "Saropa Translate" Output channel AND to a size-rotated log file in the hub data
 *      folder (reports/errors.log, errors.1.log ...);
 *   b) raises one VS Code error notification in plain words (what failed, why, what to do) with Show Output, Open Log
 *      and, when the failure has one, a fix button;
 *   c) returns a structured ReportedError, which the calling screen draws in ITS OWN card (never a top banner); the
 *      paths it lists are the screen's to make clickable;
 *   d) never throws and never loops (a sink that fails or calls back in is swallowed), and throttles identical
 *      repeats: the second to the Nth identical failure inside the window is counted and logged in one line, not shown
 *      again.
 *
 * Wrappers keep call sites short: safe (sync or async), safeHandler (webview messages, screen ops), safeCommand
 * (registered VS Code commands) here; safeSpawn (child processes) in safeSpawn.ts. installGlobalSafetyNet catches what
 * nothing wrapped (unhandledRejection, uncaughtException).
 *
 * No vscode import: the editor side (output channel, notification, file opener) is injected once by
 * configureErrorReporting, so every rule here has a unit test. Before it is configured (and in tests) entries go to
 * the console only.
 */
import * as fs from "fs";
import * as os from "os";
import * as path from "path";

import { cleanDetail, ended, thrownText } from "./causes";
import type { HubCrash } from "./hubCrash";
import { redact, stripAnsi } from "./logFile";
import { Translate } from "./types";

/** A button that clears the failure (its label names the act, never "OK"). */
export interface ErrorFix {
  label: string;
  run(): unknown;
}

/** What a call site knows about its failure, beyond the error itself. All text here is plain words, already translated. */
export interface ReportOptions {
  /**
   * Text that stands in for the message in the throttle key. A failure whose message carries a changing number (a line,
   * an index, a count) would otherwise never repeat by key and never be throttled; the caller passes the message with
   * those parts normalized.
   */
  throttleKey?: string;
  /** What failed, as a sentence ("The language list could not be read."). A generic sentence stands in. */
  what?: string;
  /** Why it failed, in plain words. The error's own first line, cleaned, stands in. */
  why?: string;
  /** What to do. A generic "open the log" sentence stands in. */
  todo?: string;
  /** Files or folders involved: listed in the log and returned for the screen's clickable links. */
  paths?: readonly string[];
  /** The command line of a child process (log only; never prose). */
  command?: string;
  /** A child process's exit code. */
  exitCode?: number | null;
  /** The last lines of a child's stderr (or the head of output that could not be read). */
  stderrTail?: string;
  /** The stack to log instead of the error's own (a failure that came from the webview page, rebuilt here). */
  stack?: string;
  /** A fix button for the notification (and the screen's card). */
  fix?: ErrorFix;
  /** No notification: the caller shows the failure itself (a card in the clicked control). The log entry is still written. */
  quiet?: boolean;
  /** "warning" for a failure that leaves the feature working, else "error". */
  severity?: "error" | "warning";
  /** The correlation id of an earlier report of the same failure, so a retry shares it. */
  id?: string;
  /** Child process facts (log only): its working folder, how long it ran, its pid, the signal that ended it. */
  cwd?: string;
  durationMs?: number;
  pid?: number;
  signal?: string;
  /** The last progress step the child reported before it failed ("Reading files, 3 of 9"). */
  lastStep?: string;
  /** The log the child itself wrote (its own log path), so the entry points at it. */
  childLog?: string;
  /** The id of the extension session and of the helper log it pairs with, so one failure is found in both logs. */
  session?: string;
}

/** The structured result of a report; the calling screen draws `text` in its own card. */
export interface ReportedError {
  /** Correlation id: in the log entry and the notification's "reference". */
  id: string;
  /** ISO time of this occurrence. */
  at: string;
  /** Where it happened, for the developer ("command saropaTranslate.refresh"); never shown as prose. */
  context: string;
  what: string;
  why: string;
  todo: string;
  /** what + why + todo as one paragraph: the sentence for a card or a notification. */
  text: string;
  /** Files and folders involved, for clickable links. */
  paths: string[];
  command?: string;
  exitCode?: number | null;
  stderrTail?: string;
  cwd?: string;
  durationMs?: number;
  pid?: number;
  signal?: string;
  lastStep?: string;
  childLog?: string;
  session?: string;
  stack?: string;
  /** How many times this same failure has been reported in this session (1 for the first). */
  count: number;
  /** The log file holding the entry, or null when it could not be written. */
  logFile: string | null;
  fix?: ErrorFix;
}

/** The editor side of reporting, injected once at activation. */
export interface ErrorSinks {
  t: Translate;
  /** The clock, injectable for tests. */
  now?: () => Date;
  /** A new correlation id, injectable for tests. */
  newId?: () => string;
  /** One multi-line entry for the Output channel. */
  channel(entry: string): void;
  /** The rotating log file, or a function that finds it (the data folder can change); null/absent: no file. */
  logFile?: string | (() => string | null) | null;
  /** Shows a notification and resolves with the clicked label (undefined when closed). */
  toast(severity: "error" | "warning", text: string, labels: string[], log?: string): PromiseLike<string | undefined>;
  /** Reveals the Output channel. */
  showOutput(): void;
  /** Opens the log file in an editor. */
  openLog(file: string): void;
  /** Puts the log file's path on the clipboard (Copy Path beside Open Log); absent: the notification offers no Copy Path. */
  copyPath?(file: string): void;
  /** Identical repeats inside this many milliseconds are counted, not shown again. */
  repeatWindowMs?: number;
}

/** Identical failures inside this window are one notification (the rest are counted). */
export const REPEAT_WINDOW_MS = 5 * 60_000;
/** The most distinct failures remembered for throttling, so a flood of different ones cannot grow the map without bound. */
const MAX_REMEMBERED = 200;
/** Cut for a stack or stderr tail in one entry. */
const MAX_BLOCK = 4000;
/** Rotating file: size that triggers a rotation and how many old files are kept. */
export const ROTATE_BYTES = 512 * 1024;
export const ROTATE_KEEP = 5;

let sinks: ErrorSinks | null = null;
/** What was said and when, per failure key, so identical repeats are counted. */
const seen = new Map<string, { count: number; lastToastAt: number; suppressed: number; firstHeldAt?: Date; lastHeldAt?: Date }>();
/** True while a report is being made: a sink that calls reportError again must not recurse. */
let reporting = false;

/** Point the facility at the editor (call once at activation). Returns a function that undoes it (tests, deactivation). */
export function configureErrorReporting(next: ErrorSinks): () => void {
  sinks = next;
  return () => {
    if (sinks === next) {
      sinks = null;
    }
  };
}

/**
 * Translate with the configured translator, for modules that have no Translate of their own (the helper service, the
 * schedulers). Before configuration it fills the {name} placeholders of the English text itself. Named `t` so the l10n
 * generator (tools/l10n.js) finds the strings.
 */
export function t(message: string, args?: Record<string, string | number>): string {
  if (sinks) {
    return sinks.t(message, args);
  }
  return args ? message.replace(/\{(\w+)\}/g, (whole, name: string) => (name in args ? String(args[name]) : whole)) : message;
}

/** Forget the throttle memory and the sinks (tests). */
export function resetErrorReporting(): void {
  sinks = null;
  seen.clear();
  reporting = false;
}

/** The log file of a data folder: reports/errors.log, rotated beside it. One definition for the writer and the openers. */
export function errorLogFile(dataFolder: string): string {
  return path.join(dataFolder, "reports", "errors.log");
}

/** The time as the screens show it: the 12-hour clock ("03:07:12 PM"), with the date in front. */
export function clock12(d: Date): string {
  const two = (n: number) => String(n).padStart(2, "0");
  const hour = d.getHours() % 12 || 12;
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(hour)}:${two(d.getMinutes())}:${two(d.getSeconds())} ${d.getHours() < 12 ? "AM" : "PM"}`;
}

/**
 * The UTC offset of a date as "+0200" / "-0500". Fix: log times had no zone, so a log read on another PC, or across a
 * daylight-saving change, could not be ordered against the helper's log (which writes ISO times with an offset).
 */
export function zoneOffset(d: Date): string {
  const minutes = -d.getTimezoneOffset();
  const abs = Math.abs(minutes);
  return `${minutes < 0 ? "-" : "+"}${String(Math.floor(abs / 60)).padStart(2, "0")}${String(abs % 60).padStart(2, "0")}`;
}

/** The 12-hour clock with its UTC offset: what every log entry's stamp uses. */
export function clock12Zoned(d: Date): string {
  return `${clock12(d)} ${zoneOffset(d)}`;
}

/** Append to a file that rotates by size; never throws. True when the text was written. */
export function appendRotating(file: string, text: string, maxBytes = ROTATE_BYTES, keep = ROTATE_KEEP): boolean {
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    let size = 0;
    try {
      size = fs.statSync(file).size;
    } catch {
      // No file yet: the first entry creates it.
    }
    // Rotate before the write that would pass the limit, so no file grows past it (a single huge entry aside).
    if (size > 0 && size + Buffer.byteLength(text, "utf8") > maxBytes) {
      const base = file.replace(/\.log$/, "");
      fs.rmSync(`${base}.${keep}.log`, { force: true });
      for (let n = keep - 1; n >= 1; n -= 1) {
        if (fs.existsSync(`${base}.${n}.log`)) {
          fs.renameSync(`${base}.${n}.log`, `${base}.${n + 1}.log`);
        }
      }
      fs.renameSync(file, `${base}.1.log`);
    }
    fs.appendFileSync(file, text, "utf8");
    return true;
  } catch {
    // A full disk or a locked file must not turn one failure into two; the Output channel still has the entry.
    return false;
  }
}

/** The first non-empty line of a text. */
function firstLine(text: string): string {
  return text.trim().split(/\r?\n/)[0] || "";
}

/** How many of a child's last stderr lines an entry keeps. */
const TAIL_LINES = 20;

/** The last *n* non-empty lines of a text (a child's stderr tail), joined again. */
export function lastLines(text: string, n: number): string {
  return text.split(/\r?\n/).filter((l) => l.trim()).slice(-n).join("\n");
}

/** Clean one block for the log: no color codes, no keys, cut to MAX_BLOCK. */
function block(text: string | undefined): string {
  return text ? redact(stripAnsi(text)).slice(-MAX_BLOCK) : "";
}

/** The hub crash a thrown value carries (HubError.crash), when it has one with words. */
function crashOf(err: unknown): HubCrash | null {
  const crash = (err as { crash?: unknown } | null | undefined)?.crash as Partial<HubCrash> | null | undefined;
  return crash && typeof crash === "object" && (typeof crash.what === "string" || typeof crash.why === "string") ? crash as HubCrash : null;
}

/** The stack of a thrown value, when it has one. */
function stackOf(err: unknown): string | undefined {
  const stack = (err as { stack?: unknown } | null | undefined)?.stack;
  return typeof stack === "string" && stack ? stack : undefined;
}

/** A correlation id when none was injected: short, unique enough to find one entry in a log. */
function randomId(): string {
  return Math.random().toString(16).slice(2, 10).padEnd(8, "0");
}

/**
 * Free memory and free disk at the time of a child failure, as one line: a hang or kill that came from a full disk or an
 * exhausted PC reads from it directly. Never throws (statfs may be missing on an older Node, or the folder gone).
 */
export function machineFacts(folder?: string): string {
  const gb = (n: number) => (n / 1024 ** 3).toFixed(1);
  const parts = [`free memory ${gb(os.freemem())} of ${gb(os.totalmem())} GB`, `extension heap ${(process.memoryUsage().rss / 1024 ** 2).toFixed(0)} MB`];
  try {
    if (folder) {
      const st = fs.statfsSync(folder);
      parts.push(`free disk ${gb(st.bavail * st.bsize)} GB on ${path.parse(path.resolve(folder)).root || folder}`);
    }
  } catch {
    // No disk figure: the memory figures still help.
  }
  return parts.join(", ");
}

/** The log entry of one occurrence: header line, then the facts, each on its own line. */
function entryText(e: ReportedError, level: string): string {
  const lines = [`[${clock12Zoned(new Date(e.at))}] ${level} #${e.id} ${e.context}`, `  what: ${e.what}`];
  if (e.why) {
    lines.push(`  why: ${e.why}`);
  }
  // The error's own raw message is kept whole here (the screen shows only its first cleaned line).
  if (e.command) {
    lines.push(`  command: ${e.command}`);
  }
  if (e.cwd) {
    lines.push(`  cwd: ${e.cwd}`);
  }
  if (e.exitCode !== undefined && e.exitCode !== null) {
    lines.push(`  exit code: ${e.exitCode}`);
  }
  if (e.signal) {
    lines.push(`  signal: ${e.signal}`);
  }
  if (e.pid !== undefined) {
    lines.push(`  child pid: ${e.pid}`);
  }
  if (e.durationMs !== undefined) {
    lines.push(`  duration: ${(e.durationMs / 1000).toFixed(1)} s`);
  }
  if (e.lastStep) {
    lines.push(`  last step: ${e.lastStep}`);
  }
  if (e.childLog) {
    lines.push(`  child log: ${e.childLog}`);
  }
  // A child failure (it has a command) also says what the PC had to give at that moment.
  if (e.command) {
    lines.push(`  machine: ${machineFacts(e.cwd)}`);
  }
  if (e.session) {
    lines.push(`  session: ${e.session}`);
  }
  if (e.paths.length) {
    lines.push(`  paths: ${e.paths.join("; ")}`);
  }
  if (e.count > 1) {
    lines.push(`  seen ${e.count} times this session`);
  }
  if (e.stderrTail) {
    lines.push("  stderr tail:", ...block(e.stderrTail).split(/\r?\n/).map((l) => `    ${l}`));
  }
  if (e.stack) {
    lines.push("  stack:", ...block(e.stack).split(/\r?\n/).map((l) => `    ${l}`));
  }
  return `${lines.join("\n")}\n`;
}

/** A plain object for the cases where reporting itself could not run; callers still get something to draw. */
function bare(context: string, err: unknown, options: ReportOptions): ReportedError {
  const message = firstLine(cleanDetail(safeText(err)));
  return { id: options.id ?? "00000000", at: new Date().toISOString(), context, what: options.what ?? "", why: options.why ?? message,
    todo: options.todo ?? "", text: [options.what, options.why ?? message, options.todo].filter(Boolean).join(" "),
    paths: [...(options.paths ?? [])], count: 1, logFile: null, ...(options.fix ? { fix: options.fix } : {}) };
}

/** thrownText that cannot throw (a getter on a hostile error object). */
function safeText(err: unknown): string {
  try {
    return thrownText(err);
  } catch {
    return "";
  }
}

/**
 * Report one failure everywhere it belongs and return it structured. Never throws, never recurses.
 *
 * `context` names the place for the developer ("command saropaTranslate.refresh", "screen run op startRun"); the user
 * text comes from `options`. Identical failures (same context and same first message line) inside the repeat window
 * are logged in one short line and counted; only the first (and the first after the window) raises a notification.
 */
export function reportError(context: string, err: unknown, options: ReportOptions = {}): ReportedError {
  const s = sinks;
  // Not configured yet (early startup, tests): the console is the only place; the caller still gets the object.
  if (!s) {
    const early = bare(context, err, options);
    try {
      console.error(`[saropa-translate] ${context}: ${early.text}`);
    } catch {
      // Nothing left to try.
    }
    return early;
  }
  // A sink that reports a failure of its own would loop; the inner failure is only written to the console.
  if (reporting) {
    const inner = bare(context, err, options);
    try {
      console.error(`[saropa-translate] ${context} (while reporting): ${inner.text}`);
    } catch {
      // Nothing left to try.
    }
    return inner;
  }
  reporting = true;
  try {
    return emit(s, context, err, options);
  } catch (inner) {
    // The reporter itself broke: fall back to the console and a plain object, never a throw.
    try {
      console.error(`[saropa-translate] error reporter failed: ${safeText(inner)}; original ${context}: ${safeText(err)}`);
    } catch {
      // Nothing left to try.
    }
    return bare(context, err, options);
  } finally {
    reporting = false;
  }
}

/** The body of reportError, split so the guard around it stays small. */
function emit(s: ErrorSinks, context: string, err: unknown, options: ReportOptions): ReportedError {
  const t = s.t;
  const now = (s.now ?? (() => new Date()))();
  const raw = safeText(err);
  const message = firstLine(raw);
  // The key of "the same failure": where it happened and what it said, so a loop's thousand repeats are one.
  const key = `${context}|${options.throttleKey ?? message}`;
  const prior = seen.get(key);
  const windowMs = s.repeatWindowMs ?? REPEAT_WINDOW_MS;
  const repeat = !!prior && now.getTime() - prior.lastToastAt < windowMs;
  const count = (prior?.count ?? 0) + 1;

  // A hub crash (a HubError that carries the helper's own what / why / todo) is worded with those plain sentences, not
  // with "http-500"; the caller's own words still win, and the hub's log path is listed so the card can link it.
  const crash = crashOf(err);
  const what = options.what ?? (crash?.what || t("Something in Saropa Translate did not work."));
  // The cleaned first line only: later lines are stack or validator output, which stay in the log.
  const detail = ended(cleanDetail(message));
  const why = options.why ?? (crash?.why || detail);
  const paths = [...(options.paths ?? [])];
  if (crash?.log && !paths.includes(crash.log)) {
    paths.push(crash.log);
  }
  const exitCode = options.exitCode !== undefined ? options.exitCode : crash?.exitCode ?? undefined;
  const id = options.id ?? (s.newId ?? randomId)();
  const reported: ReportedError = {
    id, at: now.toISOString(), context, what, why, todo: "", text: "", paths, count,
    logFile: null,
    ...(options.command ? { command: options.command } : {}),
    ...(exitCode !== undefined ? { exitCode } : {}),
    ...(options.stderrTail ? { stderrTail: lastLines(options.stderrTail, TAIL_LINES) } : {}),
    ...(options.cwd ? { cwd: options.cwd } : {}),
    ...(options.durationMs !== undefined ? { durationMs: options.durationMs } : {}),
    ...(options.pid !== undefined ? { pid: options.pid } : {}),
    ...(options.signal ? { signal: options.signal } : {}),
    ...(options.lastStep ? { lastStep: options.lastStep } : {}),
    ...(options.childLog ? { childLog: options.childLog } : {}),
    ...(options.session ? { session: options.session } : {}),
    // A stack the caller names wins: a page error is built here, so its own Error would show the wrong place.
    ...((options.stack ?? stackOf(err)) ? { stack: options.stack ?? stackOf(err) } : {}),
    ...(options.fix ? { fix: options.fix } : {}),
  };
  // The reference id is part of the default sentence, so the person can quote it.
  reported.todo = options.todo ?? (crash?.todo
    || t("Open [the log](log:last) to see the details. If it keeps happening, report it with reference {id}.", { id }));
  reported.text = [what, why, reported.todo].filter((x) => x).join(" ");

  // The file first, so the notification can offer Open Log only when the entry is really there.
  const level = options.severity === "warning" ? "WARN" : "ERROR";
  const file = typeof s.logFile === "function" ? safeCall(s.logFile) : s.logFile ?? null;
  if (repeat) {
    // Bug fix: only the toast used to be throttled, so a loop (a poll every 5 s) still wrote a file line and a channel
    // line per repeat (about 720 an hour). A repeat inside the window now writes nothing; it is counted, and the count
    // is written as one summary line when the window ends (below) with the next occurrence.
    if (prior) {
      prior.count = count;
      prior.suppressed += 1;
      // The span of the held repeats: the summary says when the first and the last happened ("x N, first .. last").
      prior.firstHeldAt = prior.firstHeldAt ?? now;
      prior.lastHeldAt = now;
    }
    // The caller's card still links the log the first entry went to.
    reported.logFile = file;
    return reported;
  }
  const entry = entryText(reported, level);
  // The window ended with repeats counted but unwritten: one summary line says how many, before the new entry.
  const hidden = prior?.suppressed ?? 0;
  const summary = hidden > 0
    ? `[${clock12Zoned(now)}] ${level} ${context}: x ${hidden} identical repeat${hidden === 1 ? "" : "s"} since the last entry (first ${clock12Zoned(prior?.firstHeldAt ?? now)}, last ${clock12Zoned(prior?.lastHeldAt ?? now)}): ${firstLine(redact(stripAnsi(message)))}\n`
    : "";
  if (file && appendRotating(file, summary + entry)) {
    reported.logFile = file;
  }
  safeCall(() => s.channel((summary + entry).replace(/\n$/, "")));

  if (prior) {
    prior.count = count;
  }
  // First sight, or the first after the window: remember it (bounded), then notify unless the caller shows it.
  const suppressed = prior?.suppressed ?? 0;
  if (!prior && seen.size >= MAX_REMEMBERED) {
    // The oldest remembered failure makes room; a Map keeps insertion order.
    const oldest = seen.keys().next().value;
    if (oldest !== undefined) {
      seen.delete(oldest);
    }
  }
  seen.set(key, { count, lastToastAt: now.getTime(), suppressed: 0 });
  if (!options.quiet) {
    notify(s, reported, options.severity ?? "error", suppressed);
  }
  return reported;
}

/** Call something whose failure must not matter here. */
function safeCall<T>(fn: () => T): T | null {
  try {
    return fn();
  } catch {
    // The caller's own failure is already reported; a failing sink adds nothing it could act on.
    return null;
  }
}

/** The notification with its buttons; a click runs after the notification closes. */
function notify(s: ErrorSinks, e: ReportedError, severity: "error" | "warning", suppressed: number): void {
  const t = s.t;
  const showOutput = t("Show Output");
  const openLog = t("Open Log");
  const copyPath = t("Copy Path");
  // Copy Path only where there is a log to point to and a sink that can copy, so the button is never a dead end.
  const copyOffered = Boolean(e.logFile && s.copyPath);
  const labels = [showOutput, ...(e.logFile ? [openLog] : []), ...(copyOffered ? [copyPath] : []), ...(e.fix ? [e.fix.label] : [])];
  // A failure that came back after the window says so, so a long-running problem reads as one, not as new.
  const text = suppressed > 0 ? t("{text} It happened {count} more times since the last notice.", { text: e.text, count: suppressed }) : e.text;
  const shown = safeCall(() => s.toast(severity, text, labels, e.logFile ?? undefined));
  if (!shown) {
    return;
  }
  shown.then((picked) => {
    // Each button is its own try: one failing action must not hide the others or throw into the promise chain.
    if (picked === showOutput) {
      safeCall(() => s.showOutput());
    } else if (picked === openLog && e.logFile) {
      const file = e.logFile;
      safeCall(() => s.openLog(file));
    } else if (picked === copyPath && e.logFile && s.copyPath) {
      // The same file Open Log opens, its path on the clipboard.
      const file = e.logFile;
      const copy = s.copyPath;
      safeCall(() => copy(file));
    } else if (picked && e.fix && picked === e.fix.label) {
      const fix = e.fix;
      safeCall(() => fix.run());
    }
  }, () => {
    // A notification that failed to show is not worth a second failure; the entry is in the log and the channel.
  });
}

// ---- wrappers -------------------------------------------------------------------------

/** Options of the wrappers: the report options, plus a callback with the structured error (a screen draws it in its card). */
export interface SafeOptions extends ReportOptions {
  onError?: (e: ReportedError) => void;
}

/** True for a promise or any thenable. */
function isThenable(value: unknown): value is PromiseLike<unknown> {
  return !!value && typeof (value as { then?: unknown }).then === "function";
}

/** Report and hand the structured error to the caller's callback (itself guarded). */
function fail(context: string, err: unknown, options: SafeOptions | undefined): undefined {
  const reported = reportError(context, err, options);
  if (options?.onError) {
    safeCall(() => options.onError?.(reported));
  }
  return undefined;
}

/**
 * Run `fn`; a throw (sync) or rejection (async) is reported and becomes `undefined`. The one wrapper for anything that
 * must not take its caller down; the caller learns of the failure by `onError` or by the undefined result.
 */
export function safe<T>(context: string, fn: () => Promise<T>, options?: SafeOptions): Promise<T | undefined>;
export function safe<T>(context: string, fn: () => T, options?: SafeOptions): T | undefined;
export function safe(context: string, fn: () => unknown, options?: SafeOptions): unknown {
  try {
    const result = fn();
    // An async function's failure arrives as a rejection, not a throw: it needs the same trap.
    if (isThenable(result)) {
      return Promise.resolve(result).then((v) => v, (err) => fail(context, err, options));
    }
    return result;
  } catch (err) {
    return fail(context, err, options);
  }
}

/** Wrap a message handler or screen op: every call is `safe`, so one bad message never breaks the listener. */
export function safeHandler<A extends unknown[], R>(context: string, fn: (...args: A) => R, options?: SafeOptions): (...args: A) => R | undefined | Promise<Awaited<R> | undefined> {
  return (...args: A) => safe(context, () => fn(...args), options) as R | undefined | Promise<Awaited<R> | undefined>;
}

/** Wrap a registered VS Code command: a failing command reports itself instead of VS Code's generic "command failed". */
export function safeCommand<A extends unknown[], R>(id: string, fn: (...args: A) => R, options?: SafeOptions): (...args: A) => R | undefined | Promise<Awaited<R> | undefined> {
  return safeHandler(`command ${id}`, fn, options);
}

// ---- global safety net --------------------------------------------------------------------

/** The part of `process` the safety net uses (a fake in tests). */
export interface ProcessLike {
  on(event: "unhandledRejection", fn: (reason: unknown) => void): unknown;
  on(event: "uncaughtException", fn: (err: Error) => void): unknown;
  off(event: "unhandledRejection", fn: (reason: unknown) => void): unknown;
  off(event: "uncaughtException", fn: (err: Error) => void): unknown;
}

/**
 * Catch what nothing wrapped. The extension host is shared by every extension, so only failures that belong to this one
 * (`belongs`: its stack names this extension's folder) are reported; the others are left to the host. Returns the
 * function that removes the listeners.
 */
export function installGlobalSafetyNet(proc: ProcessLike, belongs: (err: unknown) => boolean): () => void {
  const onRejection = (reason: unknown): void => {
    if (safeCall(() => belongs(reason))) {
      reportError("unhandled rejection", reason, { what: sinks?.t("Something in Saropa Translate failed in the background.") });
    }
  };
  const onException = (err: Error): void => {
    if (safeCall(() => belongs(err))) {
      reportError("uncaught exception", err, { what: sinks?.t("Something in Saropa Translate stopped unexpectedly.") });
    }
  };
  // These two ARE the last-resort listeners: each body guards itself with safeCall and reportError never throws, so a
  // listener that wraps them again would only hide this module's own bugs.
  proc.on("unhandledRejection", onRejection);
  proc.on("uncaughtException", onException);
  return () => {
    proc.off("unhandledRejection", onRejection);
    proc.off("uncaughtException", onException);
  };
}
