/*
 * Setup > Settings (plan 7.3): the tool's shared settings with real controls that save on first use,
 * their change history, this PC and its setup list with fixes, the drive speed test, and (developer
 * only) the background helper, the checked projects with write approval, and the tool's own build.
 *
 * Layout (settings UI plan steps 4 and 5): the groups of the tool's settings catalog, each with its
 * rows, status and override marks; each row carries its catalog label and (i) text.
 *
 * Rules:
 *   - the screen is untrusted: every value is checked here, and folders and list values are chosen by
 *     position in a list this file offered, never by a value or path the screen sends;
 *   - every setting saves on its first interaction (a switch, a pick list, a chosen folder, a chip, a
 *     time) and says the outcome (saving, Saved, or the tool's real error) beside the control; there
 *     is no draft and no Save Changes. A switch that widens what the tool may do asks inline first;
 *   - a fix, an approval, a removal of approval and the install file ask inline first; that click is
 *     the owner's typed "yes" (owner ruling O1);
 *   - a fix asks, runs and reports in its own setup row, so nothing happens off screen;
 *   - the settings part and the PC part come from two checks and never replace each other.
 *
 * No vscode import.
 */
import { causeCard, thrownReason } from "../../causes";
import * as nodePath from "path";

import { EnginesData } from "../../checks/kinds/engines";
import { PcData, SetupItemData } from "../../checks/kinds/pc";
import { CatalogGroup, CatalogRow, EnvironmentOverride, HistoryRecord, SettingsData } from "../../checks/kinds/settings";
import { CheckKind, CheckResult, PrereqData } from "../../checks/types";
import { fileName } from "../../paths";
import { ollamaUpSince } from "../ollamaStart";
import { approvalKey, approvalStaleFor, approvalStaleLine, changeApproval, oneClickExtras } from "../approval";
import { GEAR_OPTIONS } from "../protocol";
import { HelperView, helperRestart, helperStop, helperView } from "./helperClick";
import { RunOutcome } from "../runService";
import { setupLevel, StatusLevel } from "../status";
import { ControlSpec, TabContext, TabController } from "../tab";
import { stepped } from "../steps";
import { encodeProject, pinLog } from "../../pathLinks";
import { BACKUPS_ROW, CleanupView, cleanBackups, cleanupView } from "./settingsBackups";

/**
 * Languages offered for "all projects" besides those already chosen. A synced literal of
 * hub.locale_tags.TARGET_LOCALES (TypeScript cannot import Python; hub/tests/test_locale_list_sync.py
 * fails on drift), so the region varieties WS27 added (pt-PT, es-419, es-ES, es-MX, fr-CA, fr-FR,
 * zh-CN, zh-HK) are offered here in the same order.
 */
export const COMMON_LANGUAGES = ["ar", "bg", "bn", "ca", "cs", "da", "de", "el", "es", "es-419", "es-ES", "es-MX", "et",
  "fa", "fi", "fil", "fr", "fr-CA", "fr-FR", "he", "hi", "hr", "hu", "id", "it", "ja", "ko", "lt", "lv", "ms", "nb", "nl",
  "pl", "pt", "pt-BR", "pt-PT", "ro", "ru", "sk", "sl", "sr", "sv", "sw", "ta", "th", "tr", "uk", "ur", "vi", "zh",
  "zh-CN", "zh-HK", "zh-TW"];

export const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
/** The overnight window offered when the user first turns it on (the helper's own default). */
export const DEFAULT_WINDOW = { start: "23:30", stop_by: "06:30", days: DAYS };
const ROLES = ["models", "cache", "tm"] as const;
type Role = typeof ROLES[number];
/** Newest changes listed; the file keeps them all. */
const MAX_HISTORY = 50;
/** Details that mean "out of date": those rows get a Re-check button (owner ruling). */
const OUT_OF_DATE = new Set(["setup.python.old", "setup.update.available"]);
/** The setup detail of "no model selected yet" (hub/setup/checks.py): fixed by a choice on Setup > Engine. */
const CHOOSE_MODEL_DETAIL = "setup.models.none_selected";
/** The setup item that says whether the Ollama server answers (hub/setup/tools.py). */
const OLLAMA_RUNNING_ID = "ollama.running";
/** Fix kinds that download or start something, so the click hands on the owner go-ahead. */
// Restart Ollama starts the server again, so it takes the same go-ahead as Start Ollama.
const NEEDS_GO = new Set(["download_model", "start_ollama", "run_installer", "restart_ollama"]);
/** The fix kind that quits the running Ollama and starts it again (hub/setup/restart.py). */
const RESTART_FIX = "restart_ollama";
/** The fix kind of a missing folder; two or more of them can be created with one confirmation. */
const FOLDER_FIX = "create_folder";
/** The merged "app and server disagree on the model folder" item (hub/setup/checks.py): its fix button is Set Model Folder. */
const STORE_CONFLICT_ID = "ollama.store_conflict";
/**
 * The fix kind that points the old Ollama app's settings.json (modelLocation) at the store in use, after a backup
 * (hub/setup/items.py UPDATE_LEGACY_SETTINGS). Its button names that act, not "Set Model Folder" (no variable is written).
 */
const LEGACY_SETTINGS_FIX = "update_legacy_settings";
/** The neutral setup note "using the automatic pick" (hub/setup/checks.py) and the fix kind of its Make Default button. */
const AUTOMATIC_MODEL_ID = "models.automatic";
const MAKE_DEFAULT_FIX = "make_default";
/** The tool's exit code for a refusal it explains in one plain sentence (hub/cli/_common.py USAGE). */
const USAGE_EXIT = 2;
/** Where the "create all" confirmation sits (not a setup item id, which never holds a space). */
const ALL_FOLDERS = "all folders";
const BUILD_MODES = ["full", "check", "test", "package", "screens"];

/** Every control of the tab, by inventory id (owner rule R34). */
// W11: this list is PC Settings' (machine-wide). The helper's and the project's controls moved to HELPER_CONTROLS and
// PROJECT_CONTROLS below; the all-projects developer list (projects.list) moved to the Projects tab.
const controls: ControlSpec[] = [
  { fn: "settings.show", label: "Settings", gate: "auto" },
  // The same command from every other control (pick lists, chips, times, folders): each saves on first use.
  { fn: "settings.set", label: "Setting change", gate: "write" },
  // The same command from each on/off row's switch, saved on one click (settings UI plan 4.7 item 4).
  { fn: "settings.set", label: "Setting switch", gate: "write" },
  // The same command from Folders: Add Folder… and Remove save the protected folder list at once (O-S5).
  { fn: "settings.set", label: "Add Folder…", gate: "write" },
  { fn: "settings.set", label: "Remove", gate: "write" },
  // The backups row's Clean Up Old Backups button: the pass that also runs after each backup, started by hand.
  { fn: "backups", label: "Clean Up Old Backups", gate: "write" },
  // UI plan 9.7: the busy preset list (Pause sooner, Recommended, Pause later) saves one word at once.
  { fn: "settings.pause_preset", label: "Pause when the PC is busy", gate: "write" },
  { fn: "settings.history", label: "Change History", gate: "auto" },
  { fn: "pc_profile.check", label: "This PC", gate: "auto" },
  { fn: "pc_profile.write", label: "This PC", gate: "auto" },
  { fn: "pc_profile.live", label: "This PC", gate: "auto" },
  { fn: "setup.check", label: "Setup Check", gate: "auto" },
  { fn: "setup.fix", label: "Fix", gate: "write" },
  // The "using the automatic pick" note's button and its Undo: the Engine tab's make-default and go-back.
  { fn: "engines.make_default", label: "Make Default", gate: "write" },
  { fn: "engines.go_back", label: "Undo", gate: "write" },
  // The same command as Fix, once per missing folder.
  { fn: "setup.fix", label: "Create All Missing Folders", gate: "write" },
  // Re-check of an unconfirmed restart (recheckFolder): a read of Ollama's log, so the gate is read.
  { fn: "setup.verify", label: "Re-check", gate: "read" },
  { fn: "profile_storage.measure", label: "Test Drive Speed", gate: "write" },
  { fn: "daemon.status", label: "Background Helper", gate: "dev" },
  { fn: "daemon.signals", label: "Power and Graphics Signals", gate: "dev" },
  { fn: "build.full", label: "Check and Test", gate: "dev" },
  { fn: "build.check", label: "Check Only", gate: "dev" },
  { fn: "build.test", label: "Test Only", gate: "dev" },
  { fn: "build.package", label: "Make Install File", gate: "dev" },
  { fn: "build.screens", label: "Capture Screens", gate: "dev" },
  // The release script's dry run: every check, the tests and a package; nothing is pushed or uploaded.
  // The real release stays in a terminal (it asks about sign-ins and needs a person at the console).
  { fn: "publish.dry_run", label: "Preview Release", gate: "dev" },
];

/**
 * W11: the Background Helper tab's controls (the idle switch's saves, its Try Again and the Stop buttons). They left
 * Settings with the card that draws them.
 */
const HELPER_CONTROLS: ControlSpec[] = [
  // The idle switch and the overnight window save through the same command as every settings row.
  { fn: "settings.set", label: "Setting switch", gate: "write" },
  // Shown only when "Translate when the PC is idle" could not get its helper: starts or restarts it.
  { fn: "daemon.serve", label: "Try Again", gate: "write" },
  // Background and idle runs (UI plan 4.3 section 2): stop this window's helper while the idle switch is off.
  { fn: "daemon.serve", label: "Stop Background Helper", gate: "write" },
  // The same button for a helper started elsewhere, which is stuck or running with the idle switch off.
  { fn: "daemon.stop", label: "Stop Background Helper", gate: "write" },
];

/** W11: the Project Settings tab's controls: the open project's assistant picks and the Allow Changes fix. */
const PROJECT_CONTROLS: ControlSpec[] = [
  // The open project's assistant choices (C8-C11, plan step 8), scope project:NAME.
  { fn: "settings.set", label: "What assistants may do in this project", gate: "write" },
  // Allow Changes for the open project: only as the fix of the assistant picks it blocks. Taking it back is the switch
  // on Setup > Languages (UI plan 4.3, item 6b).
  { fn: "projects.approve", label: "Allow Changes (this project)", gate: "write" },
];

/** One clicked value kept on screen: `saved` flips once the write succeeded; `at` is the check time at the click. */
interface HeldValue {
  value: unknown;
  saved: boolean;
  at: string | null;
}

/** What the tab keeps between calls (TabContext.memory). */
interface Memory {
  /**
   * Values just chosen, by setting path (a dotted tool path or a full VS Code name). Every control saves on
   * its first interaction, so there is no unsaved draft; this only keeps the clicked value on screen while
   * the save runs and, for a tool setting, until a newer settings check re-reads the file. Without it the
   * control jumped back to the old value when "Saving" ended, which read as a lost click.
   */
  held?: Record<string, HeldValue>;
  /** The last drive test report (profile_storage --json). */
  speed?: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  /** A line about the last click that the run bar cannot show (a refused or failed save). */
  notice?: string | null;
  /**
   * The log of the failed save the notice reports. Kept with the notice's own words, so a later notice (which
   * replaces the words) never shows an old save's log.
   */
  noticeLog?: { notice: string; ref: string } | null;
  /**
   * The open project's own Allow Changes (the "This project" section). `refusal`:
   * the tool's reason for the last refused click, drawn under that button. `note`: a click that changed
   * nothing (an outdated or token-less click), said beside the button so no click looks dead.
   * `override`: the state a successful click wrote, shown at once until the settings check it was made
   * against is replaced by a newer one (UI guide 7.12: the screen takes the new state when the write succeeds).
   */
  openApproval?: { refusal?: { line: string; ref: string | null } | null; note?: string | null;
    override?: { name: string; allowed: boolean; basis: unknown } | null };
  /** Which section asked the open confirmation, so the bar appears there. */
  confirmAt?: string;
  /** The setup item the open confirmation is about, so the bar appears in its row. */
  confirmItem?: string | null;
  /** The last Stop Background Helper click did not stop it. */
  stopFailed?: boolean;
  /** The first Restart Background Helper press found a job running: the next press restarts anyway. */
  restartWarned?: boolean;
  /** The setup item whose fix is running now. */
  fixing?: string | null;
  /** How the last fix ended, shown in the item's row (at the top of the list once the item is gone). */
  fixResult?: FixLine | null;
  /** "Create all" progress: the folder being created now, of how many. */
  folderRun?: { done: number; total: number } | null;
  /** How each folder of the last "create all" ended. */
  folderResults?: FixLine[] | null;
  /** Stop was clicked during "create all": no further folder is started. */
  stopFolders?: boolean;
  /** Each one-click toggle's last save, by catalog row id, shown in that row (plan 4.7 item 4). */
  toggles?: Record<string, ToggleLine>;
}

/**
 * How a one-click toggle's save went: saving while the command runs, then saved or refused with the
 * tool's own reason and its log. Kept per row so the outcome stands beside the switch that was clicked.
 */
interface ToggleLine {
  phase: "saving" | "saved" | "refused";
  /** The value being saved or saved, so the switch shows the clicked state while the check catches up. */
  value: unknown;
  level: StatusLevel;
  line: string | null;
  logRef: string | null;
  /** The time of the settings check on screen at the click; the saved value stands until a newer one arrives. */
  at?: string | null;
}

/** One fix's outcome line: its item, status, plain words and the log to open. */
interface FixLine {
  id: string;
  /** "neutral" is a plain fact that is not a warning (the restart's "could not confirm the folder yet"). */
  level: StatusLevel | "neutral";
  line: string;
  logRef: string | null;
  /**
   * Set on the restart's neutral "could not confirm yet" line: the Re-check reads Ollama's log again with
   * these (the folder the restart meant to apply, and the id of the old server start).
   */
  recheck?: { folder: string | null; since: string | null };
  /** The setup check this line was written against; a newer one makes it out of date. */
  until?: string | null;
  /**
   * Set on the line of a saved default (Make Default): the line then carries Undo, which restores the choice the
   * save replaced (`engines go-back`). A reversible action runs on its click and offers Undo, never a confirmation.
   */
  undo?: true;
  /** With `undo`: the tag Make Default stored; Undo names it so a later change of the default is not overwritten. */
  madeTag?: string;
}

/** What a confirm click does. */
// `open`: the click came from the "This project" section (the open project's own button, for everyone);
// without it the click came from the developer list of every project.
type Pending = { op: "fix"; id: string } | { op: "fixFolders"; folders: { id: string; changes: string }[] } | { op: "approve"; name: string; open: true } | { op: "package" } | { op: "screens" } | { op: "release" }
  | { op: "speed"; folders: string[] }
  // A confirm-marked toggle (a change that widens what the tool may do): saved only from its confirm click.
  | { op: "toggle"; id: string; value: unknown }
  // A confirm-marked VS Code setting (the tool data folder, resuming automatic actions; plan step 6):
  // saved into VS Code's settings only from its confirm click.
  | { op: "vscode"; id: string; value: unknown }
  // A confirm-marked choice for the open project (C9-C11, assistants on their own): saved only from its
  // confirm click, into the project it was asked for.
  | { op: "project"; id: string; name: string; value: unknown };

const memoryOf = (ctx: TabContext): Memory => ctx.memory as Memory;

/** The data to show for a check: this run's, else the last good one. */
function shown<T>(result: CheckResult<T> | null): T | null {
  return result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null;
}

/** The catalog rows of the newest settings the tool sent; none before the first check. */
function catalogRowsOf(ctx: TabContext): CatalogRow[] {
  return shown(ctx.check<SettingsData>("settings"))?.view.catalog?.rows || [];
}

/** Whether a part is loading, failed or ready, with the failure line and the log to open. */
function part(ctx: TabContext, kind: CheckKind, line: string) {
  const result = ctx.check(kind);
  if (!result) {
    return { phase: "loading" as const };
  }
  if (result.ok) {
    return { phase: "ready" as const, checkedAt: result.at };
  }
  const log = result.error?.log;
  return { phase: "failed" as const, line, log: log || null, logRef: log ? ctx.ref(log) : null, lastGood: result.lastGood?.at || null,
    cause: causeCard(ctx, result.error?.cause) };
}

/** A value for comparing: unset, null and missing are the same thing. */
const same = (a: unknown, b: unknown): boolean => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

/** The saved value at a dotted "shared." path. */
function savedAt(data: SettingsData, path: string): unknown {
  let node: unknown = data.view;
  for (const step of path.split(".")) {
    node = node && typeof node === "object" ? (node as Record<string, unknown>)[step] : undefined;
  }
  return node ?? null;
}

/** Prefix of every VS Code setting name in the catalog; the rest is the key VS Code reads it by. */
const VSCODE_PREFIX = "saropaTranslate.";

/** The VS Code setting key of a catalog row ("toast.batchMinutes"), or null for a row of another store. */
function vscodeKey(row: CatalogRow): string | null {
  return row.store === "vscode" && row.path.startsWith(VSCODE_PREFIX) ? row.path.slice(VSCODE_PREFIX.length) : null;
}

/**
 * The value in use of a VS Code setting by its full name (settings UI plan step 6). A host that reads
 * VS Code's settings gives every value, defaults included; an older host or a test context only knows
 * the gear options, and anything else is undefined (shown without a guess).
 */
function vscodeValue(ctx: TabContext, path: string): unknown {
  const key = path.slice(VSCODE_PREFIX.length);
  if (ctx.setting) {
    const value = ctx.setting(key);
    // Unset with no default reads as null, the same "nothing" the tool's rows use.
    return value === undefined ? null : value;
  }
  return key in GEAR_OPTIONS ? ctx.option(key) : undefined;
}

/**
 * Whether this tab may change a VS Code row itself (owner ruling O-S1): the host can read and write
 * VS Code's settings, the row is not read only, and a developer row needs developer functions. Without
 * the host's two functions the row stays a value with "Open VS Code Settings", never a dead control.
 */
function vscodeEditable(ctx: TabContext, row: CatalogRow): boolean {
  return !!vscodeKey(row) && !!ctx.setting && !!ctx.updateSetting && !row.read_only && (!row.developer || ctx.dev);
}

/**
 * The write key of a row: the `settings set` path for the tool's shared settings, the full VS Code
 * name for a VS Code row (always "saropaTranslate.", so the two can never collide), else null.
 */
function settingPath(row: CatalogRow): string | null {
  if (row.set_scope === "shared" && row.set_path) {
    return row.set_path;
  }
  return vscodeKey(row) ? row.path : null;
}

/** The saved value behind a write key: VS Code's own settings, or the tool's shared settings. */
function savedValue(ctx: TabContext, data: SettingsData, path: string): unknown {
  return path.startsWith(VSCODE_PREFIX) ? vscodeValue(ctx, path) : savedAt(data, path);
}

/**
 * The value the controls show: the one just clicked while its save runs, and (tool settings only) after it
 * succeeded until a newer settings check arrives; otherwise the saved value. A VS Code setting is read
 * live, so once written it needs no hold (and a hold would hide a later change made in VS Code itself).
 */
function current(ctx: TabContext, data: SettingsData, path: string): unknown {
  const held = (memoryOf(ctx).held || {})[path];
  if (held && (!held.saved || (!path.startsWith(VSCODE_PREFIX) && held.at === (ctx.check<SettingsData>("settings")?.at ?? null)))) {
    return held.value;
  }
  return savedValue(ctx, data, path);
}

/** A string list, whatever the file held. */
const list = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);

/** A positive number, else null. */
const positive = (value: unknown): number | null => (typeof value === "number" && value > 0 ? value : null);

/** Pick-list numbers: the standard ones plus the current one when it is unusual. */
function numbers(standard: number[], value: number | null): number[] {
  return [...new Set(value ? [...standard, value] : standard)].sort((a, b) => a - b);
}

/** The folders that can be offered for a role, from what the tool found; never typed. */
export function folderChoices(role: Role, data: SettingsData, pc: PcData | null, memory: Memory): string[] {
  const found: unknown[] = [savedAt(data, `shared.storage.${role}`)];
  if (role === "models") {
    for (const store of pc?.profile.model_store?.stores || []) {
      found.push(store.path);
    }
  }
  // The drive test recommends one folder for engines and one for working files.
  if (role !== "tm") {
    found.push(memory.speed?.recommendation?.[role === "models" ? "engines" : "cache"]?.folder);
  }
  return [...new Set(found.filter((f): f is string => typeof f === "string" && f.length > 0))];
}

/** The folders the drive test measures: every folder any role could use. */
export function testFolders(data: SettingsData, pc: PcData | null, memory: Memory): string[] {
  return [...new Set(ROLES.flatMap((role) => folderChoices(role, data, pc, memory)))];
}

/** A language tag as the tool takes it ("de", "pt-BR"); the tool checks it again on save. */
const LANGUAGE_TAG = /^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8})*$/;
/** One line of text, as a kept-English word or a glossary term is written. */
const ONE_LINE = /^[^\r\n]{1,100}$/;
/** A time written HH:MM (the overnight window). */
const CLOCK = /^([01]\d|2[0-3]):[0-5]\d$/;
/**
 * Controls never changed through the generic edit op: a folder is chosen by its place in the offered list (op
 * "folder"), a button is its own op, and a read-only row is a display.
 */
const NOT_BY_EDIT = new Set(["folder", "button", "readonly"]);

/** Distinct trimmed strings when every item matches `ok`; undefined refuses the list. */
function texts(items: unknown, ok: RegExp): string[] | undefined {
  return Array.isArray(items) && items.every((v) => typeof v === "string" && ok.test(v.trim()))
    ? [...new Set((items as string[]).map((v) => v.trim()))] : undefined;
}

/** A plain object (not a list, not null), for the free-shaped settings below. */
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** The glossary (B5): rows of an English term, translations per language and an optional note. */
function glossary(value: unknown): unknown {
  const ok = Array.isArray(value) && value.every((item) => isObject(item)
    // Unknown fields would be dropped by the tool without a word, so they are refused here.
    && Object.keys(item).every((k) => k === "term" || k === "translations" || k === "note")
    && typeof item.term === "string" && ONE_LINE.test(item.term.trim())
    && (item.translations === undefined || (isObject(item.translations) && Object.entries(item.translations)
      .every(([tag, text]) => LANGUAGE_TAG.test(tag) && typeof text === "string" && ONE_LINE.test(text.trim()))))
    && (item.note === undefined || typeof item.note === "string"));
  return ok ? value : undefined;
}

/** "If this model will not load, try" (B52): model name to the smaller models, never itself. */
function stepDown(value: unknown): unknown {
  const ok = isObject(value) && Object.entries(value).every(([tag, smaller]) =>
    tag.trim().length > 0 && Array.isArray(smaller) && !smaller.includes(tag)
    && smaller.every((s) => typeof s === "string" && s.trim().length > 0));
  return ok ? value : undefined;
}

/**
 * Settings with no fixed list and a shape of their own, by catalog id. Any other row without a fixed
 * list and without a generic control check below is refused until its screen control exists.
 */
const FREE_SHAPES: Record<string, (value: unknown) => unknown> = {
  // Message language: a tag, or null for "same as the PC".
  B1: (v) => (typeof v === "string" && LANGUAGE_TAG.test(v) ? v : undefined),
  B5: glossary,
  B6: (v) => texts(v, ONE_LINE),
  B52: stepDown,
};

/**
 * Whether `settings set` may write the row: the tool's shared settings that `settings set` reaches, not
 * read only, not a folder or button, and not confirm-marked (a change that widens what the tool may do
 * goes through its own inline confirm, whose click the tool requires; plan step 3).
 */
function savable(row: CatalogRow): boolean {
  return row.set_scope === "shared" && !!row.set_path && !row.read_only && !row.confirm && !NOT_BY_EDIT.has(row.control);
}

/**
 * Message languages offered for B1 besides "Same as VS Code" (null). The tool sends no list of its
 * message catalogs in the settings, and English is always one (hub/l10n/picker.py ui_choices); a
 * language saved earlier is added to the list by pickOf.
 */
const MESSAGE_LANGUAGES = ["en"];

/**
 * The values a row's list offers, as they are saved. Only B1 differs from the catalog's list: it has
 * no fixed list there, so the screen offers null ("Same as VS Code") plus the message languages.
 * Fix: B33 used to be mapped here because the catalog listed null for "Never" while the screen saved
 * 0; the catalog now lists 0 itself (the value the helper reads as never), so the list is used as is.
 */
function rowChoices(row: CatalogRow): unknown[] {
  // B1 is the one row whose offered list is drawn by the screen rather than the catalog.
  if (row.id === "B1") {
    return [null, ...MESSAGE_LANGUAGES];
  }
  return row.choices;
}

/** Check one value for one catalog row by its control; undefined refuses it. */
function cleanRow(row: CatalogRow, value: unknown): unknown {
  // Null puts the setting back to the value the tool applies by default, which is always allowed.
  if (value === null) {
    return null;
  }
  // A fixed list (pick, segments, or a toggle with named states such as keep-awake): only its values.
  // B1 keeps its free shape below (any language tag the tool accepts), so its offered list is not a limit.
  const choices = row.id === "B1" ? [] : rowChoices(row);
  if (choices.length) {
    return choices.some((c) => c !== null && same(c, value)) ? value : undefined;
  }
  switch (row.control) {
    case "toggle":
      return typeof value === "boolean" ? value : undefined;
    case "checklist":
      return texts(value, LANGUAGE_TAG);
    case "time":
      return typeof value === "string" && CLOCK.test(value) ? value : undefined;
    case "days": {
      const days = list(value);
      // At least one day, all known: a window on no day is the same as no window, which has its own choice.
      return Array.isArray(value) && days.length === value.length && days.length && days.every((d) => DAYS.includes(d))
        ? DAYS.filter((d) => days.includes(d)) : undefined;
    }
    default:
      return FREE_SHAPES[row.id]?.(value);
  }
}

/**
 * A value for a parent path that holds exactly one joint control's rows (the overnight window is three
 * rows written as one object). Every member is required: half a window is not a window. Null turns the
 * whole control back to its default (no window).
 */
function cleanParent(path: string, value: unknown, rows: readonly CatalogRow[]): unknown {
  const under = rows.filter((r) => r.set_scope === "shared" && r.set_path?.startsWith(path + "."));
  const joint = under[0]?.joint;
  // A parent of unrelated rows, of a row that is not savable, or of only part of a control is refused.
  if (!joint || under.some((r) => r.joint !== joint || !savable(r)) || rows.some((r) => r.joint === joint && !under.includes(r))) {
    return undefined;
  }
  if (value === null) {
    return null;
  }
  if (!isObject(value) || Object.keys(value).length !== under.length) {
    return undefined;
  }
  const out: Record<string, unknown> = {};
  for (const row of under) {
    const key = row.set_path!.slice(path.length + 1);
    // A member must sit directly under the parent and be present; a null member is not a value here.
    const clean = !key.includes(".") && key in value && value[key] !== null ? cleanRow(row, value[key]) : undefined;
    if (clean === undefined) {
      return undefined;
    }
    out[key] = clean;
  }
  return out;
}

/**
 * Check one edit from the screen against the settings catalog the tool sent (settings UI plan step 3);
 * undefined refuses it. The catalog is the tool's own list, so the screen allows exactly the paths
 * `settings set` allows, and only values its control can offer. Without a catalog (an older tool) every
 * edit is refused. `saved` is the value already saved: choosing it again is always allowed, even when
 * it is not one of the offered choices.
 */
export function cleanValue(path: string, value: unknown, rows: readonly CatalogRow[] = [], saved?: unknown): unknown {
  const row = rows.find((r) => r.set_scope === "shared" && r.set_path === path);
  if (!row) {
    return cleanParent(path, value, rows);
  }
  if (!savable(row)) {
    return undefined;
  }
  // The saved value came from the tool's own file, so choosing it again is always allowed.
  if (value !== undefined && saved !== undefined && same(value, saved)) {
    return value;
  }
  return cleanRow(row, value);
}

/**
 * A country code as the flag pictures are named ("gb"), or a flag-icons subdivision ("es-ct",
 * Catalonia); the screen offers only the shipped ones.
 * Fix: the two-letter-only pattern refused "es-ct" (Catalan's flag), so picking it was dropped silently.
 */
const COUNTRY = /^[a-z]{2}(-[a-z]{2})?$/;
/** A folder or program path from VS Code's own picker: one line, a sane length. */
const PICKED_PATH = /^[^\r\n]{1,1024}$/;

/**
 * Check one value for a VS Code row (settings UI plan step 6); undefined refuses it. A fixed list allows
 * only its values; a switch only true or false; the flags only language to country code; a folder or
 * program only a path the picker gave (or "" for automatic). `saved` is the value in VS Code now:
 * choosing it again is always allowed, even when it is not one of the offered choices.
 */
export function cleanVscode(row: CatalogRow, value: unknown, saved?: unknown): unknown {
  if (value === undefined || value === null) {
    return undefined;
  }
  if (saved !== undefined && same(value, saved)) {
    return value;
  }
  if (row.choices.length) {
    return row.choices.some((c) => c !== null && same(c, value)) ? value : undefined;
  }
  // A free value is allowed only for the controls this tab draws for it. An on/off button (Resume
  // Automatic Actions) holds a true or false like a switch.
  if (row.control === "toggle" || (row.control === "button" && typeof row.default === "boolean")) {
    return typeof value === "boolean" ? value : undefined;
  }
  if (row.control === "list" && isObject(row.default)) {
    // The flags (A10): each language tag to a two-letter country code or a subdivision such as "es-ct".
    return isObject(value) && Object.entries(value).every(([tag, code]) => LANGUAGE_TAG.test(tag)
      && typeof code === "string" && COUNTRY.test(code)) ? value : undefined;
  }
  if (row.control === "folder" || row.control === "pick") {
    // "" is the package.json default (automatic); anything else came from VS Code's picker.
    return typeof value === "string" && (value === "" || PICKED_PATH.test(value)) ? value : undefined;
  }
  return undefined;
}

/** The numbers a catalog row offers for a pick ("No limit" and "Default" are drawn by the screen itself). */
function offered(data: SettingsData, path: string): number[] {
  const row = data.view.catalog?.rows.find((r) => r.set_path === path);
  return (row?.choices || []).filter((c): c is number => typeof c === "number");
}

// ------------------------------------------------------------ the catalog layout (settings UI plan steps 4, 5)

/** The catalog places drawn on this tab: everyone's groups, then the developer groups (plan 4.2, 4.3). */
const PLACE_SETTINGS = "settings";
const PLACE_DEVELOPER = "settings_developer";
/** The catalog group of the read-only checked-projects list; shown only with developer functions on. */
const CHECKED_PROJECTS_GROUP = "checked_projects";

/**
 * Rows whose control is a part this tab already had (language chips, kept words, the folder picks, the
 * checked projects). The row still gets its label and (i); the part is drawn inside it, so nothing that
 * worked before is rewritten.
 */
const BESPOKE: Record<string, string> = { B2: "languages", B6: "words", B14: "folder:models", B15: "folder:cache",
  B16: "folder:tm", E2: "projects",
  // UI plan 9.7: the glossary list editor (B5) and the overnight window (B7, with B8 and B9 drawn inside it).
  // Both replace "Not changed on this screen yet."; each writes through the same checked edit as the chips.
  B5: "glossary", B7: "overnight" };

/** The joint control of the overnight window (B7-B9); its first row draws the whole window. */
const OVERNIGHT = "overnight";

/**
 * The joint control of the nine busy thresholds (B19-B27, UI plan 9.7). Its first row is drawn as the one
 * "Pause when the PC is busy" list of preset words; the tool maps a word to the nine numbers
 * (`settings pause-preset`, daemon.admission.preset), so the screen never guesses a number.
 */
const AUTO_PAUSE = "auto_pause";
/** The preset words in list order, as `settings pause-preset` takes them. */
export const PAUSE_PRESETS = ["sooner", "recommended", "later"] as const;

/** The first row of a joint control in catalog order (the one that draws it), or null. */
function jointHead(rows: readonly CatalogRow[], joint: string): CatalogRow | null {
  return rows.find((r) => r.joint === joint) || null;
}

/**
 * The row that draws the busy preset list, or null when this tool cannot take a preset (an older tool
 * sends no `pause_preset`) or the rows are not saved by `settings set` here.
 */
function pauseHead(data: SettingsData): CatalogRow | null {
  const head = jointHead(data.view.catalog?.rows || [], AUTO_PAUSE);
  return head && data.view.pause_preset !== undefined && head.set_scope === "shared" && !head.read_only ? head : null;
}

/**
 * The group of A9 alone (plan 4.2 group 9): shown only while automatic actions on broken text are
 * paused, read from VS Code's settings. Turned on from a notification; this group is the way back
 * (plan gap G9), so it is hidden when there is nothing to resume or the value cannot be read.
 */
const AUTOMATIC_GROUP = "automatic";
const PAUSED_SETTING = VSCODE_PREFIX + "corruption.pauseAutomaticActions";

/** The catalog row and VS Code key of the new wrong-translation alerts switch (A21), marked while it is off. */
const ALERTS_ROW = "A21";
const ALERTS_KEY = "notifyNewProblems";

/** The group that lists only the PC environment variables that are set (plan 4.2 group 10). */
const SET_ON_PC = "this_pc";

/** One setting row as the screen draws it. */
export interface RowView {
  /** The catalog row id; an environment row adds ":" and the variable name (one id per variable). */
  id: string;
  label: string;
  /** The (i) explanation from the catalog (plan 4.7 item 2), so screen and tool never disagree. */
  about: string;
  /** The catalog control, so the screen words an empty value the way the control means it. */
  control: string;
  /**
   * toggle: one-click switch; pick: list that saves on change; value: shown only; bespoke: an older part of the
   * tab; path: a folder or program chosen with VS Code's picker; flags: one flag pick per language;
   * action: one button with its inline confirm (Resume Automatic Actions).
   */
  kind: "toggle" | "pick" | "value" | "bespoke" | "path" | "flags" | "action" | "protected" | "ollama";
  /** pick (B63, backups to keep): the Clean Up Old Backups button and the last clean-up's result. */
  cleanup?: CleanupView;
  /**
   * ollama (B61): the model folder chosen for Ollama ("" when none) and the one command that applies it
   * (only when a folder is chosen); the screen shows both and sends no path.
   */
  ollama?: { folder: string; command: string };
  /** toggle: drawn under the row it depends on (B30-B32 under the job notifications switch A8). */
  sub?: boolean;
  /** pick: a choice for the open project (C8-C11), saved at once into `settings/projects/<name>.json`. */
  project?: string | null;
  /**
   * protected (B60): saropa_lints first (always protected, never removable), the saved folders with
   * whether each may be removed, and the folders the PC environment adds (read only).
   */
  protect?: { builtIn: string; saved: { folder: string; removable: boolean }[]; env: string[] };
  /** bespoke: which part draws the row. */
  part?: string;
  /** toggle: on now (the clicked state while its save runs); confirm: the inline question, or null. */
  on?: boolean;
  confirm?: string | null;
  /** toggle: shown but not changeable (background runs wait on ruling O3); `reason` says why. */
  disabled?: boolean;
  /** path: pick a folder (true) or a program file (false); the path in use ("" is automatic). */
  folders?: boolean;
  path?: string;
  /** flags: each language with its chosen country, or null for the usual flag. */
  flags?: { locale: string; country: string | null }[];
  /** value: the label of the list this row is written with (a joint control's first row). */
  jointWith?: string | null;
  /** toggle: the last save's outcome in the row (saving, saved, or the refusal with its log). */
  outcome?: { phase: string; level: StatusLevel; line: string | null; logRef: string | null } | null;
  /** pick: the values offered, the one chosen and the one the tool applies by default (-1: none). */
  options?: unknown[];
  chosen?: number;
  defaultIndex?: number;
  /** value: what applies, and why it is not changed here ("vscode", "project", "later") or the tool's reason. */
  value?: unknown;
  where?: "vscode" | "project" | "later" | "joint" | "no_project" | null;
  reason?: string | null;
  /** An environment variable row: its name, value (null when hidden), status and the fix to copy. */
  env?: { name: string; value: string | null; hidden: boolean; level: StatusLevel; fix: string | null } | null;
  /** A PC environment variable used instead of this row's choice (plan principle 3, ruling O-S4). */
  override?: { name: string; fix: string | null } | null;
}

/** One catalog group as the screen draws it: its rows and its status with the reasons for it. */
export interface GroupView {
  id: string;
  label: string;
  about: string;
  developer: boolean;
  /** Null is neutral: nothing to judge (idle runs switched off), so neither green nor a warning. */
  level: StatusLevel | null;
  /** Why the group is not green, as screen string codes ("override", "idle_blocked"...). */
  reasons: string[];
  rows: RowView[];
}

/** The value in use for a tool-side row: the effective value the tool reported, else the row default. */
function effectiveOf(data: SettingsData, row: CatalogRow): unknown {
  const e = data.view.effective?.[row.id];
  return e ? e.value : row.default;
}

/**
 * The PC variable used instead of this row's choice, or null. Either the overrides list names the row
 * as beaten, or the effective value itself came from the environment (SAROPA_QWEN_MODEL today).
 */
function overrideFor(data: SettingsData, row: CatalogRow): RowView["override"] {
  const o = (data.view.overrides || []).find((x) => x.beats && x.settings.includes(row.id));
  if (o) {
    return { name: o.name, fix: o.fix };
  }
  const e = data.view.effective?.[row.id];
  return e?.source === "environment" && e.variable ? { name: e.variable, fix: null } : null;
}

/** An environment variable as a row's display; the tool already hid key values (hidden: true). */
function envView(o: EnvironmentOverride): NonNullable<RowView["env"]> {
  return { name: o.name, value: o.hidden ? null : o.value, hidden: o.hidden, level: o.level === "attention" ? "attention" : "ok", fix: o.fix };
}

/**
 * A toggle the screen can save on one click: the tool's shared settings, a switch with either a true or
 * false value or exactly two named states (keep awake: while running, never). A toggle over a list (B51,
 * per model) is not a plain switch and is left to its own screen. A VS Code on/off setting is a switch
 * too when the host can save it (plan step 6); it is saved into VS Code's settings, not by the tool.
 */
function oneClickToggle(ctx: TabContext, row: CatalogRow): boolean {
  const shape = row.choices.length ? row.choices.length === 2 : typeof row.default === "boolean";
  if (row.control !== "toggle" || !shape) {
    return false;
  }
  return (row.set_scope === "shared" && !!row.set_path && !row.read_only) || vscodeEditable(ctx, row);
}

/** Whether a toggle's value means on: the first named state, or true. */
function toggleOn(row: CatalogRow, value: unknown): boolean {
  return row.choices.length ? same(value, row.choices[0]) : value === true;
}

/** The value a toggle saves for on or off. */
function toggleValue(row: CatalogRow, on: boolean): unknown {
  return row.choices.length ? row.choices[on ? 0 : 1] : on;
}

/**
 * The pick list of a row that may be written, or null when the row has no usable list. A list whose
 * values are another kind than the setting (the pause presets name a set of numbers that the tool does
 * not map yet) is not offered, so a click can never save a word into a number.
 */
function pickOf(ctx: TabContext, data: SettingsData, row: CatalogRow): { options: unknown[]; chosen: number; defaultIndex: number } | null {
  // A VS Code list (plan step 6) is saved on change like the tool's own lists.
  const path = settingPath(row);
  // The offered values as saved (B1 differs from the catalog list; see rowChoices).
  const choices = rowChoices(row);
  if (!(savable(row) || vscodeEditable(ctx, row)) || !path || !["pick", "segments"].includes(row.control) || !choices.length) {
    return null;
  }
  const kinds = new Set(choices.filter((c) => c !== null).map((c) => typeof c));
  if (kinds.size !== 1 || (row.default !== null && !kinds.has(typeof row.default))) {
    return null;
  }
  const raw = current(ctx, data, path);
  // Nothing saved: the value the tool applies by default ("No limit" only when that default is null).
  // Fix: an unsaved progress step showed "Never" (the list's null) while the tool applies its default.
  // B1's null is a choice of its own ("Same as VS Code"), so it is not replaced by the value in use.
  const value = row.id === "B1" ? raw : raw ?? effectiveOf(data, row);
  const options = choices.some((c) => same(c, value)) ? [...choices] : [...choices, value];
  return { options, chosen: options.findIndex((c) => same(c, value)), defaultIndex: options.findIndex((c) => same(c, row.default)) };
}

/** Why a row is shown but not changed on this tab, or null when another part of the row covers it. */
function whereOf(row: CatalogRow): RowView["where"] {
  if (row.store === "vscode") {
    // VS Code's own settings get their controls here with plan step 6.
    return "vscode";
  }
  if (row.set_scope === "project" || row.store === "project_file" || row.store === "projects") {
    // A per-project choice without a control on this tab (the assistant rows have theirs, projectRow);
    // the others are changed where they are used (plan 4.5).
    return "project";
  }
  // A read-only row says the tool's own reason instead.
  return row.read_only ? null : "later";
}

// ------------------------------------------------------------ job notifications (plan 4.6 item 1)

/** The joint control of the job notification switches: A8 (VS Code, the master) and B30-B32 (the tool). */
const JOB_ALERTS = "job_alerts";
/** The master switch of every job notification (A8). */
const JOBS_SETTING = VSCODE_PREFIX + "toast.jobs";

/** True for B30-B32: a tool switch of the job notifications, drawn under the master switch A8. */
function jobKindSwitch(row: CatalogRow): boolean {
  return row.joint === JOB_ALERTS && row.store !== "vscode";
}

/**
 * Why a job kind switch cannot be changed now, or null: with the master switch (A8) off no job
 * notification shows, so its kinds wait. A host that cannot read A8 leaves them changeable.
 */
function masterOffReason(ctx: TabContext, data: SettingsData, row: CatalogRow): string | null {
  if (!jobKindSwitch(row) || vscodeValue(ctx, JOBS_SETTING) !== false) {
    return null;
  }
  const master = data.view.catalog?.rows.find((r) => r.path === JOBS_SETTING);
  return ctx.t("Turn on \"{name}\" first.", { name: master?.label || JOBS_SETTING });
}

// ------------------------------------------------------------ Ollama model folder (B61)

/** The Ollama model folder row: the hub's chosen folder, the same value Engines > unused files records. */
const OLLAMA_ROW = "B61";

/**
 * The command that sets OLLAMA_MODELS for the person's next Ollama start. Worded as the tool words it on
 * Engines (engines.py _use_steps), so both places show the same line; the tool itself changes nothing.
 */
export function ollamaCommand(folder: string, platform: string = process.platform): string {
  if (platform !== "win32") {
    // POSIX: single quotes are literal, so $, a backtick and " stay text; a ' inside is written '\'' (close, escaped, reopen).
    return `export OLLAMA_MODELS='${folder.replace(/'/g, "'\\''")}'`;
  }
  // Windows: a plain name keeps the setx line (a " cannot occur in a Windows path; it works in cmd and PowerShell).
  // A name with $, a backtick, %, ' or a trailing backslash would be expanded or mis-parsed by one of those
  // shells, so the PowerShell form with a literal single-quoted string (' doubled) is given; in cmd it fails
  // instead of running anything. Same rule as commands.ollama_models_command in the tool.
  if (/[$`%']/.test(folder) || folder.endsWith("\\")) {
    return `[Environment]::SetEnvironmentVariable('OLLAMA_MODELS', '${folder.replace(/'/g, "''")}', 'User')`;
  }
  return `setx OLLAMA_MODELS "${folder}"`;
}

/** The Ollama model folder row (B61) when this tab may change it. */
function ollamaRow(ctx: TabContext): CatalogRow | null {
  const row = catalogRowsOf(ctx).find((r) => r.id === OLLAMA_ROW);
  return row && row.set_scope === "shared" && row.set_path && !row.read_only ? row : null;
}

/** The saved Ollama model folder as the tool reports it in use, or "". */
function ollamaFolder(data: SettingsData, row: CatalogRow): string {
  const value = effectiveOf(data, row) ?? savedAt(data, row.set_path || "");
  return typeof value === "string" ? value : "";
}

/**
 * The Ollama model folder now in the settings ("" when none is saved), or null while the settings result is not
 * loaded or has no such row. Engines > unused files compares it with the folder a saved scan was made under.
 */
export function currentOllamaFolder(ctx: TabContext): string | null {
  const data = shown(ctx.check<SettingsData>("settings"));
  const row = catalogRowsOf(ctx).find((r) => r.id === OLLAMA_ROW);
  return data && row ? ollamaFolder(data, row) : null;
}

/**
 * Choose Folder... (B61): VS Code's own picker, opened from this click only; the chosen path is saved at
 * once (the path only: Ollama's own settings are never edited). Cancel leaves a line in the row.
 */
async function chooseOllama(ctx: TabContext, data: SettingsData): Promise<void> {
  const row = ollamaRow(ctx);
  if (!row) {
    ctx.refresh();
    return;
  }
  const picked = ctx.pickFile ? await ctx.pickFile({ title: row.label || row.id, folders: true,
    action: ctx.t("Use This Folder") }) : null;
  if (!picked || !PICKED_PATH.test(picked)) {
    rowLine(ctx, row.id, "attention", ctx.t("Nothing was chosen, so nothing changed. Use the button again to choose."));
    ctx.refresh();
    return;
  }
  // The same folder again changes nothing, so it is said instead of saved.
  if (sameFolder(ollamaFolder(data, row), picked)) {
    rowLine(ctx, row.id, "ok", ctx.t("{folder} is already the Ollama model folder.", { folder: picked }));
    ctx.refresh();
    return;
  }
  await saveToggle(ctx, row, picked);
}

/** Clear: back to Ollama's own choice (null), saved at once; clearing only removes the hub's record. */
async function clearOllama(ctx: TabContext, data: SettingsData): Promise<void> {
  const row = ollamaRow(ctx);
  if (!row || !ollamaFolder(data, row)) {
    ctx.refresh();
    return;
  }
  await saveToggle(ctx, row, null);
}

// ------------------------------------------------------------ protected folders (ruling O-S5)

/** The protected folder list (B60): more folders the tool never changes, saved in its shared settings. */
const PROTECTED_ROW = "B60";
/** The PC variable that adds more protected folders (G4); shown read only, never changed by the tool. */
const PROTECTED_ENV = "SAROPA_TRANSLATE_PROTECTED";
/** The project protected in the tool's own code (target_paths._PROTECTED_NAMES), matched by folder name. */
const ALWAYS_PROTECTED = "saropa_lints";

/** True when a folder is inside saropa_lints, the way the tool matches it: any part of the path by name. */
function insideAlwaysProtected(folder: string): boolean {
  return folder.split(/[\\/]+/).some((part) => part.toLowerCase() === ALWAYS_PROTECTED);
}

/** The saved protected folders, as the tool reports them in use (strings only). */
function protectedFolders(data: SettingsData, row: CatalogRow): string[] {
  return list(effectiveOf(data, row) ?? savedAt(data, row.set_path || ""));
}

/** The folders the PC environment protects (G4), split the way the tool splits them (os.pathsep). */
function envProtected(data: SettingsData): string[] {
  const set = (data.view.overrides || []).find((o) => o.name === PROTECTED_ENV);
  if (!set || set.hidden || typeof set.value !== "string") {
    return [];
  }
  return set.value.split(nodePath.delimiter).map((f) => f.trim()).filter(Boolean);
}

/** The same folder written two ways (case and trailing separators differ on Windows) compares equal. */
function sameFolder(a: string, b: string): boolean {
  const norm = (f: string) => f.replace(/[\\/]+$/, "").replace(/\\/g, "/").toLowerCase();
  return norm(a) === norm(b);
}

// ------------------------------------------------------------ the open project's assistant rows (plan step 8)

/** One project of settings.v1 `projects[]`; only the fields this tab reads. */
interface ProjectSettings {
  name: string;
  /** False while changes to the project are not allowed: `settings set project:...` then refuses. */
  editable?: boolean;
  settings?: Record<string, unknown>;
}

/** The open project as the tool's settings know it: its registry name, entry, and whether it may change. */
interface OpenProject {
  name: string;
  entry: ProjectSettings | null;
  editable: boolean;
}

/** True for C8-C11: the open project's assistant choices. */
function projectAssistantRow(row: CatalogRow): boolean {
  return row.set_scope === "project" && row.group === "assistants" && !!row.set_path;
}

/**
 * The open project by its registry name: the checked project whose folder is the open folder, else the
 * project's own name. Null when no folder is open.
 */
function openProject(ctx: TabContext, data: SettingsData): OpenProject | null {
  if (!ctx.project) {
    return null;
  }
  const folder = ctx.project.folder;
  const listed = (data.projects || []).find((p) => typeof p.path === "string" && sameFolder(p.path, folder));
  const name = listed?.name || ctx.project.name;
  // settings.v1 projects[] is not in the shared SettingsView type (another tab owns that file).
  const entries = ((data.view as unknown as { projects?: ProjectSettings[] }).projects || []);
  const entry = entries.find((p) => p && p.name === name) || null;
  // A just-successful Allow / Stop Allowing click counts at once, so the picks below the button unlock (or
  // lock) with the button instead of waiting for the settings to be read again (UI guide 7.12).
  const override = approvalOverride(ctx, name);
  return { name, entry, editable: !!entry && (override ?? entry.editable === true) };
}

/**
 * The approval the last successful click on this project's own button wrote, while the settings check on
 * screen is still the one the click was made against; null otherwise. A newer check is the truth, so the
 * shortcut is dropped then.
 */
function approvalOverride(ctx: TabContext, name: string): boolean | null {
  const memory = memoryOf(ctx);
  const o = memory.openApproval?.override;
  if (!o) {
    return null;
  }
  // The settings were read again since the click: they now say what the tool recorded.
  if (ctx.check<SettingsData>("settings") !== o.basis) {
    memory.openApproval!.override = null;
    return null;
  }
  return o.name === name ? o.allowed : null;
}

/** The saved value of a project row ("settings.agents.access" read inside the project's settings). */
function projectValue(open: OpenProject, row: CatalogRow): unknown {
  let node: unknown = open.entry?.settings;
  for (const step of row.set_path!.replace(/^settings\./, "").split(".")) {
    node = isObject(node) ? node[step] : undefined;
  }
  return node ?? null;
}

/** The access level in use for the open project: its own choice (C8), else the one for all projects (B59). */
function projectLevel(ctx: TabContext, data: SettingsData, open: OpenProject): unknown {
  const rows = data.view.catalog?.rows || [];
  const c8 = rows.find((r) => projectAssistantRow(r) && r.joint === null && r.set_path === "settings.agents.access");
  const own = c8 ? projectValue(open, c8) : null;
  if (own !== null) {
    return own;
  }
  const b59 = rows.find((r) => r.id === "B59");
  return b59 ? current(ctx, data, b59.set_path || "") ?? effectiveOf(data, b59) : null;
}

/** Why the open project's choices cannot be changed, or null when they can. */
function projectRefusal(ctx: TabContext, open: OpenProject): string | null {
  if (!open.entry) {
    // The tool has not checked this folder yet, so it has no settings to change. W9: the Translate home runs the
    // project check that records it (Overview did before).
    // The link opens the Translate page of this very project (owner rule: a pointer carries a real link to its place).
    return ctx.t("{name} is not in the tool's project list yet. [Open Translate](tab:translate?project={ref}) to check it first.", { name: open.name, ref: encodeProject(open.name) });
  }
  // The tool refuses a change to a project that does not allow changes; the row says so before the click.
  // The fix is the Allow Changes button at the top of the same "This project" section.
  return open.editable ? null : ctx.t("{name} does not allow changes yet. Press Allow Changes at the top of this section first.", { name: open.name });
}

/**
 * An assistant row of the open project: a pick (null first: "Same as above" for C8, "Not set" for the
 * caps), disabled with the plain reason while the project does not allow changes. Without an open
 * project the row says so.
 */
function projectRow(ctx: TabContext, data: SettingsData, row: CatalogRow, line: ToggleLine | null): Partial<RowView> & Pick<RowView, "kind"> {
  const open = openProject(ctx, data);
  if (!open) {
    return { kind: "value", value: undefined, where: "no_project" };
  }
  // While a save runs the pick shows the clicked value; afterwards the saved one again.
  const value = holdsClicked(ctx, line) ? line!.value : projectValue(open, row);
  const choices = [null, ...row.choices.filter((c) => c !== null)];
  const options = choices.some((c) => same(c, value)) ? choices : [...choices, value];
  const reason = projectRefusal(ctx, open);
  return { kind: "pick", project: open.name, options, chosen: options.findIndex((c) => same(c, value)),
    // "Same as above" is the recommended C8; a cap has no recommended value (unset refuses acting alone).
    defaultIndex: row.default === null && !row.confirm ? 0 : -1, confirm: row.confirm, disabled: !!reason, reason };
}

/**
 * Whether a row's clicked value still stands: while its save runs, and after it succeeded until the
 * settings check shown is newer than the one on screen at the click. Without this the switch or list
 * jumped back to the old value when "Saving" ended (the tool had not re-read the file yet), which read as
 * a lost click and made people click again. A refused save never holds, so the control shows the truth.
 */
function holdsClicked(ctx: TabContext, line: ToggleLine | null): boolean {
  if (line?.phase === "saving") {
    return true;
  }
  return line?.phase === "saved" && line.at !== undefined && line.at === (ctx.check<SettingsData>("settings")?.at ?? null);
}

/** The name of the busy preset list, shared by its row and the developer rows it writes. */
function pauseLabel(ctx: TabContext): string {
  return ctx.t("Pause when the PC is busy");
}

/**
 * The busy preset row (UI plan 9.7): Pause sooner, Recommended, Pause later, saved at once with
 * `settings pause-preset`. Thresholds set one by one (developer view or by hand) match no word, so the
 * list then shows "Set one by one" as the chosen entry instead of naming a preset that is not in force.
 */
function pauseRow(ctx: TabContext, data: SettingsData, line: ToggleLine | null): Partial<RowView> & Pick<RowView, "kind"> {
  // While its save runs (and until the settings are read again) the list keeps the clicked word.
  const word = holdsClicked(ctx, line) ? line!.value : data.view.pause_preset ?? null;
  const options: unknown[] = [...PAUSE_PRESETS];
  if (!options.includes(word)) {
    options.push(null);
  }
  return { kind: "pick", label: pauseLabel(ctx),
    about: ctx.t("How readily a background run steps aside for your own work. Pause sooner waits for a quieter PC and until the keyboard and mouse are left alone; Pause later keeps running under more load."),
    // No "(recommended)" mark: the middle word already says it.
    options, chosen: options.indexOf(word), defaultIndex: -1 };
}

/** One catalog row as the screen draws it. */
function rowView(ctx: TabContext, data: SettingsData, rows: readonly CatalogRow[], row: CatalogRow): RowView {
  const memory = memoryOf(ctx);
  const line = memory.toggles?.[row.id] || null;
  // The last one-click save of this row (a switch, a chosen folder, Resume), shown in the row.
  const outcome = line ? { phase: line.phase, level: line.level, line: line.line, logRef: line.logRef } : null;
  const base = { id: row.id, label: row.label || row.id, about: row.about || "", control: row.control,
    override: overrideFor(data, row) };
  if (BESPOKE[row.id]) {
    return { ...base, kind: "bespoke", part: BESPOKE[row.id] };
  }
  // The open project's assistant choices save at once into that project (plan step 8).
  if (projectAssistantRow(row)) {
    return { ...base, ...projectRow(ctx, data, row, line), outcome };
  }
  // The protected folders: saropa_lints, the saved list with Remove, Add Folder..., the PC's own list.
  if (row.id === PROTECTED_ROW && row.set_scope === "shared" && !row.read_only) {
    const saved = protectedFolders(data, row);
    return { ...base, kind: "protected", outcome, protect: { builtIn: ALWAYS_PROTECTED,
      saved: saved.map((folder) => ({ folder, removable: !insideAlwaysProtected(folder) })), env: envProtected(data) } };
  }
  // The Ollama model folder: the path chosen with the picker, the command that applies it, Clear.
  if (row.id === OLLAMA_ROW && ollamaRow(ctx)) {
    const folder = ollamaFolder(data, row);
    return { ...base, kind: "ollama", outcome, ollama: { folder, command: folder ? ollamaCommand(folder) : "" } };
  }
  // UI plan 9.7: the nine busy thresholds are one list of preset words on their first row.
  const pause = row.joint === AUTO_PAUSE ? pauseHead(data) : null;
  if (pause === row) {
    return { ...base, ...pauseRow(ctx, data, line), outcome };
  }
  if (pause) {
    // Developer view only (groupRows hides these otherwise): the exact number the preset wrote, with where
    // it is changed, instead of the old "Not changed on this screen yet."
    return { ...base, kind: "value", value: effectiveOf(data, row), where: "joint", jointWith: pauseLabel(ctx),
      reason: null, env: null };
  }
  // Developer view only (groupRows hides these otherwise): the overnight stop time and days are written
  // by the window part on the first row, so they show their value and name that row as where they change.
  const nightHead = row.joint === OVERNIGHT ? jointHead(rows, OVERNIGHT) : undefined;
  if (nightHead && nightHead !== row) {
    return { ...base, kind: "value", value: effectiveOf(data, row), where: "joint", jointWith: nightHead.label ?? null,
      reason: null, env: null };
  }
  const vscode = vscodeKey(row) !== null;
  if (oneClickToggle(ctx, row)) {
    // While its save runs, the switch shows the clicked state; afterwards the saved value again.
    // Fix (clicked twice): a tool-side save also keeps the clicked value until the settings are read again
    // (holdsClicked); it used to fall back to the old value as soon as "Saving" ended, so the click looked lost.
    const value = holdsClicked(ctx, line) && !(vscode && line?.phase === "saved") ? line!.value : vscode ? vscodeValue(ctx, row.path) : effectiveOf(data, row);
    // A job kind switch sits under the master switch and waits while that is off (plan 4.6 item 1).
    const waits = masterOffReason(ctx, data, row);
    return { ...base, kind: "toggle", on: toggleOn(row, value), confirm: row.confirm, outcome,
      ...(jobKindSwitch(row) ? { sub: true } : {}), ...(waits ? { disabled: true, reason: waits } : {}) };
  }
  // A VS Code switch that cannot be turned on yet (background runs, ruling O3) is a switch drawn
  // disabled with its reason, so the row looks like the others and says why it does not move.
  if (vscode && row.control === "toggle" && row.read_only && ctx.setting) {
    return { ...base, kind: "toggle", on: vscodeValue(ctx, row.path) === true, disabled: true, confirm: null, outcome: null,
      reason: row.read_only_reason ?? null };
  }
  if (vscode && vscodeEditable(ctx, row)) {
    const own = vscodeRow(ctx, data, row);
    if (own) {
      return { ...base, ...own, outcome };
    }
  }
  // In a joint control only the first list is a control; a later member (B28 beside B17) is written with it.
  const first = row.joint ? rows.find((r) => r.joint === row.joint && pickOf(ctx, data, r)) : undefined;
  const pick = !row.joint || first === row ? pickOf(ctx, data, row) : null;
  if (pick) {
    // The outcome of the last save stands in the row (saving spinner, Saved, or the tool's real error).
    return { ...base, kind: "pick", ...pick, outcome, ...(row.id === BACKUPS_ROW ? { cleanup: cleanupView(ctx) } : {}) };
  }
  // VS Code's values come from the host; a tool-side row shows the value the tool reported in use.
  const known = vscode ? vscodeValue(ctx, row.path) : effectiveOf(data, row);
  const set = (data.view.overrides || []).find((o) => o.id === row.id);
  // A later member of a joint list says which list writes it, instead of "not changed here".
  const joint = first && first !== row ? first : null;
  return { ...base, kind: "value", value: known, where: joint ? "joint" : whereOf(row), jointWith: joint ? joint.label : null,
    reason: joint ? null : row.read_only_reason ?? null, env: row.store === "environment" && set ? envView(set) : null };
}

/**
 * The control of a VS Code row this tab saves itself (plan step 6) that is not a switch or a list: a
 * folder or program chosen with VS Code's picker, the flag per language, or the Resume button. Null
 * for a row drawn by the generic code (a list goes through pickOf).
 */
function vscodeRow(ctx: TabContext, data: SettingsData, row: CatalogRow): (Partial<RowView> & Pick<RowView, "kind">) | null {
  if (row.control === "folder" || (row.control === "pick" && !row.choices.length)) {
    const value = current(ctx, data, row.path);
    return { kind: "path", folders: row.control === "folder", path: typeof value === "string" ? value : "", confirm: row.confirm };
  }
  if (row.control === "list" && isObject(row.default)) {
    const chosen = current(ctx, data, row.path);
    const flags = isObject(chosen) ? chosen : {};
    // Every language for all projects gets a pick; a language chosen earlier and since dropped keeps its row.
    const locales = [...new Set([...list(current(ctx, data, "shared.languages")), ...Object.keys(flags)])];
    return { kind: "flags", flags: locales.map((locale) => ({ locale,
      country: typeof flags[locale] === "string" ? flags[locale] as string : null })) };
  }
  if (row.control === "button" && row.confirm) {
    return { kind: "action", confirm: row.confirm, on: vscodeValue(ctx, row.path) === true };
  }
  return null;
}

/**
 * The job kind switches (B30-B32) moved right under their master switch (A8), so the three read as
 * its parts; every other row keeps the catalog order.
 */
function orderUnderMaster(rows: CatalogRow[]): CatalogRow[] {
  const master = rows.findIndex((r) => r.path === JOBS_SETTING);
  if (master < 0) {
    return rows;
  }
  const kinds = rows.filter(jobKindSwitch);
  const rest = rows.filter((r) => !jobKindSwitch(r));
  const at = rest.findIndex((r) => r.path === JOBS_SETTING);
  return [...rest.slice(0, at + 1), ...kinds, ...rest.slice(at + 1)];
}

/** True when assistants may act on their own in the open project (its own level, else the shared one). */
function unattendedHere(ctx: TabContext, data: SettingsData): boolean {
  const open = openProject(ctx, data);
  return !!open && projectLevel(ctx, data, open) === "unattended";
}

/**
 * True for a member row another row already draws (UI plan 9.7): the overnight stop time and days sit
 * inside the window part of its first row, and the eight further busy thresholds are written by the
 * preset list. The developer view still lists every member one by one.
 */
function drawnByHead(ctx: TabContext, data: SettingsData, rows: readonly CatalogRow[], row: CatalogRow): boolean {
  // The developer view still lists the stop time and days one by one (as joint value rows), so every
  // catalog row this tab owns stays visible somewhere (settings inventory, plan step 10).
  if (row.joint === OVERNIGHT) {
    return jointHead(rows, OVERNIGHT) !== row && !ctx.dev;
  }
  const pause = row.joint === AUTO_PAUSE ? pauseHead(data) : null;
  return !!pause && pause !== row && !ctx.dev;
}

/** The rows of one group: the catalog's rows, or for "Set on this PC" one row per variable that is set. */
function groupRows(ctx: TabContext, data: SettingsData, group: CatalogGroup): RowView[] {
  const rows = data.view.catalog?.rows || [];
  // The open project's own rows (C8-C11) are drawn in the "This project" section (projectView), not in
  // the app-wide group they share a catalog group with (owner ruling: Settings focuses on the open project).
  // B2 is drawn again as "Default languages for new projects" (UI plan 9.5): item 6b hid it while nothing
  // read it, and a project with no languages of its own now starts from it (projconf).
  const mine = orderUnderMaster(rows.filter((r) => r.group === group.id && (ctx.dev || !r.developer)
    && !projectAssistantRow(r) && !drawnByHead(ctx, data, rows, r)));
  if (group.id !== SET_ON_PC) {
    return mine.map((r) => rowView(ctx, data, rows, r));
  }
  // A variable that is not set changes nothing, so the list holds only what is set (one key service per row).
  return (data.view.overrides || []).flatMap((o) => {
    const row = mine.find((r) => r.id === o.id);
    return row ? [{ ...rowView(ctx, data, rows, row), id: `${row.id}:${o.name}`, env: envView(o) }] : [];
  });
}

/** The group's status and why: yellow for an override or paused actions; red for a refusal. */
function groupStatus(ctx: TabContext, data: SettingsData, group: CatalogGroup, rows: RowView[]): { level: StatusLevel | null; reasons: string[] } {
  const reasons: string[] = [];
  let level: StatusLevel | null = "ok";
  // Fix (item 17): the information-only reason helper is gone with its last users ("waits", replaced by the
  // idle-runs state below, and "helper_stopped", moved to the Background card in item 6b).
  const add = (code: string, at: StatusLevel) => {
    reasons.push(code);
    // Red outranks yellow; yellow never lowers a red (a neutral group takes the warning's level).
    level = level === "problem" || at === "problem" ? "problem" : "attention";
  };
  if (rows.some((r) => r.outcome?.phase === "refused")) {
    add("refused", "problem");
  }
  if (rows.some((r) => r.override || r.env?.level === "attention")) {
    add("override", "attention");
  }
  const value = (id: string) => {
    const row = data.view.catalog?.rows.find((r) => r.id === id);
    return row ? current(ctx, data, row.set_path || "") ?? effectiveOf(data, row) : null;
  };
  // Paused automatic actions are something to resume, so their group asks for attention.
  if (group.id === AUTOMATIC_GROUP) {
    add("paused", "attention");
  }
  // Fix (owner report 2026-12-04): the old "Do not show again" button saved new wrong-translation alerts off
  // for every project with nothing on screen saying so. While they are off, the group holding their switch
  // asks for attention, and that switch (marked by the screen) turns them back on.
  if (rows.some((r) => r.id === ALERTS_ROW) && vscodeValue(ctx, VSCODE_PREFIX + ALERTS_KEY) === false) {
    add("alerts_off", "attention");
  }
  // Fix (item 6b): "Languages and words" turned yellow while B2 was empty, with no fix on screen. B2 is now
  // the default languages for new projects (UI plan 9.5), and an empty default is a valid choice, so it
  // raises no level at all; the empty list with Add a language beside it says enough.
  // Assistants acting on their own is the widest access, so the group says it is on. Only the level for
  // all projects (B59) counts here: its fix is in this group. The open project's own level (C8) is
  // flagged in the "This project" section, beside its own pick (projectView).
  if (group.id === "assistants" && value("B59") === "unattended") {
    add("unattended", "attention");
  }
  // The helper's Start and Stop moved to the "Background and idle runs" card at the top of this tab (UI plan
  // 4.3, item 6b), so the developer helper group no longer says the helper is stopped: the card does, once.
  // Fix (owner ruling): "checked_projects" takes no warning for projects that do not allow changes. Locking
  // a project, often not the one being worked on, is a valid state; the open project's own approval is
  // flagged in the "This project" section (projectView).
  return { level, reasons };
}

/**
 * The catalog groups this tab shows, in catalog order, each with its rows and status (plan step 4). Null
 * when the tool sent no catalog (an older tool): the screen then says so instead of guessing a list.
 */
export function catalogView(ctx: TabContext, data: SettingsData): GroupView[] | null {
  const catalog = data.view.catalog;
  if (!catalog || !Array.isArray(catalog.groups)) {
    return null;
  }
  return catalog.groups
    .filter((g) => (g.place === PLACE_SETTINGS || (ctx.dev && g.place === PLACE_DEVELOPER))
      // Automatic actions: only while they are paused and this host can resume them (plan 4.2 group 9).
      && (g.id !== AUTOMATIC_GROUP || (vscodeValue(ctx, PAUSED_SETTING) === true && !!ctx.updateSetting))
      // W11 leftover: the read-only checked-projects list is a developer view now that the all-projects list lives on
      // This PC > Projects; without developer functions the group is not drawn at all (not an empty shell).
      && (g.id !== CHECKED_PROJECTS_GROUP || ctx.dev))
    .map((g) => {
      // The idle switch and the overnight window are drawn on the "Background and idle runs" card
      // (idleSwitchView), not in their group.
      const rows = groupRows(ctx, data, g).filter((r) => !isIdleRow(r));
      return { id: g.id, label: g.label, about: g.about, developer: g.developer, rows, ...groupStatus(ctx, data, g, rows) };
    });
}

/**
 * True for a row the "Background and idle runs" card draws: the idle switch and the overnight window (its
 * first row B7, plus the stop time and days B8 and B9 that the developer view lists one by one), and the line
 * of a variable that overrides one of them ("A20:NAME"). Fix (owner complaint, polish open point): the
 * overnight window stayed in the closed app-wide "When translation runs" group, away from the helper and the
 * idle switch whose jobs it times, so a user setting up background runs never saw it.
 */
function isIdleRow(row: RowView): boolean {
  return BACKGROUND_ROWS.indexOf(row.id.split(":")[0]) >= 0;
}

/** The helper's line on the "Background and idle runs" card, with a failed Stop while its button still shows. */
function backgroundView(ctx: TabContext): HelperView & { stopFailed: boolean } {
  const view = helperView(ctx);
  // Once there is nothing left to stop, the old failure is no longer true.
  return { ...view, stopFailed: view.stop && !!memoryOf(ctx).stopFailed };
}

/** The "Translate when the PC is idle" switch as the "Background and idle runs" card draws it, with its status. */
export interface IdleSwitchView {
  /** The card's catalog rows: the idle switch, then the overnight window (BACKGROUND_ROWS). */
  rows: RowView[];
  /** Null is neutral: off, still starting, or a host that cannot say. Never green while idle runs cannot happen. */
  level: StatusLevel | null;
  reasons: string[];
}

/**
 * The idle switch and what the card says about it (UI plan 4.3 section 2 and 9.2). The row comes from the
 * catalog (none from a tool that sent no catalog); the level from the card's one helper line (helperView): a
 * problem while the switch is on is yellow, a working setup is green, a refused write is red, the rest neutral.
 */
export function idleSwitchView(ctx: TabContext, data: SettingsData | null): IdleSwitchView {
  const group = data?.view.catalog?.rows.find((r) => r.id === IDLE_ROW)?.group;
  const found = data && group ? data.view.catalog?.groups.find((g) => g.id === group) : undefined;
  const rows = data && found ? groupRows(ctx, data, found).filter(isIdleRow) : [];
  const reasons: string[] = [];
  let level: StatusLevel | null = null;
  const line = helperView(ctx);
  // Green only while idle runs are on and working.
  if (line.level === "ok" && ctx.idleRuns?.view().on) {
    level = "ok";
  } else if (line.level === "attention") {
    reasons.push("idle_blocked");
    level = "attention";
  }
  if (rows.some((r) => r.override || r.env?.level === "attention")) {
    reasons.push("override");
    level = "attention";
  }
  // Red outranks the rest, and its reason comes first so the header names it.
  if (rows.some((r) => r.outcome?.phase === "refused")) {
    reasons.unshift("refused");
    level = "problem";
  }
  return { rows, level, reasons };
}

/** The catalog row of "Translate when the PC is idle", drawn on the "Background and idle runs" card. */
const IDLE_ROW = "A20";
/**
 * Every catalog row drawn on the "Background and idle runs" card, all from the "schedule" group: the idle switch
 * first, then the overnight window (B7 draws the whole window; B8 and B9 show only in the developer view).
 */
const BACKGROUND_ROWS: readonly string[] = [IDLE_ROW, "B7", "B8", "B9"];
/** The one-click key of the open project's own approval button ("approval"). */
const OPEN_APPROVAL_KEY = approvalKey();
/** The section id of the "Background and idle runs" card (UI plan 4.3 section 2); the screen uses the same id. */
export const BACKGROUND_SECTION = "background";
/** The section id of the open project's settings (the confirm bar of a C9-C11 cap opens there). */
export const PROJECT_SECTION = "project";

/** The open project's approval as the "This project" section draws it. */
export interface ProjectApprovalView {
  /** False when the tool has not checked this folder yet: no approval exists to change. */
  known: boolean;
  /** True when the tool never writes this project: a plain read-only sentence, never a button. */
  protected: boolean;
  allowed: boolean;
  /** The one-click token of the button (allow when not allowed, stop allowing when allowed); null: no button. */
  token: string | null;
  busy: boolean;
  /** The tool's reason for the last refused click, under the button, with its log. */
  refusal: { line: string; logRef: string | null } | null;
  /** A click that changed nothing, said beside the button. */
  note: string | null;
}

/**
 * The "This project" section: only what assistants may do in the open project (UI plan 4.3, item 6b). The
 * project's languages and its Allowed / Not allowed switch moved to Setup > Languages; `approval` stays only
 * as the inline Allow Changes fix of the assistant picks it blocks (UI guide 7.11), never as a switch.
 */
export interface ProjectView {
  /** The open folder's name (the section title), or null with no folder open. */
  name: string | null;
  approval: ProjectApprovalView | null;
  rows: RowView[];
  level: StatusLevel | null;
  reasons: string[];
}

/**
 * The open project's own settings (owner ruling: Settings focuses on the open project; app-wide settings
 * are collapsed below it). With no folder open the section holds one neutral sentence, so it is all null.
 */
export function projectView(ctx: TabContext, data: SettingsData): ProjectView {
  if (!ctx.project) {
    return { name: null, approval: null, rows: [], level: null, reasons: [] };
  }
  const folder = ctx.project.folder;
  // The section is titled with the folder's own name (UI guide 2.4), not the tool's registry name.
  const name = fileName(folder) || ctx.project.name;
  const open = openProject(ctx, data)!;
  const listed = (data.projects || []).find((p) => typeof p.path === "string" && sameFolder(p.path, folder))
    || (data.projects || []).find((p) => p.name === open.name) || null;
  const memory = memoryOf(ctx);
  const rows = data.view.catalog?.rows || [];
  // C8 always; the caps for acting alone (C9-C11) only while assistants may act alone in this project.
  const own = rows.filter((r) => projectAssistantRow(r) && (ctx.dev || !r.developer) && (!r.confirm || unattendedHere(ctx, data)))
    .map((r) => rowView(ctx, data, rows, r));
  let approval: ProjectApprovalView | null = null;
  if (listed) {
    const isProtected = listed.protected === true;
    // A successful click shows at once; the next settings check confirms it (approvalOverride).
    const allowed = approvalOverride(ctx, listed.name) ?? listed.migration_approved === true;
    // A protected project gets no button: the tool would refuse Allow Changes every time. An allowed project
    // gets none either (UI plan 4.3, item 6b): taking the approval back is the switch on Setup > Languages, so
    // this section only carries Allow Changes as the fix of the assistant picks it blocks.
    const pending: Pending = { op: "approve", name: listed.name, open: true };
    const token = !isProtected && !allowed && ctx.oneClick ? ctx.oneClick(OPEN_APPROVAL_KEY, pending) : null;
    const extras = oneClickExtras(ctx, OPEN_APPROVAL_KEY);
    const refusal = memory.openApproval?.refusal || null;
    // A click whose token was out of date changed nothing; the line says what holds now.
    const stale = extras.stale ? approvalStaleFor(ctx, allowed) : null;
    approval = { known: true, protected: isProtected, allowed, token, busy: Boolean(extras.busy),
      refusal: refusal ? { line: refusal.line, logRef: refusal.ref } : null, note: stale || memory.openApproval?.note || null };
  } else {
    approval = { known: false, protected: false, allowed: false, token: null, busy: false, refusal: null, note: null };
  }
  // The project's languages are no longer listed here: they are shown and changed on Setup > Languages
  // (UI plan 4.3, item 6b: Settings has no language row).
  // The section's status: red for a refusal, yellow for a state whose fix is in this section.
  const reasons: string[] = [];
  let level: StatusLevel = "ok";
  const add = (code: string, at: StatusLevel) => {
    reasons.push(code);
    level = level === "problem" || at === "problem" ? "problem" : "attention";
  };
  if (approval.refusal) {
    add("approval_refused", "problem");
  }
  if (own.some((r) => r.outcome?.phase === "refused")) {
    add("refused", "problem");
  }
  // Not allowed (and allowable): the Allow Changes button at the top of this section clears it.
  if (approval.known && !approval.protected && !approval.allowed) {
    add("not_allowed_here", "attention");
  }
  // Assistants acting on their own here (its own level, or the one for all projects it follows): the C8
  // pick in this section clears it.
  if (unattendedHere(ctx, data)) {
    add("unattended", "attention");
  }
  return { name, approval, rows: own, level, reasons };
}

/**
 * Save one toggle at once (plan 4.7 item 4): the row says saving, then saved or the tool's refusal with
 * its log. Called from a click on the switch, or from the confirm click of a confirm-marked toggle; only
 * the latter carries the click to the tool, which needs it for a change that widens what it may do.
 */
async function saveToggle(ctx: TabContext, row: CatalogRow, value: unknown, scope = "shared",
  args?: string[]): Promise<boolean> {
  const memory = memoryOf(ctx);
  const toggles = (memory.toggles = { ...(memory.toggles || {}) });
  const at = ctx.check<SettingsData>("settings")?.at ?? null;
  toggles[row.id] = { phase: "saving", value, level: "checking", line: null, logRef: null, at };
  // The row shows the run at once; the redraw must not wait for the child.
  ctx.refresh();
  // A VS Code setting is saved by VS Code itself, not by the tool (owner ruling O-S1).
  if (vscodeKey(row)) {
    return saveVscode(ctx, row, value);
  }
  let outcome: RunOutcome;
  try {
    outcome = await ctx.run({ label: ctx.t("Saving settings"), script: "translate",
      // `scope` is "shared", or "project:NAME" for the open project's rows (the same one-click save).
      // `args` replaces the set line for a row saved by its own command (the busy preset, UI plan 9.7).
      args: args || ["settings", "set", scope, row.set_path!, JSON.stringify(value)], log: "always", resultInTab: true });
  } catch (err) {
    // A run that throws still ends in the row, with the error's first line; the rest is logged.
    ctx.log?.(`settings toggle ${row.id} threw: ${String((err as Error)?.message || err)}`);
    memory.toggles = { ...memory.toggles, [row.id]: { phase: "refused", value, level: "problem", logRef: null,
      line: ctx.t("Not saved. {reason} Try again.", { reason: thrownReason(ctx.t, err) }) } };
    ctx.refresh();
    return false;
  }
  const logRef = outcome.log ? ctx.ref(outcome.log) : null;
  let line: ToggleLine;
  if (outcome.ok) {
    line = { phase: "saved", value, level: "ok", line: ctx.t("Saved."), logRef: null, at };
  } else if (outcome.reason === "busy" || outcome.reason === "disabled" || outcome.reason === "no_tool") {
    // A run that never started is not a refusal by the tool: its summary says why, in yellow.
    line = { phase: "refused", value, level: "attention", line: outcome.summary, logRef: null };
  } else {
    // The tool's own last message is the reason (a refused confirm click names the agent session).
    const reason = outcome.message || outcome.summary;
    ctx.log?.(`settings toggle ${row.id} refused (${outcome.reason} ${outcome.code ?? ""}): ${reason}; log: ${outcome.log || "none"}`);
    line = { phase: "refused", value, level: "problem", logRef, line: ctx.t("Not saved. {reason}", { reason }) };
  }
  memory.toggles = { ...memory.toggles, [row.id]: line };
  ctx.requestCheck("settings", "setting switched");
  ctx.refresh();
  // The caller (a pick list's edit) keeps or drops the clicked value by this.
  return line.phase === "saved";
}

/**
 * Write one VS Code setting now and say the outcome in its row (settings UI plan step 6). The tool's
 * default is written as "nothing saved", so the user's settings file keeps no copy of a default. The
 * change event VS Code sends afterwards redraws every screen with the new value.
 */
async function saveVscode(ctx: TabContext, row: CatalogRow, value: unknown): Promise<boolean> {
  const memory = memoryOf(ctx);
  const key = vscodeKey(row)!;
  let line: ToggleLine;
  try {
    await ctx.updateSetting!(key, same(value, row.default) ? undefined : value);
    line = { phase: "saved", value, level: "ok", line: ctx.t("Saved."), logRef: null };
  } catch (err) {
    // VS Code's own error text is code wording, so it is only logged; the row says it was not saved.
    ctx.log?.(`settings VS Code ${key} not saved: ${String((err as Error)?.message || err)}`);
    line = { phase: "refused", value, level: "problem", logRef: null,
      line: ctx.t("Not saved. {reason} Try again.", { reason: ctx.t("VS Code did not save the setting.") }) };
  }
  memory.toggles = { ...memory.toggles, [row.id]: line };
  ctx.refresh();
  return line.phase === "saved";
}

/** A click on a switch: save at once, or first ask inline when the change widens what the tool may do. */
async function toggle(ctx: TabContext, data: SettingsData, id: unknown, on: unknown): Promise<void> {
  const row = data.view.catalog?.rows.find((r) => r.id === id);
  // Only a one-click toggle the screen offered, with a real true or false; anything else changes nothing.
  if (!row || !oneClickToggle(ctx, row) || typeof on !== "boolean" || (row.developer && !ctx.dev)) {
    ctx.refresh();
    return;
  }
  // A job kind switch while its master switch is off is drawn disabled; a click that still arrives says why.
  const waits = masterOffReason(ctx, data, row);
  if (waits) {
    const memory = memoryOf(ctx);
    memory.toggles = { ...(memory.toggles || {}), [row.id]: { phase: "refused", value: null, level: "attention", logRef: null, line: waits } };
    ctx.refresh();
    return;
  }
  const value = toggleValue(row, on);
  // Widening means a value that is neither unset nor the tool's default (the same rule settings set applies).
  if (row.confirm && value !== null && !same(value, row.default)) {
    // The button says what the click does (style guide: never "OK").
    ask(ctx, row.group, row.confirm, on ? ctx.t("Turn On") : ctx.t("Turn Off"), { op: "toggle", id: row.id, value });
    ctx.refresh();
    return;
  }
  await saveToggle(ctx, row, value);
}

/**
 * A pick from a catalog row's list, by its place in the list this tab offered. A joint control (the daily
 * hours kept in two places) writes every member, so the two can never differ.
 */
async function pickRow(ctx: TabContext, data: SettingsData, id: unknown, index: unknown): Promise<void> {
  // A joint list saves each member in turn: Stop on one save starts no further one (steps.ts).
  ctx = stepped(ctx);
  const rows = data.view.catalog?.rows || [];
  const row = rows.find((r) => r.id === id);
  // The busy preset list saves one word with its own command, not a value per row.
  if (row && row === pauseHead(data)) {
    await choosePreset(ctx, data, row, index);
    return;
  }
  const pick = row ? pickOf(ctx, data, row) : null;
  if (!row || !pick || !Number.isInteger(index) || (index as number) < 0 || (index as number) >= pick.options.length
    || (row.developer && !ctx.dev)) {
    // A choice the list never offered changes nothing; the redraw puts the control back.
    ctx.refresh();
    return;
  }
  const chosen = pick.options[index as number];
  // A joint list writes every member it can, in either store: the notifications per hour are kept in
  // VS Code and in the tool (A7 and B34), and one list keeps the two equal.
  const members = row.joint ? rows.filter((r) => r.joint === row.joint && (savable(r) || vscodeEditable(ctx, r)) && settingPath(r))
    : [row];
  for (const member of members) {
    const path = settingPath(member)!;
    const saved = savedValue(ctx, data, path);
    if (vscodeKey(member)) {
      // VS Code always reports a value (its default included), so the chosen value is kept as it is.
      const clean = cleanVscode(member, chosen, saved);
      // The first failed write stops the rest, so a joint list never ends with its two stores unequal.
      if (clean !== undefined && !(await edit(ctx, data, path, clean, member))) {
        return;
      }
      continue;
    }
    // Choosing the default while nothing is saved keeps nothing saved, so nothing is written.
    const value = saved === null && same(chosen, member.default) ? null : chosen;
    const clean = cleanValue(path, value, rows, saved);
    if (clean !== undefined && !(await edit(ctx, data, path, clean, member))) {
      return;
    }
  }
}

/**
 * A pick from the busy preset list (UI plan 9.7), by its place in the list offered: the tool writes the
 * nine thresholds of that word. "Set one by one" and the word already in force write nothing.
 */
async function choosePreset(ctx: TabContext, data: SettingsData, row: CatalogRow, index: unknown): Promise<void> {
  const view = pauseRow(ctx, data, memoryOf(ctx).toggles?.[row.id] || null);
  const options = view.options || [];
  const word = Number.isInteger(index) && (index as number) >= 0 ? options[index as number] : undefined;
  if (typeof word !== "string" || !(PAUSE_PRESETS as readonly string[]).includes(word) || word === data.view.pause_preset) {
    ctx.refresh();
    return;
  }
  await saveToggle(ctx, row, word, "shared", ["settings", "pause-preset", word]);
}

/** A VS Code row drawn as a folder or program choice (vscodeRow "path"), or null for anything else. */
function pathRow(ctx: TabContext, id: unknown): CatalogRow | null {
  const row = catalogRowsOf(ctx).find((r) => r.id === id);
  return row && vscodeEditable(ctx, row) && (row.control === "folder" || (row.control === "pick" && !row.choices.length))
    ? row : null;
}

/**
 * Put a chosen path for a VS Code row: a confirm-marked one (the tool data folder) asks in its row
 * first and saves from that click; any other saves at once, with its outcome in the row.
 */
async function choosePathValue(ctx: TabContext, data: SettingsData, row: CatalogRow, value: string, action: string): Promise<void> {
  if (row.confirm) {
    ask(ctx, row.group, row.confirm, action, { op: "vscode", id: row.id, value });
    return;
  }
  await edit(ctx, data, row.path, value, row);
}

/**
 * Choose Folder… or Choose Program… (plan step 6): VS Code's own picker, opened from this click only.
 * Cancel leaves a line in the row, so the click is never without an outcome.
 */
async function choosePath(ctx: TabContext, data: SettingsData, id: unknown): Promise<void> {
  const row = pathRow(ctx, id);
  if (!row) {
    ctx.refresh();
    return;
  }
  const folders = row.control === "folder";
  const picked = ctx.pickFile ? await ctx.pickFile({ title: row.label || row.id, folders,
    action: folders ? ctx.t("Use This Folder") : ctx.t("Use This Program") }) : null;
  const memory = memoryOf(ctx);
  if (!picked || cleanVscode(row, picked) === undefined) {
    memory.toggles = { ...(memory.toggles || {}), [row.id]: { phase: "refused", value: null, level: "attention", logRef: null,
      line: ctx.t("Nothing was chosen, so nothing changed. Use the button again to choose.") } };
    ctx.refresh();
    return;
  }
  // A new choice replaces the last outcome line of this row.
  const rest = { ...(memory.toggles || {}) };
  delete rest[row.id];
  memory.toggles = rest;
  await choosePathValue(ctx, data, row, picked, folders ? ctx.t("Use This Folder") : ctx.t("Use This Program"));
  ctx.refresh();
}

/** Use Automatic: back to the package.json default (""), so the extension finds the folder or program. */
async function resetPath(ctx: TabContext, data: SettingsData, id: unknown): Promise<void> {
  const row = pathRow(ctx, id);
  if (row) {
    await choosePathValue(ctx, data, row, "", ctx.t("Use Automatic"));
  }
}

/**
 * One language's flag (A10): a two-letter country or a subdivision ("es-ct"), or null for the usual flag. Only a language the row
 * offers; the whole object is written at once, in one piece, with its outcome in the row.
 */
async function flag(ctx: TabContext, data: SettingsData, locale: unknown, country: unknown): Promise<void> {
  const row = catalogRowsOf(ctx).find((r) => vscodeKey(r) === "flags");
  const view = row && vscodeEditable(ctx, row) ? vscodeRow(ctx, data, row) : null;
  if (!row || !view?.flags?.some((f) => f.locale === locale) || (country !== null && (typeof country !== "string" || !COUNTRY.test(country)))) {
    return;
  }
  const chosen = current(ctx, data, row.path);
  const next: Record<string, unknown> = { ...(isObject(chosen) ? chosen : {}) };
  if (country === null) {
    delete next[locale as string];
  } else {
    next[locale as string] = country;
  }
  const clean = cleanVscode(row, next, savedValue(ctx, data, row.path));
  if (clean !== undefined) {
    await edit(ctx, data, row.path, clean, row);
  }
}

/**
 * Save one chosen value at once (every control saves on its first interaction; there is no draft).
 * The value is kept on screen (`held`) while the write runs and, for a tool setting, until a newer
 * settings check re-reads the file; a refused write drops it so the control shows what is really saved.
 * With a catalog row the outcome stands in that row (saving, Saved, the real error); without one (a chip
 * list, a time) the notice and the run bar say it. Returns true when the value was written or was already
 * the one shown, false when the write failed.
 */
async function edit(ctx: TabContext, data: SettingsData, path: string, value: unknown, row?: CatalogRow): Promise<boolean> {
  const memory = memoryOf(ctx);
  // Choosing what is shown already writes nothing: a no-op click must not look like a save.
  if (same(current(ctx, data, path), value)) {
    ctx.refresh();
    return true;
  }
  memory.notice = null;
  memory.held = { ...(memory.held || {}), [path]: { value, saved: false, at: ctx.check<SettingsData>("settings")?.at ?? null } };
  let ok = false;
  if (row) {
    ok = await saveToggle(ctx, row, value);
  } else if (!path.startsWith(VSCODE_PREFIX)) {
    // A VS Code value always has its catalog row (settingPath); only a tool path can be row-less.
    ok = await saveShared(ctx, path, value);
  }
  if (ok) {
    memory.held = { ...memory.held, [path]: { ...memory.held![path], saved: true } };
  } else {
    // Refused: the control goes back to the real value instead of showing a change that was not saved.
    const rest = { ...memory.held };
    delete rest[path];
    memory.held = rest;
  }
  ctx.refresh();
  return ok;
}

/**
 * Write one tool setting that has no catalog row of its own (the language and word chips, the times and
 * the folder lists) with `settings set`. The run bar shows the progress; the notice says Saved, or the real
 * reason with its log, so the click always ends in one visible line.
 */
async function saveShared(ctx: TabContext, path: string, value: unknown): Promise<boolean> {
  const memory = memoryOf(ctx);
  // The screen redraws now, so the held value shows while the child runs.
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Saving settings"), script: "translate",
    // The notice says the result with the log and the cause button, so the run bar steps aside after the run
    // instead of saying the same sentence above it (bugs: run failure causes, remaining gaps).
    args: ["settings", "set", "shared", path, JSON.stringify(value)], log: "always", resultInTab: true });
  if (!outcome.ok) {
    // The tool's own last message is the reason; a run that never started says why in its summary.
    memory.notice = ctx.t("Not saved. {reason}", { reason: outcome.message || outcome.summary });
    memory.noticeLog = outcome.log ? { notice: memory.notice, ref: ctx.ref(outcome.log) } : null;
    return false;
  }
  memory.notice = ctx.t("Saved.");
  ctx.requestCheck("settings", "settings saved");
  // The setup check reads the settings, so it runs again too.
  ctx.requestCheck("pc", "settings saved");
  return true;
}

/**
 * The plain version of a model tag ("qwen3.5:9b" -> "Qwen 3.5, 9B") from the engine check's model list,
 * when the Engine tab beside this one has read it; null otherwise. Read only, never scheduled from here.
 */
function versionOf(ctx: TabContext, tag: string): string | null {
  const models = shown(ctx.check<EnginesData>("engines"))?.cli?.models || [];
  return models.find((m) => m.tag.toLowerCase() === tag.toLowerCase())?.version || null;
}

/**
 * One setup item as the screen draws it. A model is named by its plain version, with the tag as the
 * fallback (owner ruling: the model version is stated plainly everywhere; visual pass 1 showed tags).
 */
function setupRow(item: SetupItemData, ctx: TabContext) {
  // Red or yellow for an open item is decided in ../status, the same as on the Engine tab.
  const level: StatusLevel = item.state === "ok" ? "ok" : setupLevel(item.detail);
  const params: Record<string, unknown> = { ...(item.params || {}) };
  const tag = typeof params.tag === "string" ? params.tag : null;
  const version = tag ? versionOf(ctx, tag) : null;
  // {version} is always filled when a tag is known, so the screen's sentence never shows a blank.
  if (tag) {
    params.version = version || tag;
  }
  // The model sentences end in "({size})": filled from the download size when the tool left it out,
  // so a raw placeholder never reaches the screen.
  if (params.size === undefined && item.download_bytes) {
    params.size = `${(item.download_bytes / 1e9).toFixed(1)} GB`;
  }
  return {
    id: item.item_id,
    state: item.state,
    level,
    detail: item.detail,
    params,
    facts: item.facts || [],
    // Python's preview lines name the tag; the version replaces it where one is known.
    preview: (item.preview || []).map((line) => (tag && version ? line.split(tag).join(version) : line)),
    // Fix: "no model selected" sent the tool's command-line steps (a scripts/ path an installed copy
    // does not have); the screen shows a button to Setup > Engine instead, so no command is sent.
    choose: item.detail === CHOOSE_MODEL_DETAIL,
    instructions: item.detail === CHOOSE_MODEL_DETAIL ? [] : item.instructions || [],
    // Each step says whether it is text to paste (copy set) or an instruction to follow (copy null), so the
    // screen draws Copy only where something is meant to be pasted. An item from a hub without the marker
    // falls back to prose steps: no Copy is better than a Copy on a sentence.
    steps: item.detail === CHOOSE_MODEL_DETAIL ? []
      : item.steps || (item.instructions || []).map((text) => ({ text, copy: null })),
    // The neutral "using the automatic pick" note: its one-click Make Default stores that model as the default.
    makeDefault: item.state === "ok" && item.fix_kind === MAKE_DEFAULT_FIX && tag !== null,
    // An administrator-only change is never run from here: instructions with Copy instead.
    fixable: item.state === "fixable" && !item.needs_admin,
    // The button's own name when the item's fix is not the generic one (null keeps the generic label).
    // Why: "Fix" says nothing about writing the OLLAMA_MODELS variable; the act is named on the button.
    // The restart is named for its act on any card that offers it; the store card's own write is Set Model Folder.
    // One label rule for the row and the confirmation bar (fixLabel below), so the two can never name different acts.
    fixLabel: item.fix_kind === RESTART_FIX || item.fix_kind === LEGACY_SETTINGS_FIX || item.item_id === STORE_CONFLICT_ID
      ? fixLabel(ctx, item) : null,
    // The model-folder card links to the folder list (Engine > Find Unused Ollama Files), where each folder can be
    // opened, moved or deleted. Fix: the card named folders but gave no way to reach them ("where is it to move or
    // delete?"), so the owner had to know the list lived on another screen.
    folders: item.item_id === STORE_CONFLICT_ID,
    // A missing folder the "create all" button covers.
    folder: isMissingFolder(item),
    admin: !!item.needs_admin,
    downloadBytes: item.download_bytes,
    // Fix: an item the person works on elsewhere (instructions, or a state the check could not read) had
    // no control that clears it from this row, so it stayed yellow with nothing to press. Every item that
    // is not a one-click fix now carries Check Again, which reads the setup again after the step is done.
    recheck: OUT_OF_DATE.has(item.detail) || item.state !== "fixable",
  };
}

/** A missing folder this screen may create: fixable, not administrator-only. */
function isMissingFolder(item: SetupItemData): boolean {
  return item.fix_kind === FOLDER_FIX && item.state === "fixable" && !item.needs_admin;
}

/**
 * The setup check's items as they stand now; null before the first check.
 *
 * Fix: Start Ollama was offered from a setup list read before Ollama started, so the click could only fail.
 * When a newer engine check says Ollama is running, the item reads as running and offers no button.
 */
function setupItems(ctx: TabContext): SetupItemData[] | null {
  const pc = ctx.check<PcData>("pc");
  const list = shown(pc)?.setup ?? null;
  // Only an engine check that began after this list was read overrules it.
  if (!list || !ollamaUpSince(ctx.check("engines"), pc?.at)) {
    return list;
  }
  return list.map((i) => (i.item_id === OLLAMA_RUNNING_ID && i.state !== "ok"
    ? { item_id: i.item_id, state: "ok" as const, detail: "setup.ollama.running", params: {}, preview: [], instructions: [],
      needs_admin: false, download_bytes: null, fix_kind: null }
    : i));
}

/** The items of the setup check that need something done. */
function openItems(ctx: TabContext): SetupItemData[] {
  return (setupItems(ctx) || []).filter((i) => i.state !== "ok");
}

/** The read-only facts about this PC; a value the probe did not get is null (shown as "unknown"). */
export function facts(pc: PcData) {
  const p = pc.profile;
  const gpu = p.gpu?.devices?.[0];
  const volumes: { path: string; free_bytes: number | null }[] = p.disk?.volumes || [];
  return {
    graphics: gpu ? { name: gpu.name as string, memoryBytes: gpu.vram_total_mib ? gpu.vram_total_mib * 1024 * 1024 : null,
      freeBytes: pc.live?.vram?.[0]?.free ?? null } : null,
    memory: { totalBytes: p.ram?.installed_total_bytes ?? p.ram?.visible_total_bytes ?? null,
      freeBytes: pc.live?.ram?.free ?? p.ram?.available_bytes ?? null },
    python: (p.python?.version as string) || null,
    ollama: p.ollama ? { installed: !!p.ollama.installed, version: (p.ollama.version as string) || null } : null,
    drives: volumes.map((v) => ({ path: v.path, freeBytes: v.free_bytes ?? null })),
  };
}

/** The drive test report as one row per folder, with each bar's share of the fastest. */
function speeds(report: Record<string, any>) { // eslint-disable-line @typescript-eslint/no-explicit-any
  const rows: { folder: string; read: number | null; write: number | null; skipped: string | null; share: number }[] =
    (report.candidates || []).map((c: any) => ({ // eslint-disable-line @typescript-eslint/no-explicit-any
      folder: String(c.folder), read: c.measure?.seq_read?.mb_per_s ?? null, write: c.measure?.seq_write?.mb_per_s ?? null,
      skipped: c.skipped || c.measure?.error || null, share: 0,
    }));
  const best = Math.max(0, ...rows.map((r) => r.read || 0));
  for (const row of rows) {
    row.share = best && row.read ? Math.round((row.read / best) * 100) : 0;
  }
  return rows;
}

/** The saved glossary entries in the shape the editor sends back (a damaged entry is left out). */
function glossaryEntries(value: unknown): { term: string; translations: Record<string, string>; note?: string }[] {
  return (Array.isArray(value) ? value : []).filter((e) => isObject(e) && typeof e.term === "string").map((e) => {
    const translations = isObject(e.translations) ? Object.fromEntries(Object.entries(e.translations)
      .filter(([, text]) => typeof text === "string")) as Record<string, string> : {};
    // A note is kept as written; an absent note stays absent, so saving back changes nothing else.
    return typeof e.note === "string" ? { term: e.term as string, translations, note: e.note } : { term: e.term as string, translations };
  });
}

/** The settings groups, with the unsaved values already applied. */
function groups(ctx: TabContext, data: SettingsData) {
  const memory = memoryOf(ctx);
  const pc = shown(ctx.check<PcData>("pc"));
  const value = (path: string) => current(ctx, data, path);
  const languages = list(value("shared.languages"));
  const window = value("shared.schedule.overnight") as { start?: string; stop_by?: string; days?: string[] } | null;
  const hours = positive(value("shared.schedule.max_gpu_hours_per_night"));
  const texts = positive(value("shared.limits.max_strings"));
  const failures = positive(value("shared.limits.max_validation_failures"));
  const speed = memory.speed ? speeds(memory.speed) : [];
  return {
    languages: { selected: languages, available: COMMON_LANGUAGES.filter((c) => !languages.includes(c)) },
    words: list(value("shared.do_not_translate")),
    // UI plan 9.7: the glossary editor's entries, and the languages offered for a translation (the default
    // languages first, then every other common language).
    glossary: { entries: glossaryEntries(value("shared.glossary")),
      languages: [...languages, ...COMMON_LANGUAGES.filter((c) => !languages.includes(c))] },
    schedule: {
      overnight: !!window,
      start: window?.start || DEFAULT_WINDOW.start,
      stop: window?.stop_by || DEFAULT_WINDOW.stop_by,
      days: window?.days || DEFAULT_WINDOW.days,
      allDays: DAYS,
      hours,
      // Pick lists come from the catalog, the same list the allow-list checks (plan step 3).
      hourChoices: numbers(offered(data, "shared.schedule.max_gpu_hours_per_night"), hours),
    },
    limits: { texts, textChoices: numbers(offered(data, "shared.limits.max_strings"), texts), failures,
      failureChoices: numbers(offered(data, "shared.limits.max_validation_failures"), failures) },
    folders: ROLES.map((role) => {
      const choices = folderChoices(role, data, pc, memory);
      const chosen = value(`shared.storage.${role}`) as string | null;
      return {
        role,
        // -1 is "Automatic": the tool picks the folder.
        chosen: chosen ? choices.indexOf(chosen) : -1,
        choices: choices.map((folder) => ({ folder, read: speed.find((s) => s.folder === folder)?.read ?? null })),
      };
    }),
    canTest: testFolders(data, pc, memory).length > 0,
    speeds: speed,
  };
}

/** Newest first. */
function history(records: HistoryRecord[] | null) {
  return records ? records.slice(-MAX_HISTORY).reverse().map((r) => ({
    when: r.when, who: r.who, scope: r.scope, path: r.path, from: r.old, to: r.new, reason: r.reason })) : null;
}

/** The developer part, or null when developer functions are off. */
function developer(ctx: TabContext) {
  if (!ctx.dev) {
    return null;
  }
  const pc = shown(ctx.check<PcData>("pc"));
  // The same live source as the Background and idle runs card. Fix: this came from the daily PC check, so it
  // could say "Running" for a helper that had been gone for hours.
  const live = ctx.helperStatus;
  const doc = live?.doc() ?? null;
  return {
    helper: live && live.state() !== "checking" ? { running: live.state() === "running", state: doc?.daemon?.state || null,
      jobs: (doc?.jobs || []).length } : null,
    signals: pc?.signals ? Object.entries(pc.signals).map(([name, v]) => ({ name, value: JSON.stringify(v) })) : null,
    // W11: the all-projects developer list moved to This PC > Projects (tabs/projects.ts developerProjects).
  };
}

/**
 * The checked projects, for everyone (inventory `projects.list`): each project's name, folder and whether the tool
 * may change it. Read only; it used to live in the developer part, which hid it from everyone else. Null before the
 * settings check has answered, so the section says so instead of showing an empty list as fact.
 */
function checkedProjects(ctx: TabContext) {
  // Developer functions only (matches catalogView, which drops the group); nothing is sent for everyone else.
  if (!ctx.dev) {
    return null;
  }
  const projects = shown(ctx.check<SettingsData>("settings"))?.projects ?? null;
  return projects ? projects.map((p) => ({ name: p.name, path: p.path, approved: p.migration_approved,
    protected: p.protected === true })) : null;
}

/** The card shown when nothing on this tab can work (no Python, or the tool's files are missing). */
function unavailable(ctx: TabContext): { why: string; copy: string | null; settings: boolean } | null {
  const pre = ctx.check<PrereqData>("prereq");
  const state = pre?.ok ? pre.data?.state : null;
  // Settings are the tool's own, so a window with no folder open is fine here.
  if (!state || state === "ok" || state === "no_folder") {
    return null;
  }
  if (state === "no_tool") {
    return { why: ctx.t("The Saropa Translate tool files are not on this PC."), copy: null, settings: true };
  }
  return { why: ctx.t("Python {version} or newer is needed.", { version: pre!.data!.minimum }),
    copy: "https://www.python.org/downloads/", settings: false };
}

/** The whole view model. */
function state(ctx: TabContext) {
  const blocked = unavailable(ctx);
  if (blocked) {
    return { status: "unavailable", unavailable: blocked };
  }
  const memory = memoryOf(ctx);
  const data = shown(ctx.check<SettingsData>("settings"));
  const pcData = shown(ctx.check<PcData>("pc"));
  const setup = setupItems(ctx);
  return {
    status: "ready",
    notice: memory.notice || null,
    // Open Log beside the notice: the run bar of a row-less save steps aside once it ends (resultInTab).
    noticeLog: memory.notice && memory.noticeLog?.notice === memory.notice ? memory.noticeLog.ref : null,
    confirmAt: memory.confirmAt || null,
    confirmItem: memory.confirmItem || null,
    fixing: memory.fixing || null,
    fixResult: currentLine(ctx, memory.fixResult),
    folderRun: memory.folderRun || null,
    folderResults: (memory.folderResults || []).map((line) => currentLine(ctx, line)).filter(Boolean),
    settings: {
      ...part(ctx, "settings", ctx.t("The settings could not be read.")),
      groups: data ? groups(ctx, data) : null,
      // The catalog groups with their rows and status (plan step 4); null from an older tool.
      catalog: data ? catalogView(ctx, data) : null,
      // The "Translate when the PC is idle" switch, on the same card as the helper's line (UI plan 4.3 section 2).
      idleSwitch: idleSwitchView(ctx, data ?? null),
      // The open project's own settings, drawn first; everything in `catalog` is app-wide (owner ruling).
      project: data ? projectView(ctx, data) : null,
      history: data ? history(data.history) : null,
    },
    pc: {
      ...part(ctx, "pc", ctx.t("This PC could not be checked.")),
      facts: pcData ? facts(pcData) : null,
      setup: setup ? {
        open: setup.filter((i) => i.state !== "ok").map((i) => setupRow(i, ctx)),
        fine: setup.filter((i) => i.state === "ok" && !i.neutral).map((i) => setupRow(i, ctx)),
        // What could not be checked is neither open nor fine: plain information.
        notes: setup.filter((i) => i.state === "ok" && i.neutral).map((i) => setupRow(i, ctx)),
      } : null,
    },
    // "Background and idle runs" (UI plan 4.3 section 2): the one line about the background helper with its
    // buttons, for everyone. Its own section, above the app-wide fold.
    background: backgroundView(ctx),
    dev: developer(ctx),
    // Not a developer function: the read-only list of checked projects is drawn for everyone.
    checkedProjects: checkedProjects(ctx),
  };
}

/** After a run: say why one never started (the run bar shows only runs that did). */
function noteRefusal(ctx: TabContext, outcome: RunOutcome): void {
  if (outcome.reason === "busy" || outcome.reason === "disabled" || outcome.reason === "no_tool") {
    memoryOf(ctx).notice = outcome.summary;
  }
}

/** A click on an item the list no longer offers: say so in its place and read the list again. */
function noteStaleFix(ctx: TabContext, id: string): void {
  // Only true until the list is read again, so the line goes with the next check.
  memoryOf(ctx).fixResult = { id, level: "attention", logRef: null, until: ctx.check("pc")?.at ?? null,
    line: ctx.t("This step changed since the list was drawn. The list is being checked again.") };
  ctx.requestCheck("pc", "setup step changed");
}

/** One fix at a time: a second would be refused and would take over the first one's progress. */
function noteBusyFix(ctx: TabContext, id: string): void {
  memoryOf(ctx).fixResult = { id, level: "attention", logRef: null,
    line: ctx.t("A fix is already running. Wait for it to end, then try again.") };
}

/** The outcome line to show now, or null once it is no longer true. */
function currentLine(ctx: TabContext, result: FixLine | null | undefined): FixLine | null {
  if (!result) {
    return null;
  }
  // A "this step changed" line is answered by the next check.
  if (result.until && ctx.check("pc")?.at !== result.until) {
    return null;
  }
  // "Not fixed" for a step that is no longer open (done by hand since) is no longer true.
  const known = !!shown(ctx.check<PcData>("pc"))?.setup;
  // The Make Default note is not an open item (it is neutral info), so its failure line must not be dropped for that.
  if (result.level === "problem" && result.id !== ALL_FOLDERS && result.id !== AUTOMATIC_MODEL_ID && known && !openItems(ctx).some((i) => i.item_id === result.id)) {
    return null;
  }
  return result;
}

/**
 * The command for one fix. --expect carries the change the person confirmed, so the tool refuses when
 * the settings moved since the list was drawn and it would now change something else.
 */
const fixArgs = (id: string, changes: string): string[] => ["setup", "fix", id, "--expect", changes];

/** The restart's folder proof as the tool printed it (last stdout line), or null when the run printed none. */
function followUp(json: unknown): { state: string; level: FixLine["level"]; text: string; expected: string | null; since: string | null } | null {
  const raw = (json as { follow_up?: Record<string, unknown> } | null)?.follow_up;
  // A tool without the proof, or a line of another shape, leaves the plain Done line.
  if (!raw || typeof raw.text !== "string" || typeof raw.state !== "string") {
    return null;
  }
  const level = raw.level === "attention" || raw.level === "neutral" ? raw.level : "ok";
  return { state: raw.state, level, text: raw.text,
    expected: typeof raw.expected === "string" ? raw.expected : null, since: typeof raw.since === "string" ? raw.since : null };
}

/**
 * The Re-check of an unconfirmed restart: the tool reads Ollama's log again (read only, no restart) and the
 * row's line is replaced by the answer. The click always ends in a visible line.
 */
async function recheckFolder(ctx: TabContext, id: string): Promise<void> {
  const memory = memoryOf(ctx);
  const line = memory.fixResult;
  // The line may have been dismissed or replaced since the button was drawn: nothing to re-check then.
  if (!line || line.id !== id || !line.recheck) {
    return;
  }
  const args = ["setup", "verify", "--json"];
  if (line.recheck.folder) {
    args.push("--folder", line.recheck.folder);
  }
  if (line.recheck.since) {
    args.push("--since", line.recheck.since);
  }
  const outcome = await ctx.run({ label: ctx.t("Checking the model folder"), script: "translate", args, log: "onFailure", resultInTab: true });
  const proof = outcome.ok ? followUp(outcome.json) : null;
  if (!proof) {
    // The read itself failed: say so plainly and keep the Re-check, so the person can try again.
    memory.fixResult = { ...line, level: "neutral", line: ctx.t("The model folder could not be read from Ollama's log. Try Re-check again.") };
    return;
  }
  memory.fixResult = { id, level: proof.level, logRef: null, line: proof.text,
    ...(proof.state === "unconfirmed" ? { recheck: { folder: proof.expected ?? line.recheck.folder, since: proof.since ?? line.recheck.since } } : {}) };
}

/** The line for a finished fix run: what was done, or why not and what to do next. */
function fixOutcome(ctx: TabContext, item: SetupItemData, outcome: RunOutcome): FixLine {
  const logRef = outcome.log ? ctx.ref(outcome.log) : null;
  const base = { id: item.item_id, logRef };
  const changes = item.preview.join(" ");
  if (outcome.ok) {
    // The step was done before the click (Ollama had started since the list was drawn): the tool's own sentence.
    const done = followUp(outcome.json);
    if (done?.state === "already") {
      return { ...base, level: "ok", line: done.text };
    }
    // Starting a server only sends the command; the next check says whether it answers.
    if (item.fix_kind === "start_ollama") {
      return { ...base, level: "attention", line: ctx.t("Start command sent. The list is being checked again.") };
    }
    // The restart's preview is the confirmation text (quit, start, work stops); the result is one plain line,
    // and the check that follows shows whether the new setting took effect.
    if (item.fix_kind === RESTART_FIX) {
      // The tool read Ollama's log after the restart: its sentence (one wording, from the tool) says which model
      // folder the new server took. A mismatch carries its own fix in the sentence; the card's Restart Ollama
      // button returns with the next check.
      const proof = followUp(outcome.json);
      if (proof) {
        return { ...base, level: proof.level, line: proof.text, ...(proof.state === "unconfirmed" ? { recheck: { folder: proof.expected, since: proof.since } } : {}) };
      }
      return { ...base, level: "ok", line: ctx.t("Done: Ollama was quit and started again. The list is being checked again.") };
    }
    return { ...base, level: "ok", line: ctx.t("Done: {changes}", { changes }) };
  }
  // A run that never started (another one is going, say) is not a failed fix and has no log.
  if (outcome.reason === "busy" || outcome.reason === "disabled" || outcome.reason === "no_tool") {
    return { ...base, level: "attention", line: outcome.summary };
  }
  // The tool's own last message names the cause (a refused click, say); the summary is the fallback.
  const reason = outcome.message || outcome.summary;
  // A run the user stopped is not an error.
  if (outcome.reason === "cancel") {
    return { ...base, level: "attention", line: reason };
  }
  ctx.log?.(`setup fix ${item.item_id} failed (${outcome.reason} ${outcome.code ?? ""}): ${reason}; log: ${outcome.log || "none"}`);
  // A named cause already ends with what clears it, so no second "try again" is added after it.
  if (outcome.cause && outcome.cause.code !== "unknown") {
    return { ...base, level: "problem", line: ctx.t("Not fixed. {reason}", { reason }) };
  }
  const line = logRef ? pinLog(ctx.t("Not fixed. {reason} Open [the log](log:last), then try again.", { reason }), logRef)
    : ctx.t("Not fixed. {reason} Try again.", { reason });
  return { ...base, level: "problem", line };
}

/**
 * Run the confirmed fix and put its outcome in the item's row.
 * Fix: a refused or failed fix was reported only on the run bar at the top of the screen, which is
 * scrolled out of view at the setup list, so the click looked like it did nothing.
 */
async function applyFix(ctx: TabContext, id: string): Promise<void> {
  const memory = memoryOf(ctx);
  memory.confirmItem = null;
  // A confirmation opened before another fix started must not take over its progress.
  if (memory.fixing) {
    noteBusyFix(ctx, id);
    return;
  }
  const item = openItems(ctx).find((i) => i.item_id === id);
  // The item may be fixed or gone since the bar opened; then nothing runs.
  if (!item) {
    noteStaleFix(ctx, id);
    return;
  }
  memory.fixing = id;
  memory.fixResult = null;
  memory.folderResults = null;
  // The row shows the run at once; the redraw must not wait for the child.
  ctx.refresh();
  try {
    const outcome = await ctx.run({ label: ctx.t("Applying the fix"), script: "translate", args: fixArgs(id, item.preview.join(" ")),
      // A setup fix reports its own outcome and the card offers the fix again after the re-check.
      ownerGo: NEEDS_GO.has(item.fix_kind || ""), repeat: "never", log: "always", resultInTab: true });
    memory.fixResult = fixOutcome(ctx, item, outcome);
  } catch (err) {
    // A run that throws still ends in the row, with the error's first line; the rest is logged.
    ctx.log?.(`setup fix ${id} threw: ${String((err as Error)?.message || err)}`);
    memory.fixResult = { id, level: "problem", logRef: null,
      line: ctx.t("Not fixed. {reason} Try again.", { reason: thrownReason(ctx.t, err) }) };
  } finally {
    // Cleared even when the run throws, so the row never spins forever.
    memory.fixing = null;
  }
  ctx.requestCheck("pc", "fix applied");
}

/**
 * Make Default on the "using the automatic pick" note: stores that model as the default (`engines make-default`,
 * which keeps the replaced choice for Undo). One click, no confirmation: it is reversible, and it downloads and
 * starts nothing. The outcome, with Undo, stands in the note's own card.
 */
async function makeDefault(ctx: TabContext, id: string): Promise<void> {
  const memory = memoryOf(ctx);
  // One fix at a time: a second run would take over the first one's progress.
  if (memory.fixing) {
    noteBusyFix(ctx, id);
    return;
  }
  // Fix (review): a second click before the next check re-ran make-default, which then recorded the model just
  // chosen as the one to go back to, so Undo could no longer restore the automatic pick. The line that carries
  // Undo means the default is already saved: the click only redraws.
  if (memory.fixResult?.id === id && memory.fixResult.undo) {
    ctx.refresh();
    return;
  }
  const item = (setupItems(ctx) || []).find((i) => i.item_id === id && i.fix_kind === MAKE_DEFAULT_FIX && i.state === "ok");
  const tag = typeof item?.params?.tag === "string" ? item.params.tag : null;
  // The note may be gone since the list was drawn (a default was stored elsewhere): say so, read the list again.
  if (!item || !tag) {
    noteStaleFix(ctx, id);
    return;
  }
  const version = versionOf(ctx, tag) || tag;
  memory.fixing = id;
  memory.fixResult = null;
  ctx.refresh();
  try {
    const outcome = await ctx.run({ label: ctx.t("Making {version} the default", { version }), script: "translate",
      args: ["engines", "make-default", tag, "--format", "json"], repeat: "never", log: "always", resultInTab: true });
    if (outcome.ok) {
      memory.fixResult = { id, level: "ok", logRef: null, undo: true, madeTag: tag,
        line: ctx.t("Default is now {version}. Undo puts the automatic pick back.", { version }) };
    } else {
      const reason = outcome.message || outcome.summary;
      // What failed, why, and what to do: the log opens from the same line.
      memory.fixResult = { id, level: "problem", logRef: outcome.log ? ctx.ref(outcome.log) : null,
        line: pinLog(ctx.t("The default was not changed. {reason} Open [the log](log:last), then try again.", { reason }), outcome.log ? ctx.ref(outcome.log) : null) };
    }
  } catch (err) {
    ctx.log?.(`make default ${tag} threw: ${String((err as Error)?.message || err)}`);
    memory.fixResult = { id, level: "problem", logRef: null,
      line: ctx.t("The default was not changed. {reason} Try again.", { reason: thrownReason(ctx.t, err) }) };
  } finally {
    // Cleared even when the run throws, so the note never spins forever.
    memory.fixing = null;
  }
  // The stored choice ends the automatic pick, so the note goes at the next check.
  ctx.requestCheck("pc", "default changed");
  ctx.requestCheck("engines", "default changed");
}

/**
 * Undo of Make Default: `engines go-back` restores the choice the save replaced (the automatic pick again), so the
 * note returns at the next check. A refusal stays in the same line with its reason.
 */
async function undoMakeDefault(ctx: TabContext, id: string): Promise<void> {
  const memory = memoryOf(ctx);
  // One fix at a time, and only the line that carries the Undo.
  if (memory.fixing || memory.fixResult?.id !== id || !memory.fixResult.undo) {
    ctx.refresh();
    return;
  }
  // Read before the line is cleared: the tag this click's Make Default stored.
  const madeTag = memory.fixResult.madeTag;
  memory.fixing = id;
  memory.fixResult = null;
  ctx.refresh();
  try {
    // Fix: Undo swapped whatever default was stored, so a default chosen elsewhere since was overwritten. The tool
    // now refuses unless the stored default is still the one this click set (`--expect`).
    const outcome = await ctx.run({ label: ctx.t("Going back to the previous model"), script: "translate",
      args: ["engines", "go-back", ...(madeTag ? ["--expect", madeTag] : []), "--format", "json"], repeat: "never",
      log: "always", resultInTab: true });
    if (outcome.ok) {
      memory.fixResult = { id, level: "ok", logRef: null, line: ctx.t("Undone: the automatic pick is used again.") };
    } else if (outcome.code === USAGE_EXIT && outcome.message) {
      // The tool's own refusal (the default changed since, or nothing is remembered) already says what failed, why
      // and what to do, in plain words; a log would add nothing, and "try again" would be wrong.
      memory.fixResult = { id, level: "problem", logRef: null, line: outcome.message };
    } else {
      const reason = outcome.message || outcome.summary;
      memory.fixResult = { id, level: "problem", logRef: outcome.log ? ctx.ref(outcome.log) : null,
        line: pinLog(ctx.t("Not undone. {reason} Open [the log](log:last), then try again.", { reason }), outcome.log ? ctx.ref(outcome.log) : null) };
    }
  } catch (err) {
    ctx.log?.(`undo make default threw: ${String((err as Error)?.message || err)}`);
    memory.fixResult = { id, level: "problem", logRef: null,
      line: ctx.t("Not undone. {reason} Try again.", { reason: thrownReason(ctx.t, err) }) };
  } finally {
    memory.fixing = null;
  }
  ctx.requestCheck("pc", "default undone");
  ctx.requestCheck("engines", "default undone");
}

/**
 * Create the confirmed folders, one `setup fix` run each (the CLI makes them, with its own checks and
 * log), with the same click gate as a single Fix. A folder that fails does not stop the others; Stop,
 * or a run that cannot start at all, does, and every folder still gets a line.
 */
async function applyFolders(ctx: TabContext, folders: { id: string; changes: string }[]): Promise<void> {
  // One run per folder: Stop on one folder's run starts no further one (steps.ts). The loop's own `stopped`
  // stays for the screen: it gives each folder not reached its "Not run." line, and also ends the batch on a
  // refused start (busy, runs off, no tool), which is not a Stop.
  ctx = stepped(ctx);
  const memory = memoryOf(ctx);
  memory.confirmItem = null;
  // A confirmation opened before another fix started must not take over its progress.
  if (memory.fixing) {
    noteBusyFix(ctx, ALL_FOLDERS);
    return;
  }
  memory.fixResult = null;
  memory.stopFolders = false;
  // Held here too, so a Dismiss on one line can never take the list away from under the loop.
  const results: FixLine[] = [];
  memory.folderResults = results;
  /** Changes already made in this batch: two settings may name the same folder. */
  const made = new Set<string>();
  // Read once, before the first run: a recheck landing midway must not change what was confirmed.
  const open = openItems(ctx);
  let stopped = false;
  try {
    for (const [index, folder] of folders.entries()) {
      const item = open.find((i) => i.item_id === folder.id);
      const say = (line: FixLine) => results.push({ ...line, line: `${folder.changes} ${line.line}` });
      if (stopped || memory.stopFolders) {
        say({ id: folder.id, level: "attention", logRef: null, line: ctx.t("Not run.") });
        continue;
      }
      // The same folder under a second name was just created; running it again would be refused.
      if (made.has(folder.changes)) {
        results.push({ id: folder.id, level: "ok", logRef: null, line: ctx.t("Done: {changes}", { changes: folder.changes }) });
        continue;
      }
      // Gone, or a different change than the confirmation named: the click did not cover it.
      if (!item || !isMissingFolder(item) || item.preview.join(" ") !== folder.changes) {
        // No `until`: the batch asks for a new check itself, and this line must outlive it.
        say({ id: folder.id, level: "attention", logRef: null,
          line: ctx.t("This step changed since the list was drawn. The list is being checked again.") });
        continue;
      }
      memory.fixing = folder.id;
      memory.folderRun = { done: index + 1, total: folders.length };
      ctx.refresh();
      const outcome = await ctx.run({ label: ctx.t("Creating folder {done} of {total}", memory.folderRun), script: "translate",
        args: fixArgs(folder.id, folder.changes), log: "always", resultInTab: true });
      const line = fixOutcome(ctx, item, outcome);
      // The success line already names the change; the others need it in front.
      if (outcome.ok) {
        made.add(folder.changes);
        results.push(line);
      } else {
        say(line);
      }
      // These would end the next run the same way, and Stop means stop.
      stopped = ["cancel", "busy", "disabled", "no_tool", "spawn"].includes(outcome.reason);
    }
  } catch (err) {
    // The whole error is logged; the screen quotes its first line.
    ctx.log?.(`setup create folders threw: ${String((err as Error)?.message || err)}`);
    results.push({ id: ALL_FOLDERS, level: "problem", logRef: null,
      line: ctx.t("Not fixed. {reason} Try again.", { reason: thrownReason(ctx.t, err) }) });
  } finally {
    memory.fixing = null;
    memory.folderRun = null;
    // Anything here now is an "already running" note, which stopped being true with the batch.
    memory.fixResult = null;
  }
  ctx.requestCheck("pc", "folders created");
}

/**
 * Test Drive Speed, first half: the tool's dry run (writes nothing) says how large the test file is and
 * which folders it will not touch; then the bar asks before anything is written.
 */
async function testSpeed(ctx: TabContext): Promise<void> {
  const data = shown(ctx.check<SettingsData>("settings"));
  const memory = memoryOf(ctx);
  const folders = data ? testFolders(data, shown(ctx.check<PcData>("pc")), memory) : [];
  if (!folders.length) {
    ctx.refresh();
    return;
  }
  memory.notice = null;
  // `auto`: the preview is the screen's own step; the click that counts is the one on the bar.
  const outcome = await ctx.run({ label: ctx.t("Checking the folders to test"), script: "translate",
    args: ["profile_storage", ...folders, "--dry-run", "--json"], auto: true, log: "onFailure" });
  noteRefusal(ctx, outcome);
  const preview = outcome.json as { settings?: { size_mib?: unknown }; candidates?: { folder?: unknown; skipped?: unknown }[] } | null;
  const size = preview?.settings?.size_mib;
  // Without the preview nothing may be written: the failed run is on the run bar, or the notice says it.
  if (!outcome.ok || typeof size !== "number" || !Array.isArray(preview?.candidates)) {
    if (outcome.ok) {
      // Fix (7.11): the notice names the act that retries it.
      memory.notice = ctx.t("The folders could not be checked, so nothing was written. Use Test Drive Speed to try again.");
    }
    ctx.refresh();
    return;
  }
  const testable = preview.candidates.filter((c) => !c.skipped).map((c) => String(c.folder));
  const skipped = preview.candidates.filter((c) => c.skipped).map((c) => `${String(c.folder)} (${String(c.skipped)})`).join("; ");
  // Every folder refused: there is nothing to confirm, so say why.
  if (!testable.length) {
    memory.notice = ctx.t("No folder can be tested. Skipped: {folders}", { folders: skipped });
    ctx.refresh();
    return;
  }
  const question = testable.length === 1
    ? ctx.t("Write a {size} MB test file in 1 folder? It is deleted afterwards.", { size })
    : ctx.t("Write a {size} MB test file in {n} folders? It is deleted afterwards.", { size, n: testable.length });
  // Only the folders named as testable are passed on, so the run writes where the question said.
  ask(ctx, "folders", skipped ? `${question} ${ctx.t("Skipped: {folders}", { folders: skipped })}` : question,
    ctx.t("Test Drive Speed"), { op: "speed", folders: testable });
  ctx.refresh();
}

/** Test Drive Speed, second half: measure the confirmed folders (writes a test file into each). */
async function measureSpeed(ctx: TabContext, folders: string[]): Promise<void> {
  const memory = memoryOf(ctx);
  const outcome = await ctx.run({ label: ctx.t("Testing drive speed"), script: "translate",
    args: ["profile_storage", ...folders, "--json"], log: "always" });
  noteRefusal(ctx, outcome);
  const report = outcome.json as { candidates?: { measure?: { cleanup_ok?: boolean; probe_folder?: string } }[] } | null;
  if (outcome.ok && report && Array.isArray(report.candidates)) {
    memory.speed = report;
    // The tool records a test folder it could not remove; the user is the one who can delete it.
    const left = report.candidates.filter((c) => c.measure?.cleanup_ok === false).map((c) => c.measure!.probe_folder);
    if (left.length) {
      memory.notice = ctx.t("A test file could not be deleted. Delete this by hand: {folders}", { folders: left.join("; ") });
    }
  }
  // Stop ends the process before it can clean up, so the promise to delete cannot be kept then.
  if (outcome.reason === "cancel") {
    memory.notice = ctx.t("The test was stopped. A folder starting with .saropa_storage_probe_ may be left in a tested folder; delete it by hand.");
  }
  ctx.refresh();
}

/** Run one of the tool's own build steps (developer only). */
async function build(ctx: TabContext, mode: string): Promise<void> {
  const labels: Record<string, string> = { full: ctx.t("Checking and testing the tool"), check: ctx.t("Checking the tool"),
    test: ctx.t("Testing the tool"), package: ctx.t("Making the install file"), screens: ctx.t("Capturing the screens") };
  const outcome = await ctx.run({ label: labels[mode], script: "build", args: [mode], log: "always" });
  noteRefusal(ctx, outcome);
  ctx.refresh();
}

/**
 * The release script's dry run (developer only): checks, tests and a package, then a report. It has no
 * push, tag or upload mode here. Run without a console, the script records each failure and goes on, so
 * the run ends by itself and its log lists every one.
 */
async function releasePreview(ctx: TabContext): Promise<void> {
  const outcome = await ctx.run({ label: ctx.t("Previewing the release"), script: "publish", args: ["dry-run"], log: "always" });
  noteRefusal(ctx, outcome);
  ctx.refresh();
}

/** Open the inline bar in the section that asked. */
function ask(ctx: TabContext, at: string, text: string, action: string, data: Pending): void {
  memoryOf(ctx).confirmAt = at;
  // A fix and a confirm-marked toggle belong to one row, so their bar stands beside the click; every
  // other question stands at the top of its section.
  memoryOf(ctx).confirmItem = data.op === "fix" || data.op === "toggle" || data.op === "vscode" || data.op === "project" ? data.id
    : data.op === "fixFolders" ? ALL_FOLDERS : null;
  memoryOf(ctx).notice = null;
  // Owner ruling: every question here is reversible (a setting, a fix, a test file that is deleted afterwards, a dev
  // build), so the control's click is the go-ahead and the host redeems the question at once. The sentence of a
  // widening switch or cap is shown in its row by the page (settings.js drawRow), so it is not lost. A re-ask
  // outside an op handler is still drawn as a card.
  ctx.askConfirm({ text, action, data, direct: true });
}

/** The fix button's words, saying what the click does. */
function fixLabel(ctx: TabContext, item: SetupItemData): string {
  // The restart button names its act on every card that offers it.
  if (item.fix_kind === RESTART_FIX) {
    return ctx.t("Restart Ollama");
  }
  // The old settings file's update names its own act: no variable is written, one file entry changes.
  if (item.fix_kind === LEGACY_SETTINGS_FIX) {
    return ctx.t("Update Old Ollama Settings");
  }
  // The model-folder conflict writes one user variable; the confirm button names that act.
  if (item.item_id === STORE_CONFLICT_ID) {
    return ctx.t("Set Model Folder");
  }
  const size = item.download_bytes ? (item.download_bytes / 1e9).toFixed(1) : null;
  switch (item.fix_kind) {
    case "download_model":
      return size ? ctx.t("Download Model, {size} GB", { size }) : ctx.t("Download Model");
    case "create_folder":
      return ctx.t("Create Folder");
    case "start_ollama":
      return ctx.t("Start Ollama");
    case "run_installer":
      return ctx.t("Run the Installer");
    default:
      return ctx.t("Apply Fix");
  }
}

/** Put one plain line in a row's outcome place (a cancelled picker, a refused click), never a silent click. */
function rowLine(ctx: TabContext, id: string, level: StatusLevel, line: string): void {
  const memory = memoryOf(ctx);
  memory.toggles = { ...(memory.toggles || {}), [id]: { phase: "refused", value: null, level, logRef: null, line } };
}

/** The protected folder row (B60) when this tab may change it. */
function protectedRow(ctx: TabContext): CatalogRow | null {
  const row = catalogRowsOf(ctx).find((r) => r.id === PROTECTED_ROW);
  return row && row.set_scope === "shared" && row.set_path && !row.read_only ? row : null;
}

/**
 * Add Folder... (ruling O-S5): VS Code's own folder picker, opened from this click only; the folder is
 * added to the saved list and the list is saved at once. Adding only protects more, so nothing asks.
 * Cancel, a folder already listed, or one inside saropa_lints (always protected) leaves a line instead.
 */
async function addProtected(ctx: TabContext, data: SettingsData): Promise<void> {
  const row = protectedRow(ctx);
  if (!row) {
    ctx.refresh();
    return;
  }
  const picked = ctx.pickFile ? await ctx.pickFile({ title: row.label || row.id, folders: true,
    action: ctx.t("Protect This Folder") }) : null;
  if (!picked || !PICKED_PATH.test(picked)) {
    rowLine(ctx, row.id, "attention", ctx.t("Nothing was chosen, so nothing changed. Use the button again to choose."));
    ctx.refresh();
    return;
  }
  const saved = protectedFolders(data, row);
  if (insideAlwaysProtected(picked)) {
    rowLine(ctx, row.id, "ok", ctx.t("{folder} is inside saropa_lints, which is always protected.", { folder: picked }));
    ctx.refresh();
    return;
  }
  if (saved.some((f) => sameFolder(f, picked))) {
    rowLine(ctx, row.id, "ok", ctx.t("{folder} is already protected.", { folder: picked }));
    ctx.refresh();
    return;
  }
  await saveToggle(ctx, row, [...saved, picked]);
}

/**
 * Remove one saved protected folder, by its place in the list this tab drew (the screen never sends a
 * path), and save the list at once. A saropa_lints folder is never removed, whatever the click says:
 * the tool protects it in code, and the list must not suggest otherwise.
 */
async function removeProtected(ctx: TabContext, data: SettingsData, index: unknown): Promise<void> {
  const row = protectedRow(ctx);
  const saved = row ? protectedFolders(data, row) : [];
  if (!row || !Number.isInteger(index) || (index as number) < 0 || (index as number) >= saved.length) {
    ctx.refresh();
    return;
  }
  const folder = saved[index as number];
  if (insideAlwaysProtected(folder)) {
    rowLine(ctx, row.id, "attention", ctx.t("saropa_lints is always protected and cannot be removed."));
    ctx.refresh();
    return;
  }
  await saveToggle(ctx, row, saved.filter((_, i) => i !== index));
}

/**
 * A pick on one of the open project's assistant rows (C8-C11), by its place in the list this tab drew.
 * A project that does not allow changes is refused here with its reason, before any run. A cap for
 * acting alone (confirm-marked) asks in its row first and is saved from that click; going back to
 * "Not set" only narrows, so it saves at once like every other choice here.
 */
async function projectPick(ctx: TabContext, data: SettingsData, id: unknown, index: unknown): Promise<void> {
  const rows = data.view.catalog?.rows || [];
  const row = rows.find((r) => r.id === id && projectAssistantRow(r));
  const open = openProject(ctx, data);
  const view = row && open ? projectRow(ctx, data, row, null) : null;
  if (!row || !open || !view || view.kind !== "pick" || !Number.isInteger(index) || (index as number) < 0
    || (index as number) >= (view.options || []).length) {
    ctx.refresh();
    return;
  }
  if (view.disabled) {
    rowLine(ctx, row.id, "attention", view.reason || "");
    ctx.refresh();
    return;
  }
  const value = view.options![index as number];
  // The value already saved: nothing to change.
  if (same(value, projectValue(open, row))) {
    ctx.refresh();
    return;
  }
  // Widening is a value that is neither unset nor the default, the same rule `settings set` applies.
  if (row.confirm && value !== null && !same(value, row.default)) {
    // The bar opens in the "This project" section, where the row is drawn (not the app-wide assistants group).
    ask(ctx, PROJECT_SECTION, row.confirm, ctx.t("Allow Within This Limit"), { op: "project", id: row.id, name: open.name, value });
    ctx.refresh();
    return;
  }
  await saveToggle(ctx, row, value, `project:${open.name}`);
}

/** One op from the screen. */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  const data = shown(ctx.check<SettingsData>("settings"));
  const memory = memoryOf(ctx);
  if (op === "edit" && data && typeof a.path === "string") {
    // The allow-list is the catalog the tool sent with the settings (plan step 3).
    const value = cleanValue(a.path, a.value, data.view.catalog?.rows || [], savedAt(data, a.path));
    // A refused value changes nothing; the redraw puts the control back. An allowed one saves at once.
    if (value !== undefined) {
      await edit(ctx, data, a.path, value);
    } else {
      ctx.refresh();
    }
    return;
  } else if (op === "toggle" && data) {
    // One click saves (plan 4.7 item 4); toggle() redraws itself, at once and when the save ends.
    return toggle(ctx, data, a.id, a.on);
  } else if (op === "pick" && data) {
    // A catalog row's list, by position: the screen never sends a value of its own. It saves on change.
    return pickRow(ctx, data, a.id, a.index);
  } else if (op === "choosePath" && data) {
    // VS Code's own picker chooses the folder or program; the screen never sends a path (plan step 6).
    return choosePath(ctx, data, a.id);
  } else if (op === "addProtected" && data) {
    // Add Folder... on the protected folders (O-S5): VS Code's picker, then an immediate save.
    return addProtected(ctx, data);
  } else if (op === "removeProtected" && data) {
    return removeProtected(ctx, data, a.index);
  } else if (op === "chooseOllama" && data) {
    // Choose Folder... on the Ollama model folder (B61): VS Code's picker, then an immediate save.
    return chooseOllama(ctx, data);
  } else if (op === "clearOllama" && data) {
    return clearOllama(ctx, data);
  } else if (op === "cleanBackups") {
    // Clean Up Old Backups (B63's row): the same pass that runs after each backup, started by hand.
    return cleanBackups(ctx);
  } else if (op === "projectPick" && data) {
    // The open project's assistant rows save at once (or ask first).
    return projectPick(ctx, data, a.id, a.index);
  } else if (op === "resetPath" && data) {
    return resetPath(ctx, data, a.id);
  } else if (op === "flag" && data) {
    return flag(ctx, data, a.locale, a.country);
  } else if (op === "resume" && data) {
    // Resume Automatic Actions (plan gap G9): asks in its row first; the click saves the setting off.
    const row = catalogRowsOf(ctx).find((r) => r.id === a.id && r.group === AUTOMATIC_GROUP);
    if (row && row.confirm && vscodeEditable(ctx, row) && vscodeValue(ctx, row.path) === true) {
      ask(ctx, row.group, row.confirm, ctx.t("Resume Automatic Actions"), { op: "vscode", id: row.id, value: false });
    }
  } else if (op === "dismissToggle" && typeof a.id === "string") {
    // Closing one row's outcome line leaves the others.
    const left = { ...(memory.toggles || {}) };
    delete left[a.id];
    memory.toggles = left;
  } else if (op === "folder" && data && ROLES.includes(a.role as Role) && Number.isInteger(a.index)) {
    const choices = folderChoices(a.role as Role, data, shown(ctx.check<PcData>("pc")), memory);
    const index = a.index as number;
    if (index === -1 || choices[index]) {
      // A folder list saves on change like every other list (no row of its own: the notice says the outcome).
      return void (await edit(ctx, data, `shared.storage.${a.role}`, index === -1 ? null : choices[index]));
    }
  } else if (op === "testSpeed") {
    return testSpeed(ctx);
  } else if (op === "recheck") {
    // The setup list's Re-check reads this PC; a failed check card's Try Again names which check failed.
    ctx.requestCheck(a.part === "settings" ? "settings" : "pc", "re-check");
  } else if (op === "recheckFolder" && typeof a.id === "string") {
    await recheckFolder(ctx, a.id);
  } else if (op === "fixFolders") {
    const items = openItems(ctx).filter(isMissingFolder);
    if (memory.fixing) {
      noteBusyFix(ctx, ALL_FOLDERS);
    } else if (items.length < 2) {
      noteStaleFix(ctx, ALL_FOLDERS);
    } else {
      memory.fixResult = null;
      memory.folderResults = null;
      // Every path is in the question, so the one click covers exactly what is listed.
      // Parents first: creating a nested folder first would also create its parent, whose own fix
      // would then be refused as already done.
      const depth = (i: SetupItemData) => String(i.params?.path ?? "").split(/[\\/]/).length;
      const folders = [...items].sort((x, y) => depth(x) - depth(y))
        .map((i) => ({ id: i.item_id, changes: i.preview.join(" ") }));
      ask(ctx, "setup", ctx.t("Create these {n} folders? {changes}", { n: folders.length,
        changes: folders.map((f) => f.changes).join(" ") }), ctx.t("Create {n} Folders", { n: folders.length }),
        { op: "fixFolders", folders });
      return;
    }
  } else if (op === "fix" && memory.fixing && typeof a.id === "string") {
    noteBusyFix(ctx, a.id);
  } else if (op === "fix") {
    const item = openItems(ctx).find((i) => i.item_id === a.id);
    if (item && item.state === "fixable" && !item.needs_admin) {
      // A new question replaces the last fix's outcome line.
      memory.fixResult = null;
      memory.folderResults = null;
      ask(ctx, "setup", ctx.t("Apply this fix? {changes}", { changes: item.preview.join(" ") }), fixLabel(ctx, item),
        { op: "fix", id: item.item_id });
      return;
    }
    // Fix: a click on a row that was no longer fixable only redrew the tab, which showed nothing.
    if (typeof a.id === "string") {
      noteStaleFix(ctx, a.id);
    }
  } else if (op === "makeDefault" && typeof a.id === "string") {
    // Reversible, so the click is the go-ahead (owner ruling: undo, not confirm).
    return makeDefault(ctx, a.id);
  } else if (op === "undoDefault" && typeof a.id === "string") {
    return undoMakeDefault(ctx, a.id);
  } else if (op === "stopFolders") {
    // The current run is stopped by the screen's stop message; this keeps the next one from starting.
    memory.stopFolders = true;
  } else if (op === "dismissFix") {
    // One line at a time: closing a "Done" must not take away a failure not yet read.
    if (memory.fixResult?.id === a.id) {
      memory.fixResult = null;
    }
    const at = memory.folderResults?.findIndex((line) => line.id === a.id) ?? -1;
    if (at >= 0) {
      memory.folderResults!.splice(at, 1);
    }
  } else if (op === "approve" && a.open === true) {
    // The open project's own button sent an op instead of its token (a host that issues none): an op is
    // not a click, so nothing changes, and the line beside the button says so rather than looking dead.
    memory.openApproval = { ...(memory.openApproval || {}), note: approvalStaleLine(ctx) };
  } else if (op === "openHelperLogs") {
    // The background card's Open Log Folder. The folder comes from the idle service, never from the screen.
    const folder = ctx.idleRuns?.view().logFolder;
    const opened = folder && ctx.revealFolder ? await ctx.revealFolder(folder) : false;
    // A folder that could not be opened is said, so the click is never silent, with what to do about it. The
    // helper has no Start button: the idle switch is what starts it, so the line names the switch.
    if (!opened) {
      memoryOf(ctx).notice = ctx.t("The log folder could not be opened. It is made when the helper first starts: turn on Translate when the PC is idle, then press Open Log Folder again.");
    }
    ctx.refresh();
    return;
  } else if (op === "copyHelperLogs") {
    // Copy Path beside the background card's Open Log Folder: the same folder, from the idle service, on the clipboard.
    const folder = ctx.idleRuns?.view().logFolder;
    const copied = folder && ctx.copyText ? await ctx.copyText(folder) : false;
    // The redraw replaces the button, so the outcome is said in the card's line, with what to do when it failed.
    memoryOf(ctx).notice = copied ? ctx.t("Path copied.")
      : ctx.t("The log folder path could not be copied. It is made when the helper first starts: turn on Translate when the PC is idle, then press Copy Path again.");
    ctx.refresh();
    return;
  } else if (op === "idleRetry") {
    // Try Again (or Check Again): start or restart the helper and ask it for jobs again. The card shows the
    // busy state and then the new answer, so the click is never silent.
    if (ctx.idleRuns) {
      await ctx.idleRuns.retry();
      ctx.helperStatus?.poll();
    } else {
      memory.notice = ctx.t("Idle runs cannot be checked from here.");
    }
    ctx.refresh();
    return;
  } else if (op === "helperRestart") {
    // Restart Background Helper: stop the helper that refuses jobs as an agent session and start a clean one. With a job
    // running the first press only says so (nothing is stopped); the second press, answered by the same card, restarts.
    const outcome = await helperRestart(ctx, memoryOf(ctx).restartWarned === true);
    memoryOf(ctx).restartWarned = outcome === "busy";
    // A failed restart is said by the card's own restart note (helper.restartNote), not the failed-stop line.
    ctx.refresh();
    return;
  } else if (op === "helperStop") {
    // The background card's Stop, offered only with the idle switch off. There is no Start: the switch starts it.
    // A failed stop is said on the card, under the button that was pressed.
    memoryOf(ctx).stopFailed = !(await helperStop(ctx));
    ctx.refresh();
    return;
  } else if (op === "release" && ctx.dev) {
    // Writes the install file into the tool folder and runs every test, so it asks first. It uploads nothing.
    ask(ctx, "dev", ctx.t("Preview the release? Every check and test runs and the install file is made in the tool folder. Nothing is pushed or uploaded."),
      ctx.t("Preview Release"), { op: "release" });
    return;
  } else if (op === "build" && ctx.dev && BUILD_MODES.includes(a.mode as string)) {
    // The install file is written into the tool folder, so it asks first.
    if (a.mode === "package") {
      ask(ctx, "dev", ctx.t("Make the install file? It is written into the tool folder."), ctx.t("Make Install File"), { op: "package" });
      return;
    }
    // Capturing opens another VS Code window and saves pictures, so it asks first.
    if (a.mode === "screens") {
      ask(ctx, "dev", ctx.t("Capture the screens? Another VS Code window opens and pictures are saved in the tool folder."),
        ctx.t("Capture Screens"), { op: "screens" });
      return;
    }
    return build(ctx, a.mode as string);
  }
  ctx.refresh();
}

/**
 * The open project's own Allow Changes click (the "This project" section). It is
 * acted on only for the project open now, and never for a protected one (the tool would refuse it anyway;
 * the screen draws no button there). Success flips the button at once (approvalOverride); a refusal says
 * the tool's reason under the button, with its log.
 */
async function openApprovalClick(ctx: TabContext, name: string, allow: boolean): Promise<void> {
  const memory = memoryOf(ctx);
  const data = shown(ctx.check<SettingsData>("settings"));
  const open = data ? openProject(ctx, data) : null;
  const listed = data?.projects?.find((p) => p.name === name) || null;
  // The window's folder changed since the button was drawn, or the project became protected: nothing runs,
  // and the line beside the button says the screen was out of date.
  if (!open || open.name !== name || !listed || listed.protected === true) {
    memory.openApproval = { note: approvalStaleLine(ctx) };
    ctx.refresh();
    return;
  }
  // A new attempt clears the last refusal and note, so an old line never sits beside a fresh click.
  memory.openApproval = {};
  const result = await changeApproval(ctx, name, allow);
  if (result.ok) {
    // The button takes the new state now; the settings check it was made against is the basis.
    memory.openApproval = { override: { name, allowed: allow, basis: ctx.check<SettingsData>("settings") } };
  } else {
    memory.openApproval = { refusal: { line: result.line, ref: result.log ? ctx.ref(result.log) : null } };
  }
  // The picks below the button (C8-C11) depend on the approval, so the settings are read again.
  ctx.requestCheck("settings", "approval changed");
  ctx.refresh();
}

/** The click on the confirm bar. */
async function confirm(_id: string, ctx: TabContext): Promise<void> {
  const pending = ctx.confirmData() as Pending | null;
  if (!pending) {
    ctx.refresh();
    return;
  }
  if (pending.op === "fix") {
    await applyFix(ctx, pending.id);
  } else if (pending.op === "fixFolders") {
    await applyFolders(ctx, pending.folders);
  } else if (pending.op === "speed") {
    await measureSpeed(ctx, pending.folders);
    return;
  } else if (pending.op === "toggle") {
    // The row is looked up again: the catalog may have changed since the bar opened.
    const data = shown(ctx.check<SettingsData>("settings"));
    const row = data?.view.catalog?.rows.find((r) => r.id === pending.id);
    memoryOf(ctx).confirmItem = null;
    if (row && oneClickToggle(ctx, row)) {
      // Inside confirm() the run carries the click, which the tool needs for a widening change. The tool
      // still refuses it in an agent session; that refusal is shown in the row (saveToggle).
      await saveToggle(ctx, row, pending.value);
      return;
    }
  } else if (pending.op === "vscode") {
    // Looked up again like a switch: the row must still be one this tab may save into VS Code.
    const row = catalogRowsOf(ctx).find((r) => r.id === pending.id);
    memoryOf(ctx).confirmItem = null;
    if (row && vscodeEditable(ctx, row) && cleanVscode(row, pending.value) !== undefined) {
      await saveToggle(ctx, row, pending.value);
      return;
    }
  } else if (pending.op === "project") {
    // Looked up again: the row, the open project and its approval may have changed since the bar opened.
    const data = shown(ctx.check<SettingsData>("settings"));
    const row = data?.view.catalog?.rows.find((r) => r.id === pending.id && projectAssistantRow(r));
    const open = data ? openProject(ctx, data) : null;
    memoryOf(ctx).confirmItem = null;
    if (data && row && open && open.name === pending.name) {
      const refusal = projectRefusal(ctx, open);
      // A value the row no longer offers, or a project that stopped allowing changes, is not saved.
      if (refusal) {
        rowLine(ctx, row.id, "attention", refusal);
      } else if (row.choices.some((c) => same(c, pending.value))) {
        // Inside confirm() the run carries the click, which the tool needs for a widening change.
        await saveToggle(ctx, row, pending.value, `project:${open.name}`);
        return;
      }
    }
  } else if (pending.op === "approve") {
    // Only the open project's own Allow Changes exists here (UI plan 4.3b P9).
    await openApprovalClick(ctx, pending.name, true);
    return;
  } else if (ctx.dev && (pending.op === "package" || pending.op === "screens")) {
    await build(ctx, pending.op);
    return;
  } else if (ctx.dev && pending.op === "release") {
    await releasePreview(ctx);
    return;
  }
  ctx.refresh();
}

// The prerequisite check comes first on every tab: without Python nothing else can run (plan 4A.2).
export const controller: TabController = {
  id: "settings",
  // W11: PC Settings is machine-wide, so it is on the "This PC" screen.
  section: "pc",
  checks: ["prereq", "settings", "pc"],
  controls,
  state,
  count: (ctx) => (shown(ctx.check<PcData>("pc"))?.setup ? openItems(ctx).length : null),
  // The badge takes the worst open item's level, so it is red only when a row below is red.
  level: (ctx) => {
    const open = openItems(ctx);
    // No open item (or the PC check not read yet) means no level: the sidebar takes a tab's own level
    // whatever the count is, so answering "attention" here kept the Settings icon yellow with nothing
    // to fix and no button that could clear it.
    if (!open.length) {
      return null;
    }
    return open.some((i) => setupLevel(i.detail) === "problem") ? "problem" : "attention";
  },
  /**
   * The card that owns each control, so its run bar, failure and question render beside the clicked
   * control instead of at the top of the screen: a setup fix names its item (or the create-all line), a
   * catalog row names itself, a chip or time edit and the drive test name their own places, and a section's
   * buttons (Re-check, the build steps) name the section.
   */
  anchor(op, args) {
    const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
    switch (op) {
      case "fix":
      case "makeDefault":
      case "undoDefault":
        // The note's buttons run in the note's own card (its slot), like a fix in its row.
        return typeof a.id === "string" ? "fix:" + a.id : null;
      case "fixFolders":
        return "fix:" + ALL_FOLDERS;
      case "recheck":
        return "section:setup";
      case "toggle":
      case "projectPick":
      case "pick":
      case "choosePath":
      case "resetPath":
      case "resume":
        return typeof a.id === "string" ? "row:" + a.id : null;
      case "addProtected":
      case "removeProtected":
        return "row:" + PROTECTED_ROW;
      case "chooseOllama":
      case "clearOllama":
        return "row:" + OLLAMA_ROW;
      case "cleanBackups":
        return "row:" + BACKUPS_ROW;
      case "edit":
      case "folder":
      case "flag":
        // A chip, a time or a folder list has no row slot of its own: its run bar shows at the top, with the notice.
        return "save";
      case "testSpeed":
        return "speed";
      case "idleRetry":
        // Beside the switch it fixes, so its run bar and outcome show in that row.
        return "row:" + IDLE_ROW;
      case "build":
      case "release":
        return "section:dev";
      case "helperStop":
      case "helperRestart":
        // The button is on the Background and idle runs card.
        return "section:" + BACKGROUND_SECTION;
      case "approve":
        // The open project's own button runs in the "This project" section's approval slot. No other
        // project can be approved here (UI plan 4.3b P9).
        return a.open === true ? OPEN_APPROVAL_KEY : null;
      case "oneClick":
        // `args` is the one-click key; the open project's own key ("approval") is its slot's anchor too.
        return args === OPEN_APPROVAL_KEY ? OPEN_APPROVAL_KEY : null;
      default:
        return null;
    }
  },
  handle,
  confirm,
};

/**
 * W11: the Background Helper tab. It shares the Settings tab's view model, ops and confirmations (the idle switch, the
 * helper's line and the overnight window are one card of that state); the screen draws only that card for this id.
 * Its count and level are the helper's own, so the sidebar row warns only for a problem this screen can fix.
 */
export const helperController: TabController = {
  ...controller,
  id: "helper",
  section: "pc",
  controls: HELPER_CONTROLS,
  // The helper's line comes from the live status monitor; only the settings check is read (the idle rows).
  checks: ["prereq", "settings"],
  count: () => null,
  level: (ctx) => {
    const level = idleSwitchView(ctx, shown(ctx.check<SettingsData>("settings"))).level;
    return level === "problem" || level === "attention" ? level : null;
  },
};

/**
 * W11: the Project Settings tab (Setup, the open project). It shares the Settings view model and ops; the screen draws
 * only the "This project" section for this id. Its level is that section's own.
 */
export const projectSettingsController: TabController = {
  ...controller,
  id: "projectSettings",
  section: "setup",
  controls: PROJECT_CONTROLS,
  checks: ["prereq", "settings"],
  count: () => null,
  level: (ctx) => {
    const data = shown(ctx.check<SettingsData>("settings"));
    const level = data ? projectView(ctx, data).level : null;
    return level === "problem" || level === "attention" ? level : null;
  },
};
