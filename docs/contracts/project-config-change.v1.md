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
| `set-language-name` | `TAG=Name` (a listed language, a name on one line of at most 60 characters); `TAG=` removes it |
| `set-register` | `TAG=formal` or `TAG=informal` (a listed language); `TAG=` is Not set. Rules written by hand stay |
| `english-variants` | `enable`, `disable`, or `add-keep:`, `remove-keep:`, `add-phrase:`, `remove-phrase:` then the pattern or phrase; or `add-keep-many:` / `add-phrase-many:` then a list (one per line, else comma separated; deduplicated), or `-` to read the list from standard input (thousands of entries, one call) |
| `add-parity-exception` | JSON `{"key", "reason", "resource"?, "locales"?}`; the reason is required and the tool writes `approved_on` (today) |
| `add-identical-allowed` | JSON `{"key", "resource"?, "locales"?}` |
| `add-glossary` | JSON `{"term", "translations"?: {tag: text}, "note"?}`; an existing term merges its translations |

The last six were added for the settings UI plan step 8. Save to Project writes them with the rest.

Exit code: `0` changed or already so; `1` refused (document printed); `2` usage.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"project-config-change.v1"` | |
| `applied` | boolean | The copy changed (false when already so, or refused) |
| `op`, `value` | string | As asked |
| `refused` | list of `{reason_key, reason}` | `projconf.refused.invalid_value`, `projconf.refused.unreadable`; `[]` when not refused |
| `counts` | `{added, already, skipped}` | Only for the `-many` actions: entries added, entries already listed (or repeated in the list), entries not kept (too long or control characters). Absent for every other op; `value` is echoed as given (`add-keep-many:-`, not the list) |
| `needs_save` | boolean | `add-resource` only: true when the project has a saved settings file and the added file is in the copy but not in that file, so Save to Project is still needed. false for every other op |
| `view` | object | The [project-config.v1](project-config.v1.md) view after the call |

## Fixtures

`project-config-change.ok.json`, `.refused.json`.
