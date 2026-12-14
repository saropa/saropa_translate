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
