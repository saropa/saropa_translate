# Suggested upgrade row action

The suggested model row on Setup > Models drew no button on the assumption that the upgrade card above it is the action. That card is drawn only while the default model is old and the offer is not set aside, so otherwise the offered model had no visible Download or Make Default button, only the hidden "..." menu.

## Change

- `extension/src/screens/tabs/engines.ts` (`modelRow`): when the row's role is suggested and the upgrade card is not drawn, the row's `fix` is Show Suggestion Again (offer set aside), Download (not on this PC) or Make Default (already installed).
- `extension/test/unit/engines.controller.test.ts`: the no-fix-without-warning assertion exempts suggested rows; a new assertion checks the set-aside row carries `showUpgrade`.
- `CHANGELOG.md`: 0.11.1 Fixed bullet.
- Finish pass: a comment in `modelRow` that said the neutral suggested row never draws a fix was corrected to match the new branch.

## Review

Correctness review of the commit: one finding, a stale comment contradicting the new branch (fixed). No logic defects found.

## Test audit

Searched `extension/test/` and the Python test folders for `modelRow`, `showUpgrade` and row `fix` assertions. Only `engines.controller.test.ts` asserted on suggested-row fixes (already updated). Other engines tests build rows by hand and are unaffected.

## Warnings on the touched screen (Setup > Models)

- Model row, attention or problem (not on this PC): Download button on the row.
- Model row, attention or problem (fit unknown): Check This PC Again button on the row.
- Default model too big: plain sentence on the row saying where to look (no button can pick another model).
- Suggested row, neutral (not a warning): carries its own act when the upgrade card is absent.
- Every attention or problem row asserted to carry a fix or fix text by the existing controller test. No warning without a fix found.

## Verification

- Free RAM before running: 6.87 GB.
- `npx tsc -p .` in `extension/`: exit 0.
- `node --test out/test/unit/engines.controller.test.js`: 95 tests, 95 pass, 0 fail.
- `scripts/build.py check`: PASS (syntax, US spelling, changelog).
- No translation, model run or download was started.

## Finish Report: one decider for the suggested action

- `extension/src/screens/tabs/engines.ts`: new exported `suggestedAction` decides the action (Show Suggestion Again, Download, Try in Models, Make Default, or none) and its label from installed, set aside, card drawn, trial done, may-switch and size. `upgradeCard` and the suggested branch of `modelRow` both call it, so they cannot disagree. No visible change.
- `extension/test/unit/engines.controller.test.ts`: 14 table-driven cases cover every state.
- Review (`code-review low`): one finding, the row `find` could miss the picked action. Checked: the suggested role is never default or too big, so each picked kind always has its action built under the same conditions. Not a defect; an invariant comment was added.
- Warnings on Setup > Models: unchanged from the report above; each has its fix or a plain sentence.
- Free RAM before tsc: 3.68 GB. `npx tsc -p .`: exit 0. `engines.controller.test.js`: 109 tests, 109 pass, 0 fail. `scripts/build.py check`: PASS.
- No translation, model run or download was started.

