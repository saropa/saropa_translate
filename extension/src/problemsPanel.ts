/*
 * VS Code's own Problems panel (findings surfacing item 3): the project check's problems at file and line.
 *
 * Why: a broken text was invisible unless a Saropa screen was open. The panel shows the same rows the Problems
 * screen lists, read from the result the scheduler already holds: no new run, no new trigger, no validator here.
 *
 * Severity (plan design 1): broken -> Error; warning (short label too) -> Warning; settings note critical/high ->
 * Error/Warning, medium/low -> Information, at its evidence line; certain unused text -> Hint, faded. Missing texts,
 * uncertain unused texts and keys only a language file has are not listed (counts on the screens only). Known
 * problems are left out by the same filter the Problems screen uses. Saropa Lints' hard-coded strings are never
 * added: Lints reports them itself (one finding, one owner).
 *
 * Quick fixes per entry: "Show in Saropa Translate" opens the row (or the settings notes) where fix, edit and "fine"
 * already exist with their inline confirmation. A text problem a fix or a new translation can clear also gets the
 * fix itself on its line ("Fix this string" / "Re-translate this string", services/findingFix.ts): a rule repair when
 * one is safe, else the text is marked for the next run, with a backup and Undo in the notice. Nothing is translated
 * from the editor.
 *
 * panelEntries is pure; PanelController owns the one collection through a small sink, so both are tested under
 * plain node. registerProblemsPanel (the only vscode user) requires vscode when called, like hover.ts.
 */
import * as path from "path";

import { CheckResult, ProjectCheck } from "./checks/types";
import { DIAGNOSTIC_SOURCE, RULE_FILE_ROLLUP, RULE_HELD_ENTRIES, RULE_MORE_PROBLEMS, ruleOfKind, ruleOfNote, withRule } from "./diagnosticCodes";
import { kindLabel } from "./envelope";
import { FindingFixTarget, fixTitle, isFixableRule } from "./services/findingFix";
import { listedProblems } from "./screens/tabs/problemsModel";
import { Translate } from "./types";

/** The collection's name and every entry's source, so the quick fix knows its own entries (one constant, diagnosticCodes.ts). */
export const PANEL_SOURCE = DIAGNOSTIC_SOURCE;
/** The contract's cap per severity (project-check.v1 "Limit"); also the most rows of one severity the panel lists. */
export const PANEL_CAP = 500;
/** The most entries one file lists in the panel (its last slot is the file's roll-up entry); the Problems screen has the rest. */
export const PER_FILE_CAP = 25;
/** The quick fix's command for a text: the public deep link that opens its row on the Problems screen. */
export const FINDING_LINK = "saropaTranslate.openFinding";
/** The quick fix's command for a settings note or the remainder entry: the public page link. */
export const PAGE_LINK = "saropaTranslate.openPage";
/** The fix-on-the-line quick fix's command (registered by the extension; argument: a FindingFixTarget). */
export const FIX_COMMAND = "saropaTranslate.fixFinding";

/** The panel level picker (setting saropaTranslate.problemsPanel.level). */
export type PanelLevel = "off" | "broken" | "warnings" | "everything";
export const PANEL_LEVELS: readonly PanelLevel[] = ["off", "broken", "warnings", "everything"];

/** The three panel choices (plan "Choices"). */
export interface PanelChoices {
  level: PanelLevel;
  /** Certain unused texts as faded hints (level not Off). */
  unused: boolean;
  /** Settings notes; the caller ANDs the setting with the gear option "Include the project settings check". */
  settings: boolean;
}

/**
 * The panel defaults. Owner ruling: the tool adds no VS Code Problems entries unless turned on, so the level is Off;
 * the unused and settings choices apply once it is on.
 */
export const DEFAULT_CHOICES: PanelChoices = { level: "off", unused: true, settings: true };

export type PanelSeverity = "error" | "warning" | "information" | "hint";

/** Where the quick fix goes: a text's row on Problems, or a page (settings notes, the full list). */
export type ShowTarget =
  | { command: typeof FINDING_LINK; args: { project: string; key: string; locale?: string; problemId?: string } }
  | { command: typeof PAGE_LINK; args: { page: "problems" | "languages"; project: string } };

/** One panel entry, before it becomes a vscode.Diagnostic. */
export interface PanelEntry {
  /** Project-relative file, forward slashes. */
  file: string;
  /** 1-based line. */
  line: number;
  severity: PanelSeverity;
  /** The text the person reads, already prefixed "[rule] " (Saropa Lints style). */
  message: string;
  /** The readable snake_case rule name shown as the diagnostic's code (never a hash, never empty). */
  rule: string;
  /** The internal id (`p-...` hash, the unused text's id, the settings rule id, or the remainder's id): the dedupe and link key, never shown. */
  code: string;
  tags: ("unnecessary")[];
  target: ShowTarget;
  /**
   * What the fix-on-the-line quick fix needs, only for a text problem a fix or a new translation can clear (never for
   * a short label, a missing or unused text, a settings note). Absent: the entry has only "Show in Saropa Translate".
   */
  fix?: FindingFixTarget;
}

/** The remainder entry's internal id (one per check at most); its shown rule is RULE_MORE_PROBLEMS. */
export const REMAINDER_CODE = "saropa.more";

/** Rank of each panel severity, most severe first; a level lists ranks up to its own. */
const RANK: Record<PanelSeverity, number> = { error: 0, warning: 1, information: 2, hint: 3 };
/** The worst rank each level lists (hints follow the unused choice instead, see `allowed`). */
const LEVEL_RANK: Record<PanelLevel, number> = { off: -1, broken: 0, warnings: 1, everything: 2 };
/** Settings note severity to panel severity (plan design 1). */
const NOTE_SEVERITY: Record<string, PanelSeverity> = { critical: "error", high: "warning", medium: "information", low: "information" };
/** The settings note that says a rule could not run: it names no file, so it stays on the screen. */
const CHECK_FAILED = "settings.check_failed";

/**
 * Whether an entry of *severity* is listed under *choices*. Hints (unused texts) are faded and never noise, so
 * they follow their own choice at every level but Off; the other severities follow the level.
 */
function allowed(severity: PanelSeverity, choices: PanelChoices): boolean {
  // Off lists nothing at all.
  if (choices.level === "off") {
    return false;
  }
  // Hints follow the unused choice, not the level.
  if (severity === "hint") {
    return choices.unused;
  }
  return RANK[severity] <= LEVEL_RANK[choices.level];
}

/** A project-relative path in forward slashes ("./a" and "a" are the same file). */
function forward(file: string): string {
  return file.replace(/\\/g, "/").replace(/^\.\//, "");
}

/**
 * The panel entries of one project-check document, in document order (problems, unused, settings notes, remainder).
 * *project* is what the quick fix names (the open folder; deep links match it against the window's folders).
 */
export function panelEntries(doc: ProjectCheck, choices: PanelChoices, project: string, t: Translate): PanelEntry[] {
  const out: PanelEntry[] = [];
  // Only a finished check has rows; a failed or early state's zero counts are never shown as clean (contract).
  if (choices.level === "off") {
    return out;
  }
  const languages = new Map((doc.languages || []).map((l) => [l.locale, l.name]));
  const perSeverity = new Map<PanelSeverity, number>();
  // Listed rows of each panel severity, known ones too: the remainder is what the document left out, not what is hidden.
  const inDocument = new Map<PanelSeverity, number>();
  for (const p of doc.problems || []) {
    const severity = problemSeverity(p.severity);
    // Missing texts are counts on the screens only.
    if (!severity) {
      continue;
    }
    inDocument.set(severity, (inDocument.get(severity) || 0) + 1);
  }
  // The same filter as the Problems screen (known problems left out), so the two lists cannot drift.
  for (const p of listedProblems(doc.problems || [])) {
    const severity = problemSeverity(p.severity);
    if (!severity || !allowed(severity, choices)) {
      continue;
    }
    // The contract caps rows per severity; the panel never lists more than the document could.
    const n = (perSeverity.get(severity) || 0) + 1;
    if (n > PANEL_CAP) {
      continue;
    }
    perSeverity.set(severity, n);
    const line = typeof p.line === "number" && p.line > 0 ? p.line : null;
    const language = languages.get(p.locale) || p.locale;
    const head = t("{kind} in {language}: {key}", { kind: kindLabel(p.kind, t), language, key: p.key });
    const parts = [head, p.detail || ""];
    // A null line goes on line 1, and the entry says so, so line 1 is never read as the key's place.
    if (!line) {
      parts.push(t("Its line is not known; it is shown on line 1."));
    }
    // The kind decides the readable rule; the hash stays the internal id for dedupe and the quick fix.
    const rule = ruleOfKind(p.kind);
    // The tool takes the project by its registered name; a check with no name cannot be fixed from the editor.
    const fix: FindingFixTarget | null = isFixableRule(rule) && doc.project?.name && p.resource && p.key && p.locale
      ? { project: doc.project.name, problemId: p.id, resource: p.resource, key: p.key, locale: p.locale, language, rule } : null;
    out.push({ file: forward(p.file || p.resource), line: line || 1, severity, message: withRule(rule, parts.filter(Boolean).join(" ")),
      rule, code: p.id, tags: [], target: { command: FINDING_LINK, args: { project, key: p.key, locale: p.locale, problemId: p.id } },
      ...(fix ? { fix } : {}) });
  }
  addUnused(out, doc, choices, project, t);
  addNotes(out, doc, choices, project, t);
  addRemainder(out, doc, choices, project, inDocument, t);
  return limitPerFile(out, project, t);
}

/**
 * Fix (Problems-window flood): the contract caps rows per severity, not per file, so one language file whose texts
 * all fail one check (a validator that misjudged a whole language) put up to 500 lines per severity in the Problems
 * window, each saying the same thing. Here the same place and text is listed once, and a file lists at most
 * PER_FILE_CAP entries, most severe first; the rest become ONE entry on that file's line 1 that names the causes by
 * rule with their counts and says where the whole list and its fix are (the Problems screen). The remainder entry
 * (REMAINDER_CODE) is exempt: it is already the roll-up of the document's own cap.
 */
export function limitPerFile(entries: PanelEntry[], project: string, t: Translate): PanelEntry[] {
  // Duplicate emission: the same severity, place and text twice is one line for the person; the first stays.
  const seen = new Set<string>();
  const unique = entries.filter((e) => {
    const key = `${e.file}\x1f${e.line}\x1f${e.severity}\x1f${e.message}`;
    if (seen.has(key)) {
      return false;
    }
    seen.add(key);
    return true;
  });
  const perFile = new Map<string, PanelEntry[]>();
  for (const e of unique) {
    const list = perFile.get(e.file);
    // First entry of a file starts its list.
    if (!list) {
      perFile.set(e.file, [e]);
    } else {
      list.push(e);
    }
  }
  const out: PanelEntry[] = [];
  for (const [file, list] of perFile) {
    // Under the cap: the file's entries stay as they are, in document order.
    if (list.length <= PER_FILE_CAP) {
      out.push(...list);
      continue;
    }
    // Most severe first (stable: document order inside a severity), so a cut never hides a broken text behind a hint.
    const ranked = list.filter((e) => e.code !== REMAINDER_CODE).sort((a, b) => RANK[a.severity] - RANK[b.severity]);
    const remainder = list.filter((e) => e.code === REMAINDER_CODE);
    const kept = ranked.slice(0, PER_FILE_CAP - 1);
    const cut = ranked.slice(PER_FILE_CAP - 1);
    // The causes by rule, biggest first, so the one entry says why the file is full (the root cause), not just how full.
    const byRule = new Map<string, number>();
    for (const e of cut) {
      byRule.set(e.rule, (byRule.get(e.rule) || 0) + 1);
    }
    const causes = [...byRule.entries()].sort((a, b) => b[1] - a[1]).slice(0, 3)
      .map(([rule, n]) => `${rule} ${n.toLocaleString("en-US")}`).join(", ");
    out.push(...kept, ...remainder, {
      file, line: 1, severity: "information",
      message: withRule(RULE_FILE_ROLLUP, t("{count} more problems in this file are not listed here ({causes}). Open the Problems screen to review them together and fix them in one run.",
        { count: cut.length.toLocaleString("en-US"), causes })),
      rule: RULE_FILE_ROLLUP, code: `${REMAINDER_CODE}:file:${file}`, tags: [],
      target: { command: PAGE_LINK, args: { page: "problems", project } },
    });
  }
  return out;
}

/**
 * The command link behind a Problems-panel entry's rule name, or null when the entry's message points nowhere.
 * Owner rule: a message that tells the person to open a screen ("Open the Problems screen ...") links to it. A
 * diagnostic cannot hold markup in its message, so the place is the rule's own link (Diagnostic.code.target): the
 * panel draws the rule name as a link and a click runs the entry's own page command. Only page targets qualify; a
 * finding target names the line the entry already sits on.
 */
export function pageLinkUri(target: ShowTarget): string | null {
  // A finding entry sits on the very line it names, so it points nowhere else and gets no link.
  if (target.command !== PAGE_LINK) {
    return null;
  }
  // Same encoding the notification links use: the argument list as JSON, then URI-encoded.
  return `command:${PAGE_LINK}?${encodeURIComponent(JSON.stringify([target.args]))}`;
}

/** The panel severity of a problem row, or null for a row the panel does not list (missing). */
function problemSeverity(severity: string): PanelSeverity | null {
  // Broken is an error; a warning (short label too) is a warning; missing texts stay on the screens.
  return severity === "broken" ? "error" : severity === "warning" ? "warning" : null;
}

/** Certain unused texts as faded hints on the English file; uncertain ones never (code may still use them). */
function addUnused(out: PanelEntry[], doc: ProjectCheck, choices: PanelChoices, project: string, t: Translate): void {
  if (!allowed("hint", choices)) {
    return;
  }
  let n = 0;
  for (const u of doc.unused || []) {
    // Uncertain: never offered for removal, so never listed as unused either.
    if (u.dynamic) {
      continue;
    }
    n += 1;
    // Same cap as the problem rows: the panel is a pointer, the screen is the list.
    if (n > PANEL_CAP) {
      break;
    }
    const line = typeof u.line === "number" && u.line > 0 ? u.line : null;
    const parts = [t("No code uses this text: {key}", { key: u.key })];
    if (!line) {
      parts.push(t("Its line is not known; it is shown on line 1."));
    }
    out.push({ file: forward(u.file || u.resource), line: line || 1, severity: "hint", message: withRule(ruleOfKind("unused"), parts.join(" ")),
      rule: ruleOfKind("unused"), code: `unused:${u.key}`, tags: ["unnecessary"], target: { command: FINDING_LINK, args: { project, key: u.key } } });
  }
}

/** Settings notes at their evidence line (item 4's file and line); a note without a file stays on the screen. */
function addNotes(out: PanelEntry[], doc: ProjectCheck, choices: PanelChoices, project: string, t: Translate): void {
  // The settings choice is off, or the check did not run the settings part (null: the tool's own folder).
  if (!choices.settings || !Array.isArray(doc.settings_notes)) {
    return;
  }
  for (const n of doc.settings_notes) {
    const severity = NOTE_SEVERITY[n.severity];
    // A note with no file (older tool, a rule that could not run) cannot be placed; the screen keeps it.
    if (!severity || n.rule_id === CHECK_FAILED || typeof n.file !== "string" || !n.file || !allowed(severity, choices)) {
      continue;
    }
    const line = typeof n.line === "number" && n.line > 0 ? n.line : null;
    const head = n.title && n.title !== n.rule_id ? `${n.title}: ${n.detail}` : n.detail;
    const parts = [head, n.fix || ""];
    // A bare path names the whole file: line 1, said so.
    if (!line) {
      parts.push(t("The note names the whole file; it is shown on line 1."));
    }
    // The tool's dotted rule id becomes a snake_case name; the dotted id stays the internal key.
    const rule = ruleOfNote(n.rule_id);
    out.push({ file: forward(n.file), line: line || 1, severity, message: withRule(rule, parts.filter(Boolean).join(" ")),
      rule, code: n.rule_id, tags: [], target: { command: PAGE_LINK, args: { page: "languages", project } } });
  }
}

/**
 * One Information entry on the English file when the document left rows out (contract cap): how many more the
 * Problems screen has. Counted from `groups` (exact rows per kind and severity) less the rows the document holds.
 */
function addRemainder(out: PanelEntry[], doc: ProjectCheck, choices: PanelChoices, project: string,
                      inDocument: Map<PanelSeverity, number>, t: Translate): void {
  const english = doc.source?.files?.[0]?.resource;
  // Nothing was left out, or there is no English file to put the entry on.
  if (!doc.problems_truncated || !english) {
    return;
  }
  let more = 0;
  for (const severity of ["error", "warning"] as const) {
    // Only severities the level lists: a hidden severity's rows are not "more" of this list.
    if (!allowed(severity, choices)) {
      continue;
    }
    const inGroups = (doc.groups || []).filter((g) => problemSeverity(g.severity) === severity).reduce((sum, g) => sum + (g.count || 0), 0);
    more += Math.max(0, inGroups - (inDocument.get(severity) || 0));
  }
  if (more <= 0) {
    return;
  }
  out.push({ file: forward(english), line: 1, severity: "information",
    message: withRule(RULE_MORE_PROBLEMS, t("{count} more problems are not listed here. Open the Problems screen to see them all.", { count: more.toLocaleString("en-US") })),
    rule: RULE_MORE_PROBLEMS, code: REMAINDER_CODE, tags: [], target: { command: PAGE_LINK, args: { page: "problems", project } } });
}

/** The held-age entry's internal id (one per redraw at most); its shown rule is RULE_HELD_ENTRIES. */
export const HELD_CODE = "saropa.held";

/**
 * The age of a check in plain words ("less than a minute", "12 minutes", "3 hours", "2 days"); null when *at* is not
 * a time. One unit only: a person judging whether the entries are still current needs the order of magnitude.
 */
export function ageWords(at: string, now: number, t: Translate): string | null {
  const then = Date.parse(at);
  // An unreadable time must never print "NaN minutes": the caller words the entry without an age.
  if (Number.isNaN(then)) {
    return null;
  }
  const minutes = Math.max(0, Math.floor((now - then) / 60_000));
  if (minutes < 1) {
    return t("less than a minute");
  }
  if (minutes < 60) {
    return minutes === 1 ? t("1 minute") : t("{count} minutes", { count: minutes });
  }
  const hours = Math.floor(minutes / 60);
  if (hours < 24) {
    return hours === 1 ? t("1 hour") : t("{count} hours", { count: hours });
  }
  const days = Math.floor(hours / 24);
  return days === 1 ? t("1 day") : t("{count} days", { count: days });
}

/**
 * The entry that tells the person the other entries are held: from the check made at *at*, while the newest check did
 * not finish. It sits on the project's English file and its quick fix opens the Problems screen, where Try Again is.
 * Null when the document has no English file to put it on.
 */
export function heldEntry(doc: ProjectCheck, at: string, now: number, project: string, t: Translate): PanelEntry | null {
  const english = doc.source?.files?.[0]?.resource;
  if (!english) {
    return null;
  }
  const age = ageWords(at, now, t);
  // The clock time beside the age: the age is true when the entry is drawn, the time stays true afterwards.
  const time = age === null ? null : new Date(Date.parse(at)).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  const text = age === null || time === null
    ? t("These problems are from an earlier check. The newest check did not finish, so they may be out of date. Open the Problems screen and press Try Again.")
    : t("These problems are from the check at {time}, {age} ago. The newest check did not finish, so they may be out of date. Open the Problems screen and press Try Again.", { time, age });
  return { file: forward(english), line: 1, severity: "information", message: withRule(RULE_HELD_ENTRIES, text),
    rule: RULE_HELD_ENTRIES, code: HELD_CODE, tags: [], target: { command: PAGE_LINK, args: { page: "problems", project } } };
}

/** The entries grouped by absolute file, the shape a DiagnosticCollection takes. */
export function byFile(entries: readonly PanelEntry[], folder: string): Map<string, PanelEntry[]> {
  const map = new Map<string, PanelEntry[]>();
  for (const e of entries) {
    const file = path.join(folder, ...e.file.split("/"));
    const list = map.get(file);
    // First entry of a file starts its list.
    if (!list) {
      map.set(file, [e]);
    } else {
      list.push(e);
    }
  }
  return map;
}

/** The lookup key of an entry by what the person sees: its line and its message (U+001F cannot occur in either). */
function placeKey(line: number, message: string): string {
  return `${line}\x1f${message}`;
}

/** What the controller writes to: the collection, behind a seam so tests need no vscode. */
export interface PanelSink {
  replace(files: Map<string, PanelEntry[]>): void;
  clear(): void;
}

/**
 * Owns the one collection. A project result with `ok` replaces it; a failed result keeps it (the last good entries
 * stay); a folder change clears it; level Off clears it and ignores results until the level is on again.
 */
export class PanelController {
  private folder: string | null = null;
  /** The `at` of the result whose entries are listed now; null while none are. Decides if a failure changes the list. */
  private heldAt: string | null = null;
  /** The quick fix's target per entry code, for the newest entries. */
  private targets = new Map<string, ShowTarget>();
  /**
   * The same targets by where the person sees the entry (line and message). The diagnostic's code is now the shared
   * rule name, so it no longer identifies one entry; the quick fix finds its entry by place and text instead.
   */
  private byPlace = new Map<string, ShowTarget>();
  /** The fix-on-the-line target per place, for the newest entries (same key as byPlace). */
  private fixByPlace = new Map<string, FindingFixTarget>();

  /** *now* is the clock, a parameter so a test can fix the age it expects. */
  constructor(private readonly sink: PanelSink, private readonly choices: () => PanelChoices, private readonly t: Translate,
              private readonly now: () => number = Date.now) {}

  /** A check finished. Only the project check feeds the panel; *folder* is the project it ran for. */
  onResult(result: CheckResult, folder: string | null): void {
    // Other kinds say nothing about the panel.
    if (result.kind !== "project") {
      return;
    }
    // A result for another folder than the one listed: the old entries belong to another project.
    if (folder !== this.folder) {
      this.clear();
      this.folder = folder;
    }
    const choices = this.choices();
    // Off: nothing listed and nothing kept.
    if (choices.level === "off") {
      this.clear();
      return;
    }
    // No folder lists nothing.
    if (!folder) {
      return;
    }
    // Fix (bugs/check_problems_tab_timeout.md section 3): a failed check kept whatever entries the panel held, while the
    // Problems tab drew the scheduler's last good rows, so the two could disagree (thousands of entries here, an empty
    // tab there). A failed result now lists exactly what the tab draws: its last good data. When the scheduler holds
    // none, the held entries belong to a result nobody can show or explain, so they go instead of posing as current.
    const source: { at: string; data: unknown } | null = result.ok ? result : result.lastGood;
    if (!result.ok) {
      if (!source) {
        // The tab has no rows to show; the panel must not show older ones. The card there says why and how to retry.
        if (this.heldAt !== null) {
          this.clear();
        }
        return;
      }
    }
    if (!source || !source.data) {
      return;
    }
    const doc = source.data as ProjectCheck;
    // Early states (no files, only English) still carry settings notes and unused texts; a failed document is never listed.
    if (doc.state === "failed") {
      return;
    }
    // Remembered so a later failure can tell whether the held entries are the ones the tab shows.
    this.heldAt = source.at;
    const entries = panelEntries(doc, choices, folder, this.t);
    // Fix: entries kept from an earlier check looked current, so a stopped check hid that they were old. Redrawn on
    // every failure (not only the first) so the age in the note moves with the failures that keep arriving.
    if (!result.ok) {
      const held = heldEntry(doc, source.at, this.now(), folder, this.t);
      if (held) {
        entries.push(held);
      }
    }
    this.targets = new Map(entries.map((e) => [e.code, e.target]));
    this.byPlace = new Map(entries.map((e) => [placeKey(e.line, e.message), e.target]));
    this.fixByPlace = new Map(entries.filter((e) => !!e.fix).map((e) => [placeKey(e.line, e.message), e.fix!]));
    this.sink.replace(byFile(entries, folder));
  }

  /** The project folder changed (or closed): the old entries go at once. */
  folderChanged(folder: string | null): void {
    // The same folder again (a refresh) keeps the entries.
    if (folder === this.folder) {
      return;
    }
    this.folder = folder;
    this.clear();
  }

  /** The panel choices changed: Off clears now; another level waits for the newest result (fed by the caller). */
  choicesChanged(latest: CheckResult | null): void {
    if (this.choices().level === "off" || !latest) {
      this.clear();
      return;
    }
    this.onResult(latest, this.folder);
  }

  /** The quick fix of an entry, by its code; null when the entry is not (any more) one of this panel's. */
  targetOf(code: string): ShowTarget | null {
    return this.targets.get(code) || null;
  }

  /** The quick fix of a shown diagnostic, by its 1-based line and message; null when it is not (any more) one of this panel's. */
  targetAt(line: number, message: string): ShowTarget | null {
    return this.byPlace.get(placeKey(line, message)) || null;
  }

  /** The fix-on-the-line target of a shown diagnostic, by its 1-based line and message; null when it has none (or is stale). */
  fixAt(line: number, message: string): FindingFixTarget | null {
    return this.fixByPlace.get(placeKey(line, message)) || null;
  }

  private clear(): void {
    // Nothing is listed any more, so no result's entries are held.
    this.heldAt = null;
    this.targets.clear();
    this.byPlace.clear();
    this.fixByPlace.clear();
    this.sink.clear();
  }
}

/** Read the three choices from the settings (the gear option gates the settings notes). */
export function readChoices(get: <T>(key: string, def: T) => T): PanelChoices {
  const level = get<string>("problemsPanel.level", DEFAULT_CHOICES.level);
  return {
    // An unknown stored value falls back to the default (Off): nothing is listed that the person did not turn on.
    level: (PANEL_LEVELS as readonly string[]).includes(level) ? level as PanelLevel : DEFAULT_CHOICES.level,
    unused: get<boolean>("problemsPanel.unused", DEFAULT_CHOICES.unused),
    settings: get<boolean>("problemsPanel.settingsNotes", DEFAULT_CHOICES.settings) && get<boolean>("audit.includeSettingsCheck", true),
  };
}

/** Something extension.ts disposes on deactivation. */
export interface PanelRegistration {
  dispose(): void;
}

/**
 * The vscode side: the one DiagnosticCollection behind a sink, and the quick fix provider for this panel's
 * entries. Required here, not at the top: plain node has no "vscode" module.
 */
export function registerProblemsPanel(choices: () => PanelChoices, t: Translate): { controller: PanelController; disposables: PanelRegistration[] } {
  const vscode = require("vscode") as typeof import("vscode");
  const collection = vscode.languages.createDiagnosticCollection(PANEL_SOURCE);
  const level: Record<PanelSeverity, import("vscode").DiagnosticSeverity> = {
    error: vscode.DiagnosticSeverity.Error, warning: vscode.DiagnosticSeverity.Warning,
    information: vscode.DiagnosticSeverity.Information, hint: vscode.DiagnosticSeverity.Hint,
  };
  const sink: PanelSink = {
    replace(files) {
      collection.clear();
      for (const [file, entries] of files) {
        collection.set(vscode.Uri.file(file), entries.map((e) => {
          // Whole line: the key's line is the place; the column is not known.
          const at = new vscode.Range(e.line - 1, 0, e.line - 1, Number.MAX_SAFE_INTEGER);
          const d = new vscode.Diagnostic(at, e.message, level[e.severity]);
          d.source = PANEL_SOURCE;
          // The readable rule name, never the internal hash id.
          d.code = e.rule;
          // Fix: "Open the Problems screen" in a rollup entry named a place with no way to click there. The rule name
          // now links to that screen (code.target), so the pointer is a real link.
          const link = pageLinkUri(e.target);
          if (link) {
            d.code = { value: e.rule, target: vscode.Uri.parse(link) };
          }
          // Unused texts are drawn faded, as VS Code draws unused code.
          if (e.tags.includes("unnecessary")) {
            d.tags = [vscode.DiagnosticTag.Unnecessary];
          }
          return d;
        }));
      }
    },
    clear() {
      collection.clear();
    },
  };
  const controller = new PanelController(sink, choices, t);
  const provider = vscode.languages.registerCodeActionsProvider({ scheme: "file" }, {
    provideCodeActions(_document, _range, context) {
      const actions: import("vscode").CodeAction[] = [];
      for (const d of context.diagnostics) {
        // Only this panel's own entries get the action; other tools' entries are theirs.
        if (d.source !== PANEL_SOURCE) {
          continue;
        }
        // The code is the shared rule name now, so the entry is found by its place and text.
        const target = controller.targetAt(d.range.start.line + 1, d.message);
        // An entry from an older result (the list was replaced meanwhile) has no target: no dead action.
        if (!target) {
          continue;
        }
        // The fix itself comes first (the preferred action, Ctrl+.), named for the act it does.
        const fix = controller.fixAt(d.range.start.line + 1, d.message);
        if (fix) {
          const fixAction = new vscode.CodeAction(fixTitle(fix.rule, t), vscode.CodeActionKind.QuickFix);
          fixAction.diagnostics = [d];
          fixAction.isPreferred = true;
          fixAction.command = { title: fixAction.title, command: FIX_COMMAND, arguments: [fix] };
          actions.push(fixAction);
        }
        const action = new vscode.CodeAction(t("Show in Saropa Translate"), vscode.CodeActionKind.QuickFix);
        action.diagnostics = [d];
        action.command = { title: action.title, command: target.command, arguments: [target.args] };
        actions.push(action);
      }
      return actions;
    },
  }, { providedCodeActionKinds: [vscode.CodeActionKind.QuickFix] });
  return { controller, disposables: [collection, provider] };
}
