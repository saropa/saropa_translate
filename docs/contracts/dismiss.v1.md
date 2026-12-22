# dismiss.v1: `findings accept|unaccept <folder> (--all | --select FILE) --format json`

Read by Audit > Problems for the suspicious short label warnings. `accept` needs `--reason`.

```json
{"schema": "dismiss.v1", "action": "accept", "check": "label.suspicious", "count": 1, "stored": "project",
 "items": [{"resource": "lib/l10n/app_de.arb", "key": "ok", "locale": "de"}],
 "summary": "Short label warnings dismissed: 1."}
```

`items` are the texts changed by this call. `stored` is `project`
(`.saropa/translate/protected.jsonl`) or `tool` (the tool's data folder, for a read-only project).
A dismissal holds for the exact translated text; a changed text warns again. Exit codes: 0 done,
1 unreadable project or store, 2 usage.

## Keep All for a rule code (additive)

`--kind english_left|garbage|short_label` keeps every validator finding of that kind as it is
(`short_label` is the old `--check label.suspicious`), optionally narrowed with `--locale TAG`
(repeatable). Each text is recorded with its own check ids, so the document adds `kind` (null
without `--kind`), sets `check` to null for a whole kind, and names the id on each item:
`{"resource", "key", "locale", "check": "english.leftover"}`. Undo is `findings unaccept
--select FILE --check ID`, one run per id (`--check` takes any check id); no translation file changes either way.

A `--kind` accept that records something also adds `backup_run`: the whole-file backup run of `protected.jsonl` taken before the write (null when nothing was recorded or the run could not be recorded). `restore <project> --run ID --apply` puts the file back as it was (removing it when it did not exist), and refuses when the file changed since. No backup, no write: when the copy cannot be made the command fails with nothing kept.
