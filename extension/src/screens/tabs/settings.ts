/*
 * Setup > Settings (plan 7.3): the tool's shared settings with real controls and one Save Changes,
 * their change history, this PC and its setup list with fixes, the drive speed test, and (developer
 * only) the background helper, the checked projects with write approval, and the tool's own build.
 *
 * Rules:
 *   - the screen is untrusted: every value is checked here, and folders are chosen by position in a
 *     list this file offered, never by a path the screen sends;
 *   - a settings change is held as a draft until Save Changes, which shows what changes;
 *   - a fix, an approval, a removal of approval and the install file ask inline first; that click is
 *     the owner's typed "yes" (owner ruling O1);
 *   - a fix asks, runs and reports in its own setup row, so nothing happens off screen;
 *   - the settings part and the PC part come from two checks and never replace each other.
 *
 * No vscode import.
 */
import { EnginesData } from "../../checks/kinds/engines";
import { PcData, SetupItemData } from "../../checks/kinds/pc";
import { CatalogRow, HistoryRecord, SettingsData } from "../../checks/kinds/settings";
import { CheckKind, CheckResult, PrereqData } from "../../checks/types";
import { approvalKey, approvalLabel, approvalStaleLine, changeApproval, oneClickExtras } from "../approval";
import { RunOutcome } from "../runService";
import { setupLevel, StatusLevel } from "../status";
import { ControlSpec, TabContext, TabController } from "../tab";

/** Languages offered for "all projects" besides those already chosen. */
export const COMMON_LANGUAGES = ["ar", "bg", "bn", "ca", "cs", "da", "de", "el", "es", "et", "fa", "fi", "fil", "fr", "he",
  "hi", "hr", "hu", "id", "it", "ja", "ko", "lt", "lv", "ms", "nb", "nl", "pl", "pt", "pt-BR", "ro", "ru", "sk", "sl",
  "sr", "sv", "sw", "ta", "th", "tr", "uk", "ur", "vi", "zh", "zh-TW"];

export const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
/** The overnight window offered when the user first turns it on (the helper's own default). */
export const DEFAULT_WINDOW = { start: "23:30", stop_by: "06:30", days: DAYS };
const ROLES = ["models", "cache", "tm"] as const;
type Role = typeof ROLES[number];
/** Newest changes listed; the file keeps them all. */
const MAX_HISTORY = 50;
/** Details that mean "out of date": those rows get a Re-check button (owner ruling). */
const OUT_OF_DATE = new Set(["setup.python.old", "setup.update.available"]);
/** The setup detail of "no model selected yet" (hub/setup/checks.py): fixed by a choice on Setup > Engines. */
const CHOOSE_MODEL_DETAIL = "setup.models.none_selected";
/** Fix kinds that download or start something, so the click hands on the owner go-ahead. */
const NEEDS_GO = new Set(["download_model", "start_ollama", "run_installer"]);
/** The fix kind of a missing folder; two or more of them can be created with one confirmation. */
const FOLDER_FIX = "create_folder";
/** Where the "create all" confirmation sits (not a setup item id, which never holds a space). */
const ALL_FOLDERS = "all folders";
const BUILD_MODES = ["full", "check", "test", "package", "screens"];

/** Every control of the tab, by inventory id (owner rule R34). */
const controls: ControlSpec[] = [
  { fn: "settings.show", label: "Settings", gate: "auto" },
  { fn: "settings.set", label: "Save Changes", gate: "write" },
  { fn: "settings.history", label: "Change History", gate: "auto" },
  { fn: "pc_profile.check", label: "This PC", gate: "auto" },
  { fn: "pc_profile.write", label: "This PC", gate: "auto" },
  { fn: "pc_profile.live", label: "This PC", gate: "auto" },
  { fn: "setup.check", label: "Setup Check", gate: "auto" },
  { fn: "setup.fix", label: "Fix", gate: "write" },
  // The same command as Fix, once per missing folder.
  { fn: "setup.fix", label: "Create All Missing Folders", gate: "write" },
  { fn: "profile_storage.measure", label: "Test Drive Speed", gate: "write" },
  { fn: "daemon.status", label: "Background Helper", gate: "dev" },
  { fn: "daemon.signals", label: "Power and Graphics Signals", gate: "dev" },
  { fn: "projects.list", label: "Checked Projects", gate: "dev" },
  // Same wording as Review's approval button, so the user meets one name for one action.
  { fn: "projects.approve", label: "Allow Changes", gate: "dev" },
  { fn: "projects.revoke", label: "Stop Allowing Changes", gate: "dev" },
  { fn: "build.full", label: "Check and Test", gate: "dev" },
  { fn: "build.check", label: "Check Only", gate: "dev" },
  { fn: "build.test", label: "Test Only", gate: "dev" },
  { fn: "build.package", label: "Make Install File", gate: "dev" },
  { fn: "build.screens", label: "Capture Screens", gate: "dev" },
];

/** What the tab keeps between calls (TabContext.memory). */
interface Memory {
  /** Unsaved changes: dotted setting path to new value (null means "back to the default"). */
  draft?: Record<string, unknown>;
  /** The last drive test report (profile_storage --json). */
  speed?: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  /** A line about the last click that the run bar cannot show (a refused or failed save). */
  notice?: string | null;
  /** The log of a refused approval change, shown only while `notice` is still that refusal's line. */
  noticeLog?: { line: string; ref: string } | null;
  /** Which section asked the open confirmation, so the bar appears there. */
  confirmAt?: string;
  /** The setup item the open confirmation is about, so the bar appears in its row. */
  confirmItem?: string | null;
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
}

/** One fix's outcome line: its item, status, plain words and the log to open. */
interface FixLine {
  id: string;
  level: StatusLevel;
  line: string;
  logRef: string | null;
  /** The setup check this line was written against; a newer one makes it out of date. */
  until?: string | null;
}

/** What a confirm click does. */
type Pending = { op: "fix"; id: string } | { op: "fixFolders"; folders: { id: string; changes: string }[] } | { op: "approve" | "revoke"; name: string } | { op: "package" } | { op: "screens" }
  | { op: "speed"; folders: string[] };

const memoryOf = (ctx: TabContext): Memory => ctx.memory as Memory;

/** The data to show for a check: this run's, else the last good one. */
function shown<T>(result: CheckResult<T> | null): T | null {
  return result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null;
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
  return { phase: "failed" as const, line, log: log || null, logRef: log ? ctx.ref(log) : null, lastGood: result.lastGood?.at || null };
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

/** The value the controls show: the unsaved one when there is one. */
function current(data: SettingsData, memory: Memory, path: string): unknown {
  const draft = memory.draft || {};
  return path in draft ? draft[path] : savedAt(data, path);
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
 * Controls never changed through Save Changes: a folder is chosen by its place in the offered list (op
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
 * Whether Save Changes may write the row: the tool's shared settings that `settings set` reaches, not
 * read only, not a folder or button, and not confirm-marked (a change that widens what the tool may do
 * goes through its own inline confirm, whose click the tool requires; plan step 3).
 */
function savable(row: CatalogRow): boolean {
  return row.set_scope === "shared" && !!row.set_path && !row.read_only && !row.confirm && !NOT_BY_EDIT.has(row.control);
}

/** Check one value for one catalog row by its control; undefined refuses it. */
function cleanRow(row: CatalogRow, value: unknown): unknown {
  // Null puts the setting back to the value the tool applies by default, which is always allowed.
  if (value === null) {
    return null;
  }
  // A fixed list (pick, segments, or a toggle with named states such as keep-awake): only its values.
  if (row.choices.length) {
    return row.choices.some((c) => c !== null && same(c, value)) ? value : undefined;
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
 * edit is refused. `saved` is the value already saved: going back to it only drops the draft, even when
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

/** The numbers a catalog row offers for a pick ("No limit" and "Default" are drawn by the screen itself). */
function offered(data: SettingsData, path: string): number[] {
  const row = data.view.catalog?.rows.find((r) => r.set_path === path);
  return (row?.choices || []).filter((c): c is number => typeof c === "number");
}

/** Keep a change in the draft, or drop it when it matches what is saved again. */
function edit(ctx: TabContext, data: SettingsData, path: string, value: unknown): void {
  const memory = memoryOf(ctx);
  const draft = { ...(memory.draft || {}) };
  if (same(savedAt(data, path), value)) {
    delete draft[path];
  } else {
    draft[path] = value;
  }
  memory.draft = draft;
  memory.notice = null;
}

/**
 * The plain version of a model tag ("qwen3.5:9b" -> "Qwen 3.5, 9B") from the engine check's model list,
 * when the Engines tab beside this one has read it; null otherwise. Read only, never scheduled from here.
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
  // Red or yellow for an open item is decided in ../status, the same as on the Engines tab.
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
    // Python's preview lines name the tag; the version replaces it where one is known.
    preview: (item.preview || []).map((line) => (tag && version ? line.split(tag).join(version) : line)),
    // Fix: "no model selected" sent the tool's command-line steps (a scripts/ path an installed copy
    // does not have); the screen shows a button to Setup > Engines instead, so no command is sent.
    choose: item.detail === CHOOSE_MODEL_DETAIL,
    instructions: item.detail === CHOOSE_MODEL_DETAIL ? [] : item.instructions || [],
    // An administrator-only change is never run from here: instructions with Copy instead.
    fixable: item.state === "fixable" && !item.needs_admin,
    // A missing folder the "create all" button covers.
    folder: isMissingFolder(item),
    admin: !!item.needs_admin,
    downloadBytes: item.download_bytes,
    recheck: OUT_OF_DATE.has(item.detail),
  };
}

/** A missing folder this screen may create: fixable, not administrator-only. */
function isMissingFolder(item: SetupItemData): boolean {
  return item.fix_kind === FOLDER_FIX && item.state === "fixable" && !item.needs_admin;
}

/** The items of the setup check that need something done. */
function openItems(ctx: TabContext): SetupItemData[] {
  return (shown(ctx.check<PcData>("pc"))?.setup || []).filter((i) => i.state !== "ok");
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

/** The settings groups, with the unsaved values already applied. */
function groups(ctx: TabContext, data: SettingsData) {
  const memory = memoryOf(ctx);
  const pc = shown(ctx.check<PcData>("pc"));
  const value = (path: string) => current(data, memory, path);
  const languages = list(value("shared.languages"));
  const window = value("shared.schedule.overnight") as { start?: string; stop_by?: string; days?: string[] } | null;
  const hours = positive(value("shared.schedule.max_gpu_hours_per_night"));
  const texts = positive(value("shared.limits.max_strings"));
  const failures = positive(value("shared.limits.max_validation_failures"));
  const speed = memory.speed ? speeds(memory.speed) : [];
  return {
    languages: { selected: languages, available: COMMON_LANGUAGES.filter((c) => !languages.includes(c)) },
    words: list(value("shared.do_not_translate")),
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

/** The unsaved changes, for the summary beside Save Changes. */
function changes(data: SettingsData, memory: Memory) {
  return Object.entries(memory.draft || {}).map(([path, to]) => ({ path, from: savedAt(data, path), to }));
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
  const projects = shown(ctx.check<SettingsData>("settings"))?.projects ?? null;
  return {
    helper: pc?.helper ? { running: pc.helper.running, state: pc.helper.status?.daemon?.state || null,
      jobs: (pc.helper.status?.jobs || []).length } : null,
    signals: pc?.signals ? Object.entries(pc.signals).map(([name, v]) => ({ name, value: JSON.stringify(v) })) : null,
    // Each row's button is one click (owner ruling): it carries a one-click token for the other state.
    // Without a token (a host that issues none) the screen falls back to the row's op, which only
    // shows the notice that nothing changed. `busy`: the row's click is being acted on, so it waits.
    projects: projects ? projects.map((p) => {
      const data: Pending = { op: p.migration_approved ? "revoke" : "approve", name: p.name };
      const key = approvalKey(p.name);
      return { name: p.name, path: p.path, approved: p.migration_approved,
        token: ctx.oneClick ? ctx.oneClick(key, data) : null, busy: Boolean(oneClickExtras(ctx, key).busy) };
    }) : null,
  };
}

/**
 * The notice for a developer-list approval click that arrived with an outdated token (OneClickStore),
 * naming what that row's button says now; null when there was none. The click is never without a
 * visible outcome.
 */
function staleApprovalLine(ctx: TabContext): string | null {
  const projects = ctx.dev ? shown(ctx.check<SettingsData>("settings"))?.projects ?? [] : [];
  const row = projects.find((p) => Boolean(oneClickExtras(ctx, approvalKey(p.name)).stale));
  // The row's button allows, or stops allowing, by its current approval (settings.dev.* labels).
  return row ? approvalStaleLine(ctx, approvalLabel(ctx, row.migration_approved, true)) : null;
}

/** True when a developer-list approval click arrived with an outdated token (see staleApprovalLine). */
function staleApprovalClick(ctx: TabContext): boolean {
  return staleApprovalLine(ctx) !== null;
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
  const setup = pcData?.setup ?? null;
  return {
    status: "ready",
    // A developer-list approval click with an outdated token changed nothing; the notice says so.
    notice: staleApprovalLine(ctx) || memory.notice || null,
    // Matched on the line, so a later notice never carries an older failure's log.
    noticeLogRef: !staleApprovalClick(ctx) && memory.noticeLog && memory.noticeLog.line === memory.notice
      ? memory.noticeLog.ref : null,
    confirmAt: memory.confirmAt || null,
    confirmItem: memory.confirmItem || null,
    fixing: memory.fixing || null,
    fixResult: currentLine(ctx, memory.fixResult),
    folderRun: memory.folderRun || null,
    folderResults: (memory.folderResults || []).map((line) => currentLine(ctx, line)).filter(Boolean),
    settings: {
      ...part(ctx, "settings", ctx.t("The settings could not be read.")),
      groups: data ? groups(ctx, data) : null,
      changes: data ? changes(data, memory) : [],
      history: data ? history(data.history) : null,
    },
    pc: {
      ...part(ctx, "pc", ctx.t("This PC could not be checked.")),
      facts: pcData ? facts(pcData) : null,
      setup: setup ? {
        open: setup.filter((i) => i.state !== "ok").map((i) => setupRow(i, ctx)),
        fine: setup.filter((i) => i.state === "ok").map((i) => setupRow(i, ctx)),
      } : null,
    },
    dev: developer(ctx),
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
  if (result.level === "problem" && result.id !== ALL_FOLDERS && known && !openItems(ctx).some((i) => i.item_id === result.id)) {
    return null;
  }
  return result;
}

/**
 * The command for one fix. --expect carries the change the person confirmed, so the tool refuses when
 * the settings moved since the list was drawn and it would now change something else.
 */
const fixArgs = (id: string, changes: string): string[] => ["setup", "fix", id, "--expect", changes];

/** The line for a finished fix run: what was done, or why not and what to do next. */
function fixOutcome(ctx: TabContext, item: SetupItemData, outcome: RunOutcome): FixLine {
  const logRef = outcome.log ? ctx.ref(outcome.log) : null;
  const base = { id: item.item_id, logRef };
  const changes = item.preview.join(" ");
  if (outcome.ok) {
    // Starting a server only sends the command; the next check says whether it answers.
    return item.fix_kind === "start_ollama"
      ? { ...base, level: "attention", line: ctx.t("Start command sent. The list is being checked again.") }
      : { ...base, level: "ok", line: ctx.t("Done: {changes}", { changes }) };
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
  const line = logRef ? ctx.t("Not fixed. {reason} Open the log, then try again.", { reason })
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
      ownerGo: NEEDS_GO.has(item.fix_kind || ""), log: "always", resultInTab: true });
    memory.fixResult = fixOutcome(ctx, item, outcome);
  } catch (err) {
    // A run that throws still ends in the row; the error text is code wording, so it is only logged.
    ctx.log?.(`setup fix ${id} threw: ${String((err as Error)?.message || err)}`);
    memory.fixResult = { id, level: "problem", logRef: null,
      line: ctx.t("Not fixed. {reason} Try again.", { reason: ctx.t("The action did not finish.") }) };
  } finally {
    // Cleared even when the run throws, so the row never spins forever.
    memory.fixing = null;
  }
  ctx.requestCheck("pc", "fix applied");
}

/**
 * Create the confirmed folders, one `setup fix` run each (the CLI makes them, with its own checks and
 * log), with the same click gate as a single Fix. A folder that fails does not stop the others; Stop,
 * or a run that cannot start at all, does, and every folder still gets a line.
 */
async function applyFolders(ctx: TabContext, folders: { id: string; changes: string }[]): Promise<void> {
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
    // The error text is code wording, so it is only logged; the screen says the action did not finish.
    ctx.log?.(`setup create folders threw: ${String((err as Error)?.message || err)}`);
    results.push({ id: ALL_FOLDERS, level: "problem", logRef: null,
      line: ctx.t("Not fixed. {reason} Try again.", { reason: ctx.t("The action did not finish.") }) });
  } finally {
    memory.fixing = null;
    memory.folderRun = null;
    // Anything here now is an "already running" note, which stopped being true with the batch.
    memory.fixResult = null;
  }
  ctx.requestCheck("pc", "folders created");
}

/** Write every unsaved change, one command each; stop at the first that fails and keep the rest. */
async function save(ctx: TabContext): Promise<void> {
  const memory = memoryOf(ctx);
  const pending = Object.entries(memory.draft || {});
  if (!pending.length) {
    ctx.refresh();
    return;
  }
  memory.notice = null;
  for (const [path, value] of pending) {
    const outcome = await ctx.run({ label: ctx.t("Saving settings"), script: "translate",
      args: ["settings", "set", "shared", path, JSON.stringify(value)], log: "always" });
    if (!outcome.ok) {
      noteRefusal(ctx, outcome);
      memory.notice = memory.notice || ctx.t("Some changes were not saved. They are still listed here.");
      break;
    }
    const left = { ...memory.draft };
    delete left[path];
    memory.draft = left;
  }
  ctx.requestCheck("settings", "settings saved");
  // The setup check reads the settings, so it runs again too.
  ctx.requestCheck("pc", "settings saved");
  ctx.refresh();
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
      memory.notice = ctx.t("The folders could not be checked, so nothing was written.");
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

/** Open the inline bar in the section that asked. */
function ask(ctx: TabContext, at: string, text: string, action: string, data: Pending): void {
  memoryOf(ctx).confirmAt = at;
  // Only a fix belongs to one row; every other question stands at the top of its section.
  memoryOf(ctx).confirmItem = data.op === "fix" ? data.id : data.op === "fixFolders" ? ALL_FOLDERS : null;
  memoryOf(ctx).notice = null;
  ctx.askConfirm({ text, action, data });
}

/** The fix button's words, saying what the click does. */
function fixLabel(ctx: TabContext, item: SetupItemData): string {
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

/** One op from the screen. */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  const data = shown(ctx.check<SettingsData>("settings"));
  const memory = memoryOf(ctx);
  if (op === "edit" && data && typeof a.path === "string") {
    // The allow-list is the catalog the tool sent with the settings (plan step 3).
    const value = cleanValue(a.path, a.value, data.view.catalog?.rows || [], savedAt(data, a.path));
    // A refused value changes nothing; the redraw puts the control back.
    if (value !== undefined) {
      edit(ctx, data, a.path, value);
    }
  } else if (op === "folder" && data && ROLES.includes(a.role as Role) && Number.isInteger(a.index)) {
    const choices = folderChoices(a.role as Role, data, shown(ctx.check<PcData>("pc")), memory);
    const index = a.index as number;
    if (index === -1 || choices[index]) {
      edit(ctx, data, `shared.storage.${a.role}`, index === -1 ? null : choices[index]);
    }
  } else if (op === "discard") {
    memory.draft = {};
    memory.notice = null;
  } else if (op === "save") {
    return save(ctx);
  } else if (op === "testSpeed") {
    return testSpeed(ctx);
  } else if (op === "recheck") {
    ctx.requestCheck("pc", "re-check");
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
  } else if (op === "approve" || op === "revoke") {
    // An op is not a click (ctx.clicked is false), so it never changes an approval: only the row
    // button's one-click token does. The screen sends the op only without a token, so the notice says
    // nothing changed rather than the click looking dead. Only developers have the list at all.
    if (ctx.dev) {
      memory.notice = approvalStaleLine(ctx);
    }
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
  } else if (ctx.dev && (pending.op === "package" || pending.op === "screens")) {
    await build(ctx, pending.op);
    return;
  } else if (ctx.dev && (pending.op === "approve" || pending.op === "revoke")) {
    // --yes carries the owner's click (ruling O1); the command still refuses protected folders.
    const memory = memoryOf(ctx);
    memory.notice = null;
    memory.noticeLog = null;
    const result = await changeApproval(ctx, pending.name, pending.op === "approve");
    // A refusal says the tool's own reason; a success shows as the row's new state after the recheck.
    if (!result.ok) {
      memory.notice = result.line;
      // The run bar steps aside for this run, so the notice carries the failure's log.
      memory.noticeLog = result.log ? { line: result.line, ref: ctx.ref(result.log) } : null;
    }
    ctx.requestCheck("settings", "approval changed");
  }
  ctx.refresh();
}

// The prerequisite check comes first on every tab: without Python nothing else can run (plan 4A.2).
export const controller: TabController = {
  id: "settings",
  section: "setup",
  checks: ["prereq", "settings", "pc"],
  controls,
  state,
  count: (ctx) => (shown(ctx.check<PcData>("pc"))?.setup ? openItems(ctx).length : null),
  // The badge takes the worst open item's level, so it is red only when a row below is red.
  level: (ctx) => (openItems(ctx).some((i) => setupLevel(i.detail) === "problem") ? "problem" : "attention"),
  handle,
  confirm,
};
