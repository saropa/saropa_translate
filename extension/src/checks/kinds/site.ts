/*
 * Check kind "site": what a website project has, for Translate > Website (the `site` command, schema site.v1).
 *
 *   - `translate.py site <folder> status --json`: the translation files (catalogs) of the site, the languages and the
 *     publish gate (the share of a language's words that must be translated before its pages ship);
 *   - `translate.py site <folder> scope --json`: which translation files a translation run skips, read only.
 *
 * Both only read: neither writes the project, loads a model or starts a translation (writing is `--apply`, which only a
 * click on a card of the tab sends). A failed scope read leaves `scope` empty rather than failing the status, so one
 * part never hides the other: a project without a website resource still shows its files and its gate.
 *
 * No vscode import.
 */
import { PROJECT_FOLDER } from "../../projectFolder";
import { CheckContext, CheckDefinition, CheckFailed } from "../types";

/** A notice or problem of a site document: the sentence (what, why, what to do), the file it names and an own fix. */
export interface SiteNote {
  text: string;
  path: string | null;
  fix?: string;
}

/** One language's verdict against the publish bar. */
export interface SiteGateRow {
  locale: string;
  started: boolean;
  /** Whole percent of the language's words that are translated. */
  percent: number;
  ships: boolean;
  /** Words still needed to reach the bar; 0 when the language ships. */
  short_by_words: number;
  /** Plain words: where the language stands and the next step. */
  message: string;
}

/** One translation file of the site (a page's texts, or the generated pages' texts). */
export interface SiteCatalogRow {
  stem: string;
  in_scope: boolean;
  default_excluded: boolean;
  /** Texts stored on disk; null when the file was never extracted. */
  texts: number | null;
  path: string;
}

/** The `site status` document. */
export interface SiteStatus {
  schema: "site.v1";
  action: "status";
  project: string;
  applied: boolean;
  catalogs: SiteCatalogRow[];
  /** The publish bar as a ratio (0.9 is 90 percent). */
  bar: number;
  gate: SiteGateRow[];
  problems: SiteNote[];
  /** "not_applicable" when the project has no website (no `site` block); absent for a website project. */
  status?: "not_applicable";
  /** For not_applicable: the plain sentence (no website here, and which fields a site block needs). */
  message?: string;
}

/** The `site scope` document: what a translation run skips. */
export interface SiteScope {
  schema: "site.v1";
  action: "scope";
  project: string;
  /** The website resource whose runs the choice shapes. */
  resource: string;
  /** The files a translation run skips now. */
  skipped: string[];
  /** The files the site itself skips unless asked (its own starting point). */
  default_skipped: string[];
  catalogs: { stem: string; skipped: boolean }[];
  written: boolean;
}

/** What the check gives the tab. */
export interface SiteData {
  status: SiteStatus;
  /** Null when the scope could not be read (the project has no website resource); the tab then says what to do. */
  scope: SiteScope | null;
  /** The sentence of the refused scope read, shown in the scope card with its fix. */
  scopeRefused: string | null;
  /**
   * The sentence of a project that has no website (an app project), else null. This is a normal state, not a failure:
   * the tab shows it as neutral information and offers no website cards.
   */
  notApplicable: string | null;
}

/** Read a site document of one action; anything that is not site.v1 is a failure with one plain line. */
export function parseSite<T extends { schema: string; action: string }>(json: unknown, action: string, stderr: string, fallback: string): T {
  const doc = json as (T & { refused?: unknown }) | null;
  // A refusal (exit 1 or 2 with --json) carries the sentence that says what failed, why and what to do.
  if (doc && typeof doc.refused === "string" && doc.refused) {
    throw new CheckFailed(doc.refused, stderr);
  }
  if (!doc || doc.schema !== "site.v1" || doc.action !== action) {
    throw new CheckFailed(fallback, stderr);
  }
  return doc;
}

/** The check itself: the status, then the scope (one child at a time per kind). */
export async function runSite(ctx: CheckContext): Promise<SiteData> {
  // needsFolder keeps the scheduler from calling this without a project; the guard is for direct callers.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  const folder = ctx.project.folder;
  // Two commands one after the other; the header names the one that is slow.
  ctx.step?.({ id: "site_status", index: 1, total: 2 });
  const out = await ctx.cli(["site", folder, "status", "--json"]);
  const status = parseSite<SiteStatus>(out.json, "status", out.stderr, "The website could not be read.");
  // A project with no site block answers "not_applicable" (exit 0). Stop here: the scope read would only be refused,
  // and the empty lists keep every consumer of the status safe.
  if (status.status === "not_applicable") {
    return { status: { ...status, catalogs: [], gate: [], problems: [] }, scope: null, scopeRefused: null,
      notApplicable: status.message || "This project has no website, so there is nothing to check here." };
  }
  if (!Array.isArray(status.catalogs) || !Array.isArray(status.gate)) {
    throw new CheckFailed("The website could not be read.", out.stderr);
  }
  try {
    ctx.step?.({ id: "site_scope", index: 2, total: 2 });
    const read = await ctx.cli(["site", folder, "scope", "--json"]);
    const doc = read.json as (SiteScope & { refused?: unknown }) | null;
    if (doc && doc.schema === "site.v1" && doc.action === "scope" && Array.isArray(doc.skipped)) {
      return { status, scope: doc, scopeRefused: null, notApplicable: null };
    }
    return { status, scope: null, scopeRefused: typeof doc?.refused === "string" ? doc.refused : null, notApplicable: null };
  } catch {
    // The status already says what the site has; the scope card tells the person to read again.
    return { status, scope: null, scopeRefused: null, notApplicable: null };
  }
}

// The site's settings live in the project's settings file, so the kind follows the settings check and a change of the
// file; a write on the tab asks for a new read itself (the pages and texts are not watched).
export const kind: CheckDefinition<SiteData> = {
  kind: "site",
  needsFolder: true,
  run: runSite,
  triggers: { after: ["projconf"], files: [`${PROJECT_FOLDER}/config.yaml`] },
};
