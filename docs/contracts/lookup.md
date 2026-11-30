# `lookup` requests and replies

For hover in code. `translate.py lookup --serve --project <folder>`: one JSON request per line, one
reply per line, flushed, in order. Read only. End of input ends with `0`; `2` when `<folder>` is not a
folder. Files that changed on disk are reread before answering.

## Request

`{"id": string or integer, "op": "key", "key": string}`. `key` is the ID as the translation files
spell it.

## Reply

| Field | Type | Meaning |
|---|---|---|
| `id` | as sent; `null` when the line could not be read | |
| `ok` | boolean | |
| `key` | string | As asked; `""` when unreadable |
| `english` | string | Only when `ok` |
| `values` | list | Only when `ok`: one per target language, project order |
| `defined_in` | object or null | Only when `ok`: `{file, line}` of the English entry (project-relative, line from 1); null when the line is unknown |
| `error` | object | Only when not `ok`: `reason_key` (`lookup.error.bad_request`, `lookup.error.unknown_key`, `lookup.error.no_files`), `line` |

`values[]`: `{locale, name, value, problems}`. `value` null when missing. `problems` is a list of
`{id, kind, severity, detail}` with the ids and kinds of [project-check.v1](project-check.v1.md); a
missing value has one problem of kind `missing`.

When a key is in several English files, the first resource of the project config answers.

## Fixtures

`lookup.requests.json`, `lookup.ok.json`, `lookup.problems.json`, `lookup.unknown.json`,
`lookup.large.json` (24 languages, a long value).
