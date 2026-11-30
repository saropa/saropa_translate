# `import.v1`

`translate.py import_overrides <project> <file> [--dry-run] --json` (alias `import`). Exists today.

The input file: `{"overrides": [{"locale", "key", "from_value" (string or null), "new_value",
"reason"}]}`.

Exit `0` every row imported (or would be); `1` some rows need a person (document printed); `2` usage
or file error (nothing on stdout, except after a part-written run, which prints the document with
`error`).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"import.v1"` | |
| `project` | string | |
| `dry_run` | boolean | |
| `counts` | object | Status to count; only statuses that occur. Statuses: `apply`, `record`, `done`, `orphan`, `drift`, `conflict`, `refused`, `unknown_locale`, `missing_file` |
| `problems` | list | `{status, locale, key, path (string or null), detail}` for every status except `apply`, `record`, `done` |
| `restored` | list of strings | Lines of the run-end check that put old values back |
| `error`, `not_attempted` | string, integer | Only for an interrupted run |

`apply` rows are values to write; `record` rows only record the value's origin; `done` need nothing.

## Fixtures

`import.ok.json`, `import.attention.json`, `import.empty.json`.
