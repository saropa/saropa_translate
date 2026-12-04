# Review: keyboard focus lost after a Show link redraw or a closed question; second init draws two primaries

Area: extension screens, `dashboard/js/screens/tabs/review.js`. Found 2026-12-04 while checking fix d48c948e
(Review headline keeps its primary's focus) in headless Edge 158 and Chrome 158.

## What works

With the primary focused, a headline rebuild (counts change, or only the check time) keeps the focus on the primary.
A control copy without the restore line loses it to `body`, so d48c948e is what keeps it. An opened question keeps
its own focus; focus on Refresh or a chip is not taken.

## What fails

1. A step's Show link (the steps list shown when two or more review groups wait) loses the focus to `body` on any
   headline rebuild, even a check-time-only update. The list is rewritten with new link nodes.
2. Primary pressed, a question opens, then closes with new counts: the focus ends on the tab panel
   (`section.screen-panel`), not on the button that asked. The restore only runs when the primary still has the
   focus when the update arrives.
3. A second `init` on the same page (`screenPanel.optionsChanged`) draws two primary buttons and no steps list, and
   the host warns "tab review shows 2 primary buttons": `p.headline`, `p.headKey` and `p.stepsKey` survive the
   remount.

The fake DOM (`extension/test/unit/fakeDom.ts`) does not blur a moved node, so `review.screen.test.ts` passes with or
without the restore line and cannot catch a regression of d48c948e.

## Attempted fix (not landed)

A patch kept the Show links once per mount, remembered the button that opened a question and gave it the focus
back when the question closed (deferred a frame), and reset the kept nodes on a new mount, with seven new screen
tests. Saved outside the repo: `D:/tmp/st_sync_kept/20261204/review_focus_hang.patch`.

With it, `review.screen.test.js` hangs synchronously (never finishes; `--test-timeout` and `--test-force-exit` do not
end it). Run one at a time, the new tests "a Show link whose group stops waiting hands the focus to the primary" and
"a question asked from the primary gives the focus back when it is answered/cancelled" hang; the other new tests and
every older test pass. Iteration guards in the fake DOM's `contains`, `fire` and `advance` loops and in the patch's
`usable`, `keepFocus`, `giveBack` and `render` never fired, so the loop is elsewhere. Whether the same two tests hang
against the unpatched `review.js` was not checked.

## Next step

Run the two hanging tests against unpatched `review.js` to tell a test-side loop from a screen-side one; then a
node `--inspect` pause during the hang gives the looping stack. Reproduction harness for the real-browser check:
`D:/tmp/st_wt/focuscheck/` (`node build.js && node run.js`).

## Resolution (2026-12-04)

Cause of the hang: not a loop in `review.js` or in the fake DOM's own loops. The patch's two tests failed an
`assert.equal` on two fake elements (focus on the tab panel instead of the primary). Node's AssertionError builds its
diff with `util.inspect(..., { depth: 1000, getters: true, customInspect: false })`, and every fake element carried
enumerable back links (`parentNode`, `ownerDocument`, `listeners`), so the inspect walked the page again through each
link. Stack paused from outside the process: `strictEqual > innerFail > AssertionError > createErrDiff > inspectValue >
inspect > formatValue ...`. Before: past 1.5 GB in 5.4 s (killed; an uncapped run reached 15.7 GB). After: the same
failing test ends in about 20 ms, the whole file peaks at 161 MB with six failures.

Why the tests failed: the patch gave the focus back one frame late, but the fake page has no frame, so the callback ran
inside `update()` and the host's `deliver` then moved the focus to the panel anyway.

Fix:
- `extension/test/unit/fakeDom.ts`: back links and children are not enumerable; a `summary` getter names the element in
  a failed assert; a focused element that is moved or removed drops the focus to the body, as in a browser, so the
  existing headline-focus test now fails without the restore line (checked).
- `dashboard/js/screens/host.js`: the panel takes the focus only when the redraw left it nowhere in the panel.
- `dashboard/js/screens/tabs/review.js`: the patch's kept Show links, question opener and mount reset, with the focus
  given back at once instead of a frame later.
- Tests: `fakeDom.test.ts` (bounded failure message, focus drop) and seven Review screen tests; all six new failing
  cases fail against the unpatched screen.

Real browser (headless Edge and Chrome 158, `D:/tmp/st_wt/focuscheck`): all 18 cases pass; the control copy fails the
two headline cases as before. Product code cannot loop like this in a real window: the growth was in the test's
assert message only.
