/*
 * Check kind "repairs": what Audit > Problems needs besides the project check, read in one go.
 *
 *   1. `translate.py repair <project> --preview --json` (repair.v1): the safe mechanical fixes, so
 *      each broken row can show its before and after and the tab can offer "Fix All".
 *   2. `translate.py bad_translations --check --project <project> --json` (bad-translations.v1): the
 *      old tool's saved machine translations that fail the checks, so "Forget Bad Saved
 *      Translations" can show its count before the click.
 *   3. `translate.py findings qa --format json` (qa-queue.v1): the tool's own reported bugs about
 *      this project (all of them when the open folder is the tool), for the Reported Bugs chip.
 *
 * Beside them, `translate.py plural_forms <project> --preview --json` (plural-forms.v1) counts the texts
 * whose Flutter plural forms replace each other, so "Fix Plural Texts" shows its count and files first.
 *
 * The result is the repair.v1 document with two extra fields, `bad` and `qa`, so a reader that only
 * knows repair.v1 (the Overview's "Repairs needed" card) still reads it unchanged.
 *
 * Every call is read only: none writes into the project, runs a model or carries the owner
 * go-ahead (CheckContext.cli never does). Parts 2 and 3 are optional: a command that is not there
 * yet (W2-14 adds `--project`), or a tool without its reports folder (the installed extension ships
 * no bugs/ folder), leaves that part null instead of failing the whole check.
 */
import * as path from "path";

import { CheckContext, CheckDefinition, CliResult, RepairPreview } from "../types";

/** One report of the tool's QA queue (qa-queue.v1 `items[]`; `qa_status` comes with build/qaclose). */
export interface QaItem {
  id: string;
  file: string;
  project: string;
  category: string;
  kind: string;
  report_status: string;
  severity: string;
  title: string;
  locales: string;
  tool_status: "no_check" | "not_audited" | "detected" | "checks_clear" | "resolved" | string;
  qa_status?: "open" | "closed" | "reopened" | string;
  evidence: string[];
}

/** qa-queue.v1 (`findings qa --format json`). */
export interface QaQueue {
  schema: "qa-queue.v1";
  audit: string | null;
  counts: { total: number; by_status: Record<string, number> };
  items: QaItem[];
}

/** The reported bugs as the tab reads them: the queue, which projects it covers, and where the reports are. */
export interface QaView {
  /** "project": only this project's reports; "all": the open folder is the tool, so every report. */
  scope: "project" | "all";
  /** The project name passed to `--project`, or null for every project. */
  project: string | null;
  /** The tool's folder: each item's `file` is relative to it. */
  root: string;
  queue: QaQueue;
}

/** One text the plural fix would change, as it is and as it would be (plural-forms.v1 `files[].values[]`). */
export interface PluralChange {
  key: string;
  before: string;
  after: string;
}

/** plural-forms.v1 (`plural_forms <project> --preview --json`): Flutter plural forms that replace each other. */
export interface PluralForms {
  schema: "plural-forms.v1";
  texts: number;
  /** `values` and `more` are absent from an older tool: the card then lists counts only. */
  files: { resource: string; locale: string; texts: number; values?: PluralChange[]; more?: number }[];
  /** Texts with two forms in one slot that the fix leaves for a hand edit (absent from an older tool). */
  left?: number;
  /**
   * Language files the scan gave up on because one text took longer than `seconds` (absent from an older tool). `key` is
   * the text it stopped in ("" when none had started); the other files were still checked.
   */
  skipped_files?: { resource: string; locale: string; key: string; done: number; total: number; seconds: number; not_started?: boolean }[];
}

/** bad-translations.v1 (`bad_translations --check --project PATH --json`). */
export interface BadTranslations {
  schema: "bad-translations.v1";
  project: string;
  checked: number;
  found: number;
  purged: number;
  bad: { locale: string; english: string; value: string; reason: string }[];
  bad_truncated: boolean;
}

/** What this kind gives: repair.v1 plus the two optional parts. */
export interface RepairsData extends RepairPreview {
  schema?: string;
  /** Why no fixes could be worked out (for the log and tests), or null when the preview answered. */
  repair_error: string | null;
  bad: BadTranslations | null;
  qa: QaView | null;
  /** The texts holding a doubled Flutter plural form, or null when not known. */
  plurals?: PluralForms | null;
}

/** True when a CLI answer is the "unknown project" usage failure (exit 2, nothing on stdout). */
function unknownProject(result: CliResult): boolean {
  return result.reason === "exit" && result.code === 2 && !result.stdout.trim();
}

/** True when a JSON document carries the schema asked for (a stub or old command prints something else). */
function hasSchema(json: unknown, schema: string): boolean {
  return !!json && typeof json === "object" && (json as { schema?: unknown }).schema === schema;
}

/**
 * The project arguments to try, in order. A project the check has already seen is known to the tool
 * by its folder name; a folder that holds the project's own settings works by its path. Which one the
 * tool knows cannot be told from here, so the name is tried first and the folder after an
 * "unknown project" answer.
 */
export function projectArgs(project: { name: string; folder: string }): string[] {
  return project.name === project.folder ? [project.folder] : [project.name, project.folder];
}

/** Run one command per project argument until one is not refused as an unknown project. */
async function firstKnown(ctx: CheckContext, build: (project: string) => string[]): Promise<CliResult> {
  const tries = projectArgs(ctx.project!);
  let result: CliResult | null = null;
  for (const project of tries) {
    result = await ctx.cli(build(project));
    // Only "unknown project" moves on to the next argument; any other answer is the answer.
    if (!unknownProject(result)) {
      return result;
    }
  }
  return result!;
}

/**
 * The repair preview. When it cannot be worked out, the rows simply offer no fix and `repair_error`
 * says so: the other two parts still count, and a failing repair command must not write a failure
 * log on every project check (the tab's own state comes from the project check, not from here).
 */
async function readRepairs(ctx: CheckContext): Promise<RepairPreview & { repair_error: string | null }> {
  const result = await firstKnown(ctx, (project) => ["repair", project, "--preview", "--json"]);
  const doc = result.json as RepairPreview | null;
  // Exit 0 with the repair.v1 shape is the only good answer (contract: 1 and 2 print nothing).
  if (result.reason === "exit" && result.code === 0 && doc && Array.isArray(doc.repairs)) {
    return { ...doc, repairs: doc.repairs, skipped: Array.isArray(doc.skipped) ? doc.skipped : [], repair_error: null };
  }
  const first = (result.stderr || "").split("\n").map((l) => l.trim()).find(Boolean) || "";
  return { repairs: [], skipped: [], repair_error: first || `repair ended with ${result.reason} ${result.code ?? ""}`.trim() };
}

/** The saved bad translations, or null when the command cannot answer for a project yet. */
async function readBad(ctx: CheckContext): Promise<BadTranslations | null> {
  const result = await firstKnown(ctx, (project) => ["bad_translations", "--check", "--project", project, "--json"]);
  // Exit 0 is the contract's answer, also when bad ones were found.
  return result.reason === "exit" && result.code === 0 && hasSchema(result.json, "bad-translations.v1")
    ? result.json as BadTranslations : null;
}

/** The texts with a doubled plural form, or null when the command cannot answer (the card is then left out). */
async function readPlurals(ctx: CheckContext): Promise<PluralForms | null> {
  const result = await firstKnown(ctx, (project) => ["plural_forms", project, "--preview", "--json"]);
  // Exit 0 with the plural-forms.v1 shape is the only good answer.
  return result.reason === "exit" && result.code === 0 && hasSchema(result.json, "plural-forms.v1")
    ? result.json as PluralForms : null;
}

/** True when two paths name the same folder (Windows paths ignore case). */
function samePath(a: string, b: string): boolean {
  const norm = (p: string) => path.resolve(p).replace(/[\\/]+$/, "");
  return process.platform === "win32" ? norm(a).toLowerCase() === norm(b).toLowerCase() : norm(a) === norm(b);
}

/** The tool's reported bugs, or null when the tool has no reports folder (exit 2) or answers otherwise. */
async function readQa(ctx: CheckContext): Promise<QaView | null> {
  if (!ctx.repo) {
    return null;
  }
  // The tool's own folder is open: its reports are about every project, so none is filtered out.
  const all = samePath(ctx.project!.folder, ctx.repo);
  const project = all ? null : ctx.project!.name;
  const result = await ctx.cli(["findings", "qa", "--format", "json", ...(project ? ["--project", project] : [])]);
  if (result.reason !== "exit" || result.code !== 0 || !hasSchema(result.json, "qa-queue.v1")) {
    return null;
  }
  const queue = result.json as QaQueue;
  return { scope: all ? "all" : "project", project, root: ctx.repo, queue: { ...queue, items: Array.isArray(queue.items) ? queue.items : [] } };
}

/**
 * The check itself: the fixes first (they fail the check), then the two optional parts. The header's
 * "Checking again" line comes from the commands' own progress lines (contract C-A), which reach the
 * scheduler through ctx.cli, so this kind sends none of its own (its words would not be translated).
 */
export async function runRepairs(ctx: CheckContext): Promise<RepairsData> {
  // The kind is needsFolder, so the scheduler never runs it without a project; this keeps tests honest.
  if (!ctx.project) {
    return { repairs: [], skipped: [], repair_error: "no folder open", bad: null, qa: null, plurals: null };
  }
  const repair = await readRepairs(ctx);
  const bad = await readBad(ctx);
  const plurals = await readPlurals(ctx);
  const qa = await readQa(ctx);
  return { ...repair, bad, qa, plurals };
}

export const kind: CheckDefinition<RepairsData> = {
  kind: "repairs",
  run: runRepairs,
  // Repairs depend on the problems the project check found, so each project check is followed by one.
  triggers: { after: ["project"] },
  needsFolder: true,
};
