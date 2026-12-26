/*
 * Check > Problems, the "Brief for AI Tool" card (plans/non_native_fix_flow.md Decisions 5 and 6, docs/contracts/handover.v1.md).
 *
 * For a developer who does not read the target language: the texts no rule can fix are grouped by the hub (one brief per
 * language and group, at most 40 texts) and handed to the developer's own AI coding tool. One card per brief:
 *
 *   Brief for AI Tool   `handover make`: copies the listed language files into the backup folder first, then saves the
 *                       brief. The card then shows the brief with Copy Brief, Open Brief File (its path, clickable) and
 *                       one sentence telling the developer to paste it into their AI coding tool.
 *   Check Result        `handover check --brief ID`: reads the project again and says, per text, fixed or still open,
 *                       with the reasons, the next step for each text, the warnings (each with its fix) and the buttons
 *                       of the hub's next_actions: a brief for the texts left, Queue for Next Run, Undo AI Edits, Open
 *                       File, Check Meaning with Model.
 *   Undo AI Edits       the existing restore of the brief's backup run (it refuses a file changed since, so a later
 *                       edit is never lost), then a new check so the card says "undone".
 *
 * The plan (which briefs exist) is the "handover" check kind (checks/kinds/handover.ts), read by itself after every
 * project check. This module builds the card's view from it and the card's memory, and runs the card's buttons. The
 * write gates (changes allowed, window up to date) belong to problems.ts, which calls these functions only after them.
 * No model runs here and no translation file is written except by Undo AI Edits (a restore with a backup).
 *
 * No vscode import at load time: the clipboard is reached through `handoverHooks`, which the tests replace.
 */
import * as fs from "fs";
import { tempDir } from "../../rootProbe";
import * as path from "path";

import { HandoverData, LastCheck, PlanBrief, SavedBrief } from "../../checks/kinds/handover";
import { reportError, t as plainT } from "../../errorReport";
import { RunOutcome } from "../runService";
import { TabContext } from "../tab";
import { stepped } from "../steps";
import { traced } from "./tabTrap";
import { fileUndoArgs, restoreResult } from "./problemsModel";
import { queueArgs, selectionJson } from "./reviewModel";

/** The card's anchor prefix: a card's run bar, notice and Undo open under its own buttons (style guide 7.14). */
export const HANDOVER_ANCHOR = "handover:";

/** The card's anchor for a card key. */
export function handoverAnchor(key: string): string {
  return HANDOVER_ANCHOR + key;
}

/** Clipboard, file reads and the temp selection file; tests replace these. */
export const handoverHooks = {
  /** Put text on the clipboard (VS Code's own, loaded on use so the module loads without VS Code). */
  copy: async (text: string): Promise<void> => {
    const vscode = require("vscode");
    await vscode.env.clipboard.writeText(text);
  },
  /** The text of a saved brief page. */
  readText: (file: string): string => traced("problems brief read file", plainT("The brief could not be read."), [file], () => fs.readFileSync(file, "utf8")),
  /** A temp selection file for Queue for Next Run (removed after the run). */
  writeTemp: (body: string): string => {
    const file = path.join(tempDir(), `saropa-brief-select-${process.pid}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}.json`);
    traced("problems brief write selection", plainT("The selection could not be saved."), [file], () => fs.writeFileSync(file, body, "utf8"));
    return file;
  },
  removeTemp: (file: string): void => {
    try {
      fs.unlinkSync(file);
    } catch {
      // A selection file left in the temporary folder harms nothing.
    }
  },
};

// ---- the answers of the hub, as far as the card reads them ----------------------------------------

/** The states a text of a checked brief can be in (handover-result.v1). */
export type ItemState = "fixed" | "still_open" | "other_problem" | "untouched" | "key_removed";

/** One text of a checked brief. */
export interface ResultItem {
  id: string;
  key: string;
  locale: string;
  file: string;
  state: ItemState;
  /** What the file holds now, and the check's own sentence for why it still fails. */
  nowValue: string | null;
  whyNow: string;
  /** The hub's plain next step for this text. */
  next: string;
}

/** A warning of a checked brief with the id of the button that clears it. */
export interface ResultWarning {
  id: string;
  text: string;
  /** The changed file, for its Open File link; null when none. */
  ref: string | null;
  path: string | null;
  /** The button (next_actions id) that clears it; "open_file" opens `ref`, "open_folder" shows the folder `ref` names. */
  fix: string;
}

/** A button of the hub's next_actions. */
export interface ResultAction {
  id: "followup_brief" | "queue_for_next_run" | "undo" | "open_file" | "open_folder" | "check_meaning";
  /** The file for open_file, the folder for open_folder. */
  ref: string | null;
  path: string | null;
}

/** The handover-result.v1 document, as the card shows it. */
export interface ResultView {
  verdict: "all_fixed" | "some_open" | "nothing_changed" | "undone";
  summary: string;
  counts: { total: number; fixed: number; still_open: number; other_problem: number; untouched: number; key_removed: number };
  reasons: { state: string; count: number; text: string }[];
  items: ResultItem[];
  warnings: ResultWarning[];
  actions: ResultAction[];
  /** `runId`: the backup run the hub's Undo belongs to (null when the answer names none); the card compares it with the run its button restores. */
  undo: { available: boolean; undone: boolean; reason: string | null; runId: string | null;
    /** The hub's id for the reason (handover.v1 `undo.reason_code`): lets the card tell reasons a new check clears from those it cannot. */
    reasonCode: string | null };
  meaningNote: string;
  /** When the hub made this answer. */
  at: string;
}

/** A line the card says about its own last click, with the fix beside it. */
export interface CardNote {
  tone: "ok" | "warn" | "bad" | "neutral";
  text: string;
  /** A file or folder the line names: shown whole, clickable, with Copy Path. */
  path: string | null;
  ref: string | null;
  /** The run's log, when one was written. */
  logRef: string | null;
  /** The button that clears a warn or bad line, drawn beside it: the op it runs. */
  fix: { label: string; op: string } | null;
}

/** The brief a card holds. */
export interface BriefView {
  id: string;
  madeAt: string;
  items: number;
  /** The brief page and its JSON companion: tokens for Open, and the page's whole path for Copy Path. */
  mdRef: string;
  mdPath: string;
  jsonRef: string;
  /** The language files the brief lists, with how many texts of it each holds (empty for a brief saved earlier). */
  files: { file: string; ref: string; path: string; items: number }[];
  /** True when the backup of those files was made by this click (the line says so once). */
  backedUp: boolean;
}

/** One card: a brief of the plan, made or not, checked or not. */
export interface CardView {
  key: string;
  group: string;
  title: string;
  locale: string;
  language: string;
  part: number;
  parts: number;
  /** Texts the brief lists (made), or the plan lists (not made yet). */
  items: number;
  stage: "plan" | "made" | "checked";
  brief: BriefView | null;
  result: ResultView | null;
  /** The newest check of a brief saved earlier (its summary line), when this window did not check it. */
  earlier: { at: string; summary: string } | null;
  note: CardNote | null;
  /** True while the plan no longer lists this brief (its texts were fixed): the card keeps the result. */
  fromPlan: boolean;
}

/** What the card shows. */
export interface HandoverView {
  state: "loading" | "failed" | "ready";
  error: string | null;
  logRef: string | null;
  /** Texts a rule fixes (the Fix button owns them). */
  fixable: number;
  /** Texts in all briefs now. */
  items: number;
  /** Briefs whose texts are all fixed (or undone), of all cards: the progress of the card. */
  done: number;
  total: number;
  cards: CardView[];
}

/** What the card remembers of a brief this window made or found saved. */
interface Rec {
  id: string;
  group: string;
  title: string;
  locale: string;
  language: string;
  part: number;
  parts: number;
  items: number;
  madeAt: string;
  md: string;
  json: string;
  backupRun: string;
  markdown: string | null;
  files: { file: string; path: string; items: number }[];
  backedUp: boolean;
  result: ResultView | null;
  earlier: LastCheck | null;
}

/** The card's memory part: its briefs and the lines of its last clicks, by card key. */
interface HandoverMemory {
  handoverRecs?: Record<string, Rec>;
  handoverNotes?: Record<string, CardNote | null>;
}

/** The card key of a brief: the plan's own address of it. */
export function cardKey(group: string, locale: string, part: number): string {
  return `${group}|${locale}|${part}`;
}

function recs(ctx: TabContext): Record<string, Rec> {
  const m = ctx.memory as HandoverMemory;
  m.handoverRecs ??= {};
  return m.handoverRecs;
}

function notes(ctx: TabContext): Record<string, CardNote | null> {
  const m = ctx.memory as HandoverMemory;
  m.handoverNotes ??= {};
  return m.handoverNotes;
}

// ---- reading the hub's documents ---------------------------------------------------------------

const ITEM_STATES: readonly string[] = ["fixed", "still_open", "other_problem", "untouched", "key_removed"];
// open_folder: the fix of a warning about a deleted file (its path is the nearest folder that still exists, handover.v1).
// An id missing here is dropped, which left that warning with no button (style guide 7.11).
const ACTION_IDS: readonly string[] = ["followup_brief", "queue_for_next_run", "undo", "open_file", "open_folder", "check_meaning"];

function str(v: unknown): string {
  return typeof v === "string" ? v : "";
}

function num(v: unknown): number {
  return typeof v === "number" && Number.isFinite(v) ? v : 0;
}

function obj(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" ? v as Record<string, unknown> : {};
}

function list(v: unknown): Record<string, unknown>[] {
  return Array.isArray(v) ? v.map(obj) : [];
}

/**
 * The first absolute file of a restore.v1 `files` array. Fix: the whole-file restore answers with plain strings
 * (project-relative, or the full path for the tool's own settings copy), but this read `{path}` objects, so the
 * link was always empty. A relative string cannot be opened without the project folder, so it is skipped.
 */
function absoluteFile(files: unknown): string | null {
  const entries = Array.isArray(files) ? files : [];
  for (const f of entries) {
    const p = typeof f === "string" ? f : str(obj(f).path);
    if (/^([A-Za-z]:[\\/]|\/)/.test(p)) {
      return p;
    }
  }
  return null;
}

/** The handover-result.v1 document as a view, or null for anything else. */
export function parseResult(ctx: TabContext, json: unknown): ResultView | null {
  const doc = obj(json);
  if (doc.schema !== "handover-result.v1" || !["all_fixed", "some_open", "nothing_changed", "undone"].includes(str(doc.verdict))) {
    return null;
  }
  const c = obj(doc.counts);
  const undo = obj(doc.undo);
  return {
    verdict: doc.verdict as ResultView["verdict"], summary: str(doc.summary), at: str(doc.generated_at),
    counts: { total: num(c.total), fixed: num(c.fixed), still_open: num(c.still_open), other_problem: num(c.other_problem),
      untouched: num(c.untouched), key_removed: num(c.key_removed) },
    reasons: list(doc.reasons).map((r) => ({ state: str(r.state), count: num(r.count), text: str(r.text) })),
    items: list(doc.items).filter((i) => ITEM_STATES.includes(str(i.state))).map((i) => ({
      id: str(i.id), key: str(i.key), locale: str(i.locale), file: str(i.file), state: str(i.state) as ItemState,
      nowValue: typeof i.now_value === "string" ? i.now_value : null, whyNow: str(i.why_now), next: str(i.next) })),
    warnings: list(doc.warnings).map((w) => ({ id: str(w.id), text: str(w.text), fix: str(w.fix),
      ref: str(w.path) ? ctx.ref(str(w.path)) : null, path: str(w.path) || null })),
    actions: list(doc.next_actions).filter((a) => ACTION_IDS.includes(str(a.id))).map((a) => ({
      id: str(a.id) as ResultAction["id"], ref: str(a.path) ? ctx.ref(str(a.path)) : null, path: str(a.path) || null })),
    undo: { available: undo.available === true, undone: undo.undone === true, reason: str(undo.reason) || null, runId: str(undo.run_id) || null,
      reasonCode: str(undo.reason_code) || null },
    meaningNote: str(doc.meaning_note),
  };
}

/** A saved brief (handover-list.v1) as a memory record. */
function recOfSaved(b: SavedBrief): Rec {
  // Fix: the record's `backupRun` is the run Undo restores, the FIRST brief's run. The list's `backup_run` is the brief's own
  // run, which differs for a follow-up or a re-made brief, so after a window reload `undoMatched` compared the hub's Undo run
  // (the chain's root) with the brief's own and hid Undo. The hub's `root_run` (manifest root_run, else its own run) is that
  // first run; a list without the field (an older hub) keeps the brief's own run, as before.
  return { id: b.id, group: b.group, title: b.title, locale: b.locale, language: b.language, part: b.part, parts: b.parts,
    items: b.items, madeAt: b.generated_at, md: b.md, json: b.json, backupRun: b.root_run || b.backup_run, markdown: null, files: [],
    backedUp: false, result: null, earlier: b.last_check };
}

/** A brief of a handover-make.v1 answer as a memory record. */
function recOfMade(doc: Record<string, unknown>, at: string): Rec | null {
  const id = str(doc.id);
  if (!id || !str(doc.md) || !str(doc.backup_run)) {
    return null;
  }
  return { id, group: str(doc.group), title: str(doc.title), locale: str(doc.locale), language: str(doc.language),
    part: num(doc.part) || 1, parts: num(doc.parts) || 1, items: num(doc.items), madeAt: at, md: str(doc.md), json: str(doc.json),
    backupRun: str(doc.backup_run), markdown: str(doc.markdown) || null,
    files: list(doc.files).map((f) => ({ file: str(f.file), path: str(f.path), items: num(f.items) })), backedUp: true,
    result: null, earlier: null };
}

// ---- the view -------------------------------------------------------------------------------------

/**
 * Fix: a follow-up chain's check can name the follow-up's own backup run as its Undo while the button restores the FIRST
 * brief's run (the record keeps it, see makeBrief). The hub refuses a restore it did not offer, so the button would be a
 * dead end. When the two runs differ the Undo is not offered: the Undo button action is dropped and the hub's own reason
 * line (else a plain sentence) is shown instead (style guide 7.11, never a button that will be refused).
 */
function undoMatched(ctx: TabContext, r: ResultView, backupRun: string): ResultView {
  // Agreed rule (extension and hub): the run Undo restores is the FIRST brief's run, `rec.backupRun`. The hub reports it as
  // undo.run_id: the brief's `root_run` when it has one (follow-ups, and re-makes passed `--root-run`, see makeArgs), else
  // its own run (briefs made before root_run existed). For an old brief the two runs are equal whenever it was never
  // re-made, so the button is offered; when they differ the hub would refuse the restore, so it is not offered.
  if (!r.undo.available || !r.undo.runId || !backupRun || r.undo.runId === backupRun) {
    return r;
  }
  return { ...r, actions: r.actions.filter((a) => a.id !== "undo"),
    undo: { ...r.undo, available: false, reason: r.undo.reason
      || ctx.t("Undo AI Edits is not offered here: these edits belong to a later brief, whose backup is not the one this card restores. Press Check Result to read the edits again.") } };
}

/** The card's view from the "handover" check and the card's memory. */
export function handoverView(ctx: TabContext): HandoverView | null {
  const result = ctx.check<HandoverData>("handover");
  const empty: HandoverView = { state: "loading", error: null, logRef: null, fixable: 0, items: 0, done: 0, total: 0, cards: [] };
  if (!result) {
    return empty;
  }
  const data = result.ok ? result.data : result.lastGood?.data ?? null;
  const failure = result.ok ? { error: null, logRef: null } : { error: result.error?.line || null, logRef: result.error?.log ? ctx.ref(result.error.log) : null };
  if (!data) {
    return { ...empty, state: "failed", ...failure };
  }
  const memory = recs(ctx);
  const saved = new Map<string, SavedBrief>();
  // Newest first: the first saved brief of an address is the one shown. A brief saved earlier is shown only while the
  // plan still lists its address, so the card does not fill with every brief ever made.
  (data.saved || []).forEach((b) => {
    const k = cardKey(b.group, b.locale, b.part);
    if (!saved.has(k)) {
      saved.set(k, b);
    }
  });
  const cards: CardView[] = [];
  const seen = new Set<string>();
  const draw = (key: string, plan: PlanBrief | null): void => {
    seen.add(key);
    const rec = memory[key] ?? (plan && saved.has(key) ? recOfSaved(saved.get(key)!) : null);
    const base = rec ?? plan;
    if (!base) {
      return;
    }
    const brief: BriefView | null = rec ? { id: rec.id, madeAt: rec.madeAt, items: rec.items, mdRef: ctx.ref(rec.md), mdPath: rec.md,
      jsonRef: ctx.ref(rec.json), backedUp: rec.backedUp,
      files: rec.files.map((f) => ({ file: f.file, ref: ctx.ref(f.path), path: f.path, items: f.items })) } : null;
    cards.push({ key, group: base.group, title: base.title, locale: base.locale, language: base.language, part: base.part,
      parts: base.parts, items: rec ? rec.items : plan!.items, stage: rec ? (rec.result ? "checked" : "made") : "plan",
      brief, result: rec?.result ? undoMatched(ctx, rec.result, rec.backupRun) : null,
      earlier: rec && !rec.result && rec.earlier ? { at: rec.earlier.generated_at, summary: rec.earlier.summary } : null,
      note: notes(ctx)[key] ?? null, fromPlan: !!plan });
  };
  data.plan.briefs.forEach((b) => draw(cardKey(b.group, b.locale, b.part), b));
  // A brief made in this window whose texts the plan no longer lists: its result stays until the window is reloaded.
  Object.keys(memory).filter((k) => !seen.has(k)).forEach((k) => draw(k, null));
  const done = cards.filter((c) => c.result && (c.result.verdict === "all_fixed" || c.result.verdict === "undone")).length;
  return { state: "ready", ...failure, fixable: data.plan.fixable_by_rule, items: data.plan.items, done, total: cards.length, cards };
}

// ---- the card's lines -----------------------------------------------------------------------------

/** Set the card's own line and draw it. */
function say(ctx: TabContext, key: string, line: Partial<CardNote> & { tone: CardNote["tone"]; text: string }): void {
  notes(ctx)[key] = { path: null, ref: null, logRef: null, fix: null, ...line };
  ctx.refresh();
}

/** The line a card says about its last click (null when none): read by Fix This Language, which composes the card's buttons. */
export function cardNoteOf(ctx: TabContext, key: string): CardNote | null {
  return notes(ctx)[key] ?? null;
}

/** One card as drawn now (made, checked, with its result), or null when no card has this key. */
export function cardOf(ctx: TabContext, key: string): CardView | null {
  return handoverView(ctx)?.cards.find((c) => c.key === key) ?? null;
}

/** Close the card's own line. */
export function dismissBriefNote(ctx: TabContext, key: string): void {
  notes(ctx)[key] = null;
  ctx.refresh();
}

/** A failed run's sentence: the tool's named cause with its fix, else its own last message, else the fallback. */
function reasonOf(outcome: RunOutcome, fallback: string): string {
  if (outcome.cause && outcome.cause.code !== "unknown" && outcome.summary) {
    return outcome.summary;
  }
  return outcome.message || outcome.summary || fallback;
}

/** A failed run as an error line in the card: what failed, why, what to do, with the log. */
function fail(ctx: TabContext, key: string, what: string, outcome: RunOutcome, op: string, doc?: Record<string, unknown>): void {
  // The tool's own sentence (`error` of a refused make) beats the run's summary.
  const why = str(doc?.error) || reasonOf(outcome, ctx.t("The tool gave no answer."));
  say(ctx, key, { tone: "bad", text: ctx.t("{what} {why} Nothing was changed.", { what, why }), logRef: outcome.log ? ctx.ref(outcome.log) : null,
    fix: { label: ctx.t("Try Again"), op } });
}

/** The newest memory record of a card, or null with a line saying the brief is gone. */
function recOf(ctx: TabContext, key: string): Rec | null {
  const rec = recs(ctx)[key];
  if (rec) {
    return rec;
  }
  // A brief saved earlier is a record only after the card showed it: take it from the check's list.
  const data = ctx.check<HandoverData>("handover");
  const saved = (data?.ok ? data.data : data?.lastGood?.data)?.saved?.find((b) => cardKey(b.group, b.locale, b.part) === key);
  if (saved) {
    recs(ctx)[key] = recOfSaved(saved);
    return recs(ctx)[key];
  }
  say(ctx, key, { tone: "neutral", text: ctx.t("That brief is no longer listed. The list is read again.") });
  ctx.requestCheck("handover", "brief gone");
  return null;
}

// ---- the buttons ----------------------------------------------------------------------------------

/**
 * How a button's run ended, for Fix This Language: "ok" (it did its job), "canceled" (the developer pressed Stop: the
 * flow must not start its next run) or "failed" (the card's own line says why). Judged from the run's outcome, never from
 * the card's stage, which an older record can already have.
 */
export type StepEnd = "ok" | "canceled" | "failed";

/**
 * The one place that builds the `handover make` arguments. A follow-up passes `--from-brief` and, when the extension knows
 * the true first run of the chain, `--root-run` too (the hub's own fallback for a manifest without root_run is its own run,
 * which is wrong for a brief that was re-made before root_run existed); a re-make of a card whose first brief was checked
 * passes `--root-run <first run id>`; a first make passes neither. Adjust the flag names here only.
 */
function makeArgs(project: string, how: { fromBrief: string; rootRun: string | null } | { plan: PlanBrief; rootRun: string | null }): string[] {
  const root = how.rootRun ? ["--root-run", how.rootRun] : [];
  if ("fromBrief" in how) {
    return ["handover", project, "make", "--from-brief", how.fromBrief, ...root, "--json"];
  }
  const { plan } = how;
  return ["handover", project, "make", "--group", plan.group, "--locale", plan.locale, "--part", String(plan.part), ...root, "--json"];
}

/**
 * Brief for AI Tool: `handover make` for one plan brief, or (`followup`) for the texts of the made brief that still
 * fail. The hub copies the listed files into its backup folder first and makes no brief when that fails.
 */
export async function makeBrief(ctx: TabContext, project: string, key: string, followup = false, planned?: PlanBrief): Promise<StepEnd> {
  // More than one run in this action (steps, loop): a Stop on one ends the rest, never starts the next (steps.ts).
  ctx = stepped(ctx);
  const data = ctx.check<HandoverData>("handover");
  // `planned`: Fix This Language reads a fresh plan right after its rule repairs, when the check's own plan still lists
  // the texts the repairs fixed (it is refreshed after the project check), so the brief is made from the fresh one.
  const plan = planned ?? (data?.ok ? data.data : data?.lastGood?.data)?.plan.briefs.find((b) => cardKey(b.group, b.locale, b.part) === key);
  const from = followup ? recOf(ctx, key) : null;
  if (followup && !from) {
    return "failed";
  }
  if (!followup && !plan) {
    say(ctx, key, { tone: "neutral", text: ctx.t("That brief is no longer in the list, so its texts are fixed or changed. The list is read again.") });
    ctx.requestCheck("handover", "brief gone");
    return "failed";
  }
  // A re-make (not a follow-up) of a card whose first brief is still live must tell the hub which run is the first one,
  // else the hub treats it as a fresh brief and reports its own run as the Undo run (Undo hidden every time).
  // Fix: a record with no result was never checked, so nothing proves its backup run can chain (the hub refuses a run it
  // cannot chain, and the check that arms Undo has not run): only a CHECKED, not undone first brief is kept; anything else
  // makes a fresh brief with its own backup.
  const earlier = recs(ctx)[key];
  const keepFirst = !!earlier && !!earlier.result && earlier.result.verdict !== "undone" && !!earlier.backupRun;
  // A follow-up passes the first run the extension knows too: the hub's fallback for a manifest without root_run is the
  // follow-up's source brief's own run, which is not the first run when that brief was itself a re-make.
  const rootRun = followup ? (from!.backupRun || null) : keepFirst ? earlier!.backupRun : null;
  const makeWith = (root: string | null): Promise<RunOutcome> => ctx.run({ label: ctx.t("Making the brief and a backup"), script: "translate",
    args: makeArgs(project, followup ? { fromBrief: from!.id, rootRun: root } : { plan: plan!, rootRun: root }), log: "onFailure", resultInTab: true });
  let outcome = await makeWith(rootRun);
  // Fix: the stored first run is trusted, but the hub exits 2 for a root run that is gone (undone, removed or never a run of
  // this project). That left the card failing on every Try Again. The stored record is dropped and the brief is made once
  // more as a fresh one; the card then says what happened (no raw ids, the hub's own text stays in the log).
  let restarted = false;
  if (rootRun && !outcome.ok && outcome.code === 2 && outcome.reason !== "cancel") {
    delete recs(ctx)[key];
    restarted = true;
    outcome = await makeWith(null);
  }
  const doc = obj(outcome.json);
  const brief = list(doc.briefs)[0];
  const rec = brief ? recOfMade(brief, new Date().toISOString()) : null;
  if (!outcome.ok || !rec) {
    if (outcome.reason === "cancel") {
      say(ctx, key, { tone: "neutral", text: ctx.t("Making the brief was stopped. No brief was made. Press Brief for AI Tool to start again.") });
      return "canceled";
    }
    fail(ctx, key, ctx.t("The brief could not be made."), outcome, followup ? "followupBrief" : "makeBrief", { error: brief?.error ?? doc.error });
    return "failed";
  }
  // Fix: pressing Fix This Language Again after the AI tool edited the files made a second backup of the EDITED files and
  // replaced the record's backup run with it, so Undo AI Edits restored the AI's edits while its tooltip said "before the
  // briefs". A brief already made for this card and not undone keeps its FIRST backup run (the files as they were before
  // any edit); an undone brief starts over, since its files are back as they were.
  // (`earlier` and `keepFirst` were read before the run, above: the run must not see a record this click is about to replace.)
  // (After a restart the first run is gone, so the fresh brief's own run is the one Undo restores.)
  const firstRun = restarted ? rec.backupRun : followup && from ? from.backupRun : keepFirst ? earlier!.backupRun : rec.backupRun;
  // A follow-up keeps the address of the brief it follows, so the card stays one card. It also keeps the FIRST brief's
  // backup run: the follow-up's own backup holds the state after round one, so Undo AI Edits restoring it would leave
  // round one's edits in place while the card says the files are back as they were before the edits.
  recs(ctx)[key] = { ...rec, group: plan?.group ?? rec.group, locale: plan?.locale ?? rec.locale, part: plan?.part ?? rec.part,
    backupRun: firstRun };
  if (restarted) {
    // Neutral, not ok: Fix This Language drops its "backup made" line, and this one must stay (it changes what Undo covers).
    // Fix: a follow-up made after the restart still belongs to the chain whose first backup is gone, so the hub offers no Undo
    // for it at all; the line promised "Undo AI Edits will take back the edits made after this point". It now says the truth.
    if (followup) {
      say(ctx, key, { tone: "neutral", text: ctx.t("The first backup of this brief is no longer available, so Undo AI Edits is not offered for this follow-up. The follow-up brief was made. Paste it into your AI coding tool, then press Check Result.") });
      return "ok";
    }
    say(ctx, key, { tone: "neutral", text: ctx.t("The first backup of this brief is no longer available, so a new brief and a new backup were made. Undo AI Edits will take back only the edits made after this point. Paste the new brief into your AI coding tool, then press Check Result.") });
    return "ok";
  }
  say(ctx, key, { tone: "ok", text: ctx.t("Backup made. Undo AI Edits is available once Check Result has seen the edits.") });
  return "ok";
}

/** What Fix All's brief step did: the card keys of the briefs made, the one file holding them all, and how it ended. */
export interface AllBriefs {
  end: StepEnd;
  keys: string[];
  /** The combined Markdown file (`make --combined`), or "" when none was written. */
  combined: string;
  /** The tool's sentence and log of a failure, else "". */
  why: string;
  logRef: string | null;
}

/**
 * Fix All, step 3: `handover make --combined` for everything left, in one run. Each brief is recorded like one made from
 * its own button (so Copy Brief, Check Result and Undo AI Edits work per brief) and the tool writes one more file
 * holding them all, which is what the person pastes into their AI coding tool.
 */
export async function makeAllBriefs(ctx: TabContext, project: string): Promise<AllBriefs> {
  const outcome = await ctx.run({ label: ctx.t("Making the brief and a backup"), script: "translate",
    args: ["handover", project, "make", "--combined", "--json"], log: "onFailure", resultInTab: true });
  const doc = obj(outcome.json);
  const at = new Date().toISOString();
  const keys: string[] = [];
  for (const brief of list(doc.briefs)) {
    const rec = recOfMade(brief, at);
    // A brief with no page or backup is not one the card can show; the tool's error line says why.
    if (rec) {
      const key = cardKey(rec.group, rec.locale, rec.part);
      recs(ctx)[key] = rec;
      notes(ctx)[key] = null;
      keys.push(key);
    }
  }
  ctx.refresh();
  const why = outcome.ok ? "" : str(doc.error) || reasonOf(outcome, ctx.t("The tool gave no answer."));
  return { end: outcome.reason === "cancel" ? "canceled" : outcome.ok ? "ok" : "failed", keys,
    combined: str(doc.combined), why, logRef: outcome.log ? ctx.ref(outcome.log) : null };
}

/** Copy Brief: the brief's page on the clipboard, with the one sentence that says what to do next. */
export async function copyBrief(ctx: TabContext, key: string): Promise<void> {
  const rec = recOf(ctx, key);
  if (!rec) {
    return;
  }
  let text = rec.markdown;
  if (text === null) {
    try {
      text = handoverHooks.readText(rec.md);
    } catch {
      // Fix: the card printed the system's own error text (a code and a full path). The cause is named in plain words; the
      // exact error is already in the log (traced), and the brief's file is clickable in the same line.
      say(ctx, key, { tone: "bad", text: ctx.t("The brief could not be read. The file may have been moved or deleted. Press Open Brief File to look for it, or Brief for AI Tool to make it again."),
        path: rec.md, ref: ctx.ref(rec.md) });
      return;
    }
  }
  try {
    await handoverHooks.copy(text);
  } catch (err) {
    // Same fix as above: no raw system error in the card; the file to copy from is the clickable fix. The clipboard hook
    // is not traced, so the exact error goes to the log here.
    reportError("problems brief copy to clipboard", err, { what: plainT("The brief could not be put on the clipboard."), paths: [rec.md], quiet: true });
    say(ctx, key, { tone: "bad", text: ctx.t("The brief could not be put on the clipboard. Another program may be holding it. Press Open Brief File and copy it from there."),
      path: rec.md, ref: ctx.ref(rec.md) });
    return;
  }
  say(ctx, key, { tone: "ok", text: ctx.t("Copied the brief for {count} texts. Paste it into your AI coding tool. It edits the language files listed in the brief. Then press Check Result.",
    { count: rec.items }) });
}

/** Check Result: `handover check --brief ID`, kept on the brief's record and drawn in its card. */
export async function checkBrief(ctx: TabContext, project: string, key: string): Promise<StepEnd> {
  const rec = recOf(ctx, key);
  if (!rec) {
    return "failed";
  }
  const outcome = await ctx.run({ label: ctx.t("Checking the edits"), script: "translate",
    args: ["handover", project, "check", "--brief", rec.id, "--json"], log: "onFailure", resultInTab: true });
  const result = parseResult(ctx, outcome.json);
  if (!outcome.ok || !result) {
    if (outcome.reason === "cancel") {
      say(ctx, key, { tone: "neutral", text: ctx.t("The check was stopped. Nothing was changed. Press Check Result to check again.") });
      return "canceled";
    }
    fail(ctx, key, ctx.t("The result could not be checked."), outcome, "checkBrief");
    return "failed";
  }
  rec.result = result;
  notes(ctx)[key] = null;
  ctx.refresh();
  return "ok";
}

/** The language files of a card's brief that the check found changed, for the Undo's declaration. */
export function undoLocales(ctx: TabContext, key: string): string[] {
  const rec = recs(ctx)[key];
  return rec ? [rec.locale] : [];
}

/**
 * Undo AI Edits: restore of the brief's backup run (it refuses while a file differs from what the check recorded, so a
 * later edit is never overwritten), then a new check so the card says "undone".
 */
export async function undoBrief(ctx: TabContext, project: string, key: string): Promise<StepEnd> {
  // More than one run in this action (steps, loop): a Stop on one ends the rest, never starts the next (steps.ts).
  ctx = stepped(ctx);
  const rec = recOf(ctx, key);
  if (!rec) {
    return "failed";
  }
  const outcome = await ctx.run({ label: ctx.t("Undoing the AI tool's edits"), script: "translate", args: fileUndoArgs(project, rec.backupRun),
    writesProject: true, writesLocales: [rec.locale], log: "always", resultInTab: true });
  if (outcome.reason === "cancel") {
    say(ctx, key, { tone: "neutral", text: ctx.t("Undo was stopped. The files are as they were when it started. Press Undo AI Edits to try again.") });
    return "canceled";
  }
  const reply = obj(outcome.json);
  // A refusal is final (restore.v1 refused_reason): "changed" means a file differs from what the check recorded, so the
  // restore would overwrite a later edit. The line names the file (clickable) as its fix: review it, then undo by hand.
  if (str(reply.refused_reason)) {
    const changed = str(reply.refused_reason) === "changed";
    // A record rebuilt from the saved list after a window reload has no files, so the link falls back to what the last
    // check named (a warning's file, the Open File action) and then to the restore answer's own files, so the warning
    // always has a clickable file to review.
    const first = rec.files[0]?.path ?? rec.result?.warnings.find((w) => w.path)?.path
      ?? rec.result?.actions.find((a) => a.path)?.path
      ?? absoluteFile(reply.files) ?? null;
    say(ctx, key, { tone: changed ? "warn" : "neutral", text: str(reply.summary) || (changed
      ? ctx.t("A language file changed after the check, so the edits were not undone and nothing was overwritten. Open the file, review the change, then press Check Result.")
      : ctx.t("There is nothing to undo for this brief.")), path: changed ? first : null, ref: changed && first ? ctx.ref(first) : null });
    // Fix: "already" means the card's result is stale (another window or an earlier click undid this run), so it kept the
    // old result and its Undo button after the refusal line. Read the brief's state again so the card shows the undone
    // result and the button goes away; the refusal line is put back after the read (a check clears the card's line).
    // Only "already" re-reads: "changed" must not run a second check (its line names the file to open).
    if (str(reply.refused_reason) === "already") {
      const line = notes(ctx)[key];
      const again = await checkBrief(ctx, project, key);
      if (again === "canceled") {
        return "canceled";
      }
      if (again === "ok" && line) {
        notes(ctx)[key] = line;
        ctx.refresh();
      }
    }
    return "failed";
  }
  const done = restoreResult(outcome.json);
  const files = reply.files;
  // A restore of whole files answers with the files put back, not texts: either counts as an Undo that ran.
  if (!outcome.ok || (!done && !Array.isArray(files))) {
    fail(ctx, key, ctx.t("The edits could not be undone."), outcome, "undoBrief");
    return "failed";
  }
  ctx.requestCheck("project", "brief edits undone");
  // Read the result again so the card says the brief was undone, and keeps no stale "fixed" count.
  const again = await checkBrief(ctx, project, key);
  if (again === "canceled") {
    return "canceled";
  }
  if (!notes(ctx)[key]) {
    say(ctx, key, { tone: "ok", text: ctx.t("The language files are back as they were before the edits.") });
  }
  return "ok";
}

/** Queue for Next Run: the texts of the brief that are not fixed are marked for the next translation run (no model runs). */
export async function queueBrief(ctx: TabContext, project: string, key: string): Promise<void> {
  const rec = recOf(ctx, key);
  const open = (rec?.result?.items || []).filter((i) => i.state !== "fixed" && i.state !== "key_removed");
  if (!rec || !open.length) {
    say(ctx, key, { tone: "neutral", text: ctx.t("No text of this brief is left to mark for the next run.") });
    return;
  }
  const file = handoverHooks.writeTemp(selectionJson(open.map((i) => ({ resource: i.file, key: i.key, locale: i.locale }))));
  let outcome: RunOutcome;
  try {
    outcome = await ctx.run({ label: open.length === 1 ? ctx.t("Marking 1 text for the next run") : ctx.t("Marking {count} texts for the next run", { count: open.length }),
      script: "translate", args: queueArgs(project, file), writesProject: true, writesLocales: [], log: "onFailure", resultInTab: true });
  } finally {
    handoverHooks.removeTemp(file);
  }
  if (!outcome.ok) {
    fail(ctx, key, ctx.t("The texts could not be marked for the next run."), outcome, "queueBrief");
    return;
  }
  // The fix of this line is Translate, where the owner starts the run: this button never does.
  say(ctx, key, { tone: "ok", text: open.length === 1
    ? ctx.t("1 text is marked for the next translation run. Nothing was translated. Start the run on Translate when ready.")
    : ctx.t("{count} texts are marked for the next translation run. Nothing was translated. Start the run on Translate when ready.", { count: open.length }),
  logRef: outcome.log ? ctx.ref(outcome.log) : null });
}

/** The languages Check Meaning with Model would compare for a card (the brief's language), or empty when it is gone. */
export function meaningLocales(ctx: TabContext, key: string): string[] {
  const rec = recOf(ctx, key);
  return rec ? [rec.locale] : [];
}
