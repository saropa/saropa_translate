# WS05: read every real catalog, and the byte-exact round trip

**Status: Closed 2026-11-30.** Agent work, not owner work: moved. Remaining agent work is listed in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Plan: `plans/history/2026.12/2026.12.13/ws05_adapters.md` task 5 and the LOCAL-VERIFY half of task 6.

**Prerequisite:** [HUB_PROJECT_SETUP_PREREQUISITE.md](HUB_PROJECT_SETUP_PREREQUISITE.md).

## 1. Entry counts per project

**Why:** the adapters were built from assumed shapes (open item 8: html_tm, ts_registry and others).
Real files confirm or correct them.

```bat
py -3 scripts\translate.py audit <project> --stdout > %TEMP%\<project>_audit.json
```

Ask Claude to compare the entry counts per resource and locale with plan section 2 and
`docs/CONFIG_AUDIT_2026-11-29.md`.

**Pass:** every count matches, or each difference is explained.

## 2. Render round trip on real files

**Why:** `render(original, {})` must give back the exact bytes, including CRLF line endings, a BOM,
Unicode escapes and key order. The cloud built CRLF and BOM cases from bytes only.

Ask Claude on the PC: "run the WS05 render round trip on every registered catalog". It reads each
file, renders with no change, and compares bytes. It writes nothing.

**Pass:** every file identical; any difference listed with the file and first differing byte.

## Record

Paste the counts and the round-trip summary in the project chat.
