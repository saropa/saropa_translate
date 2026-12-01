# `project-config.v1` (view)

`translate.py projconf <folder> show --json`

Read only. Note: the settings **file** `.saropa-translate/config.yaml` also says
`"schema": "project-config.v1"`; this document is the view the screen reads, not the file.

Exit code: `0`; `1` when a settings file exists and cannot be read (document printed, `error` set);
`2` when `<folder>` is not a folder.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"project-config.v1"` | |
| `error` | object or null | `{reason_key: "projconf.refused.unreadable", reason}` |
| `saved` | object | `exists` (the project holds a settings file), `file` (project-relative, or null), `in_hub` (the tool's data folder holds a copy, which includes unsaved changes) |
| `detected` | object | What is on disk: `locales` (tags), `resources`, `candidates`, `unlisted` |
| `config` | object | The settings in force: the tool's copy, else the project file, else the detected ones |
| `names` | object | Tag to English language name, for every tag in this document |
| `available` | list | `{locale, name}` of every language that can be added, sorted by name |
| `disagreements` | list | `{kind, locale}`; kind `on_disk_not_listed`, `listed_not_on_disk` |
| `approved` | boolean | Writing into this project is approved |

`detected.resources[]`: `{name, adapter, source, pattern, locales}` (project-relative paths;
`adapter` is a hub adapter name such as `arb` or `vscode_nls`).

`detected.candidates[]`: `{file, likely}`: possible English files when detection finds more than one
set; exactly one is `likely`. `[]` when there is no choice to make. The VS Code manifest
(`vscode_nls`) is never a candidate: it sits beside the code's texts, not instead of them.

`detected.unlisted[]`: `{file, adapter, locales, next}`: VS Code manifest files on disk that the
settings in force leave out, so their missing language files are never reported or created. `next`
is the sentence that says how to add one (`change --op add-resource`). Shown only; the settings are
never changed by `show`.

`config`: `{locales: [tag], dnt_terms: [string], english_only: [key pattern], language_names, register,
register_all, english_variants, parity_exceptions, identical_allowed, glossary, varieties}`. The fields
after `english_only` were added for the settings UI plan step 8 (additive):

| Field | Meaning |
|---|---|
| `language_names` | `{tag: name}`: the variety the prompt names for a language (`pt`: `Brazilian Portuguese`) |
| `register` | `{tag: "formal" \| "informal"}`: the tone of each language set from a screen (one-language rules) |
| `register_all` | the tone for every text (the plain form, or a rule with no scope), or null |
| `english_variants` | `{enabled, keep_us_keys: [pattern], protected_phrases: [text]}` with defaults filled in |
| `parity_exceptions`, `identical_allowed` | the key patterns of each list, each once |
| `glossary` | `[{term, translations: {tag: text}, note}]` |
| `varieties` | `{tag: [name]}` for each listed language whose bare tag does not say which variety (pt, zh, es, fr) |

When nothing is found and nothing is saved, all lists are empty.

## Fixtures

`project-config.ok.json`, `.unsaved.json` (disagreements, two candidates), `.empty.json`,
`.failed.json`.
