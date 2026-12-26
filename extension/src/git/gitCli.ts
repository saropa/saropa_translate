/*
 * The project's own Git, run as the `git` program (UI plan 9.1, work item 14: Translate > Finish).
 *
 * Why the program and not only VS Code's Git extension API: the API's `commit()` takes no paths, so it would
 * commit whatever else the person had staged. The tool must commit only the translation files it lists, by
 * explicit path (`git commit --only -- <path> ...`), which only the program offers. The program used is the
 * one VS Code's built-in Git extension found (extension.ts hands its path to setGitPath), so the screens and
 * VS Code's Source Control view always use the same Git; "git" on the PATH is the fallback.
 *
 * Every call: no shell (arguments are passed as a list, so a commit message or a file name can never run
 * anything), no prompt on the terminal (GIT_TERMINAL_PROMPT=0, so a push that needs a password fails with a
 * message instead of hanging), a time limit, and the output bounded.
 *
 * No vscode import: tested against temporary repositories without VS Code.
 */
import { execFile } from "child_process";

import { reportError, t } from "../errorReport";
import { killTree, noteSpawned } from "../processTree";

/** What one git call gave. `code` is null when git could not be started or ran out of time. */
export interface GitResult {
  code: number | null;
  stdout: string;
  stderr: string;
  /**
   * "missing": the git program was not found; "timeout": it ran past its limit; "stopped": the caller's signal
   * ended it (Stop); "exit": it ended by itself.
   */
  reason: "exit" | "missing" | "timeout" | "stopped";
}

/** Choices of one git call. */
export interface GitRunOptions {
  timeoutMs?: number;
  /** Aborting it ends git and every program git started. */
  signal?: AbortSignal;
  /**
   * End git's whole process tree at the limit. For a call that runs the project's hooks: ending git alone leaves
   * the hook's programs running (and on Windows, git.exe in Git\cmd is only a launcher of the real git).
   */
  tree?: boolean;
}

/** Runs git with these arguments in this folder. Injected in tests; gitRunner() is the real one. */
export type GitRun = (args: string[], cwd: string, options?: GitRunOptions) => Promise<GitResult>;

/** A read (status, branch) answers quickly; a slow one means something is wrong, so it is cut off. */
export const READ_TIMEOUT_MS = 20_000;
/** A push talks to the network and may wait for a sign-in window, so it gets longer. */
export const PUSH_TIMEOUT_MS = 180_000;
/**
 * A commit runs the project's own commit checks (the tool's translation check reads every translation file, and the
 * project may add more), which take minutes on a large project. Fix: a commit had the read limit (20 seconds), so
 * git was ended in the middle of the check. The limit only catches a check that never ends; Stop ends it sooner.
 */
export const COMMIT_TIMEOUT_MS = 600_000;
/** After a tree kill, how long to wait for the output pipes to close before they are dropped. */
const PIPE_CLOSE_MS = 20_000;
/** Largest output kept: a status of thousands of files fits; anything larger is not a translation change. */
const MAX_OUTPUT = 16 * 1024 * 1024;

/** The git program VS Code's Git extension uses, once known; "git" until then. */
let gitPath = "git";

/** Use the git program VS Code's Git extension found (extension.ts), so both always run the same Git. */
export function setGitPath(path: string | null | undefined): void {
  // An empty answer (the Git extension is off) keeps the PATH lookup rather than an unusable empty name.
  gitPath = path && path.trim() ? path : "git";
}

/** The git program in use (for the log line of a failed call). */
export function currentGitPath(): string {
  return gitPath;
}

/**
 * The real runner. The environment drops anything that could make git wait for a person on a terminal
 * nobody sees; a credential helper with its own window (Git Credential Manager) still works, because the
 * click that started a push is the person's.
 */
export function gitRunner(): GitRun {
  return (args, cwd, options) => new Promise((resolve) => {
    const env = { ...process.env, GIT_TERMINAL_PROMPT: "0", GIT_OPTIONAL_LOCKS: "0", LC_ALL: "C" };
    // GIT_OPTIONAL_LOCKS=0: a status read never takes the index lock, so it cannot block VS Code's own Git.
    // LC_ALL=C: git's messages in English, so the few the code reads ("nothing to commit") are stable.
    // The command line for the log only (git arguments carry no secrets; the remote URL is never an argument here).
    const command = [gitPath, ...args].join(" ");
    const limit = options?.timeoutMs ?? READ_TIMEOUT_MS;
    // Why the call was ended from here (tree kill), or null while git ends on its own terms.
    let ended: "timeout" | "stopped" | null = null;
    let timer: NodeJS.Timeout | undefined;
    let pipes: NodeJS.Timeout | undefined;
    let onAbort: (() => void) | undefined;
    // Stop pressed before git started: nothing is started at all.
    if (options?.signal?.aborted) {
      resolve({ code: null, stdout: "", stderr: "", reason: "stopped" });
      return;
    }
    try {
    // execFile's own limit ends only the one process, so a tree call keeps its own timer instead (below).
    const child = execFile(gitPath, args, { cwd, env, windowsHide: true, timeout: options?.tree ? 0 : limit,
      maxBuffer: MAX_OUTPUT, encoding: "utf8" }, (error, stdout, stderr) => {
      // The call is over: no timer or listener may act on a finished process.
      clearTimeout(timer);
      clearTimeout(pipes);
      if (onAbort) {
        options?.signal?.removeEventListener("abort", onAbort);
      }
      if (ended === "stopped") {
        resolve({ code: null, stdout: String(stdout || ""), stderr: String(stderr || ""), reason: "stopped" });
        return;
      }
      // A git that finished cleanly in the instant the limit passed still succeeded.
      if (!error) {
        resolve({ code: 0, stdout, stderr, reason: "exit" });
        return;
      }
      const err = error as NodeJS.ErrnoException & { killed?: boolean; code?: number | string };
      // ENOENT: no git program at that path (Git not installed, or the Git extension's path is gone).
      if (err.code === "ENOENT") {
        // Quiet: Finish shows "Git was not found" in its own card; the log gets the path that failed.
        reportError("git run missing", err, { quiet: true, command, paths: [cwd], what: t("Git could not be started."),
          todo: t("Install Git or set its path, then try again.") });
        resolve({ code: null, stdout: "", stderr: String(err.message || ""), reason: "missing" });
        return;
      }
      // execFile kills the child at the time limit and says so with `killed`; a tree call records it in `ended`.
      if (err.killed || ended === "timeout") {
        reportError("git run timeout", err, { quiet: true, severity: "warning", command, paths: [cwd], stderrTail: String(stderr || ""),
          what: t("Git did not answer in time and was stopped."), todo: t("Try again; open [the log](log:last) to see what it printed.") });
        resolve({ code: null, stdout: String(stdout || ""), stderr: String(stderr || ""), reason: "timeout" });
        return;
      }
      resolve({ code: typeof err.code === "number" ? err.code : 1, stdout: String(stdout || ""), stderr: String(stderr || ""),
        reason: "exit" });
    });
    // Only a call that runs hooks, or can be stopped, ends the whole tree itself.
    if (options?.tree) {
      noteSpawned(child);
      const end = (why: "timeout" | "stopped") => {
        ended = why;
        killTree(child);
        // The callback waits for the output pipes; a program that outlives the kill would hold them for ever.
        pipes = setTimeout(() => {
          child.stdout?.destroy();
          child.stderr?.destroy();
        }, PIPE_CLOSE_MS);
      };
      timer = setTimeout(() => end("timeout"), limit);
      if (options.signal) {
        onAbort = () => {
          clearTimeout(timer);
          end("stopped");
        };
        options.signal.addEventListener("abort", onAbort, { once: true });
      }
    }
    } catch (err) {
      // execFile can throw before it starts (a bad cwd type, an argument that is not a string): the caller still gets
      // a result, never a rejected promise or a hang.
      reportError("git run spawn", err, { quiet: true, command, paths: [cwd], what: t("Git could not be started."),
        todo: t("Install Git or set its path, then try again.") });
      resolve({ code: null, stdout: "", stderr: String((err as Error)?.message || err), reason: "missing" });
    }
  });
}
