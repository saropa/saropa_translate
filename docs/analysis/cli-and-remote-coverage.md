# CLI and remote-operation coverage

Survey of 2026-12-21, made by reading code and by walking the argparse trees (`hub.cli.discover()` + `build_parser`, import only; no command executed, no helper started, no model run, `SAROPA_TRANSLATE_OWNER_GO` unset). Anything not read in code is marked **unverified**.

Owner question: is the project on the CLI, and can all parts be exposed for remote operation and testing?

## Summary

- **Yes, on the CLI: mostly.** One entry script, `scripts/translate.py`, with 61 command rows (`COMMANDS` table); 45 are `hub.cli` modules (auto-discovered, ~190 subcommand/option-group leaves), the rest are `i18n`, `models`, `storage` and `file` rows (`bench_*`, `keys`, `pc_profile`, `daemon`). `build.py` (check/test/package/screens/full) and `publish.py` (dry-run/full) are the maintainer entry scripts.
- Extension: 43 contributed commands, 24 check kinds. Daemon: 5 HTTP routes, 22 action kinds, 12 job kinds. MCP: 21 tools (11 read, 6 preview, 4 act; `agent_request_status` counted in read). Dashboard: 14 views, 10 action kinds used by its JS.
- **Coverage of the 43 extension commands:** 21 have an equal CLI command, 9 are daemon-HTTP only (no CLI), 13 are VS Code-only by nature (open file/folder/panel, status menu, toasts). Dashboard/daemon actions: 22 action kinds, 12 have an equal CLI command, 10 do not (job controls and proposals, see gaps).
- **Headless:** every CLI command runs without VS Code. Prompts remain in `keys set` (hidden prompt), `setup fix` (typed yes on a console), `projects approve` (`--yes` exists), `settings set` (`--yes` exists), `daemon serve` (blocks). Model-run commands need the owner go-ahead env var by design and refuse in agent sessions.
- **Remote:** daemon is loopback-only by construction, token auth, no TLS, no job control over a CLI. MCP is stdio only. SSH use of the CLI works today (unverified in practice). No built-in remote network surface.
- **Tests:** Python suites run headless and isolated (`_isolation`): hub 297 test files, daemon 27, i18n 31, tooling 21 (plus bench/models). Extension: 161 unit test files under `node --test` (no VS Code), 1 integration suite that needs VS Code (`@vscode/test-electron`). Not testable headless: the real daemon + real engines end to end, webview rendering in a real VS Code, real model runs (forbidden for agents).

## 1. CLI inventory

Exit codes: hub modules return `_common.OK` / `FAILED` / `USAGE` (aliased per module as `EXIT_OK`, `EXIT_FAILED`, `EXIT_USAGE`, `EXIT_REFUSED`, `EXIT_STALE`...); argparse errors exit 2. Values of OK/FAILED/USAGE not read (unverified; 0/1/2 per the `translate.py` docstring for `keys`/`pc_profile`).

JSON legend: **J** = `--json`; **F** = `--format` (json among choices, unverified per command); **-** = no machine format option found.

| Command | Subcommands / notable options | Machine output |
|---|---|---|
| status | `progress` | J (progress) |
| projects | add, list, approve (`--yes`), revoke, set-active, set-locales, move | J (list only) |
| audit | `--doctor --fail-on --out --stdout` | - (`--stdout`) |
| scan | `--project --locale --scope --out --stdout` | - (`--stdout`) |
| findings | list, qa, qa-close, accept, unaccept | F |
| issues | list, sync, add, note, close, ignore, unignore, undo, fix, fix-all | J |
| report | `--format --out --projects --locales --audit --levels --profile --setup --jobs` | F |
| problems_export | `--kind --locale --severity --out` | J |
| handover | `--brief --from-brief --group --part` | J |
| failed_report | `--no-save` | J |
| site | `--verify --apply --catalog --set` | J |
| keyscan | scan, remove | F (scan), J (remove) |
| levels | list, detect, preview, queue, clear, approve, reject, block, unblock, remove-broken, removals, undo | F (reads), J (writes) |
| projconf | show, change, save, manifest-text | J |
| after_run | list, presets, enable, disable, auto, run, run-auto, interpreters, python, app-files, app-files-link | J |
| lookup | `--project --serve` | - |
| brands | suggest, list, accept, reject, switch-off, switch-on, forget | J |
| run | `--preview --dry-run --summary --accept-preview --all-held --pause-file` (model run) | J |
| redo | find, check, attention, preview, run, review, keep, restore, dismiss | F |
| holding | `--set-aside --write` | J |
| set | `--accept-finding --accept-held --keep-as-is --remove` | J |
| restore | `--run --key --locale --apply` | J |
| import_overrides, manifest, variants, variety_preview, repair, plural_forms, backups, format_json, duplicate_keys, resolve_conflict, guard, gates, legacy_import | each with `--apply`/`--preview`/`--dry-run` where it writes | J |
| settings | show, set (`--yes`), history, pause-preset | J (show, history) |
| setup | verify, check, fix (`--preview`) | J (verify, check) |
| doctor, health, readiness, render | read-only checks | J |
| catalog_check | `--staged --fail-on* --init-baseline --shrink-baseline` | F |
| engines | status, online, pull, check-model, trial, make-default, go-back, remove, old-strings, ollama, nllb-folder, blobs, ollama-move, ollama-signin, ollama-data, ollama-data-move, model-folder, data-root, clean-logs, export-settings | F |
| llamacpp | status, install, download, folder, move, quant | F |
| mcp | `--list-tools`; server on stdio | - |
| daemon | serve (`--port --no-browser`), open, status (`--json`), signals, stop | J (status) |
| keys | list, set ENGINE (hidden prompt), delete ENGINE | unverified |
| pc_profile | `--write`, `--live` | unverified |
| verify_locales, check_locale_garbage, bad_translations, coverage_report, semantic_check | i18n tools; `verify_locales --json` per inventory doc | unverified |
| qwen_status, nllb_status, models, profile_storage | engine/model status | unverified |
| bench_run, bench_speed, bench_blind_export, bench_report, bench_rescore | benchmark (`--dry-run` offline) | unverified |

Queue behavior (`daemon/cli_queue.py`): job-kind commands typed in a terminal (`run`, `redo run`, `bench_*`, `engines pull|remove|trial`, `llamacpp download|install`, `semantic_check`) are put in the helper's line and followed; `--no-queue`, `--detach` supported; `SAROPA_TRANSLATE_NO_QUEUE=1` runs in-process (tests set it).

Earlier inventory: `docs/analysis/cli_function_inventory.md` (2026-11-29, self-declared incomplete). Unwired list: `docs/SIDEBAR_UNWIRED_FUNCTIONS.md` (not re-read here).

## 2. Surfaces

**Daemon HTTP** (`daemon/server.py`, `daemon/api.py`), routes: `GET /api/status`, `GET /api/view/<name>` (14 views: meta, overview, project, language, findings, levels, models, config, jobs, pc, setup, keyscan, logs, log), `GET /api/strings`, `POST /api/action`, `POST /api/open_code`; plus the static dashboard and a one-time `/open?code=`.
Action kinds (22): levels.preview, levels.apply, settings.change, keys.set, keys.delete, setup.apply, keyscan.preview_remove, keyscan.remove, jobs.queue, jobs.queue_idle, jobs.cancel_idle, jobs.run_now, jobs.pause, jobs.resume, jobs.cancel, jobs.kill, jobs.cancel_stuck, jobs.priority, jobs.reorder, jobs.queue_job, jobs.resume_line, proposals.list/approve/reject (24 names; 3 proposals + 21 others).
Job kinds (`daemon/schema.py`, 12): strings, translate, redo, compare, speed_test, trial, meaning_check, download_model, remove_model, install_engine, after_run, commit. All but `strings` run a CLI child of `translate.py`.

**MCP** (`hub/mcp`, stdio JSON-RPC): hub_status, get_view, list_findings, explain_check, doctor, setup_check, key_scan, list_levels, jobs_status, read_catalog_entry, agent_request_status (read); audit_project, preview_set_value, preview_variants, estimate_run, preview_setup_fix, preview_key_removal (preview); start_translation_job, set_value, make_variants, remove_keys (act). Gated by the `agents.access` setting.

**Extension check kinds** (24 in `extension/src/checks/kinds`): afterRun, appFiles, bench, brands, engines, failed, flutter, git, handover, history, holding, issues, keys, pc, prereq, projconf, project, readiness, repairs, reports, review, reviewAll, settings, site. Each runs a CLI read command except `git`, `flutter` (call git/flutter directly), and `history`, `prereq` (unverified).

**Dashboard JS** posts these action kinds: settings.change, setup.apply, proposals.list, levels.preview, levels.apply, keyscan.preview_remove, keyscan.remove, keys.set, keys.delete, plus `glossary`/`engines`/`command` kinds (unverified: UI-side, not in `api.ACTIONS`). Pages are static HTML in `dashboard/`, also usable offline from a report bundle.

## 3. Coverage table

Columns: CLI equal; JSON; nonzero exit on failure; headless (no VS Code, no prompt).

| Function (UI / extension / daemon) | CLI equal | JSON | Exit | Headless |
|---|---|---|---|---|
| ext `openDashboard`, `openInBrowser` | `daemon open` | no | yes (unverified) | yes |
| ext `chooseRepoFolder`, `openProject` | none (VS Code workspace); `projects set-active` covers registry | J | yes | partial |
| ext `openFindings`, `openFinding` | `findings list` | F | yes | yes |
| ext `refresh`, `refreshScreen`, `refreshSetup/Pc/Audit/Run` | check kinds' CLI reads | J | yes | yes |
| ext `statusMenu`, `showRunning`, `openPage`, `openScreen`, `*Options` | NONE (VS Code UI) | - | - | no |
| ext `turnAlertsOn`, `snoozeToasts` | NONE (VS Code state; setting mapping unverified) | - | - | no |
| ext `checkSetup`, `fixSetupItem` | `setup check`, `setup fix` | J (check) | yes | fix prompts for typed yes |
| ext `stopRun`, `pauseRun`, `pauseRunAfterLanguage`, `keepRunGoing`, `resumeRun` | `daemon jobs cancel --yes` / `pause [--after-language]` / `resume` / `kill` (`run --pause-file` stays file-based) | J | yes | yes (needs a running helper) |
| ext `translateNow`, `prepareRun` | `run`, `run --preview` | J | yes | yes (needs owner go-ahead) |
| ext `reviewProposals` | `daemon proposals list` / `accept` / `reject --yes` | J | yes | yes (needs a running helper) |
| ext `restartHelper` | `daemon stop` + `daemon serve` | no | yes | yes |
| ext `openToolLogs`, `openLogs`, `copy*Path`, `openDataFolder`, `openReport`, `openLastLog`, `openCaptureLog`, `openLastRepairLog` | NONE (open file/folder/clipboard); `daemon` view `logs`/`log` over HTTP | - | - | no |
| ext `saveDiagnostics` | NONE (it saves what the VS Code window holds in memory; each check in it has its own read command) | - | - | no |
| ext `getStarted` | NONE (walkthrough) | - | - | no |
| check kinds (24) | one read command each (section 2) | J mostly | yes | yes |
| act `levels.preview` / `levels.apply` | `levels preview` / `queue|clear|approve|reject|block|unblock` | J/F | yes | yes |
| act `settings.change` | `settings set` | J | yes | yes (`--yes`) |
| act `keys.set` / `keys.delete` | `keys set` / `keys delete` | unverified | yes | set prompts (hidden) |
| act `setup.apply` | `setup fix` | no | yes | typed yes |
| act `keyscan.preview_remove` / `keyscan.remove` | `keyscan remove --preview` / `remove` | J | yes | yes |
| act `jobs.queue`, `jobs.queue_job` | any job-kind command via `cli_queue` (`run`, `redo run`...) | n/a | follows job | yes |
| act `jobs.queue_idle`, `jobs.cancel_idle` | NONE | - | - | HTTP only |
| act `jobs.run_now`, `pause`, `resume`, `cancel`, `kill`, `cancel_stuck`, `cancel_idle`, `priority`, `reorder`, `resume_line` | `daemon jobs run-now` / `pause` / `resume` / `cancel` / `kill` / `cancel-stuck` / `cancel-idle` / `set-priority` / `reorder` / `resume-line` (irreversible ones need `--yes`); `daemon jobs list` / `show` read the status | J | yes | yes (needs a running helper) |
| act `proposals.list/approve/reject` | `daemon proposals list` / `accept` (needs the owner go-ahead in the shell) / `reject --yes` | J | yes | yes (needs a running helper) |
| view `jobs`, `logs`, `log`, `pc`, `config`, `models`, `levels`, `findings`, `overview` | `daemon status`, `status`, `levels list`, `findings list`, `engines status`, `pc_profile`, `projconf show`; `daemon jobs list|show`; logs: `daemon logs list|show JOB_ID|helper` | J | yes | yes |
| MCP read/preview tools (17) | `status`, `findings list`, `doctor`, `setup check`, `keyscan scan`, `levels list`, `audit`, `variants`, `run --preview`, `setup fix --preview`, `keyscan remove --preview`; `explain_check`, `read_catalog_entry`, `agent_request_status`, `get_view`, `jobs_status`: NONE | mostly J | yes | yes |
| MCP act tools (4) | `run`, `set`, `variants`, `keyscan remove` | J | yes | yes |
| build.py check/test/package/screens/full, publish.py | self (entry scripts) | no | yes | yes (`screens` needs VS Code) |

Counts (extension commands, 43): equal CLI 21 (open/refresh/check/fix/translate/restart/findings/project rows), no CLI but HTTP 9 (`stopRun`, `pauseRun`, `pauseRunAfterLanguage`, `keepRunGoing`, `resumeRun`, `reviewProposals`, plus 3 `jobs`-driven refresh rows), VS Code only 13. The 21/9/13 split is by reading names and `inventory.ts`; per-command handler bodies **unverified**.
Counts (daemon action kinds, 24 names): covered by CLI 12, not covered 12 (`jobs.queue_idle`, `cancel_idle`, `run_now`, `pause`, `resume`, `cancel`, `kill`, `cancel_stuck`, `priority`, `reorder`, `resume_line`, `proposals.*` x3 counted as 1 group = 11 rows + proposals).

## 4. Remote operation today

- **Daemon bind:** `127.0.0.1` only; `LiveServer` takes a port, no host option; `server_bind` closes the socket if the address is not loopback (`server.py` 549-556). `daemon serve --port N` (0 = free port).
- **Host check:** requests whose `Host` is not `127.0.0.1:<port>` or `localhost:<port>` get 421 (DNS-rebinding defense).
- **Auth:** per-session `secrets.token_urlsafe(32)`, header `X-Saropa-Session`, constant-time compare; browser gets a cookie via one-time `/open?code=`. Token and port are in `<hub>/daemon/session.json`; the extension and the CLI client (`HelperClient`) read it from disk. No users, no persistent token, no rotation except restart.
- **Writes:** `POST /api/action` JSON only (415 otherwise), body limit `MAX_BODY`; consent recorded per job (`click`, `terminal`, `schedule`, `agent`).
- **TLS:** none.
- **Job submit/status/cancel/logs over the wire:** exist as HTTP actions/views (`jobs.queue_job`, `/api/status`, view `jobs`, views `logs`/`log` with byte offsets). No CLI wrapper for status beyond `daemon status`, none for cancel/pause/kill/priority/logs.
- **MCP:** stdio only, no port (D27). Remote use = run `translate.py mcp` over SSH stdio (works by construction; **unverified**).
- **SSH-friendly CLI:** all commands are non-GUI; `--json` on most; `daemon serve --no-browser` for headless. Windows-only pieces (`signals_windows`, process-tree kill) **unverified** on other OSes.
- **Parity with the extension:** an off-box client can do everything the extension does only by speaking the HTTP protocol with the token; there is no documented client and no CLI mirror of the job controls.

## 5. Testing

Headless today:
- Python: `hub/tests` (297 test files), `daemon/tests` (27), `i18n/tests` (31, imports `_isolation` first), `tests` (21 tooling), bench and models tests. `_hub_env` raises if `_isolation` was not imported first; `_isolation` sets temp cache dir, `SAROPA_TRANSLATE_NO_QUEUE=1`, removes owner go-ahead. Run through `build.py test [suite]` (suites: tooling, i18n, bench, hub, models, daemon, extension); focused runs by file path (project rule).
- Extension: 161 `*.test.ts` unit files via `node --test` (fake DOM, fake child, file backend), no VS Code.
- Daemon server tests use a fake backend and replaceable `HelperClient` (`test_daemon_server.py`, `test_daemon_cli_submit.py`).
- Contract fixtures (`test_contract_fixtures.py`, `extension/test/fixtures`) tie CLI JSON to extension parsing.

Not testable headless:
- `extension/test/integration/suite` (needs VS Code via `@vscode/test-electron`), `build.py screens` (VS Code screenshots).
- Real model runs (NLLB, Qwen, ollama, bge-m3): forbidden for agents; only owner-run.
- Real daemon over a real network or on a non-Windows OS: no test found (unverified).
- No CLI-level end-to-end test of job pause/kill/priority (no CLI exists to script it; HTTP action tests only).

## 6. Ranked gaps and smallest closing change

All changes are new subcommands or options of existing entry scripts (`translate.py daemon ...`), code in `scripts/.shared/` (e.g. `commands/cmd_daemon.py`, `daemon/cli_queue.py`). Nothing new in `scripts/` root.

1. **No CLI for job controls** (pause, resume, cancel, kill, run_now, priority, reorder, resume_line, idle queue). Close: `daemon jobs <list|pause|resume|cancel|kill|run-now|priority|reorder>` posting the existing `jobs.*` actions through `HelperClient.act`; `--json`; exit 1 on refusal. Biggest parity and testability gain; also gives agents a scriptable way to drive the line. **CLOSED: built as `daemon jobs`, `daemon logs`, `daemon proposals` (`daemon/cli_control.py`; exit codes 0 ok, 1 refused, 2 usage, 4 helper unreachable, 5 not found, 6 needs --yes, 7 no go-ahead).**
2. **No CLI for log retrieval** (views `logs`/`log` exist over HTTP). Close: `daemon logs [--id ID] [--offset N] [--json]` via `HelperClient`. **CLOSED: built as `daemon jobs`, `daemon logs`, `daemon proposals` (`daemon/cli_control.py`; exit codes 0 ok, 1 refused, 2 usage, 4 helper unreachable, 5 not found, 6 needs --yes, 7 no go-ahead).**
3. **Proposals (`proposals.list/approve/reject`) HTTP only.** Close: `daemon proposals <list|approve|reject>`; approval keeps its click-equivalent consent rule (owner record), so a terminal approval needs the owner go-ahead check used by `cli_queue.go_ahead`. **CLOSED: built as `daemon jobs`, `daemon logs`, `daemon proposals` (`daemon/cli_control.py`; exit codes 0 ok, 1 refused, 2 usage, 4 helper unreachable, 5 not found, 6 needs --yes, 7 no go-ahead).**
4. **Machine output inconsistent.** **CLOSED: every hub subcommand and every `daemon` command takes `--json` (`hub/envelope.py`: one envelope `{schema, ok, command, exit_code, data, error{what, why, fix, paths}}`, human text on stderr, one exit-code table 0/1/2/3/4/5/6/7/130). Commands that already had `--json` keep their shapes (`daemon status --json` is a pinned contract); `--format` commands accept `--json` as `--format json`; the rest run wrapped in the envelope; a bad command line with `--json` also yields one envelope (exit 2). Exceptions: `lookup` and `mcp` (stdout is a protocol stream). Guard: `hub/tests/test_cli_json.py` walks the real parser trees. Not covered: the `translate.py` entry rows that run i18n, bench and keys scripts outside the hub parser.**
5. **Remote HTTP not possible.** Binding and Host check are loopback-only by design (D27). Smallest change that keeps D27: document SSH port forward (`ssh -L N:127.0.0.1:N`) with the same local port so the Host check passes (**unverified**), plus `daemon status --json` printing port and a `--session-file` option for reading the token. Opening a non-loopback bind is an owner decision (needs TLS and a persistent token first); not recommended without it.
6. **No documented HTTP client / protocol doc** for off-box tools. Close: `docs/contracts/` page for routes, actions, envelope, errors (`api.py` already holds the tables); then a `daemon call KIND --body JSON` generic subcommand as escape hatch.
7. **MCP lacks parity.** Missing: job controls, logs, levels writes, projconf, brands, after_run, restore. Close: add tools per gap 1-3 reusing the same functions, behind `agents.access`.
8. **MCP is stdio only.** Fine for SSH; no change needed. Record in docs that remote MCP = `ssh host python translate.py mcp`.
9. **Prompting commands block headless use:** `keys set` (hidden prompt), `setup fix` (typed yes). Close: `keys set --stdin`, `setup fix --yes-i-confirm ITEM` guarded by the same checks as `settings set --yes`. Both are secret/safety paths: owner approval needed before adding.
10. **Extension-only functions** (status menu, log opening, toasts, walkthrough) have no CLI by nature; no change. `daemon logs` (gap 2) covers log reading.
11. **Tests:** add a guard that every `api.ACTIONS` kind is named in a CLI command or listed in an explicit allowlist (like `test_entry_dispatch`), so new HTTP-only functions fail the build. Add a headless end-to-end test of job controls once gap 1 exists.
12. **Unverified items to confirm before acting:** `--format` choices per command; OK/FAILED/USAGE numeric values; `keys`, `pc_profile`, `verify_locales`, `bench_*` JSON support; dashboard `glossary`/`engines`/`command` kinds; check kinds `history`, `prereq`; SSH forward behavior with the Host check; non-Windows daemon behavior.
