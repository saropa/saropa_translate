/*
 * Check kind "brands": the project's brand words and the words the tool suggests adding, for the "Brand words"
 * fold of Setup > Languages (plan Phase 7, Decision 8).
 *
 *   - `translate.py brands list <folder> --json` (brand-list-view.v1): the layers of the list, so the screen can say
 *     which words are kept as written in every language, where each came from and which can be changed;
 *   - `translate.py brands suggest <folder> --json` (brand-suggestions.v1): ranked candidates found in the project's
 *     English texts, each with how many texts use it and example texts.
 *
 * Both only read: neither writes the project or the tool's decision file, and neither loads a model. The kind runs
 * when the Languages page opens (the page lists it in `checks`) and again after a change to the project's settings
 * or to a brand decision (the controller asks for it), so a suggestion list is never older than the last click.
 */
import { CheckContext, CheckDefinition, CheckFailed } from "../types";
import { PROJECT_FOLDER } from "../../projectFolder";

/** One built-in word: `off` says where it is switched off ("project" for this project, "all" for every project). */
export interface BrandShippedRow {
  term: string;
  off: "project" | "all" | null;
}

/** brand-list-view.v1: the layers of the list for one project. */
export interface BrandListDoc {
  schema: "brand-list-view.v1";
  project: string;
  shipped: BrandShippedRow[];
  tool_wide: string[];
  project_terms: string[];
  accepted: string[];
  rejected: string[];
  /** The words masked before translation and checked afterwards (the parser's answer). */
  effective: string[];
}

/** One suggestion of brand-suggestions.v1. */
export interface BrandSuggestionRow {
  term: string;
  /** How many strings use the word. */
  count: number;
  kind: "identifier" | "capitalized";
  examples: string[];
}

/** brand-suggestions.v1. */
export interface BrandSuggestionsDoc {
  schema: "brand-suggestions.v1";
  project: string;
  /** How many English strings were read. */
  strings: number;
  suggestions: BrandSuggestionRow[];
}

/** What the Languages page reads. */
export interface BrandsData {
  list: BrandListDoc;
  suggestions: BrandSuggestionsDoc;
}

/** The list answer; anything not brand-list-view.v1 is a failure with one plain line. */
export function parseList(json: unknown, stderr: string): BrandListDoc {
  const doc = json as BrandListDoc | null;
  if (!doc || doc.schema !== "brand-list-view.v1" || !Array.isArray(doc.shipped) || !Array.isArray(doc.effective)) {
    throw new CheckFailed("The brand words could not be read.", stderr);
  }
  return doc;
}

/** The suggestions answer; anything not brand-suggestions.v1 is a failure with one plain line. */
export function parseSuggestions(json: unknown, stderr: string): BrandSuggestionsDoc {
  const doc = json as BrandSuggestionsDoc | null;
  if (!doc || doc.schema !== "brand-suggestions.v1" || !Array.isArray(doc.suggestions)) {
    throw new CheckFailed("The brand word suggestions could not be read.", stderr);
  }
  return doc;
}

/** The check itself: the list, then the suggestions (one child at a time per kind). */
export async function runBrands(ctx: CheckContext): Promise<BrandsData> {
  // needsFolder keeps the scheduler from calling this without a project; the guard is for direct callers.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  // Two commands one after the other; the scan of every English text is the slow one, so the header names each.
  ctx.step?.({ id: "brands_list", index: 1, total: 2 });
  const listed = await ctx.cli(["brands", "list", ctx.project.folder, "--json"]);
  const list = parseList(listed.json, listed.stderr);
  ctx.step?.({ id: "brands_suggest", index: 2, total: 2 });
  const found = await ctx.cli(["brands", "suggest", ctx.project.folder, "--json"]);
  const suggestions = parseSuggestions(found.json, found.stderr);
  return { list, suggestions };
}

// The list reads the project's own terms from its settings, so a change of the settings file reruns the kind. No
// startup run: the scan reads every English text, so it runs when the page that shows it opens.
export const kind: CheckDefinition<BrandsData> = {
  kind: "brands",
  needsFolder: true,
  run: runBrands,
  triggers: { after: ["projconf"], files: [`${PROJECT_FOLDER}/config.yaml`], maxAgeMs: 120_000 },
};
