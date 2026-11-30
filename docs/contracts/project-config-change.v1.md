# `project-config-change.v1`

`translate.py projconf <folder> change --op OP --value V --json`

Changes the copy held in the tool's data folder. The project is not written.

| `OP` | `V` |
|---|---|
| `add-locale`, `remove-locale` | language tag (from `available`) |
| `add-dnt`, `remove-dnt` | a word kept in English |
| `add-english-only`, `remove-english-only` | a key or key pattern that stays English |
| `set-source` | a project-relative English file (one of `detected.candidates`, or any translation file) |
| `add-resource` | a manifest file from `detected.unlisted`; it is added with every language of the settings |

Exit code: `0` changed or already so; `1` refused (document printed); `2` usage.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"project-config-change.v1"` | |
| `applied` | boolean | The copy changed (false when already so, or refused) |
| `op`, `value` | string | As asked |
| `refused` | list of `{reason_key, reason}` | `projconf.refused.invalid_value`, `projconf.refused.unreadable`; `[]` when not refused |
| `view` | object | The [project-config.v1](project-config.v1.md) view after the call |

## Fixtures

`project-config-change.ok.json`, `.refused.json`.
