# `progress-view.v1`

`translate.py status progress <name> --json`. Exists today (`hub/progress/view.py`). Read only.
`<name>` is `project.name` of the project check; without it, every project.

Exit `0`; `1` damaged history (nothing on stdout).

| Field | Type |
|---|---|
| `schema` | `"progress-view.v1"` |
| `projects` | list of `{name, locales, points, current}`; a named project without history has `points: []`, `current: {"all": {}}` |
| `unreadable_audits` | integer |

`points[]`, oldest first: `time`, `source` (`audit`, `run`), `locales` (tag to counts), `config`
(`{high, medium, low, ...}`). Counts: `total`, `present`, `missing`, `english_fallback`, `flagged`,
`clean`, `hard`, `soft`, `review` (level to count, or null), `engines` (name to count, or null),
`share` (clean share or null). `clean + flagged + english_fallback + missing == total`.

`current`: tag (plus `all`) to `{coverage, review?, engines?}`, each `{time (null under "all"),
slices: [{id, count, share}]}`. Coverage slice ids, in order: `clean`, `flagged`, `english_fallback`,
`missing`.

## Fixtures

`progress-view.ok.json`, `progress-view.empty.json`, `progress-view.large.json` (24 languages, 20
points).
