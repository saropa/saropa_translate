# Follow-up: ordinal spelling dictionary

> **Archived 2026-12-13.** 16 of 24 locales built; the 8 left have no CLDR rule and wait for another source (a native speaker), listed as blocked in `plans/README.md`.

Status: tasks 1-3 built for 16 of the 24 target locales (12 on 2026-11-29, `bn ru uk ur` on 2026-12-13
from CLDR 49); the other 8 have no CLDR rule to read (see "Open" below). Created 2026-11-29.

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

## Built (2026-12-13)

- Source: the CLDR 49 RBNF files (`common/rbnf/<language>.xml`, `release-49` tag of
  github.com/unicode-org/cldr), the source this plan named. `SOURCE_CLDR49` in `ordinal_forms.py`.
- Entries: `bn` (one suffix per category), `ru` (masculine, neuter, feminine), `uk` (`few` and `other`,
  three genders each), `ur` (masculine, oblique, feminine). CLDR 49's Russian plural ruleset is left out: it
  writes a Latin `e`. `PROMPT_VERSION` is 11; the Chinese prompt labels gained "neuter".
- Checked and still without an entry: CLDR 49 has no digit ordinal ruleset for `de fa pl sw tr` (only
  spelled-out words), writes bare digits for `ar he`, and writes `ika2` without the hyphen for `fil`.

## Closed (2026-12-13)

The owner ruled that there are no native speakers to ask: use the usual spelling and fix it after a
report. `de pl tr` (`2.`), `fa` (`2م`) and `fil` (`ika-2`) now carry it (`CONVENTION` in
`ordinal_forms.py`); `ar he` write bare digits, and `sw` changes with the noun class, so those three keep
the older wording on purpose. The table below is kept as it was before this ruling.

## Open (owner), before the ruling

These keep the older prompt wording. Adding one needs a source other than CLDR, such as a native speaker.

| Locale | Why there is no entry |
|---|---|
| `de fa pl sw tr` | Neither ICU 68.2 nor CLDR 49 has a digit ordinal rule for the language |
| `ar he` | Both sources write bare digits |
| `fil` | Both sources write `ika2`; Filipino spelling is `ika-2` |

Also left out: the Hindi feminine form of `other` (spelled with a candrabindu in the data).
The entries come from data older than the CLDR 49 category tables and are not checked by a native
speaker.
