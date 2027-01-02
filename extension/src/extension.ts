/*
 * Saropa Translate for VS Code (WS13): status bar, toasts, commands, the three screens and the setup
 * check. The extension holds no translation logic (hub plan 11): every number, check and
 * write is the Python core's, reached through the daemon's loopback API (WS11) or, without the
 * daemon, through read-only hub commands.
 *
 * features.ts decides which of that this build offers: with TRANSLATION_FEATURES off it is audit
 * reports only (no daemon, no job control, no setup check or fix).
 *
 * The UI is three screens (screens/screenPanel.ts) fed by tab controllers, the check scheduler
 * (checks/scheduler.ts) that runs read-only checks by itself, and the run service
 * (screens/runService.ts) for user-started runs. Commands openScreen, stopRun and refreshScreen reach
 * them, and the sidebar entries open them. The older command ids (openDashboard, openFindings,
 * openPage) are public links and open the matching screen tab.
 *
 * Around the screens, from the checks and runs: the sidebar (counts, status icons, badge, run rows),
 * the one status bar item, at most one notification at a time, and <data>/tool.json for the installed
 * commit check.
 *
 * Every user-facing string goes through vscode.l10n.t (bundles in l10n/, manifest strings in
 * package.nls.json); no first-person voice; every command gives a visible outcome.
 */
import { coverageLine, coverageOf } from "./screens/coverage";
import { behindOf } from "./jobBehind";
import { execFile, spawn } from "child_process";
import * as crypto from "crypto";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import * as vscode from "vscode";

import { MCP_PROVIDER_ID, OPEN_FINDING_TOOL, Proposal, SHOW_PAGE_TOOL, decisionText, findingLine, openFindingTarget,
  proposalItem, serverSpec, showPageTarget } from "./agents";
import { Bridge } from "./bridge";
import { TROUBLE_PART, saveDiagnostics } from "./diagnosticsDump";
import type { DumpFolder, DumpPart, DumpResult } from "./diagnosticsDump";
import { checkParts, environmentPart, gitPart, readMissing, settingKeys, systemPart, whatFailed } from "./diagnosticsParts";
import { DIAGNOSTIC_SOURCE, RULE_SETTINGS_UNREADABLE } from "./diagnosticCodes";
import { DaemonClient, readSession } from "./daemonClient";
import { Runner, childEnv, pageStrings, pythonCommand } from "./fallback";
import { TRANSLATION_CONTEXT, TRANSLATION_FEATURES } from "./features";
import { EndedWork, FinishedNotice, JobAlertChoices, LimitOptions, NoticeGate, RunEnds, Severity, ShowNotice, TallyAction, TallyRow, ToastLimiter, brokenByLanguage, endedJobLabel,
  cutOffEvent, jobAlertChoices, newBrokenNotice, runEndNotice, runEndedText, statusEvents, tallyButtonTooltip, tallyRows, turnOffRunNotice,
  GoneWatch, KeptJobs, holdJobs, keptBefore, keptJobs } from "./notifier";
import { helperJobOn } from "./running";
import { realProbe, setTempRoot } from "./rootProbe";
import { plainLanguageName } from "./screens/tabs/overview";
import { readProcesses } from "./services/processes";
import { SETTINGS_ENV, buildCheckout, bundledTool, cacheBase, dashboardFolder, dataRoot, exportDataRoot, hubCatalog, isRepo,
  repoRoot, sessionFile, suggestedRepo, writableRoot } from "./paths";
import { SetupItem, attentionText, checkCommand, consentText, fixCommand, fixable, needsAttention, parseItems, terminalText } from "./setup";
import { causeText } from "./causes";
import { configureErrorReporting, errorLogFile, installGlobalSafetyNet, reportError, safe, safeCommand, safeHandler } from "./errorReport";
import { OutdatedWindow, outdatedWindow } from "./outdated";
import { activityLine, CHECK_TAB, checkActivity, checkName, leadingCheck, since } from "./activity";
import { barItem, BarInput, catalogReasons, menuHeading, paintBar, statusModel, Trend } from "./statusBar";
import { DirEntry, TOOL_RECORD, currentFolder, hasTranslationFiles, isRepairLog, logFiles, logsNewestFirst, newestLog, registeredName, samePath, toolRecord } from "./project";
import { Sidebar, linkedTooltip } from "./sidebar";
import { BUNDLED_CONTEXT, GET_STARTED_CONTEXT, OncePerSession, Section, WALKTHROUGH_ID, clockTime, goodData,
  openedContext, prereqReason, projectTotals, sections, sidebarState, tabOfPage, SIDEBAR_CLICK, STATUS_CLICK } from "./sidebarModel";
import { HubCrash, crashFromText, crashSentence } from "./hubCrash";
import { Action, Backend, HubError, JobRow, StatusDoc, Translate } from "./types";
import { CACHE_FOLDER, CheckCache } from "./checks/cache";
import { describeWriteFailure, migrateCacheFolder, writeWithRetry } from "./checks/cacheIo";
import { KINDS } from "./checks/kinds";
import { SettingsData } from "./checks/kinds/settings";
import { SettingsMarks } from "./settingsMarks";
import { CHECK_TIMEOUT_MS, ChildRegistry, Scheduler, runCheckChild } from "./checks/scheduler";
import { CHECK_KINDS, CheckContext, CheckKind, CheckResult, PrereqData, ProjectCheck, ProjectConfig, ProjectRef } from "./checks/types";
import { REAL_TIMERS } from "./checks/watch";
import { CAPTURE_EXTENSIONS } from "./siblings/capture";
import { CaptureLog } from "./siblings/captureLog";
import { hoverProviders, kindWords } from "./hover";
import { FIX_COMMAND, PanelController, readChoices, registerProblemsPanel } from "./problemsPanel";
import { FindingFix, FindingFixTarget } from "./services/findingFix";
import { problemsFiles } from "./screens/tabs/problems";
import { LOG_FOLDER, LiveLog, findOtherLogs, isProtectedFolder, lastLine, logFolders, logRoot, openLiveLog, setDiagnosticSink, writeLog } from "./logFile";
import { OLD_PROJECT_FOLDER, PROJECT_FOLDER } from "./projectFolder";
import { childEnvFor, withDisplayLanguage } from "./pageGate";
import { PROGRESS_ENV, PROGRESS_VALUE, ProgressEvent } from "./progressLine";
import { RatePrompt } from "./ratePrompt";
import { loadFixtures } from "./screens/fixtures";
import { GEAR_OPTIONS, RunFix, RunState, SECTION_IDS, SECTION_TABS, SectionId, TAB_IDS, TabId, isSectionId, isTabId, panelTab, SHOW_RUN_COMMAND,
  tabOfLink, COPY_LAST_LOG_COMMAND, COPY_LAST_REPAIR_LOG_COMMAND, SAVE_DIAGNOSTICS_COMMAND } from "./screens/protocol";
import { controllerOf } from "./screens/registry";
import { QueuedJob, RunQueue, RunService, killTree, projectKey } from "./screens/runService";
import { PanelFactory, ScreenHost } from "./screens/screenPanel";
import { ServiceRouter } from "./screens/services";
import { LookupContext, LookupService } from "./services/lookup";
import { CancelOutcome, failureOutcome, FINAL_JOB_STATES, jobName } from "./services/cancelStuck";
import { plainProblems } from "./services/refusalWords";
import { brokenRequestText, isBrokenRequest } from "./services/helperFailure";
import { HelperService } from "./services/helper";
import { claimRestartMarker, restartDecision } from "./services/helperRestart";
import { HelperReport, ensureHelper, startForQueuedJobs } from "./services/helperEnsure";
import { OrphanWatch } from "./services/orphanedJobs";
import { HelperMonitor } from "./services/helperMonitor";
import { IdleRuns } from "./services/idleRuns";
import { openStatusMenu } from "./services/statusMenu";
import { RenderService } from "./services/render";
import { buildScreenHtml, makeNonce } from "./webviewHtml";
import { parseUriTarget } from "./uriHandler";
import { OPEN_PATH_COMMAND, diskKind, linkNotification, linkTargets, plainTargets } from "./pathLinks";
import { SaropaTranslateApi } from "./suiteApi";
import { SuiteHost } from "./suiteHost";
import { AutoCommit } from "./git/autoCommit";
import { TRANSLATE_KEY } from "./screens/tabs/translate";
// Where the hand-chosen text list place is kept and how it is read, for the Translate check.
import { KEPT_KEY as MANIFEST_PLACE_KEY, keptPlace } from "./screens/tabs/manifestPlace";
import { AfterRunAuto } from "./services/afterRunAuto";
import { RulesAuto } from "./services/rulesAuto";
import { AlwaysRemoveBroken } from "./services/alwaysRemoveBroken";
import { Change } from "./git/finishModel";
import { gitRunner, setGitPath } from "./git/gitCli";
import { JobFailure, KeptStore } from "./screens/tab";

/**
 * The part of VS Code's built-in Git extension API that Finish uses (vscode.git, API version 1): the git program
 * it found and the URI of a file's committed version. Declared here so no copy of the whole API file is needed.
 */
interface GitApiLite {
  git: { path: string };
  toGitUri(uri: vscode.Uri, ref: string): vscode.Uri;
}

/** Wait after activation before the start-up checks, so VS Code start-up settles first (plan 4A.1). */
const STARTUP_DELAY_MS = 3000;

/** vscode.l10n.t with the one signature the shared modules use ({name} placeholders). */
const t: Translate = (message, args) => (args ? vscode.l10n.t(message, args) : vscode.l10n.t(message));
const SECTION = "saropaTranslate";
/** Snooze length for the toast button (plan 8.2: Snooze 24 h). */
const SNOOZE_MS = 24 * 60 * 60 * 1000;
/** globalState key of the translation jobs kept between sessions (notifier.KeptJobs). */
const OPEN_JOBS_KEY = "notices.openJobs";
/** How many ended runs and jobs are kept for the new-broken notice; older ones predate any check compared. */
const ENDED_KEPT = 20;
/** How often waiting toast events are offered again (the batch window is checked inside). */
const FLUSH_MS = 60_000;
/** Largest output read from a hub command (a setup check is a few kilobytes). */
const MAX_OUTPUT = 8 * 1024 * 1024;
/** The context key package.json's Run menu reads to show Pause After This Language (multiLanguageContext). */
const MULTI_LANGUAGE_RUN_CONTEXT = "saropaTranslate.multiLanguageRun";
/** The context key the Run menu reads to show Keep Going: a run waits to pause after its language. */
const PAUSE_AFTER_LANGUAGE_CONTEXT = "saropaTranslate.pauseAfterLanguagePending";

/** The context key that shows Open Captured Log: Saropa Log Capture is installed and takes lines. */
const CAPTURE_LOG_CONTEXT = "saropaTranslate.logCaptureAvailable";

/** Run a hub command without a shell, collecting its standard output. */
const runner: Runner = (file, args, env, timeoutMs) => new Promise((resolve, reject) => {
  execFile(file, args, { env, timeout: timeoutMs, maxBuffer: MAX_OUTPUT, windowsHide: true, encoding: "utf8" },
    (err, stdout, stderr) => {
      // A non-zero exit is an answer (the report command exits 1 for an error-state report).
      if (err && typeof (err as NodeJS.ErrnoException & { code?: unknown }).code !== "number") {
        // The command could not run or was stopped (missing program, timeout, output too large): logged with its command
        // line and stderr; quiet, since the caller turns the rejection into the card of the screen that asked.
        reportError("hub command", err, { quiet: true, severity: "warning", command: [file, ...args].join(" "), stderrTail: String(stderr || "") });
        reject(err);
        return;
      }
      resolve({ code: err ? Number((err as { code?: unknown }).code) : 0, stdout: String(stdout || ""),
        stderr: String(stderr || "") });
    });
});

/**
 * Report a file-system failure that is not "the file or folder is not there" (that is a normal state for logs, caches
 * and removed-folder lists). Used inside catch blocks that already return a safe fallback, so a real problem (no right to
 * read, a damaged disk) leaves a log entry with the path named instead of vanishing.
 */
function reportFsFailure(context: string, err: unknown, file: string, what: string): void {
  const code = (err as NodeJS.ErrnoException | undefined)?.code;
  if (code === "ENOENT" || code === "ENOTDIR") {
    return;
  }
  reportError(context, err, { what, todo: t("Check that the folder exists and Saropa Translate may read it."), paths: [file],
    severity: "warning", quiet: true });
}

/**
 * The one central check of a hub command's end: a non-zero exit code is reported with the command line, the exit code and
 * the stderr tail (owner: errors trapped and reported everywhere). Quiet: the caller already shows its own notification
 * or card, so the report adds the log entry and nothing else. `accepted` lists exit codes that are answers, not failures.
 */
function reportExit(context: string, file: string, args: readonly string[], result: { code: number | null; stdout?: string; stderr?: string },
  accepted: readonly number[] = [0]): void {
  if (result.code !== null && accepted.includes(result.code)) {
    return;
  }
  // A crash envelope on stdout (hub/crash.py) carries the plain words and the log of the traceback: they replace the raw tail.
  const crash = crashFromText(result.stdout);
  if (crash) {
    reportError(context, new Error(crash.detail || crashSentence(crash)), { quiet: true, severity: "warning", what: crash.what || undefined,
      ...(crash.why ? { why: crash.why } : {}), ...(crash.todo ? { todo: crash.todo } : {}), ...(crash.log ? { paths: [crash.log] } : {}),
      command: [file, ...args].join(" "), exitCode: result.code, stderrTail: crash.detail });
    return;
  }
  reportError(context, new Error((result.stderr || result.stdout || `exit code ${result.code}`).trim().split(/\r?\n/).filter((l) => l.trim()).pop() || `exit code ${result.code}`), {
    quiet: true, severity: "warning", command: [file, ...args].join(" "), exitCode: result.code,
    stderrTail: (result.stderr || result.stdout || "").split(/\r?\n/).filter((l) => l.trim()).slice(-20).join("\n") });
}

/** The status bar's one count, or nothing when the last check gave none. */
function coverageProp(data: unknown, number: (value: number) => string): { coverage?: string } {
  const counted = coverageOf(data);
  return counted ? { coverage: coverageLine(t, number, counted) } : {};
}

/** Everything one activation holds. */
class Extension {
  private readonly bar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
  /** The click target last given to the bar (as JSON), so an unchanged target is not re-assigned (see paintStatusItem). */
  private barCommandKey = "";
  /**
   * Fix (owner: "No output window, no log"): diagnostic lines went to the developer console only, which nobody sees.
   * They now go to the "Saropa Translate" log channel of the Output panel and to this session's dated log file in the
   * hub data folder (reports/<day>/<stamp>_extension.log), with every run's live output beside them.
   */
  private readonly channel = vscode.window.createOutputChannel("Saropa Translate", { log: true });
  /** This activation's own log file, opened on the first line; null until then or when it cannot be written. */
  private sessionLog: LiveLog | null = null;
  /** True once the session log could not be opened, so it is not tried on every line. */
  private sessionLogFailed = false;
  /** The check lines, also sent to Saropa Log Capture when it is installed (siblings/captureLog.ts). */
  private readonly captureLog = new CaptureLog({
    extension: () => vscode.extensions.getExtension(CAPTURE_EXTENSIONS[0]),
    // Capture writes into the window's first folder; a protected project is never written.
    allowed: () => {
      const folder = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
      return !!folder && !isProtectedFolder(folder, this.repo(), this.python());
    },
    now: () => new Date(),
    available: (on) => void safe("extension capture log context", () => vscode.commands.executeCommand("setContext", CAPTURE_LOG_CONTEXT, on)),
    note: (line) => this.log.appendLine(line),
  });
  private readonly log = {
    appendLine: (line: string) => this.diag("info", line),
    info: (line: string) => this.diag("info", line),
    warn: (line: string) => this.diag("warn", line),
    error: (line: string) => this.diag("error", line),
  };
  private readonly client: DaemonClient;
  private readonly limiter: ToastLimiter;
  private lastStatus: StatusDoc | null = null;
  /**
   * Activity plan Step 5: the helper jobs this window's screens put in the line and still wait for, by job id. Every
   * status poll tells them the job's row; its end resolves the screen's outcome (RunQueue.follow).
   */
  private readonly followers = new Map<string, { each: (job: QueuedJob) => void; done: (job: QueuedJob) => void }>();
  /** Problem count of the check before, for the status bar tooltip's trend line. */
  // Workspace state keeps it across window reloads; read through lambdas because context is not set yet here.
  private readonly trend = new Trend({ get: (key) => this.context.workspaceState.get(key),
    update: (key, value) => this.context.workspaceState.update(key, value) });
  private liveBridge: Bridge | null = null;
  /** Set while a newer version than the running one is installed (outdated.ts, R-P16). */
  private outdated: OutdatedWindow | null = null;
  /** When this window's extension host started; only a version installed later needs a reload. */
  private readonly hostStartedAt = Date.now() - process.uptime() * 1000;
  private setupItems: SetupItem[] | null = null;
  private timers: NodeJS.Timeout[] = [];
  /** The activity-bar sections and their entries. */
  private readonly sidebar: Sidebar;
  /** The "folder not set" notification is shown at most once per session (owner F5 report). */
  private readonly repoNotice = new OncePerSession();
  /** The read-only checks that run by themselves (plan 4A). */
  private readonly scheduler: Scheduler;
  /** The check children this window spawned, so Stop ends those and no other process. */
  private readonly checkChildren = new ChildRegistry();
  /** User-started runs from the screens (contract C-C). */
  private readonly runs: RunService;
  /** The last value given to MULTI_LANGUAGE_RUN_CONTEXT, so the context is set only when it changes. */
  private multiLanguage = false;
  /** The last value given to PAUSE_AFTER_LANGUAGE_CONTEXT, set only when it changes. */
  private pauseAfterLanguage = false;
  /** The status menu's one-line heading, from the status bar's last item. */
  private barHeading = "";
  /** Starts and stops the background helper (Translate tab, daemon.serve). */
  private readonly helperService: HelperService;
  /** "Translate when the PC is idle" (plan 9.2): starts the helper and asks it for idle jobs while the switch is on. */
  private readonly idleRuns: IdleRuns;
  /** Whether the helper runs, from the status poll: the one answer every screen shows. */
  private readonly helperMonitor: HelperMonitor;
  /** Commits a run's translation files for a project that turned it on (UI plan 9.1). */
  private readonly autoCommit: AutoCommit;
  /** The project's own steps after a translation run, after the Git step when one is on (UI plan 9.6). */
  private readonly afterRun: AfterRunAuto;
  /** Writes the rule-made regional versions by themselves when the English texts change. */
  private readonly rulesAuto: RulesAuto;
  /** The setting "Always remove broken translations" carried out after each project check (C12 points 1-2). */
  private readonly alwaysRemove: AlwaysRemoveBroken;
  /** The quick fix on a flagged text's line: a rule repair, else the text marked for the next run (services/findingFix.ts). */
  private readonly findingFix: FindingFix;
  /** The three screens (Setup, Translate, Check). */
  private readonly screens: ScreenHost;
  /** The open screen panels, to know whether the user can see a result (no notification then). */
  private readonly panels = new Map<SectionId, { readonly visible: boolean }>();
  /** Failure log already written per (log folder, kind, failure text), so one failure gets one log. */
  private readonly failureLogs = new Map<string, string>();
  /** The Saropa Suite side (WS26): the exported API, deep links, the envelope and the siblings. */
  readonly suite: SuiteHost;
  /** Shows every notification, one at a time (plan 4A.6). */
  private readonly notices: NoticeGate;
  private readonly runEnds = new RunEnds();
  /** Asks for a store rating after successful runs. */
  private readonly rate: RatePrompt;
  /** Broken texts per language at the last project check, to tell what is new. */
  private broken: ReturnType<typeof brokenByLanguage> = null;
  /** When the check behind `broken` ran (ISO), so the notice can say "since the check at ...". */
  private brokenAt: string | null = null;
  /**
   * Runs and helper jobs that ended in this window, newest last (at most ENDED_KEPT), so the new-broken
   * notice can say whether one ran between two checks instead of leaving the owner to guess.
   */
  private readonly ended: EndedWork[] = [];
  /** Run ids already put in `ended`, since a run's end is reported more than once. */
  private readonly endedIds = new Set<string>();
  /** Whether each folder holds translation files (the multi-root rule); cleared when folders change. */
  private readonly translated = new Map<string, boolean>();
  /** A redraw of the sidebar and status bar waiting for this turn to end. */
  private viewQueued: NodeJS.Immediate | null = null;
  /** Moves the status bar's elapsed time while something runs; null when nothing does. */
  private activityTick: ReturnType<typeof setInterval> | null = null;
  /**
   * Redraws the sidebar a second later while a translation of this window runs, so its run row's elapsed time moves
   * (the run panel moved from the page into the sidebar, and the page's bar ticked each second). Null when none runs.
   */
  private sidebarTick: ReturnType<typeof setTimeout> | null = null;

  /** The settings folder variable as VS Code was started with it, restored when the setting is cleared. */
  private readonly startSettingsEnv = process.env[SETTINGS_ENV];

  constructor(private readonly context: vscode.ExtensionContext) {
    // Lines from modules without this object (hover, lookup client) reach the same channel and session log.
    setDiagnosticSink((line) => this.diag("info", line));
    this.exportDataFolder();
    // The one error facility (errorReport.ts): every caught failure reaches the Output channel, the rotating errors.log in
    // the hub data folder and a notification in plain words. Set up before anything else can fail.
    this.context.subscriptions.push({ dispose: configureErrorReporting({
      t,
      channel: (entry) => this.channel.error(entry),
      // Resolved on each report: the data folder is a setting the person can change while the window runs.
      logFile: () => errorLogFile(this.data()),
      // linkTargets: a message may name a screen or the log as link markup; the notification draws it as a link.
      // The error's own log file pins "[the log](log:last)" to that file (errors.log entry), not the newest log.
      toast: (severity, text, labels, log) => (severity === "warning" ? vscode.window.showWarningMessage(linkTargets(text, log ?? null), ...labels)
        : vscode.window.showErrorMessage(linkTargets(text, log ?? null), ...labels)),
      showOutput: () => this.channel.show(true),
      openLog: (file) => void safe("extension open errors log", () => this.openFile(file)),
      copyPath: (file) => void safe("extension copy errors log path", () => this.copyPath(file)),
    }) });
    this.client = new DaemonClient(() => readSession(sessionFile(this.data())));
    this.limiter = new ToastLimiter(this.limits(), () => Date.now(), t);
    // Shown only while something runs or needs attention (updateBar); hidden otherwise.
    this.bar.name = t("Saropa Translate status");
    this.notices = new NoticeGate(this.showNotice);
    // globalState: asked once per installation, not once per workspace. The notification is shown
    // directly, not through NoticeGate, which keeps only the newest waiting notice and could drop it.
    this.rate = new RatePrompt({
      get: (key) => context.globalState.get(key),
      update: (key, value) => context.globalState.update(key, value),
      show: (message, ...buttons) => vscode.window.showInformationMessage(message, ...buttons),
      open: (url) => vscode.env.openExternal(vscode.Uri.parse(url)),
      copy: (text) => vscode.env.clipboard.writeText(text),
      log: (line) => this.log.appendLine(line),
      t,
    });
    this.sidebar = new Sidebar(t, () => this.repo() !== null, () => this.projectFolder());
    const newId = () => crypto.randomBytes(12).toString("hex");
    const readOrNull = (file: string): string | null => {
      try {
        return fs.readFileSync(file, "utf8");
      } catch {
        // A missing file is a normal answer for the cache and the fixtures.
        return null;
      }
    };
    // Fixture mode (screenshots): files feed the screens and nothing runs.
    const fixtures = loadFixtures(process.env, readOrNull, new Date());
    // The cache used to sit in the data folder on the system drive; move it once before the first check reads it.
    this.migrateCache();
    this.scheduler = new Scheduler({
      children: this.checkChildren,
      definitions: KINDS,
      context: (kind, progress, previous) => this.checkContext(kind, progress, previous),
      cache: new CheckCache({ read: readOrNull, write: (file, body) => {
        // A cache that cannot be written only costs a re-check next time, so it is a warning with the file named, not a
        // failure thrown into the check that produced the result.
        try {
          // Fix: a burst of checks could use every file handle of the host and the write failed with EMFILE for no reason
          // the person could act on; it now waits and retries (cacheIo.writeWithRetry). Synchronous writes never overlap
          // on one file and writeFileSync always closes its handle, so nothing is left open on a failure.
          writeWithRetry(file, body, {
            write: (f, b) => {
              fs.mkdirSync(path.dirname(f), { recursive: true });
              fs.writeFileSync(f, b, "utf8");
            },
            // A blocking wait on a private buffer: the cache interface is synchronous and the wait is at most 0.4 s.
            sleep: (ms) => { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms); },
          });
        } catch (err) {
          // Fix: the text blamed disk space and folder rights for every cause, including too many open files.
          const text = describeWriteFailure(err, t);
          reportError("check cache write", err, { what: text.what, todo: text.todo, paths: [file], severity: "warning" });
        }
      },
      // Exclusive create makes the in-flight lock: only one window gets it.
      create: (file, body) => {
        try {
          fs.mkdirSync(path.dirname(file), { recursive: true });
          fs.writeFileSync(file, body, { encoding: "utf8", flag: "wx" });
          return true;
        } catch (err) {
          // Another window holds the lock: the normal answer, not a failure.
          if ((err as NodeJS.ErrnoException)?.code === "EEXIST") {
            return false;
          }
          // Any other failure is reported, then rethrown: the cache's caller decides what a failed lock means.
          reportError("check lock create", err, { what: t("A check lock file could not be created."),
            todo: t("Free disk space or fix the folder rights, then check again."), paths: [file], severity: "warning", quiet: true });
          throw err;
        }
      },
      // Atomic move for a stale lock: of two windows that renamed the same file, one gets false (ENOENT).
      rename: (from, to) => {
        try {
          fs.renameSync(from, to);
          return true;
        } catch (err) {
          // The file is gone: another window won the takeover and will create the new lock.
          if ((err as NodeJS.ErrnoException)?.code === "ENOENT") {
            return false;
          }
          // Fix: any other refusal (EPERM or EACCES from a file handle or a scanner) used to read as "another window won",
          // so a stale lock that could not be moved was never removed and nothing said why. It is reported with the
          // file named and rethrown, so the cache falls open (runs the check) instead of waiting for ever.
          reportError("check lock takeover", err, { what: t("A stale check lock file could not be moved aside."),
            todo: t("Delete the file by hand, then check again."), paths: [from], severity: "warning" });
          throw err;
        }
      },
      // Fix: the heartbeat rewrote the lock in place, so a window reading during the rewrite saw an empty file, took it
      // for stale and replaced a live lock (two copies of the machine-wide check). Written beside and renamed over it.
      replace: (file, body) => {
        const partial = `${file}.${process.pid}.tmp`;
        try {
          fs.writeFileSync(partial, body, "utf8");
          fs.renameSync(partial, file);
        } catch (err) {
          try {
            fs.rmSync(partial, { force: true });
          } catch {
            // Nothing left to clean.
          }
          throw err;
        }
      },
      remove: (file) => {
        try {
          fs.rmSync(file, { force: true });
        } catch (err) {
          // A stale lock that cannot be removed delays the next check; the file is named so it can be deleted by hand.
          reportError("check lock remove", err, { what: t("A check lock file could not be removed."),
            todo: t("Delete the file by hand, then check again."), paths: [file], severity: "warning" });
        }
      } }, () => this.cacheDir(), () => this.projectFolder(), this.buildStamp()),
      timers: REAL_TIMERS,
      now: () => new Date(),
      // A window in the background does no start-up checks; they wait for its first focus.
      focused: () => vscode.window.state.focused,
      folder: () => this.projectFolder(),
      failureLog: (kind, text) => this.checkFailureLog(kind, text),
      // The checks' lines go to this extension's log and, when installed, to Saropa Log Capture.
      log: (line) => {
        this.log.appendLine(line);
        this.captureLog.write(line);
      },
      mark: (text) => this.captureLog.mark(text),
      frozen: fixtures ? fixtures.checks : null,
    });
    this.runs = new RunService({
      t, repo: () => this.repo(), buildRepo: () => this.buildRepo(), python: () => this.python(),
      logRoot: (tab) => this.logRootFor(tab),
      // Every line a run prints, live, in the Output panel's Saropa Translate channel (its own log file has it too).
      output: (line) => this.channel.info(line),
      // Runs say their messages in VS Code's language (plan 4.6 item 2); the go-ahead is still removed per run.
      env: () => this.childBase(), now: () => new Date(), suspendWatch: () => this.scheduler.suspendWatch(),
      requestCheck: (kind, reason) => this.scheduler.request(kind, reason),
      onChange: (section, run) => this.runChanged(section, run),
      disabled: () => fixtures !== null, newId,
      // A paused translation run is kept in global state, so Resume works after an editor restart; it is
      // offered only in the project it belongs to.
      kept: {
        get: (key) => context.globalState.get<unknown>(`runService.${key}`),
        set: (key, value) => void safe("extension save run setting", () => context.globalState.update(`runService.${key}`, value)),
      },
      project: () => this.projectFolder(),
      // W6: a model run waits while the background helper translates the open project (one model on the card).
      // Fixture mode serves recorded helper documents, which are no real job, so nothing is held back there.
      helperTranslating: () => fixtures === null && !!helperJobOn(this.lastStatus, this.projectNames(this.projectFolder())),
      // Activity plan Step 5: a translation or redo a person clicks joins the helper's line. Not in fixture mode (no
      // run starts there) or the report build (no helper).
      ...(TRANSLATION_FEATURES && fixtures === null ? { queue: this.runQueue() } : {}),
      fallbackNotice: (text) => void safe("extension fallback notice", () => vscode.window.showWarningMessage(linkTargets(text))),
    });
    this.helperService = new HelperService({ repo: () => this.repo(), python: () => this.python(), env: () => this.childBase(),
      // The restart decision reads the helper's last status (idle_check.refused, running jobs).
      doc: () => this.lastStatus,
      // Read right before any kill (the poll's copy can be stale when several windows share one helper), and one shared
      // marker per refusal so only one window restarts it.
      live: () => this.client.status().then((d) => d, () => null),
      claim: () => claimRestartMarker(this.data()),
      log: (l) => this.log.appendLine(l), kill: (child) => killTree(child, undefined),
      // The helper's own output goes to a live log in the hub data folder (owner: "nothing for me to inspect").
      logRoot: () => this.data() });
    this.helperMonitor = new HelperMonitor({
      owned: () => this.helperService.owned(),
      starting: () => this.helperService.starting(),
      now: () => Date.now(),
      poll: () => void safe("extension poll refresh", () => this.refresh(false)),
      asking: () => this.idleRuns.checkUnderWay(),
      changed: () => this.screens.sendTab("settings", true),
    });
    // The switch is read at each poll, so turning it on or off takes effect at the next status answer
    // (settingsChanged polls at once). Its state redraws Settings and Projects, the screens that show it.
    this.idleRuns = new IdleRuns({
      // Fixture mode (screenshots) reads as off, so it never starts a helper or queues a job.
      enabled: () => fixtures === null && this.config().get<boolean>("run.backgroundWhenIdle", false) === true,
      helper: this.helperService,
      act: (action) => this.client.act(action),
      poll: () => void safe("extension poll refresh", () => this.refresh(false)),
      // Offered on the card when this window has no log file of its own.
      logFolder: () => this.helperLogFolder(),
      silent: () => this.helperMonitor.silent(),
      busy: () => this.helperMonitor.busy(),
      stopped: () => this.helperMonitor.stopped(),
      now: () => Date.now(),
      // Setup > Projects shows each project's idle state too, so it is redrawn with Settings.
      changed: () => (["settings", "projects"] as const).forEach((tab) => this.screens.sendTab(tab, true)),
      log: (l) => this.log.appendLine(l),
      // Fixture mode serves recorded documents: leftover idle jobs there are not real, so none is canceled.
      mayCancel: () => fixtures === null,
    });
    // One store for the screens and the automatic commit, so Finish shows what the automatic commit did.
    const screenKept: KeptStore = {
      get: (key) => context.globalState.get<unknown>(`screenKept.${key}`),
      set: (key, value) => void safe("extension save kept screen state", () => context.globalState.update(`screenKept.${key}`, value)),
    };
    this.autoCommit = new AutoCommit({
      t, kept: screenKept, git: () => gitRunner(), folder: () => this.projectFolder(),
      check: (kind) => this.scheduler.get(kind) as never, requestCheck: (kind, reason) => this.scheduler.request(kind, reason),
      now: () => new Date(), log: (line) => this.log.appendLine(line),
      // A translation write under way in any section holds the commit, so no half-written file is committed.
      // Fix: between two writes of one click (a list of rows) no run is under way, yet the files are not all written.
      writing: () => this.screens.writingAction()
        || SECTION_IDS.some((s) => { const r = this.runs.state(s); return r?.phase === "running" && !!r.writesTranslations; }),
      // The project's before-commit steps (its own cleanup) run first. Read late: afterRun is made just below.
      preparing: (folder) => this.afterRun.preparing(folder),
      // Finish redraws with the new commit or refusal, whichever screen is open.
      changed: () => this.screens.sendTab("finish"),
      // The Git step settled: the project's automatic steps after translation may run now (or are stopped).
      ended: (folder, outcome, why) => this.afterRun.gitStepEnded(folder, outcome, why),
    });
    this.afterRun = new AfterRunAuto({
      t, kept: screenKept, folder: () => this.projectFolder(),
      check: (kind) => this.scheduler.get(kind) as never,
      start: (request) => this.runs.start(request),
      requestCheck: (kind, reason) => this.scheduler.request(kind, reason),
      now: () => new Date(), log: (line) => this.log.appendLine(line),
      // The steps wait for a click that is still writing.
      acting: () => this.screens.writingAction(),
      // After Translating shows the waiting step or the last automatic run's outcome.
      changed: () => this.screens.sendTab("after"),
      // The before-commit steps ended: the automatic commit goes on, or stops with the failed step's reason.
      prepared: (folder, failure) => this.autoCommit.prepared(folder, failure),
    });
    this.rulesAuto = new RulesAuto({
      t, kept: screenKept, start: (request) => this.runs.start(request),
      requestCheck: (kind, reason) => this.scheduler.request(kind, reason), log: (line) => this.log.appendLine(line),
    });
    this.alwaysRemove = new AlwaysRemoveBroken({
      t, start: (request) => this.runs.start(request), log: (line) => this.log.appendLine(line),
      acting: () => this.screens.writingAction(),
      // The removal is the setting's, not a click's: the window says so once, with the way to the list.
      removed: (count, project) => this.notices.offer({ severity: "info",
        text: count === 1 ? t("Removed 1 broken translation in {project} (Always remove broken translations is on). The app shows US English there.", { project })
          : t("Removed {count} broken translations in {project} (Always remove broken translations is on). The app shows US English there.", { project, count }),
        actions: [{ label: t("Show Removed Translations"), run: () => this.openScreen("problems") }] }),
    });
    this.findingFix = new FindingFix({
      t, start: (request) => this.runs.start(request), log: (line) => this.log.appendLine(line),
      // The one notice gate: the outcome of a quick fix is always shown, one at a time with the window's other notices.
      notify: (severity, text, actions) => this.notices.offer({ severity, text, actions }),
      writeTemp: (text) => problemsFiles.writeTemp(text), removeTemp: (file) => problemsFiles.removeTemp(file),
      // The tool's own action id format: 32 lowercase hex characters.
      newActionId: () => crypto.randomUUID().replace(/-/g, ""),
      openTranslate: () => this.openScreen("translate"), openProblems: () => this.openScreen("problems"),
      openLog: (file) => void safe("extension open fix log", () => this.openFile(file)),
    });
    this.screens = new ScreenHost({
      t, factory: this.panelFactory(), scheduler: this.scheduler, runs: this.runs,
      logFolders: () => this.logFoldersNow(),
      otherLogs: () => this.otherLogsNow(),
      logPlaces: () => this.logPlacesNow(),
      // Integrator fix: both services were made without their deps. RenderService then answered
      // "not available yet" to every preview, and LookupService guessed the folder from the active
      // editor instead of using this window's project (the same folder the screens show).
      services: new ServiceRouter({
        render: new RenderService({ repo: () => this.repo(), python: () => this.python(), log: (l) => this.log.appendLine(l),
          // The preview child's messages in VS Code's language too (plan 4.6 item 2).
          env: () => this.childBase() }),
        lookup: new LookupService(() => this.lookupContext()),
      }),
      project: () => this.projectRef(), dev: () => this.developerFunctions(), translation: TRANSLATION_FEATURES,
      // A click that wrote translations has ended: the commit and the steps that waited for it may go on.
      writesEnded: () => { void safe("extension auto commit after writes", () => this.autoCommit.attempt()); this.afterRun.startPutOff(); },
      // A repair write asks fresh; a frame takes the last answer, so drawing never reads the disk.
      outdated: (fresh) => (fresh ? this.checkOutdated() : this.outdated),
      options: () => this.gearOptions(), strings: () => this.screenStrings(), lang: vscode.env.language,
      flags: () => this.config().get<Record<string, string>>("flags", {}),
      openFile: (file, line) => this.openFile(file, line), copyText: (text) => vscode.env.clipboard.writeText(text), executeCommand: (command, ...args) => vscode.commands.executeCommand(command, ...args),
      newId, fixtures, log: (line) => this.log.appendLine(line),
      // Open or closed sections are the user's choice for every project, kept across restarts.
      folds: {
        all: () => context.globalState.get<Record<string, boolean>>("screenFolds", {}),
        set: (id, open) => void safe("extension save section fold", () => context.globalState.update("screenFolds",
          { ...context.globalState.get<Record<string, boolean>>("screenFolds", {}), [id]: open })),
      },
      // Values a tab keeps across reloads (the last unused-files scan): the same global state as the folds, under
      // one prefix so a tab's key can never collide with another stored value.
      kept: screenKept,
      // Translate > Finish: the git program VS Code's Git extension uses, and its diff against HEAD.
      git: { run: gitRunner(), openChange: (file, change) => this.openChange(file, change) },
      // UX redesign W7: the home's "Also running" lists the helper's open jobs from the last status poll, and its
      // Pause, Resume, Stop and Run Next go through the status menu's own job path (setup check, one model run).
      jobs: () => (this.lastStatus?.jobs || []).filter((j) => !FINAL_JOB_STATES.has(j.state)),
      // Finish reads Git again after a job's end, also one that started and ended before it was ever drawn.
      endedJobs: () => (this.lastStatus?.jobs || []).filter((j) => FINAL_JOB_STATES.has(j.state)),
      // Activity passes the control's extra fields (a queue position, Pause After {language}) and shows its outcome in
      // the list itself, so a success raises no notice.
      jobAction: (kind, jobId, extra) => this.jobCommand(kind, jobId, extra, true),
      // Activity's "Also on this PC": the Saropa processes, read from the operating system when the fold asks.
      processes: () => readProcesses(),
      // Integrator wiring (W2-2/W2-9): without it every "choose a file" control resolved null, so a
      // project whose translation files were not detected could never be pointed at them.
      pickFile: async (request) => {
        const picked = await vscode.window.showOpenDialog({
          title: request.title, openLabel: request.action, filters: request.folders ? undefined : request.filters,
          // A folder request (the tool and data folders, settings UI plan step 6) picks folders only.
          canSelectFiles: !request.folders, canSelectFolders: !!request.folders, canSelectMany: false,
          defaultUri: request.folder ? vscode.Uri.file(request.folder) : undefined,
        });
        // Cancel gives undefined; the tab then says nothing was chosen.
        return picked?.[0]?.fsPath ?? null;
      },
      // The Folders row's Change Folder / Use Default Folder for the tool's data folder: the machine-scoped `dataPath`
      // setting, saved at once. The setting-change handler then refreshes everything that reads the data folder.
      setDataFolder: async (folder) => {
        try {
          await this.config().update("dataPath", folder ?? "", vscode.ConfigurationTarget.Global);
          return true;
        } catch (err) {
          // A settings file that cannot be written (read only, damaged) is said on the row by the caller.
          this.channel.warn(`dataPath could not be saved: ${String((err as Error)?.message || err)}`);
          return false;
        }
      },
      // Open Folder on an Ollama model folder row: VS Code's own command shows the folder in File Explorer. Only a
      // folder the tab's scan listed reaches here (enginesBlobs checks it). A refusal resolves false, so the row says
      // the folder could not be opened instead of the click doing nothing.
      revealFolder: async (folder) => {
        try {
          await vscode.commands.executeCommand("revealFileInOS", vscode.Uri.file(folder));
          return true;
        } catch {
          return false;
        }
      },
      // Engine tab, Export Settings: a toast (never modal) with the file's path and Copy Path / Copy JSON. Not awaited by
      // the click; the Engine card already says where the file is, so a closed toast loses nothing.
      exportedFile: (file) => void safe("extension exportedFile", () => this.offerExportedFile(file)),
      // Setup > Projects' Open (UI plan 4.3b): the project's folder in a NEW window, so this window keeps its own
      // project (style guide 2.3) and the person sets that project up inside it. Only a folder the tool listed
      // reaches here (projects.ts looks it up by name). A refusal resolves false and the row says so.
      openProject: async (folder) => {
        try {
          await vscode.commands.executeCommand("vscode.openFolder", vscode.Uri.file(folder), { forceNewWindow: true });
          return true;
        } catch {
          return false;
        }
      },
      // Setup > Settings shows this extension's VS Code settings with real controls (settings UI plan
      // step 6, owner ruling O-S1). Reading gives the value in use, the package.json default included.
      // The helper's starter, for the Settings card's Stop (inventory row daemon.serve). The starter never sets
      // the owner go-ahead; a stopped window takes the helper it started with it (disposed below).
      helper: this.helperService,
      // Idle runs' state and its Try Again, for the Settings screen's "Background and idle runs" card.
      idleRuns: this.idleRuns,
      helperStatus: this.helperMonitor,
      readSetting: (key) => this.config().get<unknown>(key),
      writeSetting: (key, value) => this.writeOwnSetting(key, value),
    });
    this.suite = new SuiteHost({
      context, t, log: (line) => this.log.appendLine(line), data: () => this.data(), repo: () => this.repo(),
      python: () => this.python(), openFolders: () => this.openFolders(), projectFolder: () => this.projectFolder(),
      hasFiles: (folder) => this.hasFiles(folder), projectName: (folder) => this.projectName(folder),
      setProject: (folder) => this.setProject(folder), openScreen: (tab, focus) => this.openScreen(tab, focus, undefined, false),
      openPage: (id) => this.openPage(id),
      // The poll's newest answer; a sibling asking between polls gets a fresh one.
      status: async () => (TRANSLATION_FEATURES ? this.client.status().catch(() => null) : null),
      prereq: () => this.scheduler.get("prereq"),
    });
  }

  /** Make an open folder this window's project (a deep link names it); redraw when that changes it. */
  private setProject(folder: string): void {
    const before = this.projectFolder();
    this.activeFolder = folder;
    if (this.projectFolder() !== before) {
      this.projectChanged();
    }
  }

  // ---- screens and checks (W1-A) ---------------------------------------------------

  /**
   * Every name a project folder goes by for the background helper (W6): the folder's own name, and for the open
   * project its name in the tool's project list (the project check reads it), since the helper names jobs by that.
   * Empty for no folder.
   */
  private projectNames(folder: string | null): string[] {
    if (!folder) {
      return [];
    }
    const names = [path.basename(folder)];
    const open = this.projectFolder();
    // The listed name is known only for the open project; another folder goes by its folder name alone.
    if (open && projectKey(open) === projectKey(folder)) {
      const data = this.scheduler.get("project")?.data as { project?: { name?: unknown; registered?: unknown } } | null | undefined;
      if (data?.project?.registered && typeof data.project.name === "string") {
        names.push(data.project.name);
      }
    }
    return names;
  }

  /**
   * W6: a background job's Run Now or Resume is a person starting a model run, so it waits like any other while this
   * window's model run goes on the same project (two models on one card for the same files). Says so with Show It,
   * which opens the running run's screen, and returns the refusal (null when nothing holds the job back). The caller
   * shows it: in the clicked card for a click on a screen (jobCommand). The helper's own scheduled starts are never
   * held back.
   */
  private refuseJobStart(job: JobRow): JobFailure | null {
    const running = this.runs.modelRunning();
    // No model run here, or one whose project is not known: nothing to hold back.
    if (!running?.project) {
      return null;
    }
    const names = this.projectNames(running.project).map((n) => n.toLowerCase());
    if (!names.includes(String(job.project || "").toLowerCase())) {
      return null;
    }
    // The same words and button as on the screens (causes.ts model_busy), so the refusal reads one way everywhere.
    // Fix (UX redesign W7): Show It opened the tab that started the run (Review for a redo), but a translation or
    // redo is shown on the home's run panel; panelTab names the tab that shows it, as the screens' refusal does.
    const shownOn = panelTab(running);
    const text = causeText(t, { code: "model_busy", facts: { tab: shownOn } });
    // Fix: this was a notification at the top of VS Code for a click in Activity's list; it is now said in that card,
    // with the same Show It button (the run's own row is on Activity, where the click was).
    return { text: `${text.line} ${text.fix}`, fix: text.action ?? { label: t("Show It"), tab: "activity" } };
  }

  /** The open project as the screens name it: the folder name, never a chosen or registered name. */
  private projectRef(): ProjectRef | null {
    const folder = this.projectFolder();
    return folder ? { name: path.basename(folder), folder } : null;
  }

  /**
   * Save one of this extension's VS Code settings from Setup > Settings into the user's settings
   * (Global), the store the gear menus write, so the gear tick and the screen switch show one value.
   * Only a setting package.json declares is written: an undeclared key has no default, and writing it
   * would leave a stray entry no screen reads. The change event that follows redraws the screens.
   */
  private async writeOwnSetting(key: string, value: unknown): Promise<void> {
    const c = this.config();
    if (c.inspect(key)?.defaultValue === undefined) {
      throw new Error(`not a ${SECTION} setting: ${key}`);
    }
    await c.update(key, value, vscode.ConfigurationTarget.Global);
  }

  /** The C-F gear options from the settings, each with its contract default. */
  private gearOptions(): Record<string, boolean> {
    const c = this.config();
    return Object.fromEntries(Object.entries(GEAR_OPTIONS).map(([key, def]) => [key, c.get<boolean>(key, def)]));
  }

  /** Developer functions: the Setup gear option, or on by itself when the open folder is the tool (C-F). */
  private developerFunctions(): boolean {
    const folder = this.projectFolder();
    // The build checkout, not the running tool: an installed copy runs its bundle, never the open folder.
    const repo = this.buildRepo();
    return this.config().get<boolean>("setup.developerFunctions", false) || (!!folder && !!repo && samePath(folder, repo));
  }

  /** The screen strings for the display language (fallback.pageStrings merges the fragments, W1-C). */
  private screenStrings(): Record<string, string> {
    const repo = this.repo();
    // Without the tool files the screens show the prerequisite card, whose words the screen kit carries.
    // pageStrings catches a missing or damaged fragment itself (a locale with no file is normal and must not report), so
    // no per-read trap is needed here.
    return repo ? pageStrings(dashboardFolder(repo), vscode.env.language, (f) => fs.readFileSync(f, "utf8")) : {};
  }

  /**
   * Open a file in an editor tab (Open Log, a problem's line), or show a folder in the system file manager (a
   * path link may name either); a failure is logged, not thrown at the screen.
   */
  private async openFile(file: string, line?: number): Promise<void> {
    // A folder has no text editor: VS Code's own command shows it in the file manager.
    if (diskKind(file) === "folder") {
      await vscode.commands.executeCommand("revealFileInOS", vscode.Uri.file(file));
      return;
    }
    const at = new vscode.Position(Math.max(0, (line || 1) - 1), 0);
    try {
      await vscode.window.showTextDocument(vscode.Uri.file(file), { selection: new vscode.Range(at, at), preview: false });
    } catch (err) {
      this.log.appendLine(`open ${file}: ${String((err as Error)?.message || err)}`);
      // Fix: a file with no text editor (binary bytes, no right to read) made the click do nothing visible.
      // VS Code's own open shows an editor tab that says why.
      try {
        await vscode.commands.executeCommand("vscode.open", vscode.Uri.file(file));
      } catch (again) {
        this.log.appendLine(`open ${file}: ${String((again as Error)?.message || again)}`);
      }
    }
  }

  /**
   * VS Code's built-in Git extension API, activated on first use; null when it is off or missing. Each answer
   * also hands its git program to gitCli, so Finish runs the same Git as the Source Control view.
   */
  private async gitApi(): Promise<GitApiLite | null> {
    const ext = vscode.extensions.getExtension<{ getAPI(version: 1): GitApiLite }>("vscode.git");
    // The Git extension can be disabled by the person; the screens then use "git" on the PATH.
    if (!ext) {
      return null;
    }
    try {
      const api = (ext.isActive ? ext.exports : await ext.activate()).getAPI(1);
      setGitPath(api.git.path);
      return api;
    } catch (err) {
      // getAPI throws while Git is disabled in the settings ("git.enabled": false).
      this.log.appendLine(`git extension: ${String((err as Error)?.message || err)}`);
      return null;
    }
  }

  /**
   * Finish's Show Changes: VS Code's own diff of the file against HEAD (no diff screen of the tool's own). A new
   * file has no committed version, so it opens as it is; a deleted one shows its committed text. Without the
   * Git extension API the Git extension's own command is tried. False when nothing could be opened.
   */
  private async openChange(file: string, change: Change): Promise<boolean> {
    const uri = vscode.Uri.file(file);
    try {
      if (change === "untracked" || change === "added") {
        await vscode.window.showTextDocument(uri, { preview: true });
        return true;
      }
      const api = await this.gitApi();
      if (!api) {
        await vscode.commands.executeCommand("git.openChange", uri);
        return true;
      }
      const committed = api.toGitUri(uri, "HEAD");
      if (change === "deleted") {
        await vscode.commands.executeCommand("vscode.open", committed);
        return true;
      }
      await vscode.commands.executeCommand("vscode.diff", committed, uri, t("{file}: changes since the last commit", { file: path.basename(file) }));
      return true;
    } catch (err) {
      this.log.appendLine(`show changes ${file}: ${String((err as Error)?.message || err)}`);
      return false;
    }
  }

  /** The context of one check run: read-only children only, never the owner go-ahead. */
  private checkContext(kind: CheckKind, progress: (event: ProgressEvent) => void, previous: CheckResult | null): CheckContext {
    const repo = this.repo();
    const python = this.python();
    // Both conditions false: a check never hands on the owner go-ahead (contract C-C).
    // Policy (pageGate OwnerSignal): a check carries no owner signal, so it keeps the environment it inherited, markers
    // included; it is read-only and never reaches the guard. The one exception is the readiness check: it exists to
    // prove what a Translate click spawns with, so its child gets the environment a click gets ("click" signal), and the
    // guard block of its answer is the proof. It still never carries the go-ahead or the click signal.
    const parent = this.childBase();
    const extra = { [PROGRESS_ENV]: PROGRESS_VALUE, PYTHONUNBUFFERED: "1", NO_COLOR: "1" };
    const env: Record<string, string> = { ...childEnvFor(parent, false, false, [], kind === "readiness" ? "click" : "none"), ...extra };
    const cwd = repo || this.projectFolder() || os.homedir();
    // A kind running several commands at once passes its own progress sink, which merges their lines into one count.
    const child = (args: string[], onProgress?: (event: ProgressEvent) => void) => runCheckChild(spawn, python[0],
      [...python.slice(1), ...args], { cwd, env, timeoutMs: CHECK_TIMEOUT_MS, progress: onProgress ?? progress,
      // Registered by kind so Stop ends exactly the children this check spawned.
      track: (c) => this.checkChildren.track(kind, c) });
    this.log.appendLine(`check ${kind}: context for ${this.projectFolder() || "no folder"}`);
    // The scheduler has no "started" event; it asks for this context as a check starts, so the
    // sidebar's spinner begins here.
    this.queueView();
    return {
      project: this.projectRef(), repo, data: this.data(), python, previous, progress, exists: fs.existsSync,
      // The readiness check reads the very environment a click spawns with, and the one the window inherited.
      env,
      parentEnv: parent,
      // The text list's hand-chosen folder and file, from the screens' kept store (same "screenKept." prefix).
      manifestPlace: keptPlace(this.context.globalState.get<unknown>(`screenKept.${MANIFEST_PLACE_KEY}`), this.projectFolder() || ""),
      // The readiness check compares it with the tool files' own version.
      extensionVersion: String(this.context.extension?.packageJSON?.version || "") || undefined,
      // A part of a check that fails alone still has a log to open (the screen never shows its output).
      failureLog: (text: string) => this.checkFailureLog(kind, text),
      exec: (args: string[]) => child(args),
      // Without the tool files there is no script; the prerequisite check gates every kind that calls this.
      cli: (args: string[], onProgress?: (event: ProgressEvent) => void) =>
        child([path.join(repo || "", "scripts", "translate.py"), ...args], onProgress),
    };
  }

  /** Where logs about `about` (page, tab or check kind) go; never into a protected project. */
  private logRootFor(about: string): string {
    const repo = this.repo();
    // A bundled tool's own logs go to the data folder: an update deletes the extension folder.
    const tool = repo && writableRoot(repo, this.context.extensionPath, this.data(), fs.existsSync);
    return logRoot(about, {
      project: this.projectFolder(), tool, data: this.data(),
      isProtected: (folder) => isProtectedFolder(folder, this.repo(), this.python()),
    });
  }

  /** Every reports folder that may hold run logs (the project's when writable, the data folder's, the tool's old one), for Check > Logs. */
  private logFoldersNow(): string[] {
    const repo = this.repo();
    // Same tool folder rule as logRootFor: a bundled tool's old logs sit where an update may remove them.
    const tool = repo && writableRoot(repo, this.context.extensionPath, this.data(), fs.existsSync);
    return logFolders({ project: this.projectFolder(), tool, data: this.data(),
      isProtected: (folder) => isProtectedFolder(folder, this.repo(), this.python()) });
  }

  /**
   * The tool's other log files for Check > Logs: the helper's records and the setup changes in the hub data folder,
   * model server logs, errors.log and benchmark run results. The old %LOCALAPPDATA% data folder is read too while it
   * exists, because logs written before the move stay there.
   */
  private otherLogsNow(): string[] {
    const { data, legacy } = this.logPlacesNow();
    return findOtherLogs({ data, legacy, reports: [...this.logFoldersNow(), ...legacy.map((root) => path.join(root, LOG_FOLDER))] });
  }

  /** The data folder, and the old %LOCALAPPDATA% one when it is a different folder (logs written before the move). */
  private logPlacesNow(): { data: string; legacy: string[] } {
    const data = this.data();
    const local = (process.env.LOCALAPPDATA || "").trim();
    const old = local ? path.join(local, "saropa-translate") : "";
    return { data, legacy: old && path.resolve(old) !== path.resolve(data) ? [old] : [] };
  }

  /** Open the file Saropa Log Capture writes the check lines to; says so when there is none yet. */
  private async openCaptureLog(): Promise<void> {
    // Turned off, Capture writes nothing, so no later check would start a log: offer the setting.
    if (!vscode.workspace.getConfiguration("saropaCapture").get<boolean>("enabled", true)) {
      const settings = t("Open Settings");
      const pick = await vscode.window.showInformationMessage(t("Saropa Log Capture is turned off."), settings);
      if (pick === settings) {
        await vscode.commands.executeCommand("workbench.action.openSettings", "saropaCapture.enabled");
      }
      return;
    }
    const file = this.captureLog.logFile();
    // Capture opens its log with the first line, so right after start-up there may be none.
    if (!(file instanceof vscode.Uri)) {
      void safe("extension openCaptureLog", () => vscode.window.showInformationMessage(t("Saropa Log Capture has no log yet. One starts with the next check.")));
      return;
    }
    await vscode.commands.executeCommand("vscode.open", file);
  }

  /**
   * Which build of the extension this is, for the check cache: the version and the time this code file was built.
   * The time tells two builds of one version apart (a local package installed over the same version number), which
   * the version alone does not. Null when the file cannot be read: the cache then reads every result, as before.
   */
  private buildStamp(): string | null {
    try {
      return `${String(this.context.extension?.packageJSON?.version || "")}:${Math.round(fs.statSync(__filename).mtimeMs)}`;
    } catch {
      return null;
    }
  }

  /**
   * The log of a failed automatic check (choice C6): only failures write one.
   *
   * Fix: a check failing the same way on every rerun wrote a new file each time, filling the
   * project's reports folder and Audit > Reports. The same failure text of the same kind now
   * reuses its earlier log while that file still exists; a different failure gets a new one.
   */
  private checkFailureLog(kind: CheckKind, text: string): string | undefined {
    const root = this.logRootFor(kind);
    const key = `${root}\u0000${kind}\u0000${text}`;
    const earlier = this.failureLogs.get(key);
    // Removed by the user (or a cleanup): write it again so Open Log still opens something.
    if (earlier && fs.existsSync(earlier)) {
      return earlier;
    }
    try {
      const file = writeLog(root, `check ${kind}\n${text}`, new Date(), process.env, `check_${kind}`);
      this.failureLogs.set(key, file);
      return file;
    } catch {
      // The failure line still reaches the screen; only the log path is missing.
      return undefined;
    }
  }

  /** The real webview panels of the three screens, loading dashboard/screens.html once each. */
  private panelFactory(): PanelFactory {
    return {
      create: (section, title, events, preserveFocus) => {
        const repo = this.repo();
        const dashboard = repo ? dashboardFolder(repo) : path.join(this.context.extensionPath, "media");
        // Style guide 7.16: a screen opened without a person's click shows beside the work without taking focus.
        const panel = vscode.window.createWebviewPanel(`saropaTranslate.screen.${section}`, title,
          { viewColumn: vscode.ViewColumn.Active, preserveFocus: preserveFocus === true }, {
          enableScripts: true,
          // Kept while hidden so animations and the selection survive a tab switch; only three exist.
          retainContextWhenHidden: true,
          // The icon font is the one thing the screens load from outside dashboard/.
          localResourceRoots: [vscode.Uri.file(dashboard), vscode.Uri.file(this.codiconFolder())],
          enableCommandUris: false,
          enableForms: false,
        });
        panel.webview.html = this.screenHtml(panel.webview, dashboard, section);
        // Trapped: a throw in the message handler must not leave the click with nothing said.
        panel.webview.onDidReceiveMessage(safeHandler(`screen ${section} message`, events.message));
        this.panels.set(section, panel);
        // Both editor events are wrapped: a throw in the screen's own teardown or visibility hook reports, and the
        // listener stays registered for the next event.
        panel.onDidDispose(safeHandler(`screen ${section} dispose`, () => {
          this.panels.delete(section);
          events.disposed();
          // With no screen left the status bar takes over the activity line.
          this.queueView();
        }));
        panel.onDidChangeViewState(safeHandler(`screen ${section} view state`, (e: vscode.WebviewPanelOnDidChangeViewStateEvent) => {
          events.visibility(e.webviewPanel.visible);
          // The bar says the activity only while no screen is on view.
          this.queueView();
        }));
        return {
          post: (message) => void safe("extension post to screen", () => panel.webview.postMessage(message)),
          // Same column, and focus kept when the caller asks (style guide 7.16).
          reveal: (preserveFocus) => panel.reveal(undefined, preserveFocus === true),
          get visible() { return panel.visible; },
          dispose: () => panel.dispose(),
        };
      },
    };
  }

  /** Where VS Code's icon font is: the extension's own @vscode/codicons dependency. */
  private codiconFolder(): string {
    return path.join(this.context.extensionPath, "node_modules", "@vscode", "codicons", "dist");
  }

  /** dashboard/screens.html for one screen; a missing or broken template shows the reason (a build defect). */
  private screenHtml(webview: vscode.Webview, dashboard: string, section: SectionId): string {
    try {
      const template = fs.readFileSync(path.join(dashboard, "screens.html"), "utf8");
      return buildScreenHtml(template, {
        asUri: (rel) => webview.asWebviewUri(vscode.Uri.file(path.join(dashboard, ...rel.split("/")))).toString(),
        cspSource: webview.cspSource, nonce: makeNonce(crypto.randomBytes),
        lang: vscode.env.language, section,
        // Flags are pictures under dashboard/, already a resource root; img-src covers them.
        flagsBase: webview.asWebviewUri(vscode.Uri.file(path.join(dashboard, "flags"))).toString() + "/",
        // A checkout without npm install has no font; the screens then keep their stand-in shapes.
        codiconCss: fs.existsSync(path.join(this.codiconFolder(), "codicon.css"))
          ? webview.asWebviewUri(vscode.Uri.file(path.join(this.codiconFolder(), "codicon.css"))).toString()
          : undefined,
      });
    } catch (err) {
      const reason = String((err as Error)?.message || err).replace(/[&<>"]/g, "");
      this.log.appendLine(`screen ${section}: ${reason}`);
      // The page said only the raw error. It now says what failed, why and what to do (style guide 7.15). A page with
      // no script cannot make links, so no path is promised as one.
      const what = t("This screen could not be opened.");
      const fix = t("Reload the window. If it stays, reinstall the Saropa Translate extension.");
      return `<!DOCTYPE html><html><head><meta http-equiv="Content-Security-Policy" content="default-src 'none'"></head>`
        + `<body><h1>Saropa Translate</h1><p>${what}</p><p>${reason}</p><p>${fix}</p></body></html>`;
    }
  }

  /**
   * The openScreen command: a tab id or a screen id; from the palette (no id) the Translate home. W9: Overview is
   * no longer a tab, so "overview" from an old link or a sibling extension opens the home (protocol.tabOfLink).
   * The second argument is a focus for the tab (the hover's {problemId, key, locale} for Problems);
   * it used to be dropped, so the hover's problem link only opened the tab. The third is SIDEBAR_CLICK
   * when a sidebar row was clicked.
   */
  private openScreen(target: unknown, focus?: unknown, from?: unknown, byClick = true): void {
    const id: SectionId | TabId = isSectionId(target) ? target : tabOfLink(target) ?? "translate";
    // A link that names another project ("[its Languages page](tab:languages?project=NAME)"): the deep link openPage
    // makes that project this window's project, or says plainly that it is not open here and offers to open it.
    // Fix: a message about another project could only say "open its page"; now the link goes to that project's page.
    const inProject = focus && typeof focus === "object" ? (focus as { inProject?: unknown }).inProject : undefined;
    if (typeof inProject === "string" && inProject && isTabId(id)) {
      void safe("extension openScreen project", () => this.suite.openPage({ page: id, project: inProject,
        section: (focus as { section?: unknown }).section }));
      return;
    }
    // The screens are loaded from the tool folder: without it, offer to locate it instead of showing a
    // load error. A click deserves the notice even after the start-up one.
    if (!this.repo()) {
      this.repoNotice.reset();
      this.promptForRepo();
      return;
    }
    this.screens.open(id, focus, { byClick });
    // A sidebar click: the screen is open, so the clicked row's highlight is cleared (plan 4.1), leaving
    // one place that shows what is open. Any other caller leaves the sidebar as it is.
    if (from === SIDEBAR_CLICK) {
      this.sidebar.clearSelection();
    }
    // Ticks the matching Get Started step. Only a tab counts: a section id names no single step.
    if (isTabId(id)) {
      void safe("extension openScreen", () => vscode.commands.executeCommand("setContext", openedContext(id), true));
    }
  }

  /**
   * The Translate row's play icon (W4, owner decision D5): open the Translate home and start the run, as one click on
   * its Translate button does (W8). Only a click on the icon itself counts as that click: VS Code then hands the
   * command the row's own element (Sidebar.isPlayRow), and the run starts through the button's one-click token,
   * issued by the extension and used once. Any other call (the Command Palette, a key binding, another extension)
   * only presses the button's op, which opens the inline question, so the go-ahead never comes from a bare command.
   * Where the button asks first (the gear option "Ask before every file change", a paused run) or something blocks,
   * the same press shows the question or the steps, which is the visible outcome of the click.
   */
  private async translateNow(row?: unknown): Promise<void> {
    // The screens load from the tool folder; without it the click offers to locate the tool, as openScreen does.
    if (!this.repo()) {
      this.repoNotice.reset();
      this.promptForRepo();
      return;
    }
    // A click on the play icon: the run starts when the home offers its one-click start; else the press below.
    const started = this.sidebar.isPlayRow(row) && this.screens.clickOneClick("translate", TRANSLATE_KEY);
    if (!started) {
      await this.screens.press("translate", "translate");
    }
    void safe("extension translateNow", () => vscode.commands.executeCommand("setContext", openedContext("translate"), true));
  }

  /**
   * The Setup menu's Get Started item: the only way the walkthrough opens. The key is set first,
   * because the walkthrough does not exist for VS Code while its `when` clause is false.
   */
  private async getStarted(): Promise<void> {
    await vscode.commands.executeCommand("setContext", GET_STARTED_CONTEXT, true);
    // false: open in the current editor column, not to the side.
    await vscode.commands.executeCommand("workbench.action.openWalkthrough",
      `${this.context.extension.id}#${WALKTHROUGH_ID}`, false);
  }

  // ---- sidebar, status bar and notifications ------------------------------------

  /** Redraw the sidebar and status bar once, after the current turn (checks report many lines). */
  private queueView(): void {
    if (!this.viewQueued) {
      this.viewQueued = setImmediate(() => {
        this.viewQueued = null;
        this.updateView();
      });
    }
  }

  /** Work out the sidebar from the checks and runs, then the status bar. */
  private updateView(): void {
    try {
      const folder = this.projectFolder();
      const options = this.gearOptions();
      const number = (value: number) => value.toLocaleString(vscode.env.language);
      const time = (iso: string) => clockTime(iso, new Date(), vscode.env.language);
      // The frames, not the services: they carry each controller's own count and level (so the sidebar
      // and tab strips agree) and, in fixture mode, the sample run for screenshots.
      const frames = SECTION_IDS.map((s) => this.screens.frame(s));
      const runs = frames.map((f) => f.run).filter((r): r is RunState => r?.phase === "running");
      // Activity plan surface 2: no run rows; the Activity row spins while a run of this window or a helper job goes,
      // and the play icon hides while a run of this window goes or waits paused (a second start would be refused).
      const windowBusy = frames.some((f) => f.run?.phase === "running" || f.paused?.phase === "paused");
      const helperBusy = TRANSLATION_FEATURES && (this.lastStatus?.jobs || []).some((j) => j.state === "running");
      const state = sidebarState({
        check: (kind) => this.scheduler.get(kind), running: (kind) => this.scheduler.isRunning(kind),
        // No tab row spins for a run any more: Activity is the one place that shows it.
        runningTabs: [],
        tabs: frames.flatMap((f) => f.tabs),
        option: (key) => !!options[key], folder: !!folder, time, number,
        // W4: the play icon or the first blocked step of the Translate row, from the Translate tab's own tests.
        gate: this.screens.gate("translate"), busy: { window: windowBusy, any: windowBusy || helperBusy },
      }, t);
      this.sidebar.update(state);
      // Fix: a paused translation run (the frame's paused bar, also loaded from global state after an
      // editor restart) was invisible in the status bar once its screen was closed, so a run waiting for
      // Resume could be forgotten. The first screen with one hands it to the bar.
      const paused = frames.map((f) => f.paused).find((r): r is RunState => r?.phase === "paused") || null;
      this.updateBar(!!folder, options, runs[0] || null, number, time, paused);
    } catch (err) {
      // A drawing fault must not stop checks or runs.
      this.log.appendLine(`sidebar: ${String((err as Error)?.message || err)}`);
    }
  }

  /** The one status bar item (plan 4A.7); hidden when nothing runs and nothing needs attention. */
  private updateBar(folder: boolean, options: Record<string, boolean>, run: RunState | null, number: (value: number) => string,
    time: (iso: string) => string, paused: RunState | null = null): void {
    const project = this.scheduler.get("project");
    const totals = folder ? projectTotals(project) : null;
    const checked = goodData(project)?.at;
    // The same two numbers the bar reports: broken text, plus warnings when they count as problems.
    const broken = totals?.broken || 0;
    const countWarnings = !!options["audit.warningsAsProblems"];
    const warnings = countWarnings ? totals?.warnings || 0 : 0;
    const change = this.trend.observe(this.projectFolder(), checked, totals ? broken + warnings : null, countWarnings);
    // Read after observe so the latest check is the chart's last bar.
    const history = this.trend.history(this.projectFolder());
    const input: BarInput = {
      folder, toolFound: this.repo() !== null, run,
      // The bar needs only the counts and the tab whose screen holds the paused bar with Resume.
      paused: paused ? { tab: paused.tab, done: paused.done ?? 0, total: paused.total ?? paused.done ?? 0 } : null,
      daemon: this.lastStatus ? statusModel(this.lastStatus, null, t, this.reasons()) : null,
      // The prerequisite check reruns on every window focus; showing it would flicker.
      checking: CHECK_KINDS.some((k) => k !== "prereq" && this.scheduler.isRunning(k)),
      blocked: prereqReason(this.scheduler.get("prereq"), t), failed: folder && !!project && !project.ok,
      broken, warnings, change, history, ...coverageProp(folder ? goodData(project)?.data : null, number),
      checked: checked ? time(checked) : "", number,
      screenOpen: this.screenVisible(), failure: folder ? this.otherFailure() : null,
      failedHelp: this.failureHelp("project"),
    };
    // The line is worked out at each paint, so a check's elapsed time is current. A run is a plain link to
    // Activity on the bar (Activity plan surface 1), so it has no line of its own.
    const paint = () => {
      this.paintStatusItem({ ...input, activity: this.activityNow(number) }, paused);
    };
    paint();
    // The elapsed time moves each second, only while something runs; otherwise no timer is left going.
    this.stopActivityTick();
    if (input.checking) {
      // Trapped: a throw here repeats every second, so it is reported once and then counted, never silent.
      this.activityTick = setInterval(safeHandler("status bar tick", paint, { severity: "warning" }), 1000);
    }
  }

  /** The activity line of a running check as the status bar says it now, or null. */
  private activityNow(number: (value: number) => string): string | null {
    const now = Date.now();
    // The prerequisite check reruns on every window focus; naming it would flicker.
    const kind = leadingCheck(CHECK_KINDS.filter((k) => k !== "prereq"), this.scheduler);
    if (!kind) {
      return null;
    }
    const activity = checkActivity(kind, this.scheduler.progress(kind), this.scheduler.runningSince(kind), t,
      this.scheduler.step(kind));
    return activityLine(activity, since(activity.since, now), t, number, since(activity.step?.since, now));
  }

  /** What clears a failed check, in one sentence, when the tool named its cause; else "". */
  private failureHelp(kind: CheckKind): string {
    const result = this.scheduler.get(kind);
    const cause = result && !result.ok ? result.error?.cause : undefined;
    return cause && cause.code !== "unknown" ? causeText(t, cause, CHECK_TAB[kind]).fix || "" : "";
  }

  /** The first failed check besides the project check (which has its own item), or null. */
  private otherFailure(): BarInput["failure"] {
    const kind = CHECK_KINDS.find((k) => k !== "prereq" && k !== "project" && this.scheduler.get(k)?.ok === false);
    return kind ? { name: checkName(kind, t), tab: CHECK_TAB[kind], help: this.failureHelp(kind) } : null;
  }

  /**
   * One redraw of the sidebar a second from now while `running` (a window translation goes), so its elapsed time moves;
   * none otherwise. A one-shot timer re-armed by each redraw, so a run that ends leaves no timer going.
   */
  private tickSidebar(running: boolean): void {
    // Any earlier tick is replaced: a redraw that came sooner already showed the current time.
    if (this.sidebarTick) {
      clearTimeout(this.sidebarTick);
      this.sidebarTick = null;
    }
    if (running) {
      this.sidebarTick = setTimeout(safeHandler("sidebar tick", () => {
        this.sidebarTick = null;
        this.queueView();
      }, { severity: "warning" }), 1000);
    }
  }

  /** Stop the status bar's elapsed-time tick. */
  private stopActivityTick(): void {
    if (this.activityTick) {
      clearInterval(this.activityTick);
      this.activityTick = null;
    }
  }

  /** Put one bar input onto the VS Code item, with what its click does. */
  private paintStatusItem(input: BarInput, paused: RunState | null): void {
    const item = barItem(input, t);
    // Kept for the status menu, which opens later (also from the Command Palette).
    this.barHeading = menuHeading(item);
    if (!item) {
      this.bar.hide();
      return;
    }
    // The tooltip's paths become links (style guide 7.15).
    paintBar(this.bar, item, (id) => new vscode.ThemeColor(id), (text) => linkedTooltip(text, this.projectFolder()));
    // Activity plan section 3: a run under way or paused (any kind) and a check at work open Activity, the one list
    // of what runs and waits, with its controls; every other click that opens a screen opens the Translate home (W9:
    // it took over Overview's language table).
    const command: string | vscode.Command = item.click === "statusMenu" ? "saropaTranslate.statusMenu"
      : item.click === "locateTool" ? "saropaTranslate.chooseRepoFolder"
        : item.click === "running" || (item.click === "paused" && paused) || item.click === "run"
          ? { command: "saropaTranslate.openScreen", title: t("Activity"), arguments: ["activity", undefined, STATUS_CLICK] }
          // A failed check's click opens the tab that shows it, with its failure card.
          : item.click === "failure" && input.failure ? { command: "saropaTranslate.openScreen", title: t("Open"), arguments: [input.failure.tab, undefined, STATUS_CLICK] }
          : { command: "saropaTranslate.openScreen", title: t("Translate"), arguments: ["translate", undefined, STATUS_CLICK] };
    // Bug fix (click gave "Actual command not found, wanted to execute saropaTranslate.openScreen ..."): a command
    // object with arguments is cached by the extension host under a one-time "__vsc..." id, and assigning a new object
    // drops the previous id at once while the window still shows it until the update round-trips. This method repaints
    // every second while a check runs, so a click often landed on a dropped id. Assign only when the command differs,
    // so the id the window shows stays valid for as long as the click target is unchanged.
    const key = JSON.stringify(command);
    if (key !== this.barCommandKey) {
      this.barCommandKey = key;
      this.bar.command = command;
    }
    this.bar.show();
  }

  /**
   * The toast after Export Settings: the saved file's path with Copy Path and Copy JSON. Copy JSON reads the file when
   * clicked, so it copies what is on disk now; a file that cannot be read is said in a second toast with what to do,
   * never silently (the card of the Engine tab already carries the success line).
   */
  private async offerExportedFile(file: string): Promise<void> {
    const copyPath = t("Copy Path");
    const copyJson = t("Copy JSON");
    const pick = await vscode.window.showInformationMessage(t("Engine settings saved to {file}.", { file }), copyPath, copyJson);
    if (pick === copyPath) {
      await vscode.env.clipboard.writeText(file);
    } else if (pick === copyJson) {
      let text: string;
      try {
        text = fs.readFileSync(file, "utf8");
      } catch (err) {
        void vscode.window.showWarningMessage(t("The settings file could not be read to copy it ({reason}). Open {file} and copy its text by hand.",
          { reason: String((err as Error)?.message || err), file }));
        return;
      }
      await vscode.env.clipboard.writeText(text);
    }
  }

  /** One VS Code notification, never modal. */
  private readonly showNotice: ShowNotice = (severity, text, labels, log) => {
    const show = severity === "hard" ? vscode.window.showErrorMessage
      : severity === "soft" ? vscode.window.showWarningMessage : vscode.window.showInformationMessage;
    // Fix: link markup in a notice's text ("[the log](log:last)") was shown as typed. It is drawn as links now, and the
    // log link opens the notice's own log when it has one.
    return show(linkTargets(text, log ?? null), ...labels);
  };

  /** True while the user can see a screen (any of the three, or one in particular). */
  private screenVisible(section?: SectionId): boolean {
    return section ? !!this.panels.get(section)?.visible : [...this.panels.values()].some((p) => p.visible);
  }

  /** Start the new-broken comparison from the last cached check of the folder now open. */
  private seedBroken(): void {
    const cached = goodData<ProjectCheck>(this.scheduler.get("project"));
    this.broken = brokenByLanguage(cached?.data);
    // The time of the check compared with, so the notice can say "since the check at ...".
    this.brokenAt = cached ? cached.data?.generated_at || cached.at : null;
  }

  /**
   * New broken text, found while no screen is visible (plan 4A.6). Fix (owner report 2026-12-04): the notice
   * said only "13 more texts translated wrongly in 4 languages." while nothing was translating, and offered
   * "Do not show again", which turned these alerts off in every project for good. It now says a check found
   * them, since which check, what ran in between and why, offers Show These Texts only (closing it
   * dismisses this one), and the problems stay on the sidebar and status bar either way.
   */
  private noticeNewBroken(result: CheckResult): void {
    const data = result.kind === "project" && result.ok ? result.data as ProjectCheck : null;
    const after = brokenByLanguage(data);
    // A failed or empty check keeps the earlier counts to compare with.
    if (!after || !data) {
      return;
    }
    const time = (iso: string) => clockTime(iso, new Date(), vscode.env.language);
    const notice = newBrokenNotice({
      project: data.project?.name || path.basename(this.projectFolder() || ""),
      before: this.broken, after, beforeAt: this.brokenAt, afterAt: data.generated_at || result.at,
      ended: this.ended, reread: typeof data.incremental?.reread === "number" ? data.incremental.reread : null,
      reused: typeof data.incremental?.reused === "number" ? data.incremental.reused : null,
    }, t, time, (kind) => kindWords(kind, t));
    this.broken = after;
    this.brokenAt = data.generated_at || result.at;
    // A saved "off" from the old one-click button still applies; Setup > Settings marks it and turns it back on.
    if (!notice || this.screenVisible() || !this.config().get<boolean>("notifyNewProblems", true)) {
      return;
    }
    this.notices.offer({ text: notice.text, severity: "soft", actions: [
      { label: t("Show These Texts"), run: () => this.openScreen("problems", notice.focus) },
    ] });
  }

  /** Keep one ended run or job for the new-broken notice (oldest dropped past ENDED_KEPT). */
  private recordEnded(id: string, work: EndedWork): void {
    // Each run reports its end more than once; one entry is enough.
    if (this.endedIds.has(id)) {
      return;
    }
    this.endedIds.add(id);
    this.ended.push(work);
    if (this.ended.length > ENDED_KEPT) {
      this.ended.shift();
    }
  }

  /**
   * The Run menu shows Pause After This Language only while a translation run with another language to go
   * is running (hidden for single-language runs, as on the run bar). Set only when the answer changes.
   */
  private multiLanguageContext(): void {
    const on = SECTION_IDS.some((s) => {
      const run = this.runs.state(s);
      return run?.phase === "running" && !!run.pausable && (run.languages ?? 0) > 1;
    });
    if (on !== this.multiLanguage) {
      this.multiLanguage = on;
      void safe("extension multiLanguageContext", () => vscode.commands.executeCommand("setContext", MULTI_LANGUAGE_RUN_CONTEXT, on));
    }
    // Keep Going in the Run menu only while a run waits to pause after its language (as on the run bar).
    const pending = SECTION_IDS.some((s) => {
      const run = this.runs.state(s);
      return run?.phase === "running" && !!run.pauseAfterLanguage;
    });
    if (pending !== this.pauseAfterLanguage) {
      this.pauseAfterLanguage = pending;
      void safe("extension multiLanguageContext", () => vscode.commands.executeCommand("setContext", PAUSE_AFTER_LANGUAGE_CONTEXT, pending));
    }
  }

  /** A run changed: the screen's run bar, the sidebar, and a notification when it ends unseen (C11). */
  private runChanged(section: SectionId, run: RunState): void {
    this.screens.runChanged(section);
    this.multiLanguageContext();
    // A line that only says a click finished (Save Diagnostics) is no run, so the suite's journal does not list it. What
    // follows below passes it over by itself: it wrote nothing and no person started it as a run (auto).
    if (!run.reported || run.phase !== "done") {
      this.suite.runChanged(run);
    }
    // A translation run that ended well may leave files to commit (only if the project asked).
    this.autoCommit.runChanged(run);
    // After it (the Git step comes first): the project's own steps after translation, when the owner turned any on.
    this.afterRun.runChanged(run);
    // The run's files are committed now, not at some later check. After the after-run service, which has just
    // recorded its before-commit steps: the commit waits for those.
    void safe("extension auto commit after run", () => this.autoCommit.attempt());
    this.queueView();
    // Before the return below: a successful run counts whether or not its screen is visible. Not
    // awaited, and it never rejects, so it cannot delay or change what follows.
    void safe("extension runChanged", () => this.rate.runChanged(run));
    // A run a click started (not a screen's own preview) that ended is kept, so a later new-broken notice
    // can name it if it ended between two checks.
    if (!run.auto && run.phase !== "running" && run.phase !== "paused") {
      this.recordEnded(`run:${run.id}`, { label: run.label, endedAt: run.endedAt || new Date().toISOString() });
    }
    // runEnds is asked every time (exactly once per change), so a run seen running is recognized when it ends, once.
    const ended = this.runEnds.ended(run);
    const enabled = !!this.gearOptions()["run.notifyOnEnd"];
    // A run a person started that failed is told at once, wherever its screen is: the one failure toast (below).
    if (ended && run.phase === "failed" && run.userStarted && !run.quiet) {
      this.toastFailedRun(run);
      return;
    }
    // Owner request: a translation run or redo that finished says how many texts it translated,
    // whether or not a screen is visible (no page draws the run since it moved to the sidebar). It owns that run's
    // end: the older notice below stays silent for it, so there are never two notifications for one run.
    // Fix (review): it returned for every finished translation, so one that wrote nothing got no notice at all; now
    // only a finish notice with text ends here, and any other end falls through to the older notice
    // (notifier.runEndNotice decides both, so the choice has unit tests).
    const choice = runEndNotice(run, ended, enabled, this.screenVisible(section), t, (value) => value.toLocaleString(vscode.env.language));
    if (!choice) {
      return;
    }
    if (choice.kind === "finished") {
      this.showFinishedNotice(run, choice.notice);
      return;
    }
    const actions = [{ label: t("Open"), run: () => this.openScreen(run.tab) }];
    // Fix (owner: "no toasts even pointing to logs"): a failed run's notice opens its own log, where the full output is.
    if (run.phase === "failed" && run.log) {
      const file = run.log;
      // `void`: a notice action returns nothing, and openFile catches and logs its own errors.
      // Copy Path sits right after Open Log (index 1): the same log, its path on the clipboard.
      actions.unshift({ label: t("Open Log"), run: () => void safe("extension open log from notice", () => this.openFile(file)) },
        { label: t("Copy Path"), run: () => void safe("extension copy log path from notice", () => this.copyPath(file)) });
    }
    // Fix (owner report 2026-12-04): "Do not show again" on a failed run's notice silenced every later
    // failure too. Only a successful run's notice offers it; the sidebar gear turns it back on.
    if (run.phase !== "failed") {
      // `void`: turnOffRunNotice reports a failed save to the person itself, so nothing is left to catch.
      actions.push({ label: t("Do not show again"), run: () => void safe("extension stop run notices", () => this.stopRunNotices()) });
    }
    this.notices.offer({ text: runEndedText(run, t), severity: run.phase === "failed" ? "hard" : "info", actions, ...(run.log ? { log: run.log } : {}) });
  }

  /**
   * The one failure toast of a run a person started (direct or through the helper's line): the same plain sentence the
   * card shows, with a button that opens the screen whose card (RunState.anchor) holds the failure and its fix.
   * Activity is history only, so the failure must reach the person here and in the card, never only there.
   * De-duplicated by run id: a run's end is reported once even if the state is posted again.
   */
  private toastFailedRun(run: RunState): void {
    if (this.toastedFailures.has(run.id)) {
      return;
    }
    this.toastedFailures.add(run.id);
    const actions = [{ label: t("Show It"), run: () => this.openScreen(run.tab) }];
    // A failed run's full output is in its own log; offered beside the jump, never instead of it.
    if (run.log) {
      const file = run.log;
      actions.push({ label: t("Open Log"), run: () => void safe("extension open log from notice", () => this.openFile(file)) },
        { label: t("Copy Path"), run: () => void safe("extension copy log path from notice", () => this.copyPath(file)) });
    }
    this.notices.offer({ text: runEndedText(run, t), severity: "hard", actions, ...(run.log ? { log: run.log } : {}) });
  }

  /** Runs whose failure toast was already raised (toastFailedRun's de-dup). */
  private readonly toastedFailures = new Set<string>();

  /**
   * Rewrite <data>/tool.json after a passed prerequisite check (one runs at every start): the commit
   * check installed in a project reads it, and an updated or moved tool would otherwise break it.
   */
  private recordTool(result: CheckResult): void {
    const found = result.kind === "prereq" && result.ok ? (result.data as PrereqData) : null;
    // Without a usable Python or the tool files there is nothing true to write. An out-of-date window writes
    // nothing either: it would point the commit check back at the old version's tool.
    if (!found?.python.ok || !found.python.path || !found.tool.found || !found.tool.folder || this.checkOutdated()) {
      return;
    }
    const file = path.join(this.data(), TOOL_RECORD);
    const body = toolRecord(found.tool.folder, found.python.path);
    try {
      if (fs.existsSync(file) && fs.readFileSync(file, "utf8") === body) {
        return;
      }
      fs.mkdirSync(path.dirname(file), { recursive: true });
      // Written beside and renamed, so a commit running now never reads half a file.
      const partial = `${file}.${process.pid}.tmp`;
      fs.writeFileSync(partial, body, "utf8");
      fs.renameSync(partial, file);
    } catch (err) {
      this.log.appendLine(`tool record: ${String((err as Error)?.message || err)}`);
      // The line above is the old diagnostic; the report adds the log-file entry with the path, as a warning (the commit
      // check falls back to its own lookup when the record is missing).
      reportError("tool record write", err, { what: t("The tool location record could not be written."),
        todo: t("Free disk space or fix the folder rights; the commit check then finds the tool."), paths: [file],
        severity: "warning", quiet: true });
    }
  }

  /** Project folders whose commit check was already looked at in this window. */
  private readonly refreshedChecks = new Set<string>();

  /**
   * Once per project and window, after a passed prerequisite check: `guard <folder> refresh` rewrites an installed
   * commit check that an older version wrote. An installed script is otherwise only written by `guard install`, so
   * a fix to it, or a moved data folder, never reached a project. It adds no check and touches no hook.
   */
  private refreshCommitCheck(): void {
    const folder = this.projectFolder();
    const found = this.scheduler.get("prereq");
    const prereq = found?.ok ? (found.data as PrereqData) : null;
    const repo = this.repo();
    // Without a project, a usable Python and the tool nothing can run; an out-of-date window writes nothing.
    if (!folder || !repo || !prereq?.python.ok || !prereq.tool.found || this.refreshedChecks.has(folder) || this.checkOutdated()) {
      return;
    }
    this.refreshedChecks.add(folder);
    void safe("extension refresh commit check", async () => {
      const python = this.python();
      const out = await runCheckChild(spawn, python[0],
        [...python.slice(1), path.join(repo, "scripts", "translate.py"), "guard", folder, "refresh", "--json"],
        // No owner signal or go-ahead, like a check: this starts no model and writes one generated file.
        { cwd: repo, env: { ...childEnvFor(this.childBase(), false, false, [], "none"), PYTHONUTF8: "1" },
          timeoutMs: CHECK_TIMEOUT_MS, progress: () => undefined });
      if (out.reason !== "exit" || out.code !== 0) {
        // Logged only: the commit check card reads the state itself and shows the warning with its Repair button.
        this.log.appendLine(`commit check refresh ${folder}: ${out.stderr || out.reason}`);
        return;
      }
      if ((out.json as { refreshed?: boolean } | null)?.refreshed) {
        this.log.appendLine(`commit check refresh ${folder}: rewritten`);
        this.scheduler.request("reports", "commit check refreshed");
      }
    });
  }

  /** Look again whether a newer version is installed; the open screens are redrawn when the answer changes. */
  private checkOutdated(): OutdatedWindow | null {
    const running = String(this.context.extension?.packageJSON?.version || "");
    const next = running ? outdatedWindow(this.context.extensionPath, running, this.hostStartedAt, {
      list: (folder) => {
        try {
          return fs.readdirSync(folder);
        } catch (err) {
          // outdatedWindow treats a throw as "nothing newer is known"; the real cause is logged first.
          reportFsFailure("extensions folder list", err, folder, t("The folder of installed extensions could not be read."));
          throw err;
        }
      },
      read: (file) => {
        try {
          return fs.readFileSync(file, "utf8");
        } catch {
          // No list of removed folders is the normal state of a fresh extensions folder.
          return null;
        }
      },
      createdAt: (file) => {
        try {
          return fs.statSync(file).birthtimeMs;
        } catch {
          return null;
        }
      },
    }) : null;
    const changed = next?.installed !== this.outdated?.installed;
    this.outdated = next;
    // Stored first: the redraw asks for the new answer.
    if (changed) {
      this.screens.outdatedChanged();
    }
    return next;
  }

  // ---- section overflow menus ------------------------------------------------------

  /** Refresh: rerun every check of a section's tabs, open or not. */
  private refreshSection(section: SectionId): void {
    for (const tab of SECTION_TABS[section]) {
      for (const kind of controllerOf(tab).checks) {
        this.scheduler.request(kind, "refresh");
      }
    }
    this.queueView();
    vscode.window.setStatusBarMessage(t("Saropa: refreshing"), 3000);
  }

  /** The screen a run command acts on: a section id from a screen or a caller, or undefined (every screen) from the palette. */
  private runSection(arg: unknown): SectionId | undefined {
    return isSectionId(arg) ? arg : undefined;
  }

  /**
   * Stop whatever runs; says so when nothing does. A single run or helper job is stopped on Activity, by its row.
   */
  private stopRuns(section: unknown): void {
    if (!this.screens.stopRun(this.runSection(section))) {
      vscode.window.setStatusBarMessage(t("Nothing is running."), 4000);
    }
  }

  /**
   * Pause the running translation run (the command). Every answer has its own line (every click has an
   * outcome). Fix (review): "already pausing" and "the pause request could not be written" both read
   * "Nothing to pause", which was wrong for both.
   */
  private pauseRuns(section: unknown): void {
    const answer = this.screens.pauseRun(this.runSection(section));
    const line = answer === "asked" ? t("Pausing: the run stops once the texts already sent are written.")
      : answer === "already" ? t("The run is already pausing. It stops once the texts already sent are written.")
        // The run goes on; Stop is the way left to end it now (7.11: the line names its fix).
        : answer === "failed" ? t("The pause request could not be written, so the run goes on. Use Stop to end it now.")
          : t("Nothing to pause. Only a translation run can pause.");
    vscode.window.setStatusBarMessage(line, 4000);
  }

  /**
   * Pause After This Language (the command): the running translation run finishes the language under way,
   * then pauses before the next one; Resume goes on with the languages left. Every answer has its own line.
   */
  private pauseRunsAfterLanguage(section: unknown): void {
    const answer = this.screens.pauseRun(this.runSection(section), "language");
    const line = answer === "asked" ? t("Pausing after this language: the run finishes it, then pauses.")
      : answer === "already" ? t("The run is already pausing.")
        // The last language has no next one to stop before; Pause stops it now (7.11: the line names the fix).
        : answer === "last" ? t("The run is on its last language. Use Pause to stop it now.")
          : answer === "failed" ? t("The pause request could not be written, so the run goes on. Use Stop to end it now.")
            : t("Nothing to pause. Only a translation run can pause.");
    vscode.window.setStatusBarMessage(line, 4000);
  }

  /**
   * Keep Going (the command): take back Pause After This Language, so the run goes on past the language under
   * way. Every answer has its own line; a run that already paused shows Resume on its paused bar.
   */
  private keepRunsGoing(section: unknown): void {
    const answer = this.screens.keepGoingRun(this.runSection(section));
    const line = answer === "kept" ? t("The run keeps going past this language.")
      // The pause request stays, so the run pauses after the language as asked; Stop ends it now (7.11).
      : answer === "failed" ? t("The pause request could not be taken back, so the run pauses after this language. Use Stop to end it now.")
        // A plain Pause stops after the texts already sent; it cannot be taken back, and Resume follows it.
        : answer === "pausing" ? t("The run is pausing now and cannot keep going. Use Resume once it has paused.")
          : t("No run is waiting to pause after its language.");
    vscode.window.setStatusBarMessage(line, 4000);
  }

  /**
   * Resume one paused translation run (the command). Several waiting: a quick pick (not a modal) lists them,
   * so the owner resumes the one meant; the run's screen opens, where its run bar or refusal shows.
   */
  private async resumeRuns(section: unknown): Promise<void> {
    const answer = await this.screens.resumeRun(this.runSection(section), async (runs) => {
      const pick = await vscode.window.showQuickPick(runs.map((run) => ({
        label: run.label,
        description: t("{done} of {total} texts done", { done: (run.done ?? 0).toLocaleString(vscode.env.language),
          total: (run.total ?? 0).toLocaleString(vscode.env.language) }),
        run,
      })), { placeHolder: t("Choose the paused run to resume") });
      return pick?.run;
    });
    // Only "none" needs words: a resumed run shows on its opened screen, and a dismissed pick is its own outcome.
    if (answer === "none") {
      vscode.window.setStatusBarMessage(t("Nothing is paused."), 4000);
    }
  }

  /** The reports folder that holds the logs about `about` (a tab). */
  private logFolder(about: string): string {
    return path.join(this.logRootFor(about), LOG_FOLDER);
  }

  /**
   * Show a log folder in the file manager; with `copy`, its path goes on the clipboard instead (Copy Path beside Open
   * Log Folder). Nothing is created in a project just to be opened or copied.
   */
  private async openLogFolder(about: string, copy = false): Promise<void> {
    const folder = this.logFolder(about);
    if (!fs.existsSync(folder)) {
      const none = t("No log has been written yet.");
      void safe("extension openLogFolder", () => vscode.window.showInformationMessage(none));
      // Also in the card the click came from: the toast alone leaves the card with no visible outcome (global rule: every
      // tap emits a visible outcome). `about` names the tab whose card holds the Open Logs button.
      if (isTabId(about)) {
        this.screens.notice(about, t("Open Logs"), none);
      }
      return;
    }
    await (copy ? this.copyPath(folder) : vscode.env.openExternal(vscode.Uri.file(folder)));
  }

  /** The dump under way, so a second click waits for it instead of reading everything twice. */
  private dumping: Promise<void> | null = null;

  /**
   * Save Diagnostics (owner: "dump all the information for debugging to JSON or markdown or both"): everything this
   * window, the tool's data folder and the project's translation records hold, as one JSON and one Markdown file in the
   * hub data folder's reports. `tab` is the screen tab it was pressed on.
   */
  private saveDiagnostics(tab?: unknown): Promise<void> {
    this.dumping ??= this.dumpDiagnostics(isTabId(tab) ? tab : null).finally(() => { this.dumping = null; });
    return this.dumping;
  }

  /** The work of saveDiagnostics: progress while it reads, then where the files are, on the screen and as a notification. */
  private async dumpDiagnostics(tab: TabId | null): Promise<void> {
    const label = t("Save Diagnostics");
    let saved: DumpResult;
    try {
      saved = await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: t("Saving diagnostics...") }, async (progress) => {
        // Quick checks nobody opened yet run first; the long ones are saved as they are.
        if (!this.scheduler.frozen) {
          await readMissing(this.scheduler, KINDS, 30_000);
        }
        return saveDiagnostics({ reports: path.join(this.data(), LOG_FOLDER), now: new Date(), env: process.env, ...this.diagnosticsSources(),
          onStep: (title) => progress.report({ message: title }) });
      });
    } catch (err) {
      const reason = lastLine(String((err as Error)?.message || err));
      if (tab) {
        this.screens.notice(tab, label, t("Diagnostics could not be saved: {reason}", { reason }));
      }
      // Rethrown: the command's own trap writes it to the errors log and tells the person.
      throw err;
    }
    const line = t("Diagnostics saved: {file}. It names the JSON file that holds everything.", { file: saved.markdown });
    if (tab) {
      this.runs.reportDone(tab, label, line, { label: t("Copy Path"), copy: saved.markdown, isPath: true });
    }
    const open = t("Open");
    const copy = t("Copy Path");
    const copyJson = t("Copy JSON Path");
    // Not awaited: the notification can stay open, and the next dump must not wait for it.
    void safe("extension diagnostics saved", async () => {
      const pick = await vscode.window.showInformationMessage(line, open, copy, copyJson);
      if (pick === open) {
        await this.openFile(saved.markdown);
      } else if (pick) {
        await this.copyPath(pick === copy ? saved.markdown : saved.json);
      }
    });
  }

  /** The sections and folders of Save Diagnostics. Each section is read on its own, so one that fails costs only itself. */
  private diagnosticsSources(): { parts: DumpPart[]; folders: DumpFolder[]; files: DumpFolder[] } {
    const folder = this.projectFolder();
    const manifest = this.context.extension.packageJSON as { version?: string; contributes?: { configuration?: unknown } };
    /** Every value the editor keeps for the extension in one store. */
    const stored = (store: vscode.Memento) => Object.fromEntries(store.keys().map((key) => [key, store.get(key)]));
    const parts: DumpPart[] = [
      { id: "versions", title: "Versions and folders", read: () => ({
        extension: manifest.version, build: this.buildStamp(), translation_functions: TRANSLATION_FEATURES,
        vscode: vscode.version, app: vscode.env.appName, host: vscode.env.appHost, remote: vscode.env.remoteName ?? null, display_language: vscode.env.language,
        outdated_window: this.outdated, tool: this.repo(),
        python: this.python(), data_folder: this.data(), extension_folder: this.context.extensionPath, project: folder,
        open_folders: this.openFolders(), registered_names: this.projectNames(folder), reports_folders: this.logFoldersNow(), trusted: vscode.workspace.isTrusted,
      }) },
      systemPart(),
      environmentPart(process.env),
      { id: "settings", title: "Extension settings", read: () => Object.fromEntries(settingKeys(manifest.contributes?.configuration).map((key) => {
        const s = vscode.workspace.getConfiguration().inspect(key);
        return [key, { in_use: vscode.workspace.getConfiguration().get(key), default: s?.defaultValue, user: s?.globalValue, workspace: s?.workspaceValue, folder: s?.workspaceFolderValue }];
      })) },
      { id: "remembered", title: "What the editor remembers for the extension", read: () => ({
        everywhere: stored(this.context.globalState), this_workspace: stored(this.context.workspaceState) }) },
      { id: "other_extensions", title: "Other extensions", read: () => Object.fromEntries(vscode.extensions.all
        .filter((e) => !e.id.startsWith("vscode.")).map((e) => [e.id, { version: String((e.packageJSON as { version?: string }).version ?? ""), active: e.isActive }])) },
      gitPart(gitRunner(), folder),
      { id: "helper", title: "Background helper", read: () => ({ state: this.helperMonitor.state(), last_answer: this.lastStatus }) },
      { id: "processes", title: "Saropa processes on this PC", read: () => readProcesses() },
      { id: "runs", title: "Runs of this window", read: () => ({ ...this.runs.diagnostics(), ended: this.ended, broken_by_language: this.broken, broken_counted_at: this.brokenAt }) },
      ...checkParts(this.scheduler),
      ...this.screens.diagnostics(),
      // Read last, so it knows a check that failed while the rest was read; the Markdown file still shows it first.
      { id: TROUBLE_PART, title: "What failed", read: () => whatFailed(this.scheduler, this.runs.knownRuns(), this.lastStatus?.jobs ?? []) },
    ];
    const { data, legacy } = this.logPlacesNow();
    // Only folders that are there: most projects have one of the two record folders.
    const folders = [
      ...(folder ? [{ role: "project translation records", folder: path.join(folder, PROJECT_FOLDER) },
        { role: "project translation records (old place)", folder: path.join(folder, OLD_PROJECT_FOLDER) }] : []),
      ...this.logFoldersNow().map((f) => ({ role: "reports and logs", folder: f })),
      { role: "tool data", folder: data }, ...legacy.map((f) => ({ role: "tool data (old place)", folder: f })),
      { role: "VS Code log of this extension", folder: this.context.logUri.fsPath },
    ].filter((f) => fs.existsSync(f.folder));
    const files = [{ role: "VS Code extension host log", folder: path.join(path.dirname(this.context.logUri.fsPath), "exthost.log") }]
      .filter((f) => fs.existsSync(f.folder));
    return { parts, folders, files };
  }

  /** Every log of the project's and the tool's reports folders, their date folders included. */
  private allLogs(): string[] {
    // The project's own reports folder (any project tab's runs log there; W9: "translate" stands for them now that
    // Overview is gone) and the tool's.
    return [...new Set([this.logFolder("translate"), this.logFolder("engines")])]
      .flatMap((folder) => logFiles(folder, (dir) => {
        try {
          return fs.readdirSync(dir);
        } catch (err) {
          // logFiles treats a throw as "no logs from there"; an unreadable (not missing) folder is logged first.
          reportFsFailure("log folder list", err, dir, t("A log folder could not be read."));
          throw err;
        }
      }));
  }

  /** The newest log of a repair run, in an editor tab; with `copy`, its path on the clipboard instead (Copy Path). */
  private async openLastRepairLog(copy = false): Promise<void> {
    const log = logsNewestFirst(this.allLogs()).find((file) => {
      try {
        const handle = fs.openSync(file, "r");
        try {
          // The command is on the second line: the first 4 KB hold it, so a large log is never read whole.
          const head = Buffer.alloc(4096);
          return isRepairLog(head.toString("utf8", 0, fs.readSync(handle, head, 0, head.length, 0)));
        } finally {
          fs.closeSync(handle);
        }
      } catch {
        // A log that cannot be read is passed over; an older repair log may still open.
        return false;
      }
    });
    if (!log) {
      void safe("extension openLastRepairLog", () => vscode.window.showInformationMessage(t("No repair log has been written yet.")));
      return;
    }
    await (copy ? this.copyPath(log) : this.openFile(log));
  }

  /** The newest log of the project's and the tool's reports folders, in an editor tab; with `copy`, its path on the clipboard (Copy Path). */
  private async openLastLog(copy = false): Promise<void> {
    const log = newestLog(this.allLogs());
    if (!log) {
      void safe("extension openLastLog", () => vscode.window.showInformationMessage(t("No log has been written yet.")));
      return;
    }
    await (copy ? this.copyPath(log) : this.openFile(log));
  }

  /** The tool's own data folder, in the file manager. */
  private async openDataFolder(): Promise<void> {
    const folder = this.data();
    try {
      fs.mkdirSync(folder, { recursive: true });
    } catch (err) {
      // A folder that cannot be made cannot be shown: say so with the path, then stop (the command does not go on to open nothing).
      reportError("open data folder", err, { what: t("The tool's data folder could not be created."),
        todo: t("Check the data folder setting and the folder rights."), paths: [folder] });
      return;
    }
    await vscode.env.openExternal(vscode.Uri.file(folder));
  }

  /**
   * Open Report in Browser: the live report when the background helper runs, else a page written into
   * the extension's own storage from the newest check (nothing is written into the project).
   */
  private async openReport(): Promise<void> {
    if (this.lastStatus) {
      await this.openInBrowser();
      return;
    }
    const repo = this.repo();
    if (!repo) {
      // A click deserves the notice even after the start-up one.
      this.repoNotice.reset();
      this.promptForRepo();
      return;
    }
    const name = this.currentName();
    // The project is recorded by its first check; before that there is nothing to report.
    if (!name) {
      void safe("extension openReport", () => vscode.window.showInformationMessage(t("No report yet. This project has not been checked.")));
      // W9: the home runs the project check that records the project (Overview did before).
      this.openScreen("translate");
      return;
    }
    // Under the data root, not VS Code's globalStorage: nothing the tool writes may live on the system drive.
    const out = path.join(this.data(), "report");
    try {
      fs.mkdirSync(out, { recursive: true });
    } catch (err) {
      // No folder, no report: say so with the path instead of letting the command fail with a bare error.
      reportError("report folder", err, { what: t("The report could not be written."), why: t("Its folder could not be created."),
        todo: t("Free disk space or fix the folder rights, then write the report again."), paths: [out] });
      return;
    }
    const python = this.python();
    const dir = this.config().get<string>("dataPath", "").trim();
    const args = [...python.slice(1), path.join(repo, "scripts", "translate.py"), "report", "--format", "html", "--projects", name,
      "--out", out, ...(dir ? ["--settings-dir", dir] : [])];
    let problem = "";
    let code: number | null = null;
    // The hub's own plain words when the command crashed (hub/crash.py envelope on stdout, exit code 70).
    let crash: HubCrash | null = null;
    try {
      const result = await vscode.window.withProgress({ location: vscode.ProgressLocation.Window,
        title: t("Saropa: writing the report") }, () => runner(python[0], args, childEnv(this.childBase()), 120_000));
      crash = crashFromText(result.stdout);
      // Exit 1 still writes the page, in its error state; any other exit goes to the central log with its stderr.
      reportExit("report command", python[0], args, result, [0, 1]);
      if (result.code === 0 || result.code === 1) {
        await vscode.env.openExternal(vscode.Uri.file(path.join(out, "report.html")));
        return;
      }
      code = result.code;
      problem = [result.stdout, result.stderr].filter((x) => (x || "").trim()).join("\n--- messages ---\n").trim();
    } catch (err) {
      // The runner already reported why the command could not run (spawn, timeout, output size); the text goes to the card log.
      problem = String((err as Error)?.message || err);
    }
    this.log.error(`report failed (exit ${code ?? "none"}): ${problem.slice(-2000)}`);
    // Fix (owner: "not useful errors and no logging exposed"): the notice was a fixed sentence with no way to the
    // output. It now says the tool's last line and opens the whole output, kept in a log file.
    const file = this.writeEventLog("report", `report\n${[python[0], ...args].join(" ")}\n${problem}`, code);
    // A crash names itself in plain words (what, why, what to do); anything else shows the tool's last line.
    const last = crash ? crashSentence(crash) : lastLine(problem);
    const open = t("Open Log");
    const copy = t("Copy Path");
    // What failed and why, then what to do; the Open Log button holds the whole output.
    const failed = last ? t("The report could not be written: {reason}", { reason: last }) : t("The report could not be written.");
    // The notice and its button callback are trapped: a failing opener reports instead of vanishing.
    void safe("extension openReport notice", () => vscode.window.showWarningMessage(linkNotification(`${failed} ${crash?.todo || t("Open [the log](log:last) for the cause, then write the report again.")}`,
      // The exact log this failure wrote, so "the log" opens it and not whichever log is newest.
      this.projectFolder(), diskKind, file), ...(file ? [open, copy] : [])).then((choice) => {
      if (choice === open && file) {
        void safe("extension openReport", () => this.openFile(file));
      } else if (choice === copy && file) {
        // Copy Path: the same log's path on the clipboard.
        void safe("extension openReport copy path", () => this.copyPath(file));
      }
    }));
  }

  // ---- project of this window ----------------------------------------------------

  /**
   * The workspace folder of the last file editor that had focus. Remembered because a webview page
   * with focus leaves no active editor, which must not move the project back to the first folder.
   */
  private activeFolder: string | undefined;

  /** The folder the screens and checks last worked on (undefined before the first look). */
  private screensFolder: string | null | undefined;

  /** The mark on the failing line of a damaged project settings file; set once the checks are wired. */
  private settingsMarks: SettingsMarks | null = null;
  /** VS Code's Problems panel entries of the project check (findings surfacing item 3); set once checks start. */
  private panel: PanelController | null = null;

  private openFolders(): string[] {
    return (vscode.workspace.workspaceFolders || []).map((f) => f.uri.fsPath);
  }

  /** The project folder of this window (owner rule R37): derived, never asked for. */
  /** Where a screen's lookup runs: this window's project and tool, or null without either. */
  private lookupContext(): LookupContext | null {
    const folder = this.projectFolder();
    const repo = this.repo();
    if (!folder || !repo) {
      return null;
    }
    // The same plain trim the rest of the extension applies to the dataPath setting.
    return { folder, repo, python: this.python(), dataOverride: this.config().get<string>("dataPath", "").trim() };
  }

  private projectFolder(): string | null {
    return currentFolder(this.openFolders(), this.activeFolder, (folder) => this.hasFiles(folder));
  }

  /** Whether a folder holds translation files; looked up once, as this is asked very often. */
  private hasFiles(folder: string): boolean {
    let known = this.translated.get(folder);
    if (known === undefined) {
      known = hasTranslationFiles(folder, (dir): DirEntry[] | null => {
        try {
          return fs.readdirSync(dir, { withFileTypes: true }).map((e) => ({ name: e.name, dir: e.isDirectory() }));
        } catch (err) {
          // An unreadable folder has nothing to find; a folder that exists but cannot be read is logged.
          reportFsFailure("translation folder scan", err, dir, t("A folder could not be scanned for translation files."));
          return null;
        }
      });
      this.translated.set(folder, known);
    }
    return known;
  }

  /** Follow the active editor; redraw only when that moves the project to another folder. */
  private editorChanged(editor: vscode.TextEditor | undefined): void {
    const folder = editor && vscode.workspace.getWorkspaceFolder(editor.document.uri);
    // Output panes, untitled files and files outside the window keep the current project.
    if (!folder) {
      return;
    }
    const before = this.projectFolder();
    this.activeFolder = folder.uri.fsPath;
    if (this.projectFolder() !== before) {
      this.projectChanged();
    }
  }

  /** The registered name of a folder, read from the hub registry; null when it is not registered. */
  private projectName(folder: string): string | null {
    return registeredName(this.data(), folder, (file) => {
      try {
        return fs.readFileSync(file, "utf8");
      } catch {
        // A missing file reads as "no registry here"; the next name is tried.
        return null;
      }
    });
  }

  /** Something about the project changed: redraw the sidebar and status bar. */
  private projectChanged(): void {
    // The screens and checks drop their state only when the folder really changed: this method also
    // runs for a refresh or a settings edit, which must not throw away every check result.
    const folder = this.projectFolder();
    if (folder !== this.screensFolder) {
      this.screensFolder = folder;
      this.scheduler.projectChanged();
      this.screens.projectChanged();
      // The old project's mark must not stay on the screen of the new one.
      this.settingsMarks?.reset();
      // Nor its entries in the Problems panel.
      this.panel?.folderChanged(folder);
      this.recheckSettings();
      // The new folder's last check is what "new broken text" is measured against.
      this.seedBroken();
    }
    this.sidebar.refresh();
    this.queueView();
  }

  /** The registered name of the current project, or "" (no folder, or not audited yet). */
  private currentName(): string {
    const folder = this.projectFolder();
    return (folder && this.projectName(folder)) || "";
  }

  /** A section's gear: its options as checkboxes. */
  private sectionOptions(id: Section["id"]): Promise<void> {
    const folder = this.projectFolder();
    const repo = this.repo();
    return this.sidebar.options(id, () => this.config(), !!folder && !!repo && samePath(folder, repo));
  }

  /**
   * openPage with a plain id or none (the object form is suiteHost's): the screen tab of that page.
   * Ids of the removed form pages still work (tabOfPage); from the palette the person picks a tab.
   */
  private async openPage(id: unknown): Promise<void> {
    if (id === undefined) {
      const items = sections(t).flatMap((s) => s.entries.map((e) => ({ label: e.label, description: s.title, tab: e.tab })));
      const pick = await vscode.window.showQuickPick(items, { placeHolder: t("Choose a page") });
      if (pick) {
        this.openScreen(pick.tab);
      } else {
        void safe("extension openPage", () => vscode.window.showInformationMessage(t("Cancelled; nothing changed.")));
      }
      return;
    }
    const tab = tabOfPage(id);
    if (tab) {
      this.openScreen(tab);
      return;
    }
    void safe("extension openPage", () => vscode.window.showWarningMessage(t("That page does not exist. Open Saropa Translate from the activity bar.")));
  }

  // ---- settings and paths --------------------------------------------------

  private config(): vscode.WorkspaceConfiguration {
    return vscode.workspace.getConfiguration(SECTION);
  }

  /** One diagnostic line: to the Output panel's log channel and this session's log file (keys removed by LiveLog). */
  private diag(requested: "info" | "warn" | "error", line: string): void {
    // Fix: the scheduler's "Error: ..." and "Warning: ..." lines were all written as INFO, so a reader filtering the log
    // by level never saw a failure. The line's own word sets the level (the word Saropa Log Capture colors by).
    const level = /^Error:/.test(line) ? "error" : /^Warning:/.test(line) ? "warn" : requested;
    this.channel[level](line);
    const file = this.sessionFile();
    file?.line(`${level.toUpperCase()} ${line}`);
  }

  /** This activation's log file in the hub data folder, opened on first use; null when it cannot be written. */
  private sessionFile(): LiveLog | null {
    if (this.sessionLog || this.sessionLogFailed) {
      return this.sessionLog;
    }
    try {
      this.sessionLog = openLiveLog(this.data(), { what: "VS Code extension", file: "extension", pid: process.pid,
        command: `VS Code ${vscode.version}, extension ${String(this.context.extension?.packageJSON?.version || "")}` }, new Date(), process.env);
    } catch (err) {
      // Said once in the channel; the channel keeps working without the file.
      this.sessionLogFailed = true;
      this.channel.warn(`the extension log file could not be opened: ${String((err as Error)?.message || err)}`);
    }
    return this.sessionLog;
  }

  /**
   * Write one whole hub-level log (a failed setup check, a report that was not written) and return its path, or null
   * when it could not be written (said in the channel). The first line of `text` names what it is about.
   */
  private writeEventLog(what: string, text: string, code: number | null): string | null {
    try {
      // Exit 0 with output that could not be read is still a failure: "unreadable" never reads as done in the Logs list.
      return writeLog(this.data(), text, new Date(), process.env, what,
        { reason: code === null ? "spawn" : code === 0 ? "unreadable" : "exit", code });
    } catch (err) {
      this.channel.warn(`log ${what} could not be written: ${String((err as Error)?.message || err)}`);
      return null;
    }
  }

  /** The per-machine hub data folder (settings, audits, daemon session). */
  private data(): string {
    // One derivation (paths.ts dataRoot); the real drive and registry reads are in rootProbe.ts. The checkout is the
    // folder the tool runs from, as in the Python twin (paths.py default_root).
    const root = dataRoot(this.config().get<string>("dataPath", ""), process.env, os.homedir(), realProbe(this.repo()));
    // Short-lived files follow the data root, so none lands in the system temp folder.
    setTempRoot(root);
    return root;
  }

  /**
   * The folder that holds the check cache's `ui-cache` folder (paths.cacheBase): never the system drive's application
   * data folder unless the person chose it or the tool is the bundled copy.
   */
  private cacheDir(): string {
    return cacheBase(this.config().get<string>("dataPath", ""), process.env, this.repo(), this.context.extensionPath, this.data(),
      fs.existsSync);
  }

  /**
   * Move a cache left in the old place (the data folder) to the new one, once per start. Failure costs only the old
   * results, so it is a quiet warning that names the folder.
   */
  private migrateCache(): void {
    const from = path.join(this.data(), CACHE_FOLDER);
    const to = path.join(this.cacheDir(), CACHE_FOLDER);
    try {
      migrateCacheFolder(from, to, {
        exists: fs.existsSync,
        rename: (a, b) => fs.renameSync(a, b),
        copy: (a, b) => fs.cpSync(a, b, { recursive: true }),
        remove: (a) => fs.rmSync(a, { recursive: true, force: true }),
        mkdir: (a) => fs.mkdirSync(a, { recursive: true }),
      });
    } catch (err) {
      reportError("check cache move", err, { what: t("The saved check results could not be moved to the new folder."),
        todo: t("They are made again by the next checks. Delete the old folder by hand to remove it."), paths: [from],
        severity: "warning", quiet: true });
    }
  }

  /** The hub repository, or null when it is unset or wrong (callers then offer the folder picker). */
  private repo(): string | null {
    return repoRoot(this.config().get<string>("repoPath", ""), this.context.extensionPath, fs.existsSync);
  }

  /** The checkout the developer build commands run in, or null (paths.buildCheckout). */
  private buildRepo(): string | null {
    return buildCheckout(this.config().get<string>("repoPath", ""), this.context.extensionPath, this.openFolders(),
      fs.existsSync);
  }

  /** Give child processes the data folder setting; only a bundled tool decides its write folder by it. */
  private exportDataFolder(): void {
    // A checkout writes beside its own code, so its children keep the environment as it was.
    if (bundledTool(this.context.extensionPath, fs.existsSync)) {
      exportDataRoot(this.config().get<string>("dataPath", ""), process.env, this.startSettingsEnv);
    }
  }

  /**
   * Say that the folder is unset or wrong and offer the picker, at most once per session.
   *
   * Fix (owner F5 report): start-up, the report refresh, the dashboard and the setup check each called
   * this, so one missing folder stacked several warnings. Later calls now stay silent; the Setup
   * section and the status bar offer the folder picker for as long as the folder is missing.
   */
  private promptForRepo(): void {
    if (!this.repoNotice.take()) {
      return;
    }
    // Detection only offers: an open folder that looks like the tool still needs the consent below,
    // because the extension runs Python from it.
    const found = suggestedRepo(this.openFolders(), fs.existsSync);
    const use = found ? t("Use Found Tool") : t("Locate Tool");
    void safe("extension promptForRepo", () => vscode.window.showWarningMessage(found
      ? linkNotification(t("The Saropa Translate tool was found at {folder}. This sets where the tool is, not your project.", { folder: found }))
      : t("The Saropa Translate tool is not located yet. This is the tool's own folder, not your project."), use).then((choice) => {
      // A dismissed message changes nothing; the status bar keeps showing that the tool is needed.
      if (choice === use) {
        void safe("extension promptForRepo choice", () => (found ? this.useRepoFolder(found) : this.chooseRepoFolder()));
      }
    }));
  }

  /** Pick the checkout folder and store it in the user settings, refusing a folder that is not one. */
  private async chooseRepoFolder(): Promise<void> {
    // Open the picker at the best known default: the current checkout, else one open in this window.
    const start = this.repo() || suggestedRepo(this.openFolders(), fs.existsSync);
    // Hardening (review): the picker may start at an open workspace folder, so its title says plainly
    // that Python code from the chosen folder will run on this PC.
    const picked = await vscode.window.showOpenDialog({ canSelectFolders: true, canSelectFiles: false,
      canSelectMany: false, title: t("Locate the Saropa Translate tool (the saropa_translate download), not your project. Python code from it will run on this PC."),
      openLabel: t("Use as Tool Folder"), defaultUri: start ? vscode.Uri.file(start) : undefined });
    if (!picked || !picked.length) {
      void safe("extension chooseRepoFolder", () => vscode.window.showInformationMessage(t("Cancelled; nothing changed.")));
      return;
    }
    await this.useRepoFolder(picked[0].fsPath);
  }

  /** Save a picked or detected tool folder after checking it and getting consent to run its code. */
  private async useRepoFolder(folder: string): Promise<void> {
    // Checked before saving, so a wrong pick never becomes the setting.
    if (!isRepo(folder, fs.existsSync)) {
      const again = t("Locate Tool");
      const choice = await vscode.window.showErrorMessage(
        linkNotification(`${t("That folder does not hold the Saropa Translate tool: {folder}", { folder })} ${t("Choose the saropa_translate folder.")}`), again);
      if (choice === again) {
        await this.chooseRepoFolder();
      }
      return;
    }
    // The marker files only show the folder looks like the tool, not that it is trusted: ask, naming the
    // folder whose Python code will run. A notification, not a screen: the screens load their pages
    // from the tool folder, so none can be drawn before it is set.
    const use = t("Use as Tool Folder");
    const choice = await vscode.window.showWarningMessage(
      linkNotification(t("Python code from {folder} will run on this PC each time a screen runs a command. Use it as the tool folder (not your project)?", { folder })),
      use, t("Cancel"));
    // Dismissed, cancelled or gone meanwhile: nothing is saved.
    if (choice !== use || !isRepo(folder, fs.existsSync)) {
      void safe("extension useRepoFolder", () => vscode.window.showInformationMessage(t("Cancelled; nothing changed.")));
      return;
    }
    // The setting is machine scoped, so it is written to the user (global) settings.
    await this.config().update("repoPath", folder, vscode.ConfigurationTarget.Global);
    void safe("extension useRepoFolder", () => vscode.window.showInformationMessage(linkNotification(t("Saropa Translate tool folder set to {folder}.", { folder }))));
    // A later problem with the new folder deserves its own single notice.
    this.repoNotice.reset();
    this.projectChanged();
  }

  /** True when the tool's files come inside the extension (<extension>/tool, package W2-18). */
  private toolBundled(): boolean {
    return isRepo(path.join(this.context.extensionPath, "tool"), fs.existsSync);
  }

  /**
   * The environment every child starts from: the extension host's own, with VS Code's display language
   * as the language of the tool's messages unless the PC already names one (settings UI plan 4.6 item 2,
   * gap G8). Each call site still removes what it must (childEnvFor, childEnv).
   */
  private childBase(): Record<string, string | undefined> {
    return withDisplayLanguage(process.env, vscode.env.language);
  }

  private python(): string[] {
    return pythonCommand(this.config().get<string>("pythonPath", ""), process.platform);
  }

  /** Whether the setup check also looks for newer Ollama and Python versions (WS22 --updates). */
  private updates(): boolean {
    return this.config().get<boolean>("setup.checkUpdates", true);
  }

  /**
   * The notification limits: VS Code's own options (A5-A8; A7 and B34 are written together by one list)
   * and the tool's job notification switches B30-B32 under the master switch A8 (settings UI plan 4.6
   * item 1, gap G3), read from the latest settings check.
   */
  private limits(): LimitOptions {
    const c = this.config();
    const jobs = this.jobAlerts();
    return { batchMinutes: c.get<number>("toast.batchMinutes", 10), maxPerHour: c.get<number>("toast.maxPerHour", 3),
      minSeverity: c.get<Severity>("toast.minSeverity", "hard"), jobs: c.get<boolean>("toast.jobs", true),
      start: jobs.start, finish: jobs.finish, failure: jobs.failure };
  }

  /**
   * B30-B33 as the tool reported them in use (settings check `effective`), or the tool's defaults
   * before the first settings check (jobAlertChoices). The last good check counts while a recheck fails.
   */
  private jobAlerts(): JobAlertChoices {
    // The limiter is made in the constructor before the scheduler exists; the defaults apply until then.
    const scheduler = this.scheduler as Scheduler | undefined;
    return jobAlertChoices(goodData<SettingsData>(scheduler ? scheduler.get("settings") : null)?.data.view.effective);
  }

  // ---- start ---------------------------------------------------------------

  start(): void {
    // What nothing wrapped: a rejected promise or a throw in a timer. The extension host is shared, so only failures
    // whose stack names this extension's own folder are ours to report.
    const own = this.context.extensionPath.replace(/\\/g, "/").toLowerCase();
    this.context.subscriptions.push({ dispose: installGlobalSafetyNet(process, (err) =>
      String((err as { stack?: unknown } | null | undefined)?.stack ?? "").replace(/\\/g, "/").toLowerCase().includes(own)) });
    // Every command is trapped: a failing one reports itself in plain words instead of VS Code's generic "command failed".
    const register = (id: string, fn: (...args: never[]) => unknown) =>
      this.context.subscriptions.push(vscode.commands.registerCommand(id, safeCommand(id, fn as (...args: unknown[]) => unknown)));
    // Public ids from before the screens (other Saropa extensions call openDashboard): each now opens
    // the screen tab that holds what the old dashboard page showed.
    // W9: the dashboard's place is the Translate home, which holds Overview's language table now.
    register("saropaTranslate.openDashboard", () => this.openScreen("translate"));
    register("saropaTranslate.openFindings", () => this.openScreen("problems"));
    // The lightbulb's fix on a flagged text's line (problemsPanel.ts): its click is the go-ahead for the rule repair or
    // the marking; the outcome is always a notice. A malformed argument (a stale or foreign call) is ignored, never run.
    register(FIX_COMMAND, (target?: unknown) => {
      const x = target as Partial<FindingFixTarget> | null | undefined;
      if (x && [x.project, x.problemId, x.resource, x.key, x.locale, x.language, x.rule].every((v) => typeof v === "string" && v)) {
        return this.findingFix.fix(x as FindingFixTarget);
      }
      return undefined;
    });
    register("saropaTranslate.refresh", () => this.refresh(true));
    register("saropaTranslate.statusMenu", () => this.statusMenu());
    // One place for everything under way (owner report 2026-12-04): status menu and the Command Palette. W4: the
    // sidebar's title-bar icon is gone (VS Code showed it only under the pointer); run rows answer that question there.
    register("saropaTranslate.showRunning", () => this.showRunning());
    // Select a run's row in the sidebar (Show It, Resume, the status bar, What Is Running). Not in the Command Palette:
    // it is a target of those clicks, not an action of its own.
    register(SHOW_RUN_COMMAND, (runId?: unknown) => this.showRun(runId));
    register("saropaTranslate.turnAlertsOn", () => this.turnAlertsOn());
    register("saropaTranslate.chooseRepoFolder", () => this.chooseRepoFolder());
    // The link inside a notification that names a file or folder (pathLinks.linkNotification).
    this.context.subscriptions.push(vscode.commands.registerCommand(OPEN_PATH_COMMAND,
      safeCommand(OPEN_PATH_COMMAND, (file: unknown) => (typeof file === "string" ? this.openFile(file) : undefined))));
    // Each section's gear and its overflow actions.
    // openPage is a public deep link (WS26): {page, project?, locale?} from a sibling, or a plain page id.
    register("saropaTranslate.openPage", (id?: unknown) => this.suite.openPage(id));
    this.suite.registerCommands((id, fn) => this.context.subscriptions.push(vscode.commands.registerCommand(id, safeCommand(id, fn))));
    register("saropaTranslate.setupOptions", () => this.sectionOptions("setup"));
    register("saropaTranslate.auditOptions", () => this.sectionOptions("audit"));
    register("saropaTranslate.pcOptions", () => this.sectionOptions("pc"));
    register("saropaTranslate.runOptions", () => this.sectionOptions("run"));
    // The overflow menus (plan 6 table).
    register("saropaTranslate.refreshSetup", () => this.refreshSection("setup"));
    register("saropaTranslate.refreshAudit", () => this.refreshSection("audit"));
    register("saropaTranslate.refreshPc", () => this.refreshSection("pc"));
    register("saropaTranslate.refreshRun", () => this.refreshSection("run"));
    register("saropaTranslate.openToolLogs", () => this.openLogFolder("engines"));
    register("saropaTranslate.openLogs", () => this.openLogFolder("translate"));
    // Copy Path twins of the two Open Log Folder menu items: the same folder, its path on the clipboard.
    register("saropaTranslate.copyToolLogsPath", () => this.openLogFolder("engines", true));
    register("saropaTranslate.copyLogsPath", () => this.openLogFolder("translate", true));
    register("saropaTranslate.openDataFolder", () => this.openDataFolder());
    // Every screen's menu and the command palette: a screen passes its tab, so the result is said there too.
    register(SAVE_DIAGNOSTICS_COMMAND, (tab?: unknown) => this.saveDiagnostics(tab));
    register("saropaTranslate.openReport", () => this.openReport());
    register("saropaTranslate.openLastLog", () => this.openLastLog());
    // Copy Path twins of the two "open the newest log" buttons (screenPanel COPY_TWIN_COMMANDS): run by the host, never named by a screen.
    register(COPY_LAST_LOG_COMMAND, () => this.openLastLog(true));
    register(COPY_LAST_REPAIR_LOG_COMMAND, () => this.openLastRepairLog(true));
    register("saropaTranslate.openCaptureLog", () => this.openCaptureLog());
    register("saropaTranslate.openLastRepairLog", () => this.openLastRepairLog());
    register("saropaTranslate.getStarted", () => this.getStarted());
    // The three screens (W1-A): open at a tab or screen, stop a screen's run, recheck what it shows.
    // Style guide 7.16: the public command is a person's click only from the palette (no target), a sidebar row or the
    // status bar item (both pass their marker); called with a target and no marker (another extension, a deep link),
    // the screen shows without taking focus.
    // A link from a browser page (the dashboard's "Problems screen" links): vscode://saropa.saropa-translate/open?tab=ID
    // opens that screen. Only a known tab id is honored (deepLinks.parseUriTab), so a link can do nothing but show a screen.
    this.context.subscriptions.push(vscode.window.registerUriHandler({
      handleUri: (uri) => {
        // uriHandler.parseUriTarget serves /openScreen/<id>, /openLastLog (what linkmark.py writes) and the /open?tab= form.
        const target = parseUriTarget(uri.path, uri.query);
        if (target.kind === "screen") {
          this.openScreen(target.id, target.section ? { section: target.section } : undefined);
        } else if (target.kind === "log") {
          void safe("extension uri log", () => this.openLastLog());
        } else {
          void safe("extension uri link", () => vscode.window.showWarningMessage(t("This link does not name a screen. Open Saropa Translate from the activity bar.")));
        }
      },
    }));
    register("saropaTranslate.openScreen", (target?: unknown, focus?: unknown, from?: unknown) =>
      this.openScreen(target, focus, from, target === undefined || from === SIDEBAR_CLICK || from === STATUS_CLICK));
    register("saropaTranslate.stopRun", (section?: unknown) => this.stopRuns(section));
    // Pause and Resume reach the same run as Stop: the command palette and the Run menu, not only the run bar.
    register("saropaTranslate.pauseRun", (section?: unknown) => this.pauseRuns(section));
    // The same pause file, asking the run to finish the language under way first (runs over several languages).
    register("saropaTranslate.pauseRunAfterLanguage", (section?: unknown) => this.pauseRunsAfterLanguage(section));
    register("saropaTranslate.keepRunGoing", (section?: unknown) => this.keepRunsGoing(section));
    register("saropaTranslate.resumeRun", (section?: unknown) => this.resumeRuns(section));
    // W4 and W8 (owner decision D5): the play icon on the sidebar's Translate row starts the run as the home's button
    // does; the row element VS Code passes is what marks the call as that click (translateNow).
    register("saropaTranslate.translateNow", (row?: unknown) => this.translateNow(row));
    register("saropaTranslate.refreshScreen", (section?: unknown) => this.screens.refresh(isSectionId(section) ? section : undefined));
    // The button of a run card refused as an agent session: stop the helper and start a clean one (Restart Background Helper).
    register("saropaTranslate.restartHelper", () => this.restartHelperByClick());
    // A tool inside the extension is never "located" by hand, so its menu entries hide.
    void safe("extension start", () => vscode.commands.executeCommand("setContext", BUNDLED_CONTEXT, this.toolBundled()));
    this.startChecks();
    this.registerAgents();
    // The palette hides the translation commands until this key is true (package.json menus).
    void safe("extension start", () => vscode.commands.executeCommand("setContext", TRANSLATION_CONTEXT, TRANSLATION_FEATURES));
    if (TRANSLATION_FEATURES) {
      this.registerTranslation(register);
    }
    // The log channel goes with the window; the session log gets its footer so the Logs list reads it as ended well.
    this.context.subscriptions.push(this.channel, { dispose: () => this.sessionLog?.close({ reason: "exit", code: 0 }) });
    this.context.subscriptions.push(this.bar, { dispose: () => this.stop() }, ...this.sidebar.disposables,
      vscode.workspace.onDidChangeConfiguration(safeHandler("settings changed", (e: vscode.ConfigurationChangeEvent) => this.settingsChanged(e))),
      // A folder opened or closed can change which folder is the project.
      vscode.workspace.onDidChangeWorkspaceFolders(safeHandler("workspace folders changed", () => {
        this.translated.clear();
        this.projectChanged();
      })),
      vscode.window.onDidChangeActiveTextEditor(safeHandler("active editor changed", (editor: vscode.TextEditor | undefined) => this.editorChanged(editor))));
    // The editor already open at start decides the project, before the first drawing from the cache.
    this.editorChanged(vscode.window.activeTextEditor);
    this.queueView();
    // The daemon poll feeds job status and toasts; the report build never contacts the daemon.
    if (TRANSLATION_FEATURES) {
      this.schedule();
    }
    void safe("extension start", () => this.refresh(false));
    // First run of an installed copy: the folder is unset, so offer the picker.
    if (!this.repo()) {
      this.promptForRepo();
    }
  }

  /**
   * Wire the checks to VS Code: file changes (debounced in the scheduler's watch), window focus, the
   * hover stub, and the start-up checks once start-up settled. Nothing here writes into the project.
   */
  private startChecks(): void {
    this.screensFolder = this.projectFolder();
    // Every file event of the window goes to the watch, which keeps only the project's relevant ones.
    this.scheduler.watch.attach((onChange) => {
      const watcher = vscode.workspace.createFileSystemWatcher("**/*");
      // Wrapped: this runs for every file event in the window, so one bad event must not stop the watch.
      const changed = safeHandler("file watch event", (uri: vscode.Uri) => onChange(uri.fsPath), { severity: "warning" });
      return vscode.Disposable.from(watcher, watcher.onDidChange(changed), watcher.onDidCreate(changed), watcher.onDidDelete(changed));
    });
    this.seedBroken();
    this.markSettings();
    // The Problems panel: one collection fed from the results below, never a run of its own.
    const panel = registerProblemsPanel(() => readChoices((key, def) => this.config().get(key, def)), t);
    this.panel = panel.controller;
    // The newest stored result fills the panel at once, before the start-up check finishes.
    const stored = this.scheduler.get("project");
    if (stored) {
      this.panel.onResult(stored, this.projectFolder());
    }
    // Counts, icons, badge and status bar follow every check, whether or not a screen is open.
    const results = this.scheduler.onResult(safeHandler("check result", (result: CheckResult) => {
      this.startQueuedWork(result);
      this.panel?.onResult(result, this.projectFolder());
      // New tool settings may change the job notification switches (B30-B32), so the limits follow them.
      if (TRANSLATION_FEATURES && result.kind === "settings") {
        this.limiter.configure(this.limits());
      }
      this.recordTool(result);
      // Every result, not only the prerequisite one: the window's project can change after the start.
      this.refreshCommitCheck();
      // A damaged settings file gets its failing line marked, and loses the mark once it reads again.
      if (result.kind === "projconf") {
        this.settingsMarks?.checked(this.projectFolder(), result as CheckResult<ProjectConfig>);
      }
      this.suite.checkDone(result, this.projectFolder());
      this.noticeNewBroken(result);
      // With the setting on, broken text the check found is removed (its own run, with a backup).
      this.alwaysRemove.checkDone(result);
      // A commit put off (settings not read yet, a write under way) is tried again.
      this.autoCommit.checkDone(result);
      // A Git step settled by hand (Finish's Commit, or the automatic commit turned off) releases the waiting steps.
      this.afterRun.checkDone(result);
      // A check that shows changed English texts writes the rule-made regional versions.
      void safe("regional rules after check", () => this.rulesAuto.checkDone(result), { quiet: true, severity: "warning", what: t("The regional versions could not be written.") });
      this.queueView();
    }));
    // The git program VS Code's own Git uses, found once its extension is up; until then "git" on the PATH.
    void safe("extension startChecks", () => this.gitApi());
    const progress = this.scheduler.onProgress(safeHandler("check progress", () => this.queueView(), { severity: "warning" }));
    this.context.subscriptions.push(results, progress,
      { dispose: () => { if (this.viewQueued) { clearImmediate(this.viewQueued); } } },
      { dispose: () => this.stopActivityTick() },
      // A Python installed meanwhile is noticed when the window comes back (plan 4.2, no "check again" button).
      vscode.window.onDidChangeWindowState(safeHandler("window focus checks", (state: vscode.WindowState) => { if (state.focused) { this.scheduler.focus(); } })),
      // An update installed in this window, or in another one while this was in the background (R-P16).
      vscode.extensions.onDidChange(safeHandler("extensions changed outdated check", () => { this.checkOutdated(); })),
      vscode.window.onDidChangeWindowState(safeHandler("window focus outdated check", (state: vscode.WindowState) => { if (state.focused) { this.checkOutdated(); } })),
      ...hoverProviders(), ...panel.disposables,
      // A dispose that throws must not stop the others (VS Code disposes the subscriptions in turn).
      { dispose: () => { safe("dispose screens", () => this.screens.dispose()); safe("dispose runs", () => this.runs.dispose());
        safe("dispose scheduler", () => this.scheduler.dispose()); safe("dispose helper service", () => this.helperService.dispose()); } },
      { dispose: () => safe("dispose suite", () => this.suite.dispose()) });
    // Siblings are joined after start-up settles too: none of it is needed for the first drawing.
    // The delayed start-up body is wrapped: a throw in the first check start must report, not vanish inside a timer.
    const timer = setTimeout(safeHandler("start-up checks", () => {
      this.scheduler.start();
      this.recheckSettings();
      // An update installed between the window's start and this activation shows at once (R-P16).
      this.checkOutdated();
      this.suite.connectSiblings();
      // Found now so Open Captured Log shows before the first line; installs and removals are followed.
      void safe("extension startChecks", () => this.captureLog.connect());
      this.context.subscriptions.push(vscode.extensions.onDidChange(safeHandler("capture log extensions changed", () => this.captureLog.extensionsChanged())));
    }), STARTUP_DELAY_MS);
    this.context.subscriptions.push({ dispose: () => clearTimeout(timer) });
  }

  /**
   * The editor's mark on a damaged settings file (settingsMarks.ts), and the check a save asks for where the file
   * watch cannot see it. Wired before any check runs, so the first answer is marked too.
   */
  private markSettings(): void {
    // Its own owner name (source + ".settings"): two collections under one owner would clear each other's marks.
    const collection = vscode.languages.createDiagnosticCollection(`${DIAGNOSTIC_SOURCE}.settings`);
    this.settingsMarks = new SettingsMarks({
      set: (file, line, message) => {
        // The whole line: the reader's column can be past the end of the line it names.
        const range = new vscode.Range(line - 1, 0, line - 1, Number.MAX_SAFE_INTEGER);
        const mark = new vscode.Diagnostic(range, message, vscode.DiagnosticSeverity.Error);
        // One source name and the readable rule as the code, same as the Problems panel entries.
        mark.source = DIAGNOSTIC_SOURCE;
        mark.code = RULE_SETTINGS_UNREADABLE;
        collection.clear();
        collection.set(vscode.Uri.file(file), [mark]);
      },
      clear: () => collection.clear(),
    }, t, () => readChoices((key, def) => this.config().get(key, def)).level !== "off");
    this.context.subscriptions.push(collection, vscode.workspace.onDidSaveTextDocument(safeHandler("settings file saved", (doc: vscode.TextDocument) => {
      if (this.settingsMarks?.needsCheck(this.projectFolder(), doc.uri.fsPath, !this.scheduler.watch.isSuspended)) {
        this.scheduler.request("projconf", "settings file saved");
      }
    })));
  }

  /** Check the settings again when the kept answer says they are damaged, so the line is marked again. */
  private recheckSettings(): void {
    if (this.settingsMarks?.needsRecheck(this.scheduler.get<ProjectConfig>("projconf"))) {
      this.scheduler.request("projconf", "damaged settings kept from before");
    }
  }

  /** Commands that start, steer or prepare a translation (features.ts TRANSLATION_COMMANDS). */
  private registerTranslation(register: (id: string, fn: () => unknown) => void): void {
    register("saropaTranslate.openInBrowser", () => this.openInBrowser());
    // W4: from a sidebar run row's icon the row's own job is acted on; from the palette a list asks which.
    register("saropaTranslate.snoozeToasts", () => this.snooze());
    register("saropaTranslate.checkSetup", () => this.checkSetup(true));
    register("saropaTranslate.fixSetupItem", () => this.fixSetupItem());
    // WS25: agent proposals (access level "ask") wait for this Approve or Reject.
    register("saropaTranslate.reviewProposals", () => this.reviewProposals());
  }

  // ---- agents (WS25, ruling D36) ---------------------------------------------

  /** Fired when the hub folder, data folder or Python changes, so VS Code restarts the MCP server. */
  private readonly mcpChanged = new vscode.EventEmitter<void>();

  /**
   * Hand the hub's MCP server to VS Code and register the two editor tools. VS Code hosts older than
   * the MCP API (1.101) lack vscode.lm.registerMcpServerDefinitionProvider: then nothing is added.
   */
  private registerAgents(): void {
    const lm = vscode.lm as Partial<typeof vscode.lm> | undefined;
    if (typeof lm?.registerMcpServerDefinitionProvider === "function") {
      this.context.subscriptions.push(this.mcpChanged, lm.registerMcpServerDefinitionProvider(MCP_PROVIDER_ID, {
        onDidChangeMcpServerDefinitions: this.mcpChanged.event,
        provideMcpServerDefinitions: () => {
          const spec = serverSpec({ repo: this.repo(), python: this.python(),
            dataOverride: this.config().get<string>("dataPath", "") });
          return spec ? [new vscode.McpStdioServerDefinition(spec.label, spec.command, spec.args, spec.env, spec.version)] : [];
        },
      }));
    }
    if (typeof lm?.registerTool === "function") {
      this.context.subscriptions.push(
        lm.registerTool<{ file?: unknown; key?: unknown; line?: unknown }>(OPEN_FINDING_TOOL, {
          invoke: async (options) => this.toolResult(await this.openFinding(options.input)),
          prepareInvocation: () => ({ invocationMessage: t("Opening the translation file") }),
        }),
        lm.registerTool<{ page?: unknown }>(SHOW_PAGE_TOOL, {
          invoke: async (options) => this.toolResult(await this.showPage(options.input)),
          prepareInvocation: () => ({ invocationMessage: t("Opening the Saropa Translate page") }),
        }));
    }
  }

  /** A language model tool answer with one text part. */
  private toolResult(text: string): vscode.LanguageModelToolResult {
    return new vscode.LanguageModelToolResult([new vscode.LanguageModelTextPart(text)]);
  }

  /**
   * saropa_openFinding: open a catalog file and put the cursor on the key's line.
   *
   * The line is the hub's (the agent's `line`, else the last project check's row for this file and key);
   * the extension no longer searches the text for the key, which found the wrong mention. No known line
   * (an older tool's check, a missing text) opens the file at the top and says so.
   */
  private async openFinding(input: { file?: unknown; key?: unknown; line?: unknown }): Promise<string> {
    const target = openFindingTarget(input, vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? null, t);
    if ("error" in target) {
      return target.error;
    }
    // A configured language file that does not exist yet: say so instead of an editor error.
    if (!fs.existsSync(target.file)) {
      return t("{file} does not exist yet; a translation run creates it.", { file: target.file });
    }
    try {
      const check = goodData<ProjectCheck>(this.scheduler.get("project"))?.data;
      const line = target.line ?? findingLine(check, target.file, target.key, process.platform === "win32");
      const doc = await vscode.workspace.openTextDocument(vscode.Uri.file(target.file));
      const editor = await vscode.window.showTextDocument(doc, { preview: true });
      // A line past the end (the file changed since the check) is not trusted: the file opens at the top.
      if (line !== undefined && line <= doc.lineCount) {
        const at = new vscode.Position(line - 1, 0);
        editor.selection = new vscode.Selection(at, at);
        editor.revealRange(new vscode.Range(at, at), vscode.TextEditorRevealType.InCenter);
        return t("Opened {file} at {key} (line {line}).", { file: target.file, key: target.key, line: String(line) });
      }
      return t("Opened {file}; the line of {key} is not known. Check the project again to find it.",
        { file: target.file, key: target.key });
    } catch (err) {
      return t("Could not open {file}: {error}. Check that the file still exists, then try again.",
        { file: target.file, error: String((err as Error)?.message || err).replace(/\.$/, "") });
    }
  }

  /** saropa_showPage: open one of the screen tabs. */
  private async showPage(input: { page?: unknown }): Promise<string> {
    // W9: a model that still names the retired Overview page gets the Translate home, which took it over.
    const page = showPageTarget({ page: tabOfLink(input.page) ?? input.page }, TAB_IDS, t);
    if (typeof page !== "string") {
      return page.error;
    }
    await vscode.commands.executeCommand("saropaTranslate.openPage", page);
    return t("Opened the {page} page.", { page });
  }

  /** Approve or reject the agent proposals the daemon holds, one pick at a time. */
  private async reviewProposals(): Promise<void> {
    // The requests are held by the helper, so the command starts it itself.
    if (!this.lastStatus && !(await this.helperUp())) {
      return;
    }
    let proposals: Proposal[];
    try {
      const answer = await this.client.act({ kind: "proposals.list" }) as { proposals?: Proposal[] };
      proposals = answer?.proposals || [];
    } catch (err) {
      // A palette command has no screen card, so the notification carries the button for the step it names.
      this.showFailure(this.failOutcome(err));
      return;
    }
    if (!proposals.length) {
      void safe("extension reviewProposals", () => vscode.window.showInformationMessage(t("No agent proposal is waiting.")));
      return;
    }
    const pick = await vscode.window.showQuickPick(proposals.map((p) => proposalItem(p, t)),
      { placeHolder: t("Choose a proposal to approve or reject"), matchOnDetail: true });
    if (!pick) {
      void safe("extension reviewProposals", () => vscode.window.showInformationMessage(t("Cancelled; nothing changed.")));
      return;
    }
    const approve = t("Approve");
    const reject = t("Reject");
    // A second pick, not a modal (UI rule): the proposal's text stays on screen as the title.
    const choice = (await vscode.window.showQuickPick([approve, reject], { title: pick.label, placeHolder: pick.detail }));
    if (choice !== approve && choice !== reject) {
      void safe("extension reviewProposals", () => vscode.window.showInformationMessage(t("Cancelled; nothing changed.")));
      return;
    }
    try {
      const result = await this.client.act({ kind: choice === approve ? "proposals.approve" : "proposals.reject",
        request_id: pick.id }) as { state?: string; job_id?: string; problems?: string[] };
      const text = decisionText(result || {}, t);
      if (result?.state === "refused") {
        void safe("extension reviewProposals", () => vscode.window.showErrorMessage(text));
      } else if (result?.state === "queued") {
        // The change has not happened yet: the message links to Activity, where its job is.
        const show = t("Show Activity");
        void safe("extension reviewProposals", async () => {
          if (await vscode.window.showInformationMessage(text, show) === show) {
            await vscode.commands.executeCommand("saropaTranslate.openScreen", "activity");
          }
        });
      } else {
        void safe("extension reviewProposals", () => vscode.window.showInformationMessage(text));
      }
      void safe("extension reviewProposals", () => this.refresh(false));
    } catch (err) {
      this.showFailure(this.failOutcome(err));
    }
  }

  /** React to a settings edit: new folders drop the cached report; limits and poll apply at once. */
  private settingsChanged(e: vscode.ConfigurationChangeEvent): void {
    if (!e.affectsConfiguration(SECTION)) {
      return;
    }
    // Before anything below starts a child, so it sees the new data folder.
    this.exportDataFolder();
    if (["repoPath", "dataPath", "pythonPath"].some((key) => e.affectsConfiguration(`${SECTION}.${key}`))) {
      // The MCP server definition names the same folders and Python (WS25).
      this.mcpChanged.fire();
    }
    if (TRANSLATION_FEATURES) {
      this.limiter.configure(this.limits());
      this.schedule();
    }
    // Section options change the badge and the counts; a new folder changes everything.
    this.translated.clear();
    this.projectChanged();
    // Another tool, data folder or Python: check them again, which also rewrites tool.json.
    if (["repoPath", "dataPath", "pythonPath"].some((key) => e.affectsConfiguration(`${SECTION}.${key}`))) {
      this.scheduler.request("prereq", "settings changed");
    }
    // The panel choices (and the settings-check gear option they follow) redraw the panel from the newest result.
    if (["problemsPanel", "audit.includeSettingsCheck"].some((key) => e.affectsConfiguration(`${SECTION}.${key}`))) {
      this.panel?.choicesChanged(this.scheduler.get("project"));
      // The damaged-settings mark follows the same switch, from the newest kept check (none kept: nothing to mark).
      const kept = this.scheduler.get<ProjectConfig>("projconf");
      if (kept) {
        this.settingsMarks?.checked(this.projectFolder(), kept);
      }
    }
    // The screens read the gear options and the developer flag at init, so they start again.
    this.screens.optionsChanged();
    void safe("extension settingsChanged", () => this.refresh(false));
  }

  /** (Re)start the status poll and the toast flush timers. */
  private schedule(): void {
    this.stop();
    const seconds = Math.max(2, this.config().get<number>("statusPollSeconds", 5));
    // Both polls are trapped: an uncaught throw would end the poll's work every turn with nothing said (identical repeats
    // are counted by the error facility, not shown again).
    this.timers.push(setInterval(safeHandler("status poll", () => this.refresh(false)), seconds * 1000));
    // A translation this window's last session was running without the helper: told once, with the way to go on.
    for (const run of this.runs.takeCutOff()) {
      this.showToast(this.limiter.offer(cutOffEvent(run, t, (n) => n.toLocaleString("en-US"))));
    }
    this.timers.push(setInterval(safeHandler("toast flush", () => this.showToast(this.limiter.flush())), FLUSH_MS));
  }

  private stop(): void {
    this.timers.forEach(clearInterval);
    this.timers = [];
    // The sidebar's run tick must not fire into a disposed extension.
    this.tickSidebar(false);
  }

  // ---- status bar and toasts ------------------------------------------------

  /** One poll: status bar and toasts. From the command, also a visible answer. */
  private async refresh(fromCommand: boolean): Promise<void> {
    // The report build has no daemon to poll; lastStatus stays null.
    if (!TRANSLATION_FEATURES) {
      this.queueView();
      // Only an explicit Refresh checks again; a settings change already did.
      if (fromCommand) {
        this.refreshSection("audit");
      }
      return;
    }
    let doc: StatusDoc | null = null;
    let failure: HubError | null = null;
    try {
      doc = await this.client.status();
    } catch (err) {
      failure = err instanceof HubError ? err : new HubError(String(err), "offline");
    }
    // Only ends and failures are told (style guide 7.16); starts and progress are on screen, never in a notice.
    // With no earlier read in this window (or the helper was away), the jobs kept from before stand in, so a job that
    // ended or stopped while the window was closed is told once.
    const before = this.lastStatus ?? (doc ? keptBefore(this.keptOpenJobs(), doc) : null);
    for (const event of doc ? statusEvents(before, doc, t, new Set(this.followers.keys())) : []) {
      this.showToast(this.limiter.offer(event));
    }
    // A helper job seen open before and over now is kept for the new-broken notice, with its project.
    for (const job of doc?.jobs || []) {
      const prev = this.lastStatus?.jobs?.find((j) => j.job_id === job.job_id);
      if (prev && !FINAL_JOB_STATES.has(prev.state) && FINAL_JOB_STATES.has(job.state)) {
        // Named by notifier.endedJobLabel: not every helper job is a translation or has a project.
        this.recordEnded(`job:${job.job_id}`, { label: endedJobLabel(job, t),
          endedAt: job.updated_at || doc!.generated_at });
      }
    }
    this.lastStatus = doc;
    // A helper that refuses jobs as an agent session is replaced by itself, once per window, when no job runs.
    this.helperService.statusSeen(doc);
    void safe("extension refresh", () => this.autoRestartRefusedHelper());
    this.tellFollowers(doc);
    this.suite.statusChanged(doc);
    // W7: the home's "Also running" follows the helper's jobs (an unchanged list posts nothing).
    this.screens.helperChanged();
    // The screens' helper state follows every poll, so a helper that was killed shows as stopped by itself.
    this.helperMonitor.heard(doc, failure);
    // Keep the open jobs for the next session; with no helper, say that a running one was cut off.
    const gone = this.gone.heard(!doc && this.helperMonitor.state() === "stopped", this.keptOpenJobs(), this.followers.size, t);
    gone.events.forEach((event) => this.showToast(this.limiter.offer(event)));
    this.keepOpenJobs(doc ? keptJobs(doc) : gone.kept);
    // A job this window waits for whose helper is gone must end in words, never sit "running" for good.
    // Trapped: this is a floating promise on every poll; a throw while recovering must be reported, not left unhandled.
    void safe("extension recover followers", () => this.recoverFollowers(), { quiet: true, severity: "warning",
      what: t("A translation that was waiting on the background helper could not be followed up.") });
    // Idle runs follow every poll: a helper that went away, a switch just turned on, a due ask for jobs.
    void safe("extension refresh", () => this.idleRuns.tick(doc));
    const model = statusModel(doc, failure, t, this.reasons());
    this.queueView();
    if (fromCommand) {
      if (doc) {
        void safe("extension refresh", () => vscode.window.showInformationMessage(t("Status refreshed: {state}.", { state: model.state })));
      } else {
        // The words name the switch on This PC > Background Helper, so the notice carries the button that opens that page
        // (it opened PC Settings, which no longer holds the switch).
        this.showFailure({ severity: "info", fix: { label: t("Open Background Helper"), tab: "helper" },
          text: t("The background helper is not running, so reports are read only. To start it, turn on Translate when the PC is idle in [This PC > Background Helper](tab:helper).") });
      }
    }
  }

  /**
   * The helper's line as the run service uses it (Activity plan Step 5): a translation or redo a screen starts is put
   * in the line by `jobs.queue_job` (the click is its go-ahead, recorded on the job), followed through the status
   * polls, and stopped through `jobs.cancel`. The click starts the helper first when it is not running.
   */
  private runQueue(): RunQueue {
    return {
      submit: async (job) => {
        // helperDown: the run service runs the click in this window instead (usability fix 2026-12-13).
        if (!this.lastStatus && !(await this.helperUp())) {
          return { helperDown: true, problem: t("The background helper did not start, so nothing was added to the line. It needs Python to start.") };
        }
        // A helper that still refuses as an agent session is replaced before the job is sent (once per window), so this
        // click is not refused for a fault the extension can clear itself.
        await this.autoRestartRefusedHelper();
        const bridge = this.bridge();
        // The helper stopped between the poll and the click: said in words, and the next click starts it again.
        if (!bridge) {
          return { helperDown: true, problem: t("Nothing changed: the background helper stopped. It starts by itself with the next action.") };
        }
        const answer = await bridge.handle({ type: "act", id: 0, request: { kind: "jobs.queue_job", job_kind: job.kind,
          command: { script: job.script, args: job.args }, label: job.label, locales: job.locales,
          // A step set to run by itself carries the owner's switch, not a click: its child gets no go-ahead (Step 8).
          ...(job.byItself ? { consent: "schedule" } : {}),
          ...(job.project ? { project: job.project } : {}) } });
        const id = answer?.ok ? (answer.result as { job_id?: unknown } | undefined)?.job_id : undefined;
        if (typeof id === "string" && id) {
          // Step 7: the download a waiting translation needs goes first (Run Next; the running job is not stopped). A
          // refusal leaves it in its place in the line, which still runs it; the log of the bridge records it.
          if (job.first) {
            await bridge.handle({ type: "act", id: 0, request: { kind: "jobs.run_now", job_id: id } });
          }
          // Read at once, so Activity lists the job without waiting for the next poll.
          void safe("extension runQueue", () => this.refresh(false));
          return { jobId: id };
        }
        // Fix: the helper's validator strings ("scope.project: must be ...") were shown to the person as they came;
        // they are turned into plain sentences before the refusal is worded.
        const plain = answer?.error ? { ...answer, error: { ...answer.error, problems: plainProblems(answer.error.problems, t) } } : answer;
        // Owner bug (a model download refused as an agent session): the refusal carries its button (Open Settings, or
        // Check Again) and the run service shows both in the clicked card, never at the top of the screen.
        const refused = failureOutcome(plain, t, this.helperLogPlace());
        return { problem: refused.text, ...(refused.fix ? { fix: refused.fix } : {}) };
      },
      follow: (jobId, each) => new Promise<QueuedJob>((done) => {
        this.followers.set(jobId, { each, done });
        // A job read already (the poll that answered the submit) is told at once.
        this.tellFollowers(this.lastStatus);
      }),
      stop: (jobId) => void safe("extension stop job", () => this.sendJobAction({ kind: "jobs.cancel", job_id: jobId }, t("Stop"), true)),
    };
  }

  /** Counts polls with no helper, for the notice of a job cut off by a restart (notifier.GoneWatch). */
  private readonly gone = new GoneWatch();

  /** The translation jobs last seen, kept for the whole installation. */
  private keptOpenJobs(): KeptJobs | undefined {
    return this.context.globalState.get<KeptJobs>(OPEN_JOBS_KEY);
  }

  /** Save them when they changed; every poll would otherwise write. */
  private keepOpenJobs(kept: KeptJobs | undefined): void {
    if (kept && JSON.stringify(kept) !== JSON.stringify(this.keptOpenJobs())) {
      void safe("extension keep open jobs", () => this.context.globalState.update(OPEN_JOBS_KEY, kept));
    }
  }

  /** Counts polls that found no helper while jobs are followed (services/orphanedJobs.ts). */
  private readonly orphans = new OrphanWatch();

  /**
   * Fix (a helper that crashed mid-run left the run bar "running" with no outcome): after two polls with no helper the
   * helper is started again (its journal puts the job back in the line); if it still is not there after four, every
   * followed job ends as failed with a sentence that says what happened and what to do.
   */
  private async recoverFollowers(): Promise<void> {
    const action = this.orphans.heard(this.helperMonitor.state(), this.followers.size);
    if (action === "restart") {
      this.log.appendLine(`helper gone while ${this.followers.size} job(s) are followed: starting it again`);
      // The one error facility records a start that throws; the card of the followed job says the outcome (below).
      await this.helperUp().catch((err) => reportError("helper restart for followed jobs", err, { quiet: true, severity: "warning" }));
    } else if (action === "give_up") {
      // Logged with the one error facility; the followed jobs below end in their own cards (quiet: no second notice).
      reportError("followed job", new Error(`the background helper is gone and did not return; ending ${this.followers.size} followed job(s)`),
        { quiet: true, severity: "warning", what: t("The background helper stopped while a translation was running."),
          why: t("It did not come back when it was started again."), todo: t("Press Translate again to continue; everything already written is kept.") });
      // These runs say their own end now, so a helper that comes back does not tell the same stop again.
      const kept = this.keptOpenJobs();
      if (kept) {
        this.keepOpenJobs(holdJobs(kept, [...this.followers.keys()]));
      }
      for (const [id, follower] of [...this.followers]) {
        this.followers.delete(id);
        follower.done({ state: "failed", updated_at: new Date().toISOString(), result: { code: null },
          cause: t("The background helper stopped while this translation was running, and it could not be started again. Everything already written is kept. Press Translate again to continue.") });
      }
    }
  }

  /** Tell every followed job its row from *doc*; a job that ended is told once more and no longer followed. */
  private tellFollowers(doc: StatusDoc | null): void {
    for (const [id, follower] of [...this.followers]) {
      const job = doc?.jobs?.find((j) => j.job_id === id);
      // Not listed (an older status, or a poll that failed): the next poll tells it.
      if (!job) {
        continue;
      }
      follower.each(this.withBehind(job, doc));
      if (FINAL_JOB_STATES.has(job.state)) {
        this.followers.delete(id);
        follower.done(job);
      }
    }
  }

  /**
   * A waiting job's row with who is ahead of it: the job that runs now (else the head of the line) names the project
   * the card says it is queued behind, and the count is every running job plus each queued job with a lower position.
   * Why here: the helper runs one job at a time, so a Translate start for a second project waits, and its card must
   * say so in plain words instead of looking dead. Rows of a job that runs or ended are returned as they are.
   */
  private withBehind<T extends { job_id: string; state: string; project: string; position?: number }>(
    job: T, doc: StatusDoc | null): T & { behind?: { project: string | null; ahead: number } } {
    if (job.state === "running" || FINAL_JOB_STATES.has(job.state)) {
      return job;
    }
    // The count lives in jobBehind.ts so the Activity rows word it the same way.
    const behind = behindOf(job, doc?.jobs ?? []);
    return behind ? { ...job, behind } : job;
  }

  /** Reason words from the hub catalog in the display language, English last. */
  private reasons() {
    const repo = this.repo();
    const read = (tag: string): Record<string, string> => {
      try {
        return repo ? JSON.parse(fs.readFileSync(hubCatalog(repo, tag), "utf8")) : {};
      } catch {
        return {};
      }
    };
    return catalogReasons([read(vscode.env.language), read("en")]);
  }

  /** Show one toast with the plan 8.2 buttons. */
  private showToast(toast: ReturnType<ToastLimiter["flush"]>): void {
    if (!toast) {
      return;
    }
    // The same one-at-a-time gate as the extension's own notifications.
    // A failed helper job's toast leads with its own log (owner: "no toasts even pointing to logs").
    const log = toast.log;
    const fix = toast.fix;
    this.notices.offer({ text: toast.text, severity: toast.severity, log: log, actions: [
      // The next step first: it is what the sentence asks for.
      ...(fix ? [{ label: fix.label, run: () => this.openScreen(fix.tab) }] : []),
      ...(log ? [{ label: t("Open Log"), run: () => this.openFile(log) }, { label: t("Copy Path"), run: () => this.copyPath(log) }] : []),
      { label: t("Show findings"), run: () => this.openScreen("problems") },
      { label: t("Snooze 24 h"), run: () => this.snooze() },
      // Wrapped: a settings write that fails (read-only settings file) reports instead of leaving the click silent.
      { label: t("Pause automatic actions"), run: () => safe("extension pauseAutomaticActions", () => this.config()
        .update("corruption.pauseAutomaticActions", true, vscode.ConfigurationTarget.Global)
        .then(() => vscode.window.showInformationMessage(t("Automatic actions are paused.")))) },
    ] });
  }

  private snooze(): Thenable<unknown> {
    this.limiter.snooze(SNOOZE_MS);
    return vscode.window.showInformationMessage(t("Translation notifications are snoozed for 24 hours."));
  }

  /** True while any alert is off: new wrong-translation alerts saved off, or notifications snoozed. */
  private alertsMuted(): boolean {
    return this.config().get<boolean>("notifyNewProblems", true) === false || (TRANSLATION_FEATURES && this.limiter.snoozedTill !== null);
  }

  /**
   * Turn Alerts Back On (owner report 2026-12-04): clears a saved "off" for new wrong-translation alerts in
   * every scope it was saved in, and ends a snooze, then says what it did.
   */
  private async turnAlertsOn(): Promise<void> {
    const inspected = this.config().inspect<boolean>("notifyNewProblems");
    // Each scope holding a value is cleared, so the default (on) applies again wherever it was set.
    const scopes: [unknown, vscode.ConfigurationTarget][] = [[inspected?.globalValue, vscode.ConfigurationTarget.Global],
      [inspected?.workspaceValue, vscode.ConfigurationTarget.Workspace], [inspected?.workspaceFolderValue, vscode.ConfigurationTarget.WorkspaceFolder]];
    for (const [value, target] of scopes) {
      if (value !== undefined) {
        await this.config().update("notifyNewProblems", undefined, target);
      }
    }
    if (TRANSLATION_FEATURES) {
      this.limiter.unsnooze();
    }
    void safe("extension turnAlertsOn", () => vscode.window.showInformationMessage(t("Alerts are back on: new wrong translations and helper notifications will be shown.")));
  }

  /**
   * Show Details of the finish notification: each language's written, held-back and failed counts in a native Quick
   * Pick (non-modal: it closes on Escape or a click elsewhere, and no page is opened unless a row is chosen). A row with
   * texts held back or failed carries its fix in its detail line; choosing any row opens the Review page, where the
   * run's texts wait, so a click always shows something.
   */
  private async showRunDetails(run: RunState): Promise<void> {
    const number = (value: number) => value.toLocaleString(vscode.env.language);
    const rows = tallyRows(run, t, number, plainLanguageName);
    // The notice offers Show Details only for a run that wrote texts, so its counts exist; this guards a run whose
    // record changed meanwhile, and still says something rather than opening an empty list.
    if (!rows.length) {
      void safe("extension showRunDetails", () => vscode.window.showInformationMessage(t("No per-language counts were reported for this run.")));
      return;
    }
    // A Quick Pick built by hand (not showQuickPick): only a created one supports a button on each row, and the button
    // is the clickable link to the place the row's detail names (owner rule: a pointer carries a real link).
    const link = new vscode.ThemeIcon("link-external");
    const items = rows.map((row) => ({ ...row, buttons: [{ iconPath: link, tooltip: tallyButtonTooltip(row.action, t) }] }));
    const pick = vscode.window.createQuickPick<typeof items[number]>();
    pick.title = t("Translation results by language");
    pick.placeholder = t("Select a language to go to its texts.");
    pick.matchOnDescription = true;
    pick.items = items;
    // Choosing the row and pressing its link button do the same thing: go to the row's own fix, then close the list.
    const go = (row: TallyRow): void => {
      pick.hide();
      this.openTallyAction(run, row.action);
    };
    pick.onDidAccept(() => {
      const row = pick.selectedItems[0];
      // Accepted with nothing selected (an empty filter): nothing was asked for.
      if (row) {
        go(row);
      }
    });
    pick.onDidTriggerItemButton((event) => go(event.item));
    // Closing the list (Escape, a click elsewhere) frees it; no page opens.
    pick.onDidHide(() => pick.dispose());
    pick.show();
  }

  /**
   * Each Show Details row's own fix (notifier.tallyRows): Review for written texts, Problems narrowed to the language
   * for held ones, the run's log for failed ones (their reason is written only there), Translate when no log exists.
   */
  private openTallyAction(run: RunState, action: TallyAction): void {
    if (action.kind === "problems") {
      this.openScreen("problems", { locale: action.locale });
    } else if (action.kind === "log" && run.log) {
      // Not awaited: nothing follows the open, and openFile catches and logs its own errors.
      // Captured first: the narrowing of run.log does not reach into the closure.
      const log = run.log;
      void safe("extension showRunDetails", () => this.openFile(log));
    } else if (action.kind === "translate" || action.kind === "log") {
      this.openScreen("translate");
    } else {
      this.openScreen("review");
    }
  }

  /**
   * The finish notification of a translation run or redo. Shown outside the NoticeGate, as the rate prompt is (review
   * fix): the gate keeps one notification at a time and only the newest waiting one, so an open finish notice made a
   * later failure's notice wait, and a second waiting notice dropped it. Buttons: the run's own notice fix when it
   * ended with one, Show Details, and Do not show again (turns run.notifyOnEnd off, as the older notice
   * does; the sidebar gear turns it back on).
   */
  private showFinishedNotice(run: RunState, notice: FinishedNotice): void {
    const actions: { label: string; run(): unknown }[] = [];
    // The notice's own fix first: it is about something left to do.
    if (notice.fix) {
      const fix = notice.fix;
      actions.push({ label: fix.label, run: () => (fix.copy ? this.copyPath(fix.copy)
        : fix.command ? vscode.commands.executeCommand(fix.command) : this.openScreen(fix.tab)) });
    }
    // No Open Review here: review is optional, never a thing left to do (owner ruling).
    actions.push({ label: t("Show Details"), run: () => this.showRunDetails(run) },
      { label: t("Do not show again"), run: () => this.stopRunNotices() });
    // The click's action is wrapped: a failing action reports; a notice that failed to show is not worth a report.
    // linkTargets: the notice's words may name a screen or the log as link markup.
    void vscode.window.showInformationMessage(linkTargets(notice.text), ...actions.map((a) => a.label))
      .then((label) => safe("extension finished notice action", () => actions.find((a) => a.label === label)?.run()), () => undefined);
  }

  /** Copy Path of a notification: the path on the clipboard, and a short line that says so. */
  private async copyPath(path: string): Promise<void> {
    await vscode.env.clipboard.writeText(path);
    void safe("extension copyPath", () => vscode.window.showInformationMessage(t("Path copied: {path}", { path })));
  }

  /**
   * Do not show again, for both run notices: turns run.notifyOnEnd off (the sidebar gear turns it back on).
   * One method, so a failed save is reported the same way from either button (notifier.turnOffRunNotice).
   */
  private stopRunNotices(): Promise<void> {
    return turnOffRunNotice(t, {
      save: () => this.config().update("run.notifyOnEnd", false, vscode.ConfigurationTarget.Global),
      warn: (text, labels) => vscode.window.showWarningMessage(linkTargets(text), ...labels),
      // Filtered to the one option, so the person lands on the switch itself.
      openSettings: () => vscode.commands.executeCommand("workbench.action.openSettings", "saropaTranslate.run.notifyOnEnd"),
      log: (line) => this.log.appendLine(line),
    });
  }

  /**
   * Show a run (Show It of a refusal, a notice's button): Activity lists every run with its progress and controls
   * (Activity plan section 3), so it opens there. A click or command the person ran, so the screen takes focus.
   */
  private async showRun(_runId?: unknown): Promise<void> {
    this.openScreen("activity");
  }

  /** What Is Running (the command and the status menu entry): Activity is the one list of what runs now. */
  private showRunning(): void {
    this.openScreen("activity");
  }

  // ---- the live helper --------------------------------------------------------

  /** The gate to the background helper's actions (job controls, setup fix); null when it does not answer. */
  private bridge(): Bridge | null {
    // Without the helper nothing can act, so there is no bridge to hand out.
    if (!this.lastStatus) {
      return null;
    }
    if (!this.liveBridge) {
      const client = this.client;
      const live: Backend = { live: true, load: (r) => client.load(r), act: (a) => client.act(a) };
      // Only the kind and the outcome are logged, never the request body.
      this.liveBridge = new Bridge(live, (kind, outcome, code) =>
        this.log.appendLine(`${new Date().toISOString()} action ${kind}: ${outcome}${code ? " (" + code + ")" : ""}`));
    }
    return this.liveBridge;
  }

  /** The live dashboard in the system browser, through a one-time link (no token in the URL). */
  private async openInBrowser(): Promise<void> {
    try {
      const url = await this.client.openUrl();
      await vscode.env.openExternal(vscode.Uri.parse(url));
      void safe("extension openInBrowser", () => vscode.window.showInformationMessage(t("The dashboard opened in the browser.")));
    } catch (err) {
      // A failed palette or status-menu command: no card exists, so the button rides in the notification.
      const failed = this.failOutcome(err);
      this.showFailure({ ...failed, severity: "warning" });
    }
  }

  // ---- job controls (task 4, plan 6.9) ----------------------------------------

  /** The status menu (services/statusMenu.ts holds its entries and flow; this only connects VS Code). */
  private statusMenu(): Promise<void> {
    return openStatusMenu({
      t, translation: TRANSLATION_FEATURES, toolBundled: () => this.toolBundled(), alertsMuted: () => this.alertsMuted(),
      lastStatus: () => this.lastStatus ?? null, barHeading: () => this.barHeading,
      // A menu title cannot hold a link, so the link markup of the heading is reduced to its words.
      stuckHeading: (doc) => { const heading = statusModel(doc, null, t, this.reasons()).heading; return heading === undefined ? undefined : plainTargets(heading); },
      quickPick: async (items, placeHolder) => vscode.window.showQuickPick(items, { placeHolder }),
      run: async (command) => vscode.commands.executeCommand(command),
      readStatus: () => this.client.status(),
      remember: (doc) => { this.lastStatus ??= doc; },
      // The bridge is asked for at send time; none means the helper has gone.
      act: async (request) => (await this.bridge()?.handle({ type: "act", id: 0, request })) ?? null,
      // The status bar menu has no screen card, so its notice carries the button for the step its words name.
      notify: (severity, text, fix) => this.showFailure({ severity, text, fix }),
      refresh: () => { void safe("extension refresh from sidebar", () => this.refresh(false)); },
    });
  }

  /** Jobs one control applies to (a paused job resumes; a final job takes no control). */
  private jobsFor(kind: string): JobRow[] {
    const jobs = this.lastStatus?.jobs || [];
    const open = jobs.filter((j) => !FINAL_JOB_STATES.has(j.state));
    if (kind === "jobs.resume") {
      return open.filter((j) => j.state === "paused");
    }
    if (kind === "jobs.pause") {
      return open.filter((j) => j.state === "running" || j.state === "queued");
    }
    // Force Stop applies to a running job only; a waiting job has no process to end (Cancel is its control).
    if (kind === "jobs.kill") {
      return open.filter((j) => j.state === "running");
    }
    if (kind === "jobs.run_now") {
      return open.filter((j) => j.state !== "running");
    }
    return open;
  }

  /**
   * One job control from Activity's row (Activity plan surface 4: the palette and status menu job pickers are gone),
   * with its outcome shown: the row's own job, with the control's extra fields (a queue position, after_language). A
   * job that can no longer take the action gets one line saying so.
   */
  private async jobCommand(kind: string, jobId: string, extra?: Record<string, unknown>, quiet = false): Promise<JobFailure | void> {
    // Owner bug: every failure below was a notification at the top of VS Code while the clicked list showed nothing.
    // A click on a screen (quiet) now gets the failure back, so the screen says it in the clicked card with its button.
    // A call without a screen keeps the notification, now with the same button.
    const fail = (failure: JobFailure, severity: CancelOutcome["severity"] = "warning"): JobFailure | void => {
      if (quiet) {
        return failure;
      }
      this.showFailure({ severity, ...failure });
    };
    // A job control needs the helper, so the click starts it itself.
    if (!this.lastStatus && !(await this.helperUp())) {
      // helperUp already offered Try Again and Open Log in its own notification; the card says what happened.
      return quiet ? { text: t("The background helper did not start, so nothing changed. It needs Python to start.") } : undefined;
    }
    // Activity's Resume Line names no job: the helper's whole line waits after a PC restart or a helper crash.
    if (kind === "jobs.resume_line") {
      if (!(await this.setupReady())) {
        return;
      }
      return this.sendJobAction({ kind }, t("Resume Line"), quiet, quiet);
    }
    const job = this.jobsFor(kind).find((j) => j.job_id === jobId);
    if (!job) {
      return fail({ text: t("No job can take this action right now.") });
    }
    const action: Action = { ...(extra ?? {}), kind, job_id: job.job_id };
    // Before a translation starts, the setup must be ready (owner: prerequisites first, with consent).
    if ((kind === "jobs.run_now" || kind === "jobs.resume") && !(await this.setupReady())) {
      return;
    }
    // W6: one model run at a time; a job started by this click would load a second model on the same project.
    if (kind === "jobs.run_now" || kind === "jobs.resume") {
      const held = this.refuseJobStart(job);
      if (held) {
        return fail(held);
      }
    }
    return this.sendJobAction(action, jobName(job), quiet, quiet);
  }

  /**
   * Send one job action to the helper and say its outcome: a success in a notice unless `quiet` (Activity shows it in
   * its own list). A refusal or failure comes back as words and a button when `inCard` (the click was on a screen,
   * which draws it in the clicked card); otherwise it is a notification with that button.
   */
  private async sendJobAction(action: Action, label: string, quiet: boolean, inCard = false): Promise<JobFailure | void> {
    // The helper may have stopped while the person was choosing; then the action is refused in words.
    const bridge = this.bridge();
    if (!bridge) {
      // The next action starts it again (helperUp); a fact, so no instruction and no button.
      const gone = { text: t("Nothing changed: the background helper stopped. It starts by itself with the next action.") };
      if (inCard) {
        return gone;
      }
      this.showFailure({ severity: "warning", ...gone });
      return;
    }
    const answer = await bridge.handle({ type: "act", id: 0, request: action });
    if (answer?.ok) {
      // The job's own words, never the action's id ("jobs.pause"), which means nothing to a person.
      if (!quiet) {
        void safe("extension sendJobAction", () => vscode.window.showInformationMessage(t("Done: {job}.", { job: label })));
      }
      void safe("extension sendJobAction", () => this.refresh(false));
      return;
    }
    const failed = failureOutcome(answer, t, this.helperLogPlace());
    // A lost answer may hide a change, so the status is read again either way.
    void safe("extension sendJobAction", () => this.refresh(false));
    if (inCard) {
      return { text: failed.text, ...(failed.fix ? { fix: failed.fix } : {}) };
    }
    // The helper's log is named in the words; there it is a link.
    this.showFailure(failed);
  }

  // ---- setup check and fixes (prerequisites) --------------------------------

  /** Run the read-only setup check; tell the user when something needs attention. */
  private async checkSetup(fromCommand: boolean): Promise<SetupItem[] | null> {
    const repo = this.repo();
    if (!repo) {
      // Only a clicked check interrupts; start() shows the start-up prompt once.
      if (fromCommand) {
        this.promptForRepo();
      }
      return null;
    }
    const cmd = checkCommand(repo, this.python(), this.config().get<string>("dataPath", ""), this.updates());
    let items: SetupItem[] | null = null;
    let output = "";
    let code: number | null = null;
    // The hub's own plain words when the check command crashed (hub/crash.py envelope on stdout, exit code 70).
    let crash: HubCrash | null = null;
    try {
      // The same child environment as the report: the owner go-ahead is never passed on.
      const result = await runner(cmd.file, cmd.args, childEnv(this.childBase()), 60_000);
      code = result.code;
      // Fix: only stdout was kept, so the traceback that says why (on stderr) was lost.
      output = [result.stdout, result.stderr].filter((x) => (x || "").trim()).join("\n--- messages ---\n");
      crash = crashFromText(result.stdout);
      // A crash envelope is not a setup list: it is worded below, so parseItems is not asked to report it as unreadable.
      items = crash ? null : parseItems(result.stdout);
      // A non-zero exit with no readable list: parseItems reported the output; this adds the exit code and stderr tail.
      if (!items) {
        reportExit("setup check command", cmd.file, cmd.args, result);
      }
    } catch (err) {
      // The runner already reported why the command could not run; the text goes to the notice below.
      output = String((err as Error)?.message || err);
    }
    if (!items) {
      this.log.error(`setup check failed (exit ${code ?? "none"}): ${output.trim().slice(0, 2000)}`);
      // Fix (owner: "says the output is in the extension log with no button"): the whole output goes to a log file and
      // the notice names the last line of it and opens it.
      const file = this.writeEventLog("check_setup", `check setup\n${[cmd.file, ...cmd.args].join(" ")}\n${output}`, code);
      // A crash names itself in plain words; anything else shows the tool's last line.
      const last = crash ? crashSentence(crash) : lastLine(output);
      const text = last
        ? t("The translation setup could not be checked: {reason}", { reason: last })
        : t("The translation setup could not be checked.");
      const open = t("Open Log");
      const copy = t("Copy Path");
      void safe("extension checkSetup notice", () => vscode.window.showWarningMessage(linkNotification(`${text} ${crash?.todo || t("Open [the log](log:last) for the cause, then check the setup again.")}`,
        // The exact log this failure wrote, so "the log" opens it and not whichever log is newest.
        this.projectFolder(), diskKind, file), ...(file ? [open, copy] : [])).then((choice) => {
        if (choice === open && file) {
          void safe("extension checkSetup", () => this.openFile(file));
        } else if (choice === copy && file) {
          // Copy Path: the same log's path on the clipboard.
          void safe("extension checkSetup copy path", () => this.copyPath(file));
        }
      }));
      return null;
    }
    this.setupItems = items;
    const attention = needsAttention(items);
    if (attention.length) {
      const fix = t("Fix now");
      const show = t("Show setup");
      const buttons = fixable(attention).length ? [fix, show] : [show];
      void safe("extension setup attention notice", () => vscode.window.showWarningMessage(attentionText(attention, t), ...buttons).then((choice) => {
        if (choice === fix) {
          void safe("extension checkSetup", () => this.fixSetupItem());
        } else if (choice === show) {
          this.openScreen("settings");
        }
      }));
    } else if (fromCommand) {
      void safe("extension checkSetup", () => vscode.window.showInformationMessage(t("The translation setup is ready.")));
    }
    return items;
  }

  /** True when the setup has nothing to act on, or the user chose to run anyway. */
  private async setupReady(): Promise<boolean> {
    const items = await this.checkSetup(false);
    const attention = items ? needsAttention(items) : [];
    if (!attention.length) {
      return true;
    }
    const run = t("Run anyway");
    const show = t("Show setup");
    const choice = await vscode.window.showWarningMessage(attentionText(attention, t), show, run);
    if (choice === show) {
      this.openScreen("settings");
    }
    return choice === run;
  }

  /** Pick a fixable item, show its preview, and fix it only after the user's click. */
  private async fixSetupItem(): Promise<void> {
    const items = fixable(this.setupItems || (await this.checkSetup(false)) || []);
    if (!items.length) {
      void safe("extension fixSetupItem", () => vscode.window.showInformationMessage(t("No setup item can be fixed with a click right now.")));
      return;
    }
    const pick = await vscode.window.showQuickPick(items.map((i) => ({ label: i.item_id, detail: i.preview.join(" "), item: i })),
      { placeHolder: t("Choose a setup item to fix") });
    if (!pick) {
      void safe("extension fixSetupItem", () => vscode.window.showInformationMessage(t("Cancelled; nothing changed.")));
      return;
    }
    const apply = t("Apply fix");
    // The preview (and the download size) is shown before anything changes (WS22, R30).
    const choice = await vscode.window.showWarningMessage(consentText(pick.item, t), apply);
    if (choice !== apply) {
      void safe("extension fixSetupItem", () => vscode.window.showInformationMessage(t("Cancelled; nothing changed.")));
      return;
    }
    const bridge = this.bridge();
    if (bridge) {
      const answer = await bridge.handle({ type: "act", id: 0,
        request: { kind: "setup.apply", item_id: pick.item.item_id, confirmed_by: "click" } });
      const result = answer?.result as { applied?: boolean; text?: string } | undefined;
      if (answer?.ok && result?.applied) {
        void safe("extension fixSetupItem", () => vscode.window.showInformationMessage(result.text || t("The setup fix was applied.")));
      } else {
        const error = answer?.error;
        // A request the helper could not handle names the next step and the log, not its raw words alone. Fix: the
        // fallback printed the item's id as the reason (style guide 7.15).
        const problems = (error?.problems || []).join("; ");
        const notFixed = problems ? t("Not fixed: {problems}. Check the translation setup again.", { problems })
          : t("Not fixed, and no reason was given. Check the translation setup again.");
        void safe("extension fixSetupItem failure notice", () => vscode.window.showErrorMessage(linkNotification(result?.text || (error && isBrokenRequest(error.code)
          ? brokenRequestText(error, this.helperLogPlace(), t) : notFixed))));
      }
      void safe("extension fixSetupItem", () => this.checkSetup(false));
      return;
    }
    // Without the daemon the CLI applies the fix only after its own typed "yes", so the command is
    // handed over; the extension opens no terminal.
    const repo = this.repo()!;
    const command = terminalText(fixCommand(repo, this.python(), this.config().get<string>("dataPath", ""), pick.item.item_id, this.updates()));
    const copy = t("Copy Command");
    // Says why a terminal is needed; the command itself is on the Copy Command button, not printed as prose.
    if (await vscode.window.showInformationMessage(
      t("This fix needs the background helper, which is not running. Copy the command and run it in your own terminal."), copy) === copy) {
      await vscode.env.clipboard.writeText(command);
    }
  }

  /**
   * Start the helper for an action that needs it, with progress shown, then read its status. False when it did
   * not come up: the notification says so, with Try Again and Open Log.
   */
  private async helperUp(): Promise<boolean> {
    const result = await vscode.window.withProgress(
      { location: vscode.ProgressLocation.Notification, title: t("Starting the background helper...") },
      () => ensureHelper({
        answers: () => this.client.status().then(() => true, () => false),
        start: () => this.helperService.start(),
        // A bare delay: the callback only resolves, so it has nothing that can throw and nothing to report.
        pause: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
        // The wait is bounded by the clock too: a hung helper's checks are slow ones.
        now: () => Date.now(),
      }));
    // The poll fills lastStatus, which the action reads next.
    await this.refresh(false);
    if (result.ok) {
      return true;
    }
    const again = t("Try Again");
    const openLog = t("Open Log");
    const copyLog = t("Copy Path");
    const choice = await vscode.window.showErrorMessage(
      t("The background helper did not start, so nothing changed. It needs Python to start."),
      ...(result.log ? [again, openLog, copyLog] : [again]));
    if (choice === again) {
      return this.helperUp();
    }
    if (choice === openLog && result.log) {
      await this.openFile(result.log);
    } else if (choice === copyLog && result.log) {
      // Copy Path: the same log's path on the clipboard.
      await this.copyPath(result.log);
    }
    return false;
  }

  /**
   * Replace a helper that refuses every job as an agent session (the status says so), once per window and never over a
   * running job. Fixture mode serves recorded documents, so nothing real is restarted there. The card shows the note.
   */
  private async autoRestartRefusedHelper(): Promise<void> {
    if (this.scheduler.frozen || restartDecision(this.lastStatus, false).action === "none") {
      return;
    }
    const result = await this.helperService.autoRestartRefused();
    if (result.result === "none") {
      return;
    }
    this.log.appendLine(`helper refused jobs as an agent session: automatic restart ${result.result}`);
    // The settings card carries the note and the new helper's state; the poll reads the new helper at once.
    this.screens.sendTab("settings", true);
    if (result.result === "restarted") {
      await this.refresh(false);
    }
  }

  /**
   * The Restart Background Helper button (run cards, the helper card, the failure notice). A running job is named and
   * the helper is left alone until the person presses Restart Anyway.
   */
  private async restartHelperByClick(forced = false): Promise<void> {
    const result = await this.helperService.restartRefused(forced);
    this.screens.sendTab("settings", true);
    if (result.result === "busy") {
      const anyway = t("Restart Anyway");
      const picked = await vscode.window.showWarningMessage(
        t("A translation is running in the background helper. Restarting stops it; it can be resumed afterwards."), anyway);
      if (picked === anyway) {
        await this.restartHelperByClick(true);
      }
      return;
    }
    if (result.result === "failed") {
      void safe("extension restartHelperByClick", () => vscode.window.showErrorMessage(linkTargets(t("The background helper could not be restarted. Press Stop Background Helper in [This PC > Background Helper](tab:helper), then start the job again."))));
      return;
    }
    if (result.result === "restarted") {
      await this.refresh(false);
      void safe("extension restartHelperByClick", () => vscode.window.showInformationMessage(t("The background helper was restarted. Start the job again.")));
    }
  }

  /** True once the first PC check of this window was looked at for waiting jobs. */
  private queueLooked = false;

  /**
   * After this window's first PC check: start the helper when jobs the owner queued wait for one (a helper
   * ends with the window that started it, so after a restart nothing else would run them).
   */
  private startQueuedWork(result: CheckResult): void {
    // Fixture mode serves recorded documents, so nothing real waits there.
    if (this.queueLooked || result.kind !== "pc" || !result.ok || this.scheduler.frozen) {
      return;
    }
    this.queueLooked = true;
    const report = (result.data as { helper?: HelperReport | null } | null)?.helper;
    if (!startForQueuedJobs(report, this.config().get<boolean>("run.backgroundWhenIdle", false) === true)) {
      return;
    }
    this.log.appendLine(`queued jobs wait (${String(report?.waiting_jobs)}): starting the background helper`);
    // The same start a job action uses: progress while it comes up, and Try Again and Open Log when it does not.
    void safe("extension startQueuedWork", () => this.helperUp());
  }

  /** Where the helper's logs are written (services/helper.ts and cmd_daemon.py both use the hub's reports folder). */
  private helperLogFolder(): string {
    return path.join(this.data(), LOG_FOLDER);
  }

  /** The helper's log to name in a failure: this window's own log file, else the logs folder. */
  private helperLogPlace(): string {
    return this.helperService.logFile() ?? this.helperLogFolder();
  }

  /**
   * The words and the button for a failed call (palette commands that have no screen card). The same sentences as a
   * screen's card (services/cancelStuck.ts failureOutcome), so one failure reads the same everywhere. Owner bug: the
   * refusal said "Refresh status, then try again." after the helper's own period and had no button for either step.
   */
  private failOutcome(err: unknown): CancelOutcome {
    // The helper stopped: a plain fact, not an instruction (the next action starts it by itself).
    if (err instanceof HubError && err.code === "offline") {
      return { severity: "warning", text: t("Nothing changed: the background helper stopped. It starts by itself with the next action.") };
    }
    const error = err instanceof HubError
      ? { message: err.message, code: err.code, problems: err.problems, status: err.status, request: err.request }
      : { message: String((err as Error)?.message || err), code: "", problems: [String((err as Error)?.message || err)], status: 0 };
    return failureOutcome({ type: "answer", id: 0, ok: false, error }, t, this.helperLogPlace());
  }

  /**
   * Show a failure as a notification with the one button that performs the step its words name. For failures of a
   * palette command only: a click on a screen reports in that screen's card instead (RunService.report).
   */
  private showFailure(outcome: { severity: CancelOutcome["severity"]; text: string; fix?: RunFix }): void {
    const show = outcome.severity === "error" ? vscode.window.showErrorMessage
      : outcome.severity === "warning" ? vscode.window.showWarningMessage : vscode.window.showInformationMessage;
    const fix = outcome.fix;
    // The helper's log is named in the words; there it is a link.
    void show(linkNotification(outcome.text), ...(fix ? [fix.label] : [])).then((picked) => {
      if (fix && picked === fix.label) {
        // A command (Check Again) or a tab (Open Settings): the same two kinds a screen's fix button has.
        void safe("extension showFailure fix", () => (fix.command ? vscode.commands.executeCommand(fix.command) : this.openScreen(fix.tab)));
      }
    }, () => undefined);
  }
}

let current: Extension | null = null;

/**
 * VS Code entry: start the status bar, the poll, the commands and the setup check. Returns the Saropa
 * Suite API (WS26), which other extensions get as this extension's `exports`.
 */
export function activate(context: vscode.ExtensionContext): SaropaTranslateApi {
  current = new Extension(context);
  current.start();
  return current.suite.api;
}

/** VS Code exit: timers and items are disposed through the context subscriptions. */
export function deactivate(): void {
  current = null;
}
