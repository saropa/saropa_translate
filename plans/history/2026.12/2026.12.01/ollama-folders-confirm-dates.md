# Ollama folders list: in-place confirm, folder dates, disk labels

The Ollama folders list on Setup > Engines confirms Move, Delete, Ignore and Use This Folder for Ollama on the clicked button, shows each folder's created and updated days with a disk label per platform, and no longer renders a raw string key. A review of the change found six defects, all fixed and covered by tests.

## Report

### Defect

- The button label `engines.blobs.trash_confirm` rendered as a raw key because the key was absent from `dashboard/strings/engines.en.json`; the permanent-delete sentences were also absent.
- Review of the change found: a confirm button armed without a one-click token (the confirmed click only refreshed, silently); document-level Escape and click-elsewhere listeners that could outlive the part and send `blobsCancel` for nothing; Windows creation time read from `st_ctime` only (documented to change meaning from Python 3.12); a network (UNC) folder labeled `drive \\server\share`; a second stat pass over every file to compute the Updated day; a string-key test whose pattern omitted `text`, `detail`, `word` and `fixText` although its comment named `text:`; a redundant branch in the Ignore handler; a fallback test that never exercised the fallback on Windows.

### What changed

- `extension/src/screens/tabs/enginesBlobs.ts`: Move, Delete, Remove become in-place confirm buttons (key `engines.blobs.sure`); Ignore and Use ask first through host state. A button with no token stays unarmed. The Ignore handler settles once.
- `dashboard/js/screens/tabs/engines.js`: armed-button rendering, Escape and outside-click disarm; the listeners act only while an armed button is on screen.
- `dashboard/strings/engines.en.json`: missing strings added, unused confirm keys dropped.
- `scripts/.shared/hub/engines/blobs.py`: store rows carry `created`, `updated` and `where`; one stat per file (`_walk`); `folder_created` tries `st_birthtime` first, then `st_ctime` on Windows, then the modification time; `where_label` returns kind `none` for a network path.
- Tests: `extension/test/unit/engines.blobs.test.ts`, `extension/test/unit/strings.keys.test.ts` (pattern now covers `text`, `detail`, `word`, `fixText`), `scripts/.shared/hub/tests/test_engines_blobs.py` (birth-time, fallback and UNC cases use fake stat results so they run on any host OS).

### Tests run

- `D:\Tools\Python\Python314\python.exe -m unittest discover -s scripts/.shared/hub/tests -p test_engines_blobs.py`: 95 run, 95 passed.
- `npx tsc -p .` in `extension`: clean after fixing a null-safety error in `engines.blobs.test.ts`.
- `node --test out/test/unit/engines.blobs.test.js out/test/unit/strings.keys.test.js out/test/unit/engines.screen.test.js`: 69 run, 67 passed, 2 failed. The two failures (model licenses wording, collapsed model groups) are outside the Ollama folders list.
- String keys: every key referenced by the Ollama folders part exists in `dashboard/strings/engines.en.json` (strings test passes). All `t("...")` strings in `enginesBlobs.ts` are in `extension/l10n/bundle.l10n.json`.
- Locale coverage: the dashboard string catalogs and the hub catalog hold English only; no other locale files exist, so the missing-locale count against existing locales is 0. Translating the new English keys into other languages is an owner action and was not run.

### Unverified

- Rendering in a live VS Code window (armed label, Escape, outside click) is unverified; only unit tests ran.
- Windows `st_birthtime` and macOS volume labels are unverified on real disks; behavior is covered by fake stat results.
- `node extension/tools/l10n.js --check` reports the bundle out of date; the stale entries do not come from `enginesBlobs.ts`. Regenerating the bundle was not done.

## Undo Move

Built: after a Move of unused Ollama files or of a whole stray store, the same card shows one secondary "Undo Move" button that sends the files back.

### Behavior

- The button sits under the Move's verdict and does not depend on the scan (a Move spends the scan). First click: the same button reads ARE YOU SURE (`engines.blobs.sure`, one key) and carries a one-click token; second click runs it. Escape, an outside click or another button reverts it. No modal.
- The extension remembers only the two folders of the last Move (`undo` in the part's memory); the next successful Move replaces it. A Move that moved nothing, a Delete and a model removal leave it alone. A successful Undo clears it, so the button disappears.
- The hub keeps the file list in one small record, `<hub data>/models/last_move.json`, beside the existing `ignored_stores.json`. Each Move overwrites it; a full Undo removes it; a partial Undo keeps only the files still to send back. The list is not passed on the command line (a store can hold hundreds of files).
- New command `engines blobs --undo-move SOURCE DEST`. It runs only when both folders match the record, so a stale click cannot undo a different move. It copies each file back through the existing verified copy (`.moving` name, size check, then removal of the copy), never overwrites, and removes the folders the move created in the destination once empty.
- Paths use `pathlib` and stored posix-style relative paths; no drive-letter logic. The record is rejected if any path is absolute, has a drive part or contains `..`.

### Refusals (each sentence names its fix; the button stays so it can be clicked again after the fix)

- No usable record for these two folders (`undo_none`): move again or copy back by hand; the button is removed because it could only repeat the sentence.
- Moved files gone from the destination or its drive missing (`undo_dest_missing`): reconnect the drive or put the files back in that folder.
- A file already at the original path, or a new file in an emptied model folder (`undo_source_taken`): move or remove what is there.
- Ollama running and either folder is one it uses (`undo_in_use`): quit Ollama completely.
- Original drive missing (`undo_source_missing`) or too little free space (`undo_low_space`): reconnect or free space.
- The refusal text is the card's outcome line (alert role, attention level); the generic "run Find again" line is not added, because the refusal already says what to do and where. UI warnings on this card and their fixes: refusal sentence, fix inside the same sentence plus the retry button; failed Undo outcome, log link plus the same sentence.

### Review

A medium code review found seven items. Fixed: a retry after a partial whole-store Undo was refused for its own restored files (restored and left-behind files are now recorded as known); files removed from the destination stayed on record and failed every later Undo (they are dropped after one report); a file vanishing mid-run aborted the Undo and left the record stale (now reported per file); a failed record update after a partial Undo now drops the record; the button stays after a terminal "no record" refusal (the refusal now carries a `code` and the button is removed). Not changed: the running check is one version request, so a timed-out request reads as not running (the tool cannot tell the two apart); empty folders that already existed in a destination store may be removed after Undo; after a dashboard reload the remembered move is not shown again (the record stays on disk, the button needs the next Move).

### Files

- `scripts/.shared/hub/engines/blobs.py`: record helpers, `undo_move`, journal output of `move` and `move_store`.
- `scripts/.shared/hub/cli/engines.py`: `--undo-move`, `_blobs_undo`, `_ollama_running`, refusal `code`.
- `scripts/.shared/hub/l10n/locales/en/engines.json`, `dashboard/strings/engines.en.json` (`engines.blobs.undo`), `extension/l10n/bundle.l10n.json` (run label).
- `extension/src/screens/tabs/enginesBlobs.ts`, `dashboard/js/screens/tabs/engines.js`.
- Tests: `scripts/.shared/hub/tests/test_engines_blobs.py` (`UndoMoveTests`, `UndoCliTests`), `extension/test/unit/engines.blobs.test.ts` (`Undo Move`).

### Tests run

- `D:\Tools\Python\Python314\python.exe scripts/.shared/hub/tests/test_engines_blobs.py`: 118 run, 118 passed.
- `npx tsc -p .` in `extension`: clean.
- `node --test` on `engines.blobs`: 30 run, 30 passed; `strings.keys`: 1 run, 1 passed; `engines.screen`: 63 run, 63 passed.
- `test_cli_json_flags`, `test_l10n_hardcoded`, `test_l10n_t`, `test_l10n_resolve`, `test_write_source_scan`: all passed.

### Unverified

- Rendering and the two clicks in a live VS Code window.
- A real Undo on macOS and on a second Windows drive; covered by temp-folder tests and `pathlib` only.
- Undo while a real Ollama is running; the running state is a test seam (`_ollama_running`).


## Hardening

Three weak spots of Undo Move were closed with guards in code.

- Running check: `blobs.probe_ollama` asks for the version, waits 1.5 seconds and asks once more when the answer is indeterminate. Only a refused connection (read from the error's own cause chain, never its context) is `stopped`; a timeout, reset, HTTP error or odd reply twice in a row is `unknown`. `undo_move` takes `ollama_state` (`running`, `stopped`, `unknown`); `unknown` on a folder Ollama may use refuses with `undo_running_unknown`, whose sentence says to wait for Ollama to finish starting or quit it, then click Undo Move again (button stays).
- Folders: `move` and `move_store` record `created_dirs` (every folder they made, outermost first, noted right after each is made). Undo removes only recorded folders, deepest first, only when empty, and an ancestor of the destination only inside an unbroken recorded chain. Pre-existing destination folders survive.
- Record validation: records carry `version` 2 and per-file `bytes`. Undo refuses before copying: version below 1 or not a number, or nested folders (`undo_record_stale`, record removed by the command, only if it is still the same record); a version above 2 (`undo_record_newer`, record kept); a moved file whose size differs (`undo_size_changed`, record kept so the original can be put back). Version-less records still undo, without folder removal or size checks. The extension drops the button on `undo_none` and `undo_record_stale` only.
- Saves of `last_move.json` write a per-process temp file and `os.replace` it in; a failed swap keeps the earlier record and removes the temp file.

Warnings and fixes on this card: `undo_running_unknown` (wait or quit Ollama, button stays), `undo_record_newer` (update the hub, button stays), `undo_size_changed` (put the original file back, button stays), `undo_record_stale` (move again or copy by hand, button removed because nothing can retry it).

A medium code review of the hardening found eight items; seven fixed (a newer record was deleted by an older build, unexpected errors from the probe crashed Undo, an earlier refusal in an error's context read as a refusal, a half-made folder chain was not recorded, the size refusal came before the Ollama refusal, the temp file name was shared between processes, the stale-record clear could delete a record saved meanwhile, and ancestors of the destination were removable without a recorded chain). Not changed: a save that hits a Windows sharing violation is still reported only as "no Undo button" (the Move itself succeeded).

Tests: `test_engines_blobs.py` 144 run, 144 passed (new: `ProbeTests`, the created-folder, record-version, size, atomic-save and unknown-state tests in `UndoMoveTests`, three more in `UndoCliTests`). Extension: see the run in the hand-over below.

Unverified: probe behavior against a real slow or half-started Ollama; Windows sharing-violation behavior of `os.replace`; macOS.
