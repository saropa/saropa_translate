# PC check: one Activity page and one queue

Work: `plans/history/2026.12/2026.12.13/activity_page_and_queue.md`, Steps 1 to 9 (PRs #12 to #34). The unit tests cover
the screens, the run service, the helper's runner and the command line on Linux. These steps check the real extension,
helper and terminal on the owner's Windows PC. Use a project that allows changes. The steps marked **run it** start a model
or a download: do them only when you mean to run one.

## Steps

### Nothing moves by itself (Step 1)
- [ ] With a translation running, switch to another file in the editor. No Saropa screen, tab or panel takes the focus
      when the run starts, pauses or ends, and no page scrolls or jumps while counts change.
- [ ] Notices: only a job ending or failing gives one. Starting a job and its progress give none.

### Activity page (Step 4)
- [ ] The sidebar's Translate section has "Activity" at the top. It spins while a job of this project runs and shows no count.
- [ ] The status bar shows a spinner and "Activity" while a job runs. Clicking it opens Translate > Activity.
- [ ] Activity lists Now, Waiting (in line order, with why) and Finished today, and shows the chosen row's log beside the list.
- [ ] "Also on this PC" lists the Saropa programs running (the tool, Ollama, llama-server) with their projects (LOCAL-VERIFY: PowerShell process reader).
- [ ] No other screen draws a progress bar, pace or Pause/Stop for a job. Each card shows one line, "{label}: running."
      or "added to the line.", with Show in Activity.
- [ ] Browser dashboard (`translate.py daemon open`): the Jobs page is called Activity and orders jobs the same way.

### Translations through the line (Step 5, run it)
- [ ] Translate one language from the Translate home. The card says "added to the line", then "running". Activity
      lists the job once and offers Pause, Pause After This Language and Stop.
- [ ] Pause it on Activity, reload the VS Code window, then Resume it on Activity. It goes on from the texts already
      written. When it ends, the finish notice appears and Undo This Run on the Translate home takes back every part.
- [ ] Start a second translation while one runs. It waits in the line ("added to the line") and is not refused.
- [ ] Review redo and Problems' Translate Again behave the same way.

### Compare Models, speed test, trial, meaning check (Step 6, run it)
- [ ] Compare Models' previews still show their rows, and a trial still shows its counts. Each waits its turn in the line.
- [ ] On Activity these jobs offer Stop only.

### Downloads and installs (Step 7, run it)
- [ ] From the Translate home's "model not downloaded" step, download the model while a translation waits. The
      download goes to the front of the line, ahead of the waiting translation.
- [ ] Pause a model download on Activity, then Resume it. It continues from the part already fetched, for Ollama
      pull and for the llama.cpp download.
- [ ] Ollama update and llama.cpp install appear on Activity with Stop only.

### Steps after translation (Step 8)
- [ ] In a project with a step set to run by itself, a translation that wrote is followed by "Running the steps after
      translation" on Activity. Its result shows on Setup > After Translating.
- [ ] In a project with no such step, no after-run row appears on Activity.

### Restart survival (Steps 3 and 5.5)
- [ ] With a job running, end the helper's process in Task Manager (or restart the PC). After the helper starts again,
      the job waits as "held" and Activity shows one Resume Line button, which runs the line again.
- [ ] Stop on a running job ends its whole process tree, with no leftover python or llama-server (LOCAL-VERIFY: taskkill /T).

### Terminal (Step 9, run it)
- [ ] In a terminal with `SAROPA_TRANSLATE_OWNER_GO=run-it`, run `py -3 scripts/translate.py run <project> --locale de`.
      It says "Added to the line as job ... (place N)", prints the run's log as it goes and exits 0 when the job ends.
      The job shows on Activity at the same time.
- [ ] With the helper stopped, the same command starts it first ("Starting the background helper..."). No console
      window stays open for the helper, and closing the terminal leaves the helper running (LOCAL-VERIFY: detached start).
- [ ] Ctrl-C during the follow stops that job only. `--detach` returns at once and leaves the job in the line.
- [ ] `--no-queue` while a job runs in the line refuses with "A job is running in the line; run without --no-queue to
      add yours". With the line idle it runs in the terminal as before.
- [ ] Without the go-ahead variable, `run` refuses as it always did and nothing is added to the line.

### Fix and Translate (languages left out over a language list)
- [ ] Translate the project that showed "Skipped 5 languages (German, Spanish, French, Italian, Brazilian Portuguese)".
      The languages are translated with no warning.
- [ ] If a row still says "not translated yet", press Fix and Translate on it. The row says "Fixed." and a new job for
      those languages appears in the list.

### Graphics card limits and waiting jobs (PRs #56, #58, #60)
- [ ] On a job waiting because today's GPU hours are used up, click the gear. This PC > PC Settings opens at
      "Graphics card hours per day", with its list ready to change.
- [ ] Set "Graphics card hours per day" to No limit. The waiting job no longer names the daily limit. The nightly
      setting offers No limit too.
- [ ] **run it** With nothing heavy running, leave a background job waiting and keep using the mouse and keyboard. About 5
      minutes after the helper starts, the job starts, and it goes on while you type. If it still waits, copy the
      exact words on its row into Results.

## Expected

Every step behaves as written. Note anything else below: wording, a second blue button, a slow update, a screen that
moved by itself.

## Results

| Step | OK / what happened |
|---|---|
| | |

When all pass, delete this file.
