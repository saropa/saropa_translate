# `run-dry.v1`

`translate.py run <project> --dry-run --json`. Exists today. Contacts nothing.

Exit `0`; `2` cannot plan, for example a source that does not parse (nothing on stdout, one line on stderr). A locale with no model chosen does not stop the plan: its strings are listed with `model: null` and the locale is named in `no_model`.

| Field | Type |
|---|---|
| `schema` | `"run-dry.v1"` |
| `project` | string |
| `estimate` | `{strings, locales: {tag: {strings, prompt_tokens, output_tokens, model}}, skipped: {reason: count}}`; counts only strings that have a model |
| `requests` | list of `{resource, key, locale, level, model, adapter, mode, kind_modes, structured, num_ctx, est_prompt_tokens}`; no prompt text. A string of a `no_model` locale has only `{resource, key, locale, level, model: null}` |
| `would_create` | list of `{path, locale}`: locale files that do not exist yet; a real run creates each one with its first translation that passes every check |
| `no_model` | list of locale tags with strings to translate but no model chosen (additive; absent from older tools). A real run refuses until a model is chosen |

Token counts are never shown on screens as time.

## Fixtures

`run-dry.ok.json`, `run-dry.empty.json`.
