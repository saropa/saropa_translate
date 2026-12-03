/*
 * Run Again: a run that failed because Ollama was not running is offered again once Ollama answers.
 *
 * The one implementation for every blocked surface (run bar, Overview line, Translate result card):
 *   - the host remembers the confirmation that started the blocked run (BlockedRuns);
 *   - Run Again is a one-click token whose click only opens that confirmation again, inline;
 *   - the run then starts from the confirm click, as the first time. Nothing here runs anything, and the
 *     go-ahead of the Start Ollama click is never reused.
 *
 * No vscode import: used by the screen host and its tests.
 */
import type { CheckResult } from "../checks/types";
import { ollamaUpSince } from "./ollamaStart";
import type { TabId } from "./protocol";
import type { ConfirmRequest } from "./tab";

/** What a Run Again one-click token carries back to the host: the card whose blocked run it repeats. */
export interface RunAgainData {
  kind: "runAgain";
  anchor: string;
  /** When that run failed: a newer failure in the same card gets a new token. */
  failedAt: string;
}

/** True for the data of a Run Again token. */
export function isRunAgain(data: unknown): data is RunAgainData {
  return !!data && typeof data === "object" && (data as { kind?: unknown }).kind === "runAgain";
}

/** The one-click key of a card's Run Again. */
export function runAgainKey(anchor: string): string {
  return `runAgain:${anchor}`;
}

/** One blocked run that can be repeated. */
export interface BlockedRun {
  /** The confirmation that starts exactly the blocked run. */
  request: ConfirmRequest;
  /** When the run ended; only an engine check begun after this can say Ollama is back. */
  failedAt: string;
  /** The run bar is the surface (the tab draws no result of its own for it). */
  bar: boolean;
}

/** The blocked runs of every tab, one per card. In memory only: a reload forgets the offer. */
export class BlockedRuns {
  private readonly runs = new Map<TabId, Map<string, BlockedRun>>();

  /** Remember the blocked run of a card; it replaces any older one there and becomes the tab's newest. */
  set(tab: TabId, anchor: string, run: BlockedRun): void {
    const forTab = this.runs.get(tab) ?? new Map<string, BlockedRun>();
    // Deleted first, so a repeated card moves to the end of the insertion order (see newest).
    forTab.delete(anchor);
    forTab.set(anchor, run);
    this.runs.set(tab, forTab);
  }

  /** The blocked run of a card, or undefined. */
  get(tab: TabId, anchor: string): BlockedRun | undefined {
    return this.runs.get(tab)?.get(anchor);
  }

  /** The card with the tab's newest blocked run, for a tab with one result card. */
  newest(tab: TabId): string | undefined {
    return [...(this.runs.get(tab)?.keys() ?? [])].pop();
  }

  /** A newer run in the card says something else: the old offer goes. */
  delete(tab: TabId, anchor: string): void {
    this.runs.get(tab)?.delete(anchor);
  }

  /** Another folder is the project. */
  clear(): void {
    this.runs.clear();
  }
}

/** True once Ollama answers again for this blocked run. Goes false again if a later check finds it stopped. */
export function canRunAgain(run: BlockedRun | undefined, engines: CheckResult<unknown> | null): run is BlockedRun {
  return !!run && ollamaUpSince(engines, run.failedAt);
}
