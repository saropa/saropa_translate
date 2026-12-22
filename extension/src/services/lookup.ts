/*
 * The text lookup service (contract C-D lookup, WOW 9): English, every language and its problems for
 * one text, for the hover in code and the Problems tab.
 *
 * One long-lived `translate.py lookup --serve --project <folder>` child per project folder, shared by
 * the hover and the screens' service router. The Python side only reads, and the child never gets the
 * owner go-ahead.
 *
 * No vscode import at load time: vscodeContext() requires it only when VS Code calls it, so the unit
 * tests load this file under plain node.
 */
import { ChildProcess, SpawnOptions, spawn as nodeSpawn } from "child_process";
import * as fs from "fs";
import * as path from "path";
import { diagnostic } from "../logFile";
import { reportError, safe, safeHandler, t } from "../errorReport";

import { Timers, REAL_TIMERS } from "../checks/watch";
import { pythonCommand } from "../fallback";
import { childEnvFor, withDisplayLanguage } from "../pageGate";
import { SETTINGS_ENV, repoRoot } from "../paths";
import { LineSplitter } from "../progressLine";
import { LineService } from "./render";

/** Longest wait for one reply. The first one parses every translation file of the project. */
export const LOOKUP_TIMEOUT_MS = 60_000;
/** Longest text ID sent; nothing longer is a text ID. */
export const MAX_KEY = 2000;
/** Children kept alive at once (several folders open); the oldest is stopped beyond this. */
const MAX_CHILDREN = 3;

/** One problem of one language, with the id the Problems rows use. */
export interface LookupProblem {
  id: string;
  kind: string;
  severity: string;
  detail: string;
}

/** One language of a reply; `note` says why a value is null when it is not simply missing. */
export interface LookupValue {
  locale: string;
  name: string;
  value: string | null;
  problems: LookupProblem[];
  note?: "unreadable" | "english_only";
}

/** One reply line (docs/contracts/lookup.md). */
export interface LookupReply {
  id: number | string | null;
  ok: boolean;
  key: string;
  english?: string;
  values?: LookupValue[];
  defined_in?: { file: string; line: number } | null;
  error?: { reason_key: string; line: string };
}

/** Where one lookup runs: the project, the tool and the Python to start it with. */
export interface LookupContext {
  folder: string;
  repo: string;
  python: string[];
  /** The saropaTranslate.dataPath setting, or "" for the default data folder. */
  dataOverride: string;
}

type Spawn = (file: string, args: string[], options: SpawnOptions) => ChildProcess;

/** One request waiting for its reply. */
interface Waiting {
  resolve(reply: LookupReply): void;
  reject(err: Error): void;
  timer: unknown;
}

/** One running child and the requests it still owes an answer. */
interface Server {
  child: ChildProcess;
  waiting: Map<number, Waiting>;
}

/** What the client needs; tests pass fakes. */
export interface LookupClientDeps {
  spawn: Spawn;
  env(): Record<string, string | undefined>;
  timers: Timers;
  timeoutMs: number;
  log(line: string): void;
}

/** Runs the serve children and matches replies to requests by id. */
export class LookupClient {
  private readonly servers = new Map<string, Server>();
  private next = 1;

  constructor(private readonly deps: LookupClientDeps) {}

  /** Ask for one text. Rejects with one plain line when no reply can be had. */
  lookup(context: LookupContext, key: string): Promise<LookupReply> {
    let server: Server;
    try {
      server = this.server(context);
    } catch (err) {
      this.deps.log(`lookup start: ${String((err as Error)?.message || err)}`);
      // The caller shows the rejection's plain line; the log gets the cause and the folder involved.
      reportError("lookup start", err, { quiet: true, paths: [context.folder], what: t("The translations could not be read."),
        todo: t("Check that Python and the tool files are set up, then try again.") });
      return Promise.reject(new Error("The translations could not be read."));
    }
    const id = this.next++;
    return new Promise((resolve, reject) => {
      const timer = this.deps.timers.setTimeout(() => {
        // Replies come in order, so a stuck request blocks every later one: stop the child. Trapped: a kill that throws
        // must not escape the timer, and the waiting requests are failed by stop() before its kill.
        safe("lookup timeout", () => this.stop(server, "no reply in time"), { quiet: true, severity: "warning",
          what: t("A translation lookup did not answer and could not be stopped.") });
      }, this.deps.timeoutMs);
      server.waiting.set(id, { resolve, reject, timer });
      // JSON.stringify escapes line breaks, so one request is always one line.
      server.child.stdin?.write(JSON.stringify({ id, op: "key", key }) + "\n");
    });
  }

  /** Stop every child (deactivation, or another folder is the project). */
  dispose(): void {
    for (const server of [...this.servers.values()]) {
      this.stop(server, "stopped");
    }
  }

  /** The running child for this context, started when there is none. */
  private server(context: LookupContext): Server {
    const name = JSON.stringify([context.folder, context.repo, context.python, context.dataOverride]);
    const running = this.servers.get(name);
    if (running) {
      return running;
    }
    // Map order is insertion order, so the first entry is the oldest child.
    if (this.servers.size >= MAX_CHILDREN) {
      this.stop(this.servers.values().next().value as Server, "replaced");
    }
    // Never the owner go-ahead: a lookup only reads.
    const env = childEnvFor(this.deps.env(), false, false);
    if (context.dataOverride) {
      env[SETTINGS_ENV] = context.dataOverride;
    }
    const args = [...context.python.slice(1), "-B", path.join(context.repo, "scripts", "translate.py"),
      "lookup", "--serve", "--project", context.folder];
    // A synchronous spawn failure propagates to lookup()'s own try (it reports "lookup start" and rejects).
    const child = this.deps.spawn(context.python[0], args,
      { cwd: context.repo, env, windowsHide: true, stdio: ["pipe", "pipe", "pipe"] });
    const server: Server = { child, waiting: new Map() };
    this.servers.set(name, server);
    const replies = new LineSplitter((line) => this.reply(server, line));
    child.stdout?.setEncoding("utf8");
    child.stderr?.setEncoding("utf8");
    // Trapped: a throw in a listener would be an uncaught exception outside any report.
    child.stdout?.on("data", (chunk: string) => safe("lookup output", () => replies.push(String(chunk)),
      { quiet: true, severity: "warning", what: t("The translation lookup's output could not be handled.") }));
    // stderr is for the developer console only; it is never shown on a screen.
    child.stderr?.on("data", safeHandler("lookup stderr", (chunk: string) => this.deps.log(`lookup: ${String(chunk).trim()}`),
      { quiet: true, severity: "warning", what: t("The translation lookup's messages could not be logged.") }));
    // A write to a dead child raises on the stream; without a listener it would crash the host. Quiet: the pending
    // requests fail with a plain line that the caller shows; stop() itself is the whole body.
    child.stdin?.on("error", safeHandler("lookup stdin", (err: Error) => this.stop(server, err.message),
      { quiet: true, severity: "warning", what: t("The translation lookup stopped reading its requests.") }));
    child.on("error", safeHandler("lookup error event", (err: Error) => {
      // The lookup child never ran (or its pipe broke): reported with the command, then stopped as before.
      reportError("lookup child", err, { quiet: true, severity: "warning", command: [context.python[0], ...args].join(" "),
        paths: [context.repo], what: t("The translation lookup could not be started."),
        todo: t("Check that Python and the tool files are set up, then try again.") });
      this.stop(server, err.message);
    }, { quiet: true, severity: "warning", what: t("The translation lookup could not be started."),
      // The requests still waiting on this child must be failed even when the report above threw.
      onError: () => this.stop(server, "could not be started") }));
    child.on("close", safeHandler("lookup close event", (code: number | null) => {
      // A non-zero or signal end of the long-running child is a failure the pending requests only see as "could not be read".
      if (code !== 0 && [...this.servers.values()].includes(server)) {
        reportError("lookup child exit", new Error(`lookup child ended with ${code}`), { quiet: true, severity: "warning",
          exitCode: code, command: [context.python[0], ...args].join(" "), what: t("The translation lookup stopped unexpectedly."),
          todo: t("Open [the log](log:last) to see what it printed.") });
      }
      this.stop(server, `ended with ${code}`);
    }, { quiet: true, severity: "warning", what: t("The end of the translation lookup could not be handled."),
      onError: () => this.stop(server, "ended") }));
    return server;
  }

  /** Match one output line to its request. */
  private reply(server: Server, line: string): void {
    let reply: LookupReply;
    try {
      reply = JSON.parse(line) as LookupReply;
    } catch (err) {
      this.deps.log(`lookup: unreadable reply ${line.slice(0, 200)}`);
      // Also in the error log with the head of the line: a reply that is not JSON means the child printed prose or a traceback.
      reportError("lookup reply parse", err, { severity: "warning", stderrTail: line.slice(0, 500),
        what: t("The translation lookup printed a reply that could not be read."), todo: t("Open [the log](log:last) to see what it printed.") });
      return;
    }
    const waiting = typeof reply?.id === "number" ? server.waiting.get(reply.id) : undefined;
    if (!waiting) {
      return;
    }
    server.waiting.delete(reply.id as number);
    this.deps.timers.clearTimeout(waiting.timer);
    waiting.resolve(reply);
  }

  /** Forget a child, stop it and fail what it still owed; the next request starts a new one. */
  private stop(server: Server, why: string): void {
    let found = false;
    for (const [name, running] of this.servers) {
      if (running === server) {
        this.servers.delete(name);
        found = true;
      }
    }
    // close, error and a stream error can all arrive for one child; only the first counts.
    if (!found) {
      return;
    }
    this.deps.log(`lookup: ${why}`);
    for (const waiting of server.waiting.values()) {
      this.deps.timers.clearTimeout(waiting.timer);
      waiting.reject(new Error("The translations could not be read."));
    }
    server.waiting.clear();
    server.child.kill();
  }
}

/**
 * VS Code's display language, or null under plain node (the unit tests have no "vscode" module), where
 * the child environment is then left as it is.
 */
function displayLanguage(): string | null {
  try {
    // Required here, not at the top, for the same reason as vscodeContext().
    return (require("vscode") as typeof import("vscode")).env.language || null;
  } catch {
    return null;
  }
}

/** The one client of the extension host, so the hover and the screens share the loaded files. */
let shared: LookupClient | null = null;

/** The shared client, made on first use. */
export function sharedClient(): LookupClient {
  shared = shared || new LookupClient({
    // VS Code's display language as the language of the tool's messages (settings UI plan 4.6 item 2).
    spawn: nodeSpawn, env: () => withDisplayLanguage(process.env, displayLanguage()), timers: REAL_TIMERS, timeoutMs: LOOKUP_TIMEOUT_MS,
    // The extension's Output panel channel (logFile.diagnostic), not the developer console nobody sees.
    log: (line) => diagnostic(line),
  });
  return shared;
}

/**
 * The extension folder, found by walking up from *start* to the nearest folder holding package.json.
 * Why a walk and not a fixed count of "..": the code runs from out/src/services under tsc (the unit
 * tests) but from the single bundle out/extension.js when packaged, so __dirname sits at a different
 * depth in each. Falls back to the start folder's parent when none is found (never throws).
 */
export function extensionFolder(start: string, exists: (file: string) => boolean = fs.existsSync): string {
  let folder = path.resolve(start);
  for (;;) {
    if (exists(path.join(folder, "package.json"))) {
      return folder;
    }
    const parent = path.dirname(folder);
    // Reached the filesystem root without a manifest: give up with the nearest sensible folder.
    if (parent === folder) {
      return path.resolve(start, "..");
    }
    folder = parent;
  }
}

/**
 * The lookup context of a file in the window, from the settings. With no file given, the folder of
 * the active editor wins, then the first folder (a focused screen leaves no active editor). Null
 * without a folder or without the tool files.
 */
export function vscodeContext(file?: unknown): LookupContext | null {
  // Required here, not at the top: plain node has no "vscode" module.
  const vscode = require("vscode") as typeof import("vscode");
  const uri = (file as import("vscode").Uri | undefined) ?? vscode.window.activeTextEditor?.document.uri;
  const found = uri ? vscode.workspace.getWorkspaceFolder(uri) : undefined;
  // A named file outside every folder has no project; a screen request falls back to the first folder.
  const folder = found ?? (file ? undefined : vscode.workspace.workspaceFolders?.[0]);
  if (!folder || folder.uri.scheme !== "file") {
    return null;
  }
  const config = vscode.workspace.getConfiguration("saropaTranslate");
  // The extension folder. Fix: a fixed three-levels-up from __dirname broke in the single bundle
  // (out/extension.js, one level below the extension folder) and would point at the wrong place.
  const extensionPath = extensionFolder(__dirname);
  const repo = repoRoot(config.get<string>("repoPath", ""), extensionPath, fs.existsSync);
  if (!repo) {
    return null;
  }
  // The same plain trim the rest of the extension applies to this setting.
  const dataOverride = config.get<string>("dataPath", "").trim();
  return { folder: folder.uri.fsPath, repo, dataOverride,
    python: pythonCommand(config.get<string>("pythonPath", ""), process.platform) };
}

/** The screens' side of the lookup: {op:"key", key} in, the reply line out. */
export class LookupService implements LineService {
  constructor(private readonly context: () => LookupContext | null = () => vscodeContext(),
              private readonly client: () => LookupClient = sharedClient) {}

  request(request: unknown): Promise<unknown> {
    const r = (request || {}) as { op?: unknown; key?: unknown };
    // The request comes from a webview, so it is checked before it reaches the child.
    if (r.op !== "key" || typeof r.key !== "string" || !r.key || r.key.length > MAX_KEY) {
      return Promise.reject(new Error("The request cannot be read."));
    }
    const context = this.context();
    if (!context) {
      return Promise.reject(new Error("Open a project folder to look up a text."));
    }
    return this.client().lookup(context, r.key);
  }

  dispose(): void {
    // Stops the shared children too; the next hover starts one again.
    this.client().dispose();
  }
}
