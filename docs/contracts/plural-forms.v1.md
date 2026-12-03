# `plural-forms.v1` and `plural-forms-apply.v1`

`translate.py plural_forms <project> --preview --json` and `--apply --json`

Removes the `zero`, `one` or `two` form of a Flutter ARB plural that also holds `=0`, `=1` or `=2`
(check `icu.selector_overlap`), nested plurals included. Only language files; never the English
template. `--apply` writes only into a registered project whose changes are allowed, after a backup,
and changes no other byte of a file.

Exit code: `0` done; `1` a file could not be read or written, or the project may not be written;
`2` unknown project, unreadable settings, or no backup possible.

## `plural-forms.v1`

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"plural-forms.v1"` | |
| `texts` | number | Texts that would change |
| `files` | list of `{resource, locale, texts}` | One row per language file with such texts |

## `plural-forms-apply.v1`

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"plural-forms-apply.v1"` | |
| `texts` | number | Texts changed |
| `files` | list of `{resource, locale, texts}` | Files written |
| `failed` | list of `{resource, reason}` | Files not written |
| `refused` | string or null | Why the project may not be written; then nothing was written |
| `backup` | string or null | Absolute path of the backup folder; null when nothing was written |
