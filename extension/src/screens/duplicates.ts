/*
 * Remove Duplicate Texts (owner bug report, contacts): the in-place fix of a language file that lists one text more
 * than once. Such a file cannot be read, so the run, its count and Repair skip that language (hub causes
 * languages_skipped / duplicate_keys); this runs `translate.py duplicate_keys <project> --file F --apply --json`
 * (duplicate-keys.v1): copies that agree are kept once, texts whose copies differ are removed with their "@" entry
 * and translated again on the next run. A whole-file backup is kept, so the result offers Undo (restore --run).
 *
 * Owner decision: a run (Translate, Repair, the Background Helper's jobs) no longer skips such a language; it fixes the
 * file first, with the same backup, and translates it with the rest. Each fix comes back as a `duplicates_fixed`
 * notice (a manual run), a `duplicates_fixed` list (repair-apply.v1) or a job row's `fixed` list (jobs.v1); fixedFiles
 * reads all three into one shape, and fixedLine words it, so every screen says it the same way with its Undo.
 *
 * One place for the run and its sentence; each tab places the line and the Undo in the card the click came from
 * (Translate: the language's row; Problems: the Repairs needed card or the action bar).
 *
 * No vscode import: used by tab controllers and their tests.
 */
import { RemoveDuplicatesData } from "../causes";
import { Cause } from "../progressLine";
import { approvalRefusal, approvalState } from "./approval";
import { RunOutcome } from "./runService";
import { TabContext } from "./tab";

/** Removed texts named in the result line; the rest are counted ("and 4 more"). */
const NAMED_MAX = 12;

/** duplicate-keys.v1 as the screens read it. */
export interface DuplicateKeysDoc {
  schema: "duplicate-keys.v1";
  file: string;
  locale: string | null;
  applied: boolean;
  written: boolean;
  collapsed: string[];
  removed: string[];
  meta_removed: string[];
  refused: string | null;
  backup: string | null;
  backup_run: string | null;
}

/** What a click did, for the tab to place: the line, its level, the language and the backup run Undo restores. */
export interface DuplicatesResult {
  level: "ok" | "attention" | "problem" | "neutral";
  line: string;
  /** The language of the file (the tool's answer, else the token's), so Translate can put the line on its row. */
  locale: string | null;
  /** The backup run of a written change; null when nothing was written (no Undo then). */
  run: string | null;
  /** The log of a run that did not answer, for Open Log beside the line. */
  log: string | null;
}

/** The command line of the fix. The project is the name or folder the tab passes every command. */
export function duplicateKeysArgs(project: string, file: string): string[] {
  return ["duplicate_keys", project, "--file", file, "--apply", "--json"];
}

/** The duplicate-keys.v1 document of a run, or null for anything else. */
export function duplicateKeysDoc(json: unknown): DuplicateKeysDoc | null {
  const doc = json as Partial<DuplicateKeysDoc> | null;
  // Only the right schema with list fields is read: a damaged document must not word a wrong count.
  if (!doc || typeof doc !== "object" || doc.schema !== "duplicate-keys.v1" || !Array.isArray(doc.collapsed) || !Array.isArray(doc.removed)) {
    return null;
  }
  return doc as DuplicateKeysDoc;
}

/** The sentence of a finished run: what was kept once and what was removed, by name. Exported for the tests. */
export function duplicatesLine(t: TabContext["t"], doc: DuplicateKeysDoc): string {
  const file = doc.file;
  // The file had no duplicate (fixed by hand meanwhile): a plain fact.
  if (!doc.collapsed.length && !doc.removed.length) {
    return t("{file} lists no text more than once. Nothing was changed.", { file });
  }
  const head = t("Duplicates removed from {file}: {kept} kept once, {removed} removed.",
    { file, kept: doc.collapsed.length, removed: doc.removed.length });
  // Only removed texts are named: they are the ones that change (translated again on the next run).
  if (!doc.removed.length) {
    return head;
  }
  const named = doc.removed.slice(0, NAMED_MAX).join(", ");
  const more = doc.removed.length - NAMED_MAX;
  const list = more > 0
    ? t("Translated again on the next run: {names} and {more} more.", { names: named, more })
    : t("Translated again on the next run: {names}.", { names: named });
  return `${head} ${list}`;
}

/**
 * Run the fix for one click (a redeemed token, so ctx.clicked is true). Refused without a run when the project's
 * changes are not allowed: the tool would refuse too, and the line says what to press instead.
 */
export async function removeDuplicates(ctx: TabContext, data: RemoveDuplicatesData, project: string): Promise<DuplicatesResult> {
  const state = approvalState(ctx);
  // A write like any other: the approval is checked again at the click, since it may have changed since the draw.
  if (state !== "ok_or_unknown") {
    return { level: state === "read_only" ? "neutral" : "attention", line: approvalRefusal(ctx, state), locale: data.locale, run: null, log: null };
  }
  const outcome: RunOutcome = await ctx.run({ label: ctx.t("Removing duplicate texts"), script: "translate",
    args: duplicateKeysArgs(project, data.file), log: "onFailure",
    // The tab says the result once, in the clicked card (style guide 7.14); the run bar shows only progress.
    resultInTab: true,
    // One language file; without its language known, every row is marked while it runs.
    writesProject: true, writesLocales: data.locale ? [data.locale] : "all" });
  const doc = duplicateKeysDoc(outcome.json);
  // The counts, the Translate rows and Repair change with the file: every reader of it checks again.
  ctx.requestCheck("flutter", "duplicates removed");
  ctx.requestCheck("project", "duplicates removed");
  ctx.requestCheck("repairs", "duplicates removed");
  // Stopped by the person: a plain fact, and the same button starts it again.
  if (outcome.reason === "cancel") {
    return { level: "neutral", line: ctx.t("Stopped. Press Remove Duplicate Texts to start again."), locale: data.locale, run: null, log: null };
  }
  // No document: the tool's own line (the summary) says why, with the log.
  if (!doc) {
    return { level: "problem", line: `${outcome.summary || ctx.t("The duplicate texts were not removed.")} ${ctx.t("Press Remove Duplicate Texts to try again.")}`,
      locale: data.locale, run: null, log: outcome.log };
  }
  // Refused (the English file, a file that changed meanwhile, no backup): the tool's reason, and the hand fix.
  if (doc.refused) {
    return { level: "problem", line: `${doc.refused} ${ctx.t("Correct the file by hand, then check again.")}`, locale: doc.locale ?? data.locale,
      run: null, log: outcome.log };
  }
  return { level: doc.written || (!doc.collapsed.length && !doc.removed.length) ? "ok" : "attention",
    line: duplicatesLine(ctx.t, doc), locale: doc.locale ?? data.locale, run: doc.written ? doc.backup_run : null, log: null };
}

/** The Undo sentences of a written fix, shared by every tab that offers it. */
export function duplicatesUndoText(t: TabContext["t"]): { text: string; done: string } {
  return { text: t("The file before the change is kept as a backup."), done: t("Undone: the file is back as it was, duplicates included.") };
}

/** One file a run fixed before translating (owner decision: duplicates are fixed, never skipped). */
export interface FixedFile {
  file: string;
  locale: string;
  /** Texts listed more than once with the same translation: one copy kept. */
  kept: number;
  /** Texts listed with different translations: every copy removed, then translated. */
  removed: number;
  /** The removed texts' IDs, for the sentence. */
  names: string[];
  /** The backup run Undo restores; null when the fix kept no Undo record. */
  run: string | null;
}

/** The files a run fixed, from its `duplicates_fixed` notices (a manual run's stderr causes). */
export function fixedFromCauses(causes: readonly Cause[] | undefined): FixedFile[] {
  return (causes || []).filter((c) => c.code === "duplicates_fixed" && typeof c.facts.file === "string" && typeof c.facts.locale === "string")
    .map((c) => ({ file: String(c.facts.file), locale: String(c.facts.locale), kept: Number(c.facts.collapsed) || 0,
      removed: Number(c.facts.removed) || 0,
      names: typeof c.facts.keys === "string" && c.facts.keys ? c.facts.keys.split(", ") : [],
      run: typeof c.facts.run === "string" && c.facts.run ? c.facts.run : null }));
}

/** The files a run fixed, from a JSON list (repair-apply.v1 `duplicates_fixed`, a jobs.v1 row's `fixed`). */
export function fixedFromRows(rows: unknown): FixedFile[] {
  // Only rows with a file and a language are read: a damaged list must not word a wrong file.
  return (Array.isArray(rows) ? rows : []).filter((r) => r && typeof r.file === "string" && typeof r.locale === "string")
    .map((r) => ({ file: r.file, locale: r.locale, kept: Array.isArray(r.collapsed) ? r.collapsed.length : 0,
      removed: Array.isArray(r.removed) ? r.removed.length : 0, names: Array.isArray(r.removed) ? r.removed.map(String) : [],
      run: typeof r.backup_run === "string" && r.backup_run ? r.backup_run : null }));
}

/**
 * The result line of one fix a run made. *when* says when the removed texts are translated: "this" run (Translate,
 * a helper job) or the "next" one (Repair, which repairs and does not translate them).
 */
export function fixedLine(t: TabContext["t"], f: FixedFile, when: "this" | "next"): string {
  const head = t("Duplicates removed from {file}: {kept} kept once, {removed} removed.", { file: f.file, kept: f.kept, removed: f.removed });
  // Only removed texts are named: they are the ones translated again.
  if (!f.names.length) {
    return head;
  }
  const named = f.names.slice(0, NAMED_MAX).join(", ");
  const more = f.names.length - NAMED_MAX;
  if (when === "this") {
    return `${head} ${more > 0 ? t("Translated again in this run: {names} and {more} more.", { names: named, more })
      : t("Translated again in this run: {names}.", { names: named })}`;
  }
  return `${head} ${more > 0 ? t("Translated again on the next run: {names} and {more} more.", { names: named, more })
    : t("Translated again on the next run: {names}.", { names: named })}`;
}

/** One cleanup pass of a run (owner ruling D5): placeholders the English text no longer uses, removed from ARB language files. */
export interface CleanedPass {
  /** "start" or "end" of the run. */
  phase: string;
  /** The first cleaned file's language: the row that carries the pass's one Undo. */
  locale: string;
  files: number;
  texts: number;
  /** The one backup run Undo restores for every file of the pass; null when the pass kept no Undo record. */
  run: string | null;
}

/** The cleanup passes a run made, from its `placeholders_cleaned` notices (a manual run's stderr causes). */
export function cleanedFromCauses(causes: readonly Cause[] | undefined): CleanedPass[] {
  // Only notices that name a language are placed: a damaged notice must not word a pass on the wrong row.
  return (causes || []).filter((c) => c.code === "placeholders_cleaned" && typeof c.facts.locale === "string")
    .map((c) => ({ phase: String(c.facts.phase ?? ""), locale: String(c.facts.locale), files: Number(c.facts.files) || 0,
      texts: Number(c.facts.texts) || 0, run: typeof c.facts.run === "string" && c.facts.run ? c.facts.run : null }));
}

/** The result line of one cleanup pass: what was removed and where the one Undo is. */
export function cleanedLine(t: TabContext["t"], pass: CleanedPass): string {
  return t("Placeholders the English text no longer uses were removed from {texts} texts in {files} translation files, so the app still builds.",
    { texts: pass.texts, files: pass.files });
}

/** One registration pass of a run: languages added to the project's own language lists before translating. */
export interface RegisteredPass {
  /** The first added language: the row that carries the pass's one Undo. */
  locale: string;
  /** Every language added, in the words the notice names them. */
  languages: string;
  /** The one backup run Undo restores for every list file of the pass; null when the pass kept no Undo record. */
  run: string | null;
}

/**
 * The registration passes a run made, from its `locales_registered` notices (a manual run's stderr causes).
 * Only notices that name a language are placed: a damaged notice must not word a pass on the wrong row.
 */
export function registeredFromCauses(causes: readonly Cause[] | undefined): RegisteredPass[] {
  return (causes || []).filter((c) => c.code === "locales_registered" && typeof c.facts.locale === "string" && c.facts.locale !== "")
    .map((c) => ({ locale: String(c.facts.locale), languages: String(c.facts.locales ?? c.facts.locale),
      run: typeof c.facts.run === "string" && c.facts.run ? c.facts.run : null }));
}

/** The registration passes of a helper job, from its `registered` rows (hub.write.locale_register.row). */
export function registeredFromRows(rows: unknown): RegisteredPass[] {
  // Only rows that name an added language are read: a damaged list must not word a pass on a wrong row.
  return (Array.isArray(rows) ? rows : []).filter((r) => r && Array.isArray(r.added) && r.added.length > 0)
    .map((r) => ({ locale: String(r.added[0]), languages: r.added.map(String).join(", "),
      run: typeof r.backup_run === "string" && r.backup_run ? r.backup_run : null }));
}

/** The result line of one registration pass (the same words as the notice in causes.ts). */
export function registeredLine(t: TabContext["t"], pass: RegisteredPass): string {
  return t("Added {languages} to the project's own language lists before translating.", { languages: pass.languages });
}

/** The Undo sentences of a registration pass: one Undo restores every list file of the pass. */
export function registeredUndoText(t: TabContext["t"]): { text: string; done: string } {
  return { text: t("The files before the change are kept as one backup."),
    done: t("Undone: the language lists are back as they were, without the languages this run added.") };
}

/** The Undo sentences of a cleanup pass: one Undo takes back every file of the pass. */
export function cleanedUndoText(t: TabContext["t"]): { text: string; done: string } {
  return { text: t("The files before the change are kept as one backup."),
    done: t("Undone: the files are back as they were, with the placeholders the English text dropped.") };
}

/** One check-and-format pass of a run or Repair (hub.write.json_format): language files rewritten in the tool's one JSON layout. */
export interface FormattedPass {
  /** The first formatted file's language: the row that carries the pass's one Undo. */
  locale: string;
  files: number;
  /** The one backup run Undo restores for every file of the pass; null when the pass kept no Undo record. */
  run: string | null;
}

/**
 * The format passes a run made, from its `files_checked` notices (a manual run's stderr causes). Only notices that
 * formatted something and name a language are placed: a notice about a failing file only (it has no `locale`) is
 * worded by causes.ts with its own Open File fix, and a damaged one must not word a pass on the wrong row.
 */
export function formattedFromCauses(causes: readonly Cause[] | undefined): FormattedPass[] {
  return (causes || []).filter((c) => c.code === "files_checked" && typeof c.facts.locale === "string" && c.facts.locale !== "")
    .map((c) => ({ locale: String(c.facts.locale), files: Number(c.facts.formatted) || 0,
      run: typeof c.facts.run === "string" && c.facts.run ? c.facts.run : null }));
}

/** The result line of one format pass (the same words as the notice in causes.ts). */
export function formattedLine(t: TabContext["t"], pass: FormattedPass): string {
  return pass.files === 1 ? t("1 translation file was formatted in the tool's one JSON layout.")
    : t("{count} translation files were formatted in the tool's one JSON layout.", { count: pass.files });
}

/** The Undo sentences of a format pass: one Undo takes back every file of the pass. */
export function formattedUndoText(t: TabContext["t"]): { text: string; done: string } {
  return { text: t("The files before the change are kept as one backup."),
    done: t("Undone: the files are back in the layout they had before.") };
}
