# WS08: screenshots of every report page

**Status: Closed 2026-11-30.** Agent work: an agent takes the screenshots; the owner looks at them with the release build's screenshot set (BUILD_PLAN W4-Z). Remaining agent work is listed in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Plan: `plans/history/2026.12/2026.12.13/ws08_reports_dashboard.md` task 5 (plan 10.5) and a LOCAL-VERIFY item.

**Why:** the owner signs off the report pages by sight: both themes, wide and narrow, with real data,
no data and an error.

**Prerequisite:** an audit file from a real project (see
[WS07_AUDIT_COUNTS_AND_SETTINGS_ON_WINDOWS.md](WS07_AUDIT_COUNTS_AND_SETTINGS_ON_WINDOWS.md)).

## Steps

```bat
py -3 scripts\translate.py report --audit <path to audit json> --format html --out reports\out
```

Ask Claude on the PC: "take the WS08 screenshots". It opens each page at 1280 px and 380 px, light
and dark, populated, empty and error, and saves them to `reports\screenshots\` (git-ignored).

Also: open one report file in a browser and run the `report` line again to the same `--out`.

## Pass

Every page readable in every state; the rerun with the file open replaces it or gives a clear error.

## Record

Look at the screenshots; tell the project chat "screenshots OK" or what to change.
