# Setup check Copy buttons, model-folder warning fix and Engines tab warning audit

Objective: the Setup check drew a Copy button on every instruction line, including prose such as "Click Apply.", so nothing told the person what was meant to be pasted; the two model-folder warnings were shown as separate cards with advice and no fix button. The Engines tab also held warnings whose fix was out of view (a closed group under a yellow header), a Copy that held a placeholder to edit, and repeated or task-less wording.

## What changed

- Instruction lines are `Step` strings (`scripts/.shared/hub/setup/items.py`) carrying `copy_text`: a command, folder path or variable name, or None for prose. `SetupItem.as_dict` sends `steps: [{text, copy}]`; both renderers draw Copy only when `copy` is set. A tool without the marker falls back to prose steps (no Copy).
- Step builders in `instructions.py` mark each literal where the line is built (`setx`, `reg delete`, `launchctl`, `ollama pull`, the folder path, `OLLAMA_CONTEXT_LENGTH`). The context-length warning is split into a click path (prose) and the variable name (copyable).
- The gaps "several folders hold models" and "app location differs from the active store" are one item, `ollama.store_conflict` (`checks.py`).
- Set Model Folder: on Windows, with an environment writer, with the variable not already naming the folder, and with the folder outside any project, the item is fixable. The button writes the `OLLAMA_MODELS` user variable (HKCU) to the folder the server last started with, else the active store, through the existing `SET_USER_ENV` fixer. The confirmation is inline in the same card; the outcome line carries the quit-and-restart step, or Not fixed with Open Log. The advice and the copyable folder stay under the change. Otherwise the item stays instructions (plus the restart step when the variable already names the folder).
- Engines tab (`dashboard/js/screens/tabs/engines.js`, `dashboard/strings/engines.en.json`): the Engines group opens by itself when the set of warning rows changes (a group the person closes stays closed over redraws); the model-folder help copies the variable name alone; service rows no longer repeat the key state; the license-read result states a fact; the missing-tool-files card says where to reinstall.
- Review pass: the two Set Model Folder extension tests wrote the folder as `"S:\store"`, where the string escape dropped the backslash; the paths now use `S:\\store` with a comment.

## Files

Hub: `scripts/.shared/hub/setup/items.py`, `instructions.py`, `checks.py`; `scripts/.shared/hub/l10n/locales/en/setup.json`. Renderers: `dashboard/js/screens/tabs/settings.js`, `extension/src/screens/tabs/settings.ts`, `dashboard/js/screens/tabs/engines.js`, `dashboard/strings/engines.en.json`, `extension/l10n/bundle.l10n.json`. Tests: `scripts/.shared/hub/tests/test_setup_instructions.py`, `test_setup_store_conflict.py`, `test_setup_store_safety.py`; `extension/test/unit/settings.tab.test.ts`, `engines.screen.test.ts`.

## Tests

- `D:\Tools\Python\Python314\python.exe -m pytest hub/tests -k setup -q -p no:cacheprovider` (cwd `scripts/.shared`): 136 passed, 1 skipped.
- `node --test out/test/unit/settings.tab.test.js out/test/unit/engines.screen.test.js out/test/unit/strings.keys.test.js out/test/unit/markers.guards.test.js` (cwd `extension`, after `npx tsc -p .`): 180 passed, 0 failed on the committed state of these three changes.
- The earlier `missing-string:settings.reason_note.draft` failure is not caused by these changes: no key was added or removed for it in `bundle.l10n.json` or the strings by these changes. The run on the committed state passes with that key absent from the checks.
- Safety coverage: `test_setup_store_conflict.py` uses a fake environment writer (no registry write) and asserts the write is `OLLAMA_MODELS` only; `test_setup_store_safety.py` asserts the model folder layout is intact after every fix runs.

## Warnings with fixes

### Setup check

| Warning | Fix in the same card |
| --- | --- |
| Ollama app and server use different model folders (Windows, writer available) | Set Model Folder button, inline confirm, outcome line with restart step |
| Same warning, no writer, other platform, folder in a project, or variable already set | Steps: advice, copyable folder, restart step (plain sentence of what to do and where) |
| Context length above what the hub sends | Click-path step plus copyable variable name |
| Machine-scope variable differs | Administrator steps with copyable command |
| Model folder missing, model missing, Ollama stopped | Existing fix buttons (Create Folder, Download, Start Ollama) |

### Engines tab

| Warning | Fix in the same card |
| --- | --- |
| Service needs a key (yellow group header) | Add or Replace Key button; the group opens by itself |
| License not matched automatically | Plain fact (neutral info), no warning marker |
| Tool files missing | Sentence naming the Extensions view in VS Code |
| Model-folder help | Copy holds `OLLAMA_MODELS` only |

## Known limits

- macOS and hosts with no environment writer: the model-folder item is instructions only.
- The Allow Changes gate is not applied to the user-level environment write; the inline confirm is the only gate.
- The Ollama app's own Model location is still entered by hand (the hub does not edit the app's settings).
- When both `env.ollama_models` and `ollama.store_conflict` are fixable at once, each has its own button for the same variable with the value shown in its own preview.
