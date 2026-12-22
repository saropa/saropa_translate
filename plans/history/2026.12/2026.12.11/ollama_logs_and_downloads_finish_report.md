# Finish report: Ollama logs and downloads

Setup > Engine gained an "Ollama logs and downloads" card that shows the sizes of Ollama's logs and update downloads, deletes old ones after an inline question, and moves the whole `%LOCALAPPDATA%\Ollama` folder to another local NTFS drive behind a junction, with Undo Move. A follow-up fix gave Make Default and Go Back their own Stop guard.

## What changed

- Commit a2b690d9: `hub/engines/data_move.py` (plan, verified copy, backup, junction, rollback, journal recovery, undo, delete copy), `hub/engines/data_clean.py` (scan and clean by file name), `hub/cli/_engines_data.py`, commands `engines ollama-data` and `engines ollama-data-move`, `extension/src/screens/tabs/enginesData.ts`, the card in `dashboard/js/screens/tabs/engines.js`, strings, `docs/CLI_REFERENCE.md`, CHANGELOG.
- Commit 2b360071: `ctx = stepped(ctx)` added to `applyDefault` and `applyGoBack` in `extension/src/screens/tabs/engines.ts`.
- Finish pass: added `test_interrupted_undo_is_recovered_both_ways` to `scripts/.shared/hub/tests/test_engines_data.py` (killed undo before the swap is rolled back with the junction kept; killed after the swap is finished); bug file `move_logs_to_another_folder.md` given a title, Status: Closed, Root Cause and Changes Made.

## Review

- Data safety checked: the original is renamed to a backup only after file count and sizes match; rollback restores it; `remove_tree` removes links as links and never descends through a junction; Undo copies from the junction target and swaps only after verification; delete-copy accepts only folders the tool recorded and never the folder in use; destination checks cover relative, same, inside, holding, non-empty, link, protected, project, non-NTFS and low space. No defects found.
- Size scan runs inside the CLI status subprocess, not on the extension host.
- Warnings on the card and their fixes: unfinished move (Finish Recovery), moved folder missing (Undo Move when a backup is kept, otherwise a sentence: reconnect the drive, press Refresh), read error (sentence: close the program using it, press Refresh), failed run (Try Again, Choose Another Folder, Start Ollama, or Finish Recovery as the cause requires), large current log held (Clear Current Log). None without a fix.

## Tests

- `test_engines_data`: 29 run, 29 pass (28 existing plus 1 added).
- `test_write_source_scan`: 4 run, 4 pass.
- Extension `tsc -p`: no errors. `engines.data.test.js`: 13 of 13. `engines.screen.test.js`: 84 of 84. `steps.guard.test.js`: 16 of 16.
- `scripts/build.py check`: passed (syntax, US spelling, changelog).

## Outcome

No code defects found. Unverified: a live move, undo and cleanup on a real Ollama install, real Windows file locking, and the Ollama uninstaller's effect on a moved folder.
