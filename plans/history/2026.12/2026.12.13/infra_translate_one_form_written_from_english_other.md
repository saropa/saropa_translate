# BUG: A run replaces a singular "=1" text with a "one" form written from English "other"

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-05
Area: Engine (request plan)
File: `scripts/.shared/hub/prompts/units.py` (`_selectors`, `_block`)
Locales: `bn`, `fa`, `fil`, `fr`, `hi` observed; any ARB language whose `one` serves more counts than `=1`
Severity: High

---

## Summary

For English `=1{1 other record} other{{count} other records}` in a language where Flutter shows `=1` for other counts too, the request asks for a `one` form and translates it from English `other`, the plural. The English singular wording is not sent, and the old translation's singular `=1` text is not kept. The `one` form should be asked for with singular source wording and the count placeholder.

---

## Attribution Evidence

```bash
grep -n "def _selectors\|source_other" scripts/.shared/hub/prompts/units.py
```

---

## Reproducer

Cached values from contacts redo run `redo-20261204T224717Z-94919386`; full list in `bugs/qa_queue/contacts_mt_plural_singular_text_dropped_by_redo.md`.

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| `{count, plural, =1{1 other record} other{{count} other records}}` | `fr` | qwen3.5:9b | `one{{count} autres dossiers}` | `one{{count} autre dossier}` |

---

## Root Cause

`_selectors` swaps a spreading `=N` for its keyword. `_block` finds that keyword missing from the English and builds it from `english["other"]` (the added-category path).

---

## Suggested Fix

Build the swapped keyword from the English `=N` body with the count placeholder in place of its one standalone number (`icu.own_number_at`), and fall back to `other` where there is no such number. This changes what is sent to the model, so its output needs a model run to judge.

---

## Changes Made

- `scripts/.shared/hub/prompts/units.py` (`_block` 186, 210; `_singular_with_count` 249; `_count_span` 288; `_swapped_hint` 234; `SINGULAR_WITH_COUNT_HINT` 230): a keyword asked for in place of an ARB `=N`, and an English literal `one{1 file}`, are sent the singular text with the `other` form's count placeholder in place of the one standalone digit (`{count} other record`), with a hint to keep the singular words and the count. English `other` stays the source where there is no single standalone digit, or where the count is written outside the block.
- `scripts/.shared/hub/prompts/__init__.py:30`: prompt version 8.
- `scripts/.shared/hub/write/singular_guard.py` (new): `lost_singular(previous, value, profile)` lists each plural pair (`=N`/keyword) whose old wording differed from `other` and whose every new form is word for word the new `other`; the count placeholder and the form's own digit compare as one token.
- `scripts/.shared/hub/write/commit.py:75, 391`: engine writes that lose the singular wording are refused (`singular_wording_lost`); the old text stays. Owner edits, restores and imports are not guarded.
- `scripts/.shared/hub/translate/runner.py:752`: preview runs hold the same rows instead of failing at Accept.

---

## Tests Added

`scripts/.shared/hub/tests/test_singular_one_source.py` (16 tests, fake engine and cached values from the contacts report): request source for fr/bn/fa/fil/hi, de unchanged, fallbacks, number-outside case, literal `one{1 file}`, fake-engine ladder round trip, guard cases (report value, nested and side-by-side blocks, nothing to lose), and `commit_value` refusing the report's value while keeping the old text. Focused files also run: test_plural_literal_keyword, test_plural_overlap, test_plural_number_hardening, test_engine_encode, test_engine_prompts, test_engine_followups, test_ordinal_forms, test_prompt_locale_names, test_validate_engine_output, test_write_commit, test_engine_run, test_run_preview: all pass.

---

## Commits

- `721c5744` fix: one form for an ARB =1 is asked with singular words and a run keeps old singular text
- `ab2ea310` docs: one form from English other bug is fix ready
- `d57b4e73` fix: review pass on plural one forms, the singular guard and It's Fine
- `bc696b10` fix: harden held plural texts, the one form frame check and the settings folder
- `35b067b1` feat: Accept as Is on held plural texts whose one form matches other

---

## Review Pass (2026-12-05)

Nine review findings on 422d597c..ab2ea310 were verified; all nine were confirmed and fixed in `d57b4e73`:

- The `=N` source is used only for an ARB cardinal swap (`units._swapped_exact`) and only when its frame matches English `other` (`units._same_frame`); otherwise `other` stays the source, because the answer is checked against it.
- `zero` and `two` get their own keep-the-words hint (`units._with_count_hint`); an English keyword with its own digit beside an outside count gets `NUMBER_OUTSIDE_HINT` on the first request (`units._kept_spread`).
- The guard is narrowed to ARB languages whose keyword also serves other numbers, an English with its own wording for the pair, and an English unchanged since the old text (`commit._singular_lost`). Same-argument blocks pair by order (`singular_guard._indexed`).
- A refused answer is parked with hold `plural_singular_kept` (`parking.HOLD_SINGULAR_KEPT`) and held from later runs. Problems lists it with the answer as the Write by Hand draft, and every screen names it in plain words with its fix: run line, preview row, held line, the `plural_singular_held` notice and the Problems held sentence.

Tests: `scripts/.shared/hub/tests/test_singular_one_source.py` now has 28 tests.

---

## Hardening (2026-12-05)

A refused answer is now held by runs and background jobs alike, named in plain words on every screen, and can be saved by a person with Accept as Is on Problems (`translate.py set ... --accept-held`). The frame check uses the validator's parity comparison.

---

## Review Follow-up (2026-12-05)

- The `=N` source is now used only when its `#` count also matches English `other` (`202edc91`).
- A held answer is saved only as shown: the Problems card shows Kept text and Held answer, `set --accept-held --answer-hash` refuses any other answer, and the run's held line shows the answer with that command (`603e94e3`, `cf1d551c`). A preview row held for this has its own sentence.
- `test_singular_one_source.py` now has 49 tests.
- Second harden pass: Accept as Is is offered only where the save would go through (the same check `set` runs), otherwise the card names Write by Hand or Edit; the click also names the text shown (`--current-hash`) (`3d198f30`).

---

## Still Unverified (needs an owner-approved model run)

- Whether qwen3.5:9b writes singular wording for the new source ("{count} other record") in bn, fa, fil, fr and hi. The keys in `bugs/qa_queue/contacts_mt_plural_singular_text_dropped_by_redo.md` are the sample; a run on them shows it.
- Contacts values already overwritten by run `redo-20261204T224717Z-94919386` are not changed by this fix: the guard only stops future engine writes. Their recovery is in the QA report.

---

## Environment

- saropa_translate commit: when read, the tree holding validator version 11
- Model tag recorded by the run: qwen3.5:9b, prompt version 7
- Nothing was run against a model to file this.

---

## Closing (2026-12-13)

Closed 2026-12-13. The request change, the singular guard and the held-answer flow are on main with 49 tests. The one open question (whether qwen3.5:9b keeps singular wording with the new request) needs an owner-approved model run, so it moved to `bugs/human/MODEL_RUN_CHECKS_PLURAL_AND_SCRIPT.md` (check 1). The guard keeps the old text whatever the model answers, so no wrong value is written while that check waits.
