/*
 * Setup > Languages > Translation files > Format Files: the check and format pass of the project's JSON language
 * files, run by hand (`translate.py format_json <project> --json`, format-json.v1; the same pass a run's clean-up and
 * Repair make, hub.write.json_format).
 *
 * An explicit click is an explicit intent, so it formats even when the project's "Format translation files after a
 * run" switch is off; the check always runs. The same gates hold as for the automatic pass: never the English file,
 * never a read-only project, and only a project whose changes are allowed. A project whose changes are not allowed is
 * only checked (`--check-only`) and the result says so with the Allow Changes button in the same part.
 *
 * The result stays in the same card as the button: what was checked, how many files were formatted, each file that
 * fails the check with its line and reason and Open File, and the Undo line of the one backup the pass kept
 * (screens/undo.ts, card FORMAT_CARD). Progress is the run bar's; the verdict and the next action are the result's.
 *
 * Memory: ctx.memory.formatFiles (the last result and whether a pass is running). Cleared with the project.
 *
 * No vscode import: tested without VS Code.
 */
import { thrownReason } from "../../causes";
import { approvalRefusal, approvalState } from "../approval";
import { TabContext } from "../tab";
import { UndoLine, clearUndo, offerUndo, undoLine } from "../undo";

/** The card name of the pass's Undo (the languages tab routes its one-click key to this part). */
export const FORMAT_CARD = "format";

/** The memory key of this part. */
const MEMORY = "formatFiles";

/** The most failing files the result lists by name; the rest are counted. */
const LISTED_MAX = 20;

/** format-json.v1 as read here. */
interface FormatDoc {
  schema?: string;
  checked?: number;
  invalid?: { file?: string; locale?: string; why?: string; line?: number }[];
  formatted?: { file?: string; locale?: string }[];
  backup_run?: string | null;
  error?: string;
  notes?: string[];
  refused?: string | null;
}

/** One failing file as the screen draws it. */
export interface FormatInvalidView {
  file: string;
  /** The reason, with the line when the tool knows it. */
  why: string;
  /** A token the screen opens at the line (Open File); the screen never sees the path. */
  ref: string;
}

/** What the last click left, as the screen draws it. */
interface Held {
  phase: "running" | "done";
  level: "ok" | "attention" | "problem" | "neutral";
  /** The verdict: what was checked and how many files were formatted. */
  line: string;
  /** The next action in words (what to do about failures); empty when nothing is left to do. */
  next: string;
  invalid: FormatInvalidView[];
  /** Failing files beyond the listed ones, counted. */
  more: number;
  /** Notes about files left alone (held, changed meanwhile) and the log of a failed run. */
  notes: string[];
  logRef: string | null;
  /** True when the pass was only a check because changes are not allowed: the result carries Allow Changes. */
  needsAllow: boolean;
}

/** The part as the page draws it. */
export interface FormatFilesView {
  button: string;
  running: boolean;
  result: (Omit<Held, "phase">) | null;
  undo: UndoLine | null;
}

/** The last result of this tab, or null before the first click. */
function held(ctx: TabContext): Held | null {
  return (ctx.memory[MEMORY] as Held | undefined) ?? null;
}

/** The view of the part for the page; null with no open project (nothing to format). */
export function formatFilesView(ctx: TabContext): FormatFilesView | null {
  if (!ctx.project) {
    return null;
  }
  const last = held(ctx);
  const { phase: _phase, ...result } = last ?? ({} as Held);
  return { button: ctx.t("Format Files"), running: last?.phase === "running", result: last ? result : null,
    undo: undoLine(ctx, FORMAT_CARD) };
}

/** The sentence of a finished pass: what was checked and what was formatted. Exported for the tests. */
export function verdictLine(t: TabContext["t"], checked: number, formatted: number, failing: number): string {
  const checkedWords = t("Checked {checked} translation files.", { checked });
  const done = formatted === 0 ? t("None needed formatting.")
    : formatted === 1 ? t("1 file was formatted.") : t("{count} files were formatted.", { count: formatted });
  const bad = failing === 0 ? "" : failing === 1 ? ` ${t("1 file fails the check and was left as it is.")}`
    : ` ${t("{count} files fail the check and were left as they are.", { count: failing })}`;
  return `${checkedWords} ${done}${bad}`;
}

/**
 * Format Files: run the pass now and put its result in the part. A second click while one runs is ignored (one pass
 * at a time); every outcome, a failure included, is said in the part.
 */
export async function formatFiles(ctx: TabContext): Promise<void> {
  if (!ctx.project || held(ctx)?.phase === "running") {
    ctx.refresh();
    return;
  }
  const state = approvalState(ctx);
  // The pass writes, so the approval is read at the click; a project that may not be written is only checked.
  const checkOnly = state !== "ok_or_unknown";
  // A newer pass: the older Undo no longer speaks of the files.
  clearUndo(ctx, FORMAT_CARD);
  ctx.memory[MEMORY] = { phase: "running", level: "neutral", line: "", next: "", invalid: [], more: 0, notes: [], logRef: null,
    needsAllow: false } satisfies Held;
  // The part shows the work at once; the redraw must not wait for the child.
  ctx.refresh();
  try {
    const label = ctx.t("Checking and formatting the translation files");
    // A write declares its languages ("all": the pass may rewrite any language file); a check declares nothing.
    const out = checkOnly
      ? await ctx.run({ label, script: "translate", log: "onFailure", resultInTab: true, args: ["format_json", ctx.project.folder, "--json", "--check-only"] })
      : await ctx.run({ label, script: "translate", log: "onFailure", resultInTab: true, writesProject: true, writesLocales: "all",
        args: ["format_json", ctx.project.folder, "--json"] });
    const doc = out.json as FormatDoc | null;
    if (!doc || doc.schema !== "format-json.v1") {
      // No answer: a stop by the person is a plain fact, anything else carries the tool's own words and the log.
      const stopped = out.reason === "cancel";
      ctx.memory[MEMORY] = { phase: "done", level: stopped ? "neutral" : "problem", invalid: [], more: 0, notes: [], needsAllow: false,
        line: stopped ? ctx.t("Stopped. Nothing was formatted after that.")
          : ctx.t("The translation files were not checked. {reason}", { reason: out.message || out.summary }),
        next: ctx.t("Press Format Files to try again."), logRef: out.log ? ctx.ref(out.log) : null } satisfies Held;
      ctx.log?.(`format files failed (${out.reason} ${out.code ?? ""}): ${out.message || out.summary}; log: ${out.log || "none"}`);
      ctx.refresh();
      return;
    }
    const invalid = (doc.invalid ?? []).map((r) => ({ file: r.file ?? "", line: r.line || 0, why: r.why ?? "" }));
    const listed: FormatInvalidView[] = invalid.slice(0, LISTED_MAX).map((r) => ({ file: r.file,
      // The reason with its place; the file's name is the Open File button's target, drawn beside it.
      why: r.line ? ctx.t("{file} (line {line}): {why}", { file: r.file, line: r.line, why: r.why }) : ctx.t("{file}: {why}", { file: r.file, why: r.why }),
      ref: ctx.ref(r.file, r.line || undefined) }));
    const formatted = doc.formatted?.length ?? 0;
    const refused = checkOnly || !!doc.refused;
    // Write refused or failed: the check still ran, so its counts stand; the reason and the fix are in the result.
    const writeProblem = doc.error ? doc.error : "";
    const readOnly = state === "read_only";
    ctx.memory[MEMORY] = { phase: "done", more: Math.max(0, invalid.length - LISTED_MAX), invalid: listed,
      notes: [...(doc.notes ?? []), ...(writeProblem ? [ctx.t("Nothing was formatted: {reason}", { reason: writeProblem })] : [])],
      logRef: null, needsAllow: refused && !readOnly,
      level: readOnly ? "neutral" : refused || writeProblem || invalid.length ? "problem" : "ok",
      line: verdictLine(ctx.t, doc.checked ?? 0, formatted, invalid.length),
      next: readOnly ? ctx.t("Saropa Translate never changes this project, so its files were only checked.")
        // The tool refused though the screen thought it allowed (state unknown): the same sentence, its button is in this part.
        : refused ? approvalRefusal(ctx, state === "ok_or_unknown" ? "needed" : state, "here")
        : invalid.length ? ctx.t("Correct each [file listed below](here:next) by hand, then press Format Files again.")
          : writeProblem ? ctx.t("Make sure the project's backup folder can be written to, then press Format Files again.") : "" } satisfies Held;
    // Only a pass that wrote and kept its backup record can be undone.
    if (formatted > 0 && doc.backup_run) {
      offerUndo(ctx, FORMAT_CARD, { run: doc.backup_run, project: ctx.project.folder, recheck: ["project"], locales: "all",
        text: ctx.t("The files before the change are kept as one backup."),
        done: ctx.t("Undone: the files are back as they were before formatting.") });
    }
  } catch (err) {
    // A run that throws still ends in the part, with the error's first line; the rest is logged.
    ctx.log?.(`format files threw: ${String((err as Error)?.message || err)}`);
    ctx.memory[MEMORY] = { phase: "done", level: "problem", invalid: [], more: 0, notes: [], needsAllow: false, logRef: null,
      line: ctx.t("The translation files were not checked. {reason}", { reason: thrownReason(ctx.t, err) }),
      next: ctx.t("Press Format Files to try again.") } satisfies Held;
  }
  // The files changed on disk: the counts and the other readers check again.
  ctx.requestCheck("project", "files formatted");
  ctx.refresh();
}
