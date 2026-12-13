# Review levels list

`translate.py levels list <project> --format json [--review-rows] [filters]`. Exists today. Read only.
No `schema` field. The extension always passes `--review-rows`: `strings` then holds only the levels
`failed`, `outdated`, `blind_approved`, `native_approved`, `blocked` and rows with `source_changed`
true; `counts` still covers every string passing the filters.

Exit `0`; `1` unreadable (nothing on stdout); `2` usage.

| Field | Type |
|---|---|
| `counts` | every level to its count: `missing`, `failed`, `translated`, `blind_approved`, `native_approved`, `blocked`, `outdated` |
| `strings` | list of `{resource, key, locale, level, recorded (boolean), findings (hard check ids), english, value (string or null), source_changed (true, false, or null = unknown)}` |

With `--made-by` (JSON only; the extension's Review screen) each string also has `engine` and `model`
(strings): who made its current text, read from `provenance/<locale>.jsonl`; `unknown` and `""` when no
record wrote exactly that text.

## `levels remove-broken`

`translate.py levels remove-broken <project> [--apply] [--json] [--backup-root DIR]`. The shared setting "Always
remove broken translations" (`always_remove_broken`, catalog row B62, default off) carried out (contract C12 points
1-2, owner ruling 2026-12-13). Off: reads and writes nothing, exit `0`, `"enabled": false`. On: each stored value
with a hard finding at level `translated` or `failed`, not protected, is removed through `commit_value` (a `fail`
record first when it was not recorded as failed, then `remove_failed` with the bad text kept), all under one action
id starting `always-remove-`. Approved, outdated, blocked and protected values are left (listed in `left`). Writes
only a registered project whose changes are allowed.

`--json`: `{ok, enabled, applied, action_id, found, removed, left, refused, problems}`; `left` and `refused` items are
`{project, resource, key, locale, code, reason, checks}`. Exit `0`; `1` when a project or text was refused; `2` usage.

## `levels removals`

`translate.py levels removals <project> [--repeats] [--format md|csv|json]`. Read only. Every removed text per
language with its count (the rows of project-check.v1 `removals`). JSON: `{repeat_at, removals: [...]}`.
`--repeats` keeps texts removed at least twice.

## Fixtures

`levels-list.ok.json`, `levels-list.empty.json`.
