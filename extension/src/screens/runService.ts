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
 * No vscode import: the spawn is injected, so the tests use a fake child.
 */
import { ChildProcess, spawn as nodeSpawn, SpawnOptions } from "child_process";
import * as path from "path";

import { CheckKind, Disposable } from "../checks/types";
import { writeLog } from "../logFile";
import { changesApproval, childEnvFor } from "../pageGate";
import { PROGRESS_ENV, PROGRESS_VALUE, ProgressStream, Refusal, percentOf, reasonLine } from "../progressLine";
import { Translate } from "../types";
import { RunState, SectionId, TabId, sectionOf } from "./protocol";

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
   * The words for a progress line's item, when the tool names it by a code ("de" reads "German").
   * Absent: the item shows as the tool sent it.
   */
  itemName?: (item: string) => string;
}

/** Why a run ended, or why it never started. */
export type RunReason = "exit" | "spawn" | "timeout" | "cancel" | "busy" | "no_tool" | "disabled";

/** What a run gave (contract C-C). */
export interface RunOutcome {
  ok: boolean;
  code: number | null;
  reason: RunReason;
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

export class RunService {
  private readonly live = new Map<string, Live>();
  /** The newest run of each screen, kept after it ends so the summary stays on the run bar. */
  private readonly latest = new Map<SectionId, string>();

  constructor(private readonly deps: RunServiceDeps) {}

  /** The run bar of a screen: the running or last finished run, or null. */
  state(section: SectionId): RunState | null {
    const id = this.latest.get(section);
    return id ? this.live.get(id)?.state || null : null;
  }

  /** True while a screen has a run under way. */
  busy(section: SectionId): boolean {
    return this.state(section)?.phase === "running";
  }

  /** Stop a run by id. True when there was a running one. */
  stop(runId: string): boolean {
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

  /** Stop every run (deactivation). */
  dispose(): void {
    for (const run of this.live.values()) {
      if (run.state.phase === "running") {
        run.cancel();
      }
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
    // build.py and publish.py need a checkout; the bundled tool has no tests, extension sources or git history.
    const isBuild = request.script === "build" || request.script === "publish";
    const repo = isBuild && this.deps.buildRepo ? this.deps.buildRepo() : this.deps.repo();
    if (!repo) {
      return refuse("no_tool", isBuild ? t("Open your saropa_translate checkout to run this.")
        : t("The Saropa Translate tool files are not on this PC."));
    }
    return this.spawnRun(request, section, repo);
  }

  private spawnRun(request: RunRequest, section: SectionId, repo: string): Promise<RunOutcome> {
    const t = this.deps.t;
    const id = this.deps.newId();
    const started = this.deps.now();
    const state: RunState = { id, tab: request.tab, label: request.label, phase: "running", startedAt: started.toISOString() };
    // Carried on the state because the change handler sees only that, never the request.
    if (request.auto) {
      state.auto = true;
    }
    // Carried on the state for the same reason: the screen's run bar reads only the state.
    if (request.resultInTab) {
      state.inTab = true;
    }
    // The card that owns the action shows the bar, so a failure appears beside the clicked button.
    if (request.anchor) {
      state.anchor = request.anchor;
    }
    let stopReason: "cancel" | "timeout" | null = null;
    let child: ChildProcess | null = null;
    // Marked so approvalRunning() can refuse a second approval change from another screen.
    const live: Live = { state, section, log: null, cancel: () => undefined,
      approval: request.script === "translate" && changesApproval(request.args) };
    this.live.set(id, live);
    this.latest.set(section, id);
    this.forgetOld(section, id);
    // The watch pause is taken before the child starts, so its first write is already ignored.
    const hold = request.writesProject ? this.deps.suspendWatch() : null;
    this.deps.onChange(section, { ...state });
    let lastSent = 0;
    const progress = new ProgressStream((event) => {
      // The screen shows names, never the tool's codes (style guide 3.1: languages by name).
      const item = event.item && request.itemName ? request.itemName(event.item) : event.item;
      state.step = item ? `${event.label}: ${item}` : event.label;
      state.done = event.done;
      state.total = event.total;
      state.percent = percentOf(event);
      const now = this.deps.now().getTime();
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
        const reason: RunReason = stopReason ?? (spawnError ? "spawn" : "exit");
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
        // Worded after the log is written: it may point at the log only when there is one.
        const summary = this.summary(reason, code, json, log !== null);
        state.phase = reason === "cancel" ? "stopped" : ok ? "done" : "failed";
        state.endedAt = this.deps.now().toISOString();
        state.summary = log === null && (request.log === "always" || !ok) ? `${summary} ${t("The log file could not be written.")}` : summary;
        state.log = log || undefined;
        hold?.dispose();
        // The run's own writes were ignored, so one check now covers them all.
        if (request.writesProject) {
          this.deps.requestCheck("project", "run ended");
        }
        this.deps.onChange(section, { ...state });
        // Only a failure carries a message: a success's stderr lines are notes, not reasons.
        const message = ok ? "" : reasonLine(progress.otherLines());
        const refusals = ok ? [] : progress.refusals();
        resolve({ ok, code, reason, json, log, summary: state.summary, ...(message ? { message } : {}),
          ...(refusals.length ? { refusals } : {}) });
      };
      const python = this.deps.python();
      const script = path.join(repo, "scripts", SCRIPT_FILES[request.script]);
      const env = {
        // The args decide whether this click also stands for a typed "yes" (translate.py only).
        ...childEnvFor(this.deps.env(), !!request.ownerGo, !!request.click, request.script === "translate" ? request.args : []),
        [PROGRESS_ENV]: PROGRESS_VALUE, PYTHONUNBUFFERED: "1", NO_COLOR: "1",
      };
      try {
        child = (this.deps.spawn ?? nodeSpawn)(python[0], [...python.slice(1), script, ...request.args], {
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
   * The one plain line for the run bar (style guide 3.2: what happened, then the fix). It never quotes
   * the child's error output or the system's start error; both are in the log only.
   */
  private summary(reason: RunReason, code: number | null, json: unknown, logged: boolean): string {
    const t = this.deps.t;
    const own = json && typeof json === "object" && typeof (json as { summary?: unknown }).summary === "string"
      ? (json as { summary: string }).summary : "";
    if (reason === "cancel") {
      return t("Stopped.");
    }
    if (reason === "timeout") {
      return t("Stopped: the run did not end within the time limit.");
    }
    if (reason === "spawn") {
      // The system's own words ("spawn py ENOENT") say nothing to a person; Setup shows what is wrong.
      return t("Python could not be started. Check Setup.");
    }
    // The command's own summary, when it gives one, says it best.
    if (own) {
      return own;
    }
    if (code === 0) {
      return t("Finished.");
    }
    // Only a written log is offered: pointing at a missing one would send the person nowhere.
    return logged ? `${t("The run did not finish.")} ${t("Open the log for details.")}` : t("The run did not finish.");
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
