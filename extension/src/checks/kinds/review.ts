/*
 * Check kind "review" (W2-6): what needs a person's eye, read by itself when Run > Review opens and
 * after every project check (plan 4A.1), never by a button.
 *
 * Six read-only CLI calls, run at the same time, each its own part of the result, so one that fails never
 * hides another (owner ruling: one check's result never replaces another's):
 *   - `redo attention <folder> --format json` (redo-attention.v1): the list itself. Without it there
 *     is nothing to show, so its failure fails the check;
 *   - `levels list <folder> --format json`: the Approved and Locked chips and "Mark English Changed".
 *     A failure leaves those chips empty;
 *   - `projects list --json` (projects-list.v1): whether the tool may write this project (D30), so the
 *     approval line appears before a write is refused. A failure leaves it unknown;
 *   - `levels preview <folder> --format json`: the "Fails a newer check" chip;
 *   - `restore <folder> --json`: the backups under Restore From Backup;
 *   - `redo check <folder> --format json`: the old generator warning (developer functions).
 *
 * The two lists named by Narrow the list's choices (reviewFilters.ts) are read with them: `levels preview
 * --since/--check`, and a second `levels list --has-finding/--source-changed` while one of those is on. While
 * --since/--check is on, `levels preview` is also read whole (stricterWhole), for the Translate home's count.
 *
 * It also works out where an export goes (logFile.logRoot): the project's reports\ folder, or the
 * tool's own for a protected project, which is never written.
 */
import { isProtectedFolder, isProtectionKnown, logRoot } from "../../logFile";
import { filtersOf, rememberChecks } from "../../screens/tabs/reviewFilters";
import { AttentionData, LevelsData, ReviewCheck, attentionArgs, levelsListArgs, oldGeneratorArgs, parseApproval,
  PreviewItem, parseAttention, parseBackups, parseLevels, parseOldGenerator, parsePreview, parsePreviewChecks, previewArgs,
  projectsListArgs, restoreListArgs } from "../../screens/tabs/reviewModel";
import { ProgressEvent } from "../../progressLine";
import { CheckContext, CheckDefinition, CheckFailed, CliResult } from "../types";
import { PROJECT_FOLDER } from "../../projectFolder";

/** A cached list older than this is read again when the tab opens (redo decisions live in the tool's data). */
const MAX_AGE_MS = 5 * 60 * 1000;

/** One plain line for a CLI call that did not give its JSON (the screen shows it; the log has the rest). */
export function failLine(what: string, r: CliResult): string {
  // The start or the time limit failed: the command never answered at all.
  if (r.reason !== "exit") {
    return `The ${what} could not be read: the tool did not answer.`;
  }
  // Fix: the command's last stderr line (often a code error) was appended and drawn on the screen;
  // the whole output goes to the failure log, which the card names.
  return `The ${what} could not be read.`;
}

/** The whole output of a call, for the failure log (choice C6). */
export function output(r: CliResult): string {
  return `exit ${r.code ?? r.reason}\n--- stdout ---\n${r.stdout}\n--- stderr ---\n${r.stderr}`;
}

/**
 * One progress sink shared by commands that run at the same time: each command's newest "N of M" language
 * count is kept, and one line is reported for all of them.
 *
 * Fix (owner report 2026-12-10): the three long reads each printed their own count; at the same time they would
 * replace one another's line, and before they printed any the step sat for minutes with no sign of life.
 * Fix: the counts were added up, so three reads of 36 languages showed "of 108". The line now counts languages:
 * how far the slowest read still running is, with that read's own words (which name the language and file it is
 * on). The count never goes back when a read that started later reports for the first time.
 */
export class MergedProgress {
  private readonly parts = new Map<number, { done: number; total: number; label: string }>();
  private next = 0;
  /** The count last reported. */
  private shown = 0;

  constructor(private readonly report: (event: ProgressEvent) => void, private readonly label: string) {}

  /** The first line, before any command has counted anything: the label alone. */
  start(): void {
    this.report({ step: "review_read", label: this.label });
  }

  /**
   * Run one more command, handing it the sink for its progress lines; counted lines are merged, others left
   * out. The command stops counting when it ends: one that stopped early (a file it could not read) would
   * otherwise stay "the slowest" and freeze the line while the others work.
   */
  follow<T>(call: (sink: (event: ProgressEvent) => void) => Promise<T>): Promise<T> {
    const id = this.next++;
    return call((event) => {
      // Only counted lines can be compared; a label-only line of one command would hide the others' count.
      if (!event.total) {
        return;
      }
      this.parts.set(id, { done: event.done ?? 0, total: event.total, label: event.label || this.label });
      // A narrowed read has fewer languages, so reads are compared by the share each has done.
      const all = [...this.parts.values()];
      const total = Math.max(...all.map((p) => p.total));
      const slowest = all.reduce((a, b) => (b.done / b.total < a.done / a.total ? b : a));
      // Multiplied before dividing: (1 / 49) * 49 is just under 1 and would round down to "0 of 49".
      this.shown = Math.min(total, Math.max(this.shown, Math.floor((slowest.done * total) / slowest.total)));
      this.report({ step: "review_read", label: slowest.label, done: this.shown, total });
    }).finally(() => this.parts.delete(id));
  }
}

/** Read the six parts and the export folder. */
async function run(ctx: CheckContext): Promise<ReviewCheck> {
  // needsFolder keeps the scheduler from calling this with no folder open; the guard is for the type.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  const folder = ctx.project.folder;
  const filters = filtersOf(folder);
  // Fix (owner report 2026-12-10): the six commands ran one after another, and three of them each read every
  // language file of the project (about 20 s each on contacts, minutes beside other checks). They are
  // independent and read only, so they now run at the same time; the check takes as long as the slowest.
  // Launched in the order they used to run, so logs and tests list them the same way.
  const merged = new MergedProgress(ctx.progress, "Reading the texts to review");
  merged.start();
  const pending = {
    a: merged.follow((sink) => ctx.cli(attentionArgs(folder), sink)),
    l: merged.follow((sink) => ctx.cli(levelsListArgs(folder), sink)),
    // Narrow the list: the problem and English-changed filters make the tool list fewer texts, so they are
    // read as a second list and used for the approved and locked groups only (the whole list stays whole).
    n: filters.hasFinding || filters.sourceChanged ? merged.follow((sink) => ctx.cli(levelsListArgs(folder, filters), sink)) : null,
    p: merged.follow((sink) => ctx.cli(projectsListArgs(), sink)),
    s: merged.follow((sink) => ctx.cli(previewArgs(folder, filters), sink)),
    // Fix (code review): the Translate home's "N translations fail a newer check" read the list above, so it
    // followed Review's --since/--check choices. While one is on, the whole list is read as well, for that count;
    // without one the list above is already whole and is not read twice.
    w: filters.since !== null || filters.check !== null ? merged.follow((sink) => ctx.cli(previewArgs(folder), sink)) : null,
    b: merged.follow((sink) => ctx.cli(restoreListArgs(folder), sink)),
    g: merged.follow((sink) => ctx.cli(oldGeneratorArgs(folder), sink)),
  };
  const a = await pending.a;
  const attention: AttentionData | null = a.code === 0 ? parseAttention(a.json ?? a.stdout) : null;
  if (!attention) {
    // The others still end by themselves (each has the time limit); their answers are not needed.
    // The parts that were not asked for are null, not promises, so they are left out.
    // allSettled never rejects: every part's own failure is already reported by runCheckChild, so none is lost here.
    void Promise.allSettled(Object.values(pending).filter((part) => part !== null));
    throw new CheckFailed(failLine("list of texts to review", a), output(a));
  }
  const l = await pending.l;
  const levels = l.code === 0 ? parseLevels(l.json ?? l.stdout) : null;
  let narrowed: LevelsData | null | undefined;
  if (pending.n) {
    const n = await pending.n;
    narrowed = n.code === 0 ? parseLevels(n.json ?? n.stdout) : null;
  }
  const p = await pending.p;
  const approval = p.code === 0 ? parseApproval(p.json ?? p.stdout, folder) : { approved: null, name: null };
  let exportFolder: string | null = null;
  // Fix: a failed protection check sends exports to the tool's folder too, which the screens read as "read-only".
  let protectionUnknown = false;
  try {
    // The same rule as every log: a protected project is never written, its exports go to the tool.
    exportFolder = logRoot("review", { project: folder, tool: ctx.repo, data: ctx.data,
      isProtected: (f) => isProtectedFolder(f, ctx.repo, ctx.python) });
    protectionUnknown = !isProtectionKnown(folder, ctx.repo);
  } catch {
    // Without an answer nothing is exported; the screen says so when Export is clicked.
    exportFolder = null;
  }
  const s = await pending.s;
  // Exit 1 means "some texts fail": the list is still there.
  const stricter = s.code === 0 || s.code === 1 ? parsePreview(s.json ?? s.stdout) : null;
  // The picker of Narrow the list offers the checks this list named.
  rememberChecks(folder, parsePreviewChecks(s.json ?? s.stdout));
  // The whole newer-check list, only while Narrow the list cuts the one above; null when it could not be read.
  let stricterWhole: PreviewItem[] | null | undefined;
  if (pending.w) {
    const w = await pending.w;
    stricterWhole = w.code === 0 || w.code === 1 ? parsePreview(w.json ?? w.stdout) : null;
  }
  const b = await pending.b;
  const backups = b.code === 0 ? parseBackups(b.json ?? b.stdout) : null;
  const g = await pending.g;
  const oldGenerator = g.code === 0 ? parseOldGenerator(g.json ?? g.stdout) : null;
  return { attention, levels, approval, exportFolder, stricter, backups, oldGenerator,
    ...(protectionUnknown ? { protectionUnknown } : {}),
    ...(narrowed !== undefined ? { narrowed } : {}), ...(stricterWhole !== undefined ? { stricterWhole } : {}) };
}

export const kind: CheckDefinition<ReviewCheck> = {
  kind: "review",
  needsFolder: true,
  // Reads the project's level history (levels list, preview, redo attention); runs alone (see CheckDefinition.heavy).
  heavy: true,
  run,
  triggers: {
    // English-changed and old-engine detection follow every project check (plan 4A.1).
    after: ["project"],
    // Level changes are recorded in the project's own history file.
    files: [`${PROJECT_FOLDER}/levels.jsonl`],
    maxAgeMs: MAX_AGE_MS,
  },
};
