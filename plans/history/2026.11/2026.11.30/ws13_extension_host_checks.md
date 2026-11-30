# WS13: the extension on the real PC (LOCAL-VERIFY)

**Status: Closed 2026-11-30.** Obsolete. It tested the old extension (status bar menu, start-up "Fix now" popup, old dashboard pages), which the rebuild on build/integ replaces (start-up popup removed in W2-1; old pages scheduled for removal in W4-1). Replaced by `bugs/human/EXTENSION_ON_REAL_PC.md`.

Plan: `plans/history/2026.11/2026.11.30/ws13_extension.md` tasks 1-5 and 7, and the owner's 2026-11-29 request that
the extension manage prerequisites (setup check and fixes, with permission).

**Why:** the cloud ran 124 unit tests (`npm test`) with a fake HTTP layer, a fake process runner and
a stand-in DOM. It could not start VS Code (the VS Code download is blocked in the cloud), the real
daemon on Windows, `py -3`, winget or the real hub folder.

**Prerequisite:** the steps at the top of [WS13_EXTENSION_SCREENSHOTS.md](WS13_EXTENSION_SCREENSHOTS.md)
(npm install, compile), and a stored PC profile (`py -3 scripts\translate.py pc_profile --write`).

## Steps

1. **Integration test.** In `extension\`: `npm run test:integration`. It downloads VS Code once into
   `extension\.vscode-test\` (git-ignored), starts it with only this extension, and prints
   "WS13 integration checks passed". Then `npm test` (expect 124 pass, 0 fail).
2. **Setup check on start.** Start the Extension Development Host (see the screenshots file). Within a few seconds a warning
   appears when anything needs attention: "Translation setup: N item(s) can be fixed with a click, M
   need steps by hand." with **Fix now** and **Show setup**. With everything installed and current,
   nothing appears; the command **Saropa Translate: Check translation setup** then says "The
   translation setup is ready."
3. **A fix without the daemon.** Choose **Fix now**, pick a harmless item (a missing cache folder).
   A dialog shows the preview lines (and the download size for a model). Press **Apply fix**. A
   terminal opens with `py -3 ...\translate.py setup fix <item>`; it asks for "yes". Type `yes`. Expect
   the CLI's "done" line; run **Check translation setup** again and the item is gone. Pressing Cancel
   on the dialog, or typing anything but yes, changes nothing.
4. **A fix with the daemon.** Start `py -3 scripts\translate.py daemon serve`. Repeat step 3 with
   another item: no terminal this time; the outcome appears as a notification ("Fixed ..." or the
   hub's reason). On the dashboard's Setup page, **Show what the fix changes** then **Fix it** does
   the same.
5. **Upgrades.** With `saropaTranslate.setup.checkUpdates` on (default), an older Ollama or Python
   shows as an upgrade item; fixing it runs the winget upgrade only after the click (and, without the
   daemon, the typed yes).
6. **Before a run.** With an item still needing attention, use the status menu's **Resume a job** or
   **Run a job now**: a dialog asks first (Show setup, Run anyway). Cancel leaves the job unchanged.
7. **Job controls.** Pause, resume, cancel, priority and move from the status menu each show
   "Done: ..." or "Refused: <reason>", and the status bar follows within one poll (5 s).
8. **Read-only report.** Stop the daemon. **Refresh status**, then **Open dashboard**: the pages show
   the newest audit (the same numbers as `translate.py report --format md`). Rename the audits
   folder for a moment: the pages show the error state with the reason, and a warning says no report
   could be read. Put the folder back.
9. **Browser.** With the daemon running, **Open the dashboard in the browser** opens the live
   dashboard without a token in the address bar.

## Pass

Every step shows its outcome; no fix, download or upgrade happens without the click (and the typed
yes in a terminal); the session token never appears in a URL, the output channel or a notification.

## Record

Paste "WS13 host checks pass" (or the step number and what happened) into the project chat.
