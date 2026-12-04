# Command-line functions the screens do not offer

Owner rule R34: every function of `scripts/translate.py`, `scripts/build.py` and `scripts/publish.py` is reachable from
the VS Code UI. The list of functions and how each is reached is `extension/src/inventory.ts`;
`extension/test/unit/inventory.test.ts` fails when a command has no row, when a row claims a screen
that does not declare it, or when the table below and the inventory disagree.

## Functions with no control

| Function | Screen | Why | What it needs |
|---|---|---|---|
| `nllb_status.setup` | Setup > Engines | Not offered: downloads a model; no new NLLB runs (owner rule) | An owner decision to allow NLLB again |
| `nllb_status.probe` | Setup > Engines | Not offered: runs a model; no new NLLB runs (owner rule) | An owner decision to allow NLLB again |
| `levels.reject` | Run > Review | Blocked: what reject records is not decided | The quality-level ruling |
| `report.jobs` | Audit > Reports | Blocked: the jobs file is written only by the background helper | The background-run ruling (O3) |
| `after_run` | Setup > Languages | Blocked: its section "After translation finishes" goes on the Languages page, which is not built yet (work item 6a) | The Languages page; then work item 18 adds the section |

## Choices the removed pages had and no screen has

These are not whole functions, so the inventory has no row for them.

| Choice | Where it can be done now |
|---|---|
| Change one translation or delete it by typing any text ID | Only a row listed on Problems or Review can be edited; Remove Translation is on Problems only |
| A setting for one project only (`settings set project:<name>`) | Project languages and kept-English words are on Overview and Problems; other per-project settings: command line, or the live page in the browser |
| Display language of the tool, and the background helper's job list | The live page in the browser (Open report in browser, while the helper runs) |
| Model table filters by use and country; scan filters by language and scope | Command line |
| Drive test file size, longest time per folder, results file | Command line |
| Own backup folder for a write | Command line |
| Step-by-step progress, failed test names and the file to open after a developer build | The log file of the run |
| A note that git does not ignore the `reports` folder | Nowhere |
