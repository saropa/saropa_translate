# Links, quiet buttons, Copy Path and Jobs rows

Row actions (Open Log, Pause, Stop, Show in Folder) become quiet buttons with an icon, foreground text and a toolbar hover fill, and the Activity row keeps title, status and controls on one line. Every Open Log, Open File and Open Folder action gets a joined, icon-only Copy Path twin, and the commit hook scans only staged locale catalogs.

## Engineering report

Range reviewed: 930fb77e (quiet buttons, Activity row layout, no repeated status detail), 2c31091c (hook scans staged catalogs only), 43d29a57 and 34b17322 (Copy Path beside every opener; joined icon-only pair), merge 2579f556. Review level: medium, no auto-fix.

Findings applied:
- host.js marked a copy as sent before the channel check, so a missing channel still showed "Copied". The mark is now set only after the message is posted.
- kit.js kept the first click's revert timer, which reset a second click's check icon early. The pending timer is now cancelled before a new one is set.
- The twin's accessible name was always "Copy Path". It now carries the opener's own name when it has one.
- Logs "Copy Path" beside Open Folder redrew silently when no log was chosen. It now sets the `copy_failed` note.
- `.kit-copy-pair` was not positioned, so its hidden label and status could widen the page. It is now `position: relative`.
- `kit.copy_path.title` was unused and is removed from `kit.en.json`.

Findings left as is (nits, no behavior fault in current callers): the copy twin of an expander opener runs the opener's expand step; the pair wrapper is returned instead of the button (benchmark.js already handles it); the hook's locale trigger is limited to `.json` catalogs, which are the only catalog format of this repository.

Tests added: two `--files` scope tests in `scripts/.shared/i18n/tests/test_project_mode.py` (unstaged bad catalog skipped, staged bad catalog still found, backslash path normalized) and one Copy Path accessible-name and timer test in `extension/test/unit/screens.kit.test.ts`.

Focused results: extension `screens.kit` 79/79, `screens.host` 64/64, `activity.screen` 33/33, `errorReport` 16/16, `review.screen` 57/57, `issues.screen` 39/39, `logs.tab` 16/16, `logs.other` 5/5. `test_project_mode` 32/32 and `test_locale_catalog_check` 29/29 (Python, isolated, one process per file). Two failures belong to other sessions' commits and were not touched: `style.guards` (banned phrase "exit code" in `checks/scheduler.ts`, from 5fd5da15) and `problems.screen` (group header carries two actions after the Keep All button of 92425d22).

UI rule 7.11: the touched lines change buttons only; no warning was added or changed. Existing warnings on Activity, Problems, Review and Issues keep their fixes, enforced by the passing screen tests. A full per-screen listing was not produced.

## Warnings audit

Every warning on Activity, Problems, Review, Issues and the header, with its fix (rule 7.11). Line numbers are in `dashboard/js/screens/` and approximate.

Line numbers are in dashboard/js/screens/ unless a path is given; they are as of this change (+/- a few lines).
"Fix" is the button name or the plain sentence in the same card. "ok" = fix present and verified in code.

| Screen | Warning | Fix | Source |
|---|---|---|---|
| Activity | Row chip "Failed" (problem) | Open Log (+ Copy Path) when the row has a log; cause text in the detail line. NEW: no log and log not gone -> sentence "No log was written... start it again from the screen that began it" | tabs/activity.js:25, 183, 205; extension/src/screens/tabs/activity.ts:240 |
| Activity | Row note framed "attention" (languages a job skipped) | The note sentence names the act per cause (Allow Changes, Resolve Conflict, Remove Duplicate Texts, open the job's log); links are linkified by the page | tabs/activity.js:193; extension/src/screens/tabs/translate.ts:1291 jobSkipped |
| Activity | Memory line "refused" (problem) | NEW: sentence (restore a good copy of the memory database file, restart helper) + Open Background Helper button | tabs/activity.js MEMORY_LEVELS, memorySection |
| Activity | Memory line "writes_stopped" (attention) | NEW: sentence + Open Background Helper button | same |
| Activity | Memory line "failed" (problem) | NEW: sentence "Restart the background helper..." + Open Background Helper button | same |
| Activity | Memory "stopped", "unavailable", "unknown", "starting", "ready" | neutral/ok/spinner, not warnings (Translations still run); no fix needed | same |
| Activity | Held line ("helper stopped, line waits") | Resume Line (blue) | tabs/activity.js:397 |
| Activity | Row "Waits for Resume Line" / paused / consent waits | neutral rows; Resume / Resume Line / Allow Changes named in the sentence | tabs/activity.js:36 whyLine |
| Activity | Helper not running line | neutral muted line; says it starts by itself | tabs/activity.js:402 |
| Activity | Log removed or moved (row) | neutral; remaining logs listed as Open buttons (go-to-file + Copy Path) | tabs/activity.js:142 drawGone |
| Activity | Note of a click that changed less than asked | neutral muted sentence ("That job has ended...") | tabs/activity.js:296 |
| Problems | Out-of-date window (alert, attention) | Reload Window (blue) | tabs/problems.js:763 outdatedLine |
| Problems | Critical block broken/warning (error/warning icon, frame) | Step button of the guided path (Fix N Problems / step), run slot beneath | tabs/problems.js:1040-1064 |
| Problems | Block "missing" / "unused" (attention) | Translate N link to Translate / Remove Unused (blue) | tabs/problems.js:1070-1102 |
| Problems | Simple head (attention) | Fix N Problems (blue), Translate link | tabs/problems.js:1190-1204 |
| Problems | Checker-updated note | neutral frame, no fix needed (the automatic check already re-judged) | tabs/problems.js:782 |
| Problems | Notice line (tone warn/bad) | Allow Changes (approve) / n.fix button / Open Log; the sentence in extension setNotice calls names the act (e.g. "Press the same button to try again", "Reload the window, then fix again"); a run's own failure also sits on the run bar with Open Log and the cause's fix | tabs/problems.js:1458; extension/src/screens/tabs/problems.ts setNotice calls |
| Problems | Undo line (tone bad: Not undone) | Undo button stays, Open Log, text says "Edit those texts by hand in For Translators" | tabs/problems.js:1501 |
| Problems | Plural card (warn) | Fix N Plural Texts button, or Open File + Try Again for skipped files; read-only project gets the by-hand sentence | tabs/problems.js:1700-1731 |
| Problems | Long texts fold (attention) | per-row Accept This Text with note; sentence on card | tabs/problems.js:1795 |
| Problems | Bad translations fold (attention) | Remove N Bad Translations | tabs/problems.js:1806 |
| Problems | Failure line (red, a card's read failed) | Open Log (+ Copy Path) and Try Again; no-log sentence says where the next log appears | tabs/problems.js:1844 failureLine |
| Problems | Failed-translations note (warn/bad) | sentence names the act in each case (Refresh the screen / Open Report / Paste Fixes again); dismiss is not the fix | tabs/problems.js:1909; extension/src/screens/tabs/problemsFailed.ts:119-215 |
| Problems | Failed-translations fold (problem/attention) | Copy for AI, Open Report, Paste Fixes, Import Fixes | tabs/problems.js:1938 |
| Problems | Brief fold / brief note / guided flow (attention, bad) | Fix button of the note (n.fix), Open File, Open Log, Copy Path; guided: Check, Undo Achanges, For Translators | tabs/problems.js:1994, 2170-2192, 2146 |
| Problems | "Why Fix This Language is off" (warn) | Reload Window (outdated) or Refresh | tabs/problems.js:2062 guidedOffLine |
| Problems | Texts needing a person (attention fold) | each row names its decision and where (For Translators); conflict cards carry their fix button | tabs/problems.js:2408 |
| Problems | Broken language files (problem fold) | per-file Fix button; grammar error: sentence says where to look | tabs/problems.js:2373, 2416 |
| Problems | Removals fold (attention) | unreadable: Try Again; repeats: Choose Another Model + Open Settings | tabs/problems.js:2432-2462 |
| Problems | Uncut list could not be read (attention) | Try Again + Open Log | tabs/problems.js:2546 |
| Problems | One language's list could not be read (attention) | Try Again + Open Log | tabs/problems.js:2560 |
| Problems | Row "not listed / places unknown / held" lines | plain muted information with the way on in words; held rows have Accept / Redo buttons in the row | tabs/problems.js:3262 and row cards |
| Problems | Missing-language rows (gray not-translated icon) | Translate These (opens Translate) | tabs/problems.js:3421 |
| Problems | Run failure with no log/cause (kit) | see header/frame row "Run bar failed" | frame.js |
| Review | Headline (tone warn/bad: texts need a look, held back) | Redo / Fix buttons in the headline; held-back detail sentence says "Redo them, or edit them yourself" | tabs/review.js:790, 805 |
| Review | Past redos read failure (problem) | Try Again + Open Log | tabs/review.js:495 |
| Review | Restore preview read failure (problem) | Try Again + Open Log | tabs/review.js:593 |
| Review | Restore refused (changes not allowed, attention) | Allow Changes button, or sentence "Use Allow Changes at the top of this tab first" | tabs/review.js:604, 707 |
| Review | Singular restore failure (problem) | Try Again + Open Log | tabs/review.js:695 |
| Review | Singular needs by hand (neutral) | neutral: sentence + the file as an Open button (go-to-file, Copy Path); no button can write the text | tabs/review.js:680-690 |
| Review | Restore row statuses (Can restore, Same, Changed, ...) | neutral/ok badges, not warnings | tabs/review.js:556, 643 |
| Review | Notice (attention/problem), incl. model busy | n.fix (Show It) for model busy; text from the run's cause (line + fix). Gap noted below for no_tool | tabs/review.js:988; extension/src/screens/tabs/review.ts:781-783 |
| Review | Row error (red, a redo failed) | the same click's run bar carries the cause's fix + Open Log; the row's own buttons stay for a retry | tabs/review.js:1648 (kit row error), kit.js paintError |
| Review | Edit placeholder lost (warning icon) | the sentence is the fix: "Keep {names} from the English: the app fills it in." | tabs/review.js:1495 |
| Review | Check failed / stale ("last good") | kit.failure with Try Again + Open Log; last-good label is neutral | tabs/review.js:775-785 |
| Review | Generator note | neutral developer information; files named are Open buttons | tabs/review.js:935 |
| Issues | Summary headline (broken/warnings) | lead button (Open Issue / Fix / Allow Changes) beside it, or the detail sentence naming the issue | tabs/issues.js:578-606 |
| Issues | Record missed last check (attention) | Update Issue List | tabs/issues.js:594 |
| Issues | Allow Changes needed line | Allow Changes button (kit.allowButton) | tabs/issues.js:604, 953 |
| Issues | Whole-tab failure | Update Issue List (blue) + Open Log via kit.failure | tabs/issues.js:463 |
| Issues | Note line (attention/problem: failed, history, unsaved, invalid, empty, partial) | failed/history: RETRY sentence ("Press the same button to try again. The log says why") + Open Log; unsaved: Open Languages; invalid/empty: the sentence says what to type; partial: the tool's `left` sentence | tabs/issues.js:164-176 |
| Issues | Fix All per-issue result (failed/unsaved/partial) | retry sentence per row; unsaved: Open Languages | tabs/issues.js:685 |
| Issues | Row severity icons (broken/attention) | the row opens to its card; the card's fix buttons (fixButtons) carry the fix | tabs/issues.js:84-99, 968 |
| Issues | QA preview "reopened" (problem pill) | confirm bar: Close Fixed Reports / Cancel | tabs/issues.js:346 |
| Header/frame | Out-of-date window (alert) | Reload Window (gray) | frame.js:405 |
| Header/frame | Check failed (error icon, alert) | cause's button, else Try Again; Open Log when a log exists; help sentence | frame.js failedNodes |
| Header/frame | Check stopped | neutral line + Check Again | frame.js paintFreshness |
| Header/frame | Run bar failed (problem frame) | run.fix button + Open Log; NEW: neither present -> sentence "Press the same button to try again." | frame.js paintRun, fixNode |
| Header/frame | Run bar "done but nothing done" (attention) | summary is `{line} {fix}` of the cause (runService.ts:2287) | frame.js runLevel |
| Header/frame | Run bar "stopped" (was attention) | NEW: neutral (the person's own act; nothing can clear it) | frame.js phaseLevel |
| Header/frame | Tab count badges (level in tooltip only) | plain count, no marker; the tab's own headline carries the fix | frame.js setCount |

### Warnings fixed in this change

1. Activity: memory "refused", "writes_stopped", "failed" had a state line and a Details line, no next step. Added per-state sentence + Open Background Helper button (existing `projects.idle.open_settings` string, existing `switchTab helper` message). Strings: `activity.tab.memory.fix.refused|writes_stopped|failed` (activity.en.json).
2. Activity: failed row with no log and no "log gone" line had no next step. Added `activity.tab.failed_fix` line.
3. Frame: run bar in "stopped" was an attention frame with no fix. Now neutral (phaseLevel).
4. Frame: failed run bar with neither a cause fix nor a log had no next step. Added `kit.run.failed_fix` sentence (kit.en.json).

### Gaps found (outside the five screen scripts, or need l10n bundle regeneration)

- extension/src/screens/tabs/issues.ts:483 "The note is too long." names no act. Fixed afterwards: "Shorten it, then press Save Note again." plus the new key in extension/l10n/bundle.l10n.json (generated file; not edited).
- extension/src/screens/runService.ts:1181 "The Saropa Translate tool files are not on this PC." (reason no_tool) has no what-to-do and shows as a Review problem notice (review.ts:783) and on the run bar. No existing button clears it; the sentence needs the owner's wording.
- Memory fix sentences name the "Saropa Translate data folder" in words (no raw path, so nothing to link); whether "restore a good copy" is the right owner action for a refused or short database is unverified (tm/README.md only says the service refuses and leaves the file untouched).

### Follow-up changes in this pass

- Copy Path beside Open Folder on Logs: a test pins the `copy_failed` note when no log is chosen, and a second test pins the copied case.
- The Copy Path twin with no VS Code channel: a test pins "Not copied" and the cross icon.
- Quiet-button coverage: file openers in rows (Problems, Review, Issues, Languages, Overview, Translate) are now default buttons with `go-to-file`; adjacent links in Overview causes, the run bar, the guided Problems flow, Website language rows and Problems > Missing became quiet or gray buttons with `arrow-right` or `folder-opened`. The quiet-row selector gained `.pr-miss-head`, `.web-gate-row`, `.review-restore-item`, `.ov-source-item`, `.is-sample` and `.lang-list li`. Toggles, prose links and lone navigation links stay links.
- Warnings fixed: Activity memory states (refused, writes stopped, failed) now carry a sentence and Open Background Helper; a failed Activity row without a log says what to do; a stopped run bar is neutral; a failed run bar with neither fix nor log says to press the same button again; the Issues note-too-long line now says "Shorten it, then press Save Note again."
- Still open: the `no_tool` line ("The Saropa Translate tool files are not on this PC.") on Review and the run bar has no button that clears it; its wording needs the owner. The wording of the memory fix sentences (restore a good copy of the memory database file) is unverified.


## Icon-only Copy Path

- Every webview Copy Path control is built by one helper, `iconOnlyCopy` in `dashboard/js/screens/kit.js`: the `copy` codicon only, with the single `kit.copy_path` string moved to the tooltip, the screen-reader label and a visually hidden label (nothing is removed). A check icon marks a copy, a cross marks nothing copied, and a polite status says "Copied" or "Not copied".
- Two paths reach the helper: the opener twin (`copyPath: true` on a button, via `withCopyPath`) and a copy fix that carries `isPath` (Problems report and hand-over paths, via `copyPathButton`). The second path had still drawn a text label and was the last webview holder.
- A path copy fix is marked `isPath` in `extension/src/causes.ts` and carried through `extension/src/screens/protocol.ts`.
- Guards: `screens.kit.test.ts` fails a Copy Path with a visible text label; `style.guards.test.ts` fails a screen file that builds its own Copy Path label, a second catalog entry for the string, or a missing hiding rule.
- Left as text on purpose (native VS Code toast buttons take text labels only): the error notification, the engine-settings export toast, the Open Log notices, the report-opened toast, the setup-check toast, the repair-log toast and the notifier's hand-over fix in `extension/src/errorReport.ts` and `extension/src/extension.ts`. No sidebar menu item carries a Copy Path label.
- Warnings on the touched screens: only buttons changed; no warning was added or removed, and each existing one keeps its fix.
- Tests: screens.kit 83, style.guards 51, causes 28, problems.failed 12, problems.handover 36, problems.controller 125, logs.tab 17 all pass. screens.host (63 of 64, link-markup wording) and errorWords.guards (26 of 27, exit-code wording) fail on text outside this change.


## Closing fixes

Owner-authorized fixes that close the gaps and failures listed above.

- Plain error words: the hub's `envelope.what_failed` sentence read "failed (exit code N)" and failed `errorWords.guards`; it now reads "did not finish." The scheduler's check log line reads "stopped with an error (code N)". Other locales keep their older wording until the translation hub regenerates them.
- `screens.host`: the failure summary for "Python could not be started" carries link markup (`[This PC > PC Settings](tab:settings)`) by design (messages link their target); the assertion still expected the markup stripped and was the stale part, so it now expects the link.
- Missing tool files: `RunOutcome.fix` carries Choose Tool Folder (`saropaTranslate.chooseRepoFolder`, already allowed and used on the home and Translate cards) for a refused start, a refused Resume (paused bar) and a refused Start Ollama. Review draws it in the notice card. The button opens the folder picker only; nothing is installed or updated.
- Memory repair wording: `tm/README.md` and `tm/API.md` say a refused service leaves the file untouched and a table over 1% below the manifest stops writes until the owner decides; they name no restore step and no accept command. The database sits in the folder set by `shared.tm.database` or the storage settings (default the hub folder), so "Saropa Translate data folder" was inaccurate. The lines now name `tm.sqlite`, say nothing was changed, and say to put a good copy back in the folder it was in, then restart the helper. A command to accept a lowered row count does not exist; whether the owner needs one is unverified.
- Quiet buttons: `.run-actions` and `p.kit-log` joined the quiet-row selector in `dashboard/css/buttons.css` (existing tokens, no new class). Visual result unverified (no browser run).
- Guards: `style.guards` fails a screen file that builds its own Copy Path control (kit.js is the only allowed file); `screens.kit` pins the check and cross swap of the newest-repair-log Copy Path (Overview and Problems build it through `copyPath: true`, and the command has a copy twin in `COPY_TWIN_COMMANDS`).
- Sample-data notice: sample (fixture) mode is switched on only by the `SAROPA_SCREEN_FIXTURE` environment variable when the editor starts, so no setting, command or button can leave it from inside the window. The refusal (Review notice, paused bar, run bar; one `sampleModeText` in `runService.ts`) now says to close the window and open the editor again without that variable. `review.screen` pins the sentence and the run service's refusal (58 tests pass).
- Tests (all pass): style.guards 52, errorWords.guards 27, screens.kit 85, screens.host 64, review.screen 57, activity.screen 33, problems.screen 86, translate.screen 102, checks.scheduler 58, review.controller 76, runService.queue 19, Python test_cli_json 19.

### Warnings on the touched screens, each with its fix

| Screen | Warning | Fix |
|---|---|---|
| Review | Tool files are not on this PC (problem notice) | Choose Tool Folder button in the same card |
| Run bar (paused) | Resume refused: tool files missing | Choose Tool Folder button beside the line |
| Run bar | Start Ollama refused: tool files missing | Choose Tool Folder button beside the line |
| Review | Another run is under way (problem notice) | The sentence says to stop it or wait; no button can clear it |
| Review | Runs are off because this window shows sample data (problem notice) | Sentence: close the window and open the editor again without `SAROPA_SCREEN_FIXTURE` (no in-app switch exists) |
| Activity | Memory refused | Sentence (reworded) and Open Background Helper |
| Activity | Memory writes stopped | Sentence (reworded) and Open Background Helper |
| Activity | Memory failed | Sentence and Open Background Helper |
| Translate | Folder opener line (p.kit-log) | Not a warning; look change only |
