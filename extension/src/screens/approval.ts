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
import { ReviewCheck, approveProjectArgs } from "./tabs/reviewModel";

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

/** The write approval of the open project, as far as the last Review check knows. */
export function approvalState(ctx: TabContext): ApprovalState {
  const data = reviewData(ctx);
  // Only a known "not allowed" blocks. The field is read with care: a result may not carry it.
  if (data?.approval?.approved !== false) {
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

/** The one line that says why a write did not start. */
export function approvalRefusal(ctx: TabContext, state: Exclude<ApprovalState, "ok_or_unknown">): string {
  // A read-only project has no way forward to name; the other state names the button that fixes it.
  return state === "read_only"
    ? ctx.t("Saropa Translate never changes this project.")
    : ctx.t("Changes to this project are not approved yet. Use Allow Changes first.");
}

/** The inline question behind every Allow Changes button, and its confirm label. */
export function approvalQuestion(ctx: TabContext, name: string): { text: string; action: string } {
  return {
    text: ctx.t("Allow Saropa Translate to change the translation files of {name}? Every change keeps a backup.", { name }),
    action: ctx.t("Allow Changes"),
  };
}

/**
 * Record the approval (call only from the confirm click: that click is the owner's yes, O1), then
 * read the approval again. `run` lets a tab wrap the run in its own busy marks.
 */
export async function approveProject(ctx: TabContext, name: string,
                                     run: TabContext["run"] = (request) => ctx.run(request)): Promise<RunOutcome> {
  const outcome = await run({ label: ctx.t("Approving changes to {name}", { name }), script: "translate",
    args: approveProjectArgs(name), log: "onFailure" });
  // Asked for after a failure too: the tab must show what the tool says now.
  ctx.requestCheck("review", "changes allowed");
  return outcome;
}
