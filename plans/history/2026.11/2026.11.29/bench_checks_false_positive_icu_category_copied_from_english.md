# BUG: Keeping the English `one` plural branch fails ja and zh, although the prompt orders it

**Status: Closed**

Created: 2026-11-29
Area: Validator
File: `scripts/.shared/bench/checks.py` (lines 193-208)
Locales: `ja`, `zh` (any locale whose CLDR set lacks a category English uses)
Severity: Medium

---

## Summary

The prompts tell the model to keep every ICU selector. The checker then raises the hard finding
`icu_category_invalid` when the kept selector is `one` and the target locale has only `other`.

---

## Attribution Evidence

```bash
grep -rn "icu_category_invalid\|every selector" scripts/.shared/bench/
# checks.py:207; adapters/qwen_chat.py:47; adapters/base.py:170 (retry hint)
# adapters/index_translate.py:67 says the same in Chinese
```

---

## Reproducer

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| icu.010 `{count, plural, one{{count} text} other{{count} texts}}` | ja | B | `{count, plural, one{{count}件のテキスト} other{{count}件のテキスト}}` | pass, or soft |

Round 1, full set after retry: 23 rows failed on this alone (A 6, A0 9, B 8). Each flagged selector
is present in the English source. The retry hint repeats "every selector", so the retry cannot clear
it.

---

## Root Cause

`_plural_selectors` compares the output selectors with the locale's CLDR set only, never with the
English selectors. Hub plan 3.7 items 2 and 3 give the frame, and the adding and removing of
categories, to code. The benchmark removes nothing, so the model is scored for a job given to code.

---

## Suggested Fix

Hard only for a selector that is not in the locale's set, not in the English block, and not `=N`.
A selector copied from English that the locale does not use becomes a soft finding.

---

## Changes Made

`5bb9c92`: `bench/checks.py` `_plural_selectors` made a CLDR category that the English block has and
the locale does not use the soft finding `icu_category_unused`.

`8bc18a6` then widened the rule: any CLDR category the locale does not use is soft, whether or not
English had it; a selector that is no CLDR category name stays hard (`icu_category_invalid`); a
needed form that is missing is hard (`icu_category_missing`). This replaces the rule under
Suggested Fix. The reported failure (a kept `one` in `ja`) stays soft.

---

## Tests Added

`bench/tests/test_spans_checks.py`: `test_extra_form_is_only_noted`,
`test_translated_category_name_stays_hard`, `test_missing_needed_form_fails`.

---

## Commits

- `5bb9c92` fix: remove three false positives from the benchmark checker
- `8bc18a6` fix: fail missing plural forms, note extra ones, and list target forms in prompts

Closed 2026-11-29: verified against the code, tests passing.

---

## Environment

- saropa_translate commit: 218a727 (working tree)
- Python version: 3.14
- Ollama version / model tag: 0.40.16 / qwen3.5:9b, Index-Translate-9B Q4_K_M
