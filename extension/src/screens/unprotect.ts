/*
 * "Remove protection", the button beside the read-only reason, and its Undo. Offered only for a folder the
 * person added to the protected list: a name protected in code and the PC variable cannot be changed here.
 * It is the same removal as Folder Settings (`settings set shared protected_folders`). Reversible, so it runs
 * on the click with Undo and no confirmation. No vscode import: tested without VS Code.
 */
import { TabContext } from "./tab";
import { protectedFolderOf } from "./approval";

export const UNPROTECT_OP = "unprotectFolder";
export const UNDO_UNPROTECT_OP = "undoUnprotect";

/** The line the screen draws in the clicked card (host.js). `undo` is the button's words while Undo stands. */
export interface ProtectionLine {
  text: string;
  tone: "ok" | "bad" | "neutral";
  undo?: string;
}

interface Held {
  line: ProtectionLine;
  /** The list entries the click took out; Undo adds exactly these back. */
  removed: string[];
}

const MEMORY = "unprotect";

/** The line of this tab, or null when the person has not used the button. */
export function protectionLine(ctx: TabContext): ProtectionLine | null {
  const held = ctx.memory[MEMORY] as Held | undefined;
  if (!held) {
    return null;
  }
  // A second added folder can cover the project. Worked out on every draw, because only the recheck after the
  // click names it; until then the tool still names the removed folder, which is not "still protected".
  const other = protectedFolderOf(ctx);
  if (other && held.line.tone === "ok" && held.removed.length && !held.removed.some((f) => norm(f) === norm(other))) {
    return { tone: "neutral", undo: held.line.undo, text: ctx.t(
      "Protection removed from {folder}. This project is still read-only because {other} is also protected. To change it, press Remove protection beside that reason.",
      { folder: held.removed.join(", "), other }) };
  }
  return held.line;
}

/** Case, slashes and a trailing separator differ on Windows for one folder. */
function norm(folder: string): string {
  return folder.trim().replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
}

/**
 * Change the saved list. It is read fresh each time, so a folder added elsewhere since the screen was drawn
 * (or since the removal, for Undo) is never overwritten. Returns the reason on failure, else the entries taken out.
 */
async function change(ctx: TabContext, edit: (saved: string[]) => string[]): Promise<{ removed: string[] } | { reason: string }> {
  try {
    const shown = await ctx.run({ label: ctx.t("Saving settings"), script: "translate",
      args: ["settings", "show", "--json"], log: "onFailure", resultInTab: true });
    const value = (shown.json as { effective?: Record<string, { value?: unknown }> } | null)?.effective?.B60?.value;
    // Without the current list, writing one would drop every other protected folder.
    if (!shown.ok || !Array.isArray(value)) {
      return { reason: shown.message || shown.summary };
    }
    const saved = value.filter((f): f is string => typeof f === "string");
    const next = edit(saved);
    const done = await ctx.run({ label: ctx.t("Saving settings"), script: "translate",
      args: ["settings", "set", "shared", "protected_folders", JSON.stringify(next)], log: "always", resultInTab: true });
    return done.ok ? { removed: saved.filter((f) => !next.includes(f)) } : { reason: done.message || done.summary };
  } catch (err) {
    // A run that throws still ends in the card; the full error goes to the log.
    ctx.log?.(`protected folders not saved: ${String((err as Error)?.message || err)}`);
    return { reason: ctx.t("The tool could not be run.") };
  }
}

/** Keep the outcome in the tab, then run the checks that say whether the project is read-only. */
function settle(ctx: TabContext, held: Held): void {
  ctx.memory[MEMORY] = held;
  ctx.requestCheck("settings", "protected folders changed");
  ctx.requestCheck("review", "protected folders changed");
  ctx.refresh();
}

/** One of the two clicks. The screen sends no path: the folder is the tool's own `protected_by`. */
export async function handleProtection(op: string, ctx: TabContext): Promise<void> {
  const held = ctx.memory[MEMORY] as Held | undefined;
  const link = ctx.t("[Folder Settings](tab:settings)");
  if (op === UNDO_UNPROTECT_OP) {
    if (!held?.removed.length) {
      ctx.refresh();
      return;
    }
    const back = held.removed;
    const result = await change(ctx, (saved) => [...saved, ...back.filter((f) => !saved.some((s) => norm(s) === norm(f)))]);
    // A failed Undo keeps its button, so it can be pressed again.
    settle(ctx, "reason" in result
      ? { removed: back, line: { tone: "bad", undo: ctx.t("Undo"),
        text: ctx.t("Undo did not work. {reason} Press Undo again, or add the folder in {link}.", { reason: result.reason, link }) } }
      : { removed: [], line: { tone: "ok", text: ctx.t("Undone: {folder} is protected again.", { folder: back.join(", ") }) } });
    return;
  }
  const folder = protectedFolderOf(ctx);
  if (!folder) {
    ctx.refresh();
    return;
  }
  const result = await change(ctx, (saved) => saved.filter((f) => norm(f) !== norm(folder)));
  if ("reason" in result) {
    settle(ctx, { removed: [], line: { tone: "bad",
      text: ctx.t("Protection was not removed. {reason} Try again, or remove the folder in {link}.", { reason: result.reason, link }) } });
    return;
  }
  // Nothing taken out: already removed elsewhere, so the recheck alone redraws the screen.
  if (!result.removed.length) {
    settle(ctx, held ?? { removed: [], line: { tone: "neutral", text: ctx.t("{folder} is no longer protected.", { folder }) } });
    return;
  }
  settle(ctx, { removed: result.removed, line: { tone: "ok", undo: ctx.t("Undo"),
    text: ctx.t("Protection removed from {folder}.", { folder }) } });
}
