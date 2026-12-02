# BUG: Run failure causes, remaining gaps

**Status: Open**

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
