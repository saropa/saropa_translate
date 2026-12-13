# Missed error types: count hits and false hits of the new checks on the real projects

Status: Open. Created 2026-12-13 when Part 1 of `plans/history/2026.12/2026.12.13/detect_missed_error_types.md`
was built (checks 1-8, tested on synthetic projects only).

Why: the cloud sees only this repository. Whether each new check finds the real errors of the 2026-11-30
report, and how often it is wrong, can only be measured on the owner's PC, where the projects are. The
plan's rule: a check with more false hits than real ones is narrowed before release.

How: on the PC, read only, no model and no "run it" needed (nothing is translated or written into a
project). For each registered project:

```
py -3 scripts/translate.py doctor --config <project> --json > D:\tmp\doctor_<project>.json
py -3 scripts/translate.py health <project folder> --doctor --json > D:\tmp\health_<project>.json
py -3 scripts/translate.py health <project folder> --doctor --json > D:\tmp\health2_<project>.json
```

The health check runs twice on purpose: the first run only starts the outdated record
(`outdated_tracking` is `first_check`); the second compares with it. For the outdated rows to show
anything, change one English text by hand in a scratch copy of a project between the two runs, or run
the second check after the next real English change.

Where to record: one row per check in the table below (hits, false hits, the projects they came from),
then recount the coverage table of the local error report in `docs/analysis/` (git-ignored): the count
of types found by no check goes down by the number of checks below with a confirmed hit.

## Checks to count

| Check | Error type | Hits | False hits | Notes |
|---|---|---|---|---|
| `ci.l10n_tests_unwired` | E03 | | | |
| `locales.legacy_code` | C04 | | | |
| `locales.platform_codes_disagree` | C04 | | | |
| `engine.prompt_cut_short` | D11 | | | |
| `engine.prompt_code_only` | D11 | | | |
| Problems `outdated` rows (second check) | A10 | | | |
| `code.failure_exit_zero` | D07 | | | |
| `code.sentence_from_pieces` | A17 | | | |
| `plural.count_without_plural` | A17 | | | |
| `settings.english_only_translated` (health `--doctor`) | A18 | | | |
| `code.dry_run_writes` | D06 | | | |

## Also to see on the PC

1. Problems tab (extension and dashboard): an `outdated` row shows the kind name "English changed since
   translated" and its group; the screens give it no "It's fine" button yet. Until they do,
   `translate.py findings accept <project> --all --check text.outdated --reason "<why>"` marks them fine.
2. Each new settings note on the Overview shows its own title and fix sentence (not the generic one).
