/*
 * Setup > Settings > Backups: the clean-up of old backups (owner ruling: the newest 5 backups of each project
 * and each backup type stay, the number is a setting, and older ones are removed after each backup).
 *
 * The number itself is catalog row B63, drawn by the generic pick list in settings.ts. This part adds the
 * button that runs the same pass by hand (`backups --apply --json`), which is also the only way to clear the
 * backups that piled up before the limit existed in a project that is not written to again. The result stands
 * in the row's card: kept, removed and freed size per run, the backup folders (clickable: the screen links every
 * path it finds in these lines), and any file left in place because another program holds it open.
 *
 * Nothing runs by itself here and nothing asks first: the pass removes only whole backup folders the tool made,
 * never the newest one and never one an Undo on screen still points to (those runs are passed as --keep-run).
 *
 * No vscode import: tested without VS Code.
 */
import { thrownReason } from "../../causes";
import { StatusLevel } from "../status";
import { TabContext } from "../tab";
import { standingBackupRuns } from "../undo";

/** The catalog row that holds the number of backups to keep. */
export const BACKUPS_ROW = "B63";

/** The memory key of the clean-up result (separate from the row's own save outcome, which is the pick list's). */
const MEMORY = "backupCleanup";

/** What one clean-up click left, kept until the next click. */
interface Cleanup {
  phase: "saving" | "saved" | "refused";
  level: StatusLevel;
  /** The one-line verdict (kept, removed, freed), or the failure with what to do. */
  line: string | null;
  logRef: string | null;
  /** Detail lines: the folders that were cleaned and each file left in place with its reason. */
  lines: string[];
}

/** The part of the `backups.v1` document this screen reads. */
interface BackupsDoc {
  schema?: string;
  kept?: number;
  removed?: number;
  freed_bytes?: number;
  skipped?: { run?: string; path?: string; reason?: string }[];
  projects?: { project?: string; folder?: string; kept?: string[]; removed?: string[]; freed_bytes?: number }[];
}

/** What the row shows under its list: the button's words and the last result. */
export interface CleanupView {
  button: string;
  outcome: { phase: string; level: StatusLevel; line: string | null; logRef: string | null } | null;
  lines: string[];
}

/** The last result of this tab, or null before the first click. */
function held(ctx: TabContext): Cleanup | null {
  return (ctx.memory[MEMORY] as Cleanup | undefined) ?? null;
}

/** A byte count in plain units (MB below a gigabyte, KB below a megabyte). */
export function sizeWords(bytes: number): string {
  if (bytes >= 1e9) {
    return `${(bytes / 1e9).toFixed(1)} GB`;
  }
  return bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.round(bytes / 1e3)} KB`;
}

/** The row's clean-up part, built from what the last click left. */
export function cleanupView(ctx: TabContext): CleanupView {
  const last = held(ctx);
  return {
    button: ctx.t("Clean Up Old Backups"),
    outcome: last ? { phase: last.phase, level: last.level, line: last.line, logRef: last.logRef } : null,
    lines: last?.lines ?? [],
  };
}

/** The detail lines of a finished pass: each cleaned project's folder, then each file left in place. */
function detailLines(ctx: TabContext, doc: BackupsDoc): string[] {
  const lines: string[] = [];
  for (const p of doc.projects ?? []) {
    const removed = p.removed?.length ?? 0;
    if (p.folder && removed > 0) {
      // The folder is a path the screen turns into a link.
      lines.push(ctx.t("{project}: removed {removed}, kept {kept}. Folder: {folder}", { project: p.project ?? "", removed,
        kept: p.kept?.length ?? 0, folder: p.folder }));
    }
  }
  for (const s of doc.skipped ?? []) {
    // A locked file stays; the sentence says why and what to do, with the path as a link.
    lines.push(ctx.t("Left in place: {path} ({reason}). It may be open in another program. Close it and clean up again.",
      { path: s.path ?? "", reason: s.reason ?? "" }));
  }
  return lines;
}

/**
 * Clean Up Old Backups: run the pass now and put the result in the row. A second click while one runs is
 * ignored (one pass at a time), and every outcome, including a failure, is said in the row.
 */
export async function cleanBackups(ctx: TabContext): Promise<void> {
  if (held(ctx)?.phase === "saving") {
    ctx.refresh();
    return;
  }
  ctx.memory[MEMORY] = { phase: "saving", level: "checking", line: null, logRef: null, lines: [] } satisfies Cleanup;
  // The row shows the work at once; the redraw must not wait for the child.
  ctx.refresh();
  // Every backup an Undo on screen still points to stays, whatever its age.
  const args = ["backups", "--apply", "--json"];
  for (const run of standingBackupRuns()) {
    args.push("--keep-run", run);
  }
  try {
    const out = await ctx.run({ label: ctx.t("Cleaning up old backups"), script: "translate", args, log: "onFailure", resultInTab: true });
    const doc = out.json as BackupsDoc | null;
    const logRef = out.log ? ctx.ref(out.log) : null;
    if (out.ok && doc && doc.schema === "backups.v1") {
      ctx.memory[MEMORY] = { phase: "saved", level: "ok", logRef: null, lines: detailLines(ctx, doc),
        line: ctx.t("Kept {kept} backups of all types, removed {removed}, freed {freed}.", { kept: doc.kept ?? 0, removed: doc.removed ?? 0,
          freed: sizeWords(doc.freed_bytes ?? 0) }) } satisfies Cleanup;
    } else {
      // The tool's own last message is the reason; a run that never started says so in the summary.
      const reason = out.message || out.summary;
      ctx.log?.(`backups clean-up failed (${out.reason} ${out.code ?? ""}): ${reason}; log: ${out.log || "none"}`);
      ctx.memory[MEMORY] = { phase: "refused", level: "problem", logRef, lines: [],
        line: ctx.t("Backups were not cleaned up. {reason} Try again.", { reason }) } satisfies Cleanup;
    }
  } catch (err) {
    // A run that throws still ends in the row, with the error's first line; the rest is logged.
    ctx.log?.(`backups clean-up threw: ${String((err as Error)?.message || err)}`);
    ctx.memory[MEMORY] = { phase: "refused", level: "problem", logRef: null, lines: [],
      line: ctx.t("Backups were not cleaned up. {reason} Try again.", { reason: thrownReason(ctx.t, err) }) } satisfies Cleanup;
  }
  ctx.refresh();
}
