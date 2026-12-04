/*
 * The background helper's Start / Stop click and its card's data, shared by the Translate tab and the Settings
 * tab ("Background and idle runs", UI plan 4.3) so both give the same outcome lines and refresh the same status
 * check. One copy keeps the plain-language failure lines identical on both screens.
 */
import { PcData } from "../../checks/kinds/pc";
import { CheckResult } from "../../checks/types";
import { HelperControl } from "../../services/helper";
import { TabContext } from "../tab";

/** The helper card's data, the same on every tab that draws it (Translate, and Settings > Background and idle runs). */
export interface HelperView {
  /** True when this window can start the helper (the host gave a starter). */
  canStart: boolean;
  /** Running now, stopped, or null before the first PC check answered. */
  running: boolean | null;
  /** True when this window started the helper, so only this window may stop it. */
  ownedHere: boolean;
  busy: boolean;
  notice: string;
}

/**
 * The helper card's data: the last PC check, and whether this window started the helper. One builder for both
 * tabs (moved here from translate.ts with UI plan item 6b), so the card says the same thing wherever it is drawn.
 */
export function helperView(ctx: TabContext): HelperView {
  const result: CheckResult<PcData> | null = ctx.check<PcData>("pc");
  // The newest PC data, or the last good one kept beside a failed check.
  const pc = result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null;
  const owned = !!ctx.helper?.owned();
  // The window's own child counts as running at once; the status check catches up a moment later.
  const known = pc ? !!pc.helper?.running : null;
  return { canStart: !!ctx.helper, running: owned ? true : known, ownedHere: owned,
    busy: !!ctx.memory.helperBusy, notice: (ctx.memory.helperNotice as string | undefined) || "" };
}

/**
 * Start or stop the background helper from its own click. Neither sets the owner go-ahead: Start only
 * builds and launches `daemon serve`, and the helper asks for the go-ahead itself before a model job.
 * The result is always on the card: a failure line, or the state after the status check catches up.
 * The busy flag and notice live in the calling tab's own memory (ctx.memory.helperBusy/helperNotice).
 */
export async function helperClick(ctx: TabContext, start: boolean): Promise<void> {
  const helper: HelperControl | undefined = ctx.helper;
  if (!helper) {
    // A host without a starter: say so instead of a dead click.
    ctx.memory.helperNotice = ctx.t("The background helper cannot be started from here.");
    ctx.refresh();
    return;
  }
  ctx.memory.helperBusy = true;
  ctx.memory.helperNotice = "";
  ctx.refresh();
  const outcome = start ? await helper.start() : await helper.stop();
  ctx.memory.helperBusy = false;
  // The starter answers with a code; each plain line is a literal here so the language bundle holds it.
  ctx.memory.helperNotice = outcome.why === "no_tool" ? ctx.t("The Saropa Translate tool files are not on this PC.")
    : outcome.why === "not_started" ? ctx.t("The background helper could not be started. Check that Python is installed.")
    : outcome.why === "elsewhere" ? ctx.t("This helper was started somewhere else. Stop it there.") : "";
  // The helper's own status decides what the card says next.
  ctx.requestCheck("pc", start ? "helper started" : "helper stopped");
  ctx.refresh();
}
