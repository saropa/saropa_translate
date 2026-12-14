/*
 * File-change triggers for the checks (plan 4A.4):
 *   - changes are collected until 2 seconds after the last one, so saving several files, switching a
 *     git branch or a formatter run starts one check, not many;
 *   - changes inside folders the tool never reads (.git, build, node_modules, reports) are ignored;
 *   - while a run or a fix writes files, the watch is suspended; the run starts one check at its end.
 *
 * The VS Code file watcher is injected (extension.ts), so the tests drive this with fake events and
 * fake timers.
 */
import * as path from "path";

import { safe } from "../errorReport";
import { Disposable } from "./types";

/** How long the watch waits after the last change before it hands the batch on. */
export const DEBOUNCE_MS = 2000;
/** Folders whose changes never start a check. `reports` holds the tool's own logs and exports. */
export const IGNORED_FOLDERS = [".git", "build", "node_modules", "reports"];

/** The timer functions the watch uses (real ones in the extension, fakes in tests). */
export interface Timers {
  setTimeout(fn: () => void, ms: number): unknown;
  clearTimeout(handle: unknown): void;
}

/** The real timers. */
export const REAL_TIMERS: Timers = {
  // Every callback is trapped: a throw inside a timer would be an uncaught exception outside any report.
  setTimeout: (fn, ms) => setTimeout(() => safe("check watch timer", fn, { quiet: true, severity: "warning" }), ms),
  clearTimeout: (handle) => clearTimeout(handle as NodeJS.Timeout),
};

/** A path relative to the project with forward slashes, or null when it is outside the project. */
export function relativeTo(folder: string, file: string): string | null {
  const rel = path.relative(folder, file);
  // ".." or an absolute result means another drive or a folder above the project.
  if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) {
    return null;
  }
  return rel.split(path.sep).join("/");
}

/** True when a relative path lies in a folder the checks never read. */
export function isIgnored(rel: string): boolean {
  return rel.split("/").some((part) => IGNORED_FOLDERS.includes(part.toLowerCase()));
}

/**
 * A glob pattern as a regular expression: `**` any folders, `*` any name part, `?` one character.
 * Matching is case-insensitive because the target platform is Windows.
 */
export function globToRegExp(glob: string): RegExp {
  let out = "";
  for (let i = 0; i < glob.length; i += 1) {
    const c = glob[i];
    if (c === "*" && glob[i + 1] === "*") {
      // "**/" matches zero or more whole folders; a bare "**" matches anything.
      if (glob[i + 2] === "/") {
        out += "(?:.*/)?";
        i += 2;
      } else {
        out += ".*";
        i += 1;
      }
    } else if (c === "*") {
      out += "[^/]*";
    } else if (c === "?") {
      out += "[^/]";
    } else {
      out += c.replace(/[.+^${}()|[\]\\]/g, "\\$&");
    }
  }
  return new RegExp(`^${out}$`, "i");
}

/** True when a relative path matches any of the patterns. */
export function matchesAny(rel: string, globs: readonly string[]): boolean {
  return globs.some((g) => globToRegExp(g).test(rel));
}

/**
 * Collects changed files and hands them on as one batch DEBOUNCE_MS after the last change. Each new
 * change restarts the wait, so a burst of saves yields one batch.
 */
export class Debouncer {
  private handle: unknown = null;
  private batch = new Set<string>();

  constructor(private readonly timers: Timers, private readonly onBatch: (files: string[]) => void,
              private readonly delayMs = DEBOUNCE_MS) {}

  /** One changed file. */
  add(file: string): void {
    this.batch.add(file);
    // Restarting the wait is what turns a burst into one batch.
    if (this.handle !== null) {
      this.timers.clearTimeout(this.handle);
    }
    // Trapped for timers that are not REAL_TIMERS (tests, hosts): flush must never escape a timer as an uncaught exception.
    this.handle = this.timers.setTimeout(() => { safe("check watch flush", () => this.flush(), { quiet: true, severity: "warning" }); }, this.delayMs);
  }

  /** Drop what is waiting (the project changed, or the watch was suspended). */
  clear(): void {
    if (this.handle !== null) {
      this.timers.clearTimeout(this.handle);
    }
    this.handle = null;
    this.batch = new Set();
  }

  private flush(): void {
    this.handle = null;
    const files = [...this.batch];
    this.batch = new Set();
    if (files.length) {
      // The batch handler (the scheduler) is trapped here as well, for timers that are not REAL_TIMERS (tests, hosts).
      safe("check watch batch", () => this.onBatch(files), { quiet: true, severity: "warning" });
    }
  }
}

/**
 * The project's file watch. `subscribe` connects to the editor's watcher; changes outside the project,
 * in ignored folders, or while suspended are dropped; the rest arrive debounced as relative paths.
 */
export class FileWatch {
  private readonly debouncer: Debouncer;
  private suspended = 0;
  private source: Disposable | null = null;

  constructor(timers: Timers, private readonly folder: () => string | null, onBatch: (rel: string[]) => void, delayMs = DEBOUNCE_MS) {
    this.debouncer = new Debouncer(timers, onBatch, delayMs);
  }

  /** Connect to a change source (called once by the extension). */
  attach(subscribe: (onChange: (file: string) => void) => Disposable): void {
    this.source?.dispose();
    this.source = subscribe((file) => this.changed(file));
  }

  /** One changed file, as an absolute path. */
  changed(file: string): void {
    // Writes made by a run are its own; the run starts one check when it ends (plan 4A.4).
    if (this.suspended > 0) {
      return;
    }
    const folder = this.folder();
    const rel = folder ? relativeTo(folder, file) : null;
    if (rel === null || isIgnored(rel)) {
      return;
    }
    this.debouncer.add(rel);
  }

  /**
   * Ignore changes until the returned handle is disposed. Several runs may hold it at once; the watch
   * resumes when the last one lets go. Disposing twice counts once.
   */
  suspend(): Disposable {
    this.suspended += 1;
    // Changes collected just before the run started would otherwise fire in the middle of it.
    this.debouncer.clear();
    let released = false;
    return {
      dispose: () => {
        if (!released) {
          released = true;
          this.suspended = Math.max(0, this.suspended - 1);
        }
      },
    };
  }

  /** True while at least one run holds the watch. */
  get isSuspended(): boolean {
    return this.suspended > 0;
  }

  /** Drop waiting changes (another folder is now the project). */
  reset(): void {
    this.debouncer.clear();
  }

  dispose(): void {
    this.debouncer.clear();
    this.source?.dispose();
    this.source = null;
  }
}
