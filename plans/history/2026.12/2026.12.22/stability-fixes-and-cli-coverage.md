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

- Echo exemption narrowed (f4ed64a0, amended by e3e8aae9): an identical answer is accepted without a second ask only for text with no word of two or more letters outside placeholders, text made only of placeholders and unit symbols, invariant terms, listed do-not-translate terms, and strings the project or the echo store already allows. Other answers need two separate asks, a Latin-script language and fewer than three words in the whole text, counted before it is cut into lines or sentences.
- Echo saved after the write (f4ed64a0, amended by e3e8aae9): an accepted identical answer is stored with the staged row, so a resumed run honors it, and is appended to `echoes.jsonl` only once the text is written; a held, refused or stale row drops it.
- `EchoStore` cached (f4ed64a0): one store per file per process; the file is parsed again only when its size or time changes.
- JSON stdout guard (46ca4320, completed by 866f731d): under `--json`, file descriptor 1 is pointed at stderr while the command runs, so child processes and raw writes stay out of the document. The guard added in 46ca4320 did not apply under `translate.py`, whose log and crash wrappers replace `sys.stdout`; it applies there from 866f731d. `daemon serve --json` prints its document when the helper is up and exits later with the helper's code. `daemon logs` tail reading keeps lines that cross a read-chunk boundary.
- Cap windows (f63de021): a busy-build or PC-in-use wait ends at its cap only when the block shows in the reading at or before the window start or in the first 20% of the window, and in at least 50% of the window's readings. The wait text names the saved cap and idle time.
- Fullwidth repair (3cc5d87e): `normalize_fullwidth_punct` also repairs fullwidth letters and digits, and a fullwidth colon between digits becomes `:` with no space.
- Pre-commit hook in linked worktrees (8f34ed9c): the staged-index export removes every `GIT_*` variable before `git init`, so the hook no longer fails with `FileNotFoundError`. Test: `test_static_guards_worktree.py`.
- Command-line documentation (769ce5c2): `docs/ENGINES_CLI.md` renamed to `docs/CLI_REFERENCE.md` and extended to the whole command line.

## Later round (d876eb67, e3e8aae9, 8567efc4, 866f731d)

- Build detection (d876eb67): `node.exe` is judged by the script's file name and npm package against one allow list, and watch flags are read per tool. `webpack-cli` and tools behind `node --require` are counted; `npm publish --tag dev`, `npm run build -w` and `jest -w 4` count as builds; `jest --watchAll`, `npm run watch:ts` and `esbuild --watch=forever` do not. The never-a-build script markers are removed.
- Identical answers (e3e8aae9): texts of placeholders and unit symbols (time and binary-size symbols added) are accepted by the ladder and the write gate; a pending acceptance is stored with the row; the under-three-words rule counts the whole text. Rows stored before this change carry no acceptance mark and load unchanged.
- Key scan and help (8567efc4): each Python resource in `.saropa/translate/config.yaml` lists `_t` beside `t`, the only change in the parsed config; `engines.data_root.help` has an English sentence.
- `--json` output (866f731d): a closed reader, a missing stdout and text buffered in `sys.__stdout__` no longer break the single document or leave file descriptor 1 on stderr; the run log receives a copy of the document; a lost document turns success into exit 1; the descriptor guard tests run when the file is run directly; `docs/CLI_REFERENCE.md` describes the `daemon serve` exception.
- Tests run one file at a time with an isolated cache, 130 passing: `test_echo_acceptance.py` (23), `test_holding_flow.py` (14), `test_cli_json.py` (33), `test_keyscan_config.py` (8), `test_engines_commands.py` (35), `test_daemon_busy_node.py` (17).

## Open items

- Health-check timeout cause (fix 1): unverified and unmeasured.
- "Model too big" load refusal (fix 8): never found in the logs.
- Extension `contract` test: cannot load without the `typescript` package.
- No real translation run has exercised these fixes.
- Job controls and build detection have not been tried on the live helper.
- A bare `vitest` counts as a build although it watches, and a direct `vite build` is not detected.
- `npm run -w <workspace> dev` counts as a build: the workspace value is read as the script name (`daemon/signals_windows.py` `node_build_label`). `npm run compile -- -w` also counts. Reproduced by direct calls.
- `vitest --config <file> watch` and `vitest --root <dir> dev` count as builds: the option value is read as the sub-command (`_node_stays_running`). Reproduced by direct calls.
- `webpack server`, `webpack s` and `webpack w` count as builds; only `serve` and `watch` are recognized. Reproduced by direct calls.
- `npm run dev:build`, `serve:build` and `start:prod` are not counted, because the first part of the script name marks them as watchers. Reproduced by direct calls.
- The four command lines above change only how long a queued job waits: a busy-build wait ends at its 5-minute cap.
- Under `--json` in an interactive Windows console, non-ASCII text is shown garbled, because UTF-8 bytes are written to file descriptor 1 (`hub/envelope.py` `_FdWriter`). Reproduced in a code page 437 console. Display only; piped output is UTF-8.
- A crash raised after the `--json` document is written can add a second document, because the direct write does not mark the crash tracker (`hub/crash.py` `run_guarded`). From the code; not reproduced.
- A held row that carries an identical-answer acceptance is judged again after a validator update without it, so it stays held (`hub/translate/holding.py` `recover`). From the code; not reproduced.
- A line or sentence that is rightly identical to the English parks the whole string when the whole text has three or more words (`hub/translate/ladder.py` `_echo_twice`). From the code; not reproduced.
- A unit text wrapped in markup, such as `<b>{n}</b> GB`, is exempt at the write gate but not in the ladder (`_echo_exempt`), so an unchanged answer in a non-Latin language parks. Exemption results confirmed by direct calls; the park follows from the code.
- `{n} kbps`/`Mbps` can still get a soft leftover-English note.
- Commands that print their own JSON (`--format json`, `daemon status|jobs|logs|proposals`) do not have the stdout guard.
- Repair and finding texts for `script.fullwidth_punct` still say punctuation only, although letters and digits are covered.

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

## Review of Try {count} Texts and the merged model tests (2026-12-23)

The review traced commits 02fa860e, d57871ea, be420f3b, aa3d655b, bf367c11, 3240a644 and 06dd36a4. Each defect below shipped in 0.14.0 and is listed under 0.14.1 in the changelog.

Fixed, worst first:

- `run --per-language N` sent released held texts on top of the N. `translate/runner.py` now counts them against the language's cap.
- A try refused by the graphics card lock printed a partial document with every language "stopped", which replaced the earlier result on screen. `cli/try.py` writes the first partial line only inside the lock.
- "Compare with" at 100 texts in one language asked and reported 100 and sent the 60 the sample set holds. The engine status now carries `trial_rows`, and the screen caps the count with it.
- The "stopped" row of a try result gave no next step. The sentence now names the Try button.
- English messages named screens under Setup that are under This PC.

Found and not changed: pressing Add Results to Models when nothing is new removes the Undo line of the earlier import. The behavior predates the reviewed commits.

Checked with no defect found: a try writes no project file, memory, parked, levels or provenance data; the go-ahead gate and the daemon job environment are unchanged; `run` without `--per-language` is unchanged; an Add Results import never replaces a record, so Undo has only added records to remove.

Tests run, by file: `test_try_texts`, `test_engine_run`, `test_engines_commands`, `test_engines_upgrade`, `test_daemon_logging`, `test_held_reasons`, `test_plural_number_hardening`, `test_daemon_child_args`, `test_guard`, the extension unit files covering the changed screens and strings, and `build.py check`.

Unverified: no model, translation or speed run was made; the refusal of `run`, `engines trial` and the benchmark commands without the go-ahead was checked by reading the code, not from a shell; no screen was opened in VS Code; the extension was compiled with another checkout's compiler, which reports unresolved `typescript` and `@vscode/test-electron` in three test files and still emits them.

## Follow-up to the review (2026-12-23)

- Add Results to Models keeps the earlier import's Undo until a new import has stored something (`screens/tabs/benchmark.ts`). Each import of a run now writes its own file of added records, because the tool writes that file before the store. A finished "Undone" line is still cleared by the next press, and pressing Undo removes a note about the import from the card.
- The proof that a try saves nothing now compares the project, the hub folder with the measured model sizes, the cache folder, the default settings folder and the rating store, on pass, fail, refused load and stop. No file is excluded. No defect was found in Try.
- The refusal of `run`, `run --preview`, `engines trial`, `bench_run` and `bench_speed` without the go-ahead is now proved by test, with agent variables removed so that only the go-ahead is missing. One defect: `engines trial` without both model tags read the installed models from the server before refusing; fixed.

Unverified: no model, translation or speed run was made; no screen was opened in VS Code; the extension was compiled with another checkout's compiler.
