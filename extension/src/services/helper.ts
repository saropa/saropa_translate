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
 * No vscode import: spawn, Python, the tool folder and the environment are injected, so the tests run
 * a fake child and no real process is started.
 */
import { ChildProcess, spawn as nodeSpawn, SpawnOptions } from "child_process";
import * as path from "path";

import { childEnvFor } from "../pageGate";

/**
 * What a click on Start or Stop ends with. `why` is a code, not a sentence: the screen turns it into a
 * plain line in the display language (a string built here would bypass the language bundle).
 */
export interface HelperOutcome {
  ok: boolean;
  /** Why it did not work; "" when it did. */
  why: "" | "no_tool" | "not_started" | "elsewhere";
}

/** What the Translate tab may ask of the helper's starter (TabContext.helper). */
export interface HelperControl {
  /** Start the helper from a click. Resolves once the process exists (or could not be made). */
  start(): Promise<HelperOutcome>;
  /** Stop the helper this window started; one started elsewhere is left alone. */
  stop(): Promise<HelperOutcome>;
  /** True while the helper this window started is still alive. */
  owned(): boolean;
}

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
  private starting: Promise<HelperOutcome> | null = null;

  constructor(private readonly deps: HelperServiceDeps) {}

  owned(): boolean {
    return this.child !== null;
  }

  start(): Promise<HelperOutcome> {
    // A second click while it is up changes nothing, and says so instead of starting a second copy.
    if (this.child) {
      return Promise.resolve({ ok: true, why: "" });
    }
    if (this.starting) {
      return this.starting;
    }
    const repo = this.deps.repo();
    if (!repo) {
      return Promise.resolve({ ok: false, why: "no_tool" });
    }
    const { file, args } = helperCommand(repo, this.deps.python());
    // The go-ahead is removed from the helper's own environment: a click on Start is not a model run.
    const env = { ...childEnvFor(this.deps.env ? this.deps.env() : process.env, false, false, args),
      PYTHONUNBUFFERED: "1", NO_COLOR: "1" };
    const pending = new Promise<HelperOutcome>((resolve) => {
      let child: ChildProcess;
      try {
        child = (this.deps.spawn ?? nodeSpawn)(file, args, { cwd: repo, env, windowsHide: true, stdio: "ignore" });
      } catch (err) {
        this.deps.log?.(`helper start failed: ${(err as Error).message}`);
        resolve({ ok: false, why: "not_started" });
        return;
      }
      // "spawn" fires once the process exists; "error" fires first when Python is missing.
      child.once("spawn", () => {
        this.child = child;
        resolve({ ok: true, why: "" });
      });
      child.once("error", (err) => {
        this.deps.log?.(`helper start failed: ${err.message}`);
        this.child = null;
        resolve({ ok: false, why: "not_started" });
      });
      // The helper ending (stopped, or refused because another one holds the lock) frees the slot, so the
      // next click starts it again; the card reads the helper's real state from its status check.
      child.once("exit", (code) => {
        this.deps.log?.(`helper ended with code ${code}`);
        if (this.child === child) {
          this.child = null;
        }
      });
    });
    // Cleared whichever way the start ends, so the next click after a failure tries again.
    this.starting = pending;
    void pending.finally(() => { this.starting = null; });
    return pending;
  }

  stop(): Promise<HelperOutcome> {
    const child = this.child;
    if (!child) {
      // Started elsewhere (a terminal, a schedule): this window has no handle to it.
      return Promise.resolve({ ok: false, why: "elsewhere" });
    }
    this.child = null;
    (this.deps.kill ?? ((c) => void c.kill()))(child);
    return Promise.resolve({ ok: true, why: "" });
  }

  /** Window closing: the helper this window started goes with it. */
  dispose(): void {
    void this.stop();
  }
}
