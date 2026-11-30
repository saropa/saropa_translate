# `guard.v1`

`translate.py guard <folder> status|install|remove [--preview] --json`

The check that runs before every commit (`catalog_check <project> --staged`). An existing hook is
chained, never replaced. The hook finds the tool through `<data>/tool.json`.

`status` writes nothing. `install` and `remove` write unless `--preview` is given, and need the
project's write approval.

Exit code: `0`; `1` refused (document printed); `2` when `<folder>` is not a folder. A preview exits
`0` even when applying would be refused.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"guard.v1"` | |
| `installed` | boolean | The check is in the hook **after** this call (unchanged for `status` and previews) |
| `hook` | string or null | Project-relative hook file (`.git/hooks/pre-commit`, `.githooks/pre-commit`); null when there is no repository |
| `preview` | object or null | Only with `--preview`: `action` (`install`, `remove`), `file`, `lines` (the lines added or removed), `chains_existing` (the hook already holds other lines, which stay). Null otherwise, or when there is nothing to do |
| `refused` | list of `{reason_key, reason}` | `guard.refused.not_git`, `.not_approved`, `.protected`, `.foreign_hook`, `.no_tool_file`; `[]` when not refused |

## Fixtures

`guard.absent.json`, `.installed.json`, `.preview.json`, `.refused.json`, `.no-git.json`.
