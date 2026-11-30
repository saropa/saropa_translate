# `variants-dry.v1`

`translate.py variants <project> --dry-run --json [--locale TAG ...]`

Regional English by spelling rules: what would be written. Writes nothing; no model.

Exit `0`; `2` usage or settings error (nothing on stdout).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"variants-dry.v1"` | |
| `project` | string | |
| `locales` | list of tags | Rule-made languages configured; `[]` when the project has none (all counts 0) |
| `writes` | integer | Values that would be written |
| `unchanged`, `same_as_us`, `kept_us` | integer | Already right; same as US English; kept US by settings |
| `changes` | list | `{resource, key, locale, previous (string or null), value}`; first 200 |
| `changes_truncated` | boolean | |
| `would_create` | list | `{resource, locale}` of files that do not exist yet. Their values are not counted in `writes` |
| `stale` | list | `{resource, key, locale}`: holds a value the rules no longer make |
| `errors` | list | `{resource, key, locale, detail}` |

## Fixtures

`variants-dry.ok.json`, `variants-dry.empty.json`.
