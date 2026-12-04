# Translation run writes faulty values into ARB files

Status: Fix Ready. Found 2026-12-04 in an uncommitted translation run on a Flutter project with 15 changed locale ARB files. The consumer project's pre-commit checks refused the output.

- 372 findings: a line break saved as the two characters backslash and `n`.
- About 211 findings: letters from the wrong script inside a value, plus 1 invented tag.
- 25 findings (a separate check): a word repeated back to back, and one value holding chat-style `**` commentary (Hindi, `zodiacSignAriesKeyword01`). Some repeats are valid wording (Hindi "Duck Duck Go").
- Hindi (199) and Urdu (101) had the most of the 583 findings in the first two groups.

Fix: validate each value before it is written. Turn a typed backslash-n into a real line break where the source has one. Reject and retry values with wrong-script letters, invented tags or chat commentary.

## Root cause

- Typed backslash-n: the span parser reads real and escaped newlines as one `newline` kind (`hub/spans/parser.py` `_NEWLINE`), so `parity.newline_count` passed a value whose break was typed as text.
- Wrong-script letters: only `script.wrong` (soft, share of native letters) judged scripts in general; the hard `script.foreign_letters` covered Urdu's Sindhi and Arabic letters only.
- Invented tag: the html span pattern reads ASCII tag names only; a non-ASCII or byte-token tag (`<ब>`, `<0x0A>`) was plain text.
- `**` commentary: a well-formed bold pair is a span that parity counts; an unpaired or spaced `**` was plain text.
- Doubled words: `loop.repeat` needed three repeats, and Python's `\w` misses Indic vowel signs, so Hindi words were never seen whole.

## Changes made (validator version 7, prompt version 7)

- New hard checks: `newline.escaped` (`validate/format.py`), `tag.invented` and `leak.chat_markup` (`validate/leaks.py`).
- `script.foreign_letters` now judges every language with a known script: a letter of another known script that is not Latin and not in the English is hard (`validate/script.py`).
- `loop.repeat` (soft) also reports one word doubled back to back, token-based and read on text runs (`validate/loops.py`).
- The answer parser turns typed backslash-n into real line breaks when they stand one for one for the English breaks (`prompts/builder.py`); retry lines name each new defect.
- Repair kind `restore_line_break` fixes values already written (`repair/fixes.py`, `repair/engine.py`, `docs/contracts/repair.v1.md`).
- Kind table, check explanations and the project-check contract list the new ids.

## Tests added

- `scripts/.shared/hub/tests/test_validate_engine_output.py` (24 tests, including a ladder run on the fake backend).
- Golden rows: `tests/golden/placeholders/engine_output.jsonl` (13 rows).

## Measured (read-only) on the committed ARB files of saropa contacts, `lib/l10n`

The faulty run itself is not in that history (0 typed line breaks, 0 `**` markers at commit `94100ca94b` and HEAD), so the 583 reported values could not be re-checked. The new checks found other real defects there: 104 `script.foreign_letters` (73 in Urdu; Gurmukhi in Arabic, Oriya in Bengali), 5 `tag.invented` (`<שם_הישג>`, `<stdlib::streambuf>`), and 795 soft `loop.repeat` warnings across all languages.

## What remains

- Unverified against the reported run: re-run the consumer's pre-commit checks after the next translation run in that project.
- 795 doubled-word warnings is a long review list; some are real (Arabic "DC DC"), some are wording. Check whether the list needs a per-language exception before it reaches users.
- The 104 foreign-script and 5 invented-tag values already in that project are reported by the project check; they need retranslation there.
