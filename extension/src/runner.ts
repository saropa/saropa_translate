/*
 * One streamed child process for a page run (no vscode import, so tests drive it with a real slow
 * child or a fake spawn).
 *
 * Fix (owner: a run showed only "Running" and looked hung): the run used execFile, which hands over
 * output only after the child ends. This spawns, passes each chunk on as it arrives, can be
 * cancelled, and settles with a reason on every path: exit, start failure, time limit, cancel, or a
 * child that exited while something it started still holds its output open.
 */
import { ChildProcess, spawn, SpawnOptions } from "child_process";

/** Why a run ended. */
export type EndReason = "exit" | "spawn" | "timeout" | "cancel";

export interface RunResult {
  reason: EndReason;
  /** The exit code; null when the child never started or was killed by a signal. */
  code: number | null;
  signal: string | null;
  /** The error text of a start failure, else "". */
  error: string;
  /** Combined output, the newest part when it passed the size limit. */
  output: string;
  /** True when earlier output was dropped. */
  truncated: boolean;
}

export interface RunOptions {
  env: Record<string, string>;
  cwd: string;
  timeoutMs: number;
  /** Output kept in memory; a longer run keeps its newest part and is never stopped for size. */
  maxChars?: number;
  /** How long to wait for the output to close after the child exited. */
  graceMs?: number;
  onData?: (chunk: string) => void;
  spawn?: (file: string, args: string[], options: SpawnOptions) => ChildProcess;
}

export interface Running {
  done: Promise<RunResult>;
  cancel(): void;
}

/** Stop a child and, on Windows, everything it started (npm, test children). */
function killTree(child: ChildProcess): void {
  if (process.platform === "win32" && child.pid) {
    // taskkill is part of Windows; a failure to start it falls back to the plain kill.
    spawn("taskkill", ["/pid", String(child.pid), "/T", "/F"], { windowsHide: true }).on("error", () => child.kill());
    return;
  }
  child.kill();
}

/** Start one child without a shell. The promise never rejects. */
export function startRun(file: string, args: string[], o: RunOptions): Running {
  const limit = o.maxChars ?? 2_000_000;
  let output = "";
  let truncated = false;
  let stop: EndReason | null = null;
  let child: ChildProcess | null = null;
  let finish: (code: number | null, signal: string | null, error?: string) => void = () => undefined;
  // Set once the child runs; before that there is nothing to cancel.
  let cancel: () => void = () => undefined;
  const done = new Promise<RunResult>((resolve) => {
    let settled = false;
    let grace: NodeJS.Timeout | undefined;
    let forced: NodeJS.Timeout | undefined;
    let limitTimer: NodeJS.Timeout | undefined;
    finish = (code, signal, error = "") => {
      // Several events can report the same end; only the first counts.
      if (settled) {
        return;
      }
      settled = true;
      [grace, forced, limitTimer].forEach((timer) => timer && clearTimeout(timer));
      resolve({ reason: stop ?? (error ? "spawn" : "exit"), code, signal, error, output, truncated });
    };
    const take = (chunk: unknown) => {
      const text = String(chunk);
      output += text;
      if (output.length > limit) {
        output = output.slice(-limit);
        truncated = true;
      }
      try {
        o.onData?.(text);
      } catch {
        // A display problem must not end the run or lose its result.
      }
    };
    // A requested stop kills the child; if it never reports back, the run still settles.
    const halt = (why: EndReason) => {
      if (settled || stop) {
        return;
      }
      stop = why;
      killTree(child!);
      forced = setTimeout(() => finish(null, null), 5000);
    };
    try {
      child = (o.spawn ?? spawn)(file, args, { env: o.env, cwd: o.cwd, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
    } catch (err) {
      finish(null, null, String((err as Error)?.message || err));
      return;
    }
    child.stdout?.setEncoding("utf8");
    child.stderr?.setEncoding("utf8");
    child.stdout?.on("data", take);
    child.stderr?.on("data", take);
    child.on("error", (err) => finish(null, null, err.message));
    // "close" is the normal end (all output read); "exit" alone arrives when a grandchild keeps the pipe.
    child.on("close", (code, signal) => finish(code, signal));
    child.on("exit", (code, signal) => { grace = setTimeout(() => finish(code, signal), o.graceMs ?? 3000); });
    limitTimer = setTimeout(() => halt("timeout"), o.timeoutMs);
    cancel = () => halt("cancel");
  });
  return { done, cancel: () => cancel() };
}
