/*
 * Check kind "projconf": the project's translation settings, `translate.py projconf <folder> show
 * --json` (project-config.v1), shown on Audit > Overview beside the language list (owner ruling: the
 * old Project tab's choices sit where they are used).
 *
 * When the tool holds its own changed copy of the settings (`saved.in_hub`), the kind also asks what
 * Save to Project would write (`projconf save --preview --json`, which writes nothing), so the save
 * bar can appear after a change, even after VS Code was restarted.
 */
import { CheckContext, CheckDefinition, CheckFailed, ProjectConfig, ProjectConfigSave } from "../types";
import { PROJECT_FOLDER } from "../../projectFolder";

/** Read the show answer. Exit 1 still prints the document (an unreadable settings file: `error` set). */
export function parseConfig(json: unknown, code: number | null, stderr: string): ProjectConfig {
  const doc = json as ProjectConfig | null;
  const shaped = !!doc && typeof doc === "object" && !!doc.detected && !!doc.config && !!doc.saved;
  // Exit 2 (not a folder) prints nothing; any other shape is not this contract.
  if ((code !== 0 && code !== 1) || !shaped) {
    // A fixed line for the screen; the command's error text goes to the failure log.
    throw new CheckFailed("The project settings could not be read.", stderr);
  }
  // Older answers may lack the lists the screen walks; empty lists keep the screen simple.
  return { ...doc!, names: doc!.names || {}, available: doc!.available || [], disagreements: doc!.disagreements || [],
    error: doc!.error || null };
}

/** The save preview, or null when it is not project-config-save.v1. */
export function parseSave(json: unknown): ProjectConfigSave | null {
  const doc = json as ProjectConfigSave | null;
  return doc && Array.isArray(doc.diff) && Array.isArray(doc.refused) ? doc : null;
}

/** The check itself. */
export async function runProjconf(ctx: CheckContext): Promise<ProjectConfig> {
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  const folder = ctx.project.folder;
  // Two commands one after the other; the save preview is asked only for a copy held by the tool (a gap, never a new total).
  ctx.step?.({ id: "projconf_show", index: 1, total: 2 });
  const shown = await ctx.cli(["projconf", folder, "show", "--json"]);
  const config = parseConfig(shown.json, shown.code, shown.stderr);
  config.save_preview = null;
  // Only a copy held by the tool can differ from the project's file; without one there is nothing to save.
  if (config.saved.in_hub) {
    try {
      ctx.step?.({ id: "projconf_save", index: 2, total: 2 });
      const preview = parseSave((await ctx.cli(["projconf", folder, "save", "--preview", "--json"])).json);
      config.save_preview = preview ? { diff: preview.diff, refused: preview.refused } : null;
    } catch {
      // The save bar is then shown after the next change instead; the settings themselves still show.
      config.save_preview = null;
    }
  }
  return config;
}

// Its own settings file and the files it detects languages from rerun it.
export const kind: CheckDefinition<ProjectConfig> = {
  kind: "projconf",
  run: runProjconf,
  triggers: { files: [`${PROJECT_FOLDER}/**`, "l10n.yaml", "pubspec.yaml", "package.json", "**/*.arb"] },
  needsFolder: true,
};
