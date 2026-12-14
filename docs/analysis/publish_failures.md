# publish.py failures: every logged run, root cause, defect or fragility

Source: the 30 logs in `reports/*/*_publish.log` (2026-12-01 to 2026-12-14) and the four captured outputs in `D:\tmp` (`publish_dry.out`, `publish_dry2.out`, `publish_full.out`, `publish_full2.out`; they duplicate the 12-14 logs 025058, 030357, 044355 and 044634, so they add no rows).

Result of the 30 runs: 9 ended RELEASED (3 of them, runs 15, 19 and 30, with no failure at any step; 6 only after the owner pressed Retry on one or more failures), 10 ended NOT FULLY RELEASED (a failure was ignored, so a step was skipped or a gate bypassed), 6 were aborted, 3 left no final line (killed from outside), and 2 were dry runs (one passed with 3 ignored failures, one passed clean). Only 5 of the 30 runs (15, 19, 28, 29, 30) hit no failure; the other 25 hit at least one.

Class key: DEFECT = a real defect in the tree or the hub that the gate rightly caught (the gate must stay). FRAGILITY = the run failed on something it could repair itself or that was brittle (fixed in the hub, see the fix list). OWNER = the owner stopped it.

| # | Date, start | Mode | First failure | Root cause | Class |
|---|---|---|---|---|---|
| 1 | 12-01 11:02 AM | full | Open VSX token not set (ignored), then tests stopped moving | OVSX_PAT absent; a test (`test_redo` needs-yes-without-console) waited on the console keyboard behind the progress bar for 27 min until Ctrl+C | FRAGILITY (token check, since moved to GitHub Actions) and FRAGILITY (children inherited stdin) |
| 2 | 12-01 11:30 AM | full | working tree 12 files; build check: syntax, 1 file failed | uncommitted work from other sessions; a syntax error in a file mid-edit | DEFECT (syntax) plus FRAGILITY (dirty tree) |
| 3 | 12-01 1:43 PM | full | Open VSX token not set (ignored) | OVSX_PAT absent; released v0.2.4 NOT FULLY (Open VSX skipped) | FRAGILITY (since fixed) |
| 4 | 12-01 4:26 PM | full | changelog check failed; then 2 test errors `No module named 'target_paths'`; then package failed | changelog format; test import path; extension tests | DEFECT; RELEASED v0.2.5 after retries |
| 5 | 12-01 10:08 PM | full | working tree 9 files; changelog check; `test_manifest_text` 6 != 5; `test_package_check` drive path; package failed | other sessions' edits; a drive path in shipped code | DEFECT plus FRAGILITY (dirty tree); RELEASED v0.2.6 |
| 6 | 12-01 11:26 PM | full | working tree 8 files; changelog check; `test_package_check` drive path | as above | DEFECT plus FRAGILITY; NOT FULLY v0.3.0 |
| 7 | 12-02 8:48 AM | full | `test_package_check` drive path; package failed | `extension/tool/.../active_store.py:39` names a drive path | DEFECT; aborted |
| 8 | 12-02 9:06 AM | full | CHANGELOG has no Unreleased section (3 retries), working tree 2 files | an earlier aborted run had already renamed the heading; the edits were undone by hand | FRAGILITY (stale state after a partial release); RELEASED v0.4.0 |
| 9 | 12-02 11:18 AM | full | `test_write_source_scan` direct catalog write | `engines/program_move.py:386` | DEFECT; RELEASED v0.4.1 |
| 10 | 12-02 1:13 PM | full | working tree 18 files (ignored) | other sessions' edits | FRAGILITY; NOT FULLY v0.4.2 |
| 11 | 12-03 9:54 PM | full | none; Ctrl+C at 43 s inside `test_guard` | the owner stopped it; the second Ctrl+C in the summary printed a traceback | OWNER |
| 12 | 12-03 11:39 PM | full | working tree 22 files; `test_entry_dispatch` command table and README table; `test_write_source_scan`; package failed twice | new subcommand not in the table or README; direct writes | DEFECT plus FRAGILITY; NOT FULLY v0.4.3 |
| 13 | 12-04 2:58 PM | full | `test_progress` ValueError; `test_package_check` x2; `test_write_source_scan` | tree in flux | DEFECT; aborted |
| 14 | 12-04 3:44 PM | full | package step: 4 extension guard tests failed (`stepped(ctx)`, apply document, confirmation) | source-scanning guards on `extension/src` | DEFECT; aborted |
| 15 | 12-04 4:08 PM | full | none | | RELEASED v0.5.0 (2 m) |
| 16 | 12-05 11:46 AM | full | `test_screens_cmd` tabs from the extension source; package failed | tree in flux | DEFECT; tests ignored, NOT FULLY v0.6.0 |
| 17 | 12-05 4:27 PM | full | working tree 60 files; `test_contract_fixtures` reason key missing; package failed twice | other sessions' edits; a fixture key missing from the catalog | DEFECT plus FRAGILITY; NOT FULLY v0.6.1 |
| 18 | 12-05 8:13 PM | full | `test_write_source_scan` (`cli/llamacpp.py:163`); package failed and was ignored, so Marketplace ENOENT (.vsix missing) and GitHub release failed | ignoring the package failure let the uploads run with no file (the package-gate fix came after) | DEFECT plus FRAGILITY (gate since added); NOT FULLY v0.6.2, 4 ignored |
| 19 | 12-05 8:53 PM | full | none | | RELEASED v0.6.3 (2 m) |
| 20 | 12-05 10:41 PM | full | `test_l10n_picker` literal language list (`relocate.py:613`) | | DEFECT; ignored, NOT FULLY v0.6.4 |
| 21 | 12-07 10:49 PM | full | working tree 12 files; `test_cli_levels_preview`, `test_l10n_picker`; then GitHub release skipped: "HEAD is not the release commit" | another session committed after the release commit; tag and release compared against HEAD | DEFECT plus FRAGILITY (HEAD race); NOT FULLY v0.6.5, GitHub release never made |
| 22 | 12-08 8:28 PM | full | working tree 22 files; main 3 commits behind origin (both ignored) | other sessions' edits and pushes | FRAGILITY; NOT FULLY v0.6.6 |
| 23 | 12-11 1:00 AM | full | `test_write_source_scan`; `test_plural_number_hardening`; package failed twice | | DEFECT; sat at the prompt about 7 h, RELEASED v0.7.0 (7 h 46 m) |
| 24 | 12-11 11:22 AM | full | main 2 commits behind origin; `test_accept_held_pins`, `test_settings_allowlist` | origin moved; tests out of date with source | FRAGILITY (pull) plus DEFECT; no final line (killed) |
| 25 | 12-11 1:45 PM | full | `test_package_check` drive path (`engines/data_move.py:132`); package failed 3 times | | DEFECT; RELEASED v0.8.0 (49 min) |
| 26 | 12-14 2:50 AM | full | main 6 commits behind origin; tests failed | origin moved | FRAGILITY plus DEFECT; no final line (killed) |
| 27 | 12-14 2:50 AM | dry | same: behind origin; `test_entry_dispatch` table; `test_no_drive_paths`; package failed | `site` subcommand missing from table; `after_run/toolchain.py:47` drive path | FRAGILITY plus DEFECT; passed with 3 ignored (5 m 30 s) |
| 28 | 12-14 3:03 AM | dry | none | after a manual pull and fixes | PASSED (1 m 59 s) |
| 29 | 12-14 4:43 AM | full | none; the run was cut off right after the release commit (Marketplace already published) | the caller's command timeout ended the process; state left: published, committed, not pushed, not tagged | stale state; recovered by run 30 |
| 30 | 12-14 4:46 AM | full | none | resumed the partial release by itself (the resume logic works) | RELEASED v0.9.0 (2 m 55 s) |

## What the table says

1. Most first failures are real: the tests and checks caught defects (drive paths in shipped code, unregistered subcommands, direct catalog writes, extension guard tests). Those gates stay. They fail so often because publish runs the repository guard tests against a tree that other sessions are editing at the same time.
2. Failures that were not defects in the tree and are the hub's to repair:
   - Behind origin (runs 22, 24, 26, 27): the message told the owner to run `git pull --rebase`.
   - Uncommitted edits that cannot change a release (CHANGELOG.md, notes folders) counted as a failure (9 runs hit the working-tree check; in the logged lists CHANGELOG.md and `bugs/` notes were among them).
   - Children inherited the owner's keyboard (run 1: 27 minutes lost behind a hidden prompt).
   - HEAD moved while the release ran (run 21: the GitHub release was skipped and v0.6.5 has none).
   - Open VSX token missing (runs 1 to 3): fixed earlier by publishing Open VSX from GitHub Actions.
   - A package failure that was ignored let the uploads run with no file (run 18): fixed earlier by the package gate.
3. Not hub defects: Ctrl+C by the owner (runs 1, 11), a run left at a prompt overnight (run 23), and runs killed by a caller's timeout (runs 24, 26, 29; run 29 was recovered by the resume logic with no manual step).
4. Resource-starved test runs: logs show `SLOW RUN` notes (17 to 19 of 24 workers when 7 to 8 GB was free; 1 of 24 workers at 1.8 GB free on 12-11 1:45 PM). No logged failure is caused by it; it lengthened runs 25 (49 min) and 8. The existing note already names the process to close, so no change was made.

## Fixes made (scripts/.shared/publish_flow.py, publish_log.py)

- Behind origin is repaired by `git pull --rebase` (with `--autostash` when uncommitted edits exist and no incoming commit touches them). A conflict is undone with `git rebase --abort` and reported with what failed, why and what to do. Another branch, a clash with uncommitted edits, or a pull that leaves the branch behind remain failures with that message.
- The working-tree check no longer fails on CHANGELOG.md or on `bugs/`, `plans/`, `research/`, `reports/`; they are named in a note. Source edits still fail, with the reason and the command.
- `publish_log.pump` starts the build with closed stdin, so a test that reads the keyboard ends at once instead of hanging the release.
- The release commit is remembered (and found by subject when HEAD moved); the tag, the pushed-check and the GitHub release name it instead of HEAD.

## Not changed

- Real quality gates: tests, package check, changelog check, package gate are unchanged.
- A second Ctrl+C while the summary prints still shows a traceback (owner-caused).
- Recognizing a partial release whose release commit is no longer HEAD (resume detection still starts from HEAD); only the tag and release steps of the same run use the remembered commit.
