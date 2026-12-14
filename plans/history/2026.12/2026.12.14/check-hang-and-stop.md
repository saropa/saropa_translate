# Check hang and Stop

A "Checking: Progress over time" check stayed on screen for 1:02:34 against a 10-minute child limit, with no control to end it. Two causes: the check scheduler's child-end handling could throw after marking the run settled, so the promise never resolved and the run waited for ever, and the elapsed time came from the wall clock while the limit is a Node timer that does not count the time a suspended PC slept.

## What changed

- `runCheckChild` (`extension/src/checks/scheduler.ts`): everything after the settled flag in `finish()` now runs inside a try/catch that always resolves `{code, stdout: "", stderr, json: null, reason}`. The timer path (kill, then finish) can no longer end in an uncaught exception or a pending promise.
- Watchdog in `Scheduler.run()`: the run's wait races against an abort promise. A repeating look (every 15 seconds, and at every progress line) compares the wall clock with the run's start; past `WATCHDOG_MS` (2 x `CHECK_TIMEOUT_MS`, 20 minutes) the children are ended and the run settles as a failed result. The look at the next progress line or poll covers a host that woke from sleep. `CHECK_TIMEOUT_MS` moved from `extension.ts` into `scheduler.ts` so both limits live in one place.
- Watchdog result: a failed check result whose line says what failed, why and what to do ("did not finish and was ended after 20 minutes ... Press Refresh to try again"), with the failure log written and the timeout cause attached. The header shows it as the usual failure line with Try Again.
- `ChildRegistry` (`scheduler.ts`): records the children the extension spawned per check kind. `killKind` ends exactly those; on Windows `killChildTree` runs `taskkill /pid <that pid> /T /F` for each, elsewhere `child.kill()`. A stopped kind refuses new children until its next run, so a multi-step check cannot start its next step after Stop.
- `Scheduler.cancel(kind)` and `Scheduler.stopped(kind)`: cancel ends the children, drops a queued rerun (without this the check restarted at once), stores no result, raises no failure, clears running/began/progress and emits progress null. A project change also ends running checks and their children.
- Header Stop (`dashboard/js/screens/frame.js`, `host.js`, `screenPanel.ts`, `protocol.ts`): a link-style Stop button beside the "Checking: ..." line sends `{type: "stopCheck"}`; the screen panel cancels every running check the shown tab shows. No modal, no confirm.
- Stopped state: `Frame.stopped` (`{name, at}`, additive, present only while the stopped check has not run again). The header shows "Stopped: <name>", "Stopped <time>", "Nothing was changed. The last result stays until the check runs again." and a Check Again button. No error icon, no alert role, no failure line.
- Strings: `kit.header.stop`, `stopped`, `stopped_at`, `stopped_help`, `check_again` in `dashboard/strings/kit.en.json`; the watchdog sentence goes through `t()` and the generated `extension/l10n/bundle.l10n.json` was regenerated.

## Card and header states

| State | Where | Fix in the same place |
| --- | --- | --- |
| Checking, elapsed | Header | Stop |
| Stopped by the person | Header (neutral info) | Check Again |
| Ended by the watchdog | Header failure line and the check's card (what, why, what to do) | Try Again in the header, Refresh |

## Tests

- `extension/test/unit/checks.stop.test.ts`: a throwing end handler still resolves (exit path and timer path); the watchdog ends a never-answering run with state cleared, progress null and a plain-words failure; a wake from sleep is noticed at the next progress line; Stop ends only the spawned child of that kind, leaves no result, clears state and records the stop; a stopped kind starts no further step; a Stop-ended child reports reason `cancel`.
- `extension/test/unit/frame.stop.test.ts`: Stop is drawn only while checking and one click posts `stopCheck`; the stopped line has no failure markup and its Check Again posts `refresh`; `parseFromScreen` accepts `stopCheck`.
- `extension/test/unit/screens.host.test.ts`: `stopCheck` ends the shown tab's running check, the frame carries `stopped` and no `failed`, and a Refresh clears it.
- `frame.freshness`, `screens.kit` and `activity` tests: expected header text now includes the Stop label.

## Not done

- A suspended host still shows the wall-clock elapsed time until the first look after wake; the first look then ends the run.

## Per-step elapsed time in the header

- Problem: the header read "Checking: <check name> · <total>" only, so a slow check did not show which of its commands was slow.
- A check kind declares each command it runs with the optional `ctx.step?.({ id, index, total })` (`CheckStep` in `extension/src/checks/types.ts`). The scheduler keeps the newest step per running kind with its start time from the scheduler's own clock (`deps.now`), the clock that also gives the total's start; `Scheduler.step(kind)` returns it and the step leaves with the run (end, Stop, watchdog, project change). Declaring a step notifies the progress listeners so the screen redraws.
- `extension/src/activity.ts`: `stepName(id, t)` maps a declared id to plain words; an id without words, a check that declares none and a one-step check show no step part. `checkActivity` takes the declared step; `activityLine` appends " · step {index} of {total}: {name}" and the step's own time. The status bar uses the same function. `Frame.rechecking.step` (`extension/src/screens/protocol.ts`, additive, optional) carries `{ label, index, total, since }` to the dashboard; `frame.js` `activityWords` draws it with `kit.header.activity_step` and ticks it each second from its own start time.
- Declared by the history check (progress history, then bad translations) and the all-projects review check (every project, then newer checks); other kinds declare none and are unchanged.
- Strings: `kit.header.activity_step` in `dashboard/strings/kit.en.json`; four step names and the line template through `t()`; `extension/l10n/bundle.l10n.json` regenerated (English only).
- Header example: "Checking: Progress over time · 1:02:34 · step 2 of 2: Looking for wrong translations · 0:45" beside the existing Stop button. No new warning state is added.
- Tests: `activity.test.ts` (line text, no step for unknown, absent or single-step; header text and per-second tick), `checks.scheduler.test.ts` (step kept with the scheduler clock, redraw notified, cleared at run end), `overview.kinds.test.ts` (history declares step 1 of 2 before its first command and step 2 of 2 before its second).


## Process-tree kill and review findings

Review of the unreviewed range (dry-run cap and refusal wording, cache key and l10n bundle, hang fix with Stop and watchdog) found six items; all six are fixed.

### Bounded process-tree kill (`extension/src/processTree.ts`)

- Problem: `taskkill /pid <pid> /T` follows live parent links. A grandchild whose parent already exited (a launcher that handed over) is not reached and keeps running and holding the output pipes.
- Windows: the process table is read first (`Get-CimInstance Win32_Process`: pid, parent pid, creation time in ms), the tree below the spawned pid is walked downward (a dead parent's pid stays recorded in its children's rows), then `taskkill /pid <pid> /T /F` ends the live tree and one script ends exactly the descendants found.
- POSIX: checks and `safeSpawn` children are spawned with `detached: true` (own process group) and ended with `SIGKILL` to `-pid`. A child not recorded as a group leader is never signalled by group; it gets the plain kill.
- Bound on what can be named: only pids below the spawned pid in the table read just before the kill; a descendant must be created after its parent and after the spawned child (the child's own creation time while alive, otherwise the moment the extension spawned it; with neither, nothing is named); each pid is re-checked against its creation time inside the kill script, so a pid reused in between is skipped; the extension host's own pid is never listed; pids and times in the script are validated integers.
- Fallbacks: an unreadable table or a table query past 8 s ends the live tree only (previous behavior); a program that cannot start falls back to `child.kill()`.
- Reach: Stop (`ChildRegistry.killKind`), the child timeout, the output cap overflow and the wall-clock watchdog all end the child through `killTree`; `safeSpawn.killProcessTree` delegates to it. The child timeout and the output cap previously called plain `child.kill()`.

### Review findings fixed

- `scheduler.ts`: a run ended by a project switch deleted the next run's aborter (Stop and the watchdog then did nothing for it) and set `stoppedAt` for the new folder. The run now removes only its own aborter and records Stop only for the current project generation.
- `cache.ts` and `extension.ts`: a stale lock that could not be renamed (EPERM, EACCES) read as another window winning and nothing was logged. Only ENOENT now means that; other errors are reported with the file named and rethrown, so the check runs instead of waiting for a result that never arrives.
- `cache.ts` and `extension.ts`: the heartbeat rewrote the lock in place, so a reader could see an empty file, call it stale and replace a live lock. The heartbeat now writes beside and renames over it (`CacheFs.replace`).
- `qwen_engine.py`: the graceful `taskkill` refusal (exit 1 or 128) was written to errors.log on every ordinary shutdown; only the forced call counts now.
- `tabTrap.ts`: a failure logged by `traced()` was logged again by `wrapTab`; the error is marked and logged once.
- `safeSpawn.ts`: `killProcessTree` used default stdio and no `unref`; it now shares the hardened helper.

### UI warning audit

Warnings in the reviewed range: the watchdog failure card (what, why, "Press Refresh to try again" and Try Again in the header), the Stopped line (neutral, Check Again), and the dry-run refusals (each worded with its own fix). Each has its fix in the same card; none added.

### Tests

- `extension/test/unit/processTree.test.ts` (19): table parsing, descendant walk including a dead launcher, unrelated process excluded, recycled-pid and cycle guards, kill script content, Windows sequence with fake spawn, unreadable table, hung table query, no pid, POSIX group kill and its fallbacks.
- `checks.stop.test.ts`: a project switch leaves the next run's Stop working and not marked stopped.
- `translate.readiness.test.ts`: `processTree.ts` joins the list of files that start only fixed OS programs.

## Descendant discovery without PowerShell

`processTree.ts` read the Windows process table only through PowerShell. When PowerShell was missing, blocked or slow, the kill fell back to the live tree alone and reparented grandchildren survived.

- Sources are tried in order, each with its own limit: PowerShell (8 s), then `wmic process get ProcessId,ParentProcessId,CreationDate /format:csv` (4 s). `wmic` needs no PowerShell and no install; where a Windows build no longer ships it, that source fails like any other and the chain ends at the fallback. No third source exists: `tasklist` does not report parent pids.
- A source counts as failed when the program cannot start, errors, runs past its limit (then it is ended), or prints nothing readable. The next source is then tried. If none answers, only the live tree is ended.
- `parseWmicTable` reads columns by header name (their order is not fixed), tolerates NUL and doubled carriage returns, converts the CIM time with its UTC offset in minutes, and floors to milliseconds like the PowerShell source. Rows without a creation time are skipped.
- Ending on the `wmic` path: the PowerShell kill script is unavailable, so the table is read again just before the kill and only rows whose pid and creation time both match the first read are ended with `taskkill /pid ... /F`. A failed re-read ends nothing beyond the live tree.
- Guards unchanged on every path: descendants bounded by the spawned child's creation time (or spawn moment) and each parent's creation time, the host pid and the spawned root never named, only the spawned child's tree walked.
- Degraded outcome: `killTree` takes an optional `onDegraded`, called once when no source answered. `killChildTree` in `checks/scheduler.ts` logs it quietly, in plain words, with the other check-child kill outcomes (Stop, timeout, output cap, watchdog all use it). No new card or warning is shown; the quiet log line names what remained possible (helper processes still running).
- Tests (`processTree.test.ts`, 29 total): `wmic` parsing (offsets, noise, bad rows), `wmic` supplying the table when PowerShell fails, PowerShell winning when it answers, pid reuse between read and re-check, failed re-check, host and root never named, both sources failing, per-source timeouts in sequence, and a throwing `onDegraded`.

## Steps in the other multi-command checks

The step declaration (`ctx.step?.({id, index, total})`) was used by the history and review_all kinds only. The other kinds that run several commands one after the other now declare theirs before each command; the header shows "step N of M: <plain name> · step time" as it does for history.

| Kind | Steps (index of total, plain words) |
| --- | --- |
| reports | 1 of 5 Reading the check before saving; 2 Reading the check before every publish; 3 Reading the check before every merge; 4 Reading the coverage summary; 5 Checking release readiness. Each status read and its preview of the opposite change count as one step. |
| pc | 1 of 5 Reading this PC's hardware; 2 Measuring free memory and disk space; 3 Checking the tool's setup; 4 Checking the background helper; 5 Reading the helper's signals |
| settings | 1 of 3 Reading the tool's settings; 2 Reading past settings changes; 3 Listing the projects |
| site | 1 of 2 Reading the website's pages; 2 Reading the website's languages |
| engines | 1 of 4 Checking the installed engines; 2 Looking up engines online; 3 Counting texts made by an earlier engine; 4 Checking the local model runner. Steps 2 and 3 run only when asked. |
| flutter | 1 of 4 Counting the texts to translate; 2 Checking regional English; 3 Comparing regional differences; 4 Checking the Flutter text list. Steps 3 and 4 run only when asked. |

- The total is fixed per kind. A step that is not asked leaves a gap in the numbering; the total never changes during a run.
- Kinds left without steps: single-command kinds, `review` (its commands run in parallel, so no one command is the current step), `bench` (a per-folder command count that varies with the folders found), `repairs` (one command per run).
- The words are registered in `stepName` (`extension/src/activity.ts`) through `t()`; an id without words leaves the step part out of the line.
- Tests: `extension/test/unit/checks.steps.test.ts` (order of declared steps and commands, fixed totals, skipped steps, a failed first command declares only its own step, plain words) and `activity.test.ts` (words for every id, the header line).

## Windows Script Host as a table source

`wmic` is removed on newer Windows 11 builds, so the second source could fail on current Windows and leave only PowerShell. A source that ships with Windows and needs neither was added.

- Source: a JScript file run as `cscript //nologo //E:jscript <file>`, doing a read-only WMI query (`SELECT ProcessId,ParentProcessId,CreationDate FROM Win32_Process`). The script text lives in one constant (`WSH_SCRIPT`) in `processTree.ts`. It is written to a private temp folder under `os.tmpdir()` (`saropa-ptree-*`) for each read and the folder is removed when the read ends (answered, failed, error or timeout). A temp folder that cannot be written counts as a failed source.
- Chain order: PowerShell (8 s), Windows Script Host (5 s), `wmic` (4 s), then the live tree alone with `onDegraded`. Each source moves on by its own limit.
- Output shape, measured on Windows 11 build 22631: a header line `ProcessId,ParentProcessId,CreationDate`, then one `pid,ppid,CIMdate` line per process, for example `24596,28316,20261214132528.148567-300`. 464 rows read in about 0.3 s; the reader's own row matched its real start time. The header and date text match `wmic`, so `parseWmicTable` reads both.
- The kill path for this source matches the `wmic` path: the table is read again from the same source just before the kill and only rows whose pid and creation time both still match are ended with `taskkill /pid ... /F`. A failed re-read ends nothing beyond the live tree.
- Guards unchanged: creation-time ordering, pid-reuse re-check, host pid and spawned root never named, only the spawned child's tree.
- Tests (`processTree.test.ts`, 38 total): the script source supplying the table, PowerShell winning, fall-through to `wmic` with the temp script removed, unwritable temp script, pid reuse and host/root exclusion, failed re-check, every source failing, hung sources in sequence (PowerShell, script, `wmic`, live tree), and the real temp file and folder removed after the read.

## Step drift guard

Nothing failed when a command was added to a kind without updating its declared step total. `extension/test/unit/checks.steps.guard.test.ts` now covers every kind file in `extension/src/checks/kinds/`.

- Runtime: each kind runs under a fake `ctx.cli` that records commands and a recording `ctx.step`. Scenarios drive every optional branch (online lookup off or on, rollback available, a command-only or script project, a Flutter project with regional varieties, settings held by the tool or only in the project). Per run, indexes are within 1..total, strictly ascending, with unique ids and one total, and no command runs before the first declaration. Across scenarios the announced slots are exactly 1..total, and the first word of the commands inside each step is pinned.
- Source level (fallback for branches no scenario reaches): the number of step declarations in the file equals the total, the ids and indexes match the runtime ones, and the count of `.cli(` call sites is pinned.
- Kinds without steps sit in an explicit allow-list with the reason and a pinned call-site count: single-command kinds, `review` (commands run in parallel), `bench` (command count varies with the runs found), `repairs` (commands report their own progress lines). A kind file in neither list fails.
- Drift found: the after-translating (`after_run`), `brands`, `handover` and `projconf` kinds ran two or three commands in a row with no steps. They now declare `after_run_list`, `after_run_presets`, `after_run_interpreters` (total 3), `brands_list`, `brands_suggest`, `handover_plan`, `handover_list`, `projconf_show` and `projconf_save` (total 2 each), with words registered in `stepName`.
