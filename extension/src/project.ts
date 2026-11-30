/*
 * The project the sidebar works on (owner rule R37): always the folder open in this VS Code window.
 * With several folders open, the person chooses one (remembered per workspace); with none, the pages
 * say so. There is no separate "add project" step: the first audit shows what it will change, then
 * adds the project to the hub's list (projects add) and audits it.
 *
 * Pure functions with injected file reads, so the unit tests need no real hub folder.
 */
import * as path from "path";

import { Translate } from "./types";

/** The hub's registry file names, in the order hub/settings/paths.py REGISTRY_FILES reads them. */
export const REGISTRY_FILES = ["registry.yaml", "registry.json"];
/** The folder that marks a project the hub already knows how to read. */
export const CONFIG_DIR = ".saropa-translate";

/** Which folder of this window is the project. */
export type Choice =
  | { kind: "none" }
  | { kind: "choose"; folders: string[] }
  | { kind: "folder"; folder: string };

/** The project folder: the only one open, the remembered pick among several, else a choice to make. */
export function chooseFolder(folders: readonly string[], remembered: string | undefined): Choice {
  if (!folders.length) {
    return { kind: "none" };
  }
  if (folders.length === 1) {
    return { kind: "folder", folder: folders[0] };
  }
  // A remembered pick counts only while that folder is still open in this window.
  if (remembered && folders.some((f) => samePath(f, remembered))) {
    return { kind: "folder", folder: remembered };
  }
  return { kind: "choose", folders: [...folders] };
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

/** The registry file projects add writes: the first that exists, else the first name (register.add). */
export function registryTarget(dataRoot: string, exists: (file: string) => boolean): string {
  const found = REGISTRY_FILES.map((name) => path.join(dataRoot, name)).find(exists);
  return found || path.join(dataRoot, REGISTRY_FILES[0]);
}

/** The plain list of file changes the first audit makes, shown before anything is written. */
export function firstAuditPlan(folder: string, registryFile: string, hasConfig: boolean, t: Translate): string[] {
  const lines = [t("Add {folder} to the hub's project list in {file}.", { folder, file: registryFile })];
  // projects add writes a first config only when the project has none.
  if (!hasConfig) {
    lines.push(t("Create {file} with the translation files found in the project.",
      { file: path.join(folder, CONFIG_DIR, "config.yaml") }));
  }
  lines.push(t("Write the audit result to the hub's audits folder. No translation file is changed."));
  return lines;
}
