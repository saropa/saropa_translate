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

## Finish Report (2026-12-26, second pass)

Scope: VS Code extension, dashboard screens, one Python test file and the changelog. No Python code changed.

### Hardening

- The Overview test "groups the settings notes of one kind into one card with its fix" did not fail: it passed alone, in six runs of its whole file, and against a build of commit 6256076d. Nothing was changed for it.
- A read-only project offers Keep New (headline, language group and row). The tool accepts `redo keep` there and leaves the project unchanged, now covered by a test.
- Every level change on the command line is refused for a protected project, also with an approval on record, now covered by a test.
- Group tips, the row menu name (no inline button) and the backup sentence have read-only wording; the "replace texts a person wrote" box is hidden there.
- The read-only sentence is neutral on Website, Translate, Problems and Setup > Languages; the refused Website write has no failure heading or "not done" header.

### Read-only is stated by the tool

`projects list --json` already carried `protected` for each registered project. The Review check now passes it on, and the shared approval state reads it before any recorded approval. The inference from an export folder outside the project, and the `protectionUnknown` marker that guarded it, are removed. A protected project with an approval on record now reads as read-only on every screen.

### Warnings whose drawing changed

| Screen | Line on a read-only project | Fix |
| --- | --- | --- |
| Review | none | neutral facts only |
| Website | refused write, save and test lines | none needed: neutral |
| Translate | refused start, holding line, approval line | none needed: neutral |
| Problems | notice that carried Allow Changes | none needed: neutral, no button |
| Setup > Languages | token-less Allow Changes line | none needed: neutral |

The other warnings of these screens were not re-listed: their code is unchanged.

### Left as is

- A folder the tool has not registered has no answer, so actions are offered and the tool refuses the write.
- An older tool without `protected` leaves Allow Changes drawn, and the tool refuses the approval.
- Row tick boxes stay on a read-only project, since Export uses them.

### Tests

Compiled with `npx tsc -p .`, then `node --test` on single files: every extension test file that mentions approval, read-only, the review check or log folders passed, as did `test_accept_protected.py` (9 tests, isolated cache) and `scripts/build.py check`. The neutral styling of the Translate cards and Website lines has no screen test. Not checked in a real VS Code window.

## Finish Report (2026-12-26, third pass)

Scope: VS Code extension, dashboard screens, the tool's project list and tests.

### Changes

- `projects list --json` carries `protected_by` (`name`, `folder` or `variable`, with its value); the read-only sentence shows it as a tooltip, with a link to Folder Settings for an added folder.
- The Commit tab offered ticks, commit, push and the commit and publish checks on a read-only project; they are no longer offered and the clicks are ignored.
- Legacy import drew its refusal as a failure and offered Import Corrections there; both are corrected.
- A guard test keeps screens from reading the recorded approval outside `approval.ts`; the two reads in Review were replaced.
- Review row ticks stay: Export applies to every read-only list. The empty bulk row under ticked Approved or Locked rows is no longer drawn.
- No code review skill pass; the diff was self-checked once.

### Warnings on the touched screens

| Screen | Line | Fix |
| --- | --- | --- |
| Commit (read-only) | commit, commit check, publish check | none needed: neutral, no button |
| Setup > Languages legacy import (read-only) | refused kind | none needed: neutral |
| Review, Website, Translate, Setup > Languages | read-only sentence | none needed: neutral, with its reason |

Warnings of writable projects are unchanged. Not checked in a real VS Code window.

## Follow-up (2026-12-26): Remove protection button
An added folder's read-only reason now has Remove protection (same setting as Folder Settings), with Undo in the clicked section and failures there; protected names and the PC variable get no button.
Tests with a fake tool and DOM pass; not checked in a real VS Code window.
Hardened: the result line is keyed to the section's fold id or anchor, not its position; under a second added folder it says the project is still read-only, and Undo restores only the removed folder.
Tests with a fake tool and DOM pass (664); not checked in a real VS Code window.
Each removal from the card now has its own result line and Undo (lines sent as a list, Undo names its line).
