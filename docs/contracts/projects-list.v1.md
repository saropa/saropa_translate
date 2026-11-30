# `projects-list.v1`

`translate.py projects list --json` (developer screens only). Read only.

Exit `0`; `1` damaged registry (nothing on stdout).

| Field | Type |
|---|---|
| `schema` | `"projects-list.v1"` |
| `projects` | list, registry order: `name`, `path` (absolute), `active`, `migration_approved` (booleans), `locales` (list; `[]` means all) |

## Fixtures

`projects-list.ok.json`, `projects-list.empty.json`.
