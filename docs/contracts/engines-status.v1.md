# `engines-status.v1`

The command is built: `docs/CLI_REFERENCE.md` is its output and wins wherever the two differ. The table
and fixtures below are the screen-side shape that `engines.ts` has to produce from it.

`translate.py engines status --format json`

Read only and offline: starts nothing, downloads nothing, runs no model. The command belongs to the
engine upgrade package (plan `plans/history/2026.12/2026.12.13/engine_upgrade.md`, step B3). This is the shape the screens code
against; if the command differs, only `extension/src/checks/kinds/engines.ts` adapts it.

Exit code: `0` (an engine that is absent or stopped is a normal result); `2` usage.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"engines-status.v1"` | |
| `ollama` | object | `installed` (boolean), `running` (boolean), `version` (string or null) |
| `gpu` | object | `vram_gb` (number or null) |
| `default` | object | See below |
| `models` | list | One per model tag |
| `list_date` | date or null | Date of the model list shipped with the tool |
| `list_age_days` | integer or null | |
| `online` | object or null | Null when not looked up. `checked_at`, `ok`, `line` (one sentence), `newer`: list of `{tag, size_gb, kind}` with kind `new_build`, `new_model` |
| `redo_count` | integer or null | Texts made by an older model |
| `locale_models` | object | Language code (lowercase) to model tag for each language that has its own model; `{}` when none. A language not listed uses `default`. Setup > Languages shows it beside each language's model pick |
| `signin` | object | What starts Ollama when this user signs in: `state` (`off`, `on`, `on_stale`, `on_disabled`, `on_and_other`, `other`, `other_disabled`, `no_program`, `no_launcher`, `too_long`, `unsupported`, `unreadable`), `command` (the sign-in entry's command line, string or null), `runs` (the command it starts, string or null), `others` (list of `name`, `scope`, `kind` of `run`, `folder`, `task` or `service`, `enabled`), `unreadable` (list of `tasks`, `services`), `actions` (list of `on`, `off`), `last` (null without this tool's entry or before its first run; else `time`, `result` of `checking`, `answered`, `no_answer`, `start_failed`, `unfinished` or `damaged`, `already`, `wait_s`, `detail`) |

`default`: `model` (tag or null), `state` (`current`, `old`, `not_installed`, `too_big`),
`replaced_by` (tag or null), `evidence`: list of `{model, metric, value, sample, date, judge}` where
`metric` is `good_rate`, `wrong_rate` or `broken_rate` and `value` is 0 to 1.

`models[]`:

| Field | Type |
|---|---|
| `tag` | string (the engine's model tag) |
| `name` | string (shown instead of the tag) |
| `size_gb` | number or null |
| `installed` | boolean |
| `fits` | boolean or null |
| `vram_need_gb` | number or null |
| `need_source` | `measured`, `estimate` or null |
| `license` | string or null |
| `quality` | object or null (null = not tested): `broken_rate`, `good_rate`, `wrong_rate` (each 0 to 1 or null), `sample`, `date` |
| `in_use` | list of strings: `"default"` and/or language tags that use it; `[]` when unused |
| `state` | `current` (usable, nothing newer replaces it), `old`, `not_installed`, `too_big` |

## Fixtures

`engines-status.current.json`, `.old.json`, `.not-installed.json` (no engine), `.stopped.json`,
`.large.json` (many models, one too big, online result).
