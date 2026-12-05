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

---

## Second Harden Pass (2026-12-05)

Five review items and four weak spots on `202edc91..c9cc65b9`. Each was checked against the code; all were confirmed and fixed in `3d198f30`.

Items:

- Item 1, confirmed: `cli/run.py` called `_print_estimate(plan)` without the run's `--settings-dir` in `run()` (text dry run) and `run_preview()`, so the held line's command read the default settings folder. Fix: both pass `args.settings_dir`. Tests: `test_item1_dry_run_command_keeps_settings_dir` and `test_item1_preview_command_keeps_settings_dir` (through `run()`, the preview stopped at a refusing go-ahead stand-in with the model step replaced by a failing stub).
- Item 2, confirmed: `buildHeldRows` offered Accept as Is whenever the answer and current text were known, although `set` refused when the text changed after the park or an old park had no usable record. Fix: `hub.translate.parking.accept_held_refusal` is the one check; `set --accept-held` calls it and `run.held_with_current` fills `acceptable`, `acceptable_reason` and `kept` from it. The extension offers the button only for `acceptable` with both hashes; otherwise the card shows `problems.row.held_blocked.<reason>`, naming Write by Hand or Edit on the same card, and shows the held answer for comparison. The file's text is labeled "Kept text" only when `kept`, else "Text in the file". The terminal held line uses `engine.run.held_line_singular_blocked` with the reason (`engine.run.held_why.*`) and no command. The check now looks at the text before the English, so a text changed after the park reads as changed even when the English also changed. Tests: `test_item2_rows_carry_the_verdict_set_gives` (row verdict equals `set` outcome in four cases), `test_item2_other_holds_have_no_verdict`, `test_item2_blocked_line_prints_no_command`; extension `problems.held` ("Accept as Is is offered only when the tool says it would write", "reads the tool's Accept as Is verdict and hashes") and `problems.screen` (changed text, no record, English changed).
- Item 3, confirmed: after a refusal, `acceptHeld` requested a new held list; when that list no longer held the text, the row and its `mem.errors` line left together. Fix: the refusal is kept in `mem.heldRefused`; `problemsState` shows it as a neutral notice anchored to the row's card (the screen hands a line whose card is gone to the action bar's card) only while the row is not listed, so it is never said twice. A newer line, a new click or the notice's close button clears it. Test: `problems.held` "a refusal whose re-read drops the held row keeps its line in place as a notice".
- Item 4, confirmed: `_unpinned_refusal` took the last record in file order at or before the park; after a union merge file order is not time order. `_common.ordered` sorts by `time`, then file order, and the stand-in is now the newest record by time. Test: `test_item4_newest_record_by_time_not_file_order` (the old code refused this case).
- Item 5, confirmed: `write.set.held_accepted` had no space after its colon. Fixed.

Weak spots:

- (a) The extension computed `answerHash` itself. Fix: held rows carry `answer_hash` and `current_hash` (`value_hash` of the exact `draft` and `current` bytes); the extension sends them back unchanged, and `answerHash` is removed. Tests: `test_weak_a_hashes_are_of_the_exact_bytes` (an NFD answer is named only by its NFD hash, the NFC hash is refused, and the NFD bytes are written; CRLF hashes differ from LF); extension "Accept as Is names exactly one text and the tool's own hashes, byte for byte" (NFC, NFD and CRLF drafts pass through `heldTexts`, `buildHeldRows` and `acceptHeldArgs` unnormalized).
- (b) Rule: a record stamped at or after the park counts as a newer write (`text_changed`); one stamped less than `PARK_CLOCK_MARGIN` (2 seconds) before the park, or with an unreadable time, cannot be placed (`text_unknown`, Write by Hand named); only records at least the margin before the park stand in for the pin. Why: the two stores stamp `utc_now` separately, so equal times cannot be ordered and a slow clock can stamp a later write slightly earlier; no run writes a text and parks it within two seconds. A definite later record wins over an unclear one. Skew larger than the margin remains undetectable by time; the hash of the text on disk still catches any outside save. Tests: `test_weak_b_same_instant_counts_as_after_the_park`, `test_weak_b_clock_margin` (half the margin refused, exactly the margin written).
- (c) Tests run the printed command through real shells with a script folder and arguments holding spaces, non-ASCII letters, a quote, `$`, `&` and `%`: `pwsh -NoProfile -NonInteractive -Command` (PowerShell form), the same with a Python reached through a junction whose name has a space and non-ASCII letters (so the program is quoted and started with `&`), and Git Bash `sh -c` (POSIX form, with MSYS path rewriting off). Each skips when its shell is missing; all three ran here. They borrow `_hub_env.REAL_POPEN`, as `test_guard` does.
- (d) `set --current-hash HASH` refuses (`write.set.held_shown_changed`) when the file's text differs from the text the card showed; a malformed one, or one without `--accept-held`, is a usage error. The card and the printed command both send it. Tests: `test_weak_d_current_hash_refuses_a_text_changed_since_shown`, `test_weak_d_current_hash_usage`, `test_item1_dry_run_command_keeps_settings_dir`, and the updated `test_held_line_prints_a_command_that_runs`.

Behavior changes:

- When both the text and the English changed since the park, `set` now names the changed text (Edit) instead of the changed English.
- An old park whose only record was written less than two seconds before it is refused with Write by Hand named.
- The new extension and dashboard strings are English only.

Tests (one file per process, isolated cache), all passing:

- Hub: `test_accept_held_pins` (24), `test_singular_one_source` (49), `test_held_reasons` (7), `test_plural_number_hardening` (46), `test_run_preview` (13), `test_engine_run` (29), `test_cli_run_locale` (4), `test_write_set_cli` (15), `test_set_unaccept` (6), `test_engine_followups` (59), `test_causes` (20), `test_cli_json_flags` (25), `test_click_confirm` (13), `test_runaway_refusal` (10), `test_progress` (16), `test_manifest_create` (23), `test_backend_builders` (4), `test_setup_cli` (11), `test_setup_prereqs` (29), `test_setup_restart` (29), `test_variants_script` (12), `test_l10n_hardcoded` (11), `test_l10n_config` (8).
- Extension (`npx tsc -p .` clean): `problems.held` (33), `problems.screen` (76), `problems.controller` (87), `translate.controller` (98). `node tools/l10n.js --check`: up to date.
- `scripts/build.py check` passed.

No model or translation run was made.

## Third Review Round

Five review items on `c9cc65b9..435d83f4`, each checked against the code; all were confirmed and fixed. The round was started by a subagent (item 1 edits, uncompiled) and finished in the parent session.

Items:

- Item 1, confirmed: `heldRefusalNotice` showed "no longer held back" whenever the row was missing, also while the project check had failed or had no rows, and a dismissed refusal came back on the next read. Fix (`extension/src/screens/tabs/problems.ts`): the refusal stores its resource, key, locale and the held list's `at`; the notice shows only when a successful held list with a different time lacks the text. A new `clearNotice` clears both the notice and the carried refusal everywhere the notice was cleared, and `clearError` drops a refusal whose row id matches.
- Item 2, confirmed: `write.set.held_shown_changed` named Accept as Is, which the card does not offer for a changed text. It now names Write by Hand or Edit. The carried notice reads "{reason} Since then the answer is no longer held back, so its card left this list and the text in the file stays as it is." so the appended sentence no longer contradicts the reason. Bundle regenerated.
- Item 3, confirmed: `held_with_current` judged `kept` only for `plural_singular_kept`. `parking.kept_text_refusal` (split out of `accept_held_refusal`: the pin, else the provenance history) now judges every hold; other holds still carry no `acceptable` or reason. `run-dry.v1` says so.
- Item 4, confirmed: `set._held_answer` and `runner._newest_parks` took the newest park in file order. `parking.newest_parks` (public; `strict=True` for `set`, so a damaged store is reported) sorts with `_common.ordered`; the runner, the dry run's held rows and `set` all use it.
- Item 5, confirmed: `HELD_BLOCKED_KEYS` sat between the `ROW_BUTTONS` comment and `ROW_BUTTONS` in `dashboard/js/screens/tabs/problems.js`. Moved above that comment.
- Coverage: `parking.ACCEPT_REFUSAL_CODES` lists every refusal code; `test_held_reasons` checks the tuple against every `ACCEPT_*` returned in `parking.py`, and that each code has an `engine.run.held_why.*` line, a `set` refusal line and a `problems.row.held_blocked.*` sentence, each naming a fix, and that no blocked sentence sends a person to Accept as Is.

Self-review (same bug classes):

- `ParkingLot.open_parks` also took the newest park in file order; it now uses `_common.ordered`.
- `write.set.held_answer_changed` told the person to use Accept as Is, which a newer answer may not offer; it now says to use the fix its card offers.
- A misplaced doc comment (`memoryOf`) and a stray test comment left by the stopped subagent were removed.

Tests (one file per process, isolated cache), all passing:

- Hub: `test_accept_held_pins` (27), `test_held_reasons` (10), `test_singular_one_source` (49), `test_engine_run` (29), `test_run_preview` (13), `test_write_set_cli` (15), `test_plural_number_hardening` (46), `test_runaway_refusal` (10), `test_l10n_hardcoded` (11), `test_l10n_config` (8).
- Extension (`npx tsc -p .` clean): `problems.held` (34), `problems.screen` (76), `problems.controller` (87), `translate.controller` (98). `node tools/l10n.js --check`: up to date.
- `scripts/build.py check` passed.

No model or translation run was made.

## Held Card Differences (2026-12-05)

A held card that shows both the text in the file ("Kept text" or "Text in the file") and the "Held answer" now marks the words that differ on each side, so the change Accept as Is would make is visible without comparing two plural messages by eye.

- `extension/src/screens/tabs/textDiff.ts` (new, pure): `textDiff(before, after, locale)` cuts both texts with `Intl.Segmenter` word granularity (grapheme-safe, dictionary breaks for scripts without spaces; ICU braces are their own segments), skips the equal start and end, and runs a longest-common-subsequence table over the changed middle. Changed runs parted only by whitespace join into one range. Ranges are UTF-16 `[start, end)` positions, the form the dashboard's `marked()` already draws. Bounds: either text over `MAX_CHARS` (4,000) or a changed middle over `MAX_CELLS` (120,000 comparisons) gives null, and the card shows both texts plainly as before. Without `Intl.Segmenter` a regex fallback keeps letters with their marks and zero-width-joined emoji whole. Segmenters are cached per language tag; a `_` tag is rewritten to `-`, and a rejected tag falls back to the default locale.
- `buildHeldRows` (`problemsModel.ts`) sets `heldMarks` only when the card shows both texts (Accept as Is offered, or its refusal sentence shown), and leaves it absent for equal texts, over-long texts and the fixed-number hold (whose card shows one text).
- `dashboard/js/screens/tabs/problems.js`: `heldMarked()` draws each side through `marked()` (text nodes and `<mark>` only, so no text is read as markup) with `dir="auto"`, so a right-to-left text keeps its own order. `problems.css`: `.pr-held-diff .pr-mark` drops the mark's side padding and rounding, which would open gaps inside unspaced scripts and break Arabic joining; the existing underline plus the theme's selection shade carry the difference, so it does not rely on color alone.
- No new strings, dependencies or assets.

Tests, all passing: extension (`npx tsc -p .` clean) `textDiff` (14, new: Latin, ICU plural, Thai, Chinese, combining marks, emoji and astral characters on grapheme boundaries, Arabic and Hebrew, bad tags, both cost limits, the regex fallback, the row model), `problems.screen` (78; two new: marks on both sides with `dir` and `lang`, markup drawn as text), `problems.held` (34), `problems.controller` (87), `style.guards` (40), `markers.guards` (4). `scripts/build.py check` passed.

Limits: the fixed-number card shows no held answer, so it has nothing to compare; a change in whitespace alone is marked as a shaded space; the marks are not announced as "changed" by name, only as highlighted text where the screen reader reports `<mark>`.

No model or translation run was made.

### Review of the held card differences (2026-12-05)

Four review items on `40d8f646`, each reproduced before the fix; all were confirmed and fixed.

- Item 1, confirmed: the comparison table counted spaces like words, so `textDiff("Delete the file", "Remove a b c Delete")` kept two shared spaces instead of the shared word and marked "Delete" on both sides. Fix (`textDiff.ts`): whitespace weighs nothing; a shared piece is kept only where it is part of the best total; range edges drop whitespace (never a space carrying a combining mark), except in a range of whitespace alone. Now "Delete [the file]" against "[Remove a b c] Delete". Tests: "a moved word stays unmarked", "a mark never starts or ends with a blank".
- Item 2, confirmed: `dir="auto"` takes the first strong letter, the Latin "n" of "{n, plural", so Arabic and Hebrew were laid out left to right. Fix: `textDirection(locale)` (script from an explicit subtag or `Intl.Locale.maximize()`, else a base-language list), sent as `textDir` on every held row; `problems.js` `heldDirection()` sets `lang` and `dir` on the file's text and the held answer, marked or not. Tests: `textDirection` (12 right-to-left tags including `ku_Arab` and a malformed `ar!!`, 9 left-to-right including `ku` and empty); `problems.screen` "a right-to-left text starting with an ICU brace is laid out right to left, marked or not" (marked and equal pairs).
- Item 3, confirmed: without `Intl.Segmenter` the fallback cut a skin tone and the second regional indicator into pieces of their own, and the source held the zero-width joiner as the raw character. Fix: the fallback takes regional-indicator pairs, `Emoji_Modifier` and tag characters (subdivision flags), with the joiner written `\u{200D}`. Tests: skin tone, two adjacent flags, the England flag and a skin-toned ZWJ sequence each one piece; a skin-tone change marks the whole emoji; the source holds no raw joiner.
- Item 4, confirmed: a difference in a line break alone produced a mark around a newline, which draws nothing. Fix: `heldMarked()` gives a whitespace-only mark holding a line break the class `pr-mark-break`, and `problems.css` draws a return symbol (U+21B5) as `::before` generated content with empty alternative text, so copying the text copies it unchanged and a screen reader does not read the symbol. No string added. Test: `problems.screen` "a changed line break alone gets the return-symbol mark, and the text itself is unchanged" (plus the CSS rule).

Self-review: the editing tools turned `\u` escapes into raw invisible characters (the joiner, and U+2028/U+2029 inside a regex in `problems.js`, which broke the script); every touched file was checked for raw U+200D, U+2028, U+2029, U+0085 and U+21B5 and holds none.

Tests (`npx tsc -p .` clean), all passing: `textDiff` (19), `problems.screen` (80), `problems.held` (34), `problems.controller` (87), `style.guards` (40), `markers.guards` (4). `scripts/build.py check` passed.

Remaining limits: a changed run of spaces or tabs alone is a shaded blank with no symbol; the direction list covers the common right-to-left scripts, not historic ones; the return symbol depends on the CSS alternative-text form for screen-reader silence (an older engine reads it).

No model or translation run was made.

## Show Changes Only on the held card (2026-12-05)

A held card whose two texts carry marks and hold a long unchanged stretch offers **Show Changes Only**, a text link at the end of the Held answer line. It folds the unchanged stretches of both texts; pressed again (**Show Full Text**) it shows them whole.

- `extension/src/screens/tabs/textDiff.ts`: `foldRanges(text, marks, locale)` returns the unchanged stretches before, between and after the marks, each keeping `FOLD_CONTEXT` (3) words beside every mark it touches; only pieces with a letter or digit count as words, so ICU braces and spaces never use up the context. A stretch is folded only when at least `FOLD_MIN` (24) UTF-16 units long. Edges are word-piece boundaries from `tokens()`, so a fold never splits a grapheme; boundaries are found by binary search.
- `problemsModel.ts`: held rows with marks carry `heldFolds` (`before`, `after`) only when either text has a stretch to fold, so the toggle is offered only where it changes something.
- `dashboard/js/screens/tabs/problems.js`: `fillHeld()` draws a held text with its marks and, when folded, each folded stretch as a `.pr-fold` holding an empty `.pr-fold-sign` (`aria-hidden`) and the stretch itself as `.sr-only` text. The two texts are redrawn in place, so focus stays on the toggle; `aria-expanded` is true while the full texts are shown. The choice is kept per row in `heldFolded` across redraws. Nothing is sent: the saved text and what Accept as Is writes come from the tool.
- `problems.css`: the sign is a muted, dotted-underlined ellipsis drawn as generated content with empty alternative text (never copied, not read); the folded stretch uses `white-space: pre` (the shared `.sr-only` sets `nowrap`, which would collapse line breaks in a copied selection).
- Strings (English only, no machine translation): `problems.row.show_changes_only` "Show Changes Only", `problems.row.show_full_text` "Show Full Text". The keys name a show toggle, as the link-button guard requires. `node tools/l10n.js --check`: up to date (dashboard strings are not in the extension bundle).

Self-review findings, fixed before commit: the context count included ICU braces, so "} other{" used up the context; the boundary lookup scanned from the start for every gap (quadratic with many marks); `.sr-only` collapsed whitespace in a copied folded stretch; the first string keys failed the link-button guard.

Tests, all passing (`npx tsc -p .` clean): `textDiff` (23; new: folds with context and outside every mark, nothing without marks or long stretches, fold edges on grapheme boundaries in Thai, Arabic and emoji-with-marks text, model carries `heldFolds` only for long texts), `problems.screen` (83; new: fold and unfold both texts with marks, direction and full text kept in the page, sign without text and hidden from screen readers, `aria-expanded`, no message sent, choice kept across a redraw; not offered for short texts; the CSS whitespace and sign rules), `problems.held` (34), `problems.controller` (87), `style.guards` (40), `markers.guards` (4), `fallback` (4), `pages` (27), `screens.kit` (83). `scripts/build.py check` passed.

Limits: that a browser copies `.sr-only` text inside a selection is the usual Chromium behavior, not tested in a VS Code webview; a screen reader reads the folded stretches too, so the toggle only changes what is seen; a row that leaves the list and returns later starts folded if it was folded before.

No model or translation run was made.

### Review of Show Changes Only (2026-12-05)

Five review items on `ba35c1bd`, each checked against the code; all were confirmed and fixed.

- Item 1, confirmed: a pure insertion or deletion marked one text only, so the other folded nowhere near the change (or not at all). Fix: `textDiff` also returns `beforeAt` / `afterAt`, the positions in a text facing a change of the other text where it has no mark (kept only when not touching a mark, absent when empty); `foldRanges(..., points)` treats them as empty marks, and `buildHeldRows` passes them. Tests: `textDiff` "a pure insertion or deletion folds both texts around the same place" (insertion, deletion, substitution has no points) and "a held answer that only adds words folds the file's text around the same place".
- Item 2, confirmed: every toggle had the same accessible name. Fix: `setFoldLabel` sets `aria-label` from `problems.button.aria` with `rowLabel(row)`, updated with the label. Test: the name equals "Show Changes Only, " / "Show Full Text, " plus the row's name as its Edit button carries it.
- Item 3, confirmed: in a narrow panel (one-column grid) the link stretched to its cell and its text was centered. Fix: `.pr-held-fold .btn { justify-self: start; }`. Test: the CSS rule.
- Item 4, confirmed: the toggle in the answer line's third column narrowed the answer beside the file's text. Fix: it has its own `.pr-line.pr-held-fold` under the texts, in the text column (an empty label cell). Test: the answer line holds only its label and text; the toggle is in the fold line.
- Item 5, confirmed: `aria-expanded="false"` claimed a collapse while a screen reader still read the whole text. Fix: not set; the label says what the press does. Test: no `aria-expanded` in either state.

Tests (`npx tsc -p .` clean), all passing: `textDiff` (25), `problems.screen` (84), `problems.held` (34), `problems.controller` (87), `style.guards` (40), `markers.guards` (4), `fallback` (4), `pages` (27), `screens.kit` (83). `node tools/l10n.js --check`: up to date. `scripts/build.py check` passed.

Remaining limits: an insertion point is not drawn (only the side with the new words shows a mark); copying across a fold relies on Chromium copying `.sr-only` text, untested in a webview.

No model or translation run was made.
