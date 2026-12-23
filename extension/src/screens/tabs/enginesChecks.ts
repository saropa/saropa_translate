/*
 * Setup > Engine: the closed "Model checks" section.
 *
 * After a model download the tool runs the install checks by itself and stores one result per model
 * (`engines status`, cli.install_checks). This module turns those results into one card per installed model
 * and runs `engines check-model <tag>` when the person clicks Check This Model. Every sentence of a result is
 * worded by the tool; this module only chooses what to draw and never invents a verdict.
 *
 * Style guide 7.11: a warning always comes with its fix. The tool puts a fix text on every attention or problem
 * record and line; this module still draws such an item neutral when the text is missing or empty, so a
 * warning without its fix can never reach the screen.
 *
 * No vscode import: used by the Engines controller and its tests.
 */
import type { CliInstallCheck, CliInstallCheckLine, CliModelRow } from "../../checks/kinds/engines";
import type { TabContext } from "../tab";

/** The card that owns the Check This Model run bar and result (the section's own slot). */
export const CHECKS_ANCHOR = "checks";

/** The one op of the section. */
export const CHECKS_OP = "checkModel";

/** Levels a result can have on screen. */
export type ChecksLevel = "ok" | "attention" | "problem" | "neutral";

/** One result line as drawn: its level is already settled by the fix rule. */
export interface ChecksLine {
  level: ChecksLevel;
  label: string;
  value: string;
  detail: string | null;
  fix: string | null;
}

/** One model's card. */
export interface ChecksCard {
  /** The model's tag, which Check This Model sends back. */
  tag: string;
  /** The model's version as a person says it ("Qwen 3, 8B"). */
  version: string;
  /** The verdict's level; neutral while the model has no record. */
  level: ChecksLevel;
  /** The tool's verdict sentence, or null while the model has no record. */
  headline: string | null;
  /** When the run ended (12-hour clock) and how long it took, both worded by the tool; null while there is no record. */
  ran: { time: string; elapsed: string | null } | null;
  lines: ChecksLine[];
  /** The measured speed in the tool's words, for the button's tooltip; null while none was measured. */
  speed: string | null;
  /** What to do next, or null while there is no record. */
  next: string | null;
  waiting: string[];
  /** Token of the Open Log link, or null when the run wrote no log. */
  logRef: string | null;
  /** True while the model has no record: the card then says so in the screen's own words. */
  unchecked: boolean;
  /** The button of the card (always the same act). */
  button: { op: typeof CHECKS_OP; args: { tag: string }; label: string };
}

/** The section as the screen gets it. */
export interface ChecksView {
  /** The worst level of the cards; neutral when nothing has been checked. */
  level: ChecksLevel;
  cards: ChecksCard[];
}

/** True when a text is a real sentence (not null, empty or only blanks). */
function said(text: string | null | undefined): text is string {
  return typeof text === "string" && text.trim().length > 0;
}

/**
 * The level to draw for an item. Why: an attention or problem item whose fix text is missing would be a warning
 * nobody can clear, so it is drawn neutral (the owner's rule: no warning without its fix).
 */
export function drawnLevel(state: ChecksLevel, fix: string | null | undefined): ChecksLevel {
  if ((state === "attention" || state === "problem") && !said(fix)) {
    return "neutral";
  }
  return state === "ok" || state === "attention" || state === "problem" ? state : "neutral";
}

/** One result line with its level settled. */
function lineOf(c: CliInstallCheckLine): ChecksLine {
  return { level: drawnLevel(c.state, c.fix), label: c.label, value: c.value,
    detail: said(c.detail) ? c.detail : null, fix: said(c.fix) ? c.fix : null };
}

/** The worse of two levels (problem, attention, ok, neutral). */
function worse(a: ChecksLevel, b: ChecksLevel): ChecksLevel {
  const rank: Record<ChecksLevel, number> = { problem: 3, attention: 2, ok: 1, neutral: 0 };
  return rank[b] > rank[a] ? b : a;
}

/** The card of one model; `record` is undefined while the model has not been checked. */
function cardOf(tag: string, version: string, record: CliInstallCheck | undefined, ref: (file: string) => string): ChecksCard {
  const button = { op: CHECKS_OP, args: { tag }, label: "engines.checks.check_model" } as const;
  if (!record) {
    return { tag, version, level: "neutral", headline: null, ran: null, lines: [], speed: null, next: null, waiting: [], logRef: null,
      unchecked: true, button };
  }
  // The verdict's fix is the record's `next`: an attention or problem verdict without one is drawn neutral.
  return { tag, version, level: drawnLevel(record.state, record.next), headline: said(record.headline) ? record.headline : null,
    // The time and the length of the run, both worded (12-hour clock) by the tool; no time means no line.
    ran: said(record.ran_text) ? { time: record.ran_text, elapsed: said(record.elapsed_text) ? record.elapsed_text : null } : null,
    // A speed line that could not be measured is neutral; its words are not a speed.
    lines: (record.checks || []).map(lineOf), speed: (record.checks || []).find((c) => c.id === "speed" && c.state === "ok")?.value || null,
    next: said(record.next) ? record.next : null,
    waiting: (record.waiting || []).filter(said),
    // The log link only when the run wrote one.
    logRef: said(record.log) ? ref(record.log) : null, unchecked: false, button };
}

/**
 * The section for the installed models and the stored records. A record whose model is not in the model rows
 * (the larger llama.cpp model is not always one) still gets its card, named by the record's own tag. Null when
 * there is nothing to show, so the section stays hidden.
 */
export function checksView(models: CliModelRow[], records: Record<string, CliInstallCheck> | undefined,
  ref: (file: string) => string): ChecksView | null {
  const stored = records || {};
  const used = new Set<string>();
  const cards: ChecksCard[] = [];
  for (const m of models) {
    // Only downloaded models can be checked; a row not on this PC has nothing to check.
    if (m.installed !== true) {
      continue;
    }
    const key = m.tag.toLowerCase();
    used.add(key);
    cards.push(cardOf(m.tag, m.version || m.tag, stored[key], ref));
  }
  for (const [key, record] of Object.entries(stored)) {
    if (!used.has(key.toLowerCase())) {
      cards.push(cardOf(record.tag || key, record.tag || key, record, ref));
    }
  }
  if (!cards.length) {
    return null;
  }
  // The header's status is the worst card; cards with no record leave it neutral, never a warning.
  return { level: cards.reduce<ChecksLevel>((acc, c) => worse(acc, c.level), "neutral"), cards };
}

/** The tag a click may check: an installed model of the status, or a stored record (case-insensitive). */
export function checkableTag(args: unknown, models: CliModelRow[], records: Record<string, CliInstallCheck> | undefined): string | null {
  const tag = args && typeof args === "object" ? (args as { tag?: unknown }).tag : undefined;
  if (typeof tag !== "string" || !tag || tag.length > 200) {
    return null;
  }
  const lower = tag.toLowerCase();
  // Only what the status lists is run: the tag goes on a command line, so a made-up one is refused.
  const row = models.find((m) => m.installed === true && m.tag.toLowerCase() === lower);
  if (row) {
    return row.tag;
  }
  return records && records[lower] ? records[lower].tag || tag : null;
}

/**
 * Run Check This Model: the click is the go-ahead (owner ruling), so there is no question. The run loads the
 * model, so it carries the owner go-ahead and is never offered again by itself; the result is read from the
 * status afterward, and the card draws it.
 */
export async function runCheckModel(args: unknown, ctx: TabContext, models: CliModelRow[],
  records: Record<string, CliInstallCheck> | undefined): Promise<void> {
  const tag = checkableTag(args, models, records);
  if (!tag) {
    // Nothing the status lists: the redraw is the click's visible outcome.
    ctx.refresh();
    return;
  }
  const version = models.find((m) => m.tag.toLowerCase() === tag.toLowerCase())?.version || tag;
  await ctx.run({ label: ctx.t("Checking {version}", { version }), script: "translate",
    args: ["engines", "check-model", tag, "--format", "jsonl"], ownerGo: true, repeat: "never", log: "always" });
  // The check writes the record the status carries, so the status is read again.
  ctx.requestCheck("engines", "model check");
  ctx.refresh();
}
