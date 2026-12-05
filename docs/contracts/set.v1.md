# set.v1: `set <project> <key> <locale> ["<value>"] [--remove] [--keep-as-is] [--accept-held [--answer-hash HASH]] --json`

Read by Run > Review (Save Text) and Audit > Problems (Edit, Write by Hand, Remove Translation, Accept as Is), for the
shared Undo of plan 6b and 9.8. Without `--json` the command prints text lines.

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

`--accept-held` (Problems' Accept as Is) takes no value: it writes the answer a run held back with hold code
`plural_singular_kept` (run-dry.v1 `held[].draft`), as an owner write (the singular guard is for engine writes; every
validator still runs). It is refused (exit 1, nothing written) when the text has no such held answer (its newest park
has another hold or none), when `--answer-hash` is given and the newest held answer is not that answer (a later
run parked another one after the screen read the list; Audit > Problems always passes it, the `sha256:` hash of the
UTF-8 answer its card shows, the form of `hub.memory._common.value_hash`), when the English changed since the park
(`source_hash`), or when the text on disk changed since the park. A park with `previous_hash` is judged by that pin; a
park written before that field is judged by the text's provenance history: the newest record at or before the park
must hold the text on disk now and no record may follow the park, and with no record before the park it is refused
with Write by Hand named as the fix. A malformed `--answer-hash`, or one without `--accept-held`, is a usage error
(exit 2). Its `summary` is
"Saved the held answer for <key> [<locale>] in <path>." and `backup_run` names the run Undo restores (with
`--include-protected`, as the owner's own write is protected).

A refusal (exit 1) and a usage error (exit 2) print their text lines as without `--json`; there is no document.
`--unaccept-finding` writes no catalog file and prints its text line.
