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
| `semantic_check` | problems | Runs a model (bge-m3); off in this build | Translation features on, then a model-run button with its modal |
| `nllb_status.setup` | engines | Downloads a model; no new NLLB runs (owner rule) | An owner decision to allow NLLB again |
| `nllb_status.probe` | engines | Runs a model; no new NLLB runs (owner rule) | An owner decision to allow NLLB again |
| `bench_run.real` | benchmark | Runs models; off in this build (audit and reports only). The button and its modal are built and shown only when translation features are on | Translation features on (`extension/src/features.ts`) |
| `levels.reject` | review | Not decided yet in the quality-level rules (C12) | The decision on what reject records |
| `run.dry_run` | translate | Translation runs are off in this build | Translation features on, then a preview button on Translate |
| `run.real` | translate | Runs a model; off in this build | Translation features on, then a model-run button after the preview |
| `daemon.serve` | settings | Starts the background helper that runs jobs; off in this build | Translation features on and the daemon start design (D1, D27) |
| `daemon.open` | settings | Needs the running background helper; off in this build | Translation features on (the existing open-in-browser command) |

## Awaiting placement: progress charts

Not rows of the table above: `status progress` is a sub-command of `status`, which the inventory in
`extension/src/pageSpecs.ts` already counts, so no sidebar page was edited.

- CLI `translate.py status progress <project> --json` awaits the page rebuild: an inventory row and the data call for Audit > Overview.
- Block `dashboard/js/progress.js` + `dashboard/css/progress.css` awaits placement on Audit > Overview (usage note at the top of the script).
