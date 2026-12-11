# Repair results, counts and logs

Completed 2026-12-10. Not committed.

## Report

The owner reported that Repair "has never seemed to work" and that no logs could be found. Rules cover only
placeholder, plural and typed-line-break errors, so on a large project most broken texts have no rule fix. The row
button counted all broken texts but only opened Problems, several repair endings showed nothing or no log, a repair
changed the translation files but not the app's own copies, and **Open last log** skipped the date folders in
`reports`. The owner chose to make Repair report this honestly. No repair rule was added.

## Changes

1. **Counts.** The Repairs needed card on Problems shows "N can be fixed now" (**Fix Texts**), "N need
   retranslation" (**Retranslate**, which uses the existing `run --level failed` route and its inline confirmation;
   rule fixes are written first when there are any) and "N suggested fixes need your check" (**View Suggestions**).
   The counts come from the repair preview, per text and language. While the preview is unread, failed or older than
   the last repair write, the card says the number is not counted yet. The language row button reads **View N**.
2. **Results.** Success, partial, nothing changed, failed and stopped each show a line with **Open Log** for that
   run. A no-op starts "Nothing was changed" and gives the reason.
3. **App files.** After a repair writes, the card shows **App files not updated** with **Run Update** until every
   step marked to run after translation has finished well since that write. An irreversible step asks first. A step
   not allowed on this PC points to Setup > Languages. A project with no such step gets a closable neutral note.
   The click does not set off the automatic steps or the automatic commit (`RunRequest.projectStep`). The existing
   per-step opt-in behaves as before.
4. **Logs.** **Open last log** reads `reports/YYYYMMDD/` too. A new command, **Open last repair log**, is on the
   card (and on Problems when no card is shown).

The Repairs needed card no longer writes suggestions marked `needs_review`; they are written only by **Accept**.
`repair.v1` skipped rows carry `resource` (additive).

## Warnings and their fixes

| Warning | Fix in the same card |
|---|---|
| Repairs needed | Fix Texts, Retranslate, View Suggestions, or Write Safe Fixes while not counted; Allow Changes when changes are not allowed. Neutral when nothing can act. |
| App files not updated | Run Update, or Open Languages when the step is not allowed |
| Nothing changed: no rule fits, or suggestions need a check | The line says to edit on Problems, or to use Accept |
| Fixes refused (rows) | Each row's Edit and It's Fine, named in the line |
| Fixes refused (card) | Open Problems |
| Repair did not finish | Open Log; the card's or row's buttons remain |
| Language row "Needs repair" | View N |

## Tests

New: `extension/test/unit/repair.status.test.ts` (16), four screen tests in `problems.screen.test.ts`, one assert in
`test_repair_cli.py`. Existing tests were updated for the new labels and the suggestion rule, and the Problems
screenshot fixtures were regenerated. `scripts/build.py check` passed.

## Review fixes

1. A step started in the same second as the repair counts as run since (the step runner records whole seconds).
2. A write is recorded whenever a writing run may have changed files: stopped, paused, timed out or failed without an
   answer, or a retranslation that skipped a language. A refused start records nothing.
3. With a language filter on Problems, the card stays (no language listed) while it has a result or app-files lines.
4. The status filter keeps a row that shows a result, an open question or a run.
5. Nothing written because a language was skipped shows that cause, its fix sentence and its button.
6. Closing a result forgets the repair only for a project with no update step, not while the step list is unread.
7. A retranslation that the tool reports as writing nothing records nothing (`RunOutcome.wroteNothing`).
8. The card is titled "Last repair" only when a finished check lists no broken text; otherwise "Repair results".

## Unverified

- No screen was viewed in a running VS Code window.
- No repair, update step or retranslation was run on a real project.
- Closed by the App file check below: the run-level selection, the failed-before-writing retranslation, the paused
  and resumed retranslation, and repairs made before this change (the comparison reads content, not recorded times).

## App file check

The "App files not updated" warning was a guess from recorded times (a repair wrote, no update step ran since). It now
compares content.

**Relationship per project (read from the projects, read-only).**

| Project | Translation files | Files the app reads | How they connect |
|---|---|---|---|
| contacts | `lib/l10n/app_<tag>.arb` | `assets/l10n/app_<tag>.arb` (also holds en_AU, en_CA, en_GB, en_IE, en_NZ, absent from `lib`) | The project's `scripts/l10n/regen_l10n.py` merges per key: each folder against its own git HEAD, `lib` wins unless only `assets` changed; keys English no longer defines are dropped; placeholders are synced on `lib` only after the merge. Publishing uploads `assets/l10n`. |
| saropa_drift_advisor | `l10n/bundle.l10n.*` | git-ignored `extension/l10n/` copy made at package time | Both folders are hub resources and identical (895 keys); the tool writes both, so no link. |
| saropa_lints | `extension/src` i18n locales | git-ignored build outputs `out-test`, `out-ux` | Registered as resources; `out-ux` is a stale build. No link. |
| jupiter-tablet | `lib/l10n` | the same files | No copy. |

**Detection.** `hub.after_run.app_files` walks the project (skipping folders the tool writes and `tmp`/`temp`) for a
folder whose file names follow a translation set's name template for its languages and whose texts equal the
translation text in at least half of the shared keys. One folder is kept per project at
`<hub>/after_run/app_files.json` ("found"); several give the closest as a default until one is picked on Setup >
Languages; none is neutral information. The owner never writes the record by hand. CLI: `after_run <folder>
app-files` and `app-files-link SET PATTERN|none|auto`; the check kind `app_files` runs it with the project check.

**Comparison.** Per language, by text content (English, translation, app copy), cached per file signature. The
regeneration's three-way merge is not modeled: a key that only the app side changed counts as differing. On contacts
a check against git HEAD found 0 such keys.

**Real contacts numbers (read-only, temporary hub and cache).** Before the project's regeneration at 5:31 PM on
2026-12-10, 28,475 texts differed between `lib/l10n` and `assets/l10n` (de 59, es 76, fr 4,276, id 6,029, it 15,
ja 7, pl 3, pt 6,959, ru 2, sw 12, th 2, uk 1, ur 2, vi 11,014, zh 18; other languages 0). An independent script and
the hub module gave the same counts. The Dec 9 repair backup (`repair-20261210T013942Z-198de35a`, 12 files) differs
from the then-current `lib/l10n` in 131 texts; 0 of them had reached `assets/l10n`. After the 5:31 PM regeneration:
0 texts differ and all 131 are in `assets/l10n`; detection stores `assets/l10n` as "found". The 125 repair ids
written on Dec 9 are hashes and could not be mapped to the 131 keys.

**Hardening.**

1. Paused and resumed retranslation: the warning follows content, so texts written after the pause still raise it
   until the app files match (test in `repair.status.test.ts`).
2. Retranslation that failed before writing: equal content gives no warning (test in `repair.status.test.ts`).
3. Retranslation count against `run --level failed`: they differed. The old count included held texts and accepted
   findings the run skips and left out texts with only a suggestion that the run sends. `repair.v1` now carries
   `retranslate`, built from the run's own plan after the safe fixes; the card counts from it
   (`test_retranslate_selection.py`, 3 tests, with fake engines and cached data).

**Warnings on the touched screens.**

| Warning | Fix in the same card |
|---|---|
| App files not updated (texts differ, update step exists) | Run Update, or Open Languages when the step is not allowed; languages and texts expandable |
| App files not updated (texts differ, no update step) | Open Languages |
| No copy of the translation files found | Neutral information, closable, with Open Languages |
| App files could not be compared | Neutral; Open Languages when the comparison failed |
| Setup > Languages: closest of several folders | Neutral line beside the folder picker in the same row |

**Tests.** `test_app_files.py` 9, `test_retranslate_selection.py` 3, `test_repair_cli.py` 19, `test_after_run.py` 52,
`repair.status.test.ts` 28, `problems.screen.test.ts` 94, `languages.tab.test.ts` 36, `style.guards.test.ts` 40,
`checks.scheduler.test.ts` 37, `activity.test.ts` 7, `overview.screen.test.ts` 45, `overview.controller.test.ts` 70,
`screens.host.test.ts` 50, all passing. `scripts/build.py check` passed.

**Unverified.** No screen viewed in a running VS Code window; the uploaded (CDN) copy of contacts' files was not
compared; the scheduler timing of the new check in a real window.

## Review fixes 2

1. The `app_files` check also follows the project check, so it reruns after a repair or translation run.
2. A language or set that cannot be read is listed in the card with the file and **Open File** (`file` and per-set `error` in `app-files.v1`).
3. The Retranslate question counts only the run's own list, not the suggestions the run leaves.
4. An `app-files` answer with `error` reads as "could not be compared", not "no copy", so closing it keeps the repair on record.
5. A translation folder is refused as the app's copy (`after_run.refused.own_folder`), shown in the section.
6. A picked file that fits several sets goes to the one whose folder or detected copy corresponds; a tie asks in the section.
7. A repair preview is old when it started before the last write; the last good result keeps its start time.
8. With `retranslate_error`, the card says that group is not counted yet and the question gives no number.
9. An adapter failure is reported on its set instead of ending the command.
10. **Keep This Folder** confirms the default among several folders.

| Warning | Fix in the same card |
|---|---|
| A file of the app comparison cannot be read | Open File; Open Languages when no file can be named |
| Pick refused: translation folder | The line says to choose the folder with the app's own copy; Choose File… is below |

Tests: `repair.status` 34, `problems.screen` 96, `problems.controller` 117, `overview.controller` 70, `overview.screen` 45, `languages.tab` 40, `checks.scheduler` 38, `style.guards` 40, `strings.keys` 1, `afterRun` 17, `markers.guards` 4, `screens.host` 50, `activity` 7, `test_app_files` 12, `test_retranslate_selection` 3, `test_repair_cli` 19, `test_after_run` 52, all passing. `scripts/build.py check` passed. No screen was viewed in a running VS Code window.
