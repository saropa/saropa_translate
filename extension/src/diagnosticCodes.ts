/*
 * The one place the editor's diagnostics get their identity: the source name and the readable rule name (code) of
 * every problem kind. Same shape as Saropa Lints: `source` is the project name without a space, `code` is a
 * snake_case rule name, and the message starts with "[<code>] ".
 *
 * Why: the Problems panel used to show the internal row id (a hash such as p-d86f745b45281933) as the code and
 * "Saropa Translate" as the source, so a person could neither read nor filter by the rule. The hash stays the
 * internal id (dedupe, quick-fix lookup, deep links); only what the person sees changes.
 *
 * No vscode import, so tests run under plain node.
 */
import type { ProblemKind } from "./checks/types";

/** The diagnostics' source and collection owner, one name used everywhere a diagnostic is created. */
export const DIAGNOSTIC_SOURCE = "saropa_translate";

/**
 * The rule name of every problem kind the checker can emit. A Record over ProblemKind, so adding a kind to the
 * contract fails the compile until it gets a stable name here.
 */
export const RULE_BY_KIND: Record<ProblemKind, string> = {
  placeholder_changed: "placeholder_changed",
  plural_broken: "plural_forms_broken",
  markup_broken: "markup_broken",
  english_left: "english_left_untranslated",
  garbage: "unreadable_text",
  short_label: "short_label_suspicious",
  brand_changed: "brand_name_changed",
  script_wrong: "wrong_writing_system",
  outdated: "english_changed_since_translated",
  missing: "missing_translation",
  unused: "unused_text",
};

/** A kind a newer tool sends that this copy does not know yet: still named, never empty. */
export const RULE_UNKNOWN_KIND = "translation_problem";
/** The one entry that says more problems exist than the panel lists. */
export const RULE_MORE_PROBLEMS = "more_problems_not_listed";
/** The one entry that says the listed problems are from an earlier check because the newest one did not finish. */
export const RULE_HELD_ENTRIES = "problems_from_earlier_check";
/** The one entry per file that says the file has more problems than the panel lists (per-file cap, problemsPanel.ts). */
export const RULE_FILE_ROLLUP = "more_problems_in_file";
/** A damaged project settings file (the editor mark of settingsMarks.ts). */
export const RULE_SETTINGS_UNREADABLE = "settings_file_unreadable";
/** A settings note whose rule id is blank (cannot happen from the tool; keeps `code` never empty). */
export const RULE_SETTINGS_NOTE = "settings_note";

/** The readable rule name of a problem kind; an unknown kind gets the generic name, never an empty code. */
export function ruleOfKind(kind: string): string {
  // Own-property check: a kind such as "constructor" must not read Object.prototype.
  return Object.prototype.hasOwnProperty.call(RULE_BY_KIND, kind) ? RULE_BY_KIND[kind as ProblemKind] : RULE_UNKNOWN_KIND;
}

/**
 * A snake_case rule name from the tool's settings rule id ("arb.template_key_no_metadata" becomes
 * "arb_template_key_no_metadata"): dots and other separators turn to underscores so the code reads like the others.
 */
export function ruleOfNote(ruleId: string): string {
  const name = String(ruleId || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  return name || RULE_SETTINGS_NOTE;
}

/** The message with the Saropa Lints style prefix: "[rule] text". */
export function withRule(rule: string, message: string): string {
  return `[${rule}] ${message}`;
}
