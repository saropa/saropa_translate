/*
 * Audit > Issues: the pure part of the tab (no vscode, no files, no runs), so every rule can be tested
 * on its own:
 *   - the view model the screen draws, built from the "issues" check kind (issues.v1) and the project
 *     check (language names, the files a hand-made issue can name);
 *   - the one next step of each issue, decided here once so the screen never guesses;
 *   - the command lines of every issues action, built here so a test can read each one.
 *
 * The record itself belongs to the tool (docs/contracts/issues.v1.md): this file never decides that an
 * issue is fixed; it only shows what the tool says and offers the actions the contract allows.
 */
import { UndoLine } from "../undo";
import { CauseCard } from "../../causes";
import { Issue, IssueEvent, IssueSample, IssuesDoc, IssuesFixAllItem } from "../../checks/kinds/issues";
import { ProjectCheck, ProjectConfig } from "../../checks/types";
import { ApprovalState, ApprovalSwitch } from "../approval";
import { QaStateView } from "./problemsModel";

/** One issue row as the screen draws it. */
export interface IssueRowView {
  number: number;
  source: string;
  rule: string;
  locale: string | null;
  /** The language's name ("German"), or null when the issue is about no single language. */
  language: string | null;
  /** The catalog key and parameters of the title; the screen words it, `title` is the tool's fallback. */
  titleKey: string;
  titleParams: Record<string, string>;
  title: string;
  /** Settings issues, worded by the tool: what the problem is, and what to change and where. */
  about: string | null;
  fix: string | null;
  /** Settings issues the tool can fix itself: the choice ids, the default first; empty otherwise. */
  fixChoices: string[];
  /** The file to edit by hand where the tool's own fix could only refuse; null otherwise. */
  fixFile: string | null;
  /** Setup issues: the one settings change the card's button makes and the button's words; null when none. */
  setupFix: { op: string; value: string; label: string } | null;
  /** Missing texts a translation run would take now, or null when the tool did not count them. */
  translatable: number | null;
  severity: "broken" | "warning";
  status: "open" | "reopened" | "ignored" | "closed";
  origin: "auto" | "manual";
  count: number;
  resource: string | null;
  key: string | null;
  openedAt: string;
  lastSeenAt: string | null;
  closedAt: string | null;
  closeReason: string | null;
  /** Who ignored the issue, when and why; null unless it is ignored. */
  ignoredAt: string | null;
  ignoredBy: string | null;
  ignoreReason: string | null;
}

/** One example of the selected issue: what to show, and a token that opens the place (null: nothing to open). */
export interface SampleView {
  label: string;
  /** The text's ID, shown small and gray beside the file (style guide 3.3). */
  id: string | null;
  ref: string | null;
  /** A settings example's line as the file has it now, so the card shows what to change; absent when unread. */
  text?: string;
}

/** One history row: what happened, when, and who did it ("tool" or a person). */
export interface EventView {
  at: string;
  action: string;
  reason: string | null;
  actor: string | null;
  /** The ignore reason an ignored, unignored or closing event carries; null for every other event. */
  ignoreReason: string | null;
}

/** The one next step of an issue (style guide 3.2: what to do next). */
export type NextStep =
  /** Fix the texts on Problems, with the filter Problems applies. */
  | { kind: "problems"; focus: Record<string, string> }
  /** Texts not translated yet: the card hands over to Translate with this language as the run's scope. */
  | { kind: "translate"; locale: string }
  /** A project file: the tool's own fix when `choices` has one, and the first file that can be opened. */
  | { kind: "settings"; choices: string[]; ref: string | null }
  /** Manifest files left out of the tool's settings: Add to Settings, the same change Overview makes. */
  | { kind: "manifest"; files: string[] }
  /** A setup issue the tool fixes in the tool's own settings copy: the button's words and the one `projconf change`. */
  | { kind: "setup"; op: string; value: string; label: string }
  /** Texts only a language file has: open the first example and remove or add it by hand. */
  | { kind: "example"; ref: string | null }
  /** Fixed: nothing to do. */
  | { kind: "none" }
  /** Ignored on purpose: nothing to fix; Stop Ignoring is the only way back. */
  | { kind: "ignored" };

/** One expanded issue: what only its open card shows. */
export interface IssueDetailView extends IssueRowView {
  samples: SampleView[];
  /** The issue's history: the tool's events once read, else the dates the list already carries. */
  events: EventView[];
  /** True when `events` are the tool's full history (read with `--number`), false for the dates alone. */
  fullHistory: boolean;
  note: string | null;
  next: NextStep;
  /** Mark Fixed is offered: a hand-made issue that is not closed (the tool refuses it for the rest). */
  canClose: boolean;
  /** Ignore is offered: an open or reopened issue of any origin (the tool refuses closed and ignored ones). */
  canIgnore: boolean;
  /** Stop Ignoring is offered: the issue is ignored. */
  canUnignore: boolean;
  /** The project's language codes, for the rule that asks for a written list of them; null otherwise. */
  codes: string | null;
}

/** The outcome of the last click of one card; the screen words the code, `text` is the tool's line. */
export interface IssueNote {
  code: "added" | "noted" | "closed" | "ignored" | "unignored" | "synced" | "fixed" | "unsaved" | "partial" | "refused" | "failed" | "history"
    | "gone" | "empty" | "invalid";
  text?: string;
  number?: number;
  /** A failed run's log, as a token for the line's Open Log; absent when the run wrote none. */
  logRef?: string;
  /** The project files a finished fix changed, each with a token that opens it; the line shows one link per file. */
  refs?: { label: string; ref: string }[];
}

/** One language the Report an Issue form offers, with the translation file it fills in for it. */
export interface FormLanguage {
  locale: string;
  name: string;
  /** The project-relative language file, or "" when none is known (the form then asks for it). */
  file: string;
}

/** The tab's whole view model (sent as plain JSON; the host adds `confirm`). */
export interface IssuesState {
  status: "not_checked" | "unavailable" | "failed" | "success" | "attention";
  checkedAt: string | null;
  /** Not available: the card's words and its one way out (a VS Code command or another tab). */
  /** `arg` is the command's one argument (W9: openScreen's tab, now that Overview's place is on another screen). */
  unavailable?: { title: string; why: string; action: { label: string; command?: string; arg?: string; tab?: string } | null };
  /** Failed: one plain line, the fix, the log path and a token to open it. */
  error?: { line: string; fix: string; log: string | null; logRef: string | null; cause?: CauseCard };
  /** True when the rows below a failure are the last good list, not the current one. */
  stale: boolean;
  /** The project check could not update the record: the line, shown with Update Issue List. */
  syncError: string | null;
  /** Counts from the tool; `broken` and `warning` leave ignored issues out, so an ignored issue never colors the card. */
  summary: { open: number; reopened: number; ignored: number; closed: number; broken: number; warning: number };
  /** The one status of the summary card: red with a broken issue open, yellow with a warning open, else green. */
  level: "ok" | "attention" | "problem";
  /** The trend strip of the summary card, or null below two checks (the card then says so in one plain line). */
  trend: TrendView | null;
  issues: IssueRowView[];
  /** The languages that occur among the issues, for the language filter. */
  languages: { locale: string; name: string }[];
  /** The expanded issues, and what each one's card shows. Opening one changes nothing elsewhere. */
  open: number[];
  details: IssueDetailView[];
  /** The issue the top block's button fixes: the first open one, broken before warnings; null with none open. */
  lead: IssueDetailView | null;
  /** Whether the project may be written, with the one-click Allow Changes when it may be allowed. */
  approval: ApprovalState;
  approvalSwitch: ApprovalSwitch | null;
  approvalError: string | null;
  /** The issue whose card's Allow Changes was clicked. */
  approvalAt: number | null;
  /** True when this build can run translations. */
  translation: boolean;
  /** The lines the open fix question would change. */
  fixPreview: { number: number; changes: { file: string; line: number | null; after: string }[] } | null;
  /**
   * The shared Undo (plan 6b and 9.8) of the newest file fix: the issue whose card shows it, and the line
   * (screens/undo.ts). Null when no fix of this tab can be taken back or its result is gone.
   */
  undo: { number: number; line: UndoLine } | null;
  form: { languages: FormLanguage[]; note: IssueNote | null };
  /** The outcome lines of an issue's card (its `number`) and of Update Issue List. */
  notes: { detail: IssueNote | null; sync: IssueNote | null };
  /** Which change an open confirmation belongs to ("close" is Mark Fixed, "fix" a file change). */
  pending: "close" | "ignore" | "fix" | "fixAll" | "manifest" | "qaClose" | null;
  /** Fix All Mechanical Issues: how many open issues have a tool fix, and those that need a choice. */
  fixAll: { count: number; picks: { number: number; title: string; choices: string[] }[] };
  /** The issues the open Fix All question would change. */
  allPreview: IssuesFixAllItem[] | null;
  /** The result of each issue of the last Fix All, shown where its button is. */
  allResult: IssuesFixAllItem[] | null;
  /** A Fix All that was refused or failed as a whole. */
  allNote: IssueNote | null;
  /** A number to select and show, from another tab (Problems' issue link), once per sequence number. */
  focus: { seq: number; number: number } | null;
  /** Busy parts: a write under way in the form, the detail card or the summary (spinner, no second click). */
  busy: ("form" | "detail" | "sync" | "all")[];
  dev: boolean;
  /** Developer only: the tool's own reported bugs (moved here from Problems), or null. */
  qa: QaStateView | null;
  qaPreview: { id: string; title: string; to: string }[] | null;
  qaNote: IssueNote | null;
}

/** One bar pair of the trend strip: one check that changed the list. */
export interface TrendPointView {
  at: string;
  opened: number;
  fixed: number;
  openTotal: number;
}

/** The summary card's trend: the checks, oldest first, and the totals its text alternative says. */
export interface TrendView {
  points: TrendPointView[];
  opened: number;
  fixed: number;
  /** The tallest bar of either kind (at least 1), so the screen scales both sides alike without dividing by 0. */
  max: number;
}

/** Fewest checks a trend is drawn for: one bar alone shows no direction. */
export const MIN_TREND_POINTS = 2;

/** A count from the tool as a whole number of at least 0 (anything else reads 0, never a negative bar). */
function countOf(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? Math.floor(value) : 0;
}

/**
 * The trend strip from issues.v1 `trend[]`, or null when fewer than MIN_TREND_POINTS usable checks exist
 * (an older tool sends no trend at all). The tool already cut the window (14 checks, 30 days); this only
 * checks the shape, so a bad point is left out instead of drawn as a false bar.
 */
export function trendView(doc: IssuesDoc | null): TrendView | null {
  const raw = Array.isArray(doc?.trend) ? doc!.trend! : [];
  const points = raw.filter((p) => p && typeof p.checked_at === "string")
    .map((p) => ({ at: p.checked_at, opened: countOf(p.opened), fixed: countOf(p.fixed), openTotal: countOf(p.open_total) }));
  // Too few checks to show a direction: the card says so in a plain line instead of one lonely bar.
  if (points.length < MIN_TREND_POINTS) {
    return null;
  }
  const opened = points.reduce((sum, p) => sum + p.opened, 0);
  const fixed = points.reduce((sum, p) => sum + p.fixed, 0);
  const max = Math.max(1, ...points.map((p) => Math.max(p.opened, p.fixed)));
  return { points, opened, fixed, max };
}

/** Severities as the contract has them; anything else reads as a warning (never a false red). */
function severityOf(value: string): IssueRowView["severity"] {
  return value === "broken" ? "broken" : "warning";
}

/** Statuses as the contract has them; an unknown one counts as open, so it is never hidden as fixed or ignored. */
function statusOf(value: string): IssueRowView["status"] {
  return value === "reopened" || value === "closed" || value === "ignored" ? value : "open";
}

/** True for an issue that needs work: open or back again (ignored and fixed ones do not). */
export function isActive(row: Pick<IssueRowView, "status">): boolean {
  return row.status === "open" || row.status === "reopened";
}

/** The title parameters as plain strings (the tool sends numbers for counts). */
function params(raw: Record<string, unknown> | null | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [name, value] of Object.entries(raw || {})) {
    // Only simple values make sense inside a sentence; anything else is left out.
    if (typeof value === "string" || typeof value === "number") {
      out[name] = String(value);
    }
  }
  return out;
}

/** Language names by tag: the project check's names first, then the settings' names. */
export function languageNames(check: ProjectCheck | null, config: ProjectConfig | null): Map<string, string> {
  const names = new Map<string, string>(Object.entries(config?.names || {}));
  // The project check names exactly the languages on disk, so its names win.
  for (const l of check?.languages || []) {
    names.set(l.locale, l.name);
  }
  return names;
}

/** The settings rule whose fix changes the tool's own settings, not a project file. */
const MANIFEST_RULE = "settings.manifest_not_listed";
/** The settings rule whose card lists the project's language codes. */
export const DISK_LIST_RULE = "locales.discovered_from_disk";

/**
 * The tool's `setup_fix` when it is whole (one of the two known ops, a value and the button's words), else null: a half-sent fix would
 * draw a button that runs nothing, so it counts as no fix and the card keeps its sentence.
 */
function validSetupFix(raw: Issue["setup_fix"]): IssueRowView["setupFix"] {
  // Only the two settings changes a setup card offers may run from its button, whatever the document says.
  if (!raw || (raw.op !== "point-resource" && raw.op !== "add-locales") || typeof raw.value !== "string" || !raw.value
    || typeof raw.label !== "string" || !raw.label) {
    return null;
  }
  return { op: raw.op, value: raw.value, label: raw.label };
}

/** One row from one issue. */
export function issueRow(issue: Issue, names: Map<string, string>): IssueRowView {
  return {
    number: issue.number, source: issue.source, rule: issue.rule, locale: issue.locale,
    language: issue.locale ? names.get(issue.locale) || issue.locale : null,
    titleKey: issue.title_key, titleParams: params(issue.title_params), title: issue.title || "",
    // An older tool sends none of the three: the card then has its general sentence and no fix button.
    about: issue.about || null, fix: issue.fix || null, fixChoices: Array.isArray(issue.fix_choices) ? issue.fix_choices : [],
    // An older tool sends neither: the Translate button then names the issue's own count.
    fixFile: issue.fix_file || null, setupFix: validSetupFix(issue.setup_fix), translatable: typeof issue.translatable === "number" ? issue.translatable : null,
    severity: severityOf(issue.severity), status: statusOf(issue.status), origin: issue.origin === "manual" ? "manual" : "auto",
    count: issue.count, resource: issue.resource, key: issue.key,
    openedAt: issue.opened_at, lastSeenAt: issue.last_seen_at, closedAt: issue.closed_at, closeReason: issue.close_reason,
    // An older tool sends no ignore fields: undefined reads as "not ignored".
    ignoredAt: issue.ignored_at ?? null, ignoredBy: issue.ignored_by ?? null, ignoreReason: issue.ignore_reason ?? null,
  };
}

/** Every row, newest number first inside the order the screen groups by (the tool lists by number). */
export function issueRows(doc: IssuesDoc | null, names: Map<string, string>): IssueRowView[] {
  return (doc?.issues || []).filter((i) => i && typeof i.number === "number").map((i) => issueRow(i, names));
}

/** The summary card's one status: broken open is red, a warning open is yellow, nothing open is green. */
export function summaryLevel(summary: IssuesState["summary"]): IssuesState["level"] {
  if (summary.broken > 0) {
    return "problem";
  }
  return summary.warning > 0 ? "attention" : "ok";
}

/** The languages that occur among the rows, by name, for the language filter. */
export function rowLanguages(rows: IssueRowView[]): { locale: string; name: string }[] {
  const seen = new Map<string, string>();
  rows.forEach((r) => {
    if (r.locale && !seen.has(r.locale)) {
      seen.set(r.locale, r.language || r.locale);
    }
  });
  return [...seen].map(([locale, name]) => ({ locale, name })).sort((a, b) => a.name.localeCompare(b.name));
}

/** How a sample's file becomes a token: the controller passes ctx.ref with the project folder applied. */
export type SampleRef = (file: string, line?: number) => string;

/** The same for a settings evidence line: its token and current text, or null when it names no file. */
export type EvidencePlace = (file: string, line?: number) => { ref: string; text?: string } | null;

/** A settings evidence line ("path" or "path:line") as a project file and line, or null when it is neither. */
export function evidencePlace(evidence: string): { file: string; line?: number } | null {
  const match = /^(.*?)(?::(\d+))?$/.exec(evidence.trim());
  // Absolute paths and paths leaving the project are never opened.
  const file = match && match[1] ? relativeFile(match[1]) : null;
  if (!file) {
    return null;
  }
  const line = Number(match![2]);
  return line > 0 ? { file, line } : { file };
}

/** The examples of an issue, each with a token for its file and line where it has one. */
export function sampleViews(samples: IssueSample[], ref: SampleRef, evidence?: EvidencePlace): SampleView[] {
  return (samples || []).map((s) => {
    // A settings issue's example is the evidence line the rule gave; it opens when it names a project file.
    if (s.evidence !== undefined && !s.resource) {
      const place = evidencePlace(String(s.evidence));
      const found = place && evidence ? evidence(place.file, place.line) : null;
      return { label: String(s.evidence), id: null, ref: found?.ref || null, ...(found?.text ? { text: found.text } : {}) };
    }
    const file = s.resource || "";
    const line = typeof s.line === "number" && s.line > 0 ? s.line : undefined;
    return { label: line ? `${file}:${line}` : file, id: s.key || null, ref: file ? ref(file, line) : null };
  });
}

/**
 * The history to show: the tool's events once read for this issue, else the dates the list carries
 * (opened, closed), so the card is never empty while the full history is read.
 */
export function historyOf(issue: Issue, events: IssueEvent[] | null): EventView[] {
  if (events) {
    return events.map((e) => ({ at: e.at, action: e.action, reason: e.reason, actor: e.actor, ignoreReason: ignoreReasonOf(e.detail) }));
  }
  const out: EventView[] = [{ at: issue.opened_at, action: "opened", reason: null, actor: issue.origin === "manual" ? "user" : "tool", ignoreReason: null }];
  // A closed issue's closing is in the list's own fields; a reopened one says so without its date.
  if (issue.status === "closed" && issue.closed_at) {
    out.push({ at: issue.closed_at, action: "closed", reason: issue.close_reason, actor: issue.closed_by, ignoreReason: null });
  }
  // An ignored issue's ignore is in the list's own fields too, so the card shows it before the full history.
  if (issue.status === "ignored" && issue.ignored_at) {
    out.push({ at: issue.ignored_at, action: "ignored", reason: null, actor: issue.ignored_by ?? null, ignoreReason: issue.ignore_reason ?? null });
  }
  return out;
}

/** The ignore reason an event's detail carries, or null (only text is taken; anything else is not a reason). */
function ignoreReasonOf(detail: Record<string, unknown> | null): string | null {
  const value = detail ? detail.ignore_reason : null;
  return typeof value === "string" && value ? value : null;
}

/**
 * The one next step of an issue. Untranslated texts are translated from the card; other texts, unused
 * texts and saved translations are fixed on Problems (filtered to the issue's kind and language); a
 * setting by the tool's fix or in the file its rule named; texts only a
 * language file has by hand in that file; a hand-made issue at its text on Problems.
 */
export function nextStep(issue: IssueRowView, samples: SampleView[]): NextStep {
  if (issue.status === "closed") {
    return { kind: "none" };
  }
  // Ignored on purpose: no fix is offered, so the card does not push work the person declined.
  if (issue.status === "ignored") {
    return { kind: "ignored" };
  }
  switch (issue.source) {
    case "texts": {
      // Not translated yet: the card's own button starts the run, after its confirm click.
      // A run that would take none of them gets no Translate button: Problems shows why they are held.
      if (issue.rule === "missing" && issue.locale && issue.translatable !== 0) {
        return { kind: "translate", locale: issue.locale };
      }
      const focus: Record<string, string> = { kind: issue.rule };
      if (issue.locale) {
        focus.locale = issue.locale;
      }
      return { kind: "problems", focus };
    }
    case "unused":
      return { kind: "problems", focus: { severity: "unused" } };
    case "saved":
      // The saved-translations card is on Problems; no filter narrows to it.
      return { kind: "problems", focus: {} };
    case "manual": {
      // The text the person named: Problems selects its row when one exists, else shows the language.
      const focus: Record<string, string> = {};
      if (issue.key) {
        focus.key = issue.key;
      }
      if (issue.locale) {
        focus.locale = issue.locale;
      }
      return { kind: "problems", focus };
    }
    case "settings":
      // Fix: every settings issue used to send the person to Overview, which only repeated the sentence.
      if (issue.rule === MANIFEST_RULE) {
        return { kind: "manifest", files: samples.map((s) => s.label) };
      }
      // A setup issue with a fix of its own (point the resource, add the languages): one click in the card.
      if (issue.setupFix) {
        return { kind: "setup", ...issue.setupFix };
      }
      return { kind: "settings", choices: issue.fixChoices, ref: samples.find((s) => s.ref)?.ref || null };
    case "extra":
      return { kind: "example", ref: samples.find((s) => s.ref)?.ref || null };
    default:
      // A source this build does not know: the full list on Problems is the safest place to look.
      return { kind: "problems", focus: {} };
  }
}

/** The open issues the tool can fix without a model: its file fixes and the left-out manifest files. */
export function toolFixable(rows: IssueRowView[]): IssueRowView[] {
  return rows.filter((r) => isActive(r) && r.source === "settings" && (r.rule === MANIFEST_RULE || r.fixChoices.length > 0));
}

/**
 * The settings rules whose fix rewrites translation files (ARB catalogs), so a run of it must declare every
 * language written (RunRequest.writesLocales "all"). The other fixes write ignore files, requirements.txt and
 * source labels, never a translation file. test_setting_fixes pins both lists.
 */
const TRANSLATION_FILE_FIXES: ReadonlySet<string> = new Set(["arb.crlf_line_endings"]);

/** True when the fix of *rule* writes translation files. */
export function fixWritesTranslations(rule: string | undefined): boolean {
  return rule !== undefined && TRANSLATION_FILE_FIXES.has(rule);
}

/** Fewest fixes Fix All is offered for: one alone has its own button in its card. */
export const MIN_FIX_ALL = 2;

/** True when Mark Fixed may be offered: only a hand-made issue that is still open (contract: auto issues refuse). */
export function canMarkFixed(issue: Pick<IssueRowView, "origin" | "status">): boolean {
  return issue.origin === "manual" && issue.status !== "closed";
}

/** True when Ignore may be offered: an issue that needs work, of any origin (contract: closed and ignored refuse). */
export function canIgnore(issue: Pick<IssueRowView, "status">): boolean {
  return isActive(issue);
}

/** True when Stop Ignoring may be offered: the issue is ignored. */
export function canUnignore(issue: Pick<IssueRowView, "status">): boolean {
  return issue.status === "ignored";
}

/** The focus another tab hands the Issues tab: an issue number, checked (untrusted shape). */
export function parseIssueFocus(args: unknown): { number: number } | null {
  if (!args || typeof args !== "object" || Array.isArray(args)) {
    return null;
  }
  const n = (args as Record<string, unknown>).number;
  // Issue numbers start at 1 and are whole; anything else is not an issue this tool numbered.
  return typeof n === "number" && Number.isInteger(n) && n > 0 ? { number: n } : null;
}

// ---- issue links from Problems -----------------------------------------------------

/** A Problems row as far as its issue is concerned. */
export interface ProblemRowRef {
  kind: string;
  severity: string;
  locale: string;
  resource: string;
}

/**
 * The open issue a Problems row belongs to, or null. A texts issue covers one kind in one language;
 * an unused issue one English file (contract "Sources"). Closed issues are not linked: the row is the
 * news, and its issue reopens with the next check.
 */
export function issueOfRow(row: ProblemRowRef, doc: IssuesDoc | null): number | null {
  const open = (doc?.issues || []).filter((i) => i && i.status !== "closed");
  // An uncertain unused text is never counted as unused, so no unused issue covers it.
  if (row.kind === "unused") {
    return open.find((i) => i.source === "unused" && i.resource === row.resource)?.number ?? null;
  }
  return open.find((i) => i.source === "texts" && i.rule === row.kind && (i.locale || "") === row.locale)?.number ?? null;
}

// ---- the Report an Issue form ----------------------------------------------------------

/**
 * The language file of each language, for the form: a problem row's file first (the check found the
 * text there), then a row of the issue list, then the settings' file pattern for that language.
 */
export function formLanguages(check: ProjectCheck | null, config: ProjectConfig | null, doc: IssuesDoc | null,
  names: Map<string, string>): FormLanguage[] {
  const files = new Map<string, string>();
  const offer = (locale: string | null | undefined, file: string | null | undefined) => {
    // The first file found for a language wins; later sources only fill gaps.
    if (locale && file && !files.has(locale)) {
      files.set(locale, file);
    }
  };
  (check?.problems || []).forEach((p) => offer(p.locale, p.file || p.resource));
  (check?.extra_keys?.items || []).forEach((x) => offer(x.locale, x.file || x.resource));
  (doc?.issues || []).forEach((i) => (i.samples || []).forEach((s) => offer(i.locale, s.resource)));
  for (const r of config?.detected.resources || []) {
    // The pattern names a language by its file tag; for most projects that is the language tag itself.
    r.locales.forEach((l) => offer(l, r.pattern.includes("{file_tag}") ? r.pattern.replace("{file_tag}", l) : null));
  }
  const source = check?.source?.locale || "en";
  const locales = (check?.languages || []).map((l) => l.locale);
  // English is the source: a problem in an English text is reported against English too.
  const all = [...new Set([...locales, ...(config?.config.locales || [])])].filter((l) => l !== source);
  return all.map((locale) => ({ locale, name: names.get(locale) || locale, file: files.get(locale) || "" }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

/** Longest title or text ID the form accepts (one short line each). */
export const MAX_FIELD = 300;
/** Longest note accepted (a few sentences). */
export const MAX_NOTE = 2000;

/** One trimmed line, or null when empty, too long, or holding a line break or control character. */
export function fieldLine(value: unknown, max = MAX_FIELD): string | null {
  if (typeof value !== "string") {
    return null;
  }
  const text = value.trim();
  // \p{Cc} covers line breaks and tabs: the tool stores one line for a title, file or text ID.
  if (!text || text.length > max || /\p{Cc}/u.test(text)) {
    return null;
  }
  return text;
}

/** A note: trimmed, line breaks allowed, other control characters refused, at most MAX_NOTE characters. */
export function noteText(value: unknown): string | null {
  if (typeof value !== "string") {
    return null;
  }
  const text = value.replace(/\r\n/g, "\n").trim();
  // A tab or line break is ordinary note text; other control characters are not something a person typed.
  // The control characters in the pattern are the ones being refused, so the rule is off for this line.
  // eslint-disable-next-line no-control-regex
  if (!text || text.length > MAX_NOTE || /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(text)) {
    return null;
  }
  return text;
}

/**
 * The file as a project-relative path with forward slashes, or null when it is absolute or leaves the
 * project (the tool refuses both, exit 2; the form says so first, in its own card).
 */
export function relativeFile(value: string): string | null {
  const text = value.replace(/\\/g, "/");
  // A drive letter, a leading slash or a UNC start is absolute.
  if (/^[A-Za-z]:/.test(text) || text.startsWith("/")) {
    return null;
  }
  const parts = text.split("/").filter((p) => p && p !== ".");
  return parts.length && !parts.includes("..") ? parts.join("/") : null;
}

// ---- command lines -------------------------------------------------------------------

/** `issues fix <project> N --preview|--apply --choice C --json`: the tool's own fix of a settings issue. */
export function fixArgs(project: string, number: number, choice: string, apply: boolean, expect?: string): string[] {
  // The preview's digest ties the write to the lines the question showed.
  return ["issues", "fix", project, String(number), apply ? "--apply" : "--preview", `--choice=${choice}`,
    ...(expect ? [`--expect=${expect}`] : []), "--json"];
}

/** `issues fix-all <project> --preview|--apply [--choice=N=ID]... --json`: every tool fix as one change. */
export function fixAllArgs(project: string, apply: boolean, choices: string[], expect?: string): string[] {
  return ["issues", "fix-all", project, apply ? "--apply" : "--preview", ...choices.map((c) => `--choice=${c}`),
    ...(expect ? [`--expect=${expect}`] : []), "--json"];
}

/**
 * `projconf <folder> change --op add-resources --value FILES --json`: every left-out file in one change (one per
 * line), so the change keeps one backup run (project-config-change.v1 `backup_run`) that one Undo takes back.
 */
export function addResourceArgs(folder: string, files: readonly string[]): string[] {
  return ["projconf", folder, "change", "--op", "add-resources", "--value", files.join("\n"), "--json"];
}

/**
 * `projconf <folder> change --op OP --value V --json` for a setup issue's button (`point-resource` or `add-locales`):
 * one change of the tool's settings copy, backed up first (project-config-change.v1 `backup_run`) so one Undo takes it back.
 */
export function setupChangeArgs(folder: string, op: string, value: string): string[] {
  return ["projconf", folder, "change", "--op", op, "--value", value, "--json"];
}

/** `issues sync <folder> --json`: run the project check, which updates the record (issues-change.v1). */
export function syncArgs(folder: string): string[] {
  return ["issues", "sync", folder, "--json"];
}

/** `issues list <folder> --number N --json`: one issue with its full history (issues.v1, events set). */
export function oneIssueArgs(folder: string, number: number): string[] {
  return ["issues", "list", folder, "--number", String(number), "--json"];
}

/**
 * `issues add <folder> --resource F --key K --locale L --title T [--note N] --json`. The `=` form keeps
 * a value that starts with "-" a value, never an option.
 */
export function addArgs(folder: string, input: { resource: string; key: string; locale: string; title: string; note?: string | null }): string[] {
  return ["issues", "add", folder, `--resource=${input.resource}`, `--key=${input.key}`, `--locale=${input.locale}`,
    `--title=${input.title}`, ...(input.note ? [`--note=${input.note}`] : []), "--json"];
}

/** `issues note <folder> N --text T --json`: replace the note (a `note` event in the history). */
export function noteArgs(folder: string, number: number, text: string): string[] {
  return ["issues", "note", folder, String(number), `--text=${text}`, "--json"];
}

/** `issues close <folder> N --json`: Mark Fixed for a hand-made issue (the tool refuses an automatic one). */
export function closeArgs(folder: string, number: number): string[] {
  return ["issues", "close", folder, String(number), "--json"];
}

/** `issues ignore <folder> N --reason R --json`: ignore a known, accepted issue (the `=` form keeps "-x" a value). */
export function ignoreArgs(folder: string, number: number, reason: string): string[] {
  return ["issues", "ignore", folder, String(number), `--reason=${reason}`, "--json"];
}

/**
 * `issues undo <folder> N --event ID --json`: take back the Mark Fixed or Ignore that wrote event ID (plan 9.8). The
 * tool refuses when the issue changed since, so an Undo never writes over a later change.
 */
export function undoArgs(folder: string, number: number, event: number): string[] {
  return ["issues", "undo", folder, String(number), "--event", String(event), "--json"];
}

/** `issues unignore <folder> N --json`: Stop Ignoring; the issue counts as open (or back again) once more. */
export function unignoreArgs(folder: string, number: number): string[] {
  return ["issues", "unignore", folder, String(number), "--json"];
}
