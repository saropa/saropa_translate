/*
 * "Bring In Old Project Data" (legacy-import.v1): a closed fold on Setup > Languages that brings an old project's own
 * data files (its known problems list, manual corrections, allowed identical texts, cognate patterns, English
 * variant lists, glossary and brand names) into this project. The old folder is only read, never written.
 *
 * The flow is one click per step, each with a visible outcome in the fold:
 *   1. Choose Old Project Folder (VS Code's own folder picker; the choice stays in tab memory) reads
 *      `legacy_import <project> <source> list --json`: per kind, what it brings in, where it goes, its state, its
 *      files (a missing or unreadable one says what, why and what to do) and the entries found.
 *   2. Preview (every kind, or one) is `preview --json`: counts, the reasons things are skipped with examples.
 *   3. Bring In Data (every kind, or one) is `apply --json` after an inline question; it keeps a backup per write,
 *      and each backup run gets its own Undo (screens/undo.ts). A kind the project's approval holds back says so with
 *      Allow Changes in the same card.
 *   4. Settings kinds change only the tool's copy of the project settings: a sentence points to the existing Save to
 *      Project bar. Manual corrections are converted into a file for the existing Import Corrections, which is a button
 *      in their row (`next_step` of the document), also asked first and also undoable.
 *
 * The rows of every kind are merged across calls, so previewing one kind never erases what the others last said.
 * Memory keys are under "legacy" (one record) and the shared Undo's "legacy:" cards.
 *
 * No vscode import.
 */
import { CheckKind, ProjectConfig } from "../../checks/types";
import { stepped } from "../steps";
import { ApprovalSwitch, approvalKey, approvalName, approvalOpLine, approvalState, approvalSwitch, changeApproval } from "../approval";
import { TabContext } from "../tab";
import { UndoLine, offerUndo, undoLine } from "../undo";
import { importArgs, newImportRunId } from "./reviewModel";
import { importRunOf } from "./review";

/** The one-click key of this fold's Allow Changes button (Languages has its own switch under another key). */
export const LEGACY_APPROVAL_KEY = approvalKey("legacy");

/** The card name of this fold's Import Corrections Undo, and the prefix of every Undo card of the fold. */
const CORRECTIONS_CARD = "legacy:corrections";
const RUN_CARD = "legacy:run:";

/** The most examples of one reason the row lists (the tool bounds them too). */
const MAX_EXAMPLES = 5;

/** One file of a kind. */
export interface LegacyFile {
  file: string;
  /** The full path of the file in the old project (the screen links it). */
  path: string;
  required: boolean;
  state: "found" | "missing" | "unreadable";
  bytes?: number;
  /** For a file that is not found: why it is shown, and what to do (plain sentences of the tool). */
  what?: string;
  why?: string;
  do?: string;
}

/** What went wrong with part of a kind, in the tool's three plain sentences. */
export interface LegacyWords {
  reason: string;
  what: string;
  why: string;
  do: string;
}

/** One kind of the document (legacy-import.v1 "Kind row"). */
export interface LegacyKindRow {
  id: string;
  title: string;
  brings: string;
  destination: string;
  unit: string;
  writes: "settings" | "project" | "hub_file";
  state: "ready" | "partial" | "missing" | "unreadable" | "empty";
  entries: number;
  files: LegacyFile[];
  summary: string;
  counts?: { add: number; already: number; skipped: number; unreadable: number };
  groups?: { status: string; reason: string; count: number; what: string; why: string; do: string; examples: string[] }[];
  items?: { status: string; label: string; detail?: string }[];
  items_truncated?: boolean;
  blocked?: LegacyWords | null;
  apply_blocked?: LegacyWords | null;
  applied?: boolean;
  written?: number;
  run_id?: string | null;
  needs_save?: boolean;
  converted_file?: string;
  next_step?: { command: string; args: string[] };
}

/** legacy-import.v1 (`translate.py legacy_import <project> <source> list|preview|apply --json`). */
export interface LegacyDoc {
  schema: "legacy-import.v1";
  action: "list" | "preview" | "apply";
  project: string;
  source: string;
  attention: boolean;
  kinds: LegacyKindRow[];
  counts?: { add: number; already: number; skipped: number; unreadable: number };
  runs?: { run_id: string; kinds: string[]; what: "settings" | "project" | "hub_file" }[];
  needs_save?: boolean;
  summary?: string;
}

/** What the fold keeps across calls (ctx.memory.legacy). */
interface LegacyMem {
  source: string | null;
  /** The newest row of each kind and the document order they came in. */
  rows: Record<string, LegacyKindRow>;
  order: string[];
  /** Which call made each row's counts: only a previewed or applied kind has counts to show or to bring in. */
  action: LegacyDoc["action"] | null;
  summary: string | null;
  needsSave: boolean;
  attention: boolean;
  busy: "list" | "preview" | "apply" | "corrections" | null;
  /** The last failure, in the card's own words, or a neutral line (a cancelled picker). */
  note: { tone: "problem" | "neutral" | "ok"; line: string; logRef?: string } | null;
  /** The Undo cards offered by the last apply, newest document only. */
  cards: string[];
  /** The open question: bring in these kinds (null: every kind), or import the converted corrections. */
  pending: { kind: "apply"; kinds: string[] | null } | { kind: "corrections" } | null;
  approvalNote: { text: string; logRef?: string } | null;
}

/** What a click of this fold carries back to the tab's confirm(). */
export type LegacyConfirm =
  | { kind: "legacy_apply"; kinds: string[] | null }
  | { kind: "legacy_corrections" }
  | { kind: "legacy_approve"; name: string; allow: boolean };

/** One file of a kind as the screen draws it. */
export interface LegacyFileView {
  path: string;
  state: LegacyFile["state"];
  required: boolean;
  /** The tool's what, why and do for a file that is not found; null for a found one. */
  words: { what: string; why: string; do: string } | null;
}

/** One group of skipped or unreadable entries. */
export interface LegacyGroupView {
  status: string;
  count: number;
  what: string;
  why: string;
  do: string;
  examples: string[];
}

/** One kind as the screen draws it. */
export interface LegacyKindView {
  id: string;
  title: string;
  brings: string;
  destination: string;
  state: LegacyKindRow["state"];
  entries: number;
  summary: string;
  files: LegacyFileView[];
  /** Present once this kind was previewed or applied. */
  counts: LegacyKindRow["counts"] | null;
  groups: LegacyGroupView[];
  blocked: { what: string; why: string; do: string } | null;
  /** Apply would write nothing: the tool's three sentences, and whether the fix is Allow Changes. */
  applyBlocked: { what: string; why: string; do: string; approval: boolean; readOnly?: true } | null;
  applied: boolean;
  written: number;
  /** The kind can be previewed now (it has entries to read and nothing blocks it). */
  canPreview: boolean;
  /** The kind can be brought in now: previewed, something to add, and nothing blocks the write. */
  canApply: boolean;
  /** Manual corrections after apply: the converted file, and whether the Import Corrections button can be offered. */
  corrections: { file: string } | null;
}

/** The fold's view model. */
export interface LegacyView {
  source: string | null;
  /** True when this window can open VS Code's folder picker. */
  canPick: boolean;
  busy: LegacyMem["busy"];
  kinds: LegacyKindView[];
  /** The last document's action: the counts and the verbs on screen depend on it. */
  action: LegacyDoc["action"] | null;
  summary: string | null;
  attention: boolean;
  /** Every kind that can be brought in at once exists, so the all-kinds button is offered. */
  canApplyAll: boolean;
  canPreviewAll: boolean;
  needsSave: boolean;
  note: LegacyMem["note"];
  /** The question the open bar asks, so the screen draws it in this fold. */
  pending: "apply" | "corrections" | null;
  /** The project's approval is what holds a write back: Allow Changes belongs in this fold. */
  needsApproval: boolean;
  approvalSwitch: ApprovalSwitch | null;
  approvalNote: LegacyMem["approvalNote"];
  /** One Undo line per backup run the last apply made (and the corrections import). */
  undos: { card: string; line: UndoLine }[];
}

/** The fold's memory record, made on first use. */
function mem(ctx: TabContext): LegacyMem {
  const held = ctx.memory.legacy as LegacyMem | undefined;
  if (held) {
    return held;
  }
  const fresh: LegacyMem = { source: null, rows: {}, order: [], action: null, summary: null, needsSave: false, attention: false,
    busy: null, note: null, cards: [], pending: null, approvalNote: null };
  ctx.memory.legacy = fresh;
  return fresh;
}

/** A child's JSON when it is a legacy-import.v1 document with its kind list. */
export function legacyDocOf(json: unknown): LegacyDoc | null {
  const d = json as Partial<LegacyDoc> | null;
  return d && d.schema === "legacy-import.v1" && Array.isArray(d.kinds) ? d as LegacyDoc : null;
}

/** The project argument: the registered name when the tool knows one (the write gate needs it), else the folder. */
function projectArg(ctx: TabContext): string {
  return approvalName(ctx) || ctx.project?.folder || "";
}

/** The `--kind` arguments of a call (none: every kind runs). */
function kindArgs(kinds: string[] | null): string[] {
  return kinds && kinds.length ? ["--kind", ...kinds] : [];
}

/** True when a kind has entries to read and nothing keeps it from running. */
function previewable(r: LegacyKindRow): boolean {
  return !r.blocked && r.state !== "missing" && r.state !== "unreadable" && r.state !== "empty";
}

/** True when a kind was previewed or applied, has something to add, and its write is not held back. */
function applicable(r: LegacyKindRow, action: LegacyMem["action"]): boolean {
  return action !== null && action !== "list" && !!r.counts && r.counts.add > 0 && !r.blocked && !r.apply_blocked && !r.applied;
}

/** The rows as the screen draws them, in the document's order. */
function kindViews(m: LegacyMem, readOnly: boolean): LegacyKindView[] {
  return m.order.filter((id) => m.rows[id]).map((id): LegacyKindView => {
    const r = m.rows[id];
    const blockedBy = r.apply_blocked || null;
    return {
      id: r.id, title: r.title, brings: r.brings, destination: r.destination, state: r.state, entries: r.entries, summary: r.summary,
      files: r.files.map((f): LegacyFileView => ({ path: f.path, state: f.state, required: f.required,
        words: f.state === "found" ? null : { what: f.what || "", why: f.why || "", do: f.do || "" } })),
      counts: r.counts ?? null,
      groups: (r.groups ?? []).map((g) => ({ status: g.status, count: g.count, what: g.what, why: g.why, do: g.do,
        examples: (g.examples ?? []).slice(0, MAX_EXAMPLES) })),
      blocked: r.blocked ? { what: r.blocked.what, why: r.blocked.why, do: r.blocked.do } : null,
      applyBlocked: blockedBy ? { what: blockedBy.what, why: blockedBy.why, do: blockedBy.do,
        approval: blockedBy.reason === "write_not_approved",
        ...(blockedBy.reason === "write_protected" ? { readOnly: true as const } : {}) } : null,
      applied: !!r.applied, written: r.written ?? 0,
      canPreview: previewable(r), canApply: applicable(r, m.action),
      // Import Corrections writes the project, so a read-only project is not offered it.
      corrections: !readOnly && r.id === "manual_overrides" && r.applied && r.converted_file && r.next_step?.command === "import_overrides"
        && (r.counts?.add ?? 0) > 0 ? { file: r.converted_file } : null,
    };
  });
}

/**
 * True while the settings copy still differs from the project's file, so the sentence pointing to Save to Project goes
 * away once it was saved. Without the tool's own answer about the copy, the apply's word stands.
 */
function saveWaits(ctx: TabContext): boolean {
  const result = ctx.check<ProjectConfig>("projconf");
  const preview = (result?.ok ? result.data : result?.lastGood?.data)?.save_preview;
  return !preview || preview.diff.length > 0;
}

/** The fold's view model. */
export function legacyView(ctx: TabContext): LegacyView {
  const m = mem(ctx);
  const kinds = kindViews(m, approvalState(ctx) === "read_only");
  // The project's approval is what holds a write back: a kind whose apply the tool says is not approved, or the
  // corrections import while the approval is missing.
  const needsApproval = (approvalState(ctx) !== "read_only" && kinds.some((k) => k.applyBlocked?.approval))
    || (kinds.some((k) => k.corrections) && approvalState(ctx) === "needed");
  const undos = m.cards.map((card) => ({ card, line: undoLine(ctx, card) })).filter((u): u is { card: string; line: UndoLine } => !!u.line);
  return { source: m.source, canPick: !!ctx.pickFile, busy: m.busy, kinds, action: m.action, summary: m.summary, attention: m.attention,
    canPreviewAll: !!m.source && kinds.some((k) => k.canPreview), canApplyAll: kinds.some((k) => k.canApply),
    needsSave: m.needsSave && saveWaits(ctx), note: m.note, pending: m.pending?.kind === "apply" ? "apply" : m.pending?.kind === "corrections" ? "corrections" : null,
    needsApproval, approvalNote: m.approvalNote, undos,
    approvalSwitch: approvalSwitch(ctx, (allow, name): LegacyConfirm => ({ kind: "legacy_approve", name, allow }), LEGACY_APPROVAL_KEY) };
}

/** Put a document's rows into memory, replacing only the kinds it names. */
function take(m: LegacyMem, doc: LegacyDoc): void {
  for (const row of doc.kinds) {
    if (!m.rows[row.id]) {
      m.order.push(row.id);
    }
    m.rows[row.id] = row;
  }
  // A list names every kind in the tool's order; a call for some kinds keeps the order it first saw.
  m.action = doc.action;
}

/** The note of a call that gave no document: the tool's own words, and its log. */
function failure(ctx: TabContext, what: string, message: string | undefined, log: string | null): LegacyMem["note"] {
  return { tone: "problem", line: message || what, ...(log ? { logRef: ctx.ref(log) } : {}) };
}

/** One read only call (`list` or `preview`) and its rows. */
async function read(ctx: TabContext, action: "list" | "preview", kinds: string[] | null): Promise<void> {
  const m = mem(ctx);
  if (!m.source || !ctx.project || m.busy) {
    ctx.refresh();
    return;
  }
  m.busy = action;
  m.note = null;
  ctx.refresh();
  try {
    const out = await ctx.run({ label: action === "list" ? ctx.t("Reading the old project's files") : ctx.t("Previewing what would be brought in"),
      script: "translate", log: "onFailure", resultInTab: true,
      args: ["legacy_import", projectArg(ctx), m.source, action, ...(action === "preview" ? kindArgs(kinds) : []), "--json"] });
    const doc = legacyDocOf(out.json);
    if (doc) {
      take(m, doc);
      if (action === "preview") {
        m.summary = doc.summary ?? null;
        m.attention = doc.attention;
        // The approval the preview says is missing is read again, so Allow Changes can be the one-click button.
        if (doc.kinds.some((k) => k.apply_blocked?.reason === "write_not_approved")) {
          ctx.requestCheck("review", "legacy import needs approval");
        }
      } else {
        // A fresh list starts over: the counts of an older preview belong to the older folder.
        m.summary = null;
        m.attention = doc.attention;
      }
    } else if (out.reason !== "cancel") {
      // The source is not a folder, or the project is unknown: the tool's own sentence says what and why.
      m.note = failure(ctx, ctx.t("The old project's files could not be read."), out.message, out.log);
    }
  } finally {
    m.busy = null;
    ctx.refresh();
  }
}

/** Choose Old Project Folder: VS Code's own folder picker, then the read of its files. A cancel changes nothing. */
export async function pickLegacySource(ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  if (m.busy) {
    ctx.refresh();
    return;
  }
  const picked = ctx.pickFile ? await ctx.pickFile({ title: ctx.t("Choose the old project's folder"), action: ctx.t("Use This Folder"),
    folders: true, folder: ctx.project?.folder }) : null;
  if (!picked) {
    // A cancelled picker still ends in a visible line, so the click is never silent.
    m.note = { tone: "neutral", line: ctx.t("No folder chosen, so nothing changed.") };
    ctx.refresh();
    return;
  }
  // A new folder starts over: its rows, previews and Undo lines are not the old folder's.
  m.source = picked;
  m.rows = {};
  m.order = [];
  m.action = null;
  m.summary = null;
  m.needsSave = false;
  m.pending = null;
  await read(ctx, "list", null);
}

/** Read the old folder's files again (the fix of a failed read). */
export async function relist(ctx: TabContext): Promise<void> {
  await read(ctx, "list", null);
}

/** Preview every kind, or one (`preview --kind`). Writes nothing. */
export async function previewLegacy(ctx: TabContext, kind: unknown): Promise<void> {
  const m = mem(ctx);
  // Only a kind the last document listed is asked for (a stale or forged id is ignored).
  const kinds = typeof kind === "string" && m.rows[kind] ? [kind] : null;
  await read(ctx, "preview", kinds);
}

/** Ask before anything is written: every kind that can be brought in, or one. */
export function askLegacyApply(ctx: TabContext, kind: unknown, anchor?: string): void {
  const m = mem(ctx);
  const views = kindViews(m, approvalState(ctx) === "read_only");
  const one = typeof kind === "string" ? views.find((k) => k.id === kind) : undefined;
  const chosen = one ? [one] : views.filter((k) => k.canApply);
  // Only a previewed kind with something to add and no block can be written; anything else only redraws.
  if (!m.source || m.busy || !chosen.length || chosen.some((k) => !k.canApply)) {
    ctx.refresh();
    return;
  }
  m.pending = { kind: "apply", kinds: one ? [one.id] : chosen.map((k) => k.id) };
  m.note = null;
  ctx.askConfirm({ text: ctx.t("Bring in the previewed data from {folder}? A backup is kept, and the old project is not changed.",
    { folder: m.source }), action: ctx.t("Bring In Data"), data: { kind: "legacy_apply", kinds: m.pending.kinds } satisfies LegacyConfirm, anchor,
    // Owner ruling: a backup is kept and Undo is offered, so the button's click is the go-ahead.
    direct: true });
}

/** The backup run's Undo text and done line, from what it wrote and the kinds' titles. */
function undoWords(ctx: TabContext, m: LegacyMem, run: NonNullable<LegacyDoc["runs"]>[number]): { text: string; done: string } {
  const kinds = run.kinds.map((id) => m.rows[id]?.title || id).join(", ");
  const text = run.what === "settings" ? ctx.t("{kinds}: brought into this project's settings copy. A backup is kept.", { kinds })
    : run.what === "project" ? ctx.t("{kinds}: brought into this project's data. A backup is kept.", { kinds })
      : ctx.t("{kinds}: converted into a file for Import Corrections. A backup is kept.", { kinds });
  return { text, done: ctx.t("Undone: the earlier state of {kinds} is back.", { kinds }) };
}

/** The confirmed write: one apply call, the rows it returns, and an Undo per backup run. */
export async function applyLegacy(ctx: TabContext, kinds: string[] | null): Promise<void> {
  const m = mem(ctx);
  m.pending = null;
  if (!m.source || !ctx.project || m.busy) {
    ctx.refresh();
    return;
  }
  m.busy = "apply";
  m.note = null;
  ctx.refresh();
  try {
    const out = await ctx.run({ label: ctx.t("Bringing in the old project's data"), script: "translate", log: "onFailure", resultInTab: true,
      // Settings kinds change the tool's copy and the known problems list the project's data folder: no translation file.
      writesProject: true, writesLocales: [], args: ["legacy_import", projectArg(ctx), m.source, "apply", ...kindArgs(kinds), "--json"] });
    // Exit 1 (something left for a person) still prints the document, so the document decides.
    const doc = legacyDocOf(out.json);
    if (doc) {
      take(m, doc);
      m.summary = doc.summary ?? null;
      m.attention = doc.attention;
      m.needsSave = m.needsSave || !!doc.needs_save;
      m.cards = (doc.runs ?? []).map((r) => RUN_CARD + r.run_id);
      for (const run of doc.runs ?? []) {
        const words = undoWords(ctx, m, run);
        // A settings or converted-file run changes the tool's own data, so its Undo asks no approval (toolCopyOnly).
        offerUndo(ctx, RUN_CARD + run.run_id, { run: run.run_id, project: projectArg(ctx), text: words.text, done: words.done,
          recheck: ["projconf", "project"] as CheckKind[], ...(run.what === "project" ? {} : { toolCopyOnly: true as const }) });
      }
      // The settings copy changed: the Save to Project bar reads it again.
      ctx.requestCheck("projconf", "legacy import applied");
      ctx.requestCheck("project", "legacy import applied");
    } else if (out.reason !== "cancel") {
      m.note = failure(ctx, ctx.t("The old project's data could not be brought in."), out.message, out.log);
    }
  } finally {
    m.busy = null;
    ctx.refresh();
  }
}

/** Ask before the converted manual corrections are imported (the existing Import Corrections). */
export function askLegacyCorrections(ctx: TabContext, anchor?: string): void {
  const m = mem(ctx);
  const view = kindViews(m, approvalState(ctx) === "read_only").find((k) => k.corrections);
  if (!view || m.busy || approvalState(ctx) === "needed") {
    ctx.refresh();
    return;
  }
  m.pending = { kind: "corrections" };
  m.note = null;
  ctx.askConfirm({ text: ctx.t("Import the converted manual corrections? A backup is kept."), action: ctx.t("Import Corrections"),
    // Owner ruling: a backup is kept and Undo is offered, so the click acts at once.
    data: { kind: "legacy_corrections" } satisfies LegacyConfirm, anchor, direct: true });
}

/** The confirmed import: the existing Import Corrections with the document's `next_step`, then its Undo. */
export async function importLegacyCorrections(ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  m.pending = null;
  const row = m.rows.manual_overrides;
  const step = row?.next_step;
  // The command and its two arguments come from the tool's document and must still be the ones this fold knows.
  if (!ctx.project || m.busy || !row?.applied || row.converted_file !== step?.args?.[1] || step?.command !== "import_overrides" || step.args.length !== 2) {
    ctx.refresh();
    return;
  }
  m.busy = "corrections";
  m.note = null;
  ctx.refresh();
  try {
    // The run names its backup before writing, so a Stop part-way can still be undone (as Review's import does).
    const runId = newImportRunId();
    const out = await ctx.run({ label: ctx.t("Importing the converted corrections"), script: "translate", log: "onFailure", resultInTab: true,
      // Corrections name their languages inside the file: every language may change.
      writesProject: true, writesLocales: "all", args: importArgs(step.args[0], step.args[1], false, "person", false, runId) });
    const run = out.code === 0 || out.code === 1 ? importRunOf(out.json) : null;
    if (run) {
      m.cards = [...m.cards.filter((c) => c !== CORRECTIONS_CARD), CORRECTIONS_CARD];
      offerUndo(ctx, CORRECTIONS_CARD, { run, project: step.args[0], includeProtected: true, locales: "all", recheck: ["review"] as CheckKind[],
        text: ctx.t("The converted corrections were imported. The old texts are kept as a backup."),
        done: ctx.t("Undone: the texts are back as they were before the import.") });
    } else if (out.reason !== "cancel") {
      m.note = failure(ctx, ctx.t("The converted corrections could not be imported."), out.message, out.log);
    }
    ctx.requestCheck("review", "legacy corrections imported");
  } finally {
    m.busy = null;
    ctx.refresh();
  }
}

/** The fold's question was answered some other way (Cancel, another bar): forget which one it was. */
export function forgetLegacyQuestion(ctx: TabContext): void {
  mem(ctx).pending = null;
}

/** True for the data of this fold's questions and its Allow Changes button. */
export function isLegacyConfirm(data: unknown): data is LegacyConfirm {
  const kind = (data as { kind?: unknown } | null)?.kind;
  return kind === "legacy_apply" || kind === "legacy_corrections" || kind === "legacy_approve";
}

/** The old folder chosen so far (tests, and the controller's own checks). */
export function legacySourceOf(ctx: TabContext): string | null {
  return mem(ctx).source;
}

/**
 * Allow Changes behind the inline one-click button. Success asks for the preview again, so the kinds the approval
 * held back become ready to bring in; a refusal keeps the tool's reason and its log beside the button.
 */
export async function approveForLegacy(ctx: TabContext, name: string, allow: boolean): Promise<void> {
  // A confirmed answer can start more than one run; stepped() lets the run bar show each step.
  ctx = stepped(ctx);
  const m = mem(ctx);
  m.approvalNote = null;
  ctx.refresh();
  const result = await changeApproval(ctx, name, allow);
  m.approvalNote = result.ok ? null : { text: result.line, ...(result.log ? { logRef: ctx.ref(result.log) } : {}) };
  ctx.refresh();
  // The preview's "not approved" belongs to the time it was made; reading it again clears the held-back kinds.
  if (result.ok && allow && m.source) {
    await read(ctx, "preview", null);
  }
}

/** An op is not a click, so it never changes the approval; the note says why instead of a dead button. */
export function legacyApprovalByOp(ctx: TabContext): void {
  mem(ctx).approvalNote = { text: approvalOpLine(ctx) };
  ctx.refresh();
}
