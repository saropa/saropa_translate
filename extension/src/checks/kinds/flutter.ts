/*
 * Check kind "flutter": the read-only facts of Run > Translate (plan 7.7). The name is the Wave 1
 * kind id; besides the Flutter text list it reads what a run would translate and the regional English
 * preview, because those are only shown on this tab.
 *
 *   translate.py run <project> --dry-run --json --summary --all-held
 *                                                      what a run would send (contacts nothing): counts per
 *                                                      language and the first texts of each (W1), and every
 *                                                      held text (W10: Problems lists them all)
 *   translate.py variants <project> --dry-run --json   regional English that spelling rules would write, and
 *                                                      (WS27) the regional varieties made from each base
 *   translate.py variety_preview <project> --json --limit 20
 *                                                      the side-by-side rows of those varieties (WS27 task 13)
 *   translate.py manifest <project> --check --json     the Flutter text list (Flutter projects only)
 *
 * Each part fails on its own: one that cannot be read keeps its line and never hides another
 * (owner rule). The request list can hold thousands of rows, so only counts and the first few texts
 * per language are kept in the cached result.
 */
import * as crypto from "crypto";
import * as fs from "fs";
import * as path from "path";

import { registeredName } from "../../project";
import { Cause } from "../../progressLine";
import { checkCause } from "../scheduler";
import { CheckContext, CheckDefinition, CliResult } from "../types";
import { PROJECT_FOLDER } from "../../projectFolder";
import { SETTINGS_FILES } from "../../settingsMarks";

/** Texts kept per language for the preview; the screen shows at most this many in all. */
export const PREVIEW_PER_LANGUAGE = 20;
/** Regional spelling changes kept for the before-and-after preview. */
export const REGIONAL_SAMPLE = 10;
/**
 * Rows per regional language the check keeps from variety_preview (WS27 task 13, Design 8a: the cached
 * check keeps only these). Show more reads the next page on its own click.
 */
export const VARIETY_ROWS = 20;
/**
 * Texts a fix list may name per language in the cached result (variety-preview.v1 caps each list at 500
 * per language), and the most texts one Translate Again of a language takes.
 */
export const FIX_LIST_MAX = 500;

/** One text a run would send. */
export interface PlannedText {
  resource: string;
  key: string;
  locale: string;
}

/** What a run would translate in one language. */
export interface LanguagePlan {
  locale: string;
  /** Texts with no translation. */
  missing: number;
  /** Texts whose English changed since they were translated. */
  changed: number;
  /** Texts whose translation is broken and would be translated again. */
  broken: number;
  /** The model the tool would use, or null when none is named. */
  model: string | null;
  preview: PlannedText[];
}

/** One held text of run-dry.v1 `held` (file is the language file; line is null when the file lacks the text). */
export interface HeldText {
  resource: string;
  key: string;
  locale: string;
  model: string;
  english: string;
  file: string;
  line: number | null;
  /** The stable hold code (hub parking.HOLD_NUMBER_OUTSIDE, "plural_number_outside"). */
  why: string;
  /**
   * The model's rejected answer with the fixed number taken out (hub icu.without_fixed_number), the start of Write by
   * Hand on Problems; null when no answer was kept (an older park or tool), and the row then offers the plain Edit.
   */
  draft: string | null;
  /**
   * Repeated-words holds only (run-dry.v1 `held[].answer`): the model's answer as it was given, which Accept as Is
   * writes; `draft` is then the answer with the repeat taken out. Absent or null on every other hold.
   */
  answer?: string | null;
  /**
   * The text the language file holds now (run-dry.v1 `held[].current`), shown on the held row's card beside the held
   * answer; null when the file holds none or the tool is older. Optional so a row built by hand reads as unknown.
   * Fix (review): the card said "Not translated yet" over a kept text, and Accept as Is replaced a text never shown.
   */
  current?: string | null;
  /**
   * Second harden pass (run-dry.v1 `held[].acceptable`): true only when the tool's own Accept as Is check
   * (hub parking.accept_held_refusal, the one `set --accept-held` runs) would write the answer now. Fix: the card offered
   * Accept as Is where the tool would always refuse (the text changed after the park, or an old park had no record).
   */
  acceptable?: boolean;
  /** Why Accept as Is would be refused (a stable code: text_changed, text_unknown, english_changed, no_answer), else null. */
  acceptableReason?: string | null;
  /** True when the text the file holds now is the one the run kept at the park; only then is it "Kept text". */
  kept?: boolean;
  /**
   * The tool's hashes of the exact answer and text it listed (run-dry.v1 `answer_hash`, `current_hash`), sent back
   * unchanged as --answer-hash and --current-hash. Weak spot (a): the screen hashed the answer itself, so the two
   * ends could disagree on the bytes; now only the tool hashes.
   */
  answerHash?: string | null;
  currentHash?: string | null;
}

/**
 * The held texts of a run-dry.v1 document, each field checked: a row from an older tool without english, file,
 * line or why still lists (file falls back to resource, line to null), and anything not a row is dropped.
 */
export function heldTexts(doc: { held?: unknown }): HeldText[] {
  const rows = Array.isArray(doc.held) ? doc.held : [];
  const str = (v: unknown, fallback = "") => (typeof v === "string" ? v : fallback);
  return rows.filter((r): r is Record<string, unknown> => !!r && typeof r === "object"
    && typeof (r as Record<string, unknown>).key === "string" && typeof (r as Record<string, unknown>).locale === "string"
    && typeof (r as Record<string, unknown>).resource === "string")
    .map((r) => ({ resource: str(r.resource), key: str(r.key), locale: str(r.locale), model: str(r.model),
      english: str(r.english), file: str(r.file, str(r.resource)),
      // A line is a positive whole number or unknown; nothing else is passed on as a place to open.
      line: typeof r.line === "number" && Number.isInteger(r.line) && r.line > 0 ? r.line : null,
      why: str(r.why, "plural_number_outside"),
      // Only a non-empty text is a draft; anything else (absent, null, another type) means the plain Edit.
      draft: typeof r.draft === "string" && r.draft !== "" ? r.draft : null,
      // Added only when the tool sends it, so rows of the other holds read exactly as before.
      ...(typeof r.answer === "string" && r.answer !== "" ? { answer: r.answer } : {}),
      // Any text (even empty) is what the file holds; anything else (absent from an older tool, null) is unknown.
      current: typeof r.current === "string" ? r.current : null,
      // Only an explicit true offers Accept as Is: an older tool without the field offers none (Write by Hand remains).
      acceptable: r.acceptable === true,
      acceptableReason: typeof r.acceptable_reason === "string" && r.acceptable_reason ? r.acceptable_reason : null,
      kept: r.kept === true,
      // Passed on byte for byte: the tool spelled them, and only it may (weak spot a).
      answerHash: typeof r.answer_hash === "string" && r.answer_hash ? r.answer_hash : null,
      currentHash: typeof r.current_hash === "string" && r.current_hash ? r.current_hash : null }));
}

/** The regional English preview (variants-dry.v1, shortened). */
export interface RegionalFacts {
  locales: string[];
  writes: number;
  /** Languages whose file does not exist yet. */
  create: string[];
  changes: { locale: string; previous: string | null; value: string }[];
  /** Texts the rules could not make. */
  errors: number;
  /** WS27: the regional varieties of other languages (variants-dry.v1 `varieties`); absent from an older tool. */
  varieties?: VarietyFacts;
  /**
   * Regional English files found on disk that the settings do not list (variants-dry.v1 `found_on_disk`). `covered`
   * is true when a settings resource already reads that folder, so adding the language is enough. Absent from an
   * older tool, which reads as none found.
   */
  found?: FoundRegionalFact[];
  /**
   * What Set Up This Folder would change, per uncovered folder (key: project-relative folder, "." for the project's top
   * folder): the read-only dry run of `projconf change --op add-folder-set`. Absent when no folder is uncovered.
   */
  previews?: Record<string, FolderPreviewFact>;
  /**
   * What `previews` was built from (the project, the found files and the settings' languages). The next check reuses
   * the finished previews when this is unchanged, so a refresh does not start the dry runs again.
   */
  previewKey?: string;
}

/** The dry run of Set Up This Folder for one folder: what it would add, or why that could not be worked out. */
export interface FolderPreviewFact {
  /**
   * "ok" has `lines`; "refused" means the tool would not set the folder up; "failed" means the dry run gave no answer;
   * "skipped" means the folder was past the per-check limit and no dry run was started for it.
   */
  state: "ok" | "refused" | "failed" | "skipped";
  /** The settings lines the change would add or change (project-config-change.v1 `preview.lines`), as the tool wrote them. */
  lines: string[];
  /** Existing file sets the change would pin to the languages they have now, with those languages. */
  pinned: { name: string; locales: string[] }[];
  /** For "refused": the tool's reason key (e.g. projconf.refused.unreadable), so the card words each cause apart. */
  reason?: string;
  /** For "failed": the log of the dry run that gave no answer; the card links it instead of printing command output. */
  log?: string;
}

/** One regional English locale found on disk and missing from the settings. */
export interface FoundRegionalFact {
  locale: string;
  /** Project-relative folder of the set the file sits in ("" for the project root). */
  folder: string;
  covered: boolean;
}

/** One region tag of variants-dry.v1 `varieties.locales` (WS27 Design 8), the counts the card names. */
export interface VarietyTagFacts {
  locale: string;
  language: string;
  base: string | null;
  adapt: boolean;
  writes: number;
  copies: number;
  removals: number;
  revalidations: number;
  outdate_base: number;
  same_as_base: number;
  /** Texts left as they are until the base text is current, by cause. */
  waiting_for_base: Record<string, number>;
  outdated: number;
  outdated_adapted: number;
  outdated_human: number;
  adapt_candidates: number;
  engine_values: number;
  unknown_origin: number;
  stale: number;
}

/** One script variety (zh-TW, zh-HK) of `varieties.script_locales`. */
export interface ScriptTagFacts {
  locale: string;
  post_edits: number;
  revalidations: number;
  rules_changed: number;
}

/** The regional varieties part of the Translate facts. */
export interface VarietyFacts {
  tags: VarietyTagFacts[];
  scripts: ScriptTagFacts[];
  /** Per language: base, adapt and the written-in detection (Design 6b). */
  languages: Record<string, { base: string; adapt: boolean; written_in: { value: string | null; result: string | null } }>;
  /** Region files that do not exist yet. */
  create: string[];
  errors: number;
}

/** One row of variety-preview.v1 (Design 8a), as the card draws it. */
export interface VarietyRow {
  key: string;
  english: string | null;
  base_text: string | null;
  current: string | null;
  result: string | null;
  action: "write" | "remove" | "copy" | "post_edit" | "refused" | string;
  made_by_now: string | null;
  refusal: string | null;
  diff: { text: string; change: "same" | "removed" | "added" }[] | null;
}

/** The side-by-side preview of one regional language (variety-preview.v1 `locales[]`). */
export interface VarietyPreviewTag {
  locale: string;
  base: string | null;
  kind: "region" | "script";
  adaptNotPreviewed: boolean;
  total: number;
  rows: VarietyRow[];
}

/** The preview part: per tag, and the named texts behind each fix (fix_lists). */
export interface VarietyPreviewFacts {
  tags: VarietyPreviewTag[];
  fixLists: Record<string, { resource: string; key: string; locale: string }[]>;
  /** list -> language -> texts found (fix_list_totals), so a fix can say how many remain after one run. */
  fixTotals: Record<string, Record<string, number>>;
}

/** The data of this check. */
export interface TranslateFacts {
  /** What names the project to translate.py: its saved name, else its folder. */
  project: string;
  languages: LanguagePlan[] | null;
  /**
   * Language files a translation run would create (run-dry.v1 `would_create`), so the confirm bar can
   * say new files are added. Optional: an older tool sends none.
   */
  create?: { path: string; locale: string }[];
  /**
   * Languages with texts to translate but no model chosen (run-dry.v1 `no_model`). Their texts are
   * counted with model null, so the tab asks for a model instead of failing to count. Optional: an
   * older tool refused the whole count instead (that shows as planError).
   */
  noModel?: string[];
  /**
   * Languages the count left out because their translation file cannot be read (run-dry.v1 `unreadable`; owner bug
   * report, contacts: one damaged Arabic file stopped the count of every language). The Translate home shows each one
   * on its row with the fix. Optional: absent when none, or from an older tool (which failed the whole count instead).
   */
  unreadable?: UnreadableLanguage[];
  /**
   * Texts the run does not send again (run-dry.v1 `held`): the same request already wrote a fixed number into a
   * plural form shown for other numbers too. Audit > Problems lists them with Edit and Translate Again.
   * Optional: absent when none is held, or from an older tool.
   */
  held?: HeldText[];
  /**
   * Every held text the plan counted (run-dry.v1 --summary `held_total`), present only when it is more than `held`
   * lists: the summary keeps the first 50 held rows (W1).
   */
  heldTotal?: number;
  planError: string | null;
  regional: RegionalFacts | null;
  regionalError: string | null;
  /** WS27 task 13: the Regional differences rows; null when the part failed (its error is set) or none apply. */
  varietyPreview?: VarietyPreviewFacts | null;
  varietyPreviewError?: string | null;
  varietyPreviewCause?: Cause;
  varietyPreviewLog?: string;
  /** True when the project has a pubspec.yaml (Flutter or plain Dart); the tool says whether it has a text list. */
  flutter: boolean;
  manifest: { stale: boolean; differences: string[] } | null;
  manifestError: string | null;
  /** The English file the text list needs and the project lacks (manifest-check.v1 `missing_template`). */
  manifestMissing?: string;
  /** Why each part that gave no answer failed (causes.ts words it). */
  planCause?: Cause;
  regionalCause?: Cause;
  manifestCause?: Cause;
  /** The failure log of each part that gave no answer; absent when none was written. */
  planLog?: string;
  regionalLog?: string;
  manifestLog?: string;
}

/** One language file the count could not read (run-dry.v1 `unreadable[]`). */
export interface UnreadableLanguage {
  locale: string;
  file: string;
  /** The cause code (hub causes): "duplicate_keys" has the Remove Duplicate Texts fix; others need a hand edit. */
  code: string;
  detail: string;
  /** The first duplicated text's ID, for "duplicate_keys". */
  key?: string;
}

/** The unreadable rows of a run-dry.v1 document; anything malformed is dropped rather than drawn wrong. */
export function unreadableLanguages(raw: unknown): UnreadableLanguage[] {
  if (!Array.isArray(raw)) {
    return [];
  }
  const out: UnreadableLanguage[] = [];
  for (const item of raw) {
    const r = (item || {}) as Record<string, unknown>;
    // Language, file and code are needed to word the row and its fix.
    if (typeof r.locale !== "string" || typeof r.file !== "string" || typeof r.code !== "string") {
      continue;
    }
    out.push({ locale: r.locale, file: r.file, code: r.code, detail: typeof r.detail === "string" ? r.detail : "",
      ...(typeof r.key === "string" && r.key ? { key: r.key } : {}) });
  }
  return out;
}

/** The one line that says why a command gave no document. */
export function failureLine(result: CliResult): string {
  // The last stderr line is the command's own message; a start failure has only that.
  const lines = result.stderr.split("\n").map((l) => l.trim()).filter(Boolean);
  return lines.length ? lines[lines.length - 1] : `exit ${result.code ?? result.reason}`;
}

/** Log the whole output of a part that gave no document; the screen shows only the log's path. */
function partLog(ctx: CheckContext, part: string, r: CliResult): string | undefined {
  const head = `${part}: ${failureLine(r)}\nexit ${r.code ?? r.reason}`;
  return ctx.failureLog?.(`${head}\n--- stdout ---\n${r.stdout}\n--- stderr ---\n${r.stderr}`);
}

/** The document of a command, when it printed one with the expected schema. */
function documentOf<T>(result: CliResult, schema: string): T | null {
  const doc = result.json as { schema?: unknown } | null;
  return doc && typeof doc === "object" && doc.schema === schema ? (doc as unknown as T) : null;
}

/** One language of run-dry.v1 `by_locale` (the --summary count, W1). */
interface LocaleCount {
  missing?: unknown;
  changed?: unknown;
  broken?: unknown;
  model?: unknown;
}

/**
 * Count a run-dry.v1 document per language. A --summary document (W1) carries the counts in `by_locale` and only
 * the first texts of each language in `requests`, so the counts come from `by_locale` and the requests feed only
 * the preview; a full document (no `by_locale`) is counted from its requests, as before.
 */
export function languagePlans(doc: { estimate?: { locales?: Record<string, { model?: string | null }> };
  // model is null for a language with no model chosen yet (run-dry.v1 no_model).
  requests?: { resource: string; key: string; locale: string; level: string; model?: string | null }[];
  by_locale?: Record<string, LocaleCount> }): LanguagePlan[] {
  const out = new Map<string, LanguagePlan>();
  const counted = !!doc.by_locale && typeof doc.by_locale === "object";
  // The summary's counts first, so a language whose rows were all cut from `requests` still has its numbers.
  if (counted) {
    for (const [locale, raw] of Object.entries(doc.by_locale!)) {
      const r = (raw || {}) as LocaleCount;
      const named = doc.estimate?.locales?.[locale]?.model || (typeof r.model === "string" ? r.model : null);
      out.set(locale, { locale, missing: num(r.missing), changed: num(r.changed), broken: num(r.broken), model: named, preview: [] });
    }
  }
  for (const request of doc.requests || []) {
    let plan = out.get(request.locale);
    if (!plan) {
      const named = doc.estimate?.locales?.[request.locale]?.model || request.model || null;
      plan = { locale: request.locale, missing: 0, changed: 0, broken: 0, model: named, preview: [] };
      out.set(request.locale, plan);
    }
    // With by_locale the counts are already whole; counting the cut request list again would undercount.
    if (!counted) {
      // The tool's levels: "outdated" is English changed, "failed" is a broken translation, else missing.
      if (request.level === "outdated") {
        plan.changed += 1;
      } else if (request.level === "failed") {
        plan.broken += 1;
      } else {
        plan.missing += 1;
      }
    }
    if (plan.preview.length < PREVIEW_PER_LANGUAGE) {
      plan.preview.push({ resource: request.resource, key: request.key, locale: request.locale });
    }
  }
  return [...out.values()].sort((a, b) => a.locale.localeCompare(b.locale));
}

/** A whole number of a document, 0 when absent or not a number (an older tool, or a damaged field). */
const num = (value: unknown): number => (typeof value === "number" && Number.isFinite(value) ? value : 0);

/** The varieties block of a variants-dry.v1 document (WS27), or undefined from a tool without one. */
function varietyFacts(block: unknown): VarietyFacts | undefined {
  const b = block as { locales?: unknown[]; script_locales?: unknown[]; languages?: Record<string, unknown>;
    would_create?: { locale?: unknown }[]; errors?: unknown[] } | null | undefined;
  if (!b || typeof b !== "object" || !Array.isArray(b.locales)) {
    return undefined;
  }
  const tags = b.locales.map((raw) => {
    const r = (raw || {}) as Record<string, unknown>;
    const waiting = r.waiting_for_base && typeof r.waiting_for_base === "object" ? r.waiting_for_base as Record<string, unknown> : {};
    return { locale: String(r.locale || ""), language: String(r.language || ""), base: typeof r.base === "string" ? r.base : null,
      adapt: r.adapt === true, writes: num(r.writes), copies: num(r.copies), removals: num(r.removals),
      revalidations: num(r.revalidations), outdate_base: num(r.outdate_base), same_as_base: num(r.same_as_base),
      waiting_for_base: Object.fromEntries(Object.entries(waiting).map(([k, v]) => [k, num(v)])),
      outdated: num(r.outdated), outdated_adapted: num(r.outdated_adapted), outdated_human: num(r.outdated_human),
      adapt_candidates: num(r.adapt_candidates), engine_values: num(r.engine_values), unknown_origin: num(r.unknown_origin),
      stale: num(r.stale) };
  }).filter((r) => r.locale);
  const scripts = (Array.isArray(b.script_locales) ? b.script_locales : []).map((raw) => {
    const r = (raw || {}) as Record<string, unknown>;
    return { locale: String(r.locale || ""), post_edits: num(r.post_edits), revalidations: num(r.revalidations),
      rules_changed: num(r.rules_changed) };
  }).filter((r) => r.locale);
  const languages: VarietyFacts["languages"] = {};
  for (const [code, raw] of Object.entries(b.languages || {})) {
    const r = (raw || {}) as { base?: unknown; adapt?: unknown; written_in?: { value?: unknown; result?: unknown } };
    languages[code] = { base: String(r.base || ""), adapt: r.adapt === true,
      written_in: { value: typeof r.written_in?.value === "string" ? r.written_in.value : null,
        result: typeof r.written_in?.result === "string" ? r.written_in.result : null } };
  }
  return { tags, scripts, languages, create: (b.would_create || []).map((c) => String(c?.locale || "")).filter(Boolean),
    errors: Array.isArray(b.errors) ? b.errors.length : 0 };
}

/** Shorten a variants-dry.v1 document to what the screen shows. */
export function regionalFacts(doc: { locales?: string[]; writes?: number; would_create?: { locale: string }[];
  changes?: { locale: string; previous: string | null; value: string }[]; errors?: unknown[]; varieties?: unknown;
  found_on_disk?: unknown }): RegionalFacts {
  const varieties = varietyFacts(doc.varieties);
  // Only well-formed rows: a damaged document must not put a nameless language on the card.
  const found: FoundRegionalFact[] = (Array.isArray(doc.found_on_disk) ? doc.found_on_disk : [])
    .filter((f): f is { locale: string; folder?: unknown; covered?: unknown } => !!f && typeof (f as { locale?: unknown }).locale === "string")
    .map((f) => ({ locale: f.locale, folder: typeof f.folder === "string" ? f.folder : "", covered: f.covered === true }));
  return {
    locales: doc.locales || [],
    writes: doc.writes || 0,
    create: (doc.would_create || []).map((c) => c.locale),
    changes: (doc.changes || []).slice(0, REGIONAL_SAMPLE)
      .map((c) => ({ locale: c.locale, previous: c.previous, value: c.value })),
    errors: (doc.errors || []).length,
    // Kept only when something was found, so a project with nothing on disk reads exactly as before.
    ...(found.length ? { found } : {}),
    // Kept only when the tool sent the block, so an English-only project reads exactly as before.
    ...(varieties ? { varieties } : {}),
  };
}

/** One preview row as the card draws it; anything the tool did not send is null. */
function varietyRow(raw: unknown): VarietyRow {
  const r = (raw || {}) as Record<string, unknown>;
  const text = (v: unknown): string | null => (typeof v === "string" ? v : null);
  const diff = Array.isArray(r.diff) ? r.diff.filter((d) => d && typeof d.text === "string")
    .map((d) => ({ text: String(d.text), change: d.change === "removed" || d.change === "added" ? d.change : "same" as const })) : null;
  return { key: String(r.key || ""), english: text(r.english), base_text: text(r.base_text), current: text(r.current),
    result: text(r.result), action: String(r.action || "write"), made_by_now: text(r.made_by_now), refusal: text(r.refusal), diff };
}

/** Shorten a variety-preview.v1 document to what the card shows and the fixes need. */
export function varietyPreviewFacts(doc: { locales?: unknown[]; fix_lists?: Record<string, unknown>;
  fix_list_totals?: Record<string, unknown> }): VarietyPreviewFacts {
  const tags = (Array.isArray(doc.locales) ? doc.locales : []).map((raw) => {
    const r = (raw || {}) as Record<string, unknown>;
    return { locale: String(r.locale || ""), base: typeof r.base === "string" ? r.base : null,
      kind: r.kind === "script" ? "script" as const : "region" as const, adaptNotPreviewed: r.adapt_not_previewed === true,
      total: num(r.total_rows), rows: (Array.isArray(r.rows) ? r.rows : []).slice(0, VARIETY_ROWS).map(varietyRow) };
  }).filter((t) => t.locale);
  const fixLists: VarietyPreviewFacts["fixLists"] = {};
  for (const [name, rows] of Object.entries(doc.fix_lists || {})) {
    const seen: Record<string, number> = {};
    // Only well-formed rows; each list is capped again so a damaged document cannot grow the cache. Fix (WS27
    // follow-up): the cap is per language, as the tool's own, so a language listed late is never cut to none.
    fixLists[name] = (Array.isArray(rows) ? rows : []).filter((x) => x && typeof x.key === "string" && typeof x.locale === "string")
      .filter((x) => {
        const code = String(x.locale).split("-")[0].toLowerCase();
        seen[code] = (seen[code] || 0) + 1;
        return seen[code] <= FIX_LIST_MAX;
      })
      .map((x) => ({ resource: String(x.resource || ""), key: String(x.key), locale: String(x.locale) }));
  }
  const fixTotals: VarietyPreviewFacts["fixTotals"] = {};
  for (const [name, byLanguage] of Object.entries(doc.fix_list_totals || {})) {
    // Only numbers per language; anything else in a damaged document is dropped.
    if (byLanguage && typeof byLanguage === "object") {
      fixTotals[name] = Object.fromEntries(Object.entries(byLanguage as Record<string, unknown>).map(([k, v]) => [k, num(v)]));
    }
  }
  return { tags, fixLists, fixTotals };
}

/** At most this many folders get a dry run per check; the rest are "skipped" and the card says how to reach them. */
export const FOLDER_PREVIEW_MAX = 4;
/** Dry runs in flight at once: each starts a Python process that loads the settings, so a few at a time, not all. */
const FOLDER_PREVIEW_PARALLEL = 2;

/** One folder's dry run (`projconf change --dry-run`), shortened to what the card needs. */
async function folderPreview(ctx: CheckContext, root: string, key: string): Promise<FolderPreviewFact> {
  // The same per-command timeout every check command has applies to each call.
  const result = await ctx.cli(["projconf", root, "change", "--op", "add-folder-set", "--value", key, "--dry-run", "--json"]);
  // Exit 1 (refused) still prints the document, so the document decides, not the exit code.
  const doc = documentOf<{ refused?: { reason_key?: unknown }[]; preview?: { lines?: unknown; resources_pinned?: unknown } }>(result, "project-config-change.v1");
  if (!doc) {
    // The raw output goes to a log the card links; the card itself words the failure in plain terms.
    return { state: "failed", lines: [], pinned: [], log: partLog(ctx, `Set Up This Folder preview for ${key}`, result) };
  }
  if ((Array.isArray(doc.refused) && doc.refused.length > 0) || !doc.preview) {
    const reason = Array.isArray(doc.refused) ? doc.refused[0]?.reason_key : undefined;
    return { state: "refused", lines: [], pinned: [], ...(typeof reason === "string" ? { reason } : {}) };
  }
  const lines = Array.isArray(doc.preview.lines) ? doc.preview.lines.filter((l): l is string => typeof l === "string") : [];
  // Only well-formed rows: a damaged document must not put a nameless set in the sentence.
  const pinned = (Array.isArray(doc.preview.resources_pinned) ? doc.preview.resources_pinned : [])
    .filter((r): r is { name: string; locales: unknown } => !!r && typeof (r as { name?: unknown }).name === "string")
    .map((r) => ({ name: r.name, locales: Array.isArray(r.locales) ? r.locales.filter((l): l is string => typeof l === "string") : [] }));
  return { state: "ok", lines, pinned };
}

/**
 * The dry run of Set Up This Folder for each uncovered folder (`projconf change --dry-run`): the tool builds the change
 * on an in-memory copy and writes nothing, so the card can show it before the click. Cost is bounded three ways: only
 * the first FOLDER_PREVIEW_MAX folders are asked (the rest are "skipped", reached after those are set up), at most
 * FOLDER_PREVIEW_PARALLEL run at once, and a folder whose finished preview the last check made from the same inputs
 * (`key`) is reused instead of asked again. One call per folder, so a failure in one never hides the others.
 */
async function folderPreviews(ctx: CheckContext, root: string, found: FoundRegionalFact[], key: string,
  earlier: RegionalFacts | undefined): Promise<Record<string, FolderPreviewFact>> {
  const folders = Array.from(new Set(found.filter((f) => !f.covered).map((f) => f.folder || ".")));
  const out: Record<string, FolderPreviewFact> = {};
  // Reuse only when nothing the dry run reads has changed; a failed or skipped folder is always asked again.
  const kept = earlier?.previewKey === key ? earlier.previews || {} : {};
  const todo: string[] = [];
  for (const folder of folders) {
    const old = kept[folder];
    if (old && (old.state === "ok" || old.state === "refused")) {
      out[folder] = old;
    } else if (todo.length < FOLDER_PREVIEW_MAX) {
      todo.push(folder);
    } else {
      out[folder] = { state: "skipped", lines: [], pinned: [] };
    }
  }
  // A small worker pool: each worker takes the next folder until none is left.
  let next = 0;
  const worker = async (): Promise<void> => {
    while (next < todo.length) {
      const folder = todo[next++];
      out[folder] = await folderPreview(ctx, root, folder);
    }
  };
  await Promise.all(Array.from({ length: Math.min(FOLDER_PREVIEW_PARALLEL, todo.length) }, worker));
  // Keep the folders in the order the tool listed them, whatever order the runs finished in.
  return Object.fromEntries(folders.map((f) => [f, out[f]]));
}

/** The tool's copies of project settings live in this folder of the data folder (paths.CONFIGS_FOLDER). */
const SETTINGS_COPY_FOLDER = "project_configs";

/**
 * A short fingerprint of the project's settings: the tool's copy and the project's own file (the first that exists is
 * the one the tool reads, so every candidate is included). Fix: the preview key held only the languages and the
 * covered flags, so a settings change that kept both (a pinned set, a changed file path) reused a stale preview.
 * The text is hashed, not stored, so the cached check result stays small and holds no settings content.
 */
function settingsFingerprint(ctx: CheckContext, root: string, project: string, read: (file: string) => string | null): string {
  const files = [path.join(ctx.data, SETTINGS_COPY_FOLDER, `${project}.json`),
    ...SETTINGS_FILES.map((name) => path.join(root, PROJECT_FOLDER, name))];
  const hash = crypto.createHash("sha256");
  for (const file of files) {
    // An absent file counts as its own state (a marker no file text can equal), so creating or deleting it also changes the key.
    hash.update(`${file}\u0000${read(file) ?? "\u0001absent"}\u0000`);
  }
  return hash.digest("hex").slice(0, 16);
}

/** What a folder preview depends on: the project, the files found (with whether a set covers them), the languages and the settings. */
function previewKeyOf(root: string, regional: RegionalFacts, settings: string): string {
  const rows = (regional.found || []).map((f) => `${f.folder}|${f.locale}|${f.covered ? 1 : 0}`).sort();
  return JSON.stringify([root, rows, [...regional.locales].sort(), settings]);
}

/** The check itself. `read` is injected so the tests need no real data folder. */
export async function runTranslateFacts(ctx: CheckContext, read: (file: string) => string | null): Promise<TranslateFacts> {
  // needsFolder keeps the scheduler from calling this with no project.
  const folder = ctx.project!.folder;
  const project = registeredName(ctx.data, folder, read) || folder;
  const facts: TranslateFacts = { project, languages: null, planError: null, regional: null, regionalError: null,
    flutter: ctx.exists(path.join(folder, "pubspec.yaml")), manifest: null, manifestError: null };

  // Fix (W1): the full request list of a large project (contacts) printed more than the 50,000,000-character check
  // cap, the check was stopped, and Translate stayed disabled with Count Again failing the same way. --summary
  // prints per-language counts and the first texts of each language instead, so the count fits on any project.
  // Fix (W10): the summary also cut held texts to 50, and Audit > Problems lists only the held texts this check gives
  // it, so on a project with more the rest could not be reached. --all-held keeps every held row (each is short).
  // Up to four commands; the total stays 4 when a later one is not asked (a gap in the numbering, never a changed total).
  ctx.step?.({ id: "flutter_plan", index: 1, total: 4 });
  const plan = await ctx.cli(["run", project, "--dry-run", "--json", "--summary", "--all-held"]);
  const planDoc = documentOf<Parameters<typeof languagePlans>[0] & { would_create?: { path: string; locale: string }[];
    no_model?: unknown; held?: unknown; held_total?: unknown; unreadable?: unknown }>(plan, "run-dry.v1");
  if (planDoc) {
    facts.languages = languagePlans(planDoc);
    // Kept only when some language lacks a model, so a project with every model chosen reads as before.
    const noModel = Array.isArray(planDoc.no_model) ? planDoc.no_model.filter((l): l is string => typeof l === "string") : [];
    if (noModel.length) {
      facts.noModel = noModel;
    }
    // Kept only when some language was left out, so a readable project reads as before.
    const unreadable = unreadableLanguages(planDoc.unreadable);
    if (unreadable.length) {
      facts.unreadable = unreadable;
    }
    // Kept only when there are files to create, so a project without any reads as before.
    const create = (planDoc.would_create || []).filter((c) => typeof c?.path === "string" && typeof c?.locale === "string")
      .map((c) => ({ path: c.path, locale: c.locale }));
    if (create.length) {
      facts.create = create;
    }
    // Kept only when some text is held, so a project with none reads as before.
    const held = heldTexts(planDoc);
    if (held.length) {
      facts.held = held;
    }
    // The summary lists the first held texts only (W1); the whole number is kept when some were left out, so a
    // reader can say how many there are rather than take the listed ones for all of them.
    const heldTotal = num(planDoc.held_total);
    if (heldTotal > held.length) {
      facts.heldTotal = heldTotal;
    }
  } else {
    facts.planError = failureLine(plan);
    facts.planLog = partLog(ctx, "the texts to translate", plan);
    facts.planCause = checkCause(plan);
  }

  ctx.step?.({ id: "flutter_regional", index: 2, total: 4 });
  const variants = await ctx.cli(["variants", project, "--dry-run", "--json"]);
  const variantsDoc = documentOf<Parameters<typeof regionalFacts>[0]>(variants, "variants-dry.v1");
  if (variantsDoc) {
    facts.regional = regionalFacts(variantsDoc);
    // Read-only previews for the folders Set Up This Folder would act on; none when every found file is covered.
    if (facts.regional.found?.some((f) => !f.covered)) {
      const key = previewKeyOf(folder, facts.regional, settingsFingerprint(ctx, folder, project, read));
      const earlier = ctx.previous?.ok ? (ctx.previous.data as TranslateFacts | null)?.regional ?? undefined : undefined;
      facts.regional.previews = await folderPreviews(ctx, folder, facts.regional.found, key, earlier);
      facts.regional.previewKey = key;
    }
  } else {
    facts.regionalError = failureLine(variants);
    facts.regionalLog = partLog(ctx, "regional English", variants);
    facts.regionalCause = checkCause(variants);
  }

  // WS27 task 13: the side-by-side rows, asked only when the project has regional varieties to make, so an
  // English-only project runs exactly the commands it ran before. A failure keeps its own line (owner rule).
  const varieties = facts.regional?.varieties;
  if (varieties && (varieties.tags.length || varieties.scripts.length)) {
    ctx.step?.({ id: "flutter_varieties", index: 3, total: 4 });
    const preview = await ctx.cli(["variety_preview", project, "--json", "--limit", String(VARIETY_ROWS)]);
    const previewDoc = documentOf<Parameters<typeof varietyPreviewFacts>[0]>(preview, "variety-preview.v1");
    if (previewDoc) {
      facts.varietyPreview = varietyPreviewFacts(previewDoc);
    } else {
      facts.varietyPreview = null;
      facts.varietyPreviewError = failureLine(preview);
      facts.varietyPreviewLog = partLog(ctx, "regional differences", preview);
      facts.varietyPreviewCause = checkCause(preview);
    }
  }

  // Only a project with a pubspec can have a text list; the tool then says whether this one does.
  if (facts.flutter) {
    ctx.step?.({ id: "flutter_manifest", index: 4, total: 4 });
    // The folder and English file chosen by hand go with the check, as with the update. Fix: the check ignored
    // them, so choosing another English file could not clear "the file is missing".
    const place = ctx.manifestPlace;
    const manifest = await ctx.cli(["manifest", project, "--check", "--json",
      ...(place?.folder ? ["--arb-dir", place.folder] : []), ...(place?.template ? ["--template", place.template] : [])]);
    // Exit 1 means "out of date" and still prints the document, so the document decides.
    const doc = documentOf<{ stale: boolean; differences?: string[]; applies?: boolean; missing_template?: unknown }>(
      manifest, "manifest-check.v1");
    if (doc?.applies === false) {
      // No Flutter text (a Dart package): neither a list nor an error, so no card is drawn.
    } else if (doc && typeof doc.missing_template === "string") {
      // Expected and missing: an error with its own words and fix, naming the file.
      facts.manifestError = failureLine(manifest);
      facts.manifestMissing = doc.missing_template;
      facts.manifestLog = partLog(ctx, "the Flutter text list", manifest);
    } else if (doc) {
      facts.manifest = { stale: !!doc.stale, differences: doc.differences || [] };
    } else {
      facts.manifestError = failureLine(manifest);
      facts.manifestLog = partLog(ctx, "the Flutter text list", manifest);
      facts.manifestCause = checkCause(manifest);
    }
  }
  return facts;
}

/** A file's text, or null when it does not exist. */
function readText(file: string): string | null {
  try {
    return fs.readFileSync(file, "utf8");
  } catch {
    return null;
  }
}

export const kind: CheckDefinition<TranslateFacts> = {
  kind: "flutter",
  run: (ctx) => runTranslateFacts(ctx, readText),
  // After a project check (it saves the project the commands above need) and when its inputs change.
  triggers: { files: ["pubspec.yaml", "l10n.yaml", "**/*.arb", `${PROJECT_FOLDER}/**`], after: ["project"] },
  needsFolder: true,
};
