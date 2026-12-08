# Duplicate texts and per-language isolation

One language file that listed a text twice (contacts `lib/l10n/app_ar.arb`, `zodiacThemeCareer05`) stopped the translation count, the run, Repair and the Background Helper for every language of the project. A file the hub could not read was treated as a failure of the whole project instead of a problem of one language with a fix.

## What changed

### Per-language isolation
- `audit.levels.collect`, `translate.runner.plan_run`, `repair.engine.scan`, `cli.levels`, the helper's job count (`translate.jobs.JobRunner.items`), its idle queue (`daemon.idle_jobs.project_rows`), its level page (`daemon.hub_backend`) and the progress history now leave out only the language whose file cannot be read. The other languages are counted, translated and repaired as usual.
- Each skipped language is named with its cause and fix: the `languages_skipped` notice, the additive `unreadable` list in run-dry.v1, repair.v1 and repair-apply.v1, the language's row on the Translate tab, and the helper job's line under "Also running" (`jobs.v1` row `skipped`, journal event `job_skipped`).

### Duplicate texts are fixed, not skipped
- `hub.write.duplicate_keys` removes duplicates from a JSON catalog in place: copies that agree are kept once; a text whose copies differ is removed with its `@` metadata and translated again. Every other byte is kept, a whole-file backup is written first, and Undo restores it (`restore --run`).
- Remove Duplicate Texts (CLI `translate.py duplicate_keys <project> --file F [--apply] [--json]`, contract duplicate-keys.v1) runs the fix without a run, from the Translate row and the Problems Repairs card.
- `duplicate_keys.settle` is the one place a run applies the fix: Translate (a real run with the owner's go-ahead), Repair apply and the helper's jobs fix the file first, read the project again and translate or repair that language with the rest. A count, a preview and Repair preview write nothing. Without changes allowed the language is skipped with `duplicate_keys_not_allowed`, whose fix is Allow Changes.
- Each fix is reported as a `duplicates_fixed` cause, a repair-apply.v1 `duplicates_fixed` list or a `jobs.v1` row `fixed` list. The screens show "Duplicates removed from {file}: N kept once, M removed." with Undo on that language (Translate row, Repair card with Undo This Run, Problems result list, helper job line).

### Review fixes
1. A plan refused after a fix (no model chosen) now carries the fix (`RunRefused.fixed`, `.project`); the run command reports it with its Undo before the refusal.
2. A run narrowed by `--resource` or by skipped languages fixes only the files it would translate.
3. The idle queue adds a stand-in row for a duplicate language only when the folder may be written and the fix works on the file's bytes, so a file the fix refuses no longer queues an empty job at every idle pass.
4. Only a duplicate among the top-level texts raises `DuplicateKeysError`; a duplicate nested in metadata or placeholders is a plain unreadable file (Open File).
5. The fix compares the file before making its backup, and removes the backup run when the file changed after it, so no orphan backup is left.
6. Job fixes are de-duplicated by file and backup run, so fixes without an Undo record are all kept.
7. Values are compared as canonical, type-aware JSON (true, 1 and 1.0 differ; object key order does not); a removed text's `@` metadata is no longer also counted as kept once.

## Tests

Regression tests for the review findings: `hub/tests/test_duplicate_keys.py` `ReviewFixTests` (findings 1, 2, 4, 5, 7) and `daemon/tests/test_daemon_skipped_languages.py` (finding 3: `test_a_file_the_fix_cannot_change_queues_nothing`; finding 6: `test_fixes_without_undo_are_all_kept`).

Every test file under `scripts/.shared/tests`, `i18n/tests`, `bench/tests`, `daemon/tests` and `hub/**/tests` that references a changed module, symbol or string was run by path, one process per file, with cache isolation and no go-ahead: 92 files, 2,074 tests, all passing (test_daemon_settings: 1 skipped; test_entry_dispatch: 1 skipped). `test_entry_dispatch` first failed twice because the new `duplicate_keys` command was missing from the command list and `scripts/README.md`; both were added and it passes (53 tests).

Extension: `npx tsc -p .`, then each of the 44 unit test files that reference a changed module: 1,530 pass, 0 fail.

`scripts/build.py check`: PASS.

## Hardening

1. A helper job's fix stays visible after the job ends. The Translate home reads the helper's ended jobs as well as its open ones (`jobsWithFixes`: `TabContext.jobs` plus `endedJobs`), so a job that finished before the next draw still puts its line and Undo on the language's row. The helper keeps ended jobs in its journal-backed status, so this holds across a helper restart; once placed, the line and Undo stay on the row until undone, closed or replaced by a newer result, and a redraw never places the same backup run twice. Test: `translate.controller.test.ts` "shows a finished job's fix with Undo, once, across redraws".
2. A one-language run that fails after removing duplicates keeps both facts on the row: the failure line with its own fix button, followed by the removal line ("Translated again on the next run"), with the removal's Undo under it (`keepFixesWithFailure`, `overview.appendTargetLine`). Test: "keeps the fix and its Undo beside a one-language failure".
3. The helper's "Also running" line no longer says "on its row below": it names the row ("on the ar row of the language table"), which is true wherever the table is drawn. Test: "names the row in the helper's line, with no position word".

Tests: `translate.controller` 114, `translate.screen` 74, `overview.controller` 69, `overview.screen` 38, `duplicates` 9, `style.guards` 40, `markers.guards` 4, `markers.screen` 14, `inline.anchors` 10, `screens.host` 50, `causes` 22, `problems.controller` 117: all pass, none fail. `scripts/build.py check`: PASS.

## Open, unverified
- The real VS Code and dashboard flows were not exercised: the row line and Undo after a run, the Repair card's Undo This Run over several backup runs, the Problems Undo lines, the helper job line.
- After the editor restarts, a fix from an ended job that the helper still lists is placed on its row again with Undo, even if it was undone or closed in the earlier session (the record of placed fixes lives in the tab's memory). Undo of such a fix is refused by `restore` when the file changed since, and the line can be closed.
- A language whose file has duplicates may lack its own one-language Translate button until the file is fixed, since the count cannot read it; the main Translate button covers it.
