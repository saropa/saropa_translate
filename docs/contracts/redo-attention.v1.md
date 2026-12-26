# `redo-attention.v1`

`translate.py redo attention <project> --format json`. Exists today (`hub/cli/redo.py`). Read only.

Exit `0`; `1` unreadable files, old records or journal; `2` unknown project (nothing on stdout).

| Field | Type |
|---|---|
| `schema` | `"redo-attention.v1"` |
| `project` | string |
| `total` | integer |
| `counts` | `{reasons: {every reason: count}, locales: {tag: count}}` |
| `qwen_version_note` | string |
| `items` | list |

Reasons: `problem`, `english_changed`, `qwen`, `nllb`, `google`, `english`, `redone`. One item can have
several.

`items[]`: `resource`, `key`, `locale`, `level` (`missing`, `failed`, `translated`, `blind_approved`,
`native_approved`, `blocked`, `outdated`), `english`, `value` (string or null), `source` (`hub`,
`old_cache`, `none`), `engine` (`qwen`, `nllb`, `google`, `english`, `manual`, `rule`, `hub`,
`unknown`), `model` (`""` when not recorded), `notes` (`qwen_version_unknown`, `cache_differs`),
`cache_folder` (absolute or null), `findings` (hard check ids on the value, sorted; may be empty), `reasons`, `entry` (redo number, or null), `old_value` (string or
null; set with `redone`).

## Fixtures

`redo-attention.ok.json`, `redo-attention.empty.json`, `redo-attention.large.json` (300 rows).
