/*
 * The automatic commit after a run (UI plan 9.1; owner ruling: a per-project setup choice, Off by default).
 * Review is optional: texts listed there never hold this commit (owner ruling). The project's own commit check
 * still applies.
 *
 * When the open project turned on "Commit the translation files after each run" (stored as commitAfterReview,
 * the key's old name, so saved choices keep working):
 *   0. the project's before-commit steps (its own cleanup, services/afterRunAuto.ts) run right after the write;
 *      the commit waits for them, and is not made when one fails;
 *   1. a run that wrote translation files and ended well (Translate, a Review redo, or a write from the
 *      Problems or Overview screen) marks the project "pending", with the languages it wrote;
 *   2. the changed translation files are read from Git, and only those of a written language are taken (a file
 *      the tool did not write stays for Finish); each language is committed as its own checkpoint commit, by
 *      explicit path on the current branch (the same commit as Finish's button, never the tool's history files,
 *      never anything else the person staged). Before each commit the files' CRLF line endings become LF
 *      (commitPrep.ts), and the project's regenerated lint baseline, when a before-commit step makes one, goes
 *      into the first checkpoint. A text changed later (in Review or anywhere) goes into a later commit;
 *   3. with "Push after committing" also on, that commit is pushed.
 * The outcome (the commit, a push failure with git's message, or a commit not made) is kept for the Finish
 * tab, which shows it with Undo Commit or Push Again. A commit not made is not retried by itself: the next
 * run, or Finish's Commit button, tries again, so a hook that says no never loops.
 *
 * The choices are read where they are kept (finishModel.keptKey), so nothing runs for a project that did
 * not turn this on. Each try that settles a waiting run reports its end through `ended` (ok, nothing to commit,
 * or failed), so the project's own steps after translation run after the Git step (services/afterRunAuto.ts). No vscode import: tested with temporary repositories.
 */
import { AfterRunSteps, CheckKind, CheckResult, ProjectConfig } from "../checks/types";
import { RunState } from "../screens/protocol";
import { KeptStore } from "../screens/tab";
import { safe, t } from "../errorReport";
import { Translate } from "../types";
import { FinishFile, GitFailed, LastCommit, classify, translationPatterns, commitFiles, committingSince, keptKey, pushBranch, pushTarget,
  readGitState, readLast, readSettings, sameTag } from "./finishModel";
import { projectKey } from "../screens/runService";
import { GitRun } from "./gitCli";
import { LINT_BASELINE_FILE, hasBaselineStep, normalizeLineEndings } from "./commitPrep";

/** A run that ended and whose files are still to be committed. */
export interface Pending {
  /** ISO time the run ended. */
  endedAt: string;
  /** The run's id: with endedAt it tells this record from a newer one written while a commit was under way. */
  run?: string;
  /**
   * Languages the tool wrote since the last settled commit: only their files are committed. Absent (a record
   * kept by an earlier version, or a run that did not say) means every language, as "all" does.
   */
  wrote?: string[] | "all";
  /**
   * The automatic commit was refused (git's message), or a step before it failed (`step`, with the step's result);
   * not retried until the next run or a click.
   */
  failed?: { message: string; at: string; step?: true; slow?: true; lock?: string };
}

/** The saved pending record, or null. */
export function readPending(value: unknown): Pending | null {
  const v = value as Pending | null;
  return v && typeof v === "object" && typeof v.endedAt === "string" ? v : null;
}

/**
 * The screens whose runs can leave translation files to commit: a translation run, a Review redo, and the
 * writes of Problems (fixes, edits, removals, imports, Translate Again, and the repairs card's safe fixes and
 * retranslation with their Undo). Fix: Problems and Overview were left out, so their writes were never committed.
 * W9: Overview is no longer a tab; its writes now run from Problems (repairs card) and Translate (row actions).
 * Setup is left out: its after-translation steps run the project's own commands, not the tool's writes.
 */
// "translators": its Edit and It's Fine writes are runs of tab "translators" (the forwarded Problems handlers run with its context).
export const WRITING_TABS = new Set(["translate", "review", "problems", "translators"]);

/** The languages a run wrote in this project folder; null when it wrote none there. */
export function wroteIn(run: RunState, folder: string): string[] | "all" | null {
  if (run.wroteIn) {
    // A run over several projects: only this folder's entry speaks for this project.
    const mine = run.wroteIn.filter((w) => projectKey(w.folder) === projectKey(folder)).flatMap((w) => w.locales);
    return mine.length ? mine : null;
  }
  return run.wrote ?? "all";
}

/** Two writes' languages together; "every language" (also an older record without the list) wins. */
function bothWrote(earlier: Pending | null, now: string[] | "all"): string[] | "all" {
  if (!earlier) {
    return now;
  }
  const before = earlier.wrote ?? "all";
  return before === "all" || now === "all" ? "all" : [...new Set([...before, ...now])];
}

/**
 * Every spelling of the language a translation file holds: the tag in its name, and each tag of the tool's
 * lists that the project settings write to that file name (`file_tags`). Runs and Review name languages the
 * tool's way, so matching on the file name alone would miss a renamed file.
 */
export function languagesOf(file: FinishFile, fileTags: Record<string, string[]> | undefined): string[] {
  const own = sameTag(file.tag || "");
  const named = Object.entries(fileTags ?? {}).filter(([, tags]) => tags.some((x) => sameTag(x) === own)).map(([hub]) => sameTag(hub));
  return [...new Set([own, ...named])];
}

/** The changed translation files in a language the tool wrote; the others are not the tool's to commit. */
export function writtenFiles(files: readonly FinishFile[], wrote: string[] | "all" | undefined,
                             fileTags?: Record<string, string[]>): FinishFile[] {
  if (wrote === undefined || wrote === "all") {
    return [...files];
  }
  const written = new Set(wrote.map(sameTag));
  return files.filter((f) => languagesOf(f, fileTags).some((tag) => written.has(tag)));
}

/** The data of a check, or its last good data while a recheck failed. */
export function dataOf<T>(result: CheckResult<T> | null): T | null {
  return (result?.ok ? result.data : result?.lastGood?.data) ?? null;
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
  /** True while the project's before-commit steps are owed or running: the commit waits for them. Absent: none. */
  preparing?(folder: string): boolean;
  now(): Date;
  log(line: string): void;
  /** The kept values changed: redraw Finish. */
  changed(): void;
  /**
   * The Git step of a run settled: "ok" (committed, and pushed when asked), "nothing" (nothing to commit, or the
   * choice was turned off) or "failed" (with git's words). Not called while the commit waits for other work.
   */
  ended?(folder: string, outcome: "ok" | "nothing" | "failed", why?: string): void;
}

/** Watches runs of the open project, and commits their translation files when the project asked. */
export class AutoCommit {
  /** Run ids already counted, so a finished run's repeated change events mark it once. */
  private readonly seen = new Set<string>();
  /** One attempt at a time: a check finishing during a commit waits for the next one. */
  private busy = false;
  /**
   * Set when a try was asked for while one was under way. Fix: a write that ended during a commit, and the Review
   * check after it, both landed on a busy try and were dropped, so the newer record waited for some later Review
   * check that might never come. The try under way runs once more when it ends.
   */
  private again = false;

  constructor(private readonly deps: AutoCommitDeps) {}

  /** A run changed: one that wrote translations and ended well marks the project pending, if it asked for this. */
  runChanged(run: RunState): void {
    const folder = this.deps.folder();
    // Only an ended, successful run of a tab that writes translations; anything else leaves nothing new to commit.
    // Fix (finish review): a read-only run there (an approval, reading a backup) also marked the project pending;
    // the Git step then settled "nothing" and released the steps after translation. Only a write counts now.
    // Fix: the end of the steps before a translation run is not a translation run's end, so nothing is committed on it.
    if (!folder || run.phase !== "done" || !run.writesTranslations || run.beforeTranslation || run.projectStep || !WRITING_TABS.has(run.tab)
      || this.seen.has(run.id)) {
      return;
    }
    this.seen.add(run.id);
    const wrote = wroteIn(run, folder);
    // A run over other projects only left nothing to commit here.
    if (wrote === null || !readSettings(this.deps.kept.get(keptKey("settings", folder))).commitAfterReview) {
      return;
    }
    const key = keptKey("pending", folder);
    // A new run replaces an older refusal (its files are worth a new try) and keeps the languages still waiting:
    // Problems writes one language per run, and the later run must not drop the earlier one's file.
    this.deps.kept.set(key, { endedAt: run.endedAt || this.deps.now().toISOString(), run: run.id,
      wrote: bothWrote(readPending(this.deps.kept.get(key)), wrote) } satisfies Pending);
    this.deps.changed();
  }

  /** A check finished: a commit put off (settings not read yet, another write under way) is tried again. */
  checkDone(result: CheckResult): void {
    // The git check itself is the outcome of a commit; reacting to it would only repeat the same look.
    if (result.kind === "review" || result.kind === "projconf") {
      // attempt() catches its own failures; safe() is the backstop so a rejection is never left unhandled.
      void safe("automatic commit after check", () => this.attempt(), { quiet: true, severity: "warning",
        what: t("The automatic commit could not be tried.") });
    }
  }

  /**
   * The project's before-commit steps ended. With `failure` the waiting commit is stopped and the reason kept for
   * Finish: the files were not made ready, so committing them would put what the cleanup removes into history.
   * Without one, the commit is tried now.
   */
  prepared(folder: string, failure?: string): void {
    if (failure === undefined) {
      void safe("automatic commit after prepare", () => this.attempt(), { quiet: true, severity: "warning",
        what: t("The automatic commit could not be tried.") });
      return;
    }
    const key = keptKey("pending", folder);
    const pending = readPending(this.deps.kept.get(key));
    // No commit was waiting (the choice was turned off meanwhile): the Languages card still shows the failure.
    if (!pending) {
      return;
    }
    this.deps.kept.set(key, { ...pending, failed: { message: failure, at: this.deps.now().toISOString(), step: true } } satisfies Pending);
    this.deps.log(`finish: not committed, a step before the commit failed: ${failure}`);
    this.deps.changed();
  }

  /** Try the commit once; every refusal and failure is recorded, never thrown. */
  async attempt(): Promise<void> {
    const folder = this.deps.folder();
    const run = this.deps.git();
    if (!folder || !run) {
      return;
    }
    // One try at a time; this ask is kept for when the one under way ends.
    if (this.busy) {
      this.again = true;
      return;
    }
    const pendingKey = keptKey("pending", folder);
    const pending = readPending(this.deps.kept.get(pendingKey));
    // Nothing waits, or the last try was refused: only a new run or a click tries again.
    if (!pending || pending.failed) {
      return;
    }
    // The project's cleanup has not run on these files yet; prepared() tries again when it has.
    if (this.deps.preparing?.(folder)) {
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
    const config = dataOf(this.deps.check<ProjectConfig>("projconf"));
    if (!config) {
      return;
    }
    // Fix (finish review): a new translation run may be writing the same files now; committing them half-written
    // would put a partial language into history. That run's end marks the project pending again and tries again.
    if (this.deps.writing?.()) {
      return;
    }
    // A click's commit is under way (its checks take minutes): a second git would only fail on its lock. A later
    // check tries again.
    if (committingSince(folder)) {
      return;
    }
    this.busy = true;
    // A short write (one Problems row) can end while this commit is under way and replace the record. Fix: the
    // older try then cleared it, so the newer write was never committed; a newer record is now left alone.
    const superseded = () => {
      const now = readPending(this.deps.kept.get(pendingKey));
      return !!now && (now.endedAt !== pending.endedAt || now.run !== pending.run);
    };
    const keep = (value: Pending | undefined) => {
      if (!superseded()) {
        this.deps.kept.set(pendingKey, value);
      }
    };
    // How this try settled, reported once in finally; null when it did not get that far.
    let settled: { outcome: "ok" | "nothing" | "failed"; why?: string } | null = null;
    try {
      const state = await readGitState(run, folder);
      if (state.state !== "ok") {
        // Not a repository, or no git: there is nothing to commit into; the Finish tab says why.
        keep(undefined);
        settled = { outcome: "nothing" };
        return;
      }
      const fileTags = config.config?.file_tags;
      // Only files in a language the tool wrote: another changed translation file is the person's to commit.
      const files = writtenFiles(classify(state.entries, translationPatterns(config)).translation, pending.wrote, fileTags);
      if (!files.length) {
        // The run changed no translation file (or they were committed by hand): nothing to do.
        keep(undefined);
        settled = { outcome: "nothing" };
        return;
      }
      // Fix (finish review): without a branch (a rebase or a checked-out commit) the commit would land on no
      // branch and be lost from view; the person decides there, so the automatic commit stops with the reason.
      if (!state.branch) {
        throw new GitFailed(this.deps.t("No branch is checked out (a rebase or an old commit is open), so nothing was committed."));
      }
      // One commit per language, in file order of first appearance, so the log reads one language at a time. No
      // language is held back for review (owner ruling: review is optional).
      const groups = new Map<string, FinishFile[]>();
      for (const f of files) {
        const tag = sameTag(f.tag || "");
        groups.set(tag, [...(groups.get(tag) ?? []), f]);
      }
      // The regenerated lint baseline travels with the first checkpoint: the project's own before-commit step
      // rewrote it because of these translation files, and its commit check refuses them without it. Only when
      // the project has such a step, so a hand edit of the file is never swept into a translation commit.
      const baseline = hasBaselineStep(dataOf<AfterRunSteps>(this.deps.check<AfterRunSteps>("after_run")))
        ? state.entries.find((e) => e.path === LINT_BASELINE_FILE && e.change !== "deleted") : undefined;
      const extra: FinishFile[] = baseline ? [{ ...baseline, tag: null }] : [];
      const made: NonNullable<LastCommit["earlier"]> = [];
      let last: LastCommit | null = null;
      for (const group of groups.values()) {
        const batch = [...group, ...(made.length ? [] : extra)];
        // LF endings first, so the commit holds exactly the text the tool wrote (never fatal).
        await normalizeLineEndings(run, folder, batch, (line) => this.deps.log(line));
        const message = defaultMessage(this.deps.t, group, config.names);
        // A click can start its own commit during the awaits above. Fix: commitFiles then refused with "already
        // running", which was kept as a failure and never retried. Leave the record waiting; a later check tries.
        if (committingSince(folder)) {
          return;
        }
        const commit = commitFiles(run, folder, batch, message);
        // Redraw now that the commit is recorded as under way, so the tab says "committing now" while the checks run.
        this.deps.changed();
        const done = await commit;
        // Newest first: the commit just made leads, the ones before it follow for Undo Commit.
        last = { sha: done.sha, files: done.files, message, at: this.deps.now().toISOString(), auto: true,
          ...(made.length ? { earlier: [...made] } : {}) };
        made.unshift({ sha: done.sha, files: done.files, message });
        // Kept after each commit, so a refusal of a later one leaves the earlier commits undoable.
        this.deps.kept.set(keptKey("last", folder), last);
        this.deps.log(`finish: committed ${done.files.length} translation files after the run (${done.sha.slice(0, 7)})`);
      }
      if (last && readSettings(this.deps.kept.get(keptKey("settings", folder))).pushAfterCommit) {
        // The pending record stays until the push settles: a missing record tells the steps after translation
        // that the Git step is over (afterRunAuto.checkDone), and a push may still fail. Pushed once, after the
        // last checkpoint, never once per language.
        await this.push(run, folder, last);
      }
      keep(undefined);
      // A failed push is a failed Git step: the steps after it do not run (UI plan 9.6).
      settled = last?.push?.state === "failed" ? { outcome: "failed", why: last?.push?.message } : { outcome: "ok" };
    } catch (err) {
      // GitFailed carries git's own words (a hook's refusal, a locked index); kept for Finish to show.
      const message = err instanceof GitFailed ? err.line : String((err as Error)?.message || err);
      // Which kind it was decides the tab's words and button: a stopped commit is not a refusal.
      const slow = err instanceof GitFailed && err.result?.reason === "timeout";
      const lock = err instanceof GitFailed ? err.lock : undefined;
      keep({ ...pending, failed: { message, at: this.deps.now().toISOString(), ...(slow ? { slow: true as const } : {}),
        ...(lock ? { lock } : {}) } });
      this.deps.log(`finish: automatic commit failed: ${message}`);
      settled = { outcome: "failed", why: message };
    } finally {
      this.busy = false;
      // With a newer write waiting, the Git step is not over: that record's own try reports the end.
      if (settled && !superseded()) {
        this.deps.ended?.(folder, settled.outcome, settled.why);
      }
      this.deps.requestCheck("git", "automatic commit");
      this.deps.changed();
      // A try asked for meanwhile (a newer write's end, a check) runs now; it reads the record afresh and
      // returns at once when nothing new waits, so this cannot loop.
      if (this.again) {
        this.again = false;
        void safe("automatic commit retry", () => this.attempt(), { quiet: true, severity: "warning",
          what: t("The automatic commit could not be tried.") });
      }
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
