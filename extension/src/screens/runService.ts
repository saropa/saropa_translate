/*
 * The run service (contract C-C): every run of scripts/translate.py or scripts/build.py from a screen
 * goes through here, whether a click started it or the screen did by itself (marked `auto`).
 *
 * Rules it enforces:
 *   - the owner go-ahead reaches the child only when the request says ownerGo AND came from a confirm
 *     click (pageGate.childEnvFor), for that one child; every other child has it removed;
 *   - a clicked model run or project write joins the background helper's line (the Activity queue), so no screen
 *     has a lane of its own: a click while something runs is queued behind it, never refused; reads run at once
 *     beside anything;
 *   - without the helper (it could not start), this window's own project writes run one after another, and a second
 *     model run is refused with Show It (model_busy), since two models would share one graphics card;
 *   - writesProject pauses the file watch during the run and starts one project check at its end
 *     (plan 4A.4), so the run's own writes do not trigger a storm of checks;
 *   - no terminal, no output panel: the output goes to <project>\reports\<stamp>_saropa_translate.log
 *     (always, or only on failure as the request says) and the screen gets the summary and path;
 *   - progress lines (contract C-A) on stderr drive the run bar; stdout is kept whole for the JSON.
 *
 * stdout and stderr are kept apart, and stdin can be written: this service needs the JSON document
 * on stdout alone, and the key set path (W3-1) needs stdin.
 *
 * Pause and resume (owner bug "need pause+resume", plans/history/2026.12/2026.12.03/need_pause_resume.md): a real translation run (`run` without --dry-run,
 * or a Review redo, `redo run`: UX redesign W5) is started with `--pause-file <temp file>`. Pause creates that file; the tool then writes the answers it
 * already has, sends nothing more and ends with the `run_paused` cause. The run is kept as "paused" in
 * the extension's global state (deps.kept), so Resume works after an editor restart too; Resume runs the
 * same command again, which plans only the texts still left. The run bar also carries the measured speed
 * (texts and words over working time) so the screen can show words per minute and the expected end.
 *
 * Pause After This Language (a run over several languages): the same pause file, with PAUSE_AFTER_LANGUAGE
 * as its content. The tool finishes the language under way and pauses before the next one; the end, the
 * paused bar and Resume are the same as for Pause, and Resume goes on with the languages left.
 *
 * No vscode import: the spawn is injected, so the tests use a fake child.
 */
import { ChildProcess, spawn as nodeSpawn, SpawnOptions } from "child_process";
import * as fs from "fs";
import { tempDir } from "../rootProbe";
import * as path from "path";

import { CauseText, NOTHING_DONE_CODES, NOTICE_CODES, SUCCESS_ONLY_CODES, TALLY_CODE, causeText, cleanDetail, ended, pickCause } from "../causes";
import { CheckKind, Disposable } from "../checks/types";
import { LiveLog, LogHeader, openLiveLog, slug, writeLog } from "../logFile";
import { OwnerSignal, changesApproval, childEnvFor, isAutoAfterRun } from "../pageGate";
import { CAUSE_PREFIX, Cause, PROGRESS_ENV, PROGRESS_VALUE, ProgressStream, REFUSAL_PREFIX, Refusal, parseCauseLine, parseRefusalLine, percentOf,
  reasonLine } from "../progressLine";
import { TailBuffer } from "../tailBuffer";
import { Translate } from "../types";
import { reportError, safe, safeHandler } from "../errorReport";
import { HubCrash, crashFromValue, crashSentence } from "../hubCrash";
import { FIXTURE_ENV } from "./fixtures";
import { START_OLLAMA_ARGS } from "./ollamaStart";
import { NOTHING_WRITTEN, wroteNothing } from "./wroteNothing";
import { CHOOSE_TOOL_COMMAND, LanguageTally, PauseAt, RunFix, RunState, SectionId, TabId, isTabId, panelTab, sectionOf, sidebarRun } from "./protocol";
import type { KeptStore } from "./tab";

/**
 * Which languages' translation files a run that writes the project touches (RunRequest.writesLocales):
 *   string[]  exactly these languages; an empty list when the run writes no translation file (settings,
 *             the README, the known-problems list, the English source alone);
 *   "args"    a translation run naming its own: its --locale values, or every language without one;
 *   "all"     any language: the command itself decides (a fix whose files are known only to the tool).
 */
export type WritesLocales = readonly string[] | "args" | "all";

/** What every run request has, whether or not it writes the project. */
interface RunRequestBase {
  tab: TabId;
  /** The run bar's label ("Writing fixes to German"). */
  label: string;
  /**
   * Activity plan Step 7: a job this click adds goes to the front of the helper's line (Run Next), ahead of a
   * translation already waiting there: the model download a waiting translation needs. Never interrupts a running job.
   */
  queueFirst?: boolean;
  /**
   * Told the run's state as it starts and while it moves (at the run bar's own throttle): a card that draws its own
   * progress and Stop (Fix All) reads the run id and the text counts from here. Kept for a Resume in this window, not
   * in the stored paused record.
   */
  onState?: (state: Readonly<RunState>) => void;
  /**
   * What this step of a multi-step action handles (a file, a language, a project, a text), for the summary after
   * Stop (steps.ts). Not used by the run service itself.
   */
  item?: StepItem;
  /**
   * The tab draws a refused start's line itself, with the cause's button (UX redesign W6: Review's notice, Problems'
   * row line). The run service then puts nothing on the run bar for that refusal, so the line is not said twice.
   * A request with ownFix already draws its own cause, so it needs no flag.
   */
  ownRefusal?: boolean;
  /** "publish" is the maintainer release script; only its dry-run mode is offered on a screen. */
  script: "translate" | "build" | "publish";
  args: string[];
  /** The run needs the owner go-ahead (a model run). Handed on only together with `click`. */
  ownerGo?: boolean;
  /** Set by the host, true only for a run started from a confirm click. */
  click?: boolean;
  /**
   * The screen started this run by itself (a read-only preview, say); no one asked for a run. It is
   * shown like any other, but is not counted as a use by the rating request.
   */
  auto?: boolean;
  /**
   * The steps run ahead of a translation run (runBeforeSteps). They may write translation files, so rows and the
   * commit hold still count them, but their end is not a translation run's end.
   */
  beforeTranslation?: boolean;
  /**
   * One of the project's own steps, run from a screen whose writes are otherwise followed (Problems' Run Update).
   * Like the steps on Setup > Languages, its end starts neither the automatic commit nor the steps after translation.
   */
  projectStep?: boolean;
  /**
   * True for an answer that says there was nothing to do (run-auto with no step on). Such a run, when it ended well,
   * leaves no trace: the section's earlier run bar comes back (with its Run Again), and no log, project check or
   * notice follows. The screen asks the tool every time, so most of these asks must not look like work.
   */
  quietWhen?: (json: unknown) => boolean;
  /** Text written to the child's stdin, then closed. Never logged (a key may travel this way). */
  stdin?: string;
  log: "always" | "onFailure";
  /** What Try Again does for a failed automatic run; absent, the same request is started again. */
  retry?: () => Promise<void>;
  /** The card whose bar shows this run (RunState.anchor). The host fills it from the clicked op. */
  anchor?: string;
  /**
   * The tab shows this run's result in its own line, so the run bar shows the run only while it is
   * under way (the spinner) and steps aside once it ends. Without it a failure showed the same
   * sentence twice: in the run bar and in the tab's result line.
   */
  resultInTab?: boolean;
  /**
   * The tab's result card draws the cause's fix button itself. Without it, a run whose tab shows the
   * result (resultInTab) gets the button alone in the clicked card.
   */
  ownFix?: boolean;
  /**
   * The words for a progress line's item, when the tool names it by a code ("de" reads "German").
   * Absent: the item shows as the tool sent it.
   */
  itemName?: (item: string) => string;
  /**
   * The run's plain output lines are shown in its bar while it goes (RunState.output, the newest LIVE_OUTPUT_LINES).
   * For a command that streams another program's output on stderr (an after-translation step, UI plan 9.6: "its
   * output streams into its card"); other runs leave it off, since their stderr lines are notes for the log.
   */
  liveOutput?: boolean;
  /**
   * Files the command reads that a Resume needs again (W5: a Review redo's --select file). The run service owns
   * them from the start: it removes them when the run ends other than paused, and when a paused run is stopped
   * or replaced. A paused run keeps them, in its kept record too, so Resume finds them after a restart.
   */
  files?: string[];
}

/** Lines of a live-output run's newest output the bar shows (the whole output is in the log). */
export const LIVE_OUTPUT_LINES = 12;

/** A run that writes nothing into the project (a check, a preview, the tool's own data). */
interface ReadsOnly {
  writesProject?: false;
  writesLocales?: undefined;
}

/**
 * A run that writes into the project: the watch pauses and one project check follows. Fix (review): the
 * regional English command wrote translation files, but its language rows never said a run was on them,
 * because the languages were an optional extra a writing run could leave out. A write must now say which
 * translation files it touches (WritesLocales), so a new writing command cannot compile without it.
 */
interface WritesProject {
  writesProject: true;
  writesLocales: WritesLocales;
  /**
   * A run that writes several projects (Review with every project chosen): the languages it writes in each
   * project folder. When given, writing() marks only the open project's entry and ignores the project open
   * at the start (hardening: a folder change during such a run marked the wrong rows, or none of the new
   * project's). A project whose folder the screen could not find is left out rather than guessed.
   */
  writesIn?: readonly ProjectWrites[];
}

/** The languages a multi-project run writes in one project folder (WritesProject.writesIn). */
export interface ProjectWrites {
  folder: string;
  locales: string[];
}

/** One run request (contract C-C). */
export type RunRequest = RunRequestBase & (ReadsOnly | WritesProject);

/**
 * A request as a tab hands it over (the host fills in tab and click). Distributed over the union, so the
 * write declaration stays required: a plain Omit would merge both halves and make it optional again.
 */
export type RunInput = DistributiveOmit<RunRequest, "tab" | "click">;

/** Omit applied to each member of a union on its own (T is a bare type parameter, so it distributes). */
export type DistributiveOmit<T, K extends PropertyKey> = T extends unknown ? Omit<T, K> : never;

/**
 * Two folder paths name the same folder. Uses projectKey, the one spelling the paused runs are keyed by, so
 * the running-row marks (writing) and the paused-run lookup never disagree about which project a run is in
 * (the "\\?\" prefix, case and trailing separators all compare equal).
 */
function samePlace(a: string, b: string): boolean {
  return projectKey(a) === projectKey(b);
}

/** The distinct languages of some rows, for a write's declaration (RunRequest.writesLocales). */
export function localesOf(rows: readonly { locale: string }[]): string[] {
  return [...new Set(rows.map((r) => r.locale))];
}

/** The languages the live runs write now (RunService.writing); `all` when one run writes every language. */
export interface RunWriting {
  all: boolean;
  locales: string[];
}

/**
 * The languages whose translation files a request writes: "all" for a translation run that names none (or
 * a write declared "all"), the --locale values of one that does, the request's own list, or null for a run
 * that writes no translation file (a read, export, the language list, the known-problems list, a preview).
 */
export function writtenLocales(request: Pick<RunRequestBase, "script" | "args"> & { writesProject?: boolean;
  writesLocales?: WritesLocales }): string[] | "all" | null {
  const named = (): string[] | "all" => {
    const tags = request.args.filter((_, i) => request.args[i - 1] === "--locale");
    return tags.length ? tags : "all";
  };
  // A real translation run (no --dry-run) writes the languages it names, or every language without
  // --locale, whatever it declared: it is the one write a screen can never leave unmarked.
  // W5: a redo is pausable too, but names its texts in a --select file, not with --locale; its declared
  // languages (the chosen rows') are the true ones, so it falls through to the declaration below.
  if (isPausable(request) && !isRedoRun(request)) {
    return named();
  }
  // A run that reads only touches no translation file, even if a stray list came along.
  if (!request.writesProject || request.writesLocales === undefined) {
    return null;
  }
  if (request.writesLocales === "args") {
    return named();
  }
  if (request.writesLocales === "all") {
    return "all";
  }
  // An empty list is a write outside the translation files (settings, README, known problems).
  return request.writesLocales.length ? [...request.writesLocales] : null;
}

/** Why a run ended, or why it never started. "paused": the owner pressed Pause and the tool stopped cleanly. */
export type RunReason = "exit" | "spawn" | "timeout" | "cancel" | "busy" | "no_tool" | "disabled" | "paused";

/**
 * The fix beside "The Saropa Translate tool files are not on this PC.": Choose Tool Folder opens VS Code's folder
 * picker, and the extension checks the folder holds the tool before it keeps the choice (extension.ts
 * chooseRepoFolder). It only locates; the tool never installs or updates itself. Why it exists: that line had no way
 * to clear it (style guide 7.11), while the home and Translate cards already offered this exact button.
 */
export function toolFolderFix(t: (s: string) => string): RunFix {
  return { label: t("Choose Tool Folder…"), command: CHOOSE_TOOL_COMMAND };
}

/** What a run gave (contract C-C). */
export interface RunOutcome {
  ok: boolean;
  code: number | null;
  reason: RunReason;
  /** ISO time the child ended; absent for a start that was refused before any child. */
  endedAt?: string;
  /** stdout parsed as JSON, or null. */
  json: unknown;
  /** The log file written, or null. */
  log: string | null;
  /** A run that ended well and says it changed no translation file (wroteNothing.ts); absent otherwise. */
  wroteNothing?: boolean;
  /** One plain line for the run bar. */
  summary: string;
  /**
   * The button that clears a refused start, drawn beside the line (style guide 7.11: no warning without its fix). Set
   * for `no_tool` only (toolFolderFix); absent otherwise.
   */
  fix?: RunFix;
  /** The id of the run that ran (absent for a start that was refused): a stopped action's summary goes on its bar. */
  runId?: string;
  /**
   * On a failure, the tool's own last plain message line (progressLine.reasonLine), such as a refusal
   * that names its cause; empty when the run succeeded or printed none. A tab that shows its own
   * result uses it, so the person reads why and not only that the run did not finish.
   */
  message?: string;
  /** On a failure, why each model was not loaded; absent when the tool reported none. */
  refusals?: Refusal[];
  /**
   * Why the run failed, stopped early or wrote nothing, worded with its fix (causes.ts). Absent on a
   * clean run and on a refused start, whose summary already says both; except a start refused because another model
   * run goes (W6, model_busy), whose cause carries the Show It button the tab draws.
   */
  cause?: CauseText;
  /**
   * Every cause line the tool sent (stderr `saropa-cause:`), in order; absent when it sent none. For notices a tab
   * places itself, one per item: the files a run fixed before translating (`duplicates_fixed`), each on its language.
   */
  causes?: Cause[];
}

/**
 * A background helper job as the run service follows it: the fields of a status row (jobs.v2) read here. The helper
 * owns the job; the run service only waits for its end to give the screen that queued it the same outcome as before.
 */
export interface QueuedJob {
  state: string;
  log?: string | null;
  /** A failure's cause in words, as the helper recorded it. */
  cause?: string | null;
  /** Why the job is in this state ("canceled" for a person's Stop; a limit's code when the helper ended it). */
  reason?: string | null;
  updated_at?: string;
  /** Set by the host from the helper's status: who is ahead of a job that waits (see tellFollowers). */
  behind?: { project: string | null; ahead: number };
  /** The child runner's result (daemon/runner.py): exit code, causes, refusals, last lines, backup runs. */
  result?: Record<string, unknown> | null;
  /** The job's texts done so far (jobs.v2 progress), for a card that draws its own progress (onState). */
  progress?: { done: number; total: number } | null;
}

/** The background helper's states that end a job: the run service resolves its outcome on one of them. */
export const QUEUE_FINAL = new Set(["done", "failed", "stopped"]);

/** The job a translation or redo click puts in the helper's line (`jobs.queue_job`, Activity plan Step 5). */
export interface QueueSubmit {
  kind: QueueKind;
  script: RunRequest["script"];
  args: string[];
  label: string;
  /** The project as the run names it (its project argument). */
  project: string | null;
  locales: string[];
  /** Put it at the front of the line (Run Next): a model download a waiting translation needs (RunRequest.queueFirst). */
  first?: boolean;
  /**
   * Step 8: the job runs by the owner's own switch, not a click (the steps after translation): it is queued with the
   * schedule's go-ahead, so its child gets no owner go-ahead, as when it ran here.
   */
  byItself?: boolean;
}

/**
 * The one line (Activity plan Step 5): a translation run or redo a person clicks joins the background helper's queue
 * instead of running here, so it waits its turn behind other work and survives an editor reload. Absent (tests,
 * fixture mode, the report build): the run service runs it itself, as before.
 */
export interface RunQueue {
  /**
   * Put the job in the line (starting the helper when it is not running); a refusal comes back in words. *helperDown*
   * marks a helper that could not be started or reached: the run service then runs the job in this window instead.
   */
  submit(job: QueueSubmit): Promise<{ jobId: string } | { problem: string; helperDown?: boolean; fix?: RunFix }>;
  /** Call *each* with every new status row of the job, and resolve with its row once it ends (QUEUE_FINAL). */
  follow(jobId: string, each: (job: QueuedJob) => void): Promise<QueuedJob>;
  /** Stop the job (the card's Stop); its outcome still arrives through follow(). */
  stop(jobId: string): void;
}

/** The job kinds a screen's click puts in the helper's line (daemon/schema.py CHILD_KINDS). */
export type QueueKind = "translate" | "redo" | "compare" | "speed_test" | "trial" | "meaning_check" | "download_model"
  | "remove_model" | "install_engine" | "after_run" | "adapt" | "change";

/**
 * The helper job kind of a run a person clicks, or null for a run that stays in this window (Activity plan Steps 5 to
 * 7): a translation, a model preview or a redo; Compare Models; the speed test; a trial; the meaning check; a model
 * download (Ollama or llama.cpp), a model removal, and an engine install, update or program move. Regional English
 * adapted by the model is not a job kind of the plan and keeps running here, as do the quick actions (counts, starting
 * Ollama, moving model files, settings).
 */
export function queueKind(request: Pick<RunRequest, "script" | "args">): QueueKind | null {
  if (request.script !== "translate") {
    return null;
  }
  const [command, action, step] = request.args;
  // Step 8: the project's steps after translation, run by themselves after a run that wrote (afterRunAuto.ts).
  if (command === "after_run" && step === "run-auto") {
    return "after_run";
  }
  // Step 7: downloads, removals and installs, each a fixed command (they load no model, so isModelRun leaves them out).
  if ((command === "engines" && action === "pull") || (command === "llamacpp" && action === "download")) {
    return "download_model";
  }
  if (command === "engines" && action === "remove") {
    return "remove_model";
  }
  if ((command === "engines" && action === "ollama" && (step === "install" || step === "update"))
    || (command === "llamacpp" && action === "install") || (command === "engines" && action === "ollama-move")) {
    return "install_engine";
  }
  if (!isModelRun(request)) {
    return null;
  }
  // Regional texts adapted by the model: a model run like any other, so it waits its turn in the line.
  if (command === "variants") {
    return "adapt";
  }
  if (isRedoRun(request)) {
    return "redo";
  }
  if (isPausable(request)) {
    return "translate";
  }
  switch (request.args[0]) {
    case "bench_run":
      return "compare";
    case "bench_speed":
      return "speed_test";
    case "try":
      // "Try {count} Texts": the helper lists it as a trial (sample work that writes nothing, stop only).
      return "trial";
    case "engines":
      // Both model runs of "engines" (trial, check-model) are listed as a trial: the daemon has no kind of its own for
      // the install checks, and a trial is the closest (a model loaded for sample work).
      return "trial";
    case "semantic_check":
      return "meaning_check";
    default:
      return null;
  }
}

/** The helper's bounds on a job's command (daemon/schema.py MAX_ARGS, MAX_ARG). */
const MAX_JOB_ARGS = 200;
const MAX_JOB_ARG = 4096;

/**
 * True when *request* writes the project's files and can travel as a helper job ("change"): every such run joins the
 * Activity queue, so it never writes beside a job that is writing. A command too long for a job record, or one that
 * reads a secret from stdin, stays in this window (writes there still take turns, spawnInTurn).
 */
export function isQueuedWrite(request: Pick<RunRequest, "script" | "args" | "writesProject" | "stdin">): boolean {
  // Only the tool's own command line runs as a job; a --dry-run writes nothing.
  return request.script === "translate" && !!request.writesProject && !request.args.includes("--dry-run")
    && (request.stdin === undefined || itemsFromStdin(request) >= 0)
    && request.args.length <= MAX_JOB_ARGS && request.args.every((a) => a.length <= MAX_JOB_ARG);
}

/**
 * Fix (review): a translation run also writes the rule-made region files (cause rules_written), in languages its own
 * arguments do not name. They join what the run wrote, so the automatic commit takes those files as well.
 */
function addRuleLocales(state: RunState, causes: readonly Cause[]): void {
  const facts = causes.find((c) => c.code === "rules_written")?.facts;
  if (!facts || typeof facts.locales !== "string" || !facts.locales) {
    return;
  }
  // Files were written, so the steps after translation and the commit must not be told the run wrote nothing.
  delete state.wroteNothing;
  // "all" already covers them.
  if (Array.isArray(state.wrote)) {
    state.wrote = [...new Set([...state.wrote, ...facts.locales.split(",")])];
  }
}

/**
 * The place of the "-" in `--items -` (a picked list sent on stdin), or -1. A job has no stdin, so for the queue
 * that list is written to a file the job reads instead (queuedArgs).
 */
function itemsFromStdin(request: Pick<RunRequest, "args">): number {
  const at = request.args.indexOf("--items");
  return at >= 0 && request.args[at + 1] === "-" ? at + 1 : -1;
}

/** The project a queued run names, as the helper lists it: a run's or redo's project argument, else its --project. */
export function projectOfArgs(kind: QueueKind, args: readonly string[]): string | null {
  // Fix (review): queued file changes name their project by position (`variants <name>`, `levels <action> <name>`,
  // `keyscan remove <name>`), so their Activity rows, and the jobs waiting behind them, named no project.
  const at2 = args[0] === "levels" || (args[0] === "keyscan" && args[1] === "remove");
  const named = kind === "redo" ? args[2] : kind === "translate" || kind === "after_run" || args[0] === "try" ? args[1]
    : (kind === "change" || kind === "adapt") && args[0] === "variants" ? args[1] : kind === "change" && at2 ? args[2] : undefined;
  const found = named !== undefined ? (named && !named.startsWith("-") ? named : null)
    : (() => { const at = args.indexOf("--project"); return at >= 0 && at + 1 < args.length ? args[at + 1] : null; })();
  // Fix: the steps before and after translation name the project by its FOLDER (`after_run <folder> run-auto`), and
  // that path went to the helper as scope.project, which accepts only a registry name or null; the helper refused
  // the job with a raw validator string. A value that is not shaped like a registry name (a path, say) is sent as
  // null (tool-wide), which the helper accepts; the command still carries the folder, so the run is unchanged.
  // Same shape as schema.py _NAME.
  return found && REGISTRY_NAME.test(found) ? found : null;
}

/**
 * The owner signal a run carries (pageGate.OwnerSignal policy): "click" when a person started it (startedByPerson), "opt-in"
 * for the steps the owner set to run by themselves (`after_run run-auto`), else "none". A run with no signal (a screen's
 * own read-only preview or count, `auto`) keeps the environment it inherited: it never needs the guard, and an agent
 * marker surviving there is expected.
 */
export function ownerSignalOf(request: Pick<RunRequest, "click" | "ownerGo" | "auto" | "beforeTranslation" | "script" | "args">): OwnerSignal {
  if (startedByPerson(request)) {
    return "click";
  }
  return request.script === "translate" && isAutoAfterRun(request.args) ? "opt-in" : "none";
}

/**
 * True when a person started the run: a confirmed click, a model run's go-ahead, or the steps before translation (run
 * by the Translate click). A screen's own read-only preview or check (`auto`) is not one. Only such a run raises the
 * failure toast.
 */
export function startedByPerson(request: Pick<RunRequest, "click" | "ownerGo" | "auto" | "beforeTranslation">): boolean {
  return !!(request.click || request.ownerGo || request.beforeTranslation) && (!request.auto || !!request.beforeTranslation);
}

/** The shape of a registry project name (the helper's schema.py `_NAME`): never a path. */
const REGISTRY_NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$/;

/** The --locale values of a command line, in order (the languages a queued run names). */
export function localesOfArgs(args: readonly string[]): string[] {
  const out: string[] = [];
  args.forEach((a, i) => {
    // Both spellings: "--locale de" and "--locale=de".
    if (a === "--locale" && i + 1 < args.length) {
      out.push(args[i + 1]);
    } else if (a.startsWith("--locale=")) {
      out.push(a.slice("--locale=".length));
    } else if (a === "--locales" && i + 1 < args.length) {
      // The meaning check names its languages as one comma list.
      out.push(...args[i + 1].split(",").filter(Boolean));
    }
  });
  return out;
}

/** What the run service needs from the extension. */
export interface RunServiceDeps {
  t: Translate;
  repo(): string | null;
  /** The checkout for build.py runs (paths.buildCheckout); absent means repo(). */
  buildRepo?(): string | null;
  python(): string[];
  /** Where a tab's logs go (logFile.logRoot): the project, or the tool's own folder. */
  logRoot(tab: string): string;
  env(): Record<string, string | undefined>;
  now(): Date;
  suspendWatch(): Disposable;
  requestCheck(kind: CheckKind, reason: string): void;
  /** The run bar of a screen changed. */
  onChange(section: SectionId, run: RunState): void;
  spawn?: (file: string, args: string[], options: SpawnOptions) => ChildProcess;
  /**
   * Write a whole log at the end and return its path. Tests inject it to see what a log holds; when it is given the run
   * is logged at its end in the old one-file way. Absent (the real extension): the run's log is opened live when the
   * child starts (openLog), so a run that hangs or crashes still leaves everything it printed.
   */
  writeLog?: (root: string, text: string, now: Date, env: Record<string, string | undefined>) => string;
  /** Open the live log of a run (logFile.openLiveLog by default); used when writeLog is not injected. */
  openLog?: (root: string, header: LogHeader, now: Date, env: Record<string, string | undefined>, extra: (text: string) => string) => LiveLog;
  /**
   * Every line a run prints, for the extension's output channel (owner: "No output window"). Absent in tests. The
   * screen still never shows the raw output; this is the person's own window onto it.
   */
  output?(line: string): void;
  /** True in fixture mode: every start is refused, because screenshots must never run anything. */
  disabled?: () => boolean;
  /**
   * Longest a run may take before it is stopped. Absent (the default) means no limit: a run ends
   * when its child ends or the user clicks Stop. A fixed limit stopped model runs (translate, redo,
   * benchmark, pull) that legitimately take hours, so only a caller that wants one passes it.
   */
  timeoutMs?: number;
  /** A fresh run id. */
  newId(): string;
  /**
   * Where paused translation runs are kept across editor restarts (the extension's global state). Absent
   * in tests that do not need it: a paused run is then kept in memory only.
   */
  kept?: KeptStore;
  /** The open project's folder, so a paused run is offered only in the project it belongs to. */
  project?(): string | null;
  /** The folder for the pause request files (tempDir() by default). */
  pauseDir?(): string;
  /**
   * True while the background helper translates the open project (UX redesign W6). A model run started here would
   * load a second model on the same graphics card for the same files, so it is refused. Absent (tests, fixture
   * mode): the helper is never in the way. The helper's own jobs are never stopped or refused from here.
   */
  helperTranslating?(): boolean;
  /** The background helper's line (Activity plan Step 5); absent: translation runs and redos run here. */
  queue?: RunQueue;
  /**
   * Told once per window when the helper could not be started or reached and a clicked run ran in this window
   * instead (usability fix 2026-12-13); the text says so in plain words.
   */
  fallbackNotice?(text: string): void;
}

/**
 * A paused translation run as kept in deps.kept (plain JSON). Everything Resume needs to run the same
 * command again and to go on counting where the paused part stopped.
 */
export interface PausedRun {
  /**
   * 2: args are the run's args as first started, so resumeArgs subtracts the total done from the limit
   * first asked for. 1: saved by an earlier version, whose args may already hold a cut --limit;
   * readPaused turns it into a 2 (migratePaused).
   */
  v: 1 | 2;
  id: string;
  tab: TabId;
  label: string;
  /** The command's own args, without the pause file (each part gets a new one). */
  args: string[];
  ownerGo: boolean;
  writesProject: boolean;
  log: "always" | "onFailure";
  anchor?: string;
  /** The project folder open when it paused; null when none was known. */
  project: string | null;
  /** Texts finished and in all, over every part so far; words of the finished texts. */
  done: number;
  total: number;
  words: number;
  speed?: { texts: number; words: number; ms: number };
  /** Working time of every part so far (paused time never counts). */
  activeMs: number;
  pausedAt: string;
  /**
   * The languages the run declared it writes, for a run whose args do not name them (a redo, W5). Absent: the
   * args' own --locale values, or every language (a translation run).
   */
  locales?: string[];
  /** The files the command reads that Resume needs again (RunRequest.files); removed when the run ends for good. */
  files?: string[];
  /** W7: texts finished per language over every part so far (RunState.perLocale), so the panel counts on after Resume. */
  perLocale?: Record<string, { done: number; at: string }>;
  /** Texts written, held and failed per language over every part so far (RunState.tally), so the finish counts them all. */
  tally?: Record<string, LanguageTally>;
  /** W7: the backup run id of every part so far (RunState.parts), so Undo This Run also takes back the paused parts. */
  parts?: string[];
  /** True when closing the editor cut the run off, not a click on Pause; taken off once the person was told (takeCutOff). */
  cutOff?: true;
}

/** Remove files a run owned (RunRequest.files); one already gone or held open is left to the system's temp cleanup. */
function removeFiles(files: readonly string[] | undefined): void {
  for (const file of files ?? []) {
    try {
      fs.rmSync(file, { force: true });
    } catch {
      // Held open by a virus scanner, say: harmless, each run's file has its own name.
    }
  }
}

/**
 * The pause file's content for Pause After This Language. The tool (scripts/.shared/hub/cli/run.py,
 * PAUSE_AFTER_LANGUAGE) reads the same word; any other content pauses at once.
 */
export const PAUSE_AFTER_LANGUAGE = "after-language";
/** The pause file's content for the plain Pause. */
const PAUSE_NOW = "pause";

/** The kept-store key of the paused runs (one per screen section and project). */
export const PAUSED_KEY = "runs.paused";

/**
 * The key of one paused run: its screen section and its project folder. Fix (review): paused runs were kept
 * one per screen section, so pausing a run in a second project replaced the first project's paused run and
 * its Resume for good. Each project now keeps its own. The folder part is projectKey's, so one folder
 * written two ways is one key; a record with no known project gets its own empty part (it shows in every
 * project).
 */
export function pausedKey(section: SectionId, project: string | null | undefined, platform: NodeJS.Platform = process.platform): string {
  return `${section}|${projectKey(project, platform)}`;
}

/**
 * One spelling of a project folder, so a paused run is never missed because the folder was written another
 * way (owner-approved hardening). The host, a kept record from an older version and a run's own record may
 * each spell it differently: with either separator, a trailing separator, ".." segments, another letter
 * case, or the long-path prefix. No full drive path is written in these comments: they ship in the
 * compiled file, and the package check refuses any file that holds one.
 * - Separators, "." and ".." segments and trailing separators are normalized (the root keeps its own).
 * - Windows: the long-path prefix "\\?\" is dropped and the whole path lowercased, since Windows folder
 *   names ignore case.
 * - A relative folder is resolved against the working folder (none is expected; the host passes absolute
 *   folders), so it still gets one spelling.
 * Links and substituted drives are not followed: that would need the disk, and a folder that is gone must
 * still find its paused run. "" for no project.
 */
export function projectKey(project: string | null | undefined, platform: NodeJS.Platform = process.platform): string {
  const raw = (project || "").trim();
  // No known project: the empty part every project shows (see pausedKey).
  if (!raw) {
    return "";
  }
  const win = platform === "win32";
  const p = win ? path.win32 : path.posix;
  // The long-path forms, "\\?\<drive>:\x" and "\\?\UNC\server\share", are the same folders as
  // "<drive>:\x" and "\\server\share".
  const plain = win ? raw.replace(/^[\\/]{2}\?[\\/]UNC[\\/]/i, "\\\\").replace(/^[\\/]{2}\?[\\/]/, "") : raw;
  // resolve() normalizes separators and dot segments and drops a trailing separator (but not the root's).
  const folder = p.resolve(plain);
  return win ? folder.toLowerCase() : folder;
}
/** No speed (and so no expected end) is shown before this many texts and this much working time. */
export const MIN_SPEED_TEXTS = 3;
export const MIN_SPEED_MS = 10_000;

/**
 * True for a real translation run: the `run` command (or its alias `translate`) without --dry-run, or a Review
 * redo (`redo run`). Only those take --pause-file; a preview or any other command has nothing to pause.
 * W5 (UX redesign, B6): a redo loads a model and translates thousands of texts, but was not counted here, so
 * it showed no words a minute, no expected end and no Pause; `redo run` now takes the same pause file.
 */
export function isPausable(request: Pick<RunRequest, "script" | "args">): boolean {
  return request.script === "translate" && (((request.args[0] === "run" || request.args[0] === "translate")
    && !request.args.includes("--dry-run")) || isRedoRun(request));
}

/**
 * True for a run that loads a model (UX redesign W6, B7): only one goes at a time in this window, whatever screen
 * starts it. A fixed list by command, like asksTypedYes, so a new model command is added here on purpose:
 *   run / translate without --dry-run  a translation (Translate, Translate Again, Retranslate) or a model --preview;
 *   redo run                           a Review redo, and a regional Translate Again;
 *   variants --adapt                   regional texts adapted by the model;
 *   bench_run, bench_speed             Compare Models and its speed test;
 *   engines trial                      a new model tried on sample texts;
 *   engines check-model                the install checks of one downloaded model (queued as a "trial" job);
 *   try                                a few texts in every language, nothing saved;
 *   semantic_check                     the meaning check (an embedding model).
 * Not model runs: downloads, removals and starting Ollama (no model does work), previews that count only (--dry-run).
 */
export function isModelRun(request: Pick<RunRequest, "script" | "args">): boolean {
  if (request.script !== "translate") {
    return false;
  }
  const [command, action] = request.args;
  // Only options before "--" count: after it, a value such as a text id may look like an option.
  const end = request.args.indexOf("--");
  const options = end < 0 ? request.args : request.args.slice(0, end);
  switch (command) {
    case "run":
    case "translate":
      return !options.includes("--dry-run");
    case "redo":
      return action === "run";
    case "variants":
      return options.includes("--adapt");
    case "bench_run":
    case "bench_speed":
      // Fix: the request count of Compare (and Preview Requests, and the speed test's preview) is `bench_run --dry-run`,
      // which contacts nothing and loads no model, yet it was counted as a model run. Any model run anywhere in the window
      // (or the helper translating this project) then refused the count with "a translation is running", so Compare
      // could not even reach its question. Only a run without --dry-run loads a model, as for run and translate above.
      return !options.includes("--dry-run");
    case "semantic_check":
    case "try":
      return true;
    case "engines":
      // Check This Model (Setup > Engine > Model checks) loads the model like a trial does, so it is one model run too.
      return action === "trial" || action === "check-model";
    default:
      return false;
  }
}

/** True for a Review redo (`redo run`): a model run whose texts come from a --select file, not --locale. */
export function isRedoRun(request: Pick<RunRequest, "script" | "args">): boolean {
  return request.script === "translate" && request.args[0] === "redo" && request.args[1] === "run";
}

/**
 * The args of a resumed run. Only --limit changes: a paused "first 50 texts" run that did 20 goes on with
 * the 30 left, so Resume never translates more than the person asked for. Everything else plans only what
 * is still left by itself (finished texts are no longer missing).
 */
export function resumeArgs(args: readonly string[], done: number): string[] {
  const out = [...args];
  const limit = limitOf(out);
  // Only a run asked for a number of texts has a limit to carry on.
  if (limit !== null) {
    // Fix (hardening): the floor was 1, so a run whose limit was already used up still sent one more text,
    // past what the person asked for. 0 now means nothing is left (resume() ends the run without a child).
    out[out.indexOf("--limit") + 1] = String(Math.max(0, limit - done));
  }
  return out;
}

/**
 * The --limit number in *args*, or null when there is none (or it is not a positive whole number). A
 * --limit with a number after it is the only form the screens send (translate.ts runArgs).
 */
export function limitOf(args: readonly string[]): number | null {
  const at = args.indexOf("--limit");
  // No --limit, or one with nothing after it: the run has no limit to count down.
  if (at < 0 || at + 1 >= args.length) {
    return null;
  }
  const limit = Number(args[at + 1]);
  return Number.isInteger(limit) && limit > 0 ? limit : null;
}

/**
 * A paused record from an earlier version (v 1) as a current one (v 2: args as first started).
 *
 * Fix (owner-approved hardening): an earlier version saved a resumed run's args with --limit already cut,
 * while its done count covers every part, so Resume would subtract the first part twice. Which v 1 records
 * were cut cannot be read from the args. Their total can: a run's total is the texts done before this part
 * plus the texts this part planned, so for a limited run it is the limit first asked for (or what was
 * left, when fewer were). The texts left are then total - done, never more than the args' own limit. When
 * no total was counted, args limit - done is used: exact for an uncut record and fewer than asked for a
 * cut one, so Resume never goes past the limit first asked for. The args get the limit that makes
 * resumeArgs give exactly that (done + left).
 */
export function migratePaused(rec: PausedRun): PausedRun {
  // Current records already hold the first args.
  if (rec.v === 2) {
    return rec;
  }
  const args = [...rec.args];
  const limit = limitOf(args);
  // A run with no limit plans only what is still left by itself: nothing to correct.
  if (limit !== null) {
    const left = rec.total > 0 ? Math.min(limit, Math.max(0, rec.total - rec.done)) : Math.max(0, limit - rec.done);
    args[args.indexOf("--limit") + 1] = String(rec.done + left);
  }
  return { ...rec, v: 2, args };
}

/** A kept value read back as a PausedRun, or null when it is not one (an old or damaged entry is dropped). */
export function readPaused(value: unknown): PausedRun | null {
  const r = value as Partial<PausedRun> | null;
  const num = (x: unknown) => typeof x === "number" && Number.isFinite(x) && x >= 0;
  // v 1 is still read: migratePaused below corrects its limit.
  if (!r || typeof r !== "object" || (r.v !== 1 && r.v !== 2) || typeof r.id !== "string" || !isTabId(r.tab) || typeof r.label !== "string"
    || !Array.isArray(r.args) || !r.args.every((a) => typeof a === "string") || !num(r.done) || !num(r.total)
    || !num(r.words) || !num(r.activeMs) || typeof r.pausedAt !== "string") {
    return null;
  }
  // The W5 fields are optional, but when present they must be lists of text: a damaged one is dropped whole.
  const texts = (x: unknown) => x === undefined || (Array.isArray(x) && x.every((v) => typeof v === "string"));
  if (!texts(r.locales) || !texts(r.files) || !texts(r.parts)) {
    return null;
  }
  // W7: a damaged per-language count is dropped alone (the panel then counts from Resume on); the run still resumes.
  if (r.perLocale !== undefined && !validPerLocale(r.perLocale)) {
    delete (r as Partial<PausedRun>).perLocale;
  }
  // Likewise the per-language outcome counts: a damaged one is dropped alone (the finish then counts the later parts).
  if (r.tally !== undefined && !validTally(r.tally)) {
    delete (r as Partial<PausedRun>).tally;
  }
  // Only a real translation run is ever resumed from a kept entry, whatever the entry says.
  if (!isPausable({ script: "translate", args: r.args })) {
    return null;
  }
  // Every record leaves here as a v 2, so Resume and the store only ever see first-started args.
  return migratePaused(r as PausedRun);
}

/** True for a per-language count as RunState.perLocale holds it: a code to a whole count and an ISO time. */
function validPerLocale(value: unknown): value is Record<string, { done: number; at: string }> {
  return !!value && typeof value === "object" && !Array.isArray(value) && Object.values(value as Record<string, unknown>).every((v) => {
    const e = v as { done?: unknown; at?: unknown } | null;
    return !!e && typeof e.done === "number" && Number.isFinite(e.done) && e.done >= 0 && typeof e.at === "string";
  });
}

/** True for outcome counts as RunState.tally holds them: a code to three whole, non-negative counts. */
function validTally(value: unknown): value is Record<string, LanguageTally> {
  const count = (x: unknown) => typeof x === "number" && Number.isInteger(x) && x >= 0;
  return !!value && typeof value === "object" && !Array.isArray(value) && Object.values(value as Record<string, unknown>).every((v) => {
    const e = v as Partial<LanguageTally> | null;
    return !!e && count(e.written) && count(e.held) && count(e.failed);
  });
}

/**
 * The per-language counts of every part so far plus this part's run_tally lines (TALLY_CODE), as a new object; the
 * base is never changed. A line without a language code is skipped, and a count that is missing or not a whole
 * non-negative number counts as 0, so a damaged line cannot make a total wrong by more than its own part.
 * Undefined when neither has any language, so a run that reported nothing keeps no empty record.
 */
export function addTally(base: Readonly<Record<string, LanguageTally>> | undefined,
                         causes: readonly Cause[]): Record<string, LanguageTally> | undefined {
  const out: Record<string, LanguageTally> = {};
  // Copies, so the paused record's object is never changed under it.
  for (const [locale, t] of Object.entries(base ?? {})) {
    out[locale] = { ...t };
  }
  const count = (x: unknown) => (typeof x === "number" && Number.isInteger(x) && x >= 0 ? x : 0);
  for (const c of causes) {
    const locale = c.facts.locale;
    // Only this code carries counts; a line without its language cannot be placed.
    if (c.code !== TALLY_CODE || typeof locale !== "string" || !locale) {
      continue;
    }
    const was = out[locale] ?? { written: 0, held: 0, failed: 0 };
    out[locale] = { written: was.written + count(c.facts.written), held: was.held + count(c.facts.held),
      failed: was.failed + count(c.facts.failed) };
  }
  return Object.keys(out).length ? out : undefined;
}

/**
 * Two per-language counts added together (earlier parts plus this part's live counts), as a new object; undefined
 * when neither has a language. Used while a part runs, when its counts come one progress line at a time.
 */
export function mergeTally(a: Readonly<Record<string, LanguageTally>> | undefined,
                           b: Readonly<Record<string, LanguageTally>> | undefined): Record<string, LanguageTally> | undefined {
  // b as run_tally-shaped lines, so the adding and its checks live in addTally alone.
  return addTally(a, Object.entries(b ?? {}).map(([locale, c]) => ({ code: TALLY_CODE, facts: { locale, ...c } })));
}

/**
 * What Undo This Run of an ended translation run or redo restores (RunService.undoPlan, UX redesign W7): which command
 * takes it back, the project argument the run was given, every part's backup run id (newest first, so a later part is
 * taken back before an earlier one), and the languages whose files that writes back.
 */
export interface UndoPlan {
  kind: "run" | "redo";
  project: string;
  parts: string[];
  locales: string[] | "all";
}

/** Set for every child this window runs itself: the command never joins the helper's line (daemon/cli_queue.py). */
export const NO_QUEUE_ENV = "SAROPA_TRANSLATE_NO_QUEUE";

/** Progress updates sent at most this often; phase changes are always sent. */
const PROGRESS_EVERY_MS = 100;
/** The Python file each run script names (RunRequest.script). */
const SCRIPT_FILES: Record<RunRequest["script"], string> = { translate: "translate.py", build: "build.py", publish: "publish.py" };

/** Output kept per stream; the newest part wins when a run prints more. */
const MAX_KEEP = 20_000_000;

/** One run in memory. */
interface Live {
  state: RunState;
  section: SectionId;
  cancel(): void;
  log: string | null;
  /** The run changes a project's write approval (`projects approve|revoke`; pageGate.changesApproval). */
  approval?: boolean;
  /** The file whose creation asks the tool to pause (pausable runs only). */
  pauseFile?: string;
  /** Pause was pressed for this run. */
  pauseAsked?: boolean;  // Ever pressed for this run, also when Keep Going took it back: the tool may already have read it.
  /** Where the pause still asked stops: "now", or "language" (Pause After This Language); unset after Keep Going. */
  pauseAt?: PauseAt;
  /** The request, kept so a run under way when the editor closes can be kept as paused. */
  request?: RunRequest;
  /** Set once the run is paused: what Resume needs. */
  paused?: PausedRun;
  /** The run is `engines ollama start`. */
  ollamaStart?: boolean;
  /** The bar a queued run replaced, put back when it ends with nothing to do (endQueued). */
  shownBefore?: { id: string; run: Live };
  /**
   * The args as the person first started the run, before any Resume cut its --limit. Fix (review): the
   * paused record used the resumed part's args, whose --limit was already reduced, while its done count
   * covers every part, so a second Resume subtracted the first part twice (--limit 50: 20 done, resume
   * with 30; 10 more done, the second resume got --limit 1 instead of 20).
   */
  firstArgs?: string[];
  /**
   * The project folder open when the run started (a resumed run: its paused record's). Fix (review): the
   * paused record took the project open when the run ended, so switching projects during a run filed the
   * paused run under the wrong project, where it could replace that project's own paused run.
   * writing() also counts the run's languages only while this project is open (null: the host cannot say).
   */
  project?: string | null;
}

/** Stop a child and, on Windows, everything it started. */
export function killTree(child: ChildProcess, spawn: RunServiceDeps["spawn"]): void {
  if (process.platform === "win32" && child.pid) {
    try {
      // taskkill is part of Windows; a failure to start it falls back to the plain kill.
      (spawn ?? nodeSpawn)("taskkill", ["/pid", String(child.pid), "/T", "/F"], { windowsHide: true }).on("error", safeHandler("run taskkill error", () => child.kill(),
        { quiet: true, severity: "warning" }));
      return;
    } catch {
      // Fall through to the plain kill.
    }
  }
  child.kill();
}

/**
 * One item of a multi-step action (steps.ts): `id` tells items apart (a full path, a row id, a call number), `name`
 * is what the summary after Stop shows. Two items may share a name; they are still counted apart.
 */
export interface StepItem {
  id: string;
  name: string;
}

/**
 * Cut chunks of a stream into whole lines for `each` (the output channel takes lines, a child sends arbitrary chunks).
 * A partial line waits for its end; a very long one is passed on in pieces so nothing is held without bound.
 */
export function lineSplitter(each: (line: string) => void): (chunk: string) => void {
  let partial = "";
  return (chunk) => {
    const parts = (partial + chunk).split(/\r?\n/);
    partial = parts.pop() ?? "";
    if (partial.length > 8192) {
      parts.push(partial);
      partial = "";
    }
    // Blank lines carry nothing in the channel.
    parts.filter((line) => line.trim()).forEach(each);
  };
}

/** Parse stdout as one JSON document; the last line is tried too, for a child that prints a note first. */
export function parseJson(stdout: string): unknown {
  const text = stdout.trim();
  if (!text) {
    return null;
  }
  try {
    return JSON.parse(text);
  } catch {
    const last = text.split("\n").pop() || "";
    try {
      return JSON.parse(last);
    } catch {
      return null;
    }
  }
}

/** The command's own summary sentence from its JSON result; "" when it gave none. */
function ownSummary(json: unknown): string {
  const summary = json && typeof json === "object" ? (json as { summary?: unknown }).summary : undefined;
  return typeof summary === "string" ? summary : "";
}

/** True for the command that starts the Ollama server (ollamaStart.ts START_OLLAMA_ARGS). */
function isOllamaStart(request: RunRequest): boolean {
  return request.script === "translate" && START_OLLAMA_ARGS.every((arg, i) => request.args[i] === arg);
}

/**
 * The line shown when a run is refused because the window is in sample-data mode (fixtures.ts). UI rule 7.11: a warning
 * needs its fix. This mode has no in-app switch: the environment variable is read once when the editor starts, so no
 * button or setting can clear it from inside the window. The fix is therefore one plain sentence saying what to do and
 * where (close this window, start the editor without the variable). One function keeps the Review notice, the paused
 * bar and the run bar on the same words.
 */
export function sampleModeText(t: Translate): string {
  return t("Runs are off because this window shows sample data. Close the window and open the editor again without {name} in its environment.",
    { name: FIXTURE_ENV });
}

export class RunService {
  private readonly live = new Map<string, Live>();
  /** The newest run of each screen, kept after it ends so the summary stays on the run bar. */
  private readonly latest = new Map<SectionId, string>();
  /** Per screen, the failure of a click made while another run held the bar. */
  private readonly clicks = new Map<SectionId, RunState>();
  /** The requests of failed automatic runs, by run id, kept for their Try Again. */
  private readonly retries = new Map<string, RunRequest>();
  /** The paused translation runs waiting for Resume, by pausedKey (screen and project; also kept in deps.kept). */
  private readonly paused = new Map<string, Live>();
  /** True once this window told the person that a run fell back from the helper to this window. */
  private fellBack = false;
  /** Per screen section, the end of the newest project write of this window: the next one waits for it. */
  private readonly writeTails = new Map<SectionId, Promise<unknown>>();

  constructor(private readonly deps: RunServiceDeps) {
    this.loadPaused();
  }

  /**
   * Replace a stopped run's "Stopped." with its action's summary (steps.ts: what was done, what was not, and the
   * next step). The bar is shown even when its tab draws the run's result itself (inTab), since the summary
   * replaces the tab's own stop line. False when the run is gone or did not end stopped.
   */
  stopNote(runId: string, note: string): boolean {
    const run = this.live.get(runId);
    if (!run || run.state.phase !== "stopped") {
      return false;
    }
    run.state.summary = note;
    delete run.state.inTab;
    this.deps.onChange(run.section, { ...run.state });
    return true;
  }

  /** The run bar of a screen: the running or last finished run, or null. */
  state(section: SectionId): RunState | null {
    const id = this.latest.get(section);
    return id ? this.live.get(id)?.state || null : null;
  }

  /**
   * The paused run of a screen, or null. Kept apart from state(): the paused bar waits for Resume while
   * other runs on the same screen come and go, so neither hides the other.
   */
  pausedState(section: SectionId): RunState | null {
    return this.pausedOf(section)?.state || null;
  }

  /** The paused run of a screen, when it belongs to the open project (another project's waits unseen). */
  private pausedOf(section: SectionId): Live | null {
    const key = this.openPausedKey(section);
    return key === null ? null : this.paused.get(key) ?? null;
  }

  /**
   * The paused-map key of the run this screen shows, or null when none waits. The open project's own record
   * comes first; a record made with no known project shows everywhere rather than never. A host that cannot
   * name the open project sees the screen's only paused run, and none when several projects have one (it
   * cannot tell which belongs here).
   */
  private openPausedKey(section: SectionId): string | null {
    const open = this.deps.project?.() ?? null;
    if (open) {
      const own = pausedKey(section, open);
      if (this.paused.has(own)) {
        return own;
      }
      const loose = pausedKey(section, null);
      return this.paused.has(loose) ? loose : null;
    }
    const mine = [...this.paused.entries()].filter(([, run]) => run.section === section).map(([key]) => key);
    // Only one candidate can be shown without guessing.
    return mine.length === 1 ? mine[0] : null;
  }

  /** The paused-map key of a paused record. */
  private keyOf(rec: PausedRun): string {
    return pausedKey(sectionOf(rec.tab), rec.project);
  }

  /**
   * Ask a running translation run to pause. `at` "now" (Pause): the tool finishes the texts already sent,
   * writes them and ends. `at` "language" (Pause After This Language): it finishes the language under way
   * and ends before the next one starts. Either end turns the bar to "paused". True when the request was made.
   * Pause after Pause After This Language is allowed (it stops sooner); the reverse is not (already stopping).
   */
  pause(runId: string, at: PauseAt = "now"): boolean {
    const run = this.live.get(runId);
    // No such run, or one no longer running: its bar already moved on (a phase change clears the click).
    if (!run || run.state.phase !== "running") {
      return false;
    }
    // A run in the helper's line is paused on Activity, through the helper (Activity plan Step 5).
    if (run.state.jobId) {
      return this.pauseRefused(run);
    }
    // A running run that cannot pause (no pause file): a stale click, answered so the bar redraws.
    if (!run.pauseFile) {
      return this.pauseRefused(run);
    }
    // Already asked to pause at least as soon as this asks: nothing more to do.
    if (run.pauseAt && (run.pauseAt === "now" || at === "language")) {
      return this.pauseRefused(run);
    }
    // Pause After This Language only where another language follows (the tool's own count); the run bar
    // and the command hide or refuse it otherwise, so a stale click on the last language changes nothing.
    if (at === "language" && !((run.state.languages ?? 0) > 1)) {
      return this.pauseRefused(run);
    }
    // Fix: the file was written in place, so the tool could read it while still empty (an empty file is
    // the plain pause) and stop at once on a Pause After This Language click. The word goes into a side
    // file first and is renamed into place, so the tool sees either no file or the whole word.
    const pending = `${run.pauseFile}.tmp`;
    try {
      fs.writeFileSync(pending, `${at === "language" ? PAUSE_AFTER_LANGUAGE : PAUSE_NOW}\n`);
      fs.renameSync(pending, run.pauseFile);
    } catch {
      // The file could not be made: the run goes on. The side file is removed so it is not left behind.
      try {
        fs.rmSync(pending, { force: true });
      } catch {
        // A temp file that cannot be removed now is harmless: each run uses its own name.
      }
      return this.pauseRefused(run);
    }
    run.pauseAsked = true;
    run.pauseAt = at;
    // One signal per state: "pausing" (stops after the texts already sent) replaces "after this language".
    if (at === "now") {
      run.state.pausing = true;
      delete run.state.pauseAfterLanguage;
    } else {
      run.state.pauseAfterLanguage = true;
    }
    this.deps.onChange(run.section, { ...run.state });
    return true;
  }

  /**
   * Keep Going: take back Pause After This Language while the run is still on the language under way. The
   * pause file is renamed aside, then removed: a rename is atomic, so the tool reads either the whole word or
   * no file, never a half-removed one. True when the request was taken back.
   *
   * Race: the tool may have read the word at a language's end just before the file went. Its pause then
   * still happens, and the run ends as paused with Resume, because pauseAsked stays set (finish() reads it).
   * A plain Pause cannot be taken back (it stops after the texts already sent, too soon to undo).
   */
  keepGoing(runId: string): boolean {
    const run = this.live.get(runId);
    // Gone or no longer running: an ended or paused run already shows its own bar (Resume on the paused one).
    if (!run || run.state.phase !== "running") {
      return false;
    }
    // Only a pending Pause After This Language can be taken back; anything else is a stale click.
    if (run.pauseAt !== "language" || !run.pauseFile) {
      return this.pauseRefused(run);
    }
    const aside = `${run.pauseFile}.cancel`;
    try {
      fs.renameSync(run.pauseFile, aside);
    } catch (err) {
      // Already gone (nothing else removes it while the run goes, but a person may): the request is gone too.
      if ((err as NodeJS.ErrnoException).code !== "ENOENT") {
        return this.pauseRefused(run);
      }
    }
    try {
      fs.rmSync(aside, { force: true });
    } catch {
      // The renamed file is no pause file: left over, it changes nothing; the run's end tries again.
    }
    delete run.pauseAt;
    delete run.state.pauseAfterLanguage;
    this.deps.onChange(run.section, { ...run.state });
    return true;
  }

  /**
   * Answer a refused Pause on a run that still exists. Fix: a refused or failed click sent nothing back, so
   * the run bar kept the "Pausing..." it drew on click, with the speed and end hidden, until the run ended.
   * The refusal count rises and the state goes out at once, so the bar drops its click-time guess.
   */
  private pauseRefused(run: Live): false {
    run.state.pauseRefused = (run.state.pauseRefused ?? 0) + 1;
    this.deps.onChange(run.section, { ...run.state });
    return false;
  }

  /**
   * Resume a paused run: the same command again, counting on from where it paused. The Resume click is the
   * owner's go-ahead for the run the owner already confirmed (the paused job is the owner's own job), so
   * the go-ahead is handed on as for the first click. Never rejects; a refused start leaves the run paused
   * with the reason on its bar.
   */
  resume(runId: string): Promise<RunOutcome> {
    const t = this.deps.t;
    const entry = [...this.paused.entries()].find(([, run]) => run.state.id === runId);
    const refuse = (reason: RunReason, summary: string): Promise<RunOutcome> =>
      Promise.resolve({ ok: false, code: null, reason, json: null, log: null, summary });
    if (!entry || !entry[1].paused) {
      return refuse("busy", t("This run is no longer paused."));
    }
    const [key, run] = entry;
    const section = run.section;
    const rec = run.paused!;
    // The refusal is said on the paused bar itself, beside the Resume button that was pressed.
    // `fix` (W6): the button that goes with the line, drawn beside it on the paused bar; any other refusal has none,
    // so an older refusal's button never stays beside a newer line.
    const keep = (reason: RunReason, summary: string, fix?: RunFix): Promise<RunOutcome> => {
      run.state.notice = summary;
      run.state.noticeSeq = (run.state.noticeSeq || 0) + 1;
      if (fix) {
        run.state.noticeFix = fix;
      } else {
        delete run.state.noticeFix;
      }
      this.deps.onChange(section, { ...run.state });
      return refuse(reason, summary);
    };
    if (this.deps.disabled?.()) {
      return keep("disabled", sampleModeText(t));
    }
    // W6: a paused run is always a model run (readPaused), and Resume starts it again, so it waits like any start
    // while another model run goes. Checked before the screen's own busy rule, so the line names the real cause.
    const other = this.modelBusy();
    if (other) {
      const text = causeText(t, other, rec.tab);
      return keep("busy", `${text.line} ${text.fix}`, text.action);
    }
    const repo = this.deps.repo();
    if (!repo) {
      // The paused bar gets the Choose Tool Folder button beside the line, so the refusal can be cleared in place.
      return keep("no_tool", t("The Saropa Translate tool files are not on this PC."), toolFolderFix(t));
    }
    this.dropPaused(key);
    const args = resumeArgs(rec.args, rec.done);
    // Every text the run was asked for is already done (an old record's limit, migratePaused): starting a
    // child would translate past the limit, so the run ends here as done, with that said on its bar.
    if (limitOf(rec.args) !== null && limitOf(args) === null) {
      const now = this.deps.now().toISOString();
      const state: RunState = { ...run.state, phase: "done", endedAt: now,
        summary: t("Every text this run was asked for is done.") };
      delete state.pausable;
      this.live.set(runId, { ...run, state, paused: undefined });
      this.latest.set(section, runId);
      this.forgetOld(section, runId);
      // The run ended for good here, so the files it kept for Resume go too.
      removeFiles(rec.files);
      this.deps.onChange(section, { ...state });
      return Promise.resolve({ ok: true, code: 0, reason: "exit", json: null, log: null, summary: state.summary! });
    }
    // A kept run is always a real translation run (readPaused), so it writes the languages its args name; a redo
    // (W5) the languages it declared at its start, since its args name texts by a --select file instead.
    const writes: ReadsOnly | WritesProject = rec.writesProject ? { writesProject: true, writesLocales: rec.locales ?? "args" } : {};
    const request: RunRequest = { tab: rec.tab, label: rec.label, script: "translate", args,
      ownerGo: rec.ownerGo, click: true, ...writes, log: rec.log,
      ...(rec.anchor ? { anchor: rec.anchor } : {}), ...(rec.files?.length ? { files: rec.files } : {}),
      // A card that follows the run (Fix All) hears the resumed part too, so its Undo takes in what it writes.
      // Only the run paused in this window still holds it; one kept across a restart has no card left to tell.
      ...(run.request?.onState ? { onState: run.request.onState } : {}) };
    // With the helper's line, Resume is a model run like any other click: it joins the queue, behind what is ahead.
    const kind = this.deps.queue ? queueKind(request) : null;
    if (kind && request.ownerGo) {
      return this.queueRun(request, section, this.deps.queue!, kind, rec, run.state.noticeSeq || 0);
    }
    // The paused bar's notice count goes along, so a restored bar after a failed start counts past it.
    return this.spawnRun(request, section, repo, rec, run.state.noticeSeq || 0);
  }

  /** Forget one paused run (by pausedKey), in memory and in the kept store. */
  private dropPaused(key: string): void {
    if (this.paused.delete(key)) {
      this.savePaused();
    }
  }

  /** Keep a paused run under its own screen and project, in memory and in the kept store. */
  private keepPaused(run: Live): void {
    this.paused.set(this.keyOf(run.paused!), run);
    this.savePaused();
  }

  /** Write every paused run to the kept store (one entry per screen section and project). */
  private savePaused(): void {
    if (!this.deps.kept) {
      return;
    }
    const all: Record<string, PausedRun> = {};
    for (const [key, run] of this.paused) {
      if (run.paused) {
        all[key] = run.paused;
      }
    }
    // An empty map removes the key, so nothing is left behind once every run is resumed or stopped.
    this.deps.kept.set(PAUSED_KEY, Object.keys(all).length ? all : undefined);
  }

  /** Read the paused runs kept by an earlier session, so Resume works after an editor restart. */
  private loadPaused(): void {
    const all = this.deps.kept?.get(PAUSED_KEY);
    if (!all || typeof all !== "object") {
      return;
    }
    // The key is worked out again from each record, so a store written one entry per section (before
    // paused runs were kept per project), or under a folder spelled another way, loads into the same places.
    let rekeyed = false;
    for (const [stored, value] of Object.entries(all as Record<string, unknown>)) {
      const rec = readPaused(value);
      // A damaged or foreign entry is skipped; the rest still load.
      if (!rec) {
        continue;
      }
      const key = this.keyOf(rec);
      // A v 1 record read back as v 2 (readPaused) is written back too, so its corrected limit is kept.
      rekeyed = rekeyed || key !== stored || (value as { v?: unknown }).v !== rec.v;
      const held = this.paused.get(key)?.paused;
      // Two old records for one folder spelled two ways: the later pause is the one to resume, whatever
      // order the store lists them in. Fix (hardening): the last one listed used to win.
      if (held && Date.parse(held.pausedAt) >= Date.parse(rec.pausedAt)) {
        continue;
      }
      this.paused.set(key, this.pausedLive(rec));
    }
    // Records saved under old keys are written back under the current ones, so the store has one spelling.
    if (rekeyed) {
      this.savePaused();
    }
  }

  /** The in-memory run of a kept paused record: phase "paused", its counts and its working time. */
  private pausedLive(rec: PausedRun): Live {
    // startedAt and endedAt are the same moment, so the elapsed time is exactly the kept working time.
    const state: RunState = { id: rec.id, tab: rec.tab, label: rec.label, phase: "paused", startedAt: rec.pausedAt,
      endedAt: rec.pausedAt, done: rec.done, total: rec.total, percent: percentOf(rec), words: rec.words,
      priorMs: rec.activeMs, pausable: true, ...(rec.speed ? { speed: rec.speed } : {}), ...(rec.anchor ? { anchor: rec.anchor } : {}),
      // W7: the panel's per-language counts and the parts Undo This Run restores carry over the pause.
      ...(rec.perLocale ? { perLocale: rec.perLocale } : {}), ...(rec.parts?.length ? { parts: [...rec.parts] } : {}),
      // The earlier parts' written, held and failed counts, so the finish after Resume counts every part.
      ...(rec.tally ? { tally: rec.tally } : {}) };
    return { state, section: sectionOf(rec.tab), log: null, cancel: () => undefined, paused: rec, project: rec.project };
  }

  /** The paused record of a run that just paused (or was under way when the editor closed). */
  private pausedRecord(run: Live, request: RunRequest, endedAt: Date): PausedRun {
    const s = run.state;
    const activeMs = (s.priorMs || 0) + Math.max(0, endedAt.getTime() - Date.parse(s.startedAt));
    // The first part's args, so resumeArgs always subtracts the total done from the limit first asked for.
    return { v: 2, id: s.id, tab: s.tab, label: s.label, args: run.firstArgs ?? request.args, ownerGo: !!request.ownerGo,
      writesProject: !!request.writesProject, log: request.log, ...(request.anchor ? { anchor: request.anchor } : {}),
      // The project the run started in (Live.project); the open one only for a Live made without it.
      project: run.project !== undefined ? run.project : this.deps.project?.() ?? null, done: s.done || 0, total: s.total || 0, words: s.words || 0,
      ...(s.speed ? { speed: s.speed } : {}), activeMs, pausedAt: endedAt.toISOString(),
      // W5: a redo's declared languages (its args name none) and its --select file, both needed by Resume.
      ...(request.writesProject && Array.isArray(request.writesLocales) && isRedoRun(request) ? { locales: [...request.writesLocales] } : {}),
      ...(request.files?.length ? { files: [...request.files] } : {}),
      // W7: per-language counts and every part's backup run, so the panel and Undo This Run survive a restart.
      ...(s.perLocale ? { perLocale: { ...s.perLocale } } : {}), ...(s.parts?.length ? { parts: [...s.parts] } : {}),
      // Every part's outcome counts so far, kept across a restart like the per-language progress above.
      ...(s.tally ? { tally: addTally(s.tally, []) } : {}) };
  }

  /**
   * The languages whose translation files the runs under way write now in the open project, across every
   * screen. A paused run
   * writes nothing until it resumes, so only running runs count; a resumed run counts again (its request
   * comes from the same args).
   */
  writing(): RunWriting {
    const locales = new Set<string>();
    let all = false;
    const open = this.deps.project?.() ?? null;
    for (const run of this.live.values()) {
      // Ended, stopped and paused runs write nothing; a run without its request (a report) is no run.
      if (run.state.phase !== "running" || !run.request) {
        continue;
      }
      // A run over several projects says per folder what it writes: only the open project's languages
      // count, whichever project was open when it started. With no open project known, every entry counts.
      const writesIn = run.request.writesProject ? run.request.writesIn : undefined;
      if (writesIn) {
        writesIn.filter((w) => !open || samePlace(w.folder, open)).forEach((w) => w.locales.forEach((l) => locales.add(l)));
        continue;
      }
      // Fix: every run counted, so a run in another project (started before the folder changed) marked
      // this project's rows as running. Unknown on either side counts, rather than hiding a real write.
      if (run.project && open && !samePlace(run.project, open)) {
        continue;
      }
      const written = writtenLocales(run.request);
      if (written === "all") {
        all = true;
      } else {
        written?.forEach((l) => locales.add(l));
      }
    }
    // Sorted, so the same set always gives the same JSON (the host compares it to skip needless redraws).
    return { all, locales: [...locales].sort() };
  }

  /** True while a screen has a run under way. */
  busy(section: SectionId): boolean {
    return this.state(section)?.phase === "running";
  }

  /**
   * Stop a run by id. True when there was a running one, or a paused one: Stop on a paused run ends it for
   * good (the texts already written stay; only the waiting Resume goes away).
   */
  stop(runId: string): boolean {
    const held = [...this.paused.entries()].find(([, run]) => run.state.id === runId);
    if (held) {
      const [key, run] = held;
      const section = run.section;
      this.dropPaused(key);
      // Stopped for good: no Resume will read the files it kept (W5, a redo's --select file).
      removeFiles(run.paused?.files);
      // Fix (review): a preview (not pausable) may be running on the same screen beside the paused bar.
      // Pointing the run bar at the stopped paused run hid that preview's bar and Stop button and made
      // busy() false, so a second child could start next to it. The paused bar going away is then the
      // outcome of the click; the running run keeps the run bar.
      if (this.busy(section)) {
        // Fix (review): the redraw used to send the stopped paused run's own state, which every listener
        // of run changes (end notices, the day journal) read as that run ending. The running run's state
        // is sent instead: the screen redraws without the paused bar, and nothing reads an end.
        this.deps.onChange(section, { ...this.state(section)! });
        return true;
      }
      const now = this.deps.now().toISOString();
      // Shown as an ended run so the bar says "Stopped." once and then steps aside like any other stop.
      const state: RunState = { ...run.state, phase: "stopped", endedAt: now, summary: this.deps.t("Stopped.") };
      delete state.pausable;
      this.live.set(runId, { ...run, state, paused: undefined });
      this.latest.set(section, runId);
      this.forgetOld(section, runId);
      this.deps.onChange(section, { ...state });
      return true;
    }
    const run = this.live.get(runId);
    if (!run || run.state.phase !== "running") {
      return false;
    }
    run.cancel();
    return true;
  }

  /** The line of a click that failed while a run held the bar, or null. */
  clickLine(section: SectionId): RunState | null {
    return this.clicks.get(section) ?? null;
  }

  /** True while a failed automatic run can be started again. */
  canRetry(runId: string): boolean {
    return this.retries.has(runId);
  }

  /** Try Again of a failed automatic run: its line or bar goes and the same work is started once more. */
  retry(runId: string): void {
    const request = this.retries.get(runId);
    // A second click, or one for a run already tried again: nothing to do.
    if (!request) {
      return;
    }
    this.retries.delete(runId);
    const section = sectionOf(request.tab);
    if (this.clicks.get(section)?.id === runId) {
      this.clicks.delete(section);
    }
    // The failed bar goes first, so a new run with nothing to do does not put it back.
    if (this.latest.get(section) === runId) {
      this.latest.delete(section);
      this.live.delete(runId);
    }
    void (request.retry ? request.retry() : this.start(request));
  }

  /** A newer click takes the old click's line away. True when there was one. */
  clearClickLine(section: SectionId): boolean {
    return this.clicks.delete(section);
  }

  /** The log file of a run, or null (the screen sends the run id; it never sends a path). */
  logOf(runId: string): string | null {
    return this.live.get(runId)?.log || null;
  }

  /**
   * Put a failure on a screen's run bar without a child: an op that threw, or a click refused before
   * anything ran. Every click must end in a visible outcome (global rule: no silent async).
   */
  report(tab: TabId, label: string, summary: string, anchor?: string | null, fix?: RunFix): RunState {
    const section = sectionOf(tab);
    const now = this.deps.now().toISOString();
    const id = this.deps.newId();
    // notice: a line about a click, not a job. Fix: it was listed in Activity as a Failed row named after the click
    // ("Open"); Activity skips notices, while the bar still draws it in the clicked card.
    const state: RunState = { id, tab, label, phase: "failed", startedAt: now, endedAt: now, summary, reported: true };
    // A click that threw is still reported in the card of the control that was clicked.
    if (anchor) {
      state.anchor = anchor;
    }
    // The button that clears the refusal (W6: Show It), drawn on the bar beside the line.
    if (fix) {
      state.fix = fix;
    }
    // A running run keeps the bar. Bug: the second click's failure was then dropped, so it is now kept beside the run
    // and drawn in the clicked card (clickLine).
    if (this.busy(section)) {
      this.clicks.set(section, state);
      const running = this.state(section)!;
      this.deps.onChange(section, { ...running });
      return running;
    }
    this.clicks.delete(section);
    this.live.set(id, { state, section, log: null, cancel: () => undefined });
    this.latest.set(section, id);
    this.forgetOld(section, id);
    this.deps.onChange(section, { ...state });
    return state;
  }

  /**
   * Say on a screen's run bar that a click without a child finished (Save Diagnostics): its line and its button. False
   * while a run holds the bar; the caller's notification then says it alone.
   */
  reportDone(tab: TabId, label: string, summary: string, fix: RunFix): boolean {
    const section = sectionOf(tab);
    if (this.busy(section)) {
      return false;
    }
    const now = this.deps.now().toISOString();
    const id = this.deps.newId();
    // auto: no run a person started, so no notice, rating count or "ended between two checks" note follows it.
    const state: RunState = { id, tab, label, phase: "done", startedAt: now, endedAt: now, summary, reported: true, auto: true, fix };
    this.clicks.delete(section);
    this.live.set(id, { state, section, log: null, cancel: () => undefined });
    this.latest.set(section, id);
    this.forgetOld(section, id);
    this.deps.onChange(section, { ...state });
    return true;
  }

  /** The state of every run this window still knows, paused ones included. */
  knownRuns(): RunState[] {
    return [...new Map([...this.live.values(), ...this.paused.values()].map((run) => [run.state.id, run.state])).values()];
  }

  /** Every run this window still knows (running, ended, paused), its request and log, for Save Diagnostics. */
  diagnostics(): Record<string, unknown> {
    return { runs: [...this.live.values()], paused: Object.fromEntries(this.paused), failed_clicks: Object.fromEntries(this.clicks),
      newest_per_screen: Object.fromEntries(this.latest), retries: Object.fromEntries(this.retries) };
  }

  /**
   * Stop every run (deactivation). A translation run under way is kept as paused first: its finished texts
   * are already written, so the next session can Resume it instead of starting over.
   */
  dispose(): void {
    let kept = false;
    for (const run of this.live.values()) {
      // A run in the helper's line goes on without this window (Activity plan 5.5): nothing to keep or stop here.
      if (run.state.phase === "running" && !run.state.jobId) {
        if (run.pauseFile && run.request) {
          run.paused = { ...this.pausedRecord(run, run.request, this.deps.now()), cutOff: true };
          this.paused.set(this.keyOf(run.paused), run);
          kept = true;
        }
        run.cancel();
      }
    }
    if (kept) {
      this.savePaused();
    }
  }

  /**
   * The open project's runs that closing the editor cut off and nobody was told about; each is given once, also across
   * sessions. A run the person paused is never one of them, and another project's waits until that project is open.
   */
  takeCutOff(): PausedRun[] {
    const open = this.deps.project?.() ?? null;
    const found = [...this.paused.values()].map((run) => run.paused)
      .filter((rec): rec is PausedRun => !!rec?.cutOff && (!rec.project || (!!open && samePlace(rec.project, open))));
    for (const rec of found) {
      delete rec.cutOff;
    }
    // Saved at once, so a second restart does not say it again.
    if (found.length) {
      this.savePaused();
    }
    return found;
  }

  /** Start one run. Never rejects; a refused start resolves with its reason. */
  start(request: RunRequest): Promise<RunOutcome> {
    const t = this.deps.t;
    const section = sectionOf(request.tab);
    const refuse = (reason: RunReason, summary: string): Promise<RunOutcome> =>
      Promise.resolve({ ok: false, code: null, reason, json: null, log: null, summary });
    if (this.deps.disabled?.()) {
      return refuse("disabled", sampleModeText(t));
    }
    // Activity plan Step 5: a translation or redo a person clicked joins the helper's line, which runs one job at a
    // time, so the helper's own work is not in its way. A model run of this window that has not moved to the line yet
    // (Compare Models, the meaning check) still is: the helper cannot see it.
    const queue = this.deps.queue;
    // A click's go-ahead queues its job; the steps after translation, set by the owner to run by themselves, join the
    // line with no go-ahead (QueueSubmit.byItself). Anything else without a click stays a quick action here.
    const found = queue ? queueKind(request) : null;
    // Every other run that writes the project's files joins the same line as a "change" job (no go-ahead, no model).
    const kind: QueueKind | null = found && (request.ownerGo || found === "after_run") ? found
      : queue && isQueuedWrite(request) ? "change" : null;
    const queued = kind !== null;
    // UX redesign W6 (B7, owner decision D7): two models must never share the graphics card. A queued run waits its
    // turn; only a model run that cannot join the line (no helper) is refused, with Show It to the one in the way.
    const local = this.modelRunning();
    const other = !isModelRun(request) ? null : queued ? (local && !this.live.get(local.id)?.state.jobId
      ? { code: "model_busy", facts: {} } : null) : this.modelBusy();
    if (other) {
      return this.refuseModel(request, other);
    }
    // Owner ruling: no screen has a run lane of its own. A second click is never refused for the screen being busy:
    // writes and model runs are ordered by the Activity queue, and reads run beside anything.
    // Fix (review): two screens (Overview and Translate) could each start an approval change at the
    // same moment, two processes writing the tool's project list. One approval change runs at a time
    // across all screens; the second is refused with a line its tab shows (no silent click).
    if (this.approvalRunning(request)) {
      return refuse("busy", t("A change to a project's approval is already under way on another screen. Wait for it to end, then try again."));
    }
    // Fix (review): every screen now offers Start Ollama, so two screens could each send the start command
    // at once. The second is refused, and says so on its own run bar since its screen shows no run.
    if (isOllamaStart(request) && [...this.live.values()].some((run) => run.ollamaStart && run.state.phase === "running")) {
      const line = t("Ollama is already being started from another screen. Wait for it to end.");
      this.report(request.tab, request.label, line, request.anchor);
      return refuse("busy", line);
    }
    if (queued) {
      return this.queueRun(request, section, queue!, kind!);
    }
    // build.py and publish.py need a checkout; the bundled tool has no tests, extension sources or git history.
    const isBuild = request.script === "build" || request.script === "publish";
    const repo = isBuild && this.deps.buildRepo ? this.deps.buildRepo() : this.deps.repo();
    if (!repo) {
      // The outcome carries the fix so the screen that shows the line draws the button beside it (7.11). A build needs a
      // checkout, which the same folder picker finds (it accepts a checkout or the tool folder).
      const line = isBuild ? t("Open your saropa_translate checkout to run this.")
        : t("The Saropa Translate tool files are not on this PC.");
      return refuse("no_tool", line).then((o) => ({ ...o, fix: toolFolderFix(t) }));
    }
    return this.spawnInTurn(request, section, repo);
  }

  /**
   * Run in this window, a project write waiting for the screen's earlier one. Only reached for writes when there is
   * no helper line (it could not start): two writes must still not touch the files at once, so the second waits and
   * its card says it was added to the queue, instead of being refused.
   */
  private spawnInTurn(request: RunRequest, section: SectionId, repo: string): Promise<RunOutcome> {
    // A read never waits and nothing waits for it.
    if (!request.writesProject) {
      return this.spawnRun(request, section, repo);
    }
    const tail = this.writeTails.get(section);
    const forget = (done: Promise<unknown>): void => {
      // Only the newest write clears the slot; a later one already chained onto it.
      if (this.writeTails.get(section) === done) {
        this.writeTails.delete(section);
      }
    };
    // Nothing writes now: start at once, in this turn, as before.
    if (!tail) {
      const run = this.spawnRun(request, section, repo);
      const done: Promise<unknown> = run.then(() => forget(done), () => forget(done));
      this.writeTails.set(section, done);
      return run;
    }
    const id = this.deps.newId();
    const state: RunState = { id, tab: request.tab, label: request.label, phase: "running",
      startedAt: this.deps.now().toISOString(), waiting: true, ...(request.anchor ? { anchor: request.anchor } : {}) };
    let stopped = false;
    const shownId = this.latest.get(section);
    const shown = shownId ? this.live.get(shownId) : undefined;
    const waiting: Live = { state, section, log: null, request, cancel: () => { stopped = true; },
      ...(shown && shownId ? { shownBefore: { id: shownId, run: shown } } : {}) };
    this.live.set(id, waiting);
    // An automatic write that waits leaves the running run's Stop where it is; Activity lists this one.
    if (!(request.auto && this.keepsBar(section))) {
      this.latest.set(section, id);
      this.forgetOld(section, id);
    }
    this.deps.onChange(section, { ...state });
    const run = tail.then((): Promise<RunOutcome> => {
      this.live.delete(id);
      // Stopped while it waited: nothing was started, so nothing was written.
      if (stopped) {
        state.phase = "stopped";
        state.endedAt = this.deps.now().toISOString();
        state.summary = this.deps.t("Stopped.");
        delete state.waiting;
        this.live.set(id, { state, section, log: null, cancel: () => undefined });
        // Nothing was written: the earlier run's Undo (or Stop) comes back.
        this.giveBack(waiting.shownBefore, id, section);
        this.deps.onChange(section, { ...state });
        removeFiles(request.files);
        return Promise.resolve({ ok: false, code: null, reason: "cancel", json: null, log: null, summary: state.summary, runId: id });
      }
      return this.spawnRun(request, section, repo);
    });
    const done: Promise<unknown> = run.then(() => forget(done), () => forget(done));
    this.writeTails.set(section, done);
    return run;
  }

  /**
   * Whether a run that starts now takes its screen's run bar. A quick read must not hide the bar of a write or model
   * run that is queued or under way (the clicked card says it was added to the queue until that run ends).
   */
  private takesBar(request: RunRequest, section: SectionId): boolean {
    // A run that starts by itself never takes away a Stop or an Undo.
    if (request.auto && this.keepsBar(section)) {
      return false;
    }
    // A write or model run is what the bar is for.
    if (request.writesProject || isModelRun(request)) {
      return true;
    }
    const id = this.latest.get(section);
    const shown = id ? this.live.get(id) : undefined;
    return !(shown && shown.state.phase === "running" && shown.request
      && (shown.state.jobId || shown.state.waiting || shown.request.writesProject || isModelRun(shown.request)));
  }

  /**
   * A click that was removed from the line before it wrote anything gives the bar back: to the run it replaced that is
   * still under way (its Stop) or can be undone, however many removed clicks lie between. True when it did.
   */
  private giveBack(replaced: Live["shownBefore"], id: string, section: SectionId): boolean {
    for (let at = replaced; at && this.latest.get(section) === id; at = at.run.shownBefore) {
      const had = this.live.get(at.id);
      this.live.set(at.id, at.run);
      this.latest.set(section, at.id);
      if (at.run.state.phase === "running" || this.undoPlan(at.id)) {
        this.live.delete(id);
        return true;
      }
      // Not one to show: the listing is left as it was.
      this.latest.set(section, id);
      if (!had) {
        this.live.delete(at.id);
      }
    }
    return false;
  }

  /** A good automatic run takes away the line of an earlier failed run of the same work. */
  private clearAutoLine(state: RunState, section: SectionId): void {
    const line = this.clicks.get(section);
    if (state.auto && state.phase === "done" && line?.auto && line.label === state.label) {
      this.clicks.delete(section);
    }
  }

  /** True while the screen's bar offers something an automatic run must not take away: Stop, or Undo This Run. */
  private keepsBar(section: SectionId): boolean {
    const id = this.latest.get(section);
    const shown = id ? this.live.get(id) : undefined;
    return !!shown && (shown.state.phase === "running" || this.undoPlan(id!) !== null);
  }

  /** Every run under way in this window, bar or no bar: Activity lists each with its Stop. */
  activeRuns(): RunState[] {
    return [...this.live.values()].filter((run) => run.state.phase === "running" && run.request).map((run) => run.state);
  }

  /**
   * A run that did not hold the bar has ended: show its outcome there when nothing else runs, or when a run the person
   * started failed (its error belongs in the card that was clicked). A run that says its result in its tab is left out.
   */
  private takeBarAtEnd(state: RunState, section: SectionId): void {
    this.clearAutoLine(state, section);
    // Kept while the run is still listed: its card line may outlive the run's own record.
    const failedRequest = state.auto && state.phase === "failed" ? this.live.get(state.id)?.request : undefined;
    if (failedRequest) {
      this.retries.set(state.id, failedRequest);
    }
    const id = this.latest.get(section);
    if (id === state.id || state.inTab) {
      return;
    }
    // An automatic run never takes the bar. Fix: its failure was then shown on Activity only; it is now also drawn
    // in its own card, and a later good automatic run takes that line away.
    if (state.auto) {
      if (state.phase === "failed") {
        // The line always carries a way on: its own fix, else Activity, where the job's row has Open Log.
        const way = state.fix ?? (state.jobId ? { label: this.deps.t("Open Activity"), tab: "activity" as const } : undefined);
        this.clicks.set(section, { ...state, ...(way ? { fix: way } : {}) });
      }
      return;
    }
    const shown = id ? this.live.get(id)?.state : undefined;
    if (!shown || shown.phase !== "running" || state.phase === "failed") {
      this.latest.set(section, state.id);
    }
  }

  private spawnRun(request: RunRequest, section: SectionId, repo: string, from?: PausedRun, fromSeq = 0): Promise<RunOutcome> {
    const t = this.deps.t;
    // A resumed run keeps its id, so the screen sees one run going on, not a new one.
    const id = from?.id ?? this.deps.newId();
    const started = this.deps.now();
    const state: RunState = { id, tab: request.tab, label: request.label, phase: "running", startedAt: started.toISOString() };
    const pausable = isPausable(request);
    // Only a run that writes translation files may be followed by the automatic commit and the steps after
    // translation (autoCommit.ts, afterRunAuto.ts); set here so a resumed run, built from its request, keeps it.
    const written = writtenLocales(request);
    if (written !== null) {
      state.writesTranslations = true;
      // Which languages, so the automatic commit takes only the files this run wrote.
      state.wrote = written;
      // A run over several projects writes different languages in each; the union alone would let one
      // project's languages mark files in another.
      if (request.writesProject && request.writesIn) {
        state.wroteIn = request.writesIn.map((w) => ({ folder: w.folder, locales: [...w.locales] }));
      }
    }
    let pauseFile: string | undefined;
    if (pausable) {
      state.pausable = true;
      // A new translation run covers what a paused one on this screen still had to do: the paused one goes.
      // Fix (review): only when the paused run belongs to the open project (pausedOf). A run paused in
      // another project waits unseen here, and a run started in this project does not cover its texts,
      // so dropping it silently lost that project's Resume.
      // Fix (review): not for a resumed run. resume() already dropped its own record, and looking again here
      // found another paused run (one with no known project, or the screen's only other one) and deleted it.
      // Fix (review of the per-project keys): only the open project's own record. The screen also shows a
      // record kept with no known project, or (when the host names no project) the screen's only one; those
      // may belong to another project whose texts this run does not cover, so they wait for Resume or Stop.
      const open = this.deps.project?.() ?? null;
      const own = from || !open ? null : pausedKey(section, open);
      if (own !== null) {
        // The replaced run is never resumed, so the files it kept for Resume go with it (W5).
        removeFiles(this.paused.get(own)?.paused?.files);
        this.dropPaused(own);
      }
      pauseFile = path.join(this.deps.pauseDir?.() ?? tempDir(), `saropa-translate-pause-${id}-${started.getTime()}.flag`);
      // A file left from an earlier run with the same name would pause this one at once.
      try {
        fs.rmSync(pauseFile, { force: true });
      } catch {
        // Nothing to remove, or it cannot be removed; Pause then still works by creating it.
      }
    }
    // A resumed run counts on from where it paused: its done, total, words and working time.
    const base = { done: from?.done ?? 0, words: from?.words ?? 0 };
    // The earlier parts' outcome counts, kept apart so this part's live counts and its end lines are added to them once.
    const baseTally = from?.tally;
    if (from) {
      state.priorMs = from.activeMs;
      state.done = from.done;
      state.total = from.total;
      state.percent = percentOf(from);
      state.words = from.words;
      if (from.speed) {
        state.speed = from.speed;
      }
      // W7: the earlier parts' per-language counts and backup runs, so the panel and Undo cover the whole run.
      if (from.perLocale) {
        state.perLocale = { ...from.perLocale };
      }
      if (from.parts?.length) {
        state.parts = [...from.parts];
      }
      // The earlier parts' outcome counts; this part's are added as its texts finish and corrected at its end.
      if (from.tally) {
        state.tally = addTally(from.tally, []);
      }
    }
    // The automatic commit and the steps after translation must not follow the steps before a run.
    if (request.beforeTranslation) {
      state.beforeTranslation = true;
    }
    // A project step run by a click: nothing that follows a translation write follows it.
    if (request.projectStep) {
      state.projectStep = true;
    }
    // Carried on the state because the change handler sees only that, never the request.
    if (request.auto) {
      state.auto = true;
    }
    // Whether a person started it, for the failure toast (the change handler sees only the state).
    if (startedByPerson(request)) {
      state.userStarted = true;
    }
    // Carried on the state for the same reason: the screen's run bar reads only the state.
    if (request.resultInTab) {
      state.inTab = true;
    }
    if (request.ownFix) {
      state.ownFix = true;
    }
    // The card that owns the action shows the bar, so a failure appears beside the clicked button.
    if (request.anchor) {
      state.anchor = request.anchor;
    }
    let stopReason: "cancel" | "timeout" | null = null;
    let child: ChildProcess | null = null;
    // Marked so approvalRunning() can refuse a second approval change from another screen.
    // firstArgs: a resumed run keeps the args of the run as first started (see Live.firstArgs).
    const live: Live = { state, section, log: null, cancel: () => undefined,
      approval: request.script === "translate" && changesApproval(request.args), ollamaStart: isOllamaStart(request), pauseFile, request,
      // The project the run writes: the one open at its start; a resumed run keeps its paused record's
      // (writing() and the paused record both read it).
      firstArgs: from?.args ?? request.args, project: from ? from.project : this.deps.project?.() ?? null };
    // The run the bar showed until now, put back if this one turns out to have nothing to do (quietWhen).
    const shownId = this.latest.get(section);
    const shown = shownId && shownId !== id ? this.live.get(shownId) : undefined;
    // Asked before this run is listed: it compares with what the bar shows now.
    const takes = this.takesBar(request, section);
    this.live.set(id, live);
    if (takes) {
      this.latest.set(section, id);
      this.forgetOld(section, id);
    }
    // The watch pause is taken before the child starts, so its first write is already ignored.
    const hold = request.writesProject ? this.deps.suspendWatch() : null;
    this.deps.onChange(section, { ...state });
    // The run id is known from here, so a card's own Stop button works before the first progress line.
    request.onState?.({ ...state });
    let lastSent = 0;
    // W7: the newest `done` of this part's progress, so each finished text counts once for its language.
    let lastDone = 0;
    // This part's outcome counts per language, from the progress lines' `outcome` (review fix: a part the editor cut
    // off never sends its run_tally lines, so its written texts were missing from the finish count).
    let partTally: Record<string, LanguageTally> | undefined;
    // The tool's step id under way (contract C-A): a stopped translation says how far its "translate" step got.
    let stepId = "";
    // True while the translate step's newest count is "no texts at all" (a held text released later raises it).
    let nothingToSend = false;
    // The speed is measured from the first finished text of this part (mark), so the model's load time
    // does not count as slow work; an earlier part's measured speed is added in.
    let mark: { at: number; done: number; words: number } | null = null;
    const prior = from?.speed ?? { texts: 0, words: 0, ms: 0 };
    const progress = new ProgressStream((event) => {
      // The screen shows names, never the tool's codes (style guide 3.1: languages by name).
      const item = event.item && request.itemName ? request.itemName(event.item) : event.item;
      stepId = event.step;
      if (event.step === "translate") {
        nothingToSend = !!event.none;
      }
      state.step = item ? `${event.label}: ${item}` : event.label;
      // W7 (the run panel): a translation run's line for a finished text names its language and text; each one
      // counts for its language, so the panel shows per-language progress. The delta of `done`, not 1, so a line
      // the reader dropped never loses a count. The backup run id is kept once per part for Undo This Run.
      if (pausable && event.step === "translate") {
        if (event.item && event.done !== undefined && event.done > lastDone) {
          const was = state.perLocale?.[event.item]?.done ?? 0;
          state.perLocale = { ...(state.perLocale ?? {}), [event.item]: { done: was + event.done - lastDone, at: this.deps.now().toISOString() } };
          // The finished text's outcome counts at once, so the run's tally (and a record kept when the editor closes)
          // holds every text written so far. The run_tally lines at the part's end replace these counts (below).
          if (event.outcome) {
            const had = partTally?.[event.item] ?? { written: 0, held: 0, failed: 0 };
            partTally = { ...(partTally ?? {}), [event.item]: { ...had, [event.outcome]: had[event.outcome] + 1 } };
            state.tally = mergeTally(baseTally, partTally);
          }
          state.locale = event.item;
          if (event.key) {
            state.text = event.key;
            // Fix (review): the sidebar's "Now:" row took the language from state.step, which every progress line
            // rewrites, while the text changes only when a text finishes, so the row could pair a text with the next
            // language. The language name is kept from this same line, beside the text it belongs to.
            if (item) {
              state.textLanguage = item;
            } else {
              delete state.textLanguage;
            }
          }
        }
        if (event.run && !(state.parts ?? []).includes(event.run)) {
          state.parts = [...(state.parts ?? []), event.run];
        }
      }
      if (event.done !== undefined) {
        lastDone = event.done;
      }
      // Counted on from an earlier part (base is zero for a first run); an unknown count stays unknown.
      state.done = event.done === undefined ? undefined : base.done + event.done;
      state.total = event.total === undefined ? undefined : base.done + event.total;
      state.percent = percentOf({ done: state.done, total: state.total });
      if (event.words !== undefined) {
        state.words = base.words + event.words;
      }
      // Languages not finished yet: the run bar offers Pause After This Language only while another follows.
      // Fix: a change here could fall inside the throttle below and never be sent (the bar kept offering
      // the button on the last language), so a changed count is sent at once.
      let languagesChanged = false;
      if (event.languages !== undefined) {
        languagesChanged = state.languages !== event.languages;
        state.languages = event.languages;
      }
      const now = this.deps.now().getTime();
      if (event.done !== undefined && event.done > 0) {
        if (!mark) {
          mark = { at: now, done: event.done, words: event.words ?? 0 };
        } else {
          const speed = { texts: prior.texts + event.done - mark.done, words: prior.words + (event.words ?? 0) - mark.words,
            ms: prior.ms + now - mark.at };
          // Too little to go on gives no figure at all (honest early state), never a guess.
          if (speed.texts >= MIN_SPEED_TEXTS && speed.ms >= MIN_SPEED_MS) {
            state.speed = speed;
          }
        }
      }
      // Throttled: a child printing hundreds of lines a second must not flood the webview. A changed
      // languages count is the exception: it changes once per language, so it cannot flood.
      if (languagesChanged || now - lastSent >= PROGRESS_EVERY_MS) {
        lastSent = now;
        this.deps.onChange(section, { ...state });
        // Same throttle for the card that draws its own progress.
        request.onState?.({ ...state });
      }
    }, request.liveOutput ? (line) => {
      // A live-output run: the newest lines go on the state, so the bar in the step's card shows the output while it
      // runs. Same throttle as progress (a step printing fast must not flood the webview); the last lines before the
      // end reach the screen with the ended state, and the whole output is in the log.
      state.output = [...(state.output ?? []), line].slice(-LIVE_OUTPUT_LINES);
      const now = this.deps.now().getTime();
      if (now - lastSent >= PROGRESS_EVERY_MS) {
        lastSent = now;
        this.deps.onChange(section, { ...state });
      } else if (!outputTimer) {
        // A line inside the throttle is sent a moment later, so a step that prints once and then works quietly
        // still shows that line (it would otherwise wait for the next line, or the end).
        outputTimer = setTimeout(() => {
          outputTimer = undefined;
          // A timer callback that throws would surface as an uncaught exception; the progress repaint failing is
          // reported with its own context instead, and the run itself carries on.
          safe("run progress repaint", () => {
            if (state.phase === "running") {
              lastSent = this.deps.now().getTime();
              this.deps.onChange(section, { ...state });
            }
          }, { what: this.deps.t("A run's progress line could not be redrawn."), severity: "warning" });
        }, PROGRESS_EVERY_MS);
      }
    } : undefined);
    // The pending send of a throttled output line (live-output runs only); cleared when the run ends.
    let outputTimer: NodeJS.Timeout | undefined;
    // The newest MAX_KEEP characters of each stream, joined once when the run ends (see TailBuffer).
    const outTail = new TailBuffer(MAX_KEEP);
    const errTail = new TailBuffer(MAX_KEEP);
    // The run's live log (opened just before the child starts) and, when it could not be opened, the system's reason.
    let liveLog: LiveLog | null = null;
    let logBroken = "";
    return new Promise<RunOutcome>((resolve) => {
      let settled = false;
      let timer: NodeJS.Timeout | undefined;
      let forced: NodeJS.Timeout | undefined;
      const finish = (code: number | null, spawnError = "") => {
        // close, exit and error can all report the same end; only the first counts.
        if (settled) {
          return;
        }
        settled = true;
        [timer, forced, outputTimer].forEach((x) => x && clearTimeout(x));
        progress.end();
        // The pause file has done its job (or was never made); a leftover would pause a later run.
        if (pauseFile) {
          try {
            fs.rmSync(pauseFile, { force: true });
            // And the side files: pause() writes `.tmp` before renaming it into place, Keep Going renames
            // the pause file to `.cancel` before removing it; either is left if a step failed.
            fs.rmSync(`${pauseFile}.tmp`, { force: true });
            fs.rmSync(`${pauseFile}.cancel`, { force: true });
          } catch {
            // A temp file that cannot be removed now is harmless: each run uses its own name.
          }
        }
        // Paused only when Pause was pressed AND the tool said it paused: a run that finished or failed
        // before the pause took effect is reported as what it really was.
        const paused = !!live.pauseAsked && progress.causes().some((c) => c.code === "run_paused");
        const reason: RunReason = stopReason ?? (spawnError ? "spawn" : paused ? "paused" : "exit");
        const stdout = outTail.text();
        const stderr = errTail.text();
        const json = parseJson(stdout);
        const ok = reason === "exit" && code === 0;
        // The log holds everything the screen does not show; stdin is never in it.
        // Nothing to do and it ended well: nothing of this run is kept or announced (quietWhen).
        const quiet = ok && !!request.quietWhen?.(json);
        const refusals = ok ? [] : progress.refusals();
        // Only a failure carries a message: a success's stderr lines are notes, not reasons.
        // Text sent to stdin (a service key) is cut from anything quoted, even if the tool echoes it.
        const hush = (text: string) => (request.stdin ? text.split(request.stdin).join("[removed]") : text);
        const line = ok ? "" : cleanDetail(hush(reasonLine(progress.otherLines())));
        const own = ownSummary(json);
        const causes = progress.causes().map((c) => (typeof c.facts.detail === "string"
          ? { code: c.code, facts: { ...c.facts, detail: hush(c.facts.detail) } } : c));
        // A hub command that crashed prints its plain words as a JSON envelope (hub/crash.py, exit code 70); they replace the
        // raw traceback tail in the cause, the report and the log entry. Only a failed exit can carry one.
        const crash = !ok && reason === "exit" ? crashFromValue(json) : null;
        const cause = this.cause(request.tab, reason, code, causes, refusals, line, own, crash);
        // Every failed spawn, bad exit or timeout leaves a structured entry (command, exit code, stderr tail) in the Output
        // channel and errors.log. Quiet: the run's own card, sidebar row and one failure notification already tell the person,
        // so a second notification would repeat it.
        if (!ok && (reason === "exit" || reason === "spawn" || reason === "timeout")) {
          reportError(`run ${request.script}`, new Error(spawnError || crash?.detail || line || `exit code ${code}`), {
            what: crash?.what || this.deps.t("{label} did not finish.", { label: request.label }),
            ...(crash?.why ? { why: crash.why } : line ? { why: ended(line) } : {}),
            ...(crash?.todo ? { todo: crash.todo } : {}), ...(crash?.log ? { paths: [crash.log] } : {}),
            quiet: true, exitCode: code,
            command: `${request.script} ${hush(request.args.join(" "))}`, stderrTail: hush(crash?.detail || stderr) });
        }
        // This part's per-language counts join the earlier parts'. The run_tally lines (sent at a finish or a pause)
        // are the tool's own end count, so they replace the live counts when present; without them (a failure, a part
        // the editor cut off) the live counts from the progress lines stand. Before the paused record is made below,
        // so a Resume carries them on.
        const tallyLines = causes.filter((c) => c.code === TALLY_CODE);
        const tally = tallyLines.length ? addTally(baseTally, tallyLines) : mergeTally(baseTally, partTally);
        if (tally) {
          state.tally = tally;
        }
        let log: string | null = null;
        // Owner ruling "log everything": every run a person started is kept, and every failure; a read the screen made by
        // itself (auto) that ended well is dropped, or the folder would fill with routine checks nobody asked about.
        const keep = !quiet && (request.log === "always" || !ok || !request.auto);
        if (liveLog) {
          // The live log already holds the whole output; only the end is added, or the file goes when it is not kept.
          if (keep) {
            if (spawnError) {
              liveLog.write(`\n${spawnError}\n`);
            }
            liveLog.close({ reason, code, cause: cause ? `${cause.line} ${cause.fix}` : line || own });
            log = liveLog.broken ? null : liveLog.path;
          } else {
            liveLog.discard();
          }
        } else if (keep && this.deps.writeLog) {
          const body = [`${request.label}`, `${request.script} ${request.args.join(" ")}`, `started ${started.toISOString()}`,
            `ended ${reason} ${code ?? ""}`, "", "--- output ---", stdout, "", "--- messages ---", stderr, spawnError].join("\n");
          try {
            log = this.deps.writeLog(this.deps.logRoot(request.tab), body, started, this.deps.env());
          } catch {
            // The summary still reaches the screen; a log that could not be written is said there.
            log = null;
          }
        } else if (keep && !logBroken) {
          // The live log could not be opened at the start (logBroken says why); one last try with the whole output.
          try {
            log = writeLog(this.deps.logRoot(request.tab), [request.label, stdout, stderr, spawnError].join("\n"), started,
              this.deps.env(), slug(`${request.script}_${request.args[0] || ""}`), { reason, code });
          } catch (err) {
            logBroken = String((err as Error)?.message || err);
            // The summary names the missing log; the error log gets the cause as well.
            reportError("run final log", err, { what: this.deps.t("The run's log file could not be written."), quiet: true,
              severity: "warning" });
          }
        }
        live.log = log;
        // The output channel gets the end with its cause and where the whole log is.
        this.deps.output?.(`[${request.label}] ended: ${reason} ${code ?? ""}${cause ? ` - ${cause.line} ${cause.fix}` : line ? ` - ${line}` : ""}`
          + `${log ? ` (log: ${log})` : ""}`);
        // A stopped translation that reported its texts says how far it got and what to do, so a card that shows
        // only the run bar's line is not left with a bare "Stopped." (the Translate tab draws its own counts and
        // hides this line, resultInTab).
        const counted = reason === "cancel" && stepId === "translate" && state.total && state.done !== undefined;
        // Fix (review): a redo run got the translation run's "Press the same button again to translate the rest.",
        // which is not true for it: `run` picks only texts still to translate, so pressing again does the rest, while a
        // redo's selection is fixed. A redo says where its written part is listed and how to take it back instead.
        const translated = !counted ? null : request.args[0] === "redo"
          // Fix (W7): the redo journals its plan before writing (hub/redo/journal.py pending runs), so the part a stopped
          // redo wrote is listed in the earlier redos once the list is read again, and Undo This Run takes it back.
          ? t("Stopped after {done} of {total} texts. The redone texts are listed in the earlier redos; Undo This Run takes them back.",
            { done: state.done!, total: state.total! })
          : t("Stopped after {done} of {total} texts. Press the same button again to translate the rest.", { done: state.done!, total: state.total! });
        const summary = translated ?? this.summary(reason, code, own, cause);
        // The run bar draws the cause's button; a tab's own card builds its own from the outcome.
        if (cause?.action && reason !== "cancel" && reason !== "paused") {
          state.fix = cause.action;
        }
        state.phase = reason === "cancel" ? "stopped" : reason === "paused" ? "paused" : ok ? "done" : "failed";
        // A translation run's own notice, for the finish notification to add after its count (RunState.endNotice).
        if (ok && pausable && cause && !NOTHING_WRITTEN.has(cause.code)) {
          state.endNotice = `${cause.line} ${cause.fix}`;
        }
        // A run that ended well and did nothing must not wear the green of finished work (NOTHING_DONE_CODES).
        if (ok && cause && NOTHING_DONE_CODES.has(cause.code)) {
          state.nothingDone = true;
        }
        const endedAt = this.deps.now();
        state.endedAt = endedAt.toISOString();
        delete state.pausing;
        // An ended run offers no Pause of either kind, and its language count was only for that choice.
        delete state.pauseAfterLanguage;
        delete state.languages;
        if (reason === "paused") {
          // Kept for Resume, in this session and the next (deps.kept).
          live.paused = this.pausedRecord(live, request, endedAt);
          this.keepPaused(live);
        }
        // A log that should exist but could not be written is said with the system's reason (disk full, no right to
        // write), so the person knows why Open Log is missing.
        const unwritten = (liveLog?.broken || logBroken || "").split("\n")[0];
        state.summary = log === null && keep
          ? `${summary} ${unwritten ? t("The log file could not be written: {reason}", { reason: unwritten }) : t("The log file could not be written.")}`
          : summary;
        state.log = log || undefined;
        // Fix (review): resume() drops the paused record before the child starts, so a Resume whose child
        // could not start at all (Python missing or moved) lost the paused run and its Resume for good.
        // Nothing ran, so the run is paused again; the run bar above shows the failure and its fix.
        // Fix (review): the paused bar also carried the failure as its notice, so the same sentence showed
        // twice. The paused bar keeps its own plain line; only the count moves on.
        if (from && reason === "spawn") {
          const back = this.pausedLive(from);
          // A higher count than the clicked one ends the screen's "Resuming..." wait (frame.js paintPaused).
          back.state.noticeSeq = fromSeq + 1;
          this.keepPaused(back);
        }
        // W5: the files the command read (a redo's --select file) stay only while a Resume may still need them:
        // after a pause, a Resume whose child never started (paused again just above), or a run the editor's close
        // kept as paused (dispose sets live.paused before it stops the child). Any other end is final.
        if (reason !== "paused" && !live.paused && !(from && reason === "spawn")) {
          removeFiles(request.files);
        }
        // A resumed redo has no Review tab waiting on its outcome either, so its list is read again here.
        if (from && isRedoRun(request)) {
          this.deps.requestCheck("review", "resumed redo ended");
        }
        hold?.dispose();
        // The run's own writes were ignored, so one check now covers them all (a quiet run wrote nothing).
        if (request.writesProject && !quiet) {
          this.deps.requestCheck("project", "run ended");
        }
        // A resumed run has no tab waiting on its outcome, so the counts its tab shows are asked for here.
        if (from) {
          this.deps.requestCheck("flutter", "resumed run ended");
          this.deps.requestCheck("engines", "resumed run ended");
        }
        // Told to the steps after translation: a write that changed no translation file is not followed.
        if (ok && state.writesTranslations
          && wroteNothing({ args: request.args, json, causes, nothingToSend: nothingToSend && !base.done })) {
          state.wroteNothing = true;
        }
        addRuleLocales(state, causes);
        if (quiet) {
          state.quiet = true;
          this.clearAutoLine(state, section);
          // The earlier run bar (and its Run Again) comes back, unless another run took the section meanwhile.
          if (this.latest.get(section) === id) {
            if (shown && shownId) {
              this.live.set(shownId, shown);
              this.latest.set(section, shownId);
            } else {
              this.latest.delete(section);
            }
          }
          this.live.delete(id);
        } else {
          this.takeBarAtEnd(state, section);
        }
        this.deps.onChange(section, { ...state });
        // The card's last word, past the throttle: it needs every backup run of the part to offer Undo (Fix All).
        request.onState?.({ ...state });
        // A known cause is the message a tab shows; else the tool's own last line.
        const message = cause && cause.code !== "unknown" && !ok ? `${cause.line} ${cause.fix}` : line;
        resolve({ ok, code, reason, json, log, summary: state.summary, endedAt: state.endedAt, runId: id, ...(message ? { message } : {}),
          // For a tab that records what its run changed (repairStatus.ts), the same answer the follow-up steps get.
          ...(state.wroteNothing ? { wroteNothing: true } : {}),
          ...(refusals.length ? { refusals } : {}), ...(cause ? { cause } : {}), ...(causes.length ? { causes } : {}) });
      };
      const python = this.deps.python();
      const script = path.join(repo, "scripts", SCRIPT_FILES[request.script]);
      // The pause file reaches only this child; the kept args stay without it (Resume makes a new one).
      const args = pauseFile ? [...request.args, "--pause-file", pauseFile] : request.args;
      const env = {
        // The args decide whether this click also stands for a typed "yes" (translate.py only).
        ...childEnvFor(this.deps.env(), !!request.ownerGo, !!request.click, request.script === "translate" ? request.args : [],
          ownerSignalOf(request)),
        [PROGRESS_ENV]: PROGRESS_VALUE, PYTHONUNBUFFERED: "1", NO_COLOR: "1",
        // Activity plan Step 9: a run this window starts runs its command itself. A job a click queues already went to
        // the helper's line (queueRun); this child must not put itself there a second time (daemon/cli_queue.py).
        [NO_QUEUE_ENV]: "1",
      };
      // Text sent to stdin (a service key) never reaches the log, even when the tool echoes it.
      const hushed = (text: string) => (request.stdin ? text.split(request.stdin).join("[removed]") : text);
      // Owner ruling: the log is opened when the work STARTS and written live, so a stuck or crashed run has one.
      // Injected writeLog (tests) keeps the old write-at-the-end path.
      if (!this.deps.writeLog) {
        try {
          liveLog = (this.deps.openLog ?? openLiveLog)(this.deps.logRoot(request.tab), {
            what: request.label, file: `${request.script}_${request.args[0] || "run"}`, project: live.project,
            // The command line only, never the environment.
            command: [...python, script, ...args].join(" "), cwd: repo,
          }, started, this.deps.env(), hushed);
          // The path is known now: Open Log works while the run is still going (a run that seems stuck).
          live.log = liveLog.path;
          state.log = liveLog.path;
        } catch (err) {
          // The run still goes; its end says why there is no log (state.summary).
          logBroken = String((err as Error)?.message || err);
          // Also written to the error log (the run's end already tells the person, so no second notification).
          reportError("run live log", err, { what: this.deps.t("The run's log file could not be created."), quiet: true,
            severity: "warning" });
        }
      }
      // One line per printed line to the output channel, with the run's label so parallel runs can be told apart.
      // The machine lines (progress, cause, refusal) drive the screen and are left out of the channel.
      const outputLine = this.deps.output;
      const toChannel = outputLine ? lineSplitter((text) => {
        if (!/^saropa-(progress|cause|refusal):/.test(text.trim())) {
          outputLine(`[${request.label}] ${hushed(text)}`);
        }
      }) : null;
      outputLine?.(`[${request.label}] started: ${request.script} ${hushed(request.args.join(" "))}`);
      try {
        child = (this.deps.spawn ?? nodeSpawn)(python[0], [...python.slice(1), script, ...args], {
          cwd: repo, env, windowsHide: true, stdio: [request.stdin !== undefined ? "pipe" : "ignore", "pipe", "pipe"],
        });
      } catch (err) {
        finish(null, String((err as Error)?.message || err));
        return;
      }
      const halt = (why: "cancel" | "timeout") => {
        if (settled || stopReason) {
          return;
        }
        stopReason = why;
        killTree(child!, this.deps.spawn);
        // A child that never reports back still ends the run.
        // finish() is guarded by the same trap: a throw inside it must not escape a timer as an uncaught exception.
        forced = setTimeout(() => safe("run forced end", () => finish(null), {
          what: this.deps.t("A stopped run could not be closed cleanly."), quiet: true }), 5000);
      };
      live.cancel = () => halt("cancel");
      child.stdout?.setEncoding("utf8");
      child.stderr?.setEncoding("utf8");
      // Only the tail is kept, collected without copying it on every chunk.
      // The chunk handlers are trapped: a throw (a full disk under the live log, a bad line in the progress reader) would
      // otherwise be an uncaught exception and stop the run's output being read. Quiet: the run's own end reports.
      child.stdout?.on("data", (chunk: string) => safe("run output", () => {
        outTail.push(chunk);
        // Live: the log and the output channel get every chunk as it arrives.
        liveLog?.write(String(chunk));
        toChannel?.(String(chunk));
      }, { quiet: true, severity: "warning", what: this.deps.t("A run's output could not be recorded.") }));
      child.stderr?.on("data", (chunk: string) => safe("run error output", () => {
        errTail.push(String(chunk));
        progress.push(String(chunk));
        liveLog?.write(String(chunk));
        toChannel?.(String(chunk));
      }, { quiet: true, severity: "warning", what: this.deps.t("A run's progress could not be read.") }));
      // The end events are trapped: finish() builds the whole outcome and can throw (a log that cannot close, a bad
      // cause); the run must still end, so the failure is reported and the run is closed with a plain spawn or exit end.
      child.on("error", safeHandler("run error event", (err: Error) => finish(null, err.message),
        { quiet: true, what: this.deps.t("A run could not be started."), onError: (e) => finish(null, e.why) }));
      child.on("close", safeHandler("run close event", (code: number | null) => finish(typeof code === "number" ? code : null),
        { quiet: true, what: this.deps.t("The end of a run could not be recorded."), onError: () => finish(null, "the end of the run could not be recorded") }));
      if (request.stdin !== undefined && child.stdin) {
        // A child that exits before reading its input must not crash the extension; the report is quiet because the run's
        // own exit code tells the person what happened.
        child.stdin.on("error", safeHandler("run stdin", (err: Error) => {
          reportError("run stdin", err, { quiet: true, severity: "warning", what: this.deps.t("A run stopped reading its input before it was all sent.") });
        }, { quiet: true, severity: "warning" }));
        child.stdin.end(request.stdin);
      }
      // Integrator fix (BLOCKER from W2-5/W2-10): there used to be a fixed one-hour default here,
      // which killed long model runs. Stop on the run bar is the only default way to end a run;
      // a time limit applies only when the deps ask for one.
      const limit = this.deps.timeoutMs;
      if (limit !== undefined && limit > 0) {
        // halt() kills the process tree; a failure there is reported instead of escaping the timer.
        timer = setTimeout(() => safe("run time limit", () => halt("timeout"), {
          what: this.deps.t("A run passed its time limit and could not be stopped."),
          todo: this.deps.t("Press Stop on the run bar.") }), limit);
      }
    });
  }

  /**
   * Why a run ended as it did, worded with its fix. A clean run has a cause only when it wrote
   * nothing for a reason (NOTICE_CODES). A failure always has one, unless the command gave its own
   * summary and named no cause: that sentence is better than anything guessed here.
   */
  private cause(tab: TabId, reason: RunReason, code: number | null, causes: Cause[], refusals: Refusal[],
                line: string, own: string, crash: HubCrash | null = null): CauseText | undefined {
    const t = this.deps.t;
    const word = (c: Cause) => causeText(t, c, tab);
    if (reason === "exit" && code === 0) {
      const notice = pickCause(causes.filter((c) => NOTICE_CODES.has(c.code)));
      return notice ? word(notice) : undefined;
    }
    if (reason === "cancel") {
      return word({ code: "canceled", facts: {} });
    }
    // The owner's own pause: worded as such, never as a failure.
    if (reason === "paused") {
      return word({ code: "run_paused", facts: {} });
    }
    if (reason === "timeout") {
      return word({ code: "timeout", facts: {} });
    }
    if (reason === "spawn") {
      // The system's own words ("spawn py ENOENT") say nothing to a person; Setup shows what is wrong.
      return word({ code: "python_missing", facts: {} });
    }
    // A notice about a run that ended well is never the reason a run failed (SUCCESS_ONLY_CODES): without a
    // cause of its own the failure falls through to the command's own summary or its last error line.
    const sent = pickCause(causes.filter((c) => !SUCCESS_ONLY_CODES.has(c.code)), refusals);
    if (sent && sent.code !== "unknown") {
      return word(sent);
    }
    // The hub crashed and said so in plain words (no cause line named it): those words are the cause, with its own fix.
    if (crash) {
      return { code: crash.code, line: crashSentence(crash), fix: crash.todo || t("Open [the log](log:last) to see what happened.") };
    }
    if (own) {
      return undefined;
    }
    // A child with no exit code was ended by something else (the system, a task manager).
    if (code === null && !sent) {
      return word({ code: "ended_outside", facts: {} });
    }
    // Unknown: the error line the tool sent, else its last plain line.
    return word(sent ?? { code: "unknown", facts: line ? { detail: line } : {} });
  }

  /** The one plain line for the run bar (style guide 3.2: what happened, then the fix). */
  private summary(reason: RunReason, code: number | null, own: string, cause: CauseText | undefined): string {
    const t = this.deps.t;
    // A stop the person asked for needs no explanation.
    if (reason === "cancel") {
      return t("Stopped.");
    }
    // A pause is the person's own act too: the bar shows Resume, so one word says it.
    if (reason === "paused") {
      return t("Paused.");
    }
    // A known cause is worded here; for anything else the command's own summary says it best.
    if (cause && (cause.code !== "unknown" || !own)) {
      return `${cause.line} ${cause.fix}`;
    }
    return own || t("Finished.");
  }

  /**
   * Activity plan Step 5: put a translation run or redo in the background helper's line and give the screen that
   * clicked it the same outcome as a run of its own, once the job ends. The card shows one line while the job waits
   * or runs ("added to the line", then "running"); its progress, Pause and Resume are on Activity. The editor may close
   * meanwhile: the job goes on in the helper, and only this window's wait for its outcome is lost.
   */
  private queueRun(request: RunRequest, section: SectionId, queue: RunQueue, kind: QueueKind, from?: PausedRun,
    fromSeq = 0): Promise<RunOutcome> {
    // A resumed run keeps its id, so the screen sees one run going on.
    const id = from?.id ?? this.deps.newId();
    const started = this.deps.now();
    const state: RunState = { id, tab: request.tab, label: request.label, phase: "running", startedAt: started.toISOString(),
      waiting: true, ...(from?.parts?.length ? { parts: [...from.parts] } : {}) };
    // Fix: a run in the helper's line carried none of the marks a run of this window carries, so its end was drawn in
    // the screen's header instead of the card that was clicked, and counted as an automatic run. Same marks here.
    if (request.anchor) {
      state.anchor = request.anchor;
    }
    if (request.auto) {
      state.auto = true;
    }
    if (startedByPerson(request)) {
      state.userStarted = true;
    }
    if (request.beforeTranslation) {
      state.beforeTranslation = true;
    }
    if (request.projectStep) {
      state.projectStep = true;
    }
    if (request.resultInTab) {
      state.inTab = true;
    }
    if (request.ownFix) {
      state.ownFix = true;
    }
    // (The anchor was assigned a second time here; the assignment above is the one place, so the card that owns the
    // clicked button shows the bar and a refusal does not land at the top of the screen.)
    // Only a translation or redo stops cleanly at a pause; Activity offers Pause for the other kinds as the helper allows.
    if (isPausable(request) && (kind === "translate" || kind === "redo")) {
      state.pausable = true;
    }
    const written = writtenLocales(request);
    // The same marks as a run of this window, so the automatic commit and the steps after translation follow it.
    if (written !== null) {
      state.writesTranslations = true;
      state.wrote = written;
      if (request.writesProject && request.writesIn) {
        state.wroteIn = request.writesIn.map((w) => ({ folder: w.folder, locales: [...w.locales] }));
      }
    }
    const live: Live = { state, section, log: null, request, project: this.deps.project?.() ?? null,
      // Stop before the helper named the job has nothing to stop yet; after, the helper ends it.
      cancel: () => { if (state.jobId) { queue.stop(state.jobId); } } };
    // Fix (review): every queued run took the screen's bar, so an automatic one (the regional write after an English
    // edit) replaced the bar of a translation under way, with its Pause and Stop, or of an ended one, with its Undo.
    // An automatic run leaves such a bar alone; its job is still listed on Activity.
    const shownId = this.latest.get(section);
    const shown = shownId && shownId !== id ? this.live.get(shownId) : undefined;
    const takes = !(request.auto && this.keepsBar(section));
    this.live.set(id, live);
    if (takes) {
      // The replaced bar is remembered: a run that ends with nothing to do puts it back (endQueued).
      if (shown && shownId) {
        live.shownBefore = { id: shownId, run: shown };
      }
      this.latest.set(section, id);
      this.forgetOld(section, id);
    }
    this.deps.onChange(section, { ...state });
    // A picked list that would go on stdin travels as a file: a job has no stdin. It is removed when the job ends.
    const args = [...request.args];
    const list = kind === "change" && request.stdin !== undefined ? itemsFromStdin(request) : -1;
    if (list >= 0) {
      const file = path.join(this.deps.pauseDir?.() ?? tempDir(), `saropa-translate-items-${id}-${started.getTime()}.json`);
      try {
        fs.writeFileSync(file, request.stdin!);
      } catch (err) {
        return Promise.resolve(this.endQueued(live, null, String((err as Error)?.message || err)));
      }
      args[list] = file;
      request = { ...request, files: [...(request.files ?? []), file] };
      live.request = request;
    }
    // "By itself" only for what no person clicked: the owner's steps after translation and the tool's own repairs.
    const byItself = !request.ownerGo && (kind === "after_run" || !!request.auto);
    const submit: QueueSubmit = { kind, script: request.script, args, label: request.label,
      project: projectOfArgs(kind, args), locales: localesOfArgs(args), ...(request.queueFirst ? { first: true } : {}),
      ...(byItself ? { byItself: true } : {}) };
    return queue.submit(submit).then(async (sent) => {
      if ("problem" in sent) {
        // Usability fix (2026-12-13): a helper that cannot start or be reached must not stop every Translate and Redo
        // click. The run goes ahead in this window, as before Step 5, with one plain notice per window.
        const repo = sent.helperDown ? this.deps.repo() : null;
        // This queued record is no run of this window: it is taken out before asking whether a model run goes here.
        this.live.delete(id);
        if (repo && !(isModelRun(request) && this.modelBusy())) {
          if (!this.fellBack) {
            this.fellBack = true;
            this.deps.fallbackNotice?.(this.deps.t("The background helper is not available, so this run is running in this window instead. Keep the window open until it ends."));
          }
          // A list written for the job goes unused: the run here reads it from stdin again.
          // Fix (review): a Resume that fell back here started a new run, losing the paused run's id, counts and
          // earlier backup parts, so Undo This Run restored only the resumed part. It goes on as the same run.
          return from ? this.spawnRun(request, section, repo, from, fromSeq) : this.spawnInTurn(request, section, repo);
        }
        this.live.set(id, live);
        // A Resume the helper refused runs nothing, so the run stays paused with its Resume.
        if (from) {
          this.keepPaused(this.pausedLive(from));
        }
        // A refused Resume stays paused, so the files its command reads (a redo's --select list) stay too.
        return this.endQueued(live, null, sent.problem, sent.fix, !!from);
      }
      state.jobId = sent.jobId;
      this.deps.onChange(section, { ...state });
      // The job id is what Stop needs, so the card that offers Stop hears it at once.
      request.onState?.({ ...state });
      const end = await queue.follow(sent.jobId, (job) => {
        // Waiting covers a job still in the line and one paused on Activity; the card's line says which way to go.
        const waiting = job.state !== "running";
        // Who is ahead while it waits; the card names the project and offers Open Activity (neutral info with its
        // action, never a warning). Cleared when the job runs, so a stale line never stays on the card.
        const behind = waiting && job.behind ? job.behind : undefined;
        const aheadChanged = JSON.stringify(behind) !== JSON.stringify(state.behind);
        if ((waiting !== !!state.waiting || aheadChanged) && !QUEUE_FINAL.has(job.state)) {
          state.waiting = waiting;
          if (behind) {
            state.behind = behind;
            state.fix = { label: this.deps.t("Open Activity"), tab: "activity" };
          } else {
            delete state.behind;
            delete state.fix;
          }
          this.deps.onChange(section, { ...state });
        }
        // The job's own counts reach the card that draws them; the run bar's state is unchanged otherwise.
        if (request.onState && job.progress) {
          state.done = job.progress.done;
          state.total = job.progress.total;
          request.onState({ ...state });
        }
      });
      return this.endQueued(live, end, "");
    }, (err: unknown) => {
      // The request never reached the line: a Resume is paused again, as for a refusal, so it is not lost.
      const unsent = !!from && !state.jobId;
      if (unsent) {
        this.keepPaused(this.pausedLive(from!));
      }
      return this.endQueued(live, null, String((err as Error)?.message || err), undefined, unsent);
    });
  }

  /**
   * The outcome of a run that went through the helper's line, built from the job's end as a run of this window would
   * have built it from its child: the same cause words, tally, backup runs (Undo This Run) and summary. *problem* is
   * the helper's refusal of the job, which never reached the line.
   */
  private endQueued(live: Live, job: QueuedJob | null, problem: string, problemFix?: RunFix, keepFiles = false): RunOutcome {
    const { state, section } = live;
    const request = live.request!;
    const result = (job?.result ?? {}) as Record<string, unknown>;
    const list = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? v.filter((x) => x && typeof x === "object") : []);
    // The runner kept the child's machine lines as records; they are read back the way the child's own lines are.
    const causes = list(result.causes).map((c) => parseCauseLine(`${CAUSE_PREFIX}${JSON.stringify(c)}`))
      .filter((c): c is Cause => c !== null);
    const code = typeof result.code === "number" ? result.code : null;
    // The helper also ends a job as "stopped" when it reaches a limit: that is not the person's Stop, and reading it
    // as one told them they had stopped it.
    const limited = !problem && job?.state === "stopped" && !!job.reason && job.reason !== "canceled";
    const reason: RunReason = problem ? "no_tool" : limited ? "exit" : job?.state === "stopped" ? "cancel"
      : job?.state === "failed" && code === null ? "spawn" : "exit";
    const ok = !problem && job?.state === "done" && (code === 0 || code === null);
    const refusals = ok ? [] : list(result.refusals).map((r) => parseRefusalLine(`${REFUSAL_PREFIX}${JSON.stringify(r)}`))
      .filter((r): r is Refusal => r !== null);
    const tail = Array.isArray(result.tail) ? result.tail.filter((l): l is string => typeof l === "string") : [];
    const line = ok ? "" : limited ? this.deps.t("The background helper stopped this run at its limit. Press the button again to do the rest.")
      : problem || cleanDetail(reasonLine(tail)) || (job?.cause ?? "");
    // The child's --json document, as the runner kept it (Step 6: a preview's rows, a trial's counts, a summary).
    const json = result.json ?? null;
    const own = ownSummary(json);
    const cause = problem || limited ? undefined : this.cause(request.tab, reason, ok ? 0 : code, causes, refusals, line, own);
    const tallyLines = causes.filter((c) => c.code === TALLY_CODE);
    if (tallyLines.length) {
      state.tally = addTally(undefined, tallyLines);
    }
    const parts = Array.isArray(result.parts) ? result.parts.filter((p): p is string => typeof p === "string") : [];
    if (parts.length) {
      // A resumed run already holds its earlier parts' backup runs; Undo This Run takes back all of them.
      state.parts = [...new Set([...(state.parts ?? []), ...parts])];
    }
    const summary = problem || (limited ? line : this.summary(reason, code, own, cause));
    if (cause?.action && reason !== "cancel") {
      state.fix = cause.action;
    }
    // A refusal of the job itself comes with the button that clears it (Check Again, or Open Settings for an agent
    // session); the summary then carries no instruction the button already performs.
    if (problem && problemFix) {
      state.fix = problemFix;
    }
    state.phase = reason === "cancel" ? "stopped" : ok ? "done" : "failed";
    if (ok && state.pausable && cause && !NOTHING_WRITTEN.has(cause.code)) {
      state.endNotice = `${cause.line} ${cause.fix}`;
    }
    if (ok && cause && NOTHING_DONE_CODES.has(cause.code)) {
      state.nothingDone = true;
    }
    state.endedAt = job?.updated_at || this.deps.now().toISOString();
    state.summary = summary;
    const log = job?.log || null;
    live.log = log;
    state.log = log || undefined;
    delete state.waiting;
    // The "queued behind" line and its Open Activity button end with the wait; a failure sets its own fix below.
    delete state.behind;
    if (state.fix?.tab === "activity" && state.fix.label === this.deps.t("Open Activity")) {
      delete state.fix;
    }
    // Nothing to do and it ended well (RunRequest.quietWhen: no step after translation was on): no bar is left behind,
    // as for a run here. The helper's job still lists it on Activity.
    if (ok && request.quietWhen?.(json)) {
      state.quiet = true;
      this.clearAutoLine(state, section);
      if (this.latest.get(section) === state.id) {
        // Fix (review): the bar it had replaced was not put back, so a finished run's bar (its Undo and Run Again)
        // was gone once a run with nothing to do ended.
        const before = live.shownBefore;
        if (before) {
          this.live.set(before.id, before.run);
          this.latest.set(section, before.id);
        } else {
          this.latest.delete(section);
        }
      }
      this.live.delete(state.id);
    }
    if (ok && state.writesTranslations && wroteNothing({ args: request.args, json, causes, nothingToSend: false })) {
      state.wroteNothing = true;
    }
    addRuleLocales(state, causes);
    // Another run may hold the bar (queued later): a failure the person started still shows in its card.
    // Removed from the line with nothing written: the earlier run's Undo (or Stop) comes back.
    const removed = !state.quiet && reason === "cancel" && !state.parts?.length
      && this.giveBack(live.shownBefore, state.id, section);
    if (!state.quiet && !removed) {
      // A click that never reached the line (a refused Resume) must not leave a running run without its bar and
      // Stop: that run gets the bar back and this refusal is drawn beside it.
      const before = live.shownBefore;
      if (problem && before?.run.state.phase === "running" && this.latest.get(section) === state.id) {
        this.live.set(before.id, before.run);
        this.latest.set(section, before.id);
        this.clicks.set(section, { ...state });
      } else {
        this.takeBarAtEnd(state, section);
      }
    }
    // The job ended for good (the helper's own pause keeps it in the line): files it read (a redo's selection) go.
    // Fix (review): not for a refused Resume, which stays paused and names the same file on its next try.
    if (!keepFiles) {
      removeFiles(request.files);
    }
    if (request.writesProject && !problem) {
      this.deps.requestCheck("project", "run ended");
    }
    this.deps.onChange(section, { ...state });
    const message = cause && cause.code !== "unknown" && !ok ? `${cause.line} ${cause.fix}` : line;
    // As for a run of this window: the card hears the job's backup runs before the outcome.
    request.onState?.({ ...state });
    return { ok, code, reason, json, log, summary, endedAt: state.endedAt, runId: state.id, ...(message ? { message } : {}),
      ...(state.wroteNothing ? { wroteNothing: true } : {}), ...(refusals.length ? { refusals } : {}), ...(cause ? { cause } : {}),
      ...(causes.length ? { causes } : {}) };
  }

  /**
   * The model run under way in this window (isModelRun), or null: its id, the tab whose screen shows it and the
   * project it started in. The host uses it to hold back a background job's Run Now on the same project (W6).
   */
  modelRunning(): { id: string; tab: TabId; project: string | null; pausable: boolean } | null {
    for (const run of this.live.values()) {
      // Ended, stopped and paused runs hold no model; a report (no request) is no run.
      // A run in the helper's line is the helper's work: helperTranslating() covers it (Activity plan Step 5).
      if (run.state.phase === "running" && run.request && isModelRun(run.request) && !run.state.jobId) {
        return { id: run.state.id, tab: run.state.tab, project: run.project ?? null, pausable: isPausable(run.request) };
      }
    }
    return null;
  }

  /**
   * What Undo This Run of an ended run restores (UX redesign W7), or null when it cannot be undone: the run is gone,
   * still running or paused, is not a translation run or redo, or the tool named no backup run (nothing was written,
   * or a tool older than W7). The project argument is the one the run was given: `run <project>` and
   * `redo run <project>`; for a resumed run the paused record's args, which are the same.
   */
  undoPlan(runId: string): UndoPlan | null {
    const run = this.live.get(runId);
    const request = run?.request;
    const phase = run?.state.phase;
    // Only an ended run: a running or paused one is still writing, or may write more on Resume.
    if (!run || !request || !isPausable(request) || (phase !== "done" && phase !== "stopped" && phase !== "failed")) {
      return null;
    }
    const parts = run.state.parts ?? [];
    const redo = isRedoRun(request);
    const project = request.args[redo ? 2 : 1];
    // No backup run named, or no project argument: there is nothing Undo could name.
    if (!parts.length || !project || project.startsWith("-")) {
      return null;
    }
    const written = writtenLocales(request);
    return { kind: redo ? "redo" : "run", project, parts: [...parts].reverse(), locales: written === null ? [] : written };
  }

  /**
   * True while a model run would be refused (W6): another model run goes in this window, or the background helper
   * translates the open project. A tab asks before work that only leads up to its model run (the steps before a
   * translation), so that work is not done for a run that cannot start.
   */
  modelWaits(): boolean {
    // With the helper's line a clicked model run is queued behind the helper's work, never refused, so only a model
    // run of this window is in the way; skipping a redo's steps before translation for a busy helper lost them.
    return this.deps.queue ? this.modelRunning() !== null : this.modelBusy() !== null;
  }

  /**
   * Why a model run may not start now (W6), as a cause the screens word with Show It, or null when nothing is in
   * the way. This window's own model run comes first: its tab is where Show It goes. Then the background helper
   * translating the open project, whose job is listed on the home's run panel (Show It opens the home, W7).
   */
  private modelBusy(): Cause | null {
    const running = this.modelRunning();
    // W7: a translation run or redo of the Translate screen is shown by the home's run panel, whichever tab of it
    // started it, so Show It opens the home (panelTab); any other model run (Problems' Translate Again, Compare Models,
    // the meaning check) is shown on its own tab. Fix: every pausable run named the home, which shows only the
    // Translate screen's runs, so Show It of a Problems run opened a tab without it.
    if (running) {
      // Fix (review): a translation run or redo is shown by the sidebar, not on the page (sidebarRun), so its Show It
      // focuses the sidebar's run rows instead of opening a page that draws nothing of the run.
      return { code: "model_busy", facts: { tab: panelTab(running), ...(sidebarRun(running) ? { sidebar: 1 } : {}) } };
    }
    return this.deps.helperTranslating?.() ? { code: "model_busy", facts: { by: "helper" } } : null;
  }

  /**
   * Refuse a model run because another one goes (W6). Every click ends in a visible outcome: a tab that draws its own
   * refusal (ownFix, ownRefusal) gets the cause in the outcome and draws Show It itself; for any other screen (Compare
   * Models, the meaning check, a regional adapt) the line and Show It go on the run bar in the clicked card.
   */
  private refuseModel(request: RunRequest, other: Cause): Promise<RunOutcome> {
    const text = causeText(this.deps.t, other, request.tab);
    const summary = `${text.line} ${text.fix}`;
    if (!request.ownFix && !request.ownRefusal) {
      this.report(request.tab, request.label, summary, request.anchor, text.action);
    }
    return Promise.resolve({ ok: false, code: null, reason: "busy", json: null, log: null, summary, message: summary, cause: text });
  }

  /** Keep only the newest finished run per screen, so memory does not grow with every run. */
  /** True when *request* changes an approval while another approval change is still running. */
  /** True while an approval change runs on any screen (it refuses a second one as busy; see start). */
  approvalUnderWay(): boolean {
    return [...this.live.values()].some((run) => run.approval && run.state.phase === "running");
  }

  private approvalRunning(request: RunRequest): boolean {
    // Only approval changes are serialized; every other run keeps the one-run-per-screen rule only.
    if (request.script !== "translate" || !changesApproval(request.args)) {
      return false;
    }
    return this.approvalUnderWay();
  }

  private forgetOld(section: SectionId, keep: string): void {
    for (const [id, run] of this.live) {
      if (run.section === section && id !== keep && run.state.phase !== "running") {
        this.live.delete(id);
      }
    }
  }
}
