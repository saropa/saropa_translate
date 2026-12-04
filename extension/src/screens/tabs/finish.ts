/*
 * Translate > Finish (UI plan 9.1, work item 14): see, compare and commit the translation files.
 *
 *   - Lists the translation files Git reports changed (the project's translation file patterns only; never the
 *     English source, never the person's other files), each with Show Changes (VS Code's own diff against HEAD).
 *   - The tool's history files (.saropa-translate/levels.jsonl, provenance/*.jsonl) are a second list, unticked
 *     by default; they are committed only when ticked.
 *   - "Commit {n} Translation Files" commits exactly the ticked files by explicit path on the current branch
 *     (owner ruling D7), with a prefilled, editable message. Anything else staged stays as it was.
 *   - Undo Commit stays offered until the commit is pushed; "Push to {remote}/{branch}" is its own click.
 *   - The project's choices "After review, commit the translation files" and "Push after committing" (both Off)
 *     live here until Setup > Languages has its Git card; git/autoCommit.ts acts on them.
 *   - "Open Source Control" opens VS Code's own view for anything beyond this.
 *
 * Warnings and their fixes (style guide 7.11):
 *   - Git could not read the project: Try Again (a new git check) and Open Log when one was written;
 *   - git not found / not a repository: neutral sentences saying what to do (install Git, or Initialize
 *     Repository in Source Control) with Open Source Control;
 *   - a commit, undo or push refused: git's own message with the button that tries again beside it;
 *   - the automatic commit refused: its message with the Commit button of the same card;
 *   - texts still waiting in Review: Open Review.
 *
 * No vscode import: tested with temporary repositories and a fake diff.
 */
import { CheckResult, ProjectConfig } from "../../checks/types";
import { Pending, dataOf, defaultMessage, readPending } from "../../git/autoCommit";
import { Change, FinishFile, FinishSettings, GitData, GitFailed, LastCommit, classify, commitFiles, keptKey, pushBranch,
  pushTarget, readLast, readSettings, undoCommit, UndoRefusal } from "../../git/finishModel";
import { ControlSpec, TabContext, TabController } from "../tab";

/** One row of either list. */
export interface FinishRow {
  path: string;
  change: Change;
  /** The language's name for a translation file ("French"), else null. */
  language: string | null;
  /** In the commit (translation files by default, history files only when ticked). */
  ticked: boolean;
}

/** The result line of the last click (codes the screen turns into words; `text` is git's own message). */
export interface FinishNote {
  code: "committed" | "commit_failed" | "undone" | "undo_refused" | "undo_failed" | "pushed" | "push_failed"
    | "diff_failed" | "saved" | "save_failed" | "stale";
  text?: string;
  /** The refusal's reason key for undo_refused. */
  why?: UndoRefusal;
}

/** The view model of the tab. */
export interface FinishView {
  /**
   * no_folder: no project; no_host: this VS Code cannot reach Git; loading: the first read runs; failed: Git
   * could not read the project (and no earlier answer is kept); no_git / no_repo: neutral states with their
   * sentence; ok: the lists below.
   */
  status: "no_folder" | "no_host" | "loading" | "failed" | "no_git" | "no_repo" | "ok";
  checkedAt: string | null;
  /** The failed read's plain line and its log token, when it failed. */
  error: { line: string; logRef: string | null } | null;
  /** True while an earlier answer is shown because the newest read failed. */
  lastGood: boolean;
  branch: string | null;
  files: FinishRow[];
  history: FinishRow[];
  /** The prefilled commit message for the ticked translation files. */
  message: string;
  /** The click under way: its button shows the matching "...ing" words and nothing else can start. */
  busy: "commit" | "undo" | "push" | null;
  note: FinishNote | null;
  /** The newest commit this tab (or the automatic commit) made, while it is the branch's newest. */
  last: null | { sha: string; message: string; files: number; at: string; auto: boolean; pushed: boolean;
    pushError: string | null; canUndo: boolean };
  /** Where Push goes ("origin/main"), or null when nothing waits to be pushed. */
  push: null | { target: string | null; ahead: number | null };
  settings: FinishSettings & { canSave: boolean };
  /** The automatic commit's state: waiting for review, or refused (with git's words). */
  auto: null | { waiting: { count: number; languages: string[] } | null; failed: string | null };
}

/** Memory keys of this tab. */
const TICKS = "finish.ticks";
const NOTE = "finish.note";
const BUSY = "finish.busy";

/** The project's language names by tag (projconf), for the rows and the message. */
function namesOf(config: ProjectConfig | null): Record<string, string> {
  return config?.names ?? {};
}

/** A language's name from the project's list, matched in either spelling (pt_BR or pt-BR). */
function languageName(tag: string | null, names: Record<string, string>): string | null {
  if (!tag) {
    return null;
  }
  const want = tag.replace(/_/g, "-").toLowerCase();
  const hit = Object.entries(names).find(([k]) => k.replace(/_/g, "-").toLowerCase() === want);
  return hit ? hit[1] : tag;
}

/** The person's ticks, by path; a path without one takes its list's default. */
function ticks(ctx: TabContext): Record<string, boolean> {
  return (ctx.memory[TICKS] as Record<string, boolean> | undefined) ?? {};
}

/** The git data of the newest read, or of the last good one while a recheck failed. */
function gitOf(ctx: TabContext): { result: CheckResult<GitData> | null; data: GitData | null } {
  const result = ctx.check<GitData>("git");
  return { result, data: dataOf(result) };
}

/** Both lists from the newest git data and the project's translation file patterns. */
function filesOf(ctx: TabContext, data: GitData): { translation: FinishFile[]; history: FinishFile[] } {
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  // Without the project's patterns no file can be called a translation file, so none is offered.
  return config ? classify(data.entries, config.detected.resources) : { translation: [], history: [] };
}

/** The ticked files of both lists, in the commit. */
function tickedFiles(ctx: TabContext, data: GitData): FinishFile[] {
  const own = ticks(ctx);
  const { translation, history } = filesOf(ctx, data);
  return [...translation.filter((f) => own[f.path] !== false), ...history.filter((f) => own[f.path] === true)];
}

/** The project's two choices, from the extension's store. */
function settingsOf(ctx: TabContext): FinishSettings {
  const folder = ctx.project?.folder;
  return readSettings(folder ? ctx.kept?.get(keptKey("settings", folder)) : undefined);
}

/** The last commit record, kept only while it is the branch's newest commit (else Undo could not work anyway). */
function lastOf(ctx: TabContext, data: GitData | null): LastCommit | null {
  const folder = ctx.project?.folder;
  const last = folder ? readLast(ctx.kept?.get(keptKey("last", folder))) : null;
  return last && data && data.head === last.sha ? last : null;
}

/** True when the last commit is on the remote: the push said so, or the upstream holds every commit. */
function pushedOf(last: LastCommit, data: GitData): boolean {
  return last.push?.state === "pushed" || (!!data.upstream && data.ahead === 0);
}

/** The view model. */
function state(ctx: TabContext): FinishView {
  const settings = { ...settingsOf(ctx), canSave: !!ctx.kept && !!ctx.project };
  const base: FinishView = { status: "loading", checkedAt: null, error: null, lastGood: false, branch: null, files: [], history: [],
    message: "", busy: (ctx.memory[BUSY] as FinishView["busy"]) ?? null, note: (ctx.memory[NOTE] as FinishNote | undefined) ?? null,
    last: null, push: null, settings, auto: null };
  if (!ctx.project) {
    return { ...base, status: "no_folder" };
  }
  if (!ctx.git) {
    return { ...base, status: "no_host" };
  }
  const { result, data } = gitOf(ctx);
  if (!result) {
    return base;
  }
  const error = result.ok ? null : { line: result.error?.line || ctx.t("Git could not read this project."),
    logRef: result.error?.log ? ctx.ref(result.error.log) : null };
  if (!data) {
    return { ...base, status: "failed", error, checkedAt: result.at };
  }
  if (data.state !== "ok") {
    return { ...base, status: data.state, checkedAt: result.at };
  }
  const config = dataOf(ctx.check<ProjectConfig>("projconf"));
  const names = namesOf(config);
  const own = ticks(ctx);
  const { translation, history } = filesOf(ctx, data);
  const row = (f: FinishFile, ticked: boolean): FinishRow => ({ path: f.path, change: f.change, language: languageName(f.tag, names), ticked });
  const files = translation.map((f) => row(f, own[f.path] !== false));
  const last = lastOf(ctx, data);
  const pushed = last ? pushedOf(last, data) : false;
  // Push is offered when the branch has commits the remote lacks, or a branch with no upstream has the tab's commit.
  const target = pushTarget(data);
  const waitsPush = data.ahead !== null ? data.ahead > 0 : !!last && !pushed;
  const pending = readPending(ctx.kept?.get(keptKey("pending", ctx.project.folder)));
  return {
    ...base, status: "ok", checkedAt: result.at, error, lastGood: !result.ok, branch: data.branch,
    files, history: history.map((f) => row(f, own[f.path] === true)),
    message: defaultMessage(ctx.t, translation.filter((f) => own[f.path] !== false), names),
    last: last ? { sha: last.sha.slice(0, 7), message: last.message, files: last.files.length, at: last.at, auto: last.auto, pushed,
      pushError: last.push?.state === "failed" ? last.push.message || "" : null, canUndo: !pushed } : null,
    push: waitsPush && data.branch ? { target: target ? `${target.remote}/${target.branch}` : null, ahead: data.ahead } : null,
    auto: autoOf(pending, settings, names),
  };
}

/** The automatic commit's line: shown only while the project has it on and a run's files wait or were refused. */
function autoOf(pending: Pending | null, settings: FinishSettings, names: Record<string, string>): FinishView["auto"] {
  if (!settings.commitAfterReview || !pending || (!pending.waiting && !pending.failed)) {
    return null;
  }
  return { waiting: pending.waiting && !pending.failed
    ? { count: pending.waiting.count, languages: pending.waiting.tags.map((t) => languageName(t, names) || t) } : null,
  failed: pending.failed?.message ?? null };
}

/** The words of a thrown error: git's own message when git said no. */
function words(err: unknown): string {
  return err instanceof GitFailed ? err.line : String((err as Error)?.message || err);
}

/** Run one write with its busy word on, then record the note and read Git again. */
async function busyDo(ctx: TabContext, what: NonNullable<FinishView["busy"]>, work: () => Promise<FinishNote>): Promise<void> {
  // One write at a time: a second click while one runs would race on Git's index.
  if (ctx.memory[BUSY]) {
    return;
  }
  ctx.memory[BUSY] = what;
  ctx.memory[NOTE] = null;
  ctx.refresh();
  try {
    ctx.memory[NOTE] = await work();
  } finally {
    ctx.memory[BUSY] = null;
    ctx.requestCheck("git", `finish ${what}`);
    ctx.refresh();
  }
}

/** One click from the screen. Every op ends with a visible change (a busy button, then a result line). */
async function handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  const folder = ctx.project?.folder;
  const git = ctx.git;
  const { data } = gitOf(ctx);
  if (op === "recheck") {
    ctx.requestCheck("git", "finish try again");
    ctx.requestCheck("projconf", "finish try again");
    ctx.refresh();
    return;
  }
  if (op === "setting") {
    // Only the two known choices; the value must be a real boolean from the switch.
    const key = a.key === "commitAfterReview" || a.key === "pushAfterCommit" ? a.key : null;
    if (!key || typeof a.on !== "boolean" || !folder || !ctx.kept) {
      ctx.memory[NOTE] = { code: "save_failed" } satisfies FinishNote;
      ctx.refresh();
      return;
    }
    const next = { ...settingsOf(ctx), [key]: a.on };
    ctx.kept.set(keptKey("settings", folder), next);
    // Turning the automatic commit off drops a run waiting for it, so nothing commits later by surprise.
    if (key === "commitAfterReview" && !a.on) {
      ctx.kept.set(keptKey("pending", folder), undefined);
    }
    ctx.memory[NOTE] = null;
    ctx.refresh();
    return;
  }
  // Every other op needs Git and a read of it; without them the tab already says why.
  if (!folder || !git || !data || data.state !== "ok") {
    ctx.memory[NOTE] = { code: "stale" } satisfies FinishNote;
    ctx.refresh();
    return;
  }
  const { translation, history } = filesOf(ctx, data);
  const listed = new Map([...translation, ...history].map((f) => [f.path, f]));
  switch (op) {
    case "tick": {
      // Only a listed file can be ticked; anything else is not this tab's to commit.
      if (typeof a.path === "string" && listed.has(a.path) && typeof a.on === "boolean") {
        ctx.memory[TICKS] = { ...ticks(ctx), [a.path]: a.on };
      }
      ctx.refresh();
      return;
    }
    case "diff": {
      const file = typeof a.path === "string" ? listed.get(a.path) : undefined;
      if (!file) {
        ctx.memory[NOTE] = { code: "stale" } satisfies FinishNote;
        ctx.refresh();
        return;
      }
      const opened = await git.openChange(joinPath(folder, file.path), file.change);
      // A diff that opened is its own outcome; only a failure needs a line.
      ctx.memory[NOTE] = opened ? null : { code: "diff_failed" } satisfies FinishNote;
      ctx.refresh();
      return;
    }
    case "commit": {
      const files = tickedFiles(ctx, data);
      const message = typeof a.message === "string" && a.message.trim() ? a.message.trim().slice(0, 2000)
        : defaultMessage(ctx.t, files, namesOf(dataOf(ctx.check<ProjectConfig>("projconf"))));
      // The screen names the files it showed; a list that changed since then is drawn again instead.
      const shown = Array.isArray(a.paths) ? a.paths.filter((p): p is string => typeof p === "string").sort() : null;
      if (!files.length || (shown && shown.join("\n") !== files.map((f) => f.path).sort().join("\n"))) {
        ctx.memory[NOTE] = { code: "stale" } satisfies FinishNote;
        ctx.refresh();
        return;
      }
      await busyDo(ctx, "commit", async () => {
        try {
          const done = await commitFiles(git.run, folder, files, message);
          const last: LastCommit = { sha: done.sha, files: done.files, message, at: new Date().toISOString(), auto: false };
          ctx.kept?.set(keptKey("last", folder), last);
          // A manual commit settles a run the automatic commit was waiting on.
          ctx.kept?.set(keptKey("pending", folder), undefined);
          ctx.memory[TICKS] = {};
          return { code: "committed" };
        } catch (err) {
          return { code: "commit_failed", text: words(err) };
        }
      });
      return;
    }
    case "undo": {
      const last = lastOf(ctx, data);
      if (!last) {
        ctx.memory[NOTE] = { code: "stale" } satisfies FinishNote;
        ctx.refresh();
        return;
      }
      await busyDo(ctx, "undo", async () => {
        try {
          const refused = await undoCommit(git.run, folder, last.sha, last.files);
          if (refused) {
            return { code: "undo_refused", why: refused };
          }
          ctx.kept?.set(keptKey("last", folder), undefined);
          return { code: "undone" };
        } catch (err) {
          return { code: "undo_failed", text: words(err) };
        }
      });
      return;
    }
    case "push": {
      const target = pushTarget(data);
      if (!target || !data.branch) {
        ctx.memory[NOTE] = { code: "stale" } satisfies FinishNote;
        ctx.refresh();
        return;
      }
      const branch = data.branch;
      await busyDo(ctx, "push", async () => {
        const last = lastOf(ctx, data);
        try {
          await pushBranch(git.run, folder, branch, target, target.setUpstream);
          if (last) {
            ctx.kept?.set(keptKey("last", folder), { ...last, push: { state: "pushed", at: new Date().toISOString() } });
          }
          return { code: "pushed", text: `${target.remote}/${target.branch}` };
        } catch (err) {
          if (last) {
            ctx.kept?.set(keptKey("last", folder), { ...last, push: { state: "failed", message: words(err), at: new Date().toISOString() } });
          }
          return { code: "push_failed", text: words(err) };
        }
      });
      return;
    }
    default:
      // An unknown op still redraws, so the click is never without an outcome.
      ctx.refresh();
  }
}

/** A project path joined to its folder with the folder's own separator (Windows or POSIX). */
function joinPath(folder: string, rel: string): string {
  const sep = folder.includes("\\") ? "\\" : "/";
  return folder.replace(/[\\/]+$/, "") + sep + rel.split("/").join(sep);
}

/** No hub CLI function sits behind this tab: Git is the project's own program, so no inventory control is declared. */
const controls: ControlSpec[] = [];

export const controller: TabController = {
  id: "finish",
  section: "run",
  // The prerequisite first on every tab; projconf gives the translation file patterns and language names.
  checks: ["prereq", "git", "projconf"],
  controls,
  state,
  // No number in the sidebar or the tab strip (style guide 2.2 counts four tabs only).
  count: () => null,
  handle,
  /** Every click's result line is drawn in the card that owns it, so no anchor is needed for a run bar. */
  anchor: () => null,
};
