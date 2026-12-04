# Finish review: extension and dashboard handover follow-ups

Scope: `git diff bdca0f9f origin/main -- extension dashboard` (Problems multiple Undo, steps before and after
translation always asking the tool and queuing, automatic commit following Problems and Overview writes, silent
background helper failed state, idle switch scope, Stop ending chained actions, check-every-project notices).
Behavior only; wording and layout left to the new-user walk.

## Interactions checked

- Queued steps after translation (`on: "run"`) and clicks: `ScreenHost.act` holds the steps and the commit until the
  whole click ends (`writingAction`), and releases them in `finally`, so a thrown or stopped click never holds them.
  Runs started outside a click (Run Again asks only, Start Ollama, focus, counts) never enter `writingActions`.
- A put-off record kept across a window reload is released by the next finished check (`AfterRunAuto.checkDone`
  treats any wait with no Git step pending as over).
- Stop inside a click of several row writes: the rows already written are real changes, so the commit and the steps
  after translation still follow them once the click ends. Left as is (a Stop ends the action, not its finished writes).
- Problems Undo: entries are per tab memory, cleared on a project switch, so an Undo never runs against another
  project. Undo of a fix declares its languages, so the automatic commit follows it; It's Fine and label Undos write no
  translation file and are not followed.
- Quiet run-auto (no step on): no log, no notice, no project check, the earlier run bar comes back; its end still frees
  Setup for put-off steps.
- Idle runs: a hanging ask from before Check Again no longer blocks a new ask (generation-owned flag); `no_answer`
  after 60 seconds offers Restart Background Helper. Setting is `application` scope; every writer uses Global.
- Check every project: `none_included` / `none_registered` mark the bar attention with its fix button (Open Projects,
  Open Settings); Reports stops before writing a report from an older check.

## Findings fixed

1. Automatic commit dropped a newer write's try. A write that ended, and the Review check after it, both called
   `attempt()` while an earlier commit was under way; the busy guard returned and nothing ran it again, so the newer
   files waited for some later Review check. `AutoCommit.again` now re-runs the try once the one under way ends.
   (`extension/src/git/autoCommit.ts`)
2. Regional English Undo declared no language. Its restore wrote regional translation files without being marked as a
   write, so the automatic commit and the steps after translation never followed it. `offerRegionalUndo` now carries
   the run's languages (`UndoOffer.locales` accepts `"all"`). (`undo.ts`, `translate.ts`, `translateVarieties.ts`)
3. Steps before translation left a trace on every run. Now that the tool is asked before every translation run, an
   answer with no step on wrote a log file and flashed a bar each time; it now uses `quietWhen: nothingSet` like the
   steps after translation, and requests no `after_run` recheck when nothing ran. (`afterRunSteps.ts`)
4. Stop on the steps before translation read as a failure. Translate and Review showed "Not translated: a step before
   translation did not finish (Stopped.)" as a problem with no fix. `runBeforeSteps` returns `stopped`, and the callers
   leave the run bar's own "Stopped." as the one line. (`afterRunSteps.ts`, `translate.ts`, `review.ts`)

## Warnings on touched screens (rule 7.11)

No warning, status or string was added or changed. The Translate and Review problem line removed for a Stop had no fix;
the run bar's neutral "Stopped." remains.

## Tests

Focused files only (finish.controller, languages.tab, translate.controller, afterRun, problems.controller, idleRuns,
screens.host, review.controller, steps.guard): 370 of 370 pass, `tsc -p .` clean. New assertions: a try asked for
during a commit runs after it; before-steps carry `quietWhen` and return `stopped` on Stop; regional Undo declares its
languages.

Unverified: behavior in a live VS Code window (no manual run); whether the new auto-commit test fails without the fix
(not run against the old code).
