/*
 * Check kind "history" (Audit > Overview): what is worked out after each project check.
 *
 *   - the progress history of the project, `translate.py status progress <name> --json`
 *     (progress-view.v1), drawn as the chart of progress over time (plan 5.6);
 *   - the bad saved translations of the old tool, `translate.py bad_translations --check --project
 *     <folder> --json` (bad-translations.v1), the counts of Overview's "Cleanup needed" card.
 *
 * Both only read: `--check` with `--project` writes nothing (W2-14), and the history file is the
 * tool's own. A failed bad-translations read leaves `bad` null rather than failing the history, so one
 * part's failure never hides the other (owner ruling: one check's result never replaces another's).
 */
import * as fs from "fs";

import { registeredName } from "../../project";
import { BadTranslations, CheckContext, CheckDefinition, CheckFailed, OverviewHistory, ProgressView } from "../types";

/** Read a file's text, or null when it does not exist or cannot be read. */
function readOrNull(file: string): string | null {
  try {
    return fs.readFileSync(file, "utf8");
  } catch {
    // A missing registry is the normal state before the first project check.
    return null;
  }
}

/**
 * The name the tool keeps this project's history under. The project check registers the folder
 * silently, so the registry's name for the folder is the one `status progress` knows; before that the
 * folder name is the best guess (the check registers it under that name).
 */
export function historyName(ctx: Pick<CheckContext, "project" | "data">, read: (file: string) => string | null = readOrNull): string {
  const folder = ctx.project!.folder;
  return registeredName(ctx.data, folder, read) || ctx.project!.name;
}

/** Read the progress answer; anything not progress-view.v1 is a failure with one plain line. */
export function parseProgress(json: unknown, code: number | null, stderr: string): ProgressView {
  const doc = json as ProgressView | null;
  // Exit 1 is a damaged history file (nothing on stdout): say so, never show an empty history.
  if (code !== 0 || !doc || doc.schema !== "progress-view.v1" || !Array.isArray(doc.projects)) {
    // A fixed line for the screen; the command's error text goes to the failure log.
    throw new CheckFailed("The progress history could not be read.", stderr);
  }
  return doc;
}

/** Read the bad-translations answer, or null when it is not bad-translations.v1 (that part is skipped). */
export function parseBad(json: unknown, code: number | null): BadTranslations | null {
  const doc = json as BadTranslations | null;
  return code === 0 && doc && doc.schema === "bad-translations.v1" && Array.isArray(doc.bad) ? doc : null;
}

/** The check itself: both reads, one after the other (one child at a time per kind). */
export async function runHistory(ctx: CheckContext): Promise<OverviewHistory> {
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  const name = historyName(ctx);
  // Two commands one after the other; the header names the one that is slow.
  ctx.step?.({ id: "progress_history", index: 1, total: 2 });
  const progress = await ctx.cli(["status", "progress", name, "--json"]);
  const view = parseProgress(progress.json, progress.code, progress.stderr);
  let bad: BadTranslations | null = null;
  ctx.step?.({ id: "bad_translations", index: 2, total: 2 });
  try {
    const answer = await ctx.cli(["bad_translations", "--check", "--project", ctx.project.folder, "--json"]);
    bad = parseBad(answer.json, answer.code);
  } catch {
    // The cleanup card is then simply not offered; the history is still shown.
    bad = null;
  }
  return { name, progress: view, bad };
}

// It is worked out from the project check, so it follows it (plan 4A.2 step 3).
export const kind: CheckDefinition<OverviewHistory> = {
  kind: "history",
  run: runHistory,
  triggers: { after: ["project"] },
  needsFolder: true,
};
