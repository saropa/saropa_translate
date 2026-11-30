# This PC

Exists today (`commands/cmd_pc_profile.py`, `hub/pc_profile/`). No `schema` field.

## `translate.py pc_profile --json` (add `--write` to save)

Exit `0`; `1` when a gap of severity `error` exists (document printed).

| Field | Type |
|---|---|
| `profile` | object |
| `gaps` | list of `{gap_id, severity (error, warning, info), evidence, detail, fix}` (English text) |
| `schema_problems` | list of strings |
| `stale_fields` | list of `section.field` names that are true only at measuring time |
| `saved_to` | string or null |

`profile`: `profile_version` (1), `created`, `platform_name` (`windows`, `macos`, `other`), and the
sections `system`, `gpu`, `ram`, `python`, `ollama`, `ollama_settings`, `model_store`,
`environment`, `disk`, `tools`. Every section has `measured` and `source`, and `error` instead of its
data when its probe failed. Fields a screen shows:

| Section | Fields |
|---|---|
| `system` | `os`, `platform`, `cpu`, `logical_processors`, `arch` |
| `gpu` | `devices`: `{name, driver_version, vram_total_mib, vram_free_mib}`; `note` when none |
| `ram` | `visible_total_bytes`, `available_bytes`, `installed_total_bytes`, `unified_memory` |
| `python` | `executable`, `version` |
| `ollama` | `installed`, `version`, `install_dir`, `executable` |
| `model_store` | `active_path`, `stores`: `{path, active, exists, blob_count, blob_bytes, holds_program, in_project, models: [{name, size_bytes, ...}]}` (a non-active folder inside a source project that holds no `blobs`/`manifests` is not listed) |
| `disk` | `volumes`: `{role, path, free_bytes, total_bytes}` |

Other fields exist; readers ignore them.

## `translate.py pc_profile --live --json`

`{"live": {"vram": [reading], "ram": reading}}`; a reading is `{kind, target, free, total (bytes or
null), measured, source, error (string or null)}`. Exit `1` when any reading has an error.

## Fixtures

`pc-profile.ok.json`, `pc-profile.gaps.json`, `pc-profile.live.json`.
