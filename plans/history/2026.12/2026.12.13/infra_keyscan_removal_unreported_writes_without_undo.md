# BUG: Unused-Text Removal Can Delete Translations Without a Result Line or Undo

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-05
Area: Tooling
File: `extension/src/screens/tabs/problems.ts` (line ~2242), `scripts/.shared/hub/cli/keyscan.py` (line ~423), `scripts/.shared/daemon/hub_backend.py` (line ~313)
Locales: all
Severity: High

---

## Summary

Some endings of an unused-text removal leave translations deleted with no result line or no one-click Undo, and one line says a backup is kept without offering it. Every removal should claim only what happened, and everything deleted should have Undo.

---

## Attribution Evidence

```bash
grep -rn "_record_file_run\|removalWritten" scripts/.shared extension/src
# scripts/.shared/hub/cli/keyscan.py:433, 467
# extension/src/screens/tabs/problems.ts, problemsModel.ts
```

---

## Reproducer

Found by reading the code; not reproduced by a test.

| Gap | Case | Produced | Expected |
|---|---|---|---|
| a | A removal is stopped, or raises, after writing some values | No result line, no Undo (the run backup exists) | A line saying what was removed, with Undo |
| b | Recording the file run fails (`BackupError`) | No Undo button; the line still says "A backup is kept." | The line says Undo is not available and how to get the texts back |
| c | The removal's answer cannot be read | Warning to Refresh, with the log; no Undo for anything deleted | Undo for whatever the run deleted |
| d | Dashboard removal (`hub_backend.py`) | Not reviewed against these rules | Same rules as the CLI and the extension |
| e | The last round of changes (fixes for the second review) | No code review | Reviewed |

---

## Root Cause

- a: in `hub/cli/keyscan.py` `_write`, the `except BaseException` branch calls `end_run` and re-raises before `_record_file_run`, so no whole-file run is recorded and no JSON answer is printed. A stopped process never reaches that line either. In `problems.ts`, an outcome that is not OK and has no `written: true` ends the rows and returns with no result line and no Undo. The `except BackupError` branch around `apply_removal` reports "nothing was written" whatever was written before the error was raised; whether a later file can raise it after earlier writes is unchecked.
- b: `_record_file_run` returns `None` on `BackupError`, so the answer has `written: true` and `backup_run: null`. `problems.ts` (line ~2325) passes a null Undo to `setResult` but keeps the "A backup is kept." sentence.
- c: in `problems.ts`, `written === null` (line ~2258) shows the Refresh warning and returns before `backupRunOf`. An unreadable answer from a run that is not OK takes the earlier failed branch, which turns the rows red.
- d: observed by reading only: `_remove` never calls `file_undo.finish`, the answer of `_keyscan` carries no run id, the `end_run` report is discarded, and an exception after a write propagates with no answer. The rest of the path is unreviewed.
- e: process gap.

---

## Suggested Fix

- Record the whole-file run in every ending that follows a write, including the exception path, and answer with the counts and run id.
- Choose the run id (or report it) before the first write, so a screen can offer Undo after a stop or an unreadable answer.
- When no Undo can be recorded, say so in the line and name how to restore from the run backup; the line needs a fix or that sentence (`docs/UI_STYLE_GUIDE.md` 7.11).
- Review the dashboard removal path and give it the same Undo and claims.
- Run a code review over the last round of changes.

---

## Changes Made

---

## Tests Added

---

## Commits

---

## Environment

- saropa_translate commit: the commit that adds this report (parent `7b37980e`)
- Python version: 3.14
- Source: `plans/history/2026.12/2026.12.05/keyscan_remove_shared_english_file.md`

---

## Closing (2026-12-13)

Every gap in the table is fixed on main:

- a, b, c: `fd026b4` (fix: report and offer Undo for every ending of an unused-text removal). An error or stop after a write records the whole-file run and answers with the count and run id; the run id and backup folder are printed before the first write (`keyscan remove --record-run RUN` records a cut-off run); a failed Undo record says Undo is not available and names the backup folder instead of "A backup is kept."; a stopped or unreadable removal in Problems records the run from its log and offers Undo.
- d: same commit for the dashboard and agent removal (records the run, returns `backup_run`), and `047abb8` keeps the original error when closing the run fails.
- e: `047abb8` is the review pass over that round.

Tests: `scripts/.shared/hub/tests/test_keyscan_cli.py`, `scripts/.shared/daemon/tests/test_daemon_live_actions.py`, `extension/test/unit/problems.controller.test.ts`.
