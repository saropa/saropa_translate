# Run panel in the sidebar

The running translation's panel (progress, times, pace, Pause, Resume, Stop) lived on the Translate dashboard page, so it was out of view whenever another tab or editor had focus. Each time a run started, paused or ended, the panel appeared or disappeared and shifted the page layout.

## Finish Report (2026-12-10)

**Move (commit 6b663ba9).** The run panel moved into the sidebar's Translate view (`saropaTranslate.run`). Each running or paused run row has stacked child rows: a text progress bar with its percent, Started/Elapsed, the pace or "Measuring speed..."/"Pausing...", and for a paused run the kept note or a refused Resume's line. Pause After This Language and Keep Going became inline icons. The page draws no run bar, paused bar or compact line for such a run; the line under the Translate button says where the controls are.

**Review defects and fixes.** A code review of 6b663ba9 raised eight findings. All eight were confirmed against the code and fixed:

1. A paused run's elapsed time used `priorMs` alone, which left out the last part of a run paused in the same session. `running.ts` now has `runWorkMs` (the same sum as the dashboard's `kit.runWorkMs`: `priorMs` plus `startedAt`..`endedAt`). A run reloaded from its kept record (`runService.pausedLive`) has equal start and end times, so its time is not counted twice. A paused run with no readable end keeps the old `priorMs` value.
2. After a Resume, or after a redo started from Review, the tab's `state.running` was null. The page then said "Another run is under way on this screen." while drawing no bar. The pointer line in `translate.js` now checks the frame's own run (running and pausable).
3. Resume from the Command Palette or status menu, the status bar's click on a running or paused translation, and Show It all opened a page that no longer draws the run. Each path now focuses the sidebar view through `saropaTranslate.run.focus` (protocol `RUN_VIEW_FOCUS_COMMAND`, added to `SCREEN_COMMANDS`). The `model_busy` cause has a new `sidebar` fact, and its Show It runs that command. `ScreenHost.resumeRun` focuses the view for a sidebar run. The status bar and the background-job refusal in `extension.ts` use the same command.
4. The paused-run pointer sentence replaced the reason a disabled Translate button gave. The reason is now kept and the pointer added after it. "Another run is under way" is the one reason the pointer replaces.
5. A refused Resume's fix (Show It) was the note row's description, which a narrow sidebar clips. It is now its own child row (`noteFix`), labeled with the button's name. Clicking the row runs the fix, and its tooltip holds the full refusal sentence. The note row's tooltip holds the whole note.
6. For a run drawn by the sidebar, the frame skipped the screen reader's "Started: ..." announcement. `frame.js` now sets the live region and `lastPhase` before its early return.
7. The text being translated (`run.text`) was shown nowhere after the move. A "now" child row now shows "Now: {language}, {text}" while the run is running.
8. The sidebar percent formatted its one decimal with `toFixed(1)`, which ignores the display language's decimal mark. It now uses the locale-aware `f.number`.

The style guide (sections 2.2 and 7 rule 13) was updated to match. The move shipped in 0.6.6, so the fixes are one Fixed bullet in the 0.6.7 Unreleased section; the released 0.6.6 bullet is unchanged.

**Tests.** New or updated assertions: `running.test.ts` (fixes 1, 7, 8), `sidebar.test.ts` (fix 5; child-row kinds), `translate.screen.test.ts` (fixes 2, 4, 6), `translate.controller.test.ts` (fix 3, Resume focuses the view only for a sidebar run), and `runService.oneModel.test.ts` (fix 3, Show It command and allowed list). Results: `running` 22/22, `translate.screen` 77/77, `translate.controller` 118/118, `runService.oneModel` 11/11, `sidebar` 46/47. The one `sidebar` failure is the existing "no createOutputChannel in extension.ts" assertion, about code outside this change. `npx tsc -p .` was clean, `npm run l10n` regenerated the bundle with two new strings, and `scripts/build.py check` passed.

**Activity-bar percent badge (owner approved).** While a translation of this window runs or is paused, the sidebar's Translate view sets `TreeView.badge` to the whole percent done; VS Code also shows view badges on the Saropa Translate activity-bar icon. Two pure functions in `running.ts` hold the rules. `runBadge` returns the value (rounded down, so it never reads 100 while a text is left) and a localized tooltip naming the task, the percent and the count, with "Paused: ..." for a paused run. It returns nothing below 1%, because VS Code draws no 0, and nothing before a total is known. `viewBadge` picks the first window run's badge and leaves out background helper jobs. `Sidebar.update` sets the badge on every update, run ticks included, so it clears as soon as no run goes or waits. It is plain information, not a warning. `engines.vscode` is `^1.101.0`, past the 1.72 that `TreeView.badge` needs; a test reads that value. The style guide (section 2.2) and an Added bullet in the 0.6.7 Unreleased section describe it. Tests: `running.test.ts` 23/23 (new badge test) and `sidebar.test.ts` 46/47, where the badge-count assertion now expects two badges and the one failure is the existing `createOutputChannel` assertion described above.

**Second review (six findings, all confirmed and fixed).**

1. Show It on a paused sidebar row only focused the view it was already in. A new command, `saropaTranslate.showRun` (protocol `SHOW_RUN_COMMAND`, in `SCREEN_COMMANDS`, registered but not in the Command Palette), reveals, selects and focuses the run's row with `TreeView.reveal`. It falls back to focusing the view when no row can be revealed. The tree keeps the row objects it hands out and has `getParent`, because `reveal` finds rows by identity. The pure function `sidebarModel.pickRunNode` chooses the row: the named run, else the run under way, else a paused one, and never a helper job. Show It, Resume, the status bar and the background-job refusal all use it.
2. `viewBadge` let a paused run listed first win; a running run's badge now comes first.
3. The "Now:" row took its language from `step`, which every progress line rewrites. `runService` now stores `textLanguage`, taken from the same line that set `text`.
4. `frame.js` now records `<id>:paused` and announces the pause, so a Resume of the same run is announced as a new start. A lingering paused announcement is cleared the same way a running one is.
5. A What Is Running pick of a translation or redo selects its sidebar row. The run row's tooltip says "Click to open the Translate page." for such runs. Its click still opens that page, where the language table marks the language under way.
6. While a run is paused, a Translate click that started nothing keeps its note, followed by the sidebar pointer.

Tests run, by file:

| Test file | Result |
|---|---|
| `running.test.ts` | 23/23 |
| `translate.screen.test.ts` | 79/79 |
| `translate.controller.test.ts` | 118/118 |
| `runService.oneModel.test.ts` | 11/11 |
| `sidebar.test.ts` | 47/48 |
| `statusBar.test.ts` | 41/42 |

The `sidebar.test.ts` failure is the existing `createOutputChannel` assertion; the `statusBar.test.ts` failure is the "every helper heading fits one line" test. Neither file's code was touched. `npx tsc -p .` was clean, `npm run l10n` regenerated the bundle, and `scripts/build.py check` passed.

**Run-finished notification (owner approved).** The existing run-ended notice (`notifier.runEndedText`) fired for a run that ended only while its screen was hidden and the run-end option was on. That notice is reused through the same `NoticeGate`, which shows one notice at a time, and the new rule replaces it for the runs it covers, so a run never gets two notices. When a translation run or redo of this window finishes, the pure function `notifier.runFinishedNotice` decides whether to tell it. It is due only when all of these hold:

- The run ended just now: `RunEnds` saw it running in this session, so a reload or redraw never repeats it.
- It finished well (phase `done`).
- It wrote: not `wroteNothing`, `nothingDone` or `quiet`, and `done` above 0.
- The run-end option is on.

When due, it shows "Translation finished: {count} texts processed." (or the one-text form) as an information notice with Open Review, which opens the Review tab. It shows whether or not a screen is visible, because no page draws the run any more. `notifier.finishedNoticeOwns` keeps the older notice silent for every finished translation run or redo, even one that translated nothing. Failed, paused and stopped runs, other screens' runs and helper jobs keep their earlier behavior. The style guide (rule 6, notifications) and an Added bullet in the 0.6.7 Unreleased section describe it.

A review then found that the count was wrong. The notice said "translated" and used `done`, which the tool raises for every finished text whatever its outcome (`mt_fallback.py`). Failed and held-back texts were therefore announced as translated. The fix looked for a written count first, and none is available:

- `translate.py run` reports no structured written count for a finished run. The written total is printed only as a localized text line (`engine.run.done`).
- Its causes carry `written` only for a pause or a stop.
- The Translate tab's own written figure comes from a recheck after the run, which the extension host does not have when the run ends.

The sentence now says "texts processed". A run whose every text was held back or refused still gets no notice. The tool reports such runs with the causes `all_held` and `writes_refused`, which set `wroteNothing`. A notice that gives the exact written count would need the tool to add one to its output, for example in a final progress line. `notifier.test.ts` passed 31/31, including a case with held and refused texts.

**Written count (hardening, owner-approved).** The tool now reports the count. `hub/cli/run.py run_models` counts each model's outcomes per language (`_tally_outcomes`: written, parked as held, refused as failed; unchanged and not-sent texts are not counted). It sends one `run_tally` cause line per language (`_report_tally`) when the run finishes well, before the held and nothing-written notices so those stay the last word, and when it pauses, before `run_paused`. A failed run sends none; its own cause says how far it got. `redo` goes through the same function. The new code is listed in `hub/causes.py CODES` and in `docs/analysis/run_failure_causes.md`. The extension adds it to `SUCCESS_ONLY_CODES`, and `NOTICE_CODES` leaves it out, so it is never picked as a run's cause. It is worded in `causes.ts` for a screen that only has the line. `runService.addTally` adds each part's lines to `RunState.tally`. The paused-run record keeps the tally, `readPaused` drops a damaged one on its own, and Resume carries it on, so the finish counts every part. `runFinishedNotice` now says "Translation finished: N texts translated." from the written total and shows nothing when it is 0. That covers a run whose texts were all unchanged, which sends no tally at all. The run-end setting's wording now names the finish notification: the sidebar gear option, `package.nls.json`, the README and the settings catalog row A18 (`hub/l10n/locales/en/settings.json`).

**Show Details (feature, owner-approved).** The finish notification has a second button, Show Details. It opens a native Quick Pick (non-modal) with one row per language, sorted by name (`notifier.tallyRows`): "N translated, N held back, N failed". A language with held or failed texts has the warning icon on its label and its fix in its detail line: they wait on the Review page. Choosing any row opens the Review page. A run with no counts shows an information message instead of an empty list. The style guide's notifications rule 6 describes it.

Checks: `npx tsc -p .` clean. Python, isolated, one process per file: `test_causes` 25/25 (5 new `RunTallyTests`), `test_settings_catalog` 17/17, `test_engine_followups` 59/59, `test_plural_number_hardening` 46/46, `test_run_preview` 13/13, `test_manifest_create` 23/23. Node: `notifier` 32/32, `runService.pause` 49/49 (2 new), `causes` 23/23, `translate.controller` 118/118, `runService.oneModel` 11/11, `sidebar` 47/48 (an existing failure in "an installed copy uses only the saved setting").

**Third review (7 findings, all confirmed and fixed).**

1. Show Details sent held and failed texts to Review, which lists neither. Held texts are listed on Problems: missing texts, plus held rows from the `run --dry-run` held list. Their row now opens Problems narrowed to that language. A failed write's reason is written only in the run's log, so that row opens the log. With no log, the row says to translate the language again on Translate, and choosing it opens Translate. A language with both gets two rows, one per fix. The `run_tally` wording in `causes.ts` says the same and offers Open Problems for held texts.
2. A resumed run whose last part wrote nothing got no notice, because `wroteNothing` describes only that part. `runFinishedNotice` now decides on the summed written count alone.
3. The finish notice dropped the run's own notice (languages skipped, plural texts held) and its fix. The run service keeps it as `RunState.endNotice`, leaving out the nothing-written notices, whose facts the per-language counts already give. The notice text is added after the count, and its button comes first. A fix the notification cannot carry (a one-click repair, a file) becomes Open Translate.
4. A finished translation that wrote nothing got no notice at all. `notifier.runEndNotice` now makes the whole choice, which makes it testable: the finish notice when it has text, otherwise the older run-ended notice under its own rules.
5. A part cut off by closing the editor sent no `run_tally`. Each finished text's progress line now carries `outcome` (written, held or failed), added to `_common.progress` and the run reporter. The run service counts these as they arrive, so the kept record holds them. At the end of a part, the tool's `run_tally` lines replace the live counts, so nothing is counted twice.
6. The finish notice went through the NoticeGate, so it could hold back or drop a later failure's notice. It is now shown directly, as the rate prompt is (`showFinishedNotice`).
7. Added "Do not show again", which turns `run.notifyOnEnd` off.

Checks: `npx tsc -p .` clean. Node: `notifier` 35/35, `runService.pause` 50/50, `progressLine` 9/9, `causes` 23/23, `runService.oneModel` 11/11, `translate.controller` 118/118, `sidebar` 47/48 (the same existing failure). Python, isolated, one process per file: `test_causes` 26/26, `test_engine_followups` 59/59, `test_run_preview` 13/13.

**Not verified (written count and Show Details).** Opening Problems from a held row has not been tried in VS Code, and neither has whether it shows the held texts. A held text that replaced nothing (a retranslation that kept its old text) is not on Problems. The detail line names only texts "still missing or held". The notification, its Show Details Quick Pick and the Review page opening from a row have not been seen in a running VS Code. The Arabic and French text of the changed setting (`package.nls.ar.json`, `package.nls.fr.json`, `hub/l10n/locales/{ar,fr}/settings.json`) and the new extension strings are not translated: no translation run is allowed here. The screenshot fixtures under `extension/test/fixtures/screens/` still hold the old A18 wording. A run whose run-end check restored values ends as failed, so it sends no tally and gets no finish notice.

**Not verified.** No one checked the sidebar visually in a running VS Code: the new "Now:" and fix rows, the arrow icon, how rows clip at narrow widths, and whether focusing the view from Resume, the status bar and Show It works. VS Code adds the numeric view badges of one container on the activity-bar icon, so the Check view's problem count and the run percent would have shown as a sum. A pure function, `sidebarModel.sidebarBadges`, now clears the Check badge while the run badge is set and restores it when the run badge clears; the count stays on the Problems row. `sidebar.test.ts` covers it (46/47, same existing failure). No one has looked at the icon in a running VS Code to confirm it shows only the run percent during a run and the problem count after. `TreeView.reveal` selecting the run row has not been tried in VS Code either. A run tick that redraws the tree between the lookup and the reveal makes the reveal fail; the code then only focuses the view. The extra selection highlight this leaves on the run row has not been looked at. The run-finished notification has not been seen in VS Code. Its count was first the processed count; the written-count hardening above replaced it.
