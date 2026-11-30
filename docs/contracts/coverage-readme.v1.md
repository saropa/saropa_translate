# `coverage-readme.v1`

`translate.py coverage_report --readme --project PATH [--preview] --json`

The progress table in the project's README. `--preview` writes nothing.

Exit `0`; `1` refused (document printed); `2` usage or unreadable.

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"coverage-readme.v1"` | |
| `project` | string | |
| `file` | string or null | Project-relative README; null when there is none |
| `changed` | boolean | The table differs from what the file holds |
| `before` | string or null | The table block now; null when the file has no table yet |
| `after` | string or null | The table block after; null when refused for lack of a README |
| `written` | boolean | |
| `refused` | list of `{reason_key, reason}` | `coverage.refused.no_readme`, `coverage.refused.not_approved`, `coverage.refused.protected` |

The `coverage.*` reason keys are added to the hub catalog by the package that builds this.

## Fixtures

`coverage-readme.preview.json`, `coverage-readme.refused.json`.
