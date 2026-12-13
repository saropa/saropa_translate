# Finish report: translate-first redesign (W3-W11) and the count-never-blocks fix

The translate-first redesign (spec `plans/history/2026.12/2026.12.05/ux_redesign_translate_first.md`, commits a52da36a, 434dc0ed, 864412f0, 671a934c, 280823ce, 4f52ede4, bf3fd068, b81e3437, f3f20307, 14a123af, 6ff6cbe2, 6707aa0f, b53b61ac, a4844894, merged in b1350647) left four places where a Translate click could be blocked or lose state, and one place where a stopped redo could record later edits as its own. The review below found them; all five are fixed, each with a regression test that fails on the old code.

## Scope

- (A) Python: `scripts/.shared/hub/cli/redo.py`, `scripts/.shared/hub/tests/test_redo.py`.
- (B) VS Code extension: `extension/src/screens/tabs/translate.ts`, `extension/src/screens/undo.ts`, `extension/test/unit/translate.controller.test.ts`.
- (C) `CHANGELOG.md` (0.6.1 Fixed), this report.

## Review findings (code review, medium) and what was done

1. **An unreadable engine check hid Translate while the sidebar's play icon still started a run.** `blockSteps` listed `engine_checked` as unmet, which hid the button. Meanwhile `engineBlocks` and `translatePick` already treat `unreadable` as information (owner ruling). Fixed: an unreadable check alone no longer makes a step list. Next to a real block it stays in the list with Check Again.
2. **While the first count ran, a real engine problem turned Translate off with no step and no fix (UI style guide 7.11).** The "nothing waits" guard in `blockSteps` was `!uncounted && no texts`. That guard was true while no check existed. Fixed: the guard is now `countKnown(ctx) && no texts`, the same test `translatePick` uses. The `uncounted` parameter was removed.
3. **Main Translate token went stale when the count changed.** `translateStart` put the languages and count into the one-click token's data. `OneClickStore.standing` retires a token when its data changes, so a click that landed just as a count finished or re-ran started nothing and said "out of date". Fixed: the token carries `atClick: true` and no run, and `startRun` reads the languages, count and ticked texts at the click. A question's data (with "Ask before every file change" on) still names the run the person read, so the existing test "languages changed while the bar is open: the click runs what the bar named" keeps passing.
4. **A refused start removed the earlier run's Undo This Run.** `startRun` cleared the panel's Undo before `ctx.run`. A start refused as busy, no_tool or disabled wrote nothing, yet the earlier Undo stayed gone. `offerRunUndo` does not offer it again, because `panelUndoFor` already names that run. Fixed: a new `setAsideUndo` in `screens/undo.ts` takes the offer off screen and returns a function that puts it back. `startRun` puts it back after a refused start, and never over a newer offer.
5. **Settling a cut-off redo recorded later changes as the redo's.** `_journal_changes` compared the files with the plan's old values only. Settling runs at the next redo command, which can be much later. Values changed since by hand, by a normal `run` or by a restore were journaled under the redo's run id, so Undo This Run or `redo restore` could overwrite them. Fixed: settling (`run_wrote_only=True`) journals a string only when its newest provenance record has the redo's run id and its value hash still matches the file. The run-end journal of a redo that ends normally is unchanged.
6. **Left, not fixed: read-only redo commands write.** `redo attention` and `review` settle pending runs, which appends journal records and deletes pending files. If two of them run at once, the same pending run can be journaled twice, because the `journaled()` check and the append are not atomic. This is deliberate: settling is what lists a stopped redo's strings on Review. The race needs two redo commands on the same project in the same instant after a stopped redo. A safe fix needs a cross-process claim with crash recovery, which is larger than a finish pass. The result of the race is a duplicate row in the earlier-redos list. Restoring a duplicate puts back the same old value twice. Not fixed.
7. **Nit, dismissed:** `pickPrimary` reads `view.go.disabled`. `draw()` calls `drawActions()` before `pickPrimary()` (translate.js draw and frame paths), so the order is already correct.

## UI warnings on the touched screen (Translate home, style guide 7.11)

- Numbered steps: each unmet step carries its fix: Start Ollama or Setup > Engine; Use {model} / Other Models; Download {model}; Use {model} Instead; Allow Changes; Check Again for an unreadable engine check beside a real block. Fix 2 removes the one case where a blocked button had no step.
- "The engine could not be checked" is no longer a block on its own. It is information, and the run checks the engine itself and shows any refusal with its fix.
- A refused start (model busy) shows the cause with Show It. The earlier run's Undo This Run stays (fix 4).

## Tests

All new tests were also run against the original code, and all of them failed there.

- `extension/test/unit/translate.controller.test.ts`:
  - New: "a count that changes between the draw and the click keeps the token, and the click runs what stands now".
  - New: "a refused start keeps the earlier run's Undo This Run".
  - New: "count still running with Ollama stopped: the steps and their fix stand where Translate is".
  - New: "an engine check that could not be read: Translate stands and the play icon agrees".
  - Rewritten: "a made-up or out-of-date token ..." is now "a made-up token starts nothing; a spent one says the button is out of date". A count change no longer makes the token stale, so the stale case is now covered by a spent token.
  - Rig option: `enginesUnreadable`.
- `scripts/.shared/hub/tests/test_redo.py`, new:
  - `test_settle_skips_values_changed_after_the_cut_off` (a later writer with another run id).
  - `test_settle_skips_a_hand_edit_after_the_cut_off` (a hand edit with no provenance record).
- Run (all pass): extension `npx tsc -p .`, then `node --test --test-timeout=60000` on the following, each a separate run under `out/test/unit/`:

  | Test file | Passed |
  |---|---|
  | `translate.controller.test.js` | 107 of 107 |
  | `undo.parts.test.js` | 4 of 4 |
  | `inline.anchors.test.js` | 10 of 10 |
  | `overview.controller.test.js` | 67 of 67 |
  | `sidebar.test.js` | 46 of 46 |
  | `benchmark.trial.test.js` | 13 of 13 |

  Python `-m unittest test_redo test_backend_builders`, isolated: 40 of 40. `scripts/build.py check`: PASS.

## Not verified

- No run in a real VS Code window. The play icon, the steps while counting, and the restored Undo after a model-busy refusal are covered only by the fake-host tests.
- Fix 5 assumes every write of a redo goes through `commit_value` with the redo's run id. This is true for `runner.execute` today. A future writer that skips provenance would make its strings unjournaled when a stopped redo is settled.
