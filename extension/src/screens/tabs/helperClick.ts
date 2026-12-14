/*
 * The "Background and idle runs" card's one status line about the background helper, and its Stop click.
 *
 * One line, decided here once from the live helper state (services/helperMonitor.ts) and what idle runs say
 * (services/idleRuns.ts), so the card can never call the helper running and stopped at the same time. The
 * card's header note comes from the same code.
 *
 * There is no Start button: background work is turned on by the "Translate when the PC is idle" switch alone.
 * Try Again shows only when an automatic start, or the helper, failed.
 */
import { IdleRunsView, IdleSkip } from "../../services/idleRuns";
import { HelperState } from "../../services/helperMonitor";
import { REFUSED_AGENT_SESSION } from "../../services/helperRestart";
import { StatusLevel } from "../status";
import { TabContext } from "../tab";

/** Which line the card shows; the screen's strings are "settings.helper.<code>". */
export type HelperCode =
  | "checking" | "starting" | "asking"
  // Switch off.
  | "off" | "running"
  // Switch on and working.
  | "waiting" | "nothing"
  // Something is wrong. "_own": this window started the helper, so it can restart it; "_other": it cannot.
  | "no_tool" | "start_failed" | "stopped_unexpected" | "silent_own" | "silent_off" | "silent_other"
  | "outdated_own" | "outdated_other" | "refused_own" | "refused_other" | "agent_session" | "no_projects";

/** The helper's code for "started from an AI agent session" (daemon/idle_jobs.py REFUSED_AGENT_SESSION). */
export const AGENT_SESSION = REFUSED_AGENT_SESSION;

/** Lines about a helper this window did not start, which Stop Background Helper ends (`daemon stop`). */
const STOPS_ELSEWHERE: readonly HelperCode[] = ["silent_other", "outdated_other", "refused_other", "agent_session"];

/** The card's line and the buttons that belong to it. */
export interface HelperView {
  code: HelperCode;
  /** attention: something stops idle runs. ok: checked and fine. checking: still finding out. null: neutral. */
  level: StatusLevel | null;
  /** Something is under way, so the line has a spinner. */
  spinner: boolean;
  /** True while a Try Again click is being acted on. */
  busy: boolean;
  /** Idle jobs waiting, for the "waiting" line. */
  waiting: number;
  /** Why each project cannot take a job, for "no_projects". */
  skipped: IdleSkip[];
  retry: boolean;
  stop: boolean;
  /** Restart Background Helper: the helper refuses every job as an agent session, and a restart clears it. */
  restart: boolean;
  /** What the last restart left to say: "auto" (restarted by itself), "busy" (a job runs), "failed", or "". */
  restartNote: "" | "auto" | "busy" | "failed";
  openProjects: boolean;
  changeTool: boolean;
  /** The token of the helper's log file, for Open Log; null when there is none to open. */
  logRef: string | null;
  /** Offer the logs folder instead: a problem whose log file this window does not have. */
  openFolder: boolean;
}

/** Lines whose cause is told by the helper's log. */
const LOGGED: readonly HelperCode[] = ["start_failed", "stopped_unexpected", "silent_own", "silent_off", "silent_other",
  "refused_own", "refused_other", "outdated_other"];

/** Lines Try Again can clear: it starts a helper, restarts this window's own, or asks again. */
const RETRIES: readonly HelperCode[] = ["start_failed", "stopped_unexpected", "silent_own", "outdated_own", "refused_own",
  "no_projects"];

/** The line while the helper answers. */
function runningCode(idle: IdleRunsView | null, owned: boolean): HelperCode {
  // Fix: the refusal was only checked with the idle switch on, so a helper that refuses every job showed as
  // plain "running" with the switch off. It is a standing fact about the helper, so it comes first.
  if (idle?.refusal === AGENT_SESSION && idle.phase === "off") {
    return "agent_session";
  }
  if (!idle?.on) {
    return "running";
  }
  if (idle.phase === "ready") {
    return idle.waiting > 0 ? "waiting" : "nothing";
  }
  if (idle.phase === "blocked") {
    if (idle.why === "no_projects") {
      return "no_projects";
    }
    if (idle.why === "old_helper") {
      return owned ? "outdated_own" : "outdated_other";
    }
    if (idle.why === "refused") {
      // Fix (7.11): a restart from this VS Code gives the new helper the same environment, so Try Again could
      // never clear this refusal. Its own line says the one thing that does, whoever started the helper.
      if (idle.refusal === AGENT_SESSION) {
        return "agent_session";
      }
      return owned ? "refused_own" : "refused_other";
    }
    // "helper_down" or "not_started" while it answers: another window's helper came up and has not been asked.
    // "Not answering" is never said here: the helper answers, however long its check takes.
  }
  return "asking";
}

/** The line for the live state and what idle runs say. Pure, so a test pins every combination. */
export function helperCode(state: HelperState, idle: IdleRunsView | null, owned: boolean): HelperCode {
  const on = !!idle?.on;
  // Without the tool's files nothing can start, whatever the poll says.
  if (on && idle?.why === "no_tool") {
    return "no_tool";
  }
  if (state === "running") {
    return runningCode(idle, owned);
  }
  if (state === "no_answer") {
    if (!owned) {
      return "silent_other";
    }
    return on ? "silent_own" : "silent_off";
  }
  if (state === "checking" || state === "starting") {
    return state;
  }
  // Nothing is there.
  if (!on) {
    return "off";
  }
  if (idle?.phase !== "blocked") {
    // The switch is on and the automatic start is about to happen.
    return "starting";
  }
  return idle.why === "helper_down" ? "stopped_unexpected" : "start_failed";
}

/** The status level of a line: only a problem while idle runs are wanted is a warning. */
function levelOf(code: HelperCode, on: boolean): StatusLevel | null {
  if (code === "checking" || code === "starting" || code === "asking") {
    return code === "checking" ? "checking" : null;
  }
  if (code === "running" || code === "waiting" || code === "nothing") {
    return "ok";
  }
  // The agent-session refusal is a warning even with the switch off: the helper is up and refuses every job, which
  // would otherwise read "running" and "Ready". Its fix (Stop Background Helper) shows in the same card.
  if (code === "agent_session") {
    return "attention";
  }
  // Switched off, a quiet or absent helper stops nothing the person asked for: neutral.
  return code === "off" || !on ? null : "attention";
}

/**
 * Whether the line has a Stop button. This window's own helper: only with the switch off (with it on, the
 * helper would be started again at once). A helper started elsewhere: whenever it is stuck, since stopping it
 * lets a fresh one start, and when it runs with the switch off, so there is always a way to restart one.
 */
function canStop(ctx: TabContext, code: HelperCode, on: boolean, owned: boolean): boolean {
  // The agent-session line has its own Restart button (restart), which replaces Stop: a restart stops the helper
  // and starts one without the agent markers at once, with the switch on or off.
  if (code === "agent_session") {
    return false;
  }
  if (owned) {
    return !on && (code === "running" || code === "silent_off");
  }
  return !!ctx.helper?.stopElsewhere && (STOPS_ELSEWHERE.includes(code) || (!on && code === "running"));
}

/** The card's data: the one line and its buttons. */
export function helperView(ctx: TabContext): HelperView {
  const idle = ctx.idleRuns?.view() ?? null;
  const owned = !!ctx.helper?.owned();
  const found = helperCode(ctx.helperStatus?.state() ?? "checking", idle, owned);
  // This window's start lost the lock and still nothing answers: another helper holds it without serving.
  // "Check that Python is installed" would be wrong, and stopping that helper is what clears it.
  const code = found === "start_failed" && ctx.helper?.lostLock?.() ? "silent_other" : found;
  // This window's log file is only about this window's helper; another's problem gets the logs folder.
  const log = LOGGED.includes(code) && !code.endsWith("_other") ? ctx.helper?.logFile?.() ?? null : null;
  return {
    code,
    level: levelOf(code, !!idle?.on),
    spinner: code === "checking" || code === "starting" || code === "asking",
    busy: !!idle?.busy,
    waiting: idle?.waiting ?? 0,
    skipped: code === "no_projects" ? idle?.skipped ?? [] : [],
    retry: !!ctx.idleRuns && !!idle?.on && RETRIES.includes(code),
    stop: canStop(ctx, code, !!idle?.on, owned),
    restart: code === "agent_session" && !!ctx.helper?.restartRefused,
    restartNote: ctx.helper?.restartNote?.() ?? "",
    openProjects: code === "no_projects",
    changeTool: code === "no_tool",
    logRef: log ? ctx.ref(log) : null,
    openFolder: LOGGED.includes(code) && !log && !!ctx.revealFolder && !!idle?.logFolder,
  };
}

/**
 * Restart the helper that refuses jobs as an agent session. "busy": a job runs, nothing was stopped, and the person is
 * told; pressing again (forced) restarts anyway. Returns what happened so the card can say it.
 */
export async function helperRestart(ctx: TabContext, forced: boolean): Promise<"none" | "busy" | "restarted" | "failed"> {
  const result = await ctx.helper?.restartRefused?.(forced);
  // No stopped() here: the restart already started the new helper, and the poll reads it at once.
  ctx.helperStatus?.poll();
  ctx.refresh();
  return result?.result ?? "none";
}

/**
 * Stop the helper (this window's, or one started elsewhere) and show it as stopped at once. False when it
 * could not be stopped, so the card can say so.
 */
export async function helperStop(ctx: TabContext): Promise<boolean> {
  // A stale click (the helper ended meanwhile) finds nothing to stop; the redraw shows the state either way.
  const outcome = ctx.helper?.owned() ? await ctx.helper.stop() : await ctx.helper?.stopElsewhere?.();
  if (outcome?.ok) {
    ctx.helperStatus?.stopped();
  }
  ctx.helperStatus?.poll();
  ctx.refresh();
  return !!outcome?.ok;
}
