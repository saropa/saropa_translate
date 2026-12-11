/*
 * Contract C-A: the progress line a Python child writes to stderr when SAROPA_PROGRESS=json.
 *
 *     saropa-progress: {"v":1,"step":"read_locale","label":"Reading German","done":3,"total":8,"item":"de"}
 *
 * Why a line protocol on stderr: stdout stays free for the one JSON result document (--json), and a
 * child that predates the protocol simply prints nothing the reader recognizes. A missing total means
 * the bar is indeterminate; the reader never invents a percent (style guide 6.2).
 *
 * No vscode import, so the scheduler, the run service and their tests share one parser.
 */

/** The variable that turns progress lines on in a child, and its value. */
export const PROGRESS_ENV = "SAROPA_PROGRESS";
export const PROGRESS_VALUE = "json";
/** The marker every progress line starts with. */
export const PROGRESS_PREFIX = "saropa-progress:";
/** The only protocol version this reader understands. */
export const PROGRESS_VERSION = 1;
/** Longest label or item kept; a runaway line must not flood the screen. */
const MAX_TEXT = 200;

/** One parsed progress line. */
export interface ProgressEvent {
  step: string;
  label: string;
  /** Items done so far; absent for a step with no count. */
  done?: number;
  /** Items in all; absent means indeterminate. */
  total?: number;
  /** The step counted its items and found none (a total of zero, which total itself leaves out). */
  none?: true;
  /** The item being worked on (for example a language code), so the user sees it is alive. */
  item?: string;
  /** English words of the finished units (translation runs only), for the words-per-minute figure. */
  words?: number;
  /** Languages a translation run has not finished yet, the one under way included; absent from other commands. */
  languages?: number;
  /** The ID of the text a translation run just finished (UX redesign W7: the run panel's "Now:" line). */
  key?: string;
  /** The backup run id of this translation run or resumed part (W7: Undo This Run restores every part). */
  run?: string;
  /**
   * What became of the text a translation run just finished: written, held (back by a check) or failed (refused at the
   * write); absent for an unchanged or unsent text. The run service counts them as they come (RunState.tally), so a
   * part the editor cut off still counts what it wrote.
   */
  outcome?: TallyOutcome;
}

/** The outcomes a progress line may name, as RunState.tally counts them. */
export type TallyOutcome = "written" | "held" | "failed";
const TALLY_OUTCOMES: readonly string[] = ["written", "held", "failed"];

/** A finite count of zero or more, else undefined (a bad number must not reach a bar). */
function count(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? Math.floor(value) : undefined;
}

/** A trimmed, bounded text, else undefined. */
function text(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value.trim().slice(0, MAX_TEXT) : undefined;
}

/**
 * Parse one line; null when it is not a progress line of version 1. Leading spaces and a trailing
 * carriage return are tolerated because Windows children end lines with CRLF.
 */
export function parseProgressLine(line: string): ProgressEvent | null {
  const trimmed = line.replace(/\r$/, "").trimStart();
  // Ordinary output (warnings, tracebacks) is not progress and is left for the log.
  if (!trimmed.startsWith(PROGRESS_PREFIX)) {
    return null;
  }
  let doc: unknown;
  try {
    doc = JSON.parse(trimmed.slice(PROGRESS_PREFIX.length));
  } catch {
    // A damaged line is dropped rather than shown half-parsed.
    return null;
  }
  if (!doc || typeof doc !== "object" || Array.isArray(doc)) {
    return null;
  }
  const d = doc as Record<string, unknown>;
  // A newer protocol may mean something else by the same fields, so it is not guessed at.
  if (d.v !== PROGRESS_VERSION) {
    return null;
  }
  const label = text(d.label);
  // A bar with no words would tell the user nothing.
  if (!label) {
    return null;
  }
  const event: ProgressEvent = { step: text(d.step) || "", label };
  const done = count(d.done);
  const total = count(d.total);
  const item = text(d.item);
  if (done !== undefined) {
    event.done = done;
  }
  // A total of zero cannot give a percent; it is treated as unknown.
  if (total !== undefined && total > 0) {
    event.total = total;
  } else if (total === 0) {
    // Kept apart from "unknown": a translation run with nothing to send wrote nothing (wroteNothing.ts).
    event.none = true;
  }
  if (item !== undefined) {
    event.item = item;
  }
  // Additive field: only a command that counts words sends it; a bad value is dropped like a bad count.
  const words = count(d.words);
  if (words !== undefined) {
    event.words = words;
  }
  // Additive field: languages a translation run has not finished (Pause After This Language needs two).
  const languages = count(d.languages);
  if (languages !== undefined && languages > 0) {
    event.languages = languages;
  }
  // Additive fields (W7): the finished text's ID and the run's backup id; a missing or bad value is left out.
  const key = text(d.key);
  if (key !== undefined) {
    event.key = key;
  }
  const run = text(d.run);
  if (run !== undefined) {
    event.run = run;
  }
  // Additive field: only the three known outcomes are kept; anything else is no count.
  if (typeof d.outcome === "string" && TALLY_OUTCOMES.includes(d.outcome)) {
    event.outcome = d.outcome as TallyOutcome;
  }
  return event;
}

/** Whole percent of done over total, capped at 100; undefined when the total is unknown. */
export function percentOf(event: { done?: number; total?: number }): number | undefined {
  if (event.total === undefined || event.done === undefined) {
    return undefined;
  }
  return Math.min(100, Math.floor((event.done / event.total) * 100));
}

/** The marker of a refused model load (contract C-A, "Refused model load"). */
export const REFUSAL_PREFIX = "saropa-refusal:";
/** The refusal codes a screen has words for. */
const REFUSAL_CODES = ["vram", "vram_unknown", "not_pulled", "not_resident", "load_failed"] as const;

/** An app the person can close, and the graphics memory it holds. */
export interface HeldApp {
  name: string;
  bytes: number;
}

/**
 * The apps part of a "vram" refusal or memory row: nothing when the tool could not read them (the screen
 * then keeps its general sentence), else the apps to close and whether closing apps is enough.
 */
export function appsPart(d: { apps?: unknown; apps_enough?: unknown }): { apps?: HeldApp[]; appsEnough?: boolean } {
  if (!Array.isArray(d.apps) || typeof d.apps_enough !== "boolean") {
    return {};
  }
  const apps = d.apps.map((a) => ({ name: text((a as { name?: unknown } | null)?.name),
    bytes: count((a as { bytes?: unknown } | null)?.bytes) }))
    .filter((a): a is HeldApp => !!a.name && a.bytes !== undefined);
  return { apps, appsEnough: d.apps_enough };
}

/** Why one model was not loaded, as the tool reported it. */
export interface Refusal {
  code: (typeof REFUSAL_CODES)[number];
  model: string;
  /** Model plus spare, and what the card had free; only for "vram". */
  needBytes?: number;
  freeBytes?: number;
  apps?: HeldApp[];
  appsEnough?: boolean;
  /** A measured size had admitted the load and is no longer used. */
  measuredDropped?: boolean;
}

/** Parse one line; null when it is not a refusal line this reader has words for. */
export function parseRefusalLine(line: string): Refusal | null {
  const trimmed = line.replace(/\r$/, "").trimStart();
  if (!trimmed.startsWith(REFUSAL_PREFIX)) {
    return null;
  }
  let doc: unknown;
  try {
    doc = JSON.parse(trimmed.slice(REFUSAL_PREFIX.length));
  } catch {
    // A damaged line is dropped; the plain error line and the log still say it.
    return null;
  }
  const d = (doc && typeof doc === "object" ? doc : {}) as Record<string, unknown>;
  const code = REFUSAL_CODES.find((c) => c === d.code);
  const model = text(d.model);
  // A newer protocol or an unknown code is not guessed at, and a cause with no model says nothing.
  if (d.v !== PROGRESS_VERSION || !code || !model) {
    return null;
  }
  const refusal: Refusal = { code, model };
  if (d.measured_dropped === true) {
    refusal.measuredDropped = true;
  }
  const needBytes = count(d.need_bytes);
  const freeBytes = count(d.free_bytes);
  if (needBytes !== undefined && freeBytes !== undefined) {
    refusal.needBytes = needBytes;
    refusal.freeBytes = freeBytes;
    Object.assign(refusal, appsPart(d));
  }
  return refusal;
}

/** The marker of a failure cause (contract C-A, "Failure cause"). */
export const CAUSE_PREFIX = "saropa-cause:";

/** Why a command failed or stopped, as the tool named it; extension/src/causes.ts words it. */
export interface Cause {
  code: string;
  /** Plain texts and counts only (file, line, model, detail, written, left, need_bytes, free_bytes). */
  facts: Record<string, string | number>;
}

/** Longest fact kept: an error line is bounded by the tool already. */
const MAX_FACT = 400;

/** Parse one line; null when it is not a cause line of version 1. */
export function parseCauseLine(line: string): Cause | null {
  const trimmed = line.replace(/\r$/, "").trimStart();
  if (!trimmed.startsWith(CAUSE_PREFIX)) {
    return null;
  }
  let doc: unknown;
  try {
    doc = JSON.parse(trimmed.slice(CAUSE_PREFIX.length));
  } catch {
    // A damaged line is dropped; the plain error line and the log still say it.
    return null;
  }
  const d = (doc && typeof doc === "object" ? doc : {}) as Record<string, unknown>;
  if (d.v !== PROGRESS_VERSION || typeof d.code !== "string" || !/^[a-z_]{1,40}$/.test(d.code)) {
    return null;
  }
  const facts: Cause["facts"] = {};
  for (const [name, value] of Object.entries(d)) {
    if (name === "v" || name === "code") {
      continue;
    }
    if (typeof value === "string" && value) {
      facts[name] = value.slice(0, MAX_FACT);
    } else if (typeof value === "number" && Number.isFinite(value)) {
      facts[name] = value;
    }
  }
  return { code: d.code, facts };
}

/**
 * Splits a stream of chunks into whole lines. Chunks from a pipe end anywhere, so a progress line can
 * arrive in two pieces; only complete lines are handed on, and the rest waits for the next chunk.
 */
export class LineSplitter {
  private rest = "";

  constructor(private readonly onLine: (line: string) => void) {}

  /** Take one chunk and hand on every line it completes. */
  push(chunk: string): void {
    this.rest += chunk;
    const parts = this.rest.split("\n");
    this.rest = parts.pop() ?? "";
    for (const part of parts) {
      this.onLine(part);
    }
    // A child that never ends a line must not grow this buffer without bound.
    if (this.rest.length > 1_000_000) {
      this.onLine(this.rest);
      this.rest = "";
    }
  }

  /** Hand on the last line when the stream ends without a newline. */
  end(): void {
    if (this.rest) {
      this.onLine(this.rest);
      this.rest = "";
    }
  }
}

/**
 * Reads a child's stderr: progress lines go to onProgress, every other line is kept (it belongs in
 * the log and gives the one-line failure reason).
 */
export class ProgressStream {
  private readonly splitter: LineSplitter;
  private readonly other: string[] = [];
  private readonly refused: Refusal[] = [];
  private readonly caused: Cause[] = [];
  /** The newest progress event, for a screen that opens while the run is under way. */
  latest: ProgressEvent | null = null;

  /**
   * onOther (optional): called with each plain line as it arrives, so a run that shows its output live (an
   * after-translation step's own output) can draw it while the run goes; without it the lines are only kept.
   */
  constructor(private readonly onProgress: (event: ProgressEvent) => void,
              private readonly onOther?: (line: string) => void) {
    this.splitter = new LineSplitter((line) => this.line(line));
  }

  /** One chunk of stderr. */
  push(chunk: string): void {
    this.splitter.push(chunk);
  }

  /** The stream ended. */
  end(): void {
    this.splitter.end();
  }

  /** Lines that were not progress, in order. */
  otherLines(): string[] {
    return this.other.slice();
  }

  /** The refused model loads the child reported, in order. */
  refusals(): Refusal[] {
    return this.refused.slice();
  }

  /** The failure causes the child reported, in order. */
  causes(): Cause[] {
    return this.caused.slice();
  }

  private line(line: string): void {
    const cause = parseCauseLine(line);
    // Data for the screen, like a refusal.
    if (cause) {
      this.caused.push(cause);
      return;
    }
    const refusal = parseRefusalLine(line);
    // Data for the screen, so it never becomes the one-line failure reason.
    if (refusal) {
      this.refused.push(refusal);
      return;
    }
    const event = parseProgressLine(line);
    if (event) {
      this.latest = event;
      try {
        this.onProgress(event);
      } catch {
        // A display problem must not stop the stream being read.
      }
      return;
    }
    // Blank lines carry nothing worth keeping.
    if (line.trim()) {
      const plain = line.replace(/\r$/, "");
      this.other.push(plain);
      try {
        this.onOther?.(plain);
      } catch {
        // Like a progress line: a display problem must not stop the stream being read.
      }
    }
  }
}

/** The first plain line worth showing as a failure reason: the last non-blank line of a traceback. */
export function reasonLine(lines: readonly string[]): string {
  for (let i = lines.length - 1; i >= 0; i -= 1) {
    const line = lines[i].trim();
    // Traceback frames ("File ...", "  ^^^") say where, not what; the error line itself says what.
    if (line && !/^(File "|Traceback|\^+$)/.test(line)) {
      return line.slice(0, MAX_TEXT);
    }
  }
  return "";
}
