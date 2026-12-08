# `duplicate-keys.v1`

`translate.py duplicate_keys <project> --file PATH --json` (writes nothing) and `... --apply --json` (writes).

A JSON language file (`.arb`, `.json`) that lists one key twice in its top-level object cannot be read
(`adapters.base.DuplicateKeysError`, cause `duplicate_keys`); the run, its count, Repair and the level list skip
that language (cause `languages_skipped`). This command fixes the file (`hub.write.duplicate_keys`):

- every copy of a key has the same value: the first copy is kept, the later ones are removed (`collapsed`);
- the copies differ: every copy is removed (`removed`), with the `@key` metadata of that key (`meta_removed`), so
  the text reads as missing and the next run translates it again.

Each removed member's exact character range is cut out; every other byte of the file stays as it was. The result
must parse as every reader parses it (a duplicate nested inside a value is refused, nothing written). Never the
English file and never a path the project settings do not list. `--apply` writes only into a registered project
whose changes are allowed, after a whole-file backup; `restore <project> --run <backup_run> --apply` undoes it
while the file is unchanged since. No model runs.

Exit code: `0` done (also when there was nothing to remove); `1` refused or not written; `2` unknown project or
unreadable settings.

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"duplicate-keys.v1"` | |
| `file` | string | The language file, relative to the project folder |
| `locale` | string or null | Its language; null when the file was refused before it was found |
| `applied` | boolean | `--apply` was given |
| `written` | boolean | The file was changed |
| `collapsed` | list of strings | Keys kept once (all copies agreed) |
| `removed` | list of strings | Keys removed everywhere (copies differed); translated again on the next run |
| `meta_removed` | list of strings | `@key` entries removed with them |
| `refused` | string or null | Why nothing was written (the English file, an unknown file, a file changed meanwhile, no backup, not allowed) |
| `backup` | string or null | Absolute path of the backup folder |
| `backup_run` | string or null | The run Undo restores; null when nothing was written or the record could not be kept |
