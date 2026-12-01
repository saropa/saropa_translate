/*
 * The background helper's Start / Stop click, shared by the Translate tab and the Settings tab (developer
 * helper group) so both give the same outcome lines and refresh the same status check. One copy keeps the
 * plain-language failure lines identical on both screens.
 */
import { HelperControl } from "../../services/helper";
import { TabContext } from "../tab";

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
