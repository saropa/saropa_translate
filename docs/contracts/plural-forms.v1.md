# `plural-forms.v1` and `plural-forms-apply.v1`

`translate.py plural_forms <project> --preview --json` and `--apply --json`

Removes one form of each `=0`/`zero`, `=1`/`one` or `=2`/`two` pair in a Flutter ARB plural (check
`icu.selector_overlap`), nested plurals included. Which one goes (`write.plural_forms.pair_choice`),
from what a Flutter app shows (gen-l10n keeps the later of a pair; `package:intl` gives each argument
its whole category, `cldr_plurals.FLUTTER_RULE`):

- The keyword, where the language shows it for the `=N` count alone (German `one`; French `one` when
  `=0` is there too). `=N` stays, as the English has it.
- The `=N` form, where the keyword serves more counts (Russian `one`: 21, 31; Bengali, French `one`:
  0) and says the same words as `=N` with the number placeholder where `=N` writes its number
  ("1 file", "{count} file"), or both forms have the same text. The keyword text then reads right for
  every count it is shown for.
- `one` becomes `=0` (`write.plural_forms.zero_split`), where `one` serves exactly 0 and 1 (French,
  Portuguese, Hindi, Bengali, Persian), is worded unlike `=1`, `=1` is worded unlike `other`, and
  the English has `=1` and no `=0`. `=1` is then shown for 1 alone. `=0` keeps the `one` text when
  it writes the count, else it gets the `other` text.
- Neither, where the wider keyword is worded in any other way (it may be plural wording, so `=N` may
  be the only correct singular), where an exact `=N` is worded like `other` and its keyword is not,
  and for an unknown language. Such a
  text is not changed and not counted in `texts`; it is counted in `left` and stays on Problems for a
  hand edit.

Only language files; never the English template. `--apply` writes only into a registered project
whose changes are allowed, after a backup, and changes no other byte of a file.

Exit code: `0` done; `1` a file could not be read or written, or the project may not be written;
`2` unknown project, unreadable settings, or no backup possible.

## `plural-forms.v1`

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"plural-forms.v1"` | |
| `texts` | number | Texts that would change |
| `files` | list of `{resource, locale, texts, values, more}` | One row per language file with such texts. `values`: `{key, before, after}` of its first changes (at most 100 per file and 400 in all); `more`: how many of the file's `texts` are not in `values` |
| `left` | number | Texts with a pair the fix leaves for a hand edit |
| `left_files` | list of `{resource, locale, count, keys}` | One row per language file with such texts; `keys` lists at most 50 |

| `skipped_files` | list of `{resource, locale, key, done, total, seconds, not_started}` | Files left unread because they took longer than `seconds` (30); `not_started` is true for a file never read because three earlier files were left stuck (then `key` is empty, `done` 0); `key` is the text it stopped in, `done` of `total` texts were finished. The other files are still counted |

`values`, `more`, `left`, `left_files` and `skipped_files` were added later in v1; a reader must accept a document
without them.

Without `--json` the console lists every change in full, before and after, then the files with texts
left for a hand edit and what to do with them.

## `plural-forms-apply.v1`

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"plural-forms-apply.v1"` | |
| `texts` | number | Texts changed |
| `files` | list of `{resource, locale, texts}` | Files written |
| `failed` | list of `{resource, reason}` | Files not written |
| `refused` | string or null | Why the project may not be written; then nothing was written |
| `backup` | string or null | Absolute path of the backup folder; null when nothing was written |
| `skipped_files` | list | As in `plural-forms.v1`: files not read because they took too long (absent from an older tool) |
| `backup_run` | string or null | The whole-file run Undo restores (`restore <project> --run ID --apply`); it refuses when a written file changed since. Null when nothing was written or the record of what the apply left could not be kept (no Undo then) |
