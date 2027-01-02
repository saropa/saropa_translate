/*
 * Contract C-B: the messages between the extension and a screen webview. Mirrored by hand in
 * dashboard/js/screens/host.js (the screen side cannot import TypeScript), so every change here is a
 * contract change and must be reported.
 *
 * Three screens, one webview panel each (Setup, Translate, Check, in job order), each with its tabs. The ids
 * stay "setup", "run" and "audit": they name views, commands and saved settings, so a rename would reset the
 * person's layout and options; only the shown names changed (registry.sectionLabel). The extension holds
 * one controller per tab; the screen only draws the view model it is sent and sends back what the user
 * did. The screen never sends a file path or a command line: paths reach it only as opaque tokens
 * (openRef) and commands only from an allow-list.
 *
 * No vscode import: the host logic and its tests use these types without VS Code.
 */
import { reportError, t } from "../errorReport";
import { StatusLevel } from "./status";

/**
 * Every tab, in sidebar order (job order: set up, translate, then check; UI plan 4.1). UX redesign W9 (owner decision
 * D3): Overview is no longer a tab. Its language table and Progress over time are the Translate home's, its repair
 * card is on Problems, its project notes are on Setup > Languages, and Check Every Project is on Reports.
 */
// W4: Models ("benchmark", formerly Compare Models) sits right after Engine; see the setup list below.
// "after" (labeled "After Translating"): the project's own steps after a run (publish, code generation). It sat as the last, closed
// part of Languages, where nobody found it; it is its own Setup step now, right after the languages it follows.
// "logs" (owner request: failed work must leave something to inspect) is the last Check tab: every dated run log.
// "activity" (plans/history/2026.12/2026.12.13/activity_page_and_queue.md section 3): the one view of what runs, waits and finished today, a
// Translate tab right after the home, also reached from the top of the sidebar and the status bar.
export const TAB_IDS = ["engines", "languages", "after", "settings", "helper", "projectSettings", "projects", "benchmark", "status", "translate", "activity", "review", "finish", "problems",
  "issues", "reports", "logs", "website", "translators"] as const;
// W11: "helper" (Background Helper) and "projectSettings" (Project Settings) are new tabs; "settings" is PC Settings now.
// The old ids stay, so links and saved state keep working.
export type TabId = typeof TAB_IDS[number];

/**
 * Tab ids that no longer exist, and the tab that took over what each showed (W9). Links, saved commands and sibling
 * extensions may still name them; they open the tab named here instead of failing.
 */
export const RETIRED_TABS: Readonly<Record<string, TabId>> = { overview: "translate" };

/**
 * The tab a link names: a known tab id as it is, a retired one as the tab that took it over (W9: "overview" opens the
 * Translate home), anything else null. Messages and command arguments are untrusted, so only strings are read.
 */
export function tabOfLink(value: unknown): TabId | null {
  if (isTabId(value)) {
    return value;
  }
  // hasOwnProperty: a value such as "constructor" must not read the prototype.
  return typeof value === "string" && Object.prototype.hasOwnProperty.call(RETIRED_TABS, value) ? RETIRED_TABS[value] : null;
}

/**
 * The three screens, in job order: Setup, Translate ("run"), Check ("audit"). Checking used to come before
 * translating, which put the job's last stage first (UI plan section 3).
 */
// W11: "pc" ("This PC") holds what is the same for every project; "setup" holds the open project's own setup only.
export const SECTION_IDS = ["setup", "run", "audit", "pc"] as const;
export type SectionId = typeof SECTION_IDS[number];

/**
 * Which tabs each screen holds, in display order. Issues sits beside Problems: the tool's own record of
 * what it found, kept per project in its data folder (owner requirement,
 * plans/history/2026.12/2026.12.01/issues_page_per_project.md).
 */
export const SECTION_TABS: Readonly<Record<SectionId, readonly TabId[]>> = {
  // Languages (UI plan 4.3a) is the project's own setup, second: after the engine, before the first run.
  // After Translating is the third: what the project does with the translations once they are written.
  // Projects (UI plan 4.3b, owner ruling) is the one tool-wide list: on/off for background runs and priority.
  // Models (tab id "benchmark", formerly Compare Models) is the model choice: sizes, download, compare, use. Owner ruling:
  // it sits right after Engine (the runtime), since a model is chosen once the runtime works.
  // W11: Setup is the open project only (Languages, After Translating, Project Settings).
  setup: ["languages", "after", "projectSettings"],
  // W11: "This PC", the same for every project. Engine is the runtime; Models follows it (owner ruling); Projects is the one
  // central list (background on/off and priority); Background Helper holds the helper and idle settings that left
  // Settings; PC Settings is the machine-wide part of Settings (tab id "settings").
  pc: ["engines", "benchmark", "projects", "helper", "settings"],
  // Finish (UI plan 9.1, labeled "Commit" since W10) closes the job: see, compare and commit the translation files a
  // run changed. The id stays "finish": links and saved state name it.
  // Activity follows the home: the run the home starts is followed there (Activity plan section 3).
  // Website (a website project's page texts, pages and publish gate) follows Commit: it works on the written translations.
  // Status is first: every project's status, percent and links (plans/overview_status_and_finish.md section 1).
  run: ["status", "translate", "activity", "review", "finish", "website"],
  // W9: Overview left this screen; its language table is the Translate home's. Logs follows Reports: the run logs
  // read in place (owner: "those logs should be surfaced in the web views").
  // For Translators is last: the manual tools that need someone who reads the language, opened only by a click (no badge).
  audit: ["problems", "issues", "reports", "logs", "translators"],
};

/**
 * Tabs that still exist (their controller and drawing serve a part of another screen) but get no entry of their own: the
 * Issues record is the History filter of Problems, so "issues" opens Problems (ScreenPanel.open). It stays a tab id so
 * saved state, links and the command's argument list that name it keep working.
 */
export const HIDDEN_TABS: readonly TabId[] = ["issues"];

/** The tabs of a screen the user sees, in display order. */
export function visibleTabs(section: SectionId): readonly TabId[] {
  return SECTION_TABS[section].filter((id) => !HIDDEN_TABS.includes(id));
}

/** The screen a tab belongs to. */
export function sectionOf(tab: TabId): SectionId {
  // The table above is complete, so the fallback is only for the type checker.
  return (SECTION_IDS.find((s) => SECTION_TABS[s].includes(tab)) || "audit") as SectionId;
}

/**
 * The tab that shows a run (UX redesign W7): a translation run or a redo (pausable, on the Translate screen) is shown by
 * the home's run panel, whichever tab started it, so the status bar, the sidebar's run rows and Show It open the home;
 * any other run is shown on its own tab.
 */
export function panelTab(run: { tab: TabId; pausable?: boolean }): TabId {
  return run.pausable && sectionOf(run.tab) === "run" ? "translate" : run.tab;
}

/**
 * True for a run the sidebar's Translate section shows while it goes or waits paused: a translation run or a redo of
 * the Translate screen (the panelTab rule). The page draws no bar for such a run (frame.js inSidebar), so a click that
 * should show it focuses the sidebar view (RUN_VIEW_FOCUS_COMMAND) rather than opening a page that does not draw it.
 */
export function sidebarRun(run: { tab: TabId; pausable?: boolean }): boolean {
  return !!run.pausable && sectionOf(run.tab) === "run";
}

/** The sidebar's Translate view (package.json views), whose run rows show a running or paused translation. */
export const RUN_VIEW = "saropaTranslate.run";

/**
 * Focus the sidebar's Translate view: the command VS Code makes for every contributed view (`<view id>.focus`). It
 * shows the sidebar with the run rows in view and writes nothing. Review fix: Resume from the Command Palette or the
 * status menu, the status bar's click on a running or paused run, and Show It opened the Translate page, which no
 * longer draws a translation run once the run panel moved to the sidebar, so those clicks showed nothing of the run.
 */
export const RUN_VIEW_FOCUS_COMMAND = `${RUN_VIEW}.focus`;

/**
 * Show a run in the sidebar (extension.ts showRun): reveal, select and focus its run row in the Translate view, the run
 * under way first when no run id is given; with no run row, only the view is focused. It writes nothing. Fix (second
 * review): Show It on a paused run's row only focused the view the click came from, so nothing visibly happened;
 * selecting the running run's row puts the run in the way in sight. Show It, Resume, the status bar and What Is
 * Running all use it, so each click lands on the run itself.
 */
export const SHOW_RUN_COMMAND = "saropaTranslate.showRun";

/** True for a known tab id (messages from the webview are untrusted). */
export function isTabId(value: unknown): value is TabId {
  return typeof value === "string" && (TAB_IDS as readonly string[]).includes(value);
}

/** True for a known screen id. */
export function isSectionId(value: unknown): value is SectionId {
  return typeof value === "string" && (SECTION_IDS as readonly string[]).includes(value);
}

/**
 * The fix button of an ended run (causes.ts Fix in the extension; ScreenFix once sent). `op` and
 * `fallback` stay in the extension: the host turns an in-place fix into a one-click `token`.
 */
export interface RunFix {
  label: string;
  tab?: TabId;
  command?: string;
  file?: string;
  line?: number;
  ref?: string;
  /** A command the button copies to the clipboard (causes.ts Fix.copy). */
  copy?: string;
  /** The copied text is a file's path: drawn as the icon-only Copy Path button (causes.ts Fix.isPath). */
  isPath?: true;
  op?: string;
  /** The languages Fix and Translate translates (causes.ts Fix.locales). */
  locales?: string[];
  fallback?: RunFix;
  token?: string;
  /** Why the last click on this button started nothing, shown under it. */
  note?: string;
}

/** One language's outcome counts in a translation run or redo (RunState.tally): written, held back, failed. */
export interface LanguageTally {
  written: number;
  held: number;
  failed: number;
}

/** The run bar's model (plan 7: the only place progress appears). */
export interface RunState {
  id: string;
  tab: TabId;
  label: string;
  /**
   * "paused": the owner pressed Pause on a translation run; the texts done are written and the run waits
   * for Resume (kept across editor restarts by the run service).
   */
  phase: "running" | "done" | "failed" | "stopped" | "paused";
  /**
   * True for a line that only says a click did not finish or found nothing to open (RunService.report). It is shown
   * in the clicked card but is not a job: Activity never lists it as a Failed row.
   */
  reported?: boolean;
  /** The run can be paused (a real translation run): the run bar offers Pause beside Stop. */
  pausable?: boolean;
  /** Pause was pressed; the run is finishing the texts already sent to the model. */
  pausing?: boolean;
  /**
   * Pause After This Language was pressed: the run finishes the language under way, then pauses before the
   * next one (the paused bar and Resume are then the same as for Pause).
   */
  pauseAfterLanguage?: boolean;
  /**
   * Languages the translation run has not finished yet, the one under way included (the tool's progress).
   * Pause After This Language is offered only above 1; absent until the tool says.
   */
  languages?: number;
  /**
   * Pause clicks this run refused (stale, already asked, last language, or the pause file could not be
   * written). The run bar drops its click-time "Pausing..." when this rises after its click.
   */
  pauseRefused?: number;
  /** English words of the finished texts, over every part of a resumed run. */
  words?: number;
  /**
   * UX redesign W7 (the run panel): texts finished per language code over every part of a resumed run, and when the
   * newest of them finished (ISO), from the progress lines' `item`. Absent for a run whose lines name no language.
   */
  perLocale?: Record<string, { done: number; at: string }>;
  /**
   * Texts written, held back by a check and failed at the write, per language code, over every part of a resumed run
   * (the tool's run_tally lines at a finish or a pause; runService addTally). The finish notification counts the
   * written texts from it, and its Show Details lists it. Absent until a part reports counts (a running run, a failed
   * run, an older tool).
   */
  tally?: Record<string, LanguageTally>;
  /** W7: the language code of the newest finished text, so the panel can name the language under way. */
  locale?: string;
  /** W7: the ID of the newest finished text, for the panel's "Now:" line. */
  text?: string;
  /**
   * The display name of the language of `text`, taken from the same progress line, so the sidebar's "Now:" row never
   * pairs a text with a language read from a later line (`step` is rewritten by every line). Absent when that line
   * named no language.
   */
  textLanguage?: string;
  /**
   * W7: the backup run id of every part of a translation run or redo (a resumed run has one per part), from the
   * progress lines' `run`, so Undo This Run restores all of them. Absent until the tool names one.
   */
  parts?: string[];
  /**
   * The measured speed: texts and words finished over `ms` of work, counted from the first finished text
   * (so a model's load time does not count). Absent until there is enough to measure; the screen then
   * shows no speed and no expected end, never a guess.
   */
  speed?: { texts: number; words: number; ms: number };
  /** Working time of the parts before this one (a resumed run); elapsed is this plus startedAt to now. */
  priorMs?: number;
  /** On a paused run: why the last Resume click did not start (with what to do); absent otherwise. */
  notice?: string;
  /**
   * On a paused run: the button that goes with `notice`, when one clears it (UX redesign W6: a Resume refused because
   * another model run goes offers Show It). Absent with no notice, or when the notice's sentence is the whole fix.
   */
  noticeFix?: RunFix;
  /** Grows with every refused Resume, so the screen can tell a new refusal from the one it already shows. */
  noticeSeq?: number;
  /** The screen started the run by itself (RunRequest.auto); absent for a run a click started. */
  auto?: boolean;
  /**
   * A person started this run (a click, or the Translate click that runs the steps before translation). Only such a run
   * raises the failure toast (extension.ts toastFailedRun); the checks and previews a screen starts by itself do not.
   */
  userStarted?: boolean;
  /**
   * The run writes translation files (runService.writtenLocales is not null). Fix (finish review): the automatic
   * commit and the steps after translation followed every ended run of Translate or Review, so a read-only run
   * there (reading a backup, a glossary add, an approval) started the project's own steps. Absent on a read.
   */
  writesTranslations?: boolean;
  /** The steps run ahead of a translation run: nothing that follows a translation run follows this one. */
  beforeTranslation?: boolean;
  /** One of the project's own steps run by a click (RunRequest.projectStep): nothing follows it either. */
  projectStep?: boolean;
  /** The ended run says it changed no translation file (wroteNothing.ts): no step after translation follows it. */
  wroteNothing?: boolean;
  /**
   * Activity plan Step 5: the background helper job this run is (a translation or redo a person clicked joins the
   * helper's line). Activity lists the job itself, so it does not list this run a second time.
   */
  jobId?: string;
  /** The job waits in the helper's line, or is paused there; the card says "added to the line" until it runs. */
  waiting?: boolean;
  /**
   * While `waiting`: the project whose job runs (or heads the line) ahead of this one, and how many jobs are ahead in
   * all. The run bar says "queued behind <project>" from it; absent when the helper did not name a project.
   */
  behind?: { project: string | null; ahead: number };
  /** The run found nothing to do and was taken off the run bar (RunRequest.quietWhen): no notice is shown for it. */
  quiet?: boolean;
  /**
   * The languages whose translation files the run writes ("all": every language), so the automatic commit
   * takes only files the tool wrote. Set with writesTranslations; absent on a read.
   */
  wrote?: string[] | "all";
  /**
   * A run over several projects: the languages it writes per project folder (RunRequest.writesIn). When set,
   * `wrote` is the union and only the entry of a project's own folder speaks for that project.
   */
  wroteIn?: { folder: string; locales: string[] }[];
  /**
   * The tab shows this run's result itself (RunRequest.resultInTab): the run bar is shown only while
   * the run is under way, so an ended run's sentence is not shown twice.
   */
  inTab?: boolean;
  step?: string;
  done?: number;
  total?: number;
  percent?: number;
  /** ISO times. */
  startedAt: string;
  endedAt?: string;
  summary?: string;
  /**
   * The button that helps with the run's cause (causes.ts). A file path in it stays in the
   * extension: the host replaces it with a token before the frame is sent.
   */
  fix?: RunFix;
  /**
   * A translation run that ended well with a notice of its own (causes.NOTICE_CODES: languages skipped, plural texts
   * held), worded as "what happened. What to do."; its button, when one helps, is `fix`. The finish notification adds
   * it after its count (review fix: it used to drop the notice and its fix). The nothing-written notices are left out:
   * the finish counts say that per language. Absent otherwise.
   */
  endNotice?: string;
  /** The tab's own card draws that button (RunRequest.ownFix). */
  ownFix?: boolean;
  /** The run ended well and did none of its work (causes.NOTHING_DONE_CODES): the bar is attention, not green. */
  nothingDone?: boolean;
  /**
   * Where the screen draws this run's bar: the data-anchor of the card that owns the action. The run
   * bar (progress, failure, result, Open Log) renders inside that card, next to the button clicked,
   * instead of at the top of the screen. Absent: the bar stays in the frame header.
   */
  anchor?: string;
  /** The log path, shown as text only; Open Log goes through the run id, never this path. */
  log?: string;
  /**
   * The newest plain output lines of a run that shows its output live (RunRequest.liveOutput: an after-translation
   * step); the run bar draws them while the run goes. Absent for every other run.
   */
  output?: string[];
  /** The tab's next action after the run, shown as its primary button. */
  next?: { label: string; op: string; args?: unknown };
}

/** The header and run bar of a screen. */
export interface Frame {
  project: { name: string; folder: string } | null;
  /** When the active tab's data was last checked (ISO), or null before the first check. */
  checkedAt: string | null;
  /**
   * A recheck under way for this screen: the activity line "<label> (<done> of <total>) · <time spent>"
   * (activity.ts), shown in place of the last check's time. since (ISO) is when the check began. name is the
   * check's bare name, sent only when the label is "Checking: <name>".
   */
  rechecking: null | { label: string; name?: string; done?: number; total?: number; since?: string;
    /**
     * Additive: the command of several the check is on, in plain words ("Finding wrong translations", step 2 of 2), and
     * when that command began (ISO, the same clock as since). The header adds "step 2 of 2: <label> · <time>" after the
     * total. Absent for a check that declares no steps.
     */
    step?: { label: string; index: number; total: number; since?: string } };
  /**
   * Additive: true while a check this tab shows is held until the window is in front and has no result yet
   * (Scheduler.deferred). First-check cards then say "Will check when this window is in front" as neutral info.
   */
  waitingForFocus?: boolean;
  /** Additive: "85% done, 132,383 left" from the last project check, on Translate and Check screens. */
  coverage?: string;
  /**
   * Additive: the person stopped a check this tab shows and it has not run again. The header says which one was
   * stopped and when, and offers Check Again (the same as Refresh). Neutral info, not an error. Absent otherwise.
   */
  stopped?: { name: string; at: string };
  /** Additive: the tab shows the project check, so its first-time card says "Checking this project for the first time." */
  checkingProject?: boolean;
  /**
   * Additive: a check this tab shows ended in a failure and none runs: the activity line says which, when,
   * and its fix. help is a plain sentence for a cause no button clears; fix is the cause's own button; log
   * opens the failure log. Without a fix the line offers Try Again. Absent or null when nothing failed.
   */
  failed?: null | { name: string; at: string; help?: string; fix?: RunFix; log?: RunFix;
    /** The check that failed is not the one checkedAt is about, so the header says both. */
    keepTime?: boolean };
  /**
   * Additive: this window runs an older Saropa Translate than the installed one (outdated.ts). The header
   * draws the sentence with its fix (Reload Window), and repair writes are refused until then. Absent when
   * the window is current.
   */
  outdated?: { text: string; fix: RunFix };
  run: RunState | null;
  /** A click that failed while `run` holds the run bar: drawn in that click's own card (its anchor). */
  clickLine?: RunState | null;
  /**
   * Additive: the screen's paused translation run (phase "paused"), drawn as its own bar with Resume and
   * Stop; absent or null when none waits. Separate from `run` so other runs never hide it.
   */
  paused?: RunState | null;
  /** level: the status of the count (green, yellow or red); absent means the screen's default. */
  // languages: how many languages the count spans (Translate only), read by the sidebar tooltip.
  /** `tip`: the badge's tooltip naming the number's unit (TabController.countTip), only when the tab gives one. */
  tabs: { id: TabId; count: number | null; level?: StatusLevel; languages?: number; tip?: string }[];
}

/**
 * Options and build flags a screen reads at start. `translation` is features.ts TRANSLATION_FEATURES;
 * `options` holds the C-F gear options by key.
 */
export interface ScreenFeatures {
  translation: boolean;
  options: Record<string, boolean>;
  /** The user's language-to-country choices for flags (setting saropaTranslate.flags). */
  flags?: Record<string, string>;
}

/**
 * The C-F gear options (setting keys under saropaTranslate) and their defaults. The one list the
 * screens read; W2-1 builds the gear menus from it. setup.developerFunctions is also on by itself
 * when the open folder is the tool (see ScreenHostDeps.dev).
 */
export const GEAR_OPTIONS: Readonly<Record<string, boolean>> = {
  "setup.developerFunctions": false,
  // On (owner ruling O7): version information only, at most once a day, never a download.
  "setup.onlineModelCheck": true,
  "setup.onlyAttention": false,
  "audit.includeSettingsCheck": true,
  "audit.problemBadge": true,
  "audit.warningsAsProblems": false,
  "run.notifyOnEnd": true,
  "run.confirmWrites": false,
};

/** The inline confirmation bar of a tab (reserved key `confirm` in every tab state; see screenPanel). */
export interface ConfirmView {
  id: string;
  /** The question, naming what changes and the backup kept. */
  text: string;
  /** The card that owns the control that asked: the bar is drawn there, in place of that control. */
  anchor?: string;
  /** The action's own label ("Write 12 Fixes"); never "OK". */
  action: string;
}

// ---- extension to screen ------------------------------------------------------

export type ToScreen =
  | {
    type: "init"; section: SectionId; tabs: { id: TabId; label: string; count: number | null }[]; active: TabId;
    frame: Frame; dev: boolean; features: ScreenFeatures;
    /** Additive to C-B: the merged screen strings (dashboard/strings/*.en.json plus the display language). */
    strings?: Record<string, string>;
    /** Additive to C-B: the VS Code display language, for number and date formats. */
    lang?: string;
    /** Additive to C-B: the sections the user opened (true) or closed (false), by section id. */
    folds?: Record<string, boolean>;
  }
  | { type: "frame"; frame: Frame }
  | { type: "tab"; tab: TabId; state: unknown; version: number }
  | { type: "serviceReply"; id: string | number; ok: boolean; result?: unknown; error?: string }
  | { type: "activate"; tab: TabId }
  /** Open the named section of a tab once ("tab:languages#files"); sent after the tab's state, never replayed. */
  | { type: "section"; tab: TabId; section: string };

// ---- screen to extension ------------------------------------------------------

/** The two services a screen may call while the user types (plural preview, text lookup). */
export const SERVICE_NAMES = ["render", "lookup"] as const;
export type ServiceName = typeof SERVICE_NAMES[number];

/** Where a Pause stops: after the texts already sent ("now"), or once the language under way is finished. */
export type PauseAt = "now" | "language";

export type FromScreen =
  | { type: "ready" }
  | { type: "switchTab"; tab: TabId }
  | { type: "refresh" }
  /** The header's Stop: end the checks of the shown tab that run now. No run id (a check has none); harmless, no confirm. */
  | { type: "stopCheck" }
  | { type: "stop"; runId: string }
  /**
   * The run bar's Pause and Resume (translation runs only; the run service checks the run is one). `at`
   * "language" is Pause After This Language; absent pauses after the texts already sent.
   */
  | { type: "pause"; runId: string; at?: PauseAt }
  /** The run bar's Keep Going: take back a pending Pause After This Language. */
  | { type: "keepGoing"; runId: string }
  | { type: "resume"; runId: string }
  /**
   * `anchor`: the run slot of the clicked control's card, where "nothing opened" is said. `copy`: the same click from
   * the sibling Copy Path button: the file's absolute path goes on the clipboard instead of the file being opened,
   * so every opener has one copy twin and no second token or message type.
   */
  | { type: "openLog"; runId: string; anchor?: string; copy?: true }
  | { type: "openRef"; ref: string; anchor?: string; copy?: true }
  | { type: "op"; tab: TabId; op: string; args: unknown }
  | { type: "confirm"; tab: TabId; confirmId: string }
  | { type: "cancelConfirm"; tab: TabId; confirmId: string }
  | { type: "service"; id: string | number; name: ServiceName; request: unknown }
  /** args: only for saropaTranslate.openScreen (see commandArgs); empty for every other command. */
  | { type: "command"; command: string; args: unknown[]; copy?: true }
  /** Additive to C-B: the user opened or closed a section; the extension keeps the choice. */
  | { type: "fold"; id: string; open: boolean }
  /**
   * Additive to C-B: a script error in the screen itself (window "error" or an unhandled promise rejection), sent so
   * a broken screen leaves an entry in the extension log and the Output channel (errorReport.ts) instead of failing
   * silently. `context` names the caught place (kit.reportError), `stack` is the page's own stack; both are optional text.
   */
  | { type: "clientError"; message: string; source: string; line: number | null; context: string; stack: string };

/**
 * What Is Running (running.ts), a read-only list a screen may open. Not the target of Show It: a model run refused
 * because the background helper translates the same project opens the Translate home, whose run panel lists the
 * helper's job with its controls (UX redesign W7, causes.ts model_busy).
 */
export const SHOW_RUNNING_COMMAND = "saropaTranslate.showRunning";

/** VS Code's folder picker for the tool's own folder (the saropa_translate download), W10: from the home's card. */
export const CHOOSE_TOOL_COMMAND = "saropaTranslate.chooseRepoFolder";

/** The newest log of the project and the tool, in an editor tab (UX redesign W7: on the home's run panel). */
export const OPEN_LAST_LOG_COMMAND = "saropaTranslate.openLastLog";

/** The newest log of a repair run, in an editor tab (Problems' Repairs needed card). */
export const OPEN_LAST_REPAIR_LOG_COMMAND = "saropaTranslate.openLastRepairLog";

/** Save Diagnostics, in every screen's menu: all the tool knows, to a JSON and a Markdown file (diagnosticsDump.ts). */
export const SAVE_DIAGNOSTICS_COMMAND = "saropaTranslate.saveDiagnostics";

/** Copy Path twins of the two "open the newest log" commands: the same log, its path on the clipboard. Host-run only, not in SCREEN_COMMANDS. */
export const COPY_LAST_LOG_COMMAND = "saropaTranslate.copyLastLogPath";
export const COPY_LAST_REPAIR_LOG_COMMAND = "saropaTranslate.copyLastRepairLogPath";

/** The command that copies what an opener command opens; an opener not listed has no copy twin. */
export const COPY_TWIN_COMMANDS: Readonly<Record<string, string>> = {
  [OPEN_LAST_LOG_COMMAND]: COPY_LAST_LOG_COMMAND,
  [OPEN_LAST_REPAIR_LOG_COMMAND]: COPY_LAST_REPAIR_LOG_COMMAND
};

/**
 * VS Code commands a screen may run by name. Only commands that open something or change nothing in
 * the project; anything else a screen wants goes through an op of its tab, which the controller checks.
 */
export const SCREEN_COMMANDS: readonly string[] = [
  "vscode.openFolder",
  "workbench.action.openSettings",
  "saropaTranslate.openScreen",
  "saropaTranslate.refreshScreen",
  // The fix of an out-of-date window (outdated.ts RELOAD_COMMAND): it restarts the window, writes nothing.
  "workbench.action.reloadWindow",
  // Finish's "Open Source Control": VS Code's own Git view, for anything beyond the translation commit.
  "workbench.view.scm",
  // What Is Running: a read-only list; it opens nothing in the project and writes nothing.
  SHOW_RUNNING_COMMAND,
  // W7: the home's run panel offers Open Last Log (moved from the sidebar's "..." menu); it opens a log, writes nothing.
  OPEN_LAST_LOG_COMMAND,
  // Open Last Repair Log on Problems: it opens a log, writes nothing.
  OPEN_LAST_REPAIR_LOG_COMMAND,
  // W10: Choose Tool Folder... on the home's "tool files not found" card (UX redesign 7.2). It writes nothing in the
  // project: VS Code's folder picker, then the extension checks the folder holds the tool and asks before keeping it
  // as the user's tool location (extension.ts chooseRepoFolder). It takes no arguments.
  CHOOSE_TOOL_COMMAND,
  // Show It of a Resume or start refused by this window's translation run: it selects that run's row in the sidebar
  // (where its progress, Pause and Stop are) and writes nothing. It takes no arguments from a screen.
  SHOW_RUN_COMMAND,
  // Save Diagnostics in every screen's menu: it writes two files in the tool's own data folder, nothing in the project.
  SAVE_DIAGNOSTICS_COMMAND,
];

/** The one allowed command that takes arguments: a tab or screen id and an optional focus object. */
export const OPEN_SCREEN_COMMAND = "saropaTranslate.openScreen";
/** Largest focus object accepted, as JSON text; a problem id, a key and a locale fit easily. */
const MAX_COMMAND_ARGS = 2048;

/**
 * The arguments of a command message, or null when they are not acceptable.
 * Integrator fix: the screens' "Open Engine" link sent args that this parser dropped, so the
 * command opened Audit > Overview instead. Only openScreen takes arguments (a target id, then an
 * optional plain object), because the extension checks that target itself; any other command gets
 * none, so a screen can never pass a path or URI to vscode.openFolder or the like.
 */
function commandArgs(command: string, raw: unknown): unknown[] | null {
  if (raw === undefined || raw === null) {
    return [];
  }
  if (command !== OPEN_SCREEN_COMMAND) {
    return null;
  }
  // A single value is the target alone (translate.js sends args: "engines").
  const list = Array.isArray(raw) ? raw : [raw];
  if (list.length > 2 || typeof list[0] !== "string" || (list.length === 2
    && (!list[1] || typeof list[1] !== "object" || Array.isArray(list[1])))) {
    return null;
  }
  // Plain JSON only, and small: the focus is a few ids, never a document.
  let text: string;
  try {
    text = JSON.stringify(list);
  } catch {
    return null;
  }
  if (text.length > MAX_COMMAND_ARGS) {
    return null;
  }
  try {
    return JSON.parse(text) as unknown[];
  } catch (err) {
    // The text was produced by JSON.stringify one line up, so this is unreachable in practice; if it ever happens it is
    // a defect worth a log entry, and the command simply gets no focus (quiet: no card can show it).
    reportError("screen command args copy", err, { what: t("A screen button's focus could not be read."), quiet: true,
      severity: "warning" });
    return null;
  }
}

/** Longest op name or token accepted; a longer one is not something this extension issued. */
const MAX_ID = 64;

/** Longest section id kept; a list group's id can carry a language and a project name. */
const MAX_FOLD_ID = 200;

/** Longest script error message and source kept: enough to find the line, never a page of text in the log. */
export const MAX_CLIENT_ERROR = 500;
/** Longest page stack kept from a clientError. */
export const MAX_CLIENT_STACK = 2000;

/** A screen-sent text cut to the cap and to one line (a log line must not be split by a sent line end). */
function oneLine(value: unknown, most: number): string {
  return (typeof value === "string" ? value : "").replace(/\s+/g, " ").trim().slice(0, most);
}

/** A short identifier string, else null. */
function id(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 && value.length <= MAX_ID ? value : null;
}

/**
 * Check one message from a webview and return it typed, or null for anything malformed. The webview
 * runs page script, so every field is checked here once rather than at each use.
 */
export function parseFromScreen(raw: unknown): FromScreen | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return null;
  }
  const m = raw as Record<string, unknown>;
  switch (m.type) {
    case "ready":
    case "refresh":
    case "stopCheck":
      return { type: m.type };
    case "switchTab":
      return isTabId(m.tab) ? { type: "switchTab", tab: m.tab } : null;
    case "pause": {
      const runId = id(m.runId);
      // Only the one known word is passed on; anything else is the plain Pause.
      return runId ? { type: "pause", runId, ...(m.at === "language" ? { at: "language" as const } : {}) } : null;
    }
    case "stop":
    case "resume":
    case "keepGoing": {
      const runId = id(m.runId);
      return runId ? { type: m.type, runId } : null;
    }
    case "openLog": {
      const runId = id(m.runId);
      const anchor = id(m.anchor);
      // Only the literal true counts as a copy request; anything else is the plain open.
      return runId ? { type: "openLog", runId, ...(anchor ? { anchor } : {}), ...(m.copy === true ? { copy: true as const } : {}) } : null;
    }
    case "openRef": {
      const ref = id(m.ref);
      const anchor = id(m.anchor);
      return ref ? { type: "openRef", ref, ...(anchor ? { anchor } : {}), ...(m.copy === true ? { copy: true as const } : {}) } : null;
    }
    case "op": {
      const op = id(m.op);
      // Op names are code identifiers ("fix", "levels.approve"); anything else is refused.
      return isTabId(m.tab) && op && /^[A-Za-z][A-Za-z0-9_.-]*$/.test(op) ? { type: "op", tab: m.tab, op, args: m.args ?? null } : null;
    }
    case "confirm":
    case "cancelConfirm": {
      const confirmId = id(m.confirmId);
      return isTabId(m.tab) && confirmId ? { type: m.type, tab: m.tab, confirmId } : null;
    }
    case "service": {
      const name = m.name;
      const callId = typeof m.id === "number" && Number.isFinite(m.id) ? m.id : id(m.id);
      // A reply needs an id to go back to, and only the two named services exist.
      if (callId === null || typeof name !== "string" || !(SERVICE_NAMES as readonly string[]).includes(name)) {
        return null;
      }
      return { type: "service", id: callId, name: name as ServiceName, request: m.request ?? null };
    }
    case "command":
    {
      // The allow-list is checked here, so no caller can forget it.
      if (typeof m.command !== "string" || !SCREEN_COMMANDS.includes(m.command)) {
        return null;
      }
      const args = commandArgs(m.command, m.args);
      // `copy`: the Copy Path twin of an opener command (see COPY_TWIN_COMMANDS); only the literal true counts.
      return args ? { type: "command", command: m.command, args, ...(m.copy === true ? { copy: true as const } : {}) } : null;
    }
    case "fold":
      // Only a bounded text id and a real boolean are stored.
      return typeof m.id === "string" && m.id.length > 0 && m.id.length <= MAX_FOLD_ID && typeof m.open === "boolean"
        ? { type: "fold", id: m.id, open: m.open } : null;
    case "clientError": {
      // A report with no message says nothing worth a log line; the rest is cut, never trusted as markup or a path.
      const message = oneLine(m.message, MAX_CLIENT_ERROR);
      if (!message) {
        return null;
      }
      // Only a real, sane line number is kept; anything else is "unknown".
      const line = typeof m.line === "number" && Number.isInteger(m.line) && m.line >= 0 ? m.line : null;
      // The stack keeps its line breaks (the log prints it as a block); it is only cut, never trusted as markup.
      const stack = typeof m.stack === "string" ? m.stack.slice(0, MAX_CLIENT_STACK) : "";
      return { type: "clientError", message, source: oneLine(m.source, MAX_CLIENT_ERROR), line,
        context: oneLine(m.context, MAX_CLIENT_ERROR), stack };
    }
    default:
      return null;
  }
}
