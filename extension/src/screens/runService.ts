/*
 * The run service (contract C-C): every run of scripts/translate.py or scripts/build.py from a screen
 * goes through here, whether a click started it or the screen did by itself (marked `auto`).
 *
 * Rules it enforces:
 *   - the owner go-ahead reaches the child only when the request says ownerGo AND came from a confirm
 *     click (pageGate.childEnvFor), for that one child; every other child has it removed;
 *   - one run per screen at a time; a second start on the same screen is refused with a reason;
 *   - writesProject pauses the file watch during the run and starts one project check at its end
 *     (plan 4A.4), so the run's own writes do not trigger a storm of checks;
 *   - no terminal, no output panel: the output goes to <project>\reports\<stamp>_saropa_translate.log
 *     (always, or only on failure as the request says) and the screen gets the summary and path;
 *   - progress lines (contract C-A) on stderr drive the run bar; stdout is kept whole for the JSON.
 *
 * stdout and stderr are kept apart, and stdin can be written: this service needs the JSON document
 * on stdout alone, and the key set path (W3-1) needs stdin.
 *
 * Pause and resume (owner bug "need pause+resume"): a real translation run (`run` without --dry-run) is
 * started with `--pause-file <temp file>`. Pause creates that file; the tool then writes the answers it
 * already has, sends nothing more and ends with the `run_paused` cause. The run is kept as "paused" in
 * the extension's global state (deps.kept), so Resume works after an editor restart too; Resume runs the
 * same command again, which plans only the texts still left. The run bar also carries the measured speed
 * (texts and words over working time) so the screen can show words per minute and the expected end.
 *
 * No vscode import: the spawn is injected, so the tests use a fake child.
 */
import { ChildProcess, spawn as nodeSpawn, SpawnOptions } from "child_process";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";

import { CauseText, NOTICE_CODES, causeText, cleanDetail, pickCause } from "../causes";
import { CheckKind, Disposable } from "../checks/types";
import { writeLog } from "../logFile";
import { changesApproval, childEnvFor } from "../pageGate";
import { Cause, PROGRESS_ENV, PROGRESS_VALUE, ProgressStream, Refusal, percentOf, reasonLine } from "../progressLine";
import { Translate } from "../types";
import { START_OLLAMA_ARGS } from "./ollamaStart";
import { RunState, SectionId, TabId, isTabId, sectionOf } from "./protocol";
import type { KeptStore } from "./tab";

/** One run request (contract C-C). */
export interface RunRequest {
  tab: TabId;
  /** The run bar's label ("Writing fixes to German"). */
  label: string;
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
  /** Text written to the child's stdin, then closed. Never logged (a key may travel this way). */
  stdin?: string;
  /** The run writes into the project: pause the watch, recheck at the end. */
  writesProject?: boolean;
  log: "always" | "onFailure";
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
}

/** Why a run ended, or why it never started. "paused": the owner pressed Pause and the tool stopped cleanly. */
export type RunReason = "exit" | "spawn" | "timeout" | "cancel" | "busy" | "no_tool" | "disabled" | "paused";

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
  /** One plain line for the run bar. */
  summary: string;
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
   * clean run and on a refused start, whose summary already says both.
   */
  cause?: CauseText;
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
  /** Write a log and return its path (logFile.writeLog by default). */
  writeLog?: (root: string, text: string, now: Date, env: Record<string, string | undefined>) => string;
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
  /** The folder for the pause request files (os.tmpdir() by default). */
  pauseDir?(): string;
}

/**
 * A paused translation run as kept in deps.kept (plain JSON). Everything Resume needs to run the same
 * command again and to go on counting where the paused part stopped.
 */
export interface PausedRun {
  v: 1;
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
}

/** The kept-store key of the paused runs (one per screen section). */
export const PAUSED_KEY = "runs.paused";
/** No speed (and so no expected end) is shown before this many texts and this much working time. */
export const MIN_SPEED_TEXTS = 3;
export const MIN_SPEED_MS = 10_000;

/**
 * True for a real translation run: the `run` command (or its alias `translate`) without --dry-run. Only
 * those take --pause-file; a preview or any other command has nothing to pause.
 */
export function isPausable(request: Pick<RunRequest, "script" | "args">): boolean {
  return request.script === "translate" && (request.args[0] === "run" || request.args[0] === "translate")
    && !request.args.includes("--dry-run");
}

/**
 * The args of a resumed run. Only --limit changes: a paused "first 50 texts" run that did 20 goes on with
 * the 30 left, so Resume never translates more than the person asked for. Everything else plans only what
 * is still left by itself (finished texts are no longer missing).
 */
export function resumeArgs(args: readonly string[], done: number): string[] {
  const out = [...args];
  const at = out.indexOf("--limit");
  // A --limit with a number after it is the only form the screens send (translate.ts runArgs).
  if (at >= 0 && at + 1 < out.length) {
    const limit = Number(out[at + 1]);
    if (Number.isInteger(limit) && limit > 0) {
      out[at + 1] = String(Math.max(1, limit - done));
    }
  }
  return out;
}

/** A kept value read back as a PausedRun, or null when it is not one (an old or damaged entry is dropped). */
export function readPaused(value: unknown): PausedRun | null {
  const r = value as Partial<PausedRun> | null;
  const num = (x: unknown) => typeof x === "number" && Number.isFinite(x) && x >= 0;
  if (!r || typeof r !== "object" || r.v !== 1 || typeof r.id !== "string" || !isTabId(r.tab) || typeof r.label !== "string"
    || !Array.isArray(r.args) || !r.args.every((a) => typeof a === "string") || !num(r.done) || !num(r.total)
    || !num(r.words) || !num(r.activeMs) || typeof r.pausedAt !== "string") {
    return null;
  }
  // Only a real translation run is ever resumed from a kept entry, whatever the entry says.
  if (!isPausable({ script: "translate", args: r.args })) {
    return null;
  }
  return r as PausedRun;
}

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
  pauseAsked?: boolean;
  /** The request, kept so a run under way when the editor closes can be kept as paused. */
  request?: RunRequest;
  /** Set once the run is paused: what Resume needs. */
  paused?: PausedRun;
  /** The run is `engines ollama start`. */
  ollamaStart?: boolean;
}

/** Stop a child and, on Windows, everything it started. */
export function killTree(child: ChildProcess, spawn: RunServiceDeps["spawn"]): void {
  if (process.platform === "win32" && child.pid) {
    try {
      // taskkill is part of Windows; a failure to start it falls back to the plain kill.
      (spawn ?? nodeSpawn)("taskkill", ["/pid", String(child.pid), "/T", "/F"], { windowsHide: true }).on("error", () => child.kill());
      return;
    } catch {
      // Fall through to the plain kill.
    }
  }
  child.kill();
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

export class RunService {
  private readonly live = new Map<string, Live>();
  /** The newest run of each screen, kept after it ends so the summary stays on the run bar. */
  private readonly latest = new Map<SectionId, string>();
  /** The paused translation run of each screen, waiting for Resume (also kept in deps.kept). */
  private readonly paused = new Map<SectionId, Live>();

  constructor(private readonly deps: RunServiceDeps) {
    this.loadPaused();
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
    const run = this.paused.get(section);
    if (!run?.paused) {
      return null;
    }
    const open = this.deps.project?.() ?? null;
    // A record made with no known project, or a host that cannot say, shows everywhere rather than never.
    return run.paused.project && open && path.resolve(run.paused.project) !== path.resolve(open) ? null : run;
  }

  /**
   * Ask a running translation run to pause. The tool finishes the texts already sent, writes them and
   * ends; the end turns the bar to "paused". True when the request was made.
   */
  pause(runId: string): boolean {
    const run = this.live.get(runId);
    // Only a running, pausable run that was not already asked; anything else is a stale click.
    if (!run || run.state.phase !== "running" || !run.pauseFile || run.pauseAsked) {
      return false;
    }
    try {
      fs.writeFileSync(run.pauseFile, "pause\n");
    } catch {
      // The file could not be made: the run goes on, and the bar redraws without "Pausing..." so the
      // click still shows its outcome (the Pause button comes back).
      this.deps.onChange(run.section, { ...run.state });
      return false;
    }
    run.pauseAsked = true;
    run.state.pausing = true;
    this.deps.onChange(run.section, { ...run.state });
    return true;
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
    const [section, run] = entry;
    const rec = run.paused!;
    // The refusal is said on the paused bar itself, beside the Resume button that was pressed.
    const keep = (reason: RunReason, summary: string): Promise<RunOutcome> => {
      run.state.notice = summary;
      run.state.noticeSeq = (run.state.noticeSeq || 0) + 1;
      this.deps.onChange(section, { ...run.state });
      return refuse(reason, summary);
    };
    if (this.deps.disabled?.()) {
      return keep("disabled", t("Runs are off while the screens show sample data."));
    }
    if (this.busy(section)) {
      return keep("busy", t("Another run is under way on this screen. Stop it or wait for it to end."));
    }
    const repo = this.deps.repo();
    if (!repo) {
      return keep("no_tool", t("The Saropa Translate tool files are not on this PC."));
    }
    this.dropPaused(section);
    const request: RunRequest = { tab: rec.tab, label: rec.label, script: "translate", args: resumeArgs(rec.args, rec.done),
      ownerGo: rec.ownerGo, click: true, writesProject: rec.writesProject, log: rec.log,
      ...(rec.anchor ? { anchor: rec.anchor } : {}) };
    return this.spawnRun(request, section, repo, rec);
  }

  /** Forget a screen's paused run, in memory and in the kept store. */
  private dropPaused(section: SectionId): void {
    if (this.paused.delete(section)) {
      this.savePaused();
    }
  }

  /** Write every paused run to the kept store (one entry per screen section). */
  private savePaused(): void {
    if (!this.deps.kept) {
      return;
    }
    const all: Record<string, PausedRun> = {};
    for (const [section, run] of this.paused) {
      if (run.paused) {
        all[section] = run.paused;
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
    for (const value of Object.values(all as Record<string, unknown>)) {
      const rec = readPaused(value);
      // A damaged or foreign entry is skipped; the rest still load.
      if (rec) {
        this.paused.set(sectionOf(rec.tab), this.pausedLive(rec));
      }
    }
  }

  /** The in-memory run of a kept paused record: phase "paused", its counts and its working time. */
  private pausedLive(rec: PausedRun): Live {
    // startedAt and endedAt are the same moment, so the elapsed time is exactly the kept working time.
    const state: RunState = { id: rec.id, tab: rec.tab, label: rec.label, phase: "paused", startedAt: rec.pausedAt,
      endedAt: rec.pausedAt, done: rec.done, total: rec.total, percent: percentOf(rec), words: rec.words,
      priorMs: rec.activeMs, pausable: true, ...(rec.speed ? { speed: rec.speed } : {}), ...(rec.anchor ? { anchor: rec.anchor } : {}) };
    return { state, section: sectionOf(rec.tab), log: null, cancel: () => undefined, paused: rec };
  }

  /** The paused record of a run that just paused (or was under way when the editor closed). */
  private pausedRecord(run: Live, request: RunRequest, endedAt: Date): PausedRun {
    const s = run.state;
    const activeMs = (s.priorMs || 0) + Math.max(0, endedAt.getTime() - Date.parse(s.startedAt));
    return { v: 1, id: s.id, tab: s.tab, label: s.label, args: request.args, ownerGo: !!request.ownerGo,
      writesProject: !!request.writesProject, log: request.log, ...(request.anchor ? { anchor: request.anchor } : {}),
      project: this.deps.project?.() ?? null, done: s.done || 0, total: s.total || 0, words: s.words || 0,
      ...(s.speed ? { speed: s.speed } : {}), activeMs, pausedAt: endedAt.toISOString() };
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
      const [section, run] = held;
      this.dropPaused(section);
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

  /** The log file of a run, or null (the screen sends the run id; it never sends a path). */
  logOf(runId: string): string | null {
    return this.live.get(runId)?.log || null;
  }

  /**
   * Put a failure on a screen's run bar without a child: an op that threw, or a click refused before
   * anything ran. Every click must end in a visible outcome (global rule: no silent async).
   */
  report(tab: TabId, label: string, summary: string, anchor?: string | null): RunState {
    const section = sectionOf(tab);
    // A running run keeps the bar; the failure of a second click must not hide it.
    if (this.busy(section)) {
      return this.state(section)!;
    }
    const now = this.deps.now().toISOString();
    const id = this.deps.newId();
    const state: RunState = { id, tab, label, phase: "failed", startedAt: now, endedAt: now, summary };
    // A click that threw is still reported in the card of the control that was clicked.
    if (anchor) {
      state.anchor = anchor;
    }
    this.live.set(id, { state, section, log: null, cancel: () => undefined });
    this.latest.set(section, id);
    this.forgetOld(section, id);
    this.deps.onChange(section, { ...state });
    return state;
  }

  /**
   * Stop every run (deactivation). A translation run under way is kept as paused first: its finished texts
   * are already written, so the next session can Resume it instead of starting over.
   */
  dispose(): void {
    let kept = false;
    for (const run of this.live.values()) {
      if (run.state.phase === "running") {
        if (run.pauseFile && run.request) {
          run.paused = this.pausedRecord(run, run.request, this.deps.now());
          this.paused.set(run.section, run);
          kept = true;
        }
        run.cancel();
      }
    }
    if (kept) {
      this.savePaused();
    }
  }

  /** Start one run. Never rejects; a refused start resolves with its reason. */
  start(request: RunRequest): Promise<RunOutcome> {
    const t = this.deps.t;
    const section = sectionOf(request.tab);
    const refuse = (reason: RunReason, summary: string): Promise<RunOutcome> =>
      Promise.resolve({ ok: false, code: null, reason, json: null, log: null, summary });
    if (this.deps.disabled?.()) {
      return refuse("disabled", t("Runs are off while the screens show sample data."));
    }
    // One run per screen: a second would fight the first for the run bar and the files.
    if (this.busy(section)) {
      return refuse("busy", t("Another run is under way on this screen. Stop it or wait for it to end."));
    }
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
    // build.py and publish.py need a checkout; the bundled tool has no tests, extension sources or git history.
    const isBuild = request.script === "build" || request.script === "publish";
    const repo = isBuild && this.deps.buildRepo ? this.deps.buildRepo() : this.deps.repo();
    if (!repo) {
      return refuse("no_tool", isBuild ? t("Open your saropa_translate checkout to run this.")
        : t("The Saropa Translate tool files are not on this PC."));
    }
    return this.spawnRun(request, section, repo);
  }

  private spawnRun(request: RunRequest, section: SectionId, repo: string, from?: PausedRun): Promise<RunOutcome> {
    const t = this.deps.t;
    // A resumed run keeps its id, so the screen sees one run going on, not a new one.
    const id = from?.id ?? this.deps.newId();
    const started = this.deps.now();
    const state: RunState = { id, tab: request.tab, label: request.label, phase: "running", startedAt: started.toISOString() };
    const pausable = isPausable(request);
    let pauseFile: string | undefined;
    if (pausable) {
      state.pausable = true;
      // A new translation run covers what a paused one on this screen still had to do: the paused one goes.
      this.dropPaused(section);
      pauseFile = path.join(this.deps.pauseDir?.() ?? os.tmpdir(), `saropa-translate-pause-${id}-${started.getTime()}.flag`);
      // A file left from an earlier run with the same name would pause this one at once.
      try {
        fs.rmSync(pauseFile, { force: true });
      } catch {
        // Nothing to remove, or it cannot be removed; Pause then still works by creating it.
      }
    }
    // A resumed run counts on from where it paused: its done, total, words and working time.
    const base = { done: from?.done ?? 0, words: from?.words ?? 0 };
    if (from) {
      state.priorMs = from.activeMs;
      state.done = from.done;
      state.total = from.total;
      state.percent = percentOf(from);
      state.words = from.words;
      if (from.speed) {
        state.speed = from.speed;
      }
    }
    // Carried on the state because the change handler sees only that, never the request.
    if (request.auto) {
      state.auto = true;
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
    const live: Live = { state, section, log: null, cancel: () => undefined,
      approval: request.script === "translate" && changesApproval(request.args), ollamaStart: isOllamaStart(request), pauseFile, request };
    this.live.set(id, live);
    this.latest.set(section, id);
    this.forgetOld(section, id);
    // The watch pause is taken before the child starts, so its first write is already ignored.
    const hold = request.writesProject ? this.deps.suspendWatch() : null;
    this.deps.onChange(section, { ...state });
    let lastSent = 0;
    // The speed is measured from the first finished text of this part (mark), so the model's load time
    // does not count as slow work; an earlier part's measured speed is added in.
    let mark: { at: number; done: number; words: number } | null = null;
    const prior = from?.speed ?? { texts: 0, words: 0, ms: 0 };
    const progress = new ProgressStream((event) => {
      // The screen shows names, never the tool's codes (style guide 3.1: languages by name).
      const item = event.item && request.itemName ? request.itemName(event.item) : event.item;
      state.step = item ? `${event.label}: ${item}` : event.label;
      // Counted on from an earlier part (base is zero for a first run); an unknown count stays unknown.
      state.done = event.done === undefined ? undefined : base.done + event.done;
      state.total = event.total === undefined ? undefined : base.done + event.total;
      state.percent = percentOf({ done: state.done, total: state.total });
      if (event.words !== undefined) {
        state.words = base.words + event.words;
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
      // Throttled: a child printing hundreds of lines a second must not flood the webview.
      if (now - lastSent >= PROGRESS_EVERY_MS) {
        lastSent = now;
        this.deps.onChange(section, { ...state });
      }
    });
    let stdout = "";
    let stderr = "";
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
        [timer, forced].forEach((x) => x && clearTimeout(x));
        progress.end();
        // The pause file has done its job (or was never made); a leftover would pause a later run.
        if (pauseFile) {
          try {
            fs.rmSync(pauseFile, { force: true });
          } catch {
            // A temp file that cannot be removed now is harmless: each run uses its own name.
          }
        }
        // Paused only when Pause was pressed AND the tool said it paused: a run that finished or failed
        // before the pause took effect is reported as what it really was.
        const paused = !!live.pauseAsked && progress.causes().some((c) => c.code === "run_paused");
        const reason: RunReason = stopReason ?? (spawnError ? "spawn" : paused ? "paused" : "exit");
        const json = parseJson(stdout);
        const ok = reason === "exit" && code === 0;
        // The log holds everything the screen does not show; stdin is never in it.
        let log: string | null = null;
        if (request.log === "always" || !ok) {
          const body = [`${request.label}`, `${request.script} ${request.args.join(" ")}`, `started ${started.toISOString()}`,
            `ended ${reason} ${code ?? ""}`, "", "--- output ---", stdout, "", "--- messages ---", stderr, spawnError].join("\n");
          try {
            log = (this.deps.writeLog ?? writeLog)(this.deps.logRoot(request.tab), body, started, this.deps.env());
          } catch {
            // The summary still reaches the screen; a log that could not be written is said there.
            log = null;
          }
        }
        live.log = log;
        const refusals = ok ? [] : progress.refusals();
        // Only a failure carries a message: a success's stderr lines are notes, not reasons.
        // Text sent to stdin (a service key) is cut from anything quoted, even if the tool echoes it.
        const hush = (text: string) => (request.stdin ? text.split(request.stdin).join("[removed]") : text);
        const line = ok ? "" : cleanDetail(hush(reasonLine(progress.otherLines())));
        const own = ownSummary(json);
        const causes = progress.causes().map((c) => (typeof c.facts.detail === "string"
          ? { code: c.code, facts: { ...c.facts, detail: hush(c.facts.detail) } } : c));
        const cause = this.cause(request.tab, reason, code, causes, refusals, line, own);
        const summary = this.summary(reason, code, own, cause);
        // The run bar draws the cause's button; a tab's own card builds its own from the outcome.
        if (cause?.action && reason !== "cancel" && reason !== "paused") {
          state.fix = cause.action;
        }
        state.phase = reason === "cancel" ? "stopped" : reason === "paused" ? "paused" : ok ? "done" : "failed";
        const endedAt = this.deps.now();
        state.endedAt = endedAt.toISOString();
        delete state.pausing;
        if (reason === "paused") {
          // Kept for Resume, in this session and the next (deps.kept).
          live.paused = this.pausedRecord(live, request, endedAt);
          this.paused.set(section, live);
          this.savePaused();
        }
        state.summary = log === null && (request.log === "always" || !ok) ? `${summary} ${t("The log file could not be written.")}` : summary;
        state.log = log || undefined;
        hold?.dispose();
        // The run's own writes were ignored, so one check now covers them all.
        if (request.writesProject) {
          this.deps.requestCheck("project", "run ended");
        }
        // A resumed run has no tab waiting on its outcome, so the counts its tab shows are asked for here.
        if (from) {
          this.deps.requestCheck("flutter", "resumed run ended");
          this.deps.requestCheck("engines", "resumed run ended");
        }
        this.deps.onChange(section, { ...state });
        // A known cause is the message a tab shows; else the tool's own last line.
        const message = cause && cause.code !== "unknown" && !ok ? `${cause.line} ${cause.fix}` : line;
        resolve({ ok, code, reason, json, log, summary: state.summary, endedAt: state.endedAt, ...(message ? { message } : {}),
          ...(refusals.length ? { refusals } : {}), ...(cause ? { cause } : {}) });
      };
      const python = this.deps.python();
      const script = path.join(repo, "scripts", SCRIPT_FILES[request.script]);
      // The pause file reaches only this child; the kept args stay without it (Resume makes a new one).
      const args = pauseFile ? [...request.args, "--pause-file", pauseFile] : request.args;
      const env = {
        // The args decide whether this click also stands for a typed "yes" (translate.py only).
        ...childEnvFor(this.deps.env(), !!request.ownerGo, !!request.click, request.script === "translate" ? request.args : []),
        [PROGRESS_ENV]: PROGRESS_VALUE, PYTHONUNBUFFERED: "1", NO_COLOR: "1",
      };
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
        forced = setTimeout(() => finish(null), 5000);
      };
      live.cancel = () => halt("cancel");
      child.stdout?.setEncoding("utf8");
      child.stderr?.setEncoding("utf8");
      child.stdout?.on("data", (chunk: string) => { stdout = (stdout + chunk).slice(-MAX_KEEP); });
      child.stderr?.on("data", (chunk: string) => {
        stderr = (stderr + chunk).slice(-MAX_KEEP);
        progress.push(String(chunk));
      });
      child.on("error", (err) => finish(null, err.message));
      child.on("close", (code) => finish(typeof code === "number" ? code : null));
      if (request.stdin !== undefined && child.stdin) {
        // A child that exits before reading its input must not crash the extension.
        child.stdin.on("error", () => undefined);
        child.stdin.end(request.stdin);
      }
      // Integrator fix (BLOCKER from W2-5/W2-10): there used to be a fixed one-hour default here,
      // which killed long model runs. Stop on the run bar is the only default way to end a run;
      // a time limit applies only when the deps ask for one.
      const limit = this.deps.timeoutMs;
      if (limit !== undefined && limit > 0) {
        timer = setTimeout(() => halt("timeout"), limit);
      }
    });
  }

  /**
   * Why a run ended as it did, worded with its fix. A clean run has a cause only when it wrote
   * nothing for a reason (NOTICE_CODES). A failure always has one, unless the command gave its own
   * summary and named no cause: that sentence is better than anything guessed here.
   */
  private cause(tab: TabId, reason: RunReason, code: number | null, causes: Cause[], refusals: Refusal[],
                line: string, own: string): CauseText | undefined {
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
    const sent = pickCause(causes, refusals);
    if (sent && sent.code !== "unknown") {
      return word(sent);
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

  /** Keep only the newest finished run per screen, so memory does not grow with every run. */
  /** True when *request* changes an approval while another approval change is still running. */
  private approvalRunning(request: RunRequest): boolean {
    // Only approval changes are serialized; every other run keeps the one-run-per-screen rule only.
    if (request.script !== "translate" || !changesApproval(request.args)) {
      return false;
    }
    return [...this.live.values()].some((run) => run.approval && run.state.phase === "running");
  }

  private forgetOld(section: SectionId, keep: string): void {
    for (const [id, run] of this.live) {
      if (run.section === section && id !== keep && run.state.phase !== "running") {
        this.live.delete(id);
      }
    }
  }
}
