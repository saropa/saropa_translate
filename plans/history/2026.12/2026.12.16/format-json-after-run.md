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

## Format Files (on-demand pass)

- Command `format_json <project> [--locale TAG] [--check-only] --json` (`hub/cli/format_json.py`, contract `docs/contracts/format-json.v1.md`, row in `translate.py`, README). Same `json_format.check_and_format` pass; formats even with `format_json` off; check always runs; same gates (English file, unlisted files, read-only project, approval via `write_refusal`); one backup, Undo is `restore --run`. Exit 0 also when files fail the check (they are in the document); 1 only for a refused or failed write.
- Screen: Format Files button in Setup > Languages > Translation files (`extension/src/screens/tabs/formatFiles.ts`, `dashboard/js/screens/tabs/languages.js` `formatPart`). Run bar shows progress; the part then shows the verdict (checked, formatted, failing), the next action, each failing file with its reason, line and Open File, Allow Changes when the pass could only check, and the Undo line. No modal, no banner. Not drawn when no translation file is found or changes are not allowed (the density budget of 12 controls in those states; the fix for each is already in the fold: Choose English File, the Allow Changes switch).
- Inventory row `format_json` (languages); control declared in `languages.ts`.
- Warnings on the touched part and their fixes: failing file -> Open File and a sentence to correct it by hand; changes not allowed after a click -> Allow Changes in the part; read-only project -> neutral sentence; failed run -> reason, Open Log, "press Format Files to try again".

## Tests (Format Files)

- `test_json_format` (30), `languages.format.test.js` (7), `inventory` (21), `languages.tab` (41), `languages.density` (20), `languages.legacy` (18), `languages.brands` (24): pass. `scripts/build.py check` passes.
- The extension's `node_modules` was emptied while removing the temporary inventory worktree (a junction pointing at it was followed by `git worktree remove`). Not reinstalled (no install without approval): the extension was type-checked and compiled with the TypeScript of another checkout through a temporary tsconfig in `D:\tmp\tsc_fmt`, and `l10n/bundle.l10n.json` got the 18 new strings by hand in the generator's format (sorted keys). Run `npm ci` in `D:\src\saropa_translate\extension` to restore it, then `node tools/l10n.js --check`.
