# l10n bug coverage fixes: finish report

Objective defects: a new `static_json` language file turned English lists into objects keyed "0", "1"; one raising settings rule ended `doctor` with no findings; `locales.lists_disagree` flagged deliberate subset lists; removal of unused text lost its Undo and its error text on several failure paths; wrong-script and spaced `[[x]]` texts could not be repaired in one run; values longer than any plausible translation passed the hard checks; dropped singular plural wording was not restorable; test selection missed sibling tests and folder-scanning guards. Each defect is fixed by the commits in `ea4c2f06..HEAD`.

## What changed

- `static_json` create: `refuse_array_shape` refuses creation when English holds a list; message names the English file in plain words; variants create-refused row (en, fr, ar) no longer prints the path of the file never made.
- `doctor` / `audit --doctor`: a crashing rule becomes one `settings.check_failed` note, other findings stay, exit 1, crashed rules left out of `config_checks`.
- `lists_disagree`: an `l10n: subset` comment marks a deliberate subset; an unmarked list that lost a language and a marked list with an extra tag still fire.
- Gate rules (`rules_gates.py`): empty required-keys, grown baselines, report-only garble gates.
- `length.blowup` (hard) and stray `[[ b ]]` token count in the validator; validator version 15.
- `markup_fix` repairs `[[x]]` token spacing and order; a revert script returns wrong-script texts to English in one run.
- `restore_singular_fix`, result shown in the tab, cause words for helper-job failures; notifier wording names the real cause.
- Keyscan removal: every ending (stopped, failed, unreadable answer) reports and offers Undo; `--record-run` records a cut-off run.
- Test selection adds sibling tests and folder-scanning guards.
- Finish review fix: `DaemonHubBackend._remove` (`scripts/.shared/daemon/hub_backend.py`) wrapped the run-close call in the error path, so a failure while closing no longer replaces the original error and loses the partial-removal answer with its Undo run.

## Review findings not changed (out of scope or unverified)

- `length.blowup` measures raw length (4 x English + 10). A plural ICU value in a language with more plural branches than English can exceed it and be refused. Not reproduced; unverified.
- Sibling-test selection selects every test importing a module that a changed test imports; for a widely used module this can select many files. Belongs to the open `infra_focused_tests_miss_sibling_and_guard_tests` bug.
- `restore_singular_fix` writes the keyword-form body into an exact `=1` branch when the target is the `=1` form (nit).
- `revert.py` skips a second selected id for the same (path, key) without reporting it as written or refused (nit).
- `markup_fix` does not check English for a single open/close pair or its order (nit).
- `recover_singular` skips items with an empty `before` without a reason (nit).

## Tests run

All focused, by file, one process each, isolated cache, owner-go variables unset. All pass: test_static_json_create_shape (4), test_doctor_rule_crash (4), test_configcheck_gates (12), test_configcheck_locales (31), test_keyscan_cli (55), test_keyscan_remove (24), test_validate_length_blowup (6), test_validate_garble (30), test_validate_loop_hard (15), test_validate_contract (15), test_cli_levels_preview (32), test_repair_markup_revert (19), test_repair_cli (19), test_restore_singular (7), test_write_commit (33), test_write_restore (11), test_singular_one_source (49), test_variants_generate (45), test_daemon_live_actions (20), test_daemon_logging (14), test_test_select (12). `scripts/build.py check`: syntax, US spelling and changelog pass.

## Unverified

- Extension unit tests were not run: no dependency folder could be confirmed in `extension/`; nothing was installed.
- The new `except` path in `_remove` has no test of its own.
- Warnings on the touched Problems screen: removal-stopped and answer-unreadable results carry Undo plus a Refresh sentence; the no-Undo caveat names where the files are kept. No warning without a fix found.

## Bugs

- Closed and archived to `plans/history/2026.12/2026.12.13/`: `infra_created_static_json_file_turns_arrays_into_objects`, `infra_doctor_cli_one_rule_crash_ends_check`, `configcheck_false_positive_lists_disagree_deliberate_subset`.
- Still open (partly done): `infra_keyscan_removal_unreported_writes_without_undo` (gap e), `infra_focused_tests_miss_sibling_and_guard_tests`, and the UI items.

## Long texts review list

- Commits 5994b32c (card, hub numbers) and c9b7b727 (changelog). The Problems tab lists `length.blowup` texts with English beside the translation, limit and length, an optional note and Accept This Text (reuses `set --accept-finding`, Undo in the card).
- Review found no correctness bug. Cached verdicts cannot carry the old meaning of `expected`: the validator fingerprint changes with `format.py`, so the cache is emptied. No other reader of the `length.blowup` numbers exists.
- Open nits, not fixed: a typed note stays in the screen's map after Undo; a blank note records a fixed English reason; for ICU plurals the card shows the length of the longest part while the detail line shows the whole value length.
- Tests passed, one process each, isolated: test_validate_length_blowup (15), test_validate_contract (15), test_bad_translations (16), test_project_mode (30). `scripts/build.py check` passes. `problems.long.test.ts` was not run: `extension/node_modules` does not exist; nothing was installed.
- Warnings on the Problems screen: the Long texts card warns with a fix in the same card (Accept This Text per row, plus a sentence naming Edit in the list below). Plural and bad-saved-translation cards carry their own fix buttons. No warning without a fix found.

## Later landings

- Keyscan Undo record (333f796f): the whole-file record of an unused-text removal now names only the files the run saved. Before, a stop or error partway left planned files with no backup copy and Undo refused the whole run. A two-language regression test in `test_keyscan_cli.py` covers it. Both infra bugs listed above as open (`infra_keyscan_removal_unreported_writes_without_undo`, `infra_focused_tests_miss_sibling_and_guard_tests`) are now Closed and archived beside this file.
- `build.py test --changed-since <ref>` (2f1fb866): selects covering test files by path since a chosen ref, lists the files not run, and exits 2 on an unknown ref. Code in `test_select.py` and `commands/cmd_test.py`; tests in `test_test_select.py`.
- Restore Dropped Singular Wording (28652dff): Review's Restore From Backup reads the singular preview by itself and draws a card only when the tool found texts. Apply runs on one click with a backup and Undo in the same card. After Undo the backup is now read again, so the card refreshes. Extension tests were not run: `extension/node_modules` does not exist.
- The history of origin/main differed from local main, so the local work was ported onto origin/main. The pre-port local history is kept on `origin/backup/local-main-2026-12-13`.

## Checker-updated note

- The Problems card shows one note, with its fix button Re-check All Texts, when the project check reports a checker version that differs from the one that judged the check before (3844c334, 3973dc80). The hub stores its validator version in the last-check record; the extension only compares the two values.
- Review found one correctness bug: the last-check record was written in the same `try` as the cache write, so a failed cache write kept the old version and the note came back after every check. The record now has its own `try`; `test_failed_cache_write_still_records_the_checker` pins it.
- Checked and correct: the first check has `last_version` null and shows no note; equal versions clear it; a failed re-check returns no result with versions, so the note stays; an old record without the field gives "" and shows the note once.
- Warnings on the touched card: the checker-updated note (fix: Re-check All Texts, disabled while a re-check runs). No other warning was added.
- Run: `test_health` (63 tests) and `build.py check` pass. Extension tests were not run: `extension/node_modules` does not exist.

## Hardening

- A code review of Review (`review.ts`, `review.js`) and After Translating (`after.js`) found two defects and several nits; all were fixed. The nothing-written notice used the tone "warn", which the notice type does not have, and its message was missing from the string bundle. Reject Meaning had no card of its own, so its question appeared at the top of the tab.
- The Restore Dropped Singular Wording card no longer empties while the same backup is read again, so it does not flicker. A failed or skipped backup read drops it. An older read of the same backup can no longer overwrite a newer one (a read number per call).
- A refused-only singular card now carries Allow Changes in the card itself, or a sentence saying where the control is, as the UI warning rule requires.
- After Translating: Allow Step shows once for a disabled step that changed, and a disabled step has no green marker beside "Not allowed". Review: the group sizes are counted once per draw, and the Filter part opens only when the language or the filters change.
- Checker-updated note: the wording says the checker was updated, that the list may differ although no file changed, and that Re-check All Texts judges every text again with the updated checker and changes no file; it no longer claims a check ran. The note also hides once a check newer than the one it was shown on is on screen, so a check that cannot save its record cannot bring it back after every re-check.
- Static read of the files changed this session: imports, exported names, string keys and handler names were checked by script and by reading. One missing bundle entry was found and added. Types beyond imports were not checked (no compiler run). Extension tests were written and not run: `extension/node_modules` does not exist.

## Extension compile and tests

- `npm ci` in `extension/` installed 239 packages from the lock file as is; `package.json` and `package-lock.json` unchanged; `node_modules` stays git-ignored.
- `npx tsc -p .` found 1 type error (an `AfterRunRun` fixture in `after.tab.test.ts` missing `name`, `exit_code`, `started`); fixed, compile is clean.
- Focused unit tests: 75 files run; 5 failures found and fixed, 0 left.
  - `steps.guard`: Review's `loadRestore`, `applySingular` and `confirm` chain runs without `stepped(ctx)`; each now steps first.
  - `style.guards`: the singular card's file link used a non-navigation icon; now the arrow-right navigation mark.
  - `contract`: `bundle.l10n.json` regenerated with `node tools/l10n.js` (1606 texts).
  - `problems.fixtures`: six Problems screenshot fixtures rewritten for the new controller output.
  - `activity.screen`: the finished-rows fixture used 00-06 UTC times that fall on the previous local day west of UTC; moved to 12:00 UTC plus minutes.
- `npx eslint` on `review.ts` and the two changed tests: 1 `no-fallthrough` error (a comment between stacked case labels), fixed; 0 left.
- `scripts/build.py check`: PASS.
