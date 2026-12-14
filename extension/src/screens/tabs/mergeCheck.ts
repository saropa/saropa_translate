/*
 * "Check Before Every Merge" (guard.v1 --target merge): the commit check also run by the repository's
 * pre-merge-commit hook. Git runs no pre-commit hook for a merge that completes without a conflict, so a clean
 * merge of a branch with broken translations would otherwise land unchecked.
 *
 * It is a control inside the commit check's card on Translate > Finish (commitCheck.ts draws it; the card's anchor
 * is "guard"). The check kind "reports" reads the merge hook's state and the preview of the change a click would
 * make (checks/kinds/reports.ts), the way it does for the publish target; this module turns that into the view,
 * asks in an inline bar that names the file, and runs `guard <folder> install|remove --target merge --json` after
 * the confirm click.
 *
 * Two refusals carry their fix in the same card (style guide 7.11):
 *   - guard.refused.no_commit_check (adding the merge check before the commit check): the line has Add Commit Check;
 *   - guard.refused.merge_uses_it (removing the commit check while the merge hook calls it): the line, drawn on the
 *     commit check, has Remove Merge Check.
 *
 * Memory keys are prefixed with "guard.merge." so they never collide with the commit check's own keys.
 *
 * No vscode import.
 */
import { GuardStatus, Refusal, ReportsData } from "../../checks/types";
import { TabContext } from "../tab";
import { Note, unsuccessful } from "./reports";

/** Memory keys of the merge control (on the tab that shows it). */
const NOTE = "guard.merge.note";
const PENDING = "guard.merge.pending";

/** Which question an open confirmation bar of this control asks. */
export type MergePending = "merge_install" | "merge_remove";

/** The guard arguments of the merge target for a project (`preview` adds `--preview`, which writes nothing). */
export function mergeArgs(folder: string, action: "status" | "install" | "remove", preview = false): string[] {
  return ["guard", folder, action, "--target", "merge", ...(preview ? ["--preview"] : []), "--json"];
}

/** The control's view model. */
export interface MergeCheckView {
  /** unknown: the tool could not tell (an older tool has no merge target); the screen offers Check Again. */
  state: "loading" | "unknown" | "installed" | "absent";
  /** What would stop the button (the preview's refusals first: they are what a click would meet). */
  refused: Refusal[];
  /** The lines a click would write or remove, and the file. */
  preview: { action: "install" | "remove"; file: string; lines: string[]; chains_existing: boolean } | null;
  note: Note | null;
  /** The question the open bar asks, so the screen puts it in this control. */
  pending: MergePending | null;
}

/** The reports check's data: this run's, else the last good one, so a failed recheck hides nothing. */
function reportsData(ctx: TabContext): ReportsData | null {
  const result = ctx.check<ReportsData>("reports");
  return result?.data || result?.lastGood?.data || null;
}

/** The control's view model from the reports check. */
export function mergeCheckView(ctx: TabContext): MergeCheckView {
  const note = (ctx.memory[NOTE] as Note | undefined) || null;
  const base = { refused: [] as Refusal[], preview: null, note, pending: (ctx.memory[PENDING] as MergePending | undefined) || null };
  const data = reportsData(ctx);
  if (!data) {
    // No answer yet ("loading"), or the whole check failed ("unknown", fixed by Check Again in the card).
    return { ...base, state: ctx.check("reports") ? "unknown" : "loading" };
  }
  const status = data.merge;
  // An older tool (or a result cached before the merge target) has no merge document: unknown, never "off".
  if (!status || status.target !== "merge") {
    return { ...base, state: "unknown" };
  }
  const change = data.mergeChange;
  // The preview's refusals are what would stop the button, so they are shown before any click.
  const refused = change?.refused.length ? change.refused : status.refused;
  const preview = change?.preview ? { action: change.preview.action, file: change.preview.file, lines: change.preview.lines,
    chains_existing: change.preview.chains_existing } : null;
  return { ...base, state: status.installed ? "installed" : "absent", refused, preview };
}

/** Ask before the merge check is added or removed, naming the file that changes. */
export function askMerge(ctx: TabContext, action: "install" | "remove", anchor?: string): void {
  const change = reportsData(ctx)?.mergeChange;
  // The preview on screen must be for this action and not refused; otherwise read again.
  if (!change?.preview || change.preview.action !== action || change.refused.length) {
    ctx.requestCheck("reports", "merge check changed");
    ctx.refresh();
    return;
  }
  const kind: MergePending = action === "install" ? "merge_install" : "merge_remove";
  ctx.memory[PENDING] = kind;
  ctx.memory[NOTE] = null;
  const file = change.preview.file;
  // Owner ruling: adding or removing the hook is reversible (the opposite button restores it), so the click acts.
  ctx.askConfirm(action === "install"
    ? { text: ctx.t("Add the merge check to {file}?", { file }), action: ctx.t("Add Merge Check"), data: { kind }, anchor, direct: true }
    // The hook belongs to the repository, so removing it stops the check for every project that uses it.
    : { text: ctx.t("Remove the merge check from {file}? It stops for every project in this repository.", { file }),
      action: ctx.t("Remove Merge Check"), data: { kind }, anchor, direct: true });
}

/** The confirmed change: one run that writes the repository's hook file, then a fresh look. */
export async function writeMerge(ctx: TabContext, kind: MergePending): Promise<void> {
  ctx.memory[PENDING] = null;
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  const action = kind === "merge_remove" ? "remove" : "install";
  const out = await ctx.run({
    label: action === "install" ? ctx.t("Adding the merge check") : ctx.t("Removing the merge check"),
    // The merge check touches no translation file.
    script: "translate", writesProject: true, writesLocales: [], log: "always",
    args: mergeArgs(ctx.project.folder, action),
  });
  const refused = (out.json as { refused?: Refusal[] } | null)?.refused;
  // A refusal exits 1 with its reasons; only a clean exit with none counts as done.
  ctx.memory[NOTE] = out.ok && !refused?.length ? { code: action === "install" ? "installed" : "removed" } : unsuccessful(out, ctx);
  // Both checks are read again: the commit check's removal refusal depends on whether the merge hook stands.
  ctx.requestCheck("reports", "merge check written");
  ctx.refresh();
}

/** The control's question was answered some other way (Cancel, another bar): forget which one it was. */
export function forgetMergeQuestion(ctx: TabContext): void {
  ctx.memory[PENDING] = null;
}

/** The status document's merge fields, typed for the kind (absent from an older tool). */
export type MergeStatus = GuardStatus;
