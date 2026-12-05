/*
 * Setup > Engine, "Larger model on this card" (PLAN_qwen4_llamacpp_8gb.md task 3): one card under the model table.
 *
 * Qwen4-35B-A3B does not fit an 8 GB card as one Ollama model, but runs split across card, system memory and disk
 * through the hub's own llama.cpp server. The card shows what this PC can run (`llamacpp status`, read by the engines
 * check), and the one next step as its button, in order:
 *   - Install llama.cpp / Update llama.cpp (download from the llama.cpp release; inline confirmation, owner go-ahead);
 *   - Download {quant}, {size} (the model files from Hugging Face; inline confirmation, owner go-ahead);
 *   - Use This Model (the engine model setting, for every language; applies on the click, with Stop Using beside it).
 * A drive that is not NVMe is a warning in the same card with its fix in words (style guide 7.11): the setting that
 * moves the folder is named. A PC with no card the model can use shows no card at all.
 *
 * Every word the screen shows is a key of dashboard/strings/engines.en.json; run labels and confirmations go
 * through ctx.t. No vscode import: tested without VS Code.
 */
import { CliLlama, EnginesData } from "../../checks/kinds/engines";
import { StatusLevel } from "../status";
import { ConfirmRequest, TabContext } from "../tab";

/** The card's anchor: its run bar, confirmation and results render here. */
export const LLAMA_ANCHOR = "llamacpp";
/** The ops this part handles. */
export const LLAMA_OPS = ["llamaInstall", "llamaDownload", "llamaUse", "llamaStop"];
const KEY = "engines.llamacpp";
/** The engine setting that names the model for every language (C15, catalog row B37). */
const MODEL_PATH = "shared.engine.model";

/** True for a model id the hub runs through its own llama.cpp server (hub.engines.llamacpp.catalog SUFFIX). */
export function isLlamaTag(tag: string): boolean {
  return /@llama\.cpp$/i.test(tag);
}

/** The command that makes *model* the engine's model, or goes back to the model table's choice for null. */
export function llamaUseArgs(model: string | null): string[] {
  return ["settings", "set", "shared", MODEL_PATH, JSON.stringify(model)];
}

/** A button: its op, its string key and its words. */
export interface LlamaButton { op: string; label: string; params?: Record<string, string | number> }

/** The view of the card. */
export interface LlamaView {
  name: string;
  /** The PC line: card name and size, system memory. */
  pc: { card: string; cardGb: number | null; ramGb: number | null };
  /** The quant this PC runs: its download size, memory need and expert layers kept in memory. */
  quant: { name: string; downloadGb: number; ramGb: number; layers: number; downloaded: boolean };
  /** llama-server build read (null: none), the minimum, and whether the program is on disk at all. */
  server: { build: number | null; min: number; found: boolean };
  /** String key of the drive warning with its fix in words, or null for NVMe or an unknown drive. */
  diskWarning: string | null;
  inUse: boolean;
  /** The next step's button, or null when the model is in use. */
  step: LlamaButton | null;
  /** Stop Using, while the model is in use. */
  stop: LlamaButton | null;
  busy: boolean;
  /** The last install, download or setting change. */
  outcome: LlamaOutcome | null;
  level: StatusLevel | "neutral";
}

/** The tool's sentence, whether the step worked, and its log: the token behind Open Log and the full path shown. */
export interface LlamaOutcome { text: string; ok: boolean; logRef: string | null; logPath: string | null }

/** What the part keeps between clicks. */
interface Memory {
  busy: boolean;
  outcome: LlamaOutcome | null;
}

/** What a confirmation click carries back (kept by the host, never sent to the screen). */
export interface LlamaPending { kind: "llamacpp"; act: "install" | "download"; quant: string | null }

/** True for this part's pending data. */
export function isLlamaPending(p: unknown): p is LlamaPending {
  return !!p && typeof p === "object" && (p as { kind?: unknown }).kind === "llamacpp";
}

function mem(ctx: TabContext): Memory {
  const held = ctx.memory[KEY] as Memory | undefined;
  if (held) {
    return held;
  }
  const fresh: Memory = { busy: false, outcome: null };
  ctx.memory[KEY] = fresh;
  return fresh;
}

/** The runner's status from the engines check, or null. */
export function llamaStatus(ctx: TabContext): CliLlama | null {
  const r = ctx.check<EnginesData>("engines");
  return r?.data?.llamacpp || null;
}

/** "32.0 GB" style size for a label. */
function gb(n: number): string {
  return `${n.toFixed(1)} GB`;
}

/** The card's next step for a status (null when the model is ready and in use). */
function stepFor(s: CliLlama, quant: string, size: number): LlamaButton | null {
  switch (s.next) {
    case "install":
      return { op: "llamaInstall", label: "engines.llamacpp.install" };
    case "upgrade":
      return { op: "llamaInstall", label: "engines.llamacpp.upgrade", params: { min: s.server.min_build } };
    case "download":
      return { op: "llamaDownload", label: "engines.llamacpp.download", params: { quant, size: gb(size) } };
    default:
      return s.in_use ? null : { op: "llamaUse", label: "engines.llamacpp.use" };
  }
}

/** The card's view, or null when this PC cannot run any quant (no card, too little memory) or the tool has no status. */
export function llamaView(ctx: TabContext): LlamaView | null {
  const s = llamaStatus(ctx);
  const q = s?.quants.find((r) => r.chosen) || null;
  // Nothing to offer: no quant fits this PC, so the card would only say "no"; the model table already lists Qwen4 as too big.
  if (!s || s.next === "no_fit" || !q) {
    return null;
  }
  const m = mem(ctx);
  const diskWarning = s.disk.warning === "hdd" ? "engines.llamacpp.disk_hdd" : s.disk.warning === "not_nvme" ? "engines.llamacpp.disk_ssd" : null;
  const inUse = !!s.in_use && s.next === "ready";
  const failed = !!m.outcome && !m.outcome.ok;
  return {
    name: s.name,
    pc: { card: s.card.name || "", cardGb: s.card.total_gb, ramGb: s.ram.total_gb },
    quant: { name: q.quant, downloadGb: q.download_gb, ramGb: q.ram_need_gb, layers: q.n_cpu_moe, downloaded: q.downloaded },
    server: { build: s.server.build, min: s.server.min_build, found: !!s.server.found },
    diskWarning,
    inUse,
    step: stepFor(s, q.quant, q.download_gb),
    stop: inUse ? { op: "llamaStop", label: "engines.llamacpp.stop" } : null,
    busy: m.busy,
    outcome: m.outcome,
    // An optional offer is neutral (never counted); a slow drive or a failed step is a warning with its fix here.
    level: diskWarning || failed ? "attention" : inUse ? "ok" : "neutral",
  };
}

/** The confirmation of Install or Download, naming what will be downloaded and where (style guide 7.3 and 7.4). */
function confirmRequest(ctx: TabContext, act: "install" | "download"): ConfirmRequest | null {
  const s = llamaStatus(ctx);
  const q = s?.quants.find((r) => r.chosen);
  if (!s || !q) {
    return null;
  }
  if (act === "install") {
    return { anchor: LLAMA_ANCHOR, action: ctx.t("Install llama.cpp"),
      text: ctx.t("Download the latest llama.cpp release for this graphics card from GitHub and install it in the tool's folder. Nothing else on this PC changes."),
      data: { kind: "llamacpp", act, quant: null } satisfies LlamaPending };
  }
  return { anchor: LLAMA_ANCHOR, action: ctx.t("Download {quant}", { quant: q.quant }),
    text: ctx.t("Download {size} of model files ({quant}) from Hugging Face into the tool's folder. A stopped download continues where it stopped.",
      { size: gb(q.download_gb), quant: q.quant }),
    data: { kind: "llamacpp", act, quant: q.quant } satisfies LlamaPending };
}

/** An outcome with its log, when one was written, both as the Open Log token and as the path in words. */
function logged(ctx: TabContext, text: string, ok: boolean, log: string | null): LlamaOutcome {
  return { text, ok, logRef: log ? ctx.ref(log) : null, logPath: log };
}

/** Save the engine model setting (Use This Model, Stop Using) and read the status again. */
async function setModel(ctx: TabContext, model: string | null): Promise<void> {
  const m = mem(ctx);
  m.busy = true;
  m.outcome = null;
  ctx.refresh();
  const outcome = await ctx.run({ label: model ? ctx.t("Choosing the larger model") : ctx.t("Going back to the model table's choice"),
    script: "translate", args: llamaUseArgs(model), log: "onFailure", resultInTab: true });
  m.busy = false;
  // A saved setting needs no line; a refused one says why and where its log is.
  m.outcome = outcome.ok ? null : logged(ctx, outcome.message || outcome.summary, false, outcome.log);
  ctx.requestCheck("engines", "llama.cpp model choice");
  ctx.refresh();
}

/** Handle one of this part's ops; false when *op* is not one of them. */
export async function handleLlamaOp(op: string, _args: unknown, ctx: TabContext): Promise<boolean> {
  if (!LLAMA_OPS.includes(op)) {
    return false;
  }
  const m = mem(ctx);
  const s = llamaStatus(ctx);
  // One thing at a time in this card, and only the step the status offers now: a stale click only redraws.
  if (m.busy || !s) {
    ctx.refresh();
    return true;
  }
  if (op === "llamaUse" && s.next === "ready") {
    await setModel(ctx, s.model);
    return true;
  }
  if (op === "llamaStop" && s.in_use) {
    await setModel(ctx, null);
    return true;
  }
  const wanted = op === "llamaInstall" && (s.next === "install" || s.next === "upgrade") ? "install"
    : op === "llamaDownload" && s.next === "download" ? "download" : null;
  const request = wanted ? confirmRequest(ctx, wanted) : null;
  if (request) {
    ctx.askConfirm(request);
  }
  ctx.refresh();
  return true;
}

/** Run a confirmed install or download (called from the controller's confirm(), so the owner go-ahead applies). */
export async function runLlamaPending(p: LlamaPending, ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  const s = llamaStatus(ctx);
  const chosen = s?.quants.find((r) => r.chosen)?.quant || null;
  // The confirmed quant must still be the one the status offers: a token can never fetch another download.
  if (m.busy || !s || (p.act === "download" && (!p.quant || p.quant !== chosen))) {
    ctx.refresh();
    return;
  }
  m.busy = true;
  m.outcome = null;
  ctx.refresh();
  const args = p.act === "install" ? ["llamacpp", "install", "--format", "jsonl"]
    : ["llamacpp", "download", "--quant", p.quant!, "--format", "jsonl"];
  const outcome = await ctx.run({ label: p.act === "install" ? ctx.t("Installing llama.cpp") : ctx.t("Downloading {quant}", { quant: p.quant || "" }),
    script: "translate", args, ownerGo: true, repeat: "never", log: "always", resultInTab: true });
  m.busy = false;
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as { detail?: unknown; log?: unknown };
  // The tool's own sentence says what happened, on success too (the run's summary was a bare "Finished.").
  const detail = typeof doc.detail === "string" && doc.detail ? doc.detail
    : (!outcome.ok && outcome.message) || outcome.summary;
  // An install keeps its own short log; anything else, or a run that died early, has the run's log.
  const log = typeof doc.log === "string" && doc.log ? doc.log : outcome.log;
  m.outcome = logged(ctx, detail, outcome.ok, log);
  ctx.requestCheck("engines", p.act === "install" ? "llama.cpp install" : "llama.cpp download");
  ctx.refresh();
}
