# projects-status.v1

Printed by `projects status --json`. One row per registered project for Translate > Status, in the owner's priority order. Read only: it opens what each project check saved and looks up the newest files; nothing is checked, scanned or translated.

| Field | Type | Meaning |
|---|---|---|
| `schema` | string | `projects-status.v1` |
| `projects[].name`, `path` | string | The registry entry |
| `projects[].found` | boolean | False when the folder is gone |
| `projects[].coverage` | object or null | The one count of the last good check (below); null when never counted |
| `projects[].checked_at` | string or null | When that count was saved |
| `projects[].config`, `log`, `report`, `handover` | string or null | Newest file of each kind; null when there is nothing to open |
| `projects[].rule_run` | string or null | The newest backup run of the background helper's rule-made English that was not undone (`restore <project> --run ID --apply`) |

`coverage`, also in [project-check.v1.md](project-check.v1.md): `{all, done, broken, missing, left, next, warnings, pct, unreadable}`. A translation is one text in one language: done (passes every must-pass check; a warning still counts), broken or missing. `missing` includes the regional texts the spelling rules still owe. `left = broken + missing`. `next` is `{translate, rules, by_hand}`, the sums of the languages' own (project-check.v1), and adds up to `left`; null when one language's is not known, absent from an older tool. `pct = done * 100 // all`, at most 99 while a language file is unreadable, null when `all` is 0. Review never changes it.
