# Status bar click: "Actual command not found"

Clicking the Saropa Translate status bar item could fail with "Actual command not found, wanted to execute saropaTranslate.openScreen ... __vsc<uuid>". The click target was re-assigned on every repaint, and a repaint runs every second while a check is running.

## Root cause (unverified by reproduction)

- `paintStatusItem` in `extension/src/extension.ts` assigned a fresh `{command, title, arguments}` object to the status bar item on every call.
- A command object with arguments is held by the extension host under a one-time `__vsc<uuid>` id. Assigning a new object drops the previous id at once, while the window keeps showing it until the update arrives. A click in that gap runs a dropped id.
- The interval that repaints while a check runs fires every second, so clicks during a check landed in that gap. The log shows a check batch running at the time of the reported click (2026-12-16, 8:28 PM).
- The registration of `saropaTranslate.openScreen` itself is correct (`start()`), and the extension activated normally.
- The `/779` text in the reported message is unexplained; the status bar does not pass it.

## Change

- `extension/src/extension.ts`: the click target is built into a local, serialized, and assigned to the item only when it differs from the last one assigned (new field `barCommandKey`). The id the window shows stays valid while the target is unchanged.
- `CHANGELOG.md`: one line under Fixed in the open 0.11.0 section.

## Verification

- `tsc --noEmit` on `extension/`: exit 0.
- Covering test: `extension/test/unit/style.guards.test.ts` asserts exactly one `createStatusBarItem`; the change keeps that count. Not executed.
- Not reproduced in a running VS Code window.
