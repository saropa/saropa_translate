/*
 * The status levels (style guide 5.4) as the extension needs them: the sidebar and the status bar
 * cannot draw borders, so they use the matching colored codicon and say the word in the tooltip.
 * The screens' side of the same map is dashboard/js/screens/kit.js (STATUS_ICONS).
 *
 * No vscode import: callers wrap these ids in vscode.ThemeIcon and vscode.ThemeColor.
 */

/** Green, yellow, red, and the neutral "being checked". */
export type StatusLevel = "ok" | "attention" | "problem" | "checking";

/** The codicon id and theme color id of each level. */
export const STATUS_ICONS: Readonly<Record<StatusLevel, { icon: string; color: string }>> = {
  ok: { icon: "pass", color: "testing.iconPassed" },
  attention: { icon: "warning", color: "editorWarning.foreground" },
  problem: { icon: "error", color: "editorError.foreground" },
  checking: { icon: "loading~spin", color: "progressBar.background" },
};
