/*
 * The shared Undo of reversible actions (UI plan 6b and 9.8; owner ruling: a reversible action runs on its
 * click, keeps a backup, and offers "Undo" in the same card; only what cannot be undone keeps a confirm).
 *
 * A tab whose write keeps a backup run hands it here with offerUndo(card, ...). The card then shows one line
 * with a gray Undo button (dashboard kit.undoLine), whose one-click token comes back through the tab's
 * confirm(); the tab passes data that isUndoData() recognizes to runUndo(). Undo itself is the tool's own
 * `restore <project> --run ID --apply --json`: it puts the backup back only while the files are still what
 * the run left, so a later change is never overwritten (the tool refuses and says what to do).
 *
 * Why one module: before this, only Problems had an Undo, for two actions, written into that tab alone. A
 * confirm may be removed only where a verified backup and a working Undo exist, so every tab that drops one
 * uses this same, tested path rather than its own copy.
 *
 * No vscode import: tested without VS Code.
 */
import { CheckKind } from "../checks/types";
import { TabContext, TabRunRequest } from "./tab";
import { approvalRefusal, approvalState, oneClickExtras } from "./approval";

/** What a reversible write leaves behind for its Undo. */
export interface UndoOffer {
  /** The backup run the tool named (`backup_run`, restore.v1); Undo restores exactly this run. */
  run: string;
  /** The project argument the write was given (its registered name), so Undo names the same project. */
  project: string;
  /** The line beside Undo while it is offered ("The Flutter text list was updated. A backup is kept."). */
  text: string;
  /** The line after a successful Undo ("Undone: the Flutter text list is back as it was."). */
  done: string;
  /** The checks to run again after an Undo, so the card shows the restored state. */
  recheck: CheckKind[];
  /**
   * Set for a write of a person's own text (Save Text, Import Corrections): that write protects the text it
   * wrote, and restore leaves a protected text alone unless told otherwise. Undo takes back exactly the text
   * the run wrote (restore refuses when it changed since), so it may include it (--include-protected).
   */
  includeProtected?: true;
  /**
   * Languages whose translation files the undone write changed, so Undo declares writing them back (their rows
   * show the run, and the automatic commit follows). "all": the write named no list (a regional run of every
   * version), so every language is declared. Absent: Undo restores no translation file.
   */
  locales?: string[] | "all";
  /**
   * The `translate` command that takes this write back, for a write that keeps its backup somewhere other than a
   * backup run (the issue history: `issues undo <folder> N --event ID --json`). Absent: `restore --run`. Such a
   * command writes only the tool's own records, never the project, so it needs no write approval; it must refuse
   * (an `ok: false` document with its `reason`) when the record changed after the write, as restore does.
   */
  command?: string[];
  /**
   * Several such commands, run in order, for one write that reached several projects (Review's Approve in the
   * every-project view: one `levels undo <project> --action-id ID` per project it wrote to). Each that is done
   * leaves the list; a refusal for good drops its own command and the others still run; any other failure stops
   * and keeps the rest for another press. Same contract as `command`.
   */
  commands?: string[][];
  /**
   * The done line worded from what the Undo commands answered (their JSON documents, one per command run), for a
   * write whose Undo may take back less than it wrote (fix, code review: Review's Approve said "N texts are no
   * longer approved" for texts whose level never changed). null or absent: `done`.
   */
  doneOf?: (docs: readonly unknown[]) => string | null;
  /**
   * The sentence for each refusal code a command answers in `refused_reason` without words of its own (the saved
   * translations' Undo), so the card says it in the screen's language. Absent: the tool's own sentence.
   */
  refusals?: Record<string, string>;
  /**
   * Set for a write that changed only the tool's own copy of the project's settings (Overview's Remove Language,
   * Add to Settings, Add All). That write needs no approval, and restore asks none for its run either
   * (`file_undo.touches_project`), so Undo must not ask for one: an unapproved project would otherwise get
   * "Allow changes first" for an Undo the tool would carry out.
   */
  toolCopyOnly?: true;
  /**
   * Undo This Run (UX redesign W7): every backup run of one translation run or redo, newest first. A paused and
   * resumed run writes each part under its own backup run, so one Undo takes back every part, the newest first (a
   * later part's files are what the earlier part's restore expects to find). Absent: the one run `run` names.
   * Each part that is taken back leaves the list, so a refused part keeps itself and the older ones for a retry.
   */
  parts?: string[];
  /**
   * Set when the parts are redo runs: each is taken back by `redo restore <project> --run ID` (the redo journal's
   * old values), not `restore --run ID`, since a redo writes its old values to the journal rather than a backup.
   */
  redo?: true;
  /**
   * The write went into a project that is not open here (Status). The open project's approval does not apply, and
   * nothing of the open project is declared as written; the tool's own write gate answers for that project.
   */
  otherProject?: true;
}

/** What the Undo button's one-click token carries back to the tab's confirm(). */
export interface UndoData {
  kind: "undo";
  card: string;
  run: string;
}

/** The Undo line of a card as the screen draws it (kit.undoLine). */
export interface UndoLine {
  text: string;
  tone: "neutral" | "ok" | "bad";
  /** The Undo button's token; null when there is nothing left to undo (only the result line shows). */
  token: string | null;
  /** Present while the Undo click is being acted on: the button waits. */
  busy?: true;
  /** A failed Undo's log, for Open Log; absent otherwise. */
  logRef?: string;
  /** The button's words when not the plain "Undo" (W7: "Undo This Run" for an offer of a run's parts). */
  label?: string;
}

/** What one card keeps: the offer while it stands, and the result of the last Undo. */
interface Held {
  offer: UndoOffer | null;
  result: { tone: "ok" | "bad" | "neutral"; text: string; logRef?: string } | null;
}

/** The ctx.memory key of every card's Undo; cleared with the rest of memory on a project change. */
const MEMORY = "sharedUndo";

/** The one-click key of a card's Undo button. */
export function undoKey(card: string): string {
  return `undo:${card}`;
}

/** Every card's Undo of this tab, made on first use. */
function held(ctx: TabContext): Record<string, Held> {
  const all = (ctx.memory[MEMORY] as Record<string, Held> | undefined) || {};
  ctx.memory[MEMORY] = all;
  return all;
}

/**
 * Offer Undo for a write that just finished in `card`. It replaces the card's earlier offer and result: the
 * newest write is the one Undo takes back, and an older run's Undo would be refused anyway (its files changed).
 */
export function offerUndo(ctx: TabContext, card: string, offer: UndoOffer): void {
  held(ctx)[card] = { offer, result: null };
  // The backup clean-up must not remove a backup an Undo on screen still points to (every tab's offers, not only
  // the tab that asks), so the runs are noted here for the session.
  for (const run of offer.parts ?? [offer.run]) {
    standing.add(`${offer.project}/${run}`);
  }
}

/** Every "project/run" an Undo was offered for in this session; these backups are never cleaned up. */
const standing = new Set<string>();

/**
 * The backups an Undo may still point to, as "project/run" (the tool's `backups --keep-run`). A name that is not a
 * safe folder name (a redo run, a project argument that is a path) is left out: the tool would refuse the whole
 * command for it, and such a name is not a backup folder anyway.
 */
export function standingBackupRuns(): string[] {
  return [...standing].filter((name) => /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\/[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(name));
}

/** A card's standing Undo offer, or null: a new write that joins it keeps the older runs (Fix All). */
export function standingOffer(ctx: TabContext, card: string): Readonly<UndoOffer> | null {
  return held(ctx)[card]?.offer ?? null;
}

/** The backup run a card's standing Undo offer restores, or null when the card offers no Undo now. */
export function offeredRun(ctx: TabContext, card: string): string | null {
  return held(ctx)[card]?.offer?.run ?? null;
}

/** Forget a card's Undo (a new write of the card is starting, so the old line no longer applies). */
export function clearUndo(ctx: TabContext, card: string): void {
  delete held(ctx)[card];
}

/**
 * Take a card's Undo off the screen while a new write of the card starts, and return what puts it back. Fix (finish
 * review): the run panel cleared Undo This Run before a translation start that could still be refused (another model
 * run goes), so a refused start, which wrote nothing, lost the earlier run's Undo for good. The caller puts it back
 * when the start was refused; a newer offer made in the meantime is never overwritten.
 */
export function setAsideUndo(ctx: TabContext, card: string): () => void {
  const prior = held(ctx)[card];
  delete held(ctx)[card];
  return () => {
    // Nothing was held, or the card already has a newer offer or result: nothing to put back.
    if (prior && !held(ctx)[card]) {
      held(ctx)[card] = prior;
    }
  };
}

/** The Undo line a card shows now, or null when it has none. Issues the button's token while an offer stands. */
export function undoLine(ctx: TabContext, card: string): UndoLine | null {
  const h = held(ctx)[card];
  if (!h) {
    return null;
  }
  // An offer without a host that issues tokens cannot be clicked, so it is not drawn as a button.
  if (h.offer && ctx.oneClick) {
    const key = undoKey(card);
    const data: UndoData = { kind: "undo", card, run: h.offer.run };
    // A failed Undo keeps its offer (a fixed cause can be tried again), and its sentence replaces the offer's.
    const failed = h.result && h.result.tone !== "ok" ? h.result : null;
    return { text: failed ? failed.text : h.offer.text, tone: failed ? failed.tone : "neutral", token: ctx.oneClick(key, data),
      ...(oneClickExtras(ctx, key).busy ? { busy: true as const } : {}),
      ...(h.result?.logRef ? { logRef: h.result.logRef } : {}),
      // W7: an Undo of every part of a run says so, since it takes back more than the last part.
      ...(h.offer.parts ? { label: ctx.t("Undo This Run") } : {}) };
  }
  // Nothing left to undo: the last result stays as a plain line until the next write of the card.
  return h.result ? { text: h.result.text, tone: h.result.tone, token: null, ...(h.result.logRef ? { logRef: h.result.logRef } : {}) } : null;
}

/** True for the data of an Undo button's click (UndoData), so a tab's confirm() can hand it here. */
export function isUndoData(data: unknown): data is UndoData {
  const d = data as Partial<UndoData> | null;
  return !!d && d.kind === "undo" && typeof d.card === "string" && typeof d.run === "string";
}

/** The backup run a write's JSON document names (`backup_run`), or null when it names none. */
export function backupRunOf(json: unknown): string | null {
  const run = (json as { backup_run?: unknown } | null)?.backup_run;
  return typeof run === "string" && run ? run : null;
}

/** The `restore` run of a single-run Undo. */
function restoreRequest(ctx: TabContext, offer: UndoOffer): TabRunRequest {
  const request = { label: ctx.t("Undoing"), script: "translate" as const,
    args: ["restore", offer.project, "--run", offer.run, "--apply", ...(offer.includeProtected ? ["--include-protected"] : []), "--json"],
    log: "onFailure" as const, resultInTab: true };
  // Another project's files: nothing of the open project is written, so nothing of it is declared.
  if (offer.otherProject) {
    return request;
  }
  // Undo writes the project's files back: the languages the offer names, else no translation file (the list, a
  // config). Fix: safe fixes' Undo declared none, so its restored files were never committed.
  return { ...request, writesProject: true, writesLocales: offer.locales ?? [] };
}

/**
 * Undo after its button's click: runs `restore --run ID --apply --json` for the card's offer and leaves the
 * outcome in the card. Done, or refused for good (changed since, already undone, bad backup): the offer goes.
 * Failed for a reason that can be fixed (the project's approval, a file held open): the offer stays, with
 * the tool's sentence and the log.
 */
export async function runUndo(ctx: TabContext, data: UndoData): Promise<void> {
  const h = held(ctx)[data.card];
  // Only a real click on the offer the card still shows may undo; an older token's run is not this offer.
  if (!ctx.clicked || !h?.offer || h.offer.run !== data.run) {
    ctx.refresh();
    return;
  }
  await applyOffer(ctx, data.card, h.offer);
}

/**
 * A card's standing Undo, run as one part of a larger Undo the person clicked (Fix All: the model's later writes go
 * back before step 1's). True when nothing of it is left to take back; false leaves the card's own line saying why.
 * Restores only: no model runs.
 */
export async function applyStandingUndo(ctx: TabContext, card: string): Promise<boolean> {
  const offer = held(ctx)[card]?.offer;
  if (!offer) {
    return true;
  }
  await applyOffer(ctx, card, offer);
  const after = held(ctx)[card];
  return !after?.offer && after?.result?.tone !== "bad";
}

/** The runs of one offer, and what becomes of the card's line. */
async function applyOffer(ctx: TabContext, card: string, offer: UndoOffer): Promise<void> {
  const data = { card, run: offer.run };
  // Undo writes, so the project's approval applies as to every write. Asked here first, so the line says
  // what to do (the tool's own refusal would not); the offer stays for after the approval. An Undo command of
  // the tool's own records (offer.command) writes no project file, as the write it takes back did not.
  // Fix: the Undo of a settings-copy change (toolCopyOnly) was refused on an unapproved or read-only project,
  // although the change itself ran there and restore needs no approval for it.
  // Several Undo commands (offer.commands) are the same kind: the tool answers for each project itself.
  const approval = offer.command || offer.commands || offer.toolCopyOnly || offer.otherProject ? "ok_or_unknown" : approvalState(ctx);
  if (approval !== "ok_or_unknown") {
    // A read-only project can never be allowed: that line is plain information, not a warning without a fix.
    // Fix: the shared refusal said "Press Allow Changes at the top of this tab", a button many tabs that draw
    // Undo do not have there. This sentence holds wherever the Undo line is.
    const text = approval === "read_only" ? approvalRefusal(ctx, approval)
      : ctx.t("Allow changes to this project first, then press Undo again.");
    held(ctx)[data.card] = { offer, result: { tone: approval === "read_only" ? "neutral" : "bad", text } };
    ctx.refresh();
    return;
  }
  // Undo This Run (W7): the parts, newest first, each by its own command; the first that fails stops the rest.
  if (offer.parts && offer.parts.length) {
    await runParts(ctx, data.card, offer);
    return;
  }
  // One Undo command per project the write reached (Review's Approve).
  if (offer.commands && offer.commands.length) {
    await runCommands(ctx, data.card, offer);
    return;
  }
  const outcome = offer.command
    // The tool's own records only (the issue history): no project file, so nothing to declare or commit.
    ? await ctx.run({ label: ctx.t("Undoing"), script: "translate", args: offer.command, log: "onFailure", resultInTab: true })
    : await ctx.run(restoreRequest(ctx, offer));
  const doc = (outcome.json || null) as { refused_reason?: unknown; summary?: unknown; ok?: unknown; reason?: unknown } | null;
  // restore names its refusal in refused_reason; an Undo command answers ok false with its sentence in reason.
  // Either refusal is for good: the record changed after the write, so the button would only refuse again.
  const commandRefusal = offer.command && doc?.ok === false && typeof doc.reason === "string" && doc.reason ? doc.reason : null;
  const reason = typeof doc?.refused_reason === "string" ? doc.refused_reason : commandRefusal ? "changed" : null;
  if (outcome.ok && !reason) {
    held(ctx)[data.card] = { offer: null, result: { tone: "ok", text: offer.done } };
  } else {
    // The tool's sentence says why and what to do; a run without one (a refused start) has its summary.
    const text = commandRefusal || (reason && offer.refusals?.[reason])
      || (typeof doc?.summary === "string" && doc.summary ? doc.summary : outcome.message || outcome.summary);
    const logRef = outcome.log ? ctx.ref(outcome.log) : undefined;
    // A refusal the tool names can never succeed for this run: the button would only refuse again. Only
    // "changed" is a warning, and its sentence names the fix (run the action again or edit the file); an Undo
    // already done, a backup that cannot be read or a record that is gone (unknown) leaves the project as it is
    // and nothing can clear it, so those lines are plain information (UI style guide 7.11: no warning without its fix).
    const tone = reason === "already" || reason === "bad_backup" || reason === "unknown" ? "neutral" : "bad";
    held(ctx)[data.card] = { offer: reason ? null : offer, result: { tone, text, ...(logRef ? { logRef } : {}) } };
  }
  for (const kind of offer.recheck) {
    ctx.requestCheck(kind, "undo");
  }
  ctx.refresh();
}

/**
 * Undo by several commands of the tool's own records (UndoOffer.commands), in order. A command that answers a
 * refusal for good (`ok: false` with its reason) is dropped with its sentence kept, and the others still run, since
 * one project's later change must not keep another project's approval. A failure without a refusal (the tool could
 * not start, a file held open) stops: the offer keeps that command and the rest, so a second press retries only them.
 */
async function runCommands(ctx: TabContext, card: string, offer: UndoOffer): Promise<void> {
  const left = [...(offer.commands || [])];
  const docs: unknown[] = [];
  const refusals: { text: string; code: string }[] = [];
  let failed: { text: string; logRef?: string } | null = null;
  while (left.length) {
    const outcome = await ctx.run({ label: ctx.t("Undoing"), script: "translate", args: left[0], log: "onFailure", resultInTab: true });
    const doc = (outcome.json || null) as { refused_reason?: unknown; ok?: unknown; reason?: unknown } | null;
    const refusal = doc?.ok === false && typeof doc.reason === "string" && doc.reason ? doc.reason : null;
    if (refusal) {
      // Refused for good: this command would only refuse again, so it leaves the list.
      refusals.push({ text: refusal, code: typeof doc?.refused_reason === "string" ? doc.refused_reason : "changed" });
      left.shift();
      continue;
    }
    if (!outcome.ok) {
      // A cause that can be cleared: this command and the ones after it stay offered.
      const logRef = outcome.log ? ctx.ref(outcome.log) : undefined;
      failed = { text: outcome.message || outcome.summary, ...(logRef ? { logRef } : {}) };
      break;
    }
    docs.push(outcome.json);
    left.shift();
  }
  // What was taken back, worded from the answers; nothing taken back has no done line.
  const done = docs.length ? (offer.doneOf?.(docs) ?? offer.done) : "";
  if (failed) {
    held(ctx)[card] = { offer: { ...offer, commands: left }, result: { tone: "bad", text: [done, failed.text].filter(Boolean).join(" "),
      ...(failed.logRef ? { logRef: failed.logRef } : {}) } };
  } else if (refusals.length) {
    // As for one command: only "changed" is a warning (its sentence names the fix); the rest is plain information.
    const tone = refusals.some((r) => r.code === "changed") ? "bad" : "neutral";
    held(ctx)[card] = { offer: null, result: { tone, text: [done, ...refusals.map((r) => r.text)].filter(Boolean).join(" ") } };
  } else {
    held(ctx)[card] = { offer: null, result: { tone: "ok", text: done } };
  }
  for (const kind of offer.recheck) {
    ctx.requestCheck(kind, "undo");
  }
  ctx.refresh();
}

/** The command that takes back one part of Undo This Run: the redo journal's old values, or the backup run. */
function partArgs(offer: UndoOffer, part: string): string[] {
  return offer.redo ? ["redo", "restore", offer.project, "--run", part, "--reason", "undo this run"]
    : ["restore", offer.project, "--run", part, "--apply", "--json"];
}

/**
 * Undo This Run (UX redesign W7): take back each part of a run, newest first. A part that is done leaves the offer;
 * the first that fails stops the rest, and the offer keeps that part and every older one, so a fixed cause (a file
 * held open, the approval) can be tried again without undoing a part twice. The tool's refusal of a part changed
 * since the run is for good, as for a single run: the offer goes, and the line says what was taken back.
 */
async function runParts(ctx: TabContext, card: string, offer: UndoOffer): Promise<void> {
  const left = [...(offer.parts || [])];
  while (left.length) {
    const part = left[0];
    const outcome = await ctx.run({ label: ctx.t("Undoing"), script: "translate", args: partArgs(offer, part),
      // Every part writes the project's translation files back: the languages the run wrote.
      writesProject: true, writesLocales: offer.locales ?? [], log: "onFailure", resultInTab: true });
    const doc = (outcome.json || null) as { refused_reason?: unknown; summary?: unknown } | null;
    const reason = typeof doc?.refused_reason === "string" ? doc.refused_reason : null;
    if (!outcome.ok || reason) {
      const text = (reason && offer.refusals?.[reason])
        || (typeof doc?.summary === "string" && doc.summary ? doc.summary : outcome.message || outcome.summary);
      const logRef = outcome.log ? ctx.ref(outcome.log) : undefined;
      // As for one run: only a refusal named "changed" is a warning, and its sentence names the fix; an undo already
      // done or a backup that cannot be read is plain information. A failure with no refusal (a file held open) keeps
      // the parts not yet taken back, so Undo can be pressed again once the cause is cleared.
      const tone = reason === "already" || reason === "bad_backup" || reason === "unknown" ? "neutral" : "bad";
      held(ctx)[card] = { offer: reason ? null : { ...offer, parts: left }, result: { tone, text, ...(logRef ? { logRef } : {}) } };
      break;
    }
    left.shift();
  }
  // Every part taken back: the run's done line. Otherwise the failure above already kept only the parts left.
  if (!left.length) {
    held(ctx)[card] = { offer: null, result: { tone: "ok", text: offer.done } };
  }
  for (const kind of offer.recheck) {
    ctx.requestCheck(kind, "undo");
  }
  ctx.refresh();
}
