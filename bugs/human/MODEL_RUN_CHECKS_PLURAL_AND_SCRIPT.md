# Model-run checks: plural "one" wording and engine output checks

Two fixes are on main with tests, but each changes what the model is asked or what is written, so only a
real translation run shows the model's answers. Both need the owner's PC, Ollama with qwen3.5:9b, and the
owner's go-ahead ("run it") for each run. Closed reports:
`plans/history/2026.12/2026.12.13/infra_translate_one_form_written_from_english_other.md` and
`plans/history/2026.12/2026.12.13/engine_output_literal_backslash_n_wrong_script_and_word_loops.md`.

Nothing here can write a wrong value: the singular guard keeps the old text and the new checks hold bad
answers back. The checks only say whether the model now gives good answers or keeps getting held.

## 1. Plural "one" form keeps singular wording (contacts)

Why: a language whose `one` form serves more counts than `=1` is now asked for `one` from the English
singular ("{count} other record"), not from English `other`. Whether qwen3.5:9b writes singular words for it
is unknown.

- [ ] Open contacts in VS Code. On Run > Translate, pick French, Bengali, Persian, Filipino and Hindi.
- [ ] Redo only the plural texts listed in `bugs/qa_queue/contacts_mt_plural_singular_text_dropped_by_redo.md`
      (that file is on the PC only). Command-line form, per language:
      `python scripts/translate.py redo run contacts --engine qwen --locale fr --key <key>`.
- [ ] On Review, read each `one` form. Expected: singular words with the count, such as
      `one{{count} autre dossier}`, not `one{{count} autres dossiers}`.
- [ ] Count texts held back with "kept the singular wording" (hold `plural_singular_kept`) on Problems.
      A few is fine; most of them means the request still needs work.

## 2. Engine output checks on the next real run (contacts)

Why: the 583 reported values (typed `\n`, letters from another alphabet, invented tags, chat commentary)
came from a run that was never committed, so the new checks were tested on fixtures only.

- [ ] After the next translation run on contacts (any languages, Hindi and Urdu if possible), run the
      project's own pre-commit check once, the way a commit would.
- [ ] Expected: no typed backslash-n, wrong-script or invented-tag findings in the values the run wrote.
      Held-back answers show on Problems with the reason in plain words.
- [ ] The values already in contacts with letters from another alphabet (about 104, 73 of them Urdu) and
      invented tags (5) show on Problems. Use Revert to English or a redo there; do not edit the files by hand.

## Results

| Check | Date | Result |
|---|---|---|
| 1. `one` wording, languages run | | |
| 1. Held with kept singular wording | | |
| 2. Pre-commit findings after the run | | |
| 2. Old wrong-script values left after the fix | | |

Write any failure up as a new report in `bugs/` and tell the hub thread; delete this file once both rows are
filled in and nothing failed.
