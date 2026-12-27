/*
 * Translate > Finish: what Git says about the project, which changed files are translation files, and the
 * three writes the tab offers (UI plan 9.1, work item 14):
 *   - commit only the listed files, by explicit path, on the current branch (owner ruling D7), leaving
 *     anything else the person staged untouched;
 *   - undo that commit while it is not pushed (the files keep their new text, only the commit goes);
 *   - push it to the branch's remote, on its own click.
 *
 * Which files are listed: only files Git reports changed that match a translation file pattern of the
 * project (`resources[].pattern` of the settings in force and of detection, `{file_tag}` standing for the
 * language, and only where that part is a language tag or one the project spells, since a pattern matches any
 * name and the automatic commit acts on this list), never an English source file. The tool's own history files under `.saropa/translate/`
 * (levels.jsonl, parked.jsonl, provenance/*.jsonl) are a separate list, unticked by default: they are
 * committed only when the person ticks them.
 *
 * The per-project choices "Commit the translation files after each run" and "Push after committing" (both
 * Off by default) and the last commit the tab made are kept in the extension's own store, keyed by the
 * project folder, so nothing is written into the project to remember them.
 *
 * No vscode import: tested against temporary repositories.
 */
import * as fs from "fs";
import * as os from "os";
import * as path from "path";

import { FilePattern, ProjectConfig } from "../checks/types";
import { COMMIT_TIMEOUT_MS, GitResult, GitRun, PUSH_TIMEOUT_MS } from "./gitCli";
import { isLanguageTag } from "./languageTags";
import { OLD_PROJECT_FOLDER, PROJECT_FOLDER } from "../projectFolder";

/** How Git sees one changed file. */
export type Change = "modified" | "added" | "deleted" | "renamed" | "untracked" | "conflict";

/** One changed file, its path relative to the project folder with forward slashes. */
export interface GitEntry {
  path: string;
  change: Change;
}

/** The answer of the "git" check (checks/kinds/git.ts). */
export interface GitData {
  /**
   * ok: a repository; no_repo: the project folder is not in a Git repository; no_git: the git program was
   * not found. The two last are states with their own sentence, not failures.
   */
  state: "ok" | "no_repo" | "no_git";
  /** The project folder relative to the repository root ("" at the root, "app/" in a sub-folder). */
  prefix: string;
  /** The current branch, or null when no branch is checked out (detached). */
  branch: string | null;
  /** The commit checked out, or null in a repository with no commit yet. */
  head: string | null;
  /** The branch's upstream, split into remote and branch, or null when it has none. */
  upstream: { remote: string; branch: string } | null;
  /** Commits on this branch that the upstream does not have; null without an upstream. */
  ahead: number | null;
  /** The repository's remotes ("origin"), for a first push of a branch with no upstream. */
  remotes: string[];
  /** Every changed file inside the project folder. */
  entries: GitEntry[];
}

/** Where the tool's history files are: its own folder in the project. */
export const HISTORY_DIR = PROJECT_FOLDER;

/**
 * The made-by file beside each saropa.com language file (`de.prov.json` beside `de.json`), the one suffix the tool's
 * `hub.adapters.html_tm.PROV_SUFFIX` writes. The tool writes a record there for every value it writes, so the file
 * changes with its language file and is committed with it.
 */
export const MADE_BY_SUFFIX = ".prov.json";
const JSON_SUFFIX = ".json";

/** A file the Finish tab lists, with the language its name holds (translation files only). */
export interface FinishFile extends GitEntry {
  /** The language tag from the file name ({file_tag}), as written there; null for a history file. */
  tag: string | null;
}

/** The changed files sorted into the two lists the tab shows. */
export interface FinishFiles {
  translation: FinishFile[];
  history: FinishFile[];
}

/** Characters with a meaning in a regular expression, escaped in a pattern's literal parts. */
const REGEX_SPECIAL = /[.*+?^${}()|[\]\\]/g;

/**
 * A matcher for one translation file pattern: `lib/l10n/app_{file_tag}.arb` matches `lib/l10n/app_fr.arb` and
 * gives "fr". Case-insensitive, because Windows and macOS treat file names that way and Git reports them as
 * they are on disk. Null for a pattern without `{file_tag}` (it names one file, which is the source).
 */
export function patternMatcher(pattern: string): ((file: string) => string | null) | null {
  const clean = pattern.replace(/\\/g, "/").replace(/^\.\//, "");
  if (!clean.includes("{file_tag}")) {
    return null;
  }
  const source = clean.split("{file_tag}").map((part) => part.replace(REGEX_SPECIAL, "\\$&")).join("([^/]+)");
  const re = new RegExp(`^${source}$`, "i");
  return (file) => {
    const m = re.exec(file);
    // Every {file_tag} in a pattern names the same language; the first is enough.
    return m ? m[1] : null;
  };
}

/** True for one of the tool's history files: levels.jsonl, parked.jsonl, or a provenance/*.jsonl file. */
export function isHistoryFile(file: string): boolean {
  const lower = file.toLowerCase();
  // The old folder counts too. Fix: after the tool moved it, the deletions under the old name were never
  // listed, so a commit added the new copies and left the old ones in the repository.
  const dir = [HISTORY_DIR, OLD_PROJECT_FOLDER].map((d) => d + "/").find((d) => lower.startsWith(d));
  if (!dir) {
    return false;
  }
  const rest = lower.slice(dir.length);
  // parked.jsonl (texts a run held back) was in neither list, so a change to it was never shown at all.
  return rest === "levels.jsonl" || rest === "parked.jsonl"
    || (rest.startsWith("provenance/") && rest.endsWith(".jsonl") && !rest.slice(11).includes("/"));
}

/**
 * Every translation file pattern of a project: the settings in force, then what detection finds on disk (a
 * manifest the settings leave out). Fix: only detection was used, and it cannot guess sets listed by hand, so
 * their changed files were reported as matching the last commit.
 */
export function translationPatterns(config: ProjectConfig): FilePattern[] {
  // A tool older than `config.resources` sends none; detection alone then answers, as before.
  const all: FilePattern[] = [...(config.config?.resources ?? []), ...(config.detected?.resources ?? [])];
  // Every spelling of a language the project declares or holds, so an unusual one is never hidden: the listed
  // languages (a resource's own list is a part of them), those found on disk, named ones and file spellings.
  const spelled = config.config?.file_tags ?? {};
  const tags = [...(config.config?.locales ?? []), ...(config.detected?.locales ?? []),
    ...(config.detected?.resources ?? []).flatMap((r) => r.locales ?? []), ...Object.keys(config.names ?? {}),
    ...Object.keys(config.config?.language_names ?? {}), ...Object.keys(spelled), ...Object.values(spelled).flat()];
  return all.flatMap((r) => [{ source: r.source, pattern: r.pattern, tags }, ...madeByPatterns(r, tags)]);
}

/**
 * The made-by file pattern of a page-texts set (saropa.com: `tm/{file_tag}.prov.json` beside `tm/{file_tag}.json`),
 * or none. Owner decision: the tool's Commit tab commits the site's translation files, and the made-by record the
 * tool writes beside each value must go in the same commit, or the site's upgrade step would not see the tool's mark.
 */
function madeByPatterns(r: FilePattern, tags: readonly string[]): FilePattern[] {
  // Only page texts keep a made-by file, and only a pattern ending in .json has one beside it.
  if (!r.catalogs || !r.pattern.endsWith(JSON_SUFFIX) || r.pattern.endsWith(MADE_BY_SUFFIX)) {
    return [];
  }
  return [{ source: r.source, pattern: r.pattern.slice(0, -JSON_SUFFIX.length) + MADE_BY_SUFFIX, tags }];
}

/**
 * True when the text a pattern captured names a language: a real language tag, or one the project spells.
 * Fix: {file_tag} matches any name, so a settings pattern such as `web/{file_tag}.json` listed (and could
 * auto-commit) the person's own `web/app.json` or `web/manifest.json`.
 */
function namesLanguage(tag: string, known: readonly string[]): boolean {
  const want = sameTag(tag);
  return isLanguageTag(tag) || known.some((k) => sameTag(k) === want);
}

/**
 * Sort the changed files into translation files and history files; anything else is left out (the person's
 * own code changes are never offered for a translation commit). English source files are left out too: the
 * tool never writes them, so a change there is the person's.
 */
export function classify(entries: readonly GitEntry[], resources: readonly FilePattern[]): FinishFiles {
  const matchers = resources.map((r) => ({ match: patternMatcher(r.pattern), known: r.tags ?? [] }));
  // Every set's English file, not only the matching set's own: one set's pattern can match another's English
  // (`strings.{file_tag}.json` beside a second set of the same shape), and that file is still the person's.
  const sources = new Set(resources.map((r) => r.source.replace(/\\/g, "/").replace(/^\.\//, "").toLowerCase()));
  const translation: FinishFile[] = [];
  const history: FinishFile[] = [];
  for (const e of entries) {
    if (isHistoryFile(e.path)) {
      history.push({ ...e, tag: null });
      continue;
    }
    // English is never offered, whichever pattern would match it.
    if (sources.has(e.path.toLowerCase())) {
      continue;
    }
    for (const { match, known } of matchers) {
      const tag = match ? match(e.path) : null;
      // A capture that names no language is another file that happens to sit beside the translations.
      if (tag && namesLanguage(tag, known)) {
        translation.push({ ...e, tag });
        break;
      }
    }
  }
  const byPath = (a: FinishFile, b: FinishFile) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0);
  return { translation: translation.sort(byPath), history: history.sort(byPath) };
}

/** A language tag in one spelling, so "pt_BR" in a file name and "pt-BR" in the tool's lists compare equal. */
export function sameTag(tag: string): string {
  return tag.replace(/_/g, "-").toLowerCase();
}

// ---- reading -------------------------------------------------------------------------------------

/** The kind of a change from the two status letters of porcelain v2 (index, then work tree). */
function changeOf(xy: string): Change {
  if (xy.includes("D")) {
    return "deleted";
  }
  if (xy.includes("R") || xy.includes("C")) {
    return "renamed";
  }
  if (xy.includes("A")) {
    return "added";
  }
  return "modified";
}

/** The first `count` space-separated fields of a record, then the rest (a path may hold spaces). */
function fields(record: string, count: number): { head: string[]; rest: string } {
  const head: string[] = [];
  let at = 0;
  for (let i = 0; i < count; i++) {
    const next = record.indexOf(" ", at);
    // A record shorter than its kind's shape is not one git writes; the caller skips it.
    if (next < 0) {
      return { head, rest: "" };
    }
    head.push(record.slice(at, next));
    at = next + 1;
  }
  return { head, rest: record.slice(at) };
}

/**
 * Read `git status --porcelain=v2 --branch -z`: the branch headers and every changed file. Paths are made
 * relative to the project folder by removing `prefix`; a file outside the folder (the repository is larger
 * than the project) is left out.
 */
export function parseStatus(text: string, prefix: string, remotes: readonly string[] = []): Omit<GitData, "state" | "prefix" | "remotes"> {
  const records = text.split("\0");
  const out: Omit<GitData, "state" | "prefix" | "remotes"> = { branch: null, head: null, upstream: null, ahead: null, entries: [] };
  let upstream: string | null = null;
  const lowerPrefix = prefix.toLowerCase();
  const add = (repoPath: string, change: Change) => {
    // Git reports paths from the repository root; only those inside the project folder belong to it.
    if (lowerPrefix && !repoPath.toLowerCase().startsWith(lowerPrefix)) {
      return;
    }
    out.entries.push({ path: repoPath.slice(prefix.length), change });
  };
  for (let i = 0; i < records.length; i++) {
    const r = records[i];
    if (!r) {
      continue;
    }
    if (r.startsWith("# branch.oid ")) {
      const oid = r.slice(13).trim();
      // "(initial)": a repository with no commit yet has no HEAD to compare or undo.
      out.head = oid === "(initial)" ? null : oid;
    } else if (r.startsWith("# branch.head ")) {
      const head = r.slice(14).trim();
      out.branch = head === "(detached)" ? null : head;
    } else if (r.startsWith("# branch.upstream ")) {
      upstream = r.slice(18).trim();
    } else if (r.startsWith("# branch.ab ")) {
      const m = /^\+(\d+) -(\d+)$/.exec(r.slice(12).trim());
      out.ahead = m ? Number(m[1]) : null;
    } else if (r.startsWith("1 ")) {
      const f = fields(r, 8);
      if (f.rest) {
        add(f.rest, changeOf(f.head[1]));
      }
    } else if (r.startsWith("2 ")) {
      const f = fields(r, 9);
      if (f.rest) {
        add(f.rest, "renamed");
      }
      // A rename record is followed by its old path, which is not a change of its own.
      i += 1;
    } else if (r.startsWith("u ")) {
      const f = fields(r, 10);
      if (f.rest) {
        add(f.rest, "conflict");
      }
    } else if (r.startsWith("? ")) {
      add(r.slice(2), "untracked");
    }
  }
  // The remote list tells "my/remote/main" apart (remote "my/remote", branch "main").
  out.upstream = upstream ? splitUpstream(upstream, remotes) : null;
  return out;
}

/**
 * "origin/main" into remote and branch. A remote's name may hold a slash, so a known remote that starts the
 * text wins; otherwise the text is split at its first slash.
 */
export function splitUpstream(upstream: string, remotes: readonly string[]): { remote: string; branch: string } {
  const known = remotes.filter((r) => upstream.startsWith(r + "/")).sort((a, b) => b.length - a.length)[0];
  if (known) {
    return { remote: known, branch: upstream.slice(known.length + 1) };
  }
  const slash = upstream.indexOf("/");
  return slash > 0 ? { remote: upstream.slice(0, slash), branch: upstream.slice(slash + 1) } : { remote: upstream, branch: "" };
}

/** Thrown when git answered with an error; `line` is git's own last words, for the screen. */
export class GitFailed extends Error {
  /** `lock`: the Git lock file that blocks the commit, when that is the cause. */
  constructor(readonly line: string, readonly result?: GitResult, readonly lock?: string) {
    super(line);
    this.name = "GitFailed";
  }
}

/** The useful part of git's error output: its last non-empty lines, bounded, never empty. */
export function gitMessage(r: GitResult): string {
  if (r.reason === "missing") {
    return "Git was not found on this PC.";
  }
  if (r.reason === "timeout") {
    return "Git did not answer in time.";
  }
  if (r.reason === "stopped") {
    return "Git was stopped.";
  }
  const lines = (r.stderr || r.stdout).split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  // "hint:" lines are git's advice for terminal users; the error itself is what the person needs.
  const real = lines.filter((l) => !/^hint:/i.test(l));
  const text = (real.length ? real : lines).slice(-3).join(" ");
  return text.length > 400 ? text.slice(0, 397) + "..." : text || "Git ended with an error.";
}

/** Read the state of the project's repository: two quick reads, nothing written (no index lock either). */
export async function readGitState(run: GitRun, folder: string): Promise<GitData> {
  const empty: GitData = { state: "ok", prefix: "", branch: null, head: null, upstream: null, ahead: null, remotes: [], entries: [] };
  const where = await run(["rev-parse", "--show-prefix"], folder);
  if (where.reason === "missing") {
    return { ...empty, state: "no_git" };
  }
  // Not a repository (or a folder Git refuses, such as one owned by another user): a state, with its sentence.
  if (where.code !== 0) {
    if (/not a git repository/i.test(where.stderr)) {
      return { ...empty, state: "no_repo" };
    }
    throw new GitFailed(gitMessage(where), where);
  }
  const prefix = where.stdout.trim().replace(/\\/g, "/");
  const status = await run(["status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all", "--", "."], folder);
  if (status.code !== 0) {
    throw new GitFailed(gitMessage(status), status);
  }
  const remotesOut = await run(["remote"], folder);
  // Without the remote list a push of a new branch has nowhere to go; the rest of the state still holds.
  const remotes = remotesOut.code === 0 ? remotesOut.stdout.split(/\r?\n/).map((l) => l.trim()).filter(Boolean) : [];
  return { ...parseStatus(status.stdout, prefix, remotes), state: "ok", prefix, remotes };
}

// ---- writing -------------------------------------------------------------------------------------

/**
 * A path the commit may name: relative, inside the project, no parent steps. The paths come from the tab's
 * own list, so this is a second guard, never the only one.
 */
export function safePath(file: string): boolean {
  return !!file && !file.startsWith("/") && !/^[A-Za-z]:/.test(file) && !file.split("/").includes("..") && !file.includes("\0");
}

/** The commit's outcome: its id and the files it holds. */
export interface CommitDone {
  sha: string;
  files: string[];
}

/** Longest command line kept under Windows' limit; longer path lists go to git on its standard input. */
const MAX_ARGS_CHARS = 24_000;

/** Run git and throw its message when it fails. */
async function must(run: GitRun, args: string[], folder: string, timeoutMs?: number): Promise<GitResult> {
  const r = await run(args, folder, timeoutMs ? { timeoutMs } : undefined);
  if (r.code !== 0) {
    throw new GitFailed(gitMessage(r), r);
  }
  return r;
}

/**
 * Commits under way, by project folder: the start time (the screen shows it, no second commit starts) and the
 * controller Stop aborts, so the automatic commit can be stopped like a click's.
 */
const committing = new Map<string, { since: string; stop: AbortController }>();

/** When the commit now under way in this folder started (ISO), or null when none is. */
export function committingSince(folder: string): string | null {
  return committing.get(folder)?.since ?? null;
}

/** Stop the commit under way in this folder, whoever started it; nothing happens when none is. */
export function stopCommit(folder: string): void {
  committing.get(folder)?.stop.abort();
}

/** The usual limit of a commit, and the one a project gets once its commit check ran past the usual one. */
export const USUAL_LIMIT_MINUTES = COMMIT_TIMEOUT_MS / 60_000;
export const LONG_LIMIT_MINUTES = 60;

/** The minutes a commit of this project may take, from the extension's store. */
export function commitLimitMinutes(kept: { get(key: string): unknown } | undefined, folder: string): number {
  return kept?.get(keptKey("limit", folder)) === LONG_LIMIT_MINUTES ? LONG_LIMIT_MINUTES : USUAL_LIMIT_MINUTES;
}

/**
 * A commit ran past `minutes`: the project's later commits get the long limit. Fix: a commit check slower than the
 * usual limit ended every automatic commit, run after run. The long limit still ends a check that never returns,
 * and Stop ends it sooner.
 */
export function noteSlowCommit(kept: { set(key: string, value: unknown): unknown } | undefined, folder: string): void {
  kept?.set(keptKey("limit", folder), LONG_LIMIT_MINUTES);
}

/** The repository's own Git folder (a linked work tree has its own), or null when Git cannot say. */
async function gitDirOf(run: GitRun, folder: string): Promise<string | null> {
  const r = await run(["rev-parse", "--git-dir"], folder);
  const out = r.stdout.trim();
  return r.code === 0 && out ? path.resolve(folder, out) : null;
}

/** The index lock file of this repository when one exists, else null. */
export async function indexLock(run: GitRun, folder: string): Promise<string | null> {
  const dir = await gitDirOf(run, folder);
  const file = dir ? path.join(dir, "index.lock") : null;
  return file && fs.existsSync(file) ? file : null;
}

/**
 * Remove the lock files a commit this tool ended left behind: a killed git cannot remove its own, and every later
 * commit would fail on them. Only files written since that commit began are touched. Returns the path of a lock
 * that could not be removed, else null.
 */
function removeOwnLocks(dir: string, since: number): string | null {
  let left: string | null = null;
  let names: string[];
  try {
    // `commit --only` holds index.lock and a second index of its own (next-index-<pid>.lock).
    names = fs.readdirSync(dir).filter((n) => n === "index.lock" || /^next-index-\d+\.lock$/.test(n));
  } catch {
    return null;
  }
  for (const name of names) {
    const file = path.join(dir, name);
    try {
      // Two seconds of slack: some file systems store coarser times than the clock.
      if (fs.statSync(file).mtimeMs >= since - 2000) {
        fs.rmSync(file, { force: true });
      }
    } catch {
      // Still held (a program of the hook is alive) or not readable: the person is told which file.
      left = file;
    }
  }
  return left;
}

/**
 * Commit exactly these files with this message on the current branch. New files are added first (git can
 * only commit a file it tracks); `--only` then commits these paths as they are on disk and leaves whatever
 * else is staged as it was. `--literal-pathspecs`: a file name holding `*` or `[` is that file, not a pattern.
 * Hooks run as for any commit (the project's own commit check included); a refusal comes back as its message.
 * They may take minutes, so the commit has its own long limit and `signal` stops it. A commit ended either way
 * leaves no lock of its own and no file it added still staged.
 */
export async function commitFiles(run: GitRun, folder: string, files: readonly FinishFile[], message: string,
  options: { signal?: AbortSignal; timeoutMs?: number } = {}): Promise<CommitDone> {
  // Recorded before the first await, so a second commit (a click during the automatic one) is refused at once
  // instead of failing on the first one's lock.
  if (committing.has(folder)) {
    throw new GitFailed("A commit is already running.");
  }
  const stop = new AbortController();
  committing.set(folder, { since: new Date().toISOString(), stop });
  // The caller's own signal and Stop from the screen both end the commit.
  const forward = () => stop.abort();
  options.signal?.addEventListener("abort", forward, { once: true });
  if (options.signal?.aborted) {
    stop.abort();
  }
  try {
    return await commitNow(run, folder, files, message, { ...options, signal: stop.signal });
  } finally {
    options.signal?.removeEventListener("abort", forward);
    committing.delete(folder);
  }
}

/** The work of commitFiles, inside its record of a commit under way. */
async function commitNow(run: GitRun, folder: string, files: readonly FinishFile[], message: string,
  options: { signal?: AbortSignal; timeoutMs?: number }): Promise<CommitDone> {
  const paths = files.map((f) => f.path);
  if (!paths.length || !paths.every(safePath)) {
    throw new GitFailed("No files to commit.");
  }
  if (!message.trim()) {
    throw new GitFailed("The commit message is empty.");
  }
  // A lock already there would fail the commit with git's long advice; named here so the screen can offer its removal.
  const dir = await gitDirOf(run, folder);
  const held = dir ? path.join(dir, "index.lock") : null;
  if (held && fs.existsSync(held)) {
    throw new GitFailed("Git's lock file exists.", undefined, held);
  }
  // New files first: git commits only files it tracks.
  const added = files.filter((f) => f.change === "untracked").map((f) => f.path);
  for (const batch of batches(added)) {
    await must(run, ["--literal-pathspecs", "add", "--", ...batch], folder);
  }
  const before = await run(["rev-parse", "--verify", "-q", "HEAD"], folder);
  const started = Date.now();
  // One commit holds every language of a run, so the paths can pass the Windows command-line limit: they then go
  // to git in a file (NUL separated) instead.
  let listDir: string | null = null;
  try {
    let spec = ["--", ...paths];
    if (paths.join(" ").length > MAX_ARGS_CHARS) {
      listDir = fs.mkdtempSync(path.join(os.tmpdir(), "saropa-commit-"));
      const list = path.join(listDir, "paths");
      fs.writeFileSync(list, paths.join("\0"), "utf8");
      spec = [`--pathspec-from-file=${list}`, "--pathspec-file-nul"];
    }
    const r = await run(["--literal-pathspecs", "commit", "--only", "-m", message, ...spec], folder,
      { timeoutMs: options.timeoutMs ?? COMMIT_TIMEOUT_MS, signal: options.signal, tree: true });
    if (r.code !== 0) {
      let left: string | null = null;
      if (r.reason === "timeout" || r.reason === "stopped") {
        left = dir ? removeOwnLocks(dir, started) : null;
        // Git can be ended after the commit exists (a slow step after it): then it was made, and is reported so.
        const now = await run(["log", "-1", "--format=%H%n%P%n%s"], folder);
        const [sha, parents, subject] = now.stdout.split("\n");
        // Git's %s is the whole first paragraph joined by spaces. Fix: comparing the first line only called a
        // commit with a two-line message "not made" although it was.
        const wanted = message.trim().split(/\r?\n[ \t]*\r?\n/)[0].split(/\r?\n/).map((l) => l.trim()).join(" ");
        if (now.code === 0 && sha !== before.stdout.trim()) {
          // Fix: a commit-message hook that rewrites the subject made a made commit read as not made. The new
          // commit is also ours when it sits directly on the old one and holds every file asked for.
          if (subject.trim() === wanted || (parents.trim() === before.stdout.trim() && await headHolds(run, folder, paths))) {
            return { sha: sha.trim(), files: paths };
          }
        }
      }
      throw new GitFailed(gitMessage(r), r, left ?? undefined);
    }
  } catch (err) {
    // A refused commit (a hook said no) must leave the index as it was: the new files added above are
    // unstaged again, so the person's next commit does not carry them by surprise. `rm --cached` works in a
    // repository with no commit yet, where `reset` has no HEAD to read.
    for (const batch of batches(added)) {
      await run(["--literal-pathspecs", "rm", "-q", "--cached", "--", ...batch], folder);
    }
    throw err;
  } finally {
    if (listDir) {
      fs.rmSync(listDir, { recursive: true, force: true });
    }
  }
  const after = await must(run, ["rev-parse", "HEAD"], folder);
  const sha = after.stdout.trim();
  // The same commit as before means git committed nothing (for example a hook that changed its mind).
  if (before.code === 0 && before.stdout.trim() === sha) {
    throw new GitFailed("Git made no commit.");
  }
  return { sha, files: paths };
}

/** True when the newest commit changed every one of these paths (relative to the project folder). */
async function headHolds(run: GitRun, folder: string, paths: readonly string[]): Promise<boolean> {
  const r = await run(["diff-tree", "--root", "--no-commit-id", "--no-renames", "--relative", "--name-only", "-r", "-z", "HEAD"], folder);
  const held = new Set(r.stdout.split("\0"));
  return r.code === 0 && paths.every((p) => held.has(p));
}

/** Split a path list into command lines that stay under the Windows limit. */
export function batches(paths: readonly string[]): string[][] {
  const out: string[][] = [];
  let current: string[] = [];
  let size = 0;
  for (const p of paths) {
    if (current.length && size + p.length + 1 > MAX_ARGS_CHARS) {
      out.push(current);
      current = [];
      size = 0;
    }
    current.push(p);
    size += p.length + 1;
  }
  if (current.length) {
    out.push(current);
  }
  return out;
}

/** Why an Undo Commit cannot run, in the tab's words (the controller turns the key into a sentence). */
export type UndoRefusal = "moved" | "first" | "pushed";

/**
 * Undo the tab's last commit while it is still the newest one and not pushed: the branch steps back one
 * commit and the files are unstaged again, so their new text stays on disk as before the commit and nothing
 * else the person staged changes. Returns a refusal key instead of acting when the commit moved on, was
 * the first commit of the repository, or is already on the remote (undoing it then would rewrite history).
 */
export async function undoCommit(run: GitRun, folder: string, sha: string, files: readonly string[]): Promise<UndoRefusal | null> {
  const head = await must(run, ["rev-parse", "HEAD"], folder);
  if (head.stdout.trim() !== sha) {
    return "moved";
  }
  const parent = await run(["rev-parse", "--verify", "-q", `${sha}^`], folder);
  if (parent.code !== 0) {
    return "first";
  }
  const upstream = await run(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"], folder);
  if (upstream.code === 0) {
    // Exit 0: the commit is already in the upstream branch, so it was pushed.
    const pushed = await run(["merge-base", "--is-ancestor", sha, "@{u}"], folder);
    if (pushed.code === 0) {
      return "pushed";
    }
  }
  // Fix (finish review): a commit pushed to a remote branch that is not this branch's upstream (a first push
  // under another name, a push from Source Control to a second remote) was undone as if never shared, which
  // rewrites published history. Any remote-tracking branch that holds it counts as pushed. A failed read is
  // treated the same way: Undo is refused rather than risk it.
  const remote = await run(["for-each-ref", "--contains", sha, "--format=%(refname)", "refs/remotes"], folder);
  if (remote.code !== 0 || remote.stdout.trim()) {
    return "pushed";
  }
  await must(run, ["reset", "--soft", "HEAD~1"], folder);
  const paths = files.filter(safePath);
  for (const batch of batches(paths)) {
    // -q: reset says "Unstaged changes after reset" otherwise, which is not an error.
    await must(run, ["--literal-pathspecs", "reset", "-q", "HEAD", "--", ...batch], folder);
  }
  return null;
}

/** A remote or branch name git itself gave; refused when it could be read as an option. */
function safeRef(name: string): boolean {
  return !!name && !name.startsWith("-") && !/\s/.test(name);
}

/**
 * Push the current branch: to its upstream when it has one, else to `remote` under the same name, setting
 * it as the upstream so the next push needs no choice. Runs only from the person's click (or the project's
 * own "Push after committing" choice); no force, ever.
 */
export async function pushBranch(run: GitRun, folder: string, branch: string, target: { remote: string; branch: string },
  setUpstream: boolean): Promise<void> {
  if (!safeRef(branch) || !safeRef(target.remote) || !safeRef(target.branch)) {
    throw new GitFailed("The branch or remote name is not one this tab can push.");
  }
  const args = ["push", ...(setUpstream ? ["-u"] : []), target.remote, `${branch}:${target.branch}`];
  await must(run, args, folder, PUSH_TIMEOUT_MS);
}

/** Where a push of this state goes: the upstream, else origin (or the only remote) under the same name. */
export function pushTarget(data: GitData): { remote: string; branch: string; setUpstream: boolean } | null {
  if (!data.branch) {
    return null;
  }
  if (data.upstream && data.upstream.branch) {
    return { ...data.upstream, setUpstream: false };
  }
  const remote = data.remotes.includes("origin") ? "origin" : data.remotes.length === 1 ? data.remotes[0] : null;
  return remote ? { remote, branch: data.branch, setUpstream: true } : null;
}

// ---- what the extension keeps per project --------------------------------------------------------

/** The two per-project choices; both Off unless the person turns them on (owner ruling). */
export interface FinishSettings {
  commitAfterReview: boolean;
  pushAfterCommit: boolean;
}

/** The last commit the tab (or the automatic commit) made in a project, kept for Undo Commit and Push. */
export interface LastCommit {
  sha: string;
  files: string[];
  message: string;
  /** ISO time of the commit. */
  at: string;
  /** True when the project's automatic-commit choice made it, not a click. */
  auto: boolean;
  /**
   * Earlier commits of the same automatic try, newest first. Only records kept by a version that committed one
   * language at a time have them; a run is now one commit. Undo Commit steps back one commit at a time, so after it undoes `sha` the newest of these becomes the
   * last commit and can be undone next.
   */
  earlier?: { sha: string; files: string[]; message: string }[];
  /** The push after it: done, or failed with git's message; absent while not pushed. */
  push?: { state: "pushed" | "failed"; message?: string; at: string };
}

/** The store key of a project's values (one key per folder, case-folded so Windows spellings agree). */
export function keptKey(what: "settings" | "last" | "pending" | "limit", folder: string): string {
  return `finish.${what}:${folder.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase()}`;
}

/** The saved choices of a project; anything unreadable is Off, the safe default. */
export function readSettings(value: unknown): FinishSettings {
  const v = (value && typeof value === "object" ? value : {}) as Record<string, unknown>;
  return { commitAfterReview: v.commitAfterReview === true, pushAfterCommit: v.pushAfterCommit === true };
}

/** The saved last commit, or null when none or damaged. */
export function readLast(value: unknown): LastCommit | null {
  const v = value as LastCommit | null;
  return v && typeof v === "object" && typeof v.sha === "string" && Array.isArray(v.files) && typeof v.message === "string"
    ? v : null;
}
