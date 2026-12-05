# `import.v1`

`translate.py import_overrides <project> <file> [--origin person|ai] [--dry-run] --json` (alias `import`). Exists today.

The input file: `{"overrides": [{"locale", "key", "from_value" (string or null), "new_value",
"reason", "resource" (optional)}]}`. Every other field, at the top level or in a row, is ignored, so
the filled Problems export imports as it is. `resource` is a project-relative locale file path
(either slash) or the configured resource name; without it one answer applies to every file holding
the key in that language.

`--origin person` (default) records the answers as the owner's own text (tier `manual`, actor
`owner`, protected). `--origin ai` records them as machine text (tier `llm_api`, actor `agent`,
engine `ai_answers`, never protected); an AI answer is a `conflict` on any protected text and `done`
(nothing recorded) when the file already holds it.

Exit `0` every row imported (or would be); `1` some rows need a person (document printed); `2` usage
or file error (nothing on stdout, except after a part-written run, which prints the document with
`error`).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"import.v1"` | |
| `project` | string | |
| `dry_run` | boolean | |
| `origin` | `"person"` or `"ai"` | Who wrote the answers |
| `counts` | object | Status to count; only statuses that occur. Statuses: `apply`, `record`, `done`, `orphan`, `drift`, `conflict`, `refused`, `unknown_locale`, `missing_file`, `unknown_resource` |
| `problems` | list | `{status, locale, key, path (string or null), resource (string or null), row, reason, detail}` for every status except `apply`, `record`, `done`. `row` is the index in `overrides` of the newest row folded in; `reason` is a plain sentence for the status (for `refused`, one sentence per failed check, with the plural or select form it failed in, such as "... Form: one."); `detail` is the exact cause |
| `changes` | list | `{status, locale, key, path, row, from (string or null), to}` for every `apply` and `record` item: the text before and the answer |
| `run_id` | string | Only for a real run that wrote at least one text (an `apply` item): the backup run, for `restore --run`. Absent when no file changed (nothing for Undo to put back) |
| `restored` | list of strings | Lines of the run-end check that put old values back |
| `summary` | string | One plain sentence for the run: answers written (or that can be written), rows left out with what to do, texts put back, and the error of an interrupted run. Screens show it, so an exit `1` is never reported as a failure without a reason |
| `error`, `not_attempted` | string, integer | Only for an interrupted run |

`apply` rows are values to write; `record` rows only record the value's origin; `done` need nothing.

A text that changes between the plan and its write is not overwritten: the item ends as `drift`. The
input file is read as UTF-8 (a BOM is allowed) and refused (exit 2) above 50 MiB or when nested too deep to
parse.

## Fixtures

`import.ok.json`, `import.attention.json`, `import.empty.json`.
