# Background helper memory leak, contradictory helper status and repeated engine checks

The background helper reached 7.6 GB of private memory and 464 threads, growing about 450 MB per minute, while the Background and idle runs card could show the helper as running and not running at once. Separately, the engine check ran 104 times in 53 minutes across 6 open VS Code windows.

## Causes

- **Leak.** The extension gave up on `jobs.queue_idle` after 5 seconds while the helper needed over 20, read the timeout as "helper gone" and asked again at every status poll. The helper queued each ask behind a blocking lock, so every abandoned request kept one server thread.
- **Two statuses.** The idle part of the card followed the 5 second status poll; the helper part followed the PC check, which runs at start-up and then at most daily. A killed helper stayed "running" in the second.
- **Engine checks.** Every window focus ran the engine check (about 15 seconds, three Python processes), a focus during a run queued another, and no window used another's result.

## Changes

Commit `9c735bed`:
- The helper refuses an ask at once while a check runs, and applies the agent-session gate before reading any project.
- The idle check has a 60 second limit; a timeout backs the window off for 30 minutes; "already checking" is neither an error nor offline.

Commit `a0d43871`:
- `services/helperMonitor.ts`, fed by the status poll, is the one source of the helper's state; the card shows one line.
- The idle switch is the one place background work is turned on. The helper is restarted with waits of 0, 30 seconds, 2 minutes, then 10 minutes. The Start button and the sidebar gear option are removed; job actions and assistant requests start the helper.
- One helper per user is kept by the helper's own instance lock, which is taken before the session file is written.

Commit `6c8739c2`:
- A window focus runs a kind only when its result is older than its age limit and never queues behind a run.
- A good engine result is shared between windows through `ui-cache/machine`.

## Review fixes

| Defect | Fix |
|---|---|
| A helper started from an agent session refused every ask, and the card offered Try Again, which restarts it with the same environment | The status document carries `idle_check.refused: "agent_session"`; the card has its own line and no Try Again |
| `ensureHelper` counted tries only, so a hung helper held "Starting the background helper..." for over 3 minutes | The wait is also bounded by the clock (20 seconds plus one request) |
| A newer engine result that could not be shared left the older shared one for other windows to adopt | The newer result overwrites the shared file, and readers reject it and check for themselves |
| The failed-check card on Setup > Settings had no button | Try Again, running the check that failed |
| The browser dashboard still named the removed Start Background Helper button | Both strings name the idle switch (French and Arabic still hold the old text) |

## Hardening

| Weakness | Change |
|---|---|
| A check slower than 60 seconds read "not answering" and offered a restart of a healthy helper | The helper publishes `idle_check` (instance, running, finished, result, refused) in its status. The window follows it, takes the result from the status whether or not the request timed out, never restarts during a check, and keeps the last status for up to 10 minutes of unanswered polls during one |
| Agent-session detection matched English wording | Structured `refused` code |
| With the idle switch off, queued overnight jobs waited after a VS Code restart | `daemon status --json` reports `waiting_jobs`; a new window starts the helper when jobs the owner queued or scheduled are waiting and no helper runs. Switch, agent and expired jobs do not count. No new switch or button |
| A helper that outlived its window could only be ended outside the tool | `translate.py daemon stop` ends the lock holder after matching its process ID and start time; Stop Background Helper calls it. A failed stop says so on the card |
| "Turn the idle switch off and on" did not restart a helper the switch had not started | The notice, status bar and cause card name Stop Background Helper |
| One timed-out status poll cancelled the 30 minute back-off | A silent helper keeps the back-off; only a gone or replaced helper resets it |
| A second helper losing the lock after the settle time read as a failed start | Exit code 3 means another helper holds the lock; the card shows starting, then Stop Background Helper if that holder never answers |
| Same-build and shared-data-folder assumptions were unwritten | Documented in `idleRuns.ts`, `helperMonitor.ts`, `helper.ts` and `checks/scheduler.ts` |

## Warnings on the touched screens (UI style guide 7.11)

| Warning | Fix offered |
|---|---|
| Helper: tool files missing | Change Tool Location |
| Helper: did not start; stopped unexpectedly | Try Again (the second also restarts by itself) |
| Helper: not answering, outdated or refused, started by this window | Try Again |
| Helper: not answering, outdated or refused, started elsewhere | Stop Background Helper |
| Helper: started from an agent session | Stop Background Helper when started elsewhere; sentence: close VS Code and open it from the Start menu |
| Helper: could not be stopped | Sentence: restart the PC |
| Helper: no project can take an idle job | Open Projects, Check Again |
| Settings header: paused | Resume Automatic Actions |
| Settings header: override, not saved, alerts off, unattended | Sentence naming the variable or the setting to change |
| Settings: setup list items | Each item's fix button or step; Re-check |
| Settings: a check failed | Try Again, Open Log |
| Issues: fix needs permission; Translate: write first | Allow Changes |
| Reports: not ready to release | Each listed item's own fix |
| Status bar: helper refused this window, or is outdated | Sentence: press Stop Background Helper in Setup > Settings |
| Cause card: helper already running | Sentence: turn the idle switch off, then press Stop Background Helper |
| Notification: helper did not start (including the start for queued jobs) | Try Again, Open Log |
| Notification: helper stopped during a job action | Sentence: try again |
| Notification: helper could not handle a request | Sentence: turn the idle switch off, press Stop Background Helper if shown, then try again |

## Tests

Extension tests, one file at a time with `node --test`, all passed: idleRuns 35, helperMonitor 14, helper.service 10, settings.tab 182, statusBar 42, checks.scheduler 46, daemonClient 11, style.guards 41, errorWords.guards 16, contract 13, inventory 20, cancelStuck 15, sidebar 48, screens.host 58, translate.screen 82, issues.screen 39, translate.controller 121, projects.controller 10, projects.screen 10, overview.controller 70, overview.screen 45, problems.kind 6, problems.controller 117, problems.screen 96, project.settings 33, steps.guard 16, fallback 4, engines.controller 91, engines.screen 80, engines.settings 11, reports.tab 50, review.controller 73, issues.controller 63, causes 26. The compile used the main checkout's TypeScript compiler and type packages, with output in the worktree.

Python, isolated cache, all passed: `test_daemon_idle_jobs` 33, `test_daemon_logging` 13, `test_daemon_windows` 34 (1 skipped), `test_daemon_settings` 27 (1 skipped), `test_daemon_server` 37, `test_daemon_waits` 28, `test_daemon_agents` 14, `test_after_run` 53, `test_setup_cli` 14, `test_cli_json_flags` 25, `test_l10n_hardcoded` 11, `test_l10n_t` 25, `test_l10n_resolve` 12. `scripts/build.py check` passed.

Not exercised: a real helper process (`daemon stop` ran only against a fake process table), several real VS Code windows, and the drawn screens in VS Code. Memory and thread counts were not measured again. French and Arabic strings were not retranslated.

## Open limits

- A project check that never ends, in a helper that still answers, leaves the card on its checking line with no button while the idle switch is on. Turning the switch off stops a helper the switch started and shows Stop Background Helper otherwise.
- The engine card can show "not running" for up to 5 minutes after Ollama is started outside the tool, because a focus no longer rechecks a fresh result.
- The start for queued jobs happens once, when a window opens. A helper that closes with one window is not restarted by the windows that stay open.
- A helper stopped from one window is started again by any window whose idle switch is on.
- Stop Background Helper ends the process outright, including during a job.
