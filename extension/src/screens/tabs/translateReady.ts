/*
 * Translate > "Translation readiness": one status line above the Translate button that proves each link of the path a
 * click takes, without translating anything (pure; no vscode import).
 *
 * The links, in the order a click meets them:
 *   guard     the child environment this window spawns with carries no AI-agent-session marker (the Python gate
 *             would refuse the run otherwise). Proven by the read-only `readiness` check, which runs with the very
 *             environment pageGate.childEnvFor builds for a click.
 *   helper    the background helper answers and its own environment is clean (status idle_check.refused), and it
 *             runs the same tool files this window would start (status hub_version).
 *   project   the open folder resolves to a registry name the helper's queue accepts.
 *   engine    Ollama or llama.cpp is reachable and a model is chosen and present (the engine check's own lines).
 *   graphics  no other program holds the graphics card.
 *   versions  the tool files and this extension agree on major.minor.
 *
 * UI rule (CLAUDE.md "UI warnings"): every item that is not green carries its fix button, or a plain sentence that
 * says what to do and where (`fix` absent and `level` "neutral" is information, never a warning). Which fix button
 * belongs to which item is decided here once, so a screen cannot draw a warning without it.
 */
import { CheckResult } from "../../checks/types";
import { HelperState } from "../../services/helperMonitor";
import { REFUSED_AGENT_SESSION } from "../../services/helperRestart";
import { StatusDoc } from "../../types";
import type { ChecklistItem } from "./translate";
import { TabContext } from "../tab";

/** The readiness.v1 document (scripts/.shared/hub/cli/readiness.py), as far as the screen reads it. */
export interface ReadinessDoc {
  schema: "readiness.v1";
  guard: { ok: boolean; markers: string[] };
  scope: { arg: string; state: "ok" | "not_registered" | "unknown_project" | "registry_damaged"; name: string | null;
    registered: boolean; queue_name_ok: boolean; approved: boolean; detail: string | null };
  locks: { gpu: { state: "free" | "held" | "stale"; label: string; pid: number } };
  versions: { tool: string | null; extension: string | null; compatible: boolean | null };
}

/** True when *json* is a readiness.v1 document with every block the screen reads. */
export function isReadinessDoc(json: unknown): json is ReadinessDoc {
  const d = json as Partial<ReadinessDoc> | null;
  return !!d && d.schema === "readiness.v1" && !!d.guard && Array.isArray(d.guard.markers) && !!d.scope && !!d.locks?.gpu
    && !!d.versions;
}

/** The links, in click order. */
export type ReadyId = "guard" | "helper" | "project" | "engine" | "graphics" | "versions";

/**
 * What a fix button does (the screen words the label from the act, translate.en.json "translate.ready.fix.<act>"):
 *   restart_helper  Restart Background Helper (a clean helper from this window's environment)
 *   recheck         Check Again (the project check registers the open folder; every check reads again)
 *   engine          Open Engine (Setup > Engine, where the engine is started and a model chosen)
 *   projects        Open Projects (Setup > Projects)
 *   settings        Open Settings (Setup > Settings, where the tool folder and the helper are)
 *   reload          Reload Window (the window then starts every process from a fresh environment)
 */
export interface ReadyFix {
  act: "restart_helper" | "recheck" | "engine" | "projects" | "settings" | "helper" | "reload";
}

/** One link as the screen draws it. */
export interface ReadyItem {
  id: ReadyId;
  /** The status colors: ok green, attention yellow, problem red; checking a spinner; neutral plain information. */
  level: "ok" | "attention" | "problem" | "checking" | "neutral";
  /** The sentence's variant (translate.en.json "translate.ready.<id>.<state>"). */
  state: string;
  /** Values the sentence names (a project, a program, two versions). */
  params?: Record<string, string>;
  fix?: ReadyFix;
  /** True when the Translate click would be refused or fail because of this link: the button then says so in place. */
  blocks?: true;
}

/** The whole line. */
export interface ReadyView {
  /** The worst level of the items: the status line's color. */
  level: "ok" | "attention" | "problem" | "checking";
  /** ready: nothing to do; attention: something to fix; problem: the click would fail; checking: still reading. */
  summary: "ready" | "attention" | "problem" | "checking";
  items: ReadyItem[];
  /** The first link that would make the click fail, for the sentence and fix under the Translate button; else null. */
  blocking: ReadyItem | null;
  /** What the last Restart Background Helper press left to say ("busy": a job runs, press again to end it). */
  restartNote: "" | "auto" | "busy" | "failed";
}

/** What the model reads; every member is plain data so the tests build it by hand. */
export interface ReadyInputs {
  /** The newest readiness check's document; null while none answered or after a failure. */
  doc: ReadinessDoc | null;
  /** True when the check ended with a failure (the tool files may be older than this extension). */
  failed: boolean;
  helper: HelperState;
  /** The helper's last status document; null while none answers. */
  helperDoc: StatusDoc | null;
  /** The engine checklist's first line that stops a run (ChecklistItem id and model), or null when it is ready. */
  engineBlock: { id: string; model?: string } | null;
  /** The engine check has not answered yet. */
  engineChecking: boolean;
  restartNote: "" | "auto" | "busy" | "failed";
}

/** Severity order for picking the worst level. */
const RANK: Record<ReadyItem["level"], number> = { ok: 0, neutral: 0, checking: 1, attention: 2, problem: 3 };

/** The helper link: its state, its own environment and the tool files it runs. */
function helperItem(i: ReadyInputs): ReadyItem {
  const refused = i.helperDoc?.idle_check?.refused === REFUSED_AGENT_SESSION;
  const hub = i.helperDoc?.hub_version ?? null;
  const tool = i.doc?.versions.tool ?? null;
  if (i.helper === "checking" || i.helper === "starting") {
    return { id: "helper", level: "checking", state: "checking" };
  }
  // Refuses every job as an AI agent session: it was started with the markers (an old helper, or VS Code opened from an
  // agent's terminal). A restart from this window gives it a clean environment. Not a block: the Translate click
  // replaces such a helper by itself before sending its job (extension.ts runQueue), so the button stays usable.
  if (i.helper === "running" && refused) {
    return { id: "helper", level: "problem", state: "agent_session", fix: { act: "restart_helper" } };
  }
  // Runs older (or newer) tool files than this window would start: jobs would use files that no longer match.
  if (i.helper === "running" && hub && tool && hub !== tool) {
    return { id: "helper", level: "attention", state: "old_files", params: { running: hub, current: tool }, fix: { act: "restart_helper" } };
  }
  if (i.helper === "running") {
    return { id: "helper", level: "ok", state: "ok" };
  }
  // A process is there and does not answer: a restart replaces it.
  if (i.helper === "no_answer") {
    return { id: "helper", level: "attention", state: "silent", fix: { act: "restart_helper" } };
  }
  // Nothing is there: the click starts one itself (or runs in this window); information, not a warning.
  return { id: "helper", level: "neutral", state: "stopped" };
}

/** The project link: the open folder as the helper's queue names it. */
function projectItem(doc: ReadinessDoc | null, checking: boolean): ReadyItem {
  if (!doc) {
    return { id: "project", level: checking ? "checking" : "neutral", state: checking ? "checking" : "unknown" };
  }
  const scope = doc.scope;
  if (scope.state === "registry_damaged") {
    // Nothing can be named until the project list is repaired: a click cannot work. Setup > Projects explains it.
    return { id: "project", level: "problem", state: "registry_damaged", fix: { act: "projects" }, blocks: true };
  }
  if (scope.state === "unknown_project" || scope.state === "not_registered") {
    // The project check registers the open folder by itself; Check Again runs it now.
    return { id: "project", level: "attention", state: "not_registered", fix: { act: "recheck" } };
  }
  const name = scope.name ?? "";
  // A registered name the queue's validator would refuse (a space, a very long name): the job is queued tool-wide and
  // still runs, so this is information.
  if (!scope.queue_name_ok) {
    return { id: "project", level: "neutral", state: "tool_wide", params: { project: name } };
  }
  return { id: "project", level: "ok", state: "ok", params: { project: name } };
}

/** The engine link, from the engine checklist the tab already reads. */
function engineItem(i: ReadyInputs): ReadyItem {
  if (i.engineBlock) {
    // Setup > Engine starts it, installs it or chooses a model; the numbered steps beside the button carry the in-place fixes.
    return { id: "engine", level: "attention", state: i.engineBlock.id, params: { model: i.engineBlock.model ?? "" }, fix: { act: "engine" } };
  }
  return i.engineChecking ? { id: "engine", level: "checking", state: "checking" } : { id: "engine", level: "ok", state: "ok" };
}

/**
 * Pure: every link and the worst level. A link the check could not read yet is "checking"; a check that failed (the tool
 * files cannot report readiness, so they are older than this extension) says so on the versions link with its fix.
 */
export function readinessView(i: ReadyInputs): ReadyView {
  const items: ReadyItem[] = [];
  const checking = !i.doc && !i.failed;
  // guard: the proof that a click's environment is clean.
  if (i.doc && !i.doc.guard.ok) {
    // Markers survived the strip: a window reload starts every process from a fresh environment. The click would be refused.
    items.push({ id: "guard", level: "problem", state: "refused", params: { count: String(i.doc.guard.markers.length) },
      fix: { act: "reload" }, blocks: true });
  } else {
    items.push({ id: "guard", level: i.doc ? "ok" : checking ? "checking" : "neutral", state: i.doc ? "ok" : checking ? "checking" : "unknown" });
  }
  items.push(helperItem(i), projectItem(i.doc, checking), engineItem(i));
  // graphics: another program on the card makes the run wait or fail to load its model.
  const gpu = i.doc?.locks.gpu;
  if (gpu?.state === "held") {
    // Nothing in this tool ends another program's run; the sentence says to wait or close it.
    items.push({ id: "graphics", level: "attention", state: "held", params: { label: gpu.label || "" } });
  } else if (gpu?.state === "stale") {
    // A record left by a program that is gone: the next run replaces it by itself. Information.
    items.push({ id: "graphics", level: "neutral", state: "stale" });
  } else if (gpu) {
    items.push({ id: "graphics", level: "ok", state: "ok" });
  }
  // versions: the tool files and the extension.
  if (i.failed) {
    // The `readiness` command did not answer: the tool files are older than this extension or cannot run. Setup > Settings
    // holds the tool folder.
    items.push({ id: "versions", level: "attention", state: "unreadable", fix: { act: "settings" } });
  } else if (i.doc?.versions.compatible === false) {
    items.push({ id: "versions", level: "attention", state: "mismatch",
      params: { tool: i.doc.versions.tool ?? "", extension: i.doc.versions.extension ?? "" }, fix: { act: "reload" } });
  } else if (i.doc) {
    items.push({ id: "versions", level: "ok", state: "ok", params: { tool: i.doc.versions.tool ?? "" } });
  }
  const worst = items.reduce((w, item) => (RANK[item.level] > RANK[w] ? item.level : w), "ok" as ReadyItem["level"]);
  const level = worst === "neutral" ? "ok" : worst;
  return { level, summary: level === "ok" ? "ready" : level, items, blocking: items.find((x) => x.blocks) ?? null, restartNote: i.restartNote };
}

/** The first engine line that stops a run (the checklist's own rule: a check under way or unread is information). */
function engineBlockOf(items: readonly ChecklistItem[]): ReadyInputs["engineBlock"] {
  const first = items.find((x) => x.id !== "checking" && x.id !== "unreadable");
  return first ? { id: first.id, ...(first.model ? { model: first.model } : {}) } : null;
}

/**
 * The line for the Translate screen: the readiness check's answer joined with the helper's live state and the engine
 * checklist the tab already reads. Everything here is read; nothing starts a process or a model.
 */
export function readinessFor(ctx: TabContext, engineItems: readonly ChecklistItem[]): ReadyView {
  const check = ctx.check<ReadinessDoc>("readiness") as CheckResult<ReadinessDoc> | null;
  // The newest good answer stays while a recheck runs or fails alone, so the line does not flicker to "checking".
  const doc = check?.ok ? check.data : check?.lastGood?.data ?? null;
  return readinessView({
    doc, failed: !!check && !check.ok && !doc,
    helper: ctx.helperStatus?.state() ?? "checking", helperDoc: ctx.helperStatus?.doc() ?? null,
    engineBlock: engineBlockOf(engineItems), engineChecking: engineItems.some((x) => x.id === "checking"),
    restartNote: ctx.helper?.restartNote?.() ?? "",
  });
}
