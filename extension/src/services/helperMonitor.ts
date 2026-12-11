/*
 * The one source of truth for "is the background helper running?", fed by the extension's status poll.
 *
 * Why: the Settings card read the helper's state twice. Its idle part followed the poll (every few seconds),
 * its helper part followed the "pc" check (`daemon status --json`, run at start-up and then at most daily).
 * A helper that was killed stayed "running" in the second while the first said it was not, on the same card.
 * Every screen now asks this object, so a helper that goes away shows as stopped at the next poll.
 *
 * No vscode import: the starter's facts and the clock are injected.
 */
import { TIMEOUT_PROBLEM } from "../daemonClient";
import { HubError, StatusDoc } from "../types";
import { ANSWER_LIMIT_MS } from "./idleRuns";

/**
 * checking: no poll has come back yet. starting: a helper is on its way up. running: it answers.
 * no_answer: a helper is there but does not answer. stopped: nothing is there.
 */
export type HelperState = "checking" | "starting" | "running" | "no_answer" | "stopped";

/** What the screens may ask (TabContext.helperStatus). */
export interface HelperStatus {
  state(): HelperState;
  /** The running helper's last status document; null while none answers. */
  doc(): StatusDoc | null;
  /** The helper was just stopped by this window: shown at once instead of at the next poll. */
  stopped(): void;
  /** Ask the helper again now. */
  poll(): void;
}

/** What the monitor needs from the extension; every member is replaceable in tests. */
export interface HelperMonitorDeps {
  /** True while the helper this window started is alive. */
  owned(): boolean;
  /** True while this window's starter is bringing a helper up. */
  starting(): boolean;
  /** Milliseconds now. */
  now(): number;
  /** Run the status poll now. */
  poll?(): void;
  /** The state changed: redraw the screens that show it. */
  changed?(): void;
}

/** The monitor: one per window. */
export class HelperMonitor implements HelperStatus {
  /** The last poll's answer; null before the first one. */
  private latest: { doc: StatusDoc | null; silent: boolean } | null = null;
  /** Since when this window's own helper has been alive without answering; null otherwise. */
  private ownedSince: number | null = null;
  /** The state last told to the screens, so only a change redraws them. */
  private told: HelperState | "" = "";

  constructor(private readonly deps: HelperMonitorDeps) {}

  /** One poll's result: the status document, or the error that stopped reading one. */
  heard(doc: StatusDoc | null, failure: HubError | null): void {
    // A refused connection or no session file means nothing is there. A timeout or an answer that is an
    // error means a process is there and not working, which must not read as "stopped".
    const silent = !doc && !!failure && (failure.code !== "offline" || failure.problems.includes(TIMEOUT_PROBLEM));
    this.latest = { doc, silent };
    // The wait for this window's helper starts at the first poll that finds it alive and quiet.
    this.ownedSince = !doc && this.deps.owned() ? this.ownedSince ?? this.deps.now() : null;
    this.tellIfChanged();
  }

  state(): HelperState {
    // An answer wins over everything: whoever started it, it runs.
    if (this.latest?.doc) {
      return "running";
    }
    if (this.latest?.silent) {
      return "no_answer";
    }
    if (this.deps.starting()) {
      return "starting";
    }
    if (this.deps.owned()) {
      // The process exists but is not listening yet; past the answer limit it is stuck, not starting.
      const late = this.ownedSince !== null && this.deps.now() - this.ownedSince >= ANSWER_LIMIT_MS;
      return late ? "no_answer" : "starting";
    }
    return this.latest ? "stopped" : "checking";
  }

  doc(): StatusDoc | null {
    return this.latest?.doc ?? null;
  }

  stopped(): void {
    this.latest = { doc: null, silent: false };
    this.ownedSince = null;
    this.tellIfChanged();
  }

  poll(): void {
    this.deps.poll?.();
  }

  /** Redraw only on a change: the poll runs every few seconds. */
  private tellIfChanged(): void {
    const state = this.state();
    if (state !== this.told) {
      this.told = state;
      this.deps.changed?.();
    }
  }
}
