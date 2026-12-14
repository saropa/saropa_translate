# `variants-dry.v1`

`translate.py variants <project> --dry-run --json [--locale TAG ...] [--language LANG ...] [--adopt-unknown] [--remake-adapted] [--adapt]`

Regional English by spelling rules, and (WS27) regional varieties of other languages made from their base: what would be written. Writes nothing; no model, also with `--adapt` (it only counts).

Exit `0`; `2` usage or settings error (nothing on stdout).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"variants-dry.v1"` | |
| `project` | string | |
| `locales` | list of tags | Rule-made languages configured; `[]` when the project has none (all counts 0) |
| `writes` | integer | Values that would be written |
| `unchanged`, `same_as_us`, `kept_us` | integer | Already right; same as US English; kept US by settings |
| `changes` | list | `{resource, key, locale, previous (string or null), value}`; first 200 |
| `changes_truncated` | boolean | |
| `would_create` | list | `{resource, locale}` of files that do not exist yet. Their values are not counted in `writes` |
| `stale` | list | `{resource, key, locale}`: holds a value the rules no longer make |
| `errors` | list | `{resource, key, locale, detail}` |
| `varieties` | object | WS27 (additive): the region varieties of languages whose settings have an explicit `varieties.<lang>.base`. Empty lists and `{}` when none |
| `found_on_disk` | list | Additive: `{locale, source, folder, covered}` per (rule-made English locale, folder) pair whose file exists in the project and is not read by a settings resource: the same locale in two folders is two rows. A locale that is not in the settings' `locales` is listed for every folder; a locale already in `locales` is listed only for a folder no resource reads (a second folder of it). `covered` is true when a settings resource already reads that set (adding the language is enough), false when no resource covers the folder. `[]` when none, or when regional English is turned off |

`varieties`:

| Field | Type | Meaning |
|---|---|---|
| `locales` | list | Per derived region tag: `{locale, language, base, adapt, writes, copies, removals, revalidations, outdate_base, unchanged, same_as_base, waiting_for_base, outdated, outdated_adapted, outdated_human, adapt_candidates, engine_values, unknown_origin, adapted_kept, human_kept, stale}`. `waiting_for_base` is `{cause: count}` with causes `base_not_translated`, `written_in_unset`, `variety_unknown`, `base_protected_old`, `base_old_variety` (only causes that occur). `outdated`: kept adapted or human texts that are, or this run marks, outdated. `outdated_adapted` and `outdated_human` split it by who made the text (task 12: each has its own fix). `adapt_candidates`: texts a real `--adapt` run would send to the model |
| `script_locales` | list | Per script variety (zh-TW, zh-HK): `{locale, post_edits, revalidations, rules_changed}` |
| `resources` | list | `{resource, locale, fallback}`: `fallback` `full` or `base` of that resource (a resource setting) |
| `languages` | object | Per language: `{base, adapt, written_in: {value, configured, result, source, name, evidence}}`; `result` `match`, `other:<tag>`, `mixed` or `none`; `value` null when the user must say |
| `rules_changed` | list | `{resource, key, locale}`: script-variety texts made with a vocabulary rule that has since changed (fix: Translate Again) |
| `would_create`, `errors` | list | As above, for the region files |

## Fixtures

`variants-dry.ok.json`, `variants-dry.empty.json`.
