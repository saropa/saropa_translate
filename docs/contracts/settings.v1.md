# `settings.v1` and settings history

## `translate.py settings show --json`

The view the command already prints (contract C15, `hub/settings/store.py`); `--json` is accepted and
changes nothing. Read only. Exit `0`; `1` a damaged settings file (nothing on stdout).

| Field | Type |
|---|---|
| `schema` | `"settings.v1"` |
| `ui_locale` | string or null |
| `shared` | object, every section below |
| `projects` | list of `{name, editable, editable_reason, copy_editable, active, run_locales, settings, config_findings}` (`copy_editable`, `active`, `run_locales` added by settings UI plan step 8) |
| `keys` | list of `{engine_id, status}` (`present`, `absent`); never a key |
| `source` | `{shared, projects, keys}` (descriptive strings; `keys` is `"key store not available"` off Windows) |
| `catalog` | `{groups, rows}`: every setting a person can change, from `hub/settings/catalog.py` (added for the settings UI plan, step 1; additive) |
| `effective` | `{<row id>: {value, source}}` for each tool-side shared row (`B1`-`B59`); `source` is `saved`, `default` or `environment` (additive) |
| `overrides` | list of `{id, name, value, hidden, settings, beats, level, fix}`: each PC environment variable of the catalog that is set (settings UI plan step 2; additive) |
| `pause_preset` | `"sooner"`, `"recommended"` or `"later"` when the nine saved busy thresholds (`shared.daemon.auto_pause`, rows B19-B27) equal that preset of `daemon/admission.py`, else null (set one by one). UI plan 9.7; additive |

`catalog.groups[]`, in screen order: `{id, place, developer, label, about}`. `place` is `settings`,
`settings_developer`, `engines`, `audit_overview`, `audit_problems` or `run_translate`. `label` and
`about` (the (i) explanation, a short narrative paragraph) are in the tool's message language.

`catalog.rows[]`, in plan order (`A1`..`H1`): `{id, store, path, group, control, choices, joint, developer,
default, default_from, label, about, read_only, read_only_reason, confirm, set_scope, set_path}`.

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
| `set_scope`, `set_path` | how `settings set` reaches the row: scope kind `shared` or `project` and the dotted request path (`shared.languages`, `ui_locale`, `settings.tm.share`); both null for rows another writer owns (step 3) |

`effective`: a value not saved, or saved as null, reports the row default with `source: "default"`,
because the code applies that default (6 GPU-hours per night, 3 failed tries). VS Code, project,
environment and extension rows are not in `effective`; the extension and `projects[]` give those. When
a set environment variable is used instead of a row (`overrides[].beats`, today `SAROPA_QWEN_MODEL` for
`B3` and `B4`), that row reads `{value, source: "environment", variable, screen}`: the variable's value,
its name, and under `screen` the `{value, source}` the screen's own choice would have.

`overrides[]`, in catalog order (`G1`..`G28`; per-service key variables sorted by name):

| Field | Meaning |
|---|---|
| `id`, `name` | the catalog row (`G6`) and the variable as set (`SAROPA_QWEN_MODEL`) |
| `value`, `hidden` | the value, or null with `hidden: true` for a key variable, a secret-like name or an address with a password; key values never leave the tool |
| `settings` | catalog row ids the variable concerns (the choice it replaces or feeds) |
| `beats` | true when the variable is used instead of those settings |
| `level` | `attention` (yellow: replaces a screen choice or is risky) or `ok` |
| `fix` | for `attention`, the plain sentence to copy ("Remove ... from this PC's environment variables ..."); else null |

Blank variables count as unset. The owner go-ahead is not a setting and is never listed.

## `translate.py settings set <scope> <path> <value> [--reason text] [--yes]`

Changes only what the catalog allows (settings UI plan step 3, `hub/settings/allowlist.py`): a path that
is a changeable row's `set_path`, a path inside one (one language of a per-language map), or a parent
whose every row is changeable (an object of those rows, or null to reset them). Read-only rows (benchmark
results, the engine address) and unknown paths
are refused with exit `1` before any file is read. A new value for a row with a `confirm` sentence that
is not null and not the row default needs a yes: the screen's confirm click (`SAROPA_TRANSLATE_CLICK`),
`--yes`, or `yes` typed at a console; an agent session is always refused. The extension's `cleanValue`
reads the same `set_path` list from `settings show`.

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
| `protected_folders` | list of full folder paths the tool must never change (ruling O-S5; saropa_lints is protected in code and never listed) | `[]` |

Ruling O-S2 (plan step 8): `settings.locales`, `settings.glossary`, `settings.do_not_translate` and
`settings.parity_exceptions` of a project are the tool's copies of its settings file. They are written
only while the project is not approved (`copy_editable: true`); for an approved project they are
refused (`invalid`), because the project's own file is their home (`projconf change`). Every other
project section still needs the approval and otherwise returns a change set.

`projects[].settings`: `locales`, `glossary`, `do_not_translate`, `parity_exceptions`,
`allow_cloud_engines` (boolean), `tm` (`{share, locales}`). `editable_reason` is null or
`"migration not approved"`. `config_findings`: `{rule_id, severity, detail}` (plus fields a rule adds).

## `translate.py settings pause-preset sooner|recommended|later [--reason text]`

UI plan 9.7. Writes the nine "Pause when the PC is busy" thresholds of one preset (`daemon.admission.preset`)
in one change at `shared.daemon.auto_pause`; the other keys saved there (the daily cap, the battery rule)
are kept. The same catalog gate and history record as `set`; exit 0 saved or already so, 1 refused.

Writers (`set`, `pause-preset`, `projects` changes, `projconf change` and `save`) take one lock per tool
data folder (no file in it), from reading a file to writing it back. When another writer keeps it for 10
seconds, the command writes nothing, says so and fails. Numbers must be finite.

## `translate.py settings history --json`

A list, oldest first, of `{when, who, scope, path, old, new, reason}`: `who` is a role (`cli`,
`extension`, `dashboard`), `scope` `"shared"` or `"project:<name>"`, `path` dotted
(`shared.languages`), `old` and `new` any JSON, `reason` text (may be `""`). `[]` when none.

## Fixtures

`settings.ok.json`, `settings.empty.json`, `settings-history.ok.json`, `settings-history.empty.json`.
