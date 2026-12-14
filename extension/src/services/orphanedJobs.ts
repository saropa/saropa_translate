/*
 * A job this window follows whose helper has gone away (pure; no vscode import).
 *
 * Why: a Translate click puts its job in the background helper's line and the run bar then waits for the helper's status
 * to say how the job ended. A helper that crashed or was killed mid-run said nothing, so the card kept showing "running"
 * forever with no outcome and no fix: a silent failure. The helper's journal puts a job that was running back in the
 * line ("resumed") when a helper starts again, so the first answer is to start one; only when that does not bring the
 * helper back is the job ended in this window, with a plain sentence the card shows.
 *
 * Polls that time out are not "stopped" (helperMonitor: a process is there and busy), so only a helper that is really
 * gone counts. Two polls in a row are needed, so one missed poll while a helper restarts never triggers anything.
 */
import { HelperState } from "./helperMonitor";

/** What the extension should do after a poll. */
export type OrphanAction = "none" | "restart" | "give_up";

/** Polls with no helper at all, in a row, before it is started again; and before the job is given up on. */
export const RESTART_AFTER_POLLS = 2;
export const GIVE_UP_AFTER_POLLS = 4;

/** Counts polls that found no helper while jobs are followed. */
export class OrphanWatch {
  /** Polls in a row that found nothing there. */
  private gone = 0;
  /** True once the helper was started again for this episode, so it is tried once, never in a loop. */
  private tried = false;

  /** One poll's answer: the helper's state and how many jobs this window follows. */
  heard(state: HelperState, followed: number): OrphanAction {
    // Nothing is waiting, or a helper answers (or is on its way up): the episode is over.
    if (followed === 0 || state !== "stopped") {
      this.gone = 0;
      this.tried = false;
      return "none";
    }
    this.gone += 1;
    if (this.gone >= GIVE_UP_AFTER_POLLS) {
      // Reset, so a later job starts a new episode.
      this.gone = 0;
      this.tried = false;
      return "give_up";
    }
    if (this.gone >= RESTART_AFTER_POLLS && !this.tried) {
      this.tried = true;
      return "restart";
    }
    return "none";
  }
}
