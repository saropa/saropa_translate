/*
 * The addresses a link from outside VS Code can use: "vscode://saropa.saropa-translate/<path>".
 * scripts/.shared/hub/linkmark.py writes them into terminal output and Markdown reports:
 *
 *   /openScreen/<id>   a screen (section) or tab id: opens that screen
 *   /openLastLog       the newest run log
 *   /open?tab=<id>     the older browser-page form (the dashboard's "[words](tab:ID)" links)
 *
 * The extension id in the authority is publisher.name from package.json ("saropa.saropa-translate"), which
 * linkmark.py's EXTENSION_ID repeats; VS Code routes the address to this extension by that id, so the handler only
 * ever sees the path and query. This module is pure (no vscode import) so the parsing is unit-testable; extension.ts
 * registers the one UriHandler (VS Code allows one per extension) and acts on the parsed result.
 */
import { parseUriTab } from "./deepLinks";
import { SectionId, TabId, isSectionId, tabOfLink } from "./screens/protocol";

/** What an address asks for. "unknown" is anything not served, so the caller can say so instead of doing nothing. */
export type UriTarget =
  | { kind: "screen"; id: SectionId | TabId; section?: string }
  | { kind: "log" }
  | { kind: "unknown" };

/** The one result for an address that names nothing this extension serves. */
const UNKNOWN: UriTarget = { kind: "unknown" };

/**
 * Parses the path and query of an incoming address. The screen id is checked against the single list of screens in
 * screens/protocol (tab ids, screen ids, and retired tab ids that still map to their successor), never a copy of it,
 * so a new tab works as a link without a change here. A link can therefore do no more than show a screen or the log.
 */
export function parseUriTarget(path: string, query = ""): UriTarget {
  // The newest-log address takes no id; anything after it is not the address linkmark.py writes.
  if (path === "/openLastLog") {
    return { kind: "log" };
  }
  const screen = /^\/openScreen\/([^/]+)$/.exec(path);
  if (screen) {
    // Exactly one segment: a deeper path ("/openScreen/a/b") is refused rather than read as its first part.
    const id = screen[1];
    // A screen (section) id or a tab id; tabOfLink also maps a retired id (overview) to the tab that replaced it.
    const known = isSectionId(id) ? id : tabOfLink(id);
    // "?section=files" (linkmark.py, "tab:languages#files"): one word; anything else is ignored, not refused.
    const section = /(?:^|&)section=([\w-]{1,40})(?:&|$)/.exec(query)?.[1];
    return known ? { kind: "screen", id: known, ...(section ? { section } : {}) } : UNKNOWN;
  }
  // The older "/open?tab=ID" form keeps working: same list, same rule.
  const legacy = parseUriTab(path, query);
  const tab = legacy ? tabOfLink(legacy) : null;
  return tab ? { kind: "screen", id: tab } : UNKNOWN;
}
