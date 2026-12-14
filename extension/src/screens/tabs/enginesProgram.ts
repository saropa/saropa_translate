/*
 * Setup > Engine, "Ollama program folder" (owner choice "Automatic move"): one card part after the model folders.
 *
 *   - The card names the folder the Ollama program is in (from the engines status, no run of its own) and offers
 *     Choose New Folder… (VS Code's folder picker, style guide 2.5).
 *   - A picked folder is checked at once by `engines ollama-move --to FOLDER --dry-run` (read only: no download, no
 *     change). A refusal is shown in this card with its fix (7.11): Show Model Folders, Open Folder, Choose Another
 *     Folder…, Check Again or Finish Recovery, or one sentence when no button can clear it.
 *   - A ready check offers Move Ollama. Its click opens the inline confirmation bar in this card; only the
 *     confirmation's click runs the move with the owner go-ahead (download, signature check, install, restart).
 *   - A move that stopped part way (the status names it) offers Finish Recovery, confirmed the same way.
 *
 * Every word the screen shows is a key of dashboard/strings/engines.en.json; run labels and confirmations go through
 * ctx.t. No vscode import: tested without VS Code.
 */
import { CliStatus } from "../../checks/kinds/engines";
import { StatusLevel } from "../status";
import { ConfirmRequest, TabContext } from "../tab";
import { handleBlobsOp } from "./enginesBlobs";

/** The card's anchor: its run bar, confirmation and results render here. */
export const PROGRAM_ANCHOR = "program";
/** The ops this part handles. */
export const PROGRAM_OPS = ["programChoose", "programRecheck", "programAsk", "programRecover", "programOpen", "programModels"];
const KEY = "engines.program";

/** What a check or a move printed (engines-ollama-move.v1), only the fields this part reads. */
interface MoveDoc {
  state?: unknown; code?: unknown; summary?: unknown; target?: unknown; download?: unknown; recovered?: unknown;
}

/** A button: its op, its string key and its words. */
export interface ProgramButton { op: string; label: string; params?: Record<string, string>; args?: Record<string, string> }

/** The view of the part. */
export interface ProgramView {
  /** The folder the Ollama program is in. */
  folder: string;
  busy: "checking" | "working" | null;
  choose: ProgramButton;
  /** A move that stopped part way: the sentence's folders and Finish Recovery. */
  unfinished: null | { old: string; target: string; recover: ProgramButton };
  /** The check of the picked folder: the tool's sentence, whether it can go ahead, and the fixes beside it. */
  check: null | { target: string; ok: boolean; text: string; fixes: ProgramButton[] };
  /** Move Ollama, once the check is ready. */
  move: ProgramButton | null;
  /** The last move or recovery: the tool's sentence, its log, and the fixes of a failure. */
  outcome: null | { text: string; ok: boolean; logRef: string | null; fixes: ProgramButton[] };
  /** One marker for the card: attention for a refusal, failure or unfinished move (each with its fix here). */
  level: StatusLevel;
}

/** What the part keeps between clicks. */
interface Memory {
  phase: "idle" | "checking" | "working";
  target: string | null;
  check: { ok: boolean; text: string; code: string | null; download: string | null } | null;
  outcome: { text: string; ok: boolean; logRef: string | null; code: string | null; recovered: boolean | null } | null;
}

/** What a confirmation click carries back (kept by the host, never sent to the screen). */
export interface ProgramPending { kind: "program"; act: "move" | "recover"; target: string | null }

/** True for this part's pending data. */
export function isProgramPending(p: unknown): p is ProgramPending {
  return !!p && typeof p === "object" && (p as { kind?: unknown }).kind === "program";
}

/** An absolute Windows or POSIX path (a picker result is checked before it goes on a command line). */
const ABSOLUTE_PATH = /^(?:[a-zA-Z]:[\\/]|\/|\\\\)/;

/** Refusals whose fix is another folder: the button that opens the picker again. */
const TARGET_CODES = ["target_not_absolute", "target_same", "target_inside_old", "target_holds_old", "target_not_folder",
  "target_not_empty", "target_protected", "target_in_project", "target_in_store", "target_not_writable", "target_low_space"];
/** Refusals that clear by themselves or by the person outside this card: Check Again after the sentence's step. */
const WAIT_CODES = ["job_running", "model_loaded", "folders_busy", "download_low_space"];

function mem(ctx: TabContext): Memory {
  const held = ctx.memory[KEY] as Memory | undefined;
  if (held) {
    return held;
  }
  const fresh: Memory = { phase: "idle", target: null, check: null, outcome: null };
  ctx.memory[KEY] = fresh;
  return fresh;
}

/** The status document of the engines check, or null. */
function status(ctx: TabContext): CliStatus | null {
  const r = ctx.check<{ cli?: CliStatus }>("engines");
  return r?.ok && r.data?.cli ? r.data.cli : null;
}

/** The buttons that clear a refusal or failure *code*, in the order the card shows them. */
function fixesFor(code: string | null, ctx: TabContext): ProgramButton[] {
  if (code === "models_inside") {
    // The model folder tools of this same tab (Free up disk space) move a model folder out; the move never does.
    return [{ op: "programModels", label: "engines.program.show_models" }];
  }
  if (code === "other_files") {
    // Open the old folder in File Explorer (where the files are moved out by hand), then check again.
    return [...(ctx.revealFolder ? [{ op: "programOpen", label: "engines.blobs.open_folder" }] : []),
      { op: "programRecheck", label: "engines.program.check_again" }];
  }
  if (code && TARGET_CODES.includes(code)) {
    return [{ op: "programChoose", label: "engines.program.choose_other" }];
  }
  if (code && WAIT_CODES.includes(code)) {
    return [{ op: "programRecheck", label: "engines.program.check_again" }];
  }
  if (code === "unfinished" || code === "recover_needed") {
    return [{ op: "programRecover", label: "engines.program.recover" }];
  }
  // Download, signature and other failures: the same check again starts a fresh try with a fresh download.
  return code ? [{ op: "programRecheck", label: "engines.program.check_again" }] : [];
}

/** The part's view, or null when there is nothing to move (not Windows, or no Ollama program found). */
export function programView(ctx: TabContext): ProgramView | null {
  const cli = status(ctx);
  const folder = cli?.ollama_install?.install_dir || null;
  const pm = cli?.program_move;
  const unfinished = pm?.unfinished || null;
  // Only Windows can move the program; without a found install there is nothing to move (the Ollama row offers Install).
  if (!pm || !pm.windows || (!folder && !unfinished)) {
    return null;
  }
  const m = mem(ctx);
  const ready = !!m.check?.ok && !!m.target && !unfinished;
  const outcome = m.outcome ? { text: m.outcome.text, ok: m.outcome.ok, logRef: m.outcome.logRef,
    // A failed move that could not start the old copy again is cleared by Finish Recovery (the status shows it too).
    // An unfinished move has its own Finish Recovery line above, so the failure adds no second, conflicting button.
    fixes: m.outcome.ok || unfinished || m.outcome.recovered === false ? [] : fixesFor(m.outcome.code || "failed", ctx) } : null;
  const attention = !!unfinished || (!!m.check && !m.check.ok) || (!!outcome && !outcome.ok);
  return {
    folder: folder || unfinished?.old_dir || "",
    busy: m.phase === "idle" ? null : m.phase,
    choose: { op: "programChoose", label: "engines.program.choose" },
    unfinished: unfinished ? { old: unfinished.old_dir, target: unfinished.target,
      recover: { op: "programRecover", label: "engines.program.recover" } } : null,
    check: m.check && m.target ? { target: m.target, ok: m.check.ok, text: m.check.text,
      fixes: m.check.ok ? [] : fixesFor(m.check.code, ctx) } : null,
    move: ready ? { op: "programAsk", label: "engines.program.move", params: { size: m.check?.download || "" } } : null,
    outcome,
    level: attention ? "attention" : "ok",
  };
}

/** The tool's sentence of a run: its JSON summary, else the run's own line. */
function said(outcome: Awaited<ReturnType<TabContext["run"]>>): string {
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as MoveDoc;
  return typeof doc.summary === "string" && doc.summary ? doc.summary : outcome.message || outcome.summary;
}

/** Check *target* (read only, no go-ahead): the tool's sentence and whether Move Ollama can be offered. */
async function checkTarget(ctx: TabContext, target: string): Promise<void> {
  const m = mem(ctx);
  m.phase = "checking";
  m.target = target;
  m.check = null;
  m.outcome = null;
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Checking the new folder for Ollama"), script: "translate", auto: true,
    args: ["engines", "ollama-move", "--to", target, "--dry-run", "--format", "json"], log: "onFailure", resultInTab: true });
  m.phase = "idle";
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as MoveDoc;
  m.check = { ok: outcome.ok && doc.state === "ready", text: said(outcome),
    code: typeof doc.code === "string" ? doc.code : outcome.ok ? null : "failed",
    download: typeof doc.download === "string" ? doc.download : null };
  ctx.refresh();
}

/** Choose New Folder…: VS Code's folder picker on this click only, then the check. Every outcome leaves a line. */
async function choose(ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  if (!ctx.pickFile) {
    // The picker exists only inside VS Code; the sentence says where to go (a warning always carries its fix).
    m.check = { ok: false, text: ctx.t("The folder picker is not available here. Open Saropa Translate in VS Code to choose the folder."), code: null, download: null };
    m.target = m.target || "-";
    ctx.refresh();
    return;
  }
  const chosen = await ctx.pickFile({ title: ctx.t("Choose an empty or new folder for the Ollama program"),
    action: ctx.t("Use This Folder"), folders: true });
  if (!chosen) {
    // Cancelled: nothing changes, and the card keeps whatever it showed before.
    ctx.refresh();
    return;
  }
  if (!ABSOLUTE_PATH.test(chosen)) {
    m.target = chosen;
    m.check = { ok: false, text: ctx.t("Choose a folder by its full path."), code: "target_not_absolute", download: null };
    ctx.refresh();
    return;
  }
  await checkTarget(ctx, chosen);
}

/** The confirmation of Move Ollama or Finish Recovery, naming what will happen (style guide 7.3 and 7.4). */
function confirmRequest(ctx: TabContext, act: "move" | "recover"): ConfirmRequest | null {
  const m = mem(ctx);
  const cli = status(ctx);
  if (act === "recover") {
    const u = cli?.program_move?.unfinished;
    return u ? { anchor: PROGRAM_ANCHOR, action: ctx.t("Finish Recovery"),
      text: ctx.t("Stop Ollama and start it again from {new} if it was fully installed there, else from {old}.", { new: u.target, old: u.old_dir }),
      // Owner ruling: recovery only restarts Ollama from a folder that already exists, so the click acts at once.
      data: { kind: "program", act, target: null } satisfies ProgramPending, direct: true } : null;
  }
  // Only a target whose check said ready, with no unfinished move, can be confirmed.
  if (!m.target || !m.check?.ok || cli?.program_move?.unfinished) {
    return null;
  }
  return { anchor: PROGRAM_ANCHOR, action: ctx.t("Move Ollama"),
    text: ctx.t("Download the official Ollama installer ({size}), stop Ollama, install it in {new}, then start and check it. Model folders stay where they are; the old program files stay in {old}.",
      { size: m.check.download || "", new: m.target, old: cli?.ollama_install?.install_dir || "" }),
    // Owner ruling: the old program files are kept, so Move is reversible and the click acts at once; the card
    // already shows the chosen folder and its check result.
    data: { kind: "program", act, target: m.target } satisfies ProgramPending, direct: true };
}

/** Handle one of this part's ops; false when *op* is not one of them. */
export async function handleProgramOp(op: string, _args: unknown, ctx: TabContext): Promise<boolean> {
  if (!PROGRAM_OPS.includes(op)) {
    return false;
  }
  const m = mem(ctx);
  // One thing at a time in this card: a click while it works only redraws.
  if (m.phase !== "idle") {
    ctx.refresh();
    return true;
  }
  if (op === "programChoose") {
    await choose(ctx);
    return true;
  }
  if (op === "programRecheck") {
    if (m.target && ABSOLUTE_PATH.test(m.target)) {
      await checkTarget(ctx, m.target);
    } else {
      // No folder picked yet (a failure before any check): the picker is the way forward.
      await choose(ctx);
    }
    return true;
  }
  if (op === "programOpen") {
    const folder = status(ctx)?.ollama_install?.install_dir;
    if (folder && ctx.revealFolder) {
      await ctx.revealFolder(folder);
    }
    ctx.refresh();
    return true;
  }
  if (op === "programModels") {
    // The model folder tools are in this tab (Free up disk space): their read-only scan lists every folder.
    await handleBlobsOp("blobsScan", null, ctx);
    return true;
  }
  const request = confirmRequest(ctx, op === "programRecover" ? "recover" : "move");
  if (request) {
    ctx.askConfirm(request);
  }
  ctx.refresh();
  return true;
}

/** Run a confirmed move or recovery (called from the controller's confirm(), so the owner go-ahead applies). */
export async function runProgramPending(p: ProgramPending, ctx: TabContext): Promise<void> {
  const m = mem(ctx);
  // The confirmed target must still be the checked one: a token can never redirect a move.
  if (m.phase !== "idle" || (p.act === "move" && (!p.target || p.target !== m.target || !m.check?.ok))) {
    ctx.refresh();
    return;
  }
  m.phase = "working";
  m.outcome = null;
  ctx.refresh();
  const args = p.act === "move" ? ["engines", "ollama-move", "--to", p.target!, "--format", "json"]
    : ["engines", "ollama-move", "--recover", "--format", "json"];
  const outcome = await ctx.run({ label: p.act === "move" ? ctx.t("Moving the Ollama program") : ctx.t("Finishing the Ollama move"),
    // Moving the program needs no running server.
    script: "translate", args, ownerGo: true, repeat: "never", log: "always", resultInTab: true });
  m.phase = "idle";
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as MoveDoc;
  const code = typeof doc.code === "string" ? doc.code : outcome.ok ? null : "failed";
  m.outcome = { text: said(outcome), ok: outcome.ok, logRef: outcome.log ? ctx.ref(outcome.log) : null,
    code: code === "recover" ? "recover_needed" : code, recovered: typeof doc.recovered === "boolean" ? doc.recovered : null };
  if (outcome.ok) {
    // Done: the check is spent (the folder now holds Ollama), and the status reads the new folder.
    m.check = null;
    m.target = null;
  }
  // A stopped or failed run may leave an unfinished move: the status names it with Finish Recovery.
  ctx.requestCheck("engines", "Ollama program folder");
  ctx.refresh();
}

/** Fix (audit G4): a failed click must not leave the program card checking or working; the failure hook calls this. */
export function releaseProgramBusy(ctx: TabContext): void {
  mem(ctx).phase = "idle";
}
