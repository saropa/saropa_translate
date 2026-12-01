# Calmer screens and clicked engine runs: review gaps

The calmer-screens change (6380da4, e41cf68, 2dd900c) hid some outcomes: a failed approval change lost its Open Log on three screens, a refused write could sit inside a closed group, and a failed backup preview could not be retried by reopening its section. A Translate approval line could also outlive the approval it described, and the `pageGate.ts` header did not state the variable that every clicked run drops.

## Review

Scope: extension, dashboard, scripts and docs; range c423fdc..2dd900c; effort medium.

| Finding | Outcome |
|---|---|
| `kit-fold` sections had no CSS at 2dd900c | No change needed in the current tree |
| `kit.settleMarkers` was never called at 2dd900c | No change needed in the current tree |
| The one-click approval button stayed enabled during its run | No change needed in the current tree |
| Failed Allow or Disallow Changes had no Open Log on Problems, Translate, Developer settings | Fixed: each notice carries a log ref |
| A refused write inside a closed group was invisible | Fixed: `kit.groupedList` opens a group when a row gains an error; not stored as a user choice |
| A failed backup preview was not retried on reopening | Fixed: `readPreview(true)` on the user's own opening |
| Translate kept "Changes are allowed" after a later revoke | Fixed: `dropOutdatedApprovalDone` |
| `pageGate.ts` header contradicted the clicked-run variable drop | Fixed: header states the exception |

## Tests

Existing coverage found for the change:

| Behavior | Tests |
|---|---|
| Clicked run drops `CLAUDE_AGENT_SDK_VERSION`, other markers pass through | `sidebar.test.ts`, `settings.tab.test.ts` |
| One suggested upgrade | `engines.controller.test.ts` |
| Model grouping | `engines.screen.test.ts` |
| Collapsible sections and stored choice | `fold.screen.test.ts` |
| Refusals say why | `test_engines_upgrade.py` |

Added: severity levels (`sidebar.test.ts`), group opens on error (`fold.screen.test.ts`), preview retry (`review.screen.test.ts`), failed-approval log and outdated approval line (`translate.controller.test.ts`), failed-approval log (`problems.controller.test.ts`, `settings.tab.test.ts`). No assertion broke; none was removed or skipped.

Commands and results:

- `npm test` in `extension/`: 850 tests, 850 passed.
- `npx tsc -p . --noEmit` in `extension/`: exit 0.
- `D:\Tools\Python\Python314\python.exe -m pytest scripts/.shared/hub/tests/test_engines_upgrade.py`: 51 passed.
- The same for `test_engines_commands.py`: 20 passed.

No model, translation, Ollama command or download was run.

## Tracking

`CHANGELOG.md` has one Fixed entry under 0.2.3. The README files state nothing this change made wrong. No file in `bugs/` describes these defects, so none was closed.

## Unverified

- No screen was opened in VS Code; layout and the new Open Log links are checked only in the fake DOM or controller state.
- The Open Log links on the Problems, Translate and settings screens have no screen-level click test.
- That `CLAUDE_AGENT_SDK_VERSION` is set by another extension on the shared extension host is taken from the code comment, not re-measured.
- A real agent session is assumed to always set `CLAUDECODE` or a `CLAUDE_CODE_*` variable besides the dropped one.
- Fold choices surviving a VS Code restart was not exercised in a running VS Code.

## Follow-up: hardening and the Open Warnings button

- The variable a clicked run drops is named once, `LEAKED_BY_ANOTHER_EXTENSION` in `extension/src/pageGate.ts`. Tests read the markers from `target_paths.py` and require every other one to be passed on and refused, and require that an unclicked run drops nothing. The Python gate is unchanged.
- A session that set only `CLAUDE_AGENT_SDK_VERSION` is not refused on a confirmed click. The value cannot be told apart from the leak, so no check was added; the constraint is documented at the constant. This replaces the assumption listed under Unverified.
- Setup codes are classified in `SETUP_FAILURES` or `SETUP_WARNINGS`; a code in neither shows red, and a test reads the codes from their sources. `setup.probe_failed` and `setup.keys.unreadable` stay yellow, as before.
- A list group opens again for a new refusal with the same reason. The current controllers send a cleared state between two refusals, which already reopened the group; the change covers a missed cleared state.
- Each screen header has an Open Warnings button (`kit.closedWarningSections`, `frame.js`). Opening through it is stored as the user's choice.
- `npm test` in `extension/`: 862 tests, 862 passed. `npx tsc -p . --noEmit`: exit 0. `pytest scripts/.shared/hub/tests/test_clicked_markers.py`: 2 passed.
- `extension/CHANGELOG.md` is a generated, git-ignored copy, so only the root changelog has entries.
- Unverified: the button was not seen in VS Code; its showing after a section is opened or closed by hand relies on the browser's MutationObserver, which the fake DOM does not have.
- Later owner ruling: the Ollama row left the closed Engines section, so its status shows on the step card only, and `setup.probe_failed` is red. `setup.keys.unreadable` stays yellow. This replaces the `setup.probe_failed` statement above.
