# Need to narrow where the error is: file lookups

## Resolution

The hub now reports Flutter plural overlaps (`icu.selector_overlap`) with file, text ID and line. Run over `D:\src\contacts\lib\l10n` (read only) it found `app_bn.arb:25072` `actionConfirmDeleteContactAvatars` and `app_bn.arb:25073` `actionConfirmDeleteContactConnections`, within 510 messages in bn, fa, fil, fr and hi; none in `app_en.arb`. The hub itself had required `one` beside `=1`; it no longer does for ARB. The contacts files were not changed.

## Original log

```json
[
  {
    "line": 406,
    "timestamp": "2026-12-03T15:08:56.371Z",
    "level": "warning",
    "category": "stderr",
    "tag": "app_bn.arb",
    "source": "debug",
    "text": "[app_bn.arb:actionConfirmDeleteContactAvatars] ICU Syntax Warning: The plural part specified below is overridden by a later plural part."
  },
  {
    "line": 407,
    "timestamp": "2026-12-03T15:08:56.372Z",
    "level": "info",
    "category": "stderr",
    "source": "debug",
    "text": "    {count, plural, =1{সম্পর্কিত প্রোফাইল ছবিটি মুছে ফেলতে চান কি?} =2{দুটি কন্টাক্ট অ্যাভাটার মুছে ফেলবেন কি?} one{সবগুলো কন্টাক্ট অ্যাভাটার মুছে ফেলতে চান কি? {count}} other{সব {count} কন্টাক্ট অ্যাভাটার মুছে ফেলতে চান?}}"
  },
  {
    "line": 408,
    "timestamp": "2026-12-03T15:08:56.373Z",
    "level": "info",
    "category": "stderr",
    "source": "debug",
    "text": "                    ^"
  },
  {
    "line": 409,
    "timestamp": "2026-12-03T15:08:56.373Z",
    "level": "warning",
    "category": "stderr",
    "tag": "app_bn.arb",
    "source": "debug",
    "text": "[app_bn.arb:actionConfirmDeleteContactConnections] ICU Syntax Warning: The plural part specified below is overridden by a later plural part."
  },
  {
    "line": 410,
    "timestamp": "2026-12-03T15:08:56.374Z",
    "level": "info",
    "category": "stderr",
    "source": "debug",
    "text": "    {count, plural, =1{আপনি কি নিশ্চিত যে আপনি ১টি সংযোগ রেকর্ড মুছে ফেলতে চান?} =2{আপনি কি নিশ্চিত যে আপনি ২টি সংযোগ রেকর্ড মুছে ফেলতে চান?} one{আপনি কি নিশ্চিত যে আপনি সর্বমোট {count} সংযোগ রেকর্ড মুছে ফেলতে চান?} other{আপনি কি নিশ্চিত যে আপনি সর্বমোট {count} সংযোগ রেকর্ড মুছে ফেলতে চান?}}"
  },
  {
    "line": 411,
    "timestamp": "2026-12-03T15:08:56.374Z",
    "level": "info",
    "category": "stderr",
    "source": "debug",
    "text": "                    ^"
  }
]
```

## Finish Report (2026-12-03)

### Commits

- 06a51abe `fix: catch Flutter plural forms that override each other, with file and line`
- 567822b6 `feat: fix button for Flutter plural forms that replace each other`
- Review corrections to both, in a follow-up commit (listed below).

### Plural overlap check (06a51abe)

- New hard check `icu.selector_overlap` for ARB values, nested plurals included: one plural block holding `=0` and `zero`, `=1` and `one`, or `=2` and `two`, which `flutter gen-l10n` compiles into one argument so the later text replaces the earlier.
- Settings-check rule `arb.template_plural_overlap` reports the same in the English template with file and line.
- ARB no longer requires, asks the model for, repairs in or previews the keyword twin of an `=N` selector. Problems rows for the check open the language file at the line; the commit check text report prints `file:line`. Validator version 5.

### Fix button and CLI (567822b6)

- Audit > Problems has a Doubled plural forms card listing the ARB language files and text counts; one press, confirmed inline, removes the `zero`, `one` or `two` form and keeps the `=N` form. Allow Changes appears in the same card when the project's changes are not allowed; a read-only project gets the hand-edit sentence instead of a button.
- `translate.py plural_forms <project> --preview|--apply` (contracts `plural-forms.v1`, `plural-forms-apply.v1`): only the removed characters leave each string literal (escapes, key order, indentation, line endings and BOM stay), the English template is never edited, and each apply makes a run backup, writes atomically and records provenance for unprotected values.

### Review corrections

- The fix removed the keyword form even where it serves more counts than `=N`: Russian `one` also serves 21 and 31, French, Bengali, Persian, Hindi, Portuguese and Vietnamese `one` serve 0 unless `=0` is there too. Flutter's `Intl.pluralLogic` gives all those counts to the same argument, so the removal changed the app's text for them to the `=N` text. The fix now removes a keyword only when the language shows it for the `=N` counts alone (`cldr_plurals.flutter_twin_is_exact`); any other text is left for a hand edit and is not counted on the card.
- The "file changed while the fix ran" reason was fixed English shown in the screen's notice; it is now the catalog line `plural_forms.reason.changed`.
- The new `plural_forms.json` catalog had no resource in `.saropa-translate/config.yaml`, so `test_l10n_config` failed (2 of 8) on a clean checkout of 567822b6 and later. The resource is added.

### Tests

- `scripts/.shared/hub/tests/test_plural_forms.py`: 2 new cases (keyword kept in ru, fr without `=0`, unknown language and no language; cut in fr with `=0` and in ja). `test_plural_forms` and `test_plural_overlap`: 21 of 21 pass. `test_l10n_config`: 8 of 8 pass after the resource entry.

### Hardening: `=N` texts shown for other counts

- What a Flutter app shows was read from the local sources: gen-l10n (`flutter_tools/lib/src/localizations/gen_l10n.dart`) maps `=0`, `=1`, `=2` to the `zero`, `one`, `two` arguments of `Intl.pluralLogic` and keeps the later of two parts; `package:intl` 0.20.2 and 0.20.3 (`plural_rules.dart`, identical) answer 0, 1 and 2 from those arguments first, then by the locale's category with fallback to `other`. `cldr_plurals` now holds a copy of those rules (`flutter_category`, `flutter_shown`, `flutter_exact_spread`); it follows intl, not current CLDR, where the two differ (Vietnamese has no `one` in intl).
- New hard check `icu.exact_form_shared` (validator version 6, hard-check version "6"): an ARB plural whose `=N` text Flutter also shows for other counts (Russian and Ukrainian `=1` for 21, 31; French, Bengali, Persian, Hindi, Portuguese `=1` for 0) and whose text does not write the number. Not flagged: an `=N` text that writes `{n}` or `#` (a `#` inside a nested plural is that plural's count; one inside a select branch is still the outer count), a block whose count is written as a placeholder outside it, languages where `=N` is exact, and non-Flutter formats. Project-check rows carry file, key and line; `levels preview --since 5` lists the values to translate again, with no translation run.
- Requests, repair and preview ask for the right shape: the unit plan writes the keyword with the number in place of a spreading `=N` (Bengali `[one, =2, other]`, Russian `[one, =2, few, many, other]`) unless the number is written outside the block; the repair swaps a flagged `=N` (plural blocks only, matched by full branch path) for the keyword with the `other` text and marks it for review; the plural preview shows the `=N` text for the counts Flutter gives it, marked wrong. `icu.skeleton` accepts an English `=N` written as its keyword where that `=N` would spread.
- Fix button rule (`write/plural_forms.pair_choice`): for `=N` beside its keyword, the keyword is removed where the language shows it for the `=N` counts alone; where it serves more counts, `=N` is removed when the keyword text writes the number or both texts are identical; anything else, and any unknown language, is left for a hand edit. A safety net refuses a cut that would add an `icu.exact_form_shared` finding. Files with only hand-edit texts are listed but never written.

### Feature: before and after in the preview

- The Doubled plural forms card lists each language file in a section that starts closed, with every change's key, text before and text after (`bdi`, the file's language), at most 100 per file and 400 in all, and "N more texts in this file are not listed here". Texts left for a hand edit get one plain sentence saying what to do. A file from an older tool without the list is one line with its count.
- `plural_forms --preview` prints the same before and after rows and the texts left for a hand edit; `--json` adds `values`, `more`, `left` and `left_files` to `plural-forms.v1`.

### Dry run on D:\src\contacts (read only, nothing written)

- Values with `=N` beside its keyword: 510. The fix button changes 454 in 5 files (459 pairs, every one removes `=N`, display unchanged because the keyword was the later part); 56 are left for a hand edit (bn 10, fa 13, fil 5, fr 12, hi 16), all with the count written outside the block and different texts in the two parts (for example `hintSearchContactCount`, `didYouKnowAnniversaryLast`).
- The CLI preview reports 454 texts in 5 files, 365 rows listed, 56 left in 5 files.
- The two `app_bn.arb` texts that started this report (`actionConfirmDeleteContactAvatars`, `actionConfirmDeleteContactConnections`) are now fixed by removing `=1`; the later `one` text was already the one shown.
- `icu.exact_form_shared` values: 167 (bn 2, fa 2, fil 1, fr 6, hi 3, pt 17, ru 60, uk 76).

### Review corrections (hardening and feature)

- The skeleton check computed the spread on English selectors that held both `=1` and `one`, so a correct Russian `one` was reported as a skeleton change; the spread is now computed with the keyword twins removed.
- The repair matched flagged branches by selector alone and could swap a `selectordinal` `=1`; it now matches by full branch path, in plural blocks only.
- A `#` inside a nested plural counted as the outer number; it now belongs to the nearest plural.
- After the fix ran, the card dropped the hand-edit sentence too; that sentence now stays until a newer check. A file from an older tool drew an empty section with "1 more text ... not listed"; it is now one line with its count.
- The fix worked out each text's cut up to five times; it is now worked out once per text. The prompt builder reuses the validator's placeholder reading (`icu.written_names`) and `cldr_plurals` keeps one table of `=N` arguments.

### Tests (hardening and feature)

- `test_plural_overlap.py`: intl rule, later-part and spread cases; `icu.exact_form_shared` reported, never flagged on correct shapes, nested `#`, English with both forms, ordinal left alone by the repair. `test_plural_forms.py`: wide keyword with the number, identical texts, hand-edit list, Vietnamese, console preview, bounded rows, JSON shape. Golden rows for the new check in `tests/golden/placeholders/icu.jsonl`.
- `extension/test/unit/problems.plurals.test.ts` and `problems.screen.test.ts`: before and after rows, closed sections, the more line, the hand-edit sentence without an attention border, the sentence kept after the fix, the older-tool line.
- Results: 95 affected Python modules, 1699 tests, 1697 pass, 1 skipped, 1 fails (`test_engines_upgrade` expects "Start Ollama" in a message this work does not touch); extension 1551 of 1551 pass; `tsc -p .` is clean; `l10n.js --check` up to date.

### Owner-approved hardening

- Flutter plural rules: every `cldr_plurals.FLUTTER_RULE` entry (26 languages) was compared with the pub cache's `package:intl` 0.18.1, 0.20.2 and 0.20.3 `plural_rules.dart` (read only); all match. The new test `scripts/.shared/hub/tests/test_intl_plural_rules.py` repeats the comparison against the newest intl in the pub cache, or the file or package folder named by `SAROPA_TRANSLATE_INTL_PLURAL_RULES`, over about 5,200 counts (0 to 2,000, round and near-round numbers up to 21 billion, 3,000 fixed pseudo-random counts up to a trillion). Without intl it skips with the reason; a setting that names no file fails. It also checks that the run-time samples (0-120 and a million) reach every category of each rule, in the copy and in intl, and that every CLDR target language has a Flutter rule. A deliberately changed Russian rule (501 no longer `one`) made the test fail at 501, 1,501 and beyond, which the old samples could not reach.
- Automatic plural repair no longer builds wrong text from `other`. It used to fill a missing form with a copy of `other` ("1 Elemente ausgewählt") and replace a spreading `=1` with the `other` text (French "1 contacts"). It now writes only text that is right by construction: a missing form copied from an `other` with no words ("#", "{n}"), and, in ARB, a spreading `=N` turned into its keyword with its own words and the count in place of its single whole-number digit `N` ("1 fichier" to "{n} fichier", which French uses for 0 and 1). Anything else is left unchanged with the skip reason `repair.skip.plural_needs_words`; the Problems plural line now says to use Fix where shown and otherwise write the form with Edit.
- Number-outside exemption of `icu.exact_form_shared`: reviewed and guarded. A block whose count is written outside it stays exempt, except an `=N` text that writes its own number in digits ("(1 файл)"), which Flutter would show beside 21 as well; the request plan applies the same guard to the English `=N` text (`icu.own_number_at`, one shared reading). A fixed number written in words beside an outside count remains exempt and is documented as a limit in `exact_spread`. The Doubled plural forms fix does not use the exemption (documented in `pair_choice`).

### Tests (owner-approved hardening)

- `test_intl_plural_rules.py`: 10 tests (copy self-checks, reader on a written sample with `_e`, unknown constructs, file lookup, the installed-intl comparison). `test_plural_overlap.py`, `test_repair_fixes.py` and `test_repair_cli.py` updated for the tightened repair (wordless copies, digit-to-count swap in French, Russian and Bengali, refusals for words, "1 of 1", "1.5", "1st", a block without `other`) and the outside guard.
- `test_engines_upgrade` (`test_a_stopped_ollama_is_said_with_the_button_to_press`) fails on a clean clone of origin/main; it passes at 05c1bd7d and first fails at c2a3d274 (`fix: start Ollama in place wherever a run or check is blocked`), so this work does not cause it and it was not changed.

### Dry run on D:\src\contacts after the hardening (read only, nothing written)

- `plural_forms --preview`: 454 texts in 5 files, 365 rows listed, 56 left for a hand edit in 5 files (unchanged).
- `icu.exact_form_shared` values: 167 (bn 2, fa 2, fil 1, fr 6, hi 3, pt 17, ru 60, uk 76); the digit guard adds none.
- Plural rows the repair considers: 581; 24 get a repair that passes the checks, 557 are left with `repair.skip.plural_needs_words`.

### Not verified

- The card and the fix were not checked on screen against a real Flutter project.
- The intl comparison covers the newest intl in the pub cache; a project pinned to an older intl is not compared unless `SAROPA_TRANSLATE_INTL_PLURAL_RULES` names it.
- The 56 contacts texts left for a hand edit were not edited; they stay on Problems.
- The Problems plural line was not checked on screen.
