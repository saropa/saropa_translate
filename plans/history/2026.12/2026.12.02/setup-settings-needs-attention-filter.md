# Setup > Settings: redundant jump links and summary removed; Needs attention filter added

## Defect summary

The Setup > Settings tab showed a redundant row of jump links and a redundant top summary section, and offered no way to narrow the list to the sections that need attention. Commit 45bb59d removed both redundant elements and added a "Needs attention" filter, and follow-up changes correct the filter's state handling, pinning, and status reporting.

## Scope

- Screen: Setup > Settings tab, `dashboard/js/screens/tabs/settings.js`.
- Commit 45bb59d: "feat: Setup > Settings drops jump links and top summary, adds Needs attention filter".
- Driver-memory support code referenced by 45bb59d landed in commit 9c06a40.
- Released 0.2.2 changelog section, moved out of `CHANGELOG.md` in 45bb59d, is restored by committing its addition to `CHANGELOG_HISTORY.md`.

## Changes in commit 45bb59d

### Removed

- The row of jump links at the top of the tab.
- The redundant top summary section.
- Strings and styles used only by those two elements.
- The jump-button mention in `docs/UI_STYLE_GUIDE.md` (section 7.11 wording).

### Added

- A "Needs attention" checkbox beside the search field.
- Behavior when checked:
  - Shows only sections with yellow or red status, and the items causing that status.
  - Combines with the search filter (both apply together).
  - Reapplies on refresh.
  - Hides groups that contain no matching sections.
  - Shows empty-state lines when nothing matches.

## Follow-up changes (uncommitted at time of writing)

- Rows acted on stay visible until the checkbox is cleared or ticked again.
- Sections and rows with a visible run bar are pinned and stay shown while the bar is visible.
- Clearing the filter reopens a section that holds an open question or a run bar.
- Sections the user closed stay closed when the screen redraws.
- Sections whose check failed are excluded from the App-wide fix count.
- A finished PC check with a null setup list shows Needs attention with a Re-check button. Before this change, the check remained in a checking state indefinitely.
- CHANGELOG entry: one bullet under the 0.4.0 "Fixed" group describing the PC check fix.

## Kept tick

The screen now keeps the "Needs attention" tick under the id `settings:only_attention` in the same extension store as the section folds, through `foldChoice` and `rememberFold`, now exported by `dashboard/js/screens/kit.js`, so it holds after the panel is closed. A restored tick shows in the checkbox and filters the first state with the existing "still checking" and "nothing needs attention" lines; pinned rows and user-closed sections are not kept. Three tests were added to the settings tab tests, and that file passed together with the fold screen tests (151 of 151), while rendering in VS Code remains unverified.

## Verification

- Settings tab tests: 142 of 142 passed.
- New tests added: 8. These 8 were not run against the pre-change code, so they are not shown to fail on the old behavior.
- Visual check in VS Code or a browser: not performed. Status is unverified for rendering.

## Files

- `dashboard/js/screens/tabs/settings.js`
- `dashboard/js/screens/kit.js`
- `dashboard/strings/settings.en.json`
- `extension/test/unit/settings.tab.test.ts`
- `CHANGELOG.md`
- `CHANGELOG_HISTORY.md`
- `docs/UI_STYLE_GUIDE.md`
