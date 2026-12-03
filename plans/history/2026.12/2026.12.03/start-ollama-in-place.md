# Start Ollama where the block is shown

Owner report: "let me start ollama from anywhere we translate. don't force me to navigate when you can fix right at the spot". Screenshot: `start-ollama-in-place.png` (Audit > Overview, Urdu row: "Ollama is not running. Start it on Setup > Engines." twice, with Open Engines).

## Cause

- `extension/src/causes.ts` worded `ollama_not_running` as "Start it on Setup > Engines." with an Open Engines button, so every card and run bar sent the person to another tab.
- Overview language rows showed the failure twice: the run bar (anchored in the row) and the row's own result line.
- Translate's engine checklist offered only Open Engines for "The engine is not running".
- `engines pull`, `trial` and `remove` sent only a summary sentence for a stopped Ollama, with no cause code, so their run bar had no button at all.

## Fix

- `extension/src/screens/ollamaStart.ts`: the one start handler (`engines ollama start`, owner go-ahead only from a click) used by the Engines tab and every in-place button.
- `ollama_not_running` now carries an in-place fix: a one-click Start Ollama token on every cause card and run bar (redeemed by the screen host, same gate as Allow Changes); Open Engines only where this PC has no start command.
- Translate engine card: Start Ollama beside "The engine is not running", with the start's run bar in the card.
- The blocked state clears itself: Overview row lines and the Translate result card drop once a newer engine check says Ollama runs; a successful start rechecks the tab.
- Overview model runs show their result once (result line plus the cause's button), not twice.
- `hub/cli/engines.py` `_failure` reports the `ollama_not_running` cause; the CLI sentence names `translate.py engines ollama start`.

## Verification

- Extension unit tests for causes, host, kit, overview, translate, engines; Python `test_engines_commands.py`, `test_causes.py`.
- Visual check in a real VS Code window: not done.

## Finish Report (2026-12-03)

Scope: VS Code extension (TypeScript), dashboard JavaScript and CSS. The Python change of the original fix was verified and not altered.

### Defects found in review and corrected

- Overview model runs that exited cleanly but wrote nothing (every text held back, or every write refused) showed the green "done" sentence. The line now shows the cause at attention level with its button.
- An Overview row blocked by a stopped Ollama lost its button when a later run took the run bar. Each result line now carries its own cause button (`ownFix`), converted to a fresh token on every draw.
- A newer, unrelated line for the same target could be removed when Ollama came up. The blocked marker is now stored on the line itself.
- Cause cards named no run slot, so the start's progress appeared in the header. The card's button now carries a slot drawn under it; tabs with several cause cards use distinct slot names.
- The Translate result card cached a one-use token, leaving its button dead after one click. Only the counts are cached.
- The Translate result card disappeared once Ollama answered, even after a run that had written texts. Such a card now stays with its counts and Open Log; only the cause is removed. A card that counted nothing written is still removed.
- The run bar of a failed start carried the spent token. The frame is posted again after the token is retired.
- A click refused because the screen was busy, or made with an outdated token, showed nothing. A sentence under the button now says why and what to press.
- Two screens could send the start command at the same time. The run service refuses the second and reports it on that screen's run bar.
- On Setup > Engines with no start command, the warning had neither a button nor directions. The sentence now points at the Ollama step on that tab.

### Warnings on touched screens and their fix

- Overview row or card result line: Start Ollama (Open Engines without a start command), Open Review, or the cause's own button; otherwise the fix sentence in the line.
- Translate engine card, "The engine is not running": Start Ollama, or Open Engines.
- Translate result card: the cause's button, or the engine card's Start Ollama; after the cause is cleared, the retry sentence.
- Failure cards on Reports, Translate parts and other tabs: the cause's button with its run slot.
- Refused click: plain sentence under the button.

### Verification

- `npx tsc -p .` in `extension/`: no errors.
- `node --test` on the 46 unit test files that reference the touched modules or screen scripts: 1306 passed, 0 failed.
- `node tools/l10n.js --check`: bundle up to date.
- `python -m pytest scripts/.shared/hub/tests/test_engines_commands.py scripts/.shared/hub/tests/test_causes.py`: 43 passed.
- Visual check in a real VS Code window: not done. No Ollama process was started.

### Known limits

- The three limits found by this review (a doubled Start Ollama on a row and its run bar, no line for a refused start on Setup > Engines, and an older engine check clearing the blocked line) are resolved by the follow-up below.

### Follow-up: start hardening

- The tool's wait for a started server reports checks made of the limit (31 checks, one per second) as run progress. A server that never answers ends the run with the `ollama_no_answer` cause, worded with Start Ollama.
- Only an engine check begun after the failed run counts as proof that Ollama is back (`CheckResult.startedAt`).
- The Translate result card no longer waits for the count of written texts before its cause changes, and it is no longer removed when Ollama answers. This replaces the earlier rule about removing a card that counted nothing written.
- A failed start draws Start Ollama once: the run bar's copy steps aside when the card on screen holds the same button. "Out of date" notes are dropped on the next run, check or tab switch.
- `hub/engines/startguard.py` holds one operating-system lock for starts from any window, console or dashboard. A server already answering is reported, not launched again; a start under way is waited for. The setup fix refuses while the lock is held.
- A start confirmed on Setup > Engines during another Setup run shows its own line on the Ollama step.

### Follow-up: Run Again

- `extension/src/screens/runAgain.ts` is the one implementation for the run bar, the Overview row line and the Translate result card. Other tabs use it through the run bar.
- Run Again is offered once Ollama answers. Its click only opens the blocked run's confirmation again, inline; the run starts from that confirmation. The owner go-ahead of the Start Ollama click is not reused, and nothing starts by itself.
- A run that wrote part of its texts is asked about again with the current count.

### Follow-up: verification

- `npx tsc -p .` in `extension/`: no errors.
- `node --test` on the 61 of 66 unit test files that reference the touched modules or screen scripts: 1507 passed, 0 failed.
- `node tools/l10n.js --check`: bundle up to date.
- `python -m pytest` on `test_engines_commands.py`, `test_causes.py`, `test_setup_fixes.py`, `test_setup_cli.py`, `test_setup_restart.py` in `scripts/.shared/hub/tests/`: 101 passed, 1 skipped.
- Visual check in a real VS Code window: not done. No Ollama process was started.

### Follow-up: known limits

- The bounded wait runs in the tool's process, not in an extension timer. Closing the panel does not end it; extension shutdown does. Stop during the wait ends the process tree on Windows, which can include the server just started.
- The lock does not cover Ollama started outside the tool, the program move and restart paths, or the time after the setup fix has launched the program.
- Run Again offers are held in memory: a window reload or a dismissed run bar loses them.
- A server started outside the tool is noticed at the next engine check.
- The unused model files card can keep its own "not running" outcome text beside Run Again.
- Run Again for review redo, benchmark, speed, meaning check and the engine pull, trial and remove runs relies on the shared host path and has no test of its own.

### Second follow-up: hardening

- Stop during the wait no longer ends the started server. On Windows `hub/engines/detach.py` starts it through a short go-between that exits at once, so the run's process tree does not contain it. The setup fix and restart start paths use the same function.
- The setup fix holds the start lock until the server answers or the 31 checks run out, reports progress, and ends with a stated reason when there is no answer.
- A model run must declare `repeat` (`confirm`, `never` or its own question). The field is required by type for every run that can carry the owner go-ahead, so a missing declaration does not compile; a later step declared `confirm` gets no offer and a log line.
- The comparison and meaning-check tools did not report a stopped Ollama as a cause, so their runs could not be offered again. Both report it now.
- A run blocked by a stopped Ollama leaves no sentence of its own on Review, Problems, Benchmark or Issues; the run bar words it. The unused model files card words its blocked removal on every draw.
- Run Again of a redo with none of its texts left in the list, or of a benchmark whose choices changed, says so instead of asking.
- The retranslation question of a blocked fix-and-retranslate names the languages.
- A card's button inside a closed section no longer counts as on screen when the run bar's copy is hidden.
- Two tests that predate this work expected the earlier command-line sentence and an immediate end of the setup start; both were updated.

### Second follow-up: Start Ollama at sign-in

- Setup > Engines has a card with a switch, off by default. `engines status` reads the state; `engines ollama-signin status|on|off` is the same from a console.
- Windows only, per user: one `Run` value named `SaropaTranslateOllama` holding the Start command. Only that value is written or removed. Another entry naming Ollama (Run values, Startup folders) is reported and no duplicate is added. An entry turned off in Windows startup settings is reported as off.
- Turning on needs the owner go-ahead from the confirmation click. Other systems get a plain note.
- Not detected: scheduled tasks, services, and shortcuts whose name does not say Ollama.

### Second follow-up: warnings and their fix

- Sign-in entry out of date: Update Entry and Turn Off. Entry turned off in Windows: the sentence names Windows Settings > Apps > Startup, with Turn Off. Two entries: Turn Off. Entries unreadable: Check Again.
- Blocked model removal: the sentence names the Ollama step; the run slot holds Start Ollama, then Run Again.

### Second follow-up: verification

- No registry value or startup entry was written on this PC; tests use a fake entry store, a fake registry and temporary folders. No Ollama process was started.
- The Windows go-between, the registry reader and the card in a real VS Code window are unverified on a live system.

### Third follow-up: sign-in start, redo repeat, meaning check

- The sign-in entry runs a copy of `hub/engines/signin_launch.py` with `pythonw.exe` from `signin/` in the tool's settings folder. The program gets a hidden console that its helpers share. An entry of the earlier form reads as out of date, with Update Entry.
- Scheduled tasks with a sign-in or boot trigger (`schtasks /query /xml ONE`) and automatic services (registry reads, including a wrapper's `Parameters\Application`) that name Ollama count as other entries. A task or service source that cannot be read is named on the card with where to look and Check Again.
- Run Again of a redo previews only the texts whose value and journal entry are unchanged since the question, and asks with the preview's count. The preview leaves the offer in place. The offer ends when no text is left.
- The meaning check names a stopped Ollama for other transport failures when a following version request fails for a reason other than a timeout.
- `hub/engines/detach.py` uses two go-betweens: the second starts the program only after the first has ended, so no parent chain leads from a run to a started program.
- Setup > Engines and `engines status` / `ollama-signin status` report the last sign-in start. The launcher waits at most 120 seconds, asks only `/api/version` and writes `last.json`.

### Third follow-up: warnings and their fix

- Failed or unfinished last sign-in start while Ollama is not running: Start Ollama in the card; without a start command, the sentence names the Ollama step. Once Ollama runs it is neutral information.
- Entry out of date: Update Entry and Turn Off; when it cannot be rewritten, the sentence says what to install, with Check Again and Turn Off.
- Entry turned off in Windows, two entries, unreadable entries: unchanged.
- Unread task or service list, missing `pythonw.exe`, command line too long: neutral information with where to act and Check Again.

### Third follow-up: verification

- `npx tsc -p .` in `extension/`: no errors.
- `node --test "out/test/unit/*.test.js"`: 1555 passed, 0 failed.
- `node tools/l10n.js --check`: bundle up to date.
- `python -m pytest` on 16 files in `scripts/.shared/hub/tests/` and `scripts/.shared/i18n/tests/`: 292 passed, 1 skipped, 2 failed; both failures are in `test_l10n_config.py` and concern the set of locale files, which this work does not change.
- `python -m pytest` on `test_package_check.py`, `test_us_spelling.py`, `test_entry_dispatch.py` in `scripts/.shared/tests/`: 111 passed, 1 skipped.
- Real Windows processes with Python stand-ins (`test_engines_detach_real.py`): a tree kill ends a plain child and spares a started one, including kills at 12 moments around the start; the entry's command line runs hidden against a stand-in server and records the answer.
- The task and service readers ran read-only on this PC. No registry value, startup entry, task or service was written. No Ollama process was started.

### Third follow-up: known limits

- A real sign-in, the real Ollama program under the hidden console and the card in a VS Code window are unverified.
- A sign-in at which Windows does not run the entry leaves the earlier record, shown with its date.
- The launcher asks the port of the engine settings; a different `OLLAMA_HOST` port reads as no answer.
