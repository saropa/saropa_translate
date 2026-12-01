# `issues.v1` and `issues-change.v1`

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
| `schema_version` | One row, the layout version (`1`). A database without it, or with another version, is refused |
| `counters` | Next issue number per project. Numbers are never reused |
| `issues` | One row per (project, signature); fields below, plus `watch_value` (a hand-made issue's text value when it was added; never printed) |
| `events` | Append-only history per issue: `at`, `action` (`opened`, `closed`, `reopened`, `note`), `reason`, `actor`, `detail` |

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
| Its source ran but its list was cut (`problems_truncated` when read from a file; `extra_keys.count` larger than its items), or its settings rule crashed | Unchanged |
| Closed issue's signature seen again | `reopened` under the same number, closure fields cleared, `reopened` event (`check_fired`) |
| Manual issue: a check fires on its text | Stays open (`last_seen_at`); a closed one is reopened (`check_fired`) |
| Manual issue: no check fires, value differs from when it was added | `closed`, `close_reason` `value_changed`, `closed_by` `tool` |
| Manual issue: value cannot be read | Unchanged. Added before its value could be read: the value is recorded on the next check |
| `close` on a manual issue | `closed`, `close_reason` `marked_fixed`, `closed_by` the `--by` value |
| `add` of a text with an open manual issue | The same issue; no duplicate |
| `add` of a text whose manual issue is closed | `reopened` (`added_again`) |

The project check passes its uncut problem rows, so a check whose document is cut still closes only
what is really gone.

## `issues.v1`

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"issues.v1"` | |
| `generated_at` | time | |
| `project` | object | `id`: the folder id |
| `error` | object or null | `reason_key` (`issues.error.store`), `reason`; when set, `issues` is `[]` and exit is 1. A screen must not show this as "no issues" |
| `summary` | object | `open`, `reopened`, `closed` (counts by status over every issue of the project, before `--status`); `broken`, `warning` (open and reopened issues by severity) |
| `issues` | list | By number |

### `issues[]`

| Field | Type | Meaning |
|---|---|---|
| `number` | integer | Per project, from 1, never reused |
| `signature` | string | See above |
| `source`, `rule` | string | See Sources |
| `locale`, `resource`, `key` | string or null | null where the source has none |
| `title_key` | string | Catalog key in `hub/l10n/locales/en/issues.json` (`issues.title.*`) |
| `title_params` | object | Parameters of the title |
| `title` | string | The title in the UI language |
| `severity` | string | `broken`, `warning` |
| `status` | string | `open`, `reopened`, `closed` |
| `origin` | string | `auto`, `manual` |
| `count` | integer | Rows behind the issue (exact) |
| `samples` | list | At most 20. `texts`, `unused`, `extra`, `manual`: `{resource, key, line}` (project-relative file, line from 1 or null); `settings`: `{evidence}`; `saved`: `[]` |
| `opened_at` | time | |
| `last_seen_at`, `last_checked_at` | time or null | Last sighting; last time its source ran |
| `closed_at`, `close_reason`, `closed_by` | time, string, string, or null | Set while closed. Reasons: `check_passed`, `value_changed`, `marked_fixed` |
| `note` | string or null | |
| `events` | list or null | With `--number`: `{at, action, reason, actor, detail}` oldest first; otherwise null |

## `issues-change.v1`

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"issues-change.v1"` | |
| `generated_at` | time | |
| `action` | string | `sync`, `add`, `note`, `close` |
| `project` | object | `id` |
| `ok` | boolean | false when refused or failed |
| `reason_key`, `reason` | string or null | Set when `ok` is false: `issues.refuse.not_found`, `issues.refuse.auto_close`, `issues.refuse.already_closed`, `issues.error.store`, `issues.error.check_file`, `issues.error.check_failed` |
| `changes` | object | `opened`, `reopened`, `closed`, `updated`: issue numbers, ascending |
| `sources_ran` | list | `sync`: the sources that ran (sorted); `[]` otherwise |
| `issue` | object or null | `add`, `note`, `close`: the issue as in `issues[]` (`events` null) |

## Fixtures

`issues.ok.json` (settings, texts, unused and manual issues, one reopened), `.one.json` (`--number`, with
events), `.empty.json`, `.error.json`; `issues-change.sync.json`, `.add.json`, `.refused.json`.
