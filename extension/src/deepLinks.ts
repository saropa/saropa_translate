/*
 * The public deep-link commands (WS26 design 3): how other Saropa extensions, the Suite daily
 * report and envelope fixes jump into Saropa Translate. Their ids are a protocol and are never
 * renamed:
 *
 *   saropaTranslate.openDashboard                          (no arguments; opens Audit > Overview)
 *   saropaTranslate.openFinding  {project, key, locale?, problemId?}
 *   saropaTranslate.openProject  {folder}
 *   saropaTranslate.openPage     {page, project?, locale?}  (or a page id, as the sidebar passes it)
 *   saropaTranslate.prepareRun   {folder, locales?}         (opens the run preview; never starts it)
 *
 * Arguments come from another extension, so every field is checked here: only short plain strings
 * pass, and a project is matched against the folders open in this window. Nothing here runs a
 * command; extension.ts acts on the parsed result. No vscode import.
 */
import * as path from "path";

import { samePath } from "./project";
import { TAB_IDS, TabId } from "./screens/protocol";

/** The public deep-link command ids. */
export const DEEP_LINKS = {
  openDashboard: "saropaTranslate.openDashboard",
  openFinding: "saropaTranslate.openFinding",
  openProject: "saropaTranslate.openProject",
  openPage: "saropaTranslate.openPage",
  prepareRun: "saropaTranslate.prepareRun",
} as const;

/** Longest accepted string field (a key, a folder path). */
const MAX_FIELD = 1000;
/** Most languages a prepareRun link may name. */
const MAX_LOCALES = 100;
/** A language tag as the tool writes them (de, pt-BR, zh_Hant). */
const LOCALE = /^[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8}){0,3}$/;

/** A non-empty string field of at most MAX_FIELD characters, else undefined. */
function field(args: unknown, name: string): string | undefined {
  const value = args && typeof args === "object" && !Array.isArray(args) ? (args as Record<string, unknown>)[name] : undefined;
  return typeof value === "string" && value.trim() && value.length <= MAX_FIELD ? value.trim() : undefined;
}

/** A language tag field, else undefined. */
function locale(args: unknown, name = "locale"): string | undefined {
  const value = field(args, name);
  return value && LOCALE.test(value) ? value : undefined;
}

/** openFinding: the project (name or folder), the key, and optionally the language and the problem id. */
export interface FindingLink {
  project: string;
  key: string;
  locale?: string;
  problemId?: string;
}

export function parseFinding(args: unknown): FindingLink | null {
  const project = field(args, "project");
  const key = field(args, "key");
  if (!project || !key) {
    return null;
  }
  const problemId = field(args, "problemId");
  return { project, key, locale: locale(args), problemId: problemId && /^p-[0-9a-f]{16}$/.test(problemId) ? problemId : undefined };
}

/** openProject: one folder. */
export function parseProject(args: unknown): { folder: string } | null {
  const folder = field(args, "folder") ?? (typeof args === "string" ? field({ folder: args }, "folder") : undefined);
  return folder ? { folder } : null;
}

/** openPage: a tab id, optionally for one project and language. */
export interface PageLink {
  page: string;
  project?: string;
  locale?: string;
  section?: string;
}

/** The object form of openPage; a plain string is the sidebar's own call and is handled as before. */
export function parsePage(args: unknown): PageLink | null {
  const page = field(args, "page");
  // The section is left out unless named, so a link without one reads as it always did.
  const section = field(args, "section");
  return page ? { page, project: field(args, "project"), locale: locale(args), ...(section ? { section } : {}) } : null;
}

/** True for a tab of the three screens. */
export function isTab(page: string): page is TabId {
  return (TAB_IDS as readonly string[]).includes(page);
}

/** prepareRun: the project folder and the languages to preselect. */
export interface RunLink {
  folder: string;
  locales: string[];
}

export function parseRun(args: unknown): RunLink | null {
  const folder = field(args, "folder");
  if (!folder) {
    return null;
  }
  const raw = args && typeof args === "object" ? (args as { locales?: unknown }).locales : undefined;
  // Only well-formed tags pass; a bad one is dropped, not fatal.
  const locales = Array.isArray(raw) ? raw.filter((l): l is string => typeof l === "string" && LOCALE.test(l)).slice(0, MAX_LOCALES) : [];
  return { folder, locales };
}

/**
 * The open folder a link names: by path, or by name (the folder's own name or the name the tool's
 * registry gives it). The envelope names projects, never paths, so both are needed. Null when no
 * folder open in this window matches.
 */
export function resolveProject(project: string, open: readonly string[], registered: (folder: string) => string | null): string | null {
  const byPath = open.find((f) => path.isAbsolute(project) && samePath(f, project));
  if (byPath) {
    return byPath;
  }
  const lower = project.toLowerCase();
  return open.find((f) => path.basename(f).toLowerCase() === lower)
    ?? open.find((f) => (registered(f) || "").toLowerCase() === lower)
    ?? null;
}

/**
 * The tab a browser-page link names: "vscode://saropa.saropa-translate/open?tab=problems" (the dashboard's
 * "[words](tab:problems)" links, which a browser page cannot run as a command). Only the path "/open" and a plain tab
 * id are read, never an argument or a path, so a link from anywhere can do no more than show a screen. Null otherwise.
 */
export function parseUriTab(path: string, query: string): string | null {
  // Only the one address is served.
  if (path !== "/open") {
    return null;
  }
  const tab = new URLSearchParams(query).get("tab");
  // A tab id is letters only; the caller checks it against the real tab list.
  return tab && /^[A-Za-z]+$/.test(tab) ? tab : null;
}
