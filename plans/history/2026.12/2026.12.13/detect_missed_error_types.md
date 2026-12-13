# Detect the error types still missed

Status: 2026-12-13. Part 1 built (checks 1-8, owner's go 2026-12-13). Where the rest went:

- The LOCAL `doctor` run (hits and false hits per check) and the recount of the report's coverage
  table: `bugs/human/MISSED_ERROR_TYPE_CHECKS_PC_RUN.md`.
- Part 2 rows 9 and 13 (the two optional partial checks) were not built; they are not part of the
  approved scope and wait for a new ask.

Built as:

| # | Check | Where |
|---|---|---|
| 1 | `ci.l10n_tests_unwired` | `hub/configcheck/rules_hooks.py` |
| 2 | `locales.legacy_code`, `locales.platform_codes_disagree` | `hub/configcheck/rules_locale_codes.py` (new theme module: `rules_locales.py` was already 640 lines) |
| 3 | `engine.prompt_cut_short`, `engine.prompt_code_only` | `hub/configcheck/rules_engine.py` |
| 4 | Problems kind `outdated` (check id `text.outdated`, `found_by` `history`), `outdated_tracking` | `hub/health/outdated.py`; contract `project-check.v1` |
| 5 | `code.failure_exit_zero` (Python by AST, JS/TS by pattern) | `hub/configcheck/rules_code_flow.py` |
| 6 | `code.sentence_from_pieces`; `plural.count_without_plural` | `rules_code.py`; `rules_catalogs.py` (a settings note per English ARB template, not a row per language: the problem is in the US English text) |
| 7 | Run plan skips every English-only key, also one with a value (bug fixed and tested); `settings.english_only_translated` note | `hub/translate/runner.py`; `hub/health/check.py` |
| 8 | `code.dry_run_writes` | `hub/configcheck/rules_code_flow.py` |

Tests: `test_configcheck_missed_types.py`, `test_health_outdated.py`, `test_cli_run_locale.py`
(`EnglishOnlyWithValueTests`), `test_label_dismiss.py` (outdated dismissal). The detail texts of the
settings notes stay English sentences, as every other rule's detail does; each rule's title and fix are
in the hub's l10n catalog (`health.title.*`, `health.fix.*`).

Source: the local, git-ignored error report in `docs/analysis/` (2026-11-30). It sorts the translation
errors raised in the owner's projects into 59 types; after the latest coverage update, 18 types are
found by no hub check. This plan covers those 18 only. It names no project: the type IDs (A09, E03 and
so on) are the report's, and the report holds the cases.

Out of scope: wrong or too-narrow matchers in existing rules (separate open item), types already found
in part, and the key scan for English-only projects (separate open item).

## How each new check is built

- A settings rule is one `Rule` in the existing `scripts/.shared/hub/configcheck/rules_<theme>.py` module
  for its theme (new module only for a new theme, added to `RULE_MODULES` in `runner.py`). Its notes then
  reach `doctor`, `health --doctor` and the Overview with no extra wiring.
- A value or history check goes in `scripts/.shared/hub/health/`, as a problem row with a check id.
- Tests: one positive and one negative fixture per check, in the hub test environment
  (`scripts/.shared/hub/tests/test_configcheck_<theme>.py`). No real project in a test.
- Detail text in the l10n catalogs; severity stated per check below; a why-comment on every function
  and condition; one `CHANGELOG.md` line per check.
- After the build, a read-only `doctor` run on real projects (LOCAL, owner's go) gives the hit count
  and false hits per check. A check with more false hits than real ones is narrowed before release.

## Part 1: can be machine-checked (in priority order)

Order: number of projects affected, then number of errors.

| # | ID | Type | Projects / errors | Check |
|---|---|---|---|---|
| 1 | E03 | Localization tests not run or too narrow | 5 / 7 | `ci.l10n_tests_unwired` |
| 2 | C04 | Inconsistent, legacy or unchecked language codes | 4 / 4 | `locales.legacy_code`, `locales.platform_codes_disagree` |
| 3 | D11 | Prompt context wrong or cut short | 4 / 4 | `engine.prompt_cut_short`, `engine.prompt_code_only` |
| 4 | A10 | Translation outdated after the English changed | 2 / 4 | health `outdated` rows |
| 5 | D07 | Failure reported as success | 2 / 2 | `code.failure_exit_zero` |
| 6 | A17 | Sentence built from pieces, plural or reused word | 1 / 3 | `code.sentence_from_pieces`, value check `plural.count_without_plural` |
| 7 | A18 | English-only key queued for translation | 1 / 1 | run-plan guard plus health warning |
| 8 | D06 | Dry run writes files | 1 / 1 | `code.dry_run_writes` |

1. **E03, `ci.l10n_tests_unwired`** (rules_hooks, medium). Finds test files whose name or folder says
   l10n, i18n, locale or translation. Flags them when (a) no CI workflow, npm script or pre-commit hook
   runs any test command, or (b) the runner's own settings leave them out (pytest `testpaths` or
   `--ignore`, a mocha or jest spec glob that misses them, a skipped tag in `dart_test.yaml`). A plain
   `pytest`, `dart test` or `npm test` in CI counts as running them. "Too narrow" (tests that run but
   check too little) is not machine-checkable; it stays with Part 2.
   Accept: fixture with a locale test and no CI test step flags; same fixture with `npm test` in a
   workflow is silent; fixture whose `testpaths` excludes the test flags.

2. **C04** (rules_locales).
   - `locales.legacy_code` (medium): legacy or deprecated tags in catalog file names and locale lists
     (`zh-CHS`, `zh-CHT`, `iw`, `in`, `ji`, `no` where `nb` is meant), with the modern tag in the detail.
   - `locales.platform_codes_disagree` (medium): iOS `.lproj` folder names and Android `values-*` folders
     compared with the catalog tags after normalizing (`zh-Hans` = `zh_CN` family, `b+` forms); a
     platform locale with no catalog, or a catalog with no platform locale, is one note.
   - Not built: a check that a `--locales` argument is validated. Telling validation code apart from
     other code gives more false hits than real ones.
   Accept: fixtures for each legacy tag; matching and mismatching `.lproj`/catalog sets.

3. **D11** (rules_engine, medium).
   - `engine.prompt_cut_short`: the English text, context or glossary sliced (`[:N]`, `substring(0, N)`,
     `truncate`) on the way into a prompt string (a string with "translate" and a locale placeholder).
   - `engine.prompt_code_only`: a prompt that inserts only the locale code (`{locale}`) with no language
     name looked up for it.
   Accept: fixtures with a sliced source text and with a code-only prompt flag; a prompt with a name
   lookup and an unsliced text is silent.

4. **A10, health `outdated` rows** (health, warning). The health cache keeps a hash of each English value
   with the check; on the next check, a key whose English hash changed while its translation did not is
   an `outdated` row, at the language file's key line. The first check of a project has no history and
   reports none (the screen says so). A change to the translation, or "fine", clears it. Detection only:
   it changes no quality level; whether `outdated` moves a level is C12 open point 8.
   Accept: isolated test: check, change the English, check again: one row per language; change the
   translation too: no row; first check: no rows and a "no history yet" note.

5. **D07, `code.failure_exit_zero`** (rules_code, high). In translation scripts (the files the settings
   rules already treat as translation code): an `except` (Python) or `catch` (JS/TS) inside a loop over
   locales or keys that only logs, `pass`es or `continue`s with no failure count; or a failure count that
   never reaches the exit code (unconditional `sys.exit(0)`, `return 0`, `process.exit(0)`).
   Python by AST; JS/TS by the existing lexer. Accept: fixtures for each shape flag; a loop that counts
   failures and exits non-zero is silent.

6. **A17** (low).
   - `code.sentence_from_pieces` (rules_code): string concatenation or a template literal joining two or
     more translation calls, or a translation call and a literal word, in Dart and TS (key scan lexer).
   - `plural.count_without_plural` (health value check, warning): an English value with a count
     placeholder and no ICU plural, in formats that support ICU.
   - Not checkable: one English word reused for two meanings (Part 2, same reason as A09).
   Accept: fixtures for `t('a') + n + t('b')`, `` `${t('a')} ${t('b')}` ``, `{count} files` with no
   plural; a plural ICU value is silent.

7. **A18** (low). (a) The hub's run plan skips keys on the project's English-only list; add a test that
   proves it (`translate/runner.py` `_skip_reason`) and fix it if it does not. (b) Health warning: a key on
   the English-only list that has values in language files. (c) Not built: guessing which keys are
   English-only from how code reads them.
   Accept: run-plan test with an English-only key gives no work item; fixture with a translated
   English-only key gives one warning.

8. **D06, `code.dry_run_writes`** (rules_code, high). Python by AST: in a script with a dry-run flag, a
   write call (`open` for writing, `write_text`, `write_bytes`, `json.dump` to a file, `shutil.copy*`,
   `os.replace`, `os.remove`) not under a branch that tests the dry-run name and not after an early
   return on it. Other languages not in the first version.
   Accept: fixture writing with no guard flags; guarded write and early-return script are silent.

## Part 2: not machine-checkable, and what covers them instead

| # | ID | Type | Projects / errors | Why no check | What covers it instead |
|---|---|---|---|---|---|
| 9 | F01 | Docs, comments or help describe old behavior | 8 / 18 | Needs knowing the real behavior; text has no ground truth | Partial check worth building: flags and script names in l10n docs and help that no longer exist in the code (extends the F02 missing-file rule). Rest: review |
| 10 | D13 | Pipeline keeps, restores or masks bad values | 3 / 11 | Behavior of each project's own pipeline, not a file pattern | The hub's value checks on the output files and the known-bad store catch the bad values themselves |
| 11 | D08 | Wrong engine or quality stamp | 2 / 4 | Written by the project's pipeline; the true engine is not known afterward | The hub stamps its own writes (provenance); a check that stamped models exist in the model registry is possible but weak |
| 12 | A09 | Wrong meaning, invented text or wrong tone | 2 / 3 | Needs a model or a native reader | Back-translation or similarity check during a run (owner's "run it"); native approval levels (C12) |
| 13 | B07 | App logic depends on English wording | 2 / 2 | General case needs data flow | Partial check worth building: a translation call's result compared with a literal (`t('x') == 'Yes'`) |
| 14 | A16 | English source wording wrong or outdated | 1 / 2 | Editorial judgment | Review |
| 15 | B06 | Project's own string extractor misses or misparses strings | 1 / 12 | Each extractor is custom | The hub key scan finds the effect (keys used in code but absent from the catalog) once it runs for English-only projects |
| 16 | B08 | Decision pending on what to translate | 1 / 1 | A decision, not a file state | Owner decision |
| 17 | E09 | Localization test failing | 1 / 3 | The hub does not run another project's tests | E03 (check 1) makes sure the tests run in the project's CI |
| 18 | G02 | Project ignored the hub's problem reports | 1 / 1 | A process failure | QA-queue status and age on the hub's screens; the unlinked-report check listed under WS07 |

Rows 9 and 13 have a partial check. If built, they follow the same pattern as Part 1 and come after
check 8.

## Done when

- Checks 1-8 built with their tests and listed in the settings rule list.
- The LOCAL `doctor` run records hits and false hits per check.
- The local report's coverage table is recounted; the count of types found by no check goes down from
  18 by the number of Part 1 checks with a confirmed hit.
