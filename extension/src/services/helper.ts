/*
 * The background helper's starter (CLI: `translate.py daemon serve`, inventory row daemon.serve).
 *
 * Job commands (run now, pause, resume, cancel, priority) talk to the helper's loopback API, and
 * nothing else starts the helper. This service starts it from one click on the Translate screen and
 * stops only the process it started. It never sets the owner go-ahead (childEnvFor removes it), so a
 * translation job the helper runs still needs the go-ahead the helper itself asks for.
 *
 * Why not the run service: a helper never ends by itself, and a run holds its screen's one run slot
 * (and the run bar) until it ends. The helper would block every other run of the screen.
 *
 * Logging (owner: "nothing for me to inspect"): the helper used to run with its output thrown away and Start reported
 * success as soon as the process existed, so a helper that died at once left no trace. Its stdout and stderr now go to
 * a live log in the hub data folder (reports/<day>/<stamp>_helper.log, named to the helper by SAROPA_HELPER_LOG so it
 * writes no second one), and Start waits a short moment: a helper that ends within it is a failed start with its exit
 * code, its last line and that log.
 *
 * A helper this window did not start (another window's, or one left behind when VS Code was force-closed:
 * closing a window normally takes its helper with it) is stopped by `daemon stop`, which ends only the process
 * named in the helper's own lock file.
 *
 * No vscode import: spawn, Python, the tool folder and the environment are injected, so the tests run
 * a fake child and no real process is started.
 */
import { ChildProcess, spawn as nodeSpawn, SpawnOptions } from "child_process";
import * as path from "path";

import { reportError, safe, safeHandler, t } from "../errorReport";
import { LiveLog, lastLine, openLiveLog } from "../logFile";
import { childEnvFor, isAgentMarker } from "../pageGate";
import { StatusDoc } from "../types";
import { HelperRestarter, RestartResult } from "./helperRestart";

/**
 * What a click on Start or Stop ends with. `why` is a code, not a sentence: the screen turns it into a
 * plain line in the display language (a string built here would bypass the language bundle).
 */
export interface HelperOutcome {
  ok: boolean;
  /** Why it did not work; "" when it did. "exited": it started and ended at once (detail and log say why). */
  why: "" | "no_tool" | "not_started" | "elsewhere" | "exited" | "not_stopped";
  /** For a failed start: the system's or the helper's own last line, when it printed one. */
  detail?: string;
  /** The helper's log file, when one was written. */
  log?: string;
}

/** What the Translate tab may ask of the helper's starter (TabContext.helper). */
export interface HelperControl {
  /** Start the helper from a click. Resolves once the process exists (or could not be made). */
  start(): Promise<HelperOutcome>;
  /** Stop the helper this window started; one started elsewhere is left alone. */
  stop(): Promise<HelperOutcome>;
  /** True while the helper this window started is still alive. */
  owned(): boolean;
  /** True while a start is under way (asked for, not yet answered). */
  starting?(): boolean;
  /** The log file of the helper this window last started; null when it started none or wrote no log. */
  logFile?(): string | null;
  /** True when the process this window last started ended because another helper already holds the lock. */
  lostLock?(): boolean;
  /** Stop a helper this window did not start (`daemon stop`). */
  stopElsewhere?(): Promise<HelperOutcome>;
  /**
   * Stop whichever helper runs (this window's or another's), then start one without the agent markers. For a
   * helper that was started from an AI agent session and refuses every job.
   */
  restart?(): Promise<HelperOutcome>;
  /**
   * Replace the helper when its status says it refuses jobs as an agent session (helperRestart.ts). *forced*: the
   * person pressed again after being told a job runs. "busy" ends nothing.
   */
  restartRefused?(forced: boolean): Promise<RestartResult>;
  /** Run the once-per-window automatic restart when the status calls for it. */
  autoRestartRefused?(): Promise<RestartResult>;
  /** What the card says about the last restart ("auto", "busy", "failed" or ""). */
  restartNote?(): "" | "auto" | "busy" | "failed";
  /** Tell the restarter about a new status document (clears a stale note). */
  statusSeen?(doc: StatusDoc | null): void;
}

/** `daemon serve` ends with this code when another helper holds the lock (cmd_daemon.ALREADY_RUNNING). */
export const EXIT_ALREADY_RUNNING = 3;
/** The command that stops whichever helper runs, after translate.py. */
export const STOP_ARGS: readonly string[] = ["daemon", "stop"];
/** How long `daemon stop` may take (it waits 10 seconds for the process to go, after Python starts). */
const STOP_LIMIT_MS = 30 * 1000;

/** What the starter needs from the extension; every member is replaceable in tests. */
export interface HelperServiceDeps {
  /** The tool folder (holds scripts/translate.py), or null when it is not found. */
  repo(): string | null;
  /** The Python command, program first ("py", "-3"). */
  python(): string[];
  env?(): Record<string, string | undefined>;
  spawn?: (file: string, args: string[], options: SpawnOptions) => ChildProcess;
  /** One line for the extension's own log (never shown on a screen). */
  log?: (line: string) => void;
  /** Stops a child and what it started (runService.killTree); replaceable so tests kill nothing. */
  kill?: (child: ChildProcess) => void;
  /** The folder whose reports/ takes the helper's log (the hub data folder); absent: no log (tests). */
  logRoot?(): string;
  /** How long Start waits for a helper that dies at once (milliseconds); 3000 by default. */
  settleMs?: number;
  /** The helper's last status document, for the restart decision; absent: no restart is ever decided. */
  doc?(): StatusDoc | null;
  /** The helper's status read now, for the check right before a kill (helperRestart.ts); null when it does not answer. */
  live?(): Promise<StatusDoc | null>;
  /** The shared restart marker (claimRestartMarker), so one window per refusal restarts the helper. */
  claim?(): boolean;
}

/** The environment variable naming the helper's log file (cmd_daemon.HELPER_LOG_ENV): the helper writes no second one. */
export const HELPER_LOG_ENV = "SAROPA_HELPER_LOG";

/** The agent markers present in an environment, by name (the helper's jobs are refused while any is set). */
export function agentMarkers(env: Record<string, string | undefined>): string[] {
  // One list, one case rule: pageGate.isAgentMarker is the only place the marker names live (it already keeps the
  // person's own Claude Code settings), so the log line can never name a different set than the one removed.
  return Object.keys(env).filter((k) => env[k] !== undefined && isAgentMarker(k));
}

/** The arguments after translate.py. --no-browser: the screen is the helper's front door, not a web page. */
export const HELPER_ARGS: readonly string[] = ["daemon", "serve", "--no-browser"];

/**
 * The command the click runs: program, then its arguments. Pure, so a test pins it without a process.
 * The script path is joined here once so no caller builds it by hand.
 */
export function helperCommand(repo: string, python: readonly string[]): { file: string; args: string[] } {
  return { file: python[0], args: [...python.slice(1), path.join(repo, "scripts", "translate.py"), ...HELPER_ARGS] };
}

/** The real starter. */
export class HelperService implements HelperControl {
  private child: ChildProcess | null = null;
  /**
   * The start in flight. Fix (review): `child` is set only on "spawn", so a second click before that
   * event started a second helper whose handle was lost; the second click now shares the first's answer.
   */
  private pending: Promise<HelperOutcome> | null = null;

  /** The last start's log file, kept so a screen can name it when a request to the helper fails. */
  private lastLog: string | null = null;
  /** The last start lost the lock to another helper; cleared by the next start. */
  private yielded = false;

  /** Decides and runs the replacement of a helper that refuses jobs as an agent session. */
  private readonly restarter: HelperRestarter;

  constructor(private readonly deps: HelperServiceDeps) {
    this.restarter = new HelperRestarter({ doc: () => deps.doc?.() ?? null, restart: () => this.restart(), log: deps.log,
      live: deps.live, claim: deps.claim });
  }

  restartRefused(forced: boolean): Promise<RestartResult> {
    return this.restarter.byClick(forced);
  }

  autoRestartRefused(): Promise<RestartResult> {
    return this.restarter.auto();
  }

  restartNote(): "" | "auto" | "busy" | "failed" {
    return this.restarter.note();
  }

  statusSeen(doc: StatusDoc | null): void {
    this.restarter.seen(doc);
  }

  owned(): boolean {
    return this.child !== null;
  }

  starting(): boolean {
    return this.pending !== null;
  }

  logFile(): string | null {
    return this.lastLog;
  }

  lostLock(): boolean {
    return this.yielded;
  }

  stopElsewhere(): Promise<HelperOutcome> {
    const repo = this.deps.repo();
    if (!repo) {
      return Promise.resolve({ ok: false, why: "no_tool" });
    }
    const python = this.deps.python();
    const args = [...python.slice(1), path.join(repo, "scripts", "translate.py"), ...STOP_ARGS];
    // "helper" signal: the stop is the owner's Stop or Restart click on the helper, so the policy removes the markers
    // the owner's window inherited (pageGate OwnerSignal); the process it signals is the owner's own helper.
    const env = childEnvFor(this.deps.env ? this.deps.env() : process.env, false, false, args, "helper");
    return new Promise<HelperOutcome>((resolve) => {
      let said = "";
      let done = false;
      let timer: ReturnType<typeof setTimeout> | null = null;
      // Whichever comes first (exit, error, time limit) is the answer.
      const answer = (outcome: HelperOutcome) => {
        if (done) {
          return;
        }
        done = true;
        if (timer) {
          clearTimeout(timer);
        }
        this.deps.log?.(`helper stop: ${outcome.ok ? "ok" : `${outcome.why} ${outcome.detail ?? ""}`}`);
        resolve(outcome);
      };
      try {
        const child = (this.deps.spawn ?? nodeSpawn)(python[0], args, { cwd: repo, env, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
        // Every listener body is trapped (quiet: the stop outcome is the answer the caller shows); a body that throws
        // still lets the time limit below end the wait, so the promise cannot hang.
        const take = safeHandler("helper stop output", (chunk: unknown) => { said = (said + String(chunk)).slice(-4096); },
          { quiet: true, severity: "warning", what: t("The output of the helper stop command could not be read.") });
        child.stdout?.on("data", take);
        child.stderr?.on("data", take);
        timer = setTimeout(safeHandler("helper stop time limit", () => answer({ ok: false, why: "not_stopped", detail: "time limit" }),
          { quiet: true, severity: "warning", what: t("The helper stop command timed out and the answer could not be recorded.") }), STOP_LIMIT_MS);
        child.once("error", safeHandler("helper stop error", (err: Error) => answer({ ok: false, why: "not_stopped", detail: err.message }), {
          quiet: true, what: t("The helper stop command could not be run."), onError: () => answer({ ok: false, why: "not_stopped" }) }));
        child.once("exit", safeHandler("helper stop exit", (code: number | null) => answer(code === 0 ? { ok: true, why: "" }
          : { ok: false, why: "not_stopped", detail: lastLine(said) }), {
          quiet: true, what: t("The end of the helper stop command could not be read."), onError: () => answer({ ok: false, why: "not_stopped" }) }));
      } catch (err) {
        answer({ ok: false, why: "not_stopped", detail: String((err as Error)?.message || err) });
      }
    });
  }

  start(): Promise<HelperOutcome> {
    // A start under way is shared, also after its process exists, so a second caller hears how it ends.
    if (this.pending) {
      return this.pending;
    }
    // Already up: nothing to do, never a second copy.
    if (this.child) {
      return Promise.resolve({ ok: true, why: "" });
    }
    const repo = this.deps.repo();
    if (!repo) {
      return Promise.resolve({ ok: false, why: "no_tool" });
    }
    const { file, args } = helperCommand(repo, this.deps.python());
    // The go-ahead is removed from the helper's own environment: a click on Start is not a model run.
    // Owner bug (a model download ended in "refused: started from an AI agent session"): VS Code was opened from an
    // AI agent's terminal, so the helper inherited the agent's markers and refused every job until VS Code was
    // restarted. A start here is the owner's own act in this window (a click, the idle switch, or jobs the owner
    // queued), so it carries the "helper" owner signal and childEnvFor removes the markers (pageGate OwnerSignal).
    // The Python guard is unchanged: a helper or job an agent starts itself never passes through here and keeps its markers.
    const raw = this.deps.env ? this.deps.env() : process.env;
    const inherited = childEnvFor(raw, false, false, args, "helper");
    // Named from the raw environment: childEnvFor already removed the markers from `inherited`.
    const markers = agentMarkers(raw);
    const env: Record<string, string | undefined> = { ...inherited, PYTHONUNBUFFERED: "1", NO_COLOR: "1" };
    if (markers.length) {
      this.deps.log?.(`helper starts without the agent marker(s) ${markers.join(", ")} that VS Code inherited:`
        + " this start is the owner's own act in this window, so its jobs are not refused as an agent session.");
    }
    let log: LiveLog | null = null;
    const root = this.deps.logRoot?.();
    if (root) {
      try {
        log = openLiveLog(root, { what: "Background helper", file: "helper", command: [file, ...args].join(" "), cwd: repo },
          new Date(), env);
        env[HELPER_LOG_ENV] = log.path;
        this.lastLog = log.path;
      } catch (err) {
        // The helper still starts; the channel says why it has no log.
        this.deps.log?.(`helper log could not be opened: ${String((err as Error)?.message || err)}`);
      }
    }
    // This start's own outcome replaces the last one's.
    this.yielded = false;
    const settle = this.deps.settleMs ?? 3000;
    const pending = new Promise<HelperOutcome>((resolve) => {
      let child: ChildProcess;
      // The newest text the helper printed, for the reason of a start that ended at once.
      let tail = "";
      // When the process came up, for the duration in the exit line.
      let startedAt = Date.now();
      // Trapped: a log write that fails (disk full) must not stop the helper output from being read; quiet because the
      // helper card shows the outcome, and the one failure repeats per chunk so the report throttle keeps it to one entry.
      const take = safeHandler("helper output", (chunk: unknown) => {
        const text = String(chunk);
        log?.write(text);
        tail = (tail + text).slice(-4096);
      }, { quiet: true, severity: "warning", what: t("The helper output could not be written to its log.") });
      try {
        // Fix: stdio was "ignore", so whatever the helper printed (a traceback, a refusal) was lost.
        child = (this.deps.spawn ?? nodeSpawn)(file, args, { cwd: repo, env, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
      } catch (err) {
        const detail = String((err as Error)?.message || err);
        this.deps.log?.(`helper start failed: ${detail}`);
        // Quiet: the Translate card shows the outcome with its own fix; the entry keeps the facts for the log and channel.
        reportError("helper start", err, { what: t("The background helper could not be started."), quiet: true,
          command: [file, ...args].join(" "), ...(log ? { paths: [log.path] } : {}) });
        log?.close({ reason: "spawn", code: null, cause: detail });
        resolve({ ok: false, why: "not_started", detail, ...(log ? { log: log.path } : {}) });
        return;
      }
      child.stdout?.on("data", take);
      child.stderr?.on("data", take);
      let settled = false;
      // Only the first answer counts: an exit after the settle time is the helper stopping, not a failed start.
      const answer = (outcome: HelperOutcome) => {
        if (!settled) {
          settled = true;
          resolve(outcome);
        }
      };
      // "spawn" fires once the process exists; "error" fires first when Python is missing.
      child.once("spawn", safeHandler("helper spawn", () => {
        this.child = child;
        startedAt = Date.now();
        // Fix: the line gave a pid and a log only. The command and folder are named too, and the helper's own log gets the
        // same pids, so one start is found from either log (extension pid = the editor process that started it).
        this.deps.log?.(`helper started (process ${child.pid ?? "?"}, started by extension process ${process.pid}), command: ${[file, ...args].join(" ")}, cwd: ${repo}${log ? `, log: ${log.path}` : ""}`);
        log?.write(`# helper process ${child.pid ?? "?"} started by extension process ${process.pid} at ${new Date().toISOString()}\n`);
        // Fix: Start said "running" the moment the process existed, even when it died a second later. A helper still
        // up after the settle time has started; one that ends before it answers below with its own reason.
        setTimeout(safeHandler("helper settle", () => answer({ ok: true, why: "" }), { quiet: true }), settle);
      }, { quiet: true, what: t("The background helper started but its start could not be recorded."),
        // A failed record must not leave the start waiting forever: the start is answered as up.
        onError: () => answer({ ok: true, why: "" }) }));
      child.once("error", safeHandler("helper error event", (err: Error) => {
        this.deps.log?.(`helper start failed: ${err.message}`);
        reportError("helper start", err, { what: t("The background helper could not be started."), quiet: true,
          command: [file, ...args].join(" "), ...(log ? { paths: [log.path] } : {}) });
        this.child = null;
        log?.close({ reason: "spawn", code: null, cause: err.message });
        answer({ ok: false, why: "not_started", detail: err.message, ...(log ? { log: log.path } : {}) });
      }, { quiet: true, what: t("The background helper start failure could not be recorded."),
        // The start must still end: the person sees it as not started.
        onError: () => answer({ ok: false, why: "not_started" }) }));
      // The helper ending (stopped, or refused because another one holds the lock) frees the slot, so the
      // next click starts it again; the card reads the helper's real state from its status check.
      child.once("exit", safeHandler("helper exit event", (code: number | null, signal?: NodeJS.Signals | null) => {
        const last = lastLine(tail);
        const ran = ((Date.now() - startedAt) / 1000).toFixed(1);
        // The signal and the run time say whether it was stopped from outside and how long it had been up.
        this.deps.log?.(`helper ended with code ${code}${signal ? ` (signal ${signal})` : ""} after ${ran} s${last ? `: ${last}` : ""}`);
        log?.close({ reason: "exit", code: typeof code === "number" ? code : null, cause: code === 0 ? "" : last });
        // A helper that ends with an error (not a clean stop, not "another helper already runs") leaves its last output in
        // the log and channel. Quiet: the Translate card reads the helper's state and offers Start again.
        if (typeof code === "number" && code !== 0 && code !== EXIT_ALREADY_RUNNING) {
          reportError("helper exit", new Error(last || `exit code ${code}`), { what: t("The background helper stopped with an error."),
            quiet: true, exitCode: code, stderrTail: tail, severity: "warning", cwd: repo, command: [file, ...args].join(" "),
            durationMs: Date.now() - startedAt, ...(child.pid !== undefined ? { pid: child.pid } : {}), ...(signal ? { signal } : {}),
            ...(log ? { paths: [log.path], childLog: log.path } : {}) });
        }
        if (this.child === child) {
          this.child = null;
        }
        // Fix: a start that lost the lock after the settle time read as a helper that died ("stopped
        // unexpectedly") while the winner was still coming up.
        this.yielded = code === EXIT_ALREADY_RUNNING;
        // Ended inside the settle time: the start failed, and the helper's own last line says why.
        // Only the helper's own words: the exit code means nothing to a person (style guide 7.15) and stays in the
        // log. With nothing printed the screen says so in its own words.
        answer({ ok: false, why: "exited", ...(last ? { detail: last } : {}), ...(log ? { log: log.path } : {}) });
      }, { quiet: true, what: t("The end of the background helper could not be recorded."),
        // A throw before the answer would leave the start pending and the slot taken: free both.
        onError: () => { if (this.child === child) { this.child = null; } answer({ ok: false, why: "exited" }); } }));
    });
    // Cleared whichever way the start ends, so the next click after a failure tries again.
    this.pending = pending;
    // Resets the in-flight marker whichever way the start ends. The start's own outcome is returned to the caller below;
    // the trailing catch only stops this side chain from raising a second, unhandled rejection.
    void pending.finally(() => { this.pending = null; }).catch(() => undefined);
    return pending;
  }

  stop(): Promise<HelperOutcome> {
    const child = this.child;
    if (!child) {
      // Started elsewhere (a terminal, a schedule): this window has no handle to it.
      return Promise.resolve({ ok: false, why: "elsewhere" });
    }
    this.child = null;
    try {
      (this.deps.kill ?? ((c) => void c.kill()))(child);
    } catch (err) {
      // A kill that throws (access denied) leaves the helper possibly running: report it and say it was not stopped.
      reportError("helper stop", err, { what: t("The background helper could not be stopped."),
        todo: t("Stop it from the [Activity tab](tab:activity), or close its terminal."), severity: "warning" });
      return Promise.resolve({ ok: false, why: "not_stopped" });
    }
    return Promise.resolve({ ok: true, why: "" });
  }

  /**
   * Stop then start. Fix (owner: every run refused as an agent session): a helper started before the marker strip, or
   * by a window with a bad environment, refuses for as long as it lives, and a plain start finds it still holding the
   * lock. The old helper is stopped first (this window's own: killed, then awaited so the lock is free; another's:
   * `daemon stop`), then the new one starts from this window's stripped environment (start()).
   */
  async restart(): Promise<HelperOutcome> {
    const own = this.child;
    if (own) {
      // Awaited: a start while the old process still holds the lock would end at once as "already running".
      const ended = new Promise<void>((resolve) => {
        // resolve is the whole body: it cannot throw, so this timer needs no trap.
        const timer = setTimeout(resolve, 10_000);
        // Trapped: the exit only clears a timer and resolves, but a throw here must not leave the restart waiting.
        own.once("exit", safeHandler("helper restart exit", () => { clearTimeout(timer); resolve(); }, { quiet: true, onError: () => resolve() }));
      });
      const out = await this.stop();
      if (!out.ok) {
        return out;
      }
      await ended;
    } else {
      const out = await this.stopElsewhere();
      if (!out.ok) {
        return out;
      }
    }
    return this.start();
  }

  /** Window closing: the helper this window started goes with it. */
  dispose(): void {
    void safe("helper dispose", () => this.stop(), { quiet: true, severity: "warning",
      what: t("The background helper could not be stopped on exit.") });
  }
}
