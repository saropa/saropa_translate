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

## Plural rows for the 19 languages (2026-12-10)

Follow-up commit `fix: plural and ordinal rows for the 19 later target languages`. Data from sources already on the PC, nothing downloaded:

- `cldr_plurals.CARDINAL` and `ORDINAL`: CLDR 47 as compiled into Node.js 25.2.1 (ICU 77.1), `Intl.PluralRules` categories and `select` over 0-1000 and whole millions; cross-checked against CLDR 38.1 in Windows 11 `icu.dll` (ICU 68.2, `uplrules_openForType`) and, for cardinals, package:intl 0.20.3 `plural_rules.dart`. All three agree for the 19 languages. CLDR 49 is not on the PC, so a 48/49 change for these languages is not reflected (Node's CLDR 47 already differs from the module's CLDR 49 rows for es ordinal and vi cardinal).
- `FLUTTER_RULE`: read from intl 0.20.3's `pluralRules` map (0.18.1 maps the same). New rule kinds `cs` (cs, sk), `bs` (hr, sr), `lt`, `lv`, `ro`, `sl`; `flutter_category` now raises on an unknown rule name instead of silently treating it as Russian.
- `OPTIONAL_CARDINAL`: ca "many" (whole millions, as es) and cs, sk, lt "many" (fractions only), so integer UI plurals without them are not failed.
- Covers and examples: every finite integer category; examples written from the rules and checked number by number (543 counts) with Node `select` and the `FLUTTER_RULE` copy, not copied from CLDR sample lists.
- `ordinal_forms.WRITTEN`: ca and sv only, from the same `icu.dll` RBNF source as the existing rows. Left out: bg, cs, da, el, et, fi, hr, hu, lt, lv, nb, sk, sl, sr, ta (their `%digits-ordinal` is the root default `=#,##0=.`, as German's); ms (1 is the fixed text "No. 1", not a pattern); ro (`{n}a` for every number, not following CLDR's one/other split). Their prompts keep the older wording; the `selectordinal` category check still runs for all 19.
- `cldr_plurals.locale_checks(locale)` returns `LocaleChecks(plural, ordinal, flutter, ordinal_wording)` from the tables, for the Setup > Languages follow-up.
- `listed_forms` takes `flutter`: Latvian "zero" (0, 10-20, 30 ...) is not covered by `=0`, so outside Flutter both are listed while gen-l10n keeps only one. Latvian ARB `=0` texts that do not write the count are now flagged `icu.exact_form_shared`, since Flutter shows them for 10-20 too.
- Tests: `test_locale_list_sync` pins the new behavior (every offered tag has cardinal, ordinal and Flutter rows; unknown tags still get None; spot rows for cs, lt, lv, hr, sl, ro, sv, fi, ca). `bench/tests/test_spans_checks` builds its ARB answer from the Flutter-aware forms. `bench.adapters.base` gained the Chinese label for "masculine" (Swedish).

## Setup > Languages shows the checks per language

- `projconf show --json` (project-config.v1, additive) gains `plural_checks`: `{tag: {plural, ordinal}}` for every tag in `names`, read from `cldr_plurals.locale_checks`. `ordinal_wording` is left out because it is prompt wording, not a check; `flutter` is left out because test_locale_list_sync keeps it present for every offered language. Unreadable settings send `{}`.
- Setup > Languages: each language row with both checks shows one green check icon, its words ("Plural forms and ordinals (1st, 2nd) are checked") as tooltip and screen-reader text. A language missing a check shows muted gray text naming it ("Ordinals (1st, 2nd) not checked"), with a tooltip saying the tool has no rule for it yet; no warning icon, since no button can add a rule. A row from an older tool without the field shows nothing.
- Strings in `dashboard/strings/languages.en.json` only; other languages are left to the translation run.
- Tests: hub/tests test_projconf (47, OK); extension languages.tab (38, OK, two new), plus issues.controller, languageTags, overview.controller, overview.kinds, overview.screen, project.settings, strings.keys, style.guards, markers.guards, markers.screen: all pass.

## Review follow-up (2026-12-10)

A code review of the two commits above found three problems, since fixed.

- `VALIDATOR_VERSION` stayed "11", so the incremental check reused clean results made without the new rows. It is now "12", and `HARD_CHECK_VERSIONS` marks `icu.categories` and `icu.exact_form_shared` as 12.
- The benchmark prompt and checks ignored `listed_forms`' `flutter` flag, so a Latvian ARB row was asked for `=0` and `zero` both. `bench.checks.is_arb_row` now decides it for the adapters, the runner, the speed run and the re-score.
- The `cldr_plurals` import in `hub/cli/projconf.py` separated a comment from the import it explains; it now has its own comment above.
- Tests, each file in its own process: bench/tests test_spans_checks (27), test_followups (26), test_rescore (5), test_runner (17), test_speed (14); hub/tests test_ordinal_forms (16), test_validate_garble (30), test_validate_engine_output (24), test_cli_levels_preview (24), test_validate_contract (15), test_validate_locale_script (16), test_projconf (47), test_projconf_varieties (18), test_health (58): all OK. `scripts/build.py check`: PASS.

## Second review follow-up (2026-12-10)

A second review of the benchmark fix found that the `flutter` flag alone was not enough, and two guards were added.

- ARB prompts dropped `one` beside an English `=1`, though Flutter shows that `=1` text for the whole `one` category (Russian and Ukrainian 21, 31; French, Portuguese, Hindi, Bengali and Persian 0; Filipino 0, 2, 3; Latvian `=0` for 10-20). `bench/adapters/base.icu_instructions` now lists, for ARB rows, the selectors of the hub's own request plan (`hub.prompts.units.plan`), so a spreading `=N` is asked for as its keyword with the number, and kept only when the count is written outside the block.
- The benchmark checks scored the hub's correct answers as failures: a keyword in place of `=1` was `icu_skeleton`, and an `=1` that writes the count was `icu_pound` or `icu_branch_spans`. ARB rows now use `cldr_plurals.flutter_swapped`, the swap rule moved out of `hub.validate.icu._selectors` so both share it, exempt the count in `=N` branches as the hub does, and report the hub's `icu.exact_form_shared` as `icu_exact_form_shared`, so a fixed-number `=1` fails in the benchmark as in a real check. `bench.report.ICU_IDS` counts both forms.
- The changelog bullet described a Latvian fix the benchmark cannot reach (`lv` is not a benchmark locale); it now names the supported languages the change affects.
- `cldr_plurals.CLDR_VERSIONS` records, in one place, the CLDR release of each language's rows (47 for the 19 later targets, 49 for the rest). `test_intl_plural_rules` already compared the Flutter rule copy with the installed intl for every offered locale; it now also compares every cardinal row's categories with the installed intl (0.20.3 on this PC), with "other", the fraction- and million-only categories and Vietnamese `one` (absent from intl) as the stated exceptions.
- Latvian, Finnish and Czech ARB files were looked for under `D:\src`, read only: none exist (the only `lv`, `fi` and `cs` files are Android build intermediates, not catalogs), so no real-world plural values could be checked.
- Tests, each file in its own process: bench/tests test_spans_checks (29), test_followups (26), test_rescore (5), test_runner (17); hub/tests test_intl_plural_rules (11), test_validate_icu (31), test_locale_list_sync (17), test_plural_overlap (28), test_plural_number_hardening (46), test_validate_contract (15), test_plural_literal_keyword (15), test_singular_one_source (49): all OK.

## Newly failing translations on the Translate home (2026-12-10)

The version bump to "12" means stored translations can fail checks they passed before. The owner asked that each project say how many, with a button that opens them.

- Already there, reused: `hub.audit.levels.preview_checks` and `preview` (`levels preview`, default: the checks `HARD_CHECK_VERSIONS` marks newer than `VALIDATOR_VERSION - 1`), read by the extension's review check after every project check (`checks/kinds/review.ts`, field `stricter`), and Review's "Fails a newer check" group, which lists them with Redo, Approve and Edit. The project check's cache stamp includes `VALIDATOR_VERSION`, so the bump rechecks every text before the review check reads the list. No Python change was needed.
- Missing, added: a signal on the project's home. `translate.ts` `stricterCount` counts the newer-check list's texts once each (as Review counts its group) into the state field `stricter`; op `reviewStricter` opens Review with `{chip: "stricter"}` (the focus Review already accepts) and starts nothing. `translate.js` `drawStricter` draws one line under the summary lines: the warning icon, "{count} translations fail a newer check." and the link Review Them (arrow, not the tab's blue button). Zero, an unreadable list or no review result yet draws nothing. Strings in `dashboard/strings/translate.en.json` only.
- Tests: extension translate.controller (120, two new), translate.screen (75, one new), strings.keys, style.guards, markers.guards, markers.screen: all pass.
- Remaining: the count covers the checks added in the newest version only (the preview's default); a project not opened across two version bumps does not count the older bump's checks unless Review's Narrow the list sets an earlier version.

## Code review fixes (2026-12-10)

A code review of cac2296a and d747c9ab raised four findings; each was checked against the code and confirmed.

- The home count read the review check's `stricter`, which follows Review's Narrow the list (`--since`/`--check`). While one is on, the review check now also reads `levels preview` whole (`stricterWhole`), and `stricterCount` counts that one.
- Review Them kept Review's earlier language filter, every-project scope and narrowing. It now hands over `{chip: "stricter", whole: true}`; Review's `focus` resets the three and rereads the list when it was narrowed.
- Approve in the "Fails a newer check" group did not clear the text: `levels approve` refused a text with a hard finding (and an unrecorded one reads `failed`), and recorded no acceptance, so `levels preview` kept listing it. Review now marks those texts `"accept_findings": true` in the selection; `levels approve` plans them without their findings, approves them (an already approved one only gets the acceptance), then accepts exactly what `preview` reports on the current text, under the action id Review passes (`--action-id`). No protection is written. Review offers Undo, which runs the new `levels undo <project> --action-id ID --json`: it reverses the action's level records (refused whole if a text changed again since) and unaccepts its findings. A string whose only level record was undone reads as unrecorded again, so the text is back to `failed`. Test: `test_cli_levels_preview.ApproveAcceptsTests` (approve removes it from the preview, undo restores it, a later change refuses the undo).
- A second review of 0237289d raised seven findings on that Approve and its Undo; each was checked against the code and confirmed, and each fix has a test that failed before it. `levels approve --json` now reports what was written, skipped and refused (each with a code), and Review words its line, its Undo offer and the reasons with their next step from that report, also when the run exits failed after writing some texts. `LevelStore.level` and the level list share one rule (`levels.net_history`): a history whose records are all canceled by their undos, any number of times, reads as unrecorded, so a redo can be queued after Approve and Undo. The selection names the checks each row showed (`"accept_findings": [ids]`) and only those are accepted; a text with another hard finding is skipped and the line says so. The every-project view's Approve sends the same selection and action id, and its Undo runs `levels undo` per project. The Undo line is worded from the level and finding counts `levels undo --json` answers. Tests: `test_cli_levels_preview.ApproveAcceptsTests` (4 new) and `review.controller.test.ts` (4 new, 1 updated).
- The benchmark ARB prompt listed only the planned selectors. `bench/adapters/base._number_rules` now reads the hub plan's number rules from each planned form's hint (`units._with_count_hint` with the rewritten English text, `units.NUMBER_OUTSIDE_HINT`) and adds them to the prompt in the hub's own words; `defect_lines` names the rule after `icu_exact_form_shared` (the hub's `EXACT_SHARED_LINE` in the number-outside case, else the finding's own sentence).

## Tests run

Each file in its own process, from `scripts/.shared/hub/tests/`, with a temporary `SAROPA_TRANSLATE_CACHE_DIR` and the owner go-ahead, target and machine-translate variables unset:

- test_locale_list_sync: 15 tests, OK (working tree); 13 tests, OK (staged snapshot of the commit alone)
- test_prompt_locale_names: 20 tests, OK (working tree and staged snapshot)
- test_locale_tags: 5 tests, OK
- test_engine_run: 29 tests, OK
- test_variants_written_in: 5 tests, OK
- test_project_config_varieties: 23 tests, OK
- `scripts/build.py check`: PASS (syntax, US spelling, changelog)
- 2026-12-10 follow-up, each file in its own process with the same isolation: hub/tests test_locale_list_sync (17), test_intl_plural_rules (9, compared with the installed intl 0.20.3, not skipped), test_engine_followups (59), test_ordinal_forms (16), test_validate_icu (31), test_plural_forms (19), test_plural_overlap (28), test_singular_one_source (49); bench/tests test_followups (26), test_spans_checks (26): all OK. `scripts/build.py check`: PASS.

## Remaining risks

- Resolved 2026-12-10 (see "Plural rows for the 19 languages"); the rows come from CLDR 47, not 49 (see that section).
- The Chinese names for the Index-Translate vendor client remain unverified against its exact strings (same note as the module docstring).
- The script-word list that blocks qualifier stripping is a fixed set; a script named in another way is stripped.
