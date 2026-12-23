/*
 * The check rating (n/10) as a screen draws it, from the two places it comes from: the measured store (a model row on
 * Setup > Engine and Setup > Models: `engines status` `measured.rating`) and a Compare Models report (`bench-report.v1`
 * `ratings`, docs/contracts/bench-rating.v1.md). One shape for both, so the one drawing code (dashboard
 * `SaropaBench.rating`) shows a rating the same way wherever it is.
 *
 * Owner rulings kept here: the rating is the post-repair hard-check correctness, per model and per language, with no
 * model judge and no native check; a rating under the minimum of strings, or none, is `value: null` (the screen draws
 * a gray "not tested", never 0); the fixed sentence about what the score measures always travels with it; no vendor
 * figure ever enters (the store's vendor records are not read here). No vscode import.
 */
import type { BenchRatings, RatingCell, RatingModel, RatingNoteLine } from "../checks/kinds/bench";
import type { CliRating } from "../checks/kinds/engines";

/** The line key of the fixed sentence ("The score measures that placeholders, plural forms and structure survive..."). */
export const SCOPE_KEY = "bench.rating.scope";
/** The "all N strings passed" line: the rating line already says it, so it is not listed again. */
const CLEAN_KEY = "bench.rating.clean";

/** One language's rating with its note sentences. */
export interface RatingLanguageView {
  locale: string;
  /** The rating out of 10, or null: not tested. */
  value: number | null;
  tested: number | null;
  passed: number | null;
  /** Strings whose spaces or line breaks the automatic fix restored; null when the source does not say. */
  repaired: number | null;
  /** Plain sentences, most strings first; a missing Hebrew plural form is a line of its own. */
  notes: string[];
}

/** A rating as the screen draws it. */
export interface RatingView {
  value: number | null;
  tested: number | null;
  passed: number | null;
  repaired: number | null;
  date: string | null;
  label: string | null;
  languages: RatingLanguageView[];
  /** The overall note sentences, without the fixed sentence. */
  notes: string[];
  /** The fixed sentence, the (i) note of every rating. */
  scope: string;
}

/** The sentences of note lines without the fixed sentence (the (i) holds that one). */
function sentences(lines: readonly RatingNoteLine[] | undefined): string[] {
  return (lines || []).filter((l) => l.key !== SCOPE_KEY && l.key !== CLEAN_KEY && l.text).map((l) => l.text);
}

/** The fixed sentence of a note, or "" when the note has none. */
function scopeOf(lines: readonly RatingNoteLine[] | undefined): string {
  return (lines || []).find((l) => l.key === SCOPE_KEY)?.text || "";
}

/** The view of a rating the measured store holds; null when the model has none (not tested). */
export function fromStore(rating: CliRating | null | undefined): RatingView | null {
  if (!rating) {
    return null;
  }
  return {
    value: typeof rating.value === "number" ? rating.value : null,
    tested: rating.tested ?? null, passed: rating.passed ?? null, repaired: null,
    date: rating.date ?? null, label: rating.label ?? null,
    languages: (rating.languages || []).map((l) => ({
      locale: l.locale, value: typeof l.value === "number" ? l.value : null, tested: l.tested ?? null, passed: l.passed ?? null,
      repaired: null, notes: l.notes || [],
    })),
    notes: rating.notes || [], scope: rating.scope || "",
  };
}

/** One rating cell of a report as a language's view. */
function cellView(locale: string, cell: RatingCell): RatingLanguageView {
  return {
    locale, value: typeof cell.rating === "number" ? cell.rating : null, tested: cell.tested, passed: cell.passed,
    repaired: cell.repaired ?? null, notes: sentences(cell.note),
  };
}

/** The view of one model's rating in a Compare Models report. */
export function fromReport(model: RatingModel, date: string | null): RatingView {
  const overall = model.overall;
  return {
    value: typeof overall.rating === "number" ? overall.rating : null,
    tested: overall.tested, passed: overall.passed, repaired: overall.repaired ?? null,
    date, label: null,
    languages: Object.entries(model.languages || {}).map(([locale, cell]) => cellView(locale, cell)),
    notes: sentences(overall.note),
    // A report's overall note always ends with the fixed sentence; any language's note does too.
    scope: scopeOf(overall.note) || scopeOf(Object.values(model.languages || {})[0]?.note),
  };
}

/** One candidate's paired comparison with the default, as the screen draws it. */
export interface PairedView {
  /** Strings both models answered. */
  paired: number;
  wins: number;
  losses: number;
  /** Strings both passed or both failed. */
  ties: number;
  /** Strings only one of the two answered (counted apart, never ties). */
  unpaired: number;
  verdict: string;
  /** Each language's counts, for the fold. */
  languages: { locale: string; wins: number; losses: number; ties: number; verdict: string }[];
}

/** The paired comparison of a report model; null for the default itself and for a run with no default result. */
export function pairedView(model: RatingModel): PairedView | null {
  const p = model.paired;
  if (!p) {
    return null;
  }
  const ties = (c: { ties_pass: number; ties_fail: number }) => c.ties_pass + c.ties_fail;
  return {
    paired: p.overall.paired, wins: p.overall.wins, losses: p.overall.losses, ties: ties(p.overall),
    unpaired: p.overall.unpaired_candidate + p.overall.unpaired_default, verdict: p.overall.verdict,
    languages: Object.entries(p.languages || {}).map(([locale, c]) => ({
      locale, wins: c.wins, losses: c.losses, ties: ties(c), verdict: c.verdict })),
  };
}

/** What a Compare Models screen needs of a report's ratings besides each model's own parts. */
export interface RatingsInfo {
  /** The reference model's name. */
  defaultName: string;
  /** Strings per model on the fixed row set, and whether every model answered the same ones. */
  rows: number;
  sameRows: boolean;
  minimum: number;
  /** Plural forms each language needs, with whether a local CLDR copy confirmed them (Hebrew first). */
  plural: { locale: string; forms: string[]; checked: string | null }[];
}

/** The report-level facts of the ratings; null when the run has none. */
export function infoOf(ratings: BenchRatings | null | undefined): RatingsInfo | null {
  if (!ratings) {
    return null;
  }
  const reference = ratings.models.find((m) => m.is_default);
  const rules = ratings.models[0]?.plural_rules || {};
  return {
    defaultName: reference?.name || ratings.default, rows: ratings.row_set?.rows ?? 0,
    sameRows: ratings.row_set?.same_rows_for_every_model !== false, minimum: ratings.minimum,
    plural: Object.entries(rules).map(([locale, rule]) => ({
      locale, forms: rule.categories || [],
      // Only a rule a local CLDR copy confirmed names its release; the rest says nothing it cannot back.
      checked: rule.status === "verified" ? rule.local_cldr?.cldr ?? null : null })),
  };
}
