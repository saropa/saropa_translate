/*
 * Translate > Status, the file of every open text: one click writes it, an AI fills it in, one click imports it.
 *
 * Owner report (2027-01-02): "There is no way to get an ai handover of all open keys to manually extract and then
 * import to close gaps." The tool writes every text the project counts as left into one file
 * (`failed_report --export`, docs/contracts/open-texts.v1.md) in its own data folder, never the project. The screen
 * shows the whole path, so an AI is handed the path and not a clipboard of thousands of texts. It writes its answers
 * into the same file, and Import Filled File reads that path back through Import Corrections: every answer passes the
 * checks a run's answer passes, a backup is kept, and Undo takes the import back.
 *
 * No vscode import: tested without VS Code.
 */
import * as fs from "fs";
import * as path from "path";

import { reportError, t as plainT } from "../../errorReport";
import { approvalState } from "../approval";
import { RunOutcome } from "../runService";
import { stepped } from "../steps";
import { TabContext } from "../tab";
import { offerUndo } from "../undo";
import { importArgs, newImportRunId } from "./reviewModel";

/** The Undo card of an import made here; statusFinish.ts draws it with Finish's own. */
export const OPEN_TEXTS_CARD = "openTexts";
/** Left-out answers listed in the row; the run's log has every one. */
const REFUSED_SHOWN = 20;

/** An export as the row names it. */
interface Exported {
  path: string;
  /** The language it is for, or null for every language. */
  locale: string | null;
}

/** The last click's outcome in this row. */
interface Note {
  tone: "ok" | "bad" | "neutral";
  text: string;
  log?: string | null;
  /** Answers the import left out, with the tool's reason. */
  refused?: { label: string; reason: string }[];
}

/** The ctx.memory part of this module. */
interface Memory {
  openTexts?: { busy?: "export" | "import" | null; note?: Note | null;
    /** The newest file per scope ("" is every language); null when the folder was read and holds none. */
    files?: Record<string, Exported | null> };
}

/** What the row draws. */
export interface OpenTextsView {
  busy: "export" | "import" | null;
  /** Texts the file would list: what is left, less what the spelling rules write. Null while not counted. */
  count: number | null;
  /** The newest file: its full path (handed over by path) and a token for Open File. */
  file: { path: string; ref: string } | null;
  note: { tone: Note["tone"]; text: string; logRef: string | null; refused: { label: string; reason: string }[]; more: number } | null;
}

/** This tab's part of the memory. */
function memory(ctx: TabContext): NonNullable<Memory["openTexts"]> {
  return ((ctx.memory as Memory).openTexts ??= {});
}

/** The folder of a project's exports, or null when the host gives no data folder. */
function folderOf(ctx: TabContext, name: string): string | null {
  const data = ctx.logPlaces?.().data;
  // A registered name is one folder name; anything that could leave the folder is not looked up.
  return data && name && path.basename(name) === name && name !== ".." ? path.join(data, "open_texts", name) : null;
}

/**
 * The newest export of this scope: the one made here, else the newest in the tool's folder, looked up once. So the
 * path and its import are still there when the AI is done days later, in a window that was reloaded since.
 */
function newest(ctx: TabContext, name: string, locale: string | null): Exported | null {
  const files = (memory(ctx).files ??= {});
  const scope = locale ?? "";
  if (files[scope] === undefined) {
    const folder = folderOf(ctx, name);
    const prefix = `open-texts-${locale ?? "all"}-`;
    let found: string | null = null;
    try {
      // The stamp in the name sorts by time; the digit after the prefix keeps "pt" from reading "pt-BR"'s files.
      found = folder && fs.existsSync(folder)
        ? fs.readdirSync(folder).filter((f) => f.startsWith(prefix) && /^\d.*\.json$/.test(f.slice(prefix.length))).sort().pop() ?? null : null;
    } catch (err) {
      reportError("open texts list", err, { what: plainT("The earlier files for an AI could not be listed."), quiet: true });
    }
    files[scope] = found ? { path: path.join(folder!, found), locale } : null;
  }
  return files[scope];
}

/** The view of one scope: every language, or the one another screen asked for. */
export function openTextsView(ctx: TabContext, name: string, locale: string | null, count: number | null): OpenTextsView {
  const mem = memory(ctx);
  const file = newest(ctx, name, locale);
  const refused = mem.note?.refused ?? [];
  return {
    busy: mem.busy ?? null, count, file: file ? { path: file.path, ref: ctx.ref(file.path) } : null,
    note: mem.note ? { tone: mem.note.tone, text: mem.note.text, logRef: mem.note.log ? ctx.ref(mem.note.log) : null,
      refused: refused.slice(0, REFUSED_SHOWN), more: Math.max(0, refused.length - REFUSED_SHOWN) } : null,
  };
}

/** Say the outcome of a click in the row. */
function say(ctx: TabContext, note: Note): void {
  memory(ctx).note = note;
  ctx.refresh();
}

/** Write the file of every open text, of one language or of all. Reads the project and writes nothing into it. */
export async function exportOpenTexts(ctx: TabContext, name: string, locale: string | null): Promise<void> {
  const mem = memory(ctx);
  // A second click while one is under way only redraws.
  if (mem.busy || !ctx.project) {
    ctx.refresh();
    return;
  }
  mem.busy = "export";
  mem.note = null;
  ctx.refresh();
  let outcome: RunOutcome;
  try {
    outcome = await ctx.run({
      label: ctx.t("Writing every open text to a file"), script: "translate",
      args: ["failed_report", name, "--export", ...(locale ? ["--locale", locale] : []), "--json"], log: "onFailure", resultInTab: true
    });
  } finally {
    mem.busy = null;
  }
  const doc = outcome.json as { schema?: string; file?: string | null; listed?: number; by_rules?: number } | null;
  if (!outcome.ok || doc?.schema !== "open-texts-export.v1") {
    say(ctx, { tone: "bad", log: outcome.log,
      text: ctx.t("The file was not written. {why} Press the button again.", { why: outcome.message || outcome.summary }) });
    return;
  }
  if (!doc.file) {
    say(ctx, { tone: "neutral", text: doc.by_rules
      ? ctx.t("No file was needed: only regional English is left, and Translate writes it.")
      : ctx.t("No file was needed: nothing is left.") });
    return;
  }
  (mem.files ??= {})[locale ?? ""] = { path: doc.file, locale };
  say(ctx, { tone: "ok", text: doc.listed === 1 ? ctx.t("The file lists 1 text.")
    : ctx.t("The file lists {count} texts.", { count: (doc.listed ?? 0).toLocaleString("en-US") }) });
}

/** Import a filled file: the newest export of this scope, or one the person picks (`pick`). */
export async function importOpenTexts(ctx: TabContext, name: string, locale: string | null, pick: boolean): Promise<void> {
  // The import and the checks after it are one action.
  ctx = stepped(ctx);
  const mem = memory(ctx);
  if (mem.busy || !ctx.project) {
    ctx.refresh();
    return;
  }
  // The row shows Allow Changes beside this line.
  if (approvalState(ctx) === "needed") {
    say(ctx, { tone: "neutral", text: ctx.t("Importing needs permission to change this project. Press Allow Changes, then import the file again.") });
    return;
  }
  const known = pick ? null : newest(ctx, name, locale)?.path ?? null;
  const file = known ?? await ctx.pickFile?.({ title: ctx.t("Choose the file the AI filled in"), action: ctx.t("Import This File"),
    filters: { JSON: ["json"] }, folder: folderOf(ctx, name) ?? undefined }) ?? null;
  // Closing the picker is an answer: nothing was asked for.
  if (!file) {
    ctx.refresh();
    return;
  }
  mem.busy = "import";
  mem.note = null;
  ctx.refresh();
  const runId = newImportRunId();
  let outcome: RunOutcome;
  try {
    outcome = await ctx.run({
      label: ctx.t("Importing the filled file"), script: "translate", args: importArgs(name, file, false, "ai", false, runId),
      log: "always", resultInTab: true, writesProject: true, writesLocales: "all"
    });
  } finally {
    mem.busy = null;
  }
  const doc = outcome.json as { schema?: string; counts?: { apply?: number }; unanswered?: number; error?: string;
    problems?: { locale?: string; key?: string; reason?: string }[] } | null;
  const written = doc?.schema === "import.v1" ? doc.counts?.apply ?? 0 : 0;
  // A stopped or interrupted import can have written texts before it ended: its Undo is offered too.
  if (written || (!outcome.ok && doc?.schema !== "import.v1" && outcome.reason === "cancel")) {
    offerUndo(ctx, OPEN_TEXTS_CARD, {
      run: runId, project: name, text: ctx.t("The filled file was imported. A backup is kept."),
      done: ctx.t("Undone: the imported texts are taken out."), recheck: ["project", "status"], locales: "all"
    });
  }
  // The counts on every screen follow from the check, so they change with the import.
  ctx.requestCheck("project", "open texts import");
  ctx.requestCheck("status", "open texts import");
  if (doc?.schema !== "import.v1" || doc.error) {
    say(ctx, { tone: "bad", log: outcome.log,
      text: ctx.t("The file was not imported to the end. {why} Import it again.", { why: doc?.error || outcome.message || outcome.summary }) });
    return;
  }
  const number = (n: number): string => n.toLocaleString("en-US");
  const refused = (doc.problems ?? []).map((p) => ({ label: `${p.locale ?? ""} · ${p.key ?? ""}`, reason: p.reason ?? "" }));
  const open = doc.unanswered ?? 0;
  const text = !written && !refused.length && open
    ? ctx.t("Nothing was imported: no text in the file has an answer yet. The AI writes each answer into new_value.")
    : ctx.t("Imported: {written}. Left out by the checks: {refused}. Not answered in the file: {open}.",
      { written: number(written), refused: number(refused.length), open: number(open) });
  say(ctx, { tone: written ? "ok" : "neutral", text, log: outcome.log, refused });
}
