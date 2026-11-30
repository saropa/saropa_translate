# BUG: Hub validator rejects a translation that reorders two ICU blocks

**Status: Closed**

Created: 2026-11-29
Area: Validator
File: `scripts/.shared/hub/validate/icu.py` (`compare_blocks`)
Locales: all
Severity: Medium

---

## Summary

A message with two plural or select blocks fails `icu.skeleton` when the translation puts them in
the other order. Hub plan 3.8 allows order to change.

---

## Attribution Evidence

```bash
grep -rn "def compare_blocks" scripts/
# scripts/.shared/hub/validate/icu.py
```

---

## Reproducer

| English | Locale | Value | Produced | Expected |
|---|---|---|---|---|
| `Share {a, plural, one{# file} other{# files}} from {g, select, male{his} other{their}}` | `de` | the two blocks swapped | `icu.skeleton` | no finding |

---

## Root Cause

`compare_blocks` paired English and translated blocks by position.

---

## Changes Made

- `hub/spans/pairing.py`: `by_argument`, shared with `bench/checks.py`
  (see `bench_checks_false_positive_icu_blocks_reordered.md`).
- `hub/validate/icu.py`: blocks are ordered by argument name and type before pairing.
- `hub/validate/findings.py`: `VALIDATOR_VERSION` 1 to 2, so stored verdicts are rescanned.

Limit: blocks sharing both argument name and type still pair in source order.

---

## Tests Added

`hub/tests/test_validate_icu.py`: `OrderTests`.

---

## Commits

- `7215487` fix: accept reordered ICU blocks in the hub validator

Closed 2026-11-29: verified against the code, tests passing.

---

## Environment

- saropa_translate commit: 86cb474 (working tree)
- Python version: 3.14
- Ollama version / model tag: not used
