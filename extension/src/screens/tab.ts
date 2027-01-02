/*
 * Contract C-C: one controller per tab. The controller is the extension side of a tab: which checks
 * it shows, which controls it offers, its view model, and what each op does. All translation logic
 * stays in Python behind JSON; a controller only reads check results, starts runs through the run
 * service and shapes the result for the screen.
 *
 * No vscode import: controllers are tested without VS Code.
 */
import { OutdatedWindow } from "../outdated";
import type { ScreenFix } from "../causes";
import { CheckKind, CheckResult, ProjectRef } from "../checks/types";
import type { ProcessInfo } from "../running";
import { JobRow, Translate } from "../types";
import type { Change } from "../git/finishModel";
import type { GitRun } from "../git/gitCli";
import { HelperControl } from "../services/helper";
import { HelperStatus } from "../services/helperMonitor";
import { IdleRunsControl } from "../services/idleRuns";
import { DistributiveOmit, RunInput, RunOutcome, RunWriting, UndoPlan } from "./runService";
import { RunFix, RunState, SectionId, TabId } from "./protocol";
import { StatusLevel } from "./status";

/**
 * One control a tab offers, named by its inventory id (W1-C inventory.ts), so a test can show that
 * every CLI function is reachable from a control (owner first principle R34).
 */
export interface ControlSpec {
  /** Inventory id, for example "levels.approve". */
  fn: string;
  label: string;
  /**
   * What the click does: "auto" runs by itself (a check), "read" opens or shows, "write" changes a
   * file, "delete" removes, "download" fetches, "model" runs a model, "dev" is developer only.
   */
  gate: "auto" | "read" | "write" | "delete" | "download" | "model" | "dev";
}

/** What an inline confirmation asks (style guide 7.3: preview before change). */
export interface ConfirmRequest {
  /** The question, naming what changes and the backup kept ("Write 12 fixes to German? A backup is kept."). */
  text: string;
  /** The action's own label for the confirm button ("Write 12 Fixes"). */
  action: string;
  /**
   * The card that owns the control (its data-anchor on the screen). The host fills it from
   * TabController.anchor when the controller leaves it out, so the bar opens beside the clicked button.
   */
  anchor?: string;
  /** Anything the controller wants back when the click arrives (kept in the extension, never sent). */
  data?: unknown;
  /**
   * Owner ruling: the click on the action's own button IS the go-ahead for a reversible action, so no second
   * "are you sure" card. A direct request asked from an op handler is redeemed by the host at once, as the
   * confirm click, so ctx.clicked is true in confirm() and the owner go-ahead reaches that one child. Never set
   * it for a destructive action (deletes, data loss): those keep their question.
   */
  direct?: boolean;
}

/**
 * How a run that failed because Ollama was not running is offered again (Run Again):
 *   "confirm"  the confirmation that was just clicked starts exactly this run (only the first run of a click);
 *   "never"    it is not offered;
 *   a request  this question starts it, for a later step of a click or a card that asks with its own button.
 */
export type Repeat = "confirm" | "never" | ConfirmRequest;

/**
 * A run as a controller asks for it. Any run that can carry the owner go-ahead must declare `repeat`, so a
 * new model run, or a new step of a multi-step one, does not compile until someone decides what Run Again does.
 */
// Distributed over the run union (RunInput), so a writing run still has to declare its languages.
export type TabRunRequest = DistributiveOmit<RunInput, "ownerGo">
  // keepOffer: a read-only run made while asking a blocked run again (a fresh preview). It leaves the card's
  // Run Again as it is, so cancelling the new question does not lose it.
  & { keepOffer?: boolean }
  & ({ ownerGo: boolean; repeat: Repeat } | { ownerGo?: undefined; repeat?: Repeat });

/** What asking a blocked run again found: "spent" when nothing of it is left, so Run Again goes. */
export type RepeatResult = void | "spent";

/** A job control the helper did not carry out: the plain words and the button that performs the step they name. */
export interface JobFailure {
  text: string;
  fix?: RunFix;
}

/** What another tab can do with Finish: start it with one click (`token`), or show the one under way (`running`). */
export interface FinishOffer { token: string | null; running: boolean }

/** What a controller is given for one call. */
export interface TabContext {
  t: Translate;
  tab: TabId;
  /** The open project, or null with no folder open (never chosen by the user). */
  project: ProjectRef | null;
  /** Developer functions shown (Setup gear option, or the open folder is the tool itself). */
  dev: boolean;
  /** Translation features on (features.ts; owner ruling O2). */
  translation: boolean;
  /** A C-F gear option by key. */
  option(key: string): boolean;
  /** The newest result of a check kind, or null. */
  check<T = unknown>(kind: CheckKind): CheckResult<T> | null;
  /**
   * Set while this window runs an older Saropa Translate than the installed one (outdated.ts): a tab then
   * disables its repair write controls with that reason (the host refuses the run anyway). Optional so test
   * contexts and older hosts may leave it out; null when the window is current.
   */
  outdated?(): OutdatedWindow | null;
  /** Ask for a check to run again (after a write the controller knows changed its data). */
  requestCheck(kind: CheckKind, reason: string): void;
  /**
   * Start a run through the run service. `tab` and `click` are filled in by the host: `click` is true
   * only inside confirm(), so a controller cannot hand on the owner go-ahead without the click.
   * A model run must also say how it is repeated (TabRunRequest.repeat).
   */
  run(request: TabRunRequest): Promise<RunOutcome>;
  /**
   * The languages whose translation files the live runs write now, from every screen (a resumed run and a
   * Translate-tab run too); `all` when a run writes every language. Absent in older hosts and test contexts:
   * the tab then knows of no run.
   */
  writing?(): RunWriting;
  /**
   * True while a click that writes translation files is still under way, between its runs too (one write per
   * row, fixes then retranslation), when `writing` names nothing. Absent like `writing`.
   */
  writingAction?(): boolean;
  /**
   * When this window last saw writing end (a live run, or a multi-write click), in epoch milliseconds, whether
   * or not any screen was drawn then; null when it saw none for this project. Absent like `writing`.
   */
  writeEndedAt?(): number | null;
  /** The background helper's ended jobs it still lists (done, failed, canceled). Absent like `jobs`. */
  endedJobs?(): JobRow[];
  /**
   * True while a model run started now would be refused (UX redesign W6: one model run at a time in the window, none
   * while the background helper translates this project). A tab asks before the work that only leads up to its model
   * run, then starts the run anyway so the refusal and its Show It reach the screen. Absent in older hosts and test
   * contexts: nothing is known to be in the way.
   */
  modelBusy?(): boolean;
  /**
   * UX redesign W7 (the run panel): this tab's screen's newest run (running or ended; the paused one is pausedRun), as
   * the frame shows it. The home uses it for the finished state of a translation or redo, whichever tab started it.
   * Absent in older hosts and test contexts: the tab then knows of no run.
   */
  runState?(): RunState | null;
  /** W7: the screen's paused translation run waiting for Resume, or null. Absent like runState. */
  pausedRun?(): RunState | null;
  /** W7: what Undo This Run of an ended run restores (RunService.undoPlan), or null. Absent like runState. */
  undoPlan?(runId: string): UndoPlan | null;
  /**
   * W7: the background helper's open jobs (queued, running, paused), for the home's "Also running". Absent, or an empty
   * list, when the helper does not answer: nothing is known to run in the background.
   */
  jobs?(): JobRow[];
  /**
   * W7: one job control from the home's "Also running" or Activity (jobs.pause, jobs.resume, jobs.cancel, jobs.run_now,
   * jobs.reorder with `extra.position`, jobs.pause with `extra.after_language`, jobs.resume_line with no job) on one job,
   * through the same path as the status menu (its setup check and the one-model-run rule included). Called only from
   * a click's handler. Absent: the rows show no buttons. Resolves with the failure when the helper refused or could not
   * be reached (the tab says it in its own card, with the fix button); nothing when the control worked or the person
   * left it.
   */
  jobAction?(kind: string, jobId: string, extra?: Record<string, unknown>): Promise<JobFailure | void>;
  /**
   * Activity (plans/history/2026.12/2026.12.13/activity_page_and_queue.md section 3): this window's runs on every screen, running, paused and
   * the newest ended one of each, so one list shows them all. Absent in older hosts and test contexts: none is known.
   */
  allRuns?(): RunState[];
  /** Activity: the log file of one of this window's runs (RunService.logOf), or null. Absent like allRuns. */
  runLog?(runId: string): string | null;
  /** Activity's "Also on this PC": the Saropa processes on this PC, read now. Absent: the fold lists none. */
  processes?(): Promise<ProcessInfo[]>;
  /**
   * Call back once no run is under way on this tab's screen (at once when none is). A read refused because
   * another run was going uses it to try again by itself when that run ends.
   */
  whenIdle?(callback: () => void): void;
  /**
   * Stop a run by the id its onState reported (a card's own Stop button, as the run bar's Stop does). False when no
   * such run is under way. Optional: a test double or an older host offers none.
   */
  stopRun?(runId: string): boolean;
  /**
   * Put a stopped multi-step action's summary on its stopped run's bar, in place of "Stopped." (steps.ts calls
   * it; a tab does not). Absent in older hosts and test contexts: the bar keeps its own words.
   */
  stopNote?(runId: string, note: string): void;
  /**
   * Show the inline confirmation bar and return its id. The click arrives as confirm(id); Cancel
   * clears it. Only one confirmation per tab is open at a time; a new one replaces the old.
   */
  askConfirm(request: ConfirmRequest): string;
  /** The data passed to askConfirm (or oneClick) for this id, inside confirm(); null elsewhere. */
  confirmData(): unknown;
  /**
   * The card (data-anchor) of the control being handled: what TabController.anchor named for the click,
   * or the anchor the open confirmation carried. A tab that keeps its own result line stores it with
   * the line, so the line is drawn in that card too. Null or absent: no card.
   */
  anchor?: string | null;
  /**
   * The standing token of a one-click button (screens/confirm.ts OneClickStore): the screen sends it
   * back as a confirm from a real click, and the controller's confirm() runs with ctx.clicked true and
   * `data` as confirmData(). For an action the owner ruled one click (Allow Changes and its undo).
   * Optional so test contexts and older hosts may leave it out; without it the button is not offered.
   */
  oneClick?(key: string, data: unknown): string;
  /**
   * Finish of the open project, for a tab other than Status: the same flow and saved state, never a second one
   * (status.ts finishOffer). The token is Status's own, so its click is sent for that tab. Absent like oneClick.
   */
  finishOffer?(): FinishOffer | null;
  /**
   * What the screen shows about a one-click action besides its token: `busy` while its click is being
   * acted on (the button waits), `stale` after a click arrived with a token that no longer acts (the
   * tab says nothing changed, so the click is never without a visible outcome). Optional like oneClick.
   */
  oneClickStatus?(key: string): { busy: boolean; stale: boolean };
  /** Why the last click on an in-place fix (Start Ollama) started nothing; undefined when there is nothing to say. */
  fixNote?(key: string): string | undefined;
  /**
   * The Run Again button of a card's blocked run (screens/runAgain.ts), once Ollama answers again; no
   * anchor: the tab's newest. Undefined while it is not offered (or its question is already open).
   */
  runAgain?(anchor?: string): ScreenFix | undefined;
  /** True only inside confirm(): this call came from the user's click on the confirm button. */
  readonly clicked: boolean;
  /** A token for a file the screen may ask to open (openRef); the screen never sees the path. */
  ref(file: string, line?: number): string;
  /** Send this tab's state again (the controller's data changed outside a check). */
  refresh(): void;
  /** State the controller keeps across calls and while the screen is closed. Cleared on project change. */
  memory: Record<string, unknown>;
  /**
   * Additive to C-C (W2-2): open another tab, on any screen, handing it a focus (a filter such as
   * {locale: "de"} or {severity: "broken"}). Overview's links (Fix Broken Texts, Show Problems, Review
   * Waiting Texts) need it: a screen cannot switch to a tab of another screen, and a plain switch
   * cannot say what to filter. Optional so test contexts and older hosts may leave it out.
   */
  open?(tab: TabId, focus?: unknown): void;
  /**
   * Additive to C-C (W2-2): the newest focus another tab handed to this tab, with a sequence number
   * that grows with every hand-over, so the receiving controller applies each one once. Null when none.
   */
  focus?(): { seq: number; value: unknown } | null;
  /**
   * Additive to C-C (W2-2): VS Code's own file picker, opened only from a click whose label says it
   * picks a file (style guide 2.5). Resolves to the chosen absolute path, or null when cancelled or
   * when the host has no picker.
   */
  pickFile?(request: PickFileRequest): Promise<string | null>;
  /**
   * Save the tool's data folder setting (`dataPath`); null clears it so the default applies again. Resolves false when
   * the setting could not be saved. Absent in tests and older hosts: the row then says the setting cannot be changed here.
   */
  setDataFolder?(folder: string | null): Promise<boolean>;
  /**
   * Additive: show a folder in the system file manager (VS Code's revealFileInOS), from a click whose label says so
   * (Open Folder on an Ollama model folder row). Resolves true when the request was handed to the system, false when
   * it failed. Optional so test contexts and older hosts may leave it out; the tab then draws no Open Folder button.
   */
  revealFolder?(path: string): Promise<boolean>;
  /**
   * Additive: put text on the clipboard (Copy Path beside an Open Folder button). Resolves true when it was copied, false
   * when the clipboard refused. Optional like revealFolder: a host or test without one leaves the Copy Path button out.
   */
  copyText?(text: string): Promise<boolean>;
  /**
   * Additive: tell the host a file was just written for the person (Engine tab, Export Settings), so it raises a toast
   * with the file's path and two buttons, Copy Path and Copy JSON. Fire and forget: never blocks the click, and the tab
   * already says the same in its own card. Optional so test contexts and older hosts may leave it out.
   */
  exportedFile?(file: string): void;
  /**
   * Additive (UI plan 4.3b, Setup > Projects): open a project's folder in a new VS Code window, from a click on
   * its Open button, so its granular settings are set inside that project. Resolves false when VS Code refused.
   * Optional so test contexts and older hosts may leave it out; the page then draws no Open button.
   */
  openProject?(path: string): Promise<boolean>;
  /**
   * Starts and stops the background helper (`daemon serve`; services/helper.ts). Optional so test contexts
   * and older hosts may leave it out; Settings then draws the helper's state with no Stop button.
   */
  helper?: HelperControl;
  /**
   * Whether the helper runs now, from the status poll (services/helperMonitor.ts): the one source the screens
   * read. Optional like `helper`; without it the state reads as still being checked.
   */
  helperStatus?: HelperStatus;
  /**
   * "Translate when the PC is idle" (services/idleRuns.ts): its state and the Check Again fix, for the Settings
   * tab. Optional so test contexts and older hosts may leave it out; the tab then draws no idle-runs card.
   */
  idleRuns?: IdleRunsControl;
  /**
   * Small values a tab keeps across panel reloads and restarts (the host backs it with VS Code's global state, the
   * store that already keeps the section folds). Plain JSON only; setting a key to undefined removes it. Optional so
   * test contexts and older hosts may leave it out: the tab then keeps its value in memory only, as before.
   */
  kept?: KeptStore;
  /** One line for the extension's own log (a failed action and why). Absent in tests that ignore it. */
  log?(line: string): void;
  /**
   * Additive (owner: "when translations fail there's nothing for me to inspect"): every reports folder that may hold
   * run logs, newest layout first (logFile.logFolders: the project's when writable, the tool's data folder, the tool's
   * old one). The Logs tab lists them. Optional so test contexts and older hosts may leave it out: the tab then lists none.
   */
  logFolders?(): string[];
  /**
   * Additive (Activity's "Logs and settings files"): the tool's data folder, which holds the all-projects files and the
   * helper's logs, and older data folders that may still hold logs. Optional: without it the section is not drawn.
   */
  logPlaces?(): { data: string; legacy: readonly string[] };
  /**
   * Additive: the tool's other log files (the helper's .jsonl records, errors.log, model server logs, benchmark run
   * results; logFile.findOtherLogs), for the Logs tab. Optional: test contexts and older hosts list run logs only.
   */
  otherLogs?(): string[];
  /**
   * Additive: put one line, with an optional fix button, on the run bar in the card of the control being handled
   * (RunService.report), for a click that started nothing and whose redraw alone would not say why (no silent clicks).
   * Optional so test contexts and older hosts may leave it out: the tab then only redraws.
   */
  notice?(line: string, fix?: RunFix): void;
  /**
   * Additive (settings UI plan step 6, owner ruling O-S1): the value in use of one of this extension's
   * VS Code settings, by key without "saropaTranslate." (the package.json default when nothing is
   * saved). Optional so test contexts and older hosts may leave it out; Setup > Settings then shows
   * those settings as values only, never a control that could not save.
   */
  setting?(key: string): unknown;
  /**
   * Additive (step 6): save one of this extension's VS Code settings into the user's VS Code settings
   * (Global), the same store the gear menus write, so both always show one value. Undefined removes the
   * saved value so the default applies again. Rejects when VS Code refuses the key or the value.
   */
  updateSetting?(key: string, value: unknown): Promise<void>;
  /**
   * Additive (UI plan 9.1, Translate > Finish): the project's Git. `run` runs the git program VS Code's Git
   * extension uses; `openChange` opens VS Code's own diff of one file against HEAD. Optional so test contexts
   * and older hosts may leave it out: Finish then says Git is not available instead of drawing dead buttons.
   */
  git?: FinishGit;
}

/** The Git a tab may use (TabContext.git); extension.ts backs it with VS Code's Git extension. */
export interface FinishGit {
  run: GitRun;
  /** Open VS Code's diff of one project file against HEAD (a new file opens as it is); false when it could not. */
  openChange(file: string, change: Change): Promise<boolean>;
}

/** The shape of VS Code's Memento that a tab needs, without importing vscode (TabContext.kept). */
export interface KeptStore {
  /** The saved value of a key, or undefined when none. */
  get(key: string): unknown;
  /** Save a value; undefined removes the key. */
  set(key: string, value: unknown): void;
}

/** What the file picker shows (TabContext.pickFile). */
export interface PickFileRequest {
  /** The picker's title ("Choose the English translation file"). */
  title: string;
  /** The button label inside the picker ("Use This File"). */
  action: string;
  /** Allowed extensions by group name ({"Translation files": ["arb", "json"]}). */
  filters?: Record<string, string[]>;
  /** The folder the picker opens in (the project). */
  folder?: string;
  /**
   * Pick a folder instead of a file (settings UI plan step 6: the tool and data folders). The button
   * that opens it says "Choose Folder…", so the picker is what the label promised.
   */
  folders?: boolean;
}

/**
 * The view model of a stub tab (W1-A). Wave 2 replaces each stub with the real tab; until then the
 * tab shows "not checked yet", "checked" or "failed" from its first check kind, and the prerequisite
 * result so the screen can show the plan 4.2 card instead of spinners.
 */
export interface StubState {
  /** A recheck under way is shown by the frame (rechecking), not here. */
  status: "not_checked" | "checked" | "failed" | "not_available";
  checkedAt: string | null;
  /** The prerequisite state ("ok", "no_python", ...), or null before the first prerequisite check. */
  prereq: string | null;
  /** The failure line of the first check, when it failed. */
  error: string | null;
}

/** The stub state of a tab from its check results. */
export function stubState(ctx: TabContext, checks: readonly CheckKind[]): StubState {
  const pre = ctx.check<{ state: string }>("prereq");
  const prereq = pre?.ok && pre.data ? pre.data.state : null;
  const kind = checks.find((k) => k !== "prereq");
  const result = kind ? ctx.check(kind) : pre;
  // A missing prerequisite wins: nothing else can run until it is fixed.
  if (prereq && prereq !== "ok") {
    return { status: "not_available", checkedAt: pre!.at, prereq, error: null };
  }
  if (!result) {
    return { status: "not_checked", checkedAt: null, prereq, error: null };
  }
  return result.ok ? { status: "checked", checkedAt: result.at, prereq, error: null }
    : { status: "failed", checkedAt: result.lastGood?.at || null, prereq, error: result.error?.line || null };
}

/**
 * A stub controller: declares its section and checks, offers no controls, and answers every op by
 * sending its state again (so a click still gets a visible outcome).
 */
export function stubTab(id: TabId, section: SectionId, checks: CheckKind[]): TabController {
  return {
    id, section, checks, controls: [],
    state: (ctx) => stubState(ctx, checks),
    count: () => null,
    handle: async (_op, _args, ctx) => ctx.refresh(),
  };
}

/**
 * What stands between a tab and its main act, for the sidebar (W4). `ready`: nothing blocks, so the row offers the
 * play icon. `step`: the first unmet step's id while something blocks; null while nothing is known to block.
 */
export interface TabGate {
  ready: boolean;
  step: string | null;
}

/** One tab's controller (contract C-C). */
export interface TabController {
  id: TabId;
  section: SectionId;
  /** The check kinds the tab shows; each is rechecked when the tab opens and its result is stale. */
  checks: CheckKind[];
  /**
   * The check whose time the header's "Checked {time}" shows, when it is not the first of `checks` after
   * the prerequisite check: the one behind the numbers the tab headlines. A function, because the answer can
   * depend on the project (one with nothing to translate has no such numbers). The header is the only place a
   * tab's check time shows, so this must name the right check.
   */
  freshness?(ctx: TabContext): CheckKind;
  /**
   * Check kinds the tab shows but does not run on opening: the controller asks for one when the user
   * picks the view that needs it. Their results and progress redraw the tab like `checks`.
   */
  watches?: CheckKind[];
  /** Every control the tab offers (the inventory union test reads these). */
  controls: ControlSpec[];
  /** The tab's whole view model, as plain JSON. The host adds the reserved key `confirm`. */
  state(ctx: TabContext): unknown;
  /** The number shown beside the tab name, or null for none. */
  count(ctx: TabContext): number | null;
  /** The status of that number (green, yellow or red); without it a number shows as attention. */
  level?(ctx: TabContext): StatusLevel | null;
  /**
   * How many languages that number spans, for the sidebar tooltip "{n} texts to translate in {k}
   * languages" (UI plan 4.1). Only Translate gives one; null when not known.
   */
  countLanguages?(ctx: TabContext): number | null;
  /**
   * The tab badge's tooltip, naming the number's unit ("110 broken texts"; plan 4.7b: two badges in different units
   * read as two counts of one thing). Null or absent: the tooltip is the status word alone, as before.
   */
  countTip?(ctx: TabContext): string | null;
  /**
   * W4 (UX redesign 7.1): whether the tab's main act could start now, for the sidebar row. Only Translate gives
   * one: `ready` puts the play icon on its row; `step` names the first blocked step (BlockStep id), which the row
   * says in a few words. Null or absent: the row shows its count only.
   */
  gate?(ctx: TabContext): TabGate | null;
  /** One op from the screen. Must leave a visible outcome (a run, a state change or a confirm bar). */
  handle(op: string, args: unknown, ctx: TabContext): Promise<void>;
  /**
   * The card that owns an op's control (the data-anchor its run bar, error and confirmation render
   * in). Null or absent: the bar stays in the screen header. Pure and cheap: called on every click.
   */
  anchor?(op: string, args: unknown, ctx: TabContext): string | null;
  /** The click on this tab's confirm bar, already checked by the host to be the one it issued. */
  confirm?(confirmId: string, ctx: TabContext): Promise<void>;
  /**
   * A one-click button's token no longer acts (used, or the action changed): say in that card that nothing ran.
   * `key` is the button's one-click key. ctx is not a click. Absent: the tab is only sent again.
   */
  stale?(key: string, ctx: TabContext): void;
  /**
   * Ask a blocked run's confirmation again (Run Again), for a tab that keeps state beside the question or
   * whose run may have done part of its work. Absent: the host asks it as it was. ctx is not a click.
   * `blocked.failedAt` is when the blocked run ended.
   */
  repeat?(request: ConfirmRequest, ctx: TabContext, blocked: { failedAt: string }): RepeatResult | Promise<RepeatResult>;
  /**
   * The tab was opened to show one item: the openScreen command's second argument, for example a
   * hover's {problemId, key, locale} for Problems. Untrusted shape: the controller checks it, keeps
   * what it needs in ctx.memory and the host redraws the tab.
   */
  focus?(focus: unknown, ctx: TabContext): void;
}
