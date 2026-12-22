/*
 * Check kind "project": the unified project check, `translate.py health <folder> --json` (project-check.v1).
 *
 * It reads the project's translation files and source code and writes only into the tool's data folder
 * (contract project-check.v1): never into the project, never a model, never the network. It is the
 * result Overview, Problems, Reports and the sidebar counts all read.
 */
import * as fs from "fs";

import { LINTS_FILE, envelopeFile, readLintsStrings } from "../../envelope";
import { CheckContext, CheckDefinition, CheckFailed, CliResult, ProjectCheck } from "../types";
import { PROJECT_FOLDER } from "../../projectFolder";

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
  `${PROJECT_FOLDER}/**`,
  // Fix: Saropa Lints' envelope (.saropa/diagnostics/lints.json) is no longer a trigger. Lints rewrites
  // it on every settled VS Code diagnostics change, with a new time stamp each write, so on a project
  // with Lints installed it changed during nearly every 7-minute project check; each change queued one
  // more run and the sidebar spinners never stopped. runProject still reads the file on every run, so
  // its hardcoded strings appear at the next check that runs for any other reason.
];

/** The states project-check.v1 names; anything else is not this contract. */
const STATES = ["ok", "no_files", "only_english", "failed"];

/**
 * The arguments of one project check. `--incremental` rereads only changed files (choice C13), and
 * `--doctor` adds the project settings notes: the C-F option "Include the project settings check" is
 * on by default and a check has no access to options, so the notes are always read and Overview hides
 * them when the option is off.
 */
export function healthArgs(folder: string): string[] {
  return ["health", folder, "--json", "--incremental", "--doctor"];
}

/**
 * The check again with the listed problem texts of one language only: the shared list is cut at 500
 * per severity across all languages, so a later language's texts may be left out of it.
 */
export function languageHealthArgs(folder: string, locale: string): string[] {
  return [...healthArgs(folder), "--rows-locale", locale];
}

/**
 * Read one health answer. A document in another shape, or no document at all, is a failure with one
 * plain line (never the child's error output, which goes to the failure log only); a document with
 * state "failed" is a failure with the tool's own line, so the scheduler
 * keeps the last good result beside it (plan 4A.3) instead of showing zero counts as clean.
 */
export function parseHealth(result: CliResult): ProjectCheck {
  const doc = result.json as (ProjectCheck & { error?: { line?: string } | null }) | null;
  const output = [result.stdout, result.stderr].filter(Boolean).join("\n");
  // A child that did not run to its end has no document to trust.
  if (result.reason !== "exit") {
    throw new CheckFailed(result.reason === "timeout" ? "The project check took too long and was stopped."
      : "The project check could not start.", output);
  }
  if (!doc || typeof doc !== "object" || doc.schema !== "project-check.v1" || !STATES.includes(doc.state)) {
    // Exit 2 prints nothing on stdout: the reason is on stderr, which `output` takes to the log.
    throw new CheckFailed("The project check gave no result.", output);
  }
  if (doc.state === "failed") {
    // The failed document rides along: its settings notes were made even though a file did not load.
    // The document's own line is written for people; without one a fixed line stands in, not stderr.
    throw new CheckFailed(doc.error?.line || "The project check did not finish.", output, doc);
  }
  return doc;
}

/** Read a file's text, or null when it does not exist or cannot be read. */
function readOrNull(file: string): string | null {
  try {
    return fs.readFileSync(file, "utf8");
  } catch {
    // No Saropa Lints in this project: the normal case.
    return null;
  }
}

/**
 * The check itself, plus the texts Saropa Lints found written in code (WS26 design 5), read from its
 * envelope in the project. The field is the extension's own, beside the contract's; a missing or
 * unreadable lints.json leaves it empty. lints.json is read here on each run rather than watched (see
 * TRANSLATION_FILES), so a Lints rewrite never starts a check by itself.
 */
export async function runProject(ctx: CheckContext, read: (file: string) => string | null = readOrNull): Promise<ProjectCheck> {
  // needsFolder keeps the scheduler from calling this without a project; the guard is for direct callers.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  const doc = parseHealth(await ctx.cli(healthArgs(ctx.project.folder)));
  const lints = readLintsStrings(read(envelopeFile(ctx.project.folder, LINTS_FILE)));
  // Set only when Lints found some, so a project without Saropa Lints keeps the contract's exact shape.
  return lints.length ? { ...doc, not_in_catalog: lints } : doc;
}

// Start-up and a saved translation or settings file rerun it (plan 4A.1, choice C5).
export const kind: CheckDefinition<ProjectCheck> = {
  kind: "project",
  run: (ctx) => runProject(ctx),
  triggers: { startup: true, files: TRANSLATION_FILES },
  needsFolder: true,
  // Reads every catalog and all code; runs alone (see CheckDefinition.heavy).
  heavy: true,
};
