/*
 * "Project Checks" (gates.v1): the project's own checks (hardcoded text counts, public host consistency), run
 * together and shown on Translate > Finish in a closed fold. They read files and nothing else: Run Project Checks
 * runs `gates <folder> run --json` and writes nothing. The one write is a gate's fix action, today "Accept
 * Current Counts" (`gates <folder> accept --gate ID --json`), which writes the tool's own folder of the project and
 * so needs the project's write approval (the Allow Changes pattern of commitCheck.ts: approvalSwitch and
 * changeApproval).
 *
 * Every failed gate shows its fix in the same row (style guide 7.11): a button named by `fix.label` for an action,
 * or the plain sentence when no button can clear it. Accepting asks first in an inline bar, because it replaces the
 * counts the earlier run accepted.
 *
 * The last document is kept in tab memory (so the rows stay while the tab is closed and opened again) and cleared
 * with the rest of memory on a project change. Memory keys are prefixed with "gates.".
 *
 * No vscode import.
 */
import { stepped } from "../steps";
import { Refusal } from "../../checks/types";
import { ApprovalSwitch, approvalKey, approvalOpLine, approvalState, approvalSwitch, changeApproval } from "../approval";
import { TabContext } from "../tab";
import { RunOutcome } from "../runService";

/** Memory keys of the Project Checks fold. */
const DOC = "gates.doc";
const BUSY = "gates.busy";
const NOTE = "gates.note";
const APPROVAL_NOTE = "gates.approvalNote";
const PENDING = "gates.pending";

/** The one-click key of this fold's Allow Changes button (Finish has no other, but the key names its owner). */
export const GATES_APPROVAL_KEY = approvalKey("gates");

/** The most items of one gate the row lists; the rest is a count, so a thousand files never fill the tab. */
export const MAX_ITEMS = 10;

/** What a click of this fold carries back to the tab's confirm(). */
export type GatesConfirm = { kind: "gates_approve"; name: string; allow: boolean } | { kind: "gates_accept"; gate: string };

/** The fix of a failed gate, as the tool sends it (gates.v1: always present when failed). */
export interface GateFix {
  kind: "action" | "text";
  action?: string;
  label?: string;
  text: string;
}

/** One gate of the document. */
export interface GateEntry {
  id: string;
  title: string;
  about: string;
  status: "ok" | "failed";
  message: string;
  items: { path: string | null; text?: string }[];
  fix: GateFix | null;
  can_accept: boolean;
}

/** gates.v1 (`translate.py gates <folder> run|accept --json`). */
export interface GatesDoc {
  schema: "gates.v1";
  status: "ok" | "failed";
  summary: { total: number; ok: number; failed: number };
  gates: GateEntry[];
  accepted: { gate: string; files: number; total: number; file: string } | null;
  refused: Refusal[];
}

/** The result line of the last click. */
export interface GatesNote {
  code: "failed" | "refused" | "accepted";
  /** The tool's or the run service's own sentence, when it gave one. */
  text?: string;
  /** The token Open Log sends back, so a failure carries its log inside the fold. */
  logRef?: string;
  /** An accepted run: how many texts in how many files, and the project-relative file the counts went to. */
  total?: number;
  files?: number;
  file?: string;
  /** A refusal for the missing approval (its fix is Allow Changes), or for a project the tool never writes. */
  notApproved?: boolean;
  readOnly?: boolean;
}

/** One gate's row. */
export interface GateRowView {
  id: string;
  title: string;
  about: string;
  ok: boolean;
  message: string;
  /** The files behind a failure, at most MAX_ITEMS; `path` is project-relative (the screen links it), null when none applies. */
  items: { path: string | null; text: string }[];
  /** How many items the row leaves out. */
  more: number;
  /** The fix: a button (action) or the sentence (text); null for a gate that passed. */
  fix: null | { kind: "action"; label: string; text: string } | { kind: "text"; text: string };
}

/** The fold's view model. */
export interface GatesView {
  /** idle: not run yet in this tab; running: a run is under way; done: the rows are the last document's; failed: the last run did not give a document. */
  state: "idle" | "running" | "done" | "failed";
  /** The worst status over the rows (the fold header): null before any document. */
  worst: "ok" | "failed" | null;
  summary: GatesDoc["summary"] | null;
  gates: GateRowView[];
  /** The click under way: its button waits and nothing else can start. */
  busy: "run" | "accept" | null;
  /** The project is not approved for changes and a gate's fix needs it: the card shows Allow Changes instead of the fix button. */
  needsApproval: boolean;
  /** The project is read-only and a gate's fix needs a write: one plain sentence, since nothing can clear it. */
  readOnly: boolean;
  approvalSwitch: ApprovalSwitch | null;
  approvalNote: GatesNote | null;
  note: GatesNote | null;
  /** The question the open bar asks (the gate being accepted), so the screen draws the bar in this fold. */
  pending: string | null;
}

/** The held document, or null before the first run. */
function docOf(ctx: TabContext): GatesDoc | null {
  return (ctx.memory[DOC] as GatesDoc | undefined) || null;
}

/** A child's JSON when it is a gates.v1 document with its lists (a refused accept still prints one). */
export function gatesDocOf(json: unknown): GatesDoc | null {
  const d = json as Partial<GatesDoc> | null;
  return d && d.schema === "gates.v1" && Array.isArray(d.gates) && Array.isArray(d.refused) ? d as GatesDoc : null;
}

/** True for a gate whose fix is a button the tool can run. */
function acceptable(g: GateEntry): boolean {
  return g.status === "failed" && g.can_accept && g.fix?.kind === "action";
}

/** The fold's view model. */
export function gatesView(ctx: TabContext): GatesView {
  const doc = docOf(ctx);
  const busy = (ctx.memory[BUSY] as GatesView["busy"] | undefined) ?? null;
  const note = (ctx.memory[NOTE] as GatesNote | undefined) || null;
  const approval = approvalState(ctx);
  const needsFix = !!doc?.gates.some(acceptable);
  const gates = (doc?.gates ?? []).map((g): GateRowView => {
    const items = (g.items ?? []).map((i) => ({ path: typeof i.path === "string" ? i.path : null, text: typeof i.text === "string" ? i.text : "" }));
    return { id: g.id, title: g.title, about: g.about, ok: g.status === "ok", message: g.message,
      items: items.slice(0, MAX_ITEMS), more: Math.max(0, items.length - MAX_ITEMS),
      // A passed gate has no fix. A failed one always has (the tool's promise), so a missing one reads as the plain
      // sentence "run again" rather than leaving a warning without its fix.
      fix: g.status === "ok" ? null : g.fix?.kind === "action" && g.can_accept
        ? { kind: "action", label: g.fix.label || g.fix.action || "", text: g.fix.text || "" }
        : { kind: "text", text: g.fix?.text || "" } };
  });
  return { state: busy === "run" ? "running" : doc ? "done" : note?.code === "failed" ? "failed" : "idle",
    worst: doc ? (doc.gates.some((g) => g.status === "failed") ? "failed" : "ok") : null,
    summary: doc?.summary ?? null, gates, busy,
    needsApproval: needsFix && approval === "needed", readOnly: needsFix && approval === "read_only",
    approvalSwitch: approvalSwitch(ctx, (allow, name): GatesConfirm => ({ kind: "gates_approve", name, allow }), GATES_APPROVAL_KEY),
    approvalNote: (ctx.memory[APPROVAL_NOTE] as GatesNote | undefined) || null, note,
    pending: (ctx.memory[PENDING] as string | undefined) ?? null };
}

/** The note of a run that gave no document: the tool's own words, and its log. */
function failedNote(ctx: TabContext, out: RunOutcome): GatesNote {
  return { code: "failed", text: out.message || "", ...(out.log ? { logRef: ctx.ref(out.log) } : {}) };
}

/** Read the gates (read only). Returns the document, or the outcome that gave none. */
async function read(ctx: TabContext): Promise<{ doc: GatesDoc } | { out: RunOutcome }> {
  const out = await ctx.run({ label: ctx.t("Running the project checks"), script: "translate", log: "onFailure", resultInTab: true,
    args: ["gates", ctx.project!.folder, "run", "--json"] });
  // A failed gate exits 1 but still prints the document, so the document decides, not the exit code.
  const doc = gatesDocOf(out.json);
  return doc ? { doc } : { out };
}

/** Run Project Checks: one read only run, then the rows. */
export async function runGates(ctx: TabContext): Promise<void> {
  if (!ctx.project || ctx.memory[BUSY]) {
    ctx.refresh();
    return;
  }
  ctx.memory[BUSY] = "run";
  ctx.memory[NOTE] = null;
  ctx.refresh();
  try {
    const result = await read(ctx);
    if ("doc" in result) {
      ctx.memory[DOC] = result.doc;
    } else if (result.out.reason !== "cancel") {
      // A stop is the person's own: the run bar says so, and no failure line calls it one.
      ctx.memory[NOTE] = failedNote(ctx, result.out);
    }
  } finally {
    ctx.memory[BUSY] = null;
    ctx.refresh();
  }
}

/** The click on a gate's fix button: ask first, naming the gate and what the click replaces. */
export function askAccept(ctx: TabContext, gate: unknown, anchor?: string): void {
  const entry = docOf(ctx)?.gates.find((g) => g.id === gate);
  // Only a gate the last document listed with a fix action can be accepted (a stale or forged id is ignored).
  if (!entry || !acceptable(entry) || ctx.memory[BUSY]) {
    ctx.refresh();
    return;
  }
  ctx.memory[PENDING] = entry.id;
  ctx.memory[NOTE] = null;
  ctx.askConfirm({ text: ctx.t("{action} for {title}? The counts accepted before are replaced.", { action: entry.fix?.label || "", title: entry.title }),
    action: entry.fix?.label || ctx.t("Accept"), data: { kind: "gates_accept", gate: entry.id } satisfies GatesConfirm, anchor });
}

/** The confirmed accept: one write, then the checks run again so the rows show the new verdict. */
export async function acceptGate(ctx: TabContext, gate: string): Promise<void> {
  // A confirmed answer can start more than one run; stepped() lets the run bar show each step.
  ctx = stepped(ctx);
  ctx.memory[PENDING] = null;
  const entry = docOf(ctx)?.gates.find((g) => g.id === gate);
  if (!ctx.project || !entry || !acceptable(entry) || ctx.memory[BUSY]) {
    ctx.refresh();
    return;
  }
  ctx.memory[BUSY] = "accept";
  ctx.memory[NOTE] = null;
  ctx.refresh();
  try {
    const out = await ctx.run({ label: ctx.t("Accepting the current counts"), script: "translate", log: "onFailure", resultInTab: true,
      // The accepted counts go into the project's own tool folder; no translation file changes.
      writesProject: true, writesLocales: [], args: ["gates", ctx.project.folder, "accept", "--gate", gate, "--json"] });
    const doc = gatesDocOf(out.json);
    if (doc?.refused.length) {
      ctx.memory[NOTE] = { code: "refused", text: doc.refused.map((r) => r.reason).join(" "),
        notApproved: doc.refused.some((r) => /\.not_approved$/.test(r.reason_key)),
        readOnly: doc.refused.some((r) => /\.protected$/.test(r.reason_key)) };
    } else if (out.reason === "cancel") {
      ctx.memory[NOTE] = null;
    } else if (!out.ok || !doc?.accepted) {
      ctx.memory[NOTE] = failedNote(ctx, out);
    } else {
      // Accepted: the rows are read again, so the gate's new verdict stands under the confirmation line.
      const accepted = doc.accepted;
      const again = await read(ctx);
      if ("doc" in again) {
        ctx.memory[DOC] = again.doc;
      }
      ctx.memory[NOTE] = { code: "accepted", total: accepted.total, files: accepted.files, file: accepted.file };
    }
  } finally {
    ctx.memory[BUSY] = null;
    ctx.refresh();
  }
}

/** The fold's question was answered some other way (Cancel, another bar): forget which gate it was. */
export function forgetGatesQuestion(ctx: TabContext): void {
  ctx.memory[PENDING] = null;
}

/**
 * Allow Changes behind the inline one-click button. Success adds no note (the buttons of the fixes return); a
 * refusal keeps the tool's reason and its log beside the button.
 */
export async function approveForGates(ctx: TabContext, name: string, allow: boolean): Promise<void> {
  ctx.memory[APPROVAL_NOTE] = null;
  ctx.refresh();
  const result = await changeApproval(ctx, name, allow);
  ctx.memory[APPROVAL_NOTE] = result.ok ? null
    : { code: "failed", text: result.line, ...(result.log ? { logRef: ctx.ref(result.log) } : {}) } satisfies GatesNote;
  // The refusal that was only about the missing approval is cleared by the approval itself.
  if (result.ok && (ctx.memory[NOTE] as GatesNote | undefined)?.notApproved) {
    ctx.memory[NOTE] = null;
  }
  ctx.refresh();
}

/** An op is not a click, so it never changes the approval; the note says why instead of a dead button. */
export function gatesApprovalByOp(ctx: TabContext): void {
  ctx.memory[APPROVAL_NOTE] = { code: "failed", text: approvalOpLine(ctx) } satisfies GatesNote;
  ctx.refresh();
}
