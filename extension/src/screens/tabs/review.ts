/*
 * Run > Review (plan 5.4, 5.5, 7.8 and step 10; WOW 4): one list of every translation that needs a
 * person's eye, with chips across the top (Held back, English changed, Made by an old engine, Redone
 * not accepted, Approved, Locked), each with a count.
 *
 * The list fills itself from the "review" check (checks/kinds/review.ts); this controller only shapes
 * it for the screen (dashboard/js/screens/tabs/review.js) and turns clicks into runs:
 *   - Keep, Keep New: the tool's journal only, so they run at once;
 *   - Approve, Lock, Unlock, Edit, Mark English Changed: one small change each, run at once unless the
 *     Run gear option "Ask before every file change" is on;
 *   - Redo: a preview first (no model), then the inline confirmation; only that click hands the owner
 *     go-ahead to the one redo child (owner ruling O2). The model picker sends the chosen model;
 *   - Restore Old, Use English Instead, Import Corrections, Allow Changes: always the
 *     inline confirmation first (they replace translations or change a safety setting);
 *   - Add to Glossary (settings UI plan 4.5, ruling O-S2): an inline bar in the row with the English term
 *     and the translation; `projconf change --op add-glossary` changes the tool's copy of the project
 *     settings only (Save to Project on Overview writes it), so it runs from the bar's own button.
 *
 * Also on this tab: a "Projects" picker, developer only (this project, or every project, which runs the level changes
 * with --all-projects), the "Fails a newer check" group, Restore From Backup (the preview loads itself,
 * then the inline confirmation) and, for developers, the old generator warning.
 *
 * Every op ends in something visible: busy rows and the run bar, a confirmation bar, or a notice line
 * on the tab (style guide 7.9; global rule: no silent async).
 *
 * No vscode import at load time: the one VS Code call (the file picker for Import Corrections, choice
 * C8) is loaded on use and replaceable through `reviewHooks`, so the tests run without VS Code.
 */
import { t } from "../../errorReport";
import { traced } from "./tabTrap";
import { ollamaBlocked } from "../ollamaStart";
import { CauseCard, ScreenFix, causeCard, screenFix } from "../../causes";
import * as crypto from "crypto";
import * as fs from "fs";
import { tempDir } from "../../rootProbe";
import * as path from "path";

import { SettingsData } from "../../checks/kinds/settings";
import { CheckResult } from "../../checks/types";
import { stamp } from "../../logFile";
import { ApprovalSwitch, approvalOpLine, approvalRefusal, approvalStaleFor, approvalState, approvalSwitch, changeApproval } from "../approval";
import { StatusLevel } from "../status";
import { ControlSpec, RepeatResult, TabContext, TabController, stubState } from "../tab";
import { nextStep, plan, skipped, stepped } from "../steps";
import { UndoData, UndoLine, backupRunOf, clearUndo, isUndoData, offerUndo, runUndo, undoKey, undoLine } from "../undo";
import { ProjectWrites, RunOutcome, StepItem, WritesLocales, localesOf } from "../runService";
import {
  ACTION_CHIPS, CHIPS, ChipId, EVERY_CHIPS, EveryCheck, MadeBy, ModelPicker, PastRedo, REDO_DECISIONS,
  REDO_SOURCES, RedoDecision, RedoNarrow, RedoSource, RestorePreview, ReviewCheck, Row, allRows, acceptedChecks,
  ApproveReport, parseApproveReport, undoCounts,
  GROUP_PAGE, GroupCount, groupCounts, pageKey, rowsOfGroup, stopReason,
  chipCounts, defaultChip, detectAllArgs, detectArgs, dismissArgs, editArgs, everyLevelArgs, everyRows, keepAsIsArgs,
  ImportOrigin, exportCsv, importArgs, importFacts, itemId, keepNewArgs, levelArgs, levelsUndoArgs, madeBy, modelLabel, modelParts, modelPicker, overridesFromFile,
  parsePastRedos, parseRestorePreview, pick, previewFacts, queueArgs, redoPreviewArgs, redoReviewArgs, redoRunArgs,
  restorable, restoreArgs, restoreCalls, restorePreviewArgs, rowsOfChip, selectionJson, shownRows, unmarkedEnglishChanged, waiting,
  SingularPreview, parseSingularApplied, parseSingularPreview, singularApplyArgs, singularPreviewArgs,
} from "./reviewModel";
// The glossary value and the projconf command line are shared with Problems: one definition of each.
import { NO_FILTERS, ReviewFilters, cleanCheck, cleanSince, filtersOf, knownChecks, narrowed as narrowedOn,
  setFilters } from "./reviewFilters";
import { ActionSetting, actionSettings, glossaryValue, oneLine, projconfArgs } from "./problemsModel";
import { BeforeOutcome, runBeforeSteps } from "./afterRunSteps";

// ---- what the screen gets ---------------------------------------------------------------------

/** One row as the screen draws it. */
export interface RowView {
  id: string;
  chips: ChipId[];
  locale: string;
  key: string;
  english: string;
  value: string | null;
  oldValue: string | null;
  redone: boolean;
  level: string;
  reasons: string[];
  madeBy: MadeBy;
  /** Why a check stopped it, per chip that stops texts (a reason code); absent for a row no check stopped. */
  why?: Partial<Record<ChipId, string>>;
  /** A token that opens the row's translation file; absent when the folder is not known. */
  file?: string;
  /** Only in the every-project view. */
  project?: string;
}

/** Whose texts the list shows. */
export type Scope = "this" | "every";

/** One text of a restore preview as the screen draws it. */
export interface RestoreRowView {
  id: string;
  key: string;
  locale: string;
  status: string;
  current: string | null;
  before: string | null;
}

/**
 * Restore Dropped Singular Wording, drawn inside Restore From Backup. Present only when the preview found texts
 * to put back, texts that need a person, or failed to read: a card with nothing to say is not drawn, and the
 * button exists only beside texts it would write (a warning never appears without its fix).
 */
export interface SingularView {
  /** The texts the button would write: where, what they say now and what they would say. */
  items: { id: string; key: string; locale: string; current: string | null; after: string }[];
  /** The texts that lost singular wording but have no digit to turn into the count; a person writes them. */
  needs: { id: string; key: string; locale: string; fileName: string; file?: string }[];
  /** Why the preview could not be read, in plain words; null when it was read. */
  error: string | null;
  /** The log of that failed read, opened by token; absent when there is none. */
  logRef?: string;
}

/** Restore From Backup. */
export interface RestoreView {
  /** The dropped singular wording of the picked run; absent when the preview found nothing. */
  singular?: SingularView;
  runs: { run: string; savedAt: string; files: string }[];
  /** The run picked (the newest until another is chosen). */
  run: string;
  /** True while the preview is being read. */
  loading: boolean;
  /** null until the section is opened. */
  items: RestoreRowView[] | null;
  /** Why writing is refused, in the tool's words. */
  refused: string | null;
  /** Why the preview could not be read. */
  error: string | null;
  /** The log of that failed read, opened by token; absent when there is none. */
  logRef?: string;
}

/** A line on the tab that is not a run (a refused start, an export, a picker closed). */
export interface Notice {
  // "neutral" is a plain fact with nothing to fix ("Nothing to change"): style guide 7.11 allows no
  // warning marker on a line whose state nothing on screen can clear, so those lines are gray info.
  tone: "ok" | "neutral" | "attention" | "problem";
  text: string;
  /** A file the line names, opened by token (the screen never sees a path). */
  ref?: string;
  refLabel?: string;
  /** The card whose action made this line: the screen draws it there, not under the headline. */
  anchor?: string;
  /**
   * The button that clears the line (UX redesign W6: a Redo refused because another model run goes offers Show It).
   * A tab or command only, never a file, so it is safe to keep across draws.
   */
  fix?: ScreenFix;
}

/** The earlier redos card: the runs to pick from, the filters as they stand, and the entries read for them. */
export interface PastView {
  /** Runs that have entries, newest first; `at` is the time the run id carries ("" when it carries none). */
  runs: { run: string; at: string }[];
  /** The picked run, "" for every run. */
  run: string;
  /** The picked decision, "" for any. */
  decision: RedoDecision | "";
  loading: boolean;
  error: string | null;
  /** The log of a failed read, opened by token; absent when there is none. */
  logRef?: string;
  /** null until the first read of the filters as they stand. */
  entries: PastRedo[] | null;
}

/** The tab's whole view model (sent as JSON; the host adds `confirm`). */
export interface ReviewView {
  /** not_checked: skeleton rows; ready: the list; unavailable: the prerequisite card. */
  status: "not_checked" | "ready" | "failed" | "unavailable";
  prereq: string | null;
  checkedAt: string | null;
  /** The newest check failed: its line and log; the last good list (when any) stays below. */
  failure: { line: string; log: string | null; logRef: string | null; cause?: CauseCard } | null;
  /** True when rows below come from the last good check, not this one. */
  lastGood: boolean;
  project: string;
  /** false: writes are not approved for this project yet (the approval line shows). */
  approved: boolean | null;
  /**
   * The tool never writes this project (protected), so it is not approved and never can be: the screen draws the
   * neutral sentence and no Allow Changes.
   */
  readOnly: boolean;
  /** The one-click Allow Changes / Disallow Changes button, or null when there is none to show. */
  approvalSwitch: ApprovalSwitch | null;
  translation: boolean;
  chips: { id: ChipId; count: number }[];
  defaultChip: ChipId | null;
  /**
   * A group another tab asked to show (Translate's regional Review fix opens English changed), with a
   * sequence number that grows per request, so the screen switches to it once and the person's later
   * choice stands. Null when none was asked.
   */
  focusChip: { chip: ChipId; seq: number } | null;
  /** Texts waiting for a person (the tab count). */
  total: number;
  rows: RowView[];
  /** Each chip's languages with their reasons, counted over every row (rows holds only the pages shown). */
  groups: Partial<Record<ChipId, GroupCount[]>>;
  models: ModelPicker;
  /** The old models of the redoable texts, for the redo's "Made by" filter (redo --old-model). */
  oldModels: { tag: string; name: string; version: string; size: string }[];
  /** Earlier redos with their run and decision filters (redo review --run, --all, --decision); null in the every-project view. */
  past: PastView | null;
  /** Texts whose English changed and are not marked yet. */
  markChanged: number;
  busy: string[];
  errors: Record<string, string>;
  notice: Notice | null;
  scope: Scope;
  /**
   * The Language filter: the language whose texts the list, the counts and every action cover ("" for every
   * language), and the languages that have texts listed (codes, sorted), which the picker offers.
   */
  language: string;
  languages: string[];
  /** The Projects picker is offered: only with "Show tool developer functions". */
  scopePicker: boolean;
  /** Every project is chosen and its list is not read yet. */
  everyLoading: boolean;
  /** True when the newer-check list could not be read (its group would read as "none"). */
  stricterUnknown: boolean;
  /** null when this project has no backup, or in the every-project view. */
  restore: RestoreView | null;
  /** Developer only: files of the old generator that would put saved values back; null when not shown. */
  oldGenerator: string[] | null;
  /** A token per file of oldGenerator, so each opens on click. */
  oldGeneratorRefs?: string[];
  /** Add to Glossary's name and (i) text from the settings catalog (C2); null: the screen's plain words. */
  glossary: ActionSetting | null;
  /** Narrow the list: the choices made, and the checks the picker offers. Not shown for every project. */
  narrow: { since: string; check: string; hasFinding: boolean; sourceChanged: boolean; checks: string[]; on: boolean };
  /** Rows whose Add to Glossary went through: the green line shown in that row, by row id. */
  notes: Record<string, string>;
  /**
   * The shared Undo (plan 6b and 9.8) of the newest reversible write of this tab (Save Text, Import
   * Corrections): the line, and the card (run slot anchor) it shows in. Null when there is nothing to show.
   */
  undo: { anchor: string; line: UndoLine } | null;
}

// ---- hooks (the one VS Code call, and the clock and files for the tests) --------------------------

/** What the controller needs beyond TabContext; tests replace these. */
export const reviewHooks = {
  /** The VS Code file picker (style guide 2.5: the one allowed dialog, opened by a button that says so). */
  pickFile: async (title: string, label: string): Promise<string | null> => {
    // Loaded on use: the controller module itself must load without VS Code (tests, the inventory test).
    const vscode = require("vscode");
    const picked = await vscode.window.showOpenDialog({ canSelectMany: false, openLabel: label, title,
      filters: { [title]: ["csv", "tsv", "txt", "json"] } });
    return picked && picked[0] ? picked[0].fsPath as string : null;
  },
  /** A file for the CLI to read (a selection or the corrections); removed after the run. */
  writeTemp: (name: string, body: string): string => {
    const file = path.join(tempDir(), `saropa_review_${crypto.randomBytes(6).toString("hex")}_${name}`);
    traced("review write temp file", t("A temporary file for the review could not be written."), [file], () => fs.writeFileSync(file, body, "utf8"));
    return file;
  },
  /** A new action id for one Approve (32 hex characters, as the tool's own), so its Undo names exactly it. */
  newActionId: (): string => crypto.randomBytes(16).toString("hex"),
  removeTemp: (file: string): void => {
    try {
      fs.unlinkSync(file);
    } catch {
      // Already gone, or held open by a virus scanner: the system's temp cleanup takes it later.
    }
  },
  readText: (file: string): string => traced("review read file", t("The file could not be read."), [file], () => fs.readFileSync(file, "utf8")),
  /** Write a new export file under folder\reports; never overwrites ("wx"). Returns the path. */
  writeExport: (folder: string, base: string, body: string, now: Date): string => {
    const dir = path.join(folder, "reports");
    traced("review make reports folder", t("The reports folder could not be created."), [dir], () => fs.mkdirSync(dir, { recursive: true }));
    for (let n = 1; ; n += 1) {
      const file = path.join(dir, `${stamp(now)}${n > 1 ? `_${n}` : ""}_${base}`);
      try {
        fs.writeFileSync(file, body, { encoding: "utf8", flag: "wx" });
        return file;
      } catch (err) {
        if ((err as NodeJS.ErrnoException).code !== "EEXIST") {
          throw err;
        }
      }
    }
  },
  now: (): Date => new Date(),
  /** A language's English name for the export ("German"); the code when the runtime has no name. */
  languageName: (code: string): string => {
    try {
      return new Intl.DisplayNames(["en"], { type: "language" }).of(code) || code;
    } catch {
      return code;
    }
  },
};

// ---- memory kept across calls (TabContext.memory) ---------------------------------------------------

/** The controller's memory for this tab (cleared when another folder becomes the project). */
interface Memory {
  busy: string[];
  errors: Record<string, string>;
  notice: Notice | null;
  scope: Scope;
  restore: { run: string; preview: RestorePreview | null; loading: boolean; error: string | null; log?: string | null };
  /** The singular-wording preview of `restore.run`: what was read, or why it could not be. */
  singular: { run: string; preview: SingularPreview | null; error: string | null; log?: string | null };
  /** The earlier redos: the filters, what was read for them and every run seen so far (a filtered read lists fewer). */
  past: { run: string; decision: RedoDecision | ""; entries: PastRedo[] | null; loading: boolean; error: string | null; runs: string[];
    log?: string | null };
  /** The green line of a row whose Add to Glossary went through, by row id. */
  notes: Record<string, string>;
  /** The Language filter ("" for every language); kept until changed or the folder changes. */
  language: string;
  /** Extra rows Show More asked for, by group (reviewModel.pageKey); kept until the folder changes. */
  more: Record<string, number>;
}

/**
 * The English singular text for one, the plural for every other count. Both are full t() texts, each
 * its own bundle entry, so no text is built from pieces (style guide 3.4) and "1 texts" never shows.
 */
function pl(count: number, one: string, other: string): string {
  return count === 1 ? one : other;
}

/** The typed memory, made on first use. */
function mem(ctx: TabContext): Memory {
  const m = ctx.memory as Partial<Memory>;
  m.busy = m.busy || [];
  m.errors = m.errors || {};
  m.notice = m.notice === undefined ? null : m.notice;
  // This project is the default every time another folder is opened (memory is cleared then). Every project
  // writes only through each project's own Allow Changes gate and always asks first (gap 18: it was developer
  // only, which hid the whole-estate view from everyone else).
  m.scope = m.scope || "this";
  m.restore = m.restore || { run: "", preview: null, loading: false, error: null };
  m.singular = m.singular || { run: "", preview: null, error: null };
  m.past = m.past || { run: "", decision: "", entries: null, loading: false, error: null, runs: [] };
  m.notes = m.notes || {};
  m.language = typeof m.language === "string" ? m.language : "";
  m.more = m.more || {};
  return m as Memory;
}

// ---- reading the check ---------------------------------------------------------------------------

/** The check data to show: this result's, or the last good one's while a recheck failed. */
function dataOf(result: CheckResult<ReviewCheck> | null): { data: ReviewCheck | null; lastGood: boolean } {
  if (result?.ok && result.data) {
    return { data: result.data, lastGood: false };
  }
  return { data: result?.lastGood?.data || null, lastGood: !!result?.lastGood };
}

/** The every-project data: this result's, or the last good one's while a recheck failed. */
function everyData(ctx: TabContext): EveryCheck | null {
  const r = ctx.check<EveryCheck>("review_all");
  return (r?.ok ? r.data : r?.lastGood?.data) || null;
}

/**
 * Every row of the newest usable data in the chosen language (an action covers rows the screen may not have
 * drawn, but never rows of a language the Language filter hides).
 */
function rowsNow(ctx: TabContext): { data: ReviewCheck | null; rows: Row[] } {
  const { data } = dataOf(ctx.check<ReviewCheck>("review"));
  return { data, rows: ofLanguage(ctx, rowsOfScope(ctx)) };
}

/** Every row of the chosen projects, in every language (the Language picker offers their languages). */
function rowsOfScope(ctx: TabContext): Row[] {
  // The chosen projects decide which rows an action can name.
  if (mem(ctx).scope === "every") {
    const every = everyData(ctx);
    return every ? everyRows(every) : [];
  }
  const { data } = dataOf(ctx.check<ReviewCheck>("review"));
  return data ? allRows(data) : [];
}

/**
 * The rows of the chosen language (all rows when none is chosen). Applied wherever rows are read, so the
 * primary button, the group fixes and the bulk buttons never act on a language the list does not show.
 */
function ofLanguage(ctx: TabContext, rows: Row[]): Row[] {
  const language = mem(ctx).language;
  return language ? rows.filter((r) => r.locale === language) : rows;
}

/** The languages that have texts listed, sorted, for the Language picker. */
function listedLanguages(rows: readonly Row[]): string[] {
  return [...new Set(rows.map((r) => r.locale))].sort();
}

/** The engines check data, or its last good data (the picker keeps working while a recheck fails). */
function enginesData(ctx: TabContext): unknown {
  const r = ctx.check("engines");
  return r?.ok ? r.data : r?.lastGood?.data ?? null;
}

/** The view of one row. */
function rowView(ctx: TabContext, r: Row): RowView {
  // Said once on the row's group, never on the row: only the codes travel here.
  const why: Partial<Record<ChipId, string>> = {};
  for (const chip of r.chips) {
    const code = stopReason(chip, r);
    if (code) {
      why[chip] = code;
    }
  }
  // The key opens its translation file. An every-project row is another folder's, so it gets no link.
  const folder = ctx.project?.folder;
  return { ...(Object.keys(why).length ? { why } : {}),
    ...(folder && !r.project && r.resource ? { file: ctx.ref(path.resolve(folder, r.resource)) } : {}), id: r.id, chips: r.chips, locale: r.locale, key: r.key, english: r.english, value: r.value,
    oldValue: r.oldValue, redone: r.entry !== null && r.chips.includes("redone"), level: r.level, reasons: r.reasons,
    madeBy: madeBy(r), ...(r.project ? { project: r.project } : {}) };
}

/** Restore From Backup's view: the backups of the check and the preview read since. */
function restoreView(ctx: TabContext, data: ReviewCheck | null): RestoreView | null {
  const m = mem(ctx);
  const runs = data?.backups ?? [];
  // No backup, no section: there is nothing to put back.
  if (m.scope === "every" || !runs.length) {
    return null;
  }
  const run = runs.some((r) => r.run === m.restore.run) ? m.restore.run : runs[0].run;
  // A preview of another run (the picked one left the list) is not shown as this one's.
  const preview = m.restore.preview?.run === run ? m.restore.preview : null;
  const singular = singularView(ctx, run);
  return {
    ...(singular ? { singular } : {}),
    runs: runs.map((r) => ({ run: r.run, savedAt: r.savedAt, files: r.files.join(", ") })),
    run, loading: m.restore.loading, error: m.restore.error, refused: preview?.refused ?? null,
    ...(m.restore.error && m.restore.log ? { logRef: ctx.ref(m.restore.log) } : {}),
    items: preview ? preview.items.map((i) => ({ id: itemId(i), key: i.key, locale: i.locale, status: i.status,
      current: i.current, before: i.before })) : null,
  };
}

/**
 * The singular-wording card of the picked run, or undefined when it has nothing to show: no dropped wording and
 * no text for a person means no card at all (and so no button). A failed read is shown, since silence would hide
 * why a card that should be there is not.
 */
function singularView(ctx: TabContext, run: string): SingularView | undefined {
  const s = mem(ctx).singular;
  const folder = ctx.project?.folder;
  // A read of another run (the picked one changed) is not this run's.
  if (s.run !== run) {
    return undefined;
  }
  if (s.error) {
    return { items: [], needs: [], error: s.error, ...(s.log ? { logRef: ctx.ref(s.log) } : {}) };
  }
  if (!s.preview || (!s.preview.items.length && !s.preview.needs.length)) {
    return undefined;
  }
  return {
    items: s.preview.items.map((i) => ({ id: itemId(i), key: i.key, locale: i.locale, current: i.current, after: i.after })),
    // The translation file opens from its text (a project-relative path joined to the open folder).
    needs: s.preview.needs.map((i) => ({ id: itemId(i), key: i.key, locale: i.locale, fileName: path.basename(i.resource),
      ...(folder ? { file: ctx.ref(path.join(folder, i.resource)) } : {}) })),
    error: null,
  };
}

/** The time a run id carries ("run-20261201T143005Z-ab12cd34"), as ISO text; "" when it carries none. */
function runAt(run: string): string {
  const m = /(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z/.exec(run);
  return m ? `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6]}Z` : "";
}

/** The earlier redos card's view. */
function pastView(ctx: TabContext): PastView | null {
  const m = mem(ctx);
  if (m.scope === "every") {
    return null;
  }
  // Newest first: the run ids start with their time, so a reverse sort is a newest-first sort.
  const runs = [...m.past.runs].sort().reverse().map((run) => ({ run, at: runAt(run) }));
  return { runs, run: m.past.run, decision: m.past.decision, loading: m.past.loading, error: m.past.error, entries: m.past.entries,
    ...(m.past.error && m.past.log ? { logRef: ctx.ref(m.past.log) } : {}) };
}

/** The distinct models that made the redoable texts of the list, for the "Made by" filter. */
function oldModelsOf(rows: readonly Row[]): ReviewView["oldModels"] {
  const tags = new Set<string>();
  for (const r of rows) {
    // Approved and locked texts are never redone by a machine, so their makers are not offered.
    if (r.model && !r.chips.includes("approved") && !r.chips.includes("locked")) {
      tags.add(r.model);
    }
  }
  return [...tags].sort().map((tag) => modelParts(tag));
}

/** Narrow the list as the screen draws it. Empty text means "not narrowed" (the screen sends text). */
function narrowView(ctx: TabContext): ReviewView["narrow"] {
  const folder = ctx.project?.folder || "";
  const f = filtersOf(folder);
  return { since: f.since ?? "", check: f.check ?? "", hasFinding: f.hasFinding, sourceChanged: f.sourceChanged,
    checks: knownChecks(folder), on: narrowedOn(f) };
}

/**
 * The chip that shows one language's texts: the group needing action with the most of them, else any group
 * holding some. Null when the language has none listed (the tab then keeps the chip it has).
 */
function chipForLocale(rows: readonly Row[], locale: string): ChipId | null {
  const own = rows.filter((r) => r.locale === locale);
  /** The fullest of these chips for this language, or null when all are empty. */
  const fullest = (chips: readonly ChipId[]): ChipId | null => {
    let best: ChipId | null = null;
    for (const chip of chips) {
      if (rowsOfChip(own, chip).length > (best ? rowsOfChip(own, best).length : 0)) {
        best = chip;
      }
    }
    return best;
  };
  return fullest(ACTION_CHIPS) || fullest(CHIPS);
}

/** Ask the screen to switch to a chip; the sequence number makes each request apply once. */
function requestChip(ctx: TabContext, chip: ChipId): void {
  const seq = ((ctx.memory.focusChip as { seq: number } | undefined)?.seq || 0) + 1;
  ctx.memory.focusChip = { chip, seq };
}

/** The whole view model. */
function state(ctx: TabContext): ReviewView {
  const m = mem(ctx);
  const base = stubState(ctx, controller.checks);
  const result = ctx.check<ReviewCheck>("review");
  const { data, lastGood } = dataOf(result);
  const every = m.scope === "every";
  const all = every ? everyData(ctx) : null;
  const everyResult = every ? ctx.check<EveryCheck>("review_all") : null;
  // Every language's rows: the picker offers their languages; the filter below narrows the rest.
  const allListed = rowsOfScope(ctx);
  const languages = listedLanguages(allListed);
  const chips = every ? EVERY_CHIPS : CHIPS;
  // A language another tab asked for waits here until the list has been read, then picks its chip once.
  const wanted = ctx.memory.focusLocale;
  if (typeof wanted === "string" && (every ? all : data)) {
    delete ctx.memory.focusLocale;
    // Overview's Review Waiting Texts on a language row: the list shows that language only, on its fullest
    // group. Fix: Review had no language filter, so the button opened a group with every language in it.
    if (languages.includes(wanted)) {
      m.language = wanted;
    }
    const chip = chipForLocale(allListed, wanted);
    if (chip) {
      requestChip(ctx, chip);
    }
  }
  // A chosen language with no texts left (all reviewed) gives way to every language, so the list is never
  // empty because of a filter the person cannot see a reason for.
  if (m.language && (every ? all : data) && !languages.includes(m.language)) {
    m.language = "";
  }
  // The chips, the headline and the list count only the chosen language, like the actions (rowsNow).
  const rows = ofLanguage(ctx, allListed);
  const counts = chipCounts(rows);
  const shown = shownRows(rows, m.more);
  // The failure shown is the one of the list on screen.
  const broken = [everyResult, result].find((r) => r && !r.ok);
  // The card names the log's path as well as offering Open Log (style guide 4, Failed).
  const failed = broken ? { line: broken.error?.line || "", log: broken.error?.log || null,
    logRef: broken.error?.log ? ctx.ref(broken.error.log) : null,
    // Only a named or quoted cause is added; without one the card keeps its own words.
    ...(broken.error?.cause ? { cause: causeCard(ctx, broken.error.cause) } : {}) } : null;
  // A missing prerequisite wins; otherwise a list (even a last good one) beats "not checked yet".
  const status: ReviewView["status"] = base.status === "not_available" ? "unavailable"
    : data ? "ready" : failed ? "failed" : "not_checked";
  const sw = approvalSwitch(ctx, (allow, name): Action => ({ op: "approveProject", name, allow }));
  return {
    status, prereq: base.prereq, checkedAt: result ? (result.ok ? result.at : result.lastGood?.at || null) : null,
    failure: failed, lastGood, project: data?.attention.project || ctx.project?.name || "",
    approved: data ? data.approval.approved : null,
    // Fix: "not approved" alone made the screen draw Allow Changes on a project that can never be allowed.
    readOnly: approvalState(ctx) === "read_only",
    approvalSwitch: sw,
    translation: ctx.translation,
    chips: chips.map((id) => ({ id, count: counts[id] })), defaultChip: defaultChip(counts),
    focusChip: (ctx.memory.focusChip as ReviewView["focusChip"] | undefined) || null,
    total: waiting(rows), rows: shown.map((r) => rowView(ctx, r)), groups: groupCounts(rows),
    models: modelPicker(enginesData(ctx)), oldModels: oldModelsOf(rows), past: pastView(ctx), markChanged: unmarkedEnglishChanged((every ? all?.levels : data?.levels) ?? null),
    // A click with an outdated approval token changed nothing: the notice says so (no dead click).
    busy: m.busy, errors: m.errors, notice: sw?.stale ? { tone: sw.allowed ? "neutral" : "attention", text: approvalStaleFor(ctx, sw.allowed) } : m.notice,
    // The Projects picker is drawn for everyone (gap 18).
    scope: m.scope, language: m.language, languages, scopePicker: true, everyLoading: every && !all && !everyResult,
    stricterUnknown: every ? !!all && all.stricter === null : !!data && data.stricter === null,
    restore: restoreView(ctx, data),
    // The old generator warning (`redo check`, read only, runs by itself) is shown to everyone (gap 18).
    oldGenerator: !every && data?.oldGenerator?.length ? data.oldGenerator : null,
    // The tool names these files relative to the project folder.
    ...(!every && data?.oldGenerator?.length
      ? { oldGeneratorRefs: data.oldGenerator.map((f) => ctx.ref(path.resolve(ctx.project?.folder || "", f))) } : {}),
    glossary: actionSettings(settingsData(ctx)).glossary,
    narrow: narrowView(ctx),
    notes: { ...m.notes },
    undo: undoView(ctx, shown),
  };
}

// ---- Undo (plan 6b and 9.8) -------------------------------------------------------------------------

/** The ctx.memory key of the card whose Undo this tab shows: only the newest write's Undo is offered. */
const UNDO_CARD = "reviewUndoCard";
/** The ctx.memory key of the view ("this" or "every") the newest Undo was offered in. */
const UNDO_SCOPE = "reviewUndoScope";

/** The card of the newest offered Undo, or null. */
function undoCardOf(ctx: TabContext): string | null {
  const card = ctx.memory[UNDO_CARD];
  return typeof card === "string" ? card : null;
}

/**
 * Offer Undo of a write that kept a backup, in `card`. One Undo per tab: a write's Undo replaces the one of
 * an earlier write in another card, since two Undo lines in two cards would leave the person guessing which
 * write each takes back (the older one is still reachable through Restore From Backup).
 */
function offerReviewUndo(ctx: TabContext, card: string, offer: Parameters<typeof offerUndo>[2]): void {
  const previous = undoCardOf(ctx);
  // The older card's line goes, so only one Undo shows on the tab.
  if (previous && previous !== card) {
    clearUndo(ctx, previous);
  }
  ctx.memory[UNDO_CARD] = card;
  // Fix (code review): the every-project view hid every Undo, so its Approve had none; each view now shows its own.
  ctx.memory[UNDO_SCOPE] = mem(ctx).scope;
  offerUndo(ctx, card, offer);
}

/**
 * Where the Undo line shows: the card of the write, or the action bar when that card is a row no longer on
 * screen (a saved text often leaves its group, and an Undo in a hidden row could not be clicked).
 */
function undoAnchor(card: string, shown: readonly Row[]): string {
  // A row's card exists only while the row is listed.
  if (card.startsWith("row:") && !shown.some((r) => "row:" + r.id === card)) {
    return "actions";
  }
  return card;
}

/** The Undo line of the newest write and its card, or null. */
function undoView(ctx: TabContext, shown: readonly Row[]): ReviewView["undo"] {
  const card = undoCardOf(ctx);
  const line = card ? undoLine(ctx, card) : null;
  // An Undo shows only in the view it was made in: the every-project view lists other projects' texts, so an Undo
  // of this project's write is not shown there, and the every-project Approve's Undo not on this project's list.
  if (!card || !line || (ctx.memory[UNDO_SCOPE] ?? "this") !== mem(ctx).scope) {
    return null;
  }
  return { anchor: undoAnchor(card, shown), line };
}

/** The run id of a real import (import.v1 `run_id`), which restore --run undoes; null for none. */
export function importRunOf(json: unknown): string | null {
  const run = (json as { run_id?: unknown } | null)?.run_id;
  return typeof run === "string" && run ? run : null;
}

/** How many texts a real import wrote (import.v1 `changes`), or null when the document does not say. */
function importChangesOf(json: unknown): number | null {
  const changes = (json as { changes?: unknown } | null)?.changes;
  return Array.isArray(changes) ? changes.length : null;
}

/** The newest settings check data (watched: read once any screen ran it), or null. */
function settingsData(ctx: TabContext): SettingsData | null {
  const r = ctx.check<SettingsData>("settings");
  return (r?.ok ? r.data : r?.lastGood?.data) || null;
}

// ---- running ----------------------------------------------------------------------------------------

/** What an op sends: the chip on screen, the chosen row ids (none means every row of the chip). */
interface Picked {
  chip: ChipId | null;
  ids: string[];
}

/** The op's chip and ids, checked (the webview is untrusted). */
function picked(args: unknown): Picked {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  const chip = (CHIPS as readonly string[]).includes(String(a.chip)) ? a.chip as ChipId : null;
  const ids = Array.isArray(a.ids) ? a.ids.filter((x): x is string => typeof x === "string").slice(0, 100000) : [];
  return { chip, ids };
}

/** Show a line on the tab and send the state (a refusal must be seen, never silent). */
function notify(ctx: TabContext, notice: Notice | null): void {
  // The line stays in the card of the click that made it (a row, the action bar), not at the top.
  mem(ctx).notice = notice && ctx.anchor ? { ...notice, anchor: ctx.anchor } : notice;
  ctx.refresh();
}

/**
 * Say why a write does not start when the project is not approved (`unapproved`), and return true. A read-only
 * project gets the plain sentence, never "use Allow Changes": that button cannot exist for it (fix, owner report).
 * The shared refusal line (approval.ts) says where Allow Changes is otherwise.
 */
function refusedByApproval(ctx: TabContext, unapproved: boolean): boolean {
  // The tool's answer (or the Review check's) says it may write: nothing to say.
  if (!unapproved) {
    return false;
  }
  const readOnly = approvalState(ctx) === "read_only";
  // Nothing can clear a read-only project, so its line is neutral information (style guide 7.11).
  notify(ctx, { tone: readOnly ? "neutral" : "attention", text: approvalRefusal(ctx, readOnly ? "read_only" : "needed") });
  return true;
}

/** The line for a folder not yet registered, with the button that opens the screen that registers it. */
function unknownFolder(ctx: TabContext): Notice {
  return { tone: "attention", text: ctx.t("Saropa Translate has not read this folder yet. Open [Translate](tab:translate) once, then try again."),
    fix: { label: ctx.t("Open Translate"), tab: "translate" } };
}

/** The project folder, or null with a notice (no folder open: nothing to act on). */
function folderOf(ctx: TabContext): string | null {
  if (!ctx.project) {
    notify(ctx, { tone: "problem", text: ctx.t("No folder is open. Open the project's folder first."),
      fix: { label: ctx.t("Open Folder"), command: "vscode.openFolder" } });
    return null;
  }
  return ctx.project.folder;
}

/**
 * The project's registered name for a write the tool only accepts by name, or null with a notice.
 * Fix: level changes and redo writes sent the folder path, and the tool never writes a project named by
 * folder (D30: a path carries no recorded approval), so Approve, Lock, Redo and Restore Old were always
 * refused. The name comes from the same check data the restore and Allow Changes controls use.
 */
function writeNameOf(ctx: TabContext): string | null {
  // No folder open: the folder notice says what to do first.
  if (!folderOf(ctx)) {
    return null;
  }
  const name = rowsNow(ctx).data?.approval.name;
  // The folder is not registered yet, so there is no name to write to; the guard is never bypassed.
  if (!name) {
    // W9: the Translate home runs the project check that registers the folder (Overview did before).
    notify(ctx, unknownFolder(ctx));
    return null;
  }
  return name;
}

/**
 * The registered name for a write into the project's files, or null with a notice when the tool would
 * refuse it. Fix: Edit and Import Corrections sent the folder path, and the tool now writes only a
 * project named by its registered name whose changes the owner allowed (hub.write.approval), so they
 * name the project and, when changes are not allowed yet, say so here instead of running into a
 * refusal: the approval line's Allow Changes button is the one way forward. An unknown approval (the
 * list could not be read) still runs, and the tool's answer is shown.
 */
function approvedNameOf(ctx: TabContext): string | null {
  const name = writeNameOf(ctx);
  // No folder or not registered: writeNameOf already said what to do.
  if (!name) {
    return null;
  }
  // Changes not allowed yet, or never (read-only): the same line Redo shows.
  if (refusedByApproval(ctx, rowsNow(ctx).data?.approval.approved === false)) {
    return null;
  }
  return name;
}

/**
 * One run for a set of rows: they show busy until it ends; a failed run marks them with its line; the
 * list is read again after any write. The selection file (when the args need one) is removed after.
 * `writes` makes it a write into the project and says which languages' translation files it touches
 * (RunRequest.writesLocales); absent, the run only reads.
 */
async function runFor(ctx: TabContext, rows: readonly Row[], label: string, args: string[],
                      opts: { writes?: WritesLocales; writesIn?: ProjectWrites[]; ownerGo?: boolean; temp?: string; item?: StepItem;
                        files?: string[] } = {}): Promise<RunOutcome> {
  const m = mem(ctx);
  const ids = rows.map((r) => r.id);
  m.busy = [...new Set([...m.busy, ...ids])];
  ids.forEach((id) => { delete m.errors[id]; });
  m.notice = null;
  ctx.refresh();
  // The outcome, once known: a paused run keeps its files (opts.files) for Resume; every other end removes them.
  let ended: RunOutcome | null = null;
  try {
    // Fix (review): a write is declared with its languages, so the Overview rows it touches say a run is on.
    const writes = opts.writes !== undefined
      ? { writesProject: true as const, writesLocales: opts.writes, ...(opts.writesIn ? { writesIn: opts.writesIn } : {}) } : {};
    // `item` names this step in the summary after Stop of a multi-step action (steps.ts).
    const outcome = ended = await ctx.run({ label, script: "translate", args, ...writes, log: "always",
      // Only the redo loads a model, and it is the one run of its click.
      ownerGo: !!opts.ownerGo, repeat: opts.ownerGo ? "confirm" : "never",
      // W6: a refused model run is said on this tab's own line, with Show It, not on the run bar as well.
      ...(opts.ownerGo ? { ownRefusal: true } : {}),
      // Files the run service keeps for a Resume and removes once the run ends for good (W5: the redo's selection).
      ...(opts.item ? { item: opts.item } : {}), ...(opts.files?.length ? { files: opts.files } : {}) });
    // A start that was refused never reached the run bar, so the tab says why.
    if (outcome.cause?.code === "model_busy") {
      // W6: another model run goes. Nothing is wrong, the Redo waits for it: attention, with Show It to that run.
      const fix = screenFix(outcome.cause.action, ctx, ctx.anchor ?? null);
      m.notice = { tone: "attention", text: outcome.summary, ...(fix ? { fix } : {}), ...(ctx.anchor ? { anchor: ctx.anchor } : {}) };
    } else if (["busy", "disabled", "no_tool"].includes(outcome.reason)) {
      // A refusal because the tool files are missing carries Choose Tool Folder (7.11: no warning without its fix), drawn
      // in this same card; busy and disabled have none, because waiting or leaving sample mode clears them.
      m.notice = { tone: "problem", text: outcome.summary, ...(outcome.fix ? { fix: outcome.fix } : {}),
        ...(ctx.anchor ? { anchor: ctx.anchor } : {}) };
    } else if (!outcome.ok && outcome.reason !== "cancel" && outcome.reason !== "paused" && !ollamaBlocked(outcome)) {
      // A paused redo (W5) is no failure: the paused bar says so with Resume, so its rows get no error line.
      // Stopped, or skipped after Stop (steps.ts): the rows leave the busy state without an error. The run bar
      // says Stop (with what was done and what not, past one step); "Stopped." on every row repeated it.
      // A stopped Ollama is said once, on the run bar, whose words follow it (ollamaBlocked).
      ids.forEach((id) => { m.errors[id] = outcome.summary; });
    }
    return outcome;
  } finally {
    if (opts.temp) {
      reviewHooks.removeTemp(opts.temp);
    }
    // The run service removes the files of a run that ran; a start refused before any child (busy, no tool) or a
    // thrown run never reaches it, so they are removed here too. Only a paused run keeps them for its Resume.
    if (ended?.reason !== "paused") {
      (opts.files ?? []).forEach((file) => reviewHooks.removeTemp(file));
    }
    m.busy = m.busy.filter((id) => !ids.includes(id));
    // The journal and level history live outside the watched translation files: read the list again.
    ctx.requestCheck("review", "review action");
    // The every-project list is its own check; it changed too.
    if (m.scope === "every") {
      ctx.requestCheck("review_all", "review action");
    }
    ctx.refresh();
  }
}

/** Ask first when the gear option "Ask before every file change" is on; otherwise run now. */
async function maybeAsk(ctx: TabContext, text: string, action: string, data: Action): Promise<void> {
  if (ctx.option("run.confirmWrites")) {
    ctx.askConfirm({ text, action, data });
    return;
  }
  await perform(ctx, data);
}

/** A change waiting for (or given) its go: what perform() runs. */
type Action =
  | { op: "level"; what: "approve" | "block" | "unblock" | "clear" | "reject"; ids: string[] }
  | { op: "edit"; id: string; value: string }
  /** WS27: keep an outdated text as it is (set --keep-as-is of the same text). */
  | { op: "keepAsIs"; id: string }
  | { op: "detect" }
  | { op: "restore"; ids: string[] }
  // `before` holds each chosen text as it was when asked (rowStamp), so Run Again can leave out the done ones.
  | { op: "redo"; ids: string[]; model: string | null; narrow: RedoNarrow; count: number; before: Record<string, string> }
  | { op: "queue"; ids: string[] }
  | { op: "import"; file: string; count: number; locales?: string[] }
  /** The approval button's one click: allow (true) or take back (false) changes to the named project. */
  | { op: "approveProject"; name: string; allow: boolean }
  | { op: "every"; what: EveryWhat; chip: ChipId; ids: string[] }
  | { op: "everyDetect" }
  | { op: "restoreBackup"; calls: string[][]; count: number; locales?: string[] };

/** The level changes the every-project view offers. */
type EveryWhat = "approve" | "block" | "unblock" | "clear" | "queue";

/**
 * The checks Approve accepts per chosen row (the ones its "Fails a newer check" row showed), looked up by the very
 * row objects handed to selectionJson, so a large Approve stays one pass.
 */
function acceptedOf(chosen: readonly Row[]): (item: object) => readonly string[] | null {
  const by = new Map<object, readonly string[] | null>(chosen.map((r) => [r, acceptedChecks(r)]));
  return (item) => by.get(item) ?? null;
}

/** The sentence for texts Approve left alone, by the tool's code (audit.levels.SKIP_CODES), with what to do next. */
function approveSkipLine(ctx: TabContext, code: string, n: number): string {
  const t = ctx.t;
  const count = { count: n };
  switch (code) {
    case "findings":
      return pl(n, t("1 text also fails other checks. Edit or redo it, then approve it again."),
        t("{count} texts also fail other checks. Edit or redo them, then approve them again.", count));
    case "outdated":
      return pl(n, t("1 text has changed English. Redo or edit it first."),
        t("{count} texts have changed English. Redo or edit them first.", count));
    case "locked":
      return pl(n, t("1 text is locked. Unlock it first."), t("{count} texts are locked. Unlock them first.", count));
    case "already":
      return pl(n, t("1 text was already approved."), t("{count} texts were already approved.", count));
    case "missing":
      return pl(n, t("1 text has no translation to approve. Translate it first."),
        t("{count} texts have no translation to approve. Translate them first.", count));
    case "failed":
      return pl(n, t("1 text is held back as broken. Redo or edit it first."),
        t("{count} texts are held back as broken. Redo or edit them first.", count));
    default:
      // Refused while writing: the text changed in the meantime, so the next try reads it again.
      return pl(n, t("1 text changed while it was being approved. Approve it again."),
        t("{count} texts changed while they were being approved. Approve them again.", count));
  }
}

/** The done line of Approve's Undo, worded from what `levels undo --json` answered (fix 7 of the code review). */
function approveUndoneLine(ctx: TabContext, docs: readonly unknown[]): string | null {
  const t = ctx.t;
  const c = undoCounts(docs);
  // No count in the answers: the offer's plain done line.
  if (!c) {
    return null;
  }
  const lines: string[] = [];
  // Only texts whose approval was recorded by this Approve are said to be no longer approved.
  if (c.levels) {
    lines.push(pl(c.levels, t("Undone: 1 text is no longer approved."), t("Undone: {count} texts are no longer approved.", { count: c.levels })));
  }
  // Texts that were approved already only had problems accepted; those show again.
  if (c.findings) {
    lines.push(c.levels
      ? pl(c.findings, t("1 accepted problem shows again."), t("{count} accepted problems show again.", { count: c.findings }))
      : pl(c.findings, t("Undone: 1 accepted problem shows again."), t("Undone: {count} accepted problems show again.", { count: c.findings })));
  }
  return lines.length ? lines.join(" ") : null;
}

/**
 * Say what Approve really did, in the clicked card, from the tool's report of each project it ran in. Fix (code
 * review): the line said "Approved N texts." from the count sent, although the tool skips some (an outdated text)
 * and still succeeds, and no Undo was offered after a partly refused Approve that had written other texts. Now:
 * any text written offers Undo with the real count; what was skipped is said by reason with what to do next; with
 * nothing written there is no Undo, only that line. A project without a report claims nothing (runFor's line stays).
 */
function approveResult(ctx: TabContext, chosen: readonly Row[], card: string, actionId: string,
                       runs: { project: string; report: ApproveReport | null }[]): void {
  const t = ctx.t;
  const m = mem(ctx);
  const reports = runs.filter((r): r is { project: string; report: ApproveReport } => r.report !== null);
  // No report at all (the tool did not start, or an older tool): nothing is claimed beyond runFor's own lines.
  if (!reports.length) {
    return;
  }
  // The report says it per reason below, so runFor's one failure line on every chosen row would repeat it wrongly.
  chosen.forEach((r) => { delete m.errors[r.id]; });
  const written = reports.reduce((sum, r) => sum + r.report.written, 0);
  const problems = [...new Set(reports.flatMap((r) => r.report.problems))];
  const left = reports.flatMap((r) => [...r.report.skipped, ...r.report.refused]);
  const byCode = new Map<string, number>();
  for (const item of left) {
    byCode.set(item.code, (byCode.get(item.code) ?? 0) + 1);
  }
  // A project-wide refusal is said in the tool's own sentence (it names the fix); its texts are not counted again.
  if (problems.length) {
    byCode.delete("refused");
  }
  const lines = [...[...byCode].map(([code, n]) => approveSkipLine(ctx, code, n)), ...problems];
  if (written > 0) {
    // Undo takes back exactly this action in every project that wrote something.
    const commands = reports.filter((r) => r.report.written > 0).map((r) => levelsUndoArgs(r.project, actionId));
    offerReviewUndo(ctx, card, { run: actionId, project: reports[0].project, recheck: ["review"], commands,
      text: [pl(written, t("Approved 1 text."), t("Approved {count} texts.", { count: written })), ...lines].join(" "),
      done: t("Undone."), doneOf: (docs) => approveUndoneLine(ctx, docs) });
    ctx.refresh();
    return;
  }
  // Nothing written: no Undo. Only "already approved" is plain information; any other reason names its fix.
  const attention = [...byCode.keys()].some((code) => code !== "already") || problems.length > 0;
  notify(ctx, { tone: attention ? "attention" : "neutral", text: [t("Nothing was approved."), ...lines].join(" ") });
}

/** Run one change. Rows are looked up again: one may have left the list while the bar was open. */
async function perform(ctx: TabContext, a: Action): Promise<void> {
  // A confirmed change is one action: the restore's parts and the backup read after them, or one run per
  // project, share one Stop (steps.ts).
  ctx = stepped(ctx);
  const t = ctx.t;
  const folder = folderOf(ctx);
  if (!folder) {
    return;
  }
  // Every op that writes into the project's files names it by its registered name (D30); without one
  // these ops stop here with the notice. Edit and import also stop when changes are not allowed yet
  // (fix: they sent the folder, which the tool refuses for a write). The level and redo ops keep their
  // answers as before: redo checks the approval in its preview, the level commands report per project.
  const byName = a.op === "level" || a.op === "detect" || a.op === "restore" || a.op === "redo" || a.op === "queue"
    || a.op === "edit" || a.op === "import" || a.op === "keepAsIs";
  // Keep As Is is a `set` like Edit, so it also needs changes allowed.
  const name = a.op === "edit" || a.op === "import" || a.op === "keepAsIs" ? approvedNameOf(ctx) : byName ? writeNameOf(ctx) : null;
  if (byName && !name) {
    // A corrections file waiting for this click is not needed any more.
    if (a.op === "import") {
      reviewHooks.removeTemp(a.file);
    }
    return;
  }
  const { rows } = rowsNow(ctx);
  const byIds = (ids: string[]) => pick(rows, null, ids);
  switch (a.op) {
    case "level": {
      const chosen = byIds(a.ids);
      const n = chosen.length;
      const labels = { approve: pl(n, t("Approving 1 text"), t("Approving {count} texts", { count: n })),
        block: pl(n, t("Locking 1 text"), t("Locking {count} texts", { count: n })),
        unblock: pl(n, t("Unlocking 1 text"), t("Unlocking {count} texts", { count: n })),
        clear: pl(n, t("Showing English for 1 text"), t("Showing English for {count} texts", { count: n })),
        reject: pl(n, t("Rejecting the meaning of 1 text"), t("Rejecting the meaning of {count} texts", { count: n })) };
      // Fix (code review): Approve of a "Fails a newer check" text was refused (its hard finding) and recorded no
      // acceptance, so the text stayed in that group and the Translate home kept counting it. Those texts now name
      // the checks their row showed, so the approval accepts exactly those problems and no other.
      const approving = a.what === "approve";
      const temp = reviewHooks.writeTemp("select.json", selectionJson(chosen, approving ? acceptedOf(chosen) : undefined));
      // Approve is reversible (level history and acceptances), so it offers Undo (owner ruling: Undo, not confirm).
      const actionId = approving ? reviewHooks.newActionId() : undefined;
      const outcome = await runFor(ctx, chosen, labels[a.what], levelArgs(a.what, name!, temp, actionId),
        { writes: levelWrites(a.what, chosen), temp });
      // Only Approve reports what it wrote; the other level changes keep runFor's lines.
      if (actionId) {
        // The result shows in the card of the click (style guide 7.14); without one, the row or the action bar.
        approveResult(ctx, chosen, ctx.anchor ?? (n === 1 ? "row:" + chosen[0].id : "actions"), actionId,
          [{ project: name!, report: parseApproveReport(outcome.json) }]);
      }
      return;
    }
    case "edit": {
      const row = byIds([a.id])[0];
      if (!row) {
        notify(ctx, { tone: "neutral", text: t("That text is no longer in the list. Nothing was saved.") });
        return;
      }
      const outcome = await runFor(ctx, [row], t("Saving the new text"), editArgs(name!, row, a.value), { writes: [row.locale] });
      // Plan 6b and 9.8: the save kept a backup (set.v1 backup_run), so the row offers Undo of exactly it.
      // No backup run (the same text again, nothing changed) means nothing to take back, so no Undo.
      const run = outcome.ok ? backupRunOf(outcome.json) : null;
      if (run) {
        const where = { key: row.key, language: reviewHooks.languageName(row.locale) };
        offerReviewUndo(ctx, "row:" + row.id, { run, project: name!, includeProtected: true, recheck: ["review"],
          text: t("Saved {key} ({language}). The old text is kept as a backup.", where),
          done: t("Undone: {key} ({language}) is back as it was before the save.", where) });
        ctx.refresh();
      }
      return;
    }
    case "keepAsIs": {
      const row = byIds([a.id])[0];
      // The row left the list, or holds no text to keep, while the bar was open: nothing is saved.
      if (!row || row.value === null) {
        notify(ctx, { tone: "neutral", text: t("That text is no longer in the list. Nothing was saved.") });
        return;
      }
      await runFor(ctx, [row], t("Keeping the text as it is"), keepAsIsArgs(name!, row, row.value), { writes: [row.locale] });
      return;
    }
    case "detect":
      await runFor(ctx, [], t("Marking texts whose English changed"), detectArgs(name!),
        // Only the review marks change: no translation file is written.
        { writes: [] });
      return;
    case "restore": {
      const chosen = byIds(a.ids).filter((r) => r.entry !== null);
      await runFor(ctx, chosen, pl(chosen.length, t("Putting back 1 old text"), t("Putting back {count} old texts", { count: chosen.length })),
        restoreArgs(name!, chosen),
        { writes: localesOf(chosen) });
      return;
    }
    case "redo": {
      // Work item 18b: a redo translates too, so the project's steps set to run before a translation run go first.
      // Fix: only the Translate tab ran them, so a redo could translate old text. A failed one stops the redo here,
      // with its reason and log in this tab's notice line.
      // W6: a redo that would be refused (another model run goes) skips those steps, which only prepare texts for a
      // run that cannot start; the redo below is still asked for, so its refusal and Show It reach this tab's line.
      const prior: BeforeOutcome = ctx.modelBusy?.() ? { ok: true } : await runBeforeSteps(ctx);
      // Stopped on the steps' run bar: the bar says so, and no redo starts; a problem line would only repeat it.
      if (!prior.ok && prior.stopped) {
        ctx.refresh();
        return;
      }
      if (!prior.ok) {
        notify(ctx, { tone: "problem", text: prior.line, ...(prior.log ? { ref: ctx.ref(prior.log), refLabel: ctx.t("Open Log") } : {}) });
        return;
      }
      const chosen = byIds(a.ids);
      const temp = reviewHooks.writeTemp("select.json", selectionJson(chosen));
      // The one run that loads a model: the owner go-ahead goes to this child only, from this click.
      // W5: a redo pauses and resumes like a translation run. Resume runs the same args, so the selection file is
      // handed to the run service (files), which keeps it while the run waits paused, instead of runFor removing it
      // at once; and the start time goes along so Resume skips the texts already redone (reviewHooks.now: tests).
      await runFor(ctx, chosen, pl(a.count, t("Redoing 1 text"), t("Redoing {count} texts", { count: a.count })),
        redoRunArgs(name!, temp, a.model, a.narrow, reviewHooks.now().toISOString()),
        { writes: localesOf(chosen), ownerGo: true, files: [temp] });
      return;
    }
    case "queue": {
      const chosen = byIds(a.ids);
      const temp = reviewHooks.writeTemp("select.json", selectionJson(chosen));
      await runFor(ctx, chosen, pl(chosen.length, t("Marking 1 text for the next run"),
        t("Marking {count} texts for the next run", { count: chosen.length })), queueArgs(name!, temp),
        { writes: levelWrites("queue", chosen), temp });
      return;
    }
    case "import": {
      const outcome = await runFor(ctx, [], pl(a.count, t("Importing 1 correction"), t("Importing {count} corrections", { count: a.count })),
        importArgs(name!, a.file, false),
        // Hardening: every language was marked. The corrections name their languages; an action from an
        // older confirm (no list) still marks every language.
        { writes: a.locales?.length ? a.locales : "all", temp: a.file });
      // Plan 6b and 9.8 (R-P10): the import kept a backup under its run id, so the more-actions card offers
      // Undo of exactly that run. Exit 1 only says some rows need a person; the written part still has its
      // backup. An import that wrote nothing has nothing to take back.
      const run = outcome.code === 0 || outcome.code === 1 ? importRunOf(outcome.json) : null;
      const written = importChangesOf(outcome.json) ?? a.count;
      if (run && written > 0) {
        offerReviewUndo(ctx, "more", { run, project: name!, includeProtected: true, recheck: ["review"],
          text: pl(written, t("Wrote 1 corrected text. The old text is kept as a backup."),
            t("Wrote {count} corrected texts. The old texts are kept as a backup.", { count: written })),
          done: t("Undone: the corrected texts are back as they were before the import.") });
        ctx.refresh();
      }
      return;
    }
    case "approveProject": {
      // Fix: a refused approval said nothing on this tab (no row to mark), only the run bar's
      // "did not finish". The notice now says what changed, or the tool's own reason.
      const m = mem(ctx);
      m.notice = null;
      ctx.refresh();
      const result = await changeApproval(ctx, a.name, a.allow);
      // Success adds no notice (one fact, once): the approval row already shows the new state. Only a
      // refusal gets one, because it carries the tool's reason and the log.
      if (result.ok) {
        ctx.refresh();
      } else {
        notify(ctx, { tone: "problem", text: result.line, ...(result.log ? { ref: ctx.ref(result.log), refLabel: ctx.t("Open Log") } : {}) });
      }
      return;
    }
    case "every":
      await performEvery(ctx, a);
      return;
    case "everyDetect":
      await runFor(ctx, [], t("Marking texts whose English changed in every project"), detectAllArgs(),
        // Review marks only, in every project: no translation file is written.
        { writes: [] });
      return;
    case "restoreBackup": {
      const label = pl(a.count, t("Putting back 1 text from the backup"), t("Putting back {count} texts from the backup", { count: a.count }));
      // Each call is one item of the summary after Stop, named before the first run (steps.ts). Fix (review): a
      // file split into several calls counted as one item, so "done" could hide a part not put back.
      const items = restoreItems(ctx, a.calls);
      plan(ctx, items);
      // The restore section's own line says what to do after a Stop (read the backup again, beside that button),
      // so the run bar gives the counts only: one instruction, once.
      nextStep(ctx, "");
      for (const [index, args] of a.calls.entries()) {
        // A failed part stops the rest: the run bar and the log say what happened.
        // Hardening: every language was marked. The preview's chosen texts name their languages; only those
        // are marked (an action without the list still marks every language).
        if (!(await runFor(ctx, [], label, args, { writes: a.locales?.length ? a.locales : "all", item: items[index] })).ok) {
          break;
        }
      }
      // The texts changed, so the preview is read again for the same backup (after Stop the read is not
      // started; loadRestore then says so, with the button that reads it again).
      await loadRestore(ctx, mem(ctx).restore.run);
      return;
    }
  }
}

/**
 * Each restore call as one item of the summary after Stop, by its place in the list (two calls can name the same
 * file). Shown by its file and language; a file split into several calls (many texts) also says which part.
 */
function restoreItems(ctx: TabContext, calls: readonly string[][]): StepItem[] {
  const value = (args: readonly string[], flag: string) => args.find((a) => a.startsWith(flag))?.slice(flag.length) ?? "";
  // The file and language of each call; the whole backup in one call has neither.
  const where = calls.map((args) => {
    const resource = value(args, "--resource=");
    return resource ? `${path.basename(resource)} (${reviewHooks.languageName(value(args, "--locale="))})` : ctx.t("The whole backup");
  });
  const parts = new Map<string, number>();
  where.forEach((w) => parts.set(w, (parts.get(w) || 0) + 1));
  const seen = new Map<string, number>();
  return where.map((w, index) => {
    const part = (seen.get(w) || 0) + 1;
    seen.set(w, part);
    const total = parts.get(w) || 1;
    return { id: String(index), name: total > 1 ? ctx.t("{file}, part {part} of {parts}", { file: w, part, parts: total }) : w };
  });
}

/**
 * The languages whose translation files a level change writes. Review fix: every level change declared its
 * rows' languages, so marking texts showed their language rows as being written. Only "Use English" (clear)
 * removes values through the catalog writer; approve, lock, unlock and queue append review marks to the
 * project's levels.jsonl and leave the translation files alone (hub/audit/levels.py apply).
 */
export function levelWrites(what: EveryWhat | "reject", rows: readonly { locale: string }[]): WritesLocales {
  // Reject Meaning removes the value through the catalog writer too (C12 point 3).
  return what === "clear" || what === "reject" ? localesOf(rows) : [];
}

/**
 * Where an every-project level change writes translation files: per project folder, the languages of its
 * rows (levelWrites: none unless Use English). Hardening: the declaration was by language code alone, so
 * the open project's rows of the same languages were marked even when the run wrote other projects, and
 * a folder change during the run marked the wrong project. Rows of a project whose folder the tool's list
 * does not give are left out: they cannot be placed, and guessing would mark the wrong rows.
 */
function writesIn(ctx: TabContext, what: EveryWhat, rows: readonly Row[]): ProjectWrites[] {
  const folders = rowsNow(ctx).data?.approval.folders ?? {};
  const byProject = new Map<string, Row[]>();
  rows.forEach((r) => r.project && byProject.set(r.project, [...(byProject.get(r.project) ?? []), r]));
  const out: ProjectWrites[] = [];
  for (const [project, part] of byProject) {
    const folder = folders[project];
    const locales = levelWrites(what, part);
    // levelWrites gives a list here (never "all"); an empty list writes nothing in that project.
    if (folder && Array.isArray(locales) && locales.length) {
      out.push({ folder, locales });
    }
  }
  return out;
}

/** The run bar label of a level change that spans projects. */
function everyLabel(ctx: TabContext, what: EveryWhat, n: number): string {
  const t = ctx.t;
  return {
    approve: pl(n, t("Approving 1 text"), t("Approving {count} texts", { count: n })),
    block: pl(n, t("Locking 1 text"), t("Locking {count} texts", { count: n })),
    unblock: pl(n, t("Unlocking 1 text"), t("Unlocking {count} texts", { count: n })),
    clear: pl(n, t("Showing English for 1 text"), t("Showing English for {count} texts", { count: n })),
    queue: pl(n, t("Marking 1 text for the next run"), t("Marking {count} texts for the next run", { count: n })),
  }[what];
}

/**
 * A level change in the every-project view. With nothing ticked, one --all-projects command over the
 * chip's level; ticked rows (or the group with no level) go project by project with a selection file,
 * since a selection names no project (the command refuses it with --all-projects).
 */
async function performEvery(ctx: TabContext, a: Extract<Action, { op: "every" }>): Promise<void> {
  // One run per project: Stop on one project's run starts no further project's (steps.ts).
  ctx = stepped(ctx);
  const chosen = pick(rowsNow(ctx).rows, a.chip, a.ids);
  if (!chosen.length) {
    notify(ctx, { tone: "neutral", text: ctx.t("Those texts are no longer in the list. Nothing was changed.") });
    return;
  }
  // One --all-projects command covers every language, so with a language chosen the chosen rows go by selection.
  const whole = a.ids.length || mem(ctx).language ? null : everyLevelArgs(a.what, a.chip);
  if (whole) {
    await runFor(ctx, chosen, everyLabel(ctx, a.what, chosen.length), whole,
      { writes: levelWrites(a.what, chosen), writesIn: writesIn(ctx, a.what, chosen) });
    return;
  }
  const projects = [...new Set(chosen.map((r) => r.project!))];
  // Each project is one item of the summary after Stop, named before the first run (steps.ts).
  plan(ctx, projects.map((project) => ({ id: project, name: project })));
  // Fix (code review): Approve here sent no accepted checks and no action id, so a "Fails a newer check" text was
  // refused and nothing offered Undo. One action id covers every project of this click, as on the one-project view.
  const actionId = a.what === "approve" ? reviewHooks.newActionId() : undefined;
  const runs: { project: string; report: ApproveReport | null }[] = [];
  for (const project of projects) {
    const part = chosen.filter((r) => r.project === project);
    const temp = reviewHooks.writeTemp("select.json", selectionJson(part, actionId ? acceptedOf(part) : undefined));
    // The registered name, not a folder: only a name may be written to (D30).
    const args = a.what === "queue" ? queueArgs(project, temp) : levelArgs(a.what, project, temp, actionId);
    // One project refused (not allowed yet) does not stop the others; its rows show why.
    const outcome = await runFor(ctx, part, everyLabel(ctx, a.what, part.length), args,
      { writes: levelWrites(a.what, part), writesIn: writesIn(ctx, a.what, part), temp, item: { id: project, name: project } });
    runs.push({ project, report: actionId ? parseApproveReport(outcome.json) : null });
  }
  // Approve says what it wrote in every project, with one Undo over all of them.
  if (actionId) {
    approveResult(ctx, chosen, ctx.anchor ?? "actions", actionId, runs);
  }
}

/** Ask before a change in the every-project view: it always asks, since it spans projects. */
function askEvery(ctx: TabContext, what: EveryWhat, args: unknown): void {
  const t = ctx.t;
  const { chip, ids } = picked(args);
  const chosen = chip ? pick(rowsNow(ctx).rows, chip, ids) : [];
  if (!chip || !chosen.length) {
    notify(ctx, { tone: "neutral", text: t("Nothing to change: none of the chosen texts can take this action.") });
    return;
  }
  const n = chosen.length;
  const values = { count: n, projects: new Set(chosen.map((r) => r.project)).size };
  const [one, many, action] = {
    approve: [t("Approve 1 text? Only projects you allowed changes to are changed."),
      t("Approve {count} texts (projects: {projects})? Only projects you allowed changes to are changed.", values),
      pl(n, t("Approve 1 Text"), t("Approve {count} Texts", values))],
    block: [t("Lock 1 text? Only projects you allowed changes to are changed."),
      t("Lock {count} texts (projects: {projects})? Only projects you allowed changes to are changed.", values),
      pl(n, t("Lock 1 Text"), t("Lock {count} Texts", values))],
    unblock: [t("Unlock 1 text? Only projects you allowed changes to are changed."),
      t("Unlock {count} texts (projects: {projects})? Only projects you allowed changes to are changed.", values),
      pl(n, t("Unlock 1 Text"), t("Unlock {count} Texts", values))],
    clear: [t("Remove the translation of 1 text so the app shows English? A backup is kept. Only projects you allowed changes to are changed."),
      t("Remove the translation of {count} texts (projects: {projects}) so the apps show English? A backup is kept. Only projects you allowed changes to are changed.", values),
      pl(n, t("Use English for 1 Text"), t("Use English for {count} Texts", values))],
    queue: [t("Mark 1 text to be translated again? Only projects you allowed changes to are changed."),
      t("Mark {count} texts (projects: {projects}) to be translated again? Only projects you allowed changes to are changed.", values),
      pl(n, t("Mark 1 Text"), t("Mark {count} Texts", values))],
  }[what];
  // Owner ruling: every one of these changes keeps a backup or is undone by its opposite action, so the button's
  // click is the go-ahead (direct). The sentence about allowed projects is the approval line's own message.
  ctx.askConfirm({ text: pl(n, one, many), action, data: { op: "every", what, chip, ids } as Action, direct: true });
}

/** Read the preview of one backup (read only); the section asks by itself when opened or changed. */
async function loadRestore(ctx: TabContext, wanted: string): Promise<void> {
  // Fix: the backup read is followed by the singular-wording read, two runs in one action, so they share one Stop and
  // a stopped first read starts no second one (steps.ts; the multi-step guard requires this).
  ctx = stepped(ctx);
  const m = mem(ctx);
  const folder = ctx.project?.folder;
  const runs = dataOf(ctx.check<ReviewCheck>("review")).data?.backups ?? [];
  if (!folder || !runs.length || m.restore.loading) {
    ctx.refresh();
    return;
  }
  // Only a run the check listed is read: the webview cannot name any other.
  const run = runs.some((r) => r.run === wanted) ? wanted : runs[0].run;
  m.restore = { run, preview: null, loading: true, error: null };
  // The singular-wording read belongs to the same backup. Fix (code review): it was always emptied here, so the card
  // vanished and came back on every reload (after Restore, Undo or Read Backup Again). The same run's card now stays
  // until the new read returns; only another run's card is dropped, so a card never shows another run's texts.
  if (m.singular.run !== run) {
    m.singular = { run, preview: null, error: null };
  }
  ctx.refresh();
  // `auto`: opening or changing the section (or a finished restore) reads this by itself, so it is not a
  // use of the tool. Fix: it was counted toward the rating request like a run the user asked for.
  const outcome = await ctx.run({ label: ctx.t("Reading the backup"), script: "translate",
    // The card's status line says a failed read with Read Backup Again and its log, so the run bar steps aside.
    args: restorePreviewArgs(folder, run), log: "onFailure", auto: true, resultInTab: true });
  // The read was not started because the restore before it was stopped (steps.ts): the old preview no longer
  // matches the files, so it is dropped and the line names the fix (the section's Read Backup Again button reads it again).
  if (skipped(outcome)) {
    m.restore = { run, preview: null, loading: false,
      // The Stop itself is said on the run bar (with what was put back and what not); this line says only why
      // the list is gone and what brings it back.
      error: ctx.t("This list is from before the restore. Press Read Backup Again to see what is left.") };
    // The kept singular card is as old as the dropped list, so it goes with it.
    m.singular = { run, preview: null, error: null };
    ctx.refresh();
    return;
  }
  const preview = outcome.ok ? parseRestorePreview(outcome.json) : null;
  m.restore = { run, preview, loading: false, error: preview ? null : outcome.summary, log: preview ? null : outcome.log };
  // An unreadable backup has no singular wording to offer; the kept card must not outlive the failed read.
  if (!preview) {
    m.singular = { run, preview: null, error: null };
  }
  ctx.refresh();
  // Only a readable backup can have dropped singular wording to put back.
  if (preview) {
    await loadSingular(ctx, run);
  }
}

/**
 * Read what Restore Dropped Singular Wording would put back for one backup (read only). Asked by itself after the
 * backup is read, so the card and its button appear only when the tool found texts: a button for nothing, or a
 * warning without its fix, is never drawn.
 */
async function loadSingular(ctx: TabContext, run: string): Promise<void> {
  const m = mem(ctx);
  const folder = ctx.project?.folder;
  if (!folder) {
    return;
  }
  // Fix (code review): two reads of the SAME run can overlap (Read Backup Again while one is out); the run check below
  // cannot tell them apart, so an older answer could land after the newer one. Each read takes a number and only the
  // newest read's answer is kept.
  const seq = ((ctx.memory.singularSeq as number | undefined) ?? 0) + 1;
  ctx.memory.singularSeq = seq;
  // `auto`: read by itself, not a use of the tool (as the backup read above).
  const outcome = await ctx.run({ label: ctx.t("Reading the dropped singular wording"), script: "translate",
    args: singularPreviewArgs(folder, run), log: "onFailure", auto: true });
  // The section moved to another backup meanwhile, or a newer read of this one was started: this answer is not for it.
  if (m.restore.run !== run || ctx.memory.singularSeq !== seq) {
    return;
  }
  // A read skipped because a restore was stopped (steps.ts) is no failure: the next backup read asks again.
  if (skipped(outcome)) {
    m.singular = { run, preview: null, error: null };
    ctx.refresh();
    return;
  }
  const preview = outcome.ok ? parseSingularPreview(outcome.json) : null;
  m.singular = { run, preview, error: preview ? null : outcome.summary, log: preview ? null : outcome.log };
  ctx.refresh();
}

/**
 * Put back the dropped singular wording of the picked backup: one click, one backup, then Undo in the same card
 * (owner ruling: a reversible write runs on its click and offers Undo). The write is a run of its own, so Undo
 * takes back exactly these texts and leaves the rest of the backup's run alone.
 */
async function applySingular(ctx: TabContext): Promise<void> {
  // Fix: the write is followed by the backup re-read (two reads), so all share the action's one Stop (steps.ts).
  ctx = stepped(ctx);
  const t = ctx.t;
  const m = mem(ctx);
  const name = writeNameOf(ctx);
  const preview = m.singular.preview;
  // The Restore button is drawn only with texts to put back; a click after the list changed says so.
  if (!name || !preview || !preview.items.length || m.singular.run !== m.restore.run) {
    if (name) {
      notify(ctx, { tone: "neutral", text: t("Nothing to put back: the dropped singular wording is no longer listed."), anchor: "restore" });
    }
    return;
  }
  const count = preview.items.length;
  // The languages of the texts written, so their rows show the run is writing them.
  const locales = [...new Set(preview.items.map((i) => i.locale))];
  const outcome = await runFor(ctx, [], pl(count, t("Putting back the singular wording of 1 text"),
    t("Putting back the singular wording of {count} texts", { count })), singularApplyArgs(name, m.restore.run), { writes: locales });
  const applied = outcome.code === 0 || outcome.code === 1 ? parseSingularApplied(outcome.json) : null;
  // Exit 1 means some texts were refused; the written ones still have their backup, so Undo is offered for them.
  if (applied && applied.restored > 0) {
    offerReviewUndo(ctx, "restore", { run: applied.run, project: name, includeProtected: true, recheck: ["review"],
      text: pl(applied.restored, t("Put back the singular wording of 1 text. The old text is kept as a backup."),
        t("Put back the singular wording of {count} texts. The old texts are kept as a backup.", { count: applied.restored })),
      done: t("Undone: the texts are back as they were before the singular wording was put back."), locales });
  }
  // The tool answered but wrote nothing (every text refused): without a line the click looked like it did nothing
  // (code review: silent outcome). The line names the cause and the fix: read the backup again to see what is left.
  if (applied && applied.restored === 0) {
    // Fix (code review): the tone was "warn", which Notice does not have; "attention" is the level, and the line names its fix.
    notify(ctx, { tone: "attention", anchor: "restore",
      text: t("Nothing was put back: every text was refused, usually because it changed after the backup. Press Read Backup Again to see what is left.") });
  }
  // The texts changed, so the backup is read again; what was put back leaves the list.
  await loadRestore(ctx, m.restore.run);
}

/**
 * Read the earlier redos for the filters (read only). The card asks by itself when opened or when a filter
 * changes. The run must be one this card has seen and the decision one the tool knows: the webview cannot
 * name any other.
 */
async function loadPast(ctx: TabContext, args: unknown): Promise<void> {
  const m = mem(ctx);
  const folder = ctx.project?.folder;
  const a = (args || {}) as Record<string, unknown>;
  if (!folder || m.past.loading) {
    ctx.refresh();
    return;
  }
  const run = typeof a.run === "string" && m.past.runs.includes(a.run) ? a.run : "";
  const decision = (REDO_DECISIONS as readonly unknown[]).includes(a.decision) ? a.decision as RedoDecision : "";
  m.past = { ...m.past, run, decision, entries: null, loading: true, error: null };
  ctx.refresh();
  // `auto`: opening the card or changing a filter reads by itself; it is not a use of the tool.
  const outcome = await ctx.run({ label: ctx.t("Reading the earlier redos"), script: "translate",
    // The card's status line says a failed read with Try Again and its log, so the run bar steps aside.
    args: redoReviewArgs(folder, run, decision || null), log: "onFailure", auto: true, resultInTab: true });
  const entries = outcome.ok ? parsePastRedos(outcome.json) : null;
  // The runs the card offers come from reads of every run, so a filtered read never shortens the list.
  const seen = new Set(m.past.runs);
  for (const e of entries ?? []) {
    if (e.runId) {
      seen.add(e.runId);
    }
  }
  m.past = { run, decision, entries, loading: false, error: entries ? null : outcome.summary, runs: [...seen],
    log: entries ? null : outcome.log };
  ctx.refresh();
}

/** Restore the ticked texts of the previewed backup (none ticked: all that can be): ask first. */
function askRestore(ctx: TabContext, args: unknown): void {
  const t = ctx.t;
  const preview = mem(ctx).restore.preview;
  const { data } = dataOf(ctx.check<ReviewCheck>("review"));
  const includeProtected = (args as Record<string, unknown> | null)?.includeProtected === true;
  // Writing needs the project's registered name: a project named by folder is never written (D30).
  const name = data?.approval.name;
  if (!preview) {
    notify(ctx, { tone: "neutral", text: t("The backup has not been read yet. Wait for its texts to appear, then press Restore again.") });
    return;
  }
  if (!name) {
    // W9: the Translate home runs the project check that registers the folder (Overview did before).
    notify(ctx, unknownFolder(ctx));
    return;
  }
  const { count, calls, locales } = restoreCalls(name, preview, picked(args).ids, includeProtected);
  if (!count) {
    const personal = !includeProtected && preview.items.some((i) => restorable(i, true));
    notify(ctx, { tone: personal ? "attention" : "neutral", text: personal
      ? t("Only texts a person wrote or accepted can be put back. Tick \"Also replace texts a person wrote or accepted\".")
      : t("Nothing to put back: the chosen texts already match or have changed since.") });
    return;
  }
  ctx.askConfirm({ text: pl(count, t("Put back 1 text as it was before that run? A backup of the current text is kept."),
    t("Put back {count} texts as they were before that run? A backup of the current texts is kept.", { count })),
  action: pl(count, t("Restore 1 Text"), t("Restore {count} Texts", { count })), data: { op: "restoreBackup", calls, count, locales } as Action,
  // Owner ruling: a backup of the current text is kept, so the Restore click is the go-ahead.
  direct: true });
}

/** The language names of rows, for a confirmation ("German and French", or "5 languages"). */
function languagesOf(ctx: TabContext, rows: readonly Row[]): string {
  const codes = [...new Set(rows.map((r) => r.locale))];
  if (codes.length > 3) {
    return ctx.t("{count} languages", { count: codes.length });
  }
  const names = codes.map((c) => reviewHooks.languageName(c));
  return names.length <= 1 ? names.join("") : ctx.t("{first} and {last}", { first: names.slice(0, -1).join(", "), last: names[names.length - 1] });
}

/**
 * The model a redo uses: always the one model setting of Setup > Engine (UI plan 4.8, item 16), so no --model.
 * Fix: Review had its own model picker, a second place to choose the model beside Engine; a model sent by an
 * older screen is ignored. Trying another model is This PC > Models.
 */
function chosenModel(_ctx: TabContext, _args: unknown): string | null {
  return null;
}

/**
 * The redo's "Made by" and "Found in" filters from the screen's choice. A maker is passed on only when
 * one of the listed texts has it, and a place only when it is one the tool knows, so the webview cannot
 * name anything else.
 */
function chosenNarrow(ctx: TabContext, args: unknown): RedoNarrow {
  const a = (args || {}) as Record<string, unknown>;
  const oldModel = typeof a.oldModel === "string" && oldModelsOf(rowsNow(ctx).rows).some((m) => m.tag === a.oldModel) ? a.oldModel : null;
  const source = (REDO_SOURCES as readonly unknown[]).includes(a.source) ? a.source as RedoSource : null;
  return { oldModel, source };
}

/** Redo: preview the chosen rows (no model), then ask. With translation runs off, mark them for the next run. */
async function redo(ctx: TabContext, args: unknown): Promise<void> {
  const t = ctx.t;
  // The preview reports whether the run may write, and the CLI answers "no" for any folder path (D30),
  // so the preview and the run both name the registered project.
  const name = writeNameOf(ctx);
  if (!name) {
    return;
  }
  const { chip, ids } = picked(args);
  // Approved and locked texts are never redone by a machine (C12); they are left out here as the CLI would.
  const chosen = pick(rowsNow(ctx).rows, chip, ids).filter((r) => !r.chips.includes("approved") && !r.chips.includes("locked"));
  if (!chosen.length) {
    notify(ctx, { tone: "neutral", text: t("Nothing to redo: the chosen texts are approved or locked.") });
    return;
  }
  await askRedo(ctx, name, chosen, () => ({ model: chosenModel(ctx, args), narrow: chosenNarrow(ctx, args) }));
}

/** What a redo's own text looked like when asked: a redo gives it a new journal entry or another value. */
function rowStamp(r: Row): string {
  return JSON.stringify([r.entry, r.value]);
}

/**
 * Preview the redo of *chosen* (no model) and ask, with the count the preview names. With translation runs
 * off, ask to mark the texts for the next run instead. `again`: asked by Run Again, so the preview leaves
 * the card's offer in place. Returns false when the preview says there is nothing a machine may replace.
 */
async function askRedo(ctx: TabContext, name: string, chosen: Row[], options: () => { model: string | null; narrow: RedoNarrow },
                       again = false): Promise<boolean> {
  const t = ctx.t;
  if (!ctx.translation) {
    const n = chosen.length;
    const text = pl(n, t("Mark 1 text to be translated again in the next run?"),
      t("Mark {count} texts to be translated again in the next run?", { count: n }));
    const action = pl(n, t("Mark 1 Text"), t("Mark {count} Texts", { count: n }));
    const data: Action = { op: "queue", ids: chosen.map((r) => r.id) };
    // Run Again only asks: without this its click could write at once when "Ask before every file change" is off.
    if (again) {
      ctx.askConfirm({ text, action, data });
    } else {
      await maybeAsk(ctx, text, action, data);
    }
    return true;
  }
  const { model, narrow } = options();
  const temp = reviewHooks.writeTemp("select.json", selectionJson(chosen));
  const m = mem(ctx);
  m.notice = null;
  m.busy = chosen.map((r) => r.id);
  ctx.refresh();
  let facts: ReturnType<typeof previewFacts> = null;
  let refused = "";
  // The log of a refused preview, so the notice can open it.
  let refusedLog: string | null = null;
  try {
    // The preview names the count the run will really do and what the project's own generator would undo.
    const outcome = await ctx.run({ label: pl(chosen.length, t("Preparing the redo of 1 text"),
      t("Preparing the redo of {count} texts", { count: chosen.length })),
      // A refusal is said on the tab's own line with Open Log (below), so the run bar steps aside after the run.
      script: "translate", args: redoPreviewArgs(name, temp, model, narrow), log: "always", keepOffer: again, resultInTab: true });
    if (outcome.ok && outcome.log) {
      try {
        facts = previewFacts(reviewHooks.readText(outcome.log));
      } catch {
        // The log could not be read back: the confirmation uses the screen's own count.
        facts = null;
      }
    }
    refused = outcome.ok ? "" : outcome.summary;
    refusedLog = outcome.ok ? null : outcome.log ?? null;
  } finally {
    reviewHooks.removeTemp(temp);
    m.busy = [];
  }
  if (refused) {
    notify(ctx, { tone: "problem", text: refused, ...(refusedLog ? { ref: ctx.ref(refusedLog), refLabel: t("Open Log") } : {}) });
    return true;
  }
  const count = facts ? facts.count : chosen.length;
  if (facts && count === 0) {
    notify(ctx, { tone: "neutral", text: t("Nothing to redo: none of the chosen texts can be replaced by a machine.") });
    return false;
  }
  const modelName = model ? modelLabel(model) : facts?.models.length ? facts.models.map(modelLabel).join(", ")
    : modelPicker(enginesData(ctx)).defaultTag ? modelLabel(modelPicker(enginesData(ctx)).defaultTag!) : t("the default model");
  const where = { count, languages: languagesOf(ctx, chosen), model: modelName };
  let text = pl(count, t("Redo 1 text in {languages} with {model}? The old text stays until the new one passes every check.", where),
    t("Redo {count} texts in {languages} with {model}? The old text stays until the new one passes every check.", where));
  if (facts && facts.atRisk > 0) {
    text += " " + pl(facts.atRisk, t("The project's own generator would put back 1 of them."),
      t("The project's own generator would put back {count} of them.", { count: facts.atRisk }));
  }
  // A redo the CLI would refuse is not offered: the approval line says how to allow it.
  if (facts && refusedByApproval(ctx, !facts.approved)) {
    return true;
  }
  const before = Object.fromEntries(chosen.map((r) => [r.id, rowStamp(r)]));
  ctx.askConfirm({ text, action: pl(count, t("Redo 1 Text"), t("Redo {count} Texts", { count })),
    data: { op: "redo", ids: chosen.map((r) => r.id), model, narrow, count, before },
    // Owner ruling: the old text stays until the new one passes every check, so the Redo click is the go-ahead.
    // Run Again's re-ask (outside an op handler) is still drawn as a card.
    direct: true });
  return true;
}

/**
 * Run Again of a redo. The blocked run may have redone part of its texts before Ollama stopped, so the
 * old question (its texts and its count) is not asked again. Only the texts that are still as they were are
 * previewed and asked about, with the preview's own count. Fix: the repeat redid finished texts a second
 * time and named the old count.
 */
async function redoAgain(ctx: TabContext, a: Extract<Action, { op: "redo" }>, failedAt: string): Promise<RepeatResult> {
  const t = ctx.t;
  // The blocked texts are this project's: the every-project list names them differently.
  if (mem(ctx).scope === "every") {
    notify(ctx, { tone: "neutral", text: t("Switch the list back to this project, then press Run Again.") });
    return;
  }
  // Only a list read after the run ended knows which texts it already redid.
  const check = ctx.check<ReviewCheck>("review");
  if (!check?.ok || Date.parse(check.startedAt ?? check.at) < Date.parse(failedAt)) {
    ctx.requestCheck("review", "run again");
    notify(ctx, { tone: "neutral", text: t("The list of texts is being read again after that run. Press Run Again once it is back.") });
    return;
  }
  const left = pick(rowsNow(ctx).rows, null, a.ids)
    .filter((r) => !r.chips.includes("approved") && !r.chips.includes("locked") && rowStamp(r) === a.before?.[r.id]);
  if (!left.length) {
    notify(ctx, { tone: "neutral", text: t("Nothing left to redo: each of those texts has since been redone, changed, approved, locked or removed from the list.") });
    return "spent";
  }
  const name = writeNameOf(ctx);
  if (!name) {
    return;
  }
  // The model and filters are the blocked run's own, not what the pickers show now.
  if (!(await askRedo(ctx, name, left, () => ({ model: a.model, narrow: a.narrow }), true))) {
    return "spent";
  }
}

/** A checked corrections file ready to import: the temp file, its count and languages, and the question to ask. */
export interface ImportPlan {
  file: string;
  count: number;
  locales: string[];
  ask: string;
  action: string;
}

/** What a tab shows for an import step: a line with its tone, or null to clear the last one. */
export type ImportSay = (line: { tone: "problem" | "attention" | "neutral"; text: string; log?: string | null } | null) => void;

/**
 * What a tab changes in the shared import (item 10 of the Problems walk): its own wording for a file that is not a
 * corrections file and for one with no corrected text (Review's lines name its spreadsheet export and column, which
 * Problems' Export for AI does not have), and `checked`, told the read-only check's document whenever it was read, so
 * the tab can list the rows left out even when nothing is left to write. Every field is optional: Review passes none.
 */
export interface ImportOptions {
  notFile?: (file: string) => string;
  empty?: (file: string) => string;
  checked?: (json: unknown) => void;
  /** The line for a file that cannot be read, in the tab's words (with its fix). */
  unreadable?: (reason: string) => string;
  /**
   * The line for a check that did not finish. A tab that gives it says the failure itself, so the check's run bar
   * shows only progress and the line carries the log.
   */
  failed?: (reason: string) => string;
  /**
   * A file to import instead of asking with the picker (Problems' Paste Fixes: an AI's answer from the clipboard,
   * saved to a temp file), and the name the lines call it by. Absent: the picker asks, as before.
   */
  file?: { path: string; name: string };
}

/**
 * The shared Import Corrections handler (Review and Problems, plan 4.7a R-P10): pick the file, turn it into corrections,
 * preview it (read only), and return the question to ask, or null after saying why there is nothing to import. Each
 * tab asks with its own confirm data, so the import runs from the tab that started it.
 */
export async function prepareImport(ctx: TabContext, project: string, say: ImportSay, origin: ImportOrigin = "person",
  options: ImportOptions = {}): Promise<ImportPlan | null> {
  const t = ctx.t;
  // A file handed over by the tab (Paste Fixes) needs no picker; otherwise the person picks one.
  const file = options.file ? options.file.path : await reviewHooks.pickFile(t("Corrected translations"), t("Import Corrections"));
  // Closing the picker is the user's choice: the busy button ends, nothing else changes.
  if (!file) {
    ctx.refresh();
    return null;
  }
  let text: string;
  try {
    text = reviewHooks.readText(file);
  } catch (err) {
    const reason = String((err as Error).message || err);
    say({ tone: "problem", text: options.unreadable ? options.unreadable(reason) : t("The file could not be read: {reason}. Close any program using it, then use Import Corrections again.", { reason }) });
    return null;
  }
  const overrides = overridesFromFile(file, text);
  const name = options.file ? options.file.name : path.basename(file);
  // The calling tab's own words when it gave them (Problems names its Export for AI); Review's otherwise.
  if (overrides === null) {
    say({ tone: "problem", text: options.notFile ? options.notFile(name)
      : t("{file} is not a corrections file. Use Export for a Translator, fill the Corrected translation column, then import it.", { file: name }) });
    return null;
  }
  if (!overrides.length) {
    say({ tone: "attention", text: options.empty ? options.empty(name)
      : t("{file} has no corrected texts. Fill the Corrected translation column, then import it again.", { file: name }) });
    return null;
  }
  const temp = reviewHooks.writeTemp("corrections.json", JSON.stringify({ overrides }));
  say(null);
  const outcome = await ctx.run({ label: pl(overrides.length, t("Checking 1 correction"),
    t("Checking {count} corrections", { count: overrides.length })), script: "translate",
    args: importArgs(project, temp, true, origin), log: "onFailure", ...(options.failed ? { resultInTab: true } : {}) });
  const facts = importFacts(outcome.json);
  // Exit 1 is "some rows need a person": the document is still there and still a preview.
  if (!facts) {
    reviewHooks.removeTemp(temp);
    // Fix (review): a tab whose run bar stepped aside (options.failed) showed Stop as a red failure ("Stopped. Use
    // Import Corrections to try again."). A read-only check stopped by the person is a plain fact with the way back.
    if (options.failed && outcome.reason === "cancel") {
      say({ tone: "neutral", text: t("Check stopped. Nothing was written. Use Import Corrections to check the file again.") });
      return null;
    }
    // A tab with its own words adds the fix and keeps the log, since its run bar stepped aside. Fix (review): a known
    // cause already names its own fix, with its button beside the line, so the tab's "Use Import Corrections to try
    // again." is added only to a reason that has none (it sent the person to the wrong button).
    const ownFix = outcome.cause && outcome.cause.code !== "unknown" && outcome.summary;
    say(options.failed ? { tone: "problem", text: ownFix ? outcome.summary : options.failed(outcome.summary), log: outcome.log }
      : { tone: "problem", text: outcome.summary });
    return null;
  }
  // The check's document was read: the tab may list the rows it left out (each by ID, with the tool's reason), which
  // the line below only counts when nothing is left to write.
  options.checked?.(outcome.json);
  if (!facts.apply) {
    reviewHooks.removeTemp(temp);
    say({ tone: "neutral", text: t("Nothing to import from {file}: {done} texts already match, {problems} need a look.",
      { file: name, done: facts.done, problems: facts.problems }) });
    return null;
  }
  let ask = pl(facts.apply, t("Write 1 corrected text from {file}? A backup is kept.", { file: name }),
    t("Write {count} corrected texts from {file}? A backup is kept.", { count: facts.apply, file: name }));
  if (facts.problems) {
    // Fix: the line named only two causes, so a row left out by a check (a dropped placeholder, an answer equal to
    // the English) was explained wrongly. The causes are now general; each row's own reason is listed after the import.
    ask += " " + pl(facts.problems, t("1 row is left out: it fails a check or no longer matches the project."),
      t("{count} rows are left out: they fail a check or no longer match the project.", { count: facts.problems }));
  }
  return { file: temp, count: facts.apply, ask, action: pl(facts.apply, t("Import 1 Correction"), t("Import {count} Corrections", { count: facts.apply })),
    // The languages the corrections name: only those language rows are marked while the import writes.
    locales: [...new Set(overrides.map((o) => o.locale).filter((l) => l))] };
}

/** Import Corrections on Review: the shared handler, then Review's own inline question. */
async function importCorrections(ctx: TabContext): Promise<void> {
  // The file check, then (unless the gear option asks first) the write on the same click: Stop on the check keeps
  // the write from starting (steps.ts).
  ctx = stepped(ctx);
  // Asked before the picker: an import the tool would refuse (no name, or changes not allowed yet) is not
  // offered at all, and the notice says what to do instead of a picker leading to a dead button.
  const project = approvedNameOf(ctx);
  if (!project) {
    return;
  }
  const plan = await prepareImport(ctx, project, (line) => notify(ctx, line));
  if (!plan) {
    return;
  }
  // Plan 6b (R-P10): the check above read the file and found what it will change; the write keeps a backup
  // and offers Undo, so it runs on this click. Fix: it asked first although the import can be taken back.
  // The gear option "Ask before every file change" still asks, as for every other write of this tab.
  await maybeAsk(ctx, plan.ask, plan.action, { op: "import", file: plan.file, count: plan.count, locales: plan.locales });
}

/** Export for a Translator: the chip's rows (or the chosen ones) as a spreadsheet in reports\. */
function exportForTranslator(ctx: TabContext, args: unknown): void {
  const t = ctx.t;
  const { data, rows } = rowsNow(ctx);
  const { chip, ids } = picked(args);
  const chosen = pick(rows, chip, ids);
  if (!data?.exportFolder) {
    notify(ctx, { tone: "problem", text: t("There is no folder to save the export in. Open the project's folder first.") });
    return;
  }
  if (!chosen.length) {
    notify(ctx, { tone: "neutral", text: t("Nothing to export: no texts are listed here.") });
    return;
  }
  // Style guide 3.3: the ID column is named in plain words; the import reads columns by position.
  const header = [t("Language code"), t("Language"), t("Name in the app"), t("English"), t("Current translation"),
    t("Corrected translation"), t("Translation file")];
  try {
    const file = reviewHooks.writeExport(data.exportFolder, "saropa_translate_for_translator.csv",
      exportCsv(header, chosen, reviewHooks.languageName), reviewHooks.now());
    const shown = { count: chosen.length, file: path.join("reports", path.basename(file)) };
    notify(ctx, { tone: "ok", text: pl(chosen.length,
      t("Saved 1 text for a translator: {file}. Send it, then use Import Corrections on the returned file.", shown),
      t("Saved {count} texts for a translator: {file}. Send it, then use Import Corrections on the returned file.", shown)), ref: ctx.ref(file), refLabel: t("Open File") });
  } catch (err) {
    notify(ctx, { tone: "problem", text: t("The export could not be saved: {reason}. Check that the project's reports folder can be written to, then export again.",
      { reason: String((err as Error).message || err) }) });
  }
}

/**
 * Add to Glossary on one reviewed text (settings UI plan 4.5): the typed English term and, when one was
 * typed, the translation for the row's language go into the tool's copy of the project's glossary. The
 * row shows a spinner, then a green line or the tool's reason in red. No approval is asked: the
 * project's own file changes only through Save to Project on Overview.
 */
async function addToGlossary(ctx: TabContext, a: Record<string, unknown>): Promise<void> {
  const t = ctx.t;
  const folder = folderOf(ctx);
  // No folder open: folderOf already said what to do.
  if (!folder) {
    return;
  }
  const m = mem(ctx);
  const id = typeof a.id === "string" ? a.id : "";
  const row = rowsNow(ctx).rows.find((r) => r.id === id);
  // A row that left the list (or an id the screen made up) gets a line, never a silent click.
  if (!row) {
    notify(ctx, { tone: "neutral", text: t("That text is no longer in the list. Nothing was saved.") });
    return;
  }
  const term = oneLine(a.term);
  // The term is required; the tool refuses an empty one.
  if (!term) {
    m.errors[row.id] = t("Type the English term first, on one line.");
    ctx.refresh();
    return;
  }
  // An empty translation is left out (the term alone is an entry); a multi-line one is refused.
  const typed = typeof a.translation === "string" ? a.translation.trim() : "";
  const translation = typed ? oneLine(typed) : null;
  if (typed && !translation) {
    m.errors[row.id] = t("The translation must be one short line.");
    ctx.refresh();
    return;
  }
  m.busy = [...new Set([...m.busy, row.id])];
  delete m.errors[row.id];
  delete m.notes[row.id];
  ctx.refresh();
  try {
    const outcome = await ctx.run({ label: t("Adding {term} to the glossary", { term }), script: "translate",
      args: projconfArgs(folder, "add-glossary", glossaryValue(term, row.locale, translation)), log: "onFailure" });
    if (outcome.ok) {
      m.notes[row.id] = t("Added to the glossary. Not saved to the project yet.");
      // Overview's project settings show the glossary; read them again.
      ctx.requestCheck("projconf", "add-glossary");
    } else {
      m.errors[row.id] = outcome.summary || t("The setting could not be changed.");
    }
  } finally {
    m.busy = m.busy.filter((x) => x !== row.id);
    ctx.refresh();
  }
}

/**
 * Keep: redone rows keep their new text; the others stay as they are and leave the list. Journal only: the
 * redo journal lives in the tool's data folder, not in the project, so the folder path is fine here and no
 * approval is needed (the tool resolves the folder to its registered name for the journal).
 */
async function keep(ctx: TabContext, args: unknown, folder: string): Promise<void> {
  // Two runs (the redone rows, then the plain ones): Stop on the first starts no second (steps.ts).
  ctx = stepped(ctx);
  const t = ctx.t;
  if (!folderOf(ctx)) {
    return;
  }
  const { chip, ids } = picked(args);
  const chosen = pick(rowsNow(ctx).rows, chip, ids);
  const redone = chosen.filter((r) => r.entry !== null);
  const plain = chosen.filter((r) => r.entry === null);
  // The two parts are the items of the summary after Stop (steps.ts).
  const redoneItem = { id: "redone", name: t("New texts") };
  const plainItem = { id: "plain", name: t("Texts kept as they are") };
  plan(ctx, [...(redone.length ? [redoneItem] : []), ...(plain.length ? [plainItem] : [])]);
  if (redone.length) {
    await runFor(ctx, redone, pl(redone.length, t("Keeping 1 new text"), t("Keeping {count} new texts", { count: redone.length })),
      keepNewArgs(folder, redone), { item: redoneItem });
  }
  if (plain.length) {
    const temp = reviewHooks.writeTemp("select.json", selectionJson(plain));
    await runFor(ctx, plain, pl(plain.length, t("Keeping 1 text as it is"), t("Keeping {count} texts as they are", { count: plain.length })),
      dismissArgs(folder, temp), { temp, item: plainItem });
  }
  if (!chosen.length) {
    notify(ctx, { tone: "neutral", text: t("Nothing to keep: no texts are listed here.") });
  }
}

/** The ops the screen sends (each named in `controls` or a row action). */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const t = ctx.t;
  const folder = ctx.project?.folder || "";
  let a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  // Show More on one group: the next page of its rows is sent. The screen is untrusted, so only a known chip counts.
  if (op === "more") {
    const chip = picked(args).chip;
    if (chip && typeof a.locale === "string") {
      const key = pageKey(chip, a.locale, typeof a.project === "string" ? a.project : "", typeof a.reason === "string" ? a.reason : "");
      mem(ctx).more[key] = (mem(ctx).more[key] ?? 0) + GROUP_PAGE;
    }
    ctx.refresh();
    return;
  }
  // A group's own button names its language (and reason), not ids: it covers every text of the group, including the
  // ones not sent yet. An empty match must stop here, since no ids means "the whole chip" to the actions below.
  if (a.from === "group" && typeof a.locale === "string") {
    const chip = picked(args).chip;
    const ids = chip ? rowsOfGroup(rowsNow(ctx).rows, chip, a.locale, typeof a.project === "string" ? a.project : "",
      typeof a.reason === "string" ? a.reason : "").map((r) => r.id) : [];
    if (!ids.length) {
      notify(ctx, { tone: "neutral", text: t("Those texts are no longer in the list. Nothing was changed.") });
      return;
    }
    a = { ...a, ids };
    args = a;
  }
  // The every-project view offers only level changes; they take their own path.
  if (mem(ctx).scope === "every" && op !== "scope" && op !== "language" && op !== "dismissNotice") {
    const what = ({ redo: "queue", approve: "approve", lock: "block", unlock: "unblock", useEnglish: "clear" } as
      Record<string, EveryWhat>)[op];
    if (what) {
      askEvery(ctx, what, args);
    } else if (op === "markChanged") {
      const n = unmarkedEnglishChanged(everyData(ctx)?.levels ?? null);
      ctx.askConfirm({ text: pl(n, t("Mark 1 text whose English changed as needing a new translation, in every project you allowed changes to?"),
        t("Mark {count} texts whose English changed as needing a new translation, in every project you allowed changes to?", { count: n })),
      // Owner ruling: marking only flags texts for the next run (reversible), so the click acts at once.
      action: pl(n, t("Mark 1 Text"), t("Mark {count} Texts", { count: n })), data: { op: "everyDetect" } as Action, direct: true });
    } else {
      // Keep, edit, export and the rest belong to one project: the tab is only sent again.
      ctx.refresh();
    }
    return;
  }
  switch (op) {
    case "narrow": {
      // One choice of Narrow the list; the lists are read again under it. The screen is untrusted, so
      // only the four known fields are taken, each cleaned.
      const f = filtersOf(folder);
      const next: ReviewFilters = { ...f };
      if (a.field === "since") {
        next.since = cleanSince(a.value);
      } else if (a.field === "check") {
        next.check = cleanCheck(a.value);
      } else if (a.field === "hasFinding") {
        next.hasFinding = a.value === true;
      } else if (a.field === "sourceChanged") {
        next.sourceChanged = a.value === true;
      } else if (a.field === "clear") {
        Object.assign(next, NO_FILTERS);
      }
      setFilters(folder, next);
      ctx.requestCheck("review", "narrow the list changed");
      ctx.refresh();
      return;
    }
    case "language": {
      // The Language picker. The screen is untrusted: only a language that has texts listed, or "" for every
      // language, is taken. The list lands on the group holding most of the chosen language's texts.
      const value = typeof a.language === "string" ? a.language : "";
      const known = listedLanguages(rowsOfScope(ctx));
      mem(ctx).language = known.includes(value) ? value : "";
      const chip = mem(ctx).language ? chipForLocale(rowsNow(ctx).rows, mem(ctx).language) : null;
      if (chip) {
        requestChip(ctx, chip);
      }
      ctx.refresh();
      return;
    }
    case "scope": {
      // The screen is untrusted: only the two known scopes are kept.
      const scope: Scope = a.scope === "every" ? "every" : "this";
      mem(ctx).scope = scope;
      mem(ctx).notice = null;
      if (scope === "every") {
        ctx.requestCheck("review_all", "every project chosen");
      }
      ctx.refresh();
      return;
    }
    case "restoreOpen":
      return loadRestore(ctx, typeof a.run === "string" ? a.run : mem(ctx).restore.run);
    case "restoreBackup":
      askRestore(ctx, args);
      return;
    case "restoreSingular":
      // One click, then Undo (no question): the write keeps a backup of its own.
      return applySingular(ctx);
    case "pastOpen":
      return loadPast(ctx, args);
    case "redo":
      return redo(ctx, args);
    case "keep":
      await keep(ctx, args, folder);
      return;
    case "rejectMeaning": {
      // C12 point 3 (owner ruling 2026-12-13): a wrong meaning is removed so the app shows US English, recorded
      // as a rejection with its reason, and the next run translates the text again. It removes a translation,
      // so it always asks first. A locked or missing text has nothing to reject.
      if (!folderOf(ctx)) {
        return;
      }
      const { chip, ids } = picked(args);
      const chosen = pick(rowsNow(ctx).rows, chip, ids).filter((r) => !r.chips.includes("locked") && r.value !== null);
      if (!chosen.length) {
        notify(ctx, { tone: "neutral", text: t("Nothing to reject: none of the chosen texts has a translation that can be removed.") });
        return;
      }
      const n = chosen.length;
      ctx.askConfirm({ text: pl(n, t("Reject the meaning of 1 text? Its translation is removed so the app shows US English, the rejection is recorded, and the next run translates it again. A backup is kept."),
        t("Reject the meaning of {count} texts? Their translations are removed so the app shows US English, the rejection is recorded, and the next run translates them again. A backup is kept.", { count: n })),
      action: pl(n, t("Reject 1 Text"), t("Reject {count} Texts", { count: n })),
      // Owner ruling: a backup is kept, so the Reject click is the go-ahead (the row menu's label says what it does).
      data: { op: "level", what: "reject", ids: chosen.map((r) => r.id) } as Action, direct: true });
      return;
    }
    case "approve":
    case "lock":
    case "unlock":
    case "useEnglish": {
      if (!folderOf(ctx)) {
        return;
      }
      const what = ({ approve: "approve", lock: "block", unlock: "unblock", useEnglish: "clear" } as const)[op];
      const { chip, ids } = picked(args);
      let chosen = pick(rowsNow(ctx).rows, chip, ids);
      // Unlock only touches locked texts; approve and lock leave locked ones as they are.
      chosen = what === "unblock" ? chosen.filter((r) => r.chips.includes("locked")) : chosen.filter((r) => what === "clear" || !r.chips.includes("locked"));
      if (!chosen.length) {
        notify(ctx, { tone: "neutral", text: t("Nothing to change: none of the chosen texts can take this action.") });
        return;
      }
      const action: Action = { op: "level", what, ids: chosen.map((r) => r.id) };
      const n = chosen.length;
      // Use English removes translations, so it always asks first.
      if (what === "clear") {
        ctx.askConfirm({ text: pl(n, t("Remove the translation of 1 text so the app shows English? A backup is kept."),
          t("Remove the translation of {count} texts so the app shows English? A backup is kept.", { count: n })),
        // Owner ruling: a backup is kept, so the click acts at once (Undo puts the translation back).
        action: pl(n, t("Use English for 1 Text"), t("Use English for {count} Texts", { count: n })), data: action, direct: true });
        return;
      }
      const words = {
        approve: [pl(n, t("Approve 1 text? Approving records who approved and when."),
          t("Approve {count} texts? Approving records who approved and when.", { count: n })),
        pl(n, t("Approve 1 Text"), t("Approve {count} Texts", { count: n }))],
        block: [pl(n, t("Lock 1 text so nothing changes it automatically?"),
          t("Lock {count} texts so nothing changes them automatically?", { count: n })),
        pl(n, t("Lock 1 Text"), t("Lock {count} Texts", { count: n }))],
        unblock: [pl(n, t("Unlock 1 text so runs may change it again?"), t("Unlock {count} texts so runs may change them again?", { count: n })),
          pl(n, t("Unlock 1 Text"), t("Unlock {count} Texts", { count: n }))],
      }[what];
      await maybeAsk(ctx, words[0], words[1], action);
      return;
    }
    case "keepNew": {
      // Journal only (the tool's data folder), like Keep: the folder path needs no approval.
      if (!folderOf(ctx)) {
        return;
      }
      const { chip, ids } = picked(args);
      const chosen = pick(rowsNow(ctx).rows, chip, ids).filter((r) => r.entry !== null);
      if (!chosen.length) {
        notify(ctx, { tone: "neutral", text: t("Nothing to keep: no redone texts are chosen.") });
        return;
      }
      await runFor(ctx, chosen, pl(chosen.length, t("Keeping 1 new text"), t("Keeping {count} new texts", { count: chosen.length })),
        keepNewArgs(folder, chosen));
      return;
    }
    case "restore": {
      const { chip, ids } = picked(args);
      const chosen = pick(rowsNow(ctx).rows, chip, ids).filter((r) => r.entry !== null);
      if (!chosen.length) {
        notify(ctx, { tone: "neutral", text: t("Nothing to put back: no redone texts are chosen.") });
        return;
      }
      const n = chosen.length;
      ctx.askConfirm({ text: pl(n, t("Put back the old text of 1 text? The new text is kept in the backup."),
        t("Put back the old text of {count} texts? The new text is kept in the backup.", { count: n })),
      // Owner ruling: the new text is kept in the backup, so the click acts at once.
      action: pl(n, t("Restore 1 Old Text"), t("Restore {count} Old Texts", { count: n })), data: { op: "restore", ids: chosen.map((r) => r.id) }, direct: true });
      return;
    }
    case "edit": {
      const id = typeof a.id === "string" ? a.id : "";
      const value = typeof a.value === "string" ? a.value : null;
      if (!id || value === null) {
        ctx.refresh();
        return;
      }
      // A save the tool would refuse never gets a confirmation bar: the notice says why first.
      if (!approvedNameOf(ctx)) {
        return;
      }
      await maybeAsk(ctx, t("Save the new text? A backup is kept."), t("Save Text"), { op: "edit", id, value });
      return;
    }
    case "keepAsIs": {
      // The row menu sends the row in `ids` (one row); `id` is taken too.
      const id = typeof a.id === "string" ? a.id : Array.isArray(a.ids) && typeof a.ids[0] === "string" ? a.ids[0] as string : "";
      const row = id ? pick(rowsNow(ctx).rows, null, [id])[0] : undefined;
      // Only a row with a text can be kept; a save the tool would refuse never gets a bar (the notice says why).
      if (!row || row.value === null) {
        ctx.refresh();
        return;
      }
      if (!approvedNameOf(ctx)) {
        return;
      }
      await maybeAsk(ctx, t("Keep this text as it is? It is marked current again. A backup is kept."), t("Keep As Is"), { op: "keepAsIs", id });
      return;
    }
    case "markChanged": {
      const n = unmarkedEnglishChanged(rowsNow(ctx).data?.levels ?? null);
      await maybeAsk(ctx, pl(n, t("Mark 1 text whose English changed as needing a new translation?"),
        t("Mark {count} texts whose English changed as needing a new translation?", { count: n })),
      pl(n, t("Mark 1 Text"), t("Mark {count} Texts", { count: n })), { op: "detect" });
      return;
    }
    case "import":
      return importCorrections(ctx);
    case "export":
      exportForTranslator(ctx, args);
      return;
    case "approveProject":
      // An op is not a click (ctx.clicked is false), so it never changes the approval: only the
      // button's one-click token does. The screen sends the op only when it had no token (the folder
      // is not known yet), so the notice says why instead of the button looking dead.
      // A read-only project has nothing to fix, so its sentence is neutral. notify() sends the screen again, so a
      // button drawn before its token existed comes back with one and the next click works.
      notify(ctx, { tone: approvalState(ctx) === "read_only" ? "neutral" : "attention", text: approvalOpLine(ctx) });
      return;
    case "glossary":
      await addToGlossary(ctx, a);
      return;
    case "dismissNotice":
      notify(ctx, null);
      return;
    default:
      // An op this tab does not know still gets a visible answer: the tab is sent again.
      ctx.refresh();
  }
}

/** The click on the confirmation bar: run what it asked about. */
async function confirm(_id: string, ctx: TabContext): Promise<void> {
  // Fix: Undo then the backup re-read, or a confirmed change, is one action: one Stop covers all of its runs (steps.ts).
  // Stepping first is what the multi-step guard requires; a stepped context handed on is used as is.
  ctx = stepped(ctx);
  const data = ctx.confirmData() as Action | UndoData | null;
  if (!data || typeof data !== "object") {
    ctx.refresh();
    return;
  }
  // The Undo button of the newest write (screens/undo.ts): restore of exactly that run.
  if (isUndoData(data)) {
    await runUndo(ctx, data);
    // Fix: after Undo of a Restore From Backup write (including Restore Dropped Singular Wording) the cached backup
    // preview and singular card still listed the old state until the backup was read again by hand. They are read
    // again here so the card shows the texts that are waiting once more (the singular card returns beside them).
    if (data.card === "restore" && mem(ctx).restore.run) {
      await loadRestore(ctx, mem(ctx).restore.run);
    }
    return;
  }
  await perform(ctx, data);
}

/** The tab count: texts waiting for a person; null before the first check. */
function count(ctx: TabContext): number | null {
  // Nobody can clear a read-only project's texts from here, so they are no badge count (style guide 7.11).
  if (approvalState(ctx) === "read_only") {
    return null;
  }
  const { data } = dataOf(ctx.check<ReviewCheck>("review"));
  return data ? waiting(allRows(data)) : null;
}

/** The count's status: red when a check held texts back, yellow when others wait, green when none. */
function level(ctx: TabContext): StatusLevel | null {
  // No warning color either: there is no fix to offer for a read-only project.
  if (approvalState(ctx) === "read_only") {
    return null;
  }
  const { data } = dataOf(ctx.check<ReviewCheck>("review"));
  if (!data) {
    return null;
  }
  const counts = chipCounts(allRows(data));
  if (counts.held_back > 0) {
    return "problem";
  }
  return ACTION_CHIPS.some((c) => counts[c] > 0) ? "attention" : "ok";
}

/** The run slot of one group's line; the screen builds the same string (review.js groupAnchor). */
function groupAnchor(a: Record<string, unknown>): string {
  return "group:" + JSON.stringify([a.locale ?? "", a.project ?? "", a.reason ?? ""]);
}

/** Every control the tab offers (inventory ids; the inventory union test reads these). */
const controls: ControlSpec[] = [
  { fn: "redo.attention", label: "List of texts to review", gate: "auto" },
  { fn: "levels.list", label: "Approved and locked texts", gate: "auto" },
  { fn: "levels.detect", label: "Texts whose English changed", gate: "auto" },
  { fn: "redo.preview", label: "Redo (preview)", gate: "read" },
  { fn: "redo.run", label: "Redo Texts", gate: "model" },
  { fn: "redo.keep", label: "Keep New", gate: "write" },
  { fn: "redo.dismiss", label: "Keep", gate: "write" },
  { fn: "redo.restore", label: "Restore Old", gate: "write" },
  // The Earlier Redos card: a read, asked for by opening it or changing its run or decision.
  { fn: "redo.review", label: "Earlier Redos", gate: "auto" },
  { fn: "set.value", label: "Edit", gate: "write" },
  // WS27: Keep As Is is set --keep-as-is of the same text (pinned as a flag of set.value).
  { fn: "levels.approve", label: "Approve", gate: "write" },
  // The Undo line after Approve takes back its level changes and accepted findings (levels undo --action-id).
  { fn: "levels.undo", label: "Undo", gate: "write" },
  { fn: "levels.block", label: "Lock", gate: "write" },
  { fn: "levels.unblock", label: "Unlock", gate: "write" },
  { fn: "levels.clear", label: "Use English Instead", gate: "delete" },
  // C12 point 3: the row menu's Reject Meaning (levels reject): removed, recorded with its reason, translated again.
  { fn: "levels.reject", label: "Reject Meaning", gate: "delete" },
  { fn: "levels.queue", label: "Mark for the Next Run", gate: "write" },
  { fn: "levels.detect_apply", label: "Mark English Changed", gate: "write" },
  { fn: "import_overrides", label: "Import Corrections", gate: "write" },
  // Matches the button the screen shows and Settings' developer control: one wording, "Allow Changes".
  { fn: "projects.approve", label: "Allow Changes", gate: "write" },
  { fn: "levels.preview", label: "Fails a newer check", gate: "auto" },
  // Narrow the list (flags --since, --check, --has-finding, --source-changed of levels).
  { fn: "levels.since", label: "Only checks added since", gate: "read" },
  { fn: "levels.check", label: "Only this check", gate: "read" },
  { fn: "levels.has_finding", label: "Only texts with a problem", gate: "read" },
  { fn: "levels.source_changed", label: "Only texts whose English changed", gate: "read" },
  { fn: "levels.all_projects", label: "Projects: Every project", gate: "write" },
  { fn: "restore", label: "Restore From Backup", gate: "write" },
  { fn: "redo.check", label: "Old generator warning", gate: "auto" },
  // Settings UI plan 4.5: a fixed translation from the reviewed row (tool's copy; Save to Project writes it).
  { fn: "projconf.change", label: "Add to Glossary", gate: "write" },
];

export const controller: TabController = {
  // Run Again of a redo asks about the texts still left (redoAgain); any other question is asked as it was.
  repeat(request, ctx, blocked) {
    const action = request.data as Action;
    if (action.op === "redo") {
      return redoAgain(ctx, action, blocked.failedAt);
    }
    ctx.askConfirm(request);
    return undefined;
  },
  id: "review",
  section: "run",
  // The prerequisite comes first on every tab; engines fills the redo model picker by itself.
  checks: ["prereq", "review", "engines"],
  // Read only after "Every project" is picked.
  // The settings catalog names Add to Glossary with its (i) text once any screen has read it.
  watches: ["review_all", "settings"],
  controls,
  state,
  count,
  level,
  /**
   * The card that owns each control, so its run bar, notice and question render beside the clicked
   * button instead of at the top: one row's button names that row, a button for several rows or a
   * chip (the action bar) names the action bar, and the more-actions section, the backup section and
   * the approval line name themselves.
   */
  anchor(op, args, ctx) {
    const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
    const ids = Array.isArray(a.ids) ? a.ids.filter((x): x is string => typeof x === "string") : typeof a.id === "string" ? [a.id] : [];
    switch (op) {
      // Fix (code review): Reject Meaning had no card, so its question and run bar showed at the top of the tab.
      case "approve":
      case "lock":
      case "unlock":
      case "useEnglish":
      case "keep":
      case "keepNew":
      case "restore":
      case "redo":
      case "edit":
      case "keepAsIs":
      case "glossary":
      case "rejectMeaning":
        // The link under the list (a whole group at once) is in the more-actions section.
        if (a.from === "more") {
          return "more";
        }
        // Plan 4.5: the tab-wide primary sits in the headline, so its run bar and question answer there,
        // beside the button, not above the list.
        if (a.from === "head") {
          return "head";
        }
        // A group's own fix answers on that group's line (visible while it is closed), where the click was.
        if (a.from === "group") {
          return groupAnchor(a);
        }
        return ids.length === 1 ? "row:" + ids[0] : "actions";
      case "markChanged":
      case "import":
      case "export":
        return "more";
      case "restoreOpen":
      case "restoreBackup":
      case "restoreSingular":
        return "restore";
      case "pastOpen":
        return "past";
      case "approveProject":
        return "approval";
      case "dismissNotice":
        return mem(ctx).notice?.anchor ?? null;
      case "oneClick": {
        // The Undo button's run bar shows in the card its line is in (the row, or the action bar for a row
        // that left the list).
        const card = undoCardOf(ctx);
        if (card && args === undoKey(card)) {
          return undoAnchor(card, shownRows(rowsNow(ctx).rows, mem(ctx).more));
        }
        return typeof args === "string" && args.startsWith("approval") ? "approval" : null;
      }
      default:
        return null;
    }
  },
  handle,
  confirm,
  /**
   * Land on one group (Translate's regional Review fix hands over {chip: "english_changed"}), or on the group
   * that holds one language's texts (Overview's Review Waiting Texts hands over {locale}). Selection only:
   * nothing is changed. The value comes from another tab, so only a known chip id or a plain tag is kept.
   *
   * {whole: true} (Translate's Review Them beside "N translations fail a newer check") also shows the group whole:
   * this project, every language and no Narrow the list choice, since the count it was opened from is taken
   * over all of them.
   */
  focus(args, ctx) {
    const a = (args || {}) as { chip?: unknown; locale?: unknown; whole?: unknown };
    // A new request replaces a language still waiting for its list.
    delete ctx.memory.focusLocale;
    if (a.whole === true) {
      // Fix (code review): a language, every-project scope or narrowing chosen earlier on Review was kept, so the
      // group could be empty or hold a different number than the Translate home said. All three are reset here.
      const m = mem(ctx);
      m.language = "";
      m.scope = "this";
      const folder = ctx.project?.folder;
      // Only a narrowed list is read again (the review check follows the choices); an unnarrowed one is already whole.
      if (folder && narrowedOn(filtersOf(folder))) {
        setFilters(folder, NO_FILTERS);
        ctx.requestCheck("review", "opened on the whole newer-check group");
      }
    }
    if (typeof a.chip === "string" && (CHIPS as readonly string[]).includes(a.chip)) {
      requestChip(ctx, a.chip as ChipId);
    } else if (typeof a.locale === "string" && /^[A-Za-z0-9_-]{1,35}$/.test(a.locale)) {
      // Fix: {locale} was ignored, so a language row's Review Waiting Texts opened whatever chip was up.
      ctx.memory.focusLocale = a.locale;
    }
    ctx.refresh();
  },
};
