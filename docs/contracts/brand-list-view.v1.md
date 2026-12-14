# `brand-list-view.v1`

`translate.py brands list <project> [--json]`

The layers of the brand list for one project, read only. With `--json` one document (below); without it, plain
lines: a head with the number of words kept as written, then one line each for accepted, project, and tool-wide
words when there are any, the switched-off built-in words, and the number of built-in words still on. Built from
the stored decisions ([brand-list.v1](brand-list.v1.md)). Writes nothing. No model runs.

Exit codes: `0` done; `1` the project's config cannot be read (the reason is printed on stderr, nothing on
stdout); `2` unknown project, or bad usage.

## Document

| Field | Meaning |
|---|---|
| `schema` | `brand-list-view.v1` |
| `project` | The config name of the project (the name the layers are stored under, see [brand-list.v1](brand-list.v1.md)) |
| `shipped[]` | Each built-in word once, in table order: `term`, `off` |
| `tool_wide` | The `shared.do_not_translate` words |
| `project_terms` | The config's `dnt_terms` |
| `accepted` | Words accepted for this project |
| `rejected` | Words refused for this project |
| `effective` | The answer of the `parser` scope: the words masked before translation and checked afterwards. It is the full merge of [brand-list.v1](brand-list.v1.md), so it also holds the project's hub-side override words, which no other field lists |

`shipped[].off` is `"project"` when switched off for this project, `"all"` when switched off for every project
(only a hand-edited file holds that), otherwise `null`; project wins when both hold. A built-in word several scopes
share is one row.

## How the screen consumes it

The Brand words screen (`extension/src/checks/kinds/brands.ts`, `extension/src/screens/tabs/brandWords.ts`, and
`dashboard/js/screens/tabs/brandWords.js`) runs `brands list <folder> --json` as the `brands` check when the page
opens and after every change. It accepts a document only when `schema` is `brand-list-view.v1` and `shipped` and
`effective` are lists; anything else is shown as "could not be read". Built-in words get a switch (`switch-off` /
`switch-on`), `accepted` words an x (`forget`), and `effective.length` is the count the page states.
