# restore.v1: `restore <project> [--run ID] [--apply] --json`

Read by Run > Review (Restore From Backup). Usage errors exit 2 with nothing on stdout.

## Without `--run`: the runs that have a backup, newest first (exit 0)

```json
{"schema": "restore.v1", "project": "my_app",
 "runs": [{"run": "restore-20261130T140500Z-1a2b3c4d", "saved_at": "2026-11-30T14:05:00+00:00",
           "files": ["lib/l10n/app_de.arb"]}]}
```

## With `--run ID`: the preview, nothing written (exit 0)

```json
{"schema": "restore.v1", "project": "my_app", "run": "r1",
 "items": [{"resource": "lib/l10n/app_de.arb", "key": "save", "locale": "de", "status": "ready",
            "current": "Sichern", "before": "Speichern"}],
 "refused": null}
```

`status`: `ready`, `same`, `changed` (changed since the run: left alone), `protected` (needs
`--include-protected`), `gone`, `bad_backup`. `before` null: the run added the text. `refused` is the
sentence saying why `--apply` would be refused, or null.

## With `--apply` (exit 1 when something could not be restored)

`{"schema": "restore.v1", "project", "run", "restore_run", "restored": n, "skipped": n,
"refused": [{"key", "locale", "reason"}], "verify": [], "summary": "one sentence"}`. With nothing to
restore, only `restored`, `skipped` and `summary`.
