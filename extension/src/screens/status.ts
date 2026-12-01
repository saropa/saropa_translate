/*
 * The status levels (style guide 5.4) as the extension needs them: the sidebar and the status bar
 * cannot draw borders, so they use the matching colored codicon and say the word in the tooltip.
 * The screens' side of the same map is dashboard/js/screens/kit.js (STATUS_ICONS).
 *
 * No vscode import: callers wrap these ids in vscode.ThemeIcon and vscode.ThemeColor.
 */

/** Green, yellow, red, and the neutral "being checked". */
export type StatusLevel = "ok" | "attention" | "problem" | "checking";

/**
 * The setup states that are red: something that was meant to work is broken. Codes are the Settings
 * tab's setup details (hub/setup) plus the few states the Engines tab and sidebar name.
 */
export const SETUP_FAILURES: ReadonlySet<string> = new Set([
  // A check that did not finish.
  "check.failed",
  // The project's translation files exist but could not be read.
  "files.failed",
  // The extension's own tool files are gone.
  "unavailable.no_tool",
  // A downloaded model with a damaged or missing file.
  "setup.models.blob_missing",
  // A part of the setup check itself broke, so that part's state is not known at all.
  "setup.probe_failed",
]);

/**
 * The open setup states that are yellow: installed but stopped, fixable, not set up yet or not
 * checked. Listed one by one so that a new code has to be put in one of the two sets;
 * sidebar.test.ts reads the codes from their sources and fails on one that is in neither.
 */
export const SETUP_WARNINGS: ReadonlySet<string> = new Set([
  // Named by the extension (Engines tab and sidebar).
  "ollama.missing", "ollama.stopped",
  "models.not_installed", "models.too_big", "files.no_files",
  "unavailable.no_python", "unavailable.old_python",
  // Details of `setup check` (hub/setup).
  "setup.folder.missing", "setup.folder.unset", "setup.folder.not_a_folder",
  "setup.folder.in_project", "setup.folder.not_absolute",
  "setup.ollama.missing", "setup.ollama.unknown", "setup.ollama.network_exposed",
  "setup.ollama.not_running", "setup.ollama.running_unknown",
  "setup.python.old", "setup.python.unknown", "setup.nvidia_smi.missing", "setup.nvidia_smi.unknown",
  "setup.models.none_selected", "setup.models.missing", "setup.models.unknown",
  "setup.env.models_differ", "setup.env.models_in_project", "setup.env.models_in_project_unused",
  "setup.gpu.sysmem_fallback", "setup.keys.absent", "setup.keys.unreadable", "setup.keys.unknown",
  "setup.storage.engines_differ", "setup.storage.cache_differ", "setup.update.available",
  "setup.gap.other",
]);

/**
 * The level of an open (not "ok") setup state: the one place that decides red against yellow. Only a
 * code listed as a warning is yellow. Fix (review): an unlisted code fell through to yellow, so a
 * new failure looked like a mere warning; it is red until someone classifies it.
 */
export function setupLevel(code: string): "attention" | "problem" {
  return SETUP_WARNINGS.has(code) ? "attention" : "problem";
}

/** The codicon id and theme color id of each level. */
export const STATUS_ICONS: Readonly<Record<StatusLevel, { icon: string; color: string }>> = {
  ok: { icon: "pass", color: "testing.iconPassed" },
  attention: { icon: "warning", color: "editorWarning.foreground" },
  problem: { icon: "error", color: "editorError.foreground" },
  checking: { icon: "loading~spin", color: "progressBar.background" },
};
