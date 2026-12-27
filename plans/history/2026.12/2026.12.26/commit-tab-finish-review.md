# Commit tab, optional review and commit-check review

A review of the Commit tab changes (commit time limit, optional review, collapsible sections, removal under Details), the regional-variety and commit-check changes, and their merges found defects in the automatic commit and in lock removal. The merged result also failed three tests that had not been run after the last merge.

## Finish Report (2026-12-26)

Scope: library code and tests, VS Code extension (A and B). Review was done by hand at medium depth.

### Fixed

- Removing a Git lock file cleared the automatic commit's failure but started no new try, so the card read "queued" with nothing to run it. Removal now requests the project settings check, which triggers the try.
- A click that started a commit while the automatic commit was preparing one made the automatic commit record "already running" as a failure that was never retried. It now leaves the record waiting.
- A commit ended after Git had made it was reported as not made when the message had two lines, because only the first line was compared with Git's subject.

### Tests failing after the last merge

Three screen tests failed on the merged result (failed-click line beside the run bar, section links to Setup > Settings). The same failures were fixed separately on the main branch before the push, and that fix is the one kept.

### Verification

- Before the final merge: 25 extension test files covering the touched code, 1044 tests, 0 failed.
- After merging the main branch: 37 extension test files, 1424 tests, 1422 passed. The 2 failures are in `website.test.ts` and also occur on the main branch alone.
- Python: variants_generate, parity_gaps, repair_fixes, validate_parity, write_baseline, edge_repair, catalog_check_lines, accept_protected, handover, progress, daemon_rule_english, daemon_idle_jobs, backend_builders, health, cli_json_flags: all passed.
- Type check with the installed `tsc` and type roots read from the main checkout: no errors in `extension/src`. Modules `typescript` and `@vscode/test-electron` are not resolvable in the worktree, so `test/unit/steps.guard.test.ts`, `test/unit/style.guards.test.ts` and `test/integration/run.ts` were not type-checked or run.
- Not run: the extension inside VS Code, so no screen was looked at. No test was added for the three fixes.

### Known limits

- The automatic commit has no Stop button and can take up to 10 minutes per language.
- Remove Git Lock removes whatever `index.lock` exists, including one held by another running Git program that Windows allows to be deleted; the card says to close other Git tools first.
- While a lock is being removed the card can briefly show the "committing" line.
- A commit-message hook that rewrites the subject makes a commit ended at the limit read as not made.
- The edge-space repair copies both ends from English, including an end an unspaced language had rightly dropped.
- A warning for a commit ended at the limit has no Commit Again button when no file is ticked or no branch is checked out.

## Finish Report (2026-12-27): hardening and one commit per run

The six hardening items and the three fixes of the earlier report are covered by tests, and the automatic commit makes one commit for all languages of a run.

### Changed

- Stop and elapsed time for the automatic commit (`finishModel.stopCommit`); a stopped commit is neutral, with Commit Again.
- Remove Git Lock looks for running Git programs twice, 2 seconds apart, and refuses while one stays or the list cannot be read.
- `edge_space_fix` takes the locale and leaves an end an unspaced language dropped.
- A commit ended at the limit counts as made when the new commit sits on the old one and holds every file.
- After a commit ends at the usual 10 minutes the project's commits get 60; past that the card sends the person to Source Control.
- One automatic commit per run; a path list over the Windows limit goes to Git through `--pathspec-from-file`.

### Verification

- Extension test files finish.checks, finish.controller, finish.git, finish.screen, afterRun, after.tab, status.finish, status.screen: all passed. strings.keys, errorWords.guards, sectionLinks.guards, markers.guards, dashboard.errors, contract: all passed (contract needs NODE_PATH to a global typescript).
- Python: test_repair_fixes, cli, fullwidth, markup_revert, repeats, rules: all passed.
- `tsc`: errors only in the three files that need `typescript` or `@vscode/test-electron`, which the worktree cannot resolve.
- The real Windows process listing found a running git alias and nothing when none ran.
- Not run: the extension inside VS Code.

### Known limits

- Any Git program on the computer that stays running blocks Remove Git Lock, also one in another repository.
- The translate-time edge repair (`edge_repair.repair_output`) takes no locale and still restores English edge spaces in unspaced languages.
- A `git add` that times out is worded as a slow commit check.
- The Status page's Finish button uses the same limit; its slow-commit message has no test, and the commit itself is stopped only from the Commit tab.
