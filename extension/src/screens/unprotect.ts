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

/** One line the screen draws in the clicked card (host.js). `undo` is the button's words while Undo stands. */
export interface ProtectionLine {
  /** Sent back by the line's own Undo, so it restores that removal and no other. */
  id: number;
  text: string;
  tone: "ok" | "bad" | "neutral";
  undo?: string;
}

interface Held {
  line: ProtectionLine;
  /** The list entries this click took out; its Undo adds exactly these back. Empty: nothing to undo. */
  removed: string[];
}

const MEMORY = "unprotect";

/** This tab's lines, oldest first. */
function heldLines(ctx: TabContext): Held[] {
  return (ctx.memory[MEMORY] as Held[] | undefined) ?? [];
}

/** The lines of this tab, one per removal; null when the person has not used the button. */
export function protectionLines(ctx: TabContext): ProtectionLine[] | null {
  const all = heldLines(ctx);
  if (!all.length) {
    return null;
  }
  // Another added folder can cover the project. Worked out on every draw, because only the recheck after the
  // click names it; until then the tool still names a removed folder, which is not "still protected".
  const other = protectedFolderOf(ctx);
  const gone = all.flatMap((h) => h.removed);
  const still = other && !gone.some((f) => norm(f) === norm(other)) ? other : null;
  // Said once, on the newest removal that stands: the same sentence on every line would repeat one fact.
  const newest = [...all].reverse().find((h) => h.removed.length && h.line.tone === "ok");
  return all.map((h) => (still && h === newest
    ? { ...h.line, tone: "neutral" as const, text: ctx.t(
      "Protection removed from {folder}. This project is still read-only because {other} is also protected. To change it, press Remove protection beside that reason.",
      { folder: h.removed.join(", "), other: still }) }
    : h.line));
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

/** Store the tab's lines, then run the checks that say whether the project is read-only. */
function settle(ctx: TabContext, lines: Held[]): void {
  ctx.memory[MEMORY] = lines;
  ctx.requestCheck("settings", "protected folders changed");
  ctx.requestCheck("review", "protected folders changed");
  ctx.refresh();
}

/** Add one removal's outcome under the earlier ones. */
function add(ctx: TabContext, removed: string[], line: Omit<ProtectionLine, "id">): void {
  // Read after the run, not before it: another click may have added its line meanwhile. Lines with nothing left
  // to undo (a failure, "Undone") are old news and go; so does a line for a folder this click removed again.
  const kept = heldLines(ctx).filter((h) => h.removed.length && !h.removed.some((f) => removed.includes(f)));
  const id = heldLines(ctx).reduce((max, h) => Math.max(max, h.line.id), 0) + 1;
  settle(ctx, [...kept, { removed, line: { id, ...line } }]);
}

/**
 * One of the two clicks. The screen sends no path: the folder is the tool's own `protected_by`, and Undo names
 * its line by `args.id`.
 */
export async function handleProtection(op: string, ctx: TabContext, args?: unknown): Promise<void> {
  const link = ctx.t("[Folder Settings](tab:settings)");
  if (op === UNDO_UNPROTECT_OP) {
    const id = (args as { id?: unknown } | null | undefined)?.id;
    const held = heldLines(ctx).find((h) => h.line.id === id);
    if (!held?.removed.length) {
      ctx.refresh();
      return;
    }
    const back = held.removed;
    const result = await change(ctx, (saved) => [...saved, ...back.filter((f) => !saved.some((s) => norm(s) === norm(f)))]);
    // A failed Undo keeps its button, so it can be pressed again. Only the clicked line changes.
    const next: Held = "reason" in result
      ? { removed: back, line: { id: held.line.id, tone: "bad", undo: ctx.t("Undo"),
        text: ctx.t("Undo did not work. {reason} Press Undo again, or add the folder in {link}.", { reason: result.reason, link }) } }
      : { removed: [], line: { id: held.line.id, tone: "ok",
        text: ctx.t("Undone: {folder} is protected again.", { folder: back.join(", ") }) } };
    settle(ctx, heldLines(ctx).map((h) => (h.line.id === held.line.id ? next : h)));
    return;
  }
  const folder = protectedFolderOf(ctx);
  if (!folder) {
    ctx.refresh();
    return;
  }
  const result = await change(ctx, (saved) => saved.filter((f) => norm(f) !== norm(folder)));
  if ("reason" in result) {
    add(ctx, [], { tone: "bad",
      text: ctx.t("Protection was not removed. {reason} Try again, or remove the folder in {link}.", { reason: result.reason, link }) });
    return;
  }
  // Nothing taken out: already removed elsewhere, so the recheck alone redraws the screen.
  if (!result.removed.length) {
    if (heldLines(ctx).length) {
      settle(ctx, heldLines(ctx));
    } else {
      add(ctx, [], { tone: "neutral", text: ctx.t("{folder} is no longer protected.", { folder }) });
    }
    return;
  }
  add(ctx, result.removed, { tone: "ok", undo: ctx.t("Undo"), text: ctx.t("Protection removed from {folder}.", { folder }) });
}
