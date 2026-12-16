# `backups.v1`

`translate.py backups [--keep N] [--keep-run PROJECT/RUN_ID ...] [--apply] --json`

Keeps the newest backups of each project and each backup type (every kind the tool makes: `projconf-save`, `levels`, `always-remove`, `duplicate-keys`, `issue-fix` and so on) and removes the older ones (owner ruling: default 5, minimum 1; the saved
number is `shared.backups.keep`, catalog row B63). Without `--apply` nothing is removed and `removed` lists what a pass
would remove. The same pass runs by itself after each backup is made, on the tool's own backup folder only
(`hub.write.backup_retention.after_backup`). Setup > Settings > Backups runs it with `--apply` from Clean Up Old Backups.

Only a whole folder directly inside `<backup root>/<project>/` is removed, and only when its name is one the tool makes
(`<type>-<UTC time>-<8 hex>`, `levels-<action>-<12 hex>` or `always-remove-<12 hex>`) and it holds `manifest.json`. The newest backup of each type of a project and every `--keep-run` run
stay whatever their age. A file that cannot be removed (open in another program) stays, its backup stays listed, and the
file is named in `skipped`; the next pass tries again.

Exit code: `0` done (a skipped file is not a failure); `2` a `--keep-run` value is not `PROJECT/RUN_ID`.

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"backups.v1"` | |
| `applied` | boolean | False for a preview |
| `keep` | number | The number of newest backups kept per project in this pass |
| `folder` | string | The backup root |
| `kept`, `removed` | number | Totals over every project |
| `freed_bytes` | number | Bytes of the files removed (0 for a preview) |
| `skipped` | array | `{run, path, reason}` per file left in place |
| `projects` | array | `{project, folder, kept[], removed[], freed_bytes, skipped[], types}` per project; `types` is `{type: {kept, removed}}` |
| `summary` | string | The sentence a console prints |
