# Format JSON language files after a run

Every language run and every Repair apply now checks the project's JSON language files and, with the project setting `format_json` (default on), rewrites differing files in the tool's one JSON layout. The pass is implemented in `hub/write/json_format.py`, with the layout owned solely by `json_io.dumps`.

## Delivered (commit e61bbc75)

- Check: valid UTF-8 and JSON, one top-level object, no text listed twice. A failing file is named with line and reason and is never rewritten.
- Format: key order, BOM and CRLF kept; result must read as the same data; only changed files written; English file and read-only projects skipped; one backup per pass with Undo on the language row (run) or the result line (Repair). Repair preview checks only.
- Setting `format_json` (catalog row C13, switch on Setup > Languages); notice cause `files_checked` across hub, daemon, extension wording and catalog doc.

## Review (code-review, medium)

- Fixed: a lone-surrogate escape parsed but raised `UnicodeEncodeError` when encoded, escaping `clean_up` and Repair. `inspect` now returns a failing verdict.
- Fixed: NaN and Infinity made the same-data comparison fail (NaN != NaN) so the file was refused with a misleading reason. They are now rejected as invalid JSON.
- Hardened afterwards: only a key repeated in the top-level object is the duplicate kind (the case Remove Duplicate Texts fixes, same as `duplicate_keys`, which edits top-level members only and refuses nested repeats). A key repeated inside a value is now a plain failing file ("repeats a key inside a value"), so its notice shows; the same key once in each of two objects passes. The console leaves a repeated-text file to its own cause (counted, not named) so it is said once; `console_lines(name_duplicates=True)` names it where nothing else does.

## Tests

- `test_json_format` (23, includes new case for surrogate and NaN), `test_settings_catalog`, `test_crash`, `test_after_run`, `test_causes`, `test_cli_run_locale`, `test_duplicate_keys`, `test_daemon_runner`: all pass.
- Extension: `duplicates.test.js` (13) and `project.settings.test.js` (34) pass. `inventory.test.js` fails on `engines.data_root` and `engines.clean_logs`, rows added by commits c7717247 and ae59c45f; this commit touches no engines files. Runtime-verified pre-existing: at `e61bbc75^` (temporary worktree, node_modules junctioned, no install) `inventory.test.js` fails on `engines.data_root`. Fixed by 9bd45497, not by this change.
- `scripts/build.py check` passes.

## UI warnings on touched screens

- Translate and Problems `files_checked` notice: each failing file carries Open File; the formatted line carries Undo. No warning without a fix.
