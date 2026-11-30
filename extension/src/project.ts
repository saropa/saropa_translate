/*
 * The project the sidebar works on (owner rule R37): always the folder open in this VS Code window,
 * and never asked for. With several folders open it is the one holding the active editor, else the
 * first; an optional switch in the Setup overflow menu overrides that. With no folder open, the
 * pages say so. There is no separate "add project" step: the first audit
 * adds the project to the hub's list (projects add) and audits it.
 *
 * Pure functions with injected file reads, so the unit tests need no real hub folder.
 */
import * as path from "path";

/** The hub's registry file names, in the order hub/settings/paths.py REGISTRY_FILES reads them. */
export const REGISTRY_FILES = ["registry.yaml", "registry.json"];
/** The folder that marks a project the hub already knows how to read. */
export const CONFIG_DIR = ".saropa-translate";

/**
 * The project folder, or null when no folder is open. Never a question (owner bug: the extension
 * asked which project to use although the window already says so). Order: the folder set with the
 * quiet switch, the folder of the active editor, the first folder.
 */
export function currentFolder(folders: readonly string[], active?: string, switched?: string): string | null {
  // A remembered folder counts only while it is still open in this window.
  const open = (want?: string) => (want ? folders.find((f) => samePath(f, want)) : undefined);
  return open(switched) || open(active) || folders[0] || null;
}

/** Same folder, ignoring case and separators on Windows (the hub compares resolved paths the same way). */
export function samePath(a: string, b: string): boolean {
  const norm = (p: string) => path.resolve(p).replace(/[\\/]+$/, "").toLowerCase();
  return norm(a) === norm(b);
}

/**
 * The registered name of a folder, read from the hub registry (registry.v1: {"projects": {name:
 * {"path": ...}}}). Null when the folder is not registered or there is no registry. A damaged file
 * reads as not registered here; the audit then reports the damage through the CLI.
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
