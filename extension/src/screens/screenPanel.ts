/*
 * The screen host: three webview panels (Setup, Audit, Run), one per screen, each reused and never
 * duplicated (style guide 2.1). It sends each screen its frame and the view model of its tabs, and
 * turns what the user did into controller calls, runs, checks and file opens.
 *
 * Why the screen is not redrawn from HTML on every change: setting
 * webview.html again kills rolling counts, filling rings, rows sliding out and the 100 ms click
 * feedback. The screen's JavaScript (dashboard/js/screens/) is loaded once and updated by messages.
 *
 * Rules:
 *   - the project is the open folder; nothing here lets the user choose it;
 *   - opening a tab rechecks its stale check kinds by itself (plan 4A); Refresh forces them;
 *   - the owner go-ahead can only come from a confirm click whose id this host issued;
 *   - the screen never sends a path (openRef tokens, Open Log by run id) or an arbitrary command;
 *   - every op ends in something visible: new tab state, a confirm bar, or a line on the run bar.
 *
 * No vscode import: the panel itself is behind PanelFactory (extension.ts makes the real one), so
 * the tests drive the host with fake panels.
 */
import { checkActivity, checkName, leadingCheck } from "../activity";
import { FixWhere, causeText, cleanDetail, ended, screenFix } from "../causes";
import { Scheduler } from "../checks/scheduler";
import { CheckKind, CheckResult, ProjectRef } from "../checks/types";
import { OutdatedWindow, RELOAD_COMMAND, isRepairWrite, outdatedSentence } from "../outdated";
import { findPathLinks } from "../pathLinks";
import { JobRow, Translate } from "../types";
import { coverageDetail, coverageOf } from "./coverage";
import { ConfirmStore, OneClickStore, RefStore } from "./confirm";
import { Fixtures } from "./fixtures";
import { START_OLLAMA_ARGS, START_OLLAMA_OP, StartOllamaData, isStartOllama, startOllama } from "./ollamaStart";
import type { ProcessInfo } from "../running";
import { BlockedRuns, RunAgainData, canRunAgain, isRunAgain, runAgainKey } from "./runAgain";
import { Frame, FromScreen, PauseAt, SHOW_RUN_COMMAND, RunFix, RunState, SECTION_IDS, SECTION_TABS, SectionId, TabId, ToScreen, visibleTabs, isTabId, parseFromScreen,
  sectionOf, sidebarRun, COPY_TWIN_COMMANDS, SAVE_DIAGNOSTICS_COMMAND } from "./protocol";
import { controllerOf, firstTab, sectionLabel, tabLabel } from "./registry";
import { RunOutcome, RunService, projectKey, writtenLocales } from "./runService";
import { StatusLevel } from "./status";
import { HelperControl } from "../services/helper";
import { HelperStatus } from "../services/helperMonitor";
import { IdleRunsControl } from "../services/idleRuns";
import { ServiceRouter } from "./services";
import { reportError, safe } from "../errorReport";
import { ReadOnlyWhy, readOnlyWhy } from "./approval";
import { handleProtection, ProtectionLine, protectionLines, UNDO_UNPROTECT_OP, UNPROTECT_OP } from "./unprotect";
import { ConfirmRequest, FinishGit, JobFailure, KeptStore, PickFileRequest, Repeat, TabContext, TabController, TabGate } from "./tab";
import { finishOffer } from "./tabs/status";

/** One open webview panel, as the host sees it. */
export interface PanelHandle {
  post(message: ToScreen): void;
  /**
   * Bring the panel into view. `preserveFocus` keeps the keyboard focus where it is (style guide 7.16: only a
   * person's click may take focus; a call from another extension or from the tool itself shows the panel only).
   */
  reveal(preserveFocus?: boolean): void;
  readonly visible: boolean;
  dispose(): void;
}

/** How a screen is opened: by a person's click (the default for every caller inside the extension) or not. */
export interface OpenOptions {
  /**
   * False for a call whose origin is not a person's click in this window (the public openScreen command called by
   * another extension, a deep link): the screen shows but keeps the focus where it was (style guide 7.16).
   */
  byClick?: boolean;
}

/** Makes the webview panel of a screen (extension.ts: vscode.window.createWebviewPanel). */
export interface PanelFactory {
  create(section: SectionId, title: string, events: {
    message(raw: unknown): void;
    disposed(): void;
    visibility(visible: boolean): void;
  }, preserveFocus?: boolean): PanelHandle;
}

/** What the host needs from the extension. */
export interface ScreenHostDeps {
  t: Translate;
  factory: PanelFactory;
  scheduler: Scheduler;
  runs: RunService;
  services: ServiceRouter;
  project(): ProjectRef | null;
  /** Developer functions shown (C-F setup.developerFunctions, or the open folder is the tool). */
  dev(): boolean;
  translation: boolean;
  /** The last click that wrote translation files has ended (ScreenHost.act). Absent: nothing waits for it. */
  writesEnded?(): void;
  /**
   * Whether this window runs an older version than the installed one (extension.ts: outdated.ts). `fresh`
   * reads the extensions folder again (before a write); otherwise the last answer is given. Absent in tests
   * and older hosts: the window then counts as current.
   */
  outdated?(fresh: boolean): OutdatedWindow | null;
  /** The C-F gear options by key. */
  options(): Record<string, boolean>;
  /** The user's language-to-country choices for flags (setting saropaTranslate.flags). */
  flags?(): Record<string, string>;
  /** The merged screen strings for the display language. */
  strings(): Record<string, string>;
  lang: string;
  openFile(file: string, line?: number): void | Promise<void>;
  /** Put text on the clipboard (Copy Path beside every Open Log); absent in a host with no clipboard. */
  copyText?(text: string): void | PromiseLike<void>;
  executeCommand(command: string, ...args: unknown[]): void | PromiseLike<unknown>;
  newId(): string;
  fixtures: Fixtures | null;
  log(line: string): void;
  /** The controller of a tab; registry.controllerOf unless a test puts its own in. */
  controllers?: (tab: TabId) => TabController;
  /**
   * VS Code's file picker (extension.ts: vscode.window.showOpenDialog), for TabContext.pickFile. Absent
   * in tests and older hosts: the picker then resolves null and the tab says nothing was chosen.
   */
  pickFile?(request: PickFileRequest): Promise<string | null>;
  /** Save the `dataPath` setting (extension.ts), for TabContext.setDataFolder; absent in tests and older hosts. */
  setDataFolder?(folder: string | null): Promise<boolean>;
  /**
   * Show a folder in the system file manager (extension.ts: revealFileInOS), for TabContext.revealFolder. Absent in
   * tests and older hosts: TabContext.revealFolder is then left out and no Open Folder button is drawn.
   */
  revealFolder?(path: string): Promise<boolean>;
  /**
   * The toast after Export Settings (extension.ts), for TabContext.exportedFile. Absent in tests and older hosts: the
   * tab then shows its card line only.
   */
  exportedFile?(file: string): void;
  /**
   * Open a project's folder in a new window (extension.ts: vscode.openFolder), for TabContext.openProject. Absent in
   * tests and older hosts: Setup > Projects then draws no Open button.
   */
  openProject?(path: string): Promise<boolean>;
  /**
   * The background helper's starter (extension.ts: services/helper.ts), for TabContext.helper. Absent in
   * tests and older hosts: Settings then offers no Stop button.
   */
  helper?: HelperControl;
  /** Whether the helper runs now (extension.ts: services/helperMonitor.ts), for TabContext.helperStatus. */
  helperStatus?: HelperStatus;
  /**
   * "Translate when the PC is idle" (services/idleRuns.ts): its state and the Check Again fix, for the Settings
   * tab. Optional so test contexts and older hosts may leave it out; the tab then draws no idle-runs card.
   */
  idleRuns?: IdleRunsControl;
  /**
   * Where the open or closed choice of each section is kept (extension.ts: global state, so it holds
   * after a panel or the window closes). Absent in tests and older hosts: the host keeps them itself.
   */
  folds?: FoldStore;
  /**
   * Values a tab keeps across reloads and restarts (extension.ts: global state), for TabContext.kept. Absent in
   * tests and older hosts: TabContext.kept is then left out and the tab keeps its value in memory only.
   */
  kept?: KeptStore;
  /**
   * One of this extension's VS Code settings by key without the section name, the value in use
   * (extension.ts: WorkspaceConfiguration.get). Absent in tests and older hosts: TabContext.setting is
   * then left out and the tab shows those settings as values only.
   */
  readSetting?(key: string): unknown;
  /**
   * Save one of this extension's VS Code settings, Global (extension.ts: WorkspaceConfiguration.update),
   * the store the gear menus write (owner ruling O-S1). Undefined removes the saved value.
   */
  writeSetting?(key: string, value: unknown): Promise<void>;
  /**
   * The project's Git for Translate > Finish (extension.ts: the git program and diff of VS Code's Git extension),
   * for TabContext.git. Absent in tests and older hosts: Finish then says Git is not available.
   */
  git?: FinishGit;
  /**
   * UX redesign W7: the background helper's open jobs for the home's "Also running" (extension.ts: the last status
   * poll). Absent in tests and older hosts: TabContext.jobs then lists none.
   */
  jobs?(): JobRow[];
  /** The helper's ended jobs from the same poll, for TabContext.endedJobs. Absent like `jobs`. */
  endedJobs?(): JobRow[];
  /** W7: one job control on one job (extension.ts jobCommand), for TabContext.jobAction. Absent: no job buttons. */
  jobAction?(kind: string, jobId: string, extra?: Record<string, unknown>): Promise<JobFailure | void>;
  /** Activity's "Also on this PC": the Saropa processes on this PC (services/processes.ts). Absent in tests: none. */
  processes?(): Promise<ProcessInfo[]>;
  /**
   * Every reports folder that may hold run logs (extension.ts: logFile.logFolders for the open project), for
   * TabContext.logFolders and the Logs tab. Absent in tests and older hosts: the Logs tab then lists none.
   */
  logFolders?(): string[];
  /** The tool's other log files (logFile.findOtherLogs), for TabContext.otherLogs and the Logs tab. */
  otherLogs?(): string[];
  /** The data folder and older data folders, for TabContext.logPlaces (Activity's "Logs and settings files"). */
  logPlaces?(): { data: string; legacy: readonly string[] };
}

/** Script errors a screen may report per panel load before the rest are dropped (a loop must not flood the log). */
const MAX_CLIENT_ERRORS = 50;

/** The remembered open (true) or closed (false) sections. */
export interface FoldStore {
  all(): Record<string, boolean>;
  set(id: string, open: boolean): void;
}

/**
 * What a Pause command did: "asked" a run to pause, found it "already" pausing, "failed" to write the pause
 * request, found "none" that can pause, or (Pause After This Language) found only runs on their "last"
 * language, which have no next language to pause before. Each has its own message in extension.ts.
 */
export type PauseAnswer = "asked" | "already" | "failed" | "none" | "last";

/** How telling each Pause answer is when several screens answer (ScreenHost.pauseRun keeps the highest). */
const PAUSE_RANK: Record<PauseAnswer, number> = { none: 0, last: 1, already: 2, failed: 2, asked: 3 };

/**
 * What the Keep Going command did: "kept" a run going (its Pause After This Language taken back), "failed"
 * to take it back (the pause file could not be removed), found the run "pausing" now (a plain Pause, which
 * cannot be taken back), or found "none" waiting to pause after a language.
 */
export type KeepGoingAnswer = "kept" | "failed" | "pausing" | "none";

/** What the Resume command did: "resumed" one run, the pick was "cancelled", or "none" was paused. */
export type ResumeAnswer = "resumed" | "cancelled" | "none";

/** One screen's panel and the tab it shows. */
interface Screen {
  section: SectionId;
  handle: PanelHandle;
  active: TabId;
  /** True once the screen said ready; messages before that would be lost. */
  ready: boolean;
}

/** True when `after` no longer writes something `before` did: all languages, or one of its languages. */
function stoppedWriting(before: { all: boolean; locales: string[] }, after: { all: boolean; locales: string[] } | null): boolean {
  // A run of every language covers whatever follows only while one such run is still live.
  if (before.all) {
    return !after?.all;
  }
  return before.locales.some((tag) => !after?.all && !after?.locales.includes(tag));
}

/**
 * What a dropped message was, for its log line: its "type" when it is a short word, else the JavaScript kind. Never
 * the message itself, which a page script made and may hold anything.
 */
function typeOf(raw: unknown): string {
  const type = raw && typeof raw === "object" ? (raw as Record<string, unknown>).type : undefined;
  // Only a plain short word is echoed into the log.
  return typeof type === "string" && /^[A-Za-z]{1,32}$/.test(type) ? `type ${type}` : `kind ${Array.isArray(raw) ? "list" : raw === null ? "null" : typeof raw}`;
}

/** True for the arguments of `engines ollama start`. */
function isOllamaStartArgs(args: readonly string[]): boolean {
  return START_OLLAMA_ARGS.every((arg, i) => args[i] === arg);
}

/** True for the data of a Try Again token of a failed automatic run. */
function isRetryRun(data: unknown): data is { kind: "retryRun"; runId: string } {
  return !!data && typeof data === "object" && (data as { kind?: unknown }).kind === "retryRun";
}

export class ScreenHost {
  /** The choices when no store was given: they last as long as this host. */
  private readonly localFolds: Record<string, boolean> = {};
  private readonly screens = new Map<SectionId, Screen>();
  private readonly versions = new Map<TabId, number>();
  /**
   * The JSON of the last frame posted per section and the last state posted per tab. Why: every check
   * result and progress tick re-posted the whole frame and the whole tab state even when nothing in
   * them changed, and the screen rebuilt the header spinner and the tab's cards each time, which
   * flickered the whole screen while checks ran. An identical message is now dropped here.
   */
  private readonly lastFrames = new Map<SectionId, string>();
  private readonly lastStates = new Map<TabId, string>();
  private readonly memory = new Map<TabId, Record<string, unknown>>();
  /** Runs that failed because Ollama was not running, for Run Again. */
  private readonly blocked = new BlockedRuns();
  /** The focus one tab handed another (TabContext.open), newest per receiving tab. */
  private readonly focuses = new Map<TabId, { seq: number; value: unknown }>();
  private focusSeq = 0;
  /** Tab -> the section a "go to" asked for and the screen was not sent yet. Sent once, so it is never replayed. */
  private readonly sections = new Map<TabId, string>();
  /** The JSON of the languages the live runs were last seen writing (runChanged), so tabs redraw only on a change. */
  private lastWriting = "null";
  /** Callbacks waiting for a screen to have no run under way (TabContext.whenIdle), by screen. */
  private readonly idleWaits = new Map<SectionId, Array<() => void>>();
  /** The writing clicks of writingActions that write the open project (TabContext.writingAction). */
  private readonly openWrites = new Set<TabContext>();

  /** When live runs or a writing click last ended, epoch milliseconds (TabContext.writeEndedAt). */
  private writeEnded: number | null = null;

  /** Contexts of clicks that started a write and have not ended yet (writingAction). */
  private readonly writingActions = new Set<TabContext>();
  /** Ended clicks, so a run a controller starts after its click returned holds nothing for good. */
  private readonly endedActions = new WeakSet<TabContext>();
  /** Script errors logged per screen since its last "ready" (MAX_CLIENT_ERRORS caps them). */
  private readonly clientErrors = new Map<SectionId, number>();
  readonly confirms: ConfirmStore;
  /** Standing tokens of one-click actions (Allow Changes and its undo); redeemed like a confirm. */
  readonly oneClicks: OneClickStore;
  /**
   * Op runs whose handler is running now (key: tab, op id and a sequence number): a direct question asked by that run is
   * redeemed at once, not drawn. Bug fix: the set was keyed by tab, so a second op of the same tab that finished first
   * removed the first op's entry, and the first op's direct question was then drawn as a flashing card.
   */
  private readonly directOps = new Set<string>();
  /** Counts op runs, so two runs of the same op on one tab have different keys. */
  private opSeq = 0;
  readonly refs: RefStore;
  private readonly subscriptions: { dispose(): void }[] = [];

  constructor(private readonly deps: ScreenHostDeps) {
    this.confirms = new ConfirmStore(deps.newId);
    this.oneClicks = new OneClickStore(deps.newId);
    this.refs = new RefStore(deps.newId);
    // A finished check changes counts and the header everywhere, and the tabs that show it.
    this.subscriptions.push(deps.scheduler.onResult((result) => this.checkChanged(result.kind)));
    // Progress only changes the "Checking again" line of screens that show the kind.
    this.subscriptions.push(deps.scheduler.onProgress((kind) => this.progressChanged(kind)));
  }

  // ---- outside calls ---------------------------------------------------------------

  /**
   * Open a screen at a tab (a sidebar entry, a command, a link). A screen id opens its current tab.
   *
   * `focus` is the one way to open a tab at one item, whoever asks: the openScreen command's second
   * argument (the hover in code, a screen's link), or another tab's ctx.open(). Integrator merge of
   * three parallel versions (W2-1 op "select", W2-2 ctx.focus(), W2-3 controller.focus()): with a tab
   * id, the focus is stored for ctx.focus() and handed to the controller's focus(), then the tab is
   * drawn again. It is ignored for a screen id, which names no single tab. Untrusted shape: each tab
   * checks it.
   */
  open(target: SectionId | TabId, focus?: unknown, opts: OpenOptions = {}): void {
    // Style guide 7.16: a call that does not carry a person's click shows the screen without taking focus.
    const preserveFocus = opts.byClick === false;
    // The Issues screen is the History filter of Problems: an old link or command opens it there, asking for that view.
    if (target === "issues") {
      target = "problems";
      focus = { ...(focus && typeof focus === "object" && !Array.isArray(focus) ? focus as Record<string, unknown> : {}), history: true };
    }
    const section = isTabId(target) ? sectionOf(target) : target;
    const screen = this.screens.get(section);
    const tab = isTabId(target) ? target : screen?.active || firstTab(section);
    if (isTabId(target) && focus !== undefined && focus !== null) {
      // A named section ("tab:languages#files") is the screen's to open; kept until the screen can take it.
      const named = (focus as { section?: unknown }).section;
      if (typeof named === "string" && /^[\w-]{1,40}$/.test(named)) {
        this.sections.set(tab, named);
      }
      // Stored before the tab opens, so the tab's first state already applies it.
      this.focusSeq += 1;
      this.focuses.set(tab, { seq: this.focusSeq, value: focus });
      const controller = this.controller(tab);
      try {
        controller.focus?.(focus, this.ctx(tab, false, null));
      } catch (err) {
        // A tab that cannot read the focus still opens.
        this.deps.log(`focus ${tab}: ${String((err as Error)?.message || err)}`);
      }
      // An already-open tab gets its state again, so the new focus shows without a switch.
      this.sendTab(tab);
    }
    if (screen) {
      screen.handle.reveal(preserveFocus);
      if (screen.active !== tab) {
        this.switchTo(screen, tab);
      }
      return;
    }
    const handle = this.deps.factory.create(section, this.title(section), {
      // message() has its own catch; safe() is the backstop so a rejection can never go unhandled.
      message: (raw) => void safe(`screen ${section} message`, () => this.message(section, raw), { what: this.deps.t("The last action did not finish.") }),
      disposed: () => this.closed(section),
      visibility: () => this.updateVisible(),
    }, preserveFocus);
    this.screens.set(section, { section, handle, active: tab, ready: false });
  }

  /**
   * Open a tab and press one of its own buttons, as the screen's op message does (W4: the sidebar's play icon on the
   * Translate row). An op is never a click with the go-ahead: Translate's op opens the same inline question as its
   * button, so the run still starts only from a click on the screen.
   */
  async press(tab: TabId, op: string): Promise<void> {
    this.open(tab);
    // The anchor puts the question in the card that owns the button, as the button's own op does.
    const ctx = this.ctx(tab, false, null, this.anchorOf(tab, op, undefined));
    // act() reports a tab's failure in its card; safe() reports anything act() itself throws (an unreachable path today).
    await safe(`press ${tab}.${op}`, () => this.act(ctx, () => this.controller(tab).handle(op, undefined, ctx)),
      { what: this.deps.t("The button did not finish."), quiet: true });
  }

  /**
   * W8 (UX redesign D5): open a tab and act on one of its one-click buttons as a click on it would, for a click the
   * extension itself received on a row it drew (the sidebar's play icon). The tab's state is worked out first, so
   * the controller issues the token for what it offers now; the token then goes through the same redemption as the
   * screen's own click (OneClickStore: issued here, used once). False when the tab offers no such button now (the
   * gear option "Ask before every file change", a paused run, a blocked step): the caller falls back to press().
   */
  clickOneClick(tab: TabId, key: string): boolean {
    this.open(tab);
    try {
      this.controller(tab).state(this.ctx(tab, false, null));
    } catch (err) {
      // A state that cannot be worked out offers no button: the caller's fallback still gives a visible outcome.
      this.deps.log(`one click ${tab}: ${String((err as Error)?.message || err)}`);
      return false;
    }
    const token = this.oneClicks.current(tab, key);
    // No standing token: nothing this click may act on.
    if (!token) {
      return false;
    }
    // Not awaited: the click's action is the whole run, which reports through its own run bar for as long as it goes
    // (as a screen's own click is handled). The token is redeemed synchronously inside message(), so a second click
    // right after this one already finds it spent.
    void safe(`one click ${tab}.${key}`, () => this.message(sectionOf(tab), { type: "confirm", tab, confirmId: token }),
      { what: this.deps.t("The sidebar button did not finish.") });
    return true;
  }

  /** What stands between a tab and its main act (TabController.gate), for the sidebar; null when the tab gives none. */
  gate(tab: TabId): TabGate | null {
    try {
      return this.controller(tab).gate?.(this.ctx(tab, false, null)) ?? null;
    } catch {
      // A gate that cannot be worked out offers no play icon and names no step; the row keeps its count.
      return null;
    }
  }

  /** Recheck what a screen shows (the header's Refresh icon, or the command). No section: every open screen. */
  refresh(section?: SectionId): void {
    for (const screen of this.screens.values()) {
      if (!section || screen.section === section) {
        this.forceChecks(screen.active);
      }
    }
  }

  /** Stop the run of a screen (the command); no section stops every running one. True when one stopped. */
  stopRun(section?: SectionId): boolean {
    let stopped = false;
    for (const s of section ? [section] : SECTION_IDS) {
      const run = this.deps.runs.state(s);
      if (run?.phase === "running") {
        stopped = this.deps.runs.stop(run.id) || stopped;
      }
    }
    return stopped;
  }

  /**
   * Pause the running translation run of a screen (the command); no section asks every screen. Fix: Pause
   * existed only on the run bar, while Stop is also a command (palette and the Run menu), so a run started
   * from a hidden screen could be stopped but not paused. `at` "language" is Pause After This Language.
   */
  pauseRun(section?: SectionId, at: PauseAt = "now"): PauseAnswer {
    // Fix (review): one "false" stood for "nothing to pause", "already pausing" and "the pause file could not
    // be written", so the command said "Nothing to pause" for all three. Each now has its own answer.
    let answer: PauseAnswer = "none";
    /** Keep the most telling answer over several screens: asked, then already or failed, then last, then none. */
    const note = (next: PauseAnswer) => {
      answer = PAUSE_RANK[next] > PAUSE_RANK[answer] ? next : answer;
    };
    for (const s of section ? [section] : SECTION_IDS) {
      const run = this.deps.runs.state(s);
      // Only a pausable run that is going can pause; the run service refuses the rest anyway.
      if (run?.phase !== "running" || !run.pausable) {
        continue;
      }
      // Pause was already pressed (or, for Pause After This Language, either kind was): nothing more to ask.
      if (run.pausing || (at === "language" && run.pauseAfterLanguage)) {
        note("already");
        continue;
      }
      // Pause After This Language on a run with no further language: there is no language end to wait for.
      if (at === "language" && !((run.languages ?? 0) > 1)) {
        note("last");
        continue;
      }
      // A running, not yet pausing run the service still refused: the pause request file was not written.
      note(this.deps.runs.pause(run.id, at) ? "asked" : "failed");
    }
    return answer;
  }

  /**
   * Keep Going (the command): take back Pause After This Language on the running runs that wait for their
   * language's end; no section asks every screen. A run that already paused shows its paused bar instead.
   */
  keepGoingRun(section?: SectionId): KeepGoingAnswer {
    let answer: KeepGoingAnswer = "none";
    // Keep the most telling answer over several screens: kept, then failed or pausing, then none.
    const rank: Record<KeepGoingAnswer, number> = { none: 0, pausing: 1, failed: 2, kept: 3 };
    const note = (next: KeepGoingAnswer) => {
      answer = rank[next] > rank[answer] ? next : answer;
    };
    for (const s of section ? [section] : SECTION_IDS) {
      const run = this.deps.runs.state(s);
      if (run?.phase !== "running") {
        continue;
      }
      // Fix (review): a plain Pause pressed at the same moment made the answer "could not be taken back, so
      // the run pauses after this language", which was wrong: it pauses now. Its own answer says so.
      if (run.pausing) {
        note("pausing");
        continue;
      }
      // Only a run with Pause After This Language pending has anything to take back.
      if (!run.pauseAfterLanguage) {
        continue;
      }
      // Refused: the state is read again, since a plain Pause may have replaced the request meanwhile.
      note(this.deps.runs.keepGoing(run.id) ? "kept" : this.deps.runs.state(s)?.pausing ? "pausing" : "failed");
    }
    return answer;
  }

  /** The paused translation runs waiting for Resume, of one screen or of every screen. */
  pausedRuns(section?: SectionId): RunState[] {
    const out: RunState[] = [];
    for (const s of section ? [section] : SECTION_IDS) {
      // pausedState is optional on the test doubles of the run service; no paused run means nothing to do.
      const paused = this.deps.runs.pausedState?.(s);
      if (paused) {
        out.push(paused);
      }
    }
    return out;
  }

  /**
   * Resume one paused translation run (the command); the command is the owner's own click, as Resume on the
   * paused bar is. Fix (review): the command used to resume every paused run at once and threw the outcome
   * away, so a refusal showed only on a paused bar nobody could see. Now exactly one run resumes: the only
   * one, or the one `choose` returns (extension.ts: a quick pick, not a modal) when several wait. Its screen
   * opens first, so the resumed run's bar, or the refusal on its paused bar, is in view.
   */
  async resumeRun(section?: SectionId, choose?: (runs: RunState[]) => Promise<RunState | undefined>): Promise<ResumeAnswer> {
    const waiting = this.pausedRuns(section);
    if (!waiting.length) {
      return "none";
    }
    // Several waiting and a chooser: the owner picks; without one (tests, older hosts) the first is taken.
    const run = waiting.length > 1 && choose ? await choose(waiting) : waiting[0];
    // The pick was dismissed: closing the list is the outcome, nothing resumes.
    if (!run) {
      return "cancelled";
    }
    // Fix: the list stays open while runs move on; a run resumed from its bar or dropped by a new run
    // meanwhile was still opened and resumed. Only a run still waiting is resumed; else there is none.
    if (!this.pausedRuns(section).some((r) => r.id === run.id)) {
      return "none";
    }
    this.open(run.tab);
    // Fix (review): a translation run or redo is drawn by the sidebar's Translate section, not on the screen just
    // opened, so the resumed run (or the refusal and its Show It on the paused row) was out of view. The sidebar's run
    // row of this run (a resumed run keeps its id) is selected too, so the click's outcome is in sight. Through
    // executeCommand, so tests see the call.
    if (sidebarRun(run)) {
      void safe("show resumed run", () => this.deps.executeCommand(SHOW_RUN_COMMAND, run.id),
        { what: this.deps.t("The resumed run could not be shown in the sidebar."), severity: "warning" });
    }
    // Not awaited: the promise settles only when the resumed run ends. Its outcome shows in the sidebar's run rows
    // (a translation) or on the screen just opened (run bar, or the refusal beside Resume on the paused bar).
    void safe(`resume run ${run.tab}`, () => this.deps.runs.resume(run.id),
      { what: this.deps.t("The paused run could not be resumed."), todo: this.deps.t("Press Resume again, or start the run again.") });
    return "resumed";
  }

  /**
   * True when a run on `section` would not be refused as busy: no run under way on that screen, and no
   * approval change under way on any screen (the two causes of a "busy" refusal in RunService.start).
   * Hardening: only the screen itself was checked, so a refusal caused by another screen's run was retried
   * while that run still went on (and stayed refused).
   */
  private idle(section: SectionId): boolean {
    return this.deps.runs.state(section)?.phase !== "running" && !this.deps.runs.approvalUnderWay?.();
  }

  /**
   * Answer the waits of every screen that is idle now. Deferred to the next turn (fix, adversarial review):
   * answered inside the run service's change call, a callback that starts a run re-entered RunService while
   * the ending run was still being finished. Each wait is answered once; a failing callback stops no other.
   */
  private answerIdle(): void {
    setImmediate(() => {
      for (const section of [...this.idleWaits.keys()]) {
        // Still busy (or busy again by the time this runs): the waits stay for the next run's end.
        if (!this.idle(section)) {
          continue;
        }
        const waits = this.idleWaits.get(section) ?? [];
        this.idleWaits.delete(section);
        for (const callback of waits) {
          try {
            callback();
          } catch {
            // A tab's callback that throws is its own failure; the screen goes on.
          }
        }
      }
    });
  }

  /** The run service changed a screen's run bar; the frame carries it. */
  runChanged(section: SectionId): void {
    // Activity lists every screen's runs, so any run change redraws it where it is shown (an unchanged state posts
    // nothing). Its rows change numbers in place (style guide 7.16).
    this.sendTab("activity", true);
    // Status shows the time left and Finish's progress; the run's numbers change both.
    this.sendTab("status", true);
    // W7: the home draws the finished state of a translation or redo (its verdict, next step and Undo This Run) from
    // the run itself, whichever tab started it, so its state is sent again when a run of the Translate screen ends.
    if (section === "run" && !this.deps.runs.busy(section)) {
      this.sendTab("translate", true);
    }
    if (this.deps.runs.busy(section)) {
      // A new run is a new event: an "out of date" line from an earlier click no longer says anything.
      this.dropStaleNotes();
      this.sendFrame(section);
      // A run that starts is the one that begins writing languages: the other tabs must hear of it here too.
      this.liveRunsChanged();
      return;
    }
    this.sendFrame(section);
    this.liveRunsChanged();
  }

  /** What follows from a change of the live runs, whether or not the changed screen is still busy. */
  private liveRunsChanged(): void {
    // A run on any screen changed: waits of screens now idle are answered (a run elsewhere can be the cause).
    if (this.idleWaits.size) {
      this.answerIdle();
    }
    // Fix (review): a language row says a run works on it from the run service's live runs (TabContext.writing),
    // which a run on another screen or a resumed run also changes. When the languages being written change,
    // the open tabs get their state again (an identical state is dropped, so this costs no repaint).
    const now = this.deps.runs.writing?.() ?? null;
    const writing = JSON.stringify(now);
    if (writing !== this.lastWriting) {
      // A language that stopped being written (or the last run ending) is an end Finish must read Git after.
      if (this.lastWriting !== "null" && safe("screen writing state", () => stoppedWriting(JSON.parse(this.lastWriting), now),
        { what: this.deps.t("The list of languages being written could not be read back."), quiet: true, severity: "warning" })) {
        // JSON.parse here reads this class's own stringify of the previous state; a failure is reported by safe() with
        // its source named and counts as "nothing stopped".
        this.writeEnded = Date.now();
      }
      this.lastWriting = writing;
      for (const screen of this.screens.values()) {
        this.sendTab(screen.active, true);
      }
    }
  }

  /** Another folder is the project: drop questions, tokens and memory of the old one, redraw. */
  projectChanged(): void {
    // Writes and ends seen in the old project say nothing about the new one's files.
    this.writeEnded = null;
    this.openWrites.clear();
    this.lastWriting = "null";
    this.confirms.clear();
    // Fix (review): a re-read waiting for an idle screen belongs to the old project; it must never run.
    this.idleWaits.clear();
    // A one-click token names the old project's approval; it must not act on the new one.
    this.oneClicks.clear();
    this.refs.clear();
    this.memory.clear();
    this.blocked.clear();
    // A filter handed over for the old project's languages means nothing in the new one.
    this.focuses.clear();
    for (const screen of this.screens.values()) {
      this.sendFrame(screen.section);
      this.sendTab(screen.active);
    }
  }

  /** An option or the developer flag changed: screens start again with init. */
  optionsChanged(): void {
    for (const screen of this.screens.values()) {
      this.sendInit(screen);
    }
  }

  /**
   * Say one line on a tab's run bar for a click that came from outside the page (a toolbar or palette command that found
   * nothing to open): the toast alone left a click on a card's own Open Logs button with no outcome in the card.
   */
  notice(tab: TabId, label: string, line: string): void {
    this.deps.runs.report(tab, label, line);
  }

  /**
   * What every screen holds, for Save Diagnostics: which are open, their headers, and each tab's full state as the page
   * would get it now, also of tabs that were never opened. One part per tab, so a tab whose state cannot be built
   * shows its error and leaves the others whole.
   */
  diagnostics(): { id: string; title: string; read(): unknown }[] {
    const sections = SECTION_IDS;
    return [
      { id: "screens", title: "Screens", read: () => ({
        open: [...this.screens.values()].map((s) => ({ screen: s.section, tab: s.active, visible: s.handle.visible, loaded: s.ready })),
        headers: Object.fromEntries(sections.map((s) => [s, this.frame(s)])),
        remembered: Object.fromEntries(this.memory),
        sections_open_or_closed: this.deps.folds?.all() ?? this.localFolds,
        page_errors: Object.fromEntries(this.clientErrors),
      }) },
      ...sections.flatMap((s) => visibleTabs(s)).map((tab) => ({ id: `screen_${tab}`, title: `Screen ${tab}`,
        read: () => this.controller(tab).state(this.lookingAt(tab)) })),
    ];
  }

  /**
   * A tab's context for reading its state without touching the screen: no check starts, no token is issued or retired
   * (a click on the open page must still work), what the tab remembers is a copy, and a file is its path, not a token.
   */
  private lookingAt(tab: TabId): TabContext {
    const ctx = this.ctx(tab, false, null);
    return { ...ctx, memory: { ...ctx.memory }, requestCheck: () => undefined, refresh: () => undefined, whenIdle: () => undefined,
      ref: (file, line) => (line ? `${file}:${line}` : file), oneClick: (key) => `action ${key}` };
  }

  /** The sections with an open panel (for tests and the status bar). */
  openSections(): SectionId[] {
    return [...this.screens.keys()];
  }

  /** The tab a screen shows, or null when it is not open. */
  activeTab(section: SectionId): TabId | null {
    return this.screens.get(section)?.active || null;
  }

  dispose(): void {
    // Fix (review): no waiting re-read may start a run for a closed panel.
    this.idleWaits.clear();
    this.subscriptions.forEach((s) => s.dispose());
    for (const screen of [...this.screens.values()]) {
      screen.handle.dispose();
    }
    this.screens.clear();
  }

  // ---- messages from a screen --------------------------------------------------------

  /**
   * One message from a screen's webview. Malformed messages are dropped, but never silently (owner: "there's
   * practically no logging happening"): each drop leaves a line in the extension log naming the message type, so a
   * button that did nothing can be traced. The message itself is not logged: it may hold anything a page script sent.
   */
  async message(section: SectionId, raw: unknown): Promise<void> {
    const screen = this.screens.get(section);
    // A message from a panel this host no longer has (closed while the message was in flight).
    if (!screen) {
      this.deps.log(`screen ${section}: message dropped, the panel is closed (${typeOf(raw)})`);
      return;
    }
    const m = parseFromScreen(raw);
    // A shape contract C-B does not allow: a defect in a screen script, or a forged message.
    if (!m) {
      this.deps.log(`screen ${section}: malformed message dropped (${typeOf(raw)})`);
      return;
    }
    // Fix: a button that leads to another screen's tab (Activity's Open Project) did nothing, because its switchTab was
    // dropped below. Showing a tab changes nothing, so the click opens the screen that holds it.
    if (m.type === "switchTab" && sectionOf(m.tab) !== section) {
      this.open(m.tab);
      return;
    }
    // Any other message naming a tab of another screen is not from this screen's own controls.
    if ("tab" in m && sectionOf(m.tab) !== section) {
      this.deps.log(`screen ${section}: ${m.type} for tab ${m.tab} of another screen dropped`);
      return;
    }
    try {
      await this.dispatch(screen, m);
    } catch (err) {
      // Whatever failed, the click gets a visible line instead of nothing.
      const line = String((err as Error)?.message || err).split("\n")[0];
      this.deps.log(`screen ${section}: ${m.type} failed: ${line}`);
      const tab = "tab" in m ? m.tab : screen.active;
      // The one facility: structured entry (with the whole stack) in the Output channel and errors.log, and a notification
      // in plain words. The card below still says it where the control was clicked, as the UI rules require.
      reportError(`screen ${section} ${m.type}${m.type === "op" ? ` ${m.tab}.${m.op}` : ""}`, err,
        { what: this.deps.t("The last action did not finish.") });
      // Reported in the card of the clicked control, not at the top of the screen. The card carries
      // the error's own line (cleaned) and what to do; the full text stays in the extension log above.
      // An open (log or link) that threw is said in the card of the link clicked (the screen names it), not at the top.
      const anchor = m.type === "op" ? this.anchorOf(m.tab, m.op, m.args)
        : m.type === "openLog" || m.type === "openRef" ? m.anchor ?? null : null;
      const detail = ended(cleanDetail(line));
      this.deps.runs.report(tab, this.deps.t("Action"), detail
        ? this.deps.t("The action did not finish: {detail} Press the button again.", { detail })
        : this.deps.t("The action did not finish. Press the button again."), anchor);
      this.sendTab(tab);
    }
  }

  /**
   * A click on a link or Open Log that found nothing to open: one line in the clicked control's card (`anchor`; the
   * screen's run bar when the card has no slot), with the button that clears it when there is one, so the click is
   * never without a visible outcome.
   */
  private reportGone(screen: Screen, line: string, anchor: string | null, fix?: RunFix): void {
    this.deps.runs.report(screen.active, this.deps.t("Open"), line, anchor, fix);
  }

  /**
   * A token for every existing file or folder named in what is about to be sent, so the screen can make each
   * one a link (pathLinks.ts, style guide 7.15). Absent when nothing names one, which keeps the message as it was.
   */
  private links(view: unknown): { links?: Record<string, string> } {
    const found = findPathLinks(view, this.deps.project()?.folder ?? null);
    return found.length ? { links: Object.fromEntries(found.map((l) => [l.text, this.refs.issue(l.file)])) } : {};
  }

  /**
   * Copy Path: the absolute path of a file or folder on the clipboard. The button already shows "Copied"; a clipboard
   * that refuses is the exception, said in the clicked control's card (never silent) with what to do.
   */
  private async copyPathOf(screen: Screen, file: string, anchor: string | null): Promise<void> {
    try {
      if (!this.deps.copyText) {
        throw new Error("no clipboard in this host");
      }
      await this.deps.copyText(file);
    } catch (err) {
      this.deps.log(`screen ${screen.section}: copy path failed: ${String((err as Error)?.message || err)}`);
      this.reportGone(screen, this.deps.t("The path could not be copied. Open the file instead and copy its path from the editor tab."), anchor);
    }
  }

  private async dispatch(screen: Screen, m: FromScreen): Promise<void> {
    switch (m.type) {
      case "ready":
        screen.ready = true;
        // A new page load gets a new allowance of script error lines.
        this.clientErrors.delete(screen.section);
        this.sendInit(screen);
        this.tabOpened(screen.active);
        return;
      case "switchTab":
        this.switchTo(screen, m.tab);
        return;
      case "refresh":
        this.forceChecks(screen.active);
        return;
      case "stopCheck":
        this.stopChecks(screen.active);
        return;
      case "stop":
        this.deps.runs.stop(m.runId);
        return;
      case "pause":
        // The bar shows "Pausing..." from the run's own state; a stale click changes nothing. `at` "language"
        // is the bar's Pause After This Language.
        this.deps.runs.pause(m.runId, m.at ?? "now");
        return;
      case "keepGoing":
        // The bar's Keep Going; a refusal sends the state back (pauseRefused), so the bar never sticks.
        this.deps.runs.keepGoing(m.runId);
        return;
      case "resume":
        // Not awaited: the resumed run reports through the run bar for as long as it goes.
        void safe("resume run from bar", () => this.deps.runs.resume(m.runId),
          { what: this.deps.t("The paused run could not be resumed."), todo: this.deps.t("Press Resume again, or start the run again.") });
        return;
      case "openLog": {
        const log = this.deps.runs.logOf(m.runId);
        if (log) {
          // Copy Path beside Open Log: same log, its path on the clipboard instead of an editor tab.
          await (m.copy ? this.copyPathOf(screen, log, m.anchor ?? null) : this.deps.openFile(log));
          return;
        }
        // Fix: the screen no longer offers Open Log on a row whose log file is gone (activity.ts logGone), so this is
        // only a race (the file went between the draw and the click). The line is said in the clicked row (m.anchor),
        // never as a job and never sending the person to another screen: the tab is drawn again, and the row then shows
        // "Log removed or moved" with the logs that remain listed under it.
        this.deps.log(`screen ${screen.section}: Open Log for run ${m.runId}, which has no log any more`);
        this.reportGone(screen, this.deps.t("This log was just removed or moved, so it did not open. The row now lists the logs that remain."),
          m.anchor ?? null);
        this.sendTab(screen.active);
        return;
      }
      case "openRef": {
        const ref = this.refs.resolve(m.ref);
        if (ref) {
          // Copy Path beside the opener: the same file's path on the clipboard (the line number is not part of it).
          await (m.copy ? this.copyPathOf(screen, ref.file, m.anchor ?? null) : this.deps.openFile(ref.file, ref.line));
          return;
        }
        // Fix: an unknown token (the screen was drawn before the extension restarted, or a forged message) opened
        // nothing with no word. The click now says so on the run bar, and the tab is drawn again with fresh tokens.
        this.deps.log(`screen ${screen.section}: open link with an unknown token dropped`);
        this.reportGone(screen, this.deps.t("This link is out of date, so nothing opened. The screen was drawn again; press the link once more."),
          m.anchor ?? null);
        this.sendTab(screen.active);
        return;
      }
      case "clientError": {
        // A broken screen script leaves a line in the extension log (never on the screen), capped per page load.
        const seen = (this.clientErrors.get(screen.section) ?? 0) + 1;
        this.clientErrors.set(screen.section, seen);
        if (seen <= MAX_CLIENT_ERRORS) {
          const where = m.source ? ` (${m.source}${m.line !== null ? `:${m.line}` : ""})` : "";
          // Through the one facility: Output channel, errors.log and a plain-words notification (identical repeats are
          // counted there). The screen itself shows nothing: a page script that failed has no card of its own to draw in.
          reportError(`screen ${screen.section} script${m.context ? ` ${m.context}` : ""}`, new Error(`${m.message}${where}`),
            { what: this.deps.t("A Saropa screen hit a script error, so part of it may not respond."),
              todo: this.deps.t("Close the screen and open it again. If it keeps happening, open [the log](log:last) and report it."),
              // Bug fix: the throttle keyed on the whole message, source and line included, so one error with a changing
              // number ("row 17", a new line number after a reload) raised a toast every time. The key drops digits.
              throttleKey: `${m.message}`.replace(/\d+/g, "#"),
              ...(m.stack ? { stack: m.stack } : {}) });
        } else if (seen === MAX_CLIENT_ERRORS + 1) {
          // Said once, so the log shows the errors went on without holding every one of them.
          this.deps.log(`screen ${screen.section}: more script errors; the rest of this page load is not logged`);
        }
        return;
      }
      case "op": {
        // The last click's error line goes with a new click (optional on run service test doubles).
        if (this.deps.runs.clearClickLine?.(sectionOf(m.tab))) {
          this.sendFrame(sectionOf(m.tab));
        }
        // Remove protection and its Undo belong to the read-only sentence every tab draws, not to one tab.
        if (m.op === UNPROTECT_OP || m.op === UNDO_UNPROTECT_OP) {
          await this.act(this.ctx(m.tab, false, null), () => handleProtection(m.op, this.ctx(m.tab, false, null), m.args));
          this.sendTab(m.tab);
          return;
        }
        // The anchor names the card that owns the control: its run bar and confirmation open there.
        const opKey = `${m.tab}:${m.op}:${++this.opSeq}`;
        const ctx = this.ctx(m.tab, false, null, this.anchorOf(m.tab, m.op, m.args), null, opKey);
        // While this op runs, a direct question is not drawn: it is redeemed below, so showing it would flash a card.
        const heldBefore = this.confirms.directId(m.tab);
        // The tab's state version before the op, to tell below whether the op's answer reached the page.
        const versionBefore = this.versions.get(m.tab) || 0;
        this.directOps.add(opKey);
        try {
          await this.act(ctx, () => this.controller(m.tab).handle(m.op, m.args, ctx));
        } catch (err) {
          // The question was not drawn while the op ran; draw it now so a failed op never leaves a hidden prompt.
          this.directOps.delete(opKey);
          this.sendTab(m.tab);
          throw err;
        } finally {
          this.directOps.delete(opKey);
        }
        // Owner ruling: a reversible action's button click is the go-ahead. The op asked a direct question, so it
        // is redeemed now as the confirm click (id issued by this host, used once); the run bar shows progress and
        // Stop in the card. A failed handler leaves any direct question open and drawn (never a hidden prompt).
        const directId = this.confirms.directId(m.tab);
        // Only a question this op asked: an older direct one (re-asked by Run Again) waits for its own click.
        if (directId && directId !== heldBefore && this.controller(m.tab).confirm) {
          await this.dispatch(screen, { type: "confirm", tab: m.tab, confirmId: directId });
        } else if (directId) {
          this.sendTab(m.tab);
        } else if ((this.versions.get(m.tab) || 0) === versionBefore) {
          // Fix (review): an op that refused or changed nothing (a switch the tool would not turn on, a pick it kept)
          // sent no state, so the control the page had already flipped to Saving stayed flipped and disabled until some
          // later check redrew the tab. A click's answer always arrives: the state as it is now ends the busy look
          // and puts the control back to what is true.
          this.sendTab(m.tab);
        }
        return;
      }
      case "confirm": {
        const controller = this.controller(m.tab);
        // The open confirm bar's id first. It was issued by this host for this tab and is used once.
        // A tab without confirm() has no bars of its own, so nothing of its own is taken.
        const request = controller.confirm ? this.confirms.take(m.tab, m.confirmId) : null;
        if (request && controller.confirm) {
          this.sendTab(m.tab);
          const ctx = this.ctx(m.tab, true, request.data, request.anchor ?? null, request);
          await this.act(ctx, () => controller.confirm!(m.confirmId, ctx));
          return;
        }
        // Else a one-click button's standing token (OneClickStore), also issued here for this tab.
        // Fix (owner bug report): Start Ollama is offered by the host on every tab's cause cards and run
        // bar, so its token is redeemed here even on a tab whose controller has no confirm() of its own.
        const one = this.oneClicks.take(m.tab, m.confirmId);
        if (one?.kind === "act" && (controller.confirm || isStartOllama(one.data) || isRetryRun(one.data))) {
          // This redraw already shows the action as busy (its token is spent), so a second click on
          // the same button cannot start it again while it runs.
          this.sendTab(m.tab);
          try {
            if (isStartOllama(one.data)) {
              // One handler for every screen: the start runs here, not in each tab's controller.
              await this.startOllamaFrom(m.tab, one.key, one.data);
            } else if (isRetryRun(one.data)) {
              // Handled by the host: the run has no tab of its own to confirm it.
              this.deps.runs.retry(one.data.runId);
            } else if (isRunAgain(one.data)) {
              // Only asks the question again: the context is not a click, so nothing can start from it.
              await this.askAgain(m.tab, one.key, one.data);
            } else {
              // The one-click button's own card (anchor op "oneClick", args the button's key) shows the
              // run bar of its action, so Allow Changes or a row's switch reports beside itself.
              const ctx = this.ctx(m.tab, true, one.data, this.anchorOf(m.tab, "oneClick", one.key));
              await this.act(ctx, () => controller.confirm!(m.confirmId, ctx));
            }
          } finally {
            // Retired even when the action threw, so the button never stays busy for good.
            this.oneClicks.settle(m.tab, one.key, m.confirmId);
            this.sendTab(m.tab);
            // Fix (review): the run bar of a failed start was drawn while the token was still spent, so its
            // Start Ollama stayed dead until some check redrew the frame. The frame goes out again now.
            this.resendFrame(screen.section);
          }
          return;
        }
        // "busy" (its run is still under way), "stale" (flagged: the tab now says nothing changed) or
        // an id this host never issued (forged): nothing runs, the tab is redrawn as it is now.
        if (one?.kind === "stale") {
          // A stale Fix All or Fix N click only redrew: the tab says in that card that nothing ran.
          controller.stale?.(one.key, this.ctx(m.tab, false, null, this.anchorOf(m.tab, "oneClick", one.key)));
        }
        this.sendTab(m.tab);
        // A run bar button waits busy for a new frame; an unchanged one would be dropped (lastFrames).
        if (one) {
          this.resendFrame(screen.section);
        }
        return;
      }
      case "cancelConfirm":
        this.confirms.cancel(m.tab, m.confirmId);
        this.sendTab(m.tab);
        // A run bar's Run Again was hidden while its question was open; it comes back.
        this.sendFrame(screen.section);
        return;
      case "service": {
        const reply = await this.deps.services.call(m.id, m.name, m.request);
        screen.handle.post(reply);
        return;
      }
      case "command":
        if (m.copy) {
          // Copy Path beside an opener command: its twin command copies the path the opener would open. An opener
          // with no twin is said in the card (never a silent click).
          const twin = COPY_TWIN_COMMANDS[m.command];
          if (twin) {
            await this.deps.executeCommand(twin);
          } else {
            this.reportGone(screen, this.deps.t("This item has no path to copy."), null);
          }
          return;
        }
        // The result of Save Diagnostics is said on the screen it was pressed on, so the host names that tab.
        if (m.command === SAVE_DIAGNOSTICS_COMMAND) {
          await this.deps.executeCommand(m.command, screen.active);
          return;
        }
        // args were checked by parseFromScreen: openScreen's target and focus, else none.
        await this.deps.executeCommand(m.command, ...m.args);
        return;
      case "fold":
        // Nothing is redrawn: the screen already shows the choice.
        if (this.deps.folds) {
          this.deps.folds.set(m.id, m.open);
        } else {
          this.localFolds[m.id] = m.open;
        }
        return;
    }
  }

  /**
   * W7: the background helper's jobs changed (a status poll), so the home's "Also running" is drawn again. An unchanged
   * state is dropped by sendTab, so a poll that changed nothing posts nothing.
   */
  helperChanged(): void {
    this.sendTab("translate", true);
    // Activity shows the helper's line, so every poll that changed it redraws the tab.
    this.sendTab("activity", true);
    // Status shows the time left of a background job.
    this.sendTab("status", true);
    // Finish says when a helper job is writing this project's files, so it follows the jobs too.
    this.sendTab("finish", true);
    // Setup > Projects badges the row whose job is running (jobs.v2 project), so it follows the same polls.
    this.sendTab("projects", true);
  }

  /** The installed version changed under this window: every open screen takes its header and tab again. */
  outdatedChanged(): void {
    for (const screen of this.screens.values()) {
      this.sendFrame(screen.section);
      this.sendTab(screen.active);
    }
  }

  // ---- sending ---------------------------------------------------------------------

  private title(section: SectionId): string {
    return this.deps.t("Saropa Translate: {section}", { section: sectionLabel(section, this.deps.t) });
  }

  /** The frame of a screen: project, freshness, recheck line, run bar, tab counts. */
  frame(section: SectionId): Frame {
    const screen = this.screens.get(section);
    const active = screen?.active || firstTab(section);
    const result = this.headerResult(active);
    const checkedAt = result ? (result.ok ? result.at : result.lastGood?.at || null) : null;
    // The activity line (plan 5.6): the same pick and words as the status bar (activity.ts).
    const runningKind = leadingCheck(this.shownKinds(active), this.deps.scheduler);
    const rechecking: Frame["rechecking"] = runningKind ? checkActivity(runningKind, this.deps.scheduler.progress(runningKind),
      this.deps.scheduler.runningSince(runningKind), this.deps.t, this.deps.scheduler.step?.(runningKind)) : null;
    const frame: Frame = {
      project: this.deps.project(),
      checkedAt,
      rechecking,
      // A spinner ends in "Checked {time}" or in this failure line; never in silence.
      failed: rechecking ? null : this.failedCheck(active, checkedAt ? result!.kind : null),
      run: this.screenRun(this.deps.runs.state(section)),
      // A paused run waits beside any other run of the screen (its own bar, with Resume and Stop).
      paused: this.deps.runs.pausedState?.(section) ?? null,
      tabs: visibleTabs(section).map((id) => this.tabCount(id)),
    };
    // The one count in the header of the project's screens (Translate, Check), from the last good project check.
    const project = this.deps.scheduler.get("project");
    const counted = section === "run" || section === "audit"
      ? coverageOf(project?.data ?? project?.lastGood?.data) : null;
    if (counted) {
      frame.coverage = coverageDetail(this.deps.t, (n) => n.toLocaleString("en-US"), counted);
    }
    // A click that failed while a run holds the run bar: its own line, added only while there is one.
    const clicked = this.deps.runs.clickLine?.(section);
    if (clicked) {
      frame.clickLine = this.screenRun(clicked);
    }
    // The shared first-check words (kit.holdFirstChecks): held for focus, or the project check. Added only when
    // true, so the frame of a window with nothing held stays exactly as before.
    const shown = this.shownKinds(active);
    if (!rechecking && shown.some((k) => this.deps.scheduler.deferred(k))) {
      frame.waitingForFocus = true;
    }
    if (shown.includes("project")) {
      frame.checkingProject = true;
    }
    // A stopped check says so until it runs again; absent while one runs, so the header never shows both.
    const stoppedKind = rechecking ? undefined : shown.find((k) => this.deps.scheduler.stopped(k));
    if (stoppedKind) {
      frame.stopped = { name: checkName(stoppedKind, this.deps.t), at: this.deps.scheduler.stopped(stoppedKind)! };
    }
    const old = this.deps.outdated?.(false);
    // Added only while it holds, so the frame of a current window stays exactly as before.
    if (old) {
      frame.outdated = { text: this.outdatedText(old), fix: { label: this.deps.t("Reload Window"), command: RELOAD_COMMAND } };
    }
    // Fixture mode lays its own frame over the live one, for screenshots of any state.
    return this.deps.fixtures ? { ...frame, ...this.deps.fixtures.frame } as Frame : frame;
  }

  /**
   * The result whose time the header shows: that of the check behind the tab's numbers (TabController.freshness).
   * When that check cannot run (no Python, no open folder) the header speaks for the prerequisite check, which is
   * what the tab then shows. Fix: it said "Not checked yet" for ever where the check can never run.
   */
  private headerResult(tab: TabId): CheckResult | null {
    const controller = this.controller(tab);
    // A tab may name the check behind its numbers; else the first real one speaks for the tab.
    const main = controller.freshness?.(this.ctx(tab, false, null))
      || controller.checks.find((k) => k !== "prereq") || "prereq";
    // Blocked comes first: an old cached result must not stand for a screen that now shows the missing tool.
    return this.deps.scheduler.blockedBy(main) || this.deps.scheduler.get(main);
  }

  /** The one sentence for an out-of-date window; the header and a refused repair say the same. */
  private outdatedText(old: OutdatedWindow): string {
    // Shared with the Problems critical block (outdated.ts), so both say the same words.
    return outdatedSentence(this.deps.t, old);
  }

  /**
   * The first check the tab shows whose last run failed, as the activity line says it: its name, the time,
   * and what clears it (the cause's button or sentence, and the log). Null when none failed. *timed* is the
   * check whose time the header has, or null: when another check failed, that time is still said beside the
   * failure, since no card repeats it.
   */
  private failedCheck(tab: TabId, timed: CheckKind | null): Frame["failed"] {
    const failed = this.shownKinds(tab).map((k) => this.deps.scheduler.get(k)).find((r) => !!r && !r.ok);
    if (!failed) {
      return null;
    }
    const cause = failed.error?.cause;
    // An unknown cause has no words of its own: the line then offers Try Again and the log.
    const text = cause && cause.code !== "unknown" ? causeText(this.deps.t, cause, tab) : null;
    const where: FixWhere = { project: this.deps.project(), ref: (file, line) => this.refs.issue(file, line),
      oneClick: (key, data) => this.oneClicks.standing(tab, key, data), check: (kind) => this.deps.scheduler.get(kind),
      fixNote: (key) => this.fixNote(tab, key) };
    const fix = screenFix(text?.action, where, null);
    // The log path becomes a token here, as every file a screen can open does.
    const log = failed.error?.log ? screenFix({ label: this.deps.t("Open Log"), file: failed.error.log }, where) : undefined;
    return { name: checkName(failed.kind, this.deps.t), at: failed.at,
      ...(timed && timed !== failed.kind ? { keepTime: true } : {}),
      ...(text?.fix && !fix ? { help: text.fix } : {}), ...(fix ? { fix } : {}), ...(log ? { log } : {}) };
  }

  /** The run bar's model as the screen gets it: a file to open becomes a token, never a path. */
  private screenRun(run: RunState | null): RunState | null {
    const again = run && run.phase !== "running" ? this.barRunAgain(run) : null;
    if (again) {
      return again;
    }
    // A failed automatic run with no other way out (no helper, so no Activity row) offers Try Again in its card.
    if (run && !run.fix && run.phase === "failed" && run.auto && this.deps.runs.canRetry?.(run.id)) {
      const key = `retryRun:${run.id}`;
      const token = this.oneClicks.standing(run.tab, key, { kind: "retryRun", runId: run.id });
      return { ...run, fix: { label: this.deps.t("Try Again"), token } };
    }
    if (!run?.fix) {
      return run;
    }
    // A fix that acts in place (Start Ollama) gets a one-click token of the run's own tab, for the card the
    // run bar sits in, so the start's progress and result replace the failure in that same card.
    const fix = screenFix(run.fix, { project: this.deps.project(), ref: (file, line) => this.refs.issue(file, line),
      oneClick: (key, data) => this.oneClicks.standing(run.tab, key, data), check: (kind) => this.deps.scheduler.get(kind),
      fixNote: (key) => this.fixNote(run.tab, key) },
    run.anchor ?? null);
    const { fix: _path, ...rest } = run;
    return fix ? { ...rest, fix } : rest;
  }

  /**
   * The run bar of a card whose blocked run can be repeated: the blocked run itself, or a later run in the
   * same card (the Start Ollama that fixed it). Null when the bar is not such a surface.
   */
  private barRunAgain(run: RunState): RunState | null {
    const anchor = run.anchor ?? "";
    const held = this.blocked.get(run.tab, anchor);
    if (!held?.bar || !canRunAgain(held, this.deps.scheduler.get("engines"))) {
      return null;
    }
    const { fix: _old, ...rest } = run;
    const fix = this.runAgain(run.tab, anchor);
    // The blocked run's own sentence still says "not running", which is no longer true.
    const summary = run.phase === "failed" && run.endedAt === held.failedAt
      ? this.deps.t("Ollama is running now. This run did not finish. Run it again.") : run.summary;
    return { ...rest, summary, ...(fix ? { fix } : {}) };
  }

  /** The Run Again button of a card (TabContext.runAgain). */
  private runAgain(tab: TabId, anchor?: string): { label: string; token: string; note?: string } | undefined {
    const at = anchor ?? this.blocked.newest(tab);
    const held = at === undefined ? undefined : this.blocked.get(tab, at);
    if (at === undefined || !canRunAgain(held, this.deps.scheduler.get("engines"))) {
      return undefined;
    }
    const open = this.confirms.view(tab);
    // Its question is already open: the confirm bar is the one button.
    if (open && (open.anchor ?? "") === (held.request.anchor ?? "")) {
      return undefined;
    }
    const key = runAgainKey(at);
    const data: RunAgainData = { kind: "runAgain", anchor: at, failedAt: held.failedAt };
    const token = this.oneClicks.standing(tab, key, data);
    const note = this.fixNote(tab, key);
    return { label: this.deps.t("Run Again"), token, ...(note ? { note } : {}) };
  }

  /** A redeemed Run Again click: open the blocked run's confirmation again. */
  private async askAgain(tab: TabId, key: string, data: RunAgainData): Promise<void> {
    const held = this.blocked.get(tab, data.anchor);
    // Ollama stopped again, or a newer run replaced the offer: the redraw shows the card as it now is.
    if (!canRunAgain(held, this.deps.scheduler.get("engines"))) {
      return;
    }
    const controller = this.controller(tab);
    const ctx = this.ctx(tab, false, null, held.request.anchor ?? null);
    if (!controller.repeat) {
      ctx.askConfirm(held.request);
      return;
    }
    // Nothing of the blocked run is left: its Run Again goes, unless a newer offer took the card meanwhile.
    if (await controller.repeat(held.request, ctx, { failedAt: held.failedAt }) === "spent"
      && this.blocked.get(tab, data.anchor) === held) {
      this.blocked.delete(tab, data.anchor);
      this.sendFrame(sectionOf(tab));
    }
  }

  /** The question that would start this run again, by what the run declared (TabRunRequest.repeat). */
  private repeatSource(tab: TabId, repeat: Repeat | undefined, redeemed: ConfirmRequest | null, first: boolean,
                       anchor: string | undefined): ConfirmRequest | null {
    if (!repeat || repeat === "never") {
      return null;
    }
    if (repeat !== "confirm") {
      return { ...repeat, anchor: repeat.anchor ?? anchor };
    }
    // A later step offered as "confirm" would start the whole click over, at the wrong step: no offer, and said in the log.
    if (!first) {
      this.deps.log(`run again: a later run on ${tab} declared "confirm"; it needs its own question`);
      return null;
    }
    return redeemed;
  }

  /** Keep or drop a card's Run Again offer by how its newest run ended. */
  private noteRun(tab: TabId, anchor: string, request: { args: string[]; ownFix?: boolean }, outcome: RunOutcome,
                  repeat: ConfirmRequest | null): void {
    // A refused start ran nothing, and Start Ollama is the cure, not a replacement of the blocked run.
    if (["busy", "disabled", "no_tool"].includes(outcome.reason) || isOllamaStartArgs(request.args)) {
      return;
    }
    this.blocked.delete(tab, anchor);
    if (repeat && outcome.cause?.code === "ollama_not_running" && outcome.endedAt) {
      this.blocked.set(tab, anchor, { request: repeat, failedAt: outcome.endedAt, bar: !request.ownFix });
    }
  }

  /** Take "that button was out of date" lines off the in-place buttons once something newer happened. */
  private dropStaleNotes(): void {
    this.oneClicks.clearStale([`${START_OLLAMA_OP}:`, "runAgain:"]);
  }

  /**
   * Start Ollama from a Start Ollama button on any tab (owner bug report: fix it at the spot, never send
   * the person to Setup > Engine). The click is a redeemed one-click token, so the context is a click
   * and the go-ahead reaches this one child. A start that never ran says why in the clicked card; a start
   * that worked rechecks the tab, so a check card that failed because Ollama was down clears itself.
   */
  private async startOllamaFrom(tab: TabId, key: string, data: StartOllamaData): Promise<void> {
    const outcome = await startOllama(this.ctx(tab, true, data, data.anchor));
    // A start that was refused before anything ran (fixture mode, no tool files) has no run bar of its own.
    // (A start already under way on another screen is reported by the run service itself.)
    if (outcome.reason === "disabled" || outcome.reason === "no_tool") {
      // The refusal's own fix (Choose Tool Folder for missing tool files) goes on the bar beside the line (7.11).
      this.deps.runs.report(tab, this.deps.t("Starting Ollama"), outcome.summary, data.anchor, outcome.fix);
      return;
    }
    if (outcome.ok) {
      this.forceChecks(tab);
    }
  }

  /** Why the last click on a one-click fix of a tab started nothing, or undefined. */
  private fixNote(tab: TabId, key: string): string | undefined {
    // A click that arrived with a token that no longer acts (OneClickStore).
    return this.oneClicks.status(tab, key).stale
      ? this.deps.t("Nothing started: that button was out of date. Press it again.") : undefined;
  }

  /** Post a screen's frame even when it is unchanged, which ends a run bar button's busy look. */
  private resendFrame(section: SectionId): void {
    this.lastFrames.delete(section);
    this.sendFrame(section);
  }

  /**
   * One tab's count and, when its controller gives them, the count's status level and how many languages
   * it spans (the sidebar names the unit in its tooltip).
   */
  private tabCount(id: TabId): Frame["tabs"][number] {
    const count = this.count(id);
    let level: StatusLevel | undefined;
    let languages: number | undefined;
    try {
      level = this.controller(id).level?.(this.ctx(id, false, null)) || undefined;
    } catch {
      // A level that cannot be worked out is left to the screen's default.
      level = undefined;
    }
    try {
      // Zero or unknown is left out, so the tooltip never says "in 0 languages".
      languages = this.controller(id).countLanguages?.(this.ctx(id, false, null)) || undefined;
    } catch {
      // Without it the tooltip still names the unit, only without the language count.
      languages = undefined;
    }
    let tip: string | undefined;
    try {
      // Only with a number to explain: a badge that is not shown needs no tooltip.
      tip = count ? this.controller(id).countTip?.(this.ctx(id, false, null)) || undefined : undefined;
    } catch {
      // Without it the badge keeps the status word as its tooltip.
      tip = undefined;
    }
    const entry: Frame["tabs"][number] = level ? { id, count, level } : { id, count };
    // Added only when known, so the frame of every other tab stays exactly as before.
    if (languages) {
      entry.languages = languages;
    }
    if (tip) {
      entry.tip = tip;
    }
    return entry;
  }

  private count(tab: TabId): number | null {
    try {
      return this.controller(tab).count(this.ctx(tab, false, null));
    } catch {
      // A count that cannot be worked out is shown as none, never as 0.
      return null;
    }
  }

  private sendInit(screen: Screen): void {
    if (!screen.ready) {
      return;
    }
    // init rebuilds the screen from nothing, so what was last posted no longer shows; forget it.
    this.lastFrames.delete(screen.section);
    SECTION_TABS[screen.section].forEach((id) => this.lastStates.delete(id));
    // Fix: init carries a frame too, but it was not recorded, so the first real frame after init was posted
    // again even when identical, one needless header rebuild per open. Record it as what is on screen.
    const initFrame = this.frame(screen.section);
    this.lastFrames.set(screen.section, JSON.stringify(initFrame));
    const t = this.deps.t;
    screen.handle.post({
      type: "init", section: screen.section, active: screen.active, frame: initFrame, dev: this.deps.dev(),
      tabs: visibleTabs(screen.section).map((id) => ({ id, label: tabLabel(id, t), count: this.count(id) })),
      features: { translation: this.deps.translation, options: this.deps.options(), flags: this.deps.flags?.() },
      strings: this.deps.strings(), lang: this.deps.lang,
      // A reopened screen gets the sections as the user left them.
      folds: this.deps.folds ? this.deps.folds.all() : { ...this.localFolds },
      ...this.links(initFrame),
    });
    this.sendTab(screen.active);
  }

  private sendFrame(section: SectionId): void {
    const screen = this.screens.get(section);
    if (screen?.ready) {
      const frame = this.frame(section);
      // Same frame as the one on screen: nothing to repaint (see lastFrames).
      const json = JSON.stringify(frame);
      if (this.lastFrames.get(section) === json) {
        return;
      }
      this.lastFrames.set(section, json);
      screen.handle.post({ type: "frame", frame, ...this.links(frame) });
    }
  }

  /** Send a tab's view model to its screen, when that screen is open and ready. */
  sendTab(tab: TabId, skipSame = false): void {
    const screen = this.screens.get(sectionOf(tab));
    if (!screen?.ready) {
      return;
    }
    let state: unknown;
    // Why the open project is read-only, sent with every tab's state so no screen works it out.
    let why: ReadOnlyWhy | null = null;
    // The outcome of Remove protection, which outlives the read-only sentence it replaces.
    let unprotect: ProtectionLine[] | null = null;
    if (this.deps.fixtures?.tabs.has(tab)) {
      state = this.deps.fixtures.tabs.get(tab);
    } else {
      const ctx = this.ctx(tab, false, null);
      state = this.controller(tab).state(ctx);
      why = readOnlyWhy(ctx);
      unprotect = protectionLines(ctx);
    }
    // The reserved key `confirm` carries the inline bar; the controller's data stays in the store.
    if (state && typeof state === "object" && !Array.isArray(state)) {
      const view = state as Record<string, unknown>;
      // Fix: the store's (empty) answer overwrote a fixture's own `confirm`, so no screenshot could
      // show a confirm bar. Only fixture tabs may bring one; its click redeems nothing.
      const sample = this.deps.fixtures?.tabs.has(tab) ? view.confirm ?? null : null;
      // `readOnlyWhy` is added only when there is a reason, so a writable project's state keeps its shape.
      state = { ...view, confirm: this.confirms.view(tab) ?? sample, ...(why ? { readOnlyWhy: why } : {}),
        ...(unprotect ? { unprotect } : {}) };
    }
    // A state identical to the one on screen (a check finished with the same answer) would only make the
    // tab rebuild its cards for nothing, flickering the screen; drop it. Only check-driven sends ask for
    // this: a click's answer must always arrive, because delivering it is what ends the button's busy look.
    const json = JSON.stringify(state);
    if (!(skipSame && this.lastStates.get(tab) === json)) {
      this.lastStates.set(tab, json);
      const version = (this.versions.get(tab) || 0) + 1;
      this.versions.set(tab, version);
      screen.handle.post({ type: "tab", tab, state, version, ...this.links(state) });
    }
    // After the state, so the section it names is drawn when the screen looks for it.
    const section = this.sections.get(tab);
    if (section !== undefined) {
      this.sections.delete(tab);
      screen.handle.post({ type: "section", tab, section });
    }
  }

  // ---- internals -------------------------------------------------------------------

  /** The controller of a tab (the registry's, or a test's). */
  private controller(tab: TabId): TabController {
    return (this.deps.controllers || controllerOf)(tab);
  }

  /** The card that owns an op's control, from the controller; null when it names none or throws. */
  private anchorOf(tab: TabId, op: string, args: unknown): string | null {
    try {
      const controller = this.controller(tab);
      return controller.anchor ? controller.anchor(op, args, this.ctx(tab, false, null)) : null;
    } catch {
      // A bad anchor must never stop the click itself; the bar then stays in the header.
      return null;
    }
  }

  /**
   * The context of one controller call. `clicked` is true only for a redeemed confirm. `anchor` is the
   * card of the clicked control: runs and confirmations the controller starts carry it, so their bars
   * render in that card.
   */
  private ctx(tab: TabId, clicked: boolean, confirmData: unknown, anchor: string | null = null,
              redeemed: ConfirmRequest | null = null, opKey: string | null = null): TabContext {
    // For Run Again: only the first run of a click can be the redeemed confirmation's own run.
    let started = 0;
    const memory = this.memory.get(tab) || {};
    this.memory.set(tab, memory);
    const options = this.deps.options();
    const context: TabContext = {
      t: this.deps.t,
      tab,
      project: this.deps.project(),
      dev: this.deps.dev(),
      translation: this.deps.translation,
      option: (key) => !!options[key],
      check: (kind) => this.deps.scheduler.get(kind),
      outdated: () => this.deps.outdated?.(false) ?? null,
      requestCheck: (kind, reason) => this.deps.scheduler.request(kind, reason),
      // The host fills in tab and click; a controller cannot claim a click it did not get.
      run: async ({ repeat, keepOffer, ...request }) => {
        // An old window's repair rules can write wrong texts (R-P16), so its repair writes never start. Read
        // fresh: the update may have landed since the last look. Every tab's button comes through here.
        const old = isRepairWrite(request.script, request.args) ? this.deps.outdated?.(true) : null;
        if (old) {
          // The header carries the Reload Window button; the refused card says so and names it.
          this.sendFrame(sectionOf(tab));
          return { ok: false, code: null, reason: "disabled", json: null, log: null,
            summary: this.deps.t("{reason} Nothing was written. Press Reload Window at the top, then fix again.",
              { reason: this.outdatedText(old) }) };
        }
        const at = request.anchor ?? anchor ?? undefined;
        const source = this.repeatSource(tab, repeat, redeemed, started === 0, at);
        // Fix: the steps before a translation run counted as the click's first run, so the translation run after
        // them was a "later" one and was never offered as Run Again.
        if (!request.beforeTranslation) {
          started += 1;
        }
        // A write holds what follows writes until the whole click has ended (act). The steps before a
        // translation run are not the click's write.
        if (!request.beforeTranslation && writtenLocales(request) !== null && !this.endedActions.has(context)) {
          this.writingActions.add(context);
          // A run over several folders names them; one that leaves the open project out writes nothing of it.
          const writesIn = request.writesProject ? request.writesIn : undefined;
          const open = this.deps.project()?.folder;
          if (open && (!writesIn || writesIn.some((w) => projectKey(w.folder) === projectKey(open)))) {
            this.openWrites.add(context);
          }
        }
        const outcome = await this.deps.runs.start({ ...request, tab, click: clicked, anchor: at });
        // A fresh preview made while asking again is not a newer run of the card: its offer stays.
        if (!keepOffer) {
          this.noteRun(tab, at ?? "", request, outcome, source);
        }
        // The run bar was drawn as the run ended, before the offer was known.
        this.sendFrame(sectionOf(tab));
        return outcome;
      },
      runAgain: (card) => this.runAgain(tab, card),
      // A card's own Stop (Fix All) ends its run exactly as the run bar's Stop does.
      stopRun: (runId) => this.deps.runs.stop(runId),
      // The languages every live run writes, whichever screen started it (optional on run service test doubles).
      writing: () => this.deps.runs.writing?.() ?? { all: false, locales: [] },
      // A click that writes row by row is still writing between its runs; Finish must not call the files settled.
      writingAction: () => this.openWrites.size > 0,
      writeEndedAt: () => this.writeEnded,
      endedJobs: () => this.deps.endedJobs?.() ?? [],
      // W6: whether a model run would be refused now (optional on run service test doubles: then nothing waits).
      modelBusy: () => this.deps.runs.modelWaits?.() ?? false,
      // W7 (the run panel): the screen's newest and paused runs, what Undo This Run restores, and the helper's jobs.
      // Optional on run service test doubles: then no run is known and nothing can be undone.
      runState: () => this.deps.runs.state(sectionOf(tab)),
      pausedRun: () => this.deps.runs.pausedState?.(sectionOf(tab)) ?? null,
      undoPlan: (runId) => this.deps.runs.undoPlan?.(runId) ?? null,
      jobs: () => this.deps.jobs?.() ?? [],
      jobAction: this.deps.jobAction ? (kind, jobId, extra) => this.deps.jobAction!(kind, jobId, extra) : undefined,
      // Activity: every screen's runs (running or ended, and the paused one) and a run's log, from the run service.
      // Fix: a running run whose screen bar went to a newer run was listed nowhere, so its Stop was gone; every run
      // under way is listed too, each once.
      allRuns: () => [...new Map([...SECTION_IDS.flatMap((s) => [this.deps.runs.state(s), this.deps.runs.pausedState?.(s) ?? null]),
        ...(this.deps.runs.activeRuns?.() ?? [])].filter((r): r is RunState => !!r).map((r) => [r.id, r])).values()],
      runLog: (runId) => this.deps.runs.logOf?.(runId) ?? null,
      processes: this.deps.processes ? () => this.deps.processes!() : undefined,
      whenIdle: (callback) => {
        const section = sectionOf(tab);
        const waits = this.idleWaits.get(section) ?? [];
        this.idleWaits.set(section, [...waits, callback]);
        // Idle already: answered on the next turn (answerIdle checks again then).
        this.answerIdle();
      },
      // A stopped action's summary replaces its run bar's "Stopped." (optional on run service test doubles).
      stopNote: (runId, note) => { this.deps.runs.stopNote?.(runId, note); },
      askConfirm: (request) => {
        const id = this.confirms.issue(tab, { ...request, anchor: request.anchor ?? anchor ?? undefined });
        // A direct question asked by an op is redeemed at once by the host (no card): drawing it would only flash.
        if (request.direct && opKey !== null && this.directOps.has(opKey)) {
          return id;
        }
        this.sendTab(tab);
        // A run bar's Run Again steps aside while its question is open.
        this.sendFrame(sectionOf(tab));
        return id;
      },
      confirmData: () => (clicked ? confirmData : null),
      anchor,
      // No redraw here: the token is asked for while the tab's state is built, and goes out with it.
      oneClick: (key, data) => this.oneClicks.standing(tab, key, data),
      oneClickStatus: (key) => this.oneClicks.status(tab, key),
      // Built for Status, so its memory and its token are the ones used: one Finish, whichever tab starts it.
      finishOffer: () => finishOffer(this.ctx("status", false, null)),
      fixNote: (key) => this.fixNote(tab, key),
      clicked,
      // A tab's failed action is recorded beside the host's own failures.
      log: (line) => this.deps.log(line),
      // The reports folders the Logs tab lists; none when the host cannot say (tests, older hosts).
      logFolders: () => this.deps.logFolders?.() ?? [],
      otherLogs: () => this.deps.otherLogs?.() ?? [],
      // Where the all-projects files and logs live (Activity); left out when the host cannot say.
      logPlaces: this.deps.logPlaces ? () => this.deps.logPlaces!() : undefined,
      // A click that started nothing says why in its own card (the click's anchor), with its fix when one exists.
      notice: (line, fix) => {
        this.deps.runs.report(tab, this.deps.t("Action"), line, anchor, fix);
      },
      ref: (file, line) => this.refs.issue(file, line),
      refresh: () => this.sendTab(tab),
      memory,
      open: (target, focus) => this.openWithFocus(target, focus),
      focus: () => this.focuses.get(tab) || null,
      // No picker in the host (tests, older hosts): nothing is chosen, so nothing changes.
      pickFile: (request) => (this.deps.pickFile ? this.deps.pickFile(request) : Promise.resolve(null)),
      // No host setting (tests, older hosts): the row says the folder cannot be changed here.
      setDataFolder: this.deps.setDataFolder ? (folder) => this.deps.setDataFolder!(folder) : undefined,
      // Only offered when the host can open folders, so a tab never draws an Open Folder button that does nothing.
      revealFolder: this.deps.revealFolder ? (path) => this.deps.revealFolder!(path) : undefined,
      // Copy Path beside an Open Folder button: resolves false when the clipboard refused, so the tab can say so.
      copyText: this.deps.copyText ? async (text) => { try { await this.deps.copyText!(text); return true; } catch (err) { this.deps.log(`copy path failed: ${String((err as Error)?.message || err)}`); return false; } } : undefined,
      // Export Settings' toast (Copy Path, Copy JSON); absent when the host has none.
      exportedFile: this.deps.exportedFile ? (file) => this.deps.exportedFile!(file) : undefined,
      // Setup > Projects' Open: the controller hands only a folder the tool listed.
      openProject: this.deps.openProject ? (path) => this.deps.openProject!(path) : undefined,
      // The helper's starter, handed on as is; the tab calls it only from a click's handler.
      helper: this.deps.helper,
      helperStatus: this.deps.helperStatus,
      // Idle runs' state and its fix, handed on as is; Settings calls retry() only from a click's handler.
      idleRuns: this.deps.idleRuns,
      // Saved values survive a panel reload; left out when the host has no store.
      kept: this.deps.kept,
      // VS Code's own settings (settings UI plan step 6): only offered when the host can reach them, so a
      // tab never draws a control whose save would go nowhere.
      setting: this.deps.readSetting ? (key) => this.deps.readSetting!(key) : undefined,
      updateSetting: this.deps.writeSetting ? (key, value) => this.deps.writeSetting!(key, value) : undefined,
      // Handed on as is; Finish calls it only from a click's handler (a read goes through the git check).
      git: this.deps.git,
    };
    return context;
  }

  /** True while a click that writes translation files is still under way, between its runs too. */
  writingAction(): boolean {
    return this.writingActions.size > 0;
  }

  /**
   * One click's work in a controller. When the last click that wrote ends, however it ends, the host is told: the
   * automatic commit and the steps after translation waited for it (one write per row, fixes then retranslation).
   */
  private async act(ctx: TabContext, work: () => unknown): Promise<void> {
    try {
      await work();
    } finally {
      this.endedActions.add(ctx);
      // Remembered here, not by a tab: Finish may never have been drawn while the click wrote.
      if (this.openWrites.delete(ctx)) {
        this.writeEnded = Date.now();
        this.sendTab("finish", true);
      }
      if (this.writingActions.delete(ctx) && !this.writingActions.size) {
        this.deps.writesEnded?.();
      }
    }
  }

  /**
   * Open a tab for another tab's link, with the focus it hands over (a language, a kind of problem).
   * The focus is stored before the tab opens, so the tab's first state already applies it.
   */
  private openWithFocus(target: TabId, focus: unknown): void {
    // One mechanism for every focus (see open()); a link without a focus just opens the tab.
    this.open(target, focus);
  }

  private switchTo(screen: Screen, tab: TabId): void {
    this.dropStaleNotes();
    screen.active = tab;
    if (screen.ready) {
      screen.handle.post({ type: "activate", tab });
      this.sendFrame(screen.section);
      this.sendTab(tab);
    }
    this.tabOpened(tab);
  }

  /** A tab became visible: recheck what is stale (no "Check" button; plan 4A). */
  private tabOpened(tab: TabId): void {
    for (const kind of this.controller(tab).checks) {
      this.deps.scheduler.requestIfStale(kind, `open ${tab}`);
    }
    this.updateVisible();
  }

  /**
   * The header's Stop: end every check of the shown tab that runs now. The scheduler ends only the children this
   * window spawned for each kind, settles the run without a result and tells the screens (progress null), so the
   * header changes to "stopped" at once and no further click is needed.
   */
  private stopChecks(tab: TabId): void {
    for (const kind of this.shownKinds(tab)) {
      this.deps.scheduler.cancel(kind);
    }
  }

  private forceChecks(tab: TabId): void {
    for (const kind of this.controller(tab).checks) {
      this.deps.scheduler.request(kind, "refresh");
    }
    // A watched kind is read again only once the user has asked for it (it has a result).
    for (const kind of this.controller(tab).watches ?? []) {
      if (this.deps.scheduler.get(kind)) {
        this.deps.scheduler.request(kind, "refresh");
      }
    }
  }

  /** Every kind a tab draws: those it runs on opening and those it only watches. */
  private shownKinds(tab: TabId): CheckKind[] {
    const controller = this.controller(tab);
    return [...controller.checks, ...(controller.watches ?? [])];
  }

  /** Tell the scheduler which kinds visible screens show (repeating checks run only then). */
  private updateVisible(): void {
    const kinds = new Set<CheckKind>();
    for (const screen of this.screens.values()) {
      if (screen.handle.visible) {
        this.controller(screen.active).checks.forEach((k) => kinds.add(k));
      }
    }
    this.deps.scheduler.setVisible([...kinds]);
  }

  private checkChanged(kind: CheckKind): void {
    this.dropStaleNotes();
    for (const screen of this.screens.values()) {
      // Counts on the tab strip may come from any tab of the screen, so the frame always goes.
      this.sendFrame(screen.section);
      if (this.shownKinds(screen.active).includes(kind)) {
        this.sendTab(screen.active, true);
      }
    }
  }

  private progressChanged(kind: CheckKind): void {
    for (const screen of this.screens.values()) {
      if (this.shownKinds(screen.active).includes(kind)) {
        this.sendFrame(screen.section);
      }
    }
  }

  private closed(section: SectionId): void {
    this.screens.delete(section);
    // A reopened panel starts empty, so nothing is "already on screen".
    this.lastFrames.delete(section);
    SECTION_TABS[section].forEach((id) => this.lastStates.delete(id));
    this.updateVisible();
  }
}
