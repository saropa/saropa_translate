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
- Strings: hub `engines.json`, `dashboard/strings/engines.en.json`, `extension/l10n/bundle.l10n.json`. Docs: `docs/CLI_REFERENCE.md`.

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

## Finish Report (2026-12-02)

Scope: Python hub, dashboard and VS Code extension. A review of commit e0b6fc8 found defects in per-model delete and move; the ones below are fixed.

### Defects fixed

- All models checked: the whole-folder delete removed blobs before manifests and reported every model as deleted. `blobs.delete_store` now removes manifest folders first, keeps the blobs of any manifest that stays, and `store_models.delete_models` reports surviving models in `remaining_models`.
- Manifest lists: a listed child manifest that was locked, denied or damaged was skipped, leaving its weights counted as unused. `blobs.manifest_digests` now raises, which marks the folder unreadable.
- Blobs named by a manifest-folder file at another path depth were not counted by model delete, move or leftovers removal.
- Leftovers removal never retried a metadata file whose blob was already gone.
- Move: source files left behind exited as success with no row buttons; a model whose source manifest stayed was reported moved; destination blobs were not looked at again before the source was removed; a link at the destination counted as an existing copy; `copied_bytes` included failed copies.
- A folder with one damaged manifest offered only per-model buttons, which are always refused. It now keeps whole-folder Move and Delete, with a neutral sentence.
- Row retries dropped `--replace`; `overlaps_active` offered a retry that could not succeed; `trash_unavailable` offered an identical retry. The next Delete click now asks about a permanent delete.
- The unused-file origin preview did not follow manifest lists.
- The changelog held a drive path that failed the changelog check.

### Left open

- A model move writes no Undo Move record, so a folder with listed models has no Undo after Move (the earlier whole-folder move into an empty folder had one).
- Leftovers removal takes every blob no model in the folder names, including ones that were unused before the failed run; the button does not say so.
- `--close-pid` closes programs before the destination checks of a move run.
- A folder where only metadata files remain is not listed by the scan, so its leftovers retry is refused.
- The in-use warning joins two tags into a singular sentence.

### Warnings on the card and their fixes

Unchanged from the list above. The unreadable-list sentence is neutral information with Move and Delete in the same row. The Recycle Bin refusal row says to click Delete again; the button is in the same row.

### Tests

- `test_store_models.py` 37 passed; `test_engines_blobs.py` 144, `test_engines_commands.py` 23, `test_write_source_scan.py` 4, `test_l10n_t.py` 23, `test_l10n_hardcoded.py` 11, `test_cli_json_flags.py` 24 passed. Temp folders only.
- Extension: `tsc -p .` clean; `engines.blobs`, `strings.keys`, `engines.screen`, `style.guards`, `screens.kit`, `pluralPreview`: 223 passed, 0 failed.
- `scripts/build.py check`: passed (syntax, US spelling, changelog)
- Not run: any real delete, move or program close; a live VS Code window.

No bug file is closed by this work.

## Finish Report (2026-12-02), hardening pass

Scope: Python hub, dashboard and VS Code extension. The open risks of the review above were hardened; a second review of the changes found further defects, fixed in the same pass.

### Changes

- Leftover retries remove only the files recorded by a failed run (`models/leftovers.json`), only while no model names them. `--leftovers` without a record is refused. Records survive later runs until their files are gone; the scan reports them per folder and the row offers Remove Leftover Files, confirmed in place. A move never removes files a failed delete left. The chosen models are handled before the leftover step, so a refusal changes nothing.
- A move hashes each destination copy immediately before removing its original; a mismatch keeps the original, lists the model again and Try Again recopies. A copy that is a link or resolves to the source is rejected. A blob already moved is accepted from the destination on retry. Files retained because a source file list became unreadable are reported.
- Before any program is closed the run's refusals are checked: folder guard, models, other-layout manifests, destination links, project, write access, conflicts, free space, Recycle Bin room.
- `--close-pid` sends a normal close request only. `--force-close-pid` ends the program and is offered only after a normal close was ignored, behind a second confirming click and a sentence saying unsaved work can be lost.
- Hashing at the destination and before removal reports progress as done of total.
- A Recycle Bin refusal carries its reason; a partial refusal reports only files still on disk; the next question asks about a permanent delete.
- Constraint: manifests are expected at host/namespace/repo/tag. Blobs named by a file at another depth are never removed by a model change; an unreadable one, or a present manifest-list entry that is not a manifest, blocks model changes and unused-file cleanup. Whole-folder Move and Delete stay available and take everything.
- Temp copies are recorded before they are written (`models/unfinished_copies.json`, process id and start time). Half copies of a canceled move are removed by Remove Unfinished Copies (`engines blobs --clean-copies`).
- Destination refusals have their own ids and say to choose another folder. A folder holding only metadata can be retried from its row. The in-use warning has a plural form and covers a folder with an unreadable list.

### Warnings on the card and their fixes

- In-use model only in this folder: checkbox and Move in the row; for an unreadable folder, the Move button in the row.
- Failed model run: row buttons, or one sentence naming the act (choose another folder, click Delete again, close or remove the named file, run the scan).
- Blocked scan (partial files): existing sentence and scan button; Remove Unfinished Copies when the tool's own copies are the cause.
- Leftover files, unfinished copies, unreadable list note: neutral text with their buttons.

### Left open

- A model move writes no Undo Move record.
- A folder holding only metadata is not listed after a new scan, so its retry exists only on the row before that.
- The blocked-scan sentence for partial files still speaks of a download when the cause is a stopped move.

### Tests

- `test_store_models.py` 56 passed; `test_engines_blobs.py` 144, `test_engines_commands.py` 23, `test_write_source_scan.py` 4, `test_l10n_t.py` 23, `test_l10n_hardcoded.py` 11, `test_cli_json_flags.py` 24 passed. Temp folders only; holders and process ends faked.
- Extension: `tsc -p .` clean; the six affected test files, 227 passed, 0 failed.
- `scripts/build.py check`: passed.
- Not run: any real delete, move, program close or Recycle Bin send; a live VS Code window.

No bug file is closed by this work.

## Finish Report (2026-12-02), independent review and close-out

Scope: Python hub, VS Code extension. An independent review of the feature; work was closed out on the owner's instruction (no further hardening).

### Changes

- One change at a time: every changing `engines blobs` mode (delete, move, model runs, leftovers, Undo Move, Remove Unfinished Copies) takes an operating-system lock on `models/model_folders.lock` (`blobs.changing_folders`; `msvcrt.locking` on Windows, `flock` elsewhere). The system releases it when the process ends, crash included. A second run is refused with `folders_busy` ("Wait until it ends, then try again"); the row offers Try Again, the card-level buttons stay in place. Scan, Ignore and Use do not wait for it.
- A folder holding only a failed run's metadata files stays listed after a rescan: `blobs.discover(keep=...)` takes folders from `store_models.leftover_folders`; such a row carries `leftovers_only` and offers only Remove Leftover Files and Ignore (whole Move, Delete and Use would be refused).
- Blocked scan: when every partial file in the store is a recorded copy of this tool, `blocked` is `copies` (sentence points to Remove Unfinished Copies, button in the same card) or `moving` (a move is still writing). A refusal for the same cause is `busy_copies` (sentence names Find, then Remove Unfinished Copies; no Try Again that would be refused again) or `busy_moving`.
- Defect fixed: with every model checked, the pre-close Recycle Bin check asked for the listed model sizes, while the whole-folder delete asks for the whole folder; a program could be closed and the run then refused. It now asks for the whole folder.
- Defect fixed: the leftovers record key was lower-cased on every platform, so on macOS and Linux two folders differing only in case shared one record and the key was not a usable path. Windows keys are unchanged.
- Scan no longer fails when a leftover file vanishes while being measured.

### Warnings on the card and their fixes

- In-use model only in this folder: checkbox and Move in the row; unreadable folder: Move in the row.
- Failed model run: Try Again, Close (program) and Try Again, Force Close (program) and Try Again (confirming click, cost sentence), Replace and Move, Remove Leftover Files, Delete Leftover Files for Good; or one sentence naming the act (choose another folder, click Delete again, close or remove the named file, run the scan).
- `folders_busy`, `busy_moving`: Try Again in the row. `busy_copies`: the tool's sentence names Find Unused Ollama Files and Remove Unfinished Copies, both in the card.
- Blocked scan: `partial`/`recent` sentence with Find; `copies` sentence with Remove Unfinished Copies; `moving` sentence with Find; `unreadable` sentence.
- Leftover files, unfinished copies, unreadable list note: neutral text with their buttons.

### Left open

- A model move writes no Undo Move record.
- A temp manifest (`<tag>.moving`) left by a run killed during a manifest write is at model depth: it lists as a model, and if half-written it blocks changes with the unreadable-manifest sentence, whose fix (close Ollama) does not clear it; Remove Unfinished Copies does.
- A whole-folder delete refusal has no Close (program) button (only model runs carry holders).

### Tests

- `test_store_models.py` 63 passed (7 new: lock refusal, lock left by an ended run, scan during a change, metadata-only folder kept then dropped, stopped-move scan sentence, `busy_copies` refusal, whole-folder bin check).
- `test_engines_blobs.py`, `test_engines_commands.py`, `test_write_source_scan.py`, `test_l10n_t.py`, `test_l10n_hardcoded.py`, `test_cli_json_flags.py`: 229 passed. Temp folders only; holders, process ends and process liveness faked.
- Extension: `tsc -p .` clean; `engines.blobs`, `strings.keys`, `engines.screen`, `style.guards`, `screens.kit`, `pluralPreview`: 230 passed, 0 failed (3 new).

### Unverified

- Any real delete, move, program close or Recycle Bin send; a live VS Code window; two real hub processes contending for the lock (covered by two handles in one process).

No bug file is closed by this work.
