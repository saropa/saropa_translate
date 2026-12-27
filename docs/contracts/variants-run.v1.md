# `variants-run.v1`

`translate.py variants <project> --json [--locale TAG ...] [--language LANG ...] [--adopt-unknown] [--remake-adapted]`

A real run of regional English and regional varieties (rules, no model) with `--json`: the text lines go to
stderr, and stdout holds this one document. Read by Run > Translate (Create Regional English / Varieties,
Remake with Rules, Replace With Rules), which offers Undo of `backup_run` instead of asking before the click
(UI plan 6b and 9.8).

Exit codes as the text run: `0` done, `1` a value or file was refused, `2` usage, settings or write-gate error
(the document still follows, with `backup_run` null when nothing was written).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"variants-run.v1"` | |
| `project` | string | Registered name |
| `ok` | boolean | Exit code 0 |
| `written` | integer | Values written |
| `created` | list of paths | Locale files this run created (project-relative) |
| `refused` | integer | Values refused by the write path |
| `backup_run` | string or null | The run `restore <project> --run ID --apply --json` undoes: it puts every value back and removes the files in `created` that hold no value then. Null when the run changed nothing |
| `locales` | list of strings | The languages the run handled (written or refused). A translation run passes them on so the automatic commit takes their files |
| `summary` | string | One sentence |
