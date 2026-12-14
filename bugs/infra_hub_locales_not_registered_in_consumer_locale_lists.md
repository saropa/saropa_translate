# BUG: Hub generates ARBs for locales the consumer project never registers

**Status: Resolved for projects whose files show their lists (hub finds the lists itself, registers locales for CLI runs and background jobs, with an Undo button; no tier setting and no hand-written config). A project whose files do not show which list is right is refused with the file to edit.**

Created: 2026-12-14
Area: Tooling (project config to consumer locale lists)
File: none located; no hub code writes the consumer locale lists (see Attribution Evidence)
Locales: `bg`, `el`, `fi`, `nb`, `sv`
Severity: High

---

## Summary

The hub project config for `contacts` lists 28 locales, including `bg`, `el`, `fi`, `nb`, `sv`. The hub generated `lib/l10n/app_<locale>.arb` for all five. The consumer's own locale lists were not updated, so the consumer's pre-commit l10n check rejects the files and the commit is blocked. Expected: adding a locale in the hub registers it in the consumer, or the hub refuses to generate until the consumer lists it.

---

## Attribution Evidence

Consumer config (`D:\src\contacts\scripts\.shared\l10n\setup\config.py`): `PRIMARY_LANGUAGES` (13) + `SECONDARY_LANGUAGES` (10) = 23 locales. None of `bg`, `el`, `fi`, `nb`, `sv` is present.

Hub project config (`D:\src\contacts\.saropa-translate\config.yaml`): `locales` holds 28 entries, including `bg` (line 28), `sv` (line 31), `nb` (line 32).

Consumer Dart list (`D:\src\contacts\lib\l10n\saropa_supported_locales.dart`): zero matches for `bg`, `el`, `fi`, `nb`, `sv`.

```bash
grep -rn "TARGET_LANGUAGES\|SECONDARY_LANGUAGES" D:/src/saropa_translate
# Result: one match, docs/analysis/contacts_pipeline_missed_duties.md (row D10). No code writes these lists.
```

Row D10 of that analysis rates "locale lists kept in step" as PARTIAL: "Hub project `locales` setting; no link to the Dart list."

Hub-side verification (2026-12-14): `grep -rn "PRIMARY_LANGUAGES|SECONDARY_LANGUAGES|saropa_supported_locales|ENGLISH_LOCALE_CODES" scripts/` found no code that writes any consumer locale list; the only hits were `hub/write/placeholder_cleanup.py` (prose) and `hub/validate/garble.py` (prose). Row D10 of `docs/analysis/contacts_pipeline_missed_duties.md` is PARTIAL: "Hub project `locales` setting; no link to the Dart list". So the hub had no registration step at all; none failed. `ENGLISH_LOCALE_CODES` holds `en` and the English variants (`en_GB`, `en_CA`, ...), not translation targets: the consumer's message names it only because the error text lists every locale constant, and `bg`/`el`/`fi`/`nb`/`sv` do not belong in it.

---

## Reproducer

Reproduced by the consumer's pre-commit hook on `git commit` of the five new ARBs. No model run needed.

| Check | Locale | Message |
|---|---|---|
| l10n consistency | `bg`, `el`, `fi`, `nb`, `sv` | `'<xx>' is not a recognized locale (see TARGET_LANGUAGES / ENGLISH_LOCALE_CODES in scripts/.shared/l10n/setup/config.py)` |

Two further failures in the same run came from the generated files themselves:

| Check | Locales | Count |
|---|---|---|
| Placeholder `name` used in `fixTidyActionHideContact` but not declared in the template `@meta.placeholders` | `bg`, `el`, `fi`, `nb` | 4 |
| Machine-translation repeat loop (a word repeated back-to-back) | `bg` 1, `el` 4, `fa` 2, `fi` 3, `nb` 3 | 13 |

The repeat loops overlap with `bugs/qa_queue` material (see `contacts_mt_nb_taiiku_no_hi_name_repeat_loop` for `nb`). The placeholder failure is the same key in all four files, which points at the generation step carrying a body placeholder the template lacks.

Also in the consumer working tree: `lib/l10n/app_bn.arb` holds 9 unresolved merge-conflict marker lines (consumer note: `bugs/BUG_APP_BN_ARB_UNRESOLVED_MERGE_CONFLICT.md`). `lib/l10n/app_sv.arb` is a partial run (4,379 lines against about 26,000 for the other new locales).

---

## Root Cause

Confirmed (see the grep above): no hub step registers a locale. Original candidate: the hub treats `locales` in its project config as the full source of truth for generation and has no step that writes the new locale codes into the consumer's `PRIMARY_LANGUAGES` / `SECONDARY_LANGUAGES`, `saropa_supported_locales.dart`, native locale declarations, or `ENGLISH_LOCALE_CODES`. Row D7 to D10 of `contacts_pipeline_missed_duties.md` list these as duties the old pipeline owned.

Ownership decision (owner ruling): the hub owns the whole l10n workflow end to end, so the hub registers new locales in the project's lists; it does not only refuse. Reason: the project's lists are part of the translation pipeline the old per-project scripts ran, and a refusal alone leaves every new language a hand edit in three to five files.

---

## Suggested Fix

1. Decide ownership: the hub registers new locales in the consumer, or the hub refuses to generate a locale the consumer does not list and says which file to edit.
2. If the hub registers: write the code and name into the consumer lists and keep `saropa_supported_locales.dart` and the native declarations in step. Owner ruling: no per-language tier; a new language goes into the secondary list (or the only list).
3. Run `strip_unknown_placeholders.py` (consumer `scripts/l10n/tools/`) as an after-generate step, or fix the placeholder carry-over at its source.
4. Block a write of any output that fails the repeat-loop check instead of saving it to `lib/l10n/`.

---

## Changes Made

Item 1 and 2 (registration), done for CLI runs:

- `scripts/.shared/hub/write/locale_register.py` (new): reads and writes five list formats (`py_dict`, `dart_locale_list`, `android_locale_config`, `ios_localizations`, `quoted_list`); idempotent; one backup run and one Undo (`restore --run`); a language that cannot be written into every list that applies to it is refused whole with the file and the reason (a Dart list cannot take a region tag).
- `scripts/.shared/hub/project_config/schema.py`: project-config key `locale_lists` (file, format, name, tier), validated strictly (paths stay inside the project); now an optional override, not required and not advertised.
- `scripts/.shared/hub/cli/run.py` `register_locales`: runs before the placeholder cleanup of a writing run; refused languages are removed from the run, said in the project's own output and sent as the `languages_skipped` notice (reason `locale_not_registered`, Open File on the file to edit); added languages are sent as the new `locales_registered` notice.
- `scripts/.shared/hub/causes.py`, `scripts/.shared/daemon/runner.py`, `extension/src/causes.ts`, `docs/analysis/run_failure_causes.md`: the new notice and the new skip reason, in words.
- Strings: `write.locale_register.*` in `l10n/locales/en/write.json`.
- Test: `scripts/.shared/hub/tests/test_locale_register.py` (12 tests, pass); `test_causes`, `test_settings_catalog`, `test_golden_schema`, `test_project_config_describe`, `test_run_placeholder_cleanup` pass.

Item 3 (placeholder `name` in `fixTidyActionHideContact`): not a hub carry-over defect. `fixTidyActionHideContact` is not in the contacts `lib/l10n/app_en.arb` on main (git history of that file shows it added and later removed), so the new ARBs hold a key the template no longer has; the consumer then finds `{name}` used with no template `@meta.placeholders`. The hub writes only keys the English file has (`translate/runner.py`), and `placeholder_cleanup` leaves keys English lacks alone by design; `audit.orphan_key` already reports them. Fix in the contacts project: remove the orphan key from the new ARBs or restore the English key.

Item 4 (repeat loops): already handled where the hub can block: `loop.echo` is a hard finding and `hub/translate/holding.py` holds a failing answer instead of writing it. `loop.repeat` and `loop.doubled` are soft and the hub's `loop.echo` needs the repeat to be half the text, while the consumer's check is stricter; the full gap is the open QA reports `bugs/qa_queue/contacts_mt_all_adjacent_word_repeat_loops.md` and `bugs/qa_queue/contacts_mt_nb_taiiku_no_hi_name_repeat_loop.md`, which the tool resolves. No new report filed.

Owner ruling (tier and hand-written lists removed): the per-language tier setting `locale_tiers`, catalog row C13 (`language_tiers`), its strings and test pin are gone; every new language goes into the project's secondary list, or the only list. Nobody writes `locale_lists` any more:

- `scripts/.shared/hub/write/locale_detect.py` (new): finds the lists from the project's own files by where its current languages are listed (Python `NAME = {"de": "German"}` tables, Dart `List<Locale>`, Android `<locale-config>`, iOS `CFBundleLocalizations`, Gradle `localeFilters`). Conservative: found only when every list is in a known format and unambiguous (one Python table or one PRIMARY/SECONDARY pair in one file, one hand-kept Dart list, generated Dart skipped, build/test/vendored folders not walked); two competing Python or Dart lists, a table built from others, or a filter the tool cannot read give state `unclear` and the refusal names the file to edit (Open File), and a language already in every list found is not refused. An explicit `locale_lists` block still overrides detection.
- `locale_register.py`: no `tier_of`; an entry whose tier is `primary` (a PRIMARY table beside a SECONDARY one) never takes a new language; new refusal code `ambiguous_lists`; `cli/run.py` and `translate/jobs.py` no longer need `locale_lists` to run the step.
- Project check: `health/setupchecks.py` rule `setup.language_lists_unclear` (settings note naming the file, with its fix sentence) and the additive check field `language_lists` (`state`, `text`, `file`, `files`, contract `docs/contracts/project-check.v1.md`); the console summary prints its sentence.
- Removed: `settings/fields.py` (`locale_tiers`, `DEFAULT_LOCALE_TIER`), `settings/catalog.py` row C13, `settings.row.c13.*` strings, the C13 pin and the `language_tiers` joint in `test_settings_catalog.py` (rows 147 to 146).
- Tests: `hub/tests/test_locale_detect.py` (contacts-shaped fixture, no-list project, ambiguous projects, hand edit ends refusal, explicit override, project check sentence and note), `test_locale_register.py`, `daemon/tests/test_daemon_register_locales.py`, `test_settings_catalog.py`, `test_setupchecks.py`, `test_health.py`.

Remaining (why this stays in bugs/):

1. Probed read-only against the real contacts folder: detection finds `config.py`, the Dart list, Android, both plists and Gradle, but also about ten other Python files with full-language tables of their own (NLLB code map, script maps, a second PRIMARY/SECONDARY copy in `scripts/static_data/translate_json_bundle.py`), so contacts reads as `unclear` and a run names a file to edit. Which of those tables is the one to keep in step is an owner decision; an explicit `locale_lists` block in the contacts settings (the six entries of the first version of this fix) resolves it today.
2. The project check's plain "new languages are added automatically" sentence is in the check document and the console summary; the extension's Overview card does not show it yet.
3. Native-name: only English names (hub language registry) are written; the contacts tables hold English names.
