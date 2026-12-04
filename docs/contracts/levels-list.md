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

## Fixtures

`levels-list.ok.json`, `levels-list.empty.json`.
