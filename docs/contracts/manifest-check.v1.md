# `manifest-check.v1`

`translate.py manifest <project> --check --json` (any project; `applies` says whether it has a text list). Writes nothing.

Exit `0` current; `1` stale (document printed); `2` usage or file error, for example no `.arb`
files (nothing on stdout).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"manifest-check.v1"` | |
| `applies` | boolean | Only when `false`: the project has no Flutter text (no `l10n.yaml`, no `app_*.arb`, no English file, none named), so there is no list. Exit 0; a write writes nothing |
| `missing_template` | string | Only with `--check`, exit 2: the English file the list needs and the project lacks (project-relative) |
| `stale` | boolean | |
| `locales` | integer | Languages the manifest would list |
| `differences` | list of strings | What differs: `manifest` (none on disk), `schemaVersion`, `templateKeys`, or a language tag. `[]` when current |
| `written` | boolean | Only on a write (`--json` without `--check`): the file was written |
| `backup_run` | string or null | Only on a write: the backup run that undoes it (`restore <project> --run ID --apply`, restore.v1 whole-file runs); null when nothing was written or the Undo record could not be kept |

`manifest <project> --json` (no `--check`) writes when stale, keeps a backup first (no backup, no write: exit 2)
and prints the same document with `written` and `backup_run`, exit 0. `--json` with `--dry-run` is a usage error.

## Fixtures

`manifest-check.current.json`, `manifest-check.stale.json`.
