# `catalog-check.v1`

`translate.py catalog_check <project> --format json [other catalog_check options]`

The same run and exit codes as the text form: `0` pass; `1` new broken text, repeated keys, or (when
asked) missing or extra keys (document printed); `2` cannot judge (nothing on stdout).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"catalog-check.v1"` | |
| `project` | string | |
| `ok` | boolean | True exactly when the exit code is 0 |
| `staged` | boolean | `--staged` was given |
| `checked` | integer | Language files checked (0 with `--staged` when nothing relevant is staged) |
| `baseline` | object | `exists` (boolean), `entries` (integer, known problems on file) |
| `action` | object or null | `{type: "init"\|"shrink", count}` with `--init-baseline` or `--shrink-baseline`. `init` adds `backup_run`: the whole-file run Undo restores (`restore <project> --run ID --apply` removes the new list, refused once it changed); null when the record could not be kept. `--backup-root DIR` sets where that backup goes |
| `counts` | object | `failing`, `missing`, `orphans`, `repeated` |
| `failing` | list | `{resource, key, locale, check_id, detail, file, line}` |
| `missing` | list | `{resource, key, locale, file, line}`; `[]` unless `--fail-on-missing`; `line` is always null (the key is not in the file) |
| `orphans` | list | `{resource, key, locale, file, line}`; `[]` unless `--fail-on-orphans` |
| `repeated` | list | `{key, paths, same_text, file, line}`; `file` is the last of `paths` (the file the text line names) |

`file` is the project-relative file of the item (`resource`, the language file, for `failing`,
`missing` and `orphans`) and `line` the key's 1-based line in the bytes the gate judged (the git
index with `--staged`), located by the adapter that read the file, as in
[project-check.v1 Key lines](project-check.v1.md#key-lines); null when unknown. A reader must accept
items without these fields (older tool versions).

## Fixtures

`catalog-check.ok.json`, `.failed.json`, `.init.json`, `.nothing-staged.json`.
