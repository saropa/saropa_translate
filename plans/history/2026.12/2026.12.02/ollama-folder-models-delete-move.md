# Ollama folders: models listed, checked models deleted or moved, refused deletes fixed

Owner report: Setup > Engines > Free up disk space > "Ollama folders on this PC" showed only `D:\Ollama\models - 26.2 GB, 27 files (not in use)`; repeated Delete clicks did not remove it and the card did not say what it held.

## Cause of the failed deletes (evidence)

- The hub event log (`%LOCALAPPDATA%\saropa-translate\reports\20261201_saropa_translate.log`) has two refusals at 22:53:49 and 22:54:10: `engines.blobs.refused {"code": "active_store", "detail": "D:\\Ollama\\models"}`.
- `_protected_stores` used `active_store.all_named()`, which appended this process's raw `OLLAMA_MODELS`. The hub runs with the VS Code window's environment, which still held `D:\Ollama\models`; the saved user variable is `F:\Ollama` and every server log names `F:\Ollama`. So the scan (server log) called D "not in use" while the delete guard called it "the store Ollama uses".
- Fix: `all_named` and `resolve` read the saved user and machine values from the registry and count the process value only when neither is set (same rule as `gaps.env_models_in_force`). Read-only check on this PC with `OLLAMA_MODELS=D:\Ollama\models` in the process: `all_named` now returns only `F:\Ollama`.
- Folder reappearing: unverified. The same log shows `engines.ollama.start` at 22:55 and 22:57 launching `D:\Ollama\ollama app.exe` with the stale environment; all six server logs name `F:\Ollama`, so no evidence that start used D. The three places that start Ollama (`commands.detached_starter`, `setup.live.SubprocessRunner.spawn`, `qwen_engine._daemon_popen_kwargs`) now pass the saved `OLLAMA_*` values (`active_store.live_ollama_env`).

## What changed

- `hub/engines/store_models.py` (new): models per folder from manifests (hf.co included; `ollama.com` and `registry.ollama.ai` manifests of one model are one row); delete of chosen models keeping shared blobs; move with size and sha256 check, free-space check, skip of valid blobs already present, manifest conflict refusal unless `--replace`, source removed only after the model is verified; leftovers retry; Windows Restart Manager lookup of programs holding files; closing only a clicked pid that holds the files now, never the editor, Python or Windows processes; read-only files retried.
- `hub/engines/blobs.py`: store rows carry `models`; manifest lists (manifests-v2) are followed, so the unused-files scan no longer lists a listed manifest blob or its weights; whole-folder guards refuse a folder that is a link or a model folder holding program files; failures carry path and reason.
- `hub/cli/engines.py`: `--model`, `--leftovers`, `--replace`, `--close-pid`; scan marks `only_here`; summaries say what went, what remains, why, and who holds the files.
- `hub/pc_profile/active_store.py`: saved-scope reading, `env_folders_in_force`, `live_ollama_env`.
- Extension `enginesBlobs.ts` and dashboard `engines.js`: per-folder model list, native checkboxes with All models, Delete N Models / Move N Models confirmed in place, Move to select (folder Ollama uses first, Other folder… opens the picker), row verdicts with Try Again, Close (program) and Try Again, Replace and Move, Remove Leftover Files.
- Strings: hub `engines.json`, `dashboard/strings/engines.en.json`, `extension/l10n/bundle.l10n.json`. Docs: `docs/ENGINES_CLI.md`.

## Warnings on this card and their fixes

- Checked model in use that no other folder holds: sentence "Uncheck it to keep it, or move it to the folder Ollama uses", with the checkbox and Move button in the same row.
- Failed model delete or move: the tool's sentence (what went, what remains, why) plus Try Again; Close (program) and Try Again for each closable holder (up to two); "Close (names) yourself, then click Try Again." for holders that cannot be closed from here; Replace and Move for a different copy at the destination; Remove Leftover Files when the models arrived but source files stayed.
- Refusals no retry can clear (folder in use, link, program files, unreadable manifest, model not listed): the tool's sentence plus "Run Find Unused Ollama Files again, or open the log." with the Find button in the card.
- Existing warnings unchanged: download running / unreadable manifest sentences, part-level failure with the same Find line, Undo Move refusals with their own fix sentences.
- The model lists themselves are neutral information (no icon, no level).

## Tests run

- `test_store_models.py` 28 passed (temp folders only; fake holders and process ends; scopes passed in, registry not read).
- `test_engines_blobs.py` 144, `test_engines_commands.py` 23, `test_setup_prereqs.py` 28, `test_setup_restart.py` 29, `test_setup_stale_process_store.py` 10, `test_pcprofile_probes.py` 25, `test_setup_store_safety.py` 30 (1 skipped), `test_write_source_scan.py` 4, `test_l10n_t.py` 23, `test_l10n_hardcoded.py` 11, `test_cli_json_flags.py` 24: all passed.
- Extension: `engines.blobs` 48, plus `strings.keys`, `engines.screen`, `style.guards` (144 total in that run), `screens.kit` and `pluralPreview` (76): all passed. `tsc` reports errors only in files outside this change.
- Read-only on this PC: the D folder lists hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M, qwen2.5:7b, qwen3.5:4b, qwen3.5:9b, qwen3:8b; F lists qwen3.5:9b, qwen3:8b; orphan scans of both report 0. Nothing was deleted or moved.

## Unverified

- Rendering and clicks in a live VS Code window (checkboxes, select, armed buttons, row verdicts).
- Restart Manager lookup and closing a real program; covered by fakes only.
- A real delete or move of D:\Ollama\models (not run).
- Why the folder reappeared earlier.
