# WS07: reproduce the plan 3.1 counts, and settings on Windows

**Status: Closed 2026-11-30.** Part 1 (plan 3.1 counts) is agent work: moved. Part 2, read side verified by an agent on the owner's PC, 2026-11-30: `settings show` and `projects list` print drive-letter paths correctly (`D:\src\jupiter-tablet`), `settings history` prints `[]`, `keys list` prints "No keys are stored." The `settings set` with the file held open is agent work. Remaining agent work is listed in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Plan: `plans/history/2026.12/2026.12.13/ws07_cli_audit.md` task 7 (phase 1 acceptance) and its LOCAL-VERIFY items.

**Prerequisite:** [HUB_PROJECT_SETUP_PREREQUISITE.md](HUB_PROJECT_SETUP_PREREQUISITE.md).

## 1. Plan 3.1 counts

**Why:** the hub audit must find the damaged values the manual count found (plan 3.1, method in
`docs/DAMAGED_CATALOG_COUNTS.md`). This is the phase 1 acceptance test.

```bat
py -3 scripts\translate.py audit <project>
py -3 scripts\translate.py findings <project>
```

Run for every registered project, then ask Claude to compare the totals with plan 3.1.

**Pass:** counts within explained differences of plan 3.1.

## 2. Settings and registry on Windows

**Why:** only tested on Linux paths.

```bat
py -3 scripts\translate.py settings show
py -3 scripts\translate.py settings set shared ui_locale fr --reason "windows test"
py -3 scripts\translate.py settings history
py -3 scripts\translate.py settings set shared ui_locale en --reason "windows test undo"
```

Then open `%LOCALAPPDATA%\saropa-translate\settings\shared.json` in Notepad (leave it open) and run
the `set` line again.

**Pass:** drive-letter project paths show correctly; the `set` with the file open in Notepad
succeeds or gives a clear error (no traceback, no half-written file); history lists both changes.
The key section shows each engine's status, or "key store not available" (see
[WS20_DPAPI_KEY_STORE.md](WS20_DPAPI_KEY_STORE.md)).

## Record

Paste the outputs in the project chat.
