# UI reorganization: finish review of the extension (Git Finish, automatic steps, Problems, idle runs, running list)

The extension work of the UI reorganization run (`git diff 483d5dda..main -- extension`) left open points in Git Finish, the automatic commit after review, the steps after translation, the Problems model and idle runs. This review found several correctness defects in those areas (read-only runs starting the project's steps, a commit judged past texts with no language or a narrowed Review list, Undo of a commit already on a remote) and fixed them with tests.

Scope of this record: Git Finish commit/push/undo, automatic commit after review, after-run automation, idle runs, scheduler, Problems model, outdated window, What Is Running. Out of scope (other workstreams): the Python hub, browser dashboard rendering, Undo leftovers, after-run/script leftovers (before-steps skipped when the list is unread, live step output), check speed.

## Defects found and fixed

### Automatic commit and steps after translation (`extension/src/git/autoCommit.ts`, `extension/src/services/afterRunAuto.ts`, `extension/src/screens/runService.ts`)
- Every ended run of the Translate or Review tab counted as a translation run. Review starts many read-only runs (reading a backup, reading past redos, glossary add, approvals), so each one marked the automatic commit pending and, with the automatic commit Off, started the project's own steps after translation (which may regenerate, commit or upload). `RunState.writesTranslations` is now set from `writtenLocales(request)`; both services follow only such runs.
- A text Review lists with no language (`locale` empty) never matched a file's tag, so it never held the commit. It now holds every file; Finish names it "no language named".
- Review's newer-check list narrowed by `--since`/`--check` (Narrow the list) omits held texts, so the judgment was incomplete. The commit now waits and Finish shows "the Review list is narrowed" with Open Review (`dashboard/js/screens/tabs/finish.js`, string `finish.auto.narrowed`).
- The commit could run while a new translation run was still writing the same files. It now waits while any section's run with `writesTranslations` is running.
- With no branch checked out (rebase, detached HEAD) the commit landed on no branch. It is now refused with a sentence; Finish shows it with its Commit button.
- The pending record was cleared before the push after commit; the new release path below would then have started the steps before a push failure was known. The record now stays (without its waiting line) until the push settles.
- Finish's Commit button and turning the automatic commit off cleared the pending record without telling the steps after translation, so they waited forever. `AfterRunAuto.checkDone` releases a waiting project when its Git step no longer waits (a refused commit still holds it); turning the choice off now requests a git read so the release happens at once.

### Undo Commit (`extension/src/git/finishModel.ts`)
- Only the upstream was checked; a commit pushed under another name or to a second remote was undone as if never shared. Any remote-tracking branch holding it (or a failed read) now refuses Undo as "pushed".

### Problems (`extension/src/screens/tabs/problems.ts`, `problemsModel.ts`, `dashboard/js/screens/kit.js`, `dashboard/js/screens/tabs/problems.js`)
- Translate Again could send nothing (a run sends only missing, failed or outdated texts) while saying "Sent once more". The click now runs the same command with `--dry-run --json` first; when the text would not be sent the row says why and points to Edit; the question names the model. Re-sending a text recorded as fine needs a hub change (`run` accepts only missing/failed/outdated).
- Held-back broken texts dropped out of the guided path's step totals; they now count in the "hand" step.
- Export-only rows have no code places; they are marked `placesUnknown` and say "Search the code for {id}" (neutral info).
- The compact-row Edit clicked the row's toggle in the page; `kit.groupedList` now has `openRow(id)`.
- Undo of an import with unknown languages declared none written; it now declares all. Export for AI: the tab's own selection file wins over screen filters; kinds also come from the check's groups.

### Idle runs, scheduler, What Is Running (`extension/src/services/idleRuns.ts`, `checks/scheduler.ts`, `running.ts`, `services/runningView.ts`)
- Turning the idle switch off left its queued jobs; open idle jobs are now canceled while the switch is off (before a helper this window started is stopped, and again when a helper answers later). Races fixed: a helper that came up after switch-off is stopped; a late queue answer is ignored; concurrent status answers cannot both handle switch-off; Check Again while off starts nothing; fixture mode cancels nothing.
- What Is Running matched its highlight by label (which changes every second); rows now have stable ids. Its top line said "2"/"3" for one translation; it now says whether a model or translation is running. A failed process read shows no processes instead of failing.
- Scheduler: a run's start time now leaves with the run. No lost requests, starvation or re-entrancy found.
- Outdated window: windows on 0.4.3 or older contain no check and need one manual reload (documented in `outdated.ts`).

## Warnings touched and their fixes (style guide 7.11)
- Finish, automatic commit refused "No branch is checked out ...": the card's Commit button and the existing "Fix what Git says" line.
- Finish, automatic commit waits (narrowed Review list): neutral line with Open Review; the sentence names Show Everything.
- Problems, Translate Again cannot send a text: the row's Edit button. No model chosen: sentence names Setup > Engine. Dry run failed: reason with Translate Again and Open Log.

## Tests
Focused tests only, by path, each run after free RAM was at least 2 GB: `finish.controller`, `finish.git`, `afterRun`, `runService.pause` (writesTranslations), `problems.held`, `problems.controller`, `problems.screen`, `screens.kit`, `strings.keys`, `style.guards`, `idleRuns`, `running`, `outdated`, `checks.scheduler`. `node tools/l10n.js --check`: bundle up to date.

## Results
After rebasing on main: `tsc -p .` clean; finish.controller, finish.git, afterRun, runService.pause: 92 of 92 pass; the ten Problems, kit, strings, style, idle, running, outdated and scheduler files: 337 of 337 pass.

Commits: 76e153ed (automatic commit, Undo Commit, steps after translation), 27fe8656 (Problems), c03a2894 (idle runs, What Is Running, scheduler).

## Still open
- Nothing was seen in a live VS Code window; idle runs never ran end to end; push sign-in prompt untried.
- Idle runs only while VS Code is open; French text of the idle switch (`package.nls.fr.json` `config.run.backgroundWhenIdle`) stale; a workspace-level idle setting On with the user setting Off makes two windows queue and cancel the same jobs; a helper that never answers shows "starting" without limit.
- Problems: Undo lost on the next notice; the "not listed yet" line.
- Automatic commit covers Translate and Review runs only; writes from Problems or Overview (Translate Again, fixes) are not followed by it.
- A manual Finish Commit during a running translation write is allowed (a click is the person's choice).
