# `bench-rating.v1`

The check rating (n/10) of each Compare Models candidate and its paired comparison with the default model.
It is the `ratings` field of [`bench-report.v1`](bench-report.v1.md) (`translate.py bench_report --in RUN --json`)
and, with `--out`, the file `rating.v1.json` next to the report (importable `quality.v1` records, below).
Offline; no model runs. Code: `scripts/.shared/bench/rating.py`.

## What the rating is

- **Basis.** No model judge and no native speakers. The figure is the share of strings that pass every hard
  check after the automatic fixes (whitespace and line-break repair, `hub/validate/edge_repair.py`).
- **Formula.** `10 x passed / tested`, one decimal, rounded half up (`model_quality.rating_value`).
- **Minimum.** Fewer than 40 tested strings in a language: `rating` is `null`, status `not tested`. Never 0.
  The overall rating pools only the languages that reach the minimum; strings of the others are counted in
  `under_minimum_strings`.
- **System and rows.** Each model is rated on its full-set system (`run_meta.full_combo`: the system the report
  uses for the full set), on one fixed row set (round 1: 501 rows, 167 per language). The 132-row matrix sets of
  the other systems are never mixed in. The system is a preset, not the best mode found from the matrix.
- **Not measured here.** How natural the wording is. Every note carries that sentence.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"bench-rating.v1"` | |
| `formula`, `rule` | string | The formula and the rule above, in words |
| `minimum` | integer | 40 |
| `default` | string | Candidate the others are compared with (`--default`, default `A`) |
| `languages` | list of tags | |
| `row_set` | object | `set`, `set_sha256`, `rows`, `per_language`, `ids_sha256` (fingerprint of the row ids), `same_rows_for_every_model` (boolean), `description` |
| `models` | list | One per candidate with a full-set system |

`models[]`:

| Field | Type | Meaning |
|---|---|---|
| `id`, `model_id`, `tag`, `name`, `mode` | string | `name` is the tag without download site and publisher; `mode` is `mode/output/id` as in the quality records |
| `is_default` | boolean | |
| `overall`, `languages.<tag>` | rating cell | See below |
| `plural_rules.<tag>` | object | Plural forms the code requires for each language (see Hebrew) |
| `paired` | object or null | `null` for the default and when the run has no default result |
| `verdict` | `default`, `pass`, `fail`, `not_tested` | The gate: the paired comparison replaces the absolute plan 5.7 limits |
| `verdict_text`, `next_action`, `worse_in` | note line or null | Plain-words verdict, what to do next, and the languages where the model does worse than the default |

Rating cell: `rating` (number or null), `status` (`measured` or `not tested`), `passed`, `tested`,
`passed_unrepaired` (strings that would pass without the automatic fixes), `repaired` (strings whose spaces or
line breaks were fixed), `minimum`, `note` (list of note lines). The overall cell adds `languages_counted` and
`under_minimum_strings`.

`paired`: `overall` and `languages.<tag>`, each `{paired, wins, losses, ties_pass, ties_fail, differ,
unpaired_candidate, unpaired_default, verdict}`. Rows are matched on language and string id. A win is a
string the model passes and the default fails; a loss the reverse; ties are rows both pass or both fail. Rows
only one side answered are `unpaired_*`, never ties. `verdict` is `pass` when losses do not exceed wins
(no worse than the default), `fail` otherwise, and `not_tested` with fewer than 40 paired rows. `overall`
pools the languages that reach the minimum and adds `languages_counted` and `under_minimum_rows`.

Note line: `{key, params, text}`. `key` is a sentence in `hub/l10n/locales/en/bench.json` (`bench.rating.*`),
`params` its named values, `text` the English result. Per language the lines are built from the string counts
after the repair, most strings first: one line per problem group, one line per missing plural form (the Hebrew
`two` is its own line), a line for strings fixed automatically, and the fixed sentence "The score measures that
placeholders, plural forms and structure survive, not how natural the wording is." last.

## Hebrew plural forms

`plural_rules.he`: `categories` is what the code requires (`hub/validate/cldr_plurals.py`, CLDR 49: one, two,
other), `local_cldr` what a CLDR copy on this PC said (`Intl.PluralRules('he')` in Node.js v25.2.1, ICU 77.1, CLDR
47.0: one, two, other) and `status` is `verified` only when the two agree, else `unverified`. The older list
"one, two, many, other" is the rule before CLDR 42. CLDR 49 itself is not on this PC.

## Quality records (`rating.v1.json`)

A JSON list of `quality.v1` records for `translate.py models quality-import`. Metric `rating_out_of_10`,
`source: "measured"`, test id `bench-round<N>-<date>-rating` (apart from the quality records of the same run).
One record per model for the overall rating (`locale: "*"`) and per language. `numerator` is passed strings,
`denominator` tested strings, `value` the rating, or `null` when the denominator is under 40. A language with no
strings gets no record. Optional field `note_lines` holds the note lines. The importer refuses a value that does
not equal the formula and a number below the minimum.

## On screens

- **Setup > Models and Setup > Engine** show each model row's overall rating n/10 from the measured store (`engines status`
  model row `measured.rating`: `value`, `tested`, `passed`, `languages[]`, `notes[]`, `scope`). A model with no measured
  rating shows "not tested" in gray, never 0, and what gets one. Vendor figures are never part of it.
- **This PC > Models** shows each candidate's rating with an (i) holding the fixed sentence (`bench.rating.scope`), a fold with
  the per-language ratings and note sentences, the paired comparison table, `verdict_text`, `next_action`, the window each
  model ran at (`bench-report.v1` `num_ctx`) and the repaired count. The plan 5.7 figures are a closed reference section.
- **Add Results to Models** (This PC > Models) writes the report (which writes `quality.v1.json` and `rating.v1.json`), previews
  one import of both with `models quality-import <quality> <rating> --dry-run --json`, asks with the counts, then stores with
  `--added <run>/added_to_models.v1.json` and offers Undo, which runs `models quality-undo <added> --json`. A refused file stores
  neither. Undo removes exactly the records that import added and that are still stored unchanged; a figure replaced since is
  left alone and the answer is `ok: false, refused_reason: "changed"`.
