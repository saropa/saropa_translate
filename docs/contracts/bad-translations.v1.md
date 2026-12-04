# `bad-translations.v1`

`translate.py bad_translations --check|--purge --project PATH --json`

Saved machine translations of the old tool that fail the checks. `--check` writes nothing; `--purge`
removes them from the saved translations (not from the project's translation files).

Exit `0` (also when `--check` finds some); `2` usage or unreadable (nothing on stdout).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"bad-translations.v1"` | |
| `project` | string | |
| `checked` | integer | Saved translations looked at |
| `found` | integer | Bad ones |
| `purged` | integer | Removed (0 with `--check`) |
| `bad` | list | `{locale, english, value, reason}`; first 200 |
| `bad_truncated` | boolean | |
| `undo_id` | string | Additive (UI plan 9.8). Only after a `--purge` that removed something: the journal of the removed values (value and provenance per saved translation, written before the purge) that `--undo` reads |

## `--undo ID --project PATH --json` (`bad-translations-undo.v1`)

Puts back the saved translations the purge `ID` removed. A saved translation that holds a value again (a later
run saved a new one) keeps that newer value and is counted in `kept`. A journal is used once. Exit `0` when done,
`1` when refused.

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"bad-translations-undo.v1"` | |
| `ok` | boolean | false when refused |
| `restored` | integer | Values put back |
| `kept` | integer | Values left alone because a newer one was saved since |
| `refused_reason` | string or null | `unknown` (no such journal), `already` (undone before) |

## Fixtures

`bad-translations.ok.json`, `bad-translations.empty.json`.
