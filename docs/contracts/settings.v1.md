# `settings.v1` and settings history

## `translate.py settings show --json`

The view the command already prints (contract C15, `hub/settings/store.py`); `--json` is accepted and
changes nothing. Read only. Exit `0`; `1` a damaged settings file (nothing on stdout).

| Field | Type |
|---|---|
| `schema` | `"settings.v1"` |
| `ui_locale` | string or null |
| `shared` | object, every section below |
| `projects` | list of `{name, editable, editable_reason, settings, config_findings}` |
| `keys` | list of `{engine_id, status}` (`present`, `absent`); never a key |
| `source` | `{shared, projects, keys}` (descriptive strings; `keys` is `"key store not available"` off Windows) |

`shared` sections and their empty values:

| Section | Shape | Empty |
|---|---|---|
| `languages` | list of tags | `["fr"]` |
| `model_selection` | `{model, version, use?, territory?, ...}` | `{}` |
| `glossary` | list of `{term, translations?: {tag: text}, note?}` | `[]` |
| `do_not_translate` | list of strings | `[]` |
| `schedule` | `{overnight?: {start?, stop_by?, days?}, max_gpu_hours_per_night?}`; times `HH:MM`, days `mon`..`sun` | `{}` |
| `limits` | `{max_strings?, max_hours?, max_validation_failures?}`, each positive or null | `{}` |
| `storage` | `{models?, cache?, tm?}`, each a folder or null | `{}` |
| `daemon` | background helper settings | `{}` |
| `engine` | engine settings | `{}` |
| `tm` | `{database, export_repo}`, strings or null | `{"database": null, "export_repo": null}` |

`projects[].settings`: `locales`, `glossary`, `do_not_translate`, `parity_exceptions`,
`allow_cloud_engines` (boolean), `tm` (`{share, locales}`). `editable_reason` is null or
`"migration not approved"`. `config_findings`: `{rule_id, severity, detail}` (plus fields a rule adds).

## `translate.py settings history --json`

A list, oldest first, of `{when, who, scope, path, old, new, reason}`: `who` is a role (`cli`,
`extension`, `dashboard`), `scope` `"shared"` or `"project:<name>"`, `path` dotted
(`shared.languages`), `old` and `new` any JSON, `reason` text (may be `""`). `[]` when none.

## Fixtures

`settings.ok.json`, `settings.empty.json`, `settings-history.ok.json`, `settings-history.empty.json`.
