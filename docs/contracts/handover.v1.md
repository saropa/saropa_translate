# `handover.v1`

`translate.py handover <project> plan|make|check|list [--locale TAG ...] [--group G ...] [--part N] [--from-brief ID] [--root-run RUN] [--combined] [--brief ID] [--backup-root DIR] [--json]`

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

`--from-brief ID` exits `2` with a plain sentence when brief `ID` was undone (its chain's first run, or for an older
record its own run, has the `undone.json` marker): the texts are back as before the brief and a follow-up would
describe an edit that no longer exists. `--root-run RUN` makes the new brief join the Undo chain whose first run is
`RUN` (the `backup_run` of the first brief): the manifest gets `root_run: RUN`, so `check` names `RUN` as the Undo and
a re-made brief (Try Again, Fix This Language Again) keeps one Undo with the first one. `RUN` must be an existing,
not undone backup run of the project under the backup root that holds a copy of every file the new brief lists, otherwise the command exits `2` and makes nothing. It
combines with `--from-brief` (the explicit `RUN` wins as `root_run`); without `--from-brief` the manifest has
`root_run` but no `follow_up_of`.

Before a brief is returned, every file it lists is copied into the backup folder through
`hub.write.file_undo.start` (one backup run per brief). If that fails, the command stops, exits `1`, and
no brief exists for that part; briefs made before the failure stay valid.

`make --combined` also writes one Markdown file holding every brief made (a heading line, then each brief, parted by a rule) into the project's briefs folder and names it in `combined` (absent when not asked or no brief was made). Each brief keeps its own id, so `check --brief ID` is unchanged.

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
A follow-up brief (`make --from-brief`) also has `follow_up_of` (the id of the brief it follows) and `root_run` (the
backup run of the FIRST brief of the chain); a first brief has neither (`make --root-run` writes `root_run` alone).
The chain has one Undo: `root_run`. Fallback for a manifest without `root_run` (made before chains existed): the hub
treats it as a chain of one and its Undo is its own `backup_run`; it is never guessed to belong to another brief.

## `check --brief ID` -> `handover-result.v1`

Reads the project again and compares it with the manifest. Writes nothing into the project. When a listed
file changed it records the files' new hashes through `file_undo.finish` on the brief's backup run, which arms
the Undo; `restore <project> --run <backup_run> --apply` is that Undo (it refuses while a file differs from the
recorded hash, so a later change is never lost). Undo is armed at the first check that finds a change and is
withheld if any later edit follows (including the AI's own).

Follow-up chain (a manifest with `root_run`): the chain shares ONE Undo record, the first brief's run, and
`undo.run_id` and `undo.command` always name it (never the follow-up's own run, which holds only the state after
round one). A follow-up's own check records its files' hashes once, at its first check that finds a change (as for
a first brief). At each check the first run's recorded hashes advance for a file only when ALL hold: the file changed since this
brief was made, its hash in this brief's manifest equals the first run's recorded hash (it was at the attributed
state when the brief was made), and its current hash equals the hash that brief's own check recorded (a round-two
edit attributed to the chain). A hand edit made before the follow-up was made fails the second condition, so `restore --run <root_run>
--apply` accepts it and puts back the state before any AI edit. A file whose hash matches neither state is a hand
edit (or an AI edit after the brief's check): Undo is withheld (`available` false) with a plain `reason`, an
`edited_after_check` warning names the file, and the edit is never overwritten. When the first run's record cannot be used nothing can be attributed: `available` is false with a plain
`reason` that says which case it is (the first brief was never checked; its backup folder is gone; its record is
unreadable), never a button `restore` would refuse. The reasons carry no raw exception text and no path. Each
such case and each `edited_after_check` set adds a warning with id `undo_record` (record cases) or `undo_backup`
(drift case), empty `file`, `fix` `open_folder` and `path` the backup run folder (the nearest existing folder when it
is gone); the backup folder is therefore always a clickable action. `undone` is true when the first run (or this brief's own run) was undone. A follow-up made before
this rule has no `root_run` and is treated as a chain of one.

First run never checked (typical for a brief re-made with `--root-run` before Check Result ran on the first brief, or a follow-up of an unchecked brief): the first run has no `written.json`. The first check of the new brief that finds a change records the current hashes of its files into the first run (the same rule as a first brief's first check; files the first run holds no backup copy of are left out), so Undo is offered, names the first run and restores the state before the first brief's edit; later checks compare with that record. A hand edit made before that first check is attributed to the AI tool, as it is for any first brief. Until a change is found there is nothing to record: `available` is false and `reason` says to let the AI tool edit and then choose Check Result (warning `undo_record`, fix `open_folder`).

Fallback for `make --from-brief` on a brief without `root_run` (made before chains existed): the new brief's `root_run` is the old brief's own `backup_run` (a chain of one). This is the same value `list` reports as that brief's `root_run`, which is what the extension passes back, so hub and extension agree; an explicit `--root-run` wins.

| Field | Meaning |
|---|---|
| `verdict` | `all_fixed`, `some_open`, `nothing_changed` (every text untouched) or `undone` |
| `counts` | `total`, `fixed`, `still_open`, `other_problem`, `untouched`, `key_removed` |
| `summary` | One plain sentence for the card |
| `reasons[]` | `state`, `count`, `text` for each state that has texts |
| `items[]` | `id`, `key`, `locale`, `file`, `was_kind`, `now_kind`, `from_value`, `now_value`, `why_now`, `detail` (the tool's raw message for a log, empty unless the file cannot be read), `state`, `next` |
| `files[]` | `file`, `path`, `exists`, `changed`, `keys_removed`, `keys_added` |
| `warnings[]` | `id`, `file`, `path`, `fix` (the `next_actions` id that clears it), `text`, `detail` (raw message for a log; never shown as prose) |
| `undo` | `available`, `run_id`, `undone`, `reason` (why not available), `reason_code` (the reason's id: `done`, `nothing`, `record`, `edited_since`, `chain_own_gone`, `chain_gone`, `chain_unchecked`, `chain_record`; null when available), `command` |
| `next_actions[]` | `id`, `label`, `command` (arguments of `translate.py`, or null), `note`, `path` |
| `meaning_note` | "Checks passed. They cannot confirm the meaning." |

Item states: `fixed` (the text changed, no check reports it), `still_open` (the same kind of problem is
reported), `other_problem` (a different kind is reported now, or the file cannot be read: `now_kind`
`file_unreadable`), `untouched` (the value is as it was), `key_removed` (the key or its file is gone).

Warning ids: `stale` (the English of a listed key changed after the brief was made; fix `followup_brief` while texts are still open, otherwise `open_file`),
`key_removed`, `other_keys_changed` (a text the brief did not list changed or went away), `file_missing`,
`file_unreadable` (each fixed by `undo`, or by `open_file` when Undo is withheld), `edited_after_check`
(`open_file`), `undo_record` and `undo_backup` (`open_folder`, the backup run folder; `file` is empty). A warning whose file no longer exists never names `open_file` (opening it cannot work): its fix is
`open_folder` and the warning's `path` is then the nearest existing folder that held the file. Every warning's `fix`
is an id present in `next_actions`; an `open_file` or `open_folder` fix has an action with the same `path` as the
warning. The screen must draw a button for every `next_actions` id, `open_folder` included (rule 7.11). "Other keys" covers every text the file's adapter reads for the
language, not only problem texts.

`next_actions` ids: `followup_brief` (`handover <project> make --from-brief <id>`), `queue_for_next_run`
(no command: queueing marks texts and a run needs the owner's go-ahead), `undo` (the `restore` command),
`open_file` (one per changed file, with `path`), `open_folder` (a folder, with `path`: the fix of a warning about a
deleted file), `check_meaning` (no command: runs a model, needs the owner's
go-ahead).

## `list` -> `handover-list.v1`

`briefs[]` newest first: `id`, `group`, `title`, `locale`, `language`, `part`, `parts`, `items`, `generated_at`,
`json`, `md`, `backup_run`, `root_run`, `last_check` (`generated_at`, `verdict`, `counts`, `summary` of the newest check, or null).

`root_run` is the run `check` names as the brief's Undo (`undo.run_id`): the manifest's `root_run` when present, otherwise the brief's own `backup_run`. A client that remembers a brief after a reload must take its Undo run from `root_run`, never from `backup_run`.
