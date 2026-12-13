/*
 * Agent access in VS Code (WS25 task 5, ruling D36): the extension hands the hub's MCP server
 * (`translate.py mcp`) to VS Code, so any agent in VS Code (Copilot agent mode, Claude) gets the
 * hub's tools with no setup; two editor tools open a catalog at a key and open a page; and the
 * agent proposals (level "ask") are reviewed with Approve and Reject.
 *
 * What an agent may do is the hub's own `agents.access` setting (off, read, ask, user_directed by
 * default, unattended), checked by the server on every call. The extension adds no rule of its own.
 *
 * This module does not import "vscode" (it exists only inside VS Code): extension.ts passes the
 * few VS Code calls in, so the unit tests drive it with fakes.
 */
import * as path from "path";

import { ProjectCheck } from "./checks/types";
import { SETTINGS_ENV } from "./paths";
import { Translate } from "./types";

/** The provider id; package.json contributes.mcpServerDefinitionProviders names the same id. */
export const MCP_PROVIDER_ID = "saropaTranslate.mcp";
/** The server's label in VS Code's MCP list. */
export const MCP_LABEL = "Saropa Translate";
/** The editor tools; package.json contributes.languageModelTools names the same tools. */
export const OPEN_FINDING_TOOL = "saropa_openFinding";
export const SHOW_PAGE_TOOL = "saropa_showPage";

/** What extension.ts knows about where the hub is. */
export interface ServerPlace {
  /** The hub checkout (holds scripts/translate.py), or null when not set. */
  repo: string | null;
  /** The Python command as argv parts (["py", "-3"] by default on Windows). */
  python: string[];
  /** The explicit hub data folder setting, or "" for the default. */
  dataOverride: string;
}

/** The stdio server definition VS Code starts: command, arguments and extra environment. */
export interface ServerSpec {
  label: string;
  command: string;
  args: string[];
  env: Record<string, string>;
  /** Changes when the definition changes, so VS Code restarts the server. */
  version: string;
}

/** The one server definition, or null without a hub folder (VS Code then lists none). */
export function serverSpec(place: ServerPlace): ServerSpec | null {
  if (!place.repo || !place.python.length) {
    return null;
  }
  const args = [...place.python.slice(1), path.join(place.repo, "scripts", "translate.py"), "mcp"];
  const env: Record<string, string> = {};
  // The same data folder the extension uses, so the agent sees the same hub.
  if (place.dataOverride.trim()) {
    env[SETTINGS_ENV] = place.dataOverride.trim();
  }
  const version = [place.python.join(" "), place.repo, place.dataOverride.trim()].join("|");
  return { label: MCP_LABEL, command: place.python[0], args, env, version };
}

/**
 * Input of saropa_openFinding: a catalog file (absolute, or relative to the first workspace folder), a key,
 * and optionally the 1-based line the hub reported for it (project-check.v1 `line`).
 */
export interface OpenFindingInput {
  file?: unknown;
  key?: unknown;
  line?: unknown;
}

/** The absolute file, key and hub line (when given) of an openFinding call, or the reason it cannot open. */
export function openFindingTarget(input: OpenFindingInput, workspace: string | null,
  t: Translate): { file: string; key: string; line?: number } | { error: string } {
  if (typeof input.file !== "string" || !input.file.trim() || typeof input.key !== "string" || !input.key) {
    return { error: t("Give the translation file and the text's name.") };
  }
  const file = path.isAbsolute(input.file) ? input.file : workspace ? path.join(workspace, input.file) : "";
  if (!file) {
    return { error: t("Open a folder first, or give the file's full path.") };
  }
  // Only a whole positive number is a line; an agent's other value is ignored and the check's line used instead.
  const line = typeof input.line === "number" && Number.isInteger(input.line) && input.line > 0 ? input.line : undefined;
  return line === undefined ? { file, key: input.key } : { file, key: input.key, line };
}

/**
 * The hub's 1-based line of *key* in the absolute *file*, from the last project check, or undefined.
 *
 * Replaces a text search of the catalog (which found a key's first mention, not the key: an ARB `@key`
 * block, the same text as a value, a nested leaf under another parent). Looks in the rows that name a
 * file: problems and extra keys (language files) and unused texts (English files). A document from an
 * older tool version has no `line`, and a missing text or language file has null: both give undefined,
 * so the caller opens the file without moving to a guessed line. *foldCase* compares paths ignoring
 * case (Windows).
 */
export function findingLine(check: ProjectCheck | null | undefined, file: string, key: string,
  foldCase: boolean): number | undefined {
  const folder = check?.project?.folder;
  // No check of a project yet: no line is known.
  if (!check || !folder) {
    return undefined;
  }
  const norm = (p: string) => {
    const forward = p.replace(/\\/g, "/");
    return foldCase ? forward.toLowerCase() : forward;
  };
  // Folded before relative() too: path.relative ignores case only on Windows, so a case-insensitive folder
  // compared with POSIX path rules (or another casing of the folder) would otherwise give "../.." and no line.
  const fold = (p: string) => (foldCase ? p.toLowerCase() : p);
  const wanted = norm(path.relative(fold(folder), fold(file)));
  const rows: { key: string; resource: string; file?: string; line?: number | null }[] = [
    ...(check.problems || []), ...(check.extra_keys?.items || []), ...(check.unused || [])];
  for (const row of rows) {
    // The hub's `file` when present; `resource` names the same file in every row kind.
    if (row.key === key && norm(row.file || row.resource) === wanted) {
      const line = row.line;
      // The first row with a usable line wins; rows of one key in one file share the line.
      if (typeof line === "number" && Number.isInteger(line) && line > 0) {
        return line;
      }
    }
  }
  return undefined;
}

/** Input of saropa_showPage: one of the sidebar's page ids. */
export function showPageTarget(input: { page?: unknown }, pages: readonly string[], t: Translate): string | { error: string } {
  if (typeof input.page === "string" && pages.includes(input.page)) {
    return input.page;
  }
  return { error: t("Unknown page. Pages: {pages}", { pages: pages.join(", ") }) };
}

/** One pending proposal as the daemon lists it (hub.mcp.requests). */
export interface Proposal {
  request_id: string;
  created_at?: string;
  tool?: string;
  project?: string | null;
  client?: string;
  arguments?: Record<string, unknown>;
}

/** The pick list entry for one proposal: what the agent wants, in words, and its details. */
export function proposalItem(p: Proposal, t: Translate): { label: string; detail: string; id: string } {
  const args = p.arguments || {};
  const who = p.client || t("an agent");
  const project = p.project || "";
  let label: string;
  if (p.tool === "start_translation_job") {
    label = t("Translate {project} into {locales}", { project, locales: listText(args.locales) });
  } else if (p.tool === "set_value") {
    label = args.value === null
      ? t("Remove {key} [{locale}] in {project}", { key: String(args.key), locale: String(args.locale), project })
      : t("Set {key} [{locale}] in {project}", { key: String(args.key), locale: String(args.locale), project });
  } else if (p.tool === "make_variants") {
    label = t("Make English variants in {project}", { project });
  } else if (p.tool === "remove_keys") {
    label = t("Remove {count} unused texts in {project}", { count: String(listCount(args.keys)), project });
  } else {
    label = t("{tool} in {project}", { tool: String(p.tool), project });
  }
  // The proposed value is shown in full: the user approves what they read.
  const value = typeof args.value === "string" ? t("New value: {value}", { value: args.value }) + " · " : "";
  return { label, detail: value + t("Proposed by {client} at {time}", { client: who, time: p.created_at || "" }),
    id: p.request_id };
}

function listText(value: unknown): string {
  return Array.isArray(value) ? value.map(String).join(", ") : "";
}

function listCount(value: unknown): number {
  return Array.isArray(value) ? value.length : 0;
}

/** The answer text after a decision (hub.mcp.requests result states). */
export function decisionText(result: { state?: string; job_id?: string; problems?: string[] }, t: Translate): string {
  switch (result.state) {
    case "queued":
      return t("Approved: job {job} queued.", { job: result.job_id || "" });
    case "done":
      return t("Approved and done.");
    case "rejected":
      return t("Rejected. Nothing changed.");
    default:
      return t("Not done: {problems}", { problems: (result.problems || []).join("; ") });
  }
}
