# WS11: Background daemon and job control

> **Archived 2026-12-13.** Tasks 1-8 and 10 done; journal rotation (open item 8) is built (`JobQueue.rotate`, `daemon/journal.py`). Remaining Windows check is in `bugs/human/WINDOWS_AND_REAL_CLIENT_CHECKS.md`.

Status: tasks 1 to 8 and 10 built (2026-11-29, cloud); tasks 4 and 5 LOCAL-VERIFY (`bugs/human/WS11_DAEMON_ON_WINDOWS.md`); task 9 LOCAL. Wave 4. Mode: CLOUD for queue, debounce, admission and scheduling logic with fake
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

The items below were decided by WS11 on 2026-11-29 under the project rule that threads make these
calls themselves; the owner can override any of them, and none blocks work.

1. **D1 owner record (decided, task 1).** A job runs only with an owner record
   (`daemon/schema.py`): `actor` is always `owner`; `surface` is `cli` (confirmed at an interactive
   prompt) or `dashboard`/`extension` (confirmed by a click, with `session_verified: true` set by the
   server after the per-session token check, D27); `agent_env` lists the agent variables found at
   creation (`bench.gates.agent_variables`) and must be empty. There is no `hub`, `agent` or
   `schedule` actor and no default record, so nothing runs without one. An expiry (`expires_at`) is
   optional and has no default; an expired job never starts.
2. **Hub-queued jobs (decided).** Debounce (`daemon/debounce.py`) produces only candidates; it never
   creates a job. The owner queues a job from the candidates. Automatic retries happen only inside an
   owner-queued job (the `max_attempts` ladder), never as a new job. This is the safe reading of D1:
   nothing runs that the owner did not queue.
3. **Run now and admission (decided).** Run now skips the user-idle wait, the window and the
   back-off (the owner is at the PC and asked for it); every other rule still applies, so a Run now
   job never starts under a game, a build or a busy GPU and still yields to them.
4. **Preemption order.** Plan 6.5 orders six signals. The full order used for the status reason is
   `daemon/status.py` `REASONS`: owner record, fullscreen, user input, VRAM, other GPU load, RAM, CPU,
   busy process, repo state, power, daily cap, window, night cap, back-off, expired. CPU, VRAM, repo
   state and power have no place in the plan's list; their places are a WS11 choice.
5. **`QUNS_APP` blocks too.** Plan 6.4 names three `SHQueryUserNotificationState` values; a Windows
   Store app in fullscreen (`QUNS_APP`) is also treated as fullscreen. An unreadable signal blocks
   (the daemon cannot prove the GPU or RAM is free).
6. **`jobs.v1` confirmed with additions (decided).** WS08's shape is kept; WS11 adds a `daemon` block (state,
   reason code and params, current string, model, VRAM, last error) and per-job `reason`, `priority`,
   `window`, `position`, `parked`, `run_now`; alerts carry `code` and `params`. The live server fills each
   alert's `text` and the daemon block's `reason_text` from the `daemon` catalog, so the pages need
   no new strings.
7. **API token on every route (decided).** Every `/api/` route, reads included, needs the
   `X-Saropa-Session` header, never a URL parameter. How the browser receives the token is task 8.
   An action body that carries `owner` is refused: only the server makes the owner record.
8. **Journal location and growth (decided).** The job journal holds validated values until the batch
   write. Location: `daemon\journal.jsonl` under the per-machine hub folder. It is never compacted
   yet; rotation after jobs end goes with the task 7 log retention (30 days).
9. **Morning summary location (decided).** Plan 9.4 names `d:\src\saropa_translate\reports\nightly\`.
   `scheduler.write_summary` takes the folder; the daemon entry passes `reports/nightly/` under the hub
   repository root (git-ignored), with no drive letter in code.
10. **Entry point (decided).** The plan lists `scripts/daemon.py`, but the scripts were consolidated
    into `translate.py` and `build.py`, so tasks 4 and 8 add a `translate.py daemon` command
    (`--signals` for task 4) instead of a new top-level script.
11. **Shared file touched.** `.saropa-translate/config.yaml` (WS21) gained the `hub_daemon` resource
    for the new `daemon` catalog area, which `test_l10n_config` requires for every area file (the
    same one-entry change WS08 and WS09 made).

## Status log

(Contributor appends dated lines here.)

- 2026-11-29 (cloud, Python 3.13.18, Linux): tasks 1, 2, 3 and 6 built in `scripts/.shared/daemon/`
  (`clock`, `schema`, `status`, `api`, `journal`, `queue`, `worker`, `signals`, `debounce`,
  `admission`, `scheduler`) with the `daemon` catalog area and the `daemon` suite (78 tests).
  Evidence: `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build.py full` exit 0 (check passed; every
  suite passed). Task 2 acceptance: `KillAndResumeTests` kills the worker mid-batch (engine exception,
  and a journal line cut in half) and only the in-flight string is translated again. Task 3: table
  tests per threshold and the preemption order. Task 6: fake-clock tests of the window, stop-by
  (last string starts before stop-by), night cap, keep-awake only while running, sleep through
  stop-by, and the morning summary files. Unverified: everything on Windows (no Windows signal, lock,
  keep-awake or Task Scheduler code exists yet: tasks 4 and 5).
- 2026-11-29 (cloud, Python 3.13.18, Linux): tasks 8 and 10 built. `daemon/server.py` (loopback-only
  `LiveServer` with no address parameter; Host check; session token on every `/api/` route; a
  one-time `/open` code that sets an HttpOnly SameSite=Strict cookie; a CSP nonce for the token
  script; static files confined to `dashboard/`), `daemon/hub_backend.py` (each WS08 action answered
  by its hub call: C15 settings, C13 keys, C16 setup, C12 levels through WS09, WS23 key removal,
  jobs), `daemon/levels_jobs.py` (task 10: one job per project and locale from a level `queue`;
  blocked strings never enter), `daemon/service.py` and `translate.py daemon serve|open|status`.
  Evidence: `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build.py full` exit 0, daemon suite 107
  tests. In the cloud browser check, `daemon serve` ran on a temp hub folder and headless Chromium
  opened the `/open` link. The overview, jobs and configuration pages loaded with no console error,
  a `keys.set` request from the page answered 200 without the key, and a context without the cookie
  got 403. Windows checks: `bugs/human/WS11_DAEMON_ON_WINDOWS.md`. The WS08 Jobs page has no job
  control buttons yet; the `jobs.*` actions are served for WS13 and a later WS08 change.
- 2026-11-29 (cloud, Python 3.13.18, Linux): tasks 4, 5 and 7 built. `daemon/signals_windows.py`
  (ctypes readers for idle time, QUNS, power, NVML with the WS18 fallback, PDH GPU memory per
  process and CPU, the Toolhelp process list; busy builds by image and parent chain, never command
  line; the daemon's own CPU and GPU use excluded; a failed reader is unknown, never a guess;
  keep-awake with `ES_SYSTEM_REQUIRED` only, so the display may sleep), `daemon/locks.py` (instance
  mutex plus the PID and start-time lock file, an `flock` stand-in off Windows, the GPU mutex with
  abandoned takeover, a kill-on-close Job Object), `daemon/settings.py` (every task 7 default; the
  C15 `daemon` section and its validator; read again every poll and at every batch boundary),
  `daemon/alerts.py` (start, finish, failure, progress every 10 percent, at most 3 progress toasts an
  hour), `daemon/logs.py` (JSON lines under `logs\`, redacted, pruned after 30 days) and the
  service loop wired to all of them, plus `translate.py daemon signals`. New reasons `engine`,
  `signals` and `gpu_lock`: a queued job waits with `engine` until WS10 provides the run parts, so
  no model is started yet. Evidence: `scripts/build.py full` exit 0. Windows checks: parts B and C
  of `bugs/human/WS11_DAEMON_ON_WINDOWS.md`.
- 2026-11-30: status checked against the code (files and git history; tests not run). Tasks 1-8 and
  10: modules under `scripts/.shared/daemon/`, their tests and `translate.py daemon
  serve|open|status|signals` present. Tasks 4 and 5 stay LOCAL-VERIFY and task 9 LOCAL: no result is
  recorded in the repository. Open item 8: journal compaction or rotation is not built
  (`daemon/journal.py`). Overnight and background runs from the extension are not ruled (O3).
