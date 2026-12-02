# Setup check: stale process copy of the model folder is not a warning

After the saved OLLAMA_MODELS variable was moved to a new drive, the Setup check kept reporting "the model folder variable has different values" with a Restart Ollama fix that could never clear it, and listed the old folder as named by a variable. A second folder holding models that no setting names was also shown as a warning with no fix, which style guide 7.11 prohibits.

## Root cause

The process-scope copy of OLLAMA_MODELS is a snapshot taken when the probing program started. Nobody can change another process's environment, so after the saved User variable changed, the snapshot stayed on the old folder. The check counted it as a second value (conflict) and as a setting that names a folder (configured stores, stores in use). The leftover-store gap was always severity warning even when no variable or app setting named the other folder.

## Change

- `scripts/.shared/hub/pc_profile/gaps.py`: new `env_models_in_force()` keeps the process copy only when neither User nor Machine is set; used by `configured_stores`, `store_in_use` and the variable-conflict gap.
- `gaps.py`: `store.multiple` is severity `info` when the server's own store is known and no setting names any other folder (a saved scope or app setting naming it stays a warning with its fix).
- `gaps.py`: `authoritative_store` returns the saved User variable when the server log disagrees with it and the app Model location matches the variable, so the fix is the restart and never writes the old folder back.
- `scripts/.shared/hub/setup/checks.py`: the Setup variable check uses `env_models_in_force`; a neutral leftover store renders as an ok item `store.leftover` with the folder and size.
- New string `setup.store.leftover` in `scripts/.shared/hub/l10n/locales/en/setup.json` and `dashboard/strings/settings.en.json`; registered as an ok-only detail in `extension/test/unit/sidebar.test.ts`.

## Tests

- `scripts/.shared/hub/tests/test_setup_stale_process_store.py` (new): 7 pass (owner layout: no variable warning, leftover is info with size, process copy does not name the old folder, a Machine value naming the old folder still warns with its fix, restart-only fix after saving the new store, restart command from the install folder).
- `test_setup_store_conflict.py` 17, `test_setup_restart.py` 29, `test_setup_store_safety.py` 30 (1 skipped), `test_setup_instructions.py` 12, `test_pcprofile_gaps.py` 18, plus `test_locale_list_sync.py` and `test_parity_gaps.py` 35: all pass.
- `extension/test/unit/sidebar.test.ts`: 38 pass.
- Locale coverage: the hub ships one setup catalog (`en`) and one dashboard `settings` string file (`en`); missing-locale count is 0.

## Review findings

- UI rules (7.11): the leftover line is an ok item, so it carries no warning and needs no fix; remaining store warnings keep their fix text. One signal per status; the new string states each fact once (path, size, why it is neutral). No first-person voice in the new strings.
- Comments explain the why on every touched block.
- No drive-letter paths in the changed bundled files or comments; drive paths appear only in test fixtures.
- Verified by direct profile probes: process copy differing with User and Machine both unset stays in force as the single value (no conflict). User and Machine set differently still raises `env.ollama_models_machine_project` (warning with the admin instruction).
- Defect, unfixed: `authoritative_store` still reads the raw `env_models` scopes. With User unset, Machine set and a stale process copy, it returns the process copy (old folder) ahead of Machine and the app Model location, while the other checks ignore that copy.
- Test gap: no test covers Machine set with User unset and a stale process copy, nor the process-only case.
- CHANGELOG: no bullet exists for this fix; one belongs under `### Fixed` when the next version section opens.
