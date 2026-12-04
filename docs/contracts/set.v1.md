# set.v1: `set <project> <key> <locale> ["<value>"] [--remove] [--keep-as-is] --json`

Read by Run > Review (Save Text), for the shared Undo of plan 6b and 9.8. Without `--json` the command prints text lines.

A write that went through (exit 0) prints one document:

```json
{"schema": "set.v1", "project": "my_app", "resource": "lib/l10n/app_de.arb", "key": "save", "locale": "de",
 "changed": true, "removed": false, "backup_run": "set-20261204T140500Z-1a2b3c4d",
 "summary": "Wrote save [de] to lib/l10n/app_de.arb.", "lines": ["Wrote save [de] to lib/l10n/app_de.arb."]}
```

- `changed`: bytes of the translation file changed. `removed`: the value was removed (the app shows English).
- `backup_run`: the run whose backup `restore <project> --run ID --apply` undoes (restore.v1). Null when no bytes
  changed (Keep As Is, the same text again, an override on the current value): there is nothing to put back.
- `summary`: the outcome sentence; `lines`: it and any soft findings.

A refusal (exit 1) and a usage error (exit 2) print their text lines as without `--json`; there is no document.
`--unaccept-finding` writes no catalog file and prints its text line.
