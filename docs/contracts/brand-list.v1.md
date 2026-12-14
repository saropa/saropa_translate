# `brand-list.v1`

The stored brand / do-not-translate decisions. A file, not a command output: `brands accept|reject|switch-off|
switch-on|forget` write it and every reader of the brand list (`hub/spans/brand_list.py`) reads it. The commands
that print documents about it are [brand-list-view.v1](brand-list-view.v1.md), [brand-change.v1](brand-change.v1.md)
and [brand-suggestions.v1](brand-suggestions.v1.md).

Location: `<hub root>/settings/brand_list.json`. Hub side only: it never lives in a project's files or in the
English library. `<hub root>` is `--settings-dir` when given, else the `SAROPA_TRANSLATE_SETTINGS_DIR` variable,
else `%LOCALAPPDATA%\saropa-translate`, else `~/.saropa-translate` (`hub.settings.paths.hub_root`).

```json
{"schema": "brand-list.v1",
 "accepted": {"<project>": ["Term"]},
 "rejected": {"<project>": ["Word"]},
 "switched_off": {"*": ["Term"], "<project>": ["Term"]}}
```

| Field | Meaning |
|---|---|
| `schema` | Always `brand-list.v1`. |
| `accepted` | Per project: words the developer kept as written (a suggestion accepted, or a word added by hand). |
| `rejected` | Per project: suggestions refused ("Not a Brand Name"); never offered again for that project. |
| `switched_off` | Shipped words turned off. `*` is every project; a project key is that project only. The `brands` commands write the project key only. |

The project key is the **config name** of the project (`name` in its config; the registry name when the config
does not set one), not the registry name. `brands accept|reject|switch-off|switch-on|forget` resolve it with
`layer_name`, the same name the parser, the checks and the translate run read under. The two are equal for every
project registered today; they can differ only when a project's config sets its own `name`.

Rules of the file:

- A missing, unreadable, non-object or wrongly shaped file reads as empty (the shipped list alone). A reader on the
  translate path never fails on it. A section that is not an object, and list items that are not non-empty text,
  are ignored. Items are trimmed.
- A section is always present when read (`state()`), whatever the file holds.
- A change writes the whole file atomically; a change that finds the word already in the wanted state writes
  nothing. An emptied project list is removed. `accept` removes the word from `rejected` and `reject` removes it
  from `accepted` (one decision per word); `forget` removes it from both.
- A word is refused (exit `2` of the command) when it is empty or holds a control character.
- Words are compared exactly (case and spacing as stored).

## Merge order of the layers

The answer a reader gets (`brand_list.effective(scope, project=..., project_terms=...)`), first to last, repeats
dropped (first position kept):

1. Shipped words of the scope, minus the words switched off for `*` and for the project.
2. Tool-wide: `settings/shared.json`, `shared.do_not_translate`.
3. The project's own: the `project_terms` the caller passes (the config's `dnt_terms`), then the hub-side
   override `settings/projects/<project>.json`, `settings.do_not_translate`. The override file is read only when
   its on-disk name equals the project's name exactly; on a case-insensitive disk a project "Foo" never reads the
   file of a project "foo".
4. Accepted words of the project (`accepted` above).

Layers 2 to 4 apply to the scopes `parser` and `shield` only (the words that are masked before a model call). The
scope `whole_string` (source strings kept identical in every locale) and `kept` (product words the leftover-English
and wrong-script checks skip) take the shipped words alone. The `shield` scope is sorted longest first when a layer
added a word, because a longer word must be masked before a shorter one inside it. `brands list` and the span
parser use the `parser` scope.

## Readers

The span parser and `dnt.count`, the legacy machine-translation shield, the source lint, the old identical-word
checks, the latin-text checks, the saved-translation judge, the handover brief and `brands suggest` all read it
through `hub/spans/brand_list.py`; none keeps its own list. Reads are cached per file and invalidated by the
file's modification time and size.
