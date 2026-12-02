# Setup check keeps the owner's chosen Ollama model folder

The Setup check treated a stale process copy of OLLAMA_MODELS (D:\Ollama\models) as the active store, so it told the owner to move models back to D: although the owner had chosen F:\Ollama. One row said the server uses F: while another called D: the active store.

## Root cause

`build_profile` took the active store from the process variable alone, else the built-in default folder. A process copy is a snapshot taken when the parent program started and is not updated when the user variable changes. Every downstream row (fix target, store-conflict fix, app-mismatch sentence) inherited that value. The scope-conflict check also compared scopes only with each other, so a case where all scopes agreed on a folder the server did not use reported no conflict.

## Change

- `authoritative_store()` in `scripts/.shared/hub/pc_profile/gaps.py`: server live store, then user variable, process variable, app Model location, machine variable. Never a built-in default. Returns None when nothing names a folder.
- `collect.py` `build_profile`, `checks.py` `_env_items` and `_store_conflict_items`, and the app-mismatch sentence in `find_gaps` all use it; the stored `active_path` is the last resort only.
- `_env_items` adds the server's store to the compared values when the user variable is set, so all-scopes-agree-but-server-differs counts as a conflict.
- CHANGELOG.md updated.

## Tests

- New `OwnerChosenStoreTests` in `test_setup_store_conflict.py`; additions in `test_setup_store_safety.py`, `test_pcprofile_probes.py`; fixture `fixtures/setup/profile_fixable.json` updated. Two tests that encoded the old semantics were updated.
- Audit of every test file under `scripts/.shared/hub/tests/` matching authoritative_store, OLLAMA_MODELS, store_conflict or active store: 13 test files run, 390 tests, 0 failures, 0 errors, 1 skipped (test_setup_fixes). Files: store_conflict 17, store_safety 30, pcprofile_probes 15, pcprofile_gaps 17, setup_checks 26, setup_fixes 15, setup_instructions 12, setup_restart 29, engines_blobs 144, engines_upgrade 55, setup_env_writer_registry 2, settings_catalog 17, settings_overrides 11. All imported `_isolation` first; no translation, model or Ollama command ran.
- No test outside the updated ones is broken by the change.

## Review findings

- No correctness defects found.
- Cosmetic: `collect.py` has `app =(profile[...` (missing space before the parenthesis). No behavior effect.
- Behavior note: when the user variable is unset and the server log is absent, the process variable now outranks the app Model location. This matches the documented order and is covered by the tests.
- No active plan or bug file tracked this defect; no archival moves were needed.
