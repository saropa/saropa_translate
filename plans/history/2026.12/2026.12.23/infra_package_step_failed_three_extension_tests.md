# BUG: Package step failed on three extension tests (v0.10.1 -> 0.11.0 publish)

**Status: Fixed**

Created: 2026-12-16
Area: Tooling (publish, extension tests)
File: `dashboard/js/screens/tabs/engines.js` (line ~2720), `dashboard/js/screens/tabs/languages.js` (line ~494)
Locales: all
Severity: High (blocks the release)

---

## Summary

The publish run `reports/20261216/20261216_203305_publish.log` passed `full` (5245 hub and tooling tests, 9:07 PM) and failed `package` at 9:08 PM: 3651 passed, 3 failed. The failures come from two UI commits made after v0.10.1. A fix commit landed at 9:10 PM, after the failed run. The log ends at the 9:11 PM retry; its result is not recorded in the log.

---

## Failing tests

All three are in the compiled output `extension/out/test/unit/`; sources are in `extension/test/unit/`.

1. `a healthy engine shows the main button and the section headers, six controls at most`
   - File: `extension/test/unit/engines.density.test.ts:177` (compiled `engines.density.test.js:212`, assertion at `:219`; the failing assertion is the `deepEqual` at `.ts:184`).
   - Message: `Expected values to be strictly deep-equal`.
   - Expected: `['Open Models', 'Open Translate']`. Actual: `['Export Settings', 'Open Models', 'Open Translate']`.
2. `is the last section, closed, and holds the model folder, program, cleanup and model list parts`
   - File: `extension/test/unit/engines.screen.test.ts:1053` (compiled `engines.screen.test.js:999`, assertion at `:1002`; source assertion at `.ts:1056`).
   - Message: `The expression evaluated to a falsy value: assert.ok(tab.children[tab.children.length - 1].className.includes("engines-section-folders"))`.
   - Expected: true. Actual: false (the last child of the Engine tab was not the Folders section).
3. `a link-kind button is an inline show/hide or more/fewer toggle or a navigation link, not a standalone choice`
   - File: `extension/test/unit/style.guards.test.ts:691` (compiled `style.guards.test.js:683`, assertion at `:693`; source assertion at `.ts:701`).
   - Message: `Expected values to be strictly deep-equal`.
   - Expected: `[]`. Actual: `['dashboard/js/screens/tabs/languages.js: languages.format.open_file is a link but not an inline toggle or navigation link']`.

---

## Cause (verified by reading code and git history)

Tests 1 and 2: commit `d2103e31` (8:28 PM, "Export Settings button on the Engine tab") added `exportCard` (`engines.js:2179`) as a loose part after the sections. A second visible button on the default screen broke the six-control density cap and the Engine tab's rule that Folders and disk is the last section. Commit `ba23190d` (9:10 PM) moves the part into the closed Folders section (`engines.js:2717-2720`, with a comment saying why).

Test 3: commit `de636178` (6:31 PM, "Format Files button on Setup > Languages") added a `kind: "link"` button for `languages.format.open_file` at `languages.js:494`. It had the go-to-file icon and no navigation marks. The guard `isNavLink` (`style.guards.test.ts:656`) requires `icon: "arrow-right"` and `busyOnClick: false`, and the key does not match `LINK_KEY` (`:649`). Commit `ba23190d` changes the button to the arrow-right icon with `busyOnClick: false` (`languages.js:494-495`).

The 9:08 PM run read the pre-fix files. The tests were not run again by this report, so the three tests passing after `ba23190d` is not verified. The result of the 9:11 PM retry is not verified (the log ends during it).

---

## What blocks the release

`build.py package` failed (exit 1, build exit 4). With no release package, the uploads, commit and push, tag and GitHub release stay blocked: nothing is published, committed or tagged.

---

## Suggested Fix

No further code change if the 9:11 PM retry passes. The fix is already in HEAD:

- `D:\src\saropa_translate\dashboard\js\screens\tabs\engines.js` (Export Settings part inside `sections.folders.body`)
- `D:\src\saropa_translate\dashboard\js\screens\tabs\languages.js` (Open File link with arrow-right and `busyOnClick: false`)

Next step: press R in the publish run (or run `build.py package`) and confirm the package step passes with 0 failed tests. If any of the three tests still fails, re-read its assertion above against the current files.

---

## Verification

2026-12-23, at `61627082`: the three tests above pass. Their files (`engines.density`, `engines.screen`, `style.guards`)
ran 173 tests: 173 passed, 0 failed. The full package step was not run for this check.

---

## Environment

- saropa_translate HEAD at report time: `735ff048`
- Log: `D:\src\saropa_translate\reports\20261216\20261216_203305_publish.log` (lines 42336-42430)
