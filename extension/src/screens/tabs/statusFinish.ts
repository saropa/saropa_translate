/*
 * Translate > Status, the Finish button (plans/overview_status_and_finish.md section 2). One click works through the
 * open project in nine steps: check, regional English by rules, fix by rule, translate the missing texts, redo the
 * broken ones once, fix by rule again and check, commit the translation files Finish wrote (never a push), write the
 * file for an AI, write the report for a person.
 *
 * It is Fix All's chain, not a second one: the rule fixes are Problems' own (fixAllDeps), the model steps are
 * problemsFixAll's redoStep and translateStep. The step reached is saved in the tool's data folder, so a reload or
 * restart continues at the first unfinished step. The click is the owner's go-ahead for that run's model steps only.
 * Review is never a gate.
 *
 * No vscode import: tested without VS Code.
 */
import * as crypto from "crypto";
import * as fs from "fs";
import * as path from "path";

import { parseConfig } from "../../checks/kinds/projconf";
import { healthArgs } from "../../checks/kinds/project";
import { CheckKind, CheckResult, ProjectCheck, ProjectConfig } from "../../checks/types";
import { reportError, t as plainT } from "../../errorReport";
import { defaultMessage } from "../../git/autoCommit";
import { normalizeLineEndings } from "../../git/commitPrep";
import { FinishFile, GitFailed, classify, commitFiles, committingSince, commitLimitMinutes, noteSlowCommit, LONG_LIMIT_MINUTES, readGitState, translationPatterns } from "../../git/finishModel";
import { approvalName, approvalState } from "../approval";
import { duplicateKeysArgs } from "../duplicates";
import { RunOutcome } from "../runService";
import { stepped } from "../steps";
import { TabContext, TabRunRequest } from "../tab";
import { UndoLine, backupRunOf, offerUndo, undoLine } from "../undo";
import { runBeforeSteps } from "./afterRunSteps";
import { OPEN_TEXTS_CARD } from "./openTexts";
import { controller as problems, fixAllDeps, ruleFailure, ruleUndos } from "./problems";
import { Flow, isFailed, newFlow, redoStep, translateStep, watched } from "./problemsFixAll";
import { answerJson, failedHooks } from "./problemsFailed";
import { RowView, canRetranslate, pluralApplyArgs, pluralApplyResult } from "./problemsModel";
import { approveProjectArgs, importArgs, newImportRunId } from "./reviewModel";
import { runArgs } from "./translate";

/** The number of steps, as the row counts them. */
export const FINISH_STEPS = 9;
/** `next` of a flow whose nine steps are all done. */
const ENDED = FINISH_STEPS + 1;

/** The Undo cards a Finish can leave (the two model steps are Fix All's own cards). */
const UNDO_CARDS = ["finishRegional", "finishDuplicates", "finishPlurals", "finishImport", OPEN_TEXTS_CARD, "fixAllRedo", "fixAllTranslate"];

/** What is kept in the tool's data folder between clicks, reloads and restarts. */
export interface Saved {
  /** The one language this flow is for, or null for every language. */
  locale?: string | null;
  /** The first unfinished step (1 to 9), or 10 when all are done. */
  next: number;
  /** Changed translation files before the flow wrote anything, path to content hash: not Finish's to commit. */
  baseline: Record<string, string> | null;
  /** Texts already sent to be redone, so none is retried in a loop. */
  redone: string[];
  /** Why the last attempt ended before the last step, or null. */
  end: { kind: "stopped" | "paused" | "failed"; why: string; log: string | null } | null;
  /** Files committed by the finished flow, and changed translation files it left alone. */
  committed: number | null;
  uncommitted: number;
  /** Texts left for an AI or a person, and the two pages written for them. */
  left: number | null;
  ai: string | null;
  report: string | null;
}

/** A Finish under way in this window. */
interface Running {
  flow: Flow;
  step: number;
}

/** The ctx.memory parts of Finish. */
interface Memory {
  finishRun?: Running | null;
  finishSaved?: { name: string; saved: Saved | null };
  /** Problems' own memory for the rule fixes made from here (their Undo lines). */
  finishProblems?: Record<string, unknown>;
  /** One line about the row's last click (copy, import, a stale button). */
  finishNote?: { tone: "ok" | "bad" | "neutral"; text: string } | null;
}

/** What the row draws. */
export interface FinishView {
  /** The Finish button's token; null while it runs or when there is nothing for it to do. */
  token: string | null;
  status: "idle" | "running" | "waiting" | "paused" | "stopped" | "failed" | "done";
  /** The step running, stopped at or failed at (1 to 9). */
  step: number;
  total: number;
  progress: { done: number; total: number } | null;
  stopping: boolean;
  why: string | null;
  logRef: string | null;
  committed: number | null;
  uncommitted: number;
  left: number | null;
  canCopy: boolean;
  reportRef: string | null;
  /** The Allow Changes button's token while the tool may not write this project. */
  allowToken: string | null;
  /** The language the button works on (and its name), or null for every language. */
  locale: string | null;
  localeName: string | null;
  undos: UndoLine[];
  ruleUndos: { id: string; text: string; busy: boolean }[];
  note: { tone: "ok" | "bad" | "neutral"; text: string } | null;
}

function memory(ctx: TabContext): Memory {
  return ctx.memory as Memory;
}

/** A new flow's saved form. */
function fresh(baseline: Saved["baseline"], locale: string | null = null): Saved {
  return { locale, next: 1, baseline, redone: [], end: null, committed: null, uncommitted: 0, left: null, ai: null, report: null };
}

/** The saved state file of a project, or null when the host gives no data folder. */
function savedFile(ctx: TabContext, name: string): string | null {
  const data = ctx.logPlaces?.().data;
  // A name is a folder name the tool chose; anything a path could be made of is replaced.
  return data ? path.join(data, "finish", `${name.replace(/[^A-Za-z0-9._-]/g, "_")}.json`) : null;
}

/** The saved flow, read from disk once per window and project; a missing or damaged file means none. */
function savedOf(ctx: TabContext, name: string): Saved | null {
  const mem = memory(ctx);
  if (mem.finishSaved?.name !== name) {
    let saved: Saved | null = null;
    const file = savedFile(ctx, name);
    if (file && fs.existsSync(file)) {
      try {
        const doc = JSON.parse(fs.readFileSync(file, "utf8")) as Saved;
        // Only a document of this shape is resumed; a damaged one starts over, which repeats no written text.
        saved = typeof doc?.next === "number" && Array.isArray(doc.redone) ? doc : null;
      } catch (err) {
        reportError("status finish read", err, { what: plainT("The saved Finish step could not be read."), paths: [file], quiet: true });
      }
    }
    mem.finishSaved = { name, saved };
  }
  return mem.finishSaved.saved;
}

/** Keep the flow, in memory and in the data folder. A disk that refuses costs only the resume after a restart. */
function save(ctx: TabContext, name: string, saved: Saved): void {
  memory(ctx).finishSaved = { name, saved };
  const file = savedFile(ctx, name);
  if (!file) {
    return;
  }
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, JSON.stringify(saved, null, 2), "utf8");
  } catch (err) {
    reportError("status finish save", err, { what: plainT("The Finish step could not be saved."), paths: [file], quiet: true });
  }
}

/** True while a Finish runs in this window. */
export function finishing(ctx: TabContext): boolean {
  return !!memory(ctx).finishRun;
}

/** True when a saved flow stopped between steps, so Finish has something to continue even with nothing left. */
export function unfinished(ctx: TabContext, name: string): boolean {
  const saved = savedOf(ctx, name);
  return !!saved && saved.next > 1 && saved.next < ENDED;
}

/** The row's view. `offer` says whether the row's numbers give Finish something to do. */
export function finishView(ctx: TabContext, name: string, offer: boolean, focus: string | null = null): FinishView {
  const mem = memory(ctx);
  const run = mem.finishRun ?? null;
  const saved = savedOf(ctx, name);
  const needsAllow = approvalState(ctx) === "needed";
  // A job of this project that has not started is the helper waiting for its turn or for the PC.
  const queued = run && (run.step === 4 || run.step === 5)
    ? (ctx.jobs?.() ?? []).find((j) => j.project === name && (j.state === "queued" || j.state === "waiting")) : undefined;
  const status: FinishView["status"] = run ? (queued ? "waiting" : "running") : saved?.end ? saved.end.kind
    : saved && saved.next >= ENDED ? "done" : saved && saved.next > 1 ? "stopped" : "idle";
  const why = queued ? queued.cause || queued.reason || null : run ? null : saved?.end?.why || null;
  const log = run ? null : saved?.end?.log ?? null;
  const resumable = !!saved && saved.next > 1 && saved.next < ENDED;
  // The language a link from another screen asked for; else the one an unfinished (or running) flow is for.
  const locale = run || (resumable && !focus) ? saved?.locale ?? null : focus;
  // A language link offers Finish even when the row's own numbers were not read yet.
  const can = offer || resumable || !!focus;
  const languages = ctx.check<ProjectCheck>("project")?.data?.languages ?? [];
  return {
    locale, localeName: locale ? languages.find((l) => l.locale === locale)?.name ?? locale : null,
    token: !run && !needsAllow && can ? ctx.oneClick?.(`finish:${name}`, { kind: "finish", name, ...(locale ? { locale } : {}) }) ?? null : null,
    status, step: run ? run.step : Math.min(saved?.next ?? 1, FINISH_STEPS), total: FINISH_STEPS,
    progress: run?.flow.progress ?? null, stopping: !!run?.flow.stopAsked, why, logRef: log ? ctx.ref(log) : null,
    committed: saved?.committed ?? null, uncommitted: saved?.uncommitted ?? 0, left: run ? null : saved?.left ?? null,
    canCopy: !run && !!saved?.ai, reportRef: !run && saved?.report ? ctx.ref(saved.report) : null,
    allowToken: needsAllow && !run && can ? ctx.oneClick?.(`finishAllow:${name}`, { kind: "finishAllow", name }) ?? null : null,
    // Undo waits while the flow writes: restoring under a running write would be undone by it.
    undos: run ? [] : UNDO_CARDS.map((c) => undoLine(ctx, c)).filter((u): u is UndoLine => !!u),
    ruleUndos: run || !mem.finishProblems ? [] : ruleUndos(problemsContext(ctx, null)),
    note: mem.finishNote ?? null,
  };
}

/**
 * The context Problems' functions run with from here: their memory apart from this tab's, and the project check this
 * flow just made in place of the window's older one.
 */
function problemsContext(ctx: TabContext, check: CheckResult<ProjectCheck> | null): TabContext {
  const derived = Object.create(ctx) as TabContext;
  const own = (memory(ctx).finishProblems ??= {});
  Object.defineProperty(derived, "memory", { enumerable: true, get: () => own });
  if (check) {
    Object.defineProperty(derived, "check", {
      enumerable: true,
      value: <T,>(kind: CheckKind): CheckResult<T> | null => (kind === "project" ? check as CheckResult<unknown> as CheckResult<T> : ctx.check<T>(kind))
    });
  }
  return derived;
}

/** Undo of a rule fix made by Finish: the Problems tab's own Undo, on the memory that holds it. */
export async function undoRule(ctx: TabContext, id: string): Promise<void> {
  await problems.handle("undo", { id }, problemsContext(ctx, null));
  ctx.requestCheck("project", "finish undo");
  ctx.requestCheck("status", "finish undo");
}

// ---- the steps ------------------------------------------------------------------------------------

/** A step that ends the attempt: it did not finish, or the person stopped or paused it. */
class Halt extends Error {
  constructor(readonly kind: "stopped" | "paused" | "failed", readonly why: string = "", readonly log: string | null = null) {
    super(why);
  }
}

/**
 * What one attempt works with. The context that starts runs is passed beside it, so each multi-run step can hold the
 * person's Stop with stepped() (steps.ts).
 */
interface Attempt {
  ctx: TabContext;
  folder: string;
  flow: Flow;
  saved: Saved;
  /** The newest run that did not succeed in the step under way, for its reason and log. */
  bad: RunOutcome | null;
  check: CheckResult<ProjectCheck> | null;
  project: string;
}

/** Why the step under way failed, from its newest failed run. */
function failed(a: Attempt, fallback: string): Halt {
  return new Halt("failed", a.bad?.message || a.bad?.summary || fallback, a.bad?.log ?? null);
}

/** After a step: the person's Stop or a paused model run ends the attempt here. */
function stoppedCheck(a: Attempt): void {
  if (a.flow.paused) {
    throw new Halt("paused");
  }
  if (a.flow.stopAsked) {
    throw new Halt("stopped");
  }
}

/** Step 1, and the check inside step 6: `health` reads the project and saves its count, which every screen shows. */
async function checkProject(ctx: TabContext, a: Attempt): Promise<ProjectCheck> {
  const outcome = await ctx.run({
    label: a.ctx.t("Checking the project"), script: "translate", args: healthArgs(a.folder),
    log: "onFailure", resultInTab: true
  });
  const doc = outcome.json as ProjectCheck | null;
  if (!doc || doc.schema !== "project-check.v1" || doc.state === "failed") {
    throw failed(a, a.ctx.t("The project check gave no result."));
  }
  a.check = { kind: "project", at: new Date().toISOString(), ok: true, data: doc, lastGood: null } as CheckResult<ProjectCheck>;
  a.project = doc.project?.registered && doc.project.name ? doc.project.name : a.folder;
  // The window's own results follow, so the row, Translate and Problems show the same numbers.
  a.ctx.requestCheck("project", "finish");
  a.ctx.requestCheck("status", "finish");
  return doc;
}

/** Step 2: regional English and other regional versions by rules. No model. */
async function regional(ctx: TabContext, a: Attempt): Promise<void> {
  const only = a.saved.locale;
  const outcome = await ctx.run({
    label: a.ctx.t("Making regional English"), script: "translate",
    args: ["variants", a.project, ...(only ? ["--locale", only] : []), "--json"], log: "onFailure", resultInTab: true,
    writesProject: true, writesLocales: only ? [only] : "all"
  });
  // Exit 2 for one language: the tool has no regional rules for that tag, so this step has nothing to do.
  if (only && outcome.code === 2) {
    a.bad = null;
    return;
  }
  const doc = outcome.json as { schema?: string } | null;
  // Exit 1 with a document means some value was refused: the rest was written, and the texts left are listed at the end.
  if (doc?.schema !== "variants-run.v1") {
    throw failed(a, a.ctx.t("Regional English could not be made."));
  }
  const backup = backupRunOf(outcome.json);
  if (backup) {
    offerUndo(a.ctx, "finishRegional", {
      run: backup, project: a.project, text: a.ctx.t("Regional English was written. A backup is kept."),
      done: a.ctx.t("Undone: the regional texts are back as they were."), recheck: ["project", "status"], locales: "all"
    });
  }
}

/** Steps 3 and 6: everything Problems' Fix N Problems does (rule fixes, unused texts, bad saved translations, files). */
async function fixByRule(ctx: TabContext, a: Attempt): Promise<void> {
  ctx = stepped(ctx);
  // Both run before the rules: a file with duplicate texts is left out of every list until it is fixed.
  await removeDuplicateTexts(ctx, a);
  await fixPluralTexts(ctx, a);
  const own = problemsContext(ctx, a.check);
  // A failure line left by an earlier attempt would fail this one too when there is nothing left to fix.
  delete own.memory.notice;
  const deps = fixAllDeps(own, a.saved.locale ?? null);
  await deps.loadEverything(own);
  if (deps.blocked(own)) {
    throw new Halt("failed", ruleFailure(own) || a.ctx.t("Changes to this project are not allowed, or this window is out of date."));
  }
  await deps.fixProblems(own);
  stoppedCheck(a);
  const why = ruleFailure(own);
  if (why) {
    throw new Halt("failed", why, a.bad?.log ?? null);
  }
}

/**
 * Step 3, first part: the old Remove Duplicate Texts. The translate step's count names each language file it cannot
 * read; one that lists a text twice is fixed by `duplicate_keys`, with a backup and Undo. No model: a dry count.
 */
async function removeDuplicateTexts(ctx: TabContext, a: Attempt): Promise<void> {
  ctx = stepped(ctx);
  const only = a.saved.locale ? [a.saved.locale] : [];
  const count = await ctx.run({
    label: a.ctx.t("Looking for duplicate texts"), script: "translate",
    args: [...runArgs(a.project, only, { keys: [] }), "--dry-run", "--json", "--summary"], log: "onFailure", resultInTab: true
  });
  const rows = (count.json as { unreadable?: { code?: string; file?: string; locale?: string }[] } | null)?.unreadable ?? [];
  const runs: string[] = [];
  try {
    for (const row of rows.filter((r) => r.code === "duplicate_keys" && r.file)) {
      stoppedCheck(a);
      const outcome = await ctx.run({
        label: a.ctx.t("Removing duplicate texts"), script: "translate",
        args: duplicateKeysArgs(a.project, row.file!), log: "onFailure", resultInTab: true, writesProject: true,
        writesLocales: row.locale ? [row.locale] : "all"
      });
      const doc = outcome.json as { schema?: string; refused?: string | null; backup_run?: string | null } | null;
      // A refusal or no answer stops here with the reason: the language would silently stay untranslated.
      if (doc?.schema !== "duplicate-keys.v1" || doc.refused) {
        throw doc?.refused ? new Halt("failed", doc.refused, outcome.log ?? null)
          : failed(a, a.ctx.t("The duplicate texts in {file} were not removed.", { file: row.file! }));
      }
      if (doc.backup_run) {
        runs.push(doc.backup_run);
      }
    }
  } finally {
    // Also after a failure part-way: what was written can be taken back.
    for (const run of runs) {
      offerUndo(a.ctx, "finishDuplicates", {
        run, project: a.project, text: a.ctx.t("Duplicate texts were removed. A backup is kept."),
        done: a.ctx.t("Undone: the files are back as they were, duplicates included."), recheck: ["project", "status"], locales: "all"
      });
    }
  }
}

/** Step 3, second part: the old Fix Plural Texts (`plural_forms --apply`, rules only, backup and Undo). */
async function fixPluralTexts(ctx: TabContext, a: Attempt): Promise<void> {
  stoppedCheck(a);
  const only = a.saved.locale;
  const args = pluralApplyArgs(a.project);
  const outcome = await ctx.run({
    label: a.ctx.t("Fixing plural texts"), script: "translate",
    // Before the "--" of the project name, which ends the options.
    args: only ? [args[0], "--locale", only, ...args.slice(1)] : args, log: "onFailure", resultInTab: true,
    writesProject: true, writesLocales: only ? [only] : "all"
  });
  stoppedCheck(a);
  const result = pluralApplyResult(outcome.json);
  if (!result || result.refused) {
    throw result?.refused ? new Halt("failed", result.refused, outcome.log ?? null) : failed(a, a.ctx.t("The plural texts were not fixed."));
  }
  if (result.backupRun) {
    offerUndo(a.ctx, "finishPlurals", {
      run: result.backupRun, project: a.project, text: a.ctx.t("Plural texts were fixed. A backup is kept."),
      done: a.ctx.t("Undone: the plural texts are back as they were."), recheck: ["project", "status"], locales: "all"
    });
  }
  // A file that was not written keeps its texts: said with the file and what to do, never passed over.
  if (result.failed.length) {
    throw new Halt("failed", a.ctx.t("Plural texts in {file} were not written: {why} Close or save that file, then press Finish.",
      { file: result.failed[0].resource, why: result.failed[0].reason }), outcome.log ?? null);
  }
}

/** The project's own steps set to run before a translation run, once before the model steps. */
async function beforeModel(ctx: TabContext, a: Attempt): Promise<void> {
  const prior = a.ctx.modelBusy?.() ? { ok: true as const } : await runBeforeSteps(ctx);
  stoppedCheck(a);
  if (!prior.ok) {
    throw prior.stopped ? new Halt("stopped") : new Halt("failed", prior.line, prior.log);
  }
}

/** Step 4: everything not translated, by the Translate button's own run. */
async function translateMissing(ctx: TabContext, a: Attempt): Promise<void> {
  a.flow.sent = 0;
  await translateStep(ctx, a.flow, a.project, a.saved.locale ? [a.saved.locale] : []);
  stoppedCheck(a);
  if (a.flow.translate === "stopped") {
    throw new Halt("stopped");
  }
  if (a.flow.translate === "failed") {
    throw failed(a, a.ctx.t("The missing texts were not translated."));
  }
}

/** Step 5: what is still broken goes to the model once; a text already redone by this flow is left for the last steps. */
async function redoBroken(ctx: TabContext, a: Attempt): Promise<void> {
  ctx = stepped(ctx);
  const own = problemsContext(ctx, a.check);
  const deps = fixAllDeps(own);
  await deps.loadEverything(own);
  const textOf = (r: RowView): string => `${r.resource}|${r.locale}|${r.key}`;
  const tried = new Set(a.saved.redone);
  const only = a.saved.locale;
  const rows = deps.rows().filter((r) => isFailed(r) && canRetranslate(r) && !tried.has(textOf(r)) && (!only || r.locale === only));
  // One entry per text: two checks on one text are two rows but one translation.
  const texts = [...new Map(rows.map((r) => [textOf(r), r])).values()];
  if (!texts.length) {
    return;
  }
  await beforeModel(ctx, a);
  // The translate step's plan is done with: the redo counts its own texts.
  a.flow.planned = a.flow.translated = 0;
  await redoStep(ctx, a.flow, a.project, texts);
  // Recorded once the run has ended: a run stopped or cut by a restart may not have reached them.
  if (a.flow.model === "done") {
    a.saved.redone.push(...texts.map(textOf));
  }
  stoppedCheck(a);
  if (a.flow.model === "stopped") {
    throw new Halt("stopped");
  }
  if (a.flow.model === "failed") {
    throw failed(a, a.ctx.t("The broken texts were not translated again."));
  }
}

/** The project's translation settings, for the file patterns and language names. */
async function projectConfig(ctx: TabContext, a: Attempt): Promise<ProjectConfig> {
  const outcome = await ctx.run({
    label: a.ctx.t("Reading the project settings"), script: "translate",
    args: ["projconf", a.folder, "show", "--json"], log: "onFailure", resultInTab: true
  });
  try {
    return parseConfig(outcome.json, outcome.code, "");
  } catch {
    throw failed(a, a.ctx.t("The project settings could not be read."));
  }
}

/** The changed translation files with a hash of each, or null outside a repository. */
async function changedFiles(a: Attempt, config: ProjectConfig): Promise<{ file: FinishFile; hash: string }[] | null> {
  const git = a.ctx.git;
  if (!git) {
    return null;
  }
  const state = await readGitState(git.run, a.folder);
  if (state.state !== "ok") {
    return null;
  }
  return classify(state.entries, translationPatterns(config)).translation.map((file) => {
    const full = path.join(a.folder, file.path);
    // A deleted file has no content; the word stands for it, so a later rewrite still differs.
    const hash = fs.existsSync(full) ? crypto.createHash("sha1").update(fs.readFileSync(full)).digest("hex") : "deleted";
    return { file, hash };
  });
}

/** Step 7: commit the translation files whose content changed since the flow began, by path. Never a push. */
async function commit(ctx: TabContext, a: Attempt): Promise<void> {
  const config = await projectConfig(ctx, a);
  try {
    const now = await changedFiles(a, config);
    if (!now || !a.saved.baseline) {
      throw new Halt("failed", a.ctx.t("Nothing was committed: Git was not available for this folder. Commit the files on the Commit tab."));
    }
    const mine = now.filter((f) => a.saved.baseline![f.file.path] !== f.hash).map((f) => f.file);
    a.saved.uncommitted = now.length - mine.length;
    a.saved.committed = mine.length;
    if (!mine.length) {
      return;
    }
    const git = a.ctx.git!.run;
    const state = await readGitState(git, a.folder);
    if (!state.branch) {
      throw new Halt("failed", a.ctx.t("No branch is checked out (a rebase or an old commit is open), so nothing was committed."));
    }
    if (committingSince(a.folder)) {
      throw new Halt("failed", a.ctx.t("Another commit is running. Press Finish when it ends."));
    }
    await normalizeLineEndings(git, a.folder, mine, (line) => a.ctx.log?.(line));
    // The same limit as the Commit tab's: a project with a slow commit check has the long one.
    const minutes = commitLimitMinutes(a.ctx.kept, a.folder);
    await commitFiles(git, a.folder, mine, defaultMessage(a.ctx.t, mine, config.names), { timeoutMs: minutes * 60_000 });
    a.ctx.requestCheck("git", "finish");
  } catch (err) {
    // A commit ended at the limit: said with what to do, and the project gets the long limit from now on.
    if (err instanceof GitFailed && err.result?.reason === "timeout") {
      const longer = commitLimitMinutes(a.ctx.kept, a.folder) < LONG_LIMIT_MINUTES;
      noteSlowCommit(a.ctx.kept, a.folder);
      throw new Halt("failed", longer
        ? a.ctx.t("The commit check ran past the time limit, so nothing was committed. Commits of this project now get more time: press Finish again.")
        : a.ctx.t("The commit check ran past the time limit, so nothing was committed. Commit from Source Control, which has no limit."));
    }
    // Git's own words say what refused (a commit check, a lock).
    throw err instanceof Halt ? err : new Halt("failed", err instanceof GitFailed ? err.line : String((err as Error)?.message || err));
  }
}

/** Steps 8 and 9: the file for an AI and the report for a person, from one read of the project. */
async function handOver(ctx: TabContext, a: Attempt): Promise<void> {
  const outcome = await ctx.run({
    label: a.ctx.t("Writing the files for an AI and a person"), script: "translate",
    args: ["failed_report", a.project, "--left", ...(a.saved.locale ? ["--locale", a.saved.locale] : []), "--json"], log: "onFailure", resultInTab: true
  });
  const doc = outcome.json as { schema?: string; items?: number; ai?: string | null; report?: string | null } | null;
  if (!outcome.ok || doc?.schema !== "finish-left.v1") {
    throw failed(a, a.ctx.t("The files for an AI and a person could not be written."));
  }
  a.saved.left = doc.items ?? 0;
  a.saved.ai = doc.ai ?? null;
  a.saved.report = doc.report ?? null;
}

/** Step 4, where the model is on: the project's own steps first, then the missing texts. */
async function modelTranslate(ctx: TabContext, a: Attempt): Promise<void> {
  ctx = stepped(ctx);
  if (a.ctx.translation !== false) {
    await beforeModel(ctx, a);
    await translateMissing(ctx, a);
  }
}

/** Step 5, where the model is on: a fresh check (the translation run changed what is broken), then the redo. */
async function modelRedo(ctx: TabContext, a: Attempt): Promise<void> {
  ctx = stepped(ctx);
  if (a.ctx.translation !== false) {
    await checkProject(ctx, a);
    await redoBroken(ctx, a);
  }
}

/** Step 6: fix by rule again between two checks. This is the review: what a run wrote must pass. */
async function review(ctx: TabContext, a: Attempt): Promise<void> {
  ctx = stepped(ctx);
  await checkProject(ctx, a);
  await fixByRule(ctx, a);
  await checkProject(ctx, a);
}

/** The nine steps from the first unfinished one. Each finished step is saved before the next starts. */
async function chain(ctx: TabContext, a: Attempt, name: string): Promise<void> {
  // One action: after Stop, no later step starts a run.
  ctx = stepped(ctx);
  const from = a.saved.next;
  const show = (step: number): void => {
    memory(a.ctx).finishRun!.step = step;
    a.bad = null;
    a.ctx.refresh();
  };
  const step = async (n: number, work: () => Promise<void>): Promise<void> => {
    if (n < from) {
      return;
    }
    show(n);
    await work();
    stoppedCheck(a);
    a.saved.next = n + 1;
    save(a.ctx, name, a.saved);
  };
  // The check runs on every attempt: the later steps need its texts.
  show(1);
  const doc = await checkProject(ctx, a);
  stoppedCheck(a);
  if (a.saved.next === 1) {
    a.saved.next = 2;
    save(a.ctx, name, a.saved);
  }
  if (doc.state === "no_files" || doc.state === "only_english") {
    throw new Halt("failed", a.ctx.t("This project has no translation files yet. Add its languages on Setup, then press Finish."));
  }
  // The files already changed before Finish wrote anything, read once per flow.
  if (a.saved.baseline === null && a.ctx.git) {
    const now = await changedFiles(a, await projectConfig(ctx, a));
    a.saved.baseline = now ? Object.fromEntries(now.map((f) => [f.file.path, f.hash])) : null;
    save(a.ctx, name, a.saved);
  }
  await step(2, () => regional(ctx, a));
  await step(3, () => fixByRule(ctx, a));
  // Without translation features no model runs; the texts go to the AI and the person.
  await step(4, () => modelTranslate(ctx, a));
  await step(5, () => modelRedo(ctx, a));
  await step(6, () => review(ctx, a));
  await step(7, () => commit(ctx, a));
  await step(8, () => handOver(ctx, a));
  await step(9, async () => undefined);
}

/**
 * Finish, after its click (and Import Answers, from step 6). Every end is saved and drawn in the row: all steps done,
 * stopped, paused, or failed with why and the log.
 */
export async function runFinish(ctx: TabContext, name: string, saved?: Saved, locale: string | null = null): Promise<void> {
  // One action: after Stop, no later step starts a run (steps.ts).
  ctx = stepped(ctx);
  const mem = memory(ctx);
  // Only a stale click gets here while one runs; the row already shows its progress.
  if (mem.finishRun || !ctx.project) {
    ctx.refresh();
    return;
  }
  const old = saved ?? savedOf(ctx, name);
  // A finished flow starts over; an unfinished one for the same language continues where it was. Another language
  // starts over too, keeping the unfinished flow's baseline so what that one wrote is still committed. Import Answers
  // passes its own saved state, whose language stands.
  const pending = old && old.next < ENDED ? old : null;
  const state = pending && (saved || (pending.locale ?? null) === locale) ? { ...pending, end: null }
    : fresh(pending?.baseline ?? null, locale);
  const flow = newFlow();
  mem.finishRun = { flow, step: state.next };
  mem.finishNote = null;
  ctx.refresh();
  const a: Attempt = { ctx, folder: ctx.project.folder, flow, saved: state, bad: null, check: null, project: name };
  const inner = watched(ctx, flow);
  const recorded = Object.create(inner) as TabContext;
  Object.defineProperty(recorded, "run", {
    enumerable: true, value: async (request: TabRunRequest): Promise<RunOutcome> => {
      const outcome = await inner.run(request);
      if (!outcome.ok && outcome.reason !== "cancel" && outcome.reason !== "paused") {
        a.bad = outcome;
      }
      return outcome;
    }
  });
  try {
    await chain(recorded, a, name);
  } catch (err) {
    if (err instanceof Halt) {
      state.end = { kind: err.kind, why: err.why, log: err.log };
    } else {
      // A throw must read as a failed step, never as done.
      const reported = reportError("status finish step", err, { what: plainT("A Finish step did not finish.") });
      state.end = { kind: "failed", why: reported.why, log: reported.logFile ?? null };
    }
  } finally {
    save(ctx, name, state);
    mem.finishRun = null;
    for (const kind of ["project", "review", "status", "git"] as const) {
      ctx.requestCheck(kind, "finish");
    }
    ctx.refresh();
  }
}

/** The row's Stop: the run under way is stopped and no later step starts. */
export function stopFinish(ctx: TabContext): void {
  const run = memory(ctx).finishRun;
  if (run) {
    run.flow.stopAsked = true;
    if (run.flow.runId) {
      ctx.stopRun?.(run.flow.runId);
    }
  }
  ctx.refresh();
}

/** Allow Changes: the one permission Finish needs before it can write. */
export async function allowFinish(ctx: TabContext, name: string): Promise<void> {
  const outcome = await ctx.run({
    label: ctx.t("Allowing changes to this project"), script: "translate",
    args: approveProjectArgs(approvalName(ctx) ?? name), log: "onFailure", resultInTab: true
  });
  if (outcome.ok) {
    // The screen flips at once; the next Review check is the authority (approval.ts).
    ctx.memory.approvalOverride = { allowed: true, basis: ctx.check("review") };
  } else {
    memory(ctx).finishNote = { tone: "bad", text: ctx.t("Changes could not be allowed. {why}", { why: outcome.message || outcome.summary }) };
  }
  ctx.requestCheck("review", "finish allow");
  ctx.refresh();
}

/** Copy for AI: the AI file on the clipboard. */
export async function copyFinish(ctx: TabContext, name: string): Promise<void> {
  const file = savedOf(ctx, name)?.ai;
  const mem = memory(ctx);
  try {
    if (!file) {
      mem.finishNote = { tone: "neutral", text: ctx.t("There is no file for an AI yet. Finish writes it.") };
    } else {
      await failedHooks.copy(failedHooks.readText(file));
      mem.finishNote = { tone: "ok", text: ctx.t("Copied. Paste it into an online AI, copy its whole answer, then press Import Answers.") };
    }
  } catch (err) {
    reportError("status finish copy", err, { what: plainT("The file could not be put on the clipboard."), paths: file ? [file] : [], quiet: true });
    mem.finishNote = { tone: "bad", text: ctx.t("The file could not be copied: {why} Press Copy for AI again.", { why: String((err as Error).message || err) }) };
  }
  ctx.refresh();
}

/**
 * Import Answers: the AI's answer on the clipboard is checked and written by `import_overrides`, then steps 6 to 9 run
 * again (fix by rule, check, commit, the new files for what is left). No model runs.
 */
export async function importFinish(ctx: TabContext, name: string): Promise<void> {
  // The import and the steps after it are one action.
  ctx = stepped(ctx);
  const mem = memory(ctx);
  if (mem.finishRun || !ctx.project) {
    ctx.refresh();
    return;
  }
  const say = (tone: "ok" | "bad" | "neutral", text: string): void => {
    mem.finishNote = { tone, text };
    ctx.refresh();
  };
  let file: string;
  try {
    const json = answerJson((await failedHooks.paste()).trim());
    if (json === null) {
      say("neutral", ctx.t("The clipboard holds no answer. Copy the AI's whole answer, with its JSON block, then press Import Answers."));
      return;
    }
    file = failedHooks.writeTemp(json);
  } catch (err) {
    reportError("status finish paste", err, { what: plainT("The answer could not be read."), quiet: true });
    say("bad", ctx.t("The answer could not be read: {why} Press Import Answers again.", { why: String((err as Error).message || err) }));
    return;
  }
  const old = savedOf(ctx, name);
  // A finished flow's files are committed, so the import starts a new one with what is changed now as its start.
  const state: Saved = old && old.next < ENDED ? old : { ...fresh(null, old?.locale ?? null), left: old?.left ?? null, ai: old?.ai ?? null, report: old?.report ?? null };
  const probe: Attempt = { ctx, folder: ctx.project.folder, flow: newFlow(), saved: state, bad: null, check: null, project: name };
  const runId = newImportRunId();
  let outcome: RunOutcome;
  try {
    if (state.baseline === null && ctx.git) {
      const now = await changedFiles(probe, await projectConfig(ctx, probe));
      state.baseline = now ? Object.fromEntries(now.map((f) => [f.file.path, f.hash])) : null;
    }
    outcome = await ctx.run({
      label: ctx.t("Importing the answers"), script: "translate",
      args: importArgs(name, file, false, "ai", false, runId), log: "always", resultInTab: true, writesProject: true, writesLocales: "all"
    });
  } catch (err) {
    reportError("status finish import", err, { what: plainT("The answers were not imported."), quiet: true });
    say("bad", ctx.t("The answers were not imported: {why} Press Import Answers again.", { why: String((err as Error).message || err) }));
    return;
  } finally {
    // The temp file holds only this answer; it goes whatever the run did.
    fs.rmSync(file, { force: true });
  }
  const doc = outcome.json as { schema?: string; counts?: { apply?: number }; problems?: unknown[] } | null;
  if (doc?.schema !== "import.v1") {
    say("bad", ctx.t("The answers were not imported. {why} Press Import Answers again.", { why: outcome.message || outcome.summary }));
    return;
  }
  const written = doc.counts?.apply ?? 0;
  if (!written) {
    say("neutral", ctx.t("No answer passed the checks, so nothing changed. Press Copy for AI and ask again."));
    return;
  }
  offerUndo(ctx, "finishImport", {
    run: runId, project: name, text: ctx.t("The answers were imported. A backup is kept."),
    done: ctx.t("Undone: the imported texts are taken out."), recheck: ["project", "status"], locales: "all"
  });
  const refused = doc.problems?.length ?? 0;
  await runFinish(ctx, name, { ...state, next: 6, end: null });
  say("ok", ctx.t("Imported: {written}. Refused by the checks: {refused}.", { written, refused }));
}
