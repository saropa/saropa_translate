/*
 * The check scheduler (contract C-C, plan 4A.2 to 4A.4). It decides when each read-only check runs,
 * keeps its result (memory and the data-folder cache) and tells screens and the sidebar about
 * progress and results.
 *
 * Rules it enforces:
 *   - order: the prerequisite check (Python, tool files, open folder) runs first; no other kind runs
 *     until it passed, because without Python nothing can run (the screen shows the card instead);
 *   - one run of each kind at a time; a trigger while it runs marks it to run once more at the end,
 *     so triggers never stack up; a change only to the suite's `.saropa/` folder during a run marks
 *     the kind stale instead, so sibling tools' envelope writes cannot chain runs end to end;
 *   - a window focus runs a kind only when its result is due, and never queues behind a run;
 *   - a result that holds for the whole PC (engines) is shared between windows while it is fresh;
 *   - file changes are debounced (watch.ts) and only rerun kinds whose patterns match;
 *   - a kind whose `after` lists another reruns when that one succeeds (history after project);
 *   - a failed run keeps the last good data beside the failure line;
 *   - a result made for a project that is no longer open is thrown away;
 *   - fixture mode (screenshots) freezes it: nothing runs and every result comes from files.
 *
 * No vscode import: the extension injects the context, cache, timers and file watcher.
 */
import { ChildProcess, SpawnOptions } from "child_process";

import { checkName } from "../activity";
import { pickCause } from "../causes";
import { groupOptions, killTree, noteSpawned } from "../processTree";
import { redact, stripAnsi } from "../logFile";
import { Cause, ProgressEvent, ProgressStream, reasonLine } from "../progressLine";
import { TailBuffer } from "../tailBuffer";
import { CheckCache, LOCK_HEARTBEAT_MS } from "./cache";
import { CheckContext, CheckDefinition, CheckFailed, CheckStep, CheckKind, CheckResult, CliDiag, CliResult, Disposable, NotBuiltError, PrereqData } from "./types";
import { FileWatch, Timers, matchesAny } from "./watch";
import { PROJECT_FOLDER, SHARED_FOLDER } from "../projectFolder";
import { reportError, safe, safeHandler, t } from "../errorReport";
import { crashFromValue, crashSentence } from "../hubCrash";

/**
 * The most one check child may print; a check prints a JSON document, rarely more than a few megabytes.
 * A command that prints more is stopped: a document without its start cannot be read, and parsing
 * something this large would block the extension host anyway.
 */
export const MAX_CHECK_OUTPUT = 50_000_000;
/**
 * Longest a read-only check child may run before it is stopped (a hang must not block its kind forever).
 * Fix (owner report 2026-12-08): 30 minutes per child let one six-step Review check spin for over an hour
 * with nothing on screen. Ten minutes is about three times the slowest child seen on the largest project
 * (contacts, the first run that fills the kept findings record); a child past it ends as a timeout, which
 * stops the spinner and shows the failure card. One home for the number: the extension and the watchdog read it here.
 */
export const CHECK_TIMEOUT_MS = 10 * 60 * 1000;
/**
 * The wall-clock limit of a whole check run (all its steps), counted from the moment it began. Twice the child limit:
 * a run is several steps in a row, so the child timer alone cannot bound it, and a timer does not count the time a
 * suspended PC slept, so only the wall clock can say "this has run for an hour".
 */
export const WATCHDOG_MS = 2 * CHECK_TIMEOUT_MS;
/** How often the watchdog compares the wall clock with the limit; a wake from sleep is noticed at the next look. */
const WATCHDOG_POLL_MS = 15_000;

/**
 * Ends a child and everything it started, including grandchildren whose parent already exited (processTree.ts reads
 * the process table first, so those are found too). Only the process id this extension spawned and the pids below it
 * are ever named: no other process is touched.
 */
export function killChildTree(child: ChildProcess): void {
  killTree(child, {
    // Logged quietly with the other kill outcomes: when no process list could be read, only the live tree was ended.
    onDegraded: () => reportError("check child", new Error(
      "The Windows process list could not be read, so only the check's own processes were ended; helper processes it started may still be running."),
      { quiet: true, severity: "warning" }),
  });
}

/**
 * The check children this extension spawned, by kind, so Stop ends exactly those and nothing else. A kind that was
 * stopped refuses further children until its next run, so a check with several steps cannot start the next step
 * after Stop.
 */
export class ChildRegistry {
  private readonly byKind = new Map<CheckKind, Set<ChildProcess>>();
  private readonly cancelled = new WeakSet<ChildProcess>();
  private readonly blocked = new Set<CheckKind>();

  constructor(private readonly kill: (child: ChildProcess) => void = killChildTree) {}

  /** A new run of the kind may spawn again. */
  reset(kind: CheckKind): void {
    this.blocked.delete(kind);
  }

  /** Remember a spawned child; the returned handle forgets it and says whether it was stopped on purpose. */
  track(kind: CheckKind, child: ChildProcess): { done(): void; cancelled(): boolean } {
    let set = this.byKind.get(kind);
    if (!set) {
      set = new Set();
      this.byKind.set(kind, set);
    }
    const mine = set;
    mine.add(child);
    // A step started after Stop is ended at once.
    if (this.blocked.has(kind)) {
      this.stop(child);
    }
    return { done: () => { mine.delete(child); }, cancelled: () => this.cancelled.has(child) };
  }

  /** End every child of the kind; returns how many were running. */
  killKind(kind: CheckKind): number {
    this.blocked.add(kind);
    const list = [...(this.byKind.get(kind) ?? [])];
    list.forEach((child) => this.stop(child));
    return list.length;
  }

  private stop(child: ChildProcess): void {
    this.cancelled.add(child);
    try {
      this.kill(child);
    } catch {
      // A child that is already gone cannot be ended twice; the run settles on its close event anyway.
    }
  }
}

/** Why a run was ended from outside: the person pressed Stop, or the watchdog's wall-clock limit passed. */
class Aborted extends Error {
  constructor(readonly why: "cancelled" | "watchdog") {
    super(why);
  }
}

/**
 * How long a failed result stands before opening a tab tries the check again. Long enough that tab
 * switching does not repeat a failure (and its log); short enough that a passing cause clears itself.
 */
export const FAILED_RETRY_MS = 5 * 60 * 1000;

/**
 * First wait after a check ended in a timeout before any automatic trigger (focus, the repeat timer, a file change,
 * `after`, a rerun) may start it again. Fix (health timeouts, 124 in one log): a timed-out command was queued again
 * by the next window focus and every ten minutes, so the same hang filled the evening and every rerun slowed the
 * other checks. Each further timeout in a row doubles the wait, up to BACKOFF_MAX_MS. Refresh ignores it.
 */
export const BACKOFF_BASE_MS = 5 * 60 * 1000;
/** The longest wait after repeated timeouts: an hour, so a recovered PC is noticed within the hour. */
export const BACKOFF_MAX_MS = 60 * 60 * 1000;

/** The wait after the *streak*-th timeout in a row (1 = the first): 5, 10, 20, 40 minutes, then an hour. */
export function backoffMs(streak: number): number {
  return Math.min(BACKOFF_MAX_MS, BACKOFF_BASE_MS * 2 ** Math.max(0, streak - 1));
}

/**
 * Why a failed check command failed: what the tool named, else a start failure or the time limit,
 * else its own last error line as an unknown cause. Undefined when it said nothing at all.
 */
export function checkCause(r: CliResult): Cause | undefined {
  if (r.cause) {
    return r.cause;
  }
  if (r.reason === "spawn") {
    return { code: "python_missing", facts: {} };
  }
  if (r.reason === "timeout") {
    return { code: "timeout", facts: {} };
  }
  const line = reasonLine(r.stderr.split("\n"));
  return line ? { code: "unknown", facts: { detail: line } } : undefined;
}

/**
 * The failure line of a check whose command hit the time limit. It says what failed, why and what to do: the card
 * shows it with the log (Open Log), so the person has the next step without a command name or a path in the words.
 */
export function timeoutLine(kind: CheckKind, waitMinutes: number, limitMs: number = CHECK_TIMEOUT_MS): string {
  // limitMs: the watchdog passes its own (longer) wall-clock limit so the sentence names the time that really passed.
  return t("{name} took longer than {minutes} minutes and was stopped. Nothing was changed. It reads the whole project, so a busy PC or a very large history file makes it slow. It runs again by itself in {wait} minutes; press Refresh to run it now, or open the log to see the step it stopped in.",
    { name: checkName(kind, t), minutes: String(Math.round(limitMs / 60000)), wait: String(waitMinutes) });
}

/**
 * The log line naming the last progress step a check reached before it was stopped, or "" when it reported none.
 * Fix: only the child-timeout path wrote this, so a watchdog stop left a log with no step to blame.
 */
export function lastStepLine(reached: { label: string; done?: number; total?: number } | null | undefined): string {
  if (!reached) {
    return "";
  }
  const count = reached.done !== undefined ? ` (${reached.done} of ${reached.total ?? "?"})` : "";
  return `Last step reached: ${reached.label}${count}\n\n`;
}

/** How many of a failed command's last stderr lines are logged, and the longest one kept. */
const STDERR_LINES = 8;
const STDERR_WIDTH = 300;

/** A command's name for the log: its first two words that are not paths or options, never values. */
function commandName(args: readonly string[]): string {
  // The script path comes first for `cli` calls; the subcommand words are the first two that are not paths.
  return args.filter((a) => !/[\\/]/.test(a) && !a.startsWith("-")).slice(0, 2).join(" ") || "command";
}

/**
 * One log line for a finished check command: the kind, the subcommand, how it ended and the seconds it
 * took. Used so a slow check can be told from a hang.
 */
export function cliLogLine(kind: CheckKind, args: readonly string[], r: CliResult, ms: number): string {
  // An exit names its code; a timeout, start failure or cancel names itself.
  const end = r.reason === "exit" ? `exit ${r.code ?? "?"}` : r.reason;
  return `check ${kind}: ${commandName(args)} ${end} in ${(ms / 1000).toFixed(1)} s`;
}

/**
 * The lines that explain a command that did not end well: a timeout or start failure said as such, then
 * the end of its stderr with keys and secrets removed. Empty for exit 0. "Warning:" and "Error:" are the
 * words Saropa Log Capture colors a line by.
 */
export function cliTroubleLines(kind: CheckKind, args: readonly string[], r: CliResult): string[] {
  if (r.reason === "exit" && r.code === 0) {
    return [];
  }
  const what = `check ${kind}: ${commandName(args)}`;
  const lines: string[] = [];
  if (r.reason === "timeout") {
    lines.push(`Warning: ${what} did not answer within the time limit and was stopped`);
  } else if (r.reason === "spawn") {
    lines.push(`Error: ${what} could not start`);
  } else if (r.reason === "exit" && r.code !== 1) {
    // Exit 1 is how several commands say "texts were found"; any other code is a fault.
    // Plain words (style guide 7.15: no "exit code" wording in text a person can reach, and this line lands in the
    // Output channel and the log the screens link to); the number stays so the failure can still be looked up.
    lines.push(`Warning: ${what} stopped with an error (code ${r.code ?? "unknown"})`);
  }
  // Redacted before it is cut: a secret split across the cut would no longer be recognized.
  const tail = redact(stripAnsi(r.stderr), process.env).split(/\r?\n/).filter((l) => l.trim()).slice(-STDERR_LINES);
  return lines.concat(tail.map((l) => `${what} stderr: ${l.slice(0, STDERR_WIDTH)}`));
}

/** The last stderr lines kept for a failure's log, and the raw text kept to cut them from. */
const DIAG_LINES = 20;
const DIAG_RAW_CHARS = 16_000;

/** "Reading files, 3 of 9" for the last progress event a child reported; undefined when it reported none. */
export function stepText(event: ProgressEvent | null | undefined): string | undefined {
  if (!event) {
    return undefined;
  }
  const count = event.done !== undefined ? ` (${event.done} of ${event.total ?? "?"})` : "";
  return `${event.label}${event.item ? `, ${event.item}` : ""}${count}`;
}

/**
 * The log lines that make a failed command debuggable: its whole command line, folder, process id, signal, how long it
 * ran, the last step it reported and the end of its stderr. Empty for a command that ended well or has no facts.
 * Fix: a timeout logged only "check command timeout" with nothing to start from.
 */
export function cliDiagLines(kind: CheckKind, args: readonly string[], r: CliResult): string[] {
  const d = r.diag;
  if (!d || (r.reason === "exit" && (r.code === 0 || r.code === 1))) {
    return [];
  }
  const what = `check ${kind}: ${commandName(args)}`;
  const lines = [`${what} command: ${d.command}`, `${what} cwd: ${d.cwd}`,
    `${what} child pid ${d.pid ?? "-"}, exit ${r.code ?? "none"}${d.signal ? `, signal ${d.signal}` : ""}, ran ${(d.durationMs / 1000).toFixed(1)} s`,
    `${what} last step: ${d.lastStep ?? "none reported"}`];
  // The end of stderr is already logged by cliTroubleLines when the child printed plain lines; progress-only output
  // (the common timeout) is only here, so it is listed too, redacted by the caller that built it.
  d.stderrLines.forEach((l) => lines.push(`${what} output: ${l.slice(0, STDERR_WIDTH)}`));
  return lines;
}

/** The failure log's facts block for one failed command (see cliDiagLines); times carry the UTC offset. */
export function diagBlock(kind: CheckKind, d: CliDiag & { exitCode: number | null }, at: Date): string {
  return [`Check: ${kind}`, `Logged: ${at.toISOString()}`, `Command: ${d.command}`, `Working folder: ${d.cwd}`,
    `Child process id: ${d.pid ?? "none"}`, `Exit code: ${d.exitCode ?? "none"}`, `Signal: ${d.signal ?? "none"}`,
    `Ran for: ${(d.durationMs / 1000).toFixed(1)} s`, `Last step reported: ${d.lastStep ?? "none"}`,
    `Last ${d.stderrLines.length} stderr lines:`, ...d.stderrLines.map((l) => `  ${l}`), "", ""].join("\n");
}

/**
 * Run one read-only check child: no shell, no stdin, stdout kept whole for the JSON, stderr read for
 * progress lines. The caller builds the environment (without the owner go-ahead). Never rejects.
 */
export function runCheckChild(spawn: (file: string, args: string[], o: SpawnOptions) => ChildProcess, file: string, args: string[],
                              o: { cwd: string; env: Record<string, string>; timeoutMs: number; progress(event: ProgressEvent): void;
                                   maxOutput?: number;
                                   /** Called with the spawned child; the handle lets Stop find it and tells a Stop from a crash. */
                                   track?(child: ChildProcess): { done(): void; cancelled(): boolean } }): Promise<CliResult> {
  return new Promise((resolve) => {
    const max = o.maxOutput ?? MAX_CHECK_OUTPUT;
    // Chunks are only collected here and joined once at the end (see TailBuffer for the freeze this fixes).
    const out = new TailBuffer(max);
    let settled = false;
    let timedOut = false;
    // The wall-clock start and the raw end of stderr (progress lines too), kept for the failure's diagnosis.
    const began = Date.now();
    let rawTail = "";
    let endSignal: string | undefined;
    const stream = new ProgressStream(o.progress);
    let child: ChildProcess;
    let handle: { done(): void; cancelled(): boolean } | undefined;
    const finish = (code: number | null, reason: CliResult["reason"], error = "") => {
      // close and error can both arrive; only the first end counts.
      if (settled) {
        return;
      }
      settled = true;
      clearTimeout(timer);
      // Fix (owner report: "Progress over time" ran 1:02:34 with no way out): everything after this point can throw
      // (the stream, the buffer, the cause picker, the error report), and then resolve was never called, so the caller
      // waited for ever. Whatever happens below, the promise is settled with the reason the child ended for.
      try {
        finishChecked(code, reason, error);
      } catch (err) {
        resolve({ code, stdout: "", stderr: String((err as Error)?.message || err), json: null, reason });
      }
    };
    const finishChecked = (code: number | null, reason: CliResult["reason"], error: string) => {
      handle?.done();
      stream.end();
      const stderr = stream.otherLines().concat(error ? [error] : []).join("\n");
      // What a log needs to debug this child: command, folder, pid, signal, duration, last step, last 20 stderr lines.
      const diag: CliDiag = { command: [file, ...args].join(" "), cwd: o.cwd, ...(child?.pid !== undefined ? { pid: child.pid } : {}),
        ...(endSignal ? { signal: endSignal } : {}), durationMs: Date.now() - began,
        ...(stepText(stream.latest) ? { lastStep: stepText(stream.latest) } : {}),
        stderrLines: redact(stripAnsi(rawTail), process.env).split(/\r?\n/).filter((l) => l.trim()).slice(-DIAG_LINES) };
      // An over-long answer has lost its start, so none of it is handed on (nor written to a failure log).
      const stdout = out.overflowed ? "" : out.text();
      let json: unknown = null;
      try {
        json = stdout.trim() ? JSON.parse(stdout) : null;
      } catch (err) {
        // Not JSON: the kind decides what that means (usually a failed check with the stderr line). The head of the
        // output is logged too, so a tool that printed prose or a traceback instead of JSON is visible afterwards.
        json = null;
        reportError("check output not json", err, { quiet: true, severity: "warning", command: [file, ...args].join(" "),
          exitCode: code, stderrTail: stdout.slice(0, 1000),
          what: t("A check printed an answer that could not be read."),
          todo: t("Open [the log](log:last) to see what it printed.") });
      }
      // A check command that crashed prints the hub's crash envelope (hub/crash.py, exit code 70) instead of its answer; its
      // plain what and why become the cause when no cause line named one, so the card reads words, not a traceback tail.
      const crash = code !== 0 ? crashFromValue(json) : null;
      const cause = pickCause(stream.causes()) ?? (crash ? { code: "unknown", facts: { detail: crashSentence(crash) } } : undefined);
      // A check that could not start, timed out or overflowed is a failure whatever the kind makes of it; a plain non-zero
      // exit is an answer the kind reads, so it is not reported here. Quiet: the check's own card says it, the log has the tail.
      if (crash) {
        reportError("check child crash", new Error(crash.detail || crashSentence(crash)), { quiet: true, severity: "warning", exitCode: code,
          what: crash.what || undefined, ...(crash.why ? { why: crash.why } : {}), ...(crash.todo ? { todo: crash.todo } : {}),
          ...(crash.log ? { paths: [crash.log] } : {}), command: diag.command, stderrTail: crash.detail,
          cwd: diag.cwd, durationMs: diag.durationMs, ...(diag.pid !== undefined ? { pid: diag.pid } : {}), ...(diag.lastStep ? { lastStep: diag.lastStep } : {}) });
      } else if (reason === "spawn" || reason === "timeout" || error) {
        // The message names the subcommand, so each kind's timeout is its own entry in the throttle (they all shared one
        // line, "check command timeout", 274 times in one log). The tail is the raw end of stderr, progress lines
        // included: a child that only printed progress still shows where it was.
        reportError("check child", new Error(error || `check ${commandName(args)} ${reason} after ${(diag.durationMs / 1000).toFixed(0)} s`),
          { quiet: true, exitCode: code, command: diag.command, cwd: diag.cwd, durationMs: diag.durationMs,
            throttleKey: error || `check ${commandName(args)} ${reason}`,
            ...(diag.pid !== undefined ? { pid: diag.pid } : {}), ...(diag.signal ? { signal: diag.signal } : {}),
            ...(diag.lastStep ? { lastStep: diag.lastStep } : {}), stderrTail: diag.stderrLines.join("\n") || stderr, severity: "warning",
            what: t("A check command did not finish."),
            why: reason === "timeout" ? t("It did not answer within {minutes} minutes and was stopped.", { minutes: String(Math.round(o.timeoutMs / 60000)) }) : undefined,
            todo: t("Open [the log](log:last) to see the command, the step it stopped in and its last output.") });
      }
      resolve({ code, stdout, stderr, json, reason, diag, ...(cause ? { cause } : {}) });
    };
    const timer = setTimeout(() => {
      // The timer body is trapped: a kill that throws must not escape as an uncaught exception, and the check must
      // still end (finish runs after the trap whatever happened).
      safe("check child timeout", () => {
        timedOut = true;
        // Said in the failure log in place of a signal: the extension ended it, not the system.
        endSignal = endSignal ?? "ended by the extension at the time limit";
        // The whole tree, not only the launcher: a grandchild holding the pipes is what made a hang last for an hour.
        if (child) {
          killChildTree(child);
        }
      }, { quiet: true, severity: "warning", what: t("A check that ran too long could not be stopped.") });
      finish(null, "timeout");
    }, o.timeoutMs);
    try {
      // POSIX: its own process group, so Stop, the timeout and the watchdog can end the group (processTree.ts).
      const options = { cwd: o.cwd, env: o.env, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] as SpawnOptions["stdio"], ...groupOptions() };
      child = spawn(file, args, options);
      noteSpawned(child, options);
      handle = o.track?.(child);
    } catch (err) {
      finish(null, "spawn", String((err as Error)?.message || err));
      return;
    }
    child.stdout?.setEncoding("utf8");
    child.stderr?.setEncoding("utf8");
    // Every listener body is trapped (quiet, warning: the check's own card tells the person). A body that throws before
    // it could end the run ends it here with the failure text, so the caller never waits for a check that cannot finish.
    child.stdout?.on("data", safeHandler("check stdout", (chunk: string) => {
      // Chunks still in the pipe after the command was stopped are not collected.
      if (settled) {
        return;
      }
      out.push(chunk);
      // Past the cap the answer is unusable: stop the command now instead of reading the rest of it.
      if (out.overflowed) {
        killChildTree(child);
        finish(null, "exit", `The command printed more than ${max} characters and was stopped.`);
      }
    }, { quiet: true, severity: "warning", what: t("A check's answer could not be read."),
      onError: (e) => finish(null, "exit", e.why || "The check output could not be read.") }));
    // The progress handler: a malformed progress line must cost one report line, never the check.
    child.stderr?.on("data", safeHandler("check progress", (chunk: string) => {
      // Raw end of stderr, capped, for the failure log; the stream below still splits progress from plain lines.
      rawTail = (rawTail + String(chunk)).slice(-DIAG_RAW_CHARS);
      stream.push(String(chunk));
    },
      { quiet: true, severity: "warning", what: t("A check's progress could not be read.") }));
    child.on("error", safeHandler("check error event", (err: Error) => finish(null, "spawn", err.message),
      { quiet: true, what: t("A check could not be started."), onError: (e) => finish(null, "spawn", e.why) }));
    // A child ended by Stop closes with no code; it is named a cancel, not a crash, so nothing reports it as a failure.
    child.on("close", safeHandler("check close event", (code: number | null, signal?: NodeJS.Signals | null) => {
      endSignal = signal || undefined;
      finish(typeof code === "number" ? code : null,
      handle?.cancelled() ? "cancel" : timedOut ? "timeout" : "exit");
    }, { quiet: true, what: t("The end of a check could not be read."), onError: (e) => finish(null, "exit", e.why) }));
  });
}

/**
 * True when a relative path lies in the suite's shared `.saropa/` folder (the diagnostics envelopes of
 * Saropa Translate, Saropa Lints and the other sibling tools). Not this tool's folder inside it, which
 * holds the project settings and must rerun the check at once. Case-insensitive for Windows.
 */
export function isSuiteFile(rel: string): boolean {
  const lower = rel.toLowerCase();
  return lower.startsWith(`${SHARED_FOLDER}/`) && !lower.startsWith(`${PROJECT_FOLDER}/`);
}

/** What the scheduler needs from its host. */
export interface SchedulerDeps {
  definitions: readonly CheckDefinition[];
  /** Build the context one run of a kind gets; `progress` is where its progress lines go. */
  context(kind: CheckKind, progress: (event: ProgressEvent) => void, previous: CheckResult | null): CheckContext;
  /** The data-folder cache, or null (tests may run without one). */
  cache: CheckCache | null;
  timers: Timers;
  now(): Date;
  /** The open project folder, for the file watch. */
  folder(): string | null;
  /** Write the log of a failed automatic check (choice C6) and return its path; undefined when none was written. */
  failureLog?(kind: CheckKind, text: string): string | undefined;
  /** A diagnostic line: the extension's own log, and Saropa Log Capture when it is installed. */
  log?(line: string): void;
  /** A check began or ended: a separator in logs that can show one (Saropa Log Capture's markers). */
  mark?(text: string): void;
  /** Fixture mode: these results are served and nothing ever runs. */
  frozen?: ReadonlyMap<CheckKind, CheckResult> | null;
  /** True while this window is in front. Absent: always in front (tests, older callers). */
  focused?(): boolean;
  /** The debounce delay; the default is plan 4A.4's 2 seconds. */
  debounceMs?: number;
  /** The children this host spawned for checks; Stop and the watchdog end exactly those. Absent: nothing to end. */
  children?: ChildRegistry;
  /** The wall-clock limit of one run; the default is WATCHDOG_MS. Tests shorten it. */
  watchdogMs?: number;
}

type ProgressCallback = (kind: CheckKind, event: ProgressEvent | null) => void;
type ResultCallback = (result: CheckResult) => void;

/** True when the prerequisite result lets other kinds run (Python and the tool files are there). */
export function prereqReady(result: CheckResult | null): boolean {
  const data = result?.ok ? (result.data as PrereqData | null) : null;
  return !!data && data.python.ok && data.tool.found;
}

/** How often a window waiting on another window's machine-wide check looks again. */
const LOCK_POLL_MS = 3000;

/** A declared step of a running check, with the ISO time it began. */
export interface RunningStep extends CheckStep {
  since: string;
}

export class Scheduler {
  private readonly defs = new Map<CheckKind, CheckDefinition>();
  private readonly results = new Map<CheckKind, CheckResult>();
  private readonly running = new Set<CheckKind>();
  private readonly rerun = new Set<CheckKind>();
  /** Kinds asked for before the prerequisite check passed; they run when it does. */
  private readonly waiting = new Set<CheckKind>();
  private readonly current = new Map<CheckKind, ProgressEvent>();
  /** When each running kind began (ISO), for the activity line's elapsed time. */
  private readonly began = new Map<CheckKind, string>();
  /** The command step each running kind declared last, with when it began (ISO, the same clock as `began`). */
  private readonly stepOf = new Map<CheckKind, RunningStep>();
  /** The way out of each running kind's wait: Stop and the watchdog end the run through it. */
  private readonly aborters = new Map<CheckKind, (why: "cancelled" | "watchdog") => void>();
  /** Kinds the person stopped, with the time (ISO); the header says so until the kind runs again. */
  private readonly stoppedAt = new Map<CheckKind, string>();
  private readonly progressCbs = new Set<ProgressCallback>();
  private readonly resultCbs = new Set<ResultCallback>();
  /** Repeating timers of kinds with everyMs, while a screen shows them. */
  private readonly repeats = new Map<CheckKind, unknown>();
  /** Bumped when the project changes, so results of the old project are dropped. */
  private generation = 0;
  /** Start-up kinds a background window held back; they run at its first focus. */
  private readonly deferredStart = new Set<CheckKind>();
  /** Machine-wide kinds another window is running now, each with the timer that looks again. */
  private readonly lockWaits = new Map<CheckKind, unknown>();
  /** Kinds whose lock wait began with an explicit Refresh (they run fresh when the lock frees). */
  private readonly forcedWaits = new Set<CheckKind>();
  /**
   * Time of the newest file change (ms) per kind, counting only files that match that kind's
   * patterns (plan 4A.1 staleness). Fix: one time for every kind made any change stale for all of
   * them, so a file no check reads (a sibling's .saropa/diagnostics file, a check's own output)
   * reran the project check, and every check after it, on each tab switch.
   */
  private readonly changedAt = new Map<CheckKind, number>();
  /**
   * Heavy kinds that asked to run while another heavy kind ran, with the reason of their request; they start one at
   * a time as the running one ends (see request).
   */
  private readonly heavyWaiting = new Map<CheckKind, string>();
  /** Kinds whose last run timed out: how many in a row, and the time (ms) before which automatic triggers are ignored. */
  private readonly timeouts = new Map<CheckKind, { streak: number; until: number }>();
  readonly watch: FileWatch;

  constructor(private readonly deps: SchedulerDeps) {
    for (const def of deps.definitions) {
      this.defs.set(def.kind, def);
    }
    this.watch = new FileWatch(deps.timers, deps.folder, (rel) => this.filesChanged(rel), deps.debounceMs);
  }

  /** True in fixture mode. */
  get frozen(): boolean {
    return !!this.deps.frozen;
  }

  // ---- reading ---------------------------------------------------------------------

  /** The newest result of a kind: memory, else the cache, else null. */
  get<T = unknown>(kind: CheckKind): CheckResult<T> | null {
    if (this.deps.frozen) {
      return (this.deps.frozen.get(kind) as CheckResult<T> | undefined) || null;
    }
    let result = this.results.get(kind);
    // The cache is read once per kind and project; after that memory is newer.
    if (!result && this.deps.cache) {
      const cached = this.deps.cache.read(kind);
      if (cached) {
        this.results.set(kind, cached);
        result = cached;
      }
    }
    return (result as CheckResult<T> | undefined) || null;
  }

  /**
   * The prerequisite result when it is why *kind* cannot run here (Python or the tool files are missing, or the
   * kind reads a project and no folder is open), else null. The same rule `request` applies, so a screen can say
   * what was really checked instead of waiting on a check that will never run.
   */
  blockedBy(kind: CheckKind): CheckResult | null {
    const pre = kind === "prereq" ? null : this.get("prereq");
    // Nothing known yet: the kind is not blocked, only not run.
    if (!pre) {
      return null;
    }
    if (!prereqReady(pre)) {
      return pre;
    }
    const folder = (pre.data as PrereqData).folder;
    return this.defs.get(kind)?.needsFolder && folder && !folder.open ? pre : null;
  }

  /** True while a kind runs. */
  isRunning(kind: CheckKind): boolean {
    return this.running.has(kind);
  }

  /** The newest progress of a running kind, or null. */
  progress(kind: CheckKind): ProgressEvent | null {
    return this.current.get(kind) || null;
  }

  /** The step a running kind is in (declared by the kind through `ctx.step`), or null when it declared none. */
  step(kind: CheckKind): RunningStep | null {
    return this.running.has(kind) ? this.stepOf.get(kind) || null : null;
  }

  /** ISO time the kind's current run began, or null when it is not running. */
  runningSince(kind: CheckKind): string | null {
    return this.running.has(kind) ? this.began.get(kind) || null : null;
  }

  /** ISO time the person stopped the kind's last run, or null (it ran again since, or was never stopped). */
  stopped(kind: CheckKind): string | null {
    return this.running.has(kind) ? null : this.stoppedAt.get(kind) || null;
  }

  /**
   * Stop a running kind: end the children this host spawned for it (on Windows the whole tree under each one), end the
   * run without a result and say so (stopped()). A stopped check is harmless: the last result stays and the next
   * Refresh runs it again, so nothing asks first. Returns false when the kind was not running.
   */
  cancel(kind: CheckKind): boolean {
    const abort = this.aborters.get(kind);
    if (!this.running.has(kind) || !abort) {
      return false;
    }
    this.deps.log?.(`check ${kind}: stopped by the person`);
    this.deps.children?.killKind(kind);
    abort("cancelled");
    return true;
  }

  /** Listen for progress; null means the kind stopped running. */
  onProgress(cb: ProgressCallback): Disposable {
    this.progressCbs.add(cb);
    return { dispose: () => this.progressCbs.delete(cb) };
  }

  /** Listen for finished checks. */
  onResult(cb: ResultCallback): Disposable {
    this.resultCbs.add(cb);
    return { dispose: () => this.resultCbs.delete(cb) };
  }

  /** Pause the file watch while a run writes into the project (plan 4A.4). */
  suspendWatch(): Disposable {
    return this.watch.suspend();
  }

  // ---- triggers --------------------------------------------------------------------

  /** Run a kind now, or once more after its current run. `reason` is for the log. */
  request(kind: CheckKind, reason: string): void {
    // Fixture mode never runs anything: the screenshots must show exactly the files.
    if (this.deps.frozen) {
      return;
    }
    const def = this.defs.get(kind);
    if (!def) {
      return;
    }
    // Coalescing: one more run at the end, however many triggers arrive meanwhile.
    if (this.running.has(kind)) {
      this.rerun.add(kind);
      return;
    }
    // After a timeout only Refresh runs the kind at once; every automatic trigger waits for the back-off to end, so
    // the same command is not started again on each focus and timer turn.
    if (reason !== "refresh" && this.inBackoff(kind)) {
      this.deps.log?.(`check ${kind}: not started (${reason}), waiting after a timeout`);
      return;
    }
    if (kind !== "prereq") {
      const pre = this.get("prereq");
      if (!prereqReady(pre)) {
        // Without a passed prerequisite check, the kind waits for it; a missing one is started.
        this.waiting.add(kind);
        if (!pre && !this.running.has("prereq")) {
          this.request("prereq", `before ${kind}`);
        }
        return;
      }
      const data = pre!.data as PrereqData;
      // A kind that reads the project has nothing to read with no folder open.
      if (def.needsFolder && !data.folder.open) {
        return;
      }
    }
    // Fix (health timeouts): a heavy kind reads the project's whole history and code, and up to nine children of that
    // kind started together at start-up, each loading the same large files, until all of them hit the time limit.
    // A heavy kind now waits while another heavy kind runs and starts when it ends (startNextHeavy).
    if (def.heavy) {
      const other = [...this.running].find((k) => k !== kind && this.defs.get(k)?.heavy);
      if (other) {
        this.heavyWaiting.set(kind, reason);
        this.deps.log?.(`check ${kind}: waiting for ${other} to finish (${reason})`);
        return;
      }
      this.heavyWaiting.delete(kind);
    }
    // A machine-wide kind runs in one window at a time: while another window holds the lock, this one
    // waits for that window's shared result instead of running a second copy.
    const cache = this.deps.cache;
    const locked = !!def.machineWide && !!cache;
    if (locked && cache!.tryLock(kind) === "held") {
      this.waitForLock(def, reason);
      return;
    }
    // The lock holder's heartbeat: a long check keeps its lock fresh, so no other window mistakes it for a dead one.
    const stopBeat = locked ? this.startHeartbeat(kind) : null;
    // Any run of the kind answers a start-up check that was waiting.
    this.deferredStart.delete(kind);
    this.deps.mark?.(`check ${kind} started`);
    this.deps.log?.(`check ${kind}: started (${reason})`);
    // The lock is released when the run ends, whatever way it ends.
    // A run that throws (a bug in a check kind) must not become an unhandled rejection with no word: it is reported, and
    // the lock is still released.
    void this.run(def).catch((err) => reportError(`check ${kind}`, err, { severity: "warning" }))
      .finally(() => { stopBeat?.(); if (locked) { cache!.unlock(kind); } });
  }

  /** Refresh this window's lock for *kind* every LOCK_HEARTBEAT_MS until the returned stop function is called. */
  private startHeartbeat(kind: CheckKind): () => void {
    let handle: unknown;
    let stopped = false;
    const beat = (): void => {
      if (stopped) {
        return;
      }
      this.deps.cache?.touch(kind);
      handle = this.deps.timers.setTimeout(safeHandler(`check ${kind} lock heartbeat`, beat), LOCK_HEARTBEAT_MS);
    };
    handle = this.deps.timers.setTimeout(safeHandler(`check ${kind} lock heartbeat`, beat), LOCK_HEARTBEAT_MS);
    return () => {
      stopped = true;
      this.deps.timers.clearTimeout(handle);
    };
  }

  /**
   * Another window runs this machine-wide kind. Look again in a few seconds: its fresh result is taken
   * (useShared), else the lock is gone or stale and this window runs it (request takes the lock itself).
   */
  private waitForLock(def: CheckDefinition, reason: string): void {
    const kind = def.kind;
    // One look-again timer per kind, however many triggers arrive meanwhile.
    // An explicit Refresh must end in a fresh run, even when a plain trigger started this wait.
    if (reason === "refresh") {
      this.forcedWaits.add(kind);
    }
    if (this.lockWaits.has(kind)) {
      return;
    }
    this.deps.log?.(`check ${kind}: another window is running it, waiting for its result`);
    this.lockWaits.set(kind, this.deps.timers.setTimeout(safeHandler(`check ${kind} lock poll`, () => {
      this.lockWaits.delete(kind);
      // Bug fix: an explicit Refresh that waited on another window's lock took that window's shared result, so a press
      // meant to check again returned the old answer. A forced wait skips the shared result and runs a fresh check
      // (request takes the lock itself, and waits again if another window still holds it).
      const forced = this.forcedWaits.delete(kind);
      if (forced || !this.useShared(def)) {
        this.request(kind, forced ? "refresh" : reason);
      }
    }), LOCK_POLL_MS));
  }

  /** Run a kind only when its cached result is stale (a tab opened). */
  requestIfStale(kind: CheckKind, reason: string): void {
    if (this.isStale(kind)) {
      this.request(kind, reason);
    }
  }

  /** True while a timeout's back-off holds: automatic triggers must not start the kind. */
  private inBackoff(kind: CheckKind): boolean {
    const entry = this.timeouts.get(kind);
    return !!entry && this.deps.now().getTime() < entry.until;
  }

  /** Record a timeout of *kind* and return the wait, in minutes, before an automatic trigger may run it again. */
  private noteTimeout(kind: CheckKind): number {
    const streak = (this.timeouts.get(kind)?.streak ?? 0) + 1;
    const wait = backoffMs(streak);
    this.timeouts.set(kind, { streak, until: this.deps.now().getTime() + wait });
    return Math.round(wait / 60000);
  }

  /** Start the heavy kinds that waited, one at a time: the next one begins when no heavy kind runs. */
  private startNextHeavy(): void {
    for (const [kind, reason] of [...this.heavyWaiting]) {
      // A heavy kind already runs (the one just started, or another window's trigger): the rest keep waiting.
      if ([...this.running].some((k) => this.defs.get(k)?.heavy)) {
        return;
      }
      this.heavyWaiting.delete(kind);
      this.request(kind, reason);
    }
  }

  /**
   * Stale means: no result, a change since the result to a file the kind watches, older than the
   * kind's maxAgeMs, or a failed result older than FAILED_RETRY_MS.
   *
   * Fix: a failed result used to be stale at once, so every tab switch ran the failing check again
   * and wrote one more failure log into the project's reports folder. The same failure is now tried
   * again only after a while, on a change to its files, or on Refresh (which uses request()).
   */
  isStale(kind: CheckKind): boolean {
    const def = this.defs.get(kind);
    const result = this.get(kind);
    if (!def || !result) {
      return true;
    }
    // A kind that just timed out is not due again until its back-off ends, whatever its files did meanwhile.
    if (this.inBackoff(kind)) {
      return false;
    }
    const at = Date.parse(result.at);
    // Compared with the run's start, not its end: a file changed while the run was under way may not
    // be in its result (filesChanged marks such a .saropa/ change stale instead of rerunning). A
    // cached result from before startedAt existed falls back to its end time.
    const started = result.startedAt ? Date.parse(result.startedAt) : at;
    if (def.triggers.files?.length && started < (this.changedAt.get(kind) || 0)) {
      return true;
    }
    const age = this.deps.now().getTime() - at;
    // A failure is retried after its own wait, or the kind's maxAgeMs when that is shorter.
    if (!result.ok) {
      return age > Math.min(FAILED_RETRY_MS, def.triggers.maxAgeMs ?? FAILED_RETRY_MS);
    }
    return def.triggers.maxAgeMs !== undefined && age > def.triggers.maxAgeMs;
  }

  /** Extension start: every kind marked startup (after start-up settled; the caller waits). */
  start(): void {
    // Fix (owner report: four windows open): every window ran every start-up check on open, including
    // reading the project in windows nobody was using. A window in the background now runs none of
    // them: a kind whose result is on disk and still good needs no run, and any other waits for focus().
    if (this.deps.focused && !this.deps.focused() && !this.deps.frozen) {
      for (const def of this.defs.values()) {
        if (def.triggers.startup && (!this.get(def.kind) || this.isStale(def.kind))) {
          this.deferredStart.add(def.kind);
        }
      }
      this.deps.log?.(`checks: window in the background, ${this.deferredStart.size} start-up check(s) wait for focus`);
      return;
    }
    this.byTrigger((d) => !!d.triggers.startup, "startup");
  }

  /**
   * True when a start-up check was held back because this window is not in front and it has no result to show.
   * A screen says "Will check when this window is in front" from it, as neutral info; a kept older result
   * needs no note.
   */
  deferred(kind: CheckKind): boolean {
    return this.deferredStart.has(kind) && !this.get(kind);
  }

  /**
   * The window regained focus: kinds marked focus rerun when their result is due (a just-installed Python
   * is noticed).
   *
   * Fix: every focus ran every focus kind, and a focus during a run queued one more run after it. Switching
   * between several windows kept the engine check (about 15 s, three Python processes) running nearly all
   * the time. A focus now runs a kind only when its result is due, and never queues behind a running one.
   * Refresh and state changes still use request(), which runs at once.
   */
  focus(): void {
    // Fixture mode never runs anything, and must not take another window's result either.
    if (this.deps.frozen) {
      return;
    }
    // The checks a background window held back run now that the window is in front (a machine-wide one
    // another window finished meanwhile is taken from it instead).
    const held = [...this.deferredStart];
    this.deferredStart.clear();
    for (const kind of held) {
      const def = this.defs.get(kind);
      if (def && !this.useShared(def)) {
        this.request(kind, "first focus");
      }
    }
    for (const def of this.defs.values()) {
      // A run under way answers this focus; a focus is not news that would make its result out of date.
      if (!def.triggers.focus || this.running.has(def.kind)) {
        continue;
      }
      // Another window's fresh result is taken first, even over an own result that is not yet old.
      if (!this.useShared(def) && this.dueOnFocus(def)) {
        this.request(def.kind, "focus");
      }
    }
  }

  /**
   * The kinds a visible screen shows. Kinds with everyMs repeat while visible and stop when not,
   * so a hidden window costs nothing (plan 4A.1: engines every 10 minutes while a screen is visible).
   */
  setVisible(kinds: readonly CheckKind[]): void {
    const want = new Set(kinds.filter((k) => this.defs.get(k)?.triggers.everyMs));
    for (const [kind, handle] of [...this.repeats]) {
      if (!want.has(kind)) {
        this.deps.timers.clearTimeout(handle);
        this.repeats.delete(kind);
      }
    }
    for (const kind of want) {
      if (!this.repeats.has(kind)) {
        this.repeat(kind);
      }
    }
  }

  /** Another folder is the project: drop every result, wait and rerun of the old one. */
  projectChanged(): void {
    this.generation += 1;
    this.results.clear();
    this.rerun.clear();
    this.waiting.clear();
    // A back-off and a heavy queue belong to the old folder's data.
    this.heavyWaiting.clear();
    this.timeouts.clear();
    this.current.clear();
    this.running.clear();
    this.began.clear();
    this.stepOf.clear();
    this.stoppedAt.clear();
    // Runs of the old project are ended: their children must not keep running for a folder that is closed.
    for (const [kind, abort] of [...this.aborters]) {
      this.deps.children?.killKind(kind);
      abort("cancelled");
    }
    this.changedAt.clear();
    this.watch.reset();
    // The prerequisite check covers the open folder, so it runs again for the new one.
    this.request("prereq", "project changed");
  }

  dispose(): void {
    this.lockWaits.forEach((handle) => this.deps.timers.clearTimeout(handle));
    this.lockWaits.clear();
    this.forcedWaits.clear();
    this.setVisible([]);
    this.watch.dispose();
    this.progressCbs.clear();
    this.resultCbs.clear();
  }

  // ---- internals -------------------------------------------------------------------

  private byTrigger(pick: (d: CheckDefinition) => boolean, reason: string): void {
    for (const def of this.defs.values()) {
      // A machine-wide kind another window just ran is not run again.
      if (pick(def) && !this.useShared(def)) {
        this.request(def.kind, reason);
      }
    }
  }

  /** True when a focus should run the kind now. */
  private dueOnFocus(def: CheckDefinition): boolean {
    // No maxAgeMs means the result has no age at which it is still good enough (git: work done outside
    // VS Code changes no watched file, and the read takes a fraction of a second), so every focus reads it.
    if (def.triggers.maxAgeMs === undefined) {
      return true;
    }
    // While the prerequisite check has not passed, the person is installing what is missing and coming
    // back: it must notice at once, not after its result has aged.
    if (def.kind === "prereq" && !prereqReady(this.get("prereq"))) {
      return true;
    }
    return this.isStale(def.kind);
  }

  /**
   * For a kind whose result holds for the whole PC: take the result any window stored last, when it is still
   * within maxAgeMs and not older than this window's own. True means the kind need not run for an automatic
   * trigger (start-up, focus, the repeat timer). Without this, every open window ran the same engine check.
   *
   * Assumed: all windows share one data folder, and a machineWide result is the same whatever project is open
   * (each definition says when it is not). Windows on another build never read it (cache.ts build stamp).
   */
  private useShared(def: CheckDefinition): boolean {
    const kind = def.kind;
    const maxAge = def.triggers.maxAgeMs;
    // Only a kind that says its result is shareable, with an age limit; never over a run under way.
    if (this.deps.frozen || !def.machineWide || maxAge === undefined || this.running.has(kind)) {
      return false;
    }
    const shared = this.deps.cache?.readShared(kind);
    // A failure is never shared, nor a result that says something about the other window's project.
    if (!shared?.ok || !def.machineWide(shared.data) || this.deps.now().getTime() - Date.parse(shared.at) > maxAge) {
      return false;
    }
    const own = this.get(kind);
    // This window checked more recently (say after a state change, or its newer run failed): keep its own.
    if (own && Date.parse(own.at) > Date.parse(shared.at)) {
      return false;
    }
    // The same time means this window already holds it; screens are only told about a new one.
    if (own?.at !== shared.at) {
      this.deps.log?.(`check ${kind}: using the result another window made at ${shared.at}`);
      this.results.set(kind, shared);
      this.deps.cache?.write(shared);
      this.emitResult(shared);
      this.afterSuccess(kind);
    }
    return true;
  }

  /** A debounced batch of changed files (relative paths). */
  private filesChanged(rel: string[]): void {
    const now = this.deps.now().getTime();
    for (const def of this.defs.values()) {
      const matched = def.triggers.files?.length ? rel.filter((f) => matchesAny(f, def.triggers.files!)) : [];
      // Only a kind whose own patterns match goes stale and reruns.
      if (!matched.length) {
        continue;
      }
      this.changedAt.set(def.kind, now);
      // Fix: a change only inside the suite's shared .saropa/ folder while the kind runs used to queue
      // one more run at its end. Sibling tools (Saropa Lints) rewrite their envelopes there often, so a
      // long check queued the next one forever and the sidebar kept spinning. Such a change now only
      // marks the result stale (isStale compares against the run's start), so the next tab open or
      // other trigger picks it up, and nothing runs back to back.
      if (this.running.has(def.kind) && matched.every(isSuiteFile)) {
        this.deps.log?.(`check ${def.kind}: stale, not rerun (suite file changed during run)`);
        continue;
      }
      this.request(def.kind, `files changed (${matched.length})`);
    }
  }

  private repeat(kind: CheckKind): void {
    const ms = this.defs.get(kind)!.triggers.everyMs!;
    // Trapped: a throw in one turn would otherwise end the repeat for good, with nothing said.
    this.repeats.set(kind, this.deps.timers.setTimeout(safeHandler(`check ${kind} repeat`, () => {
      // The timer may have been cleared between firing and running.
      if (!this.repeats.has(kind)) {
        return;
      }
      // Skipped when any window's result is still fresh; the next turn of the timer looks again.
      if (!this.useShared(this.defs.get(kind)!)) {
        this.request(kind, "repeat");
      }
      this.repeat(kind);
    }, { severity: "warning" }), ms));
  }

  private emitProgress(kind: CheckKind, event: ProgressEvent | null): void {
    if (event) {
      this.current.set(kind, event);
    } else {
      this.current.delete(kind);
    }
    for (const cb of this.progressCbs) {
      try {
        cb(kind, event);
      } catch (err) {
        // One broken listener must not stop the others or the check; it is reported (quiet: the screen that listens owns its card).
        reportError(`check ${kind} progress listener`, err, { quiet: true, severity: "warning", what: t("A screen could not show a check's progress.") });
      }
    }
  }

  private emitResult(result: CheckResult): void {
    for (const cb of this.resultCbs) {
      try {
        cb(result);
      } catch (err) {
        // As above: one broken listener does not stop the others, and its failure is reported instead of dropped.
        reportError(`check ${result.kind} result listener`, err, { quiet: true, severity: "warning", what: t("A screen could not show a check's result.") });
      }
    }
  }

  /** One run of one kind. Never rejects. */
  private async run(def: CheckDefinition): Promise<void> {
    const kind = def.kind;
    const generation = this.generation;
    this.running.add(kind);
    const startedAt = this.deps.now().toISOString();
    // Kept while it runs: the activity line counts the time spent from here.
    this.began.set(kind, startedAt);
    this.stepOf.delete(kind);
    // A new run clears an earlier Stop, and the kind may spawn children again.
    this.stoppedAt.delete(kind);
    this.deps.children?.reset(kind);
    // The wall clock, not a timer, decides when a run is too old: a timer does not count the time a suspended PC slept
    // (owner report: a check showed 1:02:34 against a 10-minute limit).
    const limit = this.deps.watchdogMs ?? WATCHDOG_MS;
    const startMs = Date.parse(startedAt);
    let watchTimer: unknown;
    let ended = false;
    // Kept so the end of this run removes only its own entry: a run ended by a project switch resumes after the
    // next run of the kind registered its aborter, and deleting by kind alone would take the new run's Stop away.
    let myAborter: ((why: "cancelled" | "watchdog") => void) | undefined;
    const aborted = new Promise<never>((_resolve, reject) => {
      myAborter = (why) => reject(new Aborted(why));
      this.aborters.set(kind, myAborter);
    });
    // The run's own wait must never leave an unhandled rejection when the run ends first.
    aborted.catch(() => undefined);
    const overdue = () => this.deps.now().getTime() - startMs > limit;
    // Trapped: a throw in the watchdog (a kill that fails) must not escape as an uncaught exception from a timer.
    const watch = safeHandler(`check ${kind} watchdog`, () => {
      if (ended) {
        return;
      }
      if (overdue()) {
        this.deps.log?.(`Error: check ${kind}: past the ${Math.round(limit / 60000)} minute limit, ended by the watchdog`);
        this.deps.children?.killKind(kind);
        this.aborters.get(kind)?.("watchdog");
        return;
      }
      // Looked at again soon: after a wake from sleep the first look finds the wall clock far past the limit.
      watchTimer = this.deps.timers.setTimeout(watch, WATCHDOG_POLL_MS);
    }, { quiet: true, severity: "warning", what: t("A check that ran too long could not be stopped.") });
    watchTimer = this.deps.timers.setTimeout(watch, WATCHDOG_POLL_MS);
    const previous = this.get(kind);
    let result: CheckResult | null = null;
    // Why the last failing command of this run failed, kept for the failure card.
    let cause: Cause | undefined;
    // The facts of the last command that did not end well, written into the failure log.
    let lastDiag: (CliDiag & { exitCode: number | null }) | undefined;
    try {
      const ctx = this.deps.context(kind, (event) => {
        // Progress of an old project's run would describe the wrong folder.
        if (generation === this.generation) {
          this.emitProgress(kind, event);
        }
        // A progress line is also a look at the clock, so a run that woke from sleep ends at its next line.
        if (!ended && overdue()) {
          watch();
        }
      }, previous);
      const cli = ctx.cli;
      // The kind's own progress sink (review's merged count) is handed on unchanged.
      const data = await Promise.race([aborted, def.run({ ...ctx,
        // A kind that runs several commands one after the other says which one it is on, so a slow check shows WHICH
        // command is slow. The step's clock is the scheduler's own (deps.now), the source of the total's clock.
        step: (step: CheckStep) => {
          if (generation !== this.generation) {
            return;
          }
          this.stepOf.set(kind, { ...step, since: this.deps.now().toISOString() });
          // Listeners redraw by kind; the current progress line, if any, is passed on unchanged (not cleared).
          for (const cb of this.progressCbs) {
            try {
              cb(kind, this.current.get(kind) || null);
            } catch {
              // As in emitProgress: one listener's failure is its own.
            }
          }
        },
        cli: async (args, onProgress) => {
        const began = this.deps.now().getTime();
        // Said before it runs: while a command hangs, the log names the one being waited for.
        this.deps.log?.(`check ${kind}: ${commandName(args)} started`);
        const answer = await cli(args, onProgress);
        // Fix (owner report 2026-12-08): a slow check left no trace while it ran, so a long step could not be
        // told from a hang. Each command now logs what it ran, how it ended and how long it took.
        this.deps.log?.(cliLogLine(kind, args, answer, this.deps.now().getTime() - began));
        // A failed command also says why: the time limit, a start failure or the end of its error output.
        cliTroubleLines(kind, args, answer).forEach((line) => this.deps.log?.(line));
        // And the facts to debug it from: whole command line, folder, pid, signal, duration, last step, last output.
        cliDiagLines(kind, args, answer).forEach((line) => this.deps.log?.(line));
        if (answer.diag && (answer.reason !== "exit" || answer.code !== 0)) {
          lastDiag = { ...answer.diag, exitCode: answer.code };
        }
        // A command that ended well explains no failure.
        if (answer.reason !== "exit" || answer.code !== 0) {
          cause = checkCause(answer) ?? cause;
        }
        return answer;
      } })]);
      result = { kind, at: this.deps.now().toISOString(), ok: true, data, lastGood: null };
    } catch (err) {
      if (err instanceof Aborted && err.why === "cancelled") {
        // Stopped on purpose: no result is stored (the last one stays) and no failure is raised; the header says it
        // was stopped and how to run it again.
        // Only for the current project: a run ended by a project switch must not mark the new folder's check as
        // stopped, nor drop a rerun the new folder queued.
        if (generation === this.generation) {
          this.stoppedAt.set(kind, this.deps.now().toISOString());
          // A trigger that arrived during the run queued one more run; the person said stop, so it is dropped
          // (without this the check restarted at once, and Stop looked like it did nothing).
          this.rerun.delete(kind);
        }
        this.deps.log?.(`check ${kind}: ended by Stop`);
        this.deps.mark?.(`check ${kind} stopped`);
      } else if (err instanceof Aborted) {
        // The watchdog: the run outlived its limit (a hang, or the PC slept). The failure card says what, why and what to do.
        // A run ended by the watchdog counts as a timeout: the same back-off applies, so it is not started again at once.
        const waitMinutes = this.noteTimeout(kind);
        // The check's own timeout wording (what, why, when it reruns, what to do), with the watchdog's real limit.
        const line = timeoutLine(kind, waitMinutes, limit);
        // Fix: the log named no step; the last progress line is what shows where the check hung.
        const where = lastStepLine(this.current.get(kind));
        const log = this.deps.failureLog?.(kind, `${line}\n\n${where}Ended by the watchdog at ${this.deps.now().toISOString()}.`);
        const good = previous?.ok ? { at: previous.at, startedAt: previous.startedAt, data: previous.data } : previous?.lastGood || null;
        // No cause: the "timeout" cause card is translation-run wording ("press the button again"); the line stands alone.
        result = { kind, at: this.deps.now().toISOString(), ok: false, data: null, lastGood: good as CheckResult["lastGood"],
          error: { line, ...(log ? { log } : {}) } };
        this.deps.mark?.(`check ${kind} failed`);
      } else if (!(err instanceof NotBuiltError)) {
        const raw = String((err as Error)?.message || err).split("\n")[0];
        // The last command of the run hit the time limit: say so in words that name what failed, why and what to do,
        // and start the back-off so the same command is not run again by the next focus. Any other failure ends a streak.
        const timedOut = cause?.code === "timeout";
        const waitMinutes = timedOut ? this.noteTimeout(kind) : (this.timeouts.delete(kind), 0);
        // Only a CheckFailed message is written for people; any other error is code wording, which
        // goes to the failure log (inside `output`) and the developer console, not the screen.
        // Fix: a non-CheckFailed error said only "The check did not finish." with no reason; it now names the exit code of
        // the command that failed (or the internal error) and the next step, so the card is never a dead end.
        const generic = lastDiag && typeof lastDiag.exitCode === "number"
          // Reworded: the exit number is code wording; the linked log carries it for anyone who needs it.
          ? t("{name} did not finish: its command failed. Open [the log](log:last) to see the command and its last output, then press Refresh to run it again.",
            { name: checkName(kind, t) })
          : t("{name} did not finish because of an internal error. Open [the log](log:last) for the details, then press Refresh to run it again.", { name: checkName(kind, t) });
        const line = timedOut ? timeoutLine(kind, waitMinutes) : err instanceof CheckFailed ? raw : generic;
        const output = err instanceof CheckFailed ? err.output : String((err as Error)?.stack || err);
        // The last progress line says where a check that did not answer stopped, so the log shows more than "timeout".
        const where = timedOut ? lastStepLine(this.current.get(kind)) : "";
        const log = this.deps.failureLog?.(kind, `${line}\n\n${where}${output}`);
        // The start time goes with the data: a reader must know whether the run saw something that happened since.
        const good = previous?.ok ? { at: previous.at, startedAt: previous.startedAt, data: previous.data } : previous?.lastGood || null;
        result = { kind, at: this.deps.now().toISOString(), ok: false, data: null, lastGood: good as CheckResult["lastGood"],
          // A timeout carries no cause: the generic "run passed its time limit" card wording is for translation runs.
          error: { line, ...(log ? { log } : {}), ...(cause && !timedOut ? { cause } : {}) } };
        // A failure that still produced something (settings notes beside a load error) keeps it, so a
        // screen can show it with the error instead of only the older last good result.
        if (err instanceof CheckFailed && err.partial !== undefined) {
          result.partial = err.partial;
        }
        this.deps.log?.(`Error: check ${kind} failed: ${redact(raw, process.env)}`);
        this.deps.mark?.(`check ${kind} failed`);
      }
    }
    // The run is over, however it ended: the watchdog and Stop have nothing left to end.
    ended = true;
    this.deps.timers.clearTimeout(watchTimer);
    if (this.aborters.get(kind) === myAborter) {
      this.aborters.delete(kind);
    }
    // The whole check's end, with its time; a failure was said above.
    if (result?.ok) {
      // A good run ends any streak of timeouts.
      this.timeouts.delete(kind);
      const seconds = ((this.deps.now().getTime() - Date.parse(startedAt)) / 1000).toFixed(1);
      this.deps.log?.(`check ${kind}: finished in ${seconds} s`);
      this.deps.mark?.(`check ${kind} finished`);
    }
    // The project changed while this ran: its result and any rerun belong to the old folder.
    if (generation !== this.generation) {
      return;
    }
    this.running.delete(kind);
    // Fix (review): the start time was kept after the run ended. runningSince hid it, but the map held one
    // stale time per kind ever run; it now leaves with the run.
    this.began.delete(kind);
    // A step belongs to the run that declared it; the next run starts with none.
    this.stepOf.delete(kind);
    this.emitProgress(kind, null);
    if (result) {
      result.startedAt = startedAt;
      this.results.set(kind, result);
      this.deps.cache?.write(result);
      // A good result that holds for the whole PC is also left where the other windows look for it.
      // Fix: a newer result that cannot be shared (Go back offered, or the check failed) left the older
      // shared one in place, and other windows took it as fresh: they showed the previous default model and
      // skipped their own check. The newer one now overwrites it, and useShared rejects it, so they check.
      if (def.machineWide && ((result.ok && def.machineWide(result.data)) || this.deps.cache?.readShared(kind))) {
        this.deps.cache?.writeShared(result);
      }
      this.emitResult(result);
    }
    if (result?.ok) {
      this.afterSuccess(kind);
    }
    if (this.rerun.delete(kind)) {
      this.request(kind, "rerun after trigger during run");
    }
    // This run's slot is free: the heavy kind that waited for it may start.
    this.startNextHeavy();
  }

  /** Kinds that follow a success: those listing it in `after`, and those waiting for the prerequisite. */
  private afterSuccess(kind: CheckKind): void {
    if (kind === "prereq" && prereqReady(this.get("prereq"))) {
      const waiting = [...this.waiting];
      this.waiting.clear();
      waiting.forEach((k) => this.request(k, "prerequisites ready"));
    }
    for (const def of this.defs.values()) {
      if (def.triggers.after?.includes(kind)) {
        this.request(def.kind, `after ${kind}`);
      }
    }
  }
}
