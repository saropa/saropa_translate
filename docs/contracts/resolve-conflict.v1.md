# `resolve-conflict.v1`

`translate.py resolve_conflict <project> --file PATH --json` (writes nothing) and `... --apply --json` (writes).

A JSON language file (`.arb`, `.json`) left with git merge-conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`) is not
JSON (`adapters.base.ConflictMarkersError`). The audit, the project check (`broken_files`) and the run report that
one file and go on with the other languages. This command resolves it (`hub.write.conflict_markers`). For each
conflict block, a text and its `@key` metadata are one group:

- a group only one side has is kept; a group both sides have alike is kept once;
- a group the sides differ in keeps the side whose value is not empty and passes the tool's checks (placeholders
  match English, not a copy of English, no loop or wrong-script finding);
- when both pass and only one is a copy of English, the other is kept;
- otherwise (both pass and differ, neither passes, or only the `@` notes differ) the first side is kept, the side of
  the file's own branch ("ours"), and the text is listed in `needs_person` with both versions.

Only the character range of each block is rewritten; every other byte stays. The merged file must read as every
reader reads it (a text that would be listed twice, a missing comma outside the block or a block that is not made of
whole texts is refused, nothing written). Never the English file and never a path the project settings do not list.
`--apply` writes only into a registered project whose changes are allowed, after a whole-file backup;
`restore <project> --run <backup_run> --apply` undoes it while the file is unchanged since. The git merge itself is
not touched: the person finishes or aborts it and stages the file. No model runs.

Exit code: `0` done (also when there was no marker); `1` refused or not written; `2` unknown project or unreadable
settings.

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"resolve-conflict.v1"` | |
| `file` | string | The language file, relative to the project folder |
| `locale` | string or null | Its language; null when the file was refused before it was found |
| `applied` | boolean | `--apply` was given |
| `written` | boolean | The file was changed |
| `blocks` | integer | Conflict blocks in the file |
| `decided` | list | Every text the sides differed in: `{key, chosen, reason, ours, theirs, english, line}`; `chosen` is `"ours"` or `"theirs"` |
| `needs_person` | list | The `decided` rows whose `reason` is not empty: `"tie"` (both pass and differ), `"neither"` (neither passes), `"notes"` (only the `@` notes differ). The first side was kept; both versions are shown |
| `only_ours`, `only_theirs` | integer | Texts only one side had (kept) |
| `same` | integer | Texts both sides had alike (kept once) |
| `refused` | string or null | Why nothing was written |
| `backup` | string or null | Absolute path of the backup folder |
| `backup_run` | string or null | The run Undo restores; null when nothing was written or the record could not be kept |
