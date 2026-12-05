# BUG: Fix Plural Texts deletes the only singular text when the wider keyword holds plural wording

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-05
Area: Tooling
File: `scripts/.shared/hub/write/plural_forms.py` (`pair_choice`, line ~121 at `b53b61ac`)
Locales: `fr`, `pt` observed; any locale whose `one` serves more counts than `=1`
Severity: High

---

## Summary

For a `=1` / `one` pair in French or Portuguese, `plural_forms --apply` removes `=1` whenever the
`one` text writes `{count}`, without judging whether that text is worded as singular. The correct
singular sentence is deleted, the remaining `one` text reads "1 tentatives restantes", and the
`icu.selector_overlap` finding that pointed at the text disappears.

The app's display does not change: with `one` after `=1`, Flutter already showed the `one` text.
The wrong wording was live before the run. The run discards the only correct text and the signal
that something is wrong.

---

## Attribution Evidence

```bash
grep -rn "ENGINE_NAME = \"plural_forms\"\|def pair_choice\|def shows_number" scripts/.shared/hub
# scripts/.shared/hub/write/plural_forms.py:54: ENGINE_NAME = "plural_forms"
# scripts/.shared/hub/write/plural_forms.py:85: def pair_choice(...)
# scripts/.shared/hub/validate/icu.py:203: def shows_number(body: Parsed, argument: str) -> bool:
```

---

## Reproducer

Consumer: jupiter-tablet, run `plural-forms-20261204T182734Z-981f5c64` (provenance records with <!-- secret-guard: allow (backup run ID) -->
`"engine":"plural_forms"`). Before and after values are in
`D:\src\jupiter-tablet\tmp\gitsync-shared-backup-20261205.patch`.

| Key | Locale | Before | After | Shown for 1 (before and after) |
|---|---|---|---|---|
| `restoreSnapshotTriesLeft` | `fr` | `=1{1 tentative restante} one{{count} tentatives restantes} other{...}` | `=1` removed | `1 tentatives restantes` |
| `restoreSnapshotTriesLeft` | `pt` | `=1{1 tentativa restante} one{{count} tentativas restantes} other{...}` | `=1` removed | `1 tentativas restantes` |
| `restoreSnapshotWrong` | `fr` | `one{... {count} tentatives restantes.}` | `=1` removed | plural wording |
| `restoreSnapshotWrong` | `pt` | `one{... Restam {count} tentativas.}` | `=1` removed | plural wording |
| `wakeSnooze` | `fr` | `one{Réveil {minutes} minutes}` | `=1` removed | `Réveil 1 minutes` |
| `wakeSnooze` | `pt` | `one{Adiar {minutes} minutos}` | `=1` removed | `Adiar 1 minutos` |
| `wakeSnoozed` | `pt` | `one{De volta em {minutes} minutos}` | `=1` removed | `De volta em 1 minutos` |
| `wakeSnoozed` | `fr` | `one{De retour dans {minutes} minute}` | `=1` removed | `De retour dans 1 minute` (correct) |

Confirmation that display is unchanged: the consumer's committed
`lib/l10n/app_localizations_fr.dart` and `_pt.dart`, built from the "before" values, already pass the
`one` text as the `one:` argument (e.g. `one: '$count tentatives restantes'`).

---

## Root Cause

`pair_choice` (`scripts/.shared/hub/write/plural_forms.py`):

1. Line 110: `flutter_twin_is_exact(locale, "one", {1})` is False for `fr` and `pt`, since `one`
   also serves 0 (`cldr_plurals.FLUTTER_RULE`, `one_0_1_many`).
2. Line 118: the two bodies differ.
3. Line 121: `return exact if shows_number(body, block.argument) else None` removes `=1` as soon as
   the `one` body writes the count. `shows_number` (`scripts/.shared/hub/validate/icu.py:203`) only
   looks for `{count}`, `#` or a nested block. It says nothing about noun or verb agreement, so a
   `one` body that is a copy of `other` passes.

The comment at line 120 records the owner ruling that removing `=N` is correct where the keyword
writes the number. That ruling assumes the keyword text is worded correctly for the counts it
serves; nothing checks the assumption.

The guards after the choice do not catch it: `extra_ranges` (lines 177-187) checks only that the
result parses, has no overlap and adds no `=N` spread.

The check on line 121 also ignores order. gen-l10n keeps the later of a pair
(`cldr_plurals.flutter_arguments`, lines 324-336), so where `=1` comes after `one`, removing `=1`
does change what the app shows.

`test_wide_keyword_with_the_number_keeps_the_keyword` (`hub/tests/test_plural_forms.py`) uses
placeholder bodies only, so no case covers a plural-worded `one`.

---

## Learned After Filing

### How a Flutter 3.32.8 app picks the text

- gen-l10n maps `=1` and `one` to the same `one:` argument (`flutter_tools/lib/src/localizations/gen_l10n.dart:263-273`). It reads the parts last to first and keeps the first seen, with a warning for the other (`gen_l10n.dart:1322-1360`). A `one` written after `=1` overrides it.
- intl 0.20.2 answers 0, 1 and 2 from `zero`, `one` and `two` when given, then asks the locale rule (`intl-0.20.2/lib/intl.dart:329-340`). French and Portuguese select `one` for 0 and 1 (`lib/src/plural_rules.dart:296-304`, `429-437`; `pt_PT` uses another rule, line 593). The hub's copy: `hub/validate/cldr_plurals.py:269-275`.
- So `=1{literal 1 ...}` with no `=0` shows "1 ..." at a count of 0, and `one{plural wording}` shows plural wording at 1.

### Consumer effect (jupiter-tablet)

- 4 keys showed plural wording at 1: `restoreSnapshotTriesLeft`, `restoreSnapshotWrong`, `wakeSnooze`, `wakeSnoozed` (French `wakeSnoozed` was already correct).
- 33 French and 30 Portuguese keys had `=1` with a literal 1 and showed "1" at a count of 0.
- Both were corrected there by hand to `one{{count} <singular>}`, keeping real `=0` branches. Record: `D:\src\jupiter-tablet\plans\history\2026.12\2026.12.05\french-portuguese-count-of-one.md`; the ARB changes were uncommitted when read.

### What the hub did with the corrected form (read at `b53b61ac`)

| Text | Result before the fix |
|---|---|
| `one{{count} singular}` with no `=0` | Accepted; no pair, so Fix Plural Texts never touched it |
| `=0{...} one{{count} singular}`, English `=0` and `=1` (`saverItemsLeft`, `talkFinishedToday`, `talkStars`) | Refused as `icu.skeleton` (lost `=1`): the swap was judged among all English selectors, where `=0` takes the count 0 and `=1` looks exact. Never rewritten by Fix Plural Texts |
| `=1{literal 1}` with no `=0` in `fr`, `pt` | Already flagged `icu.exact_form_shared` (`hub/validate/__init__.py:128`, `hub/validate/icu.py` `exact_spread`) |

Whether the consumer's runs listed the 63 zero-count texts on Problems before the hand edit: unverified.

---

## Suggested Fix

- In `pair_choice`, before returning `exact` at line 121, return None (leave for a hand edit) when
  the keyword body equals the `other` body while the `=N` body differs from it: the keyword text is
  then not singular wording. This covers `restoreSnapshotTriesLeft` (fr, pt), `restoreSnapshotWrong`
  (fr), `wakeSnooze` (fr, pt) and `wakeSnoozed` (pt).
- That test misses `restoreSnapshotWrong` (pt), where `one` and `other` differ and both are plural.
  Covering it needs a stricter rule (remove `=N` only when the keyword body matches the `=N` body
  with `{count}` in place of the digit, otherwise show both for a person). This narrows the owner
  ruling and needs the owner's decision.
- Keep a finding on texts left this way, with the discarded-by-Flutter `=1` wording visible as the
  suggested source for the hand edit. For `fr` and `pt` the correct `one` text must read right for
  0 and 1 and write `{count}`.

---

## Changes Made

The owner approved a code fix after the report was filed.

- `hub/write/plural_forms.py` `pair_choice`: where the keyword serves more counts than `=N`, `=N` is removed only when both texts are the same, or the keyword is the `=N` text with the count placeholder in place of its one standalone number (`_same_words`). Writing the number is no longer enough. This narrows the earlier owner ruling.
- Same function, exact keyword (German `one`): when `=N` is worded like `other` and the keyword is not, neither is removed.
- `hub/validate/icu.py` `_selectors` (line ~129): an English `=N` may be written as its keyword wherever the language's `=N`, judged beside `other` alone, is shown for other counts. `=0{...} one{{count} ...}` is accepted in `fr` and `pt`.
- `hub/validate/findings.py`: `VALIDATOR_VERSION` 10.
- `=1` literal text without `=0` in `fr` and `pt`: no code change; the existing check flags it. A test now covers `pt` and `fr`.
- Wording: `docs/contracts/plural-forms.v1.md`, `plural_forms.preview.left` (`en/plural_forms.json`), `problems.plurals.left` (`dashboard/strings/problems.en.json`), `CHANGELOG.md`.

- Found on verification: `mcp.check.icu.selector_overlap.fix` (`en/mcp.json`, returned by the MCP check explanation) still told the reader to remove `=N` and keep the wider keyword with the number in it. It now says to make the keyword's words right first.

---

## Resolution (verified 2026-12-05)

- The Reproducer shapes, with placeholder `other` bodies filled in, run through `extra_ranges`: the plural-worded `one` cases (including Portuguese `restoreSnapshotWrong` and `=1` written after `one`) are left unchanged and listed for a hand edit; the correctly worded French `wakeSnoozed` shape is still fixed.
- jupiter-tablet `app_fr.arb` and `app_pt.arb`, read only: `restoreSnapshotTriesLeft`, `restoreSnapshotWrong`, `wakeSnooze` and `wakeSnoozed` hold singular wording in `one`.
- The changed `plural_forms.preview.left` and `problems.plurals.left` sentences have no entry in the French catalogs, so no stale translation of them exists.

---

## Resolution of the remaining limits (2026-12-05)

- Literal number in a keyword form: `icu.exact_form_shared` now also flags a `zero`, `one` or `two` text that writes its own number as a whole digit run, never writes the count, and is shown for other counts (validator version 11). Fix by rule puts the count in place of the digit (refused where the count is written outside the block). The request plan and the English pairing follow it. Real files, read only: 321 contacts texts flagged (185 untranslated English copies, 136 translated), 0 in jupiter-tablet, saropa_kykto and saropa_radiance_vector.
- Not detected, because it needs grammar: plural wording under `one` ("{count} fichiers"); a number written as a word ("un fichier", "один файл"), which cannot be told from a word agreeing with a number; a suffixed or joined digit ("1er", "1-й").
- Digit-less `=1` kept on purpose: no rule over the language files can know that the app never passes 0, so the check stays. It's Fine accepts one exact text; `audit` and `levels list` now honor it, as Problems, the problems export, the known-problems gate and `levels preview` already did. No acceptance was written into any project.
- Damage by the old rule: one Fix Plural Texts backup on this machine (jupiter-tablet, 8 texts the current rule refuses), all 8 now worded in the singular. Git history since 2026-12-03 (all refs) and uncommitted ARB files of contacts, contacts.old, jupiter-tablet, saropa_kykto, saropa_radiance_vector and saropa_translate: no old-rule damage still present.
- Found by the same scan: 306 uncommitted contacts texts lost their `=1` singular to redo run `redo-20261204T224717Z-94919386`. Reported in `bugs/qa_queue/contacts_mt_plural_singular_text_dropped_by_redo.md` with a stub in contacts; the request-plan cause is open in `bugs/infra_translate_one_form_written_from_english_other.md`.
- Tests: `test_plural_literal_keyword.py` (new).

---

## Tests Added

- `hub/tests/test_plural_forms.py`: `test_wide_keyword_in_other_words_never_deletes_the_exact_text`, `test_exact_text_that_is_the_plural_copy_never_replaces_the_keyword`, `test_hand_corrected_form_is_left_as_it_is`; `test_wide_keyword_with_the_same_words_keeps_the_keyword` replaces the placeholder-body test.
- `hub/tests/test_plural_overlap.py`: `test_hand_corrected_one_is_accepted_with_or_without_zero`, `test_literal_one_without_zero_is_flagged_where_one_holds_zero`.
- `hub/tests/test_validate_garble.py`: version assertion updated.
- Before the code change, the two plural files: 47 tests, 8 failing subtests. After: 14 related files, 351 tests passed; 9 more files (repair CLI, preview, health, problems export, l10n), 182 passed; `test_strings_fragments`, `test_l10n_config`, `test_plural_forms`, 34 passed.
- Not run against real project data. No model or translation run. Extension unit tests not run.

---

## Commits

- `a08e3b66` fix: Fix Plural Texts keeps the only singular wording

---

## Finish Note (2026-12-05)

Closed. Remaining limits:

- At closing, no check read a literal number or plural wording inside a `one` branch (see "Resolution of the remaining limits").
- `=1` texts with no digit that the consumer left on purpose because no call passes 0 or 1 is clamped away (for example `unreadRowTitleDots`) still fit the `icu.exact_form_shared` condition; the hub does not know call sites.
- Pairs whose keyword is reworded rather than equal (including the Bengali shape the earlier ruling covered, when the words differ) now wait for a hand edit.
- Texts already removed by the old rule are not restored by this fix.
- Translations of the changed `problems.plurals.left` sentence were not updated.

---

## Environment

- saropa_translate commit: `6ff6cbe2` (when read)
- Python version: not run
- Consumer project and target path: jupiter-tablet, `lib/l10n/app_fr.arb`, `lib/l10n/app_pt.arb`
- Flutter 3.32.8, intl 0.20.2
- Nothing was run to file this; the analysis is from source, the patch and the generated Dart.
- Fix tests: `D:\Tools\Python\Python314\python.exe -m unittest <files>` in `scripts/.shared/hub/tests`.

---

## Finish Report (2026-12-05)

Covers `422d597c`, `fc9905e1`, `721c5744`, `ab2ea310` and the review pass `d57b4e73`.

- `422d597c`: the MCP fix text for `icu.selector_overlap` no longer advises removing the only singular form.
- `fc9905e1`: `icu.exact_form_shared` also flags a `zero`, `one` or `two` form that writes its own number as a digit where Flutter shows it for other counts (validator version 11). It's Fine is honored by audit, scan and levels. The defect where a run writes a `one` form from English `other` was filed.
- `721c5744`: a keyword swapped in for an ARB `=N` (and an English literal `one{1 file}`) is asked with the `=N` words and the count placeholder. Engine writes that word every form of a pair like `other` over an old text with its own wording are refused (`singular_wording_lost`). Prompt version 8.
- `ab2ea310`: the bug file was set to Fix Ready.
- Review pass `d57b4e73`. Nine findings were verified; all nine were confirmed and fixed:
  1. The `=N` source is used only when its placeholders, tags, line breaks and edge spaces match English `other`.
  2. The guard is narrowed to ARB languages whose keyword also serves other numbers, an English with its own wording, and an unchanged English. Refused answers are held (`plural_singular_kept`) instead of being retried every run.
  3. The `=N` source is restricted to the ARB cardinal swap; `zero` and `two` get their own hint.
  4. Same-argument blocks pair by order in the guard.
  5. It's Fine acceptances are read from the run's own settings folder through `collect`, `record_audit`, `plan_run` and their callers.
  6. A damaged `protected.jsonl` becomes `AuditError` in audit and scan.
  7. Fix by rule skips forms accepted for `icu.exact_form_shared`.
  8. An English keyword with its own digit beside an outside count gets the number-outside rule on its first request.
  9. The refusal is a plain sentence with its fix wherever it is shown, including a new `plural_singular_held` notice.
- Tests: 42 hub test files and 3 bench test files were run one process each with an isolated cache. All passed except `test_translate_idle_gap`, which failed 2 of 3 runs on the same tree. It exercises only `memory/_jsonl` caching, which no change here touched. Ten extension unit test files pass (496 tests). `scripts/build.py check` passed.
- No model or translation run was made. Open item: `bugs/infra_translate_one_form_written_from_english_other.md` stays Fix Ready until an owner-approved run shows the model's answers to the new `one` request.

### Hardening and Accept as Is (2026-12-05)

- `bc696b10` hardening:
  - Each hold code has its own run line, end-of-run notice and Problems sentence, and an unknown code reads neutrally; a test checks that every code in `parking.HOLD_CODES` has a sentence.
  - A background job holds a refused `one` form the way a run does (`runner.park_singular_kept`).
  - The `one` form frame is judged by the validator's own parity comparison, and one function (`units.form_number`) decides a form's number for every hint and digit path.
  - A changed English is recognized from the provenance record of the old text when the level history has no source hash. A text with neither record stays guarded on purpose, and the Bengali number-word case is a documented, tested limit.
  - `coverage_report` passes its settings folder to the audit, and the prompt version 8 note says texts held under version 7 are sent again once.
- `35b067b1` Accept as Is: a held `plural_singular_kept` row on Problems saves the held answer on one click, as an owner write with a backup and Undo.
  - The CLI is `translate.py set <project> <key> <locale> --accept-held`.
  - It refuses when the English or the text on disk changed since the park; parks now record `previous_hash`.
- `9f383215` commits a pending changelog heading edit (0.6.0) found in the working tree, on its own.
- Tests (each file in its own process with an isolated cache), all passing:
  - Hub: `test_singular_one_source` (44), `test_held_reasons` (7, new), `test_write_set_cli` (15), `test_causes` (20), `test_redo` (34), `test_run_preview` (13), `test_write_commit` (32).
  - Earlier in this pass, the subagents also ran `test_plural_number_hardening`, `test_engine_run`, `test_engine_followups`, `test_cli_json_flags`, the l10n tests, and the i18n `test_project_mode` and `test_coverage_report`.
  - Extension: `problems.held` (28), `problems.screen` (72), `causes` (18), `contract` (13); the subagents also ran `problems.controller`, `inventory`, `style.guards` and `markers.guards`.
  - `scripts/build.py check` passed.
- Open items:
  - `problems-export.v1` does not list held texts.
  - The prompt version stays 8 for the stricter frame check.
  - The new strings are English only.
  - No real VS Code screenshot of Accept as Is was taken.
  - The model's answers to the new `one` request still need an owner-approved run (`bugs/infra_translate_one_form_written_from_english_other.md`, Fix Ready).

---

## Review Follow-up (2026-12-05)

Six review findings on `d7f3b83d..88f2a762`. All six were confirmed and fixed.

Findings 2, 3, 4 and 6, fixed in `202edc91`:

- Preview rows held for lost singular wording reused the run's sentence, which points to Accept as Is on Problems, although a preview parks nothing. Fix: the preview has its own sentence (`engine.run.preview.singular_kept`), which names a real run of the language and then Problems.
- The run's held line printed `set <project> ...`, which could not be run. Fix: it prints a full `set --accept-held` command (this Python, the entry script, settings folder, project, resource), quoted for PowerShell or a POSIX shell.
- The singular frame check did not count `#`, so a form that `icu.hash_count` refuses was asked for on every run. Fix: the count must match English `other` (`icu.pound_count`), nested selects included.
- The write guard read the old text's English from the provenance file for every string written. Fix: history is read only when the two strings show a lost wording.

Findings 1 and 5, fixed in `603e94e3`:

- Finding 1: Accept as Is saved an answer the card never showed, and `set --accept-held` wrote the newest park's answer even after a later run parked another one. Fix: held rows in `run-dry.v1` carry `current`; the card shows Kept text beside Held answer and offers Accept as Is only when both are known; the click passes `--answer-hash` (`sha256:` of the answer shown); `set` refuses a different newest answer, and the screen reads the held list again after a refusal.
- Finding 5: a park without `previous_hash` was judged by the English alone, so a hand edit saved after it was overwritten. Fix: the provenance history stands in for the pin; the newest record at or before the park must hold the text on disk and no record may follow the park.

Completion of finding 1 for the terminal: the held line's command had no `--answer-hash`. It now carries the hash of the held answer, and the line shows that answer.

Behavior changes:

- An old park with no provenance record from before the park is refused, and the line points to Write by Hand.
- Edit on a held row starts from the file's text.
- The French dashboard strings have no entries for the two new card labels (`problems.row.kept_text`, `problems.row.held_answer`).

Tests (one file per process, isolated cache), all passing:

- `202edc91`: `test_singular_one_source` (49), `test_held_reasons` (7), `test_run_preview` (13), `test_plural_literal_keyword` (15), `test_plural_number_hardening` (46), `test_plural_overlap` (28), `test_validate_parity` (15), `test_spans_icu` (20), `test_ordinal_forms` (16), `test_plural_forms` (19), `test_engine_run` (29), `test_write_set_cli` (15), `test_write_levels` (19), `test_parity_gaps` (29), `test_engine_encode` (24), `test_engine_ladder` (28), `test_cli_run_locale` (4), `test_redo` (34), `test_l10n_hardcoded` (11), `test_l10n_config` (8), `test_variety_preview` (9).
- `603e94e3`: `test_accept_held_pins` (10, new), `test_store_models` (63); extension `problems.held` (30), `problems.screen` (74), `problems.controller` (87), `translate.controller` (98).
- Held-line command: `test_singular_one_source` (49, now asserting the hash and the refusal of a wrong one), `test_accept_held_pins` (10), `test_engine_run` (29), `test_write_set_cli` (15), `test_held_reasons` (7), `test_l10n_hardcoded` (11), `test_l10n_config` (8).
- `scripts/build.py check` passed.

Commits: `202edc91`, `603e94e3`, `cf1d551c`. No model or translation run was made.
