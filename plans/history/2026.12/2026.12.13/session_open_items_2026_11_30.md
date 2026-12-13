# Open items from the 2026-11-30 session

> **Archived 2026-12-13.** Items 1-6 live on in `plans/history/2026.12/2026.12.13/findings_surfacing.md` (items 1-4 built 2026-12-13; item 5, the rollout, is `bugs/human/FINDINGS_SURFACING_ROLLOUT.md`) and `plans/detect_missed_error_types.md`; faults 7-11 are fixed; checks 12-15 are local owner files; item 17 needs project approval and a run; item 18 is closed (`plans/history/2026.11/2026.11.30/infra_git_history_holds_private_analysis.md`); 16 and 19 are dropped as superseded.

## Written up as plans, not built

1. Show translation errors in VS Code's Problems panel ([findings_surfacing.md](findings_surfacing.md) item 3).
2. Make settings notes clickable on Overview (item 4).
3. Show file and line in commit-check output; stop commits on critical settings notes (item 5).
4. Add the check to publish steps (item 6).
5. Roll the checks out to projects, each with approval (item 7).
6. Detect the error types still missed: 18 of 59 at the last count
   ([detect_missed_error_types.md](../../../detect_missed_error_types.md)). The source list is in the local,
   git-ignored report `docs/analysis/l10n_errors_cross_project_2026.11.30.md`.

## Faults

7. Fixed: the project check failing with `repairs: StopIteration` and offering no fixes.
8. Fixed: the `test_guard` tests erroring with "hub tests must not start processes" when run with other
   test modules. Not tried: the whole test folder in a single process.
9. Fixed, apart from the note under item 10: the settings rules missing an interactive default that starts
   a translation, and a `zh` fallback decided by function logic.
10. Fixed, except two list notes that cannot be told apart from a real fault: the false settings notes
    (`num_ctx` on an OpenAI URL, a test fixture read as a locale list, noise among locale-list notes).
11. Fixed: the unused-text scan skipping English-only projects.

## Not verified: steps written, not performed

The step files are in the local, git-ignored `bugs/human/`.

12. None of the 2026-11-30 changes has been seen in a real VS Code window
    (`VSCODE_CHECK_LATEST_CHANGES.md`).
13. Missing language files have never been created with a real model (`CREATE_MISSING_LANGUAGE_FILES.md`).
14. File and line lookup has not been timed on a large project (`TIME_LINE_LOOKUP.md`).
15. The project check was never run on the VS Code extension projects, code reading only
    (`VSCODE_CHECK_LATEST_CHANGES.md`).

## Loose ends, open

16. The error report's coverage numbers predate the matcher, missing-file and line-number fixes.
17. The ten manifest language files now exist as English copies, with none of the 262 texts translated
    (report in the local, git-ignored `bugs/qa_queue/`). Translating them still needs project approval
    and "run it".
18. The first version of the error report is still in git history (`e8b8de8`). Remove it before any
    public release that includes history.
19. `/finish` has not been run for this session.

New bug reports filed 2026-11-30, in `bugs/`: `configcheck_false_positive_lists_disagree_deliberate_subset.md`, `infra_doctor_cli_one_rule_crash_ends_check.md`, `infra_git_history_holds_private_analysis.md`, `infra_created_static_json_file_turns_arrays_into_objects.md`, `infra_remove_unused_confirmation_says_english.md`.
