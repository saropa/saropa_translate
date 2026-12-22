# Engine page: llama.cpp folder and the larger model's card

The larger model's files and the llama.cpp program defaulted to the hub folder on the system drive, the same model was listed twice on Setup > Engine (once as an Ollama tag, once through llama.cpp), and the page repeated status sentences. The first fix (commits b288b2eb, a29a863c, fb5b044d, ba87e6db, 74c740fe) also left review defects: an install could delete a person's own `bin` folder, a folder change hid downloaded model files, and old-copy cleanup was misreported.

## Finish Report (2026-12-05)

### What was defective and what changed

- **Folders.** Model files and llama.cpp now go in `saropa-llamacpp` inside the model folder Ollama uses (`places.py`), unless a folder is chosen with Choose Folder…; an installed program elsewhere is moved by Move llama.cpp (`relocate.py`: copy, size and sha256 check, build check, then removal of the copied files).
- **One card.** The larger model is listed once, with both ways to run it in one card, the way recommended for this PC first; Setup > Engine says each fact once.
- **Data loss (review a).** With a chosen folder that is not an Ollama model folder, the install renamed its `bin` to `bin.old` and deleted it, so a person's own `bin` was lost. `files.foreign_bin` now detects a `bin` or `bin.old` that is neither empty nor a llama.cpp install; `places.refusal` refuses such a folder (`foreign_bin`), `llamacpp install` refuses before any download, and `sources.install` raises `ForeignBin` before downloading and again before the swap.
- **Closed-header fix (review b).** `llamaFixes` in `dashboard/js/screens/tabs/engines.js` ignored `v.move.warning`, so a failed move or left-over copy read "<name>: " with the step's button. It now uses the move sentence and `v.move.button`, then the not-ready warning, in the card's own order. The extension side builds the view only; no change was needed there for this finding.
- **Lost model files (review c).** After the chosen folder or Ollama's folder changed, files already downloaded were no longer searched and the 30 GB download was offered again. The relocate record now keeps `model_folders`, noted by `llamacpp status`, by `llamacpp download` before its first byte, and by `llamacpp folder` before a change; `places.resolve` searches them with or without a chosen folder.
- **Chosen but not ready (review d).** `enginesLlamacpp.ts` offered Stop Using only when the model was ready, so a chosen model whose files were not found read as merely not downloaded. Stop Using now shows whenever the setting names the model, and a `notReady` warning says the files are not found in the folder, that earlier files stay where they were and Choose Folder… can point at them, with Stop Using as the fix; a missing or old llama.cpp gets the install button as the fix.
- **Leftovers overwritten (review e).** The record held one `leftover` entry, overwritten by the next move or install. It now holds `leftovers` (one entry per folder); an older single entry is read as a list of one; the status reports `leftovers` plus `leftover` (the first); one Remove Old Copy clears every folder.
- **Garbled paths (review f).** The running-server guard decoded PowerShell output in the wrong code page, so a non-ASCII path never matched. PowerShell now writes UTF-8, Python decodes UTF-8, and a path that does not decode reads as unreadable, which blocks.
- **Cleanup wording (review g).** Remove Old Copy reported "moved" or "not moved" and named a terminal command. Cleanup has its own codes (`cleaned`, `clean_running`, `clean_processes_unknown`, `clean_kept`) whose sentences name Remove Old Copy; `llamacpp.move.leftover` names it too.

### Tests run

- `scripts/.shared/hub/tests/test_llamacpp_setup.py`: 42 tests, 42 passed (new: foreign `bin`/`bin.old` refusal and install, files found after folder changes, status notes model folders, later move keeps earlier leftovers, cleanup codes and sentences, older single-leftover record, UTF-8 process paths; one updated assertion: after Choose Folder the status finds the downloaded files where they are).
- `test_llamacpp.py` 31 passed; `test_llamacpp_bench.py` 7 passed; `test_write_source_scan.py` 4 passed; `test_strings_fragments.py` 7 passed (each in its own process, isolated cache).
- Extension (`npx tsc -p .` clean, then `node --test` per file): `engines.llamacpp` 16/16, `engines.screen` 75/75, `strings.keys` 1/1, `screens.kit` 83/83, `style.guards` 40/40, `engines.controller` 90/90, `benchmark.trial` 13/13, `inventory` 20/20.
- `scripts/build.py check`: syntax, US spelling and changelog passed.

### Unverified

- No real VS Code window view of the changed card; the rendering is tested through the dashboard's fake DOM only.
- Move and cleanup failure paths are tested with fakes (process lister, unlink, copy) and temporary folders only.
- The new sentences have no Arabic or French text yet (English fallback).
- Whether Ollama leaves a `saropa-llamacpp` subfolder inside its model folder alone in every version.
- The real PowerShell UTF-8 output on a non-ASCII path is not run in a test; only the parsing is.

### Facts on this PC

- The installed llama.cpp (56 files) was moved to `F:\Ollama\saropa-llamacpp\bin` with matching hashes.
- The installed extension 0.6.3 bundles an older tool without this logic.

## Finish Report: hardening pass (2026-12-05)

### What changed

- **Staging folders (data loss).** `files.foreign_bin` checked only `bin` and `bin.old`, while `bin.new` (install) and `bin.moving` (move) were deleted as the tool's own whoever made them. The tool now writes a marker file (`files.STAGING_MARKER`, `.saropa-llamacpp-staging`) into each staging folder it makes (`files.mark_staging`) and removes it once the folder becomes `bin` (`files.unmark`). `files.staging_is_ours` accepts a missing, empty or marked folder only; `foreign_bin` now refuses an unmarked, non-empty `bin.new` or `bin.moving`. Choose Folder (`places.refusal`, now checked in the folder the program would go to, `saropa-llamacpp` for an Ollama folder), Install (`sources.install`, before the download and again before clearing `bin.new`) and Move (`relocate._move`, code `occupied`, nothing deleted) refuse it. The `occupied` sentence names Move llama.cpp instead of a terminal command.
- **Remembered model folders.** `relocate.present_model_folders` skips a noted folder that is gone or on a drive not present (one existence check per drive, then per folder; nothing written), and `places.resolve` searches only those. `relocate.remember_models` drops gone folders at its next write; a folder on an absent drive is kept, so its files are found again when the drive returns. A skipped entry never reaches the status, so it never shows as a warning.
- **Files used from an older folder.** The status adds `target` (where new model files go) and `files_elsewhere` (the chosen quant's files, or a started download, are used from another folder). With a chosen folder the card (`enginesLlamacpp.ts` `elsewhere`, drawn in `dashboard/js/screens/tabs/engines.js`) says once which folder the files are used from (`engines.llamacpp.files_elsewhere` / `download_elsewhere`), drops the model folder line so the path is not repeated, is a warning, and has Choose Folder… and Use Default Folder as the fix in the same card; with Models closed the same sentence shows with Choose Folder…. The CLI text status says it too (`llamacpp.status.files_elsewhere`).
- **Read-only status.** `llamacpp status` no longer writes the relocate record. Model folders are noted by `download` (before the first byte), `folder` (before a change) and now `move`.
- **Docs and tracking.** `docs/CLI_REFERENCE.md` (status fields, read-only status, staging marker, refusal and pruning rules), CHANGELOG Fixed bullets updated and one Internal bullet; `test_write_source_scan.py` lists `files.py` as a non-catalog writer (the marker file).

### Warnings on the touched card and their fixes

- Drive not NVMe or without room: Choose Folder….
- Files used from another folder than the chosen one: Choose Folder… / Use Default Folder.
- Chosen but not ready: the install step or Stop Using.
- Failed move: Move llama.cpp. Old copy left: Remove Old Copy.
- Failed step: its button again, else Open Log.

### Tests run

- `scripts/.shared/hub/tests/test_llamacpp_setup.py`: 47 tests, 47 passed (new: install refuses an unmarked `bin.new`/`bin.moving` with no request and keeps its files; install clears its own marked staging and leaves no marker in `bin`; refusal of unmarked staging in a chosen folder and in an Ollama folder's subfolder, marked allowed; move refuses an unmarked staging folder as `occupied` and clears a marked one; gone and unplugged model folders skipped, the read writes nothing, a write drops only the gone one; status writes no record and `move` notes model folders; status reports `files_elsewhere` and `target` after Choose Folder, in JSON and text. Replaced: the test that expected the status to note model folders).
- `test_llamacpp.py` 31 passed; `test_llamacpp_bench.py` 7 passed; `test_write_source_scan.py` 4 passed (after listing the marker writer; it failed once before); `test_strings_fragments.py` 7 passed (each in its own process, isolated cache).
- Extension (`npx tsc -p .` clean, then `node --test` per file): `engines.llamacpp` 17/17, `engines.screen` 75/75, `strings.keys` 1/1, `screens.kit` 83/83, `style.guards` 40/40, `engines.controller` 90/90, `inventory` 20/20.
- `scripts/build.py check`: syntax, US spelling and changelog passed.

### Unverified

- No real VS Code window view of the new warning; rendering is tested through the dashboard's fake DOM only.
- The absent-drive case is tested with a replaced drive check, not a real unplugged drive; a disconnected network share may still wait on its existence check.
- The new sentences have no Arabic or French text yet (English fallback).

### Remaining weak points

- A `bin.new` or `bin.moving` left by an older version of the tool (no marker, not empty) is now refused until a person empties it; the refusal names the folder but no button clears it.
- Model files downloaded by an older version and never noted, in a folder Ollama no longer names, are found only if that folder is chosen again.
- A person's file inside a staging folder that already carries the tool's marker is deleted with it.
- `files_elsewhere` is a warning for as long as the person keeps using the older copy; there is no way to accept that folder other than choosing it.
- Pruning on a present drive treats a folder that is briefly unreadable (permissions, sync tools) as gone and drops it at the next write.

## Finish Report: review findings (2026-12-05)

### What changed

- **Record write after the rename (finding 1).** `relocate._move` kept the record write in the same `try` as the copy, after `staging.replace(destination)`, so a refused write reported `failed` ("still works where it is") while the verified copy was already `bin` at the destination and the old copy was neither removed nor listed. The copy, build check, rmdir and rename now end their `try` at the rename; the note is written by `_note_moved`, which returns the refusal instead of raising. A refused note goes to `_unnoted`, which renames `bin` back to the still-marked staging folder and deletes it, so `failed` is true again (old install whole, nothing at the destination). If even the rename back is refused, the new copy stays the program (`places` looks in the target first), the old files are removed as after any move, and the result is `moved` or `leftover`, not recorded. `discard` now swallows a refused write after the removal: the note written before it already names the new folder and lists the old names, and `leftover_entries` reads only the names still on disk, so the move reports `moved` instead of escaping to `move()` as `failed`.
- **Remove Old Copy while llama.cpp is elsewhere (finding 2).** `moveFor` in `extension/src/screens/tabs/enginesLlamacpp.ts` offered Remove Old Copy whenever `leftover` was set; with `elsewhere` true its click ran `llamacpp move`, which copied the program. The leftover warning now shows only when `elsewhere` is false; before that the card offers Move llama.cpp (or the recorded failed move with that button), and after the move the old copies come back with Remove Old Copy. The `llamaMove` op guard uses the same `moveFor`, so a stale click follows the same rule.
- **Folder change whose move failed (finding 3).** `llamacpp folder --set/--default` exited 0 after a failed program move. Its JSON adds `ok` (and `recorded` beside `move`); a failed move exits 2 for a refusal and 1 for a failure, the same split as `move` (shared tuple `_MOVE_REFUSED`), and text form prints the sentence to stderr. `saveFolder` in the extension reads the JSON: a failure the tool recorded comes back with the status as a warning with Move llama.cpp or Remove Old Copy, so the card adds no line; an unrecorded one is said in the card with the tool's sentence, and the status offers Move llama.cpp beside it.
- **Step in the failure detail (finding 4).** `failed` details start with the step under way: `STEP_CLEAR`, `STEP_COPY`, `STEP_BUILD`, `STEP_RMDIR`, `STEP_REPLACE`, `STEP_RECORD`.
- **Docs and tracking.** `docs/CLI_REFERENCE.md` (`folder` JSON `ok`/`recorded` and exit codes, step-prefixed details, rollback), two CHANGELOG Fixed bullets extended (one line each).

### Warnings on the touched card and their fixes

- Failed move (recorded): Move llama.cpp. Failed move after a folder change (not recorded): the tool's sentence in the card, with Move llama.cpp offered by the status.
- Old copy left: Remove Old Copy, once llama.cpp is in its folder; before that, Move llama.cpp.
- Drive, room, files elsewhere, chosen but not ready: unchanged (Choose Folder…, Use Default Folder, install step, Stop Using).

### Tests run

- `scripts/.shared/hub/tests/test_llamacpp_setup.py`: 51 tests, 51 passed (new: failure detail names the copy and the rename step; a refused record after the rename takes it back, `failed`, old install whole, nothing at the destination, next move succeeds; record and rename back both refused keeps the new copy, removes the old, `moved`, not recorded; a refused write after the removal is still `moved` with no listed leftovers. Extended: `folder --set` with a move that cannot run returns exit 2, `ok` false, `move` and `recorded`; with a damaged copy exit 1 and the step on stderr; with nothing to move `ok` true, exit 0).
- `test_write_source_scan.py`: 4 passed. Each file in its own process, isolated cache.
- Extension (`npx tsc -p .` clean, then `node --test` per file): `engines.llamacpp` 19/19 (new: Remove Old Copy only once in place; folder change move failure said in the card unless recorded), `engines.screen` 75/75.
- `scripts/build.py check`: syntax, US spelling and changelog passed.

### Unverified

- No real VS Code window view of the new card line after a failed folder-change move.
- The rename-back path is tested with a replaced `Path.replace` and `save`, not a real read-only hub folder or a held `bin`.

### Remaining weak points

- The step names in a `failed` detail are English constants in `relocate.py`, not catalog keys; the extension shows them as the tool sends them.
- When both the record write and the rename back fail, the record still names the old folder and the result is not recorded; the program is found only because `places` checks the target first.
- An unrecorded failed move after a folder change shows the tool's sentence, which for `busy`, `room` and `failed` still names `translate.py llamacpp move` rather than the card's Move llama.cpp button.
- While llama.cpp is elsewhere, old copies from earlier moves are not mentioned until the move is done.
- `discard` swallowing a refused write leaves a cleanup's earlier `error` in the record uncleared.
