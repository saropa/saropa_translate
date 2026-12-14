# `legacy-import.v1`

`translate.py legacy_import <project> <source-folder> list --json`
`translate.py legacy_import <project> <source-folder> preview [--kind K ...] [--max-items N] --json`
`translate.py legacy_import <project> <source-folder> apply [--kind K ...] [--max-items N] [--backup-root DIR] --json`

One-time import of an old project's own data files (its known-bad list, manual corrections, allowed
identical texts, cognate patterns, English variant lists, glossary and brand names) into the hub's data for
`<project>`. `<source-folder>` is the old project's root. It is only read: never written, renamed or
locked, and no file of it is imported as code (the brand table is parsed as data, never run).

`list` and `preview` write nothing. `apply` is idempotent: a second run finds everything already there,
writes nothing and starts no backup run. `--kind` (repeatable, or several ids after one flag) limits the run;
without it every kind runs, in the order below.

Exit code: `0` (list and preview always, apply when nothing needs attention); `1` apply finished with
`attention: true` (an unreadable entry, a blocked kind, or a refused write); `2` the source is not a folder,
the project is unknown, or the arguments are wrong (a message with the fix goes to stderr).

## Kinds

| `id` | Reads (below the source) | Goes to | `writes` |
|---|---|---|---|
| `brands` | `scripts/.shared/l10n/l10n_brands.py` | `dnt_terms` (canonical names) | `settings` |
| `glossary` | `scripts/.shared/arb_translate/translation_glossary.json` | `glossary` | `settings` |
| `english_variants` | `scripts/l10n/english_variants/keep_us_keys.json`, `protected_phrases.json` | `english_variants` (or `varieties.en` when the project uses it) | `settings` |
| `identical_values` | `assets/l10n/identical_allowed_values.json` | `identical_allowed_values` | `settings` |
| `cognate_patterns` | `assets/l10n/cognate_patterns.json` | `echo_key_patterns` | `settings` |
| `manual_overrides` | `scripts/.shared/l10n/manual_translation_overrides.json` | a converted file for Import Corrections | `hub_file` |
| `known_bad` | `scripts/l10n/l10n_known_bad_translations.jsonl`, optional `l10n_reviewed_ok_translations.jsonl` | the project's known-bad store | `project` |

All `settings` kinds change the tool's copy of the project settings (never the project's own file) in one
write with one backup run. `needs_save` says the copy now differs from the project: Save to Project carries it
over. Not imported, and reported as skipped with a reason: cognate suffix rules, Latin-script lists and false
friends (no destination), and the damaged spellings of each brand.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"legacy-import.v1"` | |
| `action` | `"list"`, `"preview"` or `"apply"` | |
| `project` | string | Project name |
| `source` | string | The old project's folder |
| `attention` | boolean | A person has something to fix: an unreadable file or entry, a blocked kind, or (apply) a refused write with entries waiting |
| `kinds` | list of kind rows | In the table's order; only the requested kinds |
| `counts` | object | Not for `list`. `{add, already, skipped, unreadable}` summed over the rows |
| `runs` | list | Not for `list`. `{run_id, kinds, what}` per backup run apply started (`what`: `settings`, `project`, `hub_file`); `[]` when nothing was written |
| `needs_save` | boolean | Not for `list`. Some kind changed settings that Save to Project must carry over |
| `summary` | string | Not for `list`. One plain sentence from the counts |

### Kind row

| Field | Type | Meaning |
|---|---|---|
| `id`, `title`, `brings`, `destination`, `unit` | string | Plain-language texts for the screen: what the kind is, what it brings in, where it goes, what one entry is called |
| `writes` | string | `settings`, `project` or `hub_file` |
| `state` | string | `ready` (all files found, entries present), `partial` (some files missing), `missing` (none found), `unreadable`, `empty` |
| `entries` | integer | Entries found in the source |
| `files` | list | `{file, path, required, state, bytes}` with `state` `found`, `missing` or `unreadable`; a file that is not found also has `reason`, `what`, `why`, `do` |
| `summary` | string | One plain sentence for the state, for example `Found (lines): 51,000.` |
| `counts` | object | `{add, already, skipped, unreadable}` (absent for `list`) |
| `groups` | list | `{status, reason, count, what, why, do, examples}` per outcome and reason (`skipped` and `unreadable`); `examples` is bounded and `what` says "and N more" |
| `items` | list | Bounded sample (`--max-items`, default 50): `{status, label, detail}`, plus `reason`, `what`, `why`, `do` when skipped or unreadable |
| `items_truncated` | boolean | `items` holds fewer entries than `counts` |
| `blocked` | object or null | The whole kind cannot run: `{reason, what, why, do}` |
| `apply_blocked` | object or null | Preview works but apply would write nothing: `{reason, what, why, do}` with `write_not_registered`, `write_protected` or `write_not_approved` (the fix is the Allow Changes action for the project) |
| `applied` | boolean | Apply finished for this kind (also true when there was nothing to add) |
| `written` | integer | Entries written by this apply |
| `run_id` | string or null | Backup run of the write; `restore <project> --run <run_id> --apply` undoes it |
| `needs_save` | boolean | This kind's write changed settings not yet saved to the project |
| `converted_file`, `next_step` | | `manual_overrides` only: the file written under the data folder (`legacy_import/<project>/manual_overrides.import.json`) and `next_step` `{command: "import_overrides", args: [project, file]}`, the command that applies it. Entries stay `add` until that runs |

`status` values: `add`, `already`, `skipped`, `unreadable`. Reason codes (the English texts are the
`legacy_import.reason.<code>.what|why|do` keys): `file_missing`, `file_not_a_file`, `file_not_json`,
`file_not_object`, `file_too_large`, `file_unreadable`, `list_missing`, `overrides_not_list`,
`concepts_not_list`, `brands_not_python`, `brands_not_literal`, `brands_not_found`, `duplicate_in_source`,
`value_not_text`, `locale_tag_invalid`, `entry_invalid`, `pattern_invalid`, `term_invalid`,
`concept_no_phrase`, `concept_no_terms`, `glossary_differs`, `cognate_no_destination`,
`brand_forms_no_destination`, `ledger_line_unreadable`, `ledger_event_unknown`, `ledger_reviewed_ok`,
`ledger_withdrawn`, `locale_not_in_project`, `key_not_in_project`, `withdrawn_here`, `override_row_unreadable`,
`override_orphan`, `override_drift`, `override_conflict`, `override_unknown_locale`,
`override_unknown_resource`, `override_missing_file`, `override_refused`, `dry_run_failed`,
`dry_run_project_unavailable`, `project_unavailable`, `store_unreadable`, `settings_unreadable`,
`settings_invalid`, `no_backup`, `write_failed`, `write_not_registered`, `write_protected`, `write_not_approved`.

## Settings this adds

`identical_allowed_values`: `{universal: [text], by_locale: {tag: [text]}}`. A translation equal to the
English is accepted when the English text (trimmed) is listed for every language or for that language. Checks
that know the English text honor it; the existing key-based `identical_ok` rules are unchanged.
`projconf save` diff fields gain `identical_allowed_values` (lines `universal: text`, `ar: text`) and
`echo_key_patterns`; both are managed settings carried by Save to Project.

## UI controls needed

- Project picker and an old-project folder picker.
- A list from `list`: per kind its `title`, `brings`, `destination`, `state`, file paths (clickable) and entry count; a missing or unreadable file shows its `what`, `why` and `do`.
- Preview button (all kinds or one), showing counts and the `groups` with their `what`, `why`, `do` and `examples`.
- Apply button (all kinds or one). `apply_blocked` shows its fix in the same card: Allow Changes for `write_not_approved`.
- Undo per `runs[].run_id` through the existing restore action.
- After a settings write with `needs_save`: a Save to Project action.
- For `manual_overrides` after apply: an action running Import Corrections with `next_step`.

## Fixtures

`legacy-import.list.json`, `.preview.json`, `.preview.blocked.json`, `.apply.json`.
