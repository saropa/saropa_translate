/*
 * Check kind "project": the unified project check, `translate.py health <folder> --json` (project-check.v1).
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-2 with W2-13 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

/**
 * Files whose change reruns the project check, relative to the project: translation files of the
 * three supported project kinds and the tool's settings for the project. Source code is not here:
 * the unused-text scan reads it, but a code edit alone does not warrant a recheck (plan 4A.1).
 */
export const TRANSLATION_FILES: readonly string[] = [
  "**/*.arb",
  "**/l10n/**/*.json",
  "**/locales/**/*.json",
  "**/i18n/**/*.json",
  "package.nls*.json",
  "l10n.yaml",
  ".saropa-translate/**",
];

// Start-up and a saved translation or settings file rerun it (plan 4A.1, choice C5).
export const kind: CheckDefinition = stubKind("project", { startup: true, files: TRANSLATION_FILES }, true);
