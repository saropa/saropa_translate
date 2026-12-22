# Why publish.py fails on nearly every release

Source: 39 logs `reports/*/*_publish.log` (2026-12-01 to 2026-12-21), 25 releases (v0.2.4 to v0.13.0), the pre-commit hook `.githooks/pre-commit`, `scripts/publish.py`, `scripts/README.md`, CHANGELOG.md and `git log`. Extends `docs/analysis/publish_failures.md` (30 logs to 2026-12-14; this report adds the 9 later logs and groups by cause and by release, not by run). Test names and messages are read from the logs; "unverified" marks a cause the log does not show.

## 1. Headline numbers

- 25 releases. 23 of 25 hit at least one failure in their first publish log. Only v0.6.3 and v0.9.1 had none.
- 20 of 25 releases had at least one named test or package failure. The 5 without: v0.2.4 (tests failed, names not in the log, unverified), v0.4.2, v0.6.3, v0.6.6, v0.9.1.
- 39 logs for 25 releases: 14 extra logs are reruns of a release that failed or was stopped.
- Final outcome per release: 12 RELEASED (0.2.5, 0.2.6, 0.4.0, 0.4.1, 0.5.0, 0.6.3, 0.7.0, 0.8.0, 0.9.0, 0.9.1, 0.10.1, 0.12.0), 13 NOT FULLY RELEASED (0.2.4, 0.3.0, 0.4.2, 0.4.3, 0.6.0, 0.6.1, 0.6.2, 0.6.4, 0.6.5, 0.6.6, 0.10.0, 0.11.0, 0.13.0: a failure was ignored, so a step was skipped or a gate bypassed).
- Dirty-tree and behind-origin failures are caught by preflight (step 1). Every test and package failure is caught only at step 2 or step 4 of publish.py, which is the first time the whole suite and the extension TypeScript tests run in the normal workflow.

## 2. Table of every publish run

Step names: preflight (1), checks and tests (2, `build.py full`: syntax, US spelling, changelog, then Python suites tooling, i18n, bench, hub, models, daemon), package (4, `build.py package`: compiles and runs the extension TypeScript tests, then checks the .vsix content). "Ignore" = the run continued past a failed step.

| Log (date, start) | Version | Outcome | First failing step | Exact failure cause |
|---|---|---|---|---|
| 12-01 11:02 AM | 0.2.4 | ABORTED (Ctrl+C, 27m 10s) | preflight | `OVSX_PAT` not set (ignored); then tests sat 27 min until Ctrl+C |
| 12-01 11:30 AM | 0.2.4 | ABORTED at tests | preflight | working tree 12 uncommitted; `OVSX_PAT` not set; `build.py full` failed (failing test names not in the log: unverified) |
| 12-01 1:43 PM | 0.2.4 | NOT FULLY RELEASED (Open VSX skipped) | preflight | `OVSX_PAT` not set, ignored |
| 12-01 4:26 PM | 0.2.5 | RELEASED after retries | checks (changelog) | `CHANGELOG.md:74: drive path`; then `test_accept_protected` x2 and `test_label_dismiss` `No module named 'target_paths'`; `test_l10n_picker` literal language list (`cli/issues.py:159,217`); `test_l10n_config` 4511 != 4661 and dashboard fragment not a registered resource (`issues`); package failed (cause unverified) |
| 12-01 10:08 PM | 0.2.6 | RELEASED after retries | preflight | working tree 9; changelog check 1 problem (cause unverified); `test_manifest_text` 6 != 5; `test_package_check` drive path; `test_publish_flow` x3 (Open VSX wording); package: extension tests "every subcommand has its own row", "inventory matches the entry scripts" |
| 12-01 11:26 PM | 0.3.0 | NOT FULLY RELEASED | preflight | working tree 8 (ignored); changelog check 1 problem; `test_package_check` drive path in `hub/pc_profile` |
| 12-02 8:48 AM | 0.4.0 | ABORTED at package | checks | `test_package_check` drive path `pc_profile/active_store.py:39`; package: extension tests on warning color, "one marker per status" |
| 12-02 9:06 AM | 0.4.0 | RELEASED | preflight | CHANGELOG has no Unreleased section (left renamed by the aborted run); working tree 2 |
| 12-02 11:18 AM | 0.4.1 | RELEASED | checks | `test_write_source_scan` direct catalog write `engines/program_move.py:386` |
| 12-02 1:13 PM | 0.4.2 | NOT FULLY RELEASED | preflight | working tree 18 (ignored); Open VSX run not started within 10:00 |
| 12-03 9:54 PM | 0.4.3 | ABORTED (Ctrl+C, 43s) | none | stopped inside `test_guard` |
| 12-03 11:39 PM | 0.4.3 | NOT FULLY RELEASED | preflight | working tree 22; `test_entry_dispatch` command table and README table (new subcommand); `test_write_source_scan` `cli/projconf.py:1260`; `test_l10n_config` fr 88 != 44 and locales list; package failed (cause unverified) |
| 12-04 2:58 PM | 0.5.0 | ABORTED at tests | checks | 7 failures: `test_progress` ValueError, `test_package_check` (.vscodeignore missing `!out/src/git/**`; drive path `after_run`), `test_write_source_scan` `after_run/python.py:258`, `test_variants_adapt` flag rules, `test_cli_json_flags` (new `backup_run` key), `test_cache_save_held_file` (`Namespace` has no `undo`) |
| 12-04 3:44 PM | 0.5.0 | ABORTED at package | package | extension tests: "writes only after the inline confirmation", "reads the apply document and nothing else", "Problems: doubled plural forms" |
| 12-04 4:08 PM | 0.5.0 | RELEASED (2m 02s) | none | no failure |
| 12-05 11:46 AM | 0.6.0 | NOT FULLY RELEASED | checks | `test_screens_cmd` tabs from the extension source; package: extension tests on MCP manifest and "every translate.py command has a row" (tests ignored) |
| 12-05 4:27 PM | 0.6.1 | NOT FULLY RELEASED | preflight | working tree 60 (ignored); `test_contract_fixtures` reason key missing from the catalog; package: extension "plain words" and "banned words" tests |
| 12-05 8:13 PM | 0.6.2 | NOT FULLY RELEASED (4 ignored) | checks | `test_write_source_scan` `cli/llamacpp.py:163`; package: extension `stepped(ctx)` guard; marketplace and GitHub release failed after the package failure was ignored (sign-in and `gh` messages; exact cause unverified) |
| 12-05 8:53 PM | 0.6.3 | RELEASED (2m 15s) | none | no failure |
| 12-05 10:41 PM | 0.6.4 | NOT FULLY RELEASED | checks | `test_l10n_picker` literal language list `engines/llamacpp/relocate.py:613` |
| 12-07 10:49 PM | 0.6.5 | NOT FULLY RELEASED (3 ignored; no GitHub release) | preflight | working tree 12; `test_cli_levels_preview` (`True is not false`); same `relocate.py:613` literal list as 0.6.4 |
| 12-08 8:28 PM | 0.6.6 | NOT FULLY RELEASED | preflight | working tree 22; main 3 commits behind origin |
| 12-11 1:00 AM | 0.7.0 | RELEASED (7h 46m) | checks | `test_write_source_scan` `after_run/app_files.py:144`; `test_plural_number_hardening` x2 and `test_cli_run_locale` (project named by folder, exit 2 != 0); `test_click_confirm`; `test_settings_allowlist` fixture rows differ from the catalog; `test_l10n_config` 7644 != 7672 and fragment `logs`; `test_cli_levels` KeyError; package: extension focus tests |
| 12-11 11:22 AM | 0.8.0 | no verdict line (ended at an Ignore/Retry prompt; unverified) | preflight | main 2 behind origin; `test_accept_held_pins` message, `test_settings_allowlist` fixture, `test_package_check` drive path `engines/data_move.py:132`, `test_backend_builders` (`run_id`), `test_validate_engine_output` |
| 12-11 1:45 PM | 0.8.0 | RELEASED (49m 07s) | checks | `test_package_check` drive path `data_move.py:132`; run with 1 of 24 workers (1.8 GB free, 9.2 GB needed) |
| 12-14 2:50 AM | 0.9.0 | no verdict line (ended at prompt; unverified) | preflight | main 6 behind origin; `tm` Dart suite exit 1 with no failed test (`dart pub get` had not run) |
| 12-14 2:50 AM | 0.9.0 | dry run, PASSED WITH 3 IGNORED | preflight | behind origin 6; `test_entry_dispatch` x2 (`site` missing from the table); `test_no_drive_paths` `after_run/toolchain.py:47`; `test_package_check` x2; `test_l10n_picker` `site/generators.py:77`; `test_write_source_scan` `cli/_engines_checks.py:55`; `test_project_mode`; `test_l10n_config` x3; `test_contract_fixtures` |
| 12-14 3:03 AM | 0.9.0 | dry run PASSED | none | no failure |
| 12-14 4:43 AM | 0.9.0 | no verdict line (cut off after the release commit; unverified) | none | no failure shown |
| 12-14 4:46 AM | 0.9.0 | RELEASED (2m 55s) | none | resumed the partial release |
| 12-14 5:26 AM | 0.9.1 | dry run PASSED | none | no failure |
| 12-14 5:40 AM | 0.9.1 | RELEASED (2m 46s) | none | no failure |
| 12-14 3:17 PM | 0.10.0 | NOT FULLY RELEASED (1h 12m) | preflight | working tree 35 files that ship or are tested; main 92 behind origin with incoming changes to files with local edits; `test_engines_detach_real` `PermissionError` on a temp `.pid`; `test_write_source_scan` `crash.py:135`; `test_test_select` (new extension scanner `errorReport.test.ts`); `test_l10n_config` x2; `test_report_pages` hard-coded text; `test_screens_cmd` tabs; `test_rule_locales` |
| 12-15 11:57 AM | 0.10.1 | RELEASED (41m 42s) | package | package failed twice: extension tests "other invalid JSON ... no Resolve Conflict", "the bundle is exactly what `npm run l10n` writes", UI strings rules, "Problems: broken files" |
| 12-16 8:33 PM | 0.11.0 | NOT FULLY RELEASED (40m 21s) | preflight | working tree 3 files; `test_entry_dispatch` README table x2; `test_setup_stale_process_store` (`ollama.exe serve` vs `ollama app.exe`); package failed (cause unverified) |
| 12-17 12:56 PM | 0.12.0 | no verdict line (stopped after package failed; unverified) | preflight | working tree 1 file; `test_l10n_config.test_locales_match_settings_default` (9 languages vs `['fr','ar']`); package: extension tests "one main button and at most six controls", "every setup code is classified exactly once" |
| 12-17 1:10 PM | 0.12.0 | RELEASED (3m 49s) | none | 13 of 24 workers (6.1 GB free) |
| 12-21 9:14 AM | 0.13.0 | no verdict line (2h 42m, at package; unverified) | preflight | `npm ci` not run (dev packages missing); working tree 182 files; main 11 behind origin with edits to the same files; no Marketplace sign-in; `test_site_generators` carousel/feed not byte-identical to the site; `test_site_build` pages differ from the site output; `test_contract_fixtures` (`bench-report.rated.json` not named in a contract); package: extension `stepped(ctx)` guard and status-bar test |
| 12-21 1:29 PM | 0.13.0 | NOT FULLY RELEASED (24m 54s) | preflight | working tree 152 files that ship or are tested (ignored) |

## 3. Cause categories (counted by release, a release can sit in several)

| # | Category | Releases | Count | Examples |
|---|---|---|---|---|
| A | Source-scan and shipped-content guards trip on new code | 0.2.5, 0.2.6, 0.3.0, 0.4.0, 0.4.1, 0.4.3, 0.5.0, 0.6.2, 0.6.4, 0.6.5, 0.7.0, 0.8.0, 0.9.0, 0.10.0 | 14 | `test_write_source_scan` direct catalog write (7 releases), drive path in shipped code via `test_package_check` or `test_no_drive_paths` or the changelog check (6), `test_l10n_picker` literal language list (4), `test_report_pages` hard-coded text (1) |
| B | Dirty working tree at preflight | 0.2.4, 0.2.6, 0.3.0, 0.4.0, 0.4.2, 0.4.3, 0.6.1, 0.6.5, 0.6.6, 0.10.0, 0.11.0, 0.12.0, 0.13.0 | 13 | 1 to 182 uncommitted files; 10 of the 13 ended NOT FULLY RELEASED; 3 (0.2.6, 0.4.0, 0.12.0) ended RELEASED |
| C | Fixture, catalog, count, README or command-table not updated with the code | 0.2.5, 0.2.6, 0.4.3, 0.6.0, 0.6.1, 0.7.0, 0.8.0, 0.9.0, 0.10.0, 0.11.0, 0.12.0, 0.13.0 | 12 | `test_l10n_config` counts and locale lists (6), `test_entry_dispatch` command or README table (3), `test_settings_allowlist` fixture rows (2), `test_contract_fixtures` (3), extension "every translate.py command has a row" and "inventory matches the entry scripts" (2) |
| D | Test stale after a behavior change | 0.2.5, 0.2.6, 0.5.0, 0.6.0, 0.6.1, 0.6.5, 0.7.0, 0.8.0, 0.9.0, 0.10.0, 0.11.0 | 11 | `test_cli_json_flags` (new key), `test_cache_save_held_file`, `test_variants_adapt`, `test_plural_number_hardening`, `test_accept_held_pins` message, `test_setup_stale_process_store`, `test_publish_flow`, `target_paths` import path |
| E | Extension TypeScript guard tests, first run at package (step 4) | 0.2.6, 0.4.0, 0.5.0, 0.6.0, 0.6.1, 0.6.2, 0.7.0, 0.10.1, 0.12.0, 0.13.0 | 10 verified (+2 "package failed", cause unverified: 0.4.3, 0.11.0) | `stepped(ctx)`, plain-words, banned-words, one-marker-per-status, six-controls, l10n bundle exactness |
| F | Branch behind origin | 0.6.6, 0.8.0, 0.9.0, 0.10.0, 0.13.0 | 5 | 2 to 92 commits behind |
| G | Sign-in or token | 0.2.4 (`OVSX_PAT`), 0.6.2 (Marketplace, `gh`; exact cause unverified), 0.13.0 (no Marketplace sign-in) | 3 | |
| H | Environment or tooling | 0.9.0 (`dart pub get` not run, `tm` suite), 0.10.0 (`PermissionError` on a test temp file), 0.13.0 (`npm ci` not run) | 3 | |
| I | Changelog or version state | 0.2.5 (drive path in CHANGELOG.md:74), 0.4.0 (heading left renamed), 0.2.6 and 0.3.0 (1 changelog problem each, cause unverified) | 4 | |
| J | Owner stopped the run | 0.2.4, 0.4.3 | 2 | Ctrl+C at 27m 10s and 43s |
| K | RAM / slow run | `SLOW RUN` notice in 0.8.0 (1.8 GB free), 0.9.0 (7.4 GB), 0.9.1 (7.0 GB), 0.12.0 (6.1 GB); runs of 1h 12m (0.10.0), 2h 42m (0.13.0), 7h 46m (0.7.0, sat at a prompt) | 4 notices, 0 failures caused | |
| L | Cross-repo parity with saropa.com | 0.13.0 (`test_site_generators` carousel/feed, `test_site_build` pages) | 1 | feed differs in dates (2026-12-17 vs 2026-12-13) and pages differ in `features` de/ar |
| M | Open VSX not confirmed in the run | 0.4.2 (no `release.yml` run within 10:00); most other releases print "not listed yet" | not a failure | GitHub Actions publishes Open VSX after the run |

## 4. Earliest catch point and what publish.py already does

Pre-commit (`.githooks/pre-commit`) runs: AI-material gate, secret gate, US spelling gate, locale catalog gates, changelog gate. It runs no test and no guard test. `build.py test` and the test selector (`test_select`, runs only tests covering changed files) exist; the selector is also what `package` uses (143 of 151 extension test files selected from files changed since the last tag). The global rule limits agents to focused tests, so the first full Python test run and the first extension TypeScript test run happen inside publish.py.

| Category | Earliest point it could be caught | publish.py already checks earlier than its end? |
|---|---|---|
| A guards (`write_source_scan`, `no_drive_paths`, `l10n_picker`, `report_pages`) | pre-commit on staged files, or `build.py check` (4 to 8 s, 3 checks today). These are static scans; no model or network. | No. They run inside step 2 tests, after preflight, behind about 1 to 20 min of other tests. Drive path in CHANGELOG is caught by `check` (step 2 first stage), which is early. |
| B dirty tree | A pre-release commit of the change set; preflight (step 1) already lists it. | Yes, step 1, first thing. Failure persists because the work is still uncommitted when publish starts (13 of 25). |
| C fixtures, counts, README tables | Pre-commit locale catalog gate covers catalogs only. `test_entry_dispatch`, `test_settings_allowlist`, `test_contract_fixtures` run only in the Python suites. | No. Step 2 only. |
| D stale tests | The focused test file for each touched source file during development (test selector). | No. Step 2 runs all 285 to 376 test children. |
| E extension TS tests | `npm test` for the touched extension test files during development. | No. `build.py full` does not run the `extension` suite (the `[test]` header lists tooling, i18n, bench, hub, models, daemon, tm). The first TS run is `package` (step 4), after steps 1 to 3. |
| F behind origin | `git fetch` before starting. Since 0.9.1 `publish.py` pulls with `--rebase --autostash` unless incoming commits touch locally edited files (0.10.0 and 0.13.0 still failed on this). | Yes, step 1. |
| G sign-in or token | A one-time setup before the release day. | Yes, step 1 (tokens and `gh`). Failure occurs because the token is missing at that moment. |
| H environment | `npm ci` and `dart pub get` once per clone. | Step 1 detects missing dev packages (0.13.0); `dart pub get` is reported as a skipped suite. |
| I changelog or version | Pre-commit changelog gate; `build.py check` changelog check. | Yes, step 2 check and step 3. |
| L saropa.com parity | Run the two parity tests when site generator code or the carousel/feed data changes. | No. Step 2 only. |

## 5. Top 3 root causes by count

1. Guard tests trip on new code (category A): 14 of 25 releases. The scans (direct catalog write, drive path, literal language list, hard-coded text) are static and are first run inside publish's step 2.
2. Dirty working tree at preflight (category B): 13 of 25 releases. The work is uncommitted when the release starts (1 to 182 files); preflight reports it first, before any test.
3. Fixture, catalog, count, README or command-table not updated with the code (category C): 12 of 25 releases. Fourth is stale tests (D): 11. C and D together (union): 14 of 25 releases.

Combined structural cause: 20 of 25 releases first met a named test or package failure inside publish.py, because the Python guard suites and the extension TypeScript suite run in full only there. Pre-commit runs 0 tests.
