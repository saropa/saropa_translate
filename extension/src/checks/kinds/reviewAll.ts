/*
 * Check kind "review_all": Run > Review with "Every project" chosen (developer only). It runs only once that choice is
 * made (no tab lists it under `checks`), so one project stays the default cost.
 *
 * Two read-only calls: `levels list --all-projects` (the list itself; its failure fails the check,
 * because one unreadable project stops the command) and `levels preview --all-projects` (the "Fails a
 * newer check" chip; its failure leaves that chip empty and the screen says so).
 */
import { EveryCheck, levelsAllArgs, parseLevels, parsePreview, previewArgs } from "../../screens/tabs/reviewModel";
import { CheckContext, CheckDefinition, CheckFailed } from "../types";
import { failLine, output } from "./review";

/** As for the one-project list: older than this is read again when it is asked for. */
const MAX_AGE_MS = 5 * 60 * 1000;

/** Read both parts. */
async function run(ctx: CheckContext): Promise<EveryCheck> {
  ctx.step?.({ id: "review_all_levels", index: 1, total: 2 });
  ctx.progress({ step: "review_all_levels", label: "Reading every project", done: 0, total: 2 });
  const l = await ctx.cli(levelsAllArgs());
  const levels = l.code === 0 ? parseLevels(l.json ?? l.stdout) : null;
  if (!levels) {
    throw new CheckFailed(failLine("list of every project", l), output(l));
  }
  ctx.step?.({ id: "review_all_stricter", index: 2, total: 2 });
  ctx.progress({ step: "review_all_stricter", label: "Checking every project against newer checks", done: 1, total: 2 });
  const s = await ctx.cli(previewArgs(null));
  // Exit 1 means "some texts fail": the list is still there.
  const stricter = s.code === 0 || s.code === 1 ? parsePreview(s.json ?? s.stdout) : null;
  return { levels, stricter };
}

export const kind: CheckDefinition<EveryCheck> = {
  kind: "review_all",
  run,
  triggers: { maxAgeMs: MAX_AGE_MS },
};
