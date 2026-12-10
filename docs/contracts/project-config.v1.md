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
| `error` | object or null | `{reason_key: "projconf.refused.unreadable", reason}`; `copy_path` (additive, absolute) only when the damaged file is the tool's own copy, so a screen can open it; `problems` (additive, list of the reader's or the schema check's own English sentences); `line` and `column` (additive, from 1) only when the JSON reader gave them, never for a schema problem or a file that cannot be opened |
| `registered_name` | string or null | Additive. The project's name in the tool's list, which background helper jobs go by; null when the folder is not listed |
| `saved` | object | `exists` (the project holds a settings file), `file` (project-relative, or null), `in_hub` (the tool's data folder holds a copy, which includes unsaved changes) |
| `detected` | object | What is on disk: `locales` (tags), `resources`, `candidates`, `unlisted` |
| `config` | object | The settings in force: the tool's copy, else the project file, else the detected ones |
| `names` | object | Tag to English language name, for every tag in this document |
| `plural_checks` | object | Additive. `{tag: {plural, ordinal}}` for every tag in `names`: true when that language's `plural` (cardinal) or `selectordinal` (ordinal) blocks are checked for the right forms; false when the tool has no rule for it and skips that check. Absent from an older tool |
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
register_all, register_languages, register_missing, register_max, english_variants, parity_exceptions, identical_allowed, glossary, varieties, variety_settings,
variety_fallback, locales_from_defaults, resources, context}`. The fields
after `english_only` were added for the settings UI plan step 8 (additive):

| Field | Meaning |
|---|---|
| `language_names` | `{tag: name}`: the variety the prompt names for a language (`pt`: `Brazilian Portuguese`) |
| `register` | `{tag: text}`: the tone of each language set from a screen (one-language rules): `formal`, `informal` or the project's own words |
| `register_all` | the tone for every text (the plain form, or a rule with no scope), or null |
| `register_languages` | Additive. Per listed language `{value, source, from, own, unset, unset_from, hand, default, some_texts}`: `value` the tone in force for the whole language (null: none); `source` `own`, `base` (a regional tag takes its base language's rule while no rule names the tag itself), `project` or `none`; `from` the base tag of a `base` tone; `own` the language's one-language rule; `unset`/`unset_from` the same as `source`/`from` without that rule; `hand` true when the tone in force is a hand-written rule shared with other languages; `default` the tone `fill-register` gives it (`formal` or `informal`); `some_texts` the rules with a key or resource scope that touch it |
| `register_missing` | Additive. `{tag: default tone}`: what `change --op fill-register --value missing` writes (a regional tag whose base language is listed is left to inherit) |
| `register_max` | Additive. The longest tone text `set-register` takes, in characters |
| `english_variants` | `{enabled, keep_us_keys: [pattern], protected_phrases: [text]}` with defaults filled in |
| `parity_exceptions`, `identical_allowed` | the key patterns of each list, each once |
| `glossary` | `[{term, translations: {tag: text}, note}]` |
| `varieties` | `{tag: [name]}` for each listed language whose bare tag does not say which variety (pt, zh, es, fr); the names come from `hub/variants/varieties.json` `offered_names` |
| `variety_settings` | WS27 (additive). Per language with regional varieties that the settings list (`pt`, `es`, `fr`, `zh`; never `en`): `{base, explicit, default, choices: [tag], varieties: [tag], listed: [tag], bare_listed, active, adapt, enabled, keep_base_keys, protected_phrases, written_in: {configured, value, result, source, name, evidence: {tag: count}}}`. `base` is the base in force (the default when not `explicit`); `choices` the allowed bases (same script as the bare tag); `active` true only with an explicit base and `enabled`; `written_in.result` is `match`, `other:<tag>`, `mixed` or `none` (detection reads the bare files, only when the bare tag is listed), `value` the variety unstamped bare texts count as (null: the user must say). Task 12 adds `name`: null, or the old variety name on the bare tag `{tag, text, kind, convert}` with `kind` `single`, `joined` or `custom` and `convert` (null for custom) `{base, written_in, add_locales}`, what `change --op convert-language-name` writes (Design 10) |
| `locales_from_defaults` | UI plan 9.5 (additive). True while `locales` is the default languages for new projects (shared setting `languages`): nothing is saved for the project and its files hold no language yet. Any language change, or `use-default-languages`, keeps the list as the project's own |
| `file_tags` | Additive. `{tag: [file tag]}`: languages the settings in force spell differently in file names (`pt-BR`: `pt_BR`). Absent when none differs. The extension's automatic commit uses it to tie a changed file to the language a run wrote |
| `resources` | Additive. `[{name, adapter, source, pattern}]`: the translation files of the settings in force that have a `pattern` (`source` is `""` when a format names no English file). The extension lists changed translation files by these together with `detected.resources`, and only where the text at `{file_tag}` is a real language tag or one the project spells (`locales`, `file_tags`, `language_names`, detected languages): any other file a pattern matches is the person's |
| `variety_fallback` | WS27 (additive). Per resource `{resource, value, default}`: `value` `full`, `base` or null (unset), `default` the format's default (`full` for every format today) |
| `context` | Additive. `{description, audience, max_description, max_audience, suggestion}`: what the product is and who uses it, sent in every translation request (empty: the generic "a software product" wording). `suggestion` is null, or `{text, source}` read from the project's own `pubspec.yaml`, `package.json` or `README.md` (no model), only while no description is set |

When nothing is found and nothing is saved, all lists are empty.

## Fixtures

`project-config.ok.json`, `.unsaved.json` (disagreements, two candidates), `.empty.json`,
`.failed.json`.
