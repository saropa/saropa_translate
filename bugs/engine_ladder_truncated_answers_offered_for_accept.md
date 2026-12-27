# BUG: Accept as Is offers truncated answers

**Status: Open**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-25
Area: Engine (qwen) / Validator
File: `scripts/.shared/hub/translate/ladder.py` (line ~166)
Locales: many
Severity: Critical

---

## Summary

A held repeated-word answer that has lost whole sentences or paragraphs is offered with an Accept as Is command, which writes the truncated text. It should be rejected as incomplete. In one consumer run, 14 of 106 repeated-word holds with an answer were truncated.

---

## Attribution Evidence

```bash
grep -n "def _looped_answer" scripts/.shared/hub/translate/ladder.py
# 166:def _looped_answer(level, unit, outcome) -> str | None:
```

---

## Reproducer

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| 3 sentences (synthetic: "A. B. C.") | fr, pt | Hy-MT3 | sentence 1 only, with a repeated word, offered for accept | rejected as incomplete |
| 7 sentences in 3 paragraphs | vi | Hy-MT3 | 1 sentence | rejected as incomplete |

---

## Root Cause

`_looped_answer` (`ladder.py:166-179`) keeps any one-unit answer whose only hard findings are loop checks. No check compares sentence or paragraph counts with the English, so an omission is invisible and `set --accept-held` stays available.

---

## Suggested Fix

Treat an answer with fewer sentences or paragraphs than the English as a hard finding, so it is retried and never offered for Accept as Is.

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
