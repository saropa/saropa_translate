/*
 * Setup > After Translating: the project's own steps after a translation run (publish the translations, regenerate
 * code, check tools), as one plain step of Setup.
 *
 * Why its own tab: the steps used to be the last, closed card of Setup > Languages ("After translation finishes"),
 * below eight other parts, and nobody found them. Here they are a Setup step named for the task, listed right after
 * Languages. Each step shows one plain sentence of what it does and why, a switch (off until the owner turns it on),
 * Run Now, its last result and the log. A project the tool recognizes (Saropa Contacts, saropa.com) is offered its
 * ready-made steps in a picker with the matching choice already selected; nothing is added or run without a click.
 *
 * Everything the page does is afterRunSteps.ts (the view model, every op and the confirm), so the rules there hold
 * unchanged: a step runs only after the owner allows it on this PC, the automatic run is opt-in and off by default, an
 * irreversible step asks with its note first, and every click leaves a visible line in the step's own card.
 *
 * No vscode import.
 */
import { PrereqData, ProjectConfig } from "../../checks/types";
import { StatusLevel } from "../status";
import { ControlSpec, TabContext, TabController } from "../tab";
import { stepped } from "../steps";
import { AfterRunView, afterRunAnchor, afterRunView, confirmAfterRun, forgetAfterRunQuestion, handleAfterRun } from "./afterRunSteps";

/** The tab's whole view model. */
export interface AfterState {
  /** "unavailable": Python or the tool is missing, so nothing below can be read; "ready": the steps are drawn. */
  view: "unavailable" | "ready";
  /** The missing prerequisite (view "unavailable"). */
  prereq: { state: PrereqData["state"]; version: string | null; minimum: string; path: string | null } | null;
  /** The open project's name, for the page's own words. */
  project: string | null;
  /** The steps, the ready-made choices, the automatic run's state and the app's files (afterRunSteps.ts). */
  afterRun: AfterRunView;
}

/** The one control of the tab, by inventory id (owner rule R34: every function is reachable from a control). */
export const CONTROLS: ControlSpec[] = [
  { fn: "after_run", label: "After Translating", gate: "write" },
];

/** True when the project settings' unsaved change list names a step (it waits for Save to Project on Languages). */
function unsaved(ctx: TabContext): boolean {
  const result = ctx.check<ProjectConfig>("projconf");
  const config = result?.ok ? result.data : result?.lastGood?.data;
  return !!config?.save_preview?.diff.some((d) => d.field === "after_run" || d.field.startsWith("after_run"));
}

/** The tab's view model from the check results (pure, so the tests drive it with plain contexts). */
export function afterState(ctx: TabContext): AfterState {
  const pre = ctx.check<PrereqData>("prereq");
  const prereq = pre?.ok ? pre.data : null;
  const view = afterRunView(ctx, unsaved(ctx));
  const project = ctx.project?.name ?? null;
  // A missing prerequisite wins, as on every tab: no step can be read or run until it is fixed.
  if (prereq && prereq.state !== "ok") {
    return { view: "unavailable", project, afterRun: view,
      prereq: { state: prereq.state, version: prereq.python.version, minimum: prereq.minimum, path: prereq.python.path } };
  }
  return { view: "ready", prereq: null, project, afterRun: view };
}

/**
 * The sidebar level: attention while a step was changed since it was allowed or its Python is gone, because
 * the page then holds the fix (Allow Step, or the Python list). Everything else on the page is a choice, not a warning.
 */
function level(ctx: TabContext): StatusLevel | null {
  const view = afterRunView(ctx, false);
  const broken = view.steps.some((s) => s.changed || (s.python !== null && !s.python.ok));
  return broken ? "attention" : null;
}

export const controller: TabController = {
  id: "after",
  section: "setup",
  // prereq first, as on every tab; after_run for the steps; app_files for where the app's own copy of the translation
  // files is; projconf for the "waits for Save to Project" line.
  checks: ["prereq", "projconf", "after_run", "app_files"],
  controls: CONTROLS,
  state: (ctx) => afterState(ctx),
  // The sidebar shows numbers only for Translate, Review, Problems and Issues (UI plan 4.1).
  count: () => null,
  level,
  /** The step's own card, or the section for adding steps, so a bar, question or error opens beside the click. */
  anchor(op, args) {
    const after = afterRunAnchor(op, args);
    if (after) {
      return after;
    }
    // A step's one-click button (Run Now, Turn On) arrives as "oneClick" with its key "afterRun:<act>:<step>".
    if (op === "oneClick" && typeof args === "string" && args.startsWith("afterRun:")) {
      return "after:" + args.split(":").slice(2).join(":");
    }
    return null;
  },
  async handle(op, args, ctx) {
    // Saving a renamed step is two writes; a Stop on the first starts no second one (steps.ts).
    ctx = stepped(ctx);
    if (op === "openLanguages") {
      // The "waits for Save to Project" line points to the save bar, which lives on Languages.
      ctx.open?.("languages");
      ctx.refresh();
      return;
    }
    if (await handleAfterRun(op, args, ctx)) {
      return;
    }
    // An unknown op is not from this tab's screen; the redraw ends any busy button.
    ctx.refresh();
  },
  async confirm(_id, ctx) {
    ctx = stepped(ctx);
    // A step allowed, turned on, run or removed only by the owner's click (afterRunSteps.confirmAfterRun).
    if (await confirmAfterRun(ctx.confirmData(), ctx)) {
      return;
    }
    // Any other answer closes the steps' question too, so its bar is not left open in a step's card.
    forgetAfterRunQuestion(ctx);
    ctx.refresh();
  },
};
