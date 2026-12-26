/*
 * This PC > Models, the two comparisons that are not the sample-text benchmark:
 *
 *   - "This project's texts" (the Compare Models button): `run <project> --preview --model TAG` once per ticked
 *     model, with `--limit 20 --locale X` for one language or `--per-language 5` for all of them. Owner ruling (UI plan section 10): preview only. Each model's translations are shown and nothing is
 *     written to the project until its "Use These {n} Translations", which runs `run <project> --accept-preview ID`
 *     (a backup is kept) and offers the shared Undo (screens/undo.ts) under that model's result. The tool keeps one
 *     preview per model, so every result stays usable.
 *   - "Compare with {model in use}", under Compare Models: `engines trial --new TAG --size N [--locale L ...]`, one
 *     model against the one in use on the tool's own sample, saving nothing to any project. Its result is kept by the
 *     tool (engine status `trials`), so the upgrade card reads the same result, and that card's step shows this one
 *     with the model chosen.
 *
 * Both model runs keep the existing gate: an inline question, and only its click starts the process with the owner
 * go-ahead. Accepting writes the project, so it needs the project's approval, and runs on its click because it keeps
 * a backup and offers Undo (owner ruling 6b: reversible actions run on their click).
 *
 * No vscode import.
 */
import { atSection } from "../../pathLinks";
import { MODELS, modelName } from "../../checks/kinds/bench";
import { ProjectCheck } from "../../checks/types";
import { approvalName, approvalRefusal, approvalState } from "../approval";
import { ollamaBlocked } from "../ollamaStart";
import { plan, stepped } from "../steps";
import { TabContext } from "../tab";
import { UndoLine, backupRunOf, clearUndo, offerUndo, offeredRun, undoKey, undoLine } from "../undo";
import { enginesData, factsNow, say, usable } from "./benchmarkModels";
import { isLlamaTag } from "./enginesLlamacpp";
import { offloadTags } from "./enginesSettings";

/** The card of "Compare with": its question, run bar and note open there. */
export const QUICK_CARD = "quick";
/** The card of one model's project result: its run bar, note and Undo open there. */
export const resultCard = (id: string): string => `trial-${id}`;
/** Sample texts on offer for "Compare with" (the tool's `engines trial --size` choices); the first is the default. */
export const TRIAL_SIZES = [20, 50, 100] as const;
/** How many of the project's texts each ticked model translates in one language. */
export const PREVIEW_SIZE = 20;
/** How many texts of each language it translates when all are picked (the same default as Try). */
export const PREVIEW_PER_LANGUAGE = 5;
/** The picker's value for every language of the project. */
export const ALL_LANGUAGES = "all";

/** One kept answer of a preview as the screen shows it (run-preview.v1 items, only what is drawn). */
export interface PreviewRow {
  locale: string;
  key: string;
  english: string;
  value: string | null;
  held: boolean;
}

/** One model's preview of this project. */
export interface PreviewMemory {
  /** The contestant id of the model, which names its card. */
  model: string;
  name: string;
  tag: string;
  project: string;
  /** The tool's preview id; null when nothing passed, or once its translations were used. */
  id: string | null;
  ok: number;
  held: number;
  stopped: boolean;
  rows: PreviewRow[];
  /** True once its translations were written: the block then holds only the Undo line. */
  used: boolean;
  /** Set when the model answered nothing and a later model's run took over the run bar: why, and the log. */
  failed?: { reason: string; log: string | null };
}

interface TrialMemory {
  /** The model chosen for "Compare with"; null: the first one that is not in use. */
  trialTag?: string | null;
  /** Sample texts chosen for it; absent is the default. */
  trialSize?: number;
  /** Languages ticked for it; absent is the tool's standard ones. */
  trialLocales?: string[];
  previews?: PreviewMemory[];
}

/** One model of a project comparison. */
export interface ComparedModel {
  id: string;
  name: string;
  tag: string;
}

/** What a confirm click carries back (kept in the extension, never sent to the screen). */
export type TrialPending =
  | { kind: "trial"; tag: string; size: number; locales: string[] | null }
  | { kind: "trialPreview"; models: ComparedModel[]; project: string; locale: string | null };

const memoryOf = (ctx: TabContext): TrialMemory => ctx.memory as TrialMemory;

/** The project a preview and its accept name: the registered name, or null with no registered folder open. */
export function projectName(ctx: TabContext): string | null {
  return ctx.project ? approvalName(ctx) : null;
}

/** The open project's languages, or none before its check answered. */
export function projectLanguages(ctx: TabContext): { locale: string; name: string }[] {
  const result = ctx.check<ProjectCheck>("project");
  return result?.ok ? (result.data?.languages || []).map((l) => ({ locale: l.locale, name: l.name })) : [];
}

/** One model the Advanced trial offers: on this PC and able to load. */
interface TrialModel {
  tag: string;
  name: string;
  inUse: boolean;
}

/**
 * Why no other model can be tried. Fix: "No other model is downloaded" was said for every empty list, also while
 * Ollama had not answered and when the downloaded ones were too big for the graphics card.
 */
function noneReason(data: ReturnType<typeof enginesData>): "none" | "unchecked" | "too_big" {
  const models = data?.cli?.models || [];
  const others = models.filter((m) => !m.is_default);
  // "installed" is null while Ollama could not say what it holds.
  if (!data || others.some((m) => m.installed === null)) {
    return "unchecked";
  }
  return others.some((m) => m.installed === true) ? "too_big" : "none";
}

/** Installed models that fit, the one in use first: a model that is not on this PC or too big cannot be tried. */
function trialModels(ctx: TabContext): TrialModel[] {
  const data = enginesData(ctx);
  const llama = data?.llamacpp;
  // The engine's model setting naming the llama.cpp model puts it in use over the model table's default.
  const llamaInUse = llama?.in_use === true;
  const offload = offloadTags(ctx);
  // A model too big for the graphics card loads only when the settings let it use normal memory too.
  const fits = (m: { tag: string; too_big?: boolean }) => !m.too_big || offload.includes(m.tag.toLowerCase());
  const list: TrialModel[] = (data?.cli?.models || []).filter((m) => m.installed === true && fits(m))
    .map((m) => ({ tag: m.tag, name: m.version || m.tag, inUse: !!m.is_default && !llamaInUse }));
  // The llama.cpp model (split across card and memory) once llama.cpp and its files are on this PC.
  if (llama && llama.next === "ready") {
    list.push({ tag: llama.model, name: modelName(llama.model), inUse: llamaInUse });
  }
  return list.sort((a, b) => Number(b.inUse) - Number(a.inUse));
}

/**
 * Too little memory for the llama.cpp model when the trial would load it; null when it fits or is not needed. Only a
 * size too big for this PC counts: less free memory now makes it slower, and the load no longer refuses it.
 */
function trialShort(ctx: TabContext, pick: TrialModel | null, used: TrialModel | null): { name: string; needGb: number | null; freeGb: number | null } | null {
  const llama = enginesData(ctx)?.llamacpp;
  const quant = llama?.quants.find((q) => q.chosen);
  // The trial loads both the chosen model and the one in use, so either being the llama.cpp model counts.
  const needed = [pick, used].some((m) => !!m && isLlamaTag(m.tag));
  if (!llama || !needed || quant?.fits !== false) {
    return null;
  }
  return { name: modelName(llama.model), needGb: quant.need_now_gb ?? null, freeGb: llama.ram?.free_gb ?? null };
}

/** The chosen model of the trial: the remembered one while it is still offered, else the first not in use. */
function chosen(ctx: TabContext, list: TrialModel[]): TrialModel | null {
  // The model in use is never offered: tried against itself it says nothing.
  const others = list.filter((m) => !m.inUse);
  const tag = memoryOf(ctx).trialTag?.toLowerCase();
  return others.find((m) => m.tag.toLowerCase() === tag) || others[0] || null;
}

/** The languages of "Compare with": the standard ones the tool names, and the ones ticked (the standard until changed). */
function trialLocales(ctx: TabContext): { standard: string[]; chosen: string[] } {
  const standard = enginesData(ctx)?.cli?.trial_locales || [];
  return { standard, chosen: memoryOf(ctx).trialLocales || standard };
}

/** The `--locale` tags one comparison sends: none while the standard languages are ticked, so the tool applies its own. */
function trialLocaleArgs(ctx: TabContext): string[] | null {
  const { standard, chosen } = trialLocales(ctx);
  const same = chosen.length === standard.length && chosen.every((l) => standard.includes(l));
  return same || !chosen.length ? null : chosen;
}

/**
 * Sample texts each model really translates: the size split evenly over the languages (the tool's own rule).
 * No language gets more than the *rows* the sample set holds (0: unknown). Fix (review): 100 texts in one
 * language asked "on 100 texts" and sent the set's 60.
 */
function trialTexts(size: number, languages: number, rows = 0): number {
  if (!languages) {
    return size;
  }
  const each = Math.max(1, Math.floor(size / languages));
  return (rows ? Math.min(each, rows) : each) * languages;
}

/** The size chosen for "Compare with". */
const trialSize = (ctx: TabContext): number => memoryOf(ctx).trialSize || TRIAL_SIZES[0];

/**
 * "Compare with" as the screen draws it. Tags go to the screen only to come back with a click. `testSet` is the
 * languages the sample texts cover, offered beside the standard ones.
 */
export function quickView(ctx: TabContext, testSet: readonly string[]): object {
  const languages = trialLocales(ctx);
  const list = trialModels(ctx);
  const pick = chosen(ctx, list);
  const data = enginesData(ctx);
  const used = list.find((m) => m.inUse) || null;
  const kept = pick ? data?.cli?.trials?.[pick.tag] : undefined;
  const tried = !!(kept?.new && kept.old);
  return {
    sizes: [...TRIAL_SIZES],
    size: trialSize(ctx),
    languages: { values: [...new Set([...languages.standard, ...testSet])].sort(), chosen: languages.chosen },
    // Unticking every language holds the button; a tool that names no standard ones applies its own.
    noLanguage: memoryOf(ctx).trialLocales?.length === 0,
    models: list.filter((m) => !m.inUse).map((m) => ({ tag: m.tag, name: m.name })),
    // Why the list above is empty, when it is.
    none: list.some((m) => !m.inUse) ? null : noneReason(data),
    chosen: pick ? pick.tag : null,
    chosenName: pick ? pick.name : null,
    inUseName: used ? used.name : data?.cli?.default?.row?.version || null,
    memory: trialShort(ctx, pick, used),
    result: tried ? { newPassed: kept.new!.passed, oldPassed: kept.old!.passed, total: kept.new!.total } : null,
    // The forward step once the chosen model has been tried here.
    use: tried && pick ? pick.tag : null,
  };
}

/** The approval line of a result: it names Setup > Languages, where the switch is (its button opens it). */
function approvalLine(ctx: TabContext, state: "needed" | "read_only"): string {
  return state === "read_only" ? approvalRefusal(ctx, state)
    : atSection(ctx.t("Changes to this project are not approved yet. Allow them on [Setup > Languages](tab:languages), then use these translations."), "languages", "files");
}

/** The project results as the screen draws them: one block per model, for the open project only. */
export function previewViews(ctx: TabContext, inUse: string | null): object[] {
  const project = projectName(ctx);
  const approval = approvalState(ctx);
  // Another project's results are not what this screen now shows choices for.
  const shown = (memoryOf(ctx).previews || []).filter((p) => p.project === project);
  // The model whose translations are in the project now: the others were made for the texts as they were before.
  const applied = appliedPreview(ctx, shown);
  return shown.map((p) => {
    const card = resultCard(p.model);
    const writable = !!p.id && p.ok > 0 && !p.used;
    const isInUse = !!inUse && inUse.toLowerCase() === p.tag.toLowerCase();
    return {
      card, name: p.name, id: p.id, ok: p.ok, held: p.held, stopped: p.stopped, rows: p.used ? [] : p.rows, used: p.used,
      failed: p.failed ? { reason: p.failed.reason, logRef: p.failed.log ? ctx.ref(p.failed.log) : null } : null,
      // Accepting writes the project: only offered while the project's changes are allowed.
      canAccept: writable && !applied && approval === "ok_or_unknown",
      approval: writable && !applied && approval !== "ok_or_unknown" ? { neutral: approval === "read_only", text: approvalLine(ctx, approval) } : null,
      // Held until that model's Undo: its translations stand where these would go.
      undoFirst: writable && applied ? applied.name : null,
      // "Use This Model" for a model that can translate and is not the one in use already.
      use: !p.failed && !isInUse && usable(factsNow(ctx, p.tag)) ? p.tag : null,
      inUse: !p.failed && isInUse,
      undo: undoLine(ctx, card) as UndoLine | null,
    };
  });
}

/** The result whose translations are written and can still be undone, if any. */
function appliedPreview(ctx: TabContext, previews: readonly PreviewMemory[]): PreviewMemory | undefined {
  return previews.find((p) => p.used && offeredRun(ctx, resultCard(p.model)) !== null);
}

/** The card a click on one of these results belongs to, or null when the click names none. */
export function trialAnchor(op: string, args: unknown, ctx: TabContext): string | null {
  const cards = (memoryOf(ctx).previews || []).map((p) => ({ card: resultCard(p.model), id: p.id }));
  if (op === "oneClick") {
    return cards.find((c) => args === undoKey(c.card))?.card || null;
  }
  if (op === "trialAccept") {
    const id = (args as { preview?: unknown } | null)?.preview;
    return cards.find((c) => c.id === id)?.card || null;
  }
  return ["trialRun", "trialModel", "trialSize", "trialLocale"].includes(op) ? QUICK_CARD : null;
}

/** The inline question of Compare Models with this project's texts; no locale means every language. */
export function askProjectCompare(ctx: TabContext, models: ComparedModel[], project: string, locale: string | null, language: string | null): void {
  const names = models.map((m) => m.name).join(", ");
  ctx.askConfirm({
    text: locale
      ? ctx.t("Translate the first {count} {language} texts of this project with {models}? This runs on this PC; nothing is written to the project until you use the translations.",
        { count: PREVIEW_SIZE, language: language || locale, models: names })
      : ctx.t("Translate the first {count} texts of each language of this project with {models}? This runs on this PC; nothing is written to the project until you use the translations.",
        { count: PREVIEW_PER_LANGUAGE, models: names }),
    action: ctx.t("Compare Models"),
    data: { kind: "trialPreview", models, project, locale } satisfies TrialPending,
    // Owner ruling: nothing is written to the project, so the button's own click is the go-ahead.
    direct: true,
  });
}

/** The preview document's rows as the screen keeps them (untrusted JSON: every field is checked). */
function rowsOf(json: unknown): PreviewRow[] {
  const items = (json as { items?: unknown } | null)?.items;
  if (!Array.isArray(items)) {
    return [];
  }
  return items.filter((r) => r && typeof r === "object" && typeof r.key === "string" && typeof r.locale === "string")
    .map((r) => ({ locale: r.locale, key: r.key, english: typeof r.english === "string" ? r.english : "",
      value: typeof r.value === "string" ? r.value : null, held: r.status !== "ok" }));
}

/** The confirmed project comparison: one preview run per model, each result shown as soon as it is there. */
async function runPreviews(pending: Extract<TrialPending, { kind: "trialPreview" }>, ctx: TabContext): Promise<void> {
  // One click, several runs: a Stop on one model ends the rest (steps.ts).
  ctx = stepped(ctx);
  const memory = memoryOf(ctx);
  // New results replace the old ones; an Undo line of an earlier accept goes with its block.
  for (const old of memory.previews || []) {
    clearUndo(ctx, resultCard(old.model));
  }
  memory.previews = [];
  say(ctx, null);
  const label = (m: ComparedModel) => pending.locale
    ? ctx.t("Translating {count} texts with {version}", { count: PREVIEW_SIZE, version: m.name })
    : ctx.t("Translating {count} texts of each language with {version}", { count: PREVIEW_PER_LANGUAGE, version: m.name });
  // Named first, so a Stop lists the models not yet run (steps.ts).
  plan(ctx, pending.models.map((m) => ({ id: m.tag, name: label(m) })));
  // One language: its first texts. All: a few of each, since one limit over the whole plan would go to the first.
  const texts = pending.locale ? ["--limit", String(PREVIEW_SIZE)] : ["--per-language", String(PREVIEW_PER_LANGUAGE)];
  const locale = pending.locale ? ["--locale", pending.locale] : [];
  for (const [index, model] of pending.models.entries()) {
    const outcome = await ctx.run({ label: label(model), script: "translate",
      args: ["run", pending.project, "--preview", ...texts, "--model", model.tag, ...locale, "--json"],
      ownerGo: true, repeat: "confirm", log: "always", item: { id: model.tag, name: label(model) } });
    const doc = outcome.json as { schema?: unknown; preview?: unknown; counts?: { ok?: unknown; held?: unknown }; stopped?: unknown } | null;
    const answered = doc?.schema === "run-preview.v1";
    const rows = answered ? rowsOf(doc) : [];
    // A run that ended well with no rows: the project has nothing left to translate, which is true for every model.
    // Fix: a run that failed or was stopped before its first answer has no rows either, and was reported the same way.
    if (answered && !rows.length && outcome.ok && !doc.stopped) {
      say(ctx, { level: "neutral", key: "benchmark.trial.note.nothing_to_preview", card: "setup" });
      return;
    }
    const entry = { model: model.id, name: model.name, tag: model.tag, project: pending.project, used: false };
    if (answered && rows.length) {
      memory.previews.push({ ...entry, id: typeof doc.preview === "string" ? doc.preview : null,
        ok: typeof doc.counts?.ok === "number" ? doc.counts.ok : 0, held: typeof doc.counts?.held === "number" ? doc.counts.held : 0,
        stopped: !!doc.stopped, rows });
      ctx.refresh();
    }
    // The run bar says why; the next model would meet the same stop (Ollama down, busy, the user's Stop).
    if (!outcome.ok && (outcome.reason === "cancel" || outcome.reason === "busy" || ollamaBlocked(outcome))) {
      break;
    }
    // This model's own failure: the next one still runs, and its run bar replaces this one's, so the failure is
    // kept as this model's result. The last model's failure stays on the run bar.
    if (!rows.length && index < pending.models.length - 1) {
      memory.previews.push({ ...entry, id: null, ok: 0, held: 0, stopped: false, rows: [],
        failed: { reason: outcome.ok ? "" : outcome.message || outcome.summary, log: outcome.log } });
      ctx.refresh();
    }
  }
  ctx.refresh();
}

/** The confirm click of one of the two model runs. */
export async function trialConfirm(pending: TrialPending, ctx: TabContext): Promise<void> {
  // The project comparison starts one run per model: a Stop ends the whole click (steps.ts).
  ctx = stepped(ctx);
  const installed = trialModels(ctx);
  if (pending.kind === "trial") {
    const model = installed.find((m) => m.tag === pending.tag);
    // The model left this PC (or became the one in use) while the question was open: nothing runs.
    if (!model || model.inUse || !ctx.translation) {
      say(ctx, { level: "attention", key: "benchmark.trial.note.changed", card: QUICK_CARD });
      return;
    }
    say(ctx, null);
    // The tool compares with the model table's default; a llama.cpp one in use is named, since only this screen knows it.
    const llamaUsed = installed.find((m) => m.inUse && isLlamaTag(m.tag));
    const old = llamaUsed ? ["--old", llamaUsed.tag] : [];
    const count = trialTexts(pending.size, (pending.locales || trialLocales(ctx).standard).length, enginesData(ctx)?.cli?.trial_rows);
    const outcome = await ctx.run({ label: ctx.t("Comparing {version} on {count} texts", { version: model.name, count }),
      script: "translate", args: ["engines", "trial", ...old, "--new", model.tag, "--size", String(pending.size),
        ...(pending.locales || []).flatMap((locale) => ["--locale", locale]), "--format", "json"],
      ownerGo: true, repeat: "confirm", log: "always" });
    // The result is kept by the tool (engine status trials); the engine check reads it for this card and Engine's.
    ctx.requestCheck("engines", "trial");
    const def = enginesData(ctx)?.cli?.default;
    // The trial compares with the default: a default not on this PC is the cause, and Engine downloads it.
    if (!outcome.ok && def && def.state === "not_installed") {
      say(ctx, { level: "attention", key: "benchmark.trial.note.no_default",
        params: { model: def.row?.version || def.tag }, fix: "engines", card: QUICK_CARD });
      return;
    }
    // A stopped Ollama, or any other failure, is said on the run bar in this card alone.
    say(ctx, outcome.ok ? { level: "ok", key: "benchmark.trial.note.tried", params: { model: model.name }, card: QUICK_CARD } : null);
    return;
  }
  // The project, or a model of the comparison, changed while the question was open.
  const gone = pending.models.some((m) => !installed.some((i) => i.tag.toLowerCase() === m.tag.toLowerCase()));
  if (projectName(ctx) !== pending.project || gone || !ctx.translation) {
    say(ctx, { level: "attention", key: "benchmark.note.changed", card: "setup" });
    return;
  }
  await runPreviews(pending, ctx);
}

/**
 * "Use These {n} Translations": writes that model's kept preview with a backup and offers Undo under it. One click,
 * no question (owner ruling 6b): the write is reversible. The screen's preview id is untrusted, so only a preview
 * the screen shows is accepted.
 */
async function accept(ctx: TabContext, id: unknown): Promise<void> {
  const project = projectName(ctx);
  const kept = (memoryOf(ctx).previews || []).find((p) => p.id !== null && p.id === id && p.project === project);
  if (!kept || !kept.id) {
    say(ctx, { level: "neutral", key: "benchmark.trial.note.preview_gone", card: "setup" });
    return;
  }
  const card = resultCard(kept.model);
  // The block already shows why it is held (the approval line, or another model's Undo); the click only redraws.
  if (approvalState(ctx) !== "ok_or_unknown" || appliedPreview(ctx, memoryOf(ctx).previews || [])) {
    ctx.refresh();
    return;
  }
  clearUndo(ctx, card);
  say(ctx, null);
  const locales = [...new Set(kept.rows.filter((r) => !r.held).map((r) => r.locale))];
  const outcome = await ctx.run({ label: ctx.t("Writing the previewed translations"), script: "translate",
    args: ["run", kept.project, "--accept-preview", kept.id, "--json"], writesProject: true, writesLocales: locales,
    log: "onFailure" });
  if (!outcome.ok) {
    // The run bar in this block says why, with Open Log; the preview stays so the click can be tried again.
    ctx.refresh();
    return;
  }
  const doc = outcome.json as { counts?: { written?: unknown; refused?: unknown; stale?: unknown } } | null;
  const written = typeof doc?.counts?.written === "number" ? doc.counts.written : 0;
  const skipped = (typeof doc?.counts?.refused === "number" ? doc.counts.refused : 0)
    + (typeof doc?.counts?.stale === "number" ? doc.counts.stale : 0);
  const run = backupRunOf(outcome.json);
  // Fix: a result whose texts had all changed wrote nothing and still lost its button. Nothing written, nothing
  // used: the tool keeps its copy, and so does the screen.
  if (written) {
    // Accepted once: the tool removed its kept copy, so the block keeps only the Undo.
    kept.id = null;
    kept.used = true;
  }
  if (run) {
    // One translation and several are separate sentences, so neither reads "1 translations" (style guide 3.4).
    offerUndo(ctx, card, { run, project: kept.project, recheck: ["project", "review"],
      text: written === 1 ? ctx.t("1 translation written into the project. A backup is kept.")
        : ctx.t("{count} translations written into the project. A backup is kept.", { count: written }),
      done: written === 1 ? ctx.t("Undone: the translation is taken out again.")
        : ctx.t("Undone: the {count} translations are taken out again.", { count: written }) });
  }
  ctx.requestCheck("project", "preview accepted");
  ctx.requestCheck("review", "preview accepted");
  // Texts that changed since the preview, or that a check refused, were not written: said with what to do.
  say(ctx, skipped ? { level: "attention", key: "benchmark.trial.note.skipped", params: { count: skipped }, card }
    : run ? null : { level: "neutral", key: "benchmark.trial.note.nothing_written", card });
}

/** Apply a click of the trial or of a project result; true when the op was one of theirs. */
export async function trialHandle(op: string, args: unknown, ctx: TabContext): Promise<boolean> {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  const memory = memoryOf(ctx);
  const list = trialModels(ctx);
  switch (op) {
    case "trialModel": {
      // Only a model the picker lists; anything else from the screen is ignored and only redrawn.
      const found = list.find((m) => typeof a.tag === "string" && m.tag.toLowerCase() === a.tag.toLowerCase());
      if (found) {
        memory.trialTag = found.tag;
      }
      say(ctx, null);
      return true;
    }
    case "trialSize": {
      // Only an offered size; anything else is ignored and only redrawn.
      const size = TRIAL_SIZES.find((n) => String(n) === a.value);
      if (size) {
        memory.trialSize = size;
      }
      say(ctx, null);
      return true;
    }
    case "trialLocale": {
      const value = typeof a.value === "string" ? a.value : "";
      // The screen is untrusted: a tag is ticked only when it can be a language tag.
      if (/^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8})*$/.test(value)) {
        const chosen = trialLocales(ctx).chosen.filter((l) => l !== value);
        memory.trialLocales = a.on === true ? [...chosen, value] : chosen;
      }
      say(ctx, null);
      return true;
    }
    case "trialRun": {
      const pick = chosen(ctx, list);
      // Translation features are a build flag; nothing here turns them on, so it is information.
      if (!ctx.translation) {
        say(ctx, { level: "neutral", key: "benchmark.note.off", card: QUICK_CARD });
        return true;
      }
      // The button is held and the card already says why; a click that arrives anyway asks nothing.
      if (!pick || memory.trialLocales?.length === 0 || trialShort(ctx, pick, list.find((m) => m.inUse) || null)) {
        ctx.refresh();
        return true;
      }
      const current = list.find((m) => m.inUse)?.name || enginesData(ctx)?.cli?.default?.row?.version || ctx.t("the model in use");
      const locales = trialLocaleArgs(ctx);
      const count = trialTexts(trialSize(ctx), (locales || trialLocales(ctx).standard).length, enginesData(ctx)?.cli?.trial_rows);
      ctx.askConfirm({
        text: ctx.t("Compare {version} with {current} on {count} texts? This runs both on this PC; nothing is saved to any project.",
          { version: pick.name, current, count }),
        action: ctx.t("Compare with {current}", { current }),
        data: { kind: "trial", tag: pick.tag, size: trialSize(ctx), locales } satisfies TrialPending,
        // Owner ruling: the description above the button says nothing is saved, so its click starts the run at once.
        direct: true,
      });
      return true;
    }
    case "trialAccept":
      await accept(ctx, a.preview);
      return true;
    default:
      return false;
  }
}

/** True for the data of one of these questions. */
export function isTrialPending(data: unknown): data is TrialPending {
  const kind = (data as { kind?: unknown } | null)?.kind;
  return kind === "trial" || kind === "trialPreview";
}

/** Choose the model of "Compare with" (the upgrade card hands it over); returns its listed id, if it has one. */
export function trialChoose(tag: string, ctx: TabContext, tags: Record<string, string>): string | null {
  memoryOf(ctx).trialTag = tag;
  return MODELS.find((m) => tags[m.id]?.toLowerCase() === tag.toLowerCase())?.id || null;
}
