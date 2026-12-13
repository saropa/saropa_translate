> **Built 2026-12-13** in PRs #12, #13, #15, #20, #23, #25, #26 (Steps 1 to 4), #28 (Step 5), #29 (Step 6), #30 (Step 7),
> #33 (Step 8) and #34 (Step 9). PC checks: `bugs/human/ACTIVITY_QUEUE_PC_CHECKS.md`.
> As built, differing from the text below on purpose:
> 1. The automatic commit after review stays in the editor. It waits for Review's check, which only the editor runs.
>    The steps after translation do run in the line, with `consent: schedule` (no go-ahead).
> 2. The run service's own pause and resume path is kept as the path for when no helper line exists (tests, fixture
>    mode, the report build). No click reaches it any more.
> 3. The browser Logs page keeps its live tail (the browser's only live log).
> 4. Undo This Run stays on the Translate home card, fed by the job's backup runs (`result.parts`). Activity has no Undo button.
> 5. The CLI runs `after_run` in the terminal. Only the commands that translate, download, install or compare join the line.

# Plan: one Activity page and one queue

**Status: the build is NOT started. It waits for the owner's explicit go.**

Owner's words: "in general we need a better translation framework. it is massively confusing to see what is
running - screens jump around, so many progress bars, no queueing, its just awful."

Owner rulings:

1. **One Activity view.** Running, waiting and finished work in one list, one progress bar per running job,
   its log beside it.
2. **One queue.** Every job (translate, compare, download, background) goes in one line and runs one at a
   time. The user can reorder, pause and cancel.
3. **Reached two ways, built once.** Activity is at the top of the sidebar and is a tab in Translate. Both
   open the same single view.
4. **No duplicates.** Every other progress bar, run bar, running or waiting card and container that Activity
   covers is removed. At most a plain link remains.
5. **After a PC restart or helper crash the line waits for one Resume button.**
6. **The build waits for the owner's explicit go.**

All file:line references are against `origin/main` at 9e60fd89.

---

## 1. What is wrong today (research)

### 1.1 Work starts in two unconnected systems

| System | Started by | Waits in line? | Survives restart | Pause / cancel |
|---|---|---|---|---|
| Screen runs (`extension/src/screens/runService.ts`, `start` at :1164, spawn at :1570) | Every screen button: Translate (`tabs/translate.ts:2088`), Overview retry (`overview.ts:1716,1814`), Problems retry, repair, meaning check, fixes (`problems.ts:2358,2857,2082,3108`), Review redo (`review.ts:690`), Compare Models (`benchmark.ts:691`), speed test (`benchmarkSpeed.ts:231`), trial and preview (`benchmarkTrial.ts:358,379`), Ollama install, pull, remove (`engines.ts:1148,1164,1186`; `translate.ts:949`), llama.cpp (`enginesLlamacpp.ts:505`), blobs (`enginesBlobs.ts:858`), program move (`enginesProgram.ts:277`), after-run steps (`afterRunSteps.ts:381,690`, `services/afterRunAuto.ts:227`) | **No.** A busy start is refused (`runService.ts:1172-1191`): one run per screen, one model run per window, none while the helper translates this project | Only paused translation runs (globalState `runs.paused`, :384, :962) | Stop everywhere; Pause only for `run` and `redo run` (pause file, :1563) |
| Background helper queue (`scripts/.shared/daemon/queue.py`, `journal.py`) | Idle runs (`services/idleRuns.ts:42`), dashboard levels queue (`daemon/hub_backend.py:215`), agent inbox (`daemon/service.py:332-340`), sidebar job commands (`extension.ts:1838-1844`) | Yes: priority, reorder, run now | Yes (journal; a `running` job returns to `queued`, `queue.py:142-145`) | Pause, resume, cancel, cancel stuck |

Outside both: CLI entry scripts run in-process in a terminal; git auto-commit (`git/autoCommit.ts:189,263`)
with its own busy flag; background checks (`checks/scheduler.ts:113,464`), one per kind; Start Ollama
(`screens/ollamaStart.ts:105`) detaches `ollama serve`. Screen translate runs do not take the GPU mutex
`Local\saropa-gpu-llm` (`bench/gpu.py:33`); only the helper and Compare Models do, so a screen run and a
helper job avoid each other only through the extension's `helperTranslating` check.

Nothing in the extension sends `jobs.queue` (it exists only in `contract.ts:22`). The owner's Translate
button never queues.

### 1.2 The queue that becomes the one queue

The **background helper's `JobQueue`** (`daemon/queue.py` plus `daemon/journal.py`). It is the only one with
reorder, priority, pause, resume, cancel, restart survival, an owner/consent record per job, a status
document read by both the extension and the browser dashboard, and a CLI (`translate.py daemon ...`).

What it lacks, and this plan adds:

1. A job **kind**. `job.v1` (`schema.py:10-18`) only describes "translate these strings".
2. A way to **run a CLI child** (the worker, `worker.py`, translates in-process string by string), read its
   progress lines (Contract C-A, `extension/src/progressLine.ts`), write its log and kill its process tree.
3. Interrupting a long single step (cancel and pause are checked between strings, `queue.py:300`).
4. A go-ahead per kind. Only translate jobs carry the owner-record check (`hub/engines/gate.py:74`).
5. A guaranteed running helper: today it runs only after a click on Start or with idle runs on.

### 1.3 Progress shown in too many places

21 progress surfaces. One translation run shows in up to five places, one helper job in up to six. Words a
minute and end time are worked out three times (`kit.js:330`, `running.ts:247`, `statusBar.ts:410`).

Surfaces 1 to 15 show jobs, Activity covers them, and all are removed in Step 4.

| # | Surface | file:line | Shows | What remains |
|---|---|---|---|---|
| 1 | Status bar run words, pace and end time | `extension.ts:139`, `statusBar.ts:410,458-553` | Window run, helper job | Plain "Activity" link |
| 2 | Sidebar run rows: text bar, times, pace, note, inline controls | `sidebar.ts:148-209`, `running.ts:185-333` | Window runs, helper jobs, paused runs | The top "Activity" link row |
| 3 | What Is Running quick pick | `services/runningView.ts:62,125`, `running.ts:65-97,354-392,545-566` | Checks, runs, helper jobs, OS processes | Command opens Activity |
| 4 | Status menu job rows and job pickers | `extension.ts:2186,2238`, `services/cancelStuck.ts:40` | Helper jobs | Plain link |
| 5 | Run bar, with live output and ended summary | `dashboard/js/screens/frame.js:173-182,596-612,716-800`; card slots (`kit.runSlot`) in the tab files | Any job on the screen that started it | Plain link |
| 6 | Paused bar | `frame.js:185-219,692-715` | Paused run | Plain link |
| 7 | Translate run panel: per-language bars, ended line, Undo This Run, Open Last Log | `tabs/translate.js:820-902,1666` | Window translation run | Plain link |
| 8 | Translate "Also running" | `translate.js:836-869` | Helper jobs | Nothing |
| 9 | "Shown in the sidebar" line, running-translation button | `translate.js:590-593`, `tabs/finish.js:127-131` | Running or paused translation | Plain link |
| 10 | Overview card and row spinners | `tabs/overview.js:219,521` | Same run as the card's run bar | Plain link |
| 11 | Settings "applying" spinner with Stop | `tabs/settings.js:556` | Same run as its run bar | One quick-action line, no second copy |
| 12 | Engines "working" lines | `tabs/engines.js:1021` (moving), `:1199`, `:1299` (working) | Download, install, move | Plain link |
| 13 | Logs tab and browser Logs page: running spinner and live tail | `tabs/logs.js:21,123,198`, `dashboard/js/pages.js:1187-1320` | A running job's log | Finished logs; a running one is a plain link |
| 14 | Browser Jobs page | `dashboard/js/components.js:42-67,198-250`, `pages.js:907-985` | Helper jobs | Browser Activity page |
| 15 | Helper progress toasts | `extension.ts:2043-2044,2087` | Helper job every few percent | End notice only |

Surfaces 16 to 21 are not jobs, Activity does not cover them, and they stay.

| # | Surface | file:line | Shows |
|---|---|---|---|
| 16 | Header check line | `frame.js:403-440` | Checks |
| 17 | "Checking" status icons | `screens/status.ts:66`, `kit.js:1297-1342` | Checks |
| 18 | Button busy spinners | `kit.js:361-455` | A click being received |
| 19 | Saving and row-write spinners | `tabs/settings.js:283-328`, `tabs/engines.js:606`, `kit.js:1196-1228,1364` | A setting or row being saved |
| 20 | Reading lines | `tabs/problems.js:1511,1544`, `tabs/review.js:727`, `tabs/engines.js:379,1021` (scanning), `:1299` (checking), `tabs/settings.js:611` | A list or folder being read |
| 21 | "Writing the report" window progress | `extension.ts:1384` | Report export |

Coverage meters and result charts (`progress.js`, Overview language meters, Compare Models bars) are not
progress of work and are not counted.

### 1.4 Screens that move without a click

No code path switches tabs when a run starts or ends. What moves the screen:

- **Focus taken on every reveal:** `extension.ts:697` calls `panel.reveal()` without `preserveFocus`; the
  public `saropaTranslate.openScreen` command (`extension.ts:1703`, deep links in `suiteHost.ts:242-295`) can
  be called by another extension.
- **Run bar moves:** `frame.js:596-612` `placeRun()` moves the run bar between the card slot and the top of
  the screen on every run change, tab switch and redraw (`host.js:227`).
- **Parts appear and vanish:** `frame.js:769-792` (bar, output box, Stop, labels); the output box grows as
  lines arrive.
- **Full redraws:** every check result re-sends tab state (`screenPanel.ts:246`); Translate's `draw()`
  rebuilds about 12 sections with `replaceChildren` (`translate.js:1691`); a run ending forces a full
  redraw (`screenPanel.ts:516-517`); every progress tick rebuilds the action row and run panel
  (`translate.js:1694-1714`).
- **Inserted above content:** focus note (`translate.js:307`), failure cards (`translate.js:335,1597`),
  Expand All and out-of-date line (`frame.js:314,328`), Review undo and notices (`review.js:808-1015`),
  Problems list re-insert and auto-open (`problems.js:403,1797`), Engines skeleton swap (`engines.js:1893`),
  Settings sections moving (`settings.js:1632`), busy spinner as first child (`kit.js:440`).
- **Scroll and focus moves on redraw:** `problems.js:1802-1840,2272`, `translate.js:316`, `issues.js:473-494`.
- **Browser dashboard:** each page change empties `main` to a loading line first (`app.js:107-109`).

### 1.5 Logging work it builds on (landed on origin/main)

`scripts/.shared/log_layout.py` and `extension/src/logFile.ts`: every run writes
`reports/YYYYMMDD/YYYYMMDD_HHMMSS_<what>.log` live from the start (project's folder, or the hub data folder
for tool work and protected projects). Check > Logs (`screens/tabs/logs.ts`) lists them; the browser
dashboard has a Logs page; one Output panel channel "Saropa Translate" (`extension.ts:145`) is never opened
by itself; failure notices carry Open Log; helper and engine logs moved to the dated layout. This plan reuses
all of it: the Activity page reads the same log files and never adds a second log format.

---

## 2. What the owner sees

- **One place to look.** The **Activity** view lists everything the tool is doing or will do, in the order
  it will happen, then what it did today.
- **Nothing is ever refused for being busy.** A click on Translate, Compare Models, Download Model or Redo
  while something else runs adds the job to the line. The clicked card says, in its own line: "Added to the
  line. Show in Activity". The screen does not switch.
- **One bar per running job**, on Activity only. Every other screen shows at most a plain "Show in
  Activity" link: no bar, count, spinner or job controls.
- **The log beside the job.** Selecting a job on Activity shows its log, live while it runs, with Open Log.
- **Control of the line.** Each waiting job has Move Up, Move Down, Run Next, Pause and Cancel. The running
  job has Pause (where the job can stop cleanly), Pause After {language} for translations, and Stop.
- **Nothing moves by itself.** No screen, tab, panel or log opens, switches, scrolls the page or takes focus
  unless the owner clicked for it. Progress changes numbers and bars in place; nothing pushes content down.

---

## 3. The Activity view

One view with one implementation: the **Activity** tab of the Translate screen. The top row of the sidebar,
the Translate tab strip, the status bar item and every "Show in Activity" link open that same view.

Layout, top to bottom, one flat column (style guide 5.3, no boxes except the run bar):

1. **Header**: the Translate screen's own (title, project folder, Refresh, Expand All).
2. **Now.** The running job, or the neutral line "Nothing running". The running job is the one boxed run bar
   (style guide 5.3): job name in plain words ("Translate 3 languages, my_app"), who started it and how
   (Translate button, Background run, Terminal), done of total, 4 px bar, percent, current item ("German:
   appTitleCount"), Started, Elapsed, and for a translation the measured pace and expected end ("Measuring
   speed..." first). Actions on the right: Pause, Pause After German (translation), Stop. A translation of
   several languages shows one line per language under the bar (done of total, icon), not one bar each.
3. **Waiting (N).** One row per job, in run order: position, job name, how it was started, why it waits
   ("Next", "Waits for the graphics card, used by another program", "Paused by you", "Waits for your
   go-ahead", "Background: waits until the PC is idle"). Row actions: Run Next, Move Up, Move Down,
   Pause/Resume, Cancel. A waiting state that is a warning carries its fix in the row (section 3.1).
4. **Finished today (N)**, newest first, folded after the first five. Each row: icon (green done, red
   failed, gray stopped), job name, when it ended and how long it took, the one-line verdict, and its next
   step as the row's button (Review 24 Texts, Commit 23 Files, Try Again, Open Log), Undo This Run beside a
   translation. Older days are in Check > Logs.
5. **Log** beside the list (right column at 1000 px and wider, under the selected row below that): the
   selected job's log, the running job by default, the last 200 lines, Open Log. It follows new lines only
   while scrolled to its end; it never scrolls the page.
6. **Also on this PC** (folded, neutral): other windows' runs and the Saropa processes that What Is Running
   lists today (`running.ts:545-566`).

Checks are not jobs: they read, write nothing and finish in seconds. They keep the header line on each
screen ("Checking: <step> (3 of 8)") and do not appear on Activity.

### 3.1 Warnings on this page and their fixes (style guide 7.11)

| Warning | Fix in the same row or card |
|---|---|
| Background helper stopped while jobs wait | **Start Background Helper** |
| Line held after the helper stopped (PC restart, crash) | **Resume Line** |
| Job waits for the owner's go-ahead (queued by an agent) | **Allow This Run** (a click is the go-ahead) |
| Graphics card used by another program | Plain sentence: "Close the other program that uses the graphics card; this job starts by itself after." |
| Job failed | **Try Again** (adds the same job back at its place) and **Open Log** |
| Ollama not running for a translate job | **Start Ollama** |
| Model not downloaded for a translate job | **Download Model, 6.6 GB** (adds the download in front of it) |

Every state shows one status icon on the row only (style guide 5.4).

---

## 4. Rule: no screen moves by itself

Added to `docs/UI_STYLE_GUIDE.md` section 7 as rule 15, with a guard test:

1. A screen, tab, panel, log or output channel opens, switches or takes focus only from a click, a command
   the user runs, or a notice button the user clicks. A job starting, waiting, ending or failing never does.
2. Every programmatic reveal passes `preserveFocus: true` unless the call carries the user's click.
3. Progress updates change text and attributes of existing nodes. No `replaceChildren`, insert or removal on
   a progress tick or check result outside the list it belongs to.
4. Each card's link slot keeps its height while its job waits or runs (one line, "Show in Activity"),
   so nothing below moves. Nothing is ever inserted above a screen's content.
5. Only the log box scrolls itself, and only when already scrolled to its end. Pages never scroll themselves.
6. Notices: only a job ending or failing while no Saropa screen is visible, one at a time, with Open
   Activity (style guide 7.6). No progress toasts.

---

## 5. The job model and the one queue

### 5.1 Where it lives

The background helper (`translate.py daemon serve`) owns the one line. The extension, the browser dashboard,
agents and the CLI are clients of it through the existing local API (`daemon/api.py`, token in
`session.json`). The extension's run service stops running jobs itself and becomes a client for job kinds;
it keeps quick in-card actions (below).

**What is a job:** anything that runs a model, downloads, installs an engine, or writes translations.
Quick actions that do none of that (save a setting, allow changes, export a report, apply a fix list that
runs no model) stay in their card under style guide 7.14, as one line (spinner, then result and its fix),
with no bar.

| Kind | Today | How it runs in the queue |
|---|---|---|
| `strings` (background, levels, agent) | Helper worker | Unchanged in-process worker |
| `translate`, `redo` | Screen run `run`, `redo run` | Child process, pause file |
| `compare`, `speed_test`, `trial` | Screen run `bench_run` and friends | Child process, `--i-said-run-it` only with consent |
| `meaning_check` | Problems screen run (bge-m3) | Child process |
| `download_model`, `remove_model`, `install_engine` | Engines screen runs (Ollama pull/install/remove, llama.cpp, blobs, program move) | Child process |
| `after_run` | Screen run `after_run`, `afterRunAuto.ts` | Child process, chained behind its translate job |
| `commit` | `git/autoCommit.ts` | Chained step behind `after_run`, only when the project's "commit after review" is on |

Start Ollama is not a job: it starts a service and runs no model. A translate job that needs it waits with
**Start Ollama** in its row.

### 5.2 Record (`job.v2`, read-compatible with `job.v1`)

Adds to `job.v1`: `kind`; `command` (`script`, `args`) for child kinds; `consent` (`by`: `click`, `terminal`,
`schedule`, `agent`; `surface`; `at`); `log` (the dated log path from `log_layout.py`); `result` (verdict,
counts, next action, backup id for Undo This Run); `chain` (the job it follows). A `job.v1` record in the
journal reads as kind `strings`. The status document becomes `jobs.v2` with an explicit `position` per job
and progress (done, total, item, pace) computed once, in Python, for every reader. Progress is kept in memory
and written to `status.json`, never journaled per tick.

### 5.3 States and order

States stay the journal's six: `queued`, `running`, `paused`, `done`, `failed`, `stopped`, each with a plain
`reason` ("Paused by you", "Waits for your go-ahead", "Stopped when the helper closed at 9:12 PM").

- **One at a time, all kinds.** The helper starts the first `queued` job whose admission passes. The GPU
  mutex is still taken for model kinds so programs outside the queue are respected.
- **Order.** Jobs the owner starts (click, terminal) go after the owner's other waiting jobs and before all
  background jobs. Background jobs keep today's priority (base plus project order) behind them. Run Next,
  Move Up and Move Down write the existing `job_order` event. Run Next never interrupts the running job.
- **Admission** (idle, VRAM, power, time window) applies to background jobs only; an owner job at the front
  starts when the previous job ends.
- **Duplicates.** Adding a job equal to a waiting one (same kind and scope) is refused on the card's own
  line: "Already in the line. Show in Activity".

### 5.4 Pause, resume, cancel

- **Waiting job:** Pause holds it in place (skipped until Resume); Cancel removes it (`stopped`). Every kind.
- **Running translate or redo:** Pause and Pause After {language} through the existing pause file
  (`hub/cli/run.py:135`); written texts are kept; Resume continues.
- **Running `strings`:** cooperative, as today.
- **Running download:** Pause stops the child and marks it paused only where the download continues from
  its part file (Ollama pull does; the llama.cpp and blob downloads are checked in Step 7 and offer Pause
  only if they resume). Otherwise only Stop shows.
- **Running compare, meaning check, after-run:** Stop only; Pause is not shown (no clean stop point).
- **Stop** ends the child's process tree (Windows `taskkill /T`), marks `stopped`, keeps the log.

### 5.5 Restart survival

- The line lives in the helper's journal; an editor reload or window close does not touch it. The helper
  keeps running while owner jobs wait or run.
- If the helper itself stops (PC restart, crash), on its next start every job that was running becomes
  `paused` with reason "Stopped when the helper closed at {time}", and the line is held until the one
  **Resume Line** button is clicked. A translate job resumes from its written texts; a download from
  its part file where supported; a compare starts its current trial again.
- The extension's own paused store (`runs.paused`, `runService.ts:384,962`) and its `dispose()` pause
  (`runService.ts:1168`) are removed once translate runs live in the queue.

### 5.6 How each source joins

- **Screens:** the button posts `jobs.queue` with `consent.by = click`. If no helper runs, the same click
  starts it first (`services/helper.ts:99`), then queues. The card shows its link line within 100 ms
  from local state, before the helper answers.
- **Background:** idle runs, levels queue and agent inbox keep their current paths; they gain `kind:
  strings` and appear on Activity.
- **CLI:** the job-kind commands (`run`, `redo run`, `bench_run`, `engines pull|install|remove`,
  `after_run`, meaning check) submit to the helper, starting it headless if none runs, print the line
  position, then follow the job's progress and log in the terminal. Ctrl-C stops that job; `--detach`
  leaves it queued and returns. `--no-queue` runs in-process as today but first takes the queue's run lock;
  if a job is running it refuses with "A job is running in the line; run without --no-queue to add yours".
  Tests use `--no-queue` with cache isolation and never touch the real helper.
- **NLLB setup** stays outside (no new NLLB runs).

### 5.7 Owner go-ahead, per job (never weakened)

The child-side checks stay exactly where they are (`i18n/target_paths.py:156-166`, `hub/engines/gate.py:106`,
`bench/gates.py:61`, `qwen_engine.py`, `semantic_check.py:238`, `generate_locales.py:1292`). What changes is
only who sets the variable for a child, and it moves from `extension/src/pageGate.ts:148-183` to one Python
function in the helper, `job_env(job)`:

| Job came from | Consent recorded | Child gets `SAROPA_TRANSLATE_OWNER_GO=run-it` |
|---|---|---|
| Owner's click on a screen | `click` | Yes, for that job's child only (and `--i-said-run-it` for compare) |
| Terminal with the variable set in that shell at submission | `terminal` | Yes, that job only |
| Terminal without it | none | Refused at submission for gated kinds, as the CLI refuses today |
| Background schedule the owner turned on | `schedule` | No; `GoAhead.owner_job` as today (`gate.py:74`) |
| Agent inbox without the owner's record | `agent` | No; waits with **Allow This Run**; the click records `click` |

Rules, each with a test:

- The helper process never carries the variable (`services/helper.ts:94` keeps removing it; a test reads
  the helper's environment).
- Consent belongs to one job id. Try Again, Run Again and chained jobs that run a model each need their own
  consent; a chain started by the owner's click carries it only to its own steps, recorded on each.
- Resume of the same job (by the owner, or Resume Line after a restart) keeps that job's consent: the owner
  queued it (project rule: a job the owner queues is the go-ahead, including pause and resume).
- Agents still need the owner's "run it" in the conversation before setting the variable for a terminal
  submission; nothing in this plan lets an agent queue a model run without it.
- Any local process holding `session.json` could claim `click`; that is the same trust as the variable
  today. `session.json` stays user-only.

---

## 6. Removed or replaced, by file

The # column is the surface number in section 1.3.

| # | File | Goes | Replaced by | Step |
|---|---|---|---|---|
| | `extension/src/extension.ts:697` reveal without `preserveFocus` | changed | reveal with `preserveFocus` unless clicked | 1 |
| | `dashboard/js/screens/tabs/translate.js:1694-1714` redraw per tick; :307, :335, :1597 inserts above | changed | in-place updates; fixed slots | 1 |
| | `extension/src/screens/screenPanel.ts:246,516` full re-send per check and run end | changed | send only changed tab parts | 1 |
| 15 | `extension.ts:2043-2044,2087` helper progress toasts | removed | end notice only | 1 |
| | `daemon/schema.py`, `queue.py`, `journal.py`, `status.py` | extended | `job.v2`, `jobs.v2` | 2 |
| | new `scripts/.shared/daemon/runner.py` | added | child jobs, logs, kill, `job_env` | 3 |
| 1 | `statusBar.ts:410,458-553` run words, pace, end time | removed | plain "Activity" link; check state stays | 4 |
| 2 | `sidebar.ts:148-209` run rows, `running.ts:185-333` text bars and pace | removed | the top "Activity" link row | 4 |
| 3 | `services/runningView.ts` What Is Running | removed | `showRunning` command opens Activity | 4 |
| 4 | `extension.ts:2186,2238` status menu job picker, `services/cancelStuck.ts:40` picker | removed | Activity row actions | 4 |
| 5 | `frame.js:173-182,596-612,716-800` run bar, `placeRun`; job card slots (`kit.runSlot`) in the tab files | removed | plain link; quick actions get one card line | 4 |
| 6 | `frame.js:185-219,692-715` paused bar | removed | Resume on Activity | 4 |
| 7 | `tabs/translate.js:820-902,1666` run panel, ended line, Undo This Run, Open Last Log | removed | plain link; all of it on Activity | 4 |
| 8 | `translate.js:836-869` "Also running" | removed | nothing | 4 |
| 9 | `translate.js:590-593` sidebar line, `tabs/finish.js:127-131` button | removed | plain link | 4 |
| 10 | `tabs/overview.js:219,521` spinners | removed | plain link | 4 |
| 11 | `tabs/settings.js:556` applying spinner beside the run bar | removed as a second copy | the one quick-action line, with Stop | 4 |
| 12 | `tabs/engines.js:1021` (moving), `:1199`, `:1299` (working) | removed | plain link | 4 |
| 13 | `tabs/logs.js:21,123,198`, `pages.js:1187-1320` running spinner and live tail | removed | plain link; the live log is on Activity | 4 |
| 14 | `pages.js:907-985`, `components.js:198-250` browser Jobs page | removed | browser Activity page, same view | 4 |
| | `runService.ts:1172-1191` refusals, `runs.paused` store, `dispose()` pause, `:764` pause after language | removed for job kinds | queue | 5 |
| | `kit.js:330` pace sum | removed | one pace in `jobs.v2` | 5 |
| | Screen-run start in `benchmark.ts:691`, `benchmarkSpeed.ts:231`, `benchmarkTrial.ts:358,379`, `problems.ts:2082` | changed | `jobs.queue` | 6 |
| | `engines.ts:1148,1164,1186`, `translate.ts:949`, `enginesLlamacpp.ts:505`, `enginesBlobs.ts:858`, `enginesProgram.ts:277` | changed | `jobs.queue` | 7 |
| | `afterRunSteps.ts:381,690`, `services/afterRunAuto.ts:227`, `git/autoCommit.ts:189,263` busy flag | changed | chained jobs | 8 |
| | `pageGate.ts:148-183` `childEnvFor` for job kinds | removed once no screen starts a job itself | `daemon/runner.py` `job_env` | 3, 8 |
| | `docs/UI_STYLE_GUIDE.md` 2.2, 2.6, 4 (run panel), 6.2, 7.6, 7.7, 7.13, 7.14 | rewritten | Activity, queue, rule 7.15 | 1, 4, 5, 8 |
| | `docs/OPEN_ITEMS.md:57` D1 go-ahead questions | closed | section 5.7 | 3 |

`runService.ts` keeps quick in-card actions only; anything left of it that only served jobs is deleted in
the step that moves the last job kind (Step 8).

---

## 7. Build steps

Each step ships on its own, keeps every existing feature working, updates the CHANGELOG and the l10n bundle,
and runs only the listed test files (never a folder or the whole suite). Python tests import their isolation
module first (`_daemon_env.py` / `_isolation`). Every new screen string goes through `l10n()`.

**Step 0. Gate.** Nothing below starts without the owner's explicit go. The logging work (dated live logs,
Logs tab, output channel) is merged and its agent is done. Re-read `log_layout.py` and `logFile.ts` on main; adjust section 5.2 `log` if the layout changed.

**Step 1. Stop the jumping and focus stealing.** Rule 7.15 in the style guide; `preserveFocus` on
programmatic reveals; progress and check results patch nodes in place; fixed-height result slots; nothing
inserted above content; remove helper progress toasts; browser dashboard keeps the old page until the new
one renders. Guard test: no `reveal`, `switchTo`, `show` or `focus` reachable from run or check event
handlers; no `replaceChildren` in progress paths.
Tests: `extension/test/unit/style.guards.test.ts`, `screens.host.test.ts`, `translate.screen.test.ts`,
`review.screen.test.ts`, `problems.screen.test.ts`, `frame.freshness.test.ts`, `notifier.test.ts`.

**Step 2. Job record v2.** `kind`, `command`, `consent`, `log`, `result`, `chain`, `position`; v1 journal
lines read as `strings`; `jobs.v2` status with progress and pace; contract `docs/contracts/jobs.v2.md`.
Nothing visible changes.
Tests: `scripts/.shared/daemon/tests/test_daemon_schema.py`, `test_daemon_queue.py`,
`test_daemon_rotation.py`, `test_daemon_server.py`.

**Step 3. Child runner in the helper.** `daemon/runner.py`: starts the job's CLI child with
`SAROPA_PROGRESS=json`, reads progress lines, writes the dated log, kills the tree, pause file, `job_env`
per section 5.7, restart rule of 5.5, one at a time across kinds. Closes `OPEN_ITEMS.md` D1.
Tests: new `scripts/.shared/daemon/tests/test_daemon_runner.py` (a fake child script, no model),
`test_daemon_scheduler.py`, `test_daemon_agents.py`, `test_daemon_live_actions.py`,
`scripts/.shared/hub/tests/test_click_confirm.py`.

**Step 4. Activity view, and every duplicate removed in the same step.** New Translate tab in
`extension/src/screens/tabs/activity.ts` and `dashboard/js/screens/tabs/activity.js`, reading `jobs.v2`
plus the run service's current runs through an adapter, so it is complete before any job kind moves: bar,
per-language lines, Pause, Pause After, Stop, Resume, Undo This Run, each ended job's next step and fix, and
the log beside the list. Sidebar top row, status bar click and `showRunning` open it. Surfaces 1 to 14 of
section 1.3 are removed (15 went in Step 1); a card that starts a job shows only "Show in Activity". Browser
Jobs page becomes Activity. Guard test: no job progress bar, spinner, count or job control is drawn outside
the Activity view. Style guide 2.2, 2.6, 4, 7.6, 7.7 rewritten.
Tests: new `extension/test/unit/activity.screen.test.ts`, `sidebar.test.ts`, `statusBar.test.ts`,
`statusMenu.test.ts`, `cancelStuck.test.ts`, `running.test.ts`, `screens.host.test.ts`,
`style.guards.test.ts`, `logs.tab.test.ts`, `translate.screen.test.ts`, `overview.screen.test.ts`,
`review.screen.test.ts`, `problems.screen.test.ts`, `benchmark.screen.test.ts`, `engines.screen.test.ts`.

**Step 5. Translate and Redo join the queue.** Translate home, Review redo, Overview and Problems retry post
`jobs.queue`; the card's link line reads "Added to the line. Show in Activity"; Activity's pause, pause
after language and resume go through the helper; run service refusals and paused store removed for
these kinds; one pace sum. Style guide 6.2, 7.13 rewritten (queued, not refused).
Tests: `translate.screen.test.ts`, `review.controller.test.ts`, `review.screen.test.ts`,
`overview.controller.test.ts`, `overview.screen.test.ts`, `problems.controller.test.ts`,
`runService.pause.test.ts` and `runService.oneModel.test.ts` (rewritten to the queue),
`scripts/.shared/hub/tests/test_cli_run_locale.py`.

**Step 6. Compare Models, speed test, trial, meaning check join the queue.**
Tests: `benchmark.screen.test.ts`, `benchmark.tab.test.ts`, `benchmark.trial.test.ts`,
`problems.screen.test.ts`, `repair.status.test.ts`, `scripts/.shared/hub/tests/test_llamacpp_bench.py`.

**Step 7. Downloads and engine installs join the queue.** Check which downloads continue from a part file;
offer Pause only for those. Model-missing row fix queues the download in front of the waiting translate job.
Tests: `engines.screen.test.ts`, `engines.controller.test.ts`, `engines.llamacpp.test.ts`,
`engines.blobs.test.ts`, `engines.program.test.ts`, `scripts/.shared/hub/tests/test_engines_commands.py`,
`test_engines_blobs.py`, `test_engines_upgrade.py`.

**Step 8. After-run steps and commit become chained steps.** The auto-commit busy flag and the after-run
pending record go; the run service keeps only quick in-card actions and its job-kind code is deleted with
the Step 4 adapter. Style guide 7.14 rewritten for the link line.
Tests: `afterRun.test.ts`, `finish.git.test.ts` (add auto-commit chain cases), `idleRuns.test.ts`, `helper.service.test.ts`.

**Step 9. CLI joins the queue.** Submit, follow, `--detach`, `--no-queue` with the run lock, consent
`terminal` from the shell's variable at submission only.
Tests: new `scripts/.shared/daemon/tests/test_daemon_cli_submit.py`,
`scripts/.shared/hub/tests/test_cli_dispatch.py`, `test_cli_json_flags.py`.

Before each step goes to the owner: Dark Modern screenshot of every changed screen (style guide 8), and the
hand-over lists every warning on those screens with its fix.

---

## 8. Risks

- **The helper becomes required for all work.** If it fails to start, nothing runs. Mitigation: the click
  starts it and reports a start failure in the clicked card with Open Log and Try Again; Activity shows
  Start Background Helper while jobs wait.
- **Two translate engines remain** (the helper's in-process `strings` worker and the CLI `run` child). Kept
  apart by kind; merging them is not part of this plan and nothing here depends on it.
- **Consent move.** Moving `childEnvFor` to Python is the one place the gate could weaken. Step 3 lands the
  per-job tests of 5.7 before any screen uses it; `pageGate.ts` stays for quick actions.
- **Long line surprises.** A download queued behind a long translation waits. Activity shows its position
  and Run Next.
- **Fixtures.** `extension/test/fixtures/screens/*` change with each screen step; regenerated in that step.
- **Undo This Run** moves to Activity: Step 4 does not ship without it, and Step 5 does not ship without the
  backup id in `result`.
- **Journal size** grows with new kinds; progress is not journaled and rotation (`queue.py:237`) stays.
- **Click response.** The 100 ms rule (7.9) is met from local state; the helper's answer replaces it.
