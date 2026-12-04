Status: Fixed

# Pause and resume, expected end, and meaningful "broken texts"

A translation run could only be stopped, never paused and resumed, and its run bar showed no speed or expected end. A language row on Audit > Overview said only "Broken texts" with bare counts ("Broken: 394 · Warnings: 1,470 · Missing: 5,869"), which named neither the reason nor the fix.

## Original report

> BUG_need pause+resume, ETA, and meaningful "broken texts"

Screenshot: `need_pause_resume_eta_broken_texts.png` (Audit > Overview, Urdu row: "Broken texts", the three bare counts, and a run bar with Stop only).

## What changed earlier (commits up to ca9f8e7c)

- Pause and Resume on a translation run (`translate.py run --pause-file`, cause `run_paused`); a paused run waits in its own bar with Resume and Stop, also after an editor restart (global state).
- The run bar shows words a minute and the expected end as a 12-hour clock time, from measured work only (style guide 6.2).
- Language rows count texts translated wrongly, those that may be wrong and those not translated yet, name each reason with a count (opening Problems on it), and offer Repair, Review and Translate.
- Plain wording ("translated wrongly", "may be wrong", "not translated yet") across the status bar, notifications, tables and Problems; Pause and Resume commands beside Stop; a paused run on the status bar.

## Review fixes (this change)

A code review of d5d94d9a..ca9f8e7c found nine gaps; all nine are fixed.

1. Status bar (`extension/src/statusBar.ts`): the paused run no longer outranks the helper's error or work, setup needed, a failed check or the problem counts. Those keep the icon and click, and the paused run becomes a tooltip line naming the Resume command. With nothing more urgent the paused item shows, above "checking" so the bar does not flicker.
2. and 3. Resume command (`screens/screenPanel.ts`, `extension.ts`): resumes exactly one run. With several paused, a quick pick (not a modal) lists them. The run's screen opens first, so the resumed run bar, or a refusal beside Resume, is in view.
4. Disk-only language (`dashboard/js/screens/tabs/overview.js`): Add to Project Languages changes only the tool's copy (`projconf change`); the project file is written by Save, which has its own approval. The row shows Add alone, never Allow Changes or the read-only sentence beside it.
5. Translation runs off with only untranslated texts: the line says "Translation runs are off in this build." Untranslated texts no longer count as a write, so no Allow Changes, read-only or "buttons return" line appears for them.
6. The "not translated yet" line has a Show Texts button (Problems, severity `missing`).
7. Running state of a language row (`screens/tabs/overview.ts`, `screens/runService.ts`): comes from the run service's live runs (`RunService.writing`, `TabContext.writing`), so a Translate-tab run and a resumed run show. Only runs that write translation files count: a real translation run (its `--locale` values, or every language) and the safe-fix write (`RunRequest.writesLocales`). Export, Add, Remove and the safe-fix preview do not. The screen host re-sends open tabs when the written set changes.
8. Problems (`dashboard/js/screens/tabs/problems.js`): a cause focus from Overview is kept until that language's own rows arrive, then its known problems are shown, so a cause made only of known problems no longer reads "No problems match" on a cut list.
9. Wording: the sidebar's Overview and Translate tooltips, `translate.lang.missing`, and the Problems chip and severity say "not translated yet". The CHANGELOG entry now says button labels and the browser dashboard's table columns keep "Missing". The Pause command has separate lines for "already pausing" and "the pause request could not be written".

## Hardening (after the review)

1. Status bar (`extension/src/statusBar.ts`): under a more urgent item (helper error or work, setup needed, a failed check, problem counts, a run under way) the paused run's pause icon now follows that item's own icon, so it is seen without hovering. The urgent item keeps its icon, color and click; each status has one icon. "Tool needed" stays alone, since Resume cannot run without the tool.
2. Write declaration (`extension/src/screens/runService.ts`): Create Regional English (`variants`) wrote translation files but declared no languages, so its Overview rows never said a run was on them. `RunRequest` is now a union: a request with `writesProject: true` must carry `writesLocales` (a list, `"args"` for a translation run's own `--locale`, or `"all"`), and `TabContext.run` takes the distributed `RunInput`, so a new writing command does not compile without it. Every existing write declares its languages (Translate, Overview, Problems, Review, Issues, Reports). `runService.pause.test.ts` holds `@ts-expect-error` lines that break the build if the declaration becomes optional again.
3. Add to Project Languages: `test_projconf.py` adds a project with its own settings file, a disk-only language and no approval, and checks that `projconf change --op add-locale` leaves every project file byte for byte the same; `overview.controller.test.ts` checks that Overview's Add runs without a confirm, as a read-only `projconf change` with no `--apply`.
4. Problems (`screens/tabs/problems.ts`, `dashboard/js/screens/tabs/problems.js`): a failed read of one language's list is now state (`rowsFailed`). The clicked cause stops waiting, and the error shows where the rows would be, with Try Again (reads the same language again for the same check) and Open Log. The notice "Use Refresh to try again" is gone. The cause focus also no longer ends while the read is still under way (`rowsCut` must be known).

## Pause After This Language (feature)

- Tool (`scripts/.shared/hub/cli/run.py`, `hub/translate/runner.py`): the pause file's first line `after-language` asks for a pause at the next language boundary; any other content pauses at once, as before. `run_models` keeps each language's texts together (`language_order`), checks `pause_at_language` between languages inside a model (`runner.execute`) and before the next model loads, and sends `languages` (languages not finished yet, the one under way included) on its progress lines. On the last language there is no boundary, so the run simply finishes. Resume is the same command; it plans only the languages left. Console: write `after-language` into the `--pause-file` path (the option's help says so).
- Extension: `RunService.pause(runId, "language")` writes the word, only while the tool reports more than one language left; Pause afterwards overwrites it with the plain pause, which stops sooner. The run state carries `languages` and `pauseAfterLanguage`; the end, the paused bar, the kept record (editor restart) and Resume are those of Pause.
- Run bar (`dashboard/js/screens/frame.js`): Pause After This Language sits beside Pause, only while another language follows; pressed, it reads "Pausing After This Language..." and the speed and end time hide, as for Pause. Pressing Pause then hides it (one signal: "Pausing...").
- Command `saropaTranslate.pauseRunAfterLanguage` ("Pause the translation run after this language"): in the command palette, and in the Run menu only while a run with another language to go is running (context key `saropaTranslate.multiLanguageRun`). Each answer has its own status line, including "The run is on its last language. Use Pause to stop it now."

## Second review fixes

1. Refused Pause (`runService.ts`, `frame.js`): every refusal of a running run (no pause file, already asked, last language, pause file not written) now raises `RunState.pauseRefused` and sends the state at once. The run bar notes the count at each click and drops its click-time "Pausing..." when the count rises, so the buttons, speed and end come back.
2. Throttle (`runService.ts`): a progress line whose `languages` count differs from the last one is sent at once, past the 100 ms throttle.
3. Project (`runService.ts`): each run records the project open at its start; `writing()` counts a run only when that project is the open one (either side unknown counts).
4. Atomic pause file (`runService.ts`): the word is written to `<pause file>.tmp` and renamed into place, so the tool never reads an empty file (the plain pause). A failed rename removes the side file; the run's end removes both.
5. Failed model (`run.py`): a model that cannot load takes its languages out of the progress `languages` count (`report.drop`), which sends a new line. A tried model, loaded or not, now counts as started, so the check before the second model runs when the first one failed.
6. Encoding (`run.py`, `pause_text`): a UTF-16 byte-order mark (either order) decodes as UTF-16, a UTF-8 mark is dropped, and NUL characters are removed, so `echo after-language > file` in Windows PowerShell 5.1 pauses after the language.
7. Mark-only commands: `findings accept` and `findings unaccept` write only the dismissal store, `set --unaccept-finding` only the acceptance record, and `levels approve|block|unblock|queue` only `levels.jsonl` (`hub/audit/levels.py apply`; only `clear` goes through `commit_value`). These runs now declare `writesLocales: []` (Problems dismiss and undo; Review level changes through `levelWrites`, which keeps the rows' languages for Use English). `set --accept-finding` keeps its language, because on a writable project it goes through `commit_value`.
8. Resume pick (`screenPanel.ts`): after the quick pick, a run no longer waiting (resumed from its bar, or replaced) answers "none" and nothing starts.
9. `runner.py`: the language-boundary condition is wrapped in parentheses over two lines.
- Agreement: `runService.pause.test.ts` reads `PAUSE_AFTER_LANGUAGE` from `scripts/.shared/hub/cli/run.py` and compares it with the extension's constant.

## Hardening and Keep Going (third round)

1. Writes that could not name their languages now name them where the tool can tell:
   - Fix Plural Texts: the languages of the files in the preview card (`plural-forms.v1` `files[].locale`); with no preview, every language.
   - Remove Unused Text: a read-only `keyscan remove --preview --json` run first (new `--json` flag), whose `files[].locale` are the languages written; an unreadable preview marks every language.
   - Import Corrections: the languages the corrections name; Restore from a backup: the languages of the chosen texts.
   - Issue fixes (one and Fix All): none. The tool's fixes (`hub/issues/setting_fixes.py`) write ignore files, `requirements.txt` and a "pt" label in source or config files, never a target language's file; `test_setting_fixes.FixedRulesPinTests` pins the three rules, so a new fix forces a second look.
2. Every-project Review: `RunRequest.writesIn` declares, per project folder, the languages a run writes; `writing()` then marks only the open project's entry, whichever project was open at the start. The folders come from `projects list` (`Approval.folders`); a project whose folder is not listed is left out. Only Use English writes translation files; the other level changes mark nothing.
3. Problems: a language read refused before it started (another run on the screen, runs off, no tool) keeps the refusal's own sentence (`rowsFailed.reason`) and shows it after "The {language} texts could not be listed.", beside Try Again.
4. Keep Going (`kit.run.keep_going`, command `saropaTranslate.keepRunGoing` "Keep the translation run going past this language", Run menu entry under context key `saropaTranslate.pauseAfterLanguagePending`): `RunService.keepGoing` renames the pause file to `.cancel` and removes it, clears `pauseAfterLanguage`, and allows Pause After This Language again. A plain Pause cannot be taken back. Race: if the tool already read the word at a language's end, the run still ends as paused (`pauseAsked` stays set) and the paused bar with Resume shows. A refused Keep Going raises `pauseRefused`, so the bar goes back to "Pausing After This Language...".

Own review of the new diff found and fixed: the run bar's `keepGoing` message was dropped by the webview's outgoing message allowlist (`OUT_TYPES` in `host.js`); the approval tests and the Remove Unused test still expected the old shapes.

## Fourth review fixes

1. Remove Unused Text (`problems.ts`): a preview stopped with Stop ends the action, and a stopped removal ends the loop over English files; rows of files never reached leave the busy state without an error.
2. Run bar (`frame.js`): the Pause After This Language click flag clears once the run's own state reports `pauseAfterLanguage`, so Keep Going from the command or menu gives the bar back.
3. `run.py` `pause_mode`: a pause file removed between `exists()` and the read (Keep Going) is no request (`FileNotFoundError` returns None); other read errors still pause at once.
4. `run.py`: a model that stops early for a transient reason drops its languages from the progress `languages` count.
5. Problems: a language read refused as busy waits for the screen to have no run (`TabContext.whenIdle`, answered by the screen host on the run's end) and reads once more by itself; a second refusal stays on the line with Try Again (no loop).
6. CHANGELOG: two Internal bullets that sat below the section rule are back in the 0.4.3 Internal group.
- Keep Going command after a plain Pause now answers "pausing" ("The run is pausing now and cannot keep going. Use Resume once it has paused.") instead of saying it pauses after the language.

## Fifth round (adversarial review and Stop)

- (a) Own adversarial review of the fourth round found and fixed:
  - `whenIdle` answered its callbacks inside the run service's change call, so a callback that started a run re-entered the run service while the ending run was still being finished. Waits are now answered on the next turn (`setImmediate`).
  - The busy retry was capped at one automatic try, which left the line up whenever a second run started; a wait is now answered only when nothing would refuse the read, and the automatic tries are capped at three (`AUTO_READS`), then only Try Again is left.
  - `eachRow` (row-by-row writes on Problems) went on to the next row after Stop, and Fix, Remove and Edit tidied the known list with one more run after Stop.
- (b) Fix Plural Texts runs `plural_forms --preview --json` just before the write and marks the languages of that fresh preview; Stop during it runs nothing; an empty preview writes nothing and says no plural text needed a change; an unreadable preview still writes and marks every language.
- (c) `whenIdle` waits until the screen has no run and no approval change runs on any screen (`RunService.approvalUnderWay`), the two causes of a busy refusal, and is checked again on every run change on any screen.
- (d) Multi-step actions checked for Stop:
  - Problems: Remove Unused Text (fourth round), row-by-row Remove, Edit and It's Fine (`eachRow`; It's Fine also skips its rows after a stopped short-label run), Undo (labels, then each row), Fix (no known-list run after Stop), Fix Plural Texts (preview, then write).
  - Review: level changes over several projects now stop at the stopped project; Restore from a backup already stopped on any failure.
  - Overview: Fix and Retranslate stops before the model run.
  - Reports: Stop on an extra page ends the export with no failure note.
  - Issues Fix All and one Fix: the write needs a confirm after the preview, so Stop during the preview leaves nothing to confirm.

## Last review findings

- Screen host: `projectChanged()` and `dispose()` clear the idle waits, so a waiting Problems re-read never runs for the old project or a closed panel.
- Review Keep: Stop on the first run (keep the redone texts) returns before the second (keep the others as they are).
- Tests added for Stop during It's Fine (short labels first, other rows not marked) and during Undo (no further undo run), Keep, and the dropped waits.

## Shared helper for multi-step actions

- `extension/src/screens/steps.ts`: `stepped(ctx)` gives one action its own context. Its `run` starts runs as before until one ends with reason "cancel"; after that every run of the action resolves at once with a stopped outcome and starts nothing, cleanup runs included. `skipped(outcome)` tells such a step from a real stopped run; `stoppedIn(ctx)` lets an action keep a later line from being drawn. A stepped context handed to a helper is returned as is, so helpers share their caller's Stop.
- Actions moved onto it (each begins with `ctx = stepped(ctx);`): Problems `doPlurals`, `doFix`, `eachRow`, `doFine`, `doUndo`, `confirmed` (Edit, Remove, Remove Unused); Review `perform` (Restore from backup and the re-read after it), `performEvery`, Keep (moved out of `handle` into `keep`); Overview `confirmed` (safe fixes then retranslation), `addAll`; Reports `exportReport`, `exportAll`; Issues `addManifest`; Settings `pickRow`, `applyFolders`; Benchmark `tool` (report then import); Engines `runPending` (install, update or download then the online re-check) and `handle` (the part handlers tried in turn).
- One-off checks removed: the Problems `stopped` memory flag and its resets, the Undo `stopped` variable, the Remove Unused `waiting` list and its two cancel breaks, the cancel breaks in `eachRow` and `performEvery`, the Keep cancel return, and the cancel condition before the known-problems tidy in `doFix`. Kept, now read through `stoppedIn`: the Fix Plural Texts preview return (no "refused" notice for a skipped write), the Overview repair line ("Stopped." instead of a fix count) and the Reports page return (a stop is not a failed page). Settings `applyFolders` keeps its own `stopped` for the "Not run." lines and for refused starts.
- Rows: a skipped step's rows leave the busy state without an error (Problems `eachRow` and Remove Unused, Review `runFor`).
- One behavior change the rule requires: Stop during Restore from backup no longer re-reads the backup. The old preview is dropped and the section says "Stopped before every text was put back. Press Read Backup Again to see what is left." with its Read Backup Again button.
- Guard: `extension/test/unit/steps.guard.test.ts` parses the tab sources (and `approval.ts`, `ollamaStart.ts`) with the TypeScript parser, works out how many runs each function may start (helpers followed by name, loops and per-item callbacks count as many, branches and early returns as alternatives), and fails naming the function and line when one that may start more than one does not begin with `ctx = stepped(ctx);`. Self-tests cover chains it must fail and shapes it must pass; removing the guard line from `doFix` made it fail.
- Own review: `Object.create` keeps every context member (no code spreads a tab context or assigns onto one); no engines handler keeps the click's context for later; a stopped Review restore would have shown an empty preview with no line, fixed by the line above; the restore line names the existing button.

## Summary after Stop

- `steps.ts`: each step may name its item (`RunRequest.item`); `plan(ctx, names)` names the items before the first run, so items never reached are listed too. After Stop, an action with two or more items gets "Stopped. Done: {done} of {total}. Not done: {names}. Press the same button again to do the rest." (three names, then "and N more") on the stopped run's bar, through `TabContext.stopNote` and `RunService.stopNote`. The bar sits in the action's own card (its anchor) and is shown even for a run whose result the tab draws itself. The summary is sent again only when it changes. One item or none: the bar keeps "Stopped.".
- Actions with named items: Problems Remove Unused (English files), Edit, Remove and It's Fine (texts, short label warnings), Undo; Review every-project level changes (projects), Restore from backup (files), Keep (new texts, texts kept as they are); Overview Add All (files); Issues Add to Settings (files); Benchmark Send to Engines (the report, the sending). Settings Create Folders already gives every folder its own line ("Not run." for the rest), so it names none. Actions whose steps are a preview, a write and a cleanup of one thing (Fix Plural Texts, Fix, the Engines install then re-check, the report pages) keep the plain "Stopped.".
- Stop lines replaced, so the fact is said once: the red "Stopped." on Problems rows (each row, Fix, Remove Unused), the short-label notice, the Undo "Not undone: N. The log says why." after a Stop, the Fix Plural Texts notice, Review row errors, the Overview result line of a stopped change or repair, the Issues "failed" note of a stopped translation and of a stopped Add to Settings over several files, the Reports "failed" notes, and the Benchmark "step failed" note. Review's restore line now says only "This list is from before the restore. Press Read Backup Again to see what is left.".
- Single translation runs: a stopped `run` or `redo run` whose tool reported its texts says "Stopped after {done} of {total} texts. Press the same button again to translate the rest." (Overview rows, Review redo, Issues translate). The Translate tab already shows written and left counts in its result card, and its bar stays hidden.

## Summary after Stop: review fixes

- Next step per action (`nextStep`): Undo after a Stop keeps the parts not undone as the Undo and shows "The rest can still be undone." with the Undo button in its card; the bar gives the counts only. Restore from backup leaves the next step to the restore section's line and its Read Backup Again button, so the bar gives counts only and the two instructions are one. Other actions keep "Press the same button again to do the rest.".
- Items are keyed by id (`StepItem`: `id`, `name`): Problems rows by row id, Remove Unused files by full path (`fileItems` shows the path only where two files share a name), the short-label part by a fixed id; same-named items are counted apart.
- Restore: each call is one item, shown as its file and language, with "part N of M" when a long file is split; Remove Unused already runs one removal per English file, now keyed by path.
- Every item done, Stop on a trailing unnamed step (the known-problems tidy, the backup read after a restore): the line is "Stopped. Done: {done} of {total}." with no "Not done" and no "press the same button again"; a next step the action gave itself still follows, and an empty one leaves it to the card (Read Backup Again).
- Redo: `redo run` writes its journal only after every model finished (hub/cli/redo.py `_run`), so a stopped redo is not in the earlier redos and pressing Redo again is not "the rest". Its line is now "Stopped after {done} of {total} texts. A stopped redo is not listed in the earlier redos; check the texts before redoing them again."; `run` keeps "Press the same button again to translate the rest." (it picks only texts still to translate).

## Merge with the other pause and resume hardening (4f9dea71)

This work was rebased onto origin/main after 4f9dea71 (report: `need_pause_resume.md` in this folder) hardened the same feature. Where the two overlapped, 4f9dea71's behavior was kept:

- Paused runs are kept per screen and project folder (`pausedKey`, `projectKey`), kept records are v 2 with the first-started args (`migratePaused`), and `resumeArgs` floors at 0; a run whose limit is used up ends as done without a child.
- `Live.project` is the one from 4f9dea71 (a resumed run keeps its paused record's project); `writing()` reads the same field, and `samePlace` now compares through `projectKey`, so the running-row marks and the paused-run lookup agree on one spelling of a folder.
- Models whose texts are all held are visited and loaded only when their digest changed; released held texts are sent after the planned ones.
- A failure of a run's own (a refused load, a server error, values put back) is reported over a pause (`failed_stop`). So when the first model cannot load and Pause After This Language was asked, the run still stops before the second model, but it ends as the load failure, not as paused (`test_after_a_failed_first_model_the_pause_stops_before_the_next` now checks that).

Kept on top, all compatible: Pause After This Language, Keep Going, the Resume pick, `writesLocales` (Translate Again on Problems, new in 4f9dea71, now declares `"args"`), `stepped()` and the summary after Stop, the status bar and row fixes. Per-language grouping and the language-boundary pause work with held texts: released texts go through `language_order` with the planned ones, `reporter.grow` adds their languages to the `languages` count and sends the new count at once (an empty plan still sends a count), and a held-only model whose texts stay held starts no language. No extra was dropped.

## Warnings on the touched screens and their fixes

- Overview language row, "Needs repair" / "Needs review" / "Needs translation": Repair N Texts, Review N Texts and Translate N Texts on the row's lines, or Allow Changes (read-only: the sentence to edit the file by hand).
- Overview disk-only row, "Not in project": Add to Project Languages.
- Overview row with translation off and only untranslated texts: neutral ("Not translated"), with the line "Translation runs are off in this build."
- Paused run bar (attention border): Resume and Stop in the same bar.
- Status bar with a paused run under a more urgent item: the urgent item keeps its own fix (its click); the paused run's icon follows, and its tooltip line names the Resume command.
- Problems, one language's list could not be read (attention line where the rows would be): Try Again, and Open Log when a log was written.
- Run bar, Pause After This Language pressed: neutral ("Pausing After This Language..."), no warning; Pause and Stop stay beside it.
- Pause After This Language command on the last language: the status line says to use Pause.
- Run bar, waiting to pause after the language: neutral, with Keep Going beside it to take it back.
- Keep Going command after a plain Pause: the status line says the run is pausing now and to use Resume once it has paused.
- Keep Going command that could not take the request back: the status line says the run pauses after this language and to use Stop to end it now.
- Problems, a language list refused because another run is going: the refusal's sentence (stop the run or wait) and Try Again in the same line.
- Review, Restore from backup stopped (problem line in the restore section, "This list is from before the restore."): Read Backup Again in the same line.
- Run bar of a stopped action (attention): the summary ends with the fix sentence "Press the same button again to do the rest." (or "...to translate the rest.", or for a redo "check the texts before redoing them again."); for Undo and a restore the fix is the card's own line with its button (Undo, Read Backup Again); the button is in the same card.

## Verification

- Extension unit suite: 1,613 tests, 1,613 pass after the all-done fix (new: Stop on a trailing step after every item finished). Before it: 1,612 tests, 1,612 pass after the summary review fixes (new: same-named items, next step per action, split restore calls, stopped redo wording; the Undo Stop test now checks Undo again). Before them: 1,608 tests, 1,608 pass after the summary after Stop (new: four summary tests in `steps.guard.test.ts`, one run service test for the stopped translation and `stopNote`; the Undo Stop test now checks the summary). Before it: 1,603 tests, 1,603 pass after the shared helper (new: `steps.guard.test.ts`, 8; Review Stop during a restore; every-project Stop leaves no error on rows never started). Before it: 1,594 tests, 1,594 pass (`tsc -p .` then `node --test out/test/unit/*.test.js`).
- Shared helper and summary rounds: no Python change, so no Python test was rerun.
- After the fifth round, Python: the same 14 modules, 224 tests, all pass (no Python change in that round).
- After the fourth review fixes, Python: the same 14 modules, 224 tests, all pass.
- After the third round, Python: `test_keyscan_cli`, `test_keyscan_remove`, `test_setting_fixes` and the modules below: 222 tests, all pass.
- After the second review fixes, Python: `test_engine_followups`, `test_engine_run`, `test_backend_builders`, `test_cli_json_flags`, `test_cli_run_locale`, `test_progress`, `test_progress_line`, `test_translate_idle_gap`, `test_projconf`, `test_label_dismiss` and `test_set_unaccept`: 164 tests, all pass.
- New or changed tests: `statusBar.test.ts` (pause icon beside the urgent icon, run under way, tool needed), `translate.controller.test.ts` (Pause answers, failed pause file, Resume with a pick, regional English declares its languages, Pause After This Language from the command and the run bar), `runService.pause.test.ts` (written languages, the compile-time write declaration, Pause After This Language and a restart), `overview.controller.test.ts` (Add without approval), `overview.screen.test.ts`, `problems.controller.test.ts` and `problems.screen.test.ts` (failed language list, Try Again, cause focus), `screens.host.test.ts` (pause message), `screens.kit.test.ts` (the run bar's button), `sidebar.test.ts`, `translate.screen.test.ts`; Problems screenshot fixtures regenerated (`rowsFailed`); `l10n/bundle.l10n.json` regenerated with `node tools/l10n.js`.
- Python (`D:\Tools\Python\Python314\python.exe -m unittest`, cache isolated by `_isolation`): `test_projconf` 25, `test_engine_followups`, `test_backend_builders` and `test_cli_json_flags` 77, `test_causes`, `test_cli_run_locale`, `test_engine_run`, `test_manifest_create`, `test_progress`, `test_translate_idle_gap`, `test_issues` and `test_progress_line` 133, bench `test_resume` and `test_speed` 30, `test_contract_fixtures` and `test_l10n_picker` 17, `tests/test_entry_dispatch` 53 (1 skipped): all pass. `test_l10n_config` has 2 failures that come from `plural_forms.json` not being listed in `.saropa-translate/config.yaml`, a file this change does not touch.
- No model, Ollama or translation run was started; every run test uses fake backends.
- After the merge with 4f9dea71: extension unit suite 1,722 tests, 1,722 pass; `node tools/l10n.js --check` up to date; `tsc -p .` clean. Python, 22 modules run one file at a time: 400 tests, all pass except `test_l10n_config` (2 failures, the same on origin/main: the config now lists `ar`).
- Visual check in a real VS Code window: not done. The quick pick, the status bar icons, the Pause After This Language button, the Run menu entry and the Problems error line are unverified on screen.
