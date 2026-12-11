/*
 * Check kind "holding": translated texts a stopped run left unsaved, and whether the file that holds them is usable.
 *
 * Every engine answer is stored in the project's holding file before it is written into the project
 * (docs/contracts/holding.v1.md). A run that stops in between leaves answers there; the next run saves them by
 * itself, and the Translate home offers Save Them Now meanwhile. `translate.py holding <folder> --json` only reads:
 * it creates no file, writes nothing and loads no model.
 *
 * It runs at start-up and after every project check, which follows every ended run.
 */
import { CheckContext, CheckDefinition, CheckFailed } from "../types";

/** One answer waiting to be saved (holding.v1 `waiting`): only rows a stopped process left. */
export interface WaitingText {
  resource: string;
  key: string;
  locale: string;
}

/** The holding.v1 status document, as far as the screen reads it. */
export interface HoldingStatus {
  schema: "holding.v1";
  /** The project's name, the argument the write commands take. */
  project: string;
  /** The holding file, for the card that says it cannot be read. */
  file: string;
  waiting: WaitingText[];
  /** Set when the file cannot be used; the card then offers Set Aside and Start Fresh. */
  error: { code: string; message: string; file: string } | null;
}

/** Read the answer; anything not holding.v1 is a failure with one plain line. */
export function parseHolding(json: unknown, stderr: string): HoldingStatus {
  const doc = json as HoldingStatus | null;
  if (!doc || doc.schema !== "holding.v1" || !Array.isArray(doc.waiting)) {
    throw new CheckFailed("The translated texts waiting to be saved could not be checked.", stderr);
  }
  return doc;
}

/** The check itself. */
export async function runHolding(ctx: CheckContext): Promise<HoldingStatus> {
  // needsFolder keeps the scheduler from calling this without a project; the guard is for direct callers.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  const out = await ctx.cli(["holding", ctx.project.folder, "--json"]);
  return parseHolding(out.json, out.stderr);
}

// Start-up and after every project check: a run's end asks for that check, so a stopped run's texts show at once.
export const kind: CheckDefinition<HoldingStatus> = {
  kind: "holding",
  needsFolder: true,
  run: runHolding,
  triggers: { startup: true, after: ["project"] },
};
