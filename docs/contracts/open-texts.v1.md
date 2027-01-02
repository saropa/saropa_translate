# open-texts.v1

`translate.py failed_report <project> --export [--locale TAG ...] --json`

One file with every text the project counts as left, for an AI to fill in and the tool to import. Reads the project
and writes nothing into it. Exit `0`, also when nothing is left.

## Result: `open-texts-export.v1`

| Field | Type | Meaning |
|---|---|---|
| `project` | string | |
| `file` | string or null | The full path of the file; null when no text needs one |
| `left` | integer | `coverage.left` of the project check (or the sum of the named languages' `left`) |
| `listed` | integer | Rows in the file |
| `by_rules` | integer | Texts the spelling rules write; not in the file. `left == listed + by_rules` |
| `languages` | integer | Languages with a row in the file |

## The file: `open-texts.v1`

Saved as `<hub>/open_texts/<project>/open-texts-<all or language>-<UTC stamp>.json`. Nothing changed since the newest
file: that file is named again. Otherwise each export is a new file, because an older one can hold answers that are
not imported yet. The tool deletes none of them.

`{schema, project, generated_at, source_language, languages, counts {left, listed, by_rules}, instructions, register,
overrides}`. Each row of `overrides`:

| Field | Meaning |
|---|---|
| `locale`, `language`, `key`, `resource` | Which text, in which language file |
| `english` | The US English text |
| `why` | Why it is open, in a sentence |
| `placeholders`, `plural_blocks`, `keep_as_is`, `glossary` | What the translation must keep; each only when there is something to keep |
| `from_value` | The text in the file now, or null |
| `new_value` | Empty. The AI writes its translation here |
| `reason` | Empty. The AI may say why |

## Back in

`translate.py import_overrides <project> <the same path> --origin ai --json` ([import.v1.md](import.v1.md)). Rows still
empty are counted as `unanswered` and stay open, so a file can be filled in and imported in parts.

Tests: `test_one_count.py`, `openTexts.test.ts`.
