# `repair-apply.v1`

`translate.py repair <project> --apply --select FILE --json`

Writes the selected repairs through `commit_value`, with a backup. `--select` is required for
`--apply` and holds repair ids (`r-...`) or problem ids, as in [repair.v1](repair.v1.md). The repairs
are worked out again; an id that no longer matches is refused, never applied from the old preview.

Exit code: `0` all written; `1` at least one refused (document printed); `2` unknown project, missing
or unreadable select file, or no backup possible (nothing written, nothing on stdout).

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"repair-apply.v1"` | |
| `written` | list of strings | Repair ids written |
| `refused` | list of `{id, reason_key, reason}` | `id` is the selected id |
| `unreadable` | list of `{locale, resource, file, code, detail, key?}` | Additive (absent from older tools, which failed instead): language files that cannot be read, left out while the other languages are worked on; same rows as run-dry.v1 `unreadable`. The command also sends the `languages_skipped` cause |
| `duplicates_fixed` | list of `{file, locale, collapsed, removed, meta_removed, backup_run}` | Additive, only when non-empty: language files with duplicate texts that the apply fixed first (owner decision: fixed, not skipped), each with its own whole-file backup run for Undo (`restore --run`); the command also sends one `duplicates_fixed` cause per file. Their language is then read and repaired with the rest |
| `backup` | string or null | Absolute path of the backup folder; null when nothing was written |

`reason_key`: `repair.refused.stale`, `repair.refused.not_approved`, `repair.refused.protected`,
`repair.refused.write_refused`, `repair.refused.unknown_id`.

A project without write approval refuses every row with `repair.refused.not_approved`.

## Fixtures

`repair-apply.ok.json`, `.partial.json`, `.refused.json`.
