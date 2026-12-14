/*
 * Run > Translate, regional varieties of other languages (WS27 Design 9 and 8a).
 *
 * Two parts beside the Create Regional Varieties card (translate.ts):
 *   - per language and per regional version, the counts the variants preview reported and every warning
 *     with its fix (UI guide 7.11): each fix is the act that clears that count, so the texts waiting for
 *     their base are shown per cause, never as one number under one button;
 *   - the "Regional differences" card: the base text beside the regional text, filled by the tab's own
 *     read-only check (checks/kinds/flutter.ts runs `variety_preview`). It writes nothing; Show more reads
 *     the next rows with the same read-only command.
 *
 * Writes start only from a click: a settings change (Add <language>, Written in X, Keep Engine
 * Translations, Convert, Remove Name) runs on its click, like the Overview choices. Remake with Rules and
 * Replace With Rules run on their one-click token too (plan 6b and 9.8): rules only, a backup of the run is
 * kept, and the card offers Undo of it (screens/undo.ts). The model runs (Adapt with the Model, Translate
 * Again) still ask inline first, and only they carry the owner go-ahead, from that confirm click.
 *
 * The screen gets data (ids, counts, names); its sentences come from translate.en.json. Only confirm
 * bars, run labels and refusal lines are written here. No vscode import.
 */
import { FIX_LIST_MAX, TranslateFacts, VarietyPreviewFacts, VarietyRow, VarietyTagFacts, varietyPreviewFacts } from "../../checks/kinds/flutter";
import { CheckResult, ProjectCheck, ProjectConfig, VarietySettings } from "../../checks/types";
import { approvalState } from "../approval";
import { localesOf } from "../runService";
import { TabContext } from "../tab";
import { backupRunOf, clearUndo, offerUndo } from "../undo";
import { stepped } from "../steps";
import { reviewHooks } from "./review";
import { redoRunArgs, selectionJson } from "./reviewModel";
import { BeforeOutcome, runBeforeSteps } from "./afterRunSteps";

/** Rows the card shows per page (variety-preview.v1 `--limit`; the cached check keeps the first page). */
export const VARIETY_PAGE = 20;

/** The card (data-anchor) the variety fixes and their runs report in. */
export const VARIETY_ANCHOR = "regional";

/** The start of the one-click keys of Remake with Rules and Replace With Rules ("variety:remake:pt-PT"). */
export const VARIETY_KEY_PREFIX = "variety:";

/** The rules-only fixes that write on their one click (no confirm; Undo instead, plan 9.8). */
const ONE_CLICK_FIXES: readonly VarietyFixId[] = ["remake", "replaceRules"];

/** The memory key of the picked regional version in the Regional differences card. */
const PICK = "varietyPick";
/** The memory key of rows read by Show more, per tag, with the check time they belong to. */
const EXTRA = "varietyExtra";

/** A fix the screen offers beside a warning; `tag` or `locale` says what it acts on. */
export type VarietyFixId =
  | "addLanguage" | "translateLanguage" | "writtenIn" | "translateAgain" | "adapt" | "remake" | "review"
  | "keepEngine" | "replaceRules" | "convert" | "removeName";

/** One button of a note: the fix, and the variety it names (Written in X). */
export interface VarietyFixButton {
  fix: VarietyFixId;
  /** The variety a Written in button names, else absent. */
  tag?: string;
  name?: string;
  /** Remake and Replace With Rules: the button's one-click token (the run starts on the click). */
  token?: string;
}

/**
 * One warning or neutral note. `id` picks its sentence on the screen; `count` is its number. `fixes` are its
 * buttons; a note whose fix needs Allow Changes while changes are not allowed carries `allowFirst` and no
 * buttons, and the screen says where Allow Changes is. Neutral notes (`level` "neutral") need no fix.
 */
export interface VarietyNote {
  id: "no_language" | "base_not_translated" | "written_in_unset" | "base_redo" | "base_protected_old"
    | "outdated_adapted" | "outdated_human" | "stale" | "engine_values" | "unknown_origin" | "rules_changed"
    | "old_name" | "custom_name" | "same_as_base" | "errors";
  level: "attention" | "neutral";
  count: number;
  fixes: VarietyFixButton[];
  allowFirst: boolean;
}

/** One regional version (a region tag such as pt-PT, or a script variety such as zh-TW). */
export interface VarietyTagView {
  tag: string;
  name: string;
  kind: "region" | "script";
  writes: number;
  copies: number;
  removals: number;
  postEdits: number;
  notes: VarietyNote[];
}

/** One language with regional versions: its base, and the notes about its base texts. */
export interface VarietyLanguageView {
  locale: string;
  name: string;
  base: string;
  baseName: string;
  adapt: boolean;
  notes: VarietyNote[];
  tags: VarietyTagView[];
}

/** One preview row as the screen draws it. */
export interface VarietyRowView {
  key: string;
  english: string | null;
  base: string | null;
  result: string | null;
  current: string | null;
  madeBy: string | null;
  action: string;
  refusal: string | null;
  diff: VarietyRow["diff"];
}

/** The Regional differences card. */
export interface VarietyPreviewView {
  /** checking: skeleton rows; failed: the cleaned line and Open Log; ready: the rows. */
  status: "checking" | "ready" | "failed";
  tags: { tag: string; name: string; baseName: string; kind: "region" | "script"; total: number; adaptNotPreviewed: boolean;
    copies: number; rows: VarietyRowView[]; more: boolean }[];
  picked: string | null;
  /** The failed part's log token; the screen shows its path and Open Log. */
  log: string | null;
  logRef: string | null;
  /** True while Show more is reading the next rows. */
  loading: boolean;
}

/** The regional varieties part of the Translate state; null when the project has none. */
export interface VarietiesView {
  languages: VarietyLanguageView[];
  /** Languages whose Adapt with the model switch is on: the card offers Adapt with the Model for them. */
  adapt: { locales: string[]; candidates: number } | null;
  preview: VarietyPreviewView | null;
}

/** What a confirm bar of these fixes carries (kept in the extension, never sent). */
export interface VarietyRunData {
  kind: "variety";
  what: "adapt" | "remake" | "replaceRules" | "translateAgain";
  /** The region tag (remake, replaceRules) or the languages (adapt), or the list scope (translateAgain). */
  scope: string[];
  count: number;
}

/** The data of a check: this run's, else the last good one kept beside a failure. */
function dataOf<T>(result: CheckResult<T> | null): T | null {
  return result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null;
}

/** A count with thousands separators, for confirm bars. */
function n(value: number): string {
  return value.toLocaleString("en-US");
}

/** The language part of a tag ("pt-PT" is "pt"). */
function languageOf(tag: string): string {
  return tag.split("-")[0].toLowerCase();
}

/** Names by tag: the project check's, then the settings view's, then its list of languages it can add. */
function namer(ctx: TabContext): (tag: string) => string {
  const project = dataOf(ctx.check<ProjectCheck>("project"));
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  return (tag: string) => project?.languages.find((l) => l.locale === tag)?.name || config?.names?.[tag]
    || (Array.isArray(config?.available) ? config!.available.find((a) => a.locale === tag)?.name : undefined) || tag;
}

/** The per-language variety settings the projconf check read, or an empty map. */
function settingsOf(ctx: TabContext): Record<string, VarietySettings> {
  return dataOf(ctx.check<ProjectConfig>("projconf"))?.config.variety_settings || {};
}

/** The region and script tags a Create Regional Varieties click may write (post-edits only when some wait). */
export function varietyTags(facts: TranslateFacts | null): { region: string[]; script: string[] } {
  const v = facts?.regional?.varieties;
  return { region: (v?.tags || []).map((t) => t.locale), script: (v?.scripts || []).filter((s) => s.post_edits > 0).map((s) => s.locale) };
}

/** Texts a variety run would write: writes, copies, removals and post-edits (outdate rows change no text). */
export function varietyWrites(facts: TranslateFacts | null): number {
  const v = facts?.regional?.varieties;
  return (v?.tags || []).reduce((sum, t) => sum + t.writes + t.copies + t.removals, 0)
    + (v?.scripts || []).reduce((sum, s) => sum + s.post_edits, 0);
}

/** What the notes need to know about the project: whether writes go through, can be allowed, and models run. */
interface NoteEnv {
  allow: boolean;
  /** Fix (review): a read-only project can never be allowed, so its notes are neutral with no button. */
  readOnly: boolean;
  /** False in a build without translation runs: model fixes are not offered. */
  translation: boolean;
}

/** Fixes that run a model; not offered in a build without translation runs. */
const MODEL_FIXES: readonly VarietyFixId[] = ["adapt", "translateAgain", "translateLanguage"];

/** One note, or null when its count is zero. */
function note(id: VarietyNote["id"], count: number, fixes: VarietyFixButton[], env: NoteEnv, needsAllow: boolean,
  level: VarietyNote["level"] = "attention"): VarietyNote | null {
  if (!count) {
    return null;
  }
  // Fix (review): a read-only project has no way to clear anything here, so every note is neutral
  // information without a button (UI guide 7.11: no warning without its fix).
  if (env.readOnly) {
    return { id, level: "neutral", count, fixes: [], allowFirst: false };
  }
  // Fix (review): a model fix in a build without translation runs would only redraw; it is left out.
  const usable = env.translation ? fixes : fixes.filter((f) => !MODEL_FIXES.includes(f.fix));
  // A fix that writes settings or texts is not offered while changes are not allowed; the note says where to allow.
  const blocked = needsAllow && !env.allow;
  // With no fix left at all, the note is neutral information rather than a warning.
  const shown = blocked ? [] : usable;
  return { id, level: !blocked && !shown.length ? "neutral" : level, count, fixes: shown, allowFirst: blocked && usable.length > 0 };
}

/** The notes about one region tag's own texts. */
function tagNotes(t: VarietyTagFacts, adapt: boolean, allow: NoteEnv): VarietyNote[] {
  return [
    // Outdated adapted texts: the model makes them again (adapt on), else the rules remake them.
    note("outdated_adapted", t.outdated_adapted, [{ fix: adapt ? "adapt" : "remake" }], allow, true),
    // A person's text (or one approved before) whose base moved: Review keeps, edits or clears each.
    note("outdated_human", t.outdated_human, [{ fix: "review" }], allow, false),
    // Texts the rules no longer make. Fix (review): Review does not list them, so no screen can clear them
    // one by one yet; they are neutral information (they keep shipping as they are).
    note("stale", t.stale, [], allow, false, "neutral"),
    // Engine translations already in the regional file: Create Regional Varieties replaces them by rules,
    // or Keep Engine Translations turns the language's regional making off.
    note("engine_values", t.engine_values, [{ fix: "keepEngine" }], allow, true),
    // Texts nobody can say who made: Replace With Rules, or approve or clear them in Review (sentence).
    note("unknown_origin", t.unknown_origin, [{ fix: "replaceRules" }], allow, true),
    note("same_as_base", t.same_as_base, [], allow, false, "neutral"),
  ].filter((x): x is VarietyNote => x !== null);
}

/**
 * The notes of region tag `tag` with a one-click token on each Remake / Replace With Rules button. The token
 * carries the run's data (the tag and the count the note shows), so the click starts exactly that run.
 */
function withTokens(ctx: TabContext, tag: string, notes: VarietyNote[]): VarietyNote[] {
  // A host without one-click tokens gets the buttons without one; their op only says to click again.
  if (!ctx.oneClick) {
    return notes;
  }
  const issue = ctx.oneClick;
  return notes.map((n) => ({ ...n, fixes: n.fixes.map((f) => {
    if (!ONE_CLICK_FIXES.includes(f.fix)) {
      return f;
    }
    const data: VarietyRunData = { kind: "variety", what: f.fix as "remake" | "replaceRules", scope: [tag], count: n.count };
    return { ...f, token: issue(`${VARIETY_KEY_PREFIX}${f.fix}:${tag}`, data) };
  }) }));
}

/** The largest count of one waiting cause over a language's tags (each tag counts the same base texts). */
function waitingMax(tags: VarietyTagFacts[], cause: string): number {
  return tags.reduce((max, t) => Math.max(max, t.waiting_for_base[cause] || 0), 0);
}

/** The regional varieties part of the Translate state, or null when the project has none. */
export function varietiesView(ctx: TabContext): VarietiesView | null {
  const facts = dataOf(ctx.check<TranslateFacts>("flutter"));
  const v = facts?.regional?.varieties;
  const settings = settingsOf(ctx);
  const name = namer(ctx);
  const approval = approvalState(ctx);
  const allow: NoteEnv = { allow: approval === "ok_or_unknown", readOnly: approval === "read_only", translation: ctx.translation };
  // The languages: every one the preview reported, plus a listed language whose settings say something
  // needs a fix before anything is made (no bare language, an old name).
  const codes = new Set<string>([...(v?.tags || []).map((t) => t.language || languageOf(t.locale)),
    ...(v?.scripts || []).map((s) => languageOf(s.locale)), ...Object.keys(v?.languages || {})]);
  for (const [code, s] of Object.entries(settings)) {
    // Only once a base was chosen: a project that simply lists pt-BR, with no regional versions asked for, is fine.
    if ((s.explicit && !s.bare_listed && strings(s.listed).length) || s.name) {
      codes.add(code);
    }
  }
  if (!codes.size) {
    return null;
  }
  const languages = [...codes].map((code): VarietyLanguageView => {
    const s = settings[code];
    const tags = (v?.tags || []).filter((t) => (t.language || languageOf(t.locale)) === code);
    const scripts = (v?.scripts || []).filter((x) => languageOf(x.locale) === code);
    const base = v?.languages[code]?.base || s?.base || "";
    const adapt = v?.languages[code]?.adapt ?? s?.adapt ?? false;
    // Written in X: the base and the variety the evidence points at, from the settings view.
    const w = s?.written_in;
    const other = w?.result?.startsWith("other:") ? w.result.slice("other:".length)
      : Object.entries(w?.evidence || {}).sort((a, b) => b[1] - a[1]).map(([tag]) => tag).find((tag) => tag !== base)
      || strings(s?.varieties).find((tag) => tag !== base && tag !== code) || null;
    const writtenButtons: VarietyFixButton[] = base ? [{ fix: "writtenIn", tag: base, name: name(base) },
      ...(other ? [{ fix: "writtenIn" as const, tag: other, name: name(other) }] : [])] : [];
    const notes = [
      // A regional version listed without its language: nothing can be made until the language is added.
      s && s.explicit && !s.bare_listed && strings(s.listed).length ? note("no_language", strings(s.listed).length, [{ fix: "addLanguage" }], allow, true) : null,
      // Base texts missing, failed or outdated: a translation run of the language makes them (a write, so it
      // needs changes allowed like every Translate).
      note("base_not_translated", waitingMax(tags, "base_not_translated"), [{ fix: "translateLanguage" }], allow, true),
      // Nobody said what the existing texts were written in: the two Written in buttons.
      note("written_in_unset", waitingMax(tags, "written_in_unset"), writtenButtons, allow, true),
      // Machine base texts of an unknown or an old variety: Translate Again makes them in the base.
      note("base_redo", waitingMax(tags, "variety_unknown") + waitingMax(tags, "base_old_variety"), [{ fix: "translateAgain" }], allow, true),
      // A person's base text in the old variety: Review.
      note("base_protected_old", waitingMax(tags, "base_protected_old"), [{ fix: "review" }], allow, false),
      // An old name: Convert (one or joined names) or Remove Name (hand-written, no longer read).
      s?.name && s.name.kind !== "custom" ? note("old_name", 1, [{ fix: "convert" }], allow, true) : null,
      s?.name && s.name.kind === "custom" ? note("custom_name", 1, [{ fix: "removeName" }], allow, true) : null,
      // Script varieties made with a vocabulary rule that has since changed: Translate Again.
      note("rules_changed", scripts.reduce((sum, x) => sum + x.rules_changed, 0), [{ fix: "translateAgain" }], allow, true),
    ].filter((x): x is VarietyNote => x !== null);
    return {
      locale: code, name: name(code), base, baseName: base ? name(base) : "", adapt, notes,
      tags: [...tags.map((t): VarietyTagView => ({ tag: t.locale, name: name(t.locale), kind: "region", writes: t.writes, copies: t.copies,
        removals: t.removals, postEdits: 0, notes: withTokens(ctx, t.locale, tagNotes(t, adapt, allow)) })),
      ...scripts.map((x): VarietyTagView => ({ tag: x.locale, name: name(x.locale), kind: "script", writes: 0, copies: 0, removals: 0,
        postEdits: x.post_edits, notes: [] }))],
    };
  }).sort((a, b) => a.name.localeCompare(b.name));
  const adaptOn = languages.filter((l) => l.adapt && l.tags.some((t) => t.kind === "region"));
  const candidates = (v?.tags || []).filter((t) => adaptOn.some((l) => l.locale === (t.language || languageOf(t.locale))))
    .reduce((sum, t) => sum + t.adapt_candidates + t.outdated_adapted, 0);
  return {
    languages,
    adapt: adaptOn.length ? { locales: adaptOn.map((l) => l.locale), candidates } : null,
    preview: previewView(ctx, facts, name),
  };
}

/** A string list, whatever the document held. */
function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((x): x is string => typeof x === "string") : [];
}

/** One preview row as the screen draws it. */
function rowView(r: VarietyRow): VarietyRowView {
  return { key: r.key, english: r.english, base: r.base_text, result: r.result, current: r.current, madeBy: r.made_by_now,
    action: r.action, refusal: r.refusal, diff: r.diff };
}

/** Rows read by Show more for the facts of this check time; older ones are dropped (the rows moved). */
function extraRows(ctx: TabContext, at: string | null): Record<string, VarietyRow[]> {
  const held = ctx.memory[EXTRA] as { at: string | null; rows: Record<string, VarietyRow[]> } | undefined;
  return held && held.at === at ? held.rows : {};
}

/** The Regional differences card, or null when the project has no regional versions to preview. */
function previewView(ctx: TabContext, facts: TranslateFacts | null, name: (tag: string) => string): VarietyPreviewView | null {
  const check = ctx.check<TranslateFacts>("flutter");
  const v = facts?.regional?.varieties;
  if (!v || (!v.tags.length && !v.scripts.length)) {
    return null;
  }
  if (facts?.varietyPreviewError) {
    const log = facts.varietyPreviewLog || null;
    return { status: "failed", tags: [], picked: null, log, logRef: log ? ctx.ref(log) : null, loading: false };
  }
  const preview: VarietyPreviewFacts | null | undefined = facts?.varietyPreview;
  if (!preview) {
    return { status: "checking", tags: [], picked: null, log: null, logRef: null, loading: false };
  }
  const at = check ? (check.ok ? check.at : check.lastGood?.at || null) : null;
  const extra = extraRows(ctx, at);
  const copies = new Map(v.tags.map((t) => [t.locale, t.copies]));
  const tags = preview.tags.map((t) => {
    const rows = [...t.rows, ...(extra[t.locale] || [])];
    return { tag: t.locale, name: name(t.locale), baseName: t.base ? name(t.base) : "", kind: t.kind, total: t.total,
      adaptNotPreviewed: t.adaptNotPreviewed, copies: copies.get(t.locale) || 0, rows: rows.map(rowView), more: rows.length < t.total };
  });
  const wanted = ctx.memory[PICK];
  const picked = tags.find((t) => t.tag === wanted)?.tag || tags[0]?.tag || null;
  return { status: "ready", tags, picked, log: null, logRef: null, loading: !!ctx.memory.varietyLoading };
}

/** Apply one settings change for a fix, with its outcome in the card's run bar; the checks follow it. */
async function projconfFix(ctx: TabContext, label: string, op: string, value: string): Promise<void> {
  const folder = ctx.project?.folder || dataOf(ctx.check<ProjectCheck>("project"))?.project.folder || "";
  await ctx.run({ label, script: "translate", args: ["projconf", folder, "change", "--op", op, "--value", value, "--json"],
    log: "onFailure", anchor: VARIETY_ANCHOR });
  ctx.requestCheck("projconf", "regional fix");
  ctx.requestCheck("project", "regional fix");
  ctx.requestCheck("flutter", "regional fix");
  ctx.refresh();
}

/** The named texts behind a Translate Again for one language (fix_lists of the preview). */
function redoItems(ctx: TabContext, code: string, lists: string[], tags: string[] = []): { resource: string; key: string; locale: string }[] {
  const preview = dataOf(ctx.check<TranslateFacts>("flutter"))?.varietyPreview;
  const out: { resource: string; key: string; locale: string }[] = [];
  for (const list of lists) {
    for (const item of preview?.fixLists[list] || []) {
      // Base texts carry the bare tag; script-variety texts their own tag.
      if (tags.length ? tags.includes(item.locale) : languageOf(item.locale) === code) {
        out.push(item);
      }
    }
  }
  return out;
}

/** The fix lists one Translate Again of a language acts on: base texts first, then script-variety texts. */
const BASE_REDO_LISTS = ["variety_unknown", "base_old_variety"];

/**
 * What one Translate Again of language `code` takes: at most FIX_LIST_MAX named texts, and how many exist in
 * all. Fix (WS27 follow-up): the run was capped over every language, so a later language could get none; now
 * each language has its own share, and `total` lets the confirm bar say how many stay for the next run.
 */
function redoBatch(ctx: TabContext, code: string, scripts: string[]): { items: { resource: string; key: string; locale: string }[]; total: number } {
  const all = [...redoItems(ctx, code, BASE_REDO_LISTS), ...redoItems(ctx, code, ["rules_changed"], scripts)];
  const totals = dataOf(ctx.check<TranslateFacts>("flutter"))?.varietyPreview?.fixTotals || {};
  // Base lists carry the bare tag and script lists the script tag; the tool counts both by language.
  const counted = [...BASE_REDO_LISTS, ...(scripts.length ? ["rules_changed"] : [])]
    .reduce((sum, list) => sum + (totals[list]?.[code] || 0), 0);
  const items = all.slice(0, FIX_LIST_MAX);
  // An older document without totals: the named texts are all that is known.
  return { items, total: Math.max(counted, all.length) };
}

/**
 * One fix click of the regional notes. `deps.translateLanguage` hands a language to the Translate card
 * (selection and its confirm bar), so this module needs nothing else of translate.ts.
 */
export async function handleVarietyFix(args: unknown, ctx: TabContext,
  deps: { translateLanguage(locale: string): void; staleClick(): void }): Promise<void> {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  const fix = typeof a.fix === "string" ? a.fix : "";
  const code = typeof a.locale === "string" ? a.locale : "";
  const tag = typeof a.tag === "string" ? a.tag : "";
  const view = varietiesView(ctx);
  const lang = view?.languages.find((l) => l.locale === code);
  const tagView = lang?.tags.find((t) => t.tag === tag);
  // Only a fix the screen offered for that language or tag acts; anything else redraws.
  const offered = (lang?.notes || []).concat(tagView?.notes || []).some((x) => x.fixes.some((f) => f.fix === fix && (!f.tag || f.tag === tag)));
  if (!view || !lang || !offered) {
    ctx.refresh();
    return;
  }
  const t = ctx.t;
  switch (fix) {
    case "addLanguage":
      await projconfFix(ctx, t("Adding {language}", { language: lang.name }), "add-locale", lang.locale);
      return;
    case "writtenIn":
      await projconfFix(ctx, t("Saving what the texts were written in"), "set-variety-written-in", `${lang.locale}=${tag}`);
      return;
    case "keepEngine":
      await projconfFix(ctx, t("Keeping the engine translations"), "set-variety-enabled", `${lang.locale}=off`);
      return;
    case "convert":
      await projconfFix(ctx, t("Converting the old name"), "convert-language-name", lang.locale);
      return;
    case "removeName":
      await projconfFix(ctx, t("Removing the old name"), "set-language-name", `${lang.locale}=`);
      return;
    case "translateLanguage":
      deps.translateLanguage(lang.locale);
      return;
    case "review":
      // The outdated texts are in Review's English changed group, where Keep As Is, Edit or clear each clears one.
      ctx.open?.("review", { chip: "english_changed" });
      ctx.refresh();
      return;
    case "remake":
    case "replaceRules":
      // Fix (plan 6b and 9.8): these asked first although they are rules-only runs with a backup. They now run on
      // their one-click token (withTokens) and the card offers Undo; an op is not a click, so it writes nothing.
      deps.staleClick();
      return;
    case "adapt":
      askAdapt(ctx, [lang.locale]);
      return;
    case "translateAgain": {
      // A model run: never in a build without translation runs (the note offers no button there either).
      if (!ctx.translation || approvalState(ctx) !== "ok_or_unknown") {
        ctx.refresh();
        return;
      }
      // A script variety's changed rules, or the base texts of an unknown or old variety.
      const scripts = lang.tags.filter((x) => x.kind === "script").map((x) => x.tag);
      const { items, total } = redoBatch(ctx, code, scripts);
      if (!items.length) {
        // The list is not read yet (the preview part failed): the card's own failure line says why.
        ctx.refresh();
        return;
      }
      // More texts than one run takes: the bar says how many stay; the note keeps their count and this
      // button after the run, so each click clears the next share until none remain.
      const text = total > items.length
        ? t("Translate {count} of {total} texts of {language} again? The other {rest} stay listed for the next Translate Again. The engine runs. A backup is kept.",
          { count: n(items.length), total: n(total), rest: n(total - items.length), language: lang.name })
        // One text gets its own sentence, so the bar never reads "1 texts".
        : items.length === 1 ? t("Translate 1 text of {language} again? The engine runs. A backup is kept.", { language: lang.name })
          : t("Translate {count} texts of {language} again? The engine runs. A backup is kept.", { count: n(items.length), language: lang.name });
      ctx.askConfirm({ text, action: t("Translate Again"), anchor: VARIETY_ANCHOR,
        // Owner ruling: a backup is kept, so the Translate Again click is the go-ahead.
        data: { kind: "variety", what: "translateAgain", scope: [code], count: items.length } satisfies VarietyRunData, direct: true });
      return;
    }
    default:
      ctx.refresh();
  }
}

/** Ask before adapting with the model (Adapt with the Model): the click is the go-ahead for that run only. */
export function askAdapt(ctx: TabContext, locales?: string[]): void {
  const view = varietiesView(ctx);
  const scope = (locales || view?.adapt?.locales || []).filter((l) => view?.adapt?.locales.includes(l));
  if (!view?.adapt || !scope.length || approvalState(ctx) !== "ok_or_unknown" || !ctx.translation) {
    ctx.refresh();
    return;
  }
  const names = scope.map((l) => view.languages.find((x) => x.locale === l)?.name || l).join(", ");
  ctx.askConfirm({ text: ctx.t("Adapt the regional texts of {languages} with the model? The model runs. A backup is kept.", { languages: names }),
    action: ctx.t("Adapt with the Model"), anchor: VARIETY_ANCHOR,
    // Owner ruling: a backup is kept, so the Adapt click is the go-ahead.
    data: { kind: "variety", what: "adapt", scope, count: view.adapt.candidates } satisfies VarietyRunData, direct: true });
}

/** The command line of one variety run (exported for the tests that pin each flag). */
export function varietyRunArgs(project: string, data: VarietyRunData, selectFile?: string): string[] {
  switch (data.what) {
    case "adapt":
      return ["variants", project, "--adapt", ...data.scope.flatMap((l) => ["--language", l])];
    // --json on the rules runs: the tool names the backup run that Undo restores (variants-run.v1 backup_run).
    case "remake":
      return ["variants", project, ...data.scope.flatMap((t) => ["--locale", t]), "--remake-adapted", "--json"];
    case "replaceRules":
      return ["variants", project, ...data.scope.flatMap((t) => ["--locale", t]), "--adopt-unknown", "--json"];
    default:
      // Translate Again: the redo of the named texts. Fix (review): `redo run` requires --engine; Review's
      // own builder names every engine, so any maker of these texts is redone, with each language's model.
      return redoRunArgs(project, selectFile || "", null);
  }
}

/** Start the run behind a clicked variety confirm bar. The approval was checked again by the caller. */
export async function startVarietyRun(ctx: TabContext, data: VarietyRunData): Promise<void> {
  // The steps before translation, then the regional run: once Stop ended the steps, no run starts (steps.ts).
  ctx = stepped(ctx);
  const facts = dataOf(ctx.check<TranslateFacts>("flutter"));
  if (!facts) {
    ctx.refresh();
    return;
  }
  const t = ctx.t;
  // Work item 18b: these runs write regional translation files (a model adapts, rules remake, or texts are translated
  // again), so the project's steps set to run before a translation run go first, as for every other translation run
  // started in this window. A failed one stops here: its own failed bar in this card says why, with Open Log.
  // W6: a model run here (adapt, Translate Again) that would be refused skips those steps, which only prepare texts for
  // a run that cannot start; the run below is still asked for, so its refusal and Show It reach this card's run bar.
  const model = data.what === "adapt" || data.what === "translateAgain";
  const prior: BeforeOutcome = model && ctx.modelBusy?.() ? { ok: true } : await runBeforeSteps(ctx);
  if (!prior.ok) {
    ctx.log?.(`regional run not started: ${prior.line}`);
    ctx.refresh();
    return;
  }
  let temp: string | null = null;
  // The regional versions of some languages, as the card lists them.
  const tagsOf = (codes: readonly string[]) => (varietiesView(ctx)?.languages || []).filter((l) => codes.includes(l.locale))
    .flatMap((l) => l.tags.map((x) => x.tag));
  // The languages whose files this run writes, so their Overview rows say a run is on: remake and replace
  // name the versions themselves; adapt writes the versions of the named languages.
  let written: string[] = data.what === "adapt" ? tagsOf(data.scope) : data.scope;
  if (data.what === "translateAgain") {
    const code = data.scope[0] || "";
    const lang = varietiesView(ctx)?.languages.find((l) => l.locale === code);
    const scripts = (lang?.tags || []).filter((x) => x.kind === "script").map((x) => x.tag);
    // The same share the confirm bar counted (at most FIX_LIST_MAX for this language).
    const { items } = redoBatch(ctx, code, scripts);
    if (!items.length) {
      ctx.refresh();
      return;
    }
    temp = reviewHooks.writeTemp("select.json", selectionJson(items));
    // Redone base texts also remake the language's regional versions.
    written = [...new Set([code, ...tagsOf([code]), ...localesOf(items)])];
  }
  const labels: Record<VarietyRunData["what"], string> = { adapt: t("Adapting regional texts with the model"),
    remake: t("Making outdated texts again by rules"), replaceRules: t("Replacing texts with rule-made texts"),
    translateAgain: t("Translating texts again") };
  // `model` (above): a model run carries the go-ahead of this click only.
  // No version listed for the languages: every language is marked rather than none.
  const writesLocales = written.length ? written : "all" as const;
  // A new rules run replaces the card's Undo: the newest write is the one to take back.
  if (!model) {
    clearUndo(ctx, VARIETY_ANCHOR);
  }
  let outcome: Awaited<ReturnType<TabContext["run"]>> | null = null;
  try {
    // A model run carries the go-ahead of this click only. Translate Again reads a temporary list, so Run
    // Again (which would read a removed file) is not offered for it.
    outcome = await ctx.run(model
      ? { label: labels[data.what], script: "translate", args: varietyRunArgs(facts.project, data, temp || undefined), ownerGo: true,
        repeat: data.what === "adapt" ? "confirm" : "never", writesProject: true, writesLocales, log: "always", anchor: VARIETY_ANCHOR }
      : { label: labels[data.what], script: "translate", args: varietyRunArgs(facts.project, data), writesProject: true, writesLocales, log: "always",
        anchor: VARIETY_ANCHOR });
  } finally {
    if (temp) {
      reviewHooks.removeTemp(temp);
    }
  }
  // The rules run kept a backup of every text it wrote: the card offers Undo of exactly that run (plan 9.8).
  const run = !model && outcome ? backupRunOf(outcome.json) : null;
  if (run) {
    // The Undo writes back the same regional files the run wrote.
    offerRegionalUndo(ctx, facts.project, run, writesLocales);
  }
  ctx.requestCheck("flutter", "regional run ended");
  ctx.refresh();
}

/**
 * Offer Undo of a regional rules run (Create Regional, Remake, Replace With Rules) in the regional card. The
 * restore puts every text back and removes the files the run created, while nothing changed them since.
 */
export function offerRegionalUndo(ctx: TabContext, project: string, run: string, locales: string[] | "all"): void {
  offerUndo(ctx, VARIETY_ANCHOR, { run, project, recheck: ["flutter", "project"],
    // Fix: the Undo declared no language, so the regional files it put back were never marked as written: the
    // automatic commit and the steps after translation did not follow it. It writes back what the run wrote.
    locales,
    text: ctx.t("The regional texts before this run are kept as a backup."),
    done: ctx.t("Undone: the regional texts are back as they were, and files this run created are removed.") });
}

/** Pick the regional version the differences card shows (only one the card offers). */
export function pickVariety(args: unknown, ctx: TabContext): void {
  const tag = (args as { tag?: unknown } | null)?.tag;
  if (typeof tag === "string" && varietiesView(ctx)?.preview?.tags.some((x) => x.tag === tag)) {
    ctx.memory[PICK] = tag;
  }
  ctx.refresh();
}

/**
 * Show more: read the next rows of the picked version with the same read-only command (no model, nothing
 * written), and keep them with the check time they belong to.
 */
export async function moreVarietyRows(args: unknown, ctx: TabContext): Promise<void> {
  const tag = (args as { tag?: unknown } | null)?.tag;
  const facts = dataOf(ctx.check<TranslateFacts>("flutter"));
  const shown = varietiesView(ctx)?.preview?.tags.find((x) => x.tag === tag);
  if (!facts || !shown || !shown.more || typeof tag !== "string" || ctx.memory.varietyLoading) {
    ctx.refresh();
    return;
  }
  const check = ctx.check<TranslateFacts>("flutter");
  const at = check ? (check.ok ? check.at : check.lastGood?.at || null) : null;
  ctx.memory.varietyLoading = true;
  ctx.refresh();
  try {
    const outcome = await ctx.run({ label: ctx.t("Reading more regional differences"), script: "translate", auto: true,
      args: ["variety_preview", facts.project, "--json", "--locale", tag, "--limit", String(VARIETY_PAGE), "--offset", String(shown.rows.length)],
      log: "onFailure", anchor: "differences" });
    const doc = outcome.json as { schema?: unknown; locales?: { locale?: unknown; rows?: unknown[] }[] } | null;
    const part = doc && doc.schema === "variety-preview.v1" ? (doc.locales || []).find((l) => l.locale === tag) : undefined;
    if (part && Array.isArray(part.rows)) {
      // The same reader as the check, so a row from Show more is shaped exactly like the first page.
      const rows = varietyPreviewFacts({ locales: [part] }).tags[0]?.rows || [];
      const held = extraRows(ctx, at);
      ctx.memory[EXTRA] = { at, rows: { ...held, [tag]: [...(held[tag] || []), ...rows] } };
    }
  } finally {
    delete ctx.memory.varietyLoading;
  }
  ctx.refresh();
}
