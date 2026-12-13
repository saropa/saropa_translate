# WS23: key scan on the real projects

**Status: Closed 2026-11-30.** Agent work, not owner work: moved. Remaining agent work is listed in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Plan: `plans/history/2026.12/2026.12.13/ws23_key_scan.md` task 5 and a LOCAL-VERIFY item.

**Why:** the two-way key scan (keys used in code but missing from catalogs, and catalog keys no code
uses) was tested on fixture trees only. The config audit lists known cases to match: saropa_lints
9 missing keys in 13 locales, saropa_log_capture orphans, jupiter 51 missing keys.

**Prerequisite:** [HUB_PROJECT_SETUP_PREREQUISITE.md](HUB_PROJECT_SETUP_PREREQUISITE.md).

## Steps

```bat
py -3 scripts\translate.py keyscan scan <project>
```

Run for every registered project. Do not run `keyscan remove` without a preview and a migration
approval.

## Pass

The known cases above are found; every other difference from the config audit is explained;
Windows paths show correctly in the output.

## Record

Paste the outputs in the project chat.
