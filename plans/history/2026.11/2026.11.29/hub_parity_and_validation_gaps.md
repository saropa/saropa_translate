# Hub parity and validation gaps

The hub lacked several checks and commands that the project pipelines need (locale script checks, catalog gate and audit parity, override import, manifest rebuild), and prompts did not name locale variants. A review of the first implementation found seven further defects: a low clean count, an early exit from baseline creation, an over-broad do-not-translate term, three override import faults and a duplicated Traditional Chinese rule.

## Changes in bb53553..9ebb4de

- `bb53553`: the cache-load report was closed and moved to `plans/history/2026.11/2026.11.29/`.
- `73b2fc3`: locale tags are matched in any case or separator and by script and region in prompts (prompt version 3). Project configs accept `language_names`, a list of `register` rules and `english_only`.
- `e2e8817`: hard checks `script.variant`, `script.foreign_letters` and `invented.phrase` were added. `VALIDATOR_VERSION` is 3.
- `e0d71d1`: `catalog_check` gained `--fail-on-missing` and fails on keys repeated across TypeScript registry files. Audit, reports and dashboard count English fallbacks apart and report duplicate and orphan keys. An untracked registry no longer blocks an unrelated staged check.
- `feb902c`: `import_overrides` and `manifest` commands, the `manifest.literal_string` config rule, refusal of unlisted locales by `run`, new shared do-not-translate terms, and indexed JSON object members (large catalog reads were quadratic).
- `9ebb4de`: scripts README and changelog.

## Review findings and fixes

All seven findings were confirmed in the code and fixed. Tests were written before the fixes.

1. Clean count: findings on English-fallback keys were subtracted from `present`, which excludes those keys. The audit writes an optional locale count, `english_fallback_flagged`, the C5 check bounds it by `english_fallback`, and the report view excludes those keys from the subtraction.
2. `--init-baseline` returned before repeated and missing keys were examined. The baseline is written, then those are listed and the command exits 1. Baselined findings do not fail that run.
3. `Marketplace` was on the shared do-not-translate list, forcing the English word in every project. It was removed; `Logcat` stays. A project opts in through `dnt_terms`.
4. An error part-way through an import dropped the completed items and restore lines. `apply` ends the run and raises `ImportInterrupted` with them; the command prints counts, restored lines and the number not completed (`error` and `not_attempted` in JSON) and exits 2.
5. Two English files sharing one locale file planned the same override twice. Targets are deduplicated by file path.
6. Locales were matched by exact string. Tags are compared with case and `-`/`_` folded, file tags are accepted, writes use the configured locale, and rows that name one locale two ways fold into one decision with the later row winning.
7. The Traditional Chinese rule existed in both the prompt names and the script check, and the two differed for a Chinese tag with a script other than `Hans` or `Hant`. `scripts/.shared/hub/locale_tags.py` holds the one rule: a written script decides, otherwise the region.

## Hardening

- `script.variant` was run over existing text: 6542 values of human-made Taiwan and Hong Kong catalogs (Android SDK, Flutter, other open catalogs), 6 flagged, all Simplified characters; 3961 values of two projects' zh-TW catalogs, 270 flagged. Four valid characters it also rejected (`卧`, `囱`, `葱`, `叁`) are accepted now. `强` stays flagged.
- `import`, `manifest`, `catalog_check` and `run --locale zz --dry-run` were run on generated temporary projects. Dry runs and checks changed no file, a repeated import changed none, protected values and an orphan row were reported, a duplicated key was refused and the unlisted locale exited 2.
- `catalog_check --fail-on-orphans` was added, tests first, with a small temporary project.
- `plans/history/2026.12/2026.12.13/stricter_check_preview.md` describes a preview command that is not built.
- After these changes the full `scripts/build.py test` and `scripts/build.py check` were run once; results are under Tests.

## Tests

Final run of `scripts/build.py test` (all suites passed, 0 failures):

| Suite | Tests | Skipped |
|---|---|---|
| tooling | 69 | 1 |
| i18n | 284 | 5 |
| bench | 77 | 0 |
| hub (96 files) | 1313 | 3 |
| models | 67 | 0 |
| daemon | 161 | 2 |
| total | 1971 | 11 |

`scripts/build.py check`: passing.

Run during the review fixes:

- `scripts/build.py test hub`: 1308 tests in 96 files, all passing, 3 skipped. One intermediate run failed the language-literal guard on the new module's region set; the set was written in upper case, as the earlier prompt code had it.
- `scripts/build.py check`: passing (syntax, US spelling, one changelog Unreleased section).
- New or changed tests: `test_parity_gaps.py`, `test_import_overrides.py`, `test_spans_dnt_defaults.py`, `test_locale_tags.py`. One existing assertion changed: `--init-baseline` on a project with a repeated key now expects exit 1.
- No model, translation run or download was involved. Other suites were not run for the review fixes.

## Known limits

- Orphan keys fail the catalog gate only with `--fail-on-orphans` (off by default).
- Fixed after this report: the stores re-read their file for every string (`catalog_check` took 268 s on 28 locales and 5000 keys). On 500 strings with 300 protection and 300 known-bad records the scan went from 1.74 s to 0.18 s. The large project was not re-timed.
- A store reread is triggered by a change of file id, size or modification time; an in-place edit that keeps all three is not seen by a store object already loaded.
- A real `import` of 303 values on that project took 93 s.
- Fixed after this report: `manifest` refuses an ARB with a duplicated key in check, dry run and real run.
- Nothing rescans stored levels after a validator version change: a value with a recorded level keeps it.
- Project reports in `bugs/qa_queue/` remain open; each needs its project's migration or verification.
- `saropa_log_capture` needs `Marketplace` in its own `dnt_terms` to keep that word protected.
- Audits written before `english_fallback_flagged` existed keep the lower clean count until the audit is run again.
- `VALIDATOR_VERSION` was not raised for the review fixes. Removing `Marketplace` and narrowing the Traditional Chinese rule only loosen checks.
