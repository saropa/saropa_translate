/*
 * Check kind "handover": which texts need an AI coding tool, and which briefs for it were made before
 * (docs/contracts/handover.v1.md, plan plans/non_native_fix_flow.md Decisions 5 and 6).
 *
 * Problems' "Brief for AI Tool" card is drawn from this check. It runs `translate.py handover <folder> plan --json`
 * (one brief per language and group, at most 40 texts each) and `handover <folder> list --json` (the briefs saved
 * by earlier clicks, so a brief made before a window reload can still be checked and undone). Both are read only:
 * nothing is written into the project and no model runs, so the check may run by itself after every project check.
 */
import { t } from "../../errorReport";
import { failureLine } from "../failureReason";
import { CheckContext, CheckDefinition, CheckFailed, CliResult } from "../types";

/** One brief of the plan (handover-plan.v1 `briefs[]`): one language, one group, one part. */
export interface PlanBrief {
  group: string;
  title: string;
  locale: string;
  language: string;
  part: number;
  parts: number;
  /** Texts in this part. */
  items: number;
  /** Texts in all parts of this language and group. */
  items_in_group: number;
}

/** The handover-plan.v1 document. */
export interface HandoverPlan {
  schema: "handover-plan.v1";
  /** Texts a fixed rule repairs; the Fix button owns them, so no brief lists them. */
  fixable_by_rule: number;
  items: number;
  briefs: PlanBrief[];
}

/** The newest check of a saved brief (handover-list.v1 `last_check`). */
export interface LastCheck {
  generated_at: string;
  verdict: string;
  counts: Record<string, number>;
  summary: string;
}

/** One saved brief (handover-list.v1 `briefs[]`), newest first. */
export interface SavedBrief {
  id: string;
  group: string;
  title: string;
  locale: string;
  language: string;
  part: number;
  parts: number;
  items: number;
  generated_at: string;
  json: string;
  md: string;
  backup_run: string;
  /** The first brief's run of the chain (manifest root_run, else the brief's own run): the run Undo restores. Absent in an older hub's list. */
  root_run?: string | null;
  last_check: LastCheck | null;
}

/** What the check keeps: the plan, and the saved briefs (null when the list could not be read). */
export interface HandoverData {
  plan: HandoverPlan;
  saved: SavedBrief[] | null;
}

/** Read the plan; anything not handover-plan.v1 is a failure with one plain line. */
export function parsePlan(json: unknown, stderr: string, out?: CliResult): HandoverPlan {
  const doc = json as HandoverPlan | null;
  if (!doc || doc.schema !== "handover-plan.v1" || !Array.isArray(doc.briefs)) {
    // Fix: the fixed sentence hid the cause. With the command's result the line names it (timeout, crash, no answer)
    // and what to do, and it stands alone: the card no longer frames it in "could not be made: {reason}".
    const subject = t("The list of texts for an AI tool");
    throw new CheckFailed(out ? failureLine(out, subject) : t("The list of texts for an AI tool could not be made."), stderr);
  }
  return { ...doc, fixable_by_rule: Number(doc.fixable_by_rule) || 0, items: Number(doc.items) || 0 };
}

/** Read the saved briefs; null for anything else (the card then shows the plan alone and says nothing is lost). */
export function parseSaved(json: unknown): SavedBrief[] | null {
  const doc = json as { schema?: string; briefs?: SavedBrief[] } | null;
  return doc && doc.schema === "handover-list.v1" && Array.isArray(doc.briefs) ? doc.briefs : null;
}

/** The check itself. */
export async function runHandover(ctx: CheckContext): Promise<HandoverData> {
  // needsFolder keeps the scheduler from calling this without a project; the guard is for direct callers.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  // Two commands one after the other; the header names the one that is slow.
  ctx.step?.({ id: "handover_plan", index: 1, total: 2 });
  const planned = await ctx.cli(["handover", ctx.project.folder, "plan", "--json"]);
  const plan = parsePlan(planned.json, planned.stderr, planned);
  // The saved briefs are an extra: a failed list leaves the plan standing instead of failing the whole card.
  let saved: SavedBrief[] | null = null;
  try {
    ctx.step?.({ id: "handover_list", index: 2, total: 2 });
    const listed = await ctx.cli(["handover", ctx.project.folder, "list", "--json"]);
    saved = parseSaved(listed.json);
  } catch {
    saved = null;
  }
  return { plan, saved };
}

// Start-up and after every project check: the plan follows every run and every fix.
export const kind: CheckDefinition<HandoverData> = {
  kind: "handover",
  needsFolder: true,
  // Reads the project's level history; runs alone (see CheckDefinition.heavy).
  heavy: true,
  run: runHandover,
  triggers: { startup: true, after: ["project"] },
};
