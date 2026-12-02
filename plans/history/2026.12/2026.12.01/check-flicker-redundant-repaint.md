# Check flicker: redundant repaint of the Run panel header

## Defect

The "Checking again" header on the Run panel flickered while checks ran. The host re-sent the whole frame and the whole tab state on every check result and progress tick, and the screen rebuilt the header each time, restarting the spinner and replacing the time node.

## Changes

- `extension/src/screens/screenPanel.ts`: `sendFrame` drops a frame whose JSON equals the last one posted for the section. `sendTab` takes a `skipSame` flag, set only by `checkChanged`, that drops a state equal to the last one posted for the tab. Click answers never pass the flag, so they are always delivered. Both caches reset on init and on panel close.
- Review fix: `sendInit` now records the frame it posts, so the first frame after init is no longer re-sent when identical.
- `dashboard/js/screens/frame.js`: `paintFreshness` keeps the spinner and time node while the header shape (busy or idle, first or again, checked time) is unchanged and rewrites only the changed words.
- `CHANGELOG.md`: one Fixed line (already present in the committed file).

## Tests

- New in `extension/test/unit/screens.host.test.ts`: unchanged frame and `skipSame` state are not re-posted; a click answer is posted; init and close-and-reopen reset the caches.
- Commands (in `extension/`, after `npx tsc -p .`): `node --test out/test/unit/<file>.test.js` for screens.host (35 pass, 0 fail), overview.controller (39/0), problems.kind (6/0), translate.controller (40/0), overview.screen (23/0).

## Not verified

- No live-panel run.
- Whether `projconf show` writes into `.saropa-translate/` and re-triggers its own file watcher is unchecked.
- Frame fields changing without a visible effect still count as a change and are re-sent.

## Hardening (2026-12-01)

- New `extension/test/unit/frame.freshness.test.ts` (8 tests) runs the real `frame.js` in the fake DOM. It covers: the first paint creates the spinner and time node; a repeat of the same state keeps both nodes (same identity); changed words rewrite the text only; busy to idle removes the spinner; a new check time rebuilds the time node; idle to busy draws the spinner; a null or empty frame does not throw.
- `screens.host.test.ts`: the loose `<=` bounds in the skipSame test are replaced by exact counts. An identical frame is posted 0 more times; an identical check result sent twice posts once; a differing result posts again; a click answer with identical state still posts; an identical check result after a click answer is dropped.
- Language-change path: no code change needed. Every option or setting change calls `optionsChanged`, which sends a new `init`. `host.js` `onInit` destroys the old frame and builds a new `SaropaFrame` with fresh `freshShape` and `freshWords` state, and applies the new strings first. The display language itself is fixed per VS Code window. A test pins this: a re-init with different `kit.header.not_checked` text, same frame shape, shows the new text.
- Commands (in `extension/`, after `npx tsc -p .`): `node --test out/test/unit/screens.host.test.js out/test/unit/frame.freshness.test.js` gives 43 pass, 0 fail.
- Still not verified: a live-panel run; whether `projconf show` re-triggers its own file watcher; frame fields that change without a visible effect still count as a change and are re-sent.
