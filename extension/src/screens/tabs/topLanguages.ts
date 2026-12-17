/**
 * The "Add Top 10 Languages" and "Add Top 20 Languages" lists, written once (single source of truth): the page's
 * buttons, the click handler and the tests all read this module.
 *
 * Ranking: total speakers (first plus second language), Ethnologue 2024 order, limited to the languages this tool can
 * translate into. English is left out because it is the source language. The top 10 is a prefix of the top 20, so a
 * person who adds 10 and later 20 only gets the next ten. The figures are rounded sources, so neighbors with close
 * counts (Tamil, Vietnamese, Korean, Persian) may swap places in other tables; the order below is the one chosen here.
 *
 * Judgment calls: the bare tags are used for Chinese ("zh", Mandarin: the largest variety), Spanish ("es") and
 * Portuguese ("pt"), because the project then picks its own regional base; Arabic is "ar" (Modern Standard); Persian is
 * "fa" (Western Persian); Indonesian is "id" (Malay is ranked lower). Every code must also be in the project's
 * `available` list to be offered, so a code the tool does not support is skipped, never forced.
 */

/** The ranked language tags, most speakers first (top 10 is the first ten, top 20 all twenty). */
export const TOP_LANGUAGES: readonly string[] = [
  "zh", "hi", "es", "fr", "ar", "bn", "pt", "ru", "ur", "id",
  "de", "ja", "tr", "ta", "vi", "ko", "fa", "it", "th", "pl",
];

/** The two list sizes the page offers. */
export type TopCount = 10 | 20;

/** What one button needs: the languages a click would add, and those of its list the project already has. */
export interface TopLanguagesChoice {
  count: TopCount;
  /** Tags a click adds: in the list, offered by the tool, not already in the project. */
  add: string[];
  /** The list's languages the project already has, with the names to show. */
  included: { locale: string; name: string }[];
}

/** The language subtag of a tag, lower case ("pt_BR" and "pt-br" are both "pt"), as the hub reduces tags. */
function primary(tag: string): string {
  return tag.replace(/_/g, "-").toLowerCase().split("-")[0];
}

/**
 * Work out one button from the project's own languages and the languages the tool offers to add. Duplicates are
 * impossible: a project that already has a language under any tag (pt-BR counts as Portuguese, es-419 as Spanish)
 * is never offered that language again, so the list never adds a second variety by accident; a tag the tool does not
 * offer is skipped. `names` gives the display name of a project tag (keys folded to lower case; falls back to the tag).
 */
export function topLanguagesChoice(count: TopCount, projectLocales: readonly string[],
  available: readonly { locale: string; name: string }[], names: ReadonlyMap<string, string> = new Map()): TopLanguagesChoice {
  // The project's tag for each language it already has (the first one listed wins).
  const have = new Map<string, string>();
  for (const tag of projectLocales) {
    if (!have.has(primary(tag))) { have.set(primary(tag), tag); }
  }
  // Fix: offered tags are folded (case, "_" to "-") like the project side, so a differently spelled
  // offered tag no longer makes a listed language silently skipped.
  const offered = new Set(available.map((a) => a.locale.replace(/_/g, "-").toLowerCase()));
  const add: string[] = [];
  const included: { locale: string; name: string }[] = [];
  for (const tag of TOP_LANGUAGES.slice(0, count)) {
    const own = have.get(primary(tag));
    if (own !== undefined) {
      // Shown by the project's own tag, so "Portuguese (Brazil) (pt-BR)" says which variety satisfied "pt".
      included.push({ locale: own, name: names.get(own.replace(/_/g, "-").toLowerCase()) || available.find((a) => a.locale === own)?.name || own });
    } else if (offered.has(tag)) {
      add.push(tag);
    }
  }
  return { count, add, included };
}
