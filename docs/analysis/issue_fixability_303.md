# Fixability of the 303 issues in bugs/lints.json

Scope: what the extension can do today for each of the 303 diagnostics, with no model run. Read-only analysis; nothing was changed or translated.

## How this was checked

- Parsed `bugs/lints.json` (303 rows, 303 distinct `p-` ids). Messages were split into validator check ids by the message text each check produces (`scripts/.shared/hub/validate/*.py`). Where two checks print the same text, they are one row below.
- Joined the 303 `p-` ids to the live output of `translate.py repair d:\src\saropa_translate --preview --json` (rule-only, reads only, no model, the same call the extension's `repairs` check makes at `extension/src/checks/kinds/repairs.ts:141`). Result: 2 ids have a repair, 99 are listed as skipped with a reason, 202 are not scanned by repair at all (verified live).
- Button availability comes from `extension/src/screens/tabs/problemsModel.ts:716-780` (`problemActions`). Per-row availability of "It's Fine" needs the row's `checks` list (exactly one check), which is not in lints.json: **unverified per row**.
- The project-check (`health`) command was not run; so each row's full check list is unverified.

## Buttons the extension exposes (Audit > Problems), and what each calls

| Button | Handler (extension/src/screens/tabs/problems.ts) | Hub command (args builder in problemsModel.ts) | Check ids handled |
|---|---|---|---|
| Fix Texts by Rule / Fix N Problems | `fixByRule` :1241, op `fix` :3421, `fixAll` :3376 | `repair --apply --select` (:1339) | parity.count (placeholder), icu.categories/_extra/exact_form_shared, newline.escaped, leak.think_token, parity.count/pair_order/markup.spacing (markup tokens), loop.echo/run/adjacent/repeat/doubled, length.blowup/ratio (repeat collapse only); engine.py:262-305 |
| Revert to English (wrong script) | `doRevert` :1984, op `revertEnglish` :3592 | `repair --revert-script --apply` (:1349) | script.foreign_letters (+ script.wrong beside it), severity broken only (problemsModel.ts:700-706) |
| Revert This Text to English (repeats) | `doRevert(..., repeats)` :1984 | `repair --revert-repeats --apply` (:1349) | LOOP_CHECKS rows skipped with `repeat_incomplete` / `still_broken` (problemsModel.ts:716-721, revert.py) |
| Retranslate | op `retranslate` :3392 | `levels queue` via `queueArgs` (reviewModel); marks only, runs no model | any `garbage` row that has a value (`needsRetranslation`, problemsModel.ts:363) |
| Edit / Write by Hand | op `edit` :3502 | `set --resource R <project> key locale value` (:1356) | any row |
| It's Fine | `doFine` :2339, op `fine` :3523 | `set --accept-finding <check> --reason` (:1388); short_label and outdated go to `findings accept --check` (:144) | one-check rows only (problemsModel.ts:731); the owner override accepts the named finding for the current value |
| Dismiss All (short labels) | `dismissLabels` :2405, op `dismissLabels` :3641 | `findings accept --all --check label.suspicious` (:144) | label.suspicious |
| Accept This Text (long texts) | `doAcceptLong` :2381, op `acceptLong` :3533 | `set --accept-finding length.blowup` (:1388) | length.blowup |
| Always Keep in English / keep word | `doKeep` :2495, ops `keepText`/`keepWord` :3548 | `projconf add-english-only` / `add-dnt` | rows of kind english_left and brand_changed (KEEP_KINDS, problemsModel.ts:126) |
| Allow This Difference | `projconfRow` :2530, op `allowDiff` :3560 | `projconf add-parity-exception` / `add-identical-allowed` | parity.count rows; english.leftover "identical to English" rows (problemsModel.ts:662-674) |
| Add to Glossary | `projconfRow` :2530 | `projconf add-glossary` | any row with English text |
| Remove Translation | op `remove` :3577 | `set --remove --reason` (:1380) | any row with a value |
| Fix Plural Texts | op `fixPlurals` :3666 | `plural_forms --apply` (:1319) | Flutter plural forms that replace each other (none of the 303) |
| Remove Duplicate Texts / Resolve Conflict / Remove Bad Translations / Remove Unused Text | CONTROLS :150-152, :3607, :3683 | `duplicate_keys`, `resolve_conflict`, `bad_translations --purge`, `keyscan` | file-level problems (none of the 303) |
| Translate Again | op `retry` :3728 | `run --key` (model run) | held plural rows (none of the 303) |
| Undo | ops `undo` :3834 | `restore --run` (:1707-1761), `findings unaccept`, `set --unaccept-finding` | every write above |

VS Code commands (`extension/package.json`): none fixes a text. `openFinding`, `openFindings` and `refreshAudit` only open or refresh; all fixing is in the Problems tab buttons above.

Hub repair kinds that exist (`scripts/.shared/hub/repair/fixes.py:51-65`): restore_placeholder_name, restore_lost_placeholder, add_plural_form, restore_line_break, remove_control_token, restore_markup_token, reorder_markup_pair, restore_singular_form, collapse_repeat.

## Totals by kind / check id

Columns: Rule fix = a button that corrects the text by fixed rules. Clears w/o edit = a button that removes the issue without correcting the text. Manual = the Edit button (always available, no model). MT = a translation run would produce new text (the Retranslate button only queues; the owner starts the run).

| Kind / check id | Count | Button that fixes or clears it now | Hub repair status (live preview) | Manual fix possible | Needs MT run |
|---|---|---|---|---|---|
| garbage / loop.echo or loop.adjacent ("said twice in a row"), fixable | 2 | Fix Texts by Rule (`fixByRule` :1241), repair kind `collapse_repeat` | repair offered | yes | no |
| garbage / loop.echo or loop.adjacent, repeat incomplete | 3 | Revert This Text to English (`doRevert` :1984, `--revert-repeats`); text then shows English | skipped: `repeat_incomplete` | yes | to restore a translation after the revert |
| garbage / length.blowup | 3 | Revert This Text to English (`repeat_incomplete`); Accept This Text (`doAcceptLong` :2381) | skipped: `repeat_incomplete` | yes | optional |
| short_label / label.suspicious | 50 | Dismiss All (`dismissLabels` :2405); text unchanged, warning cleared | not scanned (soft) | yes | no |
| garbage / label.infinitive (fr button label) | 50 | none corrects it; It's Fine (one-check rows, unverified); Retranslate queues it | not scanned (soft) | yes | optional |
| garbage / length.ratio | 27 | none corrects it; It's Fine (unverified); Retranslate queues it | not scanned (soft) | yes | optional |
| brand_changed / dnt.count | 36 (ar 13, fr 23) | none corrects it; Edit, It's Fine, Always Keep in English | skipped: `no_safe_fix` | yes | no |
| placeholder_changed / parity.count, placeholder in value but not in English | 23 | none; Edit, Allow This Difference | skipped: `no_safe_fix` (extra-only placeholder is never removed by rule, fixes.py:`if extra: raise NoFix`) | yes | optional |
| placeholder_changed / parity.count, placeholder lost from value | 32 | none; Edit, Allow This Difference | skipped: `ambiguous_position` | yes | optional |
| markup_broken / parity.count (domain span) | 2 | none; Edit | skipped: `no_safe_fix` | yes | no |
| english_left / english.leftover (65, 2 of them "identical to English") and english.bracketed (3) | 68 (leftover 65, bracketed 3) | none corrects it; It's Fine, Always Keep in English / keep word, Allow This Difference (identical rows only) | not scanned (soft) | yes | yes, the text is untranslated |
| script_wrong / script.wrong ("letters in the ar script") | 7 | none; Revert to English is not offered (needs the hard `script.foreign_letters`, problemsModel.ts:700-706); It's Fine (unverified) | not scanned (soft) | yes | yes |
| **Total** | **303** | | | | |

Check of the sum: 2 + 3 + 3 + 50 + 50 + 27 + 36 + 23 + 32 + 2 + 68 + 7 = 303.

## Result in three groups

| Outcome today, through the extension, no model run | Count |
|---|---|
| Text corrected by a rule button (Fix Texts by Rule) | 2 |
| Warning cleared without changing text (Dismiss All, short labels; verified in code) | 50 |
| Taken back to English by Revert This Text to English (no model; later translation needs a run) | 6 |
| No button corrects the text. Only manual Edit, or It's Fine / keep-in-English / allow-difference (accepting the text as it is), or a translation run | 245 |
| **Total** | **303** |

The 245: brand 36, placeholder-extra 23, placeholder-lost 32, markup 2, english 68, label.infinitive 50, length.ratio 27, script.wrong 7.

Needs an MT run (strictly): 0. Every row can be fixed by hand with Edit (no model). A translation run is the natural fix, and Retranslate (queue only) is offered, for the 77 non-reverted `garbage` rows (50 + 27); the 68 untranslated English rows and 7 wrong-script rows are untranslated or wrong text where a run is the only way to produce new words. Running it needs the owner's explicit "run it".

## Gaps

1. Kinds with a hub repair but no row-level Fix button on these rows: placeholder lost (32) has `restore_lost_placeholder` but the tool skips every one as `ambiguous_position` (several positions possible, or English uses the placeholder more than once); no button offers a choice of position. Unverified: whether a person-picked position flow is planned.
2. Kinds with neither a rule repair nor a correcting button: brand (36), placeholder-extra (23), markup domain (2), english leftover and bracketed (68), label.infinitive (50), length.ratio (27), script.wrong (7). Only Edit, accept-as-is, or a translation run remain. Total 213 rows. (The Fix engine does not even scan the soft kinds: english, label.infinitive, length.ratio, script.wrong, short_label.)
3. Soft garbage rows (label.infinitive 50, length.ratio 27) have `repair --revert-repeats` and Fix wired to LOOP_CHECKS, but the engine's scan returns no row for them, so neither button appears for these 77 (verified live: not in repair preview skipped list or repairs; why the scan omits soft rows is unverified beyond that).
4. Revert to English for script rows needs `script.foreign_letters` (hard, broken). The 7 rows have only `script.wrong` (soft, "letters in the ar script"), so the bulk revert is not offered.
5. "It's Fine" availability per row (one check on the row) cannot be confirmed from lints.json: unverified for the 245 and for Accept This Text on the 3 length.blowup rows.
6. Brand rows: the Keep in English buttons add the word or key to the project settings (`projconf`); whether that silences `dnt.count` for these rows is unverified.
