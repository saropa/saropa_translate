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
| `catalog` | `{groups, rows}`: every setting a person can change, from `hub/settings/catalog.py` (added for the settings UI plan, step 1; additive) |
| `effective` | `{<row id>: {value, source}}` for each tool-side shared row (`B1`-`B59`); `source` is `saved` or `default` (additive) |

`catalog.groups[]`, in screen order: `{id, place, developer, label, about}`. `place` is `settings`,
`settings_developer`, `engines`, `audit_overview`, `audit_problems` or `run_translate`. `label` and
`about` (the (i) explanation, a short narrative paragraph) are in the tool's message language.

`catalog.rows[]`, in plan order (`A1`..`H1`): `{id, store, path, group, control, choices, joint, developer,
default, default_from, label, about, read_only, read_only_reason, confirm}`.

| Field | Meaning |
|---|---|
| `store` | `vscode`, `shared_top`, `shared`, `models`, `project_tool`, `project_file`, `projects`, `keys`, `environment`, `extension` |
| `path` | where the value lives in its store (dotted JSON path, VS Code setting name, or variable name) |
| `control` | `toggle`, `pick`, `segments`, `checklist`, `list`, `time`, `days`, `folder`, `button`, `readonly` |
| `choices` | fixed values a `pick` or `segments` offers; `null` means "No limit" or "Not set"; `[]` when free |
| `joint` | rows edited by one control share this name (`overnight`, `auto_pause`, `job_alerts`...) or null |
| `developer` | shown only in the developer view (true also for every row of a developer group) |
| `default`, `default_from` | the value the code applies when nothing is saved, and the code or file that sets it |
| `read_only`, `read_only_reason` | true with the reason text when the row is shown but not changed on screen |
| `confirm` | the inline confirm sentence for a change that widens what the tool may do, or null |

`effective`: a value not saved, or saved as null, reports the row default with `source: "default"`,
because the code applies that default (6 GPU-hours per night, 3 failed tries). VS Code, project,
environment and extension rows are not in `effective`; the extension and `projects[]` give those.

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
