# Finnish run stopped with UnknownLanguage 'fi'

Translating to Finnish, and 18 other newer target languages, with an Index-Translate model stopped with `UnknownLanguage: no language name for locale 'fi'`. A follow-up review found that a project's own language name could still reach that Chinese prompt in English, and that the tests checking the Chinese names were too weak to catch a wrong row.

## Root cause

- `hub.prompts.languages.CHINESE_NAMES` had no rows for bg, ca, cs, da, el, et, fi, hr, hu, lt, lv, ms, nb, ro, sk, sl, sr, sv and ta. The earlier English-name fix extended `ENGLISH_NAMES` only, so `name(tag, CHINESE_NAMES)` raised for those tags.
- `name()` mapped a project `language_names` override to the Chinese table only when it casefold-matched an `ENGLISH_NAMES` value. Spellings from the project picker (`schema.LANGUAGE_NAMES`: "Persian", "Filipino", "Portuguese (Brazil)") or with accents ("Norwegian Bokmål") did not match, so `builder.py` put English text into the Chinese prompt.

## Changes

- `5caed678` fix: name every supported language in the Index-Translate prompt. Added the 19 Chinese rows to `CHINESE_NAMES` and tests that every `TARGET_LOCALES` tag resolves in both prompt tables and that the two tables cover the same tags.
- `7f57fc4a` fix: put a project's language name into the Chinese prompt in Chinese.
  - `scripts/.shared/hub/prompts/languages.py`: `_fold_name()` (NFKD accent strip, whitespace collapse, casefold); `_english_index()` builds a folded-name-to-tag index from `ENGLISH_NAMES` and `schema.LANGUAGE_NAMES` (read, not copied; schema imported lazily to avoid an import cycle); `_tag_for_english()` tries the full name first (so "Spanish (Latin America)" stays on es-419), then the name without a trailing parenthetical unless the qualifier names a script ("Serbian (Latin)" is kept as written). `name()` keeps the override as written for the English table.
  - `scripts/.shared/hub/tests/test_locale_list_sync.py`: the Chinese-name test requires CJK characters and a result unlike the tag, and spot-checks fi 芬兰语, sk 斯洛伐克语, sl 斯洛文尼亚语, nb 书面挪威语, hu 匈牙利语 (sk and sl verified not swapped). A new test passes every English name from both tables as an override and expects the tag's Chinese name, plus accent, case, qualifier, script-qualifier and region cases. A second new test runs every target tag through the cldr_plurals, ordinal_forms and script lookups and expects no exception.
  - `CHANGELOG.md`: the 0.6.6 Fixed bullet now states the override behavior and that the plural-form check still skips the 19 languages.

## Per-locale validator tables

- `hub.validate.script`: every one of the 19 tags has an allowed-script row.
- `hub.validate.cldr_plurals` (CARDINAL, ORDINAL, covers, examples, FLUTTER_RULE) and `hub.validate.ordinal_forms.WRITTEN`: no rows for any of the 19. Lookups return None by design and the plural and ordinal checks are skipped; no run is stopped. Not extended here: adding CARDINAL rows requires matching FLUTTER_RULE rows (held equal by `test_intl_plural_rules`, and needing new intl rule kinds for cs/sk, hr/sr, sl, lt, lv and ro verified against the installed intl), examples for every addable category (`test_engine_followups`), and ordinal written forms. Also, cs, sk and lt "many" applies only to fractions and would need to be optional for integer UI counts.

## Tests run

Each file in its own process, from `scripts/.shared/hub/tests/`, with a temporary `SAROPA_TRANSLATE_CACHE_DIR` and the owner go-ahead, target and machine-translate variables unset:

- test_locale_list_sync: 15 tests, OK (working tree); 13 tests, OK (staged snapshot of the commit alone)
- test_prompt_locale_names: 20 tests, OK (working tree and staged snapshot)
- test_locale_tags: 5 tests, OK
- test_engine_run: 29 tests, OK
- test_variants_written_in: 5 tests, OK
- test_project_config_varieties: 23 tests, OK
- `scripts/build.py check`: PASS (syntax, US spelling, changelog)

## Remaining risks

- Plural and ordinal category checks skip the 19 newer languages until cldr_plurals, FLUTTER_RULE and ordinal_forms get verified CLDR 49 and intl data.
- The Chinese names for the Index-Translate vendor client remain unverified against its exact strings (same note as the module docstring).
- The script-word list that blocks qualifier stripping is a fixed set; a script named in another way is stripped.
