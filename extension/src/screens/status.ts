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
 * The only setup states that are red: something that was meant to work is broken. Everything else that
 * is open on a Setup screen is installed-but-stopped, fixable or not set up yet, which is a warning.
 * Codes are the Settings tab's setup details plus the few states the Engines tab and sidebar name.
 */
const SETUP_FAILURES: ReadonlySet<string> = new Set([
  // A check that did not finish.
  "check.failed",
  // The project's translation files exist but could not be read.
  "files.failed",
  // The extension's own tool files are gone.
  "unavailable.no_tool",
  // A downloaded model with a damaged or missing file.
  "setup.models.blob_missing",
]);

/** The level of an open (not "ok") setup state: the one place that decides red against yellow. */
export function setupLevel(code: string): "attention" | "problem" {
  return SETUP_FAILURES.has(code) ? "problem" : "attention";
}

/** The codicon id and theme color id of each level. */
export const STATUS_ICONS: Readonly<Record<StatusLevel, { icon: string; color: string }>> = {
  ok: { icon: "pass", color: "testing.iconPassed" },
  attention: { icon: "warning", color: "editorWarning.foreground" },
  problem: { icon: "error", color: "editorError.foreground" },
  checking: { icon: "loading~spin", color: "progressBar.background" },
};
