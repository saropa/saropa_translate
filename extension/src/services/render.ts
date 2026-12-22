/*
 * The live plural and placeholder preview service (contract C-D render, WOW 5).
 *
 * One long-lived `translate.py render --serve` child answers every preview request while the user
 * types: one JSON line in, one JSON line out, in order. The child is started on the first request,
 * not at activation, so a session that never opens a preview never starts Python. A child that dies
 * is started again on the next request; one that keeps dying is given up on with a plain line.
 *
 * Request ids: screens on several panels may send the same id, so each request gets this service's
 * own id on the way to the child and the screen's id is put back on the reply.
 *
 * No vscode import: spawn, Python, the tool folder and the environment are injected, so the tests run
 * a fake child. No model, network or file write happens in the child (it only reads strings).
 */
import { ChildProcess, spawn as nodeSpawn, SpawnOptions } from "child_process";
import * as path from "path";

import { reportError, safe, safeHandler, t } from "../errorReport";
import { childEnvFor } from "../pageGate";

/** A long-lived service a screen calls while the user types. */
export interface LineService {
  /** Answer one request; rejects with a plain line when it cannot. */
  request(request: unknown): Promise<unknown>;
  dispose(): void;
}

/** Thrown by a service that is not built yet; the router answers with this line. */
export class ServiceNotBuilt extends Error {
  constructor(name: string) {
    super(`${name} is not available yet`);
    this.name = "ServiceNotBuilt";
  }
}

/** What the render service needs from the extension; every member is replaceable in tests. */
export interface RenderServiceDeps {
  /** The tool folder (holds scripts/translate.py), or null when it is not found. */
  repo(): string | null;
  /** The Python command, program first ("py", "-3"). */
  python(): string[];
  /** The environment the child starts from (the owner go-ahead is always removed). */
  env?(): Record<string, string | undefined>;
  spawn?: (file: string, args: string[], options: SpawnOptions) => ChildProcess;
  /** How long one reply may take before the child is treated as stuck (ms). */
  timeoutMs?: number;
  /** Timers, replaceable so tests need not wait. */
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (handle: unknown) => void;
  /** One line for the extension's own log (never shown on a screen). */
  log?: (line: string) => void;
}

/** A reply slower than this means the child is stuck; it is stopped and started again next time. */
const DEFAULT_TIMEOUT_MS = 10_000;
/** Child deaths in a row (no good reply between) after which the service stops trying. */
const MAX_FAILURES = 3;
/** The longest request line sent; a longer one is refused here rather than flooding the child. */
const MAX_LINE = 200_000;

/** One request waiting for its reply. */
interface Waiter {
  screenId: unknown;
  resolve(value: unknown): void;
  reject(error: Error): void;
  timer: unknown;
}

/** The real `render --serve` service. Constructed without deps it answers "not available yet". */
export class RenderService implements LineService {
  private child: ChildProcess | null = null;
  private buffer = "";
  private nextId = 1;
  private failures = 0;
  private disposed = false;
  private readonly waiting = new Map<number, Waiter>();

  constructor(private readonly deps?: RenderServiceDeps) {}

  /** Send one request to the child; resolves with the contract reply (ok true or false). */
  request(request: unknown): Promise<unknown> {
    // Without deps the extension has not wired the service yet (contract stub behaviour).
    if (!this.deps) {
      return Promise.reject(new ServiceNotBuilt("render"));
    }
    if (this.disposed) {
      return Promise.reject(new Error("The preview has stopped."));
    }
    // The contract request is an object; anything else is a defect in the screen.
    if (!request || typeof request !== "object" || Array.isArray(request)) {
      return Promise.reject(new Error("The preview request cannot be read."));
    }
    if (this.failures >= MAX_FAILURES) {
      return Promise.reject(new Error("The preview cannot start: Python stopped several times."));
    }
    const id = this.nextId++;
    const screenId = (request as { id?: unknown }).id ?? null;
    const line = JSON.stringify({ ...(request as Record<string, unknown>), id });
    if (line.length > MAX_LINE) {
      return Promise.reject(new Error("The text is too long to preview."));
    }
    const child = this.ensureChild();
    // ensureChild returns null when Python or the tool cannot be started; it has said why.
    if (!child || !child.stdin) {
      return Promise.reject(new Error(this.startProblem));
    }
    return new Promise((resolve, reject) => {
      const timer = this.timer(() => this.onTimeout(id), this.deps!.timeoutMs ?? DEFAULT_TIMEOUT_MS);
      this.waiting.set(id, { screenId, resolve, reject, timer });
      try {
        child.stdin!.write(line + "\n");
      } catch (err) {
        // A closed pipe throws here on some platforms; the close handler restarts next time.
        this.settle(id, new Error(`The preview could not be sent: ${(err as Error).message}`));
      }
    });
  }

  /** Stop the child and fail every waiting request. */
  dispose(): void {
    this.disposed = true;
    this.stopChild(new Error("The preview has stopped."));
  }

  /** Why the last start failed, for the rejection line. */
  private startProblem = "The preview cannot start.";

  /** The running child, started when there is none; null when it cannot start. */
  private ensureChild(): ChildProcess | null {
    if (this.child) {
      return this.child;
    }
    const deps = this.deps!;
    const repo = deps.repo();
    // No tool folder: nothing to run. The Setup screen already says how to fix it.
    if (!repo) {
      this.startProblem = "The preview cannot start: the Saropa Translate tool folder is not found.";
      return null;
    }
    const python = deps.python();
    const script = path.join(repo, "scripts", "translate.py");
    const env = childEnvFor((deps.env ?? (() => process.env))(), false, false);
    let child: ChildProcess;
    try {
      child = (deps.spawn ?? nodeSpawn)(python[0], [...python.slice(1), "-B", script, "render", "--serve"], {
        cwd: repo, env, windowsHide: true, stdio: ["pipe", "pipe", "pipe"],
      });
    } catch (err) {
      this.failures += 1;
      this.startProblem = `The preview cannot start: ${(err as Error).message}`;
      return null;
    }
    this.child = child;
    this.buffer = "";
    child.stdout?.setEncoding("utf8");
    // Listener bodies are trapped: a throw in an event handler would be an uncaught exception outside any report.
    child.stdout?.on("data", (chunk: string) => safe("render output", () => this.onData(child, chunk),
      { quiet: true, severity: "warning", what: t("The rendering helper's output could not be handled.") }));
    // Stderr is drained so a full pipe can never stall the child; it goes to the log only.
    child.stderr?.setEncoding("utf8");
    child.stderr?.on("data", safeHandler("render stderr", (chunk: string) => this.deps?.log?.(`render: ${String(chunk).trim()}`),
      { quiet: true, severity: "warning", what: t("The rendering helper's messages could not be logged.") }));
    child.on("error", safeHandler("render error event", (err: Error) => this.onExit(child, `Python could not be started: ${err.message}`),
      { quiet: true, severity: "warning", what: t("The rendering helper could not be started.") }));
    // A write to a child that already ended raises an error event on its stdin; with no listener it is an uncaught
    // exception in the extension host. The close event fails the waiting requests, so this one is only logged.
    child.stdin?.on("error", safeHandler("render stdin", (err: Error) => this.deps?.log?.(`render: input pipe closed: ${err.message}`),
      { quiet: true, severity: "warning", what: t("The rendering helper stopped reading its requests.") }));
    child.on("close", (code: number | null) => safe("render exit", () => this.onExit(child, `The preview stopped (${code ?? "signal"}).`),
      { quiet: true, severity: "warning", what: t("The preview helper's end could not be handled.") }));
    return child;
  }

  /** Split the child's output into lines and settle the request each reply names. */
  private onData(child: ChildProcess, chunk: string): void {
    // Output from a child already replaced belongs to nobody.
    if (child !== this.child) {
      return;
    }
    this.buffer += chunk;
    let end = this.buffer.indexOf("\n");
    while (end >= 0) {
      const line = this.buffer.slice(0, end).trim();
      this.buffer = this.buffer.slice(end + 1);
      if (line) {
        this.onLine(line);
      }
      end = this.buffer.indexOf("\n");
    }
  }

  /** One reply line: match it by id; a reply that cannot be matched is logged and dropped. */
  private onLine(line: string): void {
    let reply: Record<string, unknown>;
    try {
      reply = JSON.parse(line);
    } catch (err) {
      this.deps?.log?.(`render: unreadable reply ${line.slice(0, 200)}`);
      // Also in the error log with the head of the line: the render child printed prose or a traceback, not JSON.
      reportError("render reply parse", err, { severity: "warning", stderrTail: line.slice(0, 500),
        what: t("The rendering helper printed a reply that could not be read."), todo: t("Open [the log](log:last) to see what it printed.") });
      return;
    }
    const id = typeof reply.id === "number" ? reply.id : null;
    // A null id is the child's answer to a line it could not read; replies keep request order, so
    // it belongs to the oldest waiting request.
    const key = id !== null && this.waiting.has(id) ? id : (id === null ? this.oldest() : null);
    if (key === null) {
      this.deps?.log?.(`render: reply for no request ${line.slice(0, 200)}`);
      return;
    }
    const waiter = this.waiting.get(key)!;
    this.failures = 0;
    this.settle(key, null, { ...reply, id: waiter.screenId });
  }

  /** The id of the request waiting longest, or null. */
  private oldest(): number | null {
    const first = this.waiting.keys().next();
    return first.done ? null : first.value;
  }

  /** The child ended or failed to start: count it, fail what it held, start afresh next time. */
  private onExit(child: ChildProcess, line: string): void {
    // A second event (error then close) for a child already handled is ignored.
    if (child !== this.child) {
      return;
    }
    this.failures += 1;
    this.child = null;
    this.deps?.log?.(`render: ${line}`);
    this.failAll(new Error(line));
  }

  /** No reply in time: the child is stuck, so it is stopped; the next request starts a new one. */
  private onTimeout(id: number): void {
    if (!this.waiting.has(id)) {
      return;
    }
    this.failures += 1;
    this.stopChild(new Error("The preview did not answer in time."));
  }

  /** Kill the child (if any) and fail every waiting request with *error*. */
  private stopChild(error: Error): void {
    const child = this.child;
    this.child = null;
    if (child) {
      try {
        child.kill();
      } catch {
        // Already gone: nothing to stop.
      }
    }
    this.failAll(error);
  }

  /** Reject every waiting request. */
  private failAll(error: Error): void {
    for (const id of [...this.waiting.keys()]) {
      this.settle(id, error);
    }
  }

  /** Resolve or reject one waiting request and clear its timer. */
  private settle(id: number, error: Error | null, value?: unknown): void {
    const waiter = this.waiting.get(id);
    if (!waiter) {
      return;
    }
    this.waiting.delete(id);
    (this.deps?.clearTimer ?? ((h: unknown) => clearTimeout(h as NodeJS.Timeout)))(waiter.timer);
    if (error) {
      waiter.reject(error);
    } else {
      waiter.resolve(value);
    }
  }

  /** Start a timer through the injected clock, or the real one. */
  private timer(fn: () => void, ms: number): unknown {
    // Every timer body is trapped: a throw inside a timer would escape as an uncaught exception outside any report.
    const guarded = () => { safe("render timer", fn, { quiet: true, severity: "warning", what: t("A rendering step could not finish.") }); };
    return (this.deps?.setTimer ?? ((f: () => void, ms2: number) => setTimeout(f, ms2)))(guarded, ms);
  }
}
