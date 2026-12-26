/*
 * Audit > Problems (plan 5.2, 7.5 and step 5): see and fix what is wrong, row by row or in bulk.
 *
 * The extension side of the tab. It reads the project check (`project`) and the safe fixes and saved
 * bad translations (`repairs`), shapes them into the view model of problemsModel.ts, links each row to
 * its issue in the tool's issue record (`issues`, Audit > Issues), and turns each click into a run of
 * the tool:
 *
 *   Fix / Fix by Rule      repair --apply --select FILE            (fixes that need no checking; no confirm: a backup
 *                                                                    and Undo instead, plan 4.7a R-P11 and 6b)
 *   Accept                 repair --apply --select FILE            (a plural suggestion the person read on its row)
 *   Reject                 nothing runs                             (the suggestion is set aside; the row joins the
 *                                                                    texts to write by hand)
 *   Undo (after a Fix)     restore --run ID --apply                 (puts back only what that Fix wrote, R-P13)
 *
 * Every reversible action adds its own Undo line to the card it ran in. The line stays, whatever the tab says
 * next, until its Undo went through or the person closes it.
 *   Edit                   set <value>                              (inline confirm, backup)
 *   It's Fine              set --accept-finding (Undo: --unaccept-finding)
 *   Accept as Translated   import_overrides --accept-english all on the import's same-as-English rows (one, or
 *                          Accept All as Translated); backup, Undo: restore of its run, protected texts included
 *   It's Fine (short label) findings accept --select (Undo: findings unaccept)
 *   Dismiss All            findings accept --all (the short-label group; inline confirm)
 *   Keep All               findings accept --all --kind KIND [--locale TAG] (Undo: findings unaccept, per check id)
 *   Always Keep in English projconf change --op add-english-only | add-dnt (Undo: the remove op)
 *   Remove Translation     set --remove                             (one click, backup, Undo: restore of its runs)
 *   Remove Unused Text     keyscan remove --json                    (one click with a one-click token, which is the
 *                                                                    tool's "yes" (O1); whole-file backup, Undo puts
 *                                                                    the language files back byte for byte)
 *   Open in Code           opens the source file at the line (a token; the screen never sees a path)
 *   Hide Known Problems    catalog_check --init-baseline            (inline confirm)
 *   Remove Bad ...         bad_translations --purge                 (inline confirm)
 *   Fix Plural Texts       plural_forms --apply                     (inline confirm, backup)
 *   Check Meaning with Model semantic_check                         (model run, inline confirm each time)
 *   Issue N                opens Audit > Issues at the row's issue (nothing runs)
 *   Allow Changes          projects approve --yes                   (the notice's button when changes to the
 *                                                                    project are not allowed yet; inline confirm)
 *   Allow This Difference  projconf change --op add-parity-exception (reason required) | add-identical-allowed
 *                                                                   (inline bar in the row; settings UI plan 4.5)
 *   Add to Glossary        projconf change --op add-glossary        (inline bar with term and translation; O-S2)
 *   Translate Again        run <project> --locale L --key=K         (a held text, or a broken plural form that needs new
 *                                                                    words (D8), once more; model run, inline confirm;
 *                                                                    first the same run with --dry-run, read only, so a
 *                                                                    text the run would leave out is said, not asked)
 *   Write by Hand          set <value>                              (Edit started from the held answer minus its
 *                                                                    fixed number; Edit's own Save and inline confirm)
 *   Accept as Is           set --accept-held --answer-hash          (a held answer that used the same words for one
 *                          --current-hash --json                     as for many, shown on the card beside the kept
 *                                                                    text and written unchanged on one click; the
 *                                                                    tool's own hashes name the answer and text
 *                                                                    shown; backup, Undo: restore of its run)
 *
 * Held texts (run-dry.v1 `held`, read by the "flutter" check after each project check) are rows of their own
 * group: the run does not send them again, so each row offers its fixes, Edit (by hand, `set`) and Translate
 * Again. Nothing runs by itself; Translate Again runs only from its confirm click.
 *
 * The two projconf rows change the tool's copy of the project settings only; Save to Project on
 * Overview writes them into the project, as for Always Keep in English.
 *
 * Every write into the project's files names it by its registered name and needs changes allowed
 * (hub.write.approval); the tab checks that first so a refused write never looks like a broken row.
 *
 * Rules kept: nothing is written before an inline confirm except the undoable choices (It's Fine and Keep in
 * English, which change no translation, and Fix by rule, Accept, Write Text, Accept as Is and Import Corrections, which keep a
 * backup and offer Undo: owner ruling 6b, reversible actions run on their click); a model run gets the owner go-ahead only
 * from its confirm click; every op ends in something visible (a run on the run bar, a confirm bar,
 * a row turning red or leaving, or a notice line); one result never hides another.
 */
import { reportError, safe, t } from "../../errorReport";
import { traced } from "./tabTrap";
import { UndoData, backupRunOf, isUndoData, offerUndo, runUndo } from "../undo";
import { brokenCard, brokenFilesView, isResolveConflict, RESOLVE_CONFLICT_KEY_PREFIX, resolveConflictFile, ResolveConflictData, resolveConflict, resolveUndoText } from "../conflicts";
import { duplicatesUndoText, fixedFromRows, fixedLine, formattedLine, formattedUndoText, removeDuplicates } from "../duplicates";
// W9: Overview's Repairs needed card is drawn here; its controller runs it with a context of its own (cardCtx).
import { controller as overview, partCtx, repairCards, setTargetLine, shownResult } from "./overview";
import { APP_UPDATE_KEY_PREFIX, AppUpdateConfirm, REPAIR_CARD, appUpdateView, applyMayHaveWritten, askAppUpdate, dismissAppUpdate,
  mayHaveWritten, recordRepairWrite, repairWroteAt, runAppUpdate, splitCounts } from "../repairStatus";
import { TabId } from "../protocol";
import { Fix, REMOVE_DUPLICATES_KEY_PREFIX, RemoveDuplicatesData, ScreenFix, causeCard, isRemoveDuplicates, screenFix } from "../../causes";
import * as fs from "fs";
import { atSection, pinLog } from "../../pathLinks";
import { tempDir } from "../../rootProbe";
import * as path from "path";
import { fileName } from "../../paths";

import { TranslateFacts } from "../../checks/kinds/flutter";
import { languageHealthArgs } from "../../checks/kinds/project";
import { IssuesDoc } from "../../checks/kinds/issues";
import { RepairsData } from "../../checks/kinds/repairs";
import { SettingsData } from "../../checks/kinds/settings";
import { CheckResult, PrereqData, ProjectCheck } from "../../checks/types";
import { RunOutcome, StepItem, localesOf } from "../runService";
import { StatusLevel } from "../status";
import { ControlSpec, TabContext, TabController } from "../tab";
import { nextStep, plan, stepped, stoppedIn, unstepped } from "../steps";
import { approvalOpLine, approvalRefusal, approvalStaleFor, approvalState, approvalSwitch, changeApproval } from "../approval";
import {
  BLOWUP_CHECK, FixAllView, checkerWasUpdated, FocusArgs, LABEL_KIND, LabelItem, OWN_CHECK_KINDS, ProblemsState, RowView, canRetranslate, needsRetranslation, acceptArgs, actionSettings, dismissLabelArgs, dismissedItems, restoreLabelArgs, keepKindArgs, KEEP_ALL_KINDS,
  buildBad, buildGroups, buildHeldRows, buildRows, retryArgs, forgetBadArgs, forgetBadUndoArgs, fileUndoArgs, glossaryValue, hideKnownArgs, identicalAllowedValue,
  meaningArgs, oneLine, parityExceptionValue, parseFocus, pluralApplyArgs, pluralApplyResult, pluralPreviewArgs, pluralPreviewFiles, projconfArgs, removeArgs, removeUnusedArgs, removeUnusedPreviewArgs, removalLocales, uncheckedResources, keptTranslations, keptKeys, removedKeys, repairApplyArgs, revertEnglishArgs,
  RefusedItem, keptItems, recordRunArgs, recordedRun, refusedItems, removalInterrupted, removalPutBack, removalWithoutUndo, removalWritten, runStartedIn, removedCount, removedItems, unusedItemKey, unusedItemsText,
  repairApplyResult, setValueArgs, shrinkKnownArgs, unacceptArgs, fixUndoArgs, restoreResult, splitFixes, withoutRejected,
  runPreviewArgs, runPreview, runListArgs, listedRuns,
  PathView, brokenSteps, countTexts, listedProblems, onWarningPath, pathView, warningSteps, snapshotArgs, snapshotProblems, withPlacesUnknown,
  retryCheckArgs, retryPlan, acceptHeldArgs, removalsView, screenRows,
} from "./problemsModel";
import { offers } from "./problemsModel";
import { outdatedSentence } from "../../outdated";
// The Failed translations card: the report for an AI made after every check, its Copy, Open and Paste Fixes.
import { FAILED_ANCHOR, copyFailed, dismissFailed, failedView, pastedAnswer } from "./problemsFailed";
// The Brief for AI Tool card: the texts no rule can fix, briefed for the developer's own AI coding tool, then checked.
import { checkBrief, copyBrief, dismissBriefNote, handoverAnchor, handoverView, makeBrief, meaningLocales,
  queueBrief, undoBrief } from "./problemsHandover";
// Fix All: every language in one click (rule fixes, the model, one brief, Check Result) (problemsFixAll.ts).
import { FIX_EVERYTHING_ANCHOR, FIX_EVERYTHING_KEY, FIX_EVERYTHING_UNDO, FIX_EVERYTHING_OPS, FixAllDeps, checkEverything, closeEverything, copyEverything,
  fixEverything, fixEverythingView, fixingEverything, modelUndoStands, stopFixEverything, takeBackModelSteps } from "./problemsFixAll";
// Fix This Language: one guided flow per language that composes the rule repairs and the briefs above (problemsGuided.ts).
import { FixSummary, GUIDED_OPS, GuidedDeps, GuidedScope, guidedAnchor, guidedCheck, guidedDismiss, guidedOwns, guidedStart, guidedUndoAi, guidedView,
  rowsComplete } from "./problemsGuided";
import { ImportOrigin, importArgs, newImportRunId } from "./reviewModel";
import { ImportOptions, prepareImport, reviewHooks } from "./review";
import { issueOfRow, toolFixable } from "./issuesModel";
import { levelsUndoArgs, modelLabel, queueArgs, selectionJson } from "./reviewModel";
// The History filter is the Issues record drawn inside this screen: its controller runs with a context of its own
// (historyCtx), the way Overview's Repairs needed card does (cardCtx). Fix N Problems also runs its project-file step.
import { controller as issuesTab, fixProjectFiles, issuesState } from "./issues";

/** The ops of the Brief for AI Tool card; each names its card (`card`) so its lines stay in it. */
const BRIEF_OPS = ["makeBrief", "followupBrief", "copyBrief", "checkBrief", "undoBrief", "queueBrief", "meaningBrief", "dismissBrief"];

/** Every control of the tab, by inventory id (owner rule R34; the inventory test reads these). */
// Edit, It's Fine, Allow This Difference, Add to Glossary and Check Meaning with Model moved to the For Translators tab
// (tabs/translators.ts CONTROLS); their handlers stay in this file, and that tab forwards to them.
const CONTROLS: ControlSpec[] = [
  // Plan 4.7a R-P11: the primary names what Fix is ("by Rule"); it writes only fixes that need no checking.
  { fn: "repair.apply", label: "Fix Texts by Rule", gate: "write" },
  // Fix N Problems: the one primary button. Its project-file step is the tool's own fix-all of the issue record.
  { fn: "issues.fix_all", label: "Fix N Problems", gate: "write" },
  // Retranslate: marks looped or garbled texts for the next run. It queues; it never runs a model.
  { fn: "levels.queue", label: "Retranslate", gate: "write" },
  // W9: Overview's Repairs needed card is drawn here: its preview of the safe fixes, and the bad saved translations
  // it reads (the same list as Remove Bad Translations).
  { fn: "repair.preview", label: "Repairs needed", gate: "auto" },
  { fn: "bad_translations.check", label: "Remove Bad Translations", gate: "auto" },
  // R-P14: a plural suggestion is written only from its own Accept, after the person read it on the row.
  { fn: "repair.apply", label: "Accept", gate: "write" },
  // R-P13: Undo on the Fix result line puts back exactly what that Fix wrote (restore of its run).
  { fn: "restore", label: "Undo", gate: "write" },
  // The Long texts list: a value over the length limit accepted as it is, with a one-line note (same record, Undo below).
  { fn: "set.accept_finding", label: "Accept This Text", gate: "write" },
  { fn: "set.unaccept_finding", label: "Undo", gate: "write" },
  { fn: "findings.accept", label: "Dismiss All", gate: "write" },
  { fn: "findings.unaccept", label: "Undo", gate: "write" },
  { fn: "set.remove", label: "Remove Translation", gate: "delete" },
  // Bug 29: wrong-script translations (Korean in Hebrew) back to English in one run, one backup, Undo; no model.
  { fn: "repair.apply", label: "Revert to English", gate: "delete" },
  { fn: "keyscan.remove", label: "Remove Unused Text", gate: "delete" },
  { fn: "projconf.change", label: "Always Keep in English", gate: "write" },
  { fn: "catalog_check.init_baseline", label: "Hide Known Problems", gate: "write" },
  { fn: "bad_translations.purge", label: "Remove Bad Translations", gate: "delete" },
  // The doubled plural form card: one press, every language file.
  { fn: "plural_forms.apply", label: "Fix Plural Texts", gate: "write" },
  // Owner report (Repair N Texts): a skipped language's file that lists a text twice, fixed in the Repairs needed card.
  { fn: "duplicate_keys", label: "Remove Duplicate Texts", gate: "write" },
  // Owner report (contacts' app_bn.arb): a language file left with git conflict markers, resolved in its own card.
  { fn: "resolve_conflict", label: "Resolve Conflict", gate: "write" },
  // The notice's button when changes are not allowed yet: the same control and wording as Review's.
  { fn: "projects.approve", label: "Allow Changes", gate: "write" },
  // A held text sent once more on purpose (run for one named key; the hold does not apply to named keys).
  { fn: "run.real", label: "Translate Again", gate: "model" },
  // A held text's Edit opened with the model's answer minus its fixed number; it saves through set like Edit.
  { fn: "set.value", label: "Write by Hand", gate: "write" },
  // A held answer that used the same words for one as for many, kept as it is on one click (backup and Undo).
  { fn: "set.accept_held", label: "Accept as Is", gate: "write" },
  // Plan 4.7a R-P1 to R-P3: every problem (or the shown or ticked ones) in one file for an AI; read only.
  { fn: "problems_export", label: "Brief for AI Tool", gate: "read" },
  // The Failed translations card (owner, 2026-12-13): the report is made by itself after every check; Copy for AI and
  // Open Report read it; Paste Fixes and Import Fixes bring the answers back through the same import as below.
  { fn: "failed_report", label: "Failed translations", gate: "auto" },
  { fn: "failed_report", label: "Brief for AI Tool", gate: "read" },
  { fn: "failed_report", label: "Open Report", gate: "read" },
  // The Brief for AI Tool card (plan non_native_fix_flow.md Decisions 5 and 6): the plan is made by itself after every
  // check; making a brief backs up the listed files first (the hub's backup folder, never the project); Check Result
  // reads the project again; Undo AI Edits restores the brief's backup run; Queue for Next Run only marks texts.
  { fn: "handover.plan", label: "Texts for an AI tool", gate: "auto" },
  { fn: "handover.make", label: "Brief for AI Tool", gate: "read" },
  { fn: "handover.make", label: "Copy Brief", gate: "read" },
  { fn: "handover.make", label: "Open Brief File", gate: "read" },
  { fn: "handover.check", label: "Check Result", gate: "read" },
  { fn: "restore", label: "Undo AI Edits", gate: "write" },
  // Fix This Language: the rule repairs of one language (the Fix Texts by Rule write, backup and Undo), then the briefs for
  // what is left (the Brief for AI Tool buttons above), then the developer's Check Result. It composes those controls.
  { fn: "repair.apply", label: "Fix This Language", gate: "write" },
  { fn: "levels.queue", label: "Queue for Next Run", gate: "write" },
  { fn: "import_overrides", label: "Paste Fixes", gate: "write" },
  { fn: "import_overrides", label: "Import Fixes", gate: "write" },
  // R-P10: the AI's answers come back through the same import as Review's, with who wrote them (--origin).
  { fn: "import_overrides", label: "Import Corrections", gate: "write" },
  // Owner ruling: an imported answer refused only for matching the English is kept on its own click (one row or
  // all of them), through the same import with --accept-english; every other check still applies.
  { fn: "import_overrides", label: "Accept as Translated", gate: "write" },
];

/** The reason recorded with a removal the user made here (stored in the tool's history, not shown). */
const REMOVE_REASON = "Removed on the Problems screen";

/** The reasons "It's Fine" offers, by id; the screen shows its own words, the tool stores these. */
export const FINE_REASONS: Readonly<Record<string, string>> = {
  correct: "Correct as it is",
  name: "A name or brand",
  same: "The same word in this language",
  unit: "A unit, code or symbol",
};

/**
 * Files the tab writes for a run (the repair selection). Replaceable so tests never touch the disk;
 * the files go to the system's temporary folder, never into the project.
 */
export const problemsFiles = {
  writeTemp(text: string): string {
    const file = path.join(tempDir(), `saropa-repair-select-${process.pid}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}.json`);
    // A full or unwritable temp folder is named in the log with the file; the caller's click shows the failure in its card.
    traced("problems write repair selection", t("The repair selection could not be saved."), [file], () => fs.writeFileSync(file, text, "utf8"));
    return file;
  },
  removeTemp(file: string): void {
    try {
      fs.unlinkSync(file);
    } catch {
      // A selection file left behind in the temporary folder harms nothing.
    }
  },
  /** A free temp file name for the uncut list (the tool writes it). */
  tempName(): string {
    return path.join(tempDir(), `saropa-problems-all-${process.pid}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}.json`);
  },
  /** The text of a file the tool wrote, or null when it cannot be read. */
  readText(file: string): string | null {
    try {
      return fs.readFileSync(file, "utf8");
    } catch {
      return null;
    }
  },
};

/** What the tab remembers between calls (ctx.memory, cleared when another folder is opened). */
interface Memory {
  /** The list read under way (uncut list or one language's), so a flow waits for it instead of colliding with it. */
  reading?: Promise<void> | null;
  /** List reads the screen asked for while a flow ran: made when the flow ends. */
  deferred?: { all?: boolean; language?: unknown };
  busy: string[];
  errors: Record<string, string>;
  /**
   * Set while Fix All's step 1 runs: every row written or removed is also noted here. `gone` starts over when a newer
   * check lands between two writes, so it cannot say all that one action wrote.
   */
  wrote?: Set<string>;
  /** The result lines made by Fix All's step 1: their Undo takes the model's later writes back first. */
  fixAllUndos?: string[];
  /** Rows written successfully, hidden until a newer project check replaces the one they came from. */
  gone: string[];
  goneAt: string | null;
  /**
   * The check time of the result the checker-updated note was first shown on, or null. Any later result hides the
   * note even if the record that clears it could not be written (a failed save would otherwise bring the note back
   * after every check, a loop with no way out).
   */
  checkerNoteAt: string | null;
  notice: ProblemsState["notice"];
  /**
   * The last refused Accept as Is (row id, the tool's line, the card it was clicked in), until another line replaces
   * it. Fix (second harden pass, item 3): the refusal read the held list again, and when that list no longer held the
   * text its row left, taking the line with it. The line is then shown as a notice in place (problemsState).
   */
  heldRefused?: { id: string; text: string; anchor?: string; resource: string; key: string; locale: string;
    /** The time of the held list the refusal was made against ("flutter" check `at`): only a newer one decides. */
    at: string | null } | null;
  /**
   * The Undo of every reversible action that still stands, oldest first. Kept apart from the notice: the one
   * Undo used to live on the notice, so the next line (another action, an error) threw it away.
   */
  undos: UndoEntry[];
  /** Counts the Undo entries made, so each line's click names its own entry. */
  undoSeq: number;
  focus: FocusArgs | null;
  focusSeq: number;
  /** Tokens already issued per file and line, so a redraw does not ask the store again. */
  refs: Map<string, string>;
  /** The green line of a row whose Allow This Difference or Add to Glossary went through, by row id. */
  notes: Record<string, string>;
  /**
   * One language's own problem list, read when the shared list was cut short. `at` is the project
   * check it belongs to (a newer check makes it old); `data` is null while it is being read or when
   * the read failed, which also keeps a failed read from starting again by itself. `failed` is set once
   * the read failed (with its log, when one was written), so the screen shows the error and Try Again.
   */
  language: { locale: string; at: string; data: ProjectCheck | null; failed?: { log: string | null; reason?: string } } | null;
  /** The check time of the preview a successful plural fix came from: its count is out of date until a newer one. */
  pluralsDoneAt: string | null;
  /**
   * Repair ids of the plural suggestions the person turned down (Reject, plan 4.7a R-P14). Kept across checks: the
   * same suggestion for the same text keeps its id, so it is not offered again; a new suggestion has a new id.
   */
  rejected: string[];
  /**
   * The guided path's total per level (plan 4.7b): the most texts left since the path appeared, so progress reads
   * "done of total" across writes and checks. Back to 0 once nothing of that level is left.
   */
  pathTotals: { broken: number; warning: number };
  /** The last export for an AI (R-P3): its result line, kept until another export or a new folder. */
  exported: ProblemsState["exported"];
  /**
   * The rows the last import left out, each with the tool's reason (R-P10), shown in the action bar card. The language
   * and text ID are kept so the view can name the listed problem row of the same text (its Edit).
   */
  importRefused: RefusedRow[];
  /**
   * Counts every time the left-out list is replaced as a whole (an import, its check, the card's close). Accept as
   * Translated merges its result only into the list it chose from. Fix (review): that test compared the array itself,
   * and an Undo that put rows back during the run made a new array, so the merge was skipped and the rows the run
   * still refused never appeared. An Undo or an accept edits the same list, so it does not count.
   */
  importListSeq: number;
  /** Who wrote the answers of the last import, so Accept as Translated imports its rows with the same origin. */
  importOrigin: ImportOrigin;
  /**
   * The uncut list for the project check it belongs to (`at`): `problems` null while it is read or after a failed
   * read (`failed`, with its log), so a failure does not start again by itself.
   */
  snapshot: { at: string; problems: ProjectCheck["problems"] | null; failed?: { log: string | null; reason?: string } } | null;
  /**
   * The rows a Remove Unused Text button named just before its one-click token arrived (op `removeUnusedAt`), so the
   * click removes those rows only; used up by the click.
   */
  unusedAt: string[] | null;
  /** Where that button sits when it is neither a row nor the action bar ("block", "totals"), else null. */
  unusedFrom: string | null;
  /** An old link to the Issues screen (openScreen("issues", ...)): show the History filter, once per sequence number. */
  historyFocus?: { seq: number; number: number | null } | null;
}

/** How the last undoable action is undone. */
type Undo =
  | { kind: "fine"; rows: { row: RowView; check: string }[]; labels?: LabelItem[] }
  | { kind: "keep"; op: "remove-english-only" | "remove-dnt"; value: string }
  /**
   * A Fix run (R-P13): its run id (the backup folder's name), the rows it wrote (shown again at once when undone)
   * and their languages (the only language rows the run bar marks as being written).
   */
  | { kind: "fix"; run: string; ids: string[]; locales: string[];
    /** Set when the run wrote a person's own texts (Write Text, a person's import): Undo includes protected texts. */
    includeProtected?: true;
    /**
     * What wrote the run, for the Undo result sentence: absent for a Fix, "write" for Write Text, "remove" for
     * Remove Translation. Fix: every Undo said "Fixes undone: N.", which is wrong after a removal or a person's text.
     */
    what?: "write" | "remove";
    /**
     * Accept as Translated: the import rows it kept. When its Undo goes through they are listed again with their
     * Accept button, since the texts are back to what they were and still need that decision.
     */
    importRows?: RefusedRow[];
    /**
     * Every run of an action that wrote one run per row (Remove), oldest first; absent for one run (`run`).
     * Undo restores them newest first, and what it did not reach stays the Undo.
     */
    runs?: string[] }
  /**
   * A whole-file run (Fix Plural Texts, Remember Known Problems): restore puts the files back, or refuses when
   * one changed since. `what` picks the sentence; `locales` are the languages the files hold (none for the list).
   */
  | { kind: "files"; run: string; what: "plurals" | "known" | "unused" | "duplicates" | "conflict" | "formatted"; locales: string[] | "all";
    /**
     * Remove Unused Texts writes one whole-file run per English file: every run, oldest first (absent for one,
     * `run`). Undo restores them newest first, and what it did not reach stays the Undo.
     */
    runs?: string[];
    /** The rows the runs took off the list (Remove Unused Texts): an Undo shows them again at once. */
    ids?: string[] }
  /**
   * Remove Bad Translations: the purge's journal id (bad-translations.v1 `undo_id`). Undo puts the removed saved
   * translations back, except any saved again since.
   */
  | { kind: "bad"; id: string }
  /**
   * Retranslate: the texts were marked for the next run under this action id (levels queue --action-id). Undo takes back
   * exactly that marking (levels undo --action-id); no translation file was written, so there is no backup run.
   */
  | { kind: "queue"; actionId: string }
  /**
   * Fix N Problems: every Undo its steps made (rule fixes, unused-text removals, bad saved translations, project files),
   * oldest first, taken back newest first by one click. What an Undo could not reach stays here, so the next click
   * continues where this one stopped.
   */
  | { kind: "all"; parts: Undo[] };

/** One standing Undo and the line it is offered on. */
interface UndoEntry {
  id: string;
  undo: Undo;
  tone: "ok" | "warn" | "bad" | "neutral";
  /** What the action did; replaced by the reason when an Undo of it did not go through. */
  text: string;
  /** What the action was done to ("greetingName in German"), so two alike results are told apart; "" when the text says it. */
  subject: string;
  /** The result sentence of the action, which never changes: with the subject it tells whether two lines are alike. */
  title: string;
  /** The card of the click that made it. */
  anchor: string;
  /** Set while its Undo runs: the button waits, so one change is not taken back twice. */
  busy?: true;
  /** The log of an Undo that failed, or of an action whose run bar stepped aside (resultInTab). */
  logRef?: string;
}

/** The confirm data of each confirmable action (kept in the extension; only text goes to the screen). */
type Pending =
  | { kind: "edit"; row: RowView; value: string }
  | { kind: "remove"; rows: RowView[] }
  | { kind: "removeUnused"; rows: RowView[] }
  | { kind: "hideKnown"; count: number }
  | { kind: "meaning"; locales: string[] }
  | { kind: "dismissLabels" }
  /** Keep All: every text of one rule code kept as it is, in one language (locale) or all of them (null). */
  | { kind: "keepKind"; group: string; locale: string | null }
  /** Fix All's click: the go-ahead for that flow's one model run (problemsFixAll.ts). */
  | { kind: "fixEverything" }
  | { kind: "plurals" }
  /** Import Corrections: the checked temp file, its count and languages, and who wrote the answers. */
  | { kind: "import"; file: string; count: number; locales: string[]; origin: ImportOrigin }
  /** Translate Again: one held text, by its row (key and language). */
  | { kind: "retry"; row: RowView }
  /** The notice button's one click: allow (true) or take back (false) changes to the named project. */
  | { kind: "approveProject"; name: string; allow: boolean }
  /** A Remove Unused Text button's one click: the removable rows its token was issued for (removeUnusedToken). */
  | { kind: "removeUnusedClick"; ids: string[] }
  /** Fix N Problems: every rule-based fix at once (named apart from the Issues record's own "fixAll" question). */
  | { kind: "fixProblems" };

/**
 * Clear the tab's notice line. Fix (third review round, item 1): a carried Accept as Is refusal (heldRefused) is drawn
 * as the notice, so every place that clears the notice clears it too; otherwise a closed or replaced line came back
 * once its held row left the list.
 */
function clearNotice(mem: Memory): void {
  mem.notice = null;
  mem.heldRefused = null;
}

/** The tab's memory, made on first use. */
/**
 * The Undo lines of the rule fixes made with this context's memory, for a screen that runs them away from this tab
 * (Status > Finish draws them in its row and sends the click back as this tab's "undo").
 */
export function ruleUndos(ctx: TabContext): { id: string; text: string; busy: boolean }[] {
  return memoryOf(ctx).undos.map((u) => ({ id: u.id, text: u.text, busy: !!u.busy }));
}

/** Why the last rule fix did not go through, or null: the notice it left in this context's memory. */
export function ruleFailure(ctx: TabContext): string | null {
  const notice = memoryOf(ctx).notice;
  return notice?.tone === "bad" ? notice.text : null;
}

function memoryOf(ctx: TabContext): Memory {
  const m = ctx.memory as Partial<Memory>;
  // Fields are filled one by one, so a memory from an older build of the tab still works.
  m.busy ??= [];
  m.errors ??= {};
  m.gone ??= [];
  m.goneAt ??= null;
  m.checkerNoteAt ??= null;
  m.notice ??= null;
  m.undos ??= [];
  m.undoSeq ??= 0;
  m.focus ??= null;
  m.focusSeq ??= 0;
  m.refs ??= new Map();
  m.notes ??= {};
  m.language ??= null;
  m.pluralsDoneAt ??= null;
  m.rejected ??= [];
  m.pathTotals ??= { broken: 0, warning: 0 };
  m.exported ??= null;
  m.importRefused ??= [];
  m.importListSeq ??= 0;
  m.importOrigin ??= "ai";
  m.snapshot ??= null;
  m.unusedAt ??= null;
  m.unusedFrom ??= null;
  return m as Memory;
}

/** The newest usable project check: this run's data, or the last good one when this run failed. */
function projectData(result: CheckResult<ProjectCheck> | null): ProjectCheck | null {
  if (!result) {
    return null;
  }
  return result.ok ? result.data : result.lastGood?.data || null;
}

/** The newest settings check data (this run's, or the last good one beside a failure), or null. */
function settingsData(ctx: TabContext): SettingsData | null {
  const result = ctx.check<SettingsData>("settings");
  // Nothing read yet: the row actions use their plain words.
  if (!result) {
    return null;
  }
  return result.ok ? result.data : result.lastGood?.data || null;
}

/**
 * The project argument most commands take: the name the tool knows the project by when the check
 * says it knows it, else the folder (which then holds the project's own settings).
 */
export function projectArg(ctx: TabContext): string {
  const data = projectData(ctx.check<ProjectCheck>("project"));
  if (data?.project?.registered && data.project.name) {
    return data.project.name;
  }
  return ctx.project?.folder || "";
}

/** A token for a project-relative file, cached in memory (absolute paths stay in the extension). */
function refFor(ctx: TabContext, mem: Memory, file: string, line?: number): string {
  const absolute = path.isAbsolute(file) || !ctx.project ? file : path.join(ctx.project.folder, file);
  const id = `${absolute}\u001f${line ?? ""}`;
  let token = mem.refs.get(id);
  if (!token) {
    token = ctx.ref(absolute, line);
    mem.refs.set(id, token);
  }
  return token;
}

/** The unavailable card for a missing prerequisite or folder, or null when everything is there. */
function unavailableFor(ctx: TabContext, prereq: PrereqData | null, check: ProjectCheck | null): ProblemsState["unavailable"] | null {
  const t = ctx.t;
  // W9: Overview is gone. The Translate home shows a missing prerequisite with its fix; Setup > Languages chooses the
  // English file and adds languages.
  const home = { label: t("Open Translate"), command: "saropaTranslate.openScreen", arg: "translate" };
  // The section is named: Setup > Languages opens with its language sections closed.
  const languages = { label: t("Open Languages"), command: "saropaTranslate.openScreen", arg: ["languages", { section: "languages" }] };
  if (!ctx.project || prereq?.state === "no_folder") {
    return { title: t("No folder is open"), why: t("Open your app's folder to see its translation problems."),
      action: { label: t("Open Folder"), command: "vscode.openFolder" } };
  }
  // Python and the tool files are set up from the Translate home, which shows the full card with its fix.
  if (prereq && prereq.state !== "ok") {
    return { title: t("Not ready to check yet"), why: t("Something the check needs is missing. Translate shows what and how to fix it."), action: home };
  }
  if (check?.state === "no_files") {
    return { title: t("No translation files found"), why: t("Problems appear here once the folder has translation files."), action: languages };
  }
  // English only: the card stays only when there is nothing to list. Unused texts (certain or uncertain) are
  // listed even before a second language exists, so they are not hidden behind "add a language".
  if (check?.state === "only_english" && !(check.unused || []).length && !(check.not_in_catalog || []).length) {
    return { title: t("Only English so far"), 
      // The link names the section like the button (atSection).
      why: atSection(t("Add a language on [Setup > Languages](tab:languages); its problems will show here."), "languages", "languages"),
      action: languages };
  }
  return null;
}

/**
 * The notice as the screen gets it. A notice with Allow Changes carries the button's one-click token,
 * so its first click allows (owner ruling: one click). Without a token (changes are allowed by now,
 * or the host issues none) the button is left out rather than offered without a way to act.
 */
function noticeView(ctx: TabContext, notice: ProblemsState["notice"]): ProblemsState["notice"] {
  // A cause's button is resolved on every draw: a one-click token or a file link is only good for the state it is in.
  if (notice?.fixOf) {
    const { fixOf, ...rest } = notice;
    const fix = screenFix(fixOf, ctx, notice.anchor ?? null);
    return { ...rest, ...(fix ? { fix } : {}) };
  }
  if (!notice?.approve) {
    return notice;
  }
  // Fix: on a read-only project the sentence kept the yellow warning it was set with, though nothing can clear it.
  if (approvalState(ctx) === "read_only") {
    return { ...notice, tone: "neutral", approve: false, text: approvalRefusal(ctx, "read_only") };
  }
  const sw = approvalSwitch(ctx, (allow, name): Pending => ({ kind: "approveProject", name, allow }));
  // Changes are allowed by now: the "not approved" warning is out of date and has nothing left to fix, so it goes.
  if (sw?.allowed) {
    return null;
  }
  // No button can be offered (unknown folder or no token host): the warning must still name its fix, so the
  // text becomes the line that says what to do (open Overview once), not "Use Allow Changes" with no button.
  if (!sw) {
    return { ...notice, approve: false, text: approvalOpLine(ctx) };
  }
  // While the click's run is under way the button is left out: the run bar shows the spinner, and a
  // second click cannot start the same run again.
  if (sw.busy) {
    return { ...notice, approve: false };
  }
  // A click with an outdated token changed nothing: the notice says so, with the fresh button.
  return sw.stale ? { ...notice, tone: "warn", text: approvalStaleFor(ctx, false), approveToken: sw.token }
    : { ...notice, approveToken: sw.token };
}

/** The places outside the rows and the action bar whose buttons start runs; each has its own run slot. */
function placeOf(from: unknown): "block" | "totals" | null {
  // Only known places: an unknown one would name a card that is not drawn.
  return from === "block" || from === "totals" ? from : null;
}

/** The doubled plural form card from the newest preview, or null when there is nothing to fix. */
function pluralsView(ctx: TabContext, mem: Memory): ProblemsState["plurals"] {
  const result = ctx.check<RepairsData>("repairs");
  const data = result?.ok ? result.data : result?.lastGood?.data || null;
  const found = data?.plurals;
  const left = Math.max(0, Number(found?.left) || 0);
  const readOnly = approvalState(ctx) === "read_only";
  // A file the scan gave up on stays in the card with its fix (open it, then Try Again): a warning without its fix is
  // never drawn, and hiding the file would make "nothing to fix" read as "all files checked".
  const skipped = (Array.isArray(found?.skipped_files) ? found!.skipped_files! : []).map((s) => ({
    file: String(s.resource), locale: String(s.locale || ""), key: String(s.key || ""), seconds: Math.round(Number(s.seconds) || 0), notStarted: s.not_started === true,
    ref: ctx.project?.folder ? ctx.ref(path.join(ctx.project.folder, ...String(s.resource).split("/"))) : null,
  }));
  // Nothing to fix, nothing left for a hand edit and nothing skipped.
  if (!found || (!found.texts && !left && !skipped.length)) {
    return null;
  }
  // The fixable counts are from before the fix that just ran (a newer check replaces them). Fix (review): the
  // whole card went, with the sentence on the texts left for a hand edit, which the fix does not touch; that
  // sentence stays until the newer check.
  if (mem.pluralsDoneAt !== null && result?.at === mem.pluralsDoneAt) {
    return left || skipped.length ? { texts: 0, files: [], left, readOnly, skipped } : null;
  }
  // Each change before and after, so the person sees what the button does before pressing it. The tool
  // already bounds the list; an older tool sends no `values`, and the card then shows the counts alone.
  const files = found.files.map((f) => {
    const listed = Array.isArray(f.values);
    const changes = listed ? f.values!.map((v) => ({ key: String(v.key), before: String(v.before), after: String(v.after) })) : [];
    // "more" counts only texts a list left out; with no list at all there is nothing it left out.
    const more = listed ? Math.max(0, Number(f.more) || f.texts - changes.length) : 0;
    return { file: f.resource, locale: f.locale, texts: f.texts, changes, more };
  });
  return { texts: found.texts, files, left, readOnly, skipped };
}

/** Remove the doubled plural forms (the tool reads the files again), then say what changed in the card. */
async function doPlurals(ctx: TabContext): Promise<void> {
  // Preview, write, then the known-problems tidy: one action, so Stop on any step starts no later one (steps.ts).
  ctx = stepped(ctx);
  const at = ctx.check<RepairsData>("repairs")?.at || null;
  // Hardening: every language was marked as written, then (round 3) the languages of the card's preview,
  // which can be older than the files. A fresh read-only preview names the files the fix changes now, each
  // with its language; only those are marked. An unreadable preview marks every language, never none.
  // Its log is kept: when it finds nothing to change, that log is the run's only record.
  const preview = await ctx.run({ label: ctx.t("Checking which files change"), script: "translate",
    args: pluralPreviewArgs(projectArg(ctx)), log: "always" });
  // Stop during the preview: the write cannot start any more (stepped), and nothing was written.
  if (stoppedIn(ctx)) {
    setNotice(ctx, "neutral", ctx.t("Repair stopped. Nothing was changed."), false, preview.log);
    return;
  }
  const files = preview.ok ? pluralPreviewFiles(preview.json) : null;
  const writesLocales = files === null ? "all" : localesOf(files);
  // The files changed since the card was drawn and nothing is left to fix: said, and no write runs.
  if (files !== null && !files.length) {
    setNotice(ctx, "neutral", ctx.t("Nothing was changed. No plural text needed a change."), false, preview.log);
    ctx.requestCheck("repairs", "plural forms fixed");
    return;
  }
  const outcome = await ctx.run({ label: ctx.t("Fixing plural texts"), script: "translate", args: pluralApplyArgs(projectArg(ctx)),
    writesProject: true, writesLocales, log: "always", resultInTab: true });
  const result = pluralApplyResult(outcome.json);
  // Written files leave the app's own copies behind until the project's update step runs. With no answer (stopped or
  // failed part-way) a run that started may have written. Fix: those endings were never recorded.
  if (result ? result.texts > 0 : mayHaveWritten(outcome)) {
    recordRepairWrite(ctx, outcome.endedAt);
  }
  // Stopped during the write: said here with its log (the run bar shows only progress, resultInTab).
  if (stoppedIn(ctx)) {
    setNotice(ctx, "neutral", ctx.t("Repair stopped before it finished. The list shows what is still broken."), false, outcome.log);
    ctx.requestCheck("repairs", "plural fix stopped");
    return;
  }
  // No document, or the project may not be written: the tool's own reason is the line.
  if (!result || result.refused) {
    setNotice(ctx, "bad", result?.refused || refusal(ctx, outcome), false, outcome.log);
    return;
  }
  // Plan 9.8 (undo, not confirm): the files written are one whole-file run, so the line offers Undo. No run (an
  // older tool, or nothing written) offers none.
  const undo: Undo | null = result.backupRun ? { kind: "files", run: result.backupRun, what: "plurals", locales: writesLocales } : null;
  // A file that was not written keeps its texts; the line names it and what to press.
  if (result.failed.length) {
    setResult(ctx, "warn", ctx.t("Plural texts fixed: {count}. Not written: {file} ({reason}). Close or save that file, then press the fix button again.",
      { count: result.texts, file: result.failed.map((f) => f.resource).join(", "), reason: result.failed[0].reason }), result.texts ? undo : null,
    "", outcome.log);
  } else {
    memoryOf(ctx).pluralsDoneAt = at;
    setResult(ctx, "ok", result.backup
      ? ctx.t("Plural texts fixed: {count}. Files changed: {files}. Backup: {name}",
        { count: result.texts, files: result.files, name: fileName(result.backup) })
      : ctx.t("Nothing was changed. No plural text needed a change."), result.backup ? undo : null, "", outcome.log);
  }
  if (result.texts) {
    await shrinkKnown(ctx);
  }
}

/** The view model; see ProblemsState. */
/**
 * W9: the context Overview's controller runs the Repairs needed card with. Its memory is a part of this tab's memory
 * of its own, because both keep a `busy` (an array here, a target there) and result lines under other names.
 */
function cardCtx(ctx: TabContext): TabContext {
  return partCtx(ctx, "repairCard");
}

/**
 * True for the question or Undo of the History filter. The Issues record asks "fix", "fixAll" (its own, with a digest),
 * "manifest", "approve" and "qaClose"; its Undo lines name a card that is not the Repairs needed card ("card:...").
 */
function isHistoryOwned(data: unknown): boolean {
  if (isUndoData(data as UndoData)) {
    return !(data as UndoData).card.startsWith("card:");
  }
  const kind = (data as { kind?: unknown } | null)?.kind;
  return kind === "fix" || kind === "fixAll" || kind === "manifest" || kind === "approve" || kind === "qaClose";
}

/** True for the question or Undo of the Repairs needed card: its target (or the Undo's card) is "card:...". */
function cardOwned(data: unknown): boolean {
  if (isUndoData(data as UndoData)) {
    return (data as UndoData).card.startsWith("card:");
  }
  const target = (data as { target?: unknown } | null)?.target;
  return typeof target === "string" && target.startsWith("card:");
}

/**
 * W9: the Repairs needed card (fix the safe ones by rule, then retranslate the rest), moved here from Overview. Its
 * Allow Changes (drawn in the card while changes are not allowed, UI guide 7.11) uses the notice's one-click data, so
 * both buttons carry the same token and neither makes the other stale.
 */
function repairsView(ctx: TabContext): ProblemsState["repairs"] {
  const inner = cardCtx(ctx);
  const m = inner.memory as { confirmFor?: string | null; busy?: string };
  const app = appUpdateView(ctx);
  let cards = repairCards(inner);
  // The last repair may have fixed every broken text: its result and the app-files lines still need their card.
  const result = shownResult(inner, REPAIR_CARD);
  if (!cards.length && (result || app.update || app.result)) {
    // Fix: with the check not read yet, or failed, the card read "Last repair" as if nothing were broken. It is
    // "Last repair" only when a finished check lists no broken text; else it carries the same lines as unchecked.
    cards = [{ id: "repairs", languages: [], total: 0, more: false, model: false, off: null, busy: false, result,
      blocked: false, ...(nothingBroken(ctx) ? {} : { unchecked: true }) }];
  }
  const split = repairSplit(ctx);
  cards = cards.map((c) => ({ ...c, split }));
  // No card, no token: the approval key is shared, so a token is issued only where a card can draw its button.
  const sw = cards.length ? approvalSwitch(ctx, (allow, name): Pending => ({ kind: "approveProject", name, allow })) : null;
  return { cards, confirmFor: m.confirmFor ?? null, // No tab-wide lock: a click while another action waits joins the Activity queue.
    busy: false, approval: approvalState(ctx), approvalSwitch: sw, app };
}

/** True only when the newest project check finished and lists no broken text. */
function nothingBroken(ctx: TabContext): boolean {
  const pre = ctx.check<PrereqData>("prereq");
  // With a prerequisite missing, an older check result says nothing about the files now.
  if (pre?.ok && pre.data && pre.data.state !== "ok") {
    return false;
  }
  const result = ctx.check<ProjectCheck>("project");
  const data = result?.ok ? result.data : null;
  return !!data && data.state !== "failed" && !(data.languages || []).some((l) => l.broken > 0);
}

/**
 * The broken texts per language by what can fix them, from the newest repair preview; null while that is not known:
 * not read yet, failed, or started before the last repair wrote (its counts may describe the old files).
 */
function repairSplit(ctx: TabContext): ReturnType<typeof splitCounts> | null {
  const result = ctx.check<RepairsData>("repairs");
  const data = result?.ok ? result.data : result?.lastGood?.data || null;
  const wrote = repairWroteAt(ctx);
  const stamp = result?.ok ? result : result?.lastGood;
  // Fix: the finish time was compared, so a preview that started before the write and ended after it passed as new
  // while it had read the old files. The start decides; a result cached without one falls back to its end.
  const began = stamp?.startedAt ?? stamp?.at;
  // `repair_error`: the preview did not answer, so its empty lists are not a count of zero.
  if (!data || data.repair_error || !Array.isArray(data.repairs) || (wrote && began && Date.parse(began) < Date.parse(wrote))) {
    return null;
  }
  return splitCounts(data);
}

/**
 * How much of the project's list is loaded, for Fix This Language: a cut list undercounts, and a language whose rows were
 * all cut still gets its offer from the check's own exact per-language totals (broken plus warnings, never cut).
 */
function guidedScope(ctx: TabContext, state: ProblemsState): GuidedScope {
  const data = projectData(ctx.check<ProjectCheck>("project"));
  return { truncated: state.truncated, rowsLocale: state.rowsLocale ?? "", rowsCut: state.rowsCut ?? null,
    counts: (data?.languages || []).map((l) => ({ locale: l.locale, name: l.name, problems: (l.broken || 0) + (l.warnings || 0) })) };
}

export function problemsState(ctx: TabContext): ProblemsState {
  const state = problemsBaseState(ctx);
  // Fix This Language: the language list and the flows, read from the rows the state holds (before the screen trims them).
  const guided = guidedView(ctx, state.rows, state.languages, guidedScope(ctx, state));
  const running = flowRunning(ctx, guided.busyLocales);
  return { ...state, guided, flowRunning: running ? flowSentence(ctx) : null,
    everything: fixEverythingView(ctx, state.rows, state.truncated, running,
      { missing: state.totals.missing, checkedAt: state.checkedAt ?? null }) };
}

/** True while Fix All or a Fix This Language runs its steps: a second run beside it would be refused by the run service. */
function flowRunning(ctx: TabContext, busyLocales: readonly string[] = guidedView(ctx, [], [], { truncated: false, rowsLocale: "",
  rowsCut: null, counts: [] }).busyLocales): boolean {
  return fixingEverything(ctx) || busyLocales.length > 0;
}

/** What a button that would collide with a running flow says instead of starting. */
function flowSentence(ctx: TabContext): string {
  return ctx.t("A fix is running on this screen. This button works when it finishes.");
}

/** Ops that start no run beside a flow: they only read what is on screen, close a line, or stop the flow. */
const OPS_DURING_A_FLOW: readonly string[] = ["fixEverythingStop", "fixEverythingCopy", "copyBrief", "openIssue", "dismiss",
  "dismissBrief", "dismissFailed", "dismissExport", "dismissUpdate", "guidedDismiss", "showRemoved", "reject"];

/** What Fix All borrows from this tab: its rows, its write gates and its Fix by rule write. */
export function fixAllDeps(ctx: TabContext, only: string | null = null): FixAllDeps {
  return {
    rows: () => problemsState(ctx).rows,
    loadEverything: async (run) => {
      // A read the screen already started is waited for: starting a second one would be refused.
      await memoryOf(run).reading;
      // On the flow's context, so the read's Stop ends the flow.
      await loadAll(run, true);
      await memoryOf(run).reading;
      return !problemsState(run).truncated;
    },
    // The gates are asked on the tab's own context, so their line and button stand in this card.
    blocked: (run) => outdatedRefused(run) || writeBlocked(run),
    fixProblems: async (run) => {
      // Nothing for the button to do: it is not run, so no "nothing changed" line appears.
      if (!fixAllOf(run, problemsState(run))?.count) {
        return { changed: 0, rows: new Set<string>() };
      }
      const rows = new Set<string>();
      memoryOf(run).wrote = rows;
      const seq = memoryOf(run).undoSeq;
      try {
        // Its own total: project file fixes and bad-translation removals hide no row, so rows alone undercounted.
        return { changed: await doFixProblems(run, only), rows };
      } finally {
        // The result line this step made (the one Undo over its parts), also when it was stopped part-way.
        const mine = memoryOf(run).undos.filter((e) => Number(e.id.slice(e.id.lastIndexOf("-") + 1)) > seq);
        (memoryOf(run).fixAllUndos ??= []).push(...mine.map((e) => e.id));
        delete memoryOf(run).wrote;
      }
    },
    missing: () => problemsState(ctx).totals.missing,
  };
}

/** A list read the screen asks for: kept as `reading` while it runs, and put off while a flow runs. */
async function readList(ctx: TabContext, read: () => Promise<void>): Promise<void> {
  const mem = memoryOf(ctx);
  const running = read();
  // A failure is drawn by the read itself; `reading` only says when it is over.
  mem.reading = running.catch(() => undefined);
  await running;
}

/** The list reads put off while a flow ran, made now that it has ended. */
async function runDeferredReads(ctx: TabContext): Promise<void> {
  const mem = memoryOf(ctx);
  const deferred = mem.deferred;
  if (!deferred || flowRunning(ctx)) {
    return;
  }
  mem.deferred = undefined;
  if (deferred.all) {
    await readList(ctx, () => loadAll(ctx));
  }
  if (deferred.language !== undefined) {
    await readList(ctx, () => loadLanguage(ctx, deferred.language));
  }
}

function problemsBaseState(ctx: TabContext): ProblemsState {
  const mem = memoryOf(ctx);
  const pre = ctx.check<PrereqData>("prereq");
  const prereq = pre?.ok ? pre.data : null;
  const result = ctx.check<ProjectCheck>("project");
  const data = projectData(result);
  const repairsResult = ctx.check<RepairsData>("repairs");
  const repairs = repairsResult?.ok ? repairsResult.data : repairsResult?.lastGood?.data || null;
  const base: ProblemsState = {
    status: "not_checked", checkedAt: null, stale: false,
    totals: { broken: 0, warnings: 0, missing: 0, unused: null, languages: 0 }, unusedPending: false, truncated: false,
    languages: [], groups: [], rows: [], known: 0, canHideKnown: false, busy: mem.busy.slice(), errors: { ...mem.errors },
    notice: noticeView(ctx, mem.notice), undos: undoViews(mem, ctx), bad: buildBad(repairs?.bad || null),
    focus: mem.focus ? { ...mem.focus, seq: mem.focusSeq } : null,
    dev: ctx.dev, translation: ctx.translation,
    // Watched, not run: the catalog texts appear once any screen has read the settings (plain words until then).
    settings: actionSettings(settingsData(ctx)),
    notes: { ...mem.notes },
    plurals: pluralsView(ctx, mem),
    // The same sentence as the screen header (outdated.ts); the screen hides the header line on this tab.
    outdated: outdatedView(ctx),
    exported: mem.exported,
    // Without listed rows (before the first check) no left-out row can name its Edit; filled below once rows exist.
    importRefused: refusedView(mem, []),
    // W9: Overview's Repairs needed card (empty while nothing can be repaired, and while the check is unavailable).
    repairs: repairsView(ctx),
    // The History filter: the tool's record of these problems (Open, Back Again, Fixed, Ignored), shown on this screen.
    history: issuesState(historyCtx(ctx)),
    historyFocus: mem.historyFocus ?? null,
    // The Failed translations card: the newest report for an AI, made after every check, and its past reports.
    failed: failedView(ctx),
    // The Brief for AI Tool card: one card per brief of the hub's plan, with its made brief and checked result.
    handover: handoverView(ctx),
  };
  const unavailable = unavailableFor(ctx, prereq, result?.ok ? data : null);
  if (unavailable) {
    return { ...base, status: "unavailable", unavailable };
  }
  // No result yet (or a failure with nothing good before it): skeleton rows, or the failure alone.
  if (!result) {
    return base;
  }
  // A newer check replaced the one the written rows came from: they are gone for real now (or back).
  if (mem.goneAt && result.at !== mem.goneAt) {
    mem.gone = [];
    mem.goneAt = null;
  }
  const failedLine = !result.ok ? result.error?.line || ctx.t("The check did not finish.")
    : data?.state === "failed" ? (data as ProjectCheck & { error?: { line?: string } }).error?.line || ctx.t("The check did not finish.") : null;
  const fresh = data && data.state !== "failed" ? fill(ctx, mem, base, data, repairs) : base;
  // The import's left-out rows name the listed row of the same text, so each offers Edit (R-P10, item 10).
  const filled = { ...fresh, importRefused: refusedView(mem, fresh.rows) };
  // Fix (second harden pass, item 3): a refused Accept as Is whose row the re-read dropped keeps its line here.
  if (!filled.notice) {
    filled.notice = heldRefusalNotice(ctx, mem);
  }
  if (failedLine) {
    const log = result.error?.log || null;
    const stale = filled.rows.length > 0 || filled.groups.length > 0;
    return {
      ...filled, status: "failed", stale,
      checkedAt: result.lastGood?.at || null,
      // Fix: the fix line was "Save the translation file again, or use Try Again." for every failure, which is wrong
      // for a check that timed out or crashed (nothing to save). It now says what the person sees below the card and
      // what to do; the failure card holds Try Again (item 9), so the line names that button.
      // Rows below are the last good check's (the same ones the VS Code Problems panel lists), said here and by the label.
      error: { line: failedLine,
        fix: stale
          ? ctx.t("[The list below](here:next) is from an earlier check, so it may be out of date. Press Try Again to check again.")
          : ctx.t("Nothing was listed because this check did not finish. Press Try Again to check again."),
        log, logRef: log ? ctx.ref(log) : null, cause: causeCard(ctx, result.error?.cause) },
    };
  }
  // A language file that cannot be read is something to act on even when no text has a problem.
  const open = filled.rows.length > 0 || (filled.brokenFiles?.length ?? 0) > 0;
  // The checker was updated since the check before: the card draws one neutral info note (no button; the automatic
  // check already judged every text again). Read from the result itself (the hub stamps both versions), so the note
  // clears when a later result carries equal ones.
  const updated = checkerWasUpdated(data);
  // Remember the result the note was first drawn on; any newer result hides it even if the record that clears it could
  // not be written (a failed save would otherwise bring the note back after every check, a loop with no way out).
  if (updated && !mem.checkerNoteAt) { mem.checkerNoteAt = result.at; }
  return { ...filled, status: open ? "attention" : "success", checkedAt: result.at, fixAll: fixAllOf(ctx, filled),
    checkerUpdated: updated && mem.checkerNoteAt === result.at };
}

/**
 * The line of a refused Accept as Is whose row is no longer listed, or null. While the row is listed its own card
 * shows the line (mem.errors), so it is never said twice. Once the held list read after the refusal no longer holds
 * the text, the row leaves and the line would vanish with it; it stays instead, in the card it was clicked in (the
 * screen hands a line whose card is gone to the action bar's card). Neutral: the held answer is gone, so no button on
 * this screen clears the line; it says what happened and where the text went.
 */
function heldRefusalNotice(ctx: TabContext, mem: Memory): ProblemsState["notice"] {
  const carried = mem.heldRefused;
  // Nothing refused: nothing to carry.
  if (!carried) {
    return null;
  }
  // Fix (third review round, item 1): the line said "no longer held" whenever the row was missing, also while the
  // project check had failed or had no rows yet. Only a usable held list read after the refusal decides: a failed
  // read (its last good list stands in), or the list the click was made against, says nothing new.
  const result = ctx.check<TranslateFacts>("flutter");
  if (!result?.ok || !result.data || result.at === carried.at) {
    return null;
  }
  // That newer list still holds the text: its row (and the row's own red line) is on screen, so nothing is carried.
  if ((result.data.held || []).some((h) => h.resource === carried.resource && h.key === carried.key && h.locale === carried.locale)) {
    return null;
  }
  // Fix (third review round, item 2): the reason names Write by Hand or Edit on a card this line then said was gone;
  // "since then" orders the two, and the text staying as it is says the steps above no longer have a card to act on.
  return { tone: "neutral", text: ctx.t("{reason} Since then the answer is no longer held back, so its card left this list and the text in the file stays as it is.", { reason: carried.text }),
    ...(carried.anchor ? { anchor: carried.anchor } : {}) };
}

/**
 * The held texts of the newest run plan (the "flutter" check: run-dry.v1 `held`), or [] before it was read or
 * when it failed. The last good plan stands in for a failed one, as the project check's last good list does.
 */
function heldOf(ctx: TabContext): NonNullable<TranslateFacts["held"]> {
  const result = ctx.check<TranslateFacts>("flutter");
  const data = result?.ok ? result.data : result?.lastGood?.data || null;
  return data?.held || [];
}

/** Fill the counts, groups and rows of a usable check (the written rows already left out). */
function fill(ctx: TabContext, mem: Memory, base: ProblemsState, data: ProjectCheck, repairs: RepairsData | null): ProblemsState {
  const gone = new Set(mem.gone);
  // Each row names its open issue in the tool's record (watched, not run: it follows the project check).
  const issueResult = ctx.check<IssuesDoc>("issues");
  const issues = issueResult?.ok ? issueResult.data : issueResult?.lastGood?.data || null;
  // The uncut list of this check (item 31): the check's rows keep their full data (places of use), and every row
  // the check left out is added from it, so every text is reachable and nothing is said to be cut.
  const at = ctx.check("project")?.at;
  const snap = data.problems_truncated && mem.snapshot && mem.snapshot.at === at ? mem.snapshot : null;
  const uncut = snap?.problems ? snap.problems : null;
  // One language's own list replaces the shared rows of that language, only while it matches the check and no
  // uncut list is there (that one already holds every language).
  const own = !uncut && mem.language && mem.language.at === at ? mem.language : null;
  const seen = new Set(data.problems.map((p) => p.id));
  // The rows only the uncut list has: they carry no places of use (the export names none).
  const exportOnly = uncut ? uncut.filter((p) => !seen.has(p.id)) : [];
  const listed: ProjectCheck = uncut ? { ...data, problems: [...data.problems, ...exportOnly] }
    : own?.data ? { ...data, problems: [...data.problems.filter((p) => p.locale !== own.locale), ...own.data.problems] } : data;
  const held = buildHeldRows(heldOf(ctx), (file, line) => refFor(ctx, mem, file, line), ctx.translation);
  // A held text is also a missing (or broken) text of the project check. One text is one row: the held row says why
  // and carries both fixes, so the check's row of the same file, ID and language steps aside, like a written one.
  const heldTexts = new Set(held.map((r) => textOf(r)));
  // Turned-down suggestions leave their rows as texts to write by hand (R-P14); model runs decide Translate Again (D8).
  // Rows known only from the export say where to look for their places of use (they have no Open in Code).
  const checkRows = withPlacesUnknown(withoutRejected(buildRows(listed, repairs, (file, line) => refFor(ctx, mem, file, line), ctx.dev,
    ctx.translation), new Set(mem.rejected)), new Set(exportOnly.map((p) => p.id))).map((r) => ({ ...r, issue: issueOfRow(r, issues) }));
  checkRows.filter((r) => heldTexts.has(textOf(r))).forEach((r) => gone.add(r.id));
  // Held rows standing in for a broken text of the check: the guided path counts them as broken (brokenSteps).
  const brokenTexts = new Set(checkRows.filter((r) => r.severity === "broken").map(textOf));
  const heldBroken = new Set(held.filter((r) => brokenTexts.has(textOf(r))).map((r) => r.id));
  const all = [...checkRows, ...held];
  const rows = all.filter((r) => !gone.has(r.id));
  // Rows written (or listed as held) from each group, so a group's count drops at once and the numbers move with the rows.
  const left = new Map<string, number>();
  all.filter((r) => gone.has(r.id)).forEach((r) => left.set(r.group, (left.get(r.group) || 0) + 1));
  const groups = buildGroups(data, held.length).map((g) => ({ ...g, count: Math.max(0, g.count - (left.get(g.id) || 0)) }))
    // A group emptied by writes goes; a group the check counts but cut short of rows stays.
    .filter((g) => g.count > 0)
    // The spread over every row held here: the screen is sent only part of a big group (screenRows).
    .map((g) => {
      const mine = rows.filter((r) => r.group === g.id && !r.known);
      const locales = new Set(mine.map((r) => r.locale));
      // The group's Fix button acts on every text of the group (rowsOf by group), so it counts them all here.
      const ruleFix = countTexts(splitFixes(mine).byRule);
      return { ...g, ...(locales.size ? { languages: locales.size } : {}), ...(ruleFix ? { ruleFix } : {}) };
    });
  const known = rows.filter((r) => r.known).length;
  return {
    ...base,
    totals: { broken: data.totals.broken, warnings: data.totals.warnings, missing: data.totals.missing, unused: data.totals.unused,
      languages: data.totals.languages },
    unusedPending: !!data.totals.unused_pending, truncated: !!data.problems_truncated && !uncut, rowsLocale: own?.locale || "",
    snapshot: !data.problems_truncated || uncut ? null : snap?.failed ? "failed" : "loading",
    snapshotFailed: snap?.failed ? { logRef: snap.failed.log ? refFor(ctx, mem, snap.failed.log) : null, reason: snap.failed.reason ?? null } : null,
    rowsCut: own?.data ? !!own.data.problems_truncated : null,
    // Fix (review): a failed read of one language's list only said so in a notice, and the screen kept
    // waiting for rows that never came (a cause clicked on Overview stayed pending). The failure is now part
    // of the state: the screen stops waiting and shows the error inline with Try Again (and the log).
    rowsFailed: own?.failed ? { locale: own.locale, name: data.languages.find((l) => l.locale === own.locale)?.name || own.locale,
      logRef: own.failed.log ? refFor(ctx, mem, own.failed.log) : null, reason: own.failed.reason ?? null } : null,
    // Each language carries its exact missing count from the check (never cut short like the rows), less
    // the missing rows already written, so the Missing view can say "French: 4,660 not translated" even
    // when only the first 500 rows were listed.
    languages: (data.languages || []).map((l) => ({ locale: l.locale, name: l.name,
      missing: Math.max(0, (l.missing || 0) - all.filter((r) => gone.has(r.id) && r.severity === "missing" && r.locale === l.locale).length) })),
    groups, rows, known,
    removals: removalsView(data.removals, data.languages || []),
    // Language files that are not valid JSON: each is its own card with its fix in it (never counted as clean or missing).
    brokenFiles: brokenFilesView(data.broken_files, new Map((data.languages || []).map((l) => [l.locale, l.name])),
      (file, line) => refFor(ctx, mem, file, line), ctx.oneClick?.bind(ctx)),
    path: pathOf(mem, data, checkRows, rows, heldBroken),
    // Hide Known Problems writes the first known list; once one exists the tool refuses a second.
    canHideKnown: known === 0 && rows.some((r) => r.severity === "broken" || r.kind === LABEL_KIND),
    removeUnusedClick: removeUnusedToken(ctx, rows),
  };
}

/** The one-click key of every Remove Unused Text button (OneClickStore). */
const REMOVE_UNUSED_KEY = "removeUnused";

/** The op prefix of the History filter's buttons: the screen sends them to the embedded Issues record. */
const HISTORY_PREFIX = "history:";

/** The one-click key of the Fix N Problems button (OneClickStore). */
const FIX_ALL_KEY = "fixProblems";

/**
 * The context the embedded Issues record (the History filter) runs with. Its memory is a part of this tab's memory of
 * its own: both keep `busy`, `pending` and result lines under the same names, which must not mix (as cardCtx does).
 */
function historyCtx(ctx: TabContext): TabContext {
  const inner = partCtx(ctx, "history");
  // One-click tokens are kept per key, newest data winning. The record asks for its own "approval" and Undo keys, which
  // would replace this tab's Allow Changes data under the same key, so its keys carry a prefix of their own.
  if (ctx.oneClick) {
    const issue = (key: string, data: unknown): string => ctx.oneClick!(HISTORY_PREFIX + key, data);
    Object.defineProperty(inner, "oneClick", { value: issue, enumerable: true });
  }
  if (ctx.oneClickStatus) {
    const status = (key: string): { busy: boolean; stale: boolean } => ctx.oneClickStatus!(HISTORY_PREFIX + key);
    Object.defineProperty(inner, "oneClickStatus", { value: status, enumerable: true });
  }
  return inner;
}

/**
 * The rows whose repeated or runaway text goes back to English by Fix N Problems: garbage rows that offer the revert
 * (`repeatRevertable` put the action on them) and that have no rule fix of their own.
 */
function repeatRevertRows<T extends Pick<RowView, "kind" | "actions" | "repair">>(rows: readonly T[]): T[] {
  return rows.filter((r) => r.kind === "garbage" && !r.repair && r.actions.includes("revertEnglish"));
}

/**
 * What Fix N Problems will do now, counted from the list the person sees (known problems left out, as every bulk button
 * does). Only rule-based work counts: a text whose suggestion needs a person's reading or a held text is never in it.
 * A looped value is in it only when the tool can say the repeat once (a rule fix) or take the text back to English
 * (no model run; the text is then missing, so the next translation run replaces it). Null while nothing at all can be fixed by a rule, so the screen draws no button (the rows say what to do).
 */
function fixAllOf(ctx: TabContext, state: ProblemsState): FixAllView | null {
  const shown = listedProblems(state.rows);
  const rules = splitFixes(shown).byRule.length;
  const unused = shown.filter((r) => r.actions.includes("removeUnused")).length;
  const bad = state.bad?.found || 0;
  const files = toolFixable(issuesState(historyCtx(ctx)).issues).length;
  // Repeated or runaway texts no rule can collapse: taken back to English by this click (no model), marked for the next run.
  const reverts = repeatRevertRows(shown).length;
  // A text this click reverts is no longer one a person must send to the model by hand, so it is not counted twice.
  const retranslate = shown.filter((r) => needsRetranslation(r) && !repeatRevertRows([r]).length).length;
  const count = rules + unused + bad + files + reverts;
  if (!count && !retranslate) {
    return null;
  }
  // The click is the tool's own "yes" for the removals (O1), as for Remove Unused Text: a token where the host has one.
  const token = count && ctx.oneClick ? ctx.oneClick(FIX_ALL_KEY, { kind: "fixProblems" } satisfies Pending) : null;
  return { count, rules, unused, bad, files, reverts, token, retranslate };
}

/**
 * The one-click token every Remove Unused Text button sends (plan 9.8, undo not confirm), or null when none can act.
 *
 * Why a token and not the plain op: `keyscan remove` takes the click as its typed "yes" (owner ruling O1), and the
 * extension passes that signal (and drops the marker another extension leaks) only for a run a person's click
 * started (ctx.clicked). A plain op is not a click, so it could only ask first. The token carries the ids of every
 * removable row now listed; the button names its rows just before the click (`removeUnusedAt`), and only rows in
 * both are removed. The tool keeps its own protections: a project that may not be written gets a change set only,
 * an agent session never counts as a click, and the removal runs no model.
 */
function removeUnusedToken(ctx: TabContext, rows: readonly RowView[]): string | null {
  const ids = rows.filter((r) => r.actions.includes("removeUnused")).map((r) => r.id);
  // A host without one-click tokens (tests, older hosts), or nothing removable: the buttons send the op, which asks.
  if (!ids.length || !ctx.oneClick) {
    return null;
  }
  return ctx.oneClick(REMOVE_UNUSED_KEY, { kind: "removeUnusedClick", ids } satisfies Pending);
}

/** The out-of-date window's sentence for the block, or null while this window runs the installed version. */
function outdatedView(ctx: TabContext): ProblemsState["outdated"] {
  const old = ctx.outdated?.() ?? null;
  return old ? { text: outdatedSentence(ctx.t, old) } : null;
}

/**
 * The guided path (plan 4.7b): broken texts while any is left, else the warnings. `listed` are every row the check
 * listed (written ones included), so `unlisted` is only what the check counted but did not list. The remembered total
 * keeps progress across writes; it resets once a level has nothing left. `heldBroken`: held rows that stand in for a
 * broken text (their check row is hidden but still in `listed`, so the text is not counted twice).
 */
function pathOf(mem: Memory, data: ProjectCheck, listed: RowView[], rows: RowView[], heldBroken: ReadonlySet<string>): PathView | null {
  const brokenListed = countTexts(listed.filter((r) => r.severity === "broken"));
  const broken = pathView("broken", brokenSteps(rows, heldBroken), Math.max(0, data.totals.broken - brokenListed), mem.pathTotals.broken);
  mem.pathTotals.broken = broken ? broken.total : 0;
  if (broken) {
    return broken;
  }
  const warnListed = countTexts(listed.filter(onWarningPath));
  const warning = pathView("warning", warningSteps(rows), Math.max(0, data.totals.warnings - warnListed), mem.pathTotals.warning);
  mem.pathTotals.warning = warning ? warning.total : 0;
  return warning;
}

/** One text's identity across row kinds: language file, text ID and language (ASCII unit separators, never in a path). */
function textOf(row: Pick<RowView, "resource" | "key" | "locale">): string {
  return `${row.resource}${row.key}${row.locale}`;
}

/** The tab's count: broken texts, plus warnings when the gear option says so. */
function problemCount(ctx: TabContext): number | null {
  const data = projectData(ctx.check<ProjectCheck>("project"));
  if (!data || data.state === "failed" || data.state === "no_files") {
    return null;
  }
  return data.totals.broken + (ctx.option("audit.warningsAsProblems") ? data.totals.warnings : 0);
}

// ---- actions -------------------------------------------------------------------

/** Plain-object args from the screen: a record, or an empty one for anything else. */
function record(args: unknown): Record<string, unknown> {
  return args && typeof args === "object" && !Array.isArray(args) ? args as Record<string, unknown> : {};
}

/** The rows named by args.ids that are on screen now (ids the screen made up are ignored). */
function rowsOf(ctx: TabContext, args: unknown): RowView[] {
  const a = record(args);
  const wanted = new Set(Array.isArray(a.ids) ? a.ids.filter((x): x is string => typeof x === "string") : []);
  // A group's button names the group: the screen holds only part of a big group's rows (screenRows), the extension all.
  const group = typeof a.group === "string" ? a.group : null;
  return problemsState(ctx).rows.filter((r) => wanted.has(r.id) || (group !== null && r.group === group && !r.known));
}

/** The one row named by args.id, or null. */
function rowOf(ctx: TabContext, args: unknown): RowView | null {
  const id = record(args).id;
  return typeof id === "string" ? problemsState(ctx).rows.find((r) => r.id === id) || null : null;
}

/** Language names for a confirmation ("German and French"; "3 languages" past two). */
function languageList(ctx: TabContext, rows: readonly { locale: string }[]): string {
  const names = new Map(problemsState(ctx).languages.map((l) => [l.locale, l.name]));
  const list = [...new Set(rows.map((r) => names.get(r.locale) || r.locale))];
  if (list.length === 1) {
    return list[0];
  }
  if (list.length === 2) {
    return ctx.t("{first} and {second}", { first: list[0], second: list[1] });
  }
  return ctx.t("{count} languages", { count: list.length });
}

/** Mark rows busy (spinner) and clear their old refusal, then redraw. */
function startRows(ctx: TabContext, mem: Memory, ids: string[]): void {
  mem.busy = [...new Set([...mem.busy, ...ids])];
  for (const id of ids) {
    delete mem.errors[id];
  }
  clearNotice(mem);
  ctx.refresh();
}

/** End rows: written ones leave the list, refused ones turn red with the reason. */
function endRows(ctx: TabContext, mem: Memory, written: string[], refused: Record<string, string>, all: string[]): void {
  mem.busy = mem.busy.filter((id) => !all.includes(id));
  if (written.length) {
    const at = ctx.check("project")?.at || null;
    // Rows hidden after an earlier write of the same check stay hidden with these.
    mem.gone = mem.goneAt === at ? [...new Set([...mem.gone, ...written])] : written.slice();
    mem.goneAt = at;
    // Also noted for Fix All, which reads them after its step 1.
    written.forEach((id) => mem.wrote?.add(id));
  }
  Object.assign(mem.errors, refused);
}

/** The one plain line of a refused run, for a row turning red. */
function refusal(ctx: TabContext, outcome: RunOutcome): string {
  return outcome.summary || ctx.t("The write was refused.");
}

/**
 * Each row's name in the summary after Stop: its text id and language ("home_title in German"), by row id. Built
 * once per action: the language names come from the tab's state, which is too dear to build per row.
 */
function rowItems(ctx: TabContext, rows: readonly RowView[]): Map<string, StepItem> {
  const languages = new Map(problemsState(ctx).languages.map((l) => [l.locale, l.name]));
  // Keyed by the row id: two rows with the same text id and language name (two files) stay two items.
  return new Map(rows.map((r) => [r.id, { id: r.id, name: ctx.t("{key} in {language}", { key: r.key, language: languages.get(r.locale) || r.locale }) }]));
}

/** The short-label warnings' name in the summary after Stop (one run dismisses them all). */
function labelsItem(ctx: TabContext): StepItem {
  return { id: "short-labels", name: ctx.t("Short label warnings") };
}

/** After writes: drop fixed problems from the known list too, when the project keeps one. */
async function shrinkKnown(ctx: TabContext): Promise<void> {
  if (problemsState(ctx).known > 0) {
    await ctx.run({ label: ctx.t("Updating the known problems"), script: "translate", args: shrinkKnownArgs(projectArg(ctx)),
      // Only the known-problems list changes, never a translation file.
      writesProject: true, writesLocales: [], log: "onFailure" });
  }
}

/** Ask the inline confirmation for a write; the screen shows the bar, the click arrives as confirm(). */
function ask(ctx: TabContext, text: string, action: string, data: Pending): void {
  // Owner ruling: every question here keeps a backup (with Undo) or changes nothing, so the button's click is the
  // go-ahead. Run Again's re-ask outside an op handler still draws as a card.
  ctx.askConfirm({ text, action, data, direct: true });
}

/**
 * Read the uncut list (plan 4.7b requirement 3): the check lists at most 500 rows per severity, so every problem is
 * read once per check through problems_export (read only) and merged into the rows. `retry` is Try Again after a
 * failed read; a failed read does not start again by itself.
 */
async function loadAll(ctx: TabContext, retry = false): Promise<void> {
  const mem = memoryOf(ctx);
  const result = ctx.check<ProjectCheck>("project");
  const data = projectData(result);
  const same = !!result && mem.snapshot?.at === result.at;
  // Only for a cut list of a usable check; a read made or under way is not repeated, except Try Again after a failure.
  if (!ctx.project || !result?.ok || !data?.problems_truncated || (same && !(retry && mem.snapshot?.failed))) {
    // A stale Try Again still gets a visible outcome: a redraw.
    if (retry) {
      ctx.refresh();
    }
    return;
  }
  const asked: NonNullable<Memory["snapshot"]> = { at: result.at, problems: null };
  mem.snapshot = asked;
  ctx.refresh();
  const out = problemsFiles.tempName();
  let problems: ProjectCheck["problems"] | null = null;
  let outcome: RunOutcome;
  try {
    outcome = await ctx.run({ label: ctx.t("Listing every text"), script: "translate", args: snapshotArgs(projectArg(ctx), out), log: "onFailure" });
    const text = outcome.ok ? problemsFiles.readText(out) : null;
    try {
      problems = text ? snapshotProblems(JSON.parse(text)) : null;
    } catch {
      // A file that is not JSON is a failed read like any other: the line says so with Try Again.
      problems = null;
    }
  } finally {
    problemsFiles.removeTemp(out);
  }
  // A newer check (or another read) replaced this one meanwhile: this answer is old.
  if (mem.snapshot !== asked) {
    return;
  }
  if (problems) {
    asked.problems = problems;
  } else {
    const refused = ["busy", "disabled", "no_tool"].includes(outcome.reason);
    asked.failed = { log: outcome.log, ...(refused && outcome.summary ? { reason: outcome.summary } : {}) };
  }
  ctx.refresh();
}

/** Reads of one language's list tried by itself after busy refusals, before only Try Again is left. */
const AUTO_READS = 3;

/**
 * Read one language's own problem list: the shared list holds at most 500 texts per severity across
 * all languages, so a language could show a count with none of its texts. Read only, run by the screen
 * as soon as that language is shown; once per check and language, so a failure does not repeat itself.
 * `retry` is the Try Again click on a failed read: it reads the same language again for the same check.
 * `auto` counts the reads tried by itself after busy refusals, each once the blocking run ended.
 */
async function loadLanguage(ctx: TabContext, locale: unknown, retry = false, auto = 0): Promise<void> {
  const mem = memoryOf(ctx);
  const result = ctx.check<ProjectCheck>("project");
  const data = projectData(result);
  // Only a language of the check can be asked for, so the screen cannot pass an arbitrary argument on.
  const known = data?.languages.find((l) => l.locale === locale);
  const same = !!known && mem.language?.locale === known.locale && mem.language.at === result?.at;
  // A read already made (or under way) for this check is not repeated, except Try Again after a failure.
  if (!ctx.project || !result?.ok || !data?.problems_truncated || !known || (same && !(retry && mem.language?.failed))) {
    // A stale Try Again (a newer check, another language) still gets a visible outcome: a redraw.
    if (retry) {
      ctx.refresh();
    }
    return;
  }
  const asked: NonNullable<Memory["language"]> = { locale: known.locale, at: result.at, data: null };
  mem.language = asked;
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Listing the {language} texts", { language: known.name }), script: "translate",
    args: languageHealthArgs(ctx.project.folder, known.locale), log: "onFailure" });
  const doc = outcome.json as ProjectCheck | null | undefined;
  // Another language was asked for meanwhile: this answer is old.
  if (mem.language !== asked) {
    return;
  }
  if (doc?.schema === "project-check.v1" && doc.state === "ok") {
    asked.data = doc;
  } else {
    // Shown inline where the rows would be, with Try Again beside it (state.rowsFailed), not as a notice.
    // Hardening: a read refused before it started (another run on this screen, runs off, no tool) read as
    // a plain failure with no log and no word on what to do. The refusal's own sentence says what to do,
    // so it goes in the same line; Try Again then works once the cause is gone.
    const refused = ["busy", "disabled", "no_tool"].includes(outcome.reason);
    asked.failed = { log: outcome.log, ...(refused && outcome.summary ? { reason: outcome.summary } : {}) };
    // Fix (review): the "another run is going" line stayed after that run ended. The read now tries again by
    // itself once nothing that refuses it runs (whenIdle: this screen idle, no approval change anywhere),
    // unless another language or a newer check was asked for meanwhile. A wait is answered only when idle,
    // so a new refusal means a new run started meanwhile; the cap keeps even that from repeating for ever,
    // and the line keeps Try Again.
    if (outcome.reason === "busy" && auto < AUTO_READS) {
      ctx.whenIdle?.(() => {
        if (mem.language === asked && asked.failed) {
          // The automatic second read has no click behind it: a throw is logged and drawn as the row's own failure line
          // (with Try Again), never lost.
          void safe("problems language read retry", () => loadLanguage(ctx, locale, true, auto + 1), {
            what: ctx.t("The language's texts could not be listed."), quiet: true, severity: "warning",
            onError: (e) => {
              if (mem.language === asked) {
                asked.failed = { log: null, reason: e.text };
              }
              ctx.refresh();
            } });
        }
      });
    }
  }
  ctx.refresh();
}

/** What Fix This Language borrows from this tab: its rows, its write gates and its Fix by rule write (no copy of any of them). */
function guidedDeps(ctx: TabContext): GuidedDeps {
  return {
    rows: () => problemsState(ctx).rows,
    name: (locale) => problemsState(ctx).languages.find((l) => l.locale === locale)?.name || locale,
    // The same two gates as Fix Texts by Rule: an out-of-date window and changes not allowed (each says why, with its button).
    blocked: () => outdatedRefused(ctx) || writeBlocked(ctx),
    fix: (rows) => doFix(ctx, rows),
    undoIds: () => memoryOf(ctx).undos.map((e) => e.id),
    // The language's own full list is read when the check cut its list (once per check and language); the answer is
    // whether that language's rows are all here now (the shared list uncut, or its own list read whole).
    ensureRows: async (locale) => {
      const before = problemsState(ctx);
      if (!before.truncated || rowsComplete(guidedScope(ctx, before), locale)) {
        return true;
      }
      await loadLanguage(ctx, locale);
      return rowsComplete(guidedScope(ctx, problemsState(ctx)), locale);
    },
  };
}

/**
 * Fix by rule: the chosen rows whose fix needs no checking, written at once (plan 4.7a R-P11, 6b). Fix used to ask
 * "Write N fixes?" first and also wrote suggestions flagged for review; a fix by rule changes the text by fixed
 * rules only, keeps a backup and offers Undo, so it runs on its click, and a flagged suggestion is never in it
 * (R-P14: those are written only from their own Accept).
 */
async function fixByRule(ctx: TabContext, rows: RowView[]): Promise<void> {
  // The clicked rows left the list (fixed or translated since): "no safe fix" would be untrue of them.
  if (!rows.length) {
    setNotice(ctx, "neutral", ctx.t("Already dealt with. The list is updated."));
    return;
  }
  const { byRule, review } = splitFixes(rows);
  if (!byRule.length) {
    // Only suggestions to check were chosen: the line names their fix, the Accept on each row.
    setNotice(ctx, "warn", review.length
      ? ctx.t("These suggestions need a check first. Read each one, then use Accept on its row.")
      : ctx.t("None of these texts has a safe fix. A person who reads the language can fix them by hand: open For Translators."),
    false, null, review.length ? undefined : openTabFix("translators", ctx.t("Open For Translators")));
    return;
  }
  await doFix(ctx, byRule);
}

/**
 * Accept: plural suggestions the person read on their rows (R-P14), written with a backup and Undo like a fix by
 * rule. Only rows whose suggestion is flagged for review are taken; others have their own Fix.
 */
async function acceptSuggestions(ctx: TabContext, rows: RowView[]): Promise<void> {
  const { byRule, review } = splitFixes(rows);
  if (!review.length) {
    // Nothing to accept (the row is gone, or its suggestion was turned down): a plain fact.
    setNotice(ctx, "neutral", ctx.t("That text is no longer on the list."));
    return;
  }
  // The guided path's Accept names every row of the text it shows (plan 4.7b step 2): a fix by rule of the same text
  // is written with the suggestion, so the text leaves the path whole. Rows of other texts are never taken along.
  const texts = new Set(review.map(textOf));
  await doFix(ctx, [...review, ...byRule.filter((r) => texts.has(textOf(r)))]);
}

/**
 * Reject: the suggestion is set aside and nothing is written (R-P14). The row stays and says why it has no fix, with
 * Edit beside it, so it joins the texts to write by hand. The row's own change is the visible outcome.
 */
function rejectSuggestion(ctx: TabContext, row: RowView | null): void {
  const mem = memoryOf(ctx);
  // Only a flagged suggestion can be turned down; anything else is a stale click.
  if (!row?.repair?.needsReview) {
    setNotice(ctx, "neutral", ctx.t("That text is no longer on the list."));
    return;
  }
  mem.rejected = [...new Set([...mem.rejected, row.repair.id])];
  ctx.refresh();
}

/**
 * The button of a warning that only a new check clears (a list that went stale, a read that never finished). The
 * sentence used to tell the person to refresh; a card carries the button itself (UI guide 7.11 and 7.20).
 */
function checkAgainFix(ctx: TabContext): ScreenFix {
  return { label: ctx.t("Check Again"), command: "saropaTranslate.refreshScreen" };
}

/** The button of a warning whose fix is on another tab: it opens that tab (a click, never automatic). */
function openTabFix(tab: TabId, label: string): ScreenFix {
  // The label arrives already translated: the string collector reads only literal t() calls.
  return { label, tab };
}

/** Set the notice line and redraw (the visible outcome of an op that ran nothing). Standing Undos are not touched. */
function setNotice(ctx: TabContext, tone: "ok" | "warn" | "bad" | "neutral", text: string, approve = false, log: string | null = null,
                   fix?: ScreenFix, fixOf?: Fix): void {
  const mem = memoryOf(ctx);
  // A newer line replaces a carried Accept as Is refusal (heldRefused), so two lines never compete for one place.
  mem.heldRefused = null;
  // The line stays in the card of the click that made it (a row, the action bar, a card), not the top.
  // `fix` (W6): the button that clears the line, drawn beside it (a tab or command, never a file, so it is kept as is).
  // `fixOf`: a cause's own button, kept unresolved so each draw issues it a fresh token or file link (noticeView).
  mem.notice = { tone, text: pinLog(text, log ? ctx.ref(log) : null), approve, ...(log ? { logRef: ctx.ref(log) } : {}), ...(ctx.anchor ? { anchor: ctx.anchor } : {}),
    ...(fix ? { fix } : {}), ...(fixOf ? { fixOf } : {}) };
  ctx.refresh();
}

/**
 * The result line of a reversible action, with its Undo. It is the action's one result line (no notice beside it,
 * which would say the same thing twice), and an older notice goes. Without anything to undo it is a plain notice.
 */
function setResult(ctx: TabContext, tone: "ok" | "warn" | "bad" | "neutral", text: string, undo: Undo | null, subject = "",
                   log: string | null = null): void {
  // No backup was kept (or nothing was written): the line has no button to offer.
  if (!undo) {
    setNotice(ctx, tone, text, false, log);
    return;
  }
  const mem = memoryOf(ctx);
  mem.undoSeq += 1;
  // `log`: for a run whose bar steps aside (resultInTab), the result line keeps Open Log.
  mem.undos.push({ id: `undo-${mem.undoSeq}`, undo, tone, text, title: text, subject, anchor: ctx.anchor || "actions",
    ...(log ? { logRef: ctx.ref(log) } : {}) });
  clearNotice(mem);
  ctx.refresh();
}

/**
 * The Undo lines as the screen draws them, newest first. Lines that would read the same (the same text written
 * twice) show once: the newest, and the older one comes back when that Undo went through, so no card repeats
 * itself and no Undo is lost.
 */
function undoViews(mem: Memory, ctx: TabContext): ProblemsState["undos"] {
  const seen = new Set<string>();
  return mem.undos.slice().reverse().filter((e) => {
    const alike = `${e.subject}\u001f${e.title}`;
    if (seen.has(alike)) {
      return false;
    }
    seen.add(alike);
    return true;
  }).map((e) => ({ id: e.id, tone: e.tone,
    // Said before the click: this Undo reaches further than the line's own fix.
    text: mem.fixAllUndos?.includes(e.id) && modelUndoStands(ctx) ? `${e.text} ${ctx.t("Undo also takes back what the model translated afterwards.")}` : e.text,
    subject: e.subject, anchor: e.anchor,
    ...(e.busy ? { busy: true as const } : {}), ...(e.logRef ? { logRef: e.logRef } : {}) }));
}

/** What an action was done to, for its Undo line: the first text and language, and how many more. */
function subjectOf(ctx: TabContext, texts: readonly { key: string; locale: string }[]): string {
  if (!texts.length) {
    return "";
  }
  const languages = new Map(problemsState(ctx).languages.map((l) => [l.locale, l.name]));
  const first = ctx.t("{key} in {language}", { key: texts[0].key, language: languages.get(texts[0].locale) || texts[0].locale });
  return texts.length === 1 ? first : ctx.t("{first} and {count} more", { first, count: texts.length - 1 });
}

/**
 * True (with the notice and its Allow Changes button) when the tool would refuse a write into this
 * project because the owner has not allowed changes to it yet. Fix: Edit, It's Fine, Remove and Hide
 * Known Problems wrote into any registered project; the tool now refuses an unapproved one
 * (hub.write.approval), so the tab says so before a confirmation instead of every row turning red with
 * the tool's command-line wording. The approval comes from the Review check, which runs after every
 * project check. When it is unknown, or the project is read-only (the tool answers each write itself;
 * It's Fine still works, its record goes to the tool's data folder), the write runs and the tool's
 * answer is shown.
 */
function writeBlocked(ctx: TabContext): boolean {
  const state = approvalState(ctx);
  // Only "needed" stops here: it is the one state Allow Changes can change.
  if (state !== "needed") {
    return false;
  }
  // "here": the notice carries its own Allow Changes button (approve = true), so the line points at it.
  setNotice(ctx, "warn", approvalRefusal(ctx, state, "here"), true);
  return true;
}

/**
 * True (with a notice) while this window is older than the installed version (item 28). The host refuses such a
 * repair write anyway; saying it here, with the way out, keeps a stale click from running a refused write.
 */
function outdatedRefused(ctx: TabContext): boolean {
  const old = ctx.outdated?.() ?? null;
  if (!old) {
    return false;
  }
  // The notice carries Reload Window itself (the window restart clears the out-of-date state), so no sentence sends the
  // person to a button elsewhere on the tab.
  setNotice(ctx, "warn", ctx.t("{sentence} Reload the window, then fix again.", { sentence: outdatedSentence(ctx.t, old) }), false, null,
    { label: ctx.t("Reload Window"), command: "workbench.action.reloadWindow" });
  return true;
}

/** Severities the export filter takes (problems-export.v1 `--severity`). */
const EXPORT_SEVERITIES = ["broken", "warning", "missing", "unused"];

/**
 * The problems_export arguments for the screen's choice (plan 4.7a R-P1, R-P2): the ticked rows (`select`, a temp file
 * of problem ids), or the shown view's filters, or every problem. Only known values are passed on, so the screen
 * cannot hand the tool an arbitrary option.
 */
export function exportArgs(project: string, choice: { select?: string | null; severity?: unknown; locale?: unknown; kind?: unknown;
  search?: unknown; includeKnown?: unknown }, locales: readonly string[], kinds: readonly string[]): string[] {
  const args = ["problems_export", project];
  if (choice.select) {
    args.push("--select", choice.select);
  } else {
    // Each filter only when it names a value the check knows.
    if (typeof choice.severity === "string" && EXPORT_SEVERITIES.includes(choice.severity)) {
      args.push("--severity", choice.severity);
    }
    if (typeof choice.kind === "string" && kinds.includes(choice.kind)) {
      args.push("--kind", choice.kind);
    }
    if (typeof choice.locale === "string" && locales.includes(choice.locale)) {
      args.push("--locale", choice.locale);
    }
    const search = oneLine(choice.search);
    if (search) {
      args.push("--search", search);
    }
    if (choice.includeKnown === true) {
      args.push("--include-known");
    }
  }
  return [...args, "--json"];
}

/**
 * Export for AI (R-P1 to R-P3): writes the problems file (read only for the project) and keeps its result line with
 * Open File and Import Corrections. `scope` is "selected" with ids, "shown" with filters, else "all".
 */
async function doExport(ctx: TabContext, args: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  const a = record(args);
  const ids = Array.isArray(a.ids) ? a.ids.filter((x): x is string => typeof x === "string") : [];
  const filters = record(a.filters);
  const scope = ids.length ? "selected" : Object.keys(filters).some((k) => filters[k] !== undefined && filters[k] !== null && filters[k] !== "" && filters[k] !== false)
    ? "shown" : "all";
  const data = projectData(ctx.check<ProjectCheck>("project"));
  const select = ids.length ? problemsFiles.writeTemp(JSON.stringify(ids)) : null;
  let outcome: RunOutcome;
  try {
    // Fix: `select` came first and the screen's filters were spread over it, so a "select" key among the filters could
    // replace the temp file with any path. The tab's own file now wins. The kinds come from the check's groups too:
    // its row list may be cut, and a kind with no listed row was dropped from the filter, exporting every kind.
    outcome = await ctx.run({ label: ctx.t("Exporting problems for an AI"), script: "translate", log: "onFailure",
      // The tab says the result itself: the run bar shows only progress, so a failure is not said twice.
      resultInTab: true,
      args: exportArgs(projectArg(ctx), scope === "all" ? {} : { ...filters, select },
        (data?.languages || []).map((l) => l.locale),
        [...new Set([...(data?.groups || []).map((g) => g.kind), ...(data?.problems || []).map((p) => p.kind)])]) });
  } finally {
    if (select) {
      problemsFiles.removeTemp(select);
    }
  }
  const json = record(outcome.json);
  if (json.schema !== "problems-export-result.v1" || typeof json.file !== "string") {
    // Stopped by the person: a plain fact with the way to start again.
    if (outcome.reason === "cancel") {
      setNotice(ctx, "neutral", ctx.t("Export stopped. Press the export button to export again."));
      return;
    }
    // The one line of the failure, in the card that asked, with its fix and the log when one was written.
    // A known cause names its own fix (failureText); only a bare reason gets "press the export button".
    setNotice(ctx, "bad", failureText(outcome, (reason) => ctx.t("{reason} Press the export button to try again.", { reason }), ctx.t("The export did not finish.")),
      false, outcome.log);
    return;
  }
  const count = typeof json.problems === "number" ? json.problems : 0;
  const words: Record<string, string> = { all: ctx.t("all problems"), shown: ctx.t("shown problems"), selected: ctx.t("selected problems") };
  // Item 18: one problem reads in the singular ("Exported 1 problem"), not "1 problems".
  // Owner rule: every report is handed over by its full path, so the line names the whole path and Copy Path copies it.
  const exportParams = { count, scope: words[scope], file: json.file };
  mem.exported = { text: count === 1 ? ctx.t("Exported 1 problem ({scope}) to {file}.", exportParams)
    : ctx.t("Exported {count} problems ({scope}) to {file}.", exportParams),
    ref: ctx.ref(json.file), path: json.file };
  clearNotice(mem);
  ctx.refresh();
}

/**
 * Import Corrections from Problems (R-P10): the shared handler (pick, read, preview) with who wrote the answers, then
 * the write on the same click, with a backup and Undo on its result line (plan 6b).
 */
async function importCorrections(ctx: TabContext, args: unknown, file?: { path: string; name: string }): Promise<void> {
  // The file check, then the write on the same click: Stop on the check keeps the write from starting (steps.ts).
  ctx = stepped(ctx);
  // An AI's answers are recorded as machine text; the picker on the result line defaults to AI.
  const origin: ImportOrigin = record(args).origin === "person" ? "person" : "ai";
  // Accept as Translated re-imports the rows this import left out, with the same origin (its plan gates differ).
  memoryOf(ctx).importOrigin = origin;
  const plan = await prepareImport(ctx, projectArg(ctx), (line) => {
    if (line) {
      setNotice(ctx, line.tone === "problem" ? "bad" : line.tone === "attention" ? "warn" : "neutral", line.text, false, line.log ?? null);
    } else {
      // The check starts: an older line goes, and the run bar alone says what is being checked (never both).
      clearNotice(memoryOf(ctx));
      ctx.refresh();
    }
  }, origin, { ...importOptions(ctx), ...(file ? { file } : {}) });
  if (!plan) {
    return;
  }
  clearNotice(memoryOf(ctx));
  // Plan 6b (R-P10): the check above read the file and found what it will change; the write keeps a backup and
  // its result line offers Undo, so it runs on this click. Fix: it asked first although it can be taken back.
  await confirmed(ctx, { kind: "import", file: plan.file, count: plan.count, locales: plan.locales, origin });
}

/** A row the import left out: its label (language and text ID), the tool's plain reason, and its language and ID. */
interface RefusedRow {
  label: string;
  reason: string;
  locale: string;
  key: string;
  /**
   * Set only for a row refused solely because the answer is the English text (import.v1 `same_as_english`): the
   * exact answer to import again with --accept-english, which Accept as Translated sends. Null for every other row.
   */
  override: Record<string, unknown> | null;
  /** The row's own token for its Accept as Translated click: language, file and text ID, so a redraw never shifts it. */
  token: string;
}

/** The rows an import (or its read-only check) left out, as the screen lists them, from import.v1 `problems`. */
function refusedRows(json: unknown): RefusedRow[] {
  const problems = record(json).problems;
  return (Array.isArray(problems) ? problems : []).map((p) => record(p))
    .map((p) => {
      // Only a same-as-English row with its answer can be accepted; any other row keeps only its reason.
      const override = p.same_as_english === true && p.override && typeof p.override === "object"
        ? p.override as Record<string, unknown> : null;
      return { label: `${String(p.locale || "")} · ${String(p.key || "")}`, reason: String(p.reason || ""),
        locale: String(p.locale || ""), key: String(p.key || ""), override, token: rowToken(p.locale, p.path, p.key) };
    });
}

/**
 * The one identity of an import row: language, file and text ID. import.v1 `problems` and `changes` both carry
 * `path`, and a restore.v1 preview names the same file as `resource`. Fix (review): kept and restored rows were
 * matched by language and text ID alone, so with two files holding the same text ID in one language (two
 * resources), a write to one file marked the other's row as kept too.
 */
function rowToken(locale: unknown, file: unknown, key: unknown): string {
  return `${String(locale || "")}|${String(file || "")}|${String(key || "")}`;
}

/** Replace the left-out list as a whole (a new import or check, or the card's close), so a running accept knows. */
function replaceRefused(mem: Memory, rows: RefusedRow[]): void {
  mem.importRefused = rows;
  mem.importListSeq += 1;
}

/**
 * The left-out rows as the screen draws them (R-P10): each names the listed problem row of the same language and text
 * ID, when there is one, so the line offers Edit on it; otherwise only the reason is shown. A row refused only for
 * matching the English also carries its token, so the line offers Accept as Translated (owner ruling).
 */
function refusedView(mem: Memory, rows: readonly RowView[]): NonNullable<ProblemsState["importRefused"]> {
  return mem.importRefused.map((r) => ({ label: r.label, reason: r.reason,
    id: rows.find((x) => x.locale === r.locale && x.key === r.key && offers(x, "edit"))?.id || null,
    // Only the same-as-English rows get the key: the screen draws the button exactly where it is present.
    ...(r.override ? { accept: r.token } : {}) }));
}

/** The import's left-out rows that only match the English: all of them, or the one row named by its token. */
function acceptable(mem: Memory, token: string | null): RefusedRow[] {
  return mem.importRefused.filter((r) => r.override && (token === null || r.token === token));
}

/** One text a stopped import wrote before the Stop (restore.v1 preview item), by its row token. */
interface StoppedWrite {
  token: string;
  /** The restore preview's status: ready or protected (Undo can put it back), same (no file changed), changed, gone. */
  status: string;
}

/**
 * What a look at a stopped import found: the texts it wrote (none: it wrote nothing), or why that is not known, as
 * one sentence for the card's line (with the reading run's log when one was written).
 */
type StoppedLook = { writes: StoppedWrite[] } | { unknown: string; log: string | null };

/**
 * What an import stopped part-way left on disk, read from the backup of the run it was named (--run-id) before it
 * wrote. The process ended without a report, so this is the only way to say what was written and to offer Undo.
 *
 * Read only (`restore --run` preview, then the run list). The caller hands the plain context (unstepped): after Stop
 * every step of the stopped action is skipped, and this look is the Stop's own report, not a step carried on past it.
 * It is an action of its own (stepped here), so a Stop of the preview also keeps the run list from starting.
 * Constraint: a text written in the instant between its file write and its provenance record is not listed (the
 * preview reads the records). A backup with no recorded text is therefore reported as unknown, never as "nothing
 * written"; Review's Restore From Backup lists the run.
 */
async function stoppedWrites(ctx: TabContext, run: string): Promise<StoppedLook> {
  ctx = stepped(ctx);
  const project = projectArg(ctx);
  const preview = await ctx.run({ label: ctx.t("Reading what the stopped import wrote"), script: "translate",
    args: runPreviewArgs(project, run), log: "onFailure", resultInTab: true });
  // Fix (review): the look itself stopped by the person read as a failure to read with no reason.
  if (preview.reason === "cancel") {
    return { unknown: ctx.t("Reading it was stopped too."), log: null };
  }
  const items = runPreview(preview.json);
  // The preview read the backup, so the run made one: with no text recorded, the stop may have come between a file
  // write and its record (or just before the first write). Which texts changed is not known, so it is never
  // reported as "nothing written". Fix (review): it said "stopped before it wrote anything" with no Undo.
  if (items && !items.length) {
    return { unknown: ctx.t("The backup was made, but no written text was recorded."), log: null };
  }
  if (items) {
    return { writes: items.map((i) => ({ token: rowToken(i.locale, i.resource, i.key), status: i.status })) };
  }
  // No preview: the usual reason is that the run was stopped before its first write, so it has no backup at all.
  // The run list tells that apart from a failure to read (a backup that is there but could not be read).
  const list = await ctx.run({ label: ctx.t("Reading what the stopped import wrote"), script: "translate",
    args: runListArgs(project), log: "onFailure", resultInTab: true });
  const runs = listedRuns(list.json);
  // Not in the list: no backup, so nothing was written.
  if (runs && !runs.includes(run)) {
    return { writes: [] };
  }
  const failed = runs ? preview : list;
  return { unknown: failed.reason === "cancel" ? ctx.t("Reading it was stopped too.") : failed.summary || ctx.t("The run did not finish."),
    log: failed.log };
}

/**
 * The texts a stopped run really changed: a text back at its pre-run value (`same`, such as a value only recorded)
 * changed no file, so it is not counted as written.
 */
function changedWrites(writes: StoppedWrite[]): StoppedWrite[] {
  return writes.filter((w) => w.status !== "same");
}

/**
 * True when an Undo of the stopped run can put at least one text back: a text still as the run left it (`ready`), or
 * a protected one when the Undo includes protected texts. Fix (review): a protected text counted for an AI import,
 * whose Undo leaves protected texts alone, so the line promised an Undo that put nothing back.
 */
function canUndo(writes: StoppedWrite[], includeProtected: boolean): boolean {
  return writes.some((w) => w.status === "ready" || (includeProtected && w.status === "protected"));
}

/**
 * The line of a run that failed without a report. A known cause (timeout, Python missing, a busy file) already
 * says its own fix ("{line} {fix}"), and the run bar draws that cause's button beside the line (resultInTab without
 * ownFix). Fix (review): such a line still ended with "Press the same button to try again." (or "Use ... to try
 * again."), which sent the person to the wrong button. The retry sentence is added only to a reason with no fix.
 */
function failureText(outcome: RunOutcome, retry: (reason: string) => string, fallback: string): string {
  if (outcome.cause && outcome.cause.code !== "unknown" && outcome.summary) {
    return outcome.summary;
  }
  return retry(outcome.summary || fallback);
}

/**
 * Accept as Translated (owner ruling): the chosen same-as-English rows go through the same import again, as a file of
 * exactly those answers with --accept-english all, so every other gate still runs. The write keeps a backup; its
 * result line, under the import's card, offers Undo (protected texts included, as the accepted texts are the owner's).
 */
async function acceptAsTranslated(ctx: TabContext, token: string | null): Promise<void> {
  // The write, then (after a Stop) the look at what it wrote: one action, so a Stop is honored between them.
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  // The list this click chose from: the result is merged into it only if it is still the tab's list after the run.
  // Fix (review): this was the array itself, and an Undo during the run that put rows back made a new array, so the
  // merge was skipped. The count changes only when the list is replaced as a whole (replaceRefused).
  const listSeq = mem.importListSeq;
  const chosen = acceptable(mem, token);
  // A stale click (the row was accepted or closed meanwhile) still gets a visible line, never silence.
  if (!chosen.length) {
    setNotice(ctx, "neutral", ctx.t("That row is no longer waiting to be accepted."));
    return;
  }
  const file = reviewHooks.writeTemp("corrections.json", JSON.stringify({ overrides: chosen.map((r) => r.override) }));
  const locales = [...new Set(chosen.map((r) => r.locale).filter((l) => l))];
  // Named before the write, so a Stop part-way (no report) can still find what was written and undo it.
  const runId = newImportRunId();
  let outcome: RunOutcome;
  try {
    // resultInTab: the line below is the one verdict (an exit 1 only means some rows still need a person).
    outcome = await ctx.run({ label: chosen.length === 1 ? ctx.t("Accepting 1 text as translated")
      : ctx.t("Accepting {count} texts as translated", { count: chosen.length }),
      script: "translate", args: importArgs(projectArg(ctx), file, false, mem.importOrigin, true, runId), log: "always",
      resultInTab: true, writesProject: true, writesLocales: locales.length ? locales : "all" });
  } finally {
    // The temp file holds only these answers; it goes whatever the run did.
    reviewHooks.removeTemp(file);
  }
  const json = record(outcome.json);
  // The accepted texts are the owner's, so Undo includes protected texts; `importRows` come back on Undo.
  const undoOf = (rows: RefusedRow[], run: string = runId): Undo => ({ kind: "fix", run, ids: [], locales, includeProtected: true, what: "write", importRows: rows });
  // The rows leave the list (those written or refused again) only when it is still the list the click chose from;
  // a row refused again comes back with the run's own reason. Matched by token: language, file and text ID.
  const merge = (leaving: RefusedRow[], still: RefusedRow[]) => {
    if (mem.importListSeq !== listSeq) {
      return;
    }
    const gone = new Set([...leaving, ...still].map((r) => r.token));
    mem.importRefused = mem.importRefused.filter((r) => !gone.has(r.token)).concat(still);
  };
  // No report: the run failed before it could say anything, or was stopped (Stop arrives as "cancel" with no
  // document; a document that did arrive wins, as it is the whole truth).
  if (json.schema !== "import.v1") {
    // Fix (review): a Stop part-way offered no Undo although the written part had a backup. The run was named
    // before it wrote, so its backup says what it wrote: those rows leave the list, the line says how many, and
    // Undo takes them back. Rows it never reached stay listed with their button.
    if (outcome.reason === "cancel") {
      const found = await stoppedWrites(unstepped(ctx), runId);
      if ("unknown" in found) {
        // What was written is not known: the line says where the run can still be seen and undone by hand.
        setNotice(ctx, "warn", ctx.t("Accept as Translated stopped. What it wrote could not be read: {reason} Open [Review](tab:review), Restore From Backup, to see and undo run {run}.",
          { reason: found.unknown, run: runId }), false, found.log);
        return;
      }
      const changed = changedWrites(found.writes);
      // Nothing changed: every chosen row still waits, with its button.
      if (!changed.length) {
        setNotice(ctx, "neutral", ctx.t("Accept as Translated stopped before it wrote anything. The rows are still listed."));
        return;
      }
      const written = new Set(changed.map((w) => w.token));
      const keptRows = chosen.filter((r) => written.has(r.token));
      merge(keptRows, []);
      // The count is what the backup says was written (fix, review: matching chosen rows alone could read as "nothing
      // written" while a file had changed); Undo includes protected texts, as the accepted texts are the owner's.
      const undoable = canUndo(changed, true);
      setResult(ctx, "neutral", undoable
        ? ctx.t("Accept as Translated stopped. Kept as translated before the stop: {count}; the rows still listed were not reached. Undo takes the kept texts back.", { count: changed.length })
        : ctx.t("Accept as Translated stopped. Kept as translated before the stop: {count}; the rows still listed were not reached.", { count: changed.length }),
        undoable ? undoOf(keptRows) : null, languageList(ctx, chosen.filter((r) => written.has(r.token)).map((r) => ({ locale: r.locale }))));
      ctx.requestCheck("project", "accept as translated");
      return;
    }
    setNotice(ctx, "bad", failureText(outcome, (reason) => ctx.t("{reason} Use Accept as Translated to try again.", { reason }), ctx.t("The import did not finish.")),
      false, outcome.log);
    return;
  }
  const kept = typeof json.accepted === "number" ? json.accepted : 0;
  // The rows the run still refused (changed since, protected meanwhile), with the run's own reason.
  const still = refusedRows(json);
  const stillTokens = new Set(still.map((r) => r.token));
  // The rows the run wrote or recorded (import.v1 `changes`): only these left the decision behind. The contract
  // test in test_import_overrides pins the fields read here (locale, path, key).
  const changes = Array.isArray(json.changes) ? json.changes.map((c) => record(c)) : [];
  const changed = new Set(changes.map((c) => rowToken(c.locale, c.path, c.key)));
  const keptRows = chosen.filter((r) => changed.has(r.token) && !stillTokens.has(r.token));
  // Fix (review): a run interrupted part-way (import.v1 `error`) never reached some chosen rows, yet every chosen row
  // left the list, so the rows it never tried vanished with no button left. A chosen row that was neither written nor
  // refused again now stays listed as it was, with its Accept button.
  const interrupted = typeof json.error === "string" && json.error !== "";
  const untouched = chosen.filter((r) => !changed.has(r.token) && !stillTokens.has(r.token));
  // A run that finished tried every row: a chosen row in neither list ended as `done`, because the file already
  // held that answer when the run came to it (someone wrote it meanwhile). It needs nothing, so it leaves the list.
  // Fix (review): it left silently; the line now counts it. Undo does not list it again: the run did not change
  // its text, so after Undo it is exactly as it was before the run, already holding the answer.
  const already = interrupted ? [] : untouched;
  merge(chosen.filter((r) => !interrupted || !untouched.includes(r)), still);
  const run = typeof json.run_id === "string" && json.run_id ? json.run_id : null;
  // Only a run that changed a file has a backup to restore; the tool's own run id is the one it wrote under.
  const undo: Undo | null = kept && run ? undoOf(keptRows, run) : null;
  // An interrupted run: the tool's summary names the error, what was not done and that the written part is kept.
  const stopped = interrupted
    ? (typeof json.summary === "string" && json.summary ? json.summary
      : ctx.t("The import stopped part-way: {error}. Texts already written are kept; use Accept as Translated again.", { error: String(json.error) }))
    : null;
  // Rows the run still refused are a warning whose fix is each row's own reason, listed under the line.
  const main = stopped ? stopped : still.length
    ? ctx.t("Kept as translated: {count}. Not kept: {refused}, each with its reason in [the list below](here:next).", { count: kept, refused: still.length })
    : ctx.t("Kept as translated: {count}.", { count: kept });
  const text = already.length ? `${main} ${ctx.t("Already in the file, so nothing changed for them: {count}.", { count: already.length })}` : main;
  setResult(ctx, stopped || still.length ? "warn" : "ok", text, undo, languageList(ctx, chosen.map((r) => ({ locale: r.locale }))), outcome.log);
  // The kept texts change the problem list: the check runs again.
  ctx.requestCheck("project", "accept as translated");
}

/**
 * Import Corrections from Problems: the wording of the shared handler's refusals for this flow (Export for AI fills
 * an `overrides` list; Review's spreadsheet column is not on this flow), and the left-out rows of a check that found
 * nothing to write, so they are listed by ID with their reason too (item 10).
 */
function importOptions(ctx: TabContext): ImportOptions {
  return {
    notFile: (file) => ctx.t("{file} is not a corrections file. Use Brief for AI Tool, fill its overrides list, then import it.", { file }),
    empty: (file) => ctx.t("{file} has no corrected texts. Fill its overrides list, then import it again.", { file }),
    checked: (json) => {
      replaceRefused(memoryOf(ctx), refusedRows(json));
    },
    // This tab says the check's failures itself, each once and with its fix (style guide 7.11).
    unreadable: (reason) => ctx.t("The file could not be read: {reason} Close it in other programs, then use Import Corrections again.", { reason }),
    failed: (reason) => ctx.t("{reason} Use Import Corrections to try again.", { reason }),
  };
}

/**
 * The confirmed import: writes the answers with a backup, lists every row left out with its reason, and offers Undo
 * (restore of the import's run, the same as a Fix's Undo) on the result line.
 */
async function doImport(ctx: TabContext, data: Extract<Pending, { kind: "import" }>): Promise<void> {
  // The write, then (after a Stop) the look at what it wrote; the import's caller is already stepped, so this is the
  // same action.
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  // Named before the write, so a Stop part-way (no report) can still find what was written and undo it.
  const runId = newImportRunId();
  // A person's answers are protected by this import, so their Undo includes protected texts (fixUndoArgs).
  const undoOf = (run: string): Undo => ({ kind: "fix", run, ids: [], locales: data.locales,
    ...(data.origin === "person" ? { includeProtected: true as const } : {}) });
  let outcome: RunOutcome;
  try {
    // Fix: an import that wrote its answers and left some rows out exits 1 ("some rows need a person"); the run bar
    // read that as a failure and said "The run did not finish, and gave no reason." beside this card's own result.
    // resultInTab: the card's result line below (counts, each left-out row with its reason, Undo) is the one verdict;
    // a run that truly failed still says why there, with its log (the !import.v1 branch).
    outcome = await ctx.run({ label: data.count === 1 ? ctx.t("Importing 1 correction") : ctx.t("Importing {count} corrections", { count: data.count }),
      script: "translate", args: importArgs(projectArg(ctx), data.file, false, data.origin, false, runId), log: "always",
      // The tab says the result itself: the run bar shows only progress, so a result is not said twice.
      resultInTab: true,
      writesProject: true, writesLocales: data.locales.length ? data.locales : "all" });
  } finally {
    reviewHooks.removeTemp(data.file);
  }
  const json = record(outcome.json);
  if (json.schema !== "import.v1") {
    // Fix (review): Stop read as a red failure ("Stopped. Use Import Corrections to try again."). Stopped by the
    // person is a plain fact. Fix (review, second round): a Stop part-way offered no Undo although the written part
    // had a backup. The run was named before it wrote, so its backup says how many texts it wrote, and Undo takes
    // them back. The list of left-out rows stays the check's: the stopped run reported none of its own.
    if (outcome.reason === "cancel") {
      const found = await stoppedWrites(unstepped(ctx), runId);
      if ("unknown" in found) {
        // What was written is not known: the line says where the run can still be seen and undone by hand.
        setNotice(ctx, "warn", ctx.t("Import stopped. What it wrote could not be read: {reason} Open [Review](tab:review), Restore From Backup, to see and undo run {run}.",
          { reason: found.unknown, run: runId }), false, found.log);
        return;
      }
      const changed = changedWrites(found.writes);
      // Nothing changed: the file can be imported again as it is.
      if (!changed.length) {
        setNotice(ctx, "neutral", ctx.t("Import stopped before it wrote anything. Use Import Corrections to import the file again."));
        return;
      }
      // Only a person's import has an Undo that includes protected texts (undoOf), so only then do they count.
      const undoable = canUndo(changed, data.origin === "person");
      setResult(ctx, "neutral", undoable
        ? ctx.t("Import stopped. Written before the stop: {count}; the rest was not imported. Undo takes the written texts back; use Import Corrections to import the rest.", { count: changed.length })
        : ctx.t("Import stopped. Written before the stop: {count}; the rest was not imported. Use Import Corrections to import the rest.", { count: changed.length }),
        undoable ? undoOf(runId) : null, data.locales.length ? languageList(ctx, data.locales.map((locale) => ({ locale }))) : "");
      // The written texts change the problem list: the check runs again.
      ctx.requestCheck("project", "import corrections");
      return;
    }
    setNotice(ctx, "bad", failureText(outcome, (reason) => ctx.t("{reason} Use Import Corrections to try again.", { reason }), ctx.t("The import did not finish.")),
      false, outcome.log);
    return;
  }
  const counts = record(json.counts);
  const written = typeof counts.apply === "number" ? counts.apply : 0;
  replaceRefused(mem, refusedRows(json));
  const run = typeof json.run_id === "string" && json.run_id ? json.run_id : null;
  // Undo restores exactly that run; without a run id nothing was written with a backup, so none is offered.
  const undo: Undo | null = written && run ? undoOf(run) : null;
  // An import stopped part-way by an error still reports what it wrote (import.v1 `error`): the tool's own summary
  // names the error, what was not done and that the written part is kept, so the line never reads as complete.
  const stopped = typeof json.error === "string" && json.error
    ? (typeof json.summary === "string" && json.summary ? json.summary
      : ctx.t("The import stopped part-way: {error}. Texts already written are kept; use Import Corrections again.", { error: json.error }))
    : null;
  // Rows refused only for matching the English have their own fix on the card (Accept as Translated), so the
  // sentence names it instead of sending the owner back to the file for an answer that is right as it is.
  const same = mem.importRefused.filter((r) => r.override).length;
  const text = stopped ? stopped : !mem.importRefused.length
    ? ctx.t("Corrections imported: {count}.", { count: written })
    : same === mem.importRefused.length
      ? ctx.t("Corrections imported: {count}. Not imported: {refused}, the same as the English. Use Accept as Translated to keep them.", { count: written, refused: same })
      : same
        ? ctx.t("Corrections imported: {count}. Not imported: {refused}, each with its reason in [the list below](here:next). Use Accept as Translated where the English is right; change the other rows in the file, then use Import Corrections again.", { count: written, refused: mem.importRefused.length })
        : ctx.t("Corrections imported: {count}. Not imported: {refused}, each with its reason in [the list below](here:next). Change those rows in the file, then use Import Corrections again.", { count: written, refused: mem.importRefused.length });
  // The languages written name the import on its Undo line.
  // A stopped import or a left-out row is a warning; its fix is the sentence in the line itself.
  setResult(ctx, stopped || mem.importRefused.length ? "warn" : "ok", text, undo,
    data.locales.length ? languageList(ctx, data.locales.map((locale) => ({ locale }))) : "", outcome.log);
  // The written texts change the problem list: the check runs again.
  ctx.requestCheck("project", "import corrections");
}

/**
 * Where Remove Duplicate Texts reports on this tab: the Repairs needed card while it is drawn (its Repair N Texts line
 * named the skipped language and offered the button), else the action bar, which is always there.
 */
function duplicatesCard(ctx: TabContext): string {
  return repairCards(cardCtx(ctx)).length ? "card:repairs" : "actions";
}

/**
 * Remove Duplicate Texts on this tab. The result and its Undo go in the card that offered the button: the Repairs
 * needed card (Overview's line and Undo, in its own memory part) or this tab's own result line in the action bar.
 */
async function removeDuplicatesHere(ctx: TabContext, data: RemoveDuplicatesData): Promise<void> {
  const project = projectArg(ctx);
  const result = await removeDuplicates(ctx, data, project);
  if (duplicatesCard(ctx) === "card:repairs") {
    const card = cardCtx(ctx);
    setTargetLine(card, "card:repairs", { level: result.level, line: result.line, ...(result.log ? { ref: ctx.ref(result.log) } : {}) });
    // Offered after the line, since setting a line clears the card's older Undo.
    if (result.run) {
      offerUndo(card, "card:repairs", { run: result.run, project, recheck: ["project", "repairs"],
        ...(result.locale ? { locales: [result.locale] } : {}), ...duplicatesUndoText(ctx.t) });
      ctx.refresh();
    }
    return;
  }
  const tone = result.level === "ok" ? "ok" : result.level === "neutral" ? "neutral" : result.level === "attention" ? "warn" : "bad";
  setResult(ctx, tone, result.line, result.run ? { kind: "files", run: result.run, what: "duplicates",
    locales: result.locale ? [result.locale] : "all" } : null, "", result.log);
}

/**
 * Resolve Conflict on this tab. The result (what was resolved, who still has to choose, the git step) and its Undo open in
 * the broken file's own card, whose anchor is the file; a refusal says why and what to do in the same place.
 */
async function resolveConflictHere(ctx: TabContext, data: ResolveConflictData): Promise<void> {
  const result = await resolveConflict(ctx, data, projectArg(ctx));
  const tone = result.level === "ok" ? "ok" : result.level === "neutral" ? "neutral" : result.level === "attention" ? "warn" : "bad";
  // Changes not allowed yet: the line carries Allow Changes beside it, in the file's card, so the refusal is never a dead end.
  if (result.approve) {
    setNotice(ctx, "warn", result.line, true);
    return;
  }
  setResult(ctx, tone, result.line, result.run ? { kind: "files", run: result.run, what: "conflict",
    locales: data.locale ? [data.locale] : "all" } : null, "", result.log);
}

/**
 * An action threw while its rows were spinning: the rows are released, each with why, and the clicked card says what
 * failed, why and what to do, with the log. `unsaved`: the throw was the temporary selection file.
 */
function releaseRows(ctx: TabContext, mem: Memory, ids: string[], err: unknown, unsaved: boolean): void {
  const reported = reportError("problems row action", err,
    { what: unsaved ? t("The selection could not be saved.") : t("The action did not finish.") });
  const line = unsaved
    ? ctx.t("Nothing was changed: the list of texts could not be saved in this PC's temporary folder. Free some disk space, then press the button again.")
    : ctx.t("The action did not finish. {why} Open [the log](log:last) for the details.", { why: reported.why });
  endRows(ctx, mem, [], Object.fromEntries(ids.map((id) => [id, line])), ids);
  setNotice(ctx, "bad", line, false, reported.logFile);
}

/** Write the selected fixes through repair --apply, then show what was written and what was refused. */
async function doFix(ctx: TabContext, rows: RowView[]): Promise<FixSummary> {
  // The fixes, then the known-problems tidy: Stop on the fixes keeps the tidy from starting (steps.ts).
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  const ids = rows.map((r) => r.id);
  startRows(ctx, mem, ids);
  // Written inside the guarded part: a full temporary folder used to leave these rows spinning.
  let file: string | null = null;
  let outcome: RunOutcome;
  try {
    file = problemsFiles.writeTemp(JSON.stringify(rows.map((r) => r.repair!.id)));
    outcome = await ctx.run({ label: rows.length === 1 ? ctx.t("Writing 1 fix") : ctx.t("Writing {count} fixes", { count: rows.length }),
      script: "translate", args: repairApplyArgs(projectArg(ctx), file), log: "always",
      // The fixes go into the chosen rows' languages. The result is said by this tab with the run's log.
      writesProject: true, writesLocales: localesOf(rows), resultInTab: true });
  } catch (err) {
    releaseRows(ctx, mem, ids, err, file === null);
    return { written: [], refused: ids.length, answered: false, canceled: false };
  } finally {
    if (file !== null) {
      problemsFiles.removeTemp(file);
    }
  }
  const result = repairApplyResult(outcome.json);
  const byRepair = new Map(rows.map((r) => [r.repair!.id, r.id]));
  const written = (result?.written || []).map((id) => byRepair.get(id) || id).filter((id) => ids.includes(id));
  const refused: Record<string, string> = {};
  for (const r of result?.refused || []) {
    const row = byRepair.get(r.id) || r.id;
    // A refusal with no reason from the tool still names the way out (the For Translators tab's Edit and It's Fine buttons).
    refused[row] = r.reason || ctx.t("The write was refused. A person who reads the language can fix or accept the text in For Translators.");
  }
  // No document at all (the run failed before writing): every row says why, none is lost silently. Stopped:
  // the result line says so once, and a red "Stopped." on every row would repeat it.
  if (!result && outcome.reason !== "cancel") {
    ids.forEach((id) => { refused[id] = refusal(ctx, outcome); });
  }
  endRows(ctx, mem, written, refused, ids);
  // After Stop the tidy's run is skipped by the stepped context, so no separate check is needed here.
  if (written.length) {
    await shrinkKnown(ctx);
  }
  const fixedFiles = fixedFromRows((outcome.json as { duplicates_fixed?: unknown } | null)?.duplicates_fixed);
  // Written files leave the app's own copies behind until the project's update step runs. Fix: a run stopped or failed
  // before it answered recorded nothing, although it may have written some of the fixes.
  if (applyMayHaveWritten(outcome)) {
    recordRepairWrite(ctx, outcome.endedAt);
  }
  reportFix(ctx, rows.filter((r) => written.includes(r.id)), Object.keys(refused).length, outcome, !!result);
  // Owner decision: Repair fixes a language file with duplicate texts first (backup kept) instead of skipping it. Each
  // fix gets its own result line with its own Undo (whole-file run), beside the fixes' line.
  for (const f of fixedFiles) {
    setResult(ctx, "ok", fixedLine(ctx.t, f, "next"), f.run ? { kind: "files", run: f.run, what: "duplicates", locales: [f.locale] } : null,
      "", outcome.log);
  }
  // Owner request: Repair also checks the language files and, with Format translation files on, rewrites them in the
  // tool's one JSON layout; the pass gets its own result line with its one Undo (whole-file run). A file that fails the
  // check is worded by the files_checked cause with its fix (Open File), so only a formatted pass is placed here.
  const pass = (outcome.json as { files?: { formatted?: { locale?: unknown }[]; backup_run?: unknown } } | null)?.files;
  if (pass?.formatted?.length) {
    const locales = [...new Set(pass.formatted.map((f) => String(f.locale ?? "")).filter(Boolean))];
    const run = typeof pass.backup_run === "string" && pass.backup_run ? pass.backup_run : null;
    setResult(ctx, "ok", formattedLine(ctx.t, { locale: locales[0] ?? "", files: pass.formatted.length, run }),
      run ? { kind: "files", run, what: "formatted", locales } : null, "", outcome.log);
  }
  // What the run did, for Fix This Language (it counts the texts written and tells a stop from a failure); the button
  // callers ignore it.
  return { written, refused: Object.keys(refused).length, answered: !!result, canceled: outcome.reason === "cancel" };
}

/**
 * Revert to English (`repair --revert-script`): the chosen wrong-script translations (letters of another script
 * inside a text, such as Korean in Hebrew) are removed in ONE run, so the app shows the English until a good
 * translation exists. No model runs. One click: the run keeps a single backup and the result line offers Undo, which
 * puts every removed translation back (the same restore as a Fix). With `repeats` the rows are repeated or runaway
 * texts no rule could collapse (`repair --revert-repeats`): the same run, and the result line says the texts are now
 * marked for the next translation run (a removed text is a missing one; the run itself starts on Translate).
 */
async function doRevert(ctx: TabContext, rows: RowView[], repeats = false): Promise<void> {
  // The removal, then the known-problems tidy: Stop on the removal keeps the tidy from starting (steps.ts).
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  const ids = rows.map((r) => r.id);
  startRows(ctx, mem, ids);
  // The ids are the rows' own problem ids: the tool works the rows out again from the files and refuses an id whose
  // text changed since the check, so an old list never removes a text nobody looked at.
  // Written inside the guarded part, as in doFix: the rows are released when it cannot be.
  let file: string | null = null;
  let outcome: RunOutcome;
  try {
    file = problemsFiles.writeTemp(JSON.stringify(ids));
    outcome = await ctx.run({ label: rows.length === 1 ? ctx.t("Reverting 1 text to English") : ctx.t("Reverting {count} texts to English", { count: rows.length }),
      script: "translate", args: revertEnglishArgs(projectArg(ctx), file, repeats), log: "always",
      writesProject: true, writesLocales: localesOf(rows), resultInTab: true });
  } catch (err) {
    releaseRows(ctx, mem, ids, err, file === null);
    return;
  } finally {
    if (file !== null) {
      problemsFiles.removeTemp(file);
    }
  }
  const result = repairApplyResult(outcome.json);
  const written = (result?.written || []).filter((id) => ids.includes(id));
  const refused: Record<string, string> = {};
  for (const r of result?.refused || []) {
    // A refusal with no reason from the tool still names the way out (the row's Edit and Remove Translation).
    refused[r.id] = r.reason || ctx.t("This text was not reverted. Open For Translators to edit it, or remove its translation.");
  }
  // No document at all (the run failed before writing): every row says why. Stopped: the result line says so once.
  if (!result && outcome.reason !== "cancel") {
    ids.forEach((id) => { refused[id] = refusal(ctx, outcome); });
  }
  endRows(ctx, mem, written, refused, ids);
  if (written.length) {
    await shrinkKnown(ctx);
  }
  if (applyMayHaveWritten(outcome)) {
    recordRepairWrite(ctx, outcome.endedAt);
  }
  const backup = record(outcome.json).backup;
  const writtenRows = rows.filter((r) => written.includes(r.id));
  // The backup folder's name is the run id restore needs; without one nothing can be undone, so no Undo is offered.
  const undo: Undo | null = written.length && typeof backup === "string" && backup
    ? { kind: "fix", run: fileName(backup), ids: written, locales: localesOf(writtenRows), what: "remove" } : null;
  const refusedCount = Object.keys(refused).length;
  if (!result) {
    // Stopped before the tool answered: nothing is claimed; the list shows what is still wrong.
    setNotice(ctx, outcome.reason === "cancel" ? "neutral" : "bad", outcome.reason === "cancel"
      ? ctx.t("Reverting stopped before it finished. The list shows what is still wrong.")
      : ctx.t("The revert did not finish. Each row says why; open [the log](log:last) for the details."), false, outcome.log);
    return;
  }
  if (!written.length) {
    setNotice(ctx, refusedCount ? "bad" : "neutral", refusedCount
      ? ctx.t("Nothing was changed. Refused: {refused}. Each refused row says why; a person who reads the language can edit it or mark it as fine in For Translators.", { refused: refusedCount })
      : ctx.t("Nothing was changed. The chosen texts no longer need this."), false, outcome.log);
    return;
  }
  setResult(ctx, refusedCount ? "warn" : "ok", refusedCount
    ? ctx.t("Texts back in English: {written}. Refused: {refused}. Each refused row says why; a person who reads the language can edit it or mark it as fine in For Translators.", { written: written.length, refused: refusedCount })
    : repeats
      ? ctx.t("Repeated or runaway texts back in English: {count}. They are marked for the next translation run, and nothing was translated. A backup is kept.", { count: written.length })
      : ctx.t("Texts back in English: {count}. A backup is kept.", { count: written.length }), undo, subjectOf(ctx, writtenRows), outcome.log);
}

/**
 * Say what a fix run did, in the tab itself: the run bar only says finished or not, and a refused row
 * may be below the fold. The backup is named by its folder name, never by a full path. A run that wrote
 * something and kept a backup offers Undo on the same line (R-P13), refused rows or not. Every ending (written,
 * partly, nothing, failed, stopped) gets a line with Open Log for this run. `answered`: the tool sent its result.
 */
function reportFix(ctx: TabContext, writtenRows: RowView[], refused: number, outcome: RunOutcome, answered: boolean): void {
  const written = writtenRows.length;
  const backup = record(outcome.json).backup;
  // The backup folder's name is the run id restore needs; without one nothing can be undone, so no Undo is offered.
  const undo: Undo | null = written && typeof backup === "string" && backup
    ? { kind: "fix", run: fileName(backup), ids: writtenRows.map((r) => r.id), locales: localesOf(writtenRows) } : null;
  // Stopped before the tool answered: what was written is not known, so no count is claimed.
  if (!answered && outcome.reason === "cancel") {
    setNotice(ctx, "neutral", ctx.t("Repair stopped before it finished. The list shows what is still broken."), false, outcome.log);
    ctx.requestCheck("project", "repair stopped");
    return;
  }
  // The tool gave no result: each row carries the reason, so this line only says the run failed.
  if (!answered) {
    setNotice(ctx, "bad", ctx.t("The repair did not finish. Each row says why; open [the log](log:last) for the details."), false, outcome.log);
    return;
  }
  if (refused) {
    // The line names the fix: each refused row says why; its Edit and It's Fine buttons are in For Translators.
    setResult(ctx, written ? "warn" : "bad", written
      ? ctx.t("Fixes written: {written}. Refused: {refused}. Each refused row says why; a person who reads the language can edit it or mark it as fine in For Translators.", { written, refused })
      : ctx.t("Nothing was changed. Refused: {refused}. Each refused row says why; a person who reads the language can edit it or mark it as fine in For Translators.", { refused }),
    undo, subjectOf(ctx, writtenRows), outcome.log);
    return;
  }
  // Nothing written because a language's file could not be read: the cause and its fix are the answer. Fix: the line
  // below claimed the texts no longer need fixing, and offered nothing to do about the file.
  const cause = outcome.cause;
  if (!written && cause?.code === "languages_skipped") {
    setNotice(ctx, "warn", `${ctx.t("Nothing was changed.")} ${cause.line} ${cause.fix}`, false, outcome.log, undefined, cause.action);
    return;
  }
  // Fix: a run that wrote nothing and refused nothing showed nothing at all, so the click looked dead.
  if (!written) {
    setNotice(ctx, "neutral", ctx.t("Nothing was changed. The chosen texts no longer need these fixes."), false, outcome.log);
    ctx.requestCheck("project", "nothing to repair");
    return;
  }
  setResult(ctx, "ok", undo && undo.kind === "fix"
    ? ctx.t("Fixes written: {count}. Backup: {name}", { count: written, name: undo.run })
    : ctx.t("Fixes written: {count}.", { count: written }), undo, subjectOf(ctx, writtenRows), outcome.log);
}

/**
 * An Undo that did not go through (or not all of it) stays offered: its line says why or what is left, with the
 * log when one was written, in the card it is in.
 */
function keepUndo(ctx: TabContext, entry: UndoEntry, tone: UndoEntry["tone"], text: string, log: string | null = null): void {
  entry.tone = tone;
  entry.text = text;
  delete entry.busy;
  // An older failure's log does not belong to this outcome.
  delete entry.logRef;
  if (log) {
    entry.logRef = ctx.ref(log);
  }
  ctx.refresh();
}

/** An Undo that is used up (done, or nothing it could still take back): its line goes and the result is said. */
function endUndo(ctx: TabContext, entry: UndoEntry, tone: UndoEntry["tone"], text: string): void {
  const mem = memoryOf(ctx);
  mem.undos = mem.undos.filter((e) => e !== entry);
  setNotice(ctx, tone, text);
}

/** True when a Fix or Write Text newer than this entry wrote one of the same rows and can still be undone. */
function newerWriteStands(ctx: TabContext, entry: UndoEntry, ids: readonly string[]): boolean {
  const undos = memoryOf(ctx).undos;
  return undos.slice(undos.indexOf(entry) + 1).some((e) => e.undo.kind === "fix" && e.undo.ids.some((id) => ids.includes(id)));
}

/**
 * Undo a Fix run (R-P13): restore puts back only the texts that run wrote, and leaves any text changed since then
 * alone, so this is safe after later checks too. The undone rows show again at once (they were hidden as written);
 * the next check, which the run service starts after the write, is the truth.
 */
async function undoFix(ctx: TabContext, entry: UndoEntry, undo: Extract<Undo, { kind: "fix" }>): Promise<void> {
  // One restore per run is one action. Its caller (runEntry) is already stepped, so this hands the same context
  // back; it is stated here, where the loop of runs is, so a future caller cannot chain restores past a Stop.
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  const runs = undo.runs?.length ? undo.runs : [undo.run];
  const result = { restored: 0, skipped: 0 };
  // Newest first: a later run of the same action may have written over an earlier one's file.
  for (let i = runs.length - 1; i >= 0; i -= 1) {
    // Fix: an import whose languages were not known recorded an empty list, which declares "no translation file" and
    // left every language unmarked while the restore wrote them. Unknown languages are "all", as the import itself ran.
    const outcome = await ctx.run({ label: ctx.t("Undoing the fixes"), script: "translate", args: fixUndoArgs(projectArg(ctx), runs[i], !!undo.includeProtected),
      writesProject: true, writesLocales: undo.locales.length ? undo.locales : "all", log: "always" });
    // The runs not reached stay the Undo, so the next click takes back only those.
    const left = runs.slice(0, i + 1);
    const rest: Undo = { ...undo, run: left[left.length - 1], ...(left.length > 1 ? { runs: left } : { runs: undefined }) };
    // Stopped: the run bar says so; what was not undone can still be undone from the same line.
    if (outcome.reason === "cancel") {
      entry.undo = rest;
      keepUndo(ctx, entry, "neutral", ctx.t("The rest can still be undone."));
      return;
    }
    const one = restoreResult(outcome.json);
    // No answer from the tool: its own line says why, and the Undo stays offered for another try.
    if (!one) {
      entry.undo = rest;
      keepUndo(ctx, entry, "bad", refusal(ctx, outcome), outcome.log);
      return;
    }
    result.restored += one.restored;
    result.skipped += one.skipped;
  }
  // Nothing came back because a later change of the same text is on top: this Undo works once that one is
  // undone, so it stays and says so.
  if (!result.restored && result.skipped && newerWriteStands(ctx, entry, undo.ids)) {
    keepUndo(ctx, entry, "warn", ctx.t("Not undone: this text changed again. Undo the newer change first, then this one."));
    return;
  }
  // The rows put back are problems again: they leave the hidden list at once.
  mem.gone = mem.gone.filter((id) => !undo.ids.includes(id));
  // Accept as Translated undone: its rows wait for that decision again, so they are listed with their button.
  // Fix (review): the rows came back even when the Undo skipped texts changed since, and a click on them then
  // re-imported against text the file no longer holds. With any text skipped, the rows are not listed again;
  // the line below says which texts to edit by hand.
  if (undo.importRows?.length && !result.skipped) {
    mem.importRefused = mem.importRefused.filter((r) => !undo.importRows!.some((x) => x.token === r.token)).concat(undo.importRows);
  }
  ctx.requestCheck("repairs", "fix undone");
  // Texts changed since the Fix stay as they are now; the line says so and what to do with them.
  endUndo(ctx, entry, result.skipped ? "warn" : "ok", fixUndoneLine(ctx, undo.what, result.restored, result.skipped));
}

/**
 * The result sentence of an Undo of value writes, worded for the action it took back. Fix: Undo after Remove
 * Translation said "Fixes undone: N.", the Fix wording, although no fix was made; each action now has its own
 * sentences (whole sentences, so each reads right once translated).
 */
function fixUndoneLine(ctx: TabContext, what: Extract<Undo, { kind: "fix" }>["what"], count: number, skipped: number): string {
  // Some texts changed after the action: they stay as they are now, and the sentence says to edit them by hand.
  if (skipped) {
    return what === "remove"
      ? ctx.t("Translations put back: {count}. Not put back: {skipped}, changed since the removal. Edit those texts by hand in For Translators.", { count, skipped })
      : what === "write"
        ? ctx.t("Texts put back: {count}. Not put back: {skipped}, changed since the write. Edit those texts by hand in For Translators.", { count, skipped })
        : ctx.t("Fixes undone: {count}. Not undone: {skipped}, changed since the fix. Edit those texts by hand in For Translators.", { count, skipped });
  }
  return what === "remove"
    ? ctx.t("Translations put back: {count}.", { count })
    : what === "write"
      ? ctx.t("Texts put back as they were: {count}.", { count })
      : ctx.t("Fixes undone: {count}.", { count });
}

/**
 * Undo a whole-file run (Fix Plural Texts, Remember Known Problems): restore puts the files back as they were, and
 * refuses when one changed since, so a later save or tidy is never overwritten.
 */
async function undoFiles(ctx: TabContext, entry: UndoEntry, undo: Extract<Undo, { kind: "files" }>): Promise<void> {
  // The restores of every run are one action. runEntry, the caller, is already stepped, so this hands the same
  // context back; it is stated here, where the loop is, so a future caller cannot chain restores past a Stop.
  ctx = stepped(ctx);
  // One run for most actions; Remove Unused Texts may leave one per English file, undone newest first so a later
  // run's copy of a shared file is never put back over an earlier one's.
  const runs = undo.runs?.length ? undo.runs : [undo.run];
  for (let i = runs.length - 1; i >= 0; i -= 1) {
    const outcome = await ctx.run({ label: ctx.t("Undoing"), script: "translate", args: fileUndoArgs(projectArg(ctx), runs[i]),
      writesProject: true, writesLocales: undo.locales, log: "onFailure" });
    // The runs not reached stay the Undo, so the next click takes back only those.
    const left = runs.slice(0, i + 1);
    const rest: typeof undo = { ...undo, run: left[left.length - 1], runs: left.length > 1 ? left : undefined };
    // Stopped: this run was not put back yet, so the same Undo (what is left of it) stays offered.
    if (outcome.reason === "cancel") {
      entry.undo = rest;
      keepUndo(ctx, entry, "neutral", ctx.t("Not undone yet. Press Undo again."));
      return;
    }
    const doc = record(outcome.json);
    const reason = typeof doc.refused_reason === "string" ? doc.refused_reason : null;
    const said = typeof doc.summary === "string" && doc.summary ? doc.summary : refusal(ctx, outcome);
    // A refusal is final: the button would only refuse again. A changed file is a warning whose sentence says what
    // to do (run the action again or edit the file); already undone or an unreadable backup leaves the project as it
    // is and nothing can clear it, so that line is neutral information (UI style guide 7.11).
    if (reason) {
      ctx.requestCheck("project", "undo");
      endUndo(ctx, entry, reason === "changed" ? "warn" : "neutral", said);
      return;
    }
    // No answer from the tool: its own line says why, and the Undo stays offered for another try.
    if (!outcome.ok) {
      entry.undo = rest;
      keepUndo(ctx, entry, "bad", said, outcome.log);
      return;
    }
  }
  // Removed unused texts that came back are listed again at once; the project check below is the truth.
  if (undo.ids?.length) {
    const mem = memoryOf(ctx);
    mem.gone = mem.gone.filter((id) => !undo.ids!.includes(id));
  }
  ctx.requestCheck("repairs", "undo");
  ctx.requestCheck("project", "undo");
  endUndo(ctx, entry, "ok", undo.what === "plurals"
    ? ctx.t("Undone: the plural texts are back as they were.")
    : undo.what === "duplicates"
      ? duplicatesUndoText(ctx.t).done
    : undo.what === "formatted"
      ? formattedUndoText(ctx.t).done
    : undo.what === "conflict"
      ? resolveUndoText(ctx.t).done
    : undo.what === "unused"
      ? ctx.t("Undone: the unused texts are back in every language file.")
      : ctx.t("Undone: the known-problems list is gone, so every problem shows again."));
}

/**
 * Undo Remove Bad Translations: the tool's saved copy gets back the values that purge removed; a key saved again
 * since keeps its newer value. Only the tool's cache changes, so no project file is declared.
 */
async function undoBad(ctx: TabContext, entry: UndoEntry, id: string): Promise<void> {
  const outcome = await ctx.run({ label: ctx.t("Undoing"), script: "translate", args: forgetBadUndoArgs(projectArg(ctx), id),
    // The Undo line says how it ended; the run bar repeated the same sentence (resultInTab).
    log: "onFailure", resultInTab: true });
  const doc = record(outcome.json);
  ctx.requestCheck("repairs", "undo");
  // A refusal is final (already undone, or the record is gone): nothing can clear it, so the line is neutral
  // information and the button goes (UI style guide 7.11).
  if (doc.refused_reason === "already" || doc.refused_reason === "unknown") {
    endUndo(ctx, entry, "neutral", doc.refused_reason === "already"
      ? ctx.t("These saved translations were already put back.")
      : ctx.t("The record of this removal is gone, so Undo cannot put the translations back."));
    return;
  }
  // No answer from the tool: its own line says why, and the Undo stays offered for another try.
  if (!outcome.ok) {
    keepUndo(ctx, entry, "bad", refusal(ctx, outcome), outcome.log);
    return;
  }
  const kept = typeof doc.kept === "number" ? doc.kept : 0;
  endUndo(ctx, entry, "ok", kept
    ? ctx.t("Undone. {kept} saved again since were left as they are.", { kept })
    : ctx.t("Undone: the removed saved translations are back."));
}

/**
 * One `set`-style write per row, in turn; each row leaves or turns red on its own. `seen` gets each row's run
 * outcome (Write Text reads the backup run its Undo restores).
 */
async function eachRow(ctx: TabContext, rows: RowView[], label: (i: number) => string,
  args: (row: RowView) => string[], log: "always" | "onFailure",
  seen?: (row: RowView, outcome: RunOutcome) => void): Promise<string[]> {
  // One run per row: Stop on one row's run starts no further row's (steps.ts). Handed the caller's stepped
  // context, a Stop here also ends the caller's later steps (the known-problems tidy).
  ctx = stepped(ctx);
  // Every row is named first, so the summary after Stop lists the rows never reached too (steps.ts).
  const names = rowItems(ctx, rows);
  plan(ctx, [...names.values()]);
  // An earlier step of the action was stopped: no row is started, so none flashes busy.
  if (stoppedIn(ctx)) {
    return [];
  }
  const mem = memoryOf(ctx);
  const ids = rows.map((r) => r.id);
  startRows(ctx, mem, ids);
  const written: string[] = [];
  for (let i = 0; i < rows.length; i += 1) {
    const row = rows[i];
    // Each write touches this row's language only (a value, a removal or a mark kept beside it).
    const outcome = await ctx.run({ label: label(i), script: "translate", args: args(row), writesProject: true, writesLocales: [row.locale], log,
      item: names.get(row.id) });
    seen?.(row, outcome);
    // The rest carry on after a refusal (plan 7.5: "the row turns red with the reason, the rest continue").
    if (outcome.ok) {
      written.push(row.id);
      endRows(ctx, mem, [row.id], {}, [row.id]);
    } else if (outcome.reason === "cancel") {
      // The stopped row and the rows after it (never started) leave the busy state without an error: the run
      // bar says Stop and, past one row, which rows were done and which not. A red "Stopped." on the row
      // repeated it.
      endRows(ctx, mem, [], {}, [row.id]);
    } else {
      endRows(ctx, mem, [], { [row.id]: refusal(ctx, outcome) }, [row.id]);
    }
    ctx.refresh();
    // Another run on this screen took the bar (busy): the remaining rows are not started.
    if (outcome.reason === "busy" || outcome.reason === "disabled" || outcome.reason === "no_tool") {
      endRows(ctx, mem, [], Object.fromEntries(rows.slice(i + 1).map((r) => [r.id, outcome.summary])), ids);
      break;
    }
  }
  return written;
}

/** It's Fine: accept each row's one check with the chosen reason; Undo is offered afterwards. */
async function doFine(ctx: TabContext, rows: RowView[], reasonId: string): Promise<void> {
  // Short labels, then the other rows one by one: Stop on the labels' run marks no other row (steps.ts).
  ctx = stepped(ctx);
  const reason = FINE_REASONS[reasonId] || FINE_REASONS.correct;
  // The hand tools sit in translatorActions (For Translators), so the check looks at both lists.
  const fine = rows.filter((r) => offers(r, "fine"));
  if (!fine.length) {
    setNotice(ctx, "warn", ctx.t("These texts cannot be marked as fine here. A person who reads the language can edit them in For Translators."),
      false, null, openTabFix("translators", ctx.t("Open For Translators")));
    return;
  }
  // Short labels and outdated texts go to their own command, one run per kind; every other check is accepted row by
  // row. Fix: an outdated row's check (text.outdated) is no validator finding, so set --accept-finding refused it.
  const ownKinds = Object.keys(OWN_CHECK_KINDS).filter((kind) => fine.some((r) => r.kind === kind));
  const others = fine.filter((r) => !(r.kind in OWN_CHECK_KINDS));
  // Named before the first run, so a Stop on the labels still lists the other rows as not done (steps.ts).
  plan(ctx, [...(ownKinds.length ? [labelsItem(ctx)] : []), ...rowItems(ctx, others).values()]);
  const labels: LabelItem[] = [];
  for (const kind of ownKinds) {
    labels.push(...await dismissLabels(ctx, fine.filter((r) => r.kind === kind), reason, kind));
  }
  const checks = new Map(others.map((r) => [r.id, firstCheck(ctx, r)]));
  // After a Stop during the short labels' run, eachRow starts none of the other rows.
  const written = others.length ? await eachRow(ctx, others,
    (i) => ctx.t("Marking {done} of {total} as fine", { done: i + 1, total: others.length }),
    (row) => acceptArgs(projectArg(ctx), row, row.value ?? "", checks.get(row.id)!, reason), "onFailure") : [];
  const total = written.length + labels.length;
  if (total) {
    const undo: Undo = { kind: "fine", rows: others.filter((r) => written.includes(r.id)).map((row) => ({ row, check: checks.get(row.id)! })),
      labels };
    setResult(ctx, "ok", total === 1 ? ctx.t("1 text marked as fine.") : ctx.t("{count} texts marked as fine.", { count: total }), undo,
      subjectOf(ctx, [...labels, ...others.filter((r) => written.includes(r.id))]));
  }
}

/** The reason recorded when a long text is accepted without a note (stored in the tool's record, not shown). */
const LONG_TEXT_REASON = "Long text accepted as it is";

/**
 * Accept This Text on the Long texts list: waves one value through for its one `length.blowup` check, with the
 * person's one-line note as the recorded reason. It reuses "It's Fine" (set --accept-finding): the record keeps a
 * backup, the result line offers Undo (the "fine" undo takes the record back), and the check passes the same value
 * from then on. Nothing is rewritten in the translation file.
 */
async function doAcceptLong(ctx: TabContext, row: RowView, note: unknown): Promise<void> {
  ctx = stepped(ctx);
  const typed = typeof note === "string" ? note.trim() : "";
  // A note with a line break or far too long is refused by the tool; say so first, in this card, with the way out.
  const line = typed ? oneLine(typed) : null;
  if (typed && !line) {
    setNotice(ctx, "warn", ctx.t("The note must be one short line. Shorten it, then press Accept This Text again."));
    return;
  }
  // A blank note still needs a reason: the tool refuses an acceptance without one.
  const reason = line || LONG_TEXT_REASON;
  const written = await eachRow(ctx, [row], () => ctx.t("Accepting this text"),
    (r) => acceptArgs(projectArg(ctx), r, r.value ?? "", BLOWUP_CHECK, reason), "onFailure");
  // A refusal already turned the row red in its own card (eachRow); only a success gets the Undo line.
  if (written.length) {
    const undo: Undo = { kind: "fine", rows: [{ row, check: BLOWUP_CHECK }], labels: [] };
    setResult(ctx, "ok", ctx.t("Text accepted as it is. Undo puts the check back."), undo, subjectOf(ctx, [row]));
  }
}

/**
 * Dismiss short-label warnings: the given rows, or with null every one the project has (more than
 * the list shows). Returns the texts the tool says it dismissed.
 */
async function dismissLabels(ctx: TabContext, rows: RowView[] | null, reason: string,
  kind: string = LABEL_KIND): Promise<LabelItem[]> {
  const mem = memoryOf(ctx);
  // The rows that leave the list: the chosen ones, or every listed row of this kind.
  const leaving = rows ?? problemsState(ctx).rows.filter((r) => r.kind === kind);
  const ids = leaving.map((r) => r.id);
  startRows(ctx, mem, ids);
  // Written inside the guarded part, as in doFix: the rows are released when it cannot be.
  let file: string | null = null;
  let outcome: RunOutcome;
  try {
    file = rows
      ? problemsFiles.writeTemp(JSON.stringify(rows.map((r) => ({ resource: r.resource, key: r.key, locale: r.locale })))) : null;
    outcome = await ctx.run({ label: ctx.t("Dismissing short label warnings"), script: "translate",
      args: dismissLabelArgs(projectArg(ctx), file, reason, OWN_CHECK_KINDS[kind]), log: "onFailure", item: labelsItem(ctx),
      // Review fix: this declared the leaving rows' languages, so those rows read as being written. findings
      // accept only records the dismissal (protected.jsonl, or the tool's store); no translation file changes.
      writesProject: true, writesLocales: [] });
  } catch (err) {
    releaseRows(ctx, mem, ids, err, !!rows && file === null);
    return [];
  } finally {
    if (file) {
      problemsFiles.removeTemp(file);
    }
  }
  // Stopped: no row error and no notice, the run bar says it (with the summary of the action, steps.ts).
  const stopped = outcome.reason === "cancel";
  endRows(ctx, mem, outcome.ok ? ids : [], outcome.ok || stopped ? {} : Object.fromEntries(ids.map((id) => [id, refusal(ctx, outcome)])), ids);
  if (stopped) {
    ctx.refresh();
    return [];
  }
  if (!outcome.ok) {
    setNotice(ctx, "bad", refusal(ctx, outcome));
    return [];
  }
  ctx.refresh();
  return dismissedItems(outcome.json);
}

/**
 * Keep All for one rule code (english_left_untranslated, unreadable_text, short_label_suspicious): every text of the
 * kind is kept as it is through the same "It's Fine" records as the per-row button, so the result line offers the same
 * Undo. Scoped to one language when *locale* is set. Returns the texts the tool says it kept (each with its check id),
 * or null when the run failed or was stopped (the card already says so).
 */
async function keepKind(ctx: TabContext, kind: string, locale: string | null): Promise<LabelItem[] | null> {
  const mem = memoryOf(ctx);
  // The listed rows that leave: the kind's rows in the chosen language (the tool may keep more than the list shows).
  const ids = problemsState(ctx).rows.filter((r) => r.kind === kind && (!locale || r.locale === locale)).map((r) => r.id);
  startRows(ctx, mem, ids);
  const outcome = await ctx.run({ label: ctx.t("Keeping these texts as they are"), script: "translate",
    args: keepKindArgs(projectArg(ctx), kind, locale, FINE_REASONS.correct), log: "onFailure", item: labelsItem(ctx),
    // Only the keep records are written (protected.jsonl, or the tool's store): no translation file changes.
    writesProject: true, writesLocales: [] });
  // Stopped: no row error and no notice, the run bar says it (steps.ts).
  const stopped = outcome.reason === "cancel";
  endRows(ctx, mem, outcome.ok ? ids : [], outcome.ok || stopped ? {} : Object.fromEntries(ids.map((id) => [id, refusal(ctx, outcome)])), ids);
  if (stopped) {
    ctx.refresh();
    return null;
  }
  // A failure is said in the clicked card with the tool's reason, never as a top banner.
  if (!outcome.ok) {
    setNotice(ctx, "bad", refusal(ctx, outcome));
    return null;
  }
  ctx.refresh();
  return dismissedItems(outcome.json);
}

/**
 * The model Translate Again would run for a row, by name and size: a held row names the model whose answer is held;
 * any other row takes its language's model from the run plan (the "flutter" check). Null when neither is known, and
 * the question then says "the model" rather than guessing one.
 */
function retryModel(ctx: TabContext, row: RowView): string | null {
  if (row.model) {
    return row.model;
  }
  const result = ctx.check<TranslateFacts>("flutter");
  const data = result?.ok ? result.data : result?.lastGood?.data || null;
  const tag = data?.languages?.find((l) => l.locale === row.locale)?.model || null;
  return tag ? modelLabel(tag) : null;
}

/**
 * Why Translate Again would send nothing for a row, with the fix in the same sentence (style guide 7.11): Edit on the
 * row for a text a run leaves out, or Setup > Models for a language with no model.
 */
function retryRefusal(ctx: TabContext, row: RowView, why: "level" | "no_model" | "other"): string {
  const words = { id: row.key, language: languageList(ctx, [row]) };
  // A language with no model: the run would refuse; choosing one clears it, and Translate Again then sends the text.
  if (why === "no_model") {
    return ctx.t("No model is chosen for {language}. Choose one on [This PC > Models](tab:benchmark), then use Translate Again.", words);
  }
  // A text already written and recorded as fine: a run never sends it again, so writing it by hand is the way.
  if (why === "level") {
    return ctx.t("Translate Again cannot send {id} in {language}: a run sends only texts that are missing or marked as failed. A person who reads the language can write it in For Translators.", words);
  }
  return ctx.t("Translate Again cannot send {id} in {language}: the run leaves this text out. A person who reads the language can write it in For Translators.", words);
}

/** The one check id of a row (from the project check; rows offer "fine" only with exactly one). */
function firstCheck(ctx: TabContext, row: RowView): string {
  const data = projectData(ctx.check<ProjectCheck>("project"));
  const p = data?.problems.find((x) => x.id === row.id) as { checks?: string[] } | undefined;
  return p?.checks?.[0] || "";
}

/**
 * The one line of a run that did not succeed, for a run whose bar stepped aside (resultInTab): the tab says it once,
 * in the clicked card, with the log. Stopped by the person is a plain fact (neutral), never a red failure.
 */
function sayRunFailed(ctx: TabContext, outcome: RunOutcome, fallback: string): void {
  if (outcome.reason === "cancel") {
    setNotice(ctx, "neutral", ctx.t("Stopped. Press the same button to start again."));
    return;
  }
  // Style guide 7.11: the failure names its fix in the same line (the log beside it says the rest); a known cause
  // names its own fix instead, with its button beside the line (failureText).
  setNotice(ctx, "bad", failureText(outcome, (reason) => ctx.t("{reason} Press the same button to try again.", { reason }), fallback), false, outcome.log);
}

/** Keep in English: the whole text (english-only list) or one word (kept-word list), in the tool's copy of the settings. */
async function doKeep(ctx: TabContext, row: RowView, word: string | null): Promise<void> {
  const folder = ctx.project?.folder || "";
  const op = word ? "add-dnt" : "add-english-only";
  const value = word || row.key;
  // A word that is not in the row's English is not something this row offered.
  if (word && !row.words.includes(word)) {
    // The list the click came from is stale (the row's English changed): a new check redraws the row with its real words.
    setNotice(ctx, "bad", ctx.t("That word is not part of this text."), false, null, checkAgainFix(ctx));
    return;
  }
  const outcome = await ctx.run({ label: word ? ctx.t("Keeping {word} in English", { word }) : ctx.t("Keeping this text in English"),
    script: "translate", args: projconfArgs(folder, op, value), log: "onFailure",
    // Fix: a failure was said twice, on the run bar and on this tab's line, in the same card. The tab says the
    // result itself (style guide 7.14), so the run bar shows only progress.
    resultInTab: true });
  const applied = outcome.ok;
  if (!applied) {
    // The one line of the failure, with the log the run bar no longer offers.
    sayRunFailed(ctx, outcome, ctx.t("The setting could not be changed."));
    return;
  }
  // The text itself is the problem row: once it stays English it is no longer a problem.
  if (!word) {
    const mem = memoryOf(ctx);
    endRows(ctx, mem, [row.id], {}, [row.id]);
  }
  ctx.requestCheck("projconf", "keep in English");
  ctx.requestCheck("project", "keep in English");
  setResult(ctx, "ok", word
    ? ctx.t("{word} is now kept in English. It is not saved to the project yet.", { word })
    : ctx.t("This text now stays English. It is not saved to the project yet."),
  // A kept word is named by the sentence itself; a whole text is named beside it.
  { kind: "keep", op: word ? "remove-dnt" : "remove-english-only", value }, word ? "" : subjectOf(ctx, [row]));
}

/**
 * One projconf change for one row (Allow This Difference, Add to Glossary): the row shows a spinner,
 * then a green line in the row or turns red with the tool's reason. The tool's copy of the project
 * settings changes only, so no project approval is needed (Save to Project writes it later).
 */
async function projconfRow(ctx: TabContext, row: RowView, op: "add-parity-exception" | "add-identical-allowed" | "add-glossary",
  value: string, label: string, done: string): Promise<boolean> {
  const mem = memoryOf(ctx);
  delete mem.notes[row.id];
  startRows(ctx, mem, [row.id]);
  const outcome = await ctx.run({ label, script: "translate", args: projconfArgs(ctx.project?.folder || "", op, value), log: "onFailure",
    // The row says how it ended; the run bar repeated the reason (resultInTab).
    resultInTab: true });
  // The row stays on the list either way: the outcome belongs in it (the next check drops it if silenced).
  endRows(ctx, mem, [], outcome.ok ? {} : { [row.id]: outcome.summary || ctx.t("The setting could not be changed.") }, [row.id]);
  if (outcome.ok) {
    mem.notes[row.id] = done;
    // Same as Always Keep in English: Overview's settings and this list are read again.
    ctx.requestCheck("projconf", op);
    ctx.requestCheck("project", op);
  }
  ctx.refresh();
  return outcome.ok;
}

/**
 * Allow This Difference: a parity exception (catalog D4, the reason required, dated by the tool) or a
 * text allowed to match English (D5), scoped to the row's language. A row without the action, or a
 * parity row without a reason, is refused in the row before anything runs.
 */
async function doAllow(ctx: TabContext, row: RowView, reasonArg: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  // The screen offers the bar only on rows with a list; a forged op still gets a visible answer.
  if (!row.allow) {
    // The error names the way out: the For Translators tab's Edit and It's Fine buttons.
    mem.errors[row.id] = ctx.t("This difference cannot be allowed here. A person who reads the language can edit the text or mark it as fine in For Translators.");
    ctx.refresh();
    return;
  }
  if (row.allow === "parity") {
    const reason = oneLine(reasonArg);
    // The reason is the record of why the difference is fine (the tool refuses one without it).
    if (!reason) {
      mem.errors[row.id] = ctx.t("Type a short reason first, on one line.");
      ctx.refresh();
      return;
    }
    await projconfRow(ctx, row, "add-parity-exception", parityExceptionValue(row.key, row.locale, reason),
      ctx.t("Allowing this difference"), ctx.t("Difference allowed. Not saved to the project yet."));
    return;
  }
  await projconfRow(ctx, row, "add-identical-allowed", identicalAllowedValue(row.key, row.locale),
    ctx.t("Allowing this text to match English"), ctx.t("Allowed to match English. Not saved to the project yet."));
}

/**
 * Add to Glossary: the English term (editable) and the row language's translation (optional) into the
 * project's glossary (ruling O-S2: the project's settings file is its home; the tool keeps the copy
 * until Save to Project).
 */
async function doGlossary(ctx: TabContext, row: RowView, termArg: unknown, translationArg: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  const term = oneLine(termArg);
  // The term is required; the tool refuses an empty one.
  if (!term) {
    mem.errors[row.id] = ctx.t("Type the English term first, on one line.");
    ctx.refresh();
    return;
  }
  // An empty translation is left out (the term alone is still a glossary entry); a multi-line one is refused.
  const typed = typeof translationArg === "string" ? translationArg.trim() : "";
  const translation = typed ? oneLine(typed) : null;
  if (typed && !translation) {
    mem.errors[row.id] = ctx.t("The translation must be one short line.");
    ctx.refresh();
    return;
  }
  await projconfRow(ctx, row, "add-glossary", glossaryValue(term, row.locale, translation),
    ctx.t("Adding {term} to the glossary", { term }), ctx.t("Added to the glossary. Not saved to the project yet."));
}

/**
 * Translate Again, after its confirm click: one model run for exactly the held text of the row. The click is the
 * owner go-ahead for this one run (ownerGo); a call that is not the click starts nothing. The run bar shows the
 * run; the row's notice says how it ended. A text that is written leaves the list with the next check (the run
 * writes the project, so the project check and the run plan after it are read again); one that is held again stays.
 */
async function doRetry(ctx: TabContext, row: RowView): Promise<void> {
  // The go-ahead belongs to a person: only the confirm click runs a model.
  if (!ctx.clicked) {
    // A redraw alone read as a dead button.
    setNotice(ctx, "neutral", ctx.t("Nothing was started: that button was out of date. The list is updated."));
    return;
  }
  // repeat "confirm": if Ollama is not running, Run Again starts exactly the run this click confirmed.
  // writesLocales "args": the run names its one language (--locale), so only that language's row shows it running.
  const outcome = await ctx.run({ label: ctx.t("Translating {id} again", { id: row.key }), script: "translate",
    args: retryArgs(projectArg(ctx), row), ownerGo: true, repeat: "confirm", writesProject: true, writesLocales: "args",
    // W6: a refused model run is said on this tab's own line, with Show It, not on the run bar as well.
    log: "always", ownRefusal: true });
  // W6: another model run goes. Nothing is wrong, the text waits for it: attention, with Show It to that run.
  if (outcome.cause?.code === "model_busy") {
    const fix = screenFix(outcome.cause.action, ctx, ctx.anchor ?? null);
    setNotice(ctx, "warn", outcome.summary, false, null, fix);
    return;
  }
  // The owner's own pause is shown by the paused run bar with Resume; no line here calls it a failure.
  if (outcome.reason === "paused") {
    ctx.refresh();
    return;
  }
  if (!outcome.ok) {
    setNotice(ctx, "bad", outcome.message || outcome.summary);
    return;
  }
  // Fix (review): a run that ended well but wrote nothing said "Sent once more" as if the text were fixed. The
  // run's own cause says why nothing was written; each warning names its fix (style guide 7.11).
  const cause = outcome.cause;
  if (cause?.code === "all_held") {
    // The checks held the new text back again: the row's Edit button is the fix that is left.
    setNotice(ctx, "warn", ctx.t("Not written: the checks held the new text back again. Write it by hand in For Translators."),
      false, null, openTabFix("translators", ctx.t("Open For Translators")));
    return;
  }
  if (cause) {
    // Any other reason (writes refused, nothing to send): the cause's own words and fix.
    // The cause's own button (Open Review, Open Problems...) comes with its words, so the warning is never a dead end.
    setNotice(ctx, "warn", `${cause.line} ${cause.fix}`, false, null, undefined, cause.action);
    return;
  }
  setNotice(ctx, "ok", ctx.t("Sent once more. The list updates after the next check."));
}

/** Undo one standing change: the line the click is on names it (without a name, the newest one). */
async function doUndo(ctx: TabContext, id: unknown): Promise<void> {
  // The labels' run, then one run per row: Stop on any of them starts no further undo (steps.ts). A row
  // skipped that way is not undone and stays on the line.
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  const entry = typeof id === "string" ? mem.undos.find((e) => e.id === id) : mem.undos[mem.undos.length - 1];
  if (!entry) {
    // A plain fact with nothing to fix: neutral, never a warning (UI rule: no warning without its fix).
    setNotice(ctx, "neutral", ctx.t("There is nothing to undo."));
    return;
  }
  // A second click while this Undo runs only redraws: the same change is not taken back twice.
  if (entry.busy) {
    ctx.refresh();
    return;
  }
  entry.busy = true;
  clearNotice(mem);
  ctx.refresh();
  try {
    // Fix All's step 1: the model's later writes go back first (takeBackModelSteps says why).
    if (mem.fixAllUndos?.includes(entry.id) && !await takeBackModelSteps(ctx)) {
      keepUndo(ctx, entry, "bad", ctx.t("The model's changes could not be taken back. The Fix All card says why. Clear that, then press Undo again."));
      return;
    }
    await runEntry(ctx, entry);
  } finally {
    // Whatever happened, a line that is still there takes a click again.
    if (entry.busy) {
      delete entry.busy;
      ctx.refresh();
    }
  }
}

/**
 * Fix N Problems, the one primary button: only rule-based fixes, never a model. In order: texts fixed by rule, unused
 * texts removed from the language files, bad saved translations removed, then the project-file fixes. Each step keeps its
 * own backup; the Undo line of every step is folded into ONE Undo here, so one click gives one result and one Undo. A step
 * that stops (refused, failed, Stop) leaves its own line on its rows and the steps after it still run, except after Stop.
 * The project check and the issue record read themselves again at the end, so what is gone closes in the History filter.
 */
async function doFixProblems(ctx: TabContext, only: string | null = null): Promise<number> {
  // One action: Stop ends the steps that follow (steps.ts).
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  const now = problemsState(ctx);
  // Finish for one language touches that language's rows only.
  const shown = now.rows.filter((r) => !r.known && (!only || r.locale === only));
  const rules = splitFixes(shown).byRule;
  const unused = shown.filter((r) => r.actions.includes("removeUnused"));
  // Repeated or runaway texts with no rule fix: back to English, marked for the next run (one more step, same Undo).
  const reverts = repeatRevertRows(shown);
  // The saved bad translations and the project file fixes belong to no one language: only a whole-project run does them.
  const badFound = only ? 0 : now.bad?.found || 0;
  const startUndos = mem.undos.length;
  const done = { rules: 0, unused: 0, bad: 0, files: 0, reverts: 0 };
  // What a step reported as not done, kept so the one result line still says it (a warning names its fix: the rows).
  const said: string[] = [];
  const keepSaid = (): void => {
    if (mem.notice && (mem.notice.tone === "warn" || mem.notice.tone === "bad")) {
      said.push(mem.notice.text);
    }
    clearNotice(mem);
  };
  clearNotice(mem);
  if (rules.length) {
    // Rows written leave the list at once (mem.gone), so the growth of that list is the count written.
    const before = mem.gone.length;
    await doFix(ctx, rules);
    done.rules = Math.max(0, mem.gone.length - before);
    keepSaid();
  }
  if (reverts.length && !stoppedIn(ctx)) {
    const before = mem.gone.length;
    await doRevert(ctx, reverts, true);
    done.reverts = Math.max(0, mem.gone.length - before);
    keepSaid();
  }
  if (unused.length && !stoppedIn(ctx)) {
    const before = mem.gone.length;
    await confirmed(ctx, { kind: "removeUnused", rows: unused });
    done.unused = Math.max(0, mem.gone.length - before);
    keepSaid();
  }
  if (badFound && !stoppedIn(ctx)) {
    await handle("forgetBad", undefined, ctx);
    // The purge leaves an Undo entry only when it removed something; that is the count it removed.
    done.bad = mem.undos.slice(startUndos).some((e) => e.undo.kind === "bad") ? badFound : 0;
    keepSaid();
  }
  let filesRun: string | null = null;
  if (!only && !stoppedIn(ctx)) {
    const out = await fixProjectFiles(historyCtx(ctx));
    done.files = out.applied;
    filesRun = out.run;
    if (out.refused) {
      said.push(out.refused);
    }
  }
  // The steps' own Undo lines become the parts of one Undo; the project files' backup run joins them.
  const parts: Undo[] = mem.undos.splice(startUndos).map((e) => e.undo);
  if (filesRun) {
    parts.push({ kind: "fix", run: filesRun, ids: [], locales: [] });
  }
  const total = done.rules + done.unused + done.bad + done.files + done.reverts;
  // Every row the project check lists again after this is a problem still open: the check below says how many.
  ctx.requestCheck("project", "fix problems");
  ctx.requestCheck("repairs", "fix problems");
  ctx.requestCheck("issues", "fix problems");
  if (!parts.length && !total) {
    setNotice(ctx, said.length ? "warn" : "neutral", said.length ? said.join(" ")
      : ctx.t("Nothing was changed. These texts no longer need a rule fix."));
    return 0;
  }
  const line = ctx.t("Fixed {total} problems: {rules} texts by rule, {reverts} repeated or runaway texts back to English and marked for the next run, {unused} unused texts removed, {bad} bad saved translations removed, {files} project file fixes. A backup is kept, and Undo takes all of it back.",
    { total, rules: done.rules, reverts: done.reverts, unused: done.unused, bad: done.bad, files: done.files });
  setResult(ctx, said.length ? "warn" : "ok", said.length ? `${line} ${said.join(" ")}` : line, parts.length ? { kind: "all", parts } : null);
  return total;
}

/**
 * Undo of Fix N Problems: every step's Undo, newest first. Each part runs through the same code as its own Undo line
 * (a temporary entry stands in for it). A part that does not go through stays, with what is older than it, as the
 * Undo of this line, and its reason is shown here, so one click never half-undoes without saying so.
 */
async function undoAll(ctx: TabContext, entry: UndoEntry, undo: Extract<Undo, { kind: "all" }>): Promise<void> {
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  for (let i = undo.parts.length - 1; i >= 0; i -= 1) {
    const part: UndoEntry = { id: `${entry.id}-part`, undo: undo.parts[i], tone: "ok", text: "", subject: "", title: "", anchor: entry.anchor };
    mem.undos.push(part);
    await runEntry(ctx, part);
    // Still standing: its Undo did not finish (it kept itself offered with the reason).
    if (mem.undos.includes(part)) {
      mem.undos = mem.undos.filter((e) => e !== part);
      entry.undo = { kind: "all", parts: [...undo.parts.slice(0, i), part.undo] };
      keepUndo(ctx, entry, part.tone, part.text);
      if (part.logRef) {
        entry.logRef = part.logRef;
      }
      return;
    }
  }
  endUndo(ctx, entry, "ok", ctx.t("Undone: every change of that fix is back as it was."));
}

/** The runs of one Undo, and what becomes of its line. */
async function runEntry(ctx: TabContext, entry: UndoEntry): Promise<void> {
  // The same one action as doUndo's (stepped keeps its context), stated here since the runs are here.
  ctx = stepped(ctx);
  const undo = entry.undo;
  // Fix N Problems: one Undo over every step's Undo.
  if (undo.kind === "all") {
    await undoAll(ctx, entry, undo);
    return;
  }
  // A Fix run is undone by one restore of that run (R-P13).
  if (undo.kind === "fix") {
    await undoFix(ctx, entry, undo);
    return;
  }
  if (undo.kind === "bad") {
    await undoBad(ctx, entry, undo.id);
    return;
  }
  // Retranslate's marking: taken back by its action id; a refusal for good (the text changed since) ends the Undo with its reason.
  if (undo.kind === "queue") {
    const outcome = await ctx.run({ label: ctx.t("Undoing"), script: "translate", args: levelsUndoArgs(projectArg(ctx), undo.actionId),
      writesProject: true, writesLocales: [], log: "onFailure", resultInTab: true });
    const doc = record(outcome.json);
    if (outcome.ok && doc.ok !== false) {
      endUndo(ctx, entry, "ok", ctx.t("Undone: the texts are no longer marked for the next run."));
    } else if (typeof doc.refused_reason === "string") {
      endUndo(ctx, entry, "neutral", typeof doc.reason === "string" && doc.reason ? doc.reason : ctx.t("The marking was already undone or the texts changed since."));
    } else {
      keepUndo(ctx, entry, "bad", refusal(ctx, outcome), outcome.log);
    }
    return;
  }
  if (undo.kind === "files") {
    await undoFiles(ctx, entry, undo);
    return;
  }
  if (undo.kind === "keep") {
    const outcome = await ctx.run({ label: ctx.t("Undoing"), script: "translate",
      args: projconfArgs(ctx.project?.folder || "", undo.op, undo.value), log: "onFailure",
      // The Undo line says how it ended (done or the reason); the run bar repeated it (resultInTab).
      resultInTab: true });
    ctx.requestCheck("projconf", "undo");
    ctx.requestCheck("project", "undo");
    // A failed Undo keeps its button for another try, with the tool's reason.
    if (outcome.ok) {
      endUndo(ctx, entry, "ok", ctx.t("Undone."));
    } else {
      keepUndo(ctx, entry, "bad", refusal(ctx, outcome), outcome.log);
    }
    return;
  }
  // Every part is named first, so the summary after Stop lists the parts never reached (steps.ts).
  const names = rowItems(ctx, undo.rows.map(({ row }) => row));
  plan(ctx, [...(undo.labels?.length ? [labelsItem(ctx)] : []), ...names.values()]);
  let failed = 0;
  let log: string | null = null;
  // What is still not undone, kept for the next Undo (the labels as one part, then each row).
  let labelsLeft: LabelItem[] = [];
  const rowsLeft: typeof undo.rows = [];
  // Dismissed short labels (and outdated texts) come back with one run per check.
  const byCheck = new Map<string, LabelItem[]>();
  for (const item of undo.labels ?? []) {
    const check = item.check || OWN_CHECK_KINDS[LABEL_KIND];
    byCheck.set(check, [...(byCheck.get(check) ?? []), item]);
  }
  for (const [check, items] of byCheck) {
    const file = problemsFiles.writeTemp(JSON.stringify(items.map(({ resource, key, locale }) => ({ resource, key, locale }))));
    try {
      const outcome = await ctx.run({ label: ctx.t("Undoing"), script: "translate",
        args: restoreLabelArgs(projectArg(ctx), file, check), log: "onFailure", item: labelsItem(ctx),
        // findings unaccept only removes the dismissal records: no translation file changes (review fix).
        writesProject: true, writesLocales: [] });
      failed += outcome.ok ? 0 : items.length;
      labelsLeft = outcome.ok ? labelsLeft : [...labelsLeft, ...items];
      log = outcome.ok ? log : outcome.log;
    } finally {
      problemsFiles.removeTemp(file);
    }
  }
  for (const { row, check } of undo.rows) {
    // set --unaccept-finding removes the "It's fine" record only (hub/cli/set.py _unaccept): no translation
    // file changes, so no language row reads as being written (review fix).
    const outcome = await ctx.run({ label: ctx.t("Undoing"), script: "translate", args: unacceptArgs(projectArg(ctx), row, check),
      writesProject: true, writesLocales: [], log: "onFailure", item: names.get(row.id) });
    failed += outcome.ok ? 0 : 1;
    if (!outcome.ok) {
      rowsLeft.push({ row, check });
      log = outcome.log || log;
    }
  }
  // Only the parts not undone are run by the next click.
  entry.undo = { kind: "fine", rows: rowsLeft, labels: labelsLeft };
  // Fix (review): after a Stop the summary said to press the same button again, but Undo had forgotten what it
  // was undoing, so the rest could not be undone. The parts not undone stay the Undo, and the card's line
  // offers it; the run bar gives the counts only (one instruction, beside its button). "Not undone: N. The log
  // says why." would repeat the Stop and point at a log that has no reason in it.
  if (stoppedIn(ctx)) {
    nextStep(ctx, "");
    keepUndo(ctx, entry, "neutral", ctx.t("The rest can still be undone."));
    return;
  }
  // The undone rows come back with the project check the run service starts after each write.
  if (failed) {
    keepUndo(ctx, entry, "bad", ctx.t("Not undone: {count}. The log says why.", { count: failed }), log);
    return;
  }
  endUndo(ctx, entry, "ok", ctx.t("Undone."));
}

/**
 * Records the Undo of a removal run that ended without an answer the screen could use (stopped, failed, or an
 * unreadable answer). The tool prints the run's id before its first write; the run's log holds it. Returns the run
 * id when the tool recorded its Undo (which only works once a value was written and its backup exists), else null.
 */
async function recordCutOff(ctx: TabContext, outcome: RunOutcome): Promise<string | null> {
  let text = "";
  try {
    // The log is the only place the id is kept; a log that cannot be read leaves nothing to record.
    text = outcome.log ? fs.readFileSync(outcome.log, "utf8") : "";
  } catch {
    return null;
  }
  const run = runStartedIn(text);
  if (!run) {
    return null;
  }
  // The plain context, as the stopped-import look uses: after Stop every run of the action's own context is skipped,
  // yet this one writes only the backup's record (never the project), and a stopped removal needs it for its Undo.
  const recorded = await unstepped(ctx).run({ label: ctx.t("Recording Undo for the removal"), script: "translate",
    args: recordRunArgs(projectArg(ctx), run), log: "onFailure" });
  return recorded.ok ? recordedRun(recorded.json) : null;
}

/**
 * The line of a Remove Unused Text whose answer said nothing was written (review item 4): the project's changes are
 * not allowed, so the tool only made a change set. Style guide 7.11: the line carries its fix. Allow Changes on this
 * line when the screen knows changes are not allowed; a read-only project is neutral information (nothing can allow
 * it); otherwise (the Review check has not caught up) the line says where the switch is.
 */
function notWrittenNotice(ctx: TabContext): void {
  const state = approvalState(ctx);
  const nothing = ctx.t("Nothing was removed: Saropa Translate may not change this project yet.");
  if (state === "read_only") {
    setNotice(ctx, "neutral", approvalRefusal(ctx, state));
  } else if (state === "needed") {
    setNotice(ctx, "warn", `${nothing} ${approvalRefusal(ctx, state, "here")}`, true);
  } else {
    setNotice(ctx, "warn", `${nothing} ${approvalRefusal(ctx, "needed")}`);
  }
}

/**
 * A refused text's row line (review item 1): what stopped the removal and what clears it (style guide 7.11). A locked
 * translation is unlocked on Review; any other refusal is cleared by deleting that entry by hand.
 */
function refusedUnusedLine(ctx: TabContext, item: RefusedItem, language: string): string {
  if (item.codes.includes("blocked")) {
    return ctx.t("Not removed: its {language} translation is locked. Unlock it on [Review](tab:review), then remove it again.", { language });
  }
  return ctx.t("Not removed from {path}: {reason}. Delete its entry from that file by hand.", { path: item.path, reason: item.reason });
}

/**
 * The rows a Remove Unused Text click removes: those its button named (`removeUnusedAt`) that its token was issued
 * for and that are still removable now. Null when none is left or changes are not allowed; the tab then says so, so
 * the click is never without an outcome.
 */
function clickedUnusedRows(ctx: TabContext, tokenIds: readonly string[]): RowView[] | null {
  const mem = memoryOf(ctx);
  // Used up by this click: a later click names its own rows.
  const named = mem.unusedAt || [];
  mem.unusedAt = null;
  if (writeBlocked(ctx)) {
    return null;
  }
  // Both lists: the button cannot widen what the extension offered, and the token cannot remove rows not clicked.
  const ids = named.filter((id) => tokenIds.includes(id));
  const rows = rowsOf(ctx, { ids }).filter((r) => r.actions.includes("removeUnused"));
  if (!rows.length) {
    // The list changed between the redraw and the click: nothing was removed, and the line says what to do.
    // A new check redraws the list; the button names that fix instead of leaving "press the button again" to guess.
    setNotice(ctx, "warn", ctx.t("The list changed before the click, so nothing was removed. Check again for the new list."), false, null, checkAgainFix(ctx));
    return null;
  }
  return rows;
}

/**
 * Accept as Is on a held row (`set --accept-held`): the answer the run held back for using the same words for one item
 * as for many is written unchanged, on this one click (style guide 7.3: a backup, then Undo, no question). In a
 * language whose words for 1 rightly match other (Bengali) that answer is right, and Write by Hand would only make the
 * person save it unread. The row shows its progress while it runs and leaves the list when written; the result line
 * offers Undo (the owner's own write is protected, so Undo includes it). A refusal (no held answer any more, the
 * English or the text changed since) turns the row red with the tool's line, which names the fix (Edit or Translate
 * Again).
 */
async function acceptHeld(ctx: TabContext, row: RowView): Promise<void> {
  // One action: the write and the known-problems tidy after it share one Stop (steps.ts).
  ctx = stepped(ctx);
  // The backup run the write names (set.v1 backup_run): Undo of exactly this text (plan 6b and 9.8).
  let run: string | null = null;
  // True when the tool refused the write (not a Stop): the held list is then read again (below).
  let refused = false;
  // A new click: an older carried refusal is about an earlier try, so it goes.
  memoryOf(ctx).heldRefused = null;
  const written = await eachRow(ctx, [row], () => ctx.t("Saving the held answer"),
    (r) => acceptHeldArgs(projectArg(ctx), r), "always",
    (_row, outcome) => { run = outcome.ok ? backupRunOf(outcome.json) : null; refused = !outcome.ok && outcome.reason !== "cancel"; });
  // Refused or stopped: the row already says why (eachRow), so nothing more is said here.
  if (!written.length) {
    // Fix (review): a refusal for a newer answer or a changed text told the person to look at the text now, but the
    // card still showed the answer and text it was built from. The held list is read again (no model runs), so the
    // card shows what the tool holds now beside the refusal line.
    if (refused) {
      // Fix (second harden pass, item 3): kept so the line outlives the row if the re-read drops it (heldRefusalNotice).
      const mem = memoryOf(ctx);
      mem.heldRefused = { id: row.id, text: mem.errors[row.id] || ctx.t("The write was refused."),
        resource: row.resource, key: row.key, locale: row.locale, at: ctx.check("flutter")?.at ?? null,
        ...(ctx.anchor ? { anchor: ctx.anchor } : {}) };
      ctx.requestCheck("flutter", "held answer refused");
    }
    return;
  }
  // After Stop the tidy's run is skipped by the stepped context.
  await shrinkKnown(ctx);
  if (run) {
    setResult(ctx, "ok", ctx.t("Answer saved as it is. A backup is kept."),
      { kind: "fix", run, ids: written, locales: [row.locale], includeProtected: true, what: "write" }, subjectOf(ctx, [row]));
    return;
  }
  // The file already held the answer: no bytes changed, so there is nothing to undo; the line says so plainly.
  setNotice(ctx, "neutral", ctx.t("The text already holds this answer. Nothing changed."));
}

/** The confirmed actions. */
async function confirmed(ctx: TabContext, data: Pending): Promise<void> {
  // Each confirmed action is one action: its writes and the known-problems tidy after them share one Stop (steps.ts).
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  switch (data.kind) {
    case "fixEverything":
      // The click is the go-ahead for the model: a call that is not the click starts nothing.
      if (!ctx.clicked) {
        setNotice(ctx, "neutral", ctx.t("Nothing was started: that button was out of date. The list is updated."));
        return;
      }
      try {
        await fixEverything(ctx, projectArg(ctx), fixAllDeps(ctx));
      } finally {
        await runDeferredReads(unstepped(ctx));
      }
      return;
    case "fixProblems":
      await doFixProblems(ctx);
      return;
    case "edit": {
      // The backup run the write names (set.v1 backup_run): Undo of exactly this text (plan 6b and 9.8).
      let run: string | null = null;
      const written = await eachRow(ctx, [data.row], () => ctx.t("Writing the new text"),
        (row) => setValueArgs(projectArg(ctx), row, data.value), "always",
        (_row, outcome) => { run = outcome.ok ? backupRunOf(outcome.json) : null; });
      // After Stop the tidy's run is skipped by the stepped context.
      if (written.length) {
        await shrinkKnown(ctx);
      }
      // The text is written with a backup: the result line offers Undo (the person's own text is protected by
      // the write, so Undo includes it). No backup run (the same text again) leaves nothing to take back.
      if (written.length && run) {
        setResult(ctx, "ok", ctx.t("Text written. A backup is kept."),
          { kind: "fix", run, ids: written, locales: [data.row.locale], includeProtected: true, what: "write" }, subjectOf(ctx, [data.row]));
      }
      return;
    }
    case "remove": {
      // The backup run of each row's write (set.v1 backup_run), in order: Undo restores them (plan 9.8).
      const runs: string[] = [];
      const written = await eachRow(ctx, data.rows,
        (i) => ctx.t("Removing {done} of {total}", { done: i + 1, total: data.rows.length }),
        (row) => removeArgs(projectArg(ctx), row, REMOVE_REASON), "always",
        (_row, outcome) => {
          const run = outcome.ok ? backupRunOf(outcome.json) : null;
          if (run) {
            runs.push(run);
          }
        });
      // After Stop the tidy's run is skipped by the stepped context.
      if (written.length) {
        await shrinkKnown(ctx);
        const rows = data.rows.filter((r) => written.includes(r.id));
        // Fix (item 21): the rows left the list with no line saying what happened; one plain result line now says
        // how many translations were removed and that a backup is kept. Plan 9.8: the line offers Undo (no
        // backup run, from an older tool, offers none).
        setResult(ctx, "ok", written.length === 1 ? ctx.t("1 translation removed. A backup is kept.")
          : ctx.t("{count} translations removed. A backup is kept.", { count: written.length }),
        // `what`: the Undo result says translations were put back, not "Fixes undone".
        runs.length ? { kind: "fix", run: runs[runs.length - 1], ids: rows.map((r) => r.id), locales: localesOf(rows),
          what: "remove", ...(runs.length > 1 ? { runs } : {}) } : null, subjectOf(ctx, rows));
      }
      return;
    }
    case "removeUnused": {
      // One removal for every picked text, across English files (review finding 2): a run per English file kept a
      // language entry two picked texts of two files share, each run keeping it for the other, so it never went.
      // The tool never writes English (keyscan/remove.py lists every source file for a hand edit), so the result
      // line says to delete the English lines by hand.
      const rows = data.rows;
      const ids = rows.map((r) => r.id);
      // Review items 3 and 6: the texts travel as one JSON list on stdin, never one argument each, so any number of
      // texts fits and an ID starting with "-" is never read as an option.
      const stdin = unusedItemsText(rows.map((r) => ({ resource: r.resource, key: r.key })));
      // The English language code: the removal preview lists the English file too, but it is never written.
      const sourceLocale = projectData(ctx.check<ProjectCheck>("project"))?.source?.locale || "en";
      startRows(ctx, mem, ids);
      // Hardening: every language was marked as written. The tool's preview (read only) names each file the
      // removal changes with its language, so only those are marked; an unreadable preview marks every one.
      const preview = await ctx.run({ label: ctx.t("Checking which files change: {count}", { count: rows.length }), script: "translate",
        args: removeUnusedPreviewArgs(projectArg(ctx)), stdin, log: "onFailure" });
      const previewed = preview.ok ? removalLocales(preview.json) : null;
      // The English file is in the preview but never written, so it is not declared as written either.
      const targets = previewed ? previewed.filter((l) => l !== sourceLocale) : null;
      // The document the result line is read from: the removal's own answer, or the preview when no removal ran.
      // Review finding 9: caveats were gathered from every preview and appended to any result, even for a failed
      // or stopped removal; now they come only from the outcome they describe.
      let doc: unknown;
      // Row ids whose translations left a file, and refused rows with their line (review item 1).
      let goneIds = new Set<string>();
      const refusedLines: Record<string, string> = {};
      let run: string | null = null;
      // The removal's own log, for the result lines that point to it (Open Log shows the backup folder).
      let removalLog: string | null = null;
      let writesLocales: string[] | "all" = "all";
      if (targets && !targets.length) {
        // Fix: after a removal the text is still in English, so the next check lists it again with Remove. A
        // second press wrote nothing yet said "1 unused text removed". When the preview shows no translation file
        // to change, nothing runs and the rows end without being hidden; the line below says what to do.
        doc = preview.json;
      } else {
        writesLocales = targets ?? "all";
        const outcome = await ctx.run({ label: ctx.t("Removing unused texts: {count}", { count: rows.length }), script: "translate",
          args: removeUnusedArgs(projectArg(ctx)), stdin, log: "always", writesProject: true, writesLocales });
        doc = outcome.json;
        removalLog = outcome.log;
        const written = removalWritten(doc);
        // A failed removal turns its rows red with the reason; a stopped or skipped one ends them without an error
        // (the run bar says Stop). Neither adds a result line. Fix (review item 1): a run that exits 1 because one
        // value was refused still wrote the others, and its answer says so (written true): it is read below, so only
        // the refused rows turn red and the removed ones get their count and Undo.
        if (!outcome.ok && written !== true) {
          // Fix (keyscan_undo gap a): a removal that was stopped, or failed, after writing some values gives no answer,
          // so the rows turned red or went quiet with nothing said about what was deleted. The run it printed before
          // its first write has a backup once a value was written; its Undo is recorded now and offered in a line.
          const cutOff = written === null ? await recordCutOff(ctx, outcome) : null;
          if (cutOff) {
            endRows(ctx, mem, [], {}, ids);
            setResult(ctx, "warn", ctx.t("The removal stopped before it finished, so some texts may have been removed from the language files. Undo puts every language file back as it was. Click Refresh at the top of this screen to see what is left."),
              { kind: "files", run: cutOff, what: "unused", ids: [], locales: writesLocales }, "", outcome.log);
            return;
          }
          endRows(ctx, mem, [], outcome.reason === "cancel" ? {} : Object.fromEntries(ids.map((id) => [id, refusal(ctx, outcome)])), ids);
          ctx.refresh();
          return;
        }
        // Fix (review item 4): a project whose changes are not allowed gets a change set and nothing is written, yet
        // the answer exited OK and the screen said the texts were removed. The rows stay, and the line says why
        // with its fix (style guide 7.11).
        if (written === false) {
          endRows(ctx, mem, [], {}, ids);
          notWrittenNotice(ctx);
          return;
        }
        // Safety: an answer that does not say it wrote (no document on stdout) was read as "every text removed", so
        // rows left the list for a removal nobody confirmed. Every tool that reads --items says `written`; without it
        // nothing is claimed: the rows stay and the line says how to see what changed.
        if (written === null) {
          endRows(ctx, mem, [], {}, ids);
          // Fix (keyscan_undo gap c): the unreadable answer used to leave anything deleted without an Undo. The run
          // id in the log gets its Undo recorded; without one the line still says to Refresh.
          const cutOff = await recordCutOff(ctx, outcome);
          if (cutOff) {
            setResult(ctx, "warn", ctx.t("The removal finished, but its answer could not be read, so some texts may have been removed from the language files. Undo puts every language file back as it was. Click Refresh at the top of this screen to see what is left."),
              { kind: "files", run: cutOff, what: "unused", ids: [], locales: writesLocales }, "", outcome.log);
          } else {
            setNotice(ctx, "warn", ctx.t("The removal finished, but its answer could not be read. Check again to see what is left."),
              false, outcome.log, checkAgainFix(ctx));
          }
          return;
        }
        run = backupRunOf(doc);
        // Review item 2: rows are matched by English file and ID together; a tool that names bare IDs only (before
        // removed_items) is matched by ID.
        const named = removedItems(doc);
        const namedKeys = named ? [] : removedKeys(doc) ?? [];
        const goneKeys = new Set((named ?? []).map(unusedItemKey));
        goneIds = new Set(rows.filter((r) => (named ? goneKeys.has(unusedItemKey(r)) : namedKeys.includes(r.key))).map((r) => r.id));
        // Review item 1: a refused text stays listed in red with what stopped it and what to do; it is not counted
        // as removed, even when another of its translations did go (the Undo below still covers that file).
        const languages = new Map(problemsState(ctx).languages.map((l) => [l.locale, l.name]));
        for (const item of refusedItems(doc)) {
          for (const r of rows.filter((x) => unusedItemKey(x) === unusedItemKey(item) && !refusedLines[x.id])) {
            refusedLines[r.id] = refusedUnusedLine(ctx, item, languages.get(item.locale) || item.locale);
            goneIds.delete(r.id);
          }
        }
        // Hardening: the run-end check put values back (a file changed while the removal wrote it). Which rows that
        // touched cannot be told, so none is hidden; the line asks for a new check, and Undo still has the backup.
        if (removalPutBack(doc).length) {
          endRows(ctx, mem, [], refusedLines, ids);
          setResult(ctx, "warn", ctx.t("A language file changed while the texts were removed, so some values were put back. Click Refresh at the top of this screen to see what is left."),
            run ? { kind: "files", run, what: "unused", ids: [], locales: writesLocales } : null);
          return;
        }
      }
      // Review finding 5: only texts whose translations left a file leave the list, count and go into Undo; a
      // text whose translations were all kept for other texts, or had none left, stays listed.
      const removedRows = rows.filter((r) => goneIds.has(r.id));
      const refusedRows = rows.filter((r) => refusedLines[r.id]);
      const named = keptItems(doc);
      const keptSet = new Set(named ? named.map(unusedItemKey) : keptKeys(doc));
      const keptOf = (r: RowView) => keptSet.has(named ? unusedItemKey(r) : r.key);
      const notRemoved = rows.filter((r) => !goneIds.has(r.id) && !refusedLines[r.id]);
      const kept = notRemoved.filter(keptOf);
      endRows(ctx, mem, removedRows.map((r) => r.id), refusedLines, ids);
      ctx.refresh();
      // Said in the same line, never a second warning (style guide 7.11): where a resource was not scanned, what to
      // look at before deleting the English line; and which translations stay because other texts still need them.
      // Plain words (guide 3.3): the line says what was not checked and what to search for, without internal terms.
      const unchecked = uncheckedResources(doc);
      // Fix (keyscan_undo gaps a and b): a removal that stopped early says so, and one whose Undo could not be
      // recorded says that instead of "A backup is kept." (Open Log shows the folder holding the files as they were).
      const stopped = removalInterrupted(doc)
        ? " " + ctx.t("The removal stopped early, so some texts were left. Remove them again.") : "";
      const noUndo = removalWithoutUndo(doc);
      const caveat = stopped + (unchecked.length
        ? " " + ctx.t("The code of {names} was not checked for unused texts. Search it for each text's ID before deleting its English line.",
          { names: unchecked.join(", ") })
        : "")
        + keptTranslations(doc).map(({ text, ids: needers }) => " " + ctx.t("The translation of \"{text}\" stays in the language files: other texts still need it ({ids}).",
          { text, ids: needers.join(", ") })).join("");
      // Review item 1: refused rows are red with their own line; the result line counts them once and points there.
      const refusedLine = !refusedRows.length ? ""
        : " " + (refusedRows.length === 1 ? ctx.t("{id} was not removed; its row says why.", { id: refusedRows[0].key })
          : ctx.t("{count} texts were not removed; their rows say why.", { count: refusedRows.length }));
      // A tone that does not hide a refusal behind a green line.
      const tone = refusedRows.length ? "warn" : "ok";
      if (removedRows.length) {
        // Texts that had no translation left to remove, beside removed ones: said briefly, since the line already
        // asks for the English lines to be deleted by hand.
        const left = notRemoved.filter((r) => !keptOf(r));
        const leftLine = !left.length ? ""
          : " " + (left.length === 1 ? ctx.t("{id} had no translation left to remove.", { id: left[0].key })
            : ctx.t("{count} other texts had no translation left to remove.", { count: left.length }));
        // Fix (item 21): one plain result line says how many unused texts were removed and that a backup is kept.
        // Plan 9.8: the removal runs on one click, so the line offers Undo, which puts the language files back byte
        // for byte. A removal from an older tool that names no backup run offers none.
        const removedIds = removedRows.map((r) => r.id);
        // Fix (keyscan_undo gap b): without a recorded Undo the line no longer says only "A backup is kept."; it says
        // Undo is not available and where the files as they were are (the log names the folder).
        const gone = noUndo
          ? (removedRows.length === 1
            ? ctx.t("1 unused text removed from the language files. Undo is not available; Open Log shows the folder with the files as they were. Delete it from the English file by hand.")
            : ctx.t("{count} unused texts removed from the language files. Undo is not available; Open Log shows the folder with the files as they were. Delete them from the English file by hand.", { count: removedRows.length }))
          : (removedRows.length === 1
            ? ctx.t("1 unused text removed from the language files. A backup is kept. Delete it from the English file by hand.")
            : ctx.t("{count} unused texts removed from the language files. A backup is kept. Delete them from the English file by hand.", { count: removedRows.length }));
        setResult(ctx, noUndo ? "warn" : tone, gone + refusedLine + leftLine + caveat,
        run ? { kind: "files", run, what: "unused", ids: removedIds, locales: writesLocales } : null, subjectOf(ctx, removedRows),
        run ? null : removalLog);
      } else if (run || removedCount(doc) > 0) {
        // Safety (review item 1): every written text also had a refused translation, so no row is counted as removed,
        // yet a file was changed. The change is said, and its Undo offered when the tool recorded one: nothing
        // deleted is passed over in silence.
        setResult(ctx, "warn", (noUndo
          ? ctx.t("Some translations of these texts were removed from the language files. Undo is not available; Open Log shows the folder with the files as they were.")
          : ctx.t("Some translations of these texts were removed from the language files. A backup is kept.")) + refusedLine + caveat,
        run ? { kind: "files", run, what: "unused", ids: [], locales: writesLocales } : null, "", run ? null : removalLog);
      } else if (refusedRows.length) {
        // Nothing was written: each refused row says why and what to do; this line only points there.
        setNotice(ctx, "warn", refusedLine.trim() + caveat);
      } else if (kept.length) {
        // Review finding 1: a text whose every translation is kept for other texts was told it had none left. Nothing
        // was removed, so this is a warning whose fix is the hand edit (style guide 7.11); the caveat says why.
        setNotice(ctx, "warn", (notRemoved.length === 1
          ? ctx.t("{id} was not removed from the language files. Delete it from the English file by hand.", { id: notRemoved[0].key })
          : ctx.t("These {count} texts were not removed from the language files. Delete them from the English file by hand.", { count: notRemoved.length }))
          + caveat);
      } else if (notRemoved.length) {
        // Nothing removed because only English still holds these texts: a warning whose fix is the hand edit
        // (UI style guide 7.11), never a false "removed" line.
        setNotice(ctx, "warn", (notRemoved.length === 1
          ? ctx.t("No translation of {id} is left to remove. Delete it from the English file by hand.", { id: notRemoved[0].key })
          : ctx.t("No translation of these {count} texts is left to remove. Delete them from the English file by hand.", { count: notRemoved.length })) + caveat);
      }
      return;
    }
    case "dismissLabels": {
      const labels = await dismissLabels(ctx, null, FINE_REASONS.correct);
      if (labels.length) {
        setResult(ctx, "ok", labels.length === 1 ? ctx.t("1 text marked as fine.") : ctx.t("{count} texts marked as fine.", { count: labels.length }),
          { kind: "fine", rows: [], labels }, subjectOf(ctx, labels));
      }
      return;
    }
    case "keepKind": {
      const kept = await keepKind(ctx, data.group, data.locale);
      // Failed or stopped: the card already said so.
      if (!kept) {
        return;
      }
      // Nothing recorded means every text of the kind was kept already: say so, with nothing to undo.
      if (!kept.length) {
        setNotice(ctx, "ok", ctx.t("Nothing new to keep. These texts are kept as they are already."));
        return;
      }
      setResult(ctx, "ok", kept.length === 1 ? ctx.t("1 text kept as it is.") : ctx.t("{count} texts kept as they are.", { count: kept.length }),
        { kind: "fine", rows: [], labels: kept }, subjectOf(ctx, kept));
      return;
    }
    case "hideKnown": {
      const outcome = await ctx.run({ label: ctx.t("Remembering the known problems"), script: "translate",
        args: hideKnownArgs(projectArg(ctx)), log: "always",
        // Fix: a failure was said twice, on the run bar and on this tab's line. The tab says the result itself
        // (style guide 7.14), so the run bar shows only progress.
        resultInTab: true,
        // Only the known-problems list is written.
        writesProject: true, writesLocales: [] });
      // The one line of a failure, with its log, in the clicked card.
      if (!outcome.ok) {
        sayRunFailed(ctx, outcome, ctx.t("The known problems could not be saved."));
        return;
      }
      // The first list is a whole-file run (catalog-check.v1 action.backup_run): the line offers Undo (plan 9.8).
      const action = record(record(outcome.json).action);
      const run = typeof action.backup_run === "string" && action.backup_run ? action.backup_run : null;
      setResult(ctx, "ok", ctx.t("Today's problems are now known. Only new ones show here and in the check before each commit."),
        run ? { kind: "files", run, what: "known", locales: [] } : null);
      return;
    }
    case "plurals":
      await doPlurals(ctx);
      return;
    case "import":
      await doImport(ctx, data);
      return;
    case "retry":
      await doRetry(ctx, data.row);
      return;
    case "meaning": {
      // The model run: the owner go-ahead reaches this one child because this call is the confirm click.
      // ownRefusal (W6): a refused model run is said on this tab's own line below, with Show It, not on the run bar too.
      const outcome = await ctx.run({ label: ctx.t("Checking meaning"), script: "translate", args: meaningArgs(projectArg(ctx), data.locales),
        ownerGo: true, repeat: "confirm", log: "always", ownRefusal: true });
      // W6: another model run goes. Nothing is wrong, the check waits for it: attention, with Show It to that run.
      if (outcome.cause?.code === "model_busy") {
        setNotice(ctx, "warn", outcome.summary, false, null, screenFix(outcome.cause.action, ctx, ctx.anchor ?? null));
        return;
      }
      // Fix: the result (a failure too) was said twice in the clicked card, on the run bar and on this tab's line with
      // the same words. The run bar is the one place for this run: it keeps the log, a stopped Ollama's words that
      // follow it (ollamaBlocked) and the cause's fix button, which a tab line would have to copy. An older notice goes.
      // A stopped Ollama and every other end take the same path; only the refused start above has a tab line.
      clearNotice(memoryOf(ctx));
      ctx.refresh();
      return;
    }
    case "approveProject": {
      // The one click is the owner's yes (O1); the Review check reads the new approval again.
      const result = await changeApproval(ctx, data.name, data.allow);
      // Allowed: no notice (one fact, once; the approval row flips at once and says it). Refused: the
      // tool's own reason line says why. The run bar steps aside for this run, so the notice carries
      // the failure's log.
      if (result.ok) {
        clearNotice(memoryOf(ctx));
        ctx.refresh();
      } else {
        setNotice(ctx, "bad", result.line, false, result.log);
      }
      return;
    }
  }
}

/**
 * Revert This Text to English for a selection: wrong-script rows and repeated or runaway rows use different tool
 * flags, so a mixed selection is two runs, one action (Stop on the first keeps the second from starting).
 */
async function doRevertRows(ctx: TabContext, rows: RowView[]): Promise<void> {
  ctx = stepped(ctx);
  const scripts = rows.filter((r) => r.kind !== "garbage");
  const repeats = rows.filter((r) => r.kind === "garbage");
  if (scripts.length) {
    await doRevert(ctx, scripts);
  }
  if (repeats.length && !stoppedIn(ctx)) {
    await doRevert(ctx, repeats, true);
  }
}

/** Fix All's Check Result, then the list reads that waited for it. */
async function checkThenRead(ctx: TabContext): Promise<void> {
  ctx = stepped(ctx);
  try {
    await checkEverything(ctx, projectArg(ctx));
  } finally {
    // The plain context: a Stop of the check must not also drop the reads the screen asked for meanwhile.
    await runDeferredReads(unstepped(ctx));
  }
}

/** A click from the screen: refused while a flow runs, where it would start a second run. */
async function clickedOp(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const mem = memoryOf(ctx);
  // A click that would start a run beside a running flow is refused here in plain words, never by the run service.
  if (flowRunning(ctx) && !OPS_DURING_A_FLOW.includes(op)) {
    if (op === "loadAll") {
      mem.deferred = { ...mem.deferred, all: true };
    } else if (op === "loadLanguage") {
      mem.deferred = { ...mem.deferred, language: record(args).locale };
    } else {
      setNotice(ctx, "neutral", flowSentence(ctx));
    }
    ctx.refresh();
    return;
  }
  await handle(op, args, ctx);
}

/** One op, from the screen or from a step of this tab (a flow's own steps are not held back by the flow). */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const t = ctx.t;
  const mem = memoryOf(ctx);
  // The History filter's buttons: the Issues record's own ops, run with its own memory (historyCtx).
  if (op.startsWith(HISTORY_PREFIX)) {
    await issuesTab.handle(op.slice(HISTORY_PREFIX.length), args, historyCtx(ctx));
    return;
  }
  switch (op) {
    case "fixEverythingStop":
      stopFixEverything(ctx);
      return;
    case "fixEverythingCheck":
      await checkThenRead(ctx);
      return;
    case "fixEverythingCopy":
      await copyEverything(ctx);
      return;
    case "fixEverythingClose":
      closeEverything(ctx);
      return;
    case "showRemoved": {
      // The Removed translations card's Show Text: focus that text's row (the same request as a link from another
      // screen), so its Edit and Add to Glossary are one click away. Nothing is written.
      const focus = parseFocus(args);
      if (focus?.key) {
        mem.focus = { key: focus.key, ...(focus.locale ? { locale: focus.locale } : {}) };
        mem.focusSeq += 1;
      }
      ctx.refresh();
      return;
    }
    case "fixAll": {
      // The primary button without a one-click token (a host with none): the question is the preview, with the counts.
      if (outdatedRefused(ctx) || writeBlocked(ctx)) {
        return;
      }
      const view = fixAllOf(ctx, problemsState(ctx));
      if (!view || !view.count) {
        // Nothing here is a rule fix: neutral, each remaining row says what to do instead.
        setNotice(ctx, "neutral", t("No problem here can be fixed by a rule. Each text in [the list below](here:next) says what to do."));
        return;
      }
      ask(ctx, t("Fix {count} problems? This changes {rules} texts by rule, takes {reverts} repeated or runaway texts back to English and marks them for the next run, removes {unused} unused texts and {bad} bad saved translations, and makes {files} project file fixes. No model runs. A backup is kept, and Undo takes all of it back.",
        { count: view.count, rules: view.rules, reverts: view.reverts, unused: view.unused, bad: view.bad, files: view.files }),
      t("Fix {count} Problems", { count: view.count }), { kind: "fixProblems" });
      return;
    }
    case "retranslate": {
      // Marks the texts for the next run only: nothing is translated here, so no model is started and no go-ahead is used.
      if (writeBlocked(ctx)) {
        return;
      }
      const rows = rowsOf(ctx, args).filter((r) => canRetranslate(r));
      if (!rows.length) {
        setNotice(ctx, "neutral", t("That text is no longer on the list."));
        return;
      }
      const file = problemsFiles.writeTemp(selectionJson(rows));
      // The action id names this marking, so the result line's Undo takes back exactly it (levels undo --action-id).
      const actionId = reviewHooks.newActionId();
      let outcome: RunOutcome;
      try {
        outcome = await ctx.run({ label: rows.length === 1 ? t("Marking 1 text for the next run") : t("Marking {count} texts for the next run", { count: rows.length }),
          script: "translate", args: [...queueArgs(projectArg(ctx), file), "--action-id", actionId, "--json"], writesProject: true, writesLocales: [], log: "onFailure", resultInTab: true });
      } finally {
        problemsFiles.removeTemp(file);
      }
      if (!outcome.ok) {
        sayRunFailed(ctx, outcome, t("The texts could not be marked for the next run."));
        return;
      }
      // The fix of this line is Translate, where the owner starts the run: this button never does. The line keeps its
      // Open Translate button and gains Undo (the marking is reversible, so it runs on the click with no question).
      const marked = record(outcome.json).written;
      // Exit 0 with nothing written: the texts are already marked, approved or locked, so no Undo exists to offer. The
      // line says what to do (the row's own buttons) instead of claiming a marking.
      if (typeof marked === "number" && marked < 1) {
        setNotice(ctx, "neutral", t("Nothing was marked: the text is already marked, approved or locked. Use Edit on its row to change it by hand."), false, outcome.log);
        return;
      }
      const count = typeof marked === "number" ? marked : rows.length;
      setResult(ctx, "ok", count === 1
        ? t("1 text is marked for the next translation run. Nothing was translated. Start the run on Translate when ready. Undo takes the marking back.")
        : t("{count} texts are marked for the next translation run. Nothing was translated. Start the run on Translate when ready. Undo takes the marking back.", { count }),
      { kind: "queue", actionId }, "", outcome.log);
      return;
    }
    case "fix":
      // An older window would write with rules the installed version knows are wrong (item 28): the screen has these
      // buttons off, so only a stale click gets here, and it is told the fix in the same line.
      if (outdatedRefused(ctx)) {
        return;
      }
      // Each write below into the project's own files first asks whether changes are allowed (writeBlocked).
      if (writeBlocked(ctx)) {
        return;
      }
      // No confirm (R-P11, 6b): the screen says what Fix does before the click, and the result line offers Undo.
      await fixByRule(ctx, rowsOf(ctx, args));
      return;
    case "accept":
      // Accept is a repair write too: the same out-of-date gate as Fix.
      if (outdatedRefused(ctx)) {
        return;
      }
      // The same write gate as Fix: Accept writes the suggestion into the project's files.
      if (writeBlocked(ctx)) {
        return;
      }
      await acceptSuggestions(ctx, rowsOf(ctx, args));
      return;
    case "export":
      // Read only for the project: no approval needed, nothing to undo.
      await doExport(ctx, args);
      return;
    case "importCorrections":
      // The same gate as every write: an import the tool would refuse is not offered a picker.
      if (writeBlocked(ctx)) {
        return;
      }
      await importCorrections(ctx, args);
      return;
    case "copyFailed":
      // Copy for AI: the newest failed translations report on the clipboard (read only).
      await copyFailed(ctx);
      return;
    case "dismissFailed":
      dismissFailed(ctx);
      return;
    // The Brief for AI Tool card. Making a brief and checking a result write only into the tool's own folders (the
    // backup and the saved brief), never the project, so neither needs the write gates; Undo AI Edits and Queue for
    // Next Run write translation files or the queue, so they pass the same gates as every write here.
    case "makeBrief":
    case "followupBrief": {
      const card = typeof record(args).card === "string" ? record(args).card as string : "";
      // A stale click on a brief the flow is making right now: the flow owns that language's briefs until it ends, so the
      // click would make the same brief twice (the Brief card draws its button off, with the reason, for the same case).
      if (op === "makeBrief" && guidedOwns(ctx, card.split("|")[1] ?? "")) {
        setNotice(ctx, "neutral", ctx.t("Fix This Language is making the briefs for this language now. Wait for it to finish."));
        return;
      }
      await makeBrief(ctx, projectArg(ctx), card, op === "followupBrief");
      return;
    }
    // Fix This Language. Each step's own gates apply inside the flow: the write gates before its rule repairs, the same
    // gates as Undo AI Edits before an undo. Making briefs and checking write only the tool's own folders.
    case "guidedStart":
      // A list read under way would make the flow's first run fail: it is waited for.
      await mem.reading;
      try {
        await guidedStart(ctx, projectArg(ctx), String(record(args).locale ?? ""), guidedDeps(ctx));
      } finally {
        await runDeferredReads(ctx);
      }
      return;
    case "guidedCheck":
      await guidedCheck(ctx, projectArg(ctx), String(record(args).locale ?? ""));
      return;
    case "guidedUndoAi":
      if (outdatedRefused(ctx) || writeBlocked(ctx)) {
        return;
      }
      await guidedUndoAi(ctx, projectArg(ctx), String(record(args).locale ?? ""));
      return;
    case "guidedDismiss":
      guidedDismiss(ctx, String(record(args).locale ?? ""));
      return;
    case "copyBrief":
      await copyBrief(ctx, String(record(args).card ?? ""));
      return;
    case "checkBrief":
      await checkBrief(ctx, projectArg(ctx), String(record(args).card ?? ""));
      return;
    case "undoBrief":
      if (outdatedRefused(ctx) || writeBlocked(ctx)) {
        return;
      }
      await undoBrief(ctx, projectArg(ctx), String(record(args).card ?? ""));
      return;
    case "queueBrief":
      if (writeBlocked(ctx)) {
        return;
      }
      await queueBrief(ctx, projectArg(ctx), String(record(args).card ?? ""));
      return;
    case "meaningBrief": {
      // A model run: the same question and go-ahead as Check Meaning with Model on a row (the click confirms it).
      if (!ctx.translation) {
        dismissBriefNote(ctx, String(record(args).card ?? ""));
        setNotice(ctx, "neutral", ctx.t("This build of Saropa Translate runs no models, so Check Meaning with Model is not offered."));
        return;
      }
      const locales = meaningLocales(ctx, String(record(args).card ?? ""));
      if (locales.length) {
        ask(ctx, ctx.t("Compare the meaning of {languages} with English? This runs a model on this PC and needs your go-ahead each time. Nothing is changed in the project.",
          { languages: locales.join(", ") }), ctx.t("Check Meaning with Model"), { kind: "meaning", locales });
      }
      return;
    }
    case "dismissBrief":
      dismissBriefNote(ctx, String(record(args).card ?? ""));
      return;
    case "pasteFixes": {
      // Paste Fixes: the AI's answer from the clipboard, through the same check, write, refusals and Undo as Import
      // Corrections. The gate first, so a refused write never reads the clipboard.
      if (writeBlocked(ctx)) {
        return;
      }
      const answer = await pastedAnswer(ctx);
      if (!answer) {
        return;
      }
      try {
        // An AI wrote the answers: they are recorded as machine text, never as a person's protected decision.
        await importCorrections(ctx, { origin: "ai" }, answer);
      } finally {
        // The import copies what it needs into its own file; the pasted text's file is not needed after it.
        problemsFiles.removeTemp(answer.path);
      }
      return;
    }
    case "acceptEnglish": {
      // The same gate as the import itself: the write needs changes allowed.
      if (writeBlocked(ctx)) {
        return;
      }
      // `row` (the row's token) names one row; without it, every row the card lists as the same as the English.
      const one = record(args).row;
      await acceptAsTranslated(ctx, typeof one === "string" && one ? one : null);
      return;
    }
    case "dismissExport":
      // The result line's close: it goes, with the refused rows of an import.
      mem.exported = null;
      replaceRefused(mem, []);
      ctx.refresh();
      return;
    case "reject":
      // Nothing is written, so no approval is needed.
      rejectSuggestion(ctx, rowOf(ctx, args));
      return;
    case "edit": {
      if (writeBlocked(ctx)) {
        return;
      }
      const row = rowOf(ctx, args);
      const value = record(args).value;
      if (!row || typeof value !== "string") {
        // Nothing to fix (the row is gone): neutral info, not a warning.
        setNotice(ctx, "neutral", t("That text is no longer on the list."));
        return;
      }
      // An empty value is not a translation; Remove This Translation is the way to show English.
      if (!value.trim()) {
        setNotice(ctx, "warn", t("Type the translation first, or use Remove This Translation to show English."));
        return;
      }
      // Plan 6b: the write keeps a backup and its result line offers Undo, so it runs on this click. Fix: it
      // asked first although it can be taken back.
      await confirmed(ctx, { kind: "edit", row, value });
      return;
    }
    case "fine": {
      // "It's Fine" records go into the project's own file, so they need changes allowed; a read-only
      // project keeps them in the tool's data folder and writeBlocked lets those through.
      if (writeBlocked(ctx)) {
        return;
      }
      const reason = record(args).reason;
      await doFine(ctx, rowsOf(ctx, args), typeof reason === "string" ? reason : "correct");
      return;
    }
    case "acceptLong": {
      // The acceptance is a record in the project's own file, so it needs changes allowed (a read-only project keeps
      // it in the tool's data folder and writeBlocked lets that through), as It's Fine does.
      if (writeBlocked(ctx)) {
        return;
      }
      const row = rowOf(ctx, args);
      // Only a row with the tool's long-value numbers is on the list; anything else is no longer there.
      if (!row || !row.blowup) {
        setNotice(ctx, "neutral", t("That text is no longer on the list."));
        return;
      }
      await doAcceptLong(ctx, row, record(args).note);
      return;
    }
    case "keepText":
    case "keepWord": {
      const row = rowOf(ctx, args);
      const word = record(args).word;
      if (!row) {
        // Nothing to fix (the row is gone): neutral info, not a warning.
        setNotice(ctx, "neutral", t("That text is no longer on the list."));
        return;
      }
      await doKeep(ctx, row, op === "keepWord" && typeof word === "string" ? word : null);
      return;
    }
    case "allowDiff":
    case "glossary": {
      // No writeBlocked here: both change the tool's copy only, like Always Keep in English.
      const row = rowOf(ctx, args);
      if (!row) {
        // Nothing to fix (the row is gone): neutral info, not a warning.
        setNotice(ctx, "neutral", t("That text is no longer on the list."));
        return;
      }
      const a = record(args);
      if (op === "allowDiff") {
        await doAllow(ctx, row, a.reason);
      } else {
        await doGlossary(ctx, row, a.term, a.translation);
      }
      return;
    }
    case "remove": {
      if (writeBlocked(ctx)) {
        return;
      }
      const rows = rowsOf(ctx, args).filter((r) => r.actions.includes("remove"));
      if (!rows.length) {
        // A plain fact with nothing to fix: neutral.
        setNotice(ctx, "neutral", t("None of these has a translation to remove."));
        return;
      }
      // Fix (plan 9.8, undo not confirm): it asked first, although each removal keeps a backup run; it removes on
      // this click and the result line offers Undo.
      await confirmed(ctx, { kind: "remove", rows });
      return;
    }
    case "revertEnglish": {
      // Writes into the project's files: the same allowed-changes gate as every other write.
      if (writeBlocked(ctx)) {
        return;
      }
      const rows = rowsOf(ctx, args).filter((r) => r.actions.includes("revertEnglish"));
      if (!rows.length) {
        // A plain fact with nothing to fix: neutral.
        setNotice(ctx, "neutral", t("None of these holds letters of another script or a repeat that no rule can remove."));
        return;
      }
      // Undo, not confirm (plan 9.8): it runs on this click with one backup, and the result line offers Undo.
      await doRevertRows(ctx, rows);
      return;
    }
    case "removeUnused": {
      if (writeBlocked(ctx)) {
        return;
      }
      const rows = rowsOf(ctx, args).filter((r) => r.actions.includes("removeUnused"));
      if (!rows.length) {
        // English only: nothing is removable here at all (no other language file, and English is edited by hand),
        // so the notice gives that next step instead of the "may still be built" reason.
        const englishOnly = projectData(ctx.check<ProjectCheck>("project"))?.state === "only_english";
        setNotice(ctx, "warn", englishOnly
          ? t("With only English, unused texts are deleted by hand: open each one in the English file and delete it there.")
          // A warning names its fix: what to check and when a hand delete is right.
          : t("None of these can be removed here: the app may still build their names. Check each one in the code and delete it by hand only if nothing reads it."));
        return;
      }
      // Only a host without one-click tokens gets here (the buttons send the token when there is one, see
      // removeUnusedToken): a plain op is not a click, and the tool takes only a click as its "yes", so it asks.
      // Singular and plural are separate sentences, so each reads right once translated. Fix: they said "from
      // English and every language file"; the tool never writes English, so they name the language files only and
      // say the English line is deleted by hand.
      ask(ctx, rows.length === 1
        ? t("Remove the unused text {id} from every language file? English keeps it for a hand edit. A backup is kept.", { id: rows[0].key })
        : t("Remove {count} unused texts from every language file? English keeps them for a hand edit. A backup is kept.", { count: rows.length }),
      rows.length === 1 ? t("Remove 1 Unused Text") : t("Remove {count} Unused Texts", { count: rows.length }), { kind: "removeUnused", rows });
      return;
    }
    case "removeUnusedAt": {
      // Sent just before a Remove Unused Text button's one-click token: the rows that button names. No redraw, so
      // the token the screen holds stays the one the click redeems.
      const ids = record(args).ids;
      memoryOf(ctx).unusedAt = Array.isArray(ids) ? ids.filter((x): x is string => typeof x === "string") : null;
      memoryOf(ctx).unusedFrom = placeOf(record(args).from);
      return;
    }
    case "dismissLabels": {
      if (writeBlocked(ctx)) {
        return;
      }
      // The group's exact count, which can exceed the listed rows.
      const count = problemsState(ctx).groups.find((g) => g.kind === LABEL_KIND)?.count || 0;
      if (!count) {
        setNotice(ctx, "ok", t("No short label warning is left to dismiss."));
        return;
      }
      // Fix (plan 9.8, undo not confirm): it asked first, although its result line already offered Undo (the
      // dismissals are records the tool can take back). It dismisses on this click.
      await confirmed(ctx, { kind: "dismissLabels" });
      return;
    }
    case "keepKind": {
      if (writeBlocked(ctx)) {
        return;
      }
      // Only the three rule codes Keep All covers; any other value from the screen is ignored, never run.
      const a = record(args);
      const group = typeof a.kind === "string" ? a.kind : "";
      if (!KEEP_ALL_KINDS.includes(group)) {
        return;
      }
      // Undo, not confirm (plan 9.8): the keep records can be taken back, so it runs on this click and the
      // result line offers Undo.
      await confirmed(ctx, { kind: "keepKind", group, locale: typeof a.locale === "string" && a.locale ? a.locale : null });
      return;
    }
    case "hideKnown": {
      if (writeBlocked(ctx)) {
        return;
      }
      // Fix (plan 9.8, undo not confirm): it asked first because nothing could take the list back; the first
      // list is now a whole-file run, so it is written on this click and the result line offers Undo.
      const count = problemsState(ctx).rows.filter((r) => r.severity === "broken" || r.kind === LABEL_KIND).length;
      await confirmed(ctx, { kind: "hideKnown", count });
      return;
    }
    case "fixPlurals": {
      // The same write gate as every other write on this tab: not allowed yet shows Allow Changes in the card.
      if (writeBlocked(ctx)) {
        return;
      }
      const found = problemsState(ctx).plurals;
      // The card can stand for texts left for a hand edit alone; then the button has nothing to change.
      if (!found || !found.texts) {
        // A plain fact with nothing to fix: neutral.
        setNotice(ctx, "neutral", t("No plural text needed a change."));
        return;
      }
      // Fix (plan 9.8, undo not confirm): it asked first because restore refused the run; the apply is now a
      // whole-file run, so the card's listed changes are written on this click and the result line offers Undo.
      await confirmed(ctx, { kind: "plurals" });
      return;
    }
    case "forgetBad": {
      const count = problemsState(ctx).bad?.found || 0;
      if (!count) {
        setNotice(ctx, "ok", t("No bad saved translations to remove."));
        return;
      }
      // Fix (plan 9.8, undo-not-confirm): it asked first, although only the tool's saved copy changes and the
      // purge journals every value it removes. It runs on this click; the result line offers Undo.
      const outcome = await ctx.run({ label: t("Removing bad saved translations"), script: "translate",
        args: forgetBadArgs(projectArg(ctx)), log: "always",
        // Fix: a failure was said twice, on the run bar and on this tab's line. The tab says the result itself
        // (style guide 7.14), so the run bar shows only progress.
        resultInTab: true });
      ctx.requestCheck("repairs", "remove bad translations");
      // The one line of a failure, with its log, in the clicked card.
      if (!outcome.ok) {
        sayRunFailed(ctx, outcome, t("The bad saved translations could not be removed."));
        return;
      }
      const undoId = record(outcome.json).undo_id;
      // Without a journal id (an older tool, or nothing removed) there is nothing to undo: a plain line.
      setResult(ctx, "ok", t("Bad saved translations removed."), typeof undoId === "string" && undoId ? { kind: "bad", id: undoId } : null);
      return;
    }
    case "meaning": {
      // A model run: refused in a build without model runs, with a line saying why. No button on this tab can turn
      // model runs on, so this is neutral info rather than a warning with no fix. A build without model runs never
      // offers the action (problemsModel buildRows), so only a forged click gets this line. No longer developer only
      // (gap 18): the go-ahead is the confirm below, asked on every run.
      if (!ctx.translation) {
        setNotice(ctx, "neutral", t("This build of Saropa Translate runs no models, so Check Meaning with Model is not offered."));
        return;
      }
      const rows = rowsOf(ctx, args);
      const locales = [...new Set(rows.map((r) => r.locale))];
      if (!locales.length) {
        // Nothing to fix (the row is gone): neutral info, not a warning.
        setNotice(ctx, "neutral", t("That text is no longer on the list."));
        return;
      }
      // The button says that a model runs (style guide 7.4), as the row menu's entry does.
      ask(ctx, t("Compare the meaning of {languages} with English? This runs a model on this PC and needs your go-ahead each time. Nothing is changed in the project.", { languages: languageList(ctx, rows) }),
        t("Check Meaning with Model"), { kind: "meaning", locales });
      return;
    }
    case "retry": {
      // Writes into the project like Edit, so the same approval gate comes first.
      if (writeBlocked(ctx)) {
        return;
      }
      const row = rowOf(ctx, args);
      // Only a held row or a plural form that needs new words offers it, and only with model runs allowed.
      if (!row || !row.actions.includes("retry")) {
        // Nothing to fix (the row is gone or never offered it): neutral info, not a warning.
        setNotice(ctx, "neutral", t("That text is no longer on the list."));
        return;
      }
      // Fix: a run sends only missing, failed or outdated texts, so for a text written and recorded as fine (a broken
      // plural form the hub wrote) the confirmed model run sent nothing and still said "Sent once more". A dry run of
      // the same command (read only: no model, nothing written) says first whether the text would be sent.
      const check = await ctx.run({ label: t("Checking what Translate Again would send"), script: "translate",
        args: retryCheckArgs(projectArg(ctx), row), log: "onFailure" });
      // Stopped by the person: the run bar says so; nothing is asked.
      if (check.reason === "cancel") {
        ctx.refresh();
        return;
      }
      if (!check.ok) {
        // The read itself failed: its words, the log when written, and the row's Translate Again tries again.
        setNotice(ctx, "bad", ctx.t("{reason} Use Translate Again to try once more.", { reason: check.message || refusal(ctx, check) }),
          false, check.log);
        return;
      }
      const plan = retryPlan(check.json);
      if (plan && !plan.send) {
        setNotice(ctx, "warn", retryRefusal(ctx, row, plan.why));
        return;
      }
      // D8: the question names the language and the model that will run, so the click is an informed go-ahead. The
      // dry run names the model the run will use; without its answer the row's or the plan's model stands in.
      const model = plan?.send ? modelLabel(plan.model) : retryModel(ctx, row);
      ask(ctx, model
        ? t("Send {id} in {language} to {model} once more? Files in this project change. A backup is kept.",
          { id: row.key, language: languageList(ctx, [row]), model })
        : t("Send {id} in {language} to the model once more? Files in this project change. A backup is kept.",
          { id: row.key, language: languageList(ctx, [row]) }), t("Translate Again"), { kind: "retry", row });
      return;
    }
    case "acceptHeld": {
      // Writes into the project like Edit, so the same approval gate comes first.
      if (writeBlocked(ctx)) {
        return;
      }
      const row = rowOf(ctx, args);
      // Only a held row whose answer used the same words for one as for many offers it (buildHeldRows).
      if (!row || !row.actions.includes("acceptHeld")) {
        // Nothing to fix (the row is gone or never offered it): neutral info, not a warning.
        setNotice(ctx, "neutral", t("That text is no longer on the list."));
        return;
      }
      // Style guide 7.3: a reversible write runs on its one click, keeps a backup and offers Undo; no question.
      await acceptHeld(ctx, row);
      return;
    }
    case "openIssue": {
      // The row's issue number, checked against the row itself so the screen cannot open another one.
      const row = rowOf(ctx, args);
      if (row?.issue && ctx.open) {
        // The Issues screen is the History filter of this one: openScreen maps the old name here.
        ctx.open("issues", { number: row.issue });
        return;
      }
      // A plain fact with nothing to fix: neutral.
      setNotice(ctx, "neutral", t("This text has no open issue."));
      return;
    }
    case "approveProject":
      // An op is not a click (ctx.clicked is false), so it never changes the approval: only the
      // notice button's one-click token does. The screen shows the button only with a token, so an op
      // is outdated or forged; the notice says nothing changed rather than the click looking dead.
      // approve stays true, so the notice keeps Allow Changes with a fresh token to click instead.
      setNotice(ctx, "warn", approvalOpLine(ctx), true);
      return;
    case "translateMissing": {
      // "Translate These" on a language of the Missing view. Nothing runs here: the click only opens
      // Run > Translate, where the owner picks languages and confirms the run (the go-ahead rule).
      // The locale is checked against the languages that still have missing texts, so the screen
      // cannot send an arbitrary value on as a focus.
      const locale = record(args).locale;
      const known = problemsState(ctx).languages.find((l) => l.locale === locale && l.missing > 0);
      if (!known) {
        // The screen showed a language that is done by now (a stale list): the line names its fix, a new check.
        setNotice(ctx, "warn", t("That language has nothing left to translate. The list is out of date."), false, null, checkAgainFix(ctx));
        return;
      }
      if (ctx.open) {
        ctx.open("translate", { locale: known.locale });
        return;
      }
      // A host without cross-tab opening still gives the click a visible outcome with the way there.
      // Fix (item 13): the line named the old screens (Run, then Translate); the screen is Translate now.
      setNotice(ctx, "warn", t("Translate runs from its own tab."), false, null, openTabFix("translate", ctx.t("Open Translate")));
      return;
    }
    case "loadAll":
      // Read only: the uncut list for this check, once (Try Again after a failure).
      await readList(ctx, () => loadAll(ctx, record(args).retry === true));
      return;
    case "loadLanguage":
      await readList(ctx, () => loadLanguage(ctx, record(args).locale, record(args).retry === true));
      return;
    case "undo":
      await doUndo(ctx, record(args).id);
      return;
    case "runUpdate":
      // Run Update on a step that asks first; one that can be undone sends its one-click token instead.
      askAppUpdate(ctx);
      return;
    case "dismissUpdate":
      dismissAppUpdate(ctx);
      return;
    case "card":
      // W9: the Repairs needed card's button, run by Overview's controller with the card's own memory.
      await overview.handle("card", args, cardCtx(ctx));
      return;
    case "dismiss":
      // W9: the Repairs needed card's result line is named by its target ("card:repairs"); its controller closes it.
      if (typeof record(args).target === "string" && String(record(args).target).startsWith("card:")) {
        await overview.handle("dismiss", args, cardCtx(ctx));
        return;
      }
      // The close button of one line: an Undo line (named by its id) gives up that Undo alone; else the notice goes.
      if (typeof record(args).id === "string") {
        mem.undos = mem.undos.filter((e) => e.id !== record(args).id);
      } else {
        clearNotice(mem);
      }
      ctx.refresh();
      return;
    case "clearError": {
      const id = record(args).id;
      if (typeof id === "string") {
        delete mem.errors[id];
        // Fix (third review round, item 1): a refusal closed on its row must not come back as a notice later.
        if (mem.heldRefused?.id === id) {
          mem.heldRefused = null;
        }
      }
      ctx.refresh();
      return;
    }
    default:
      // An unknown op still gets a visible outcome: the tab is sent again.
      ctx.refresh();
  }
}

export const controller: TabController & { focus(args: unknown, ctx: TabContext): void } = {
  id: "problems",
  section: "audit",
  // A stale Fix All or Fix N Problems click: the card says nothing ran instead of only redrawing.
  stale(key, ctx) {
    if (key === FIX_ALL_KEY || key === FIX_EVERYTHING_KEY) {
      setNotice(ctx, "neutral", ctx.t("Nothing was started: that button was out of date. The list is updated."));
    }
  },
  // The prerequisite check comes first on every tab: without Python nothing else can run (plan 4A.2).
  // "after_run": the Repairs needed card says whether the step that updates the app's files ran since a repair.
  // "app_files": which translated texts the app's own copy of the files does not hold yet (by content).
  // "issues": the History filter reads the tool's record of these problems on this screen's own opening.
  // "failed": the report of failed translations for an AI or a person, made after every project check.
  checks: ["prereq", "project", "repairs", "after_run", "app_files", "issues", "failed"],
  // The settings catalog names Allow This Difference and Add to Glossary with their (i) texts once it is read;
  // the issue record gives each row its issue number (both follow other checks, so neither is run here).
  // The run plan ("flutter", run-dry.v1) lists the held texts; it follows every project check by itself.
  // "projconf": the History filter's project-file fixes read the tool's copy of the project settings.
  watches: ["settings", "flutter", "projconf"],
  controls: CONTROLS,
  // The screen gets a trimmed copy (screenRows); every action reads the full rows through problemsState.
  state: (ctx) => screenRows(problemsState(ctx)),
  count: problemCount,
  /**
   * The badge's tooltip names its unit (plan 4.7b): broken texts, and with the gear option on, the texts that may be
   * wrong added to it, said as such so the sum is never a mystery.
   */
  countTip(ctx): string | null {
    const data = projectData(ctx.check<ProjectCheck>("project"));
    if (!data || data.state === "failed" || data.state === "no_files") {
      return null;
    }
    const { broken, warnings } = data.totals;
    if (ctx.option("audit.warningsAsProblems") && warnings) {
      return ctx.t("{broken} broken + {warnings} may be wrong", { broken, warnings });
    }
    return broken === 1 ? ctx.t("1 broken text") : ctx.t("{count} broken texts", { count: broken });
  },
  level(ctx): StatusLevel | null {
    const data = projectData(ctx.check<ProjectCheck>("project"));
    if (!data || data.state === "failed" || data.state === "no_files") {
      return null;
    }
    // Broken is red; warnings alone ask attention; nothing left is green.
    return data.totals.broken > 0 ? "problem" : data.totals.warnings > 0 ? "attention" : "ok";
  },
  /**
   * The card that owns each control, so its run bar, result line and question render beside the
   * clicked button instead of at the top of the list: one row's button names that row, a button for
   * many rows (the action bar, the group header) names the action bar, the saved-translations card names
   * itself. Undo and the notice's Allow Changes stay where their line is.
   */
  anchor(op, args, ctx) {
    // The History filter's buttons open their run bar, question and result in the Issues cards they were clicked in.
    if (op.startsWith(HISTORY_PREFIX)) {
      return issuesTab.anchor!(op.slice(HISTORY_PREFIX.length), args, historyCtx(ctx));
    }
    const a = record(args);
    const ids = Array.isArray(a.ids) ? a.ids.filter((x): x is string => typeof x === "string") : typeof a.id === "string" ? [a.id] : [];
    // The Failed translations card's buttons (Copy for AI, Paste Fixes, Import Fixes): their lines stay in that card.
    // Fix This Language's buttons: their run bars, notice and Undo line stay in that language's card.
    if (GUIDED_OPS.includes(op) && typeof a.locale === "string") {
      return guidedAnchor(a.locale);
    }
    // The Brief for AI Tool card's buttons: their run bar, question and lines stay in that brief's own card.
    if (BRIEF_OPS.includes(op) && typeof a.card === "string") {
      return handoverAnchor(a.card);
    }
    if (op === "copyFailed" || op === "pasteFixes" || op === "dismissFailed" || (op === "importCorrections" && a.from === FAILED_ANCHOR)) {
      return FAILED_ANCHOR;
    }
    // A button of the top block or the totals line: its run, question and result stay under it (style guide 7.14).
    const place = placeOf(a.from);
    if (place && (op === "fix" || op === "removeUnused")) {
      return place;
    }
    // Accept names the card it was clicked in, also when the text has several rows.
    if (op === "accept" && typeof a.row === "string") {
      return "row:" + a.row;
    }
    // Fix All's buttons keep every line in its card.
    if (FIX_EVERYTHING_OPS.includes(op) || (op === "oneClick" && (args === FIX_EVERYTHING_KEY
      || (typeof args === "string" && args.startsWith(`undo:${FIX_EVERYTHING_UNDO}`))))) {
      return FIX_EVERYTHING_ANCHOR;
    }
    switch (op) {
      // Fix N Problems: its question, run bar, result and Undo open under its button.
      case "fixAll":
        return "fixall-problems";
      case "retranslate":
        return ids.length === 1 ? "row:" + ids[0] : "actions";
      case "fix":
      case "accept":
      case "reject":
      case "edit":
      case "fine":
      case "keepText":
      case "keepWord":
      case "allowDiff":
      case "glossary":
      case "remove":
      case "revertEnglish":
      case "removeUnused":
      case "meaning":
      case "retry":
      case "acceptHeld": // Accept as Is: its progress, refusal and Undo line open in the held row's own card.
        // One row: its own row; several (a selection): the action bar above the list.
        return ids.length === 1 ? "row:" + ids[0] : "actions";
      case "dismissLabels":
      case "keepKind": // Keep All: its run bar, result and Undo open in the action area, as Dismiss All does.
      case "export":
      case "importCorrections":
      case "acceptEnglish": // Accept as Translated: its run bar, result and Undo open in the import's own card, where its buttons are.
      case "dismissExport":
      case "hideKnown":
      case "loadLanguage":
      case "loadAll":
        return "actions";
      case "runUpdate":
        return REPAIR_CARD;
      case "card":
        // W9: the Repairs needed card's question, run bar and result open in that card.
        return typeof a.id === "string" ? "card:" + a.id : null;
      case "translateMissing":
        // A refused open says why inside the Missing view, beside the button that was clicked.
        return "missing";
      case "openIssue":
        // A row without an issue says so in its own row.
        return ids.length === 1 ? "row:" + ids[0] : null;
      case "fixPlurals":
        // The run bar, Allow Changes and the result line with its Undo all stay in the plural card.
        return "plurals";
      case "acceptLong":
        // Progress, refusal and Undo of Accept This Text stay in the Long texts card, under its rows.
        return "long";
      case "forgetBad":
        return "bad";
      case "undo": {
        // The Undo's run bar goes where its line is. A row that left the list has no card: the action bar has its line.
        const anchor = memoryOf(ctx).undos.find((e) => e.id === a.id)?.anchor ?? "actions";
        return anchor.startsWith("row:") && memoryOf(ctx).gone.includes(anchor.slice(4)) ? "actions" : anchor;
      }
      case "approveProject":
        return memoryOf(ctx).notice?.anchor ?? "actions";
      case "oneClick": {
        // Fix N Problems' one click, and the Issues cards' Undo and Allow Changes buttons inside the History filter.
        if (args === FIX_ALL_KEY) {
          return "fixall-problems";
        }
        // The record's own keys carry the history prefix (historyCtx); the record reads them without it.
        if (typeof args === "string" && args.startsWith(HISTORY_PREFIX)) {
          return issuesTab.anchor!("oneClick", args.slice(HISTORY_PREFIX.length), historyCtx(ctx));
        }
        // A Remove Unused Text button: like the op, one row's button names that row, a button for many the action bar.
        if (args === REMOVE_UNUSED_KEY) {
          const mem = memoryOf(ctx);
          // The block's or totals line's button keeps its own place, however many rows it names.
          if (mem.unusedFrom) {
            return mem.unusedFrom;
          }
          const named = mem.unusedAt || [];
          return named.length === 1 ? "row:" + named[0] : "actions";
        }
        // Remove Duplicate Texts: in the Repairs needed card while it shows (its line offered the button), else the bar.
        if (typeof args === "string" && args.startsWith(REMOVE_DUPLICATES_KEY_PREFIX)) {
          return duplicatesCard(ctx);
        }
        // Resolve Conflict: the run bar, result and Undo open in the broken file's own card.
        if (typeof args === "string" && args.startsWith(RESOLVE_CONFLICT_KEY_PREFIX)) {
          return brokenCard(resolveConflictFile(args));
        }
        // Run Update's one click: its run bar and result open in the Repairs needed card.
        if (typeof args === "string" && args.startsWith(APP_UPDATE_KEY_PREFIX)) {
          return REPAIR_CARD;
        }
        // W9: the Repairs needed card's Undo button ("undo:card:repairs"): its run bar opens in that card.
        if (typeof args === "string" && args.startsWith("undo:card:")) {
          return args.slice("undo:".length);
        }
        // The notice's Allow Changes button: its line is in the card of the click that made it. Without a notice the
        // button was the Repairs needed card's (W9), so the run bar opens there.
        return typeof args === "string" && args.startsWith("approval")
          ? (memoryOf(ctx).notice?.anchor ?? (repairCards(cardCtx(ctx)).some((c) => c.blocked) ? "card:repairs" : "actions")) : null;
      }
      default:
        return null;
    }
  },
  handle: clickedOp,
  // No repeat hook (W9 too): the host asks Run Again's question as it was, and the screen places it by its anchor, so
  // the Repairs needed card's question opens in that card without Overview's repeat.
  async confirm(id, ctx) {
    let data = ctx.confirmData() as Pending | null;
    // The host only calls this for the open id of this tab, so data is always there; a stale call redraws.
    if (!data) {
      ctx.refresh();
      return;
    }
    // Undo of a Fix All model step (the shared undo.ts): it needs the click, and waits while a flow runs.
    const undoClick: unknown = data;
    if (isUndoData(undoClick) && undoClick.card.startsWith(FIX_EVERYTHING_UNDO) && !flowRunning(ctx)) {
      await runUndo(ctx, undoClick);
      return;
    }
    // A one-click button or question answered while a flow runs would collide with it: refused in plain words.
    if (flowRunning(ctx)) {
      setNotice(ctx, "neutral", flowSentence(ctx));
      ctx.refresh();
      return;
    }
    // Run Update (the click on its button or its question): the project's own step that updates the app's files.
    if ((data as { kind?: unknown }).kind === "appUpdate") {
      await runAppUpdate(data as unknown as AppUpdateConfirm, ctx);
      return;
    }
    // Remove Duplicate Texts (owner report, Repair N Texts): a skipped language's file, fixed where the problem shows.
    if (isRemoveDuplicates(data)) {
      await removeDuplicatesHere(ctx, data);
      return;
    }
    // Resolve Conflict (owner report, contacts): the broken file's one click, its result and Undo in its own card.
    if (isResolveConflict(data)) {
      await resolveConflictHere(ctx, data);
      return;
    }
    // The History filter's questions (a file fix, Fix All of the record, Allow Changes, Close Fixed Reports) and Undo
    // lines belong to the Issues record: its controller answers them. Problems' own kinds never share these names.
    if (isHistoryOwned(data)) {
      await issuesTab.confirm!(id, historyCtx(ctx));
      return;
    }
    // W9: the Repairs needed card's question or Undo is answered by the controller that asked it.
    if (cardOwned(data)) {
      await overview.confirm!(id, cardCtx(ctx));
      return;
    }
    // A Remove Unused Text one-click: it becomes the removal of the rows its button named (null: it said why).
    if (data.kind === "removeUnusedClick") {
      const rows = clickedUnusedRows(ctx, data.ids);
      if (!rows) {
        return;
      }
      data = { kind: "removeUnused", rows };
    }
    await confirmed(ctx, data);
  },
  /**
   * Land on a row or a filter (openScreen("problems", {problemId, key, locale, kind, severity}) from
   * the hover in code or another tab). Each call gets a new sequence number, so the screen applies it
   * once even when the same row is asked for twice.
   */
  focus(args, ctx) {
    const mem = memoryOf(ctx);
    // An old link to the Issues screen (openScreen maps it here with history: true, and the issue's number).
    if (record(args).history === true) {
      mem.historyFocus = { seq: (mem.historyFocus?.seq ?? 0) + 1, number: typeof record(args).number === "number" ? record(args).number as number : null };
      issuesTab.focus(args, historyCtx(ctx));
      ctx.refresh();
      return;
    }
    const focus = parseFocus(args);
    if (focus) {
      mem.focus = focus;
      mem.focusSeq += 1;
    }
    ctx.refresh();
  },
};
