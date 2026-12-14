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
 "refused": null, "created": ["lib/l10n/app_en_GB.arb"]}
```

`created` (additive, plan 9.8): locale files the run created that are in the project now (empty without
`--run` filters only). `--apply` removes each one that holds no value after the texts are put back.

`status`: `ready`, `same`, `changed` (changed since the run: left alone), `protected` (needs
`--include-protected`), `gone`, `bad_backup`. `before` null: the run added the text. `refused` is the
sentence saying why `--apply` would be refused, or null.

## With `--apply` (exit 1 when something could not be restored)

`{"schema": "restore.v1", "project", "run", "restore_run", "restored": n, "skipped": n,
"refused": [{"key", "locale", "reason"}], "verify": [], "summary": "one sentence"}`. With nothing to
restore, only `restored`, `skipped` and `summary`. When nothing was restored because every text changed after
the run (each skipped item is `changed` or `gone`), the document adds `"refused_reason": "changed"` and the
summary says that Undo never overwrites a later change (the screens' shared Undo then withdraws its button).
`removed_files` and `kept_files` (additive, plan 9.8): created files removed again, and created files kept because
they hold values written after the run (the summary then names them too; not a failure).

## Dropped singular wording (`--run ID --singular`, `kind: "singular"`)

Read by Run > Review (Restore Dropped Singular Wording, inside Restore From Backup). The preview (no `--apply`):
`{"schema": "restore.v1", "project", "run", "kind": "singular", "items": [{"resource", "key", "locale", "current",
"after"}], "needs_words": [{"resource", "key", "locale", "reason"}], "refused": null}`. `items` are the texts the
apply would write; `needs_words` are texts that lost singular wording, have no digit to turn into the count, and sit in a form Flutter
also shows for other counts (the `one` keyword, or an exact `=1` that spreads, such as French 0 or Russian 21), so a
person writes words that fit those counts. A no-digit old text going into an exact `=1` shown for its own count alone
is restored word for word and is an `items` entry. The screen draws the card only when either list has an entry. `--apply` answers
`{"kind": "singular", "restore_run", "restored": n, "needs_words", "refused": [...], "verify": [], "summary"}`;
`restore_run` is the run the screen's Undo takes back (`restore --run <restore_run> --apply`).

## Whole-file runs (`kind: "files"`)

A run that replaced whole files (the Flutter text list, `manifest --json` names it in `backup_run`) has a
`written.json` beside its backup and is undone file by file (`hub.write.file_undo`). `--key`, `--locale` and
`--resource` do not apply. Preview and `--apply` print:

`{"schema": "restore.v1", "project", "run", "kind": "files", "files": ["assets/l10n/manifest.json"],
"restored": n, "refused_reason": null, "changed": [], "summary": "one sentence"}`, and in the preview also
`"refused"` (the write-gate sentence or null).

Save to Project (`projconf save`, `backup_run` in project-config-save.v1) is a whole-file run that also changes a file outside the
project, the tool's copy of the settings: `files` and `changed` name it by its full path.

`refused_reason`: null (done, or the preview found nothing in the way), `changed` (a file differs from what the
run left; `changed` lists them; nothing is written), `already` (this run was undone before), `bad_backup` (a
copy is missing or unreadable; nothing is written). A file that already holds its state from before the run (an Undo that
failed part-way) is not counted as `changed`, so trying again completes the Undo. A path in the record that leaves
the project folder is refused (exit 2). Exit 1 when `refused_reason` is set; 2 for a refused write
gate on `--apply` (nothing on stdout).
