/*
 * What Problems' Repairs needed card says about repairs (owner report: "Repair has never seemed to work"):
 *   - how many broken texts a fixed rule can fix now, how many carry a suggestion a person must read, and how many
 *     only a new translation can fix, counted from the repair preview itself (never total minus fixed);
 *   - which translated texts the app's own copy of the translation files does not hold yet, with Run Update. Repair
 *     and translation runs write the translation files only; the app's copy changes when the project's step runs.
 *
 * Fix (owner report, contacts: 125 repair fixes never reached assets/l10n): the app files used to be judged by time,
 * "has the step run since the last recorded write". That guess was wrong both ways: a resumed retranslation wrote
 * after its recorded pause, and a run that failed before writing still raised the warning. The tool now compares the
 * content (check kind app_files, `after_run <folder> app-files`): the warning shows exactly when, and as long as,
 * texts differ. A project with no known copy gets neutral information only, never a warning built on a guess.
 *
 * No vscode import.
 */
import * as path from "path";

import { AfterRunData } from "../checks/kinds/afterRun";
import { AfterRunStep, AppFiles, AppFilesText, RepairPreview } from "../checks/types";
import { fixedFromRows } from "./duplicates";
import { skipped } from "./steps";
import { languageName, partCtx } from "./tabs/overview";
import { confirmAfterRun, stepNote } from "./tabs/afterRunSteps";
import { RunOutcome } from "./runService";
import { TabContext, TabRunRequest } from "./tab";

/** The card these lines are drawn in, so the run bar, question and result of Run Update open there too. */
export const REPAIR_CARD = "card:repairs";
/** The one-click key prefix of Run Update (a step that can be undone runs on its one click). */
export const APP_UPDATE_KEY_PREFIX = "appUpdate:";

/** The three counts of one language, in broken texts. */
export interface RepairSplit {
  /** A rule can fix these on one click. */
  fix: number;
  /** A rule suggests a text a person must read first (Accept on its row). */
  check: number;
  /** No rule can fix these: only a new translation (or a hand edit). Null: the tool could not list them. */
  retranslate: number | null;
}

/**
 * Count the preview's broken texts per language. A text with two problems is one text. A text with an offered fix is
 * counted as fixable even when another of its problem rows was skipped: a repair is offered only when the whole text
 * passes the checks after it.
 *
 * When the preview carries `retranslate` (the Retranslate run's own plan), that list is the retranslate group: the
 * count used to come from the skipped rows, which included held and accepted texts the run skips and left out
 * suggestion texts the run sends, so the number on the card and the texts the run sent disagreed. Order then is safe
 * fix, the run's list, and last the suggestions the run does not send.
 *
 * When the tool says it could not list the run's texts (`retranslate_error`), the retranslate group is null ("not
 * counted yet"). Fix: it fell back to the skipped rows, showing the very number the run's list had replaced.
 */
export function splitCounts(preview: Pick<RepairPreview, "repairs" | "skipped" | "retranslate" | "retranslate_error">):
  Record<string, RepairSplit> {
  // One text in one language; the file is part of it when the row names one (an older tool's skipped rows do not).
  const loose = (r: { key?: string; locale?: string }) => `${r.locale}\u001f${r.key}`;
  const full = (r: { resource?: string; key?: string; locale?: string }) => `${r.resource ?? ""}\u001f${loose(r)}`;
  const out: Record<string, RepairSplit> = {};
  const seen = new Set<string>();
  const offered = new Set<string>();
  const count = (locale: string, id: string, group: keyof RepairSplit) => {
    // Each text is counted once, in the first group that claims it.
    if (seen.has(id)) {
      return;
    }
    seen.add(id);
    const split = (out[locale] ??= { fix: 0, check: 0, retranslate: 0 });
    split[group] = (split[group] ?? 0) + 1;
  };
  // A tool that lists the run's texts: count from that list, so the card says exactly what Retranslate sends.
  if (Array.isArray(preview.retranslate)) {
    for (const r of preview.repairs.filter((x) => !x.needs_review)) {
      count(r.locale, full(r), "fix");
    }
    for (const r of preview.retranslate) {
      count(r.locale, full(r), "retranslate");
    }
    // A suggestion whose text the run does not send stays a text a person checks.
    for (const r of preview.repairs.filter((x) => !!x.needs_review)) {
      count(r.locale, full(r), "check");
    }
    return out;
  }
  // Safe fixes first, so a text with both a safe fix and a suggestion counts as fixable.
  for (const group of ["fix", "check"] as const) {
    for (const r of preview.repairs.filter((x) => !!x.needs_review === (group === "check"))) {
      offered.add(full(r)).add(loose(r));
      count(r.locale, full(r), group);
    }
  }
  for (const s of preview.skipped || []) {
    // A row that names no text (a selected id that matched nothing) is not a broken text.
    if (!s.key || !s.locale || offered.has(s.resource ? full(s) : loose(s))) {
      continue;
    }
    count(s.locale, full(s), "retranslate");
  }
  // The run's list could not be made: every language with a broken text keeps its entry, with that group unknown.
  if (preview.retranslate_error) {
    for (const split of Object.values(out)) {
      split.retranslate = null;
    }
  }
  return out;
}

/** The kept key of one project's last repair write (one per folder, case-folded as Windows spells paths). */
function wroteKey(folder: string): string {
  return `repair.wrote:${folder.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase()}`;
}

/** Read a kept value; a host without the store keeps it for this window only. */
function readKept(ctx: TabContext, key: string): unknown {
  return ctx.kept ? ctx.kept.get(key) : ctx.memory[key];
}

/** Write (or, with undefined, remove) a kept value. */
function writeKept(ctx: TabContext, key: string, value: unknown): void {
  if (ctx.kept) {
    ctx.kept.set(key, value);
  } else {
    ctx.memory[key] = value;
  }
}

/**
 * A repair wrote translation files at `at` (the run's own end, so a step that starts right after it counts as run
 * since). Kept across restarts: the app stays out of date until the step runs, however long that takes.
 */
export function recordRepairWrite(ctx: TabContext, at?: string): void {
  const folder = ctx.project?.folder;
  if (folder) {
    writeKept(ctx, wroteKey(folder), at || new Date().toISOString());
  }
}

/** The ends of a start that never ran a child, so no file can have changed. */
const NEVER_STARTED: ReadonlySet<string> = new Set(["busy", "no_tool", "disabled", "spawn"]);

/**
 * True when a writing run started, so it may have changed files even when it gave no count: stopped, paused, timed
 * out or failed part-way. A step skipped after Stop and a refused start never ran.
 */
export function mayHaveWritten(outcome: RunOutcome): boolean {
  return !skipped(outcome) && !NEVER_STARTED.has(outcome.reason);
}

/**
 * True when a `repair --apply` run may have changed files. Its answer decides when there is one (texts written, or
 * duplicate texts removed first); without an answer, any run that started counts.
 */
export function applyMayHaveWritten(outcome: RunOutcome): boolean {
  const doc = outcome.json as { written?: unknown; duplicates_fixed?: unknown } | null;
  if (Array.isArray(doc?.written)) {
    return doc!.written.length > 0 || fixedFromRows(doc!.duplicates_fixed).length > 0;
  }
  return mayHaveWritten(outcome);
}

/** When a repair last wrote this project's files, or null when this PC saw none. */
export function repairWroteAt(ctx: TabContext): string | null {
  const folder = ctx.project?.folder;
  const value = folder ? readKept(ctx, wroteKey(folder)) : null;
  return typeof value === "string" ? value : null;
}

/** One language whose translated texts the app's copy does not hold yet: the first texts, and the rest as a count. */
export interface AppLanguage {
  locale: string;
  name: string;
  pending: number;
  /** The app has no file for this language yet. */
  appMissing: boolean;
  texts: AppFilesText[];
  more: number;
}

/** Something that could not be compared: one language's file, or a whole set of translation files. */
export interface AppUnreadable {
  /** The language's name, or the set's name when the whole set could not be compared. */
  name: string;
  /** The file to correct, as the project names it, or null when the tool could not name one. */
  file: string | null;
  /** Opens that file. */
  ref: string | null;
}

/** The texts not in the app's files yet, over every set of translation files with a known copy. */
export interface AppTexts {
  pending: number;
  /** The app copy's folders, as the project names them ("assets/l10n"). */
  folders: string[];
  languages: AppLanguage[];
  /** What was left out of the count because a file could not be read. */
  unreadable?: AppUnreadable[];
}

/** Whether the app's files hold the translations, and what clears that. */
export type AppUpdate =
  /** Texts differ and a step updates the app. `token`: its one click; null when it asks first or may not run yet. */
  | { state: "needed"; step: string; allowed: boolean; token: string | null; texts: AppTexts }
  /** Texts differ and the project has no step that runs after translations are written: Open Languages adds one. */
  | { state: "no_step"; texts: AppTexts }
  /** Every compared text is in the app's files, but a file could not be read: its fix is correcting that file. */
  | { state: "unreadable"; texts: AppTexts }
  /** After a repair wrote, the tool found no copy of the translation files: the app reads them as they are. */
  | { state: "no_copy" }
  /** The comparison or the step list is not read yet, or could not be read (with the texts when those are known). */
  | { state: "unknown"; failed: boolean; texts?: AppTexts };

/** The outcome of the last Run Update click. */
export interface UpdateResult {
  level: "ok" | "attention" | "problem" | "neutral";
  line: string;
  logRef?: string;
}

/** What the card draws about the app's files. */
export interface AppUpdateView {
  update: AppUpdate | null;
  result: UpdateResult | null;
}

/** What Run Update's click (or its question) carries back. */
export interface AppUpdateConfirm {
  kind: "appUpdate";
  name: string;
  /** The command as shown, so a step changed since then is not run. */
  command: string;
}

/** The step list (this read's, or the last good one beside a failure), or null. */
function stepsData(ctx: TabContext): AfterRunData | null {
  const result = ctx.check<AfterRunData>("after_run");
  return (result?.ok ? result.data : result?.lastGood?.data) ?? null;
}

/** The content comparison (this read's, or the last good one beside a failure), or null. */
function filesData(ctx: TabContext): AppFiles | null {
  const result = ctx.check<AppFiles>("app_files");
  return (result?.ok ? result.data : result?.lastGood?.data) ?? null;
}

/** The data of a step's Run Update click. */
function updateData(step: AfterRunStep): AppUpdateConfirm {
  return { kind: "appUpdate", name: step.name, command: step.command };
}

/**
 * The texts not in the app's files yet, or null when no set has a known copy (the comparison then says nothing about
 * the app). Languages are merged across sets and listed with the most texts first.
 */
export function appTexts(ctx: TabContext, files: AppFiles | null): AppTexts | null {
  const linked = files && !files.error ? files.links.filter((l) => !!l.app) : [];
  if (!linked.length) {
    return null;
  }
  const byLocale = new Map<string, AppLanguage>();
  const unreadable: AppUnreadable[] = [];
  // One thing left out of the count, with the file to open when the tool named one.
  const leftOut = (name: string, file: string | null | undefined) => unreadable.push({ name, file: file || null,
    ref: file && ctx.project ? ctx.ref(path.join(ctx.project.folder, file)) : null });
  for (const link of linked) {
    if (link.error) {
      leftOut(link.resource, link.error.file);
    }
    for (const l of link.languages) {
      // Fix: a language whose file could not be read came with no count and was dropped here, so the card said
      // nothing and the app looked up to date. It is carried with the file to correct.
      if (l.unreadable) {
        leftOut(languageName(ctx, l.locale), l.file);
      }
      if (!l.pending) {
        continue;
      }
      const row = byLocale.get(l.locale) ?? { locale: l.locale, name: languageName(ctx, l.locale), pending: 0, appMissing: false,
        texts: [], more: 0 };
      row.pending += l.pending;
      row.appMissing = row.appMissing || l.app_missing;
      row.texts.push(...l.texts);
      row.more += l.more;
      byLocale.set(l.locale, row);
    }
  }
  const languages = [...byLocale.values()].sort((a, b) => b.pending - a.pending || a.name.localeCompare(b.name));
  // The folder of each copy, as the project spells it (the file name part is the same in every language).
  const folders = [...new Set(linked.map((l) => l.app!.replace(/\\/g, "/").split("/").slice(0, -1).join("/") || "."))];
  return { pending: languages.reduce((n, l) => n + l.pending, 0), folders, languages,
    ...(unreadable.length ? { unreadable } : {}) };
}

/**
 * Where the app's files stand; null when there is nothing to say: every file was read and the content matches, or no
 * copy is known and no repair wrote. The decision is the content comparison's whenever a copy is known, never a recorded time.
 */
function appUpdate(ctx: TabContext): AppUpdate | null {
  const files = filesData(ctx);
  const texts = appTexts(ctx, files);
  if (texts) {
    // Every translated text is in the app's files: no warning, whatever ran or was recorded when. A file that could
    // not be read was not compared, so that is still said.
    if (!texts.pending) {
      return texts.unreadable ? { state: "unreadable", texts } : null;
    }
    const data = stepsData(ctx);
    // The step list is not read yet, or names its own problem: the texts are shown, the fix waits for the list.
    if (!data || data.list.error) {
      const result = ctx.check<AfterRunData>("after_run");
      return { state: "unknown", failed: !!result && (!result.ok || !!data?.list.error), texts };
    }
    // Only the steps meant to follow written translations update the app; checks and manual tools do not. The first
    // in list order is the one that updates the app's files (a later one, such as an upload, reads what it wrote).
    // A before-commit step also follows written translations (the cleanup that builds the app's files), so it counts.
    const step = data.list.steps.find((s) => ["after", "before_commit"].includes(s.when ?? "after"));
    if (!step) {
      return { state: "no_step", texts };
    }
    const allowed = step.enabled && !step.changed;
    // A step that can be undone runs on one click; one that cannot asks first with its note.
    const token = allowed && !step.irreversible && ctx.oneClick
      ? ctx.oneClick(APP_UPDATE_KEY_PREFIX + step.name, updateData(step)) : null;
    return { state: "needed", step: step.name, allowed, token, texts };
  }
  // No known copy: only a repair that wrote earns a line, and that line is neutral information, not a warning.
  if (!repairWroteAt(ctx)) {
    return null;
  }
  if (!files) {
    const result = ctx.check<AppFiles>("app_files");
    return { state: "unknown", failed: !!result && !result.ok };
  }
  // Fix: an answer that carries a problem has no links, so it read as "no copy found", and closing that note forgot
  // the repair's write. Nothing was compared: it is unknown.
  if (files.error) {
    return { state: "unknown", failed: true };
  }
  return { state: "no_copy" };
}

/** The app-files part of the Repairs needed card. */
export function appUpdateView(ctx: TabContext): AppUpdateView {
  return { update: appUpdate(ctx), result: (ctx.memory["appUpdate.result"] as UpdateResult | undefined) ?? null };
}

/** The pending step as the list has it now, or null. */
function pendingStep(ctx: TabContext): AfterRunStep | null {
  const update = appUpdate(ctx);
  return update?.state === "needed" ? stepsData(ctx)?.list.steps.find((s) => s.name === update.step) ?? null : null;
}

/** Run Update on a step that asks first (it cannot be undone, or the host issues no one-click token). */
export function askAppUpdate(ctx: TabContext): void {
  const step = pendingStep(ctx);
  // A stale click (the step ran or changed since the card was drawn) only redraws.
  if (!step) {
    ctx.refresh();
    return;
  }
  ctx.askConfirm({ text: step.irreversible ? ctx.t("{note} Run {step} now?", { note: step.note || "", step: step.name }).trim()
    : ctx.t("Run {step} now? It runs: {command}", { step: step.name, command: step.command }),
  // Owner ruling: the Update click is the go-ahead for a step that can be undone; an irreversible one keeps its question.
  action: ctx.t("Run Update"), data: updateData(step), anchor: REPAIR_CARD, direct: !step.irreversible });
}

/** Close the card's app-files lines: the result, and the plain note of a project with no update step. */
export function dismissAppUpdate(ctx: TabContext): void {
  ctx.memory["appUpdate.result"] = undefined;
  // Only the neutral "no copy" note is closed for good. Texts that differ stay a warning until the app's files hold
  // them. Fix: closing a result while the step list was unread ("unknown") also forgot the write.
  if (appUpdate(ctx)?.state === "no_copy") {
    const folder = ctx.project?.folder;
    if (folder) {
      writeKept(ctx, wroteKey(folder), undefined);
    }
  }
  ctx.refresh();
}

/**
 * The owner's click on Run Update: the step runs through the same code as Run Now on Setup > Languages (which refuses
 * anything but a real click and a step as it was shown), and its outcome stays in the card with that run's log.
 */
export async function runAppUpdate(data: AppUpdateConfirm, ctx: TabContext): Promise<void> {
  ctx.memory["appUpdate.result"] = undefined;
  const inner = partCtx(ctx, "appUpdate");
  let ended: RunOutcome | null = null;
  // The run is marked as a project step: it must not set off the automatic steps or commit that follow translation
  // writes from this tab, or one click would run the project's steps twice.
  Object.defineProperty(inner, "run", { value: async (request: TabRunRequest) => {
    ended = await ctx.run({ ...request, projectStep: true, anchor: REPAIR_CARD });
    return ended;
  } });
  await confirmAfterRun({ kind: "afterRun", action: "run", name: data.name, command: data.command }, inner);
  const note = stepNote(inner, data.name);
  const out = ended as RunOutcome | null;
  const log = out?.log ? { logRef: ctx.ref(out.log) } : {};
  let result: UpdateResult | null = null;
  if (out?.reason === "cancel") {
    result = { level: "neutral", line: ctx.t("The update was stopped before it finished."), ...log };
  } else if (note) {
    result = { level: note.level, line: `${data.name}: ${note.line}`, ...(note.logRef ? { logRef: note.logRef } : log) };
  }
  ctx.memory["appUpdate.result"] = result ?? undefined;
  // The comparison is read again at once, so the count drops to what is still missing (a saved file also reruns it).
  ctx.requestCheck("app_files", "app files updated");
  ctx.refresh();
}
