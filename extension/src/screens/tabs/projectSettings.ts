/*
 * The project choices shown where they are used (settings UI plan section 4.5, step 8; no Project page).
 *
 * Audit > Overview, catalog group `project_overview`:
 *   - D9  Language varieties: per listed language with several varieties, tick boxes for the offered
 *         names (a project can ship both); nothing ticked = the tool's default. The ticked names are
 *         stored as one name joined with " and " (`projconf change --op set-language-name`);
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
 *   - C5  Online services may receive this project's texts: a switch; turning it on asks inline first
 *         with the catalog's confirm sentence and saves only from that click (`settings set project:NAME`);
 *   - C6  Reuse translations from other projects: Exact matches or Off; C7 the per-language choice in a
 *         disclosure (`settings set project:NAME settings.tm.share` / `settings.tm.locales.<tag>`);
 *   - E1  Include this project in background runs: a switch (`projects set-active NAME on|off`).
 *
 * C5-C7 are saved only for an approved project (the tool returns a change set otherwise), so for any
 * other project they are drawn off with the plain reason. D8, D9-D12, E1 and E3 work for every project:
 * the projconf ops change the tool's copy (Save to Project writes it later), the project ops the registry.
 *
 * Every label and (i) text comes from the tool's settings catalog, so screen and tool never disagree.
 * Every click ends with a visible outcome in its row: saving, saved, or the tool's own refusal.
 *
 * No vscode import: tested without VS Code.
 */
import { thrownReason } from "../../causes";
import { CatalogRow, SettingsData } from "../../checks/kinds/settings";
import { CheckResult, ProjectCheck, ProjectConfig, ProjectConfigChange, SettingsProject } from "../../checks/types";
import { RunOutcome } from "../runService";
import { StatusLevel } from "../status";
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

/** Audit > Overview's project choices; a null part is not drawn. */
export interface OverviewSettingsView {
  /** The catalog group's name and (i) text. */
  title: string;
  about: string;
  /** True while the tool keeps the copy until changes are allowed (ruling O-S2): the screen says so. */
  copyHeld: boolean;
  /** `chosen` is the ticked subset of `choices`; the list is only the languages with several varieties. */
  varieties: (RowBase & { items: (NamedLanguage & { chosen: string[]; choices: string[]; custom: string | null })[] }) | null;
  variants: (RowBase & { on: boolean }) | null;
  keepKeys: (RowBase & { items: string[]; maxEntry: number }) | null;
  phrases: (RowBase & { items: string[]; maxEntry: number }) | null;
  runLocales: (RowBase & { items: (NamedLanguage & { on: boolean })[] }) | null;
}

/** The reason id a row is drawn off with: changes to the project are not allowed yet. */
export type OffReason = "not_allowed";

/** Run > Translate's project choices; a null part is not drawn. */
export interface TranslateSettingsView {
  title: string;
  about: string;
  tone: (RowBase & { items: (NamedLanguage & { value: "formal" | "informal" | "" })[] }) | null;
  cloud: (RowBase & { on: boolean; off: OffReason | null }) | null;
  reuse: (RowBase & { value: "exact" | "off"; off: OffReason | null }) | null;
  reuseLocales: (RowBase & { items: (NamedLanguage & { value: "same" | "exact" | "off" })[]; off: OffReason | null }) | null;
  active: (RowBase & { on: boolean }) | null;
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

/** The language's name: the project check's, else the settings view's, else the tag. */
function languageName(ctx: TabContext, locale: string, config: ProjectConfig | null): string {
  const check = dataOf(ctx.check<ProjectCheck>("project"));
  return check?.languages.find((l) => l.locale === locale)?.name || config?.names?.[locale] || locale;
}

/** The project's listed languages with names, A to Z by name (the rows' order). */
function listedLanguages(ctx: TabContext, config: ProjectConfig): NamedLanguage[] {
  return config.config.locales.map((locale) => ({ locale, name: languageName(ctx, locale, config) }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

/** A string list, whatever the document held. */
const strings = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);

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
  const view: OverviewSettingsView = {
    title: group.label,
    about: group.about,
    // The tool's own flag first; the projconf view's "held in the tool's folder" when the flag is absent.
    copyHeld: entry?.copy_editable ?? (config.saved.in_hub && !config.approved),
    varieties: d9 && c.varieties && ambiguous.length ? { ...base(ctx, d9), items: ambiguous.map((l) => ({ ...l,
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
  const e1 = rowOf(data, "E1");
  // The tool saves C5-C7 only for an approved project; any other gets them off with the reason.
  const off: OffReason | null = entry && !entry.editable ? "not_allowed" : null;
  const share = entry?.settings.tm?.share === "off" ? "off" : "exact";
  const perLanguage = entry?.settings.tm?.locales || {};
  const tone = (locale: string): "formal" | "informal" | "" => {
    const v = config?.config.register?.[locale];
    return v === "formal" || v === "informal" ? v : "";
  };
  const reuseOf = (locale: string): "same" | "exact" | "off" => {
    const v = perLanguage[locale];
    return v === "exact" || v === "off" ? v : "same";
  };
  const view: TranslateSettingsView = {
    title: group.label,
    about: group.about,
    tone: d8 && listed.length ? { ...base(ctx, d8), items: listed.map((l) => ({ ...l, value: tone(l.locale) })) } : null,
    cloud: c5 && entry ? { ...base(ctx, c5), on: shownSwitch(ctx, c5.id, entry.settings.allow_cloud_engines === true), off } : null,
    reuse: c6 && entry ? { ...base(ctx, c6), value: share, off } : null,
    reuseLocales: c7 && entry && listed.length ? { ...base(ctx, c7), items: listed.map((l) => ({ ...l, value: reuseOf(l.locale) })), off } : null,
    active: e1 && entry ? { ...base(ctx, e1), on: shownSwitch(ctx, e1.id, entry.active !== false) } : null,
    confirmId: (ctx.memory["projectSettings.confirmId"] as string | undefined) || null,
  };
  return view;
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
async function projconfAddMany(ctx: TabContext, id: string, kind: "keep" | "phrase", text: string): Promise<void> {
  const folder = ctx.project?.folder || dataOf(ctx.check<ProjectCheck>("project"))?.project.folder || "";
  await saveRow(ctx, id, { label: ctx.t("Changing the project's settings"), script: "translate",
    args: ["projconf", folder, "change", "--op", "english-variants", "--value", `add-${kind}-many:-`, "--json"],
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
 * One click of Overview's project choices (op "projectSetting" with the row id). Every value is checked
 * against what the screen was offered: a name not offered, a language not listed or a word not in the
 * list changes nothing (the redraw puts the control back).
 */
export async function handleOverviewSetting(args: unknown, ctx: TabContext): Promise<void> {
  const view = overviewSettingsView(ctx);
  const id = str(args, "id");
  const locale = str(args, "locale");
  if (view?.varieties && id === "D9") {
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
 * One click of Translate's project choices (op "projectSetting" with the row id). C5-C7 are refused here
 * too while changes to the project are not allowed (the screen drew them off), with the reason in the
 * row, so a stale click still ends visibly.
 */
export async function handleTranslateSetting(args: unknown, ctx: TabContext): Promise<void> {
  const view = translateSettingsView(ctx);
  const data = settingsOf(ctx);
  const id = str(args, "id");
  const locale = str(args, "locale");
  const name = registryName(ctx);
  const notAllowed = (rowId: string): boolean => {
    const row = rowId === "C5" ? view?.cloud : rowId === "C6" ? view?.reuse : view?.reuseLocales;
    if (row?.off) {
      setOutcome(ctx, rowId, { phase: "refused", level: "attention", logRef: null, line: notAllowedLine(ctx) });
      ctx.refresh();
      return true;
    }
    return false;
  };
  if (view?.tone && id === "D8") {
    const item = view.tone.items.find((i) => i.locale === locale);
    const value = str(args, "value");
    // "" is Not set; the tool takes only the two tones.
    if (item && (value === "" || value === "formal" || value === "informal") && value !== item.value) {
      await projconfChange(ctx, "D8", "set-register", `${item.locale}=${value}`);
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
      // Widening (on) asks inline first with the catalog's sentence; only its click saves.
      if (on && row.confirm) {
        ctx.memory["projectSettings.confirmId"] = ctx.askConfirm({ text: row.confirm, action: ctx.t("Turn On"),
          data: { kind: "projectSetting", id: "C5", value: true } satisfies ProjectSettingPending });
        ctx.refresh();
        return;
      }
      await projectSettingSet(ctx, "C5", name, row.set_path, on, on);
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
