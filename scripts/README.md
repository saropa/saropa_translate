# scripts

Two entry points plus this README; everything else lives in `.shared/` (Saropa convention, as in
`contacts/scripts/.shared`). `.shared` is not a package name, so the entry points add the folder to
`sys.path` and modules import flat.

| Entry point | For |
|---|---|
| `translate.py` | The translation tools: validators, engine status, models, storage profiling, benchmark, engine API keys, PC setup check, hub status, audit, scan, findings, doctor, settings, setup and key scan |
| `build.py` | The project build: static checks, then unit tests |

## build.py

```
py -3 scripts/build.py                    # numbered menu on a console; full build otherwise
py -3 scripts/build.py full [suite ...]   # checks, then tests (default)
py -3 scripts/build.py check              # static checks only
py -3 scripts/build.py test [suite ...]   # unit tests only
```

| Step | Does | Gate |
|---|---|---|
| `check` | Parse all scripts, US spelling scan, changelog section count | none (static) |
| `test` | Unit tests (suites `tooling`, `i18n`, `bench`, `hub`, `models`; default all) with cache isolation | isolation env |

A full build stops at the first failing step and prints a summary (pass, fail or skipped per step,
seconds). Exit codes: 0 passed, 1 checks failed, 2 usage error, 3 tests failed. With no arguments and
no interactive console the full build runs without asking. It publishes nothing, commits nothing and
runs no translation or model.

## translate.py

```
py -3 scripts/translate.py                      # numbered menu (interactive console only)
py -3 scripts/translate.py <command> [args...]  # run one command
py -3 scripts/translate.py <command> --help     # that command's own flags
py -3 scripts/translate.py --help               # list the commands
```

Arguments after the command name reach the command unchanged, and its exit code is the entry point's
exit code. With no arguments and no interactive console (a pipe, a scheduler, CI), the usage text is
printed and the exit code is 2. The menu sets no environment variable and opens no gate. Owner ruling
R3: `translate.py` with no command opens this menu; the read-only status is `translate.py status`.

| Command | Does | Gate |
|---|---|---|
| `verify_locales` | Catalog audit of a target | target |
| `check_locale_garbage` | Garbage-value scan of a target | target |
| `bad_translations` | Mechanically wrong translations; `--check`, `--purge` | target |
| `coverage_report` | Per-locale coverage; `--readme` writes the target's README | target |
| `semantic_check` | Embedding-based meaning drift (Ollama bge-m3) | owner go-ahead + target |
| `qwen_status` | Read-only Qwen/Ollama status and orphan report | none |
| `nllb_status` | NLLB status; `--setup`/`--probe` | owner go-ahead for setup/probe |
| `models` | Model license table, `learn` (local files), `fetch-license` (explicit network), `choose`/`selection` | none; runs no model |
| `profile_storage` | Profile candidate folders; recommend where engines and the cache go | none; moves nothing |
| `bench_run` | Benchmark E1 (plan 5.7, 5.9); `--dry-run` prints every request and contacts nothing | real run: no agent env vars + `--i-said-run-it` + owner go-ahead |
| `bench_blind_export` | Blind judge and native-review CSVs from a run folder | none (offline) |
| `bench_report` | Report against the E1 pass criteria | none (offline) |
| `bench_rescore` | Re-score a run folder with the hub validators into a new run folder; `rescore_changes.jsonl` lists flipped verdicts (WS15 task 7) | none (offline) |
| `keys` | Engine API keys: `list`, `set ENGINE` (hidden prompt, typed twice), `delete ENGINE`, `--file PATH`; a key on the command line is refused unechoed (the former `scripts/keys.py`) | none; never prints a key |
| `pc_profile` | Read-only PC setup check (C14): hardware, Ollama, model stores and setup gaps; `--json`, `--gaps`, `--show`, `--write` saves `profile.json` in the per-user app data folder; exit 1 on an error gap, 2 with no stored profile for `--show` (the former `scripts/pc_profile.py`) | none; never runs or contacts Ollama |
| `daemon` | Background daemon (WS11): `serve` runs the job queue, writes `status.json` and serves the live dashboard on 127.0.0.1 only with a per-session token; `open` gives a new one-time dashboard link; `status` prints the status file | none; runs no model (jobs wait for the WS10 engine) |
| `status` | Hub status: registered projects and the last audit | none (read only) |
| `audit` | Read-only audit of a project; writes the C5 audit JSON | none; no model, no daemon |
| `scan` | On-demand scan of a project's values | none; no model, no daemon |
| `findings` | List findings from the last audit (`--format` md, csv or json) | none (read only) |
| `doctor` | Config check of a project (WS06 rules); exits 1 on any finding | none (read only) |
| `settings` | Hub settings: `show`, `set`, `history` (C15) | `set` writes hub settings files only |
| `setup` | Setup check from the stored PC profile (WS22): `check [--json]`, `fix ITEM --preview`, `fix ITEM` | `fix` applies only after a typed `yes` on a console |
| `report` | Report from an audit file: `--format` html, md, csv or json into `--out` (WS08) | none; writes into `--out` only |
| `keyscan` | Two-way key scan: `scan` (md, csv, json) and `remove` (preview, then a typed yes) (C17) | `remove` writes translated values through the C6 write path, approved projects only |
| `run` (alias `translate`) | Translate a project's strings through the local model (WS10): estimate first, `--dry-run` contacts nothing; replaces the retired legacy `run` port | real run: owner go-ahead, no agent env vars; writes through `commit_value` with a backup |

The command list, its order and the help text come from the `COMMANDS` table in `translate.py`;
change both together. The hub rows (`status` and every row after it; `status` to `settings` are the former `scripts/saropa_translate.py`) run `.shared/hub/cli/` through `hub.cli.main`; their global options `--settings-dir DIR` and `--ui-locale TAG` may follow the command name.

## Where the code is

- `.shared/commands/cmd_<name>.py`: commands with their own code (`cmd_check.py`, `cmd_test.py` for
  `build.py`; `cmd_keys.py` for `keys`, `cmd_pc_profile.py` for `pc_profile`, `cmd_daemon.py` for `daemon`, and the three `cmd_bench_*.py`). The `cmd_` prefix keeps
  them from shadowing a library module of the same name.
- `.shared/entry_console.py`: console detection and argument splitting shared by both menus.
- `.shared/i18n/`: the pipeline modules the target commands run (`qwen_status` runs `qwen_engine.py`,
  `nllb_status` runs `nllb_engine.py`).
- `.shared/hub/models/models_cli.py` (`models`) and `.shared/hub/storage.py` (`profile_storage`).
- `.shared/hub/cli/`: the hub subcommand modules (`status`, `audit`, `scan`, `findings`, `doctor`, `settings`, `setup`, `keyscan`, `report`); a new module there also needs a row in `translate.py`.
- `.shared/hub/pc_profile/`: the probes and gap rules behind `pc_profile`.

Tests load `translate.py` and `build.py` with bytecode writing off, and `build.py` runs its steps with
`-B`, so no `__pycache__` folder appears at the `scripts/` root.
- `.shared/hooks/`: git hook helpers (spelling, secret scan, changelog), run by `../.githooks/pre-commit`.

## Environment

- `SAROPA_TRANSLATE_TARGET`: consumer extension root (holds `package.nls.json`).
- `SAROPA_TRANSLATE_OWNER_GO=run-it`: owner's per-run go-ahead for model/MT actions.
- `SAROPA_TRANSLATE_CACHE_DIR`: MT cache folder override.
- `SAROPA_TRANSLATE_SETTINGS_DIR`: per-machine settings root for the model choice and learned licenses (default `%LOCALAPPDATA%\saropa-translate`).
- `SAROPA_TRANSLATE_PROTECTED`: extra protected roots (saropa_lints is always protected).

Details: `.shared/i18n/target_paths.py`, `../docs/PROVENANCE.md`.
