# `problems-export.v1`

`translate.py problems_export <project> [--out FILE] [--severity S ...] [--kind K ...] [--locale TAG ...] [--search TEXT] [--include-known] [--select FILE] [--json]`

Every translation problem of a project in one UTF-8 JSON file for an AI: the rows of
[project-check.v1](project-check.v1.md) without the 500-row limit, each with the rule-made fix of
[repair.v1](repair.v1.md) or the reason it has none, plus instructions, the glossary and the register.
The Problems screen's "Export for AI" runs this command.

Read only: it saves no check, registers nothing, writes no translation file and runs no model. The
only file written is the export: `--out FILE`, or `<project>/reports/problems-for-ai-<stamp>.json`
(`-2`, `-3`, ... is added when that name is taken, so no export is overwritten). A
path inside a protected project goes to the tool's own reports folder (as the Reports tab does).

Filters: `--severity` (`broken`, `warning`, `missing`, `unused`), `--kind` (the project-check kinds),
`--locale` and `--search` (ID, English, translation or detail; case ignored) narrow the list; each may be
given more than once. Known problems are left out unless `--include-known`. `--select FILE` (a JSON list
of problem ids, as for `repair`) writes exactly those rows and overrides every other filter. The same
filters give the same file, byte for byte, apart from `generated_at`.

Exit code: `0` written; `1` the project or a translation file cannot be read, or the file cannot be
written; `2` unknown project, bad option or unreadable select file.

## File

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"problems-export.v1"` | |
| `generated_at` | string | UTC time |
| `tool_version`, `validator_version` | string or null | What made the file |
| `project` | string | The project's name (never its folder) |
| `scope` | string | `all`, `shown` (a filter is on) or `selected` |
| `filters` | object | `severity`, `kind`, `locale` (sorted lists), `search`, `include_known`, `selected` (count or null) |
| `counts` | object | Per `broken`, `warning`, `missing`, `unused`: `texts` (the chip number) and `rows`. With no filter the texts equal `totals` of the check; `unused` is null when the scan could not run |
| `instructions` | list of strings | What the AI must do and keep |
| `glossary` | list | `{term, translations}`, the shared glossary with the project's own over it |
| `register` | object or null | `default` and `rules` (`value`, `key`, `resource`, `locales`) |
| `problems` | list | Below, in project-check order |
| `unused` | list | `{key, file, line}` of each text no code uses (uncertain ones are left out) |
| `overrides` | list | Empty; the answers go here in the Import Corrections format (`locale`, `key`, `from_value`, `new_value`, `reason`) |

### `problems[]`

| Field | Type | Meaning |
|---|---|---|
| `id` | string | The project-check problem id |
| `language`, `locale` | string | "French", `fr` |
| `key`, `file`, `line` | string, string, number or null | Text ID, project-relative language file, line in it |
| `kind`, `severity`, `checks`, `detail` | | As in project-check.v1 |
| `english`, `current` | string, string or null | `current` is null for a missing text |
| `suggested` | string or null | The repair engine's fix, re-validated |
| `needs_review` | bool | True when the suggestion must be read before it is used |
| `skip_reason` | string or null | Plain sentence when a broken row has no suggestion; else null |
| `known` | bool | On the project's known-problems list |
| `next` | string or null | `translate` or `by_hand` on a broken or missing row, as in project-check.v1. Additive |

## Result (`--json`)

`{schema: "problems-export-result.v1", file, scope, problems, unused, counts}`: `file` is the absolute
path of the written file (for the screen's Open File; the file itself holds no absolute path).
