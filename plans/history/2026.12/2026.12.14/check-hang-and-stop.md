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

