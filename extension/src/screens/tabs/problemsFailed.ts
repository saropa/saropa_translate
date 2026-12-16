/*
 * Check > Problems, the Failed translations card: the report of failed translations to hand to an AI or a person.
 *
 * Owner (2026-12-13): "I need an easy way (screen/section) that I can use to see reports (automatically created)
 * that I can give to an AI (etc) for manual translation & fixing". The report is made by itself after every project
 * check (check kind "failed", `translate.py failed_report`, docs/contracts/failed-translations.v1.md) and saved in the
 * tool's own data folder, never the project. This card shows it and hands it over:
 *
 *   Copy for AI       the newest report's Markdown page on the clipboard, ready to paste into an AI chat (read only)
 *   Open Report       the page in an editor tab (read only); the past reports open the same way
 *   Paste Fixes       the AI's answer from the clipboard, imported through the same Import Corrections as Export for AI
 *                     (check first, then the write with a backup and Undo; problems.ts importCorrections)
 *   Import Fixes...   the same import from a file the person picks (an AI that edited the JSON report, a translator)
 *
 * The import itself, its refusals and its Undo are Problems' own (problems.ts); this module only builds the card's
 * view, puts the page on the clipboard and turns a pasted answer into a corrections file.
 *
 * No vscode import at load time: the clipboard is reached through `failedHooks`, which the tests replace.
 */
import { t } from "../../errorReport";
import { traced } from "./tabTrap";
import * as fs from "fs";
import { tempDir } from "../../rootProbe";
import * as path from "path";

import { FailedReport } from "../../checks/kinds/failed";
import { TabContext } from "../tab";

/** The card's anchor: its run bar, notices and import lines open here (style guide 7.14). */
export const FAILED_ANCHOR = "failed";
/** Past reports listed under the newest one (each one Open link); older ones stay in the folder. */
export const PAST_SHOWN = 4;

/** What the card shows. */
export interface FailedView {
  /** loading before the first report; failed when the last one could not be made (with the last good one below). */
  state: "loading" | "failed" | "ready";
  /** Failed texts now, in how many languages, how many keep failing, and by source. */
  items: number;
  languages: number;
  repeats: number;
  check: number;
  held: number;
  removed: number;
  /** Sources that could not be read ("held", "removed"), said in the card instead of "none". */
  unread: string[];
  /** The first few failed texts, so the card says what is in the report without opening it. */
  preview: { language: string; key: string; english: string; failedValue: string | null; why: string; repeat: boolean }[];
  /** The newest saved report: its time, size and tokens for Open (Markdown and JSON). Null when none was saved yet. */
  /** The newest report; `mdPath` is its page's full path, shown with Copy Path (owner rule: hand over by path). */
  latest: { at: string; items: number; languages: number; mdRef: string; jsonRef: string; mdPath: string } | null;
  /** True when the newest saved report says what the project shows now (it was made from these failures). */
  current: boolean;
  /** Older saved reports, newest first. */
  past: { at: string; items: number; mdRef: string }[];
  /** The failure line and its log, when the last report could not be made. */
  error: string | null;
  logRef: string | null;
  /** The last Copy or Paste click's own line. */
  note: { tone: "ok" | "warn" | "bad" | "neutral"; text: string } | null;
}

/** The card's memory part: the line of its last own click. */
interface FailedMemory {
  failedNote?: FailedView["note"];
}

/** The clipboard, the file reads and the temp file; tests replace these. */
export const failedHooks = {
  /** Put text on the clipboard (VS Code's own clipboard, loaded on use so the module loads without VS Code). */
  copy: async (text: string): Promise<void> => {
    const vscode = require("vscode");
    await vscode.env.clipboard.writeText(text);
  },
  /** The clipboard's text. */
  paste: async (): Promise<string> => {
    const vscode = require("vscode");
    return String(await vscode.env.clipboard.readText());
  },
  readText: (file: string): string => traced("problems failed read file", t("The file could not be read."), [file], () => fs.readFileSync(file, "utf8")),
  /** A temp corrections file for the import (removed by the import once it ends). */
  writeTemp: (body: string): string => {
    const file = path.join(tempDir(), `saropa-failed-answer-${process.pid}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}.json`);
    traced("problems failed write corrections", t("The corrections file could not be saved."), [file], () => fs.writeFileSync(file, body, "utf8"));
    return file;
  },
};

/** The card's view from the "failed" check: this run's report, else the last good one beside the failure. */
export function failedView(ctx: TabContext): FailedView | null {
  const result = ctx.check<FailedReport>("failed");
  const note = (ctx.memory as FailedMemory).failedNote ?? null;
  const empty: FailedView = { state: "loading", items: 0, languages: 0, repeats: 0, check: 0, held: 0, removed: 0, unread: [],
    preview: [], latest: null, current: false, past: [], error: null, logRef: null, note };
  if (!result) {
    return empty;
  }
  const data = result.ok ? result.data : result.lastGood?.data ?? null;
  const failure = result.ok ? {} : { state: "failed" as const, error: result.error?.line || null,
    logRef: result.error?.log ? ctx.ref(result.error.log) : null };
  if (!data) {
    return { ...empty, state: "failed", ...failure };
  }
  const [newest, ...older] = data.reports;
  return {
    ...empty, state: "ready", ...failure,
    items: data.counts.items, languages: data.counts.languages, repeats: data.counts.repeats,
    check: data.counts.check, held: data.counts.held, removed: data.counts.removed, unread: data.unread.slice(),
    preview: data.preview.map((p) => ({ language: p.language, key: p.key, english: p.english, failedValue: p.failed_value,
      why: p.why, repeat: p.repeat })),
    latest: newest ? { at: newest.generated_at, items: newest.items, languages: newest.languages, mdRef: ctx.ref(newest.md),
      jsonRef: ctx.ref(newest.json), mdPath: newest.md } : null,
    current: !!newest && newest.fingerprint === data.fingerprint,
    past: older.slice(0, PAST_SHOWN).map((r) => ({ at: r.generated_at, items: r.items, mdRef: ctx.ref(r.md) })),
  };
}

/** Set the card's own line and draw it. */
function say(ctx: TabContext, tone: NonNullable<FailedView["note"]>["tone"], text: string): void {
  (ctx.memory as FailedMemory).failedNote = { tone, text };
  ctx.refresh();
}

/** Close the card's own line. */
export function dismissFailed(ctx: TabContext): void {
  (ctx.memory as FailedMemory).failedNote = null;
  ctx.refresh();
}

/** The newest saved report of the "failed" check (this run's or the last good one), or null. */
function newestReport(ctx: TabContext): { md: string; items: number } | null {
  const result = ctx.check<FailedReport>("failed");
  const data = result?.ok ? result.data : result?.lastGood?.data ?? null;
  const newest = data?.reports[0];
  return newest ? { md: newest.md, items: newest.items } : null;
}

/** Copy for AI: the newest report's page on the clipboard, with one line that says what to do next. */
export async function copyFailed(ctx: TabContext): Promise<void> {
  const newest = newestReport(ctx);
  // The button shows only with a report; a check that removed it meanwhile still answers in the card.
  if (!newest) {
    say(ctx, "neutral", ctx.t("No report has been made yet. It is made by itself after the next check."));
    return;
  }
  let text: string;
  try {
    text = failedHooks.readText(newest.md);
  } catch (err) {
    say(ctx, "bad", ctx.t("The report could not be read: {reason} Refresh the screen to make it again.",
      { reason: String((err as Error).message || err) }));
    return;
  }
  try {
    await failedHooks.copy(text);
  } catch (err) {
    say(ctx, "bad", ctx.t("The report could not be put on the clipboard: {reason} Use Open Report and copy it from there.",
      { reason: String((err as Error).message || err) }));
    return;
  }
  say(ctx, "ok", newest.items === 1
    ? ctx.t("Copied the report of 1 failed text. Paste it into an AI chat, copy its answer, then use Paste Fixes.")
    : ctx.t("Copied the report of {count} failed texts. Paste it into an AI chat, copy its answer, then use Paste Fixes.",
      { count: newest.items }));
}

/**
 * The corrections JSON inside a pasted answer: the whole text when it is JSON, else the first JSON block an AI chat
 * wraps it in (```json ... ```), else the text from the first "{" to the last "}". Null when none of these parses to
 * an object with an `overrides` list.
 */
export function answerJson(text: string): string | null {
  const tries: string[] = [text.trim()];
  const fenced = /```(?:json)?\s*\n([\s\S]*?)```/i.exec(text);
  if (fenced) {
    tries.push(fenced[1].trim());
  }
  const first = text.indexOf("{");
  const last = text.lastIndexOf("}");
  if (first >= 0 && last > first) {
    tries.push(text.slice(first, last + 1));
  }
  for (const candidate of tries) {
    try {
      const parsed = JSON.parse(candidate) as { overrides?: unknown } | null;
      if (parsed && typeof parsed === "object" && Array.isArray(parsed.overrides)) {
        return candidate;
      }
    } catch {
      // Not this form: the next one is tried.
    }
  }
  return null;
}

/**
 * Paste Fixes: the AI's answer from the clipboard as a corrections file for the import, or null after saying in the
 * card why there is nothing to import (an empty clipboard, or text that holds no answer in the report's format).
 */
export async function pastedAnswer(ctx: TabContext): Promise<{ path: string; name: string } | null> {
  let text: string;
  try {
    text = await failedHooks.paste();
  } catch (err) {
    say(ctx, "bad", ctx.t("The clipboard could not be read: {reason} Save the answer as a file, then use Import Fixes.",
      { reason: String((err as Error).message || err) }));
    return null;
  }
  if (!text.trim()) {
    say(ctx, "warn", ctx.t("The clipboard is empty. Copy the AI's whole answer, then use Paste Fixes again."));
    return null;
  }
  const json = answerJson(text);
  if (json === null) {
    say(ctx, "warn", ctx.t("The clipboard holds no answer in the report's format. Ask the AI to answer with the JSON block at the end of the report, copy it, then use Paste Fixes again."));
    return null;
  }
  (ctx.memory as FailedMemory).failedNote = null;
  return { path: failedHooks.writeTemp(json), name: ctx.t("the pasted answer") };
}
