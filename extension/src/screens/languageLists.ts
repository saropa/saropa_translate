/*
 * Fix and Translate (owner report: "I don't know what to do with this warning"): the one click for languages a run left
 * out because the project keeps a language list in a shape the tool cannot change.
 *
 * The tool settles which lists it keeps (`projconf change --op set-locale-lists --value auto`, backed up) and saves the
 * answer to the project's settings; the caller then translates the left-out languages. The person never edits a
 * settings file. Used by Translate > Activity (a helper job's row) and the Translate home (a run's notice).
 *
 * No vscode import: used by controllers and their tests.
 */
import { approvalRefusal, approvalState } from "./approval";
import { TabContext } from "./tab";
import type { ProjectConfigChange } from "../checks/types";

/** What settling the lists did: `line` and `log` only when it failed; `stopped` when the person stopped it. */
export interface SettleResult {
  ok: boolean;
  stopped?: boolean;
  line?: string;
  log?: string | null;
}

/** Settle the open project's language lists and save the answer. Nothing to settle any more counts as done. */
export async function settleLanguageLists(ctx: TabContext): Promise<SettleResult> {
  const folder = ctx.project?.folder;
  if (!folder) {
    return { ok: false, line: ctx.t("Open the project's folder first, then press Fix and Translate again.") };
  }
  // A write like any other: the approval is checked at the click, and the line says what to press instead.
  const approval = approvalState(ctx);
  if (approval !== "ok_or_unknown") {
    return { ok: false, line: approvalRefusal(ctx, approval) };
  }
  const label = ctx.t("Fixing the language lists");
  const changed = await ctx.run({ label, script: "translate",
    args: ["projconf", folder, "change", "--op", "set-locale-lists", "--value", "auto", "--json"], log: "onFailure", resultInTab: true });
  const change = changed.json as ProjectConfigChange | null;
  const failed = (out: typeof changed, reason?: string): SettleResult => out.reason === "cancel" ? { ok: false, stopped: true }
    : { ok: false, line: reason || out.summary || ctx.t("The language lists could not be fixed. Open [the log](log:last), then try again."), log: out.log };
  if (!changed.ok || change?.refused?.length) {
    return failed(changed, change?.refused?.[0]?.reason);
  }
  // A project with its own settings file runs on that file, so the answer must be in it before the languages start.
  if (change?.applied && change.needs_save) {
    const saved = await ctx.run({ label, script: "translate", args: ["projconf", folder, "save", "--apply", "--json"],
      log: "onFailure", resultInTab: true });
    const refused = (saved.json as { refused?: { reason: string }[] } | null)?.refused;
    if (!saved.ok || refused?.length) {
      return failed(saved, refused?.[0]?.reason);
    }
  }
  ctx.requestCheck("projconf", "language lists fixed");
  ctx.requestCheck("project", "language lists fixed");
  return { ok: true };
}
