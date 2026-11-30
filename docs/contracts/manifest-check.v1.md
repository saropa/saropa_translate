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

## Fixtures

`manifest-check.current.json`, `manifest-check.stale.json`.
