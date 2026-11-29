# Follow-up: ordinal spelling dictionary

Status: not started. Created 2026-11-29.

## Goal

A per-language dictionary of how ordinal numbers are written (for example French `1er`, `2e`), fed
into the translation prompt for `selectordinal` branches, so the model is told the written form and
not only the category names.

## Tasks

1. A table per target locale: for each ordinal category in `hub/validate/cldr_plurals.py`, the
   written suffix or pattern, with the source of each entry. Gendered forms (French `1er`, `1re`)
   are listed as variants.
2. `bench/adapters/base.py` `icu_instructions` and the hub branch hint (`hub/prompts/units.py`) name
   the written form; a locale without an entry keeps the current wording.
3. Tests on the built prompt text.

## Acceptance

Tasks 1-3 done, with the isolated test suites passing. No model run is part of this task.
