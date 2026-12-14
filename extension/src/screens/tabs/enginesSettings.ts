/*
 * Setup > Engine, the settings that belong beside the models (settings UI plan section 4.4, step 7).
 *
 *   - One model for every language (B37): shown only while it is set, as a yellow banner that says the
 *     fixed model replaces the table, with Use the Table Instead.
 *   - Model pinned on this PC (G6, SAROPA_QWEN_MODEL): a yellow banner naming the variable and the
 *     pinned model, with the fix to copy. The tool never changes the PC's variables (ruling O-S4).
 *   - Also read service access codes from environment variables (B58): a switch in the keys part; turning
 *     it on widens who may supply a code, so it asks inline first and saves only from that click.
 *   - Thinking off (B50): a switch, developer view only.
 *   - If this model will not load, try (B52): per installed model, the smaller installed models to try,
 *     in order; one click adds or removes one.
 *   - Allow part of this model in main memory (B51): per installed model, a switch, developer view only.
 *
 * Every label and explanation text comes from the tool's settings catalog, so screen and tool never disagree.
 * Every save is `settings set shared ...`, the command the tool's allow-list checks, and its outcome
 * stands in the row that was clicked (saving, saved, or the tool's own refusal with its log).
 *
 * No vscode import: tested without VS Code.
 */
import { thrownReason } from "../../causes";
import { CliModelRow, EnginesData } from "../../checks/kinds/engines";
import { CatalogRow, SettingsData } from "../../checks/kinds/settings";
import { CheckResult, PrereqData } from "../../checks/types";
import { RunOutcome } from "../runService";
import { StatusLevel } from "../status";
import { ConfirmRequest, TabContext } from "../tab";

/** Catalog row ids this part draws (plan section 2.2 and 2.7). */
export const FIXED_MODEL = "B37";
export const THINK_OFF = "B50";
export const OFFLOAD = "B51";
export const STEP_DOWN = "B52";
export const KEYS_FROM_ENV = "B58";
export const PINNED = "G6";

/** The memory key of the outcome lines, by row id or "<row id>:<model tag>". */
const OUTCOMES = "engines.settingOutcomes";

/** How one save went, shown in the row that was clicked. */
export interface OutcomeView {
  phase: "saving" | "saved" | "refused";
  level: StatusLevel;
  line: string | null;
  logRef: string | null;
}

/** A setting's name and (i) text from the catalog. */
export interface SettingText {
  id: string;
  label: string;
  about: string;
}

/** An on/off setting drawn as a switch. */
export interface EngineSwitch extends SettingText {
  on: boolean;
  /** The inline question shown before turning on a widening switch, or null. */
  confirm: string | null;
  outcome: OutcomeView | null;
}

/** A model named for people: its tag (sent back on a click) and its plain version. */
export interface NamedModel {
  tag: string;
  version: string;
}

/** The settings of one installed model row (B52 and, for developers, B51). */
export interface ModelSettings {
  /** The smaller models to try, in order, when this one will not load. */
  fallbacks: NamedModel[];
  /** Installed smaller models not yet in the list, for Add. */
  offered: NamedModel[];
  /** A smaller model that is not on this PC can be downloaded; the screen says so when nothing is offered. */
  canDownloadSmaller: boolean;
  /** Developer view: part of the model may run from main memory; null for everyone else. */
  offload: boolean | null;
  outcome: OutcomeView | null;
}

/** What the Engine tab shows of the settings; null parts are not drawn. */
export interface EnginesSettingsView {
  fixed: (SettingText & { model: NamedModel; outcome: OutcomeView | null }) | null;
  pinned: (SettingText & { name: string; model: string | null; fix: string | null }) | null;
  keysFromEnv: EngineSwitch | null;
  thinkOff: EngineSwitch | null;
  stepDown: SettingText | null;
  offload: SettingText | null;
  /** Per installed model, by tag. */
  models: Record<string, ModelSettings>;
}

/** What a confirmation of this part remembers until its click. */
export interface SettingPending {
  kind: "setting";
  id: string;
  value: unknown;
}

/** The newest data of a check: this run's, else the last good one kept beside a failure. */
function dataOf<T>(result: CheckResult<T> | null): T | null {
  return result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null;
}

/** A value for comparing: unset, null and missing are the same thing. */
const same = (a: unknown, b: unknown): boolean => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

/** The catalog row by id from the settings the tool sent, or null. */
function rowOf(data: SettingsData | null, id: string): CatalogRow | null {
  return data?.view.catalog?.rows.find((r) => r.id === id) || null;
}

/** The value in use of a tool-side row: what the tool reported, else the row's default. */
function effective(data: SettingsData, row: CatalogRow): unknown {
  const e = data.view.effective?.[row.id];
  return e ? e.value : row.default;
}

/**
 * The models the settings allow to run partly in normal memory, in lower case: one too big for the graphics card
 * still loads then, so Setup > Compare Models must not hold it.
 */
export function offloadTags(ctx: TabContext): string[] {
  const data = dataOf(ctx.check<SettingsData>("settings"));
  const row = rowOf(data, OFFLOAD);
  return data && row ? tags(effective(data, row)).map((t) => t.toLowerCase()) : [];
}

/** The row's name and (i) text. */
function text(row: CatalogRow): SettingText {
  return { id: row.id, label: row.label || row.id, about: row.about || "" };
}

/** The outcome lines kept for this tab. */
function outcomes(ctx: TabContext): Record<string, OutcomeView> {
  return (ctx.memory[OUTCOMES] as Record<string, OutcomeView> | undefined) || {};
}

/** A string list, whatever the file held. */
const tags = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);

/** The step-down table (B52) as saved: model tag to the smaller tags, lists only. */
function stepTable(value: unknown): Record<string, string[]> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return {};
  }
  return Object.fromEntries(Object.entries(value as Record<string, unknown>).map(([k, v]) => [k, tags(v)]));
}

/** The installed models, the ones a fallback or main-memory choice can name. */
function installed(cli: EnginesData["cli"] | null): CliModelRow[] {
  return (cli?.models || []).filter((m) => m.installed === true);
}

/** The plain version of a tag from the model list, else the tag itself. */
function named(cli: EnginesData["cli"] | null, tag: string): NamedModel {
  const row = (cli?.models || []).find((m) => m.tag.toLowerCase() === tag.toLowerCase());
  return { tag, version: row?.version || tag };
}

/**
 * The smaller installed models a row may step down to: known size, smaller than this one, never
 * itself. A row of unknown size offers none, so a click can never list a bigger model as a fallback.
 */
function smaller(cli: EnginesData["cli"] | null, row: CliModelRow): CliModelRow[] {
  const size = row.installed_size_bytes;
  if (!size) {
    return [];
  }
  return installed(cli).filter((m) => m.tag !== row.tag && !!m.installed_size_bytes && m.installed_size_bytes < size)
    .sort((a, b) => (b.installed_size_bytes || 0) - (a.installed_size_bytes || 0));
}

/**
 * Whether the model table offers a download smaller than this installed model. Both sizes must be
 * known, and a row with no offer has no Download button, so the screen never points at one.
 */
function downloadableSmaller(cli: EnginesData["cli"] | null, row: CliModelRow): boolean {
  const size = row.installed_size_bytes;
  return !!size && (cli?.models || []).some((m) => m.installed === false && m.offer !== "none"
    && !!m.download_bytes && m.download_bytes < size);
}

/** A switch for an on/off row, or null when the row is missing or not for this view. */
function switchOf(ctx: TabContext, data: SettingsData, id: string): EngineSwitch | null {
  const row = rowOf(data, id);
  // A developer row is never offered without developer functions.
  if (!row || (row.developer && !ctx.dev) || row.read_only) {
    return null;
  }
  const line = outcomes(ctx)[id] || null;
  // While its save runs the switch shows the clicked state; afterwards the tool's value again.
  const pending = ctx.memory[`${OUTCOMES}.value.${id}`];
  // Fix (clicked twice): the value also stands after a successful save until the settings check is read
  // again. Before, the switch jumped back to the old value the moment "Saving" ended (the check had not
  // re-read the file yet), so the click looked lost and the person clicked again.
  const on = typeof pending === "boolean" && holdsSaved(ctx, id, line) ? pending : effective(data, row) === true;
  return { ...text(row), on, confirm: row.confirm, outcome: line };
}

/** The time of the settings check the screen shows now, or null before the first one. */
function settingsAt(ctx: TabContext): string | null {
  return ctx.check<SettingsData>("settings")?.at ?? null;
}

/**
 * Whether a clicked value still stands for a row: while its save runs, and after it succeeded for as
 * long as the settings check shown is the one that was on screen at the click (the file has not been
 * read again). A refused save never holds the value, so the switch goes back to what is really saved.
 */
function holdsSaved(ctx: TabContext, key: string, line: OutcomeView | null): boolean {
  if (line?.phase === "saving") {
    return true;
  }
  return line?.phase === "saved" && ctx.memory[`${OUTCOMES}.at.${key}`] === settingsAt(ctx);
}

/**
 * The settings part of the Engines view, or null before the tool sent its settings catalog (an older
 * tool, or the settings not read yet): then nothing is drawn rather than a guess.
 */
export function settingsView(ctx: TabContext, settings: CheckResult<SettingsData> | null, engines: CheckResult<EnginesData> | null,
  prereq: CheckResult<PrereqData> | null): EnginesSettingsView | null {
  const data = dataOf(settings);
  const pre = prereq?.ok ? prereq.data : null;
  // Python or the tool files missing: the tab shows its card alone.
  if (!data?.view.catalog || (pre && pre.state !== "ok" && pre.state !== "no_folder")) {
    return null;
  }
  const cli = dataOf(engines)?.cli || null;
  const lines = outcomes(ctx);
  const fixedRow = rowOf(data, FIXED_MODEL);
  const fixedValue = fixedRow ? effective(data, fixedRow) : null;
  const pinRow = rowOf(data, PINNED);
  const pin = (data.view.overrides || []).find((o) => o.id === PINNED);
  const stepRow = rowOf(data, STEP_DOWN);
  const offloadRow = ctx.dev ? rowOf(data, OFFLOAD) : null;
  const table = stepRow ? stepTable(effective(data, stepRow)) : {};
  const offloaded = offloadRow ? tags(effective(data, offloadRow)) : [];
  const models: Record<string, ModelSettings> = {};
  for (const m of installed(cli)) {
    const chosen = table[m.tag] || [];
    models[m.tag] = {
      fallbacks: chosen.map((tag) => named(cli, tag)),
      offered: smaller(cli, m).filter((s) => !chosen.includes(s.tag)).map((s) => named(cli, s.tag)),
      canDownloadSmaller: downloadableSmaller(cli, m),
      offload: offloadRow ? offloaded.includes(m.tag) : null,
      outcome: lines[`${STEP_DOWN}:${m.tag}`] || lines[`${OFFLOAD}:${m.tag}`] || null,
    };
  }
  return {
    // Shown only while a fixed model is set (plan 4.4); the table then does not decide.
    fixed: fixedRow && typeof fixedValue === "string" && fixedValue ? { ...text(fixedRow), model: named(cli, fixedValue),
      outcome: lines[FIXED_MODEL] || null } : null,
    pinned: pinRow && pin ? { ...text(pinRow), name: pin.name, model: pin.hidden ? null : pin.value, fix: pin.fix } : null,
    keysFromEnv: switchOf(ctx, data, KEYS_FROM_ENV),
    thinkOff: ctx.dev ? switchOf(ctx, data, THINK_OFF) : null,
    stepDown: stepRow ? text(stepRow) : null,
    offload: offloadRow ? text(offloadRow) : null,
    models,
  };
}

/**
 * Save one shared setting through the tool (`settings set shared`), with the outcome in the clicked
 * row. Called from a click, or from a confirm click (only that one carries the click the tool needs for
 * a widening change; the tool still refuses it in an agent session, and the row shows that refusal).
 */
export async function saveSetting(ctx: TabContext, key: string, path: string, value: unknown): Promise<void> {
  const set = (line: OutcomeView) => {
    ctx.memory[OUTCOMES] = { ...outcomes(ctx), [key]: line };
  };
  set({ phase: "saving", level: "checking", line: null, logRef: null });
  // A switch shows the clicked state while the save runs.
  ctx.memory[`${OUTCOMES}.value.${key}`] = value;
  // The check on screen at the click: the clicked value stands until a newer one replaces it (holdsSaved).
  ctx.memory[`${OUTCOMES}.at.${key}`] = settingsAt(ctx);
  ctx.refresh();
  let outcome: RunOutcome;
  try {
    outcome = await ctx.run({ label: ctx.t("Saving settings"), script: "translate",
      args: ["settings", "set", "shared", path, JSON.stringify(value)], log: "always", resultInTab: true });
  } catch (err) {
    // The whole error is logged; the row quotes its first line, so the log is not the only place it is.
    ctx.log?.(`engines setting ${key} threw: ${String((err as Error)?.message || err)}`);
    set({ phase: "refused", level: "problem", logRef: null,
      line: ctx.t("Not saved. {reason} Try again.", { reason: thrownReason(ctx.t, err) }) });
    ctx.refresh();
    return;
  }
  if (outcome.ok) {
    set({ phase: "saved", level: "ok", line: ctx.t("Saved."), logRef: null });
  } else if (outcome.reason === "busy" || outcome.reason === "disabled" || outcome.reason === "no_tool") {
    // A run that never started is not a refusal by the tool: its summary says why, in yellow.
    set({ phase: "refused", level: "attention", line: outcome.summary, logRef: null });
  } else {
    // The tool's own last message is the reason (a refused confirm click names the agent session).
    const reason = outcome.message || outcome.summary;
    ctx.log?.(`engines setting ${key} refused (${outcome.reason} ${outcome.code ?? ""}): ${reason}`);
    set({ phase: "refused", level: "problem", logRef: outcome.log ? ctx.ref(outcome.log) : null,
      line: ctx.t("Not saved. {reason}", { reason }) });
  }
  ctx.requestCheck("settings", "engines setting saved");
  ctx.refresh();
}

/** A string argument, or null. */
function str(args: unknown, name: string): string | null {
  const v = args && typeof args === "object" ? (args as Record<string, unknown>)[name] : undefined;
  return typeof v === "string" && v.length > 0 && v.length <= 200 ? v : null;
}

/** The settings and engine data a click is checked against, or null when either is missing. */
function inputs(ctx: TabContext): { data: SettingsData; cli: EnginesData["cli"] } | null {
  const data = dataOf(ctx.check<SettingsData>("settings"));
  const cli = dataOf(ctx.check<EnginesData>("engines"))?.cli;
  return data?.view.catalog && cli ? { data, cli } : null;
}

/**
 * One op of this part. True when the op was one of these (handled, or refused with a redraw so the
 * click still ends visibly); false for any other op. Every check runs against what the screen was
 * offered: an unknown row, a model not on this PC or a bigger fallback changes nothing.
 */
export async function handleSettingOp(op: string, args: unknown, ctx: TabContext): Promise<boolean> {
  if (!["useTable", "setting", "fallback", "offload"].includes(op)) {
    return false;
  }
  const got = inputs(ctx);
  if (!got) {
    ctx.refresh();
    return true;
  }
  const { data, cli } = got;
  if (op === "useTable") {
    const row = rowOf(data, FIXED_MODEL);
    // Only while a fixed model is set; null hands every language back to the model table.
    if (row?.set_path && typeof effective(data, row) === "string") {
      await saveSetting(ctx, FIXED_MODEL, row.set_path, null);
      // The model in use may change with it, so the engine check runs again too.
      ctx.requestCheck("engines", "model table");
      return true;
    }
  } else if (op === "setting") {
    const id = str(args, "id");
    const on = args && typeof args === "object" ? (args as Record<string, unknown>).on : undefined;
    const row = id === KEYS_FROM_ENV || id === THINK_OFF ? rowOf(data, id) : null;
    // Thinking off is developer view only (plan 4.4); a value must be a real true or false.
    if (row?.set_path && typeof on === "boolean" && (!row.developer || ctx.dev) && (id !== THINK_OFF || ctx.dev)) {
      // Widening (anything but the default) on a confirm-marked row goes through the confirm path (the rule settings
      // set applies). Owner ruling: the switch's click is the go-ahead (reversible), so the question is direct; its
      // sentence is shown in the switch's own row (engines.js switchRow) so the widening stays visible.
      if (row.confirm && !same(on, row.default)) {
        const request: ConfirmRequest = { text: row.confirm, action: on ? ctx.t("Turn On") : ctx.t("Turn Off"),
          data: { kind: "setting", id: row.id, value: on } satisfies SettingPending, direct: true };
        ctx.askConfirm(request);
        ctx.refresh();
        return true;
      }
      await saveSetting(ctx, row.id, row.set_path, on);
      return true;
    }
  } else if (op === "fallback") {
    const row = rowOf(data, STEP_DOWN);
    const model = installed(cli).find((m) => m.tag === str(args, "tag"));
    const add = str(args, "add");
    const remove = str(args, "remove");
    if (row?.set_path && model) {
      const table = stepTable(effective(data, row));
      const chosen = table[model.tag] || [];
      let next: string[] | null = null;
      // Add only a smaller installed model not yet listed; remove only one that is listed.
      if (add && smaller(cli, model).some((s) => s.tag === add) && !chosen.includes(add)) {
        next = [...chosen, add];
      } else if (remove && chosen.includes(remove)) {
        next = chosen.filter((t) => t !== remove);
      }
      if (next) {
        const updated = { ...table, [model.tag]: next };
        // An empty list is dropped, so the file keeps no entry that says nothing.
        if (!next.length) {
          delete updated[model.tag];
        }
        await saveSetting(ctx, `${STEP_DOWN}:${model.tag}`, row.set_path, updated);
        return true;
      }
    }
  } else if (op === "offload" && ctx.dev) {
    const row = rowOf(data, OFFLOAD);
    const model = installed(cli).find((m) => m.tag === str(args, "tag"));
    const on = args && typeof args === "object" ? (args as Record<string, unknown>).on : undefined;
    if (row?.set_path && model && typeof on === "boolean") {
      const list = tags(effective(data, row)).filter((t) => t !== model.tag);
      await saveSetting(ctx, `${OFFLOAD}:${model.tag}`, row.set_path, on ? [...list, model.tag] : list);
      return true;
    }
  }
  // Anything else the screen sent: nothing changes, and the redraw puts the control back.
  ctx.refresh();
  return true;
}

/** The confirm click of a widening switch: looked up again, since the catalog may have changed since. */
export async function confirmSetting(pending: SettingPending, ctx: TabContext): Promise<void> {
  const data = dataOf(ctx.check<SettingsData>("settings"));
  const row = pending.id === KEYS_FROM_ENV ? rowOf(data, pending.id) : null;
  if (!row?.set_path || typeof pending.value !== "boolean") {
    ctx.refresh();
    return;
  }
  await saveSetting(ctx, row.id, row.set_path, pending.value);
}
