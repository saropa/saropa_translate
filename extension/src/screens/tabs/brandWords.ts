/*
 * "Brand words": a closed fold on Setup > Languages that lets a developer who does not read the target language decide
 * which words stay as written in every translation (plan Phase 7, Decision 8; `translate.py brands ...`).
 *
 * What it shows, all from the `brands` check (checks/kinds/brands.ts, read only, runs when the page opens):
 *   - the effective list in layers: the built-in words (each can be switched off for THIS project), the words set for
 *     every project in the tool's settings, the project's own names kept in English (edited in the part above, never
 *     here) and the words added here;
 *   - "Suggested words": candidates found in the project's English texts, each with how many texts use it and
 *     example texts. Accept keeps the word as written (`brands accept`); Not a Brand refuses it so it is not offered
 *     again (`brands reject`). Both apply at once, with no question: the row says what happened and offers Undo in
 *     the same row (`brands forget`, which puts the word back to undecided);
 *   - Add Word: a word of the developer's own (`brands accept`), with Undo in its own line.
 *
 * Every change writes only the tool's own decision file, never a project file, so it needs no write approval and
 * keeps no backup; Undo is the inverse command. A decided suggestion stays in its place with its result line until
 * Undo or Close; the check runs again after each change, so the list never lags behind the click.
 *
 * Memory (ctx.memory.brandWords): result lines by row key, the decided suggestions (kept so the row survives the
 * recheck that no longer lists the word), and which row is busy. Cleared with the project (the host clears memory).
 *
 * No vscode import.
 */
import { BrandListDoc, BrandSuggestionRow, BrandsData } from "../../checks/kinds/brands";
import { TabContext } from "../tab";
import { RunOutcome } from "../runService";
import { pinLog } from "../../pathLinks";

/** The change actions of `translate.py brands`. */
type Action = "accept" | "reject" | "switch-off" | "switch-on" | "forget";

/** The inverse command that takes a change back. */
interface UndoStep {
  action: Action;
  term: string;
  /** What the undone row says, so the line after Undo names what happened. */
  said: string;
}

/** One result line as the screen draws it, and the Undo it offers. */
export interface BrandLine {
  level: "ok" | "problem" | "neutral";
  text: string;
  /** True while an Undo is offered (the screen draws the button; the step stays in memory). */
  undo: boolean;
  /** The log of a failed change, as a token the screen may open. */
  logRef: string | null;
}

/** What a row of memory holds. */
interface LineRecord {
  level: BrandLine["level"];
  text: string;
  undo: UndoStep | null;
  logRef: string | null;
}

/** A suggestion that was accepted or refused, kept so its row stays where it was. */
interface Decided {
  action: "accept" | "reject";
  row: BrandSuggestionRow;
  index: number;
}

/** The fold's memory record. */
interface Mem {
  lines: Record<string, LineRecord>;
  decided: Record<string, Decided>;
  busy: string | null;
  /** The time of the check result the screen saw when a change started: while it is still the newest, a recheck runs. */
  waitingFor: string | null;
}

/** One suggestion row. */
export interface BrandSuggestionView {
  key: string;
  term: string;
  /** How many texts use the word. */
  count: number;
  /** "identifier" (shaped like a name: JSON, llama.cpp) or "capitalized" (a capitalized word inside a sentence). */
  kind: BrandSuggestionRow["kind"];
  examples: string[];
  decided: "accept" | "reject" | null;
  line: BrandLine | null;
}

/** One built-in word. */
export interface BrandShippedView {
  key: string;
  term: string;
  /** Where it is switched off: this project, or every project (set elsewhere; this fold cannot switch it back on). */
  off: "project" | "all" | null;
  line: BrandLine | null;
}

/** One word added in this fold. */
export interface BrandAddedView {
  key: string;
  term: string;
  /** True while the word is on the stored list; a word just taken out keeps only its line (with Undo). */
  listed: boolean;
  line: BrandLine | null;
}

/** The fold's view model. */
export interface BrandWordsView {
  /** "checking" while the list and the suggestions are being read (the first time, or after a change). */
  status: "checking" | "ready" | "failed";
  /** A failed check: the tool's plain line and its log. The list below is the last good one, when there is one. */
  error: { line: string; logRef: string | null } | null;
  /** True when the rows come from an earlier check than the failed one. */
  stale: boolean;
  /** How many words are kept as written in every language for this project. */
  effective: number;
  /** How many English texts the suggestions were found in; null before the first read. */
  strings: number | null;
  suggestions: BrandSuggestionView[];
  shipped: BrandShippedView[];
  added: BrandAddedView[];
  /** The project's own names kept in English (edited in the part above). */
  projectTerms: string[];
  /** The words set for every project in the tool's settings. */
  toolWide: string[];
  /** The result line of the Add Word field. */
  addLine: BrandLine | null;
  /** The row key whose change runs now, or null. */
  busy: string | null;
}

/** The longest word the field takes: the tool refuses nothing longer than a line, the field says so before sending. */
export const MAX_BRAND_WORD = 100;

/** The memory record, made on first use. */
function mem(ctx: TabContext): Mem {
  const held = ctx.memory.brandWords as Mem | undefined;
  if (held) {
    return held;
  }
  const fresh: Mem = { lines: {}, decided: {}, busy: null, waitingFor: null };
  ctx.memory.brandWords = fresh;
  return fresh;
}

/** The row keys: one place, used to draw, to click and to remember. */
const sugKey = (term: string): string => "sug:" + term;
const shipKey = (term: string): string => "ship:" + term;
const addKey = (term: string): string => "add:" + term;
const NEW_KEY = "new";

/** A record as the screen draws it. */
function lineOf(rec: LineRecord | undefined): BrandLine | null {
  return rec ? { level: rec.level, text: rec.text, undo: !!rec.undo, logRef: rec.logRef } : null;
}

/** The newest usable data of the check: this run's, else the last good one. */
function dataOf(ctx: TabContext): { data: BrandsData | null; stale: boolean } {
  const r = ctx.check<BrandsData>("brands");
  if (!r) {
    return { data: null, stale: false };
  }
  return r.ok ? { data: r.data, stale: false } : { data: r.lastGood?.data ?? null, stale: true };
}

/** The suggestions in order: the check's, with each decided one put back at the place it had. */
function suggestionRows(m: Mem, listed: BrandSuggestionRow[]): BrandSuggestionView[] {
  const rows: BrandSuggestionView[] = listed.filter((s) => !m.decided[s.term]).map((s) => ({
    key: sugKey(s.term), term: s.term, count: s.count, kind: s.kind, examples: s.examples.slice(0, 3), decided: null,
    line: lineOf(m.lines[sugKey(s.term)]),
  }));
  // A decided word is no longer listed (or still is, until the recheck ends): it is shown once, where it stood.
  Object.entries(m.decided).sort((a, b) => a[1].index - b[1].index).forEach(([term, d]) => {
    rows.splice(Math.min(d.index, rows.length), 0, {
      key: sugKey(term), term, count: d.row.count, kind: d.row.kind, examples: d.row.examples.slice(0, 3), decided: d.action,
      line: lineOf(m.lines[sugKey(term)]),
    });
  });
  return rows;
}

/** The brand words fold's view model; null with no open project (nothing to read). */
export function brandWordsView(ctx: TabContext): BrandWordsView | null {
  if (!ctx.project) {
    return null;
  }
  const m = mem(ctx);
  const r = ctx.check<BrandsData>("brands");
  const { data, stale } = dataOf(ctx);
  // A change asked for a recheck: until a newer result arrives, the list says it is being read again.
  const waiting = m.waitingFor !== null && !!r && r.at === m.waitingFor;
  if (!waiting && m.waitingFor !== null) {
    m.waitingFor = null;
  }
  const status: BrandWordsView["status"] = !r || waiting ? "checking" : r.ok ? "ready" : "failed";
  const list: BrandListDoc | null = data ? data.list : null;
  const shipped = (list?.shipped ?? []).map((s): BrandShippedView => ({ key: shipKey(s.term), term: s.term, off: s.off,
    line: lineOf(m.lines[shipKey(s.term)]) }));
  // A word removed from the added list keeps its line (with Undo) until closed, so it is listed from the lines too.
  const addedTerms = [...(list?.accepted ?? [])];
  for (const key of Object.keys(m.lines)) {
    if (key.startsWith("add:") && !addedTerms.includes(key.slice(4))) {
      addedTerms.push(key.slice(4));
    }
  }
  return {
    status,
    error: r && !r.ok ? { line: r.error?.line ?? ctx.t("The brand words could not be read."), logRef: r.error?.log ? ctx.ref(r.error.log) : null } : null,
    stale,
    effective: list?.effective.length ?? 0,
    strings: data ? data.suggestions.strings : null,
    suggestions: suggestionRows(m, data?.suggestions.suggestions ?? []),
    shipped,
    added: addedTerms.map((term): BrandAddedView => ({ key: addKey(term), term, listed: (list?.accepted ?? []).includes(term),
      line: lineOf(m.lines[addKey(term)]) })),
    projectTerms: list?.project_terms ?? [],
    toolWide: list?.tool_wide ?? [],
    addLine: lineOf(m.lines[NEW_KEY]),
    busy: m.busy,
  };
}

/** A child's JSON when it is a brand-change.v1 document. */
function changedOf(json: unknown, term: string): boolean | null {
  const d = json as { schema?: unknown; results?: { term?: unknown; changed?: unknown }[] } | null;
  if (!d || d.schema !== "brand-change.v1" || !Array.isArray(d.results)) {
    return null;
  }
  const row = d.results.find((x) => x.term === term) ?? d.results[0];
  return row ? row.changed === true : null;
}

/**
 * One change of the stored decisions: runs `brands <action>` for one word and records the row's outcome line. Returns
 * the outcome's kind, so a caller can keep a decided suggestion where it was ("changed"), or leave the row alone
 * ("failed", the line says why).
 */
async function change(ctx: TabContext, key: string, action: Action, term: string,
  label: string): Promise<"changed" | "unchanged" | "failed" | "cancelled"> {
  const m = mem(ctx);
  const folder = ctx.project?.folder;
  if (!folder) {
    // No project is open: say so in the clicked row with what to do, never a silent "failed".
    m.lines[key] = { level: "problem", undo: null, logRef: null,
      text: ctx.t("{term} was not saved because no project folder is open. Open the project folder in VS Code, then try again.", { term }) };
    return "failed";
  }
  m.busy = key;
  ctx.refresh();
  let out: RunOutcome;
  try {
    // The word follows `--` so one that starts with a dash is a word and never an option.
    out = await ctx.run({ label, script: "translate", args: ["brands", action, folder, "--json", "--", term],
      log: "onFailure", resultInTab: true });
  } catch (err) {
    // A rejected run must not leave the fold busy (later clicks would return silently): clear it and say what failed.
    m.lines[key] = { level: "problem", undo: null, logRef: null,
      text: ctx.t("{term} was not saved. {why} Try again.", { term, why: String((err as Error)?.message || err) }).replace(/\s{2,}/g, " ").trim() };
    return "failed";
  } finally {
    m.busy = null;
  }
  if (out.reason === "cancel") {
    // Stopped by the person: nothing changed and nothing is said; the list is read again.
    return "cancelled";
  }
  const changed = out.ok ? changedOf(out.json, term) : null;
  if (changed === null) {
    // What failed, why (the tool's own last line) and what to do; the log opens from the same line.
    const why = out.message || out.summary || "";
    m.lines[key] = { level: "problem", undo: null, logRef: out.log ? ctx.ref(out.log) : null,
      text: pinLog(ctx.t("{term} was not saved. {why} Try again; if it fails again, open [the log](log:last).", { term, why }).replace(/\s{2,}/g, " ").trim(), out.log ? ctx.ref(out.log) : null) };
    return "failed";
  }
  // Rows read again: the word moves between the lists, and the count and suggestions follow.
  const seen = ctx.check<BrandsData>("brands")?.at ?? null;
  m.waitingFor = seen;
  ctx.requestCheck("brands", "brand words changed");
  return changed ? "changed" : "unchanged";
}

/** The first word of an op's arguments, trimmed ("" when the screen sent none). */
function termOf(args: unknown): string {
  const v = (args as { term?: unknown } | null)?.term;
  return typeof v === "string" ? v.trim() : "";
}

/** Accept (keep as written) or Not a Brand (refuse) one suggestion, with Undo in its row. */
export async function decideSuggestion(ctx: TabContext, args: unknown, action: "accept" | "reject"): Promise<void> {
  const m = mem(ctx);
  const term = termOf(args);
  const key = sugKey(term);
  const view = brandWordsView(ctx);
  const row = view?.suggestions.find((s) => s.term === term && !s.decided);
  // A stale click (the word is not listed any more) changes nothing; the redraw shows the list as it is.
  if (!term || !row || m.busy) {
    ctx.refresh();
    return;
  }
  const index = view!.suggestions.indexOf(row);
  const label = action === "accept" ? ctx.t("Keeping {term} as written", { term }) : ctx.t("Refusing {term} as a brand word", { term });
  const result = await change(ctx, key, action, term, label);
  if (result === "changed" || result === "unchanged") {
    m.decided[term] = { action, row: { term, count: row.count, kind: row.kind, examples: row.examples }, index };
    // Undo only follows a change that happened: after "unchanged" the word was decided before this click, and an Undo
    // here would take back the person's earlier decision.
    m.lines[key] = result === "changed" ? {
      level: "ok", logRef: null,
      text: action === "accept"
        ? ctx.t("{term} is kept as written in every language. Texts are checked for it and it is hidden from the model.", { term })
        : ctx.t("{term} is not a brand word. It is not suggested again.", { term }),
      undo: { action: "forget", term, said: ctx.t("{term} is undecided again and may be suggested.", { term }) },
    } : { level: "neutral", logRef: null, undo: null,
      text: action === "accept" ? ctx.t("{term} was already kept as written. Nothing changed.", { term })
        : ctx.t("{term} was already refused as a brand word. Nothing changed.", { term }) };
  }
  ctx.refresh();
}

/** Add a word of the developer's own (it is kept as written), with Undo in the field's line. */
export async function addWord(ctx: TabContext, args: unknown): Promise<void> {
  const m = mem(ctx);
  const term = termOf(args);
  // An empty or over-long word changes nothing; the line says what to do, so the click is never silent.
  if (!term || term.length > MAX_BRAND_WORD) {
    m.lines[NEW_KEY] = { level: "problem", undo: null, logRef: null,
      text: !term ? ctx.t("Type a word first, then press Add Word.")
        : ctx.t("That word is longer than {max} characters. Type a shorter word, then press Add Word.", { max: MAX_BRAND_WORD }) };
    ctx.refresh();
    return;
  }
  if (m.busy) {
    ctx.refresh();
    return;
  }
  delete m.lines[NEW_KEY];
  const result = await change(ctx, NEW_KEY, "accept", term, ctx.t("Keeping {term} as written", { term }));
  if (result === "changed") {
    m.lines[NEW_KEY] = { level: "ok", logRef: null,
      text: ctx.t("{term} is kept as written in every language.", { term }),
      undo: { action: "forget", term, said: ctx.t("{term} is not kept as written any more.", { term }) } };
  } else if (result === "unchanged") {
    m.lines[NEW_KEY] = { level: "neutral", undo: null, logRef: null, text: ctx.t("{term} was already kept as written.", { term }) };
  }
  ctx.refresh();
}

/** Take back a word added here (the list's x): `brands forget`, with Undo that adds it again. */
export async function removeWord(ctx: TabContext, args: unknown): Promise<void> {
  const m = mem(ctx);
  const term = termOf(args);
  const key = addKey(term);
  if (!term || m.busy) {
    ctx.refresh();
    return;
  }
  const result = await change(ctx, key, "forget", term, ctx.t("Taking {term} out of the list", { term }));
  if (result === "changed") {
    m.lines[key] = { level: "ok", logRef: null,
      text: ctx.t("{term} is not kept as written any more.", { term }),
      undo: { action: "accept", term, said: ctx.t("{term} is kept as written again.", { term }) } };
  } else if (result === "unchanged") {
    // Nothing was removed, so no Undo: it would add a word the person never had.
    m.lines[key] = { level: "neutral", logRef: null, undo: null, text: ctx.t("{term} was not in the list. Nothing changed.", { term }) };
  }
  ctx.refresh();
}

/** Switch a built-in word off, or on again, for this project only; the row's line offers Undo. */
export async function switchWord(ctx: TabContext, args: unknown): Promise<void> {
  const m = mem(ctx);
  const term = termOf(args);
  const off = (args as { off?: unknown } | null)?.off === true;
  const key = shipKey(term);
  if (!term || m.busy) {
    ctx.refresh();
    return;
  }
  const label = off ? ctx.t("Switching {term} off for this project", { term }) : ctx.t("Switching {term} on for this project", { term });
  const result = await change(ctx, key, off ? "switch-off" : "switch-on", term, label);
  if (result === "unchanged") {
    // Already in the asked state: Undo would run the opposite switch and change what the person set earlier.
    m.lines[key] = { level: "neutral", logRef: null, undo: null,
      text: off ? ctx.t("Already switched off, nothing changed.") : ctx.t("Already switched on, nothing changed.") };
  } else if (result === "changed") {
    m.lines[key] = { level: "ok", logRef: null,
      text: off ? ctx.t("{term} is no longer kept as written in this project. The model may translate it.", { term })
        : ctx.t("{term} is kept as written in this project again.", { term }),
      undo: { action: off ? "switch-on" : "switch-off", term,
        said: off ? ctx.t("{term} is kept as written in this project again.", { term })
          : ctx.t("{term} is no longer kept as written in this project. The model may translate it.", { term }) } };
  }
  ctx.refresh();
}

/** The row key an Undo belongs to ("sug:Term", "ship:Term", "add:Term" or "new"). */
function keyOf(args: unknown): string {
  const v = (args as { key?: unknown } | null)?.key;
  return typeof v === "string" ? v : "";
}

/** Undo the change a row's line offers: the inverse command, then a plain line (no further Undo) in the same row. */
export async function undoChange(ctx: TabContext, args: unknown): Promise<void> {
  const m = mem(ctx);
  const key = keyOf(args);
  const step = m.lines[key]?.undo;
  // An Undo with nothing to undo (a second click, a closed line) changes nothing; the redraw says the line is gone.
  if (!step || m.busy) {
    ctx.refresh();
    return;
  }
  const result = await change(ctx, key, step.action, step.term, ctx.t("Undoing the last change to {term}", { term: step.term }));
  if (result === "failed") {
    // The failed line replaced the row's line; the Undo that failed stays offered inside it, so it can be tried again.
    m.lines[key].undo = step;
    ctx.refresh();
    return;
  }
  if (result !== "cancelled") {
    // A suggestion that was decided returns to being a plain suggestion once the recheck lists it again.
    if (key.startsWith("sug:")) {
      delete m.decided[step.term];
      delete m.lines[key];
    } else {
      m.lines[key] = { level: "neutral", text: step.said, undo: null, logRef: null };
    }
  }
  ctx.refresh();
}

/** Close a result line (Close beside a line without Undo, or a line whose Undo is no longer wanted). */
export function closeLine(ctx: TabContext, args: unknown): void {
  const m = mem(ctx);
  const key = keyOf(args);
  const term = key.startsWith("sug:") ? key.slice(4) : "";
  delete m.lines[key];
  // A closed decided suggestion leaves the list: the word is decided, so the recheck no longer lists it.
  if (term) {
    delete m.decided[term];
  }
  ctx.refresh();
}

/** Check Again after a failed read: asks for the check and shows the list as being read. */
export function recheck(ctx: TabContext): void {
  mem(ctx).waitingFor = ctx.check("brands")?.at ?? null;
  ctx.requestCheck("brands", "brand words check again");
  ctx.refresh();
}
