/*
 * Check kind "bench" (plan 7.9): what Run > Benchmark shows, read without running anything.
 *
 *   1. The request counts of a comparison, from `translate.py bench_run --dry-run`. A preview contacts
 *      nothing (no model server, no graphics card, no network) and writes nothing, so it is safe to
 *      run by itself; this is how the screen can show the count before any click.
 *   2. The results folders on this PC (the tool's data folder and the tool's own reports folder).
 *   3. The numbers of each, from `translate.py bench_report --in DIR --json` (offline; with no --out
 *      it writes nothing).
 *
 * A real comparison is never started here: that needs --i-said-run-it and the owner go-ahead, which
 * a check never carries.
 *
 * No vscode import.
 */
import * as nodeFs from "fs";
import * as path from "path";

import { CheckContext, CheckDefinition, CheckFailed } from "../types";

/** The two comparison sizes of `bench_run --size`. */
export const SIZES = ["small", "full"] as const;
export type BenchSize = typeof SIZES[number];

/**
 * The contestants `bench_run` can run (scripts/.shared/bench/adapters/__init__.py CANDIDATES). The
 * command has no machine list of them; a test fails when this copy and the Python table differ.
 */
export const CANDIDATE_IDS = ["A", "A0", "B", "R", "C", "C0", "C5", "D", "Q4", "H"] as const;

/** What `bench_run` compares when no contestant is named, per size (cmd_bench_run SIZE_DEFAULTS). */
export const DEFAULT_CANDIDATES: Readonly<Record<BenchSize, readonly string[]>> = {
  small: ["A", "B"],
  full: ["A", "A0", "B"],
};

/**
 * The language a comparison and a speed test start with: the one place it is set, so This PC > Models and
 * the speed test on Setup > Engine cannot show different languages. It is also `bench_run --size small`'s own.
 */
export const DEFAULT_LANGUAGE = "de";

/** One model as This PC > Models lists it: once, by its plain name. */
export interface BenchListModel {
  /** The contestant that runs it with its usual settings. */
  id: typeof CANDIDATE_IDS[number];
  name: string;
  kind: "general" | "translation";
  /** An earlier model kept for reference; the screen says "(older)". */
  older?: boolean;
  /** Contestants that are the same model with other settings (or a larger build); offered under Advanced. */
  variants: readonly typeof CANDIDATE_IDS[number][];
}

/** The listed models, in screen order. Every contestant is one of these or one of their variants (a test checks). */
export const MODELS: readonly BenchListModel[] = [
  { id: "A", name: "Qwen 3.5", kind: "general", variants: ["A0"] },
  { id: "Q4", name: "Qwen 4", kind: "general", variants: [] },
  { id: "B", name: "Index-Translate", kind: "translation", variants: [] },
  // The newer Hy-MT line is listed before the older one.
  { id: "H", name: "Hy-MT3", kind: "translation", variants: [] },
  { id: "C", name: "Hy-MT2", kind: "translation", variants: ["C0", "C5"] },
  { id: "D", name: "TranslateGemma", kind: "translation", variants: [] },
  { id: "R", name: "Qwen 3", kind: "general", older: true, variants: [] },
];

/** The listed model a contestant belongs to (itself or one of its variants), or undefined for an unknown id. */
export function listedModel(id: string): BenchListModel | undefined {
  return MODELS.find((m) => m.id === id || (m.variants as readonly string[]).includes(id));
}

/** The file `bench_report --out` writes beside the report: the check ratings as importable quality records. */
export const RATING_FILE = "rating.v1.json";
/** The measured scores a report writes beside it (quality.v1 records). */
export const QUALITY_FILE = "quality.v1.json";
/** The records "Add Results to Models" added from a run, kept beside it so its Undo removes exactly those. */
export const ADDED_FILE = "added_to_models.v1.json";

/** Newest results folders whose numbers are read; each one is a separate command. */
const MAX_RUNS = 5;
/** Request counts change only when the tool does, so they are read again after a day. */
const PLAN_MAX_AGE_MS = 24 * 60 * 60 * 1000;

/** One model in a bench-report.v1 document (docs/contracts/bench-report.v1.md). */
export interface BenchModel {
  id: string;
  model_id: string;
  tag: string;
  mode: string;
  broken_rate: number | null;
  good_rate: number | null;
  wrong_rate: number | null;
  sample: number;
  judged: number;
  date: string | null;
  /** The llama.cpp size this contestant ran at when the run fixed one (`bench_run --quant`); absent or null otherwise. */
  quant?: { quant: string; download_gb: number; model: string } | null;
  /**
   * The window this candidate ran at (its own load record; a model with a larger floor ran at that), and the window the
   * engine reported. Absent from an older tool and null when the run did not record them: the screen says "unknown".
   */
  num_ctx?: number | null;
  context_length?: number | null;
  /** Final answers whose spaces or line breaks the automatic fix restored before checking (absent from an older tool). */
  repaired?: number;
  gate_pass: boolean | null;
  verdict: "pass" | "fail" | "incomplete";
  reasons: string[];
}

/** One plain sentence of the rating notes: its string key, the named values and the English text. */
export interface RatingNoteLine {
  key: string;
  params: Record<string, unknown>;
  text: string;
}

/** The rating of one language, or of all counted languages (bench-rating.v1 "rating cell"). */
export interface RatingCell {
  rating: number | null;
  status: "measured" | "not tested";
  passed: number;
  tested: number;
  passed_unrepaired: number;
  repaired: number;
  minimum: number;
  note: RatingNoteLine[];
}

/** Win, loss and tie counts of a candidate against the default on the same strings. */
export interface PairedCell {
  paired: number;
  wins: number;
  losses: number;
  ties_pass: number;
  ties_fail: number;
  differ: number;
  unpaired_candidate: number;
  unpaired_default: number;
  verdict: "pass" | "fail" | "not_tested";
}

/** One model of `ratings` (docs/contracts/bench-rating.v1.md). */
export interface RatingModel {
  id: string;
  model_id: string;
  tag: string;
  name: string;
  mode: string;
  is_default: boolean;
  overall: RatingCell;
  languages: Record<string, RatingCell>;
  plural_rules?: Record<string, { categories: string[]; status: string; local_cldr: { cldr?: string } | null }>;
  paired: { overall: PairedCell; languages: Record<string, PairedCell> } | null;
  verdict: "default" | "pass" | "fail" | "not_tested";
  verdict_text: RatingNoteLine | null;
  next_action: RatingNoteLine | null;
  worse_in: RatingNoteLine | null;
}

/** The `ratings` field of bench-report.v1: ratings n/10 and the paired comparison with the default. */
export interface BenchRatings {
  schema: "bench-rating.v1";
  minimum: number;
  default: string;
  languages: string[];
  row_set?: { rows: number; per_language: Record<string, number>; same_rows_for_every_model: boolean };
  models: RatingModel[];
}

/** bench-report.v1. */
export interface BenchReport {
  schema: "bench-report.v1";
  report: string | null;
  quality: string | null;
  date: string | null;
  size: string | null;
  set: string | null;
  languages: string[];
  /** The window the run asked every model for; a model's own `num_ctx` can be larger. Absent from an older tool. */
  num_ctx?: number | null;
  models: BenchModel[];
  /** Ratings n/10 and the paired comparison with the default; null when the run has no full-set system; absent from an older tool. */
  ratings?: BenchRatings | null;
}

/** What a preview says: requests per contestant, their model tags and the languages it would use. */
export interface BenchPlan {
  counts: Record<string, number>;
  tags: Record<string, string>;
  languages: string[];
}

/** One results folder. */
export interface BenchRun {
  /** Absolute path; it stays on the extension side (the screen gets the name only). */
  folder: string;
  name: string;
  /** run_meta.json "started", or null. */
  started: string | null;
  size: string | null;
  /** True for a copy written by "Score Again". */
  rescored: boolean;
  /** The test set file the run used, when it is still there. */
  set: string | null;
  /** The judging sheet exists beside the run. */
  sheets: boolean;
  /** The written report, or null. */
  reportFile: string | null;
  report: BenchReport | null;
  /** One plain line when this folder's numbers could not be read; the other folders still show. */
  error: string | null;
  /** The command's error output behind `error`; for the log only, never sent to the screen. */
  errorDetail?: string;
  /** The failure log of that folder; absent when none was written. */
  errorLog?: string;
}

/** One setting of a speed test (bench-speed.v1, scripts/.shared/bench/speed.py summary). */
export interface SpeedRow {
  setting: string;
  slots: number;
  batch: number;
  strings: number;
  strings_per_min: number | null;
  speedup: number | null;
  parked: number;
  hard: number;
  changed: number;
  compared: number;
  transient: number;
  judged: number;
  wrong: number | null;
}

/** bench-speed.v1. */
export interface SpeedDoc {
  schema: "bench-speed.v1";
  locale: string | null;
  strings: number | null;
  started: string | null;
  complete: boolean;
  rows: SpeedRow[];
  best: string | null;
  report: string | null;
}

/** The newest speed test folder. */
export interface SpeedRun {
  folder: string;
  name: string;
  sheets: boolean;
  doc: SpeedDoc | null;
  /** One plain line when its numbers could not be read. */
  error: string | null;
  errorLog?: string;
}

/** The data of this check. */
export interface BenchData {
  /** Where new results go (the tool's data folder). */
  root: string;
  plans: Record<BenchSize, BenchPlan | null>;
  /** When the plans were read, in ms; with the tool folder they decide whether they are reused. */
  plansAt: number;
  plansFor: string;
  /** Test set files found in the tool (developer choice). */
  sets: string[];
  /** Newest first. */
  runs: BenchRun[];
  /** The newest speed settings test; absent or null when none was run. */
  speed?: SpeedRun | null;
}

/** The few file reads of this kind, replaceable in tests. */
export interface BenchFiles {
  /** Names of the folders directly inside dir; none when dir does not exist. */
  folders(dir: string): string[];
  /** Names of the files directly inside dir. */
  files(dir: string): string[];
  read(file: string): string | null;
  exists(file: string): boolean;
}

/** The real file reads. A missing or unreadable folder reads as empty, never as a failure. */
export const realFiles: BenchFiles = {
  folders: (dir) => list(dir, true),
  files: (dir) => list(dir, false),
  read: (file) => {
    try {
      return nodeFs.readFileSync(file, "utf8");
    } catch {
      return null;
    }
  },
  exists: (file) => nodeFs.existsSync(file),
};

/** Folder or file names inside dir. */
function list(dir: string, folders: boolean): string[] {
  try {
    return nodeFs.readdirSync(dir, { withFileTypes: true }).filter((e) => e.isDirectory() === folders).map((e) => e.name);
  } catch {
    return [];
  }
}

/** The judging sheet folder of a results folder ("Make Judging Sheets" writes here). */
export function sheetsFolder(run: string): string {
  return `${run}_blind`;
}

/**
 * The total request count a preview printed ("   total: 80 requests"), or null. The last one wins:
 * the preview prints the counts before and after its list.
 */
export function parseTotal(output: string): number | null {
  const found = [...output.matchAll(/^\s+total: (\d+) requests\b/gm)];
  return found.length ? Number(found[found.length - 1][1]) : null;
}

/** True when a speed test preview says the real run would refuse its requests-at-once counts. */
export function parseSpeedRefusal(output: string): boolean {
  return /^WARNING: a real run would refuse: /m.test(output);
}

/** Counts, tags and languages from a preview's text, or null when it holds no counts. */
export function parsePlan(output: string): BenchPlan | null {
  const counts: Record<string, number> = {};
  const tags: Record<string, string> = {};
  const languages = new Set<string>();
  for (const line of output.split(/\r?\n/)) {
    // "   A: 40 requests"; the total line has the same shape and is not a contestant.
    const count = /^\s+([A-Za-z0-9]+): (\d+) requests\b/.exec(line);
    if (count && count[1] !== "total") {
      counts[count[1]] = Number(count[2]);
      continue;
    }
    // "== candidate A: qwen3.5:9b (qwen_chat) -- note"
    const head = /^== candidate (\S+): (\S+) \(/.exec(line);
    if (head) {
      tags[head[1]] = head[2];
      continue;
    }
    // "   full   de  row_id ...": one line per request; the second word is the language.
    const request = /^\s+(?:matrix|full|timing)\s+([a-z]{2,3})\s/.exec(line);
    if (request) {
      languages.add(request[1]);
    }
  }
  return Object.keys(counts).length ? { counts, tags, languages: [...languages].sort() } : null;
}

/**
 * A model's plain name with its version, from its tag: "qwen3.5:9b" is "Qwen 3.5, 9B" (owner rule:
 * every model shown states its version plainly). An unknown shape is shown as the tag's own name.
 */
export function modelName(tag: string): string {
  // A download address keeps only its last part, without the file format suffix; a model the hub runs
  // through its own llama.cpp server ("qwen4-35b-a3b@llama.cpp") is named without that suffix.
  const [pathPart, variant = ""] = String(tag).replace(/@llama\.cpp$/i, "").split("/").pop()!.split(":");
  const base = pathPart.replace(/-GGUF$/i, "");
  // The size is either in the name ("Hy-MT2-7B", "qwen4-35b-a3b" with its active part) or after the colon ("qwen3.5:9b").
  const inName = /^(.*?)-(\d+(?:\.\d+)?[bB](?:-[aA]\d+(?:\.\d+)?[bB])?)$/.exec(base);
  const size = inName ? inName[2].toUpperCase().replace(/B$/, "") : (/^(\d+(?:\.\d+)?)b$/i.exec(variant) || [])[1];
  let name = inName ? inName[1] : base;
  name = name.replace(/^qwen(\d)/i, "Qwen $1").replace(/^translategemma$/i, "TranslateGemma");
  name = name.charAt(0).toUpperCase() + name.slice(1);
  return size ? `${name}, ${size}B` : name;
}

/** Parse a JSON object file; null when missing or damaged. */
function readObject(files: BenchFiles, file: string): Record<string, unknown> | null {
  try {
    const doc = JSON.parse(files.read(file) ?? "");
    return doc && typeof doc === "object" && !Array.isArray(doc) ? (doc as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** A string field, or null. */
const text = (value: unknown): string | null => (typeof value === "string" && value ? value : null);

/** Every results folder under the roots, newest first. A folder counts only with run_meta.json and results. */
export function findRuns(files: BenchFiles, roots: readonly string[]): BenchRun[] {
  const runs: BenchRun[] = [];
  for (const root of roots) {
    for (const name of files.folders(root)) {
      const folder = path.join(root, name);
      const meta = readObject(files, path.join(folder, "run_meta.json"));
      // A folder with no stored answers (stopped before the first one) has nothing to show.
      if (!meta || !files.exists(path.join(folder, "results.jsonl"))) {
        continue;
      }
      const set = text(meta.set);
      const report = path.join(folder, "report.md");
      runs.push({
        folder, name, started: text(meta.started), size: text(meta.size), rescored: !!meta.rescored,
        set: set && files.exists(set) ? set : null,
        sheets: files.exists(path.join(sheetsFolder(folder), "judgments.csv")),
        reportFile: files.exists(report) ? report : null,
        report: null, error: null,
      });
    }
  }
  // Newest first; a re-scored copy keeps the same start time, so the name (with its stamp) breaks the tie.
  return runs.sort((a, b) => (b.started || "").localeCompare(a.started || "") || b.name.localeCompare(a.name));
}

/** The preview of one size with every contestant, or null when it could not be read. */
async function readPlan(ctx: CheckContext, size: BenchSize): Promise<BenchPlan | null> {
  const result = await ctx.cli(["bench_run", "--dry-run", "--size", size, "--candidates", CANDIDATE_IDS.join(",")]);
  return result.reason === "exit" && result.code === 0 ? parsePlan(result.stdout) : null;
}

/** The numbers of one results folder; a failure stays with that folder. */
async function readReport(ctx: CheckContext, files: BenchFiles, run: BenchRun): Promise<BenchRun> {
  const judgments = path.join(sheetsFolder(run.folder), "judgments.csv");
  const result = await ctx.cli(["bench_report", "--in", run.folder, ...(files.exists(judgments) ? ["--judgments", judgments] : []), "--json"]);
  const doc = result.json as BenchReport | null;
  if (result.reason === "exit" && result.code === 0 && doc?.schema === "bench-report.v1" && Array.isArray(doc.models)) {
    return { ...run, report: doc };
  }
  // The screen gets a fixed line; the command's error output goes to the log.
  const line = "The numbers of this comparison could not be read.";
  const detail = result.stderr;
  // One log per unreadable folder: a recheck with the same answer keeps the log already written.
  const before = ctx.previous?.ok ? (ctx.previous.data as BenchData | null)?.runs.find((r) => r.name === run.name) : undefined;
  const errorLog = before?.errorDetail === detail && before.errorLog ? before.errorLog
    : ctx.failureLog?.(`comparison results ${run.name}: ${line}\n--- stderr ---\n${detail}`);
  return { ...run, error: line, errorDetail: detail, errorLog };
}

/** The newest speed test under the roots (folder names carry the time stamp), or null. */
export function findSpeed(files: BenchFiles, roots: readonly string[]): SpeedRun | null {
  const found = roots.flatMap((root) => files.folders(root).map((name) => ({ folder: path.join(root, name), name })))
    .filter((r) => files.exists(path.join(r.folder, "speed_meta.json")))
    .sort((a, b) => b.name.localeCompare(a.name))[0];
  return found ? { ...found, sheets: files.exists(path.join(sheetsFolder(found.folder), "judgments.csv")), doc: null, error: null } : null;
}

/** The numbers of a speed test; a failure stays with it. */
async function readSpeed(ctx: CheckContext, files: BenchFiles, run: SpeedRun): Promise<SpeedRun> {
  const judgments = path.join(sheetsFolder(run.folder), "judgments.csv");
  const result = await ctx.cli(["bench_speed", "--report", run.folder, ...(files.exists(judgments) ? ["--judgments", judgments] : []), "--json"]);
  const doc = result.json as SpeedDoc | null;
  if (result.reason === "exit" && result.code === 0 && doc?.schema === "bench-speed.v1" && Array.isArray(doc.rows)) {
    return { ...run, doc };
  }
  const line = "The numbers of this speed test could not be read.";
  return { ...run, error: line, errorLog: ctx.failureLog?.(`speed test ${run.name}: ${line}\n--- stderr ---\n${result.stderr}`) };
}

/** Build the kind over a set of file reads and a clock (the real ones in the extension). */
export function benchKind(files: BenchFiles, now: () => number): CheckDefinition<BenchData> {
  return {
    kind: "bench",
    // Read when Benchmark opens. New results only appear after a run, so a minute-old answer is fine.
    triggers: { maxAgeMs: 60_000 },
    // A comparison measures models, not the open project.
    needsFolder: false,
    async run(ctx) {
      const repo = ctx.repo || "";
      const root = path.join(ctx.data, "benchmarks");
      const before = ctx.previous?.ok ? (ctx.previous.data as BenchData | null) : null;
      // The full preview lists tens of thousands of requests, so a recent one of the same tool is reused.
      const reuse = !!before && before.plansFor === repo && now() - before.plansAt < PLAN_MAX_AGE_MS
        && !!before.plans?.small && !!before.plans.full;
      const plans: BenchData["plans"] = reuse ? before!.plans : { small: null, full: null };
      if (!reuse) {
        // No progress labels here: a kind has no translator, so the header says its own "Checking".
        for (const size of SIZES) {
          plans[size] = await readPlan(ctx, size);
        }
      }
      const found = findRuns(files, [root, ...(repo ? [path.join(repo, "reports")] : [])]).slice(0, MAX_RUNS);
      const runs: BenchRun[] = [];
      for (const run of found) {
        runs.push(await readReport(ctx, files, run));
      }
      const latest = findSpeed(files, [path.join(ctx.data, "speed_tests"), ...(repo ? [path.join(repo, "reports")] : [])]);
      const speed = latest ? await readSpeed(ctx, files, latest) : null;
      // Nothing readable at all means the tool did not answer; one bad folder among others does not.
      if (!plans.small && !plans.full && !runs.some((r) => r.report)) {
        throw new CheckFailed("The comparison details could not be read.", runs.map((r) => r.errorDetail || "").join("\n"));
      }
      const setDir = repo ? path.join(repo, "bench", "sets") : "";
      const sets = setDir ? files.files(setDir).filter((f) => f.endsWith(".jsonl")).sort().map((f) => path.join(setDir, f)) : [];
      return { root, plans, plansAt: reuse ? before!.plansAt : now(), plansFor: repo, sets, runs, speed };
    },
  };
}

export const kind: CheckDefinition<BenchData> = benchKind(realFiles, () => Date.now());
