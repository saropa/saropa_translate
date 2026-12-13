# WS02: span round trip over every US English source string

**Status: Closed 2026-11-30.** Agent work, not owner work: moved. Remaining agent work is listed in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Plan: `plans/history/2026.12/2026.12.13/ws02_spans.md` task 6 (plan 3.5).

**Why:** the span parser (placeholders, ICU, HTML) must split and re-join every real US English
source string unchanged. The cloud tested fixtures only; about 90,000 real strings were never run.

**Prerequisite (one of):**
- the US English corpus export, WS16 task 3 (`tests/corpus/<project>.jsonl`), or
- [HUB_PROJECT_SETUP_PREREQUISITE.md](HUB_PROJECT_SETUP_PREREQUISITE.md), so a session on the PC
  reads the catalogs through the WS05 adapters.

## Steps

Ask Claude on the PC (or in the project chat once the corpus is exported): "run the WS02 task 6 span
round trip over every project". It runs `hub.spans` parse then join on every US English source
string and lists every string where `join(parse(s)) != s`.

## Pass

Zero mismatches, or every mismatch explained in the plan and a fix task opened.

## Record

Paste the per-project counts (strings, mismatches) in the project chat.
