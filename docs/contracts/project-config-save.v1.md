# `project-config-save.v1`

`translate.py projconf <folder> save --preview|--apply --json [--backup-root DIR]`

Writes the tool's copy into `<folder>/.saropa-translate/config.yaml`. Needs the project's write
approval.

Exit code: `0` previewed, written, or nothing to write; `1` `--apply` refused (document printed);
`2` usage. A preview exits `0` even when applying would be refused.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"project-config-save.v1"` | |
| `diff` | list of `{field, before, after}` | `field`: `file` (the settings file does not exist yet: `before` `[]`, `after` the path), `locales`, `dnt_terms`, `english_only`, `source`. `before`, `after`: lists of strings (the whole list). `[]` when nothing differs |
| `written` | string or null | Project-relative file written; null for a preview, a refusal, or nothing to write |
| `refused` | list of `{reason_key, reason}` | `projconf.refused.not_approved`, `projconf.refused.protected`, `projconf.refused.unreadable`, `projconf.refused.no_backup` (`--apply` only: no backup could be kept, so nothing was written; adds `detail`). In a preview: why applying would be refused |
| `backup_run` | string or null | Plan 9.8, only when `written`: the whole-file run `restore <project> --run ID --apply --json` undoes. It puts back the settings file (removes it when the save created it), the tool's copy the save removed, and the level history when the save marked texts `outdated`; null when the Undo record could not be written (stderr says why) |
| `outdated` | integer | WS27, only when an applied save changed a language's base (while active) or set `written_in` to another variety than the base: bare texts marked outdated (`outdate_variety`, text unchanged) in the same step. Absent otherwise. `diff` also lists `varieties` (`lang.setting: value` lines) and `variety_fallback` (`resource: value`) |

## Fixtures

`project-config-save.preview.json`, `.written.json`, `.refused.json`, `.empty.json`.
