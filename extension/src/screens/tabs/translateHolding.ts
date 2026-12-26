/*
 * The Translate home's card for the holding file: texts a stopped run translated but did not save (Save Them Now),
 * and a holding file that cannot be read (Set Aside and Start Fresh). Each warning carries its fix in the same card
 * (UI style guide 7.11), and the result, progress and Undo show there too (7.14).
 *
 * Both fixes run on one click. Saving keeps a backup and offers Undo; setting the file aside renames it and writes
 * nothing into the project. Neither loads a model.
 *
 * No vscode import: tested without VS Code.
 */
import { HoldingStatus } from "../../checks/kinds/holding";
import { ApprovalState, approvalRefusal, approvalState } from "../approval";
import { TabContext } from "../tab";
import { UndoLine, backupRunOf, clearUndo, offerUndo, undoLine } from "../undo";

/** The card (data-anchor) of the holding card: its run bar, result and Undo show there. */
export const HOLDING_ANCHOR = "holding";
/** The one-click key of Save Them Now. */
export const HOLDING_WRITE_KEY = "holdingWrite";
/** The one-click key of Set Aside and Start Fresh. */
export const HOLDING_ASIDE_KEY = "holdingAside";

/** What the two buttons' one-click tokens carry back to confirm(). */
export type HoldingData = { kind: "holdingWrite" } | { kind: "holdingAside" };

/** A one-click button's token, and busy while its click is acted on. */
export interface HoldingButton {
  token: string;
  busy?: true;
}

/** The card as the screen draws it. */
export interface HoldingView {
  /** How many translated texts a stopped run left unsaved; 0 when none. */
  unsaved: number;
  /** Save Them Now; null when changes to the project are not allowed (the card then offers Allow Changes). */
  write: HoldingButton | null;
  /** Set when the holding file cannot be read: why, the file (drawn as a link), and Set Aside and Start Fresh. */
  damaged: { file: string; reason: string; aside: HoldingButton | null } | null;
  /** The last click's result when it has no Undo line of its own. */
  // "neutral": the read-only sentence, a plain fact that nothing can clear.
  line: { tone: "ok" | "bad" | "neutral"; text: string; logRef?: string } | null;
  /** Undo of the last Save Them Now, or how that Undo ended. */
  undo: UndoLine | null;
}

/** True for the data of one of the two buttons' clicks. */
export function isHoldingData(data: unknown): data is HoldingData {
  const kind = (data as { kind?: unknown } | null)?.kind;
  return kind === "holdingWrite" || kind === "holdingAside";
}

/** The holding check's data, or the last good data while a recheck fails; null before the first result. */
function status(ctx: TabContext): HoldingStatus | null {
  const check = ctx.check<HoldingStatus>("holding");
  return check ? (check.ok ? check.data : check.lastGood?.data ?? null) : null;
}

/** A one-click button, or null on a host that issues no tokens (a button there could not act). */
function button(ctx: TabContext, key: string, data: HoldingData): HoldingButton | null {
  if (!ctx.oneClick) {
    return null;
  }
  const busy = ctx.oneClickStatus ? ctx.oneClickStatus(key).busy : false;
  return { token: ctx.oneClick(key, data), ...(busy ? { busy: true as const } : {}) };
}

/** The card, or null when there is nothing to say. */
export function holdingView(ctx: TabContext): HoldingView | null {
  const data = status(ctx);
  const damaged = data?.error ?? null;
  const unsaved = damaged ? 0 : data?.waiting.length ?? 0;
  const line = (ctx.memory.holdingLine as HoldingView["line"] | undefined) ?? null;
  const undo = undoLine(ctx, HOLDING_ANCHOR);
  // Nothing waiting, nothing broken and no click to answer: no card at all.
  if (!unsaved && !damaged && !line && !undo) {
    return null;
  }
  return {
    unsaved,
    write: unsaved && approvalState(ctx) === "ok_or_unknown" ? button(ctx, HOLDING_WRITE_KEY, { kind: "holdingWrite" }) : null,
    damaged: damaged ? { file: damaged.file, reason: damaged.message,
      aside: button(ctx, HOLDING_ASIDE_KEY, { kind: "holdingAside" }) } : null,
    line, undo,
  };
}

/** Run the clicked fix. Only a redeemed click gets here (the tab's confirm checks it). */
export async function runHoldingFix(ctx: TabContext, data: HoldingData): Promise<void> {
  const found = status(ctx);
  // The card's data went away between the draw and the click: the redraw is the click's outcome.
  if (!found) {
    ctx.refresh();
    return;
  }
  // An old result must not read as the answer to this click.
  delete ctx.memory.holdingLine;
  if (data.kind === "holdingAside") {
    await setAside(ctx, found.project);
  } else {
    await save(ctx, found);
  }
  ctx.requestCheck("holding", "holding card");
  ctx.refresh();
}

/** Save Them Now: `holding <project> --write --json`, then Undo of exactly that backup run. */
async function save(ctx: TabContext, found: HoldingStatus): Promise<void> {
  // Checked again at the click: the approval may have changed since the card was drawn.
  const approval = approvalState(ctx);
  if (approval !== "ok_or_unknown") {
    ctx.memory.holdingLine = { tone: approval === "read_only" ? "neutral" : "bad",
      text: approvalRefusal(ctx, approval as Exclude<ApprovalState, "ok_or_unknown">) };
    return;
  }
  const locales = [...new Set(found.waiting.map((w) => w.locale))];
  clearUndo(ctx, HOLDING_ANCHOR);
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Saving the translated texts"), script: "translate",
    args: ["holding", found.project, "--write", "--json"], writesProject: true, writesLocales: locales,
    log: "onFailure", resultInTab: true });
  const logRef = outcome.log ? ctx.ref(outcome.log) : undefined;
  if (!outcome.ok) {
    // The tool's own sentence says why and what to do.
    ctx.memory.holdingLine = { tone: "bad", text: outcome.message || outcome.summary, ...(logRef ? { logRef } : {}) };
    return;
  }
  const rows = (outcome.json as { outcomes?: { outcome?: unknown }[] } | null)?.outcomes ?? [];
  const count = (what: string) => rows.filter((r) => r.outcome === what).length;
  const written = count("written");
  const held = count("parked");
  const skipped = count("refused");
  const parts = [written === 1 ? ctx.t("1 text saved.") : ctx.t("{count} texts saved.", { count: written })];
  // Held texts are listed on Problems with their own fixes.
  if (held) {
    parts.push(held === 1 ? ctx.t("1 text failed a check and is listed under [Problems](tab:problems).")
      : ctx.t("{count} texts failed a check and are listed under [Problems](tab:problems).", { count: held }));
  }
  // Skipped texts changed since they were translated, so the next run translates them again.
  if (skipped) {
    parts.push(skipped === 1 ? ctx.t("1 text changed since, so the next run translates it again.")
      : ctx.t("{count} texts changed since, so the next run translates them again.", { count: skipped }));
  }
  const text = parts.join(" ");
  const run = backupRunOf(outcome.json);
  // With a backup run the Undo line carries the result, so it is said once.
  if (run) {
    offerUndo(ctx, HOLDING_ANCHOR, { run, project: found.project, text,
      done: ctx.t("Undone: the translations are back as they were before they were saved."),
      recheck: ["flutter", "review", "holding"], locales });
  } else {
    ctx.memory.holdingLine = { tone: "ok", text };
  }
  ctx.requestCheck("flutter", "holding saved");
  ctx.requestCheck("review", "holding saved");
}

/** Set Aside and Start Fresh: `holding <project> --set-aside --json`. The old file is renamed, never deleted. */
async function setAside(ctx: TabContext, project: string): Promise<void> {
  ctx.refresh();
  const outcome = await ctx.run({ label: ctx.t("Setting the damaged file aside"), script: "translate",
    args: ["holding", project, "--set-aside", "--json"], log: "onFailure", resultInTab: true });
  const logRef = outcome.log ? ctx.ref(outcome.log) : undefined;
  if (!outcome.ok) {
    ctx.memory.holdingLine = { tone: "bad", text: outcome.message || outcome.summary, ...(logRef ? { logRef } : {}) };
    return;
  }
  const moved = (outcome.json as { moved_to?: unknown } | null)?.moved_to;
  // The path is in the sentence so the screen draws it as a link.
  ctx.memory.holdingLine = { tone: "ok", text: typeof moved === "string" && moved
    ? ctx.t("The old file is kept as {file}. The next run starts a new one.", { file: moved })
    : ctx.t("The next run starts a new file.") };
}
