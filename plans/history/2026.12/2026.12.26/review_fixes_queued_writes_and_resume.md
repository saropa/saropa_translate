# Review fixes: queued writes, Resume, and rule-made regional files

After every write moved to the Activity queue, a queued click could wait behind a background job held for the PC, a refused Resume could lose a paused run, and several queued runs ended in a misleading state. A review of that work (Activity Run Now and waiting cards, grouped Review list, queued writes, automatic regional versions, the English-variant flags) found ten defects; nine are fixed.

## Finish Report (2026-12-26)

Scope: (A) Python and tests, (B) extension and tests. Review level: medium, over the reviewed commits and their merge resolutions, at c97c1f75.

### Fixed

- `daemon/service.py`: only the head job was considered. A click behind a background job that admission refused now runs; steps after translation and agent jobs keep their place.
- `screens/runService.ts`: an automatic queued run no longer takes the bar of a running run; a quiet queued end restores the bar it replaced.
- `screens/runService.ts`: a refused or unsent Resume keeps the paused run and its `--select` file; the no-helper fallback resumes as the same run.
- `screens/runService.ts`, `hub/cli/run.py`, `hub/cli/variants.py`: region files written after a translation were not in the run's declared languages, so the automatic commit left them uncommitted. `variants-run.v1` gained `locales`.
- `screens/tabs/activity.ts`: a `now`-window job first in line that gives a wait reason had no button; it offers Run Now.
- `daemon/rule_english.py`: values restored by the run-end check, or a write that raised (other than a file error), stayed pending and were queued at every idle check.
- `daemon/job_inputs.py`, `hub/mcp/requests.py`: an ended agent change job that recorded no result now settles the request as refused.
- `screens/runService.ts`: queued file changes name their project.

### Not fixed

- `services/rulesAuto.ts`: removing the waiting "Writing regional versions" job records the English as handled, so it is not queued again until the English changes. Re-queuing would undo the Remove; the Translate screen's regional button still writes the files.

### Warnings on touched screens

- Activity: no warning added or changed.
- Review (report only, unchanged): the headline uses the warning tone while texts wait for review, and the bad tone when texts are held back. This conflicts with the rule that review is optional and never a warning or a gate.

### Verification

- `scripts/build.py check`: passed. The settings fixture it rewrote was restored.
- `tsc -p extension`: clean.
- Extension, by file: runService.queue 29, runService.pause 53, runService.oneModel 11, activity.screen 41, activity 9, rulesAuto 5, afterRun 19, overview.screen 50, translate.controller 143, translate.screen 103; all passed (463).
- Python, one process per file: daemon reason_text 9, rule_english 8, agents 15, server 39, idle_jobs 36, waits 28, wait_text 10, logging 15, runner 26, queue 27, status_live 5, gpu_holder 17, rotation 5, settings 27 (1 skipped), live_actions 21; hub ws25_tools 19, variants_coverage 4, variants_generate 47; all passed (358).
- Not exercised: a running extension, a real helper, any model run.

## Hardening and run order (2026-12-26)

### Done

- Review headline: plain for waiting and held texts (`dashboard/js/screens/tabs/review.js`).
- `daemon/service.py`: clicks and the before-translation steps pass a head waiting for the PC, the engine, the readings or the graphics card.
- Run Now: the helper publishes `run_now_helps`; Activity hides Run Now where it is false and offers it during a back-off.
- `daemon/rule_english.py`, `services/rulesAuto.ts`: three tries for any error; a retried write keeps one Undo over every backup run.
- Commit after review: test that the region files are committed.
- `screens/runService.ts`: an automatic run keeps a bar with Stop or Undo, shows its failure in its card, and every running run is listed on Activity.
- Agent requests: settled when the job ends, and before history drops it.
- Feature: Activity lists waiting jobs in run order (`run_order`, `goes_ahead` in `jobs.v2`).

### Limits

- `run_now_helps` is judged only for the job whose card shows a wait; another row's Run Now can lead to a wait it cannot skip.
- A child job waiting for Allow This Run at the head still blocks the clicks behind it.
- An ended run's Undo leaves the bar when a newer click takes the bar and is then removed from the line.
- A failed automatic run in a window with no helper offers Try Again in its card (added after review; screens.host and rulesAuto tests).

### Verification

- `tsc -p extension`: clean.
- Extension, by file: review.screen 65, review.controller 82, activity.screen 44, activity 9, finish.controller 44, rulesAuto 8, runService.queue 35, runService.pause 53, runService.oneModel 11, afterRun 19, overview.screen 50, translate.controller 143, translate.screen 103, style.guards 53, markers.guards 4, strings.keys 1, undo.parts 4; all passed (728).
- Python, one process per file: daemon reason_text 15, rule_english 9, agents 18, server 39, idle_jobs 36, waits 28, wait_text 10, logging 15, runner 26, queue 22, status_live 5, gpu_holder 17, rotation 5, settings 27 (1 skipped), live_actions 21, admission 24, scheduler 14, skipped_languages 12; hub ws25_tools 19, ws25_access 12, variants_coverage 4, variants_generate 47; all passed (425). Two waits tests fail while another program holds this PC's graphics card: they use the real lock.
- Not exercised: a running extension, a real helper, any model run.

## Second hardening round (2026-12-27)

- Run Now is judged for every queued row (`_judge_run_now`); Run Next on a row that cannot start only reorders.
- Clicks pass a head waiting for Allow This Run, or a clicked model job waiting for the graphics card. After-translation steps pass unless a clicked translation of their project still waits.
- An ended run's Undo comes back when the clicks that took its bar are removed (`giveBack`).
- Regional retries wait 5 and then 30 minutes, in the helper and in the window.
- No Try Again button was added to the regional card.
- Code review (medium): five findings, all fixed.

Verification: tsc clean; 876 extension tests across 20 files and every listed Python file passed, except two in daemon waits that use the real graphics card lock while another program holds it (all 28 pass with a fake lock).

Limits: while a job runs, other rows are not judged and offer Run Now; a row added between polls is not judged until the next one. The window's delayed retry is a timer, lost on reload (the next check after the wait retries).
