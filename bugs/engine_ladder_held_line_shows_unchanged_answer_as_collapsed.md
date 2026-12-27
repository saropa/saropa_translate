# BUG: The held line presents the unchanged answer as the text with the word said once

**Status: Open**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-25
Area: Engine (qwen)
File: `scripts/.shared/hub/repair/fixes.py` (line ~825), `scripts/.shared/hub/translate/runner.py` (line ~461)
Locales: all
Severity: Low

---

## Summary

For some repeated-word holds the held line says "The text with the word said once is X" where X is the unchanged answer. With no collapsed text, the line should not claim one.

---

## Attribution Evidence

```bash
grep -n "def collapse_repeat" scripts/.shared/hub/repair/fixes.py   # 825
grep -n "def _held_draft" scripts/.shared/hub/translate/runner.py  # 461
grep -n "held_line_repeat\"" scripts/.shared/hub/l10n/locales/en/engine.json  # 45
```

---

## Reproducer

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| a long sentence with no doubled word | any spaced language | Hy-MT3 | answer with one doubled word; the held line repeats it as the collapsed text | a collapsed text, or a line without that claim |

---

## Root Cause

`collapse_repeat` (`repair/fixes.py:825`) finds the loop with `loops.run_span` / `garble.echo_span` only. A hold raised by `loop.adjacent` (`validate/garble.py:535`, no half-the-text weight) often gets `suggestion = None`. `_held_draft` then falls back to the answer (`translate/runner.py:473-474`), and `engine.run.held_line_repeat` words it as a collapsed text.

---

## Suggested Fix

Make `collapse_repeat` use `adjacent_span`, or print a different held line when there is no suggestion.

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
