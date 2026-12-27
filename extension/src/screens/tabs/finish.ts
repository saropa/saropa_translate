/*
 * Translate > Finish (UI plan 9.1, work item 14): see, compare and commit the translation files.
 *
 *   - Lists the translation files Git reports changed (the project's translation file patterns only; never the
 *     English source, never the person's other files), each with Show Changes (VS Code's own diff against HEAD).
 *     "Every translation file matches the last commit" is said only when the patterns are known and no run is
 *     writing; otherwise the card says what it cannot tell yet.
 *   - The tool's history files (.saropa/translate/levels.jsonl, parked.jsonl, provenance/*.jsonl) are a second
 *     list, unticked by default; they are committed only when ticked.
 *   - "Commit {n} Translation Files" commits exactly the ticked files by explicit path on the current branch
 *     (owner ruling D7), with a prefilled, editable message. Anything else staged stays as it was.
 *   - Undo Commit stays offered until the commit is pushed; "Push to {remote}/{branch}" is its own click.
 *   - The project's choices "Commit the translation files after each run" and "Push after committing" (both Off)
 *     are set on Setup > Languages, in its Git card (saveGitSetting below); this tab shows them read-only
 *     with Change Git Choices. git/autoCommit.ts acts on them.
 *   - Check Before Every Commit (guard.v1), moved here from Check > Reports (UI plan 9.1): commitCheck.ts.
 *   - "Open Source Control" opens VS Code's own view for anything beyond this.
 *
 * Warnings and their fixes (style guide 7.11):
 *   - Git could not read the project: Try Again (a new git check) and Open Log when one was written;
 *   - git not found / not a repository: neutral sentences saying what to do (install Git, or Initialize
 *     Repository in Source Control) with Open Source Control;
 *   - a commit, undo or push refused: git's own message with the button that tries again beside it;
 *   - a commit ended at its time limit: what happened and the log, with Commit Again (the project then gets the long
 *     limit), or Open Source Control when the long one was not enough; with nothing ticked or no branch, what to do;
 *   - Remove Git Lock refused while a Git program runs: what to do, with the same button;
 *   - a Git lock file in the way: its path, with Remove Git Lock and Commit Again;
 *   - the project settings not read, or unreadable: Try Again (and Open Log when one was written, or Open
 *     Settings File / Open Settings Copy for a damaged one, which opens at the failing line; saving the file checks
 *     it again, and settingsMarks.ts marks that line in the editor); no pattern at all: neutral, naming the settings
 *     file, with Choose Languages;
 *   - a translation writing now: neutral, with Open Translate; just ended: a neutral wait for the next Git read;
 *   - the automatic commit refused: its message with the Commit button of the same card (ended at the limit, or a
 *     lock in the way: the same words and buttons as a click's);
 *   - a step before the commit failed: its result, with Open Languages (the step's card holds its log and Run Now);
 *   - the commit check off: Add Commit Check; refused for approval: Allow Changes inline; any other
 *     refusal or an unreadable check: Check Again.
 *
 * No vscode import: tested with temporary repositories and a fake diff.
 */
import { stepped } from "../steps";
import { approvalState } from "../approval";
import { CheckResult, ProjectConfig } from "../../checks/types";
import { Pending, dataOf, defaultMessage, readPending } from "../../git/autoCommit";
import * as fs from "fs";

import { USUAL_LIMIT_MINUTES, commitLimitMinutes, noteSlowCommit, stopCommit, Change, FinishFile, FinishSettings, GitData, GitFailed, LastCommit, classify, commitFiles, committingSince, indexLock,
  keptKey, pushBranch, pushTarget, readLast, readSettings, translationPatterns, undoCommit, UndoRefusal } from "../../git/finishModel";
import { runningGit } from "../../git/gitProcesses";
import { failingPlace } from "../../settingsMarks";
import { JobRow } from "../../types";
import { ControlSpec, TabContext, TabController } from "../tab";
import { CommitCheckView, GuardConfirm, approvalByOp, approveForGuard, askGuard, commitCheckView, forgetGuardQuestion,
  writeGuard } from "./commitCheck";
import { GATES_APPROVAL_KEY, GatesConfirm, GatesView, acceptGate, approveForGates, askAccept, forgetGatesQuestion, gatesApprovalByOp, gatesView,
  runGates } from "./gatesCheck";
import { MergePending, askMerge, forgetMergeQuestion, writeMerge } from "./mergeCheck";
import { PublishCheckView, PublishPending, askPublish, forgetPublishQuestion, pickPublishStep, publishCheckView,
  writePublish } from "./publishCheck";

/** One row of either list. */
export interface FinishRow {
  path: string;
  change: Change;
  /** The language's name for a translation file ("French"), else null. */
  language: string | null;
  /** In the commit (translation files by default, history files only when ticked). */
  ticked: boolean;
}

/** The result line of the last click (codes the screen turns into words; `text` is git's own message). */
export interface FinishNote {
  code: "committed" | "commit_failed" | "undone" | "undo_refused" | "undo_failed" | "pushed" | "push_failed"
    | "diff_failed" | "stale" | "commit_slow" | "commit_stopped" | "commit_locked" | "lock_removed"
    | "lock_busy" | "lock_unknown";
  /** git's words; the lock file's path (commit_locked); the minutes (commit_slow); process ids (lock_busy). */
  text?: string;
  /** The refusal's reason key for undo_refused. */
  why?: UndoRefusal;
}

/** The view model of the tab. */
export interface FinishView {
  /**
   * no_folder: no project; no_host: this VS Code cannot reach Git; loading: the first read runs; failed: Git
   * could not read the project (and no earlier answer is kept); no_git / no_repo: neutral states with their
   * sentence; ok: the lists below.
   */
  status: "no_folder" | "no_host" | "loading" | "failed" | "no_git" | "no_repo" | "ok";
  /**
   * Present (true) when the tool never writes this project: the files are listed with Show Changes only, with no
   * ticks, commit, undo, push or commit and publish checks.
   */
  readOnly?: true;
  checkedAt: string | null;
  /** The failed read's plain line and its log token, when it failed. */
  error: { line: string; logRef: string | null } | null;
  /** True while an earlier answer is shown because the newest read failed. */
  lastGood: boolean;
  branch: string | null;
  /**
   * Whether the translation files can be told apart: ok; reading (the settings check has not answered);
   * failed (it failed); unreadable (the settings file is damaged); none (no file pattern anywhere). Only
   * "ok" may say that every translation file matches the last commit.
   */
  patterns: "ok" | "reading" | "failed" | "unreadable" | "none";
  /**
   * Why the settings could not be read (failed, unreadable), with the log token when one was written. A damaged
   * file adds what is wrong with it: its problems, and the line and column (null when the reader gave none).
   */
  patternsError: { line: string; logRef: string | null; problems?: string[]; at?: { line: number; column: number } | null } | null;
  /** True while a translation writes this project's files, so the list can still grow or change. */
  writing: boolean;
  /** True after writing ended and until Git has been read again, so the list may miss the last writes. */
  rereading: boolean;
  /**
   * The project's settings file, for the lines that say where to repair or name files: its project-relative
   * path (null when the project has none), whether the tool holds its own copy, whether that copy is the
   * damaged file, and a token that opens the file the line is about.
   */
  settingsFile: { name: string | null; inHub: boolean; copyDamaged: boolean; ref: string | null };
  files: FinishRow[];
  history: FinishRow[];
  /** The prefilled commit message for the ticked translation files. */
  message: string;
  /** The click under way: its button shows the matching "...ing" words and nothing else can start. */
  busy: "commit" | "undo" | "push" | null;
  note: FinishNote | null;
  /** The newest commit this tab (or the automatic commit) made, while it is the branch's newest. */
  last: null | { sha: string; message: string; files: number; at: string; auto: boolean; pushed: boolean;
    pushError: string | null; canUndo: boolean };
  /** Where Push goes ("origin/main"), or null when nothing waits to be pushed. */
  push: null | { target: string | null; ahead: number | null };
  settings: FinishSettings & { canSave: boolean };
  /**
   * Why the automatic commit was not made (git's words, or the result of the step before the commit that failed,
   * `failedStep`); null when nothing failed.
   */
  auto: null | { failed: string; failedStep?: true;
    failedSlow?: number; failedStopped?: true; failedLock?: string };
  /** True while a finished run's files have not been committed yet (the automatic commit is on and will try). */
  autoPending: boolean;
  /** When the commit now under way started (a click's or the automatic one), for the elapsed time; else null. */
  committingSince: string | null;
  /** Check Before Every Commit (moved from Reports). Drawn in every state but no_folder: it needs no Git read. */
  guard: CommitCheckView;
  /** Check Before Every Publish (findings surfacing item 6), under the commit check; drawn in the same states. */
  publish: PublishCheckView;
  /** Project Checks (gates.v1), a closed fold under the publish check; drawn in the same states. */
  gates: GatesView;
}

/** Memory keys of this tab. */
const TICKS = "finish.ticks";
const NOTE = "finish.note";
const BUSY = "finish.busy";
const WAS_WRITING = "finish.wasWriting";
const WRITING_ENDED = "finish.writingEnded";
const ASKED = "finish.askedGit";
/** The helper stamps whole seconds, so a job may have ended this much after its stamp says. */
const STAMP_SLACK_MS = 999;

/** The project's language names by tag (projconf), for the rows and the message. */
function namesOf(config: ProjectConfig | null): Record<string, string> {
  return config?.names ?? {};
}

/** A language's name from the project's list, matched in either spelling (pt_BR or pt-BR). */
function languageName(tag: string | null, names: Record<string, string>): string | null {
  if (!tag) {
    return null;
  }
  const want = tag.replace(/_/g, "-").toLowerCase();
  const hit = Object.entries(names).find(([k]) => k.replace(/_/g, "-").toLowerCase() === want);
  return hit ? hit[1] : tag;
}

/** The person's ticks, by path; a path without one takes its list's default. */
function ticks(ctx: TabContext): Record<string, boolean> {
  return (ctx.memory[TICKS] as Record<string, boolean> | undefined) ?? {};
}

/** The git data of the newest read, or of the last good one while a recheck failed. */
function gitOf(ctx: TabContext): { result: CheckResult<GitData> | null; data: GitData | null } {
  const result = ctx.check<GitData>("git");
  return { result, data: dataOf(result) };
}

/** Both lists from the newest git data and the project's translation file patterns. */
function filesOf(ctx: TabContext, data: GitData): { translation: FinishFile[]; history: FinishFile[] } {
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  // Without the project's patterns no file can be called a translation file, so none is offered; the tool's
  // history files need no pattern and are still listed.
  return classify(data.entries, config ? translationPatterns(config) : []);
}

/** Whether the project's patterns are known, and why not (FinishView.patterns). */
function patternsOf(ctx: TabContext): Pick<FinishView, "patterns" | "patternsError"> {
  const result = ctx.check<ProjectConfig>("projconf");
  const config = dataOf(result);
  // No answer at all yet: still reading.
  if (!result) {
    return { patterns: "reading", patternsError: null };
  }
  // A failed read with no earlier answer (an empty line lets the screen use its own words).
  if (!config) {
    return { patterns: "failed", patternsError: { line: result.error?.line || "",
      logRef: result.error?.log ? ctx.ref(result.error.log) : null } };
  }
  // A damaged settings file answers with empty lists, which must not read as "nothing changed".
  if (config.error) {
    return { patterns: "unreadable", patternsError: { line: config.error.reason, logRef: null,
      problems: config.error.problems ?? [], at: failingPlace(config.error) } };
  }
  const usable = translationPatterns(config).some((r) => r.pattern.includes("{file_tag}"));
  return { patterns: usable ? "ok" : "none", patternsError: null };
}

/** The settings file of the newest projconf answer (FinishView.settingsFile). */
function settingsFileOf(ctx: TabContext): FinishView["settingsFile"] {
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  const name = config?.saved?.file || null;
  // The damaged tool copy is named by the tool with its full path; otherwise the project's own file, when
  // there is one in an open folder.
  const copy = config?.error?.copy_path || null;
  const file = copy || (name && ctx.project ? joinPath(ctx.project.folder, name) : null);
  // Opening a damaged file lands on the failing line when there is one; otherwise at the top.
  const at = config?.error ? failingPlace(config.error) : null;
  return { name, inHub: !!config?.saved?.in_hub, copyDamaged: !!copy, ref: file ? ctx.ref(file, at?.line) : null };
}

/**
 * True for a helper job of the open project. The helper names jobs by the tool's registry name, so that name
 * alone counts once the settings answer gave it (another listed project may carry this folder's name); an
 * unlisted folder, or an answer not read yet, goes by the folder name.
 */
function ownJob(ctx: TabContext): (job: JobRow) => boolean {
  const name = dataOf(ctx.check<ProjectConfig>("projconf"))?.registered_name || ctx.project?.name || "";
  const want = name.toLowerCase();
  return (job) => !!want && String(job.project || "").toLowerCase() === want;
}

/** True while a run of this window, or a background helper job of this project, writes translation files. */
function writingNow(ctx: TabContext): boolean {
  const runs = ctx.writing?.();
  // Between the runs of one multi-write click no run is live, yet more files are still to come.
  if ((runs && (runs.all || runs.locales.length)) || ctx.writingAction?.()) {
    return true;
  }
  // A queued or paused job writes nothing until it runs.
  const own = ownJob(ctx);
  return (ctx.jobs?.() ?? []).some((job) => job.state === "running" && own(job));
}

/** The newest end of writing known for the open project, epoch milliseconds, or null. */
function lastWriteEnd(ctx: TabContext): number | null {
  const own = ownJob(ctx);
  // A job that wrote texts and then paused or went back to waiting also stopped writing, with no final state.
  const stopped = (ctx.jobs?.() ?? []).filter((job) => job.state !== "running" && job.done > 0);
  const jobs = [...(ctx.endedJobs?.() ?? []), ...stopped].filter(own)
    .map((job) => Date.parse(job.updated_at ?? "") + STAMP_SLACK_MS);
  const seen = [ctx.memory[WRITING_ENDED] as number | undefined, ctx.writeEndedAt?.() ?? undefined, ...jobs];
  // A stamp that does not parse, or lies far ahead, cannot be waited for: no read would ever be newer.
  const ends = seen.filter((at): at is number => typeof at === "number" && at <= Date.now() + 2 * STAMP_SLACK_MS);
  return ends.length ? Math.max(...ends) : null;
}

/**
 * Whether files are being written, or were until after the newest Git read began. Fix: when a helper job ended,
 * the tab was redrawn at once with the Git read from before the job's last writes and said every file matched
 * the last commit. A read that began before the newest known end (seen by this tab, by the window, or stamped
 * on an ended job, so one that came and went before the tab was drawn counts) is asked for again and waited for.
 */
function writeState(ctx: TabContext): Pick<FinishView, "writing" | "rereading"> {
  if (writingNow(ctx)) {
    // When writing was last seen, so a stamp from the window or the helper can be told from an older one.
    ctx.memory[WAS_WRITING] = Date.now();
    return { writing: true, rereading: false };
  }
  // The end this tab saw itself, used only when neither the window nor the helper stamped it: "now" is when the
  // tab noticed, which can be long after, and would call reads made in between too old.
  const watched = ctx.memory[WAS_WRITING] as number | undefined;
  if (watched !== undefined) {
    ctx.memory[WAS_WRITING] = undefined;
    const stamped = lastWriteEnd(ctx);
    if (stamped === null || stamped < watched) {
      ctx.memory[WRITING_ENDED] = Date.now();
    }
  }
  const ended = lastWriteEnd(ctx);
  const result = ctx.check<GitData>("git");
  // No read at all yet: the first one is on its way and begins after the end.
  if (ended === null || !result) {
    return { writing: false, rereading: false };
  }
  // Compared with the read's start: one under way while the last file was written may have missed it. Results
  // cached before startedAt existed fall back to their end.
  const began = Date.parse(result.startedAt ?? result.at);
  // A read that began after the end answers; when it failed, the failure line with Try Again says so, and
  // nothing is under way to wait for (the screen draws no "files match" from the older answer then).
  if (began >= ended) {
    return { writing: false, rereading: false };
  }
  // Asked once for each end, and again for each good read that still began too early; a failing read is not
  // asked for in a loop.
  const asked = `${ended}|${result.ok ? result.startedAt ?? result.at : "failed"}`;
  if (ctx.memory[ASKED] !== asked) {
    // Remembered before the request, which may redraw this tab at once.
    ctx.memory[ASKED] = asked;
    ctx.requestCheck("git", "finish writing ended");
  }
  return { writing: false, rereading: true };
}

/** The ticked files of both lists, in the commit. */
function tickedFiles(ctx: TabContext, data: GitData): FinishFile[] {
  const own = ticks(ctx);
  const { translation, history } = filesOf(ctx, data);
  return [...translation.filter((f) => own[f.path] !== false), ...history.filter((f) => own[f.path] === true)];
}

/** The project's two choices, from the extension's store. */
function settingsOf(ctx: TabContext): FinishSettings {
  const folder = ctx.project?.folder;
  return readSettings(folder ? ctx.kept?.get(keptKey("settings", folder)) : undefined);
}

/** The last commit record, kept only while it is the branch's newest commit (else Undo could not work anyway). */
function lastOf(ctx: TabContext, data: GitData | null): LastCommit | null {
  const folder = ctx.project?.folder;
  const last = folder ? readLast(ctx.kept?.get(keptKey("last", folder))) : null;
  return last && data && data.head === last.sha ? last : null;
}

/** True when the last commit is on the remote: the push said so, or the upstream holds every commit. */
function pushedOf(last: LastCommit, data: GitData): boolean {
  return last.push?.state === "pushed" || (!!data.upstream && data.ahead === 0);
}

/** The view model. */
function state(ctx: TabContext): FinishView {
  const settings = { ...settingsOf(ctx), canSave: !!ctx.kept && !!ctx.project };
  const base: FinishView = { status: "loading", checkedAt: null, error: null, lastGood: false, branch: null, patterns: "reading",
    patternsError: null, writing: false, rereading: false, settingsFile: { name: null, inHub: false, copyDamaged: false, ref: null },
    files: [], history: [],
    message: "", busy: (ctx.memory[BUSY] as FinishView["busy"]) ?? null, note: (ctx.memory[NOTE] as FinishNote | undefined) ?? null,
    last: null, push: null, settings, auto: null, autoPending: false, committingSince: null, guard: commitCheckView(ctx), publish: publishCheckView(ctx),
    gates: gatesView(ctx), ...(approvalState(ctx) === "read_only" ? { readOnly: true as const } : {}) };
  if (!ctx.project) {
    return { ...base, status: "no_folder" };
  }
  if (!ctx.git) {
    return { ...base, status: "no_host" };
  }
  // Before Git is read below: asking for a new read here must not leave an older answer in hand.
  const writes = writeState(ctx);
  const { result, data } = gitOf(ctx);
  if (!result) {
    return base;
  }
  const error = result.ok ? null : { line: result.error?.line || ctx.t("Git could not read this project."),
    logRef: result.error?.log ? ctx.ref(result.error.log) : null };
  if (!data) {
    return { ...base, status: "failed", error, checkedAt: result.at };
  }
  if (data.state !== "ok") {
    return { ...base, status: data.state, checkedAt: result.at };
  }
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  const names = namesOf(config);
  const own = ticks(ctx);
  const { translation, history } = filesOf(ctx, data);
  const row = (f: FinishFile, ticked: boolean): FinishRow => ({ path: f.path, change: f.change, language: languageName(f.tag, names), ticked });
  const files = translation.map((f) => row(f, own[f.path] !== false));
  const last = lastOf(ctx, data);
  const pushed = last ? pushedOf(last, data) : false;
  // Push is offered when the branch has commits the remote lacks, or a branch with no upstream has the tab's commit.
  const target = pushTarget(data);
  const waitsPush = data.ahead !== null ? data.ahead > 0 : !!last && !pushed;
  const pending = readPending(ctx.kept?.get(keptKey("pending", ctx.project.folder)));
  return {
    // Fix: after a failed read the failed attempt's time stood for the older files still listed.
    ...base, status: "ok", checkedAt: result.ok ? result.at : result.lastGood?.at || null, error, lastGood: !result.ok,
    branch: data.branch,
    ...patternsOf(ctx), ...writes, settingsFile: settingsFileOf(ctx),
    files, history: history.map((f) => row(f, own[f.path] === true)),
    message: defaultMessage(ctx.t, translation.filter((f) => own[f.path] !== false), names),
    last: last ? { sha: last.sha.slice(0, 7), message: last.message, files: last.files.length, at: last.at, auto: last.auto, pushed,
      pushError: last.push?.state === "failed" ? last.push.message || "" : null, canUndo: !pushed } : null,
    push: waitsPush && data.branch ? { target: target ? `${target.remote}/${target.branch}` : null, ahead: data.ahead } : null,
    auto: autoOf(pending, settings),
    autoPending: settings.commitAfterReview && !!pending,
    committingSince: committingSince(ctx.project.folder),
    // Read-only: nothing of the commit, its record or the push is offered or waited for.
    ...(base.readOnly ? { last: null, push: null, auto: null, autoPending: false } : {}),
  };
}

/** Why the automatic commit was not made: only while the project has it on and the last try failed. */
function autoOf(pending: Pending | null, settings: FinishSettings): FinishView["auto"] {
  const failed = pending?.failed;
  if (!settings.commitAfterReview || !failed) {
    return null;
  }
  return { failed: failed.message, ...(failed.step ? { failedStep: true as const } : {}),
    // The minutes the ended commit had: the words differ once the long limit was not enough either.
    ...(failed.slow ? { failedSlow: failed.minutes ?? USUAL_LIMIT_MINUTES } : {}),
    ...(failed.stopped ? { failedStopped: true as const } : {}),
    // A lock removed since (here or by hand) is no longer in the way, so its button goes with it.
    ...(failed.lock && fs.existsSync(failed.lock) ? { failedLock: failed.lock } : {}) };
}

/** The words of a thrown error: git's own message when git said no. */
function words(err: unknown): string {
  return err instanceof GitFailed ? err.line : String((err as Error)?.message || err);
}

/** The result line of a commit that was not made: ended at the limit, stopped, blocked by a lock, or refused. */
function commitNote(err: unknown, minutes: number): FinishNote {
  if (err instanceof GitFailed) {
    // The lock comes first: whatever ended the commit, the file is what the person has to clear.
    if (err.lock) {
      return { code: "commit_locked", text: err.lock };
    }
    if (err.result?.reason === "timeout") {
      return { code: "commit_slow", text: String(minutes) };
    }
    if (err.result?.reason === "stopped") {
      return { code: "commit_stopped" };
    }
  }
  return { code: "commit_failed", text: words(err) };
}

/** Run one write with its busy word on, then record the note and read Git again. */
async function busyDo(ctx: TabContext, what: NonNullable<FinishView["busy"]>, work: () => Promise<FinishNote>): Promise<void> {
  // One write at a time: a second click while one runs would race on Git's index.
  if (ctx.memory[BUSY]) {
    return;
  }
  ctx.memory[BUSY] = what;
  ctx.memory[NOTE] = null;
  ctx.refresh();
  try {
    ctx.memory[NOTE] = await work();
  } finally {
    ctx.memory[BUSY] = null;
    ctx.requestCheck("git", `finish ${what}`);
    ctx.refresh();
  }
}

/** One click from the screen. Every op ends with a visible change (a busy button, then a result line). */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  const folder = ctx.project?.folder;
  const git = ctx.git;
  const { data } = gitOf(ctx);
  if (op === "recheck") {
    ctx.requestCheck("git", "finish try again");
    ctx.requestCheck("projconf", "finish try again");
    ctx.refresh();
    return;
  }
  // The commit check and the way to the Git choices need no read of Git, so they come before that guard.
  switch (op) {
    case "guardInstall":
    case "guardRemove":
      // One bar at a time on this tab: a question of the merge control or the publish card is closed first.
      forgetMergeQuestion(ctx);
      forgetPublishQuestion(ctx);
      askGuard(ctx, op === "guardInstall" ? "install" : "remove", "guard");
      ctx.refresh();
      return;
    case "guardRepair":
      // No question first: it rewrites only the tool's own check script, and nothing is added that was not there.
      forgetMergeQuestion(ctx);
      forgetPublishQuestion(ctx);
      await writeGuard(ctx, "guard_repair");
      return;
    case "mergeInstall":
    case "mergeRemove":
      // The merge control sits in the commit check's card ("guard"); its bar opens there.
      forgetGuardQuestion(ctx);
      forgetPublishQuestion(ctx);
      askMerge(ctx, op === "mergeInstall" ? "install" : "remove", "guard");
      ctx.refresh();
      return;
    case "gatesRun":
      await runGates(ctx);
      return;
    case "gatesAccept":
      askAccept(ctx, a.gate, "gates");
      ctx.refresh();
      return;
    case "gatesApprove":
      // An op is not a click: the inline Allow Changes of the Project Checks acts only through its one-click token.
      gatesApprovalByOp(ctx);
      return;
    case "publishInstall":
    case "publishRemove":
      forgetGuardQuestion(ctx);
      forgetMergeQuestion(ctx);
      askPublish(ctx, op === "publishInstall" ? "install" : "remove", "publish");
      ctx.refresh();
      return;
    case "publishStep":
      // The picker of the publish card: another step is read again before its button is offered.
      pickPublishStep(ctx, (args as { step?: unknown } | null)?.step);
      return;
    case "recheckReports":
      // The commit check's Check Again: a new read of the reports check, which holds the commit check's state.
      ctx.requestCheck("reports", "check again");
      ctx.refresh();
      return;
    case "approveProject":
      // An op is not a click: the inline Allow Changes acts only through its one-click token (confirm()).
      approvalByOp(ctx);
      return;
    case "openLanguages":
      // The read-only Git choices line: they are set on Setup > Languages (UI plan 4.3a, the Git card).
      // Every part there is a closed section, so the request names the button's own; the Git line names none.
      ctx.open?.("languages", { section: (args as { section?: string } | null)?.section || "git" });
      ctx.refresh();
      return;
  }
  // Fix: a read-only project took Commit, Undo, Push and Remove Git Lock. Git is not the tool's to change there; the
  // redraw shows the read-only card, so a click from an older screen is not silent.
  if (approvalState(ctx) === "read_only" && ["commit", "undo", "push", "removeLock", "tick"].includes(op)) {
    ctx.refresh();
    return;
  }
  // Every other op needs Git and a read of it; without them the tab already says why.
  if (!folder || !git || !data || data.state !== "ok") {
    ctx.memory[NOTE] = { code: "stale" } satisfies FinishNote;
    ctx.refresh();
    return;
  }
  const { translation, history } = filesOf(ctx, data);
  const listed = new Map([...translation, ...history].map((f) => [f.path, f]));
  switch (op) {
    case "tick": {
      // Only a listed file can be ticked; anything else is not this tab's to commit.
      if (typeof a.path === "string" && listed.has(a.path) && typeof a.on === "boolean") {
        ctx.memory[TICKS] = { ...ticks(ctx), [a.path]: a.on };
      }
      ctx.refresh();
      return;
    }
    case "diff": {
      const file = typeof a.path === "string" ? listed.get(a.path) : undefined;
      if (!file) {
        ctx.memory[NOTE] = { code: "stale" } satisfies FinishNote;
        ctx.refresh();
        return;
      }
      const opened = await git.openChange(joinPath(folder, file.path), file.change);
      // A diff that opened is its own outcome; only a failure needs a line.
      ctx.memory[NOTE] = opened ? null : { code: "diff_failed" } satisfies FinishNote;
      ctx.refresh();
      return;
    }
    case "commit": {
      const files = tickedFiles(ctx, data);
      const message = typeof a.message === "string" && a.message.trim() ? a.message.trim().slice(0, 2000)
        : defaultMessage(ctx.t, files, namesOf(dataOf(ctx.check<ProjectConfig>("projconf"))));
      // The screen names the files it showed; a list that changed since then is drawn again instead.
      const shown = Array.isArray(a.paths) ? a.paths.filter((p): p is string => typeof p === "string").sort() : null;
      if (!files.length || (shown && shown.join("\n") !== files.map((f) => f.path).sort().join("\n"))) {
        ctx.memory[NOTE] = { code: "stale" } satisfies FinishNote;
        ctx.refresh();
        return;
      }
      await busyDo(ctx, "commit", async () => {
        const minutes = commitLimitMinutes(ctx.kept, folder);
        try {
          const commit = commitFiles(git.run, folder, files, message, { timeoutMs: minutes * 60_000 });
          // Redraw with the commit's start time, so the card counts the time the checks take.
          ctx.refresh();
          const done = await commit;
          const last: LastCommit = { sha: done.sha, files: done.files, message, at: new Date().toISOString(), auto: false };
          ctx.kept?.set(keptKey("last", folder), last);
          // A manual commit settles a run the automatic commit was waiting on.
          ctx.kept?.set(keptKey("pending", folder), undefined);
          ctx.memory[TICKS] = {};
          return { code: "committed" };
        } catch (err) {
          // A slow check gets more time from now on (the card says so).
          if (err instanceof GitFailed && err.result?.reason === "timeout") {
            noteSlowCommit(ctx.kept, folder);
          }
          return commitNote(err, minutes);
        }
      });
      return;
    }
    case "commitStop": {
      // Stops a click's commit or the automatic one; none left to stop (it just ended) shows its result.
      stopCommit(folder);
      ctx.refresh();
      return;
    }
    case "removeLock": {
      await busyDo(ctx, "commit", async () => {
        // The path comes from git, never from the screen; a commit of this window keeps its own lock.
        const lock = committingSince(folder) ? null : await indexLock(git.run, folder);
        if (!lock) {
          return { code: "stale" };
        }
        // Fix: the lock of a Git still at work was deleted (Windows allows it for some programs).
        const running = await runningGit();
        // The look takes seconds: a commit of this window may have begun meanwhile, and the lock is then its own.
        if (committingSince(folder)) {
          return { code: "stale" };
        }
        if (running === null) {
          return { code: "lock_unknown" };
        }
        if (running.length) {
          return { code: "lock_busy", text: running.join(", ") };
        }
        try {
          fs.rmSync(lock);
        } catch {
          // Still held by a running program: the same note, with the same button.
          return { code: "commit_locked", text: lock };
        }
        // A refusal the lock caused is over; the run waits again for its commit.
        const key = keptKey("pending", folder);
        const pending = readPending(ctx.kept?.get(key));
        if (pending?.failed?.lock) {
          ctx.kept?.set(key, { ...pending, failed: undefined });
          // Fix: nothing tried that waiting commit again, although the card said it was queued. The automatic
          // commit tries when this check ends.
          ctx.requestCheck("projconf", "git lock removed");
        }
        return { code: "lock_removed" };
      });
      return;
    }
    case "undo": {
      const last = lastOf(ctx, data);
      if (!last) {
        ctx.memory[NOTE] = { code: "stale" } satisfies FinishNote;
        ctx.refresh();
        return;
      }
      await busyDo(ctx, "undo", async () => {
        try {
          const refused = await undoCommit(git.run, folder, last.sha, last.files);
          if (refused) {
            return { code: "undo_refused", why: refused };
          }
          // An automatic try may have made one commit per language: the next older one is now the newest, so it
          // becomes the commit Undo works on, instead of the record vanishing with commits still undoable.
          const [next, ...rest] = last.earlier ?? [];
          ctx.kept?.set(keptKey("last", folder), next
            ? { ...next, at: last.at, auto: last.auto, ...(rest.length ? { earlier: rest } : {}) } : undefined);
          return { code: "undone" };
        } catch (err) {
          return { code: "undo_failed", text: words(err) };
        }
      });
      return;
    }
    case "push": {
      const target = pushTarget(data);
      if (!target || !data.branch) {
        ctx.memory[NOTE] = { code: "stale" } satisfies FinishNote;
        ctx.refresh();
        return;
      }
      const branch = data.branch;
      await busyDo(ctx, "push", async () => {
        const last = lastOf(ctx, data);
        try {
          await pushBranch(git.run, folder, branch, target, target.setUpstream);
          if (last) {
            ctx.kept?.set(keptKey("last", folder), { ...last, push: { state: "pushed", at: new Date().toISOString() } });
          }
          return { code: "pushed", text: `${target.remote}/${target.branch}` };
        } catch (err) {
          if (last) {
            ctx.kept?.set(keptKey("last", folder), { ...last, push: { state: "failed", message: words(err), at: new Date().toISOString() } });
          }
          return { code: "push_failed", text: words(err) };
        }
      });
      return;
    }
    default:
      // An unknown op still redraws, so the click is never without an outcome.
      ctx.refresh();
  }
}

/** A project path joined to its folder with the folder's own separator (Windows or POSIX). */
function joinPath(folder: string, rel: string): string {
  const sep = folder.includes("\\") ? "\\" : "/";
  return folder.replace(/[\\/]+$/, "") + sep + rel.split("/").join(sep);
}

/**
 * The Git work of this tab is the project's own program, so it declares no hub control; the commit check is the
 * hub's (guard.v1, catalog_check --staged), moved here from Reports, with the inline Allow Changes of its refusal.
 * Check Before Every Publish is the same guard functions with --target publish (no rows of its own: a target
 * only narrows the command, as the inventory's rule for flags says).
 */
const controls: ControlSpec[] = [
  { fn: "catalog_check.staged", label: "Check Before Every Commit", gate: "write" },
  { fn: "guard.status", label: "Commit check status", gate: "auto" },
  { fn: "guard.install", label: "Check Before Every Commit", gate: "write" },
  { fn: "guard.remove", label: "Remove Commit Check", gate: "delete" },
  { fn: "guard.refresh", label: "Update the commit check on start", gate: "auto" },
  { fn: "projects.approve", label: "Allow Changes", gate: "write" },
  // Project Checks (gates.v1): Run Project Checks reads files only; a gate's fix action writes the tool's own folder
  // of the project and asks the project's approval like every write. Check Before Every Merge is the same guard
  // functions with --target merge (a target only narrows the command, so it has no rows of its own).
  { fn: "gates.run", label: "Run Project Checks", gate: "read" },
  { fn: "gates.accept", label: "Accept Current Counts", gate: "write" },
];

/**
 * Save one of the project's two Git choices (Setup > Languages' Git card). Only the two known keys and a real
 * boolean are kept; false when this window cannot save (no project or no store), so the caller can say so.
 * Turning the automatic commit off drops a run waiting for it, so nothing commits later by surprise.
 */
export function saveGitSetting(ctx: TabContext, key: unknown, on: unknown): boolean {
  const folder = ctx.project?.folder;
  const known = key === "commitAfterReview" || key === "pushAfterCommit" ? key : null;
  if (!known || typeof on !== "boolean" || !folder || !ctx.kept) {
    return false;
  }
  ctx.kept.set(keptKey("settings", folder), { ...settingsOf(ctx), [known]: on });
  if (known === "commitAfterReview" && !on) {
    ctx.kept.set(keptKey("pending", folder), undefined);
    // Steps after translation that waited for this Git step are released when a check ends
    // (afterRunAuto.checkDone); a fresh git read makes that happen now rather than at some later check.
    ctx.requestCheck("git", "automatic commit turned off");
  }
  return true;
}

/** The project's two Git choices and whether this window can save them, for Setup > Languages. */
export function gitSettingsOf(ctx: TabContext): FinishView["settings"] {
  return { ...settingsOf(ctx), canSave: !!ctx.kept && !!ctx.project };
}

export const controller: TabController = {
  id: "finish",
  section: "run",
  // The prerequisite first on every tab; projconf gives the translation file patterns and language names;
  // reports holds the commit check's state and preview; review says whether changes are allowed (Allow Changes).
  // The project check is left out on purpose: it takes seconds, and projconf gives the registered name.
  checks: ["prereq", "git", "projconf", "reports", "review"],
  controls,
  state,
  // Fix (UX redesign 7.1 and 7.2, "Commit 3"): the sidebar's Commit row and the tab strip showed no number, so the
  // translation files waiting for a commit were visible only inside the tab. The count is the changed translation
  // files (history files are the tool's bookkeeping, not what the user commits), null when Git cannot be read.
  count: (ctx) => {
    // No project or no Git: nothing can be counted, and no number may linger.
    if (!ctx.project || !ctx.git) {
      return null;
    }
    const { data } = gitOf(ctx);
    // A Git read that failed or found no repository has no files to count.
    if (!data || data.state !== "ok") {
      return null;
    }
    // Read-only: no commit is offered, so no number asks for one.
    return approvalState(ctx) === "read_only" ? null : filesOf(ctx, data).translation.length || null;
  },
  handle,
  /**
   * The Git clicks draw their result lines in their own cards with no run bar. The commit check runs the tool,
   * so its run bar, question and Allow Changes open in its card ("guard").
   */
  anchor: (op, args) => {
    if (op === "guardInstall" || op === "guardRemove" || op === "guardRepair" || op === "mergeInstall" || op === "mergeRemove" || op === "approveProject"
      || op === "recheckReports") {
      return "guard";
    }
    // The Project Checks fold's own clicks open their bar and run bar in that fold.
    if (op === "gatesRun" || op === "gatesAccept" || op === "gatesApprove") {
      return "gates";
    }
    // The publish card's own clicks open their bar and run bar in that card.
    if (op === "publishInstall" || op === "publishRemove" || op === "publishStep") {
      return "publish";
    }
    // `args` of a one-click is its key; the approval button's key starts with "approval".
    if (op === "oneClick" && args === GATES_APPROVAL_KEY) {
      return "gates";
    }
    return op === "oneClick" && typeof args === "string" && args.startsWith("approval") ? "guard" : null;
  },
  /** The commit check's confirmed change, or the inline Allow Changes of its refusal (a one-click token). */
  async confirm(_id, ctx) {
  // A confirmed answer can start more than one run; stepped() lets the run bar show each step.
  ctx = stepped(ctx);
    const data = ctx.confirmData() as GuardConfirm | GatesConfirm | null;
    // The Project Checks' Allow Changes and its confirmed accept come before the commit check's answers.
    if (data && data.kind === "gates_approve") {
      if (ctx.clicked) {
        await approveForGates(ctx, data.name, data.allow);
      } else {
        ctx.refresh();
      }
      return;
    }
    if (data && data.kind === "gates_accept") {
      await acceptGate(ctx, data.gate);
      return;
    }
    if (data && data.kind === "approve") {
      // Only a redeemed click changes the approval.
      if (ctx.clicked) {
        await approveForGuard(ctx, data.name, data.allow);
      } else {
        ctx.refresh();
      }
      return;
    }
    if (data && (data.kind === "guard_install" || data.kind === "guard_remove")) {
      await writeGuard(ctx, data.kind);
      return;
    }
    const mergeData = data as { kind?: unknown } | null;
    if (mergeData && (mergeData.kind === "merge_install" || mergeData.kind === "merge_remove")) {
      await writeMerge(ctx, mergeData.kind as MergePending);
      return;
    }
    const publishData = data as { kind?: unknown } | null;
    if (publishData && (publishData.kind === "publish_install" || publishData.kind === "publish_remove")) {
      await writePublish(ctx, publishData.kind as PublishPending);
      return;
    }
    // Cancel, or an answer this tab did not ask: both cards' questions are closed.
    forgetGuardQuestion(ctx);
    forgetPublishQuestion(ctx);
    forgetMergeQuestion(ctx);
    forgetGatesQuestion(ctx);
    ctx.refresh();
  },
};
