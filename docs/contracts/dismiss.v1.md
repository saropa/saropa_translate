# dismiss.v1: `findings accept|unaccept <folder> (--all | --select FILE) --format json`

Read by Audit > Problems for the suspicious short label warnings. `accept` needs `--reason`.

```json
{"schema": "dismiss.v1", "action": "accept", "check": "label.suspicious", "count": 1, "stored": "project",
 "items": [{"resource": "lib/l10n/app_de.arb", "key": "ok", "locale": "de"}],
 "summary": "Short label warnings dismissed: 1."}
```

`items` are the texts changed by this call. `stored` is `project`
(`.saropa-translate/protected.jsonl`) or `tool` (the tool's data folder, for a read-only project).
A dismissal holds for the exact translated text; a changed text warns again. Exit codes: 0 done,
1 unreadable project or store, 2 usage.
