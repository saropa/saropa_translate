# `variety-preview.v1`

`translate.py variety_preview <project> [--locale TAG ...] [--limit N] [--offset N] [--json]`

WS27 Design 8a: regional varieties side by side, base text against the result, before anything is
written. Read only: it builds the same plan `variants` applies (`generate.plan_varieties`, the same
glossary merge) and never calls `commit_value`, `apply_plan`, `apply_varieties`, `create_missing`, the
adapt pass or any engine. It writes no project file and nothing under `.saropa-translate/`, needs no
go-ahead and no Allow Changes. The model adapt pass is never previewed.

Exit `0`; `2` usage or settings error (nothing on stdout).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"variety-preview.v1"` | |
| `project` | string | |
| `adapt_not_previewed` | boolean | Some language in scope has `adapt` on: its rows are the rule layer only |
| `locales` | list | One entry per region tag, then per script variety (zh-TW, zh-HK), config order |
| `fix_lists` | object | The texts behind each count whose fix acts on named texts, at most 500 per language in each list: `variety_unknown`, `base_old_variety`, `base_protected_old` (the **base** texts, `{resource, key, locale}` with the bare tag), `outdated_human`, `outdated_adapted` (region texts), `rules_changed` (script-variety texts). Only lists that have texts |
| `fix_list_totals` | object | `list -> language -> texts found` for every list in `fix_lists` (before the 500 cap), so a screen can say how many remain after one run (additive) |
| `fix_lists_truncated` | boolean | Some language of some list held more than 500 texts |
| `errors` | list | `{resource, key, locale, detail}` as in `variants-dry.v1` |

`locales[]`:

| Field | Type | Meaning |
|---|---|---|
| `locale` | string | The region tag |
| `language`, `base` | string | The language and its base variety (`base` null for a script variety without a derived tag) |
| `kind` | `region` or `script` | |
| `counts` | object | The tag's row of `variants-dry.v1` `varieties.locales` (or `script_locales`) |
| `adapt_not_previewed` | boolean | This tag's language has `adapt` on |
| `total_rows` | integer | Rows before paging |
| `offset` | integer | The first row sent |
| `rows` | list | Up to `--limit` rows (default 20) from `--offset` |

`rows[]`: `{path, resource, fallback, key, english, base_text, current, result, action, made_by_now, refusal,
diff}`.

- `action`: `write`, `remove` (result null; the app uses the base text), `copy` (full files), `post_edit`
  (script varieties), or `refused` when a check would refuse the result (`refusal` names it, from
  `commit.blocking_findings`; the text now in the file keeps shipping).
- `made_by_now`: the provenance tier of the record that wrote `current` (`rule`, `local_model`,
  `manual`, ...), `unknown` without one, null when there is no text now.
- `diff`: `base_text` (the engine's text for a script variety) against `result` as word segments
  `{text, change: same|removed|added}`; null for a removal.
- Order: writes, removals and post-edits first, then copies. Revalidations and outdate rows change no
  text and are counted only.

## Fixtures

`variety-preview.ok.json`, `variety-preview.empty.json` (extension/test/fixtures/screens/).
