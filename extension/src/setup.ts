/*
 * Prerequisites: the WS22 setup check and its fixes, surfaced in VS Code (owner, 2026-11-29: the
 * extension manages prerequisites as the original scripts did, always with the user's permission).
 *
 * The checks and the fixes are the Python core's (hub/setup, translate.py setup); the extension only
 *   - runs the read-only `translate.py setup check --json` when it starts and before Run now or
 *     Resume, and tells the user when something needs attention;
 *   - shows each fixable item's preview (and download size) before anything changes;
 *   - applies a fix only after a click: through the daemon's setup.apply with confirmed_by "click"
 *     when the daemon runs, or by opening a terminal with `translate.py setup fix <item>`, where
 *     the CLI asks for a typed "yes" itself (R30: piped input never confirms).
 */
import * as path from "path";

import { reportError, t as tr } from "./errorReport";
import { Translate } from "./types";

/** One setup item as `setup check --json` writes it (hub.setup SetupItem.as_dict). */
export interface SetupItem {
  item_id: string;
  state: "ok" | "fixable" | "instructions" | "unknown";
  detail: string;
  params: Record<string, unknown>;
  preview: string[];
  instructions: string[];
  /** The same lines with a marker: `copy` is the literal to paste (command, path, variable name), null for prose. */
  steps?: { text: string; copy: string | null }[];
  needs_admin: boolean;
  download_bytes: number | null;
  fix_kind: string | null;
}

/** Item states that need the user (hub/setup OK, FIXABLE, INSTRUCTIONS, UNKNOWN). */
const ATTENTION = new Set(["fixable", "instructions"]);

/** Parse the check's output; null when it is not the list of items (a crash, a missing profile). */
export function parseItems(stdout: string): SetupItem[] | null {
  let failure: unknown = null;
  try {
    const data = JSON.parse(stdout);
    // Every entry must name its item and state, or the page would show items nobody checked.
    if (Array.isArray(data) && data.every((i) => i && typeof i.item_id === "string" && typeof i.state === "string")) {
      return data as SetupItem[];
    }
    failure = new Error("setup check output is not a list of items");
  } catch (err) {
    // Not JSON: the check printed a message instead (for example no stored PC profile yet).
    failure = err;
  }
  // Either way the caller shows "setup unavailable" with no reason; the head of what the check printed goes to the log.
  // Quiet: that line in the setup card is the person's notice, so no second notification.
  reportError("setup check output", failure, {
    what: tr("The setup check printed something that could not be read."),
    todo: tr("Open [the log](log:last) to see what it printed."), stderrTail: stdout.slice(0, 2000), severity: "warning", quiet: true });
  return null;
}

/** Items the user should act on: fixable ones (a click fixes them) and ones with instructions. */
export function needsAttention(items: readonly SetupItem[]): SetupItem[] {
  return items.filter((i) => ATTENTION.has(i.state));
}

/** Items a click can fix. */
export function fixable(items: readonly SetupItem[]): SetupItem[] {
  return items.filter((i) => i.state === "fixable");
}

/**
 * The read-only check command line. *updates* adds --updates, which looks up newer Ollama and
 * Python versions in winget's source (WS22), so an out-of-date tool shows as an upgrade to fix.
 */
export function checkCommand(repo: string, python: string[], dataOverride: string, updates: boolean): { file: string; args: string[] } {
  const args = [...python.slice(1), path.join(repo, "scripts", "translate.py"), "setup", "check", "--json"];
  // An explicit data folder goes to the CLI the same way as for the report.
  if (dataOverride.trim()) {
    args.push("--settings-dir", dataOverride.trim());
  }
  if (updates) {
    args.push("--updates");
  }
  return { file: python[0], args };
}

/** The fix command line a terminal runs; the CLI itself shows the preview and asks for "yes". */
export function fixCommand(repo: string, python: string[], dataOverride: string, itemId: string, updates: boolean): string[] {
  const args = [...python, path.join(repo, "scripts", "translate.py"), "setup", "fix", itemId];
  if (dataOverride.trim()) {
    args.push("--settings-dir", dataOverride.trim());
  }
  // An upgrade item exists only when the check looked for updates; the fix must look the same way.
  if (updates) {
    args.push("--updates");
  }
  return args;
}

/** A command line as one terminal text, each part quoted for PowerShell and POSIX shells alike. */
export function terminalText(parts: readonly string[]): string {
  // Single quotes are literal in both shells; a single quote inside is doubled (PowerShell) - item ids have none.
  const quoted = parts.map((p) => (/^[A-Za-z0-9_./:\\-]+$/.test(p) ? p : `'${p.replace(/'/g, "''")}'`));
  // PowerShell needs the call operator to run a quoted program path.
  return (quoted[0].startsWith("'") ? "& " : "") + quoted.join(" ");
}

/** The consent text for one fix: its preview lines and, for a download, the size, before any click. */
export function consentText(item: SetupItem, t: Translate): string {
  // The preview lines say what changes; the item's id is the tool's own name for it and is never shown (style
  // guide 7.15).
  const lines = [t("Apply this setup fix?")].concat(item.preview.map((l) => "• " + l));
  const size = typeof item.params.size === "string" ? item.params.size : "";
  if (item.download_bytes !== null && size) {
    lines.push(t("Download size: {size}", { size }));
  }
  if (item.needs_admin) {
    lines.push(t("This fix needs administrator rights."));
  }
  return lines.join("\n");
}

/** The notification text for a check that found items to act on. */
export function attentionText(items: readonly SetupItem[], t: Translate): string {
  const fix = fixable(items).length;
  const manual = items.length - fix;
  return t("Translation setup: {fix} item(s) can be fixed with a click, {manual} need steps by hand.", { fix, manual });
}
