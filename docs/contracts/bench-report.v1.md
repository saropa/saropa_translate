# `bench-report.v1`

`translate.py bench_report --in RUN_FOLDER [--judgments CSV] [--out FILE] --json`

Offline. With `--json` and no `--out`, nothing is written (the automatic check uses this). With
`--out`, the Markdown and `quality.v1.json` are written as before.

Exit `0`; `2` the run folder cannot be read (nothing on stdout).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"bench-report.v1"` | |
| `report`, `quality` | string or null | Absolute paths written; null without `--out` |
| `date` | date or null | Day the run started |
| `size` | string or null | `small` or `full` |
| `set` | string | Test set file name |
| `languages` | list of tags | |
| `models` | list | One per candidate's full-set system; `[]` when the run has none |

`models[]`:

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Benchmark candidate (`A`, `B`) |
| `model_id`, `tag`, `mode` | string | |
| `broken_rate` | number 0 to 1, or null | Texts still failing a hard check after the retry |
| `good_rate`, `wrong_rate` | number or null | From blind judgments; null = not judged |
| `sample` | integer | Texts measured |
| `judged` | integer | Texts judged (0 = none) |
| `date` | date or null | |
| `gate_pass` | boolean or null | `true` pass, `false` fail, null incomplete |
| `verdict` | `pass`, `fail`, `incomplete` | |
| `reasons` | list of strings | Why not `pass` (English, for the expander) |

## Fixtures

`bench-report.ok.json` (judged and unjudged models), `bench-report.empty.json`.
