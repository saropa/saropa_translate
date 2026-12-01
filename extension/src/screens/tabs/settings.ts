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
 *   - the settings part and the PC part come from two checks and never replace each other.
 *
 * No vscode import.
 */
import { EnginesData } from "../../checks/kinds/engines";
import { PcData, SetupItemData } from "../../checks/kinds/pc";
import { HistoryRecord, SettingsData } from "../../checks/kinds/settings";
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
const TEXT_LIMITS = [100, 500, 1000, 5000, 20000];
const FAILURE_LIMITS = [1, 3, 5, 10, 20];
const GPU_HOURS = [1, 2, 4, 6, 8, 10];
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
}

/** What a confirm click does. */
type Pending = { op: "fix"; id: string } | { op: "approve" | "revoke"; name: string } | { op: "package" } | { op: "screens" }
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

/** Check one edit from the screen; undefined refuses it. */
export function cleanValue(path: string, value: unknown): unknown {
  const texts = (items: unknown, ok: RegExp): string[] | undefined =>
    Array.isArray(items) && items.every((v) => typeof v === "string" && ok.test(v.trim()))
      ? [...new Set((items as string[]).map((v) => v.trim()))] : undefined;
  const whole = (v: unknown): number | null | undefined =>
    v === null ? null : Number.isInteger(v) && (v as number) > 0 ? (v as number) : undefined;
  switch (path) {
    case "shared.languages":
      return texts(value, /^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8})*$/);
    case "shared.do_not_translate":
      return texts(value, /^[^\r\n]{1,100}$/);
    case "shared.limits.max_strings":
    case "shared.limits.max_validation_failures":
      return whole(value);
    case "shared.schedule.max_gpu_hours_per_night":
      return value === null || (typeof value === "number" && value > 0 && value <= 24) ? value : undefined;
    case "shared.schedule.overnight": {
      if (value === null) {
        return null;
      }
      const w = value as { start?: unknown; stop_by?: unknown; days?: unknown };
      const time = (v: unknown) => typeof v === "string" && /^([01]\d|2[0-3]):[0-5]\d$/.test(v);
      const days = list(w?.days);
      // At least one day: a window on no day is the same as no window, which has its own choice.
      return w && time(w.start) && time(w.stop_by) && days.length && days.every((d) => DAYS.includes(d))
        ? { start: w.start, stop_by: w.stop_by, days: DAYS.filter((d) => days.includes(d)) } : undefined;
    }
    default:
      return undefined;
  }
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
    admin: !!item.needs_admin,
    downloadBytes: item.download_bytes,
    recheck: OUT_OF_DATE.has(item.detail),
  };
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
      hourChoices: numbers(GPU_HOURS, hours),
    },
    limits: { texts, textChoices: numbers(TEXT_LIMITS, texts), failures, failureChoices: numbers(FAILURE_LIMITS, failures) },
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
    const value = cleanValue(a.path, a.value);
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
  } else if (op === "fix") {
    const item = openItems(ctx).find((i) => i.item_id === a.id);
    if (item && item.state === "fixable" && !item.needs_admin) {
      ask(ctx, "setup", ctx.t("Apply this fix? {changes}", { changes: item.preview.join(" ") }), fixLabel(ctx, item),
        { op: "fix", id: item.item_id });
      return;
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
    const item = openItems(ctx).find((i) => i.item_id === pending.id);
    // The item may be fixed or gone since the bar opened; then nothing runs.
    if (item) {
      const outcome = await ctx.run({ label: ctx.t("Applying the fix"), script: "translate", args: ["setup", "fix", item.item_id],
        ownerGo: NEEDS_GO.has(item.fix_kind || ""), log: "always" });
      noteRefusal(ctx, outcome);
      ctx.requestCheck("pc", "fix applied");
    }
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
