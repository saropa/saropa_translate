/*
 * Preparing the files of an automatic commit (owner ruling D7, ported from Saropa Contacts' `mt_git_commit`):
 *   - line endings: the tool's writers can leave CRLF on Windows in a repository that stores LF, which makes
 *     Git warn once per file on staging and can show whole files as changed. The committed files are made LF
 *     first, so the commit holds exactly the text the tool wrote;
 *   - the lint baseline: a project whose before-commit step regenerates `lint_baseline.yaml` needs the new
 *     baseline in the same commit as the files that caused the change, or its commit check refuses the next
 *     commit. Which file, and whether it travels, is decided here; the regeneration is the project's own step.
 * Only the explicit files of the commit are touched, never anything else in the tree.
 * No vscode import: tested with temporary repositories.
 */
import * as fs from "fs";
import * as path from "path";
import { AfterRunSteps } from "../checks/types";
import { FinishFile, batches, safePath } from "./finishModel";
import { GitRun } from "./gitCli";

/** The one place the lint baseline's file name lives (project root, as Saropa Contacts keeps it). */
export const LINT_BASELINE_FILE = "lint_baseline.yaml";

/** Text a step's script or command must hold to count as the baseline generator. */
const BASELINE_STEP_MARK = "lint_baseline";

/** Largest file rewritten: a translation file is far smaller; a bigger one is not read into memory here. */
const MAX_FILE_BYTES = 64 * 1024 * 1024;

/** Suffixes of text files the normalization may rewrite; anything else (a stray binary) is never touched. */
const TEXT_SUFFIXES = [".json", ".arb", ".jsonl", ".yaml", ".yml", ".xml", ".po", ".properties"];

/** True when this path is a text file type the normalization may rewrite. */
function isTextFile(file: string): boolean {
  const lower = file.toLowerCase();
  return TEXT_SUFFIXES.some((s) => lower.endsWith(s));
}

/**
 * The paths whose committed (index) copy stores CRLF or a mix: their convention is CRLF, so they are left alone.
 * `git ls-files --eol` prints `i/<eol> w/<eol> attr/... <TAB>path` for tracked files only; an untracked file
 * has no line, so it is normalized to LF (Git's default for new text files).
 */
async function crlfPaths(run: GitRun, folder: string, paths: readonly string[]): Promise<Set<string>> {
  const keep = new Set<string>();
  // In batches: one commit of every language can pass the command-line limit.
  let listed = "";
  for (const batch of batches(paths)) {
    const r = await run(["--literal-pathspecs", "ls-files", "--eol", "--", ...batch], folder);
    // A failed read must not rewrite anything on a guess: every path is kept as it is.
    if (r.code !== 0) {
      paths.forEach((p) => keep.add(p));
      return keep;
    }
    listed += r.stdout;
  }
  for (const line of listed.split("\n")) {
    const match = /^i\/(\S+)\s+w\/\S+\s+attr\/\S*\s+(.*)$/.exec(line.replace(/\r$/, ""));
    // "i/crlf" and "i/mixed": the repository stores CRLF in that file.
    if (match && (match[1] === "crlf" || match[1] === "mixed")) {
      keep.add(match[2]);
    }
  }
  return keep;
}

/**
 * Make the line endings of exactly these files LF (CRLF pairs only; a lone CR stays). Returns the paths that were
 * rewritten. Never throws: a file that cannot be read or written is skipped and named in `log`, because a
 * normalization that fails must not stop a commit the person asked for.
 */
export async function normalizeLineEndings(run: GitRun, folder: string, files: readonly FinishFile[],
                                           log: (line: string) => void = () => undefined): Promise<string[]> {
  const paths = files.map((f) => f.path).filter((p) => safePath(p) && isTextFile(p) && !files.find((f) => f.path === p && f.change === "deleted"));
  if (!paths.length) {
    return [];
  }
  const rewritten: string[] = [];
  try {
    const crlf = await crlfPaths(run, folder, paths);
    for (const rel of paths) {
      // The repository stores CRLF for this file: its own convention wins.
      if (crlf.has(rel)) {
        continue;
      }
      const full = path.join(folder, rel);
      try {
        // A runaway file is not read whole.
        if (fs.statSync(full).size > MAX_FILE_BYTES) {
          continue;
        }
        const raw = fs.readFileSync(full);
        // No CRLF pair: nothing to do, and the file's timestamp stays.
        if (!raw.includes("\r\n")) {
          continue;
        }
        fs.writeFileSync(full, Buffer.from(raw.toString("latin1").replace(/\r\n/g, "\n"), "latin1"));
        rewritten.push(rel);
      } catch (err) {
        log(`finish: line endings of ${rel} left as they are: ${String((err as Error)?.message || err)}`);
      }
    }
  } catch (err) {
    log(`finish: line endings not normalized: ${String((err as Error)?.message || err)}`);
  }
  return rewritten;
}

/**
 * True when the project has a before-commit step that regenerates the lint baseline (its script or command names
 * `lint_baseline`). Absent step data counts as no: the file is then left for the person.
 */
export function hasBaselineStep(steps: AfterRunSteps | null | undefined): boolean {
  return !!steps?.steps?.some((s) => s.when === "before_commit"
    && `${s.script ?? ""} ${s.command ?? ""}`.toLowerCase().includes(BASELINE_STEP_MARK));
}
