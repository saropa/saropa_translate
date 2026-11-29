# BUG: Short, Specific Title

<!-- Copy this file to bugs/<name>.md (naming: bugs/ISSUE_REPORT_GUIDE.md). -->

**Status: Open**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: YYYY-MM-DD
Area: Engine (qwen / nllb / google) / Cache / Validator / Dictionary / Gate / Tooling
File: `scripts/.shared/i18n/<module>.py` (line ~NNN)
Locales: `xx`, `yy` (or all)
Severity: Critical / High / Medium / Low

---

## Summary

One or two sentences: what happens, what should happen instead.

---

## Attribution Evidence

```bash
grep -rn "<function_or_flag>" scripts/
# Expected: scripts/.shared/i18n/<module>.py:NN: ...
```

---

## Reproducer

Smallest input that shows the defect: an English source, the produced value, the
locale, the engine, and the command. Use cached values or a JSON fixture; no model
run without the owner's "run it".

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| | | | | |

---

## Root Cause

<!-- The mechanism: which condition evaluates wrong and why. Reference lines. -->

---

## Suggested Fix

---

## Changes Made

---

## Tests Added

<!-- New or updated tests; each must import _isolation first. -->

---

## Commits

- `abcdef0` fix: description

---

## Environment

- saropa_translate commit:
- Python version:
- Ollama version / model tag (if relevant):
- Consumer project and target path (if relevant):
