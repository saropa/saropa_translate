# BUG: Accept as Is offers truncated answers; listed brand names park as English copies

**Status: Open**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-25
Area: Engine / Validator
File: `scripts/.shared/hub/translate/ladder.py` (lines ~166, ~289, ~621, ~717)
Locales: many
Severity: Critical

---

## Summary

One consumer run (v0.15.0): 682 strings sent, 0 written, all parked (440 `format`, 195 `english_copy`, 44 `findings`, 3 `runaway`). The same log lists 162 earlier holds (108 repeated-word, 54 identical-plural).

1. **Critical.** 14 of the 106 repeated-word holds that carry an answer have lost whole sentences or paragraphs. Each is offered with an Accept as Is command, which would write the truncated text.
2. A brand on the shipped do-not-translate list still parks as an English copy.
3. The held line says "The text with the word said once is X" where X is the unchanged answer.
4. The repeated-word check holds correct grammar.

## Attribution Evidence

```bash
grep -n "_looped_answer\|_echo_exempt" scripts/.shared/hub/translate/ladder.py
# 166: def _looped_answer   289, 621: _echo_exempt calls   717: def _echo_exempt
grep -n "def adjacent_span" scripts/.shared/hub/validate/garble.py   # 535
grep -n "echo_span" scripts/.shared/hub/repair/fixes.py              # 809
```

## Reproducer

| English | Locale | Produced | Expected |
|---|---|---|---|
| 3 sentences about a memorial day | fr, pt | sentence 1 only, offered for accept | rejected as incomplete |
| 7 sentences, 3 paragraphs about a car race | vi | 1 sentence | rejected as incomplete |
| a brand name on the shipped list, whole string | all 28 | parked `english_copy` | accepted as identical |
| "The rest stays on your phone." | fr | "Le reste reste ..." held | pass |
| "... door to door." | tr, ur | doubled "door" idiom held | pass |

## Root Cause

1. `_looped_answer` (`ladder.py:166-179`) keeps any one-unit answer whose only hard findings are loop checks. No check compares sentence or paragraph counts with the English, so an omission is invisible and `set --accept-held` stays available.
2. `_echo_exempt` (`ladder.py:717-737`) tests whole-string brands against `ctx.dnt_terms` (project config) only. The shipped list in `spans/brand_list.py` (used for masking) is not consulted.
3. `collapse_repeat` (`repair/fixes.py:795-809`) finds the loop with `run_span` / `echo_span` only. A hold raised by `loop.adjacent` (`validate/garble.py:535`, no half-the-text weight) often gets `suggestion = None`. `_held_draft` then falls back to the answer (`translate/runner.py:473-475`), and the line `engine.run.held_line_repeat` (`l10n/locales/en/engine.json:45`) words it as a collapsed text.
4. `_REAL_DOUBLES` (used by `_real_double`, `validate/garble.py`) lacks common doubles seen here: tr "kapı kapı", "adım adım", "birer birer"; ur "دروازے دروازے"; sw "hiyo hiyo"; fr "reste reste", "premier Premier"; bg "Те те". Of 108 holds: 72 correct, 17 bad translations, 12 truncated (2 more truncated ones are counted under bad and unverified), 5 unverified, 2 no answer.

Also seen: of 54 identical-plural holds, 48 are rightly held (wrong agreement in ru, uk, pt, or wrong meaning) and 6 are correct abbreviations. The `format` parks are 216 `english_copy`, 206 `reference_echo`, 18 both; many of the first are proper nouns and product names. Not judged one by one.

## Suggested Fix

- Treat an answer with fewer sentences or paragraphs than the English as a hard finding, so it is retried and never offered for Accept as Is.
- In `_echo_exempt`, also accept a whole string equal to a term of the effective brand list (`brand_list.effective`).
- Make `collapse_repeat` use `adjacent_span`, or print a different held line when there is no suggestion.
- Extend the real-doubles lists, and allow a doubled word inside `/` alternates and `·` lists.

---

## Changes Made

---

## Tests Added

---

## Commits

---

## Environment

- saropa_translate commit: `ee409a1e` (v0.15.0)
- Python version: 3.14 free-threaded
- Model: Hy-MT3-7B Q4_K_M, qwen3.5:9b
