# `catalog-check.v1`

`translate.py catalog_check <project> --format json [other catalog_check options]`

The same run and exit codes as the text form: `0` pass; `1` new broken text, repeated keys, critical
project settings notes, or (when asked) missing or extra keys (document printed); `2` cannot judge
(nothing on stdout; also when a critical settings rule could not run).

Text form: one line per item, `path:line: error: <text>` (`path: error: <text>` when the line is
null), so terminals, editors and logs link it; `<text>` is the line older versions printed, unchanged.
`error` marks what fails the check; `warning` is kept for lines that only print.

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"catalog-check.v1"` | |
| `project` | string | |
| `ok` | boolean | True exactly when the exit code is 0 |
| `staged` | boolean | `--staged` was given; then `failing` holds only texts whose value or English differs from the last commit (every text with `--fail-on any`) |
| `checked` | integer | Language files checked (0 with `--staged` when nothing relevant is staged) |
| `baseline` | object | `exists` (boolean), `entries` (integer, known problems on file) |
| `action` | object or null | `{type: "init"\|"shrink", count}` with `--init-baseline` or `--shrink-baseline`. `init` adds `backup_run`: the whole-file run Undo restores (`restore <project> --run ID --apply` removes the new list, refused once it changed); null when the record could not be kept. `--backup-root DIR` sets where that backup goes |
| `counts` | object | `failing`, `missing`, `orphans`, `repeated`, `settings` (absent from older tool versions: read as 0) |
| `failing` | list | `{resource, key, locale, check_id, detail, file, line}` |
| `missing` | list | `{resource, key, locale, file, line}`; `[]` unless `--fail-on-missing`; `line` is always null (the key is not in the file) |
| `orphans` | list | `{resource, key, locale, file, line}`; `[]` unless `--fail-on-orphans` |
| `repeated` | list | `{key, paths, same_text, file, line}`; `file` is the last of `paths` (the file the text line names) |
| `settings` | list | `{rule_id, severity, detail, file, line}`: critical project settings notes. Only the rules of severity `critical` run. With `--staged` a note is listed only when its `file` is staged (a commit is stopped for what it touches); without it (the publish check) every critical note is listed. High and lower notes are never listed. `file` and `line` come from the same evidence parser as project-check.v1 `settings_notes`. Empty for the tool's own repository, which the settings check skips |

`file` is the project-relative file of the item (`resource`, the language file, for `failing`,
`missing` and `orphans`) and `line` the key's 1-based line in the bytes the gate judged (the git
index with `--staged`), located by the adapter that read the file, as in
[project-check.v1 Key lines](project-check.v1.md#key-lines); null when unknown. A reader must accept
items without these fields (older tool versions).

## Fixtures

`catalog-check.ok.json`, `.failed.json`, `.init.json`, `.nothing-staged.json`.
