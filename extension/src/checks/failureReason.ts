/*
 * The one place a check kind that reads a CLI answer words WHY the answer was unusable.
 *
 * Fix (bugs/check_problems_tab_timeout.md section 2): the failed-translations and handover kinds threw one fixed
 * sentence ("The failed translations report could not be made.") for every failure, so a timeout, a crash and a
 * non-JSON answer looked the same and the card repeated that sentence inside its own "could not be made: {reason}"
 * frame. The line made here names the cause: it says what failed, why, and what to do, and it is a reason that stands
 * alone (the dashboard no longer wraps it).
 *
 * No vscode import (errorReport and hubCrash are plain modules), so each branch has a unit test.
 */
import { t } from "../errorReport";
import { crashFromValue, crashText } from "../hubCrash";
import type { CliResult } from "./types";

/**
 * The failure line for a CLI answer that was not the document a kind expected.
 * `subject` is the kind's own noun phrase, already translated ("The failed translations report"): it starts the line.
 */
export function failureLine(out: CliResult, subject: string): string {
  // The child never ran to its end: the time limit, a start failure or a Stop each have their own cause and fix.
  if (out.reason === "timeout" || out.cause?.code === "timeout") {
    return t("{subject} could not be made because the check took too long and was stopped. Press Refresh to try again; open the log to see the step it stopped in.", { subject });
  }
  if (out.reason === "spawn" || out.cause?.code === "python_missing") {
    return t("{subject} could not be made because the helper program did not start. Check the Python path in Setup, then press Refresh.", { subject });
  }
  if (out.reason === "cancel") {
    return t("{subject} was not made because the check was stopped. Press Refresh to run it again.", { subject });
  }
  // The hub's crash envelope carries its own what / why / what to do: those words are the reason.
  const crash = crashFromValue(out.json);
  if (crash) {
    return crashText(crash);
  }
  // A cause the tool named with a detail line of its own (an unknown cause carries the last error line).
  const detail = out.cause?.facts?.detail;
  if (typeof detail === "string" && detail.trim()) {
    return t("{subject} could not be made because the tool said: \"{detail}\". Press Refresh to try again; open the log if it repeats.", { subject, detail: detail.trim().replace(/[.!?]+$/, "") });
  }
  // An exit with no usable document: the tool answered with nothing, or with text this version does not know.
  return t("{subject} could not be made because the tool gave no usable answer. Press Refresh to try again; open the log if it repeats.", { subject });
}
