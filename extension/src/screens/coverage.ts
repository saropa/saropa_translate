/*
 * The one count, as the extension reads it. The tool works it out once (scripts/.shared/hub/health/coverage.py)
 * in every project check; the Status screen, the tab header, the sidebar and the status bar only show it.
 *
 * No vscode import.
 */
import { Translate } from "../types";

/** `coverage` of project-check.v1 and projects-status.v1: every text of every language, in one state. */
export interface Coverage {
  all: number;
  done: number;
  broken: number;
  missing: number;
  /** broken + missing. */
  left: number;
  /** A separate number: a text with only a warning is done. */
  warnings: number;
  /** Rounded down, so 100 means finished; null when there is no text to translate. */
  pct: number | null;
  /** Language files that could not be read. */
  unreadable: number;
}

/** The count of a project check's document, or null when it has none (an older tool, a failed check). */
export function coverageOf(data: unknown): Coverage | null {
  const found = (data as { state?: string; coverage?: Coverage } | null) ?? null;
  // Only a finished check of translation files has a count to show.
  return found?.state === "ok" && found.coverage && found.coverage.pct !== null ? found.coverage : null;
}

/** "85% done, 132,383 left": the same words wherever the count is shown in one line. */
export function coverageLine(t: Translate, number: (n: number) => string, c: Coverage): string {
  return t("{pct}% done, {left} left", { pct: c.pct ?? 0, left: number(c.left) });
}
