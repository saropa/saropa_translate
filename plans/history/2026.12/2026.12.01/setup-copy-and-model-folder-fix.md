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

## Finish Report (2026-12-01)

Hardening of the Set Model Folder fix, four items.

1. Duplicate button. `env.ollama_models` and `ollama.store_conflict` could both be fixable, each writing `OLLAMA_MODELS` (possibly with different values). `env.ollama_models` now owns the write: it is the variable's own item, judges every scope (Machine needs administrator rights, a value inside a project is refused) and runs first. `_store_conflict_items` takes `env_owns_write`; when that item exists the conflict card is instructions only (advice, copyable folder). One fixable item writes the variable. The "both fixable" known limit above no longer applies.
2. Real registry check. New `test_setup_env_writer_registry.py` runs `WindowsEnvWriter.set_user` against a random `SAROPA_TRANSLATE_TEST_<hex>` name, reads it back from HKCU Environment and deletes it in a `finally` block; skipped off Windows. It never touches `OLLAMA_MODELS`. No leftover variable remained after the run.
3. Visibility. The writer already broadcast `WM_SETTINGCHANGE` ("Environment", 5 s timeout) after the registry write, so new programs see the value. No code change; a comment in `fixes.py` records why. Running programs keep their old copy, so the preview and outcome still end with the quit-from-the-tray-icon restart step.
4. Re-check after write. The check read the stored `profile.json` snapshot, not the registry, so a fresh write still showed the old value and the button stayed. `overlay_live_user_env` (`pc_profile/probes_windows.py`) re-reads the User scope from HKCU Environment; `cli/setup.py` applies it on Windows for the default stored profile. In addition `env.ollama_models` drops the button when the User variable already names the target (only the process scope is stale) and shows the restart step alone, as `ollama.store_conflict` already did.

Tests: `test_setup_store_conflict.py` gained the one-owner test, the restart-only test and three overlay tests (fake registry); the registry test above covers the real round trip and the live overlay. Extension code was not changed; extension tests were not re-run.

## Finish Report (2026-12-01)

Addendum: Restart Ollama fix, the minimal slice the owner approved after the Set Model Folder work.

1. New fix kind `RESTART_OLLAMA` in `hub/setup/items.py`, run through the existing `setup fix` path (`fixes.apply`): the same click/CLI confirmation gate, the same fix log, a go-ahead record before it acts. Logic is in the new `hub/setup/restart.py`; `fixes._run` calls it.
2. Offered only when the card's remaining step is the restart (`env.ollama_models` with the user variable already set, `ollama.store_conflict` with the variable already set), on Windows, with a process controller, a command runner and a known start command. Otherwise the card keeps the tray-icon sentence. When the button follows the Set Model Folder write, the write's preview no longer carries the tray-icon sentence.
3. Process control: `restart.quit_ollama` ends only processes whose executable name equals `ollama app.exe` or `ollama.exe` (whole name, case-insensitive), tray app first, then waits until none is listed before starting Ollama again with the existing `tools.start_command`. `live.WindowsProcessController` (tasklist/taskkill by process id) is the real controller and is refused in agent sessions like `SubprocessRunner.spawn`.
4. Job refusal: `live.job_running_probe` reads the helper's lock file and `status.json`; a live helper that is translating (or whose status cannot be read) makes the restart refuse with "a translation job is running" before anything is ended. The refusal, a program that cannot be ended and a program still running after the wait are `FixRefused` outcomes, logged as `refused`.
5. Both renderers read the same model from `settings.ts`: button label "Restart Ollama", `restart_ollama` hands on the owner go-ahead, outcome line "Done: Ollama was quit and started again. ..." or "Not fixed. <reason> Open the log, then try again." The confirmation text is the fix preview (quit, start, "Any translation or model download Ollama is doing right now stops.").

Tests: `hub/tests/test_setup_restart.py` (15 tests: offer rules, confirmation required, exact names with decoy process names, tray-first order, job refusal, failed end, still running, nothing running, preview change); extension `settings.tab.test.ts` gained 3 tests (button and confirm and go-ahead and Done line; refusal with Open Log; tray-icon sentence kept without the fix).

Not verified: the real `tasklist`/`taskkill` calls, the real restart of Ollama and whether the next check clears the card (the check also compares the process-scope value stored in the profile, which a restart of Ollama does not refresh) need the owner's PC. Ollama itself was not started, stopped or contacted during development.

## Finish Report (2026-12-01)

Addendum: review of commits 3821ff7 and cc81808.

Reviewed, no defect: process names are matched by whole-name equality and ended by process id through argument lists (no shell, `int()` on the id); the real controller refuses in agent sessions; refusal paths (job running, status unreadable, end failure, still running) end before any start and are logged as `refused`; the go-ahead record is written before the action and a failed write blocks it; the live registry overlay applies only to the default stored profile on Windows, leaves a failed environment probe unchanged, and copies the input; the real-registry test removes its throwaway variable in `finally` and never names OLLAMA_MODELS; the Restart Ollama label, confirm and outcome strings are catalog keys with no first-person text; the CHANGELOG bullet for each commit appears once.

Defects found and fixed:

1. Stale process scope after Restart Ollama (confirmed). The stored profile's process scope is the environment of the probing program; a restart of Ollama cannot change it, so `env.ollama_models` offered Restart Ollama again after a successful restart. `restart.restarted_after_env_write` reads the fix log (an applied restart later than the last applied OLLAMA_MODELS write) and the env card is then settled. A later write reopens it.
2. Inherited stale variable. The restarted Ollama inherited this program's environment, which may hold the old OLLAMA_MODELS and override the registry value. `SetupContext.live_user_env` (HKCU read, Windows only) feeds `restart._adopt_live_user_env`, which copies the OLLAMA_ names into the environment before the start.
3. Two restart buttons. With the variable already set, `env.ollama_models` and `ollama.store_conflict` each carried the button. The env card owns it; the store card keeps its advice as instructions.

Tests: `hub/tests/test_setup_restart.py` gained 4 tests (fakes only, no process or registry access): button gone after an applied restart, a later write reopens it, one restart button, live variable inherited.

Commands: from `scripts/.shared`, `D:\Tools\Python\Python314\python.exe -m pytest hub/tests -k "setup or restart or store_conflict or env_writer" -q -p no:cacheprovider` gave 158 passed, 2 skipped (the real-registry write skip in `test_setup_fixes.py` and a temp-folder skip in `test_setup_store_safety.py`). From `extension`, `npx tsc -p .` exited 0; `node --test out/test/unit/settings.tab.test.js out/test/unit/strings.keys.test.js out/test/unit/engines.screen.test.js out/test/unit/markers.guards.test.js` gave 190 tests, 190 pass, 0 fail. No Ollama process was started, stopped or listed.

## Finish Report (2026-12-01)

Addendum: proof of the model folder after Restart Ollama.

Investigation: the hub already learns the folder the Ollama server last started with by reading Ollama's own `server.log` (`hub.pc_profile.active_store` through `probes_common.read_server_log`, the `server config` line). No HTTP call exists or was added; Ollama is never contacted. `read_server_log` reads only the head of the log, so a new reader `probes_common.read_last_server_start` reads the tail and returns the newest start line as a marker; `active_store.server_start` returns `(marker, folder)`, with an empty OLLAMA_MODELS taken as the per-user default.

Built: `restart.restart` notes the newest start before ending Ollama, starts it again, then polls the log (bounded: 20 seconds, once a second, injectable sleep and clock) for a start that is not the old one. `restart.classify` gives match, uses (no folder to compare with), mismatch or unconfirmed; `restart.follow_up_line` owns the sentence and level for every surface (ok, attention, neutral). The result travels as `FixResult.follow_up` through `fixes.apply`, is logged as `verified` in the fix record, and is printed by the CLI (a last JSON line for a click, read by the extension's `parseJson`) and by the daemon backend. A mismatch record cancels the earlier "restarted" state, so the card offers Restart Ollama again with the mismatch sentence beside it. `setup verify` (read only, a subcommand of the existing entry script) is the Re-check of an unconfirmed result; the settings tab and dashboard show it as a link button on the neutral line only.

Warnings on the touched card with their fix: mismatch (attention) names where to set Model location and shows Restart Ollama in the same row; unconfirmed is neutral with Re-check; match is a plain success. No other warning on the card changed.

Tests: `hub/tests/test_setup_restart.py` gained 11 tests with fakes (match, mismatch with the button returning, later good restart, no new start line, old start never taken as new, no expected folder, no reader, unreadable log, Re-check, the real log reader on a temp file, CLI output). From `scripts/.shared`, `D:\Tools\Python\Python314\python.exe -m pytest hub/tests -k "setup or restart" -q -p no:cacheprovider` gave 170 passed, 1 skipped; `test_pcprofile_probes.py`, `test_daemon_server.py` and the l10n tests gave 177 passed. Extension `settings.tab.test.ts` gained 4 tests (match, mismatch, unconfirmed with Re-check, Re-check that cannot read); `npx tsc -p .` exited 0 and `node --test out/test/unit/settings.tab.test.js out/test/unit/strings.keys.test.js` gave 120 tests, 120 pass.

Unverified: the real Ollama log format on the owner's PC after a real restart (the reader is tested against the documented `server config` line shape only), whether the tray app writes the new start within 20 seconds, and the rendering in a real VS Code and the dashboard. No Ollama process was started, stopped, listed or contacted.

Addendum: review of commit fb37980 (model-folder proof after Restart Ollama).

Reviewed, no defect: tail read of `server.log` (bounded by `SERVER_LOG_MAX_BYTES`, `errors="replace"`, missing file gives no start, a cut first line cannot match the start pattern); empty `OLLAMA_MODELS` resolves to the per-user default folder; the old start is identified by a hash of the whole start line (leading time stamp), `None` before accepts any start; the 20-second poll is bounded with injectable sleep and clock; `same_folder` ignores case, trailing separator and links; `setup verify` reads no profile, takes plain strings that are only compared and printed (no shell, no path opened), and never contacts Ollama; a mismatch record cancels an earlier good restart in `restarted_after_env_write` (`-1`), so Restart Ollama returns in the card, consistent with e214d58 (a later good restart or a newer variable write still settles it); mismatch is `attention` with its fix sentence, unconfirmed is `neutral` with Re-check, one wording source (`follow_up_line`); l10n keys present in `setup.json`, `bundle.l10n.json`, `settings.en.json`; no first-person copy or British spelling; one changelog bullet.

Defect found and fixed: the start-line reader cut a value at the first space, so a model folder with a space (`C:\Users\Jo Smith\models`) read as `C:\Users\Jo` and a correct restart showed a false mismatch warning. `probes_common.read_last_server_start` now reads a value up to the next `KEY:` (two or more capitals). Two tests added to `hub/tests/test_setup_restart.py` (folder with a space; large log tail, cut first line, old start pushed out of the tail reports no start). `read_server_log` (older head reader, not part of fb37980) has the same space cut and is unchanged.

Open observations, not changed: (1) a Re-check that finds a mismatch shows the warning sentence naming the fix, but the log record of the restart still says `unconfirmed`, so the card does not offer Restart Ollama until a later check; the sentence is the fix. (2) The legacy dashboard page (`setup.apply` action, `pages.js`) shows the proof sentence as plain text without level or Re-check. (3) A start line older than the last 2 MB of log is not seen; the Re-check then reports "not shown yet".

Commands: from `scripts/.shared`, `D:\Tools\Python\Python314\python.exe -m pytest hub/tests -k "setup or restart or probes or daemon or l10n" -q -p no:cacheprovider` gave 272 passed, 1 skipped (270 passed before the two new tests). From `extension`, `npx tsc -p .` exited 0 and `node --test out/test/unit/settings.tab.test.js out/test/unit/strings.keys.test.js out/test/unit/engines.screen.test.js out/test/unit/markers.guards.test.js` gave 194 tests, 194 pass. No Ollama process was started, stopped, listed or contacted.
