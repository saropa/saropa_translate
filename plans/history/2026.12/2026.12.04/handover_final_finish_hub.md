# Finish review: Python changes 7f9a875d..origin/main (scripts, docs/contracts)

Completed 2026-12-04. Scope: project check speed (lexer, settings rules, validators, span parser), stray bold and brand-name validators, new Undo backups (issues undo, models locale-undo, engines blobs unignore/undo-use, whole-file runs for Fix All, plural forms, known-problems list, Remove Unused Texts), click-confirm gate for Remove Unused Texts.

## Fixed in this review

- `hub/cli/keyscan.py`: `remove --json` with a typed "yes" asked the question with the preview left out (blind confirmation) and wrote the prompt and cancel line into the JSON stdout. Preview, question and cancel line now go to stderr; only a clicked removal skips the preview. Test: `test_typed_yes_with_json_shows_preview_on_stderr`.
- `hub/models/model_settings.py`, `models_cli.py`: a per-language change wrote the choice before reading the undo journal; a damaged journal left the change made with no record and the CLI said "invalid locale". The journal is now read (and its `entries` shape checked) before the write. `locale-undo` on a damaged file answers `refused_reason: damaged` with a catalog line (`models.locale_undo.damaged`) instead of a traceback. Test: `test_damaged_journal_stops_the_change_and_the_undo`.
- `i18n/bad_translations.py`: purge Undo validates every journal entry before touching the cache; a damaged journal refuses the whole Undo (KeyError traceback part-way before). Test: `test_undo_of_a_damaged_journal_writes_nothing`.

## Reviewed, no defect found

- Issues undo (`sync.undo_action`, `store.last_event`): refuses unless the named event is still the newest status change; notes skipped; reopen by Undo excluded from "back again".
- Fix All whole-file run incl. the tool's settings copy; `own_undo=False` avoids a second run per change.
- Plural forms and known-problems list whole-file runs: backup before write, record only written files, no Undo offered when the record fails.
- Remove Unused Texts file run: records only files with a removed value; unbacked files raise BAD_BACKUP, never deletion.
- Engines unignore / undo-use: undo-use refuses when the recorded folder is no longer the one Use set.
- Click gate (`_common.click_confirmed`) unchanged: popped on read, refused in an agent session.
- Speed shortcuts: lexer regex runs (`\s`/`\w` equal `isspace`/`isalnum`), NamedTuple Token, string fast path, identifier repeat skip, accessor start filter, settings-rule word pre-filters (each pattern needs the filtered word with matching case rules), `_list_assignments` vs `finditer`, span parser guards, script/name caches, ASCII shortcuts.

## Equivalence run on D:\src\contacts (read only)

`translate.py health D:/src/contacts --json --doctor`, each side with its own temp data and cache folder under `D:/tmp/hfp_check`, limit 1200 s.

- main: 298 s, exit 0. 7f9a875d: 392 s, exit 0.
- Project-check JSON: identical apart from the audit file path (temp folder and time stamp). Totals: 23 languages, 26554 texts, 7261 broken, 39228 warnings, 191745 missing, 0 unused; 86 settings notes.
- Audit files: identical apart from `validator_version` 9 vs 8 (the intended bump). The new stray-bold and spaced-brand rules change no finding on contacts.
- `git status` of contacts unchanged before and after.

## Unverified

- Screens' handling of the new `refused_reason: damaged` from `models locale-undo` (extension shows `reason`; not run).
- Full test suites not run (focused files only: test_keyscan_cli, test_locale_choice, test_project_mode, all passed).
