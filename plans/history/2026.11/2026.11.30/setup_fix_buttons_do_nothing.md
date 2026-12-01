# Setup check Fix buttons do nothing

The Fix buttons of the extension's Setup check appeared to do nothing: every confirmed fix was refused, and the only sign was the run bar at the top of the screen, out of view from the setup list. The same screen reported that whether Ollama is running could not be checked while another extension's agent variable was in VS Code's environment.

## Finish Report (2026-11-30)

### Cause

- Another extension sets `CLAUDE_AGENT_SDK_VERSION` in the environment all extensions share. The released 0.2.2 package does not remove it from a clicked run, so `click_confirmed` refused the click, `setup fix` fell back to its typed prompt, read the closed input and printed "Not applied." with exit code 1. The removal was already in the source (`extension/src/pageGate.ts`) but not in the installed package.
- The run bar is not sticky, so the outcome was off screen.
- The Ollama probe used the go-ahead client, which refuses on any agent variable, including on an automatic status check.

### Changes

- `extension/src/screens/tabs/settings.ts`, `dashboard/js/screens/tabs/settings.js` and `settings.css`: the confirmation, progress, Stop and outcome of a fix show in its own row, with Open Log. A click on a step that is gone says so.
- `extension/src/screens/tab.ts`, `screenPanel.ts`: optional `TabContext.log`; a failed fix is written to the extension's developer console log. The extension has no output channel by design.
- `scripts/.shared/hub/cli/setup.py`: a refused or failed clicked fix writes its reason to stderr, naming agent variables when they caused it. The unused `interactive` parameter is gone.
- `scripts/.shared/hub/setup/live.py`: the status probe uses the read-only `OllamaReader` (it can only send GET requests), and `SubprocessRunner.spawn` refuses in an agent session.
- `extension/l10n/bundle.l10n.json`, `dashboard/strings/settings.en.json`, `hub/l10n/locales/en/setup.json`: new strings.
- `CHANGELOG.md`: entries in the open Unreleased section.

### Hardening and review

A medium-level code review of the first version reported 8 findings.

| Finding | Result |
|---|---|
| With the ungated probe, an agent session could be offered and apply Start Ollama | Fixed: the spawn itself refuses on agent variables |
| A failed fix showed a generic line, since reasons went to stdout | Fixed |
| A second fix took over the first one's progress | Fixed: one fix at a time, other Fix buttons disabled |
| Fixing the last item closed and moved the section, hiding "Done" | Fixed |
| A non-HTTP answer on Ollama's port crashed the whole check | Fixed: not checked |
| A slow server read as not running and offered Start | Fixed: not checked |
| "Done" overstated a server start | Fixed: "Start command sent" |
| Outcome lines outlived their truth | Fixed: dropped once a newer check contradicts them |

Also hardened: a running fix has a Stop in its row (runs have no time limit), the progress stays when a recheck drops the row, a run that throws or never starts still ends in the row. Fix state lives in the host's tab memory, so it survives closing and reopening the panel. The confirm id is single use and the confirm bar locks after one click.

Not changed: only `CLAUDE_AGENT_SDK_VERSION` is removed from a clicked setup fix. Any other agent variable still refuses it, by the gate's design, and the row now names the variable.

### Verification

- `npx tsc -p .` in `extension/`: clean.
- Full extension unit suite: 830 tests, 830 passed. `settings.tab` re-run after: 30 of 30.
- Python, each run on its own: `test_setup_prereqs` 28, `test_setup_cli` 11, `test_click_confirm` 12, `test_setup_checks` 26, `test_setup_fixes` 15 (1 skipped), `test_setup_instructions` 7, `test_setup_store_safety` 30, `test_cli_dispatch` 13, `test_daemon_server` 29: all passed.

### Limits

- Nothing was tried in a real VS Code window, and no real fix, Ollama start or download was run.
- The version was not changed and no package was built or installed, so the installed extension keeps the defect until it is rebuilt.
- A fix that applied but could not be logged still shows "Done" without the logging warning.
- Other actions of the Settings tab (save, drive test, build) still report a failure on the run bar and the notice at the top of the tab.

### Create All Missing Folders (added after the report above)

- The Setup check shows the button when two or more missing-folder items are open. One inline question lists every folder; one click then runs `setup fix <id> --expect <change>` once per folder, so the CLI makes the folders with the same click gate, checks and log as a single Fix. No file operation was added to TypeScript.
- A count ("Creating folder X of N") with Stop shows while it runs, then one outcome line per folder, each dismissed on its own. Parents are created first, a folder named twice is created once, a failed folder does not stop the others, and Stop or a run that cannot start does.
- `setup fix` has a new `--expect TEXT` option (`docs/contracts/setup-check.md`): it refuses when the change it would make now differs from the one shown. Single fixes pass it too.
- A medium-level review reported 7 findings, all fixed: Dismiss during a batch broke the loop; Stop between two runs was ignored; the CLI could create a path other than the one listed; closing one outcome closed all; a skipped folder's line vanished at the recheck; nested or duplicate folders reported a false failure; the "already running" note outlived the batch.
- Verification: `npx tsc -p .` clean; extension unit suite 843 of 843 in the working tree; Python `test_setup_prereqs` 28, `test_setup_cli` 11, `test_click_confirm` 13, `test_setup_checks` 26, `test_setup_fixes` 15 (1 skipped), `test_setup_instructions` 7, `test_setup_store_safety` 30, `test_cli_dispatch` 13, `test_daemon_server` 29, `test_l10n_hardcoded` 11: all passed. Not tried in a real VS Code window.

### Test checklist

1. With two or more folders missing, Setup check shows Create All Missing Folders; with one or none it does not.
2. Click it: one question appears under the button and names every folder. Cancel changes nothing.
3. Click it again and confirm: a count runs, then one "Done" line per folder, and the folders leave the list.
4. Close one outcome line: the others stay.

### Commit check

On an export of the staged index alone: `npx tsc -p .` clean; extension unit suite 863 of 863; `test_setup_prereqs` 28, `test_setup_cli` 11, `test_click_confirm` 13, `test_setup_checks` 26, `test_setup_fixes` 15 (1 skipped), `test_setup_instructions` 7, `test_setup_store_safety` 30, `test_cli_dispatch` 13, `test_l10n_hardcoded` 11, `test_daemon_server` 29: all passed. The string bundle matches what `npm run l10n` writes. The changelog entries were already committed in the root `CHANGELOG.md`.

