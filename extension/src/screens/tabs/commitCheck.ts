/*
 * "Check Before Every Commit" (guard.v1): the project's commit check, shown on Translate > Finish (UI plan 9.1,
 * work item 14: it moved there from Check > Reports, because it is about committing the translation files).
 *
 * The check kind "reports" still reads the commit check's state and the preview of the change a click would
 * make (checks/kinds/reports.ts); this module turns that into the card's view model, asks in an inline bar
 * that shows the lines written, and runs `guard <folder> install|remove --json` after the confirm click.
 *
 * Memory keys are prefixed with "guard." so they never collide with the Finish tab's own keys.
 *
 * No vscode import.
 */
import { GuardStatus, Refusal, ReportsData } from "../../checks/types";
import { ApprovalSwitch, approvalOpLine, approvalSwitch, changeApproval } from "../approval";
import { TabContext } from "../tab";
import { MergeCheckView, mergeCheckView } from "./mergeCheck";
import { Note, unsuccessful } from "./reports";

/** Memory keys of the commit check card (on the tab that shows it). */
const NOTE = "guard.note";
const PENDING = "guard.pending";
const APPROVAL_NOTE = "guard.approvalNote";

/** Which question an open confirmation bar of this card asks. */
export type GuardPending = "guard_install" | "guard_remove";

/** A write of this card: a confirmed change, or the one-click repair of an installed check. */
export type GuardWrite = GuardPending | "guard_repair";

/** What a confirm or one-click button of this card carries back. */
export type GuardConfirm = { kind: "approve"; name: string; allow: boolean } | { kind: GuardPending };

/** The card's view model. */
export interface CommitCheckView {
  state: "loading" | "unknown" | "installed" | "absent";
  /** What would stop the button (the preview's refusals first: they are what a click would meet). */
  refused: Refusal[];
  /** Why the installed check needs repair (the card shows it with Repair Commit Check), or null. */
  stale: Refusal | null;
  /** The lines a click would write or remove, and the file. */
  preview: GuardStatus["preview"];
  /** The last click's outcome. */
  note: Note | null;
  /** The question the open bar asks, so the screen puts it in this card. */
  pending: GuardPending | null;
  /** The one-click Allow Changes button shown when a refusal is only about the missing approval. */
  approvalSwitch: ApprovalSwitch | null;
  approvalNote: Note | null;
  /**
   * Check Before Every Merge (guard.v1 --target merge): a control of this card (mergeCheck.ts). Its refusals carry
   * their fix here too: no_commit_check offers Add Commit Check, and the commit check's merge_uses_it refusal offers
   * Remove Merge Check.
   */
  merge: MergeCheckView;
}

/** The reports check's data: this run's, else the last good one, so a failed recheck hides nothing. */
function reportsData(ctx: TabContext): ReportsData | null {
  const result = ctx.check<ReportsData>("reports");
  return result?.data || result?.lastGood?.data || null;
}

/** The card's view model from the reports check. */
export function commitCheckView(ctx: TabContext): CommitCheckView {
  const note = (ctx.memory[NOTE] as Note | undefined) || null;
  const data = reportsData(ctx);
  const base = { refused: [] as Refusal[], stale: null, preview: null, note, pending: (ctx.memory[PENDING] as GuardPending | undefined) || null,
    approvalSwitch: approvalSwitch(ctx, (allow, name): GuardConfirm => ({ kind: "approve", name, allow })),
    approvalNote: (ctx.memory[APPROVAL_NOTE] as Note | undefined) || null, merge: mergeCheckView(ctx) };
  if (!data) {
    // No answer yet ("loading"), or the whole check failed ("unknown", fixed by Check Again in the card).
    return { ...base, state: ctx.check("reports") ? "unknown" : "loading" };
  }
  const guard = data.guard;
  if (!guard) {
    return { ...base, state: "unknown" };
  }
  // The preview's refusals are what would stop the button, so they are shown before any click.
  const refused = data.guardChange?.refused.length ? data.guardChange.refused : guard.refused;
  return { ...base, state: guard.installed ? "installed" : "absent", refused, stale: guard.stale || null,
    preview: data.guardChange?.preview || null };
}

/** Ask before the commit check is added or removed, naming the file that changes. */
export function askGuard(ctx: TabContext, action: "install" | "remove", anchor?: string): void {
  const change = reportsData(ctx)?.guardChange;
  // The preview on screen must be the one for this action and must not be refused; otherwise read again.
  if (!change?.preview || change.preview.action !== action || change.refused.length) {
    ctx.requestCheck("reports", "commit check changed");
    ctx.refresh();
    return;
  }
  const kind: GuardPending = action === "install" ? "guard_install" : "guard_remove";
  ctx.memory[PENDING] = kind;
  ctx.memory[NOTE] = null;
  const file = change.preview.file;
  // Owner ruling: adding or removing the hook is reversible (the opposite button restores it), so the click acts.
  ctx.askConfirm(action === "install"
    ? { text: ctx.t("Add the commit check to {file}?", { file }), action: ctx.t("Add Commit Check"), data: { kind }, anchor, direct: true }
    : { text: ctx.t("Remove the commit check from {file}?", { file }), action: ctx.t("Remove Commit Check"), data: { kind }, anchor, direct: true });
}

/** The confirmed change or the repair: one run that writes the project's hook files, then a fresh look. */
export async function writeGuard(ctx: TabContext, kind: GuardWrite): Promise<void> {
  ctx.memory[PENDING] = null;
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  // A repair is an install over an installed check: install rewrites the script and records the tool again.
  const action = kind === "guard_remove" ? "remove" : "install";
  const done = kind === "guard_repair" ? "repaired" : action === "install" ? "installed" : "removed";
  const out = await ctx.run({
    label: kind === "guard_repair" ? ctx.t("Repairing the commit check")
      : action === "install" ? ctx.t("Adding the commit check") : ctx.t("Removing the commit check"),
    // The commit check touches no translation file.
    script: "translate", writesProject: true, writesLocales: [], log: "always",
    args: ["guard", ctx.project.folder, action, "--json"],
  });
  const refused = (out.json as { refused?: Refusal[] } | null)?.refused;
  // A refusal exits 1 with its reasons; only a clean exit with none counts as done.
  ctx.memory[NOTE] = out.ok && !refused?.length ? { code: done } : unsuccessful(out, ctx);
  ctx.requestCheck("reports", "commit check written");
  ctx.refresh();
}

/** The card's question was answered some other way (Cancel, another bar): forget which one it was. */
export function forgetGuardQuestion(ctx: TabContext): void {
  ctx.memory[PENDING] = null;
}

/**
 * Allow Changes behind the inline one-click button. Success adds no note (the switch shows the new state);
 * a refusal keeps the tool's reason and its log beside the button.
 */
export async function approveForGuard(ctx: TabContext, name: string, allow: boolean): Promise<void> {
  ctx.memory[APPROVAL_NOTE] = null;
  ctx.refresh();
  const result = await changeApproval(ctx, name, allow);
  ctx.memory[APPROVAL_NOTE] = result.ok ? null
    : { code: "failed", text: result.line, ...(result.log ? { logRef: ctx.ref(result.log) } : {}) } satisfies Note;
  // A refusal that was only about the missing approval goes away on the next read.
  ctx.requestCheck("reports", "changes allowed");
  ctx.refresh();
}

/** An op is not a click, so it never changes the approval; the note says why instead of a dead button. */
export function approvalByOp(ctx: TabContext): void {
  ctx.memory[APPROVAL_NOTE] = { code: "failed", text: approvalOpLine(ctx) } satisfies Note;
  ctx.refresh();
}
