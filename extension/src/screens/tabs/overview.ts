/*
 * The project check's language table and its actions (once Check > Overview; plan 7.4, 4.1, 4.2, 4A.3, 5.1, 5.6;
 * WOW 1; owner rulings).
 *
 * UX redesign W9 (owner decision D3): Overview is no longer a tab. This module is shared, and each part is drawn and
 * run by the tab that took it over, with that tab's own context (memory, result lines, one-click tokens):
 *   - the language table (rows, sort, per-language actions) and Progress over time: the Translate home
 *     (languageTableView; translate.ts hands the table's ops to this controller);
 *   - the Repairs needed card (safe fixes, then the engine for the rest): Problems (repairCards). The Cleanup needed
 *     card is not repeated there: Problems' own Remove Bad Translations is the same action on the same list;
 *   - the project settings notes (Add to Settings, Add All, Fix Literal Text), the language list, the file choice and
 *     Save to Project: Setup > Languages;
 *   - Check Every Project (developer): Reports.
 * The headline, the suggestion cards' Few texts left and the not-available cards are the home's own now (its
 * Translate button, Translate Only {language} on each row, and its steps and unavailable cards).
 *
 * UI plan 4.6 (work item 10): plain translating of missing texts (a row's Translate, the menu item and the
 * Few texts left card) hands over to Translate with that language as the run's scope and starts nothing
 * here; fixes of existing texts (Repair, Retranslate) stay direct runs. The language list, the approval
 * and the file choices are edited on Setup > Languages ("openLanguages"); their handlers stay here because
 * that page runs them through this controller. Repair is refused while this window is outdated (item 28).
 *
 * What it shows, all filled by itself from the checks (no "Check" or "Show" button):
 *   - a not-available card when Python, the tool files or a folder are missing (plan 4.2);
 *   - the headline: languages, texts, broken, warnings and missing, the change since the last check,
 *     and ONE primary button chosen in order: fix broken, translate missing, else the
 *     commit check offer;
 *   - suggestion cards that execute: "Few texts left", "Repairs needed", "Cleanup needed", each naming
 *     its languages and counts before the click, with the inline confirm for writes and model runs;
 *   - the language list: flag, name, completeness, status; sorted A to Z or by completeness; each row
 *     with its context menu (translate missing, safe fixes, retranslate broken, clean up, review,
 *     problems, export, remove), showing only what applies;
 *   - add a language (a pick list of names, never a text box), find the translation files with VS
 *     Code's picker only when detection fails, and a Save to Project bar only after a change;
 *   - the animated chart of progress over time (dashboard/js/progress.js) and the settings notes;
 *   - the project choices of catalog group project_overview (settings UI plan 4.5, projectSettings.ts):
 *     which variety of a language, regional English from rules, the US spelling lists and the
 *     languages in background runs, each with its (i) explanation and its outcome in its row.
 *
 * When the project's changes are not approved yet, the headline offers Allow Changes as the one primary
 * action and every button that would write the project is left out (screens/approval.ts).
 *
 * Words for the screen live in dashboard/strings/overview.en.json; this controller sends numbers, ids
 * and names. Confirmation questions and run results are sentences made here with ctx.t, because the
 * confirm bar and the run bar show text the extension sends.
 *
 * No vscode import.
 */
import { t } from "../../errorReport";
import { traced } from "./tabTrap";
import { CauseCard, Fix, ScreenFix, causeCard, screenFix } from "../../causes";
import * as fs from "fs";
import { tempDir } from "../../rootProbe";
import * as path from "path";
import { fileName } from "../../paths";

import { BadTranslations, CheckResult, OverviewHistory, PrereqData, ProjectCheck, ProjectConfig, ProjectConfigChange,
  ProjectConfigSave, RepairApply, RepairPreview } from "../../checks/types";
import { RepairSplit, applyMayHaveWritten, mayHaveWritten, recordRepairWrite, splitCounts } from "../repairStatus";
import { ApprovalState, ApprovalSwitch, approvalOpLine, approvalRefusal, approvalState, approvalStaleFor, approvalSwitch,
  changeApproval } from "../approval";
import { fixedFromRows, fixedLine } from "../duplicates";
import { ollamaUpSince } from "../ollamaStart";
import { outdatedSentence } from "../../outdated";
import { RunOutcome } from "../runService";
import { StatusLevel } from "../status";
import { ConfirmRequest, ControlSpec, Repeat, TabContext, TabController } from "../tab";
import { stepped, stoppedIn } from "../steps";
import { UndoData, UndoLine, clearUndo, isUndoData, offerUndo, runUndo, undoKey, undoLine } from "../undo";
import { TabId } from "../protocol";
import { OverviewSettingsView, handleOverviewSetting, overviewSettingsView } from "./projectSettings";
import { TopCount, TopLanguagesChoice, topLanguagesChoice } from "./topLanguages";

// ---- view model (the screen's js/screens/tabs/overview.js draws exactly this) ----------------------

/** Which body the tab shows. A recheck under way is shown by the frame over the last result. */
export type OverviewView = "first_check" | "unavailable" | "no_files" | "only_english" | "failed" | "result";

/** The context-menu items of a language row, in menu order. */
export const MENU_ITEMS = ["translate_missing", "repair", "retranslate_broken", "cleanup_bad", "review_waiting",
  "show_problems", "export_open", "export", "add_to_list", "remove_language"] as const;
export type MenuItem = typeof MENU_ITEMS[number];

/**
 * Row menu items that act on broken or bad texts (W9): they moved to Problems with the Repairs needed card (and
 * Problems' own Remove Bad Translations), so the home's rows lead there with Fix {n} in Problems instead. The home
 * (translate.ts) leaves them out of its rows and refuses them; the actions stay here for the card that runs them.
 */
export const MOVED_TO_PROBLEMS: readonly MenuItem[] = ["repair", "retranslate_broken", "cleanup_bad"];

/** Menu items that run a model: off with a reason while translation runs are off (O2). */
const MODEL_ITEMS: readonly MenuItem[] = ["translate_missing", "retranslate_broken"];

/** The suggestion cards, in the order they are shown. */
export const CARD_IDS = ["finish", "repairs", "cleanup"] as const;
export type CardId = typeof CARD_IDS[number];

/**
 * Menu items that write the project's files: left out while writes are not allowed. Translate Missing
 * Texts is not one any more (UI plan 4.6): it only opens Translate, which asks for the approval itself.
 */
const WRITE_ITEMS: readonly MenuItem[] = ["repair", "retranslate_broken"];

/** The two sort orders of the language list. */
export type SortOrder = "name" | "complete";
/** The status filter of the language list: every row, or only those that need repair or need translation. */
export type StatusFilter = "all" | "problem" | "untranslated";

/** A language at or above this share of translated texts (and not done) is "almost finished". */
export const ALMOST_DONE_PCT = 90;

/** A short result line shown beside what produced it (a card, a language row, the save bar). */
export interface ResultLine {
  // "neutral" (UI guide 7.11): a plain fact that nothing on this screen can clear (a build without
  // translation runs, a host without a file picker). It shows no warning icon and offers no fix.
  level: StatusLevel | "neutral";
  line: string;
  /** A token to open the log or the written file (openRef). */
  ref?: string;
  /** A token to open the language file the line is about (Open File); distinct from `ref`, which opens a log. */
  fileRef?: string;
  /** The button that clears this line's cause, drawn beside it (a model run's line). */
  action?: ScreenFix;
  /** The shared Undo of the write this line reports (plan 6b and 9.8), drawn under it; absent when none. */
  undo?: UndoLine;
}

/** A result line as the tab keeps it: the cause's raw fix stays here and becomes a button on each draw. */
interface StoredResult extends ResultLine {
  fixOf?: Fix;
  /** Set when the run failed because Ollama was not running: when it ended. */
  ollamaDown?: { failedAt: string };
  /**
   * W10: set on the "changes are not allowed" line of a refused write. The line is dropped on the next draw once
   * changes are allowed (shownResult), whichever button allowed them: the Repairs needed card's own Allow Changes on
   * Problems left it standing until it was closed or the card was clicked again.
   */
  approval?: true;
  /**
   * A second fact said after the line, kept apart from it so a line the draw rewrites (Ollama back up) still says it:
   * duplicate texts removed before a one-language run failed (appendTargetLine).
   */
  extra?: string;
}

/** One row of the language list. */
export interface LanguageRow {
  locale: string;
  name: string;
  total: number;
  clean: number;
  warnings: number;
  broken: number;
  missing: number;
  fallback: number;
  /** A variant: made by rules or translated by a model; null for a plain language. */
  madeBy: "rules" | "model" | null;
  /** Texts the rules have still to write; no model translates them. */
  rulesPending: number;
  /** Texts left: broken + missing + rulesPending, the number every screen shows. */
  left: number;
  /** How many of them no run takes. */
  byHand: number;
  /** The clean and complete share from Python ("95.6"), or null when there is nothing to count. */
  cleanPct: string | null;
  /** "neutral": only missing texts, and this build cannot translate them (nothing to fix, so no warning). */
  level: StatusLevel | "neutral";
  /** "both": in the settings and on disk; "disk_only": found on disk, not in the settings; "list_only": listed, no file. */
  listed: "both" | "disk_only" | "list_only";
  /** Texts waiting in Run > Review for this language, or null when not known. */
  review: number | null;
  /** Bad saved translations of the old tool for this language. */
  bad: number;
  /** The menu items that apply, in menu order. */
  menu: MenuItem[];
  /** Why the row has broken texts and warnings, worst first (project-check.v1 languages[].reasons). */
  reasons: NonNullable<ProjectCheck["languages"][number]["reasons"]>;
  /** Items shown but off, with the reason id the screen words ("translation_off"). */
  off: Partial<Record<MenuItem, string>>;
  /** True while an action on this row runs. */
  busy: boolean;
  /** True while a live run writes this language's translation file, whichever screen started it (or a Resume). */
  running: boolean;
  result: ResultLine | null;
}

/** One suggestion card. */
export interface SuggestionCard {
  id: CardId;
  languages: { locale: string; name: string; count: number }[];
  /** The count the action names ("Translate 23 Texts"). */
  total: number;
  /** More languages exist than listed (the bad-translations list is cut at 200 rows). */
  more: boolean;
  /** True when the action runs a model. */
  model: boolean;
  /** Why the card's action is off ("translation_off"), or null. */
  off: string | null;
  busy: boolean;
  result: ResultLine | null;
  /** True when the card's button would write a project the tool may not write; the button is left out. */
  blocked: boolean;
  /** The Repairs card kept for its lines while no finished check says whether texts are still broken. */
  unchecked?: boolean;
  /**
   * The Repairs needed card on Problems: per language, how many broken texts a rule can fix, need a check or need a
   * new translation (repairStatus.splitCounts). Null or absent while not counted.
   */
  split?: Record<string, RepairSplit> | null;
}

/**
 * project-config-manifest-text.v1 (`translate.py projconf <folder> manifest-text --preview|--apply --json`): the
 * %key% fix of literal text in an extension's package.json. Declared here, with its only reader.
 */
export interface ManifestTextPlan {
  /** Names exactly the planned keys; the write sends it back so only the previewed plan is written. */
  digest: string;
  keys: { file: string; where: string; key: string; text: string; line: number; reused: boolean }[];
  /** Each changed line of package.json and each line added to package.nls.json (`before` empty). `full_before`/`full_after` are present only when the tool cut the shown text: the complete text for the card's Show full text. */
  changes: { file: string; line: number; before: string; after: string; full_before?: string; full_after?: string }[];
  /** Texts the fix leaves as they are, each with the tool's reason. */
  skipped: { file: string; where: string; text: string; reason: string }[];
  written: string[];
  refused: { reason_key: string; reason: string }[];
}

/** The whole state of the tab. */
export interface OverviewState {
  view: OverviewView;
  /** When the shown result was made (the frame says it too; the failed card names the last good one). */
  checkedAt: string | null;
  prereq: { state: PrereqData["state"]; version: string | null; minimum: string; path: string | null } | null;
  /** The failure line and a token for its log, in the failed view. */
  error: { line: string; log?: string; logRef?: string; cause?: CauseCard } | null;
  project: { name: string; kind: string } | null;
  totals: ProjectCheck["totals"] | null;
  /** Texts the unused scan could not call unused (code may still read them); kept apart from totals.unused. */
  uncertain: number;
  level: StatusLevel | "neutral" | null;
  /** The change note since the last check, per language. */
  change: { at: string; items: { locale: string; name: string; problems: number; missing: number }[] } | null;
  primary: { kind: "fix_broken" | "translate_missing" | "show_warnings" | "commit_check"; count: number } | null;
  sort: SortOrder;
  /** The status filter of the language list. */
  filter: StatusFilter;
  languages: LanguageRow[];
  cards: SuggestionCard[];
  history: { name: string; progress: unknown } | null;
  /**
   * ruleId, title and fix let the screen group the near-identical notes of one kind into one card with
   * one fix (no warning without its fix); the tool sends the fix, never the screen.
   */
  notes: { level: StatusLevel; detail: string; evidence: string; ruleId: string; title: string; fix: string;
    /** Opens the evidence file at its line (openRef); null when the note names no file or the tool is older. */
    ref: string | null;
    /** True when the note names a file that is not on disk any more: the card says so instead of a dead link. */
    gone: boolean }[] | null;
  /** True when the project is the tool's own folder: the settings check is skipped and the screen says so (neutral line). */
  hubRepo: boolean;
  /** The project's language settings, for the add picker, the file choice and the save bar. */
  config: {
    available: { locale: string; name: string }[];
    candidates: { file: string; likely: boolean; reason?: string }[];
    /** Manifest files the settings leave out; each row offers Add to Settings. */
    unlisted: string[];
    source: string | null;
    save: { changes: number; fields: string[]; refused: string[];
      /** What each change is, so the bar can say it in plain words ("Arabic will be added"); language tags already named. */
      items: { field: string; added: string[]; removed: string[] }[] } | null;
    approved: boolean;
  } | null;
  /** Which part of the tab the open confirm bar belongs to ("card:finish", "lang:de", "save"). */
  confirmFor: string | null;
  /** Results that belong to no row or card (Check Every Project, the file choice, a language added). */
  result: ResultLine | null;
  /** The result of Save to Project, shown where the save bar was. */
  saveResult: ResultLine | null;
  /** The outcome of the developer's Check Every Project, drawn in the Developer section. */
  devResult: ResultLine | null;
  /** The result of the notes card's Add All, shown in that card. */
  notesResult: ResultLine | null;
  /**
   * The literal-text fix of the manifest note card: the previewed plan (its diff is drawn inline in that card)
   * and the result of the write, shown in that card too.
   */
  /** `stale`: the last write was refused for a missing or outdated digest, so the card offers Preview Again. */
  manifestText: { plan: ManifestTextPlan | null; result: ResultLine | null; stale?: boolean };
  /** Whether the tool may write this project; "needed" shows Allow Changes in the headline. */
  approval: ApprovalState;
  /** The result of Allow Changes, shown under the approval line. */
  approvalResult: ResultLine | null;
  /** The one-click Allow Changes / Disallow Changes button, or null when there is none to show. */
  approvalSwitch: ApprovalSwitch | null;
  translation: boolean;
  dev: boolean;
  /** True while this tab's run is under way (buttons that start runs wait). */
  busy: boolean;
  /**
   * The project choices of this place (settings UI plan 4.5: varieties, regional English, US spelling
   * lists, languages in background runs), from the settings catalog; null until the tool sent it.
   */
  projectSettings: OverviewSettingsView | null;
  /**
   * Set while this window runs an older Saropa Translate than the installed one (item 28): Repair writes
   * through repair --apply, which the host refuses then, so the screen draws it off with this sentence. The
   * fix (Reload Window) is in the screen header, on every tab. Null when the window is current.
   */
  outdated: { text: string } | null;
}

// ---- the memory the controller keeps between calls -------------------------------------------------

/** What the controller remembers (ctx.memory, cleared when another folder becomes the project). */
interface Memory {
  sort?: SortOrder;
  /** The chosen status filter, kept like the sort. */
  filter?: StatusFilter;
  /** The targets of the actions still waiting or running ("card:finish", "lang:de"); several can be queued at once. */
  busy?: string[];
  results?: Record<string, StoredResult>;
  confirmFor?: string | null;
  /** The previewed literal-text fix, kept until it is written, cancelled or found stale. */
  manifestPlan?: ManifestTextPlan | null;
  /** True while the plan was dropped as stale (changed files or no digest); the card then says Preview Again. */
  manifestStale?: boolean;
}

/** What a confirm click carries back (kept in the extension, never sent to the screen). */
type Pending =
  | { kind: "run"; target: string; label: string; args: string[]; model: boolean; writes: boolean; done: string;
    after?: "history" | "projconf" }
  | { kind: "repair"; target: string; ids: string[]; locales: string[]; then?: { args: string[] } | null }
  | { kind: "remove"; target: string; locale: string }
  | { kind: "save"; target: string }
  /** Add All: every manifest file the tool reports as left out, added to the tool's own copy of the settings. */
  /** The approval button's one click: allow (true) or take back (false) changes to the named project. */
  | { kind: "approval"; target: string; name: string; allow: boolean };

/** Files the controller writes outside the project: only the repair selection, in the system temp folder. */
export interface OverviewIo {
  /** Write text to a new temporary file and return its path. */
  writeTemp(name: string, text: string): string;
}

/** The real temp writer: a file under <temp>/saropa-translate, never inside the project. */
export const defaultIo: OverviewIo = {
  writeTemp(name, text) {
    const dir = path.join(tempDir(), "saropa-translate");
    const file = path.join(dir, name);
    // A failure names the temp folder and file in the log; the click's card shows the plain line (audit G4).
    traced("overview write temp file", t("A temporary file could not be written."), [dir, file], () => {
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(file, text, "utf8");
    });
    return file;
  },
};

// ---- small readers -------------------------------------------------------------------------------

/** The data of a check, or its last good data when the newest run failed; null before any result. */
function dataOf<T>(result: CheckResult<T> | null): T | null {
  if (!result) {
    return null;
  }
  return result.ok ? result.data : result.lastGood?.data || null;
}

/** The memory of this tab, typed. */
function mem(ctx: TabContext): Memory {
  return ctx.memory as Memory;
}

/** The project argument the CLI takes: the registered name the check found, else the folder. */
export function projectArg(check: ProjectCheck | null, ctx: TabContext): string {
  // The project check registers the folder silently, so its name normally works; a folder always does.
  // Optional all the way: the Translate home names its run with this before any count (contacts report), and a check
  // without its project block (older documents) must fall back to the folder rather than throw on the click.
  if (check?.project?.registered && check.project.name) {
    return check.project.name;
  }
  return check?.project?.folder || ctx.project?.folder || "";
}

/** The status of one language from its counts (broken is red; warnings or missing yellow; else green). */
export function languageLevel(lang: { broken: number; warnings: number; missing: number; total: number }): StatusLevel {
  if (lang.broken > 0) {
    return "problem";
  }
  return lang.warnings > 0 || lang.missing > 0 ? "attention" : "ok";
}

/** The share of texts that have a translation, as a number 0 to 100 (for "almost finished"). */
export function translatedShare(lang: { total: number; missing: number }): number {
  return lang.total > 0 ? ((lang.total - lang.missing) / lang.total) * 100 : 0;
}

/** Texts waiting in Review per language, from the review check (redo-attention.v1, alone or wrapped). */
export function reviewCounts(data: unknown): Record<string, number> | null {
  const doc = data as { counts?: { locales?: Record<string, number> }; attention?: { counts?: { locales?: Record<string, number> } } } | null;
  // W2-6 may keep the attention document alone or inside a wrapper with the levels list.
  const locales = doc?.counts?.locales || doc?.attention?.counts?.locales;
  return locales && typeof locales === "object" ? locales : null;
}

/** Bad saved translations per language. */
export function badCounts(bad: BadTranslations | null): Record<string, number> {
  const out: Record<string, number> = {};
  for (const row of bad?.bad || []) {
    out[row.locale] = (out[row.locale] || 0) + 1;
  }
  return out;
}

/**
 * Whether the screen explains a skipped settings check: the tool says the project is its own folder, and
 * the gear option has not turned the settings part off (then nothing about it is shown at all).
 */
export function hubRepoOf(doc: ProjectCheck | null | undefined, ctx: TabContext): boolean {
  return ctx.option("audit.includeSettingsCheck") && doc?.hub_repo === true;
}

/** The severity of a settings note as a status level (critical and high are red). */
function noteLevel(severity: string): StatusLevel {
  return severity === "critical" || severity === "high" ? "problem" : "attention";
}

/**
 * The settings notes of one project-check document, or null when the option hides them or the
 * document has none to give. Shown in every view (no files, only English, failed, result), because
 * the settings check runs in every state; a project with no translation files can still have notes.
 */
export function notesOf(doc: ProjectCheck | null | undefined, ctx: TabContext): OverviewState["notes"] {
  // The Audit gear option "Include the project settings check" turns the whole part off.
  if (!ctx.option("audit.includeSettingsCheck") || !doc || !Array.isArray(doc.settings_notes)) {
    return null;
  }
  // A tool older than the fix sentences sends none: the kind's own name and the "Refresh" step still
  // say what to do, so an old tool never produces a bare warning.
  return doc.settings_notes.map((n) => ({ level: noteLevel(n.severity), detail: n.detail, evidence: n.evidence,
    ruleId: n.rule_id, title: n.title || n.rule_id, fix: n.fix || "", ...notePlace(n, ctx) }));
}

/**
 * Where one settings note opens: a token for its file at its line, or why there is none.
 *
 * Only the tool's own `file` and `line` fields are read (findings surfacing item 4): an older document
 * without them shows the evidence as plain text, because a second parser here could split it differently.
 * A file that is gone gets `gone` so the card says so; a click must never open nothing.
 */
export function notePlace(n: { file?: string | null; line?: number | null }, ctx: TabContext): { ref: string | null; gone: boolean } {
  // No file named (older tool, failed-check note) or no open project: plain text, nothing to open.
  if (typeof n.file !== "string" || !n.file || !ctx.project) {
    return { ref: null, gone: false };
  }
  const absolute = path.join(ctx.project.folder, n.file);
  try {
    // A folder (a rule may name the bundle folder) cannot open in an editor: plain text, not "gone".
    if (!fs.statSync(absolute).isFile()) {
      return { ref: null, gone: false };
    }
  } catch {
    // Removed or moved since the check: the card says the file is gone instead of drawing a dead link.
    return { ref: null, gone: true };
  }
  // A null or absent line opens the file at the top (openFile's own rule).
  return { ref: typeof n.line === "number" && n.line > 0 ? ctx.ref(absolute, n.line) : ctx.ref(absolute), gone: false };
}

// ---- building the state --------------------------------------------------------------------------

/** The language rows, from the check, the settings and the side counts. */
export function languageRows(check: ProjectCheck, config: ProjectConfig | null, review: Record<string, number> | null,
                             bad: Record<string, number>, ctx: TabContext): LanguageRow[] {
  const m = mem(ctx);
  const listed = new Set(config?.config.locales || check.languages.map((l) => l.locale));
  const diskOnly = new Set((config?.disagreements || []).filter((d) => d.kind === "on_disk_not_listed").map((d) => d.locale));
  const listOnly = new Set((config?.disagreements || []).filter((d) => d.kind === "listed_not_on_disk").map((d) => d.locale));
  // Fix (review): "a run works on this language" came from this tab's own busy mark, so a resumed run or a
  // Translate-tab run never showed, while Export, Add, Remove and a safe-fix preview did. It now comes from
  // the run service's live runs, and only from runs that write translation files (runService.writtenLocales).
  const live = ctx.writing?.() ?? { all: false, locales: [] };
  /** True while a live run writes this language's translation file. */
  const writing = (locale: string): boolean => live.all || live.locales.includes(locale);
  const rows: LanguageRow[] = check.languages.map((l) => {
    const target = "lang:" + l.locale;
    const row: LanguageRow = {
      locale: l.locale, name: l.name, total: l.total, clean: l.clean, warnings: l.warnings, broken: l.broken,
      missing: l.missing, fallback: l.english_fallback, madeBy: l.made_by ?? null, rulesPending: l.rules_pending || 0, cleanPct: l.clean_pct, reasons: l.reasons || [],
      left: l.left ?? l.broken + l.missing + (l.rules_pending || 0), byHand: l.next?.by_hand ?? 0,
      level: languageLevel(l),
      listed: diskOnly.has(l.locale) ? "disk_only" : listOnly.has(l.locale) ? "list_only" : "both",
      review: review ? review[l.locale] || 0 : null,
      bad: bad[l.locale] || 0,
      menu: [], off: {}, busy: !!m.busy?.includes(target), result: shownResult(ctx, target),
      running: writing(l.locale),
    };
    // A write the tool would refuse is not offered; the headline says how to allow it.
    const blocked = approvalState(ctx) !== "ok_or_unknown";
    // Fix (UI guide 7.11): a read-only project still offered Translate (menu item and row button), a run that
    // can never write there. "needed" keeps it, since Translate asks for the approval itself. The row
    // says to edit the file by hand instead.
    const readOnly = approvalState(ctx) === "read_only";
    // A rule-made language is never offered to a model, broken texts included.
    row.menu = menuFor(row, listed.has(l.locale)).filter((item) => !(row.madeBy === "rules" && MODEL_ITEMS.includes(item))).filter((item) =>
      (!blocked || !WRITE_ITEMS.includes(item)) && !(readOnly && item === "translate_missing"));
    for (const item of row.menu) {
      // Shown but off, with the reason: never a hidden capability without a word (style guide 4).
      if (MODEL_ITEMS.includes(item) && !ctx.translation) {
        row.off[item] = "translation_off";
      }
    }
    // Fix (UI guide 7.11): missing texts with translation runs off kept a warning nothing could clear;
    // alone they are a plain fact. Wrong or doubtful texts keep their level, since those have a fix.
    if (!ctx.translation && row.missing > 0 && !row.broken && !row.warnings) {
      row.level = "neutral";
    }
    // Fix (UI guide 7.11): a read-only project's rows stayed red or yellow with nothing to press. Nothing can
    // ever be allowed there, so they are plain facts; the screen says to edit the file by hand.
    if (approvalState(ctx) === "read_only" && row.broken + row.warnings + row.missing > 0) {
      row.level = "neutral";
    }
    // Texts the rules still owe are a plain fact on the row: the regional card holds what clears them.
    if (row.rulesPending > 0 && !row.broken && !row.warnings) {
      row.level = "neutral";
    }
    return row;
  });
  // A language found on disk but not in the check (it is not in the settings yet) still gets a row.
  for (const locale of diskOnly) {
    if (!rows.some((r) => r.locale === locale)) {
      rows.push({ locale, name: config?.names[locale] || locale, total: 0, clean: 0, warnings: 0, broken: 0, missing: 0,
        fallback: 0, madeBy: null, rulesPending: 0, left: 0, byHand: 0, cleanPct: null, reasons: [], level: "attention", listed: "disk_only", review: null, bad: bad[locale] || 0,
        menu: ["add_to_list"], off: {}, busy: !!m.busy?.includes("lang:" + locale), running: writing(locale),
        result: shownResult(ctx, "lang:" + locale) });
    }
  }
  return rows;
}

/** Which menu items apply to a row (owner ruling: show only what applies). */
export function menuFor(row: Pick<LanguageRow, "total" | "warnings" | "broken" | "missing" | "review" | "bad" | "listed">,
                        inSettings: boolean): MenuItem[] {
  const applies: Record<MenuItem, boolean> = {
    translate_missing: row.missing > 0,
    repair: row.broken > 0,
    retranslate_broken: row.broken > 0,
    cleanup_bad: row.bad > 0,
    review_waiting: (row.review || 0) > 0,
    show_problems: row.broken + row.warnings + row.missing > 0,
    // Every text left of the language in one file for an AI; the spelling rules write the others by themselves.
    export_open: row.broken + row.missing > 0,
    export: row.total > 0,
    add_to_list: row.listed === "disk_only",
    remove_language: inSettings && row.listed !== "disk_only",
  };
  return MENU_ITEMS.filter((item) => applies[item]);
}

/**
 * The English name of a language code ("ar" -> "Arabic") for a language with no row of its own.
 * The code stays as the answer when the runtime does not know it, so something is always shown.
 * Exported for the finish notification's Show Details list (extension.ts), which has no project check to name from.
 */
export function plainLanguageName(locale: string): string {
  try {
    // Codes on disk may use an underscore ("pt_BR"); the lookup wants the dash form.
    return new Intl.DisplayNames(["en"], { type: "language" }).of(locale.replace("_", "-")) || locale;
  } catch {
    // An invalid code throws; showing the code is better than dropping the row.
    return locale;
  }
}

/** The suggestion cards that apply (none when there is nothing to suggest). */
export function suggestionCards(rows: LanguageRow[], bad: BadTranslations | null, ctx: TabContext): SuggestionCard[] {
  const m = mem(ctx);
  const card = (id: CardId, languages: SuggestionCard["languages"], model: boolean, total?: number, more = false): SuggestionCard => ({
    id, languages, total: total ?? languages.reduce((sum, l) => sum + l.count, 0), more, model,
    off: model && !ctx.translation ? "translation_off" : null,
    busy: !!m.busy?.includes("card:" + id), result: shownResult(ctx, "card:" + id),
    // Only Repairs writes the project from here. Cleanup changes only the tool's saved copy, and Few texts
    // left hands over to Translate (UI plan 4.6), so neither needs the approval on this screen.
    // The finish card is held only on a read-only project, where the Translate it opens could never write.
    blocked: (id === "repairs" && approvalState(ctx) !== "ok_or_unknown")
      || (id === "finish" && approvalState(ctx) === "read_only"),
  });
  const cards: SuggestionCard[] = [];
  // Few texts left: most texts are there, a few are missing; the fewest missing first.
  const almost = rows.filter((r) => r.missing > 0 && r.listed !== "disk_only" && translatedShare(r) >= ALMOST_DONE_PCT)
    .sort((a, b) => a.missing - b.missing || a.name.localeCompare(b.name));
  if (almost.length) {
    cards.push(card("finish", almost.map((r) => ({ locale: r.locale, name: r.name, count: r.missing })), true));
  }
  // Repairs needed: every language with broken texts, the most broken first.
  const broken = rows.filter((r) => r.broken > 0).sort((a, b) => b.broken - a.broken || a.name.localeCompare(b.name));
  if (broken.length) {
    // The safe fixes need no model; the retranslation of the rest does, so the card counts as a model run.
    cards.push(card("repairs", broken.map((r) => ({ locale: r.locale, name: r.name, count: r.broken })), true));
  }
  // Cleanup needed: bad saved translations of the old tool, by language.
  if (bad && bad.found > 0) {
    const counts = badCounts(bad);
    const names = new Map(rows.map((r) => [r.locale, r.name]));
    // Fix: a saved translation can be for a language the project no longer lists, which has no row
    // and so no name; the card showed the bare code ("ar: 1"). The language's own name is used instead.
    const languages = Object.keys(counts).sort().map((locale) => ({ locale, name: names.get(locale) || plainLanguageName(locale), count: counts[locale] }));
    cards.push(card("cleanup", languages, false, bad.found, bad.bad_truncated));
  }
  return cards;
}

/** The primary action, in order: fix broken, translate missing, else the commit check. Never review (optional). */
export function primaryOf(check: ProjectCheck, translation = true): OverviewState["primary"] {
  if (check.totals.broken > 0) {
    return { kind: "fix_broken", count: check.totals.broken };
  }
  // Fix: with translation runs off, the headline still offered a run that cannot start.
  if (check.totals.missing > 0 && translation) {
    return { kind: "translate_missing", count: check.totals.missing };
  }
  // Fix (UI guide 7.11): with only warnings left the headline is yellow, and the commit check clears
  // nothing, so the yellow headline had no fix. The button now opens the warnings themselves.
  if (check.totals.warnings > 0) {
    return { kind: "show_warnings", count: check.totals.warnings };
  }
  // Missing texts that nothing here can translate leave no next step: the commit check would only stop on them.
  if (check.totals.missing > 0) {
    return null;
  }
  // All clean (plan 4.2 last row): the next useful step is the check before every commit.
  return { kind: "commit_check", count: 0 };
}

/** The change note: per language, problems and missing texts up or down since the last check. */
export function changeNote(check: ProjectCheck): OverviewState["change"] {
  if (!check.since_last || !check.since_last.changes.length) {
    return null;
  }
  const names = new Map(check.languages.map((l) => [l.locale, l.name]));
  const byLocale = new Map<string, { locale: string; name: string; problems: number; missing: number }>();
  for (const c of check.since_last.changes) {
    const item = byLocale.get(c.locale) || { locale: c.locale, name: names.get(c.locale) || c.locale, problems: 0, missing: 0 };
    // Missing is its own number; unused texts are not a language's change; every other kind is a problem.
    if (c.kind === "missing") {
      item.missing += c.delta;
    } else if (c.kind !== "unused") {
      item.problems += c.delta;
    }
    byLocale.set(c.locale, item);
  }
  const items = [...byLocale.values()].filter((i) => i.problems !== 0 || i.missing !== 0);
  return items.length ? { at: check.since_last.at, items } : null;
}

/** The overall status of a result (the headline's color, border, icon and word). */
export function overallLevel(check: ProjectCheck, warningsAsProblems: boolean): StatusLevel {
  if (check.totals.broken > 0 || (warningsAsProblems && check.totals.warnings > 0)) {
    return "problem";
  }
  return check.totals.warnings > 0 || check.totals.missing > 0 ? "attention" : "ok";
}

/**
 * The headline's level as the screen shows it. Neutral (no warning marker) when nothing can clear it: a
 * read-only project (UI guide 7.11), or only missing texts while translation runs are off in this build.
 */
function headlineLevel(check: ProjectCheck, ctx: TabContext): StatusLevel | "neutral" {
  const level = overallLevel(check, ctx.option("audit.warningsAsProblems"));
  const missingOnly = !check.totals.broken && !check.totals.warnings;
  if (level !== "ok" && (approvalState(ctx) === "read_only" || (!ctx.translation && missingOnly))) {
    return "neutral";
  }
  return level;
}

/** Sort rows: A to Z by name, or by completeness with the least complete first (the work comes first). */
export function sortRows(rows: LanguageRow[], order: SortOrder): LanguageRow[] {
  const share = (r: LanguageRow) => (r.cleanPct === null ? -1 : Number(r.cleanPct));
  return rows.slice().sort((a, b) => order === "complete"
    ? share(a) - share(b) || a.name.localeCompare(b.name)
    : a.name.localeCompare(b.name));
}

/** The settings part of the state. */
function configView(config: ProjectConfig | null, check: ProjectCheck | null): OverviewState["config"] {
  if (!config) {
    return null;
  }
  const listed = new Set(config.config.locales);
  const save = config.save_preview && config.save_preview.diff.length
    ? { changes: config.save_preview.diff.length, fields: config.save_preview.diff.map((d) => d.field),
      refused: config.save_preview.refused.map((r) => r.reason),
      // Fix (owner report): the bar only counted ("1 change"), so a change nobody made could not be told from a
      // real one. Each diff is reduced to what was added and what was removed; languages are named, not tagged.
      items: config.save_preview.diff.map((d) => {
        const named = (v: string) => (d.field === "locales"
          ? (config.names?.[v] || config.available.find((a) => a.locale === v)?.name || v) : v);
        return { field: d.field, added: d.after.filter((v) => !d.before.includes(v)).map(named),
          removed: d.before.filter((v) => !d.after.includes(v)).map(named) };
      }) }
    : null;
  return {
    // Only languages not already listed can be added.
    available: config.available.filter((a) => !listed.has(a.locale)),
    // A choice exists only when detection found more than one set of English files.
    candidates: config.detected.candidates.length > 1 ? config.detected.candidates : [],
    // A tool without the field sends none, which reads as "nothing left out".
    unlisted: (config.detected.unlisted || []).map((u) => u.file),
    source: config.detected.resources[0]?.source || check?.source.files[0]?.resource || null,
    save,
    approved: config.approved,
  };
}

/** The whole state from the check results (pure, so the tests drive it with plain contexts). */
export function overviewState(ctx: TabContext): OverviewState {
  const m = mem(ctx);
  const pre = ctx.check<PrereqData>("prereq");
  const projectResult = ctx.check<ProjectCheck>("project");
  const historyResult = ctx.check<OverviewHistory>("history");
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  const review = reviewCounts(dataOf(ctx.check("review")));
  const sw = approvalSwitch(ctx, (allow, name): Pending => ({ kind: "approval", target: "approval", name, allow }));
  // A click that arrived with an outdated token changed nothing; the approval line says so, so the
  // click has a visible outcome (the line is replaced by the next click's own result).
  const approvalResult: ResultLine | null = sw?.stale
    // An allowed project has no button left to press, so the line is neutral (UI guide 7.11).
    ? { level: sw.allowed ? "neutral" : "attention", line: approvalStaleFor(ctx, sw.allowed) }
    : m.results?.approval || null;
  const base: OverviewState = {
    view: "first_check", checkedAt: null, prereq: null, error: null, project: null, totals: null, uncertain: 0, level: null, change: null,
    primary: null, sort: m.sort || "name", filter: m.filter || "all", languages: [], cards: [], history: null, notes: null, hubRepo: false,
    // Drawn through shownResult: Add to Settings from the file list keeps a backup and its line offers Undo (plan 9.8).
    config: configView(config, null), confirmFor: m.confirmFor || null, result: shownResult(ctx, "general"),
    // Drawn through shownResult: its line can carry the button that clears it (Open Projects).
    devResult: shownResult(ctx, "dev"),
    // The save line carries its Undo (plan 9.8), so it is drawn through shownResult like a row's line.
    // The notes card's line too: Add to Settings and Add All there offer Undo of their one change (plan 9.8).
    saveResult: shownResult(ctx, "save"), notesResult: shownResult(ctx, "notes"),
    manifestText: { plan: m.manifestPlan || null, result: m.results?.manifestText || null, stale: !!m.manifestStale }, approval: approvalState(ctx), approvalResult, approvalSwitch: sw,
    // Never a tab-wide lock: a click while an action waits or runs joins the Activity queue (only the row or card
    // whose own action is under way waits, marked by its own `busy`).
    translation: ctx.translation, dev: ctx.dev, busy: false,
    // Built in every view, so the choices follow the same checks as the rest; the screen draws them
    // in the result view beside the language list.
    projectSettings: overviewSettingsView(ctx),
    outdated: outdatedView(ctx),
  };
  const prereq = pre?.ok ? pre.data : null;
  // A missing prerequisite wins: nothing else can run until it is fixed (plan 4A.2 step 1).
  if (prereq && prereq.state !== "ok") {
    return { ...base, view: "unavailable", checkedAt: pre!.at,
      prereq: { state: prereq.state, version: prereq.python.version, minimum: prereq.minimum, path: prereq.python.path } };
  }
  const check = dataOf(projectResult);
  if (!projectResult || !check) {
    // No result yet: skeleton rows; a failure with nothing good before it is the failed card, plus the
    // settings notes the failed run still made (a file that does not load hides no settings note).
    if (projectResult && !projectResult.ok) {
      return { ...base, view: "failed", error: { line: projectResult.error?.line || "", log: projectResult.error?.log,
        logRef: projectResult.error?.log ? ctx.ref(projectResult.error.log) : undefined, cause: causeCard(ctx, projectResult.error?.cause) },
        notes: notesOf(projectResult.partial, ctx), hubRepo: hubRepoOf(projectResult.partial, ctx) };
    }
    return base;
  }
  const failed = !projectResult.ok;
  const checkedAt = failed ? projectResult.lastGood?.at || null : projectResult.at;
  const error = failed ? { line: projectResult.error?.line || "", log: projectResult.error?.log,
    logRef: projectResult.error?.log ? ctx.ref(projectResult.error.log) : undefined, cause: causeCard(ctx, projectResult.error?.cause) } : null;
  // A failed run's own notes are newer than the last good result's, so they win when it has them.
  const notesDoc = failed && projectResult.partial ? projectResult.partial : check;
  const notes = notesOf(notesDoc, ctx);
  // Same document as the notes, so the explanation always matches the notes it stands in for.
  const hubRepo = hubRepoOf(notesDoc, ctx);
  // Uncertain texts are listed apart and never counted as unused; the screen names how many to look at by hand.
  const uncertain = (check.unused || []).filter((u) => u.dynamic).length;
  const common = { ...base, checkedAt, error, project: { name: check.project.name, kind: check.project.kind },
    totals: check.totals, uncertain, config: configView(config, check), notes, hubRepo };
  if (check.state === "no_files") {
    return { ...common, view: failed ? "failed" : "no_files" };
  }
  if (check.state === "only_english") {
    return { ...common, view: failed ? "failed" : "only_english" };
  }
  const history = dataOf(historyResult);
  const bad = history?.bad || null;
  const rows = languageRows(check, config, review, badCounts(bad), ctx);
  return {
    ...common,
    view: failed ? "failed" : "result",
    level: headlineLevel(check, ctx),
    change: changeNote(check),
    // On a read-only project translating can never run, so the headline skips it like a build without runs.
    primary: primaryOf(check, ctx.translation && approvalState(ctx) !== "read_only"),
    languages: sortRows(rows, base.sort),
    cards: suggestionCards(rows, bad, ctx),
    history: history?.progress ? { name: history.name, progress: history.progress } : null,
  };
}

// ---- actions -------------------------------------------------------------------------------------

/** Every control this tab offers, by inventory id (owner rule R34). */
export const CONTROLS: ControlSpec[] = [
  { fn: "health", label: "Project check", gate: "auto" },
  { fn: "doctor", label: "Project settings notes", gate: "auto" },
  { fn: "status.progress", label: "Progress over time", gate: "auto" },
  { fn: "projconf.show", label: "Project languages", gate: "auto" },
  { fn: "bad_translations.check", label: "Cleanup needed", gate: "auto" },
  { fn: "projconf.change", label: "Add Language", gate: "write" },
  { fn: "projconf.save", label: "Save to Project", gate: "write" },
  { fn: "projconf.manifest_text", label: "Fix Literal Text", gate: "write" },
  { fn: "projects.approve", label: "Allow Changes", gate: "write" },
  // The project choices (settings UI plan 4.5): languages in background runs, a registry-only write.
  { fn: "projects.set_locales", label: "Languages in Background Runs", gate: "write" },
  // The one model run left on this tab: Retranslate Wrong Translations (plain translating opens Translate).
  { fn: "run.real", label: "Retranslate Wrong Translations", gate: "model" },
  { fn: "repair.preview", label: "Write Safe Fixes", gate: "read" },
  { fn: "repair.apply", label: "Write Safe Fixes", gate: "write" },
  { fn: "bad_translations.purge", label: "Remove Bad Translations", gate: "delete" },
  { fn: "report", label: "Export", gate: "write" },
  { fn: "scan.all", label: "Check Every Project", gate: "dev" },
  // The Audit section's "..." menu entry, which opens the live report when the background helper runs.
  { fn: "daemon.open", label: "Open report in browser", gate: "read" },
];

/** The outdated-window sentence for the screen, or null while this window is current (item 28). */
function outdatedView(ctx: TabContext): OverviewState["outdated"] {
  const old = ctx.outdated?.() ?? null;
  return old ? { text: outdatedSentence(ctx.t, old) } : null;
}

/**
 * True (with the reason beside the target) while this window is outdated. Repair writes through
 * repair --apply, which the host refuses in an outdated window; the screen draws the button off, and this
 * catches a click drawn before the window went out of date, so it never looks dead.
 */
function outdatedRefused(ctx: TabContext, target: string): boolean {
  const old = ctx.outdated?.() ?? null;
  if (!old) {
    return false;
  }
  setResult(ctx, target, { level: "attention", line: ctx.t("{sentence} Use Reload Window at the top of this screen, then repair again.",
    { sentence: outdatedSentence(ctx.t, old) }) });
  return true;
}

/** Store a result line for a target and redraw. */
function setResult(ctx: TabContext, target: string, result: StoredResult): void {
  const m = mem(ctx);
  m.results = { ...(m.results || {}), [target]: result };
  // A new line replaces the old one's Undo: an Undo of an earlier write must not show under another action's
  // result (the write that offers Undo offers it after its own line, offerUndo).
  clearUndo(ctx, target);
  ctx.refresh();
}

/**
 * A target's result line set from another tab's module (Remove Duplicate Texts, screens/duplicates.ts): the line,
 * and the button kept as a Fix so it becomes a fresh token on each draw. An Undo is offered after it (offerUndo).
 */
export function setTargetLine(ctx: TabContext, target: string, line: ResultLine, fixOf?: Fix): void {
  setResult(ctx, target, { ...line, ...(fixOf ? { fixOf } : {}) });
}

/**
 * The one line of a run that did not finish, said in the tab with its cause's button (the run bar steps aside,
 * resultInTab). Fix (owner report, Repair N Texts): the run bar and the result line both said "Problem: ... cannot
 * be read ... Correct that file", one fact twice in one card, and the line had no button for the fix.
 */
function failedLine(ctx: TabContext, outcome: RunOutcome): StoredResult {
  const line: StoredResult = outcomeLine(ctx, outcome, "");
  if (outcome.cause?.action) {
    line.fixOf = outcome.cause.action;
  }
  return line;
}

/**
 * The skipped-languages notice of a run that ended well (hub causes languages_skipped: a language file that cannot be
 * read was left out, the others were done), or null. Its words name the languages and the fix; its button fixes them.
 */
function skippedNotice(outcome: RunOutcome): { line: string; fixOf?: Fix } | null {
  const cause = outcome.ok ? outcome.cause : undefined;
  if (cause?.code !== "languages_skipped") {
    return null;
  }
  return { line: `${cause.line} ${cause.fix}`, ...(cause.action ? { fixOf: cause.action } : {}) };
}

/** The result line of a finished run: its summary, green or red, with Open Log when a log was written. */
function outcomeLine(ctx: TabContext, outcome: RunOutcome, done: string): ResultLine {
  const ref = outcome.log ? ctx.ref(outcome.log) : undefined;
  if (outcome.ok) {
    return { level: "ok", line: done || outcome.summary, ref };
  }
  return { level: "problem", line: outcome.summary, ref };
}

/**
 * The result line of a finished model run (translate, retranslate). The line carries its own cause button:
 * the run bar steps aside for it (resultInTab, ownFix). Fix (review): the frame drew that button only for
 * the screen's latest run, so an older row said "Ollama is not running" with nothing to press.
 */
function modelResult(ctx: TabContext, target: string, outcome: RunOutcome, done: string): void {
  const m = mem(ctx);
  // A paused run is shown by the screen's paused bar, which carries Resume: a line on the row would repeat
  // it, and a red one would call the owner's own pause a failure. The row's old line goes too.
  if (outcome.reason === "paused") {
    const results = { ...(m.results || {}) };
    delete results[target];
    m.results = results;
    ctx.refresh();
    return;
  }
  // Fix (review): a run that ended well but wrote nothing (every text held back, every write refused) showed
  // the green "done" sentence; its cause is the true outcome, at attention level.
  const line: StoredResult = outcome.ok && outcome.cause
    ? { ...outcomeLine(ctx, outcome, ""), level: "attention" }
    : outcomeLine(ctx, outcome, done);
  if (outcome.cause?.action) {
    line.fixOf = outcome.cause.action;
  }
  // Kept on the line itself, so any newer line for the target drops the marker with the old line.
  if (!outcome.ok && outcome.cause?.code === "ollama_not_running") {
    line.ollamaDown = { failedAt: outcome.endedAt ?? new Date().toISOString() };
  }
  setResult(ctx, target, line);
}

/**
 * The owner report (contacts): a language row's translate click that could not start said nothing. The home's table
 * (translate.ts) now puts why on that row with these two, under the row's own target, as Overview's actions do.
 */
export function tableRowLine(ctx: TabContext, locale: string, line: ResultLine): void {
  setResult(ctx, "lang:" + locale, line);
}

/** A one-language run that did not end well, as its row's result line (with the cause's own fix button). */
export function tableRowRun(ctx: TabContext, locale: string, outcome: RunOutcome): void {
  modelResult(ctx, "lang:" + locale, outcome, "");
}

/**
 * Add *text* after a target's result line, keeping its level and fix button. Used when one result line must say two
 * things that both happened: a one-language run that failed after the file's duplicate texts were removed says the
 * failure and the removal (Fix, hardening: the failure line replaced the removal line and its Undo). The text is kept
 * as the line's `extra`, so a line the draw rewrites (Ollama running again) still says it. When the target has no
 * line, the text becomes its line, at *level*. Setting the line drops the target's Undo; the caller offers it after.
 */
export function appendTargetLine(ctx: TabContext, target: string, text: string, level: ResultLine["level"]): void {
  const stored = mem(ctx).results?.[target];
  setResult(ctx, target, stored ? { ...stored, extra: stored.extra ? `${stored.extra} ${text}` : text } : { level, line: text });
}

/**
 * A target's result line as the screen gets it: the kept fix becomes a button with a fresh token. A line
 * blocked by a stopped Ollama says so once Ollama answers, and offers Run Again in place of Start Ollama.
 */
export function shownResult(ctx: TabContext, target: string): ResultLine | null {
  const stored = mem(ctx).results?.[target];
  if (!stored) {
    return null;
  }
  const { fixOf, ollamaDown, approval, extra, ...stated } = stored;
  // The second fact (appendTargetLine) follows whichever line is shown, so it is never lost.
  const line = extra ? { ...stated, line: `${stated.line} ${extra}` } : stated;
  // The Undo of the write this line reports, kept by the shared module under the same target.
  const undo = undoLine(ctx, target);
  // Fix (W10): a "not allowed" line outlived the Allow Changes click that cleared its cause. Derived on every draw,
  // never written back: once changes are allowed the line has nothing left to say, so it is not shown.
  if (approval && approvalState(ctx) === "ok_or_unknown") {
    return null;
  }
  // Derived on every draw, never written back: if Ollama stops again, the line offers Start Ollama again.
  if (ollamaDown && ollamaUpSince(ctx.check("engines"), ollamaDown.failedAt)) {
    const again = ctx.runAgain?.(target);
    // Fix (review): this line dropped the removal said after it and its Undo, once Ollama was back.
    const rerun = ctx.t("Ollama is running now. This run did not finish. Run it again.");
    return { ...(line.ref ? { ref: line.ref } : {}), level: "attention", line: extra ? `${rerun} ${extra}` : rerun,
      ...(again ? { action: again } : {}), ...(undo ? { undo } : {}) };
  }
  // The target is the card's own run slot, so a start from this button reports in the same card.
  const action = screenFix(fixOf, ctx, target);
  return { ...line, ...(action ? { action } : {}), ...(undo ? { undo } : {}) };
}

/** The language name for a tag, as the language table shows it (exported for the Translate tab's helper lines). */
export function languageName(ctx: TabContext, locale: string): string {
  return nameOf(ctx, locale);
}

/** The language name for a tag, from the check, else the settings, else the tag. */
function nameOf(ctx: TabContext, locale: string): string {
  const check = dataOf(ctx.check<ProjectCheck>("project"));
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  return check?.languages.find((l) => l.locale === locale)?.name || config?.names[locale] || locale;
}

/**
 * What an Add Top 10 / Top 20 Languages button would do now, read from the tool's own settings view (never from what a
 * screen sent): the project's listed languages decide the dedupe, `available` decides what can be added. Null until
 * the settings were read.
 */
export function topChoiceOf(ctx: TabContext, count: TopCount): TopLanguagesChoice | null {
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  if (!config) {
    return null;
  }
  return topLanguagesChoice(count, config.config.locales, config.available, new Map(Object.entries(config.names || {})
    .map(([tag, name]) => [tag.replace(/_/g, "-").toLowerCase(), name] as const)));
}

/** A list of names for a sentence ("German, French and Spanish" is left to the reader: commas only). */
function nameList(ctx: TabContext, locales: string[]): string {
  return locales.map((l) => nameOf(ctx, l)).join(", ");
}

/**
 * The language rows as they are shown now, or none when the project check has nothing to list (no result, a missing
 * prerequisite, no files, only English). W9: built without overviewState, because that also issues the approval
 * switch's one-click token, and the tabs that run this table (Translate, Problems) issue their own token under the
 * same key: building Overview's would replace theirs with data their confirm does not know.
 */
function rowsNow(ctx: TabContext): LanguageRow[] {
  const pre = ctx.check<PrereqData>("prereq");
  // A missing prerequisite wins, as in overviewState: nothing is listed until it is fixed.
  if (pre?.ok && pre.data && pre.data.state !== "ok") {
    return [];
  }
  const check = dataOf(ctx.check<ProjectCheck>("project"));
  // No files and only English have no language rows; the tab's own card says what to do.
  if (!check || check.state === "no_files" || check.state === "only_english") {
    return [];
  }
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  const review = reviewCounts(dataOf(ctx.check("review")));
  const bad = dataOf(ctx.check<OverviewHistory>("history"))?.bad || null;
  return languageRows(check, config, review, badCounts(bad), ctx);
}

/** The current row of a language, or null when the language is not shown (a stale click). */
function rowOf(ctx: TabContext, locale: unknown): LanguageRow | null {
  if (typeof locale !== "string") {
    return null;
  }
  return rowsNow(ctx).find((r) => r.locale === locale) || null;
}

/** The suggestion cards that apply now, built like rowsNow (no approval token is issued). */
function cardsNow(ctx: TabContext): SuggestionCard[] {
  const rows = rowsNow(ctx);
  return rows.length ? suggestionCards(rows, dataOf(ctx.check<OverviewHistory>("history"))?.bad || null, ctx) : [];
}

/**
 * W9: the language table of the Translate home, Overview's list moved under the Translate button (UX redesign 7.2).
 * `state` is "none" while the project check has nothing to list (no result yet, a missing prerequisite, no files,
 * only English: the home's own cards and steps say those), "failed" when the newest check failed (the last good rows,
 * if any, stay under the failure card), else "ok".
 */
export interface LanguageTableView {
  state: "none" | "ok" | "failed";
  checkedAt: string | null;
  error: OverviewState["error"];
  sort: SortOrder;
  /** The status filter; the rows are all sent and the screen hides the others, so its counts cover every row. */
  filter: StatusFilter;
  languages: LanguageRow[];
  change: OverviewState["change"];
  /** Which row the open question belongs to ("lang:de"), from this table's own actions. */
  confirmFor: string | null;
  busy: boolean;
  translation: boolean;
  approval: ApprovalState;
  outdated: OverviewState["outdated"];
}

/** The home's language table (W9), from the same rows Overview drew; no approval token is issued here (rowsNow). */
export function languageTableView(ctx: TabContext): LanguageTableView {
  const m = mem(ctx);
  const projectResult = ctx.check<ProjectCheck>("project");
  const check = dataOf(projectResult);
  const failed = !!projectResult && !projectResult.ok;
  const error = failed ? { line: projectResult!.error?.line || "", log: projectResult!.error?.log,
    logRef: projectResult!.error?.log ? ctx.ref(projectResult!.error.log) : undefined, cause: causeCard(ctx, projectResult!.error?.cause) } : null;
  const rows = rowsNow(ctx);
  const base: LanguageTableView = { state: "none", checkedAt: null, error: null, sort: m.sort || "name", filter: m.filter || "all",
    languages: [],
    change: null, confirmFor: m.confirmFor || null, busy: false, translation: ctx.translation, approval: approvalState(ctx),
    outdated: outdatedView(ctx) };
  // A failure is shown even with nothing good before it: the home says why the table is empty, with Check Again.
  if (!rows.length) {
    return failed ? { ...base, state: "failed", error } : base;
  }
  return { ...base, state: failed ? "failed" : "ok", error,
    checkedAt: failed ? projectResult!.lastGood?.at || null : projectResult!.at,
    languages: sortRows(rows, base.sort), change: check ? changeNote(check) : null };
}

/**
 * W9: the Repairs needed card on Problems (fix the safe ones by rule, then retranslate the rest with the engine, for
 * every language with wrong translations). Only that card: Few texts left became the home's Translate Only {language},
 * and Cleanup needed is Problems' own Remove Bad Translations.
 */
export function repairCards(ctx: TabContext): SuggestionCard[] {
  return cardsNow(ctx).filter((c) => c.id === "repairs");
}

/**
 * W9: Overview's parts that Setup > Languages draws beside the list and the files they are about: the settings notes
 * (with Add to Settings, Add All and Fix Literal Text), the tool's own folder line, and those cards' results.
 */
export function notesView(ctx: TabContext): Pick<OverviewState, "notes" | "hubRepo" | "notesResult" | "manifestText"> {
  const m = mem(ctx);
  const projectResult = ctx.check<ProjectCheck>("project");
  // A failed run's own notes are newer than the last good result's, so they win when it has them (as overviewState).
  const doc = projectResult && !projectResult.ok && projectResult.partial ? projectResult.partial : dataOf(projectResult);
  return { notes: notesOf(doc, ctx), hubRepo: hubRepoOf(doc, ctx), notesResult: shownResult(ctx, "notes"),
    manifestText: { plan: m.manifestPlan || null, result: m.results?.manifestText || null, stale: !!m.manifestStale } };
}

/**
 * W9: a context whose memory is a part of the calling tab's memory of its own (`key`), for a tab that runs one of
 * Overview's parts beside its own state: both keep fields like `busy` and `results`, which must not mix.
 */
export function partCtx(ctx: TabContext, key: string): TabContext {
  const own = ctx.memory as Record<string, Record<string, unknown> | undefined>;
  const part = own[key] ??= {};
  const inner = Object.create(ctx) as TabContext;
  // An own property, so the prototype's memory (the calling tab's) is shadowed, not changed.
  Object.defineProperty(inner, "memory", { value: part, enumerable: true });
  return inner;
}

/**
 * W9: Check Every Project on Reports' card: whether to draw it, and its outcome line. Drawn for everyone (gap 18):
 * the check only reads, so it is no longer a developer function. The field keeps its name for the screen.
 */
export function checkAllView(ctx: TabContext): { dev: boolean; result: ResultLine | null } {
  return { dev: true, result: shownResult(ctx, "dev") };
}

/** Ask the inline confirmation for a pending action, remembering which part of the tab asked. */
function ask(ctx: TabContext, pending: Pending, text: string, action: string): void {
  mem(ctx).confirmFor = pending.target;
  // Owner ruling: every question here keeps a backup (and Undo), so the button's click is the go-ahead. A direct
  // question asked outside an op handler (Run Again's re-ask) is still drawn as a card, which is acceptable.
  ctx.askConfirm({ text, action, data: pending, direct: true });
}

/** How many files an add-resources value names (one per line, blanks left out), for its result sentence. */
function resourceCount(value: string): number {
  return value.split("\n").filter((line) => line.trim()).length;
}

/** One count in a sentence, with the singular when it is one (vscode.l10n has no plural forms). */
function plural(ctx: TabContext, count: number, one: string, other: string, args: Record<string, string | number> = {}): string {
  return count === 1 ? ctx.t(one, { count, ...args }) : ctx.t(other, { count, ...args });
}

/** Run one CLI command for a target, with the busy mark on that target until it ends. */
async function runFor(ctx: TabContext, target: string, request: Parameters<TabContext["run"]>[0]): Promise<RunOutcome> {
  const m = mem(ctx);
  m.busy = [...(m.busy ?? []), target];
  ctx.refresh();
  try {
    return await ctx.run(request);
  } finally {
    // One mark per action: an action on another target stays marked until its own run ends.
    const at = m.busy.indexOf(target);
    m.busy = m.busy.filter((_, i) => i !== at);
  }
}

/**
 * True (with the reason shown beside the target) when the project may not be written. Checked again at
 * every write click: the approval can change after the buttons were drawn.
 */
function refused(ctx: TabContext, target: string): boolean {
  const state = approvalState(ctx);
  if (state === "ok_or_unknown") {
    return false;
  }
  // Fix (UI guide 7.11): a read-only project can never be allowed, so its line is a plain fact (neutral);
  // the "not approved yet" line stays yellow because Allow Changes clears it.
  // Marked as an approval line, so it clears itself once changes are allowed (W10, shownResult).
  setResult(ctx, target, { level: state === "read_only" ? "neutral" : "attention", line: approvalRefusal(ctx, state), approval: true });
  return true;
}

/** Write a repair selection file (repair --apply reads ids from a file, never from the command line). */
function selectFile(io: OverviewIo, ids: string[]): string {
  return io.writeTemp(`overview-repair-${Date.now()}-${Math.floor(Math.random() * 1e6)}.json`, JSON.stringify(ids));
}

/** Build the controller; `io` is replaced in tests. */
export function createOverview(io: OverviewIo = defaultIo): TabController {
  /** The project check data, or null (every action needs it). */
  const checkOf = (ctx: TabContext): ProjectCheck | null => dataOf(ctx.check<ProjectCheck>("project"));

  /** Preview the safe fixes for some languages and ask to write them; `then` retranslates the rest after. */
  async function previewRepairs(ctx: TabContext, target: string, locales: string[], then: boolean): Promise<void> {
    // A preview, then (safe fixes alone) the write on the same click: Stop on the preview keeps the write out (steps.ts).
    ctx = stepped(ctx);
    const check = checkOf(ctx);
    const args = ["repair", projectArg(check, ctx), "--preview", "--json", ...locales.flatMap((l) => ["--locale", l])];
    // resultInTab: this card's result line is the one place the outcome is said (see failedLine).
    // Fix: a preview that led to "nothing to do" kept no log, so its result had nothing to open.
    const outcome = await runFor(ctx, target, { label: ctx.t("Looking for safe fixes"), script: "translate", args, log: "always",
      resultInTab: true });
    const log = outcome.log ? { ref: ctx.ref(outcome.log) } : {};
    // Stopped while looking: nothing is written yet, and the line says so (the run bar shows only progress).
    if (outcome.reason === "cancel") {
      setResult(ctx, target, { level: "neutral", line: ctx.t("Repair stopped. Nothing was changed."), ...log });
      return;
    }
    const preview = outcome.json as RepairPreview | null;
    if (!outcome.ok || !preview || !Array.isArray(preview.repairs)) {
      // Only the preview ran, which writes nothing, so that can be said for certain.
      setResult(ctx, target, { ...failedLine(ctx, outcome), extra: ctx.t("Nothing was changed.") });
      return;
    }
    // A language whose file cannot be read was left out of the preview (owner report, contacts); the others go on.
    const skipped = skippedNotice(outcome);
    // Fix: suggestions a person must read first were written too. Only the fixes that need no check are written
    // here; a suggestion is written from its own Accept on its row (as Problems' Fix does).
    const ids = preview.repairs.filter((r) => !r.needs_review).map((r) => r.id);
    // Fix: the rest was the check's broken total minus the fixes, a guess. It is now counted from the preview.
    const counts = Object.values(splitCounts(preview));
    const toCheck = counts.reduce((sum, c) => sum + c.check, 0);
    // With the run's own list, the retranslate group is exactly what the run sends. Fix: the suggestions were added
    // to it, although `check` then holds only the suggestions the run does NOT send, so the question named too many.
    // An older tool sends no list: there the run takes the suggestion texts too. Null: the tool could not list them.
    const listed = Array.isArray(preview.retranslate);
    const rest = !listed && preview.retranslate_error ? null
      : counts.reduce((sum, c) => sum + (c.retranslate ?? 0) + (listed ? 0 : c.check), 0);
    // Retranslating needs the engine; with translation runs off only the safe fixes are offered. An unknown count
    // still offers it: the run itself picks the texts.
    const retranslate = then && (rest === null || rest > 0) && ctx.translation
      ? { args: ["run", projectArg(check, ctx), "--level", "failed", ...locales.flatMap((l) => ["--locale", l])] } : null;
    // Fix (owner report): every chosen language was skipped, so "No safe fixes found" would hide why: the skipped
    // language, its error and its fix button (Remove Duplicate Texts) are the answer.
    if (skipped && !ids.length) {
      setResult(ctx, target, { level: "problem", line: skipped.line, extra: ctx.t("Nothing was changed."), ...log,
        ...(skipped.fixOf ? { fixOf: skipped.fixOf } : {}) });
      return;
    }
    if (!ids.length && !retranslate) {
      // A no-op says that nothing changed, why, and what to do instead.
      // The sentence sends the person to Problems; the button opens it from this card (a pointer to another screen
      // without a way to get there was the defect), so no tab hunt is needed.
      setResult(ctx, target, { level: "attention", ...log, fixOf: { label: ctx.t("Open Problems"), tab: "problems" }, line: toCheck
        ? ctx.t("Nothing was changed. Each suggested fix for {languages} needs your check: use Accept on its row in [Problems](tab:problems).",
          { languages: nameList(ctx, locales) })
        : ctx.t("Nothing was changed. No rule can fix the wrong translations in {languages}. Edit them on the [Problems tab](tab:problems).",
          { languages: nameList(ctx, locales) }) });
      return;
    }
    const pending: Pending = { kind: "repair", target, ids, locales, then: retranslate };
    // Plan 6b: safe fixes alone are written by rules with a backup, and the result line offers Undo, so they
    // run on this click. Fix: they asked first although they can be taken back. A retranslation runs a
    // model, so it still asks (the click on the bar is the owner go-ahead).
    if (ids.length && !retranslate) {
      await confirmed(ctx, pending);
      return;
    }
    if (!ids.length) {
      // No number is made up when the tool could not count the texts.
      ask(ctx, pending, rest === null
        ? ctx.t("Retranslate the wrong translations in {languages} with the engine? A backup is kept.", { languages: nameList(ctx, locales) })
        : plural(ctx, rest, "Retranslate {count} wrong translation in {languages} with the engine? A backup is kept.",
          "Retranslate {count} wrong translations in {languages} with the engine? A backup is kept.", { languages: nameList(ctx, locales) }),
        rest === null ? ctx.t("Retranslate Texts") : ctx.t("Retranslate {count} Texts", { count: rest }));
      return;
    }
    const text = retranslate
      ? rest === null
        ? ctx.t("Write {fixes} safe fixes, then retranslate the other wrong translations in {languages} with the engine? A backup is kept.",
          { fixes: ids.length, languages: nameList(ctx, locales) })
        : ctx.t("Write {fixes} safe fixes, then retranslate {rest} other wrong translations in {languages} with the engine? A backup is kept.",
          { fixes: ids.length, rest, languages: nameList(ctx, locales) })
      : plural(ctx, ids.length, "Write {count} safe fix to {languages}? A backup is kept.",
        "Write {count} safe fixes to {languages}? A backup is kept.", { languages: nameList(ctx, locales) });
    ask(ctx, pending, text, retranslate ? ctx.t("Fix and Retranslate") : ctx.t("Write {count} Fixes", { count: ids.length }));
  }

  /** A language row's context-menu choice. */
  async function menu(ctx: TabContext, args: unknown): Promise<void> {
    const a = (args || {}) as { locale?: unknown; item?: unknown };
    const row = rowOf(ctx, a.locale);
    const item = a.item as MenuItem;
    // A menu opened before the approval was known can still send a write: say why it does not start.
    if (row && WRITE_ITEMS.includes(item) && refused(ctx, "lang:" + row.locale)) {
      return;
    }
    // A stale or forged choice (the row changed since the menu opened) does nothing but redraw.
    if (!row || !row.menu.includes(item)) {
      ctx.refresh();
      return;
    }
    const target = "lang:" + row.locale;
    const check = checkOf(ctx);
    const project = projectArg(check, ctx);
    if (row.off[item]) {
      // Nothing on this screen can turn translation runs on, so this is a neutral fact, not a warning.
      setResult(ctx, target, { level: "neutral", line: ctx.t("Translation runs are off in this build.") });
      return;
    }
    switch (item) {
      case "translate_missing":
        // Plain translating hands over to Translate with this language as the run's scope (UI plan 4.6).
        handOver(ctx, [row.locale]);
        return;
      case "repair":
        // Write Safe Fixes ends in repair --apply, which an outdated window may not run.
        if (outdatedRefused(ctx, target)) {
          return;
        }
        await previewRepairs(ctx, target, [row.locale], false);
        return;
      case "retranslate_broken":
        ask(ctx, { kind: "run", target, label: ctx.t("Retranslating {language}", { language: row.name }),
          args: ["run", project, "--locale", row.locale, "--level", "failed"], model: true, writes: true,
          done: ctx.t("{language}: the wrong translations were retranslated and checked.", { language: row.name }) },
        plural(ctx, row.broken, "Retranslate {count} wrong translation in {language} with the engine? A backup is kept.",
          "Retranslate {count} wrong translations in {language} with the engine? A backup is kept.", { language: row.name }),
        ctx.t("Retranslate {count} Texts", { count: row.broken }));
        return;
      case "cleanup_bad":
        await askCleanup(ctx, target);
        return;
      case "review_waiting":
        ctx.open?.("review", { locale: row.locale });
        return;
      case "show_problems":
        ctx.open?.("problems", { locale: row.locale });
        return;
      case "export_open":
        // The Status row writes the file, shows its path and imports it again, for one language as for all.
        ctx.open?.("status", { locale: row.locale, export: true });
        return;
      case "export":
        await exportLanguage(ctx, row, target);
        return;
      case "add_to_list":
        await change(ctx, target, "add-locale", row.locale);
        return;
      case "remove_language":
        // Fix (plan 6b and 9.8): this asked first, although it changes only the tool's copy of the settings (the
        // translation file stays on disk). The copy is backed up and the result line offers Undo instead.
        await change(ctx, target, "remove-locale", row.locale);
        return;
    }
  }

  /**
   * Remove the bad saved translations (the whole project: the command has no language choice), on this click.
   *
   * Fix (plan 6b and 9.8): it asked first, although only the tool's saved copy changes and the purge now journals
   * every value it removes (bad-translations.v1 `undo_id`). The result line offers Undo, which puts the values
   * back and leaves any saved translation that holds a newer value alone.
   */
  async function askCleanup(ctx: TabContext, target: string): Promise<void> {
    const bad = dataOf(ctx.check<OverviewHistory>("history"))?.bad || null;
    const count = bad?.found || 0;
    if (!count) {
      setResult(ctx, target, { level: "ok", line: ctx.t("No bad saved translations remain.") });
      return;
    }
    const folder = checkOf(ctx)?.project.folder || ctx.project?.folder || "";
    const outcome = await runFor(ctx, target, { label: ctx.t("Removing bad saved translations"), script: "translate",
      args: ["bad_translations", "--purge", "--project", folder, "--json"], log: "always", resultInTab: true });
    modelResult(ctx, target, outcome, plural(ctx, count, "{count} bad saved translation was removed in every language.",
      "{count} bad saved translations were removed in every language."));
    const undoId = (outcome.json as { undo_id?: unknown } | null)?.undo_id;
    // Offered after the line is set, since setting a line clears the target's older Undo.
    if (outcome.ok && typeof undoId === "string" && undoId) {
      offerUndo(ctx, target, { run: `bad-${undoId}`, project: folder, recheck: ["history"],
        command: ["bad_translations", "--undo", undoId, "--project", folder, "--json"],
        refusals: { already: ctx.t("These saved translations were already put back."),
          unknown: ctx.t("The record of this removal is gone, so Undo cannot put the translations back.") },
        text: ctx.t("The removed translations are kept, so they can be put back."),
        done: ctx.t("Undone: the removed saved translations are back, except any saved again since.") });
      ctx.refresh();
    }
    ctx.requestCheck("history", "action finished");
  }

  /** Export one language's report into the project's reports folder (choice C7). */
  async function exportLanguage(ctx: TabContext, row: LanguageRow, target: string): Promise<void> {
    const check = checkOf(ctx);
    const folder = check?.project.folder || ctx.project?.folder || "";
    const outcome = await runFor(ctx, target, { label: ctx.t("Exporting {language}", { language: row.name }), script: "translate",
      args: ["report", "--out", path.join(folder, "reports"), "--projects", check?.project.name || "", "--locales", row.locale,
        "--format", "html"], log: "always",
      // The card's own result line says how the export ended; the run bar repeated the same sentence (bugs: run failure causes).
      resultInTab: true });
    setResult(ctx, target, outcomeLine(ctx, outcome, ctx.t("{language}: the report was saved in the reports folder.", { language: row.name })));
  }

  /** One settings change in the tool's copy; the save bar then offers to write it into the project. */
  async function change(ctx: TabContext, target: string, op: string, value: string): Promise<void> {
    const folder = ctx.project?.folder || checkOf(ctx)?.project.folder || "";
    // `item` names the change in the summary after Stop of Add All (steps.ts).
    const outcome = await runFor(ctx, target, { label: ctx.t("Changing the project's languages"), script: "translate",
      args: ["projconf", folder, "change", "--op", op, "--value", value, "--json"], log: "onFailure", item: { id: value, name: value } });
    const doc = outcome.json as ProjectConfigChange | null;
    if (outcome.reason === "cancel") {
      // Stopped: the run bar in this card says so; a red "Stopped." line under it repeated it. An older line
      // would read as this click's answer, so it goes too.
      const results = { ...(mem(ctx).results || {}) };
      delete results[target];
      mem(ctx).results = results;
    } else if (doc && doc.refused && doc.refused.length) {
      setResult(ctx, target, { level: "problem", line: doc.refused[0].reason });
    } else if (!outcome.ok) {
      setResult(ctx, target, outcomeLine(ctx, outcome, ""));
    } else {
      const words: Record<string, string> = {
        "add-locale": ctx.t("{language} was added. Save to the project to keep it.", { language: nameOf(ctx, value) }),
        "remove-locale": ctx.t("{language} was removed. Save to the project to keep it.", { language: nameOf(ctx, value) }),
        // Add Top 10 / Top 20: one change for the whole list, so the line names the count and every language added.
        // Fix: one language read "Added 1: German. Save ... keep them." (plural). Two direct t() calls, as add-resources does.
        "add-locales": (() => {
          const languages = value.split("\n").filter(Boolean).map((l) => nameOf(ctx, l)).join(", ");
          return resourceCount(value) === 1
            ? ctx.t("Added {count}: {languages}. Save to the project to keep it.", { count: 1, languages })
            : ctx.t("Added {count}: {languages}. Save to the project to keep them.", { count: resourceCount(value), languages });
        })(),
        // The files that left the list are named: a second English set never goes without a word.
        "set-source": doc?.removed?.length
          ? ctx.t("The English file is now {file}. Taken off the settings list: {removed}. Save to the project to keep it.", { file: value, removed: doc.removed.join(", ") })
          : ctx.t("The English file is now {file}. Save to the project to keep it.", { file: value }),
        "add-resource": ctx.t("{file} was added to the settings. Save to the project to keep it, then translate to create its missing language files.", { file: value }),
        // Add All's one change (one file per line). Two direct t() calls, so npm run l10n finds both sentences.
        "add-resources": resourceCount(value) === 1
          ? ctx.t("{count} file was added to the settings. Save to the project to keep it, then translate to create its missing language files.", { count: 1 })
          : ctx.t("{count} files were added to the settings. Save to the project to keep them, then translate to create their missing language files.", { count: resourceCount(value) }),
      };
      setResult(ctx, target, { level: "ok", line: words[op] || ctx.t("Changed. Save to the project to keep it.") });
      // An undoable change (Remove Language) names its backup run: the line offers Undo of exactly that change,
      // which puts the tool's copy back. Offered after the line, since a new line clears the target's Undo.
      if (typeof doc?.backup_run === "string" && doc.backup_run) {
        // Each undoable change names what Undo brings back: the language (Remove Language), or the files left out
        // of the settings again (Add to Settings and Add All, plan 9.8).
        const resources = op === "add-resource" || op === "add-resources";
        // toolCopyOnly: the change wrote only the tool's settings copy (no approval asked), so its Undo asks none.
        offerUndo(ctx, target, { run: doc.backup_run, project: projectArg(checkOf(ctx), ctx), recheck: ["projconf", "project"],
          toolCopyOnly: true,
          text: resources || op === "set-source" ? ctx.t("The settings before this change are kept as a backup.")
            : ctx.t("The language list before this change is kept as a backup."),
          // Fix: add-locales fell into the Remove Language wording ("is back in the project's languages"), which is the
          // opposite of what Undo does for an add: it takes the added languages out again.
          done: op === "set-source" ? ctx.t("Undone: the English file list is as it was.")
            : resources ? ctx.t("Undone: the files are left out of the settings again.")
            : op === "add-locales" ? (resourceCount(value) === 1 ? ctx.t("Undone: the added language is removed again.")
              : ctx.t("Undone: the added languages are removed again."))
            : ctx.t("Undone: {language} is back in the project's languages.", { language: nameOf(ctx, value) }) });
        ctx.refresh();
      }
    }
    // The settings view (and the save bar with it) and the counts follow the change.
    ctx.requestCheck("projconf", "settings changed");
    ctx.requestCheck("project", "settings changed");
  }

  /** A suggestion card's button. */
  async function card(ctx: TabContext, args: unknown): Promise<void> {
    const id = (args as { id?: unknown } | null)?.id;
    // W9: read without overviewState, so the calling tab's approval token is left alone (rowsNow).
    const shown = cardsNow(ctx).find((c) => c.id === id);
    if (!shown) {
      ctx.refresh();
      return;
    }
    const target = "card:" + shown.id;
    // Only the repairs card writes the project from here (cleanup writes the tool's copy; finish hands over).
    if (shown.id === "repairs" && (refused(ctx, target) || outdatedRefused(ctx, target))) {
      return;
    }
    // A finish card drawn before the project was known to be read-only: say why nothing opens.
    if (shown.id === "finish" && shown.blocked && refused(ctx, target)) {
      return;
    }
    // "fix": the card's Fix Texts, which writes the rule fixes and runs no model; otherwise the retranslation too.
    const fixOnly = (args as { act?: unknown } | null)?.act === "fix";
    // Translation runs being off does not hold a fix by rule.
    if (shown.off && !(shown.id === "repairs" && fixOnly)) {
      // Neutral for the same reason: no control here can clear it (UI guide 7.11).
      setResult(ctx, target, { level: "neutral", line: ctx.t("Translation runs are off in this build.") });
      return;
    }
    // Fix (W10): the home's per-language Write Safe Fixes and Retranslate moved into this card on Problems (W9), which
    // acted on every language. A click from a card narrowed to one language names it, and only that language is
    // repaired. A named language the card no longer lists (stale or forged) does nothing but redraw: falling back to
    // every language would write more than the click asked for.
    const asked = (args as { locale?: unknown } | null)?.locale;
    if (asked !== undefined && !(typeof asked === "string" && shown.languages.some((l) => l.locale === asked))) {
      ctx.refresh();
      return;
    }
    const locales = typeof asked === "string" ? [asked] : shown.languages.map((l) => l.locale);
    if (shown.id === "finish") {
      // Plain translating hands over to Translate (UI plan 4.6); nothing runs from this card.
      handOver(ctx, locales);
    } else if (shown.id === "repairs") {
      await previewRepairs(ctx, target, locales, !fixOnly);
    } else {
      await askCleanup(ctx, target);
    }
  }

  /**
   * The Save to Project bar's button: the write runs on this click.
   *
   * Fix (plan 6b and 9.8): it asked first because the save kept no backup. The save now copies the settings file,
   * the tool's copy it removes and (when it marks texts outdated) the level history before it writes, names that
   * run (`backup_run`), and the result line offers Undo, so the bar's own list of changes is the preview.
   */
  async function askSave(ctx: TabContext): Promise<void> {
    // Saving writes the project's settings file.
    if (refused(ctx, "save")) {
      return;
    }
    const config = dataOf(ctx.check<ProjectConfig>("projconf"));
    const diff = config?.save_preview?.diff || [];
    if (!diff.length) {
      setResult(ctx, "save", { level: "ok", line: ctx.t("The project's settings file is already up to date.") });
      return;
    }
    await confirmed(ctx, { kind: "save", target: "save" });
    ctx.refresh();
  }

  /** The manifest files the tool reports as left out of the settings (the only files Add All may name). */
  function leftOut(ctx: TabContext): string[] {
    return (dataOf(ctx.check<ProjectConfig>("projconf"))?.detected.unlisted || []).map((u) => u.file);
  }

  /**
   * Add All: every left-out file goes into the tool's settings copy on this click, in one change with Undo. The list
   * comes from the tool's own detection and is read at the click, never from the screen, so a stale or forged button
   * cannot add a file the tool did not report. One file is the per-file button's job, so fewer than two ends here
   * with a plain line (the click is never silent).
   *
   * Fix (plan 6b and 9.8): it asked first in an inline bar and then ran one change per file, so no single backup
   * covered it. `add-resources` adds every file in one change that backs up the tool's copy first, and the line
   * offers Undo of exactly that change. Only the tool's copy changes; Save to Project still writes the project.
   */
  async function askAddAll(ctx: TabContext): Promise<void> {
    const files = leftOut(ctx);
    if (files.length < 2) {
      setResult(ctx, "notes", { level: "neutral", line: ctx.t("Fewer than two files are left out of the settings. Use Add to Settings on the file.") });
      return;
    }
    await change(ctx, "notes", "add-resources", files.join("\n"));
  }

  /**
   * Fix Literal Text, step one: ask the tool what it would change (read only) and keep the plan. The card then
   * draws the package.json and package.nls.json lines inline, with the button that writes them. Nothing is
   * written here, so it needs no approval; the click's outcome is the plan appearing in the card, or a line
   * saying why there is none (never silent).
   */
  async function previewManifestText(ctx: TabContext): Promise<void> {
    const m = mem(ctx);
    // An older plan or result would read as the answer to this click.
    m.manifestPlan = null;
    m.manifestStale = false;
    if (m.results?.manifestText) {
      const next = { ...m.results };
      delete next.manifestText;
      m.results = next;
    }
    const folder = ctx.project?.folder || checkOf(ctx)?.project.folder || "";
    const outcome = await runFor(ctx, "manifestText", { label: ctx.t("Reading the texts in package.json"), script: "translate",
      args: ["projconf", folder, "manifest-text", "--preview", "--json"], log: "onFailure",
      // The result line below says a failure; the run bar repeated it (resultInTab: the bar steps aside once the run ends).
      resultInTab: true });
    const doc = outcome.json as ManifestTextPlan | null;
    if (!doc || !Array.isArray(doc.changes)) {
      setResult(ctx, "manifestText", outcomeLine(ctx, outcome, ""));
      return;
    }
    if (!doc.changes.length) {
      // Every text was left as it is (damaged files or an ambiguous line): the card's own fix sentence still says what to edit by hand.
      setResult(ctx, "manifestText", { level: "neutral", line: doc.skipped.length
        ? ctx.t("None of the texts can be moved without guessing. Edit them by hand as [described above](here:prev).")
        : ctx.t("No text in package.json still needs moving. The notes refresh by themselves.") });
      // Fix: the line asked to "Check again", a button that does not exist; the stale note is rechecked here.
      if (!doc.skipped.length) {
        ctx.requestCheck("project", "no literal manifest text left");
      }
      return;
    }
    m.manifestPlan = doc;
    ctx.refresh();
  }

  /**
   * Fix Literal Text, step two: write the previewed plan. The button that calls this is the inline confirmation,
   * named for the act and drawn beside the diff. The write goes through the same gate as Save to Project (the
   * project's approval, checked again here and again by the tool) and sends the preview's digest, so only the
   * plan the owner saw can be written; files that changed since then are refused and the plan is dropped.
   */
  async function writeManifestText(ctx: TabContext): Promise<void> {
    const m = mem(ctx);
    const plan = m.manifestPlan;
    if (!plan) {
      // A stale click (the plan was cancelled or written): the redraw shows the card as it is now.
      ctx.refresh();
      return;
    }
    if (refused(ctx, "manifestText")) {
      return;
    }
    // The tool refuses a write with no digest; a plan without one is never sent, it is dropped the same way as a
    // stale plan, so the card offers Preview Again instead of a button that could only fail.
    if (!plan.digest) {
      m.manifestPlan = null;
      m.manifestStale = true;
      setResult(ctx, "manifestText", { level: "problem", line: ctx.t("This preview cannot be checked before writing. Preview again.") });
      return;
    }
    const folder = ctx.project?.folder || checkOf(ctx)?.project.folder || "";
    const outcome = await runFor(ctx, "manifestText", { label: ctx.t("Moving the texts into package.nls.json"), script: "translate",
      args: ["projconf", folder, "manifest-text", "--apply", "--expect", plan.digest, "--json"],
      // Writes package.json and the English package.nls.json only: no language's translation file.
      writesProject: true, writesLocales: [], log: "always",
      // The result line below is the one place the outcome is said.
      resultInTab: true });
    const doc = outcome.json as ManifestTextPlan | null;
    if (doc && doc.refused && doc.refused.length) {
      // The files changed since the preview, or the tool got no digest: that plan is stale, so it is dropped
      // and the card's button becomes Preview Again.
      if (doc.refused[0].reason_key === "projconf.refused.changed" || doc.refused[0].reason_key === "projconf.refused.no_digest") {
        m.manifestPlan = null;
        m.manifestStale = true;
      }
      setResult(ctx, "manifestText", { level: "problem", line: doc.refused[0].reason });
    } else if (doc && doc.written && doc.written.length) {
      m.manifestPlan = null;
      const count = plan.keys.length;
      setResult(ctx, "manifestText", { level: "ok", line: count === 1
        // Both sentences are direct t() calls so npm run l10n puts them in the bundle (a plural() helper's texts are not found).
        // Fix: "Check again" named no button; the check below reruns by itself.
        ? ctx.t("{count} text now points at package.nls.json. The notes refresh by themselves.", { count })
        : ctx.t("{count} texts now point at package.nls.json. The notes refresh by themselves.", { count }),
      ref: ctx.ref(path.join(folder, doc.written[doc.written.length - 1])) });
      // The notes come from the project check, so it runs again and the fixed note goes away by itself.
      ctx.requestCheck("project", "manifest texts written");
    } else {
      setResult(ctx, "manifestText", outcomeLine(ctx, outcome, ctx.t("Nothing needed writing.")));
    }
  }

  /** "Choose Translation File": VS Code's picker, only on that click; the choice becomes the English file. */
  async function pickSource(ctx: TabContext): Promise<void> {
    const folder = ctx.project?.folder;
    if (!folder || !ctx.pickFile) {
      // A host without a picker cannot be fixed from here, so the line is a neutral fact (UI guide 7.11).
      setResult(ctx, "general", { level: "neutral", line: ctx.t("The file picker is not available here.") });
      return;
    }
    const chosen = await ctx.pickFile({ title: ctx.t("Choose the English translation file"), action: ctx.t("Use This File"),
      filters: { [ctx.t("Translation files")]: ["arb", "json"] }, folder });
    if (!chosen) {
      // Cancelled: the click still ends in something visible (the busy look ends with the redraw).
      ctx.refresh();
      return;
    }
    const rel = path.relative(folder, chosen);
    // A file outside the project cannot be the project's English file.
    if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) {
      setResult(ctx, "general", { level: "problem", line: ctx.t("Choose a file inside the project folder.") });
      return;
    }
    await change(ctx, "general", "set-source", rel.split(path.sep).join("/"));
  }

  /**
   * Check every project this PC has checked (slow, so it stays a click; read only). The result is said in
   * the card beside the button. Fix: `scan` also exits 0 when it chose no project, and the screen
   * said "Every project was checked."; the tool's notice now gives the true line and the button that clears it.
   */
  async function checkAll(ctx: TabContext): Promise<void> {
    // The line below says the outcome and draws the cause's button, so the run bar steps aside when it ends.
    const outcome = await runFor(ctx, "dev", { label: ctx.t("Checking every project"), script: "translate", args: ["scan"], log: "always",
      resultInTab: true, ownFix: true });
    // modelResult words a run that ended well with a notice as attention, with the notice's fix on the line.
    modelResult(ctx, "dev", outcome, ctx.t("Every project was checked."));
    ctx.requestCheck("history", "every project checked");
  }

  /** The primary button: opens the place where the named work is done, with the filter it names. */
  function primary(ctx: TabContext): void {
    // Not drawn by any tab since W9 (the home has its own Translate button); kept for a stale op from an old screen.
    const p = overviewState(ctx).primary;
    const links: Record<string, [TabId, unknown]> = {
      fix_broken: ["problems", { severity: "broken" }],
      translate_missing: ["translate", null],
      review_waiting: ["review", null],
      show_warnings: ["problems", { severity: "warning" }],
      // Fix: this opened Reports, which has no commit check any more; it lives on Translate > Finish.
      commit_check: ["finish", null],
    };
    const link = p ? links[p.kind] : null;
    if (!link || !ctx.open) {
      ctx.refresh();
      return;
    }
    ctx.open(link[0], link[1] ?? undefined);
  }

  /**
   * Hand plain translating over to Translate (UI plan 4.6): one language arrives as that run's only
   * language (Translate's focus); several (the Few texts left card) open Translate as it is, since its
   * hand-over takes one language. Nothing starts here, so the go-ahead and the approval stay with Translate.
   */
  function handOver(ctx: TabContext, locales: string[]): void {
    if (!ctx.open) {
      // A host without tab switching: the redraw ends the busy look, so the click is not left hanging.
      ctx.refresh();
      return;
    }
    ctx.open("translate", locales.length === 1 ? { locale: locales[0] } : undefined);
  }

  /**
   * The line of a click that found its work already done. Written without setResult, which drops the card's Undo:
   * a click that did nothing must not take away the way back from an earlier write.
   */
  function sayStale(ctx: TabContext, locale: unknown, line: string): void {
    if (typeof locale === "string") {
      const m = mem(ctx);
      m.results = { ...(m.results || {}), ["lang:" + locale]: { level: "neutral", line } };
    }
    ctx.refresh();
  }

  /** A language row's Translate {n} Texts: opens Translate with only that language (UI plan 4.6). */
  function translateLanguage(ctx: TabContext, args: unknown): void {
    const row = rowOf(ctx, (args as { locale?: unknown } | null)?.locale);
    // A stale click (the texts were translated since, or the row is gone) says so in the row's card.
    if (!row || !row.missing || !row.menu.includes("translate_missing")) {
      sayStale(ctx, (args as { locale?: unknown } | null)?.locale, ctx.t("Already translated. The list is updated."));
      return;
    }
    if (row.off.translate_missing) {
      // Nothing on this screen can turn translation runs on, so this is a neutral fact, not a warning.
      setResult(ctx, "lang:" + row.locale, { level: "neutral", line: ctx.t("Translation runs are off in this build.") });
      return;
    }
    handOver(ctx, [row.locale]);
  }

  /** The "Repair N Texts" button of a language row: safe fixes first, then the engine for the rest. */
  async function repairLanguage(ctx: TabContext, args: unknown): Promise<void> {
    const row = rowOf(ctx, (args as { locale?: unknown } | null)?.locale);
    // A click drawn before the approval changed, or before this window went out of date, says why nothing starts.
    if (row && (refused(ctx, "lang:" + row.locale) || outdatedRefused(ctx, "lang:" + row.locale))) {
      return;
    }
    // A stale click (nothing left to repair) says so in the row's card.
    if (!row || !row.broken) {
      sayStale(ctx, (args as { locale?: unknown } | null)?.locale, ctx.t("Already repaired. The list is updated."));
      return;
    }
    // Only this row's own action holds it back (its spinner says so); another row's joins the Activity queue.
    if (mem(ctx).busy?.includes("lang:" + row.locale)) {
      ctx.refresh();
      return;
    }
    await previewRepairs(ctx, "lang:" + row.locale, [row.locale], true);
  }

  /**
   * Open Problems on one language, and on one cause or severity when the clicked count named it, so
   * the texts behind a number are one click away. Only values the row itself shows are passed on.
   */
  function showProblems(ctx: TabContext, args: unknown): void {
    const a = (args || {}) as { locale?: unknown; severity?: unknown; kind?: unknown; next?: unknown };
    // The Only English card's unused line opens Problems on the unused texts.
    if (a.severity === "unused") {
      ctx.open?.("problems", { severity: "unused" });
      return;
    }
    if (typeof a.locale !== "string") {
      ctx.open?.("problems", undefined);
      return;
    }
    const filter: { locale: string; severity?: string; kind?: string; next?: string } = { locale: a.locale };
    // All that is left of the language, or the texts no run takes: broken and missing ones alike.
    if (a.next === "by_hand" || a.next === "left") {
      ctx.open?.("problems", { ...filter, next: a.next });
      return;
    }
    // Merge of main's reason lines and fix/broken's cause buttons: "missing" stays a filter too, so a
    // row's untranslated texts can still be opened by severity, as main's Show Missing Texts did.
    if (a.severity === "broken" || a.severity === "warning" || a.severity === "missing") {
      filter.severity = a.severity;
      // A kind is passed only when this language really has that reason at that severity.
      if (rowOf(ctx, a.locale)?.reasons.some((c) => c.severity === a.severity && c.kind === a.kind)) {
        filter.kind = a.kind as string;
      }
    }
    ctx.open?.("problems", filter);
  }

  /** The question that repeats only the retranslation of a blocked "fix and retranslate". */
  function retranslateRequest(ctx: TabContext, pending: Extract<Pending, { kind: "repair" }>): ConfirmRequest {
    // The languages are named: the question is asked long after the click that chose them.
    return { text: ctx.t("Retranslate the wrong translations in {languages} with the engine? A backup is kept.",
      { languages: nameList(ctx, pending.locales) }),
      action: ctx.t("Retranslate Wrong Translations"), data: pending };
  }

  /** Run a confirmed action. */
  async function confirmed(ctx: TabContext, pending: Pending): Promise<void> {
    // Safe fixes then the retranslation: one action, so Stop on the fixes starts no model run (steps.ts).
    ctx = stepped(ctx);
    const m = mem(ctx);
    m.confirmFor = null;
    const check = checkOf(ctx);
    if (pending.kind === "approval") {
      // An older result line under the button would read as the answer to this click.
      delete m.results?.approval;
      const result = await changeApproval(ctx, pending.name, pending.allow, (request) => runFor(ctx, pending.target, request));
      if (result.ok) {
        // Success says nothing extra: the approval row itself already reads "allowed" (or the Allow Changes
        // button is back), so a green "Changes to X are allowed" box repeated it (one fact, once). Only
        // a refusal gets a result line, because it names what to do.
        mem(ctx).results = { ...(mem(ctx).results || {}) };
        delete mem(ctx).results?.[pending.target];
        ctx.refresh();
      } else {
        setResult(ctx, pending.target, { level: "problem", line: result.line, ref: result.log ? ctx.ref(result.log) : undefined });
      }
      // The settings view carries the approval too (the save bar's refused line).
      ctx.requestCheck("projconf", pending.allow ? "changes allowed" : "changes disallowed");
      return;
    }
    // Checked again at the click: the confirm bar may have been open while the approval changed.
    const writes = pending.kind === "repair" || pending.kind === "save" || (pending.kind === "run" && pending.writes);
    if (writes && refused(ctx, pending.target)) {
      return;
    }
    if (pending.kind === "run") {
      // Fix (owner screenshot): the run bar and the result line both said "Ollama is not running" in the same
      // row, one fact twice. The result line is the one place the outcome is said (resultInTab), with the
      // cause's button on that line (ownFix).
      // A writing run here is a translation run, which names its languages with --locale.
      const base = { label: pending.label, script: "translate" as const, args: pending.args, ownerGo: pending.model,
        repeat: "confirm" as const, log: "always" as const, resultInTab: true, ownFix: true };
      const outcome = await runFor(ctx, pending.target, pending.writes
        ? { ...base, writesProject: true, writesLocales: "args" } : base);
      modelResult(ctx, pending.target, outcome, pending.done);
      if (pending.after) {
        ctx.requestCheck(pending.after, "action finished");
      }
      return;
    }
    if (pending.kind === "repair") {
      if (pending.ids.length) {
        const file = selectFile(io, pending.ids);
        const outcome = await runFor(ctx, pending.target, { label: ctx.t("Writing safe fixes"), script: "translate",
          args: ["repair", projectArg(check, ctx), "--apply", "--select", file, "--json"], writesProject: true, log: "always",
          // The command line names a fix file, not languages; the rows of these languages say a run is on.
          writesLocales: pending.locales,
          // The result line below says the outcome once, with its button (see failedLine).
          resultInTab: true });
        // The app's own files are now behind these translation files until the project's update step runs. Said before
        // any early return. Fix: a repair that wrote and was then stopped or failed part-way was never recorded.
        if (applyMayHaveWritten(outcome)) {
          recordRepairWrite(ctx, outcome.endedAt);
        }
        // Stopped during the fixes: the retranslation cannot start any more (stepped). No fix count from a run that
        // did not finish is drawn. Fix: the line was removed, so a stopped repair left no outcome and no log.
        if (stoppedIn(ctx)) {
          setResult(ctx, pending.target, { level: "neutral", line: ctx.t("Repair stopped before it finished. The list shows what is still broken."),
            ...(outcome.log ? { ref: ctx.ref(outcome.log) } : {}) });
          ctx.requestCheck("project", "repair stopped");
          return;
        }
        const applied = outcome.json as RepairApply | null;
        const written = Array.isArray(applied?.written) ? applied!.written.length : 0;
        const refused = Array.isArray(applied?.refused) ? applied!.refused.length : 0;
        // A refused write turns the line red with the first reason; the rest that were written still count.
        if (!outcome.ok && !applied) {
          setResult(ctx, pending.target, failedLine(ctx, outcome));
          return;
        }
        // Languages this apply could not read were left alone; the line says so with their fix (owner report).
        const skippedApply = skippedNotice(outcome);
        // Fix: one written fix read "1 safe fixes written". The singular is its own whole sentence so
        // each stays translatable; both are direct t() calls so npm run l10n puts them in the bundle.
        // refused[0] exists only when something was refused, so the reason is read behind that check.
        const refusedArgs = { written, refused,
          reason: refused ? (applied!.refused[0] as unknown as { reason?: string }).reason || "" : "" };
        // Fix: a run that wrote nothing read "0 safe fixes written". A no-op says nothing changed, and why.
        const nothing = !written && !fixedFromRows((applied as { duplicates_fixed?: unknown } | null)?.duplicates_fixed).length;
        const line = nothing
          ? (refused ? ctx.t("Nothing was changed. {refused} refused: {reason}", refusedArgs)
            : ctx.t("Nothing was changed. The texts no longer need these fixes."))
          : refused
          ? (written === 1
            ? ctx.t("{written} safe fix written, {refused} refused: {reason}", refusedArgs)
            : ctx.t("{written} safe fixes written, {refused} refused: {reason}", refusedArgs))
          // Fix (style guide 7.12): "A backup is kept." here repeated the Undo line drawn right under it ("The texts
          // before the fixes are kept as a backup."), so the result line states the count only. Direct t() calls,
          // so npm run l10n puts both sentences in the bundle.
          : written === 1 ? ctx.t("{count} safe fix written.", { count: written }) : ctx.t("{count} safe fixes written.", { count: written });
        // The fixes kept a backup (repair-apply.v1 backup, whose folder name is the run): the line offers Undo of
        // exactly that run, as Problems' Fix does. Nothing written, or no backup named: nothing to take back.
        const backup = typeof applied?.backup === "string" && applied.backup ? fileName(applied.backup) : null;
        // Owner decision: a language file with duplicate texts was fixed before repairing (backup kept), not skipped.
        // Each fix is said in this line, and the Undo below takes it back with the fixes.
        const fixedFiles = fixedFromRows((applied as { duplicates_fixed?: unknown } | null)?.duplicates_fixed);
        const fixedText = fixedFiles.map((f) => fixedLine(ctx.t, f, "next")).join(" ");
        const said = [line, fixedText, skippedApply?.line || ""].filter(Boolean).join(" ");
        setResult(ctx, pending.target, { level: refused ? "problem" : skippedApply ? "attention" : nothing ? "neutral" : "ok",
          line: said, ref: outcome.log ? ctx.ref(outcome.log) : undefined,
          // Fix (UI guide 7.11): a partly refused write named a reason and no next act; Problems lists the texts.
          // A skipped language's fix (Remove Duplicate Texts) is the button otherwise: one button per line.
          ...(refused ? { fixOf: { label: ctx.t("Open Problems"), tab: "problems" as const } }
            : skippedApply?.fixOf ? { fixOf: skippedApply.fixOf } : {}) });
        // Offered after the line is set, since setting a line clears the target's older Undo.
        // The duplicate fixes ran first, so Undo takes the repair back first, then each fix, newest first.
        const fixRuns = fixedFiles.map((f) => f.run).filter((r): r is string => !!r).reverse();
        const runs = [...(written && backup ? [backup] : []), ...fixRuns];
        if (runs.length) {
          offerUndo(ctx, pending.target, { run: runs[0], project: projectArg(check, ctx), recheck: ["project"],
            // Undo writes the fixed languages' translation files back (the repaired ones and the de-duplicated ones).
            locales: [...new Set([...pending.locales, ...fixedFiles.map((f) => f.locale)])],
            // More than one backup run: Undo This Run takes every part back (undo.ts parts).
            ...(runs.length > 1 ? { parts: runs } : {}),
            text: ctx.t("The texts before the fixes are kept as a backup."),
            done: ctx.t("Undone: the fixed texts are back as they were before.") });
          ctx.refresh();
        }
        // The retranslation runs only when every fix went in, so a refusal is never buried under a model run.
        if (refused) {
          return;
        }
      }
      if (pending.then) {
        // After safe fixes this is the second run of the click: Run Again repeats the retranslation alone,
        // since the fixes are already written. Without them it is the click's own run.
        const repeat: Repeat = pending.ids.length ? retranslateRequest(ctx, { ...pending, ids: [] }) : "confirm";
        const outcome = await runFor(ctx, pending.target, { label: ctx.t("Retranslating wrong translations"), script: "translate",
          args: pending.then.args, ownerGo: true, repeat, log: "always", resultInTab: true, ownFix: true,
          // The retranslation is a translation run over the repaired languages (its --locale values).
          writesProject: true, writesLocales: "args" });
        // A retranslation that wrote texts leaves the app behind too. Fix: only a clean success counted, so a stopped,
        // paused or failed run (count unknown) and one that skipped a language wrote without the warning; and a run
        // that ended well with no text written (the tool says so: wroteNothing) must not raise it.
        if (mayHaveWritten(outcome) && !outcome.wroteNothing) {
          recordRepairWrite(ctx, outcome.endedAt);
        }
        // The same single result line and in-place Start Ollama as a translation run (modelResult).
        modelResult(ctx, pending.target, outcome, ctx.t("The wrong translations were fixed and retranslated."));
      }
      return;
    }
    if (pending.kind === "remove") {
      await change(ctx, pending.target, "remove-locale", pending.locale);
      return;
    }
    // Save to Project: the write needs the project's approval; a refusal says why on the bar.
    const folder = ctx.project?.folder || check?.project.folder || "";
    // A new save replaces the line's Undo: the newest write is the one to take back.
    clearUndo(ctx, "save");
    const outcome = await runFor(ctx, "save", { label: ctx.t("Saving the project's settings"), script: "translate",
      args: ["projconf", folder, "save", "--apply", "--json"],
      // Writes the project's settings file, not a translation file.
      writesProject: true, writesLocales: [], log: "always",
      // The result line below is the one place the outcome is said; the bar repeated its failure sentence.
      resultInTab: true });
    const doc = outcome.json as ProjectConfigSave | null;
    if (doc && doc.refused && doc.refused.length) {
      setResult(ctx, "save", { level: "problem", line: doc.refused[0].reason });
    } else if (doc?.written) {
      setResult(ctx, "save", { level: "ok", line: ctx.t("Saved to {file}.", { file: doc.written }), ref: ctx.ref(path.join(folder, doc.written)) });
      // The save kept a backup (project-config-save.v1 backup_run): the line offers Undo of exactly that run, which
      // puts the old settings file and the tool's copy back. Offered after the line, since a new line clears it.
      if (typeof doc.backup_run === "string" && doc.backup_run) {
        offerUndo(ctx, "save", { run: doc.backup_run, project: projectArg(check, ctx), recheck: ["projconf", "project"],
          text: ctx.t("The settings before this save are kept as a backup."),
          done: ctx.t("Undone: the project's settings file and the unsaved changes are back as they were before the save.") });
        ctx.refresh();
      }
    } else {
      setResult(ctx, "save", outcomeLine(ctx, outcome, ctx.t("Nothing needed saving.")));
    }
    ctx.requestCheck("projconf", "settings saved");
  }

  return {
    // W9: not a registered tab. The id and section are the home's, whose language table this controller runs; the
    // other tabs (Problems, Languages, Reports) call handle and confirm with their own context.
    id: "translate",
    section: "run",
    // The prerequisite first (plan 4A.2); review only to pick the primary action and the per-language counts;
    // settings for the catalog text and the registry values of the project choices (settings UI plan 4.5).
    checks: ["prereq", "project", "history", "projconf", "review", "settings"],
    // Watched, never run on opening: a new engine check (after Start Ollama) redraws the tab, so a row's
    // "Ollama is not running" line turns into Run Again as soon as Ollama answers.
    watches: ["engines"],
    controls: CONTROLS,
    state: (ctx) => overviewState(ctx),
    // The Problems tab carries the problem count; Overview's own tab shows none.
    count: () => null,
    // The tab draws a question only in the card named by confirmFor, so Run Again sets it too.
    repeat(request, ctx) {
      const pending = request.data as Pending;
      ask(ctx, pending, request.text, request.action);
    },
    /**
     * The card that owns each control, so its run bar, failure and question open beside the clicked
     * button instead of at the top of the screen. The anchors are the tab's own result targets
     * ("lang:de", "card:repairs", "general", "save", "approval"), which already place its result lines.
     */
    anchor(op, args) {
      const a = (args || {}) as { locale?: unknown; id?: unknown };
      switch (op) {
        case "menu":
        case "repairLanguage":
        case "translateLanguage":
          return typeof a.locale === "string" ? "lang:" + a.locale : null;
        case "card":
          return typeof a.id === "string" ? "card:" + a.id : null;
        case "addLanguage":
        case "useSource":
        case "pickSource":
          return "general";
        case "checkAll":
          // The Developer section holds the button, so its run bar and result open there.
          return "dev";
        case "addResource":
          // The notes card's own Add to Settings reports in that card; the file list's in "general".
          return (a as { target?: unknown }).target === "notes" ? "notes" : "general";
        case "addAllResources":
          // The notes card holds the button, so its question, run bar and result open there.
          return "notes";
        case "previewManifestText":
        case "writeManifestText":
          // The literal-text note card holds both buttons, the diff and the result.
          return "manifestText";
        case "save":
          return "save";
        case "approveProject":
          return "approval";
        case "projectSetting":
          return "settings";
        case "oneClick":
          // An Undo button's key is "undo:" and the target of the line it sits on; its run bar opens there.
          if (typeof args === "string" && args.startsWith(undoKey(""))) {
            return args.slice(undoKey("").length);
          }
          // `args` is the one-click key; the approval button's key starts with "approval".
          return typeof args === "string" && args.startsWith("approval") ? "approval" : null;
        default:
          return null;
      }
    },
    async handle(op, args, ctx) {
      switch (op) {
        case "sort": {
          const by = (args as { by?: unknown } | null)?.by;
          mem(ctx).sort = by === "complete" ? "complete" : "name";
          ctx.refresh();
          return;
        }
        case "statusFilter": {
          const by = (args as { by?: unknown } | null)?.by;
          // Anything but the two known statuses shows every row, so a bad message never hides the list.
          mem(ctx).filter = by === "problem" || by === "untranslated" ? by : "all";
          ctx.refresh();
          return;
        }
        case "primary":
          primary(ctx);
          return;
        case "showProblems":
          showProblems(ctx, args);
          return;
        case "repairLanguage":
          await repairLanguage(ctx, args);
          return;
        case "translateLanguage":
          translateLanguage(ctx, args);
          return;
        case "openLanguages":
          // The language list, the approval and the file choices live on Setup > Languages (UI plan 4.3a).
          if (ctx.open) {
            // The language sections are closed by default, so the request names them.
            ctx.open("languages", { section: "languages" });
          } else {
            ctx.refresh();
          }
          return;
        case "menu":
          await menu(ctx, args);
          return;
        case "card":
          await card(ctx, args);
          return;
        case "addLanguage": {
          const locale = (args as { locale?: unknown } | null)?.locale;
          const config = dataOf(ctx.check<ProjectConfig>("projconf"));
          // Only a language from the tool's own list can be added (the screen offers a pick list, never a text box).
          if (typeof locale !== "string" || !config?.available.some((a) => a.locale === locale)) {
            ctx.refresh();
            return;
          }
          await change(ctx, "general", "add-locale", locale);
          return;
        }
        case "addTopLanguages": {
          const asked = (args as { count?: unknown } | null)?.count;
          const choice = asked === 10 || asked === 20 ? topChoiceOf(ctx, asked) : null;
          // Recomputed from the tool's settings at the click, so a stale or forged button adds nothing it should not
          // and a language is never added twice.
          if (!choice) {
            ctx.refresh();
            return;
          }
          if (!choice.add.length) {
            // Never a silent click: say why nothing changed (the button is normally disabled in this state).
            setResult(ctx, "general", { level: "neutral", line: ctx.t("Every language of this list is already in the project.") });
            return;
          }
          await change(ctx, "general", "add-locales", choice.add.join("\n"));
          return;
        }
        case "useSource": {
          const file = (args as { file?: unknown } | null)?.file;
          const config = dataOf(ctx.check<ProjectConfig>("projconf"));
          // Only a file detection offered may be chosen this way; any other goes through the picker.
          if (typeof file !== "string" || !config?.detected.candidates.some((c) => c.file === file)) {
            ctx.refresh();
            return;
          }
          await change(ctx, "general", "set-source", file);
          return;
        }
        case "addResource": {
          const file = (args as { file?: unknown } | null)?.file;
          const config = dataOf(ctx.check<ProjectConfig>("projconf"));
          // Only a file the tool reported as left out may be added (the screen offers no text box).
          if (typeof file !== "string" || !(config?.detected.unlisted || []).some((u) => u.file === file)) {
            ctx.refresh();
            return;
          }
          // Changes only the tool's copy; the save bar then asks before anything is written to the project.
          // Fix: every Add to Settings reported into "general", which the notes' screens do not all draw.
          const from = (args as { target?: unknown }).target === "notes" ? "notes" : "general";
          await change(ctx, from, "add-resource", file);
          return;
        }
        case "addAllResources":
          await askAddAll(ctx);
          return;
        case "previewManifestText":
          await previewManifestText(ctx);
          return;
        case "writeManifestText":
          await writeManifestText(ctx);
          return;
        case "cancelManifestText":
          // Dropping the plan is the whole act: the card goes back to its Fix Literal Text button.
          mem(ctx).manifestPlan = null;
          mem(ctx).manifestStale = false;
          ctx.refresh();
          return;
        case "pickSource":
          await pickSource(ctx);
          return;
        case "projectSetting":
          // The project choices save from their own clicks, each with its outcome in its row.
          await handleOverviewSetting(args, ctx);
          return;
        case "save":
          await askSave(ctx);
          return;
        case "approveProject":
          // An op is not a click (ctx.clicked is false), so it never changes the approval: only the
          // button's one-click token does. The screen sends the op only when it had no token (the
          // folder is not known yet), so the line says why instead of the button looking dead.
          // A read-only project's sentence has nothing to clear it, so it is neutral (style guide 7.11).
          setResult(ctx, "approval", { level: approvalState(ctx) === "read_only" ? "neutral" : "attention", line: approvalOpLine(ctx) });
          return;
        case "checkAll":
          await checkAll(ctx);
          return;
        case "dismiss": {
          // A result line's close icon: only that line goes; nothing else on the tab changes.
          const target = (args as { target?: unknown } | null)?.target;
          const m = mem(ctx);
          if (typeof target === "string" && m.results?.[target]) {
            // The line's Undo goes with it: closing the line is the person's choice to leave the write as it is.
            clearUndo(ctx, target);
            const next = { ...m.results };
            delete next[target];
            m.results = next;
          }
          ctx.refresh();
          return;
        }
        default:
          // An unknown op is not from this tab's screen; the redraw ends any busy button.
          ctx.refresh();
      }
    },
    async confirm(_id, ctx) {
      const pending = ctx.confirmData() as Pending | UndoData | null;
      if (!pending) {
        mem(ctx).confirmFor = null;
        ctx.refresh();
        return;
      }
      // The Undo button under a result line (screens/undo.ts): restore of exactly that write's run.
      if (isUndoData(pending)) {
        await runUndo(ctx, pending);
        return;
      }
      try {
        await confirmed(ctx, pending);
      } finally {
        // The action is over however it ended; the tab redraws so no button keeps its busy look. Whether a
        // row says a run works on it comes from the run service's live runs (languageRows), not from here.
        ctx.refresh();
      }
    },
  };
}

// The prerequisite check comes first on every tab: without Python nothing else can run (plan 4A.2).
export const controller: TabController = createOverview();
