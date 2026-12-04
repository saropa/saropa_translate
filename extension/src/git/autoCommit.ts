/*
 * The automatic commit after review (UI plan 9.1; owner ruling: a per-project setup choice, Off by default).
 *
 * When the open project turned on "After review, commit the translation files":
 *   1. a translation run (Translate, or a Review redo) that ended well marks the project "pending";
 *   2. each time Review's check finishes after that run, the changed translation files are read from Git;
 *      when Review has nothing waiting in any of their languages, exactly those files are committed by
 *      explicit path on the current branch (the same commit as Finish's button, never the tool's history
 *      files, never anything else the person staged);
 *   3. with "Push after committing" also on, that commit is pushed.
 * The outcome (the commit, a push failure with git's message, or a refused commit) is kept for the Finish
 * tab, which shows it with Undo Commit or Push Again. A refused commit is not retried by itself: the next
 * run, or Finish's Commit button, tries again, so a hook that says no never loops.
 *
 * The choices are read where they are kept (finishModel.keptKey), so nothing runs for a project that did
 * not turn this on. Each try that settles a waiting run reports its end through `ended` (ok, nothing to commit,
 * or failed), so the project's own steps after translation run after the Git step (services/afterRunAuto.ts). No vscode import: tested with temporary repositories.
 */
import { CheckKind, CheckResult, ProjectConfig } from "../checks/types";
import { RunState } from "../screens/protocol";
import { KeptStore } from "../screens/tab";
import { ReviewCheck, allRows, waiting } from "../screens/tabs/reviewModel";
import { Translate } from "../types";
import { FinishFile, GitFailed, LastCommit, classify, commitFiles, keptKey, pushBranch, pushTarget, readGitState, readLast,
  readSettings, sameTag } from "./finishModel";
import { GitRun } from "./gitCli";

/** A run that ended and whose files wait to be committed after review. */
export interface Pending {
  /** ISO time the run ended: only a Review check started after it counts. */
  endedAt: string;
  /**
   * Texts Review still has waiting in the changed files' languages, at the last look. A tag "" stands for texts
   * Review lists with no language (they hold every commit). `narrowed`: Review's newer-check list is narrowed
   * (Narrow the List), so it cannot speak for every text and the commit waits until the list is whole again.
   */
  waiting?: { count: number; tags: string[]; narrowed?: boolean };
  /** The automatic commit was refused (git's message); not retried until the next run or a click. */
  failed?: { message: string; at: string };
}

/** The saved pending record, or null. */
export function readPending(value: unknown): Pending | null {
  const v = value as Pending | null;
  return v && typeof v === "object" && typeof v.endedAt === "string" ? v : null;
}

/** The runs whose end can leave translation files to commit: a translation run and a Review redo. */
const WRITING_TABS = new Set(["translate", "review"]);

/** The data of a check, or its last good data while a recheck failed. */
export function dataOf<T>(result: CheckResult<T> | null): T | null {
  return (result?.ok ? result.data : result?.lastGood?.data) ?? null;
}

/** Texts Review has waiting, by language tag (one spelling, finishModel.sameTag). */
export function waitingByTag(review: ReviewCheck): Map<string, number> {
  const out = new Map<string, number>();
  for (const row of allRows(review)) {
    // waiting() of one row is 1 when the row needs a person's action (the Review count's own rule).
    if (waiting([row]) > 0) {
      const tag = sameTag(row.locale);
      out.set(tag, (out.get(tag) ?? 0) + 1);
    }
  }
  return out;
}

/**
 * The prefilled commit message: the languages by name, from the project's own names list ("Update
 * translations: French, German"). Many languages are counted instead of listed, so the subject stays short.
 */
export function defaultMessage(t: Translate, files: readonly FinishFile[], names: Record<string, string>): string {
  const byTag = new Map(Object.entries(names).map(([tag, name]) => [sameTag(tag), name]));
  const languages = [...new Set(files.map((f) => (f.tag ? byTag.get(sameTag(f.tag)) ?? f.tag : null)).filter((x): x is string => !!x))];
  if (!languages.length) {
    return t("Update translations");
  }
  // More than four names make a subject line too long to read in a log.
  return languages.length > 4 ? t("Update translations in {count} languages", { count: languages.length })
    : t("Update translations: {languages}", { languages: languages.join(", ") });
}

/** What the automatic commit needs from the extension. */
export interface AutoCommitDeps {
  t: Translate;
  /** The extension's store (the same one Finish reads through TabContext.kept). */
  kept: KeptStore;
  /** The git runner, or null while VS Code's Git is not known (nothing is done then). */
  git(): GitRun | null;
  /** The open project folder, or null. */
  folder(): string | null;
  /** The newest result of a check kind. */
  check<T>(kind: CheckKind): CheckResult<T> | null;
  /** Ask for a check (the git state after a commit). */
  requestCheck(kind: CheckKind, reason: string): void;
  /**
   * True while a run that writes translation files is under way in this window. The commit then waits: it would
   * otherwise take files the run is still writing. Absent: nothing is known to run (tests).
   */
  writing?(): boolean;
  /**
   * True when Review's newer-check list of this folder is narrowed (reviewFilters: --since or --check), so held
   * texts outside the narrowed list are missing from it. Absent: never narrowed.
   */
  narrowed?(folder: string): boolean;
  now(): Date;
  log(line: string): void;
  /** The kept values changed: redraw Finish. */
  changed(): void;
  /**
   * The Git step of a run settled: "ok" (committed, and pushed when asked), "nothing" (nothing to commit, or the
   * choice was turned off) or "failed" (with git's words). Not called while the commit waits for Review.
   */
  ended?(folder: string, outcome: "ok" | "nothing" | "failed", why?: string): void;
}

/** Watches runs and Review's checks of the open project, and commits after review when the project asked. */
export class AutoCommit {
  /** Run ids already counted, so a finished run's repeated change events mark it once. */
  private readonly seen = new Set<string>();
  /** One attempt at a time: a check finishing during a commit waits for the next one. */
  private busy = false;

  constructor(private readonly deps: AutoCommitDeps) {}

  /** A run changed: one that wrote translations and ended well marks the project pending, if it asked for this. */
  runChanged(run: RunState): void {
    const folder = this.deps.folder();
    // Only an ended, successful run of a tab that writes translations; anything else leaves nothing new to commit.
    // Fix (finish review): a read-only run there (an approval, reading a backup) also marked the project pending;
    // the Git step then settled "nothing" and released the steps after translation. Only a write counts now.
    // Fix: the end of the steps before a translation run is not a translation run's end, so nothing is committed on it.
    if (!folder || run.phase !== "done" || !run.writesTranslations || run.beforeTranslation || !WRITING_TABS.has(run.tab)
      || this.seen.has(run.id)) {
      return;
    }
    this.seen.add(run.id);
    if (!readSettings(this.deps.kept.get(keptKey("settings", folder))).commitAfterReview) {
      return;
    }
    // A new run replaces an older refusal: its files are worth a new try.
    this.deps.kept.set(keptKey("pending", folder), { endedAt: run.endedAt || this.deps.now().toISOString() } satisfies Pending);
    this.deps.changed();
  }

  /** A check finished: Review's (or the project settings') answer may now allow the commit. */
  checkDone(result: CheckResult): void {
    // The git check itself is the outcome of a commit; reacting to it would only repeat the same look.
    if (result.kind === "review" || result.kind === "projconf") {
      void this.attempt();
    }
  }

  /** Try the commit once; every refusal and failure is recorded, never thrown. */
  async attempt(): Promise<void> {
    const folder = this.deps.folder();
    const run = this.deps.git();
    if (!folder || !run || this.busy) {
      return;
    }
    const pendingKey = keptKey("pending", folder);
    const pending = readPending(this.deps.kept.get(pendingKey));
    // Nothing waits, or the last try was refused: only a new run or a click tries again.
    if (!pending || pending.failed) {
      return;
    }
    // The choice may have been turned off since the run ended.
    if (!readSettings(this.deps.kept.get(keptKey("settings", folder))).commitAfterReview) {
      this.deps.kept.set(pendingKey, undefined);
      this.deps.changed();
      // No Git step any more: the steps after translation need not wait for it.
      this.deps.ended?.(folder, "nothing");
      return;
    }
    const review = this.deps.check<ReviewCheck>("review");
    // Review's list must have been read after the run ended, or it cannot speak for that run's texts.
    if (!review?.ok || !review.data || (review.startedAt || review.at) < pending.endedAt) {
      return;
    }
    const config = dataOf(this.deps.check<ProjectConfig>("projconf"));
    if (!config) {
      return;
    }
    // Fix (finish review): a new translation run may be writing the same files now; committing them half-written
    // would put a partial language into history. That run's end marks the project pending again, and the Review
    // check after it tries again.
    if (this.deps.writing?.()) {
      return;
    }
    this.busy = true;
    // How this try settled, reported once in finally; null while the commit still waits for Review.
    let settled: { outcome: "ok" | "nothing" | "failed"; why?: string } | null = null;
    try {
      const state = await readGitState(run, folder);
      if (state.state !== "ok") {
        // Not a repository, or no git: there is nothing to commit into; the Finish tab says why.
        this.deps.kept.set(pendingKey, undefined);
        settled = { outcome: "nothing" };
        return;
      }
      const files = classify(state.entries, config.detected.resources).translation;
      if (!files.length) {
        // The run changed no translation file (or they were committed by hand): nothing to do.
        this.deps.kept.set(pendingKey, undefined);
        settled = { outcome: "nothing" };
        return;
      }
      // Fix (finish review): without a branch (a rebase or a checked-out commit) the commit would land on no
      // branch and be lost from view; the person decides there, so the automatic commit stops with the reason.
      if (!state.branch) {
        throw new GitFailed(this.deps.t("No branch is checked out (a rebase or an old commit is open), so nothing was committed."));
      }
      const byTag = waitingByTag(review.data);
      const tags = [...new Set(files.map((f) => sameTag(f.tag || "")))].filter((tag) => (byTag.get(tag) ?? 0) > 0);
      // Fix (finish review): a text Review lists with no language cannot be tied to a file, so it holds every
      // file; before, it never matched a file's tag and the commit went through past it.
      if ((byTag.get("") ?? 0) > 0) {
        tags.push("");
      }
      const narrowed = !!this.deps.narrowed?.(folder);
      if (tags.length || narrowed) {
        // Review still has texts waiting in these languages, or cannot say (narrowed): wait for the next Review check.
        const count = tags.reduce((n, tag) => n + (byTag.get(tag) ?? 0), 0);
        this.deps.kept.set(pendingKey, { ...pending, waiting: { count, tags, ...(narrowed ? { narrowed: true } : {}) } } satisfies Pending);
        return;
      }
      const message = defaultMessage(this.deps.t, files, config.names);
      const done = await commitFiles(run, folder, files, message);
      const last: LastCommit = { sha: done.sha, files: done.files, message, at: this.deps.now().toISOString(), auto: true };
      this.deps.kept.set(keptKey("last", folder), last);
      this.deps.log(`finish: committed ${done.files.length} translation files after review (${done.sha.slice(0, 7)})`);
      if (readSettings(this.deps.kept.get(keptKey("settings", folder))).pushAfterCommit) {
        // The pending record stays (without its waiting line) until the push settles: a missing record tells the
        // steps after translation that the Git step is over (afterRunAuto.checkDone), and a push may still fail.
        this.deps.kept.set(pendingKey, { endedAt: pending.endedAt } satisfies Pending);
        await this.push(run, folder, last);
      }
      this.deps.kept.set(pendingKey, undefined);
      // A failed push is a failed Git step: the steps after it do not run (UI plan 9.6).
      settled = last.push?.state === "failed" ? { outcome: "failed", why: last.push.message } : { outcome: "ok" };
    } catch (err) {
      // GitFailed carries git's own words (a hook's refusal, a locked index); kept for Finish to show.
      const message = err instanceof GitFailed ? err.line : String((err as Error)?.message || err);
      this.deps.kept.set(pendingKey, { ...pending, failed: { message, at: this.deps.now().toISOString() } } satisfies Pending);
      this.deps.log(`finish: automatic commit failed: ${message}`);
      settled = { outcome: "failed", why: message };
    } finally {
      this.busy = false;
      if (settled) {
        this.deps.ended?.(folder, settled.outcome, settled.why);
      }
      this.deps.requestCheck("git", "automatic commit after review");
      this.deps.changed();
    }
  }

  /** Push the commit just made; the outcome is kept on the last commit for Finish (Push Again on failure). */
  private async push(run: GitRun, folder: string, last: LastCommit): Promise<void> {
    const at = () => this.deps.now().toISOString();
    try {
      const state = await readGitState(run, folder);
      const target = state.state === "ok" ? pushTarget(state) : null;
      if (!target || !state.branch) {
        // No remote to push to: Finish names it and offers Open Source Control.
        last.push = { state: "failed", message: this.deps.t("This project has no remote to push to."), at: at() };
      } else {
        await pushBranch(run, folder, state.branch, target, target.setUpstream);
        last.push = { state: "pushed", at: at() };
      }
    } catch (err) {
      last.push = { state: "failed", message: err instanceof GitFailed ? err.line : String((err as Error)?.message || err), at: at() };
    }
    // Re-read first: Undo Commit from Finish may have cleared the record while the push ran.
    if (readLast(this.deps.kept.get(keptKey("last", folder)))?.sha === last.sha) {
      this.deps.kept.set(keptKey("last", folder), last);
    }
  }
}
