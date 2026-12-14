/*
 * Check kind "after_run" (UI plan 9.6, work item 18): the project's own steps after a translation run, for the
 * "After translation finishes" section of Setup > Languages.
 *
 *   - `translate.py after_run <folder> list --json` (after-run-steps.v1): each step, whether it is allowed and set
 *     to run automatically on this PC, and its last result;
 *   - `translate.py after_run <folder> presets --json` (after-run-presets.v1): the ready-made steps the screen
 *     offers to add (Saropa Contacts' upload), with `suggested` when the folder looks like their project;
 *   - `translate.py after_run <folder> interpreters --json` (after-run-interpreters.v1, work item 18b): the Pythons on
 *     this PC with their versions, only when a step is a project script (each install is asked its version).
 *
 * Both only read: neither runs a step, writes the project or loads a model (docs/contracts/after-run.v1.md).
 * A failed presets read leaves `presets` empty rather than failing the list, so one part never hides the other.
 */
import { AfterRunInstall, AfterRunInterpreters, AfterRunPresets, AfterRunSteps, CheckContext, CheckDefinition, CheckFailed } from "../types";
import { PROJECT_FOLDER } from "../../projectFolder";

/** What the Languages page reads. */
export interface AfterRunData {
  list: AfterRunSteps;
  presets: AfterRunPresets["presets"];
  /**
   * The Pythons on this PC with their versions (18b), for a project script's Python list. Read only when the list
   * has a script step (asking every install takes a moment); empty otherwise or when the read failed, and the
   * list then still offers the default and Browse.
   */
  interpreters?: AfterRunInstall[];
}

/** Read the list answer; anything not after-run-steps.v1 is a failure with one plain line. */
export function parseSteps(json: unknown, stderr: string): AfterRunSteps {
  const doc = json as AfterRunSteps | null;
  // Exit 1 with a document is a list that names its own problem (`error`): the screen shows it with its fix.
  if (!doc || doc.schema !== "after-run-steps.v1" || !Array.isArray(doc.steps)) {
    throw new CheckFailed("The steps after translation could not be read.", stderr);
  }
  return doc;
}

/** The check itself: the list, then the presets (one child at a time per kind). */
export async function runAfterRun(ctx: CheckContext): Promise<AfterRunData> {
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  // Up to three commands one after the other; the header names the one that is slow. The total stays 3 when the
  // interpreters are not asked (a command-only project), so a skipped step leaves a gap and the total never changes.
  ctx.step?.({ id: "after_run_list", index: 1, total: 3 });
  const listed = await ctx.cli(["after_run", ctx.project.folder, "list", "--json"]);
  const list = parseSteps(listed.json, listed.stderr);
  let presets: AfterRunPresets["presets"] = [];
  try {
    ctx.step?.({ id: "after_run_presets", index: 2, total: 3 });
    const offered = await ctx.cli(["after_run", ctx.project.folder, "presets", "--json"]);
    const doc = offered.json as AfterRunPresets | null;
    // Only a well-formed answer is offered; anything else simply offers no preset.
    presets = offered.code === 0 && doc?.schema === "after-run-presets.v1" && Array.isArray(doc.presets) ? doc.presets : [];
  } catch {
    presets = [];
  }
  let interpreters: AfterRunInstall[] = [];
  // Only a project with a Python script needs the installs; a command-only project never asks them.
  if (list.steps.some((s) => s.kind === "script")) {
    try {
      ctx.step?.({ id: "after_run_interpreters", index: 3, total: 3 });
      const found = await ctx.cli(["after_run", ctx.project.folder, "interpreters", "--json"]);
      const doc = found.json as AfterRunInterpreters | null;
      interpreters = found.code === 0 && doc?.schema === "after-run-interpreters.v1" && Array.isArray(doc.interpreters) ? doc.interpreters : [];
    } catch {
      // The list still offers the default Python and Browse, so a failed read hides nothing that cannot be reached.
      interpreters = [];
    }
  }
  return { list, presets, interpreters };
}

// The steps live in the project's settings, so they follow the settings check and a change of the settings file.
export const kind: CheckDefinition<AfterRunData> = {
  kind: "after_run",
  needsFolder: true,
  run: runAfterRun,
  triggers: { after: ["projconf"], files: [`${PROJECT_FOLDER}/config.yaml`] },
};
