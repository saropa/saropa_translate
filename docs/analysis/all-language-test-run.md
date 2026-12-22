# All-language test run: saropa_translate, 20 strings per language

Status: preparation only. Nothing was run, loaded or started. Facts below come from code and read-only reads of the hub data folder (`C:\Users\craig\AppData\Local\saropa-translate`). Hub data snapshots are dated 2026-12-16 (newest `engine_events.log`, `daemon\status.json`, `profile.json`); RAM and VRAM figures are live reads from 2026-12-22.

## 1. Command (daemon job path)

`translate.py run <project> ...` is routed into the helper's job line automatically (`scripts/.shared/daemon/cli_queue.py`, `queue_kind`: `run` -> kind `translate`) when the shell carries the go-ahead and no agent variable. If no helper is running (none is now: nothing listens on the port in `daemon\session.json`), the command starts it headless. Each job is one child `translate.py run` with the go-ahead for that job alone.

`--limit N` caps the plan's TOTAL texts across all languages (`runner.plan_run`, line 409), so one run with `--limit 180` would fill the first language(s) only. 20 per language therefore needs one job per language (`--locale X --limit 20`). 9 jobs queue in the helper's single line and run one after another.

Sample source: resource `extension` (`extension/l10n/bundle.l10n.json`, 2,189 English keys, the hub's own extension strings). `--resource extension` keeps every other resource and every other project out. `--level missing` keeps failed/outdated texts out. `after_run` is off: no `after_run` settings exist for saropa_translate (only `contacts.json` has project settings), and `after_run` is its own job kind, not part of `run`.

Optional count first (no model, nothing written, shows what each job would send; the plan lists the model per language):

```powershell
& 'D:\Tools\Python\Python314\python.exe' 'd:\src\saropa_translate\scripts\translate.py' run saropa_translate --resource extension --level missing --limit 20 --dry-run
```

Ready-to-run block (owner says "run it"; PowerShell, go-ahead lives in this one session only and is removed at the end):

```powershell
$py = 'D:\Tools\Python\Python314\python.exe'
$tr = 'd:\src\saropa_translate\scripts\translate.py'
Set-Location 'd:\src\saropa_translate'
try {
  $env:SAROPA_TRANSLATE_OWNER_GO = 'run-it'
  foreach ($l in 'fr','ar','zh-CN','bn','el','bg','nl','de','hi') {
    & $py $tr run saropa_translate --locale $l --resource extension --level missing --limit 20 --detach
  }
} finally {
  Remove-Item Env:\SAROPA_TRANSLATE_OWNER_GO -ErrorAction SilentlyContinue
}
```

`--detach` queues the job and returns at once, printing `job j-...` and its position. Drop `--detach` to follow one language's log in the terminal (the loop then waits for each job to end).

Run now (skips idle wait, busy-process wait and window; every other rule still applies). In a plain terminal, per job id printed above:

```powershell
& 'D:\Tools\Python\Python314\python.exe' 'd:\src\saropa_translate\scripts\translate.py' daemon jobs run-now j-XXXXXXXX
```

Or press Run now on the job in the extension's Activity screen.

Run the block from a plain terminal, not one opened by Claude Code: any of `CLAUDECODE`, `AI_AGENT`, `CLAUDE_PID`, `CLAUDE_EFFORT`, `CLAUDE_AGENT_SDK_VERSION`, `CLAUDE_CODE_*` (except `CLAUDE_CODE_TMPDIR`) makes the gate refuse (`i18n/target_paths.py`, `AGENT_ENV_NAMES`).

## 2. Go-ahead

- Variable: `SAROPA_TRANSLATE_OWNER_GO=run-it`, read at submission (`cli_queue.go_ahead`). Without it the command refuses in its own words and queues nothing.
- Set per process with `$env:...` inside `try/finally` (above). Not persisted: no `setx`, no profile edit.
- The helper is started with the variable stripped; its child gets it for that job only (`runner.job_env`).
- The project is registered and approved for changes (`registry.yaml`: `saropa_translate`, `migration_approved: true`), so `hub.write.approval` passes.

## 3. Preflight

Languages and config: the project's own `.saropa/translate/config.yaml` wins over the hub copy (`schema.load`). It lists 9 languages: fr, ar, zh-CN, bn, el, bg, nl, de, hi. The older hub-side copy (`project_configs\saropa_translate.json`) lists only fr, ar, bn and is ignored while the project file exists.

Engine and model per language:
- No `engine.model` setting (`settings\shared.json` has only llama.cpp folder/quant), so `model_for` falls to the model table: `models\selection.json`, one global choice `qwen3.5:9b` (Q4_K_M), no per-language choices. All 9 languages use `qwen3.5:9b` through Ollama.
- Model present: manifest `F:\Ollama\manifests\registry.ollama.ai\library\qwen3.5\9b` exists. Ollama 0.40.22 is installed; the Ollama server process is up but idle (49 MB).
- No `step_down` list is set, so a refused load has no smaller fallback model.
- Measured footprint (`engines\loaded_sizes.json`): 5,537,131,396 bytes at ctx 2048, 5,571,734,404 at ctx 3072.
- Languages with no file yet: zh-CN, nl, de have no `bundle.l10n.<tag>.json`. A translation run creates a missing locale file with the first value that passes the checks (`commit.py`, `create_missing`). Whether the planner lists rows for an absent file was not verified without a dry run.

Capacity now (live read, 2026-12-22):
- VRAM: RTX 3070, 8,192 MiB total, 6,598 MiB free, 1,421 MiB in use by other processes. Need = 5.57 GB model + 0.5 GiB margin = about 6.1 GB (5.8 GiB), below 6,598 MiB free: fits by about 0.8 GiB if nothing else claims the card.
- RAM: 2.36 GB free of 29 GB visible. Below the 8 GB start gate and below the 5 GB running floor. The job would wait with a memory reason until free RAM reaches 8 GB.
- No `engine_events.log` entry exists after 2026-12-16; its last lines are `engines.status` (default `qwen3.5:9b`, Ollama running, state current). Nothing in it reports a failed load.

Admission gates that can hold a queued (non-Run-now) job (`daemon/admission.py`, defaults, no daemon settings file exists):
- PC in use: user must be idle 300 s to start; the wait is capped at 300 s.
- Busy process (build, test, publish): holds up to 300 s.
- Window: default `idle`/overnight window 23:30-06:30.
- GPU: utilization under 15% for 120 s; one other process may hold at most 1 GiB on the card (1,421 MiB is in use now; per-process split not read).
- RAM: 8 GB free to start; a running job pauses below 5 GB.
- CPU: other processes under 40% averaged over 300 s; daily cap 4 GPU-hours; AC power required.
- Run now skips idle, busy-process, window and back-off; GPU, VRAM, RAM and the rest still apply.

Blocker today: free RAM (2.36 GB vs 8 GB). Run now does not skip it.

## 4. Sample, order and results

- Sample: first 20 `missing` texts per language from resource `extension`, in the planner's row order; 9 languages x 20 = at most 180 texts. English words in the sample were not counted (needs the planner).
- Translation memory reuse can fill some texts without a model call; the count was not verified.
- Pipeline: ladder (mode/prompt, retry with named defect, alternate mode, split, park), then C2 validation and the English-copy rule. Each `ok` value is written by `commit_value` into `extension/l10n/bundle.l10n.<tag>.json` (tag `zh-cn` for zh-CN) after a backup. Each failure is held in the project's holding database and parked, and shows in Review/Problems.
- Undo: `translate.py restore saropa_translate --run <run id> --apply`, or the screens' Undo This Run. The run id is on the progress lines and in the log.
- Commit: none. "Commit after review" has no setting for this project (default off); a person commits from Finish.
- Logs: the helper's job log (path in the job row) and `engine_events.log` under `reports\<YYYYMMDD>\`.

## 5. Progress display

- The terminal follows the job's log as the child writes it. The structured figures (done of total, percent, elapsed, expected end, words per minute) come from the helper job's `progress` field (`daemon/queue.py` `pace`; child progress lines carry `done`, `total`, `words`) and are drawn by the extension's Activity/Translate screens (`extension/src/screens/runService.ts`). Watch the 9 jobs there.
- 12-hour clock rendering on those screens: unverified.
- The helper's pace is texts per minute (`pace.per_minute`); words per minute is computed by the screen from `words` over working time.
