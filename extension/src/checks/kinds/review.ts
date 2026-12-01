/*
 * Check kind "review" (W2-6): what needs a person's eye, read by itself when Run > Review opens and
 * after every project check (plan 4A.1), never by a button.
 *
 * Six read-only CLI calls, each its own part of the result, so one that fails never hides another
 * (owner ruling: one check's result never replaces another's):
 *   - `redo attention <folder> --format json` (redo-attention.v1): the list itself. Without it there
 *     is nothing to show, so its failure fails the check;
 *   - `levels list <folder> --format json`: the Approved and Locked chips and "Mark English Changed".
 *     A failure leaves those chips empty;
 *   - `projects list --json` (projects-list.v1): whether the tool may write this project (D30), so the
 *     approval line appears before a write is refused. A failure leaves it unknown;
 *   - `levels preview <folder> --format json`: the "Fails a newer check" chip;
 *   - `restore <folder> --json`: the backups under Restore From Backup;
 *   - `redo check <folder> --format json`: the old generator warning (developer functions).
 *
 * The two lists named by Narrow the list's choices (reviewFilters.ts) are read with them: `levels preview
 * --since/--check`, and a second `levels list --has-finding/--source-changed` while one of those is on.
 *
 * It also works out where an export goes (logFile.logRoot): the project's reports\ folder, or the
 * tool's own for a protected project, which is never written.
 */
import { isProtectedFolder, logRoot } from "../../logFile";
import { filtersOf, rememberChecks } from "../../screens/tabs/reviewFilters";
import { AttentionData, LevelsData, ReviewCheck, attentionArgs, levelsListArgs, oldGeneratorArgs, parseApproval,
  parseAttention, parseBackups, parseLevels, parseOldGenerator, parsePreview, parsePreviewChecks, previewArgs,
  projectsListArgs, restoreListArgs } from "../../screens/tabs/reviewModel";
import { CheckContext, CheckDefinition, CheckFailed, CliResult } from "../types";

/** A cached list older than this is read again when the tab opens (redo decisions live in the tool's data). */
const MAX_AGE_MS = 5 * 60 * 1000;

/** One plain line for a CLI call that did not give its JSON (the screen shows it; the log has the rest). */
export function failLine(what: string, r: CliResult): string {
  // The start or the time limit failed: the command never answered at all.
  if (r.reason !== "exit") {
    return `The ${what} could not be read: the tool did not answer.`;
  }
  // Fix: the command's last stderr line (often a code error) was appended and drawn on the screen;
  // the whole output goes to the failure log, which the card names.
  return `The ${what} could not be read.`;
}

/** The whole output of a call, for the failure log (choice C6). */
export function output(r: CliResult): string {
  return `exit ${r.code ?? r.reason}\n--- stdout ---\n${r.stdout}\n--- stderr ---\n${r.stderr}`;
}

/** Read the three parts and the export folder. */
async function run(ctx: CheckContext): Promise<ReviewCheck> {
  // needsFolder keeps the scheduler from calling this with no folder open; the guard is for the type.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  const folder = ctx.project.folder;
  ctx.progress({ step: "review_attention", label: "Reading the texts that need a look", done: 0, total: 6 });
  const a = await ctx.cli(attentionArgs(folder));
  const attention: AttentionData | null = a.code === 0 ? parseAttention(a.json ?? a.stdout) : null;
  if (!attention) {
    throw new CheckFailed(failLine("list of texts to review", a), output(a));
  }
  ctx.progress({ step: "review_levels", label: "Reading approved and locked texts", done: 1, total: 6 });
  const filters = filtersOf(folder);
  const l = await ctx.cli(levelsListArgs(folder));
  const levels = l.code === 0 ? parseLevels(l.json ?? l.stdout) : null;
  // Narrow the list: the problem and English-changed filters make the tool list fewer texts, so they are
  // read as a second list and used for the approved and locked groups only (the whole list stays whole).
  let narrowed: LevelsData | null | undefined;
  if (filters.hasFinding || filters.sourceChanged) {
    const n = await ctx.cli(levelsListArgs(folder, filters));
    narrowed = n.code === 0 ? parseLevels(n.json ?? n.stdout) : null;
  }
  ctx.progress({ step: "review_approval", label: "Reading whether this project may be changed", done: 2, total: 6 });
  const p = await ctx.cli(projectsListArgs());
  const approval = p.code === 0 ? parseApproval(p.json ?? p.stdout, folder) : { approved: null, name: null };
  let exportFolder: string | null = null;
  try {
    // The same rule as every log: a protected project is never written, its exports go to the tool.
    exportFolder = logRoot("review", { project: folder, tool: ctx.repo, data: ctx.data,
      isProtected: (f) => isProtectedFolder(f, ctx.repo, ctx.python) });
  } catch {
    // Without an answer nothing is exported; the screen says so when Export is clicked.
    exportFolder = null;
  }
  ctx.progress({ step: "review_stricter", label: "Checking stored texts against newer checks", done: 3, total: 6 });
  const s = await ctx.cli(previewArgs(folder, filters));
  // Exit 1 means "some texts fail": the list is still there.
  const stricter = s.code === 0 || s.code === 1 ? parsePreview(s.json ?? s.stdout) : null;
  // The picker of Narrow the list offers the checks this list named.
  rememberChecks(folder, parsePreviewChecks(s.json ?? s.stdout));
  ctx.progress({ step: "review_backups", label: "Reading the backups", done: 4, total: 6 });
  const b = await ctx.cli(restoreListArgs(folder));
  const backups = b.code === 0 ? parseBackups(b.json ?? b.stdout) : null;
  ctx.progress({ step: "review_generator", label: "Looking for an old generator", done: 5, total: 6 });
  const g = await ctx.cli(oldGeneratorArgs(folder));
  const oldGenerator = g.code === 0 ? parseOldGenerator(g.json ?? g.stdout) : null;
  return { attention, levels, approval, exportFolder, stricter, backups, oldGenerator,
    ...(narrowed !== undefined ? { narrowed } : {}) };
}

export const kind: CheckDefinition<ReviewCheck> = {
  kind: "review",
  needsFolder: true,
  run,
  triggers: {
    // English-changed and old-engine detection follow every project check (plan 4A.1).
    after: ["project"],
    // Level changes are recorded in the project's own history file.
    files: [".saropa-translate/levels.jsonl"],
    maxAgeMs: MAX_AGE_MS,
  },
};
