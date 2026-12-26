/*
 * Translate > Website, the pure part: argument lists of the `site` command, the parsing of its documents (site.v1) into
 * what the screen draws, and the checks that keep a document's words from becoming a command.
 *
 * Why a model of its own: tabs/website.ts is the controller (what a click does); everything here is a function of plain
 * values, so the tests read each card's rows without a window, a run or a model. Nothing here starts a process.
 *
 * Rules this file keeps (owner rulings, style guide 7.11 and 7.15):
 *   - a document's `refused` sentence is the sentence shown for a failure: what failed, why and what to do;
 *   - a warning always carries a fix sentence, a language below the publish bar always carries its next step;
 *   - the German test run command comes from the plan, but the extension only starts it after a shape check
 *     (safeRunArgs), so a document can never smuggle another command into a model run.
 *
 * No vscode import.
 */
import { SiteGateRow, SiteNote } from "../../checks/kinds/site";
import { Translate } from "../../types";

/** The cards that run one `site` action each: the page texts, the pages, the sitemap and the four generators. */
export const ACTION_CARDS = ["texts", "build", "sitemap", "emergency", "articles", "carousel", "feed"] as const;
export type ActionCard = typeof ACTION_CARDS[number];

/** The generators the `site generate` command knows (a card each, inside the Generators card). */
export const GENERATORS = ["emergency", "articles", "carousel", "feed"] as const;
export type GeneratorName = typeof GENERATORS[number];

/** True for a card name a click may name (messages from the screen are untrusted). */
export function isActionCard(value: unknown): value is ActionCard {
  return typeof value === "string" && (ACTION_CARDS as readonly string[]).includes(value);
}

/** The anchor (card slot on the screen) that owns a card's run bar, question and result. */
export function cardAnchor(card: ActionCard | "scope" | "test" | "intro" | "gate"): string {
  return "web:" + card;
}

/** The test run's bounds: the same as the command's (MAX_COUNT and DEFAULT_COUNT in hub/site/test_run.py). */
export const TEST_MIN = 1;
export const TEST_MAX = 50;
export const TEST_DEFAULT = 10;
/** The page the sample is taken from when none is picked, and the language of the test (the command's defaults). */
export const TEST_STEM = "index";
export const TEST_LOCALE = "de";

// ---- argument lists -------------------------------------------------------------------------------------------------

/**
 * The `site` arguments of one action card. `apply` writes; without it the command only says what it would do (a
 * preview). `updateSource` adds the language links to the English pages and only the build takes it.
 */
export function actionArgs(folder: string, card: ActionCard, apply: boolean, updateSource = false): string[] {
  const tail = [...(apply ? ["--apply"] : []), "--json"];
  if (card === "texts") {
    return ["site", folder, "extract", ...tail];
  }
  if (card === "build") {
    return ["site", folder, "build", ...(updateSource ? ["--update-source"] : []), ...tail];
  }
  if (card === "sitemap") {
    return ["site", folder, "sitemap", ...tail];
  }
  return ["site", folder, "generate", card, ...tail];
}

/**
 * The `site scope` arguments. `skip` null only reads; a list writes the files a translation run skips, and an empty
 * list clears the choice (the command takes one empty value for that, so the list is never silently dropped).
 */
export function scopeArgs(folder: string, skip: string[] | null): string[] {
  if (skip === null) {
    return ["site", folder, "scope", "--json"];
  }
  return ["site", folder, "scope", ...(skip.length ? skip.flatMap((s) => ["--set", s]) : ["--set", ""]), "--json"];
}

/** The plan of the German test run: its texts and the command that runs them (never started by this call). */
export function planArgs(folder: string, stem: string, count: number): string[] {
  return ["site", folder, "test_run", "--catalog", stem, "--count", String(count), "--json"];
}

/** The check of the test run's result, for the texts the plan named. */
export function verifyArgs(folder: string, stem: string, locale: string, keys: readonly string[]): string[] {
  return ["site", folder, "test_run", "--verify", "--catalog", stem, "--locale", locale, ...keys.flatMap((k) => ["--key", k]), "--json"];
}

/** A count from the screen, kept inside the command's bounds (an untrusted number may be anything). */
export function clampCount(value: unknown): number {
  const n = typeof value === "number" ? Math.floor(value) : Number.parseInt(String(value), 10);
  return Number.isFinite(n) ? Math.min(TEST_MAX, Math.max(TEST_MIN, n)) : TEST_DEFAULT;
}

/**
 * The run arguments of the test, taken from the plan only when they have exactly the shape the plan promises:
 * `run PROJECT --locale TAG (--key K)... --limit N`, naming the planned keys and nothing else. Anything else is null,
 * and the screen then offers only the command to copy. Why: the arguments come from a document, and they start a model
 * run behind the owner's click, so the click must never start something the document merely worded.
 */
export function safeRunArgs(args: unknown, keys: readonly string[], locale: string): string[] | null {
  if (!Array.isArray(args) || !args.every((a) => typeof a === "string")) {
    return null;
  }
  const list = args as string[];
  // run, project, --locale, tag, then a --key per text, then --limit and its count.
  const expected = keys.length;
  if (list.length !== 4 + 2 * expected + 2 || list[0] !== "run" || !list[1] || list[1].startsWith("-") || list[2] !== "--locale" || list[3] !== locale) {
    return null;
  }
  for (let i = 0; i < expected; i++) {
    if (list[4 + 2 * i] !== "--key" || list[5 + 2 * i] !== keys[i]) {
      return null;
    }
  }
  const limit = list.length - 2;
  return list[limit] === "--limit" && list[limit + 1] === String(expected) ? list : null;
}

// ---- what a result shows ----------------------------------------------------------------------------------------------

/** A warning or problem as the screen draws it: the sentence, the file it names and the one step that clears it. */
export interface NoteView {
  text: string;
  /** What to do, one sentence: the tool's own fix when it sent one, else the generic step. Empty for a problem. */
  fix: string;
  path: string | null;
}

/** One translation file of an extraction plan: its texts, and what the page gained and lost. */
export interface CatalogView {
  stem: string;
  path: string;
  texts: number;
  added: number;
  removed: number;
  changed: boolean;
  written: boolean;
  /** True when the page gave no texts, so the stored file was left as it is rather than emptied. */
  skippedEmpty: boolean;
}

/** One language of a build or generator result: what it wrote and what stayed in English. */
export interface LanguageCount {
  locale: string;
  name: string;
  /** Pages written (or that a preview would write), unchanged pages, texts kept in English, texts missing. */
  written: number;
  unchanged: number;
  keptEnglish: number;
  missing: number;
}

/** One language's verdict against the publish bar, with the next step for one below it. */
export interface GateRowView {
  locale: string;
  name: string;
  percent: number;
  /** The bar's share of the language's words, as a whole percent (the same for every language). */
  barPercent: number;
  ships: boolean;
  started: boolean;
  shortByWords: number;
  /** The gate sentence: where the language stands and what to do next. */
  message: string;
}

/** What one action gave: a preview (nothing written), or the files a write wrote, with every note it met. */
export interface ResultView {
  card: ActionCard;
  /** True for a preview: the screen labels it "Preview, nothing written". */
  preview: boolean;
  /** ISO time the answer came. */
  at: string;
  /** The tool's sentence when the action did not run (what failed, why, what to do); null when it ran. */
  refused: string | null;
  /** Present (true) when `refused` is the read-only sentence: nothing failed, so it is drawn with no failure mark. */
  neutral?: true;
  /** The token of the run's log (a failure without a sentence points here). */
  logRef: string | null;
  /** The files written, or the files a preview would write. */
  files: string[];
  /** Page texts: one row per translation file. */
  catalogs: CatalogView[];
  /** Pages and generators: one row per language. */
  languages: LanguageCount[];
  /** Pages: the languages that ship (named in every switcher), and the started languages below the bar (not built). */
  published: string[];
  held: GateRowView[];
  /** Outputs that already had exactly the right content. */
  unchanged: number;
  /** Sitemap: what it is. */
  sitemap: { status: string; blocks: number; languages: string[] } | null;
  warnings: NoteView[];
  problems: NoteView[];
}

/** A value read from a document: the key's number, or 0. */
function count(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/** The strings of an unknown list (a document is untrusted shape until read). */
function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

/** A plain object, or an empty one. */
function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

/**
 * The notes of a document list. A warning always gets a fix sentence (the tool's own, else the generic one): style guide
 * 7.11 allows no warning without the step that clears it. A problem's sentence already holds what to do.
 */
export function notesOf(value: unknown, t: Translate, warning: boolean): NoteView[] {
  if (!Array.isArray(value)) {
    return [];
  }
  const out: NoteView[] = [];
  for (const raw of value) {
    const n = record(raw) as Partial<SiteNote>;
    if (typeof n.text !== "string" || !n.text) {
      continue;
    }
    const fix = warning ? (typeof n.fix === "string" && n.fix ? n.fix : t("Fix this as the sentence says, then preview again.")) : "";
    out.push({ text: n.text, fix, path: typeof n.path === "string" && n.path ? n.path : null });
  }
  return out;
}

/** The gate rows of a document, in the order given, with the language's name and the bar as a whole percent. */
export function gateRows(rows: unknown, bar: unknown, name: (locale: string) => string): GateRowView[] {
  if (!Array.isArray(rows)) {
    return [];
  }
  const barPercent = Math.round(count(bar) * 100);
  const out: GateRowView[] = [];
  for (const raw of rows) {
    const r = record(raw) as Partial<SiteGateRow>;
    if (typeof r.locale !== "string" || !r.locale) {
      continue;
    }
    out.push({ locale: r.locale, name: name(r.locale), percent: count(r.percent), barPercent, ships: r.ships === true,
      started: r.started === true, shortByWords: count(r.short_by_words), message: typeof r.message === "string" ? r.message : "" });
  }
  return out;
}

/** An empty result of a card (the fields every kind of result shares). */
function blank(card: ActionCard, preview: boolean, at: string): ResultView {
  return { card, preview, at, refused: null, logRef: null, files: [], catalogs: [], languages: [], published: [], held: [], unchanged: 0,
    sitemap: null, warnings: [], problems: [] };
}

/**
 * The result of a failed action: the document's `refused` sentence when the tool gave one (it says what failed, why and
 * what to do), else the run's own line. Never empty, so a click always leaves a visible answer.
 */
export function failedResult(card: ActionCard, preview: boolean, at: string, json: unknown, fallback: string, logRef: string | null): ResultView {
  const refused = record(json).refused;
  return { ...blank(card, preview, at), refused: typeof refused === "string" && refused ? refused : fallback, logRef };
}

/** The per-language rows of a build's `by_locale` (written, unchanged, would write, kept in English, missing). */
function buildLanguages(value: unknown, name: (locale: string) => string): LanguageCount[] {
  return Object.entries(record(value)).map(([locale, raw]) => {
    const r = record(raw);
    return { locale, name: name(locale), written: count(r.written) + count(r.would_write), unchanged: count(r.unchanged),
      keptEnglish: count(r.kept_english), missing: count(r.missing) };
  });
}

/** The per-language rows of a generator's counts: pages produced and texts left in English. */
function generatorLanguages(perLocale: unknown, kept: unknown, name: (locale: string) => string): LanguageCount[] {
  const pages = record(perLocale);
  const left = record(kept);
  const tags = [...new Set([...Object.keys(pages), ...Object.keys(left)])];
  return tags.map((locale) => ({ locale, name: name(locale), written: count(pages[locale]), unchanged: 0,
    keptEnglish: count(left[locale]), missing: 0 }));
}

/**
 * One `site` document as a result card. `json` is the parsed answer (null when the run printed none), `apply` says
 * whether the click wrote, and `name` turns a language code into its name. A document that is not site.v1 becomes a
 * failure with the run's own line, so no answer is ever drawn as a success it was not.
 */
export function resultView(card: ActionCard, apply: boolean, at: string, json: unknown, name: (locale: string) => string, t: Translate,
  fallback: string, logRef: string | null): ResultView {
  const doc = record(json);
  const base = blank(card, !apply, at);
  // A failed document still carries the schema; its refused sentence marks it as a failure.
  if (doc.schema !== "site.v1" || (typeof doc.refused === "string" && doc.refused !== "")) {
    return failedResult(card, !apply, at, json, fallback, logRef);
  }
  const warnings = notesOf(doc.warnings, t, true);
  const problems = notesOf(doc.problems, t, false);
  // A write names the files it wrote; a preview names the files it would write.
  const files = strings(apply ? doc.written : doc.would_write);
  if (card === "texts") {
    const catalogs: CatalogView[] = (Array.isArray(doc.catalogs) ? doc.catalogs : []).map((raw) => {
      const r = record(raw);
      return { stem: String(r.stem ?? ""), path: String(r.path ?? ""), texts: count(r.texts), added: count(r.added), removed: count(r.removed),
        changed: r.changed === true, written: r.written === true, skippedEmpty: r.skipped_empty === true };
    });
    // The extraction names written paths on a write; a preview would write the files that changed.
    return { ...base, catalogs, files: apply ? strings(doc.written) : catalogs.filter((c) => c.changed && !c.skippedEmpty).map((c) => c.path),
      warnings, problems };
  }
  if (card === "build") {
    return { ...base, files, unchanged: count(doc.unchanged), published: strings(doc.published), // The held languages show their sentence and next step; the bar itself is drawn on the Languages card only.
      held: gateRows(doc.skipped, 0, name),
      languages: buildLanguages(doc.by_locale, name), warnings, problems };
  }
  if (card === "sitemap") {
    const where = typeof doc.path === "string" && doc.path ? [doc.path] : [];
    return { ...base, files: apply ? strings(doc.written) : (doc.status === "would_write" ? where : []),
      sitemap: { status: String(doc.status ?? ""), blocks: count(doc.blocks), languages: strings(doc.locales) }, warnings, problems };
  }
  return { ...base, files, unchanged: count(doc.unchanged), languages: generatorLanguages(doc.per_locale, doc.kept_english, name),
    warnings, problems };
}

// ---- the German test run ---------------------------------------------------------------------------------------------

/** One planned text of the German test: its English, and its id (small and gray on the screen). */
export interface SampleView {
  id: string;
  english: string;
}

/** The plan of the test, as drawn: the texts, the command to copy and (when its shape is safe) the run the button starts. */
export interface PlanView {
  locale: string;
  name: string;
  stem: string;
  project: string;
  /** Texts of the page the language still lacks, in all (the sample is the first few). */
  missingTotal: number;
  samples: SampleView[];
  /** The PowerShell line the owner may run by hand (the tool never starts it). */
  command: string;
  /** The ids of the planned texts, kept for the check of the result. */
  keys: string[];
  /** The arguments the Run German Test button sends, or null when the plan's run does not have the safe shape. */
  runArgs: string[] | null;
}

/** The plan document as a view; null when it is not a plan (the caller then shows the refusal). */
export function planView(json: unknown, name: (locale: string) => string): PlanView | null {
  const doc = record(json);
  const samples: SampleView[] = (Array.isArray(doc.samples) ? doc.samples : []).map((raw) => {
    const r = record(raw);
    return { id: String(r.key ?? ""), english: String(r.english ?? "") };
  }).filter((s) => s.id);
  const locale = typeof doc.locale === "string" ? doc.locale : "";
  if (doc.schema !== "site.v1" || doc.action !== "test_run" || !locale || !samples.length || typeof doc.command !== "string") {
    return null;
  }
  const keys = samples.map((s) => s.id);
  return { locale, name: name(locale), stem: typeof doc.stem === "string" ? doc.stem : TEST_STEM,
    project: typeof doc.project === "string" ? doc.project : "", missingTotal: count(doc.missing_total), samples,
    command: doc.command, keys, runArgs: safeRunArgs(doc.run_args, keys, locale) };
}

/** One text's verdict after the run. */
export interface CheckView {
  id: string;
  english: string;
  value: string | null;
  passed: boolean;
  /** The sentence that says what is wrong and what to do (empty for a text that passed). */
  reason: string;
}

/** The verdict of the whole test: it passes only when every text does. */
export interface VerdictView {
  passed: boolean;
  checks: CheckView[];
}

/** The verdict document as a view; null when it is not one. */
export function verdictView(json: unknown): VerdictView | null {
  const doc = record(json);
  const verdict = record(doc.verdict);
  if (doc.schema !== "site.v1" || doc.action !== "test_run" || !Array.isArray(verdict.checks)) {
    return null;
  }
  const checks = verdict.checks.map((raw) => {
    const r = record(raw);
    return { id: String(r.key ?? ""), english: String(r.english ?? ""), value: typeof r.value === "string" ? r.value : null,
      passed: r.passed === true, reason: typeof r.reason === "string" ? r.reason : "" };
  });
  return { passed: verdict.passed === true && checks.length > 0, checks };
}
