# Data locations off the C: drive

Tool data (settings, logs, backups, keys, temporary files, the check cache, Ollama server logs) was written to the system drive, the project state folder was `.saropa-translate` instead of `.saropa/translate`, and a burst of open files made check-cache writes fail with EMFILE under a misleading disk-space message. Logs and backups also had no limit and grew to several gigabytes.

## What changed

- **Project state folder:** `.saropa-translate` moves to `.saropa/translate` for every project, committed files included (`git mv`). A same-name conflict keeps the newer file and saves the other under `merged-from-old-folder`; locked files stay and are retried; read-only projects are untouched (`hub/project_folder.py`).
- **Check cache and EMFILE:** the `ui-cache` default left `%LOCALAPPDATA%`; cache writes retry with back-off on EMFILE/ENFILE; the error text names the real cause (handles, full disk, rights) with what to do (`extension/src/checks/cacheIo.ts`).
- **Data root:** the default is `saropa-translate-data` inside the Ollama model folder, else `<checkout drive>\saropa-translate`, else the old per-user folder. `hub/settings/paths.py` `default_root` and `extension/src/paths.ts` `defaultRoot` are pinned by a shared case table. The root is a user setting (Setup > Engine > Folders, Change Folder / Use Default Folder). `hub/settings/root_migration.py` moves the old tree file by file: rename on one drive, verified copy then delete across drives, no overwrite of differing files, locked files reported and retried. Temporary files (locks, pause flags, handoff files, the process-tree script) live under `<root>\tmp`.
- **Ollama server logs:** Start Ollama runs `ollama serve` with output in the tool's logs folder; Move Server Logs and Start Through Saropa move `server*.log` files (copy, size check, delete the source); the logs size line includes the new location.
- **Log folders:** Setup > Engine > Folders shows log-only sizes and free space; Clean Logs (`engines clean-logs`) deletes `*.log` files except the newest of each folder, skips files in use and never follows links.
- **Backup retention:** after each backup the newest N (default 5, setting B63 `shared.backups.keep`) of each project and backup type stay; the newest of each type and any run an Undo points to are never removed; only folders with the tool's own run name and a manifest are removed (`hub/write/backup_retention.py`, `backups` command). Function-inventory rows added for `engines data-root` and `clean-logs`.

Review fixes made in this pass:

- `hub/guard/hookfiles.py`: the generated hook searched `<model drive>/saropa-translate`, while the tool's root is `<OLLAMA_MODELS>/saropa-translate-data`; the hook now builds the same path.
- `extension/src/processTree.ts`: the process-table fallback wrote its script to `os.tmpdir()` (system drive); it now uses `tempDir()` from the data root.
- `hub/l10n/locales/en/settings.json` (B63 explanation, plus the `settings.ok.json` fixture): a sentence over 20 words failed the catalog readability test; reworded into shorter sentences.

## Hardening pass

- `extension/src/screens/tabs/enginesFolders.ts`: the data-step result (`m.data`) was set on both the Tool data folder row and the Old tool data folder row. The part now remembers the clicked row (`dataRow`; Move Files is the old row, Change Folder and Use Default Folder are the data row) and shows the result once, there. When the old row is no longer listed (a complete move leaves no files), the result falls back to the data folder row, so the answer is not lost.
- `extension/src/checks/cacheIo.ts` `migrateCacheFolder`: when the cross-drive copy throws, the half-built destination is removed (it did not exist when the call began, so everything in it was created by this copy), the source is never touched, a failed cleanup does not hide the original error, and the next start can migrate. A complete copy whose source delete fails is kept. The parent folder created for the destination is left in place.
- `hub/settings/root_migration.py`: no code change; the existing handling (the `*.moving` file of a failed or short copy is deleted, the source is kept) is now pinned for a copy that fails after writing bytes and for a copy that ends shorter than the original.
- `hub/guard/hookfiles.py`: no code change; the data-folder search order of the generated hook is pinned by tests.

Tests added: `engines.folders.test.ts` 4 (result on the clicked row only for Move Files, for Change Folder and Use Default Folder, after switching rows, and the fallback once the old row is gone); `cache.io.test.ts` 2 (copy failure removes only the destination, keeps the source and a retry succeeds; cleanup failure still reports the copy error); `test_data_root.py` 2 (partial copy removes only its own `*.moving` and leaves an unrelated file, a retry moves everything; short copy is discarded); `test_guard.py` 2 (search order `$models_data`, `%LOCALAPPDATA%\saropa-translate`, `$HOME/.saropa-translate` with the `OLLAMA_MODELS` source ending in `saropa-translate-data`; a baked data folder is assigned before the search). Results after the pass: `engines.folders` 29, `cache.io` 13, `engines.screen` 101, `engines.controller` 95, `engines.data` 13, `test_guard` 34, `test_data_root` 13; all pass.

## Tests run

Python (one process per file, isolated cache, owner go-ahead and target unset): test_backup_retention 14, test_backups_cli 3, test_data_root 11, test_engines_data 39, test_json_format 30, test_log_clean 5, test_project_folder 16, test_repair_cli 19, test_settings_catalog 17 (after the B63 wording fix), test_setup_prereqs 30, test_tmclient_settings 21, test_write_atomic 11, test_cli_settings 25, test_pcprofile_probes 25, test_guard 32, test_gpu_lock 10, test_keystore_store 26 (2 skipped), test_health 63, test_causes 26, test_after_run 56, test_settings_lock 4, test_brand_list 16, test_daemon_runner 23: all pass.

Extension (`npx tsc -p .` exit 0; `node --test` per file): processTree 38, paths 23, cache.io 11, engines.folders 25, settings.backups 5, settings.tab 199, project.settings 34, duplicates 13, inventory 21, contract 13: all pass. `scripts/build.py check`: syntax, US spelling, changelog PASS.

## Open items

- Real-PC behavior of the Windows-only paths (junction, locked files, registry-saved `OLLAMA_MODELS`, cross-drive copy) is verified only by the tests' fakes and temp folders.
- `root_migration` and the server-log move treat equal size and modification time as an identical file; content is not hashed.
- `scripts/.shared/machine_defaults.py` `scratch_dir` falls back to the system temp folder when `D:\tmp` is missing (throwaway output only).
