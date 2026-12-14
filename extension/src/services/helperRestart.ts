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
import * as fs from "fs";
import * as path from "path";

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
  /**
   * The helper's status read NOW (not the poll's older copy); null when it does not answer. Another window may have
   * restarted the helper since this window's last poll, so every kill is preceded by this read.
   */
  live?(): Promise<StatusDoc | null>;
  /**
   * Take the shared restart marker for this refusal (true: this window restarts; false: another window already did or
   * is doing it). Absent: no cross-window guard (tests).
   */
  claim?(): boolean;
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
    // Bug fix: autoDone is per window, so a window with a stale status used to kill a helper another window had already
    // restarted clean. The live status is read right before the kill, and the shared marker lets one window win.
    const stillRefusing = await this.stillRefusing(false);
    if (!stillRefusing) {
      return { result: "none", running: 0 };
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
    // The person's press is also checked against the live helper: a helper that no longer refuses is not killed.
    // The shared marker is not used here: the person asked for this restart explicitly.
    if (!(await this.stillRefusing(true))) {
      return { result: "none", running: 0 };
    }
    const out = await this.run();
    // The person acted, so the automatic restart is spent too.
    this.autoDone = true;
    this.noteCode = out.result === "restarted" ? "" : "failed";
    return out;
  }

  /**
   * True when the helper still refuses as an agent session right now. A helper that answers without the refusal, or
   * with a job running that the stale status did not show, is left alone. *byPerson* skips the shared marker.
   */
  private async stillRefusing(byPerson: boolean): Promise<boolean> {
    if (this.deps.live) {
      let live: StatusDoc | null = null;
      try {
        live = await this.deps.live();
      } catch (err) {
        // A failed read counts as "not answering"; the message is kept for the log.
        this.deps.log?.(`helper restart: live status could not be read: ${String((err as Error)?.message || err)}`);
      }
      if (live) {
        // The decision is re-made on the live document (refusal gone: nothing to do; a job now running: busy).
        const decision = restartDecision(live, byPerson);
        if (decision.action === "none") {
          this.noteCode = "";
          return false;
        }
        if (decision.action === "busy") {
          this.noteCode = "busy";
          return false;
        }
      } else if (!byPerson) {
        // The automatic restart never acts on a status it could not confirm; the person's press may.
        return false;
      }
    }
    // One window per refusal: the loser leaves the new helper alone.
    if (!byPerson && this.deps.claim && !this.deps.claim()) {
      return false;
    }
    return true;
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

/** A marker younger than this means another window is restarting (or just restarted) the helper. */
export const RESTART_MARKER_MS = 2 * 60 * 1000;

/**
 * Take the shared "restart under way" marker in *folder*: an exclusive create, so of several windows seeing the same
 * refusal exactly one succeeds. A marker older than RESTART_MARKER_MS is a dead window's and is replaced (the
 * replacement is the same exclusive create, so two windows replacing it still produce one winner).
 */
export function claimRestartMarker(folder: string, now: () => number = Date.now, name = "helper-restart.marker"): boolean {
  const file = path.join(folder, name);
  const create = (): boolean => {
    try {
      fs.mkdirSync(folder, { recursive: true });
      fs.writeFileSync(file, JSON.stringify({ pid: process.pid, at: now() }), { flag: "wx" });
      return true;
    } catch {
      // EEXIST: another window holds the marker (or the folder is unwritable, in which case no restart is the safe answer).
      return false;
    }
  };
  if (create()) {
    return true;
  }
  let age = 0;
  try {
    // The marker's own time (written with the injected clock) when readable, else the file's modification time.
    let at = fs.statSync(file).mtimeMs;
    try {
      const parsed = JSON.parse(fs.readFileSync(file, "utf8")) as { at?: unknown };
      if (typeof parsed.at === "number") {
        at = parsed.at;
      }
    } catch {
      // A half-written marker: its modification time stands.
    }
    age = now() - at;
  } catch {
    // Removed between the two calls: the next create decides.
    return create();
  }
  if (age < RESTART_MARKER_MS) {
    return false;
  }
  // Stale: move it aside by rename (atomic; only one window's rename succeeds), then create again.
  try {
    fs.renameSync(file, `${file}.${process.pid}.old`);
    fs.rmSync(`${file}.${process.pid}.old`, { force: true });
  } catch {
    // Another window moved it first: it owns the new marker.
    return false;
  }
  return create();
}
