# holding.v1: `holding <project> [--write | --set-aside] [--json]`

Translated texts waiting to be saved, and held back, for one project (staged translation: every engine answer is
stored in the project's holding database, judged by the write path's own checks with no model, and only a passing
answer is written). The screens read it for the Translate home's card.

The database is one file per project, `<tool data folder>/holding/<project>.sqlite3`. It is never inside the
project. A project no run has translated has no file; the status makes none.

## Status (no action flag)

Read only. Exit 0 with the document, also when `error` is set (the file is part of the status). Without `--json` a
damaged file exits 1 with the plain message and the fix.

| Field | Type | Meaning |
|---|---|---|
| `schema` | string | `holding.v1` |
| `project` | string | The project's name, the argument the write commands take |
| `file` | string | The holding file, an absolute path |
| `counts` | object | Rows per state: `pending`, `passed`, `held`, `migrated`, `refused`, `stale`, `superseded` (all zero without a file) |
| `waiting` | list | `{resource, key, locale, model, created_at}` of answers a stopped process left unsaved (state `pending` or `passed`); answers of a process still running are not listed, that process saves them itself |
| `held` | list | `{resource, key, locale, reason, way_out, findings, suggestion}` of answers that failed a check: `reason` is the hold code (`repeated_words`, `plural_number_outside`, `plural_singular_kept`) or the check ids, `way_out` is `retry` (the next run asks again), `repair` (`suggestion` is the answer with the repeat taken out, which passes every check) or `review` (a person decides) |
| `error` | object or null | `{code: "holding_damaged", message, file}` when the file cannot be read or was made by a newer tool; the screen offers Set Aside and Start Fresh |

## `--write`

Audits and saves what stopped processes left, through the same audit and `commit_value` as a run (no model; the
project must allow changes, else exit 2 and nothing is written). Adds to the status document:

| Field | Meaning |
|---|---|
| `outcomes` | `{resource, key, locale, outcome, detail}` per text; `outcome` is `written`, `unchanged`, `parked` (failed a check, now held and listed on Problems) or `refused` (the English or the text changed since, so the next run translates it again) |
| `backup_run` | The run `restore <project> --run ID --apply` undoes (restore.v1); null when nothing was written |
| `summary` | One sentence |

Held answers judged by an older validator version are judged again in the same pass; one that now passes is written.

## `--set-aside`

Renames a file that cannot be used to `<project>.damaged-<time>.sqlite3` (never deletes it) so the next run starts a
new one. Adds `moved_to` (null when there was no file) and `summary`. Held answers stay listed on Problems: each is
also in the project's `parked.jsonl`.

## Exit codes

`0` done; `1` the file cannot be used (text form), or a written text failed the final check and was put back; `2`
usage, configuration or approval refusal, nothing written.
