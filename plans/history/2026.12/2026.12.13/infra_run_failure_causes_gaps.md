# BUG: Run failure causes, remaining gaps

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-02
Area: Tooling
File: `extension/src/screens/tabs/issues.ts`, `problems.ts`, `overview.ts`; `dashboard/js/app.js`
Locales: all
Severity: Low

---

## Summary

Failed runs now name a cause and a fix (`docs/analysis/run_failure_causes.md`). Two things are left.

1. Runs started without `resultInTab` show the run bar, and some tabs also set a note from the same `outcome.summary`. The same sentences then show twice. The double showing predates the causes; the sentences are now longer.
2. The standalone dashboard's background helper job rows (`dashboard/js/app.js`, `pages.js`) were not checked for cause wording.

---

## Attribution Evidence

```bash
grep -rn "outcome.summary\|out.summary" extension/src/screens/tabs/
```

---

## Reproducer

Code reading only; not run in VS Code.

---

## Suggested Fix

1. Per tab: mark the run `resultInTab` where the tab has its own note, and keep the cause button in that note.
2. Pass `saropa-cause:` lines through the helper's job record and word them in the dashboard.

---

## Changes Made

1. Results shown twice. Every tab run whose failure goes into the tab's own line now passes `resultInTab`, so the run bar shows the spinner while the run goes and steps aside once it ends; the cause's fix button lands in the clicked card (`frame.js` `paintLone`) and the line carries Open Log:
   - Languages: Keep (default languages) and the names kept in English. Both lines now carry the log (`logRef`) and draw Open Log (`dashboard/js/screens/tabs/languages.js`).
   - Settings: a save with no row of its own (chips, times, folder lists). The notice carries the log (`noticeLog`, tied to the notice's words so a later notice never shows an old log).
   - Review: the earlier-redos read, the backup read and the redo preview (their lines already had Try Again and Open Log).
   - After Translating: where the app's files are, the step switches and adding or removing a step (their lines already had Open Log; a Stop of a multi-step add still shows the bar's summary, `stopNote`).
2. Dashboard helper job rows: already done on main before this fix (`dashboard/js/components.js` `causeWords` reads the job's `cause_code` and says the plain sentence from `jobs.cause_word.*`; changelog 0.9.0 "The background helper's job rows say a failed job's cause").

Left as they are, on purpose:
- Lines filled only when a run never started (`busy`, `disabled`, `no_tool`: Translate's step refusal, Settings' `noteRefusal`): no run bar shows then, so nothing is said twice.
- Review row errors from a redo or a glossary add, and the Benchmark, Engines and Problems notes: they hold no log, or a stopped Ollama is said only on the run bar with its Start Ollama button. Hiding the bar would lose the log or that sentence. The repeat there is the cost of keeping both.

## Tests Added

- `extension/test/unit/languages.tab.test.ts`: Keep and a name change run with `resultInTab`; a failure keeps its reason and log on the line, and the screen draws one Open Log per failed line.
- `extension/test/unit/settings.tab.test.ts`: a failed row-less save runs with `resultInTab` and its notice carries the log; a later Saved carries none.
- `extension/test/unit/review.controller.test.ts`, `after.tab.test.ts`: the reads and the After Translating changes run with `resultInTab`.

Extension unit suite: the same 29 failures as clean main (fixed by a parallel thread), none new.

