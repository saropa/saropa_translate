# Finish review: handover follow-up Python changes (bdca0f9f..origin/main)

Scope: `git diff bdca0f9f origin/main -- scripts .saropa-translate docs/contracts`.

## Reviewed, no defect found

- `write/backup.py` `_rel`: drive-letter refusal per part (`C:x`, `a/C:x`, `C:\x`); absolute, `..` and empty still refused.
- `cli/scan.py`: `none_included` / `none_registered` notices; unknown named projects are refused before this branch, so "every project is excluded" is only said when no name was given.
- `cli/run.py`: empty translate step (`done=0,total=0`) on the nothing-to-send path; the held-only dispatch path already sends `total=0` through `run_models` -> `reporter(None)`. Extension reads `total === 0` as `none` (wroteNothing).
- `configcheck/files.py` `detected()` session cache: `detect.kept`/`unlisted` only read the cached list; nested sessions reuse the outer one; `_manifest_notes` runs inside the session.
- `keyscan/dart.py` single-lex `DerivedReads`: `_call_ends` pairs match `_skip_parens` (forward depth scan); `_paren_shape` keeps every token `_paren_object_end` inspects (`?`, `!`, `.`, `?.`, idents, type accessors, call parens); type-form reads stay unconditional; equivalence is pinned by `test_health_speed` against the original `derived_uses`.
- `keyscan/_scanner.py` `source_paths` split: same globbing, shared with `_generated_texts`.
- `projconf` `file_tags` view: matches the adapter's `tags.get(locale, locale)` rule (only explicit spellings exist).

## Fixed

1. `write/backup.py` `safe_name`: `_SAFE.match` with `$` accepted a trailing line break (`run-1\n`). Now `fullmatch`.
2. `configcheck/files.py` `_walk_disk`: `DirEntry.is_symlink()` may raise `OSError` (the old `Path.is_symlink` returned False), ending the whole walk. Now `_is_link` treats it as not a link, like `_is_folder`.
3. `cli/projconf.py` `_file_spellings`: a non-list `resources` or a non-mapping entry raised in the view; an empty file tag was listed as a spelling. All skipped now.

## Tests (focused, by file)

- test_write_atomic 11 OK (added `run-1\n` case)
- test_projconf 36 OK (added `test_file_spellings_skip_malformed_settings`)
- test_health_speed 10 OK, test_cli_scan 15 OK, test_cli_run_locale 4 OK, test_keyscan_safety 15 OK, test_causes 20 OK, test_configcheck_engine 19 OK, test_configcheck_locales 28 OK

## Unverified

- One early `test_projconf` run reported 2 errors; four later runs were clean and the output of the failing run was not captured. Cause unknown.
- `_is_link` OSError path has no test (needs a disk that refuses to describe an entry).
