# `qa-queue.v1`

`translate.py findings qa --format json [--project NAME]`. Exists today (`hub/cli/findings.py`). Read
only; no report is edited or closed.

Exit `0`; `1` damaged audit file; `2` no queue folder (nothing on stdout).

| Field | Type |
|---|---|
| `schema` | `"qa-queue.v1"` |
| `audit` | audit file name or null |
| `counts` | `{total, parsed, linked, by_status: {status: count}, by_project: {name: count}}` |
| `items` | list |

Tool status: `no_check`, `not_audited`, `detected`, `checks_clear`, `resolved`.

`items[]`: `id`, `file` (relative to the tool), `project`, `category`, `kind`, `report_status`,
`severity`, `title`, `locales`, `refs`, `problems` (unreadable header fields), `checks`,
`unchecked_refs`, `parsed` (boolean), `tool_status`, `evidence`.

## Fixtures

`qa-queue.ok.json`, `qa-queue.empty.json`.
