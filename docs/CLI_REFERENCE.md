# CLI reference

`scripts/translate.py` is the one entry script of the hub; this page is its reference: the command surface, the machine output every command shares, the helper controls (`daemon jobs|logs|proposals`), which extension functions have a command, what remote operation is and is not, and how to test all of it without a model. Per-command JSON shapes of the Engines page follow in "Engines commands" below. Status of statements: read from code or run on 2026-12-22 unless marked **unverified**.

Companion sources: `scripts/README.md` (one row per command), `docs/analysis/cli-and-remote-coverage.md` (the survey behind this page), `scripts/.shared/hub/envelope.py` (envelope and exit codes), `scripts/.shared/daemon/cli_control.py` (helper controls), `docs/contracts/` (pinned JSON shapes).

## Contents

- Command surface
- Global `--json` and the `saropa-cli.v1` envelope
- Exit codes
- `daemon jobs`, `daemon logs`, `daemon proposals`
- Extension commands and their CLI equivalents
- Remote operation
- `try`: a few texts in every language
- Benchmark commands
- Engines commands (the rest of this page)
- Testing it

## Command surface

`translate.py COMMAND [args]` (`translate.py --help` lists every command by group; `translate.py COMMAND --help` lists its flags). With no command on an interactive console a numbered menu opens. Command groups printed by `--help`: Checks, Engines and models, Benchmarks, Keys and setup, Projects and audits, Translation and writes, Hub settings and daemon. The table of commands is `COMMANDS` in `scripts/translate.py`; commands in `scripts/.shared/hub/cli/` are auto-discovered, so a new module appears without a table edit.

- `--settings-dir DIR` (on `daemon`, and passed through the dispatcher to the others) points the command at another hub folder; an empty folder behaves as a PC with no helper.
- Job-kind commands typed in a terminal (`run`, `try`, `redo run`, `bench_*`, `engines pull|remove|trial`, `llamacpp download|install`, `semantic_check`) are handed to the running helper's line and followed there; `--no-queue` and `--detach` change that; `SAROPA_TRANSLATE_NO_QUEUE=1` runs in-process (the tests set it).
- Model-run commands need the owner go-ahead (`SAROPA_TRANSLATE_OWNER_GO=run-it` in that one process) and refuse in agent sessions. This page never sets it.
- Prompts remain in `keys set` (hidden prompt), `setup fix` (typed yes), `projects approve` (`--yes` exists), `settings set` (`--yes` exists) and `daemon serve` (blocks until Ctrl+C).

## Global `--json` and the `saropa-cli.v1` envelope

Every hub subcommand and every `daemon` command takes `--json`: exactly one JSON document on stdout, all text for people on stderr. Exceptions: `lookup` and `mcp` take no `--json` because their stdout is a protocol stream (passing it is a usage error: the usage envelope, exit 2). Not covered by the switch: the `translate.py` rows that run i18n, benchmark and keys scripts outside the hub parser (`bench_speed` and `bench_report` have their own `--json`; others **unverified**). The guard is `scripts/.shared/hub/tests/test_cli_json.py`, which walks the real parser trees.

```jsonc
{
  "schema": "saropa-cli.v1",
  "ok": true,                      // false on any nonzero exit (but see `daemon serve` below)
  "command": "daemon jobs list",   // the command words; a rejected command line names only the group ("daemon")
  "exit_code": 0,                  // same value the process exits with (same exception)
  "data": { /* command result; null on failure (a failed command may still carry partial data) */ },
  "error": null                    // on failure: {"what", "why", "fix", "paths": [absolute paths]}
}
```

Rules:

- A command that had its own `--json` shape before the envelope keeps it (the extension parses those; `daemon status --json` is a pinned contract). A legacy shape may gain `ok` and `command`, never lose or rename a field.
- `--format` commands accept `--json` as `--format json`. The remaining commands run wrapped: their stdout text moves to stderr and `data` carries what they reported through `envelope.add_data`.
- The daemon group also copies its result fields to the top level of the document (`jobs` beside `data.jobs`) and writes the fix sentence twice on failure (`error.fix` and the older `error.todo`).
- Wrapped commands (including `daemon serve|open|signals|stop`) and the usage envelope also guard file descriptor 1: output of child processes, raw writes and text left in Python's buffer go to stderr, under `translate.py`'s run log too (the log keeps a copy of the document).
- Reader of stdout gone (`... --json | head -0`), for those same guarded documents: no traceback; a command that succeeded exits 1, one that failed keeps its code. No stdout at all (closed or absent at start): the command runs, nothing is written, the exit code is the command's result.
- Commands that print their own JSON (legacy shapes, `--format json`, `daemon status`, `daemon jobs|logs|proposals`) are not covered by the two rules above.
- `daemon serve --json` prints its one document as soon as the helper is up, while it keeps running: `"ok": true, "exit_code": 0, "data": {"status": "started", "pid": ..., "port": ...}`. No second document follows; the process exit code is the final result and a later failure is explained on stderr. A serve that never starts (another helper holds the lock) prints the ordinary failure envelope (exit 3).
- A bad command line with `--json` still yields one envelope (exit 2, `why` = argparse's `error:` line). `--help` exits 0 as before.
- Ctrl+C under `--json` gives exit 130.

## Exit codes

One table for every command (`hub/envelope.py`, `EXIT_CODES`):

| Code | Name | Meaning |
|---|---|---|
| 0 | `EXIT_OK` | done |
| 1 | `EXIT_FAILED` | the command ran and refused or hit an error, or succeeded but its document could not be written (reader gone) |
| 2 | `EXIT_USAGE` | the command line was wrong (argparse exits 2 too) |
| 3 | `EXIT_ALREADY_RUNNING` | `daemon serve` found another helper holding the lock |
| 4 | `EXIT_NOT_RUNNING` | no background helper answers (not running, too slow, replaced meanwhile, session file unreadable) |
| 5 | `EXIT_NOT_FOUND` | the job, proposal, log or project asked for does not exist |
| 6 | `EXIT_NEEDS_YES` | an irreversible action was asked without `--yes`; nothing changed |
| 7 | `EXIT_NO_GO_AHEAD` | the owner's go-ahead is missing for this run; nothing changed |
| 130 | `EXIT_STOPPED` | stopped by the person (Ctrl+C) |

Older commands in `hub/cli/` return their own `OK`/`FAILED`/`USAGE` values (0/1/2). Engines actions: 0 done, 1 ran and failed, 2 usage, refusal or no go-ahead (see "Engines commands"); under `--json` the envelope's code is the one the process returns.

## `daemon jobs`, `daemon logs`, `daemon proposals`

Code: `scripts/.shared/daemon/cli_control.py`. These talk to the running helper through `HelperClient` (the port and token in `<hub folder>/daemon/session.json`, loopback only). They never start a helper and never queue a translation; with no helper they exit 4 and name `session.json` (or the journal, when the helper was slow or replaced) in `error.paths`.

| Command | Does | Needs |
|---|---|---|
| `daemon jobs list [--state S]` | the job rows of the helper's status | helper |
| `daemon jobs show JOB_ID` | one row; exit 5 if absent | helper |
| `daemon jobs pause JOB_ID [--after-language]` | `jobs.pause` | helper |
| `daemon jobs resume JOB_ID` | `jobs.resume` | helper |
| `daemon jobs kill JOB_ID` | `jobs.kill` (force stop; resumable) | helper |
| `daemon jobs set-priority JOB_ID N` | `jobs.priority` | helper |
| `daemon jobs run-now JOB_ID` | `jobs.run_now` | helper |
| `daemon jobs reorder JOB_ID POSITION` | `jobs.reorder` | helper |
| `daemon jobs resume-line` | `jobs.resume_line` | helper |
| `daemon jobs cancel JOB_ID --yes` | `jobs.cancel` (final) | helper, `--yes` |
| `daemon jobs cancel-stuck JOB_ID --yes` | `jobs.cancel_stuck` (final) | helper, `--yes` |
| `daemon jobs cancel-idle --yes` | `jobs.cancel_idle` (final) | helper, `--yes` |
| `daemon logs list` | every log the hub knows: folders and rows (`path`, `name`, `what`, `project`, `at`, `size`, `outcome`, `code`, `cause`, `id`) | none (reads files) |
| `daemon logs helper [--lines N] [--follow]` | the newest `daemon-*.jsonl` record of the helper | none |
| `daemon logs show JOB_ID [--lines N] [--follow]` | a job's log; its path comes from the helper | helper |
| `daemon proposals list` | what agents proposed | helper |
| `daemon proposals accept REQUEST_ID` | `proposals.approve`; carries the proposal out | helper, the owner go-ahead in that shell (exit 7 otherwise) |
| `daemon proposals reject REQUEST_ID --yes` | `proposals.reject` (final) | helper, `--yes` |

Details: `--lines` defaults to 200 and reads only the last megabyte of a log; `--follow` is text only (a JSON document is one answer, so `--json` never streams); an irreversible action without `--yes` is refused before anything is sent (exit 6); a refusal by the helper maps `not_found` to 5, `invalid` to 2, anything else to 1.

Worked example (`daemon jobs list --json`, helper running; output shortened, rows hold more fields):

```jsonc
{
  "schema": "saropa-cli.v1", "ok": true, "command": "daemon jobs list", "exit_code": 0,
  "data": {"jobs": [{"job_id": "j-4b76ea95523a4f61beda49f1c2db26f8", "project": "contacts", "locales": ["ar", "bg", ...],
                     "state": "...", "kind": "...", "done": 0, "total": 0, "priority": 0, "log": "path|null", ...}]},
  "error": null,
  "jobs": [ /* same rows again: the daemon group copies data fields to the top level */ ]
}
```

Row fields seen on 2026-12-22: `agent`, `cause`, `cause_code`, `chain`, `consent`, `done`, `eta`, `failed`, `fixed`, `job_id`, `kind`, `label`, `locales`, `log`, `parked`, `position`, `priority`, `progress`, `project`, `reason`, `reason_text`, `registered`, `result`, `retries`, `retry_at`, `run_now`, `skipped`, `started_at`, `state`, `total`, `updated_at`, `window`.

Worked example (no helper, exit 4):

```jsonc
{"schema": "saropa-cli.v1", "ok": false, "command": "daemon jobs list", "exit_code": 4, "data": null,
 "error": {"what": "The command could not reach the background helper.",
           "why": "No background helper is running.",
           "fix": "Start it with 'translate.py daemon serve', then run this command again. The session file below is written when it runs.",
           "paths": ["D:\\...\\daemon\\session.json"],
           "todo": "(same sentence as fix)"}}
```

## Extension commands and their CLI equivalents

Source: `docs/analysis/cli-and-remote-coverage.md` section 3 (read from names and `inventory.ts`; per-handler bodies **unverified**). Of 43 extension commands: 21 have an equal CLI command, 9 were daemon-HTTP only before `daemon jobs|logs|proposals` (now covered by them), 13 are VS Code only by nature.

| Extension command | CLI equivalent |
|---|---|
| `openDashboard`, `openInBrowser` | `daemon open` |
| `openFindings`, `openFinding` | `findings list` |
| `refresh`, `refreshScreen`, `refreshSetup/Pc/Audit/Run` | the read command of each check kind (`status`, `doctor`, `setup check`, `pc_profile`, ...) |
| `checkSetup`, `fixSetupItem` | `setup check`, `setup fix` (typed yes) |
| `translateNow`, `prepareRun` | `run`, `run --preview` (owner go-ahead); `--limit N` caps the whole run, `--per-language N` caps each language (not both) |
| Compare Models with this project's texts | `run <project> --preview --model TAG` with `--limit 20 --locale X`, or `--per-language 5` for all languages (owner go-ahead) |
| Add Results to Models, and its Undo (Models screen) | `models quality-import <quality.v1.json> <rating.v1.json> [--dry-run] [--added FILE] --json` (one import: all files or none), then `models quality-undo FILE --json` |
| Try {count} Texts (Translate and Models screens) | `try <project> --per-language 5` (owner go-ahead) |
| `stopRun` | `daemon jobs cancel JOB_ID --yes` / `kill` |
| `pauseRun`, `pauseRunAfterLanguage`, `keepRunGoing`, `resumeRun` | `daemon jobs pause [--after-language]` / `resume` |
| `reviewProposals` | `daemon proposals list` / `accept` / `reject --yes` |
| `restartHelper` | `daemon stop` + `daemon serve` |
| `chooseRepoFolder`, `openProject` | `projects set-active` covers the registry; the workspace itself has none |
| none by nature (VS Code UI): `statusMenu`, `showRunning`, `openPage`, `openScreen`, `*Options`, `turnAlertsOn`, `snoozeToasts`, `getStarted`, and the open-file/folder/clipboard commands (`openToolLogs`, `openLogs`, `copy*Path`, `openDataFolder`, `openReport`, `openLastLog`, ...), `saveDiagnostics` (it reads the window's own memory) | log reading: `daemon logs list|show|helper` |

Daemon action kinds: all 10 job controls and the 3 proposal actions have a command (above); `jobs.queue` and `jobs.queue_job` are covered by any job-kind command typed in a terminal. `jobs.queue_idle` has no command. The MCP tools `explain_check`, `read_catalog_entry`, `agent_request_status`, `get_view`, `jobs_status` have no CLI equivalent.

## Remote operation

Read from code (`daemon/server.py`, `daemon/cli_queue.py`); no network test exists.

- Loopback only: the helper binds `127.0.0.1`; `LiveServer` has no host option and closes the socket if the address is not loopback. `daemon serve --port N` (0 picks a free port; `--no-browser` for headless).
- Host header check: a request whose `Host` is not `127.0.0.1:<port>` or `localhost:<port>` gets HTTP 421 (DNS-rebinding defense).
- Auth: a per-session token (`secrets.token_urlsafe(32)`), header `X-Saropa-Session`, constant-time compare; a browser gets a cookie from a one-time `/open?code=` link. Port and token are in `<hub folder>/daemon/session.json`; the extension and the CLI read that file. No users, no persistent token; restart rotates it.
- Writes: `POST /api/action` accepts JSON only (415 otherwise); consent is recorded per job (`click`, `terminal`, `schedule`, `agent`).
- No TLS.
- Routes: `GET /api/status`, `GET /api/view/<name>`, `GET /api/strings`, `POST /api/action`, `POST /api/open_code`, the static dashboard and `/open?code=`.
- MCP: stdio only, no port; gated by the `agents.access` setting.
- Headless over SSH: every CLI command is non-GUI, so `ssh HOST python translate.py daemon jobs list --json` and `ssh HOST python translate.py mcp` follow from the design. **Unverified in practice**: no SSH run was made. An SSH port forward (`ssh -L N:127.0.0.1:N`) with the same local port should pass the Host check; **unverified**. The Windows-only parts (`signals_windows`, process-tree kill) on other systems: **unverified**.
- An off-box client can match the extension only by speaking the HTTP protocol with the token; no client or protocol page exists (gap 6 of the coverage doc). Opening a non-loopback bind needs TLS and a persistent token first and is an owner decision.

## `try`: a few texts in every language

```
translate.py try <project> [--per-language 5|20] [--locale TAG ...] [--json [--partial]]
```

Each language's chosen model translates 5 (or 20) of the project's texts; the answers are judged with the write path's checks. Nothing is saved: no project file, translation memory, provenance, parked list, remembered echo, preview or measured-size record. Waiting texts come first; a language with too few has translated texts translated again. The checks find broken output, not wrong meaning. A real model runs, so the owner's go-ahead for that run is required (exit 7 without it, and in an agent session). Exit 1 when something stopped a language (Ctrl+C, a stopped model program, a model that would not load, the GPU lock held).

`--json` prints one `try-texts.v1` document (`docs/contracts/try-texts.v1.md`). `--partial` adds one line per finished language (the result so far, without texts); the last line is the whole result.

## Benchmark commands

| Command | Model run | Machine output |
|---|---|---|
| `bench_run` | real run: yes (gates: no agent env vars, `--i-said-run-it`, owner go-ahead); `--dry-run` prints every request and contacts nothing | no `--json` flag in its help |
| `bench_speed` | same gates as `bench_run`; `--dry-run` contacts nothing; `--report DIR` rewrites a finished report offline | `--json` (with `--report`: prints the report, writes nothing) |
| `bench_blind_export --in RUN_DIR --out OUT [--set SET] [--seed N]` | none (offline) | files: `judgments.csv`, `native_<locale>.csv`, `blind_key.json` |
| `bench_report --in RUN_DIR [--judgments CSV] [--key FILE] [--out FILE] [--judge TEXT] [--json] [--default TAG]` | none (offline) | `--json`: one `bench-report.v1` document (`docs/contracts/bench-report.v1.md`); `--out` also writes `quality.v1.json` and `rating.v1.json` |
| `bench_rescore --in RUN_DIR --out OUT [--set SET]` | none (offline) | new run folder plus `rescore_changes.jsonl` |

`bench_run` flags: `--round --size {small,full} --candidates --set --locales --modes --outputs --slots --phases --full-combo --quant ID=SIZE --num-ctx --out --port --wait-gpu-minutes --dry-run --show-prompts --i-said-run-it`. A run resumes when started again with the same `--out` and flags.

Worked example (offline, needs a finished run folder): `translate.py bench_report --in <run folder> --json` prints one `bench-report.v1` document; no model runs. Not run for this page (no run folder); output shape **unverified here**, see the contract.

## Engines commands


`scripts/translate.py engines <action>` is the Python side of `plans/history/2026.12/2026.12.13/engine_upgrade.md`. The Engines page
calls it and reads JSON. Code: `scripts/.shared/hub/cli/engines.py` and `scripts/.shared/hub/engines/`
(`upgrade.py`, `online.py`, `actions.py`, `eventlog.py`); model choice: `scripts/.shared/hub/models/model_pick.py`.

Exit codes: 0 done; 1 the action ran and failed (Ollama error, damaged file); 2 usage, refusal, or no go-ahead.
Errors go to stderr as one plain line.

| Action | Network | Needs owner go-ahead | Writes |
|---|---|---|---|
| `status --format json [--warn-days 30\|60\|90]` | no (127.0.0.1 only) | no | log line |
| `online --format json [--refresh] [--max-age-hours H]` | ollama.com registry (public tag names only) and GitHub (Ollama's latest release); cached a day | no | cache in hub folder, log |
| `pull TAG --format jsonl` | Ollama downloads | yes | the model; log |
| `trial [--old TAG] [--new TAG] [--size 20\|50\|100] [--locale L ...] --format json` | no | yes (runs models) | trial summary in hub folder; log; no project file |
| `make-default TAG --format json` | no | no | model table choice; log |
| `go-back --format json` | no | no | model table choice; log |
| `check-model TAG --format text\|jsonl` | no | yes (the download's go-ahead covers the run chained after `pull`) | loads the model and runs it briefly (memory fit, load, speed, CPU split, offload gate; llama.cpp: memory and trials); keeps the result in `engines/install_checks.json`; log |
| `remove TAG --format json` | no | yes | deletes the model; log |
| `old-strings [--project NAME ...] [--old-model GLOB ...] --format json` | no | no | nothing |
| `nllb-folder PATH --format json` | no | no | the old NLLB engine's folder setting (path only; reads and runs no model); log |
| `blobs (--scan \| --delete \| --move FOLDER \| --ignore PATH \| --use PATH) [--store PATH] [--permanent] [--dry-run] --format json` | no | no (the mode flag is the consent; `--delete` goes to the Recycle Bin unless `--permanent`) | `--delete`/`--move`: unused blobs of the store in use, or with `--store` the model folders of another store; `--ignore`: a hidden-stores list; `--use`: setting `engine.ollama_models`; log |
| `blobs (--delete \| --move FOLDER) --store PATH (--model TAG ... [--leftovers] \| --leftovers) [--replace] [--close-pid PID ...] [--force-close-pid PID ...] [--permanent] --format json` | no | no (the confirmed click is the consent) | some models of a listed folder Ollama does not use: delete keeps blobs other models there name; move copies each blob with a size and sha256 check, writes the manifest, then removes the source; `--leftovers` removes only the files the last failed run on that folder recorded (hub folder `models/leftovers.json`), and only while no model names them (a move never removes what a failed delete left; the scan reports them per folder as `leftovers`); a move's leftover goes only while its copy still matches by sha256. `--close-pid` sends a normal close request to a named program holding the folder's files, after the run's own refusals were checked; `--force-close-pid` ends it (unsaved work is lost). Constraint: manifests are expected at host/namespace/repo/tag; blobs named by a file at another depth are never removed by a model change, and such a file that cannot be read, or a manifest-list entry that is present but not a readable manifest, blocks model changes and unused-file cleanup (the whole-folder Move and Delete remain and take everything). Result adds `models`, `remaining_models`, `failed` (each with `reason`: locked, denied, missing, other), `remaining_bytes`, `reason`, `holders` (`pid`, `name`, `image`, `closable`); move adds `copied_bytes`, `already_there`, `left_in_source`, `replaced`. The scan's store rows carry `models` (`tag`, `bytes`, `error`, `only_here`), `leftovers` and `leftovers_only` (listed only for a failed run's recorded files); `blocked` adds `copies` (a stopped move's half copies) and `moving` (a move still writing). Every changing `blobs` mode takes one system lock (hub folder `models/model_folders.lock`, released when the process ends, crash included); a second run is refused with code `folders_busy`; a partial-files refusal caused by the tool's own copies is `busy_copies` or `busy_moving`; log |
| `blobs --clean-copies [--dry-run] --format json` | no | no (the confirmed click is the consent) | removes the half-written `.moving` files a canceled move left (recorded in `models/unfinished_copies.json`; a copy still being written is left); the scan reports them as `unfinished`; log |
| `ollama install\|update\|start --format jsonl` | install and update download Ollama (winget, Homebrew or Ollama's script) | yes | Ollama itself; log |
| `ollama-signin status\|on\|off --format json` | no | `on` only | Windows only, this user, no admin rights: `on` writes the one value `SaropaTranslateOllama` under `HKCU\...\CurrentVersion\Run`, which runs a copy of `signin_launch.py` with `pythonw.exe` (no window) from `<settings folder>\signin`; the launcher starts the Start command unless Ollama already answers, asks `/api/version` for up to 120 seconds and writes `last.json`. `off` removes only that value and the launcher's three files. Anything else that starts Ollama (Run values, Startup folders, tasks that run at sign-in or boot, automatic services; read with `schtasks /query` and registry reads) is reported, never changed or duplicated; an unreadable task or service list is named. `status` includes the last sign-in start (schema `engines-signin.v1`; log). Not detected: entries whose name and command do not say Ollama, tasks started only by a timer or event, tasks this user cannot list |

The go-ahead is `SAROPA_TRANSLATE_OWNER_GO=run-it` in that one process's environment (the extension sets it for
the clicked action only). `status` needs none: it only sends `GET /api/version` and `GET /api/tags` to a running
Ollama on 127.0.0.1. It never starts Ollama, pulls, loads or runs a model, or goes online.

### `status` (schema `engines-status.v1`)

```jsonc
{
  "schema": "engines-status.v1",
  "checked_at": "2026-11-29T14:14:00-05:00",
  "checked_at_text": "2:14 PM",
  "ollama": {"state": "running|not_running|not_installed|unchecked", "version": "0.40.16|null", "reason": "text|null"},
  "card": {"total_gb": 8.0, "name": "NVIDIA ...", "detail": "error text|null"},   // total_gb null: no card read
  "disk": {"store": "C:\\Users\\...\\.ollama\\models", "store_source": "server", "free_bytes": 41000000000, "free_text": "41.0 GB", "low": false},
  "model_list": {"date": "2026-11-29", "age_days": 0, "warn_after_days": 60, "stale": false},
  "default": {
    "tag": "qwen3.5:9b",
    "source": "pin|selection|card|no_gpu",       // SAROPA_QWEN_MODEL, model table, card size, no card read
    "note": "GPU 8.0 GB VRAM → qwen3.5:9b (needs ~5.5 GB)",
    "state": "current|old|not_installed|too_big|unknown",  // current: usable, nothing newer that fits replaces it; old: a newer model that fits is available; not_installed: chosen but not downloaded; too_big: needs more card memory than this card has; unknown: the card could not be read (a model with no memory figure in the list is still current)
    "family": "qwen3.5",
    "row": { /* model row, below */ },
    "replacement": { /* model row */ } | null,  // set when state is "old"
    "quality": { /* model_quality.quality_summary */ } | null,
    "replacement_quality": { ... } | null
  },
  "hub_runner": {"engine_setting": "tag|null", "selection": "tag|null", "model": "tag|null"},
  "models": [ /* model rows: the default, every newer line, everything installed */ ],
  "catalog": [{"tag": "translategemma:4b", "installed": false, "installed_size_bytes": null, "download_bytes": 3300000000}],
  /* catalog: every Ollama version of the model list, listed above or not; installed is null when it could not be read */
  "trial_locales": ["de", "ja"],   // the languages `trial` translates when no --locale is given
  "rollback": {"available": true, "previous": {"model": "qwen3", "version": "qwen3:8b", ...} | {"version": "qwen3:8b", "auto": true} | null,
               "previous_installed": true},
  "removable": [{"tag": "qwen3:8b", "frees_bytes": 5200000000, "frees_text": "5.2 GB", "ends_rollback": true}],
  "trials": {"qwen3.5:9b": { /* last trial summary, see trial */ }},
  "online_check": {"command": ["engines", "online", "--format", "json"]},
  "digest_check": {"proven": false, "note": "..."},
  "ollama_commands": {"platform": "windows|macos|linux", "download_url": "https://ollama.com/download",
                      "install": {"line": "winget install --id Ollama.Ollama ...|null", "argv": [...]|null},
                      "update": {"line": "...|null", "argv": [...]|null}, "start": {"line": "...|null", "argv": [...]|null}},
  "ollama_install": {"executable": "path|null", "install_dir": "path|null"},
  "engines": [{"id": "ollama|nllb", "name": "Ollama", "where": "local", "dev_only": false,
               "state": "ready|attention|missing|unknown", "detail": "running|...", "version": "0.40.16|null"}],
  // need_bytes: the model's measured loaded size at the set num_ctx, else its file size, plus 0.5 GiB.
  // A model found fully loaded is measured into <hub folder>/engines/loaded_sizes.json.
  "memory": [{"tag": "qwen3.5:9b", "code": "vram",                // installed models a load would be refused for now;
              "need_bytes": 7087696462, "free_bytes": 7029653504,  // code "vram_unknown" has no numbers
              "card": "NVIDIA ...",                                 // read only; [] unless Ollama is running
              "apps": [{"name": "Firefox", "bytes": 609222656}],    // closable apps to close, largest first
              "apps_enough": true}],                                // both absent when unreadable; false: not enough
  "lines": ["Ollama 0.40.16 running.", "Graphics card: 8 GB.", "Default model: qwen3.5:9b - current. ...", "..."]
}
```

Model row:

```jsonc
{
  "tag": "qwen3.5:9b", "model_id": "qwen3.5", "name": "Qwen3.5", "family": "qwen3.5",
  "relation": "default|newer|older|other",
  "version": "Qwen 3.5, 9B",        // say this wherever the model is shown
  "installed_build": "first 12 of the digest|null",
  "installed_date": "Ollama's modified_at|null",
  "is_default": false,
  "installed": true,                // null: unknown (Ollama not asked and no readable store)
  "installed_size_bytes": 6600000000, "digest": "hex|null",
  "download_bytes": 6600000000, "download_text": "6.6 GB",
  "vram_need_gb": 5.5, "vram_source": "measured|estimate|unknown",
  "fits": true,                     // null: need or card unknown
  "spare_mb": 2560,                 // card total minus need (estimate), null unless it fits
  "disk_ok": true,                  // null: size or free space unknown
  "too_big": false,                 // newer, but needs more than the card has: show greyed out
  "offer": "try|download|none",     // try: installed newer model; download: not installed
  "status": "registry prose",
  "commands": {"pull": {"line": "ollama pull qwen3.5:9b", "run": ["engines", "pull", "qwen3.5:9b", "--format", "jsonl"]},
               "remove": {"line": "ollama rm qwen3.5:9b", "run": ["engines", "remove", "qwen3.5:9b", "--format", "json"]}},
  "license": {"name": "Apache 2.0", "source_url": "https...|null", "verification": "unverified"} | null,
  "measured": {"good_rate": 0.65, "wrong_rate": 0.056, "broken_rate": null, "sample": 160, "date": "2026-11-29",
               "label": "Q1", "judge": "...", "tests": 1,
               "rating": {"value": 9.6, "tested": 334, "passed": 320, "date": "2026-12-20", "label": "...",
                          "languages": [{"locale": "de", "value": 9.8, "tested": 167, "passed": 164, "notes": ["..."]}],
                          "notes": ["..."], "scope": "The score measures ..."} | null   // check rating n/10 (value null: not tested)
              } | null      // null: not tested (say so in gray, never 0)
}
```

Owner ruling: anything out of date shows the exact command line (with Copy), a button that runs that same
command, and Re-check. `ollama_commands` and each row's `commands` are that one source: the page shows `line`;
`engines ollama STEP` runs the `argv` behind it (`hub/engines/commands.py`, built with the setup fix's winget
helpers), and a model's button runs `run`. A step with `line: null` has no command on this PC (no winget or
Homebrew): the page offers the download page instead.

Page buttons from the status:

- `default.state == "old"` and `replacement.offer == "try"`: `[Try <tag> on 20 strings]` -> `trial`.
- `replacement.offer == "download"`: `[Download <tag> - <download_text>]` -> `pull`.
- `trials[<tag>]` present: `[Make <tag> the default]` -> `make-default`.
- `rollback.available`: `[Go back to <previous.version>]` -> `go-back`.
- each `removable` row: `[Remove <tag> - frees <frees_text>]` -> `remove`; when `ends_rollback`, say that Go back
  goes away.
- `ollama.state == "not_running"`: Start Ollama (the setup fix). `not_installed`: link only.

### `online` (schema `engines-online.v1`)

```jsonc
{
  "schema": "engines-online.v1", "checked_at": "...", "from_cache": false,
  "digest_check_proven": false, "offline": false, "requests": 3, "failed": 0, "ollama": "running",
  "builds": [{"tag": "qwen3:8b", "url": "https://registry.ollama.ai/v2/library/qwen3/manifests/8b",
              "skipped": null | "not_on_ollama_registry", "http": 200, "remote_sha256": "hex|null",
              "local_digest": "hex|null", "same": true | false | null,
              "newer_build": null,     // stays null until digest_check.proven is true
              "error": null}],
  "ollama_release": {"url": "...", "http": 200, "latest": "0.41.0", "installed": "0.40.16|null",
                     "update_available": true | false | null, "error": null},
  "watch": [{"tag": "qwen4:8b", "url": "...", "http": 404, "released": false, "error": null}]  // released null: unknown
}
```

`offline: true` means every request failed: show "Online check failed (no connection). Local status above is
current." An offline result is never cached. Builds are listed only when Ollama is running (it gives the digests).

### `pull` (`--format jsonl`, one JSON object per line, schema `engines-pull.v1`)

```jsonc
{"schema": "engines-pull.v1", "event": "start", "tag": "qwen3.5:9b", "started_at": "...", "started_text": "2:14 PM",
 "need_bytes": 6600000000, "free_bytes": 41000000000, "disk_checked": true}
{"schema": "engines-pull.v1", "event": "progress", "tag": "...", "status": "pulling 3e4c...", "done_bytes": 2112000000,
 "total_bytes": 6600000000, "percent": 32, "text": "2.1 of 6.6 GB, 32%"}
{"schema": "engines-pull.v1", "event": "done", "tag": "...", "total_bytes": 6600000000, "started_at": "...", "finished_at": "..."}
```

Ollama's refusal of a model too new for it (`model requires ollama version X or newer`, or the registry's 412
`requires a newer version of Ollama`; matched loosely by `hub.causes.is_version_refusal`): exit 1, last line
`{"summary": "...", "code": "ollama_too_old"}` saying to update Ollama, and the cause line `ollama_too_old` on stderr.
With `--format text` the command then looks up Ollama's newest release (one GitHub request; nothing is installed)
and prints the update command, the download page when this PC has no update command or no newer release is out, or
that the lookup got no answer. With `--format jsonl` it does not go online: the page runs `engines online --refresh`
itself, with progress in the refused download's card, and offers Update Ollama there.

Not enough disk: exit 2 before any download. Stop = end the process; Ollama keeps the parts and the next `pull`
resumes. No time estimates are produced.

After the download ends, `pull` runs the install checks in the same process (below); a check that cannot run never
changes `pull`'s exit code. `llamacpp download` does the same for the llama.cpp model once its files are complete.

### `check-model TAG` (`--format jsonl`, schema `engines-check.v1`; the Check This Model button)

Runs the install checks on one installed model and keeps the result (`<hub folder>/engines/install_checks.json`,
`hub.engines.install_checks`). Loads the model, so it needs the owner go-ahead for this run; the download's own
go-ahead covers the run chained after `pull`. Exit 0 whenever the checks ran (a failed load is a result in the
record, not a failure of the command); 2 without the go-ahead.

Ollama models, five steps: memory fit (other resident models count as freed by the load), load time, speed (three
short answers, the last one's generation rate), card and CPU split, and the offload gate. The gate: a model in
the `offload_models` setting skips the pre-load graphics memory check only after its speed partly on the CPU was
measured here and is at least 5 tokens a second (`MIN_TOKENS_PER_S`); the measurement is kept per build (digest).
The llama.cpp model, six steps: fit, start with load time and the memory figures (card, system, shared graphics
memory of the server process), speed in texts a minute, the split trial (only when over 1 GB of card memory is left
free), and the expert cache trials at 1024 and 2048 MiB. A trial never stays in force.

```jsonc
{"schema": "engines-check.v1", "event": "step", "tag": "...", "step": "Loading the model", "done": 1, "total": 5,
 "percent": 20, "elapsed_s": 6.0, "elapsed_text": "6 s", "started_text": "2:03 PM"}
{"schema": "engines-check.v1", "event": "progress", "tag": "...", "step": "...", "done": 2, "total": 5, "percent": 40,
 "elapsed_s": 9.0, "elapsed_text": "9 s", "started_text": "2:03 PM"}
{"schema": "engines-check.v1", "event": "done", "tag": "...", "record": {/* install-checks.v1, below */}}
```

The record (also `engines status` key `install_checks`, by lower-cased model id): `state` (`ok`, `attention`,
`problem`, `neutral`), `headline`, `next` (the first fix, or "No action needed."), `ran_at`, `ran_text`,
`elapsed_s`, `elapsed_text`, `log` (the run's log file), `checks` (rows of `id`, `state`, `label`, `value`,
`detail`, `fix`) and `waiting`. Every sentence is worded here; a row in attention or problem always has its fix.

### `trial` (schema `engines-trial.v1`)

```jsonc
{
  "schema": "engines-trial.v1", "ran_at": "...", "locales": ["ar", "de", "ja", "zh"], "strings": 20,
  "old": {"tag": "qwen3:8b", "passed": 17, "failed": 3, "not_run": 0, "total": 20, "stopped": null},
  "new": {"tag": "qwen3.5:9b", "passed": 19, "failed": 1, "not_run": 0, "total": 20, "stopped": null},
  "side_by_side": [{"id": "first_run.001", "locale": "de", "english": "...",
                    "old": {"status": "passed|failed|not_run", "value": "...|null", "hard": ["span_multiset"]},
                    "new": {"status": "...", "value": "...", "hard": []}}]
}
```

The summary without `side_by_side` is appended to `<hub>/engines/trials.jsonl` and shows up in `status.trials`.

### `ollama STEP` (`--format jsonl`, schema `engines-ollama.v1`)

```jsonc
{"schema": "engines-ollama.v1", "event": "start", "step": "update", "command": "winget upgrade --id Ollama.Ollama ...", "started_at": "..."}
{"schema": "engines-ollama.v1", "event": "line", "text": "one output line of the command"}
{"schema": "engines-ollama.v1", "event": "done", "step": "update", "version": "0.41.0|null", "text": "Ollama updated."}
```

Owner go-ahead for that run (the click). `start` launches the command in the background and is done only once
Ollama answers on 127.0.0.1 (up to 30 seconds); it loads no model. Exit 2: no go-ahead, or no command on this PC
(stderr names the download page); exit 1: the command failed or the server never answered. Progress lines
(contract C-A) carry the step and each output line as the item; `pull` also sends them, done of total in MB with
the "2.1 of 6.6 GB, 32%" text as the item.

### `ollama-move` (Windows, schema `engines-ollama-move.v1`)

```jsonc
{"schema": "engines-ollama-move.v1", "state": "idle", "old_dir": "D:\\Ollama", "windows": true, "unfinished": null, "summary": "..."}
{"schema": "engines-ollama-move.v1", "state": "ready", "old_dir": "...", "target": "E:\\Apps\\Ollama", "need": "5.1 GB", "free": "80.2 GB",
 "download": "2.0 GB", "models": ["qwen3:8b"], "url": "https://ollama.com/download/OllamaSetup.exe", "summary": "..."}
{"schema": "engines-ollama-move.v1", "state": "refused", "code": "models_inside", "detail": "D:\\Ollama\\models", "summary": "..."}
{"schema": "engines-ollama-move.v1", "state": "moved", "version": "0.40.19", "target": "...", "old_dir": "...", "path_changed": true,
 "startup": "replaced|kept|none", "signer": "CN=..., O=Ollama Inc., ...", "installer_log": "...", "summary": "..."}
{"schema": "engines-ollama-move.v1", "state": "failed", "code": "download|signature|quit|install|start|models", "recovered": true|false|null, ...}
```

No flag: where Ollama is and whether a move stopped part way (read only; the status's `program_move` carries the same).
`--to FOLDER --dry-run`: every check, nothing changed, nothing online. `--to FOLDER`: the move (owner go-ahead).
`--recover`: start a working Ollama after a move that stopped part way (owner go-ahead). Exit 2 for a refusal or a
missing go-ahead, 1 for a failure. Refusal codes: `target_*` (not absolute or a drive root, the same folder, inside or
holding the old one, not empty, a file, protected, in a source project, in or holding a model folder, not writable, low
space), `download_low_space`, `models_inside`, `other_files`, `job_running`, `model_loaded`, `unfinished`,
`folders_busy`, `not_installed`, `not_windows`.

Steps: download into `<hub>/models/ollama_program/` (a `.part` file until whole; the final address must be https on
ollama.com or GitHub's release hosts), Authenticode status `Valid` with `O=Ollama Inc.`, quit `ollama app.exe` then
`ollama.exe` (exact names), `OllamaSetup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /NOCANCEL /DIR="<new>"
/LOG="<data>/installer.log"`, start `<new>\ollama app.exe`, wait for the server, check that the programs run from the
new folder and that every model listed before is listed. Only then the user PATH loses the old folder (the new one is
kept or added) and an existing Startup `Ollama.lnk` is replaced by `<new>\lib\Ollama.lnk` (the old one is copied to
`<hub>/models/ollama_program/backup/`). A failure after the quit starts the old copy again; the record
`ollama_move.json` stays only when that fails too, and `--recover` reads it. The old program folder is never changed or
deleted; model folders are never moved or deleted.

Installer behavior relied on (read from the official sources on 2026-12-02):

- [docs/windows.mdx](https://github.com/ollama/ollama/blob/main/docs/windows.mdx): `OllamaSetup.exe /DIR="d:\some\location"`.
- [app/ollama.iss](https://github.com/ollama/ollama/blob/main/app/ollama.iss): Inno Setup, `PrivilegesRequired=lowest`,
  `DefaultDirName={localappdata}\Programs\Ollama`, `DisableDirPage=yes`, `CloseApplications=no` with taskkill of
  `ollama app.exe`, `ollama.exe` and `llama-server.exe` before files are copied; `[InstallDelete]` removes only the new
  folder's `lib\ollama`; `[UninstallDelete]` removes `%LOCALAPPDATA%\Ollama` and `%LOCALAPPDATA%\Programs\Ollama`
  WHOLE (hard-coded, whatever folder was installed) and the Startup link; the PATH entry `{olddata};{app}` is appended
  and never removed. Files in `{app}`: `ollama app.exe`, `ollama.exe`, `lib\ollama\*`, `app.ico`, `lib\Ollama.lnk`.
- [app/updater/updater_windows.go](https://github.com/ollama/ollama/blob/main/app/updater/updater_windows.go): Ollama's
  own updater runs the installer with `/SILENT` (and `/VERYSILENT /SUPPRESSMSGBOXES`) and accepts only an installer
  whose signer organization is `Ollama Inc.`.
- [app/cmd/app/app_windows.go](https://github.com/ollama/ollama/blob/main/app/cmd/app/app_windows.go): the app copies
  `{app}\lib\Ollama.lnk` into the Startup folder on first run only.
- [Inno Setup command line](https://jrsoftware.org/ishelp/topic_setupcmdline.htm): `/DIR` overrides the folder.
- `https://ollama.com/download/OllamaSetup.exe` redirects (307) to the latest GitHub release asset (1.95 GB in v0.40.19).

Unverified (not observed on a machine): the shipped installer's exact certificate subject; how a `/DIR` reinstall over an
existing install behaves live (which uninstaller is registered, files left in the old folder); that `unins000.exe` and
`unins000.dat` land in `{app}` (Inno default, not set in the script); that later silent updates keep the new folder
(rests on Inno's `UsePreviousAppDir` default); the space the installer's own temp files take on the system drive.

### `ollama-data` (Windows, schema `engines-ollama-data.v1`)

```jsonc
{"schema": "engines-ollama-data.v1", "state": "sizes", "folder": "C:\\Users\\x\\AppData\\Local\\Ollama", "exists": true,
 "total_bytes": 506000000, "total": "506 MB", "logs": "505 MB", "downloads": "0 B", "cleanable": "505 MB", "cleanable_bytes": 505000000,
 "files": [{"path": "...\\server-1.log", "rel": "server-1.log", "bytes": 249189710, "size": "249 MB", "kind": "old_log|log|download|other",
            "in_use": false, "cleanable": true}], "large_in_use": [], "error": null, "summary": "..."}
{"schema": "engines-ollama-data.v1", "state": "cleaned", "freed_bytes": 505000000, "freed": "505 MB", "deleted": ["..."], "kept": ["..."], "summary": "..."}
{"schema": "engines-ollama-data.v1", "state": "failed", "code": "not_started|kept|quit|unreadable", "summary": "..."}
```

No flag: sizes of `%LOCALAPPDATA%\Ollama`, read through the junction after a move (read only; the status's
`ollama_data.sizes` carries the same). `--clean` deletes for good, by exact name: `server-N.log`, `app-N.log`,
`upgrade-N.log`, `updates_v2\...\OllamaSetup*.exe`, and `server.log`, `app.log`, `upgrade.log` when no program holds
them. A held file is kept and named with its size. The database, settings, models and any other file are never touched.
`--clean --dry-run` changes nothing. `--clean --current-logs` closes Ollama first so the current log goes too, then
starts it (owner go-ahead; refused while a translation runs or a model is loaded). `large_in_use` lists held current
logs of 100 MB or more.

### `model-folder` (Windows, schema `engines-model-folder.v1`)

`engines model-folder --set FOLDER | --default | --undo CURRENT PREVIOUS` saves or removes the user's `OLLAMA_MODELS`
variable (`hub.engines.model_env`; the Folders and disk row's Change, Use Default and Undo). Nothing is started,
stopped or moved: Ollama reads the variable at its next start and model files stay where they are. `--undo` refuses
(`code: changed`) when the saved value is no longer CURRENT.

```jsonc
{"schema": "engines-model-folder.v1", "ok": true, "code": null, "folder": "D:\\Models|null", "previous": "C:\\Old|null", "changed": true}
{"schema": "engines-model-folder.v1", "ok": false, "code": "not_absolute|not_supported|write_failed|changed", "folder": null, "previous": null, "changed": false}
```

`status` also carries `folders`: one `{id, path, exists, size_bytes, size_text, free_bytes, free_text, drive}` per hub folder
(`ollama_models`, `hub_logs`, `hub_cache`); `llamacpp status` carries the same for `llamacpp_models` and `llamacpp_program`.

### `ollama-data-move` (Windows, schema `engines-ollama-data-move.v1`)

```jsonc
{"schema": "engines-ollama-data-move.v1", "state": "idle", "windows": true, "folder": "...\\AppData\\Local\\Ollama",
 "linked_to": "D:\\OllamaData|null", "target_missing": false, "unfinished": null, "copies": [{"path": "...", "bytes": 1, "size": "1 B"}], "summary": "..."}
{"schema": "engines-ollama-data-move.v1", "state": "ready", "source": "...", "target": "D:\\OllamaData", "size": "506 MB", "summary": "..."}
{"schema": "engines-ollama-data-move.v1", "state": "moved", "source": "...", "target": "...", "backup": "...\\Ollama.before-move-20261211-101500", "summary": "..."}
{"schema": "engines-ollama-data-move.v1", "state": "undone", "source": "...", "target": "...", "left": "D:\\OllamaData|null", "from_backup": false, "summary": "..."}
{"schema": "engines-ollama-data-move.v1", "state": "recovered", "recovered": "move_rolled_back|undo_finished|undo_rolled_back", "summary": "..."}
{"schema": "engines-ollama-data-move.v1", "state": "copy_deleted", "deleted": "...", "freed_bytes": 1, "summary": "..."}
{"schema": "engines-ollama-data-move.v1", "state": "refused", "code": "target_not_empty", "detail": "...", "summary": "..."}
{"schema": "engines-ollama-data-move.v1", "state": "failed", "code": "quit|copy|verify|link|start|recover|delete|unreadable", "recovered": true|false|null, "summary": "..."}
```

Ollama has no setting for where its logs and update downloads go (both come from `%LOCALAPPDATA%`), and moving only
`updates_v2` breaks its updater (it renames the installer into the parent folder, which cannot cross drives). So the
whole `%LOCALAPPDATA%\Ollama` folder moves and an NTFS junction stays at the old path.

`--to FOLDER` (owner go-ahead): the folder must be empty or new, on a local fixed NTFS drive, outside the source, with
the folder's size plus 200 MB free; no translation running and no model loaded. Then: quit Ollama, copy, compare file
count and sizes, rename the original to `Ollama.before-move-<time>`, create the junction, start Ollama and wait for it
to answer. Any failure puts the original back and starts Ollama. `--undo` (owner go-ahead) copies the files back from
the destination, checks them, replaces the junction and restarts; when the destination cannot be found it restores the
backup. `--recover` (owner go-ahead) repairs a run that was stopped part way, from the journal in
`<hub>/models/ollama_data/`. `--delete-copy FOLDER` deletes a backup, or the destination copy an undo left; only
folders the tool recorded, never the one in use. `--dry-run` with `--to`, `--undo` or `--recover` changes nothing.
Deleting never follows a junction. Exit 2 for a refusal or a missing go-ahead, 1 for a failure.

Unverified (not observed on a machine): a live move, undo and cleanup against a real Ollama; what Ollama's uninstaller
does to the junction's target (it deletes `%LOCALAPPDATA%\Ollama`).

### `clean-logs` (schema `engines-clean-logs.v1`)

Deletes every `*.log` file (rotated `server-N.log` included) in the tool's `logs` folder and in Ollama's server log folder
(`hub.engines.log_clean.log_folders` names both; the Ollama folder drops out once its logs are inside the tool's folder),
keeping the newest `*.log` of each folder. Other files and the folders themselves are never touched; a file a program holds
open is skipped and listed. `--dry-run` changes nothing and says what would go. JSON: `state` (`preview|cleaned|failed`),
`freed`, `removable`, `summary`, and `folders[]` with `id`, `path`, `keep`, `remove[]`, `in_use[]`, `deleted[]`,
`failed[]`, `total_bytes`, `size_after_bytes`. `status` carries `log_folders[]` (`id`, `path`, `size_text` of log files,
`files`, `free_text`, `drive`). The Folders rows of Setup > Engine are the UI of this action.

### `export-settings` (schema `engines-settings-export-result.v1`)

Writes every engine configuration setting to one new JSON file, `<hub data folder>/exports/engine-settings-<UTC stamp>.json`
(`hub.engines.settings_export`). The file (`engines-settings-export.v1`) holds `engine` (every engine setting with its
default filled in), `engine_saved` (only what was saved), `model_selection`, `per_language_models` and `keys` (per online
engine, whether a service access code is present: never the code). A field whose name looks like a secret is written as
`[redacted]`. Stdout JSON: `file` (absolute path) and `folder`. Exit 1 when a settings file is damaged or the file cannot
be written (the JSON `summary` says what and what to do). Reads and writes settings files only; no model, no network.
The Export Settings button of the Engine tab is the UI of this action.

### `make-default`, `go-back` (schema `engines-default.v1`), `remove` (schema `engines-remove.v1`)

```jsonc
{"schema": "engines-default.v1", "selection": {"model": "qwen3.5", "version": "qwen3.5:9b", ...} | null,
 "previous": {...} | null, "restored_auto": false}      // restored_auto: go-back only
{"schema": "engines-remove.v1", "removed": "qwen3:8b"}
```

`make-default` refuses a non-Ollama model (any tag ending `@llama.cpp` included: exit 2, one line on stderr) and
a license tier of `excluded`. When nobody had chosen a model, the
card-size choice is remembered as `{"version": ..., "auto": true}`; going back to it removes the stored choice.
`remove` refuses the current default and the hub's `engine.model` setting.

### `old-strings` (schema `engines-old-strings.v1`)

```jsonc
{
  "schema": "engines-old-strings.v1", "default": "qwen3.5:9b", "globs": ["qwen2.5:*", "qwen3:*"], "total": 1234,
  "projects": [{"project": "saropa_lints", "hub_old_model": 1000, "old_cache_qwen_version_unknown": 234, "total": 1234,
                "by_model": {"qwen3:8b": 1000},
                "redo_preview": [["redo", "preview", "saropa_lints", "--engine", "hub", "--old-model", "qwen2.5:*", "--old-model", "qwen3:*"],
                                 ["redo", "preview", "saropa_lints", "--engine", "qwen", "--source", "old_cache"]],
                "error": null}]
}
```

The default globs are every family older than the default's (from the registry `replaces` chain). Old-cache
values cannot tell qwen2.5 from qwen3, so they are counted apart.

### `translate.py llamacpp` (the hub's own llama.cpp server)

For `@llama.cpp` models (`qwen4-35b-a3b@llama.cpp`), which run split across card, system memory and disk
(`plans/history/2026.12/2026.12.13/qwen4_llamacpp_8gb.md`). A run reaches them through the same model choice as an Ollama tag.

`status --format json` (read only, offline; it writes no file, the record below included):

```jsonc
{
  "model": "qwen4-35b-a3b@llama.cpp",
  "registry_id": "qwen4",               // model list id; the Engine page joins its Ollama row into this model's card
  "folder": "<Ollama's model folder>/saropa-llamacpp",   // where the chosen quant is, or would be downloaded
  "folder_source": "ollama",            // setting | ollama | tool
  "target": "<Ollama's model folder>/saropa-llamacpp",   // where new model files go
  "files_elsewhere": false,             // true: the chosen quant's files (or a started download) are used from "folder", not "target"
  "program": {"folder": "<where llama-server is>", "target": "<where it belongs>", "found": true,
              "elsewhere": false, "error": null, "leftover": null, "leftovers": []},
  "next": "install",                    // no_fit | install | upgrade | download | ready
  "fit_reason": null,                   // no_card | ram_unknown | card_too_small | ram_too_small when no quant fits
  "quant": "UD-IQ4_XS", "quant_source": "memory",   // or "setting" (engine.llamacpp_quant)
  "card": {"name": "...", "total_gb": 8.6, "free_gb": 7.9},
  "ram": {"total_gb": 29.0, "free_gb": 20.1},
  "server": {"exe": ".../bin/llama-server.exe", "found": false, "build": null, "min_build": 12973, "new_enough": false},
  "disk": {"kind": "nvme", "root": "D:\\", "warning": null, "free_gb": 410.2,    // warning: not_nvme | hdd
           "need_gb": 34.0, "enough": true},   // what the download still needs there; enough false: the download refuses
  "quants": [{"quant": "UD-IQ4_XS", "download_gb": 32.04, "fits": true, "n_cpu_moe": 33, "card_gb": 7.5,
              "ram_need_gb": 21.4, "small": false, "downloaded": false, "missing": [], "chosen": true,
              "fits_now": false,         // fits the free card and system memory now (null when either is unknown)
              "need_now_gb": 18.3,       // free system memory it needs now (worked out from file sizes, not measured)
              "quality": "unverified", "download_verified": true}]   // download_verified: size compared with the published files
}
```

Without a chosen size, `quant` is a size on this PC (one that fits the free memory now first, then one that fits this
PC's total memory), else the best size that fits the free memory now, then the best that fits this PC's total memory;
`fit.py` `options()` and `default()`. A size on this PC is never swapped for one that needs a download. Every size this PC can hold is listed, with
`fits_now` and `need_now_gb`, so the Engine page offers each as Use This Size.

`quant [--set QUANT | --default] [--model ID] --format text|json` chooses the size (setting `engine.llamacpp_quant`;
no download, no model run, no go-ahead). `--default` goes back to the automatic choice. An unknown size exits 2.

A start goes ahead with less free system memory than `need_now_gb` (the model file is memory-mapped, so the rest is
read from disk, slower) when the size fits this PC's total memory and at least 2 GB is free (`backend.MIN_FREE_RAM_GB`).
Such a start writes `llamacpp.memory_short` (model, quant, need, free and total bytes) to the engine events log, and a
comparison records `memory_short` in its `loads.jsonl` row and says it in its log.
A start refused for too little system memory (`NotEnoughRam`, cause `ram`) carries `need_bytes`, `free_bytes`,
the apps whose closing covers the shortfall (`apps`, `apps_enough`; Windows process private memory, `pc_profile/ram_apps.py`)
and the best smaller size that fits now (`smaller`, `smaller_need_bytes`, `smaller_download_gb`, `smaller_downloaded`).
Missing or too old llama.cpp is cause `llamacpp_missing`; no size fitting is `llamacpp_no_fit`.

`install --format jsonl` and `download [--quant Q] --format jsonl` print `{"event": "progress", "file", "done",
"total"}` lines, then `{"event": "done", ...}` or `{"event": "refused", "code", "detail"}` (codes `no_go_ahead`,
`no_build`, `no_fit`, `unknown_quant`, `not_listed`, `disk`, `failed`, `unreadable`, `foreign_bin`). Both need the owner go-ahead for the run.
`install` refuses (`foreign_bin`, exit 2) before downloading when the folder's `bin` or `bin.old` is not a llama.cpp install
(not empty and without llama-server), or its `bin.new` or `bin.moving` was not made by the tool (not empty and without
the marker file `.saropa-llamacpp-staging` the tool writes into its own staging folders), so a person's own folder is
never replaced or deleted.
Every install attempt writes `<hub folder>/logs/llamacpp-install-<time>.log`; its path is printed on stderr and is the
`log` field of the final event.

`folder [--set FOLDER | --default] --format json` says the llama.cpp folder (`{"folder", "source", "program", "ok",
"summary"}`, and `move` and `recorded` when the program was moved along), chooses it or goes back to the default; it writes the setting
`engine.llamacpp_folder`, moves the installed program there (never model files) and downloads nothing. `--set` refuses (exit 2) a relative or missing folder, one inside a source project, one inside
Ollama's `blobs` or manifest folders, and one whose `bin` or `bin.old` is not llama.cpp or whose `bin.new` or `bin.moving`
was not made by the tool (checked in `saropa-llamacpp` for an Ollama model folder). The setting is saved either way; when
the program could not follow, `ok` is false and the exit code is the `move` command's (2 for a refusal, 1 for a failure).

Folders (`hub/engines/llamacpp/places.py`): one folder holds llama-server and the new model files. A chosen folder wins
(`saropa-llamacpp` inside it when it is an Ollama model folder). Otherwise it is `saropa-llamacpp` inside the model folder
Ollama uses, or `<hub folder>/llamacpp` when that folder is missing, holds a program or is inside a source project.
Finished or started model downloads in `<hub folder>/llamacpp`, under another folder Ollama names, or in any folder
noted as holding model files are used where they are, with or without a chosen folder. `download`, a `folder` change
and `move` note those folders (`model_folders` in the record below; `status` never writes), so a changed folder never
offers the download again. A noted folder that is gone, or on a drive not plugged in, is skipped when read; a gone one is
dropped at the next note (one on an absent drive is kept for when it returns). With a chosen folder, files used from
another folder set `files_elsewhere`, and the Engine page names that folder with Choose Folder… and Use Default Folder. A program installed elsewhere is used until it is moved. Unused Ollama files, Delete and Move act only on
Ollama's `blobs`, `manifests`, `manifests-v2` and `metadata`, never on `saropa-llamacpp`.

`llamacpp move [--format text|json]` (`relocate.py`) copies `bin` into the llama.cpp folder, checks every file by size
and sha256 and the copy's build number, renames it into place, then removes the copied files from the old folder. With
nothing to move it removes old files moves left, in every folder noted (Remove Old Copy on the Engine page). No network,
no go-ahead. JSON: `{"ok", "code", "folder", "recorded", "summary"}`; codes `moved`, `current`, `not_installed`,
`cleaned` (exit 0), `running`, `processes_unknown`, `busy`, `clean_running`, `clean_processes_unknown` (exit 2), `room`,
`occupied` (also a `bin.new` or `bin.moving` the tool did not make; it is left as it is), `failed`, `leftover`,
`clean_kept` (exit 1). The `clean_*` codes are the cleanup's own. A `failed` detail starts with the step that failed
(clearing the stopped copy, copying, checking the copy's build, removing the empty bin folder, renaming the copy to
bin, writing the record); a record that cannot be written after the rename takes the rename back, so the old install
stays in use. Never while a
llama-server from either folder runs; the running programs are read as UTF-8, and a path that does not decode blocks.
`llamacpp folder --set` and `--default` run the same move after saving. The status's `program` object holds `folder`,
`target`, `found`, `elsewhere`, `error` (the last failed move to that target), `leftovers` (every folder still holding
old files) and `leftover` (the first of them); the record is `<hub folder>/engines/llamacpp_program.json` (`folder`,
`error`, `leftovers`, `model_folders`; a record with the older single `leftover` entry is read as a list of one).

### Log

Every check, request, download, trial and default change appends one line to
`reports/<YYYYMMDD>_saropa_translate.log` (`SAROPA_TRANSLATE_LOG_DIR` moves it): local time, event name, JSON fields.

## Testing it

Every command in "No model, no helper" was run on 2026-12-22 from a worktree and gave the output stated. All run in PowerShell; `$py` is the translation Python (3.14 standard, not `3.14t`). The three variables below keep the runs isolated: the owner go-ahead is removed from the process, and `--settings-dir` on an empty folder makes the command see a PC with no helper.

```powershell
$py = 'D:\Tools\Python\Python314\python.exe'
$t  = 'd:\src\saropa_translate\scripts\translate.py'
Remove-Item Env:SAROPA_TRANSLATE_OWNER_GO -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force 'D:\tmp\empty_hub' | Out-Null
```

Every command writes one log file under the hub's `reports\<YYYYMMDD>\` folder and prints `Log: <path>` on stderr first; that is expected.

### No model, no helper

| Command | Expected result |
|---|---|
| `& $py $t --help` | usage text, the seven command groups, exit 0 |
| `& $py $t engines --help` | the `ACTION` list (`status` ... `export-settings`), exit 0 |
| `& $py $t daemon --help` | `{serve,open,status,signals,stop,jobs,logs,proposals}` and `--settings-dir`, exit 0 |
| `& $py $t daemon jobs --help`, `daemon logs --help`, `daemon proposals --help` | the leaf lists of each group, exit 0 (the three groups' parsers are in `cli_control.configure`) |
| `& $py $t bench_run --help` (also `bench_speed`, `bench_blind_export`, `bench_report`, `bench_rescore`) | usage and the gate text, exit 0; nothing starts |
| `& $py $t daemon logs list --json` | exit 0, envelope with `data.folders` (list of report folders) and `data.logs` (rows: `path`, `name`, `what`, `project`, `at`, `size`, `outcome`, `code`, `cause`, `id`); fields also at the top level; read-only, needs no helper |
| `& $py $t daemon --settings-dir D:\tmp\empty_hub jobs list --json` | exit 4, see below |
| `& $py $t daemon jobs list --bogus --json` | exit 2, see below |
| `& $py $t daemon --settings-dir D:\tmp\empty_hub jobs cancel J1 --json` | exit 6: `error.what` = `'cancel' was not done.`; nothing is sent |
| `& $py $t daemon --settings-dir D:\tmp\empty_hub proposals accept R1 --json` | exit 7 (the go-ahead variable is removed above); nothing is sent |

Check an exit code with `$LASTEXITCODE` right after the command. Pipe stdout through `ConvertFrom-Json` to prove it is one document; stderr (the `Log:` line and the text for people) stays on the console.

`daemon jobs list --json` with no helper (exit 4):

```json
{"schema": "saropa-cli.v1", "ok": false, "command": "daemon jobs list", "exit_code": 4, "data": null,
 "error": {"what": "The command could not reach the background helper.", "why": "No background helper is running.",
           "fix": "Start it with 'translate.py daemon serve', then run this command again. The session file below is written when it runs.",
           "paths": ["D:\\tmp\\empty_hub\\daemon\\session.json"], "todo": "<same as fix>"}}
```

Without `--settings-dir`, the same command on a PC where the helper is running prints exit 0 and the live jobs (it did here: 70 rows). Exit 4 is only certain with a hub folder that has no helper.

`daemon jobs list --bogus --json` (exit 2; note `command` names only `daemon`, because the command line was rejected before the leaf was known):

```json
{"schema": "saropa-cli.v1", "ok": false, "command": "daemon", "exit_code": 2, "data": null,
 "error": {"what": "'daemon' was not run: the command line was not understood.",
           "why": "translate.py daemon: error: unrecognized arguments: --bogus",
           "fix": "Run the command with --help to see its options, then correct the command line.", "paths": []}}
```

`daemon proposals accept R1 --json` without the go-ahead (exit 7): `what` = `'accept' was not done.`, `why` = `Accepting carries the proposal out, and this shell does not carry the owner's go-ahead (or it is an agent session).`

### Focused unit tests (no model, no helper)

Each file imports `_isolation` first (temp cache, go-ahead removed). Run from the folder of the file; expected counts from the 2026-12-22 run. Never run a whole folder.

```powershell
$py = 'D:\Tools\Python\Python314\python.exe'
$hub = 'd:\src\saropa_translate\scripts\.shared\hub\tests'
$dmn = 'd:\src\saropa_translate\scripts\.shared\daemon\tests'
Push-Location $hub
foreach ($m in 'test_cli_json', 'test_cli_json_flags', 'test_cli_dispatch') {
    env -u SAROPA_TRANSLATE_OWNER_GO $py -B -m unittest -v $m
}
Pop-Location
Push-Location $dmn
foreach ($m in 'test_daemon_cli_control', 'test_daemon_child_args') {
    env -u SAROPA_TRANSLATE_OWNER_GO $py -B -m unittest -v $m
}
Pop-Location
```

| File | Covers | Result |
|---|---|---|
| `hub\tests\test_cli_json.py` | every parser leaf has `--json`; one document on stdout; exit-code table | 17 tests, OK |
| `hub\tests\test_cli_json_flags.py` | `--json` on `--format` commands and wrapped commands | 25 tests, OK |
| `hub\tests\test_cli_dispatch.py` | `translate.py` dispatch, `--settings-dir` | 13 tests, OK |
| `daemon\tests\test_daemon_cli_control.py` | `daemon jobs|logs|proposals` against a fake helper | 14 tests, OK |
| `daemon\tests\test_daemon_child_args.py` | arguments a job passes to its child, go-ahead gate | 4 tests, OK |

`env -u` is the Git Bash / coreutils form; in plain PowerShell remove the variable first (`Remove-Item Env:SAROPA_TRANSLATE_OWNER_GO`) and call `& $py -B -m unittest -v $m`.

Repository check (guards, lint-style checks, no model):

```powershell
D:/Tools/Python/Python314/python.exe d:\src\saropa_translate\scripts\build.py check
```

Result 2026-12-22: 8 static guards passed, `[build] PASSED`, exit 0, 24 s.

### Needs the owner's "run it" (never run by an agent)

These start a model, pull a download or take the GPU. The owner types "run it" for each run; the variable is set for that one process only.

- Translation runs: `translate.py run ...` and `redo run`.
- Engines: `engines pull`, `check-model`, `trial`, `remove`, `ollama install|update|start`; `llamacpp download|install`.
- Benchmarks: `bench_run` and `bench_speed` without `--dry-run` (also need `--i-said-run-it` and a terminal with no agent variables).
- `semantic_check` (bge-m3), `nllb_status --setup|--probe`.
- `daemon proposals accept` (needs the go-ahead in the shell) and anything that queues one of the above through `daemon jobs`.
- The all-language test run: `docs/analysis/all-language-test-run.md`.

Helper-dependent commands that need no model (`daemon jobs list|show|pause|resume|...`, `daemon logs show`, `daemon proposals list`) need a running helper; starting one (`translate.py daemon serve`) is the owner's step. Their behavior without a helper is the exit-4 example above; behavior against a live helper beyond `jobs list` is covered only by the fake-helper unit tests (`test_daemon_cli_control.py`), **unverified live**.
