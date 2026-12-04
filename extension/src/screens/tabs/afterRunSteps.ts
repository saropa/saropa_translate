/*
 * Setup > Languages, section "After translation finishes" (UI plan 4.3a section 8, 9.6, work item 18): the
 * project's own steps after a translation run, over `translate.py after_run` (docs/contracts/after-run.v1.md).
 *
 * Each step shows its command, whether it is allowed on this PC, "Run automatically after a run: Off / On" (Off by
 * default) and Run Now, with its last result, the time and Open Log. The owner's own act is needed to allow a step,
 * to turn its automatic run on and to run it (the click: one-click tokens for a step that can be undone, an inline
 * confirm that shows the step's note first for one marked irreversible, which then runs with --confirm-irreversible).
 * Turning a step off needs no click. Steps are added from a preset (Saropa Contacts' upload) or by name and command,
 * and removed, through `projconf change --op add-after-step|remove-after-step` (the tool's copy; Save to Project
 * puts a change into a project with its own settings file).
 *
 * The automatic run itself is started by services/afterRunAuto.ts when a translation run ends; this section shows
 * whether it waits for the Git step and how the last one went. Nothing here ever runs a step without a click.
 *
 * No vscode import.
 */
import { AfterRunData } from "../../checks/kinds/afterRun";
import { AfterRunReason, AfterRunResult, AfterRunRun, AfterRunStep, AfterRunSteps, ProjectConfigChange } from "../../checks/types";
import { AFTER_RUN_ANCHOR, AfterRunLast, afterRunKey, readLastRun, readWaiting } from "../../services/afterRunAuto";
import { ConfirmRequest, TabContext } from "../tab";

/** The result line of one click, in the card of the step (or the section) it belongs to. */
export interface StepNote {
  level: "ok" | "attention" | "problem";
  line: string;
  /** Open Log beside the line. */
  logRef?: string;
  /** The last output lines of a step that ran. */
  tail?: string[];
}

/** One step as the screen draws it. */
export interface StepView {
  name: string;
  command: string;
  irreversible: boolean;
  note: string | null;
  enabled: boolean;
  changed: boolean;
  auto: boolean;
  last: (AfterRunRun & { logRef: string }) | null;
  /** One-click tokens of a step that can be undone (Run Now, Turn On); null for an irreversible step (it asks). */
  runToken: string | null;
  autoToken: string | null;
  result: StepNote | null;
  /** The open inline question belongs to this step. */
  asking: boolean;
}

/** The section's view model. */
export interface AfterRunView {
  state: "loading" | "failed" | "ready";
  /** The check's failure line and its log (failed). */
  error: { line: string; logRef: string | null } | null;
  /** The list's own problem (unreadable settings, damaged record), with what to do. */
  listError: AfterRunReason | null;
  /** The project allows changes: logs go into its reports folder; else the tool's data folder. */
  approved: boolean;
  logFolder: string | null;
  steps: StepView[];
  presets: { id: string; name: string; suggested: boolean; added: boolean }[];
  /** A step change waits for Save to Project (the project has its own settings file). */
  unsaved: boolean;
  /** The result of an add, a remove or a preset, drawn by the section. */
  result: StepNote | null;
  /** The open question is about a step removal or another section-wide act. */
  asking: boolean;
  /** The automatic run: waiting for the Git step, or how the last one went. */
  auto: { waiting: boolean; last: (AfterRunLast & { logRef: string | null }) | null };
}

/** Memory keys (prefixed, so they never collide with the Languages page's own keys). */
const NOTES = "afterRun.notes";
const ASKING = "afterRun.asking";
const GENERAL = "";

/** What a confirm or one-click button of this section carries back. */
export interface AfterRunConfirm {
  kind: "afterRun";
  action: "enable" | "auto" | "run" | "remove";
  name: string;
  /** The command shown when asked, so a step changed since then is not acted on. */
  command: string;
}

/** The check's data, or its last good data while a recheck failed. */
function dataOf(ctx: TabContext): AfterRunData | null {
  const result = ctx.check<AfterRunData>("after_run");
  return (result?.ok ? result.data : result?.lastGood?.data) ?? null;
}

/** The notes by step name ("" for the section). */
function notes(ctx: TabContext): Record<string, StepNote> {
  return (ctx.memory[NOTES] as Record<string, StepNote> | undefined) ?? {};
}

/** Record one note and redraw. */
function setNote(ctx: TabContext, name: string, note: StepNote | null): void {
  const next = { ...notes(ctx) };
  if (note) {
    next[name] = note;
  } else {
    delete next[name];
  }
  ctx.memory[NOTES] = next;
}

/** The one-click data of a step's act. */
function clickData(step: AfterRunStep, action: AfterRunConfirm["action"]): AfterRunConfirm {
  return { kind: "afterRun", action, name: step.name, command: step.command };
}

/** The section's view model. `unsaved`: the project settings' Save to Project bar lists after_run. */
export function afterRunView(ctx: TabContext, unsaved: boolean): AfterRunView {
  const result = ctx.check<AfterRunData>("after_run");
  const data = dataOf(ctx);
  const own = notes(ctx);
  const asking = ctx.memory[ASKING] as string | undefined;
  const folder = ctx.project?.folder;
  const last = folder ? readLastRun(ctx.kept?.get(afterRunKey("last", folder))) : null;
  const auto = { waiting: !!folder && !!readWaiting(ctx.kept?.get(afterRunKey("waiting", folder))),
    last: last ? { ...last, logRef: last.log ? ctx.ref(last.log) : null } : null };
  const base: AfterRunView = { state: "loading", error: null, listError: null, approved: false, logFolder: null, steps: [], presets: [],
    unsaved, result: own[GENERAL] ?? null, asking: asking === GENERAL, auto };
  if (!result) {
    return base;
  }
  const error = result.ok ? null : { line: result.error?.line || ctx.t("The steps after translation could not be read."),
    logRef: result.error?.log ? ctx.ref(result.error.log) : null };
  if (!data) {
    return { ...base, state: "failed", error };
  }
  const list: AfterRunSteps = data.list;
  const names = new Set(list.steps.map((s) => s.name.toLowerCase()));
  return {
    ...base, state: "ready", error, listError: list.error, approved: list.approved, logFolder: list.log_folder,
    steps: list.steps.map((s) => ({
      name: s.name, command: s.command, irreversible: s.irreversible, note: s.note, enabled: s.enabled, changed: s.changed, auto: s.auto,
      last: s.last ? { ...s.last, logRef: ctx.ref(s.last.log) } : null,
      // Only an allowed step can run or be turned on; an irreversible one asks with its note instead of a token.
      runToken: s.enabled && !s.irreversible && ctx.oneClick ? ctx.oneClick(`afterRun:run:${s.name}`, clickData(s, "run")) : null,
      autoToken: s.enabled && !s.auto && !s.irreversible && ctx.oneClick ? ctx.oneClick(`afterRun:auto:${s.name}`, clickData(s, "auto")) : null,
      result: own[s.name] ?? null, asking: asking === s.name,
    })),
    // A preset counts as added when every one of its steps is listed (by name, any case).
    presets: data.presets.map((p) => ({ id: p.id, name: p.name, suggested: p.suggested,
      added: p.steps.length > 0 && p.steps.every((s) => names.has(s.name.toLowerCase())) })),
  };
}

/** The listed step called `name` (any case), or null. */
function stepOf(ctx: TabContext, name: unknown): AfterRunStep | null {
  if (typeof name !== "string") {
    return null;
  }
  return dataOf(ctx)?.list.steps.find((s) => s.name.toLowerCase() === name.toLowerCase()) ?? null;
}

/** The card a click's run bar and question open in: the step's own, or the section's. */
export function afterRunAnchor(op: string, args: unknown): string | null {
  const name = (args as { name?: unknown } | null)?.name;
  if (op.startsWith("after") && typeof name === "string" && op !== "afterAdd") {
    return "after:" + name;
  }
  return op.startsWith("after") ? AFTER_RUN_ANCHOR : null;
}

/** The first refusal's reason of an answer, if any. */
function refusalOf(json: unknown): AfterRunReason | null {
  const doc = json as { refused?: AfterRunReason[] } | null;
  return doc?.refused?.length ? doc.refused[0] : null;
}

/** Run one switch act (enable, disable, auto on/off) and record its line; the list is read again. */
async function switchAct(ctx: TabContext, step: AfterRunStep, args: string[], label: string, done: string): Promise<void> {
  const folder = ctx.project!.folder;
  const out = await ctx.run({ label, script: "translate", args: ["after_run", folder, ...args, "--json"], log: "onFailure" });
  const refused = refusalOf(out.json);
  setNote(ctx, step.name, refused ? { level: "attention", line: refused.reason }
    : out.ok ? { level: "ok", line: done }
      : out.reason === "cancel" ? null
        : { level: "problem", line: out.summary || ctx.t("It did not work. Open the log, then try again."), ...(out.log ? { logRef: ctx.ref(out.log) } : {}) });
  ctx.requestCheck("after_run", "step changed");
  ctx.refresh();
}

/** Run Now: the step runs in the project folder; its result, time and log are shown in its card. */
async function runStep(ctx: TabContext, step: AfterRunStep): Promise<void> {
  const folder = ctx.project!.folder;
  const out = await ctx.run({ label: ctx.t("Running {step}", { step: step.name }), script: "translate",
    args: ["after_run", folder, "run", step.name, ...(step.irreversible ? ["--confirm-irreversible"] : []), "--json"], log: "always",
    // The step runs the project's own command in its folder, so it may change any file there.
    writesProject: true, writesLocales: "all", resultInTab: true });
  const doc = out.json as AfterRunResult | null;
  const refused = refusalOf(doc);
  const ran = doc?.schema === "after-run-result.v1" ? doc.runs[0] : undefined;
  if (refused) {
    setNote(ctx, step.name, { level: "attention", line: refused.reason });
  } else if (ran) {
    const words = ctx.t("{result}. Took {seconds} s.", { result: ran.result, seconds: Math.round(ran.seconds * 10) / 10 });
    setNote(ctx, step.name, { level: ran.status === "done" ? "ok" : "problem", line: words, logRef: ctx.ref(ran.log),
      tail: (ran.tail || []).slice(-40) });
  } else if (out.reason !== "cancel") {
    setNote(ctx, step.name, { level: "problem", line: out.summary || ctx.t("The step could not start. Open the log, then try again."),
      ...(out.log ? { logRef: ctx.ref(out.log) } : {}) });
  } else {
    setNote(ctx, step.name, null);
  }
  ctx.requestCheck("after_run", "step ran");
  ctx.refresh();
}

/** One projconf change (add-after-step, remove-after-step); its line goes in the section. */
async function changeSteps(ctx: TabContext, op: "add-after-step" | "remove-after-step", values: string[], done: string): Promise<boolean> {
  const folder = ctx.project!.folder;
  for (const value of values) {
    const out = await ctx.run({ label: op === "add-after-step" ? ctx.t("Adding a step after translation") : ctx.t("Removing a step after translation"),
      script: "translate", args: ["projconf", folder, "change", "--op", op, "--value", value, "--json"], log: "onFailure" });
    const refused = (out.json as ProjectConfigChange | null)?.refused;
    if (refused?.length || !out.ok) {
      setNote(ctx, GENERAL, out.reason === "cancel" ? null : { level: refused?.length ? "attention" : "problem",
        line: refused?.length ? refused[0].reason : out.summary || ctx.t("It did not work. Open the log, then try again."),
        ...(out.log ? { logRef: ctx.ref(out.log) } : {}) });
      ctx.requestCheck("projconf", "steps changed");
      ctx.refresh();
      return false;
    }
  }
  setNote(ctx, GENERAL, { level: "ok", line: done });
  // The list comes from the settings (the after_run check follows projconf), and the save bar may now list the change.
  ctx.requestCheck("projconf", "steps changed");
  ctx.refresh();
  return true;
}

/** Ask in the step's card (or the section) before an act that needs the owner's click. */
function ask(ctx: TabContext, owner: string, request: ConfirmRequest): void {
  ctx.memory[ASKING] = owner;
  ctx.askConfirm(request);
  ctx.refresh();
}

/** The longest name and command a person may type (the settings keep them; a screen never sends more). */
const MAX_NAME = 80;
const MAX_COMMAND = 2000;

/** Every op of the section. True when the op was this section's. */
export async function handleAfterRun(op: string, args: unknown, ctx: TabContext): Promise<boolean> {
  if (!op.startsWith("after")) {
    return false;
  }
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  if (!ctx.project) {
    ctx.refresh();
    return true;
  }
  if (op === "afterRecheck") {
    ctx.requestCheck("after_run", "check again");
    ctx.requestCheck("projconf", "check again");
    ctx.refresh();
    return true;
  }
  if (op === "afterAddPreset") {
    const preset = dataOf(ctx)?.presets.find((p) => p.id === a.id);
    if (!preset) {
      ctx.requestCheck("after_run", "presets changed");
      ctx.refresh();
      return true;
    }
    // Adding only lists the steps: each still needs Allow on this PC before it can run.
    await changeSteps(ctx, "add-after-step", preset.steps.map((s) => JSON.stringify(s)),
      ctx.t("{name} was added. Allow each step on this PC before it can run.", { name: preset.name }));
    return true;
  }
  if (op === "afterAdd") {
    const name = typeof a.name === "string" ? a.name.trim() : "";
    const command = typeof a.command === "string" ? a.command.trim() : "";
    // Both are needed, on one line each and of a sane length; the line says what is missing.
    if (!name || !command || name.length > MAX_NAME || command.length > MAX_COMMAND || /[\r\n]/.test(name + command)) {
      setNote(ctx, GENERAL, { level: "attention", line: ctx.t("Type a name and a command (one line each), then click Add Step.") });
      ctx.refresh();
      return true;
    }
    const step = { name, command, irreversible: a.irreversible === true };
    await changeSteps(ctx, "add-after-step", [JSON.stringify(step)],
      ctx.t("{step} was added. Allow it on this PC before it can run.", { step: name }));
    return true;
  }
  const step = stepOf(ctx, a.name);
  if (!step) {
    // The step is gone or renamed since the screen drew it: read the list again.
    setNote(ctx, GENERAL, { level: "attention", line: ctx.t("The list changed since it was shown. Check it and click again.") });
    ctx.requestCheck("after_run", "step not found");
    ctx.refresh();
    return true;
  }
  switch (op) {
    case "afterAllow":
      ask(ctx, step.name, { text: ctx.t("Allow {step} to run on this PC? It runs: {command}", { step: step.name, command: step.command }),
        action: ctx.t("Allow Step"), data: clickData(step, "enable"), anchor: "after:" + step.name });
      return true;
    case "afterDisallow":
      // Taking the permission back only stops something from running, so no question.
      await switchAct(ctx, step, ["disable", step.name], ctx.t("Stopping {step} from running", { step: step.name }),
        ctx.t("{step} no longer runs on this PC.", { step: step.name }));
      return true;
    case "afterAuto":
      if (a.on !== true) {
        await switchAct(ctx, step, ["auto", step.name, "off"], ctx.t("Turning off the automatic run"),
          ctx.t("{step} no longer runs by itself.", { step: step.name }));
        return true;
      }
      // On for an irreversible step: the note first, because the opt-in is then the only consent each run gets.
      ask(ctx, step.name, { text: ctx.t("{note} Run {step} by itself after every translation run?", { note: step.note || "", step: step.name }).trim(),
        action: ctx.t("Turn On"), data: clickData(step, "auto"), anchor: "after:" + step.name });
      return true;
    case "afterRun":
      // An irreversible step asks with its note; one that can be undone runs from its one-click token (confirm()).
      ask(ctx, step.name, { text: step.irreversible
        ? ctx.t("{note} Run {step} now?", { note: step.note || "", step: step.name }).trim()
        : ctx.t("Run {step} now? It runs: {command}", { step: step.name, command: step.command }),
      action: ctx.t("Run Now"), data: clickData(step, "run"), anchor: "after:" + step.name });
      return true;
    case "afterRemove":
      ask(ctx, step.name, { text: ctx.t("Remove {step} from this project's steps after translation?", { step: step.name }),
        action: ctx.t("Remove Step"), data: clickData(step, "remove"), anchor: "after:" + step.name });
      return true;
    default:
      ctx.refresh();
      return true;
  }
}

/** The answer to the section's question or one-click button. True when the data was this section's. */
export async function confirmAfterRun(data: unknown, ctx: TabContext): Promise<boolean> {
  const d = data as AfterRunConfirm | null;
  if (!d || d.kind !== "afterRun") {
    return false;
  }
  ctx.memory[ASKING] = undefined;
  const step = stepOf(ctx, d.name);
  // Only the owner's real click acts, and only on the step as it was shown.
  if (!ctx.clicked || !ctx.project || !step || step.command !== d.command) {
    if (ctx.clicked) {
      setNote(ctx, d.name, { level: "attention", line: ctx.t("The step changed since it was shown. Check it and click again.") });
      ctx.requestCheck("after_run", "step changed");
    }
    ctx.refresh();
    return true;
  }
  switch (d.action) {
    case "enable":
      await switchAct(ctx, step, ["enable", step.name], ctx.t("Allowing {step}", { step: step.name }),
        ctx.t("{step} is allowed on this PC.", { step: step.name }));
      break;
    case "auto":
      await switchAct(ctx, step, ["auto", step.name, "on", ...(step.irreversible ? ["--confirm-irreversible"] : [])],
        ctx.t("Turning on the automatic run"), ctx.t("{step} now runs by itself after every translation run.", { step: step.name }));
      break;
    case "run":
      await runStep(ctx, step);
      break;
    case "remove":
      await changeSteps(ctx, "remove-after-step", [step.name], ctx.t("{step} was removed.", { step: step.name }));
      break;
  }
  return true;
}

/** Any other answer closes this section's question too, so its bar is not left open in a step's card. */
export function forgetAfterRunQuestion(ctx: TabContext): void {
  ctx.memory[ASKING] = undefined;
}
