# BUG: `loop.adjacent` holds and blocks correct doubled words

**Status: Open**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-27
Area: Validator
File: `scripts/.shared/hub/validate/garble.py` (lines ~251, ~281, ~535)
Locales: `bn`, `ur`, `vi`, `tr`, `sw`, `fr`, `bg`
Severity: Medium

---

## Summary

The repeated-word check refuses correct grammar: reduplication, two different words spelled alike, spelled-out initials, and a word next to a name that starts with it. It holds engine answers and fails the commit check.

---

## Attribution Evidence

```bash
grep -n "def adjacent_span\|^_REAL_DOUBLES\|def _real_double" scripts/.shared/hub/validate/garble.py
# 251: _REAL_DOUBLES; 281: def _real_double; 535: def adjacent_span
```

---

## Reproducer

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| over time | bn | - | সময়ের সাথে সাথে | pass |
| step by step | bn | - | ধাপে ধাপে | pass |
| thousands | bn | - | হাজার হাজার | pass |
| sometimes | bn | - | মাঝে মাঝে | pass |
| one by one | bn | - | একে একে | pass |
| U.S.S. (letters spelled out) | ur | - | یو ایس ایس | pass |
| on the feathers (two words spelled alike) | ur | - | پر پر | pass |
| Add more | vi | - | Thêm thêm | pass |
| the North Sea coast | vi | - | bờ biển Biển Bắc | pass |
| The rest stays here. | fr | Hy-MT3 | Le reste reste ... | pass |
| door to door | tr, ur | Hy-MT3 | doubled word for "door" | pass |

---

## Root Cause

`_REAL_DOUBLES` (`garble.py:251-263`, read by `_real_double`) is a short closed list. It lacks bn সাথে, ধাপে, হাজার, লক্ষ, কোটি, মাঝে, একে, ভিন্ন; tr "kapı kapı", "adım adım", "birer birer"; ur "دروازے دروازے", "پر پر"; sw "hiyo hiyo"; fr "reste reste", "premier Premier"; bg "Те те". Spelled-out initials and a capitalized second word that starts a name are not excused.

Translation run (v0.15.0): of 108 repeated-word holds, 72 correct, 17 bad translations, 12 truncated, 5 unverified, 2 with no answer.

Commit check (v0.15.0): 35 `loop.adjacent` findings. `adjacent_span` at `0f7bf7c9` still returns a span for all 35. 29 are correct text (23 bn, 4 ur, 2 vi), 2 are real defects (ar), 4 are unverified (1 bn, 2 ar, 1 ur). Provenance shows engine writes for 31 of the 35, dated 2026-12-02 to 2026-12-07, before the check was added (`c2a9a3222`, 2026-12-14).

---

## Suggested Fix

Extend the real-doubles lists (bn first), excuse runs of spelled-out letter names, and allow a doubled word inside `/` alternates and `·` lists.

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
