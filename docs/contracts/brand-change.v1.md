# `brand-change.v1`

`translate.py brands accept|reject|switch-off|switch-on|forget <project> WORD [WORD ...] [--json]`

The five commands that change the stored decisions ([brand-list.v1](brand-list.v1.md)). They write only the hub's
decision file, never the project. No model runs.

| Action | Effect on the project's decisions |
|---|---|
| `accept` | The word is kept as written; it leaves `rejected`. Also how a developer adds a word of their own |
| `reject` | The word is not a brand name and is not suggested again; it leaves `accepted` |
| `switch-off` | A built-in word is switched off for this project only (never for every project) |
| `switch-on` | Undo of `switch-off` |
| `forget` | The word leaves both `accepted` and `rejected`: undecided, suggested again. The Undo of `accept` and `reject` |

Words are applied one at a time, in the order given. Without `--json` each word prints one plain line (a change
line, or a "nothing changed" line when the word was already in the wanted state). With `--json` exactly one
document (below) is printed after all words, and nothing else on stdout.

Exit codes: `0` done (also when nothing changed); `2` unknown project, bad usage, or a word the store refuses
(empty, or a control character): the reason is on stderr, no JSON is printed, and words before it stay changed.

## Document

| Field | Meaning |
|---|---|
| `schema` | `brand-change.v1` |
| `project` | The config name the change was stored under ([brand-list.v1](brand-list.v1.md)) |
| `action` | The action as typed (`accept`, `reject`, `switch-off`, `switch-on`, `forget`) |
| `results[]` | One row per word in the order given: `term` (trimmed), `changed` |

`changed` is `true` when the stored file changed and `false` when the word was already in the wanted state.

## How the screen consumes it

`brandWords.ts` runs `brands <action> <folder> --json -- <word>` per click and reads the row for that word. A
document whose `schema` is not `brand-change.v1`, or a failed run, shows an error in the row. It offers Undo
(`forget` after `accept` or `reject`; `switch-on` after `switch-off`) only when `changed` is `true`: a word that
was already decided before the click is reported as "nothing changed" and has no Undo, so an Undo never removes a
decision the click did not make. After every run the page reads [brand-list-view.v1](brand-list-view.v1.md) and
[brand-suggestions.v1](brand-suggestions.v1.md) again.
