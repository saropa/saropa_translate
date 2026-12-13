# BUG: Focused test runs miss sibling test files and source-scanning guards, so failures surface only at release

**Status: Closed**

Created: 2026-12-04
Area: Tooling
File: `extension/test/unit/` (selection of test files per change; no code yet)
Locales: all
Severity: Medium

---

## Summary

Twice on 2026-12-04 the release's package step (`build.py package`, which runs every extension unit test) stopped on
failures that the changes' own focused runs never saw. Each change ran only the test files it touched or named,
so other test files that cover the same modules were not run. The release found them instead.

---

## Attribution Evidence

```bash
git diff --name-only 483d5dda..bc14a061 -- extension/src extension/test
# 72 source files and many tests changed; the 0.5.0 log (reports/20261204/20261204_154409_publish.log) failed 4 tests.
```

---

## Reproducer

Release 0.5.0, log `reports/20261204/20261204_154409_publish.log`. The four failures and the change that broke each:

| Failing test | Module changed | Why the focused run missed it |
|---|---|---|
| `problems.plurals.test.ts` "writes only after the inline confirmation" | `screens/tabs/problems.ts` (Fix Plurals became one click with Undo, bb6dc646) | That commit updated `problems.controller.test.ts` only; `problems.plurals.test.ts` imports the same module and was not updated |
| `problems.plurals.test.ts` "reads the apply document" | `screens/tabs/problemsModel.ts` (`backupRun` added) | Same sibling file, not run |
| `steps.guard.test.ts` "every screen action ... begins with ctx = stepped(ctx)" | `screens/tabs/issues.ts`, `screens/tabs/problems.ts` | The guard reads every screen source with `fs` and the TypeScript parser; it imports neither file, so no import-based or name-based selection picks it |
| `suite.test.ts` "arguments are checked" (`!isTab("projects")`) | `screens/protocol.ts` (Projects tab added, 117be5b4) | `suite.test.ts` reaches `protocol.ts` only through `deepLinks.ts`; that commit updated five other test files (projects, screens.host, settings.tab, sidebar) and not this one |

Measured for this range: the transitive import closure of 84 of the 87 unit test files reaches a file changed since
`483d5dda`; 27 test files also read sources by path (`readFileSync`/`readdirSync` under `src` or `dashboard`), which
import analysis cannot see.

---

## Root Cause

"Focused tests" is applied as "the test files of the files I touched", chosen by hand. Two kinds of coverage fall
outside that:

1. Sibling and indirect importers: several test files cover one module (`problems.controller`, `problems.plurals`,
   `problems.held`, `problems.screen` all import `problems.ts`), and some reach a module through another
   (`suite.test.ts` through `deepLinks.ts`).
2. Source-scanning guards: `steps.guard`, `style.guards`, `strings.keys`, `markers.guards`, `sidebar`, `contract` and
   others read source files by path. They cover every screen without importing it.

---

## Suggested Fix

Make the selection mechanical instead of by hand, inside the existing entry script (no new file in `scripts/`):

1. Add a test-selection mode to `build.py`'s test step, for example `build.py test --changed-since <ref>`, with its
   code in `scripts/.shared/`. It lists the changed files (`git diff --name-only <ref>` plus the working tree) and
   selects every extension unit test file whose transitive relative-import closure contains one of them (the same
   walk as the throwaway `d:\tmp\affected_tests.js` used for this report), and the Python test files by the same
   rule over their imports.
2. Keep a short explicit list of source-scanning guard files in that module (`steps.guard`, `style.guards`,
   `strings.keys`, `markers.guards`, `contract`, `suite`, `sidebar`), selected whenever any file under
   `extension/src`, `extension/dashboard` or `extension/l10n` changed. Each guard file declares the folders it reads,
   so the list cannot go stale silently: a guard test asserts that every test file calling `readdirSync` on a source
   folder is in the list.
3. The command prints the count run and the files not run, so a report can state both. Agents and the finish
   checklist (`/finish`) call it with the merge base of their branch instead of naming test files by hand.

When a change touches a shared module (`protocol.ts`, `tab.ts`, `steps.ts`), the selection is most of the suite; that
is the correct answer for that change, still run by path and in the background.

---

## Changes Made

- `scripts/.shared/test_select.py`: sibling-test selection (a test importing a module a changed test imports) and automatic detection of `readdirSync` guards by the folder names in their code (`SCAN_FOLDERS`), so no table entry is needed.
- `build.py test --changed-since <ref>` (also `=<ref>`): `test_select.for_repo(repo, since)` selects covering tests for the files changed since the ref plus the working tree, by path only; `cmd_test.py` prints the count run and each file not run; an unknown or missing ref exits 2 instead of widening to everything.
- Verified on the real repository: a change under `extension/src/screens/protocol.ts` selects `steps.guard.test.ts` and `style.guards.test.ts`.

---

## Tests Added

`scripts/.shared/tests/test_test_select.py`: sibling selection, guard folder detection, `split_since`, `not_run`, unknown-ref refusal, every real extension test that lists a folder is in the scan table, real `steps.guard`/`style.guards` selected for a source change.

---

## Commits

---

## Environment

- saropa_translate commit: bc14a061
- Node test runner: `node --test`, extension unit tests compiled to `extension/out/test/unit`

---

## Closing (2026-12-13)

Fixed on main:

- `756f4c5`: `build.py` and `publish.py` run only the tests that cover what changed since the last release tag (`scripts/.shared/test_select.py`), chosen mechanically by imports, names and folders; `--all-tests` runs everything. The run says how many files ran and why each was picked.
- `9494c7a`: sibling tests of a module a changed test imports are selected, and extension guards that list a folder with `readdirSync` are found from the folders their code names, so a new guard needs no table entry.

Tests: `scripts/.shared/tests/test_test_select.py`. The four 0.5.0 cases are covered: `problems.plurals` (sibling), `steps.guard` (folder scan), and `suite.test.ts` (importer of an importer).
