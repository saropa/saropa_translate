# WS08: the live dashboard actions on a real project

**Status: Closed 2026-11-30.** Superseded. The same actions (quality levels, model choice, keys, unused-text removal) are now clicks in the new VS Code extension screens (build/integ). The owner check moved to `bugs/human/EXTENSION_ON_REAL_PC.md`.

Plan: `plans/history/2026.12/2026.12.13/ws08_reports_dashboard.md` open items 5 and 6 (LOCAL-VERIFY).

**Why:** the cloud tests sent every dashboard action through the real daemon server and hub calls,
and a headless Chromium on Linux clicked each one against copies of two fixture projects. Nobody has
clicked them on Windows, with the real hub folder, a real registered project and the DPAPI key store.

**Prerequisite:** [HUB_PROJECT_SETUP_PREREQUISITE.md](HUB_PROJECT_SETUP_PREREQUISITE.md) and one
project whose migration is approved. Use a project you can reset with git: these steps write to it.
Commit or stash its work first.

## Steps

```bat
py -3 scripts\translate.py audit <project>
py -3 scripts\translate.py daemon serve
```

Your browser opens the dashboard. Then:

1. **Quality levels.** Pick the project and one language, press **Queue**. A count appears first
   ("N of M matching strings would change"). Press the confirm button. Expect "Done: N strings
   changed." and "K translation jobs were queued." The N must equal the count shown before.
2. Still on **Quality levels**, tick two strings in the list and press **Block**. The count says 2.
   Type a reason, confirm, and check the two strings now show "blocked".
3. **Model choice.** The page lists every model with Measured, Vendor scores only or Not tested
   (it no longer says the results are unavailable). Press one **Choose ...** button. Expect "Saved."
4. **Configuration > API keys** (only when an engine needs a key): add a throwaway key. The row turns
   "present" with Replace and Delete; delete it and the row turns "absent". The value never shows.
5. **Key scan.** Under "Unused in code", tick one key you really want gone, press **Preview
   removal**, read the diff, press **Remove**. Expect "Removed N translated values" and a list of the
   US English source files to edit by hand. The source file itself is unchanged.
6. In the project folder, run `git status` and `git diff`: only the translated catalogs and the
   `.saropa-translate` history changed. Reset with `git checkout .` if this was only a test.

## Pass

Each action shows its outcome; a refused action shows "The hub refused the action" with the reason
under it, never a bare "failed"; no key value appears anywhere; the US English source is untouched.

## Record

Paste "WS08 live actions pass" (or what went wrong) into the project chat.
