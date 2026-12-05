# BUG: A run replaces a singular "=1" text with a "one" form written from English "other"

**Status: Open**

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

---

## Tests Added

---

## Commits

---

## Environment

- saropa_translate commit: when read, the tree holding validator version 11
- Model tag recorded by the run: qwen3.5:9b, prompt version 7
- Nothing was run against a model to file this.
