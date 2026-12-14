/**
 * Plain words for the helper's validator problems.
 *
 * The helper checks every job it is handed (schema.py) and names each problem as "field.path: rule" (for example
 * "scope.project: must be null or a registry project name"). That is a developer string: a person who clicked a
 * button must never read it. This is the one place those strings become sentences; anything that is already plain
 * (a refusal the helper worded itself) passes through unchanged.
 */

import type { Translate } from "../types";

/** A validator line: a dotted field path, an optional index, a colon, then the rule ("scope.locales: must list..."). */
const VALIDATOR_LINE = /^([a-z_]+(?:\.[a-z_]+)*(?:\[\d+\])?|[a-z_]+\.[a-z_]+): /;

/** The plain sentence for one validator problem, or null when the line is not a validator line. */
export function plainProblem(problem: string, t: Translate): string | null {
  const match = VALIDATOR_LINE.exec(problem);
  if (!match) {
    return null;
  }
  const field = match[1];
  // Each known field gets a sentence naming what the job lacked; the rule text itself is never shown.
  if (field.startsWith("scope.project")) {
    return t("the job did not name its project in a form the helper accepts");
  }
  if (field.startsWith("scope.locales")) {
    return t("the job did not name its languages in a form the helper accepts");
  }
  if (field.startsWith("scope.")) {
    return t("the job did not say which texts it covers in a form the helper accepts");
  }
  if (field.startsWith("command")) {
    return t("the job's command was not one the helper can run");
  }
  // Any other field: a generic sentence, so no developer text reaches the screen.
  return t("the helper could not accept the job as sent");
}

/** The problems of a refusal as plain sentences: validator lines mapped, plain lines kept, repeats dropped. */
export function plainProblems(problems: readonly string[] | undefined, t: Translate): string[] {
  const out: string[] = [];
  for (const p of problems || []) {
    const line = plainProblem(p, t) ?? p;
    if (!out.includes(line)) {
      out.push(line);
    }
  }
  return out;
}
