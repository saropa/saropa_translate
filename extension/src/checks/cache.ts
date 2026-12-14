/*
 * The check result cache (plan 4A.3): every result is kept in the tool's data folder, so a screen
 * opens on the last result at once ("Checked 2 hours ago") while the recheck runs.
 *
 *     <data>/ui-cache/<project-hash>/<kind>.json
 *     <data>/ui-cache/machine/<kind>.json          results that hold for the whole PC, read by every window
 *
 * Why a hash and not the folder name: two projects can share a name, and a path is not a safe folder
 * name. The cache lives in the data folder, never in the project (plan 4A.6: checks write nothing
 * into the project).
 *
 * File access is injected, so the tests use a memory store.
 */
import * as crypto from "crypto";
import * as path from "path";

import { CHECK_KINDS, CheckKind, CheckResult } from "./types";

/** The cache folder under the data folder. */
export const CACHE_FOLDER = "ui-cache";
/** The folder used when no project is open (the prerequisite check still caches). */
export const NO_PROJECT = "no-project";
/** The folder of results every window on this PC can use; not a hex hash, so no project can collide with it. */
export const MACHINE = "machine";

/** The file operations the cache needs. */
export interface CacheFs {
  read(file: string): string | null;
  write(file: string, body: string): void;
  /** Create a file only when it does not exist (the lock); false when it already does. Absent: no locking. */
  create?(file: string, body: string): boolean;
  /** Delete a file; a missing one is not an error. */
  remove?(file: string): void;
  /**
   * Rename a file; false when *from* is gone (another window got it first). Atomic, so of several windows renaming the
   * same stale lock exactly one succeeds. Absent: a stale lock is removed instead (not race-safe).
   */
  rename?(from: string, to: string): boolean;
  /** Replace a file's whole text in one step (write beside, rename over), so a reader never sees half of it. Absent: write. */
  replace?(file: string, body: string): void;
}

/**
 * The owner refreshes its lock's time this often while its check runs (cache.touch, driven by the scheduler), so a long
 * machine-wide check keeps its lock however long it takes.
 */
export const LOCK_HEARTBEAT_MS = 15 * 1000;
/**
 * A lock whose time was not refreshed for this long is abandoned whatever its pid says (a window that hung, or a pid
 * reused by another program). Six missed heartbeats: a busy window is not mistaken for a dead one. This replaces the
 * old fixed 10-minute age, which let a second window start a long check while the first was still healthy.
 */
export const LOCK_MISSED_BEAT_MS = 6 * LOCK_HEARTBEAT_MS;

/** What the lock check needs from the outside, so tests need no real processes or clock. */
export interface LockEnv {
  /** True while a process with this id runs. */
  alive(pid: number): boolean;
  /** The clock in milliseconds. */
  now(): number;
  /** This window's process id. */
  pid: number;
}

/** The real environment: signal 0 only tests that the process exists. */
export const REAL_LOCK_ENV: LockEnv = {
  alive: (pid) => {
    try {
      process.kill(pid, 0);
      return true;
    } catch (err) {
      // EPERM means it exists but belongs to someone else, which is still alive.
      return (err as NodeJS.ErrnoException)?.code === "EPERM";
    }
  },
  now: () => Date.now(),
  pid: process.pid,
};

/** The in-flight lock file of one machine-wide kind, next to its shared result. */
export function lockFile(data: string, kind: CheckKind): string {
  return path.join(data, CACHE_FOLDER, MACHINE, `${kind}.lock`);
}

/**
 * A stable short id for a project folder. Case and trailing separators are ignored on Windows,
 * as project.samePath does, so the same folder opened two ways shares one cache.
 */
export function projectHash(folder: string | null): string {
  if (!folder) {
    return NO_PROJECT;
  }
  const norm = path.resolve(folder).replace(/[\\/]+$/, "");
  const key = process.platform === "win32" ? norm.toLowerCase() : norm;
  return crypto.createHash("sha256").update(key).digest("hex").slice(0, 16);
}

/** The cache file of one kind for one project. */
export function cacheFile(data: string, folder: string | null, kind: CheckKind): string {
  return path.join(data, CACHE_FOLDER, projectHash(folder), `${kind}.json`);
}

/** The cache file of one kind's result shared between windows. */
export function sharedFile(data: string, kind: CheckKind): string {
  return path.join(data, CACHE_FOLDER, MACHINE, `${kind}.json`);
}

/** True when a parsed value has the CheckResult shape (a hand-edited or older file is ignored). */
function isResult(value: unknown, kind: CheckKind): value is CheckResult {
  if (!value || typeof value !== "object") {
    return false;
  }
  const r = value as Record<string, unknown>;
  return r.kind === kind && typeof r.at === "string" && typeof r.ok === "boolean" && "data" in r;
}

/**
 * Reads and writes results for the project that is open now.
 *
 * Fix (owner report, contacts): a result is stamped with the build that made it (`build`, the extension's version and
 * the time its code was built), and a result of another build is not read. The 0.5.0 build counted contacts without
 * --summary, hit the output cap, and kept "The texts to translate could not be counted" in this cache; the 0.6.0 build
 * that fixed the count read that old failure back on every start and showed it until a project file changed. A new
 * build checks afresh instead of showing what an older one could not do.
 */
export class CheckCache {
  constructor(private readonly fsx: CacheFs, private readonly data: () => string, private readonly folder: () => string | null,
              private readonly build: string | null = null,
              private readonly env: LockEnv = REAL_LOCK_ENV) {}

  /**
   * Take the in-flight lock of a machine-wide kind. "got": this window runs the check and must unlock after.
   * "held": another live window runs it now; wait for its shared result instead of running a second copy.
   * Why: windows opened together each started the same PC-wide check, tripling the work and the process load.
   * A lock whose process is gone, or whose heartbeat stopped (LOCK_MISSED_BEAT_MS), is replaced so a crash never blocks
   * the check for good. Without file support (or when the file cannot be made) the answer is "got": a
   * broken lock must never stop a check from running.
   */
  tryLock(kind: CheckKind): "got" | "held" {
    const create = this.fsx.create;
    if (!create) {
      return "got";
    }
    const file = lockFile(this.data(), kind);
    const body = JSON.stringify({ pid: this.env.pid, at: this.env.now() });
    try {
      // Three tries: a later one follows the takeover of a stale lock (by this window or by a window that won the race).
      for (let attempt = 0; attempt < 3; attempt++) {
        if (create(file, body)) {
          return "got";
        }
        if (!this.lockStale(file)) {
          return "held";
        }
        // Bug fix: two windows that both saw the same stale lock both removed it, and the second removal could delete the
        // first one's NEW lock, so both then created one and both ran the check. The stale file is now moved aside by
        // rename, which only one window can win; the loser goes round again and finds the winner's fresh lock ("held").
        this.takeOverStale(file);
      }
    } catch {
      return "got";
    }
    return "held";
  }

  /**
   * Move a stale lock out of the way. With rename support the winner is single; the moved file is read once more: if it
   * turns out fresh (its owner replaced it between this window's read and the rename), that live lock is put back.
   */
  private takeOverStale(file: string): void {
    const rename = this.fsx.rename;
    if (!rename) {
      // No atomic move on this host: the old removal (best effort).
      this.fsx.remove?.(file);
      return;
    }
    const aside = `${file}.${this.env.pid}.${this.env.now()}.stale`;
    if (!rename(file, aside)) {
      // Another window moved it first; it will create the new lock.
      return;
    }
    const moved = this.fsx.read(aside);
    this.fsx.remove?.(aside);
    // A live owner's lock was caught by mistake: restore it (exclusive, so a newer lock is never overwritten).
    if (moved !== null && !this.lockStaleBody(moved)) {
      this.fsx.create?.(file, moved);
    }
  }

  /** Refresh the time of the lock this window holds (the heartbeat); a lock that is not this window's is left alone. */
  touch(kind: CheckKind): void {
    const file = lockFile(this.data(), kind);
    try {
      const held = this.readLock(file);
      if (held && held.pid === this.env.pid) {
        // Atomic when the host can: another window reading mid-write must not see an empty lock and call it stale.
        const body = JSON.stringify({ pid: this.env.pid, at: this.env.now() });
        (this.fsx.replace ?? this.fsx.write).call(this.fsx, file, body);
      }
    } catch {
      // A missed beat only shortens the time before another window may take over; the next beat tries again.
    }
  }

  /** Release a lock this window took. Only its own lock is removed, never another window's. */
  unlock(kind: CheckKind): void {
    const file = lockFile(this.data(), kind);
    try {
      const held = this.readLock(file);
      if (held && held.pid === this.env.pid) {
        this.fsx.remove?.(file);
      }
    } catch {
      // A lock that cannot be removed ages out by LOCK_MAX_AGE_MS.
    }
  }

  /** The lock's owner and time, or null when missing or unreadable. */
  private readLock(file: string): { pid: number; at: number } | null {
    return this.parseLock(this.fsx.read(file));
  }

  /** The owner and time in a lock's text, or null when missing or unreadable. */
  private parseLock(body: string | null): { pid: number; at: number } | null {
    if (body === null) {
      return null;
    }
    try {
      const parsed = JSON.parse(body) as { pid?: unknown; at?: unknown };
      return typeof parsed.pid === "number" && typeof parsed.at === "number" ? { pid: parsed.pid, at: parsed.at } : null;
    } catch {
      return null;
    }
  }

  /** True when the lock's owner is gone, it is too old, or it cannot be read (a half-written file is junk). */
  private lockStale(file: string): boolean {
    return this.lockStaleBody(this.fsx.read(file));
  }

  /** lockStale for a lock's text already read. */
  private lockStaleBody(body: string | null): boolean {
    const held = this.parseLock(body);
    if (!held) {
      return true;
    }
    return this.env.now() - held.at > LOCK_MISSED_BEAT_MS || !this.env.alive(held.pid);
  }

  /** The cached result of one kind, or null when there is none or it is unreadable. */
  read(kind: CheckKind): CheckResult | null {
    return this.readFile(kind, () => cacheFile(this.data(), this.folder(), kind));
  }

  /** The result any window on this PC shared last, or null when there is none or it is unreadable. */
  readShared(kind: CheckKind): CheckResult | null {
    return this.readFile(kind, () => sharedFile(this.data(), kind));
  }

  /** One result file, with the same checks for a project's own and a shared one. */
  private readFile(kind: CheckKind, file: () => string): CheckResult | null {
    // Only known kinds name a file, so nothing outside the cache folder is ever read.
    if (!(CHECK_KINDS as readonly string[]).includes(kind)) {
      return null;
    }
    const body = this.fsx.read(file());
    if (body === null) {
      return null;
    }
    try {
      const parsed = JSON.parse(body);
      // A result of another build (or one from before builds were stamped) is not read when this cache knows its build.
      if (this.build !== null && (parsed as { build?: unknown })?.build !== this.build) {
        return null;
      }
      return isResult(parsed, kind) ? parsed : null;
    } catch {
      // A damaged cache file is treated as no cache; the next check overwrites it.
      return null;
    }
  }

  /** Keep one result. A failure to write is not fatal: the screen still has the result in memory. */
  write(result: CheckResult): boolean {
    return this.writeFile(result, () => cacheFile(this.data(), this.folder(), result.kind));
  }

  /** Leave one result where every window on this PC looks for it. */
  writeShared(result: CheckResult): boolean {
    return this.writeFile(result, () => sharedFile(this.data(), result.kind));
  }

  /** One result file written; false when it could not be. */
  private writeFile(result: CheckResult, file: () => string): boolean {
    try {
      // The build stamp travels in the file only; the result handed back by read() keeps its own fields.
      this.fsx.write(file(),
        JSON.stringify(this.build !== null ? { ...result, build: this.build } : result));
      return true;
    } catch {
      return false;
    }
  }
}
