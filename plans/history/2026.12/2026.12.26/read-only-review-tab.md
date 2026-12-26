# Review tab on a read-only project

A protected project (saropa_lints) can never be allowed, yet its Review tab drew Allow Changes, and every click answered "The screen was out of date". The tab also kept offering actions that the tool refuses for such a project.

## Finish Report (2026-12-26)

Scope: Python untouched; VS Code extension and dashboard screen changed.

### Original defect and fix

The Review screen looked only at "not approved". No one-click token is issued for a read-only project, so the click fell through to the stale-screen line. The view now carries a `readOnly` flag: the screen shows the neutral sentence "Saropa Translate never changes this project." with no button, the sidebar count and color are dropped, and Edit, Import and Redo refusals say the same.

### Defects found in review, now fixed

- The closed "More tools" header kept a warning mark for a refused backup preview that nothing can clear.
- Over every project, a read-only open folder turned the headline neutral and hid the next step for the other, writable projects.
- A failed protection check (Python missing, a crash, a timeout) sends exports to the tool's folder, which read as "read-only". The Review check now reports `protectionUnknown`, and such a project keeps Allow Changes.
- Approve, Lock, Unlock, Restore Old, Redo, Use English, Import Corrections, the mark-changed button and the step list were still offered on a read-only project. They are no longer drawn. Keep, Keep New and Add to Glossary stay, as they write only the tool's own files.

### Warnings on the Review tab

| Warning | Fix in the same card |
| --- | --- |
| Changes not allowed (writable project) | Allow Changes |
| Read-only project | none needed: neutral line |
| Recheck failed | Try Again, log link |
| Backup or earlier-redos read failed | Read Backup Again, Read Redos Again |
| Restore refused (writable project) | Allow Changes, or the sentence saying where it is |

### Left as is

- Other tabs still style the shared read-only sentence as a warning or failure when a token-less Allow Changes op reaches them.
- On a read-only project the Keep New headline button stays hidden; the row and bulk Keep actions remain.

### Tests

Compiled with `npx tsc -p .`, then `node --test` on single files. Pass: review.screen (60), review.controller (78), review.model (30), style.guards (52), markers.guards (4), strings.keys (1), errorWords.guards (27), benchmark.trial, conflicts, finish.checks, finish.controller, overview.controller, problems.controller, problems.long, problems.plurals, project.settings, suite, translate.controller, tryTexts, website, errorReportTopLevel, logRoot, captureLog, checks.steps.guard, errorCoverage. Not checked in a real VS Code window.
