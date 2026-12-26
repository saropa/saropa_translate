# `repair.v1`

`translate.py repair <project> --preview --json [--select FILE] [--locale TAG ...]`

What could be repaired safely, without a model. Writes nothing.

`--select FILE`: a UTF-8 JSON list of strings, each a problem id (`p-...`, from
[project-check.v1](project-check.v1.md)) or a repair id (`r-...`). Only those are considered.
Without it, every problem. `--locale` narrows to languages.

Exit code: `0` (also when nothing can be repaired); `1` a file cannot be read; `2` unknown project or
unreadable select file. For `1` and `2` nothing is on stdout.

## Document

| Field | Type |
|---|---|
| `schema` | `"repair.v1"` |
| `repairs` | list |
| `skipped` | list of `{problem_id, reason_key, reason, resource, key, locale}` |
| `unreadable` | list of `{locale, resource, file, code, detail, key?}` Additive (absent from older tools, which failed instead): language files that cannot be read, left out while the other languages are worked on; same rows as run-dry.v1 `unreadable`. The command also sends the `languages_skipped` cause |
| `retranslate` | list of `{resource, key, locale}`. Additive, whole-project preview only (no `--select`); `--locale` narrows it: the texts a Retranslate run (`run --level failed`) would send once the safe fixes in `repairs` are written. Built from the run's own plan (held texts, accepted findings and rule-skipped languages left out; texts with only a suggestion included), so the count shown and the texts sent agree |
| `retranslate_error` | string. Present instead of `retranslate` when the run's plan could not be built; the retranslation count is then unknown |

### `repairs[]`

| Field | Type | Meaning |
|---|---|---|
| `id` | string | `"r-"` + first 16 hex of SHA-256 over `problem_id`, `kind`, `after` joined with U+001F. A changed text gives a new id |
| `problem_id` | string | The project-check problem it fixes |
| `kind` | string | `restore_placeholder_name`, `restore_lost_placeholder`, `add_plural_form`, `restore_edge_space` (the space or line break at the two ends of a text copied from the English, no word changed), `restore_line_break` (a line break typed as backslash-n made real, only when the typed ones stand one for one for the English breaks), `remove_control_token` (a model's echoed `/no_think`, `<|im_end|>`, `<|endoftext|>` or `[INST]` cut out with the spaces touching it, nothing else changed), `restore_markup_token` (a `[[x]]` token written with spaces put back in its exact form), `reorder_markup_pair` (the open and close of a single `[[x]]` pair swapped back; always flagged for review), `collapse_repeat` (a repeated word or phrase said once, only when the text without the repeat is a whole translation; a repeat that cannot be removed that way is skipped with `repair.skip.repeat_incomplete` and goes back to English through `repair --revert-repeats`) |
| `resource`, `key`, `locale` | string | |
| `before`, `after` | string | The whole value now and after |
| `highlight` | object | `before`: list of `[start, end]`; `after`: the same. Half-open ranges to mark. Offsets are **UTF-16 code units** (JavaScript string positions). Either list may be `[]` |
| `needs_review` | boolean | True when a person should still read it (always for `add_plural_form`, which copies only a wordless `other` form, or turns a Flutter `=N` form that writes `N` in digits into its keyword with the count, or, outside ARB, builds a missing `one` from the `=1` text that writes 1 as one standalone digit, with the count (`#` or `{n}`, as the block's `other` writes it) in its place, where the language's `one` holds 1) |
| `revalidated` | boolean | Always `true`: a repair that fails the checks is not offered |

### Rule refusals (grammar guards)

The rule repairs (`remove_extra_placeholder`, `remove_extra_brand`, `append_label_placeholder`, `restore_brand_term`) refuse a row whose text is a stale or incomplete translation instead of writing a wrong sentence. The refusal is an ordinary `skipped[]` row with `repair.skip.no_safe_fix` or `repair.skip.ambiguous_position`; no new field or reason key. The row stays a finding, so it reaches the Brief for AI Tool and the checker. Refused when: the sentence count of the result differs from English (extra placeholder, extra brand); the deleted bare count opens a sentence; the extra brand stands directly after a word; the label has fewer words than English has words besides placeholders; a name token (`{language}`, `{locale}`) follows a preposition in English; English holds a menu path (`A > B`) that the value lacks or that runs into a verb. Wording lists live in `rule_tables.json`. Fewer repairs are offered than before, so counts in `repairs` fall; a client must not assume a fixed number.

### `skipped[]`

| Field | Type | Meaning |
|---|---|---|
| `problem_id` | string | The project-check problem with no repair, or the selected id that matched nothing |
| `reason_key` | string | Why there is no repair (the list below) |
| `reason` | string | The same reason as one sentence, in the tool's language |
| `resource`, `key`, `locale` | string | The file, text and language of the row; all absent for `repair.skip.not_found`. `resource` is additive (absent from older tools) |

`reason_key`: `repair.skip.no_safe_fix`, `repair.skip.ambiguous_position`,
`repair.skip.ambiguous_name`, `repair.skip.still_broken`, `repair.skip.span_exceeded` (a rule repair that would change more than its stated span or leave a stray space, mark or word; additive), `repair.skip.plural_needs_words` (a plural form
whose words a copy cannot supply; the text stays as it is for a person), `repair.skip.markup_tokens` (a `[[x]]` token of an `html_tm` text was lost, added or renamed; only editing or translating again fixes it), `repair.skip.not_found` (a selected id that
no longer matches anything).

Order of `repairs` and `skipped`: `locale`, `resource`, `key`.

## Fixtures

`repair.ok.json` (all three kinds, an emoji before a highlight, skipped rows), `repair.empty.json`,
`repair.large.json` (162 repairs).
