/*
 * Contract C-C (check scheduler) and C-D (JSON outputs): the types every check kind, tab controller
 * and sidebar reader shares. One result type per schema; the schema files are docs/contracts/*.md.
 *
 * Owner rule (plan 4A): read-only checks run by themselves; they never contact the network, never
 * write into the project (a failure log under reports\ is the one exception, choice C6), never load a
 * model and never carry the owner go-ahead.
 *
 * No vscode import.
 */
import { NotInCatalog } from "../envelope";
import { ProgressEvent } from "../progressLine";
import type { NextStep } from "../screens/coverage";

/** Every check kind (C-C). Each has a file checks/kinds/<kind>.ts. */
export const CHECK_KINDS = ["prereq", "project", "history", "repairs", "projconf", "engines", "keys", "pc", "settings",
  "review", "flutter", "reports", "bench",
  "review_all", "issues",
  // Translate > Finish: what the project's Git says changed (checks/kinds/git.ts).
  "git",
  // Setup > After Translating: the project's own steps after a translation run (checks/kinds/afterRun.ts).
  "after_run",
  // Problems' Repairs card: the translated texts the app's own copy of the files does not hold (checks/kinds/appFiles.ts).
  "app_files",
  // The Translate home's card for texts a stopped run left unsaved (checks/kinds/holding.ts).
  "holding",
  // Problems' Failed translations card: the report for an AI or a person, saved after every check (checks/kinds/failed.ts).
  "failed",
  // Translate > Website: the site's translation files, languages, publish gate and run scope (checks/kinds/site.ts).
  "site",
  // Translate > Translation readiness: proves each link of the Translate path without translating (checks/kinds/readiness.ts).
  "readiness",
  // Setup > Languages > Brand words: the list's layers and the suggested words, read only (checks/kinds/brands.ts).
  "brands",
  // Problems' Brief for AI Tool card: the texts that need an AI coding tool, and the briefs saved before (checks/kinds/handover.ts).
  "handover",
  // Translate > Status: every project's saved count and newest files (checks/kinds/status.ts).
  "status"] as const;
export type CheckKind = typeof CHECK_KINDS[number];

/** Something to undo later (the VS Code shape, declared here so this file needs no vscode import). */
export interface Disposable {
  dispose(): void;
}

/** One finished check. A failed one keeps the last good data beside the failure. */
export interface CheckResult<T = unknown> {
  kind: CheckKind;
  /** ISO time the check finished. */
  at: string;
  /** ISO time the check began, so a reader can tell whether it saw something that happened before it. */
  startedAt?: string;
  ok: boolean;
  /** The data of this run; null when it failed. */
  data: T | null;
  /** The newest successful result, kept while a recheck fails (plan 4A.3 "Last good check"). */
  lastGood: { at: string; startedAt?: string; data: T } | null;
  /** One plain line and, when one was written, the failure log (choice C6). */
  error?: { line: string; log?: string; cause?: { code: string; facts: Record<string, string | number> } };
  /**
   * What a failed run still produced, when its kind hands it over (the project check's settings
   * notes beside a load error). Never counts: screens read only the parts the kind documents.
   */
  partial?: T | null;
}

/** What a read-only CLI call gave. */
export interface CliResult {
  code: number | null;
  stdout: string;
  /** stderr without the progress lines. */
  stderr: string;
  /** stdout parsed as JSON, or null when it was not JSON. */
  json: unknown;
  /** Why it ended: a normal exit, a start failure, the time limit or a cancel. */
  reason: "exit" | "spawn" | "timeout" | "cancel";
  /** The failure cause the tool named (contract C-A); absent when it named none. */
  cause?: { code: string; facts: Record<string, string | number> };
  /** What a failure log needs to be debuggable; set by runCheckChild for every child it ran (absent in test doubles). */
  diag?: CliDiag;
}

/** The facts of one finished check child: enough to debug a failure from the log alone. */
export interface CliDiag {
  /** The whole command line (file and arguments), never the environment. */
  command: string;
  cwd: string;
  /** The child's process id, when it started. */
  pid?: number;
  /** The signal that ended it, when one did. */
  signal?: string;
  durationMs: number;
  /** The last progress step it reported ("Reading files, 3 of 9"); absent when it reported none. */
  lastStep?: string;
  /** The last lines it printed on stderr (progress lines included), at most 20, secrets removed. */
  stderrLines: string[];
}

/** The project a check works on: the folder open in the window (never chosen). */
export interface ProjectRef {
  name: string;
  folder: string;
}

/**
 * One command of a check that runs several one after the other. `id` names the step (activity.ts stepName gives its plain
 * words); `index` of `total` count from 1. A check that declares none shows no step in the header.
 */
export interface CheckStep {
  id: string;
  index: number;
  total: number;
}

/** What a check's run() is given. */
export interface CheckContext {
  /** The open project, or null with no folder open (kinds with needsFolder are not run then). */
  project: ProjectRef | null;
  /** The tool's own folder (holds scripts/translate.py), or null when it is not found. */
  repo: string | null;
  /** The tool's data folder (results, history, ui-cache). */
  data: string;
  /** The Python command as argv parts (["py", "-3"]). */
  python: string[];
  /**
   * Run scripts/translate.py with these arguments: read only, no owner go-ahead, progress lines on.
   * Progress lines reach the scheduler's onProgress for this kind, or *onProgress* when given: a kind that
   * runs several commands at once (review) merges their lines into one count instead of letting each
   * command's line replace the others'.
   */
  cli(args: string[], onProgress?: (event: ProgressEvent) => void): Promise<CliResult>;
  /** Run the Python command itself with these arguments (the prerequisite check needs it before the tool). */
  exec(args: string[]): Promise<CliResult>;
  /** A file check that needs no child (the tool files). */
  exists(file: string): boolean;
  /** Report progress from a kind that does its own work. */
  progress(event: ProgressEvent): void;
  /**
   * Say which command of several this check is on now (the scheduler times it). Optional so a test's stub context
   * needs none; a kind calls it as `ctx.step?.(...)`.
   */
  step?(step: CheckStep): void;
  /**
   * Write a failure log for one part of a check that went wrong while the rest passed (choice C6), and
   * give its path; undefined when none was written. A whole failed check is logged by the scheduler.
   */
  failureLog?(text: string): string | undefined;
  /** The result this kind gave last time (for incremental checks, C13). */
  previous: CheckResult | null;
  /**
   * This extension's own version, for the readiness check's version comparison with the tool files. Absent in tests
   * and hosts that cannot read it (the comparison is then skipped).
   */
  extensionVersion?: string;
  /** The Flutter text list's folder and English file the user chose by hand for this project; absent when none. */
  manifestPlace?: { folder: string | null; template: string | null };
  /**
   * The environment this check's children are spawned with. For the readiness check it is the one a Translate click
   * spawns with, minus the go-ahead; every other check keeps the inherited environment (no owner signal). The readiness check inspects it directly, so its guard proof does not rest on the child's word alone.
   */
  env?: Record<string, string | undefined>;
  /**
   * The environment the window inherited, before any spawn built its own from it. The readiness check runs the spawn
   * policy (pageGate.ownerSpawnLeaks) over it: markers here are expected and fine, a marker an owner-signaled spawn
   * would still carry is the failure.
   */
  parentEnv?: Record<string, string | undefined>;
}

/** When a kind runs by itself, besides its tabs opening (each tab controller lists its kinds). */
export interface CheckTriggers {
  /** Once when the extension starts, after start-up settles. */
  startup?: boolean;
  /**
   * When the VS Code window regains focus (plan 4.2: no "check again" button after an install). With
   * maxAgeMs, only once the result is older than that; without it, on every focus.
   */
  focus?: boolean;
  /** Glob patterns, relative to the project folder, whose changes rerun the kind (debounced). */
  files?: readonly string[];
  /** Other kinds whose successful end reruns this one (plan 4A.2 step 3). */
  after?: CheckKind[];
  /** Rerun this often while a screen that shows the kind is visible. */
  everyMs?: number;
  /** A cached result older than this counts as stale when a tab opens or the window regains focus. */
  maxAgeMs?: number;
}

/** One check kind (checks/kinds/<kind>.ts exports `kind`). */
export interface CheckDefinition<T = unknown> {
  kind: CheckKind;
  run(ctx: CheckContext): Promise<T>;
  triggers: CheckTriggers;
  /** True when the kind reads the project and cannot run with no folder open. */
  needsFolder?: boolean;
  /**
   * True when the kind reads the project's whole translation history and code (tens to hundreds of megabytes
   * on a large project). Heavy kinds run one at a time: several of them at once each load the same large files
   * and starved each other until all hit the ten-minute limit (see Scheduler.request).
   */
  heavy?: boolean;
  /**
   * True for data that holds for the whole PC and says nothing about the open project: other windows then
   * use it while it is within maxAgeMs instead of running the check again. Absent: never shared.
   */
  machineWide?(data: T | null): boolean;
}

/**
 * Thrown by a kind whose run is not built yet (Wave 2 builds it). The scheduler stores no result and
 * writes no log for it, so a screen shows "not checked yet" rather than a false failure.
 */
export class NotBuiltError extends Error {
  constructor(readonly kind: CheckKind) {
    super(`check ${kind} is not built yet`);
    this.name = "NotBuiltError";
  }
}

/** A stub kind: declared triggers, a run that says it is not built. */
export function stubKind<T = unknown>(kind: CheckKind, triggers: CheckTriggers, needsFolder = true): CheckDefinition<T> {
  return { kind, triggers, needsFolder, run: () => Promise.reject(new NotBuiltError(kind)) };
}

/**
 * Thrown by a kind whose CLI answered but not as the contract says. Its message is the one plain
 * line shown on the screen.
 */
export class CheckFailed extends Error {
  /** `partial`: what the failed run still produced (see CheckResult.partial); undefined when nothing. */
  constructor(line: string, readonly output = "", readonly partial?: unknown) {
    super(line);
    this.name = "CheckFailed";
  }
}

// ---- prerequisite check (built in W1-A) ------------------------------------------------

/** What the prerequisite check found, in plan 4.2 card order. */
export interface PrereqData {
  /** The first missing piece, or "ok". */
  state: "ok" | "no_tool" | "no_python" | "old_python" | "no_folder";
  python: { found: boolean; version: string | null; path: string | null; ok: boolean; command: string[] };
  tool: { found: boolean; folder: string | null };
  folder: { open: boolean; path: string | null };
  /** The lowest Python version accepted. */
  minimum: string;
}

// ---- C-D result types (one per schema) ------------------------------------------------

/** The fixed problem kinds (C-D). */
export type ProblemKind = "placeholder_changed" | "plural_broken" | "markup_broken" | "english_left" | "garbage" | "short_label" | "brand_changed"
  | "script_wrong" | "outdated" | "missing" | "unused";
export type ProblemSeverity = "broken" | "warning" | "missing" | "unused";

/** One removed text of project-check.v1 `removals.rows` (hub.memory.removals.Removal.as_dict). */
export interface RemovalRow {
  resource: string;
  key: string;
  locale: string;
  count: number;
  by_setting: number;
  by_click: number;
  rejected: number;
  last_at: string;
  checks: string[];
  last_value: string | null;
  repeat: boolean;
  /** The help a repeat gets, as codes: another_model, glossary, by_hand. Empty for a text removed once. */
  help: string[];
}

/** project-check.v1 `removals`. */
export interface RemovalsBlock {
  texts: number;
  removals: number;
  repeats: number;
  by_setting: number;
  rows: RemovalRow[];
  truncated: boolean;
  always_remove: boolean;
  /** The setting is on and the project allows changes: the window removes broken text after a check that found it. */
  auto_ready?: boolean;
  error: string | null;
}

/** project-check.v1 (`translate.py health <folder> --json`). */
export interface ProjectCheck {
  schema: "project-check.v1";
  generated_at: string;
  project: { name: string; folder: string; kind: "flutter" | "vscode_extension" | "web_json" | "unknown"; registered: boolean };
  state: "ok" | "no_files" | "only_english" | "failed";
  source: { locale: string; files: { resource: string; texts: number }[] };
  totals: { languages: number; texts: number; broken: number; warnings: number; missing: number; unused: number; unused_pending: boolean };
  /** Why the rules may not write this project's variant files; null when they may. Absent from an older tool. */
  rules_blocked?: "read_only" | "not_allowed" | null;
  languages: { locale: string; name: string; total: number; clean: number; warnings: number; broken: number; missing: number;
    english_fallback: number; clean_pct: string;
    /** Texts the rules have still to write (never counted as missing); absent from an older tool. */
    rules_pending?: number;
    /** broken + missing + rules_pending, and what closes them (coverage.ts); absent from an older tool. */
    left?: number;
    next?: NextStep | null;
    /** How many of `next.by_hand` have no translation at all. */
    missing_by_hand?: number;
    /** A regional or script variant: made by rules, or translated by a model. Null or absent for a plain language. */
    made_by?: "rules" | "model" | null;
    /** Why this language has broken texts and warnings (exact counts); absent from an older tool. */
    reasons?: { kind: ProblemKind; severity: ProblemSeverity; count: number }[] }[];
  groups: { kind: ProblemKind; severity: ProblemSeverity; count: number; checks: string[] }[];
  problems: { id: string; kind: ProblemKind; severity: ProblemSeverity; resource: string; key: string; locale: string; english: string;
    value: string; detail: string; known: boolean; where: { file: string; line: number }[];
    /** Set only on warnings that just the old checks (verify_locales, garbage scan) found. */
    found_by?: string[];
    /**
     * The limit and the length (characters) of the row's `length.blowup` check, from the tool's own finding; null
     * when the row has none, absent from an older tool. The screen never recomputes the rule.
     */
    blowup?: { limit: number; length: number } | null;
    /** Whether `repair` has a safe repair for this row, and its id. */
    fix?: { available: boolean; id: string | null };
    /** What closes this text when it is broken or missing (coverage.ts NextStep); null otherwise, absent from an older tool. */
    next?: keyof NextStep | null;
    /**
     * The language file and the key's 1-based line in it, as the hub's adapter located it (contract "Key lines").
     * `line` is null for a missing text or a missing language file; both are absent in documents from older tool versions.
     */
    file?: string; line?: number | null;
    /**
     * How often this text in this language was removed (C12 points 1-2: by a click, by the always-remove setting, or
     * a rejected meaning); `repeat` from two removals on. Null when never removed; absent from an older tool.
     */
    removed?: { count: number; by_setting: number; repeat: boolean } | null }[];
  problems_truncated: boolean;
  /**
   * `dynamic` true: uncertain (code may still read it), not in `totals.unused`, never removable.
   * `reason` and `where` (the evidence) come from tools with key scanner keyscan.2; older documents lack them.
   */
  unused: { key: string; resource: string; dynamic: boolean; reason?: string; pattern?: string; where?: { file: string; line: number }[];
    /** The English file and the key's line in it (null when unknown); absent from older tool versions. */
    file?: string; line?: number | null }[];
  /**
   * `fix` (what to change and where) and `title` (the kind's name) are absent from older tool versions.
   * `file` and `line` are `evidence` split by the tool (a bare path: line null; a failed-check note: both
   * null); absent from older tool versions, which then show `evidence` as text. Never parsed here.
   */
  settings_notes: { rule_id: string; severity: string; detail: string; evidence: string; fix?: string; title?: string;
    file?: string | null; line?: number | null }[] | null;
  /** True when the settings check was skipped because the project folder is the hub's own repository; absent otherwise. */
  hub_repo?: boolean;
  /**
   * What the tool does with the project's own language lists (project-check.v1 `language_lists`, only with the settings check).
   * `text` is the plain sentence for a card; `file` the file to edit when `unclear`; `choices` (additive, absent from an older
   * tool) are the competing files a person can pick between, each with the tool's own best candidate.
   */
  language_lists?: LanguageListsCheck;
  release: { ready: boolean; blockers: { kind: string; count: number }[] };
  since_last: { at: string; changes: { locale: string; kind: string; delta: number }[] } | null;
  /**
   * The checker version that judged this result (hub VALIDATOR_VERSION) and the one that judged the check before:
   * null on the first check, "" when that record predates the field. Absent from an older tool.
   */
  checker?: { version: string; last_version: string | null };
  incremental: { reread: number; reused: number };
  audit_file: string;
  /**
   * What Reports > Export Report does not show, by kind, with its texts counted (R-P12): today only the
   * warnings the old checks alone found. Empty when nothing is left out; absent from older tool versions.
   */
  report_left_out?: { kind: string; texts: number }[];
  /**
   * Every translation removed from the project (C12 points 1-2), per text and language with its count, repeats
   * first; `rows` capped (`truncated`), totals exact. `always_remove`: the setting is on. `error` "unreadable" when the
   * history could not be read (never shown as "nothing removed"). Absent from an older tool.
   */
  removals?: RemovalsBlock;
  /**
   * Language files left out of every count because they are not valid JSON (project-check.v1 `broken_files`): a file with
   * git merge-conflict markers (`kind` "conflict", `resolve` the Resolve Conflict preview) or any other invalid JSON
   * (`kind` "invalid_json", `resolve` null: no automatic fix). Absent from an older tool.
   */
  broken_files?: BrokenFile[];
  /** Keys a language file holds that no English file has (`count` exact, `items` capped). */
  extra_keys?: { count: number; items: { resource: string; locale: string; key: string;
    /** The language file and the key's line in it (null when unknown); absent from older tool versions. */
    file?: string; line?: number | null }[] };
  /** The old tool's saved translations of these texts, and how many are bad; null when unreadable. */
  saved_translations?: { checked: number; found: number } | null;
  /**
   * Set when the tool's issue record could not be updated after this check (issues.v1 sync); the check
   * itself still counts. Absent from older tool versions and null when the update went through.
   */
  issues_error?: { reason_key: string; line: string } | null;
  /**
   * Not in project-check.v1: the extension adds it (WS26) from Saropa Lints' envelope, the texts
   * written in code that belong in a catalog. Absent when Lints found none.
   */
  not_in_catalog?: NotInCatalog[];
}

/** project-check.v1 `language_lists`. */
export interface LanguageListsCheck {
  state: "found" | "none" | "unclear";
  text: string;
  file: string;
  files: string[];
  choices?: { kind: "python" | "dart"; files: string[]; best: string }[];
}

/** One language file that cannot be read as JSON (project-check.v1 `broken_files`). */
export interface BrokenFile {
  resource: string;
  path: string;
  locale: string;
  kind: "conflict" | "invalid_json" | string;
  /** The language's name ("Bengali"); absent from a document made before the check named it. */
  name?: string;
  /** The first marker's line (conflict) or where the reader gave up (invalid JSON); null when unknown. */
  line: number | null;
  column: number | null;
  /** Conflict blocks in the file (0 for other invalid JSON). */
  blocks: number;
  detail: string;
  /** Resolve Conflict's preview (resolve-conflict.v1 in short); null for invalid JSON, which has no automatic fix. */
  resolve: {
    blocks: number;
    decided: number;
    needs_person_count: number;
    /** The texts a person must choose, the first side already kept; both versions shown (at most 200). */
    needs_person: { key: string; reason: string; chosen: string; ours: string; theirs: string; english: string; line: number }[];
    truncated: boolean;
    /** Why the fix cannot run (plain words), or null. */
    refused: string | null;
  } | null;
}

/** repair.v1 (`translate.py repair <project> --preview --json`). */
export interface RepairPreview {
  repairs: { id: string; problem_id: string; kind: "restore_placeholder_name" | "restore_lost_placeholder" | "add_plural_form" | "restore_line_break" | "collapse_repeat" | "remove_control_token" | "restore_edge_space";
    resource: string; key: string; locale: string; before: string; after: string;
    highlight: { before: [number, number][]; after: [number, number][] }; needs_review: boolean; revalidated: boolean }[];
  /** Rows with no safe fix. `reason`, `key` and `locale` are absent from an older tool; the last two also for an id that matched nothing. */
  skipped: { problem_id: string; reason_key: string; reason?: string; resource?: string; key?: string; locale?: string }[];
  /**
   * The texts a Retranslate run (`run --level failed`) would send once the safe fixes are written: the same plan the
   * run makes, so the count and the run agree. Only on a whole-project preview; absent from an older tool.
   */
  retranslate?: { resource: string; key: string; locale: string }[];
  /** Why `retranslate` could not be listed (the run's plan failed to build); the retranslate counts are then unknown. */
  retranslate_error?: string;
}

/** repair-apply.v1 (`translate.py repair --apply --select FILE`). */
export interface RepairApply {
  written: number;
  refused: { id: string; reason: string }[];
  backup: string;
}

/** One render service reply (`translate.py render --serve`). */
export interface RenderReply {
  id: string;
  ok: boolean;
  forms: { category: string; sample: string; text: string; status: "ok" | "missing" | "wrong" }[];
  placeholders: { name: string; status: "ok" | "lost" | "renamed" | "extra" }[];
  findings: unknown[];
}

/** One lookup service reply (`translate.py lookup --serve`). */
export interface LookupReply {
  id: string;
  ok: boolean;
  key: string;
  english: string;
  values: { locale: string; value: string; problems: unknown[] }[];
  defined_in: { file: string; line: number };
}

/** One set of translation files the project check found (project-config.v1 `detected.resources[]`). */
export interface DetectedResource {
  name: string;
  /** The tool's reader for the files ("arb", "vscode_nls"). */
  adapter: string;
  /** The English file, project-relative. */
  source: string;
  /** Where each language's file is, with {file_tag} for the language. */
  pattern: string;
  locales: string[];
  /**
   * Page texts (saropa.com, adapter "html_tm"): the glob of the English page files (also sent as `source`), the
   * number of pages read and of distinct texts over them. Absent for every other set and from an older tool.
   */
  catalogs?: string;
  pages?: number;
  texts?: number;
}

/** A `{reason_key, reason}` refusal (contract common rules). */
export interface Refusal {
  reason_key: string;
  reason: string;
}

/** One changed field of a settings save preview (project-config-save.v1 `diff[]`). */
export interface ConfigDiff {
  field: "file" | "locales" | "dnt_terms" | "english_only" | "source" | string;
  before: string[];
  after: string[];
}

/** One language's tone as projconf `show` reports it (`config.register_languages`). */
export interface RegisterLanguage {
  value: string | null;
  source: "own" | "base" | "project" | "none";
  from: string | null;
  own: string | null;
  /** `source` and `from` as they would be without the language's own pick (names the "" choice). */
  unset: "own" | "base" | "project" | "none";
  unset_from: string | null;
  hand: boolean;
  default: string;
  some_texts: number;
}

/**
 * The settings in force of a project-config.v1 document (`config`). The first three are the original
 * fields; the optional rest were added for the settings UI plan step 8 (additive, so a tool older than
 * that sends none of them and the screens then draw no row for them).
 */
export interface ProjectConfigFields {
  locales: string[];
  dnt_terms: string[];
  english_only: string[];
  /** D9: the variety the prompt names for a language ({pt: "Brazilian Portuguese"}). */
  language_names?: Record<string, string>;
  /** Languages the settings spell differently in file names ({"pt-BR": ["pt_BR"]}); absent when none differs. */
  file_tags?: Record<string, string[]>;
  /** D8: the tone of each language set from a screen. */
  register?: Record<string, "formal" | "informal" | string>;
  /** D8: the tone for every text (the plain form, or a rule with no scope), or null. */
  register_all?: string | null;
  /**
   * D8: per listed language, the tone in force and where it comes from (projconf `register_languages`):
   * `source` own, base (a regional language takes its base language's), project or none; `from` the base
   * tag; `own` the tone set for this language alone; `hand` a shared hand-written rule (shown, never
   * rewritten); `default` the tone Fill Missing Tones gives it; `some_texts` rules for only some texts.
   */
  register_languages?: Record<string, RegisterLanguage>;
  /** D8: what Fill Missing Tones would write, {tag: default tone}; empty when every language has a tone. */
  register_missing?: Record<string, string>;
  /** D8: the longest tone the tool takes, in characters (a custom tone's text box limit). */
  register_max?: number;
  /** D10-D12: regional English from rules, with defaults filled in by the tool. */
  english_variants?: { enabled: boolean; keep_us_keys: string[]; protected_phrases: string[] };
  /** D4 and D5: the key patterns of each list, each once. */
  parity_exceptions?: string[];
  identical_allowed?: string[];
  /** The project's glossary rows. */
  glossary?: { term: string; translations: Record<string, string>; note: string | null }[];
  /** D9: the names offered for each listed language whose bare tag does not say which variety (pt, zh, es, fr). */
  varieties?: Record<string, string[]>;
  /** WS27: per language with regional varieties the project lists (never English). */
  variety_settings?: Record<string, VarietySettings>;
  /** WS27: per translation file, its "Regional files" choice (null when unset) and the format's default. */
  variety_fallback?: { resource: string; value: "full" | "base" | null; default: "full" | "base" | null }[];
  /**
   * UI plan 9.5: true while `locales` is the default languages for new projects (nothing saved for the project
   * yet). `projconf change --op use-default-languages` (or any language change) keeps the list as its own.
   */
  locales_from_defaults?: boolean;
  /**
   * D13 and D14: what the product is and who uses it, sent in every translation request ("" when not set),
   * with the tool's limits and a suggestion read from the project's own files while no description is set.
   * Absent from a tool older than this field.
   */
  context?: { description: string; audience: string; max_description: number; max_audience: number;
    suggestion: { text: string; source: string } | null };
  /**
   * The translation files of the settings in force, also those detection cannot guess from file names. Absent
   * from a tool older than this field.
   */
  resources?: FilePattern[];
}

/** One set of translation files by its English file and its per-language pattern. */
export interface FilePattern {
  /** The English file, project-relative; "" when the format names none. */
  source: string;
  /** Where each language's file is, with {file_tag} for the language. */
  pattern: string;
  /**
   * Page texts (saropa.com): the glob of the English page files. Its language files keep a made-by file beside
   * them (`de.prov.json` beside `de.json`), which Commit offers with them. Absent for every other set.
   */
  catalogs?: string;
  /**
   * The project's language tags in every spelling (added by finishModel.translationPatterns, not sent by the
   * tool): a captured file tag that is no real language tag counts only when it is one of these.
   */
  tags?: readonly string[];
}

/**
 * One language of project-config.v1 `config.variety_settings` (WS27 task 11, `name` task 12). `base` is the
 * base in force (the default until `explicit`); `active` is true only with an explicit base and `enabled`.
 */
export interface VarietySettings {
  base: string;
  explicit: boolean;
  default: string;
  /** Allowed bases (same script as the bare tag). */
  choices: string[];
  /** Every variety of the language. */
  varieties: string[];
  /** The language's tags the project lists, the bare tag included. */
  listed: string[];
  bare_listed: boolean;
  active: boolean;
  adapt: boolean;
  enabled: boolean;
  keep_base_keys: string[];
  protected_phrases: string[];
  /** What the existing bare texts are written in: `value` null means the person must say (Design 6b). */
  written_in: { configured: string | null; value: string | null; result: string | null; source: string | null;
    name: string | null; evidence: Record<string, number> };
  /** An old variety name on the bare tag, and what Convert would write (Design 10); null without a name. */
  name?: { tag: string; text: string; kind: "single" | "joined" | "custom";
    convert: { base: string; written_in: string | null; add_locales: string[] } | null } | null;
}

/**
 * One project of settings.v1 `projects[]` (`settings show --json`), the fields the project choices on
 * Audit > Overview and Run > Translate read. `copy_editable`, `active` and `run_locales` came with the
 * settings UI plan step 8, so they are optional for an older tool.
 */
export interface SettingsProject {
  name: string;
  /** True when `settings set project:<name>` saves (the project is approved); else it returns a change set. */
  editable: boolean;
  editable_reason: string | null;
  /** True while the project is not approved: the tool keeps its copy of the project's settings (ruling O-S2). */
  copy_editable?: boolean;
  /** E1: the project takes part in checks and background runs. */
  active?: boolean;
  /** E3: background runs are limited to these languages; empty means every language. */
  run_locales?: string[];
  settings: {
    allow_cloud_engines?: boolean;
    /** C12: nearby texts sent as examples; absent means on (the tool's default). */
    nearby_texts?: boolean;
    /** C13: format the JSON language files after a run and in Repair (the check always runs); absent means on. */
    format_json?: boolean;
    tm?: { share?: string; locales?: Record<string, string> };
    [key: string]: unknown;
  };
}

/** What is wrong with a damaged settings file. Every field is absent from a tool older than it. */
export interface SettingsProblem {
  /** The reader's or the schema check's own sentences. */
  problems?: string[];
  /** The failing line and column, from 1; only when the reader gave them. */
  line?: number;
  column?: number;
}

/**
 * project-config.v1 (`translate.py projconf <folder> show --json`).
 *
 * Fix (owner ruling, W2-2): `detected.resources` was typed as string[] and `names`, `available` and
 * `error` were missing, while the contract and the CLI give objects and those three fields.
 */
export interface ProjectConfig {
  schema?: "project-config.v1";
  /**
   * Set only when a settings file exists and cannot be read. `copy_path` (full path) is sent when the damaged
   * file is the tool's own copy, which lies outside the project.
   */
  error: (Refusal & { copy_path?: string } & SettingsProblem) | null;
  saved: { exists: boolean; file: string | null; in_hub: boolean };
  detected: { locales: string[]; resources: DetectedResource[]; candidates: { file: string; likely: boolean; reason?: string }[];
    /**
     * VS Code manifest files on disk that the settings leave out (their missing language files are
     * then never reported or created); `next` is the tool's sentence on how to add one. Optional: a
     * tool older than this field sends none.
     */
    unlisted?: { file: string; adapter: string; locales: string[]; next: string }[] };
  config: ProjectConfigFields;
  /** Language tag to English name, for every tag in the document. */
  names: Record<string, string>;
  /**
   * Per tag in `names`: whether its plural and ordinal (1st, 2nd) forms are checked (false: the tool has no
   * rule for that language and skips the check). Absent from a tool older than this field.
   */
  plural_checks?: Record<string, { plural: boolean; ordinal: boolean }>;
  /** Every language that can be added, sorted by name. */
  available: { locale: string; name: string }[];
  disagreements: { kind: "on_disk_not_listed" | "listed_not_on_disk" | string; locale: string }[];
  approved: boolean;
  /**
   * The project's name in the tool's list, which the background helper's jobs go by; null when the folder is
   * not listed. Absent from a tool older than this field.
   */
  registered_name?: string | null;
  /**
   * Added by the projconf check kind (not by `projconf show`): what Save to Project would write, from
   * `projconf save --preview --json`, when the tool holds its own copy; null otherwise.
   */
  save_preview?: { diff: ConfigDiff[]; refused: Refusal[] } | null;
}

/** project-config-save.v1 (`translate.py projconf <folder> save --preview|--apply --json`). */
export interface ProjectConfigSave {
  schema?: "project-config-save.v1";
  diff: ConfigDiff[];
  written: string | null;
  refused: Refusal[];
  /** Plan 9.8, only when written: the backup run `restore --run ID --apply` undoes (null: no Undo record). */
  backup_run?: string | null;
}

/** project-config-change.v1 (`translate.py projconf <folder> change --op OP --value V --json`). */
export interface ProjectConfigChange {
  schema?: "project-config-change.v1";
  applied: boolean;
  op: string;
  value: string;
  refused: Refusal[];
  /** True while the change takes effect only after Save to Project; absent from an older tool. */
  needs_save?: boolean;
  /** Only a list op (`english-variants add-keep-many|add-phrase-many`) sends counts. */
  counts?: { added: number; already: number; skipped: number };
  view: ProjectConfig;
  /** Only an applied set-source that took English files off the settings list: those files. */
  removed?: string[];
  /** Plan 9.8, only for an applied remove-locale: the backup run `restore --run ID --apply` undoes. */
  backup_run?: string;
}

/** progress-view.v1 (`translate.py status progress <name> --json`): history points per project. */
export interface ProgressView {
  schema: "progress-view.v1";
  projects: { name: string; locales: string[]; points: { time: string; source: string; locales: Record<string, unknown> }[];
    current: Record<string, unknown> }[];
  unreadable_audits: number;
}

/** bad-translations.v1 (`translate.py bad_translations --check --project PATH --json`). */
export interface BadTranslations {
  schema: "bad-translations.v1";
  project: string;
  checked: number;
  found: number;
  purged: number;
  bad: { locale: string; english: string; value: string; reason: string }[];
  bad_truncated: boolean;
}

/**
 * What the `history` check kind gives (Audit > Overview): the progress history of the project and the
 * bad saved translations, both worked out after the project check. `bad` is null when that part could
 * not be read; a failure there never hides the history.
 */
export interface OverviewHistory {
  /** The name the history is kept under (the project check's project name). */
  name: string;
  progress: ProgressView | null;
  bad: BadTranslations | null;
}

/** One reason a write is refused: a stable id and the sentence the tool wrote for it. */
export interface Refusal {
  reason_key: string;
  reason: string;
}

/** One step's last result on this PC, and one run of after-run-result.v1 (`last` has no `tail`). */
export interface AfterRunRun {
  name: string;
  /** done, failed, or not_started (the program could not start). */
  status: "done" | "failed" | "not_started";
  exit_code: number | null;
  /** The exit result in plain words (the step's own meaning for its code, else "Done" / "Failed with exit code N"). */
  result: string;
  started: string;
  finished: string;
  seconds: number;
  log: string;
  /** The last output lines (run results only). */
  tail?: string[];
}

/** A refusal or a skipped step of the after_run command: the stable id and the text that says what to do. */
export interface AfterRunReason {
  reason_key: string;
  reason: string;
  name?: string;
  detail?: string;
}

/** One step of after-run-steps.v1. */
export interface AfterRunStep {
  name: string;
  /** The command as one line, for showing. */
  command: string;
  /** It uploads or cannot be undone: every run and the automatic opt-in ask with its note first. */
  irreversible: boolean;
  note: string | null;
  exit_codes: Record<string, string>;
  /** Allowed to run on this PC (the owner's own act). */
  enabled: boolean;
  /** Changed since it was allowed: it must be allowed again before it runs. */
  changed: boolean;
  /** Runs by itself after a translation run. */
  auto: boolean;
  last: AfterRunRun | null;
  /**
   * Work item 18b (project scripts). Optional: a hub older than 18b sends none, and the card then draws the step
   * as a command that runs after a translation run, as before.
   *   when: after (default), before a translation run, before_commit (the cleanup a commit needs: right after
   *     translations are written, ahead of the Git step), check (reads as Passed / Found problems), manual (Run Now only);
   *   kind: "script" for a Python file in the project, run by the Python chosen on this PC;
   *   python: that Python, its version and whether it meets requires_python (null for a command step).
   */
  when?: AfterRunWhen;
  kind?: "command" | "script";
  script?: string | null;
  args?: string[];
  cwd?: string;
  requires_python?: string;
  python?: AfterRunPython | null;
}

/** When a project step runs by itself (18b); every step can also run on demand. */
export type AfterRunWhen = "after" | "before" | "before_commit" | "check" | "manual";

/** The Python a project script runs with on this PC (after-run-steps.v1 `python`, 18b). */
export interface AfterRunPython {
  path: string;
  /** False: the default (the Python running the tool). */
  chosen: boolean;
  version: string;
  free_threaded: boolean;
  /** It exists, answers and meets the script's requirement. */
  ok: boolean;
  problem: "not_found" | "not_python" | "wrong_version" | null;
  /** The problem said with its fix (choose another Python in the script's Python list). */
  problem_text: string | null;
  requires: string;
}

/** One Python on this PC (after-run-interpreters.v1, 18b). */
export interface AfterRunInstall {
  path: string;
  version: string;
  free_threaded: boolean;
  problem: string | null;
}

/** after-run-interpreters.v1 (`translate.py after_run <folder> interpreters --json`). */
export interface AfterRunInterpreters {
  schema: "after-run-interpreters.v1";
  default: AfterRunInstall;
  interpreters: AfterRunInstall[];
}

/** after-run-steps.v1 (`translate.py after_run <folder> list|enable|disable|auto --json`). */
export interface AfterRunSteps {
  schema: "after-run-steps.v1";
  project: string;
  error: AfterRunReason | null;
  approved: boolean;
  log_folder: string;
  steps: AfterRunStep[];
  applied: boolean;
  refused: AfterRunReason[];
}

/** One translated text the app's copy does not hold as the translation file has it (app-files.v1). */
export interface AppFilesText {
  key: string;
  english: string;
  translation: string;
  /** The app copy's value, or null when the copy lacks the text. */
  app: string | null;
}

/** One language of one set in app-files.v1: how many texts have not reached the app's copy, and the first of them. */
export interface AppFilesLanguage {
  locale: string;
  pending: number;
  /** The app has no file for this language yet: every translated text is pending. */
  app_missing: boolean;
  /** A file could not be read (the adapter's words); its texts are not counted. */
  unreadable: string | null;
  /** The project path of that unreadable file. */
  file?: string | null;
  texts: AppFilesText[];
  /** Pending texts not listed in `texts`. */
  more: number;
}

/**
 * One set of translation files and the app's copy of it. `how`: "found" (the one copy, kept by the tool), "chosen"
 * (the owner's pick on Setup > Languages), "default" (the best of several, until a pick). `app` null: no copy.
 */
export interface AppFilesLink {
  resource: string;
  translation: string;
  app: string | null;
  how: "found" | "chosen" | "default";
  options: string[];
  pending: number;
  languages: AppFilesLanguage[];
  /** The set could not be compared at all (unreadable English, refused settings); `file` null when unknown. */
  error?: { detail: string; file: string | null } | null;
}

/** app-files.v1 (`translate.py after_run <folder> app-files --json`): read only, writes only the tool's data. */
export interface AppFiles {
  schema: "app-files.v1";
  folder: string;
  error: { detail: string } | null;
  /** Every set of translation files a copy can be kept for, with its file pattern (absent from an older tool). */
  sets?: { resource: string; translation: string }[];
  links: AppFilesLink[];
  pending: number;
  refused?: AfterRunReason[];
}

/** after-run-result.v1 (`translate.py after_run <folder> run STEP|run-auto --json`). */
export interface AfterRunResult {
  schema: "after-run-result.v1";
  project: string;
  runs: AfterRunRun[];
  refused: AfterRunReason[];
  skipped: AfterRunReason[];
}

/** after-run-presets.v1 (`translate.py after_run <folder> presets --json`). */
export interface AfterRunPresets {
  schema: "after-run-presets.v1";
  presets: { id: string; name: string; suggested: boolean;
    steps: { name: string; command?: string | string[]; irreversible?: boolean; note?: string; exit_codes?: Record<string, string>;
      script?: string; args?: string[]; cwd?: string; requires_python?: string; when?: AfterRunWhen }[];
    /**
     * One plain sentence per step name: what the step does and why. Kept beside the steps (never inside one: a step
     * is written verbatim into the project's settings). A hub older than this sends none.
     */
    about?: Record<string, string> }[];
}

/** guard.v1 (`translate.py guard <folder> status|install|remove [--preview] --json`). */
export interface GuardStatus {
  schema: "guard.v1";
  /** The check is in the hook after the call (unchanged for status and previews). */
  installed: boolean;
  /** Project-relative hook file; null when there is no repository. */
  hook: string | null;
  /**
   * Only for a preview: what would be added or removed; null otherwise or when there is nothing to do. `by_hand`
   * (publish target): the lines are for the person to add, the step kind cannot be changed safely.
   */
  preview: { action: "install" | "remove"; file: string; lines: string[]; chains_existing: boolean; by_hand?: boolean } | null;
  refused: Refusal[];
  /** Commit status only, present when the installed check needs repair (`guard <folder> install` repairs it). */
  stale?: Refusal;
  /** `refresh` only: the out-of-date check script was rewritten. */
  refreshed?: boolean;
  /**
   * Publish target (findings surfacing item 6) and merge target (the pre-merge-commit hook); absent from the commit
   * output and from older tools.
   */
  target?: "commit" | "publish" | "merge";
  step?: string | null;
  steps?: { id: string; file: string; kind: string; supported: boolean; installed: boolean }[];
}

/** coverage-readme.v1 (`translate.py coverage_report --readme --project PATH [--preview] --json`). */
export interface CoverageReadme {
  schema: "coverage-readme.v1";
  project: string;
  /** Project-relative README; null when there is none. */
  file: string | null;
  /** The table differs from what the file holds. */
  changed: boolean;
  /** The table block now (null with no table yet) and after (null when refused for lack of a README). */
  before: string | null;
  after: string | null;
  written: boolean;
  refused: Refusal[];
}

/** One exported report or log in the project's reports folder (check kind "reports"). */
export interface ReportFile {
  /** The file name; also the id the screen names it by (never a path). */
  name: string;
  /** The full path; stays in the extension. */
  path: string;
  type: "web" | "table" | "doc" | "data" | "log";
  /** ISO time the file was last written. */
  at: string;
  /** How a run's log ended; null for a report or a log that does not say. */
  outcome: "done" | "failed" | "stopped" | "check_failed" | null;
  /** The run's own label from the first line of its log, else null. */
  label: string | null;
}

/** The data of check kind "reports": the past files, the commit check and the README table. */
export interface ReportsData {
  /** Where the project's reports and logs are (the tool's folder for a protected project). */
  folder: string;
  /** The tool's own reports folder (the all-projects report goes there), or null without the tool. */
  toolReports: string | null;
  /** Newest first, at most the screen's limit. */
  files: ReportFile[];
  /** How many report and log files there are in all. */
  total: number;
  /** The commit check; null when it could not be read. */
  guard: GuardStatus | null;
  /** The preview of the one change the commit check button would make (install or remove). */
  guardChange: GuardStatus | null;
  /** Check Before Every Publish: the chosen step's state, and the preview of the one change its button makes. */
  publish?: GuardStatus | null;
  publishChange?: GuardStatus | null;
  /**
   * Check Before Every Merge (guard.v1 --target merge): the merge hook's state, and the preview of the one change its
   * button makes. Absent from results cached before the merge target; null when an older tool cannot answer it.
   */
  merge?: GuardStatus | null;
  mergeChange?: GuardStatus | null;
  /** The preview of the README progress table; null when it could not be read. */
  readme: CoverageReadme | null;
  /** What the release check (`catalog_check`) stops with, under the rules the user ticked; null when unreadable. */
  gate: GateResult | null;
  /** The rules that produced `gate`, so the screen shows the ticks the numbers belong to. */
  gateOptions: GateOptions;
}

/** The rules of the release check the screen can tick (`catalog_check --fail-on any|--fail-on-missing|--fail-on-orphans`). */
export interface GateOptions {
  /** Known problems count too (`--fail-on any`); off: only problems that are new. */
  everyProblem: boolean;
  /** Missing translations stop it (`--fail-on-missing`). */
  missing: boolean;
  /** Texts a language file has but English no longer has stop it (`--fail-on-orphans`). */
  orphans: boolean;
}

/** catalog-check.v1, the part the screen shows (`translate.py catalog_check <folder> --format json`). */
export interface GateResult {
  schema: "catalog-check.v1";
  ok: boolean;
  checked: number;
  /** `settings`: critical project settings notes that stop it (0 from an older tool, which has none). */
  counts: { failing: number; missing: number; orphans: number; repeated: number; settings: number };
}

/** `keys list --json`: per engine, whether a key is stored (never the key). */
export type KeysList = { engine: string; stored: boolean; needs_key: boolean }[];

/** engines-status.v1 (the engine agent's shape; W2-8 adapts checks/kinds/engines.ts to it). */
export interface EnginesStatus {
  schema: "engines-status.v1";
  ollama: { installed: boolean; running: boolean; version: string | null };
  gpu: { vram_gb: number | null };
  default: { model: string; state: "current" | "old" | "not_installed" | "too_big"; replaced_by: string | null; evidence: unknown[] };
  models: { tag: string; name: string; size_gb: number; installed: boolean;
    // Null when the model's memory need or the card is unknown; only false means "does not fit this PC".
    fits: boolean | null; vram_need_gb: number | null;
    need_source: string; license: string; quality: unknown; in_use: boolean; state: string }[];
  list_date: string;
  list_age_days: number;
  online: null | Record<string, unknown>;
  redo_count: number;
  /** Installed models short of graphics memory now (read only); absent from an older tool. */
  memory?: { tag: string; code: "vram" | "vram_unknown"; need_bytes?: number; free_bytes?: number;
    apps?: { name: string; bytes: number }[]; apps_enough?: boolean }[];
}
