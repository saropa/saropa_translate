/*
 * Whether the tool may write the open project, shared by every tab that offers a write
 * (Overview, Translate, Problems, Review).
 *
 * Why one place: a tab that does not know offers a button the tool then refuses
 * (hub.write.approval). Instead the tab says so first and offers Allow Changes. The answer comes
 * from the Review check, which reads the tool's project list after every project check.
 *
 * No vscode import.
 */
import * as path from "path";

import { CheckResult, ProjectCheck } from "../checks/types";
import { RunOutcome } from "./runService";
import { TabContext } from "./tab";
import { ReviewCheck, approveProjectArgs, revokeProjectArgs } from "./tabs/reviewModel";

/**
 * "needed": not allowed yet, and Allow Changes fixes it. "read_only": the tool never writes this
 * project, so there is nothing to allow. "ok_or_unknown": allowed, or not known; the write runs and
 * the tool, the last judge, answers.
 */
export type ApprovalState = "needed" | "read_only" | "ok_or_unknown";

/** True when *file* is *folder* or inside it (case-insensitive, as Windows paths are). */
export function isInside(file: string, folder: string): boolean {
  const rel = path.relative(path.resolve(folder).toLowerCase(), path.resolve(file).toLowerCase());
  // An empty relative path is the folder itself; one starting with ".." or on another drive is outside.
  return rel === "" || (!rel.startsWith("..") && !path.isAbsolute(rel));
}

/** The Review check's data, or its last good data when the newest run failed; null before any. */
function reviewData(ctx: TabContext): ReviewCheck | null {
  const review: CheckResult<ReviewCheck> | null = ctx.check<ReviewCheck>("review");
  // No result yet: nothing is known.
  if (!review) {
    return null;
  }
  return review.ok ? review.data : review.lastGood?.data || null;
}

/** What a successful Allow/Disallow click recorded, until a newer Review result replaces the one it was made against. */
interface ApprovalOverride {
  allowed: boolean;
  /** The Review result object in place when the click succeeded; a different object means the re-audit answered. */
  basis: unknown;
}

/**
 * The approval as the screen should show it now: the click's own success while the Review re-audit is
 * still running, else what the Review check says.
 *
 * Fix (owner report): the card kept saying "not approved" (and Allow Changes) until the whole re-audit
 * finished, so a successful click looked like it did nothing. The tool already wrote the permission
 * when the run succeeded, so the screen flips at once; the next Review result is the authority and
 * drops this override.
 */
function approvedNow(ctx: TabContext): boolean | null | undefined {
  const o = ctx.memory.approvalOverride as ApprovalOverride | undefined;
  if (o) {
    // Same Review result as at the click: the re-audit has not answered yet, so the click's word stands.
    if (ctx.check<ReviewCheck>("review") === o.basis) {
      return o.allowed;
    }
    // A newer result arrived: it is the truth now, so the shortcut is retired.
    delete ctx.memory.approvalOverride;
  }
  return reviewData(ctx)?.approval?.approved;
}

/** The write approval of the open project, as far as the last Review check (or a just-finished click) knows. */
export function approvalState(ctx: TabContext): ApprovalState {
  const data = reviewData(ctx);
  // Only a known "not allowed" blocks. The field is read with care: a result may not carry it.
  if (approvedNow(ctx) !== false || !data) {
    return "ok_or_unknown";
  }
  // A read-only project can never be allowed, so Allow Changes would be a dead end. The Review check
  // sends such a project's exports to the tool's folder, outside the project: that is the sign.
  const folder = ctx.project?.folder;
  if (folder && data.exportFolder && !isInside(data.exportFolder, folder)) {
    return "read_only";
  }
  return "needed";
}

/** The registered name an approval is recorded under, or null when the folder is not known to the tool. */
export function approvalName(ctx: TabContext): string | null {
  const listed = reviewData(ctx)?.approval?.name;
  if (listed) {
    return listed;
  }
  // The project check registers the open folder, so its name serves when the list gave none.
  const result = ctx.check<ProjectCheck>("project");
  const check = result ? (result.ok ? result.data : result.lastGood?.data || null) : null;
  return check?.project?.registered ? check.project.name : null;
}

/**
 * The one line that says why a write did not start. `where` says where the Allow Changes button is
 * drawn for this line: "top" (the tab's approval line at the top: Overview, Translate, Review) or
 * "here" (the button sits on the same line, as on the Problems notice).
 */
export function approvalRefusal(ctx: TabContext, state: Exclude<ApprovalState, "ok_or_unknown">,
  where: "top" | "here" = "top"): string {
  // A read-only project has no way forward to name; callers draw that line as neutral information.
  if (state === "read_only") {
    return ctx.t("Saropa Translate never changes this project.");
  }
  // Fix (UI guide 7.11): "Use Allow Changes first" named the button but not where it was, so a line far
  // from the button read as a warning with no fix. Each variant now says exactly where to press.
  return where === "here"
    ? ctx.t("Changes to this project are not approved yet. Press Allow Changes on this line first.")
    : ctx.t("Changes to this project are not approved yet. Press Allow Changes at the top of this tab first.");
}

/**
 * The one-click Allow Changes / Disallow Changes button of a tab: `allowed` says which of the two the
 * screen shows, `token` is what its click sends back (TabContext.oneClick).
 */
export interface ApprovalSwitch {
  allowed: boolean;
  token: string;
  /** Present (true) while this button's click is being acted on: the screen shows it waiting. */
  busy?: true;
  /** Present (true) after a click arrived with an outdated token: the screen says nothing changed. */
  stale?: true;
}

/** The one-click key of a tab's approval button; the developer list keys each project by name. */
export function approvalKey(name?: string): string {
  return name ? `approval:${name}` : "approval";
}

/**
 * The extras of a one-click approval button (TabContext.oneClickStatus), only the ones that apply, so
 * a plain switch stays {allowed, token}.
 */
export function oneClickExtras(ctx: TabContext, key: string): { busy?: true; stale?: true } {
  const status = ctx.oneClickStatus ? ctx.oneClickStatus(key) : { busy: false, stale: false };
  return { ...(status.busy ? { busy: true as const } : {}), ...(status.stale ? { stale: true as const } : {}) };
}

/**
 * The line a tab shows after a click on an outdated approval button: nothing changed. `label` is the
 * button's label now (approvalLabel), so the person knows what a new click would do; without it the
 * line only says to check the button.
 */
export function approvalStaleLine(ctx: TabContext, label?: string | null): string {
  return label
    ? ctx.t("The screen was out of date, so nothing changed. The button now says {label}.", { label })
    : ctx.t("The screen was out of date, so nothing changed. Check the button and click again.");
}

/**
 * The approval button's label as the screen shows it, for the stale line. Kept in step by hand with
 * dashboard/strings kit.approval.button and settings.dev.approve / revoke: the screen draws the button,
 * the extension writes the line about it. Since plan 5.1 (item 4) the tab headers draw no Disallow
 * Changes button; the allowed label here is only named by a stale click line.
 */
export function approvalLabel(ctx: TabContext, allowed: boolean, developerList = false): string {
  // Not allowed: the button allows. Allowed: it takes the approval back (worded per screen).
  if (!allowed) {
    return ctx.t("Allow Changes");
  }
  return developerList ? ctx.t("Stop Allowing Changes") : ctx.t("Disallow Changes");
}

/**
 * The line for an Allow Changes click that came as a plain op (no one-click token): the screen showed
 * the button without a token, so the click must still say something. The usual cause is a folder the
 * tool does not know yet (no registered name, so no token).
 *
 * Fix (review): such a click only redrew the tab, so the button looked dead.
 */
export function approvalOpLine(ctx: TabContext): string {
  return approvalName(ctx)
    ? approvalStaleLine(ctx)
    : ctx.t("This folder is not known to the tool yet. Open Overview once, then try again.");
}

/**
 * The approval button the tab shows now, or null when there is none: the approval is not known, the
 * project is read-only (nothing can be allowed), the folder is not registered, or the host cannot
 * issue one-click tokens. `data` builds what the tab's confirm() gets back for each direction, in the
 * tab's own shape, so each tab keeps one confirm handler.
 *
 * Fix (owner report): Allow Changes took two clicks, because its first click only opened an inline
 * confirm bar whose button carried the same label. The owner ruled both directions one click each,
 * so the button itself carries a host-issued token and its first click is the act.
 */
export function approvalSwitch(ctx: TabContext, data: (allow: boolean, name: string) => unknown): ApprovalSwitch | null {
  const approved = approvedNow(ctx);
  // Unknown (no Review result yet, or it could not tell): no button rather than a wrong one.
  if (approved !== true && approved !== false) {
    return null;
  }
  // Not allowed and read-only: nothing can be allowed; the read-only sentence shows instead.
  if (approved === false && approvalState(ctx) !== "needed") {
    return null;
  }
  const name = approvalName(ctx);
  // Only a registered project has an approval to record or take back.
  if (!name || !ctx.oneClick) {
    return null;
  }
  // The click asks for the other state than the one shown.
  const allow = !approved;
  const key = approvalKey();
  return { allowed: approved, token: ctx.oneClick(key, data(allow, name)), ...oneClickExtras(ctx, key) };
}

/** The visible outcome of an approval change: green with the new state, or red with the tool's reason. */
export interface ApprovalResult {
  ok: boolean;
  line: string;
  /** The log file of a failure, for the result line's Open Log. */
  log: string | null;
}

/**
 * Record the approval, or take it back (call only from the click: confirm() with ctx.clicked, which
 * is the owner's yes, O1), then read the approval again. `run` lets a tab wrap the run in its own busy
 * marks. The run bar shows the spinner while it runs and steps aside after it (resultInTab): the
 * tab's line is the one place the result is said, with the tool's own reason on a refusal.
 */
export async function changeApproval(ctx: TabContext, name: string, allow: boolean,
                                     run: TabContext["run"] = (request) => ctx.run(request)): Promise<ApprovalResult> {
  const outcome: RunOutcome = await run({
    label: allow ? ctx.t("Allowing changes to {name}", { name }) : ctx.t("Disallowing changes to {name}", { name }),
    script: "translate", args: allow ? approveProjectArgs(name) : revokeProjectArgs(name), log: "onFailure",
    resultInTab: true,
  });
  // On success the screen flips now (approvedNow); the re-audit below only confirms it.
  if (outcome.ok) {
    ctx.memory.approvalOverride = { allowed: allow, basis: ctx.check<ReviewCheck>("review") } satisfies ApprovalOverride;
  }
  // Asked for after a failure too: the tab must show what the tool says now.
  ctx.requestCheck("review", allow ? "changes allowed" : "changes disallowed");
  if (outcome.ok) {
    return { ok: true, log: null,
      line: allow ? ctx.t("Changes to {name} are allowed.", { name }) : ctx.t("Changes to {name} are no longer allowed.", { name }) };
  }
  // Fix: a refusal showed only "The run did not finish", twice. The tool's own reason line (such as
  // the agent-session refusal naming its variable) says why; the generic summary is the fallback.
  return { ok: false, line: outcome.message || outcome.summary, log: outcome.log };
}
