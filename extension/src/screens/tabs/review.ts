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
 *     inline confirmation first (they replace translations or change a safety setting).
 *
 * Every op ends in something visible: busy rows and the run bar, a confirmation bar, or a notice line
 * on the tab (style guide 7.9; global rule: no silent async).
 *
 * No vscode import at load time: the one VS Code call (the file picker for Import Corrections, choice
 * C8) is loaded on use and replaceable through `reviewHooks`, so the tests run without VS Code.
 */
import * as crypto from "crypto";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";

import { CheckResult } from "../../checks/types";
import { stamp } from "../../logFile";
import { StatusLevel } from "../status";
import { ControlSpec, TabContext, TabController, stubState } from "../tab";
import {
  ACTION_CHIPS, CHIPS, ChipId, MadeBy, ModelPicker, ReviewCheck, Row, allRows, approveProjectArgs, chipCounts,
  defaultChip, detectArgs, dismissArgs, editArgs, exportCsv, importArgs, importFacts, keepNewArgs, levelArgs,
  madeBy, modelLabel, modelPicker, overridesFromFile, pick, previewFacts, queueArgs, redoPreviewArgs, redoRunArgs,
  restoreArgs, rowsOfChip, selectionJson, shownRows, unmarkedEnglishChanged, waiting,
} from "./reviewModel";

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
}

/** A line on the tab that is not a run (a refused start, an export, a picker closed). */
export interface Notice {
  tone: "ok" | "attention" | "problem";
  text: string;
  /** A file the line names, opened by token (the screen never sees a path). */
  ref?: string;
  refLabel?: string;
}

/** The tab's whole view model (sent as JSON; the host adds `confirm`). */
export interface ReviewView {
  /** not_checked: skeleton rows; ready: the list; unavailable: the prerequisite card. */
  status: "not_checked" | "ready" | "failed" | "unavailable";
  prereq: string | null;
  checkedAt: string | null;
  /** The newest check failed: its line and log; the last good list (when any) stays below. */
  failure: { line: string; logRef: string | null } | null;
  /** True when rows below come from the last good check, not this one. */
  lastGood: boolean;
  project: string;
  /** false: writes are not approved for this project yet (the approval line shows). */
  approved: boolean | null;
  translation: boolean;
  chips: { id: ChipId; count: number }[];
  defaultChip: ChipId | null;
  /** Texts waiting for a person (the tab count). */
  total: number;
  rows: RowView[];
  /** Rows per chip left out of `rows` (more than MAX_ROWS). */
  hidden: Partial<Record<ChipId, number>>;
  models: ModelPicker;
  /** Texts whose English changed and are not marked yet. */
  markChanged: number;
  busy: string[];
  errors: Record<string, string>;
  notice: Notice | null;
}

// ---- hooks (the one VS Code call, and the clock and files for the tests) --------------------------

/** What the controller needs beyond TabContext; tests replace these. */
export const reviewHooks = {
  /** The VS Code file picker (style guide 2.5: the one allowed dialog, opened by a button that says so). */
  pickFile: async (title: string, label: string): Promise<string | null> => {
    // Loaded on use: the controller module itself must load without VS Code (tests, the inventory test).
    // eslint-disable-next-line @typescript-eslint/no-var-requires
    const vscode = require("vscode");
    const picked = await vscode.window.showOpenDialog({ canSelectMany: false, openLabel: label, title,
      filters: { [title]: ["csv", "tsv", "txt", "json"] } });
    return picked && picked[0] ? picked[0].fsPath as string : null;
  },
  /** A file for the CLI to read (a selection or the corrections); removed after the run. */
  writeTemp: (name: string, body: string): string => {
    const file = path.join(os.tmpdir(), `saropa_review_${crypto.randomBytes(6).toString("hex")}_${name}`);
    fs.writeFileSync(file, body, "utf8");
    return file;
  },
  removeTemp: (file: string): void => {
    try {
      fs.unlinkSync(file);
    } catch {
      // Already gone, or held open by a virus scanner: the system's temp cleanup takes it later.
    }
  },
  readText: (file: string): string => fs.readFileSync(file, "utf8"),
  /** Write a new export file under folder\reports; never overwrites ("wx"). Returns the path. */
  writeExport: (folder: string, base: string, body: string, now: Date): string => {
    const dir = path.join(folder, "reports");
    fs.mkdirSync(dir, { recursive: true });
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

/** Every row of the newest usable data (an action covers rows the screen may not have drawn). */
function rowsNow(ctx: TabContext): { data: ReviewCheck | null; rows: Row[] } {
  const { data } = dataOf(ctx.check<ReviewCheck>("review"));
  return { data, rows: data ? allRows(data) : [] };
}

/** The engines check data, or its last good data (the picker keeps working while a recheck fails). */
function enginesData(ctx: TabContext): unknown {
  const r = ctx.check("engines");
  return r?.ok ? r.data : r?.lastGood?.data ?? null;
}

/** The view of one row. */
function rowView(r: Row): RowView {
  return { id: r.id, chips: r.chips, locale: r.locale, key: r.key, english: r.english, value: r.value,
    oldValue: r.oldValue, redone: r.entry !== null && r.chips.includes("redone"), level: r.level, reasons: r.reasons,
    madeBy: madeBy(r) };
}

/** The whole view model. */
function state(ctx: TabContext): ReviewView {
  const m = mem(ctx);
  const base = stubState(ctx, controller.checks);
  const result = ctx.check<ReviewCheck>("review");
  const { data, lastGood } = dataOf(result);
  const rows = data ? allRows(data) : [];
  const counts = chipCounts(rows);
  const shown = shownRows(rows);
  const hidden: Partial<Record<ChipId, number>> = {};
  for (const chip of CHIPS) {
    const left = counts[chip] - rowsOfChip(shown, chip).length;
    if (left > 0) {
      hidden[chip] = left;
    }
  }
  const failed = result && !result.ok ? { line: result.error?.line || "", logRef: result.error?.log ? ctx.ref(result.error.log) : null } : null;
  // A missing prerequisite wins; otherwise a list (even a last good one) beats "not checked yet".
  const status: ReviewView["status"] = base.status === "not_available" ? "unavailable"
    : data ? "ready" : failed ? "failed" : "not_checked";
  return {
    status, prereq: base.prereq, checkedAt: result ? (result.ok ? result.at : result.lastGood?.at || null) : null,
    failure: failed, lastGood, project: data?.attention.project || ctx.project?.name || "",
    approved: data ? data.approval.approved : null, translation: ctx.translation,
    chips: CHIPS.map((id) => ({ id, count: counts[id] })), defaultChip: defaultChip(counts),
    total: waiting(rows), rows: shown.map(rowView), hidden,
    models: modelPicker(enginesData(ctx)), markChanged: unmarkedEnglishChanged(data?.levels ?? null),
    busy: m.busy, errors: m.errors, notice: m.notice,
  };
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
  mem(ctx).notice = notice;
  ctx.refresh();
}

/** The project folder, or null with a notice (no folder open: nothing to act on). */
function folderOf(ctx: TabContext): string | null {
  if (!ctx.project) {
    notify(ctx, { tone: "problem", text: ctx.t("No folder is open. Open the project's folder first.") });
    return null;
  }
  return ctx.project.folder;
}

/**
 * One run for a set of rows: they show busy until it ends; a failed run marks them with its line; the
 * list is read again after any write. The selection file (when the args need one) is removed after.
 */
async function runFor(ctx: TabContext, rows: readonly Row[], label: string, args: string[],
                      opts: { writesProject?: boolean; ownerGo?: boolean; temp?: string } = {}): Promise<boolean> {
  const m = mem(ctx);
  const ids = rows.map((r) => r.id);
  m.busy = [...new Set([...m.busy, ...ids])];
  ids.forEach((id) => { delete m.errors[id]; });
  m.notice = null;
  ctx.refresh();
  try {
    const outcome = await ctx.run({ label, script: "translate", args, writesProject: opts.writesProject,
      ownerGo: opts.ownerGo, log: "always" });
    // A start that was refused never reached the run bar, so the tab says why.
    if (["busy", "disabled", "no_tool"].includes(outcome.reason)) {
      m.notice = { tone: "problem", text: outcome.summary };
    } else if (!outcome.ok) {
      ids.forEach((id) => { m.errors[id] = outcome.summary; });
    }
    return outcome.ok;
  } finally {
    if (opts.temp) {
      reviewHooks.removeTemp(opts.temp);
    }
    m.busy = m.busy.filter((id) => !ids.includes(id));
    // The journal and level history live outside the watched translation files: read the list again.
    ctx.requestCheck("review", "review action");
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
  | { op: "level"; what: "approve" | "block" | "unblock" | "clear"; ids: string[] }
  | { op: "edit"; id: string; value: string }
  | { op: "detect" }
  | { op: "restore"; ids: string[] }
  | { op: "redo"; ids: string[]; model: string | null; count: number }
  | { op: "queue"; ids: string[] }
  | { op: "import"; file: string; count: number }
  | { op: "approveProject"; name: string };

/** Run one change. Rows are looked up again: one may have left the list while the bar was open. */
async function perform(ctx: TabContext, a: Action): Promise<void> {
  const t = ctx.t;
  const folder = folderOf(ctx);
  if (!folder) {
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
        clear: pl(n, t("Showing English for 1 text"), t("Showing English for {count} texts", { count: n })) };
      const temp = reviewHooks.writeTemp("select.json", selectionJson(chosen));
      await runFor(ctx, chosen, labels[a.what], levelArgs(a.what, folder, temp), { writesProject: true, temp });
      return;
    }
    case "edit": {
      const row = byIds([a.id])[0];
      if (!row) {
        notify(ctx, { tone: "attention", text: t("That text is no longer in the list. Nothing was saved.") });
        return;
      }
      await runFor(ctx, [row], t("Saving the new text"), editArgs(folder, row, a.value), { writesProject: true });
      return;
    }
    case "detect":
      await runFor(ctx, [], t("Marking texts whose English changed"), detectArgs(folder), { writesProject: true });
      return;
    case "restore": {
      const chosen = byIds(a.ids).filter((r) => r.entry !== null);
      await runFor(ctx, chosen, pl(chosen.length, t("Putting back 1 old text"), t("Putting back {count} old texts", { count: chosen.length })),
        restoreArgs(folder, chosen),
        { writesProject: true });
      return;
    }
    case "redo": {
      const chosen = byIds(a.ids);
      const temp = reviewHooks.writeTemp("select.json", selectionJson(chosen));
      // The one run that loads a model: the owner go-ahead goes to this child only, from this click.
      await runFor(ctx, chosen, pl(a.count, t("Redoing 1 text"), t("Redoing {count} texts", { count: a.count })),
        redoRunArgs(folder, temp, a.model),
        { writesProject: true, ownerGo: true, temp });
      return;
    }
    case "queue": {
      const chosen = byIds(a.ids);
      const temp = reviewHooks.writeTemp("select.json", selectionJson(chosen));
      await runFor(ctx, chosen, pl(chosen.length, t("Marking 1 text for the next run"),
        t("Marking {count} texts for the next run", { count: chosen.length })), queueArgs(folder, temp),
        { writesProject: true, temp });
      return;
    }
    case "import":
      await runFor(ctx, [], pl(a.count, t("Importing 1 correction"), t("Importing {count} corrections", { count: a.count })),
        importArgs(folder, a.file, false),
        { writesProject: true, temp: a.file });
      return;
    case "approveProject":
      await runFor(ctx, [], t("Approving changes to {name}", { name: a.name }), approveProjectArgs(a.name));
      return;
  }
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

/** The model a redo uses, from the picker's choice: a tag only when it differs from the default. */
function chosenModel(ctx: TabContext, args: unknown): string | null {
  const wanted = String((args as Record<string, unknown> | null)?.model ?? "");
  const picker = modelPicker(enginesData(ctx));
  // Only a model the picker offered is passed on; the webview cannot name any other.
  if (!wanted || wanted === picker.defaultTag || !picker.choices.some((c) => c.tag === wanted)) {
    return null;
  }
  return wanted;
}

/** Redo: preview the chosen rows (no model), then ask. With translation runs off, mark them for the next run. */
async function redo(ctx: TabContext, args: unknown): Promise<void> {
  const t = ctx.t;
  const folder = folderOf(ctx);
  if (!folder) {
    return;
  }
  const { chip, ids } = picked(args);
  // Approved and locked texts are never redone by a machine (C12); they are left out here as the CLI would.
  const chosen = pick(rowsNow(ctx).rows, chip, ids).filter((r) => !r.chips.includes("approved") && !r.chips.includes("locked"));
  if (!chosen.length) {
    notify(ctx, { tone: "attention", text: t("Nothing to redo: the chosen texts are approved or locked.") });
    return;
  }
  if (!ctx.translation) {
    const n = chosen.length;
    await maybeAsk(ctx, pl(n, t("Mark 1 text to be translated again in the next run?"),
      t("Mark {count} texts to be translated again in the next run?", { count: n })),
    pl(n, t("Mark 1 Text"), t("Mark {count} Texts", { count: n })), { op: "queue", ids: chosen.map((r) => r.id) });
    return;
  }
  const model = chosenModel(ctx, args);
  const temp = reviewHooks.writeTemp("select.json", selectionJson(chosen));
  const m = mem(ctx);
  m.notice = null;
  m.busy = chosen.map((r) => r.id);
  ctx.refresh();
  let facts: ReturnType<typeof previewFacts> = null;
  let refused = "";
  try {
    // The preview names the count the run will really do and what the project's own generator would undo.
    const outcome = await ctx.run({ label: pl(chosen.length, t("Preparing the redo of 1 text"),
      t("Preparing the redo of {count} texts", { count: chosen.length })),
      script: "translate", args: redoPreviewArgs(folder, temp, model), log: "always" });
    if (outcome.ok && outcome.log) {
      try {
        facts = previewFacts(reviewHooks.readText(outcome.log));
      } catch {
        // The log could not be read back: the confirmation uses the screen's own count.
        facts = null;
      }
    }
    refused = outcome.ok ? "" : outcome.summary;
  } finally {
    reviewHooks.removeTemp(temp);
    m.busy = [];
  }
  if (refused) {
    notify(ctx, { tone: "problem", text: refused });
    return;
  }
  const count = facts ? facts.count : chosen.length;
  if (facts && count === 0) {
    notify(ctx, { tone: "attention", text: t("Nothing to redo: none of the chosen texts can be replaced by a machine.") });
    return;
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
  if (facts && !facts.approved) {
    notify(ctx, { tone: "attention", text: t("Changes to this project are not approved yet. Use Allow Changes first.") });
    return;
  }
  ctx.askConfirm({ text, action: pl(count, t("Redo 1 Text"), t("Redo {count} Texts", { count })), data: { op: "redo", ids: chosen.map((r) => r.id), model, count } });
}

/** Import Corrections: pick the file, turn it into corrections, preview, then ask. */
async function importCorrections(ctx: TabContext): Promise<void> {
  const t = ctx.t;
  const folder = folderOf(ctx);
  if (!folder) {
    return;
  }
  const file = await reviewHooks.pickFile(t("Corrected translations"), t("Import Corrections"));
  // Closing the picker is the user's choice: the busy button ends, nothing else changes.
  if (!file) {
    ctx.refresh();
    return;
  }
  let text: string;
  try {
    text = reviewHooks.readText(file);
  } catch (err) {
    notify(ctx, { tone: "problem", text: t("The file could not be read: {reason}", { reason: String((err as Error).message || err) }) });
    return;
  }
  const overrides = overridesFromFile(file, text);
  const name = path.basename(file);
  if (overrides === null) {
    notify(ctx, { tone: "problem", text: t("{file} is not a corrections file. Use Export for a Translator, fill the Corrected translation column, then import it.", { file: name }) });
    return;
  }
  if (!overrides.length) {
    notify(ctx, { tone: "attention", text: t("{file} has no corrected texts. Fill the Corrected translation column, then import it again.", { file: name }) });
    return;
  }
  const temp = reviewHooks.writeTemp("corrections.json", JSON.stringify({ overrides }));
  notify(ctx, null);
  const outcome = await ctx.run({ label: pl(overrides.length, t("Checking 1 correction"),
    t("Checking {count} corrections", { count: overrides.length })), script: "translate",
    args: importArgs(folder, temp, true), log: "onFailure" });
  const facts = importFacts(outcome.json);
  // Exit 1 is "some rows need a person": the document is still there and still a preview.
  if (!facts) {
    reviewHooks.removeTemp(temp);
    notify(ctx, { tone: "problem", text: outcome.summary });
    return;
  }
  if (!facts.apply) {
    reviewHooks.removeTemp(temp);
    notify(ctx, { tone: "attention", text: t("Nothing to import from {file}: {done} texts already match, {problems} need a look.",
      { file: name, done: facts.done, problems: facts.problems }) });
    return;
  }
  let ask = pl(facts.apply, t("Write 1 corrected text from {file}? A backup is kept.", { file: name }),
    t("Write {count} corrected texts from {file}? A backup is kept.", { count: facts.apply, file: name }));
  if (facts.problems) {
    ask += " " + pl(facts.problems, t("1 row is left out: its text changed since the export or the language is not in the project."),
      t("{count} rows are left out: their text changed since the export or the language is not in the project.", { count: facts.problems }));
  }
  ctx.askConfirm({ text: ask, action: pl(facts.apply, t("Import 1 Correction"), t("Import {count} Corrections", { count: facts.apply })), data: { op: "import", file: temp, count: facts.apply } });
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
    notify(ctx, { tone: "attention", text: t("Nothing to export: no texts are listed here.") });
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
    notify(ctx, { tone: "problem", text: t("The export could not be saved: {reason}", { reason: String((err as Error).message || err) }) });
  }
}

/** The ops the screen sends (each named in `controls` or a row action). */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const t = ctx.t;
  const folder = ctx.project?.folder || "";
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  switch (op) {
    case "redo":
      return redo(ctx, args);
    case "keep": {
      // Keep: redone rows keep their new text; the others stay as they are and leave the list. Journal only.
      if (!folderOf(ctx)) {
        return;
      }
      const { chip, ids } = picked(args);
      const chosen = pick(rowsNow(ctx).rows, chip, ids);
      const redone = chosen.filter((r) => r.entry !== null);
      const plain = chosen.filter((r) => r.entry === null);
      if (redone.length) {
        await runFor(ctx, redone, pl(redone.length, t("Keeping 1 new text"), t("Keeping {count} new texts", { count: redone.length })),
          keepNewArgs(folder, redone));
      }
      if (plain.length) {
        const temp = reviewHooks.writeTemp("select.json", selectionJson(plain));
        await runFor(ctx, plain, pl(plain.length, t("Keeping 1 text as it is"), t("Keeping {count} texts as they are", { count: plain.length })),
          dismissArgs(folder, temp), { temp });
      }
      if (!chosen.length) {
        notify(ctx, { tone: "attention", text: t("Nothing to keep: no texts are listed here.") });
      }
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
        notify(ctx, { tone: "attention", text: t("Nothing to change: none of the chosen texts can take this action.") });
        return;
      }
      const action: Action = { op: "level", what, ids: chosen.map((r) => r.id) };
      const n = chosen.length;
      // Use English removes translations, so it always asks first.
      if (what === "clear") {
        ctx.askConfirm({ text: pl(n, t("Remove the translation of 1 text so the app shows English? A backup is kept."),
          t("Remove the translation of {count} texts so the app shows English? A backup is kept.", { count: n })),
        action: pl(n, t("Use English for 1 Text"), t("Use English for {count} Texts", { count: n })), data: action });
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
      if (!folderOf(ctx)) {
        return;
      }
      const { chip, ids } = picked(args);
      const chosen = pick(rowsNow(ctx).rows, chip, ids).filter((r) => r.entry !== null);
      if (!chosen.length) {
        notify(ctx, { tone: "attention", text: t("Nothing to keep: no redone texts are chosen.") });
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
        notify(ctx, { tone: "attention", text: t("Nothing to put back: no redone texts are chosen.") });
        return;
      }
      const n = chosen.length;
      ctx.askConfirm({ text: pl(n, t("Put back the old text of 1 text? The new text is kept in the backup."),
        t("Put back the old text of {count} texts? The new text is kept in the backup.", { count: n })),
      action: pl(n, t("Restore 1 Old Text"), t("Restore {count} Old Texts", { count: n })), data: { op: "restore", ids: chosen.map((r) => r.id) } });
      return;
    }
    case "edit": {
      const id = typeof a.id === "string" ? a.id : "";
      const value = typeof a.value === "string" ? a.value : null;
      if (!id || value === null) {
        ctx.refresh();
        return;
      }
      await maybeAsk(ctx, t("Save the new text? A backup is kept."), t("Save Text"), { op: "edit", id, value });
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
    case "approveProject": {
      const { data } = rowsNow(ctx);
      const name = data?.approval.name;
      if (!name) {
        notify(ctx, { tone: "attention", text: t("This folder is not known to the tool yet. Open Overview once, then try again.") });
        return;
      }
      ctx.askConfirm({ text: t("Allow Saropa Translate to change the translation files of {name}? Every change keeps a backup.", { name }),
        action: t("Allow Changes"), data: { op: "approveProject", name } });
      return;
    }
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
  const data = ctx.confirmData() as Action | null;
  if (!data || typeof data !== "object") {
    ctx.refresh();
    return;
  }
  await perform(ctx, data);
}

/** The tab count: texts waiting for a person; null before the first check. */
function count(ctx: TabContext): number | null {
  const { data } = dataOf(ctx.check<ReviewCheck>("review"));
  return data ? waiting(allRows(data)) : null;
}

/** The count's status: red when a check held texts back, yellow when others wait, green when none. */
function level(ctx: TabContext): StatusLevel | null {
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
  { fn: "set.value", label: "Edit", gate: "write" },
  { fn: "levels.approve", label: "Approve", gate: "write" },
  { fn: "levels.block", label: "Lock", gate: "write" },
  { fn: "levels.unblock", label: "Unlock", gate: "write" },
  { fn: "levels.clear", label: "Use English Instead", gate: "delete" },
  { fn: "levels.queue", label: "Mark for the Next Run", gate: "write" },
  { fn: "levels.detect_apply", label: "Mark English Changed", gate: "write" },
  { fn: "import_overrides", label: "Import Corrections", gate: "write" },
  // Matches the button the screen shows and Settings' developer control: one wording, "Allow Changes".
  { fn: "projects.approve", label: "Allow Changes", gate: "write" },
];

export const controller: TabController = {
  id: "review",
  section: "run",
  // The prerequisite comes first on every tab; engines fills the redo model picker by itself.
  checks: ["prereq", "review", "engines"],
  controls,
  state,
  count,
  level,
  handle,
  confirm,
};
