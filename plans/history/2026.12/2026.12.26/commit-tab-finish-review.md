# Commit tab, optional review and commit-check review

A review of the Commit tab changes (commit time limit, optional review, collapsible sections, removal under Details), the regional-variety and commit-check changes, and their merges found defects in the automatic commit and in lock removal. The merged result also failed three tests that had not been run after the last merge.

## Finish Report (2026-12-26)

Scope: library code and tests, VS Code extension (A and B). Review was done by hand at medium depth.

### Fixed

- Removing a Git lock file cleared the automatic commit's failure but started no new try, so the card read "queued" with nothing to run it. Removal now requests the project settings check, which triggers the try.
- A click that started a commit while the automatic commit was preparing one made the automatic commit record "already running" as a failure that was never retried. It now leaves the record waiting.
- A commit ended after Git had made it was reported as not made when the message had two lines, because only the first line was compared with Git's subject.

### Stale tests after the last merge

The failed-click line added to the screen frame shares the run bar's classes, so two screen tests picked the wrong node; it now also carries `run-click`. The section-link guard could not see Setup > Settings sections, which are built at run time from settings groups; it now reads the group names from the message catalog.

### Verification

- 25 extension test files covering the touched code, listed by path: 1044 tests, 0 failed.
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
