/*
 * "Check Before Every Publish" (guard.v1 --target publish, findings surfacing item 6): the same check the commit
 * runs, added to one of the project's publish steps, shown on Translate > Finish under Check Before Every Commit.
 *
 * The check kind "reports" reads the publish check's state and the preview of the change a click would make
 * (checks/kinds/reports.ts), for the step chosen here. A check cannot read a tab's memory, so the chosen step
 * lives in this module per project folder (like the release check's ticks, gateOptions.ts): the tab writes it
 * on a pick and asks for a recheck; the kind reads it when it runs.
 *
 * The card asks in an inline bar that names the file and shows the lines, and runs
 * `guard <folder> install|remove --target publish --step ID --json` after the confirm click. A step this tool
 * cannot change safely shows the one line to add by hand instead of a button.
 *
 * Memory keys are prefixed with "publish." so they never collide with the Finish tab's own keys.
 *
 * No vscode import.
 */
import { GuardStatus, Refusal, ReportsData } from "../../checks/types";
import { TabContext } from "../tab";
import { Note, unsuccessful } from "./reports";

/** Memory keys of the publish check card (on the tab that shows it). */
const NOTE = "publish.note";
const PENDING = "publish.pending";

/** Which question an open confirmation bar of this card asks. */
export type PublishPending = "publish_install" | "publish_remove";

/** The chosen step per project folder; absent: the tool's default (the first found). */
const chosen = new Map<string, string>();

/** The step chosen for a project, or null for the tool's default. */
export function publishStepOf(folder: string): string | null {
  return chosen.get(folder) ?? null;
}

/** Remember the step for a project (null goes back to the default). */
export function setPublishStep(folder: string, step: string | null): void {
  if (step) {
    chosen.set(folder, step);
  } else {
    chosen.delete(folder);
  }
}

/** The guard arguments of the publish target for a project and its chosen step. */
export function publishArgs(folder: string, action: "status" | "install" | "remove", preview = false): string[] {
  const step = publishStepOf(folder);
  return ["guard", folder, action, "--target", "publish", ...(step ? ["--step", step] : []), ...(preview ? ["--preview"] : []), "--json"];
}

/** One publish step as the card lists it. */
export interface PublishStepView {
  id: string;
  file: string;
  /** False for a step this tool cannot change (its line is added by hand). */
  supported: boolean;
  installed: boolean;
}

/** The card's view model. */
export interface PublishCheckView {
  state: "loading" | "unknown" | "none" | "installed" | "absent";
  /** The steps found, for the picker (shown only when there are two or more). */
  steps: PublishStepView[];
  /** The step the card is about. */
  step: string | null;
  refused: Refusal[];
  /** The lines a click would write or remove, or the one line to add by hand (`byHand`). */
  preview: { action: "install" | "remove"; file: string; lines: string[]; byHand: boolean } | null;
  note: Note | null;
  pending: PublishPending | null;
}

/** The reports check's data: this run's, else the last good one, so a failed recheck hides nothing. */
function reportsData(ctx: TabContext): ReportsData | null {
  const result = ctx.check<ReportsData>("reports");
  return result?.data || result?.lastGood?.data || null;
}

/** The card's view model from the reports check. */
export function publishCheckView(ctx: TabContext): PublishCheckView {
  const note = (ctx.memory[NOTE] as Note | undefined) || null;
  const base = { steps: [] as PublishStepView[], step: null, refused: [] as Refusal[], preview: null, note,
    pending: (ctx.memory[PENDING] as PublishPending | undefined) || null };
  const data = reportsData(ctx);
  if (!data) {
    return { ...base, state: ctx.check("reports") ? "unknown" : "loading" };
  }
  const status = data.publish;
  // An older tool has no publish target: its answer is not a publish document, so the card says it cannot tell.
  if (!status || status.target !== "publish") {
    return { ...base, state: "unknown" };
  }
  const steps = (status.steps || []).map((s) => ({ id: s.id, file: s.file, supported: s.supported, installed: s.installed }));
  const change = data.publishChange;
  // The preview's refusals are what would stop the button, so they are shown before any click.
  const refused = change?.refused.length ? change.refused : status.refused;
  const preview = change?.preview ? { action: change.preview.action, file: change.preview.file, lines: change.preview.lines,
    byHand: !!change.preview.by_hand } : null;
  // No publish step at all: one plain line, no button (nothing to add the check to).
  if (!steps.length) {
    return { ...base, state: "none" };
  }
  return { ...base, state: status.installed ? "installed" : "absent", steps, step: status.step ?? null, refused, preview };
}

/** The picker chose another step: remember it and read the check again for that step. */
export function pickPublishStep(ctx: TabContext, step: unknown): void {
  const view = publishCheckView(ctx);
  // Only a step the tool listed is kept; anything else is ignored (a stale or forged choice).
  if (!ctx.project || typeof step !== "string" || !view.steps.some((s) => s.id === step)) {
    ctx.refresh();
    return;
  }
  setPublishStep(ctx.project.folder, step);
  ctx.memory[NOTE] = null;
  ctx.requestCheck("reports", "publish step picked");
  ctx.refresh();
}

/** Ask before the publish check is added or removed, naming the file that changes. */
export function askPublish(ctx: TabContext, action: "install" | "remove", anchor?: string): void {
  const change = reportsData(ctx)?.publishChange;
  // The preview on screen must be for this action, writable and not refused; otherwise read again.
  if (!change?.preview || change.preview.action !== action || change.preview.by_hand || change.refused.length) {
    ctx.requestCheck("reports", "publish check changed");
    ctx.refresh();
    return;
  }
  const kind: PublishPending = action === "install" ? "publish_install" : "publish_remove";
  ctx.memory[PENDING] = kind;
  ctx.memory[NOTE] = null;
  const file = change.preview.file;
  // Owner ruling: adding or removing the publish step is reversible (the opposite button restores it), so the click acts.
  ctx.askConfirm(action === "install"
    ? { text: ctx.t("Add the publish check to {file}?", { file }), action: ctx.t("Add Publish Check"), data: { kind }, anchor, direct: true }
    : { text: ctx.t("Remove the publish check from {file}?", { file }), action: ctx.t("Remove Publish Check"), data: { kind }, anchor, direct: true });
}

/** The confirmed change: one run that writes the project's publish step, then a fresh look. */
export async function writePublish(ctx: TabContext, kind: PublishPending): Promise<void> {
  ctx.memory[PENDING] = null;
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  const action = kind === "publish_remove" ? "remove" : "install";
  const out = await ctx.run({
    label: action === "install" ? ctx.t("Adding the publish check") : ctx.t("Removing the publish check"),
    // The publish check touches no translation file.
    script: "translate", writesProject: true, writesLocales: [], log: "always",
    args: publishArgs(ctx.project.folder, action),
  });
  const refused = (out.json as { refused?: Refusal[] } | null)?.refused;
  // A refusal exits 1 with its reasons; only a clean exit with none counts as done.
  ctx.memory[NOTE] = out.ok && !refused?.length ? { code: action === "install" ? "installed" : "removed" } : unsuccessful(out, ctx);
  ctx.requestCheck("reports", "publish check written");
  ctx.refresh();
}

/** The card's question was answered some other way (Cancel, another bar): forget which one it was. */
export function forgetPublishQuestion(ctx: TabContext): void {
  ctx.memory[PENDING] = null;
}

/** The status document's publish fields, typed for the kind (absent from an older tool). */
export type PublishStatus = GuardStatus;
