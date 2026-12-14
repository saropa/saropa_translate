# `brand-suggestions.v1`

`translate.py brands suggest <project> [--json] [--min-count N] [--limit N]`

Candidate brand and do-not-translate words found in the project's English source texts, ranked. Read only:
reads the English files through the adapters, writes nothing, runs no model. The developer's decision is stored by
`brands accept` / `brands reject` ([brand-change.v1](brand-change.v1.md), [brand-list.v1](brand-list.v1.md)).
`--min-count` (default `3`) is the fewest distinct texts a word must appear in; `--limit` (default `50`; `0` is
no limit) caps the list.

Without `--json`: a head with the number of candidates and texts scanned, one line per candidate (word, uses,
kind, first example), and a hint for the next step; or one line saying nothing was found.

Exit codes: `0` done (also with no candidates); `1` the project's config cannot be read, or a resource has no
English file to scan (the reason is on stderr, nothing on stdout); `2` unknown project, or bad usage.

## Document

| Field | Meaning |
|---|---|
| `schema` | `brand-suggestions.v1` |
| `project` | The config name of the project (the name the decisions are stored under) |
| `strings` | English texts scanned (each English file once; a file that cannot be read is skipped) |
| `min_count` | The threshold used |
| `suggestions[]` | `term`, `kind`, `shape`, `count`, `examples`, `keys` |

Suggestion fields: `kind` is `identifier` (the shape says it is not a word of any language: CamelCase, ALLCAPS,
dotted, underscore, a digit after a letter, a slash name) or `capitalized` (a capitalized word in the middle of
prose, at least four letters, never written in lower case anywhere, in at least two different texts). `shape` is
one of `camel`, `allcaps`, `underscore`, `dotted`, `digit`, `slash` (identifiers) or `capitalized`. `count` is the number of distinct texts using the term.
`examples` are up to 3 of those texts, whitespace collapsed and cut to 120 characters. `keys` are up to 5
`<file>:<key>` references. Order: identifiers first, then by `count` descending, then by `term`.

A word on the effective list of any scope except `whole_string`, a word inside a longer listed word, and a word
rejected for the project is never offered.

## How the screen consumes it

The `brands` check runs it with `--json` next to [brand-list-view.v1](brand-list-view.v1.md) and accepts it only
when `schema` is `brand-suggestions.v1` and `suggestions` is a list; the "Suggested brand names" card shows one
row per suggestion (word, `count`, first example) with Keep in English (`accept`) and Not a Brand Name (`reject`).
A decided row stays in place with its outcome line and Undo ([brand-change.v1](brand-change.v1.md)).
