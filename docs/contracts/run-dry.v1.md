# `run-dry.v1`

`translate.py run <project> --dry-run --json`. Exists today. Contacts nothing.

Exit `0`; `2` cannot plan, for example no model chosen (nothing on stdout, one line on stderr).

| Field | Type |
|---|---|
| `schema` | `"run-dry.v1"` |
| `project` | string |
| `estimate` | `{strings, locales: {tag: {strings, prompt_tokens, output_tokens, model}}, skipped: {reason: count}}` |
| `requests` | list of `{resource, key, locale, level, model, adapter, mode, kind_modes, structured, num_ctx, est_prompt_tokens}`; no prompt text |
| `would_create` | list of `{path, locale}`: locale files that do not exist yet; a real run creates each one with its first translation that passes every check |

Token counts are never shown on screens as time.

## Fixtures

`run-dry.ok.json`, `run-dry.empty.json`.
