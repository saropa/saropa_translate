/*
 * File helpers of the check result cache: a write that survives a short shortage of file handles, the plain-words
 * reason a write failed, and the one-time move of the cache folder to its new place.
 *
 * Pure of VS Code: file access and the clock are injected, so the tests need no real disk fault.
 */
import * as path from "path";

/** The file operations the retrying write needs. */
export interface WriteOps {
  /** Create the folder of the file, then write the whole text; throws the system error on failure. */
  write(file: string, body: string): void;
  /** Wait this many milliseconds (a blocking wait: the cache write is synchronous). */
  sleep(ms: number): void;
}

/** The waits between tries of a write that failed for lack of file handles (four retries, about 0.75 s in all). */
export const EMFILE_BACKOFF_MS: readonly number[] = [50, 100, 200, 400];

/** True for "too many open files" (this process or the whole system): a shortage that passes, unlike a rights error. */
export function isHandleShortage(err: unknown): boolean {
  const code = (err as NodeJS.ErrnoException | null)?.code;
  return code === "EMFILE" || code === "ENFILE";
}

/**
 * Write one cache file, retrying with a growing wait while the failure is a shortage of file handles.
 *
 * Why: the extension host also runs the checks' child processes and file watchers, and a burst of them can use every
 * handle the process may hold for a moment. A write that fails then would lose the result only because of timing, so
 * it waits for the handles to come back. Writes are synchronous, so two writes of one file can never overlap and no
 * handle is left open (writeFileSync closes its own). Any other error, and a shortage that outlasts the waits, is
 * thrown to the caller, which reports it.
 */
export function writeWithRetry(file: string, body: string, ops: WriteOps, backoff: readonly number[] = EMFILE_BACKOFF_MS): void {
  for (let attempt = 0; ; attempt++) {
    try {
      ops.write(file, body);
      return;
    } catch (err) {
      // Only a handle shortage is worth waiting for; everything else (rights, full disk) will fail again the same way.
      if (!isHandleShortage(err) || attempt >= backoff.length) {
        throw err;
      }
      ops.sleep(backoff[attempt]);
    }
  }
}

/** What a failed write says, split as the error report wants it (what failed, what to do). */
export interface WriteFailureText {
  what: string;
  todo: string;
}

/**
 * The plain words for a failed cache write. Why by cause: the old text blamed disk space and folder rights for every
 * failure, which sent a person looking at their disk when the real cause was too many open files.
 */
export function describeWriteFailure(err: unknown, t: (text: string) => string): WriteFailureText {
  const code = (err as NodeJS.ErrnoException | null)?.code;
  // Handle shortage: not a disk or rights problem, and it passes once other work lets go of its files.
  if (isHandleShortage(err)) {
    return {
      what: t("A check result could not be saved because too many files were open at once."),
      todo: t("The check runs again next time. Wait a moment, close editor windows or programs that hold many files open, then check again."),
    };
  }
  // A full disk is the one cause that the old text was right about.
  if (code === "ENOSPC") {
    return {
      what: t("A check result could not be saved because the disk is full."),
      todo: t("The check runs again next time. Free disk space, then check again."),
    };
  }
  // Rights and read-only folders: the folder, not the space, is the problem.
  if (code === "EACCES" || code === "EPERM" || code === "EROFS") {
    return {
      what: t("A check result could not be saved because the folder cannot be written to."),
      todo: t("The check runs again next time. Fix the folder rights, then check again."),
    };
  }
  // Unknown cause: say so plainly and offer no guess.
  return {
    what: t("A check result could not be saved."),
    todo: t("The check runs again next time. Open [the log](log:last) for the reason, then check again."),
  };
}

/** The file operations the one-time move needs. */
export interface MoveOps {
  exists(folder: string): boolean;
  /** Move a folder; may throw when the target is on another drive. */
  rename(from: string, to: string): void;
  /** Copy a folder with everything in it. */
  copy(from: string, to: string): void;
  /** Delete a folder with everything in it. */
  remove(folder: string): void;
  /** Create a folder and its parents. */
  mkdir(folder: string): void;
}

/**
 * Move the cache folder from its old place to the new one, once: only when the old one exists and the new one does not.
 *
 * Why: the cache used to live in the per-user application data folder on the system drive, which this tool must not
 * write to. A move keeps the results people already have; where a rename cannot cross drives the folder is copied and
 * the old one deleted, so no empty or leftover folder remains on the old drive. Returns true when something moved.
 */
export function migrateCacheFolder(from: string, to: string, ops: MoveOps): boolean {
  // Same place, nothing old, or a new folder already in use (never merge over it): nothing to do.
  if (path.resolve(from).toLowerCase() === path.resolve(to).toLowerCase() || !ops.exists(from) || ops.exists(to)) {
    return false;
  }
  ops.mkdir(path.dirname(to));
  try {
    ops.rename(from, to);
  } catch {
    // Another drive (EXDEV) or a locked folder: copy, then delete the old one only after the copy finished.
    try {
      ops.copy(from, to);
    } catch (err) {
      // Fix: a copy that stopped half way (disk full, drive removed, locked file) left a half-built `to`. Because `to`
      // now exists, the guard above would refuse every later start and the old cache would never move. `to` did not
      // exist when this call began, so everything in it was created by this copy and is safe to delete. The source is
      // never touched here. A failed cleanup is ignored: the original error is the one worth reporting.
      try {
        ops.remove(to);
      } catch {
        // Nothing more can be done; the person is told to delete the folders by hand.
      }
      throw err;
    }
    // Only a finished copy reaches here; if this delete fails, the complete copy stays (it is whole, not half-built)
    // and the error is reported with the old folder's path.
    ops.remove(from);
  }
  return true;
}
