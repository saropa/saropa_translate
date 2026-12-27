# BUG: A brand on the shipped do-not-translate list parks as an English copy

**Status: Open**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-25
Area: Engine (qwen)
File: `scripts/.shared/hub/translate/ladder.py` (lines ~289, ~621, ~717)
Locales: all
Severity: Medium

---

## Summary

A whole string that is a brand name on the shipped list is parked as `english_copy`. It should be accepted as identical.

---

## Attribution Evidence

```bash
grep -n "_echo_exempt\|dnt_terms" scripts/.shared/hub/translate/ladder.py
# 289, 621: calls; 717: def _echo_exempt; 737: return any(... for term in ctx.dnt_terms)
```

---

## Reproducer

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| a brand name from the shipped list, whole string | all 28 | Hy-MT3 | parked `english_copy` | accepted as identical |

---

## Root Cause

`_echo_exempt` (`ladder.py:717-737`) tests whole-string brands against `ctx.dnt_terms` (project config) only. The shipped list in `spans/brand_list.py` (used for masking) is not consulted.

Not judged one by one: the same run's other `format` parks (216 `english_copy`, 206 `reference_echo`, 18 both). Many of the first are proper nouns and product names.

---

## Suggested Fix

In `_echo_exempt`, also accept a whole string equal to a term of the effective brand list (`brand_list.effective`).

---

## Changes Made

---

## Tests Added

<!-- New or updated tests; each must import _isolation first. -->

---

## Commits

---

## Environment

- saropa_translate commit: `ee409a1e` (v0.15.0) observed; code references checked at `0f7bf7c9`
- Python version: 3.14 free-threaded
- Ollama version / model tag (if relevant): Ollama version not recorded; Hy-MT3-7B Q4_K_M, qwen3.5:9b
- Consumer project and target path (if relevant): one consumer project, Flutter ARB catalogs
