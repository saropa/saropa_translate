# `bad-translations.v1`

`translate.py bad_translations --check|--purge --project PATH --json`

Saved machine translations of the old tool that fail the checks. `--check` writes nothing; `--purge`
removes them from the saved translations (not from the project's translation files).

Exit `0` (also when `--check` finds some); `2` usage or unreadable (nothing on stdout).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"bad-translations.v1"` | |
| `project` | string | |
| `checked` | integer | Saved translations looked at |
| `found` | integer | Bad ones |
| `purged` | integer | Removed (0 with `--check`) |
| `bad` | list | `{locale, english, value, reason}`; first 200 |
| `bad_truncated` | boolean | |

## Fixtures

`bad-translations.ok.json`, `bad-translations.empty.json`.
