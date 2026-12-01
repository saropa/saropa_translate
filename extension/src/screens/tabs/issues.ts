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
 *   (select a row)         issues list <folder> --number N         (read by itself: the issue's full history)
 *   Report an Issue        issues add <folder> --resource --key --locale --title [--note]
 *   Save Note              issues note <folder> N --text
 *   Mark Fixed             issues close <folder> N                 (hand-made issues only; inline confirm)
 *   Ignore                 issues ignore <folder> N --reason R     (open issues; reason typed inline, inline confirm)
 *   Stop Ignoring          issues unignore <folder> N              (ignored issues; reversible, no confirm)
 *   Fix in Problems        opens Problems filtered to the issue    (controller focus; nothing runs)
 *   Open Project Settings  opens Overview, where the settings check and its fixes are
 *   Close Fixed Reports    findings qa-close --dry-run, then for real (developer card; inline confirm)
 *
 * Nothing here writes into the project: every write goes to the tool's own record, so no project
 * approval is asked. Nothing runs a model. Every op ends in something visible (a run, a confirm bar,
 * a line in the card that owns the button, or a redraw).
 */
import * as path from "path";

import { IssueEvent, IssuesDoc, isChange } from "../../checks/kinds/issues";
import { RepairsData } from "../../checks/kinds/repairs";
import { CheckResult, PrereqData, ProjectCheck, ProjectConfig } from "../../checks/types";
import { StatusLevel } from "../status";
import { ControlSpec, TabContext, TabController } from "../tab";
import {
  IssueNote, IssueRowView, IssuesState, addArgs, canIgnore, canMarkFixed, canUnignore, closeArgs, fieldLine, formLanguages,
  historyOf, ignoreArgs, isActive, issueRows, languageNames, nextStep, noteArgs, noteText, oneIssueArgs, parseIssueFocus,
  relativeFile, rowLanguages, sampleViews, summaryLevel, syncArgs, trendView, unignoreArgs,
} from "./issuesModel";
import { buildQa, qaCloseArgs, qaCloseChanges } from "./problemsModel";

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
  // Moved from Problems: the tool's own bug reports are a developer matter, beside the project's issues.
  { fn: "findings.qa", label: "Reported Bugs", gate: "dev" },
  { fn: "findings.qa_close", label: "Close Fixed Reports", gate: "dev" },
];

/** What the tab remembers between calls (ctx.memory, cleared when another folder is opened). */
interface Memory {
  selected: number | null;
  focusSeq: number;
  /** The newest focus number handed over (Problems' issue link), applied with focusSeq. */
  focusNumber: number | null;
  /** One issue's full history, valid only for the list it was read beside (`at` of the issues check). */
  history: { number: number; at: string; events: IssueEvent[] } | null;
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
}

/** The confirm data of each confirmable action (kept in the extension; only text goes to the screen). */
type Pending = { kind: "close"; number: number } | { kind: "ignore"; number: number; reason: string } | { kind: "qaClose"; count: number };

/** The tab's memory, made on first use; fields are filled one by one so an older memory still works. */
function memoryOf(ctx: TabContext): Memory {
  const m = ctx.memory as Partial<Memory>;
  m.selected ??= null;
  m.focusSeq ??= 0;
  m.focusNumber ??= null;
  m.history ??= null;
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

/** The unavailable card for a missing folder, prerequisite or translation files; null when all are there. */
function unavailableFor(ctx: TabContext, prereq: PrereqData | null, check: ProjectCheck | null): IssuesState["unavailable"] | null {
  const t = ctx.t;
  const overview = { label: t("Open Overview"), tab: "overview" };
  if (!ctx.project || prereq?.state === "no_folder") {
    return { title: t("No folder is open"), why: t("Open your app's folder to see its issues."),
      action: { label: t("Open Folder"), command: "vscode.openFolder" } };
  }
  // Python and the tool files are set up from Overview, which shows the full card with its fix.
  if (prereq && prereq.state !== "ok") {
    return { title: t("Not ready to check yet"), why: t("Something the check needs is missing. Overview shows what and how to fix it."), action: overview };
  }
  // Issues come from the check of the translation files; without files there is nothing to record.
  if (check?.state === "no_files") {
    return { title: t("No translation files found"), why: t("Issues appear here once the folder has translation files."), action: overview };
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
    issues: rows, languages: rowLanguages(rows), selected: null, detail: null,
    form: { languages: formLanguages(check, config, doc, names), note: mem.formNote },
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
          fix: ctx.t("Overview shows why the check stopped. The list reads itself once the check passes."), log: null, logRef: null } };
    }
    return filled;
  }
  if (!result.ok) {
    const log = result.error?.log || null;
    return {
      ...filled, status: "failed", stale: filled.issues.length > 0, checkedAt: result.lastGood?.at || null,
      error: { line: result.error?.line || ctx.t("The issue list could not be read."),
        fix: ctx.t("Update Issue List reads the list again. If it still fails, the log says why."), log, logRef: log ? ctx.ref(log) : null },
    };
  }
  return { ...filled, status: base.level === "ok" ? "success" : "attention", checkedAt: result.at };
}

/** The selection and the detail card of a usable list. */
function fill(ctx: TabContext, mem: Memory, base: IssuesState, doc: IssuesDoc | null): IssuesState {
  if (!doc) {
    return base;
  }
  const rows = base.issues;
  // The chosen issue while it is still listed; else the first issue needing work (none when all are fixed or ignored).
  const chosen = rows.find((r) => r.number === mem.selected) || rows.find(isActive) || null;
  if (!chosen) {
    return base;
  }
  const issue = doc.issues.find((i) => i.number === chosen.number)!;
  const at = ctx.check<IssuesDoc>("issues")?.at || "";
  const history = mem.history && mem.history.number === chosen.number && mem.history.at === at ? mem.history.events : null;
  const samples = sampleViews(issue.samples, (file, line) => refFor(ctx, mem, file, line));
  return {
    ...base, selected: chosen.number,
    detail: { ...chosen, samples, events: historyOf(issue, history), fullHistory: !!history, note: issue.note || null,
      next: nextStep(chosen, samples), canClose: canMarkFixed(chosen), canIgnore: canIgnore(chosen), canUnignore: canUnignore(chosen) },
  };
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

/** The note of a change answer: done (with the code given), refused with the tool's own line, or failed. */
function changeNote(json: unknown, summary: string, done: IssueNote): IssueNote {
  if (isChange(json)) {
    return json.ok ? done : { code: "refused", text: json.reason || summary };
  }
  return { code: "failed", text: summary };
}

/** Select an issue and read its full history (read only, started by the screen itself). */
async function select(ctx: TabContext, args: unknown): Promise<void> {
  const mem = memoryOf(ctx);
  const row = rowOf(ctx, args);
  if (!row || !ctx.project) {
    // A number no longer listed (fixed and dropped meanwhile): the card says so.
    mem.detailNote = { code: "gone" };
    ctx.refresh();
    return;
  }
  mem.selected = row.number;
  mem.detailNote = null;
  // The card switches at once, with the dates already known; the full history follows.
  ctx.refresh();
  const at = ctx.check<IssuesDoc>("issues")?.at || "";
  if (mem.history?.number === row.number && mem.history.at === at) {
    return;
  }
  const out = await ctx.run({ label: ctx.t("Reading the issue's history"), script: "translate", args: oneIssueArgs(ctx.project.folder, row.number),
    log: "onFailure", auto: true, resultInTab: true });
  const doc = out.json as IssuesDoc | null;
  const events = doc && doc.schema === "issues.v1" && Array.isArray(doc.issues) ? doc.issues.find((i) => i.number === row.number)?.events : null;
  if (out.ok && Array.isArray(events)) {
    mem.history = { number: row.number, at, events };
  } else if (mem.selected === row.number) {
    // The dates stay; the line says the full history could not be read.
    mem.detailNote = { code: "failed", text: out.summary };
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
  mem.syncNote = changeNote(out.json, out.summary, { code: "synced" });
  if (mem.syncNote.code === "synced") {
    // The failure line belonged to the project check already shown; it is repaired for that check.
    mem.syncedAt = ctx.check("project")?.at || null;
  }
  ctx.requestCheck("issues", "issue list updated");
  ctx.refresh();
}

/** Report an Issue: one hand-made issue about one text, checked here before the tool is asked. */
async function add(ctx: TabContext, args: unknown): Promise<void> {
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
    invalid = t("The note is too long.");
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
  mem.formNote = changeNote(out.json, out.summary, { code: "added", number });
  if (mem.formNote.code === "added" && number) {
    // The new issue is the one to look at next.
    mem.selected = number;
    mem.detailNote = null;
  }
  ctx.requestCheck("issues", "issue added");
  ctx.refresh();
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
  const text = noteText(record(args).text);
  if (!text) {
    mem.detailNote = { code: "empty" };
    ctx.refresh();
    return;
  }
  mem.detailNote = null;
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Saving the note"), script: "translate", args: noteArgs(ctx.project.folder, row.number, text),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  mem.detailNote = changeNote(out.json, out.summary, { code: "noted", number: row.number });
  // The history gained a note event: it is read again with the next selection.
  mem.history = null;
  ctx.requestCheck("issues", "note saved");
  ctx.refresh();
}

/** Mark Fixed: only a hand-made, open issue; the inline bar asks first, in the detail card. */
function askClose(ctx: TabContext, args: unknown): void {
  const mem = memoryOf(ctx);
  const row = rowOf(ctx, args);
  if (!row) {
    mem.detailNote = { code: "gone" };
    ctx.refresh();
    return;
  }
  // The tool refuses an automatic issue (it closes by itself); the card says so instead of asking.
  if (!canMarkFixed(row)) {
    mem.detailNote = { code: "refused", text: ctx.t("This issue closes by itself when the check that found it passes.") };
    ctx.refresh();
    return;
  }
  mem.pending = "close";
  mem.detailNote = null;
  ctx.askConfirm({ text: ctx.t("Mark issue {number} as fixed? It opens again if a check finds the problem.", { number: row.number }),
    action: ctx.t("Mark Fixed"), anchor: "detail", data: { kind: "close", number: row.number } as Pending });
}

/** The confirmed Mark Fixed. */
async function close(ctx: TabContext, number: number): Promise<void> {
  const mem = memoryOf(ctx);
  mem.pending = null;
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Marking the issue fixed"), script: "translate", args: closeArgs(ctx.project.folder, number),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  mem.detailNote = changeNote(out.json, out.summary, { code: "closed", number });
  mem.history = null;
  ctx.requestCheck("issues", "issue closed");
  ctx.refresh();
}

/** Longest ignore reason the card accepts: one short line (the tool takes up to 500 characters). */
const MAX_REASON = 300;

/** Ignore: an open issue with a typed reason; the inline bar asks first, in the detail card. */
function askIgnore(ctx: TabContext, args: unknown): void {
  const mem = memoryOf(ctx);
  const row = rowOf(ctx, args);
  if (!row) {
    mem.detailNote = { code: "gone" };
    ctx.refresh();
    return;
  }
  // Closed or already ignored: the tool would refuse it, so the card says why instead of asking.
  if (!canIgnore(row)) {
    mem.detailNote = { code: "refused", text: row.status === "ignored" ? ctx.t("This issue is already ignored.") : ctx.t("This issue is already closed.") };
    ctx.refresh();
    return;
  }
  const reason = fieldLine(record(args).reason, MAX_REASON);
  // The reason is what makes an ignore reviewable later; without one nothing is asked or written.
  if (!reason) {
    mem.detailNote = { code: "invalid", text: ctx.t("Say in one short line why this issue is ignored.") };
    ctx.refresh();
    return;
  }
  mem.pending = "ignore";
  mem.detailNote = null;
  ctx.askConfirm({ text: ctx.t("Ignore issue {number}? It moves to Ignored and stops counting as open. Checks still update it.", { number: row.number }),
    action: ctx.t("Ignore Issue"), anchor: "detail", data: { kind: "ignore", number: row.number, reason } as Pending });
}

/** The confirmed Ignore. */
async function ignore(ctx: TabContext, number: number, reason: string): Promise<void> {
  const mem = memoryOf(ctx);
  mem.pending = null;
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Ignoring the issue"), script: "translate", args: ignoreArgs(ctx.project.folder, number, reason),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  mem.detailNote = changeNote(out.json, out.summary, { code: "ignored", number });
  // The history gained an ignored event: it is read again with the next selection.
  mem.history = null;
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
    mem.detailNote = { code: "refused", text: ctx.t("This issue is not ignored.") };
    ctx.refresh();
    return;
  }
  mem.detailNote = null;
  startBusy(ctx, mem, "detail");
  const out = await ctx.run({ label: ctx.t("Restoring the issue"), script: "translate", args: unignoreArgs(ctx.project.folder, row.number),
    log: "onFailure", resultInTab: true });
  endBusy(mem, "detail");
  mem.detailNote = changeNote(out.json, out.summary, { code: "unignored", number: row.number });
  mem.history = null;
  ctx.requestCheck("issues", "issue restored");
  ctx.refresh();
}

/** Fix in Problems or Open Project Settings: open the tab where the selected issue is fixed. */
function goFix(ctx: TabContext, args: unknown): void {
  const detail = issuesState(ctx).detail;
  const n = record(args).number;
  // Only the issue on screen; a host without cross-tab opening still answers with a redraw.
  if (!detail || detail.number !== n || !ctx.open) {
    ctx.refresh();
    return;
  }
  const next = detail.next;
  if (next.kind === "problems") {
    ctx.open("problems", Object.keys(next.focus).length ? next.focus : undefined);
  } else if (next.kind === "settings") {
    ctx.open("overview");
  } else {
    ctx.refresh();
  }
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
    mem.qaNote = { code: "failed", text: outcome.summary };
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
    : { code: "failed", text: outcome.summary };
  ctx.refresh();
}

/** One op from the screen. */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const mem = memoryOf(ctx);
  switch (op) {
    case "select":
      await select(ctx, args);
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
      askClose(ctx, args);
      return;
    case "ignore":
      askIgnore(ctx, args);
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
      ctx.refresh();
      return;
    }
    default:
      // An unknown op still gets a visible outcome: the tab is sent again.
      ctx.refresh();
  }
}

export const controller: TabController & { focus(args: unknown, ctx: TabContext): void } = {
  id: "issues",
  section: "audit",
  // The prerequisite check comes first on every tab; the issue list follows the project check.
  checks: ["prereq", "project", "issues"],
  // Shown but not run on opening: the form's language files (settings) and, for developers, reported bugs.
  watches: ["projconf", "repairs"],
  controls: CONTROLS,
  state: issuesState,
  count: brokenCount,
  level(ctx): StatusLevel | null {
    const doc = dataOf(ctx.check<IssuesDoc>("issues"));
    // No list read: no color, never a false green.
    return doc?.summary ? summaryLevel({ ...NO_SUMMARY, ...doc.summary }) : null;
  },
  /**
   * The card that owns each control, so its run bar, result line and question render beside the
   * clicked button: the detail card for the selected issue's actions, the form for Report an Issue,
   * the summary for Update Issue List, the developer card for the reported bugs.
   */
  anchor(op) {
    switch (op) {
      case "select":
      case "note":
      case "close":
      case "ignore":
      case "unignore":
      case "fix":
        return "detail";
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
    const data = ctx.confirmData() as Pending | null;
    // The host only calls this for the open id of this tab, so data is always there; a stale call redraws.
    if (!data) {
      ctx.refresh();
      return;
    }
    if (data.kind === "close") {
      await close(ctx, data.number);
    } else if (data.kind === "ignore") {
      await ignore(ctx, data.number, data.reason);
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
      mem.selected = focus.number;
      mem.focusNumber = focus.number;
      mem.focusSeq += 1;
      mem.detailNote = null;
    }
    ctx.refresh();
  },
};
