# Check timeout, Keep All, per-file time bound and panel age: review fixes

The per-file time bound of the plural-forms scan injected an asynchronous `FileTooSlow` into the scanning thread, which could land after a file finished or inside clean-up, outside the handler, and fail the whole project's plural check. The brand-list stat window (`_stamp_recent`, 1 s) could also hide a write made by this same process (any writer other than `brand_list._save`) for up to one second.

Open items stay in `bugs/check_problems_tab_timeout.md` (not archived): the unreproduced stall in `ar`, and the unproven multi-root folder mismatch.

## Changes

- `scripts/.shared/hub/write/plural_forms.py`: `_FileClock` is now cooperative only (`check()` between texts). Each file is read in a daemon worker thread (`_run_bounded`); on timeout the worker is abandoned and its late result and progress are dropped. The outcome is published and judged under one lock, so a worker finishing at the timeout boundary is taken whole or dropped whole. `scan` takes an injectable `wait` so tests spend no real time. Kept: 30 s bound, `skipped_files`, per-text progress, Open File card. Budget 0 reads inline as before.
- `scripts/.shared/hub/project_config/_io.py` and `scripts/.shared/hub/spans/brand_list.py`: `write_json_atomic` clears the brand stamp memo after every in-process write (via `brand_list.forget_stamps()`), covering the settings store, brand editor and project override writers.
- `extension/src/checks/failureReason.ts`: stopped-check sentences name the button on the Failed texts and AI brief cards ("Try Again", not "Refresh").
- Tests: boundary test in `test_plural_forms_budget.py` (fake wait, no sleeps) asserts both files' results when the timeout fires after a worker finished, and the other file's result when a worker is stuck; `test_brand_list.py` settings-write test; `problems.plurals` expectations gained `skipped`; `problems.screen` allows Keep All as a second header action; `checks.failure_reason` wording.

## Test audit (matched files, verdicts)

Python, one process each, isolated cache: test_plural_forms_budget (7), test_brand_list (19), test_cli_findings (8), test_keep_all_kind (4), test_label_dismiss (5), test_plural_forms (28), test_plural_literal_keyword (15), test_brand_list_project_wiring (9), test_brand_view (5), test_brand_suggest (17), test_brand_layer_name (8), test_brand_contracts (4), test_write_set_cli (15), test_write_stores (16): all OK.
Extension (`npx tsc -p .` exit 0, `node --test` per file): checks.failure_reason 13, checks.stop 10, checks.watchdog 4, checks.scheduler 58, problems.controller 125, problemsPanel 34, problems.failed 12, problems.handover 36, problems.screen 83, problems.plurals 6, causes 28: all pass after two assertion updates. `scripts/build.py check`: PASS.

## UI rule 7.11: warnings and fixes

- Failed texts / AI brief / project failure line: reason sentence, Open Log, Copy Path, Try Again; no log: sentence says where the next log appears.
- Failed card fix line: stale rows say press Try Again; no rows say nothing was listed, press Try Again.
- Doubled plural forms, skipped files: file path, Open File, per-file reason, Try Again in the same card.
- Held panel entry: information note says the entries are old, quick fix opens the Problems screen where Try Again is.
- Keep All groups: not a warning; the result line offers Undo.
- Defect found and fixed: the stopped-check sentences said "Press Refresh" while the card button is "Try Again".

## Hardening (owner approved)

- Leaked workers: `MAX_ABANDONED = 3` in `plural_forms.py`. After three abandoned workers in one scan no further file is started; each remaining file is reported as `not_started` (`skipped_files[].not_started`, contract `plural-forms.v1`) and the card shows "Not checked: earlier files kept the check busy" with Open File and Try Again. Each abandoned worker writes one line (file, seconds, text, count of allowed) to stderr, the run log. Tests: `test_plural_forms_budget.py` (cap, log line, rows; fake wait, no sleeps).
- The 30 s bound stays the single constant `FILE_BUDGET_S`, documented there; not a setting. The skipped-file card header says "each file gets {seconds} seconds".
- Keep All: `findings accept --kind` takes a whole-file backup of `protected.jsonl` through `hub.write.file_undo` (same mechanism as manifest write and handover) before writing and returns `backup_run` (`dismiss.v1`). `restore <project> --run ID --apply` removes or restores the file; the per-text Undo is unchanged. Without a backup nothing is written. Tests: `test_keep_all_kind.py` (backup, restore, nothing-to-keep).
- Screen-model tests (`problems.screen.test.ts`, fake DOM, not a live UI run): failed check shows Open Log and Try Again and no Keep All on stale rows; a finished check shows Keep All in the group header with its Undo tip and posts `keepKind`; skipped-file card shows the 30-second words, Open File per file, the not-started row and Try Again. The panel note's fix is asserted by the existing `problemsPanel.test.ts` held-entry test. The real UI was not run; it is unverified.
- Warnings added: the not-started row (fix: open stuck files, Try Again, same card).

