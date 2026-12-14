/*
 * Restarting a background helper that refuses every job because it was started from an AI agent session.
 *
 * Why: the helper is long-lived and single-instance. One started before the extension stripped agent markers from its
 * environment (or by a window opened from an agent's terminal) keeps refusing every Translate, Try, Compare and
 * Download until it is replaced. Its status says so (`idle_check.refused` is "agent_session"), so the extension
 * restarts it: by itself once per window when no job runs, and on the person's click (Restart Background Helper) at
 * any time. A running job is never ended without saying so: the click then names it and asks for a second press.
 *
 * No vscode import: the restart and the status are injected, so the tests start nothing.
 */
import { StatusDoc } from "../types";
import { HelperOutcome } from "./helper";

/** The helper's code for "started from an AI agent session" (daemon/idle_jobs.py REFUSED_AGENT_SESSION). */
export const REFUSED_AGENT_SESSION = "agent_session";

/** What the status calls a job that is translating now (daemon queue states: queued, running, paused). */
const RUNNING_STATE = "running";

/** What to do with the helper the status describes. */
export interface RestartDecision {
  /** none: nothing refuses. restart: replace it. busy: it refuses but runs jobs, so the person chooses. */
  action: "none" | "restart" | "busy";
  /** Jobs running now. */
  running: number;
}

/**
 * Pure: the helper in *doc* is replaced only when it refuses as an agent session. With a running job the answer is
 * "busy" unless the person already chose to go ahead (*forced*), so a job is never ended unannounced.
 */
export function restartDecision(doc: StatusDoc | null, forced: boolean): RestartDecision {
  // A helper without the field (an older one) or without a refusal needs no restart.
  if (doc?.idle_check?.refused !== REFUSED_AGENT_SESSION) {
    return { action: "none", running: 0 };
  }
  const running = (doc.jobs || []).filter((job) => job.state === RUNNING_STATE).length;
  return { action: running > 0 && !forced ? "busy" : "restart", running };
}

/** How a restart ended, for the card. */
export interface RestartResult {
  /** none: nothing to do. busy: a job runs. restarted / failed: the restart ran. */
  result: "none" | "busy" | "restarted" | "failed";
  running: number;
  outcome?: HelperOutcome;
}

/** What the restarter needs; every member is replaceable in tests. */
export interface HelperRestarterDeps {
  /** The helper's last status document. */
  doc(): StatusDoc | null;
  /** Stop whichever helper runs and start a clean one. */
  restart(): Promise<HelperOutcome>;
  log?: (line: string) => void;
}

/** The one place a refusing helper is replaced, with the once-per-window rule for the automatic restart. */
export class HelperRestarter {
  /** The automatic restart ran (or was not possible) in this window: it never repeats, so a failure cannot loop. */
  private autoDone = false;
  /** A restart is under way; a second call shares it instead of stopping the new helper. */
  private pending: Promise<RestartResult> | null = null;
  /** What the card says about the last restart: "" nothing, "auto" restarted by itself, "busy" waiting for the person. */
  private noteCode: "" | "auto" | "busy" | "failed" = "";

  constructor(private readonly deps: HelperRestarterDeps) {}

  /** The note for the helper card (a code; the card words it in the display language). */
  note(): "" | "auto" | "busy" | "failed" {
    return this.noteCode;
  }

  /** Called with each new status: clears a note once the helper no longer refuses. */
  seen(doc: StatusDoc | null): void {
    // A "busy" note is true only while the helper still refuses; the "auto" and "failed" notes stay as facts.
    if (this.noteCode === "busy" && doc?.idle_check?.refused !== REFUSED_AGENT_SESSION) {
      this.noteCode = "";
    }
  }

  /** The automatic restart: once per window, never over a running job (the card then offers the button). */
  async auto(): Promise<RestartResult> {
    if (this.autoDone) {
      return { result: "none", running: 0 };
    }
    const decision = restartDecision(this.deps.doc(), false);
    if (decision.action === "none") {
      return { result: "none", running: 0 };
    }
    if (decision.action === "busy") {
      // Not marked done: it is tried again once the job ends. The card says a job runs and offers the button.
      this.noteCode = "busy";
      return { result: "busy", running: decision.running };
    }
    this.autoDone = true;
    const out = await this.run();
    this.noteCode = out.result === "restarted" ? "auto" : "failed";
    return out;
  }

  /**
   * The person's click. *forced*: they were told a job runs and pressed again. A "busy" answer ends nothing; the
   * caller says so and waits for the second press.
   */
  async byClick(forced: boolean): Promise<RestartResult> {
    const decision = restartDecision(this.deps.doc(), forced);
    if (decision.action === "none") {
      return { result: "none", running: 0 };
    }
    if (decision.action === "busy") {
      this.noteCode = "busy";
      return { result: "busy", running: decision.running };
    }
    const out = await this.run();
    // The person acted, so the automatic restart is spent too.
    this.autoDone = true;
    this.noteCode = out.result === "restarted" ? "" : "failed";
    return out;
  }

  /** One restart at a time. */
  private run(): Promise<RestartResult> {
    if (!this.pending) {
      this.pending = this.deps.restart().then<RestartResult, RestartResult>((outcome) => {
        this.deps.log?.(`helper restart (it refused jobs as an agent session): ${outcome.ok ? "ok" : `${outcome.why} ${outcome.detail ?? ""}`}`);
        return { result: outcome.ok ? "restarted" : "failed", running: 0, outcome };
      }, (err): RestartResult => {
        this.deps.log?.(`helper restart failed: ${String((err as Error)?.message || err)}`);
        return { result: "failed", running: 0 };
      }).finally(() => { this.pending = null; });
    }
    return this.pending;
  }
}
