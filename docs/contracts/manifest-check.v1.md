# `manifest-check.v1`

`translate.py manifest <project> --check --json` (Flutter projects). Writes nothing.

Exit `0` current; `1` stale (document printed); `2` usage or file error, for example no `.arb`
files (nothing on stdout).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"manifest-check.v1"` | |
| `stale` | boolean | |
| `locales` | integer | Languages the manifest would list |
| `differences` | list of strings | What differs: `manifest` (none on disk), `schemaVersion`, `templateKeys`, or a language tag. `[]` when current |
| `written` | boolean | Only on a write (`--json` without `--check`): the file was written |
| `backup_run` | string or null | Only on a write: the backup run that undoes it (`restore <project> --run ID --apply`, restore.v1 whole-file runs); null when nothing was written or the Undo record could not be kept |

`manifest <project> --json` (no `--check`) writes when stale, keeps a backup first (no backup, no write: exit 2)
and prints the same document with `written` and `backup_run`, exit 0. `--json` with `--dry-run` is a usage error.

## Fixtures

`manifest-check.current.json`, `manifest-check.stale.json`.
