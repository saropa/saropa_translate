/*
 * Audit > Issues (plans/history/2026.12/2026.12.01/issues_page_per_project.md, extension part): the tool's own record of the
 * issues it raised for the open project. Opening a project shows that project's issues; the record is
 * kept by the tool in its data folder (issues.v1), never in project files or bug folders, so the same
 * issue is never shown as new again.
 *
 * The extension side of the tab. It reads the "issues" check (the list), the project check (language
 * names, the sync failure line, the files a hand-made issue can name) and, for developers, the
 * reported bugs of the "repairs" check; it turns each click into a run of the tool:
 *
 *   Update Issue List      issues sync <folder>                    (the fix when the record was not updated)
 *   (open an issue)        issues list <folder> --number N         (read by itself: the issue's full history)
 *   Report an Issue        issues add <folder> --resource --key --locale --title [--note]
 *   Save Note              issues note <folder> N --text
 *   Mark Fixed             issues close <folder> N                 (hand-made issues only; inline confirm)
 *   Ignore                 issues ignore <folder> N --reason R     (open issues; reason typed inline, inline confirm)
 *   Stop Ignoring          issues unignore <folder> N              (ignored issues; reversible, no confirm)
 *   Fix in Problems        opens Problems filtered to the issue    (controller focus; nothing runs)
 *   Open Translate for N   opens Translate with that language chosen (hand-over, plan 4.6; nothing runs)
 *   (top block's button)   the fix of the first open issue: its card opens, then the same step as its button
 *   Add Ignore Lines, Add to Requirements, Apply Portuguese Name
 *                          issues fix <project> N --preview, then --apply from the confirm click
 *   Fix All Mechanical Issues
 *                          issues fix-all <project> --preview, then --apply from the one confirm click
 *   Add to Settings        projconf change --op add-resource (inline confirm; the tool's own settings)
 *   Point Resource at {folder}, Add {languages} to This Project
 *                          projconf change --op point-resource | add-locales (one click, backup, Undo; the tool's own
 *                          settings; the setup cards of the settings check; nothing is translated)
 *   Open File to Fix       opens the file a settings issue names, at its line (nothing runs)
 *   Close Fixed Reports    findings qa-close --dry-run, then for real (developer card; inline confirm)
 *
 * Every issue is one expander holding its own explanation, examples, fix and history; opening one
 * changes nothing elsewhere. A file fix writes into the project, so it needs the project's approval
 * (Allow Changes sits in the card) and its own confirm click; everything else writes only the tool's
 * record. No model runs from this tab: translating is done on Translate, which asks for itself. Every
 * op ends in something visible (a run, a confirm bar, a line in the card that owns the button, a switch
 * of tab, or a redraw).
 */
import { safe } from "../../errorReport";
import { onFailureRelease } from "./tabTrap";
import { causeCard } from "../../causes";
import * as fs from "fs";
import * as path from "path";

import { IssueEvent, IssuesDoc, isChange, isFix, isFixAll } from "../../checks/kinds/issues";
import { RepairsData } from "../../checks/kinds/repairs";
import { CheckResult, PrereqData, ProjectCheck, ProjectConfig, ProjectConfigChange } from "../../checks/types";
import { approvalName, approvalOpLine, approvalState, approvalSwitch, changeApproval } from "../approval";
import { StatusLevel } from "../status";
import { ControlSpec, TabContext, TabController } from "../tab";
import { stepped, stoppedIn } from "../steps";
import { UndoData, UndoOffer, backupRunOf, clearUndo, isUndoData, offerUndo, runUndo, undoKey, undoLine } from "../undo";
import {
  DISK_LIST_RULE, MIN_FIX_ALL, fixAllArgs, isActive, toolFixable, IssueDetailView, IssueNote, IssueRowView, IssuesState, addArgs, fixWritesTranslations, addResourceArgs, canIgnore, canMarkFixed,
  canUnignore, closeArgs, fieldLine, setupChangeArgs, fixArgs, formLanguages, historyOf, ignoreArgs, issueRows, languageNames, nextStep,
  noteArgs, noteText, oneIssueArgs, parseIssueFocus, relativeFile, rowLanguages, sampleViews, summaryLevel, syncArgs,
  trendView, undoArgs, unignoreArgs,
} from "./issuesModel";
import { buildQa, qaCloseArgs, qaCloseChanges } from "./problemsModel";
import { pinLog } from "../../pathLinks";

/** Every control of the tab, by inventory id (owner rule R34; the inventory test reads these). */
export const CONTROLS: ControlSpec[] = [
  // The list reads itself after every project check (the check kind); selecting a row reads one issue's history.
  { fn: "issues.list", label: "Issues", gate: "auto" },
  { fn: "issues.sync", label: "Update Issue List", gate: "write" },
  { fn: "issues.add", label: "Report an Issue", gate: "write" },
  { fn: "issues.note", label: "Save Note", gate: "write" },
  { fn: "issues.close", label: "Mark Fixed", gate: "write" },
  // A known, accepted problem: kept on the list under Ignored, no longer counted; reversible.
  { fn: "issues.ignore", label: "Ignore", gate: "write" },
  { fn: "issues.unignore", label: "Stop Ignoring", gate: "write" },
  // Undo on the line of Mark Fixed or Ignore (the tool's history; refused once a newer status change exists).
  { fn: "issues.undo", label: "Undo", gate: "write" },
  // The tool's own fix of a settings issue: preview, then the confirm click writes with a backup.
  { fn: "issues.fix", label: "Change Project File", gate: "write" },
  // Every tool fix of the open issues as one previewed and confirmed change.
  { fn: "issues.fix_all", label: "Fix All Mechanical Issues", gate: "write" },
  // The setup cards' buttons (Point Resource at the right folder, Add the languages): one change of the tool's own
  // settings copy with a backup and Undo (ops point-resource and add-locales); nothing is translated.
  { fn: "projconf.change", label: "Fix Project Setup", gate: "write" },
  // Moved from Problems: the tool's own bug reports are a developer matter, beside the project's issues.
  { fn: "findings.qa", label: "Reported Bugs", gate: "dev" },
  { fn: "findings.qa_close", label: "Close Fixed Reports", gate: "dev" },
];

/** What the tab remembers between calls (ctx.memory, cleared when another folder is opened). */
interface Memory {
  /** The expanded issues. */
  open: number[];
  focusSeq: number;
  /** The newest focus number handed over (Problems' issue link), applied with focusSeq. */
  focusNumber: number | null;
  /**
   * Full histories by issue number, each valid only for the list it was read beside (`at` of the issues check).
   * `at` "" is a history read before its issue was listed (just added): it takes the first list that has it.
   */
  history: Record<number, { at: string; events: IssueEvent[] }>;
  fixPreview: IssuesState["fixPreview"];
  /** Fix All: what the open question would change, the last result per issue, and a whole-batch line. */
  allPreview: IssuesState["allPreview"];
  allResult: IssuesState["allResult"];
  allNote: IssueNote | null;
  /** The tool's reason for a refused Allow Changes click. */
  approvalError: string | null;
  /** The issue whose card's Allow Changes was clicked: its run bar and any refusal show there. */
  approvalAt: number | null;
  formNote: IssueNote | null;
  detailNote: IssueNote | null;
  syncNote: IssueNote | null;
  /** The project check (`at`) whose sync failure Update Issue List has since repaired. */
  syncedAt: string | null;
  pending: IssuesState["pending"];
  busy: IssuesState["busy"];
  qaPreview: IssuesState["qaPreview"];
  qaNote: IssueNote | null;
  /** Tokens already issued per file and line, so a redraw does not ask the store again. */
  refs: Map<string, string>;
  /** The issue whose card offers Undo of the newest file fix (plan 9.8); null when none does. */
  undoAt: number | null;
}

/** The confirm data of each confirmable action (kept in the extension; only text goes to the screen). */
// Mark Fixed and Ignore are no longer here: they run on their click and offer Undo (plan 6b and 9.8).
type Pending = { kind: "qaClose"; count: number }
  | { kind: "fix"; number: number; choice: string; project: string; digest?: string }
  | { kind: "fixAll"; project: string; choices: string[]; digest: string }
  | { kind: "manifest"; number: number; files: string[] }
  | { kind: "setup"; number: number; op: string; value: string; label: string }
  | { kind: "approve"; name: string; allow: boolean };

/** The tab's memory, made on first use; fields are filled one by one so an older memory still works. */
function memoryOf(ctx: TabContext): Memory {
  const m = ctx.memory as Partial<Memory>;
  m.open ??= [];
  m.focusSeq ??= 0;
  m.focusNumber ??= null;
  m.history ??= {};
  m.fixPreview ??= null;
  m.undoAt ??= null;
  m.allPreview ??= null;
  m.allResult ??= null;
  m.allNote ??= null;
  m.approvalError ??= null;
  m.approvalAt ??= null;
  m.formNote ??= null;
  m.detailNote ??= null;
  m.syncNote ??= null;
  m.syncedAt ??= null;
  m.pending ??= null;
  m.busy ??= [];
  m.qaPreview ??= null;
  m.qaNote ??= null;
  m.refs ??= new Map();
  return m as Memory;
}

/** The newest usable data of a check: this run's, or the last good one beside a failure. */
function dataOf<T>(result: CheckResult<T> | null): T | null {
  if (!result) {
    return null;
  }
  return result.ok ? result.data : result.lastGood?.data || null;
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

/** Longest line of a project file shown in a card (a minified file would otherwise fill it). */
const MAX_LINE = 200;
/** Largest file read to show one of its lines. */
const MAX_READ = 2_000_000;

/** A settings evidence file as a token and its current line, or null when it is not a file on disk. */
function placeOf(ctx: TabContext, mem: Memory, file: string, line?: number): { ref: string; text?: string } | null {
  if (!ctx.project) {
    return null;
  }
  const absolute = path.join(ctx.project.folder, file);
  try {
    const stat = fs.statSync(absolute);
    // A folder (the bundle folder a rule names) cannot open in an editor.
    if (!stat.isFile()) {
      return null;
    }
    const text = line && stat.size <= MAX_READ ? fs.readFileSync(absolute, "utf8").split(/\r?\n/)[line - 1]?.trim().slice(0, MAX_LINE) : undefined;
    return { ref: refFor(ctx, mem, file, line), ...(text ? { text } : {}) };
  } catch {
    // Not there (removed since the check, or not a path): the card's sentence still says what to change.
    return null;
  }
}

/** The unavailable card for a missing folder, prerequisite or translation files; null when all are there. */
function unavailableFor(ctx: TabContext, prereq: PrereqData | null, check: ProjectCheck | null): IssuesState["unavailable"] | null {
  const t = ctx.t;
  // W9: Overview is gone. The Translate home shows a missing prerequisite with its fix; Setup > Languages chooses the
  // English file. Both are on other screens, so they open through the openScreen command.
  const home = { label: t("Open Translate"), command: "saropaTranslate.openScreen", arg: "translate" };
  // The section is named: Setup > Languages opens with its language sections closed.
  const languages = { label: t("Open Languages"), command: "saropaTranslate.openScreen", arg: ["languages", { section: "languages" }] };
  if (!ctx.project || prereq?.state === "no_folder") {
    return { title: t("No folder is open"), why: t("Open your app's folder to see its issues."),
      action: { label: t("Open Folder"), command: "vscode.openFolder" } };
  }
  // Python and the tool files are set up from the Translate home, which shows the full card with its fix.
  if (prereq && prereq.state !== "ok") {
    return { title: t("Not ready to check yet"), why: t("Something the check needs is missing. Translate shows what and how to fix it."), action: home };
  }
  // Issues come from the check of the translation files; without files there is nothing to record.
  if (check?.state === "no_files") {
    return { title: t("No translation files found"), why: t("Issues appear here once the folder has translation files."), action: languages };
  }
  return null;
}

/** The order rows are worth looking at: needing work first, then ignored, then fixed; broken before warnings; by number. */
function worstFirst(a: IssueRowView, b: IssueRowView): number {
  const group = (r: IssueRowView) => (r.status === "closed" ? 4 : r.status === "ignored" ? 2 : 0);
  const rank = (r: IssueRowView) => group(r) + (r.severity === "broken" ? 0 : 1);
  return rank(a) - rank(b) || a.number - b.number;
}

/** The empty summary of a list that was never read (an older tool sends no `ignored`: it reads as 0). */
const NO_SUMMARY: IssuesState["summary"] = { open: 0, reopened: 0, ignored: 0, closed: 0, broken: 0, warning: 0 };

/** The view model; see IssuesState. */
export function issuesState(ctx: TabContext): IssuesState {
  const mem = memoryOf(ctx);
  const pre = ctx.check<PrereqData>("prereq");
  const prereq = pre?.ok ? pre.data : null;
  const projectResult = ctx.check<ProjectCheck>("project");
  const check = dataOf(projectResult);
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  const result = ctx.check<IssuesDoc>("issues");
  const doc = dataOf(result);
  const names = languageNames(check, config);
  const rows = issueRows(doc, names).sort(worstFirst);
  const repairs = dataOf(ctx.check<RepairsData>("repairs"));
  const qa = ctx.dev && repairs?.qa ? buildQa(repairs.qa, (file) => refFor(ctx, mem, path.join(repairs.qa!.root, file))) : null;
  // The project check names the sync failure; Update Issue List clears it for that check.
  const syncLine = check?.issues_error?.line || null;
  const base: IssuesState = {
    status: "not_checked", checkedAt: null, stale: false,
    syncError: syncLine && projectResult && mem.syncedAt !== projectResult.at ? syncLine : null,
    summary: doc?.summary ? { ...NO_SUMMARY, ...doc.summary } : { ...NO_SUMMARY }, level: "ok",
    // The trend comes with the same list read; under a failure it is the last good list's, like the rows.
    trend: trendView(doc),
    issues: rows, languages: rowLanguages(rows), open: [], details: [], lead: null,
    approval: approvalState(ctx), approvalSwitch: approvalSwitch(ctx, (allow, name): Pending => ({ kind: "approve", name, allow })),
    approvalError: mem.approvalError, approvalAt: mem.approvalAt, translation: ctx.translation, fixPreview: mem.fixPreview,
    undo: issueUndo(ctx, mem),
    form: { languages: formLanguages(check, config, doc, names), note: mem.formNote },
    fixAll: fixAllOffer(rows), allPreview: mem.allPreview, allResult: mem.allResult, allNote: mem.allNote,
    notes: { detail: mem.detailNote, sync: mem.syncNote }, pending: mem.pending,
    focus: mem.focusNumber !== null ? { seq: mem.focusSeq, number: mem.focusNumber } : null,
    busy: mem.busy.slice(), dev: ctx.dev, qa, qaPreview: mem.qaPreview, qaNote: mem.qaNote,
  };
  base.level = summaryLevel(base.summary);
  const unavailable = unavailableFor(ctx, prereq, projectResult?.ok ? check : null);
  if (unavailable) {
    return { ...base, status: "unavailable", unavailable };
  }
  const filled = fill(ctx, mem, base, doc);
  if (!result) {
    // The list follows a successful project check only: a failed one leaves it unread, which is said
    // plainly instead of skeleton rows that would never fill.
    if (projectResult && !projectResult.ok) {
      return { ...filled, status: "failed",
        error: { line: ctx.t("The project check did not finish, so the issue list was not read."),
          // W9: the project check's failure card (with its fix) is on the Translate home, Overview's place before.
          fix: ctx.t("Translate shows why the check stopped. The list reads itself once the check passes."), log: null, logRef: null,
          cause: causeCard(ctx, projectResult.error?.cause) } };
    }
    return filled;
  }
  if (!result.ok) {
    const log = result.error?.log || null;
    return {
      ...filled, status: "failed", stale: filled.issues.length > 0, checkedAt: result.lastGood?.at || null,
      error: { line: result.error?.line || ctx.t("The issue list could not be read."),
        // The log is mentioned only where there is one to open.
        fix: log ? pinLog(ctx.t("Update Issue List reads the list again. If it still fails, [the log](log:last) says why."), ctx.ref(log))
          : ctx.t("Update Issue List reads the list again."), log, logRef: log ? ctx.ref(log) : null,
        cause: causeCard(ctx, result.error?.cause) },
    };
  }
  return { ...filled, status: base.level === "ok" ? "success" : "attention", checkedAt: result.at };
}

/** What Fix All would cover now: the count, and the issues whose fix needs a choice, in number order. */
function fixAllOffer(rows: IssueRowView[]): IssuesState["fixAll"] {
  const found = toolFixable(rows).slice().sort((a, b) => a.number - b.number);
  return { count: found.length,
    picks: found.filter((r) => r.fixChoices.length > 1).map((r) => ({ number: r.number, title: r.title, choices: r.fixChoices })) };
}

/**
 * The expanded issues of a usable list, each with what its card shows, and the lead issue of the top
 * block (the first open one in worst-first order), which needs the same facts to offer its fix.
 */
function fill(ctx: TabContext, mem: Memory, base: IssuesState, doc: IssuesDoc | null): IssuesState {
  if (!doc) {
    return base;
  }
  const at = ctx.check<IssuesDoc>("issues")?.at || "";
  const codes = formLanguages(dataOf(ctx.check<ProjectCheck>("project")), dataOf(ctx.check<ProjectConfig>("projconf")), doc,
    new Map()).map((l) => l.locale).join(", ");
  // What one issue's card (or the top block) shows; it reads files and issues tokens, so only for those.
  const detail = (row: IssueRowView): IssueDetailView => {
    const issue = doc.issues.find((i) => i.number === row.number)!;
    const held = mem.history[row.number];
    // A history read right after Report an Issue belongs to the first list that carries the new issue.
    if (held && held.at === "") {
      held.at = at;
    }
    const history = held && held.at === at ? held.events : null;
    const samples = sampleViews(issue.samples, (file, line) => refFor(ctx, mem, file, line), (file, line) => placeOf(ctx, mem, file, line));
    const next = nextStep(row, samples);
    // Where the card only explains an edit, its Open button goes to the file the tool named.
    if (next.kind === "settings" && row.fixFile) {
      next.ref = placeOf(ctx, mem, row.fixFile)?.ref || next.ref;
    }
    return { ...row, samples, events: historyOf(issue, history), fullHistory: !!history, note: issue.note || null,
      next, canClose: canMarkFixed(row), canIgnore: canIgnore(row), canUnignore: canUnignore(row),
      codes: row.rule === DISK_LIST_RULE && codes ? codes : null };
  };
  // Only expanded issues (and the one lead) are worked out: a long list stays cheap.
  const details = base.issues.filter((r) => mem.open.includes(r.number)).map(detail);
  // The rows are already worst first, so the first one still needing work is the next step of the tab.
  const first = base.issues.find((r) => isActive(r));
  const lead = first ? details.find((d) => d.number === first.number) || detail(first) : null;
  return { ...base, open: details.map((d) => d.number), details, lead };
}

/** The tab's count: open broken issues (the sidebar's number), or null before the list is read. The tool's
 * summary counts open and reopened issues only, so an ignored broken issue never adds to it. */
function brokenCount(ctx: TabContext): number | null {
  const doc = dataOf(ctx.check<IssuesDoc>("issues"));
  return doc?.summary ? doc.summary.broken : null;
}

// ---- actions -------------------------------------------------------------------

/** Plain-object args from the screen: a record, or an empty one for anything else. */
function record(args: unknown): Record<string, unknown> {
  return args && typeof args === "object" && !Array.isArray(args) ? args as Record<string, unknown> : {};
}

/** The listed issue named by args.number, or null (numbers the screen made up are ignored). */
function rowOf(ctx: TabContext, args: unknown): IssueRowView | null {
  const n = record(args).number;
  return typeof n === "number" ? issuesState(ctx).issues.find((r) => r.number === n) || null : null;
}

/** Mark a part busy and redraw at once, so the click shows before the run starts. */
function startBusy(ctx: TabContext, mem: Memory, part: IssuesState["busy"][number]): void {
  if (!mem.busy.includes(part)) {
    mem.busy.push(part);
  }
  ctx.refresh();
}

/** End a part's busy look. */
function endBusy(mem: Memory, part: IssuesState["busy"][number]): void {
  mem.busy = mem.busy.filter((p) => p !== part);
}

/** The part of a run's outcome a result note is made from. */
type NoteSource = { json: unknown; summary: string; log: string | null };

/** A failed run's note. Fix: it said "The log says why" with no Open Log; the log now travels with it. */
function failedNote(ctx: TabContext, out: NoteSource): IssueNote {
  return { code: "failed", text: out.summary, ...(out.log ? { logRef: ctx.ref(out.log) } : {}) };
}

/** The note of a change answer: done (with the code given), refused with the tool's own line, or failed. */
function changeNote(ctx: TabContext, out: NoteSource, done: IssueNote): IssueNote {
  if (isChange(out.json)) {
    return out.json.ok ? done : { code: "refused", text: out.json.reason || out.summary };
  }
  return failedNote(ctx, out);
}

/** An issue was expanded: show its card at once and read its full history (read only, by itself). */
async function select(ctx: TabContext, args: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  const row = rowOf(ctx, args);
  if (!row || !ctx.project) {
    // A number no longer listed (fixed and dropped meanwhile): the card says so.
    mem.detailNote = { code: "gone" };
    ctx.refresh();
    return;
  }
  if (!mem.open.includes(row.number)) {
    mem.open.push(row.number);
  }
  // The card opens at once, with the dates already known; the full history follows.
  ctx.refresh();
  await readHistory(ctx, row.number);
}

/**
 * Read one issue's full history (read only, by itself) unless the one held is for this list. Every path that
 * opens a card comes here. *listed* false: the issue was just added and no list carries it yet.
 */
async function readHistory(ctx: TabContext, number: number, listed = true): Promise<void> {
  const mem = memoryOf(ctx);
  const at = listed ? ctx.check<IssuesDoc>("issues")?.at || "" : "";
  if (!ctx.project || (listed && mem.history[number]?.at === at)) {
    return;
  }
  const out = await ctx.run({ label: ctx.t("Reading the issue's history"), script: "translate", args: oneIssueArgs(ctx.project.folder, number),
    log: "onFailure", auto: true, resultInTab: true, anchor: anchorFor(number) });
  const doc = out.json as IssuesDoc | null;
  const events = doc && doc.schema === "issues.v1" && Array.isArray(doc.issues) ? doc.issues.find((i) => i.number === number)?.events : null;
  if (out.ok && Array.isArray(events)) {
    mem.history[number] = { at, events };
  } else if (mem.open.includes(number) && (mem.detailNote?.number !== number || mem.detailNote.code === "history")) {
    // The dates stay; the line says the full history could not be read. Its own code: no button on the
    // card repeats this read, so the retry is opening the issue again. A step's own result is never replaced.
    mem.detailNote = { code: "history", text: out.summary, number };
  }
  ctx.refresh();
}

/** Update Issue List: the tool runs the project check, which updates the record; then the list is read again. */
async function sync(ctx: TabContext): Promise<void> {
  const mem = memoryOf(ctx);
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  mem.syncNote = null;
  startBusy(ctx, mem, "sync");
  const out = await ctx.run({ label: ctx.t("Updating the issue list"), script: "translate", args: syncArgs(ctx.project.folder),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "sync");
  mem.syncNote = changeNote(ctx, out, { code: "synced" });
  if (mem.syncNote.code === "synced") {
    // The failure line belonged to the project check already shown; it is repaired for that check.
    mem.syncedAt = ctx.check("project")?.at || null;
  }
  ctx.requestCheck("issues", "issue list updated");
  ctx.refresh();
}

/** Report an Issue: one hand-made issue about one text, checked here before the tool is asked. */
async function add(ctx: TabContext, args: unknown): Promise<void> {
  // Fix: the add and the new card's history read are one action, but Stop during the add still started the
  // history read. With the stepped context a Stop ends the whole action (steps.ts).
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  const a = record(args);
  const t = ctx.t;
  const languages = issuesState(ctx).form.languages;
  const locale = typeof a.locale === "string" ? a.locale : "";
  const file = fieldLine(a.file);
  const key = fieldLine(a.key);
  const title = fieldLine(a.title);
  const note = typeof a.note === "string" && a.note.trim() ? noteText(a.note) : null;
  // Each refusal names the one field to correct, in the form's own card (never a pop-up).
  let invalid: string | null = null;
  if (!ctx.project) {
    invalid = t("Open your app's folder first.");
  } else if (!languages.some((l) => l.locale === locale)) {
    invalid = t("Pick the language of the text.");
  } else if (!file || !relativeFile(file)) {
    invalid = t("Type the translation file as a path inside the project folder, for example lib/l10n/app_de.arb.");
  } else if (!key) {
    invalid = t("Type the text's name as the translation file has it, on one line.");
  } else if (!title) {
    invalid = t("Say in one short line what is wrong.");
  } else if (typeof a.note === "string" && a.note.trim() && !note) {
    // Fix (rule 7.11): the line said only that the note was too long, with no act. It now names the act that clears it.
    invalid = t("The note is too long. Shorten it, then press Save Note again.");
  }
  if (invalid) {
    mem.formNote = { code: "invalid", text: invalid };
    ctx.refresh();
    return;
  }
  mem.formNote = null;
  startBusy(ctx, mem, "form");
  const out = await ctx.run({ label: t("Adding the issue"), script: "translate", resultInTab: true, log: "onFailure",
    args: addArgs(ctx.project!.folder, { resource: relativeFile(file!)!, key: key!, locale, title: title!, note }) });
  endBusy(mem, "form");
  const number = isChange(out.json) ? out.json.issue?.number : undefined;
  mem.formNote = changeNote(ctx, out, { code: "added", number });
  const added = mem.formNote.code === "added" && number ? number : null;
  if (added) {
    // The new issue opens, so it is seen in the list.
    mem.open.push(added);
    mem.detailNote = null;
  }
  ctx.requestCheck("issues", "issue added");
  ctx.refresh();
  // Fix: a card opened by adding never read its history, since nothing "picked" it. After Stop the read is not
  // tried: it would only come back skipped and put "Stopped." in the card as a history failure.
  if (added && !stoppedIn(ctx)) {
    await readHistory(ctx, added, false);
  }
}

/** Save Note: replace the selected issue's note. */
async function note(ctx: TabContext, args: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  const row = rowOf(ctx, args);
  if (!row || !ctx.project) {
    mem.detailNote = { code: "gone" };
    ctx.refresh();
    return;
  }
  const typed = record(args).text;
  let text = noteText(typed);
  // Fix: a note could never be cleared. An emptied box over a saved note saves the empty note.
  const saved = dataOf(ctx.check<IssuesDoc>("issues"))?.issues.find((i) => i.number === row.number)?.note;
  if (text === null && saved && typeof typed === "string" && !typed.trim()) {
    text = "";
  }
  if (text === null) {
    mem.detailNote = { code: "empty", number: row.number };
    ctx.refresh();
    return;
  }
  mem.detailNote = null;
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Saving the note"), script: "translate", args: noteArgs(ctx.project.folder, row.number, text),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  mem.detailNote = { ...changeNote(ctx, out, { code: "noted" }), number: row.number };
  // The history gained a note event: it is read again when the issue is next opened.
  delete mem.history[row.number];
  ctx.requestCheck("issues", "note saved");
  ctx.refresh();
}

/**
 * Mark Fixed: only a hand-made, open issue; it runs on its click and the card offers Undo.
 *
 * Fix (plan 6b and 9.8, owner ruling): this asked first in an inline bar, although the change can be taken back.
 * The tool now names the history record it wrote (issues-change.v1 event_id), and `issues undo` restores the
 * status the issue had, refusing when anything changed it since.
 */
async function askClose(ctx: TabContext, args: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  const row = rowOf(ctx, args);
  if (!row) {
    mem.detailNote = { code: "gone" };
    ctx.refresh();
    return;
  }
  // The tool refuses an automatic issue (it closes by itself); the card says so instead of asking.
  if (!canMarkFixed(row)) {
    mem.detailNote = { code: "refused", text: ctx.t("This issue closes by itself when the check that found it passes."), number: row.number };
    ctx.refresh();
    return;
  }
  mem.detailNote = null;
  await close(ctx, row.number);
}

/** Mark Fixed on its click; a done change offers Undo in the issue's card. */
async function close(ctx: TabContext, number: number): Promise<void> {
  const mem = memoryOf(ctx);
  mem.pending = null;
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  const folder = ctx.project.folder;
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Marking the issue fixed"), script: "translate", args: closeArgs(folder, number),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  mem.detailNote = { ...changeNote(ctx, out, { code: "closed" }), number };
  offerRecordUndo(ctx, mem, folder, number, out.json, ctx.t("Issue {number} was marked fixed.", { number }),
    ctx.t("Undone: issue {number} is back as it was.", { number }));
  delete mem.history[number];
  ctx.requestCheck("issues", "issue closed");
  ctx.refresh();
}

/**
 * Offer Undo of a Mark Fixed or Ignore in the issue's card (plan 6b and 9.8). The issue history is the backup: the
 * change names the event it wrote, and `issues undo` takes back exactly that event, refusing when the issue changed
 * since. No event (a refusal or a failed run): nothing to undo, and an older Undo of this card no longer applies.
 */
function offerRecordUndo(ctx: TabContext, mem: Memory, folder: string, number: number, json: unknown, text: string, done: string): void {
  const event = (json as { ok?: unknown; event_id?: unknown } | null);
  const id = event?.ok === true && typeof event.event_id === "number" ? event.event_id : null;
  if (id === null) {
    clearUndo(ctx, anchorFor(number));
    return;
  }
  offerTabUndo(ctx, mem, number, { run: `issue-${number}-event-${id}`, project: folder, recheck: ["issues"],
    command: undoArgs(folder, number, id), text, done });
}

/** Longest ignore reason the card accepts: one short line (the tool takes up to 500 characters). */
const MAX_REASON = 300;

/**
 * Ignore: an open issue with a typed reason; it runs on its click and the card offers Undo.
 *
 * Fix (plan 6b and 9.8): the typed reason and the Ignore button were followed by a second question, although the
 * ignore is taken back exactly by `issues undo` (and Stop Ignoring stays the way back later).
 */
async function askIgnore(ctx: TabContext, args: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  const row = rowOf(ctx, args);
  if (!row) {
    mem.detailNote = { code: "gone" };
    ctx.refresh();
    return;
  }
  // Closed or already ignored: the tool would refuse it, so the card says why instead of asking.
  if (!canIgnore(row)) {
    mem.detailNote = { code: "refused", text: row.status === "ignored" ? ctx.t("This issue is already ignored.") : ctx.t("This issue is already closed."),
      number: row.number };
    ctx.refresh();
    return;
  }
  const reason = fieldLine(record(args).reason, MAX_REASON);
  // The reason is what makes an ignore reviewable later; without one nothing is asked or written.
  if (!reason) {
    mem.detailNote = { code: "invalid", text: ctx.t("Say in one short line why this issue is ignored."), number: row.number };
    ctx.refresh();
    return;
  }
  mem.detailNote = null;
  await ignore(ctx, row.number, reason);
}

/** Ignore on its click; a done change offers Undo in the issue's card. */
async function ignore(ctx: TabContext, number: number, reason: string): Promise<void> {
  const mem = memoryOf(ctx);
  mem.pending = null;
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  const folder = ctx.project.folder;
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Ignoring the issue"), script: "translate", args: ignoreArgs(folder, number, reason),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  mem.detailNote = { ...changeNote(ctx, out, { code: "ignored" }), number };
  offerRecordUndo(ctx, mem, folder, number, out.json, ctx.t("Issue {number} was ignored.", { number }),
    ctx.t("Undone: issue {number} counts as open again.", { number }));
  // The history gained an ignored event: it is read again when the issue is next opened.
  delete mem.history[number];
  ctx.requestCheck("issues", "issue ignored");
  ctx.refresh();
}

/** Stop Ignoring: reversible (Ignore again), so it runs on its click without a question. */
async function unignore(ctx: TabContext, args: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  const row = rowOf(ctx, args);
  if (!row || !ctx.project) {
    mem.detailNote = { code: "gone" };
    ctx.refresh();
    return;
  }
  // Not ignored (changed meanwhile): the tool would refuse; the card says so.
  if (!canUnignore(row)) {
    mem.detailNote = { code: "refused", text: ctx.t("This issue is not ignored."), number: row.number };
    ctx.refresh();
    return;
  }
  mem.detailNote = null;
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Restoring the issue"), script: "translate", args: unignoreArgs(ctx.project.folder, row.number),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  mem.detailNote = { ...changeNote(ctx, out, { code: "unignored" }), number: row.number };
  delete mem.history[row.number];
  ctx.requestCheck("issues", "issue restored");
  ctx.refresh();
}

/** The slot of one issue's card: its run bar, question and result render there. 0 is Fix All's own slot. */
function anchorFor(number: number): string {
  return number ? `issue-${number}` : "fixall";
}

/**
 * The expanded issue named by args.number, or the lead issue (the top block offers its fix while its card
 * is still closed), or null: a button exists only for those.
 */
function detailOf(ctx: TabContext, args: unknown): IssueDetailView | null {
  const n = record(args).number;
  const state = issuesState(ctx);
  return state.details.find((d) => d.number === n) || (state.lead && state.lead.number === n ? state.lead : null);
}

/** Fix in Problems: open the tab where texts are edited, filtered to the issue. */
function goFix(ctx: TabContext, args: unknown): void {
  const next = detailOf(ctx, args)?.next;
  // Only an expanded issue; a host without cross-tab opening still answers with a redraw.
  if (next?.kind !== "problems" || !ctx.open) {
    ctx.refresh();
    return;
  }
  ctx.open("problems", Object.keys(next.focus).length ? next.focus : undefined);
}

/** The name a write is run under (approval is recorded by registered name), or null after saying why not. */
function writeProject(ctx: TabContext, mem: Memory, number: number): string | null {
  const name = approvalName(ctx) || ctx.project?.folder || null;
  if (!name || approvalState(ctx) !== "ok_or_unknown") {
    mem.detailNote = { code: "refused", text: ctx.t("Changes to this project are not allowed, so nothing changed."), number };
    ctx.refresh();
    return null;
  }
  return name;
}

/** The Undo line of the newest file fix and its issue, or null (plan 6b and 9.8). */
function issueUndo(ctx: TabContext, mem: Memory): IssuesState["undo"] {
  const line = mem.undoAt !== null ? undoLine(ctx, anchorFor(mem.undoAt)) : null;
  return line && mem.undoAt !== null ? { number: mem.undoAt, line } : null;
}

/**
 * A file fix: the tool previews the changed lines (nothing written), then writes exactly those lines.
 *
 * Fix (plan 6b, owner ruling): the preview opened a confirm bar although the write keeps a backup that
 * restore can put back. The fix now writes on its click (the preview's digest still ties the write to the
 * lines the tool planned), and the issue's card offers Undo of exactly that run (applyFix).
 */
async function askFix(ctx: TabContext, args: unknown): Promise<void> {
  // A preview, then the write: Stop on the preview keeps the write from starting (steps.ts).
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  const d = detailOf(ctx, args);
  const wanted = record(args).choice;
  // Only a choice the tool offered for this issue ever reaches the command.
  const choice = d?.next.kind === "settings" ? d.next.choices.find((c) => c === wanted) || null : null;
  if (!d || !choice) {
    mem.detailNote = { code: "gone", number: d?.number };
    ctx.refresh();
    return;
  }
  const project = writeProject(ctx, mem, d.number);
  if (!project) {
    return;
  }
  mem.detailNote = null;
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Previewing the fix"), script: "translate", args: fixArgs(project, d.number, choice, false),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  const doc = isFix(out.json) ? out.json : null;
  if (!doc || !doc.ok) {
    mem.detailNote = doc ? { code: "refused", text: doc.reason || out.summary, number: d.number }
      : { ...failedNote(ctx, out), number: d.number };
    ctx.refresh();
    return;
  }
  // The result is shown in the issue's card: a card collapsed during the preview opens again, or nobody sees it.
  if (!mem.open.includes(d.number)) {
    mem.open.push(d.number);
  }
  await applyFix(ctx, { kind: "fix", number: d.number, choice, project, digest: doc.digest || undefined });
}

/** The confirmed file fix; the project check that follows rechecks the rule. */
async function applyFix(ctx: TabContext, data: Extract<Pending, { kind: "fix" }>): Promise<void> {
  const mem = memoryOf(ctx);
  mem.pending = null;
  mem.fixPreview = null;
  // The rule decides whether the write touches translation files (read before the card redraws).
  const rule = issuesState(ctx).issues.find((r) => r.number === data.number)?.rule;
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Writing the fix"), script: "translate", args: fixArgs(data.project, data.number, data.choice, true, data.digest),
    // Hardening: this marked every language as written. Most fixes (hub/issues/setting_fixes.py) write ignore
    // files, requirements.txt and a "pt" label in source or config files, never a target language's
    // translation file. The ARB line-ending fix does rewrite catalogs, so it alone declares every language
    // (fixWritesTranslations); test_setting_fixes pins that list, so a new fix must revisit this.
    writesProject: true, writesLocales: fixWritesTranslations(rule) ? "all" : [], log: "always", resultInTab: true });
  endBusy(mem, "detail");
  const doc = isFix(out.json) ? out.json : null;
  // A fix that left a step by hand is never reported as done; one that says its own result (count and next
  // step) shows that sentence and one link per changed file instead of the generic line.
  mem.detailNote = doc?.ok ? (doc.left ? { code: "partial", text: doc.left, number: data.number } : {
    code: "fixed", number: data.number, ...(doc.done ? { text: doc.done } : {}),
    ...(doc.files?.length ? { refs: doc.files.map((file) => ({ label: file, ref: refFor(ctx, mem, file) })) } : {}) })
    : doc ? { code: "refused", text: doc.reason || out.summary, number: data.number } : { ...failedNote(ctx, out), number: data.number };
  // Plan 6b and 9.8: the fix kept a backup with its Undo record (issues-fix.v1 backup_run), so the issue's
  // card offers Undo of exactly that run. Without one (refused, or no record) there is nothing to take back.
  const run = doc?.ok && doc.applied ? backupRunOf(out.json) : null;
  // A write without a backup run ends the card's older Undo line: it no longer speaks of the newest write.
  if (!run && doc?.ok && doc.applied) {
    clearUndo(ctx, anchorFor(data.number));
  }
  if (run) {
    // One Undo per tab: the newest fix is the one offered, so an older card's line goes.
    if (mem.undoAt !== null && mem.undoAt !== data.number) {
      clearUndo(ctx, anchorFor(mem.undoAt));
    }
    mem.undoAt = data.number;
    const files = new Set(doc!.changes.map((c) => c.file)).size;
    offerUndo(ctx, anchorFor(data.number), { run, project: data.project, recheck: ["project"],
      text: ctx.t("Changed {lines} lines in {files} files. The old files are kept as a backup.", { lines: doc!.changes.length, files }),
      done: ctx.t("Undone: the files are back as they were before the fix.") });
  }
  ctx.refresh();
}

/**
 * Fix All Mechanical Issues: one preview of every tool fix (nothing written), then the write on the same click.
 *
 * Fix (plan 6b and 9.8, owner ruling): the preview opened a confirm bar although the batch can be taken back. The
 * tool now keeps one whole-file run of every file the batch changes, the tool's copy of the settings included
 * (issues-fix-all.v1 `backup_run`), so the summary card offers one Undo of the whole batch instead. The preview's
 * digest still ties the write to exactly what the tool planned.
 */
async function askFixAll(ctx: TabContext, args: unknown): Promise<void> {
  // A preview, then the write: Stop on the preview keeps the write from starting (steps.ts).
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  const rows = toolFixable(issuesState(ctx).issues);
  mem.allNote = null;
  mem.allResult = null;
  mem.allPreview = null;
  // The button exists only with two or more fixes; the list may have changed since it was drawn.
  if (rows.length < MIN_FIX_ALL) {
    mem.allNote = { code: "refused", text: ctx.t("Fewer than two fixes are open now, so nothing changed.") };
    ctx.refresh();
    return;
  }
  const project = approvalName(ctx) || ctx.project?.folder || null;
  if (!project || approvalState(ctx) !== "ok_or_unknown") {
    mem.allNote = { code: "refused", text: ctx.t("Changes to this project are not allowed, so nothing changed.") };
    ctx.refresh();
    return;
  }
  const picked = record(record(args).choices);
  // Only a choice the tool offered for that issue reaches the command; anything else is its default.
  const choices = rows.filter((r) => r.fixChoices.length > 1).sort((a, b) => a.number - b.number)
    .map((r) => `${r.number}=${r.fixChoices.find((c) => c === picked[String(r.number)]) || r.fixChoices[0]}`);
  startBusy(ctx, mem, "all");
  const out = await ctx.run({ label: ctx.t("Previewing the fixes"), script: "translate", args: fixAllArgs(project, false, choices),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "all");
  const doc = isFixAll(out.json) ? out.json : null;
  if (!doc || !doc.ok) {
    mem.allNote = doc ? { code: "refused", text: doc.reason || out.summary } : failedNote(ctx, out);
    ctx.refresh();
    return;
  }
  const planned = doc.items.filter((i) => i.status === "planned");
  // Fix: the issues can close between the list read and the press; an empty answer drew an empty list.
  if (!doc.items.length) {
    mem.allNote = { code: "refused", text: ctx.t("No open issue has a fix the tool can make now, so nothing changed. The list is being checked again.") };
    ctx.requestCheck("issues", "no fix left");
    ctx.refresh();
    return;
  }
  // Nothing to write: each issue says why, where the button is.
  if (!planned.length || !doc.digest) {
    mem.allResult = doc.items;
    ctx.refresh();
    return;
  }
  await applyFixAll(ctx, { kind: "fixAll", project, choices, digest: doc.digest });
}

/** Fix All's write: the tool writes only the previewed plan, answers per issue, and names the run Undo takes back. */
async function applyFixAll(ctx: TabContext, data: Extract<Pending, { kind: "fixAll" }>): Promise<void> {
  const mem = memoryOf(ctx);
  mem.pending = null;
  mem.allPreview = null;
  const wroteTranslations = toolFixable(issuesState(ctx).issues).some((r) => fixWritesTranslations(r.rule));
  startBusy(ctx, mem, "all");
  const out = await ctx.run({ label: ctx.t("Writing the fixes"), script: "translate", args: fixAllArgs(data.project, true, data.choices, data.digest),
    // The same fixes as one issue's Fix (see applyFix): a translation file is written only by the ARB
    // line-ending fix, which declares every language.
    writesProject: true, writesLocales: wroteTranslations ? "all" : [], log: "always", resultInTab: true });
  endBusy(mem, "all");
  const doc = isFixAll(out.json) ? out.json : null;
  if (doc?.ok) {
    mem.allResult = doc.items;
  } else {
    mem.allNote = doc ? { code: "refused", text: doc.reason || out.summary } : failedNote(ctx, out);
  }
  // Plan 6b and 9.8: the batch's one backup run is offered as Undo in the summary card (anchor "fixall"), which
  // puts back every project file and the tool's settings copy it changed, or refuses when one changed since.
  const run = doc?.ok && doc.applied ? backupRunOf(out.json) : null;
  if (run) {
    offerTabUndo(ctx, mem, 0, { run, project: data.project, recheck: ["projconf", "project"],
      text: ctx.t("The files and settings before these fixes are kept as a backup."),
      done: ctx.t("Undone: the files and settings are back as they were before the fixes.") });
  } else if (doc?.ok && doc.applied) {
    // Written without a run (its record failed): an older Undo line no longer speaks of the newest write.
    clearUndo(ctx, anchorFor(0));
  }
  // A settings item changes only the tool's copy, which a project write does not announce.
  ctx.requestCheck("projconf", "project setting changed");
  ctx.requestCheck("project", "issues fixed");
  ctx.refresh();
}

/** What Fix N Problems' project-file step did: how many file fixes it wrote, the backup run, or why it wrote none. */
export interface ProjectFilesOutcome { applied: number; run: string | null; refused: string | null }

/**
 * The project-file fixes (ignore lines, requirements, Portuguese name, settings) as ONE step of Fix N Problems on the
 * Problems screen. Same rule as Fix All here: the tool previews, then writes only the previewed plan (digest), and keeps
 * one backup run. Unlike applyFixAll it touches none of this tab's cards: the caller (problems.ts) folds the backup run
 * into its own single Undo, so the owner sees one result and one Undo for the whole click, never a second line here.
 * A fix with a choice takes the tool's default (first) choice: a person who wants another opens the issue's own card.
 */
export async function fixProjectFiles(ctx: TabContext): Promise<ProjectFilesOutcome> {
  // Preview then write: two runs, so a Stop in the preview must keep the write from starting. The caller's stepped
  // context is returned as is, so a Stop anywhere in Fix N Problems also ends this step.
  ctx = stepped(ctx);
  const rows = toolFixable(issuesState(ctx).issues);
  // Nothing to fix is not an error: the step simply has no part in the click.
  if (!rows.length) {
    return { applied: 0, run: null, refused: null };
  }
  const project = approvalName(ctx) || ctx.project?.folder || null;
  if (!project || approvalState(ctx) !== "ok_or_unknown") {
    return { applied: 0, run: null, refused: ctx.t("Changes to this project are not allowed, so no project file was changed.") };
  }
  const choices = rows.filter((r) => r.fixChoices.length > 1).sort((a, b) => a.number - b.number)
    .map((r) => `${r.number}=${r.fixChoices[0]}`);
  const preview = await ctx.run({ label: ctx.t("Previewing the project file fixes"), script: "translate", args: fixAllArgs(project, false, choices),
    log: "onFailure", resultInTab: true });
  const planned = isFixAll(preview.json) ? preview.json : null;
  if (!planned || !planned.ok) {
    return { applied: 0, run: null, refused: planned ? planned.reason || preview.summary : preview.summary };
  }
  // The digest ties the write to exactly this plan; with nothing planned there is nothing to write.
  const todo = planned.items.filter((i) => i.status === "planned");
  if (!todo.length || !planned.digest) {
    return { applied: 0, run: null, refused: null };
  }
  const out = await ctx.run({ label: ctx.t("Writing the project file fixes"), script: "translate", args: fixAllArgs(project, true, choices, planned.digest),
    // The same declaration as Fix All: a translation file is written only by the ARB line-ending fix.
    writesProject: true, writesLocales: rows.some((r) => fixWritesTranslations(r.rule)) ? "all" : [], log: "always", resultInTab: true });
  const done = isFixAll(out.json) ? out.json : null;
  // A settings item changes only the tool's copy, which a project write does not announce.
  ctx.requestCheck("projconf", "project setting changed");
  ctx.requestCheck("project", "issues fixed");
  if (!done || !done.ok) {
    return { applied: 0, run: null, refused: done ? done.reason || out.summary : out.summary };
  }
  return { applied: done.applied ? todo.length : 0, run: done.applied ? backupRunOf(out.json) : null, refused: null };
}

/**
 * Offer Undo in one card of this tab (0: the summary card's Fix All). One Undo per tab, as everywhere on this tab:
 * the newest write is the one offered, so an older card's line goes.
 */
function offerTabUndo(ctx: TabContext, mem: Memory, number: number, offer: UndoOffer): void {
  if (mem.undoAt !== null && mem.undoAt !== number) {
    clearUndo(ctx, anchorFor(mem.undoAt));
  }
  mem.undoAt = number;
  offerUndo(ctx, anchorFor(number), offer);
}

/**
 * Add to Settings: the left-out manifest files go into the tool's own settings on this click, in one change.
 *
 * Fix (plan 6b and 9.8): it asked first in an inline bar and then ran one change per file, so no single backup
 * covered the whole step. `add-resources` adds every file in one change that backs up the tool's copy first
 * (project-config-change.v1 `backup_run`), and the issue's card offers Undo of exactly that change.
 */
async function askManifest(ctx: TabContext, args: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  const d = detailOf(ctx, args);
  if (d?.next.kind !== "manifest" || !ctx.project) {
    mem.detailNote = { code: "gone", number: d?.number };
    ctx.refresh();
    return;
  }
  mem.detailNote = null;
  await addManifest(ctx, { kind: "manifest", number: d.number, files: d.next.files });
}

/** Add to Settings' one change; the issue's card says what happened and offers Undo of it. */
async function addManifest(ctx: TabContext, data: Extract<Pending, { kind: "manifest" }>): Promise<void> {
  const mem = memoryOf(ctx);
  mem.pending = null;
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  const folder = ctx.project.folder;
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Adding the files to the settings"), script: "translate",
    args: addResourceArgs(folder, data.files), log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  const doc = out.json as (ProjectConfigChange & { backup_run?: unknown; refused?: { reason?: string }[] }) | null;
  if (out.reason === "cancel") {
    // Stopped: the run bar in this card says so; nothing was changed (the tool writes the copy at the end).
    mem.detailNote = null;
  } else if (!out.ok) {
    mem.detailNote = doc?.refused?.[0]?.reason ? { code: "refused", text: doc.refused[0].reason, number: data.number }
      : { ...failedNote(ctx, out), number: data.number };
  } else {
    // A project with its own settings file is checked from that file: the change counts only after
    // Save to Project, so the card says so instead of reporting the issue as fixed.
    mem.detailNote = { code: doc?.needs_save !== false ? "unsaved" : "fixed", number: data.number };
    const run = backupRunOf(out.json);
    if (run) {
      // toolCopyOnly: the change wrote only the tool's settings copy (no approval asked), so its Undo asks none.
      offerTabUndo(ctx, mem, data.number, { run, project: approvalName(ctx) || folder, recheck: ["projconf", "project"],
        toolCopyOnly: true,
        text: ctx.t("The settings before this change are kept as a backup."),
        done: ctx.t("Undone: the files are left out of the settings again.") });
    }
  }
  ctx.requestCheck("projconf", "project setting changed");
  ctx.requestCheck("project", "project setting changed");
  ctx.refresh();
}

/**
 * A setup card's button (Point Resource at {folder}, Add {languages} to This Project): the one settings change the tool
 * named for this issue runs on this click. The op and value are read from the open list, never from the screen, so a
 * stale or forged button cannot run another change. Nothing is translated and the project is not written.
 */
async function askSetup(ctx: TabContext, args: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  const d = detailOf(ctx, args);
  if (d?.next.kind !== "setup" || !ctx.project) {
    // The list changed between the draw and the click: say so in the card (a click is never silent).
    mem.detailNote = { code: "gone", number: d?.number };
    ctx.refresh();
    return;
  }
  mem.detailNote = null;
  await addSetup(ctx, { kind: "setup", number: d.number, op: d.next.op, value: d.next.value, label: d.next.label });
}

/** The setup change's one run; the issue's card says what happened and offers Undo of exactly that change. */
async function addSetup(ctx: TabContext, data: Extract<Pending, { kind: "setup" }>): Promise<void> {
  const mem = memoryOf(ctx);
  mem.pending = null;
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  const folder = ctx.project.folder;
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Changing the project's settings"), script: "translate",
    args: setupChangeArgs(folder, data.op, data.value), log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  const doc = out.json as (ProjectConfigChange & { backup_run?: unknown; refused?: { reason?: string }[] }) | null;
  if (out.reason === "cancel") {
    // Stopped: the run bar in this card says so; nothing was changed (the tool writes the copy at the end).
    mem.detailNote = null;
  } else if (!out.ok) {
    // A refusal names its reason (the folder or language is no longer there); a failure links its log.
    mem.detailNote = doc?.refused?.[0]?.reason ? { code: "refused", text: doc.refused[0].reason, number: data.number }
      : { ...failedNote(ctx, out), number: data.number };
  } else {
    // A project with its own settings file is checked from that file: the change counts only after Save to Project.
    mem.detailNote = { code: doc?.needs_save !== false ? "unsaved" : "fixed", number: data.number };
    const run = backupRunOf(out.json);
    if (run) {
      // toolCopyOnly: the change wrote only the tool's settings copy (no approval asked), so its Undo asks none.
      offerTabUndo(ctx, mem, data.number, { run, project: approvalName(ctx) || folder, recheck: ["projconf", "project"],
        toolCopyOnly: true,
        text: ctx.t("The settings before this change are kept as a backup."),
        done: ctx.t("Undone: the settings are back as they were.") });
    }
  }
  ctx.requestCheck("projconf", "project setting changed");
  ctx.requestCheck("project", "project setting changed");
  ctx.refresh();
}

/**
 * Translate N Texts: hands over to Translate with this one language as the run's scope (plan 4.6, the same
 * as Overview's). Nothing runs and nothing is written here; Translate shows the count and asks for itself.
 * It used to start a run from this card, which was a second place to translate with its own question.
 */
function goTranslate(ctx: TabContext, args: unknown): void {
  const next = detailOf(ctx, args)?.next;
  // Only an issue of untranslated texts, in a build that translates; anything else is still answered.
  if (next?.kind !== "translate" || !ctx.translation || !ctx.open) {
    memoryOf(ctx).detailNote = { code: "gone" };
    ctx.refresh();
    return;
  }
  ctx.open("translate", { locale: next.locale });
}

/** Expand an issue and have the screen bring it into view (a new focus sequence is applied once). */
function showIssue(mem: Memory, number: number): void {
  if (!mem.open.includes(number)) {
    mem.open.push(number);
  }
  mem.focusNumber = number;
  mem.focusSeq += 1;
}

/**
 * The top block's button for a fix that works inside the issue's card (or that has no button of its own):
 * the card opens and scrolls into view first, so the question, the run and the result are seen where they
 * belong; then the same step as the card's button. A settings fix with a choice is never picked for the
 * person: the card opens with its picker.
 */
async function leadFix(ctx: TabContext, args: unknown): Promise<void> {
  // Fix: the fix step and the history read after it are one action, but Stop during the fix still started the
  // read. With the stepped context a Stop ends the whole action (steps.ts); the helpers share it.
  ctx = stepped(ctx);
  const mem = memoryOf(ctx);
  const row = issuesState(ctx).lead;
  // The list can change between the draw and the click: only the issue the button was drawn for is fixed.
  if (!row || record(args).number !== row.number) {
    mem.detailNote = { code: "gone" };
    ctx.refresh();
    return;
  }
  showIssue(mem, row.number);
  const next = row.next;
  if (next.kind === "manifest") {
    await askManifest(ctx, { number: row.number });
  } else if (next.kind === "setup") {
    await askSetup(ctx, { number: row.number });
  } else if (next.kind === "settings" && next.choices.length === 1 && approvalState(ctx) === "ok_or_unknown") {
    await askFix(ctx, { number: row.number, choice: next.choices[0] });
  } else {
    await select(ctx, { number: row.number });
    return;
  }
  // Stopped during the fix step: the run bar says so; the history read is not tried (it would only be skipped and
  // put "Stopped." in the card as a history failure).
  if (stoppedIn(ctx)) {
    return;
  }
  // Fix: a card opened by these two steps never read its history. After the step, so it delays nothing.
  await readHistory(ctx, row.number);
}

/** The one-click Allow Changes in a card; a refusal says why in the cards that need the approval. */
async function approve(ctx: TabContext, name: string, allow: boolean): Promise<void> {
  const mem = memoryOf(ctx);
  mem.approvalError = null;
  ctx.refresh();
  const result = await changeApproval(ctx, name, allow);
  mem.approvalError = result.ok ? null : result.line;
  ctx.refresh();
}

/** Close Fixed Reports (developer): a dry run lists what would change; the confirm click runs it for real. */
async function previewQaClose(ctx: TabContext): Promise<void> {
  const mem = memoryOf(ctx);
  const repairs = ctx.check<RepairsData>("repairs");
  const qa = repairs?.ok ? repairs.data?.qa : null;
  // Developer only, and only with the reports the button was drawn from.
  if (!ctx.dev || !qa) {
    mem.qaNote = { code: "refused", text: ctx.t("Reported bugs are a developer function.") };
    ctx.refresh();
    return;
  }
  const outcome = await ctx.run({ label: ctx.t("Looking for fixed reports"), script: "translate",
    args: qaCloseArgs(qa.project || null, true), log: "onFailure", resultInTab: true });
  if (!outcome.ok) {
    mem.qaNote = failedNote(ctx, outcome);
    ctx.refresh();
    return;
  }
  const changes = qaCloseChanges(outcome.json);
  if (!changes.length) {
    mem.qaPreview = null;
    mem.qaNote = { code: "synced", text: ctx.t("No report can change: none is newly fixed or broken again.") };
    ctx.refresh();
    return;
  }
  const titles = new Map((qa.queue.items || []).map((i) => [i.id, i.title]));
  mem.qaPreview = changes.map((c) => ({ id: c.id, title: titles.get(c.id) || c.id, to: c.to }));
  mem.qaNote = null;
  mem.pending = "qaClose";
  const closing = changes.filter((c) => c.to === "closed").length;
  // The question names both moves; the numbers stand alone ("Closing: 3"), so no plural form is needed.
  ctx.askConfirm({ text: ctx.t("Update the tool's own report list? Closing: {closed}. Reopening: {reopened}.", { closed: closing, reopened: changes.length - closing }),
    action: changes.length === 1 ? ctx.t("Update 1 Report") : ctx.t("Update {count} Reports", { count: changes.length }),
    anchor: "dev", data: { kind: "qaClose", count: changes.length } as Pending });
}

/** The confirmed Close Fixed Reports. */
async function qaClose(ctx: TabContext): Promise<void> {
  const mem = memoryOf(ctx);
  const repairs = ctx.check<RepairsData>("repairs");
  const qa = repairs?.ok ? repairs.data?.qa : null;
  mem.pending = null;
  const outcome = await ctx.run({ label: ctx.t("Updating reported bugs"), script: "translate", args: qaCloseArgs(qa?.project || null, false),
    log: "always", resultInTab: true });
  mem.qaPreview = null;
  ctx.requestCheck("repairs", "reports updated");
  mem.qaNote = outcome.ok ? { code: "synced", text: ctx.t("Reports updated: {count}.", { count: qaCloseChanges(outcome.json).length }) }
    : failedNote(ctx, outcome);
  ctx.refresh();
}

/** One op from the screen. */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const mem = memoryOf(ctx);
  switch (op) {
    case "select":
      await select(ctx, args);
      return;
    case "collapse":
      mem.open = mem.open.filter((n) => n !== record(args).number);
      ctx.refresh();
      return;
    case "applyFix":
      await askFix(ctx, args);
      return;
    case "manifest":
      await askManifest(ctx, args);
      return;
    case "setup":
      await askSetup(ctx, args);
      return;
    case "fixAll":
      await askFixAll(ctx, args);
      return;
    case "translate":
      goTranslate(ctx, args);
      return;
    case "lead":
      await leadFix(ctx, args);
      return;
    case "approvalAt":
      // Sent just before the Allow Changes click, so that click's card is known.
      mem.approvalAt = typeof record(args).number === "number" ? record(args).number as number : null;
      mem.approvalError = null;
      ctx.refresh();
      return;
    case "approveProject":
      mem.approvalAt = typeof record(args).number === "number" ? record(args).number as number : mem.approvalAt;
      // An op is not a click, so it never changes the approval; the card says nothing changed.
      mem.approvalError = approvalOpLine(ctx);
      ctx.refresh();
      return;
    case "sync":
      await sync(ctx);
      return;
    case "add":
      await add(ctx, args);
      return;
    case "note":
      await note(ctx, args);
      return;
    case "close":
      await askClose(ctx, args);
      return;
    case "ignore":
      await askIgnore(ctx, args);
      return;
    case "unignore":
      await unignore(ctx, args);
      return;
    case "fix":
      goFix(ctx, args);
      return;
    case "qaClose":
      await previewQaClose(ctx);
      return;
    case "dismiss": {
      // Clears the line of the card named (or every line), so a read result does not linger.
      const part = record(args).part;
      if (part === "form" || part === undefined) { mem.formNote = null; }
      if (part === "detail" || part === undefined) { mem.detailNote = null; }
      if (part === "sync" || part === undefined) { mem.syncNote = null; }
      if (part === "dev" || part === undefined) { mem.qaNote = null; mem.qaPreview = null; }
      if (part === "all" || part === undefined) { mem.allNote = null; mem.allResult = null; }
      if (part === undefined) { mem.fixPreview = null; mem.allPreview = null; }
      ctx.refresh();
      return;
    }
    default:
      // An unknown op still gets a visible outcome: the tab is sent again.
      ctx.refresh();
  }
}

// A click that throws between startBusy and endBusy must not leave the card busy for good (audit G4).
onFailureRelease("issues", (ctx) => {
  memoryOf(ctx).busy = [];
});

export const controller: TabController & { focus(args: unknown, ctx: TabContext): void } = {
  id: "issues",
  section: "audit",
  // The prerequisite check comes first on every tab; the issue list follows the project check.
  // The review check says whether the project may be written (Allow Changes in the cards that write).
  checks: ["prereq", "project", "issues", "review"],
  // The headline counts the reported issues, so the header's time is that list's, not the project check's.
  freshness: () => "issues",
  // Shown but not run on opening: the form's language files (settings) and, for developers, reported bugs.
  watches: ["projconf", "repairs"],
  controls: CONTROLS,
  state: issuesState,
  count: brokenCount,
  /**
   * The badge's tooltip names its unit (plan 4.7b): an issue is one kind of problem in one language, so 8 issues beside
   * 110 broken texts on Problems are not two counts of one thing.
   */
  countTip(ctx): string | null {
    const count = brokenCount(ctx);
    if (!count) {
      return null;
    }
    return count === 1 ? ctx.t("1 open issue: one per kind of problem in one language")
      : ctx.t("{count} open issues: one per kind of problem in one language", { count });
  },
  level(ctx): StatusLevel | null {
    const doc = dataOf(ctx.check<IssuesDoc>("issues"));
    // No list read: no color, never a false green.
    return doc?.summary ? summaryLevel({ ...NO_SUMMARY, ...doc.summary }) : null;
  },
  /**
   * The card that owns each control, so its run bar, result line and question render beside the
   * clicked button: the issue's own card for its actions, the form for Report an Issue,
   * the summary for Update Issue List, the developer card for the reported bugs.
   */
  anchor(op, args, ctx) {
    const n = record(args).number;
    switch (op) {
      case "select":
      case "note":
      case "close":
      case "ignore":
      case "unignore":
      case "fix":
      case "applyFix":
      case "manifest":
      case "setup":
      case "translate":
      case "lead":
      case "approveProject":
        return typeof n === "number" ? anchorFor(n) : null;
      case "oneClick": {
        // The Undo button of a fix reports in the card of that issue (its key is undoKey(anchorFor(n))).
        const undoAt = (ctx.memory as Partial<Memory>).undoAt;
        if (typeof undoAt === "number" && args === undoKey(anchorFor(undoAt))) {
          return anchorFor(undoAt);
        }
        // `args` is the one-click key; the approval button sits in an issue's card (approvalAt).
        const at = (ctx.memory as Partial<Memory>).approvalAt;
        return typeof args === "string" && args.startsWith("approval") && typeof at === "number" ? anchorFor(at) : null;
      }
      case "fixAll":
        return anchorFor(0);
      case "add":
        return "form";
      case "sync":
        return "summary";
      case "qaClose":
        return "dev";
      default:
        return null;
    }
  },
  handle,
  async confirm(_id, ctx) {
    const data = ctx.confirmData() as Pending | UndoData | null;
    // The host only calls this for the open id of this tab, so data is always there; a stale call redraws.
    if (!data) {
      ctx.refresh();
      return;
    }
    // The Undo button of the newest fix (screens/undo.ts): restore of exactly that run.
    if (isUndoData(data)) {
      // Fix: "Change made" stayed beside "Undone"; the card's earlier result goes with the Undo click.
      const mem = memoryOf(ctx);
      if (ctx.clicked && typeof mem.detailNote?.number === "number" && anchorFor(mem.detailNote.number) === data.card) {
        mem.detailNote = null;
      }
      await runUndo(ctx, data);
      return;
    }
    if (data.kind === "fix") {
      await applyFix(ctx, data);
    } else if (data.kind === "fixAll") {
      await applyFixAll(ctx, data);
    } else if (data.kind === "manifest") {
      await addManifest(ctx, data);
    } else if (data.kind === "setup") {
      // A setup button runs on its click (askSetup); a confirm of one is answered the same way.
      await addSetup(ctx, data);
    } else if (data.kind === "approve") {
      await approve(ctx, data.name, data.allow);
    } else {
      await qaClose(ctx);
    }
  },
  /**
   * Land on one issue (openScreen("issues", {number}) from a Problems row's link). Each call gets a new
   * sequence number, so the screen applies it once even when the same issue is asked for twice.
   */
  focus(args, ctx) {
    const mem = memoryOf(ctx);
    const focus = parseIssueFocus(args);
    if (focus) {
      if (!mem.open.includes(focus.number)) {
        mem.open.push(focus.number);
      }
      mem.focusNumber = focus.number;
      mem.focusSeq += 1;
      mem.detailNote = null;
    }
    ctx.refresh();
    // Fix: a card opened by a link (Problems' issue link) never read its history. Only for a listed issue.
    if (focus && rowOf(ctx, focus)) {
      // The link opened the card before the history read; a failed read is said in the card's own note and the card stays usable.
      const number = focus.number;
      void safe("issues read history on open", () => readHistory(ctx, number), {
        what: ctx.t("The issue's history could not be read."), quiet: true, severity: "warning",
        onError: (e) => {
          const mem = memoryOf(ctx);
          if (mem.open.includes(number)) {
            mem.detailNote = { code: "history", text: e.text, number };
          }
          ctx.refresh();
        } });
    }
  },
};
