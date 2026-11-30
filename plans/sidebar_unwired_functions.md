# Sidebar: CLI functions not wired yet

Owner rule R34: every function of `scripts/translate.py` and `scripts/build.py` must be reachable
from the VS Code UI. The sidebar (Setup, Audit, Run) wires most of them; the rows below are not
wired yet. Each one is listed on its page under "Not in this version" as plain text, never as a
button. The inventory lives in `extension/src/pageSpecs.ts` (`FUNCTIONS`); the unit test
`extension/test/unit/sidebar.test.ts` fails when a row here and the inventory disagree.

| Function | Page | Why not wired | What wiring needs |
|---|---|---|---|
| `verify_locales` | problems | Reads its target from `SAROPA_TRANSLATE_TARGET`, which the extension never sets | A project argument on the command, then a button on Problems |
| `check_locale_garbage` | problems | Same target variable | A project argument, then a button on Problems |
| `bad_translations.check` | problems | Same target variable | A project argument, then a button on Problems |
| `bad_translations.purge` | problems | Same target variable; deletes saved translations | A project argument and a preview, then a delete-confirmed button |
| `coverage_report.show` | overview | Same target variable | A project argument, then a button on Overview |
| `coverage_report.readme` | translate | Same target variable; rewrites a README | A project argument and a preview, then a write button on Translate |
| `semantic_check` | problems | Runs a model (bge-m3) | The new Problems screen, then a model-run button with its modal |
| `nllb_status.setup` | engines | Downloads a model; no new NLLB runs (owner rule) | An owner decision to allow NLLB again |
| `nllb_status.probe` | engines | Runs a model; no new NLLB runs (owner rule) | An owner decision to allow NLLB again |
| `bench_run.real` | benchmark | Runs models; its button shows on the old Benchmark page now that translation features are on | The new Benchmark screen |
| `levels.reject` | review | Not decided yet in the quality-level rules (C12) | The decision on what reject records |
| `run.dry_run` | translate | No button on the old pages | A preview button on the new Translate screen |
| `run.real` | translate | Runs a model; no button on the old pages | A model-run button on the new Translate screen |
| `daemon.serve` | settings | Starts the background helper that runs jobs | The daemon start design (D1, D27) |
| `daemon.open` | settings | Needs the running background helper | A button (the open-in-browser command exists) |
| `mcp` | settings | VS Code starts it for its agents through the extension's server definition (WS25); no button needed | None |
| `redo.attention` | review | The new Review page (a list with filter chips, inline Edit, Keep, Redo, bulk select, inline confirmations, summary and log path) is built in `extension/src/reviewModel.ts`, `reviewRender.ts` and `reviewPanel.ts` but not connected to the sidebar or compiled and tested yet | Connect `ReviewPanel` in `pagePanel.ts` (page id `review`) on top of the shared runner and log file, add its strings to the bundle, unit tests for the model and markup |
| `redo.find` | review | Same: the Review list's More menu runs it (Save Engine List) | The Review list connected |
| `redo.check` | review | Same: the Review list's More menu runs it (Check Old Generator) | The Review list connected |
| `redo.preview` | review | Same: the Review list runs it before a model redo, for the inline confirmation's count and model | The Review list connected |
| `redo.run` | review | Runs a model. The Review list's Redo runs it after its inline confirmation, which alone gives the go-ahead to that child | The Review list connected |
| `redo.review` | review | Same: redone rows show old and new in the list | The Review list connected |
| `redo.keep` | review | Same: Keep New on a redone row | The Review list connected |
| `redo.restore` | review | Same: Restore Old on a redone row, after its inline confirmation | The Review list connected |
| `redo.dismiss` | review | Same: Keep on any other row | The Review list connected |
| `projects.approve` | projects | The inline approval (shown when a redo needs it) is built in `reviewPanel.ts`, not connected | The Review list connected, and an approval control on Projects |
| `projects.revoke` | projects | No control yet | A control on Projects next to the approval |
| `health` | overview | Stub command; the new screens are not built yet | The project check, then Audit > Overview |
| `repair` | problems | The command is built; the new screens are not built yet | The repair engine, then Audit > Problems |
| `render` | problems | The command is built; the new screens are not built yet | The live preview under an edit field |
| `lookup` | problems | The command is built; the new screens are not built yet | The hover in source files |
| `projconf` | project | The command is built; the new screens are not built yet | The command, then Setup > Project |
| `guard` | reports | The command is built; the new screens are not built yet | The command, then Audit > Reports |
| `engines` | engines | Waits for the new Engines screen | Setup > Engines (docs/ENGINES_CLI.md) |
| `findings.qa_close` | problems | Waits for the new Problems screen | The Reported Bugs chip on Audit > Problems |
| `build.screens` | tool | Opens its own VS Code window to capture the screens; no button yet | A developer button on Setup > Settings |
| `restore` | review | The command is built (put values back from a run's backup); no button on a screen yet | A Restore From Backup control on Run > Review: preview first, then an inline confirm |
| `levels.preview` | review | The command is built (list stored translations a stricter check fails, one project or `--all-projects`); no button on a screen yet | A control on Run > Review, read only, with a switch for every project |

The rows above are about the old sidebar pages. The screens now offer `restore`, `levels preview`
and `build.screens`; the live inventory is `extension/src/inventory.ts`.

## Awaiting placement: progress charts

Not rows of the table above: `status progress` is a sub-command of `status`, which the inventory in
`extension/src/pageSpecs.ts` already counts, so no sidebar page was edited.

- CLI `translate.py status progress <project> --json` awaits the page rebuild: an inventory row and the data call for Audit > Overview.
- Block `dashboard/js/progress.js` + `dashboard/css/progress.css` awaits placement on Audit > Overview (usage note at the top of the script).
