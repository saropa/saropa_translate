/*
 * Resolve Conflict (owner bug report, contacts): the in-place fix of a language file left with git merge-conflict
 * markers. Such a file is not JSON, so the check left it out of every count and listed it in `broken_files`; this runs
 * `translate.py resolve_conflict <project> --file F --apply --json` (resolve-conflict.v1). One side of each conflict is
 * kept by rule; every text the rule could not settle is listed beside the button with both versions (the card draws
 * `resolve.needs_person` before the click, so nothing is hidden). A whole-file backup is kept, so the result offers
 * Undo (restore --run). The git merge itself stays the person's: the sentence after the fix says to finish or abort it
 * and stage the file.
 *
 * Any other invalid JSON has no automatic fix; its card says so and offers Open File at the line.
 *
 * No vscode import: used by the Problems controller and its tests.
 */
import { BrokenFile } from "../checks/types";
import { approvalRefusal, approvalState } from "./approval";
import { RunOutcome } from "./runService";
import { TabContext } from "./tab";

/** The one-click key prefix of a Resolve Conflict button: one per file, so the token names the file it fixes. */
export const RESOLVE_CONFLICT_KEY_PREFIX = "resolveConflict:";

/** What a Resolve Conflict token carries back to the controller's confirm(). */
export interface ResolveConflictData {
  kind: "resolveConflict";
  file: string;
  locale: string | null;
}

/** True for the data of a Resolve Conflict token. */
export function isResolveConflict(data: unknown): data is ResolveConflictData {
  return !!data && typeof data === "object" && (data as { kind?: unknown }).kind === "resolveConflict"
    && typeof (data as { file?: unknown }).file === "string";
}

/** The one-click key of one file's button. */
export function resolveConflictKey(file: string): string {
  return `${RESOLVE_CONFLICT_KEY_PREFIX}${file}`;
}

/** The Undo card name of one file ("broken:<file>"), shared by the offer, the screen and the Undo click. */
export function brokenCard(file: string): string {
  return `broken:${file}`;
}

/** The command line of the fix. The project is the name or folder the tab passes every command. */
export function resolveConflictArgs(project: string, file: string): string[] {
  return ["resolve_conflict", project, "--file", file, "--apply", "--json"];
}

/** resolve-conflict.v1 as the screen reads it. */
export interface ResolveConflictDoc {
  schema: "resolve-conflict.v1";
  file: string;
  locale: string | null;
  applied: boolean;
  written: boolean;
  blocks: number;
  decided: unknown[];
  needs_person: unknown[];
  refused: string | null;
  backup_run: string | null;
}

/** The resolve-conflict.v1 document of a run, or null for anything else. */
export function resolveConflictDoc(json: unknown): ResolveConflictDoc | null {
  const doc = json as Partial<ResolveConflictDoc> | null;
  // Only the right schema with list fields is read: a damaged document must not word a wrong count.
  if (!doc || typeof doc !== "object" || doc.schema !== "resolve-conflict.v1" || !Array.isArray(doc.decided) || !Array.isArray(doc.needs_person)) {
    return null;
  }
  return doc as ResolveConflictDoc;
}

/** What a click did, for the card to place. */
export interface ResolveResult {
  level: "ok" | "attention" | "problem" | "neutral";
  line: string;
  /** The backup run of a written change; null when nothing was written (no Undo then). */
  run: string | null;
  /** The log of a run that did not answer, for Open Log beside the line. */
  log: string | null;
  /** True when the line is the approval refusal: the card then draws Allow Changes beside it (no warning without its fix). */
  approve?: boolean;
}

/** The sentence of a finished fix: what was resolved, who still has to decide, and the git step that follows. */
export function resolvedLine(t: TabContext["t"], doc: ResolveConflictDoc): string {
  const head = t("Resolved {blocks} conflicts in {file}. {person} texts need a person to choose between the two versions.",
    { blocks: doc.blocks, file: doc.file, person: doc.needs_person.length });
  // The git merge is not touched: said every time, since the file alone does not finish it.
  return `${head} ${t("Next: finish or abort the git merge, then stage the file.")}`;
}

/**
 * Run the fix for one click (a redeemed token, so ctx.clicked is true). Refused without a run when the project's
 * changes are not allowed: the tool would refuse too, and the line says what to press instead.
 */
export async function resolveConflict(ctx: TabContext, data: ResolveConflictData, project: string): Promise<ResolveResult> {
  const state = approvalState(ctx);
  // A write like any other: the approval is checked again at the click, since it may have changed since the draw.
  if (state !== "ok_or_unknown") {
    return { level: state === "read_only" ? "neutral" : "attention", line: approvalRefusal(ctx, state, "here"), run: null, log: null,
      approve: state === "needed" };
  }
  const outcome: RunOutcome = await ctx.run({ label: ctx.t("Resolving the conflict"), script: "translate",
    args: resolveConflictArgs(project, data.file), log: "onFailure",
    // The card says the result once (style guide 7.14); the run bar shows only progress.
    resultInTab: true,
    writesProject: true, writesLocales: data.locale ? [data.locale] : "all" });
  const doc = resolveConflictDoc(outcome.json);
  // The file and the counts change with it: every reader of it checks again.
  ctx.requestCheck("flutter", "conflict resolved");
  ctx.requestCheck("project", "conflict resolved");
  ctx.requestCheck("repairs", "conflict resolved");
  // Stopped by the person: a plain fact, and the same button starts it again.
  if (outcome.reason === "cancel") {
    return { level: "neutral", line: ctx.t("Stopped. Press Resolve Conflict to start again."), run: null, log: null };
  }
  // No document: the tool's own line (the summary) says why, with the log.
  if (!doc) {
    return { level: "problem", line: `${outcome.summary || ctx.t("The conflict was not resolved.")} ${ctx.t("Press Resolve Conflict to try again.")}`,
      run: null, log: outcome.log };
  }
  // Refused (the result would still be invalid, a file that changed meanwhile, no backup): the tool's reason, nothing written.
  if (doc.refused) {
    return { level: "problem", line: `${doc.refused} ${ctx.t("Resolve the conflict by hand, then check again.")}`, run: null, log: outcome.log };
  }
  return { level: doc.written ? (doc.needs_person.length ? "attention" : "ok") : "neutral",
    line: doc.written ? resolvedLine(ctx.t, doc) : ctx.t("{file} holds no conflict markers. Nothing was changed.", { file: doc.file }),
    run: doc.written ? doc.backup_run : null, log: null };
}

/** The Undo sentences of a written fix. */
export function resolveUndoText(t: TabContext["t"]): { text: string; done: string } {
  return { text: t("The file before the change is kept as a backup."),
    done: t("Undone: the file is back as it was, with its conflict markers.") };
}

/** One broken file as the card draws it (see BrokenFile). */
export interface BrokenFileView {
  file: string;
  locale: string;
  /** The language's name ("Bengali"), else its tag. */
  language: string;
  kind: "conflict" | "invalid_json";
  line: number | null;
  column: number | null;
  /** The card's token to open the file at its line. */
  ref: string | null;
  blocks: number;
  decided: number;
  needsPersonCount: number;
  needsPerson: { key: string; reason: string; ours: string; theirs: string; english: string; line: number }[];
  truncated: boolean;
  /** Why Resolve Conflict cannot run (plain words); null when it can. */
  refused: string | null;
  /** The one-click token of the Resolve Conflict button; null when no button is offered. */
  token: string | null;
}

/**
 * The cards of `broken_files`. The token is issued only for a conflict whose fix can run (a refused preview has no
 * button, its sentence says why); a host without one-click tokens (tests, older hosts) gets none and the card then
 * falls back to the sentence alone.
 */
export function brokenFilesView(files: readonly BrokenFile[] | undefined, names: ReadonlyMap<string, string>,
  refFor: (file: string, line?: number) => string,
  oneClick: ((key: string, data: unknown) => string) | undefined): BrokenFileView[] {
  return (files || []).map((f) => {
    const conflict = f.kind === "conflict";
    const resolve = conflict ? f.resolve : null;
    const refused = resolve?.refused ?? null;
    const data: ResolveConflictData = { kind: "resolveConflict", file: f.path, locale: f.locale || null };
    return {
      file: f.path, locale: f.locale, language: f.name || names.get(f.locale) || f.locale, kind: conflict ? "conflict" : "invalid_json",
      line: f.line ?? null, column: f.column ?? null, ref: refFor(f.path, f.line ?? undefined),
      blocks: resolve?.blocks ?? f.blocks ?? 0, decided: resolve?.decided ?? 0, needsPersonCount: resolve?.needs_person_count ?? 0,
      needsPerson: (resolve?.needs_person || []).map((p) => ({ key: p.key, reason: p.reason, ours: p.ours, theirs: p.theirs,
        english: p.english, line: p.line })),
      truncated: !!resolve?.truncated, refused,
      token: conflict && resolve && !refused && oneClick ? oneClick(resolveConflictKey(f.path), data) : null,
    };
  });
}
