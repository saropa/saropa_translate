/*
 * The project choices shown where they are used (settings UI plan section 4.5, step 8; no Project page).
 *
 * Audit > Overview, catalog group `project_overview`:
 *   - D9  Regional varieties (WS27 Design 9): per listed language with varieties, the base pick (radio,
 *         default marked), region ticks (add-locale/remove-locale), Make regional varieties and Adapt with
 *         the model switches, the written-in choice with its evidence, Convert or Remove Name for an old
 *         name, the keep-base and phrase lists, and per translation file Full copies or Only differences
 *         (`projconf change --op set-variety-*`, `convert-language-name`, `add-keep-base`...). An older
 *         tool without `variety_settings` keeps the old name ticks (`set-language-name`);
 *   - D12 Make British, Australian and other English from rules: a switch (`english-variants enable|disable`);
 *   - D10 Texts that keep US spelling and D11 Phrases that keep US spelling: free words, added from a
 *         paste box (one per line or comma separated, or a file) and removed per item
 *         (`english-variants add-keep:/remove-keep:/add-phrase:/remove-phrase:`; a list goes in one call
 *         as `add-keep-many:-` / `add-phrase-many:-` with the text on stdin);
 *   - E3  Languages in background runs: ticks under each listed language, none ticked = all
 *         (`projects set-locales NAME TAG...`).
 *
 * Run > Translate, catalog group `project_run`:
 *   - D8  Tone: per listed language Formal, Informal or Not set (`projconf change --op set-register`);
 *         UI plan 9.4: plus one tone for the whole project (`--op set-register-all`), each language's
 *         own pick then reading as its exception ("Same as project" when it has none). Every listed language
 *         shows its tone in force (hand-written text included, never rewritten), a Custom pick takes the
 *         project's own words, a regional language reads "Same as <base>" when it inherits, the default tone
 *         is marked, and Fill Missing Tones gives languages with none their default (`--op fill-register`);
 *   - C12 Show nearby texts as examples: a switch, default on, saved at once (`settings set project:NAME
 *         settings.nearby_texts`); it narrows nothing, so it never asks first;
 *   - C13 Format translation files after a run: a switch, default on, saved at once (`settings set project:NAME
 *         settings.format_json`); the check of the files always runs, the switch only decides the rewriting, and every
 *         rewritten file has a backup with Undo, so it never asks first;
 *   - C5  Online services may receive this project's texts: a switch; turning it on asks inline first
 *         with the catalog's confirm sentence and saves only from that click (`settings set project:NAME`);
 *   - C6  Reuse translations from other projects: Exact matches or Off; C7 the per-language choice in a
 *         disclosure (`settings set project:NAME settings.tm.share` / `settings.tm.locales.<tag>`);
 *   - E1  Include this project in background runs: a switch (`projects set-active NAME on|off`);
 *   - D13 What this app is and D14 Who uses it: two text boxes saved by one Save App Details button
 *         (`projconf change --op set-app-description` / `set-app-audience`). While no description is set, the
 *         box starts with the tool's suggestion from the project's own files, marked as not saved yet.
 *
 * C5-C7, C12 and C13 are saved only for an approved project (the tool returns a change set otherwise), so for any
 * other project they are drawn off with the plain reason. D8-D14, E1 and E3 work for every project:
 * the projconf ops change the tool's copy (Save to Project writes it later), the project ops the registry.
 *
 * Every label and (i) text comes from the tool's settings catalog, so screen and tool never disagree.
 * Every click ends with a visible outcome in its row: saving, saved, or the tool's own refusal.
 *
 * No vscode import: tested without VS Code.
 */
import { thrownReason } from "../../causes";
import { CatalogRow, SettingsData } from "../../checks/kinds/settings";
import { CheckResult, ProjectCheck, ProjectConfig, ProjectConfigChange, SettingsProject, VarietySettings } from "../../checks/types";
import { approvalRefusal, approvalState } from "../approval";
import { RunOutcome } from "../runService";
import { StatusLevel } from "../status";
import { stepped } from "../steps";
import { TabContext } from "../tab";

/** Catalog group ids of the two places (hub/settings/catalog.py). */
export const OVERVIEW_GROUP = "project_overview";
export const RUN_GROUP = "project_run";

/** The memory key of the outcome lines, by row id. */
const OUTCOMES = "projectSettings.outcomes";
/** The memory key of a switch's clicked value while its save runs, by row id. */
const PENDING = "projectSettings.pending";

/** Longest free word or phrase a list row takes from its text box (the tool's own limit is wider). */
export const MAX_WORD = 100;

/**
 * Longest entry the tool takes in a pasted or imported list, in characters (projconf.py `_MAX_ENTRY`; a
 * test pins the two together). Sent with the list rows so the screen's import preview applies the same
 * limit and no second copy of the number lives in the screen.
 */
export const MAX_ENTRY = 200;

/**
 * Longest pasted or imported list taken in one click, in characters. A larger paste is refused with a
 * plain line (split the file) rather than sent: it bounds the message and the stdin write.
 */
export const MAX_LIST_CHARS = 5_000_000;

/**
 * Fallback limits of D13 and D14 (hub/project_config/schema.py MAX_DESCRIPTION and MAX_AUDIENCE), used only
 * when the tool's view leaves them out; the tool's own values win.
 */
export const MAX_DESCRIPTION = 500;
export const MAX_AUDIENCE = 200;

/**
 * Joins the ticked varieties of one language into the single name the tool stores (`language_names`
 * holds one string per language, so several varieties are one name). One place, used to write and to read.
 */
export const VARIETY_JOINER = " and ";

/** The offered varieties a stored name holds, in the offered order (a name the tool did not offer holds none). */
export function ticked(stored: string, choices: string[]): string[] {
  const parts = stored.split(VARIETY_JOINER).map((p) => p.trim());
  return choices.filter((c) => parts.includes(c));
}

/**
 * The stored name when it is a hand-edited one: not empty and not made only of offered variety names
 * joined by " and ". Null for an empty name (the tool's default) and for a name the ticks can express.
 * Such a name must be shown as it is and never overwritten by a tick (the ticks would drop its words).
 */
export function customName(stored: string, choices: string[]): string | null {
  const text = stored.trim();
  if (!text) { return null; }
  const parts = text.split(VARIETY_JOINER).map((p) => p.trim());
  return parts.every((p) => choices.includes(p)) ? null : text;
}

/** How one save went, shown in the row that was clicked. */
export interface OutcomeView {
  phase: "saving" | "saved" | "refused";
  level: StatusLevel;
  line: string | null;
  logRef: string | null;
}

/** A setting's name and (i) text from the catalog. */
export interface RowText {
  id: string;
  label: string;
  about: string;
}

/** A row's common parts: its text and the outcome of its last click. */
interface RowBase extends RowText {
  outcome: OutcomeView | null;
}

/** A language as the rows name it. */
export interface NamedLanguage {
  locale: string;
  name: string;
}

/** A variety tag with its name, as the regional rows name it. */
export interface NamedTag {
  tag: string;
  name: string;
}

/** A word list of one language's regional settings (keep-base text names or protected phrases). */
export interface RegionalList extends RowBase {
  /** "keep" lists text names that never differ from the base; "phrase" lists phrases the rules never touch. */
  kind: "keep" | "phrase";
  locale: string;
  items: string[];
  maxEntry: number;
}

/**
 * One language with regional varieties on Overview (WS27 Design 9): its base pick, region ticks, switches,
 * written-in choice and the old-name fix. Every warning the row can show carries its fix in the same row.
 */
export interface RegionalLanguageView extends NamedLanguage {
  /** The base in force; `explicit` false means the tool's default is used and nothing is made yet. */
  base: string;
  explicit: boolean;
  enabled: boolean;
  adapt: boolean;
  /** Allowed bases, the default one marked (radio, default pre-selected and labeled "Default"). */
  bases: (NamedTag & { isDefault: boolean })[];
  /** Region varieties the project can ship: a tick adds or removes the tag in the project's languages. */
  regions: (NamedTag & { on: boolean })[];
  /**
   * What the existing texts were written in (Design 6b); null when the bare language is not listed (nothing
   * to read). `warn` is set for `other` and `mixed` with no stored choice: the two `buttons` are its fix.
   */
  writtenIn: { value: string | null; configured: boolean; result: string | null; choices: NamedTag[];
    evidence: (NamedTag & { count: number })[]; warn: boolean; buttons: NamedTag[] } | null;
  /**
   * An old name on the bare language (Design 10). `convert` names what Convert writes (single and joined);
   * a hand-written name has no Convert and is removed instead (prompts ignore it now).
   */
  oldName: { text: string; kind: "single" | "joined" | "custom"; base: NamedTag | null; writtenIn: NamedTag | null;
    adds: NamedTag[] } | null;
  keepBase: RegionalList;
  phrases: RegionalList;
}

/** The inline question of a base switch that marks texts outdated (Design 9): Switch Base or Keep. */
export interface BaseSwitchConfirm {
  locale: string;
  language: string;
  tag: string;
  /** The variety the existing texts were written in, which the switch makes outdated. */
  from: string;
}

/** The regional varieties row (D9) of Overview. */
export interface RegionalView extends RowBase {
  languages: RegionalLanguageView[];
  /** Per translation file: "Full copies (Default)" or "Only differences" (Design 7). Empty without region tags. */
  files: { resource: string; value: "full" | "base"; isDefault: boolean; defaultValue: "full" | "base" }[];
  /**
   * Why the base, written-in, on switch and Convert are drawn off: "needed" (Allow Changes is drawn in this
   * section) or "read_only" (nothing can allow it: neutral info). Null when they work.
   */
  allow: "needed" | "read_only" | null;
  /** The line saying where to allow changes, or that the project is never changed; "" when `allow` is null. */
  allowLine: string;
  confirm: BaseSwitchConfirm | null;
}

/** Audit > Overview's project choices; a null part is not drawn. */
export interface OverviewSettingsView {
  /** The catalog group's name and (i) text. */
  title: string;
  about: string;
  /** True while the tool keeps the copy until changes are allowed (ruling O-S2): the screen says so. */
  copyHeld: boolean;
  /**
   * `chosen` is the ticked subset of `choices`; the list is only the languages with several varieties.
   * Only from an older tool without `variety_settings`; the WS27 `regional` row replaces it.
   */
  varieties: (RowBase & { items: (NamedLanguage & { chosen: string[]; choices: string[]; custom: string | null })[] }) | null;
  /** WS27: base, regions, switches, written-in, files; null when no listed language has varieties. */
  regional: RegionalView | null;
  variants: (RowBase & { on: boolean }) | null;
  keepKeys: (RowBase & { items: string[]; maxEntry: number }) | null;
  phrases: (RowBase & { items: string[]; maxEntry: number }) | null;
  runLocales: (RowBase & { items: (NamedLanguage & { on: boolean })[] }) | null;
}

/**
 * D13 and D14 as one row: the saved description and audience, the tool's limits, and the suggestion read from
 * the project's files (null once a description is saved, or when no file has one). `audienceText` is D14's
 * own name and (i) text, drawn beside its box.
 */
export interface AppContextView extends RowBase {
  description: string;
  audience: string;
  maxDescription: number;
  maxAudience: number;
  suggestion: { text: string; source: string } | null;
  audienceText: RowText;
}

/** A tone pick: one of the two named tones, the project's own words ("custom"), or none of its own (""). */
export type TonePick = "formal" | "informal" | "custom" | "";

/**
 * One language of the tone row (D8). `value` is the pick shown; `text` is the tone in force, whatever its
 * wording, so hand-written tones are shown as written instead of reading "Not set".
 */
export interface ToneItem extends NamedLanguage {
  value: TonePick;
  /** The tone in force (own, inherited or project-wide), or null when the language has none. */
  text: string | null;
  /** The tone set for this language alone, or null. */
  own: string | null;
  /** Where the tone in force comes from; "own" for an older tool that does not say. */
  source: "own" | "base" | "project" | "none";
  /** The base language a regional language takes its tone from (source "base"), by name. */
  fromName: string | null;
  /** Where the tone would come from without its own pick, naming the "" choice ("Same as Spanish", "Not set"). */
  unset: "own" | "base" | "project" | "none";
  unsetName: string | null;
  /** True when the tone in force is a hand-written rule shared with other languages (shown, never rewritten). */
  hand: boolean;
  /** The named tone Fill Missing Tones gives this language, marked "(default)" in the pick. */
  defaultTone: "formal" | "informal" | null;
  /** Rules for only some texts of this language, kept as written. */
  someTexts: number;
}

/** The tone row (D8): the whole project's tone, each language's tone, and the fill of missing ones. */
export interface ToneView extends RowBase {
  all: "formal" | "informal" | "";
  items: ToneItem[];
  /** How many languages Fill Missing Tones would give a tone (0: nothing to fill, no note). */
  missing: number;
  /** The longest custom tone the tool takes. */
  maxTone: number;
}

/** The reason id a row is drawn off with: changes to the project are not allowed yet. */
export type OffReason = "not_allowed";

/** Run > Translate's project choices; a null part is not drawn. */
export interface TranslateSettingsView {
  title: string;
  about: string;
  /**
   * D8. `all` is the project-wide tone (UI plan 9.4; "" Not set); each item's "" means the language has
   * no exception, so it takes `all` ("Same as project") or none.
   */
  tone: ToneView | null;
  /** C12: nearby texts sent as examples with each text (default on; off only on an explicit false). */
  nearby: (RowBase & { on: boolean; off: OffReason | null }) | null;
  /** C13: format the JSON language files after a run and in Repair (default on; off only on an explicit false). */
  format: (RowBase & { on: boolean; off: OffReason | null }) | null;
  /** `widens`: the catalog sentence of what turning it on allows; shown in the row now that the click acts at once. */
  cloud: (RowBase & { on: boolean; off: OffReason | null; widens: string | null }) | null;
  reuse: (RowBase & { value: "exact" | "off"; off: OffReason | null }) | null;
  reuseLocales: (RowBase & { items: (NamedLanguage & { value: "same" | "exact" | "off" })[]; off: OffReason | null }) | null;
  active: (RowBase & { on: boolean }) | null;
  /** D13 and D14: what the app is and who uses it; null from a tool that does not send them. */
  app: AppContextView | null;
  /** The id of the open confirm bar of this part (the C5 question), so the screen draws it in the row. */
  confirmId: string | null;
}

/** What the C5 confirm click carries back (kept in the extension, never sent to the screen). */
export interface ProjectSettingPending {
  kind: "projectSetting";
  id: string;
  value: unknown;
}

// ---- small readers -------------------------------------------------------------------------------

/** The newest data of a check: this run's, else the last good one kept beside a failure. */
function dataOf<T>(result: CheckResult<T> | null): T | null {
  return result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null;
}

/** The settings the tool sent, with its catalog, or null (an older tool, or not read yet). */
function settingsOf(ctx: TabContext): SettingsData | null {
  const data = dataOf(ctx.check<SettingsData>("settings"));
  return data?.view.catalog ? data : null;
}

/** The catalog row by id, or null. */
function rowOf(data: SettingsData | null, id: string): CatalogRow | null {
  return data?.view.catalog?.rows.find((r) => r.id === id) || null;
}

/** The row's name and (i) text, with the outcome of its last click. */
function base(ctx: TabContext, row: CatalogRow): RowBase {
  return { id: row.id, label: row.label || row.id, about: row.about || "", outcome: outcomes(ctx)[row.id] || null };
}

/** The outcome lines kept for this tab. */
function outcomes(ctx: TabContext): Record<string, OutcomeView> {
  return (ctx.memory[OUTCOMES] as Record<string, OutcomeView> | undefined) || {};
}

/** The switch values clicked while their save runs. */
function pendings(ctx: TabContext): Record<string, unknown> {
  return (ctx.memory[PENDING] as Record<string, unknown> | undefined) || {};
}

/**
 * A switch's shown value: the clicked one while its save runs (so the switch does not jump back while
 * the tool works), else the value the tool reported.
 */
function shownSwitch(ctx: TabContext, id: string, stored: boolean): boolean {
  const pending = pendings(ctx)[id];
  return outcomes(ctx)[id]?.phase === "saving" && typeof pending === "boolean" ? pending : stored;
}

/**
 * The project's name in the tool's list of projects: the registered name the project check found,
 * else the open folder's name. The settings and registry commands take this name.
 */
export function registryName(ctx: TabContext): string | null {
  const check = dataOf(ctx.check<ProjectCheck>("project"));
  if (check?.project.registered && check.project.name) {
    return check.project.name;
  }
  return ctx.project?.name || null;
}

/** This project's entry of `settings show` `projects[]`, or null when the tool does not list it. */
export function projectEntry(ctx: TabContext, data: SettingsData | null = settingsOf(ctx)): SettingsProject | null {
  const name = registryName(ctx);
  const list = (data?.view as { projects?: SettingsProject[] } | undefined)?.projects;
  return name && Array.isArray(list) ? list.find((p) => p.name === name) || null : null;
}

/** The project's settings view (projconf), or null before it was read. */
function configOf(ctx: TabContext): ProjectConfig | null {
  return dataOf(ctx.check<ProjectConfig>("projconf"));
}

/**
 * The language's name: the project check's, else the settings view's, else the tool's list of languages it
 * can add (a region variety not listed yet, pt-PT, has its name only there), else the tag.
 */
function languageName(ctx: TabContext, locale: string, config: ProjectConfig | null): string {
  const check = dataOf(ctx.check<ProjectCheck>("project"));
  return check?.languages.find((l) => l.locale === locale)?.name || config?.names?.[locale]
    || (Array.isArray(config?.available) ? config!.available.find((a) => a.locale === locale)?.name : undefined) || locale;
}

/** The project's listed languages with names, A to Z by name (the rows' order). */
function listedLanguages(ctx: TabContext, config: ProjectConfig): NamedLanguage[] {
  return config.config.locales.map((locale) => ({ locale, name: languageName(ctx, locale, config) }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

/** A string list, whatever the document held. */
const strings = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);

// ---- the regional varieties row (WS27 Design 9) --------------------------------------------------

/** Memory key of the open base-switch question (one at a time: a second pick replaces it). */
const BASE_CONFIRM = "projectSettings.baseConfirm";

/** The sub-row id of one language's word list; its outcome is kept under this id. */
export function regionalListId(kind: "keep" | "phrase", locale: string): string {
  return `D9:${kind}:${locale}`;
}

/** The project's approval as the regional row needs it: null when writes go through. */
function regionalAllow(ctx: TabContext): RegionalView["allow"] {
  const state = approvalState(ctx);
  return state === "ok_or_unknown" ? null : state;
}

/** One language's regional row from the tool's `variety_settings` entry. */
function regionalLanguage(ctx: TabContext, config: ProjectConfig, code: string, s: VarietySettings, row: CatalogRow): RegionalLanguageView {
  const named = (tag: string): NamedTag => ({ tag, name: languageName(ctx, tag, config) });
  const listed = strings(s.listed);
  const choices = strings(s.choices);
  // The written-in choices are every variety of the language: texts may have been asked for in any of them.
  const varieties = strings(s.varieties);
  const w = s.written_in;
  const result = typeof w?.result === "string" ? w.result : null;
  // other:<tag> and mixed with nothing chosen leave the texts not current; the fix is to say which variety.
  const warn = !!s.bare_listed && !w?.configured && (result === "mixed" || (result || "").startsWith("other:"));
  // The two buttons name the base and the variety the evidence points at (other:<tag>), else the
  // variety with the most evidence that is not the base (mixed).
  const evidence = Object.entries(w?.evidence || {}).filter(([, n]) => typeof n === "number" && n > 0)
    .sort((a, b) => b[1] - a[1]).map(([tag, count]) => ({ ...named(tag), count }));
  const other = result?.startsWith("other:") ? result.slice("other:".length) : evidence.find((e) => e.tag !== s.base)?.tag
    || varieties.find((v) => v !== s.base) || null;
  const buttons = warn && other ? [named(s.base), named(other)] : [];
  const name = s.name || null;
  const outcomeOf = (id: string): OutcomeView | null => outcomes(ctx)[id] || null;
  const list = (kind: "keep" | "phrase", items: string[]): RegionalList => ({ id: regionalListId(kind, code), label: row.label || row.id,
    about: "", outcome: outcomeOf(regionalListId(kind, code)), kind, locale: code, items, maxEntry: MAX_ENTRY });
  return {
    locale: code, name: languageName(ctx, code, config), base: s.base, explicit: !!s.explicit,
    enabled: s.enabled !== false, adapt: !!s.adapt,
    bases: choices.map((tag) => ({ ...named(tag), isDefault: tag === s.default })),
    // The bare tag is the language itself (listed on Overview's language list), not a region to tick.
    regions: varieties.filter((tag) => tag !== code).map((tag) => ({ ...named(tag), on: listed.includes(tag) })),
    writtenIn: s.bare_listed ? { value: w?.value ?? null, configured: !!w?.configured, result,
      choices: varieties.map(named), evidence, warn, buttons } : null,
    oldName: name ? { text: name.text, kind: name.kind,
      base: name.convert ? named(name.convert.base) : null,
      writtenIn: name.convert?.written_in ? named(name.convert.written_in) : null,
      adds: strings(name.convert?.add_locales).map(named) } : null,
    keepBase: list("keep", strings(s.keep_base_keys)),
    phrases: list("phrase", strings(s.protected_phrases)),
  };
}

/**
 * The regional varieties row, or null when the tool sent no `variety_settings` (an older tool) or no
 * listed language has varieties. The languages are in name order, like the other rows.
 */
function regionalView(ctx: TabContext, config: ProjectConfig, row: CatalogRow): RegionalView | null {
  const settings = config.config.variety_settings;
  if (!settings || typeof settings !== "object") {
    return null;
  }
  const languages = Object.entries(settings).filter(([, s]) => s && typeof s === "object")
    .map(([code, s]) => regionalLanguage(ctx, config, code, s, row)).sort((a, b) => a.name.localeCompare(b.name));
  if (!languages.length) {
    return null;
  }
  // The files choice matters only once some region variety is shipped.
  const anyRegion = languages.some((l) => l.regions.some((r) => r.on));
  const files = anyRegion ? (config.config.variety_fallback || []).filter((f) => f && typeof f.resource === "string").map((f) => {
    const fallback: "full" | "base" = f.default === "base" ? "base" : "full";
    const value: "full" | "base" = f.value === "base" || f.value === "full" ? f.value : fallback;
    return { resource: f.resource, value, isDefault: f.value === null || f.value === undefined, defaultValue: fallback };
  }) : [];
  const allow = regionalAllow(ctx);
  const held = ctx.memory[BASE_CONFIRM] as BaseSwitchConfirm | undefined;
  // A question about a language or base that is gone (settings changed meanwhile) is not drawn.
  const confirm = held && languages.some((l) => l.locale === held.locale && l.bases.some((b) => b.tag === held.tag)) ? held : null;
  return { ...base(ctx, row), languages, files, allow,
    allowLine: allow === "read_only" ? approvalRefusal(ctx, "read_only")
      : allow === "needed" ? ctx.t("Press Allow Changes in this section to change the base, the written-in variety, the on switch or an old name.") : "",
    confirm };
}

// ---- the views -----------------------------------------------------------------------------------

/**
 * Audit > Overview's project choices, or null before the tool sent its catalog and the project's
 * settings view (nothing is guessed). A row the tool does not describe, or whose data an older tool
 * does not send, is left out.
 */
export function overviewSettingsView(ctx: TabContext): OverviewSettingsView | null {
  const data = settingsOf(ctx);
  const config = configOf(ctx);
  const group = data?.view.catalog?.groups.find((g) => g.id === OVERVIEW_GROUP);
  if (!data || !config || !group) {
    return null;
  }
  const entry = projectEntry(ctx, data);
  const c = config.config;
  const listed = listedLanguages(ctx, config);
  const d9 = rowOf(data, "D9");
  const d10 = rowOf(data, "D10");
  const d11 = rowOf(data, "D11");
  const d12 = rowOf(data, "D12");
  const e3 = rowOf(data, "E3");
  const variants = c.english_variants;
  // Only the listed languages the tool says are ambiguous get a pick (pt, zh, es, fr).
  const ambiguous = listed.filter((l) => strings(c.varieties?.[l.locale]).length > 0);
  // WS27: a tool that sends variety_settings gets the regional row; the old name ticks only otherwise, so the
  // two never offer conflicting ways to say the same thing.
  const regional = d9 && c.variety_settings ? regionalView(ctx, config, d9) : null;
  const view: OverviewSettingsView = {
    title: group.label,
    about: group.about,
    // The tool's own flag first; the projconf view's "held in the tool's folder" when the flag is absent.
    copyHeld: entry?.copy_editable ?? (config.saved.in_hub && !config.approved),
    regional,
    varieties: d9 && !c.variety_settings && c.varieties && ambiguous.length ? { ...base(ctx, d9), items: ambiguous.map((l) => ({ ...l,
      // The stored name (one string) shown as ticks; a name that is not one of the offered ones ticks nothing.
      chosen: ticked(c.language_names?.[l.locale] || "", strings(c.varieties?.[l.locale])),
      choices: strings(c.varieties?.[l.locale]),
      // A hand-edited name is passed through unchanged so the screen shows it instead of empty ticks.
      custom: customName(c.language_names?.[l.locale] || "", strings(c.varieties?.[l.locale])) })) } : null,
    variants: d12 && variants ? { ...base(ctx, d12), on: shownSwitch(ctx, d12.id, variants.enabled !== false) } : null,
    keepKeys: d10 && variants ? { ...base(ctx, d10), items: strings(variants.keep_us_keys), maxEntry: MAX_ENTRY } : null,
    phrases: d11 && variants ? { ...base(ctx, d11), items: strings(variants.protected_phrases), maxEntry: MAX_ENTRY } : null,
    // The registry entry is needed for its name and its list; an unlisted project has no row.
    runLocales: e3 && entry && listed.length ? { ...base(ctx, e3), items: listed.map((l) => ({ ...l,
      on: strings(entry.run_locales).includes(l.locale) })) } : null,
  };
  return view;
}

/**
 * Run > Translate's project choices, or null before the tool sent its catalog. D8 needs the project's
 * settings view; C5-C7 and E1 need the project's entry in the tool's list.
 */
export function translateSettingsView(ctx: TabContext): TranslateSettingsView | null {
  const data = settingsOf(ctx);
  const group = data?.view.catalog?.groups.find((g) => g.id === RUN_GROUP);
  if (!data || !group) {
    return null;
  }
  const config = configOf(ctx);
  const entry = projectEntry(ctx, data);
  const listed = config ? listedLanguages(ctx, config) : [];
  const d8 = rowOf(data, "D8");
  const c5 = rowOf(data, "C5");
  const c6 = rowOf(data, "C6");
  const c7 = rowOf(data, "C7");
  const c12 = rowOf(data, "C12");
  const c13 = rowOf(data, "C13");
  const e1 = rowOf(data, "E1");
  const d13 = rowOf(data, "D13");
  const d14 = rowOf(data, "D14");
  const context = config?.config.context;
  // The tool saves C5-C7, C12 and C13 only for an approved project; any other gets them off with the reason.
  const off: OffReason | null = entry && !entry.editable ? "not_allowed" : null;
  const share = entry?.settings.tm?.share === "off" ? "off" : "exact";
  const perLanguage = entry?.settings.tm?.locales || {};
  const toneItem = (l: NamedLanguage): ToneItem => {
    const r = config?.config.register_languages?.[l.locale];
    // An older tool sends only the screen-set picks: the two named tones, else nothing of its own.
    if (!r) {
      const v = config?.config.register?.[l.locale];
      const named = v === "formal" || v === "informal" ? v : "";
      return { ...l, value: named, text: named || null, own: named || null, source: named ? "own" : "none",
        fromName: null, unset: toneAll() ? "project" : "none", unsetName: null, hand: false, defaultTone: null, someTexts: 0 };
    }
    // The pick: a named tone of its own, else its own words or a shared hand-written rule ("custom"), else
    // none of its own (it then reads "Same as ..." or "Not set").
    const value: TonePick = r.own === "formal" || r.own === "informal" ? r.own : r.own || r.hand ? "custom" : "";
    return { ...l, value, text: r.value, own: r.own, source: r.source,
      fromName: r.from ? languageName(ctx, r.from, config) : null,
      unset: r.unset || "none", unsetName: r.unset_from ? languageName(ctx, r.unset_from, config) : null, hand: !!r.hand,
      defaultTone: r.default === "formal" || r.default === "informal" ? r.default : null,
      someTexts: typeof r.some_texts === "number" ? r.some_texts : 0 };
  };
  // UI plan 9.4: the project-wide tone, the unscoped rule the tool reports as register_all.
  const toneAll = (): "formal" | "informal" | "" => {
    const v = config?.config.register_all;
    return v === "formal" || v === "informal" ? v : "";
  };
  const reuseOf = (locale: string): "same" | "exact" | "off" => {
    const v = perLanguage[locale];
    return v === "exact" || v === "off" ? v : "same";
  };
  const view: TranslateSettingsView = {
    title: group.label,
    about: group.about,
    // Every listed language gets a tone line, with what Fill Missing Tones would fill counted by the tool.
    tone: d8 && listed.length ? { ...base(ctx, d8), all: toneAll(), items: listed.map(toneItem),
      missing: Object.keys(config?.config.register_missing || {}).length,
      maxTone: typeof config?.config.register_max === "number" ? config.config.register_max : 0 } : null,
    // Default on (the catalog's default): only a saved false shows off, as the tool reads it (nearby.enabled).
    nearby: c12 && entry ? { ...base(ctx, c12), on: shownSwitch(ctx, c12.id, entry.settings.nearby_texts !== false), off } : null,
    // Default on (the catalog's default): only a saved false shows off, as the tool reads it (json_format.enabled).
    format: c13 && entry ? { ...base(ctx, c13), on: shownSwitch(ctx, c13.id, entry.settings.format_json !== false), off } : null,
    cloud: c5 && entry ? { ...base(ctx, c5), on: shownSwitch(ctx, c5.id, entry.settings.allow_cloud_engines === true), off,
      widens: c5.confirm || null } : null,
    reuse: c6 && entry ? { ...base(ctx, c6), value: share, off } : null,
    reuseLocales: c7 && entry && listed.length ? { ...base(ctx, c7), items: listed.map((l) => ({ ...l, value: reuseOf(l.locale) })), off } : null,
    // Only an explicit true shows on: a project is out of background runs until the owner includes it.
    active: e1 && entry ? { ...base(ctx, e1), on: shownSwitch(ctx, e1.id, entry.active === true) } : null,
    // Both rows and the tool's context part are needed: an older tool sends neither, and nothing is guessed.
    app: d13 && d14 && context ? appView(ctx, d13, d14, context) : null,
    confirmId: (ctx.memory["projectSettings.confirmId"] as string | undefined) || null,
  };
  return view;
}

/** The D13/D14 row from the tool's `config.context`, with safe fallbacks for a value of the wrong type. */
function appView(ctx: TabContext, d13: CatalogRow, d14: CatalogRow, c: NonNullable<ProjectConfig["config"]["context"]>): AppContextView {
  const suggestion = c.suggestion && typeof c.suggestion.text === "string" && c.suggestion.text
    ? { text: c.suggestion.text, source: String(c.suggestion.source || "") } : null;
  return { ...base(ctx, d13), description: typeof c.description === "string" ? c.description : "",
    audience: typeof c.audience === "string" ? c.audience : "",
    // The tool's own limits, so the boxes refuse what the tool would refuse; the schema's values otherwise.
    maxDescription: typeof c.max_description === "number" ? c.max_description : MAX_DESCRIPTION,
    maxAudience: typeof c.max_audience === "number" ? c.max_audience : MAX_AUDIENCE,
    // A suggestion only stands in for an empty description; the tool also sends none once one is saved.
    suggestion: c.description ? null : suggestion,
    audienceText: { id: d14.id, label: d14.label || d14.id, about: d14.about || "" } };
}

/**
 * One typed description or audience, as the tool stores it: line breaks and runs of spaces become one space,
 * edges trimmed. Null when it is longer than *max* (refused in the row, never cut).
 */
export function cleanContext(value: string | null, max: number): string | null {
  const text = (value || "").split(/\s+/).filter(Boolean).join(" ");
  return text.length <= max ? text : null;
}

// ---- saving --------------------------------------------------------------------------------------

/** Store a row's outcome line. */
function setOutcome(ctx: TabContext, id: string, line: OutcomeView): void {
  ctx.memory[OUTCOMES] = { ...outcomes(ctx), [id]: line };
}

/**
 * Run one save for a row, with Saving in the row while it runs and the outcome after. `refusal` reads a
 * refusal the tool printed as a JSON document (projconf change exits 1 with one), else null.
 */
async function saveRow(ctx: TabContext, id: string, request: Parameters<TabContext["run"]>[0], done: string,
  switchValue?: boolean, refusal?: (json: unknown) => string | null,
  doneFrom?: (json: unknown) => string | null): Promise<boolean> {
  setOutcome(ctx, id, { phase: "saving", level: "checking", line: null, logRef: null });
  // A switch shows the clicked state while the save runs.
  if (switchValue !== undefined) {
    ctx.memory[PENDING] = { ...pendings(ctx), [id]: switchValue };
  }
  ctx.refresh();
  let outcome: RunOutcome;
  try {
    outcome = await ctx.run(request);
  } catch (err) {
    // The whole error is logged; the row quotes its first line, so the log is not the only place it is.
    ctx.log?.(`project setting ${id} threw: ${String((err as Error)?.message || err)}`);
    setOutcome(ctx, id, { phase: "refused", level: "problem", logRef: null,
      line: ctx.t("Not saved. {reason} Try again.", { reason: thrownReason(ctx.t, err) }) });
    ctx.refresh();
    return false;
  }
  const refused = refusal ? refusal(outcome.json) : null;
  if (outcome.ok && !refused) {
    // A list save says how many went in (the tool's counts); every other save says the fixed line.
    setOutcome(ctx, id, { phase: "saved", level: "ok", line: (doneFrom ? doneFrom(outcome.json) : null) || done, logRef: null });
    return true;
  }
  if (!refused && (outcome.reason === "busy" || outcome.reason === "disabled" || outcome.reason === "no_tool")) {
    // A run that never started is not a refusal by the tool: its summary says why, in yellow.
    setOutcome(ctx, id, { phase: "refused", level: "attention", line: outcome.summary, logRef: null });
  } else {
    // The tool's own reason: the refusal in its document, else its last plain message line.
    const reason = refused || outcome.message || outcome.summary;
    ctx.log?.(`project setting ${id} refused (${outcome.reason} ${outcome.code ?? ""}): ${reason}`);
    setOutcome(ctx, id, { phase: "refused", level: "problem", logRef: outcome.log ? ctx.ref(outcome.log) : null,
      line: ctx.t("Not saved. {reason}", { reason }) });
  }
  return false;
}

/** The first refusal reason of a projconf change document, or null. */
function changeRefusal(json: unknown): string | null {
  const doc = json as ProjectConfigChange | null;
  return doc && Array.isArray(doc.refused) && doc.refused.length ? doc.refused[0].reason || null : null;
}

/** One `projconf change` op on the tool's copy; the Save to Project bar then offers to write it. */
async function projconfChange(ctx: TabContext, id: string, op: string, value: string, switchValue?: boolean): Promise<void> {
  const folder = ctx.project?.folder || dataOf(ctx.check<ProjectCheck>("project"))?.project.folder || "";
  await saveRow(ctx, id, { label: ctx.t("Changing the project's settings"), script: "translate",
    args: ["projconf", folder, "change", "--op", op, "--value", value, "--json"], log: "onFailure", resultInTab: true },
  ctx.t("Changed. Save to Project to keep it."), switchValue, changeRefusal);
  // The settings view (and the Save to Project bar with it) and the counts follow the change, as Add
  // Language does.
  ctx.requestCheck("projconf", "project setting changed");
  ctx.requestCheck("project", "project setting changed");
  ctx.refresh();
}

/** The result line of a list add, from the tool's counts: "Added 240, 12 already there" (+ skipped). */
function countsLine(ctx: TabContext, json: unknown): string | null {
  const counts = (json as ProjectConfigChange | null)?.counts;
  if (!counts) {
    return null;
  }
  const line = ctx.t("Added {added}, {already} already there", { added: String(counts.added), already: String(counts.already) });
  // Entries the tool could not keep (too long or control characters) are named, never dropped silently.
  return counts.skipped > 0 ? ctx.t("{line}, {skipped} skipped", { line, skipped: String(counts.skipped) }) : line;
}

/**
 * Add a whole list to D10 or D11 in ONE tool call: the text travels on stdin (thousands of entries do
 * not fit a command line, and one process beats thousands of spawns). The tool splits, deduplicates
 * and counts; the row shows its counts.
 */
async function projconfAddMany(ctx: TabContext, id: string, kind: "keep" | "phrase", text: string, locale?: string): Promise<void> {
  const folder = ctx.project?.folder || dataOf(ctx.check<ProjectCheck>("project"))?.project.folder || "";
  // WS27: a regional language's list goes through its own op with "LANG=-" (the list on stdin); the English
  // lists keep their english-variants form.
  const opValue = locale ? [kind === "keep" ? "add-keep-base-many" : "add-variety-phrase-many", `${locale}=-`]
    : ["english-variants", `add-${kind}-many:-`];
  await saveRow(ctx, id, { label: ctx.t("Changing the project's settings"), script: "translate",
    args: ["projconf", folder, "change", "--op", opValue[0], "--value", opValue[1], "--json"],
    stdin: text, log: "onFailure", resultInTab: true },
  ctx.t("Changed. Save to Project to keep it."), undefined, changeRefusal, (json) => countsLine(ctx, json));
  ctx.requestCheck("projconf", "project setting changed");
  ctx.requestCheck("project", "project setting changed");
  ctx.refresh();
}

/** One `projects` registry op (set-active, set-locales); the settings check reads the registry again. */
async function registryChange(ctx: TabContext, id: string, args: string[], switchValue?: boolean): Promise<void> {
  await saveRow(ctx, id, { label: ctx.t("Saving settings"), script: "translate", args: ["projects", ...args],
    log: "onFailure", resultInTab: true }, ctx.t("Saved."), switchValue);
  ctx.requestCheck("settings", "project setting saved");
  ctx.refresh();
}

/** One `settings set project:NAME` save (C5-C7); refused by the tool with a change set for an unapproved project. */
async function projectSettingSet(ctx: TabContext, id: string, name: string, path: string, value: unknown,
  switchValue?: boolean): Promise<void> {
  await saveRow(ctx, id, { label: ctx.t("Saving settings"), script: "translate",
    args: ["settings", "set", `project:${name}`, path, JSON.stringify(value)], log: "always", resultInTab: true },
  ctx.t("Saved."), switchValue);
  ctx.requestCheck("settings", "project setting saved");
  ctx.refresh();
}

// ---- the clicks ----------------------------------------------------------------------------------

/**
 * Why C5-C7 do not save for this project: the tool saves them only once changes are allowed. Fix (UI
 * guide 7.11): the line is shown on the Translate tab, which draws its own Allow Changes at the top, so
 * sending the owner to the Overview tab named the wrong place. The wording matches the Translate
 * screen's own reason line (translate.settings.reason.not_allowed).
 */
function notAllowedLine(ctx: TabContext): string {
  return ctx.t("Changes to this project are not allowed yet. Press Allow Changes at the top of this tab first.");
}

/** A string argument of a click, or null. */
function str(args: unknown, name: string): string | null {
  const v = args && typeof args === "object" ? (args as Record<string, unknown>)[name] : undefined;
  return typeof v === "string" ? v : null;
}

/** A boolean argument of a click, or null. */
function bool(args: unknown, name: string): boolean | null {
  const v = args && typeof args === "object" ? (args as Record<string, unknown>)[name] : undefined;
  return typeof v === "boolean" ? v : null;
}

/** A free word typed in a list's text box: trimmed, one line, not empty, not too long; else null. */
export function cleanWord(value: string | null): string | null {
  const word = (value || "").trim();
  return word && word.length <= MAX_WORD && !/[\r\n\t]/.test(word) ? word : null;
}

/**
 * A custom tone typed in the tone row: trimmed, one line, not empty and within the tool's limit; else null.
 * A limit of 0 (an older tool that does not say) takes nothing, since that tool refuses custom tones.
 */
export function cleanTone(value: string | null, max: number): string | null {
  const text = (value || "").trim();
  return text && text.length <= max && !/[\r\n\t]/.test(text) ? text : null;
}

/**
 * A write the tool refuses while changes are not allowed (base, written-in, on switch, Convert): refused here
 * first with the row's own line, which says where Allow Changes is, so the click still ends visibly.
 */
function allowFirst(ctx: TabContext, view: RegionalView): boolean {
  if (!view.allow) {
    return false;
  }
  // Attention either way: the line names the fix (Allow Changes in this section) or says nothing can change it.
  setOutcome(ctx, "D9", { phase: "refused", level: "attention", logRef: null, line: view.allowLine });
  ctx.refresh();
  return true;
}

/**
 * One click of the regional row (WS27 Design 9). `act` names the control; every value is checked against
 * what the row offered, so a stale or forged click changes nothing. Returns false when nothing was done
 * (the caller redraws).
 */
async function handleRegional(ctx: TabContext, view: RegionalView, id: string, locale: string | null,
  args: unknown): Promise<boolean> {
  // A word list of one language: "D9:keep:pt" or "D9:phrase:pt".
  const listMatch = /^D9:(keep|phrase):(.+)$/.exec(id);
  if (listMatch) {
    const kind = listMatch[1] as "keep" | "phrase";
    const lang = view.languages.find((l) => l.locale === listMatch[2]);
    if (!lang) {
      return false;
    }
    const items = kind === "keep" ? lang.keepBase.items : lang.phrases.items;
    const add = cleanWord(str(args, "add"));
    const remove = str(args, "remove");
    const many = str(args, "addMany");
    if (many !== null && many.trim()) {
      // Same limit as the English lists: refused visibly in the row, never cut.
      if (many.length > MAX_LIST_CHARS) {
        setOutcome(ctx, id, { phase: "refused", level: "problem", logRef: null,
          line: ctx.t("Not saved. The list is too long. Split it into smaller files and add them one at a time.") });
        ctx.refresh();
        return true;
      }
      await projconfAddMany(ctx, id, kind, many, lang.locale);
      return true;
    }
    const op = kind === "keep" ? "keep-base" : "variety-phrase";
    // Not added twice; only a listed one can be removed.
    if (add && !items.includes(add)) {
      await projconfChange(ctx, id, `add-${op}`, `${lang.locale}=${add}`);
      return true;
    }
    if (remove !== null && items.includes(remove)) {
      await projconfChange(ctx, id, `remove-${op}`, `${lang.locale}=${remove}`);
      return true;
    }
    return false;
  }
  const act = str(args, "act");
  // The files choice is per translation file, not per language.
  if (act === "fallback") {
    const resource = str(args, "resource");
    const value = str(args, "value");
    const file = view.files.find((f) => f.resource === resource);
    // Only a change is sent; picking the format's default sends "" (back to the default, not a stored copy of it).
    if (file && (value === "full" || value === "base") && value !== file.value) {
      await projconfChange(ctx, "D9", "set-variety-fallback", `${file.resource}=${value === file.defaultValue ? "" : value}`);
      return true;
    }
    return false;
  }
  const lang = view.languages.find((l) => l.locale === locale);
  if (!lang) {
    return false;
  }
  const tag = str(args, "tag");
  const on = bool(args, "on");
  switch (act) {
    case "base": {
      // A base the tool offers; picking the one in force (already chosen) changes nothing.
      if (!tag || !lang.bases.some((b) => b.tag === tag) || (lang.explicit && tag === lang.base)) {
        return false;
      }
      if (allowFirst(ctx, view)) {
        return true;
      }
      // Texts written in another variety become outdated once this base is in force: ask in the row first.
      const from = lang.writtenIn?.value;
      if (from && from !== tag && lang.enabled) {
        ctx.memory[BASE_CONFIRM] = { locale: lang.locale, language: lang.name, tag,
          from: lang.writtenIn!.choices.find((c) => c.tag === from)?.name || from } satisfies BaseSwitchConfirm;
        ctx.refresh();
        return true;
      }
      await projconfChange(ctx, "D9", "set-variety-base", `${lang.locale}=${tag}`);
      return true;
    }
    case "switchBase": {
      // Only the open question's own answer switches; it is read again, not taken from the click.
      const held = view.confirm;
      delete ctx.memory[BASE_CONFIRM];
      if (!held || held.locale !== lang.locale || allowFirst(ctx, view)) {
        ctx.refresh();
        return true;
      }
      await projconfChange(ctx, "D9", "set-variety-base", `${lang.locale}=${held.tag}`);
      return true;
    }
    case "keepBase":
      // Keep: the question closes and nothing changes.
      delete ctx.memory[BASE_CONFIRM];
      ctx.refresh();
      return true;
    case "region": {
      // A region variety of this language: the tick adds or removes it in the project's languages.
      const region = lang.regions.find((r) => r.tag === tag);
      if (!region || on === null || on === region.on) {
        return false;
      }
      await projconfChange(ctx, "D9", on ? "add-locale" : "remove-locale", region.tag);
      return true;
    }
    case "enabled":
      if (on === null || on === lang.enabled) {
        return false;
      }
      // Turning a language back on can put a base switched while it was off into force: Allow Changes first.
      if (allowFirst(ctx, view)) {
        return true;
      }
      await projconfChange(ctx, "D9", "set-variety-enabled", `${lang.locale}=${on ? "on" : "off"}`, on);
      return true;
    case "adapt":
      if (on === null || on === lang.adapt) {
        return false;
      }
      await projconfChange(ctx, "D9", "set-variety-adapt", `${lang.locale}=${on ? "on" : "off"}`, on);
      return true;
    case "writtenIn": {
      // A variety of the language, or "" to go back to what the tool detects.
      const valid = tag === "" ? lang.writtenIn?.configured : lang.writtenIn?.choices.some((c) => c.tag === tag) && tag !== lang.writtenIn?.value;
      if (tag === null || !lang.writtenIn || !valid) {
        return false;
      }
      if (allowFirst(ctx, view)) {
        return true;
      }
      await projconfChange(ctx, "D9", "set-variety-written-in", `${lang.locale}=${tag}`);
      return true;
    }
    case "convert":
      // Convert turns an old one-name or joined name into the base, written-in and region settings.
      if (!lang.oldName || lang.oldName.kind === "custom") {
        return false;
      }
      if (allowFirst(ctx, view)) {
        return true;
      }
      await projconfChange(ctx, "D9", "convert-language-name", lang.locale);
      return true;
    case "removeName":
      // A hand-written name is no longer read by prompts (the base names the variety): removing it clears the note.
      if (!lang.oldName || lang.oldName.kind !== "custom") {
        return false;
      }
      await projconfChange(ctx, "D9", "set-language-name", `${lang.locale}=`);
      return true;
    default:
      return false;
  }
}

/**
 * One click of Overview's project choices (op "projectSetting" with the row id). Every value is checked
 * against what the screen was offered: a name not offered, a language not listed or a word not in the
 * list changes nothing (the redraw puts the control back).
 */
export async function handleOverviewSetting(args: unknown, ctx: TabContext): Promise<void> {
  const view = overviewSettingsView(ctx);
  const id = str(args, "id");
  const locale = str(args, "locale");
  // WS27: the regional row and its per-language word lists.
  if (view?.regional && id && (id === "D9" || id.startsWith("D9:"))) {
    if (await handleRegional(ctx, view.regional, id, locale, args)) {
      return;
    }
  } else if (view?.varieties && id === "D9") {
    const item = view.varieties.items.find((i) => i.locale === locale);
    const value = str(args, "value");
    const on = bool(args, "on");
    // The one action that clears a hand-edited name: Replace with ticks. It sends the default name (empty)
    // so the ticks start from nothing.
    if (item?.custom && bool(args, "replace") === true) {
      await projconfChange(ctx, "D9", "set-language-name", `${item.locale}=`);
      return;
    }
    // A tick or untick of one offered name; a name the tool did not offer for that language changes nothing.
    // While a hand-edited name stands, a tick changes nothing: it would overwrite the name unasked.
    if (item && !item.custom && value !== null && on !== null && item.choices.includes(value)) {
      // Rebuilt in the offered order, so the stored name is the same whatever order the ticks came in.
      const next = item.choices.filter((c) => (c === value ? on : item.chosen.includes(c)));
      if (next.join("|") !== item.chosen.join("|")) {
        // Nothing ticked sends "TAG=" (the tool's default name again).
        await projconfChange(ctx, "D9", "set-language-name", `${item.locale}=${next.join(VARIETY_JOINER)}`);
        return;
      }
    }
  } else if (view?.variants && id === "D12") {
    const on = bool(args, "on");
    if (on !== null) {
      await projconfChange(ctx, "D12", "english-variants", on ? "enable" : "disable", on);
      return;
    }
  } else if ((view?.keepKeys && id === "D10") || (view?.phrases && id === "D11")) {
    const row = id === "D10" ? view!.keepKeys! : view!.phrases!;
    const kind = id === "D10" ? "keep" : "phrase";
    const add = cleanWord(str(args, "add"));
    const remove = str(args, "remove");
    const many = str(args, "addMany");
    // A pasted or imported list: one call for all of it. An empty list changes nothing; a list over the
    // limit is refused in the row (visible), never cut.
    if (many !== null && many.trim()) {
      if (many.length > MAX_LIST_CHARS) {
        setOutcome(ctx, id, { phase: "refused", level: "problem", logRef: null,
          line: ctx.t("Not saved. The list is too long. Split it into smaller files and add them one at a time.") });
        ctx.refresh();
        return;
      }
      await projconfAddMany(ctx, id, kind, many);
      return;
    }
    // A word already listed is not added twice; only a listed one can be removed.
    if (add && !row.items.includes(add)) {
      await projconfChange(ctx, id, "english-variants", `add-${kind}:${add}`);
      return;
    }
    if (remove !== null && row.items.includes(remove)) {
      await projconfChange(ctx, id, "english-variants", `remove-${kind}:${remove}`);
      return;
    }
  } else if (view?.runLocales && id === "E3") {
    const on = bool(args, "on");
    const item = view.runLocales.items.find((i) => i.locale === locale);
    const name = registryName(ctx);
    if (item && on !== null && name) {
      const current = strings(projectEntry(ctx)?.run_locales);
      const next = (on ? [...current.filter((l) => l !== item.locale), item.locale] : current.filter((l) => l !== item.locale)).sort();
      // No tag means every language (none ticked = all), so the last untick sends none.
      await registryChange(ctx, "E3", ["set-locales", name, ...next]);
      return;
    }
  }
  ctx.refresh();
}

/**
 * One click of Translate's project choices (op "projectSetting" with the row id). C5-C7, C12 and C13 are refused here
 * too while changes to the project are not allowed (the screen drew them off), with the reason in the
 * row, so a stale click still ends visibly.
 */
export async function handleTranslateSetting(args: unknown, ctx: TabContext): Promise<void> {
  // Save App Details (D13) writes one change per changed box: after Stop on the run bar, the second
  // write of the same click must not start. Every other row here is a single run and is unaffected.
  ctx = stepped(ctx);
  const view = translateSettingsView(ctx);
  const data = settingsOf(ctx);
  const id = str(args, "id");
  const locale = str(args, "locale");
  const name = registryName(ctx);
  const notAllowed = (rowId: string): boolean => {
    const row = rowId === "C5" ? view?.cloud : rowId === "C6" ? view?.reuse : rowId === "C12" ? view?.nearby : rowId === "C13" ? view?.format : view?.reuseLocales;
    if (row?.off) {
      setOutcome(ctx, rowId, { phase: "refused", level: "attention", logRef: null, line: notAllowedLine(ctx) });
      ctx.refresh();
      return true;
    }
    return false;
  };
  if (view?.tone && id === "D8" && str(args, "scope") === "all") {
    // UI plan 9.4: one tone for the whole project; the per-language picks stay its exceptions.
    const value = str(args, "value");
    if ((value === "" || value === "formal" || value === "informal") && value !== view.tone.all) {
      await projconfChange(ctx, "D8", "set-register-all", value);
      return;
    }
  } else if (view?.tone && id === "D8" && str(args, "act") === "fill") {
    // Fill Missing Tones: every language with no tone gets its default in one change; only sent while
    // the tool counts some, so a stale click on a filled row changes nothing.
    if (view.tone.missing > 0) {
      await projconfChange(ctx, "D8", "fill-register", "missing");
      return;
    }
  } else if (view?.tone && id === "D8") {
    const item = view.tone.items.find((i) => i.locale === locale);
    const value = str(args, "value");
    // "" is none of its own (Same as ... or Not set); the two named tones as before.
    if (item && (value === "" || value === "formal" || value === "informal") && value !== item.value) {
      await projconfChange(ctx, "D8", "set-register", `${item.locale}=${value}`);
      return;
    }
    // The project's own words for this language: one line within the tool's limit, and only a change is sent.
    const text = cleanTone(str(args, "text"), view.tone.maxTone);
    if (item && value === "custom" && text && text !== item.own) {
      await projconfChange(ctx, "D8", "set-register", `${item.locale}=${text}`);
      return;
    }
  } else if (view?.cloud && id === "C5" && name) {
    const on = bool(args, "on");
    const row = rowOf(data, "C5");
    // A real true or false for a row the tool can save; refused with its reason while not allowed.
    if (on !== null && row?.set_path) {
      if (notAllowed("C5")) {
        return;
      }
      // Widening (on) goes through the confirm path with the catalog's sentence. Owner ruling: the switch's click is
      // the go-ahead (reversible), so the question is direct; the sentence stays visible in the row (view.cloud.widens).
      if (on && row.confirm) {
        ctx.memory["projectSettings.confirmId"] = ctx.askConfirm({ text: row.confirm, action: ctx.t("Turn On"),
          data: { kind: "projectSetting", id: "C5", value: true } satisfies ProjectSettingPending, direct: true });
        ctx.refresh();
        return;
      }
      await projectSettingSet(ctx, "C5", name, row.set_path, on, on);
      return;
    }
  } else if (view?.nearby && id === "C12" && name) {
    const on = bool(args, "on");
    const row = rowOf(data, "C12");
    // A real true or false that differs from the shown value; refused with its reason while not allowed.
    if (on !== null && row?.set_path && on !== view.nearby.on) {
      if (notAllowed("C12")) {
        return;
      }
      // No question: turning it on or off sends no text anywhere new and widens nothing.
      await projectSettingSet(ctx, "C12", name, row.set_path, on, on);
      return;
    }
  } else if (view?.format && id === "C13" && name) {
    const on = bool(args, "on");
    const row = rowOf(data, "C13");
    // A real true or false that differs from the shown value; refused with its reason while not allowed.
    if (on !== null && row?.set_path && on !== view.format.on) {
      if (notAllowed("C13")) {
        return;
      }
      // No question: every rewritten file keeps a backup with Undo, and off only stops the rewriting (the check stays).
      await projectSettingSet(ctx, "C13", name, row.set_path, on, on);
      return;
    }
  } else if (view?.reuse && id === "C6" && name) {
    const value = str(args, "value");
    const row = rowOf(data, "C6");
    // Only the two choices the catalog offers; the one already in use saves nothing.
    if ((value === "exact" || value === "off") && row?.set_path && value !== view.reuse.value) {
      if (notAllowed("C6")) {
        return;
      }
      await projectSettingSet(ctx, "C6", name, row.set_path, value);
      return;
    }
  } else if (view?.reuseLocales && id === "C7" && name) {
    const item = view.reuseLocales.items.find((i) => i.locale === locale);
    const value = str(args, "value");
    const row = rowOf(data, "C7");
    // Only a listed language and one of the three choices; the choice already in use saves nothing.
    if (item && (value === "same" || value === "exact" || value === "off") && row?.set_path && value !== item.value) {
      if (notAllowed("C7")) {
        return;
      }
      // A path inside the per-language map is allowed by the tool; null clears the language's choice.
      await projectSettingSet(ctx, "C7", name, `${row.set_path}.${item.locale}`, value === "same" ? null : value);
      return;
    }
  } else if (view?.app && id === "D13") {
    // Both boxes travel together on Save App Details; only the parts that changed are sent.
    const description = cleanContext(str(args, "description"), view.app.maxDescription);
    const audience = cleanContext(str(args, "audience"), view.app.maxAudience);
    if (description === null || audience === null) {
      // Too long: said in the row with the limit, so the click never ends silently and nothing is cut.
      setOutcome(ctx, "D13", { phase: "refused", level: "problem", logRef: null,
        line: ctx.t("Not saved. Keep the description to {description} characters and the users to {audience}.",
          { description: String(view.app.maxDescription), audience: String(view.app.maxAudience) }) });
      ctx.refresh();
      return;
    }
    const changes: [string, string][] = [];
    if (description !== view.app.description) {
      changes.push(["set-app-description", description]);
    }
    if (audience !== view.app.audience) {
      changes.push(["set-app-audience", audience]);
    }
    // One op per changed part; a refused first part stops there, so the row shows that refusal.
    for (const [op, value] of changes) {
      await projconfChange(ctx, "D13", op, value);
      if (outcomes(ctx)["D13"]?.phase !== "saved") {
        return;
      }
    }
    // Nothing differs from what is saved: said in the row, so the click still ends visibly.
    if (!changes.length) {
      setOutcome(ctx, "D13", { phase: "saved", level: "ok", logRef: null, line: ctx.t("Already saved.") });
      ctx.refresh();
    }
    return;
  } else if (view?.active && id === "E1" && name) {
    const on = bool(args, "on");
    if (on !== null) {
      await registryChange(ctx, "E1", ["set-active", name, on ? "on" : "off"], on);
      return;
    }
  }
  ctx.refresh();
}

/** The C5 confirm click: looked up again, since the catalog or the approval may have changed since. */
export async function confirmTranslateSetting(pending: ProjectSettingPending, ctx: TabContext): Promise<void> {
  delete ctx.memory["projectSettings.confirmId"];
  const row = pending.id === "C5" ? rowOf(settingsOf(ctx), "C5") : null;
  const entry = projectEntry(ctx);
  const name = registryName(ctx);
  if (!row?.set_path || !entry || !name || pending.value !== true) {
    ctx.refresh();
    return;
  }
  // The approval was taken back while the question was open: the row says why nothing was saved.
  if (!entry.editable) {
    setOutcome(ctx, "C5", { phase: "refused", level: "attention", logRef: null, line: notAllowedLine(ctx) });
    ctx.refresh();
    return;
  }
  await projectSettingSet(ctx, "C5", name, row.set_path, true, true);
}

/** The confirm bar of this part was answered or closed some other way: its id is forgotten. */
export function forgetSettingConfirm(ctx: TabContext): void {
  delete ctx.memory["projectSettings.confirmId"];
}
