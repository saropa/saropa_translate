# Stability fixes and CLI coverage (v0.14.0, 2026-12-22)

Summary: Heavy project checks timed out together, the Problems window filled with about 20,000 false script findings, the helper's queue blocked on unrelated processes, and Translate runs parked nearly every string whose answer equaled the English. A group of smaller defects (failed-check explanation, trial arguments, model recommendations, disconnect traces, fullwidth punctuation) was fixed, and the command line gained helper control commands and a uniform `--json` envelope.

Evidence level: root causes marked "verified" were reproduced or read from artifacts; "unverified" were not measured.

## Fixes

### 1. Heavy project checks hitting the 10-minute limit (30300caf)
- Defect: project, failed-texts, handover and review checks timed out repeatedly, one failure log entry per kind.
- Root cause: unverified. Evidence only: all four started within seconds and hung together against a project with a 105 MB levels file, a 20 MB parked file and about 125 MB of provenance files. The quadratic membership check in the unused-text scan is verified code.
- Change: `heavy` kinds run one at a time in the scheduler; a timeout starts a back-off of 5 minutes doubling to 1 hour (Refresh bypasses it); the unused scan uses a set and prints one progress line per resource.
- Tests: `checks.heavy.test.ts`, `checks.scheduler.test.ts`, `test_health.py`, `test_health_speed.py`.

### 2. Failed project check unexplained; thin failure logs (5fd5da15)
- Defect: the Files card said "The Translate tab shows why" and no tab did; 274 identical "check command timeout" entries carried no cwd, pid, duration or stderr.
- Root cause: verified in the code (fixed sentence names another tab; log entries lacked those fields).
- Change: the failure sentence, named cause, Open Log and Check Again render in the Files card; failure logs carry command, cwd, pid, exit code or signal, duration, last step, stderr tail, memory and disk; time zone offsets on log stamps.
- Tests: `checks.scheduler`, `errorReport`, `engines.controller`, `engines.screen`, `helper.service`, `test_daemon_runner_failure_log.py`, `test_daemon_logging.py`, `test_crash.py`.

### 3. Problems window flood (7220848a)
- Defect: 20,813 findings in one audit, 19,977 of them `script.wrong`, for Greek and Bulgarian files.
- Root cause: verified. `validate/script.py` had no native-script entry for el, bg or ta.
- Change: el, bg and ta mapped to their scripts; the panel merges identical entries and lists at most 25 per file with one roll-up entry naming causes by rule.
- Tests: `test_validate_native_script_el_bg.py`, `problemsPanel.test.ts`.

### 4. English-identical answers parked (46228db3)
- Defect: valid identical answers (Standard, `x{multiplier}`, listed brands) were parked on every run.
- Root cause: verified. The ladder refused any answer equal to the English unless the project listed it.
- Change: exemptions for invariant text, listed terms and short Latin-script answers returned by two separate asks; acceptance stored in `echoes.jsonl`; park rows carry format problem codes.
- Tests: `test_echo_acceptance.py`, `test_engine_ladder.py`, `test_holding_flow.py`, `test_engine_run.py`.

### 5. Fullwidth punctuation (763e4305)
- Defect: Hindi, Bengali, Bulgarian and Greek values held CJK comma, brackets and full stop, refused by the pre-commit garbage gate.
- Root cause: verified (no check or repair existed).
- Change: soft check `script.fullwidth_punct` (ja and zh exempt) and rule repair `normalize_fullwidth_punct`.
- Tests: `test_repair_fullwidth.py`, `test_repair_rules.py`, `test_validate_contract.py`.

### 6. Helper queue blocked on `node.exe` (79052d6d)
- Defect: any running `node.exe` held jobs indefinitely.
- Root cause: verified. Every `node.exe` counted as a build.
- Change: command-line classification (build, test, publish tools only); busy block ends after 5 minutes; wait text names the blocker.
- Tests: `test_daemon_busy_node.py`, `test_daemon_windows.py`, `test_daemon_admission.py`.

### 7. Admission gates blocking for ever (d159de72)
- Defect: jobs held behind python.exe, flipping busy readings and the PC-in-use wait; running jobs paused at 7.8 GB free.
- Root cause: verified in code (all-readings-busy rule, python counted as a build, no cap on PC-in-use, no memory hysteresis).
- Change: 50% busy share, 5-minute caps, python excluded, Run Now skips the busy wait, memory start 8 GB and pause below 5 GB.
- Tests: `test_daemon_busy_node.py`, `test_daemon_reason_text.py`, `test_daemon_wait_text.py`, `test_daemon_admission.py`, `test_daemon_waits.py`.

### 8. Model recommendation by card total (325d9fa9, 64c4265d)
- Defect: an 8 GB card was offered a model needing 6.7 GB, then the load refused it as too big.
- Root cause: partly verified. The pick used total card memory while the load gate needs size plus 0.5 GiB free; the desktop's 1 GiB share is a fixed assumption. The runtime refusal itself was not reproduced (unverified).
- Change: `usable_gb` subtracts desktop share and headroom in `model_pick` and `upgrade`.
- Tests: `test_model_choice.py`, `test_engines_upgrade.py`.

### 9. Disconnect traceback (1944abca)
- Defect: a closed dashboard tab printed a `ConnectionAbortedError` traceback in the helper log.
- Root cause: verified. Response writes in `_Handler._serve` were unguarded.
- Change: connection errors on status, headers and body are logged at debug and dropped.
- Tests: `test_daemon_client_disconnect.py`.

### 10. Trial jobs failing with `unrecognized arguments` (a8b24088)
- Defect: every queued engine trial exited 2.
- Root cause: verified. The runner appended `--i-said-run-it` to a command that does not declare it.
- Change: the flag goes only to Compare Models and the speed test.
- Tests: `test_daemon_child_args.py` (parses each job kind's arguments with the real parsers).

### 11. Command-line coverage (208d2b0c, 0318a700, 866025d0, 46ca4320, 769ce5c2, merges 697c6181, 0c40d259)
- Gap: no headless control of the running helper; no uniform `--json`.
- Change: `daemon jobs`, `daemon logs`, `daemon proposals`; one envelope and exit-code table (`hub/envelope.py`) and `--json` on every hub subcommand and `daemon` command (`lookup` and `mcp` excepted).
- Tests: `test_daemon_cli_control.py`, `test_cli_json.py`, `test_cli_json_flags.py`.
- Analysis: `docs/analysis/cli-and-remote-coverage.md`.

## Hardening

- Echo exemption narrowed (f4ed64a0): an identical answer is accepted without a second ask only for text with no word of two or more letters outside placeholders, invariant terms, listed do-not-translate terms, and strings the project or the echo store already allows. Other answers need two separate asks, a Latin-script language and fewer than three words in the unit asked.
- Echo saved after the write (f4ed64a0): an acceptance is held in process memory and appended to `echoes.jsonl` only once the text is written; a held, refused or stale row drops it.
- `EchoStore` cached (f4ed64a0): one store per file per process; the file is parsed again only when its size or time changes.
- JSON stdout guard (46ca4320): under `--json`, file descriptor 1 is pointed at stderr while the command runs, so child processes and raw writes stay out of the document. `daemon serve --json` prints its document when the helper is up and exits later with the helper's code. `daemon logs` tail reading keeps lines that cross a read-chunk boundary.
- Cap windows (f63de021): a busy-build or PC-in-use wait ends at its cap only when the block shows in the reading at or before the window start or in the first 20% of the window, and in at least 50% of the window's readings. The wait text names the saved cap and idle time. Only a Node script's file name, not its folders, is matched against the never-a-build markers.
- Fullwidth repair (3cc5d87e): `normalize_fullwidth_punct` also repairs fullwidth letters and digits, and a fullwidth colon between digits becomes `:` with no space.
- Pre-commit hook in linked worktrees (8f34ed9c): the staged-index export removes every `GIT_*` variable before `git init`, so the hook no longer fails with `FileNotFoundError`. Test: `test_static_guards_worktree.py`.
- Command-line documentation (769ce5c2): `docs/ENGINES_CLI.md` renamed to `docs/CLI_REFERENCE.md` and extended to the whole command line.

## Open items

- Health-check timeout cause (fix 1): unverified and unmeasured.
- "Model too big" load refusal (fix 8): never found in the logs.
- Extension `contract` test: not loaded, the `typescript` package is missing.
- No real translation run has exercised these changes.
- `_t(` key scan: the changelog and commit 3cc5d87e state it, but the change to `.saropa/translate/config.yaml` is not committed.
- `translate.py engines --help` prints the raw key `engines.data_root.help`.
- An accepted identical answer is held as `english_copy` when the process stops between staging and writing, because the acceptance exists only in memory (`hub/translate/holding.py` `stage`, `recover`). Reproduced with the fake backend's test project.
- A unit with a placeholder, such as `{n} GB` or `{count} ms`, is no longer exempt from the identical-answer rule (`hub/translate/ladder.py` `_echo_exempt`); in a non-Latin language an unchanged answer parks. Exemption result confirmed by a direct call; the park follows from the code.
- A multi-sentence text whose sentences are each under three words can be accepted and remembered as identical to the English (`ladder.py` `_echo_twice` counts words per unit). From the code; not reproduced.
- `--json` with stdout closed raises `AttributeError` (`hub/envelope.py` `_open_real_stdout`). Reproduced.
- `--json` piped to a reader that has closed raises `OSError`, and file descriptor 1 stays on stderr because `restore` fails on flush before `dup2`. Reproduced.
- An unflushed write to `sys.__stdout__` during a `--json` command lands on piped stdout after the document. Reproduced; no such in-process caller was found.
- `FileDescriptorGuardTests` in `test_cli_json.py` is defined after `unittest.main()` and is skipped when the file is run directly. Reproduced.
- The never-a-build markers in `daemon/signals_windows.py` match none of the listed tool names, so they change no result. Checked by a direct comparison.
- `docs/CLI_REFERENCE.md` says `ok` is false on any nonzero exit; `daemon serve --json` reports `ok: true` and can exit nonzero later.
- Repair and finding texts for `script.fullwidth_punct` still say punctuation only, although letters and digits are now covered.

## Extension test result (2026-12-22)

`npx tsc -p .` (free RAM 10.1 GB; no `npm install`) printed `TS2688: Cannot find type definition file for 'node'` (`@types/node` is absent from `extension/node_modules`) and still emitted `out/`; the compiled files were newer than the sources. Results of `node --test` per file (passing tests counted):

| File | Result |
|---|---|
| checks.scheduler | pass, 65 |
| checks.heavy | pass, 9 |
| checks.stop | pass, 14 |
| checks.lock.windows | pass, 6 |
| errorWords.guards | pass, 35 |
| errorReport | pass, 17 |
| engines.controller | pass, 125 |
| engines.screen | pass, 127 |
| helper.service | pass, 13 |
| problemsPanel | pass, 42 |
| contract | fail: the file did not load, `Cannot find module 'typescript'` (required by `extension/tools/l10n.js`; `typescript` is absent from `extension/node_modules`) |

`contract.test.js` produced no assertion results, so the bundle strings it misses are unverified here. Running it needs `typescript` installed in `extension/node_modules`, which was not done.

