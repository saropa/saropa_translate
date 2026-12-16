# `format-json.v1`

`translate.py format_json <project> --json` (check and format) and `... --check-only --json` (check only).

The check and format pass of `hub.write.json_format` started by hand (Setup > Languages > Format Files). The check
always runs: readable UTF-8, valid JSON, one top-level object, no text listed twice, no key repeated inside a value.
A failing file is named and never rewritten. Files that differ from the tool's one JSON layout are rewritten even when
the project's `format_json` setting is off (an explicit click is explicit intent). Never the English file, never a
file the settings do not list, never a read-only project, and only a project whose changes are allowed (else the
check still runs and `refused` says why). One whole-file backup per pass; `restore <project> --run <backup_run> --apply`
undoes it while the files are unchanged since. No model runs.

Exit code: `0` done (also when nothing differed or files failed the check: they are in `invalid`); `1` writing was refused or could not be backed up; `2`
unknown project or unreadable settings.

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"format-json.v1"` | |
| `project` | string | The project's name |
| `check_only` | boolean | `--check-only` was given |
| `checked` | integer | Files read and checked |
| `invalid` | list | `{file, locale, why, line, kind}` per failing file; `kind` is `duplicate` for a text listed twice |
| `formatted` | list | `{file, locale}` per file rewritten |
| `backup_run` | string or null | The run Undo restores; null when nothing was written or the record could not be kept |
| `backup` | string or null | Absolute path of the backup folder |
| `error` | string | Why the pass could not write (no backup, read-only project), else empty |
| `notes` | list of strings | A file skipped (held, changed meanwhile) or an Undo record not kept |
| `refused` | string or null | Why writing was not allowed (changes not allowed for the project) |
