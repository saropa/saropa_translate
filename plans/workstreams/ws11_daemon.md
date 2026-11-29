# WS11: Background daemon and job control

Status: not started. Wave 4. Mode: CLOUD for queue, debounce, admission and scheduling logic with fake
signals; the Windows signal, lock and process code is written in the cloud but verified LOCAL only.
Branch: `ws11-daemon`. Plan phase 7. Hub plan sections: 6.1-6.9, 9.1-9.5, 10.3 (live dashboard), D1,
D24, D25, D27.

## Goal

One per-user process that owns the GPU and the Ollama connection, runs owner-queued and
owner-scheduled jobs when the machine is idle, yields within 5 s, checkpoints every batch, and reports
status, alerts and logs.

## Read first

Hub plan 6 (all), 9.2-9.4, 10.3; `docs/OPEN_ITEMS.md` "Design details left open by D1" and "Job
controls, alerts and logging" (open items this workstream must not decide alone).

## Rulings that bind it

D1: an owner-queued or owner-scheduled job is the go-ahead, including pause and resume; agents still
need "run it". Required controls (plan 6.9): run now, pause, resume, cancel, priority, overnight window,
auto-pause on GPU use, scope and reorder, limits. Alerts for success, failure and progress; good
logging. Open: how the daemon proves a job is owner-queued; whether hub-queued jobs are covered.
Until the owner decides, the daemon runs only jobs carrying an owner record created interactively
(design proposal goes under "Open items found"; no default that runs without it).

## Owns

- `scripts/.shared/daemon/` (new package: `queue.py`, `debounce.py`, `admission.py`, `signals.py`
  interface, `signals_windows.py`, `locks.py`, `scheduler.py`, `journal.py`, `status.py`, `alerts.py`,
  `logs.py`, `server.py` for the live dashboard)
- `scripts/.shared/daemon/tests/`
- `scripts/daemon.py` (new entry point)
- one line in `scripts/.shared/commands/cmd_test.py` registering the `daemon` suite (allowed by WS01's rule)
- `changelog.d/ws11.md`

## Interfaces

Consumes C7 (`hub.engines`, WS10), C6 (`hub.write`, WS09), `hub.models` (model choice), `hub.storage`
(where cache and backups live), C5 and WS08 templates (live dashboard). Provides `status.json` (plan
6.8 fields) and a loopback HTTP API for the extension (WS13) and dashboard; the API schema is task 1.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Job record and status schema (owner record, scope, limits, priority, window); API schema for WS13 | CLOUD | Schema tests; proposal for the D1 open details recorded below |
| 2 | Queue, priority, reorder, limits, journal and resume (plan 6.6) | CLOUD | Kill mid-batch in a test loses at most the in-flight string |
| 3 | Debounce (6.3) and admission (6.4) against a `Signals` interface with a fake implementation | CLOUD | Table tests per threshold; preemption order from 6.5 |
| 4 | Windows signals: `GetLastInputInfo`, `SHQueryUserNotificationState`, `GlobalMemoryStatusEx`, NVML or `nvidia-smi`, PDH counters, `SetThreadExecutionState` via ctypes | CLOUD (written, import-guarded on non-Windows), LOCAL-VERIFY | On the owner's PC: each signal printed by a read-only `daemon.py --signals` |
| 5 | Locks: named mutexes `Local\saropa-translate-daemon`, `Local\saropa-gpu-llm`; lock file with PID and start time; Job Object for child processes | CLOUD (written), LOCAL-VERIFY | Second instance refused; orphan test on the owner's PC |
| 6 | Scheduler, overnight window, stop-by, keep-awake only while running, morning summary | CLOUD | Fake clock tests |
| 7 | Alerts, logs and limits as user settings (owner guidance R32) with these defaults: daily cap 4 GPU-hours; overnight window 23:30-06:30, cap 6 GPU-hours, no project selected until the user picks (plan 9.3); keep the PC awake only while a job runs, display may sleep (D25 recommendation); auto-pause thresholds = plan 6.4 starting values; stop after 3 consecutive validation failures on one string (plan 8.2 `max_attempts`); job toasts at start, finish, failure and every 10 percent, under the plan 8.2 toast limits; logs as JSON lines in `logs\` under the per-machine hub folder, level info, kept 30 days | CLOUD | Settings tests: every default present; changing one takes effect on the next batch |
| 8 | Live dashboard server on `127.0.0.1` with a per-session token for controls (D27) | CLOUD | Binding anything other than loopback is impossible by construction (test) |
| 9 | 24 h soak, yield within 5 s in 20 of 20 trials, no run during a build or fullscreen app (plan 12.1 phase 7) | LOCAL | Owner queues the jobs (D1) |
| 10 | Quality levels (contract C12): queue actions at every scope from the levels list (`missing`, `failed`, `outdated`); blocked strings never enter a job; job results move levels only through WS09 | CLOUD | Fake-queue tests per scope |

## Dependencies and parallelism

Tasks 1-3 and 6 need only WS01. Task 8 needs WS08. Real jobs need WS09 and WS10.

## Windows-specific notes

Tasks 4, 5 and every Task Scheduler step are Windows-only and LOCAL-VERIFY. ctypes signatures must be
checked against the Windows SDK on the owner's PC.

## Open items found

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
