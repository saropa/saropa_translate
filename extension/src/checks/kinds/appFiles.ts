/*
 * Check kind "app_files": which translated texts have not reached the app's own copy of the translation files.
 *
 * Owner report (contacts): Repair and translation runs write the translation files (lib/l10n), while the app ships
 * the copy its own step merges from them (assets/l10n). 125 fixes never reached the app and the tool could not say
 * so: it only knew when a step last ran. `translate.py after_run <folder> app-files --json` (app-files.v1) compares
 * the content per language. It finds the copy itself and keeps it in the tool's data folder; it never writes into
 * the project, runs a step or a model.
 *
 * It follows the project check (and so every saved translation file and every ended run that wrote the project) and a
 * change of the project settings.
 */
import { TRANSLATION_FILES } from "./project";
import { AppFiles, CheckContext, CheckDefinition, CheckFailed } from "../types";

/** Read the answer; anything not app-files.v1 is a failure with one plain line. */
export function parseAppFiles(json: unknown, stderr: string): AppFiles {
  const doc = json as AppFiles | null;
  if (!doc || doc.schema !== "app-files.v1" || !Array.isArray(doc.links)) {
    throw new CheckFailed("The app's copies of the translation files could not be compared.", stderr);
  }
  return doc;
}

/** The check itself. */
export async function runAppFiles(ctx: CheckContext): Promise<AppFiles> {
  // needsFolder keeps the scheduler from calling this without a project; the guard is for direct callers.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  const out = await ctx.cli(["after_run", ctx.project.folder, "app-files", "--json"]);
  return parseAppFiles(out.json, out.stderr);
}

// Start-up, every saved translation file (the app's copy is one too), a change of the project settings and every
// project check. Fix: a repair or translation run did not rerun it: the file watch is paused while such a run writes,
// and the run's end asks only for the project check, so the comparison kept describing the files as they were before.
export const kind: CheckDefinition<AppFiles> = {
  kind: "app_files",
  needsFolder: true,
  run: runAppFiles,
  triggers: { startup: true, files: TRANSLATION_FILES, after: ["projconf", "project"] },
};
