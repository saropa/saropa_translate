# `handover.v1`

`translate.py handover <project> plan|make|check|list [--locale TAG ...] [--group G ...] [--part N] [--from-brief ID] [--brief ID] [--backup-root DIR] [--json]`

The backend of "Brief for AI Tool". For the texts a developer cannot fix without reading the language, the
hub makes a brief (one language, one group, at most 40 texts) that the developer hands to an AI coding tool.
The tool edits the language files. A check then says, per text, whether the edit fixed it. Built on
[problems-export.v1](problems-export.v1.md) (the same read of the project, the same rule suggestions) and
undone with [restore.v1](restore.v1.md).

Writes: the backup copies (the hub's backup folder) and the brief folder
`<hub>/handovers/<project>/<brief id>/` (`brief.json`, `brief.md`, `manifest.json`, and `check.json` after a
check). Nothing is written into the project. No model runs.

Exit codes: `0` done; `1` the project cannot be read, or the backup of the listed files failed (no brief is
made then); `2` unknown project or brief, or bad usage.

## Groups

`brand_names`, `placeholders` (placeholders and markup), `untranslated`, `wrong_script`, `labels_lengths`.
A text a fixed rule can repair is left out and counted in `fixable_by_rule`; a text on the known-problems
list is left out and not counted. Missing and unused texts are not problems of these groups. Garbage kinds
other than the label and length checks (loops, leaks) have their own repair and are not briefed. More than 40
texts in one language and group are split into parts, 40 each, in file then key order.

## `plan` -> `handover-plan.v1`

| Field | Meaning |
|---|---|
| `fixable_by_rule` | Texts (file, key and language) a rule can fix; none of them is in a brief |
| `items` | Texts in all briefs |
| `briefs[]` | `group`, `title`, `locale`, `language`, `part`, `parts`, `items` (in this part), `items_in_group` (in all parts of this language and group) |

## `make` -> `handover-make.v1`

Options: `--locale`, `--group`, `--part N` select briefs from the plan (none given: all). `--from-brief ID` makes
one new brief of the texts of brief `ID` that still have a problem now, with the value the AI tool left. `--backup-root DIR`
names the backup folder (default: the tool's own).

Before a brief is returned, every file it lists is copied into the backup folder through
`hub.write.file_undo.start` (one backup run per brief). If that fails, the command stops, exits `1`, and
no brief exists for that part; briefs made before the failure stay valid.

`briefs[]`: `id`, `group`, `title`, `locale`, `language`, `part`, `parts`, `items`, `files[]` (`file`
project-relative, `path` absolute, `items`), `json` and `md` (absolute paths of the saved files), `backup_run`
(the run ID for `restore`), `markdown` (the page to paste). On a failure the document also has `error`
(a plain sentence).

`brief.json` (`handover-brief.v1`) holds: `id`, `generated_at`, `project`, `group`, `title`, `locale`,
`language`, `part`, `parts`, `items_in_group`, `task`, `register`, `glossary` (`term`, `translation` for the
language), `rules` (sentences the AI tool must obey), `brand_terms` (the effective brand list), `script`
(`allowed`, `label`), `how_to_edit`, `verify`, `files[]`, and `items[]`: `id` (the problem ID), `key`, `file`,
`line`, `kind`, `checks`, `detail` (why it fails), `english`, `current`, plus `placeholders` (placeholders group)
and `brand_terms` (brand and untranslated groups).

`manifest.json` (`handover-manifest.v1`) holds what the files had: per file the `sha256` and a hash per key,
per item `id`, `key`, `locale`, `file`, `kind`, `checks`, `english`, `from_value`, and `backup_run`, `backup_root`.

## `check --brief ID` -> `handover-result.v1`

Reads the project again and compares it with the manifest. Writes nothing into the project. When a listed
file changed it records the files' new hashes through `file_undo.finish` on the brief's backup run, which arms
the Undo; `restore <project> --run <backup_run> --apply` is that Undo (it refuses while a file differs from the
recorded hash, so a later change is never lost). Undo is armed at the first check that finds a change and is
withheld if any later edit follows (including the AI's own).

| Field | Meaning |
|---|---|
| `verdict` | `all_fixed`, `some_open`, `nothing_changed` (every text untouched) or `undone` |
| `counts` | `total`, `fixed`, `still_open`, `other_problem`, `untouched`, `key_removed` |
| `summary` | One plain sentence for the card |
| `reasons[]` | `state`, `count`, `text` for each state that has texts |
| `items[]` | `id`, `key`, `locale`, `file`, `was_kind`, `now_kind`, `from_value`, `now_value`, `why_now`, `state`, `next` |
| `files[]` | `file`, `path`, `exists`, `changed`, `keys_removed`, `keys_added` |
| `warnings[]` | `id`, `file`, `path`, `fix` (the `next_actions` id that clears it), `text` |
| `undo` | `available`, `run_id`, `undone`, `reason` (why not available), `command` |
| `next_actions[]` | `id`, `label`, `command` (arguments of `translate.py`, or null), `note`, `path` |
| `meaning_note` | "Checks passed. They cannot confirm the meaning." |

Item states: `fixed` (the text changed, no check reports it), `still_open` (the same kind of problem is
reported), `other_problem` (a different kind is reported now, or the file cannot be read: `now_kind`
`file_unreadable`), `untouched` (the value is as it was), `key_removed` (the key or its file is gone).

Warning ids: `stale` (the English of a listed key changed after the brief was made; fix `followup_brief` while texts are still open, otherwise `open_file`),
`key_removed`, `other_keys_changed` (a text the brief did not list changed or went away), `file_missing`,
`file_unreadable` (each fixed by `undo`, or by `open_file` when Undo is withheld). Every warning's `fix` is an id present in
`next_actions`; an `open_file` fix has an action with the same `path` as the warning. "Other keys" covers every text the file's adapter reads for the
language, not only problem texts.

`next_actions` ids: `followup_brief` (`handover <project> make --from-brief <id>`), `queue_for_next_run`
(no command: queueing marks texts and a run needs the owner's go-ahead), `undo` (the `restore` command),
`open_file` (one per changed file, with `path`), `check_meaning` (no command: runs a model, needs the owner's
go-ahead).

## `list` -> `handover-list.v1`

`briefs[]` newest first: `id`, `group`, `title`, `locale`, `language`, `part`, `parts`, `items`, `generated_at`,
`json`, `md`, `backup_run`, `last_check` (`generated_at`, `verdict`, `counts`, `summary` of the newest check, or null).
