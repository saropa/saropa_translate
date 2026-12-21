# `bench-report.v1`

`translate.py bench_report --in RUN_FOLDER [--judgments CSV] [--out FILE] [--default ID] --json`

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
| `num_ctx` | integer or null | The window the run asked every model for (`run_meta.num_ctx`). A model's own `num_ctx` below can be larger |
| `ratings` | object or null | Rating n/10 per model and language and the paired comparison with the default: [bench-rating.v1.md](bench-rating.v1.md). Null when the run has no full-set system. Added after the first screens; readers ignore fields they do not know |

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
| `num_ctx`, `context_length` | integer or null | The window this model ran at and the window the engine reported, from its load record (`loads.jsonl`): a model with a larger floor ran at that, not at the run's `num_ctx`. Null when the run did not record it (the screen says "unknown") |
| `repaired` | integer | Final answers whose spaces or line breaks the automatic fix restored before checking |
| `gate_pass` | boolean or null | `true` pass, `false` fail, null incomplete |
| `verdict` | `pass`, `fail`, `incomplete` | |
| `reasons` | list of strings | Why not `pass` (English, for the expander) |

`gate_pass`, `verdict` and `reasons` hold the absolute plan 5.7 figures. The screens (Setup > Models, Compare Models) now
read the gate the owner ruled, `ratings.models[].verdict` (paired comparison with the default), with its `verdict_text` and
`next_action`; the plan 5.7 figures are drawn in a closed reference section only. `num_ctx`, `context_length` and `repaired`
were added after the first screens; readers ignore fields they do not know.

## Fixtures

`bench-report.ok.json` (judged and unjudged models), `bench-report.empty.json`, `bench-report.rated.json` (a report that carries the `ratings` block of `bench-rating.v1`).
