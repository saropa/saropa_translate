# BUG: Status bar "Recent checks" chart renders as a solid white block

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-03
Area: Tooling
File: `extension/src/statusBar.ts` (line ~164, `sparkline`)
Locales: all
Severity: Low

---

## Summary

In the VS Code extension's status bar tooltip, the "Recent checks: {chart}" line shows eight
full-height blocks that merge into one solid white rectangle. The line should show a readable
trend, or not be shown when it has no shape to show.

Observed tooltip lines (owner's screenshot):

```
Saropa: checking
Checking
Click to open Overview.
Same as at the check before
Recent checks: ████████
Checked 9:27 PM
```

---

## Attribution Evidence

The code is in `extension/`, so the grep covers that directory instead of `scripts/`.

```bash
grep -rn "sparkline" extension/src extension/test
# extension/src/statusBar.ts:164:export function sparkline(counts: number[]): string {
# extension/src/statusBar.ts:172:  return counts.length < 2 ? "" : t("Recent checks: {chart}", { chart: sparkline(counts) });
# extension/test/unit/statusBar.test.ts:5:import { ..., sparkline, statusModel, Trend } from "../../src/statusBar";
# extension/test/unit/statusBar.test.ts:238:    assert.equal(sparkline([0, 7, 14]), "▁▅█");
# extension/test/unit/statusBar.test.ts:239:    assert.equal(sparkline([0, 0]), "▁▁");
```

---

## Reproducer

Output of the body of `sparkline` copied into a `node -e` one-liner (Node v25.2.1). No model
run, no test suite run. The table columns are replaced: the input is a list of problem counts.

| Counts (oldest first) | Produced | Expected |
|---|---|---|
| `[5,5,5,5,5,5,5,5]` | `████████` | A flat series that reads as a chart, or no chart line |
| `[1,1,1,1,1,1,1,1]` | `████████` | Same |
| `[1000,990,980,970,960,950,940,930]` | `████████` | A visible downward trend, or the numbers |
| `[100,93,100,93,100,93,100,93]` | `████████` | A visible difference between 100 and 93 |
| `[100,92,100,100,100,100,100,100]` | `█▇██████` | (shows where the first lower block starts) |
| `[0,0,0,0,0,0,0,0]` | `▁▁▁▁▁▁▁▁` | (readable) |

The stored counts behind the screenshot: unverified. The "Same as at the check before" line
shows that the latest change is 0; it says nothing about the six earlier counts.

---

## Root Cause

`sparkline` (`extension/src/statusBar.ts` lines 163-167) scales each count against the series
maximum, from zero:

```ts
const top = Math.max(1, ...counts);
return counts.map((c) => BARS[Math.round((c / top) * (BARS.length - 1))]).join("");
```

- `BARS` has eight levels, so a count gets `█` (index 7) whenever `c / top >= 6.5 / 7`
  (about 0.9286).
- Any series of equal non-zero counts therefore renders as all `█`, whatever the value
  (1 and 5000 look the same).
- A series whose counts all lie within about 7.1% of the maximum also renders as all `█`,
  so real changes of that size are not drawn.
- The characters are joined with no separator, and in the screenshot the eight full blocks
  form one rectangle with no visible bar boundaries.

`Trend.observe` (lines 210-227) keeps the last `HISTORY` (8) counts, one per new check time,
and `chartLine` (lines 170-173) draws them whenever there are at least two. Neither one skips
a flat series.

The comment on line 163 states the intent of zero-based scaling: "so a small change does not
look like a cliff". The all-full output is the other side of that choice.

Test coverage (`extension/test/unit/statusBar.test.ts` lines 231-240): `sparkline` is asserted
for `[0, 7, 14]` and `[0, 0]` only. No assertion covers equal non-zero counts or counts close
to the maximum. The "keeps the last eight counts" test checks the stored history of 3 to 10,
not its drawing.

---

## Suggested Fix

- In `chartLine`, return `""` when all counts are equal; the trend line already says "Same as
  at the check before" for the latest pair.
- For unequal counts that still collapse to one level, either scale between the series minimum
  and maximum with a floor on the range (so a change of 1 in 1000 stays small), or replace the
  chart with text such as first and latest count.
- Keep the full block out of the scale (use `▁` to `▇`) so adjacent top bars do not fill the
  whole line height.
- Add assertions for `[5,5,5]`, a near-maximum series, and the tooltip for a flat history.

---

## Changes Made

Root cause confirmed in the code as reported: zero-based scaling over eight levels, no separator,
no skip for a flat series.

In `extension/src/statusBar.ts`:

- `sparkline` returns "" for fewer than two counts or all-equal counts; `chartLine` then leaves
  the line out.
- Unequal counts: the highest is the tallest bar; others drop by their distance below it, over a
  range of max(highest - lowest, 10% of highest); any lower count drops at least one step.
- Full and half block removed from the bars; thin space (U+2009) between bars.
- `barItem` tooltips (style guide 7.11): tool needed, setup needed, and a waiting or failed helper
  now name the next step.

Also: new strings in `extension/l10n/bundle.l10n.json` (generated), two CHANGELOG bullets.

---

## Tests Added

`extension/test/unit/statusBar.test.ts`: flat series draws nothing, near-maximum and tiny changes,
flat-history tooltip, every warning tooltip names its next step. These are TypeScript tests; the Python
isolation import does not apply.

---

## Commits

- `aa8347b2` fix: status bar recent-checks chart no longer draws as a solid block

---

## Environment

- saropa_translate commit: `baf3fa79`
- Python version: not involved (TypeScript extension code)
- Ollama version / model tag (if relevant): not involved
- Consumer project and target path (if relevant): unverified

---

## Finish Report (2026-12-03)

Defect: the "Recent checks" tooltip chart scaled from zero over eight block characters with no
separator, so equal or near-maximum counts drew as one solid block. The chart fix is described under
Changes Made. Review and hardening extended the work to the status bar's helper states, and the
background helper now states what ends a wait.

### `daemon.wait`

`scripts/.shared/daemon/waits.py` writes `daemon.wait` (`ends`, `reason`, `job_id`) into the status
document. `reason` is the failing rule that decides `ends`; the rule needing the most from the user
wins. `extension/src/statusBar.ts` words the field and infers nothing from reason codes or parameters.

| `ends` | Reached when | Status bar |
|---|---|---|
| self, self_or_run_now | the condition clears by itself; the second when Run now skips every failing rule | information |
| cancel_job | expired, or no valid owner record | warning |
| agent_access | the same refusal on an agent's job | warning |
| set_up_engine | the helper has no engine | warning |
| fix_reading | no signals, or one reading fails for 60 s (idle time, battery, processor load, GPU process list or load, free memory, fullscreen state, process list) | warning |
| memory_never | the machine's total memory is below the need | warning |
| memory_long | free memory stays short for an hour | warning |
| git_lock | a git `index.lock` stays for 10 minutes | warning |

Compatibility: an older helper writes no `wait`; the extension then shows the reason, a warning that
the helper is older, and the restart line. An older extension ignores the new key. `check_status`
accepts an absent or null field.

### Cancel This Job

While `daemon.wait.ends` is `cancel_job`, `agent_access` or `memory_never` and the named job is open,
the status menu's first entry is Cancel This Job (`extension/src/services/cancelStuck.ts`; the menu is
`services/statusMenu.ts`). It shows the same quick pick as Cancel a job, holding that one job; leaving
it changes nothing. After the pick the status is read again, and `jobs.cancel_stuck` is sent with the
offered id only if the helper still says that job cannot start. Every path shows one notification:
canceled, pick left, job ended, no longer stuck, no answer, helper not running, status unreadable,
older helper, or refused. The tooltip points at the entry; for `agent_access` as the alternative to
restoring access. The menu heading states the problem. A wait naming an ended job is treated as over;
with other jobs queued the bar says it waits for the next check.

`jobs.cancel_stuck` is carried out by `Service.cancel_stuck`: under the queue lock the job must be
queued or paused and `waits.cannot_start` must still find a reason, from the job record, the agent
access level read at that moment, the settings read at that moment and the latest signal snapshot.
Otherwise it is refused and nothing changes. It does not take the poll lock. A helper without the
action refuses the kind; the extension then cancels nothing and points at Cancel a job. No plain
cancel is sent as a fallback.

Every job control words a failure through `failureOutcome`, which never prints an empty "Refused:".

### Daemon fixes found in review

- `Service.status()` no longer takes the poll lock, which is held for a whole run; status requests
  are now answered during a run. The translating block names its job in `current`.
- `run_now`, `set_priority` and `reorder` check and record under the queue lock.
- A job moved by the server thread while the poll thread moves it no longer raises out of the poll.

### Other status bar behavior

- Information waits use the normal colors and rank below a screen run, project warnings and a paused
  run; the item that outranks one names it in its tooltip.
- The status menu is headed by one short line (`menuHeading`).
- `sparkline` and `Trend` reject values that are not whole numbers of 0 or more.

### Documented limits

- The chart shows shape, not size: `[100, 90]` and `[100, 0]` look alike, and close lower counts
  share a bar.
- The wait timers restart with the helper and after a gap of more than 30 s between polls.
- "Never met" for memory needs the total; the total graphics memory comes from NVML or `nvidia-smi`.
- The service passes no repository state to admission, so `repo_state` and `git_lock` do not occur
  in a running helper.
- The conditional cancel judges memory from the latest snapshot and the run parts of the last poll; a
  model change inside one poll interval is not seen. A missing memory reading refuses the cancel.
- `current.locale` holds all of the job's languages and `current.key` is empty.
- Block glyph width in the tooltip font cannot be tested.

### Observations in the daemon, not changed

- Nothing in `scripts/.shared/daemon/` sets the daemon state to `error` or `paused`.
- `queue.next_job` keeps returning a queued job that has expired or has no valid owner record, so it
  blocks the jobs behind it until canceled.

### Tests

- After `npm run l10n` and `npx tsc -p .` in `extension/`: `node --test` on the compiled
  `statusMenu`, `cancelStuck`, `statusBar`, `contract`, `style.guards`, `strings.keys`, `inventory`,
  `engines.blobs`, `ratePrompt`, `sidebar`, `walkthrough`, `bridge` and `daemonClient` test files:
  289 passed, 0 failed.
- In `scripts/.shared/daemon/tests/`, each file run by path: waits 28, admission 24, windows 34 (1
  skipped), scheduler 14, server 29, settings 27 (1 skipped), rotation 5, queue 22, agents 14, live
  actions 13, schema 22: 232 run, 0 failed.
- In `scripts/.shared/hub/tests/`: cli_json_flags 24, engine_followups 59, engine_ollama 37,
  engine_run 26, engines_upgrade 55, settings_catalog 17, variants_adapt 20, variants_script 12: 250
  run, 0 failed.
- `scripts/build.py check`: passed.

### Rendering

Sample chart lines were screenshotted in headless Edge (Segoe UI 13 px, dark background); bars are
separate and differences are visible. Rendering inside VS Code, and a running helper writing
`daemon.wait`: unverified.

### Localization

`extension/l10n/bundle.l10n.fr.json`, the only non-English bundle, has no entry for these strings,
which show in English:

- "A reading keeps failing for this check: {reason}"
- "Also blocking: {reason}"
- "Cancel This Job"
- "Canceled the job {job}."
- "Click to set the translation tool location."
- "Git lock left over. If git is not running, delete .git/index.lock."
- "If that does not help, use Cancel a job in the status menu."
- "Memory short for over an hour. Close other apps."
- "Or use Cancel This Job in the status menu."
- "Refused with no reason given."
- "Saropa: waiting for the next check"
- "Set up an engine on Setup > Engines, then restart the helper."
- "Starts by itself. Waiting: {reason}"
- "Stop the helper where it started. Then start it on Run > Translate."
- "That job has already ended. Nothing changed."
- "The background helper did not answer. Nothing changed."
- "The background helper did not answer. Refresh status to see whether the job changed."
- "The background helper is not running. Nothing changed."
- "The background helper's status could not be read. Nothing changed."
- "The helper looks at the queue again at its next check."
- "The helper no longer says that job cannot start. Nothing changed."
- "The job starts by itself when this clears."
- "This PC lacks the memory this job needs."
- "This helper is older and cannot cancel safely. Nothing changed. Use Cancel a job."
- "This helper is older and does not say what ends the wait."
- "This job cannot start."
- "This job needs agent access. Restore it on Setup > Settings."
- "To skip this wait, use Run a job now in the status menu."
- "Unknown wait. Update Saropa Translate, or use Cancel a job."
- "Use Cancel This Job in the status menu."
- "Use Cancel a job in the status menu."
- "Waiting job: {job}"

No machine translation was run.

### Device check

1. Run the build under test and reload the window.
2. Hover the Saropa status bar icon after a check. With equal recent counts there is no
   "Recent checks" line.
3. After the problem count changes and a new check runs, the line shows separate bars of
   different heights, with no solid white box.
4. A running background helper writes `daemon.wait` only after it is restarted.
5. A helper started before this change refuses Cancel This Job's action; restart it first.
6. With a queued job the helper reports as unable to start, the status menu's first entry is Cancel
   This Job; Escape on its pick changes nothing.
