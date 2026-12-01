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
- `frame.js` has no direct test.
- Whether `projconf show` writes into `.saropa-translate/` and re-triggers its own file watcher is unchecked.
- A language change reaching `frame.js` without a rebuilt closure (idle "not checked" text) is unchecked.
- Frame fields changing without a visible effect still count as a change and are re-sent.
