/*
 * Check kind "git" (UI plan 9.1, work item 14): what the project's Git says changed, the branch, its
 * upstream and remotes, for Translate > Finish. Read only: `git rev-parse --show-prefix`, `git status
 * --porcelain=v2` (with GIT_OPTIONAL_LOCKS=0, so it never takes the index lock VS Code's own Git uses) and
 * `git remote`. No network, nothing written, no tool child.
 *
 * It reruns after every project check (a translation run ends with one), after Review's check (a decision
 * may change a translation file), when the tool's history files change, when the window regains focus (a
 * commit made outside VS Code), and every 30 seconds while Finish is on view (a commit from Source Control
 * changes only .git, which the file watch ignores).
 */
import { readGitState, GitData } from "../../git/finishModel";
import { gitRunner } from "../../git/gitCli";
import { CheckContext, CheckDefinition, CheckFailed } from "../types";
import { PROJECT_FOLDER } from "../../projectFolder";

/** How often the state is read again while Finish is on view; a status read takes a fraction of a second. */
const EVERY_MS = 30_000;

/** The check itself; a git error becomes the one plain line the tab shows, with git's own words in the log. */
export async function runGit(ctx: CheckContext, run = gitRunner()): Promise<GitData> {
  // needsFolder keeps the scheduler from calling this with no folder open; the guard is for the type.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  ctx.progress({ step: "git_status", label: "Reading what changed in Git", done: 0, total: 1 });
  try {
    return await readGitState(run, ctx.project.folder);
  } catch (err) {
    // GitFailed carries git's own message; anything else is an unexpected error, logged as it was.
    const line = (err as { line?: string })?.line || String((err as Error)?.message || err);
    throw new CheckFailed("Git could not read this project.", line);
  }
}

export const kind: CheckDefinition<GitData> = {
  kind: "git",
  needsFolder: true,
  run: (ctx) => runGit(ctx),
  triggers: {
    after: ["project", "review"],
    files: [`${PROJECT_FOLDER}/levels.jsonl`, `${PROJECT_FOLDER}/parked.jsonl`, `${PROJECT_FOLDER}/provenance/**`],
    focus: true,
    everyMs: EVERY_MS,
  },
};
