/*
 * The project the extension works on (owner rule R37): always a folder open in this VS Code window,
 * never asked for and never switched by hand. With several folders open it is the folder of the
 * active editor, else the first folder that has translation files, else the first folder. With no
 * folder open, the screens say so. There is no "add project" step: the first check records it.
 *
 * Also the small pure file rules of the sidebar and its menus: the tool record the commit check reads
 * (<data>/tool.json) and which log is the newest.
 *
 * Pure functions with injected file reads, so the unit tests need no real hub folder.
 */
import * as path from "path";

import { TRANSLATION_FILES } from "./checks/kinds/project";
import { IGNORED_FOLDERS, matchesAny } from "./checks/watch";
import { OLD_PROJECT_FOLDER, PROJECT_SUBFOLDER, SHARED_FOLDER } from "./projectFolder";

/** The hub's registry file names, in the order hub/settings/paths.py REGISTRY_FILES reads them. */
export const REGISTRY_FILES = ["registry.yaml", "registry.json"];

/**
 * The project folder, or null when no folder is open. Never a question (owner bug: the extension
 * asked which project to use although the window already says so). Order: the folder of the active
 * editor, the first folder with translation files, the first folder.
 */
export function currentFolder(folders: readonly string[], active?: string, hasFiles?: (folder: string) => boolean): string | null {
  // A remembered editor folder counts only while it is still open in this window.
  const open = active ? folders.find((f) => samePath(f, active)) : undefined;
  if (open) {
    return open;
  }
  // With one folder there is nothing to choose, so no disk is read.
  const translated = folders.length > 1 && hasFiles ? folders.find((f) => hasFiles(f)) : undefined;
  return translated || folders[0] || null;
}

/** One directory entry, as the translation-file search needs it. */
export interface DirEntry {
  name: string;
  dir: boolean;
}

/** How deep and how wide the translation-file search goes: it runs while the window waits. */
const SEARCH_DEPTH = 4;
const SEARCH_BUDGET = 3000;

/**
 * True when a folder holds translation files (the same patterns that rerun the project check). The
 * tool's own settings folder counts. The search is shallow and bounded, and skips the folders the
 * checks never read, so a huge folder cannot freeze the window.
 */
export function hasTranslationFiles(folder: string, list: (dir: string) => DirEntry[] | null): boolean {
  let budget = SEARCH_BUDGET;
  // Breadth first: translation files sit near the top of a project.
  const queue: { dir: string; rel: string; depth: number }[] = [{ dir: folder, rel: "", depth: 0 }];
  while (queue.length && budget > 0) {
    const at = queue.shift()!;
    for (const entry of list(at.dir) || []) {
      budget -= 1;
      const rel = at.rel ? `${at.rel}/${entry.name}` : entry.name;
      if (!entry.dir) {
        if (matchesAny(rel, TRANSLATION_FILES)) {
          return true;
        }
        continue;
      }
      // The tool's folder marks a project it already knows: in its place inside the shared folder (which is
      // hidden, so it is looked into here), or in the old place the tool has not moved yet.
      if (entry.name === OLD_PROJECT_FOLDER || (entry.name === SHARED_FOLDER
        && (list(path.join(at.dir, entry.name)) || []).some((e) => e.dir && e.name === PROJECT_SUBFOLDER))) {
        return true;
      }
      // Hidden and generated folders hold no translation files of the project.
      if (at.depth < SEARCH_DEPTH && !entry.name.startsWith(".") && !IGNORED_FOLDERS.includes(entry.name.toLowerCase())) {
        queue.push({ dir: path.join(at.dir, entry.name), rel, depth: at.depth + 1 });
      }
    }
  }
  return false;
}

/** Same folder, ignoring case and separators on Windows (the hub compares resolved paths the same way). */
export function samePath(a: string, b: string): boolean {
  const norm = (p: string) => path.resolve(p).replace(/[\\/]+$/, "").toLowerCase();
  return norm(a) === norm(b);
}

/**
 * The registered name of a folder, read from the hub registry (registry.v1: {"projects": {name:
 * {"path": ...}}}). Null when the folder is not registered or there is no registry. A damaged file
 * reads as not registered here; the check then reports the damage through the CLI.
 */
export function registeredName(dataRoot: string, folder: string, read: (file: string) => string | null): string | null {
  for (const name of REGISTRY_FILES) {
    const body = read(path.join(dataRoot, name));
    // The first file that exists wins, as registry_file() does; a second file is never merged.
    if (body === null) {
      continue;
    }
    try {
      const doc = JSON.parse(body) as { projects?: Record<string, { path?: unknown }> };
      const hit = Object.entries(doc.projects || {}).find(([, p]) => typeof p?.path === "string" && samePath(p.path, folder));
      return hit ? hit[0] : null;
    } catch {
      return null;
    }
  }
  return null;
}

/** The tool record's file name in the data folder (hub/guard/tool_file.py FILE_NAME). */
export const TOOL_RECORD = "tool.json";

/**
 * The text of <data>/tool.json (tool.v1): where the tool's entry script and its Python are. The
 * installed commit check reads it, so it is rewritten on every start; an updated or moved tool would
 * otherwise break the hook. One value per line with forward slashes, because the hook reads it with
 * sed and tests that both paths are files (so `python` is the interpreter itself, not "py -3").
 */
export function toolRecord(toolFolder: string, python: string): string {
  const forward = (p: string) => p.replace(/\\/g, "/");
  const record = { schema: "tool.v1", tool: forward(path.join(toolFolder, "scripts", "translate.py")), python: forward(python) };
  return JSON.stringify(record, null, 2) + "\n";
}

/** A log of one run (date, time, a number for a second run in that second), or the daily engines log. */
const LOG_NAME = /^(\d{8}(?:_\d{6}(?:_\d+)?)?)_saropa_translate\.log$/;

/** A date folder inside reports/ (logs get sorted into reports/YYYYMMDD/). */
const DATE_FOLDER = /^\d{8}$/;

/**
 * Every file of a reports folder and of its date folders. `list` names a folder's entries; a folder that cannot be
 * read has none. Fix: only the top folder was read, so every log filed under reports/YYYYMMDD/ was never found.
 */
export function logFiles(folder: string, list: (dir: string) => string[]): string[] {
  const read = (dir: string): string[] => {
    try {
      return list(dir);
    } catch {
      // No such folder yet: no logs from there.
      return [];
    }
  };
  return read(folder).flatMap((name) => (DATE_FOLDER.test(name)
    ? read(path.join(folder, name)).map((inner) => path.join(folder, name, inner)) : [path.join(folder, name)]));
}

/**
 * True for the log of a repair run, from its first lines: the second line is the command (runService writes label,
 * command, times). Repair and Fix Plural Texts are the two repair commands.
 */
export function isRepairLog(head: string): boolean {
  return /^translate (repair|plural_forms) /.test(head.split(/\r?\n/)[1] || "");
}

/** The log files among some paths, newest first by the date and time in the name. */
export function logsNewestFirst(files: readonly string[]): string[] {
  const stamped = files.map((file) => ({ file, stamp: LOG_NAME.exec(path.basename(file))?.[1] }))
    .filter((x): x is { file: string; stamp: string } => !!x.stamp);
  // Numeric order, so the tenth run of a second comes after the second one.
  stamped.sort((a, b) => b.stamp.localeCompare(a.stamp, "en", { numeric: true }));
  return stamped.map((x) => x.file);
}

/** The newest of some log files (full paths), by the date and time in the name; null when none is a log. */
export function newestLog(files: readonly string[]): string | null {
  return logsNewestFirst(files)[0] || null;
}
