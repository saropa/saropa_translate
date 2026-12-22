/*
 * safeSpawn: run a child process and report every way it can fail (errorReport.ts). The promise never rejects: it
 * resolves with the outcome, and a failure is already reported (log, Output channel, notification) and carried back as
 * `error` for the caller's card.
 *
 * Failure modes, each with its own plain words:
 *   - the process could not start (missing program, no right to run it, spawn threw);
 *   - it ended with an exit code other than the accepted ones (with the stderr tail in the report);
 *   - it did not finish in time and was stopped (timeout);
 *   - it ended well but its output was not the JSON the caller expected (malformed output; the head of the output is
 *     kept in the report as the "tail").
 *
 * No vscode import. The spawn function is injectable, so every mode has a unit test with no real process.
 */
import { ChildProcess, SpawnOptions, spawn as nodeSpawn } from "child_process";

import { cleanDetail, ended } from "./causes";
import { ReportOptions, ReportedError, reportError, safeHandler } from "./errorReport";
import { redact, stripAnsi } from "./logFile";
import { groupOptions, killTree, noteSpawned } from "./processTree";
import { Translate } from "./types";

/** The spawn function shape (child_process.spawn, or a test double). */
export type SpawnFn = (file: string, args: string[], options: SpawnOptions) => ChildProcess;

/** What to run and how to report it. */
export interface SafeSpawnOptions extends Omit<ReportOptions, "command" | "exitCode" | "stderrTail"> {
  /** Developer-facing place ("run service start"); never shown as prose. */
  context: string;
  file: string;
  args?: string[];
  cwd?: string;
  env?: NodeJS.ProcessEnv;
  /** Text written to stdin, then closed. */
  input?: string;
  /** Stop the process after this many milliseconds; none when absent. */
  timeoutMs?: number;
  /** Parse stdout as JSON; unreadable output is a failure. */
  expectJson?: boolean;
  /** Exit codes that are not failures (0 always is). */
  okCodes?: readonly number[];
  /** Translation of the plain words; required so the wording is the caller's language. */
  t: Translate;
  /** false: do not report (the caller reports itself); the result still says what failed. */
  report?: boolean;
  spawn?: SpawnFn;
  /** Stops the child and what it started (default: killProcessTree); replaceable so tests kill nothing. */
  kill?: (child: ChildProcess) => void;
}

/** How a run ended. */
export interface SafeSpawnResult<J = unknown> {
  ok: boolean;
  /** Exit code; null when it never ran or was stopped by a signal. */
  code: number | null;
  stdout: string;
  stderr: string;
  /** The parsed output when `expectJson` and it parsed. */
  json?: J;
  /** Which mode failed; absent on success. */
  failure?: "spawn" | "exit" | "timeout" | "json";
  /** The reported failure, for the caller's card; absent on success. */
  error?: ReportedError;
}

/** The most output kept per stream (the newest part), so a chatty child cannot exhaust memory. */
const MAX_STREAM = 4 * 1024 * 1024;
/** Lines of stderr kept for a report. */
const TAIL_LINES = 20;

/** Keep only the newest MAX_STREAM characters. */
function capped(text: string): string {
  return text.length > MAX_STREAM ? text.slice(text.length - MAX_STREAM) : text;
}

/** The last meaningful lines of a stream: cleaned of color codes and keys. */
export function tailOf(text: string, lines = TAIL_LINES): string {
  return redact(stripAnsi(text)).split(/\r?\n/).filter((l) => l.trim()).slice(-lines).join("\n");
}

/** The command line for the log: file and arguments, keys removed. */
function commandLine(file: string, args: readonly string[]): string {
  return redact([file, ...args].map((a) => (/\s/.test(a) ? JSON.stringify(a) : a)).join(" "));
}

/**
 * Stop a child and everything it started, including grandchildren whose parent already exited (processTree.ts). The
 * spawn function is injectable for tests. Returns at once; the work finishes in the background.
 */
export function killProcessTree(child: ChildProcess, spawn: SpawnFn = nodeSpawn): void {
  killTree(child, { spawn });
}

/** Run a child process; never rejects, reports every failure mode. */
export function safeSpawn<J = unknown>(o: SafeSpawnOptions): Promise<SafeSpawnResult<J>> {
  const t = o.t;
  const args = o.args ?? [];
  const command = commandLine(o.file, args);
  return new Promise((resolve) => {
    let stdout = "";
    let stderr = "";
    let settled = false;
    let timedOut = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    /** Resolve once; a later "close" after an "error" (both fire for some failures) is ignored. */
    const finish = (result: Omit<SafeSpawnResult<J>, "stdout" | "stderr">): void => {
      if (settled) {
        return;
      }
      settled = true;
      if (timer) {
        clearTimeout(timer);
      }
      resolve({ ...result, stdout, stderr });
    };

    /** Report one failure mode and finish with it. */
    const failWith = (failure: NonNullable<SafeSpawnResult["failure"]>, code: number | null, err: unknown,
      words: { what?: string; why: string; todo?: string }, tail: string): void => {
      // Only the report fields are passed on; the process settings (file, env, timeout...) are not part of a report.
      const options: ReportOptions = { what: o.what ?? words.what, why: o.why ?? words.why, todo: o.todo ?? words.todo,
        paths: o.paths, fix: o.fix, severity: o.severity, id: o.id, stack: o.stack, command, exitCode: code,
        stderrTail: tail, quiet: o.quiet || o.report === false };
      const error = reportError(o.context, err, options);
      finish({ ok: false, code, failure, error });
    };

    let child: ChildProcess;
    try {
      // POSIX: its own process group, so a timeout can end the group (processTree.ts).
      const options: SpawnOptions = { cwd: o.cwd, env: o.env, windowsHide: true, stdio: ["pipe", "pipe", "pipe"], ...groupOptions() };
      child = (o.spawn ?? nodeSpawn)(o.file, args, options);
      noteSpawned(child, options);
    } catch (err) {
      // spawn can throw synchronously (a bad argument, a name too long) as well as emit "error".
      failWith("spawn", null, err, { why: t("The program could not be started."),
        todo: t("Check that the tool is installed and its folder is set, then try again.") }, "");
      return;
    }

    if (o.timeoutMs && o.timeoutMs > 0) {
      // The timer callback is already trapped: the kill sits in a try, and the failure report is built by failWith.
      timer = setTimeout(safeHandler(`${o.context} timeout`, () => {
        // Flag first: any close event that follows the kill is then ignored (the run is already settled below).
        timedOut = true;
        try {
          (o.kill ?? killProcessTree)(child);
        } catch {
          // A child that is already gone needs no kill.
        }
        // Bug fix: the timeout used to wait for "close" after child.kill(). On Windows a grandchild can keep the pipes
        // open, so "close" never fired and the promise never settled. The run now ends here, whatever the pipes do
        // (the same rule as checks/scheduler.ts), after the whole process tree was asked to stop.
        const seconds = Math.round((o.timeoutMs ?? 0) / 1000);
        failWith("timeout", null, new Error(`timed out after ${seconds} s`), {
          why: t("It did not finish within {seconds} seconds and was stopped.", { seconds }),
          todo: t("Try again; if it keeps timing out, open [the log](log:last) for what it printed.") }, tailOf(stderr));
        // A throw above must still end the run: the caller awaits this promise, so a hung result is the worse failure.
      }, { quiet: true, onError: () => finish({ ok: false, code: null, failure: "timeout" }) }), o.timeoutMs);
    }

    child.stdout?.setEncoding?.("utf8");
    child.stderr?.setEncoding?.("utf8");
    // Every listener body is trapped. The data listeners only concatenate capped strings, so a failure there is
    // unexpected; it is quiet (the run still ends by exit code) and repeats per chunk, which the report throttle folds.
    const dataTrap = { quiet: true, severity: "warning" as const, what: t("A program's output could not be read.") };
    child.stdout?.on("data", safeHandler(`${o.context} stdout`, (d: string | Buffer) => { stdout = capped(stdout + String(d)); }, dataTrap));
    child.stderr?.on("data", safeHandler(`${o.context} stderr`, (d: string | Buffer) => { stderr = capped(stderr + String(d)); }, dataTrap));

    child.on("error", safeHandler(`${o.context} error event`, (err: Error) => {
      // ENOENT, EACCES and the like: the process never ran.
      failWith("spawn", null, err, { why: t("The program could not be started."),
        todo: t("Check that the tool is installed and its folder is set, then try again.") }, "");
      // A throw in the report must still settle the promise (finish ignores a second call).
    }, { quiet: true, onError: () => finish({ ok: false, code: null, failure: "spawn" }) }));

    child.on("close", safeHandler(`${o.context} close event`, (code: number | null) => {
      // A close after the timeout is ignored: the timer already settled the run.
      if (timedOut) {
        return;
      }
      const accepted = code === 0 || (code !== null && (o.okCodes ?? []).includes(code));
      if (!accepted) {
        // The last stderr line is the best one-line reason; the whole tail goes to the log.
        const last = tailOf(stderr, 1) || tailOf(stdout, 1);
        const reason = cleanDetail(last);
        failWith("exit", code, new Error(last || `exit code ${code}`), {
          // The tool's own last line, cleaned (no class names, no keys), says why; the whole tail stays in the log.
          why: code === null ? t("The program was stopped before it finished.")
            : reason ? t("The program stopped with an error: {reason}", { reason: ended(reason) })
              : t("The program stopped with an error."),
          todo: t("Open [the log](log:last) to see what it printed.") }, tailOf(stderr) || tailOf(stdout));
        return;
      }
      if (o.expectJson) {
        try {
          finish({ ok: true, code, json: JSON.parse(stdout) as J });
        } catch (err) {
          failWith("json", code, err, { why: t("Its answer could not be read."),
            todo: t("Open [the log](log:last) to see what it printed.") }, tailOf(stdout.slice(0, 2000)) || tailOf(stderr));
        }
        return;
      }
      finish({ ok: true, code });
      // A throw while judging the exit must still settle the promise: the caller awaits it.
    }, { quiet: true, onError: () => finish({ ok: false, code: null, failure: "exit" }) }));

    // EPIPE and the like: a child that exits before reading its input makes the write fail asynchronously, as an "error"
    // event on stdin. Unhandled, that is an uncaught exception in the extension host. It is reported (log and channel;
    // quiet, because the child's own exit code is reported as the failure the card shows).
    child.stdin?.on("error", safeHandler(`${o.context} stdin`, (err: Error) => {
      reportError(o.context, err, { quiet: true, severity: "warning", command,
        what: t("A program stopped reading before all its input was sent."), todo: t("Open [the log](log:last) to see what it printed.") });
    }, { quiet: true, severity: "warning" }));

    // Input last, after the listeners: a child that exits at once is not missed.
    try {
      if (o.input !== undefined) {
        child.stdin?.end(o.input);
      } else {
        child.stdin?.end();
      }
    } catch {
      // A closed stdin means the child is already ending; its exit code says why.
    }
  });
}
