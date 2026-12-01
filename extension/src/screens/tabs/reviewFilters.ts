/*
 * Run > Review: the "Narrow the list" choices, which become `levels` filter flags.
 *
 *   --since VERSION     the "Fails a newer check" group lists only checks added after this version
 *   --check ID          ... and only this check
 *   --has-finding       the approved and locked groups list only texts that have a problem
 *   --source-changed    ... and only texts whose English changed
 *
 * The first two narrow `levels preview`; the last two narrow `levels list`. The review check reads the
 * choices when it runs, and a check cannot read a tab's memory, so they live here per project folder:
 * the tab writes on a choice and asks for a recheck; the check reads. Keyed by folder so one project's
 * choices never narrow another's list.
 *
 * No vscode import.
 */

/** The choices of one project. */
export interface ReviewFilters {
  /** A whole version number (digits only), or null for the tool's own default. */
  since: string | null;
  /** A check id, or null for every newer check. */
  check: string | null;
  hasFinding: boolean;
  sourceChanged: boolean;
}

/** No narrowing: the lists the tab always showed. */
export const NO_FILTERS: ReviewFilters = { since: null, check: null, hasFinding: false, sourceChanged: false };

const store = new Map<string, ReviewFilters>();
/** The check ids a newer-check list named, so the picker still offers them after one is chosen. */
const known = new Map<string, Set<string>>();

/** The choices of a project (none: nothing is narrowed). */
export function filtersOf(folder: string): ReviewFilters {
  return store.get(folder) || NO_FILTERS;
}

/** Remember the choices of a project. */
export function setFilters(folder: string, filters: ReviewFilters): void {
  store.set(folder, { ...filters });
}

/** True when any list is narrowed. */
export function narrowed(f: ReviewFilters): boolean {
  return f.since !== null || f.check !== null || f.hasFinding || f.sourceChanged;
}

/** A version typed on the screen: digits only (the tool compares whole numbers), or null. */
export function cleanSince(value: unknown): string | null {
  const text = typeof value === "string" ? value.trim() : "";
  return /^\d{1,6}$/.test(text) ? String(Number(text)) : null;
}

/** A check id from the screen: the tool's ids are lowercase words with underscores, or null. */
export function cleanCheck(value: unknown): string | null {
  const text = typeof value === "string" ? value.trim() : "";
  return /^[a-z][a-z0-9_]{0,63}$/.test(text) ? text : null;
}

/** The flags of `levels preview` for these choices. */
export function previewFilterArgs(f: ReviewFilters): string[] {
  return [...(f.since ? ["--since", f.since] : []), ...(f.check ? ["--check", f.check] : [])];
}

/** The flags of `levels list` for these choices. */
export function listFilterArgs(f: ReviewFilters): string[] {
  return [...(f.hasFinding ? ["--has-finding"] : []), ...(f.sourceChanged ? ["--source-changed"] : [])];
}

/** Note the check ids of a newer-check list. */
export function rememberChecks(folder: string, ids: readonly string[]): void {
  const set = known.get(folder) || new Set<string>();
  ids.forEach((id) => set.add(id));
  known.set(folder, set);
}

/** The check ids to offer: every one seen, plus the chosen one, sorted. */
export function knownChecks(folder: string): string[] {
  const set = new Set(known.get(folder) || []);
  const chosen = filtersOf(folder).check;
  if (chosen) {
    set.add(chosen);
  }
  return [...set].sort();
}
