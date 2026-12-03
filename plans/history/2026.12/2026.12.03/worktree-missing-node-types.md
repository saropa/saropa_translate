# Worktree missing Node type definitions

VS Code reported "Cannot find type definition file for 'node'" on extension/tsconfig.json in the temporary worktrees d:\tmp\st-wt-pause and d:\tmp\st-wt-broken. The tsconfig sets "types": ["node"], which requires extension/node_modules/@types/node inside each worktree.

## Finish Report (2026-12-03)

- st-wt-pause had no extension/node_modules; `npm ci` in that folder installed 153 packages (exit 0, one deprecation warning on a secretlint package). package.json, package-lock.json and tsconfig.json hashes were identical before and after.
- st-wt-broken already had dependencies installed and was not reinstalled; the editor message there is attributed to stale TypeScript server state (not verified in the editor). Remedy: "TypeScript: Restart TS Server".
- Verification: `npx --no-install tsc --noEmit -p .` exited 0 with 0 errors in both worktrees. No tests were run; no source changes were made, so no changelog entry.
- Both worktrees were retained: st-wt-pause held uncommitted work, st-wt-broken (branch fix/broken) was 3 commits ahead of main at the time of the check.
- New worktrees need `npm ci` in extension/ before the TypeScript errors clear.

## Follow-up (2026-12-03)

- No built-in VS Code setting that permanently excludes folders from the Problems view was found in a web search (microsoft/vscode issues #43135 and #22289 request it). A per-workspace Problems filter such as `!**/st-wt-*/**, !**/.claude/worktrees/**` is the available workaround; it has not been tried in the editor.
- Prevention was added as an agent rule in the global Claude Code instructions (outside this repository): dependencies are installed immediately after a worktree is created, and a worktree is removed by its creator once its work is merged.
- No source files changed and no tests were run.
