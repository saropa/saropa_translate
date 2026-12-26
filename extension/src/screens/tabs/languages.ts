/*
 * Setup > Languages (UI plan 4.3a, work item 6a): the one page for the project's own setup. It holds the
 * project's language list, whether the tool may change the project's files, where the translation files
 * are, the regional English choices and how the project is translated. Each part used to sit on Overview,
 * Translate or Settings; the page gathers them so a new user sets the project up in one place, in the
 * setup flow, before the first run.
 *
 * Nothing here is a second copy of an action. The page composes what the other tabs already do:
 *   - the language list, the file choice, Save to Project and the approval switch are Overview's actions
 *     (createOverview's handle and confirm), run with this tab's own context, so their memory, result
 *     lines and one-click tokens are this tab's;
 *   - the regional choices are Overview's project choices (handleOverviewSetting);
 *   - "How this project is translated" is Translate's project choices (handleTranslateSetting);
 *   - the Flutter text list's place is the shared store of manifestPlace.ts, which Translate's Update
 *     Flutter Text List reads;
 *   - the Git card's two choices are the ones the automatic commit after review reads (finish.ts
 *     saveGitSetting, git/autoCommit.ts); Finish shows them read-only with the way back here;
 *   - the project's own steps after a run are not here any more: they are Setup > After Translating (tabs/after.ts),
 *     where nobody has to look for them in the last closed card of a long page. This page keeps one line with their
 *     count and the way there (`afterSteps`, op "openAfter").
 * Item 8 removes these parts from Translate and item 10 from Overview; until then both places work.
 *
 * No vscode import.
 */
import { reportError } from "../../errorReport";
import { LanguageListsCheck, ProjectCheck, ProjectConfig, ProjectConfigChange } from "../../checks/types";
import { TAB_IDS } from "../protocol";
import { StatusLevel } from "../status";
import { ControlSpec, TabContext, TabController } from "../tab";
import { stepped } from "../steps";
import { OverviewState, controller as overview, overviewState, topChoiceOf, translatedShare } from "./overview";
import { TopLanguagesChoice } from "./topLanguages";
import { ManifestPlace, foundManifestPlace, manifestPlace, pickManifestPlace, resetManifestPlace } from "./manifestPlace";
import { ProjectSettingPending, TranslateSettingsView, confirmTranslateSetting, forgetSettingConfirm, handleTranslateSetting,
  translateSettingsView } from "./projectSettings";
import { FinishView, gitSettingsOf, saveGitSetting } from "./finish";
import { AfterRunData } from "../../checks/kinds/afterRun";
import { LEGACY_APPROVAL_KEY, LegacyConfirm, LegacyView, applyLegacy, approveForLegacy, askLegacyApply, askLegacyCorrections,
  forgetLegacyQuestion, importLegacyCorrections, isLegacyConfirm, legacyApprovalByOp, legacyView, pickLegacySource, previewLegacy,
  relist } from "./legacyImport";
import { isUndoData, undoKey } from "../undo";
import { LocaleModelsView, applyLocaleChoice, localeModelsView } from "./engines";
import { FORMAT_CARD, FormatFilesView, formatFiles, formatFilesView } from "./formatFiles";
import { BrandWordsView, addWord, brandWordsView, closeLine, decideSuggestion, recheck, removeWord, switchWord, undoChange } from "./brandWords";
import { pinLog } from "../../pathLinks";

/** The tab id, used for its own anchors and by tests. */
export const LANGUAGES_TAB = "languages";

/**
 * The catalog row of "Include this project in background runs" (E1, the registry's "active"). Owner ruling:
 * which projects take part is set only on the tool-wide Projects page, so this page shows it read-only and
 * never sends a change for it. E3 (which languages a background run translates) is this project's own
 * setup and stays editable here.
 */
const BACKGROUND_ROWS: readonly string[] = ["E1"];

/** The catalog row of "Languages in background runs" (E3): an Overview choice drawn in "How this project is translated". */
const RUN_LOCALES_ROW = "E3";

/**
 * The tool-wide Projects page (Setup, after Settings) where background runs are set. Its link is drawn
 * only once that tab exists in this build; before, the line says where to set them instead of a dead link.
 */
const PROJECTS_TAB = "projects";
const PROJECTS_PAGE = (TAB_IDS as readonly string[]).includes(PROJECTS_TAB);

/** One row of the language list, as the screen draws it. */
export interface LanguageListRow {
  locale: string;
  name: string;
  /** The translated share, 0 to 100, rounded down so 99.6 never reads as done; null with nothing to count. */
  complete: number | null;
  /** "both": listed and on disk; "disk_only": a file the project's list leaves out; "list_only": listed, no file yet. */
  listed: "both" | "disk_only" | "list_only";
  /**
   * Whether the language's plural and ordinal forms are checked (project-config.v1 `plural_checks`); null when
   * the tool did not say (an older tool), so the row claims nothing either way.
   */
  checks: { plural: boolean; ordinal: boolean } | null;
  /** True while an action on this row runs (a removal). */
  busy: boolean;
  /** The outcome of the row's last action, shown on the row. */
  result: OverviewState["result"];
}

/** The text list's place: chosen by hand, or what the tool found (shown with "(found automatically)"). */
export interface PlaceView {
  chosen: ManifestPlace;
  found: ManifestPlace;
  /** True when this window can open VS Code's picker (the Change… buttons). */
  canPick: boolean;
  /** True for a Flutter project: only it has a text list, so the rows are drawn only then. */
  flutter: boolean;
}

/** The whole state of the tab. */
export interface LanguagesState {
  /** Overview's view: first_check, unavailable, no_files, only_english, failed or result. */
  view: OverviewState["view"];
  /** W11: the downloaded models one language may use, and the Undo line of the newest change; null until the engine check was read. */
  localeModels: LocaleModelsView | null;
  /** The Add Top 10 / Top 20 buttons: what each would add and what it finds already included; null until the settings were read. */
  topLanguages: TopLanguagesChoice[] | null;
  checkedAt: string | null;
  prereq: OverviewState["prereq"];
  error: OverviewState["error"];
  project: OverviewState["project"];
  /** Texts still to translate over every language (the headline's Translate {n} Texts). */
  missing: number;
  languages: LanguageListRow[];
  /** The add pick list, the file candidates, the left-out files and the Save to Project bar. */
  config: OverviewState["config"];
  /** Which part the open question belongs to ("lang:de", "save"). */
  confirmFor: string | null;
  /** The part another screen asked to see, numbered per request; null when none did. */
  focus: { section: "languages" | "git"; n: number } | null;
  /** The last result that belongs to no row, and where it is drawn ("list" or "files"). */
  result: OverviewState["result"];
  resultAt: "list" | "files";
  saveResult: OverviewState["saveResult"];
  approval: OverviewState["approval"];
  approvalResult: OverviewState["approvalResult"];
  approvalSwitch: OverviewState["approvalSwitch"];
  busy: boolean;
  /** Overview's project choices (the regional ones, and E3 shown under "How this project is translated"). */
  projectSettings: OverviewState["projectSettings"];
  /** Translate's project choices (tone, online services, reuse, background runs). */
  runSettings: TranslateSettingsView | null;
  place: PlaceView;
  /**
   * Whether this project is in background runs, read-only (owner ruling: set on the tool-wide Projects
   * page). null while the tool has not said.
   */
  background: { included: boolean; projectsPage: boolean } | null;
  /** The result of a text list place change (Change…, Find Them Automatically). */
  placeNote: string;
  /**
   * The Git card (UI plan 4.3a section 7, 9.1): commit the translation files after review, and push after
   * committing, both Off by default; `saveFailed` when the last switch click could not be saved in this window.
   */
  git: FinishView["settings"] & { saveFailed: boolean };
  /**
   * UI plan 9.5: the list is the default languages for new projects, not yet the project's own; the list card
   * says "From your default languages" with Keep (use-default-languages).
   */
  fromDefaults: boolean;
  /** The outcome of the last Keep click, drawn by that line. */
  /** The Keep result; a failure carries its log (the run bar steps aside once the run ends, resultInTab). */
  defaultsNote: { level: "ok" | "problem"; line: string; logRef?: string | null } | null;
  /**
   * The project's steps after a run, as one line that points to Setup > After Translating: how many there are and how many
   * run by themselves. Null while the list has not been read (the line is then not drawn: nothing is known to say).
   */
  afterSteps: { total: number; auto: number } | null;
  /**
   * W9: Overview's settings notes (with Add to Settings, Add All and Fix Literal Text), the tool's own folder line and
   * those cards' results, drawn on this page beside the list and the files they are about.
   */
  notes: OverviewState["notes"];
  /**
   * How many settings notes are not drawn here because they are about the project's own scripts and files (not its
   * languages): they are listed on Audit > Issues, and this page says how many and where (null: none to say).
   */
  notesElsewhere: number | null;
  hubRepo: OverviewState["hubRepo"];
  notesResult: OverviewState["notesResult"];
  manifestText: OverviewState["manifestText"];
  /**
   * saropa.com's page texts (one translation set over every page of the site): the folder of its English page
   * files, the pages read and the distinct texts over them. Null for every other project.
   */
  pageTexts: PageTextsView | null;
  /** Names kept in English (the project's do-not-translate list); null until the settings are read. */
  dnt: DntView | null;
  /** Bring In Old Project Data (legacy-import.v1): a closed fold; its rows, previews, questions and Undo lines. */
  legacy: LegacyView;
  /**
   * The project's own language lists (project check `language_lists`): what the tool does with them, the competing files a
   * person may pick between, and the last pick's outcome. Null until the settings check has been read (nothing to say).
   */
  lists: LanguageListsView | null;
  /**
   * Brand words: the words kept as written in every language, the built-in ones this project may switch off, and the
   * suggested words to accept or refuse (brandWords.ts); null with no open project.
   */
  brands: BrandWordsView | null;
  /** Format Files in the translation files part: the button, the last pass's result and its Undo line; null with no open project. */
  formatFiles: FormatFilesView | null;
}

/** The language lists card: the check's sentence, its competing files, and the last pick's line. */
export interface LanguageListsView extends LanguageListsCheck {
  choices: { kind: "python" | "dart"; files: string[]; best: string }[];
  /** The last pick: stored (ok) or refused or failed (problem, with the log). Shown in the card where the pick was made. */
  note: { level: "ok" | "problem"; line: string; logRef?: string | null } | null;
  /** True while the pick is being stored, so a second click cannot race it. */
  busy: boolean;
}

/** saropa.com's page texts, as the Translation files part names them. */
export interface PageTextsView {
  folder: string;
  pages: number;
  texts: number;
}

/**
 * Names kept in English (owner decision 3, saropa.com support): the project's do-not-translate list, edited here.
 * Each change writes the tool's copy of the settings; the Save to Project bar then offers the write.
 */
export interface DntView {
  terms: string[];
  /** The last add or remove: a refusal, or a removal with Undo (re-adds the name). */
  note: { level: "ok" | "problem"; line: string; undo: string | null; logRef?: string | null } | null;
  busy: boolean;
}

/** The steps after translation as a count, from the check's last good result; null when it was never read. */
function afterSteps(ctx: TabContext): LanguagesState["afterSteps"] {
  const result = ctx.check<AfterRunData>("after_run");
  const data = result?.ok ? result.data : result?.lastGood?.data;
  if (!data) {
    return null;
  }
  return { total: data.list.steps.length, auto: data.list.steps.filter((x) => x.auto).length };
}

/** Every control this tab offers, by inventory id (owner rule R34). */
export const CONTROLS: ControlSpec[] = [
  { fn: "projconf.change", label: "Add a Language", gate: "write" },
  { fn: "projconf.save", label: "Save to Project", gate: "write" },
  // The language lists card: a pick between competing files runs projconf.change with the op set-locale-lists.
  { fn: "projconf.change", label: "Use This File", gate: "write" },
  // UI plan 9.5: "Keep" (the default languages as the project's own list) runs projconf.change with the op
  // use-default-languages, so it is covered by the projconf.change row above.
  { fn: "projects.approve", label: "Changes to this project's files: Allowed", gate: "write" },
  { fn: "projects.revoke", label: "Changes to this project's files: Not allowed", gate: "write" },
  // The project choices: regional English (the project's settings), tone, online services and reuse (the
  // tool's per-project settings), background runs and their languages (the registry).
  // E1 (in background runs or not) is shown read-only: it is set on the tool-wide Projects page (owner ruling).
  { fn: "settings.set", label: "How this project is translated", gate: "write" },
  { fn: "projects.set_locales", label: "Languages in Background Runs", gate: "write" },
  // W11: the model one language uses (moved from the Models row menu): one row per language, one click each way, with Undo.
  { fn: "models.choose", label: "Use for One Language", gate: "write" },
  { fn: "models.clear_locale", label: "Use the Default for a Language", gate: "write" },
  { fn: "models.locale_undo", label: "Undo", gate: "write" },
  // W9: Overview's parts drawn on this page: the list itself, the settings notes and their literal-text fix.
  { fn: "projconf.show", label: "Project languages", gate: "auto" },
  // Owner decision 3 (saropa.com support): the names kept in English are edited here, by projconf.change with the
  // ops add-dnt and remove-dnt, so they are covered by the projconf.change row above.
  { fn: "doctor", label: "Project settings notes", gate: "auto" },
  { fn: "projconf.manifest_text", label: "Fix Literal Text", gate: "write" },
  // Bring In Old Project Data: Choose Old Project Folder reads the old project's files (list), Preview shows what each
  // kind would bring (writes nothing), Bring In Data writes after an inline question and offers Undo per backup run.
  { fn: "legacy_import.list", label: "Choose Old Project Folder", gate: "read" },
  { fn: "legacy_import.preview", label: "Preview", gate: "read" },
  { fn: "legacy_import.apply", label: "Bring In Data", gate: "write" },
  // Brand words: the list and the suggestions read themselves when the page opens; each button below writes only the
  // tool's own decision file and offers Undo in its row (brandWords.ts). Add Word and Accept are both `brands accept`.
  // Gate convention: "write" here means the control writes the tool's own data (like settings.set and gates.accept); it
  // does NOT mean the project's Allow Changes approval, which only runs that set writesProject check. The brand ops
  // therefore send no writesProject and ask no approval; inventory.test.ts pins both halves so they cannot drift.
  { fn: "brands.list", label: "Brand words", gate: "auto" },
  { fn: "brands.suggest", label: "Suggested words", gate: "auto" },
  { fn: "brands.accept", label: "Accept", gate: "write" },
  { fn: "brands.accept", label: "Add Word", gate: "write" },
  { fn: "brands.reject", label: "Not a Brand", gate: "write" },
  { fn: "brands.switch_off", label: "Switch Off", gate: "write" },
  { fn: "brands.switch_on", label: "Switch On", gate: "write" },
  { fn: "brands.forget", label: "Undo", gate: "write" },
  // Format Files (translation files part): the check and format pass by hand, with a backup and Undo in the same part.
  { fn: "format_json", label: "Format Files", gate: "write" },
];

/** Where the last no-row result is drawn: by the language list, or in the translation files part. */
function resultAt(ctx: TabContext): "list" | "files" {
  return ctx.memory.resultAt === "files" ? "files" : "list";
}

/** The project settings check's data, or null (the last good one beside a failure counts). */
function configOf(ctx: TabContext): ProjectConfig | null {
  const result = ctx.check<ProjectConfig>("projconf");
  return result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null;
}

/**
 * Keep the default languages as the project's own list (UI plan 9.5): `projconf change --op use-default-languages`.
 * Like every language change it writes only the tool's copy; the Save to Project bar then offers the write. The
 * result line says what happened, so the click is never silent.
 */
async function keepDefaults(ctx: TabContext): Promise<void> {
  const folder = ctx.project?.folder;
  ctx.memory.defaultsNote = null;
  // The line is drawn only while the list comes from the defaults; a stale click (already kept) changes nothing.
  if (!folder || configOf(ctx)?.config?.locales_from_defaults !== true) {
    ctx.requestCheck("projconf", "default languages");
    ctx.refresh();
    return;
  }
  const out = await ctx.run({ label: ctx.t("Keeping the default languages"), script: "translate",
    // The line under Keep says the result (with the cause button and the log), so the run bar steps aside after
    // the run instead of repeating the same sentence (bugs: run failure causes, remaining gaps).
    args: ["projconf", folder, "change", "--op", "use-default-languages", "--value", "keep", "--json"], log: "onFailure", resultInTab: true });
  const refused = (out.json as ProjectConfigChange | null)?.refused;
  if (out.reason === "cancel") {
    // Stopped by the person: no line, the click undid nothing and the list is read again.
    ctx.memory.defaultsNote = null;
  } else if (refused && refused.length) {
    ctx.memory.defaultsNote = { level: "problem", line: refused[0].reason };
  } else if (!out.ok) {
    ctx.memory.defaultsNote = { level: "problem", line: pinLog(out.summary || ctx.t("The languages could not be kept. Open [the log](log:last), then try again."), out.log ? ctx.ref(out.log) : null),
      logRef: out.log ? ctx.ref(out.log) : null };
  } else {
    ctx.memory.defaultsNote = { level: "ok", line: ctx.t("Kept as this project's languages. Save to the project to keep it.") };
  }
  // The list (no longer from the defaults) and the save bar follow the change.
  ctx.requestCheck("projconf", "default languages kept");
  ctx.refresh();
}

/**
 * The language lists card's view from the project check's `language_lists`. Null when the check did not say (the settings
 * check is off, the check failed before it, or an older tool): the card then claims nothing. The last good result counts
 * beside a failed one, like every other part of this page.
 */
export function listsOf(ctx: TabContext): LanguageListsView | null {
  const result = ctx.check<ProjectCheck>("project");
  const lists = (result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null)?.language_lists;
  if (!lists || typeof lists.text !== "string") {
    return null;
  }
  return { ...lists, files: lists.files ?? [], choices: Array.isArray(lists.choices) ? lists.choices : [],
    note: (ctx.memory.listsNote as LanguageListsView["note"] | undefined) || null, busy: ctx.memory.listsBusy === true };
}

/**
 * Store the person's pick between competing language-list files (`projconf change --op set-locale-lists`). Like every
 * settings change it writes only the tool's copy (backed up, one Undo); the Save to Project bar then offers the write. From
 * then on the stored lists override detection, so the tool adds new languages to them by itself. The result line says what
 * happened (a refusal names the file to edit), so the click is never silent; the check is read again so the card follows.
 */
async function chooseLists(ctx: TabContext, files: unknown): Promise<void> {
  const folder = ctx.project?.folder;
  const picked = Array.isArray(files) ? files.filter((f): f is string => typeof f === "string" && f.trim() !== "") : [];
  ctx.memory.listsNote = null;
  // No open project or no file chosen changes nothing; the line says why, so the click is never silent.
  if (!folder || !picked.length) {
    ctx.memory.listsNote = { level: "problem", line: ctx.t("Choose a file first, then press Use This File.") };
    ctx.refresh();
    return;
  }
  ctx.memory.listsBusy = true;
  ctx.refresh();
  const out = await ctx.run({ label: ctx.t("Choosing the language list file"), script: "translate",
    // The card's own line says the result (with the log on a failure), so the run bar steps aside after the run.
    args: ["projconf", folder, "change", "--op", "set-locale-lists", "--value", picked.join("\n"), "--json"], log: "onFailure", resultInTab: true });
  ctx.memory.listsBusy = false;
  const refused = (out.json as ProjectConfigChange | null)?.refused;
  if (out.reason === "cancel") {
    // Stopped by the person: no line, the card is read again.
    ctx.memory.listsNote = null;
  } else if (refused && refused.length) {
    // The tool's sentence names the file to edit when the pick did not settle the lists.
    ctx.memory.listsNote = { level: "problem", line: refused[0].reason };
  } else if (!out.ok) {
    ctx.memory.listsNote = { level: "problem", line: pinLog(out.summary || ctx.t("The choice could not be stored. Open [the log](log:last), then try again."), out.log ? ctx.ref(out.log) : null),
      logRef: out.log ? ctx.ref(out.log) : null };
  } else {
    ctx.memory.listsNote = { level: "ok", line: ctx.t("Stored. New languages are now added to these lists automatically. Save to the project to keep it.") };
  }
  // The settings (the save bar) and the check (this card's sentence) follow the change.
  ctx.requestCheck("projconf", "language lists chosen");
  ctx.requestCheck("project", "language lists chosen");
  ctx.refresh();
}

/**
 * saropa.com's page texts from the projconf answer: the first detected set that names its English by a glob of page
 * files. Null for any other project, and from a tool older than the counts.
 */
export function pageTextsOf(config: ProjectConfig | null): PageTextsView | null {
  const set = config?.detected?.resources?.find((r) => typeof r.catalogs === "string" && typeof r.pages === "number");
  // Only a set the tool counted is drawn: a line without its numbers would say nothing.
  if (!set || typeof set.catalogs !== "string" || typeof set.pages !== "number" || typeof set.texts !== "number") {
    return null;
  }
  // The folder of the page files, without the glob's file part ("…/catalogs/*.en.json" -> "…/catalogs").
  const cut = set.catalogs.lastIndexOf("/");
  return { folder: cut > 0 ? set.catalogs.slice(0, cut) : set.catalogs, pages: set.pages, texts: set.texts };
}

/** The names-kept-in-English card's view: the list from the settings in force, and the last change's line. */
function dntOf(ctx: TabContext, config: ProjectConfig | null): DntView | null {
  // Before the settings are read (or when they cannot be) there is no list to edit.
  if (!config || config.error) {
    return null;
  }
  return { terms: [...(config.config?.dnt_terms ?? [])],
    note: (ctx.memory.dntNote as DntView["note"] | undefined) || null, busy: ctx.memory.dntBusy === true };
}

/**
 * Add or remove one name kept in English (`projconf change --op add-dnt | remove-dnt`). Like a language change it
 * writes only the tool's copy of the settings; the Save to Project bar then offers the write. An add shows in the list
 * itself, so only a refusal gets a line (style guide 7.12); a removal says so with Undo, which adds the name back.
 */
async function changeDnt(ctx: TabContext, op: "add-dnt" | "remove-dnt", term: unknown): Promise<void> {
  const folder = ctx.project?.folder;
  const value = typeof term === "string" ? term.trim() : "";
  ctx.memory.dntNote = null;
  // An empty name, or a click with no open project, changes nothing; the line says why, so the click is never silent.
  if (!folder || !value) {
    ctx.memory.dntNote = { level: "problem", line: ctx.t("Type a name first, then press Add Name."), undo: null };
    ctx.refresh();
    return;
  }
  ctx.memory.dntBusy = true;
  ctx.refresh();
  const label = op === "add-dnt" ? ctx.t("Keeping {name} in English", { name: value })
    : ctx.t("Translating {name} again", { name: value });
  const out = await ctx.run({ label, script: "translate",
    args: ["projconf", folder, "change", "--op", op, "--value", value, "--json"], log: "onFailure", resultInTab: true });
  ctx.memory.dntBusy = false;
  const refused = (out.json as ProjectConfigChange | null)?.refused;
  if (out.reason === "cancel") {
    // Stopped by the person: no line, the list is read again and shows what is kept.
    ctx.memory.dntNote = null;
  } else if (refused && refused.length) {
    ctx.memory.dntNote = { level: "problem", line: refused[0].reason, undo: null };
  } else if (!out.ok) {
    // The run bar stepped aside (resultInTab), so the line carries the log it named.
    ctx.memory.dntNote = { level: "problem", line: pinLog(out.summary || ctx.t("The name could not be changed. Open [the log](log:last), then try again."), out.log ? ctx.ref(out.log) : null), undo: null,
      logRef: out.log ? ctx.ref(out.log) : null };
  } else if (op === "remove-dnt") {
    // A removal leaves no row to show it, so the line says it and offers the way back.
    ctx.memory.dntNote = { level: "ok", line: ctx.t("{name} is translated again. Save to the project to keep it.", { name: value }), undo: value };
  }
  // The list and the save bar follow the change.
  ctx.requestCheck("projconf", "names kept in English");
  ctx.refresh();
}

/**
 * One language's plural and ordinal checks from the projconf answer. A tag the answer leaves out, or an answer
 * from a tool older than the field, gives null: the row then shows no claim rather than a guessed one.
 */
export function checksOf(config: ProjectConfig | null, locale: string): LanguageListRow["checks"] {
  const c = config?.plural_checks?.[locale];
  // Only a well-formed entry counts; anything else is treated as "not said".
  return c && typeof c.plural === "boolean" && typeof c.ordinal === "boolean" ? { plural: c.plural, ordinal: c.ordinal } : null;
}

/** The whole view model. Overview's state is built with this tab's context, so its results are this tab's. */
export function languagesState(ctx: TabContext): LanguagesState {
  const o = overviewState(ctx);
  const config = configOf(ctx);
  // Overview's rows carry the counts; the page needs only the name, the share, the list state and the checks.
  const languages: LanguageListRow[] = o.languages.map((r) => ({ locale: r.locale, name: r.name,
    complete: r.total > 0 ? Math.floor(translatedShare(r)) : null, listed: r.listed,
    checks: checksOf(config, r.locale), busy: r.busy, result: r.result }));
  // A project kind of "flutter" has the text list; an older check without the kind falls back to an ARB file found.
  const found = foundManifestPlace(config);
  // A place chosen by hand also counts (as in the tool's has_text_list), so the choice stays visible and can be
  // reset. A pubspec alone never does: the check's kind already requires Flutter text.
  const chosen = manifestPlace(ctx);
  const flutter = o.project?.kind === "flutter" || !!found.template || !!chosen.folder || !!chosen.template;
  const run = translateSettingsView(ctx);
  // Read off E1 before it is taken out of the editable choices below.
  const background = run?.active ? { included: run.active.on, projectsPage: PROJECTS_PAGE } : null;
  return {
    view: o.view, checkedAt: o.checkedAt, prereq: o.prereq, error: o.error, project: o.project,
    missing: o.languages.reduce((n, r) => n + r.missing, 0),
    languages: [...languages].sort((a, b) => a.name.localeCompare(b.name)),
    config: o.config, focus: (ctx.memory.focus as LanguagesState["focus"] | undefined) || null, confirmFor: o.confirmFor, result: o.result, resultAt: resultAt(ctx), saveResult: o.saveResult,
    approval: o.approval, approvalResult: o.approvalResult, approvalSwitch: o.approvalSwitch, busy: o.busy,
    // The editable choices without E1, so no control for the Projects page's option is drawn here.
    projectSettings: o.projectSettings, runSettings: run ? { ...run, active: null } : null,
    background,
    place: { chosen, found, canPick: !!ctx.pickFile, flutter },
    placeNote: (ctx.memory.placeNote as string | undefined) || "",
    git: { ...gitSettingsOf(ctx), saveFailed: ctx.memory.gitSaveFailed === true },
    fromDefaults: config?.config?.locales_from_defaults === true,
    defaultsNote: (ctx.memory.defaultsNote as LanguagesState["defaultsNote"] | undefined) || null,
    // Only a count: the steps themselves are drawn by Setup > After Translating.
    afterSteps: afterSteps(ctx),
    // W9: Overview's notes, built with this tab's context, so their results are this tab's.
    // Fix (owner report): the notes about the project's own scripts (a dry run that writes, a failed run reported as
    // success, ...) were drawn here and turned the "Files, changes, commits" section red, although nothing on this page can
    // clear them. Only the notes whose one-click fix is in these cards stay; the rest are listed on Audit > Issues.
    notes: o.notes ? o.notes.filter((n) => NOTES_HERE.includes(n.ruleId)) : o.notes,
    notesElsewhere: o.notes ? o.notes.filter((n) => !NOTES_HERE.includes(n.ruleId)).length || null : null,
    hubRepo: o.hubRepo, notesResult: o.notesResult, manifestText: o.manifestText,
    // saropa.com support: the page texts line in the files part and the names kept in English.
    pageTexts: pageTextsOf(config), dnt: dntOf(ctx, config),
    legacy: legacyView(ctx),
    brands: brandWordsView(ctx),
    formatFiles: formatFilesView(ctx),
    // The project's own language lists (what the tool does with them, and the pick between competing files).
    lists: listsOf(ctx),
    // W11: the model each language may use, from the engine check; null until it has been read.
    localeModels: localeModelsView(ctx),
    // Both lists read from the tool's settings view, in size order; null while the settings are unread.
    // Each list is worked out once per build (it re-reads the project config), not twice.
    topLanguages: ((tops) => tops.every((c) => c !== null) ? tops as TopLanguagesChoice[] : null)([topChoiceOf(ctx, 10), topChoiceOf(ctx, 20)]),
  };
}

/**
 * The settings-note kinds drawn on this page, because their card holds its own button: a manifest file left out of the
 * settings (Add to Settings, Add All) and literal text in package.json (Fix Literal Text). Every other kind is about the
 * project's scripts, workflows or files and is listed on Audit > Issues.
 */
const NOTES_HERE = ["settings.manifest_not_listed", "manifest.literal_string"];

/**
 * The sidebar level: attention while the project has no language to translate into (the page's Add a
 * Language clears it). Nothing else on the page is a warning the sidebar must carry.
 */
function level(ctx: TabContext): StatusLevel | null {
  const o = overviewState(ctx);
  return o.view === "only_english" ? "attention" : null;
}

/** One answer of the Bring In Old Project Data fold (a confirmed question, or the redeemed Allow Changes click). */
async function confirmLegacy(ctx: TabContext, data: LegacyConfirm): Promise<void> {
  // A confirmed answer can start more than one run; stepped() lets the run bar show each step.
  ctx = stepped(ctx);
  if (data.kind === "legacy_approve") {
    // Only a redeemed click changes the approval.
    if (ctx.clicked) {
      await approveForLegacy(ctx, data.name, data.allow);
    } else {
      ctx.refresh();
    }
    return;
  }
  // A question's confirm button is the owner's click; anything else only redraws.
  if (!ctx.clicked) {
    forgetLegacyQuestion(ctx);
    ctx.refresh();
    return;
  }
  if (data.kind === "legacy_apply") {
    await applyLegacy(ctx, data.kinds);
  } else {
    await importLegacyCorrections(ctx);
  }
}

export const controller: TabController = {
  id: "languages",
  section: "setup",
  // The project check for the rows and their share; projconf for the list, the files and the save bar;
  // settings for the catalog text and the project choices; prereq first, as on every tab.
  // brands: the Brand words fold reads the list and the suggested words by itself when the page opens.
  // engines: the downloaded models the per-language model choice offers (W11).
  checks: ["prereq", "project", "projconf", "settings", "brands", "engines"],
  // The count of steps after translation (its own tab reads them): drawn when known, never run for this page.
  // review: the project's write approval, which the old project's import may need Allow Changes for.
  watches: ["after_run", "review"],
  controls: CONTROLS,
  state: (ctx) => languagesState(ctx),
  // The sidebar shows numbers only for Translate, Review, Problems and Issues (UI plan 4.1).
  count: () => null,
  level,
  /**
   * The part that owns each control, so its run bar, failure and question open beside the clicked button.
   * Overview's own targets ("lang:de", "save", "approval") are kept; the list and the files have their own.
   */
  anchor(op, args) {
    const a = (args || {}) as { locale?: unknown; id?: unknown };
    switch (op) {
      case "removeLanguage":
      case "addToList":
        return typeof a.locale === "string" ? "lang:" + a.locale : null;
      case "addLanguage":
      case "addTopLanguages":
        return "list";
      case "keepDefaults":
        // Keep This List sits in the Selected Languages section, apart from the Add buttons' section.
        return "selected";
      case "addResource":
        // W9: the notes card's own Add to Settings reports in that card; the file list's in the files part.
        return (a as { target?: unknown }).target === "notes" ? "notes" : "files";
      case "addAllResources":
        // W9: the notes card holds the button, so its question, run bar and result open there.
        return "notes";
      case "previewManifestText":
      case "writeManifestText":
        // W9: the literal-text note card holds both buttons, the diff and the result.
        return "manifestText";
      case "pickSource":
      case "useSource":
      case "manifestFolder":
      case "manifestTemplate":
      case "manifestReset":
      case "formatFiles":
        // The translation files part holds the button, its run bar, its result and the Undo line.
        return "files";
      case "addDnt":
      case "removeDnt":
        // The names card holds the field, the rows and their result line.
        return "dnt";
      case "chooseLists":
        // The language lists card holds the picker, its run bar and its result line.
        return "lists";
      case "legacyPick":
      case "legacyList":
      case "legacyPreview":
      case "legacyApply":
      case "legacyCorrections":
      case "legacyApprove":
        // The Bring In Old Project Data fold holds every button, its question, run bar and result.
        return "legacy";
      case "brandAccept":
      case "brandReject":
      case "brandAdd":
      case "brandRemove":
      case "brandSwitch":
      case "brandUndo":
      case "brandClose":
      case "brandRecheck":
        // The Brand words fold holds every button; each result line sits in its own row.
        return "brands";
      case "useModel":
      case "defaultModel":
        // The model card holds the rows, the result and the Undo line.
        return "models";
      case "save":
        return "save";
      case "approveProject":
        return "approval";
      case "projectSetting":
        // E3 is drawn with the other run choices; every other Overview choice is a regional one.
        return a.id === RUN_LOCALES_ROW ? "settings" : "regional";
      case "runSetting":
        return "settings";
      case "gitSetting":
        return "git";
      case "oneClick":
        // The Undo of a per-language model change sits in the model card, where the change ran.
        if (args === undoKey("table")) {
          return "models";
        }
        // The Undo of a Format Files pass sits in the translation files part, where the pass ran.
        if (args === undoKey(FORMAT_CARD)) {
          return "files";
        }
        // `args` is the one-click key; the approval switch's key starts with "approval".
        // The old project import's Allow Changes and Undo buttons open their run bar in their own fold.
        if (args === LEGACY_APPROVAL_KEY || (typeof args === "string" && args.startsWith("undo:legacy:"))) {
          return "legacy";
        }
        return typeof args === "string" && args.startsWith("approval") ? "approval" : null;
      default:
        return null;
    }
  },
  async handle(op, args, ctx) {
    // One click is one action over every part of the page (steps.ts).
    ctx = stepped(ctx);
    const locale = (args as { locale?: unknown } | null)?.locale;
    switch (op) {
      case "focusDone":
        // The page acted on a "go to" request, so it is dropped: closing and reopening Setup must not replay it.
        // Only the request it names, so a newer one is kept.
        if ((ctx.memory.focus as { n?: number } | undefined)?.n === (args as { n?: unknown } | null)?.n) {
          delete ctx.memory.focus;
        }
        return;
      case "addLanguage":
        // Overview's add (the result target "general"), drawn by the language list.
        ctx.memory.resultAt = "list";
        await overview.handle("addLanguage", args, ctx);
        return;
      case "addTopLanguages":
        // Add Top 10 / Top 20: the same result target and Save to Project flow as the single Add button.
        ctx.memory.resultAt = "list";
        await overview.handle("addTopLanguages", args, ctx);
        return;
      case "removeLanguage":
        // Overview's row menu item: removes from the tool's copy on this click, with Undo on the row (plan 9.8).
        await overview.handle("menu", { locale, item: "remove_language" }, ctx);
        return;
      case "addToList":
        // A language file on disk that the list leaves out: Overview's "Add to Project Languages".
        await overview.handle("menu", { locale, item: "add_to_list" }, ctx);
        return;
      case "addAllResources":
      case "previewManifestText":
      case "writeManifestText":
      case "cancelManifestText":
        // W9: the settings notes' buttons, moved here from Overview; its controller runs them with this tab's context.
        await overview.handle(op, args, ctx);
        return;
      case "addResource":
        // W9: the notes card's Add to Settings reports in the notes card ("notes"), so the files part keeps its line.
        if ((args as { target?: unknown } | null)?.target !== "notes") {
          ctx.memory.resultAt = "files";
        }
        await overview.handle(op, args, ctx);
        return;
      case "pickSource":
      case "useSource":
        // The file choice shares Overview's "general" result; it is drawn in the translation files part.
        ctx.memory.resultAt = "files";
        await overview.handle(op, args, ctx);
        return;
      case "projectSetting":
      case "runSetting": {
        const id = (args as { id?: unknown } | null)?.id;
        // Owner ruling: background runs are set on the Projects page only. The screen draws no control for
        // them, so an op naming one is not from this screen: nothing is saved, and the redraw ends the click.
        if (typeof id === "string" && BACKGROUND_ROWS.includes(id)) {
          ctx.refresh();
          return;
        }
        if (op === "runSetting") {
          // Translate's project choices, sent under their own op so they never reach Overview's handler.
          await handleTranslateSetting(args, ctx);
        } else {
          await overview.handle(op, args, ctx);
        }
        return;
      }
      case "save":
      case "approveProject":
      case "dismiss":
        await overview.handle(op, args, ctx);
        return;
      case "manifestFolder":
      case "manifestTemplate": {
        const chosen = await pickManifestPlace(ctx, op === "manifestFolder");
        // A cancelled picker still ends in a visible line, so the click is never silent.
        ctx.memory.placeNote = chosen ? ctx.t("Saved. Translate's Update Flutter Text List uses it.")
          : ctx.t("Nothing chosen, so nothing changed.");
        // Translate's card was checked with the old place; check the new one now.
        if (chosen) {
          ctx.requestCheck("flutter", "text list place chosen");
        }
        ctx.refresh();
        return;
      }
      case "manifestReset":
        resetManifestPlace(ctx);
        ctx.memory.placeNote = ctx.t("The tool finds the folder and the English file itself again.");
        ctx.requestCheck("flutter", "text list place reset");
        ctx.refresh();
        return;
      case "formatFiles":
        // The check and format pass over the project's JSON language files, on this click, with Undo in the part.
        await formatFiles(ctx);
        return;
      case "useModel":
      case "defaultModel":
        // W11: one language's model, applied on this click with an Undo line (the Models row menu opens this page).
        await applyLocaleChoice(ctx, op === "useModel" ? "useForLanguage" : "defaultForLanguage", args);
        return;
      case "openModels":
        // The link of the empty list: the page where a model is downloaded.
        ctx.open?.("benchmark");
        ctx.refresh();
        return;
      case "openProjects":
        // The background runs line's link: only when the Projects page exists (else no link is drawn).
        if (PROJECTS_PAGE) {
          ctx.open?.(PROJECTS_TAB as never);
        }
        ctx.refresh();
        return;
      case "gitSetting": {
        // One of the two Git choices; the switch redraws with the saved value, or the card says it could not save.
        const a = (args || {}) as { key?: unknown; on?: unknown };
        ctx.memory.gitSaveFailed = !saveGitSetting(ctx, a.key, a.on);
        ctx.refresh();
        return;
      }
      case "keepDefaults":
        await keepDefaults(ctx);
        return;
      case "addDnt":
      case "removeDnt":
        // Names kept in English (owner decision 3): one name per click, in the tool's copy of the settings.
        await changeDnt(ctx, op === "addDnt" ? "add-dnt" : "remove-dnt", (args as { term?: unknown } | null)?.term);
        return;
      case "chooseLists":
        // A pick between competing language-list files: one file per ambiguity, stored in the tool's copy.
        await chooseLists(ctx, (args as { files?: unknown } | null)?.files);
        return;
      case "brandAccept":
        await decideSuggestion(ctx, args, "accept");
        return;
      case "brandReject":
        await decideSuggestion(ctx, args, "reject");
        return;
      case "brandAdd":
        await addWord(ctx, args);
        return;
      case "brandRemove":
        await removeWord(ctx, args);
        return;
      case "brandSwitch":
        await switchWord(ctx, args);
        return;
      case "brandUndo":
        await undoChange(ctx, args);
        return;
      case "brandClose":
        closeLine(ctx, args);
        return;
      case "brandRecheck":
        recheck(ctx);
        return;
      case "legacyPick":
        await pickLegacySource(ctx);
        return;
      case "legacyList":
        await relist(ctx);
        return;
      case "legacyPreview":
        await previewLegacy(ctx, (args as { kind?: unknown } | null)?.kind);
        return;
      case "legacyApply":
        askLegacyApply(ctx, (args as { kind?: unknown } | null)?.kind, "legacy");
        ctx.refresh();
        return;
      case "legacyCorrections":
        askLegacyCorrections(ctx, "legacy");
        ctx.refresh();
        return;
      case "legacyApprove":
        // An op is not a click: the inline Allow Changes acts only through its one-click token (confirm()).
        legacyApprovalByOp(ctx);
        return;
      case "openAfter":
        // The one line about the steps after translation: opens their own step in Setup.
        ctx.open?.("after");
        ctx.refresh();
        return;
      case "openTranslate":
        // The headline's Translate {n} Texts opens the Translate home (UX redesign 7.6, W10 checked): the run starts
        // there from its own button, and any step still missing (engine, approval) shows there with its fix.
        ctx.open?.("translate");
        ctx.refresh();
        return;
      default:
        // An unknown op is not from this tab's screen; the redraw ends any busy button.
        ctx.refresh();
    }
  },
  /** Overview's Run Again (a failed save or removal) asks again in its own part. */
  repeat(request, ctx, blocked) {
    return overview.repeat ? overview.repeat(request, ctx, blocked) : undefined;
  },
  /**
   * W10 (UX redesign 7.2 and 7.6): "Choose English File..." on the Translate home and on Setup > Engine opens this
   * page with `{ pick: "source" }`, and VS Code's file picker opens at once. The choice, its result line and Save to
   * Project live here (the files part), so the other pages carry no copy of them. Any other focus is ignored.
   */
  focus(args, ctx) {
    // "Change Languages" and the like name the part they mean: its sections are closed by default, so the page opens
    // them. The number makes each request new, so a redraw does not reopen what the person has closed since.
    const section = (args as { section?: unknown } | null)?.section;
    if (section === "languages" || section === "git") {
      // Counted apart from the request, which is dropped once the page acted on it: a number used twice would be
      // ignored by a page that had already seen it.
      const n = ((ctx.memory.focusCount as number | undefined) || 0) + 1;
      ctx.memory.focusCount = n;
      ctx.memory.focus = { section, n };
      return;
    }
    if ((args as { pick?: unknown } | null)?.pick !== "source") {
      return;
    }
    // The host's focus call is synchronous, so the picker runs on by itself. A cancel, a file outside the project and
    // a failed change each end in the files part's own line (pickSource); an unexpected throw only redraws the page,
    // which still has its Choose File... button, rather than leaving an unhandled rejection.
    // The failure is reported (quiet: the page redraws and keeps its Choose File button) before the redraw.
    void controller.handle("pickSource", null, ctx).catch((err) => {
      reportError("languages pick source", err, { quiet: true, severity: "warning", what: ctx.t("The source file could not be chosen.") });
      ctx.refresh();
    });
  },
  async confirm(id, ctx) {
    // One answer is one action, whichever part of the page asked: a Stop starts no further run (steps.ts).
    ctx = stepped(ctx);
    const data = ctx.confirmData() as { kind?: unknown } | null;
    // The old project import's own answers: its questions, and its one-click Allow Changes.
    if (isLegacyConfirm(data)) {
      await confirmLegacy(ctx, data);
      return;
    }
    // Any other answer (Cancel, another bar, an Undo) closes the fold's question; its Undo lines are Overview's helper.
    if (!isUndoData(data)) {
      forgetLegacyQuestion(ctx);
    }
    if (data && data.kind === "projectSetting") {
      // Online services (C5): saved from this click only; the tool still checks the approval and the click.
      forgetSettingConfirm(ctx);
      if (ctx.clicked) {
        await confirmTranslateSetting(data as ProjectSettingPending, ctx);
      }
      ctx.refresh();
      return;
    }
    // Any other answer ends a project choice's question too, so its bar is not left open in its row.
    forgetSettingConfirm(ctx);
    // Everything else on the page is Overview's: the removal, Save to Project and the approval switch.
    if (overview.confirm) {
      await overview.confirm(id, ctx);
    }
  },
};
