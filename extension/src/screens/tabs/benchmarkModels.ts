/*
 * The model list of Setup > Compare Models: each model once, by its plain name, with its size, whether it is
 * really on this PC, whether it can run now, and its download.
 *
 * Fix (owner: the screen was unusable): a model the engine status had no row for counted as "unknown", showed no
 * size, stayed ticked and was treated as runnable. Download state now comes from the status's model rows and its
 * `catalog` (every listed version, downloaded or not); only a model that is known to be on this PC and able to
 * run can be ticked.
 *
 * Downloads use the existing flows (`engines pull`, and the llama.cpp card's own steps), asked and shown in the
 * model's own row.
 *
 * No vscode import.
 */
import { BenchData, BenchSize, CANDIDATE_IDS, MODELS, listedModel } from "../../checks/kinds/bench";
import { EnginesData } from "../../checks/kinds/engines";
import { CheckResult } from "../../checks/types";
import { ConfirmRequest, TabContext } from "../tab";
import { isLlamaTag, llamaConfirm, llamaOutcome } from "./enginesLlamacpp";
import { offloadTags } from "./enginesSettings";

/** The line a click leaves in its card: a catalog key of benchmark.en.json with its values. */
export interface Note {
  // "neutral" is plain information nothing on screen can clear (style guide 7.11): no icon, no frame.
  level: "ok" | "neutral" | "attention" | "problem";
  key: string;
  params?: Record<string, string | number>;
  /** The card it is drawn in: the one whose button caused it (style guide 7.14). */
  card: string;
  /** "engines" or "languages": the line's button opens that tab, where the fix is. */
  fix?: "engines" | "languages";
}

/** Show one line in a card (or clear it) and redraw. */
export function say(ctx: TabContext, note: Note | null): void {
  (ctx.memory as { note?: Note | null }).note = note;
  ctx.refresh();
}

/** What this PC says about one model. */
export interface Facts {
  tag: string;
  /** "unknown" only when neither Ollama nor the tool could say; the screen then offers Check Again. */
  state: "downloaded" | "not_downloaded" | "unknown";
  /** Size on disk, or the size of the download; null when the tool gave none. */
  bytes: number | null;
  inUse: boolean;
  /** Why a downloaded model cannot run now; null when it can. */
  blocked: null | { why: "memory"; needGb: number | null; freeGb: number | null } | { why: "program"; update: boolean }
    | { why: "too_big"; needGb: number | null; cardGb: number | null };
  /**
   * What a model that is not downloaded offers: its download, llama.cpp first (the program that runs it), or why
   * this PC cannot get it. Null when downloaded or unknown.
   */
  get: null | "download" | "program" | "no_fit" | "no_disk";
}

/** The engine status: this check's data, or the last good one beside a failure. */
export function enginesData(ctx: TabContext): EnginesData | null {
  const result = ctx.check<EnginesData>("engines") as CheckResult<EnginesData> | null;
  return result ? (result.ok ? result.data : result.lastGood?.data || null) : null;
}

/** The tag translations use now: the llama.cpp model while the engine setting names it, else the default. */
export function inUseTag(data: EnginesData | null): string | null {
  const llama = data?.llamacpp;
  return llama?.in_use === true ? llama.model : data?.cli?.default?.tag || null;
}

/**
 * Everything the screen shows about one model tag. `offload` lists the models (lower case) allowed to run partly in
 * normal memory.
 */
export function factsOf(data: EnginesData | null, tag: string, offload: readonly string[] = []): Facts {
  const use = inUseTag(data);
  // Ollama treats tags without case, so they are compared that way everywhere.
  const same = (other: string | null | undefined) => !!other && other.toLowerCase() === tag.toLowerCase();
  const facts: Facts = { tag, state: "unknown", bytes: null, inUse: same(use), blocked: null, get: null };
  const llama = data?.llamacpp;
  // A model the tool runs through its own llama.cpp server: the llama.cpp status knows it, Ollama does not.
  if (isLlamaTag(tag)) {
    if (!llama || llama.model !== tag) {
      return facts;
    }
    const quant = llama.quants.find((q) => q.chosen);
    facts.bytes = quant ? quant.download_gb * 1e9 : null;
    const ready = llama.next === "ready";
    if (ready || quant?.downloaded === true) {
      facts.state = "downloaded";
      if (!ready) {
        // The files are here but the program that runs them is missing or too old.
        facts.blocked = { why: "program", update: llama.next === "upgrade" };
      } else if (quant?.fits === false) {
        // The load's own memory check, said before a run instead of the run skipping the model. Fix (owner: Compare
        // Models refused Qwen4): only a size too big for this PC's memory blocks it. Less free memory now does not:
        // the model file is memory-mapped, so it runs, slower, and the load no longer refuses it.
        facts.blocked = { why: "memory", needGb: quant.need_now_gb ?? null, freeGb: llama.ram?.free_gb ?? null };
      }
      return facts;
    }
    facts.state = "not_downloaded";
    facts.get = llama.next === "no_fit" ? "no_fit" : llama.next === "install" || llama.next === "upgrade" ? "program"
      : llama.disk?.enough === false ? "no_disk" : "download";
    return facts;
  }
  const row = data?.cli?.models?.find((m) => same(m.tag));
  const listed = data?.cli?.catalog?.find((m) => same(m.tag));
  const installed = row?.installed ?? listed?.installed ?? null;
  facts.bytes = row?.installed_size_bytes ?? listed?.installed_size_bytes ?? row?.download_bytes ?? listed?.download_bytes ?? null;
  if (installed === true) {
    facts.state = "downloaded";
    // Fix: a model too big for the graphics card was ticked, and every comparison with it was refused at the load.
    if (row && (row.too_big || row.fits === false) && !offload.includes(tag.toLowerCase())) {
      facts.blocked = { why: "too_big", needGb: row.vram_need_gb ?? null, cardGb: data?.cli?.card?.total_gb ?? null };
    }
  } else if (installed === false) {
    facts.state = "not_downloaded";
    facts.get = "download";
  }
  return facts;
}

/** The facts of one model tag from the newest engine status and settings. */
export function factsNow(ctx: TabContext, tag: string): Facts {
  return factsOf(enginesData(ctx), tag, offloadTags(ctx));
}

/**
 * True when the model can be made the one that translates: on this PC, with the program that runs it, and able to
 * load. Too little free memory right now is temporary, so it does not count against it.
 */
export function usable(f: Facts): boolean {
  return f.state === "downloaded" && (!f.blocked || f.blocked.why === "memory");
}

/** True when a comparison can use the model now: on this PC and nothing holds it. */
export function runnable(f: Facts | undefined): boolean {
  return !!f && f.state === "downloaded" && !f.blocked;
}

/** Each contestant's tag, from the preview of the chosen size (else whichever preview was read). */
export function tagsOf(data: BenchData, size: BenchSize): Record<string, string> {
  return (data.plans[size] || data.plans.small || data.plans.full)?.tags || {};
}

/** Each contestant's facts; empty before the engine check answered, so nothing is ticked on a guess. */
export function readyOf(ctx: TabContext, data: BenchData, size: BenchSize): Map<string, Facts> {
  const engines = enginesData(ctx);
  const tags = tagsOf(data, size);
  const out = new Map<string, Facts>();
  for (const id of CANDIDATE_IDS) {
    if (engines && tags[id]) {
      out.set(id, factsNow(ctx, tags[id]));
    }
  }
  return out;
}

/**
 * The contestants that will run: the ticked ones, else every listed model with its usual settings. Only models
 * that are on this PC and can run now are ever included, ticked before or not.
 */
export function chosenModels(ticked: readonly string[] | null, ready: ReadonlyMap<string, Facts>): string[] {
  const wanted = ticked ?? MODELS.map((m) => m.id);
  return CANDIDATE_IDS.filter((id) => wanted.includes(id) && runnable(ready.get(id)));
}

/** One model as the screen draws it. */
export interface ModelView extends Facts {
  id: string;
  /** The plain name; a variant is named by the screen from its id. */
  name: string;
  older: boolean;
  kind: "general" | "translation";
  /** True for a setting variant, listed under Advanced. */
  variant: boolean;
  /** A variant that needs its own download (a larger build), rather than using its model's files. */
  ownFiles: boolean;
  selected: boolean;
  /** What the last llama.cpp step of this row said when it failed, with its log. */
  failed: { text: string; logRef: string | null } | null;
  /**
   * Set only on a row for one smaller or larger build (quant) of a llama.cpp model that is not on this PC. The row is
   * display-only for ticking and comparing; its Download fetches exactly this build.
   */
  quant?: string;
}

/** The separator between a model's id and a quant name in a quant row's id (a quant name never contains it). */
const QUANT_SEP = "@";

/**
 * One row per other build of a llama.cpp model: not on disk, not the chosen one, and fitting this PC. Lets a person
 * find a smaller build (lower quality, faster, less memory) of a model whose chosen build is too big or too slow.
 */
function quantRows(ctx: TabContext, base: ModelView): ModelView[] {
  const status = enginesData(ctx)?.llamacpp;
  // Only the model the llama.cpp status describes has these builds; a status for another model says nothing here.
  if (!status || status.model !== base.tag || status.next === "no_fit") {
    return [];
  }
  return status.quants
    // fits === false means the build is too big for this PC; an older tool leaves it unset, which is not a refusal.
    .filter((q) => !q.downloaded && !q.chosen && q.fits !== false)
    .map((q): ModelView => ({
      ...base, id: `${base.id}${QUANT_SEP}${q.quant}`, name: `${base.name} ${q.quant}`, quant: q.quant,
      state: "not_downloaded", bytes: q.download_gb * 1e9, inUse: false, blocked: null, selected: false, variant: false,
      ownFiles: false, older: base.older,
      // The program may still be missing: then the row offers its install first, exactly as the model's own row does.
      get: status.next === "install" || status.next === "upgrade" ? "program" : status.disk?.enough === false ? "no_disk" : "download",
      // The last step's failure is said once, on the model's own row, not under every build.
      failed: null,
    }));
}

/** The listed models and their variants, each with its facts. */
export function modelViews(ctx: TabContext, data: BenchData, size: BenchSize, chosen: readonly string[]): ModelView[] {
  const tags = tagsOf(data, size);
  const llama = llamaOutcome(ctx);
  const rows = modelViewsBase(ctx, tags, llama, chosen);
  const out: ModelView[] = [];
  for (const row of rows) {
    out.push(row);
    // Other builds sit after their model's own row, only for a model's main row, never for a setting variant.
    if (!row.variant && isLlamaTag(row.tag)) {
      out.push(...quantRows(ctx, row));
    }
  }
  return out;
}

/** The listed models and their variants, without the other builds. */
function modelViewsBase(ctx: TabContext, tags: Record<string, string>, llama: ReturnType<typeof llamaOutcome>,
  chosen: readonly string[]): ModelView[] {
  return CANDIDATE_IDS.filter((id) => tags[id] && listedModel(id)).map((id) => {
    const model = listedModel(id)!;
    const facts = factsNow(ctx, tags[id]);
    // A variant with other files than its model (a larger build) is downloaded on its own.
    const ownFiles = model.id !== id && tags[id] !== tags[model.id];
    return {
      ...facts, id, name: model.name, older: !!model.older, kind: model.kind, variant: model.id !== id,
      // "In use now" is said once, on the model's own row, not again on a setting of the same files.
      inUse: facts.inUse && (model.id === id || ownFiles),
      ownFiles, selected: chosen.includes(id),
      failed: isLlamaTag(tags[id]) && llama && !llama.ok ? { text: llama.text, logRef: llama.logRef } : null,
    };
  });
}

/** What a download's confirm click carries back. */
export interface DownloadPending {
  kind: "modelDownload";
  tag: string;
  name: string;
  /** The row's id, so a refusal is said in that row's card. */
  id: string;
}

/** The card id of a model's row: its question and progress open there. */
export const modelCard = (id: string): string => `model-${id}`;

/**
 * The inline question of a row's download (or of installing llama.cpp for it), or null when that row offers
 * neither now. The screen's id is untrusted, so only what the facts offer is asked.
 */
export function downloadRequest(ctx: TabContext, data: BenchData, size: BenchSize, id: unknown): ConfirmRequest | null {
  const view = modelViews(ctx, data, size, []).find((m) => m.id === id);
  if (!view) {
    return null;
  }
  const anchor = modelCard(view.id);
  // llama.cpp models use the Engine page's own two steps, asked in this row.
  if (isLlamaTag(view.tag)) {
    const program = view.get === "program" || view.blocked?.why === "program";
    const act = program ? "install" : view.get === "download" ? "download" : null;
    // A quant row downloads exactly its own build; a model's own row downloads the chosen one (quant undefined).
    const request = act ? llamaConfirm(ctx, act, anchor, view.quant) : null;
    // Owner ruling: the row's button is the go-ahead; no second card (progress and Stop show in the row).
    return request ? { ...request, direct: true } : null;
  }
  if (view.get !== "download") {
    return null;
  }
  const gb = view.bytes ? (view.bytes / 1e9).toFixed(1) : null;
  return {
    anchor,
    text: gb ? ctx.t("Download {model}, {size} GB, to this PC so it can be compared?", { model: view.name, size: gb })
      : ctx.t("Download {model} to this PC so it can be compared?", { model: view.name }),
    action: ctx.t("Download"),
    data: { kind: "modelDownload", tag: view.tag, name: view.name, id: view.id } satisfies DownloadPending,
    // Owner ruling: a download is cancelable, so the row's button starts it at once (host redeems it as the click).
    direct: true,
  };
}

/** The confirmed download of an Ollama model; its progress and any failure show in the model's row. */
export async function runDownload(pending: DownloadPending, ctx: TabContext): Promise<void> {
  say(ctx, null);
  const outcome = await ctx.run({ label: ctx.t("Downloading {version}", { version: pending.name }), script: "translate",
    args: ["engines", "pull", pending.tag, "--format", "jsonl"], ownerGo: true, repeat: "confirm", log: "always" });
  // Fix (owner bug: the click did nothing visible): a start refused before any child ran (another run under way on
  // this screen, tool files missing, screens in sample mode) never reaches the run bar, and this outcome was
  // dropped, so the click ended silently. A run that started (runId set) shows its own progress and failure on the
  // bar in the row; only a refused start is said here, in the same row, with what to do.
  if (!outcome.ok && !outcome.runId) {
    say(ctx, { level: "problem", key: "benchmark.note.download_refused", params: { model: pending.name, reason: outcome.summary },
      card: modelCard(pending.id) });
  }
  // The row moves under Downloaded once the status is read again; a failure stays on the run bar in the row.
  ctx.requestCheck("engines", "download");
  ctx.refresh();
}
