/*
 * The one count, as the extension reads it. The tool works it out once (scripts/.shared/hub/health/coverage.py)
 * in every project check; the Status screen, the tab header, the sidebar and the status bar only show it.
 *
 * No vscode import.
 */
import { Translate } from "../types";

/** The texts left, by what closes each one (scripts/.shared/hub/health/next_step.py). */
export interface NextStep {
  /** The next translation run takes them. */
  translate: number;
  /** The spelling rules write them, no model (regional English and region versions). */
  rules: number;
  /** No run takes them (held back, blocked, approved): for an AI, or for Edit. */
  by_hand: number;
}

/** `coverage` of project-check.v1 and projects-status.v1: every text of every language, in one state. */
export interface Coverage {
  all: number;
  done: number;
  broken: number;
  missing: number;
  /** broken + missing. */
  left: number;
  /** What closes the texts left; adds up to `left`. Null when not known, absent from an older tool. */
  next?: NextStep | null;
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

/**
 * The same line with what the number left is made of: "85% done, 1,800 left: 45 translated wrongly, 1,555 not
 * translated, 200 regional English". Owner report (2027-01-02): 1,800 left stood beside 45 problems and nothing said
 * that the 45 are part of the 1,800. The parts always add up to the number before them.
 */
export function coverageDetail(t: Translate, number: (n: number) => string, c: Coverage): string {
  const line = coverageLine(t, number, c);
  // Without the split (an older tool) the regional texts cannot be told apart, so they are not named.
  const rules = c.next?.rules ?? 0;
  const parts = [
    c.broken ? t("{count} translated wrongly", { count: number(c.broken) }) : "",
    c.missing - rules > 0 ? t("{count} not translated", { count: number(c.missing - rules) }) : "",
    rules ? t("{count} regional English", { count: number(rules) }) : ""
  ].filter(Boolean);
  return parts.length ? t("{line}: {parts}", { line, parts: parts.join(", ") }) : line;
}
