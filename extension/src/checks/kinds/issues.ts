/*
 * Check kind "issues" (Audit > Issues): the tool's own record of the issues it raised for the open
 * project, `translate.py issues list <folder> --json` (issues.v1, docs/contracts/issues.v1.md).
 *
 * The project check updates that record itself (it syncs after every run), so this kind follows it
 * and only reads: no project file is touched, no model runs, nothing goes online. The record lives in
 * the tool's own data folder, never in the project, so a public install needs no project setup.
 *
 * A damaged or foreign record is an error document (exit 1, `error` set): it is a failed check, never
 * an empty list, because "no issues" would hide every issue the tool already knows (contract rule).
 */
import { CheckContext, CheckDefinition, CheckFailed, CliResult } from "../types";

/** The issue statuses of issues.v1, in the order the screen lists them ("ignored": known and accepted, not counted). */
export const ISSUE_STATUSES = ["open", "reopened", "ignored", "closed"] as const;
export type IssueStatus = typeof ISSUE_STATUSES[number];

/** The sources of issues.v1 (where an issue comes from), in the screen's group order. */
export const ISSUE_SOURCES = ["texts", "settings", "unused", "extra", "saved", "manual"] as const;
export type IssueSource = typeof ISSUE_SOURCES[number];

/** One example of an issue: a text in a file (texts, unused, extra, manual) or a settings evidence line. */
export interface IssueSample {
  resource?: string;
  key?: string;
  line?: number | null;
  evidence?: string;
}

/** One history row (`--number` only): oldest first. */
export interface IssueEvent {
  at: string;
  action: "opened" | "closed" | "reopened" | "note" | "ignored" | "unignored" | string;
  reason: string | null;
  actor: string | null;
  /**
   * Extra data of the event as the tool stores it, already decoded; null when none. A note event:
   * `{note}`; ignored and unignored: `{ignore_reason}`; the closing of an ignored issue: `{ignore_reason, ignored_by}`.
   */
  detail: Record<string, unknown> | null;
}

/** One issue of issues.v1 `issues[]`. */
export interface Issue {
  number: number;
  signature: string;
  source: IssueSource | string;
  rule: string;
  locale: string | null;
  resource: string | null;
  key: string | null;
  title_key: string;
  title_params: Record<string, unknown>;
  title: string;
  /** Settings issues: what the problem is, where the title is not enough; absent from an older tool. */
  about?: string | null;
  /** Settings issues: what to change and where; null otherwise. */
  fix?: string | null;
  /** Settings issues the tool can fix itself: the `issues fix --choice` ids, the default first. */
  fix_choices?: string[];
  /** The file to edit by hand where the tool's own fix could only refuse; null otherwise. */
  fix_file?: string | null;
  /**
   * Setup issues (resource in an example folder, languages the list lacks): the one `projconf change` the card's
   * button runs and the button's words, worked out by the tool from the files as they are now. Null when no button
   * can clear the issue (a sentence says what to do); absent from an older tool.
   */
  setup_fix?: { op: string; value: string; label: string } | null;
  /** Open "missing texts" issues: the texts `run --level missing` would take now; null when not counted. */
  translatable?: number | null;
  severity: "broken" | "warning" | string;
  status: IssueStatus | string;
  origin: "auto" | "manual" | string;
  count: number;
  samples: IssueSample[];
  opened_at: string;
  last_seen_at: string | null;
  last_checked_at: string | null;
  closed_at: string | null;
  close_reason: "check_passed" | "value_changed" | "marked_fixed" | string | null;
  closed_by: string | null;
  note: string | null;
  /** Set while the issue is ignored (contract: who ignored it, when, and why); null otherwise or from an older tool. */
  ignored_at?: string | null;
  ignored_by?: string | null;
  ignore_reason?: string | null;
  events: IssueEvent[] | null;
}

/**
 * One point of issues.v1 `trend[]`: one check that changed the list (a check that changed nothing is no
 * point), with the issues it opened or brought back, the ones the tool closed, and the open total after it.
 */
export interface IssueTrendPoint {
  checked_at: string;
  opened: number;
  fixed: number;
  open_total: number;
}

/** issues.v1 (`issues list <folder> --json`). */
export interface IssuesDoc {
  schema: "issues.v1";
  generated_at: string;
  project: { id: string };
  error: { reason_key: string; reason: string } | null;
  /** `broken` and `warning` count open and reopened issues only: an ignored issue never counts. */
  summary: { open: number; reopened: number; ignored?: number; closed: number; broken: number; warning: number };
  issues: Issue[];
  /** The recent checks, oldest first; absent from an older tool (read as no trend). */
  trend?: IssueTrendPoint[];
}

/** issues-change.v1 (`issues sync|add|note|close|ignore|unignore <folder> ... --json`). */
export interface IssuesChange {
  schema: "issues-change.v1";
  action: "sync" | "add" | "note" | "close" | "ignore" | "unignore" | string;
  ok: boolean;
  reason_key: string | null;
  reason: string | null;
  changes: { opened: number[]; reopened: number[]; closed: number[]; updated: number[] };
  sources_ran: string[];
  issue: Issue | null;
}

/** The arguments of the read: every issue of the project, any status (the screen filters by itself). */
export function listArgs(folder: string): string[] {
  return ["issues", "list", folder, "--json"];
}

/** True for an issues.v1 document with the lists the screen walks. */
function isDoc(json: unknown): json is IssuesDoc {
  const doc = json as IssuesDoc | null;
  return !!doc && typeof doc === "object" && doc.schema === "issues.v1" && Array.isArray(doc.issues)
    && !!doc.summary && typeof doc.summary === "object";
}

/**
 * Read one list answer. Exit 0 with the document is the only good answer. Exit 1 with the document
 * carries the record's own error line (a damaged database): a failure with that line, so the scheduler
 * keeps the last good list beside it. Anything else (no document, an older tool without the command)
 * is a failure with one fixed line; the child's own output goes to the failure log only.
 */
export function parseIssues(result: CliResult): IssuesDoc {
  const output = [result.stdout, result.stderr].filter(Boolean).join("\n");
  // A child that did not run to its end has no document to trust.
  if (result.reason !== "exit") {
    throw new CheckFailed(result.reason === "timeout" ? "Reading the issue list took too long and was stopped."
      : "The issue list could not be read.", output);
  }
  if (!isDoc(result.json)) {
    throw new CheckFailed("The issue list could not be read.", output);
  }
  // The contract: an error document is never "no issues".
  if (result.json.error || result.code !== 0) {
    throw new CheckFailed(result.json.error?.reason || "The issue list could not be read.", output);
  }
  return result.json;
}

/** issues-fix.v1 (`issues fix <folder> N --preview|--apply --json`). */
export interface IssuesFix {
  schema: "issues-fix.v1";
  ok: boolean;
  reason: string | null;
  applied: boolean;
  changes: { file: string; line: number | null; before: string | null; after: string }[];
  /** A preview's fingerprint of the planned files, sent back with the apply; absent from an older tool. */
  digest?: string | null;
  /** A step the write leaves to a person, as the tool words it; null when the fix is complete. */
  left?: string | null;
  /** Additive: what the card says once the write is done (count and next step); null when the generic line is enough. */
  done?: string | null;
  /** Additive: the project-relative files the write changed, so the card can link each one. */
  files?: string[];
}

/** One issue of issues-fix-all.v1 `items[]`. */
export interface IssuesFixAllItem {
  number: number;
  rule: string;
  title: string;
  kind: "files" | "settings" | string;
  choice: string | null;
  status: "planned" | "fixed" | "unsaved" | "partial" | "failed" | "skipped" | string;
  reason: string | null;
  changes: IssuesFix["changes"];
  /** Files an item of kind "settings" adds to the tool's copy of the settings. */
  settings_files: string[];
}

/** issues-fix-all.v1 (`issues fix-all <folder> --preview|--apply --json`). */
export interface IssuesFixAll {
  schema: "issues-fix-all.v1";
  ok: boolean;
  reason: string | null;
  applied: boolean;
  digest: string | null;
  backup: string | null;
  items: IssuesFixAllItem[];
  /** Additive (plan 9.8): the whole-file run one Undo takes back (`restore --run`), after an apply that changed something. */
  backup_run?: string | null;
}

/** True for an issues-fix-all.v1 document. */
export function isFixAll(json: unknown): json is IssuesFixAll {
  const doc = json as IssuesFixAll | null;
  return !!doc && typeof doc === "object" && doc.schema === "issues-fix-all.v1" && Array.isArray(doc.items);
}

/** True for an issues-fix.v1 document. */
export function isFix(json: unknown): json is IssuesFix {
  const doc = json as IssuesFix | null;
  return !!doc && typeof doc === "object" && doc.schema === "issues-fix.v1" && Array.isArray(doc.changes);
}

/** True for an issues-change.v1 document (sync, add, note, close, ignore, unignore answers). */
export function isChange(json: unknown): json is IssuesChange {
  const doc = json as IssuesChange | null;
  return !!doc && typeof doc === "object" && doc.schema === "issues-change.v1" && typeof doc.ok === "boolean";
}

/** The check itself: one read of the project's issues. */
export async function runIssues(ctx: CheckContext): Promise<IssuesDoc> {
  // needsFolder keeps the scheduler from calling this without a project; the guard is for direct callers.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  return parseIssues(await ctx.cli(listArgs(ctx.project.folder)));
}

// The project check writes the record, so each of its successful runs is followed by a fresh read.
export const kind: CheckDefinition<IssuesDoc> = {
  kind: "issues",
  run: runIssues,
  triggers: { after: ["project"] },
  needsFolder: true,
};
