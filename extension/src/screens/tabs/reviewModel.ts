/*
 * Run > Review: the pure model (no vscode import, so the unit tests cover all of it).
 *
 * Salvaged from branch review-list-unverified (e517069, extension/src/reviewModel.ts) and adapted to
 * the screens (BUILD_PLAN section 1):
 *   - kept: the reason list, the readers (attention list, chips, preview facts), the command builders
 *     and the selection file;
 *   - removed: logName (logFile.stamp is the one copy), the read-only "Save ... List" menu entries
 *     (the plan forbids Show buttons) and the data folder override argument (the run service and the
 *     checks pass the tool's environment; nothing on a screen chooses a folder);
 *   - added: --model on the redo preview and run (open handover item 6: a model picker with the
 *     current default selected), the six chips of plan 7.8, the levels list and project approval
 *     readers, model names with their version ("Qwen 3.5, 9B"), and the translator export and import.
 *
 * Also here: the newer-check list (`levels preview`), the every-project form of the list and of the
 * level changes (`levels ... --all-projects`), restore from a backup (`restore --json`) and the old
 * generator warning (`redo check`).
 *
 * Owner rules this file carries: no typed IDs, file or folder fields (chosen texts reach the CLI in a
 * selection file); old records that only say "qwen" are "Qwen, version unknown"; no time estimates.
 */

import { reportError, t } from "../../errorReport";
import { ReviewFilters, listFilterArgs, previewFilterArgs } from "./reviewFilters";

// ---- the list ---------------------------------------------------------------------------------

/** Why a translation is listed, in display order (hub/redo/find.py REASONS). */
export const REASONS = ["problem", "english_changed", "qwen", "nllb", "google", "english", "redone"] as const;
export type Reason = typeof REASONS[number];
/** Reasons that mean "made by an old engine" (one chip covers them all, plan 7.8). */
export const OLD_ENGINE_REASONS: readonly string[] = ["qwen", "nllb", "google", "english"];
/** Engines a redo may replace (hub/redo/find.py REDOABLE): every listed engine plus the tool's own and unknown. */
export const REDO_ENGINES = ["qwen", "nllb", "google", "english", "hub", "unknown"] as const;
/**
 * Rows sent per group (chip, language, reason) until Show More asks for the next page. The counts stay whole and
 * a group or chip action covers every row, sent or not. One page, so every text stays reachable and a project
 * with thousands of held texts never sends them all at once.
 */
export const GROUP_PAGE = 50;
/** The reason recorded with screen edits and level changes (the CLI asks for one). */
export const SCREEN_REASON = "Review screen";
/** The reason Reject Meaning records (C12 point 3: the rejection and its reason are kept, so a repeat shows). */
export const REJECT_REASON = "meaning rejected on the Review screen";

/** The chips of plan 7.8 plus "fails a newer check", in display order. The first five need action. */
export const CHIPS = ["held_back", "english_changed", "old_engine", "redone", "stricter", "approved", "locked"] as const;
export type ChipId = typeof CHIPS[number];
/** Chips whose rows wait for a person; Approved and Locked are there to look back and undo. */
export const ACTION_CHIPS: readonly ChipId[] = ["held_back", "english_changed", "old_engine", "redone", "stricter"];
/**
 * The chips of the every-project view: only what the level records and the preview know. Old engines
 * and undecided redos come from `redo attention`, which reads one project at a time.
 */
export const EVERY_CHIPS: readonly ChipId[] = ["held_back", "english_changed", "stricter", "approved", "locked"];
/**
 * The levels behind each chip of the every-project view. A change with nothing ticked sends these as
 * `--level` filters, so it covers exactly the rows the chip counts. "stricter" has no level.
 */
export const EVERY_LEVELS: Partial<Record<ChipId, readonly string[]>> = {
  held_back: ["failed"], english_changed: ["outdated"], approved: ["blind_approved", "native_approved"], locked: ["blocked"],
};

/** One translation that needs a look (redo-attention.v1 items[]). */
export interface ReviewItem {
  resource: string;
  key: string;
  locale: string;
  level: string;
  english: string;
  /** null when the text has no translation. */
  value: string | null;
  engine: string;
  /** "" when not recorded. */
  model: string;
  notes: string[];
  reasons: string[];
  /** Redo journal entry number while the redo is not decided, else null. */
  entry: number | null;
  /** The value before the redo (redone rows only). */
  oldValue: string | null;
  /** The hard check ids on the value; empty from an older tool. */
  findings?: string[];
}

/** The attention list. */
export interface AttentionData {
  project: string;
  total: number;
  items: ReviewItem[];
}

/** One row of the levels list (levels-list contract). */
export interface LevelRow {
  resource: string;
  key: string;
  locale: string;
  level: string;
  english: string;
  value: string | null;
  /** true, false, or null when unknown. */
  sourceChanged: boolean | null;
  /** The project's name, only in an every-project list. */
  project?: string;
  /**
   * Who made the current text (UI plan 9.9), from the language's history file (`levels list --made-by`):
   * the engine family and exact model, as `redo attention` names them. Absent from a list read without it.
   */
  engine?: string;
  model?: string;
}

/** The levels list. */
export interface LevelsData {
  counts: Record<string, number>;
  strings: LevelRow[];
}

/** Whether the tool may write this project's translation files (D30), and its name in the tool's list. */
export interface Approval {
  /** null when the project is not in the tool's list or the list could not be read. */
  approved: boolean | null;
  name: string | null;
  /**
   * Present (true) when the tool says it never writes this project (`protected` in projects-list.v1), so no approval
   * can change that. Every screen reads read-only from here, never from where reports or exports go.
   */
  protected?: true;
  /** The tool's reason for `protected` (projects-list.v1 `protected_by`): which rule, and the name or folder. */
  protectedBy?: { rule: "name" | "folder" | "variable"; value: string };
  /**
   * Every registered project's folder by name, from the same list. Every-project runs name projects by
   * name; their write declaration needs folders (RunRequest.writesIn). Absent when the list was unreadable.
   */
  folders?: Record<string, string>;
}

/** What the review check gives (checks/kinds/review.ts). */
export interface ReviewCheck {
  attention: AttentionData;
  /** null when the levels list could not be read; the attention list still shows (one result never hides another). */
  levels: LevelsData | null;
  approval: Approval;
  /** The folder whose reports\ takes exports: the project, or the tool's own for a protected project. */
  exportFolder: string | null;
  /** Texts a newer check fails; null or absent when that list could not be read. */
  stricter?: PreviewItem[] | null;
  /**
   * The newer-check list read without Narrow the list's --since/--check; present only while one of those is on
   * (otherwise `stricter` is already whole). The Translate home counts this one, so its number never follows a
   * choice made on Review. null when it could not be read.
   */
  stricterWhole?: PreviewItem[] | null;
  /**
   * The levels list read again with Narrow the list's problem and English-changed filters; present only
   * while one is on. It replaces `levels` for the approved and locked groups alone, so the counts and
   * texts everything else uses stay whole.
   */
  narrowed?: LevelsData | null;
  /** Runs that have a backup, newest first; null or absent when they could not be read. */
  backups?: BackupRun[] | null;
  /** Files of the project's old generator that would put saved values back; empty means none. */
  oldGenerator?: string[] | null;
}

/** What the every-project check gives (checks/kinds/reviewAll.ts). */
export interface EveryCheck {
  levels: LevelsData;
  /** null when the newer-check list could not be read. */
  stricter: PreviewItem[] | null;
}

/**
 * A row's id: its identity fields, which can hold any character, as JSON. An every-project row adds
 * the project, since two projects can hold the same file, key and language.
 */
export function itemId(i: { resource: string; key: string; locale: string; project?: string }): string {
  return JSON.stringify(i.project ? [i.project, i.resource, i.key, i.locale] : [i.resource, i.key, i.locale]);
}

/** A plain object, or null. */
function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

/** A string list from an unknown value (anything else gives an empty list). */
function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

/** JSON from CLI output text; null when it is not JSON. A note printed before the document is skipped. */
function jsonOf(output: unknown): unknown {
  if (typeof output !== "string") {
    return output;
  }
  const start = output.indexOf("{");
  if (start < 0) {
    return null;
  }
  try {
    return JSON.parse(output.slice(start));
  } catch (err) {
    // The document was cut or damaged: the caller shows "could not be read", and the head of the output goes to the log so
    // the cause (a traceback printed mid-document, a truncated pipe) can be found. Quiet: the Review card is the notice.
    reportError("review attention output", err, { quiet: true, severity: "warning", stderrTail: output.slice(start, start + 1000),
      what: t("The Review list could not be read."), todo: t("Open [the log](log:last) to see what the tool printed.") });
    return null;
  }
}

/** The attention list from the command's JSON (or its text); null when it is not the expected data. */
export function parseAttention(output: unknown): AttentionData | null {
  const raw = record(jsonOf(output));
  // Another schema means the CLI changed; refuse rather than show wrong rows.
  if (!raw || raw.schema !== "redo-attention.v1" || !Array.isArray(raw.items)) {
    return null;
  }
  const items = raw.items.map((x): ReviewItem => {
    const r = record(x) || {};
    return {
      resource: String(r.resource ?? ""), key: String(r.key ?? ""), locale: String(r.locale ?? ""),
      level: String(r.level ?? ""), english: String(r.english ?? ""),
      value: typeof r.value === "string" ? r.value : null,
      engine: String(r.engine ?? "unknown"), model: String(r.model ?? ""), notes: strings(r.notes),
      reasons: strings(r.reasons),
      entry: typeof r.entry === "number" ? r.entry : null,
      oldValue: typeof r.old_value === "string" ? r.old_value : null,
      findings: strings(r.findings),
    };
  });
  return { project: String(raw.project ?? ""), total: typeof raw.total === "number" ? raw.total : items.length, items };
}

/** The levels list from the command's JSON; null when it is not the expected data. */
export function parseLevels(output: unknown): LevelsData | null {
  const raw = record(jsonOf(output));
  // The levels list has no schema field; the two keys are its shape.
  if (!raw || !record(raw.counts) || !Array.isArray(raw.strings)) {
    return null;
  }
  const counts: Record<string, number> = {};
  for (const [level, n] of Object.entries(record(raw.counts)!)) {
    counts[level] = typeof n === "number" ? n : 0;
  }
  const rows = raw.strings.map((x): LevelRow => {
    const r = record(x) || {};
    return {
      resource: String(r.resource ?? ""), key: String(r.key ?? ""), locale: String(r.locale ?? ""),
      level: String(r.level ?? ""), english: String(r.english ?? ""),
      value: typeof r.value === "string" ? r.value : null,
      sourceChanged: typeof r.source_changed === "boolean" ? r.source_changed : null,
      // Present only with --all-projects (the one-project list keeps its shape).
      ...(typeof r.project === "string" && r.project ? { project: r.project } : {}),
      // Present only with --made-by (UI plan 9.9): the maker from the language's history file.
      ...(typeof r.engine === "string" ? { engine: r.engine, model: typeof r.model === "string" ? r.model : "" } : {}),
    };
  });
  return { counts, strings: rows };
}

/** Two folder paths name the same folder (Windows paths compare without case and slash style). */
export function samePath(a: string, b: string): boolean {
  const norm = (p: string) => p.replace(/[\\/]+/g, "/").replace(/\/$/, "").toLowerCase();
  return !!a && !!b && norm(a) === norm(b);
}

/** `protected_by` as the Approval carries it; an older tool, or an unknown rule, gives no reason. */
function protectedByOf(raw: unknown): Pick<Approval, "protectedBy"> {
  const r = record(raw);
  const rule = r?.rule;
  return (rule === "name" || rule === "folder" || rule === "variable") && typeof r?.value === "string"
    ? { protectedBy: { rule, value: r.value } } : {};
}

/** This project's approval from `projects list --json` (projects-list.v1), matched by folder. */
export function parseApproval(output: unknown, folder: string): Approval {
  const raw = record(jsonOf(output));
  if (!raw || raw.schema !== "projects-list.v1" || !Array.isArray(raw.projects)) {
    return { approved: null, name: null };
  }
  const projects = raw.projects.map(record);
  // Name to folder for every listed project; entries without both are skipped (they cannot be placed).
  const folders: Record<string, string> = {};
  for (const p of projects) {
    if (p && typeof p.name === "string" && p.name && typeof p.path === "string" && p.path) {
      folders[p.name] = p.path;
    }
  }
  const entry = projects.find((p) => p && typeof p.path === "string" && samePath(p.path, folder));
  // A folder the tool does not list yet: the write command itself says why it refuses.
  if (!entry) {
    return { approved: null, name: null, folders };
  }
  return { approved: entry.migration_approved === true, name: String(entry.name ?? "") || null, folders,
    // The tool's own word on read-only; an older tool sends none, and its write command still refuses.
    ...(entry.protected === true ? { protected: true as const, ...protectedByOf(entry.protected_by) } : {}) };
}

/** One stored translation a newer check fails (`levels preview --format json` rows[]). */
export interface PreviewItem {
  project: string;
  resource: string;
  key: string;
  locale: string;
  level: string;
  /** The texts, which the levels list does not carry for a plain translated row; absent from an older tool. */
  english?: string;
  value?: string;
  /**
   * The newer checks this text fails (`checks` of the preview row). Approve accepts exactly these, so a problem
   * the row never showed is never accepted with it (fix, code review). Absent from an older tool.
   */
  checks?: string[];
}

/** The newer-check list; null when the output is not it. */
export function parsePreview(output: unknown): PreviewItem[] | null {
  const raw = record(jsonOf(output));
  // No schema field: the checks and the rows are its shape.
  if (!raw || !Array.isArray(raw.checks) || !Array.isArray(raw.rows)) {
    return null;
  }
  return raw.rows.map((x): PreviewItem => {
    const r = record(x) || {};
    return { project: String(r.project ?? ""), resource: String(r.resource ?? ""), key: String(r.key ?? ""),
      locale: String(r.locale ?? ""), level: String(r.level ?? ""),
      ...(typeof r.english === "string" ? { english: r.english } : {}),
      ...(typeof r.value === "string" ? { value: r.value } : {}),
      // Only a list of names: Approve sends them back as the problems to accept.
      ...(Array.isArray(r.checks) ? { checks: strings(r.checks) } : {}) };
  });
}

/** The ids of the checks a newer-check list covers (`checks` of `levels preview --format json`). */
export function parsePreviewChecks(output: unknown): string[] {
  const raw = record(jsonOf(output));
  return raw ? strings(raw.checks) : [];
}

/** One run that has a backup (restore.v1 runs[]). */
export interface BackupRun {
  run: string;
  savedAt: string;
  files: string[];
}

/** The backup list; null when the output is not restore.v1's list. */
export function parseBackups(output: unknown): BackupRun[] | null {
  const raw = record(jsonOf(output));
  if (!raw || raw.schema !== "restore.v1" || !Array.isArray(raw.runs)) {
    return null;
  }
  return raw.runs.map((x) => record(x) || {})
    .map((r) => ({ run: String(r.run ?? ""), savedAt: String(r.saved_at ?? ""), files: strings(r.files) }))
    .filter((r) => r.run);
}

/** One text a backup's run wrote, and what restoring would do with it (restore.v1 items[]). */
export interface RestoreItem {
  resource: string;
  key: string;
  locale: string;
  /** ready, same, changed, protected, gone or bad_backup. */
  status: string;
  current: string | null;
  /** The text before the run; null when the run added it. */
  before: string | null;
}

/** The preview of one run's restore. */
export interface RestorePreview {
  run: string;
  items: RestoreItem[];
  /** Why writing would be refused, in the tool's words; null when it would not. */
  refused: string | null;
}

/** The preview; null when the output is not restore.v1's preview. */
export function parseRestorePreview(output: unknown): RestorePreview | null {
  const raw = record(jsonOf(output));
  if (!raw || raw.schema !== "restore.v1" || !Array.isArray(raw.items)) {
    return null;
  }
  const items = raw.items.map((x): RestoreItem => {
    const r = record(x) || {};
    return { resource: String(r.resource ?? ""), key: String(r.key ?? ""), locale: String(r.locale ?? ""),
      status: String(r.status ?? ""), current: typeof r.current === "string" ? r.current : null,
      before: typeof r.before === "string" ? r.before : null };
  });
  return { run: String(raw.run ?? ""), items, refused: typeof raw.refused === "string" ? raw.refused : null };
}

/** One text whose dropped singular wording would be put back (restore.v1 `kind: "singular"` items[]). */
export interface SingularItem {
  resource: string;
  key: string;
  locale: string;
  /** What the text says now (the singular wording is missing). */
  current: string | null;
  /** What it would say after the wording is put back. */
  after: string;
}

/** A text that lost singular wording but has no digit to turn into the count, so a person must write it. */
export interface SingularNeed {
  resource: string;
  key: string;
  locale: string;
}

/** The preview of one run's dropped singular wording (nothing written). */
export interface SingularPreview {
  run: string;
  items: SingularItem[];
  needs: SingularNeed[];
}

/** The singular preview; null when the output is not restore.v1's singular document. */
export function parseSingularPreview(output: unknown): SingularPreview | null {
  const raw = record(jsonOf(output));
  if (!raw || raw.schema !== "restore.v1" || raw.kind !== "singular" || !Array.isArray(raw.items)) {
    return null;
  }
  const items = raw.items.map((x): SingularItem => {
    const r = record(x) || {};
    return { resource: String(r.resource ?? ""), key: String(r.key ?? ""), locale: String(r.locale ?? ""),
      current: typeof r.current === "string" ? r.current : null, after: String(r.after ?? "") };
  });
  // needs_words is absent from an older tool's document; none is the safe reading.
  const needs = (Array.isArray(raw.needs_words) ? raw.needs_words : []).map((x): SingularNeed => {
    const r = record(x) || {};
    return { resource: String(r.resource ?? ""), key: String(r.key ?? ""), locale: String(r.locale ?? "") };
  });
  return { run: String(raw.run ?? ""), items, needs };
}

/** What putting the singular wording back of one run would do (read only). */
export function singularPreviewArgs(project: string, run: string): string[] {
  // "=" keeps a run folder name that starts with "-" from reading as an option.
  return ["restore", project, `--run=${run}`, "--singular", "--json"];
}

/** Put back the dropped singular wording of one run: one write run with a backup, which Undo takes back. */
export function singularApplyArgs(project: string, run: string): string[] {
  return ["restore", project, `--run=${run}`, "--singular", "--apply", "--reason", SCREEN_REASON, "--json"];
}

/** The run of the write a singular apply made (its `restore_run`, which Undo restores) and how many texts it wrote. */
export function parseSingularApplied(output: unknown): { run: string; restored: number } | null {
  const raw = record(jsonOf(output));
  if (!raw || raw.schema !== "restore.v1" || raw.kind !== "singular" || typeof raw.restore_run !== "string") {
    return null;
  }
  return { run: raw.restore_run, restored: typeof raw.restored === "number" ? raw.restored : 0 };
}

/** The old generator's files that would overwrite the tool's texts (redo-check.v1); null when not that. */
export function parseOldGenerator(output: unknown): string[] | null {
  const raw = record(jsonOf(output));
  if (!raw || raw.schema !== "redo-check.v1") {
    return null;
  }
  return raw.would_overwrite === true ? strings(raw.generator_files) : [];
}

// ---- chips and rows -----------------------------------------------------------------------------

/** The chips a listed item belongs to. */
export function chipsOfItem(item: ReviewItem): ChipId[] {
  const out: ChipId[] = [];
  if (item.reasons.includes("problem")) {
    out.push("held_back");
  }
  if (item.reasons.includes("english_changed")) {
    out.push("english_changed");
  }
  if (item.reasons.some((r) => OLD_ENGINE_REASONS.includes(r))) {
    out.push("old_engine");
  }
  if (item.reasons.includes("redone")) {
    out.push("redone");
  }
  return out;
}

/** The chip of a levels-list row: approved by a model or a person, or locked; else none. */
export function chipOfLevel(level: string): ChipId | null {
  if (level === "blind_approved" || level === "native_approved") {
    return "approved";
  }
  return level === "blocked" ? "locked" : null;
}

/** One row as the screen and the actions see it. */
export interface Row {
  id: string;
  chips: ChipId[];
  resource: string;
  key: string;
  locale: string;
  level: string;
  english: string;
  value: string | null;
  oldValue: string | null;
  entry: number | null;
  engine: string;
  model: string;
  notes: string[];
  reasons: string[];
  /** The project's name, only in the every-project view. */
  project?: string;
  /** The newer checks the text fails, set for a row of the "Fails a newer check" group (what Approve accepts). */
  newerChecks?: string[];
  /** The hard check ids on the value (redo-attention.v1 findings); absent from an older tool or a levels row. */
  findings?: string[];
}

/** A row for a text known only from the level records (no engine, redo or reason known). */
function levelRow(s: LevelRow, chips: ChipId[]): Row {
  // UI plan 9.9: the maker comes from the language's history file when the list carried it; before that
  // fix every approved or locked row said "Maker not recorded" although the history named its model.
  return { id: itemId(s), chips, resource: s.resource, key: s.key, locale: s.locale, level: s.level,
    english: s.english, value: s.value, oldValue: null, entry: null, engine: s.engine || "unknown", model: s.model || "", notes: [],
    reasons: [], ...(s.project ? { project: s.project } : {}) };
}

/** Give every text the newer-check list names the "stricter" chip, adding a row for one not listed yet. */
function addStricter(rows: Map<string, Row>, levels: readonly LevelRow[], items: readonly PreviewItem[], every: boolean): void {
  // A text the level list holds is shown from there; any other from the texts the preview row carries.
  const texts = new Map(levels.map((s) => [itemId(s), s]));
  for (const p of items) {
    const identity = { resource: p.resource, key: p.key, locale: p.locale, ...(every ? { project: p.project } : {}) };
    const id = itemId(identity);
    const known = rows.get(id);
    // The checks the row shows travel with it, so Approve accepts these and no other problem of the text.
    const checks = p.checks?.length ? { newerChecks: [...p.checks] } : {};
    if (known) {
      known.chips.push("stricter");
      Object.assign(known, checks);
      continue;
    }
    const text = texts.get(id);
    rows.set(id, { ...levelRow(text ?? { ...identity, level: p.level, english: p.english ?? "", value: p.value ?? null,
      sourceChanged: null }, ["stricter"]), ...checks });
  }
}

/** Every row of the every-project view: chips by level, then the newer-check list. */
export function everyRows(check: EveryCheck): Row[] {
  const rows = new Map<string, Row>();
  for (const s of check.levels.strings) {
    const chip = EVERY_CHIPS.find((c) => EVERY_LEVELS[c]?.includes(s.level));
    if (chip) {
      rows.set(itemId(s), levelRow(s, [chip]));
    }
  }
  addStricter(rows, check.levels.strings, check.stricter ?? [], true);
  return [...rows.values()];
}

/**
 * Every row of the check, attention items first. Approved and locked texts come from the levels list;
 * one that is also listed for attention gets the extra chip instead of a second row.
 */
export function allRows(check: ReviewCheck): Row[] {
  const rows = new Map<string, Row>();
  for (const i of check.attention.items) {
    rows.set(itemId(i), { id: itemId(i), chips: chipsOfItem(i), resource: i.resource, key: i.key, locale: i.locale,
      level: i.level, english: i.english, value: i.value, oldValue: i.oldValue, entry: i.entry, engine: i.engine,
      model: i.model, notes: i.notes, reasons: i.reasons, ...(i.findings?.length ? { findings: i.findings } : {}) });
  }
  // The approved and locked groups follow the narrowed list when Narrow the list made one.
  for (const s of (check.narrowed ?? check.levels)?.strings ?? []) {
    const chip = chipOfLevel(s.level);
    if (!chip) {
      continue;
    }
    const id = itemId(s);
    const known = rows.get(id);
    if (known) {
      // A person approved or locked it: the old engine that made it no longer asks for a look, and a
      // machine redo would be refused anyway (C12). Changed English and undecided redos still ask.
      known.chips = known.chips.filter((c) => c !== "old_engine");
      known.chips.push(chip);
      known.level = s.level;
    } else {
      rows.set(id, levelRow(s, [chip]));
    }
  }
  addStricter(rows, check.levels?.strings ?? [], check.stricter ?? [], false);
  return [...rows.values()];
}

/** The count of every chip (zero included: "Held back 0" is news). */
export function chipCounts(rows: readonly Row[]): Record<ChipId, number> {
  const counts = Object.fromEntries(CHIPS.map((c) => [c, 0])) as Record<ChipId, number>;
  for (const row of rows) {
    row.chips.forEach((c) => { counts[c] += 1; });
  }
  return counts;
}

/** The rows that wait for a person (at least one chip that needs action): the tab count. */
export function waiting(rows: readonly Row[]): number {
  return rows.filter((r) => r.chips.some((c) => ACTION_CHIPS.includes(c))).length;
}

/** The default chip: the largest group that needs action (plan 7.8); null when nothing waits. */
export function defaultChip(counts: Record<ChipId, number>): ChipId | null {
  let best: ChipId | null = null;
  for (const chip of ACTION_CHIPS) {
    // Ties keep the earlier chip, so held-back texts (a check failed) win over the others.
    if (counts[chip] > 0 && (best === null || counts[chip] > counts[best])) {
      best = chip;
    }
  }
  return best;
}

/** The rows of a chip, in list order. */
export function rowsOfChip(rows: readonly Row[], chip: ChipId): Row[] {
  return rows.filter((r) => r.chips.includes(chip));
}

/**
 * The rows an action covers: the chosen ids, or every row of the chip when nothing is chosen (the
 * primary button names that count). Ids not in the list are dropped: a row may have left since.
 */
export function pick(rows: readonly Row[], chip: ChipId | null, ids: readonly string[]): Row[] {
  if (ids.length) {
    const wanted = new Set(ids);
    return rows.filter((r) => wanted.has(r.id));
  }
  return chip ? rowsOfChip(rows, chip) : [];
}

// ---- groups: language, then why a check stopped the text ------------------------------------------

/** The chips whose texts a check stopped: their language groups are split again by the reason. */
export const STOPPED_CHIPS: readonly ChipId[] = ["held_back", "stricter"];

/**
 * Check id to reason code, first match wins (a pattern ending in "." is a family). The same families as the
 * PROBLEMS table of dashboard/js/screens/pluralPreview.js, so two screens never read one check two ways. The
 * order is also the order of precedence: a text with several faults is listed once, under the first.
 */
const REASON_CHECKS: readonly [string, string][] = [
  ["empty", "empty"],
  ["icu.categories_extra", "extra_form"],
  ["icu.categories", "forms_missing"],
  ["icu.hash_count", "number"],
  // Before the "icu." family, which would call these two a layout difference.
  ["icu.selector_overlap", "same_form"],
  ["icu.exact_form_shared", "exact_shared"],
  ["icu.", "structure"],
  ["parity.", "placeholders"],
  ["brace.", "placeholders"],
  ["dnt.count", "kept_word"],
  ["english.leftover", "english_left"],
  ["script.wrong", "alphabet"],
  ["length.ratio", "length"],
  ["loop.", "repeats"],
];

/**
 * Why a check stopped a row of one chip, as a reason code the screen words (review.reason.*). "" for a chip no
 * check stops. "other" is a check without its own words; "unnamed" is a row that names no check at all (a level
 * recorded as failed by an earlier run, or an older tool's list).
 */
export function stopReason(chip: ChipId, row: { findings?: readonly string[]; newerChecks?: readonly string[] }): string {
  if (!STOPPED_CHIPS.includes(chip)) {
    return "";
  }
  // The newer-check group is about the newer checks; held back is about the hard findings on the value.
  const own = chip === "stricter" ? row.newerChecks : row.findings;
  const ids = own?.length ? own : chip === "stricter" ? row.findings ?? [] : row.newerChecks ?? [];
  for (const [pattern, code] of REASON_CHECKS) {
    if (ids.some((id) => pattern.endsWith(".") ? id.startsWith(pattern) : id === pattern)) {
      return code;
    }
  }
  return ids.length ? "other" : "unnamed";
}

/** One language (of one project) in a chip, with its texts counted by reason. */
export interface GroupCount {
  locale: string;
  /** The project's name in the every-project view, else "". */
  project: string;
  count: number;
  /** Empty for a chip no check stops; else largest first. */
  reasons: { code: string; count: number }[];
}

/** Every chip's groups, counted over all rows (not only the ones sent). */
export function groupCounts(rows: readonly Row[]): Partial<Record<ChipId, GroupCount[]>> {
  const out: Partial<Record<ChipId, GroupCount[]>> = {};
  for (const chip of CHIPS) {
    const groups = new Map<string, { group: GroupCount; reasons: Map<string, number> }>();
    for (const row of rowsOfChip(rows, chip)) {
      const at = JSON.stringify([row.locale, row.project ?? ""]);
      const entry = groups.get(at)
        ?? { group: { locale: row.locale, project: row.project ?? "", count: 0, reasons: [] }, reasons: new Map<string, number>() };
      groups.set(at, entry);
      entry.group.count += 1;
      const code = stopReason(chip, row);
      // A chip no check stops has no second level, so no reason is counted.
      if (code) {
        entry.reasons.set(code, (entry.reasons.get(code) ?? 0) + 1);
      }
    }
    if (groups.size) {
      out[chip] = [...groups.values()].map((e) => ({ ...e.group,
        reasons: [...e.reasons].map(([code, count]) => ({ code, count })).sort((a, b) => b.count - a.count || a.code.localeCompare(b.code)) }));
    }
  }
  return out;
}

/** The key of one page of rows: the group Show More grows. */
export function pageKey(chip: ChipId, locale: string, project: string, reason: string): string {
  return JSON.stringify([chip, locale, project, reason]);
}

/**
 * The rows sent to the screen: the first GROUP_PAGE of every group, plus the extra pages Show More asked for
 * (`more`, by pageKey).
 */
export function shownRows(rows: readonly Row[], more: Readonly<Record<string, number>> = {}): Row[] {
  const keep = new Set<string>();
  for (const chip of CHIPS) {
    const sent = new Map<string, number>();
    for (const row of rowsOfChip(rows, chip)) {
      const at = pageKey(chip, row.locale, row.project ?? "", stopReason(chip, row));
      const n = sent.get(at) ?? 0;
      if (n < GROUP_PAGE + (more[at] ?? 0)) {
        keep.add(row.id);
        sent.set(at, n + 1);
      }
    }
  }
  return rows.filter((r) => keep.has(r.id));
}

/** The rows of one group of a chip, sent or not; no reason means the whole language. */
export function rowsOfGroup(rows: readonly Row[], chip: ChipId, locale: string, project: string, reason: string): Row[] {
  return rowsOfChip(rows, chip).filter((r) => r.locale === locale && (r.project ?? "") === project
    && (!reason || stopReason(chip, r) === reason));
}

/** Texts whose English changed but are not marked yet (Mark English Changed records them). */
export function unmarkedEnglishChanged(levels: LevelsData | null): number {
  return (levels?.strings ?? []).filter((s) => s.sourceChanged === true && s.level !== "outdated").length;
}

// ---- engines and models -------------------------------------------------------------------------

/** A model tag in plain parts: "qwen3.5:9b" is {name "Qwen", version "3.5", size "9B"}. */
export interface ModelParts {
  tag: string;
  name: string;
  version: string;
  size: string;
}

/** Display names of model families whose plain capitalization would be wrong. */
const FAMILY_NAMES: Record<string, string> = { qwen: "Qwen", llama: "Llama", gemma: "Gemma", mistral: "Mistral",
  phi: "Phi", deepseek: "DeepSeek", aya: "Aya", nllb: "NLLB" };

/**
 * The parts of a model tag (owner ruling: every model states its version plainly). A tag that does
 * not read as family, version and size keeps itself as the name, so nothing is hidden.
 */
export function modelParts(tag: string): ModelParts {
  const m = /^([A-Za-z]+)[-_]?(\d+(?:\.\d+)*)?(?:[-_.]?[A-Za-z]*)?(?::(\d+(?:\.\d+)?)([bBmM]))?/.exec(tag.trim());
  if (!m || !m[1]) {
    return { tag, name: tag, version: "", size: "" };
  }
  const family = m[1].toLowerCase();
  const name = FAMILY_NAMES[family] || family.charAt(0).toUpperCase() + family.slice(1);
  return { tag, name, version: m[2] || "", size: m[3] ? `${m[3]}${m[4].toUpperCase()}` : "" };
}

/** "Qwen 3.5 9B", "Qwen 3", or the tag itself (style guide 3.3: name and size, never the tag). */
export function modelLabel(tag: string): string {
  const p = modelParts(tag);
  const head = p.version ? `${p.name} ${p.version}` : p.name;
  return p.size ? `${head} ${p.size}` : head;
}

/** One choice of the redo model picker. */
export interface ModelChoice extends ModelParts {
  /** "6.6 GB", or "" when unknown. */
  sizeText: string;
  isDefault: boolean;
}

/** The picker: installed models with the current default first and selected. */
export interface ModelPicker {
  choices: ModelChoice[];
  /** The current default's tag, or null when the engine check has not answered. */
  defaultTag: string | null;
}

/** A size in bytes as "6.6 GB"; "" when unknown. */
function gbText(bytes: unknown): string {
  return typeof bytes === "number" && bytes > 0 ? `${(bytes / 1e9).toFixed(1)} GB` : "";
}

/**
 * The picker from the engines check (docs/CLI_REFERENCE.md status). Read defensively: the shape guessed
 * in BUILD_PLAN C-D (default.model, size_gb) is read too, since W2-8 adapts that check in parallel.
 */
export function modelPicker(engines: unknown): ModelPicker {
  const data = record(engines);
  const def = record(data?.default);
  const defaultTag = typeof def?.tag === "string" ? def.tag : typeof def?.model === "string" ? def.model : null;
  const choices: ModelChoice[] = [];
  const seen = new Set<string>();
  const add = (row: Record<string, unknown> | null, tag: string) => {
    if (!tag || seen.has(tag)) {
      return;
    }
    seen.add(tag);
    const size = gbText(row?.installed_size_bytes) || (typeof row?.download_text === "string" ? row.download_text : "")
      || (typeof row?.size_gb === "number" ? `${row.size_gb.toFixed(1)} GB` : "");
    choices.push({ ...modelParts(tag), sizeText: size, isDefault: tag === defaultTag });
  };
  const rows = Array.isArray(data?.models) ? data!.models.map(record) : [];
  // The default comes first, so the picker opens on it.
  if (defaultTag) {
    add(rows.find((r) => r?.tag === defaultTag) || record(def?.row), defaultTag);
  }
  for (const row of rows) {
    // Only installed models can redo now; one not downloaded is offered on Engines, not here.
    if (row && row.installed === true && typeof row.tag === "string") {
      add(row, row.tag);
    }
  }
  return { choices, defaultTag };
}

/** Who made a row's current text, for the "Made by" line. */
export interface MadeBy {
  /** qwen_unknown: old records that only say "qwen"; model: a known model; engine: an engine word only. */
  kind: "qwen_unknown" | "model" | "engine";
  engine: string;
  model: ModelParts | null;
}

/** Who made a row's text (plan 5.4: old records that only say "qwen" are "Qwen, version unknown"). */
export function madeBy(row: { engine: string; model: string; notes: string[] }): MadeBy {
  if (row.notes.includes("qwen_version_unknown") || (row.engine === "qwen" && !row.model)) {
    return { kind: "qwen_unknown", engine: "qwen", model: null };
  }
  if (row.model) {
    return { kind: "model", engine: row.engine, model: modelParts(row.model) };
  }
  return { kind: "engine", engine: row.engine, model: null };
}

// ---- the selection file ---------------------------------------------------------------------------

/** The selection file content the CLI reads with --select (levels and redo). */
export function selectionJson(items: readonly { resource: string; key: string; locale: string }[],
                              accept?: (item: { resource: string; key: string; locale: string }) => readonly string[] | null | undefined): string {
  // `accept` names, per item, the checks whose problems `levels approve` accepts with the approval
  // ("accept_findings": [ids]); only Approve passes it, for the texts of the "Fails a newer check" group.
  // Fix (code review): the item said `true`, and the tool accepted every problem of the text, also ones the row
  // never showed. An item with no checks named gets no marker, so approve refuses a text with a problem as before.
  return JSON.stringify(items.map((i) => {
    const ids = accept ? accept(i) : null;
    return { resource: i.resource, key: i.key, locale: i.locale, ...(ids && ids.length ? { accept_findings: [...ids] } : {}) };
  }));
}

/** The checks Approve accepts for a row: those the "Fails a newer check" group showed on it, else none. */
export function acceptedChecks(row: { chips: readonly ChipId[]; newerChecks?: readonly string[] }): readonly string[] | null {
  // Only that group's rows carry problems Approve may accept; any other row keeps approve's usual refusal.
  return row.chips.includes("stricter") && row.newerChecks?.length ? row.newerChecks : null;
}

// ---- command lines (translate.py arguments) ------------------------------------------------------

/** The attention list (read only; the review check). */
export function attentionArgs(project: string): string[] {
  return ["redo", "attention", project, "--format", "json"];
}

/**
 * Asks the levels list for the rows this screen shows only (held back, English changed, approved,
 * locked); the counts stay whole. Fix: the whole list of a large project is tens of millions of
 * characters, which froze the extension host while it was read and never arrived whole.
 */
const REVIEW_ROWS_FLAG = "--review-rows";

/**
 * The levels list (read only; the review check). `filters` are the Narrow the list choices: with
 * --has-finding or --source-changed the list holds only those texts, so the check reads this form a
 * second time for the approved and locked groups and keeps the whole list for everything else.
 */
export function levelsListArgs(project: string, filters?: ReviewFilters): string[] {
  // --made-by (UI plan 9.9): each text's maker from the language's history file, for the "Made by" line.
  return ["levels", "list", project, "--format", "json", REVIEW_ROWS_FLAG, "--made-by", ...(filters ? listFilterArgs(filters) : [])];
}

/** The tool's list of projects with their approval (read only; the review check). */
export function projectsListArgs(): string[] {
  return ["projects", "list", "--json"];
}

/**
 * Save an edited value through the one write path. Every argument after "--" is positional, so a
 * text or ID that starts with "-" is never read as an option.
 */
export function editArgs(project: string, item: { resource: string; key: string; locale: string }, value: string): string[] {
  // --json (set.v1): the answer names the backup run, which the row's Undo restores (plan 6b and 9.8). It
  // goes before "--", since everything after it is the text itself.
  return ["set", "--resource", item.resource, "--reason", SCREEN_REASON, "--json", "--", project, item.key, item.locale, value];
}

/**
 * Keep As Is (WS27 Design 5): the owner's `set` of the same text, revalidated, so an outdated text (its
 * English or its base changed) is current again without a new translation. The tool refuses it when the
 * file holds another text by now (set --keep-as-is).
 */
export function keepAsIsArgs(project: string, item: { resource: string; key: string; locale: string }, value: string): string[] {
  return ["set", "--resource", item.resource, "--reason", SCREEN_REASON, "--keep-as-is", "--", project, item.key, item.locale, value];
}

/** Keep the new values of redone rows (journal only). */
export function keepNewArgs(project: string, items: readonly { entry: number | null }[]): string[] {
  return ["redo", "keep", project, ...items.filter((i) => i.entry !== null).flatMap((i) => ["--number", String(i.entry)]),
    "--reason", SCREEN_REASON];
}

/** Keep listed rows as they are and stop listing them (journal only). */
export function dismissArgs(project: string, selectFile: string): string[] {
  return ["redo", "dismiss", project, "--select", selectFile, "--reason", SCREEN_REASON];
}

/** Where a redo's old text was found (hub/redo/find.py SOURCES): the tool's own records, an old cache, or nowhere. */
export const REDO_SOURCES = ["hub", "old_cache", "none"] as const;
export type RedoSource = (typeof REDO_SOURCES)[number];

/**
 * What narrows a redo beyond the chosen texts: the old model that made them and where their old text was
 * found (redo --old-model and --source). Both are filters over the chosen texts, so null means no filter.
 */
export interface RedoNarrow {
  /** An old model's tag as the tool recorded it; matched as a pattern by the command. */
  oldModel: string | null;
  source: RedoSource | null;
}

/** No narrowing: the chosen texts as they are. */
export const NO_NARROW: RedoNarrow = { oldModel: null, source: null };

/** The redo engines and the chosen model, shared by preview and run so both plan the same thing. */
function redoTail(selectFile: string, model: string | null, narrow: RedoNarrow): string[] {
  return [...REDO_ENGINES.flatMap((e) => ["--engine", e]), "--select", selectFile,
    // "=" keeps a model tag that starts with "-" from reading as an option.
    ...(narrow.oldModel ? [`--old-model=${narrow.oldModel}`] : []),
    ...(narrow.source ? ["--source", narrow.source] : []),
    ...(model ? ["--model", model] : [])];
}

/** The preview of a model redo (no model runs; ends with the facts line the confirmation names). */
export function redoPreviewArgs(project: string, selectFile: string, model: string | null, narrow: RedoNarrow = NO_NARROW): string[] {
  return ["redo", "preview", project, ...redoTail(selectFile, model, narrow), "--page-facts"];
}

/**
 * The model redo itself (runs only after the inline confirmation; it alone carries the go-ahead). `startedAt` (W5)
 * is the ISO moment of the click: Resume runs these same args again, and the tool then leaves out the texts this
 * redo already redid (they are the hub's own values now and still match --engine hub and --select).
 */
export function redoRunArgs(project: string, selectFile: string, model: string | null, narrow: RedoNarrow = NO_NARROW,
  startedAt: string | null = null): string[] {
  // "=" keeps the value glued to its flag, as for the other values a person cannot type here.
  return ["redo", "run", project, ...redoTail(selectFile, model, narrow), ...(startedAt ? [`--started-at=${startedAt}`] : [])];
}

/** The decisions of an earlier redo (hub/redo/journal.py): not decided yet, kept, or put back. */
export const REDO_DECISIONS = ["pending", "kept", "restored"] as const;
export type RedoDecision = (typeof REDO_DECISIONS)[number];

/**
 * The earlier redos of one run (or of every run when `run` is empty), optionally only those with one
 * decision (read only; redo review --run, --all and --decision).
 */
export function redoReviewArgs(project: string, run: string, decision: RedoDecision | null): string[] {
  // "=" keeps a run id that starts with "-" from reading as an option.
  return ["redo", "review", project, ...(run ? [`--run=${run}`] : ["--all"]), ...(decision ? ["--decision", decision] : []),
    "--format", "json"];
}

/** One earlier redo (redo-review.v1 entries[]). */
export interface PastRedo {
  number: number;
  decision: RedoDecision;
  runId: string;
  key: string;
  locale: string;
  english: string;
  oldValue: string;
  newValue: string;
}

/** The earlier redos; null when the output is not redo-review.v1. */
export function parsePastRedos(raw: unknown): PastRedo[] | null {
  const data = record(raw);
  if (!data || data.schema !== "redo-review.v1" || !Array.isArray(data.entries)) {
    return null;
  }
  const text = (v: unknown): string => (typeof v === "string" ? v : "");
  return data.entries.map(record).filter((e): e is Record<string, unknown> => !!e).map((e) => ({
    number: typeof e.number === "number" ? e.number : 0,
    decision: (REDO_DECISIONS as readonly string[]).includes(String(e.decision)) ? e.decision as RedoDecision : "pending",
    runId: text(e.run_id), key: text(e.key), locale: text(e.locale), english: text(e.english),
    oldValue: text(e.old_value), newValue: text(e.new_value),
  }));
}

/** With translation runs off, Redo marks the texts to redo in the next run (levels queue). */
export function queueArgs(project: string, selectFile: string): string[] {
  return ["levels", "queue", project, "--select", selectFile, "--include-translated", "--reason", SCREEN_REASON, "--apply"];
}

/** Approve, lock, unlock, or use English (removes the translation) for the chosen rows. */
export function levelArgs(what: "approve" | "block" | "unblock" | "clear" | "reject", project: string, selectFile: string,
                          actionId?: string): string[] {
  // Approve names its action, so the Undo it offers takes back exactly that action (levels undo --action-id),
  // and asks for the JSON report, so the screen says what was really written and skipped (fix, code review).
  return ["levels", what, project, "--select", selectFile, "--reason", what === "reject" ? REJECT_REASON : SCREEN_REASON,
    ...(actionId ? ["--action-id", actionId, "--json"] : []), "--apply"];
}

/** One text `levels approve --json` skipped or refused, with the code the screen words (audit.levels.SKIP_CODES). */
export interface ApproveSkip {
  project: string;
  key: string;
  locale: string;
  /** findings, outdated, locked, already, missing, failed or refused. */
  code: string;
}

/** What one `levels approve --json` really did (its report document). */
export interface ApproveReport {
  /** Texts that changed: a level record, or a new acceptance on an approved text. */
  written: number;
  /** Texts the plan left alone, then texts refused while writing. */
  skipped: ApproveSkip[];
  refused: ApproveSkip[];
  /** The tool's own sentences for a project-wide refusal or an unreadable file (they name their fix). */
  problems: string[];
}

/** The report of `levels approve --json`; null when the output is not one (the screen then claims nothing). */
export function parseApproveReport(output: unknown): ApproveReport | null {
  const raw = record(jsonOf(output));
  // The written count is the one fact the line is built from: without it, the document is not the report.
  if (!raw || typeof raw.written !== "number" || !Array.isArray(raw.skipped) || !Array.isArray(raw.refused)) {
    return null;
  }
  const items = (list: unknown[]): ApproveSkip[] => list.map((x) => record(x) || {})
    .map((r) => ({ project: String(r.project ?? ""), key: String(r.key ?? ""), locale: String(r.locale ?? ""),
      code: String(r.code ?? "refused") }));
  return { written: raw.written, skipped: items(raw.skipped), refused: items(raw.refused), problems: strings(raw.problems) };
}

/** The counts `levels undo --json` answers: level changes taken back and accepted problems flagged again. */
export function undoCounts(docs: readonly unknown[]): { levels: number; findings: number } | null {
  let levels = 0;
  let findings = 0;
  let any = false;
  for (const doc of docs) {
    const raw = record(jsonOf(doc));
    // Only a finished undo's document counts; a refusal or another shape adds nothing.
    if (raw && raw.ok === true && typeof raw.levels === "number" && typeof raw.findings === "number") {
      levels += raw.levels;
      findings += raw.findings;
      any = true;
    }
  }
  return any ? { levels, findings } : null;
}

/** Take back one Approve: its level changes and the findings it accepted (Review's Undo after Approve). */
export function levelsUndoArgs(project: string, actionId: string): string[] {
  return ["levels", "undo", project, "--action-id", actionId, "--reason", SCREEN_REASON, "--json"];
}

/** Put the old values of redone rows back. */
export function restoreArgs(project: string, items: readonly { entry: number | null }[]): string[] {
  return ["redo", "restore", project, ...items.filter((i) => i.entry !== null).flatMap((i) => ["--number", String(i.entry)]),
    "--reason", SCREEN_REASON];
}

/** Who wrote the answers of a corrections file (import.v1 `--origin`): the owner, or an AI. */
export type ImportOrigin = "person" | "ai";

/**
 * Import a corrections file: the preview, then the import. `--origin ai` records the answers as machine text (never
 * protected); a person's answers need no flag, since that is the tool's default, so Review's arguments stay as before.
 */
export function importArgs(project: string, file: string, preview: boolean, origin: ImportOrigin = "person",
  acceptEnglish = false, runId: string | null = null): string[] {
  // acceptEnglish: Accept as Translated, whose file holds only the rows refused for matching the English (import.v1).
  // runId: the backup run named before the write (--run-id), so a Stop part-way can still find and undo what was
  // written; a preview writes nothing and needs none.
  return ["import_overrides", project, file, ...(origin === "ai" ? ["--origin", "ai"] : []),
    ...(acceptEnglish ? ["--accept-english", "all"] : []), ...(runId && !preview ? ["--run-id", runId] : []),
    ...(preview ? ["--dry-run"] : []), "--json"];
}

/**
 * A new run id for an import the screen starts, in the tool's own form (import-<UTC time>-<8 hex>), so a Stop
 * part-way can still name the run's backup. The random part keeps two imports in one second apart; the tool
 * refuses an id whose backup already exists, so a clash fails safe and writes nothing.
 */
export function newImportRunId(now: Date = new Date(), random: () => number = Math.random): string {
  const stamp = now.toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
  const hex = Array.from({ length: 8 }, () => Math.floor(random() * 16).toString(16)).join("");
  return `import-${stamp}-${hex}`;
}

/** Record the texts whose English changed as outdated. */
export function detectArgs(project: string): string[] {
  return ["levels", "detect", project, "--apply"];
}

/** Allow the tool to write this project's translation files (owner ruling O1: the confirm click is the yes). */
export function approveProjectArgs(name: string): string[] {
  return ["projects", "approve", name, "--yes"];
}

/** Take the approval back: the tool no longer writes this project (Disallow Changes, one click). */
export function revokeProjectArgs(name: string): string[] {
  return ["projects", "revoke", name];
}

/** The facts line a redo preview ends with (hub/cli/redo.py PAGE_FACTS), or null. */
export function previewFacts(output: string): { count: number; models: string[]; project: string; approved: boolean;
  atRisk: number } | null {
  const line = output.split(/\r?\n/).reverse().find((l) => l.startsWith("page-facts: "));
  if (!line) {
    return null;
  }
  try {
    const f = JSON.parse(line.slice("page-facts: ".length));
    return { count: Number(f.count) || 0, models: Array.isArray(f.models) ? f.models.map(String) : [],
      project: String(f.project ?? ""), approved: f.approved === true, atRisk: Number(f.at_risk) || 0 };
  } catch {
    return null;
  }
}

// ---- the newer-check list, every project, restore and the old generator ------------------------------

/** The texts a newer check fails (read only). Without a project it covers every one. */
export function previewArgs(project: string | null, filters?: ReviewFilters): string[] {
  return ["levels", "preview", ...(project === null ? ["--all-projects"] : [project]), "--format", "json",
    ...(filters ? previewFilterArgs(filters) : [])];
}

/** The level list of every project (read only). */
export function levelsAllArgs(): string[] {
  return ["levels", "list", "--all-projects", "--format", "json", REVIEW_ROWS_FLAG];
}

/**
 * A level change over every project, narrowed to the levels of one chip; null for a chip with no
 * level, which must name its texts instead (without a filter the change would cover every text).
 */
export function everyLevelArgs(what: "approve" | "block" | "unblock" | "clear" | "queue", chip: ChipId): string[] | null {
  const levels = EVERY_LEVELS[chip];
  if (!levels) {
    return null;
  }
  return ["levels", what, "--all-projects", ...levels.flatMap((l) => ["--level", l]),
    ...(what === "queue" ? ["--include-translated"] : []), "--reason", SCREEN_REASON, "--apply"];
}

/** Record changed English as outdated in every project. */
export function detectAllArgs(): string[] {
  return ["levels", "detect", "--all-projects", "--apply"];
}

/** The runs that have a backup (read only). */
export function restoreListArgs(project: string): string[] {
  return ["restore", project, "--json"];
}

/** What restoring one run would do (read only). */
export function restorePreviewArgs(project: string, run: string): string[] {
  // "=" keeps a run folder name that starts with "-" from reading as an option.
  return ["restore", project, `--run=${run}`, "--json"];
}

/** True when restoring would write this text: ready, or a person's text with the option on. */
export function restorable(item: RestoreItem, includeProtected: boolean): boolean {
  return item.status === "ready" || (includeProtected && item.status === "protected");
}

/** Most keys named in one call, so a long list stays under the Windows command line limit. */
const KEYS_PER_CALL = 100;

/**
 * The commands that restore the ticked texts (none ticked: every restorable one) and how many they
 * write. Only restorable texts are named, so a text changed since the run does not fail the run. Keys
 * are grouped by file and language, because --key and --locale together mean every combination.
 */
export function restoreCalls(project: string, preview: RestorePreview, ids: readonly string[], includeProtected: boolean):
{ count: number; calls: string[][]; locales: string[] } {
  const wanted = new Set(ids);
  const chosen = preview.items.filter((i) => restorable(i, includeProtected) && (!wanted.size || wanted.has(itemId(i))));
  const base = ["restore", project, `--run=${preview.run}`, "--apply", "--reason", SCREEN_REASON,
    ...(includeProtected ? ["--include-protected"] : []), "--json"];
  // The languages of the texts put back: the run bar marks only those language rows as being written.
  const locales = [...new Set(chosen.map((i) => i.locale))];
  if (!chosen.length) {
    return { count: 0, calls: [], locales };
  }
  // Everything the run wrote is wanted and restorable: one call with no narrowing.
  if (chosen.length === preview.items.length) {
    return { count: chosen.length, calls: [base], locales };
  }
  const groups = new Map<string, RestoreItem[]>();
  for (const i of chosen) {
    const at = JSON.stringify([i.resource, i.locale]);
    groups.set(at, [...(groups.get(at) ?? []), i]);
  }
  const calls: string[][] = [];
  for (const items of groups.values()) {
    for (let from = 0; from < items.length; from += KEYS_PER_CALL) {
      const keys = items.slice(from, from + KEYS_PER_CALL).map((i) => `--key=${i.key}`);
      calls.push([...base, `--resource=${items[0].resource}`, `--locale=${items[0].locale}`, ...keys]);
    }
  }
  return { count: chosen.length, calls, locales };
}

/** Whether the project's old generator would undo the tool's texts (read only). */
export function oldGeneratorArgs(project: string): string[] {
  return ["redo", "check", project, "--format", "json"];
}

// ---- export for a translator, import of corrections ----------------------------------------------

/**
 * The export's columns, by position. The import reads the same positions, so a translator can rename
 * the headings or translate them without breaking the round trip.
 */
export const COL = { code: 0, language: 1, id: 2, english: 3, current: 4, corrected: 5, file: 6 } as const;

/** One CSV field, quoted when it holds a comma, quote, line break or leading/trailing space. */
function csvField(value: string): string {
  return /[",\r\n]|^\s|\s$/.test(value) ? `"${value.replace(/"/g, "\"\"")}"` : value;
}

/**
 * The spreadsheet for a translator: one row per text with an empty "corrected" column. A byte order
 * mark leads, so Excel opens the file as UTF-8 and every script shows correctly.
 */
export function exportCsv(header: readonly string[], rows: readonly Row[], languageName: (code: string) => string): string {
  const lines = [header.map(csvField).join(",")];
  for (const r of rows) {
    const cells = [r.locale, languageName(r.locale), r.key, r.english, r.value ?? "", "", r.resource];
    lines.push(cells.map(csvField).join(","));
  }
  return "﻿" + lines.join("\r\n") + "\r\n";
}

/**
 * Parse CSV (RFC 4180: quoted fields, doubled quotes, line breaks inside quotes). The separator is
 * read from the first line, since a spreadsheet saved in some regions uses ";" or a tab.
 */
export function parseCsv(text: string): string[][] {
  // A spreadsheet may start the file with a byte order mark, which would become part of the first
  // header. Written as an escape because the literal character is invisible in an editor.
  const body = text.replace(/^\uFEFF/, "");
  const firstLine = body.split(/\r?\n/, 1)[0] || "";
  const counts = [",", ";", "\t"].map((sep) => [sep, firstLine.split(sep).length - 1] as [string, number]);
  const sep = counts.sort((a, b) => b[1] - a[1])[0][1] > 0 ? counts[0][0] : ",";
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  for (let i = 0; i < body.length; i += 1) {
    const c = body[i];
    if (quoted) {
      if (c === "\"" && body[i + 1] === "\"") {
        field += "\"";
        i += 1;
      } else if (c === "\"") {
        quoted = false;
      } else {
        field += c;
      }
    } else if (c === "\"" && field === "") {
      quoted = true;
    } else if (c === sep) {
      row.push(field);
      field = "";
    } else if (c === "\n" || c === "\r") {
      // \r\n is one line end.
      if (c === "\r" && body[i + 1] === "\n") {
        i += 1;
      }
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else {
      field += c;
    }
  }
  // The last line may have no line end.
  if (field !== "" || row.length) {
    row.push(field);
    rows.push(row);
  }
  return rows.filter((r) => r.some((cell) => cell.trim() !== ""));
}

/** One correction, as import.v1 reads it. */
export interface Override {
  locale: string;
  key: string;
  from_value: string | null;
  new_value: string;
  reason: string;
  /** The one language file the answer is for (import.v1 row `resource`); absent: every file holding the key. */
  resource?: string;
}

/**
 * The corrections in a file the user picked: the exported spreadsheet with its "corrected" column
 * filled (rows left empty or unchanged are skipped), or a corrections file in the import's own JSON.
 * null when the file is neither.
 */
export function overridesFromFile(name: string, text: string): Override[] | null {
  if (/\.json$/i.test(name)) {
    const raw = record(jsonOf(text));
    if (!raw || !Array.isArray(raw.overrides)) {
      return null;
    }
    // Fix (failed translations report): the report's answer block lists every text with new_value "" for the AI to
    // fill; a row left empty is a text not answered, never an empty translation to write, so it is skipped.
    return raw.overrides.map(record).filter((o): o is Record<string, unknown> => !!o && typeof o.new_value === "string" && o.new_value.trim() !== "")
      .map((o) => ({ locale: String(o.locale ?? ""), key: String(o.key ?? ""),
        from_value: typeof o.from_value === "string" ? o.from_value : null, new_value: String(o.new_value),
        reason: typeof o.reason === "string" && o.reason ? o.reason : SCREEN_REASON,
        // The file the answer is for, when the row names one (the failed report does): kept so it lands only there.
        ...(typeof o.resource === "string" && o.resource ? { resource: o.resource } : {}) }));
  }
  const table = parseCsv(text);
  // The first row is the heading row of the export.
  if (table.length < 1 || table[0].length <= COL.corrected) {
    return null;
  }
  const out: Override[] = [];
  for (const cells of table.slice(1)) {
    const corrected = cells[COL.corrected] ?? "";
    const current = cells[COL.current] ?? "";
    // An empty or unchanged cell is not a correction.
    if (!corrected.trim() || corrected === current || !cells[COL.code] || !cells[COL.id]) {
      continue;
    }
    out.push({ locale: cells[COL.code].trim(), key: cells[COL.id].trim(), from_value: current === "" ? null : current,
      new_value: corrected, reason: SCREEN_REASON });
  }
  return out;
}

/** What an import preview found (import.v1). */
export interface ImportFacts {
  apply: number;
  /** Rows that need a person (drift, conflict, refused, unknown language, missing file). */
  problems: number;
  done: number;
}

/** The counts of an import.v1 document; null when it is not one. */
export function importFacts(json: unknown): ImportFacts | null {
  const raw = record(json);
  if (!raw || raw.schema !== "import.v1") {
    return null;
  }
  const counts = record(raw.counts) || {};
  const n = (k: string) => (typeof counts[k] === "number" ? counts[k] as number : 0);
  return { apply: n("apply"), done: n("done") + n("record"),
    problems: Array.isArray(raw.problems) ? raw.problems.length : 0 };
}

// ---- placeholders --------------------------------------------------------------------------------

/**
 * The placeholder names of a text: "{count}" and the name of an ICU form "{count, plural, ...}".
 * Only the top level is read; nested braces inside plural forms hold words, not names.
 */
export function placeholders(text: string): string[] {
  const names = new Set<string>();
  let depth = 0;
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] === "{") {
      if (depth === 0) {
        const m = /^\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,}]/.exec(text.slice(i));
        if (m) {
          names.add(m[1]);
        }
      }
      depth += 1;
    } else if (text[i] === "}" && depth > 0) {
      depth -= 1;
    }
  }
  return [...names];
}

/** Placeholders of the English that an edited text lost (the app would show a gap or fail). */
export function lostPlaceholders(english: string, value: string): string[] {
  const kept = new Set(placeholders(value));
  return placeholders(english).filter((n) => !kept.has(n));
}
