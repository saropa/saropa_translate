/*
 * Is this window running an older Saropa Translate than the one installed (UI plan R-P16)?
 *
 * Why: after an update, a window that is not reloaded keeps running the old code, and its repair rules
 * can write texts the new version knows are wrong (plans/history/2026.12/2026.12.13/infra_problems_tab_no_ai_export_and_unclear_fix.md).
 *
 * The installed versions are read from the extensions folder this copy runs from. <data>/tool.json cannot
 * answer this: it holds no version and every window rewrites it, the old one included.
 *
 * A newer folder counts only when a window reload would really pick it up, because a warning whose fix
 * cannot clear it is not allowed (style guide 7.11).
 *
 * Limit that code cannot fix: the check lives in the running window's own code, so a window that runs a
 * version without it (0.4.3 or older) never warns. Such windows need one manual reload (Developer: Reload
 * Window) after the update; from then on each later update is announced with its Reload Window button.
 *
 * No vscode import: the file system is injected, so the tests need no real extensions folder.
 */
import * as path from "path";
import { Translate } from "./types";

/** The command that clears the state: VS Code restarts the window and loads the installed version. */
export const RELOAD_COMMAND = "workbench.action.reloadWindow";

/** An installed copy's folder name: publisher.name-version, with an optional platform suffix. */
export const INSTALL_FOLDER = /^saropa\.saropa-translate-(\d+\.\d+\.\d+)(?:-[a-z0-9-]+)?$/i;
/** VS Code's list, beside the extension folders, of folders it will delete and no longer loads. */
const OBSOLETE_FILE = ".obsolete";

/** The version this window runs and the newer one a reload would load. */
export interface OutdatedWindow {
  running: string;
  installed: string;
}

/**
 * The one sentence for an out-of-date window. The screen header, a refused repair and the Problems critical block
 * say the same words, so they live here once (single source).
 */
export function outdatedSentence(t: Translate, old: OutdatedWindow): string {
  return t("This window runs Saropa Translate {old}; {new} is installed.", { old: old.running, new: old.installed });
}

/** What the check reads. */
export interface InstallFiles {
  /** Names in a folder; may throw for a folder that cannot be read. */
  list(folder: string): string[];
  /** A file's text, or null when it cannot be read. */
  read(file: string): string | null;
  /** When a file or folder was created (ms since 1970), or null when it does not exist. */
  createdAt(file: string): number | null;
}

/** Compare two x.y.z versions by number, so 0.4.10 is newer than 0.4.9. Positive when a is newer. */
export function compareVersions(a: string, b: string): number {
  const left = a.split(".").map(Number);
  const right = b.split(".").map(Number);
  for (let i = 0; i < 3; i += 1) {
    const diff = (left[i] || 0) - (right[i] || 0);
    // The first part that differs decides.
    if (diff) {
      return diff;
    }
  }
  return 0;
}

/** The folder names VS Code marked as removed; empty when there is no list or it is half written. */
function obsolete(root: string, files: InstallFiles): Set<string> {
  const body = files.read(path.join(root, OBSOLETE_FILE));
  if (!body) {
    return new Set();
  }
  try {
    const doc = JSON.parse(body) as Record<string, unknown>;
    return new Set(Object.keys(doc).filter((k) => doc[k]).map((k) => k.toLowerCase()));
  } catch {
    // Read while VS Code was writing it: the next check reads it whole.
    return new Set();
  }
}

/**
 * The newer installed version, or null when this window is current.
 *
 * `startedAt` is when this window's extension host started (ms). Only a version installed after that
 * counts: one that was already there and still was not loaded (another profile, a pinned version, a
 * leftover folder) would not be loaded by a reload either.
 */
export function outdatedWindow(extensionPath: string, running: string, startedAt: number,
                               files: InstallFiles): OutdatedWindow | null {
  // A run from source (the F5 development host) is not an installed copy; reloading it changes nothing.
  if (!INSTALL_FOLDER.test(path.basename(extensionPath))) {
    return null;
  }
  const root = path.dirname(extensionPath);
  let names: string[];
  try {
    names = files.list(root);
  } catch {
    // Without the list nothing newer is known, and an unknown state raises no warning.
    return null;
  }
  const removed = obsolete(root, files);
  let newest: string | null = null;
  for (const name of names) {
    const version = INSTALL_FOLDER.exec(name)?.[1];
    // Other extensions, this version and older ones, and removed folders are not what a reload loads.
    if (!version || compareVersions(version, newest || running) <= 0 || removed.has(name.toLowerCase())) {
      continue;
    }
    const folder = path.join(root, name);
    const created = files.createdAt(folder);
    // Installed before this window started, or still without its manifest (a half-finished install).
    if (created === null || created <= startedAt || files.createdAt(path.join(folder, "package.json")) === null) {
      continue;
    }
    newest = version;
  }
  return newest ? { running, installed: newest } : null;
}

/** True for a run that writes repairs (`repair <project> --apply`): the writes an old window must not make. */
export function isRepairWrite(script: string, args: readonly string[]): boolean {
  return script === "translate" && args[0] === "repair" && args.includes("--apply");
}
