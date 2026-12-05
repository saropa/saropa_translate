# Problems: Export/Import placement, import summary, Accept as Translated (finish review)

The Problems tab's Accept as Translated could drop rows an interrupted run never reached, report them in green, and merge its result into a list that had been closed while it ran; Stop on the import flow read as a red failure. Separately, failures of Keep in English, Hide Known Problems, Remove Bad Translations and Check Meaning were said twice in the clicked card (run bar and tab line), against style guide 7.14.

## Scope

- Commits reviewed: 717e7e26 (Export/Import progress inline, style guide 7.14), 0722e9c5 merged as a16ea486 (import summary and per-row reasons), 65cca60f merged as 98ea1892 (Accept as Translated). Base 4bf0517c; the diff was limited to these commits' files, none of which other commits in the range touched.
- Scope: (A) Python (`scripts/.shared/hub`) and (B) VS Code extension and dashboard.

## Review findings and resolution

| # | Finding | Resolution |
|---|---|---|
| 1 | Accept as Translated interrupted part-way (import.v1 `error`) removed every chosen row and reported success | Rows neither in `changes` nor refused again stay listed when the run was interrupted; the tool's summary is shown as a warning, with Undo for the written part |
| 2 | Accept as Translated merged its result into whatever list stood after the run (Dismiss or a new import during it) | Merge happens only when the list is still the one the click chose from |
| 3 | Stop on the import check, the import and Accept as Translated showed as a red failure | Neutral lines that say the run stopped and what is kept |
| 4 | Undo of Accept as Translated listed rows again even when it skipped texts changed since | Rows come back only when nothing was skipped |
| 5 | Import summary told the owner to edit the file when every left-out row only matched the English | New `write.import.summary.left_out_english` sentence names only Accept as Translated |
| 6 | `_check_sentence` probed with `t()`, which records a missing-in-English key | New `Localizer.has(key)`; the probe uses it |
| 7 | With a walk-through open, every orphaned line went to the top block | Only rows the walk drew (`walk.anchors`) fall back to the block; others go under the action bar |
| 8 | Accept as Translated not gated by the out-of-date window | Rejected: that gate covers `repair --apply` only (`outdated.ts` `isRepairWrite`), and Import Corrections is not gated either |

## Known gap fixed: each failure said once

- Keep in English, Hide Known Problems, Remove Bad Translations: `resultInTab: true`; the tab line (`sayRunFailed`) says the failure once, with the fix sentence ("Press the same button to try again.") and Open Log; Stop is neutral.
- Check Meaning with Model: the tab line no longer repeats the run bar; the run bar keeps the log, a stopped Ollama's live words and the cause's fix button. A refused start (another model run going) keeps its tab line with Show It.

## Warnings on the Problems tab and their fixes (style guide 7.11)

- Changes not allowed: Allow Changes button in the notice.
- Out-of-date window: Reload Window in the block.
- Import left-out rows: each row's reason, Edit on the matching row, Accept as Translated on same-as-English rows; the result sentence names the fix.
- Interrupted import or accept: the tool's summary says to import again; unreached accept rows keep their button.
- Failed export, import, accept, Keep in English, Hide Known Problems, Remove Bad Translations: the line names the button to press again, with Open Log.
- Check Meaning failure: the run bar's own fix button and log.

## Tests

- `extension`: `npx tsc -p .`, then `node --test` on `out/test/unit/` problems.controller (98 pass), problems.screen (86), problems.held (34), problems.plurals (6), problems.projconf (16), problems.fixtures (1), review.controller (65), contract (13), inventory (20); 0 failures.
- Python, isolated (temp `SAROPA_TRANSLATE_CACHE_DIR`, owner go-ahead unset): `test_import_overrides` 42 OK, `test_l10n_t` 24 OK.
- `scripts/build.py check`: PASS.
- New tests: interrupted accept keeps unreached rows; dismissed list stays empty; Undo with skipped texts; Stop is neutral (check, import, accept, Hide Known Problems); each failure said once (Keep, Hide Known, Remove Bad; Check Meaning with a fake run only); walk-through orphan line placement (fails on the old code); all-English summary; `has()` records nothing.
- No model, embedding or translation run was started; Check Meaning was exercised only through the test rig's fake run.

## Unverified

- No VS Code window run; placement checked by the fake-DOM screen tests only.
- The interrupted-accept path is covered by a faked import.v1 document, not a real disk error through the extension.

## Hardening round (2026-12-05)

A Stop during Import Corrections or Accept as Translated ended the tool's process with no report, so the card said the run stopped but offered no Undo although the written part had a backup. Several smaller gaps in the accept merge, the walk-through placement and the failure wording were closed in the same round.

### Changes

| # | Weak spot | Change |
|---|---|---|
| 1 | Stop mid-write: no Undo, no count | `import_overrides --run-id ID` (safe folder name; an id whose backup exists is refused, exit 2, nothing written). The tab names every import and accept run before the write (`newImportRunId`, the tool's own form). After a Stop with no document it reads the run's backup read-only (`restore --run=ID --json`, then the run list) through `unstepped(ctx)` as an action of its own, and says "Written before the stop: N" with Undo of that run, or "stopped before it wrote anything", or a warning naming Review > Restore From Backup and the run id when the backup cannot be read, the look was stopped too, or the backup exists with no recorded text. Accepted rows written before the stop leave the list; the rest stay with their button |
| 2 | Undo rebuilding the list during an accept skipped the merge | The list carries `importListSeq`, bumped only when it is replaced as a whole (import, check, close: `replaceRefused`); accept compares the count, and merges by row token into the current list |
| 3 | Rows ending `done` left silently; Undo does not restore them | The result line adds "Already in the file, so nothing changed for them: N." Documented constraint: Undo does not list them again, because the run did not change their text and the file already holds the answer |
| 4 | Walk-through anchors grew for the whole walk | `walk.anchors` now records only rows last clicked from inside the walk (`noteWalkClick` in `rowAction`): added for a row the walk shows, removed when the same row is clicked from the list |
| 5 | "Press the same button to try again." beside a cause with its own fix | `failureText`: a known cause's summary (its line and fix, with the run bar's fix button in the card) is used as is; the retry sentence is added only to a reason with no fix. Applies to Keep in English, Hide Known Problems, Remove Bad Translations, export, import, accept and the import check (`prepareImport`) |

Also checked:

- import.v1 `changes` (and `problems`, `override.resource`) as the row identity: pinned by `test_contract_rows_carry_the_identity_the_screen_matches`; `docs/contracts/import.v1.md` states the dependency.
- Locale and key not unique in one batch (two files, same key): rows are matched by language, file and text ID (`rowToken`) in `problems`, `changes` and the restore preview.
- Stop arriving as `cancel` with a document: the document wins (pinned by a test); with no document the backup look runs.
- Check Meaning's run bar: `outcome.summary` is `state.summary`, the run bar's own line (runService), and the run has no `resultInTab`, so the bar shows the summary the tab line used to repeat. Verified in code; no change.
- Multi-step guard: `acceptAsTranslated`, `doImport` and `stoppedWrites` start with `ctx = stepped(ctx)`.

### Documented constraints

- A text written in the instant between its file write and its provenance record is not in the restore preview; a backup with no recorded text is reported as unknown (warning with Restore From Backup), never as "nothing written".
- The end-of-run check (`commit.end_run`) does not run in a killed process.
- Rows ending `done` in a finished accept are not listed again by Undo (above).

### Code review (medium) findings and resolution

| Finding | Resolution |
|---|---|
| Stop between file write and provenance record read as "nothing written" | Fixed: empty preview with a backup reports unknown with Restore From Backup |
| Accept stop decided "nothing written" from chosen-row matches | Fixed: decided and counted from the backup's changed texts |
| AI import counted a protected text as undoable; `same` items counted as written | Fixed: `canUndo` counts protected only when Undo includes protected texts; `changedWrites` drops `same` |
| Stopping the backup look read as a failure with no reason | Fixed: "Reading it was stopped too." |
| `_check_sentence` still recorded a missing parameter for `{name}` in parity.count | Fixed: `Localizer.literal(key)` |
| Review tab's own Import Corrections: Stop on its check shows a red "Stopped." line | Not changed: Review tab, outside this change; noted for a later pass |
| Uncommented conditionals | Fixed |

### Warnings on the Problems tab added in this round, with fixes (style guide 7.11)

- Stopped import or accept whose writes cannot be read: the sentence names Review > Restore From Backup and the run id, with Open Log when a log was written.
- Stopped import or accept that wrote texts: neutral, with Undo (or the sentence to import the rest when nothing can be undone).
- Failure with a known cause: the cause's own fix sentence and its button in the same card.

### Tests

- Python, isolated (temp `SAROPA_TRANSLATE_CACHE_DIR`, owner go-ahead unset): `test_import_overrides` 45 OK, `test_l10n_t` 25 OK.
- `extension`: `npx tsc -p .`, `npm run l10n`, then `node --test` on `out/test/unit/` problems.controller (107 pass), problems.screen (87), steps.guard (16), review.model (30), review.controller (65), inventory (20), contract (13), problems.held (34), problems.plurals (6), problems.projconf (16), problems.fixtures (1); 0 failures.
- `scripts/build.py check`: PASS.
- New tests: run id named before the write finds and undoes what a cut-off run wrote; used or unsafe run id refused before any write; contract pin of row identity; literal sentence with no false missing parameter; Stop part-way (import and accept) with count and Undo; backup unreadable, look stopped, backup with no record, AI protected text; Stop with a document; Undo-rebuilt list still merged; done rows counted; two files with one text ID; known cause keeps its own fix; walk-through click origin; `unstepped()`; `importArgs --run-id` and `newImportRunId`.
- No model, embedding or translation run was started.

### Unverified

- No VS Code window run: a real Stop of a real import (process kill timing) and the Restore From Backup listing of a stopped run were not exercised.
- The walk-through test uses Open in Code for the list click, since an open form or bar keeps a row's card in the fake page.
