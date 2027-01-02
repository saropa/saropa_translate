# `project-config-change.v1`

`translate.py projconf <folder> change --op OP --value V --json [--dry-run] [--backup-root DIR]`

Changes the copy held in the tool's data folder. The project is not written.

`--dry-run` runs the same op on an in-memory copy and stops: nothing is registered, backed up or written, and no write lock is taken. The document then has `dry_run: true`, `applied: false`, no `backup_run`, and `preview` (below) instead of a change; a refused op is refused exactly as without the flag (no `preview`). The preview is built from the one code path of the real change, so it lists what the real change would write.

| `OP` | `V` |
|---|---|
| `add-locale`, `remove-locale` | language tag (from `available`) |
| `add-dnt`, `remove-dnt` | a word kept in English |
| `add-english-only`, `remove-english-only` | a key or key pattern that stays English |
| `set-source` | a project-relative English file (one of `detected.candidates`, or any translation file) |
| `add-resource` | a manifest file from `detected.unlisted`; it is added with every language of the settings |
| `add-folder-set` | `FOLDER` (project-relative, `.` for the project root): adds a file set for a folder of regional English files that no resource reads, and those languages, in one change. Only a folder the tool reports as found and uncovered (`variants --dry-run --json` `found_on_disk`, `covered: false`) is accepted; any other value is refused (`projconf.refused.invalid_value`, nothing changed). The set's file-name shape comes from the folder's own detected set, else from the project's own resource whose language files the folder's files match (its adapter and English file are kept, only the folder is new). The new set reads only the found languages (resource `locales`); every other set without a language list is given the project's current list first, so the new languages are not also made in its folder. The new set is marked `locales_fixed: true`, so a language added later with `add-locales` is not appended to it. File spellings found on disk (`en_GB`) are recorded in `file_tags` |
| `point-resource` | `NAME=FILE`: moves the settings resource NAME to the detected set whose English file is FILE (project-relative). Only a resource whose English file sits in a vendored, example or build folder may move, and only to a set of the same format outside such folders that no other resource uses; any other value is refused (`projconf.refused.invalid_value`, nothing changed). Name, format and every other setting stay; the file spellings are recorded again for the new folder; the language list is untouched |
| `add-locales` | Several languages, one tag per line (blank lines and repeats dropped), each a known language or one found on disk, added as by `add-locale` in one change; one tag that is neither refuses the whole list. Never starts a translation |
| `add-resources` | Plan 9.8. Several files from `detected.unlisted`, one per line (blank lines and repeats dropped), added as by `add-resource` in one change; one file that cannot be added refuses the whole list (`projconf.refused.invalid_value`, nothing changed) |
| `set-locale-lists` | Project-relative files, one per line, picked to settle competing language-list files (`project-check.v1` `language_lists.choices`). Detection is run again with the pick settled; when it then finds every list unambiguously, those lists are stored as the project's explicit `locale_lists` (the override that wins over detection), and the tool's copy is backed up first (`backup_run`, one Undo). The value `auto` (the Fix and Translate button) stores the lists the tool can write and leaves out one it cannot, as an empty list when none is left; it changes nothing when no list holds a language back. A file that holds no language list is refused with `projconf.refused.not_a_list`. Detection that stays unclear refuses with `projconf.refused.lists_unclear`, which names the file to edit; an empty value is refused with `projconf.refused.invalid_value`. Writes the tool's copy only, so Save to Project writes it into the project's settings |
| `set-language-name` | `TAG=Name` (a listed language, a name on one line of at most 60 characters); `TAG=` removes it |
| `set-register` | `TAG=formal`, `TAG=informal` or `TAG=TEXT` (the project's own words: one printable line, at most `register_max` characters) for a listed language; `TAG=` removes the language's own tone (it then takes its base language's, the project's, or none). Rules written by hand stay |
| `fill-register` | `missing`: every listed language with no tone gets its default (`register_missing`) as its own one-language rule. Languages with any tone and every hand-written rule stay; a regional tag whose base language is listed inherits the base's new tone |
| `set-register-all` | UI plan 9.4. `formal`, `informal`, or empty for Not set: the tone of the whole project, kept as the first rule with no scope, so each `set-register` language is an exception to it |
| `set-source` | The picked file becomes the English file. Other English catalogs leave the list (the manifest and other entries stay); the answer then carries `removed` (their files) and `backup_run` for Undo |
| `set-app-description`, `set-app-audience` | Text on one line (line breaks become spaces; at most 500 and 200 characters): what the product is and who uses it, kept in `context`. Empty clears it; with neither left, `context` is removed |
| `use-default-languages` | UI plan 9.5. Any value: keeps the list a new project started from the default languages (`config.locales_from_defaults`). Refused when that list is empty; a project with its own list is left as it is |
| `english-variants` | `enable`, `disable`, or `add-keep:`, `remove-keep:`, `add-phrase:`, `remove-phrase:` then the pattern or phrase; or `add-keep-many:` / `add-phrase-many:` then a list (one per line, else comma separated; deduplicated), or `-` to read the list from standard input (thousands of entries, one call) |
| `add-parity-exception` | JSON `{"key", "reason", "resource"?, "locales"?}`; the reason is required and the tool writes `approved_on` (today) |
| `add-identical-allowed` | JSON `{"key", "resource"?, "locales"?}` |
| `add-glossary` | JSON `{"term", "translations"?: {tag: text}, "note"?}`; an existing term merges its translations |
| `set-variety-base` | WS27. `LANG=TAG`: the base variety of a language with varieties (an allowed base, never `en`). A `language_names` entry on the bare tag that names known varieties is removed in the same change (one variety first becomes an absent `written_in`). Needs Allow Changes |
| `set-variety-adapt` | WS27. `LANG=on` or `LANG=off` |
| `set-variety-enabled` | WS27. `LANG=on` or `LANG=off`. Needs Allow Changes (task 12): turning a language on puts a base switched while it was off into force, which marks the bare texts written in the old base outdated |
| `convert-language-name` | WS27 task 12 (Design 10). `LANG`: the old variety name on the bare tag becomes variety settings: the first named variety that may be a base becomes `base` (else the default), one name also becomes `written_in` when none is set, the other named varieties are added to `locales`, and the name is removed. Refused for a hand-written name. Needs Allow Changes |
| `set-variety-written-in` | WS27. `LANG=TAG` (a variety of that language), or `LANG=` to go back to detection. Needs Allow Changes |
| `set-variety-fallback` | WS27. `RESOURCE=full` or `RESOURCE=base` (a resource name of the settings); `RESOURCE=` removes it (the format's default) |
| `add-after-step` | UI plan 9.6. A JSON step `{name, command, irreversible?, note?, exit_codes?}` (`command`: a list of arguments, or one command line). The same name (any case) replaces that step in place. Only lists the step: it runs after the owner enables it on this PC (`after_run`, contract `after-run.v1.md`) |
| `remove-after-step` | UI plan 9.6. The step's name (any case); absent already is "already so" |
| `add-keep-base`, `remove-keep-base`, `add-variety-phrase`, `remove-variety-phrase` | WS27. `LANG=TEXT`: a key pattern that never differs from the base, or a phrase the rules never touch |
| `add-keep-base-many`, `add-variety-phrase-many` | WS27. `LANG=LIST` (one per line, else comma separated) or `LANG=-` to read the list from standard input; reports `counts` |

The last six were added for the settings UI plan step 8. Save to Project writes them with the rest.

Exit code: `0` changed or already so; `1` refused (document printed); `2` usage.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"project-config-change.v1"` | |
| `applied` | boolean | The copy changed (false when already so, or refused) |
| `op`, `value` | string | As asked |
| `refused` | list of `{reason_key, reason}` | `projconf.refused.invalid_value`, `projconf.refused.unreadable`, `projconf.refused.not_approved` (`set-variety-base`, `set-variety-written-in`, `set-variety-enabled` and `convert-language-name` on a project that does not allow changes); `[]` when not refused |
| `counts` | `{added, already, skipped}` | Only for the `-many` actions: entries added, entries already listed (or repeated in the list), entries not kept (too long or control characters). Absent for every other op; `value` is echoed as given (`add-keep-many:-`, not the list) |
| `needs_save` | boolean | `add-resource` and `add-resources` only: true when the project has a saved settings file and an added file is in the copy but not in that file, so Save to Project is still needed. false for every other op |
| `outdated` | integer | WS27, only for `set-variety-base`, `set-variety-written-in`, `set-variety-enabled` and `convert-language-name` when the change is in force at once (the project has no settings file of its own, so the tool's copy is its settings): bare texts marked outdated (`outdate_variety`) for Translate to rewrite in the base. Absent otherwise |
| `dry_run` | `true` | Only with `--dry-run`; absent otherwise |
| `preview` | object | Only with `--dry-run` and an op that was not refused: `resources_added` (list of the new file sets, each as it would be written), `resources_pinned` (list of `{name, locales}`: existing sets whose language list the change sets, so the new languages are not also made in their folders), `locales_added` (languages added to the project), `lines` (the same content as settings lines for display, one per line: `+ ...` added, `~ resources[NAME].locales: [...]` pinned). All empty when the change is already so |
| `backup_run` | string | Plan 9.8, only for an applied `remove-locale`, `add-resource`, `add-resources`, `point-resource`, `add-locales`, `add-folder-set` or `set-locale-lists`: the whole-file run (the tool's copy of the settings, a file outside the project) that `restore <name> --run ID --apply --json` undoes; that Undo needs no write approval, since it writes no project file. The copy is backed up first; when it cannot be, nothing changes and `refused` has `projconf.refused.no_backup`. Absent otherwise |
| `view` | object | The [project-config.v1](project-config.v1.md) view after the call |

## Fixtures

`project-config-change.ok.json`, `.refused.json`.
