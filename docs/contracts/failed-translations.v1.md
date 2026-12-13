# failed-translations.v1: `failed_report <project> [--no-save] [--json]`

The failed translations of one project as a report to hand to an AI or a translator, made by itself after every
project check (the extension's `failed` check kind) and shown on Check > Problems in the "Failed translations" card.
The answers come back through Import Corrections (`import_overrides`, [import.v1](import.v1.md)) unchanged.

A text **failed** when, in one language file:

- `check`: the translation in the file fails a hard check now (a broken row of [project-check.v1](project-check.v1.md));
- `held`: a run's answer failed its checks and was held back, never written ([holding.v1](holding.v1.md) `held`);
- `removed`: a failed translation was removed, so the app shows US English there (the removal ledger,
  `levels removals`).

Held and removed texts are listed only while the check still lists the text as broken or missing: a text translated
well since then has nothing left to fix. A text that is only missing (never translated) is work for a run, not a
failure, and is not listed. One item per text, language and file, with every reason.

Read only for the project: no translation file, registration, check cache or model. The command saves the report in
the tool's own data folder, `<tool data folder>/failed_reports/<project>/`, never in the project (a check writes
nothing into the project, UI style guide 7.10):

- `failed-<stamp>.json`: the document below;
- `failed-<stamp>.md`: the same report as one page to paste into an AI chat, ending with the answer as a JSON block in
  the Import Corrections format, already filled with every item's `locale`, `key`, `resource` and `from_value`;
- `index.json` (`failed-reports-index.v1`): the saved reports, newest first.

A report is saved only when it lists a failure and says something the newest saved report does not (its
`fingerprint` differs). At most 10 are kept; older ones are removed with their page. `--no-save` saves nothing.

Exit code: `0` done (also with nothing failed); `1` the project cannot be read or the report cannot be saved; `2`
unknown project.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"failed-translations.v1"` | |
| `generated_at` | string | UTC time |
| `tool_version`, `validator_version` | string or null | What made the report |
| `project` | string | The project's name (never its folder) |
| `source_language` | string | `en` (US English) |
| `fingerprint` | string | `sha256:` over `items`; the same failures give the same value |
| `counts` | object | `items`, `languages`, `repeats`, and `check`, `held`, `removed` (items with a reason of that source) |
| `unread` | list | Sources that could not be read (`held`, `removed`): the report says so instead of "none" |
| `instructions` | list of strings | What the AI must do and keep |
| `glossary` | list | `{term, translations}`, the shared glossary with the project's own over it |
| `register` | object or null | `default` and `rules`, as in problems-export.v1 |
| `items` | list | Below, broken texts first, in project-check order |
| `overrides` | list | Empty; the answers go here (`locale`, `key`, `resource`, `from_value`, `new_value`, `reason`) |

### `items[]`

| Field | Type | Meaning |
|---|---|---|
| `id` | string | `f-` plus 16 hex of SHA-256 over file, language and key |
| `language`, `locale` | string | "German", `de` |
| `key`, `file`, `line` | string, string, number or null | Text ID, project-relative language file, line in it |
| `english` | string | The US English source |
| `current` | string or null | What the file holds now: the import's `from_value` (null when the app shows US English) |
| `failed_value` | string or null | The newest bad text: the file's, else the held answer, else the removed one |
| `reasons` | list | `{source, value, checks, why, ...}` per source; `why` is a plain sentence; `held` adds `at`, `model`; `removed` adds `at`, `count` |
| `checks` | list | Every check id of the reasons |
| `placeholders` | list | Exact texts the translation must keep (layout spaces and line breaks left out) |
| `plural_blocks` | list | `{argument, type, forms}` of each ICU plural or select block |
| `keep_as_is` | list | Do-not-translate terms the text holds |
| `glossary` | list | `{term, translation}` of the glossary terms the English holds (translation null when none for this language) |
| `repeat` | bool | Removed 2 or more times: it keeps failing |
| `known` | bool | Every broken check of it is on the project's known-problems list |

## Result (`--json`)

`{schema: "failed-report-result.v1", project, generated_at, fingerprint, counts, unread, preview, saved, reports}`:
`preview` is the first 5 items as `{id, language, locale, key, english, failed_value, why, repeat}`; `saved` says
whether this run saved a new report; `reports` lists the saved reports newest first as `{stamp, generated_at,
fingerprint, items, languages, json, md}` with absolute paths (for the screen's Open and Copy; the report files hold
no absolute path).
