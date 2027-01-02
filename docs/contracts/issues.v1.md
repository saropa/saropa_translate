# `issues.v1`, `issues-change.v1`, `issues-fix.v1` and `issues-fix-all.v1`

`translate.py issues <action> <folder> ... --json`

The tool's own record of the issues it has raised for each project. A finding the tool already knows
is never shown as new again: a repeat sighting updates the existing issue, a fixed one is closed by
the tool, and one that comes back is reopened under its old number. Nothing is written into the
project; nothing depends on any project's bug files.

| Action | Output | Effect |
|---|---|---|
| `list <folder> [--status S]... [--number N]` | `issues.v1` | Read only. `--number` gives one issue with its history (`events`) |
| `sync <folder> [--check FILE]` | `issues-change.v1` | Without `--check`: runs the project check ([project-check.v1](project-check.v1.md)), which syncs. With `--check`: reads a saved `project-check.v1` document |
| `add <folder> --resource FILE --key ID --locale TAG --title TEXT [--note TEXT] [--by WHO]` | `issues-change.v1` | A hand-made issue about one text. `FILE` is the project-relative language file; an absolute path or one with `..` exits 2 |
| `note <folder> NUMBER --text TEXT [--by WHO]` | `issues-change.v1` | Replaces the note; adds a `note` event |
| `close <folder> NUMBER [--by WHO]` | `issues-change.v1` | "Mark fixed" for a hand-made issue. An automatic issue is refused (`issues.refuse.auto_close`) |
| `ignore <folder> NUMBER --reason TEXT [--by WHO]` | `issues-change.v1` | Ignores an `open` or `reopened` issue of any origin (see Lifecycle). An empty reason or one over 500 characters exits 2 |
| `unignore <folder> NUMBER [--by WHO]` | `issues-change.v1` | Stops ignoring: back to `reopened` when its last `opened`/`reopened` event was a reopen (not one an `undo` wrote), else `open` |
| `undo <folder> NUMBER --event ID [--by WHO]` | `issues-change.v1` | Takes back the `close` or `ignore` whose `event_id` is `ID` (UI plan 9.8), only while that event is still the issue's newest event other than `note`; else refused (`issues.refuse.changed_since`), nothing written |

| `fix <folder> NUMBER (--preview \| --apply) [--choice ID] [--expect DIGEST]` | `issues-fix.v1` | Makes the change that clears a settings issue, for the rules in `hub/issues/setting_fixes.py`. `--apply` writes into the project: name the registered project (a path is refused), changes must be allowed, a protected folder is never written; each file is backed up first. `--expect` refuses the write when the planned change no longer matches the previewed `digest` |
| `fix-all <folder> (--preview \| --apply) [--choice NUMBER=ID]... [--expect DIGEST] [--backup-root DIR]` | `issues-fix-all.v1` | Every fix the tool can make for the open and reopened settings issues, as one change (see below). Nothing is translated and no model is started. `--apply` requires `--expect`; a `--choice` not of the form `NUMBER=ID` exits 2 |

`<folder>` is a project folder or a registered project name. `--by` defaults to `user`.

Exit code: `0` done; `1` refused or the database cannot be used (the document is still printed);
`2` used wrongly or `<folder>` is neither a folder nor a registered project (nothing on stdout).

## Storage

One SQLite database (stdlib `sqlite3`, WAL journal) at `<hub root>/issues/issues.db`. Hub root is
the tool's data folder: `--settings-dir`, else `SAROPA_TRANSLATE_SETTINGS_DIR`, else
`%LOCALAPPDATA%\saropa-translate`, else `~/.saropa-translate`. Rows carry the project's folder id
(16 hex of SHA-256 over the case-folded absolute folder path, as the project check uses), so a
project is found again whether or not it is registered.

| Table | Content |
|---|---|
| `schema_version` | One row, the layout version (`2`). A database without it, or with a newer or unknown version, is refused. Layout `1` is migrated in place on open, in one transaction: the ignore columns are added (null), no row is changed or dropped; a failed migration leaves the file at `1` |
| `counters` | Next issue number per project. Numbers are never reused |
| `issues` | One row per (project, signature); fields below, plus `watch_value` (a hand-made issue's text value when it was added; never printed) |
| `events` | Append-only history per issue: `at`, `action` (`opened`, `closed`, `reopened`, `note`, `ignored`, `unignored`), `reason`, `actor`, `detail` (`note`: `{note}`; `ignored` and `unignored`: `{ignore_reason}`; a `closed` event of an ignored issue: `{ignore_reason, ignored_by}`; otherwise null) |

A database that does not exist yet is empty. A damaged or foreign database is an error
(`issues.error.store`), never an empty list: reading it as empty would raise every old issue again.
Stored paths are project-relative only; an absolute path outside the project is stored as `""`.

**Signature**: the first 16 hex characters of SHA-256 over the UTF-8 bytes of `source`, `rule`,
`locale`, `resource`, `key` joined with U+001F (the separator of the problem id in
[project-check.v1](project-check.v1.md)). A part that does not apply is `""`.

## Sources

| `source` | From `project-check.v1` | One issue per | `rule` | Ran when |
|---|---|---|---|---|
| `texts` | `problems[]` (rows with `known` true are accepted and left out) | (`kind`, `locale`) | the kind | `state` is `ok` |
| `settings` | `settings_notes[]` (`settings.check_failed` notes are not issues) | rule | `rule_id` | the check ran with `--doctor`; read from a file: `settings_notes` is not empty. Not when a `settings.check_failed` note names no rule |
| `unused` | `unused[]` (`dynamic` true left out) | English file (`resource`) | `unused` | `totals.unused` is not null and `unused_pending` is false |
| `extra` | `extra_keys.items[]` | `locale` | `extra_key` | `state` is `ok` |
| `saved` | `saved_translations.found` > 0 | project | `bad_saved` | `saved_translations` is not null |
| `manual` | `add` | text (`resource`, `key`, `locale`) | `manual` | never from a check |

Severity: `broken` for a `texts` issue with a broken row and a `settings` issue with a `critical` or
`high` note; `warning` otherwise (missing texts, unused, extra keys, saved translations, manual).

## Lifecycle

The tool applies it on every sync; one sync is one transaction.

| Situation | Result |
|---|---|
| Signature seen for the first time | New issue, status `open`, next number, `opened` event |
| Open or reopened issue seen again | `count`, `samples`, `severity`, `title_params`, `last_seen_at`, `last_checked_at` updated. No new number, no event |
| Automatic issue absent, its source ran completely | `closed`, `close_reason` `check_passed`, `closed_by` `tool`, `closed` event |
| Its source did not run | Unchanged, `last_checked_at` stays old ("not rechecked since") |
| The check says it skips settings in this folder (`hub_repo`) | The rules of the settings issues already listed are run by the sync, so they update and close as usual; no other rule runs |
| Its source ran but its list was cut (`problems_truncated` when read from a file; `extra_keys.count` larger than its items), or its settings rule crashed | Unchanged |
| Closed issue's signature seen again | `reopened` under the same number, closure fields cleared, `reopened` event (`check_fired`) |
| Manual issue: a check fires on its text | Stays open (`last_seen_at`); a closed one is reopened (`check_fired`) |
| Manual issue: no check fires, value differs from when it was added | `closed`, `close_reason` `value_changed`, `closed_by` `tool` |
| Manual issue: value cannot be read | Unchanged. Added before its value could be read: the value is recorded on the next check |
| `close` on a manual issue | `closed`, `close_reason` `marked_fixed`, `closed_by` the `--by` value |
| `add` of a text with an open manual issue | The same issue; no duplicate |
| `add` of a text whose manual issue is closed | `reopened` (`added_again`) |
| `ignore` | `ignored`, `ignored_at`, `ignored_by`, `ignore_reason` set, `ignored` event. Refused when closed (`issues.refuse.already_closed`) or already ignored (`issues.refuse.already_ignored`) |
| Ignored issue seen again | Updated as an open issue (`count`, `samples`, ...), status stays `ignored`, no event: never raised as new, never counted as open |
| Ignored issue absent, its source ran completely | `closed` as above, ignore fields cleared; the `closed` event's `detail` keeps the ignore reason |
| `unignore` | Status restored, ignore fields cleared, `unignored` event. Refused when not ignored (`issues.refuse.not_ignored`) |
| `add` of a text whose manual issue is ignored | The same issue, still ignored |
| `close` on an ignored manual issue | Closed as above; ignore fields cleared, reason in the event's `detail` |
| `undo` of a `close` | Back to the status before it: `open` or `reopened` (closure fields cleared, `reopened` event with reason `undone`), or `ignored` when it was ignored (ignore fields from the closing event's `detail` and the last `ignored` event's time; `ignored` event with reason `undone`) |
| `undo` of an `ignore` | As `unignore`, with an `unignored` event whose reason is `undone` |

The project check passes its uncut problem rows, so a check whose document is cut still closes only
what is really gone.

## `issues.v1`

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"issues.v1"` | |
| `generated_at` | time | |
| `project` | object | `id`: the folder id |
| `error` | object or null | `reason_key` (`issues.error.store`), `reason`; when set, `issues` is `[]` and exit is 1. A screen must not show this as "no issues" |
| `summary` | object | `open`, `reopened`, `ignored`, `closed` (counts by status over every issue of the project, before `--status`); `broken`, `warning` (open and reopened issues by severity; ignored issues are not counted) |
| `issues` | list | By number |
| `trend` | list | The project's recent checks, oldest first (see below); `[]` when none, or when `error` is set. The whole project, whatever `--status` or `--number` |

### `trend[]`

Read from `events`; no table of its own. A check is the group of events one sync wrote (one
transaction, one `at`). Only events a sync writes make a point: the `opened` event of an automatic
issue, a `reopened` event with reason `check_fired`, and a `closed` event with reason `check_passed`
or `value_changed`. A hand-made issue's `opened`, a reopen by `add` (`added_again`), a Mark Fixed
(`marked_fixed`), `note`, `ignored` and `unignored` make no point. A check that changed nothing
writes no event and is not a point. Window: the newest 14 points that are at most 30 days old.

| Field | Type | Meaning |
|---|---|---|
| `checked_at` | time | The check's `at` |
| `opened` | integer | Issues opened or reopened by that check |
| `fixed` | integer | Issues the tool closed in that check (an ignored issue that closed included) |
| `open_total` | integer | Open and reopened issues right after that check, from a replay of every event of the project (ignored issues not counted; person actions before the check included) |

### `issues[]`

| Field | Type | Meaning |
|---|---|---|
| `number` | integer | Per project, from 1, never reused |
| `signature` | string | See above |
| `source`, `rule` | string | See Sources |
| `locale`, `resource`, `key` | string or null | null where the source has none |
| `title_key` | string | Catalog key in `hub/l10n/locales/en/issues.json` (`issues.title.*`) |
| `title_params` | object | Parameters of the title |
| `title` | string | The title in the UI language. For `settings` issues: the rule's plain problem sentence (`health.title.<rule>`) |
| `about` | string or null | `settings` issues: what the problem is, where the title is not enough |
| `fix` | string or null | `settings` issues: one sentence saying what to change and where |
| `fix_choices` | list | `settings` issues the tool can fix itself: the `--choice` ids (`apply`; or `br`, `pt`); `[]` otherwise |
| `severity` | string | `broken`, `warning` |
| `status` | string | `open`, `reopened`, `ignored`, `closed` |
| `origin` | string | `auto`, `manual` |
| `count` | integer | Rows behind the issue (exact) |
| `fix_file` | string or null | `settings` issues whose fix button could only refuse: the project file to edit by hand (`fix` says what to change, `fix_choices` is `[]`) |
| `setup_fix` | object or null | Open `settings` issues of the setup rules (`setup.resource_in_vendored_folder`, `setup.languages_not_listed`, `setup.language_file_missing`): `{op, value, label}`, the one `projconf change` the card's button runs (`point-resource` with `NAME=FILE`, `add-locales` with one tag per line, or `set-locale-lists` with `auto` for `setup.language_lists_unclear`) and the button's words ("Point Resource at lib/l10n", "Add Swedish to This Project"; more than three languages say the count). Worked out from the settings and files as they are now at every list. Null for `setup.language_file_missing` (a translation run creates the file; its `fix` is a sentence), when nothing is left to fix, and for every other issue. Absent from an older tool |
| `translatable` | integer or null | Open `missing` text issues: the texts `run --level missing` takes for that language now; null for every other issue, and when it cannot be counted |
| `samples` | list | At most 20, except `settings.manifest_not_listed`, which keeps every left-out file. `texts`, `unused`, `extra`, `manual`: `{resource, key, line}` (project-relative file, line from 1 or null); `settings`: `{evidence}`; `saved`: `[]` |
| `opened_at` | time | |
| `last_seen_at`, `last_checked_at` | time or null | Last sighting; last time its source ran |
| `closed_at`, `close_reason`, `closed_by` | time, string, string, or null | Set while closed. Reasons: `check_passed`, `value_changed`, `marked_fixed` |
| `note` | string or null | |
| `ignored_at`, `ignored_by`, `ignore_reason` | time, string, string, or null | Set while `ignored` |
| `events` | list or null | With `--number`: `{at, action, reason, actor, detail}` oldest first; otherwise null |

## `issues-change.v1`

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"issues-change.v1"` | |
| `generated_at` | time | |
| `action` | string | `sync`, `add`, `note`, `close`, `ignore`, `unignore`, `undo` |
| `project` | object | `id` |
| `ok` | boolean | false when refused or failed |
| `reason_key`, `reason` | string or null | Set when `ok` is false: `issues.refuse.not_found`, `issues.refuse.auto_close`, `issues.refuse.already_closed`, `issues.refuse.already_ignored`, `issues.refuse.not_ignored`, `issues.refuse.changed_since`, `issues.error.store`, `issues.error.check_file`, `issues.error.check_failed` |
| `changes` | object | `opened`, `reopened`, `closed`, `updated`: issue numbers, ascending (`ignore` and `unignore` list their issue under `updated`) |
| `sources_ran` | list | `sync`: the sources that ran (sorted); `[]` otherwise |
| `issue` | object or null | `add`, `note`, `close`, `ignore`, `unignore`, `undo`: the issue as in `issues[]` (`events` null) |
| `event_id` | integer or null | Additive. `close` and `ignore` that were applied: the id of the event they wrote, which `undo --event` takes back; null otherwise |

## `issues-fix.v1`

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"issues-fix.v1"` | |
| `generated_at`, `project` | | As above |
| `number`, `choice` | integer, string | What was asked |
| `ok` | boolean | false when refused; exit 1 |
| `reason` | string or null | Why, in the UI language |
| `applied` | boolean | true only after `--apply` wrote |
| `changes` | list | `{file, line, before, after}`; `before` null for an added line; `line` null for a change to the whole file (the ARB line-ending fix) |
| `backup` | string or null | The backup folder after `--apply`, also after a write that failed partway |
| `digest` | string or null | A successful `--preview` only: fingerprint of the planned files, for `--apply --expect` |
| `left` | string or null | A step the change leaves to a person, in the UI language; the issue is not fixed until it is taken |
| `backup_run` | string or null | After a successful `--apply`: the run `restore <project> --run ID --apply` undoes, file by file (restore.v1 whole-file run; refused when a file changed since). Null otherwise, or when the Undo record could not be kept |
| `done` | string or null | Additive. After a successful `--apply` of a fix that words its own result (the ARB line-ending fix): the sentence with the count and the next step, in the UI language; null for the others |
| `files` | array of strings | Additive. The project-relative files that fix changed, so the card links each one; empty for the others |

## `issues-fix-all.v1`

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"issues-fix-all.v1"` | |
| `generated_at`, `project` | | As above |
| `ok` | boolean | false when the whole batch is refused (nothing changed, `items` is `[]`); exit 1 |
| `reason` | string or null | Why the batch is refused, in the UI language |
| `applied` | boolean | true after `--apply` changed at least one item |
| `digest` | string or null | A successful `--preview` only: fingerprint of the planned files, items, choices and settings files |
| `backup` | string or null | The backup folder, when project files or the tool's copy of the settings were written |
| `backup_run` | string or null | Additive (UI plan 9.8). After an apply that changed something: the whole-file run (`hub.write.file_undo`) holding every project file the batch wrote and, when a `settings` item changed it, the tool's copy of the settings (a file outside the project). `restore <project> --run ID --apply` puts all of it back, refusing when any file changed since. Null otherwise |
| `items` | list | By issue number: `{number, rule, title, kind, choice, status, reason, changes, settings_files}` |

`kind` is `files` (project files) or `settings` (`settings.manifest_not_listed`: files added to the
tool's copy of the settings). `changes` is as in `issues-fix.v1`; `choice` is the picked or default
id of a `files` item. `status`: `planned` (preview), `fixed`, `unsaved` (added to the tool's copy,
Save to Project still needed), `partial` (a step is left by hand, or only some of the item's files
were written), `failed`, `skipped` (not written; `reason` says why). An issue whose fix could only
refuse is not an item. `--apply` passes the write approval gate once for the batch, backs up every
file (and the tool's copy of the settings, when a `settings` item changes it) in one run before the first write and writes each file atomically; a file that cannot be written does not
stop the others. Exit 1 when the batch is refused or any file or item failed.

## Fixtures

`issues.ok.json` (settings, texts, unused and manual issues, one reopened; a trend of three checks), `.one.json` (`--number`, with
events), `.ignored.json` (an ignored broken issue beside an open warning), `.empty.json`, `.error.json`;
`issues-change.sync.json`, `.add.json`, `.refused.json`, `.ignore.json`.
