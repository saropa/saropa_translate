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
- The rendered layout of the table (fixes 2 and 3) is unverified: no screenshot was taken; the tests pin the CSS rules only. (Superseded by the render check under Hardening.)

## Hardening

Done 2026-12-10, after the release of 0.6.6.

### Flag-name test

`settings.tab.test.ts` "every subdivision flag code has a SUBDIVISIONS entry and an English name" walks `SHIPPED` and every `LANGUAGES` value in `flags.js`. For each code containing "-" it requires a `settings.flags.region.<code>` string in `settings.en.json` and a flag pick option showing that string, which only a `SUBDIVISIONS` entry in `settings.js` produces.

### Serbian script check (read only)

No Serbian translation file or provenance file was found by name or folder in the registered projects (`saropa_translate`, `contacts`, `jupiter-tablet`, `saropa_lints`, `saropa_drift_advisor`) or in the per-machine hub data folder. The hub's own locales are `ar`, `en` and `fr`. Count of Serbian values: 0 Cyrillic, 0 Latin. `hub/prompts/languages.py` was not changed.

### Render check

The table was rendered in headless Chrome outside VS Code, from the real dashboard CSS and scripts with fixture data plus added rows (two buttons, counts up to 123,456, a model name, Catalan, `zh-HK`), at window widths 1200 and 900 px with 13 and 16 px fonts. The harness is outside the repository.

Defects found and fixed in `dashboard/css/tabs/overview.css`:

1. At 900 px and 13 px the bar column shrank below the percent's fixed width, which was drawn over the count. The column minimum is now `calc(11.75em + var(--space-2))`.
2. Just above the wrap width, short counts ("6 to translate") were cut. The count column minimum is now 7em and the container breakpoint 63em (was 60em).
3. At 900 px and 13 px "pt-BR" ran into the bar column. `.ov-row-label` now wraps the code under the name.
4. At 900 px and 16 px a count with a model name pushed the "..." menu onto its own line. In the wrapped layout the count is now `flex: 0 1 10em`.

Result after those fixes (breakpoint later raised, see Review findings), at all four sizes: no horizontal scroll, no "..." menu covered or overlapped. In the column layout (all sizes except 900 px at 16 px) every column has one left edge across rows. 900 px at 16 px uses the wrapped layout, which has no shared columns. A count with a model name is cut with an ellipsis (full text in the tooltip), as is "123,456 to translate" at 900 px and 13 px.

### Fix for doubtful rows with untranslated texts

A "May be wrong" row with untranslated texts offered only Translate, which does not clear its warning (UI style guide 7.11). `rowFix()` in `dashboard/js/screens/tabs/overview.js` now returns **Check {n}** followed by Translate (the home's Translate Only, or Translate {n}) for a row with doubtful and no wrong texts, and `fixIsDoubtful()` is true for every such row, so Check {n} is not repeated in the opened lines. A row with wrong and doubtful texts is unchanged: Fix {n} on the closed row, Check {n} in the opened lines. `overview.screen.test.ts` "a doubtful row with texts to translate has Check and then Translate on the closed row" pins both translate paths and the wrong-texts case. The Spanish row, re-rendered at the four sizes, shows both buttons with no covered menu and no horizontal scroll.

Runs after this fix, each file alone: `overview.screen` 40 of 40, `overview.controller` 69 of 69, `translate.screen` 74 of 74, `inventory` 20 of 20, `webviewHtml` 6 of 6, `strings.keys` 1 of 1, `markers.screen` 14 of 14, `markers.guards` 4 of 4, `style.guards` 40 of 40 passed.

### Review findings

1. A row with two long buttons scrolled the page sideways just above the 63em wrap width (reproduced at a 880 px window, 13 px font, "Check 1,520" and "Translate 11,764" without the home's Translate Only: page 876 px wide in 864 px). The longest pair, "Change Languages" and "Translate 11,764", needs about 69em, so the container breakpoint is now 70em. A 900 px window at 13 px now uses the wrapped layout.
2. In the wrapped layout the count reserved 10em even when short. It is now `flex: 0 1 auto; max-width: 10em`.
3. A "Not in project" row with doubtful or untranslated texts had no Change Languages on the closed row. `rowFix()` now returns Change Languages first, then Translate where offered; `fixIsDoubtful()` is false for such a row, so Check {n} is drawn once, in the opened lines. `overview.screen.test.ts` "a disk-only language with doubtful texts has Change Languages first and Check once, in its lines" pins it.

Rendered after the fixes: with the long pairs just above the breakpoint (970 px at 13 px, 1180 px at 16 px), and at 900 and 1200 px at both font sizes, no horizontal scroll and no covered menu. Just above the breakpoint at 13 px, "11,764 to translate" fits; "123,456 to translate" is cut with an ellipsis.

Runs after these fixes, each file alone: `overview.screen` 41 of 41, `overview.controller` 69 of 69, `translate.screen` 74 of 74, `inventory` 20 of 20, `webviewHtml` 6 of 6, `strings.keys` 1 of 1, `markers.screen` 14 of 14, `markers.guards` 4 of 4, `style.guards` 40 of 40, `screens.kit` 83 of 83, `screens.status` 11 of 11, `settings.tab` 157 of 157, `problems.screen` 87 of 87 passed. `scripts/build.py check` passed.

### Hardening test runs

Each file alone: `settings.tab` 157 of 157, `overview.screen` 39 of 39, `screens.status` 11 of 11, `style.guards` 40 of 40, `markers.guards` 4 of 4, `markers.screen` 14 of 14, `problems.screen` 87 of 87, `screens.kit` 83 of 83, `webviewHtml` 6 of 6 passed. `scripts/build.py check` passed.

## Status filter

Added 2026-12-10 at the owner's request: three choices above the language table, **All**, **Needs repair** and **Needs translation**, each with its row count.

### Behavior

- `rowStatus()` in `dashboard/js/screens/tabs/overview.js` decides both the row's status word and the filter match, so the counts agree with the rows. "May be wrong", "Not in project", "Not translated" and OK rows appear under All only.
- The choices use the kit's chips, as the sort does. The filter follows the title; the sort sits at the far end of the same line.
- Filtered rows are hidden, not removed, so each keeps its open state and run slot. Expand All ignores hidden rows.
- A choice with no row shows "No language needs repair." or "No language needs translation." with **Show All**, as muted text with no status icon. The same appears when a run moves the last matching row to another status.
- A hand-over from another screen to a hidden row (`rowOf()`) returns the filter to All.
- The count beside the "Languages" title was removed; the All chip carries it.

### Storage

The choice is stored as the sort is: in the panel's UI state (`filter`) and in the extension's tab memory (`statusFilter` op, `mem(ctx).filter` in `extension/src/screens/tabs/overview.ts`). `translate.ts` lists `statusFilter` in `TABLE_OPS`.

### Verification

- New tests: three in `overview.screen.test.ts` (counts and filtering; empty state; sort with filter and the remembered choice) and one in `overview.controller.test.ts` (the host keeps the filter).
- Runs, each file alone: `overview.screen` 44 of 44, `overview.controller` 70 of 70, `translate.screen` 74 of 74, `translate.controller` 118 of 118, `strings.keys` 1 of 1, `style.guards` 40 of 40, `markers.guards` 4 of 4, `markers.screen` 14 of 14, `inventory` 20 of 20, `screens.kit` 83 of 83, `webviewHtml` 6 of 6 passed. `scripts/build.py check` passed.
- Rendered in headless Chrome at 1200 and 900 px with 13 and 16 px fonts (all rows, Needs repair, empty filter): no horizontal scroll, and the title, filter and sort do not overlap. The look inside VS Code is unverified.
