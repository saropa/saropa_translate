# Logging audit (read-only, 2026-12-20)

Owner problem: "the biggest problem in this whole project is the poor logging. It takes too much guesswork to know what is happening, both when models are running, issues, checks, setup, pre and post processing."

Scope: what is logged today, per stage; eight incidents of 2026-12-20 traced to code and to the logs on disk; a design that extends existing modules. No code, model, pull, translation or benchmark was run. Evidence is `file:line` (paths under `scripts/.shared/` unless noted) or a named log file. Anything not verified says **unverified**.

Folders named below: hub data folder = `F:\Ollama\saropa-translate-data` (a second, older one at `%LOCALAPPDATA%\saropa-translate` still holds `daemon\`, `logs\` up to 12-16 and `reports\`; which is authoritative is not stated anywhere a user can see: **unverified** whether anything still writes to the old one).

---

## A. Inventory: what is logged today

Legend: T = timestamp, R = run or job id, M = model, L = locale, K = string key, D = duration, Why = reason, Out = outcome. `Y` present, `-` absent, `p` partial.

| Stage | Where it goes | Format | T | R | M | L | K | D | Why | Out | Findable from UI | Gaps (where the owner guesses) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Setup checks and fixes | `<hub>\logs\setup_fixes.jsonl` (`hub/setup/fixes.py:57`); setup check run results in `hub/setup/checks.py` (no run log found) | JSON lines | Y, **UTC** (`+00:00`) | - | - | - | - | - | p | Y | No (`.jsonl` is not listed by Check > Logs) | Only applied fixes are logged; a check that passed or was skipped leaves nothing. UTC stamp differs from every other file (local). |
| Install checks (per model) | `<hub>\reports\<day>\<stamp>_model_checks_<model>.log` (`hub/engines/install_checks.py`, opened via `RunLog`) plus the jsonl step events on stdout (`install_checks.py:195-215`) | free text lines | **No per-line time** (`loaded in 4.0 s`, `speed run 1: 68.0`) | - | in file name | - | - | p | verdict only | Y | Yes (Logs tab) | Lines carry no clock time; step events have `step`, `done`, `total` but no `text` field (see incident 4). |
| Engine / model pull | helper job log `<hub>\reports\<day>\<stamp>_helper_download_model.log` (child stdout copied by the helper); `engines.pull.*` lines in `<hub>\reports\<day>\<day>_000000_engine_events.log` (`hub/engines/eventlog.py:62`) | jsonl event + `saropa-progress:` line per whole percent, both in the same file (e.g. `20261220_134817_helper_download_model.log`) | log lines `HH:MM:SS` (24 h); engine events ISO local | job id in header only | tag in each event | - | - | p | - | p | Yes (Logs tab); run bar via progress | Every percent appears twice (event + progress line). No speed, no ETA, no layer name a person can read (`status` is a digest such as `pulling e08a5098918c`). A stop line says `stop asked` and not who asked (`..._134817_helper_download_model.log` last lines). |
| Ollama / llama-server start, health | `engine_events.log` (`engines.ollama.start`, `engines.status` every ~10 min); `..._ollama_serve.log`; llama-server stdout to `%LOCALAPPDATA%\saropa-translate\logs\<model>_llama.cpp-llama-server.log` (`hub/engines/llamacpp/backend.py:53`) and `llamacpp-install-*.log` (`install_log.py:25`) | mixed | engine events ISO; llama-server own format | - | - | - | - | - | - | p | Only the `.log` ones in `reports\` | Three different folders; llama-server log is outside the dated folders, so Check > Logs cannot list it. |
| Model load / unload | Ollama request log `<hub>\reports\<day>\<stamp>_ollama_requests.log` (`hub/engines/ollama.py:414-422`, one per process); bench `loads.jsonl` in the run folder (`bench/runner.py:415-503`) | one text line per HTTP call | Y (`HH:MM:SS`) | - | Y | - | - | Y (seconds) | refusal text only | status code | Yes (request log); bench `loads.jsonl` no | A load is a bare `POST /api/generate ... 3.82 s`; no line says "loading X, needs N GB, N free, keep_alive". Unload is not logged in the daemon path (**unverified**; bench logs "unload not confirmed" only on failure, `runner.py:503`). No job or run id on any request. |
| Model running: per string | helper job run log in the **project's** `reports\` (e.g. `D:\src\contacts\reports\20261220\20261220_170415_helper_translate.log`), one line per string from `daemon/service.py:612` | `HH:MM:SS <locale> <key>: <kind>[: <finding>]` | `HH:MM:SS` only (date from the folder) | job id in the first line | **no** | Y | Y | **no** | code only (`parked:findings`) | Y | Yes (Logs tab, project folder) | No model, attempts, ladder step, tokens, model time, repairs applied (all exist in `_Tally`, `hub/translate/ladder.py:104-123`). Every ladder park is labeled `stalled` (`hub/translate/jobs.py:351`). The finding's check ids and details are dropped. Only non-ok and ok lines appear; the log for the 17:04 run has 78 lines in 26 minutes with a 23-minute silence (17:07:10 to 17:30:49). |
| Model running: per batch / queue | daemon JSON lines `<hub>\logs\daemon-YYYY-MM-DD.jsonl` (`daemon/logs.py`): `job_start`, `job_end`, `alert`, `daemon_start`, `memory_start`, `line_held`; journal `<hub>\daemon\journal.jsonl` (state machine, 962 lines, no text) | JSON lines | Y, ISO local | job id | - | - | - | only job_start/job_end pair | `reason` and `reason_params` raw bytes | Y | **No** (not `.log`; `daemon status` prints a different file) | A running job writes nothing between `job_start` and `job_end` (14:06:51 to 14:35:30 on 12-20: 28 minutes). Batch boundaries, yields, model loads, queue position changes are not logged. |
| GPU lock waits | helper: `status.json` field `daemon.wait` (`daemon/waits.py`), reason `gpu_lock` (`daemon/service.py:511-512, 696-697`); bench: one stdout line `[bench] waiting for the GPU (up to 900 s): Local\saropa-gpu-llm is held by another tool` (`bench/admission.py:60-66`, `bench/gpu.py:69-76`) | one line per reason change | bench line: **none** (the wrapper script added its own) | - | - | - | - | wait limit only | holder **unnamed** | timeout error | bench: stdout only; helper: Activity row | The named mutex cannot report its owner and no record is written beside it (contrast the file lock `hub/translate/gpu_lock.py`, which writes pid and label). No heartbeat during the wait. |
| Pre-processing: prompt build, protection modes | none (`hub/prompts/builder.py`, `modes.py`, `encode.py` do not log); `parked.jsonl` stores park records (`hub/translate/parking.py`) | - | - | - | - | - | - | - | - | - | - | Which mode (raw, tag, sentinel) a string used, which ladder step switched mode, prompt size and context size are not recorded anywhere (**unverified** for `holding_store`; the park record keeps reason and findings only). |
| Post-processing: validation, retries, repairs | ladder result in memory; park record in `<project>\.saropa\translate\parked.jsonl`; edge/whitespace repair kinds kept in `_Tally.repairs` (`ladder.py:110`, another agent's work: not read further) | jsonl (parks only) | Y | job id on park | digest | Y | Y | - | reason + findings | Y | Review/Problems screens | Retries and repairs that **succeeded** are invisible; only the final result is stored. The job log shows `ok` for a string that needed three attempts and a repair. |
| Checks and validators (`check`, audit, health, holding) | `reports\<day>\<stamp>_check_<kind>.log` (`log_layout.open_log`, e.g. `20261220_081757_check_project.log`); `hub/crash.py` appends redacted tracebacks to `<hub>\reports\errors.log` (`crash.py:17,77`) | free text | `HH:MM:SS` | - | - | - | - | - | p | p | Logs tab (not `errors.log`) | No check says what it is reading now or how many are left until it ends. `errors.log` is not listed in the UI. |
| Background helper (daemon) | stderr to `<hub>\reports\<day>\<stamp>_helper.log` (10 to 15 lines: start, link, memory service); JSON log above; `status.json` rewritten **only at the end of each tick** (`daemon/service.py:411`) | mixed | helper log header ISO | pid of the `py -3` launcher (26112), not the helper (33256, `daemon.lock`) | - | - | - | - | - | - | helper log: yes; jsonl: no | Two pids for one helper. The helper log says nothing after start, so it cannot show why a job waits. |
| Job line / queue | `status.json` `jobs[]` rows; journal | JSON | `generated_at`, `updated_at` | job id | - | locales list | - | `started_at` | `reason` code, **no numbers** (`status.json` job row has `reason: ram`, no params, no text) | state | Activity page | `eta` and `pace` are null on a running-then-yielded job; `updated_at` 17:07:10 while the log shows the last write at 17:30:49. |
| Bench runs | stdout `[bench] N of M (P%), elapsed ..., <cand> <phase> <locale> <row>, K failed` (`bench/runner.py:329-334`); folder files `results.jsonl`, `timing.jsonl`, `loads.jsonl` (`runner.py:292-293`); report written at the end (`bench/report.py`) | text + jsonl | none on stdout lines | run folder | candidate id | Y | row id | `elapsed` text only | **count only** (`K failed`); error text only in `results.jsonl` (`runner.py:597-599`) | Y | folder chosen by `--out` (the owner's script used `d:\tmp\...`) | When run in the helper the stdout goes into a helper log; when typed in a terminal nowhere unless redirected. |
| Extension | Output channel "Saropa Translate" (`extension/src/extension.ts:203`, `{ log: true }`); session file `<hub>\reports\<day>\<stamp>_extension.log`; run logs via `extension/src/logFile.ts` (twin of `log_layout.py`); Check > Logs tab (`screens/tabs/logs.ts`, 50 newest `.log` only) | text | Y | - | - | - | - | - | p | p | Open Log buttons, Logs tab | Logs tab lists `*.log` in dated folders only: no `.jsonl`, `errors.log`, llama-server logs, bench folders. List capped at 50. |
| CLI messages | stdout/stderr (`hub/cli/_common.py:128` `err`, `_say`), localized strings in `hub/l10n/locales/en/*.json`, `saropa-progress:` lines on stderr when `SAROPA_PROGRESS=json` (`_common.py:202`) | text | none | - | - | - | - | - | varies | exit code | no | CLI output is not written to a file unless the helper or extension ran it. A terminal run of `bench_run` or `engines make-default` leaves no log of its own. |
| Retention | daemon jsonl pruned after `keep_days` (30) (`daemon/logs.py:52-60`, `daemon/settings.py:43`); `errors.log` rotated by size (`crash.py:50`); journal rows rotated (`daemon/queue.py:291`) | - | - | - | - | - | - | - | - | - | - | No pruning found for `reports\*.log` (**unverified** beyond a repo-wide grep). Hub `reports\` is 3.2 GB: 2.7 GB in the 12-16 folder, 0.4 GB in 12-17, 83 MB in 12-20. |

Time formats in use: run-log lines `HH:MM:SS` 24-hour (`log_layout.py:200`); engine events and daemon jsonl ISO local; `setup_fixes.jsonl` ISO UTC; bench report lines none; the owner's wrapper script `[2:21:27 PM]`. The UI guide asks for 12-hour clock times (`docs/UI_STYLE_GUIDE.md:90`).

---

## B. The eight incidents

### 1. Benchmark silent for about 16 minutes: "held by another tool"

**Who held it.** The background helper (PID 33256 per `daemon.lock`), running job `j-b620827c4ab24c1193f550f52b88f740` (contacts translate, 172,565 texts). Not idle, and not a leak in this instance.

Evidence:
- Wrapper result file `d:\tmp\saropa_round1_result_20261220_142122.txt`: 2:24:02 PM `[bench] waiting for the GPU (up to 900 s): Local\saropa-gpu-llm is held by another tool`; then only the wrapper's own "still running, silent for N min" lines; 2:36:28 PM `[bench] 1 of 360`, with that line's `elapsed 0:00:56`, so the bench's run clock started at 2:35:32 PM.
- Hub daemon log `<hub>\logs\daemon-2026-12-20.jsonl`: `job_start j-b620...` 14:06:51, `job_end ... state queued, reason ram, free 7801712640, need 8000000000` 14:35:30.
- The mutex is released in the `finally` of `_run` (`daemon/service.py:639-642`) at job end: 14:35:30 to the bench's start at 14:35:32 matches one 15-second poll (`bench/admission.py:28`).
- The helper looked idle because `daemon status` printed `status.json`, written only at the end of each tick (incident 3), and the helper's run log for that job is silent for tens of minutes.

**Code facts about the lock** (all in `daemon/locks.py` and `daemon/service.py`):
- `Local\saropa-gpu-llm` is a Windows named mutex (`locks.py:35`, `bench/gpu.py:27`). Windows offers no owner query for it. Nothing writes a holder record beside it. The other GPU lock, `nllb-gpu` (`hub/translate/gpu_lock.py:59-130`), does record pid and label, but it is a different lock.
- The helper takes it with `acquire(0)` in `_run` (`service.py:511`) and `_run_child` (`service.py:696`, only for translate and redo kinds, `GPU_CHILD_KINDS` `service.py:70`); the compare, speed-test and trial children take it themselves (`bench/gpu.py:46`).
- **Leak risks (code evidence, no log evidence for 12-20; zero `tick_error` or `job_error` lines in `daemon-2026-12-1[6-9].jsonl` and `-20.jsonl`):**
  - After `acquire` succeeds at `service.py:511`, `self._job_log(entry)` (513), `run_log.line` (516), `skipped/fixed/registered` hooks (539-560), `self.log.log`, `self._alert`, `self._set` (568-576) run outside any `try`. The `finally` that releases starts at 639. An exception there escapes `tick`, `_tick_forever` logs it and keeps polling (`commands/cmd_daemon.py:131-151`), and the mutex stays held with no job running.
  - `_run_child` has the same shape: `_child_log` (698), `self._set` (708), `self.log.log` (712) sit between `acquire` (696) and the `try`/`finally` (713-722).
  - Re-entry: a Windows mutex is recursive for its owning thread. A second `acquire(0)` on the daemon's tick thread succeeds even when a leaked hold exists (`locks.py:182-195` `wait` opens a new handle each call and overwrites `self.handle`), and each `release()` (`locks.py:203-209`) drops one count only and ignores the return value of `ReleaseMutex`. After one leak the daemon never sees the lock as busy and no other process can take it until the helper exits.
  - Thread affinity: `ReleaseMutex` works only on the acquiring thread. Acquire and release are both on the tick thread today (`_tick_forever`); a release moved to the HTTP server thread would fail silently (return value unchecked). No such path found.
- A direct check of whether the mutex is held right now was not made (acquiring it to test would itself take the GPU lock): **unverified** for the current moment.

**Missing line (helper, at acquire and release):** `5:35:30 PM  Graphics card released by the background helper (job j-b620 for contacts, held 28 min 39 s since 2:06:51 PM). Log: <path>`

**Missing line (bench and every other waiter, at the start and every 60 s):**
`Waiting for the graphics card (limit 15 min, 3 min 0 s so far). It is held by the background helper (PID 33256), which has been translating contacts for 18 min (job j-b620827c, 172,565 texts, 412 done). It ends when that job finishes or is paused. To free the card now: Pause the job on Activity.`
When the holder cannot be read: `... held by a program that does not say who it is (no holder record). Close any Saropa tool still running, or stop the helper from Activity.`

### 2. "Not added to the line: The daemon is not running" while the helper ran and accepted the job

Code: `daemon/cli_queue.py:259-265`. After `helper.act(...)`, if the answer is `None` (no session file, connection refused, **timeout after 10 s**, or an unparsable error body, `cli_queue.py:128-147`), or `ok` is false with an empty `problems` list, or `result` lacks `job_id`, the code prints `daemon.cli.queue.refused` with the fallback `daemon.cli.not_running` (`hub/l10n/locales/en/daemon.json:15,27`). One message covers four different facts.

What the logs show for the incident (`d:\tmp\saropa_round1_result_20261220_133504.txt` lines 114-122, 1:35:21-24 PM): the helper log `<hub>\reports\20261220\20261220_133521_helper_download_model.log` records job `j-d73026b8...` (pull of Index-Translate-9B) started at 13:35:21, and a **new** helper (`..._133534_helper.log`, daemon.lock pid 33256) started at 13:35:34-35, which logged `idle_jobs_dropped` and `line_held`. So the helper that accepted the job was replaced seconds later (the extension's helper restart, `helper-restart.marker`); the client's answer was lost or empty while the job was already in the journal. Which of the four paths was taken is **unverified** (nothing logs the HTTP exchange).

**Missing lines:**
- Terminal, by cause: `Could not confirm that the job was added: the background helper did not answer within 10 s. It may still have added it: check Activity (job list: <path>) before running this command again.` / `The background helper stopped while this command was sent (restart at 1:35:34 PM). Run the command again.` / `The background helper refused the job: <its reason>.` / `No background helper is running. It was started for this command and answered at ...` (only this last text may say "not running").
- Helper journal and daemon log, on every request: `action jobs.queue_job from terminal: accepted as j-d73026b8 (pull Index-Translate-9B), position 1` or `refused: <reason>`.

### 3. `daemon status` showed `generated_at` hours stale and state idle while the helper waited

Code: `commands/cmd_daemon.py:236-262` (`_status`, `_status_json`) print the file `<hub>\daemon\status.json`. The file is rewritten in exactly one place, after a **tick finishes** (`daemon/service.py:240-244`, call at 411). A tick that runs a job spans the whole job (`tick` holds the lock across `_run`, `service.py:364-412`), so the file keeps whatever `waiting` or `idle` block was current when the job started. The live document is available over HTTP (`service.py:226-238` `status()`; the fix comment says status requests are answered live), but the CLI never asks for it and never prints the file's age. The file also shows two reasons that can disagree: `daemon.reason` (first failing rule: `user_input`, "the PC is in use") and `daemon.wait.reason` (deciding rule: `gpu_busy`, later `busy_process`, `daemon/waits.py:7-12`); at 5:41 PM the file said `busy_process`, python.exe, "a build, test or publish is running" with no way to tell whose python.exe.

**Missing lines (output of `daemon status`, first line):** `Background helper running (PID 33256, since 1:35 PM). Now: translating contacts, job j-b620827c, 412 of 172,565 texts, running 18 min. (live)` and, when the file is used: `Status file last written 2:06 PM (3 h 35 min ago): it is only rewritten when a job ends; the helper itself is running job ... since 2:06 PM`.
**Missing helper behavior:** write `status.json` at least every 30 s while a job runs, and add `"live": true` plus `now` to the document.

### 4. Pull progress lines "pull H: step" with empty payload; "5.1 of 5.1 GB, 99%" repeated; jsonl without readable text

The "pull B/H: step" text is produced by the owner's wrapper (`d:\tmp\saropa_round1_test.py:770-777`) formatting the helper's jsonl: it prints `event.get('text') or event.get('status') or ''` for `progress` events and `event.get('event')` otherwise. The tool's events are the cause:
- The install checks emit `{"event":"step"|"progress", "step": <readable text>, "done", "total", "percent"}` on the **same jsonl stream** as the download (`hub/engines/install_checks.py:195-215`, schema `EVENT_SCHEMA`). Readable words are in field `step`, not `text`, so a reader that knows the download shape finds nothing (`pull B: ` empty) or only the event name (`pull B: step`). Evidence: `d:\tmp\saropa_round1_result_20261220_142122.txt` lines 226-238.
- The download dedupe key is `(status, whole percent)` (`hub/engines/actions.py:130-135`). At 99% to 100% Ollama sends several layers and phases (`pulling <digest>`, `verifying sha256`, `writing manifest`), each with a new `status` but the same `text`, so the same "5.1 of 5.1 GB, 99%" prints again for each status; `text` is built from the sum over layers only (`actions.py:93-101`), and the `status` text is a digest, not words. `_emit` prints the human line only when `text` is non-empty (`hub/cli/engines.py:607`), so phases without a total (manifest, verify, write) print nothing at all.
- Each percent also appears twice in a helper job log: the jsonl event and the `saropa-progress:` line (`engines.py:603-606`, log `20261220_134817_helper_download_model.log`).

**Missing lines (one readable line per phase change, and one per 10 s of the same phase):**
`5:10 PM  Downloading Hy-MT3-7B: 5.1 of 5.1 GB (99%), 61 MB/s, 3 s left. Phase: last layer.` / `5:10 PM  Download finished. Checking the file's checksum (verify), about 20 s.` / `5:11 PM  Writing the model's description to Ollama.` / `5:11 PM  Download complete: Hy-MT3-7B, 5.1 GB in 1 min 12 s.`
Every jsonl event gets `text` (same words) and `phase`.

### 5. Paused job with reason `helper_closed`; nothing said it blocks the line or what Resume Line starts

Code: `daemon/queue.py:48, 389, 394-396`: when a helper restarts under a running job, that job is set to paused with `helper_closed`, and `line_held()` is true while any such job exists. `tick` then stops picking jobs (`daemon/service.py:377-381`): **no other job runs**. Texts exist (`hub/l10n/locales/en/daemon.json:52, 83`): "the helper stopped; the line waits for Resume Line". They do not name the job, say the whole line is stopped, nor list what Resume Line will start next. The daemon log writes `line_held jobs: 1` with no job id (`daemon-2026-12-20.jsonl`, 13:35:35 and 00:08:07).

**Missing line:** `5:35 PM  The line is stopped: the helper restarted at 1:35 PM while "Download Index-Translate-9B" was running, so that job is paused (reason: helper closed). Nothing else will start until you press Resume Line. Resume Line will continue that job first, then the 3 other waiting jobs (contacts translate, saropa_translate translate, speed test).`

### 6. "queued (ram)" for hours, no free-RAM number versus threshold

Code: threshold `free_ram_bytes = 8 * GB` (`daemon/admission.py:60`), checked at start and at every batch boundary (`should_yield`, `service.py:577-596`). The numbers are recorded only in the run log's last line (`ended: queued (ram) {'free': 7986982912, 'need': 8000000000}`, `service.py:647-648`) and in the daemon jsonl as raw bytes. The status job row has `reason: ram` and no params, no text (`status.json` job `j-b620...`); the daemon block text is the fixed catalog string `not enough free memory` (`daemon.json:56`). The threshold flaps: 12-20 values (free vs 8.0 GB need): 14:35 7.80 GB, 15:56 7.95, 16:28 7.98, 16:59 7.92, 17:30 7.99 GB (13 MB short on the last). The job started and ran about 26 minutes each time, yet the row said `queued` all along; progress after five cycles is `done 4, failed 408, parked 408, of 172,565`, `eta: null`, `pace: null`. "Failed" counts parks. Nothing tells the owner the job runs in short bursts, or that each burst ends the moment free RAM dips below 8 GB.

**Missing lines (status row, Activity, run log, once per wait and then every 5 min):**
`Waiting for memory: 7.4 GB free, this job needs 8.0 GB (checked 5:35 PM). It starts by itself when 8.0 GB are free. Largest users: <top three>. This job has run 5 times today, 26 min each, and gave way each time at 7.8 to 8.0 GB free.`
Plus a start line in the run log: `Started because 8.1 GB are free (needs 8.0 GB); will give way below 8.0 GB.`

### 7. Benchmark failures are counts without per-string reason; report only at the end

Code: `bench/runner.py:329-334` `_progress` prints `<N> of <M> (P%), elapsed, <cand> <phase> <locale> <row>, K failed`. The error text goes to `results.jsonl` only (`runner.py:592-599`, `error: "<Type>: <msg>"`); the timing path counts errors and writes nothing per request (`runner.py:611-632`). Hard validator findings (`runner.py:531-546`) are stored as `hard` count, never printed. The report is built at the end (`bench/report.py`; `rescore.py`). There is no timestamp on any `[bench]` line (stdout).

**Missing lines, at the failure:**
`5:50 PM  [bench] FAILED A de row 0412: the model did not answer in 60 s (timeout, 2 in a row; the run stops at 5). Details: <run folder>\results.jsonl line 912.` / `[bench] REJECTED B ja row 0033: answer lost placeholder {count} (check: placeholder_parity).` and every 50 requests a tally by reason: `Failures so far: 3 timeout, 1 empty answer; rejected by checks: 12 (7 placeholder, 5 length).`

### 8. Make-default refusal, install checks and bench logged in different folders

Where each went on 12-20:

| Item | Where | Evidence |
|---|---|---|
| make-default refusal (llama.cpp tag) | **stderr only**; no `eventlog` entry; the success path does write `engines.make_default` (`hub/cli/engines.py:795`), the three refusal branches (`engines.py:771-775, 783-786, 788-790`) do not | wrapper result line 118 is the only copy |
| install checks (model checks) | `<hub>\reports\20261220\20261220_142241_model_checks_<model>.log` | hub data folder (F:) |
| bench results | the `--out` folder (`d:\tmp\saropa_round1_bench\...`); bench gates allow `reports\`, temp or outside any repo (`commands/cmd_bench_run.py:419`) | owner's wrapper chose d:\tmp |
| bench stdout | the helper's job log if queued, else the terminal | `cmd_bench_run.py` prints |
| repo `reports\` | the tool checkout's own `reports\` (vibrancy files, `test_passes.json`) | `docs/UI_STYLE_GUIDE.md:61` names project reports, hub reports, tool reports |
| request log, engine events, errors.log | `<hub>\reports\...` | `ollama.py:376`, `eventlog.py`, `crash.py:77` |
| old hub folder | `%LOCALAPPDATA%\saropa-translate\...` (still holds logs, daemon files) | directory listing |
| llama-server and llama.cpp install | `%LOCALAPPDATA%\saropa-translate\logs\` | `backend.py:53`, `install_log.py:25` |
| daemon jsonl, setup fixes | `<hub>\logs\` (not dated-folder `.log`) | `daemon/logs.py:21`, `fixes.py:57` |

The Logs tab (`extension/src/screens/tabs/logs.ts`, `log_layout.find_logs` `log_layout.py:374`) lists only `*.log` in dated folders of the project, hub and tool `reports\`; none of the `.jsonl`, `errors.log`, llama-server, bench folder or d:\tmp files.

**Missing lines:**
- On refusal (stderr and the log): `Not changed: qwen4-35b-a3b runs on llama.cpp, and "make-default" only sets an Ollama model. To use it, choose it on Setup > Engine. Default is still qwen3.5:9b. Recorded in <hub>\logs\runs\<run>\run.log.`
- Every command's last line: `Log: <hub>\logs\runs\20261220_142122_bench_small\run.log (everything about this run, including the bench results folder).`

---

## C. Cross-cutting gaps

| Gap | Evidence | Effect |
|---|---|---|
| No single run id from CLI to helper to bench | job id (`j-...`) exists only in the daemon; backup run id (`run=` in progress) and bench folder name are separate; request log, install-check log and engine events carry none; `hub/cli/_common.py:202` progress has `run` only for translate backups | Cannot follow one action across the terminal, the helper job, the Ollama requests and the bench folder. |
| Timestamps inconsistent | `HH:MM:SS` 24 h in run logs (`log_layout.py:200`, no date inside the file), ISO local in engine events/daemon, ISO UTC in `setup_fixes.jsonl`, none on `[bench]` lines and install-check lines; UI guide asks 12-hour (`UI_STYLE_GUIDE.md:90`) | Lines from two logs cannot be merged by eye; a log cut off by midnight loses the date. |
| No "what is happening now" per stage | daemon block `current` is null during idle/wait; `status.json` rewritten per tick only; run log shows nothing for tens of minutes (17:07:10 to 17:30:49) | Owner guesses whether it is loading, translating, retrying or stuck. |
| No heartbeat with reason for any wait | bench logs one line on reason change (`admission.py:60-66`); the wrapper script invented "still running, silent for N min"; helper waits only change a status code | A 16-minute wait looks like a hang. |
| No log index / Open Logs entry | Logs tab lists 50 newest `.log` only; no entry for `.jsonl`, errors.log, llama-server, bench folders; `daemon status` prints a file path-less document | Owner cannot find logs (incident 8). `UI_STYLE_GUIDE.md:61-65` promises "Check > Logs lists them". |
| Verbosity | one setting: `daemon.logs.level` for the daemon jsonl (`daemon/settings.py:35,43`); nothing for run logs, CLI, bench or extension | No way to turn up detail for one run or turn it down. |
| Retention | daemon jsonl 30 days; `errors.log` size rotation; reports unbounded (3.2 GB hub reports) (`OWNER_REQUIREMENTS.md:28` R20 lists retention as open) | Disk growth; no statement of how long a log stays. |
| Reasons are codes, numbers are raw | `reason: ram` without numbers in the job row; `reason_params` raw bytes in jsonl; `stalled` for every park (`hub/translate/jobs.py:351`) | Owner must open code to read a log. |
| Refusal wording conflates causes | `cli_queue.py:264` (incident 2) | A running helper is reported as not running. |
| Two hub data folders, two helper pids | listings above; helper log pid 26112 vs `daemon.lock` 33256 | "Which helper, which folder" is a guess. |

---

## D. Proposed design

### D1. Rules

1. **One event schema** (`event.v1`), written as one JSON object per line: `ts` (ISO local with offset), `run_id`, `stage` (`setup`, `pull`, `load`, `request`, `prepare`, `validate`, `repair`, `check`, `queue`, `wait`, `bench`, `ui`), `state` (`start`, `progress`, `wait`, `refuse`, `retry`, `ok`, `fail`, `end`), `model`, `locale`, `key`, `reason` (code), `text` (plain words, ready for a person, from the l10n catalog), `numbers` (object with units: `free_bytes`, `need_bytes`, `waited_s`, `limit_s`, `attempt`, `tokens`, `model_ms`), `job_id`, `pid`, `parent` (run_id of what started this).
2. **One human log and one machine log per run**, in one discoverable folder: `<hub>\logs\runs\<YYYYMMDD>\<YYYYMMDD_HHMMSS>_<what>\run.log` (human, 12-hour clock with date in the header) and `events.jsonl` (machine). The folder also takes the run's own outputs (bench results folder or a link to it). The existing project `reports\` copy stays where the style guide puts it (`UI_STYLE_GUIDE.md:61`) as the human log; the machine log always goes in the hub folder.
3. **A run id spans everything**: created by the first process (CLI, extension click, schedule); passed to the helper in the job record, to the child by environment variable `SAROPA_RUN_ID`, to bench as the folder name, and stamped on every Ollama request line.
4. **A "Now" line per stage**: one string, replaced in place, shown on the status bar tooltip, Activity row and `daemon status`: `Now: loading Hy-MT3-7B (4.2 of 5.5 GB, 8 s)`.
5. **Every wait emits who, why and limit**, once at the start and every 60 s: `Waiting for <what>: <who holds it>, <number versus threshold>, <since>, <limit or "no limit">, <what ends it>, <what the person can do>`.
6. **Every refusal says what to do** and is written to the run log and the engine events, not only stderr.
7. **Verbosity**: `quiet` (outcomes), `normal` (stage changes, waits, per-string result with model and reason), `detail` (prompts' size, mode, each attempt). Setting in Project Settings and PC Settings; the machine log always records `detail`.
8. **Retention**: keep run folders N days (owner sets; see E), delete oldest first, never a log whose job is still running.

### D2. Smallest first slice (removes the most guessing)

"Say why it waits, say who holds it, and tell the truth about the helper":
1. GPU holder record: `GpuLock.acquire/release` (`daemon/locks.py`) and `GpuMutex` (`bench/gpu.py`) write and remove `<hub>\daemon\gpu_holder.json` (`pid`, process start time, `who`, `job_id`, `since`). Both wait loops read it. (incident 1)
2. Wait lines with a 60-second heartbeat in `bench/admission.py` (`wait_until_clear`) and the helper's wait blocks (`daemon/waits.py`), each with numbers, limit and what ends it (incidents 1, 6).
3. Make `status.json` live: rewrite every 30 s during a run, add `now` and `live`; `daemon status` asks the live API first and prints file age (incident 3). One-line header: what is happening now.
4. Job rows and the run log carry reason text with numbers (`ram`, `gpu_lock`, `busy_process` with process name and whose), and `line_held` names the job and what Resume Line starts (incidents 5, 6).
5. Split the CLI refusal wording into four causes and log the request outcome in the helper (incident 2).
6. Log index: add the `.jsonl`, `errors.log`, llama-server and bench-run folders to the Logs tab and print `Log: <path>` as the last line of every command (incident 8).

Slice 2 (next): per-string line with model, attempts, ladder step, findings names (`jobs.py:351`, `service.py:612`); bench per-failure line (incident 7); pull phase lines (incident 4); `event.v1` and `run_id`; verbosity and retention.

### D3. Existing modules to extend (nothing new in the `scripts/` root)

| Module | Extension |
|---|---|
| `scripts/.shared/log_layout.py` | `RunLog.event()` writing the human line and the jsonl line; `run_id` in the header; 12-hour display option; `runs\` folder helper; add `.jsonl` to `find_logs`. |
| `scripts/.shared/daemon/logs.py`, `daemon/status.py` | `event.v1` fields; `now`, `live`; reason text with numbers. |
| `scripts/.shared/daemon/locks.py`, `bench/gpu.py` | holder record, `ReleaseMutex` result check, `try/finally` right after `acquire` in `service.py:511` and `696`. |
| `scripts/.shared/daemon/service.py`, `daemon/waits.py`, `daemon/worker.py` | heartbeat, per-batch lines, wait descriptors, 30 s status write. |
| `scripts/.shared/bench/admission.py`, `bench/runner.py`, `bench/report.py` | heartbeat, per-failure line, running tally by reason. |
| `scripts/.shared/daemon/cli_queue.py`, `commands/cmd_daemon.py` | four-cause refusal, live status, final `Log:` line. |
| `scripts/.shared/hub/engines/actions.py`, `hub/cli/engines.py`, `hub/engines/install_checks.py`, `hub/engines/eventlog.py` | pull phases with `text`, speed and remaining time, event `text` on step events, refusal events in `eventlog`. |
| `scripts/.shared/hub/translate/jobs.py`, `hub/translate/ladder.py` | one result line with model, attempts, step, repairs, findings (ladder code belongs to another change in progress: read-only here). |
| `scripts/.shared/hub/cli/_common.py` | `err()` and progress add `run_id`. |
| `scripts/.shared/hub/l10n/locales/en/daemon.json`, `bench.json`, `engines.json` | the new sentences (translation-ready, per project rule). |
| `extension/src/logFile.ts`, `screens/tabs/logs.ts`, `statusBar.ts`, `extension.ts` | index of every log type, Open Logs entry, "Now" line, run id on diagnostics (twin of `log_layout.py`; the test `logLayout.test.ts` holds the two equal). |

---

## Rules checked (`docs/UI_STYLE_GUIDE.md`, `docs/OWNER_REQUIREMENTS.md`)

| Rule | Cite | Status |
|---|---|---|
| Logs go to `reports\YYYYMMDD\YYYYMMDD_HHMMSS_<what>.log`, opened at start, written live; screen shows the summary and Open Log; **Check > Logs lists them**; one Output channel | `UI_STYLE_GUIDE.md:61-65` | **Conflict in practice**: Logs lists only `.log` in dated folders; jsonl, errors.log, llama-server and bench folders are not listed. |
| Errors say what failed, why, what to do; every file, folder and log named is clickable | `UI_STYLE_GUIDE.md:366-372` | Run-log and CLI text are not clickable files; `cli_queue.py:264` gives a wrong cause. Proposed lines keep paths so VS Code's terminal and `pathLinks.ts` can link them. |
| Failure shown in the clicked card plus a toast; also written to the Output channel and the error log | `UI_STYLE_GUIDE.md:405-406` | Holds for the extension; helper-side and CLI failures are not written to the Output channel (**unverified** for every path). |
| Nothing moves by itself; only a log box scrolls itself | `UI_STYLE_GUIDE.md:373-385` | The "Now" line must update text in place, not insert or switch screens. |
| Clock times on the 12-hour clock | `UI_STYLE_GUIDE.md:90`; global `CLAUDE.md` "Times: 12-hour clock" | **Conflict**: log files use 24-hour `HH:MM:SS` and ISO; question E4. |
| R20 "good logging is essential"; log location, format, retention open | `OWNER_REQUIREMENTS.md:28` | Open items this audit proposes answers for. |
| R35 running translation shows speed and expected end | `OWNER_REQUIREMENTS.md:43` | `eta` and `pace` are null on a yielding job (`status.json`). |
| Every warning has its fix in the same card | `CLAUDE.md` UI warnings; `UI_STYLE_GUIDE.md` 7.11 | Reason texts such as "the PC is in use" have no fix beside them (the same rule applies to the new wait lines: each names what to do). |

---

## E. Questions only the owner can answer (recommended answer first)

1. **One folder for every log of a run?** Recommended: yes, `<hub>\logs\runs\<day>\<stamp>_<what>\` with `run.log` and `events.jsonl`, and the project `reports\` keeps a copy of the human log. Alternative: leave locations, add an index only.
2. **Which hub data folder is current?** Recommended: `F:\Ollama\saropa-translate-data`; show it on PC Settings and stop writing into `%LOCALAPPDATA%\saropa-translate`.
3. **Retention.** Recommended: keep 30 days of run folders (daemon jsonl already 30), keep failed runs 90 days; hub `reports\` is 3.2 GB now. Deletion is irreversible, so confirm before the first prune.
4. **Time display in log files.** Recommended: human log in the 12-hour clock with the date in the header, machine log in ISO local with offset (you asked for 12-hour times; the style guide line 90 matches).
5. **Default verbosity.** Recommended: `normal`; per-run switch to `detail`; machine log always `detail`.
6. **Record prompts and model answers in the machine log?** Recommended: sizes and mode always; full text only at `detail` and only for held or failed strings (privacy and size).
7. **Wait heartbeat interval.** Recommended: 60 seconds; every wait also states its limit.
8. **Rename the per-string label `stalled` for ladder parks to `held back (<reason>)`.** Recommended: yes; `stalled` is kept only for a real no-token stall.
9. **Helper status file cadence.** Recommended: every 30 seconds while a job runs, and `daemon status` reads the live helper first.
10. **RAM threshold flapping** (13 MB under 8.0 GB ends a 26-minute run). Recommended: log it as is in slice 1; add a margin or a hold-off period as a separate, owner-approved change.
