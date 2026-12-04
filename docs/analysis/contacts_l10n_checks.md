# Checks and processing in the contacts l10n scripts

Snapshot, 2026-12-04. Source: `D:\src\contacts\scripts\l10n\README.md` and the scripts it names, read only (nothing was run in contacts). Hub paths are relative to `scripts/.shared/` unless they start with `extension/` or `docs/`.

Verdicts:

- **Covered**: the hub already does it; the hub place is named.
- **Built**: general, missing from the hub, built by this change.
- **Excluded**: not brought in; the reason is given.

## Per-value checks (the value gate, `mt_value_gate.py` and `mt_output_validator.py`)

| Contacts check | What it finds | Verdict | Hub place |
|---|---|---|---|
| V1 placeholders, runtime tokens, token counts | Placeholder set or count differs from English | Covered | `hub/validate/parity.py:42` (`parity.count`) |
| V1 ICU parity | Plural or select structure differs, translated keyword, no `other` | Covered | `hub/validate/icu.py:55` (`icu.*`) |
| V1 brace balance, nested braces, digit-start `{1,}`, `={` joins, invalid tokens `{firebase ID}` | Broken braces | Covered | `hub/validate/format.py:36` (`brace.imbalance`), span parser `hub/spans/` (`icu.parse`) |
| V1 mangled `__PH0__` sentinels | Mask left in the value | Covered | `hub/validate/residue.py:57` (`residue.mask`) |
| V1 markdown bold `**`, "Here is the translation", `### ` | The model chatted instead of translating | **Built** | `hub/validate/garble.py` (`leak.commentary`, hard) |
| V1 code artifacts (`std::`, `nullptr`, `SharedPointer<`) and stray fragments (`}/>`, `},'`) | Code the model invented | **Built** | `hub/validate/garble.py` (`leak.code`, hard) |
| V1 hallucinated XML tags | Tags English lacks | Covered | `hub/validate/parity.py:42` (markup span counts) |
| V2 empty | Empty value | Covered | `hub/validate/format.py:29` (`empty`) |
| V3 echo of English | Value equals English | Covered | `hub/validate/script.py:191` (`english.leftover`); allowed-identical list in project config (`hub/project_config/schema.py`) |
| V4 key-name fabrication (locale word for "enum", bare ISO code) | Text built from a key name | Excluded | Built from one contacts incident: its word lists come from that app's country keys (`countryAdjectivalAL`). The general part (text unrelated to English) is the meaning check `i18n/semantic_check.py`. |
| V5 English source repeated in the value | English sentence kept beside the translation | Covered | `hub/validate/script.py:191` (`english.leftover`, share of kept words) |
| V6 wrong script | Letters of another script | Covered | `hub/validate/script.py:169` (`script.wrong`) |
| V7 / V12 short name answered with a sentence ending in a period | "Groups" became a sentence | **Built** | `hub/validate/garble.py` (`label.sentence`, soft; the V12 form: three or more extra words and a final period) |
| V8 length ratio | Far too long | Covered | `hub/validate/format.py:57` (`length.ratio`) |
| V9 word stem repeated in a short label | Stem repeats | Covered in part | The doubled-word part is built as `loop.doubled`; the four-letter stem match is left out (fuzzy, contacts marks it soft and tunes it per language). |
| V10 Latin leftovers | English words left | Covered | `hub/validate/script.py:191` (`english.leftover`) |
| V11 one template stamped on 3+ keys | Same masked text on many keys | Excluded | Needs cross-key run state and the contacts country-code mask (`LATIN_CODE_RE`); the validator judges one value at a time by contract (`hub/validate/__init__.py:86`). |
| V13 repeated phrase, adjacent doubled word, one word taking half a short label | "گروپس گروپس" | **Built** | `hub/validate/garble.py` (`loop.doubled`, soft); `loop.repeat` (`hub/validate/loops.py:29`) needs three repeats |
| V14 comma-joined alternatives for a short label | "Save, Store" | **Built** | `hub/validate/garble.py` (`label.alternatives`, soft) |
| V15 English in brackets inside a non-Latin value | "نشاط (Activity)" | **Built** | `hub/validate/garble.py` (`english.bracketed`, soft) |
| V16 mojibake | UTF-8 read as Latin-1 ("Ã©") | **Built** | `hub/validate/garble.py` (`encoding.mojibake`, hard) |
| V17 one-word English label kept beside non-Latin letters | "نشاط Activity" | **Built** | `hub/validate/garble.py` (`english.word_kept`, soft) |
| V18 unknown token U+2047 | "⁇" in the value | Covered | `hub/validate/residue.py:57` (`residue.qmark`) |
| V18 "??" absent from English | Same, ASCII form | Excluded | A doubled question mark is real text in some UI copy; the hub keeps `residue.qmark` to the unambiguous U+2047. |
| V19 brand split or recased | "Saropa" became "Sa ropa" | Covered | do-not-translate terms, `dnt.count` (`hub/validate/brands.py`, `hub/validate/parity.py:42`) |
| Known-bad ledger | A value a reviewer rejected | Covered | `hub/validate/format.py:50` (`known_bad`) |
| Prompt wording, think tokens | Leaks | Covered | `hub/validate/leaks.py:34` |
| Non-prose keys (`*Url`, `*Id`) skip most checks | Fewer false findings | Excluded | Key-suffix rule tied to contacts naming; the hub decides by span kind (`url`, `email`) instead. |

## File and catalog checks

| Contacts check | Verdict | Hub place or reason |
|---|---|---|
| Keys missing from a locale (`audit_locale_key_completeness.py`) | Covered | Missing rows, `hub/health/catalogs.py:262` |
| Keys a locale has that English lacks (orphans, regen step 1, `fingerprint_stale.py`) | Covered | `hub/health/catalogs.py:317` (`extra_keys`), removal on Check > Issues |
| Stale translation: English changed after it was translated (`detect_stale_translations.py`) | Covered | `hub/audit/levels.py:117` (`source_changed`), `levels detect` |
| ARB file is not valid JSON (`arb_run.validate_arb_directory`) | Covered | `hub/health/project.py:41` (`health.error.unreadable`) |
| Values that repeat a word 3+ times (regen step 2) | Covered | `hub/validate/loops.py:29` (`loop.repeat`); Problems offers Remove Translation |
| Template `@key.placeholders` lists a name the English text does not use (`sync_arb_placeholders.py`) | **Built** | `hub/configcheck/rules_catalogs.py` (`arb.template_placeholder_unused`), a settings note with its fix sentence |
| Locale body uses a placeholder the template lacks (`strip_unknown_placeholders.py`) | Covered (detection) | `hub/validate/parity.py:42` (`parity.count`). The contacts auto-strip is excluded: hub ruling "validators never repair, no strip" (`hub/validate/__init__.py:17`). |
| Static JSON datasets through the gate (`audit_static_bundles.py`) | Covered | `hub/adapters/static_json.py` runs every validator on configured JSON resources |
| Garble audit signals a-d (`audit_garbled_translations.py`) | Excluded | Same as V4 and V11: built on contacts key names and country codes |
| Cognate allowlist audit (`audit_cognate_allowlist.py`) | Excluded | Maintains contacts' own identical-allowed data file |
| Relationship pluralizer parity (`verify_relationship_pluralizer_parity.py`) | Excluded | App-specific Dart enum |

## Processing steps

| Contacts step | Verdict | Hub place or reason |
|---|---|---|
| English regional packs (`generate_english_variant_packs.py`, `english_spelling_rules.py`) | Covered | `hub/variants/generate.py`, `translate.py variants`, "only differences" files |
| ARB manifest (`generate_l10n_manifest.py`) | Covered | `hub/cli/manifest.py:74` |
| CSV of translations into the catalogs (`insert_manual_translations.py`, `csv_import.py`) | Covered | `hub/write/import_overrides.py:122`; CSV read by `extension/src/screens/tabs/reviewModel.ts:1021` (Import Corrections) |
| Gap reports as JSON and CSV (`audit_report.py`) | Covered | `findings list --format csv`, `problems_export` (Reports > Export Report) |
| Low-quality engine export (`mt_export.py`) | Covered | `levels list --format` |
| Known-bad ledger review, remove reviewed-bad values (`rejects_review_pack.py`, `remove_reviewed_bad_values.py`) | Covered | Review tab, `set --remove`, `known_bad` |
| Restore broken ICU from English (`restore_mt_corrupted_icu_from_en.py`) | Excluded | Puts English into a translation file; the hub repairs plurals (`hub/repair/`) or lets the person edit, and a missing value already falls back to English |
| Echo registry, parked keys (`mt_echo_registry.py`) | Covered | `hub/translate/parking.py` |
| Term glossary for prompts (`mt_term_glossary.py`) | Covered | Project glossary, `hub/cli/projconf.py:887` |
| Brand list (`l10n_brands.py`) | Covered | do-not-translate terms in project config |
| After-run snapshot and revert of rejected values (`mt_value_after_run*.py`) | Covered | The hub validates before every write (`hub/validate/findings.py:158`, `is_hard_clean`) |
| Owner-run gate (`owner_run_gate.py`) | Covered | `i18n/target_paths.py:52` (`SAROPA_TRANSLATE_OWNER_GO`) |
| Back-translation audit (`mt_backtranslate_audit.py`) | Excluded | Runs a model per value; the hub's meaning check `i18n/semantic_check.py` covers meaning drift |
| SubQ meaning check (`subq_check_translations.py`) | Excluded | Paid third-party API with its own key |
| Three-way merge `lib/l10n` and `assets/l10n` (regen step 1), `@key` meta sync between them | Excluded | The contacts two-folder layout only |
| `flutter gen-l10n` smoke runs (regen steps 5 and 6) | Excluded | Runs project tools; another change builds optional project scripts |
| Strip excess `l10n.x(...)` arguments in Dart (`strip_excess_l10n_args.py`) | Excluded | Edits app code, not catalogs (Saropa Lints territory) |
| Split the generated lookup file (`split_l10n_lookup.py`) | Excluded | Contacts build-size work |
| Enrich template descriptions by key prefix (`enrich_arb_metadata.py`) | Excluded | Guesses from contacts key prefixes; the hub reports missing descriptions (`arb.template_key_no_description`) |
| Migrations, backlog renderers, one-off generators | Excluded | App-specific one-offs |
| CDN upload, publish filter, CDN and static verification, manifest probing | Excluded | Proprietary Cloudflare R2 publishing (owner: not wanted) |
| Translation runs, governor, watchdog, progress, process guard, git auto-commit | Excluded | Translation running, not checks; the hub never auto-commits |

## Unverified

- False-positive rates of the built checks on hub projects: not measured. They were copied with the contacts thresholds; the soft ones only report.
