# `project-check.v1`

`translate.py health <folder> --json [--incremental] [--doctor] [--rows-locale TAG]`

The one automatic check of a project. Writes only into the tool's data folder, never into the
project. Runs no model.

| Option | Effect |
|---|---|
| `--incremental` | Reread only files whose size or time changed since the last check of this folder |
| `--doctor` | Include the project settings check (`settings_notes`) |
| `--rows-locale TAG` | `problems` holds only the rows of this language, at most 500 per severity and kind; every count stays for all languages. `problems_truncated` then speaks of that language only |

Exit code: `0` for `state` `ok`, `only_english`, `no_files` (broken text found is still `0`); `1` for
`state` `failed` (document printed); `2` when `<folder>` is not a folder (nothing on stdout).

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"project-check.v1"` | |
| `generated_at` | time | |
| `project` | object | `name` (string), `folder` (absolute path), `kind` (`flutter`, `vscode_extension`, `web_json`, `unknown`), `registered` (boolean: the tool's data folder knows it) |
| `state` | string | `ok`, `no_files`, `only_english`, `failed` |
| `error` | object or null | Set only for `failed`: `reason_key` (`health.error.*`), `line` (one sentence) |
| `source` | object | `locale` (`"en"`), `files`: list of `{resource, texts}` (English files) |
| `totals` | object | See below |
| `languages` | list | One per target language, in project order |
| `groups` | list | Problem counts by kind and severity |
| `problems` | list | The rows |
| `problems_truncated` | boolean | True when rows were left out; counts stay exact |
| `unused` | list | `{key, resource, dynamic, reason, where, file, line}`: `resource` is the English file; `file` and `line` see [Key lines](#key-lines); `dynamic` true when code may still use it (uncertain: never offered for removal and not in `totals.unused`); `reason` for an uncertain text is `dynamic_prefix`, `dynamic_unknown`, `name_in_source` or `scan_untrusted`, `""` otherwise; `where` is `[{file, line}]` of the evidence, or `[]` |
| `settings_notes` | list | `{rule_id, severity, detail, evidence, file, line}`; `file` and `line` are `evidence` split by the one hub parser (`configcheck.split_evidence`): `path:line` gives the path and the 1-based line, a bare path gives a null `line`, a `settings.check_failed` note gives both null; `evidence` stays as it was (older documents have no `file` or `line`; readers ignore unknown fields and show `evidence` as text); severity `critical`, `high`, `medium`, `low`; `[]` without `--doctor`; `null` when the project folder is the hub's own repository (the settings check is skipped there, so "not checked" is never shown as "no notes"). With `--doctor` filled in every `state`, also `no_files`, `only_english` and `failed` (beside `error`). A settings check that stopped with an error is a `high` note with `rule_id` `settings.check_failed` and the stopped rule's id as `evidence` (no evidence when the whole settings check could not run); the other settings checks still report. In `ok`, a language file that holds values for texts the settings keep in English is a `low` note with `rule_id` `settings.english_only_translated` and the language file as `evidence`; the English file, the guard file and the made-by records add `low` to `high` notes with `rule_id` `source.whitespace_runs`, `source.brand_broken`, `source.length_hint_missing` (evidence is the English file and line), `required_keys.fell_back` (the language file; `high`), `required_keys.not_in_source` (the required-keys file) and `provenance.untracked_suspect` (the sample list `untracked_sample.csv` in the tool's data folder, not the project); each carries `fix` and `title` like every note. The three setup checks read the settings against the disk (in `ok`, `only_english`, `no_files` and `failed`, wherever the settings exist): `setup.resource_in_vendored_folder` (`high`; a resource's English file sits inside a dependency, example, vendor, build, cache or test-fixture folder while a better set of the same format exists outside them; evidence is that English file; nothing is said when no better set exists), `setup.languages_not_listed` (`medium`; one note per language file found beside a configured resource that the project's language list lacks; evidence is that file; not reported for a resource that the first rule covers) and `setup.language_file_missing` (`medium`; one note per configured language whose file does not exist; evidence is the file a run would create) |
| `hub_repo` | boolean | Present and `true` only when the settings check was skipped because the project folder is the hub's own repository (the same condition that sets `settings_notes` to `null`); absent otherwise. Lets a screen say why there are no notes |
| `language_lists` | object | Only with the settings check (`--doctor`) in the ok state; absent otherwise and from older tools. What the tool does with the project's own language lists (Python tables, Dart, Android, iOS, Gradle): `state` (`found`: new languages are added automatically; `none`: no list the tool knows; `unclear`: a list is in a shape the tool cannot write), `text` (the plain sentence for a card), `file` (the file to edit when `unclear`, else `""`), `files` (the lists found), `choices` (additive; when several files compete, in any state: a list of `{kind, files, best}`, `kind` `python` or `dart`, `files` the competing project-relative files, `best` the file the tool chose, which a picker preselects; empty otherwise and absent from older tools; a pick is stored with `projconf change --op set-locale-lists`). The `unclear` case is also a settings note (`setup.language_lists_unclear`) with its fix |
| `release` | object | `ready` (boolean), `blockers`: list of `{kind, count}` |
| `since_last` | object or null | `at` (time of the previous check), `changes`: list of `{locale, kind, delta}` with non-zero signed `delta`; `changes` may be empty. Null on the first check |
| `checker` | object | `version` (the checker version that judged this result, hub `VALIDATOR_VERSION`) and `last_version` (the version that judged the check before: null on the first check, "" when that check's record predates the field). A reader shows "the checker was updated" when `last_version` is not null and differs from `version`; the next check records the current version, which clears it. Absent from an older tool |
| `incremental` | object | `reread`, `reused` (file counts; `reused` is 0 without `--incremental`) |
| `audit_file` | string or null | Absolute path of the audit file written into the tool's data folder. Its project block also holds `old_findings` (the old checks' warning rows) and `missing_texts` (each missing text's ID), so it has what the chips count |
| `report_left_out` | list | `{kind, texts}` of what Reports > Export Report does not show. Empty today: every report format lists the audit file's `old_findings`, `missing_texts` and key scan lists under "Also on the Problems screen" (`report_other_problems.csv` in CSV) and names each list the audit file did not record. Kept so a future kind the reports cannot show is named |
| `extra_keys` | object | `count`, `items`: at most 500 of `{resource, locale, key, file, line}`, keys a language file holds that no English file has (`resource` is the language file; `file`, `line` see [Key lines](#key-lines)) |
| `saved_translations` | object or null | `checked`, `found`: the old tool's saved translations of these texts and how many are bad (what `bad_translations --check` counts); null when they cannot be read, and when `state` is not `ok` |
| `outdated_tracking` | string or null | `first_check` when the check had no record of earlier translations (no `outdated` rows can be told yet), `on` when it compared with one; null when `state` is not `ok` |
| `removals` | object | Every translation removed from the project (contract C12 points 1-2): by a click, by the setting "Always remove broken translations" (shared settings `always_remove_broken`, default off) or as a rejected meaning. See [`removals`](#removals). Always present; empty in every state but `ok` |
| `broken_files` | list | Language files left out of every count because they are not valid JSON: `{resource, path, locale, name, kind, line, column, blocks, detail, resolve}` (`name` is the language's name, since a language whose only file is broken has no row in `languages`). `kind` is `"conflict"` (git merge-conflict markers; `line` is the first marker, `blocks` the conflict count, `resolve` the [resolve-conflict.v1](resolve-conflict.v1.md) preview `{blocks, decided, needs_person_count, needs_person, truncated, refused}` with at most 200 texts, both versions each) or `"invalid_json"` (`line` and `column` where the reader gave up; `resolve` null, no automatic fix). The check still judges every other language; `release.ready` is false while any file is listed. Additive; empty when every file reads. Never a stop |
| `coverage` | object | The one count every screen shows: `{all, done, broken, missing, left, next, warnings, pct, unreadable}`, defined in [projects-status.v1.md](projects-status.v1.md). Additive |
| `issues_error` | object | Only when the check finished (`ok`) but the tool's issue list ([issues.v1](issues.v1.md)) was not updated: `reason_key` (`issues.error.sync_failed`), `line`. Never changes `state` or the exit code. Absent otherwise |

For `no_files` and `failed`: `source.files`, `languages`, `groups`, `problems`, `unused` are `[]`,
the counts are 0 and `release.ready` is false. For `only_english`: `source` is filled, `languages` is
`[]`, and the unused scan still runs: `unused`, `totals.unused` (null when the code could not be read)
and the `unused` group are filled as for `ok`, with uncertain texts apart (`dynamic` true, not counted).
Nothing is written in this state (no registration, cache, audit file or history), and the screens offer
no removal there: the English file is edited by hand. A screen must not show zero counts of a `failed`
result as a clean result.

### `totals`

| Field | Type | Meaning |
|---|---|---|
| `languages` | integer | Target languages |
| `texts` | integer | English texts (per language) |
| `broken` | integer | Translations with at least one broken problem, summed over languages |
| `warnings` | integer | Translations with warnings only |
| `missing` | integer | Texts without a translation, summed over languages |
| `unused` | integer or null | English texts no code uses; null when never counted |
| `unused_pending` | boolean | True when the unused scan has not finished for this result |

### `languages[]`

| Field | Type |
|---|---|
| `locale`, `name` | string |
| `total` | integer (English texts this language should have) |
| `clean`, `warnings`, `broken`, `missing`, `english_fallback` | integer |
| `clean_pct` | share or null: `clean / total` |
| `rules_pending` | integer: texts the spelling or word rules have still to write into this language's rule-made file. Never counted as `missing`; counts against `clean` |
| `left` | integer: `broken + missing + rules_pending`, the number every screen shows for the language. Additive |
| `next` | object or null: `{translate, rules, by_hand}`, what closes the texts left; the three add up to `left`. `translate` is what the next translation run takes (the run's own rule, so it equals `missing + broken` of `run --dry-run --summary`), `rules` is `rules_pending`, `by_hand` is what no run takes (an answer held back whose second try was made and failed too, a blocked or approved text, part of a sentence). Null when the level history cannot be read. Additive |
| `missing_by_hand` | integer: how many of `next.by_hand` are `missing`; the others are `broken`. Additive |
| `made_by` | `rules`, `model` or null: how a regional or script variant is filled; null for a plain language |
| `reasons` | list of `{kind, severity, count}`: why this language has broken texts and warnings (`severity` `broken` or `warning`), `count` in rows, exact, in `groups` order. One text with two reasons counts in both. Absent from a document of an older tool |

Always `clean + warnings + broken + missing + english_fallback + rules_pending == total`. A text with both a broken
and a warning problem counts as `broken`. `english_fallback` is English a setting
keeps on purpose (`english_only`). English a website left in place because no translation was ready is `missing`. The document's `rules_blocked` (`read_only`, `not_allowed` or null) says why the
rules may not write this project's variant files. `totals.broken`, `.warnings`, `.missing` are the sums over `languages`.

### `groups[]`

`{kind, severity, count, checks}`. `severity`: `broken`, `warning`, `missing`, `unused`. One group per
(`kind`, `severity`) that has a count; `checks` lists the validator check ids behind it (`[]` for
`missing` and `unused`). `count` is rows (one per text, language and kind), so one text can be in two
groups. Order: severity `broken`, `warning`, `missing`, `unused`; then the kind order below.

### Kinds

Fixed ids, in this order. W2-13 maps each validator check to one:

| `kind` | Checks |
|---|---|
| `placeholder_changed` | `parity.count` (placeholder spans), `brace.imbalance` |
| `plural_broken` | `icu.parse`, `icu.skeleton`, `icu.categories`, `icu.hash_count`, `icu.keyword_translated`, `icu.selector_overlap`, `icu.exact_form_shared`, `icu.categories_extra` (warning) |
| `markup_broken` | `parity.count` (span kinds `markup_*`, `html_*`, `md_*`, `code`, `codicon`, `command_uri`, `url`, `email`, `domain`), `parity.pair_order`, `parity.whitespace_edge`, `parity.newline_count`, `newline.escaped`, `markup.spacing` (a space the English has beside a `[[x]]` token is missing; repaired by `restore_markup_token`) |
| `english_left` | `english.leftover`, `english.bracketed`, `english.word_kept` (warnings) |
| `garbage` | `empty`, `residue.mask`, `residue.qmark`, `leak.prompt`, `leak.think_token`, `tag.invented`, `invented.phrase`, `known_bad`, `encoding.mojibake`, `leak.commentary`, `leak.code`, `loop.echo` (a word said twice in a row where the English says it once), `loop.run` (the same words said three or more times), `loop.adjacent` (a word said twice in a row, at any share of the text, where the English does not); warnings: `loop.repeat`, `loop.doubled`, `length.ratio`, `label.infinitive`, `label.sentence`, `label.alternatives` |
| `short_label` | `label.suspicious` (warning): the old short-label rule, dismissable with `findings accept` |
| `brand_changed` | `dnt.count`, `parity.count` (span kind `dnt`) |
| `script_wrong` | `script.variant`, `script.foreign_letters`, `script.wrong`, `script.fullwidth_punct` (warning) |
| `outdated` | `text.outdated` (warning): the English changed since the translation last changed (see "Outdated texts") |
| `missing` | (no check: no translation) |
| `unused` | (no check: no code uses the English) |

A check is `broken` when the validator calls it hard and `warning` when soft.

### `removals`

Read from the project's level history (`.saropa/translate/levels.jsonl`: `remove_failed`, `clear` and `reject`
records still in effect; an undone one is not counted). Reads only: the check never writes the project.

| Field | Type | Meaning |
|---|---|---|
| `texts` | integer | Texts (per language) removed at least once |
| `removals` | integer | Removals in all |
| `repeats` | integer | Texts removed at least twice: they keep breaking |
| `by_setting` | integer | Removals the setting made (their action id starts `always-remove-`) |
| `rows` | list | At most 200 of `{resource, key, locale, count, by_setting, by_click, rejected, last_at, checks, last_value, repeat, help}`, most removals first, then newest. `help` is `["another_model", "glossary", "by_hand"]` for a repeat, `[]` otherwise |
| `truncated` | boolean | True when rows were left out; the counts stay exact |
| `always_remove` | boolean | The setting is on |
| `auto_ready` | boolean | The setting is on and the project, by its registered name, allows changes: the screens then run `levels remove-broken <project> --apply --json` after a check with broken text |
| `error` | string or null | `unreadable` when the history could not be read (never shown as nothing removed) |

### `problems[]`

One row per (`resource`, `key`, `locale`, `kind`). Unused texts are only in `unused`, not here.

| Field | Type | Meaning |
|---|---|---|
| `id` | string | See below |
| `kind` | kind id | never `unused` |
| `severity` | `broken`, `warning`, `missing` | The worst of the row's checks |
| `checks` | list of strings | Check ids of this row; each is a valid `set --accept-finding` id. `[]` for `missing` and for rows with `found_by` |
| `resource`, `key`, `locale` | string | |
| `english` | string | |
| `value` | string or null | null for `missing` |
| `detail` | string | One line of English from the validator; `""` for `missing`. For logs and expanders, not a headline |
| `known` | boolean | In the project's known-problems list |
| `found_by` | list of strings | `verify_locales`, `garbage_scan`, `history` (outdated rows): set only on rows the validators did not report (see "Old checks"); else `[]` |
| `next` | string or null | `translate` or `by_hand` on a `broken` or `missing` row: which part of the language's `next` counts this text. Null on every other row. Absent from an older tool |
| `removed` | object or null | `{count, by_setting, repeat}` when this text in this language was removed before (see `removals`); null otherwise. Absent from an older tool |
| `blowup` | object or null | `limit` and `length` (characters) of the row's `length.blowup` check, from the finding itself; null when the row has no such check. The Problems tab's long-value list reads it |
| `fix` | object | `available` (boolean: `repair` has a safe repair for this row), `id` (its `r-` id in [repair.v1](repair.v1.md), or null) |
| `where` | list | Up to 5 `{file, line}` where code uses the text (project-relative, line from 1); `[]` when unknown |
| `file` | string | The language file, equal to `resource` (see [Key lines](#key-lines)) |
| `line` | integer or null | The key's line in `file`, from 1; null for `missing` and when unknown |

**Problem id**: `"p-"` + the first 16 hex characters of SHA-256 over the UTF-8 bytes of
`resource`, `key`, `locale`, `kind` joined with the character U+001F. It is the same between checks
while the text keeps that problem, and `repair` uses it.

**Order**: severity (`broken`, `warning`, `missing`), then kind order, `locale`, `resource`, `key`.

**Limit**: at most 500 rows per severity, and 500 `short_label` rows on their own. `problems_truncated` is true when any were left out;
`groups`, `totals` and `languages` stay exact.

### Key lines

`file` is the project-relative file the finding belongs to: the language file for `problems[]` and
`extra_keys.items[]` (`resource` for every adapter, including a TypeScript registry's locale bundle),
the English file for `unused[]` (for a TypeScript registry, the `.ts` file that defines the key).
`line` is the 1-based line where the key is written in that file, as the adapter that read the file
located it while parsing (not a text search): an ARB key, not its `@key` block; a nested JSON leaf
under its own parent; a key written with escapes; a registry bundle's key (the English text). CRLF,
LF and a lone CR each end a line; a BOM does not shift lines. `line` is null when the key is not in
the file (a missing text, a configured language file that does not exist) or cannot be located. A
reader must accept a document without `file` and `line` (written by an older tool version) and
treat it as unknown. Lines are found once per file and only for files with a listed row; with
`--incremental` they are reused with the file's stored result.

### Old checks

`verify_locales` and the garbage scan run on every translation the check reads. A finding whose kind
the validators already reported for that text is dropped. The rest are rows with `severity`
`warning` and `found_by` set. A suspicious short label is its own kind, `short_label`, with
`checks: ["label.suspicious"]` and `known` set from the known-problems list; one dismissed with
`findings accept` is left out of the document altogether. The others have `checks: []` and
`known: false`. All they count in `languages[].warnings`,
`totals.warnings` and `groups`, and never block a release. From `verify_locales`: identical to
English (`english_left`) and suspicious short labels (`short_label`); its extra keys are `extra_keys`;
its missing, empty and placeholder classes are the check's own. Garbage scan: wrong script
(`script_wrong`), untranslated Latin sentence (`english_left`), leaked prompt and loops (`garbage`).
When rows are cut, these give way to validator rows first.

### Outdated texts

The check keeps, in the tool's data folder, a short hash of every translation and of the English it
was last changed beside. A translation that did not change while its English did is an `outdated`
row: `severity` `warning`, `checks: ["text.outdated"]`, `found_by: ["history"]`, `known` from the
known-problems list, at the key's line. A changed translation clears it; so does `findings accept
--check text.outdated` for that exact text. The first check of a project has no record, reports none
and sets `outdated_tracking` to `first_check`. Detection only: no quality level changes.

### `release`

Strict rules: ready only with nothing broken, nothing missing (texts the project marks as staying
English are not missing) and no unused texts. `blockers` lists `{kind, count}` for each of the kinds
above with a broken, missing or unused count; warnings never block.

## Fixtures

`project-check.ok.json` (problems in several languages, change note), `.clean.json`,
`.only-english.json`, `.no-files.json`, `.failed.json`, `.large.json` (24 languages, truncated,
unused scan pending, non-ASCII and right-to-left text), `.issues-error.json` (a clean check whose
issue update failed).

## Issues

After a finished `ok` check (after its audit file and history point), the check updates the tool's
issue list for the folder: [issues.v1](issues.v1.md). It passes its uncut problem rows, and whether
the settings check ran (`--doctor`). A failure there is reported in `issues_error` and as a note on
stderr; the check result is unchanged. `no_files`, `only_english` and `failed` write nothing, so they
update no issues.
