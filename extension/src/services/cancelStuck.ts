/*
 * "Cancel This Job", the status menu's first entry while the background helper says the job it waits on
 * cannot start (daemon.wait, judged in daemon/waits.py). It cancels exactly that job with
 * jobs.cancel_stuck, which the helper carries out only if the job still cannot start, and confirms like
 * Cancel a job: the job is picked from a quick pick (here
 * of that one job), and Escape changes nothing. So Enter on the status menu alone never cancels.
 *
 * No vscode import: the status read and the action are injected, so the tests use fakes and no real
 * helper or job is touched.
 */
import { BridgeAnswer } from "../bridge";
import { Action, HubError, JobRow, StatusDoc, Translate } from "../types";
import { isAgentRefusal } from "../pageGate";
import { brokenRequestText, isBrokenRequest } from "./helperFailure";

/** Job states that never change again (daemon/status.py FINAL_STATES). */
export const FINAL_JOB_STATES: ReadonlySet<string> = new Set(["done", "failed", "stopped"]);

/**
 * The ways a wait ends (status.py WAIT_ENDS) that mean this one job cannot start as things stand.
 * Repairs that concern the PC or the helper (a failing reading, no engine) are not about the job.
 */
export const CANNOT_START: ReadonlySet<string> = new Set(["cancel_job", "agent_access", "memory_never"]);

/** The open job the helper says cannot start, or null: nothing waits, another kind of wait, or no such job. */
export function stuckJob(doc: StatusDoc | null): JobRow | null {
  const wait = doc?.daemon.state === "waiting" ? doc.daemon.wait : null;
  if (!wait || !CANNOT_START.has(wait.ends)) {
    return null;
  }
  const jobs = Array.isArray(doc!.jobs) ? doc!.jobs : [];
  // By id, never by position: the head of the queue can differ from the job the helper judged.
  return jobs.find((j) => j.job_id === wait.job_id && !FINAL_JOB_STATES.has(j.state)) || null;
}

/** A job as a person tells it apart: its project and languages. */
export function jobName(job: JobRow): string {
  return `${job.project} (${(job.locales || []).join(", ")})`;
}

/** A job as a quick pick shows it: its name, then its state and count. Both cancel paths use this. */
export function jobPickItem(job: JobRow, t: Translate): { label: string; description: string; job: JobRow } {
  return { label: jobName(job), description: t("{state}, {done} of {total}", { state: job.state, done: job.done, total: job.total }), job };
}

/** What the click needs from the extension. */
export interface CancelDeps {
  /** Show the offered job to be picked; false when the person leaves without picking it. */
  choose(job: JobRow): Promise<boolean>;
  /** The helper's status read now; rejects when no helper answers. */
  status(): Promise<StatusDoc>;
  /** One action through the bridge; null when there is no bridge to send it. */
  act(action: Action): Promise<BridgeAnswer | null>;
  t: Translate;
}

/**
 * The one button a failure notice carries when its words tell the person to take a step the screen can perform
 * (style guide 7.15). Same shape as the screens' RunFix: `command` runs one of the commands a screen may run
 * (screens/protocol.ts SCREEN_COMMANDS), `tab` opens that tab.
 */
export interface OutcomeButton {
  label: string;
  command?: string;
  tab?: "settings";
}

/** The one visible result of a click. */
export interface CancelOutcome {
  severity: "info" | "warning" | "error";
  text: string;
  /** The button that performs the step the text names; absent when the text asks for nothing. */
  fix?: OutcomeButton;
}

/**
 * Cancel the job *offered* when the menu opened. Menu and pick can stay open for any length of time, so
 * the status is read after the pick: nothing is canceled when the job has ended, or when the helper no
 * longer says that same job cannot start (it was repaired, or another job is now the one waited on).
 */
export async function cancelStuckJob(offered: JobRow, deps: CancelDeps): Promise<CancelOutcome> {
  const { t } = deps;
  const jobId = offered.job_id;
  const gone: CancelOutcome = { severity: "warning", text: t("The background helper is not running. Nothing changed.") };
  // The same words as leaving Cancel a job's own pick.
  if (!(await deps.choose(offered))) {
    return { severity: "info", text: t("Cancelled; nothing changed.") };
  }
  let doc: StatusDoc;
  try {
    doc = await deps.status();
  } catch (err) {
    // Fix: a timed-out read is "offline" too, from a helper that is running but busy, so the words say only
    // that no answer came. A refused or unreadable answer is worded apart.
    return { severity: "warning", text: (err as HubError).code === "offline"
      ? t("The background helper did not answer. Nothing changed.")
      : t("The background helper's status could not be read. Nothing changed.") };
  }
  const job = (Array.isArray(doc.jobs) ? doc.jobs : []).find((j) => j.job_id === jobId);
  if (!job || FINAL_JOB_STATES.has(job.state)) {
    return { severity: "info", text: t("That job has already ended. Nothing changed.") };
  }
  if (stuckJob(doc)?.job_id !== jobId) {
    return { severity: "info", text: t("The helper no longer says that job cannot start. Nothing changed.") };
  }
  // The id is the one offered, so a queue that moves cancels no other job. The helper checks the condition
  // again as it cancels, so a repair made after the read above keeps the job.
  const answer = await deps.act({ kind: "jobs.cancel_stuck", job_id: jobId });
  if (!answer) {
    return gone;
  }
  if (answer.ok) {
    return { severity: "info", text: t("Canceled the job {job}.", { job: jobName(job) }) };
  }
  // A helper from before jobs.cancel_stuck refuses the kind. A plain cancel instead would drop the
  // condition, so nothing is canceled and the person is pointed at the control that asks nothing of it.
  if (answer.error?.problems?.some((p) => p.startsWith("kind: unknown action"))) {
    return { severity: "warning", text: t("This helper is older and cannot cancel safely. Nothing changed. Use Cancel a job.") };
  }
  return failureOutcome(answer, t);
}

/** What to say for an action the helper did not carry out; used by every job control. */
export function failureOutcome(answer: BridgeAnswer | null, t: Translate, logPlace = ""): CancelOutcome {
  const error = answer?.error;
  // Owner bug (a refusal shown as a banner with "Refresh status, then try again"): every step the words used to
  // name is now a button in the same notice, so the words say what failed and why, and the button does the rest.
  const checkAgain: OutcomeButton = { label: t("Check Again"), command: "saropaTranslate.refreshScreen" };
  // No answer at the send: the helper may have acted before the connection failed.
  if (error?.code === "offline") {
    return { severity: "warning", text: t("The background helper did not answer, so it is not known whether the job changed."),
      fix: checkAgain };
  }
  // A request the helper could not handle is not a refusal of the job: it is said with the request and the log.
  if (error && isBrokenRequest(error.code)) {
    return { severity: "error", text: brokenRequestText(error, logPlace, t), fix: { label: t("Open Settings"), tab: "settings" } };
  }
  // Fix: an empty problem list is still a list, so "Refused:" was shown with nothing after it.
  const why = error?.problems?.length ? error.problems.join("; ") : error?.code || error?.message || "";
  // The agent-session refusal is already a whole sentence (what failed, why, what to do): shown as it is, with the
  // button for the one place it names. Fix: it was wrapped as "refused this: <sentence>." and so ended in two periods.
  if (why && isAgentRefusal(why)) {
    // Fix (owner: every run refused as an agent session): the button performs the step (stop the helper, start a clean
    // one) instead of sending the person to Settings to find the Stop button.
    return { severity: "error", text: why, fix: { label: t("Restart Background Helper"), command: "saropaTranslate.restartHelper" } };
  }
  // Fix (style guide 7.15): a bare "Refused: ..." never said what failed or what to do next. The trailing period of
  // the helper's own sentence is dropped so the wrapper's closing period is the only one.
  return { severity: "error", text: why ? t("The background helper refused this: {problems}.", { problems: why.replace(/\.+\s*$/, "") })
    : t("The background helper refused this and gave no reason."), fix: checkAgain };
}
