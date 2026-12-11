/*
 * Start the background helper for an action that needs it (job controls, assistant requests), so such an action
 * never ends with "start the helper first": background work has one switch and no Start button.
 *
 * Never two helpers: it starts one only when none answers, and the helper itself holds a one-per-user lock, so a
 * start that races another window's ends at once and the other window's helper answers the check below.
 *
 * No vscode import: the check, the starter and the pause are injected, so tests start no process.
 */
import { HelperOutcome } from "./helper";

/** How often, and how many times, the new helper is asked whether it answers yet (20 seconds in all). */
export const ENSURE_PAUSE_MS = 500;
export const ENSURE_TRIES = 40;
/** After a start that failed, how many checks still look for a helper another window brought up. */
const FAILED_TRIES = 4;

/** What ensureHelper needs. */
export interface EnsureDeps {
  /** True when a helper answers now. */
  answers(): Promise<boolean>;
  /** The helper starter (services/helper.ts). */
  start(): Promise<HelperOutcome>;
  /** Wait that many milliseconds. */
  pause(ms: number): Promise<void>;
}

/** Whether a helper now answers; when not, the failed start's log if one was written. */
export interface EnsureResult {
  ok: boolean;
  log?: string;
}

/** Make sure a helper answers, starting one when none does. */
export async function ensureHelper(deps: EnsureDeps): Promise<EnsureResult> {
  if (await deps.answers()) {
    return { ok: true };
  }
  const outcome = await deps.start();
  // A failed start may mean another helper took the lock first, so it gets a few checks of its own.
  const tries = outcome.ok ? ENSURE_TRIES : FAILED_TRIES;
  for (let i = 0; i < tries; i += 1) {
    if (await deps.answers()) {
      return { ok: true };
    }
    await deps.pause(ENSURE_PAUSE_MS);
  }
  return { ok: false, ...(outcome.log ? { log: outcome.log } : {}) };
}
