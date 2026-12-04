# `projects-list.v1`

`translate.py projects list --json` (Setup > Settings: the open project's approval, and the developer list). Read only.

Exit `0`; `1` damaged registry (nothing on stdout).

| Field | Type |
|---|---|
| `schema` | `"projects-list.v1"` |
| `projects` | list, registry order: `name`, `path` (absolute), `active`, `migration_approved`, `protected` (booleans; `protected` true means the tool never writes the project, so it can never be allowed), `locales` (list; `[]` means all), `rank` (integer from 1, the owner's priority order; 1 runs first) |

## Fixtures

`projects-list.ok.json`, `projects-list.empty.json`.

## Changing `active` and `locales`

`translate.py projects set-active NAME on|off` and `translate.py projects set-locales NAME [TAG ...]`
(settings UI plan step 8, rows E1 and E3) write only the tool's registry. No tag means every language;
`en` or a value that is not a language tag is refused (exit `1`); an unknown name exits `2`.
