# Language table: flags, names, short links and aligned columns

## Summary

The per-project language table drew a text badge ("BG") instead of a flag and the bare code ("bg") instead of the name for 19 languages, its row links were long ("Translate Only German", "Fix 134 in Problems"), and its columns did not line up from row to row. Two commits fixed those, and a code review of them found six further defects, all fixed in the working tree with tests.

## Commit c0ca859b: flags and English names

- 21 unmodified flag-icons 7.6.0 SVGs added to `dashboard/flags/` (bg, cz, dk, gr, ee, fi, hr, hu, lt, lv, my, no, ro, sk, si, rs, se, es-ct, mx, ca, hk); provenance in `docs/PROVENANCE.md`.
- `dashboard/js/screens/flags.js` maps every target language to a shipped flag.
- `hub.prompts.languages.ENGLISH_NAMES` gained the 19 missing names.
- `test_locale_list_sync.py` fails when a target language has no flag, no flag file (subdivisions included) or no name.

### Flag choices

- **Catalan (ca):** Catalan has no country, so it takes the flag of Catalonia, flag-icons' subdivision file `es-ct`. The Spanish flag would mislabel the language as Spanish; the Andorran flag stands for a small share of speakers.
- **Tamil (ta):** India's flag, where most Tamil speakers live (Sri Lanka and Singapore are the other options, with far fewer speakers).
- **Latin American Spanish (es-419):** stays null on purpose. Latin America has no single flag, and picking one country's flag (Mexico) would mislabel the other countries; `country()` falls back to the Spanish row's flag. Mexican Spanish (es-MX) has its own Mexico flag.

## Commit 9889846d: short links and fixed columns

- Row links shortened: **Fix {n}**, **Translate**, **Translate {n}**, **Check {n}**. Each keeps a tooltip and aria-label that names the language and the act (`overview.row.*_aria` strings); the unused long keys were removed.
- Each row's main line became a CSS grid with one fixed column template (name, bar and percent, count, status, spinner, fix buttons, menu), parts placed by column name, so a hidden part leaves its cell empty. "N to translate" never wraps and carries its full text as a tooltip. Below 940 px the row fell back to a wrapping line.

(Commit 5caed678, in the same range afterward, added the same 19 languages to `CHINESE_NAMES` for the Index-Translate prompt.)

## Review fixes

1. **Catalonia flag code.** `"ca": "es-ct"` put `es-ct` into `SHIPPED`. `Intl.DisplayNames` throws on `ES-CT`, so the Settings flag pick showed the raw code, and the extension's `COUNTRY` pattern `/^[a-z]{2}$/` refused `es-ct`, so choosing it was dropped silently. `COUNTRY` in `extension/src/screens/tabs/settings.ts` is now `/^[a-z]{2}(-[a-z]{2})?$/` (used by `cleanVscode` and `flag`). `countryName()` in `dashboard/js/screens/tabs/settings.js` reads subdivision names from a `SUBDIVISIONS` table of string keys; `settings.flags.region.es_ct` ("Catalonia") is in `dashboard/strings/settings.en.json`.
2. **Fix column covering the menu.** The fixed 14em fix column let two buttons ("Fix 1,234" and "Translate 11,764") spill over the "..." menu. The column template moved to the list (`.ov-rows`); each `.ov-row` and `.ov-row-main` is a `subgrid`, so the fix column is `max-content` sized once across all rows: the widest row's buttons set it, every row still lines up, and the menu column after it is never covered.
3. **Sideways scroll under a larger font.** The switch to the wrapped row was `@media (max-width: 940px)` while the columns were in em. The list's section is now a size container (`container: ov-languages / inline-size`) and the switch is `@container ov-languages (max-width: 60em)`, in em, so it follows the list's width and the font. All tracks are in em, and the name, bar and count tracks shrink to their minimums (minmax) before anything overflows. The 600 px toggle rule moved to `@container ov-languages (max-width: 36em)`.
4. **Serbian script.** `ENGLISH_NAMES["sr"]` is "Serbian (Cyrillic)" and `CHINESE_NAMES["sr"]` is "塞尔维亚语（西里尔字母）", matching `hub.validate.script`, which lists sr as Cyrillic.
5. **Name test.** `test_every_target_language_has_a_name` requires a non-empty name that is not the tag. A new `test_prompt_names_agree_with_the_schema_names` requires each plain tag's prompt name to contain `schema.LANGUAGE_NAMES`' name as whole words (allowing "Serbian (Cyrillic)", "Persian (Farsi)", "Simplified Chinese"), with one listed synonym pair (bn: Bengali / Bangla). `test_serbian_names_the_script_the_validator_checks` pins both Serbian names and the Cyrillic script.
6. **Overview test.** The check that Translate Only is not drawn again in the opened lines matched the generic "Translate". It now matches the accessible name "Translate Only German" and also asserts the button is drawn once on the closed row.

The CSS guard parser in `extension/test/unit/markers.guards.test.ts` now enters `@container` blocks, so rules inside them stay under the same guards.

## Tests

- New: `settings.tab.test.ts` "a subdivision flag such as es-ct saves; a malformed one is still refused" and "the flag pick names the es-ct subdivision Catalonia from the strings"; `overview.screen.test.ts` "the language rows share one column template sized by content, and wrap by a container query"; the two new Python tests above.
- Runs (each file alone): `test_locale_list_sync` 13 of 13 passed; `test_prompt_locale_names` 20 of 20 passed; extension `settings.tab` 156 of 156, `overview.screen` 39 of 39, `markers.guards` 4 of 4, `markers.screen` 14 of 14, `screens.status` 11 of 11, `screens.kit` 83 of 83, `webviewHtml` 6 of 6, `translate.screen` 74 of 74 passed.
- `scripts/build.py check`: passed (syntax, US spelling, changelog).
- The rendered layout of the table (fixes 2 and 3) is unverified: no screenshot was taken; the tests pin the CSS rules only.
