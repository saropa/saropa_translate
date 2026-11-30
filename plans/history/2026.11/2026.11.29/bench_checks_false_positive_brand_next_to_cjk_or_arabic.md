# BUG: A brand name that touches Japanese or Arabic letters is counted as missing

**Status: Closed**

Created: 2026-11-29
Area: Validator
File: `scripts/.shared/bench/spans.py` (lines 74, 177-178)
Locales: `ja`, `zh`, `ar` (any script written against a Latin term without a space)
Severity: Medium

---

## Summary

`brand_count` fails an answer that keeps the brand name exactly, because the letter next to it
(`pub.devで`, `وVS Code`) counts as a word character. The brand must count as present.

---

## Attribution Evidence

```bash
grep -rn "_BRAND_RE" scripts/
# scripts/.shared/bench/spans.py:74 and :177
```

---

## Reproducer

Saved answers from benchmark round 1 (`D:\tmp\bench_round1\results.jsonl`); no model run needed.

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| brand.002 "... on pub.dev (score not used)" | ja | B | `pub.devで販売停止...` | pass |
| long.001 "... VS Code and other Dart tools ..." | ar | B | `...وVS Code وأدوات...` | pass |

`bench.spans.tokenize("Driftサーバー")` returns no brand span. `hub.spans.parser.parse` returns one.

Round 1: 11 full-set rows failed after retry on this alone (all candidate B: 10 ja, 1 ar). On the
first attempt, removing it takes B from 57 failing rows to 46.

---

## Root Cause

`_BRAND_RE` uses `(?<![\w])` and `(?![\w])`; Python's Unicode `\w` includes kana, CJK and Arabic
letters. `_match_at` adds `text[pos - 1].isalnum()`, also true for them. The hub parser already
handles this (`hub/spans/parser.py:100-116`, `_blocks_dnt`); the benchmark tokenizer does not.
`Saropa Lintsが` also degrades to a `Saropa` match, so the detail line reports an extra `Saropa`.

---

## Suggested Fix

Apply the `_blocks_dnt` rule (only Latin letters, digits, `_` and combining marks extend a term) on
both sides in `bench/spans.py`, then re-score the saved round-1 answers. `testset.load` refuses the
set file if its frozen span lists no longer match.

---

## Changes Made

`bench/spans.py` `_match_brand` replaces the brand regex and uses the hub parser's boundary rule, made
public as `hub.spans.parser.blocks_dnt`. The frozen span lists in the test set still load.

---

## Tests Added

`bench/tests/test_spans_checks.py`: `test_brand_next_to_non_latin_letter_counts`,
`test_brand_inside_longer_word_is_missing`.

---

## Commits

- `5bb9c92` fix: remove three false positives from the benchmark checker

Closed 2026-11-29: verified against the code, tests passing.

---

## Environment

- saropa_translate commit: 218a727 (working tree)
- Python version: 3.14
- Ollama version / model tag: 0.40.16 / Index-Translate-9B Q4_K_M
