/*
 * Engine tab, Export Settings (`engines export-settings`): writes every engine setting to one JSON file under the tool's
 * data folder and then raises a toast with the file's path and two buttons (Copy Path, Copy JSON).
 *
 * The file holds the engine settings with their defaults, what was saved, the model choices and only whether each
 * online engine has an access code; no secret is ever written (hub.engines.settings_export redacts).
 *
 * The click is never silent: the card says "Exporting" while the tool runs, then either where the file is (the path is
 * a link, the host links a path that exists) or what failed, why and what to do. A failure is said in this card, never in
 * a banner or toast. The toast is added to a success; the card's sentence stays so a closed toast loses nothing.
 *
 * No vscode import: tested without VS Code (the host's toast sits behind TabContext.exportedFile).
 */
import { TabContext } from "../tab";

/** The card this part lives in (its run bar and result render here). */
export const EXPORT_ANCHOR = "exportSettings";
/** The op this part handles. */
export const EXPORT_OPS = ["exportSettings"];
const KEY = "engines.exportSettings";

/** What the card shows after a click: the sentence, whether it worked, and the log when one was written. */
export interface ExportOutcome { text: string; ok: boolean; logRef: string | null }

/** The part's view: the busy flag and the last result. */
export interface ExportView { busy: boolean; outcome: ExportOutcome | null }

/** What the part keeps between clicks. */
interface Memory { busy: boolean; outcome: ExportOutcome | null }

function mem(ctx: TabContext): Memory {
  const held = ctx.memory[KEY] as Memory | undefined;
  if (held) {
    return held;
  }
  const fresh: Memory = { busy: false, outcome: null };
  ctx.memory[KEY] = fresh;
  return fresh;
}

/** What `engines export-settings --format json` printed (`engines-settings-export-result.v1`), the fields read here. */
interface ExportDoc { file?: unknown; summary?: unknown }

/** The view for the screen. */
export function exportView(ctx: TabContext): ExportView {
  const m = mem(ctx);
  return { busy: m.busy, outcome: m.outcome };
}

/** Busy is always released after a failed click, so the button can be pressed again (audit G4). */
export function releaseExportBusy(ctx: TabContext): void {
  mem(ctx).busy = false;
}

/** Handle Export Settings; false when *op* is not this part's. */
export async function handleExportOp(op: string, _args: unknown, ctx: TabContext): Promise<boolean> {
  if (!EXPORT_OPS.includes(op)) {
    return false;
  }
  const m = mem(ctx);
  // One export at a time: a second click while the first runs only redraws (the card already shows "Exporting").
  if (m.busy) {
    ctx.refresh();
    return true;
  }
  m.busy = true;
  m.outcome = null;
  ctx.refresh();
  let outcome: Awaited<ReturnType<TabContext["run"]>>;
  try {
    outcome = await ctx.run({ label: ctx.t("Exporting engine settings"), script: "translate",
      args: ["engines", "export-settings", "--format", "json"], log: "onFailure", resultInTab: true });
  } catch (err) {
    // A rejected run must not leave the card busy; the failure is said here with what to do.
    m.busy = false;
    m.outcome = { text: ctx.t("Engine settings were not exported: the step could not run ({reason}). Press Export Settings again; if it keeps failing, restart the window.",
      { reason: err instanceof Error ? err.message : String(err) }), ok: false, logRef: null };
    ctx.refresh();
    return true;
  }
  m.busy = false;
  const doc = (outcome.json && typeof outcome.json === "object" ? outcome.json : {}) as ExportDoc;
  const file = typeof doc.file === "string" && doc.file ? doc.file : null;
  if (outcome.ok && file) {
    m.outcome = { text: ctx.t("Engine settings saved to {file}.", { file }), ok: true, logRef: null };
    // The toast (Copy Path, Copy JSON) is the host's; it never blocks this click, and the card's line stays.
    ctx.exportedFile?.(file);
  } else {
    // The tool's own sentence (what failed, why, what to do) when it sent one; else a plain fallback with the log.
    const said = typeof doc.summary === "string" && doc.summary ? doc.summary
      : ctx.t("Engine settings were not exported: the step stopped before finishing. Press Export Settings again.");
    m.outcome = { text: said, ok: false, logRef: outcome.log ? ctx.ref(outcome.log) : null };
  }
  ctx.refresh();
  return true;
}
