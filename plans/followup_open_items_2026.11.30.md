# Open items from the 2026-11-30 session

## Not built

1. Show translation errors in VS Code's Problems panel ([findings_surfacing.md](findings_surfacing.md) item 3).
2. Make settings notes clickable on Overview (item 4).
3. Show file and line in commit-check output; stop commits on critical settings notes (item 5).
4. Add the check to publish steps (item 6).
5. Roll the checks out to projects, each with approval (item 7).
6. Detect the error types still missed: 18 of 59 at the last count. The list is in the local,
   git-ignored report `docs/analysis/l10n_errors_cross_project_2026.11.30.md`.

## Faults, not fixed

7. The project check can fail with `repairs: StopIteration` (`scripts/.shared/hub/health/fixes.py`)
   and offer no fixes. Cause not investigated.
8. The 24 `test_guard` tests pass alone and error with "hub tests must not start processes" when run
   with other test modules.
9. Settings rules miss two real cases: an interactive default that starts a translation, and a `zh`
   fallback decided by function logic.
10. Some false settings notes remain: `num_ctx` on an OpenAI URL, a test fixture read as a locale
    list, and noise among locale-list notes on data lists.
11. The unused-text scan skips English-only projects.

## Not verified

12. None of the 2026-11-30 changes has been seen in a real VS Code window.
13. Missing language files have never been created with a real model.
14. File and line lookup has not been timed on a large project.
15. The project check was never run on the VS Code extension projects (code reading only).

## Loose ends

16. The error report's coverage numbers predate the matcher, missing-file and line-number fixes.
17. The reported missing manifest language files do not exist yet; creating them needs project
    approval and "run it".
18. The first version of the error report is still in git history (`e8b8de8`). Remove it before any
    public release that includes history.
19. `/finish` has not been run for this session.
