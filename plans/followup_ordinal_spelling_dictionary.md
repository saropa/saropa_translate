# Follow-up: ordinal spelling dictionary

Status: tasks 1-3 built for 12 of the 24 target locales; 12 locales wait for a sourced spelling
(see "Open" below). Created 2026-11-29.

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

## Built (2026-11-29)

- Table: `scripts/.shared/hub/validate/ordinal_forms.py`. Source: the CLDR RBNF ordinal rulesets in
  the ICU shipped with Windows 11 (`C:\Windows\System32\icu.dll`, ICU 68.2, CLDR 38.1), read locally.
- Entries: `es fr hi id it ja ko nl pt th vi zh` (and `en` for reference).
- Prompts: the hub ordinal branch hint and `icu_instructions` name the written form.
  `PROMPT_VERSION` is 4.
- Tests: `scripts/.shared/hub/tests/test_ordinal_forms.py`.

## Open (owner)

These keep the older prompt wording. Adding one needs a source the owner accepts (for example the
CLDR 49 `common/rbnf` files, which are a download, or a native speaker).

| Locale | Why there is no entry |
|---|---|
| `de fa he pl ru sw tr uk` | The local ICU has no ordinal rules for the language |
| `bn ur` | The local ICU falls back to the English rules |
| `ar` | Its rules are a copy of the root default ("digits and a period") |
| `fil` | The data writes `ika2`; Filipino spelling is `ika-2` |

Also left out: the Hindi feminine form of `other` (spelled with a candrabindu in the data).
The entries come from data older than the CLDR 49 category tables and are not checked by a native
speaker.
