/*
 * Setup > Compare Models, the "Try a Model" card (UI plan 4.8, work item 16): every trial of one model lives here.
 *
 *   - "Try {version} on 20 Texts": `engines trial --new TAG --size 20`, moved from Setup > Engine. It runs the model
 *     against the current default on the tool's own sample and saves nothing to any project. Its result is kept by
 *     the tool (engine status `trials`), so Engine's upgrade card reads the same result.
 *   - "Try on This Project's Texts": `run <project> --preview --limit N --model TAG`. Owner ruling (plan section 10):
 *     preview only. The translations are shown and nothing is written to the project until "Use These {n}
 *     Translations", which runs `run <project> --accept-preview ID` (a backup is kept) and offers the shared Undo
 *     (screens/undo.ts) in this card. The old small batch, which wrote the first texts at once, is gone.
 *   - "Use {model} as Default": the Engine tab's one-click `engines make-default` for the model tried.
 *
 * Both model runs keep the existing gate: an inline question, and only its click starts the process with the
 * owner go-ahead for that one run. Accepting writes the project, so it needs the project's approval, and runs on
 * its click because it keeps a backup and offers Undo (owner ruling 6b: reversible actions run on their click).
 *
 * No vscode import.
 */
import { EnginesData } from "../../checks/kinds/engines";
import { CheckResult } from "../../checks/types";
import { approvalName, approvalRefusal, approvalState } from "../approval";
import { ollamaBlocked } from "../ollamaStart";
import { isLlamaTag, llamaUseArgs } from "./enginesLlamacpp";
import { modelName } from "../../checks/kinds/bench";
import { TabContext } from "../tab";
import { UndoLine, backupRunOf, clearUndo, offerUndo, undoLine } from "../undo";

/** The card id: its anchor, its run slot and its Undo line. */
export const TRIAL_CARD = "trial";
/** Texts the tool's own sample trial sends (the trial size Engine always used). */
export const TRIAL_SIZE = 20;
/** How many of the project's texts a preview may take; the first is the default. */
export const PREVIEW_SIZES = [20, 10, 50] as const;

/** The card's own line: a key of benchmark.en.json; `fix` names the place whose button clears it. */
export interface TrialNote {
  level: "ok" | "neutral" | "attention" | "problem";
  key: string;
  params?: Record<string, string | number>;
  /** "engines" or "languages": the line's button opens that tab, where the fix is. */
  fix?: "engines" | "languages";
}

/** One kept answer of a preview as the card shows it (run-preview.v1 items, only what is drawn). */
export interface PreviewRow {
  locale: string;
  key: string;
  english: string;
  value: string | null;
  held: boolean;
  reason: string | null;
}

/** The last preview of this tab: which project and model, and its rows. */
interface PreviewMemory {
  id: string | null;
  project: string;
  tag: string;
  ok: number;
  held: number;
  stopped: boolean;
  rows: PreviewRow[];
}

interface TrialMemory {
  /** The chosen model; null: the first one listed. */
  trialTag?: string | null;
  trialSize?: number;
  trialPreview?: PreviewMemory | null;
  trialNote?: TrialNote | null;
}

/** What a confirm click carries back (kept in the extension, never sent to the screen). */
export type TrialPending =
  | { kind: "trial"; tag: string }
  | { kind: "trialPreview"; tag: string; size: number; project: string };

/** One model the card offers: installed and able to load on this PC. */
interface TrialModel {
  tag: string;
  version: string;
  isDefault: boolean;
}

const memoryOf = (ctx: TabContext): TrialMemory => ctx.memory as TrialMemory;

/** The newest engine status: this check's data, or the last good one beside a failure. */
function engines(ctx: TabContext): EnginesData | null {
  const result = ctx.check<EnginesData>("engines") as CheckResult<EnginesData> | null;
  return result ? (result.ok ? result.data : result.lastGood?.data || null) : null;
}

/** Installed models that fit, the default first: a model that is not on this PC or too big cannot be tried. */
function models(ctx: TabContext): TrialModel[] {
  const data = engines(ctx);
  const rows = data?.cli?.models || [];
  const llama = data?.llamacpp;
  // The engine's model setting naming the llama.cpp model makes it the default over the model table's.
  const llamaDefault = llama?.in_use === true;
  const list = rows.filter((m) => m.installed === true && !m.too_big)
    .map((m) => ({ tag: m.tag, version: m.version || m.tag, isDefault: !!m.is_default && !llamaDefault }));
  // The llama.cpp model (split across card and memory) once llama.cpp and its files are on this PC.
  if (llama && llama.next === "ready") {
    list.push({ tag: llama.model, version: modelName(llama.model), isDefault: llamaDefault });
  }
  return list.sort((a, b) => Number(b.isDefault) - Number(a.isDefault));
}

/** Too little free memory for the llama.cpp model: the card's line, and which of its two buttons it holds. */
interface TrialMemoryShort {
  model: string;
  /** Needed and free, GB; null when the tool gave no figure, and the line then names none. */
  needGb: number | null;
  freeGb: number | null;
  sample: boolean;
  preview: boolean;
}

/**
 * Fix: Compare Models said a llama.cpp size did not fit the free memory, but this card did not, so the 20-text
 * trial ran the other model first and only then was refused. The same reading (the chosen size's fits_now) now
 * stands here before any click. The sample trial loads both the chosen model and the default; the preview only
 * the chosen one. Unknown memory claims nothing.
 */
function memoryShort(ctx: TabContext, pick: TrialModel | null, def: TrialModel | null): TrialMemoryShort | null {
  const llama = engines(ctx)?.llamacpp;
  const quant = llama?.quants.find((q) => q.chosen);
  if (!llama || !pick || quant?.fits_now !== false) {
    return null;
  }
  const preview = isLlamaTag(pick.tag);
  const sample = preview || (!!def && isLlamaTag(def.tag));
  if (!sample) {
    return null;
  }
  return { model: modelName(llama.model), needGb: quant.need_now_gb ?? null, freeGb: llama.ram?.free_gb ?? null, sample, preview };
}

/** The chosen model: the remembered one while it is still listed, else the first non-default, else the default. */
function chosen(ctx: TabContext, list: TrialModel[]): TrialModel | null {
  const tag = memoryOf(ctx).trialTag?.toLowerCase();
  return list.find((m) => m.tag.toLowerCase() === tag) || list.find((m) => !m.isDefault) || list[0] || null;
}

/** The preview size: the remembered one when it is one of the offered sizes. */
function size(ctx: TabContext): number {
  const n = memoryOf(ctx).trialSize;
  return (PREVIEW_SIZES as readonly number[]).includes(n as number) ? n as number : PREVIEW_SIZES[0];
}

/** The project a preview and its accept name: the registered name, or null with no registered folder open. */
function projectName(ctx: TabContext): string | null {
  return ctx.project ? approvalName(ctx) : null;
}

/** Show one line in the card and redraw. */
function say(ctx: TabContext, note: TrialNote | null): void {
  memoryOf(ctx).trialNote = note;
  ctx.refresh();
}

/** The card as the screen draws it (benchmark.js drawTrial). Tags go to the screen only to come back with a click. */
export function trialView(ctx: TabContext): object {
  const list = models(ctx);
  const pick = chosen(ctx, list);
  const data = engines(ctx);
  const def = list.find((m) => m.isDefault) || null;
  const memory = memoryOf(ctx);
  const trial = pick ? data?.cli?.trials?.[pick.tag] : undefined;
  const project = projectName(ctx);
  // A preview of another project or model is not what the card now shows choices for, so it is not offered.
  const kept = memory.trialPreview && memory.trialPreview.project === project ? memory.trialPreview : null;
  const approval = approvalState(ctx);
  // The forward step once the chosen model has been tried here, by either trial, and is not the default yet.
  const tried = !!pick && !pick.isDefault && (!!(trial?.new && trial.old) || (!!kept && kept.tag === pick.tag));
  return {
    translation: ctx.translation,
    models: list,
    chosen: pick ? pick.tag : null,
    chosenVersion: pick ? pick.version : null,
    defaultVersion: def ? def.version : data?.cli?.default?.row?.version || null,
    // The sample trial compares the chosen model with the default: the default against itself says nothing.
    canTry: !!pick && !pick.isDefault,
    // Short of memory for the llama.cpp model: the card says so with its fixes and holds the buttons that load it.
    memory: memoryShort(ctx, pick, def),
    result: pick && trial?.new && trial.old ? { newPassed: trial.new.passed, oldPassed: trial.old.passed,
      total: trial.new.total, at: trial.ran_at || null } : null,
    useDefault: tried && pick ? { tag: pick.tag, version: pick.version } : null,
    project,
    sizes: PREVIEW_SIZES,
    size: size(ctx),
    preview: kept ? { id: kept.id, version: list.find((m) => m.tag === kept.tag)?.version || kept.tag, ok: kept.ok,
      held: kept.held, stopped: kept.stopped, rows: kept.rows,
      // Accepting writes the project: only offered while the project's changes are allowed (the line says where else).
      canAccept: !!kept.id && kept.ok > 0 && approval === "ok_or_unknown",
      approval: approval === "ok_or_unknown" ? null : { neutral: approval === "read_only", text: approvalRefusalLine(ctx, approval) } } : null,
    note: memory.trialNote || null,
    undo: undoLine(ctx, TRIAL_CARD) as UndoLine | null,
  };
}

/** The approval line of the card: it names Setup > Languages, where the switch is (the card's button opens it). */
function approvalRefusalLine(ctx: TabContext, state: "needed" | "read_only"): string {
  return state === "read_only" ? approvalRefusal(ctx, state)
    : ctx.t("Changes to this project are not approved yet. Allow them on Setup > Languages, then use these translations.");
}

/** The preview document's rows as the card keeps them (untrusted JSON: every field is checked). */
function rowsOf(json: unknown): PreviewRow[] {
  const items = (json as { items?: unknown } | null)?.items;
  if (!Array.isArray(items)) {
    return [];
  }
  return items.filter((r) => r && typeof r === "object" && typeof r.key === "string" && typeof r.locale === "string")
    .map((r) => ({ locale: r.locale, key: r.key, english: typeof r.english === "string" ? r.english : "",
      value: typeof r.value === "string" ? r.value : null, held: r.status !== "ok",
      reason: typeof r.reason === "string" ? r.reason : null }));
}

/** Apply a click of the card; true when the op was the card's (benchmark.ts hands every "trial" op here). */
export async function trialHandle(op: string, args: unknown, ctx: TabContext): Promise<boolean> {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  const memory = memoryOf(ctx);
  const list = models(ctx);
  const pick = chosen(ctx, list);
  switch (op) {
    case "trialModel": {
      // Only a model the card lists; anything else from the screen is ignored and only redrawn.
      const found = list.find((m) => typeof a.tag === "string" && m.tag.toLowerCase() === a.tag.toLowerCase());
      if (found) {
        memory.trialTag = found.tag;
      }
      say(ctx, null);
      return true;
    }
    case "trialSize": {
      const n = Number(a.value);
      if ((PREVIEW_SIZES as readonly number[]).includes(n)) {
        memory.trialSize = n;
      }
      say(ctx, null);
      return true;
    }
    case "trialRun":
      // Translation features are a build flag; nothing here turns them on, so it is information.
      if (!ctx.translation) {
        say(ctx, { level: "neutral", key: "benchmark.note.off" });
        return true;
      }
      if (!pick || pick.isDefault) {
        say(ctx, { level: "neutral", key: "benchmark.trial.note.pick_other" });
        return true;
      }
      // The button is held and the card's memory line already says why; a click that arrives anyway asks nothing.
      if (memoryShort(ctx, pick, list.find((m) => m.isDefault) || null)?.sample) {
        ctx.refresh();
        return true;
      }
      ctx.askConfirm({
        text: ctx.t("Try {version} on {count} texts? This runs the model on this PC; nothing is saved to any project.",
          { version: pick.version, count: TRIAL_SIZE }),
        action: ctx.t("Try {version}", { version: pick.version }),
        data: { kind: "trial", tag: pick.tag } satisfies TrialPending,
      });
      return true;
    case "trialPreview": {
      if (!ctx.translation) {
        say(ctx, { level: "neutral", key: "benchmark.note.off" });
        return true;
      }
      const project = projectName(ctx);
      // No registered project folder is open: the line says where to open one (nothing here can).
      if (!project || !pick) {
        say(ctx, { level: "neutral", key: project ? "benchmark.trial.note.no_model" : "benchmark.trial.note.no_project" });
        return true;
      }
      // Held for memory, as above.
      if (memoryShort(ctx, pick, null)?.preview) {
        ctx.refresh();
        return true;
      }
      const n = size(ctx);
      ctx.askConfirm({
        text: ctx.t("Preview the first {count} texts of this project with {version}? This runs the model on this PC; nothing is written to the project until you use the translations.",
          { count: n, version: pick.version }),
        action: ctx.t("Preview {count} Texts", { count: n }),
        data: { kind: "trialPreview", tag: pick.tag, size: n, project } satisfies TrialPending,
      });
      return true;
    }
    case "trialAccept":
      await accept(ctx, a);
      return true;
    case "trialDefault":
      await useDefault(ctx, list, a);
      return true;
    case "trialEngines":
      // The fix of a line that names Setup > Engine (a model to download there).
      ctx.open?.("engines");
      ctx.refresh();
      return true;
    case "trialLanguages":
      // The fix of the approval line: the "Changes to this project's files" switch is on Setup > Languages.
      ctx.open?.("languages");
      ctx.refresh();
      return true;
    default:
      return false;
  }
}

/**
 * "Use These {n} Translations": writes the kept preview with a backup and offers Undo in this card. One click,
 * no question (owner ruling 6b): the write is reversible. The screen's preview id is untrusted, so only the
 * preview the card shows is accepted.
 */
async function accept(ctx: TabContext, a: Record<string, unknown>): Promise<void> {
  const memory = memoryOf(ctx);
  const kept = memory.trialPreview;
  const project = projectName(ctx);
  if (!kept || !kept.id || kept.project !== project || a.preview !== kept.id) {
    say(ctx, { level: "neutral", key: "benchmark.trial.note.preview_gone" });
    return;
  }
  const approval = approvalState(ctx);
  // The card already shows the approval line with its button; the click only redraws.
  if (approval !== "ok_or_unknown") {
    ctx.refresh();
    return;
  }
  // A new write of the card: the older Undo no longer applies.
  clearUndo(ctx, TRIAL_CARD);
  memory.trialNote = null;
  ctx.refresh();
  const locales = [...new Set(kept.rows.filter((r) => !r.held).map((r) => r.locale))];
  const outcome = await ctx.run({ label: ctx.t("Writing the previewed translations"), script: "translate",
    args: ["run", kept.project, "--accept-preview", kept.id, "--json"], writesProject: true, writesLocales: locales,
    log: "onFailure" });
  if (!outcome.ok) {
    // The run bar in this card says why, with Open Log; the preview stays so the click can be tried again.
    ctx.refresh();
    return;
  }
  // Accepted once: the tool removed its kept copy, so the card drops it too.
  memory.trialPreview = null;
  const doc = outcome.json as { counts?: { written?: unknown; refused?: unknown; stale?: unknown } } | null;
  const written = typeof doc?.counts?.written === "number" ? doc.counts.written : 0;
  const skipped = (typeof doc?.counts?.refused === "number" ? doc.counts.refused : 0)
    + (typeof doc?.counts?.stale === "number" ? doc.counts.stale : 0);
  const run = backupRunOf(outcome.json);
  if (run) {
    // One translation and several are separate sentences, so neither reads "1 translations" (style guide 3.4).
    offerUndo(ctx, TRIAL_CARD, { run, project: kept.project, recheck: ["project", "review"],
      text: written === 1 ? ctx.t("1 translation written into the project. A backup is kept.")
        : ctx.t("{count} translations written into the project. A backup is kept.", { count: written }),
      done: written === 1 ? ctx.t("Undone: the translation is taken out again.")
        : ctx.t("Undone: the {count} translations are taken out again.", { count: written }) });
  }
  // Texts that changed since the preview, or that a check refused, were not written: said with what to do.
  memory.trialNote = skipped ? { level: "attention", key: "benchmark.trial.note.skipped", params: { count: skipped } }
    : run ? null : { level: "neutral", key: "benchmark.trial.note.nothing_written" };
  ctx.requestCheck("project", "preview accepted");
  ctx.requestCheck("review", "preview accepted");
  ctx.refresh();
}

/** "Use {model} as Default": the Engine tab's one-click make-default for the chosen model (no question, owner ruling). */
async function useDefault(ctx: TabContext, list: TrialModel[], a: Record<string, unknown>): Promise<void> {
  const found = list.find((m) => typeof a.tag === "string" && m.tag.toLowerCase() === a.tag.toLowerCase());
  // Only a listed model that is not the default already; anything else only redraws.
  if (!found || found.isDefault) {
    say(ctx, null);
    return;
  }
  memoryOf(ctx).trialNote = null;
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Making {version} the default", { version: found.version }), script: "translate",
    // A llama.cpp model is chosen through the engine's model setting, as its Engine card does.
    args: isLlamaTag(found.tag) ? llamaUseArgs(found.tag) : ["engines", "make-default", found.tag, "--format", "json"], log: "always" });
  ctx.requestCheck("engines", "makeDefault");
  // A failure is already on the run bar in this card; Engine keeps the Undo of a default change.
  say(ctx, outcome.ok ? { level: "ok", key: "benchmark.note.default", params: { model: found.version } } : null);
}

/** The confirm click of the card's two model runs. */
export async function trialConfirm(pending: TrialPending, ctx: TabContext): Promise<void> {
  const memory = memoryOf(ctx);
  const list = models(ctx);
  const model = list.find((m) => m.tag === pending.tag);
  // The model left this PC (or became the default) while the question was open: nothing runs.
  if (!model || (pending.kind === "trial" && model.isDefault) || !ctx.translation) {
    say(ctx, { level: "attention", key: "benchmark.trial.note.changed" });
    return;
  }
  memory.trialNote = null;
  if (pending.kind === "trial") {
    // The tool compares with the model table's default; a llama.cpp default is named, since only this screen knows it.
    const llamaDefault = list.find((m) => m.isDefault && isLlamaTag(m.tag));
    const old = llamaDefault ? ["--old", llamaDefault.tag] : [];
    const outcome = await ctx.run({ label: ctx.t("Trying {version} on {count} texts", { version: model.version, count: TRIAL_SIZE }),
      script: "translate", args: ["engines", "trial", ...old, "--new", model.tag, "--size", String(TRIAL_SIZE), "--format", "json"],
      ownerGo: true, repeat: "confirm", log: "always" });
    // The result is kept by the tool (engine status trials); the engine check reads it for this card and Engine's.
    ctx.requestCheck("engines", "trial");
    const def = engines(ctx)?.cli?.default;
    // The trial compares with the default: a default not on this PC is the cause, and Engine downloads it.
    if (!outcome.ok && def && def.state === "not_installed") {
      say(ctx, { level: "attention", key: "benchmark.trial.note.no_default",
        params: { model: def.row?.version || def.tag }, fix: "engines" });
      return;
    }
    // A stopped Ollama, or any other failure, is said on the run bar in this card alone.
    say(ctx, outcome.ok ? { level: "ok", key: "benchmark.trial.note.tried", params: { model: model.version } } : null);
    return;
  }
  // The project changed while the question was open: the preview would be of another project.
  if (projectName(ctx) !== pending.project) {
    say(ctx, { level: "attention", key: "benchmark.trial.note.changed" });
    return;
  }
  const outcome = await ctx.run({ label: ctx.t("Previewing {count} texts with {version}", { count: pending.size, version: model.version }),
    script: "translate", args: ["run", pending.project, "--preview", "--limit", String(pending.size), "--model", model.tag, "--json"],
    ownerGo: true, repeat: "confirm", log: "always" });
  const doc = outcome.json as { schema?: unknown; preview?: unknown; counts?: { ok?: unknown; held?: unknown }; stopped?: unknown } | null;
  if (doc?.schema === "run-preview.v1") {
    const rows = rowsOf(doc);
    memory.trialPreview = { id: typeof doc.preview === "string" ? doc.preview : null, project: pending.project, tag: model.tag,
      ok: typeof doc.counts?.ok === "number" ? doc.counts.ok : 0, held: typeof doc.counts?.held === "number" ? doc.counts.held : 0,
      stopped: !!doc.stopped, rows };
    // A new preview replaces the tool's older one, so an Undo line of an earlier accept stays valid; only the note goes.
    memory.trialNote = rows.length ? null : { level: "neutral", key: "benchmark.trial.note.nothing_to_preview" };
  } else if (!outcome.ok && !ollamaBlocked(outcome)) {
    // No document: the run bar says why; the card keeps no older preview that could be mistaken for this one.
    memory.trialPreview = null;
  }
  ctx.refresh();
}

/** True for the data of one of this card's questions. */
export function isTrialPending(data: unknown): data is TrialPending {
  const kind = (data as { kind?: unknown } | null)?.kind;
  return kind === "trial" || kind === "trialPreview";
}

/** Another tab handed over a model to try (Engine's upgrade card: `{ trial: tag }`); untrusted, checked at use. */
export function trialFocus(focus: unknown, ctx: TabContext): void {
  const tag = (focus as { trial?: unknown } | null)?.trial;
  if (typeof tag === "string" && tag) {
    memoryOf(ctx).trialTag = tag;
    memoryOf(ctx).trialNote = null;
  }
}
