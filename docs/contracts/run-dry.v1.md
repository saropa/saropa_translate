# `run-dry.v1`

`translate.py run <project> --dry-run --json`. Exists today. Contacts nothing.

Exit `0`; `2` cannot plan, for example a source that does not parse (nothing on stdout, one line on stderr). A locale with no model chosen does not stop the plan: its strings are listed with `model: null` and the locale is named in `no_model`.

| Field | Type |
|---|---|
| `schema` | `"run-dry.v1"` |
| `project` | string |
| `estimate` | `{strings, locales: {tag: {strings, prompt_tokens, output_tokens, model}}, skipped: {reason: count}}`; counts only strings that have a model |
| `requests` | list of `{resource, key, locale, level, model, adapter, mode, kind_modes, structured, num_ctx, est_prompt_tokens}`; no prompt text. A string of a `no_model` locale has only `{resource, key, locale, level, model: null}` |
| `would_create` | list of `{path, locale}`: locale files that do not exist yet; a real run creates each one with its first translation that passes every check |
| `no_model` | list of locale tags with strings to translate but no model chosen (additive; absent from older tools). A real run refuses until a model is chosen |
| `unreadable` | list of `{locale, resource, file, code, detail, key?}` (additive; absent from older tools, which failed the whole plan instead): language files that cannot be read, so their language is left out of the plan and every other language is planned. `code` is the cause code (`duplicate_keys`: fixed by `duplicate_keys --apply`, see duplicate-keys.v1; else `file_unreadable` or another file code), `detail` the error line, `key` the first duplicated text for `duplicate_keys`. A real run prints each one and ends with the `languages_skipped` notice. Owner decision: a real run in a project whose changes are allowed fixes each `duplicate_keys` file first (whole-file backup, one `duplicates_fixed` cause per file) and translates that language with the rest, so the count's `duplicate_keys` rows are not skipped by the run; without changes allowed the code is `duplicate_keys_not_allowed` and that language is skipped |
| `held` | list of `{resource, key, locale, model, english, file, line, why, draft, current, acceptable, acceptable_reason, kept, answer_hash, current_hash}` (additive; absent from older tools; `english`, `file`, `line` and `why` are absent from tools before 2026-12-03, `draft` from tools before its addition the same day): texts not sent again because the same request (same English, model and prompt version) already parked with only `icu.exact_form_shared` in its number-outside case (a fixed number in a plural form shown for other numbers). `file` is the language file, `line` the text's 1-based line in it or null when the file does not hold the text, `why` the park's stable hold code (`plural_number_outside`, or `plural_singular_kept` for an answer the write path refused for wording a plural `one`, `zero` or `two` form exactly like `other` over an older text with words of its own; its `draft` is that answer as it is), `draft` the model's rejected answer (park field `answer`, kept on held parks only) with the fixed digits of each flagged `=N` text and one space beside them removed (`icu.without_fixed_number`), or null when no answer was kept, it does not parse or nothing is flagged that way; a reader offers it as the start of a hand edit and never writes it by itself; for `plural_singular_kept` a person's Accept as Is writes it unchanged through `set --accept-held` (set.v1). `current` (additive, absent from tools before 2026-12-05) is the text the language file holds now, or null when it holds none; Audit > Problems shows it on the held row's card beside the held answer, offers Accept as Is only when it is a text, and passes `--answer-hash` (the answer's `sha256:` hash, set.v1) so only the answer the card showed is written. `acceptable`, `acceptable_reason`, `kept`, `answer_hash` and `current_hash` (additive, absent from tools before the second harden pass of 2026-12-05): `acceptable` is true only when `set --accept-held` would write the answer now (`hub.translate.parking.accept_held_refusal`, the one check both run; always false for a hold other than `plural_singular_kept`); `acceptable_reason` is null when acceptable, else a stable code (`text_changed`, `text_unknown`, `english_changed`, `no_answer`; null for other holds); `kept` is true when `current` is the text the park kept (so a screen may call it "Kept text"), judged for every hold by the park's `previous_hash` or, without one, its provenance history (`hub.translate.parking.kept_text_refusal`); `answer_hash` and `current_hash` are `value_hash` of the exact `draft` and `current` bytes (null when either is null), which Audit > Problems sends back unchanged as `--answer-hash` and `--current-hash`. The text dry run's held line prints the ready-to-run `set --accept-held` command (with `--settings-dir`, `--answer-hash` and `--current-hash`) only when `acceptable`, and otherwise the reason with what to do instead. Counted in `estimate.skipped` as `plural_number_held`. Sent again once the English, model or prompt version changes, once a value is written by hand, by a run for that key (`--key`, narrowed to its language file with `--resource`, as Audit > Problems' Translate Again sends it), or by a real run whose loaded model differs from the one that parked it (another tag after a step-down, or the same tag with another digest; both digests must be known). A real run whose every remaining text is held still checks each model's digest (without loading it) when the project is approved and the owner go-ahead is set, and otherwise ends "Nothing to translate" as before; a daemon job releases held texts whose model digest changed (its `limits.max_strings` still applies) |

## Summary form (`--summary`)

`translate.py run <project> --dry-run --json --summary` prints the same `run-dry.v1` document for a project too large to list whole (the editor's count passed its 50,000,000-character output cap on a project with about 200,000 texts). Without `--summary` the output is unchanged. With it:

| Field | Change |
|---|---|
| `requests` | only the first 50 rows of each language, in plan order (so a preview of any chosen languages has rows) |
| `requests_total` | number: every request row before the cut, the `no_model` ones included |
| `by_locale` | `{tag: {missing, changed, broken, model}}`, sorted by tag, counting every request row: `missing` level `missing`, `changed` level `outdated`, `broken` level `failed`; `model` is the language's model tag, or null for a `no_model` language |
| `held` | only the first 50 rows; every row with `--all-held` (the editor's check passes it, so Audit > Problems can list every held text) |
| `held_total` | number: every held row before the cut (also given with `--all-held`) |

`estimate`, `would_create`, `no_model`, `schema` and `project` are as in the full document. A reader takes the counts from `by_locale` (never from the cut `requests`) and uses `requests` for previews only.

Token counts are never shown on screens as time.

## Fixtures

`run-dry.ok.json`, `run-dry.empty.json`.
