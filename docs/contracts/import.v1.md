# `import.v1`

`translate.py import_overrides <project> <file> [--origin person|ai] [--accept-english all|ROW[,ROW...]] [--run-id ID] [--dry-run] --json`
(alias `import`). Exists today.

`--run-id` names the backup run before the write: a safe folder name (letters, digits, `.`, `-`, `_`) whose backup
does not exist yet; anything else is exit `2` with nothing written. A caller that stops the run part-way (the
process ends, no document) can still read what was written with `restore <project> --run <ID> --json` (a preview of
every text the run recorded) and undo it with `--apply`. The Problems tab names every write this way. Constraint: a
text written in the instant between its file write and its provenance record is not in the preview; its file is
still in the backup.

The input file: `{"overrides": [{"locale", "key", "from_value" (string or null), "new_value",
"reason", "resource" (optional)}]}`. Every other field, at the top level or in a row, is ignored, so
the filled Problems export imports as it is. `resource` is a project-relative locale file path
(either slash) or the configured resource name; without it one answer applies to every file holding
the key in that language.

`--origin person` (default) records the answers as the owner's own text (tier `manual`, actor
`owner`, protected). `--origin ai` records them as machine text (tier `llm_api`, actor `agent`,
engine `ai_answers`, never protected); an AI answer is a `conflict` on any protected text and `done`
(nothing recorded) when the file already holds it.

`--accept-english` (repeatable) accepts answers refused only because they are the English text, such as "No"
in Spanish or "{time}?" in German ("Accept as Translated" on Problems): `all` of them, or the rows named by
their `row` index. Such a row is planned and written like any other (every gate still applies: protected,
approved, blocked, drift, and every other check of the value); a row that also fails another check stays
`refused`. An accepted row is written as the owner's decision (tier `manual`, actor `owner`, protected),
whatever `--origin` says, because only the owner may accept a finding: the English-copy finding is
accepted for exactly that value (the record `set --accept-finding english_copy` writes), so later checks
do not flag it again. Undo is `restore --run <run_id> --apply --include-protected`; a row only recorded (the
file already held the text) changes no file and has no run to restore (`set --unaccept-finding
english_copy` takes the acceptance back).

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
| `problems` | list | `{status, locale, key, path (string or null), resource (string or null), row, reason, detail}` for every status except `apply`, `record`, `done`, plus `same_as_english` (boolean) and, when it is true, `override`. `row` is the index in `overrides` of the newest row folded in; `reason` is a plain sentence for the status (for `refused`, one sentence per failed check, with the plural or select form it failed in, such as "... Form: one."); `detail` is the exact cause. `same_as_english` is true for a `refused` row whose only failed check is that the answer is the English text: the one kind `--accept-english` can accept. `override` is that row as one input row (`locale`, `key`, `resource` = `path`, `from_value` = the text the file holds now, `new_value`, `reason`): a file of these rows imported with `--accept-english all` accepts exactly them |
| `changes` | list | `{status, locale, key, path, row, from (string or null), to}` plus `accepted` (boolean), for every `apply` and `record` item: the text before and the answer; `accepted` marks an answer kept as translated although it is the English |
| `accepted` | integer | How many `apply` and `record` items were accepted as translated (`--accept-english`) |
| `unanswered` | integer | `--origin ai` only (else 0): rows whose `new_value` is empty. They are not answers, so they are in no other count. Additive |
| `run_id` | string | Only for a real run that wrote at least one text (an `apply` item): the backup run, for `restore --run`. Absent when no file changed (nothing for Undo to put back) |
| `restored` | list of strings | Lines of the run-end check that put old values back |
| `summary` | string | One plain sentence for the run: answers written (or that can be written), rows left out with what to do, texts put back, and the error of an interrupted run. Screens show it, so an exit `1` is never reported as a failure without a reason |
| `error`, `not_attempted` | string, integer | Only for an interrupted run |

`apply` rows are values to write; `record` rows only record the value's origin; `done` need nothing.

The Problems tab tells rows apart by `locale`, `path` and `key` together (in `problems`, `changes` and the
`override`'s `resource`), so two files holding the same key in one language stay two rows. It reads `changes` to
know which accepted rows were written; a chosen row in neither `changes` nor `problems` of a finished run ended as
`done`. `test_import_overrides.AcceptAsTranslatedTests.test_contract_rows_carry_the_identity_the_screen_matches`
pins these fields.

A text that changes between the plan and its write is not overwritten: the item ends as `drift`. The
input file is read as UTF-8 (a BOM is allowed) and refused (exit 2) above 50 MiB or when nested too deep to
parse.

## Fixtures

`import.ok.json`, `import.attention.json`, `import.empty.json`.

A row may carry `english`, the US English its answer was written for (`open-texts.v1`, `problems-export.v1`). With
`--origin ai`, a row whose `english` differs from the project's US English now (spacing aside) ends as `drift` with
`detail` `english_changed`: the file came back after the text changed, and its answer is for the older text.
